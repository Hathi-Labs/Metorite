"""Steer — fold a second message into a live run instead of destroying it.

Spec: ``docs/multiplayer/README.md`` §3.3 (the destructive race), §4.6 (steer is
"a new applier, not new infrastructure" on the existing ``cc:control:`` bus),
§5.2 (the correctness fix), and
``project-docs/specs/multiplayer_prior_art_qm_2026-08.md`` §QM-1 (the
external reference design this mirrors in shape, not in code).

The problem this solves, restated from §3.3: a second ``POST /agent/run/stream``
for a thread that is already running cancels the first run *and deletes its
Redis transcript*. Correct when you supersede your own run (retry, Quick
action); catastrophic the moment two people share a thread. The 409 the gateway
returns today makes that safe but useless — Bob is told "no" and his sentence
goes nowhere.

Steering makes the second message *land*. Four things have to be true for that
to be more than a slogan, and each is a separate mechanism below:

1. **The decision is a pure function.** :func:`route_turn` has no I/O, so the
   four outcomes are testable without a Redis, a run, or a model.
2. **The signal is durable before it is dispatched.** :func:`send_steer` writes
   to ``cc:<org>:steer:{thread_id}`` *first* and dispatches second. A steer aimed at a
   run that died mid-send is therefore still on disk, and the next run to start
   on that thread replays it (:func:`take_pending_steers`). Losing a person's
   sentence to a race is the failure this ordering exists to prevent.
3. **The second caller stands down.** Only one surface may deliver the answer.
   The route returns ``202 {"steered": true}`` and starts no run, so the reply
   is posted once — by the turn that was already running. Delivering from both
   sides is how one answer gets posted twice (§QM-1).
4. **The floor cannot move under a running turn.** A steer is admitted only from
   a principal already inside the run's authority floor — see
   :func:`is_inside_run_floor`.

What this module deliberately does NOT contain: floor-control modes, batons,
turn queues, tenure windows. Those stay unscheduled pending the owner's
re-decision now that steer exists (§QM-1's recommendation: *build steer first,
then re-evaluate whether five floor modes still earn their place*).
"""
from __future__ import annotations

import contextlib
import itertools
import json
import re
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from acb_common import get_logger
from acb_common.tenant_redis import get_tenant_redis, key, organization_scope
from agent_framework import ChatMiddleware, ContextProvider

_log = get_logger("orchestrator.steer")

#: Pending steer signals for a thread. A LIST, not a stream: the only two
#: operations are "append one" and "take all", and the durability window is a
#: run boundary, not a replay window. The key is ``cc:<org>:steer:<thread>``,
#: built by the tenant wrapper (task 4348, MT-1e slice 2a).
STEER_NAMESPACE = "steer"

#: Long enough to survive a worker restart and a fresh run starting, short
#: enough that a steer nobody ever ran does not resurface hours later attached
#: to a conversation that has moved on.
STEER_TTL_SECONDS = 1800

#: A guard against one participant filling a run's context with guidance.
#: §5.3's "steer rate" dial, enforced as a cap on the buffer rather than a
#: per-person timer — the context window is the scarce resource, not the clock.
MAX_PENDING_STEERS = 20


# ---------------------------------------------------------------------------
# 1. The routing decision — a pure function
# ---------------------------------------------------------------------------

class Route(str, Enum):
    """What to do with a message that arrived for a thread.

    Mirrors the shape of qm's ``wake.ts`` routing (an external MIT reference —
    the shape is borrowed, the code is ours).
    """

    DROP = "drop"
    """The agent's own message, or nothing to say. Never wakes anything."""

    ENGAGE = "engage"
    """Nothing is running (or the running thing is a cron): start a new run."""

    ABORT = "abort"
    """A bare stop. Cancel the run rather than talking to it."""

    STEER = "steer"
    """Fold this into the turn that is already running."""


#: A message is a stop ONLY when stopping is the whole of it. "stop the staging
#: deploy" is guidance and must steer — reading it as an abort would cancel a
#: 40-minute run because someone used the word "stop" in a sentence. The set is
#: deliberately short and exact for that reason.
_BARE_STOPS: frozenset[str] = frozenset({
    "stop", "halt", "cancel", "abort", "quit", "wait",
    "stop it", "stop please", "please stop", "stop now",
    "never mind", "nevermind", "cancel that", "abort it",
})

#: Stripped before matching so "Stop!" and "stop." are the same word.
_STOP_TRIM = " \t\r\n.!?,;:'\"“”‘’"


def is_bare_stop(text: str) -> bool:
    """True when *text* means "stop" and nothing else."""
    return (text or "").strip().strip(_STOP_TRIM).strip().lower() in _BARE_STOPS


@dataclass(frozen=True, slots=True)
class TurnDecision:
    """The routing answer plus why, so a refusal can explain itself."""

    route: Route
    reason: str

    @property
    def steered(self) -> bool:
        return self.route is Route.STEER


def route_turn(
    *,
    author_kind: str,
    text: str,
    run_active: bool,
    target_run_kind: str = "human",
) -> TurnDecision:
    """Decide what a newly-arrived message should do to a thread. Pure.

    Args:
        author_kind:     ``"human"`` or ``"agent"``. An agent's own output must
                         never re-enter as a turn — that is a loop, not a
                         conversation.
        text:            What was said.
        run_active:      Is a run in flight on this thread right now.
        target_run_kind: ``"human"`` or ``"automation"``. A cron turn is not a
                         conversation anyone is standing in, so a person talking
                         during one gets their own run rather than being folded
                         into a schedule they did not start.

    The order of the checks is the contract:

    * **drop** beats everything — the agent's own message is never a turn.
    * **engage** when nothing is running; there is no run to steer.
    * **abort** beats the automation carve-out on purpose: "stop" during a cron
      is a person stopping the cron, which is exactly what they meant.
    * **automation** carve-out beats steer.
    * otherwise **steer**.
    """
    if (author_kind or "").strip().lower() != "human":
        return TurnDecision(Route.DROP, "not_a_human_turn")
    if not (text or "").strip():
        return TurnDecision(Route.DROP, "empty_message")
    if not run_active:
        return TurnDecision(Route.ENGAGE, "no_run_in_flight")
    if is_bare_stop(text):
        return TurnDecision(Route.ABORT, "bare_stop")
    if (target_run_kind or "human").strip().lower() == "automation":
        # §QM-1's one carve-out. Steering a cron would make a scheduled run
        # answer a person's question and file the result as the schedule's
        # output — two different turns wearing one run's identity.
        return TurnDecision(Route.ENGAGE, "automation_turn_not_steerable")
    return TurnDecision(Route.STEER, "folded_into_live_run")


# ---------------------------------------------------------------------------
# 2. The authority floor — who may talk to a turn already in flight
# ---------------------------------------------------------------------------

def is_inside_run_floor(
    steerer: str, floor: list[str] | None, *, room_admits: bool = False,
) -> bool:
    """May *steerer* address a run whose authority floor is *floor*?

    ``groups_sessions_authority.md`` §3: a shared run acts at the
    **intersection** of every participant's access, folded once at run start.
    That fold is what the in-flight turn is currently executing under — its
    credentials are already resolved, its memory compartments already chosen.

    So a steer from someone who was NOT in that fold is refused. Two cases, one
    rule:

    * A **non-participant** steering would be a party outside the room reaching
      into it. Refused for the obvious reason.
    * A participant **added after the run started** is subtler and the reason
      this check exists at all. Admitting them would mean the turn's effective
      access should now be narrower than the fold it is running under — but the
      run has already resolved credentials and read memory at the wider floor.
      We cannot retroactively un-read them, and we will not let a turn keep
      acting above the floor of everyone who can now see its output. Refusing
      the steer is the only answer that is true at both ends; they may send
      normally once the turn finishes, and the next run folds them in.

    ``room_admits`` covers the case the roster cannot answer on its own. A
    participant row may name a ``group:<slug>`` or ``org`` rather than a person,
    so a legitimate member's *email* is not in the roster at all. Refusing them
    would be a false negative on every group-shared room. When the roster holds
    such an unbounded subject and the caller's room access already grants
    sending, we allow — and we accept the residual honestly: somebody who joined
    that group mid-run is admitted, because no roster of subjects can tell the
    difference. Naming a room's participants individually is what buys the
    stricter guarantee.

    ``floor is None`` means the run recorded no roster (a solo run, a run that
    predates this mechanism, or a Redis miss) and resolves to **allow**, the
    same fail-open contract ``get_run_actor`` and ``_thread_owner_ok`` hold: a
    false refusal blocks real work, a false allow restores today's behaviour.
    """
    if floor is None:
        return True
    steerer = (steerer or "").strip().lower()
    if not steerer:
        return False
    subjects = {(m or "").strip().lower() for m in floor}
    if steerer in subjects:
        return True
    unbounded = any(s == "org" or s.startswith("group:") for s in subjects)
    return bool(unbounded and room_admits)


# ---------------------------------------------------------------------------
# 3. The durable signal store
# ---------------------------------------------------------------------------
#
# The tenant (task 4348, MT-1e slice 2a, R5). A steer holds a member's words,
# and the Stop mark is keyed by a thread id, so each key carries the org:
# ``cc:<org>:steer:<thread>`` and ``cc:<org>:steer-stopped:<thread>``. The
# tenant wrapper builds them (``acb_common.tenant_redis``). Each function takes
# ``organization_id`` from its caller, who reads it from the server side: the
# session, the run's own argument, or the bound tenant of the run. Never from a
# request field. With no org, a function touches no key, logs it, and returns
# its empty answer. It never raises. A key of the old shape is not read: the
# release loses the pending steers and the Stop marks once (TTL 1800 s).
# Fences: ``tests/unit/test_steer_tenant.py``, ``test_redis_key_sites.py``.


def _steer_key(thread_id: str) -> Any:
    """The tenant key of a thread's steer list. Call it with the org bound."""
    return key(STEER_NAMESPACE, thread_id)


#: A run that a member STOPPED (round 2 of the review of #920). The mark is
#: per thread, so every tab and every member of a room reads one answer: a
#: Stop asks for no follow-up. It lives as long as a stored steer, and the
#: next run start clears it (:func:`clear_stopped`).
STOPPED_NAMESPACE = "steer-stopped"


def _stopped_key(thread_id: str) -> Any:
    """The tenant key of a thread's Stop mark. Call it with the org bound."""
    return key(STOPPED_NAMESPACE, thread_id)


def _no_org(op: str, thread_id: str, organization_id: str | None) -> bool:
    """True, with a log line, when *op* has no org and must touch no key."""
    if organization_id:
        return False
    _log.warning("steer.no_org", op=op, thread_id=(thread_id or "")[:12])
    return True


async def mark_stopped(thread_id: str, *, organization_id: str | None) -> None:
    """Record that a member stopped the run of *thread_id*. Never raises."""
    if not thread_id or _no_org("mark_stopped", thread_id, organization_id):
        return
    try:
        r = get_tenant_redis()
        with organization_scope(organization_id):
            await r.set(_stopped_key(thread_id), "1", ex=STEER_TTL_SECONDS)
    except Exception:  # noqa: BLE001
        _log.warning("steer.mark_stopped_failed", thread_id=thread_id[:12])


async def was_stopped(thread_id: str, *, organization_id: str | None) -> bool:
    """True when the last run of *thread_id* ended by a Stop. False on error."""
    if not thread_id or _no_org("was_stopped", thread_id, organization_id):
        return False
    try:
        r = get_tenant_redis()
        with organization_scope(organization_id):
            return bool(await r.get(_stopped_key(thread_id)))
    except Exception:  # noqa: BLE001
        return False


async def clear_stopped(thread_id: str, *, organization_id: str | None) -> None:
    """Forget the Stop mark: a new run starts on the thread. Never raises."""
    if not thread_id or _no_org("clear_stopped", thread_id, organization_id):
        return
    try:
        r = get_tenant_redis()
        with organization_scope(organization_id):
            await r.delete(_stopped_key(thread_id))
    except Exception:  # noqa: BLE001
        _log.debug("steer.clear_stopped_failed", thread_id=thread_id[:12])


async def discard_pending(thread_id: str, *, organization_id: str | None) -> int:
    """Take every stored steer of *thread_id* and drop it. Returns the count.

    A Stop asks for no follow-up, and the stopped run's steers are not
    replayed either. Their words stay in the transcript and in the saved
    row, so the next message's history still carries them.
    """
    taken = await take_pending_steers(thread_id, organization_id=organization_id)
    if taken:
        _log.info("steer.discarded_after_stop", thread_id=thread_id[:12], count=len(taken))
    return len(taken)


def make_signal(
    *, thread_id: str, author: str, text: str, run_id: str | None = None,
    typed: bool = False,
) -> dict[str, Any]:
    """One steer, as it is stored and as it travels on the control bus.

    ``typed`` is True only when the member typed *text* (PZ-31). The steer
    route sets False for a card answer and a Continue turn. Only a typed
    steer of the run member grounds a profile write
    (``assistant_profile.add_steered_words``). A stored steer with no
    ``typed`` key reads as False.
    """
    return {
        "id": uuid.uuid4().hex,
        "threadId": thread_id,
        "author": author,
        "text": text,
        "targetRunId": run_id,
        "ts": int(time.time() * 1000),
        "typed": typed is True,
    }


async def persist_signal(
    thread_id: str, signal: dict[str, Any], *, organization_id: str | None,
) -> bool:
    """Write a steer to the durable store. Returns False on a store failure.

    Called BEFORE dispatch, never after: a steer that reached the run but was
    never written would vanish if the run died between applying and answering,
    and a steer that was written but never reached the run is replayed. Only
    one of those two orderings can lose a sentence. With no org, it writes
    nothing and returns False.
    """
    if _no_org("persist_signal", thread_id, organization_id):
        return False
    try:
        r = get_tenant_redis()
        with organization_scope(organization_id):
            k = _steer_key(thread_id)
            await r.rpush(k, json.dumps(signal, default=str))
            await r.ltrim(k, -MAX_PENDING_STEERS, -1)
            await r.expire(k, STEER_TTL_SECONDS)
        return True
    except Exception:  # noqa: BLE001
        _log.warning("steer.persist_failed", thread_id=thread_id[:12])
        return False


async def take_pending_steers(
    thread_id: str, *, organization_id: str | None,
) -> list[dict[str, Any]]:
    """Atomically remove and return every steer still pending for a thread.

    This is the replay half of durability, and it is called at **run start**:
    a steer whose target run terminated mid-send is still in the list, so the
    fresh run picks it up and acts on it instead of the sentence being lost.

    Uses a rename-then-read so a concurrent :func:`persist_signal` writes into a
    new list rather than into one being drained — two runs starting at once
    must not each replay the same steer. The temporary key is a key of the
    same org (``TenantRedis.rename`` refuses two orgs).
    """
    if _no_org("take_pending_steers", thread_id, organization_id):
        return []
    try:
        r = get_tenant_redis()
        with organization_scope(organization_id):
            k = _steer_key(thread_id)
            tmp = key(STEER_NAMESPACE, thread_id, "taking", uuid.uuid4().hex[:8])
            try:
                await r.rename(k, tmp)
            except Exception:
                return []  # no pending steers (RENAME on a missing key errors)
            raw = await r.lrange(tmp, 0, -1)
            await r.delete(tmp)
    except Exception:  # noqa: BLE001
        _log.warning("steer.take_failed", thread_id=thread_id[:12])
        return []

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw or []:
        try:
            parsed = json.loads(item)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(parsed, dict):
            continue
        # One steer, one answer. A steer that the run gave back at its end
        # (:func:`return_unconsumed`) keeps its id, and its first copy can
        # still be in the list if the applier's discard had not run yet.
        sid = str(parsed.get("id") or "")
        if sid and sid in seen:
            continue
        if sid:
            seen.add(sid)
        out.append(parsed)
    return out


async def has_pending_steers(thread_id: str, *, organization_id: str | None) -> bool:
    """True when the durable store holds a steer for *thread_id*.

    The steer follow-up asks this before it starts a run, so a follow-up for
    a steer that the run already took costs one read and starts nothing.
    Fails closed to False: a store that cannot be read has nothing to replay.
    """
    if not thread_id or _no_org("has_pending_steers", thread_id, organization_id):
        return False
    try:
        r = get_tenant_redis()
        with organization_scope(organization_id):
            return bool(await r.lrange(_steer_key(thread_id), 0, 0))
    except Exception:  # noqa: BLE001
        _log.warning("steer.pending_probe_failed", thread_id=thread_id[:12])
        return False


async def discard_signal(
    thread_id: str, signal_id: str, *, organization_id: str | None,
) -> None:
    """Drop one applied steer from the durable store.

    Called by the applier once the guidance is buffered into the live run, so a
    steer that landed is not replayed a second time into the following run.
    Best-effort: a miss costs a duplicated note, never a lost one, which is the
    right direction for this trade.
    """
    if not signal_id or _no_org("discard_signal", thread_id, organization_id):
        return
    try:
        r = get_tenant_redis()
        with organization_scope(organization_id):
            k = _steer_key(thread_id)
            for item in await r.lrange(k, 0, -1) or []:
                try:
                    if json.loads(item).get("id") == signal_id:
                        await r.lrem(k, 1, item)
                        return
                except (json.JSONDecodeError, TypeError, AttributeError):
                    continue
    except Exception:  # noqa: BLE001
        _log.debug("steer.discard_failed", thread_id=thread_id[:12])


# ---------------------------------------------------------------------------
# 4. The in-process guidance buffer — what the model actually reads
# ---------------------------------------------------------------------------
#
# §4.6 step 3: the queue is drained at the run's NEXT MODEL CALL, and each note
# is a user turn there (:class:`SteerTurns`, task 2494). The model is between
# decisions at that point, so a turn never cuts a streaming answer. A note never
# rides a tool result.
#
# This buffer is deliberately per-process and keyed by thread: it belongs to the
# worker that owns the run, which is the only worker whose tools are executing.
# Cross-worker delivery is the control bus's job (dispatch_control), not this
# dict's — by the time text lands here it has already reached the right worker.

#: Each entry keeps the signal it came from (id, author, text, typed), so a
#: note the run never read can go back to the durable store as the same steer.
_PENDING_GUIDANCE: dict[str, list[dict[str, Any]]] = {}

#: Threads whose run can read no more guidance: it has sent its terminal
#: event. A steer that arrives now stays in the durable store, and the steer
#: follow-up answers it (owner, 2026-10-12). The next run start reopens it.
#: The number of each buffered note (:func:`guidance_marks`).
_GUIDANCE_SEQ = itertools.count()

_CLOSED: set[str] = set()

#: Steer ids that this process buffered for a thread (HRD-16). Cleared at run
#: start with the buffer.
_SEEN_STEER_IDS: dict[str, set[str]] = {}


def clean_card_picks(raw: Any) -> dict[str, str] | None:
    """The picks of a question card that ride a steer (ASK-1), or None.

    ``{"request_id": <32 hex>, "answer": <text>}``. Any other shape is None.
    Only a question wait reads them (``ask_tools.watch_question``), and only
    for its own request id, so they can never answer an approval card."""
    if not isinstance(raw, dict):
        return None
    rid = str(raw.get("request_id") or "")
    answer = " ".join(str(raw.get("answer") or "").split())[:4000]
    if not re.fullmatch(r"[0-9a-f]{32}", rid) or not answer:
        return None
    return {"request_id": rid, "answer": answer}


def buffer_guidance(
    thread_id: str, author: str, text: str, *, signal_id: str = "",
    typed: bool = False, card_picks: Any = None,
) -> bool:
    """Queue one attributed note, as a user turn of the run's next model call.

    Returns False when nothing was queued: no thread, no text, or a run that
    has already ended (:func:`return_unconsumed`). The caller then keeps the
    durable signal, so the steer is answered by the follow-up turn.

    ``typed`` is the signal's flag (:func:`make_signal`). The entry keeps it,
    so a note that goes back to the store keeps it too (PZ-31).
    """
    if not thread_id or not (text or "").strip():
        return False
    if thread_id in _CLOSED:
        return False
    # HRD-16: one steer, one note. The same id twice (the bus and a replay)
    # counts once, even after the first note was read.
    if signal_id:
        seen = _SEEN_STEER_IDS.setdefault(thread_id, set())
        if signal_id in seen:
            return True
        seen.add(signal_id)
    who = (author or "someone").strip()
    note = f"[steer from {who}] {text.strip()}"
    buf = _PENDING_GUIDANCE.setdefault(thread_id, [])
    if len(buf) >= MAX_PENDING_STEERS:
        buf.pop(0)
    entry: dict[str, Any] = {
        "note": note, "id": signal_id, "author": who, "text": text.strip(),
        "typed": typed is True,
        # ASK-1: the picks of a question card that the member made before
        # writing. Only the question wait of that request id reads them.
        "card_picks": clean_card_picks(card_picks),
        # A number that is never used twice in this process. A waiting card
        # compares two reads of these (:func:`guidance_marks`).
        "seq": next(_GUIDANCE_SEQ),
    }
    # The loop of the owner, so a drain on a worker thread can still drop
    # the durable copy (:func:`take_steer_turns`).
    try:
        import asyncio  # noqa: PLC0415

        entry["loop"] = asyncio.get_running_loop()
    except RuntimeError:
        pass
    buf.append(entry)
    return True


def _forget_durable(thread_id: str, entries: list[dict[str, Any]]) -> None:
    """Drop the durable copy of each note the model has now READ.

    Round 2 of the review of #920: the applier used to drop it when it
    BUFFERED the note. A note in the buffer then died with the process (a
    deploy restart), because the store no longer held it. Now the store
    holds each steer until a model call reads it as a user turn. Best
    effort: a miss costs one duplicate, which ``take_pending_steers`` drops
    by id.

    The org is read HERE, on the frame of the model call, and goes into each
    callback by value (task 4348). The callback runs later on the owner's
    loop, where no tenant of this run need be bound.
    """
    org = _run_org(thread_id)
    for e in entries:
        sid = str(e.get("id") or "")
        loop = e.get("loop")
        if not sid or loop is None:
            continue
        try:
            loop.call_soon_threadsafe(
                lambda sid=sid, loop=loop: loop.create_task(
                    discard_signal(thread_id, sid, organization_id=org),
                ),
            )
        except Exception:  # noqa: BLE001 — a closed loop, never a failed tool
            continue


def drain_guidance(thread_id: str) -> list[str]:
    """Take every pending note for *thread_id*. Empty list when there is none."""
    if not thread_id:
        return []
    return [e["note"] for e in _PENDING_GUIDANCE.pop(thread_id, [])]


def has_guidance(thread_id: str) -> bool:
    return bool(_PENDING_GUIDANCE.get(thread_id))


def guidance_marks(thread_id: str) -> frozenset[int]:
    """One mark for each note waiting for *thread_id*, without taking any.

    A card that waits compares two reads of this to see that a NEW steer came
    (``ask_tools.request_confirmation``). A note that was there before the
    card is not new, so it never closes the card. The mark is the note's own
    number, never its address: CPython gives a freed address to a new object,
    so a new note could look old (review round 1, P3).
    """
    return frozenset(int(e.get("seq", -1)) for e in _PENDING_GUIDANCE.get(thread_id or "", []))


def guidance_texts(thread_id: str) -> dict[int, str]:
    """The text of each note waiting for *thread_id*, by its mark, without
    taking any. A waiting card reads it to see which card a steer is about
    (``ask_tools._steer_target``)."""
    return {int(e.get("seq", -1)): str(e.get("text") or "")
            for e in _PENDING_GUIDANCE.get(thread_id or "", [])}


def guidance_picks(thread_id: str) -> dict[int, dict[str, str]]:
    """The card picks of each waiting note of *thread_id*, by its mark (ASK-1).

    Only a note that carries picks is in it. Nothing is taken."""
    return {int(e.get("seq", -1)): dict(e["card_picks"])
            for e in _PENDING_GUIDANCE.get(thread_id or "", [])
            if isinstance(e.get("card_picks"), dict)}


def guidance_authors(thread_id: str) -> dict[int, str]:
    """The author of each note waiting for *thread_id*, by its mark (ASK-1).

    A question card closes only on a note of the member it asks. Nothing is
    taken."""
    return {int(e.get("seq", -1)): str(e.get("author") or "").strip().lower()
            for e in _PENDING_GUIDANCE.get(thread_id or "", [])}


def clear_guidance(thread_id: str) -> None:
    """Run-boundary cleanup so a note never leaks into an unrelated later run.

    Called at run START, so it also reopens the thread for steering.
    """
    _PENDING_GUIDANCE.pop(thread_id, None)
    _SEEN_STEER_IDS.pop(thread_id, None)
    _CLOSED.discard(thread_id)


async def return_unconsumed(thread_id: str, *, organization_id: str | None) -> int:
    """Close the run to guidance, and give back every note it never read.

    A steer is a user turn of the next model call (:class:`SteerTurns`). A
    steer that arrives while the model writes its last answer meets no model
    call, and before 2026-10-12 it died in this buffer: the applier had
    already discarded its durable copy. So the run's terminal event calls
    this (``stream_relay.push_event``), and each unread note goes back to the
    durable store under its own id. The follow-up turn replays it through
    the ENGAGE seam, so the member's words always get an answer.

    Returns the count given back. Never raises: a run must end whatever
    happens here.

    With no org (task 4348), it closes the run and gives back nothing. The
    notes STAY in the buffer, with a log line, so :func:`end_of_run`, which
    has the run's own org, can give them back.
    """
    if not thread_id:
        return 0
    _CLOSED.add(thread_id)
    if not organization_id:
        kept = len(_PENDING_GUIDANCE.get(thread_id, []))
        if kept:
            _log.warning(
                "steer.give_back_no_org", thread_id=thread_id[:12], kept=kept,
            )
        return 0
    entries = _PENDING_GUIDANCE.pop(thread_id, [])
    given = 0
    for e in entries:
        try:
            signal = {
                "id": e.get("id") or uuid.uuid4().hex,
                "threadId": thread_id,
                "author": e.get("author") or "someone",
                "text": e.get("text") or "",
                "targetRunId": None,
                "ts": int(time.time() * 1000),
                "returned": True,
                # PZ-31: the flag goes back with the steer, so the follow-up
                # grounds the member's own typed words.
                "typed": e.get("typed") is True,
            }
            if signal["text"] and await persist_signal(
                thread_id, signal, organization_id=organization_id,
            ):
                given += 1
        except Exception:  # noqa: BLE001 — never fail a run's end
            continue
    if given:
        _log.info("steer.returned_unconsumed", thread_id=thread_id[:12], count=given)
    return given


async def give_back(
    thread_id: str, signals: list[dict[str, Any]], *, organization_id: str | None,
) -> int:
    """Put taken steers back in the durable store, under their own ids.

    The route takes the stored steers at ENGAGE, before its last refusals
    (another member's run, a supersede race). A refusal there starts no
    run, so the steers go back and the next ENGAGE replays them (review of
    #920). Returns the count given back. Never raises.
    """
    given = 0
    for s in signals or []:
        try:
            if str(s.get("text") or "").strip() and await persist_signal(
                thread_id, dict(s), organization_id=organization_id,
            ):
                given += 1
        except Exception:  # noqa: BLE001
            continue
    if given:
        _log.info("steer.given_back_after_refusal", thread_id=thread_id[:12], count=given)
    return given


async def end_of_run(thread_id: str, *, organization_id: str | None) -> int:
    """The run's last cleanup, after its steer applier is gone.

    It gives back anything still buffered (a run that ended with no terminal
    event), then forgets the closed mark: no applier can buffer for this run
    any more, so the mark has done its work and the set stays small.

    *organization_id* is the run's own org, from the server argument of
    ``stream_relay.start_detached``. With no org, the notes that are left
    cannot go to the store. They go, with a log line that counts them.
    """
    try:
        return await return_unconsumed(thread_id, organization_id=organization_id)
    finally:
        _CLOSED.discard(thread_id)
        if not organization_id:
            dropped = len(_PENDING_GUIDANCE.pop(thread_id, None) or [])
            if dropped:
                _log.warning(
                    "steer.give_back_dropped_no_org",
                    thread_id=thread_id[:12], dropped=dropped,
                )


def _count_typed_steers(entries: list[dict[str, Any]]) -> None:
    """Make the run member's own typed steers in *entries* typed words of
    the run (PZ-31). The model now reads them, so a later profile save in
    the same run may ground in them.

    The rule lives in ``assistant_profile.add_steered_words``: the flag must
    be True, and the author must be the member that the chat route named
    for the run. This function only hands each entry over. It knows no
    member, and it reads none from the steer text. Never raises.
    """
    with contextlib.suppress(Exception):  # a note must reach the model anyway
        from acb_common.assistant_profile import add_steered_words

        for e in entries:
            add_steered_words(e.get("author"), e.get("text"), typed=e.get("typed"))


#: The ``source_id`` of :class:`SteerTurnsProvider`. MAF keys provider state on it.
STEER_TURNS_SOURCE_ID = "metorite-steer-turns"

#: The mark on each user message that :class:`SteerTurns` adds. A steer turn
#: is a real user turn, and the mark only lets the run find it again.
STEER_TURN_KEY = "metorite_steer_turn"

#: The key of the run's :class:`SteerTurns` in ``SessionContext.metadata``,
#: MAF's dict for the providers of one run. The session history reads it
#: (``native_session_store.SessionHistoryProvider``).
STEER_TURNS_KEY = "metorite_steer_turns"


def steers_frame(count: int) -> str:
    """The frame of a run that took *count* steers, two or more (task 3130).

    Production, 2026-11-13: a run took two steers, and its answer met only
    the last one. The other message got no answer. So the newest steer turn
    of such a run ends with this line, and a replay of two or more steers
    ends with it too (:func:`format_replayed`). One steer gets no frame, so
    its turn is byte for byte as before. The words hold in a shared room,
    where the messages can come from more than one member."""
    return (f"[{count} new messages came in during this reply. Answer each one. "
            "If you leave one out, name it and say why.]")


def take_steer_turns(thread_id: str | None) -> list[str]:
    """Take every waiting note of *thread_id* for the next model call.

    Each note is one steer that the chat route sent for the session's member
    (:func:`send_steer`). :class:`SteerTurns` gives each note to the model as
    a USER message. A note never rides a tool result (task 2494): the model
    read member text inside a tool result as a possible prompt injection, and
    ignored it. The durable copy goes now, because the model reads the note
    now. Never raises.
    """
    if not thread_id:
        return []
    try:
        entries = _PENDING_GUIDANCE.pop(thread_id, [])
        if not entries:
            return []
        _forget_durable(thread_id, entries)
        _count_typed_steers(entries)
        return [str(e.get("note") or "") for e in entries if str(e.get("note") or "").strip()]
    except Exception:  # a model call must go on whatever happens here
        return []


def _run_thread_id() -> str | None:
    """The relay thread of the run on this frame, or None. Never raises."""
    try:
        from orchestrator.executor import resolve_relay_thread_id

        return resolve_relay_thread_id()
    except Exception:
        return None


def _run_org(thread_id: str | None = None) -> str | None:
    """The org of the run on this frame, or None. Never raises.

    ``executor.run_org_for_thread`` reads it from the server side only: the
    run's own record, then the bound tenant (``acb_common.db.current_tenant``)
    that ``stream_relay`` binds for the run from its server argument, then the
    run's record ``_RUN_ORG`` of *thread_id* (MT-1e slice 2b-2b), for a frame
    with no ContextVar of the run.
    """
    try:
        from orchestrator.executor import run_org_for_thread

        return run_org_for_thread(thread_id)
    except Exception:
        try:
            from acb_common.db import current_tenant

            return current_tenant()
        except Exception:
            return None


class SteerTurns(ChatMiddleware):
    """Give each steer to the model as a USER turn, at the next model call.

    This is §4.6 step 3 on the channel that MAF supports for it: a chat
    middleware sees each model request of the run, after the tool results of
    the last step. So a steer that arrived while a tool ran (or while a card
    waited) is the next user turn, right after those tool results. Text that
    a tool returned stays in its tool message. Only :func:`take_steer_turns`
    gives words to this class, and only the steer applier of the run's own
    thread fills that buffer (``stream_relay._steer_apply``).

    MAF gives each model request a COPY of the message list of the run. So
    this object keeps each turn that it added, with the message that came
    before it, and puts it back in each later request of the same run. A
    request that no longer holds that message (a service that keeps the
    history) gets no second copy. For the same reason the run's response
    holds no steer turn, so a session history asks :meth:`in_place` for them
    (:func:`with_steer_turns`).
    """

    def __init__(self, thread_id: str | None = None) -> None:
        self._thread_id = thread_id
        #: ``(anchor, turn)`` in the order the turns came.
        self._placed: list[tuple[Any, Any]] = []

    def _with_turns(self, messages: list[Any]) -> list[Any]:
        from agent_framework import Message

        held = {id(m) for m in messages}
        for anchor, turn in self._placed:
            if id(turn) in held or anchor is None or id(anchor) not in held:
                continue
            at = next(i for i, m in enumerate(messages) if m is anchor) + 1
            # After the steer turns that this run already put after the anchor.
            while at < len(messages) and _is_steer_turn(messages[at]):
                at += 1
            messages.insert(at, turn)
            held.add(id(turn))
        notes = take_steer_turns(self._thread_id or _run_thread_id())
        if notes:
            # Task 3130: two or more steers in one run. The newest turn asks
            # for an answer to each of them, and it keeps that text in each
            # later request, because it is the same message object.
            count = len(self._placed) + len(notes)
            if count >= 2:
                notes[-1] = f"{notes[-1]}\n{steers_frame(count)}"
            anchor = messages[-1] if messages else None
            for note in notes:
                turn = Message(
                    role="user", contents=[note],
                    additional_properties={STEER_TURN_KEY: True},
                )
                messages.append(turn)
                self._placed.append((anchor, turn))
        return messages

    async def process(self, context: Any, call_next: Any) -> None:
        try:
            context.messages = self._with_turns(list(context.messages or []))
        except Exception:  # never fail a model request
            _log.warning("steer.turns_failed")
        await call_next()

    def in_place(self, messages: Sequence[Any]) -> list[Any]:
        """*messages*, the run's response, with each steer turn in its place.

        Each turn goes right after the message that came before it in its
        model request. That is the same object, or the tool message with the
        same call ids, because a streamed response builds new messages. A turn
        whose message came before the response (the run's input) goes first.
        A turn that *messages* already holds is not added again.
        """
        out = list(messages)
        for anchor, turn in self._placed:
            if any(m is turn for m in out):
                continue
            at = _after_anchor(out, anchor)
            while at < len(out) and _is_steer_turn(out[at]):
                at += 1
            out.insert(at, turn)
        return out


def _is_steer_turn(message: Any) -> bool:
    props = getattr(message, "additional_properties", None) or {}
    return getattr(message, "role", None) == "user" and props.get(STEER_TURN_KEY) is True


def _result_ids(message: Any) -> frozenset[str]:
    """The call ids of the tool results in *message*."""
    return frozenset(
        str(c.call_id) for c in (getattr(message, "contents", None) or [])
        if getattr(c, "type", None) == "function_result" and getattr(c, "call_id", None)
    )


def _after_anchor(messages: list[Any], anchor: Any) -> int:
    """The index right after *anchor* in *messages*. See :meth:`SteerTurns.in_place`."""
    for i in range(len(messages) - 1, -1, -1):
        if messages[i] is anchor:
            return i + 1
    ids = _result_ids(anchor)
    if not ids:
        return 0
    for i in range(len(messages) - 1, -1, -1):
        if ids & _result_ids(messages[i]):
            return i + 1
    return len(messages)


def with_steer_turns(context: Any, messages: Sequence[Any]) -> list[Any]:
    """*messages* of one ``agent.run``, with each steer turn of that run in place.

    MAF stores the input and the response of a run. Neither holds a steer
    turn, so the session history calls this before it saves (task 2494).
    The next turn then reads the member's words as their own turn, after the
    tool result. With no steer it gives *messages* unchanged. Never raises.
    """
    try:
        turns = (getattr(context, "metadata", None) or {}).get(STEER_TURNS_KEY)
        if isinstance(turns, SteerTurns):
            return turns.in_place(messages)
    except Exception:  # a save must go on whatever happens here
        _log.warning("steer.history_turns_failed")
    return list(messages)


class SteerTurnsProvider(ContextProvider):
    """Put a NEW :class:`SteerTurns` on each ``agent.run`` of a native agent.

    ``_tool_injection._apply_steer_turns`` attaches it as a per-run view, so
    the shared agent object never holds it. It adds no tool, no instruction
    and no message of its own. It keeps the run's :class:`SteerTurns` in
    ``context.metadata`` (:data:`STEER_TURNS_KEY`), so the session history of
    the run can store each steer turn (:func:`with_steer_turns`).
    """

    def __init__(self) -> None:
        super().__init__(STEER_TURNS_SOURCE_ID)

    async def before_run(
        self, *, agent: Any, session: Any, context: Any, state: dict[str, Any],
    ) -> None:
        turns = SteerTurns()
        context.metadata[STEER_TURNS_KEY] = turns
        context.extend_middleware(self.source_id, [turns])


def format_replayed(signals: list[dict[str, Any]]) -> str:
    """Render replayed steers as a prefix for the run that inherits them.

    A steer whose run died is not guidance about a turn in flight any more — it
    is something a person said that nothing has answered. So it enters the fresh
    run's message as attributed text rather than as a mid-turn aside.
    """
    lines = [
        f"[steer from {(s.get('author') or 'someone')}] {s.get('text') or ''}".strip()
        for s in signals
        if (s.get("text") or "").strip()
    ]
    if len(lines) >= 2:
        # Task 3130: each replayed steer gets an answer, as in a live run.
        lines.append(steers_frame(len(lines)))
    return "\n".join(lines)


def without_replayed(
    history: list[Any], signals: list[dict[str, Any]],
) -> list[Any]:
    """*history* without the user turns that the replayed *signals* repeat.

    The chat sends each steered message as a user turn of the history, and
    the replay puts the same words in the run's message. Each signal drops
    at most ONE user turn with its exact words, so the model reads each steer
    once. Pure, and the input list is not changed.

    Only the user turns AFTER the last assistant turn count (review of
    #920). A steer bubble sits there. An older turn with the same short
    words ("yes", "go ahead") is the member's real context, and it stays.
    """
    out = list(history or [])
    last_reply = max(
        (i for i, m in enumerate(out) if isinstance(m, dict) and m.get("role") == "assistant"),
        default=-1,
    )
    for s in signals:
        words = str(s.get("text") or "").strip()
        if not words:
            continue
        for i in range(len(out) - 1, last_reply, -1):
            m = out[i]
            if (
                isinstance(m, dict) and m.get("role") == "user"
                and str(m.get("content") or "").strip() == words
            ):
                del out[i]
                break
    return out


# ---------------------------------------------------------------------------
# 5. Sending — durable first, dispatch second
# ---------------------------------------------------------------------------

async def send_steer(
    thread_id: str, author: str, text: str, *, organization_id: str | None,
    run_id: str | None = None, typed: bool = False, card_picks: Any = None,
) -> dict[str, Any]:
    """Persist a steer and deliver it to whichever worker owns the run.

    Returns the signal, annotated with ``delivered``. ``delivered=False`` is not
    an error the caller should surface as a failure: the signal is on disk and
    the next run on this thread replays it. That is the whole point of writing
    before dispatching.

    ``undelivered`` is True when NO process heard the steer. The route then
    asks ``run_liveness`` whether the run is dead, and if so it starts the
    next run itself, in the same request (incident 2026-10-09).

    ``typed`` says the member typed *text* (PZ-31, :func:`make_signal`). The
    default is False, so a caller that does not say grounds nothing.

    *organization_id* is the org of the session that sent the steer, never a
    request field. With no org, nothing is stored, and ``stored`` is False.

    *card_picks* (ASK-1) are the picks of a question card that the member made
    before writing (:func:`clean_card_picks`). The caller passes them only when
    the sender is the run's member. They ride the command, not the store: a
    replayed steer starts a new run, where no card waits.
    """
    signal = make_signal(
        thread_id=thread_id, author=author, text=text, run_id=run_id,
        typed=typed,
    )
    stored = await persist_signal(thread_id, signal, organization_id=organization_id)

    delivered = False
    command: dict[str, Any] = {
        "cmd": "steer",
        "signal_id": signal["id"],
        "author": author,
        "text": text,
        "typed": signal["typed"],
    }
    _picks = clean_card_picks(card_picks)
    if _picks is not None:
        command["card_picks"] = _picks
    try:
        from orchestrator.stream_relay import dispatch_control  # noqa: PLC0415

        delivered = await dispatch_control(
            thread_id, command, organization_id=organization_id,
        )
    except Exception:  # noqa: BLE001
        _log.warning("steer.dispatch_failed", thread_id=thread_id[:12])
    from orchestrator.stream_relay import delivery_of  # noqa: PLC0415

    status = delivery_of(command)
    if not delivered:
        _log.info(
            "steer.pending_replay",
            thread_id=thread_id[:12], stored=stored,
        )
    return {
        **signal, "delivered": delivered, "stored": stored,
        "undelivered": status == "undelivered",
    }
