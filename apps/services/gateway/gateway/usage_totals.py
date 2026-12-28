"""The daily totals of module use and acts, and their retention (USG-2).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.2, §4.3 and §5.2
(task 7035, D279). This module is the ONE writer of ``usage_day``.

**The job.** :func:`seed` is a ``worker.seed_hooks`` hook. It queues one
:data:`KIND` job for each listed org and UTC hour. A dedupe key holds a live job
only, so the hook asks ``queue.seen_key`` first. The job computes the last
:data:`DAYS` India days again and replaces those rows. It is a ``session``
handler, so the delete, the inserts and ``done`` commit together.

**Modules.** Each minute counts once: it goes to the module with the earliest
``at``. The other module keeps its visit. A visit is a row with no row of that
module in the 30 minutes before it. The read starts 30 minutes before the first
day, so a stay over midnight is one visit.

**Acts (§4.2).** Each act comes from a table that exists. Three rules hold for
all of them:

* the address must match a member of the org, so ``system:internal``, the
  scheduler and a system package never count,
* an act from before ``app_user.created_at`` never counts, because a purge keeps
  the apps, the workflows and the audit rows of the person,
* an act of an outside agent never counts (§2). ``app_audit`` marks one with
  ``via``. The other tables hold no such mark.

**The prune.** :func:`prune_hook` deletes minutes after 30 days and totals after
60 days. ⚠️ It does not read the flag. A flag that goes off must not keep the
rows of a person for longer (§9 item 6).

The gate of the seed and the job is ``USAGE_PRESENCE_ORGS``
(``usage_presence.presence_allowed``). Off, neither runs a statement.
``gateway/main.py`` imports this module at start. The box needs ``JOB_QUEUE`` on.

Fence: ``tests/unit/test_usage_totals_r8.py`` (R8).
"""
from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from acb_common import get_logger
from acb_common.db import current_tenant, tenant_session
from sqlalchemy import text

from gateway.jobs import queue, worker
from gateway.usage_presence import presence_allowed

_log = get_logger("gateway.usage_totals")

#: The kind of the totals job.
KIND = "usage_totals"
#: A day is a calendar day in India, as ``store.RANGE_TZ`` of the Console.
USAGE_TZ = "Asia/Kolkata"
#: The India days that one run computes again, today included.
DAYS = 3
#: The retention of §5.2.
MINUTE_DAYS = 30
DAY_DAYS = 60

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: Two runs of one org at the same time would write the same rows.
_LOCK_SQL = (
    "SELECT pg_advisory_xact_lock(hashtextextended("
    "'usage_totals:' || current_setting('app.tenant_id', true), 0))"
)

_CLEAR_SQL = (
    f"DELETE FROM usage_day WHERE organization_id = {_BOUND_ORG} "
    "AND day >= CAST(:first AS date) AND day <= CAST(:last AS date)"
)

#: ``before`` is the minute of the row of the same module before this one.
#: ``place`` is 1 for the module that gets the minute.
_MODULES_SQL = f"""
INSERT INTO usage_day (organization_id, user_id, day, kind, key, app_id, count, minutes)
SELECT organization_id, user_id, day, 'module', module, app_id, visits, minutes
  FROM (
    SELECT organization_id, user_id, module, app_id,
           CAST(minute AT TIME ZONE '{USAGE_TZ}' AS date) AS day,
           count(*) FILTER (WHERE before IS NULL
                            OR minute - before > interval '30 minutes') AS visits,
           count(*) FILTER (WHERE place = 1) AS minutes
      FROM (
        SELECT m.*,
               lag(minute) OVER (PARTITION BY user_id, module
                                 ORDER BY minute, at, app_id) AS before,
               row_number() OVER (PARTITION BY user_id, minute
                                  ORDER BY at, module, app_id) AS place
          FROM usage_minute m
         WHERE m.organization_id = {_BOUND_ORG}
           AND m.minute >= CAST(:lo AS timestamptz) - interval '30 minutes'
           AND m.minute < CAST(:hi AS timestamptz)
      ) seen
     WHERE minute >= CAST(:lo AS timestamptz)
     GROUP BY organization_id, user_id, module, app_id, 5
  ) sums
 WHERE visits > 0 OR minutes > 0
"""

#: The first India day with a presence row of the bound org, or NULL. It is the
#: evidence that the flag was on. ``usage_day`` holds a day longer than
#: ``usage_minute`` does, so the floor does not move up as the rows go.
_FLOOR_SQL = (
    f"SELECT LEAST((SELECT CAST(min(minute) AT TIME ZONE '{USAGE_TZ}' AS date) "
    f"FROM usage_minute WHERE organization_id = {_BOUND_ORG}), "
    f"(SELECT min(day) FROM usage_day WHERE organization_id = {_BOUND_ORG} "
    "AND kind = 'module'))"
)

#: Each act of §4.2: its SELECT of ``(app_id, who, at)``, with the filters of the
#: spec. ``test_usage_closed_keys.py`` holds the keys equal to ``ACT_KEYS``.
#:
#: An outside agent is not a person. It can make an app and publish one, and
#: those audit rows hold ``via``. It reaches no route of another act
#: (``test_an_outside_agent_reaches_two_act_routes_only``). The audit row of an
#: old app holds no ``via``, so that app counts as made by a person.
ACT_SOURCES: dict[str, str] = {
    "app_made": (
        f"SELECT a.id, a.owner_email, a.created_at FROM apps a "
        f"WHERE a.organization_id = {_BOUND_ORG} AND NOT EXISTS ("
        f"SELECT 1 FROM app_audit c WHERE c.organization_id = {_BOUND_ORG} "
        "AND c.app_id = a.id AND c.kind = 'action' "
        "AND c.detail ->> 'op' = 'package.create' AND c.detail ->> 'via' IS NOT NULL)"
    ),
    "app_published": (
        f"SELECT app_id, user_email, at FROM app_audit WHERE organization_id = {_BOUND_ORG} "
        "AND kind = 'publish' AND detail ->> 'op' IS NULL "
        "AND detail ->> 'repair_of' IS NULL AND detail ->> 'via' IS NULL"
    ),
    "app_shared": (
        f"SELECT app_id, user_email, at FROM app_audit WHERE organization_id = {_BOUND_ORG} "
        "AND kind = 'action' AND detail ->> 'via' IS NULL "
        "AND (detail ->> 'action' = 'grant_upsert' OR detail ->> 'op' = 'package.share')"
    ),
    "person_invited": (
        "SELECT CAST(NULL AS uuid), invited_by, invited_at FROM app_user "
        f"WHERE organization_id = {_BOUND_ORG}"
    ),
    "tool_connected": (
        "SELECT CAST(NULL AS uuid), connected_by, created_at FROM integration_connections "
        f"WHERE organization_id = {_BOUND_ORG}"
    ),
    "assistant_connected": (
        "SELECT CAST(NULL AS uuid), member_email, created_at FROM agent_connection "
        f"WHERE organization_id = {_BOUND_ORG}"
    ),
    "workflow_made": (
        "SELECT CAST(NULL AS uuid), owner_email, created_at FROM workflows "
        f"WHERE organization_id = {_BOUND_ORG}"
    ),
    "workflow_run": (
        "SELECT CAST(NULL AS uuid), started_by, started_at FROM workflow_runs "
        f"WHERE organization_id = {_BOUND_ORG} "
        "AND trigger_kind = 'manual' AND run_mode IS DISTINCT FROM 'safe'"
    ),
}


def _act_sql(source: str) -> str:
    return f"""
INSERT INTO usage_day (organization_id, user_id, day, kind, key, app_id, count, minutes)
SELECT u.organization_id, u.id, CAST(s.at AT TIME ZONE '{USAGE_TZ}' AS date),
       'act', CAST(:key AS text), s.app_id, count(*), 0
  FROM ({source}) AS s (app_id, who, at)
  JOIN app_user u ON lower(u.email) = lower(s.who)
                 AND u.organization_id = {_BOUND_ORG}
 WHERE s.at >= CAST(:lo AS timestamptz)
   AND s.at < CAST(:hi AS timestamptz)
   AND s.at >= u.created_at
 GROUP BY u.organization_id, u.id, 3, s.app_id
"""


_PRUNE_MINUTES_SQL = (
    f"DELETE FROM usage_minute WHERE organization_id = {_BOUND_ORG} "
    "AND minute < CAST(:before AS timestamptz)"
)
_PRUNE_DAYS_SQL = (
    f"DELETE FROM usage_day WHERE organization_id = {_BOUND_ORG} "
    "AND day < CAST(:before AS date)"
)


def _now() -> datetime:
    """The clock of the job. A test replaces it."""
    return datetime.now(UTC)


def window(now: datetime) -> tuple[date, date, datetime, datetime]:
    """``(first, last, lo, hi)``: the last :data:`DAYS` India days, today
    included. ``hi`` is midnight in India after today."""
    tz = ZoneInfo(USAGE_TZ)
    last = now.astimezone(tz).date()
    first = last - timedelta(days=DAYS - 1)
    return (first, last, datetime.combine(first, time(), tz),
            datetime.combine(last + timedelta(days=1), time(), tz))


async def compute(db: Any, now: datetime) -> None:
    """Replace the totals of the last :data:`DAYS` India days of the bound org,
    in the transaction of the caller. A second run gives the same rows.

    No act from before the first presence day of the org counts, and an org with
    no presence row gets no act. So the totals hold no day from before the flag
    came on."""
    first, last, lo, hi = window(now)
    await db.execute(text(_LOCK_SQL))
    await db.execute(text(_CLEAR_SQL), {"first": first, "last": last})
    await db.execute(text(_MODULES_SQL), {"lo": lo, "hi": hi})
    floor = (await db.execute(text(_FLOOR_SQL))).scalar()
    if floor is None:
        return
    lo = max(lo, datetime.combine(floor, time(), ZoneInfo(USAGE_TZ)))
    for key, source in ACT_SOURCES.items():
        await db.execute(text(_act_sql(source)), {"key": key, "lo": lo, "hi": hi})


async def run_job(db: Any, payload: dict[str, Any]) -> None:
    """The ``session`` handler of :data:`KIND`. The org is the one that the
    worker binds, never a value of the payload."""
    org = current_tenant()
    if not org:
        raise RuntimeError("the totals job needs a bound org")
    if presence_allowed(org):
        await compute(db, _now())


def hour_key(now: datetime) -> str:
    """The dedupe key of the UTC hour of *now*."""
    return f"{KIND}:{now.astimezone(UTC).strftime('%Y-%m-%dT%H')}"


async def seed(org: str, now: datetime) -> None:
    """The ``worker.seed_hooks`` hook: one job for each listed org and hour."""
    if not presence_allowed(org):
        return
    key = hour_key(now)
    async with tenant_session(org) as db:
        if not await queue.seen_key(db, KIND, key):
            await queue.enqueue(db, KIND, {}, dedupe_key=key, now=now)


async def prune(db: Any, today: date) -> dict[str, int]:
    """Delete the old rows of the bound org. Raises on a failure."""
    minutes = await db.execute(text(_PRUNE_MINUTES_SQL), {
        "before": datetime.combine(today, time(), UTC) - timedelta(days=MINUTE_DAYS)})
    days = await db.execute(text(_PRUNE_DAYS_SQL), {
        "before": today - timedelta(days=DAY_DAYS)})
    return {"minutes": int(minutes.rowcount or 0), "days": int(days.rowcount or 0)}


async def prune_hook(db: Any, today: date) -> None:
    """The ``worker.prune_hooks`` hook. It never raises: a hook that raises
    fails the whole prune of the org. The savepoint keeps the transaction
    usable, and the log names the class only."""
    try:
        async with db.begin_nested():
            gone = await prune(db, today)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("usage_totals.prune_failed", error=type(exc).__name__)
        return
    if any(gone.values()):
        _log.info("usage_totals.pruned", **gone)


def register(*, replace: bool = False) -> None:
    """Register the kind, the seed hook and the prune hook, once."""
    worker.register(KIND, run_job, replace=replace, effect="own_rows")
    if seed not in worker.seed_hooks:
        worker.seed_hooks.append(seed)
    if prune_hook not in worker.prune_hooks:
        worker.prune_hooks.append(prune_hook)


register()
