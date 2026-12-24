"""Projects · the system stages of a task (WS-MCP SW-119, the read half of SW-71).

Spec: ``agent_coordination.md`` "The stages (SW-71)" and its table, the row
SW-119, and the binding brief of metorite-78 (2026-11-28), "SW-119: where the
work is".

A READ, never a write. It stores nothing in ``pm_task_stages`` and it adds no
``report_stage``. Both belong to the write half of SW-71.

Each task gets these fields (:data:`STAGE_KEYS`):

* ``stages``: the nine SW-71 stages in order (:data:`STAGES`), each as
  ``{stage, state, since, link, detail}``. The state is one of
  :data:`STATES`.
* ``stage``: the current stage (:func:`current_of`). It is the first stage
  whose state is not ``passed``, ``waived`` or ``na``, AFTER the furthest
  ``passed`` stage. With no passed stage, it is the first such stage of all.
  So a merged task reads ``release``. ``stage_since`` and ``stage_link`` are
  the ``since`` and the ``link`` of that stage. A ``pending`` stage with no
  record behind the furthest passed stage reads the detail "skipped", so a
  reader can warn "merged without a verifier". A ``failed`` stage behind it
  keeps ``failed``.
* ``waiting_on_person``: a FLAG beside the stage, not a stage. True while an
  open run awaits an answer to an open ask, or waits on a member now, and the
  task is not finished (``filters.CLOSED_CATEGORIES``). ``waiting_since`` is
  the time of the open ask (else the last event of the run). ``waiting_link``
  is the in-app link of the task, ``/projects?task=<id>``. That is the link
  that the bell gives for an agent question (``app/projects/lib/notifications.ts``
  ``linkTo``, ``shell/needs.py`` ``task_href``). The question has no URL of
  its own.

**ONE function owns the stages** (:func:`work_stage`). It is pure: it opens no
session, reads no clock and calls no outside service.

What each stage reads, from the records on main. Only a GitHub record or
the SW-72 record passes a stage. An agent record is a claim (§3.11.7): it
never passes and never fails a stage.

* ``audit`` and ``preview``: ``na`` with the detail "not tracked yet". No
  record on main reads them. ``audit`` needs ``report_stage``, and
  ``preview`` needs a question with ``purpose: preview`` (SW-46). The detail
  tells them apart from a true ``na``.
* ``build``: ``passed`` when a pull request reference exists (open, draft,
  merged, or not read yet). A closed one does not count. Else ``pending``,
  with the detail "run open" while a run of the task is open.
* ``verify``: a sub-agent with a word in its name that starts with "verif".
  ``review``: a sub-agent with a word that starts with "review", or a
  ``review`` job. Each is a claim: SW-71 wants a verifier run on the head
  commit (SW-59) and the reviewer's decision (SW-18), and neither exists on
  main. So ``verify`` and ``review`` never pass here.
* ``ci``: the GitHub checks state of the newest pull request reference that
  has one (``pm_task_refs.checks_state``, migration 282): ``passing`` is
  ``passed``, ``failing`` is ``failed``, ``pending`` is ``pending``, with the
  link of the pull request. With ``none`` or NULL, the ``github_action`` and
  ``ci_local`` jobs (SW-116) read, as a claim. GitHub wins over a job. The read
  takes ``head_sha`` too, for SW-59, and uses it for nothing yet.
* ``merge``: ``passed`` only by a merged pull request reference (``state =
  'merged'`` or ``merged_at``). Else a ``merge_queue`` job gives ``pending``
  "in queue", or ``pending`` "claimed failed" when it failed.
* ``release`` and ``live``: the SW-72 release record (task 4251,
  ``pm_release_events``, migration 538), read by :func:`release_records`.
  The first record that lists a MERGED pull request reference of the task
  passes ``release`` at its ``released_at``, and ``live`` at its
  ``live_at``, each with the run URL as the link. A record that lists only a
  reference that is not merged passes nothing. With no record, both read
  ``pending`` with the detail "no release record". A ``release`` job is a
  lane claim and passes nothing.

**The newest agent record decides a claim.** It is the one with the latest
``created_at``. A tie goes to the latest ``ended_at``, then to the highest id.
``completed`` reads ``pending`` "claimed", ``failed`` reads ``pending``
"claimed failed", an open record reads ``pending`` "running", and any other
reads ``pending`` "unknown". ``failed`` is a STATE of a stage. No separate
``failed`` stage exists.

**Dark.** ``get_task`` gives the fields only while ``AGENT_MAP_ORGS`` holds the
org, the flag of the map read. The map read is behind the same flag.

**Visibility (D12).** The callers pass only tasks that the member already sees
(``load_visible_task`` for ``get_task``, the ONE ``seen`` text for the map).
Every record that this module reads is a record of such a task: its runs and
their children (``GET /projects/tasks/{id}/agent-runs`` lists them to each
member who sees the task) and its references (``GET .../refs``, the same
rule). A release record is read only through a reference of such a task, and
it gives only its times and its run URL. So no state, time or link names a
row that the member cannot see.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any
from urllib.parse import quote

from gateway.routes.projects.core import _tenant_session
from gateway.routes.projects.filters import (
    AGENT_RUN_OPEN_STATUSES,
    BOUND_ORG_SQL,
    CLOSED_CATEGORIES,
    agent_runs_enabled,
)
from sqlalchemy import text

#: The SW-71 stages, in order.
STAGES: tuple[str, ...] = (
    "audit", "build", "verify", "review", "preview", "ci", "merge", "release", "live",
)
#: The SW-71 states of one stage.
STATES: tuple[str, ...] = ("pending", "passed", "failed", "waived", "na")
#: The states that a stage leaves behind. The current stage is the first one
#: whose state is not in this set.
DONE_STATES: frozenset[str] = frozenset({"passed", "waived", "na"})
#: The keys of one stage.
STAGE_ITEM_KEYS: tuple[str, ...] = ("stage", "state", "since", "link", "detail")
#: AMR-11 (task 4229). The map read adds ``record`` to each stage: the id of
#: the child run (a sub-agent or a job) whose claim decides the stage, or
#: null. :func:`attach_map_stages` keeps the id only when that child is a row
#: of the same answer, so only through the ONE ``seen`` text. ``get_task`` and
#: the MCP tool keep :data:`STAGE_ITEM_KEYS`.
MAP_STAGE_ITEM_KEYS: tuple[str, ...] = (*STAGE_ITEM_KEYS, "record")
#: The keys that each task row and each map run gets.
STAGE_KEYS: tuple[str, ...] = (
    "stages", "stage", "stage_since", "stage_link",
    "waiting_on_person", "waiting_since", "waiting_link",
)
#: The fixed details. No agent text reaches a detail.
DETAILS: tuple[str, ...] = (
    "not tracked yet", "run open", "running", "unknown", "in queue",
    "claimed", "claimed failed", "skipped", "no release record",
)
#: The GitHub checks states of a pull request reference (migration 282) that
#: give a ``ci`` state. ``none`` and NULL give none, and the jobs read then.
CHECKS_STATE: dict[str, str] = {"passing": "passed", "failing": "failed", "pending": "pending"}

#: The job kinds of SW-116 (``agent_runs.JOB_KINDS``) and the stage of each.
#: A ``release`` job is a lane claim, not the SW-72 record, so it reads no
#: stage. A ``merge_queue`` job reads ``merge`` only while no merged
#: reference exists.
JOB_STAGE: dict[str, str | None] = {
    "review": "review",
    "github_action": "ci",
    "ci_local": "ci",
    "merge_queue": "merge",
    "release": None,
    # FLEET-9: the switch of the account of a machine is not a stage of a
    # task, so it reads no stage.
    "account_switch": None,
}

#: The words in a sub-agent name that make it a verifier or a reviewer. Each
#: must start a word, so ``preview-capture`` is not a reviewer and
#: ``unverified-fix`` is not a verifier.
VERIFY_WORD = re.compile(r"\bverif")
REVIEW_WORD = re.compile(r"\breview")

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


def _item(stage: str, state: str, since: Any = None, link: Any = None,
          detail: str | None = None) -> dict[str, Any]:
    return {"stage": stage, "state": state, "since": _iso(since),
            "link": link or None, "detail": detail}


def _child_stage(child: Any) -> str | None:
    kind = _get(child, "job_kind")
    if kind is not None:
        return JOB_STAGE.get(str(kind))
    name = str(_get(child, "agent_label") or "").lower()
    if VERIFY_WORD.search(name):
        return "verify"
    if REVIEW_WORD.search(name):
        return "review"
    return None


def _newest(records: Sequence[Any]) -> Any:
    """The newest record: the latest ``created_at``, then the latest
    ``ended_at``, then the highest id. One input gives one answer."""
    return max(records, key=lambda c: (_sort_key(_get(c, "created_at")),
                                       _sort_key(_get(c, "ended_at")),
                                       str(_get(c, "id") or "")))


def _claim(stage: str, records: Sequence[Any]) -> dict[str, Any]:
    """The state of a stage that agent records read, by the newest one. An
    agent names its sub-agent and reports its job, so each is a CLAIM
    (§3.11.7): it never passes and never fails a stage. A completed record
    reads ``pending`` "claimed", a failed one ``pending`` "claimed failed",
    an open one ``pending`` "running", and any other ``pending`` "unknown"."""
    if not records:
        return _item(stage, "pending")
    newest = _newest(records)
    return {**_claim_item(stage, newest), "_record": _get(newest, "id")}


def _claim_item(stage: str, newest: Any) -> dict[str, Any]:
    """The item of a claim stage by its newest record (:func:`_claim`)."""
    status = _get(newest, "status")
    link = _get(newest, "external_link") if _get(newest, "job_kind") else None
    ended = _first(_get(newest, "ended_at"), _get(newest, "created_at"))
    if status == "completed":
        return _item(stage, "pending", ended, link, "claimed")
    if status == "failed":
        return _item(stage, "pending", ended, link, "claimed failed")
    is_open = status in AGENT_RUN_OPEN_STATUSES
    return _item(stage, "pending", _first(_get(newest, "started_at"), _get(newest, "created_at")),
                 link, "running" if is_open else "unknown")


def _ci(live_prs: Sequence[Any], jobs: Sequence[Any]) -> dict[str, Any]:
    """``ci``: the GitHub checks state of the newest pull request reference
    that has one (:data:`CHECKS_STATE`). GitHub wins over a job. With none,
    the jobs read, as a claim (:func:`_claim`)."""
    checked = [r for r in live_prs if _get(r, "checks_state") in CHECKS_STATE]
    if not checked:
        return _claim("ci", jobs)
    ref = max(checked, key=lambda r: (_sort_key(_get(r, "created_at")), str(_get(r, "url"))))
    state = CHECKS_STATE[str(_get(ref, "checks_state"))]
    # A GitHub record exists, so a pending check reads "running", never
    # "skipped" (Opus review P2 of 5e57d58370).
    return _item("ci", state,
                 _first(_get(ref, "checks_fetched_at"), _get(ref, "updated_at"),
                        _get(ref, "created_at")), _get(ref, "url"),
                 "running" if state == "pending" else None)


def _pull_requests(refs: Sequence[Any]) -> tuple[list[Any], list[Any]]:
    """``(live, merged)``: the pull request references that count for
    ``build`` (not closed), and the merged ones."""
    live, merged = [], []
    for ref in refs:
        if _get(ref, "kind") not in (None, "pull_request"):
            continue
        state = _get(ref, "state")
        if state == "merged" or _get(ref, "merged_at") is not None:
            live.append(ref)
            merged.append(ref)
        elif state in (None, "open", "draft"):
            live.append(ref)
    return live, merged


def _newest_link(refs: Sequence[Any], when: str) -> Any:
    """The URL of the newest reference by *when*. A tie goes to the highest
    URL text."""
    linked = [r for r in refs if _get(r, "url")]
    if not linked:
        return None
    return _get(max(linked, key=lambda r: (_sort_key(_get(r, when)), str(_get(r, "url")))),
                "url")


def _earliest(values: Iterable[Any]) -> Any:
    known = [v for v in values if v is not None]
    return min(known, key=_sort_key) if known else None


def _furthest_passed(stages: Sequence[Mapping[str, Any]]) -> int:
    return max((n for n, i in enumerate(stages) if i.get("state") == "passed"), default=-1)


def current_of(stages: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """The current stage: the first stage whose state is not ``passed``,
    ``waived`` or ``na``, AFTER the furthest ``passed`` stage. With no passed
    stage, the first such stage of all. ``None`` when no such stage is left."""
    for item in stages[_furthest_passed(stages) + 1:]:
        if item.get("state") not in DONE_STATES:
            return item
    return None


def _mark_skipped(stages: list[dict[str, Any]]) -> None:
    """A ``pending`` stage with no record behind the furthest ``passed``
    stage reads the detail "skipped", so a reader can warn, for example
    "merged without a verifier". A stage with a record keeps its detail, and
    a ``failed`` stage keeps ``failed``."""
    furthest = _furthest_passed(stages)
    if furthest < 0:
        return
    for item in stages[:furthest]:
        if item["state"] == "pending" and item["detail"] is None:
            item["detail"] = "skipped"


def work_stage(
    *, runs: Sequence[Any] = (), children: Sequence[Any] = (), refs: Sequence[Any] = (),
    category: str | None = None, releases: Sequence[Any] = (), task_id: str | None = None,
    with_records: bool = False,
) -> dict[str, Any]:
    """THE system stages of one task (see the module text). Pure.

    *runs* are the task runs (``status``, ``created_at``, ``started_at``,
    ``last_activity_at``, ``ask_at``, ``waits_on_member``). *children* are
    their children (``id``, ``job_kind``, ``agent_label``, ``status``,
    ``created_at``, ``started_at``, ``ended_at``, ``external_link``). *refs*
    are the references (``kind``, ``url``, ``state``, ``created_at``,
    ``merged_at``, ``updated_at``, ``checks_state``, ``checks_fetched_at``).
    *category* is the status category of the
    task. *releases* are SW-72 records (``pull_requests``, ``released_at``,
    ``live_at``, ``link``). *task_id* makes ``waiting_link``. Each item is a
    dict or a row."""
    by_stage: dict[str, list[Any]] = {"verify": [], "review": [], "ci": [], "merge": []}
    for child in children:
        stage = _child_stage(child)
        if stage is not None:
            by_stage[stage].append(child)
    live_prs, merged_prs = _pull_requests(refs)
    open_runs = [r for r in runs if _get(r, "status") in AGENT_RUN_OPEN_STATUSES]

    out = [_item("audit", "na", detail="not tracked yet")]
    if live_prs:
        out.append(_item("build", "passed", _earliest(_get(r, "created_at") for r in live_prs),
                         _newest_link(live_prs, "created_at")))
    elif open_runs:
        out.append(_item("build", "pending",
                         _earliest(_first(_get(r, "started_at"), _get(r, "created_at"))
                                   for r in open_runs), detail="run open"))
    else:
        out.append(_item("build", "pending"))
    out.append(_claim("verify", by_stage["verify"]))
    out.append(_claim("review", by_stage["review"]))
    out.append(_item("preview", "na", detail="not tracked yet"))
    out.append(_ci(live_prs, by_stage["ci"]))
    if merged_prs:
        out.append(_item("merge", "passed",
                         _earliest(_first(_get(r, "merged_at"), _get(r, "updated_at"),
                                          _get(r, "created_at")) for r in merged_prs),
                         _newest_link(merged_prs, "merged_at")))
    elif by_stage["merge"]:
        queued = _claim("merge", by_stage["merge"])
        if queued["detail"] != "claimed failed":
            queued["detail"] = "in queue"
        out.append(queued)
    else:
        out.append(_item("merge", "pending"))
    merged_urls = {str(_get(r, "url")) for r in merged_prs if _get(r, "url")}
    record = next((r for r in releases
                   if {str(u) for u in (_get(r, "pull_requests") or ())} & merged_urls), None)
    if record is None:
        out.append(_item("release", "pending", detail="no release record"))
        out.append(_item("live", "pending", detail="no release record"))
    else:
        out.append(_item("release", "passed", _get(record, "released_at"), _get(record, "link")))
        live_at = _get(record, "live_at")
        out.append(_item("live", "passed", live_at, _get(record, "link")) if live_at is not None
                   else _item("live", "pending"))

    # AMR-11: the record of a claim. Only the map read asks for it, and
    # ``attach_map_stages`` masks every id that its answer does not hold.
    for item in out:
        record = item.pop("_record", None)
        if with_records:
            item["record"] = str(record) if record is not None else None
    asks = [_first(_get(r, "ask_at"), _get(r, "last_activity_at")) for r in open_runs
            if _get(r, "status") == "awaiting" or _get(r, "waits_on_member") is True]
    waiting = bool(asks) and category not in CLOSED_CATEGORIES
    _mark_skipped(out)
    now = current_of(out)
    return {
        "stages": out,
        "stage": now["stage"] if now else None,
        "stage_since": now["since"] if now else None,
        "stage_link": now["link"] if now else None,
        "waiting_on_person": waiting,
        "waiting_since": _iso(_earliest(asks)) if waiting else None,
        "waiting_link": (f"/projects?task={quote(str(task_id))}"
                         if waiting and task_id else None),
    }


def empty_stage() -> dict[str, Any]:
    """The fields of a task with no answer from the read."""
    return {"stages": [], "stage": None, "stage_since": None, "stage_link": None,
            "waiting_on_person": False, "waiting_since": None, "waiting_link": None}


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
     WHERE r.task_id IS NOT NULL
       AND r.task_id = ANY(CAST(:ids AS uuid[]))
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
SELECT task_id, kind, url, state, created_at, merged_at, updated_at,
       checks_state, checks_fetched_at, head_sha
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


#: The SW-72 release records of the tasks (migration 538). One row for each
#: pull request reference of a task that a record lists, earliest release
#: first. ``pr_refs`` holds the key of ``pm_task_refs.ref``, so the join is
#: on that key, through the GIN index of ``pr_refs``. The record comes from
#: the GitHub deploy workflow, so only a GitHub reference matches: a
#: Bitbucket reference has the same ``owner/repo#N`` key. Both tables carry
#: the org arm beside FORCE RLS. The reference may be in any state here.
#: :func:`work_stage` passes a stage only for a MERGED reference.
_RELEASES_SQL = f"""
SELECT r.task_id, r.url, e.released_at, e.live_at, e.run_url
  FROM pm_task_refs r
  JOIN pm_release_events e
    ON e.organization_id = r.organization_id
   AND e.pr_refs @> ARRAY[r.ref]
 WHERE r.task_id = ANY(CAST(:ids AS uuid[]))
   AND r.kind = 'pull_request'
   AND r.provider = 'github'
   AND r.organization_id = {BOUND_ORG_SQL}
   AND e.organization_id = {BOUND_ORG_SQL}
 ORDER BY r.task_id, e.released_at ASC, e.created_at ASC, e.id ASC
"""


async def release_records(db: Any, task_ids: Sequence[str]) -> dict[str, list[Any]]:
    """The SW-72 release records of each task, through the session *db* of
    the bound tenant (``pm_release_events``, ``POST /releases``).

    Each record is ``{pull_requests, released_at, live_at, link}``, the shape
    that :func:`work_stage` reads: ``pull_requests`` holds the URL of the
    reference that the record lists, and ``link`` is the run URL of the
    release. The earliest release comes first, so :func:`work_stage` takes
    the first release that shipped the merged pull request. It never calls
    GitHub or a deploy host."""
    ids = sorted({str(t) for t in task_ids if t})
    if not ids:
        return {}
    out: dict[str, list[Any]] = {}
    for row in (await db.execute(text(_RELEASES_SQL), {"ids": ids})).fetchall():
        out.setdefault(str(_get(row, "task_id")), []).append({
            "pull_requests": [_get(row, "url")],
            "released_at": _get(row, "released_at"),
            "live_at": _get(row, "live_at"),
            "link": _get(row, "run_url"),
        })
    return out


async def task_stages(db: Any, task_ids: Iterable[str], *,
                      with_records: bool = False) -> dict[str, dict[str, Any]]:
    """The fields of :data:`STAGE_KEYS` of each task in *task_ids*, through the session *db*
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
                      category=categories.get(t), releases=releases.get(t, []), task_id=t,
                      with_records=with_records)
        for t, got in by_task.items()
    }


# ── Stage entry times (WS-SF SF-9, software_factory.md §5.2) ────────────────

#: SF-9. The basis of a time. ``record`` is a time that Metorite, GitHub or
#: the release workflow wrote about the fact itself. ``claim`` is the time of a
#: record that an agent reported (a sub-agent or a job). A flow figure uses
#: ``record`` times only.
TIME_BASES: tuple[str, ...] = ("record", "claim")
#: SF-9. Why a time is null. No agent text reaches a reason.
TIME_REASONS: tuple[str, ...] = (
    "not tracked yet", "no release record", "no record", "claim only", "no event time",
)
#: The keys of one stage of the answer. For each of the two times, exactly one
#: of the time and the reason is null, and the basis is set with the time.
STAGE_TIME_KEYS: tuple[str, ...] = (
    "stage", "entered_at", "entered_basis", "entered_reason",
    "passed_at", "passed_basis", "passed_reason",
)

#: The first time that a run of each task started. No cap: the earliest run
#: counts, so a newest-first cap would lose it. A child has no task, so only
#: task runs match.
_BUILD_START_SQL = f"""
SELECT r.task_id, min(r.started_at) AS first_at
  FROM pm_agent_runs r
 WHERE r.task_id IS NOT NULL
   AND r.task_id = ANY(CAST(:ids AS uuid[]))
   AND r.organization_id = {BOUND_ORG_SQL}
 GROUP BY r.task_id
"""

#: The first child (sub-agent or job) of each kind and name under the runs of
#: each task. No cap. The read groups on the display columns and never filters
#: on them: :func:`_child_stage` gives the stage in Python.
_CHILD_FIRSTS_SQL = f"""
SELECT p.task_id, c.job_kind, c.agent_label, min(c.created_at) AS first_at
  FROM pm_agent_runs c
  JOIN pm_agent_runs p ON p.id = c.parent_run_id
   AND p.organization_id = {BOUND_ORG_SQL}
 WHERE c.kind = 'child' AND p.task_id = ANY(CAST(:ids AS uuid[]))
   AND c.organization_id = {BOUND_ORG_SQL}
 GROUP BY p.task_id, c.job_kind, c.agent_label
"""


def _time(at: Any, reason: str = "no record", basis: str = "record") -> tuple[Any, Any, Any]:
    """``(time, basis, reason)``. A time takes *basis*. No time takes *reason*."""
    stamp = _iso(at)
    return (stamp, basis, None) if stamp else (None, None, reason)


def stage_times(
    *, build_started: Any = None, child_firsts: Sequence[Any] = (),
    refs: Sequence[Any] = (), releases: Sequence[Any] = (),
) -> list[dict[str, Any]]:
    """SF-9. The time that one task entered and passed each stage of
    :data:`STAGES`. Pure, as :func:`work_stage`, and with the same rule: only
    a GitHub record or the SW-72 record passes a stage.

    *build_started* is the first start of a run of the task. *child_firsts* are
    rows of :data:`_CHILD_FIRSTS_SQL` (``job_kind``, ``agent_label``,
    ``first_at``). *refs* and *releases* are the rows of :func:`work_stage`.

    Nothing is guessed. A time that no record proves is null with a reason of
    :data:`TIME_REASONS`. The read never uses ``updated_at``,
    ``checks_fetched_at`` or ``landing_at``, because each one is written again
    later. An entry later than the pass reads null, "no record". So does a
    ``record`` time that is later than the pass of a LATER stage, for example a
    pull request that a person linked after its merge. So two ``record`` passes
    never run backwards."""
    firsts: dict[str, list[Any]] = {"verify": [], "review": [], "ci": [], "merge": []}
    for child in child_firsts:
        stage = _child_stage(child)
        if stage is not None:
            firsts[stage].append(_get(child, "first_at"))
    live_prs, merged_prs = _pull_requests(refs)

    entered: dict[str, tuple[Any, Any, Any]] = {}
    passed: dict[str, tuple[Any, Any, Any]] = {}
    for stage in ("audit", "preview"):
        entered[stage] = passed[stage] = _time(None, "not tracked yet")
    entered["build"] = _time(build_started)
    passed["build"] = _time(_earliest(_get(r, "created_at") for r in live_prs))
    for stage, found in firsts.items():
        entered[stage] = _time(_earliest(found), basis="claim")
    passed["verify"] = passed["review"] = _time(None, "claim only")
    # GitHub says that the checks pass, and keeps no time of it.
    passed["ci"] = _time(None, "no event time" if _ci(live_prs, [])["state"] == "passed"
                         else "no record")
    merged_at = [_get(r, "merged_at") for r in merged_prs]
    if merged_prs and any(at is None for at in merged_at):
        # The first merge is unknown while one merged reference holds no time.
        passed["merge"] = _time(None, "no event time")
    else:
        passed["merge"] = _time(_earliest(merged_at))
    merged_urls = {str(_get(r, "url")) for r in merged_prs if _get(r, "url")}
    record = next((r for r in releases
                   if {str(u) for u in (_get(r, "pull_requests") or ())} & merged_urls), None)
    entered["release"] = entered["live"] = _time(None)
    if record is None:
        passed["release"] = passed["live"] = _time(None, "no release record")
    else:
        passed["release"] = _time(_get(record, "released_at"))
        passed["live"] = _time(_get(record, "live_at"))

    out = []
    ceiling = float("inf")  # the earliest pass of the stages after this one
    for stage in reversed(STAGES):
        entry, end = entered[stage], passed[stage]
        if end[0] and _sort_key(end[0]) > ceiling:
            end = _time(None)
        if entry[0] and (
            (end[0] and _sort_key(entry[0]) > _sort_key(end[0]))
            or (entry[1] == "record" and _sort_key(entry[0]) > ceiling)
        ):
            entry = _time(None)
        if end[0]:
            ceiling = min(ceiling, _sort_key(end[0]))
        out.append(dict(zip(STAGE_TIME_KEYS, (stage, *entry, *end), strict=True)))
    return out[::-1]


async def task_stage_times(db: Any, task_ids: Iterable[str]) -> dict[str, list[dict[str, Any]]]:
    """SF-9. :func:`stage_times` of each task in *task_ids*, through the
    session *db* of the bound tenant, in four reads for any number of tasks.
    The caller passes only tasks that the member sees (D12). The runs and
    their children are read only while the runs flag is on."""
    ids = sorted({str(t) for t in task_ids if t})
    if not ids:
        return {}
    starts: dict[str, Any] = {}
    firsts: dict[str, list[Any]] = {}
    if agent_runs_enabled():
        for row in (await db.execute(text(_BUILD_START_SQL), {"ids": ids})).fetchall():
            starts[str(_get(row, "task_id"))] = _get(row, "first_at")
        for row in (await db.execute(text(_CHILD_FIRSTS_SQL), {"ids": ids})).fetchall():
            firsts.setdefault(str(_get(row, "task_id")), []).append(row)
    refs: dict[str, list[Any]] = {}
    for row in (await db.execute(text(_REFS_SQL), {"ids": ids})).fetchall():
        refs.setdefault(str(_get(row, "task_id")), []).append(row)
    releases = await release_records(db, ids)
    return {
        t: stage_times(build_started=starts.get(t), child_firsts=firsts.get(t, []),
                       refs=refs.get(t, []), releases=releases.get(t, []))
        for t in ids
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
    for row in rows:
        row.update(stages.get(str(row.get("id"))) or empty_stage())
    return rows


async def attach_map_stages(answer: dict[str, Any]) -> dict[str, Any]:
    """Fill :data:`STAGE_KEYS` on each run of a map answer (``task_id``), in
    place. The one call site of ``shape=map``, after the read closed its
    session. A map with no run opens no session.

    AMR-11: each stage gets ``record`` (:data:`MAP_STAGE_ITEM_KEYS`). The id
    stays only when the child is a row of ``children`` of this answer, which
    the ONE ``seen`` text gave. Any other id reads null, so a record of a run
    that the viewer cannot see names no one and leaks no id."""
    runs = [r for r in answer.get("runs") or () if isinstance(r, dict)]
    ids = [str(r["task_id"]) for r in runs if r.get("task_id")]
    stages: dict[str, dict[str, Any]] = {}
    if ids:
        async with _tenant_session() as db:
            stages = await task_stages(db, ids, with_records=True)
    shown = {str(c.get("child_id")) for c in answer.get("children") or ()
             if isinstance(c, dict) and c.get("child_id")}
    for run in runs:
        got = stages.get(str(run.get("task_id"))) or empty_stage()
        run.update({**got, "stages": [
            {**item, "record": item["record"] if item.get("record") in shown else None}
            for item in got["stages"]]})
    return answer
