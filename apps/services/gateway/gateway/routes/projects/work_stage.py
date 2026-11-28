"""Projects · where the work of a task is (WS-MCP SW-119).

Spec: the binding brief of metorite-78 (2026-11-28), "SW-119: where the work
is", and ``agent_coordination.md`` SW-72 (the release record).

A READ, never a write. Each task gets three fields:

* ``stage``: one of :data:`STAGES` (the delivery path, in order), or one of
  :data:`HOLDS` (a state that can hold at any stage), or ``None`` when no
  record proves a stage.
* ``stage_since``: when the stage began, from the record that proves it.
* ``stage_link``: the URL that proves it (a pull request, a job page, a
  release), or ``None``.

**ONE function owns the order** (:func:`work_stage`). It is pure: it opens no
session, reads no clock and calls no outside service. :func:`task_stages`
reads the records, and :func:`attach_work_stage` and
:func:`attach_map_stages` are the two call sites.

The records, and what each proves:

* An open run of the task: ``building``.
* A sub-agent child with a word in its name that starts with "verif":
  ``verifying``. One with a word that starts with "review", or a ``review``
  job: ``reviewing``. The name is display data
  (``test_agent_label_fence.py``), so the stage that it gives is display data
  too. It grants nothing.
* A pull request reference that is open, a draft, or not read yet:
  ``pr_open``. A closed one proves nothing.
* A ``github_action`` or ``ci_local`` job: ``ci``. A ``merge_queue`` job:
  ``merge_queue``.
* A merged pull request reference (``state = 'merged'`` or ``merged_at``):
  ``merged``. A task in Done with a merged pull request is the same record, so
  the status adds no proof of its own.
* The SW-72 release record that lists the merged pull request: ``released``,
  and ``live`` when the deployed commit holds the merge.

The furthest stage that a record proves wins. ``stage_since`` is the earliest
record of that stage, and ``stage_link`` is the link of the newest record of
that stage that has one. A tie of times goes to the highest link text.

Two holds can cover the stage, while the task is not finished
(``filters.CLOSED_CATEGORIES``):

1. ``waiting_on_person``: an open run awaits an answer to an open ask, or
   waits on a member now (``waiting_on = 'member'``). It wins over ``failed``,
   because the person has the ball.
2. ``failed``: the newest job of the task failed, and the path is not yet at
   ``merged``. A failed job after the merge does not hold the work.
   The newest job has the latest ``created_at``. A tie goes to the latest
   ``ended_at``, then to the highest id.

⚠️ **The SW-72 release record does not exist on main** (2026-11-28). No table
``pm_release_events`` and no route ``POST /releases`` are in the tree. So
:func:`release_records` returns no record, and ``released`` and ``live`` never
show. :func:`work_stage` already takes the records (``releases``), and the
table test pins the order. When SW-72 lands, fill :func:`release_records`
from its store and change nothing else here. Do not call GitHub or read the
deployed commit of this process instead: a read must not reach outside.

**Dark.** ``get_task`` gives the three fields only while ``AGENT_MAP_ORGS``
holds the org, the flag of the map read. The map read is behind the same flag.

**Visibility (D12).** The callers pass only tasks that the member already sees
(``load_visible_task`` for ``get_task``, the ONE ``seen`` text for the map).
Every record that this module reads is a record of such a task: its runs and
their children (``GET /projects/tasks/{id}/agent-runs`` lists them to each
member who sees the task) and its references (``GET .../refs``, the same
rule). So no stage, time or link names a row that the member cannot see.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from gateway.routes.projects.core import _tenant_session
from gateway.routes.projects.filters import (
    AGENT_RUN_OPEN_STATUSES,
    BOUND_ORG_SQL,
    CLOSED_CATEGORIES,
    agent_runs_enabled,
)
from sqlalchemy import text

#: The stages of the delivery path, in order. A later stage wins.
STAGES: tuple[str, ...] = (
    "building", "verifying", "reviewing", "pr_open", "ci", "merge_queue",
    "merged", "released", "live",
)
#: The two states that can hold at any stage. The first wins.
HOLDS: tuple[str, ...] = ("waiting_on_person", "failed")
#: The three keys that each task row and each map run gets.
STAGE_KEYS: tuple[str, ...] = ("stage", "stage_since", "stage_link")

#: The job kinds of SW-116 (``agent_runs.JOB_KINDS``) and the stage of each.
#: A ``release`` job is a claim of the lane, not the SW-72 record, so it proves
#: no stage. It still counts as the newest job for ``failed``.
JOB_STAGE: dict[str, str | None] = {
    "review": "reviewing",
    "github_action": "ci",
    "ci_local": "ci",
    "merge_queue": "merge_queue",
    "release": None,
}

#: The words in a sub-agent name that make it a verifier or a reviewer. Each
#: must start a word, so ``preview-capture`` is not a reviewer and
#: ``unverified-fix`` is not a verifier.
VERIFY_WORD = re.compile(r"\bverif")
REVIEW_WORD = re.compile(r"\breview")

#: The first stage that a failed job does not hold (see the module text).
_FAILED_UNTIL = STAGES.index("merged")

#: The most runs of one task, and the most children of the runs of one task,
#: that :func:`task_stages` reads. Newest first. Each cap holds per task, so a
#: busy task never pushes the children of another task out of the read.
RUNS_PER_TASK = 20
CHILDREN_PER_TASK = 100


def _get(row: Any, key: str) -> Any:
    """One value of a plain dict or of a database row."""
    if isinstance(row, Mapping):
        return row.get(key)
    return getattr(row, key, None)


def _iso(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.isoformat()
    return value if isinstance(value, str) and value else None


def _sort_key(value: Any) -> float:
    """A key that orders times: the POSIX seconds of a ``datetime`` or of an
    ISO text. ``None`` and a bad text sort first."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return float("-inf")
    return value.timestamp() if isinstance(value, datetime) else float("-inf")


def _first(*values: Any) -> Any:
    for value in values:
        if value is not None:
            return value
    return None


def _child_stage(child: Any) -> str | None:
    kind = _get(child, "job_kind")
    if kind is not None:
        return JOB_STAGE.get(str(kind))
    name = str(_get(child, "agent_label") or "").lower()
    if VERIFY_WORD.search(name):
        return "verifying"
    if REVIEW_WORD.search(name):
        return "reviewing"
    return None


def _proofs(
    runs: Sequence[Any], children: Sequence[Any], refs: Sequence[Any],
    releases: Sequence[Any],
) -> list[tuple[str, Any, str | None]]:
    """Each ``(stage, since, link)`` that a record proves."""
    found: list[tuple[str, Any, str | None]] = []
    for run in runs:
        if _get(run, "status") in AGENT_RUN_OPEN_STATUSES:
            found.append(("building", _first(_get(run, "started_at"),
                                             _get(run, "created_at")), None))
    for child in children:
        stage = _child_stage(child)
        if stage is not None:
            link = _get(child, "external_link") if _get(child, "job_kind") else None
            found.append((stage, _first(_get(child, "started_at"),
                                        _get(child, "created_at")), link))
    merged_urls: set[str] = set()
    for ref in refs:
        if _get(ref, "kind") not in (None, "pull_request"):
            continue
        state, url = _get(ref, "state"), _get(ref, "url")
        if state == "merged" or _get(ref, "merged_at") is not None:
            found.append(("merged", _first(_get(ref, "merged_at"), _get(ref, "updated_at"),
                                           _get(ref, "created_at")), url))
            if url:
                merged_urls.add(str(url))
        elif state in (None, "open", "draft"):
            found.append(("pr_open", _get(ref, "created_at"), url))
    for record in releases:
        listed = {str(u) for u in (_get(record, "pull_requests") or ())}
        if not listed & merged_urls:
            continue
        found.append(("released", _get(record, "released_at"), _get(record, "link")))
        if _get(record, "live_at") is not None:
            found.append(("live", _get(record, "live_at"), _get(record, "link")))
    return found


def _held(runs: Sequence[Any], children: Sequence[Any], path_at: int) -> dict[str, Any] | None:
    """The hold of :data:`HOLDS` that covers the stage, or ``None``."""
    asks = [
        _first(_get(r, "ask_at"), _get(r, "last_activity_at"))
        for r in runs
        if _get(r, "status") in AGENT_RUN_OPEN_STATUSES
        and (_get(r, "status") == "awaiting" or _get(r, "waits_on_member") is True)
    ]
    if asks:
        known = [a for a in asks if a is not None]
        since = min(known, key=_sort_key) if known else None
        return {"stage": "waiting_on_person", "stage_since": _iso(since), "stage_link": None}
    jobs = [c for c in children if _get(c, "job_kind") is not None]
    if not jobs or path_at >= _FAILED_UNTIL:
        return None
    # The newest job: the latest ``created_at``. A tie goes to the latest
    # ``ended_at``, then to the highest id, so one input gives one answer.
    newest = max(jobs, key=lambda c: (_sort_key(_get(c, "created_at")),
                                      _sort_key(_get(c, "ended_at")),
                                      str(_get(c, "id") or "")))
    if _get(newest, "status") != "failed":
        return None
    return {"stage": "failed",
            "stage_since": _iso(_first(_get(newest, "ended_at"), _get(newest, "created_at"))),
            "stage_link": _get(newest, "external_link")}


def work_stage(
    *, runs: Sequence[Any] = (), children: Sequence[Any] = (), refs: Sequence[Any] = (),
    category: str | None = None, releases: Sequence[Any] = (),
) -> dict[str, Any]:
    """THE order of the stages of one task (see the module text). Pure.

    *runs* are the task runs (``status``, ``created_at``, ``started_at``,
    ``last_activity_at``, ``ask_at``, ``waits_on_member``). *children* are
    their children (``id``, ``job_kind``, ``agent_label``, ``status``,
    ``created_at``, ``started_at``, ``ended_at``, ``external_link``). *refs*
    are the references (``kind``, ``url``, ``state``, ``created_at``,
    ``merged_at``, ``updated_at``). *category* is the status category of the
    task. *releases* are SW-72 records (``pull_requests``, ``released_at``,
    ``live_at``, ``link``). Each item is a dict or a row."""
    found = _proofs(runs, children, refs, releases)
    path_at = max((STAGES.index(s) for s, _, _ in found), default=-1)
    if category not in CLOSED_CATEGORIES:
        hold = _held(runs, children, path_at)
        if hold is not None:
            return hold
    if path_at < 0:
        return {"stage": None, "stage_since": None, "stage_link": None}
    stage = STAGES[path_at]
    mine = [(since, link) for s, since, link in found if s == stage]
    times = [since for since, _ in mine if since is not None]
    linked = [(since, link) for since, link in mine if link]
    # The newest record with a link. A tie goes to the highest link text.
    link = max(linked, key=lambda x: (_sort_key(x[0]), str(x[1])))[1] if linked else None
    return {"stage": stage,
            "stage_since": _iso(min(times, key=_sort_key)) if times else None,
            "stage_link": link}


# ── The read ────────────────────────────────────────────────────────────────

#: The newest runs of each task, with the time of the newest open ask of an
#: awaiting run and whether the run waits on a member now. The org arm stands
#: beside FORCE RLS.
_RUNS_SQL = f"""
WITH ranked AS (
    SELECT r.id, r.task_id, r.status, r.created_at, r.started_at, r.last_activity_at,
           (r.status = 'in_progress' AND r.waiting_on = 'member'
            AND r.waiting_until > now()) AS waits_on_member,
           row_number() OVER (PARTITION BY r.task_id
                              ORDER BY r.created_at DESC, r.id DESC) AS n
      FROM pm_agent_runs r
     WHERE r.task_id = ANY(CAST(:ids AS uuid[]))
       AND r.organization_id = {BOUND_ORG_SQL}
)
SELECT ranked.*,
       CASE WHEN ranked.status = 'awaiting' THEN (
           SELECT max(a.created_at) FROM pm_agent_run_activities a
            WHERE a.run_id = ranked.id AND a.type = 'elicitation'
              AND NOT EXISTS (SELECT 1 FROM pm_agent_run_activities p
                               WHERE p.run_id = a.run_id AND p.in_reply_to = a.id))
       END AS ask_at
  FROM ranked
 WHERE ranked.n <= :per_task
"""

#: The children (sub-agents and jobs) of those runs: the newest
#: ``:per_task`` of the runs of each task. The parent and the child both carry
#: the org arm beside FORCE RLS.
_CHILDREN_SQL = f"""
WITH ranked AS (
    SELECT c.id, c.parent_run_id, c.job_kind, c.agent_label, c.status, c.created_at,
           c.started_at, c.ended_at, c.external_link,
           row_number() OVER (PARTITION BY p.task_id
                              ORDER BY c.created_at DESC, c.id DESC) AS n
      FROM pm_agent_runs c
      JOIN pm_agent_runs p ON p.id = c.parent_run_id
       AND p.organization_id = {BOUND_ORG_SQL}
     WHERE c.kind = 'child' AND c.parent_run_id = ANY(CAST(:runs AS uuid[]))
       AND c.organization_id = {BOUND_ORG_SQL}
)
SELECT id, parent_run_id, job_kind, agent_label, status, created_at, started_at,
       ended_at, external_link
  FROM ranked
 WHERE n <= :per_task
 ORDER BY created_at DESC, id DESC
"""

#: The pull request references of the tasks.
_REFS_SQL = f"""
SELECT task_id, kind, url, state, created_at, merged_at, updated_at
  FROM pm_task_refs
 WHERE task_id = ANY(CAST(:ids AS uuid[])) AND kind = 'pull_request'
   AND organization_id = {BOUND_ORG_SQL}
"""

#: The status category of each task.
_CATEGORY_SQL = f"""
SELECT t.id, s.category
  FROM pm_tasks t
  LEFT JOIN pm_task_statuses s ON s.id = t.status_id
 WHERE t.id = ANY(CAST(:ids AS uuid[]))
   AND t.organization_id = {BOUND_ORG_SQL}
"""


async def release_records(db: Any, task_ids: Sequence[str]) -> dict[str, list[Any]]:
    """The SW-72 release records of each task. None today.

    TODO(SW-72, task 1918): read ``pm_release_events`` when it lands. Return
    each record as ``{pull_requests, released_at, live_at, link}``, where
    ``pull_requests`` holds the URLs of the merged pull requests that the
    record lists. Never call GitHub or a deploy host here."""
    del db, task_ids
    return {}


async def task_stages(db: Any, task_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """The three fields of each task in *task_ids*, through the session *db*
    of the bound tenant. The caller passes only tasks that the member sees.
    The runs and their children are read only while the runs flag is on."""
    ids = sorted({str(t) for t in task_ids if t})
    if not ids:
        return {}
    runs: list[Any] = []
    children: list[Any] = []
    if agent_runs_enabled():
        runs = list((await db.execute(
            text(_RUNS_SQL), {"ids": ids, "per_task": RUNS_PER_TASK})).fetchall())
        run_ids = sorted({str(_get(r, "id")) for r in runs})
        if run_ids:
            children = list((await db.execute(
                text(_CHILDREN_SQL),
                {"runs": run_ids, "per_task": CHILDREN_PER_TASK})).fetchall())
    refs = list((await db.execute(text(_REFS_SQL), {"ids": ids})).fetchall())
    categories = {str(_get(r, "id")): _get(r, "category")
                  for r in (await db.execute(text(_CATEGORY_SQL), {"ids": ids})).fetchall()}
    releases = await release_records(db, ids)

    task_of = {str(_get(r, "id")): str(_get(r, "task_id")) for r in runs}
    by_task: dict[str, dict[str, list[Any]]] = {
        t: {"runs": [], "children": [], "refs": []} for t in ids}
    for r in runs:
        by_task.get(str(_get(r, "task_id")), {"runs": []})["runs"].append(r)
    for c in children:
        task = task_of.get(str(_get(c, "parent_run_id")))
        if task is not None:
            by_task[task]["children"].append(c)
    for ref in refs:
        by_task.get(str(_get(ref, "task_id")), {"refs": []})["refs"].append(ref)
    return {
        t: work_stage(runs=got["runs"], children=got["children"], refs=got["refs"],
                      category=categories.get(t), releases=releases.get(t, []))
        for t, got in by_task.items()
    }


async def attach_work_stage(
    db: Any, rows: list[dict[str, Any]], *, organization_id: str | None,
) -> list[dict[str, Any]]:
    """Fill :data:`STAGE_KEYS` on each task row (``id``), in place. The call
    site of ``GET /projects/tasks/{id}``, inside its session.

    Dark: while ``AGENT_MAP_ORGS`` does not hold *organization_id* (the one
    reader ``agent_summary.agent_map_allowed``), the rows get no key and the
    read sends no statement. The org comes from the session (R5)."""
    from gateway.routes.projects.agent_summary import agent_map_allowed

    if not agent_map_allowed(organization_id):
        return rows
    stages = await task_stages(db, [str(r["id"]) for r in rows if r.get("id")])
    empty = dict.fromkeys(STAGE_KEYS)
    for row in rows:
        row.update(stages.get(str(row.get("id")), empty))
    return rows


async def attach_map_stages(answer: dict[str, Any]) -> dict[str, Any]:
    """Fill :data:`STAGE_KEYS` on each run of a map answer (``task_id``), in
    place. The one call site of ``shape=map``, after the read closed its
    session. A map with no run opens no session."""
    runs = [r for r in answer.get("runs") or () if isinstance(r, dict)]
    ids = [str(r["task_id"]) for r in runs if r.get("task_id")]
    stages: dict[str, dict[str, Any]] = {}
    if ids:
        async with _tenant_session() as db:
            stages = await task_stages(db, ids)
    empty = dict.fromkeys(STAGE_KEYS)
    for run in runs:
        run.update(stages.get(str(run.get("task_id")), empty))
    return answer
