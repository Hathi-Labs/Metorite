"""The push of the daily totals to the Customer Console, and the forget (USG-3).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §5.3 (task 7036, D279).
The box calls the Console, and the Console never calls the box. This module is
the ONE writer of ``usage_push_mark``, ``usage_push_member`` and
``usage_forget``. ``acb_auth.console_resolve`` is the one Console client.

**The job.** :func:`seed` is a ``worker.seed_hooks`` hook. It queues one
:data:`KIND` job for each UTC hour of an org that ``USAGE_PUSH_ORGS`` lists, and
of an org with a forget that waits. The job gets ONE try, so a Console that is
down costs one call for each org and hour. The marks hold what is still to send,
so the next hour goes on from there.

**The order.** The forgets go first, and then the pushes. A forget that fails
stops the pushes of the org. If not, a later forget would delete the new rows of
a person who was invited again.

**The two forgets.** A push that ended with no answer here can still commit in the
Console, after the forget. So each run sends each forget that waits, and the row
goes only after a 200 to a send at least :data:`FORGET_AGAIN` after the purge. A
row that waits stops each push of that address, and of no other address.

**The pause.** A call with no answer stops the calls of each org for
:data:`PAUSE_S`, so a dead Console does not hold the worker for each org in turn.
A job in the pause makes one new job for the end of the pause. The pause is in
the memory of the process, so a restart ends it.

**What changed.** The database makes the SHA-256 of the sorted rows of each
person and India day, for the last :data:`DAYS` days. A digest that differs from
the mark is sent. A mark with no rows now is sent with ``rows: []``, and that
clears the day in the Console. A mark is written only after a 200, and never for
a person that the Console dropped. That person is tried again on the next India
day (``usage_push_member.dropped_on``). A batch that the Console refuses (422)
gets no mark, the other batches go on, and the run fails at its end.

**The lock.** One advisory lock for each org keeps two runs apart. The run holds
it in a transaction of its own through the calls, because the pooler allows no
session lock. That transaction does nothing else. Each other statement runs in
its own short session, and no such session is open during a call.

**The queue of other kinds.** The worker runs one job at a time. So each call has
the short timeout of the client, and no new call starts after :data:`BUDGET_S`.
So the calls of one job end within 40 s, the forgets included.

**A purge at the same time.** The job locks the ``app_user`` rows ``FOR KEY
SHARE`` before it writes the member rows and the marks. :func:`record_forget`
locks the row ``FOR UPDATE`` first, and then it reads ``usage_push_member``. So
one of the two waits, and no send of a person starts without the evidence.

🔴 **No address in a log line or an error.** Each fault of the job becomes
:class:`UsagePushFailed` with our own word, because a database error can echo a
value and the queue stores the text of the error.

Off by default. Off, the job sends no totals, but a forget still goes.
``gateway/main.py`` imports this module at start. The box needs ``JOB_QUEUE`` on.

Fences: ``tests/unit/test_usage_push.py``, ``tests/unit/test_usage_push_r8.py``
(R8).
"""
from __future__ import annotations

import time as _clock
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from acb_common import get_logger, get_settings
from acb_common.db import tenant_session
from sqlalchemy import text

from gateway import usage_totals
from gateway.jobs import queue, worker

_log = get_logger("gateway.usage_push")

#: The kind of the push job.
KIND = "usage_push"
#: The job's own policy line (BR-7a): it writes rows of the Console.
POLICY = (
    "D279: counts and keys of a closed list only, of an org that USAGE_PUSH_ORGS "
    "lists, to the Customer Console. A forget of a purged person needs no flag"
)
#: The India days that the job looks at, today included. The door takes 35.
DAYS = 34
#: The people of one push, and the addresses of one forget (the door's limits).
PEOPLE = 500
FORGETS = 100
#: No new call starts this many seconds after the first one.
BUDGET_S = 30.0
#: The seconds with no call of any org, after a call with no answer.
PAUSE_S = 600.0
#: The dedupe key of the job at the end of the pause. One for each org is live.
PAUSED_KEY = f"{KIND}:paused"
#: The row of a forget goes only after a send that is this much later.
FORGET_AGAIN = "1 hour"
#: The job waits this long after the seed, so the totals of the hour go first.
AFTER_TOTALS = timedelta(minutes=2)
#: The Console holds no named row of an older day, so a forget has no use then.
FORGET_LIFE = "13 months"
#: A forget that waits longer gives an error line each day.
FORGET_WAITS = timedelta(days=1)

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_LOCK_SQL = (
    "SELECT pg_try_advisory_xact_lock(hashtextextended("
    "'usage_push:' || current_setting('app.tenant_id', true), 0))"
)
_SLUG_SQL = f"SELECT slug FROM organization WHERE id = {_BOUND_ORG}"

#: The digest of the sorted rows of one person and day. The day is in the mark.
#: USG-4 adds the department and the role to it, and then each day goes again.
_DIGEST = (
    "encode(sha256(convert_to(string_agg("
    "CAST(jsonb_build_array(d.kind, d.key, d.app_id, d.count, d.minutes) AS text), E'\\n' "
    "ORDER BY d.kind COLLATE \"C\", d.key COLLATE \"C\", d.app_id), 'UTF8')), 'hex')"
)

#: Each person and day whose digest differs from the mark, the newest day first.
_CHANGED_SQL = f"""
SELECT COALESCE(n.day, m.day) AS day,
       CAST(COALESCE(n.user_id, m.user_id) AS text) AS user_id
  FROM (SELECT d.user_id, d.day, {_DIGEST} AS digest
          FROM usage_day d
         WHERE d.organization_id = {_BOUND_ORG}
           AND d.day BETWEEN CAST(:first AS date) AND CAST(:last AS date)
         GROUP BY d.user_id, d.day) n
  FULL JOIN (SELECT user_id, day, digest FROM usage_push_mark
              WHERE organization_id = {_BOUND_ORG}
                AND day BETWEEN CAST(:first AS date) AND CAST(:last AS date)) m
    ON m.user_id = n.user_id AND m.day = n.day
 WHERE n.digest IS DISTINCT FROM m.digest
 ORDER BY 1 DESC, 2
"""

_OLD_MARKS_SQL = (
    f"DELETE FROM usage_push_mark WHERE organization_id = {_BOUND_ORG} "
    "AND day < CAST(:first AS date)"
)

#: The people of a batch who still exist, and the evidence that they were sent.
#: ``FOR KEY SHARE`` waits for a purge, and then the purged row is not here. An
#: address with a forget row waits, and so does a person who was dropped today.
_SENT_SQL = f"""
WITH live AS (
    SELECT u.id FROM app_user u
     WHERE u.organization_id = {_BOUND_ORG}
       AND u.id = ANY(CAST(:ids AS uuid[]))
       AND NOT EXISTS (SELECT 1 FROM usage_forget f
                        WHERE f.organization_id = {_BOUND_ORG}
                          AND f.email = lower(btrim(u.email)))
       AND NOT EXISTS (SELECT 1 FROM usage_push_member m
                        WHERE m.organization_id = {_BOUND_ORG}
                          AND m.user_id = u.id
                          AND m.dropped_on = CAST(:today AS date))
     ORDER BY u.id
       FOR KEY SHARE OF u
), put AS (
    INSERT INTO usage_push_member (organization_id, user_id)
    SELECT {_BOUND_ORG}, id FROM live
    ON CONFLICT DO NOTHING
)
SELECT CAST(id AS text) AS id FROM live
"""

#: The rows and their digest, from one read, so the mark is of what was sent.
_ROWS_SQL = f"""
SELECT CAST(u.id AS text) AS user_id, lower(btrim(u.email)) AS email,
       s.digest, s.rows
  FROM app_user u
  LEFT JOIN (
    SELECT d.user_id, {_DIGEST} AS digest,
           jsonb_agg(jsonb_build_object(
               'kind', d.kind, 'key', d.key, 'app_id', d.app_id,
               'count', d.count, 'minutes', d.minutes)
               ORDER BY d.kind COLLATE "C", d.key COLLATE "C", d.app_id) AS rows
      FROM usage_day d
     WHERE d.organization_id = {_BOUND_ORG}
       AND d.day = CAST(:day AS date)
       AND d.user_id = ANY(CAST(:ids AS uuid[]))
     GROUP BY d.user_id
  ) s ON s.user_id = u.id
 WHERE u.organization_id = {_BOUND_ORG}
   AND u.id = ANY(CAST(:ids AS uuid[]))
 ORDER BY u.id
"""

_MARK_SQL = f"""
WITH live AS (
    SELECT id FROM app_user
     WHERE organization_id = {_BOUND_ORG} AND id = ANY(CAST(:ids AS uuid[]))
     ORDER BY id
       FOR KEY SHARE
)
INSERT INTO usage_push_mark (organization_id, user_id, day, digest)
SELECT {_BOUND_ORG}, live.id, CAST(:day AS date), sent.digest
  FROM unnest(CAST(:ids AS uuid[]), CAST(:digests AS text[])) AS sent (id, digest)
  JOIN live ON live.id = sent.id
ON CONFLICT (user_id, organization_id, day) DO UPDATE SET digest = excluded.digest
"""

_UNMARK_SQL = (
    f"DELETE FROM usage_push_mark WHERE organization_id = {_BOUND_ORG} "
    "AND day = CAST(:day AS date) AND user_id = ANY(CAST(:ids AS uuid[]))"
)

_DROPPED_SQL = (
    f"UPDATE usage_push_member SET dropped_on = CAST(:today AS date) "
    f"WHERE organization_id = {_BOUND_ORG} AND user_id = ANY(CAST(:ids AS uuid[]))"
)

_WAITS_SQL = f"SELECT EXISTS (SELECT 1 FROM usage_forget WHERE organization_id = {_BOUND_ORG})"
#: Each row that waits, and if a 200 to a send from now on may delete it. The
#: database clock is on both sides, so the clock of the box has no part in it.
_FORGETS_SQL = (
    f"SELECT email, created_at <= clock_timestamp() - interval '{FORGET_AGAIN}' AS late "
    f"FROM usage_forget WHERE organization_id = {_BOUND_ORG} ORDER BY created_at, email"
)
_FORGOTTEN_SQL = (
    f"DELETE FROM usage_forget WHERE organization_id = {_BOUND_ORG} "
    "AND email = ANY(CAST(:emails AS text[]))"
)

_LOCK_PERSON_SQL = (
    f"SELECT id FROM app_user WHERE organization_id = {_BOUND_ORG} "
    "AND id = CAST(:uid AS uuid) FOR UPDATE"
)
_RECORD_FORGET_SQL = f"""
INSERT INTO usage_forget (organization_id, email, created_at)
SELECT {_BOUND_ORG}, CAST(:email AS text), clock_timestamp()
 WHERE EXISTS (SELECT 1 FROM usage_push_member
                WHERE organization_id = {_BOUND_ORG} AND user_id = CAST(:uid AS uuid))
ON CONFLICT (organization_id, email) DO UPDATE SET created_at = excluded.created_at
"""

_PRUNE_FORGETS_SQL = (
    f"DELETE FROM usage_forget WHERE organization_id = {_BOUND_ORG} "
    f"AND created_at < CAST(:now AS timestamptz) - interval '{FORGET_LIFE}'"
)
_LATE_SQL = (
    f"SELECT count(*) AS n, min(created_at) AS oldest FROM usage_forget "
    f"WHERE organization_id = {_BOUND_ORG} AND created_at < CAST(:before AS timestamptz)"
)


#: The end of the pause, on the monotonic clock of the process.
_paused_until = 0.0


def _pause_left() -> float:
    return max(0.0, _paused_until - _clock.monotonic())


class UsagePushFailed(Exception):
    """A run that stopped. The message is a word of ours, never a value."""


def push_allowed(organization_id: str | None) -> bool:
    """True when ``USAGE_PUSH_ORGS`` holds the org, or holds ``*``.

    The one reader of the flag. The seed and the job ask it. It reads
    ``get_settings()`` on each call, so a flag reload applies a change. A fault
    reads as off. Default empty, so OFF. A forget never asks it.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        raw = str(getattr(get_settings(), "usage_push_orgs", "") or "")
    except Exception:
        return False
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def _now() -> datetime:
    """The clock of the job. A test replaces it."""
    return datetime.now(UTC)


def window(now: datetime) -> tuple[date, date]:
    """The first and the last of the :data:`DAYS` India days, today included."""
    last = now.astimezone(ZoneInfo(usage_totals.USAGE_TZ)).date()
    return last - timedelta(days=DAYS - 1), last


# ── The forget ──────────────────────────────────────────────────────────────


async def record_forget(db: Any, uid: str, email: str) -> None:
    """The half of the purge of a member, in the transaction of the purge and
    before its deletes. It writes one ``usage_forget`` row when the box ever sent
    a row of the person. It reads no flag. The time of the row is after the person
    lock, so no send of the person starts after it.

    The lock of the totals comes first. Without it, the totals job could hold
    the ``usage_day`` rows of the person and wait for the person row, while the
    purge holds the person row and waits for the ``usage_day`` rows."""
    await db.execute(text(usage_totals._LOCK_SQL))
    await db.execute(text(_LOCK_PERSON_SQL), {"uid": uid})
    # A new statement, so it reads what a job committed before the lock.
    await db.execute(text(_RECORD_FORGET_SQL), {"uid": uid, "email": email})


async def _send_forgets(org: str, slug: str, until: float) -> bool:
    """Send each forget that waits, once. False when the time is over."""
    from acb_auth.console_resolve import forget_usage_on_console

    async with tenant_session(org) as db:
        rows = [(str(r.email), bool(r.late)) for r in await db.execute(text(_FORGETS_SQL))]
    for at in range(0, len(rows), FORGETS):
        if _clock.monotonic() > until:
            return False
        part = rows[at:at + FORGETS]
        await forget_usage_on_console(org_slug=slug, emails=[email for email, _ in part])
        late = [email for email, is_late in part if is_late]
        if late:
            async with tenant_session(org) as db:
                await db.execute(text(_FORGOTTEN_SQL), {"emails": late})
    return True


# ── The push ────────────────────────────────────────────────────────────────


async def _send_batch(org: str, slug: str, day: date, ids: list[str], today: date) -> None:
    """Send one day of at most :data:`PEOPLE` people, and mark what was taken."""
    from acb_auth.console_resolve import push_usage_days_on_console

    async with tenant_session(org) as db:
        # The evidence commits before the call.
        live = [str(i) for i in (await db.execute(
            text(_SENT_SQL), {"ids": ids, "today": today})).scalars()]
        rows = (await db.execute(text(_ROWS_SQL), {"day": day, "ids": live})).mappings().all()
    people = [dict(r) for r in rows]
    if not people:
        return
    dropped = set(await push_usage_days_on_console(
        org_slug=slug, day=day,
        people=[{"email": p["email"], "department": None, "role": "unknown",
                 "rows": p["rows"] or []} for p in people]))
    taken = [p for at, p in enumerate(people) if at not in dropped]
    marks = [p for p in taken if p["digest"]]
    clear = [p["user_id"] for p in taken if not p["digest"]]
    out = [p["user_id"] for at, p in enumerate(people) if at in dropped]
    async with tenant_session(org) as db:
        if marks:
            await db.execute(text(_MARK_SQL), {
                "day": day, "ids": [p["user_id"] for p in marks],
                "digests": [p["digest"] for p in marks]})
        if clear:
            await db.execute(text(_UNMARK_SQL), {"day": day, "ids": clear})
        if out:
            await db.execute(text(_DROPPED_SQL), {"today": today, "ids": out})


async def _send_days(org: str, slug: str, now: datetime, until: float) -> bool:
    """Send each person and day that changed. False when the time is over.

    A batch that the Console refuses stops no other batch. The run raises at the
    end, with the count only."""
    from acb_auth.console_resolve import ConsoleUsageRefused

    first, last = window(now)
    async with tenant_session(org) as db:
        await db.execute(text(_OLD_MARKS_SQL), {"first": first})
        changed = (await db.execute(text(_CHANGED_SQL), {"first": first, "last": last})).all()
    days: dict[date, list[str]] = {}
    for day, user_id in changed:
        days.setdefault(day, []).append(user_id)
    batches = [(day, ids[at:at + PEOPLE])
               for day, ids in days.items() for at in range(0, len(ids), PEOPLE)]
    refused, in_time = 0, True
    for day, ids in batches:
        if _clock.monotonic() > until:
            in_time = False
            break
        try:
            await _send_batch(org, slug, day, ids, last)
        except ConsoleUsageRefused:
            refused += 1
    if refused:
        raise UsagePushFailed(f"the Console refused {refused} of {len(batches)} batches")
    return in_time


# ── The job ─────────────────────────────────────────────────────────────────


async def _console_slug(org: str) -> str:
    from acb_auth.org_aliases import console_slug_of

    async with tenant_session(org) as db:
        own = (await db.execute(text(_SLUG_SQL))).scalar()
    slug = console_slug_of(org, str(own or ""))
    if not slug:
        raise UsagePushFailed("no Console slug")
    return slug


async def push_org(org: str, now: datetime) -> bool:
    """The forgets and then the pushes of one org. False when another run holds
    the org, or when the time is over. Raises :class:`UsagePushFailed` when the
    Console did not take a call. No answer starts the pause."""
    global _paused_until
    from acb_auth.console_resolve import ConsoleUsageNoAnswer, ConsoleUsageUnavailable

    until = _clock.monotonic() + BUDGET_S
    try:
        async with tenant_session(org) as turn:  # It holds the lock, and only that.
            if not (await turn.execute(text(_LOCK_SQL))).scalar():
                return False
            slug = await _console_slug(org)
            if not await _send_forgets(org, slug, until):
                return False
            return not push_allowed(org) or await _send_days(org, slug, now, until)
    except UsagePushFailed:
        raise
    except ConsoleUsageUnavailable as exc:
        if isinstance(exc, ConsoleUsageNoAnswer):
            _paused_until = _clock.monotonic() + PAUSE_S
        raise UsagePushFailed(f"the Console did not take it: {exc}") from None
    except Exception as exc:  # the class only: a DB message can echo an address
        raise UsagePushFailed(type(exc).__name__) from None


async def run_job(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The ``detached`` handler of :data:`KIND`. The org is the one that the
    worker binds, never a value of the payload. In the pause it calls nothing, and
    it queues the one job for the end of the pause."""
    left = _pause_left()
    if left > 0:
        now = _now()
        async with tenant_session(org) as db:
            if await queue.hold(db, claim):
                # It ends first, because its own key can be the live one.
                await queue.complete(db, claim, now=now)
                await queue.enqueue(db, KIND, {}, dedupe_key=PAUSED_KEY, max_attempts=1,
                                    run_at=now + timedelta(seconds=left), now=now)
        _log.info("usage_push.paused", org=org)
        return
    if not await push_org(org, _now()):
        _log.info("usage_push.more_to_send", org=org)
    async with tenant_session(org) as db:
        if await queue.hold(db, claim):
            await queue.complete(db, claim, now=_now())


def hour_key(now: datetime) -> str:
    """The dedupe key of the UTC hour of *now*."""
    return f"{KIND}:{now.astimezone(UTC).strftime('%Y-%m-%dT%H')}"


async def seed(org: str, now: datetime) -> None:
    """The ``worker.seed_hooks`` hook: one job for each hour of an org that the
    flag lists, or that has a forget that waits."""
    key = hour_key(now)
    async with tenant_session(org) as db:
        if not push_allowed(org) and not (await db.execute(text(_WAITS_SQL))).scalar():
            return
        if not await queue.seen_key(db, KIND, key):
            await queue.enqueue(db, KIND, {}, dedupe_key=key, max_attempts=1,
                                run_at=now + AFTER_TOTALS, now=now)


# ── The retention ───────────────────────────────────────────────────────────


async def _tidy(db: Any, now: datetime) -> tuple[int, datetime | None]:
    await db.execute(text(_OLD_MARKS_SQL), {"first": window(now)[0]})
    await db.execute(text(_PRUNE_FORGETS_SQL), {"now": now})
    late = (await db.execute(text(_LATE_SQL), {"before": now - FORGET_WAITS})).one()
    return int(late.n), late.oldest


async def prune_hook(db: Any, today: date) -> None:
    """The ``worker.prune_hooks`` hook, once a day. It deletes the old marks and
    each forget row of :data:`FORGET_LIFE`, and it says when a forget waits. It
    reads no flag, and it never raises: a hook that raises fails the whole prune
    of the org."""
    now = _now()
    try:
        async with db.begin_nested():
            waiting, oldest = await _tidy(db, now)
            org = (await db.execute(text(f"SELECT CAST({_BOUND_ORG} AS text)"))).scalar()
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("usage_push.prune_failed", error=type(exc).__name__)
        return
    if waiting and oldest is not None:
        _log.error("usage_push.forget_waits", org=org, waiting=waiting,
                   age_hours=int((now - oldest).total_seconds() // 3600))


def register(*, replace: bool = False) -> None:
    """Register the kind, the seed hook and the prune hook, once."""
    worker.register(KIND, run_job, mode="detached", idempotent=True, replace=replace,
                    effect="write", policy=POLICY)
    if seed not in worker.seed_hooks:
        worker.seed_hooks.append(seed)
    if prune_hook not in worker.prune_hooks:
        worker.prune_hooks.append(prune_hook)


register()
