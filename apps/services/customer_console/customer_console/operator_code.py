"""The sign-in of staff with a code by mail: the rules and the two steps.

Spec: ``project-docs/specs/operator_passkey_signin.md`` §3, §4.1, §8 and §10.
OPC-PK-1b, task 7028. The routes are in :mod:`customer_console.main`, the SQL is
in :mod:`customer_console.store`, and the settings are in
:mod:`customer_console.operator_passkey_config`.

* :func:`ask` is route 1. It stores a code, and :func:`after_ask` mails it.
* :func:`check` is route 2. A correct code gives a SET-UP TICKET, never a
  session. :mod:`customer_console.operator_passkey` turns a ticket into a passkey
  and a session.

🔴 **The answer shows nobody who is staff.** Each address gets one status, one
body and the same SQL statements. What exists for staff only comes AFTER the
answer: the mail, a record, and also the log line of a stranger.
:func:`after_ask` and :func:`after_check` hold it, and the routes run them as a
background task. ⚠️ Do not add a statement, a write or a log line to one side
only of :func:`ask` or :func:`check`.

🔴 **A code never leaves this process, but in the mail.** The table holds an
HMAC. No record, no log line and no error holds a code or a ticket.

**Three limits of the address are rows**, so a restart does not clear them: the
sends, the tries, and the total of :data:`TOTAL_WRONG_TRIES`. The first two
numbers come from ``acb_common.otp_rules``, the one set of both planes. The
Console may not import ``acb_auth``.

**The limits of the client address and of the box live in the process**, as in
:mod:`customer_console.operator_breakglass`. The Console has one worker.

Fences: ``tests/unit/test_operator_code_signin_r8.py`` (R8),
``tests/unit/test_otp_rules_seam.py``.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import logging
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Literal

from acb_common.door_limiter import normalize_address  # type: ignore[import-untyped, unused-ignore]
from acb_common.otp_rules import (  # type: ignore[import-untyped, unused-ignore]
    SEND_WINDOW_S,
    VERIFY_WINDOW_S,
    canonical_identifier,
    send_allowed,
    try_allowed,
)
from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.engine import Connection

from customer_console import operator_breakglass, operators
from customer_console.audit import Actor, write_audit
from customer_console.db import get_engine
from customer_console.keys import ENV_SETUP, mint_key
from customer_console.operator_breakglass import SYSTEM_ACTOR
from customer_console.operator_passkey_config import SigninConfig, code_secret

__all__ = [
    "BOX_CALLS",
    "CLIENT_CALLS",
    "CLIENT_HEADER",
    "MAIL_SENDS",
    "MAIL_WAIT_S",
    "SEND_WINDOW_S",
    "SETUP_WINDOW_HOURS",
    "TOTAL_WRONG_TRIES",
    "VERIFY_WINDOW_S",
    "Asked",
    "Checked",
    "address_hash",
    "after_ask",
    "after_check",
    "ask",
    "call_allowed",
    "caller_hash",
    "check",
    "client_group",
    "flow_hash",
    "log_fault",
    "reset",
    "run_after_ask",
    "sweep_challenges",
]

_log = logging.getLogger("platform.operator_signin")

#: How long a code works after an admin adds, reactivates or resets a person.
#: A constant on purpose, and no setting (choice C-25 of the spec).
SETUP_WINDOW_HOURS = 72

#: The wrong tries of one address in one set-up window, or in the same length
#: of time for an address with no open window. 20 guesses of 1,000,000.
TOTAL_WRONG_TRIES = 20

_CODE_DIGITS = 6
_CODE_LIFE_MINUTES = 10
_TICKET_LIFE_MINUTES = 10
_WINDOW_S = SETUP_WINDOW_HOURS * 3600

#: An old row leaves after this. The total limit reads 72 hours back.
_CODE_ROW_DAYS = 7
_TICKET_ROW_HOURS = 24
_CHALLENGE_ROW_HOURS = 24
#: At most one removal in this time. The box limit lets 9,000 calls of routes 1
#: and 2 make a row in 10 minutes, and 6,000 calls of route 5 in 5 minutes.
_SWEEP_EVERY_S = 600.0
_CHALLENGE_SWEEP_EVERY_S = 300.0
#: The most rows of one table that one removal deletes. It is more than came since
#: the one before. After a time with no call, it takes some removals.
_SWEEP_ROWS = 10_000

#: Routes 1, 2, 5 and 6, in this order.
Step = Literal["code", "verify", "options", "passkey"]

#: The calls that ONE client address gets in one minute, for each step.
CLIENT_CALLS: dict[Step, int] = {"code": 10, "verify": 20, "options": 20, "passkey": 20}
#: The calls of the whole box in one minute. A backstop only.
BOX_CALLS: dict[Step, int] = {"code": 300, "verify": 600, "options": 1200, "passkey": 1200}
_CALL_WINDOW_S = 60.0

#: The console app sends the address of the browser in this header.
CLIENT_HEADER = "x-operator-client-ip"
#: The one group of each call with no address that we can trust.
_SHARED_GROUP = "shared"

#: The mails that go at the same time, on threads of their own. ⚠️ Each ``def``
#: route of the Console shares 40 threads. Slow mails on those would stop it.
MAIL_SENDS = 4
#: A mail that waits longer than this for a free thread is dropped: ``busy``.
MAIL_WAIT_S = 5.0
_mail_threads = ThreadPoolExecutor(MAIL_SENDS, thread_name_prefix="operator-mail")

_lock = threading.Lock()
_calls: dict[Step, deque[tuple[float, str]]] = {step: deque() for step in CLIENT_CALLS}
#: When the last removal of each kind of row ran.
_last_sweep: dict[str, float] = {}


def _now() -> float:
    """The clock of the counts in the process. A test moves it."""
    return time.monotonic()


def reset() -> None:
    """Forget each count of the process. For tests (``tests/conftest.py``)."""
    with _lock:
        for calls in _calls.values():
            calls.clear()
        _last_sweep.clear()


# ── The limit of the client address, and of the box (§8.3) ──────────────────


def client_group(request: Request) -> str:
    """Who this call counts against: one client address, or the shared group.

    ⚠️ The header counts only from a LOOPBACK peer, which is where the console
    app runs. From each other peer, and for a header that is missing, sent two
    times or no address, the call counts in ONE shared group. So a deploy that
    forgets the header gets a strict limit, and not an open door.

    An IPv6 address counts by its /64. A person can change the rest at will.
    """
    peer = request.client.host if request.client else ""
    said = request.headers.getlist(CLIENT_HEADER)
    try:
        if len(said) != 1 or not ipaddress.ip_address(peer).is_loopback:
            return _SHARED_GROUP
        client = ipaddress.ip_address(said[0].strip())
    except ValueError:
        return _SHARED_GROUP
    if getattr(client, "scope_id", None):
        return _SHARED_GROUP  # `fe80::1%x`: the caller writes the end at will
    return str(normalize_address(str(client)))


def call_allowed(step: Step, client: str) -> bool:
    """Count one call of *client*, or say no.

    A refused call does not count. So one address that floods the box spends
    only its own limit, and never the limit of the box.
    """
    now = _now()
    calls = _calls[step]
    with _lock:
        while calls and now - calls[0][0] >= _CALL_WINDOW_S:
            calls.popleft()
        mine = sum(1 for _, group in calls if group == client)
        if mine >= CLIENT_CALLS[step]:
            limit = "client"
        elif len(calls) >= BOX_CALLS[step]:
            limit = "box"
        else:
            calls.append((now, client))
            return True
    _log.warning("operator.signin_limited step=%s limit=%s client=%s", step, limit, client)
    return False


# ── The hashes ──────────────────────────────────────────────────────────────


def _bytes(value: str) -> bytes:
    """JSON can hold a lone surrogate, and a plain encode then raises."""
    return value.encode("utf-8", "surrogatepass")


def _hmac(secret: bytes, use: bytes, *parts: bytes) -> str:
    """An HMAC with the code secret. *use* and each length keep two uses apart."""
    mac = hmac.new(secret, use, hashlib.sha256)
    for part in parts:
        mac.update(len(part).to_bytes(4, "big"))
        mac.update(part)
    return mac.hexdigest()


def _address_hash(config: SigninConfig, address: str) -> str:
    return _hmac(config.code_secret, b"operator-address", _bytes(address))


def address_hash(email: str) -> str | None:
    """The key of the code rows of a staff address, for a staff write. ``None`` on
    a box with no code secret. It needs no other setting, so it works with the
    sign-in off."""
    secret = code_secret()
    if secret is None:
        return None
    return _hmac(secret, b"operator-address", _bytes(canonical_identifier(email)))


def flow_hash(config: SigninConfig, flow: str) -> str:
    """The key of a browser: the flow id that the app keeps in a cookie."""
    return _hmac(config.code_secret, b"operator-flow", _bytes(flow))


def caller_hash(config: SigninConfig, token: str) -> str:
    """The key of a set-up ticket or of a session, for the challenge it asked for."""
    return _hmac(config.code_secret, b"operator-caller", _bytes(token))


def _code_hash(config: SigninConfig, salt: str, address: str, code: str) -> str:
    return _hmac(config.code_secret, b"operator-code", _bytes(salt), _bytes(address), _bytes(code))


# ── Who the address is ──────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Person:
    """What the staff list says about one address. The row stays locked."""

    #: The address of the staff row, or of the bootstrap setting. Never the
    #: text that somebody typed. ``None`` for a stranger.
    known: str | None
    operator_id: str | None = None
    #: The bootstrap address, on an EMPTY staff list.
    first_admin: bool = False
    #: Why no code admits this address: ``inactive``, ``state`` (the person has a
    #: passkey) or ``window``. ``None`` when a code does. A stranger has
    #: ``unknown``, and no record holds it.
    refusal: str | None = None
    opened_at: datetime | None = None


def _person(conn: Connection, config: SigninConfig, address: str) -> _Person:
    """Read the address. It runs the SAME three statements for each address."""
    from customer_console import store

    row = store.operator_lock_by_email(conn, address)
    passkeys = store.operator_passkeys_live(conn, str(row["id"]) if row else None)
    staff = store.operator_count(conn)
    if row is None:
        if staff == 0 and config.bootstrap_email and address == config.bootstrap_email:
            return _Person(known=config.bootstrap_email, first_admin=True)
        return _Person(known=None, refusal="unknown")
    refusal = None if row["window_open"] else "window"
    if passkeys:  # R-4: that person signs in with the passkey, and gets no mail
        refusal = "state"
    if row["status"] != "active":
        refusal = "inactive"
    return _Person(
        known=str(row["email"]),
        operator_id=str(row["id"]),
        refusal=refusal,
        opened_at=row["setup_opened_at"] if row["window_open"] else None,
    )


# ── Route 1: ask for a code ─────────────────────────────────────────────────


@dataclass(frozen=True)
class Asked:
    """What route 1 answers, and what is left to do after the answer."""

    #: ``False`` is the limit of the sends: 429, for each address.
    allowed: bool
    known: str | None
    #: Only for a person who gets the mail.
    code: str | None = field(default=None, repr=False)
    #: The mail waited too long for a free thread, so it does not go.
    late: bool = False


def ask(config: SigninConfig, *, email: str, flow: str) -> Asked:
    """Store one code for *email*, whoever that is. It sends nothing."""
    from customer_console import store

    address = canonical_identifier(email)
    key = _address_hash(config, address)
    code = f"{secrets.randbelow(10**_CODE_DIGITS):0{_CODE_DIGITS}d}"
    salt = secrets.token_hex(16)
    real, dead = _code_hash(config, salt, address, code), secrets.token_hex(32)
    with get_engine().begin() as conn:
        store.operator_signin_lock(conn, key)
        person = _person(conn, config, address)
        if not send_allowed(store.operator_code_sends(conn, key, window_s=SEND_WINDOW_S)):
            return Asked(allowed=False, known=person.known)
        mails = person.refusal is None
        store.operator_codes_end(conn, key)  # one live code for one address
        store.operator_code_insert(
            conn,
            kind="send",
            address_hash=key,
            operator_id=person.operator_id,
            salt=salt,
            code_hash=real if mails else dead,
            flow_hash=flow_hash(config, flow),
            life_s=_CODE_LIFE_MINUTES * 60,
        )
    return Asked(allowed=True, known=person.known, code=code if mails else None)


async def run_after_ask(config: SigninConfig, asked: Asked, client: str) -> None:
    """Run :func:`after_ask`, on a thread of the mails when a mail goes.

    A mail that waits here holds no thread of the Console.
    """
    if asked.code is None:
        await run_in_threadpool(after_ask, config, asked, client)
        return
    until = _now() + MAIL_WAIT_S

    def send() -> None:
        after_ask(config, replace(asked, late=_now() > until), client)

    await asyncio.wrap_future(_mail_threads.submit(send))


def after_ask(config: SigninConfig, asked: Asked, client: str) -> None:
    """The part of route 1 that comes after the answer.

    ⚠️ The mail goes first, with NO database connection held. A slow mail
    server would else empty the pool.
    """
    if asked.known is None:
        _log.warning("operator.signin_refused step=code client=%s", client)
    elif not asked.allowed:
        _limited(asked.known, "send")
    elif asked.code is not None:
        if asked.late:
            failure: str | None = "busy"
            # The sender writes the line of each other failure, and it did not run.
            _log.warning(
                "operator_mail.send_failed transport=%s reason=busy", config.mail.transport
            )
        else:
            failure = config.send_mail(
                to=asked.known,
                subject=f"{config.brand_name}: your sign-in code",
                text=_mail_text(config.brand_name, asked.code),
            )
        if failure is None:
            _note("operator.code_sent", {}, asked.known)
        else:
            _note(
                "operator.code_send_failed",
                {"transport": config.mail.transport, "why": failure},
                asked.known,
            )
    _sweep()


def _mail_text(brand: str, code: str) -> str:
    """No link in it, so a false mail with a link does not look like ours."""
    return (
        f"Your sign-in code for the {brand} operator console is:\n\n"
        f"    {code}\n\n"
        f"It works for {_CODE_LIFE_MINUTES} minutes, one time, "
        "in the browser that asked for it.\n\n"
        "If you did not ask for this, tell an admin.\n"
    )


# ── Route 2: check a code ───────────────────────────────────────────────────


@dataclass(frozen=True)
class Checked:
    """What route 2 answers, and what is left to do after the answer.

    With a :attr:`ticket` the answer is 200. Else it is 429 for *limited*
    ``try``, and 401 for each other case.
    """

    known: str | None
    #: The one word of the record, for a person whom we know.
    why: str | None = None
    #: The limit that this try met: ``try`` or ``total``.
    limited: str | None = None
    #: No send of this address has this flow id. The try counted for nothing.
    other_flow: bool = False
    ticket: str | None = field(default=None, repr=False)
    expires_at: datetime | None = None


def check(config: SigninConfig, *, email: str, code: str, flow: str) -> Checked:
    """Check one code. Each try counts before the compare, under the lock."""
    from customer_console import store

    address = canonical_identifier(email)
    key = _address_hash(config, address)
    flow_key = flow_hash(config, flow) if flow else ""  # no row holds an empty one
    with get_engine().begin() as conn:
        store.operator_signin_lock(conn, key)
        person = _person(conn, config, address)
        sent = store.operator_code_of_flow(conn, key, flow_hash=flow_key, window_s=_WINDOW_S)
        if sent is None:
            return Checked(known=person.known, why="code", other_flow=True)

        recent, total = store.operator_code_tries(
            conn,
            key,
            window_s=VERIFY_WINDOW_S,
            total_window_s=_WINDOW_S,
            opened_at=person.opened_at,
        )
        if not try_allowed(recent):
            store.operator_codes_end(conn, key)
            return Checked(known=person.known, limited="try")

        if sent["live"]:
            store.operator_code_charge(conn, sent["id"])
        else:
            store.operator_code_insert(
                conn,
                kind="try",
                address_hash=key,
                operator_id=person.operator_id,
                salt=secrets.token_hex(16),
                code_hash=secrets.token_hex(32),
                flow_hash=flow_key,
                life_s=0,
                tries=1,
            )
        good = hmac.compare_digest(
            _code_hash(config, sent["salt"], address, code), sent["code_hash"]
        )
        # A code opens only the window that it was sent in. So a code of before a
        # reactivation, or of before the person had a row, stays dead.
        in_window = person.opened_at is None or sent["created_at"] >= person.opened_at
        admits = person.refusal is None and in_window and total < TOTAL_WRONG_TRIES
        if good and sent["live"] and admits:
            return _accept(conn, person, sent["id"])

        # The 20th wrong try closes the window and ends the code. ⚠️ Both
        # statements run on each refusal, for each address.
        full = total + 1 >= TOTAL_WRONG_TRIES
        store.operator_window_close(conn, person.operator_id, when=full)
        store.operator_codes_end(conn, key, when=full)
    return Checked(
        known=person.known,
        why=person.refusal or "code",
        limited="total" if full else None,
    )


def _accept(conn: Connection, person: _Person, code_id: str) -> Checked:
    """A correct code: use it, make the first admin if it is that one, and give
    a ticket. The caller holds the address lock and the staff row."""
    from customer_console import store

    assert person.known is not None  # a stranger has a refusal
    if not store.operator_code_use(conn, code_id):
        return Checked(known=person.known, why="code")
    operator_id = person.operator_id
    if person.first_admin:
        operator_id = _first_admin(conn, person.known)
    if operator_id is None:
        return Checked(known=person.known, why="code")
    minted = mint_key(env=ENV_SETUP)
    expires_at = store.operator_ticket_insert(
        conn,
        operator_id=operator_id,
        prefix=minted.prefix,
        key_hash=minted.key_hash,
        life_s=_TICKET_LIFE_MINUTES * 60,
    )
    return Checked(known=person.known, ticket=minted.token, expires_at=expires_at)


def _first_admin(conn: Connection, address: str) -> str | None:
    """Make the first row of an EMPTY staff list, or return ``None``.

    Two calls at the same time make one row: each one holds the lock of the one
    address that can start the list. A staff write at the same time meets the lock
    of the staff list in :func:`operators.bootstrap`.
    """
    # `bootstrap` takes `store.lock_staff_list` and then counts again. No other
    # step of these two routes takes that lock. ⚠️ This transaction holds the
    # address lock AND the row of the used code by then, and the code row comes
    # after the staff list in the lock order. It is safe: only a call with this
    # address lock, or a staff write on this address, takes that row, and an
    # empty list has no such person.
    try:
        operator_id = operators.bootstrap(conn, directory=False)
    except operators.BootstrapRefused:
        return None
    if operator_id is not None:
        write_audit(
            conn,
            None,
            "operator.bootstrap",
            {"email": address, "role": operators.bootstrap_role()},
            actor=Actor(address, "staff"),
            target_kind="operator",
            target_id=address,
        )
    return operator_id


def after_check(checked: Checked, client: str) -> None:
    """The part of route 2 that comes after the answer: one record, or one line."""
    if checked.ticket is not None:
        return
    if checked.known is None:
        _log.warning("operator.signin_refused step=verify client=%s", client)
    elif checked.limited is not None:
        _limited(checked.known, checked.limited)
    else:
        # A try with another flow id meets no limit of the address, so a
        # stranger could fill the log. One row a minute says it.
        once = f"other flow {checked.known}" if checked.other_flow else None
        _note("operator.signin_refused", {"why": checked.why}, checked.known, once=once)


# ── After the answer ────────────────────────────────────────────────────────


def _note(
    action: str, detail: dict[str, Any], address: str, *, once: str | None = None
) -> None:
    """One record of a staff address, on its own connection. It never raises."""
    operator_breakglass._record(
        action, detail, actor=SYSTEM_ACTOR, mark=once,
        target_kind="operator", target_id=address,
    )


def _limited(address: str, which: str) -> None:
    """A limit of a staff address: at most one record in one minute."""
    _note("operator.code_limited", {"which": which}, address, once=f"code limited {address}")


def log_fault(exc: BaseException) -> None:
    """One line for a database fault in a route. It holds names, and no value."""
    _log.error("operator.signin_fault %s", operator_breakglass.fault_words(exc))


def _sweep() -> None:
    """Delete the old codes and tickets."""
    from customer_console import store

    _remove_old("codes", _SWEEP_EVERY_S, lambda conn: store.operator_signin_sweep(
        conn, code_days=_CODE_ROW_DAYS, ticket_hours=_TICKET_ROW_HOURS, rows=_SWEEP_ROWS))


def sweep_challenges() -> None:
    """Delete the old challenges of WebAuthn, after the answer of route 5."""
    from customer_console import store

    _remove_old("challenges", _CHALLENGE_SWEEP_EVERY_S, lambda conn: (
        store.operator_challenge_sweep(conn, hours=_CHALLENGE_ROW_HOURS, rows=_SWEEP_ROWS)))


def _remove_old(kind: str, every_s: float, delete: Callable[[Connection], None]) -> None:
    """Run *delete*, at most one time in *every_s*. The Console has no scheduler,
    so a request does it."""
    now = _now()
    with _lock:
        last = _last_sweep.get(kind)
        if last is not None and now - last < every_s:
            return
        _last_sweep[kind] = now
    try:
        with get_engine().begin() as conn:
            delete(conn)
    except Exception as exc:  # the answer is out, and the next request tries again
        with _lock:
            _last_sweep.pop(kind, None)
        _log.warning("operator.signin_sweep_failed %s", operator_breakglass.fault_words(exc))
