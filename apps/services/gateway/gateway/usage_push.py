"""The push of the daily totals to the Customer Console, and the forget (USG-3).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §5.3 (task 7036, D279).
The box calls the Console, and the Console never calls the box. This module is
the ONE writer of ``usage_push_mark``, ``usage_push_member``, ``usage_forget`` and
``usage_push_refused``. ``acb_auth.console_resolve`` is the one Console client.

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

**The turns.** An org whose call got no answer waits for the next UTC hour. When
two orgs in a row get no answer, the Console is dead, and each org waits for
:data:`PAUSE`. The org that waited longest goes first after it, so no org starves
behind dead ones. A job that must wait makes one new job for that time. See
:class:`Turns`. It is in the memory of the process, so a restart forgets it.

**The report.** An accepted push says that its day is measured. So a run with no
push of today sends one for today with no people. It does so only with the capture
on (``usage_presence.presence_allowed``) and with no refusal of today. In each
other case, a report would say that nobody was active, and nobody knows that.

**A refused day.** A refused batch leaves a row in ``usage_push_refused``. ⚠️ A 200
does not end the refusal, because the Console can take a batch and store nobody: a
person with no membership, one of our staff, or ``rows: []``. That 200 also marks the
day as measured there. So each send of the day sets ``told`` back, and
:func:`_settle` says directly after the last batch of the day that the day is not
measured, until a 200. The Console keeps the count of a day that has a total. The row
goes when the Console took rows of somebody of the day and no mark of the day has
``refused_on``. ⚠️ A purge takes the marks of the person, and that ends no refusal:
the person was active, and nobody counted that. So the day stays null, and the row
goes with the 34 days. A settle that failed goes first in the next run.

**What changed.** The database makes the SHA-256 of the sorted rows of each
person and India day, for the last :data:`DAYS` days. A digest that differs from
the mark is sent. A mark with no rows now is sent with ``rows: []``, and that
clears the day in the Console. A mark holds the last content that the Console took
or refused. A drop writes none, and that person is tried again on the next India
day (``usage_push_member.dropped_on``). A batch that the Console refuses (413 or
422) goes again in two halves, down to one person. One run makes :data:`SPLITS`
halvings at most, and each day gets an equal part of what the newer days left. So
the bad people of one day never stop the split of another day. The part that stays refused gets its marks with ``refused_on``, and
the same content goes again on the next India day. The other batches go on, and the
run fails at its end. Each other status is a failure of the run, and the next run
sends the same content.

**The lock.** One advisory lock for each org keeps two runs apart. The run holds
it in a transaction of its own through the calls, because the pooler allows no
session lock. That transaction does nothing else. Each other statement runs in
its own short session, and no such session is open during a call.

**The queue of other kinds.** The worker runs one job at a time. So each call has
the short timeout of the client, and no new call starts after :data:`BUDGET_S`. The
last batch starts :data:`SETTLE_S` before that, so its day can still be settled.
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
from collections import deque
from collections.abc import Awaitable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from acb_common import get_logger, get_settings
from acb_common.db import tenant_session
from sqlalchemy import text

from gateway import usage_presence, usage_totals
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
#: The refused batches that one run halves. Each one costs two more calls. It is more
#: than :data:`DAYS`, so each day gets one at least.
SPLITS = 40
#: The mark of a person with no rows on the day, when the Console refused that.
NO_ROWS = "0" * 64
#: No new call starts this many seconds after the first one.
BUDGET_S = 30.0
#: No batch starts in this last part. It is the longest call of the client, so the
#: day of the last batch is settled before :data:`BUDGET_S`.
SETTLE_S = 10.0
#: The time with no call of any org, after two orgs in a row got no answer.
PAUSE = timedelta(minutes=10)
#: The time after a pause in which the org that waited longest goes first.
IN_ORDER = timedelta(minutes=2)
#: A job that lets another org go first comes back on the next tick.
NEXT_TICK = timedelta(seconds=worker.TICK_SECONDS)
#: The dedupe key of a job that waited. One for each org is live.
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

#: Each person and day whose digest differs from the mark, the newest day first. A
#: refusal of an older day goes again too.
_CHANGED_SQL = f"""
SELECT COALESCE(n.day, m.day) AS day,
       CAST(COALESCE(n.user_id, m.user_id) AS text) AS user_id
  FROM (SELECT d.user_id, d.day, {_DIGEST} AS digest
          FROM usage_day d
         WHERE d.organization_id = {_BOUND_ORG}
           AND d.day BETWEEN CAST(:first AS date) AND CAST(:last AS date)
         GROUP BY d.user_id, d.day) n
  FULL JOIN (SELECT user_id, day, digest, refused_on FROM usage_push_mark
              WHERE organization_id = {_BOUND_ORG}
                AND day BETWEEN CAST(:first AS date) AND CAST(:last AS date)) m
    ON m.user_id = n.user_id AND m.day = n.day
 WHERE COALESCE(n.digest, '{NO_ROWS}') IS DISTINCT FROM m.digest
    OR m.refused_on <> CAST(:last AS date)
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
INSERT INTO usage_push_mark (organization_id, user_id, day, digest, refused_on)
SELECT {_BOUND_ORG}, live.id, CAST(:day AS date), sent.digest, CAST(:refused_on AS date)
  FROM unnest(CAST(:ids AS uuid[]), CAST(:digests AS text[])) AS sent (id, digest)
  JOIN live ON live.id = sent.id
ON CONFLICT (user_id, organization_id, day)
  DO UPDATE SET digest = excluded.digest, refused_on = excluded.refused_on
"""

_UNMARK_SQL = (
    f"DELETE FROM usage_push_mark WHERE organization_id = {_BOUND_ORG} "
    "AND day = CAST(:day AS date) AND user_id = ANY(CAST(:ids AS uuid[]))"
)

_DROPPED_SQL = (
    f"UPDATE usage_push_member SET dropped_on = CAST(:today AS date) "
    f"WHERE organization_id = {_BOUND_ORG} AND user_id = ANY(CAST(:ids AS uuid[]))"
)

_OLD_REFUSED_SQL = (
    f"DELETE FROM usage_push_refused WHERE organization_id = {_BOUND_ORG} "
    "AND day < CAST(:first AS date)"
)
_REFUSED_SQL = (
    "INSERT INTO usage_push_refused (organization_id, day) "
    f"VALUES ({_BOUND_ORG}, CAST(:day AS date)) ON CONFLICT DO NOTHING"
)
_ENDED_SQL = (
    f"DELETE FROM usage_push_refused WHERE organization_id = {_BOUND_ORG} "
    "AND day = CAST(:day AS date)"
)
#: The refusal of a day, and if a person of the day is still refused.
_REFUSAL_SQL = (
    "SELECT r.told, EXISTS (SELECT 1 FROM usage_push_mark m "
    f"WHERE m.organization_id = {_BOUND_ORG} AND m.day = r.day "
    "AND m.refused_on IS NOT NULL) AS holds "
    f"FROM usage_push_refused r WHERE r.organization_id = {_BOUND_ORG} "
    "AND r.day = CAST(:day AS date)"
)
_UNTOLD_SQL = (
    f"SELECT day FROM usage_push_refused WHERE organization_id = {_BOUND_ORG} "
    "AND NOT told ORDER BY day DESC"
)
_TOLD_SQL = (
    f"UPDATE usage_push_refused SET told = :told WHERE organization_id = {_BOUND_ORG} "
    "AND day = CAST(:day AS date)"
)

_WAITS_SQL = f"SELECT EXISTS (SELECT 1 FROM usage_forget WHERE organization_id = {_BOUND_ORG})"
#: Each row that waits, and if a 200 to a send from now on may delete it. The
#: database clock is on both sides, so the clock of the box has no part in it.
_FORGETS_SQL = (
    f"SELECT email, created_at <= clock_timestamp() - interval '{FORGET_AGAIN}' AS late "
    f"FROM usage_forget WHERE organization_id = {_BOUND_ORG} ORDER BY created_at, email"
)
#: The hour again: a new purge of the address during the call starts it again.
_FORGOTTEN_SQL = (
    f"DELETE FROM usage_forget WHERE organization_id = {_BOUND_ORG} "
    "AND email = ANY(CAST(:emails AS text[])) "
    f"AND created_at <= clock_timestamp() - interval '{FORGET_AGAIN}'"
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


class Turns:
    """Which org may call the Console now. One for each process."""

    def __init__(self) -> None:
        self._paused_until = datetime.min.replace(tzinfo=UTC)
        #: The UTC hour of the last call of an org, when it got no answer.
        self._silent: dict[str, datetime] = {}
        #: The org of the last call, when it got no answer.
        self._last: str | None = None
        #: When each org that waits for the pause began to wait.
        self._waiting: dict[str, datetime] = {}

    def wait_until(self, org: str, now: datetime) -> datetime | None:
        """The time at which *org* must come back, or None when it may call now."""
        hour = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        if self._silent.get(org) == hour:
            return hour + timedelta(hours=1)
        if now < self._paused_until:
            self._waiting.setdefault(org, now)
            return self._paused_until
        if now >= self._paused_until + IN_ORDER:
            self._waiting.clear()  # An org that did not come back holds nobody.
        since = self._waiting.get(org, now)
        if any(other < since for other in self._waiting.values()):
            return now + NEXT_TICK
        self._waiting.pop(org, None)
        return None

    def answer(self) -> None:
        """A call got an answer, also a refusal."""
        self._last = None

    def no_answer(self, org: str, now: datetime) -> None:
        self._silent[org] = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        if self._last in (None, org):
            self._last = org
            return
        self._last = None
        self._paused_until = now + PAUSE


_turns = Turns()


async def _call(org: str, call: Awaitable[Any]) -> Any:
    """Await one call of the Console, and note if it got an answer."""
    from acb_auth.console_resolve import ConsoleUsageNoAnswer, ConsoleUsageUnavailable

    try:
        out = await call
    except ConsoleUsageNoAnswer:
        _turns.no_answer(org, _now())
        raise
    except ConsoleUsageUnavailable:
        _turns.answer()
        raise
    _turns.answer()
    return out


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
        await _call(org, forget_usage_on_console(
            org_slug=slug, emails=[email for email, _ in part]))
        late = [email for email, is_late in part if is_late]
        if late:
            async with tenant_session(org) as db:
                await db.execute(text(_FORGOTTEN_SQL), {"emails": late})
    return True


# ── The push ────────────────────────────────────────────────────────────────


class _BatchRefused(Exception):
    """The Console refused a batch. It holds the people that went."""

    def __init__(self, people: list[dict[str, Any]], answer: str) -> None:
        super().__init__(answer)
        self.people = people


async def _mark(db: Any, day: date, people: list[dict[str, Any]],
                refused_on: date | None = None) -> None:
    """Note the content of each of *people* on *day*, accepted or refused."""
    if people:
        await db.execute(text(_MARK_SQL), {
            "day": day, "ids": [p["user_id"] for p in people], "refused_on": refused_on,
            "digests": [p["digest"] or NO_ROWS for p in people]})


async def _send_batch(org: str, slug: str, day: date, ids: list[str], today: date) -> int | None:
    """Send one day of at most :data:`PEOPLE` people, and mark what was taken.
    Returns how many people the Console took rows of. None when each person must
    wait, so nothing went. Raises :class:`_BatchRefused`."""
    from acb_auth.console_resolve import ConsoleUsageRefused, push_usage_days_on_console

    async with tenant_session(org) as db:
        # The evidence commits before the call.
        live = [str(i) for i in (await db.execute(
            text(_SENT_SQL), {"ids": ids, "today": today})).scalars()]
        rows = (await db.execute(text(_ROWS_SQL), {"day": day, "ids": live})).mappings().all()
        if rows:  # Before the call: a 200 measures the day, also when it gets lost.
            await db.execute(text(_TOLD_SQL), {"day": day, "told": False})
    people = [dict(r) for r in rows]
    if not people:
        return None
    try:
        dropped = set(await _call(org, push_usage_days_on_console(
            org_slug=slug, day=day,
            people=[{"email": p["email"], "department": None, "role": "unknown",
                     "rows": p["rows"] or []} for p in people])))
    except ConsoleUsageRefused as exc:
        raise _BatchRefused(people, str(exc)) from None
    taken = [p for at, p in enumerate(people) if at not in dropped]
    counted = [p for p in taken if p["digest"]]
    clear = [p["user_id"] for p in taken if not p["digest"]]
    out = [p["user_id"] for at, p in enumerate(people) if at in dropped]
    async with tenant_session(org) as db:
        await _mark(db, day, counted)
        if clear:
            await db.execute(text(_UNMARK_SQL), {"day": day, "ids": clear})
        if out:
            await db.execute(text(_DROPPED_SQL), {"today": today, "ids": out})
    return len(counted)


async def _settle(org: str, slug: str, day: date, *, counted: bool) -> str | None:
    """Say that a refused *day* is not measured, or end its refusal (see the module).
    *counted*: this run had rows of somebody taken. Returns the answer when the
    Console refused the call, so that the other days go on."""
    from acb_auth.console_resolve import ConsoleUsageRefused, push_usage_days_on_console

    async with tenant_session(org) as db:
        row = (await db.execute(text(_REFUSAL_SQL), {"day": day})).one_or_none()
        if row is not None and counted and not row.holds:
            await db.execute(text(_ENDED_SQL), {"day": day})
            return None
    if row is None or row.told:
        return None
    try:
        await _call(org, push_usage_days_on_console(
            org_slug=slug, day=day, people=[], not_measured=True))
    except ConsoleUsageRefused as exc:
        return str(exc)
    async with tenant_session(org) as db:
        await db.execute(text(_TOLD_SQL), {"day": day, "told": True})
    return None


async def _send_days(org: str, slug: str, now: datetime, until: float) -> bool:
    """Send each person and day that changed. False when the time is over.

    A batch that the Console refuses stops no other batch. The run raises at the
    end, with the count only. Each day is settled directly after its last batch, also
    when the time is over. The report of today comes last (see the module)."""
    from acb_auth.console_resolve import push_usage_days_on_console

    first, last = window(now)
    send_until = until - SETTLE_S
    async with tenant_session(org) as db:
        await db.execute(text(_OLD_MARKS_SQL), {"first": first})
        await db.execute(text(_OLD_REFUSED_SQL), {"first": first})
        changed = (await db.execute(text(_CHANGED_SQL), {"first": first, "last": last})).all()
        untold = (await db.execute(text(_UNTOLD_SQL))).scalars().all()
    faults: list[str | None] = []
    for day in untold:  # The run before could not settle these.
        if _clock.monotonic() > send_until:
            return False
        faults.append(await _settle(org, slug, day, counted=False))
    days: dict[date, list[str]] = {}
    for day, user_id in changed:
        days.setdefault(day, []).append(user_id)
    refused, total, splits, in_time, reported = 0, 0, SPLITS, True, False
    for at_day, (day, everyone) in enumerate(days.items()):
        batches = deque(everyone[at:at + PEOPLE] for at in range(0, len(everyone), PEOPLE))
        total += len(batches)
        part = splits // (len(days) - at_day)  # What the newer days left goes on.
        counted = 0
        while batches:
            if _clock.monotonic() > send_until:
                in_time = False
                break
            try:
                took = await _send_batch(org, slug, day, batches.popleft(), last)
                counted += took or 0
                reported = reported or (day == last and took is not None)
            except _BatchRefused as exc:
                went = [p["user_id"] for p in exc.people]
                split = len(went) > 1 and part > 0
                async with tenant_session(org) as db:
                    await db.execute(text(_REFUSED_SQL), {"day": day})
                    if not split:
                        await _mark(db, day, exc.people, refused_on=last)
                if split:
                    half = len(went) // 2
                    batches.extendleft([went[half:], went[:half]])
                    part, splits, total = part - 1, splits - 1, total + 1
                else:
                    refused += 1
                    _log.warning("usage_push.refused", org=org, people=len(went), answer=str(exc))
        faults.append(await _settle(org, slug, day, counted=counted > 0))
        if not in_time:
            break
    async with tenant_session(org) as db:
        known = (await db.execute(text(_REFUSAL_SQL), {"day": last})).one_or_none()
    if in_time and not reported and known is None and usage_presence.presence_allowed(org):
        in_time = _clock.monotonic() <= until
        if in_time:
            await _call(org, push_usage_days_on_console(org_slug=slug, day=last, people=[]))
    fault = next((f for f in faults if f), None)
    if fault:
        raise UsagePushFailed(f"the Console did not take it: {fault}")
    if refused:
        raise UsagePushFailed(f"the Console refused {refused} of {total} batches")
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
    Console did not take a call."""
    from acb_auth.console_resolve import ConsoleUsageUnavailable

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
        raise UsagePushFailed(f"the Console did not take it: {exc}") from None
    except Exception as exc:  # the class only: a DB message can echo an address
        raise UsagePushFailed(type(exc).__name__) from None


async def run_job(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The ``detached`` handler of :data:`KIND`. The org is the one that the
    worker binds, never a value of the payload. An org that must wait calls
    nothing, and it queues the one job for that time."""
    now = _now()
    until = _turns.wait_until(org, now)
    if until is not None:
        async with tenant_session(org) as db:
            if await queue.hold(db, claim):
                # It ends first, because its own key can be the live one.
                await queue.complete(db, claim, now=now)
                await queue.enqueue(db, KIND, {}, dedupe_key=PAUSED_KEY, max_attempts=1,
                                    run_at=until, now=now)
        _log.info("usage_push.waits", org=org)
        return
    if not await push_org(org, now):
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
    first = window(now)[0]
    await db.execute(text(_OLD_MARKS_SQL), {"first": first})
    await db.execute(text(_OLD_REFUSED_SQL), {"first": first})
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
