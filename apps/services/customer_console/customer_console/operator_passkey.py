"""The passkeys of staff: set one up, sign in with one, and remove one.

OPC-PK-2a-i made routes 3 to 6, and OPC-PK-2a-ii made routes 7 to 9.

Spec: ``project-docs/specs/operator_passkey_signin.md`` §3, §4, §7 and §11. Task
7029. The routes are in :mod:`customer_console.main`, the SQL is in
:mod:`customer_console.store`, and the settings are in
:mod:`customer_console.operator_passkey_config`.

* :func:`enrol_options` and :func:`enrol` are routes 3 and 4. A SET-UP TICKET
  makes the FIRST passkey and the session. A session makes one more passkey.
* :func:`signin_options` and :func:`sign_in` are routes 5 and 6.
* :func:`remove` is route 8: the person removes one, while another one stays.
  Route 7 only reads. Route 9, the reset, is a staff write, so it is in ``main``
  with its guards.

🔴 **The library ``webauthn`` checks each answer, and this file checks no
signature.** The library gets the origin, the RP ID and the challenge from the
server, never from the request, and it must see that the authenticator verified
the user. Fence: ``test_the_passkey_module_calls_the_library``.

🔴 **A session is made here and in the old route only.** :func:`_open_session` runs
after a correct answer of an authenticator, in the same transaction.

⚠️ **Lock the staff row FIRST, then read the person.** A reset, a deactivation and
the first passkey hold the same row, so each step sees them or ends before them.
The one lock order is in ``store``, above ``operator_signin_lock``.

⚠️ **A refusal commits.** The challenge of a refused answer stays used, so do not
raise inside the transaction. The record of a refusal comes AFTER the answer, in
:func:`after_refusal`.

The table and the records hold public data only. No record, no log line and no
error holds a challenge, a ticket or a token.

Fence: ``tests/unit/test_operator_passkey_r8.py`` (R8).
"""
from __future__ import annotations

import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy.engine import Connection
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    decode_credential_public_key,
    decoded_public_key_to_cryptography,
    options_to_json_dict,
    parse_authentication_credential_json,
    parse_registration_credential_json,
)
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.decode_credential_public_key import (
    DecodedEC2PublicKey,
    DecodedRSAPublicKey,
)
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AuthenticationCredential,
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from customer_console import operator_code, operator_sessions, store
from customer_console.audit import Actor, write_audit
from customer_console.db import get_engine
from customer_console.keys import (
    is_operator_session,
    is_setup_ticket,
    split_key,
    verify_secret,
)
from customer_console.operator_passkey_config import SigninConfig

__all__ = [
    "CHALLENGE_LIFE_S",
    "FRESH_SESSION",
    "KEY_ALGORITHMS",
    "MAX_PASSKEYS",
    "Added",
    "Refused",
    "SignedIn",
    "after_refusal",
    "enrol",
    "enrol_options",
    "remove",
    "sign_in",
    "signin_options",
]

_log = logging.getLogger("platform.operator_signin")

#: The live passkeys of one person (choice C-7).
MAX_PASSKEYS = 5
#: Only a session of at most this age adds or removes a passkey (choice C-8). A
#: stolen old session then adds no passkey of the thief.
FRESH_SESSION = timedelta(minutes=10)
CHALLENGE_LIFE_S = 300

#: What a new passkey may sign with, and nothing else: ES256, and RS256 for Windows
#: Hello. No EdDSA, because the loader does not check that the key is a point.
KEY_ALGORITHMS = [
    COSEAlgorithmIdentifier.ECDSA_SHA_256,
    COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256,
]
#: The name of P-256 in ``cryptography``, and the size of an RSA key.
_P256 = "secp256r1"
_RSA_BITS = range(2048, 8192 + 1)

#: The random user id of WebAuthn. It says nothing about the person.
_HANDLE_BYTES = 32
#: The limit of WebAuthn, and of the table.
_CREDENTIAL_ID_BYTES = 1023


@dataclass(frozen=True)
class Refused:
    """No. The answer is 401 with one body, and 409 when *full* is true."""

    #: The address of a person whom we know, or ``None``.
    known: str | None
    #: One word of the fixed list of the spec (§7).
    why: str
    #: The person has :data:`MAX_PASSKEYS` passkeys.
    full: bool = False
    #: The class of the error that the library raised, or some fixed words.
    fault: str | None = None


@dataclass(frozen=True)
class SignedIn:
    """A new session. The token exists one time, here."""

    token: str = field(repr=False)
    expires_at: datetime
    operator_id: str
    email: str
    role: str


@dataclass(frozen=True)
class Added:
    """One more passkey of a person who has a session."""

    passkey: dict[str, Any]


# ── Who asks for a new passkey (routes 3 and 4) ─────────────────────────────


@dataclass(frozen=True)
class _Caller:
    """A person who may add a passkey now. The staff row stays locked."""

    person: dict[str, Any]
    passkeys: list[dict[str, Any]]
    #: True with a set-up ticket: this passkey is the first one.
    first: bool


def _caller(conn: Connection, token: str) -> _Caller | Refused:
    """The person of a set-up ticket or of a fresh session, locked."""
    split = split_key(token)
    if split is not None and is_setup_ticket(split[0]):
        return _by_ticket(conn, *split)
    if split is not None and is_operator_session(split[0]):
        return _by_session(conn, *split)
    return Refused(None, "state")


def _by_ticket(conn: Connection, prefix: str, secret: str) -> _Caller | Refused:
    found = store.operator_ticket_by_prefix(conn, prefix)
    if found is None or not verify_secret(secret, str(found["key_hash"])):
        return Refused(None, "state")
    person = store.operator_lock_by_id(conn, str(found["operator_id"]))
    # Again, because another route can have used the ticket during the wait. The
    # removal of old rows can also delete it, and it takes no lock of the person.
    ticket = store.operator_ticket_by_prefix(conn, prefix)
    if person is None or ticket is None:
        return Refused(None, "state")
    passkeys = store.operator_passkeys_live(conn, str(person["id"]))
    email = str(person["email"])
    if person["status"] != "active":
        return Refused(email, "inactive")
    if passkeys or not ticket["live"]:
        return Refused(email, "state")
    if not person["window_open"]:
        return Refused(email, "window")
    return _Caller(person, passkeys, first=True)


def _by_session(conn: Connection, prefix: str, secret: str) -> _Caller | Refused:
    caller = _fresh_session(conn, lambda c: _live_session(c, prefix, secret))
    if isinstance(caller, Refused):
        return caller
    email = str(caller.person["email"])
    if not caller.passkeys:
        # A person with no passkey sets the first one up with a code and a ticket.
        return Refused(email, "state")
    if len(caller.passkeys) >= MAX_PASSKEYS:
        return Refused(email, "state", full=True, fault="the limit of passkeys")
    return caller


def _fresh_session(
    conn: Connection, read: Callable[[Connection], dict[str, Any]]
) -> _Caller | Refused:
    """The person of a session of at most :data:`FRESH_SESSION`, locked. *read* gives
    the row of the session, or raises ``SessionRejected``."""
    try:
        found = read(conn)
        person = store.operator_lock_by_id(conn, str(found["operator_id"]))
        session = read(conn)  # again, after the wait
    except operator_sessions.SessionRejected:
        return Refused(None, "state")
    if person is None:  # a foreign key holds the row, so this does not come
        return Refused(None, "state")
    email = str(person["email"])
    if datetime.now(UTC) - session["issued_at"] > FRESH_SESSION:
        return Refused(email, "state")
    if store.operator_session_touch(
        conn, str(session["id"]), idle=operator_sessions.idle_ttl()
    ) != 1:
        return Refused(email, "state")
    passkeys = store.operator_passkeys_live(conn, str(person["id"]))
    return _Caller(person, passkeys, first=False)


def _live_session(conn: Connection, prefix: str, secret: str) -> dict[str, Any]:
    row = store.operator_session_by_prefix(conn, prefix)
    operator_sessions.verify(row, secret=secret, now=datetime.now(UTC))
    if row is None:  # `verify` refused it already
        raise operator_sessions.SessionRejected("invalid session")
    return row


# ── Routes 3 and 4: set up a passkey ────────────────────────────────────────


def enrol_options(config: SigninConfig, token: str) -> dict[str, Any] | Refused:
    """Route 3. The creation options, with a new challenge for this caller."""
    with get_engine().begin() as conn:
        caller = _caller(conn, token)
        if isinstance(caller, Refused):
            return caller
        operator_id, email = str(caller.person["id"]), str(caller.person["email"])
        handle = store.operator_user_handle(
            conn, operator_id, new=secrets.token_bytes(_HANDLE_BYTES)
        )
        options = generate_registration_options(
            rp_id=config.rp_id,
            rp_name=config.brand_name,
            user_id=handle,
            user_name=email,
            timeout=CHALLENGE_LIFE_S * 1000,
            attestation=AttestationConveyancePreference.NONE,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
            supported_pub_key_algs=KEY_ALGORITHMS,
            exclude_credentials=[
                PublicKeyCredentialDescriptor(
                    id=bytes(row["credential_id"]),
                    transports=[AuthenticatorTransport(t) for t in row["transports"]],
                )
                for row in caller.passkeys
            ],
        )
        key = operator_code.caller_hash(config, token)
        store.operator_challenges_end(conn, operator_id, flow_hash=key)  # one open challenge
        store.operator_challenge_insert(
            conn,
            purpose="register",
            flow_hash=key,
            challenge=options.challenge,
            operator_id=operator_id,
            life_s=CHALLENGE_LIFE_S,
        )
    return options_to_json_dict(options)


def enrol(
    config: SigninConfig,
    token: str,
    *,
    credential: dict[str, Any],
    label: str,
    ip: str | None,
    user_agent: str | None,
) -> SignedIn | Added | Refused:
    """Route 4. One passkey row, and with a ticket the session too, in ONE
    transaction. The first passkey ends each other way in of that person."""
    with get_engine().begin() as conn:
        caller = _caller(conn, token)
        if isinstance(caller, Refused):
            return caller
        operator_id, email = str(caller.person["id"]), str(caller.person["email"])
        key = operator_code.caller_hash(config, token)
        challenge = store.operator_challenge_open(conn, purpose="register", flow_hash=key)
        if challenge is None:
            return Refused(email, "challenge")
        new = _check_new(config, credential, challenge)
        fault, made = "a known credential", None
        if isinstance(new, str):
            fault = new
        else:  # `None` when somebody has this credential id already
            made = store.operator_passkey_insert(conn, operator_id=operator_id, label=label, **new)
        if made is None:
            store.operator_challenges_end(conn, operator_id, flow_hash=key)
            return Refused(email, "passkey", fault=fault)

        if caller.first:
            store.operator_window_close(conn, operator_id)
            store.operator_signin_stop(
                conn, operator_id, address_hash=operator_code.address_hash(email)
            )
        store.operator_challenges_end(conn, operator_id, flow_hash=None if caller.first else key)
        _staff_record(
            conn,
            "operator.passkey_added",
            {"passkey_id": str(made["id"]), "label": label},
            email,
        )
        if caller.first:
            return _open_session(
                conn,
                caller.person,
                method="setup",
                passkey_id=str(made["id"]),
                ip=ip,
                user_agent=user_agent,
            )
    return Added(made)


def _is_good_key(public_key: bytes) -> bool:
    """ES256 on P-256, or RS256 with a key of 2048 to 8192 bits. It raises for a key
    that does not load.

    ⚠️ The library reads the algorithm and the numbers of a new key, and it does not
    load the key before a sign-in. It has no smallest size. A short RSA key is one
    that a stranger can forge. So this loads the key with the two calls of the
    library's own sign-in check, and reads the size from the loaded key.
    """
    said = decode_credential_public_key(public_key)
    key: Any = decoded_public_key_to_cryptography(said)
    if isinstance(said, DecodedEC2PublicKey):
        return said.alg == COSEAlgorithmIdentifier.ECDSA_SHA_256 and key.curve.name == _P256
    if isinstance(said, DecodedRSAPublicKey):
        return (
            said.alg == COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256
            and key.key_size in _RSA_BITS
        )
    return False


def _check_new(
    config: SigninConfig, credential: dict[str, Any], challenge: bytes
) -> dict[str, Any] | str:
    """The columns of the new passkey, or the class of the library's error.

    ⚠️ EACH error refuses. The answer comes from outside, and the library can
    raise an error that is not its own for a value that nobody expected.

    """
    try:
        said = parse_registration_credential_json(credential)
        good = verify_registration_response(
            credential=said,
            expected_challenge=challenge,
            expected_rp_id=config.rp_id,
            expected_origin=config.origin,
            require_user_verification=True,
            supported_pub_key_algs=KEY_ALGORITHMS,
        )
        good_key = _is_good_key(good.credential_public_key)
    except Exception as exc:
        return type(exc).__name__
    if not good_key:
        return "a key that is not permitted"
    if len(good.credential_id) > _CREDENTIAL_ID_BYTES:
        return "a credential id that is too long"
    return {
        "credential_id": good.credential_id,
        "public_key": good.credential_public_key,
        "sign_count": good.sign_count,
        "transports": sorted({t.value for t in said.response.transports or ()}),
        "aaguid": good.aaguid,
        "backup_eligible": good.credential_device_type is CredentialDeviceType.MULTI_DEVICE,
        "backup_state": good.credential_backed_up,
    }


# ── Routes 5 and 6: sign in with a passkey ──────────────────────────────────


def signin_options(config: SigninConfig) -> dict[str, Any]:
    """Route 5. It takes no address and it reads no person, so each caller gets
    the same form of answer. The browser shows the person its own passkeys."""
    flow = secrets.token_urlsafe(32)
    options = generate_authentication_options(
        rp_id=config.rp_id,
        timeout=CHALLENGE_LIFE_S * 1000,
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    with get_engine().begin() as conn:
        store.operator_challenge_insert(
            conn,
            purpose="signin",
            flow_hash=operator_code.flow_hash(config, flow),
            challenge=options.challenge,
            operator_id=None,
            life_s=CHALLENGE_LIFE_S,
        )
    return {"flow": flow, "options": options_to_json_dict(options)}


def sign_in(
    config: SigninConfig,
    *,
    flow: str,
    credential: dict[str, Any],
    ip: str | None,
    user_agent: str | None,
) -> SignedIn | Refused:
    """Route 6. A correct answer of a live passkey of an active person gives a
    session. Each answer uses the challenge, also a wrong one.

    ⚠️ The same four statements run for an unknown passkey and for a known one, up
    to the compare. Do not return before them.
    """
    try:
        said = parse_authentication_credential_json(credential)
    except Exception:  # each error refuses, as in `_check_new`
        said = None
    with get_engine().begin() as conn:
        owner = store.operator_passkey_owner(conn, said.raw_id if said else b"")
        person = store.operator_lock_by_id(conn, str(owner["operator_id"]) if owner else None)
        passkey = store.operator_passkey_lock(conn, str(owner["id"]) if owner else None)
        challenge = store.operator_challenge_use(
            conn, purpose="signin", flow_hash=operator_code.flow_hash(config, flow)
        )
        if said is None or person is None:
            return Refused(None, "passkey")
        email = str(person["email"])
        if person["status"] != "active":
            return Refused(email, "inactive")
        if passkey is None:  # an admin or the person removed it
            return Refused(email, "passkey")
        if challenge is None:
            return Refused(email, "challenge")
        handle = said.response.user_handle
        if not handle or handle != person["passkey_user_handle"]:
            return Refused(email, "handle")
        good = _check_known(config, said, challenge, passkey, email)
        if isinstance(good, Refused):
            return good
        sign_count, backup_state = good
        store.operator_passkey_used(
            conn, str(passkey["id"]), sign_count=sign_count, backup_state=backup_state
        )
        return _open_session(
            conn,
            person,
            method="passkey",
            passkey_id=str(passkey["id"]),
            ip=ip,
            user_agent=user_agent,
        )


def _check_known(
    config: SigninConfig,
    said: AuthenticationCredential,
    challenge: bytes,
    passkey: dict[str, Any],
    email: str,
) -> tuple[int, bool] | Refused:
    """The new counter and the backup state, or the refusal.

    The LIBRARY has the rule of the counter: 0 after 0 passes, and each other
    number must go up. Its error does not say which check failed, and it reads
    the counter before the signature. So a second call with the stored counter 0
    tells the two apart: when that one passes, only the counter was wrong. That
    second call changes a word of the record, and never the refusal.
    """

    def verify(stored: int) -> tuple[int, bool] | str:
        try:
            if not _is_good_key(bytes(passkey["public_key"])):  # a later change of the list
                return "a key that is not permitted"
            good = verify_authentication_response(
                credential=said,
                expected_challenge=challenge,
                expected_rp_id=config.rp_id,
                expected_origin=config.origin,
                credential_public_key=bytes(passkey["public_key"]),
                credential_current_sign_count=stored,
                require_user_verification=True,
            )
        except Exception as exc:  # each error refuses, as in `_check_new`
            return type(exc).__name__
        return good.new_sign_count, good.credential_backed_up

    stored = int(passkey["sign_count"])
    good = verify(stored)
    if not isinstance(good, str):
        return good
    only_the_counter = stored > 0 and not isinstance(verify(0), str)
    return Refused(email, "counter" if only_the_counter else "passkey", fault=good)


# ── Route 8: remove one of mine ─────────────────────────────────────────────


def remove(session_id: str, passkey_id: str) -> Literal["removed", "old session", "unknown", "last"]:
    """Route 8. The person removes one of the own passkeys, while one stays. The
    sessions that this passkey made end too, also the one that asks.

    ⚠️ The count of passkeys comes after the lock of the staff row. So two removals
    at the same time never leave a person with none.
    """

    def read(conn: Connection) -> dict[str, Any]:
        row = store.operator_session_by_id(conn, session_id)
        operator_sessions.verify_again(row, now=datetime.now(UTC))
        assert row is not None  # `verify_again` refused it already
        return row

    with get_engine().begin() as conn:
        caller = _fresh_session(conn, read)
        if isinstance(caller, Refused):
            return "old session"
        # The same answer for a removed one, for one of another person and for none.
        gone = next((p for p in caller.passkeys if str(p["id"]) == passkey_id), None)
        if gone is None:
            return "unknown"
        if len(caller.passkeys) == 1:
            return "last"
        operator_id = str(caller.person["id"])
        ended = store.operator_passkey_sessions_end(conn, operator_id, passkey_id)
        store.operator_passkey_remove(conn, operator_id, only=passkey_id, removed_by=operator_id)
        _staff_record(
            conn,
            "operator.passkey_removed",
            {"passkey_id": passkey_id, "label": gone["label"], "sessions_ended": ended},
            str(caller.person["email"]),
        )
    return "removed"


# ── The session, the records, and what comes after the answer ───────────────


def _open_session(
    conn: Connection,
    person: dict[str, Any],
    *,
    method: str,
    passkey_id: str,
    ip: str | None,
    user_agent: str | None,
) -> SignedIn:
    """The session of a person whose authenticator gave a correct answer."""
    issued = operator_sessions.issue(now=datetime.now(UTC))
    operator_id, email, role = str(person["id"]), str(person["email"]), str(person["role"])
    store.operator_session_insert(
        conn,
        operator_id=operator_id,
        prefix=issued.prefix,
        key_hash=issued.key_hash,
        expires_at=issued.expires_at,
        ip=ip,
        user_agent=user_agent,
        auth_method=method,
        passkey_id=passkey_id,
    )
    _staff_record(conn, "operator.signin", {"role": role, "method": method}, email)
    return SignedIn(issued.token, issued.expires_at, operator_id, email, role)


def _staff_record(conn: Connection, action: str, detail: dict[str, Any], email: str) -> None:
    """A record of a person whom a correct answer of an authenticator proved, now or
    at the start of the session. *email* is the address of the locked staff row."""
    write_audit(
        conn,
        None,
        action,
        detail,
        actor=Actor(email, "staff"),
        target_kind="operator",
        target_id=email,
    )


def after_refusal(refused: Refused, step: str, client: str) -> None:
    """The part of a refusal that comes after the answer: one log line, and for a
    person whom we know one record. The limit of passkeys is no refused sign-in, so
    it writes the line only.

    Routes 3 and 4 have no limit of calls. So the holder of a dead ticket or of an
    old session gets one record a minute for each reason, and each call its line.
    """
    _log.warning(
        "operator.signin_refused step=%s why=%s fault=%s client=%s",
        step,
        refused.why,
        refused.fault or "-",
        client,
    )
    if refused.known is not None and not refused.full:
        enrols = step in ("register", "register-options")
        operator_code._note(
            "operator.signin_refused",
            {"why": refused.why},
            refused.known,
            once=f"enrol {refused.why} {refused.known}" if enrols else None,
        )
