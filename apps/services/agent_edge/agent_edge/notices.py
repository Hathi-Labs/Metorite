"""The notices of a running agent, as the edge shows them (WS-MCP SW-64).

Spec: ``project-docs/specs/agent_coordination.md`` §3.11.1 "The notice
channel" and §5.11 SW-64. Task 5462.

The gateway adds ``notices`` to five answers that the run's own agent reads:
the activity POST (``post_agent_activity`` and ``ask_on_task``), the claim,
the runs list of ``my_work`` and the task runs read of ``get_task_context``.
The edge reads no flag. It passes ``notices`` on only when the gateway sends
the key, so with ``AGENT_NOTICES_ORGS`` off each result is as it was. It adds
no gateway call.

Each notice leaves in a pinned shape. The body and the name of the sender are
free text that a person wrote, so each leaves as ``untrusted_text`` (§9.4).
The ids leave only in the shape of an id, the kind only as one of
:data:`NOTICE_KINDS`, and the address of the sender only in the shape of an
address. ``tools.py`` stays the one module that maps a whole gateway answer
(EA3-9). It calls these helpers for the one key.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from acb_common.door_values import untrusted

#: The key of a result that holds the notices, and the key of a ``my_work``
#: row that holds the count of the unread notices of its run.
NOTICES_KEY = "notices"
UNREAD_KEY = "unread_notices"
#: The kinds of ``pm_agent_run_notices`` (migration 655). A copy of
#: ``agent_notices.NOTICE_KINDS``, pinned equal by ``test_agent_notices_r8.py``.
NOTICE_KINDS: tuple[str, ...] = ("steer", "pause", "watch", "request", "task_changed")
#: The most notices on one answer (``agent_notices.NOTICES_MAX``).
NOTICES_MAX = 3

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
#: An address that may leave as a plain string: no space, one @, and at most
#: 254 characters. Any other value leaves as ``untrusted_text``.
_ADDRESS_RE = re.compile(r"[^\s@]{1,64}@[^\s@]{1,189}")

_UNTRUSTED: dict[str, Any] = {
    "type": "object",
    "properties": {"untrusted_text": {"type": "string"}},
    "required": ["untrusted_text"],
    "additionalProperties": False,
}
_ID_OR_NULL: dict[str, Any] = {"type": ["string", "null"]}

#: One notice on a result. Every key is always there.
NOTICE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "run_id": {"type": "string"},
        "kind": {"type": "string", "enum": list(NOTICE_KINDS)},
        "body": _UNTRUSTED,
        "sender": {"anyOf": [{"type": "string"}, _UNTRUSTED, {"type": "null"}]},
        "sender_name": {"anyOf": [_UNTRUSTED, {"type": "null"}]},
        "sender_run_id": _ID_OR_NULL,
        "created_at": _ID_OR_NULL,
    },
    "required": ["id", "run_id", "kind", "body", "sender", "sender_name",
                 "sender_run_id", "created_at"],
    "additionalProperties": False,
}
#: The ``notices`` key of a result: at most :data:`NOTICES_MAX`, oldest first.
NOTICES_SCHEMA: dict[str, Any] = {
    "type": "array", "maxItems": NOTICES_MAX, "items": NOTICE_SCHEMA}
#: The ``unread_notices`` key of a ``my_work`` row.
UNREAD_SCHEMA: dict[str, Any] = {"type": "integer", "minimum": 0}


def _uuid(value: Any) -> str | None:
    if isinstance(value, str) and _UUID_RE.fullmatch(value.lower()):
        return value.lower()
    return None


def _sender(value: Any) -> str | dict[str, str] | None:
    if not isinstance(value, str) or not value:
        return None
    if len(value) <= 254 and _ADDRESS_RE.fullmatch(value):
        return value
    return untrusted(value)


def notice(raw: Any) -> dict[str, Any] | None:
    """One notice of the gateway, in the pinned shape, or ``None`` for a row
    of the wrong shape. The body and the sender name are ``untrusted_text``."""
    if not isinstance(raw, Mapping):
        return None
    notice_id, run_id = _uuid(raw.get("id")), _uuid(raw.get("run_id"))
    kind, body = raw.get("kind"), raw.get("body")
    if notice_id is None or run_id is None or kind not in NOTICE_KINDS:
        return None
    if not isinstance(body, str) or not body:
        return None
    name = raw.get("sender_name")
    created = raw.get("created_at")
    return {
        "id": notice_id,
        "run_id": run_id,
        "kind": kind,
        "body": untrusted(body),
        "sender": _sender(raw.get("sender_email")),
        "sender_name": untrusted(name) if isinstance(name, str) and name else None,
        "sender_run_id": _uuid(raw.get("sender_run_id")),
        "created_at": created if isinstance(created, str) else None,
    }


def notices_of(body: Any) -> list[dict[str, Any]] | None:
    """The ``notices`` of a gateway answer, shaped, or ``None`` when the
    answer has no such key: the result then has no key either."""
    if not isinstance(body, Mapping) or NOTICES_KEY not in body:
        return None
    raw = body.get(NOTICES_KEY)
    if not isinstance(raw, list):
        return None
    shaped = (notice(r) for r in raw)
    return [n for n in shaped if n is not None][:NOTICES_MAX]


def unread_of(body: Any) -> int | None:
    """The ``unread_notices`` of a runs row of the gateway, or ``None``."""
    if not isinstance(body, Mapping):
        return None
    value = body.get(UNREAD_KEY)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def put_notices(result: dict[str, Any], found: list[dict[str, Any]] | None) -> None:
    """Put the shaped *found* on *result*, or nothing when it is ``None``."""
    if found is not None:
        result[NOTICES_KEY] = found


def add_notices(result: dict[str, Any], body: Any) -> None:
    """Put ``notices`` on *result* when the gateway answer *body* holds it."""
    put_notices(result, notices_of(body))


def add_row_notices(item: dict[str, Any], run: Any) -> None:
    """Put ``unread_notices`` and ``notices`` on a ``my_work`` row when the
    gateway row of its run holds them."""
    unread = unread_of(run)
    if unread is not None:
        item[UNREAD_KEY] = unread
    add_notices(item, run)


def add_rows_notices(items: list[dict[str, Any]], runs: Mapping[str, Any]) -> None:
    """:func:`add_row_notices` for each ``my_work`` row whose task has a run
    in *runs*, the gateway rows by task id."""
    for item in items:
        run = runs.get(item.get("task_id"))
        if run is not None:
            add_row_notices(item, run)


__all__ = [
    "NOTICES_KEY",
    "NOTICES_MAX",
    "NOTICES_SCHEMA",
    "NOTICE_KINDS",
    "NOTICE_SCHEMA",
    "UNREAD_KEY",
    "UNREAD_SCHEMA",
    "add_notices",
    "add_row_notices",
    "add_rows_notices",
    "notice",
    "notices_of",
    "put_notices",
    "unread_of",
]
