"""The alarm on the shared operator key: one record of each use, and a limit on
wrong keys.

Spec: ``operator_signin_and_record.md`` §5.2 · §7.1 done-whens 8 to 11. Task 6969.

:func:`customer_console.auth.require_operator` calls this module. The shared key
bypasses the role matrix and names nobody, so each use must leave a mark.

* **A use** writes one ``operator.breakglass`` row. A route (its method and its
  template) writes at most one row in a minute, so a page that polls cannot
  bury the log. The row of the act itself (``credits.grant``, ...) does not
  change.
* **A wrong key** counts. The sixth in a minute answers 429, and one
  ``operator.key_limited`` row a minute says so.

⚠️ **The limit is ONE bucket for the whole box.** The Console binds to
127.0.0.1, so each caller has the same address and a limit for each address
would be the same thing. We do not read ``X-Forwarded-For``: the caller writes
that header. The bucket cannot lock a person out, because the caller compares
the key BEFORE it asks this module. A correct key never gets here.

⚠️ **In process, on purpose.** The Console has no Redis, and the unit runs one
worker. A restart forgets the marks, and the cost of that is one more row.

⚠️ **A record can never fail a request.** :func:`_record` swallows each error,
and it waits at most half a second for a lock.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import text

from customer_console.audit import Actor, write_audit
from customer_console.db import get_engine
from customer_console.operator_activity import BREAKGLASS_USE

__all__ = [
    "KEY_LIMITED",
    "WINDOW_SECONDS",
    "WRONG_KEYS_ALLOWED",
    "announce_use",
    "refuse_wrong_key",
    "reset",
    "route_template",
]

_log = logging.getLogger("platform.auth")

KEY_LIMITED = "operator.key_limited"
#: Who writes the row of a limit hit. No person proved a key, so no name.
SYSTEM_ACTOR = Actor("system", "system")

WINDOW_SECONDS = 60.0
WRONG_KEYS_ALLOWED = 5
#: The most marks that we keep. A mark is a method and a route TEMPLATE, never
#: a URL. For ``operator_code`` it is a word and the address of a KNOWN person,
#: never of a stranger. So the number of routes and of staff bounds it, and this
#: number is a backstop.
MAX_MARKS = 2048

_lock = threading.Lock()
_marks: dict[str, float] = {}
_wrong: deque[float] = deque(maxlen=WRONG_KEYS_ALLOWED)


def _now() -> float:
    """The clock of the marks. A name of its own, so a test can move it."""
    return time.monotonic()


def reset() -> None:
    """Forget each mark and each wrong key. For tests (``tests/conftest.py``)."""
    with _lock:
        _marks.clear()
        _wrong.clear()


def route_template(request: Request) -> str:
    """The matched route TEMPLATE. Never the URL, which can hold an address."""
    return getattr(request.scope.get("route"), "path", None) or "(no route)"


def _claim(mark: str) -> float | None:
    """Take the minute of *mark*. ``None`` when another call holds it."""
    now = _now()
    with _lock:
        held = _marks.get(mark)
        if held is not None and now - held < WINDOW_SECONDS:
            return None
        if held is None and len(_marks) >= MAX_MARKS:
            for old in [m for m, at in _marks.items() if now - at >= WINDOW_SECONDS]:
                del _marks[old]
            if len(_marks) >= MAX_MARKS:
                del _marks[min(_marks, key=_marks.__getitem__)]
        _marks[mark] = now
    return now


#: The two texts of Postgres that name a table and hold no value. The driver
#: gives no ``table_name`` for these two faults. An address fits no name here.
_NAMED_TABLE = re.compile(
    r'(?:relation "(\w+(?:\.\w+)?)" does not exist|permission denied for table (\w+))', re.ASCII
)
_CONNECTION_KINDS = (
    ("connection refused", "refused"),
    ("authentication failed", "auth"),
    ("timeout", "timeout"),
    ("timed out", "timeout"),
)


def fault_words(exc: BaseException) -> str:
    """What a log line may say about a fault of the database.

    The class, the SQLSTATE, and the names of the table and of the constraint.
    ⚠️ Never the text of the error, the statement or a parameter, because each
    one can hold the address of a person.
    """
    orig = getattr(exc, "orig", None) or exc
    words = [type(orig).__name__]
    state = getattr(orig, "sqlstate", None)
    if state:
        diag = getattr(orig, "diag", None)
        table = getattr(diag, "table_name", None)
        if not table and state in ("42P01", "42501"):
            named = _NAMED_TABLE.fullmatch(getattr(diag, "message_primary", None) or "")
            table = named and (named[1] or named[2])
        said = (("sqlstate", state), ("table", table),
                ("constraint", getattr(diag, "constraint_name", None)))
        words += [f"{name}={value}" for name, value in said if value]
    elif orig is not exc:  # an error of the driver with no SQLSTATE: the connection
        text_ = str(orig).lower()
        words += [f"connection={kind}" for sign, kind in _CONNECTION_KINDS if sign in text_][:1]
    return " ".join(words)


def _record(
    action: str,
    detail: dict[str, Any],
    *,
    actor: Actor,
    mark: str | None,
    target_kind: str,
    target_id: str,
) -> None:
    """Write one row for *mark* in a minute, on its OWN connection.

    Its own connection, because a request that ends in a refusal rolls its
    transaction back, and the use still happened. With no *mark*, each call
    writes. ``operator_code`` writes its records here too, after the answer.
    """
    claimed = _claim(mark) if mark is not None else None
    if mark is not None and claimed is None:
        return
    try:
        with get_engine().begin() as conn:
            # A migration that holds the table must not hold a read.
            conn.execute(text("SET LOCAL lock_timeout = '500ms'"))
            write_audit(
                conn,
                None,
                action,
                detail,
                actor=actor,
                target_kind=target_kind,
                target_id=target_id,
            )
    except Exception as exc:  # see the module note: a record never fails a request
        # Give the minute back, or a failed insert would hide the next use too.
        with _lock:
            if mark is not None and _marks.get(mark) == claimed:
                del _marks[mark]
        _log.warning("operator.record_failed %s %s", action, fault_words(exc))


def announce_use(request: Request, *, actor: str, alert_to: str) -> None:
    """Say that somebody used the shared key: one log line, and one row a minute.

    ⚠️ The facts are in the MESSAGE. The service has no formatter that prints
    ``extra``, so a log alert on ``extra`` reads an empty line.
    """
    method, path = request.method, route_template(request)
    _log.warning(
        "operator.breakglass %s %s", method, path,
        extra={"bg_method": method, "bg_path": path, "bg_alert_to": alert_to},
    )
    _record(
        BREAKGLASS_USE, {"method": method, "path": path},
        actor=Actor(actor, "breakglass"), mark=f"use {method} {path}",
        target_kind="route", target_id=f"{method} {path}",
    )


def refuse_wrong_key(request: Request) -> HTTPException:
    """Count one wrong key, and return the refusal to raise: 401, or 429.

    Call it only AFTER the compare said no. That order is the whole promise
    that a correct key passes while somebody else guesses.

    A call over the limit does not count again. So the bucket opens one minute
    after the last counted key, and a caller in a loop cannot hold it shut.
    """
    now = _now()
    with _lock:
        while _wrong and now - _wrong[0] >= WINDOW_SECONDS:
            _wrong.popleft()
        limited = len(_wrong) >= WRONG_KEYS_ALLOWED
        if not limited:
            _wrong.append(now)
    if not limited:
        return HTTPException(status_code=401, detail="Unauthorized")

    method, path = request.method, route_template(request)
    _log.warning("operator.key_limited %s %s", method, path)
    _record(
        KEY_LIMITED, {"method": method, "path": path},
        actor=SYSTEM_ACTOR, mark="key limited",
        target_kind="route", target_id=f"{method} {path}",
    )
    return HTTPException(
        status_code=429,
        detail="Too many wrong keys. Wait one minute.",
        headers={"Retry-After": str(int(WINDOW_SECONDS))},
    )
