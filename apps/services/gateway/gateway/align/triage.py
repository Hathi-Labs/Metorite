"""The stored triage verdict: the job ``align.triage`` and its read (WS-SF SF-3b).

Spec: ``project-docs/specs/software_factory.md`` §3.3b, task 4384. The table
is ``pm_alignment_findings``, the ONE shared findings store of ALN
(``project_alignment.md`` §4.3). ``triage_verdict`` is its first check kind.
This module is the one writer of that kind, and it holds the one read of it.

**The enqueue.** ``align.trigger.enqueue_triage`` queues one job on the
session of the write, with the dedupe key ``triage:<task_id>:<hash>``. Two
handlers call it: ``intake.capture_intake`` after the ``pm_intake`` insert,
and ``tasks.patch_task`` when the checked text changed. Each call runs in a
savepoint, so it never fails the write. The gate reads no database: the flag
``TRIAGE_VERDICT_ORGS``, the worker on, and :data:`TRIAGE_KIND` registered.

**The job** (:func:`run_job`, ``detached``, idempotent, effect ``own_rows``).
Each step below stops before any model call:

1. The flag. A job that waited while the flag went off ends.
2. No SF-2 (``similar.find_similar_tasks`` does not import): no row and no
   model call. A ``new`` row here would block the later run.
3. The task is gone or archived, or it has no ``pending`` intake row.
4. No payer. The payer is the ``created_by`` of the item, while that member
   is active in this org (``my_day_loop.departed``). A failed read proves
   nothing, so it spends nothing. A GitHub item (a ``pm_github_issues`` row
   holds its task) has ``system:github`` as its ``created_by``, which is no
   member. Its payer is the admin in ``pm_github_repos.enabled_by``
   (``github_issues.payer_admins``, SF-7b, task 4585), while the repo is on,
   the repo is of the current installation of the org (the kill switch), and
   the admin is active in this org. That admin is the payer AND the member of
   the run. A departed or NULL admin gives no payer.
5. A row of this item holds the same ``content_hash``, with ``state`` in
   (``open``, ``dismissed``, ``accepted``). A dismissal stands until the text
   changes.
6. The read session is closed. Then the job calls
   ``verdict.triage_verdict`` as the member of the item. No session is open
   during the model call. The verdict probes the exact key first, and an
   exact hit spends nothing. After a miss, its hook ``reserve`` takes ONE
   unit of the daily cap (``gateway.jobs.daily_cap``) for the one check: the
   embed and the model call. Over the cap, the job makes no embed and no
   model call, and queues itself again for the next UTC day, so the item is
   never lost. A reservation is never given back. So the count can only be
   high, never low (SF-3d, task 4583). A GitHub item reserves a unit of
   :data:`GITHUB_DAILY_CAP` FIRST, then the org unit. So a refused GitHub job
   takes no unit of a member item. When the org unit is refused, the GitHub
   unit stays taken.
7. A ``None`` verdict writes no row and changes no row.
8. Else one new session writes the row, guarded on the hash of the text at
   the write. An edit during the call writes nothing, and the job of that
   edit writes its own row. ``visibility`` is ``live`` only when the mode of
   ``projects.triage_verdict`` is ``on``, else ``shadow``.
9. With an open row, the write updates that row. It sets the new values and
   the new hash, ``raised_at`` to now, ``visibility`` from the mode now, and
   ``surfaced_at`` back to NULL.

**The read** (:func:`read_triage_finding`, and :func:`read_triage_findings`
for many items, WS-SF SF-4d). One SQL statement, from one builder. The subject
passes ``core.task_visibility_clause``, and so does a ``target_task_id``, or
the read answers None. A suggested project or epic that the member cannot
see comes back as None. So does a rung from 1 to 9, because it comes from
the ``Rung N`` tag of that epic. Rung 0 comes only from the closed flags of
the item (``verdict.settle``), never from an epic, so it stays. A row whose hash is not the hash of the task text now
answers None, so the read never shows a stale verdict. A ``shadow`` row
reaches only a caller that passes ``include_shadow=True``: a test or an eval.

**Tenancy (R5).** The job takes the org from the worker and binds it on
each session. The member comes from the stored task row, never from a
request. The read takes the org and the member from the caller's
``Visibility``. A row holds keys, closed words and numbers, never task text.
A log line holds a task id, a reason and counts.

Fences: ``tests/unit/test_alignment_findings.py`` and, R8 on a real
database, ``tests/unit/test_alignment_findings_r8.py``.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger
from acb_common.db import tenant_session
from sqlalchemy import text

from gateway.align import verdict as v
from gateway.align.trigger import TRIAGE_KIND, content_hash, triage_dedupe_key
from gateway.jobs import daily_cap, queue, worker

_log = get_logger("align.triage")

#: The decide feature of the verdict, and the agent name of its calls.
FEATURE = v.FEATURE
MODULE_SLUG = v.MODULE_SLUG

#: The checks of one org in one UTC day (``project_alignment.md`` §6.3). One
#: check is the embed and the model call of one item.
DAILY_CAP = 300

#: The namespace of the daily counter in Redis.
CAP_NAMESPACE = "align_triage"

#: SF-7b (task 4585). The checks of GitHub items of one org in one UTC day,
#: INSIDE :data:`DAILY_CAP`. Outsiders write these items, so they get at most
#: a third of the day. PROPOSED in ``software_factory.md`` §3.3c.
GITHUB_DAILY_CAP = 100

#: The namespace of the GitHub sub-cap counter in Redis.
GITHUB_CAP_NAMESPACE = "align_triage_github"

#: The states of a row that stop a second run on the same hash.
_BLOCKING_STATES = ("open", "dismissed", "accepted")


# ── The seams that a test replaces ──────────────────────────────────────────


def finder() -> v.SimilarFinder | None:
    """The SF-2 finder, or None when ``similar.find_similar_tasks`` does not
    import. Step 2 of the job reads it."""
    try:
        from gateway.routes.projects import similar
    except ImportError:
        return None
    if getattr(similar, "find_similar_tasks", None) is None:
        return None
    return v.default_finder()


async def decide_ask(feature: str, **kwargs: Any) -> Any:
    """The one decide call (``decide_features.ask``)."""
    from gateway import decide_features as df

    return await df.ask(feature, **kwargs)


def mode_for(feature: str) -> str:
    """The mode of the feature for the bound tenant (``decide_features``)."""
    from gateway import decide_features as df

    return df.mode_for(feature)


async def departed(org: str, member: str) -> str | None:
    """Why *member* cannot pay for *org*, or None (``my_day_loop.departed``)."""
    from gateway import my_day_loop

    return await my_day_loop.departed(org, member)


# ── The reads of the job ────────────────────────────────────────────────────


@dataclass(frozen=True)
class ItemState:
    """The intake item, as the job reads it. Never logged."""

    task_id: str
    project_id: str
    title: str | None
    description: str | None
    created_by: str | None
    source: str | None
    source_ref: str | None
    #: A ``pm_github_issues`` row holds this task (SF-7b).
    github: bool = False

    @property
    def digest(self) -> str:
        return content_hash(self)

    @property
    def words(self) -> str:
        return f"{self.title or ''}\n{self.description or ''}".strip()


_ITEM_SQL = (
    "SELECT t.id::text AS task_id, t.project_id::text AS project_id, t.title, "
    "t.description, t.created_by, i.source, i.source_ref, "
    "EXISTS (SELECT 1 FROM pm_github_issues gi WHERE gi.organization_id = t.organization_id "
    "AND gi.task_id = t.id) AS github "
    "FROM pm_tasks t "
    "JOIN pm_intake i ON i.task_id = t.id AND i.status = 'pending' "
    "WHERE t.id = CAST(:task_id AS uuid) AND t.organization_id = CAST(:o AS uuid) "
    "AND t.archived_at IS NULL"
)

_BLOCKED_SQL = (
    "SELECT 1 FROM pm_alignment_findings "
    "WHERE organization_id = CAST(:o AS uuid) AND subject_id = CAST(:task_id AS uuid) "
    "AND check_kind = 'triage_verdict' AND content_hash = :h "
    "AND state = ANY(:states) LIMIT 1"
)

_TEXT_SQL = (
    "SELECT title, description FROM pm_tasks "
    "WHERE id = CAST(:task_id AS uuid) AND organization_id = CAST(:o AS uuid)"
)

#: One open verdict for each item: the partial unique index of the
#: migration. A second run of the item writes the open row again.
_UPSERT_SQL = (
    "INSERT INTO pm_alignment_findings (project_id, subject_kind, subject_id, "
    "check_kind, content_hash, verdict, target_task_id, suggested_project_id, "
    "suggested_epic_id, suggested_rung, reason, origin, score, state, visibility, "
    "raised_at, surfaced_at) "
    "VALUES (CAST(:project_id AS uuid), 'task', CAST(:task_id AS uuid), "
    "'triage_verdict', :h, :verdict, CAST(:target AS uuid), CAST(:s_project AS uuid), "
    "CAST(:s_epic AS uuid), :rung, :reason, :origin, :score, 'open', :visibility, "
    "now(), NULL) "
    "ON CONFLICT (organization_id, subject_id, check_kind) "
    "WHERE state = 'open' AND check_kind = 'triage_verdict' "
    "DO UPDATE SET project_id = EXCLUDED.project_id, "
    "content_hash = EXCLUDED.content_hash, verdict = EXCLUDED.verdict, "
    "target_task_id = EXCLUDED.target_task_id, "
    "suggested_project_id = EXCLUDED.suggested_project_id, "
    "suggested_epic_id = EXCLUDED.suggested_epic_id, "
    "suggested_rung = EXCLUDED.suggested_rung, reason = EXCLUDED.reason, "
    "origin = EXCLUDED.origin, score = EXCLUDED.score, "
    "visibility = EXCLUDED.visibility, raised_at = now(), surfaced_at = NULL"
)


async def read_item(db: Any, org: str, task_id: str) -> ItemState | None:
    """The pending intake item, or None when it is gone, archived or no
    longer pending (step 3)."""
    row = (await db.execute(text(_ITEM_SQL), {"o": org, "task_id": task_id})).fetchone()
    if row is None:
        return None
    return ItemState(task_id=str(row.task_id), project_id=str(row.project_id),
                     title=row.title, description=row.description,
                     created_by=row.created_by, source=row.source,
                     source_ref=row.source_ref, github=bool(row.github))


async def blocked(db: Any, org: str, task_id: str, digest: str) -> bool:
    """True when a row of the item holds *digest* with a blocking state
    (step 5)."""
    found = (await db.execute(text(_BLOCKED_SQL), {
        "o": org, "task_id": task_id, "h": digest,
        "states": list(_BLOCKING_STATES)})).fetchone()
    return found is not None


def payer_of(created_by: Any) -> str | None:
    """The ``created_by`` of the item when it is an address, in lower case.
    The rule of ``profiler_decide.payer_of``."""
    member = str(created_by or "").strip().lower()
    return member if "@" in member else None


async def active_payer(org: str, created_by: Any) -> str | None:
    """The member who pays (step 4), or None. A member who left has no payer,
    as ``note_labels._member_left`` rules. A failed read proves nothing, so
    it gives no payer and the job spends nothing."""
    member = payer_of(created_by)
    if member is None:
        return None
    try:
        return member if await departed(org, member) is None else None
    except Exception:  # a failed read does not prove the member
        return None


async def github_admins(db: Any, org: str, task_id: str) -> list[str]:
    """The opted-in admins of the repo of a GitHub item (SF-7b), read in
    *db*. No admin with no current installation, and only a repo of that
    installation counts: the kill switch of the issue pipeline."""
    from gateway import github_issues

    installation = await github_issues.current_installation(db, org)
    if installation is None:
        return []
    return await github_issues.payer_admins(db, org, task_id,
                                            installation_id=installation)


async def active_admin(org: str, admins: list[str]) -> str | None:
    """The first admin of *admins* who is an active member of *org*, or None
    (SF-7b). A failed read proves nothing, so that admin does not pay."""
    seen: set[str] = set()
    for raw in admins:
        member = payer_of(raw)
        if member is None or member in seen:
            continue
        seen.add(member)
        try:
            if await departed(org, member) is None:
                return member
        except Exception:  # a failed read does not prove the member
            continue
    return None


# ── The job ─────────────────────────────────────────────────────────────────


def _now() -> datetime:
    return datetime.now(UTC)


def _task_id(payload: dict[str, Any]) -> str | None:
    raw = payload.get("task_id") if isinstance(payload, dict) else None
    try:
        return str(uuid.UUID(str(raw)))
    except (TypeError, ValueError):
        return None


async def _settle(org: str, claim: queue.Claim) -> None:
    """Hold the claim and complete it, with no other write."""
    async with tenant_session(org) as db:
        if await queue.hold(db, claim):
            await queue.complete(db, claim, now=_now())


async def _requeue_tomorrow(org: str, claim: queue.Claim, task_id: str,
                            digest: str) -> None:
    """Over the cap: complete this job, and queue the same key again for the
    start of the next UTC day, in one session."""
    async with tenant_session(org) as db:
        if not await queue.hold(db, claim):
            return
        await queue.complete(db, claim, now=_now())
        await queue.enqueue(db, TRIAGE_KIND, {"task_id": task_id},
                            run_at=daily_cap.next_utc_day(_now()),
                            dedupe_key=triage_dedupe_key(task_id, digest))


def _row_params(item: ItemState, verdict: v.Verdict, visibility: str) -> dict[str, Any]:
    return {
        "project_id": item.project_id, "task_id": item.task_id, "h": item.digest,
        "verdict": verdict.kind, "target": verdict.task_id,
        "s_project": verdict.project_id, "s_epic": verdict.epic_id,
        "rung": verdict.rung, "reason": verdict.reason[:v.REASON_MAX],
        "origin": verdict.origin if verdict.origin in ("model", "exact") else None,
        "score": verdict.score, "visibility": visibility,
    }


async def _write(org: str, claim: queue.Claim, item: ItemState,
                 verdict: v.Verdict, visibility: str) -> int:
    """Write the row and complete the job, in one session (steps 8 and 9).
    Guarded on the hash: an edit during the call writes nothing."""
    async with tenant_session(org) as db:
        if not await queue.hold(db, claim):
            return 0
        now = (await db.execute(text(_TEXT_SQL), {
            "o": org, "task_id": item.task_id})).fetchone()
        wrote = 0
        if now is not None and content_hash(now) == item.digest:
            result = await db.execute(text(_UPSERT_SQL), _row_params(item, verdict, visibility))
            wrote = int(result.rowcount or 0)
        await queue.complete(db, claim, now=_now())
    return wrote


@dataclass
class _Cap:
    """The reservations and the model calls of one run."""

    calls: int = 0
    reserved: int = 0
    over: bool = False
    github_over: bool = False


def _reserve(org: str, cap: _Cap, *, github: bool = False) -> Callable[[], Awaitable[bool]]:
    """The hook ``reserve`` of the verdict: ONE unit of the daily cap for
    the item, before its embed and its model call. Over the cap it sets
    ``cap.over`` and answers False. It never gives a unit back.

    A GitHub item (SF-7b) reserves a unit of :data:`GITHUB_DAILY_CAP` FIRST.
    Over that sub-cap, it takes no org unit. When the org unit is refused,
    the GitHub unit stays taken: a counter may read high, never low."""
    async def reserve() -> bool:
        day = daily_cap.utc_date(_now())
        if github and not await daily_cap.reserve(GITHUB_CAP_NAMESPACE, org, day,
                                                  GITHUB_DAILY_CAP):
            cap.over = cap.github_over = True
            return False
        if not await daily_cap.reserve(CAP_NAMESPACE, org, day, DAILY_CAP):
            cap.over = True
            return False
        cap.reserved += 1
        return True
    return reserve


def _capped_ask(org: str, cap: _Cap) -> Callable[..., Any]:
    """The ``ask`` of the verdict. It only counts the call. The unit of
    the cap is :func:`_reserve`'s, so the call takes no second unit."""
    async def ask(feature: str, **kwargs: Any) -> Any:
        cap.calls += 1
        return await decide_ask(feature, **kwargs)
    return ask


def _line(task_id: str, outcome: str, **counts: Any) -> None:
    _log.info("align.triage.job", task_id=task_id, outcome=outcome, **counts)


async def run_job(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The detached handler of :data:`TRIAGE_KIND` (see the module text)."""
    from acb_common._log import job_member_scope

    from gateway.routes.projects.flags import triage_verdict_allowed

    task_id = _task_id(payload)
    if task_id is None:
        async with tenant_session(org) as db:
            await queue.give_up(db, claim, "bad payload", now=_now())
        return
    # 1. The flag.
    if not triage_verdict_allowed(org):
        await _settle(org, claim)
        _line(task_id, "flag_off")
        return
    # 2. SF-2.
    find = finder()
    if find is None:
        await _settle(org, claim)
        _line(task_id, "sf2_missing")
        return
    # 3. The item, and 5. the dismissal skip, in one short session.
    admins: list[str] = []
    async with tenant_session(org) as db:
        item = await read_item(db, org, task_id)
        stop = item is not None and await blocked(db, org, task_id, item.digest)
        if item is not None and item.github:
            admins = await github_admins(db, org, task_id)
    if item is None:
        await _settle(org, claim)
        _line(task_id, "not_pending")
        return
    # 4. The payer. It reads the identity tables, not the tenant session. A
    # GitHub item never pays with its created_by (SF-7b).
    payer = (await active_admin(org, admins) if item.github
             else await active_payer(org, item.created_by))
    if payer is None:
        await _settle(org, claim)
        _line(task_id, "no_payer", rows=0, calls=0)
        return
    if stop:
        await _settle(org, claim)
        _line(task_id, "same_hash")
        return
    # 6. No session is open here. The verdict opens its own read session and
    # closes it before the one model call.
    cap = _Cap()

    def open_session() -> AbstractAsyncContextManager[Any]:
        return tenant_session(org)

    # SF-7a (task 4380): a GitHub item takes the project linked to its repo as
    # the default place. The verdict drops it when the member cannot open it.
    default_project_id = None
    if item.source == "github":
        from gateway import github_issues

        async with tenant_session(org) as db:
            default_project_id = await github_issues.default_project_for_task(
                db, org, task_id)

    with job_member_scope(payer, app=MODULE_SLUG, agent=FEATURE):
        verdict = await v.triage_verdict(
            v.Item(text=item.words, task_id=item.task_id, source=item.source,
                   source_ref=item.source_ref),
            member=payer, payer=payer, finder=find, open_session=open_session,
            ask=_capped_ask(org, cap), mode=mode_for,
            reserve=_reserve(org, cap, github=item.github),
            default_project_id=default_project_id)
    if cap.over:
        await _requeue_tomorrow(org, claim, task_id, item.digest)
        _line(task_id, "github_cap" if cap.github_over else "daily_cap", calls=cap.calls)
        return
    # 7. No verdict, no row.
    if verdict is None:
        await _settle(org, claim)
        _line(task_id, "no_verdict", calls=cap.calls)
        return
    # 8 and 9. The row.
    visibility = "live" if mode_for(FEATURE) == "on" else "shadow"
    wrote = await _write(org, claim, item, verdict, visibility)
    _line(task_id, "written" if wrote else "stale", calls=cap.calls, rows=wrote,
          kind=verdict.kind, origin=verdict.origin, visibility=visibility)


# ── The read ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TriageFinding:
    """The open verdict of one item, as a member may see it."""

    id: str
    task_id: str
    verdict: str
    target_task_id: str | None
    suggested_project_id: str | None
    suggested_epic_id: str | None
    suggested_rung: int | None
    reason: str | None
    origin: str | None
    score: float | None
    visibility: str
    raised_at: Any
    surfaced_at: Any


def read_sql(vis: Any, *, include_shadow: bool = False, many: bool = False) -> str:
    """The read of :func:`read_triage_finding` and :func:`read_triage_findings`.
    The visibility clause holds the subject and the target in the WHERE. A
    suggested project or epic is tested in the SELECT, so a hidden one comes
    back as None.

    *many* changes only the subject predicate: one ``:task_id`` with
    ``LIMIT 1``, or each id of ``:task_ids``. The partial unique index of the
    migration allows one open triage row for each subject, so the batch gives
    at most one row for each id."""
    from gateway.routes.projects.core import task_visibility_clause

    shadow = "" if include_shadow else "AND f.visibility = 'live' "
    subject = ("AND f.subject_id = ANY(CAST(:task_ids AS uuid[])) " if many
               else "AND f.subject_id = CAST(:task_id AS uuid) ")
    order = "ORDER BY f.raised_at DESC" + ("" if many else " LIMIT 1")
    return (
        "SELECT f.id::text AS id, f.subject_id::text AS task_id, f.verdict, "
        "f.content_hash, f.target_task_id::text AS target_task_id, "
        "f.suggested_project_id::text AS suggested_project_id, "
        "f.suggested_epic_id::text AS suggested_epic_id, f.suggested_rung, "
        "f.reason, f.origin, f.score, f.visibility, f.raised_at, f.surfaced_at, "
        "t.title, t.description, "
        f"(f.suggested_project_id IS NOT NULL AND "
        f"{vis.project_clause('f.suggested_project_id')}) AS project_seen, "
        "(f.suggested_epic_id IS NOT NULL AND EXISTS (SELECT 1 FROM pm_tasks e "
        "WHERE e.id = f.suggested_epic_id "
        f"AND {task_visibility_clause(vis, 'e')})) AS epic_seen "
        "FROM pm_alignment_findings f "
        "JOIN pm_tasks t ON t.id = f.subject_id AND t.organization_id = f.organization_id "
        "LEFT JOIN pm_tasks g ON g.id = f.target_task_id "
        "AND g.organization_id = f.organization_id "
        "WHERE f.organization_id = CAST(:vis_org AS uuid) "
        f"{subject}"
        "AND f.check_kind = 'triage_verdict' AND f.state = 'open' "
        f"{shadow}"
        f"AND {task_visibility_clause(vis, 't')} "
        "AND (f.target_task_id IS NULL OR "
        f"(g.id IS NOT NULL AND {task_visibility_clause(vis, 'g')})) "
        f"{order}"
    )


def _seen_rung(row: Any) -> int | None:
    """The rung that the reader may see. A rung from 1 to 9 is the ``Rung N``
    tag of the suggested epic (``verdict.read_decision``), so it shows only
    with that epic. Rung 0 comes only from the closed flags of the item
    (``verdict.settle``): ``clamp_rung`` drops a 0 from an epic tag."""
    rung = row.suggested_rung
    if rung is None:
        return None
    return rung if rung == 0 or row.epic_seen else None


def _finding_of(row: Any) -> TriageFinding | None:
    """The one row-to-finding rule of both reads. A stale hash gives None,
    and a hidden suggestion comes back as None."""
    # Rule 4: a verdict of an older text is no verdict.
    if content_hash(row) != row.content_hash:
        return None
    return TriageFinding(
        id=str(row.id), task_id=str(row.task_id), verdict=str(row.verdict),
        target_task_id=row.target_task_id,
        suggested_project_id=row.suggested_project_id if row.project_seen else None,
        suggested_epic_id=row.suggested_epic_id if row.epic_seen else None,
        suggested_rung=_seen_rung(row), reason=row.reason, origin=row.origin,
        score=float(row.score) if row.score is not None else None,
        visibility=str(row.visibility), raised_at=row.raised_at,
        surfaced_at=row.surfaced_at,
    )


def _uuid_or_none(raw: Any) -> str | None:
    try:
        return str(uuid.UUID(str(raw)))
    except (TypeError, ValueError):
        return None


async def read_triage_finding(db: Any, vis: Any, task_id: str, *,
                              include_shadow: bool = False) -> TriageFinding | None:
    """The open verdict of the item *task_id* that the member of *vis* may
    see, or None (the five read rules of the module text).

    *db* is the caller's tenant session, and *vis* is its
    ``core.resolve_visibility`` answer. It makes no model call. A *vis* with
    no org sees nothing."""
    if vis is None or not getattr(vis, "organization_id", None):
        return None
    tid = _uuid_or_none(task_id)
    if tid is None:
        return None
    row = (await db.execute(text(read_sql(vis, include_shadow=include_shadow)), {
        **vis.params, "task_id": tid})).fetchone()
    return None if row is None else _finding_of(row)


async def read_triage_findings(db: Any, vis: Any, task_ids: list[str], *,
                               include_shadow: bool = False) -> list[TriageFinding]:
    """The open verdicts of the items *task_ids* that the member of *vis* may
    see, in ONE statement (WS-SF SF-4d, task 4649). The rules are those of
    :func:`read_triage_finding`: the same SQL builder and the same row rule.
    An id that is not a UUID is dropped. No id, or no org, sends no SQL."""
    if vis is None or not getattr(vis, "organization_id", None):
        return []
    ids = sorted({tid for tid in (_uuid_or_none(r) for r in task_ids) if tid})
    if not ids:
        return []
    rows = (await db.execute(text(read_sql(vis, include_shadow=include_shadow, many=True)), {
        **vis.params, "task_ids": ids})).fetchall()
    return [found for found in (_finding_of(row) for row in rows) if found is not None]


# ── Registration ────────────────────────────────────────────────────────────


def register_jobs(*, replace: bool = False) -> None:
    """Register the kind. Safe to call twice with *replace*."""
    worker.register(TRIAGE_KIND, run_job, mode="detached", idempotent=True,
                    replace=replace, effect="own_rows")


register_jobs()


__all__ = [
    "CAP_NAMESPACE",
    "DAILY_CAP",
    "FEATURE",
    "GITHUB_CAP_NAMESPACE",
    "GITHUB_DAILY_CAP",
    "TRIAGE_KIND",
    "ItemState",
    "TriageFinding",
    "active_admin",
    "active_payer",
    "blocked",
    "decide_ask",
    "departed",
    "finder",
    "github_admins",
    "mode_for",
    "payer_of",
    "read_item",
    "read_sql",
    "read_triage_finding",
    "read_triage_findings",
    "register_jobs",
    "run_job",
]
