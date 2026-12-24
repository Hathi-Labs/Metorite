"""The job that finds what happened in a team chat (TC-5a, task 6077).

Spec: ``project-docs/specs/team_chats.md`` §6.2 and D-TCH-11. Queue:
``docs/job_queue.md`` §5a and §5c.

The kind ``team_chats.insights`` is DETACHED and idempotent. An import puts
one on the queue (:func:`after_import`), and :func:`seed` puts one for each
group with new messages. :func:`register_jobs` registers the kind and the hook
at import, and ``main.py`` imports this module before the worker starts.

Rules that must stay true:

* **Dark first.** With the Router off, or with the org off
  ``TEAM_CHATS_ORGS``, the seed queues nothing and the job reads nothing.
* **The payload is ``{"channel_id"}``.** The worker passes the org (R5).
* **No session is open during the model call**, and the call has no tool.
* **One transaction writes one batch.** It moves the cursor first, and only
  from the value that the run read before the call. So a second run of one
  batch, and a run that lost its lease, write nothing.
* **Only a bad answer counts a try** (``store.fail_insight_batch``). A request
  that the AI vendor refuses is a bad answer too (:data:`VENDOR_REFUSED`),
  because the same batch fails each time. A refused payment, the cap of the
  day and a call with no answer move nothing. Each one
  ends the job ``done``, and a later seed tries again.
* **The member of the newest import whose member is active pays**
  (``insight_batch``, D-TCH-11). Else the active member who linked the group
  from Connect WhatsApp pays (D-TCH-11a). With neither, or with no reader, no call runs.
* **The cap of the day bounds a live group.** A live group never ends, so the
  job calls the model each day for each busy group. At the cap the job ends
  with ``daily_cap``, before the call, and the cursor does not move.
* **No value in a log.** A line holds the count of the messages that it read,
  and it never says that an insight exists. A failure raises
  :class:`InsightsFailed` with a constant text and no link to the first error,
  because the worker writes the text into ``jobs.last_error``.

Fences: ``tests/unit/test_team_chats_insights_r8.py`` (R8),
``tests/unit/test_team_chats_insights.py`` and
``tests/unit/test_team_chats_structure.py``.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common import get_logger
from acb_common.db import tenant_session
from sqlalchemy import text

from gateway.jobs import daily_cap, queue, worker
from gateway.team_channels import chat_admin, insight_batch, insight_prompt, insights, store
from gateway.team_channels.flags import team_chats_allowed
from gateway.team_channels.insight_batch import Batch

_log = get_logger("team_chats.insights")

KIND = "team_chats.insights"
#: The feature of the model call, for the usage row. It names no group.
FEATURE = "team_chats.insights"
MODEL = "tier-fast"
ANSWER_TOKENS = 1_000
CALL_TIMEOUT_S = 30.0
#: No reasoning: see ``chat_summary_job.NO_THINKING``.
NO_THINKING: dict[str, str] = {"type": "disabled"}
#: The calls of one org in one UTC day.
CALLS_A_DAY = 100
CAP = "team_chats.insights"
#: The calls of one job, and the seconds after which it starts no more. The
#: worker cancels a job after ``worker.HANDLER_TIMEOUT`` seconds, and it runs
#: one job at a time. So the rest of a long group waits for a new job.
MAX_CALLS = 10
RUN_S = 120.0
#: The rest of a long group waits this long, so one org does not hold the one
#: worker. An import in that time finds the job that waits, and it reads both.
AGAIN = timedelta(seconds=60)
#: A refusal of the AI vendor for what the request holds, such as a content
#: filter. The Console gives every such refusal this one detail
#: (``_upstream_refusal``). Its own refusals say another thing.
VENDOR_REFUSED = "upstream provider error"
_VENDOR_STATUSES = frozenset({400, 413, 422})
#: A write waits this long for a row that an import holds.
_LOCK_SQL = "SELECT set_config('lock_timeout', '5000', true)"


class InsightsFailed(Exception):
    """The job failed. The text is a constant, and it holds no value."""


def _now() -> datetime:
    return datetime.now(UTC)


async def _ask(member: str, messages: list[dict[str, str]]) -> str:
    """The one model call, as *member*. An empty or a cut answer gives ``""``."""
    from acb_common._log import job_member_scope
    from acb_llm import context

    with job_member_scope(member, app="chat"):
        async with asyncio.timeout(CALL_TIMEOUT_S):
            resp, _used = await context.acompletion_with_fallback(
                model=MODEL, messages=messages, max_tokens=ANSWER_TOKENS, temperature=0.1,
                source="chat", feature=FEATURE, response_format={"type": "json_object"},
                thinking=dict(NO_THINKING))
    choice = resp.choices[0]
    if getattr(choice, "finish_reason", None) == "length":
        return ""
    return choice.message.content or ""


def _may_run(org: str) -> bool:
    from acb_llm import routed

    return team_chats_allowed(org) and routed.routing_is_on()


async def _end(org: str, claim: queue.Claim, reason: str, *, again: str | None = None) -> None:
    """Settle the job ``done``. *again* is a group that has more to read."""
    async with tenant_session(org) as db:
        if await queue.hold(db, claim):
            now = _now()
            await queue.complete(db, claim, now=now)
            if again is not None:
                await _enqueue(db, again, now, run_at=now + AGAIN)
    _log.info("team_chats.insights_end", reason=reason)


async def _store(org: str, claim: queue.Claim, channel_id: str, batch: Batch,
                 answer: insight_prompt.Answer | None) -> bool:
    """Write one batch, and move the cursor in the same transaction. False
    when the run must stop: its lease is gone, the org left the flag, or
    another run or a remove of the group came first."""
    async with tenant_session(org) as db:
        await db.execute(text(_LOCK_SQL))
        if not await queue.hold(db, claim) or not team_chats_allowed(org):
            return False
        # The row lock first. A remove of a person that ran after the read
        # makes the batch stale: the model may name that person (§5.1).
        if not await chat_admin.batch_still_good(db, channel_id, batch.read_at,
                                                 batch.stamps):
            return False
        if not await store.move_insight_cursor(db, channel_id, was=batch.was, to=batch.to):
            return False
        if answer is not None:
            await insights.add(db, channel_id, answer.found)
            await insights.close(db, channel_id, answer.closed)
    _log.info("team_chats.insights_batch", read=len(batch.messages))
    return True


async def _fail_batch(org: str, claim: queue.Claim, channel_id: str, batch: Batch) -> None:
    async with tenant_session(org) as db:
        await db.execute(text(_LOCK_SQL))
        if await queue.hold(db, claim):
            await store.fail_insight_batch(db, channel_id, was=batch.was, to=batch.to)


async def _call(member: str, batch: Batch, now: datetime) -> str | None:
    """The raw answer. ``""``, a bad answer, when the vendor refused the batch.
    None when no answer came, and that is no bad answer."""
    from acb_llm import routed

    try:
        return await _ask(member, insight_prompt.messages_for(batch, now=now))
    except routed.RoutedRefusal as exc:
        _log.warning("team_chats.insights_refused", router_status=exc.status)
        if exc.status in _VENDOR_STATUSES and exc.detail == VENDOR_REFUSED:
            return ""
    except Exception as exc:
        _log.warning("team_chats.insights_no_answer", error=type(exc).__name__)
    return None


async def _run(org: str, channel_id: str, claim: queue.Claim) -> None:
    started = time.monotonic()
    for _ in range(MAX_CALLS):
        if not _may_run(org):
            return await _end(org, claim, "off")
        async with tenant_session(org) as db:
            batch = await insight_batch.read_batch(db, channel_id)
        if batch is None:
            return await _end(org, claim, "no_group")
        answer = None
        if batch.messages:
            now = _now()
            if not await daily_cap.reserve(CAP, org, daily_cap.utc_date(now), CALLS_A_DAY):
                return await _end(org, claim, "daily_cap")
            raw = await _call(batch.member, batch, now)
            if raw is None:
                return await _end(org, claim, "no_answer")
            answer = insight_prompt.read_answer(raw, batch, now=now)
            if answer is None:
                await _fail_batch(org, claim, channel_id, batch)
                return await _end(org, claim, "bad_answer")
        elif batch.to == (batch.was or 0):
            return await _end(org, claim, "nothing_new")
        if not await _store(org, claim, channel_id, batch, answer):
            return await _end(org, claim, "stale")
        if not batch.more:
            return await _end(org, claim, "read")
        if time.monotonic() - started > RUN_S:
            break
    await _end(org, claim, "more", again=channel_id)


async def extract(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The detached handler of :data:`KIND` (see the module text)."""
    try:
        channel_id = str(uuid.UUID(str(payload.get("channel_id"))))
        return await _run(org, channel_id, claim)
    except Exception as exc:
        _log.warning("team_chats.insights_failed", error=type(exc).__name__)
    # Outside the `except`, so the new error keeps no link to the old one.
    raise InsightsFailed("the job of the insights did not finish")


# ── The queue ───────────────────────────────────────────────────────────────

async def _enqueue(db: Any, channel_id: str, now: datetime,
                   run_at: datetime | None = None) -> None:
    await queue.enqueue(db, KIND, {"channel_id": channel_id}, dedupe_key=channel_id, now=now,
                        run_at=run_at)


async def after_import(org: str, channel_id: str) -> None:
    """Queue one job for a group that has new messages, after the import
    committed. It never raises: the import is done, and the seed finds the
    group too."""
    if not worker.worker_enabled():
        return
    try:
        async with tenant_session(org) as db:
            await _enqueue(db, channel_id, _now())
    except Exception as exc:
        _log.warning("team_chats.insights_not_queued", error=type(exc).__name__)


async def seed(org: str, now: datetime) -> None:
    """The ``worker.seed_hooks`` hook: one job for each group with new
    messages."""
    if not _may_run(org):
        return
    async with tenant_session(org) as db:
        for channel_id in await insight_batch.waiting(db):
            await _enqueue(db, channel_id, now)


def register_jobs(*, replace: bool = False) -> None:
    """Register the kind and add the seed hook. Safe to call twice: the hook
    is added once."""
    worker.register(KIND, extract, mode="detached", idempotent=True, replace=replace,
                    effect="own_rows")
    if seed not in worker.seed_hooks:
        worker.seed_hooks.append(seed)


register_jobs()
