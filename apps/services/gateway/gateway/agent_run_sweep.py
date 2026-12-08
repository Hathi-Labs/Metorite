"""Projects · the sweep of stranded agent runs (WS-55 SW-10a).

Spec: ``project-docs/specs/external_agent_access.md`` §12.6 (Metorite task
#341). Nudge once, then hand it to a person.

A run can lose its agent: the session ends, the machine sleeps, or the agent
stops with no disposition. Every :data:`SWEEP_EVERY_SECS` this loop finds such
runs, org by org, and does two things, never more:

1. **First miss.** It records one fingerprint ``(run_id, reason)`` in
   ``pm_agent_run_strands`` and sends ONE bell notification to the run's
   member through ``notifications.notify``. The run then reads
   ``needs_agent`` ``stranded``, so ``list_agent_runs`` with
   ``needs_agent=true`` returns it to the member's next session.
2. **Second miss.** One lease later, with still no activity on the run, it
   turns the fingerprint into a recovery record (``recovered_at`` and
   ``evidence``), owned by the member, and posts one system line on the run
   and one on the task timeline. SW-11 (Needs attention) reads it.

**Stranded** is ``filters.stranded_clause()``: ``in_progress``, derived state
``stale``, and no live path (the lease ended, or the connection is revoked or
expired). An ``awaiting`` run waits on a person and is never swept.

**What it never does.** It never reassigns the task, never picks another
agent, never moves the task and never ends the run at either miss. It closes
two kinds of run, through ``agent_runs``: a run of the old archive shape (the
member approved the archive, and no agent came back), and a run whose task
is done, cancelled or archived, once its lease ended by the rule of the
gate (``filters.holder_free_sql``, H-409 item 1 for runs). It never touches
that task.

**A new activity starts over.** Any activity on the run after the first miss
clears its fingerprint (step 2 of a tick), and ``needs_agent`` reads the same
fit at once (``filters.strand_fits_sql``). A later strand starts at the first
miss again.

**One org at a time.** ``_organization_ids`` reads the RLS-exempt
``organization`` table, the one unbound read of this loop (a tenant-discovery
site registered in ``tests/unit/test_db_engine_seam.py``). Each org then runs
in its own ``tenant_session(org)``, and one session never binds a second org.
The model is ``routes/knowledge/proposal_expiry.py``. It is NOT
``workflows/scheduler.py``, which runs on the unbound ``get_db()``.

**Why it lives here and not in ``routes/projects/``.** That package is
H2-converted, and ``test_db_engine_seam.py`` refuses any ``get_db()`` inside
it. An org loop needs the one unbound discovery read, so it lives at the root
of the gateway, beside ``github_reconcile_loop.py`` and ``my_day_loop.py``.

**Two processes, one bell.** The fingerprint is a partial unique index, and
the first miss inserts with ``ON CONFLICT DO NOTHING``: only the process
whose insert returns a row sends the bell. The second miss is an ``UPDATE``
guarded on ``recovered_at IS NULL``. So no Redis guard is needed.

**Writes.** This module is the only writer of ``pm_agent_run_strands``. The
writes to ``pm_agent_runs`` and ``pm_agent_run_activities`` stay in
``agent_runs.py``, which this module calls.

**Dark.** ``agent_run_sweep_enabled`` (default off) gates the START inside
:func:`start_agent_run_sweep`, and each tick reads it and
``agent_runs_enabled`` again. :func:`sweep_enabled` is the one reader of the
flag. Fence: ``tests/unit/test_agent_run_sweep_r8.py``.

**The early nudge (EOS-5, task 5465).** While ``AGENT_BLOCKER_NUDGE_ORGS``
holds the org (``filters.blocker_nudge_allowed``), step 5 of a tick sends ONE
bell to the member of a run that was quiet for 30 minutes and blocks an open
task (``filters.quiet_blocking_clause``). The lease does not change. The
marker is a ``system`` row on the task timeline with the run and its life
clock in meta, under a ``pg_try_advisory_xact_lock`` of the run. So it needs
no migration, and it writes no strand.

**Steer not read (SW-64b, task 5620).** While ``AGENT_NOTICES_ORGS`` holds
the org (``filters.agent_notices_allowed``), step 6 of a tick sends ONE bell
to the SENDER of a steer or a pause that the agent did not read in 10
minutes, on a run that still takes a notice
(``agent_notices.unread_bell_sql``). The marker is a ``system`` row on the
task timeline with the notice in meta, under a ``pg_try_advisory_xact_lock``
of the notice. It writes no run activity, so no clock of the run moves.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from dataclasses import dataclass
from typing import Any

from acb_auth import agent_oauth
from acb_common import get_logger, get_settings
from sqlalchemy import text

from gateway.db import get_db, tenant_session
from gateway.routes.projects import agent_notices, agent_runs
from gateway.routes.projects.core import record_activity
from gateway.routes.projects.filters import (
    CLOSED_CATEGORIES,
    STRAND_REASON_SQL,
    agent_notices_allowed,
    agent_run_lease_s,
    agent_runs_enabled,
    blocker_nudge_allowed,
    quiet_blocking_clause,
    run_idle_s_sql,
    run_life_at_sql,
    stranded_clause,
)
from gateway.routes.projects.limit_pause import paused_limit_sql
from gateway.routes.projects.notifications import excerpt_of, notify

_log = get_logger("gateway.projects.agent_run_sweep")

#: Seconds between two ticks. The stale band of §12.1 is five minutes, so a
#: tick every five minutes sees each change of state once.
SWEEP_EVERY_SECS = 300.0

#: The most stranded runs (and the most old-shape archive runs) that one org
#: handles in one tick, the oldest first.
MAX_PER_ORG = 200

#: Seconds to wait for a tick in progress when the gateway stops.
STOP_GRACE_SECONDS = 30.0

#: The bell kind of the first miss. ``nudge`` already means "I am telling you
#: so, once, on purpose" (WS-27bk), so no CHECK changes.
NUDGE_KIND = "nudge"

#: The author of the task timeline row of a recovery record.
SWEEP_ACTOR = "system:agent-runs"

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()


def sweep_enabled() -> bool:
    """True when ``agent_run_sweep_enabled`` is on. The ONE reader of the
    flag. Only the gateway reads it."""
    return bool(get_settings().agent_run_sweep_enabled)


@dataclass
class TickResult:
    """What one tick did. A test reads it, and the log line prints it."""

    orgs: int = 0
    closed: int = 0
    cleared: int = 0
    nudged: int = 0
    recovered: int = 0
    failed: int = 0
    #: EOS-5. The early nudges of quiet runs that block open work.
    early: int = 0
    #: SW-64b. The bells to the senders of steers that no agent read.
    steer_unread: int = 0


async def _organization_ids() -> list[str]:
    """Every organization id, from the RLS-EXEMPT ``organization`` table.

    The one unbound read of this loop (a tenant-discovery site).
    """
    db = await get_db()
    try:
        rows = (await db.execute(text("SELECT id FROM organization ORDER BY id"))).fetchall()
    finally:
        await db.close()
    return [str(r.id) for r in rows]


# ── The SQL ─────────────────────────────────────────────────────────────────

#: Task 1045b. The life clock of the run ``r``: the newer of its last
#: activity and its last linked event. ``seen_activity_at`` of a strand holds
#: this value at the first miss, so a linked event ends the fit, as an
#: activity does.
_LIFE = run_life_at_sql("r")

#: Step 2. Clear each open strand that no longer fits its run: an activity
#: after the first miss (``new_activity``), or a run that left ``in_progress``
#: (``run_moved``). The same fit as ``filters.strand_fits_sql``, negated.
#: Task 1045b: a linked event is an activity here (``new_activity``).
_CLEAR_SQL = (
    "UPDATE pm_agent_run_strands s SET cleared_at = clock_timestamp(),"
    " cleared_reason = CASE WHEN r.status <> 'in_progress' THEN 'run_moved'"
    "                       ELSE 'new_activity' END"
    "  FROM pm_agent_runs r"
    " WHERE r.id = s.run_id AND r.organization_id = s.organization_id"
    "   AND r.task_id IS NOT NULL AND s.cleared_at IS NULL"
    f"   AND (r.status <> 'in_progress' OR {_LIFE} <> s.seen_activity_at)"
    " RETURNING s.id"
)


def _stranded_sql(skip_paused: bool = False) -> str:
    """Step 3. The stranded runs of the bound org, the oldest first, each
    with its reason and the open strand of that reason, if any. Built when a
    tick runs, because :func:`filters.stranded_clause` reads the lease then.

    LIMIT-1b (§3.12.20 rule 8): with *skip_paused*, a run that reads paused
    (``limit_pause.paused_limit_sql``) and whose reason is ``agent_quiet`` is
    left out, so it gets no ``agent_quiet`` nudge. Its machine waits on a
    Claude limit, and the limit bell already told the member. The sweep
    writes no ``agent_quiet`` strand for it. Rule 8 names ``agent_quiet``
    only, so an ``answer_unread`` strand of a paused run is still written
    (review P2 b). The skip
    holds only while the limit is young (``limit_pause.YOUNG_SQL``). After
    that, the normal ``agent_quiet`` path runs again.

    A run whose open strand is already a recovery record is left out (fix
    round). It stays ``in_progress`` and stranded until a person acts, so
    without this guard such runs would fill the :data:`MAX_PER_ORG` window
    of every tick, and no new strand of the org would get its first miss.
    """
    return (
        "SELECT r.id, r.task_id, r.member_email, r.client_via, r.connection_id,"
        "       r.status, r.last_activity_at, r.last_agent_activity_at,"
        f"      {_LIFE} AS life_at,"
        f"      {STRAND_REASON_SQL} AS reason,"
        f"      {run_idle_s_sql('r')} AS idle_s,"
        "       t.task_number, s.id AS strand_id, s.recovered_at,"
        "       (s.nudged_at < now() - make_interval(secs => :window)) AS window_passed"
        "  FROM pm_agent_runs r"
        "  JOIN pm_tasks t ON t.id = r.task_id"
        "  LEFT JOIN pm_agent_run_strands s"
        "    ON s.run_id = r.id AND s.organization_id = r.organization_id"
        f"   AND s.cleared_at IS NULL AND s.reason = {STRAND_REASON_SQL}"
        f"   AND s.seen_activity_at = {_LIFE}"
        f" WHERE {stranded_clause()}"
        "   AND r.task_id IS NOT NULL"
        "   AND (s.id IS NULL OR s.recovered_at IS NULL)"
        + (f"   AND ({STRAND_REASON_SQL} <> 'agent_quiet'"
           f"        OR {paused_limit_sql('r', young=True)} IS NULL)" if skip_paused else "")
        + f" ORDER BY {_LIFE}, r.id"
        " LIMIT :n"
    )


#: The first miss: the fingerprint. ``seen_activity_at`` is copied from the
#: run in SQL, so the fit test of ``filters.strand_fits_sql`` compares two
#: values that came from one expression, the life clock (task 1045b).
#: ``ON CONFLICT DO NOTHING`` on the partial unique index: a second process
#: finds the row and sends no bell.
_FIRST_MISS_SQL = (
    "INSERT INTO pm_agent_run_strands"
    " (run_id, task_id, member_email, reason, seen_activity_at)"
    f" SELECT r.id, r.task_id, r.member_email, :reason, {_LIFE}"
    "   FROM pm_agent_runs r"
    f"  WHERE r.id = CAST(:rid AS uuid) AND {_LIFE} = :seen"
    "    AND r.task_id IS NOT NULL AND r.status = 'in_progress'"
    " ON CONFLICT (organization_id, run_id, reason) WHERE cleared_at IS NULL"
    " DO NOTHING RETURNING id"
)

#: EOS-5 (task 5465, ``agent_coordination.md`` §3.3). The marker of an early
#: nudge is ONE ``system`` row on the task timeline, by :data:`SWEEP_ACTOR`.
#: Its meta holds the run and the life clock of the run when the bell went
#: out. So the marker needs no new column and no new strand reason. The
#: ``pm_agent_run_strands`` table stays the record of the first and the
#: second miss only. A timeline row moves neither ``last_activity_at`` nor
#: ``last_signal_at``, so the marker never renews the lease.
EARLY_NUDGE_META_KEY = "agent_blocker_nudge"


def _early_marked_sql() -> str:
    """True in SQL when the run ``r`` already has the marker of an early
    nudge for its CURRENT life clock. A new activity moves the clock, so a
    later quiet spell may nudge once again."""
    return (
        "EXISTS (SELECT 1 FROM pm_activities ma"
        " WHERE ma.task_id = r.task_id AND ma.type = 'system'"
        f"   AND ma.created_by = '{SWEEP_ACTOR}'"
        f"   AND ma.meta ->> '{EARLY_NUDGE_META_KEY}' = 'true'"
        "   AND ma.meta ->> 'agent_run_id' = CAST(r.id AS text)"
        f"   AND CAST(ma.meta ->> 'seen_activity_at' AS timestamptz) = {_LIFE})"
    )


def _early_sql(skip_paused: bool = False) -> str:
    """Step 5 (EOS-5). The quiet runs that block open work, with no marker
    for their life clock yet, the oldest first. The rule is the one text of
    ``filters.quiet_blocking_clause``, which Needs attention reads too.
    LIMIT-1b: with *skip_paused*, a run that reads paused is left out. Binds
    ``:n`` and ``:closed``."""
    return (
        "SELECT r.id, r.task_id, r.member_email, r.client_via,"
        f"      {_LIFE} AS life_at,"
        f"      {STRAND_REASON_SQL} AS reason,"
        f"      {run_idle_s_sql('r')} AS idle_s"
        "  FROM pm_agent_runs r"
        "  JOIN pm_tasks t ON t.id = r.task_id"
        "  JOIN pm_task_statuses ts ON ts.id = t.status_id"
        f" WHERE {quiet_blocking_clause(skip_paused=skip_paused)}"
        "   AND r.task_id IS NOT NULL"
        f"   AND NOT {_early_marked_sql()}"
        f" ORDER BY {_LIFE}, r.id"
        " LIMIT :n"
    )


#: Two gateway processes, one bell. The lock key names the run. A process
#: that does not get the lock sends nothing, because the other one holds it.
#: The lock ends with the transaction of the org.
_EARLY_LOCK_SQL = "SELECT pg_try_advisory_xact_lock(hashtextextended(:k, 0))"


def _early_still_sql() -> str:
    """Under the lock: the run is still ``in_progress``, its life clock did
    not move since the read, and no marker exists yet. Binds ``:rid`` and
    ``:seen``."""
    return (
        "SELECT r.id FROM pm_agent_runs r"
        " WHERE r.id = CAST(:rid AS uuid) AND r.status = 'in_progress'"
        f"   AND r.task_id IS NOT NULL AND {_LIFE} = :seen"
        f"   AND NOT {_early_marked_sql()}"
    )


#: The second miss: the recovery record, ONCE (the guard on NULL).
_SECOND_MISS_SQL = (
    "UPDATE pm_agent_run_strands SET recovered_at = clock_timestamp(),"
    " evidence = CAST(:evidence AS jsonb)"
    " WHERE id = CAST(:sid AS uuid) AND recovered_at IS NULL AND cleared_at IS NULL"
    " RETURNING id"
)


# ── The texts (server text, so no member input in any of them) ─────────────


def _minutes(idle_s: Any) -> int:
    return max(int(float(idle_s or 0) // 60), 0)


def _nudge_text(reason: str, client: str, minutes: int) -> str:
    """The excerpt of the one bell of a first miss."""
    if reason == "answer_unread":
        return (f"{client} did not read your answer for {minutes} minutes. "
                "Start an agent session to pick it up, or release the run.")
    return (f"{client} sent nothing on this task for {minutes} minutes. "
            "Start an agent session to pick it up, or release the run.")


def _early_text(reason: str, client: str, minutes: int) -> str:
    """The excerpt of the one bell of an early nudge (EOS-5). It names no
    blocked task, so it shows nothing that the member cannot see."""
    what = ("did not read your answer" if reason == "answer_unread"
            else "sent nothing on this task")
    return (f"{client} {what} for {minutes} minutes, and this task blocks open work. "
            "Start an agent session to pick it up, or release the run.")


def _early_line(reason: str, client: str, minutes: int, owner: str) -> str:
    """The ``system`` row of an early nudge on the task timeline: the marker."""
    what = ("did not read the answer" if reason == "answer_unread"
            else "sent nothing")
    return (f"The agent run of {client} {what} for {minutes} minutes, "
            f"and this task blocks open work. {owner} got one nudge.")


def _run_line(reason: str, minutes: int, owner: str) -> str:
    """The system line of a recovery record on the run."""
    what = ("No agent read the answer" if reason == "answer_unread"
            else "No agent activity")
    return (f"{what} for {minutes} minutes, after one nudge. "
            f"A recovery record is open for {owner}.")


def _task_line(reason: str, client: str, minutes: int, owner: str) -> str:
    """The ``system`` row of a recovery record on the task timeline."""
    what = ("did not read the answer" if reason == "answer_unread"
            else "sent nothing")
    return (f"The agent run of {client} {what} for {minutes} minutes. "
            f"{owner} got one nudge, and nothing changed. "
            f"A recovery record is open for {owner}.")


def _evidence(row: Any, minutes: int) -> dict[str, Any]:
    """The evidence of a recovery record: the run, the task, the client, the
    last activity, the reason and the quiet minutes."""
    def iso(value: Any) -> str | None:
        return value.isoformat() if value is not None else None

    return {
        "run_id": str(row.id),
        "task_id": str(row.task_id),
        "task_number": int(row.task_number) if row.task_number is not None else None,
        "client_via": row.client_via,
        "connection_id": str(row.connection_id) if row.connection_id else None,
        "reason": row.reason,
        "last_activity_at": iso(row.last_activity_at),
        "last_agent_activity_at": iso(row.last_agent_activity_at),
        "idle_minutes": minutes,
    }


# ── One org ─────────────────────────────────────────────────────────────────


async def _first_miss(db: Any, row: Any) -> bool:
    """Record the fingerprint and send ONE bell. False when another process
    won the insert, or the run moved since the read."""
    made = (await db.execute(text(_FIRST_MISS_SQL), {
        "rid": str(row.id), "reason": row.reason, "seen": row.life_at,
    })).fetchone()
    if made is None:
        return False
    client = agent_oauth.client_label(row.client_via)
    # The actor is the client stamp, as EA12-8 does for a question, so
    # `notifiable()` keeps the run's member. `notify` drops a member who
    # can no longer open the task (rule 3), and the fingerprint stays.
    await notify(
        db, recipients=[row.member_email], kind=NUDGE_KIND, task_id=str(row.task_id),
        actor_id=row.client_via,
        excerpt=excerpt_of(_nudge_text(row.reason, client, _minutes(row.idle_s))),
    )
    return True


async def _second_miss(db: Any, row: Any) -> bool:
    """Open the recovery record ONCE, and post its two system lines."""
    minutes = _minutes(row.idle_s)
    made = (await db.execute(text(_SECOND_MISS_SQL), {
        "sid": str(row.strand_id),
        "evidence": json.dumps(_evidence(row, minutes), ensure_ascii=False),
    })).fetchone()
    if made is None:
        return False
    owner = await agent_runs.member_name(db, row.member_email)
    client = agent_oauth.client_label(row.client_via)
    await agent_runs.write_strand_line(db, row, _run_line(row.reason, minutes, owner))
    await record_activity(
        db, activity_type="system", created_by=SWEEP_ACTOR, task_id=str(row.task_id),
        body=_task_line(row.reason, client, minutes, owner),
        meta={"agent_run_id": str(row.id), "agent_run_strand_id": str(row.strand_id),
              "strand_reason": row.reason},
    )
    return True


async def _early_nudge(db: Any, row: Any) -> bool:
    """EOS-5. Write the marker and send ONE bell for a quiet run that blocks
    open work. False when another process holds the lock, or the run moved,
    or the marker exists already.

    The lease does not change, and the run and the task do not move. The
    marker is a task timeline row, so it touches no clock of the run, and
    the first miss of SW-10a still comes at the end of the lease."""
    got = (await db.execute(text(_EARLY_LOCK_SQL),
                            {"k": f"agent_blocker_nudge:{row.id}"})).scalar()
    if not got:
        return False
    still = (await db.execute(text(_early_still_sql()), {
        "rid": str(row.id), "seen": row.life_at,
    })).fetchone()
    if still is None:
        return False
    minutes = _minutes(row.idle_s)
    client = agent_oauth.client_label(row.client_via)
    owner = await agent_runs.member_name(db, row.member_email)
    await record_activity(
        db, activity_type="system", created_by=SWEEP_ACTOR, task_id=str(row.task_id),
        body=_early_line(row.reason, client, minutes, owner),
        meta={EARLY_NUDGE_META_KEY: True, "agent_run_id": str(row.id),
              "seen_activity_at": row.life_at.isoformat(), "strand_reason": row.reason},
    )
    # The actor is the client stamp, as the first miss does, so
    # `notifiable()` keeps the run's member.
    await notify(
        db, recipients=[row.member_email], kind=NUDGE_KIND, task_id=str(row.task_id),
        actor_id=row.client_via, excerpt=excerpt_of(_early_text(row.reason, client, minutes)),
    )
    return True


def _unread_text(client: str, minutes: int) -> str:
    """The excerpt of the one bell of an unread steer (SW-64b). It holds no
    body of the steer, so it shows nothing that the sender did not write."""
    return (f"{client} did not read your steer for {minutes} minutes. "
            "Open the run to steer it again, or stop it.")


def _unread_line(client: str, minutes: int) -> str:
    """The ``system`` row of an unread steer on the task timeline: the
    marker. It names no sender and holds no body."""
    return (f"The agent run of {client} did not read a steer for {minutes} minutes. "
            "The sender got one nudge.")


async def _unread_bell(db: Any, row: Any) -> bool:
    """SW-64b. Write the marker and send ONE bell to the sender of a steer
    that the agent did not read. False when another process holds the lock,
    or the notice was read, or the run stopped, or the marker exists.

    The marker is a task timeline row, never a run activity, so no clock of
    the run moves. ``notify`` drops a sender who can no longer open the task
    (rule 3), and the marker stays, so that notice counts as belled."""
    got = (await db.execute(text(_EARLY_LOCK_SQL),
                            {"k": agent_notices.unread_bell_lock_key(row.id)})).scalar()
    if not got:
        return False
    still = (await db.execute(text(agent_notices.unread_bell_still_sql(SWEEP_ACTOR)),
                              {"nid": str(row.id)})).fetchone()
    if still is None:
        return False
    minutes = _minutes(row.age_s)
    client = agent_oauth.client_label(row.client_via)
    marker = await record_activity(
        db, activity_type="system", created_by=SWEEP_ACTOR, task_id=str(row.task_id),
        body=_unread_line(client, minutes),
        meta={agent_notices.UNREAD_BELL_META_KEY: True, "agent_notice_id": str(row.id),
              "agent_run_id": str(row.run_id)},
    )
    # The actor is the sweep, so `notifiable()` keeps the sender. The bell
    # goes to the sender only, never to the run's member as such.
    await notify(
        db, recipients=[row.sender_email], kind=NUDGE_KIND, task_id=str(row.task_id),
        actor_id=SWEEP_ACTOR, activity_id=str(marker.id) if marker is not None else None,
        excerpt=excerpt_of(_unread_text(client, minutes)),
    )
    return True


async def _one_run(db: Any, row: Any, result: TickResult) -> None:
    """The first miss, or the second miss, or nothing. Any other state writes
    nothing: a nudge inside its window, or a recovery record already open."""
    if row.strand_id is None:
        result.nudged += int(await _first_miss(db, row))
    elif row.recovered_at is None and row.window_passed:
        result.recovered += int(await _second_miss(db, row))


async def _each(db: Any, items: list[Any], step: Any, result: TickResult) -> None:
    """Run *step* for each item in a savepoint of its own, so one failure
    does not undo the others, and a later step of the org still runs."""
    for item in items:
        try:
            async with db.begin_nested():
                await step(item)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one run must not hide the others
            result.failed += 1
            _log.warning("projects.agent_run_sweep.run_failed", error=type(exc).__name__)


async def run_org(org: str, result: TickResult) -> None:
    """One org's share of a tick, in ONE tenant session. Each run gets its
    own savepoint, in every step, so one failure does not undo the others.

    1. Close each run of the old archive shape (spec §12.6, part 1 item 2).
    2. Close each run whose task is closed (done, cancelled or archived)
       and whose lease ended. The task is never touched (H-409 item 1).
    3. Clear each open strand that no longer fits its run.
    4. The first or the second miss of each stranded run. LIMIT-1b: while
       ``AGENT_LIMIT_ALERTS_ORGS`` holds the org, the ``agent_quiet`` miss
       of a paused run is skipped.
    5. EOS-5, only while ``AGENT_BLOCKER_NUDGE_ORGS`` holds the org: the
       early nudge of each quiet run that blocks open work. A paused run
       gets none.
    6. SW-64b, only while ``AGENT_NOTICES_ORGS`` holds the org: one bell to
       the sender of each steer or pause that no agent read in 10 minutes.
    """
    async with tenant_session(org) as db:

        async def close_archived(run_id: str) -> None:
            await agent_runs.close_archived_run(db, await agent_runs.load_run(db, run_id))
            result.closed += 1

        async def close_closed_task(item: tuple[str, str]) -> None:
            run_id, why = item
            await agent_runs.close_closed_task_run(db, await agent_runs.load_run(db, run_id), why)
            result.closed += 1

        async def one(row: Any) -> None:
            await _one_run(db, row, result)

        await _each(db, await agent_runs.archive_applied_run_ids(db, limit=MAX_PER_ORG),
                    close_archived, result)
        await _each(db, await agent_runs.closed_task_runs(db, limit=MAX_PER_ORG),
                    close_closed_task, result)
        result.cleared += len((await db.execute(text(_CLEAR_SQL))).fetchall())
        skip = agent_oauth.limit_alerts_allowed(org)
        rows = (await db.execute(text(_stranded_sql(skip)), {
            "n": MAX_PER_ORG, "window": agent_run_lease_s(),
        })).fetchall()
        await _each(db, list(rows), one, result)
        if blocker_nudge_allowed(org):

            async def early_one(row: Any) -> None:
                result.early += int(await _early_nudge(db, row))

            early = (await db.execute(text(_early_sql(skip)), {
                "n": MAX_PER_ORG, "closed": list(CLOSED_CATEGORIES),
            })).fetchall()
            await _each(db, list(early), early_one, result)
        if agent_notices_allowed(org):

            async def unread_one(row: Any) -> None:
                result.steer_unread += int(await _unread_bell(db, row))

            unread = (await db.execute(
                text(agent_notices.unread_bell_sql(SWEEP_ACTOR)),
                {"n": agent_notices.UNREAD_BELL_MAX},
            )).fetchall()
            await _each(db, list(unread), unread_one, result)


async def run_tick() -> TickResult:
    """One pass over every org. With either flag off it reads nothing."""
    result = TickResult()
    if not (sweep_enabled() and agent_runs_enabled()):
        return result
    orgs = await _organization_ids()
    result.orgs = len(orgs)
    for org in orgs:
        if _stopping.is_set():
            break
        try:
            await run_org(org, result)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one org must not hide the others
            result.failed += 1
            _log.warning("projects.agent_run_sweep.org_failed", error=type(exc).__name__)
    if (result.closed or result.cleared or result.nudged or result.recovered
            or result.failed or result.early or result.steer_unread):
        _log.info("projects.agent_run_sweep.tick", orgs=result.orgs, closed=result.closed,
                  cleared=result.cleared, nudged=result.nudged,
                  recovered=result.recovered, failed=result.failed, early=result.early,
                  steer_unread=result.steer_unread)
    return result


async def _loop() -> None:
    while not _stopping.is_set():
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never let one bad tick end the loop
            _log.warning("projects.agent_run_sweep.loop_error", error=type(exc).__name__)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(_stopping.wait(), timeout=SWEEP_EVERY_SECS)


async def start_agent_run_sweep() -> bool:
    """Start the sweep when ``agent_run_sweep_enabled`` is on. Idempotent.

    With the flag off it starts no task, logs once, and returns False.
    """
    global _task
    if not sweep_enabled():
        _log.info("projects.agent_run_sweep.disabled")
        return False
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="agent-run-sweep")
    _log.info("projects.agent_run_sweep.started", tick_secs=SWEEP_EVERY_SECS,
              max_per_org=MAX_PER_ORG)
    return True


async def stop_agent_run_sweep() -> None:
    """Stop the sweep and wait for a tick in progress. Safe when it never
    started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    if task is None or task.done():
        return
    _done, pending = await asyncio.wait({task}, timeout=STOP_GRACE_SECONDS)
    for still in pending:
        _log.warning("projects.agent_run_sweep.stop_timed_out")
        still.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await still


def loop_running() -> bool:
    return _task is not None and not _task.done()


__all__ = [
    "EARLY_NUDGE_META_KEY",
    "MAX_PER_ORG",
    "NUDGE_KIND",
    "SWEEP_ACTOR",
    "SWEEP_EVERY_SECS",
    "TickResult",
    "loop_running",
    "run_org",
    "run_tick",
    "start_agent_run_sweep",
    "stop_agent_run_sweep",
    "sweep_enabled",
]
