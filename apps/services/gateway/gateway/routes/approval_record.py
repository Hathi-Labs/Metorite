"""The ``approval.record`` Action Broker handler: a plain human approval.

A company needs approvals that only record a decision, such as a purchase
order, a leave, a discount or an overtime request (task 6287, AROH-DEMO S4b).
Before this handler, such a row got "no handler registered" on Approve, and
the row went to ``failed``.

What it does, and what it does not do:

* **It records the decision and calls nothing outside.** The handler reads
  only ``proposal.payload``, ``proposal.target`` and ``proposal.actor``. It
  calls no tool, sends no mail, opens no network connection, writes no table
  and calls no other app. This module imports only the standard library and
  the broker registry.
* **Approve** goes through ``action_broker.approve``. That marks the row
  ``approved``, runs this handler through ``execute``, and then marks the row
  ``applied`` with this handler's answer in ``pending_actions.result``.
* **Decline** goes through ``action_broker.reject``. It marks the row
  ``rejected`` and runs no handler, so this module has no Decline code.
* **Who and when come from approve and reject**, never from the payload.
  Each stamps ``reviewed_by`` from the session and ``reviewed_at`` as
  ``now()``. ``execute`` writes the approver as ``payload.member`` on the
  ``execute:approval.record`` audit row. ``reject`` writes the
  ``action_rejected`` audit row. Those rows are the normal events. This
  module adds no event channel.
* **The tenant is the bound one (R5).** The broker reads and writes
  ``pending_actions`` through ``acb_graph.tenant_session(current_tenant())``.
  This handler opens no session and reads no tenant of its own.
* **It needs a person.** A proposal whose authority does not give
  ``needs_approval`` (``suggest+apply`` with ``destructive=False``, or
  ``autonomous``) gets ``ok: False``, so ``submit`` cannot record an
  approval that no person made. A proposer uses ``authority="suggest"``.
* **It does not fail on an odd payload.** An unknown ``kind`` is recorded as
  given. A missing kind or summary records ``None``. An ``args`` that is not a
  dict records ``{}``. Each text field has a cap, and ``args`` over
  ``ARGS_MAX_BYTES`` of JSON records ``{}`` with ``args_truncated: True``. So
  a large payload cannot make the ``result`` column large.

The payload of the proposer (S4, task 6283) is
``{"kind": str, "summary": str, "args": dict}``, with an optional
``"note": str``. The target is such as ``po:PO-2026-0412``, and the actor is
such as ``agent:procurement``.

Fence: ``tests/unit/test_approval_record_handler.py``. It covers Approve,
Decline, odd payloads, no outbound call, the imports of this module and the
wiring in ``main.py``.
"""

from __future__ import annotations

import json
from typing import Any

#: The action name. The broker registry is flat and shared, so the name has a
#: namespace.
ACTION = "approval.record"

#: The caps of the recorded fields, in characters.
KIND_MAX = 80
SUMMARY_MAX = 280
TARGET_MAX = 200
ACTOR_MAX = 200
NOTE_MAX = 1000
#: The most bytes of JSON that the recorded ``args`` can take.
ARGS_MAX_BYTES = 4096


def _text(value: Any, cap: int) -> str | None:
    """A capped string of ``value``, or ``None`` when it is missing or empty."""
    if value is None:
        return None
    text = value if isinstance(value, str) else str(value)
    text = text.strip()
    return text[:cap] if text else None


def _args(value: Any) -> tuple[dict[str, Any], bool]:
    """The JSON-safe ``args`` to record, and whether the cap dropped them."""
    if not isinstance(value, dict):
        return {}, False
    try:
        encoded = json.dumps(value, default=str, sort_keys=True)
    except (TypeError, ValueError):
        return {}, False
    if len(encoded.encode("utf-8")) > ARGS_MAX_BYTES:
        return {}, True
    return json.loads(encoded), False


async def _record_handler(proposal: Any) -> dict[str, Any]:
    """Record a plain human approval. ``execute`` calls this on Approve.

    It is pure. It reads the proposal and returns the record. The broker
    persists the record on the row and stamps who and when. It never raises
    on an odd payload.

    **It refuses when no person had to decide.** This record says "a person
    approved". A proposal whose authority and ``destructive`` flag give a
    disposition other than ``needs_approval`` can reach ``execute`` through
    ``submit`` with no person, for example ``suggest+apply`` with
    ``destructive=False``, or ``autonomous``. Then the handler answers
    ``ok: False``, and the broker reads a failure. The check recomputes the
    disposition from the authority, so it does not trust the ``disposition``
    column of a row. A proposer uses ``authority="suggest"``.
    """
    from action_broker.broker import AuthorityTier, Disposition, decide_disposition

    try:
        tier = AuthorityTier(getattr(proposal, "authority", None))
        needs_person = decide_disposition(
            tier, destructive=bool(getattr(proposal, "destructive", True)),
        ) == Disposition.NEEDS_APPROVAL
    except ValueError:
        needs_person = False
    if not needs_person:
        return {"ok": False, "error": f"{ACTION} records a decision of a person, "
                                      "so it needs the authority 'suggest'"}

    payload = getattr(proposal, "payload", None)
    if not isinstance(payload, dict):
        payload = {}
    args, truncated = _args(payload.get("args"))
    record: dict[str, Any] = {
        "ok": True,
        "recorded": True,
        "decision": "approved",
        "kind": _text(payload.get("kind"), KIND_MAX),
        "summary": _text(payload.get("summary"), SUMMARY_MAX),
        "target": _text(getattr(proposal, "target", None), TARGET_MAX),
        "proposed_by": _text(getattr(proposal, "actor", None), ACTOR_MAX),
        "args": args,
    }
    if truncated:
        record["args_truncated"] = True
    note = payload.get("note")
    if isinstance(note, str) and note.strip():
        record["note"] = note.strip()[:NOTE_MAX]
    return record


def register_handlers() -> None:
    """Idempotent registration. ``main.py`` calls this once at start."""
    from action_broker.broker import register_action_handler

    register_action_handler(ACTION, _record_handler)
