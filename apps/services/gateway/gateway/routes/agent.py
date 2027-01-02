"""Agent event routing endpoints (Metorite v2 — Core FastAPI router).

Endpoints
---------
POST /agent/run
    Synchronously run a named agent and wait for the result.

POST /agent/run/async
    Fire-and-forget: enqueue the run as a background task, return run_id immediately.

GET  /agent/run/{run_id}/status
    Query the Postgres checkpoint for a run's current state.

POST /agent/webhook/{source}
    Receive an external webhook (ClickUp, Zoho, Gmail, WhatsApp) and route
    it to the correct specialist agent based on the built-in routing table.
    In Phase 2 this table will be driven by each agent's ``config.json``.
"""
from __future__ import annotations

import functools
import hashlib
import hmac
import json
import os
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # import-cycle-free: the runtime import is function-local
    from orchestrator.steer import TurnDecision

from acb_auth import (
    UserContext,
    assert_can_run_agent_in_session,
    get_current_user,
    require_internal_auth,
    require_permission,
)
from acb_common import get_logger, get_settings
from acb_common.child_env import child_env
from fastapi import (APIRouter, BackgroundTasks, Depends, Header,
                     HTTPException, Request, status)
from fastapi.responses import JSONResponse, Response, StreamingResponse
from gateway.connections import github as github_connection
from gateway.db import TenantUnbound, current_tenant
from gateway.membership import refuse_no_membership
from gateway.room_stream import publish_room_event
from pydantic import BaseModel, StrictBool, model_validator

_log = get_logger("gateway.agent")

router = APIRouter(prefix="/agent", tags=["agents"])


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class AgentRunRequest(BaseModel):
    agent: str
    """Bare agent name, e.g. ``"task-manager"``.  Core prepends ``agent-`` when cloning."""
    payload: dict[str, Any] = {}
    thread_id: str | None = None
    run_id: str | None = None
    model: str | None = None
    """Optional model override.  If it is a LiteLLM model (contains '/' or starts
    with 'tier'), the executor injects a BYOK provider block so the Copilot SDK
    routes completions through the gateway /v1 (litellm SDK) instead of github.com."""
    assistant_message_id: str | None = None
    """Frontend-minted id of this turn's assistant message row.  The gateway's
    fold-and-persist at run end (core_loop_unification Phase 1, P0-3) upserts
    the SAME row the live translator checkpoints, keeping the two writers
    idempotent.  When absent, ``fold_message_id`` mints a server-only id
    (WS-27bm S13, ``projects_ai_chat.md`` §19.4 rule 8)."""
    think_mode: str = "auto"
    """Reasoning depth the chat UI selected: ``auto`` | ``thinking`` | ``max``.

    Previously honoured only on ``/copilot/chat``, so the thinking toggle did
    nothing for named agents.  Porting it here is the prerequisite for retiring
    that endpoint (agent_architecture.md §11.1.1); ``auto`` is a no-op, so the
    default path is unchanged."""


class ResumeLaunch(BaseModel):
    """RESUME-2a: the stored call that a continuation run calls once.

    SERVER-ONLY. :func:`_resume_from_row` builds it from the row that it
    claimed (``pending_ask.claim_stored_call``), and passes it to the run
    route as ``_continuation``. No request field reaches it (R11): the
    route's HTTP value is :func:`_no_continuation`, which reads no input.
    """

    stored: dict[str, Any]
    request_id: str
    title: str = ""
    #: Where the start stands (RESUME-2a review, P2). The run route sets it:
    #: ``new`` (nothing began), ``refused`` (``start_detached`` refused before
    #: it began), ``starting`` (``start_detached`` runs, so the run may be
    #: live) and ``started``. :func:`_resume_from_row` gives the claim back
    #: only for ``new`` and ``refused``.
    phase: str = "new"
    #: RESUME-4a-2 (task 3478, D-RES-9): a late decline. The row was claimed
    #: to ``closed`` (``pending_ask.claim_declined_call``), and the run calls
    #: NO tool: its note tells the model that nothing was done. Only
    #: :func:`_resume_from_row` sets it, from ``declined`` of the checked
    #: answer (R11). A decline never goes on in the same reply.
    decline: bool = False
    #: RESUME-2b, case A: the run goes on in the SAME reply. The request then
    #: names the parked run's id and its reply row, and the run route starts
    #: the run with ``start_detached(keep_stream=True)``. Only
    #: :func:`_resume_from_row` sets it, after :func:`_same_reply_of`, and
    #: never for a decline.
    same_reply: bool = False

    def as_kwarg(self) -> dict[str, Any]:
        """The ``resume_call`` kwarg of ``executor.run_agent_stream``.

        ``declined`` (RESUME-4a-2) makes the run call no tool. ``same_reply``
        (RESUME-2b, review round 2, P2-a) makes the executor mark the run's
        ``RUN_STARTED`` ``resumed``. Each key is there only when it is true,
        so a case B Approve sends the kwarg of before, byte for byte."""
        kwarg: dict[str, Any] = {"stored": dict(self.stored), "request_id": self.request_id,
                                 "title": self.title}
        if self.decline:
            kwarg["declined"] = True
        if self.same_reply and not self.decline:
            kwarg["same_reply"] = True
        return kwarg


class _ContinuationStarted(BaseModel):
    """What the run route gives back to :func:`_resume_from_row` when it
    started a continuation run, which no request reads."""

    run_id: str
    thread_id: str
    #: RESUME-2b: the reply row that the run writes, for the 200 answer. In
    #: case A it is the parked reply, and in case B the new row.
    message_id: str = ""
    #: RESUME-2b: True when the run went on in the same reply (case A).
    same_reply: bool = False


class _SameReplyGone(Exception):
    """RESUME-2b: the run route found no parked end in the stream at the
    start of a case A continuation (``stream_relay.ParkedStreamGone``).
    Nothing began, and the cap slot stays. :func:`_resume_from_row` then
    starts the continuation as a new reply (case B), under the same claim."""


def _no_continuation() -> None:
    """The HTTP value of the run route's server-only ``_continuation``.

    Always None. It takes no parameter, so no query, body or header of a
    request can set a continuation (R11). Only :func:`_resume_from_row`
    passes one, by a direct call. Fence:
    ``tests/unit/test_resume_continuation.py``."""
    return None


#: Reasoning depths the chat UI can request.  Anything else falls back to auto.
_THINK_MODES: frozenset[str] = frozenset({"auto", "thinking", "max"})


def _resolve_think_mode(req: AgentRunRequest) -> str:
    """Resolve the requested reasoning depth from either place it can arrive.

    ``route.ts``'s named-agent branch has been sending ``think_mode`` inside
    ``payload`` all along, where nothing read it — which is why the chat UI's
    thinking toggle silently did nothing for named agents while working on
    ``/copilot/chat`` (agent_architecture.md §11.1.1).  Reading both means the
    existing frontend is fixed with no frontend change, and the top-level field
    is there for future callers.

    Unknown values resolve to ``"auto"`` rather than being passed through: the
    downstream mapping ignores them anyway, and normalising here keeps the run
    log honest about what was actually applied.
    """
    top = (req.think_mode or "").strip().lower()
    if top in _THINK_MODES and top != "auto":
        return top
    nested = str(req.payload.get("think_mode") or "").strip().lower()
    if nested in _THINK_MODES and nested != "auto":
        return nested
    return "auto"


async def _refuse_if_another_run_is_active(
    thread_id: str, actor: str, *, organization_id: str | None,
) -> None:
    """409 when starting a run would destroy somebody ELSE's in-flight run.

    Starting a run on an already-active thread cancels the previous one *and*
    deletes its event log (``run_detached`` → ``mark_active(reset=True)``). That
    is correct when you supersede your OWN run — steer, retry, Quick action —
    and destructive the moment two people share a thread: the first person's
    work vanishes with no error, because the cancel path deliberately suppresses
    ``RUN_ERROR`` (it treats cancellation as a supersede, not a failure).
    See ``docs/multiplayer/README.md`` §3.3.

    So the guard keys on WHO owns the live run, not merely on one existing.
    Every same-user path is untouched; only a different person is refused.

    Fails OPEN — unknown owner (a run predating actor tracking, a Redis hiccup)
    or an anonymous caller (cron, service-to-service) proceeds. That matches
    ``_thread_owner_ok``'s contract and the asymmetry behind it: a false refusal
    blocks legitimate work, while a false allow merely restores today's
    behaviour.

    Superseded as the DEFAULT path by steer (§QM-1): a second person's message
    now folds into the live run instead of being refused, so this raises only
    for the cases steer cannot take — see :func:`_route_incoming_turn`. The
    refusal is kept because the destructive path must stay closed even when
    steering is unavailable (Redis down, an unreachable owner, a caller that
    never routes).

    *organization_id* is the session's org (task 4348 slice 2b-2a), never a
    request field.
    """
    if not actor:
        return
    try:
        from orchestrator.stream_relay import get_run_actor, is_active

        if not await is_active(thread_id, organization_id=organization_id):
            return
        owner = await get_run_actor(thread_id, organization_id=organization_id)
    except Exception:  # never block a run because the check itself failed
        _log.warning("agent.active_run_check_failed", thread_id=thread_id[:12])
        return

    if not owner or owner == actor:
        return

    _log.info(
        "agent.run_refused_active_run",
        thread_id=thread_id[:12], owner=owner[:20], actor=actor[:20],
    )
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "error": "run_in_progress",
            "message": (
                f"{owner} has a run in progress on this conversation. "
                "Starting another would cancel it and discard its transcript."
            ),
            "threadId": thread_id,
            "holder": owner,
        },
    )


async def _refuse_if_any_run_is_active(
    thread_id: str, *, organization_id: str | None,
) -> None:
    """409 ``run_in_progress`` when ANY run is live on *thread_id*.

    RESUME-2a review, P2: the run route asks it for a continuation run only,
    after :func:`_refuse_if_another_run_is_active`. A continuation is no
    member turn, so it never supersedes a run, not even a run of its own
    member in another tab. It fails CLOSED: a check that fails refuses, and
    the claim of the card goes back (:func:`_resume_from_row`).
    *organization_id* is the session's org (task 4348 slice 2b-2a)."""
    try:
        from orchestrator.stream_relay import is_active

        busy = await is_active(thread_id, organization_id=organization_id)
    except Exception:  # fail closed: the card can be answered again
        _log.warning("agent.continuation_active_check_failed", thread_id=thread_id[:12])
        busy = True
    if busy:
        _log.info("agent.continuation_refused_active_run", thread_id=thread_id[:12])
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "run_in_progress",
                "message": "A run is in progress on this conversation.",
                "threadId": thread_id,
            },
        )


async def _route_incoming_turn(
    thread_id: str, actor: str, text: str, *, organization_id: str | None,
) -> "TurnDecision":
    """Decide what an arriving message does to *thread_id*: the impure half.

    Every judgement lives in :func:`orchestrator.steer.route_turn`, which is
    pure and therefore testable without a Redis. This function only gathers the
    three facts that function needs and hands them over, so "what is the rule"
    and "what is the world" never get tangled.

    Fails to ``ENGAGE`` when the world cannot be read at all: an unreadable
    Redis must not silently convert someone's message into a steer that nothing
    will ever apply. ``run_detached``'s own guard still stands behind that, so
    engaging on a bad read cannot destroy a transcript — it raises instead.

    *organization_id* is the session's org (task 4348 slice 2b-2a). Each
    run-key read below takes it.
    """
    from orchestrator.steer import Route, TurnDecision, is_bare_stop, route_turn

    org = organization_id
    if not thread_id:
        return TurnDecision(Route.ENGAGE, "no_thread")
    try:
        from orchestrator.stream_relay import get_run_source, is_active

        active = await is_active(thread_id, organization_id=org)
        source = await get_run_source(thread_id, organization_id=org) if active else ""
    except Exception:  # noqa: BLE001
        _log.warning("agent.turn_route_probe_failed", thread_id=thread_id[:12])
        return TurnDecision(Route.ENGAGE, "probe_failed")

    # ── A dead run is never steered into (incident 2026-10-09) ───────────────
    # ``cc:active`` outlives the process that held the run. When the owner
    # process has no heartbeat key, close the run here (its partial reply is
    # saved with an "interrupted" marker) and route as if nothing ran. A bare
    # "stop" to a dead run has nothing left to stop.
    #
    # ONE recovery at a time (``cc:recover:{tid}``). A request that loses the
    # claim waits for the winner, then routes as usual: into the winner's new
    # run as a steer, so a second run never starts (two held sends that flush
    # together are the likely case).
    from orchestrator.run_liveness import (  # noqa: PLC0415
        recovery_in_progress, run_liveness, wait_out_recovery,
    )

    async def _reread() -> tuple[bool, str]:
        a = await is_active(thread_id, organization_id=org)
        return a, (await get_run_source(thread_id, organization_id=org) if a else "")

    try:
        if await recovery_in_progress(thread_id, organization_id=org):
            await wait_out_recovery(thread_id, organization_id=org)
            active, source = await _reread()
        if active and await run_liveness(thread_id, organization_id=org) == "dead":
            from gateway.chat_recovery import recover_dead_run  # noqa: PLC0415

            stop = is_bare_stop(text)
            rec = await recover_dead_run(
                thread_id, why="owner_gone", hold=not stop, organization_id=org,
            )
            if rec is not None:
                if stop:
                    return TurnDecision(Route.DROP, "dead_run_stopped")
                return TurnDecision(Route.ENGAGE, "dead_run_recovered")
            await wait_out_recovery(thread_id, organization_id=org)
            active, source = await _reread()
    except Exception:  # noqa: BLE001
        _log.warning("agent.turn_recovery_failed", thread_id=thread_id[:12])

    return route_turn(
        author_kind="human" if actor else "agent",
        text=text,
        run_active=active,
        target_run_kind=_run_kind_for_source(source),
    )


async def _keep_card_draft(user: UserContext, thread_id: str, raw: Any) -> None:
    """Hand a steer's ``card_draft`` to the email module (§18.11 step 2).

    The tenant and the member are the session's (*user*), never the body's.
    ``keep_card_draft`` checks the snapshot against the card's own record, and
    the flag (``EMAIL_EDIT_CARD_ORGS``). A fault keeps nothing and never stops
    the steer."""
    try:
        from gateway.routes.email.automation.redraft import keep_card_draft

        await keep_card_draft(user, thread_id, raw)
    except Exception as exc:  # a snapshot never stops a steer
        _log.warning("agent.card_draft_failed", error=type(exc).__name__)


def _followup_refused(thread_id: str, reason: str) -> Response:
    """The 202 of a steer follow-up that starts no run. The chat drops its
    placeholder on it, as it does for a steer."""
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "steered": False, "followUp": False,
            "reason": reason, "threadId": thread_id,
        },
    )


async def _steer_followup_gate(
    thread_id: str, organization_id: str | None,
) -> Response | None:
    """``None`` when a steer follow-up may start its run, else its 202.

    Owner, 2026-10-12: a message sent during a run always steers it, and it
    always gets an answer. A steer rides the next tool result, so a steer
    that arrives while the model writes its last answer is never read in
    that run. The run gives it back to the durable store at its end
    (``steer.return_unconsumed``), and the chat then asks for this follow-up.

    * A run still going: ``run_in_flight``. Its own steers reach it.
    * No steer stored: ``nothing_pending``. The run read every one.
    * A store or probe that fails: ``probe_failed``. The steer stays stored,
      and the next message replays it through ENGAGE.

    *organization_id* is the session's org (``user.organization_id``). The
    steer store is keyed by it (task 4348). With none, nothing is pending.
    """
    if not thread_id:
        return _followup_refused(thread_id, "no_thread")
    try:
        from orchestrator.steer import has_pending_steers  # noqa: PLC0415
        from orchestrator.stream_relay import is_active  # noqa: PLC0415

        if await is_active(thread_id, organization_id=organization_id):
            return _followup_refused(thread_id, "run_in_flight")
        # A Stop asks for no follow-up: the stopped run's steers go, for
        # every tab and every member (review of #920, round 2).
        from orchestrator.steer import discard_pending, was_stopped  # noqa: PLC0415

        if await was_stopped(thread_id, organization_id=organization_id):
            await discard_pending(thread_id, organization_id=organization_id)
            return _followup_refused(thread_id, "stopped")
        if not await has_pending_steers(thread_id, organization_id=organization_id):
            return _followup_refused(thread_id, "nothing_pending")
    except Exception:  # noqa: BLE001
        _log.warning("agent.steer_followup_probe_failed", thread_id=thread_id[:12])
        return _followup_refused(thread_id, "probe_failed")
    _log.info("agent.steer_followup", thread_id=thread_id[:12])
    return None


def _paste_raw_parts(
    sent_text: str,
    taken_steers: list[dict[str, Any]],
    *,
    client_text: bool,
    followup: bool,
    resume_launch: bool,
) -> tuple[str, ...]:
    """The raw member parts of ONE turn, for ``paste_frame.RAW_PARTS`` (HRD-14b).

    Spec: ``chat_failure_modes.md`` §4.7b, "The raw binding". In order, as
    the turn holds them: the raw text of each steer that the ENGAGE seam
    replays (``steer.format_replayed`` skips an empty one too), then the sent
    words while ``message`` is still the client's text. That covers a typed
    turn, a pill, a retry, an API call, a card answer and a Continue with no
    restart marker. A Continue whose note the server wrote adds nothing for
    the note, and a steer follow-up sends no words. RESUME-2a sends no words
    either, but it keeps the steers that ENGAGE replays: the executor puts
    its note BEFORE them (``executor._set_run_note``), so a pasted steer
    still reaches the model and must get its frame. So the tuple is empty
    only for a RESUME-2a or a server Continue note with no replayed steer. An
    empty tuple is still a bound run. The words are the RAW sent words, never
    ``typed_text`` (the member-sent variable of the profile)."""
    parts = [str(s.get("text") or "") for s in taken_steers
             if isinstance(s, dict) and str(s.get("text") or "").strip()]
    if resume_launch:
        return tuple(parts)
    if client_text and not followup and str(sent_text or "").strip():
        parts.append(str(sent_text))
    return tuple(parts)


async def _resume_note_for(
    thread_id: str, member: str, organization_id: str | None,
) -> str | None:
    """The server's Continue note, built from the thread's saved partial reply.

    Reads the last assistant row of the thread under the caller's tenant.
    ``None`` unless that row carries the restart marker: any member who can
    send may set ``resume: true``, so the flag counts only for an answer a
    restart cut. The caller then sends the message as it came.
    """
    import asyncio  # noqa: PLC0415

    from gateway.chat_recovery import (  # noqa: PLC0415
        compose_resume_note, row_was_interrupted,
    )

    try:
        from gateway.routes.chat import _get_messages, reader_access  # noqa: PLC0415

        rows = await asyncio.to_thread(
            _get_messages, thread_id, (member or "").strip() or "anonymous",
            limit=20, organization_id=organization_id,
            reader=await reader_access(member, organization_id),
        )
    except Exception:  # noqa: BLE001
        _log.warning("agent.resume_partial_unread", thread_id=thread_id[:12])
        return None
    last = next((r for r in reversed(rows or []) if r.get("role") == "assistant"), None)
    # A reply that this member may not read has no events, so no note (task 6875).
    if last is None or not row_was_interrupted(last):
        _log.info("agent.resume_refused_no_marker", thread_id=thread_id[:12])
        return None
    return compose_resume_note(str(last.get("content") or ""))


#: Sources whose runs nobody is standing in. A person's message arriving during
#: one of these starts its own run rather than steering into it (§QM-1's one
#: carve-out) — the executor already stamps every run with one of these strings
#: as its correlation ``source``, so this needs no new concept, only a reading
#: of an existing one. ``workflows/service.py`` calls the same set unattended.
_AUTOMATION_SOURCES: frozenset[str] = frozenset({
    "schedule", "webhook", "event", "workflow", "cron", "reconciler",
})


def _run_kind_for_source(source: str) -> str:
    """``"automation"`` for an unattended run, ``"human"`` for everything else.

    Unknown and empty both resolve to ``"human"``: mistaking a conversation for
    a cron would spawn a second concurrent run on a thread someone is actively
    using, which is the exact failure steer exists to remove.
    """
    return (
        "automation"
        if (source or "").strip().lower() in _AUTOMATION_SOURCES
        else "human"
    )


#: The steers that this request's ENGAGE took from the durable store. The
#: route reads it after a refusal and gives them back (review of #920). A
#: context variable, so ``_apply_turn_decision`` keeps its signature.
_TAKEN_STEERS: "ContextVar[list[dict[str, Any]] | None]" = ContextVar(
    "agent_taken_steers", default=None,
)

#: WS-63 PZ-31: True when the member typed this request's message, so a
#: steer of it may ground a profile write. The route sets False for a card
#: answer and a Continue turn. The default is False, so a caller that does
#: not set it stores a steer that grounds nothing. A context variable, for
#: the same reason as :data:`_TAKEN_STEERS`.
_STEER_TYPED: ContextVar[bool] = ContextVar("agent_steer_typed", default=False)

#: Task 4348 slice 2b-1: the answer of a run start whose session has no org.
#: ``stream_relay.start_detached`` raises ``RunOrgMissing`` before any state
#: changes. The stream door sends the event, and a continuation sends 403
#: with the detail. Neither falls back to the direct stream.
_NO_ORG_RUN_MESSAGE = (
    "This session has no organization, so the assistant cannot run here."
)
_NO_ORG_RUN_DETAIL: dict[str, str] = {
    "error": "run_org_missing", "message": _NO_ORG_RUN_MESSAGE,
}
_NO_ORG_RUN_EVENT: dict[str, str] = {
    "type": "RUN_ERROR", "code": "run_org_missing", "message": _NO_ORG_RUN_MESSAGE,
}

#: Task 4348 slice 2b-2a (review F3): the answer of a start that could not
#: read or write the run holder (``RunHolderFault``), as in a Redis outage.
#: It blames no person. It is a refusal: no run starts, and the route never
#: falls back to the direct stream.
_HOLDER_FAULT_MESSAGE = "The run state cannot be read now. Try again in a moment."
_HOLDER_FAULT_DETAIL: dict[str, str] = {
    "error": "run_state_unavailable", "message": _HOLDER_FAULT_MESSAGE,
}
_HOLDER_FAULT_EVENT: dict[str, str] = {
    "type": "RUN_ERROR", "code": "run_state_unavailable",
    "message": _HOLDER_FAULT_MESSAGE,
}


async def _close_parked_questions(
    organization_id: str | None, thread_id: str, actor: str,
) -> list[str]:
    """ASK-1: close the parked question cards that *actor* was asked in
    *thread_id* (``pending_ask.close_parked_questions``). Never raises: a
    fault closes nothing, and the run starts as before."""
    import asyncio  # noqa: PLC0415

    from orchestrator import pending_ask  # noqa: PLC0415

    if not organization_id or not pending_ask.durable_asks_enabled():
        return []
    try:
        return await asyncio.to_thread(
            pending_ask.close_parked_questions, str(organization_id), thread_id, actor,
        )
    except Exception:  # noqa: BLE001
        _log.warning("agent.close_parked_questions_failed", thread_id=thread_id[:12])
        return []


async def _after_first_event(agen: Any, actor: str, thread_id: str,
                             organization_id: str | None) -> Any:
    """Pass the run's events through. After the first one (the run start,
    which resets the thread's stream), close the parked question cards of
    *actor* (:func:`_close_parked_questions`), and push one
    ``question_resolved`` for each of them onto the run's stream with
    ``stream_relay.push_event``. Each tab and a replay then close the card
    (ASK-1). The events go to the stream itself, because the detached drain
    does not tee the lines that this generator yields. A failed push never
    stops the run.

    The close is HERE, and not before the start, so a start that is refused
    (another run took the thread) leaves each card open."""
    from acb_skills.ask_tools import (  # noqa: PLC0415
        QUESTION_CLOSED_BY_MESSAGE,
        question_resolved_event,
    )
    from orchestrator.stream_relay import push_event  # noqa: PLC0415

    first = True
    try:
        async for evt in agen:
            yield evt
            if first:
                first = False
                for rid in await _close_parked_questions(
                        organization_id, thread_id, actor):
                    try:
                        await push_event(
                            thread_id,
                            question_resolved_event(rid, QUESTION_CLOSED_BY_MESSAGE),
                            organization_id=organization_id,
                        )
                    except Exception:  # noqa: BLE001
                        _log.warning("agent.question_resolved_push_failed",
                                     thread_id=thread_id[:12])
    finally:
        aclose = getattr(agen, "aclose", None)
        if aclose is not None:
            await aclose()


async def _apply_turn_decision(
    decision: "TurnDecision",
    req: AgentRunRequest,
    agent_name: str,
    actor: str,
    room: Any,
    *,
    organization_id: str | None,
) -> Response | None:
    """Carry out a routing decision. ``None`` means "start the run".

    The three non-engaging outcomes all answer **202 Accepted with a JSON body
    and no stream**, which is the mechanism behind "the second caller stands
    down". A caller that gets a stream believes it owns the answer and renders
    it; qm's Slack handler carries the comment that delivering from both sides
    "is how one answer got posted twice". A 202 is unambiguous: your words
    landed, and somebody else's turn is going to speak them.

    ``ENGAGE`` additionally drains the durable steer store into this run's
    message. That is the replay half of §QM-1's durability requirement: a steer
    whose target run terminated mid-send is still on disk, and this is where it
    is spoken instead of lost.
    """
    from orchestrator.steer import (
        Route, format_replayed, is_inside_run_floor, send_steer,
        take_pending_steers, without_replayed,
    )

    thread_id = req.thread_id or ""
    # The steer store and the Stop mark are keyed by the org (task 4348).
    # *organization_id* is the session's (``user.organization_id``), never a
    # request field. With none, ``steer`` stores and reads nothing.
    _org = organization_id
    # ASK-1 (task 5887): the picks of a question card that the member made
    # before writing. Only a steer carries them, and never to the model's
    # payload.
    _card_picks = req.payload.pop("card_picks", None)

    if decision.route is Route.ENGAGE:
        if thread_id:
            from orchestrator.steer import (  # noqa: PLC0415
                clear_stopped, discard_pending, was_stopped,
            )
            # The member stopped the last run: its steers are not replayed.
            # Their words stay in the transcript, so the history carries
            # them. This run starts clean (review of #920, round 2).
            if await was_stopped(thread_id, organization_id=_org):
                await discard_pending(thread_id, organization_id=_org)
                await clear_stopped(thread_id, organization_id=_org)
            pending = await take_pending_steers(thread_id, organization_id=_org)
            _taken = _TAKEN_STEERS.get()
            if _taken is not None:
                _taken.extend(pending)
            replayed = format_replayed(pending)
            if replayed:
                _log.info(
                    "agent.steer_replayed",
                    thread_id=thread_id[:12], count=len(pending),
                )
                # Prepended, not appended: what somebody said while the last
                # run was dying came BEFORE this message in wall-clock order,
                # and a transcript that reorders people is a transcript that
                # misattributes intent.
                existing = str(req.payload.get("message") or "")
                req.payload["message"] = (
                    f"{replayed}\n\n{existing}" if existing else replayed
                )
                # The chat also sends each steered message as a user turn of
                # the history. The model reads each steer once (2026-10-12).
                if isinstance(req.payload.get("messages"), list):
                    req.payload["messages"] = without_replayed(
                        req.payload["messages"], pending,
                    )
        return None

    if decision.route is Route.DROP:
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content={
                "steered": False, "dropped": True,
                "reason": decision.reason, "threadId": thread_id,
            },
        )

    if decision.route is Route.ABORT:
        # A bare "stop" is the one message that should reach the run as a verb
        # rather than as words. Cancel is already attributed and already
        # cross-worker; this only routes to it.
        from orchestrator.stream_relay import cancel_run

        # The session's org keys the Stop mark (task 4348). It is also the
        # caller's org of the run check of ``cancel_run`` (task 4831), so a
        # bare stop on a run of another org is refused, as the cancel route
        # refuses it.
        stopped = await cancel_run(thread_id, organization_id=_org)
        _log.info(
            "agent.turn_aborted_run",
            thread_id=thread_id[:12], actor=actor[:20], confirmed=stopped,
        )
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content={
                "steered": False, "aborted": True, "confirmed": stopped,
                "reason": decision.reason, "threadId": thread_id,
            },
        )

    # ── STEER ────────────────────────────────────────────────────────────────
    # Authority first (groups_sessions_authority.md §3). The run is executing
    # under an access intersection folded at run start; admitting a principal
    # who was not in that fold would move the floor under a turn already using
    # it. We refuse rather than narrow mid-run, and we say why — a silent
    # downgrade is the failure mode §3 names ("the agent could do this
    # yesterday").
    from orchestrator.stream_relay import get_run_floor

    floor = await get_run_floor(thread_id, organization_id=_org)
    if not is_inside_run_floor(
        actor, floor,
        room_admits=bool(room is not None and getattr(room, "can_send", False)),
    ):
        _log.info(
            "agent.steer_refused_outside_floor",
            thread_id=thread_id[:12], actor=actor[:20],
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "steer_outside_run_floor",
                "message": (
                    "This run started before you joined the room, so it is "
                    "acting with an access level that was agreed without you. "
                    "Adding your words to it now would change what it is "
                    "allowed to do mid-task. Send again once the current turn "
                    "finishes and the next run will include you."
                ),
                "threadId": thread_id,
            },
        )

    text = str(req.payload.get("message") or req.payload.get("user_query") or "")
    # ASK-1: a card's picks count only from the member that the run asks, the
    # run's own member. The session names the sender, never a body field.
    if _card_picks is not None:
        from orchestrator.stream_relay import get_run_actor  # noqa: PLC0415

        try:
            _run_actor = await get_run_actor(thread_id, organization_id=_org)
        except Exception:  # noqa: BLE001 - no actor: no picks, the words still go
            _run_actor = None
        if not _run_actor or _run_actor.strip().lower() != (actor or "").strip().lower():
            _card_picks = None
    # The author is the session's member (`actor`), never a body field. The
    # flag says the member typed `text` (PZ-31, `_STEER_TYPED`).
    signal = await send_steer(
        thread_id, actor, text, organization_id=_org, run_id=req.run_id,
        typed=_STEER_TYPED.get() is True, card_picks=_card_picks,
    )

    # ── A steer that NO process heard (incident 2026-10-09) ──────────────────
    # The owner may still have a heartbeat (it is in its graceful stop) while
    # its control listener is already gone. Nothing will ever apply this
    # steer. So close the dead run, take THIS steer back out of the store (the
    # message itself carries it), and start the next run in this request. The
    # ENGAGE branch replays the steers stored earlier, such as a "Continue"
    # that an earlier request left behind.
    #
    # "Nobody heard it" alone proves nothing (a listener can be a moment from
    # subscribing on another worker). The run must ALSO have lost its owner's
    # heartbeat. And only the request that wins the recovery claim engages: a
    # loser keeps its steer stored for replay, as before.
    if signal.get("undelivered"):
        from orchestrator.run_liveness import run_liveness  # noqa: PLC0415

        if await run_liveness(thread_id, organization_id=_org) == "dead":
            from orchestrator.steer import Route as _Route  # noqa: PLC0415
            from orchestrator.steer import TurnDecision as _Decision  # noqa: PLC0415
            from orchestrator.steer import discard_signal  # noqa: PLC0415

            from gateway.chat_recovery import recover_dead_run  # noqa: PLC0415

            rec = await recover_dead_run(
                thread_id, why="steer_undelivered", hold=True, organization_id=_org,
            )
            if rec is not None:
                await discard_signal(
                    thread_id, str(signal.get("id") or ""), organization_id=_org,
                )
                return await _apply_turn_decision(
                    _Decision(_Route.ENGAGE, "dead_run_recovered"),
                    req, agent_name, actor, room, organization_id=_org,
                )

    # The room sees WHO redirected the run and when. Deliberately on
    # `cc:room:` and not on the run stream: run events are folded into the
    # transcript by both gateway/chat_fold.py and lib/chatStream.ts, so a new
    # run-event type is a two-sided change; a steer is a room fact (§4.4).
    if room is not None and getattr(room, "is_shared", False):
        await publish_room_event(thread_id, {
            "type": "STEER_INJECTED",
            "author": actor,
            "agentName": agent_name,
            "text": text[:500],
            "appliedAt": "tool_boundary",
            "delivered": bool(signal.get("delivered")),
        }, organization_id=_org)

    _log.info(
        "agent.turn_steered",
        thread_id=thread_id[:12], actor=actor[:20],
        delivered=bool(signal.get("delivered")),
    )
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            # THE marker the second surface keys off. Anything that receives it
            # must not render an assistant turn of its own.
            "steered": True,
            "delivered": bool(signal.get("delivered")),
            "pendingReplay": not bool(signal.get("delivered")),
            "reason": decision.reason,
            "threadId": thread_id,
            "signalId": signal.get("id"),
        },
    )


class AgentRunResponse(BaseModel):
    run_id: str
    agent: str
    status: str  # "completed" | "failed" | "queued"
    result: Any | None = None
    mutation_pr: str | None = None
    error: str | None = None


class UserInputResponseRequest(BaseModel):
    """Answer to a native ask_user (on_user_input_request) prompt."""

    request_id: str
    answer: str
    was_freeform: bool = True
    # Thread the parked run belongs to — used to relay the answer to whichever
    # worker owns the run when it's not parked on THIS worker (P1-2).
    thread_id: str | None = None
    # The member's "Not now" (owner request, 2026-10-18). A JSON boolean
    # only: ``"yes"`` or ``1`` is refused, never read as a decline. A decline
    # carries no answer (:meth:`_a_decline_has_no_answer`).
    declined: StrictBool = False

    @model_validator(mode="after")
    def _a_decline_has_no_answer(self) -> UserInputResponseRequest:
        """A decline with words in it is malformed: is it an answer or not?"""
        if self.declined and self.answer.strip():
            raise ValueError("A declined card carries no answer.")
        return self


class WebhookEvent(BaseModel):
    source: str
    event_type: str
    payload: dict[str, Any] = {}


# ---------------------------------------------------------------------------
# Agent name allowlist (security: never clone arbitrary user-supplied names)
# ---------------------------------------------------------------------------

_KNOWN_AGENTS: frozenset[str] = frozenset(
    [
        "task-manager",
        "apis-config",
        "email-assistant",
        "whatsapp-assistant",
        "app-builder",
        "crm-assistant",
        "projects-assistant",
    ]
)

# Human-readable metadata for the Control Plane agent picker.
# Keys match the bare agent names in _KNOWN_AGENTS.
_AGENT_REGISTRY: list[dict] = [
    {
        "name": "task-manager",
        "description": "GTD task manager — capture, clarify, organize, and status/workload Q&A with citations.",
        # ⚠️ ClickUp removed 2026-08-25 (D52, WS-39 S1 repair round 1). The
        # catalog JSON was cleaned in the S1 sweep and this runtime copy was
        # not, so the picker still rendered the tile with a ClickUp integration
        # — and `/integrations/status` reads `integrations` to decide whether an
        # agent is "configured", i.e. the tile advertised a connection to a
        # product that no longer exists. The three `webhook_routes` went with
        # it: their receiver (`/webhooks/clickup`) was deleted in S1.
        "tags": ["tasks", "project-management"],
        "status": "live",
        # Runs through MAF (MetoriteCopilotAgent wrapper) with BYOK model support.
        # ⚠️ HELD on the Copilot path (Tier 1.5) on purpose, 2026-10-03
        # (agent_architecture.md §11.3.1, HANDOFF H-215). Its confirm turn
        # ("yes" after a my_tasks_clarify proposal) needs the ids in the
        # tool output of the turn before. The Copilot session keeps them,
        # and Tier 1 sends earlier turns as text only. Flip this label and
        # the factory together, and only after H-215.
        # While it says "github-copilot", task-manager is the agent of the
        # My Tasks rail only. It is no specialist of another run: the
        # orchestrator does not list it, and a delegation to it is refused
        # (D84, D92, loader.refuse_copilot_specialist). Task and project
        # work of the main chat goes to projects-assistant (D52 to D54).
        "agent_runtime": "github-copilot",
        "local_path": "apps/agents/agent-task-manager",
        "integrations": [],
        "optional_integrations": [],
        "webhook_routes": [],
    },
    {
        "name": "apis-config",
        "description": (
            "API Configuration Assistant — discovers any API by name, "
            "finds its documentation via web search, and guides you "
            "through credential setup step by step."
        ),
        "tags": ["configuration", "apis", "setup", "admin"],
        "status": "live",
        # A native MAF agent since 2026-10-03 (agent_architecture.md §11.3):
        # build_agents() returns an agent_framework.Agent. The executor reads
        # THIS label as well as the agent's shape, so "github-copilot" here
        # would send a MAF agent down the Copilot path, and that path assumes
        # _default_options. Keep it "maf".
        "agent_runtime": "maf",
        "local_path": "apps/agents/agent-apis-config",
        "integrations": [],
        "optional_integrations": ["serpapi"],
    },
    {
        "name": "email-assistant",
        "description": (
            "Email Assistant — checks the inbox, categorizes mail, and drafts "
            "context-aware replies, handing off to the sales and projects "
            "agents and reading memory when an email needs their context."
        ),
        "tags": ["email", "gmail", "outlook", "drafting", "apps"],
        "status": "live",
        # email-assistant is a MAF agent (see apps/agents/agent-email-assistant:
        # agents.py build_agents() + config.json "runtime": "maf"). It must NOT
        # be labelled github-copilot — that routes it through the Copilot SDK
        # session, which fails with a GitHub 402 quota error instead of using
        # the BYOK LiteLLM tiers (tier-balanced → deepseek). Keep this "maf".
        "agent_runtime": "maf",
        "local_path": "apps/agents/agent-email-assistant",
        "integrations": [],
        "optional_integrations": [],
    },
    {
        "name": "app-builder",
        # Owner, 2026-11-07 (task 1909): the chat gave a Studio build to this
        # agent. The description now keeps every new app away from it. The
        # tool stays, so the base count of the chat and the pack budget do
        # not move (test_projects_packs.py pins them).
        "description": (
            "Legacy App Workshop editor. Use it ONLY when the member names an "
            "existing App Workshop app (an index.html app) and asks to change "
            "that app. NEVER use it to build a new app, tracker, board, form "
            "or tool: AI Studio builds those."
        ),
        "tags": ["workshop", "legacy"],
        "status": "live",
        # WS-43h (D84, maf_coding_engine.md §7.8): "maf", so the OBJECT that
        # the factory builds decides the path at every executor site. With
        # `app_builder:<org>` in MAF_CODING_SCOPE the factory builds a MAF
        # harness agent, and the run takes the native path. Every other org
        # gets the GitHubCopilotAgent, whose `_default_options` still sends
        # it down the Copilot path, as before. The label alone sent a MAF
        # object down the Copilot path, where it fails.
        "agent_runtime": "maf",
        "local_path": "apps/agents/agent-app-builder",
        "integrations": [],
        "optional_integrations": [],
    },
    {
        "name": "whatsapp-assistant",
        "description": (
            "WhatsApp Assistant — briefs and triages a WhatsApp Business inbox, "
            "summarizes groups, transcribes voice notes, and drafts replies and "
            "follow-up nudges in the founder's voice. Drafts only; never sends."
        ),
        "tags": ["whatsapp", "messaging", "triage", "drafting", "apps"],
        "status": "live",
        # whatsapp-assistant is a MAF agent (apps/agents/agent-whatsapp-assistant:
        # agents.py build_agents() + config.json "runtime": "maf"). Like the
        # email-assistant it must stay "maf" — labelling it github-copilot routes
        # it through the Copilot SDK and fails with a 402 instead of using the
        # BYOK LiteLLM tiers.
        "agent_runtime": "maf",
        "local_path": "apps/agents/agent-whatsapp-assistant",
        "integrations": [],
        "optional_integrations": [],
    },
    {
        "name": "crm-assistant",
        "description": (
            "CRM Assistant — works the native CRM: finds leads, deals, "
            "contacts and organizations, reads the deal pipeline by stage with "
            "its counts and ₹ totals, opens a record in full, and reads its "
            "history of notes, calls, meetings and stage changes. It can also "
            "create a lead, move a deal to another stage, log a note, call, "
            "meeting or task, and convert a lead into a deal — each write asks "
            "the acting user to approve it first and does nothing if nobody is "
            "there to ask."
        ),
        "tags": ["crm", "sales", "pipeline", "leads", "deals", "apps"],
        "status": "live",
        # crm-assistant is a MAF agent (apps/agents/agent-crm: agents.py
        # build_agents() + config.json "runtime": "maf"). Like its two
        # siblings it must stay "maf" — labelling it github-copilot routes it
        # through the Copilot SDK and fails with a 402 instead of using the
        # BYOK LiteLLM tiers.
        "agent_runtime": "maf",
        # The directory is agent-crm; the agent is crm-assistant. This entry is
        # what maps one to the other — there is no derivation from the name.
        "local_path": "apps/agents/agent-crm",
        # Reads the NATIVE CRM through the gateway, never Zoho: the Zoho
        # credential belongs to the sync engine (D-CRM-7/D-CRM-8), so this
        # agent needs no integration of its own.
        "integrations": [],
        "optional_integrations": [],
    },
    {
        "name": "projects-assistant",
        "description": (
            "Projects Assistant — the AI chat inside the Projects app. Reads "
            "the tree of spaces and projects, a node's summary, task lists "
            "with the app's own filters, one task in full with its timeline, "
            "the member's own work, who could take a task, a project's "
            "vocabulary, the five analytics reads and the saved reports, as "
            "the member who is asking. Creates and updates tasks and "
            "projects, assigns, comments, links, moves, watches, defers and "
            "completes, saves a report, edits the project's statuses, types, "
            "fields and tags, sets a repeat rule, captures a private task "
            "and files the member's own triage. Every write shows the member "
            "a card first and does nothing if they decline. Archives, "
            "restores and moves a project, archives, merges and bulk-edits "
            "tasks, deletes a status, type, field, tag, view, report, comment "
            "or attachment and reverts a change, one act per card with the "
            "counts on the card. Draws a timeline, a board, a task table and "
            "a report as cards, edits a task or a project from a form in the "
            "chat, plans a project from a goal as an editable plan, and "
            "writes a status report. Reads the calendar, the intake queue, "
            "notifications, watchers, saved views and who may see a project; "
            "captures and triages intake, saves a view and clears the bell. "
            "Opens a task, a project or an app in the member's page. It never "
            "deletes a project or a task."
        ),
        "tags": ["projects", "tasks", "project-management", "analytics", "reports"],
        "status": "live",
        # Native MAF (apps/agents/agent-projects/agents.py build_agents() +
        # config.json "runtime": "maf"). Same trap as its siblings: labelling
        # it github-copilot routes it through the Copilot SDK and 402s.
        "agent_runtime": "maf",
        # The directory is agent-projects; the agent is projects-assistant.
        # This entry is the whole mapping (WS-27bm, projects_ai_chat.md §4.1).
        "local_path": "apps/agents/agent-projects",
        "integrations": [],
        "optional_integrations": [],
    },
    {
        "name": "orchestrator",
        "description": (
            "Orchestrator — the default chat agent. Routes to specialist agents, "
            "retrieves company data across ClickUp/Zoho/Odoo, and carries "
            "cross-session memory."
        ),
        "tags": ["orchestrator", "core", "routing"],
        "status": "live",
        # Native MAF: apps/agents/agent-orchestrator/agents.py returns
        # build_orchestrator_agent(), a real agent_framework.Agent. Labelling it
        # github-copilot would route it through the Copilot SDK and 402.
        "agent_runtime": "maf",
        "local_path": "apps/agents/agent-orchestrator",
        "integrations": [],
        "optional_integrations": [],
        # Why this entry exists (agent_architecture.md §11.1.1): the wrapper at
        # apps/agents/agent-orchestrator/ was written to "eliminate the separate
        # /copilot/chat endpoint path in main.py and the isOrchestrator branching
        # in route.ts" — but it was never registered, so _validate_agent_name
        # 422'd "orchestrator" and the wrapper was unreachable. Registering it
        # makes the named-agent path real; retiring /copilot/chat is a separate,
        # frontend-side step that depends on this one.
    },
]

# Agents the platform runs for itself, and no person or model picks (WS-67
# OA-9a, one_assistant_context.md §4.5 narrowing 5). They are in NO list that
# a picker, a specialist tool, the workflow catalog or a route reads: not in
# `_AGENT_REGISTRY`, not in `_KNOWN_AGENTS`. Only the executor reads this list,
# in the lookups that load an agent by name (`_run_sub_agent_streaming`,
# `_run_agent_inner`), and it reads it FIRST, so a dynamic agent that is
# named like one cannot take its place. `worker` runs one job of
# `spawn_subagents` and refuses to run with no job
# (`subagent_contract.worker_refusal`). Fence: tests/unit/test_subagent_worker.py.
_INTERNAL_AGENTS: list[dict] = [
    {
        "name": "worker",
        "description": "Runs one read-only job of spawn_subagents and ends with items.",
        "agent_runtime": "maf",
        "local_path": "apps/agents/agent-worker",
        "integrations": [],
        "optional_integrations": [],
    },
]

# The owners of a tool pack that never run as an agent (STU-G1, ai_studio.md
# section 6.2). An owner here only gives its tools to the pack of the one
# assistant (D99, D125). Like the list above, it is in NO list that a picker,
# a specialist tool, the registry block, the workflow catalog or a route reads.
# The executor does not read it either, so no lookup by name can run one. Only
# the pack loader reads it, for the folder of the owner
# (`_tool_injection._import_pack_owner`). A hand-off to an owner here, and a
# run of one, is refused in every run (`tool_packs.pack_only_refusal`).
# Fence: tests/unit/test_tool_packs_registry.py, sections 8 and 9.
_PACK_OWNER_AGENTS: list[dict] = [
    {
        "name": "studio-builder",
        "description": "Owns the studio tool pack. It never runs as an agent.",
        "agent_runtime": "maf",
        "local_path": "apps/agents/agent-studio-builder",
        "integrations": [],
        "optional_integrations": [],
    },
    # PAR-5 (task 3108): the owner of the `settings` pack, as studio-builder is.
    {
        "name": "settings-keeper",
        "description": "Owns the settings tool pack. It never runs as an agent.",
        "agent_runtime": "maf",
        "local_path": "apps/agents/agent-settings-keeper",
        "integrations": [],
        "optional_integrations": [],
    },
    # PAR-2a (chat_parity.md section 6.3, task 3102): the member tools of the
    # Members tab. The admin routes decide each right.
    {
        "name": "org-admin",
        "description": "Owns the org-admin tool pack. It never runs as an agent.",
        "agent_runtime": "maf",
        "local_path": "apps/agents/agent-org-admin",
        "integrations": [],
        "optional_integrations": [],
    },
]


# ---------------------------------------------------------------------------
# Dynamic (user-registered) agent persistence — Postgres-backed.
# Survives git reset --hard, deploys, and reboots.
# The deployment agents.json serves a caller with no tenant bound (task 2956).
# ---------------------------------------------------------------------------

def _normalize_runtime(val: object) -> str | None:
    """Normalize a declared runtime string to 'maf' or 'github-copilot'.

    Returns None for anything unrecognised/empty so callers can fall back.
    """
    if not isinstance(val, str):
        return None
    from acb_skills.loader import COPILOT_RUNTIME_LABELS

    v = val.strip().lower()
    if v == "maf":
        return "maf"
    if v in COPILOT_RUNTIME_LABELS:
        return "github-copilot"
    return None


def _declared_runtime(agent_name: str, local_path: str | None = None) -> str | None:
    """Return the runtime an agent DECLARES in its config.json (normalized), or
    None if it declares nothing.

    An agent's own ``config.json`` ``runtime`` field is authoritative over the
    registration-time heuristic (which only knew "came from GitHub" vs "local
    path" and so mislabelled MAF agents — e.g. email-assistant, which declares
    ``"runtime": "maf"`` — as Copilot SDK).  Checked in the clone first (always
    reflects the current repo), then the ``local_path`` source.
    """
    candidates: list[Path] = []
    try:
        from gateway.routes.workspace import \
            _agent_workspace_dir  # noqa: PLC0415
        ws = _agent_workspace_dir(agent_name)
        if ws is not None:
            candidates.append(ws / "config.json")
    except Exception:  # noqa: BLE001
        pass
    if local_path:
        candidates.append(Path(local_path) / "config.json")
    for cfg_path in candidates:
        try:
            if cfg_path.is_file():
                data = json.loads(
                    cfg_path.read_text(encoding="utf-8", errors="replace")
                )
                rt = _normalize_runtime(data.get("runtime"))
                if rt:
                    return rt
        except Exception:  # noqa: BLE001
            continue
    return None


_DYNAMIC_AGENT_COLUMNS = (
    "name, description, tags, status, agent_runtime, repo_url, repo_name, "
    "local_path, integrations, optional_integrations"
)


def _registry_tenant() -> str | None:
    """The tenant of the registry read or write, or ``None``.

    Task 2956. It is the tenant that the auth dependency or the run binds
    (``gateway.db.current_tenant``), as ``_load_agent_aliases`` reads it. It
    never comes from request input.
    """
    org = str(current_tenant() or "").strip()
    return org or None


def _agents_file_org() -> str | None:
    """The one org that owns the deployment ``agents.json``, or ``None``.

    Task 2956. Only a registry operator org could write the file
    (``_require_registry_operator``), so its entries are data of that org.
    The file has one owner only when ``AGENT_REGISTRY_ORGS`` names exactly
    one org. With ``*``, with several orgs or with none, no org owns it
    (fail closed).
    """
    allowed = _registry_orgs()
    return next(iter(allowed)) if len(allowed) == 1 and "*" not in allowed else None


def _agents_file_owner(organization_id: str | None) -> bool:
    """True when *organization_id* owns the deployment ``agents.json``.

    No other tenant reads or imports the file (task 2956).
    """
    if not organization_id:
        return False
    return organization_id.strip().lower() == _agents_file_org()


_FILE_NOT_SERVED_LOGGED = False
_REGISTRY_GENERATION = 0


def registry_generation() -> int:
    """A counter that each registry write in this process moves (task 2956).

    The orchestrator keys its registry-block caches on it, so a save or a
    delete reaches the next prompt of that tenant at once.
    """
    return _REGISTRY_GENERATION


def _bump_registry_generation() -> None:
    global _REGISTRY_GENERATION
    _REGISTRY_GENERATION += 1


def _note_file_not_served() -> None:
    """Log once per process that a tenant read skips a non-empty file.

    Task 2956. A tenant that does not own ``agents.json`` no longer lists its
    entries. The log line makes that change visible, never silent.
    """
    global _FILE_NOT_SERVED_LOGGED
    if _FILE_NOT_SERVED_LOGGED:
        return
    entries = _read_agents_file()
    if entries:
        _FILE_NOT_SERVED_LOGGED = True
        _log.warning(
            "agent.file_not_served_to_tenant",
            entries=len(entries),
            registry_orgs=len(_registry_orgs()),
        )


def _load_dynamic_agents() -> list[dict]:
    """Return the user-registered agents that the caller may see.

    Task 2956. With no tenant bound (gateway startup, a job with no org), it
    returns the deployment ``agents.json`` and touches no table. With a
    tenant bound, it returns the ``dynamic_agents`` rows of that tenant only,
    read through ``tenant_session``. Only the org that owns the file
    (``_agents_file_owner``) imports file entries into its own rows. No other
    org ever reads the file.
    """
    org = _registry_tenant()
    if not org:
        return _read_agents_file()
    owner = _agents_file_owner(org)
    if not owner:
        _note_file_not_served()
    try:
        from acb_graph import tenant_session  # noqa: PLC0415
        from sqlalchemy import text  # noqa: PLC0415

        if owner:
            _sync_file_into_db(org)

        with tenant_session(org) as s:
            rows = s.execute(
                text(
                    f"SELECT {_DYNAMIC_AGENT_COLUMNS} FROM dynamic_agents "
                    "WHERE organization_id = CAST(:org AS uuid) ORDER BY name"
                ),
                {"org": org},
            ).fetchall()
    except Exception as exc:
        # Fail closed: the file is data of its owner only.
        _log.warning("agent.dynamic_load_failed", error=str(exc)[:200])
        return _read_agents_file() if owner else []
    out = [
        {
            "name": (r[0] or "").strip(),
            "description": (r[1] or "").strip(),
            "tags": r[2] if isinstance(r[2], list) else [],
            "status": (r[3] or "live").strip(),
            "agent_runtime": (r[4] or "maf").strip(),
            "repo_url": (r[5] or "").strip() or None,
            "repo_name": (r[6] or "").strip() or None,
            "local_path": (r[7] or "").strip() or None,
            "integrations": r[8] if isinstance(r[8], list) else [],
            "optional_integrations": (
                r[9] if isinstance(r[9], list) else []
            ),
            "dynamic": True,
        }
        for r in rows
    ]
    # Honor each agent's declared config.json runtime over the stored
    # value, so the executor and the UI route/label by what the agent
    # actually is rather than the registration heuristic.
    for a in out:
        rt = _declared_runtime(a["name"], a.get("local_path"))
        if rt:
            a["agent_runtime"] = rt
    return out


def _read_agents_file() -> list[dict]:
    """Return the stripped agents.json entries, or [] when absent or bad."""
    try:
        path = _get_agents_file()
        if not path.exists():
            return []
        agents: list[dict] = json.loads(path.read_text(encoding="utf-8"))
        return [_strip_agent_strings(a) for a in agents]
    except Exception:  # noqa: BLE001
        return []


def _agent_params(a: dict, organization_id: str) -> dict:
    """The bound parameters of one ``dynamic_agents`` row of *organization_id*."""
    return {
        "n": a["name"],
        "d": a.get("description", ""),
        "t": json.dumps(a.get("tags", [])),
        "s": a.get("status", "live"),
        "r": a.get("agent_runtime", "maf"),
        "ru": a.get("repo_url"),
        "rn": a.get("repo_name"),
        "lp": a.get("local_path"),
        "i": json.dumps(a.get("integrations", [])),
        "oi": json.dumps(a.get("optional_integrations", [])),
        "org": organization_id,
    }


_INSERT_DYNAMIC_AGENT = (
    "INSERT INTO dynamic_agents "
    f"({_DYNAMIC_AGENT_COLUMNS}, organization_id, updated_at) "
    "VALUES (:n,:d,CAST(:t AS jsonb),:s,:r,:ru,:rn,:lp,"
    "CAST(:i AS jsonb),CAST(:oi AS jsonb),CAST(:org AS uuid),now()) "
)


def _sync_file_into_db(organization_id: str) -> None:
    """Import each agents.json entry that the rows of *organization_id* lack.

    Task 2956. Only ``_load_dynamic_agents`` calls it, and only for the org
    that owns the file. It never deletes a row: the DB is the authority. A
    name that another org holds is skipped (``ON CONFLICT DO NOTHING``).
    """
    try:
        file_agents = _read_agents_file()
        if not file_agents:
            return

        from acb_graph import tenant_session  # noqa: PLC0415
        from sqlalchemy import text  # noqa: PLC0415

        with tenant_session(organization_id) as s:
            existing = {
                r[0] for r in s.execute(
                    text(
                        "SELECT name FROM dynamic_agents "
                        "WHERE organization_id = CAST(:org AS uuid)"
                    ),
                    {"org": organization_id},
                ).fetchall()
            }
            for a in file_agents:
                aname = a.get("name") or ""
                if aname in existing:
                    continue
                # Validate name before inserting — only accept well-formed slugs
                if not re.match(r"^[a-z0-9][a-z0-9-]{0,48}[a-z0-9]$", aname):
                    _log.warning("agent.sync_skipped_invalid_name", name=aname)
                    continue
                s.execute(
                    text(_INSERT_DYNAMIC_AGENT + "ON CONFLICT (name) DO NOTHING"),
                    _agent_params(a, organization_id),
                )
    except Exception as exc:
        _log.warning("agent.sync_failed", error=str(exc)[:200])


def _strip_agent_strings(a: dict) -> dict:
    """Return a copy of the agent dict with all top-level string values stripped."""
    return {
        k: (v.strip() if isinstance(v, str) else v)
        for k, v in a.items()
    }


def _get_agents_file() -> Path:
    """Locate agents.json for backward-compatible migration reads."""
    candidate = Path(__file__).resolve()
    for _ in range(8):
        candidate = candidate.parent
        if (candidate / "pyproject.toml").exists():
            return candidate / "agents.json"
    return Path.cwd() / "agents.json"


class _NameHeldElsewhere(Exception):
    """A ``dynamic_agents`` name that a row of another org holds."""


def _save_dynamic_agents(agents: list[dict]) -> None:
    """Upsert *agents* into the ``dynamic_agents`` rows of the bound tenant.

    Task 2956. With a tenant bound, it writes through ``tenant_session``
    only, and it never writes ``agents.json``, so the data of one org never
    reaches the shared file. The name is the primary key of the whole table.
    A name that a row of another org holds answers 409, and the answer does
    not say which org. Any other DB error answers 503. With no tenant bound,
    it writes the deployment file, as before.
    """
    org = _registry_tenant()
    if not org:
        try:
            _get_agents_file().write_text(
                json.dumps(agents, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception as exc:
            _log.warning("agent.file_save_failed", error=str(exc)[:200])
        _bump_registry_generation()
        return
    try:
        from acb_graph import tenant_session  # noqa: PLC0415
        from sqlalchemy import text  # noqa: PLC0415

        with tenant_session(org) as s:
            for a in agents:
                params = _agent_params(a, org)
                # Insert, else update the row of THIS org. Neither touches
                # a row of another org, and neither raises under row security.
                done = s.execute(
                    text(_INSERT_DYNAMIC_AGENT
                         + "ON CONFLICT (name) DO NOTHING RETURNING name"),
                    params,
                ).first() or s.execute(
                    text(
                        "UPDATE dynamic_agents SET description=:d, "
                        "tags=CAST(:t AS jsonb), status=:s, agent_runtime=:r, "
                        "repo_url=:ru, repo_name=:rn, local_path=:lp, "
                        "integrations=CAST(:i AS jsonb), "
                        "optional_integrations=CAST(:oi AS jsonb), "
                        "updated_at=now() WHERE name = :n "
                        "AND organization_id = CAST(:org AS uuid) RETURNING name"
                    ),
                    params,
                ).first()
                if not done:
                    raise _NameHeldElsewhere(a["name"])
    except _NameHeldElsewhere as exc:
        _log.info("agent.save_name_taken", name=str(exc))
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"The agent name {str(exc)!r} is not available. Choose another name.",
        ) from exc
    except Exception as exc:
        _log.warning("agent.save_failed", error=str(exc)[:200])
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The agent registry could not save. Try again later.",
        ) from exc
    _bump_registry_generation()


def _drop_from_agents_file(name: str) -> None:
    """Remove *name* from ``agents.json``. It adds nothing to the file.

    Task 2956. ``remove_agent`` calls it for the org that owns the file, so
    the import of ``_load_dynamic_agents`` does not bring a removed agent back.
    """
    try:
        entries = _read_agents_file()
        kept = [a for a in entries if a.get("name") != name]
        if len(kept) != len(entries):
            _get_agents_file().write_text(
                json.dumps(kept, indent=2, ensure_ascii=False), encoding="utf-8",
            )
    except Exception as exc:
        _log.warning("agent.file_drop_failed", name=name, error=str(exc)[:200])


def _validate_agent_name(name: str) -> str:
    """Reject agent names not in the static or dynamic allowlist.

    Performs case-insensitive matching against the registry so names
    stored with mixed case in the DB still resolve correctly.
    """
    safe = name.lower().strip()
    # Strip optional 'agent-' prefix so 'agent-project-manager' matches 'project-manager'
    if safe.startswith("agent-"):
        safe_no_prefix = safe[len("agent-"):]
    else:
        safe_no_prefix = safe

    # Build case-insensitive lookup maps
    registry_names = {a["name"].lower(): a["name"] for a in _AGENT_REGISTRY}
    dynamic_names = {a["name"].lower(): a["name"] for a in _load_dynamic_agents()}
    known_lower = {n.lower() for n in _KNOWN_AGENTS}
    all_allowed_lower = known_lower | set(registry_names.keys()) | set(dynamic_names.keys())

    if safe not in all_allowed_lower and safe_no_prefix not in all_allowed_lower:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Unknown agent {name!r}. "
                f"Registered: {sorted(all_allowed_lower)}"
            ),
        )

    # Return the canonical (DB-stored) name to preserve original casing
    if safe in all_allowed_lower:
        return registry_names.get(safe) or dynamic_names.get(safe) or safe
    return registry_names.get(safe_no_prefix) or dynamic_names.get(safe_no_prefix) or safe_no_prefix


# The sentinel a session carries when its real agent hasn't been resolved yet
# (e.g. /chat/active-sessions returns it for a Redis-active thread with no
# chat_session row yet). It must NEVER reach a run dispatch as a literal agent
# name — see _resolve_agent_for_run below.
_UNRESOLVED_AGENT_SENTINELS = {"unknown", "", "undefined", "null", "none"}


#: A leading ``@name`` addresses one agent in a room. Only leading, and only
#: one: "@crm what about @finance's number" asks crm about finance, it does
#: not start two runs. Multi-agent rooms work by ADDRESSING, not by broadcast —
#: a message that reaches every agent produces N answers to one question and
#: N times the cost, which is not what anyone means by "ask the room".
_MENTION_RE = re.compile(r"^\s*@([A-Za-z0-9][A-Za-z0-9._-]*)\s*")


#: The most turns that the route loads from the store for a caller that sent
#: no history. ``_get_messages`` selects whole rows (the tool events and the
#: agent state too), so this stays far under the turn bound of the assembler.
_STORED_HISTORY_TURNS = 200


def _stored_history(
    thread_id: str, member: str, *, room: Any, organization_id: str | None,
    current_id: str = "", reader: Any = None,
) -> list[dict[str, str]]:
    """The turns of *thread_id* that *member* may read, for the model.

    The history loader of a run whose caller sent no ``messages``.

    🔴 **room is the caller's room check, and it must be passed** (task
    5883). ``_get_messages`` applies the ``since_join`` waterline only with a
    room. Without it, the model read the turns from before a late joiner
    joined, and its answer could quote them. ``None`` means that the room
    layer is not there (:func:`_resolve_room`). ``_get_messages`` then asks
    whether the member sees the session at all.

    A turn that the member may not read (``redacted``) is left out, so the
    model never reads the notice as a turn. *reader* is the member's access,
    for the reply labels (``routes.chat.reader_access``, task 6875). *current_id* is the turn that
    this run sends. It is saved before the run, and it reaches the model as
    ``message``, so it does not come back as history (WS-51 S4).

    Fences: ``test_chat_prompt_saved_at_start.py`` (R8).
    """
    from gateway.routes.chat import _get_messages

    rows = _get_messages(
        thread_id, member, limit=_STORED_HISTORY_TURNS, room=room,
        reader=reader, organization_id=organization_id,
    )
    return [
        {"role": str(r.get("role") or "user"), "content": str(r.get("content") or "")}
        for r in rows
        if r.get("role") in ("user", "assistant")
        and not r.get("redacted")
        and str(r.get("content") or "").strip()
        and not (current_id and r.get("id") == current_id)
    ]


def _resolve_room(thread_id: str, email: str, organization_id: str | None):
    """This person's place in the room, or ``None`` when rooms are unavailable.

    ``None`` — not a refusal — means the room layer is not there AT ALL: no
    ``thread_id``, no ``email``, or the ``gateway.rooms`` import failed. The run
    path predates rooms and must keep working without them, and the caller
    reads ``None`` as "no room to enforce".

    A *failed lookup* is a different thing and does NOT come back as ``None``:
    ``resolve_room_access`` handles its own database errors and returns a
    RoomAccess with ``resolve_failed`` set and every capability false, so the
    caller refuses with "try again in a moment" rather than sending into a room
    it could not identify. Returning ``None`` there would have quietly restored
    the old permissive behaviour on every Postgres hiccup.
    """
    if not thread_id or not email:
        return None
    try:
        from gateway.rooms import resolve_room_access
        # S15 (§21): bound to the caller's tenant. With no tenant the lookup
        # fails closed and the answer refuses every capability.
        return resolve_room_access(
            thread_id, email, organization_id=organization_id,
        )
    except Exception:
        _log.warning("agent.room_resolve_failed", thread_id=thread_id[:12], exc_info=True)
        return None


async def _prepare_if_new_thread(
    room: Any, thread_id: str | None, organization_id: str | None,
    user: Any, agent_name: str,
) -> bool:
    """A run on a thread with no row makes a NEW chat, so open it first.

    H-227, fix round 3 of PR #616: the run doors do what ``POST
    /chat/sessions`` does before a new row. They refuse a run's id, then
    purge what the id left. A room that exists, or that the lookup could not
    resolve, is not new.

    H-242 (``projects_ai_chat.md`` §22.9):

    * **Step 1.** A room of ``None`` is "not new" ONLY for the internal
      service caller (``workspace._is_service_caller``). ``_resolve_room``
      gives ``None`` to a caller with no email, and when the lookup raises.
      Such a caller still goes through the step, and the step itself checks
      for the row under its lock, so a chat that exists loses nothing.
    * **Step 3.** The step makes the row too (``chat.open_new_session``), in
      the transaction that purges. So the run never writes with no row, and a
      late ``POST /chat/sessions`` finds the row and purges nothing. A failed
      insert answers 503, and the run does not start. The mint then finds the
      row, and changes nothing of it.

    True when the chat has a row now. From then on nothing of the run may make
    one, because a row that goes away was deleted (task 6075).
    """
    from gateway.routes import chat as chat_routes
    from gateway.routes.workspace import _is_service_caller

    if not thread_id:
        return False
    if room is None:
        if _is_service_caller(user):
            return False
    elif not getattr(room, "unknown_session", False) or getattr(room, "resolve_failed", False):
        return not getattr(room, "resolve_failed", False)
    # The row as the mint makes it: the member as the session names it.
    member = (getattr(user, "email", "") or "").strip()

    def _insert(s: Any) -> None:
        chat_routes._ensure_session_rows(s, thread_id, member, agent_name)

    try:
        await chat_routes.open_new_session(thread_id, organization_id, insert=_insert)
    except chat_routes.SessionOfAnotherTenant:
        # The same answer as a session that does not exist for this caller.
        raise HTTPException(status_code=404, detail="Session not found") from None
    return bool(organization_id)


def _shadow_join_first_message(
    room: Any, thread_id: str | None, agent_name: str, user: Any,
    organization_id: str | None, turn_id: str, sent: str, *, member_turn: bool,
) -> None:
    """WS-CO CO-4 (``chat_organization.md`` §7): start the shadow join match
    of a new chat, and return at once. Never raises.

    The stream door calls it once, after the mint made the chat row and saved
    the turn. It starts a task only for a turn that the member sent
    (*member_turn*: no Continue, no steer follow-up, no resume), in a chat
    with Mira that is the member's own (solo, or a chat with no row yet), and
    only while ``CHAT_JOIN_SHADOW_ORGS`` holds the org. The org and the member
    come from the verified session, never from the body (R5, R11). The words
    become a fingerprint HERE, so the task never holds them. The task itself
    checks that this turn is the first message of the chat, and the member
    sees nothing.
    """
    try:
        from gateway.chat_join_shadow import (
            fingerprint,
            schedule_first_message,
            shadow_allowed,
        )
        from gateway.rooms import room_is_solo

        if not (member_turn and thread_id and agent_name == "orchestrator"
                and shadow_allowed(organization_id)):
            return
        if room is None or getattr(room, "resolve_failed", False):
            return
        if not (getattr(room, "unknown_session", False) or room_is_solo(room)):
            return
        schedule_first_message(
            organization_id, getattr(user, "email", "") or "", thread_id, turn_id,
            fingerprint(sent),
        )
    except Exception as exc:  # A shadow never stops a run.
        _log.warning("chat_join_shadow.not_started", error=type(exc).__name__)


async def _guard_run_thread(
    user: UserContext, thread_id: str | None, agent_name: str = "",
) -> Any:
    """The room check and the new-chat step of the two run doors with no stream.

    H-227, fix round 3 of PR #616. ``POST /agent/run`` and ``/agent/run/async``
    took a client thread id with no room check, so a member who knew the id
    of another member's chat ran a shared agent in it and read that thread's
    folders. They now refuse a caller who may not send in the room, as the
    stream door does. The internal service principal has no room to check.
    These doors have no mint, so before H-242 a new thread got its row only
    at the fold. *agent_name* is the run's agent, for the row of a new chat.
    Returns the room, or None with no thread or a service caller.
    """
    import asyncio

    from gateway.routes.workspace import _is_service_caller

    if not thread_id:
        return None
    if _is_service_caller(user):
        return None
    org = getattr(user, "organization_id", None)
    room = await asyncio.to_thread(
        _resolve_room, thread_id, getattr(user, "email", "") or "", org,
    )
    if room is not None and not room.can_send:
        refuse_no_membership(user)  # final (task 6025)
        raise HTTPException(
            status_code=room.refusal_status, detail=room.denied("send messages"),
            headers=room.refusal_headers,
        )
    # Task 4831: a live run of another org on a thread with no row.
    from gateway.rooms import refuse_run_of_another_org  # noqa: PLC0415

    await refuse_run_of_another_org(room, thread_id, org)
    from gateway import chat_deleted

    await chat_deleted.refuse_if_deleted(room, thread_id, org)  # task 6075
    await _refuse_forward_thread(thread_id, org)
    from gateway.routes.chat import refuse_if_a_reply_is_hidden

    await refuse_if_a_reply_is_hidden(thread_id, user)  # task 6875
    await _prepare_if_new_thread(room, thread_id, org, user, agent_name)
    return room


def _bind_room_memory(
    room: Any, user: UserContext, agent: str, thread_id: str | None,
) -> None:
    """Task 6876: a batch run in a chat that others read gets the memory of the room.

    The two batch routes keep the caller's own address in the payload, and the
    executor makes it the memory id. In a shared chat ``save_memory`` then
    wrote the facts of the room into the caller's private memory. So the run
    takes the id that the stream route binds, and ``executor._bind_run_identity``
    keeps it. The claim stays in the payload, because the executor also makes
    it the key of the run's folder. In the member's own chat, and with no
    thread, nothing changes. A service caller has no room here. Fence:
    ``tests/unit/test_private_memory_in_rooms_r8.py``.
    """
    from gateway.rooms import room_reads_as_shared

    if not thread_id or not room_reads_as_shared(room):
        return
    from acb_memory import resolve_clearance
    from acb_skills.memory_tools import _set_memory_user_id

    _set_memory_user_id(resolve_clearance(
        actor=getattr(user, "email", "") or "", agent_name=agent, thread_id=thread_id,
        shared=True, organization_id=getattr(user, "organization_id", None),
    ).write)


#: The answer of a web door to a thread that holds a forwarded WhatsApp turn
#: (WS-WB WB-45, ``whatsapp_bots.md`` §14.3).
FORWARD_THREAD_REFUSAL = (
    "This chat holds a message that was forwarded on WhatsApp. "
    "Start a new chat to go on in the web app."
)


async def _refuse_forward_thread(thread_id: str | None, organization_id: str | None) -> None:
    """Refuse a web run in a thread that holds a forwarded WhatsApp turn.

    WS-WB WB-45. Only for an org of ``WHATSAPP_FORWARD_GUARD_ORGS``. The web
    chat sends each turn of the thread as a plain member turn, so a web run
    would read the forward as the member's words, with writes on and in each
    delegation head. The WhatsApp run frames the forward and marks it
    (``handoff.FOREIGN_TURNS``). A web run does neither, so it does not
    start. With the flag off, this reads no row and changes nothing. The
    org is the session's (R5). A fault of the read refuses (fail closed).
    Fence: ``tests/unit/test_wa_forward_path.py``.
    """
    if not thread_id or not organization_id:
        return
    from gateway.routes.whatsapp_channel import flags as _wa_flags

    if not _wa_flags.forward_guard_on(organization_id):
        return
    from gateway.routes.whatsapp_channel.bot_run import thread_holds_forward

    if await thread_holds_forward(str(organization_id), thread_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "forwarded_thread", "message": FORWARD_THREAD_REFUSAL,
                    "threadId": thread_id},
        )


def _room_agents(
    thread_id: str, organization_id: str | None,
) -> list[tuple[str, str]]:
    """[(agent_name, role)] for a room, primary first. Empty on any failure.

    Bound to the caller's tenant (S15, §21). With no tenant it is empty.
    """
    if not thread_id:
        return []
    try:
        from acb_graph import tenant_session
        from sqlalchemy import text
        with tenant_session(organization_id) as s:
            rows = s.execute(
                text(
                    "SELECT agent_name, role FROM chat_session_agent "
                    "WHERE session_id = :sid ORDER BY role DESC, added_at"
                ),
                {"sid": thread_id},
            ).fetchall()
        return [(r.agent_name, r.role) for r in rows]
    except Exception:
        return []


def _match_mention(mention: str, candidates: list[str]) -> str | None:
    """Match a typed ``@name`` against the agents present, forgivingly.

    People type ``@crm`` for ``crm-assistant``. Exact match wins,
    then the ``agent-`` prefix is optional, then a unique prefix match — but
    only if it is unique: an ambiguous mention falls through to the primary
    agent rather than guessing which colleague's agent to spend money on.
    """
    want = mention.strip().lower()
    if not want:
        return None
    lowered = {c.lower(): c for c in candidates}
    if want in lowered:
        return lowered[want]
    if f"agent-{want}" in lowered:
        return lowered[f"agent-{want}"]
    starts = [
        original for low, original in lowered.items()
        if low.startswith(want) or low.removeprefix("agent-").startswith(want)
    ]
    return starts[0] if len(starts) == 1 else None


def _address_agent(
    req: AgentRunRequest, room, organization_id: str | None = None,
) -> str:
    """Which agent answers this turn.

    A room can hold several agents (migration 139). An unaddressed turn goes to
    the primary; ``@name`` addresses one of the others. Outside a room — and
    for any mention that names nobody present — this is exactly
    ``_resolve_agent_for_run``, so nothing about single-agent chat changes.
    """
    requested = _resolve_agent_for_run(
        req.agent, req.thread_id, organization_id=organization_id,
    )
    if room is None or not req.thread_id:
        return requested

    message = str(req.payload.get("message") or "")
    match = _MENTION_RE.match(message)
    if not match:
        return requested

    present = [
        name for name, _role in _room_agents(req.thread_id, organization_id)
    ]
    if not present:
        return requested
    addressed = _match_mention(match.group(1), present)
    if not addressed or addressed == requested:
        return requested
    try:
        return _validate_agent_name(addressed)
    except Exception:
        return requested


#: How much of a turn the room sees before it is persisted. The transcript is
#: the durable record; this is the "Vijay asked…" line in the live rail, and a
#: whole message there would duplicate content the history endpoint serves with
#: the room's redaction rules applied.
_ROOM_PREVIEW_CHARS = 280


def _room_preview(req: AgentRunRequest) -> str:
    text_ = str(req.payload.get("message") or "").strip()
    if len(text_) <= _ROOM_PREVIEW_CHARS:
        return text_
    return text_[:_ROOM_PREVIEW_CHARS] + "…"


def _resolve_agent_for_run(
    agent: str | None,
    thread_id: str | None,
    *,
    organization_id: str | None = None,
) -> str:
    """Resolve the agent name for a run, recovering an unresolved sentinel.

    A chat session can carry ``agent_name='unknown'`` (the placeholder that
    ``/chat/active-sessions`` returns for a Redis-active thread whose
    ``chat_session`` row doesn't exist yet). If that poisoned value is dispatched
    verbatim, ``_validate_agent_name`` 422s with the raw registry list — the
    "Unknown agent 'unknown'" error users hit.

    When the requested agent is such a sentinel AND we have a ``thread_id``, the
    thread's most recent ``agent_run`` trace records the REAL agent that ran on
    it — recover from there before validating. Otherwise fall through to
    ``_validate_agent_name``, which now gives an actionable message for the
    sentinel instead of dumping the registry.
    """
    raw = (agent or "").strip()
    if raw.lower() not in _UNRESOLVED_AGENT_SENTINELS:
        return _validate_agent_name(raw)

    # Sentinel — try to recover the real agent from the run trace. The read
    # binds the caller's tenant (S15, §21). With no tenant it is skipped, and
    # the caller gets the actionable error below.
    if thread_id and organization_id:
        try:
            from acb_graph import tenant_session  # noqa: PLC0415
            from sqlalchemy import text  # noqa: PLC0415

            with tenant_session(organization_id) as s:
                rows = s.execute(
                    text(
                        "SELECT agent_name FROM agent_run "
                        "WHERE thread_id = :tid AND agent_name <> '' "
                        "ORDER BY started_at DESC LIMIT 10"
                    ),
                    {"tid": thread_id},
                ).fetchall()
            # Take the most recent trace whose agent is a REAL agent (skip any
            # sentinel that a prior run might itself have recorded). Filtering
            # in Python keeps the SQL free of expanding-bindparam subtleties.
            for r in rows:
                name = (r.agent_name or "").strip()
                if name and name.lower() not in _UNRESOLVED_AGENT_SENTINELS:
                    # Validate the recovered name (still guards against a stale
                    # trace pointing at a since-removed agent).
                    return _validate_agent_name(name)
        except Exception:  # noqa: BLE001 — fall through to the actionable error
            pass

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=(
            "This conversation isn't linked to an agent yet — please pick "
            "an agent to continue (the session's agent could not be resolved"
            f"{' from its history' if thread_id else ''})."
        ),
    )


# ---------------------------------------------------------------------------
# Webhook routing table
# Maps (source, event_type) → agent name.
# Phase 2: driven by each agent's config.json; here it is hard-coded for Phase 0.
# ---------------------------------------------------------------------------

#
# 🔴 **EMPTY SINCE 2026-08-25 (D52, WS-39 S1 repair round 1), and that is the
# decision.** Its three entries were all `("clickup", …)`; D52 deleted the
# ClickUp receiver, so they routed events nothing could send. An unmatched
# `(source, event_type)` is answered by `_route_webhook`'s no-route branch (it
# reports `known_routes`), which is the correct outcome — the alternative was a
# table promising a route into an integration that no longer exists.
_WEBHOOK_ROUTES: dict[tuple[str, str], str] = {}


# ---------------------------------------------------------------------------
# Request model for registering a new agent
# ---------------------------------------------------------------------------

class RegisterAgentRequest(BaseModel):
    name: str
    """Unique slug, e.g. ``"my-agent"``."""
    description: str = ""
    repo_url: str = ""
    """GitHub repo as ``owner/repo`` or full ``https://github.com/owner/repo`` URL."""
    local_path: str | None = None
    """Absolute path to a local agent directory (dev mode).  Takes priority over repo_url."""
    tags: list[str] = []
    integrations: list[str] = []
    optional_integrations: list[str] = []


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

async def _org_github_token() -> str:
    """The GitHub token of the caller's organization, or ``""``.

    WS-54 IN-7. A request for a customer reads the org connection only. It
    never reads the deployment ``GITHUB_TOKEN``, which is the operator's. With
    no connection the fetch goes out with no token, so it reads a public repo.

    WS-54 GH-3 (§6.3): an ``app`` row gives ``""``. The fetch needs Contents
    (read), and the App asks for none, so a public repo still works and a
    private one does not. An org with a private agent repo keeps the Advanced
    token.
    """
    org = current_tenant()
    if not org:
        return ""
    try:
        return await github_connection.stored_token_or_none(str(org)) or ""
    except Exception as exc:
        _log.warning("agent.github_token_unreadable", error=type(exc).__name__)
        return ""


#: Fix round 1, item 3: the words when an org on the GitHub App names a
#: private agent repository. The App has no Contents permission (G-9).
#: GitHub answers 404 to an unauthenticated read of a private repository AND of
#: one that does not exist, so the words name both (fix round 2, item 6).
PRIVATE_REPO_IN_APP_MODE = (
    "This repository is private or does not exist. If it is private, add an "
    "Advanced GitHub token in Integrations to read it."
)

_REPO_SLUG_RE = re.compile(r"\A[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}\Z")


async def _github_app_without_token() -> bool:
    """True when the org reads GitHub through the App only (no token row)."""
    org = current_tenant()
    if not org:
        return False
    try:
        return github_connection.is_app_row(await github_connection.connection(str(org)))
    except Exception as exc:
        _log.warning("agent.github_mode_unreadable", error=type(exc).__name__)
        return False


async def _private_repo_refusal(slug: str) -> HTTPException | None:
    """For an org on the App with no token: the refusal for a repository that
    GitHub does not show without a token, or ``None`` (fix round 1, item 3).

    raw.githubusercontent.com answers 404 for a private repository AND for a
    public one with no ``config.json``. So an unauthenticated ``GET
    /repos/{o}/{r}`` through the one GitHub door tells the two apart. A
    public repository with no ``config.json`` keeps the ``maf`` default. Any
    other case is a clear 422, never a silent ``maf`` registration.
    """
    from gateway.connections import github_app

    if not _REPO_SLUG_RE.match(slug) or not await _github_app_without_token():
        return None
    try:
        answer = await github_app.call("GET", f"/repos/{slug}")
    except github_app.GitHubCallFailed:
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"GitHub did not answer for {slug!r}. Try again.",
        )
    body = answer.body if isinstance(answer.body, dict) else {}
    if answer.status == 200 and body.get("private") is False:
        return None
    if answer.rate_limited():
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GitHub is busy. Try again in a minute.",
        )
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=PRIVATE_REPO_IN_APP_MODE,
    )


def _registry_orgs() -> frozenset[str]:
    # The one parse of AGENT_REGISTRY_ORGS. The chat push gate of the executor
    # reads the same rule (``acb_auth.agent_operator``).
    from acb_auth.agent_operator import registry_operator_orgs  # noqa: PLC0415

    return registry_operator_orgs(str(get_settings().agent_registry_orgs or ""))


async def _require_registry_operator(
    user: UserContext = Depends(get_current_user),
) -> None:
    """Only the platform operator changes the agent registry.

    ``agents:manage`` alone is not enough: every org's owner and admin hold
    it. The registry is deployment-wide, a register clones a repo with the
    operator's ``GITHUB_TOKEN`` (or reads a path on the server), and the code
    runs inside the shared gateway. ``AGENT_REGISTRY_ORGS`` names the orgs
    that may do it. Empty means none (fail closed). The org comes from the
    server-side ``UserContext``, never from the request.
    """
    org = str(user.organization_id or "").strip().lower()
    allowed = _registry_orgs()
    if org and ("*" in allowed or org in allowed):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only the platform operator can change the agent registry.",
    )


@router.get(
    "/config",
    summary="Fetch config.json from a GitHub agent repo or local path",
    # Task 4110: the same two checks as POST /agent. The read takes an
    # absolute server path or a GitHub fetch with the org token, so a member
    # who may not register an agent must not reach it. Fence:
    # ``tests/unit/test_agent_observability_route_gate.py``.
    dependencies=[require_permission("agents:manage"), Depends(_require_registry_operator)],
)
async def get_agent_config(
    repo: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Fetch and return the agent's config.json.

    ``repo`` may be:
    - ``owner/repo`` or ``https://github.com/owner/repo`` — fetched from GitHub
    - An absolute local path (``/path/to/dir`` or ``C:\\path\\to\\dir``) — read from disk

    Returns the parsed config dict, or raises 404 if not found.
    """
    import httpx  # noqa: PLC0415

    raw = repo.strip().rstrip("/")

    # ── Local path ─────────────────────────────────────────────────────────
    local = Path(raw)
    if local.is_absolute():
        # Resolve to prevent traversal tricks
        resolved = local.resolve()
        config_file = resolved / "config.json"
        if not resolved.is_dir():
            raise HTTPException(status_code=404, detail=f"Directory not found: {raw}")
        if not config_file.exists():
            raise HTTPException(status_code=404, detail="config.json not found in that directory.")
        try:
            return json.loads(config_file.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            raise HTTPException(status_code=422, detail="config.json is not valid JSON.")

    # ── GitHub ──────────────────────────────────────────────────────────────
    slug = raw.removeprefix("https://github.com/").removeprefix("http://github.com/")

    headers: dict[str, str] = {"Accept": "application/vnd.github.raw+json"}
    token: str = await _org_github_token()
    if token:
        headers["Authorization"] = f"token {token}"

    async with httpx.AsyncClient(timeout=8) as client:
        for branch in ("main", "master", "HEAD"):
            url = f"https://raw.githubusercontent.com/{slug}/{branch}/config.json"
            resp = await client.get(url, headers=headers)
            if resp.status_code == 200:
                try:
                    return resp.json()
                except Exception:  # noqa: BLE001
                    raise HTTPException(status_code=422, detail="config.json is not valid JSON.")

    if not token:
        refusal = await _private_repo_refusal(slug)
        if refusal is not None:
            raise refusal
    raise HTTPException(
        status_code=404,
        detail=f"config.json not found in {slug!r} (tried main, master, HEAD).",
    )


# ---------------------------------------------------------------------------
# Agent display-name (alias) overlay.
#
# An alias is a user-editable friendly name shown in the Agents page, chat, and
# observability.  It is a pure DISPLAY overlay: the canonical ``name`` stays the
# key for runs, avatars, localStorage, dispatch and DB rows.  Stored as ONE blob
# in the model_config table (survives deploys/reboots) keyed by canonical name,
# so it works uniformly for BOTH static built-in and dynamically-registered
# agents — the dynamic_agents.display_name column is deliberately NOT used (it
# can't cover built-ins).
# ---------------------------------------------------------------------------
_AGENT_ALIASES_KEY = "agent_aliases"


def _load_agent_aliases() -> dict[str, str]:
    """Return ``{canonical_name: alias}``.  Best-effort → ``{}`` on any error.

    MT-1j slice 5: scoped to the request's bound organization. Both call sites
    (`list_agents`/`get_agent` here and `observability.roster`) are HTTP
    handlers under the app-wide `require_authenticated`, so the tenant
    `_with_resolved_access` bound is in context; ``None`` outside a request
    hands `model_config._resolve_org` the argument it already receives today.
    Never taken from request input — R5 / `user_management_contract.md` R11.
    """
    try:
        from acb_llm.model_config import load_blob  # noqa: PLC0415
        blob = load_blob(
            _AGENT_ALIASES_KEY, {}, organization_id=current_tenant()
        )
        if isinstance(blob, dict):
            return {
                str(k): str(v).strip()
                for k, v in blob.items()
                if str(v).strip()
            }
    except Exception:  # noqa: BLE001
        pass
    return {}


def _set_agent_alias(name: str, alias: str) -> str:
    """Set (or clear, when *alias* is empty/blank) an agent's display name.

    Returns the stored alias ("" when cleared).  Raises only on a real DB write
    failure so the caller can surface it.
    """
    from acb_llm.model_config import load_blob, save_blob  # noqa: PLC0415
    org = current_tenant()          # MT-1j slice 5 — see _load_agent_aliases
    blob = load_blob(_AGENT_ALIASES_KEY, {}, organization_id=org)
    if not isinstance(blob, dict):
        blob = {}
    alias = (alias or "").strip()
    if alias:
        blob[name] = alias
    else:
        blob.pop(name, None)
    save_blob(_AGENT_ALIASES_KEY, blob, organization_id=org)
    return alias


def _stamp_tier_routing(agents: list[dict]) -> None:
    """Set ``tier_routed`` on each entry (WS-45 S3, ``ai_tier_routing.md`` §9).

    True when ``AI_TIER_ROUTING`` covers the agent. The value comes from
    ``tier_policy.tier_routing_on``, the ONE reader of the flag, so the chat
    and the executor cannot disagree. It fails closed: a fault marks every
    agent False, and the chat then draws its picker as today. The field
    carries a yes or no only, never a tier or a model.
    """
    # Imported here, as the other acb_skills reads of this module are. A
    # broken import must not arm the UI, so it marks every agent False.
    try:
        from acb_skills.tier_policy import tier_routing_on
    except Exception:
        tier_routing_on = None
    for a in agents:
        try:
            a["tier_routed"] = bool(tier_routing_on and tier_routing_on(a.get("name")))
        except Exception:
            a["tier_routed"] = False


def _stamp_retired(agents: list[dict], org: object) -> None:
    """Set ``retired`` on each specialist that organization *org* retired (RSA-3 row M).

    The pickers leave a marked entry out (``lib/offeredAgents.ts``). The entry stays,
    because an open chat of that agent reads its name and its tier from this list. The
    names are ``tool_packs.RETIRED_OWNERS``, and ``tool_packs.specialists_retired_on``
    is the ONE reader of the flag. Off the flag no entry gets the key, so the answer
    stays as it was. *org* is the caller's own organization, never a request field (R5).
    """
    from acb_skills import tool_packs as tp

    if not tp.specialists_retired_on(org):
        return
    for a in agents:
        if a.get("name") in tp.RETIRED_OWNERS:
            a["retired"] = True


def _stamp_ring_window(agents: list[dict]) -> None:
    """Set ``context_window`` on each covered entry (task 5883).

    A covered agent's chat fetches no model list, so its context ring had no
    server window and drew 128,000 tokens. It then compacted the chat at about
    102,000 tokens while the Router served a 1,000,000-token chain. The value
    is the least window over every Router tier, held to the server's history
    ceiling (``executor.auto_ring_window``), because the platform picks the
    tier of each turn. A number of tokens only, never a tier or a model.
    With routing off, or before the Router answered, no entry gets the field,
    and the ring keeps its static default.
    """
    try:
        from orchestrator.executor import auto_ring_window

        window = auto_ring_window()
    except Exception:
        window = None
    if not window:
        return
    for a in agents:
        if a.get("tier_routed"):
            a["context_window"] = int(window)


@router.get("", summary="List all registered agents")
async def list_agents(
    user: UserContext = Depends(get_current_user),
) -> list[dict]:
    """Return the merged static + dynamic agent registry.

    Includes ``behind_by`` (int) for GitHub Copilot agents: the number of
    commits the local clone is behind the remote.  Zero or absent means
    up-to-date.  Non-blocking — git operations time out after 5 s.
    """
    dynamic = _load_dynamic_agents()
    dynamic_names = {a["name"] for a in dynamic}
    # Static agents not overridden by dynamic entries come first
    # A COPY of each entry. The loop below writes each declared runtime into
    # the entry, and the executor reads ``_AGENT_REGISTRY`` for its label. A
    # write into the shared dict changed the label of the process on the first
    # GET /agent (WS-43n review): task-manager declares "maf" in config.json
    # and is labelled "github-copilot" here, on purpose.
    static = [dict(a) for a in _AGENT_REGISTRY if a["name"] not in dynamic_names]
    # Back-fill agent_runtime for legacy dynamic entries that predate the field
    # or have NULL in the DB column. WS-43n (§15.5): the default is "maf" for
    # every source. A repo URL no longer implies the Copilot SDK. An entry
    # that names a runtime keeps it, and its config.json still wins below.
    for a in dynamic:
        if not a.get("agent_runtime"):
            a["agent_runtime"] = "maf"
    merged = static + dynamic

    # Honor each agent's declared config.json runtime (authoritative over the
    # registration heuristic) so the picker groups MAF vs Copilot SDK by what
    # the agent actually is.  Covers static built-ins too (e.g. email-assistant
    # declares "runtime": "maf").  _load_dynamic_agents already applied this to
    # dynamic entries; re-applying here is idempotent and also fixes statics.
    for a in merged:
        rt = _declared_runtime(a["name"], a.get("local_path"))
        if rt:
            a["agent_runtime"] = rt

    # ── Git status: how many commits behind is each agent's clone? ─────
    settings = get_settings()
    agents_clone_dir = getattr(
        settings, "agents_clone_dir", "/tmp/acb_agents"
    )
    repos_root = Path(agents_clone_dir) / "repos"

    for a in merged:
        if a.get("agent_runtime") != "github-copilot":
            continue
        clone_path = repos_root / a["name"]
        if not (clone_path / ".git").is_dir():
            continue
        _pin_registry_clone(a["name"], clone_path)  # H-363
        behind = await _git_behind_count(str(clone_path))
        if behind > 0:
            a["behind_by"] = behind

    # Attach dependency-install health so the agents page can warn about unmet
    # deps (and any apt/system packages a build needs).
    try:
        from acb_skills.loader import read_dep_status  # noqa: PLC0415
        from gateway.routes.workspace import \
            _agent_workspace_dir  # noqa: PLC0415
        for a in merged:
            try:
                ws = _agent_workspace_dir(a["name"])
                ds = read_dep_status(ws) if ws is not None else None
                if ds:
                    a["dep_status"] = ds
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass

    # Overlay the user-set display name (alias) onto every agent, static or
    # dynamic.  Empty string when unset — the UI falls back to ``name``.
    aliases = _load_agent_aliases()
    for a in merged:
        a["display_name"] = aliases.get(a["name"], "")

    # WS-45 S3: which agents the tier policy covers, so the chat can drop
    # its model picker for exactly those, and name none itself.
    _stamp_tier_routing(merged)
    # Task 5883: the ring window of a covered agent, from the Router's table.
    _stamp_ring_window(merged)
    _stamp_retired(merged, getattr(user, "organization_id", None))

    # ── Access filter (org access control, enforcement seam 2) ────────────
    # This list feeds both the chat agent picker and the /agents management
    # pane. Anyone who can manage agents sees the whole registry; everyone
    # else sees only what they may actually run, so the picker never offers a
    # choice that would 403 on use.
    if not user.has_permission("agents:manage"):
        merged = [a for a in merged if user.can_run_agent(a["name"])]
        # Task 4110: a server path and the install health of each agent are
        # for an agent manager only. The trim makes a NEW dict for each
        # entry, at the end, so it covers the static, dynamic and cached
        # entries alike, and it never writes a shared registry dict.
        merged = [
            {k: v for k, v in a.items() if k not in MANAGER_ONLY_AGENT_KEYS}
            for a in merged
        ]

    return merged


#: The keys of a GET /agent item that only a holder of ``agents:manage``
#: reads (task 4110). ``local_path`` is a path on the server, and
#: ``dep_status`` is the install health of the agent workspace.
MANAGER_ONLY_AGENT_KEYS: frozenset[str] = frozenset({"local_path", "dep_status"})


#: The 403 detail of the self-mutation queue, for an org that may not review.
_MUTATION_REVIEWER_DENIED = (
    "Only an admin of the first-party organization or of a platform operator "
    "organization can review the self-mutation commits of an agent."
)


async def _require_mutation_reviewer(
    user: UserContext = Depends(get_current_user),
) -> None:
    """Only a first-party org or an operator org reviews self-mutation commits.

    The org passes when it is ``organization.first_party`` or it is in
    ``AGENT_REGISTRY_ORGS``. ``require_permission("agents:manage")`` runs
    first on each route, so the caller is also an owner or an admin.

    Why ``first_party`` and not only the registry list: self-mutation writes
    ``pending_commit`` rows only for a first-party org (MT-0b,
    ``orchestrator.mutation._self_mutation_permitted``), and RLS keeps each row
    in its org. On production the first-party org is not in the registry list,
    so the registry check alone locked out everyone who can see a row.

    The org comes from the server-side ``UserContext``, never from the request.
    A missing org, a missing row or a failed read is a 403 (fail closed).

    The rule itself is ``acb_auth.agent_operator.may_review_agent_commits``,
    the ONE implementation, with the one read of ``first_party``. The chat push
    gate of the executor calls it too, so the queue and a push from chat cannot
    drift. It never reads ``first_party`` for an empty org, which would answer
    for a sole org. Fences: ``tests/unit/test_mutation_queue_operator_only.py``
    and ``tests/unit/test_chat_autopush_reviewer_gate.py``.
    """
    from acb_auth.agent_operator import may_review_agent_commits  # noqa: PLC0415

    if await may_review_agent_commits(user.organization_id, user.has_permission):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN, detail=_MUTATION_REVIEWER_DENIED,
    )


#: The gate of the self-mutation review queue (2026-10-19). Every route under
#: ``/agent/mutations`` carries it, reads included.
#:
#: Before this, the eight routes checked only that the caller was signed in.
#: ``require_internal_auth`` proves the Next.js server sent the call, and every
#: BFF call carries that token. So any member of the org that owns a row, an
#: ``employee`` included, could approve it, which pushes to the agent's remote
#: or opens a monorepo PR with the operator's credentials. Reject and remutate
#: reset the shared clone, and delete removes the row with no trace.
#:
#: Two checks, in order: an org admin (``agents:manage``, owner and admin only,
#: migration 130), then an org that may review (``_require_mutation_reviewer``).
#: The reads take it too, because a diff is the source of a shared agent.
#: Fence: ``tests/unit/test_mutation_queue_operator_only.py``.
_MUTATION_QUEUE_GATE = [
    require_permission("agents:manage"),
    Depends(_require_mutation_reviewer),
]


@router.post("/{name}/pull", summary="Pull latest commits for an agent's local clone", dependencies=[require_permission("agents:manage"), Depends(_require_registry_operator)])
async def pull_agent(
    name: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Pull the latest commits from origin into the agent's local clone.

    Runs ``git pull --rebase`` (via ``_pull_latest``) so local pending
    commits are preserved on top of the updated remote.  Returns the
    before/after HEAD SHAs and how many commits were pulled.
    """
    import asyncio  # noqa: PLC0415

    agent_name = _validate_agent_name(name)
    settings = get_settings()
    agents_clone_dir = getattr(
        settings, "agents_clone_dir", "/tmp/acb_agents"
    )
    clone_path = Path(agents_clone_dir) / "repos" / agent_name

    if not (clone_path / ".git").is_dir():
        raise HTTPException(
            status_code=404,
            detail=f"No local clone found for {agent_name!r}. "
                   f"Run the agent once to create it.",
        )

    # Capture HEAD before pull
    head_before = ""
    try:
        proc = await asyncio.create_subprocess_exec(
            "git", "rev-parse", "HEAD",
            cwd=str(clone_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        if proc.returncode == 0:
            head_before = out.decode(errors="replace").strip()
    except Exception:  # noqa: BLE001
        pass

    # Pull latest. H-363: pin the clone from the registry first, so the
    # read credential goes to the agent's own repo, never to a rewritten
    # origin.
    _pin_registry_clone(agent_name, clone_path)
    pull_info: dict[str, Any] = {"strategy": "skipped"}
    try:
        from acb_skills.loader import _pull_latest  # noqa: PLC0415
        pull_info = _pull_latest(clone_path)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500,
            detail=f"git pull failed: {exc}",
        ) from exc

    # Capture HEAD after pull
    head_after = ""
    try:
        proc = await asyncio.create_subprocess_exec(
            "git", "rev-parse", "HEAD",
            cwd=str(clone_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        if proc.returncode == 0:
            head_after = out.decode(errors="replace").strip()
    except Exception:  # noqa: BLE001
        pass

    # Count how many new commits were pulled
    pulled_count = 0
    if head_before and head_after and head_before != head_after:
        try:
            proc = await asyncio.create_subprocess_exec(
                "git", "rev-list", "--count",
                f"{head_before}..{head_after}",
                cwd=str(clone_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=child_env(),
            )
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
            if proc.returncode == 0:
                pulled_count = int(
                    out.decode(errors="replace").strip() or "0"
                )
        except (ValueError, Exception):  # noqa: BLE001
            pass

    # Re-check behind_by for the response
    behind_after = await _git_behind_count(str(clone_path))

    _log.info(
        "agent.pulled",
        agent=agent_name,
        head_before=head_before[:8],
        head_after=head_after[:8],
        pulled=pulled_count,
        still_behind=behind_after,
        strategy=pull_info.get("strategy", "unknown"),
    )

    return {
        "agent": agent_name,
        "pulled": pulled_count,
        "behind_by": behind_after,
        "head_before": head_before[:8] if head_before else None,
        "head_after": head_after[:8] if head_after else None,
        "strategy": pull_info.get("strategy", "unknown"),
        "conflicts_resolved_by_llm": pull_info.get(
            "conflicts_resolved_by_llm", False
        ),
    }


@router.post("", status_code=status.HTTP_201_CREATED, summary="Register an agent from a GitHub repo", dependencies=[require_permission("agents:manage"), Depends(_require_registry_operator)])
async def register_agent(
    req: RegisterAgentRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Add a new agent to the dynamic registry and persist it to agents.json.

    Accepts either a GitHub URL (``repo_url``) or an absolute local directory
    path (``local_path``).  In both cases, if metadata fields are empty the
    endpoint reads ``config.json`` to fill them.  For GitHub repos a background
    git clone is also triggered so the agent is warm before its first run.
    """
    import httpx  # noqa: PLC0415

    # Validate name format
    if not re.match(r"^[a-z0-9][a-z0-9-]{0,48}[a-z0-9]$", req.name):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Agent name must be 2-50 lowercase letters, digits, or hyphens (no leading/trailing hyphens).",
        )

    # WS-67 OA-9b hardening: the name of an internal agent is reserved. A
    # registered ``worker`` would share ``cache_root/worker`` with the spawn child.
    # STU-G1: the name of a pack-only owner is reserved too, so no registered
    # agent shows in a list under the name of an owner that never runs.
    # SBX-4b1 (agent_sandbox.md §12.4 decision 11): the broker names
    # `user-tool` and `compute` are reserved too, because a registered agent
    # with either name would share the container key of a broker step.
    from acb_skills.agent_paths import BROKER_AGENT_NAMES

    reserved = {a["name"] for a in (*_INTERNAL_AGENTS, *_PACK_OWNER_AGENTS)}
    reserved |= BROKER_AGENT_NAMES
    if req.name.strip().lower() in reserved:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Agent name {req.name!r} is reserved for the platform.",
        )

    dynamic = _load_dynamic_agents()
    all_names = {a["name"] for a in _AGENT_REGISTRY} | {a["name"] for a in dynamic}
    if req.name in all_names:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Agent {req.name!r} is already registered.",
        )

    description = req.description or ""
    tags = req.tags or []
    integrations = req.integrations or []
    optional_integrations = req.optional_integrations or []

    # ── Determine source: local path or GitHub ──────────────────────────────
    local_path: str | None = None
    repo_url: str = (req.repo_url or "").strip().rstrip("/")
    repo_name: str = ""

    # WS-43n (maf_coding_engine.md §15.5): the repo's own config.json
    # "runtime" is the one source of the runtime. The request carries no
    # runtime field. So config.json is read on EVERY registration, not only
    # when the request leaves the metadata empty.
    declared_runtime: str | None = None

    # Detect local path: req.local_path set, or repo_url is an absolute path
    raw_input = req.local_path or (repo_url if Path(repo_url).is_absolute() else None)
    if raw_input:
        resolved = Path(raw_input).resolve()
        if not resolved.is_dir():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Local path does not exist: {raw_input}",
            )
        local_path = str(resolved)
        config_file = resolved / "config.json"
        if config_file.exists():
            try:
                cfg: dict = json.loads(config_file.read_text(encoding="utf-8"))
                if isinstance(cfg, dict):
                    declared_runtime = _normalize_runtime(cfg.get("runtime"))
                    # Fill only the metadata that the request left empty.
                    description = description or cfg.get("description", "")
                    tags = tags or cfg.get("tags", [])
                    integrations = integrations or cfg.get("integrations", [])
                    optional_integrations = optional_integrations or cfg.get("optional_integrations", [])
                _log.info("agent.config_read_local", name=req.name, path=local_path)
            except Exception as exc:  # noqa: BLE001
                _log.warning("agent.config_parse_failed", name=req.name, error=str(exc))
    else:
        # GitHub URL
        repo_name = repo_url.removeprefix("https://github.com/").removeprefix("http://github.com/")
        # WS-43n: config.json is fetched on every registration, for its
        # "runtime". The fetch fails CLOSED: when GitHub cannot answer, the
        # gateway cannot tell a Copilot repo from a MAF one, so it registers
        # nothing. A 404 means the repo declares nothing, so it gets "maf".
        # A 403 also registers as before, because the loader cannot clone a
        # repo that the token cannot read.
        gh_token: str = await _org_github_token()
        headers: dict[str, str] = {"Accept": "application/vnd.github.raw+json"}
        if gh_token:
            headers["Authorization"] = f"token {gh_token}"
        last_status: int = 0
        cfg = {}
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                for branch in ("main", "master", "HEAD"):
                    url = (
                        "https://raw.githubusercontent.com"
                        f"/{repo_name}/{branch}/config.json"
                    )
                    resp = await client.get(url, headers=headers)
                    last_status = resp.status_code
                    if resp.status_code == 200:
                        try:
                            cfg = resp.json()
                        except Exception:  # noqa: BLE001
                            cfg = {}
                        break
                    # Only a 404 tries the next branch. Any other status
                    # stops here, so a 5xx on main is not hidden by a 404 on
                    # master and HEAD.
                    if resp.status_code != 404:
                        break
        except Exception as exc:  # noqa: BLE001
            _log.warning(
                "agent.config_fetch_failed",
                name=req.name,
                error=str(exc),
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    f"Could not read config.json from {repo_name!r}, so the "
                    "agent runtime is unknown. Try again."
                ),
            ) from exc
        if last_status not in (200, 403, 404):
            _log.warning(
                "agent.config_fetch_failed",
                name=req.name,
                repo=repo_name,
                status=last_status,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    f"GitHub answered {last_status} for the config.json of "
                    f"{repo_name!r}, so the agent runtime is unknown. Try again."
                ),
            )
        if cfg and isinstance(cfg, dict):
            declared_runtime = _normalize_runtime(cfg.get("runtime"))
            description = description or cfg.get("description", "")
            tags = tags or cfg.get("tags", [])
            integrations = integrations or cfg.get("integrations", [])
            optional_integrations = (
                optional_integrations
                or cfg.get("optional_integrations", [])
            )
            _log.info(
                "agent.config_fetched",
                name=req.name,
                repo=repo_name,
            )
        elif last_status in (403, 404):
            # Fix round 1, item 3: an org on the App reads no private repo.
            # Refuse clearly, and never register it as `maf` with nothing.
            refusal = None if gh_token else await _private_repo_refusal(repo_name)
            if refusal is not None:
                raise refusal
            _log.warning(
                "agent.config_not_found_or_forbidden",
                name=req.name,
                repo=repo_name,
                status=last_status,
                hint=(
                    "Repo may be private or the GitHub token "
                    "may not have access to this organisation."
                ),
            )

    # WS-43n (D84, D92): a repo whose config.json DECLARES the Copilot
    # runtime gets a 400 with the migration text of §15.5. A repo that
    # declares nothing gets "maf". If such a repo still builds a Copilot
    # agent, the loader logs its deprecation line and the executor finds it
    # by the object (``is_copilot_agent``) until WS-43r refuses it. Agents
    # registered before this change keep their row and still run.
    if declared_runtime == "github-copilot":
        from acb_skills.loader import COPILOT_MIGRATION_TEXT

        _log.info(
            "agent.register_refused_copilot",
            name=req.name,
            source="local" if local_path else "github",
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Agent {req.name!r}: its config.json declares the runtime "
                "\"github-copilot\". " + COPILOT_MIGRATION_TEXT
            ),
        )
    agent_runtime = "maf"

    entry: dict = {
        "name": req.name,
        "description": description,
        "tags": tags,
        "status": "live",
        "agent_runtime": agent_runtime,
        "repo_url": repo_url or None,
        "repo_name": repo_name or None,
        "local_path": local_path,
        "integrations": integrations,
        "optional_integrations": optional_integrations,
        "dynamic": True,
    }
    dynamic.append(entry)
    _save_dynamic_agents(dynamic)
    _log.info("agent.registered", name=req.name, actor=user.email, source="local" if local_path else "github")

    # Eager background clone — only for GitHub repos (local paths need no cloning)
    if not local_path and repo_name:
        def _eager_clone(agent_name: str, repo_slug: str) -> None:
            try:
                from acb_skills.loader import load_agent  # noqa: PLC0415

                # Pass the full org/repo slug — load_agent splits when needed
                with load_agent(agent_name, repo_name=repo_slug):
                    pass
                _log.info("agent.eager_clone_done", name=agent_name)
            except Exception as exc:  # noqa: BLE001
                _log.warning("agent.eager_clone_failed", name=agent_name, error=str(exc))

        background_tasks.add_task(_eager_clone, req.name, repo_name)

    return entry


def _cleanup_agent_workspace(agent_name: str) -> bool:
    """Delete the clone-cache directory for *agent_name*.

    Returns ``True`` if the directory existed and was removed, ``False``
    if it didn't exist.  Errors (permissions, etc.) are logged and swallowed
    so cleanup failures don't block the API response.
    """
    import shutil as _shutil  # noqa: PLC0415

    try:
        from acb_common import get_settings  # noqa: PLC0415
        settings = get_settings()
        clone_root = Path(
            getattr(settings, "agents_clone_dir", "/tmp/acb_agents")
        ) / "repos"
        target = clone_root / agent_name
        if target.is_dir():
            _shutil.rmtree(target, ignore_errors=True)
            _log.info(
                "agent.workspace_cleaned",
                name=agent_name,
                path=str(target),
            )
            return True
        return False
    except Exception as exc:
        _log.warning(
            "agent.workspace_cleanup_failed",
            name=agent_name,
            error=str(exc),
        )
        return False


@router.delete("/{name}", summary="Remove a user-registered agent", dependencies=[require_permission("agents:manage"), Depends(_require_registry_operator)])
async def remove_agent(
    name: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Delete a dynamic agent from the registry and clean up its workspace.

    Built-in agents cannot be removed.  The agent's clone directory on disk
    is also deleted so stale artifacts don't linger in the file browser.
    """
    if name in _KNOWN_AGENTS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Built-in agent {name!r} cannot be removed via the API.",
        )
    dynamic = _load_dynamic_agents()
    new_dynamic = [a for a in dynamic if a["name"] != name]
    if len(new_dynamic) == len(dynamic):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent {name!r} not found.",
        )

    # ── Delete the DB row of this org only (task 2956) ───────────────
    org = _registry_tenant()
    if org:
        try:
            from acb_graph import tenant_session  # noqa: PLC0415
            from sqlalchemy import text  # noqa: PLC0415
            with tenant_session(org) as s:
                s.execute(
                    text(
                        "DELETE FROM dynamic_agents WHERE name = :n "
                        "AND organization_id = CAST(:org AS uuid)"
                    ),
                    {"n": name, "org": org},
                )
        except Exception as exc:
            _log.warning(
                "agent.db_delete_failed",
                name=name,
                error=str(exc),
            )
        if _agents_file_owner(org):
            _drop_from_agents_file(name)
        _bump_registry_generation()

    _save_dynamic_agents(new_dynamic)

    # ── Clean up workspace files on disk ─────────────────────────────
    import asyncio as _asyncio  # noqa: PLC0415
    await _asyncio.get_event_loop().run_in_executor(
        None, _cleanup_agent_workspace, name,
    )

    _log.info("agent.removed", name=name, actor=user.email)
    return {"deleted": name}


class PatchAgentRequest(BaseModel):
    display_name: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    integrations: list[str] | None = None
    optional_integrations: list[str] | None = None
    status: str | None = None


@router.patch("/{name}", summary="Update metadata for a user-registered agent", dependencies=[require_permission("agents:manage"), Depends(_require_registry_operator)])
async def patch_agent(
    name: str,
    req: PatchAgentRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Partially update an agent's metadata.

    The **display name (alias)** can be set for ANY known agent — static
    built-in or dynamic — because it is a separate display overlay that never
    mutates the built-in's code definition.  All OTHER metadata edits
    (description/tags/integrations/status) remain dynamic-only: built-ins are
    defined in code.

    When an agent's status is changed from ``"live"`` to anything else, its
    workspace files on disk are automatically cleaned up so stale artifacts
    don't linger in the file browser.
    """
    dynamic = _load_dynamic_agents()
    entry = next((a for a in dynamic if a["name"] == name), None)
    is_builtin = name in _KNOWN_AGENTS
    if entry is None and not is_builtin:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent {name!r} not found.",
        )

    # ── Display name (alias) — allowed for built-ins AND dynamic agents ──
    if req.display_name is not None:
        _set_agent_alias(name, req.display_name)

    # ── Other metadata edits are dynamic-only ────────────────────────
    other_fields = (
        req.description,
        req.tags,
        req.integrations,
        req.optional_integrations,
        req.status,
    )
    if any(f is not None for f in other_fields):
        if entry is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Built-in agent {name!r}: only the display name can be "
                    "changed via the API."
                ),
            )
        prev_status = entry.get("status", "live")
        if req.description is not None:
            entry["description"] = req.description
        if req.tags is not None:
            entry["tags"] = req.tags
        if req.integrations is not None:
            entry["integrations"] = req.integrations
        if req.optional_integrations is not None:
            entry["optional_integrations"] = req.optional_integrations
        if req.status is not None:
            entry["status"] = req.status
        _save_dynamic_agents(dynamic)

        # ── Clean up workspace when deactivating ─────────────────────
        if (
            req.status is not None
            and prev_status == "live"
            and req.status != "live"
        ):
            import asyncio as _asyncio  # noqa: PLC0415
            await _asyncio.get_event_loop().run_in_executor(
                None, _cleanup_agent_workspace, name,
            )

    _log.info("agent.patched", name=name, actor=user.email)
    # Return the current view (entry for dynamic; a minimal dict for built-ins),
    # always carrying the resolved display name.
    result = dict(entry) if entry is not None else {"name": name}
    result["display_name"] = _load_agent_aliases().get(name, "")
    return result


def fold_message_id(assistant_message_id: str | None, thread_id: str) -> str:
    """The chat_message id that the run's fold writes (WS-27bm S13, §19.4).

    The caller's own ``assistant_message_id`` wins, because the translator
    checkpoints that same row. Without one, the id is server-only: a fresh
    uuid4 that no event carries, and no response carries it before the mint
    wrote the row. RESUME-2b: the 200 of a late Approve names it AFTER the
    mint, to the member who approved only. The old fallback was
    ``assistant-{thread}-{run_id}``, and RUN_STARTED publishes ``runId`` to
    every room reader. So a member could insert that id first, become its
    run member, and make S13's WHERE decline the real fold for good.
    """
    return assistant_message_id or f"assistant-{thread_id}-{uuid.uuid4().hex}"


def _mint_run_row(
    thread_id: str, message_id: str, *, member: str, agent_name: str,
    organization_id: str | None, prompt: PromptToSave | None = None,
    make_chat: bool = True, authority: dict[str, Any] | None = None,
) -> None:
    """Create the agent row of a run before its stream opens (WS-27bm S14, §20).

    Only the server creates an agent row. The browser and the translator may
    update this row under the S13 rules, and may not insert one. The row
    starts with no content, so ``_get_messages`` hides it until the first
    checkpoint. Its author is the agent that runs, and its run member is the
    member who started the run.

    The mint only inserts. When a row with this id exists, the mint changes
    nothing. It is best effort. On a failure it logs ``agent.mint_failed``
    and the run goes on, because the fold still inserts the row at the end.

    WS-51 S4: *prompt* is the member's turn, which goes in FIRST, in the
    same worker call and after the same ``_ensure_session``. One call keeps
    one time budget on the path to the first byte. A failed prompt write
    logs ``agent.prompt_save_failed`` and the mint still runs. The browser
    save still writes the turn.

    Task 6075: *make_chat* False says that the chat has a row. When a delete
    took it, the mint makes no row again and writes nothing.

    Task 6875: *authority* is the label of the reply, read before the run. The
    row keeps its first label, so the label of the fold does not replace it.
    """
    import time

    from gateway.routes.chat import (
        MessageRecord,
        _ensure_session,
        _newest_stamp,
        _upsert_messages,
    )

    run_member = (member or "").strip().lower()
    try:
        # The parent session must exist before the message FK insert. It
        # takes the email as the session stores it, the same as the fold.
        # S15 (§21): every write binds the run's tenant, which the route
        # resolved from the server-side identity. No tenant fails closed.
        _ensure_session(
            thread_id, (member or "").strip(), agent_name,
            organization_id=organization_id, make=make_chat,
        )
    except Exception as exc:  # The mint must never stop a run.
        _log.warning(
            "agent.mint_failed",
            thread_id=thread_id[:12], message_id=message_id[:40],
            error=str(exc)[:200],
        )
        return
    # Task 4146: the turn goes after every row of the chat. The read shares
    # this call's time budget, and a failed read gives None.
    newest = _newest_stamp(thread_id, organization_id=organization_id)
    if prompt is not None:
        prompt = _prompt_after(prompt, newest)
        _write_prompt_row(
            thread_id, prompt, member=member, agent_name=agent_name,
            organization_id=organization_id,
        )
    try:
        _upsert_messages(
            thread_id,
            [MessageRecord(
                id=message_id, role="assistant", content="",
                timestamp=_mint_stamp(int(time.time() * 1000), prompt, newest),
                author_email=agent_name, author_kind="agent",
            )],
            actor_email=run_member, agent_name=agent_name,
            authority=authority,
            mint=True,
            organization_id=organization_id,
        )
    except Exception as exc:  # The mint must never stop a run.
        _log.warning(
            "agent.mint_failed",
            thread_id=thread_id[:12], message_id=message_id[:40],
            error=str(exc)[:200],
        )


#: How long the run waits for its mint before it opens the stream (S14 fix
#: round 1). The mint is best effort, so a slow database must not hold the
#: first byte of the reply. WS-51 S4: the prompt save shares this budget.
_MINT_TIMEOUT_S = 2.0


async def _mint_run_row_bounded(
    thread_id: str, message_id: str, *, member: str, agent_name: str,
    organization_id: str | None, prompt: PromptToSave | None = None,
    make_chat: bool = True, authority: dict[str, Any] | None = None,
) -> None:
    """``_mint_run_row`` in ONE worker thread, bounded by ``_MINT_TIMEOUT_S``.

    The member's turn (*prompt*) and the agent row share the one call and
    the one budget, so a stalled database holds the first byte for 2 s at
    most, and holds one worker, not two.

    On a timeout it logs ``agent.mint_failed`` with the reason ``timeout``,
    and the run goes on. The thread can still finish later. The mint only
    inserts, and the prompt upsert is idempotent by id, so a late write
    changes no row that a checkpoint, the browser or the fold wrote first.
    """
    import asyncio

    try:
        await asyncio.wait_for(
            asyncio.to_thread(
                _mint_run_row, thread_id, message_id,
                member=member, agent_name=agent_name,
                organization_id=organization_id, prompt=prompt, make_chat=make_chat,
                authority=authority,
            ),
            _MINT_TIMEOUT_S,
        )
    except TimeoutError:
        _log.warning(
            "agent.mint_failed",
            thread_id=thread_id[:12], message_id=message_id[:40],
            reason="timeout",
        )
        if prompt is not None:
            _log.warning(
                "agent.prompt_save_failed",
                thread_id=thread_id[:12], message_id=prompt.message_id[:40],
                reason="timeout",
            )


#: The longest browser message id that the run route saves (WS-51 S4). A
#: browser id is a nanoid of 21 characters.
_PROMPT_ID_MAX = 128


class PromptToSave(BaseModel):
    """The member's turn that the run route saves for the browser (WS-51 S4)."""

    message_id: str
    content: str
    timestamp_ms: int
    custom_events: list[Any] = []
    #: WS-63 D-PZ-37: True only when the member typed the turn in the
    #: message box (the request's mark). The row keeps it in
    #: ``chat_message.member_typed``, and only a True row is the member's
    #: own words for the summary job.
    member_typed: bool = False


def _mint_stamp(
    now_ms: int, prompt: PromptToSave | None, newest: int | None = None,
) -> int:
    """The stamp of a run's agent row (task 4146).

    It is the server's clock, and one millisecond after the run's prompt at
    least. The prompt is stamped first, in the same worker call, so the two
    can share one millisecond. The gateway then sorts by ``id``, and a random
    id puts the reply above its prompt. *newest* is the newest stamp of the
    chat (``chat._newest_stamp``), and the row goes after it too.
    """
    stamp = now_ms
    if prompt is not None:
        stamp = max(stamp, prompt.timestamp_ms + 1)
    if newest is not None:
        stamp = max(stamp, newest + 1)
    return stamp


def _prompt_after(prompt: PromptToSave, newest: int | None) -> PromptToSave:
    """*prompt*, stamped after every row of its chat (task 4146).

    *newest* is the newest stamp of the chat, read before the write
    (``chat._newest_stamp``). A slow browser clock, or a row that code from
    before task 4146 saved with a fast stamp, would otherwise sort the new
    turn above the reply before it. With no read, the stamp stays.
    """
    if newest is None or prompt.timestamp_ms > newest:
        return prompt
    return prompt.model_copy(update={"timestamp_ms": newest + 1})


def prompt_to_save(
    *, thread_id: str | None, message_id: str, text: str, timestamp: Any,
    actor: str, room: Any, supersedes: str = "", card_answer: Any = None,
    typed: bool = False, example_ask: bool = False,
) -> PromptToSave | None:
    """The turn to save at run start, or ``None`` when the server saves nothing.

    WS-51 S4 (``chat_run_continuity.md`` §4). The browser saves the member's
    turn too, a moment later. The server writes the SAME row id, so the
    browser's save updates that row and never adds a second one. So the server
    saves only when the browser named its id. An old bundle, or an API caller,
    sends no id, and keeps the old behaviour.

    The author is never in this record. ``_upsert_messages`` stamps a human
    turn with the caller, from the session. A caller who may not send in the
    room (``can_send``) saves nothing, and so does a room that the lookup could
    not resolve.

    The time is the browser's own stamp of the turn, which the browser save
    writes too. Its earlier turns carry the browser clock, so a server clock
    could sort this turn above the reply before it. With no stamp, the server
    clock is used.

    Task 4146: the stamp is never after the server's clock. The reply carries
    the server's clock (the mint, the chat proxy's checkpoint), so a fast
    browser clock sorted the reply above its prompt for every later read. A
    slow browser clock keeps its own stamp, as before.

    *typed* is the request's mark (WS-63 D-PZ-37): True only when the member
    typed the turn in the message box. A card answer is never typed, so the
    mark of a card answer is False.

    *example_ask* is True when the member tapped an example question (task
    7135). The row keeps it as a marker, as it keeps ``edited``, and
    ``gateway.setup_status`` reads it. A card answer is no example.
    """
    import time

    mid = (message_id or "").strip()
    words = text or ""
    if not thread_id or not mid or len(mid) > _PROMPT_ID_MAX or not words.strip():
        return None
    if not (actor or "").strip():
        return None
    if room is None or getattr(room, "resolve_failed", False):
        return None
    if not getattr(room, "can_send", False):
        return None
    now = int(time.time() * 1000)
    ts = timestamp if isinstance(timestamp, int) and not isinstance(timestamp, bool) else 0
    if not 0 < ts < 2**53:
        ts = now
    ts = min(ts, now)
    # An edit keeps its "Edited" marker after a reload, as the browser's own
    # save writes it (lib/chatEdit.ts `editedMarker`).
    marker = [{"name": "edited", "value": {"supersedes": supersedes}}] if supersedes else []
    # A card answer that went as a new message keeps its display (owner
    # report, 2026-10-13), as the browser's own save writes it
    # (`lib/cardAnswer.ts`). Only an envelope that says the same thing takes
    # one, so no other turn can draw as an answered card (review of #942).
    from gateway.chat_recovery import card_answer_marker  # noqa: PLC0415

    card = card_answer_marker(words, card_answer) if card_answer is not None else None
    if card is not None:
        marker.append(card)
    if example_ask is True and card_answer is None:
        marker.append({"name": "example_ask", "value": {}})
    return PromptToSave(
        message_id=mid, content=words, timestamp_ms=ts, custom_events=marker,
        member_typed=typed is True and card_answer is None,
    )


def _write_prompt_row(
    thread_id: str, prompt: PromptToSave, *, member: str, agent_name: str,
    organization_id: str | None,
) -> bool:
    """Write the member's turn (WS-51 S4). True on a write. Never raises.

    The caller has made the chat row (``_ensure_session``). The write goes
    through the one upsert seam, ``_upsert_messages``, bound to the run's
    tenant, which the route took from the server-side identity. The seam
    passes the text through ``storable`` and stamps the author from
    ``member``. The id comes from the browser, so the seam declines it when
    it names a row that is not this member's own turn: an agent row, a
    system row, or another member's turn.

    It is best effort, as the mint is. On a failure it logs
    ``agent.prompt_save_failed`` and the run goes on, because the browser save
    still writes the turn. That row then has no mark, so it counts for
    nothing (D-PZ-37).

    It is the one writer of ``chat_message.member_typed`` (WS-63 D-PZ-37):
    the mark of the request, True or False. The browser save names no mark,
    so it cannot change this one.
    """
    from gateway.routes.chat import MessageRecord, _upsert_messages

    try:
        declined = _upsert_messages(
            thread_id,
            [MessageRecord(
                id=prompt.message_id, role="user", content=prompt.content,
                timestamp=prompt.timestamp_ms,
                custom_events=list(prompt.custom_events),
            )],
            actor_email=member, agent_name=agent_name,
            member_typed=prompt.member_typed is True,
            organization_id=organization_id,
        )
        return not declined
    except Exception as exc:  # The save must never stop a run.
        _log.warning(
            "agent.prompt_save_failed",
            thread_id=thread_id[:12], message_id=prompt.message_id[:40],
            error=str(exc)[:200],
        )
        return False


def _save_steered_prompt(
    thread_id: str, prompt: PromptToSave, *, member: str, agent_name: str,
    organization_id: str | None, make_chat: bool = True,
) -> bool:
    """Save a steered turn (WS-51 S4). It runs AFTER the 202 is sent.

    The route adds it as a background task, so a slow database never holds
    the answer to a steer. A steer starts no run, so no mint shares this
    call. The chat row is made first when it is missing, but never when
    *make_chat* is False: a delete took that row (task 6075).
    """
    from gateway.routes.chat import _ensure_session, _newest_stamp

    try:
        _ensure_session(
            thread_id, (member or "").strip(), agent_name,
            organization_id=organization_id, make=make_chat,
        )
    except Exception as exc:  # A background save must never raise.
        _log.warning(
            "agent.prompt_save_failed",
            thread_id=thread_id[:12], message_id=prompt.message_id[:40],
            error=str(exc)[:200],
        )
        return False
    # Task 4146: the steer goes after every row of the chat.
    newest = _newest_stamp(thread_id, organization_id=organization_id)
    return _write_prompt_row(
        thread_id, _prompt_after(prompt, newest), member=member,
        agent_name=agent_name, organization_id=organization_id,
    )


async def _extract_run_memory(
    run_id: str,
    extract_user: str,
    history: list[dict[str, str]],
    message: str,
    folded: dict[str, Any] | None,
    *,
    agent_name: str,
    thread_id: str,
    member: str = "",
    holds_mail: bool | None = None,
    organization_id: str | None = None,
    org_readable: bool = False,
) -> bool:
    """Extract one finished turn into Mem0, and record its Graphiti episode.
    Returns True when it extracted into Mem0.

    Best-effort: it never raises, so it never kills the relay.

    WS-17 EM-G11f3 (section 12.3.13.9.1, item 2): a run that holds mail
    writes to neither store. *holds_mail* is the answer of
    ``acb_skills.egress.run_holds_mail`` that the route took at the run end.
    With ``None`` this function asks the predicate itself, with the session
    and the *member* of the run. An error reads as mail. The Graphiti episode
    of the member's message went at the run START, before the mark was
    known. It goes here now, after the same check.

    H-236: a covered run's conversation holds member data from a sandboxed
    turn, and memory is a store that later runs read. So the extraction is
    skipped for a run that bound ``no_egress``. The run decided that at its
    own start and recorded it by run id (``executor.run_was_no_egress``).
    Nothing in the request reaches that answer, and an error skips the
    extraction too. Fences: ``tests/unit/test_delegation_no_egress.py`` and
    ``tests/unit/test_mail_copies_in_chat_stores.py``.

    Task 4732 (WB-45 follow-up): a thread that holds a forwarded WhatsApp
    turn is never extracted into Mem0. The web chat sends the forward as a
    plain member turn, so Mem0 would store a third party's words as the
    member's own. This holds with ``WHATSAPP_FORWARD_GUARD_ORGS`` off too.
    *organization_id* is the session's org (R5). With no org, or a fault of
    the read, nothing is extracted (fail closed). The Graphiti episode holds
    only the member's own *message*, so it still goes. Fence:
    ``tests/unit/test_memory_forward_guard.py``.

    Task 6173: the store of one member keeps no chat that another member wrote
    in. The scope ``room:<thread>`` of a shared chat keeps it. Fence:
    ``tests/unit/test_private_memory_in_rooms_r8.py``.

    Task 6098: the Graphiti episode goes only when *org_readable* is True,
    which is ``rooms.room_is_org_readable`` of the chat. Every member of the
    organization searches the graph, so a chat that not all of them may read
    writes no episode. Fence: ``tests/unit/test_chat_episode_audience_r8.py``.
    """
    if not (extract_user and folded):
        return False
    from gateway.routes.whatsapp_channel.bot_run import forward_blocks_memory

    forward_skip = await forward_blocks_memory(organization_id, thread_id)
    if holds_mail is None:
        try:
            from acb_skills.egress import run_holds_mail
            holds_mail = await run_holds_mail(
                agent_name, {"session_id": thread_id, "member": member})
        except Exception:  # fail closed: the run holds mail
            holds_mail = True
    if holds_mail:
        _log.info("agent.run_end_memory_extraction_skipped_mail",
                  thread_id=thread_id[:12])
        return False
    try:
        from orchestrator.executor import run_was_no_egress
        skip = run_was_no_egress(run_id)
    except Exception:  # fail closed: no extraction
        skip = True
    if skip:
        _log.info("agent.run_end_memory_extraction_skipped_no_egress",
                  thread_id=thread_id[:12])
        return False
    extracted = False
    try:
        from acb_memory import add_memories_background
        from gateway.chat_fold import build_extraction_conversation

        conv = None if forward_skip else build_extraction_conversation(history, message, folded)
        if forward_skip:
            _log.info("agent.run_end_memory_extraction_skipped_forward",
                      thread_id=thread_id[:12])
        if conv and not extract_user.startswith("room:"):
            from gateway.routes.memory import other_member_wrote

            if await other_member_wrote(organization_id, extract_user, thread_id):
                conv = None
                _log.info("agent.run_end_memory_extraction_skipped_other_author",
                          thread_id=thread_id[:12])
        if conv:
            await add_memories_background(extract_user, conv, agent_id=agent_name)
            extracted = True
    except Exception:  # extraction must never kill the relay
        _log.warning("agent.run_end_memory_extraction_failed",
                     thread_id=thread_id[:12])
    if member and message and org_readable:
        try:
            from acb_memory import add_episode
            await add_episode(
                name=f"agent:{agent_name}:{member[:20]}",
                content=message[:500],
                source_description=f"agent_{agent_name}",
                # KG-9: the bound tenant names the episode's group.
            )
        except Exception:  # an episode must never kill the relay
            _log.warning("agent.run_end_episode_failed", thread_id=thread_id[:12])
    return extracted


#: The first event of each type that the member sees, and the name of its mark.
_TIMING_MARKS: dict[str, str] = {
    "RUN_STARTED": "started_ms",
    "TOOL_CALL_START": "first_tool_ms",
    "SUB_AGENT_TEXT_DELTA": "first_sub_text_ms",
    "TEXT_MESSAGE_CONTENT": "first_text_ms",
}


class _RunTiming:
    """The times the member waits in one streamed run (chat speed, 2026-10-25).

    Each mark counts from the arrival of the request. It reads the TYPE of an
    event and never its text. :func:`run_agent_stream_endpoint` logs one line,
    ``agent.run_timing``, when the stream ends: at the finish, at an error, or
    when the client goes away (the run itself goes on). Fence:
    ``tests/unit/test_chat_speed_slice2.py``.
    """

    def __init__(self, started: float) -> None:
        self._started = started
        self._marks: dict[str, int] = {}
        self.outcome = "disconnected"

    def _ms(self) -> int:
        return round((time.monotonic() - self._started) * 1000)

    def see(self, evt: Any) -> None:
        kind = evt.get("type") if isinstance(evt, dict) else None
        mark = _TIMING_MARKS.get(str(kind))
        if mark and mark not in self._marks:
            self._marks[mark] = self._ms()
        if kind == "RUN_FINISHED":
            self.outcome = "finished"
        elif kind == "RUN_ERROR":
            self.outcome = "error"

    def fields(self) -> dict[str, Any]:
        return {**self._marks, "total_ms": self._ms(), "outcome": self.outcome}


def _send_once_id(
    *, org: str | None, thread_id: str | None, member: str, room: Any,
    raw_id: str, supersedes: str, continuation: bool, followup: bool,
) -> str:
    """The id that keys this send (HRD-17a), or ``""`` for the old path.

    The checks run in this order, and the flag read is the first, so with
    the flag off nothing else runs and no Redis call is made (R10). A send
    keys only with an org and a member of the session, a thread, a room
    (the reader's right to the room is checked above), and a valid id
    (R7). An edit, a RESUME-2a continuation and a steer follow-up never key
    (R8): each one is no repeat of an earlier send.
    """
    from orchestrator.send_once import send_id, send_once_on

    if not send_once_on(org):
        return ""
    if not (thread_id and (member or "").strip() and room is not None):
        return ""
    if supersedes or continuation or followup:
        return ""
    return send_id(raw_id)


def _send_once_answer(
    thread_id: str, run_id: str, *, replay: bool, room: Any = None,
    organization_id: str | None,
) -> StreamingResponse:
    """The answer to a repeat of a send (HRD-17a, R1 and R2). It starts no
    run. ``X-Run-Id`` names the stored run, because the BFF binds its reader
    to it (``lib/runBinding.ts``).

    *replay*: the stream holds the stored run, so the ONE replay sends it,
    live or final. Else the run is final and its stream is gone or holds a
    newer run, so the answer is one ``RUN_FINISHED`` of the stored run, and
    the client reads the saved row.

    *room* is the ``RoomAccess`` of the stream door. The replay then follows
    the RESUME-2d rule of `/reconnect` (:func:`_replay_ok`). A member who
    may not see the whole run gets only the end frame with ``withheld: true``.
    *organization_id* is the session's org (task 4348 slice 2b-2a).
    """
    async def _events() -> AsyncIterator[str]:
        if replay:
            async for line in _replay_run_events(
                thread_id, "0-0", expect_run_id=run_id, room=room,
                organization_id=organization_id,
            ):
                yield line
        else:
            yield "data: " + json.dumps(
                {"type": "RUN_FINISHED", "runId": run_id, "threadId": thread_id},
            ) + "\n\n"

    _log.info("agent.send_once_repeat", thread_id=thread_id[:12],
              run_id=run_id[:12], replay=replay)
    return StreamingResponse(
        _events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
            "X-Run-Id": run_id,
        },
    )


def _send_once_refused(error: str, message: str, thread_id: str) -> HTTPException:
    """The 409 of a send that the key refuses (HRD-17a, R6 and BUSY)."""
    _log.info("agent.send_once_refused", error=error, thread_id=thread_id[:12])
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={"error": error, "message": message, "threadId": thread_id},
    )


@router.post("/run/stream", summary="Stream a named agent run as AG-UI SSE events")
async def run_agent_stream_endpoint(
    req: AgentRunRequest,
    _request: Request,
    user: UserContext = Depends(get_current_user),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    _continuation: Any = Depends(_no_continuation),
) -> Response:
    """Stream a named-agent run as AG-UI Server-Sent Events.

    Returns an ``text/event-stream`` response emitting AG-UI protocol events:
    ``RUN_STARTED``, ``TOOL_CALL_START``, ``TOOL_CALL_ARGS``, ``TOOL_CALL_RESULT``,
    ``TEXT_MESSAGE_CONTENT``, ``RUN_FINISHED`` / ``RUN_ERROR``.

    The Next.js ``/api/agent/chat`` route already knows how to translate this
    stream to the frontend SSE format — it is the same translation layer used
    for the orchestrator's ``/copilot/chat`` endpoint.

    Use this instead of ``POST /agent/run`` whenever the caller wants live
    tool-call visibility (e.g. the control-plane chat UI).

    RESUME-2a: this route is also the ONE starter of a continuation run.
    :func:`_resume_from_row` calls it with ``_continuation``, a
    :class:`ResumeLaunch`. Then no member turn shows, the cap slot is the one
    that ``_resume_from_row`` took, the executor gets ``resume_call``, and
    the run starts with no reader (``stream_relay.start_detached``).
    """
    _route_started = time.monotonic()
    import asyncio

    from orchestrator.executor import run_agent_stream  # noqa: PLC0415

    # RESUME-2a: only a direct call of `_resume_from_row` passes a launch. The
    # HTTP value is None (`_no_continuation`), and a direct call that names
    # none gets the Depends marker, which is not a launch.
    _resume_launch = _continuation if isinstance(_continuation, ResumeLaunch) else None

    # Room guard: sending is a contributor's act. A viewer invited to WATCH a
    # conversation must not be able to drive its agents — otherwise "add them
    # as a viewer" is a one-click way around the room's roles entirely.
    actor_email = getattr(user, "email", "") or ""
    # S15 (§21): the tenant from the server-side identity, never the body.
    _room_org = getattr(user, "organization_id", None)
    room = await asyncio.to_thread(
        _resolve_room, req.thread_id or "", actor_email, _room_org,
    )
    if room is not None and not room.can_send:
        # Task 6025: a person in no organization gets the final 403
        # `no_membership`. The room check cannot tell that from an outage.
        refuse_no_membership(user)
        raise HTTPException(
            status_code=room.refusal_status, detail=room.denied("send messages"),
            headers=room.refusal_headers,
        )
    # Task 4831: a live run of another org on a thread with no row. Before
    # the mint, the turn route, a steer, a bare stop and a supersede.
    from gateway.rooms import refuse_run_of_another_org  # noqa: PLC0415

    await refuse_run_of_another_org(room, req.thread_id, _room_org)
    # Task 6075: a chat that the member deleted starts no run, also a retry.
    from gateway import chat_deleted

    await chat_deleted.refuse_if_deleted(room, req.thread_id, _room_org)
    # WS-WB WB-45: no web run in a thread that holds a forwarded WhatsApp turn.
    await _refuse_forward_thread(req.thread_id, _room_org)

    agent_name = _address_agent(req, room, _room_org)
    # Org access control, enforcement seam 2: the picker is filtered, but the
    # endpoint is the boundary of record — a hand-crafted request naming an
    # agent the member cannot run is refused here, not in the UI.
    await assert_can_run_agent_in_session(user, agent_name, req.thread_id)
    # Task 6075: True says that the chat has a row, so a row that goes away was
    # deleted, and nothing of this run may make it again.
    _chat_had_row = bool(await _prepare_if_new_thread(
        room, req.thread_id, _room_org, user, agent_name))

    # ── An edited message SUPERSEDES the last one (owner, 2026-10-09) ────────
    # Step 1 of 3, and it changes no row. Refuse an edit the rules forbid,
    # then stop the member's OWN run, so the edit starts a run of its own and
    # never folds into the old one as a steer. Steps 2 and 3 are below: the
    # route refuses an edit it would steer, and the rows go only after
    # `_refuse_if_another_run_is_active`, so a refusal deletes nothing.
    # gateway/chat_supersede.py holds the rules.
    _supersede_note = ""
    _superseded_ids: list[str] = []
    _supersedes = str(req.payload.pop("supersedes", "") or "").strip()
    _new_user_id = str(req.payload.pop("user_message_id", "") or "").strip()
    # The display of a card answer that went as a new message. It is for the
    # saved turn only, and never reaches the executor.
    _card_answer = req.payload.pop("card_answer", None)
    # §18.11: the member's own version of an open new-mail card, sent with a
    # message during the run. Popped HERE, so it never reaches the executor.
    # Only a STEER keeps it (`_keep_card_draft` below), and the email module
    # checks it against the card's own record.
    _card_draft = req.payload.pop("card_draft", None)
    # WS-67 OA-7d: the app slug of the dock, a hint for the tool packs. Popped
    # so the payload never carries it on. Cleaned against the packs that name
    # an app, bound for the run below, and never read for a tenant or a member.
    _surface = req.payload.pop("surface", None)
    # H-337: the session names the member, never the body. The claim goes
    # HERE, before the saved turn and the turn route read the payload. It
    # goes always, so a room run keeps its `room:` memory id.
    _drop_identity_claims(req.payload, user)
    _edit_keep = [_new_user_id, req.assistant_message_id or ""]
    # WS-63 D-PZ-37 (the owner, 2026-11-02): the ONE positive mark of a
    # message that the member typed in the message box. Only the composer of
    # the chat sends it, and only JSON `true` counts. A tapped pill, a
    # choice, a card action, a feed starter and the Fix prompt send none.
    # Popped HERE, so it never reaches the executor. It can make words count
    # only for the member's own writes in their own session, so a client
    # that sends it gets nothing more.
    _typed_mark = req.payload.pop("typed", None) is True and _card_answer is None
    # Task 7135: a tap on an example question. It only marks the member's own
    # saved row for the Get started card. Popped HERE, and it grounds nothing.
    _example_ask = req.payload.pop("example_ask", None) is True
    _sent_words = str(req.payload.get("message") or req.payload.get("user_query") or "")
    # WS-51 S4: the member's turn, as they typed it. The server saves it
    # below, before the run starts, so a tab closed at once keeps it. The
    # words are read HERE, before a Continue note, a replayed steer or the
    # supersede note changes `message`.
    _prompt = prompt_to_save(
        thread_id=req.thread_id, message_id=_new_user_id,
        text=_sent_words,
        timestamp=req.payload.pop("user_message_ts", None),
        actor=actor_email, room=room, supersedes=_supersedes,
        card_answer=_card_answer, typed=_typed_mark,
        # A Continue asks nothing. It is popped below, after this record.
        example_ask=_example_ask and not req.payload.get("resume"),
    )
    # WS-63 PZ-6a fix round 2 (P1-a): the member's TYPED words, the only
    # words that may ground a profile write (`assistant_profile.member_typed`).
    # Read HERE, before the Continue note, a replayed steer or the supersede
    # note changes `message`. A card answer sent as a message holds the
    # card's text, which the model wrote, so it grounds nothing.
    # D-PZ-37: a turn with no mark binds "" too. Its words open only the
    # confirm card of a profile write (`_sent_text` below), never a save.
    # PZ-31: the member's own typed steers that the run reads are typed words
    # too. `count_member_steers` in `_serve` below adds them, apart from this.
    _typed = _sent_words if _typed_mark else ""
    _edit_shared = bool(room is not None and room.is_shared)
    if _supersedes and req.thread_id:
        from gateway.chat_supersede import (  # noqa: PLC0415
            SupersedeRefused as _EditRefused,
            check_supersede,
            settle_active_run,
        )
        from gateway.routes.chat import refuse_if_a_reply_is_hidden

        # Task 6875: an edit starts a run. Ask before the live run stops.
        await refuse_if_a_reply_is_hidden(req.thread_id, user)
        try:
            await asyncio.to_thread(
                check_supersede, req.thread_id, _supersedes,
                actor=actor_email, keep_ids=_edit_keep, shared=_edit_shared,
                organization_id=_room_org,
            )
            await settle_active_run(
                req.thread_id, actor_email, organization_id=_room_org,
            )
        except _EditRefused as _refused:
            raise HTTPException(
                status_code=_refused.status, detail=_refused.detail(),
            ) from None

    # The other people in the room find out what was asked, and by whom, the
    # moment it is asked — the run stream carries only the agent's side. The
    # preview is read HERE, before a Continue note changes `message`. It is
    # published after the run cap below, so a refused send shows nobody a
    # turn that never ran (review of #821).
    _room_event = (
        {
            "type": "USER_MESSAGE",
            "author": actor_email,
            "agentName": agent_name,
            "content": _room_preview(req),
        }
        # RESUME-2a: a continuation run has no member turn to show.
        if room is not None and room.is_shared and _resume_launch is None else None
    )

    # ── Steer instead of 409 (§4.6, §QM-1) ────────────────────────────────────
    # Before anything expensive — before memory assembly, before the executor —
    # decide what this message DOES. Four outcomes; only one of them starts a
    # run. See _route_incoming_turn / orchestrator.steer.route_turn.
    # ── Continue after a restart (incident 2026-10-09) ───────────────────────
    # The chat's Continue button sends ``resume: true``. The words the model
    # reads are the SERVER's, built from the saved partial reply, so a client
    # cannot write that instruction. See gateway.chat_recovery.
    _resume = bool(req.payload.pop("resume", None))
    if _resume:
        _typed = ""  # a Continue turn: the member typed nothing (PZ-6a)
        _typed_mark = False  # and its row is not typed (D-PZ-37)
        _prompt = None if _prompt is None else _prompt.model_copy(
            update={"member_typed": False})
    # HRD-14b: True while `message` is still the client's text. The raw
    # binding of the paste frame (`_raw_parts` below) reads it.
    _client_text = True
    if _resume and req.thread_id:
        _note = await _resume_note_for(req.thread_id, actor_email, _room_org)
        if _note is not None:
            req.payload["message"] = _note
            _client_text = False

    # ── The steer follow-up (owner, 2026-10-12) ──────────────────────────────
    # The chat asks for it once the run it steered has ended. It carries no
    # words: the ENGAGE seam below takes the steers that the run never read
    # from the durable store and makes them the run's message. Nothing owed
    # (or a run still going) answers 202 and starts nothing.
    from orchestrator.steer import Route as _FuRoute  # noqa: PLC0415
    from orchestrator.steer import TurnDecision as _FuDecision  # noqa: PLC0415

    _followup = bool(req.payload.pop("steer_followup", None)) and not _supersedes

    # ── One send runs once (HRD-17a, chat_failure_modes.md §6) ──────────────
    # After the room check and the edit guard, and before the route decision
    # and the run cap. So a repeat starts no run, takes no cap slot, fires no
    # room event, mints no row and saves no second user row. The org and the
    # member are the session's. `orchestrator/send_once.py` holds the rules.
    _send_claim: Any = None
    _send_id = _send_once_id(
        org=_room_org, thread_id=req.thread_id, member=actor_email, room=room,
        raw_id=_new_user_id, supersedes=_supersedes,
        continuation=_resume_launch is not None, followup=_followup,
    )
    if _send_id:
        from orchestrator import send_once

        _once = await send_once.begin(
            str(_room_org), req.thread_id or "", actor_email, _send_id, _sent_words,
        )
        if _once.kind == send_once.NEW:
            _send_claim = _once.claim
        elif _once.kind in (send_once.REPLAY, send_once.FINISHED):
            return _send_once_answer(
                req.thread_id or "", _once.run_id,
                replay=_once.kind == send_once.REPLAY, room=room,
                organization_id=_room_org,
            )
        elif _once.kind == send_once.REUSED:
            raise _send_once_refused(
                "send_id_reused",
                "This message id was sent before with other words. "
                "Send the new words as a new message.",
                req.thread_id or "",
            )
        elif _once.kind == send_once.BUSY:
            raise _send_once_refused(
                "send_in_progress",
                "This message is still starting. Wait a moment, then try again.",
                req.thread_id or "",
            )
        # OPEN: Redis did not answer, so the send takes the old path (R10).

    async def _release_send_claim() -> None:
        # The send started no run, so its claim goes (HRD-17a).
        if _send_claim is not None:
            await _send_claim.release()

    if _resume_launch is not None:
        # RESUME-2a: `_resume_from_row` found the thread at rest and claimed
        # the row, so this run ENGAGEs. Its message stays empty: the
        # executor writes the server's note after the stored call.
        _decision = _FuDecision(_FuRoute.ENGAGE, "resume_call")
    elif _followup:
        _room_event = None
        _gate = await _steer_followup_gate(req.thread_id or "", _room_org)
        if _gate is not None:
            return _gate
        req.payload["message"] = ""
        # This request carries no words. The member's own typed steers that
        # the ENGAGE seam replays count through `count_member_steers` (PZ-31).
        _typed = ""
        _decision = _FuDecision(_FuRoute.ENGAGE, "steer_followup")
    else:
        _incoming_text = str(
            req.payload.get("message") or req.payload.get("user_query") or ""
        )
        _decision = await _route_incoming_turn(
            req.thread_id or "", actor_email, _incoming_text,
            organization_id=_room_org,
        )
    # Edit, step 2: an edit is never a steer. A run that started since step 1
    # (another member's) refuses the edit, and no row has gone yet.
    if _supersedes and _decision.route.name != "ENGAGE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "run_in_progress",
                "message": "A run is in progress on this conversation. "
                           "Wait for it to end, then edit your message.",
            },
        )

    # Task 6875: only a turn that starts a run. A stop and a steer go on. The
    # label of the reply comes from the same read of the people in the chat.
    _start_label: dict[str, Any] | None = None
    if _decision.route.name == "ENGAGE":
        from gateway.routes.chat import refuse_if_a_reply_is_hidden

        try:
            _start_label = await refuse_if_a_reply_is_hidden(req.thread_id, user)
        except HTTPException:
            await _release_send_claim()
            raise

    run_id = req.run_id or str(uuid.uuid4())
    user_id: str = getattr(user, "email", "") or "anonymous"

    # ── The run cap (WS-51 D-3, owner decision 2026-10-10) ───────────────────
    # At most CHAT_MAX_RUNS_PER_MEMBER live runs per member, and no org cap.
    # Only ENGAGE starts a run, so a steer, a stop or a dropped turn never
    # counts. This runs before the room event, the memory read, the Graphiti
    # episode, the supersede and the mint, so a refused run saves no prompt,
    # files no memory, mints no row and shows the room nothing. The member
    # and the org come from the session. orchestrator/run_cap.py holds the
    # rules.
    _cap_thread = req.thread_id or f"{agent_name}:{run_id}"
    from orchestrator.run_cap import (  # noqa: PLC0415
        admit_member_run,
        release_member_slot,
    )
    # RESUME-2a: `_resume_from_row` took the slot of a continuation run
    # before its claim, under the same thread key, so it is not taken twice.
    if _decision.route.name == "ENGAGE" and _resume_launch is None:
        _admission = await admit_member_run(
            organization_id=_room_org, member=_session_member(user),
            thread_id=_cap_thread,
        )
        if not _admission.admitted:
            await _release_send_claim()
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": "too_many_runs",
                    "limit": _admission.limit,
                    "running": list(_admission.running),
                },
            )

    async def _release_cap_slot() -> None:
        await release_member_slot(
            organization_id=_room_org, thread_id=_cap_thread,
        )

    if _room_event is not None:
        await publish_room_event(
            req.thread_id or "", _room_event, organization_id=_room_org,
        )

    _taken_steers: list[dict[str, Any]] = []
    _TAKEN_STEERS.set(_taken_steers)
    # PZ-31: a steer of this request is typed only when the member typed it.
    # A card answer holds the card's text, and a Continue turn the server's.
    # D-PZ-37: the same mark as the turn. A steer with no mark is not typed,
    # so a pill tapped during a run grounds nothing.
    _STEER_TYPED.set(_typed_mark and _card_answer is None and not _resume)
    # D-PZ-37: the words that the member sent in this turn, typed or tapped.
    # A tap grounds no profile write, and it may only ask the confirm card of
    # one (`profile_tools._ground`). The tool-pack chooser reads them too
    # (`assistant_profile.sent_words`), so a tapped pill about a mail still
    # loads the email pack. A Continue, a card answer, a steer follow-up and
    # a paste send none, so they never get that card (PZ-32 repair 1).
    _sent_text = (_sent_words
                  if _card_answer is None and not _resume and not _followup else "")
    # Task 6012: no message of the member started this run. They pressed
    # Continue, or Yes or No on a card. An answer of a question is a message.
    _click = _resume or (isinstance(_card_answer, dict)
                         and _card_answer.get("kind") == "confirmation")
    # §18.11 step 2: a steer of the web chat keeps the member's version of an
    # open new-mail card BEFORE the steer goes out, so the tool that the
    # steer wakes finds it. This door is the web chat's: no WhatsApp turn
    # reaches it. Any other route drops it.
    if _card_draft is not None and _decision.route.name == "STEER":
        await _keep_card_draft(user, req.thread_id or "", _card_draft)
    try:
        _steered = await _apply_turn_decision(
            _decision, req, agent_name, actor_email, room,
            organization_id=_room_org,
        )
    except Exception:
        await _release_send_claim()
        raise

    async def _give_back_taken() -> None:
        # A refusal after ENGAGE starts no run: the steers it took go back.
        if _taken_steers and req.thread_id:
            from orchestrator.steer import give_back  # noqa: PLC0415

            await give_back(
                req.thread_id, list(_taken_steers), organization_id=_room_org,
            )
            _taken_steers.clear()
    if _steered is not None:
        # WS-51 S4: a steer is stored for the live run (#797), and the
        # member's words show on a reload too, as their own turn. The spec
        # is silent here, so the turn is saved with its actor. A stop and a
        # dropped turn save nothing.
        # It runs as a background task, after the 202 is sent, so a slow
        # database never holds the answer to a steer.
        if _decision.route.name == "STEER" and _prompt is not None:
            # The row carries the steer mark, so a reload in any browser
            # draws it as "added to the reply" (lib/chatSteer.ts STEERED).
            _prompt = _prompt.model_copy(update={
                "custom_events": [*_prompt.custom_events, {"name": "steered", "value": {}}],
            })
            background_tasks.add_task(
                _save_steered_prompt, req.thread_id or "", _prompt,
                member=actor_email, agent_name=agent_name,
                organization_id=_room_org, make_chat=not _chat_had_row,
            )
        # An ENGAGE that the decision still turned into an answer (a
        # recovery that steered) starts no run, so its reservation goes.
        if _decision.route.name == "ENGAGE":
            await _release_cap_slot()
        # HRD-17a: a steer, a stop and a dropped turn start no run, so the
        # claim goes. A repeat of a steer then steers again (PROPOSED).
        await _release_send_claim()
        return _steered

    # Task 6875: a steer that no live run heard starts a run after all.
    if _decision.route.name != "ENGAGE":
        from gateway.routes.chat import refuse_if_a_reply_is_hidden

        try:
            _start_label = await refuse_if_a_reply_is_hidden(req.thread_id, user)
        except HTTPException:
            await _give_back_taken()
            await _release_send_claim()
            raise

    # A second follow-up, or a new run, took the steers between the gate and
    # here. With no words there is nothing to answer, so no run starts.
    if _followup and not str(req.payload.get("message") or "").strip():
        await _release_cap_slot()
        return _followup_refused(req.thread_id or "", "nothing_pending")

    # ── Set user + agent context for memory tools ─────────────────────────
    # user_id scopes THIS user's private memory (remember/save_memory); the
    # agent name scopes the agent's cross-user memory (recall_agent/…). Org
    # memory is a fixed global scope, so it needs no per-run context.
    #
    # In a SHARED room this is switched off entirely. One person's private
    # facts must not be stitched into a context whose output the whole room
    # reads, and the room's turns must not be extracted into the typer's
    # personal store — both directions are wrong, and the second is worse
    # because it is silent (groups_sessions_authority.md §3, "personal memory
    # in shared rooms"). Agent and org memory are unaffected: they were never
    # one person's. Task 6098: a room of one that other members can read
    # (visibility org or people) counts as shared too (`room_reads_as_shared`).
    from gateway.rooms import room_reads_as_shared
    _room_is_shared = room_reads_as_shared(room)

    # Which compartments this run may read, and the one it may write. Solo
    # resolves to exactly the three scopes and the write target it always had.
    # `room_is_solo` is the profile block's bit (personalization.md §5.1).
    from acb_memory import resolve_clearance
    from gateway.rooms import room_is_org_readable, room_is_solo
    _clearance = resolve_clearance(
        actor=user_id if user_id != "anonymous" else "",
        agent_name=agent_name,
        thread_id=req.thread_id,
        shared=_room_is_shared,
        # KG-9: the org compartment is this member's org, from the session.
        organization_id=_room_org,
    )

    try:
        from acb_skills.memory_tools import (  # noqa: PLC0415
            _set_memory_user_id,
            _set_memory_agent_name,
        )
        # remember/save_memory read and write THIS compartment. In a room that
        # is the room's own, so the tools keep working and file what they learn
        # where the room can see it — rather than into whoever happened to type,
        # which is the write rule's whole point.
        _set_memory_user_id(_clearance.write)
        _set_memory_agent_name(agent_name)
    except ImportError:
        pass

    # ── Memory enrichment: inject relevant past facts into the agent's context ──
    # Phase 4 (specs/llm_caching_memory.md): the assembled memory block is
    # cached per session (thread) in Redis so it stays byte-stable across turns
    # — otherwise Mem0's per-query semantic search returns a different block
    # every turn and defeats cross-turn prompt caching on the memory portion.
    _mem_thread_id = req.thread_id or f"{agent_name}:{run_id}"
    # WS-47 WAC-P2: ONE builder of the block, which the WhatsApp run calls too.
    from gateway.memory_preread import memory_preread  # noqa: PLC0415

    user_msg = (
        req.payload.get("message")
        or req.payload.get("user_query")
        or ""
    )
    memory_context = await memory_preread(
        user_id=user_id,
        agent_name=agent_name,
        thread_id=_mem_thread_id,
        message=str(user_msg),
        shared=_room_is_shared,
        clearance=_clearance,
    )
    if memory_context:
        req.payload["memory_context"] = memory_context
        _log.debug(
            "agent.memory_enriched",
            agent=agent_name,
            user=user_id[:20],
        )

    # ── Memory extraction: save conversation facts after the run completes ──
    # NOTE: Mem0 episodic extraction is handled by the Next.js route
    # (/api/agent/chat) which captures the FULL conversation INCLUDING the
    # assistant's response streamed back.  The gateway only has access to
    # the request payload (user messages + history) BEFORE the agent runs,
    # so a background task here would save an incomplete conversation and
    # produce poor-quality memory facts.
    #
    # The Graphiti episode of the member's message is written at the run END
    # (``_extract_run_memory``), never here. At the start the session's mail
    # mark is not known yet (WS-17 EM-G11f3, section 12.3.13.9.1 item 2).

    _log.info("agent.stream_run_start", agent=agent_name, run_id=run_id, actor=user.email)

    # ── Detached execution (spec_stream_reconnection) ──────────────────────
    # The agent generator runs in a background task that pushes ALL events to
    # the per-thread Redis stream (executor self-tees via _sse).  This HTTP
    # response is merely a Redis subscriber: if the client disconnects,
    # uvicorn cancels the subscriber but the agent keeps running.  A
    # reconnecting client replays from its cursor via GET .../reconnect.
    from orchestrator.stream_relay import (  # noqa: PLC0415
        RunHolderFault, RunOrgMissing, SupersedeRefused, run_detached,
    )

    from gateway.chat_fold import \
        persist_final_assistant_message  # noqa: PLC0415

    thread_id = req.thread_id or f"{agent_name}:{run_id}"

    # C2 — server-side history rebuild for non-chat callers. When the caller
    # sent no `messages` (an API/webhook client that doesn't keep a browser
    # store) but we have a thread_id, hand the executor's assembler a loader
    # that rebuilds history from the authoritative chat_message store — so
    # every caller gets the SAME context the browser client would. The browser
    # chat path keeps sending `messages`, so the loader is only consulted on the
    # empty-history case (see acb_llm.assemble_run_context).
    if req.thread_id and not (req.payload.get("messages") or []):
        _hist_uid = (user.email or "").strip() or "anonymous"
        from gateway.routes.chat import reader_access

        # `room` is the room check of this route, so a late joiner of a
        # `since_join` room loads only the turns that they may read.
        _load_history_from_store = functools.partial(
            _stored_history, thread_id, _hist_uid, room=room,
            organization_id=_room_org, current_id=_new_user_id,
            reader=await reader_access(_hist_uid, _room_org),
        )

        req.payload["_history_loader"] = _load_history_from_store

    # Authoritative persistence at run end (core_loop_unification Phase 1):
    # the detached task folds the run's Redis event log into the chat_message
    # row this turn renders as — the tail survives even when the browser and
    # the Next translator are long gone (P0-3). Minted ONCE here: the
    # closure below holds it, so the fold always writes this one id.
    _persist_message_id = fold_message_id(req.assistant_message_id, thread_id)
    _mem_user = (user.email or "").strip()
    # Which compartment the run's turns are extracted into. What several people
    # said in a room is the room's, so it files under `room:<thread_id>` and
    # never into one participant's private store — a disclosure nobody
    # consented to, and a silent one. Deliberately NOT `_mem_user`, which also
    # names the session's owner and the acting member for authorship and must
    # stay a real email.
    _extract_user = _clearance.write if _room_is_shared else _mem_user
    _mem_message = str(req.payload.get("message") or "")
    _mem_history = [
        {"role": str(m.get("role") or "user"), "content": str(m.get("content") or "")}
        for m in (req.payload.get("messages") or [])
        if isinstance(m, dict) and m.get("role") in ("user", "assistant")
        and m.get("content")
    ]

    # RESUME-2b, case A (review of 2026-11-17, P2-1): the row that the fold
    # of a same-reply run writes when its replay no longer holds part one. A
    # fresh server id, so part one is never written over. None for each other run.
    _same_reply_fallback = (
        fold_message_id(None, thread_id)
        if _resume_launch is not None and _resume_launch.same_reply else None
    )
    # What the restart sweep needs to save this run's partial reply if this
    # process dies (orchestrator.run_liveness). Server-side facts only.
    # RESUME-2b, round 3, P2-1: with `keep_stream`, `start_detached` adds the
    # id of the parked end that it deleted (`parkedEndId`). The fold below
    # reads it from this same dict at the end of the run.
    _run_record: dict[str, Any] = {
        "messageId": _persist_message_id,
        "agent": agent_name,
        "runId": run_id,
        "model": req.model,
        # Task 6075: the sweep never makes a deleted chat again.
        "chatHadRow": _chat_had_row,
        # Task 6875: the caps and the denials, and no names, because the hash of
        # these records is not one tenant's. The sweep then hides the reply from
        # each reader without that access. The row of the mint keeps the names.
        **({"startLabel": {**_start_label, "members": []}} if _start_label else {}),
        # RESUME-2b, P2-1: the sweep of a same-reply run that died never
        # writes part one over either (chat_recovery).
        **({"sameReplyFallbackId": _same_reply_fallback}
           if _same_reply_fallback else {}),
    }

    async def _persist_on_complete() -> None:
        # WS-17 EM-G11f3: ONE answer of the mail predicate for the run end,
        # asked before the fold. The trace and both memory writes read it.
        # The member is in the context, so a Redis fault reads as mail.
        try:
            from acb_skills.egress import run_holds_mail  # noqa: PLC0415
            _holds_mail = await run_holds_mail(
                agent_name, {"session_id": thread_id, "member": _mem_user,
                             "run_id": run_id})
        except Exception:  # noqa: BLE001 — fail closed: the run holds mail
            _holds_mail = True
        folded = await persist_final_assistant_message(
            thread_id, _persist_message_id,
            user_id=_mem_user, agent_name=agent_name,
            run_id=run_id, model=req.model,
            # S15 (§21): the fold binds the run's tenant.
            organization_id=_room_org,
            holds_mail=_holds_mail,
            # A run that a new run cancelled folds late. By then the new run
            # has reset the thread's stream, so the replay holds the NEW run's
            # events. Without this guard the old run wrote them again under
            # its own message id: one reply, two rows (task 1533, bug B3).
            # Fence: tests/unit/test_chat_fold_other_run.py.
            expect_run_id=run_id,
            same_reply_fallback_id=_same_reply_fallback,
            same_reply_parked_end=(str(_run_record.get("parkedEndId") or "") or None
                                   if _same_reply_fallback else None),
            chat_had_row=_chat_had_row,
            start_label=_start_label,
        )
        if folded is None and await chat_deleted.run_chat_is_gone(
                thread_id, _room_org, had_row=_chat_had_row):
            # Task 6075: the member deleted the chat during the run, so
            # nothing of it goes into memory either.
            return
        if _superseded_ids:
            # A cancelled run on another worker can fold its row after the
            # edit deleted it. Delete the superseded rows again, by id.
            from gateway.chat_supersede import delete_rows  # noqa: PLC0415
            try:
                await asyncio.to_thread(
                    delete_rows, thread_id, _superseded_ids,
                    organization_id=_room_org,
                )
            except Exception:  # noqa: BLE001 — best effort, never fail the fold
                _log.warning(
                    "agent.supersede_redelete_failed", thread_id=thread_id[:12],
                )
        # Memory extraction at the SAME run boundary (review P1-9): the Next
        # translator only extracted while its reader was alive, so turns
        # completed after a browser-gone/reconnect contributed nothing to
        # Mem0. The gateway is now the single extraction owner for this path
        # (route.ts no longer extracts for named agents). Best-effort.
        await _extract_run_memory(
            run_id, _extract_user, _mem_history, _mem_message, folded,
            agent_name=agent_name, thread_id=thread_id,
            member=_mem_user, holds_mail=_holds_mail,
            organization_id=_room_org,
            org_readable=room_is_org_readable(room),
        )

    _actor = (getattr(user, "email", "") or "").strip()
    try:
        await _refuse_if_another_run_is_active(
            thread_id, _actor, organization_id=_room_org,
        )
        if _resume_launch is not None:
            # RESUME-2a review, P2: `_resume_from_row` found the thread at
            # rest, then claimed the row. A run that any party started since
            # then keeps the thread, and the claim goes back. This check
            # comes before the mint, so ITS refusal writes no reply row. The
            # exclusive refusal of `start_detached` below comes AFTER the
            # mint, so it leaves one empty reply row. The mint stays before
            # the start: the run, its checkpoints and the restart sweep
            # (`record.messageId`) write into that row.
            await _refuse_if_any_run_is_active(thread_id, organization_id=_room_org)
    except HTTPException:
        # The run will not start, so its cap reservation goes too.
        await _release_cap_slot()
        await _give_back_taken()
        await _release_send_claim()
        raise

    # Edit, step 3: every refusal is behind us, so the old turn and its
    # replies go now, in one locked transaction that decides again. The note
    # is composed from their stored tool events.
    if _supersedes and req.thread_id:
        from gateway.chat_supersede import (  # noqa: PLC0415
            SupersedeRefused as _EditRefused,
            compose_supersede_note,
            supersede_rows,
        )
        try:
            _plan = await asyncio.to_thread(
                supersede_rows, req.thread_id, _supersedes,
                actor=actor_email, keep_ids=_edit_keep, shared=_edit_shared,
                organization_id=_room_org,
            )
        except _EditRefused as _refused:
            await _release_cap_slot()
            await _give_back_taken()
            raise HTTPException(
                status_code=_refused.status, detail=_refused.detail(),
            ) from None
        _supersede_note = compose_supersede_note(_plan)
        _superseded_ids = _plan.removed_ids

    # WS-27bm S14 (§20): the server creates the agent row of this run, here
    # and once. It runs after the steer decision and the refusal above, so a
    # steered or refused turn mints nothing.
    # WS-51 S4: the same worker call first saves the member's turn, under the
    # browser's own id. It comes after the supersede above, so an edit's old
    # turn is gone first. One call and one time budget, so a stalled database
    # holds the first byte for one budget, not two.
    await _mint_run_row_bounded(
        thread_id, _persist_message_id,
        member=_mem_user, agent_name=agent_name,
        organization_id=_room_org, prompt=_prompt, make_chat=not _chat_had_row,
        authority=_start_label,
    )
    _shadow_join_first_message(
        room, req.thread_id, agent_name, user, _room_org, _new_user_id,
        _sent_text,
        member_turn=(_resume_launch is None and not _resume and not _followup),
    )

    _think_mode = _resolve_think_mode(req)

    # ── Tenant for this run's writes (WS-29 MT-1d / H4, slice 2 — DARK) ────────
    # The organization_id is taken from the SERVER-SIDE resolved identity
    # (``user.organization_id``, filled by ``_with_resolved_access`` from the
    # authenticated session) and passed explicitly into the executor, because the
    # detached run outlives this request scope and worker-thread writes cannot
    # read the request's ambient tenant binding. It MUST NEVER come from
    # ``req.payload`` / the event payload — that is agent/client-visible, so
    # sourcing the tenant from it is a tenant-spoofing hole (R11,
    # user_management_contract.md; §0.9.3). No DB write is converted this slice.
    _organization_id = getattr(user, "organization_id", None)

    # The supersede note goes in LAST, after memory search, the Graphiti
    # episode and the extraction input read the message: memory files the
    # member's words, never the platform's note. `message` is what every
    # runtime reads as the current turn (the Copilot SDK path, the MAF string
    # path and a MAF native session alike), so the note reaches the model on
    # each of them.
    if _supersede_note:
        _edited = str(req.payload.get("message") or "")
        req.payload["message"] = (
            f"{_supersede_note}\n\n{_edited}" if _edited else _supersede_note
        )

    agent_gen = run_agent_stream(
        agent_name,
        req.payload,
        run_id=run_id,
        thread_id=thread_id,
        model=req.model,
        think_mode=_think_mode,
        organization_id=_organization_id,
        # H-73: WHO pays is the session's answer, never the body's.
        session_user=_session_member(user),
        # The web chat draws each card (`AgentChat`, `useAgentChat` and
        # `confirmationQueue.ts` read the CUSTOM card events of this stream).
        shows_cards=True,
        # WS-63 PZ-2 (personalization.md §5.1): the member's own profile
        # block goes only into a solo run. Solo is a private room of one,
        # from the server's room and never the body. A room of one that
        # other members can read (visibility org or people) is not solo.
        solo_room=room_is_solo(room),
        org_room=room_is_org_readable(room),
        # PZ-39: the ids of this turn's own rows, so the greeting gap leaves
        # them out. The request supplies both ids (`user_message_id` and
        # `assistant_message_id`). A client can only skip rows of its own
        # chat, so the worst case is one extra greeting for this member. The
        # read stays bound to the run's org, member and session.
        turn_row_ids=(_persist_message_id, _new_user_id),
        # RESUME-2a: the claimed stored call, from the server only (R11).
        resume_call=_resume_launch.as_kwarg() if _resume_launch is not None else None,
    )

    # ASK-1 (task 5887): the member's own message starts this run while a
    # question card of theirs is parked. This run reads the words, so each such
    # card closes, in each tab, and a late answer finds no waiting row. A card
    # answer, a Continue, a steer follow-up and a stored call close nothing.
    if (_decision.route.name == "ENGAGE" and thread_id and _card_answer is None
            and not _resume and not _followup and _resume_launch is None
            and _sent_words.strip()):
        agent_gen = _after_first_event(
            agent_gen, _actor, thread_id,
            str(_organization_id) if _organization_id else None)

    # The roster this run's authority intersection is folded over, recorded so a
    # mid-run steer can be checked against the floor the turn is actually
    # executing under (groups_sessions_authority.md §3). A solo thread records
    # nothing, so nothing about single-player behaviour changes.
    _floor = list(room.members) if (room is not None and room.is_shared) else None

    from acb_common.assistant_profile import (  # noqa: PLC0415
        count_member_steers,
        member_typed,
    )
    from acb_skills.paste_frame import bind_raw_parts  # noqa: PLC0415
    from acb_skills.tool_packs import surface_scope  # noqa: PLC0415

    # HRD-14b: the raw member parts of this turn, for the paste frame. Read
    # after the ENGAGE seam took the steers it replays. Never the member-sent variable of the profile.
    _raw_parts = _paste_raw_parts(
        _sent_words, _taken_steers, client_text=_client_text,
        followup=_followup, resume_launch=_resume_launch is not None,
    )

    # The detached run of this turn: the same arguments for a run that this
    # request reads (`run_detached` below) and for a continuation run that no
    # request reads (`start_detached`, RESUME-2a).
    # `organization_id` stays an explicit keyword at each call below, so the
    # fence of test_executor_org_threading reads it. It is the server-side
    # tenant only, never req.payload (R11).
    _detached: dict[str, Any] = {
        "tee": False,
        "on_complete": _persist_on_complete,
        "actor": _actor or None,
        "source": str(req.payload.get("source") or "chat"),
        "floor": _floor,
        # What the restart sweep needs to save this run's partial
        # reply if this process dies (orchestrator.run_liveness). ONE dict,
        # which the fold reads too (`_run_record` above).
        "record": _run_record,
    }
    if _send_claim is not None:
        # HRD-17a (R4): the run notes its RUN_ERROR, and its end deletes the
        # key after an error, a Stop or no start. The lines pass unchanged.
        agent_gen = _send_claim.watch(agent_gen)

        async def _persist_then_settle() -> None:
            # The Stop mark is read FIRST: a new send of the thread clears it
            # while the fold below runs.
            _stopped = await _send_claim.was_stopped()
            try:
                await _persist_on_complete()
            finally:
                await _send_claim.settle_end(stopped=_stopped)

        _detached["on_complete"] = _persist_then_settle

    if _resume_launch is not None:
        # RESUME-2a: no request reads a continuation run, so it starts with
        # no subscriber. The drain task copies the scope that `_serve` opens
        # for a turn, so the run reads no typed or sent words.
        from orchestrator.stream_relay import ParkedStreamGone, start_detached

        # A continuation has no app of the dock, so it binds no surface. Its
        # raw parts hold only the steers that ENGAGE replayed, which follow
        # the server's note: a bound run with no member words.
        with member_typed(_typed, sent=_sent_text, click=True), surface_scope(None), \
                bind_raw_parts(_raw_parts):
            count_member_steers(_actor, _taken_steers)
            # Review, P2: `exclusive` refuses while ANY run is live on the
            # thread, so a continuation never cancels a run of this member
            # in another tab. A refusal raises before the run began. The
            # reply row minted above stays, empty (the note at
            # `_refuse_if_any_run_is_active` says why).
            # RESUME-2b, case A: `keep_stream` goes on in the parked run's
            # stream, with no reset. The request names that run's id and its
            # reply row, so the mint above changed nothing, and the fold
            # writes the whole run into the same row.
            _resume_launch.phase = "starting"
            try:
                await start_detached(
                    thread_id, agent_gen, exclusive=True,
                    keep_stream=_resume_launch.same_reply,
                    # RESUME-3d: the live entry names the reply row, so a
                    # tab that did not get the 200 replays into it.
                    continuation=True,
                    organization_id=_organization_id, **_detached,
                )
            except ParkedStreamGone:
                # RESUME-2b: the parked end went after `_same_reply_of` saw
                # it. Nothing began, and the cap slot stays for the new
                # reply that `_resume_from_row` starts in its place.
                _resume_launch.phase = "refused"
                await _give_back_taken()
                raise _SameReplyGone() from None
            except RunOrgMissing:
                # Task 4348 slice 2b-1: the session has no org, so no run
                # starts. Before the SupersedeRefused branch, because it is
                # a subclass. Nothing began.
                _resume_launch.phase = "refused"
                await _release_cap_slot()
                await _give_back_taken()
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=_NO_ORG_RUN_DETAIL,
                ) from None
            except RunHolderFault:
                # Slice 2b-2a (review F3): the run holder could not be read
                # or written. Before the SupersedeRefused branch, because it
                # is a subclass. Nothing began, and nobody is to blame.
                _resume_launch.phase = "refused"
                await _release_cap_slot()
                await _give_back_taken()
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=_HOLDER_FAULT_DETAIL,
                ) from None
            except SupersedeRefused:
                _resume_launch.phase = "refused"
                await _release_cap_slot()
                await _give_back_taken()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "error": "run_in_progress",
                        "message": "A run is in progress on this conversation.",
                        "threadId": thread_id,
                    },
                ) from None
            _resume_launch.phase = "started"
        _log.info("agent.continuation_started", agent=agent_name, run_id=run_id,
                  thread_id=thread_id[:12], same_reply=_resume_launch.same_reply)
        return _ContinuationStarted(  # type: ignore[return-value]
            run_id=run_id, thread_id=thread_id, message_id=_persist_message_id,
            same_reply=_resume_launch.same_reply,
        )

    async def _serve():
        timing = _RunTiming(_route_started)
        try:
            # WS-63 PZ-6a fix round 2: the typed words reach the run through
            # this ONE binding. The drain task that `run_detached` starts
            # copies the context here, so the run reads them, and nothing
            # else does. D-PZ-37: `sent` is the sent words. They open only
            # the confirm card, and they feed the tool-pack chooser.
            with member_typed(_typed, sent=_sent_text, click=_click), surface_scope(_surface):
                # PZ-31: the session's member is the run member. Their own
                # typed steers that ENGAGE took count now, and a tool result
                # that reads one later adds it (`steer.take_steer_turns`).
                count_member_steers(_actor, _taken_steers)
                # HRD-14b: the raw parts of the turn ride the same scope.
                with bind_raw_parts(_raw_parts):
                    async for chunk in _serve_run(timing):
                        yield chunk
        finally:
            _log.info("agent.run_timing", agent=agent_name, run_id=run_id,
                      **timing.fields())

    async def _serve_run(timing: _RunTiming):
        try:
            # HRD-17a: the claim of this send moves to its run BEFORE the run
            # starts, in ONE compare and set, inside this `try`, so the
            # `finally` below covers a cancel during the move. When another
            # request took the key (it read this claim as stale), this one
            # starts nothing. The cap reservation stays: it is keyed by the
            # thread, so it is the other request's too, and it lapses.
            if _send_claim is not None and not await _send_claim.start(run_id):
                await _give_back_taken()
                timing.outcome = "send_taken"
                yield "data: " + json.dumps({
                    "type": "RUN_ERROR",
                    "message": "This message is running in another request.",
                    "code": "send_in_progress",
                }) + "\n\n"
                return
            async for evt in run_detached(
                thread_id, agent_gen,
                organization_id=_organization_id, **_detached,
            ):
                timing.see(evt)
                yield f"data: {json.dumps(evt)}\n\n"
        except RunOrgMissing:
            # Task 4348 slice 2b-1: the session has no org. `start_detached`
            # refused before any state changed, and the generator never ran.
            # A refusal, never the direct stream below: that would run the
            # agent with no tenant.
            _log.warning(
                "agent.stream_run_org_missing",
                agent=agent_name, thread_id=thread_id[:12],
            )
            await _release_cap_slot()
            await _give_back_taken()
            await _release_send_claim()  # HRD-17a: no run started
            timing.outcome = "refused"
            yield "data: " + json.dumps(_NO_ORG_RUN_EVENT) + "\n\n"
            return
        except RunHolderFault:
            # Slice 2b-2a (review F3): the run holder could not be read or
            # written, as in a Redis outage. A refusal that blames nobody,
            # never the direct stream below. Before SupersedeRefused, its
            # parent class.
            _log.warning(
                "agent.stream_run_state_unavailable",
                agent=agent_name, thread_id=thread_id[:12],
            )
            await _release_cap_slot()
            await _give_back_taken()
            await _release_send_claim()  # HRD-17a: no run started
            timing.outcome = "refused"
            yield "data: " + json.dumps(_HOLDER_FAULT_EVENT) + "\n\n"
            return
        except SupersedeRefused:
            # The inner §5.2 invariant fired: between routing this turn and
            # starting it, somebody else's run took the thread. Do NOT fall
            # through to the degraded direct-stream path below — that would run
            # the agent anyway, which is the destruction this guard exists to
            # prevent. Report it in-band; the client re-sends and routes to
            # steer on the second attempt.
            _log.warning(
                "agent.stream_supersede_refused",
                agent=agent_name, thread_id=thread_id[:12],
            )
            await _release_cap_slot()
            await _give_back_taken()
            await _release_send_claim()  # HRD-17a: no run started
            timing.outcome = "superseded"
            yield "data: " + json.dumps({
                "type": "RUN_ERROR",
                "message": (
                    "Another participant's run started on this conversation "
                    "while yours was starting. Nothing was discarded — send "
                    "again to add to it."
                ),
                "code": "run_in_progress",
            }) + "\n\n"
            return
        except Exception:  # noqa: BLE001
            from orchestrator.stream_relay import \
                get_detached_task  # noqa: PLC0415
            if get_detached_task(thread_id) is not None:
                # Drain task already owns the generator — losing the Redis
                # subscription mid-run must not double-consume it.  The run
                # continues in the background; the client can reconnect.
                _log.warning("agent.stream_subscribe_lost", agent=agent_name)
                return
            # Redis was unavailable from the start — degrade to direct
            # streaming with no relay (old behaviour).
            _log.warning("agent.stream_relay_unavailable", agent=agent_name)
            # These lines are SSE text, so the marks stay empty. The outcome
            # says why, not "disconnected".
            timing.outcome = "direct"
            # HRD-17a (R11): no relay holds this run, so no repeat can replay
            # it. The key goes.
            await _release_send_claim()
            async for line in agent_gen:
                yield line
        finally:
            # HRD-17a: a cancel while `start_detached` ran (the client left)
            # starts no drain, so no run end settles the key. With no drain
            # and no pulled line, the run never began, and the key goes.
            if _send_claim is not None and not _send_claim.pulled:
                from orchestrator.stream_relay import get_detached_task as _task_of

                if _task_of(thread_id) is None:
                    _send_claim.release_soon()

    return StreamingResponse(
        _serve(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
            # The run this response follows. The Next translator binds its
            # reader to it, so a cancelled send never adopts the newer run's
            # RUN_STARTED (task 1533, B3). Fence: test_run_started_producers.py.
            "X-Run-Id": run_id,
        },
    )


async def _late_answer_from_row(
    req: UserInputResponseRequest, user: UserContext,
) -> tuple[Any, bool]:
    """``(CardResend, the card has a row)`` for an answer no run took.

    WS-51 S2 (``CHAT_DURABLE_ASKS``, default OFF; OFF returns
    ``(None, False)`` and the route keeps its old path). The row is read under
    the CALLER's tenant, which ``get_current_user`` bound from the session,
    never from the request (R5e). A row of another org is invisible under
    FORCE row level security, so a member of a second org finds no row and
    answers nothing.

    The row moves to ``answered`` in one statement, so two late answers to
    one card resend once. The loser gets ``(None, True)``, the old 409.
    Fence: ``tests/unit/test_pending_ask_flow.py``.

    HRD-22: only after the move, a late APPROVE of a parked plain card writes
    a grant of one use (``acb_skills.late_approve.grant_from_offer``), and the
    resend says so. Fence: ``tests/unit/test_late_approve_grant.py``.
    """
    import asyncio  # noqa: PLC0415

    from orchestrator import pending_ask  # noqa: PLC0415

    if not pending_ask.durable_asks_enabled():
        return None, False
    org = (getattr(user, "organization_id", None) or "").strip()
    if not org or not req.thread_id:
        return None, False
    try:
        row = await asyncio.to_thread(pending_ask.read_ask, org, req.request_id)
    except Exception:  # noqa: BLE001 — the old path still answers
        _log.warning("agent.pending_ask_read_failed", exc_info=True)
        return None, False
    if row is None:
        return None, False
    # Only the member who was asked answers a card whose run has ended
    # (review of #813). A thread with no chat row passes the room gate for
    # any member of the org, so the room alone is not enough.
    me = (getattr(user, "email", "") or "").strip().lower()
    if not me or str(row.get("actor_email") or "") != me:
        return None, True

    from gateway.chat_recovery import card_answer_from_ask  # noqa: PLC0415

    resend = await card_answer_from_ask(req.thread_id, row, req.answer, organization_id=org)
    if resend is None:
        return None, True
    # Task 6012: the web card sends "Not now" as the answer REJECT.
    _turned_down = (await _call_of_late_no(org, req.request_id)
                    if str(req.answer or "").strip().upper().startswith("REJECT") else None)
    try:
        moved = await asyncio.to_thread(
            pending_ask.move_ask, org, req.request_id,
            to="answered", from_states=pending_ask.WAITING, answer=req.answer,
        )
    except Exception as exc:  # noqa: BLE001
        # Never ``exc_info``: a database fault can echo the statement parameters, and
        # one of them is the member's answer (a card edit or typed text). Class and id only.
        _log.warning("agent.pending_ask_answer_failed", error=type(exc).__name__,
                     request_id=req.request_id[:12])
        return None, True
    if moved is None:
        return None, True
    # WS-53 CRM-Q32-8: a late answer of a CRM question card is the member's
    # own act, so it opens the gate of `crm_answer_question` once, for the
    # option picked. The org and the member are the session's (R5, R11).
    from gateway.routes.crm.questions import record_late_answer

    await record_late_answer(org, me, str(row.get("kind") or ""), row.get("payload"), req.answer)
    # HRD-22 (chat_run_continuity.md S2 item 8): a late APPROVE of a parked
    # plain card is the member's own consent. It opens the gate of the SAME
    # card once, in this thread, for this member. The org and the member are
    # the session's, and the thread and the request id are the row's (R5,
    # R11). With CHAT_LATE_APPROVE_ORGS off it writes nothing, and the
    # message is as before. It never raises.
    from acb_skills.late_approve import grant_from_offer

    if await grant_from_offer(org, me, row, req.answer):
        from gateway.chat_recovery import with_late_approve_note

        resend = with_late_approve_note(resend)
    await _close_late_plan(org, me, _turned_down)
    # The question no longer waits, so its My Day card leaves at once (WS-58
    # MD-3f fix round 1, §5.9 item 14). `bump_member_safe` waits 0.5 seconds
    # at most and never raises, so the answer stands.
    from gateway.routes.shell import cache as feed_cache

    await feed_cache.bump_member_safe(org, str(moved.get("actor_email") or me))
    _log.info(
        "agent.pending_ask_answered_late",
        request_id=req.request_id[:12], thread_id=req.thread_id[:12],
        state=str(row.get("state") or ""),
    )
    return resend, True


def _plain_409() -> HTTPException:
    """The plain 409 of an answer that no run takes."""
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="No pending question matches that request_id "
        "(the run may have already finished).",
    )


#: HRD-16: the 409 detail of an answer that a run already took. The browser
#: reads it (``respondInput.ts`` ``answeredOnceOf``), says that someone
#: answered the card, and sends nothing again. Owner decision 2026-11-23.
ANSWERED_ONCE = "answered_once"


def _answered_once_409(by_you: bool | None = None) -> HTTPException:
    """The 409 of a repeat answer or decline that a run already took.

    Task 4036: ``by_you`` is True when the session's member gave the answer
    that the run took, and False when another member did. The browser keeps
    the words out of the composer unless it reads False, so a member whose
    phone lost the first response never sends the same answer twice. With
    no responder in the mark or the session, the detail has no ``by_you``.
    """
    detail: dict[str, Any] = {
        "error": ANSWERED_ONCE,
        "message": (
            "You already answered this card." if by_you
            else "Someone already answered this card."
        ),
    }
    if by_you is not None:
        detail["by_you"] = by_you
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


#: Task 4036: how long the route waits for a run on another event loop to say
#: whether it took the answer. That callback runs in a few milliseconds. On a
#: timeout the route counts the answer as taken, as it did before.
_TAKE_WAIT_SECONDS = 2.0


async def _cross_loop_take(delivered: bool, taken: Any) -> bool:
    """*delivered*, read again for a run on another event loop.

    ``executor.resolve_user_input`` sets *taken* running only for such a run.
    A pending *taken* means the run is on this loop, so *delivered* is final.
    A Future that ``pending_ask.park`` popped first takes nothing (False).
    Then the route sets no mark, and the answer goes on to the late path.
    """
    import asyncio  # noqa: PLC0415

    if not delivered or not (taken.running() or taken.done()):
        return delivered
    try:
        return bool(await asyncio.wait_for(asyncio.wrap_future(taken), _TAKE_WAIT_SECONDS))
    except Exception:  # noqa: BLE001 — a slow loop keeps the old answer
        _log.warning("agent.user_input_take_unknown")
        return True


async def _resumable_row(
    req: UserInputResponseRequest, user: UserContext,
) -> tuple[str, str, dict[str, Any], dict[str, Any]] | None:
    """``(org, member, row, stored call)`` of a late Approve that may resume
    (RESUME-2a), or of a late decline (RESUME-4a-2), or None. With
    ``CHAT_DURABLE_ASKS`` off, or ``CHAT_RESUME_ORGS`` or
    ``CHAT_LATE_APPROVE_ORGS`` off for the session's org, it reads nothing.
    RESUME needs both flags: only the late-approve scope writes and reads
    the SPENT mark that keeps the stored call of a twin row from writing
    twice (review, P1-A). A decline keeps the same two flags. The org and
    the member are the session's (R5, R11). A ``REJECT`` answer is no
    decline here: it keeps today's path."""
    import asyncio

    from orchestrator import pending_ask

    if not pending_ask.durable_asks_enabled():
        return None
    org = (getattr(user, "organization_id", None) or "").strip()
    if not org or not req.thread_id:
        return None
    from acb_skills.late_approve import APPROVE, late_approve_on
    from acb_skills.stored_call import chat_resume_on

    if not chat_resume_on(org) or not late_approve_on(org):
        return None

    me = (getattr(user, "email", "") or "").strip().lower()
    # RESUME-4a-2: a decline (`declined` true, no answer) or an APPROVE.
    if not me or (req.declined is not True
                  and str(req.answer or "").strip().upper() != APPROVE):
        return None
    try:
        row = await asyncio.to_thread(pending_ask.read_ask, org, req.request_id)
        if row is None or (
                str(row.get("actor_email") or "") != me
                or str(row.get("thread_id") or "") != req.thread_id
                or str(row.get("kind") or "") != "confirmation"):
            return None
        stored = await asyncio.to_thread(pending_ask.read_stored_call, org, req.request_id)
    except Exception:  # today's path still answers
        _log.warning("agent.resume_read_failed", exc_info=True)
        return None
    if not _stored_call_resumes(stored, row):
        return None
    return org, me, row, stored


async def _thread_at_rest(thread_id: str, *, organization_id: str | None) -> bool:
    """True when no run is live on *thread_id* (RESUME-2a). A dead run is
    closed and saved first (``chat_recovery.recover_dead_run``). A live run,
    and a recovery that another party holds, read False: case C keeps
    today's path. *organization_id* is the session's org (task 4348 slice
    2b-2a)."""
    from orchestrator.run_liveness import run_liveness

    org = organization_id
    liveness = await run_liveness(thread_id, organization_id=org)
    if liveness == "dead":
        from gateway.chat_recovery import recover_dead_run

        if await recover_dead_run(thread_id, why="card_resume", organization_id=org) is None:
            return False
        liveness = await run_liveness(thread_id, organization_id=org)
    return liveness == "idle"


async def _resume_from_row(
    req: UserInputResponseRequest, user: UserContext,
) -> dict[str, Any] | Response | None:
    """A late Approve of a parked plain card runs its stored call ONCE.

    RESUME-2a, ``chat_run_continuity.md`` §4.12.4 item 2, case B: a NEW run,
    with a new reply row, and no member turn. ``None`` means "take today's
    path", byte for byte (the 409 ``run_restarted`` and the rest). It runs
    only with ``CHAT_DURABLE_ASKS`` on and ``CHAT_RESUME_ORGS`` naming the
    session's org. With the flag off it reads nothing, so
    ``read_stored_call`` is never called.

    Each of these must hold, or it answers None and changes nothing:

    * The answer is ``APPROVE``, or a decline (``declined`` true). A
      ``REJECT`` answer keeps today's path.
    * The row of the session's org (RLS) waits, the session's member is its
      ``actor_email``, the request's thread is its thread, and its kind is
      ``confirmation``.
    * The stored call is version 1 of kind ``confirmation``, its tool is one
      of ``late_approve.late_yes_names``, and its agent is the row's agent (a
      card of a delegated child run, C8, takes the old path).
    * No run is live on the thread (case C, RESUME-2c, keeps today's path).
      An open row whose run is dead is closed and saved first.
    * The member may run the agent.

    Then the run cap admits the run (a refusal is the 429 ``too_many_runs``,
    and the row waits). The claim (``pending_ask.claim_stored_call``) moves
    the row once: no row back releases the slot and answers the plain 409.
    The HRD-22 offer goes. The run route starts the continuation, and the
    answer is ``{"ok": true, "resumed": true, "threadId", "runId",
    "sameReply", "messageId"}``.

    **RESUME-2b, case A.** When :func:`_same_reply_of` finds that the parked
    turn is the last turn and its stream still ends in the park, the run goes
    on in the SAME reply: the parked run's id, its reply row, and no stream
    reset (``start_detached(keep_stream=True)``). ``sameReply`` is True, and
    ``messageId`` names that reply. Each doubt gives case B. When the stream
    lost its parked end before the start, the same claim starts case B. A
    late decline never takes case A: it starts the short continuation of
    RESUME-4a-2, and its answer and kwarg are the ones of RESUME-4a-2.

    **A refusal after the claim** (review, P2). The run route refuses when
    another member's run started since the check above, and when ANY run is
    live on the thread (``_refuse_if_any_run_is_active``, and
    ``start_detached(exclusive=True)``). A refusal, or any raise before
    ``start_detached`` began, gives the claim back
    (``pending_ask.restore_stored_call``): the row is ``parked`` with its
    stored call again, and the slot goes. So the card can be answered again.

    **At most once.** The claim comes before the call. A process crash
    between the claim and the start of the run leaves an answered row with
    no stored call, no write and no run. No notice shows, because no run
    record exists yet. A second Approve of that card gets the plain 409, so
    the member asks again.

    **A late decline** (RESUME-4a-2, task 3478, D-RES-9, the owner's answer
    ``3be3ea82``). The same checks. The claim is
    ``pending_ask.claim_declined_call``: the row moves to ``closed``. The
    continuation runs NO tool. Its note tells the model that the member
    declined and that nothing was done (``chat_recovery.RESUMED_DECLINED``).
    The answer adds ``"declined": true``. Each miss returns None, and the
    route then takes :func:`_late_decline_from_row`, as before.

    A decline ALWAYS closes the card, and it needs no run slot (review of
    4a-2, P2-1). A cap refusal returns None, so
    :func:`_late_decline_from_row` closes the row. A refusal of the start, or
    a raise before ``start_detached`` began, keeps the row ``closed``: no
    give-back. The slot goes, and the answer is the 200 ``{"ok": true,
    "declined": true}`` of a late decline, with no ``resumed``.
    """
    import asyncio

    from orchestrator import pending_ask

    found = await _resumable_row(req, user)
    if found is None:
        return None
    org, me, row, _stored = found
    declined = req.declined is True
    agent_name = str(row.get("agent_name") or "")
    # Case C (RESUME-2c): a live run on the thread keeps today's path.
    if not await _thread_at_rest(req.thread_id or "", organization_id=org):
        return None
    try:
        await assert_can_run_agent_in_session(user, agent_name, req.thread_id)
    except HTTPException:
        return None
    # HRD-22b (review, P1): the claim of the stored call reads Redis only
    # (`claim_act`), and a stall of Redis leaves no SPENT mark. So Postgres is
    # asked first: when a twin of this card was approved after it was asked,
    # in any thread, or when nobody can say, the old path takes the answer and
    # a card shows again (the safe side). No row has moved yet.
    from acb_skills.late_approve import twin_ran

    if await twin_ran(org, me, row):
        _log.info("agent.resume_twin_ran", request_id=req.request_id[:12])
        return None
    from orchestrator.run_cap import admit_member_run, release_member_slot

    admission = await admit_member_run(
        organization_id=org, member=_session_member(user), thread_id=req.thread_id,
    )
    if not admission.admitted:
        return _cap_refused(admission, declined=declined)
    try:
        if declined:
            claimed = await asyncio.to_thread(
                pending_ask.claim_declined_call, org, req.request_id,
                member=me, thread_id=req.thread_id,
            )
        else:
            claimed = await asyncio.to_thread(
                pending_ask.claim_stored_call, org, req.request_id,
                member=me, thread_id=req.thread_id, answer=req.answer,
            )
    except Exception as exc:
        # Class and id only: the claim carries the member's answer as a parameter.
        _log.warning("agent.resume_claim_failed", error=type(exc).__name__,
                     request_id=req.request_id[:12])
        claimed = None
    if claimed is None:
        await release_member_slot(organization_id=org, thread_id=req.thread_id)
        raise _plain_409()
    # HRD-22: the row left `parked` through the claim, so its offer goes.
    from acb_skills.late_approve import drop_offer

    await drop_offer(org, me, req.thread_id, req.request_id)
    if declined:
        await _close_late_plan(org, me, claimed)
    # RESUME-2b: case A (the same reply) when the parked turn is the last
    # turn and its stream still ends in the park. Any doubt gives case B.
    # A decline (RESUME-4a-2) NEVER takes case A: it keeps no run and no
    # stream, and it starts the short continuation of 4a-2, byte for byte.
    same = None if declined else await _same_reply_of(
        org, req.thread_id, row, claimed, member=me)
    launch = _resume_launch_of(claimed, req, row, same_reply=same is not None,
                               decline=declined)
    cont = _continuation_request(agent_name, req.thread_id, same)
    try:
        try:
            started = await run_agent_stream_endpoint(
                cont, None,  # type: ignore[arg-type]
                user=user, background_tasks=BackgroundTasks(), _continuation=launch,
            )
        except _SameReplyGone:
            # RESUME-2b: the parked end went between the check and the start,
            # and nothing began. The same claim and the same cap slot start
            # a new reply (case B), so the old row keeps its words. Only an
            # Approve of case A gets here: a decline never keeps a stream.
            _log.info("agent.resume_same_reply_gone", request_id=req.request_id[:12])
            launch = _resume_launch_of(claimed, req, row, same_reply=False,
                                       decline=launch.decline)
            cont = _continuation_request(agent_name, req.thread_id, None)
            started = await run_agent_stream_endpoint(
                cont, None,  # type: ignore[arg-type]
                user=user, background_tasks=BackgroundTasks(), _continuation=launch,
            )
    except BaseException as exc:
        if declined and isinstance(exc, Exception) and launch.phase in ("new", "refused"):
            # Review of 4a-2, P2-1 (b): no run began, and the claim keeps the
            # row closed. The answer is the late decline of before.
            await release_member_slot(organization_id=org, thread_id=req.thread_id)
            return await _declined_with_no_run(org, me, req)
        await _give_back_claim(org, me, req, claimed, launch)
        await release_member_slot(organization_id=org, thread_id=req.thread_id)
        raise
    if not isinstance(started, _ContinuationStarted):  # pragma: no cover — a defect
        await _give_back_claim(org, me, req, claimed, launch)
        await release_member_slot(organization_id=org, thread_id=req.thread_id)
        raise _plain_409()
    from gateway.routes.shell import cache as feed_cache

    await feed_cache.bump_member_safe(org, me)
    _log.info(
        "agent.pending_ask_resumed",
        request_id=req.request_id[:12], thread_id=req.thread_id[:12],
        state=str(row.get("state") or ""), declined=declined,
        same_reply=started.same_reply,
    )
    if declined:
        # RESUME-4a-2: the answer of a late decline, as before RESUME-2b.
        return {"ok": True, "resumed": True, "declined": True,
                "threadId": started.thread_id, "runId": started.run_id}
    out: dict[str, Any] = {"ok": True, "resumed": True, "threadId": started.thread_id,
                           "runId": started.run_id, "sameReply": started.same_reply}
    if started.message_id:
        # RESUME-2b: the reply row of the run, so the chat attaches to it.
        # The row exists before this answer (the mint, or the parked reply),
        # and only the member who approved reads the answer.
        out["messageId"] = started.message_id
    return out


def _cap_refused(admission: Any, *, declined: bool) -> Response | None:
    """The answer of :func:`_resume_from_row` when the run cap refuses the
    continuation. An Approve gets the 429 ``too_many_runs``, and its card
    waits. A decline gets None (review of 4a-2, P2-1 (a)): a "no" needs no run
    slot, so the late decline of before closes the row, with no run."""
    if declined:
        return None
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={
            "error": "too_many_runs",
            "limit": admission.limit,
            "running": list(admission.running),
        },
    )


def _resume_launch_of(
    claimed: dict[str, Any], req: UserInputResponseRequest, row: dict[str, Any],
    *, same_reply: bool, decline: bool = False,
) -> ResumeLaunch:
    """The :class:`ResumeLaunch` of a claimed stored call (RESUME-2a, 2b,
    4a-2). A decline never goes on in the same reply."""
    return ResumeLaunch(
        stored=claimed, request_id=req.request_id,
        title=str(row.get("question") or ""), decline=decline,
        same_reply=same_reply and not decline,
    )


def _continuation_request(
    agent_name: str, thread_id: str | None, same: tuple[str, str] | None,
) -> AgentRunRequest:
    """The run request of a continuation (RESUME-2a, 2b). No prompt row: the
    payload carries no user message id, no words and no ``typed`` mark.

    Case B (*same* None): a new run id, and a new reply row. Case A (*same*
    ``(run id, reply id)`` from :func:`_same_reply_of`): the parked run's id
    and its reply row, both from the server's row and record (R11)."""
    if same is None:
        return AgentRunRequest(
            agent=agent_name, thread_id=thread_id, run_id=str(uuid.uuid4()),
            payload={"message": "", "source": "chat"},
        )
    run_id, reply_id = same
    return AgentRunRequest(
        agent=agent_name, thread_id=thread_id, run_id=run_id,
        assistant_message_id=reply_id, payload={"message": "", "source": "chat"},
    )


async def _same_reply_of(
    org: str, thread_id: str | None, row: dict[str, Any], stored: Any, *,
    member: str,
) -> tuple[str, str] | None:
    """``(run id, reply id)`` when a late Approve goes on in the SAME reply
    (RESUME-2b, ``chat_run_continuity.md`` §4.12.4 item 2, case A), else None
    for a new reply (case B).

    Each of these must hold, or it gives None:

    * The row was ``parked`` (an ``open`` row of a dead run is case B), and
      it names its run (``run_id``).
    * The stored call names its reply row (``message_id``). A call stored
      before RESUME-2b has none.
    * The thread's stream still ends in the parked ``RUN_FINISHED`` of that
      run (``stream_relay.parked_end_of``). A stream older than 24 hours
      (D-RES-7), a Stop and a new run each fail it.
    * The reply row is the last turn of the chat, in the order that a reader
      sees (``routes.chat.reply_turn``, under the session's org).
    * No participant joined after the reply row: no history waterline
      (``join_message_ts``) is later than it. A member who left and came
      back has a later waterline, and a set of members cannot show that
      (review round 2, P2-b).
    * The label of the room now equals the label of the reply row, members
      AND caps (:func:`_same_label_as_park`). A part two at a new
      intersection must not write into a row with the old label (review
      P1 and round 2 P1). The final fold checks the label again
      (``chat_fold.persist_final_assistant_message``).

    The ids come from the server's row and record, and the members from the
    session's member and org, never from the request (R11). It never raises:
    a fault gives case B. The run route checks the stream again at the start
    (``start_detached(keep_stream=True)``)."""
    import asyncio

    try:
        run_id = str(row.get("run_id") or "")
        reply_id = stored.get("message_id") if isinstance(stored, dict) else None
        if (str(row.get("state") or "") != "parked" or not run_id or not thread_id
                or not isinstance(reply_id, str) or not reply_id or not member):
            return None
        from orchestrator.stream_relay import parked_end_of

        if await parked_end_of(thread_id, run_id, organization_id=org) is None:
            return None
        from gateway.routes.chat import reply_turn

        turn = await asyncio.to_thread(reply_turn, thread_id, reply_id, organization_id=org)
        if turn is None or not turn.last or turn.late_join:
            return None
        if not await _same_label_as_park(org, thread_id, member, turn.label):
            return None
    except Exception as exc:  # case B is always safe
        _log.warning("agent.same_reply_check_failed", error=type(exc).__name__)
        return None
    return run_id, reply_id


async def _same_label_as_park(
    org: str, thread_id: str, member: str, at_park: Any,
) -> bool:
    """True when the label of the room now equals the label of the reply row
    (RESUME-2b, review of 2026-11-17, P1, and round 2, P1).

    *at_park* is ``routes.chat.label_of`` of the row's ``authority``, which
    the fold at the park wrote (``chat_fold._run_authority``): the members
    AND the caps of a shared room. None is no label: the run was solo at the
    park, so the room must still be solo now. The label now comes from the
    same function, ``chat_fold._run_authority``, with the session's member.
    So a member who joined or left, and a cap that a member gained or lost,
    each give False. That read fails open to no label. So the room read
    (``_resolve_room``) must also answer: a failed room read, and a shared
    room with no label, give False (fail closed). It may raise, and the
    caller reads that as case B. Fences:
    ``tests/unit/test_resume_continuation_r8.py`` (R8) and
    ``tests/unit/test_resume_continuation.py``."""
    import asyncio

    from gateway.chat_fold import _run_authority
    from gateway.routes.chat import label_of

    room = await asyncio.to_thread(_resolve_room, thread_id, member, org)
    if room is None or bool(getattr(room, "resolve_failed", True)):
        return False
    shared = bool(getattr(room, "is_shared", True))
    now = label_of(await _run_authority(thread_id, member, organization_id=org))
    if at_park is None:
        return not shared and now is None
    return now == at_park


async def _give_back_claim(
    org: str, me: str, req: UserInputResponseRequest, claimed: dict[str, Any],
    launch: ResumeLaunch,
) -> None:
    """Give back the claim of a continuation that never began (review, P2).

    Only for the phases ``new`` and ``refused`` of *launch*: then nothing
    ran, so the row goes back to ``parked`` with its stored call
    (``pending_ask.restore_stored_call``). In ``starting`` or ``started`` the
    run may be live, so the claim stays and the call runs at most once. It
    never raises, so the error of the run route stays the answer.

    A decline never gives its claim back (review of 4a-2, P2-1): the row
    stays ``closed``, so the card cannot be approved later."""
    import asyncio

    if launch.decline:
        _log.info("agent.resume_decline_kept_closed", request_id=req.request_id[:12],
                  phase=launch.phase)
        return
    if launch.phase not in ("new", "refused"):
        _log.warning("agent.resume_claim_kept", request_id=req.request_id[:12],
                     phase=launch.phase)
        return
    try:
        from orchestrator import pending_ask

        back = await asyncio.to_thread(
            pending_ask.restore_stored_call, org, req.request_id,
            member=me, thread_id=req.thread_id or "", stored=claimed,
        )
    except BaseException as exc:  # never mask the refusal of the route
        # Class and id only: the stored call holds the answer and the call arguments.
        _log.warning("agent.resume_claim_restore_failed", error=type(exc).__name__,
                     request_id=req.request_id[:12])
        return
    _log.info("agent.resume_claim_restored", request_id=req.request_id[:12], restored=back)


async def _declined_with_no_run(
    org: str, me: str, req: UserInputResponseRequest,
) -> dict[str, Any]:
    """The answer of a late decline whose continuation never began (review
    of 4a-2, P2-1 (b)). The claim moved the row to ``closed`` and dropped
    its offer, so My Day drops the card. The answer is the one of
    :func:`_late_decline_from_row`."""
    from gateway.routes.shell import cache as feed_cache

    await feed_cache.bump_member_safe(org, me)
    _log.info(
        "agent.pending_ask_declined_late",
        request_id=req.request_id[:12], thread_id=(req.thread_id or "")[:12],
        resumed=False,
    )
    return {"ok": True, "declined": True}


def _stored_call_resumes(stored: Any, row: dict[str, Any]) -> bool:
    """True when *stored* may resume for *row* (RESUME-2a): version 1 of kind
    ``confirmation``, a tool of ``late_approve.late_yes_names``, the row's
    agent, and arguments that are an object. A fault reads False."""
    try:
        from acb_skills.late_approve import late_yes_names

        return (
            isinstance(stored, dict)
            and stored.get("v") == 1
            and stored.get("kind") == "confirmation"
            and str(stored.get("tool") or "") in late_yes_names()
            and bool(row.get("agent_name"))
            and str(stored.get("agent") or "") == str(row.get("agent_name") or "")
            and isinstance(stored.get("arguments"), dict)
        )
    except Exception:
        return False


async def _resume_or_late_send(
    req: UserInputResponseRequest, user: UserContext,
    background: BackgroundTasks | None,
) -> dict[str, Any] | Response | None:
    """The two late paths of an answer that no run took, in order.

    1. RESUME-2a: :func:`_resume_from_row`, a late Approve of a parked plain
       card with a stored call.
    2. Task 5642 (Rung 0, ``email_app_master_plan.md`` §18.9.2): a Send or a
       Save draft on a parked email card acts on THAT card once, with no model
       and no new card (``late_card.act_parked_card``). The claim of the
       card's row is one statement, so two presses send once.

    None takes the old path of the route, byte for byte."""
    resumed = await _resume_from_row(req, user)
    if resumed is not None:
        return resumed
    from gateway.routes.email.automation.late_card import act_parked_card

    return await act_parked_card(
        request_id=req.request_id, answer=req.answer, thread_id=req.thread_id,
        user=user, background=background or BackgroundTasks(),
    )


async def _call_of_late_no(org: str, request_id: str) -> dict[str, Any] | None:
    """The stored call of a card that the member turns down late, read BEFORE
    its row moves, because the move clears it. None with no stored call, and
    after a fault. With ``CHAT_RESUME_ORGS`` or ``CHAT_LATE_APPROVE_ORGS`` off
    for *org* it reads nothing, as :func:`_resumable_row`."""
    import asyncio

    from acb_skills.late_approve import late_approve_on
    from acb_skills.stored_call import chat_resume_on
    from orchestrator import pending_ask

    if not chat_resume_on(org) or not late_approve_on(org):
        return None
    try:
        return await asyncio.to_thread(pending_ask.read_stored_call, org, request_id)
    except Exception as exc:  # class only: the row holds the arguments of the call
        _log.warning("agent.late_no_read_failed", error=type(exc).__name__)
        return None


async def _close_late_plan(org: str, me: str, stored: dict[str, Any] | None) -> None:
    """Task 6012: a late "Not now" to the plan card of a Studio app closes that
    plan (``studio_tools.close_late_plan``). *org* and *me* are the session's
    (R5, R11). A card of another tool does nothing. It never raises."""
    if not stored:
        return
    from acb_skills.studio_tools import close_late_plan

    await close_late_plan(org, me, stored)


async def _late_decline_from_row(
    req: UserInputResponseRequest, user: UserContext,
) -> bool:
    """Close the durable row of a card no run waits on. True when closed.

    The member's "Not now" (owner request, 2026-10-18) on a card whose run
    parked or died. It starts no run. It closes the row, so the chat draws
    the card no more and My Day drops it. The same rules as a late answer
    (:func:`_late_answer_from_row`): the caller's own tenant (R5e), the
    thread that asked, and only the member who was asked (review of #813).
    The move is one statement, so a second decline or answer finds nothing.
    """
    import asyncio  # noqa: PLC0415

    from orchestrator import pending_ask  # noqa: PLC0415

    if not pending_ask.durable_asks_enabled():
        return False
    org = (getattr(user, "organization_id", None) or "").strip()
    if not org or not req.thread_id:
        return False
    try:
        row = await asyncio.to_thread(pending_ask.read_ask, org, req.request_id)
    except Exception:  # noqa: BLE001 — the 409 still answers
        _log.warning("agent.pending_ask_read_failed", exc_info=True)
        return False
    if row is None or str(row.get("thread_id") or "") != req.thread_id:
        return False
    me = (getattr(user, "email", "") or "").strip().lower()
    if not me or str(row.get("actor_email") or "") != me:
        return False
    if str(row.get("state") or "") == "open":
        # The same liveness rule as a late answer
        # (``chat_recovery.card_answer_from_ask``). An open row of a LIVE run
        # still has a run that waits, so the row stays open, and the member
        # can try again. A dead run is closed and saved first.
        from orchestrator.run_liveness import run_liveness  # noqa: PLC0415

        liveness = await run_liveness(req.thread_id, organization_id=org)
        if liveness == "dead":
            from gateway.chat_recovery import recover_dead_run  # noqa: PLC0415

            await recover_dead_run(
                req.thread_id, why="card_decline_undelivered", organization_id=org,
            )
        elif liveness != "idle":
            return False
    _turned_down = await _call_of_late_no(org, req.request_id)
    try:
        moved = await asyncio.to_thread(
            pending_ask.move_ask, org, req.request_id,
            to="closed", from_states=pending_ask.WAITING,
        )
    except Exception:  # noqa: BLE001
        _log.warning("agent.pending_ask_decline_failed", exc_info=True)
        return False
    if moved is None:
        return False
    # HRD-22: the row left `parked` with no approve, so its late-approve
    # offer goes too. It writes no grant, and it never raises.
    from acb_skills.late_approve import drop_offer

    await drop_offer(org, me, str(row.get("thread_id") or ""), req.request_id)
    await _close_late_plan(org, me, _turned_down)
    from gateway.routes.shell import cache as feed_cache

    await feed_cache.bump_member_safe(org, me)
    return True


@router.post(
    "/respond-input",
    summary="Answer a native ask_user prompt for a running agent",
)
async def respond_user_input(
    req: UserInputResponseRequest,
    user: UserContext = Depends(get_current_user),
    background: BackgroundTasks = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Resolve a pending ``ask_user`` request so the blocked agent resumes.

    The Copilot SDK's native ``ask_user`` tool blocks the agent turn on an
    ``on_user_input_request`` handler.  That handler emitted a
    ``user_input_requested`` SSE frame carrying a ``request_id`` and is now
    parked on a Future.  The frontend POSTs the user's answer here to unblock
    it — the agent continues in the SAME run/stream, so the answer is never
    queued as a separate chat message.
    """
    import asyncio  # noqa: PLC0415
    import concurrent.futures  # noqa: PLC0415

    from orchestrator.executor import resolve_user_input  # noqa: PLC0415

    # H-201 (S15 review, P2, and fix round 1): answering a run's question is
    # a contributor's act. The call must name the thread, and the caller
    # needs ``can_send`` in that room, in the caller's tenant. A thread of
    # another tenant, or no tenant at all, gets no capability. Both checks
    # come before the fast path and the relay. Then the executor answers
    # only when that thread OWNS the request id, so a viewer who saw the id
    # cannot answer it from a room of their own.
    if not req.thread_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Name the conversation that asked the question (thread_id).",
        )
    room = await asyncio.to_thread(
        _resolve_room, req.thread_id, getattr(user, "email", None) or "",
        getattr(user, "organization_id", None),
    )
    if room is None or not room.can_send:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot answer a question in this conversation.",
        )
    # Task 4831: a live run of another org on a thread with no row.
    from gateway.rooms import refuse_run_of_another_org  # noqa: PLC0415

    await refuse_run_of_another_org(
        room, req.thread_id, getattr(user, "organization_id", None),
    )

    # Fast path: the run is parked on THIS worker — resolve its Future inline.
    # WS-53 CRM-Q33 fix round 2: the responder is the session's member, so a
    # CRM card counts a pick only of the run's own member.
    _responder = (getattr(user, "email", None) or "").strip().lower() or None
    # A decline ("Not now", owner request 2026-10-18) resolves it too, so
    # the run RESUMES and reads the decline as its tool result.
    # Task 4036: a run on another event loop says later whether it took the
    # answer. One that the park ended first took nothing, so the route sets
    # no mark, and the answer goes on to the late path.
    _taken: concurrent.futures.Future[bool] = concurrent.futures.Future()
    delivered = resolve_user_input(
        req.request_id, req.answer, req.was_freeform, thread_id=req.thread_id,
        responder=_responder, declined=req.declined, taken=_taken,
    )
    delivered = await _cross_loop_take(delivered, _taken)
    # Cross-worker (P1-2): the run may be parked on another worker.  Relay the
    # answer over the control bus so the owning worker resolves its own Future.
    _command: dict[str, Any] = {
        "cmd": "respond_input",
        "request_id": req.request_id,
        "answer": req.answer,
        "was_freeform": req.was_freeform,
        "responder": _responder,
    }
    if req.declined:
        # Only on a decline, so an answer's command is exactly as before.
        _command["declined"] = True
    if not delivered:
        from orchestrator.stream_relay import dispatch_control  # noqa: PLC0415

        # Task 4348 slice 2b-1: the session's org, so the answer reaches
        # only a run of that org.
        delivered = await dispatch_control(
            req.thread_id, _command,
            organization_id=getattr(user, "organization_id", None),
        )
    _org_id = getattr(user, "organization_id", None)
    if delivered:
        # HRD-16: a run took this answer. A repeat of it acts on nothing.
        # Task 4036: the mark names the session's member, never the body's.
        from orchestrator.answer_once import mark_answered  # noqa: PLC0415

        await mark_answered(_org_id, req.thread_id, req.request_id, responder=_responder)
    if delivered and not req.declined:
        # EM-CR (email_app_master_plan.md §18, review of #1191): the record of
        # a reply card's answer, only AFTER the thread that owns the card took
        # it, so a request id seen from another room records nothing (H-201).
        # The key names that thread. Only a reply answer is recorded, with this
        # caller's own tenant and email. The act waits for the record
        # (``reply_card.take_reply_answer``), and sends only with it.
        from acb_skills.reply_card import record_reply_answer  # noqa: PLC0415

        await record_reply_answer(
            getattr(user, "organization_id", None), req.request_id, _responder or "",
            req.answer, req.thread_id,
        )
    if not delivered:
        # HRD-16: a double tap or a retry of an answer or a decline that a run
        # already took. It starts nothing (no resume, no resend), so it acts
        # once. The check comes BEFORE the late-decline resume below.
        from orchestrator.answer_once import answered_by, same_responder  # noqa: PLC0415

        _marked = await answered_by(_org_id, req.thread_id, req.request_id)
        if _marked is not None:
            _by_you = same_responder(_marked, _responder)
            _log.info(
                "agent.user_input_repeat", request_id=req.request_id[:12], by_you=_by_you,
            )
            # A 409 that names the repeat, so the second device reads "someone
            # answered it" and never a false success (chat_run_continuity.md
            # scenario 6). The browser sends nothing again on it, and the route
            # skips the restart path, so nothing acts twice. Task 4036: it says
            # when the same member answered, so the words stay out of the box.
            raise _answered_once_409(_by_you)
    if not delivered and req.declined:
        # RESUME-4a-2 (D-RES-9): a late decline of a parked plain card with a
        # stored call starts a short continuation that runs no tool, so the
        # model says that nothing was done. Dark behind CHAT_RESUME_ORGS and
        # CHAT_LATE_APPROVE_ORGS. None takes the path below, as before.
        _resumed = await _resume_from_row(req, user)
        if isinstance(_resumed, Response):
            return _resumed  # type: ignore[return-value]
        if _resumed is not None:
            return _resumed
        # No run waits on this card. A decline starts no new run: the member
        # chose to do something else. A card with a durable row closes, so
        # it never draws again. Anything else is the plain 409.
        if await _late_decline_from_row(req, user):
            _log.info(
                "agent.pending_ask_declined_late",
                request_id=req.request_id[:12], thread_id=req.thread_id[:12],
            )
            return {"ok": True, "declined": True}
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No pending question matches that request_id "
            "(the run may have already finished).",
        )
    if not delivered:
        # ── A card answer across a restart (incident 2026-10-09) ─────────────
        # The run that asked may have died with its process. Then a bare 409
        # drops the answer. Instead, close the dead run and hand the answer
        # back, with the question it answers, as a message the browser sends.
        # That message starts the next run (it ENGAGEs, the run is closed).
        from orchestrator.stream_relay import delivery_of  # noqa: PLC0415

        from gateway.chat_recovery import card_answer_after_restart  # noqa: PLC0415

        # RESUME-2a: a late Approve of a parked plain card with a stored call
        # runs that call once, in a new reply, with no member turn. Dark
        # behind CHAT_RESUME_ORGS. Task 5642: a Send on a parked email card
        # acts on that card once (`_resume_or_late_send`). None takes the path
        # below, as before.
        _resumed = await _resume_or_late_send(req, user, background)
        if isinstance(_resumed, Response):
            return _resumed  # type: ignore[return-value]
        if _resumed is not None:
            return _resumed
        # WS-51 S2: the card's durable row, when it has one. A PARKED run
        # ended on purpose, so its answer always starts a new run, and the
        # question comes from the row, which outlives the stream.
        if not str(req.answer or "").strip().upper().startswith("REJECT"):
            # Task 6875: the new run would be refused, so the card stays open.
            from gateway.routes.chat import refuse_if_a_reply_is_hidden

            await refuse_if_a_reply_is_hidden(req.thread_id, user)
        resend, has_row = await _late_answer_from_row(req, user)
        if not has_row:
            resend = await card_answer_after_restart(
                req.thread_id, req.request_id, req.answer,
                delivery=delivery_of(_command),
                organization_id=_org_id,
            )
        if resend is not None:
            _log.info(
                "agent.user_input_after_restart",
                request_id=req.request_id[:12], thread_id=req.thread_id[:12],
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "run_restarted",
                    "message": (
                        "The assistant restarted, so your answer goes as "
                        "a new message."
                    ),
                    # What the model reads: the fenced envelope.
                    "resumeMessage": resend.message,
                    # What the member reads (owner report, 2026-10-13). The
                    # chat draws the answered card from it, and the saved
                    # turn keeps it as the ``card_answer`` custom event.
                    "resumeDisplay": resend.display,
                    "threadId": req.thread_id,
                },
            )
        # The run may have ended or the request id is stale.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No pending question matches that request_id "
            "(the run may have already finished).",
        )
    _log.info(
        "agent.user_input_resolved", request_id=req.request_id[:12],
        declined=req.declined,
    )
    return {"ok": True, "declined": True} if req.declined else {"ok": True}


def _another_run(evt: dict[str, Any], expect_run_id: str | None) -> bool:
    """True when *evt* starts a run that is not *expect_run_id* (HRD-17a).

    The idea of ``chat_fold``'s ``expect_run_id``: the stream is per thread,
    so a newer run that reset it must never pass as the run asked for. With
    no *expect_run_id* nothing is another run, so ``/reconnect`` is as
    before.
    """
    if expect_run_id is None or evt.get("type") != "RUN_STARTED":
        return False
    return str(evt.get("runId") or "") != expect_run_id


def _entry_ms(entry_id: str) -> int | None:
    """The ms part of a stream entry id ``<ms>-<seq>``, or None."""
    ms, _, _seq = str(entry_id).partition("-")
    return int(ms) if ms.isdigit() else None


class _StreamBinding:
    """Task 4838 (review, P1): the stream that the read guard checked.

    ``refuse_stream_of_another_org`` checks the stream head once, before the
    response. The replay reads later. A run of another org can reset the
    stream in between, or while the reader follows the live tail. So after
    each read that returned entries, the replay asks :meth:`holds`. It
    answers True while the stream head is still the head that the check
    covered.

    * A head of None at the check (a live run of the caller's org whose
      stream had no entry yet) binds to the first head that a read sees,
      only when the verdict, run again, still places it in the caller's
      org (:meth:`_own_head`).
    * A head that moved to an entry this reader has already read is a trim
      of ``STREAM_MAXLEN`` behind the reader, not a reset. A reset makes a
      head newer than every entry read. Only ids that this reader read
      count, never the ``since`` of the request.
    * A missing head, or a Redis fault, answers False (fail closed).

    :meth:`of` gives the binding of a *checked* answer. With no answer (a
    saved room, no rooms layer, a repeat of a send) the binding checks
    nothing, and the replay acts as before.

    The head read is ``stream_relay.stream_head_ms``, one XRANGE of one
    entry per read batch, of the binding org's own stream. Since MT-1e slice
    2b-2b (task 4923) only a run of that org can reset the stream. ⚠️ A
    reset by a run of the SAME org inside the same millisecond as the last
    entry read is not seen.
    """

    def __init__(
        self, thread_id: str, head: int | None, *, checks: bool = True,
        organization_id: str | None = None,
    ) -> None:
        self.thread_id = thread_id
        self.head = head
        self.checks = checks
        self.organization_id = organization_id
        self.idle = False
        self.last_seen: int | None = None
        self.stopped = False

    @classmethod
    def of(
        cls, thread_id: str, checked: tuple[str, int | None, str | None] | None,
    ) -> _StreamBinding:
        """The binding of the read guard's answer (verdict, head, org).
        ``idle`` reads nothing."""
        from orchestrator.run_liveness import RUN_IDLE

        if checked is None:
            return cls(thread_id, None, checks=False)
        out = cls(thread_id, checked[1], organization_id=checked[2])
        out.idle = checked[0] == RUN_IDLE
        return out

    def subscribe_kwargs(self) -> dict[str, Any]:
        """The check that ``subscribe_events`` runs after each read."""
        return {"same_stream": self.holds} if self.checks else {}

    def seen(self, entry_id: Any) -> None:
        ms = _entry_ms(entry_id) if entry_id else None
        if ms is not None:
            self.last_seen = ms

    async def kept(self, batch: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """*batch*, or ``[]`` when the stream no longer holds the checked
        run. Called after the read, so a reset before it is seen."""
        if not batch or not self.checks or await self.holds():
            return batch
        return []

    async def _own_head(self, now: int) -> int | None:
        """*now*, when the verdict, run again, still places the run of the
        head *now* in the checked org (review round 2). Else None, and the
        replay stops. The check said ``own`` for a live run whose stream had
        no entry yet, so the first head that a read sees is checked here."""
        from orchestrator.run_liveness import RUN_OWN, stream_read_check

        verdict, head = await stream_read_check(self.thread_id, self.organization_id)
        return now if (verdict, head) == (RUN_OWN, now) else None

    async def holds(self, _cursor: str | None = None) -> bool:
        from orchestrator.stream_relay import stream_head_ms

        try:
            now = await stream_head_ms(
                self.thread_id, organization_id=self.organization_id,
            )
        except Exception:  # an unknown head fails closed
            now = None
        trimmed = (
            now is not None and self.last_seen is not None and now <= self.last_seen
        )
        if now is not None and self.head is None:
            self.head = await self._own_head(now)
        elif trimmed:
            self.head = now
        if now is None or now != self.head:
            _log.warning("agent.reconnect_stream_changed", thread_id=self.thread_id[:12])
            self.stopped = True
            return False
        return True


async def _close_if_dead(thread_id: str, *, organization_id: str | None) -> None:
    """A dead run never holds a reconnect open (incident 2026-10-09).

    Its flag outlives its process, and Phase 2 of :func:`_replay_run_events`
    would then wait on it for up to an hour, with the chat showing
    "Reconnecting…". Close it first: the replay then carries its
    "interrupted" marker and ends. *organization_id* is the reader's org
    (task 4348 slice 2b-2a)."""
    org = organization_id
    try:
        from orchestrator.run_liveness import run_liveness  # noqa: PLC0415
        from orchestrator.stream_relay import is_active

        if await is_active(thread_id, organization_id=org) \
                and await run_liveness(thread_id, organization_id=org) == "dead":
            from gateway.chat_recovery import recover_dead_run  # noqa: PLC0415

            await recover_dead_run(thread_id, why="reconnect", organization_id=org)
    except Exception:  # noqa: BLE001 — never block a replay on this check
        _log.warning("agent.reconnect_liveness_failed", thread_id=thread_id[:12])


async def _replay_run_events(
    thread_id: str, since: str = "0-0", *, expect_run_id: str | None = None,
    room: Any = None, checked: tuple[str, int | None, str | None] | None = None,
    organization_id: str | None,
) -> AsyncIterator[str]:
    """The SSE lines of the thread's run: the replay, then the live tail.

    The ONE replay of a run (HRD-17a). ``GET /run/{thread_id}/reconnect``
    calls it with no *expect_run_id*, and gets the lines of before, byte for
    byte. A repeat of a send (``orchestrator.send_once``) calls it with the
    stored run id. Then a ``RUN_STARTED`` of another run ends the replay with
    a ``RUN_FINISHED`` of the stored run, so a newer run is never sent, and
    the last ``RUN_FINISHED`` names the stored run. Each caller checks the
    reader's right to the room first.

    RESUME-2d (D-RES-10): `/reconnect` and a repeat of a send both pass the
    ``RoomAccess`` of their guard as *room*, so both follow one rule. A
    reader who may not see the whole run gets only the end frame with
    ``withheld: true`` (:func:`_replay_ok`). With no *room* (no rooms layer)
    the check passes, as ``_replay_ok`` does for ``None``.

    *checked* (task 4838) is the answer of
    ``gateway.rooms.refuse_stream_of_another_org`` for a thread with no row:
    the verdict that passed and the stream head that it covers. For ``idle``
    the replay reads no stream and sends only the end frame, because a run
    that starts after the check is not covered by it. For ``own`` the replay
    stops with the end frame when the stream holds another run
    (:class:`_StreamBinding`). With None the replay acts as before.

    *organization_id* is the reader's session org (task 4348 slice 2b-2a).
    The org of *checked* wins when it names one. Each run-key read takes it.
    """
    import json as _json

    from orchestrator.stream_relay import is_active  # noqa: PLC0415
    from orchestrator.stream_relay import (replay_events, stream_exists,
                                           subscribe_events)

    _finished = _reconnect_end(thread_id, run_id=expect_run_id)
    _bound = _StreamBinding.of(thread_id, checked)
    org = (checked[2] if checked else None) or organization_id
    if _bound.idle:
        yield _finished
        return

    # Phase 1: Replay missed events.
    # Local _stream_id values (e.g. "local-1718123456789-5#42") are minted
    # by the executor for the initial SSE stream (before the Redis entry ID
    # is known).  Redis XREAD doesn't understand them, so fall back to
    # "0-0".  Streams are reset per run (mark_active(reset=True)), so a
    # full replay covers exactly the current run, and the frontend clears
    # its partial message before replay (deltas have no id-dedup, so
    # re-appending would double text) — full replay is the SAFE default.
    #
    # P1-5 note: the trailing "#<n>" ordinal on a local cursor is a real
    # per-thread emit count (stream is reset per run; events push in
    # emission order), so a future client that PRESERVES its partial could
    # resume by skipping the first <n> entries. That optimisation is gated
    # on client-side delta de-duplication + a UI drive to prove no doubling
    # (see core_loop_unification §D1 follow-ups); the plumbing is in place.
    _since = since
    if _since.startswith("local-"):
        _since = "0-0"

    await _close_if_dead(thread_id, organization_id=org)

    # RESUME-2d (D-RES-10): the whole run or none of it. A reader who may
    # not see the whole run gets no event of it, only the end frame with
    # `withheld: true`, so the chat does not attach to the run again.
    if not await _replay_ok(thread_id, room, organization_id=org):
        _log.info("agent.reconnect_replay_withheld", thread_id=thread_id[:12])
        yield _reconnect_end(thread_id, withheld=True, run_id=expect_run_id)
        return

    # Track the replay cursor so Phase 2 subscribes from the exact spot —
    # subscribing from "$" would silently drop any events pushed between
    # replay end and subscribe start.
    _cursor = _since
    if await stream_exists(thread_id, organization_id=org):
        # Drain in batches until exhausted — a single 500-event read would
        # silently truncate the tail of long, tool-heavy runs on reconnect.
        while True:
            missed = await _bound.kept(
                await replay_events(
                    thread_id, since_id=_cursor, count=500, organization_id=org,
                ),
            )
            if not missed:
                break
            for evt in missed:
                if _another_run(evt, expect_run_id):
                    yield _finished
                    return
                _eid = evt.get("_stream_id")
                if _eid:
                    _cursor = _eid
                    _bound.seen(_eid)
                yield f"data: {_json.dumps(evt)}\n\n"
            if len(missed) < 500:
                break

    # Phase 2: If agent is still active, subscribe to live events from
    # the cursor (no gap with Phase 1).
    # Task 4838: a stream that changed under the reader ends here too.
    if not _bound.stopped and await is_active(thread_id, organization_id=org):
        _sub_kw = _bound.subscribe_kwargs()
        async for evt in subscribe_events(
            thread_id, since_id=_cursor, organization_id=org, **_sub_kw,
        ):
            if _another_run(evt, expect_run_id):
                yield _finished
                return
            _bound.seen(evt.get("_stream_id"))
            yield f"data: {_json.dumps(evt)}\n\n"
        if _bound.stopped:
            yield _finished
    else:
        # Agent finished — emit RUN_FINISHED so the frontend translator
        # (translateAndPersistStream) maps it to {"type":"done"} and the
        # UI exits the reconnecting state.
        yield _finished


@router.get(
    "/run/{thread_id}/reconnect",
    summary="Reconnect to a running (or recently finished) agent stream",
)
async def reconnect_agent_stream(
    thread_id: str,
    since: str = "0-0",
    user: UserContext = Depends(get_current_user),
) -> StreamingResponse:
    """Replay missed SSE events and subscribe to live ones.

    Called by the frontend after a page refresh or reconnect to catch up
    on everything the agent did while the browser was closed.  If the agent
    is still running, the stream continues with live events after replay.

    Query params:
        since:  Redis stream ID to replay FROM (exclusive).
                Default ``"0-0"`` replays everything.

    Returns ``text/event-stream`` with the same AG-UI event format as
    ``POST /agent/run/stream``.

    Falls back to an empty ``"done"`` event if the stream has expired.
    """
    import asyncio as _asyncio

    # Membership guard: the replayed stream contains the whole conversation —
    # text, tool args, reasoning — so it must never be readable by someone
    # outside the room. Participants and viewers may hold it open, which is how
    # a second person watches a run work; ephemeral threads (no session row)
    # stay reachable for the person who started them.
    actor = getattr(user, "email", None) or "default"
    # One room read serves the guard and the replay rule (RESUME-2d). It is
    # the read of `_thread_owner_ok`, through `_thread_room`.
    room = await _asyncio.to_thread(
        _thread_room, thread_id, actor, getattr(user, "organization_id", None),
    )
    if not _room_readable(room):
        raise HTTPException(status_code=403, detail="Not your conversation")
    # Task 4838: "a thread with no row is yours" is the ROOM's answer only.
    # The stream of such a thread can hold a run of another org, live or
    # ended. 404 or 503 here, before the response starts, so no event leaves.
    # The replay holds to the verdict (review of task 4838, P1).
    from gateway.rooms import refuse_stream_of_another_org

    checked = await refuse_stream_of_another_org(
        room, thread_id, getattr(user, "organization_id", None),
    )

    _log.info(
        "agent.reconnect_request",
        thread_id=thread_id[:12],
        since=since[:20],
        actor=actor[:20],
    )

    async def _event_generator() -> AsyncIterator[str]:
        # HRD-17a: the ONE replay, shared with the send-once repeat. The
        # room carries the RESUME-2d rule into it.
        async for line in _replay_run_events(
            thread_id, since, room=room, checked=checked,
            organization_id=getattr(user, "organization_id", None),
        ):
            yield line

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def _reconnect_end(
    thread_id: str, *, withheld: bool = False, run_id: str | None = None,
) -> str:
    """The end frame of a reconnect: the frame when nothing is left to replay.

    The frontend translator maps it to ``{"type": "done"}``, and the chat
    leaves the reconnecting state. RESUME-2d: a reader who may not see the
    run gets the same frame with ``withheld: true``. The chat then does not
    attach to that run again while the server lists it
    (``runStatus.ts``, ``attach_withheld``). The frame with no marker keeps
    its bytes.

    *run_id* (HRD-17a): a repeat of a send names its stored run in the frame.
    With no *run_id* the frame names the thread, as before."""
    import json as _json

    evt: dict[str, Any] = {
        "type": "RUN_FINISHED", "runId": run_id or thread_id, "threadId": thread_id,
    }
    if withheld:
        evt["withheld"] = True
    return f"data: {_json.dumps(evt)}\n\n"


async def _replay_ok(thread_id: str, room: Any, *, organization_id: str | None) -> bool:
    """RESUME-2d (D-RES-10): True when the reader of *room* may replay the
    whole run in the stream of *thread_id*. ``gateway.rooms.replay_allowed``
    holds the rule.

    *room* is the ``RoomAccess`` of the guard (:func:`_thread_room`), so the
    route reads the room once. The actor and the org of that read come from
    the session (``UserContext``), never from the request (R5). A solo chat,
    and ``None`` (no rooms layer), replay with no stream read, so a solo
    reconnect costs nothing more. Else the run start is the head of the
    stream (``stream_relay.stream_head_ms``). A Redis fault reads as an
    unknown start, and fails closed for a shared room. *organization_id* is
    the reader's org (task 4348 slice 2b-2a)."""
    if room is None:
        return True
    from gateway.rooms import replay_allowed, room_is_solo
    from orchestrator.stream_relay import stream_head_ms

    if room_is_solo(room):
        return True
    try:
        start = await stream_head_ms(thread_id, organization_id=organization_id)
    except Exception:  # an unknown start fails closed
        _log.warning("agent.reconnect_head_failed", thread_id=thread_id[:12])
        start = None
    return replay_allowed(room, start)


def _thread_room(
    thread_id: str, user_id: str, organization_id: str | None,
) -> Any:
    """The ``RoomAccess`` of *user_id* in *thread_id*, or None when the rooms
    layer is absent (an import failure: the pre-138 world, where each thread
    was solo). :func:`_thread_owner_ok` reads it, and the reconnect route
    reads it once for the guard and the replay rule (RESUME-2d)."""
    try:
        from gateway.rooms import resolve_room_access
        return resolve_room_access(
            thread_id, user_id, organization_id=organization_id,
        )
    except Exception:  # noqa: BLE001 — rooms layer absent (import), not a DB error
        return None


def _room_readable(room: Any) -> bool:
    """The answer of :func:`_thread_owner_ok` for a room of
    :func:`_thread_room`: True for no rooms layer, else ``can_read``."""
    return room is None or bool(room.can_read)


def _thread_owner_ok(
    thread_id: str, user_id: str, organization_id: str | None,
) -> bool:
    """True if *user_id* may WATCH *thread_id*, or it is not a persisted session.

    Ownership became membership when sessions became rooms (migration 138): a
    viewer invited to watch a run must be able to hold the replay stream open,
    which is the whole of read-only multiplayer.

    The two "we don't know" cases no longer answer the same way, and
    ``gateway.rooms`` owns that split, not this function. An **absent session
    row** (ephemeral / legacy thread) still resolves to True — it belongs to
    nobody, so it belongs to whoever is asking. A **failed lookup** now
    resolves to False: handing out read access on a room we cannot identify is
    exactly the wrong direction for the one input we know nothing about.

    The ``except`` here is not that case and is not dead code: the only thing
    inside the ``try`` that can still raise is the ``import`` — and an import
    failure means the rooms layer is absent altogether, i.e. the pre-138 world
    where every thread was solo and this guard did not exist. True is the right
    answer to that, and it cannot be reached by a database outage.

    The name is kept because it is the guard two endpoints already name; what
    it means is now "may read this room".
    """
    return _room_readable(_thread_room(thread_id, user_id, organization_id))


def _thread_control_ok(
    thread_id: str, user_id: str, organization_id: str | None,
) -> bool:
    """True if *user_id* may STOP a run in *thread_id*.

    Watching and stopping are different rights: a viewer sees the transcript
    but cannot end somebody else's work. Same fallbacks as
    :func:`_thread_owner_ok`, with the same split: an unsaved thread is yours,
    a failed lookup is nobody's, and no rooms layer (an import failure of
    :func:`_thread_room`) is yours.

    ⚠️ "An unsaved thread is yours" is the ROOM's answer only. A live run of
    another org can sit on a thread with no row, so the cancel route also asks
    ``gateway.rooms.refuse_run_of_another_org`` (task 4831).
    """
    return _room_cancellable(_thread_room(thread_id, user_id, organization_id))


def _room_cancellable(room: Any) -> bool:
    """The answer of :func:`_thread_control_ok` for a room of
    :func:`_thread_room`: True for no rooms layer, else ``can_cancel``."""
    return room is None or bool(room.can_cancel)


#: What in the chat can ask for a cancel (task 6228). A closed list, so the
#: log line never carries a value of the request.
CANCEL_SOURCES = frozenset({"stop_button", "esc", "edit"})


def cancel_source(value: Any) -> str:
    """The cancel source for the log: a value of :data:`CANCEL_SOURCES`, else
    ``other``. Fence: ``tests/unit/test_chat_stopped_line.py``."""
    return value if isinstance(value, str) and value in CANCEL_SOURCES else "other"


@router.post(
    "/run/{thread_id}/cancel",
    summary="Cancel a running agent (actually stops backend execution)",
)
async def cancel_agent_run(
    thread_id: str,
    user: UserContext = Depends(get_current_user),
    source: str = "",
) -> dict:
    """Stop the in-flight agent run for *thread_id*.

    Unlike simply dropping the SSE connection (which leaves the agent running
    detached in the background, continuing to burn tokens and write files),
    this cancels the background task, marks the thread inactive, and pushes a
    terminal RUN_FINISHED event so any live/reconnecting subscribers close.

    Works for any runtime (MAF / Copilot SDK) because cancellation happens at
    the detached-task layer that wraps every agent generator.

    ``source`` (query, task 6228) names what in the chat asked for the
    cancel: ``stop_button``, ``esc`` or ``edit``. The log line
    ``agent.cancel_request`` carries it (:func:`cancel_source`). It never
    changes what the route does.
    """
    import asyncio  # noqa: PLC0415

    from orchestrator.stream_relay import cancel_run  # noqa: PLC0415

    # Control guard: stopping a run is a contributor's act, not a viewer's.
    # A viewer who could cancel would be able to end work they were only
    # invited to watch. Allowed when the session is not found (ephemeral/legacy
    # thread — it belongs to nobody, so it belongs to the caller); REFUSED when
    # the lookup itself fails, because the room may be somebody else's and a
    # cancel we cannot justify ends real work. That failure surfaces as this
    # 403, so an outage can look like a permissions problem here — see
    # RoomAccess.resolve_failed, which carries the "try again" wording for the
    # paths that render a reason.
    #
    # Task 4831: "not found = yours" holds only for a thread with no live run,
    # or a run that its run record places in the caller's org. A live run of
    # another org answers 404, and `cancel_run` checks the org again.
    actor = getattr(user, "email", None) or "default"
    org = getattr(user, "organization_id", None)
    room = await asyncio.to_thread(_thread_room, thread_id, actor, org)
    if not _room_cancellable(room):
        raise HTTPException(
            status_code=403,
            detail="You are watching this conversation and cannot stop its run.",
        )
    from gateway.rooms import refuse_run_of_another_org  # noqa: PLC0415

    await refuse_run_of_another_org(room, thread_id, org)

    _log.info(
        "agent.cancel_request",
        thread_id=thread_id[:12],
        actor=actor[:20],
        source=cancel_source(source),
    )
    # The Stop mark is keyed by the session's org (task 4348), never a
    # request field. The same org is the caller's org of the run check of
    # ``cancel_run`` (task 4831).
    cancelled = await cancel_run(thread_id, organization_id=org)
    return {"ok": True, "cancelled": cancelled, "threadId": thread_id}


def _session_member(user: Any) -> str | None:
    """The signed-in person's email, for the run's billing identity. H-73.

    ⚠️ **Only a real address.** A service caller authenticates without a
    person behind it, and a run it starts must bill no member rather than a
    placeholder like ``anonymous``. A placeholder would collect every
    automation's spend under one fake person on the usage page.
    """
    email = str(getattr(user, "email", "") or "").strip()
    return email if "@" in email else None


#: The body keys that name a person. ``executor._payload_user`` reads them.
#: A source scan in the fence fails when ``executor.py`` reads, by a constant
#: key through the name ``event_payload``, a known person key that this list
#: does not hold. It sees no other module and no key outside its own list.
_IDENTITY_CLAIMS = ("user_email", "user_id")


def _drop_identity_claims(
    payload: dict[str, Any], user: Any, *, keep_own: bool = False,
) -> None:
    """Remove the body's claim of the run's member, in place. H-337.

    🔴 **The session names the member, never the body.** The executor binds
    the memory id and the acting user of the gateway-calling tools from
    ``user_email`` or ``user_id`` (``executor._bind_run_identity``). So a
    body claim could rebind them to another member, in a solo chat too.
    ``_run_member`` lets the session win for billing only.

    A service caller has no person (``_session_member`` is None). Its claim
    is the only identity it has, so the claim stays.

    ``keep_own=True`` keeps a claim that names the session's member, in any
    letter case, under the same key. The session's own address replaces the
    body's text, so a padded or other-case copy never becomes the memory id
    or the instance key. The stream route removes each claim, because a room
    run keeps the ``room:`` id that the route sets. Fence:
    ``tests/unit/test_chat_payload_identity_claims.py``.
    """
    member = _session_member(user)
    if member is None:
        return
    for key in _IDENTITY_CLAIMS:
        if key not in payload:
            continue
        claim = str(payload.get(key) or "").strip()
        if keep_own and claim.lower() == member.lower():
            payload[key] = member
            continue
        payload.pop(key, None)


#: RSA-3 row H (task 4551). The answer of the two batch routes for a retired agent.
_AGENT_RETIRED = (
    "This assistant has retired. Send the request to the agent \"orchestrator\" (Mira)."
)


def _refuse_retired_agent(agent: str, user: UserContext) -> None:
    """RSA-3 row H. Refuse a batch run of a retired specialist with a 410.

    *agent* is the canonical name of :func:`_resolve_agent_for_run`. The refusal
    comes before the access check, so it writes no row. It names no agent. It tells
    that the caller's own org is on the flag and, for a request with no agent name,
    that the last run of that thread of the org was a retired one. It holds for a covered org too (§10.4, row H).
    The names are ``tool_packs.RETIRED_OWNERS``, and the switch is
    ``SPECIALISTS_RETIRED_ORGS``, read for the caller's own tenant and never for
    a request field (R5). With the flag empty, each run starts as before. The
    stream route is not here: an old chat of a specialist is row G, and RSA-4
    moves it. Fence: ``tests/unit/test_specialists_retired_callers.py``."""
    from acb_skills import tool_packs as tp

    if agent in tp.RETIRED_OWNERS and tp.specialists_retired_on(
        getattr(user, "organization_id", None)
    ):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=_AGENT_RETIRED)


@router.post("/run", response_model=AgentRunResponse)
async def run_agent_sync(
    req: AgentRunRequest,
    user: UserContext = Depends(get_current_user),
) -> AgentRunResponse:
    """Synchronously run a named agent and return the final state.

    Use this for interactive queries where the caller can wait.
    For long-running background tasks prefer ``POST /agent/run/async``.
    """
    from orchestrator.executor import AgentRunError, run_agent  # noqa: PLC0415

    agent = _resolve_agent_for_run(
        req.agent, req.thread_id,
        organization_id=getattr(user, "organization_id", None),
    )
    _refuse_retired_agent(agent, user)
    await assert_can_run_agent_in_session(user, agent, req.thread_id)
    # H-227 fix round 3: the room check of the stream route, and the new-chat
    # step before the run's first row.
    room = await _guard_run_thread(user, req.thread_id, agent)
    # H-201 part 3: the same live-run guard as the stream route. The thread id
    # is client input, and a run on it must not supersede another person's.
    if req.thread_id:
        await _refuse_if_another_run_is_active(
            req.thread_id, (getattr(user, "email", "") or "").strip(),
            organization_id=getattr(user, "organization_id", None),
        )
    # H-337: a claim that names another member goes. An API caller's own
    # claim stays, because this route sets no memory id of its own.
    _drop_identity_claims(req.payload, user, keep_own=True)
    _bind_room_memory(room, user, agent, req.thread_id)
    run_id = req.run_id or str(uuid.uuid4())

    try:
        final_state = await run_agent(
            agent,
            req.payload,
            run_id=run_id,
            thread_id=req.thread_id,
            model=req.model,
            # H-201 part 3: the caller's tenant, from the authenticated
            # identity. Without it the executor falls to _current_run_org(),
            # which reads _RUN_ORG[req.thread_id] first, and the thread id is
            # client input. So a live thread of another org lent its tenant.
            organization_id=getattr(user, "organization_id", None),
            session_user=_session_member(user),
        )
        return AgentRunResponse(
            run_id=run_id,
            agent=agent,
            status="completed",
            result=final_state.get("result"),
        )
    except AgentRunError as exc:
        from acb_llm.run_errors import OUT_OF_CREDITS, credits_refused
        from orchestrator.executor import AgentNotFound

        if isinstance(exc.original, AgentNotFound):
            # maf_coding_engine.md §15.4: a first-party-admin-only agent,
            # refused as absent.
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc.original),
            ) from exc
        return AgentRunResponse(
            run_id=run_id,
            agent=agent,
            status="failed",
            error=OUT_OF_CREDITS if credits_refused(exc) else str(exc.original),
            mutation_pr=exc.mutation_pr,
        )


@router.post("/run/async", status_code=status.HTTP_202_ACCEPTED)
async def run_agent_async(
    req: AgentRunRequest,
    background_tasks: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> dict[str, str]:
    """Enqueue an agent run and return ``run_id`` immediately (202 Accepted).

    The run executes as a FastAPI background task.  Poll
    ``GET /agent/run/{run_id}/status`` for progress.
    """
    from orchestrator.executor import run_agent  # noqa: PLC0415

    agent = _resolve_agent_for_run(
        req.agent, req.thread_id,
        organization_id=getattr(user, "organization_id", None),
    )
    _refuse_retired_agent(agent, user)
    await assert_can_run_agent_in_session(user, agent, req.thread_id)
    # H-227 fix round 3: the room check of the stream route, and the new-chat
    # step before the run's first row.
    room = await _guard_run_thread(user, req.thread_id, agent)
    # H-201 part 3: the same live-run guard as the stream route. The thread id
    # is client input, and a run on it must not supersede another person's.
    if req.thread_id:
        await _refuse_if_another_run_is_active(
            req.thread_id, (getattr(user, "email", "") or "").strip(),
            organization_id=getattr(user, "organization_id", None),
        )
    # H-337: the same rule as `run_agent_sync`.
    _drop_identity_claims(req.payload, user, keep_own=True)
    run_id = req.run_id or str(uuid.uuid4())

    async def _run() -> None:
        from acb_common.no_person import no_person_scope  # noqa: PLC0415

        try:
            # H-201 part 3: the caller's tenant, never the thread's (see
            # run_agent_sync).
            # MCP-NC1 review: the caller has the 202 and left, so no person
            # watches this run (AUTO-7a). The mark makes the MCP gate count
            # no member, so a write of an outside app is refused, never run
            # with no card, and no card waits for an answer.
            _bind_room_memory(room, user, agent, req.thread_id)
            with no_person_scope():
                await run_agent(agent, req.payload, run_id=run_id,
                                thread_id=req.thread_id, model=req.model,
                                organization_id=getattr(user, "organization_id", None),
                                session_user=_session_member(user))
        except Exception as exc:  # noqa: BLE001
            _log.error(
                "agent.async_run_error",
                run_id=run_id,
                agent=agent,
                error=str(exc),
            )

    background_tasks.add_task(_run)
    return {"run_id": run_id, "status": "queued", "agent": agent}


def _member_graph_session(user: UserContext) -> Any:
    """An ``acb_graph`` session bound to the caller's tenant. H-201.

    ``pending_commit`` and ``audit_event`` are FORCE RLS in production. An
    unbound read there finds no row, and an unbound write changes nothing. The
    tenant is ``user.organization_id``, which the server resolves from the
    authenticated identity, never from the request (R5). With no tenant
    ``tenant_session`` raises ``TenantUnbound``. Each route lets it through, so
    the app handler answers it, and nothing falls back to an unbound session.
    """
    from acb_graph import tenant_session  # noqa: PLC0415

    return tenant_session(getattr(user, "organization_id", None))


def _mutation_audit(user: UserContext, event: Any) -> None:
    """Record one mutation-queue decision in the reviewer's tenant (task 2221).

    The approve, reject and re-mutate rows name the reviewer, the agent, the
    commit and the PR. This stamps ``user.organization_id``, the tenant that
    ``get_current_user`` resolved from the identity and that
    ``_member_graph_session`` wrote the ``pending_commit`` row in. It never
    reads a request field (R5). With no org and ``ACB_GRAPH_TENANT_BIND`` on,
    ``refuse_tenantless`` skips the row, so it never lands under the operator
    org. Fence: ``tests/unit/test_mutation_queue_audit_org_r8.py`` (R8).
    """
    import acb_audit

    org = getattr(user, "organization_id", None)
    event.organization_id = str(org) if org else None
    if acb_audit.refuse_tenantless(event):
        return
    acb_audit.record(event)


@router.get("/run/{run_id}/status")
async def get_run_status(
    run_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Return the latest recorded status for a given run.

    Queries the audit_event table for agent_run_start / agent_run_complete events
    matching the run_id.  LangGraph PostgresSaver removed in WBS 0.7.
    """
    try:
        from sqlalchemy import text  # noqa: PLC0415

        with _member_graph_session(user) as sess:
            result = sess.execute(
                text(
                    "SELECT action, at FROM audit_event "
                    "WHERE payload->>'run_id' = :run_id "
                    "ORDER BY at DESC LIMIT 10"
                ),
                {"run_id": run_id},
            )
            events = [{"action": r.action, "at": str(r.at)} for r in result]

        if not events:
            return {"run_id": run_id, "status": "not_found"}
        actions = {e["action"] for e in events}
        if "agent_run_complete" in actions:
            status_str = "completed"
        elif "agent_run_error" in actions:
            status_str = "failed"
        else:
            status_str = "running"
        return {"run_id": run_id, "status": status_str, "events": events}
    except TenantUnbound:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/mutations", dependencies=_MUTATION_QUEUE_GATE)
async def list_mutations(
    limit: int = 50,
    user: UserContext = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Return recent self-mutation events for the Control Plane HITL queue.

    Returns a merged view of:
    - ``pending_commit`` rows (commit-gate flow, M2.7) with full status info
    - ``audit_event`` rows from legacy sandbox failures (for observability)

    Items are sorted newest-first.
    """
    try:
        from sqlalchemy import text  # noqa: PLC0415

        rows: list[dict[str, Any]] = []

        with _member_graph_session(user) as sess:
            # 1. Pending commits (primary HITL queue)
            pc_result = sess.execute(
                text(
                    "SELECT id, agent_name, run_id, commit_sha, commit_message, "
                    "       test_summary, status, reviewed_by, reviewed_at, created_at, "
                    "       mutation_mode, pr_url, target_path "
                    "FROM pending_commit "
                    "ORDER BY created_at DESC LIMIT :limit"
                ),
                {"limit": max(1, min(limit, 200))},
            )
            for r in pc_result:
                rows.append(
                    {
                        "type": "pending_commit",
                        "id": str(r.id),
                        "agent": r.agent_name,
                        "run_id": r.run_id,
                        "commit_sha": r.commit_sha,
                        "commit_message": r.commit_message,
                        "test_summary": r.test_summary,
                        "status": r.status,
                        "reviewed_by": r.reviewed_by,
                        "reviewed_at": str(r.reviewed_at) if r.reviewed_at else None,
                        "at": str(r.created_at),
                        # Native-MAF → monorepo PR fields (null for push-mode).
                        "mutation_mode": r.mutation_mode,
                        "pr_url": r.pr_url,
                        "target_path": r.target_path,
                        # approve / reject links for the Control Plane UI
                        "approve_url": f"/agent/mutations/pending/{r.id}/approve",
                        "reject_url": f"/agent/mutations/pending/{r.id}/reject",
                        "diff_url": f"/agent/mutations/pending/{r.id}/diff",
                    }
                )

            # 2. Legacy audit events (sandbox failures / older runs)
            ae_result = sess.execute(
                text(
                    "SELECT action, target, at, payload FROM audit_event "
                    "WHERE actor = 'system:mutation' "
                    "ORDER BY at DESC LIMIT :limit"
                ),
                {"limit": max(1, min(limit, 200))},
            )
            for r in ae_result:
                payload = r.payload if isinstance(r.payload, dict) else {}
                # Skip audit events that correspond to a pending_commit row
                # already in the list above (they share the run_id)
                rows.append(
                    {
                        "type": "audit_event",
                        "agent": str(r.target).removeprefix("agent:"),
                        "at": str(r.at),
                        "run_id": payload.get("run_id"),
                        "commit_sha": payload.get("commit_sha"),
                        "pending_commit_id": payload.get("pending_commit_id"),
                        "test_summary": payload.get("test_summary"),
                        "status": (
                            "commit_pending"
                            if r.action == "mutation_commit_pending"
                            else "commit_pending"
                            if r.action == "mutation_eval_failed"
                            else "failed"
                            if r.action == "mutation_sandbox_failed"
                            else "started"
                            if r.action == "mutation_start"
                            else r.action
                        ),
                    }
                )

        # Sort by timestamp descending (pending_commit.created_at, audit_event.at)
        rows.sort(key=lambda x: x.get("at", ""), reverse=True)
        return rows[:limit]
    except TenantUnbound:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Pending commit HITL endpoints (commit-gate flow — M2.7)
# ---------------------------------------------------------------------------# ---------------------------------------------------------------------------
# Pending commit HITL endpoints (commit-gate flow — M2.7)
# ---------------------------------------------------------------------------

@router.get("/mutations/pending", dependencies=_MUTATION_QUEUE_GATE)
async def list_pending_commits(
    limit: int = 50,
    user: UserContext = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Return pending commit rows for the inbox (unreviewed agent self-fixes)."""
    try:
        from sqlalchemy import text  # noqa: PLC0415

        with _member_graph_session(user) as sess:
            result = sess.execute(
                text(
                    "SELECT id, agent_name, run_id, commit_sha, commit_message, "
                    "       test_summary, status, reviewed_by, reviewed_at, created_at, "
                    "       mutation_mode, pr_url, target_path "
                    "FROM pending_commit "
                    "ORDER BY created_at DESC LIMIT :limit"
                ),
                {"limit": max(1, min(limit, 200))},
            )
            rows = []
            for r in result:
                rows.append(
                    {
                        "id": str(r.id),
                        "agent_name": r.agent_name,
                        "run_id": r.run_id,
                        "commit_sha": r.commit_sha,
                        "commit_message": r.commit_message,
                        "test_summary": r.test_summary,
                        "status": r.status,
                        "reviewed_by": r.reviewed_by,
                        "reviewed_at": str(r.reviewed_at) if r.reviewed_at else None,
                        "created_at": str(r.created_at),
                        "mutation_mode": r.mutation_mode,
                        "pr_url": r.pr_url,
                        "target_path": r.target_path,
                    }
                )
        return rows
    except TenantUnbound:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get(
    "/mutations/pending/{commit_id}/diff", dependencies=_MUTATION_QUEUE_GATE,
)
async def get_pending_commit_diff(
    commit_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Return the unified diff stored for a pending commit (for inline review)."""
    try:
        from sqlalchemy import text  # noqa: PLC0415

        with _member_graph_session(user) as sess:
            result = sess.execute(
                text(
                    "SELECT id, agent_name, commit_sha, commit_message, "
                    "       diff_text, test_summary, status FROM pending_commit "
                    "WHERE id = :id"
                ),
                {"id": commit_id},
            )
            row = result.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="pending commit not found")
        return {
            "id": str(row.id),
            "agent_name": row.agent_name,
            "commit_sha": row.commit_sha,
            "commit_message": row.commit_message,
            "diff_text": row.diff_text,
            "test_summary": row.test_summary,
            "status": row.status,
        }
    except (HTTPException, TenantUnbound):
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post(
    "/mutations/pending/{commit_id}/approve", status_code=200,
    dependencies=[Depends(require_internal_auth), *_MUTATION_QUEUE_GATE],
)
async def approve_pending_commit(
    commit_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Approve a pending commit: push it to origin/HEAD from the local clone.

    Pushes the commit that the mutation sandbox staged locally.  On success
    the row status is set to ``approved``.  Merge conflicts are resolved
    automatically by ``git push --force-with-lease`` from the authenticated
    clone (the sandbox always commits on top of the current HEAD; conflicts
    would only arise if another push landed between sandbox commit and approval,
    in which case we rebase and push).
    """
    import asyncio  # noqa: PLC0415

    from acb_audit import AuditEvent  # noqa: PLC0415

    try:
        from sqlalchemy import text  # noqa: PLC0415

        # Fetch the row
        with _member_graph_session(user) as sess:
            result = sess.execute(
                text(
                    "SELECT id, agent_name, run_id, local_clone_dir, commit_sha, "
                    "       commit_message, status FROM pending_commit WHERE id = :id"
                ),
                {"id": commit_id},
            )
            row = result.fetchone()

        if row is None:
            raise HTTPException(status_code=404, detail="pending commit not found")
        if row.status not in ("pending", "eval_failed"):
            raise HTTPException(
                status_code=409,
                detail=f"commit is already {row.status}",
            )

        commit_sha: str = row.commit_sha
        clone_dir: str = row.local_clone_dir

        # Verify the commit exists in the local clone before trying to push.
        verify = await asyncio.create_subprocess_exec(
            "git", "cat-file", "-t", commit_sha,
            cwd=clone_dir,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        await verify.communicate()
        if verify.returncode != 0:
            raise HTTPException(
                status_code=422,
                detail=f"commit {commit_sha[:8]} not found in local clone at {clone_dir}",
            )

        # Find the local branch that contains the commit and check it out.
        # This avoids a detached HEAD state which breaks `git push origin HEAD`.
        # Push only up to this specific commit (not the full branch tip) so that
        # approving an earlier commit in a chain doesn't push unapproved later ones.
        branch_proc = await asyncio.create_subprocess_exec(
            "git", "branch", "--contains", commit_sha, "--format=%(refname:short)",
            cwd=clone_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        branch_out, _ = await branch_proc.communicate()
        local_branch = branch_out.decode(errors="replace").strip().splitlines()[0].strip() if branch_out else "main"
        if not local_branch:
            local_branch = "main"
        await _git_exec(clone_dir, ["checkout", local_branch])

        # Detect local-only repos (no remote origin).  For these, approval
        # simply keeps the commit — there is no remote to push to.
        remote_proc = await asyncio.create_subprocess_exec(
            "git", "remote", "get-url", "origin",
            cwd=clone_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        await remote_proc.communicate()
        has_remote = remote_proc.returncode == 0

        reviewer = getattr(user, "sub", None) or getattr(user, "email", "unknown")
        new_sha: str | None = None
        if has_remote:
            # H-363: the push goes to the repo that the REGISTRY names for
            # this agent. The seam refuses a clone with no pin, so a clone
            # whose origin a run rewrote cannot take the operator's token.
            _pin_registry_clone(row.agent_name, clone_dir)
            # Push.  If the fast-forward fails, rebase and retry.
            push_ok, new_sha = await _git_push_with_rebase(clone_dir, commit_sha)
            if not push_ok:
                raise HTTPException(
                    status_code=500,
                    detail="git push failed after rebase — check gateway logs",
                )
            # If rebase changed the commit SHA, update it in the DB so the
            # row stays consistent (diff URL, cascade, and future audits
            # all reference this SHA).
            effective_sha = new_sha or commit_sha
            _log.info("mutation.commit_pushed",
                      agent=row.agent_name, commit_sha=effective_sha[:8])
        else:
            # No git remote — a NATIVE MAF agent. Instead of the old no-op
            # "kept local" (which the next deploy re-seed would clobber), open a
            # PR against the Metorite monorepo so the fix lands in the
            # agent's source (apps/agents/agent-<name>/) and becomes durable.
            from gateway.routes.monorepo_pr import (  # noqa: PLC0415
                MonorepoPRError,
                monorepo_pr_configured,
                open_monorepo_pr,
            )

            if monorepo_pr_configured():
                try:
                    pr = await open_monorepo_pr(
                        agent_name=row.agent_name,
                        clone_dir=clone_dir,
                        commit_sha=commit_sha,
                        commit_message=row.commit_message,
                    )
                except MonorepoPRError as pr_exc:
                    raise HTTPException(
                        status_code=502,
                        detail=f"Could not open monorepo PR: {pr_exc}",
                    ) from pr_exc

                # PR is open — mark the row and return. This path does NOT use
                # the git-push cascade below (there is no shared remote history
                # to walk); each approved native-MAF mutation is its own PR.
                with _member_graph_session(user) as sess:
                    sess.execute(
                        text(
                            "UPDATE pending_commit SET status = 'pr_open', "
                            "mutation_mode = 'monorepo_pr', pr_url = :pr_url, "
                            "target_path = :tp, reviewed_by = :by, reviewed_at = now() "
                            "WHERE id = :id"
                        ),
                        {
                            "pr_url": pr.pr_url,
                            "tp": pr.target_path,
                            "by": reviewer,
                            "id": commit_id,
                        },
                    )
                    sess.commit()
                _mutation_audit(
                    user,
                    AuditEvent(
                        actor=f"human:{reviewer}",
                        action="mutation_monorepo_pr_opened",
                        target=f"agent:{row.agent_name}",
                        payload={
                            "pending_commit_id": commit_id,
                            "commit_sha": commit_sha,
                            "pr_url": pr.pr_url,
                            "target_path": pr.target_path,
                        },
                    )
                )
                _log.info(
                    "mutation.monorepo_pr_opened",
                    agent=row.agent_name,
                    commit_sha=commit_sha[:8],
                    pr_url=pr.pr_url,
                )
                return {
                    "status": "pr_open",
                    "commit_sha": commit_sha,
                    "pr_url": pr.pr_url,
                    "target_path": pr.target_path,
                }

            # Monorepo-PR not configured — fall back to the legacy keep-local
            # behaviour (durable only while the volume survives).
            effective_sha = commit_sha
            _log.info(
                "mutation.commit_kept_local",
                agent=row.agent_name,
                commit_sha=effective_sha[:8],
                hint="Local-only repo, monorepo PR not configured. Commit kept.",
            )

        # (reviewer resolved above, before the push/PR fork.)
        with _member_graph_session(user) as sess:
            update_sql = (
                "UPDATE pending_commit "
                "SET status = 'approved', reviewed_by = :by, reviewed_at = now()"
            )
            params: dict = {"id": commit_id, "by": reviewer}
            if new_sha and new_sha != commit_sha:
                update_sql += ", commit_sha = :new_sha"
                params["new_sha"] = new_sha
            update_sql += " WHERE id = :id"
            sess.execute(text(update_sql), params)
            sess.commit()

        # ── Cascade: auto-approve any other pending commits for the same agent
        # that are ancestors of the approved commit.  These were all pushed to
        # the remote as part of the same push (git sends all commits between
        # origin/<branch> and HEAD in one push).
        cascade_ids: list[str] = []
        try:
            with _member_graph_session(user) as sess:
                others = sess.execute(
                    text(
                        "SELECT id, commit_sha FROM pending_commit "
                        "WHERE agent_name = :agent AND id != :id "
                        "AND status IN ('pending', 'eval_failed')"
                    ),
                    {"agent": row.agent_name, "id": commit_id},
                ).fetchall()

            for other in others:
                # is_ancestor returns 0 when other_sha IS an ancestor
                # of the effective (post-rebase) SHA
                anc_proc = await asyncio.create_subprocess_exec(
                    "git", "merge-base", "--is-ancestor",
                    other.commit_sha, effective_sha,
                    cwd=clone_dir,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                    env=child_env(),
                )
                await anc_proc.communicate()
                if anc_proc.returncode == 0:
                    cascade_ids.append(str(other.id))

            if cascade_ids:
                with _member_graph_session(user) as sess:
                    sess.execute(
                        text(
                            "UPDATE pending_commit "
                            "SET status = 'approved',"
                            " reviewed_by = :by, reviewed_at = now() "
                            "WHERE id = ANY(:ids)"
                        ),
                        {"by": f"cascade:{reviewer}", "ids": cascade_ids},
                    )
                    sess.commit()
                _log.info(
                    "mutation.cascade_approved",
                    agent=row.agent_name,
                    approved_sha=effective_sha,
                    cascade_count=len(cascade_ids),
                )
        except Exception as _cascade_exc:  # noqa: BLE001
            # Non-fatal — the primary commit is already approved
            _log.warning("mutation.cascade_failed", error=str(_cascade_exc))

        _mutation_audit(
            user,
            AuditEvent(
                actor=f"human:{reviewer}",
                action="mutation_commit_approved",
                target=f"agent:{row.agent_name}",
                payload={
                    "pending_commit_id": commit_id,
                    "commit_sha": effective_sha,
                    "run_id": row.run_id,
                },
            )
        )
        _log.info(
            "mutation.commit_approved",
            agent=row.agent_name,
            commit_sha=effective_sha,
            reviewer=reviewer,
            cascade=len(cascade_ids),
        )
        return {
            "status": "approved",
            "commit_sha": effective_sha,
            "cascade_approved": len(cascade_ids),
        }

    except (HTTPException, TenantUnbound):
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post(
    "/mutations/pending/{commit_id}/reject", status_code=200,
    dependencies=[Depends(require_internal_auth), *_MUTATION_QUEUE_GATE],
)
async def reject_pending_commit(
    commit_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Reject a pending commit: drop it from the local clone with git reset HEAD~1.

    The commit is undone locally so the clone is clean for the next mutation
    attempt.  The row status is set to ``rejected``.
    """
    import asyncio  # noqa: PLC0415

    from acb_audit import AuditEvent  # noqa: PLC0415

    try:
        from sqlalchemy import text  # noqa: PLC0415

        with _member_graph_session(user) as sess:
            result = sess.execute(
                text(
                    "SELECT id, agent_name, run_id, local_clone_dir, commit_sha, status "
                    "FROM pending_commit WHERE id = :id"
                ),
                {"id": commit_id},
            )
            row = result.fetchone()

        if row is None:
            raise HTTPException(status_code=404, detail="pending commit not found")
        if row.status not in ("pending", "eval_failed"):
            raise HTTPException(status_code=409, detail=f"commit is already {row.status}")

        clone_dir: str = row.local_clone_dir
        commit_sha: str = row.commit_sha

        # Reset HEAD~1 only if HEAD is still the mutation commit (safety check)
        head_proc = await asyncio.create_subprocess_exec(
            "git", "rev-parse", "HEAD",
            cwd=clone_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        head_out, _ = await head_proc.communicate()
        head_sha = head_out.decode().strip()
        if head_sha == commit_sha:
            await _git_exec(clone_dir, ["reset", "HEAD~1", "--mixed"])

        reviewer = getattr(user, "sub", None) or getattr(user, "email", "unknown")
        with _member_graph_session(user) as sess:
            sess.execute(
                text(
                    "UPDATE pending_commit "
                    "SET status = 'rejected', reviewed_by = :by, reviewed_at = now() "
                    "WHERE id = :id"
                ),
                {"id": commit_id, "by": reviewer},
            )
            sess.commit()

        _mutation_audit(
            user,
            AuditEvent(
                actor=f"human:{reviewer}",
                action="mutation_commit_rejected",
                target=f"agent:{row.agent_name}",
                payload={
                    "pending_commit_id": commit_id,
                    "commit_sha": commit_sha,
                    "run_id": row.run_id,
                },
            )
        )
        _log.info(
            "mutation.commit_rejected",
            agent=row.agent_name,
            commit_sha=commit_sha,
            reviewer=reviewer,
        )
        return {"status": "rejected", "commit_sha": commit_sha}

    except (HTTPException, TenantUnbound):
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post(
    "/mutations/pending/{commit_id}/remutate", status_code=200,
    dependencies=[Depends(require_internal_auth), *_MUTATION_QUEUE_GATE],
)
async def remutate_pending_commit(
    commit_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Re-mutate an eval_failed commit: reset the local clone and clear the row.

    This is the "try again" action for commits where tests failed.  It:
    1. Resets the local clone with ``git reset HEAD~1 --mixed`` so the
       working tree is clean for a fresh mutation attempt.
    2. Marks the row as ``rejected`` (with reviewed_by = 'system:remutate').

    The next time the same agent fails at runtime a new mutation will be
    triggered automatically (max_mutation_attempts = 1 per *run*, so a fresh
    run resets the counter).  To manually trigger, re-run the agent from chat.
    """
    import asyncio  # noqa: PLC0415

    from acb_audit import AuditEvent  # noqa: PLC0415

    try:
        from sqlalchemy import text  # noqa: PLC0415

        with _member_graph_session(user) as sess:
            result = sess.execute(
                text(
                    "SELECT id, agent_name, run_id, local_clone_dir, commit_sha, status "
                    "FROM pending_commit WHERE id = :id"
                ),
                {"id": commit_id},
            )
            row = result.fetchone()

        if row is None:
            raise HTTPException(status_code=404, detail="pending commit not found")
        if row.status not in ("eval_failed", "pending"):
            raise HTTPException(status_code=409, detail=f"commit is already {row.status}")

        clone_dir: str = row.local_clone_dir
        commit_sha: str = row.commit_sha

        # Only reset if HEAD is still the mutation commit (safety check)
        head_proc = await asyncio.create_subprocess_exec(
            "git", "rev-parse", "HEAD",
            cwd=clone_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        head_out, _ = await head_proc.communicate()
        head_sha = head_out.decode().strip()
        if head_sha == commit_sha:
            await _git_exec(clone_dir, ["reset", "HEAD~1", "--mixed"])

        reviewer = getattr(user, "sub", None) or getattr(user, "email", "unknown")
        with _member_graph_session(user) as sess:
            sess.execute(
                text(
                    "UPDATE pending_commit "
                    "SET status = 'rejected', reviewed_by = 'system:remutate', reviewed_at = now() "
                    "WHERE id = :id"
                ),
                {"id": commit_id},
            )
            sess.commit()

        _mutation_audit(
            user,
            AuditEvent(
                actor=f"human:{reviewer}",
                action="mutation_commit_remutate_requested",
                target=f"agent:{row.agent_name}",
                payload={
                    "pending_commit_id": commit_id,
                    "commit_sha": commit_sha,
                    "run_id": row.run_id,
                },
            )
        )
        _log.info(
            "mutation.remutate_requested",
            agent=row.agent_name,
            commit_sha=commit_sha,
            by=reviewer,
        )
        return {
            "status": "reset",
            "commit_sha": commit_sha,
            "message": (
                "Commit cleared from local clone. "
                "Trigger a fresh agent run to attempt a new fix."
            ),
        }

    except (HTTPException, TenantUnbound):
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.delete(
    "/mutations/pending/{commit_id}", status_code=200,
    dependencies=[Depends(require_internal_auth), *_MUTATION_QUEUE_GATE],
)
async def delete_pending_commit(
    commit_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Delete a pending_commit row regardless of status.

    Used by the UI X button to clear any commit entry (pending, approved,
    rejected, failed) from the agent card view.
    """
    try:
        from sqlalchemy import text  # noqa: PLC0415

        reviewer = getattr(user, "sub", None) or getattr(user, "email", "unknown")
        with _member_graph_session(user) as sess:
            result = sess.execute(
                text("DELETE FROM pending_commit WHERE id = :id"),
                {"id": commit_id},
            )
            deleted = result.rowcount
            sess.commit()

        _log.info("mutation.commit_deleted", commit_id=commit_id, rows=deleted, by=reviewer)
        if deleted:
            # The row is gone, so the audit line is the only record that it
            # existed and of who removed it.
            from acb_audit import AuditEvent, record  # noqa: PLC0415

            record(
                AuditEvent(
                    actor=f"human:{reviewer}",
                    action="mutation_commit_deleted",
                    target=f"pending_commit:{commit_id}",
                    payload={"pending_commit_id": commit_id, "rows_deleted": deleted},
                    organization_id=user.organization_id,
                )
            )
        return {"deleted": commit_id, "rows_deleted": deleted}

    except TenantUnbound:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.delete(
    "/mutations/audit/{run_id}", status_code=200,
    dependencies=[Depends(require_internal_auth), *_MUTATION_QUEUE_GATE],
)
async def dismiss_mutation_event(
    run_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Remove failed mutation audit_event rows for a given run_id from the inbox.

    Only affects rows where actor = 'system:mutation' so human-created audit
    records are never touched.  Non-fatal if run_id not found.
    """
    try:
        from sqlalchemy import text  # noqa: PLC0415

        reviewer = getattr(user, "sub", None) or getattr(user, "email", "unknown")
        with _member_graph_session(user) as sess:
            result = sess.execute(
                text(
                    "DELETE FROM audit_event "
                    "WHERE actor = 'system:mutation' "
                    "AND payload->>'run_id' = :run_id"
                ),
                {"run_id": run_id},
            )
            deleted = result.rowcount
            sess.commit()

        _log.info("mutation.audit_dismissed", run_id=run_id, rows=deleted, by=reviewer)
        if deleted:
            # This route deletes audit rows. A human actor writes this one, so
            # the route never matches it and a later dismiss cannot erase it.
            from acb_audit import AuditEvent, record  # noqa: PLC0415

            record(
                AuditEvent(
                    actor=f"human:{reviewer}",
                    action="mutation_audit_dismissed",
                    target=f"run:{run_id}",
                    payload={"run_id": run_id, "rows_deleted": deleted},
                    organization_id=user.organization_id,
                )
            )
        return {"dismissed": run_id, "rows_deleted": deleted}

    except TenantUnbound:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Git helpers for the approve endpoint
# ---------------------------------------------------------------------------

def _pin_registry_clone(agent_name: str | None, clone_dir: str | Path) -> bool:
    """Pin *clone_dir* to the repo that the registry names for *agent_name* (H-363).

    The seam pushes only to a pinned repo, and reads an unpinned clone with
    no credential, because a run can rewrite the clone's ``origin``. After a
    gateway restart no clone is pinned until its agent loads, so each route
    that fetches or pushes pins the clone first, from the REGISTRY. An agent
    with no registry entry, or a ``local_path`` agent with no repo, gets no
    pin, so it gets no credential. True when it pinned.
    """
    from acb_common import git_credentials as git_auth  # noqa: PLC0415

    if not agent_name:
        return False
    try:
        entries = _load_dynamic_agents() + list(_AGENT_REGISTRY)
    except Exception:  # noqa: BLE001
        entries = list(_AGENT_REGISTRY)
    entry = next((e for e in entries if e.get("name") == agent_name), None)
    if entry is None or (entry.get("local_path") and not entry.get("repo_name")):
        return False
    from acb_skills.loader import agent_remote  # noqa: PLC0415

    remote = agent_remote(agent_name, entry.get("repo_name"))
    if remote is None:
        return False
    git_auth.pin_remote(clone_dir, remote)
    return True


async def _git_behind_count(clone_dir: str) -> int:
    """Return how many commits the local clone is behind origin/HEAD.

    Runs ``git fetch`` first (5 s timeout) to get the latest remote state,
    then ``git rev-list --count HEAD..origin/HEAD``.

    Returns 0 on any error (clone missing, no remote, fetch timeout, etc.)
    so the UI never breaks on a stale count.
    """
    import asyncio  # noqa: PLC0415

    # Quick check: does this clone even have a remote?
    rc = await _git_exec(clone_dir, ["remote", "get-url", "origin"])
    if rc != 0:
        return 0

    # Fetch latest (short timeout — non-blocking for the UI). H-363: through
    # the credential seam, so the clone never holds the read credential.
    try:
        from acb_common import git_credentials as git_auth  # noqa: PLC0415

        fetched = await asyncio.wait_for(
            asyncio.to_thread(functools.partial(git_auth.fetch, clone_dir, timeout=5)),
            timeout=8,
        )
        if not fetched.ok:
            return 0
    except (TimeoutError, Exception):
        return 0  # fetch timed out — return 0, don't block the response

    # Count commits we're behind
    try:
        proc = await asyncio.create_subprocess_exec(
            "git", "rev-list", "--count", "HEAD..origin/HEAD",
            cwd=clone_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        if proc.returncode == 0:
            return int(out.decode(errors="replace").strip() or "0")
    except (ValueError, TimeoutError, Exception):
        pass

    return 0


async def _git_exec(cwd: str, args: list[str]) -> int:
    """Run a git command, return the return code."""
    import asyncio  # noqa: PLC0415

    proc = await asyncio.create_subprocess_exec(
        "git", *args,
        cwd=cwd,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
        env=child_env(),
    )
    await proc.communicate()
    return proc.returncode


async def _git_push_with_rebase(
    clone_dir: str, commit_sha: str | None = None,
) -> tuple[bool, str | None]:
    """Push a specific commit (or HEAD) to the remote default branch.

    ``commit_sha``: if given, push exactly this commit — not the full branch
    tip.  This ensures approving commit A in a chain A→B→C only pushes A,
    not B or C (which may not yet be approved).  When approving the tip commit
    all ancestors are pushed automatically by git.

    Returns ``(success, new_commit_sha)``.  ``new_commit_sha`` is the HEAD SHA
    after rebase (may differ from the input if rebase was needed).  Callers
    MUST update ``pending_commit.commit_sha`` when this changes.
    """
    import asyncio  # noqa: PLC0415

    # H-363: every network step goes through the credential seam. The clone
    # holds no token. The push credential reaches ONE git process, in a
    # gateway temp dir, and only here: the caller is the approve route, which
    # ``_require_mutation_reviewer`` gates. ``--no-verify`` is in the seam,
    # because the pre-push hook blocks agent pushes.
    from acb_common import git_credentials as git_auth  # noqa: PLC0415

    # Discover the remote's default branch (the remote HEAD).  Falls back to
    # "master", as before.
    remote_branch = "master"
    try:
        found = await asyncio.wait_for(
            asyncio.to_thread(git_auth.remote_default_branch, clone_dir), timeout=20,
        )
        if found:
            remote_branch = found
    except Exception:  # noqa: BLE001
        pass

    async def _push(src: str) -> git_auth.GitResult:
        return await asyncio.wait_for(
            asyncio.to_thread(functools.partial(
                git_auth.push, clone_dir, src=src, branch=remote_branch,
                credential=git_auth.push_token(),
            )),
            timeout=90,
        )

    # Push <commit_sha> (or HEAD if no specific sha given) — fast-forward.
    pushed = await _push(commit_sha if commit_sha else "HEAD")
    if pushed.ok:
        return True, commit_sha  # SHA unchanged on clean fast-forward

    _log.warning(
        "mutation.push_rejected",
        remote_branch=remote_branch, reason=pushed.stderr[:300],
    )

    # Fetch + rebase on top of the remote branch, then retry.
    fetched = await asyncio.to_thread(git_auth.fetch, clone_dir)
    if not fetched.ok:
        return False, None

    # ── Stash uncommitted changes so rebase has a clean tree ──────────
    # Agent runs often leave modified files (memory DBs, outputs, etc.)
    # that block git rebase.  Stash them, rebase, then pop.
    stash_rc = await _git_exec(clone_dir, [
        "stash", "--include-untracked",
        "-m", "metorite-approve-auto-stash",
    ])
    stashed = stash_rc == 0

    rebase_ok = False
    try:
        rebase_proc = await asyncio.create_subprocess_exec(
            "git", "rebase", f"origin/{remote_branch}",
            cwd=clone_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=child_env(extra={"GIT_SEQUENCE_EDITOR": "true"}),
        )
        _, rebase_err = await asyncio.wait_for(
            rebase_proc.communicate(), timeout=60,
        )
        if rebase_proc.returncode == 0:
            rebase_ok = True
        else:
            # Rebase hit merge conflicts — auto-resolve with ours
            _log.warning(
                "mutation.rebase_conflict",
                hint="auto-resolving with checkout --ours",
                stderr=rebase_err.decode(errors="replace")[:200],
            )
            await _git_exec(clone_dir, ["checkout", "--ours", "."])
            await _git_exec(clone_dir, ["add", "-A"])
            rc2 = await _git_exec(
                clone_dir, ["rebase", "--continue"],
            )
            if rc2 == 0:
                rebase_ok = True
            else:
                # Rebase is broken — abort and let the caller handle
                await _git_exec(clone_dir, ["rebase", "--abort"])
                _log.error(
                    "mutation.rebase_failed",
                    hint="Could not rebase even after conflict resolution.",
                )
    finally:
        # Pop the stash regardless of rebase outcome
        if stashed:
            await _git_exec(clone_dir, ["stash", "pop"])

    if not rebase_ok:
        return False, None

    # After rebase the SHA of our commit changes — read the new HEAD SHA
    # so the caller can update the pending_commit row.
    new_sha: str | None = None
    try:
        sha_proc = await asyncio.create_subprocess_exec(
            "git", "rev-parse", "HEAD",
            cwd=clone_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        sha_out, _ = await asyncio.wait_for(sha_proc.communicate(), timeout=10)
        if sha_proc.returncode == 0:
            new_sha = sha_out.decode(errors="replace").strip()
            _log.info(
                "mutation.rebase_new_sha",
                old_sha=(commit_sha or "HEAD")[:8],
                new_sha=new_sha[:8],
            )
    except Exception:  # noqa: BLE001
        pass

    # Push the new HEAD (which includes our rebased commit)
    retried = await _push(new_sha if new_sha else "HEAD")
    success = retried.ok
    return success, new_sha if success else None


_SIGNATURE_HEADER = "X-CC-Signature"
#: The time of the sender, in whole seconds since 1970. The signature covers it.
_TIMESTAMP_HEADER = "X-CC-Timestamp"
#: How far the time of a webhook may be from ours, in seconds.
_WEBHOOK_WINDOW_S = 300
#: The Redis namespace of the signatures that a webhook used.
_WEBHOOK_USED = "agent-webhook"
#: How long the claim of a signature may wait for Redis, in seconds.
_WEBHOOK_CLAIM_S = 3.0


def _webhook_secret(source: str) -> str:
    """Shared secret for signing ``/agent/webhook/{source}``.

    Per-source (``AGENT_WEBHOOK_SECRET_<SOURCE>``) wins over the global
    ``AGENT_WEBHOOK_SECRET``, so one leaked integration does not authorise
    every agent on the platform.
    """
    slug = "".join(c if c.isalnum() else "_" for c in source).upper()
    return (
        os.environ.get(f"AGENT_WEBHOOK_SECRET_{slug}", "").strip()
        or os.environ.get("AGENT_WEBHOOK_SECRET", "").strip()
    )


def verify_webhook_signature(
    source: str, body: bytes, presented: str | None, sent_at: str | None,
) -> str:
    """HMAC-SHA256 over ``<time>.<raw body>``, or raise. Gives back the signature.

    The time is in :data:`_TIMESTAMP_HEADER`, and it may be
    :data:`_WEBHOOK_WINDOW_S` from ours (task 7476). So a request that somebody
    captured works for some minutes only, and :func:`_claim_webhook` refuses it
    in those minutes.

    Unlike the bridge/bot-token checks elsewhere in the gateway, this one
    **fails closed when unconfigured**. Those endpoints receive data; this one
    *starts an agent run* — arbitrary tool use against real systems — and it is
    reachable from the internet through Caddy. An unconfigured deployment
    should not have that endpoint open, so a missing secret is a 503 naming
    the fix rather than an implicit allow.

    Safe to make strict: the audit found nothing calls this path today
    (`FOUNDATION_AUDIT_REPORT.md` — the provider receivers live in
    `ingestion/sources/*/webhook.py` and dispatch no agents), so there is no
    working sender to break.
    """
    secret = _webhook_secret(source)
    if not secret:
        raise HTTPException(
            status_code=503,
            detail=(
                "Agent webhooks are not configured. Set AGENT_WEBHOOK_SECRET "
                f"(or AGENT_WEBHOOK_SECRET_{source.upper()}). Send the time in "
                f"{_TIMESTAMP_HEADER}, and the HMAC-SHA256 of '<time>.<body>' "
                f"in {_SIGNATURE_HEADER}."
            ),
        )

    supplied = (presented or "").strip()
    if supplied.startswith("sha256="):
        supplied = supplied[len("sha256="):]
    stamp = (sent_at or "").strip()
    signed = stamp.encode() + b"." + body
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), supplied.encode()):
        raise HTTPException(status_code=401, detail="Invalid webhook signature.")
    if not re.fullmatch(r"[0-9]{1,12}", stamp) or (
        abs(time.time() - int(stamp)) > _WEBHOOK_WINDOW_S
    ):
        raise HTTPException(
            status_code=401,
            detail=f"{_TIMESTAMP_HEADER} must be the time now, in seconds since 1970.",
        )
    return expected


async def _claim_webhook(organization_id: str, signature: str) -> None:
    """Use *signature* once, or raise: 409 the second time, 503 with no Redis.

    Redis is down, or it does not answer -> no run starts (fail closed), as for
    the nonce of an agent write. The key lives longer than the window of the
    time. ⚠️ One signature starts an event at most once, and a fault after the
    claim uses it up. The sender then signs the event again with a new time, so
    an event whose answer got lost can start twice."""
    import asyncio

    from acb_common import tenant_redis

    try:
        async with asyncio.timeout(_WEBHOOK_CLAIM_S):
            with tenant_redis.organization_scope(organization_id):
                fresh = await tenant_redis.get_tenant_redis().set(
                    tenant_redis.key(_WEBHOOK_USED, signature), "1",
                    nx=True, ex=2 * _WEBHOOK_WINDOW_S + 60,
                )
    except tenant_redis.OUTAGE_ERRORS as exc:
        _log.warning("webhook.claim_failed", error=type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Webhooks are not available now. Sign the event again later, with a new time.",
            headers={"Retry-After": "2"},
        ) from None
    if not fresh:
        raise HTTPException(
            status_code=409,
            detail="This webhook was used already. Sign each event again with a new time.",
        )


def _webhook_run_payload(
    source: str, event_type: str, payload: dict[str, Any],
) -> dict[str, Any]:
    """The run payload of a signed webhook. A webhook run has no member. H-165.

    🔴 The HMAC proves the sender holds the shared secret. It does not prove
    a person. The executor binds the run's member from ``user_email`` or
    ``user_id``, so the sender's claim of one would name the member without
    proof. The trust level of a webhook run is memberless (H-152).

    ⚠️ So the words of the sender stand under ONE key, ``event_data``, which the
    executor reads only as the text of the event (task 7476). Never spread them:
    the executor also reads ``system_context``, ``memory_context``, ``messages``,
    ``mode`` and more from this level. Fence:
    ``tests/unit/test_webhook_run_memberless.py``.
    """
    return {"source": source, "event_type": event_type, "event_data": payload}


@router.post("/webhook/{source}", status_code=status.HTTP_202_ACCEPTED)
async def receive_webhook(
    source: str,
    event: WebhookEvent,
    background_tasks: BackgroundTasks,
    request: Request,
    x_cc_signature: str | None = Header(default=None, alias=_SIGNATURE_HEADER),
    x_cc_timestamp: str | None = Header(default=None, alias=_TIMESTAMP_HEADER),
) -> dict[str, Any]:
    """Receive a signed webhook from an external source and route it to an agent.

    **Authenticated by HMAC signature** (BO-2 residual #3). This endpoint
    dispatches an agent run, so leaving it open made it a fourth run path that
    bypassed ``assert_can_run_agent`` entirely — anyone who could reach the
    gateway could trigger any agent with any payload.

    A valid signature IS the authorization here: it proves the platform's own
    secret produced the request, which is the same trust level as the internal
    service token. There is no member to resolve, so no per-agent check
    applies — which is exactly why the signature has to be mandatory. One
    signature starts the work of one event, once (:func:`_claim_webhook`).

    Routing logic:
    1. Look up (source, event_type) in ``_WEBHOOK_ROUTES`` for static MAF agents.
    2. If not found there, scan the dynamic agent registry for a route with
       a matching ``webhook_routes`` entry.
    3. Dispatch to the MAF executor (the sole agent execution runtime; the
       Copilot SDK is used only for self-mutation containers).

    **The organization of the run** (task 6833). Both routing tables belong to
    the deployment, so the run is of the one org that owns ``agents.json``
    (:func:`_agents_file_org`). With no such org, no agent starts. The org
    never comes from the event (R5), because the signature proves a shared
    secret and not a tenant.
    """
    signature = verify_webhook_signature(
        source, await request.body(), x_cc_signature, x_cc_timestamp)
    # One secret can serve several sources, so the signed body names its own.
    if event.source != source:
        raise HTTPException(
            status_code=400, detail="The source of the event is not the source of the address.")
    org = _agents_file_org()
    # With neither of the two, no agent and no workflow can start.
    if claim_org := org or current_tenant():
        await _claim_webhook(claim_org, signature)

    agent_name: str | None = _WEBHOOK_ROUTES.get((source, event.event_type))
    agent_runtime = "maf"  # default for static routes — MAF executor (WBS 0.7)

    # If the static table had no match, check dynamic agents for a webhook route
    if not agent_name:
        for dyn in _load_dynamic_agents():
            for route in dyn.get("webhook_routes", []):
                if route.get("source") == source and route.get("event_type") == event.event_type:
                    agent_name = dyn["name"]
                    agent_runtime = dyn.get("agent_runtime", "maf")
                    break
            if agent_name:
                break

    # Workflows can bind to the same (source, event_type) events (workflow
    # event triggers — routes/workflows/triggers.py). Dispatch is best-effort
    # and independent of agent routing: the same event may fan out to both.
    workflow_runs: list[dict[str, str]] = []
    try:
        from gateway.routes.workflows.triggers import dispatch_event  # noqa: PLC0415

        workflow_runs = await dispatch_event(source, event.event_type, event.payload)
    except Exception as exc:  # noqa: BLE001
        _log.warning("webhook.workflow_dispatch_failed", error=str(exc)[:160])

    if not agent_name:
        if workflow_runs:
            _log.info(
                "webhook.workflow_routed",
                source=source,
                event_type=event.event_type,
                runs=len(workflow_runs),
            )
            return {
                "status": "workflow_routed",
                "source": source,
                "event_type": event.event_type,
                "workflow_runs": workflow_runs,
            }
        _log.warning(
            "webhook.no_route",
            source=source,
            event_type=event.event_type,
        )
        return {
            "status": "no_route",
            "source": source,
            "event_type": event.event_type,
            "known_routes": [f"{s}/{et}" for s, et in _WEBHOOK_ROUTES],
        }

    if org is None:
        _log.warning(
            "webhook.no_organization",
            source=source,
            event_type=event.event_type,
            agent=agent_name,
        )
        return {
            "status": "no_organization",
            "source": source,
            "event_type": event.event_type,
            "workflow_runs": workflow_runs,
        }

    run_id = str(uuid.uuid4())

    # MAF is the sole agent execution runtime (Copilot SDK is mutation-only).
    from orchestrator.executor import run_agent  # noqa: PLC0415

    async def _run() -> None:
        try:
            await run_agent(
                agent_name,
                _webhook_run_payload(source, event.event_type, event.payload),
                run_id=run_id,
                organization_id=org,
            )
        except Exception as exc:  # noqa: BLE001
            _log.error(
                "webhook.agent_error",
                run_id=run_id,
                agent=agent_name,
                error=str(exc),
            )

    background_tasks.add_task(_run)
    _log.info(
        "webhook.routed",
        source=source,
        event_type=event.event_type,
        agent=agent_name,
        run_id=run_id,
    )

    return {
        "status": "queued",
        "run_id": run_id,
        "agent": agent_name,
        "runtime": agent_runtime,
        "workflow_runs": workflow_runs,
    }
