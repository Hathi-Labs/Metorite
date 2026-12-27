"""The WhatsApp conversation run (WS-WB WB-46b-1, task 6518).

Spec: ``project-docs/specs/whatsapp_bots.md`` §14.3, "WB-46b. The second
design pass". A conversation workflow has a node ``wait_for_message``. Its run
carries ``workflow_runs.conversation_key``, and the unique index of the
migration lets one run of a key live at a time.

This module owns four things: the key, the hold of the node, the four ids of a
message, and the scan that ends a run that nobody can continue. ``service.py`` starts and resumes
the run. No text, no name and no phone of a contact is here. Nothing here
sends.

Fence: ``tests/unit/test_channel_events_r8.py`` (R8).
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass
from typing import Any

from gateway.routes.workflows.core import (
    _log,
    _tenant_session,
    publish_workflow_activity,
)
from gateway.routes.workflows.engine.runner import RUN_TIMEOUT_SECS
from sqlalchemy import text

NODE_TYPE = "wait_for_message"
#: The ``workflow_run_pauses.reason`` of the node.
REASON = "message"
#: The variable that holds the ids of the last message of a resumed run.
VARIABLE = "channel_message"
#: The ``workflow_runs.error`` of a run that waited past its idle time.
TIMED_OUT = "timed_out"
#: The error of a keyed run that a crash left with no way on.
LOST_ERROR = "the platform stopped before this run could go on"
HOLD_FAILED_ERROR = "the run could not wait for the next message"

#: The trigger field of the idle time, in minutes, and its limits.
IDLE_FIELD = "idle_timeout_minutes"
IDLE_DEFAULT = 30
IDLE_MIN = 1
IDLE_MAX = 1440
#: A keyed run whose last start is older than this can no longer be alive.
LOST_AFTER_SECS = RUN_TIMEOUT_SECS + 60.0

#: The ids of a message that a run may hold, and no other key.
MESSAGE_KEYS = ("wa_event_id", "account_id", "chat_id", "message_id")


@dataclass(frozen=True, slots=True)
class Conversation:
    """The key and the idle time of one conversation run."""

    key: str
    idle_minutes: int = IDLE_DEFAULT


def is_conversation(serialized: Any) -> bool:
    """True when the version holds a ``wait_for_message`` node. Pure."""
    blocks = serialized.get("blocks") if isinstance(serialized, dict) else None
    return any(
        isinstance(b, dict) and str(b.get("type") or "") == NODE_TYPE for b in blocks or []
    )


def is_message_node(serialized: dict[str, Any], node_id: str) -> bool:
    return any(
        str(b.get("id")) == node_id and str(b.get("type") or "") == NODE_TYPE
        for b in serialized.get("blocks") or []
    )


def idle_minutes_of(value: Any) -> int:
    """The idle time of a stored value. A value out of the limits, or of a
    wrong type, reads as the default: ``crud`` refuses it at the save. Pure."""
    if isinstance(value, bool) or not isinstance(value, int):
        return IDLE_DEFAULT
    return value if IDLE_MIN <= value <= IDLE_MAX else IDLE_DEFAULT


def for_start(
    serialized: dict[str, Any], workflow_id: str, payload: dict[str, Any], config: Any,
) -> Conversation | None:
    """The conversation of a start from ``channel.message``, or None for a
    workflow with no such node. A chat id that is not a UUID gives None, so a
    foreign payload never makes a key. Pure."""
    if not is_conversation(serialized):
        return None
    try:
        chat = str(uuid.UUID(str(payload.get("chat_id") or "")))
    except ValueError:
        return None
    config = config if isinstance(config, dict) else {}
    return Conversation(key=f"wa:{workflow_id}:{chat}",
                        idle_minutes=idle_minutes_of(config.get(IDLE_FIELD)))


def message_ids(message: Any) -> dict[str, str] | None:
    """The four ids of a message, each a UUID, or None. It drops every other
    key, so no text reaches the run. Pure."""
    if not isinstance(message, dict):
        return None
    out: dict[str, str] = {}
    for key in MESSAGE_KEYS:
        try:
            out[key] = str(uuid.UUID(str(message.get(key) or "")))
        except ValueError:
            return None
    return out


# ── The hold ────────────────────────────────────────────────────────────────

_HOLD_RUN_SQL = """UPDATE workflow_runs SET status = 'paused', error = NULL,
       variables = CAST(:variables AS jsonb), node_results = CAST(:results AS jsonb),
       output = CAST(:output AS jsonb), finished_at = NULL
 WHERE id = CAST(:id AS uuid) AND status = 'running' RETURNING id"""
_HOLD_PAUSE_SQL = """INSERT INTO workflow_run_pauses (run_id, node_id, snapshot, reason, status)
VALUES (:run, :node, CAST(:snapshot AS jsonb), 'message', 'pending')"""
_HOLD_FAIL_SQL = """UPDATE workflow_runs SET status = 'failed', error = :error, finished_at = now()
 WHERE id = CAST(:id AS uuid) AND status = 'running'"""


async def hold(
    *, organization_id: str, run_id: str, node_id: str, conversation: Conversation,
    snapshot: dict[str, Any], outcome: Any,
) -> tuple[str, str | None]:
    """Pause the run on its next message, in ONE transaction: the run status
    and the pause row commit together. So no reader sees a paused run with no
    pause. It files no proposal and makes no decision.

    Returns the status and the error that the run has now. When the write
    fails, the run ends ``failed``, and its key is free. When another writer
    ended the run, nothing is written."""
    stored = {**snapshot, IDLE_FIELD: conversation.idle_minutes,
              "expires_at": time.time() + conversation.idle_minutes * 60}
    try:
        async with _tenant_session(organization_id) as db:
            moved = (await db.execute(text(_HOLD_RUN_SQL), {
                "id": run_id,
                "variables": json.dumps(outcome.state, default=str),
                "results": json.dumps(outcome.node_results, default=str),
                "output": json.dumps(outcome.outputs, default=str),
            })).fetchone()
            if moved is None:
                return "failed", LOST_ERROR
            await db.execute(text(_HOLD_PAUSE_SQL), {
                "run": run_id, "node": node_id,
                "snapshot": json.dumps(stored, default=str)})
        return "paused", None
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # nothing committed: the run is still `running`
        _log.warning("workflows.message_hold_failed", run_id=run_id,
                     error=type(exc).__name__)
    async with _tenant_session(organization_id) as db:
        await db.execute(text(_HOLD_FAIL_SQL), {"id": run_id, "error": HOLD_FAILED_ERROR})
    return "failed", HOLD_FAILED_ERROR


def of_resume(run: Any, snapshot: dict[str, Any]) -> Conversation | None:
    """The conversation of a resumed run: the key of the run ROW, and the idle
    time of the snapshot. Any gate of a keyed run can resume it."""
    key = getattr(run, "conversation_key", None)
    if not key:
        return None
    return Conversation(key=str(key), idle_minutes=idle_minutes_of(snapshot.get(IDLE_FIELD)))


# ── The runs of one chat ─────────────────────────────────────────────────────

#: Each live run of one chat, with its pending pause. The key ends with the
#: chat id, and FORCE RLS keeps the read in the bound org.
_LIVE_RUNS_SQL = """SELECT r.id::text AS run_id, p.id::text AS pause_id, p.reason
  FROM workflow_runs r
  LEFT JOIN workflow_run_pauses p
    ON p.run_id = r.id AND p.status = 'pending' AND r.status = 'paused'
 WHERE r.conversation_key IS NOT NULL AND r.status IN ('queued', 'running', 'paused')
   AND right(r.conversation_key, 37) = ':' || CAST(:chat AS text)
 ORDER BY r.started_at, r.id"""


@dataclass(frozen=True, slots=True)
class ChatRuns:
    """The live runs of one chat, as rule 5a of the hand-over consumer reads
    them (WB-46b-2). *busy*: a run goes, or it is paused with no pending
    pause. *waiting*: ``(run_id, pause_id)`` of each run that waits for a
    message. *held*: a run waits at another gate."""

    busy: bool = False
    waiting: tuple[tuple[str, str], ...] = ()
    held: bool = False

    @property
    def any(self) -> bool:
        return bool(self.busy or self.waiting or self.held)


async def live_runs(db: Any, chat_id: str) -> ChatRuns:
    """The live runs of *chat_id*, in the caller's bound session."""
    rows = (await db.execute(text(_LIVE_RUNS_SQL), {"chat": str(chat_id)})).fetchall()
    return ChatRuns(
        busy=any(r.pause_id is None for r in rows),
        waiting=tuple((r.run_id, r.pause_id) for r in rows if r.reason == REASON),
        held=any(r.pause_id is not None and r.reason != REASON for r in rows),
    )


# ── The scan ────────────────────────────────────────────────────────────────

#: The end of a run whose approval was refused. ``runs.py`` writes the same.
REFUSED_ERROR = "approval rejected"
#: The end of a run whose approval was given, and whose resume failed or died.
#: True by the claim of ``resume_run``: one transaction settles the pause and
#: moves the run. So a pause that is still ``pending`` proves that no node
#: after THAT gate ran. The steps before it did run, and a new run does them
#: again, so the words never say only "run it again".
APPROVAL_FAILED = (
    "This run stopped at its last approval. No step after that approval ran. "
    "The steps before it ran already, so check their results before you run "
    "the workflow again."
)
#: The end of a run whose approval card was never made.
NO_CARD_ERROR = "the approval could not be sent or applied"
_CARD_ERRORS = {"rejected": REFUSED_ERROR, "failed": APPROVAL_FAILED, "approved": APPROVAL_FAILED}

_LIVE = "r.conversation_key IS NOT NULL AND r.status IN ('running', 'paused')"
#: The last start of a run: its first start, or its newest resume.
_LAST_START = (
    "GREATEST(r.started_at, (SELECT max(p.resolved_at) FROM workflow_run_pauses p "
    "WHERE p.run_id = r.id))"
)
_IS_LOST = (
    f"{_LAST_START} < now() - make_interval(secs => CAST(:secs AS double precision)) "
    "AND (r.status = 'running' OR NOT EXISTS (SELECT 1 FROM workflow_run_pauses q "
    "WHERE q.run_id = r.id AND q.status = 'pending'))"
)
_WAITING_SQL = f"""SELECT w.id AS pause_id, w.snapshot ->> 'expires_at' AS expires_at,
       r.id AS run_id, r.workflow_id, r.workflow_name
  FROM workflow_runs r JOIN workflow_run_pauses w ON w.run_id = r.id
 WHERE {_LIVE} AND r.status = 'paused' AND w.status = 'pending' AND w.reason = 'message'"""
#: A gate that nobody can pass any more: its card was refused, it was approved
#: and its resume failed, or it was never made. Only the approval of the card, or the answer of a decision
#: (``park.py``), resumes an approval pause. Without this, a run of a chat holds
#: the key of its chat for ever, and each other run reads ``paused`` in every
#: list (task 6756). So this read takes each run, with a key or with none. The
#: ``CASE`` keeps the join on the primary key of ``pending_actions``. Only the
#: newest pending pause counts, as in ``runs.py`` and ``resume_run``.
_REFUSED_SQL = """SELECT w.id AS pause_id, r.id AS run_id, r.workflow_id, r.workflow_name,
       COALESCE(a.status, '') AS card
  FROM workflow_runs r JOIN workflow_run_pauses w ON w.run_id = r.id
  LEFT JOIN pending_actions a ON a.id = CASE
       WHEN w.snapshot ->> 'action_id' ~* '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
       THEN CAST(w.snapshot ->> 'action_id' AS uuid) END
 WHERE r.status = 'paused' AND w.status = 'pending' AND w.reason = 'approval'
   AND w.snapshot ->> 'decision_id' IS NULL
   AND NOT EXISTS (SELECT 1 FROM workflow_run_pauses n WHERE n.run_id = r.id
        AND n.status = 'pending' AND n.created_at > w.created_at)
   AND (w.snapshot ->> 'action_id' IS NULL OR a.status IN ('rejected', 'failed')
        OR (a.status = 'approved' AND a.reviewed_at
            < now() - make_interval(secs => CAST(:secs AS double precision))))"""
_LOST_SQL = f"""SELECT r.id AS run_id, r.status, r.workflow_id, r.workflow_name
  FROM workflow_runs r WHERE {_LIVE} AND {_IS_LOST}"""
_END_PAUSE_SQL = """UPDATE workflow_run_pauses SET status = 'rejected', resolved_at = now()
 WHERE id = CAST(:id AS uuid) AND status = 'pending' RETURNING id"""
_END_RUN_SQL = """UPDATE workflow_runs SET status = 'cancelled', error = :error, finished_at = now()
 WHERE id = CAST(:id AS uuid) AND status = 'paused' RETURNING id"""
_END_LOST_SQL = f"""UPDATE workflow_runs r SET status = 'failed', error = :error,
       finished_at = now()
 WHERE r.id = CAST(:id AS uuid) AND r.status = :status AND {_IS_LOST} RETURNING r.id"""


def _expired(expires_at: Any, now: float) -> bool:
    """True when the pause is past its end. A pause with no readable end is
    past it too, so no run waits for ever."""
    try:
        return float(expires_at) <= now
    except (TypeError, ValueError):
        return True


async def _end_waiting(org: str, row: Any, error: str) -> bool:
    """End one paused run: the pause first and then the run, the order of
    ``resume_run``, with the same compare-and-set. So a resume and this scan
    never both win."""
    async with _tenant_session(org) as db:
        won = (await db.execute(text(_END_PAUSE_SQL), {"id": str(row.pause_id)})).fetchone()
        if won is None:
            return False
        moved = (await db.execute(text(_END_RUN_SQL), {
            "id": str(row.run_id), "error": error})).fetchone()
        if moved is None:
            await db.rollback()
            return False
    return True


async def _end_lost(org: str, row: Any, error: str) -> bool:
    async with _tenant_session(org) as db:
        return (await db.execute(text(_END_LOST_SQL), {
            "id": str(row.run_id), "status": str(row.status), "secs": LOST_AFTER_SECS,
            "error": error})).fetchone() is not None


async def end_idle_runs(org: str, now: float | None = None) -> int:
    """End the runs of ONE org that nobody can continue. Returns the count.
    The second case takes each run. The other two take a conversation run only.

    * A run that waits on a message past its idle time ends ``cancelled``
      with ``timed_out``.
    * A run at an approval that a person refused ends ``cancelled`` with
      ``approval rejected``. A run whose resume failed, or died with its
      process, ends with :data:`APPROVAL_FAILED`. ``runs.py`` writes the same
      words. A run whose card was never made ends with :data:`NO_CARD_ERROR`.
    * A run that a crash left ``running``, or ``paused`` with no pending
      pause, ends ``failed`` after :data:`LOST_AFTER_SECS`. So its key is
      free, and the chat can start again.

    The caller passes each org of its own org list. It reads no flag, because
    it only ends runs: a flag that goes off must leave no run behind."""
    now = time.time() if now is None else now
    async with _tenant_session(org) as db:
        waiting = (await db.execute(text(_WAITING_SQL))).fetchall()
        refused = (await db.execute(text(_REFUSED_SQL), {"secs": LOST_AFTER_SECS})).fetchall()
        lost = (await db.execute(text(_LOST_SQL), {"secs": LOST_AFTER_SECS})).fetchall()
    ended = 0
    work = [(r, _end_waiting, "cancelled", TIMED_OUT) for r in waiting
            if _expired(r.expires_at, now)]
    work += [(r, _end_waiting, "cancelled", _CARD_ERRORS.get(r.card, NO_CARD_ERROR))
             for r in refused]
    work += [(r, _end_lost, "failed", LOST_ERROR) for r in lost]
    for row, end, status, reason in work:
        try:
            done = await end(org, row, reason)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one run must not stop the rest
            _log.warning("workflows.conversation_end_failed", run_id=str(row.run_id),
                         error=type(exc).__name__)
            continue
        if not done:
            continue
        ended += 1
        _log.info("workflows.conversation_ended", run_id=str(row.run_id), status=status)
        publish_workflow_activity(
            str(row.workflow_id), str(row.workflow_name or ""), user=None, phase="end",
            run_id=str(row.run_id), status=status, reason=reason, organization_id=org,
        )
    return ended
