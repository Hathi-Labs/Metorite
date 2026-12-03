"""GitHub issues on the board (WS-SF SF-7, task 4314).

Spec: ``project-docs/specs/software_factory.md`` §4.2.

**This module is the one writer of ``pm_github_repos`` and
``pm_github_issues``** (migration 560). The webhook
(``routes/github/webhook.py``), the reconcile poll
(``github_reconcile_loop.run_org``), the opt-in routes
(``routes/github/connect.py``) and the project link routes
(``routes/projects/github_repo.py``) call it.

**One apply function.** :func:`apply_issue` takes one issue, as GitHub sends
it in a webhook or in a list read, and applies it in the caller's tenant
session. It calls GitHub never, and it opens no session.

* It locks the repo row, then the task row, then the issue row. So two writers
  of one repo run one after the other, and a delete of a task cannot deadlock
  with an apply. A hard delete of a PROJECT can still deadlock with an apply,
  because the apply takes the project after the repo row. Postgres then aborts
  one side, and a later read applies the issue.
* **The claim.** ``INSERT … ON CONFLICT DO NOTHING`` on
  ``(organization_id, repo_id, issue_number)``, in the transaction that makes
  the task. A refused or a capped issue writes no row. So a row with no task
  means one thing only: a person deleted the task (the tombstone), and
  Metorite never makes it again.
* **The order.** An event older than the stored ``updated_at`` changes
  nothing. GitHub stamps whole seconds, so two events can share one stamp.
  The row keeps a digest of each webhook event applied at its stamp, and a
  delivery that repeats one changes nothing. A list read (``action`` None) is
  the state of GitHub now, so it is compared with the stored state only.
* Nothing here depends on the Redis delivery key.

**The effects** (the table of §4.2):

* A new open issue makes one task in triage in the intake project, through the
  one capture core (``intake.capture_task_in``), as ``system:github``.
* The text updates while the task is in triage and holds the text that
  Metorite last wrote. Else one note says that the issue changed.
* The type follows the labels while the task is in triage and holds the type
  that Metorite last wrote.
* A reopen moves a done task to the default open status. Any other task gets a
  note. A close writes one note and changes no status.

**The project link** (§4.2.1). A project links to one repository at most, and
a repository to one project at most. A link counts only while its row names the
live installation of the org (:func:`current_installation`). So a row of an old
installation never blocks a new link. A link never turns the issues of a
repository on. :func:`default_project_for_task` and :func:`issue_filter` read
the link, and they write nothing.

**No issue text in a note or in a log.** A note holds fixed words and a link
that this module builds from the repo name and the number. A log line holds
ids, a reason and counts.

**The tenant** is the argument ``org``. The webhook takes it from the
installation, the poll from the ``organization`` table, and the routes from the
session. It never comes from a payload (R5). Each statement names it.

**The events out** wait for the caller's commit
(:meth:`IssueOutcome.emit_all`). Only a new task emits
``pm.intake.captured``. A reopen that moves a task emits the two events of a
status move, as the merge rule does.

Fence: ``tests/unit/test_github_issues_r8.py`` and
``tests/unit/test_github_repo_link_r8.py`` (R8).
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger
from fastapi import HTTPException
from sqlalchemy import text

from gateway import github_sync
from gateway.connections import github as github_connection
from gateway.connections import github_app
from gateway.connections import store as connection_store
from gateway.db import bind_tenant, release_tenant, tenant_session
from gateway.routes.projects.core import (
    ACTOR_VIA,
    COMPLETED_CATEGORY,
    TRIAGE_CATEGORY,
    apply_status_transition,
    assert_holds_tasks,
    load_default_status,
    load_visible_project,
    record_activity,
    root_project_id,
    status_owner_id,
    update_row,
    vocabulary_scope,
)
from gateway.routes.projects.github_merge import MergeOutcome
from gateway.routes.projects.intake import capture_task_in
from gateway.routes.projects.task_vectors import enqueue_embed

_log = get_logger("gateway.github_issues")

#: The actor of each write that GitHub causes (D-PM-4), and the ``via`` word.
ACTOR = "system:github"
VIA = "github"
#: The source of the intake wrapper. ``POST /projects/intake`` refuses it.
SOURCE = "github"

#: The ``issues`` actions that the webhook applies. Any other action is ignored.
ISSUE_ACTIONS: frozenset[str] = frozenset({
    "opened", "edited", "reopened", "closed", "labeled", "unlabeled",
})

#: §4.2: the limits of one issue, and of one repo in 24 hours.
TITLE_CLIP = 500
BODY_CLIP = 20_000
DAILY_CAP = 100

#: An issue with one of these labels takes no type (SF-24). Else it takes Bug.
FEATURE_LABELS: frozenset[str] = frozenset({"enhancement", "feature"})
BUG_TYPE = "bug"
TICKET_TYPE = "ticket"

#: The digests that one row keeps for one stamp.
MAX_EVENT_MARKS = 20

#: The reconcile: the page sizes (a smaller one when an answer is too large for
#: the HTTP door), and the list reads of one repo in one tick.
PAGE_SIZES: tuple[int, ...] = (50, 10, 1)
MAX_ISSUE_READS = 6
#: The pages of the repository list of an installation (100 each).
MAX_REPO_PAGES = 10
#: The most projects that the opt-in list suggests.
MAX_SUGGESTIONS = 50

_MAX_ID = 2**63 - 1
_MAX_NUMBER = 2**31 - 1
_FULL_NAME_RE = re.compile(r"\A[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}\Z")


# ── The issue, as GitHub sends it ───────────────────────────────────────────


@dataclass(frozen=True)
class Issue:
    """One issue, cleaned and clipped. Never logged."""

    number: int
    title: str
    body: str | None
    state: str
    labels: frozenset[str]
    updated_at: datetime
    created_at: datetime


def stamp(value: Any) -> datetime | None:
    """An aware time of GitHub, or ``None``."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def positive_id(value: Any, limit: int = _MAX_ID) -> int | None:
    """A positive integer up to *limit*, or ``None``. A bool is not an id."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 < value <= limit else None


def full_name_of(value: Any) -> str | None:
    """``owner/repo`` with legal names, or ``None``."""
    if not isinstance(value, str) or not _FULL_NAME_RE.match(value):
        return None
    return value if github_sync.split_repo(value) else None


def _clean(value: Any) -> str:
    """Text that Postgres can hold: no NUL and no lone surrogate."""
    if not isinstance(value, str):
        return ""
    return value.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")


def parse_issue(raw: Any) -> Issue | None:
    """The issue of a payload or of a list item, or ``None``.

    A pull request is ``None``: GitHub gives it a ``pull_request`` key. So is
    an object with no number, state or time."""
    if not isinstance(raw, dict) or "pull_request" in raw:
        return None
    number = positive_id(raw.get("number"), _MAX_NUMBER)
    state = raw.get("state")
    updated = stamp(raw.get("updated_at"))
    created = stamp(raw.get("created_at"))
    if number is None or state not in ("open", "closed") or updated is None or created is None:
        return None
    labels = raw.get("labels")
    names = frozenset(
        str(label.get("name") or "").strip().lower()
        for label in (labels if isinstance(labels, list) else [])
        if isinstance(label, dict)
    )
    return Issue(
        number=number,
        title=_clean(raw.get("title")).strip()[:TITLE_CLIP].rstrip(),
        body=_clean(raw.get("body"))[:BODY_CLIP] or None,
        state=state,
        labels=names,
        updated_at=updated,
        created_at=created,
    )


def text_hash(title: str | None, description: str | None) -> str:
    """SHA-256 of a title and a description. Postgres text cannot hold NUL."""
    return hashlib.sha256(f"{title or ''}\x00{description or ''}".encode()).hexdigest()


def _task_title(issue: Issue, full_name: str) -> str:
    return issue.title or f"GitHub issue {full_name}#{issue.number}"


def _issue_hash(issue: Issue) -> str:
    return text_hash(issue.title, issue.body)


def event_digest(action: str, issue: Issue) -> str:
    """One webhook event, so a second delivery of it is known."""
    parts = (action, issue.state, _issue_hash(issue), *sorted(issue.labels))
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()


def issue_url(full_name: str, number: int) -> str:
    """Built here, from checked parts. The URL of a payload is never used."""
    return f"{github_app.WEB_BASE}/{full_name}/issues/{int(number)}"


# ── The intake project ──────────────────────────────────────────────────────


def intake_refusal(project: Any) -> str | None:
    """Why *project* cannot take a GitHub issue, or ``None`` (§4.2)."""
    if project is None:
        return "missing"
    if getattr(project, "personal_owner", None):
        return "personal"
    if getattr(project, "archived_at", None) is not None:
        return "archived"
    if getattr(project, "sealed_at", None) is not None:
        return "sealed"
    try:
        assert_holds_tasks(project, then="Pick")
    except HTTPException:
        return "no_tasks"
    return None


#: Why a project cannot take an issue, or a link, in the words of the 422.
REFUSAL_WORDS: dict[str, str] = {
    "personal": "A personal project cannot take GitHub issues.",
    "archived": "That project is archived. Pick an active project.",
    "sealed": "That project is sealed. Pick another project.",
    "no_tasks": "That node holds no tasks. Pick a project inside it.",
}


async def open_project(db: Any, vis: Any, project_id: str, *, lock_share: bool = True) -> Any:
    """The project that the caller named, or 404. Never 403 (R5)."""
    try:
        uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found") from None
    return await load_visible_project(db, vis, project_id, lock_share=lock_share)


#: FOR SHARE, as ``core.load_visible_project(lock_share=True)``: a move of the
#: node waits until the task is in.
_PROJECT_SQL = (
    "SELECT * FROM pm_projects WHERE id = CAST(:p AS uuid) "
    "AND organization_id = CAST(:o AS uuid) FOR SHARE"
)

_BUG_TYPE_SQL = (
    "SELECT id FROM pm_task_types "
    "WHERE organization_id = CAST(:o AS uuid) AND lower(btrim(name)) = :name "
    f"AND {vocabulary_scope()} "
    "ORDER BY (project_id IS NULL), id LIMIT 1"
)


async def _load_project(db: Any, org: str, project_id: Any) -> Any:
    if project_id is None:
        return None
    return (await db.execute(
        text(_PROJECT_SQL), {"o": org, "p": str(project_id)},
    )).fetchone()


async def _type_for(db: Any, org: str, root_id: str, issue: Issue) -> str | None:
    """§4.2 "Type": the Bug type of the project when one exists, else none. A
    feature label gives no type."""
    if issue.labels & FEATURE_LABELS:
        return None
    row = (await db.execute(
        text(_BUG_TYPE_SQL), {"o": org, "root": root_id, "name": BUG_TYPE},
    )).fetchone()
    return str(row.id) if row else None


# ── SQL of the two tables ───────────────────────────────────────────────────

_REPO_LOCK_SQL = (
    "SELECT * FROM pm_github_repos WHERE organization_id = CAST(:o AS uuid) "
    "AND repo_id = :r AND installation_id = :i AND issues_enabled FOR UPDATE"
)

_ISSUE_PEEK_SQL = (
    "SELECT task_id FROM pm_github_issues WHERE organization_id = CAST(:o AS uuid) "
    "AND repo_id = :r AND issue_number = :n"
)

_ISSUE_LOCK_SQL = (
    "SELECT * FROM pm_github_issues WHERE organization_id = CAST(:o AS uuid) "
    "AND repo_id = :r AND issue_number = :n FOR UPDATE"
)

_CAP_SQL = (
    "SELECT count(*) FROM pm_github_issues WHERE organization_id = CAST(:o AS uuid) "
    "AND repo_id = :r AND created_at > now() - interval '24 hours'"
)

_CLAIM_SQL = (
    "INSERT INTO pm_github_issues (organization_id, repo_id, issue_number, "
    "issue_updated_at, state, seen_hash, written_hash, seen_events) "
    "VALUES (CAST(:o AS uuid), :r, :n, :updated, :state, :seen, :seen, "
    "CAST(:marks AS text[])) "
    "ON CONFLICT (organization_id, repo_id, issue_number) DO NOTHING "
    "RETURNING issue_number"
)

_CLAIMED_SQL = (
    "UPDATE pm_github_issues SET task_id = CAST(:task AS uuid), written_hash = :written, "
    "written_type_id = CAST(:type AS uuid) "
    "WHERE organization_id = CAST(:o AS uuid) AND repo_id = :r AND issue_number = :n"
)

_ADVANCE_SQL = (
    "UPDATE pm_github_issues SET issue_updated_at = :updated, state = :state, "
    "seen_hash = :seen, written_hash = :written, "
    "written_type_id = CAST(:type AS uuid), seen_events = CAST(:marks AS text[]), "
    "reopened_at = CAST(:reopened AS timestamptz), updated_at = now() "
    "WHERE organization_id = CAST(:o AS uuid) AND repo_id = :r AND issue_number = :n"
)

#: The task row ALONE. A lock over a join with the status would re-check the
#: join after a wait, and a status move that committed during it would then
#: read as a deleted task.
_TASK_SQL = (
    "SELECT * FROM pm_tasks WHERE id = CAST(:task AS uuid) "
    "AND organization_id = CAST(:o AS uuid) FOR UPDATE"
)

_CATEGORY_SQL = (
    "SELECT category FROM pm_task_statuses WHERE id = CAST(:status AS uuid) "
    "AND organization_id = CAST(:o AS uuid)"
)

_NAME_SQL = (
    "UPDATE pm_github_repos SET full_name = :name, updated_at = now() "
    "WHERE organization_id = CAST(:o AS uuid) AND repo_id = :r "
    "AND full_name IS DISTINCT FROM :name"
)


# ── The apply ───────────────────────────────────────────────────────────────


@dataclass
class IssueOutcome(MergeOutcome):
    """What one apply did, and the events to emit after the commit.

    ``word`` is one of ``created``, ``updated``, ``unchanged``, ``stale``,
    ``replay``, ``tombstone``, ``closed_project``, ``skipped``, ``off``,
    ``capped`` and ``no_intake``."""

    word: str = "skipped"

    @property
    def deferred(self) -> bool:
        """True when a later try can still make the task, so the reconcile
        must read the issue again."""
        return self.word in ("capped", "no_intake")


def _may_create(action: str | None, issue: Issue, enabled_at: datetime) -> bool:
    """Which issue with no row becomes a task.

    A webhook creates on ``opened`` only, so an edit of an old issue makes
    nothing. A list read creates for an issue that GitHub made after the opt-in
    time (§4.2 "The reconcile")."""
    if issue.state != "open":
        return False
    if action is None:
        return issue.created_at > enabled_at
    return action == "opened"


async def apply_issue(
    db: Any, org: str, *, installation_id: int, repo_id: int, issue: Issue,
    action: str | None = None, full_name: str | None = None,
) -> IssueOutcome:
    """THE write path of one GitHub issue, for the webhook and the reconcile.

    *db* is a session bound to *org*. *action* is the webhook's ``action``, and
    ``None`` for a list read. *full_name* is the name that a webhook sends. The
    caller commits, then calls :meth:`IssueOutcome.emit_all`."""
    repo = (await db.execute(text(_REPO_LOCK_SQL), {
        "o": org, "r": repo_id, "i": installation_id,
    })).fetchone()
    if repo is None:
        return IssueOutcome(org=org, word="off")
    name = full_name_of(full_name) or str(repo.full_name)
    key = {"o": org, "r": repo_id, "n": issue.number}
    token = ACTOR_VIA.set(VIA)
    try:
        peek = (await db.execute(text(_ISSUE_PEEK_SQL), key)).fetchone()
        if peek is None:
            if not _may_create(action, issue, repo.enabled_at):
                return IssueOutcome(org=org, word="skipped")
            outcome = await _create(db, org, repo, name, issue, action, key)
            if outcome is not None:
                return outcome
            # Another writer holds the claim. Its row is the truth now.
            peek = (await db.execute(text(_ISSUE_PEEK_SQL), key)).fetchone()
            if peek is None:
                return IssueOutcome(org=org, word="skipped")
        return await _update(db, org, repo, name, issue, action, key, peek.task_id)
    finally:
        ACTOR_VIA.reset(token)


async def _create(
    db: Any, org: str, repo: Any, full_name: str, issue: Issue,
    action: str | None, key: dict[str, Any],
) -> IssueOutcome | None:
    """One new task, or ``None`` when another writer claimed the issue first.

    Every refusal comes BEFORE the claim, so a refused issue leaves no row."""
    # Only the intake project takes an issue (§4.2.1). A deleted intake project
    # never moves the issues to the linked one, so a link cannot steer them.
    project = await _load_project(db, org, repo.intake_project_id)
    refusal = intake_refusal(project)
    if refusal is not None:
        _log.info("github.issues.intake_skipped", reason=refusal, repo_id=key["r"],
                  number=issue.number)
        return IssueOutcome(org=org, word="no_intake")
    made = int((await db.execute(text(_CAP_SQL), {"o": org, "r": key["r"]})).scalar() or 0)
    if made >= DAILY_CAP:
        _log.info("github.issues.capped", repo_id=key["r"], number=issue.number)
        return IssueOutcome(org=org, word="capped")
    marks = [event_digest(action, issue)] if action else []
    claimed = (await db.execute(text(_CLAIM_SQL), {
        **key, "updated": issue.updated_at, "state": issue.state,
        "seen": _issue_hash(issue), "marks": marks,
    })).fetchone()
    if claimed is None:
        return None
    root = await root_project_id(db, str(project.id))
    type_id = await _type_for(db, org, root, issue)
    title = _task_title(issue, full_name)
    task, _wrapper = await capture_task_in(
        db, target=project, org=org, title=title, description=issue.body,
        created_by=ACTOR, source=SOURCE,
        source_ref=f"{full_name.lower()}#{issue.number}", type_id=type_id,
    )
    await db.execute(text(_CLAIMED_SQL), {
        **key, "task": str(task.id),
        "written": text_hash(task.title, task.description), "type": type_id,
    })
    await db.execute(text(_NAME_SQL), {"o": org, "r": key["r"], "name": full_name})
    _log.info("github.issues.created", repo_id=key["r"], number=issue.number,
              task_id=str(task.id))
    # No title: an outsider writes it, and a published workflow reads this
    # event as its trigger data.
    return IssueOutcome(org=org, word="created", events=[("pm.intake.captured", {
        "task_id": str(task.id), "project_id": str(project.id), "source": SOURCE,
    })])


async def _note(db: Any, task_id: str, words: str, full_name: str, number: int) -> None:
    """One system line: fixed words and the link. No issue text."""
    await record_activity(
        db, activity_type="system", created_by=ACTOR, task_id=task_id,
        body=f"{words}: {issue_url(full_name, number)}",
        meta={"via": VIA, "github": {"repo": full_name, "number": number}},
        automation=True,
    )


async def _update(
    db: Any, org: str, repo: Any, full_name: str, issue: Issue,
    action: str | None, key: dict[str, Any], task_id: Any,
) -> IssueOutcome:
    """The table of §4.2 for an issue that has a row."""
    task = None
    if task_id is not None:
        task = (await db.execute(
            text(_TASK_SQL), {"o": org, "task": str(task_id)},
        )).fetchone()
    row = (await db.execute(text(_ISSUE_LOCK_SQL), key)).fetchone()
    if row is None:
        return IssueOutcome(org=org, word="skipped")
    if row.task_id is None or task is None:
        return IssueOutcome(org=org, word="tombstone")
    if issue.updated_at < row.issue_updated_at:
        return IssueOutcome(org=org, word="stale")
    same_stamp = issue.updated_at == row.issue_updated_at
    marks = list(row.seen_events or []) if same_stamp else []
    if action is not None:
        digest = event_digest(action, issue)
        if digest in marks:
            return IssueOutcome(org=org, word="replay")
        marks = [*marks, digest][-MAX_EVENT_MARKS:]
    await db.execute(text(_NAME_SQL), {"o": org, "r": key["r"], "name": full_name})

    seen = _issue_hash(issue)
    marked = _Marks(
        written=str(row.written_hash),
        written_type=str(row.written_type_id) if row.written_type_id else None,
        reopened_at=row.reopened_at,
    )
    outcome = IssueOutcome(org=org, word="unchanged")
    task_id = str(task.id)
    project = await _load_project(db, org, task.project_id)
    after = task
    # ARC-2b and D63: no write into an archived or a sealed project.
    if (project is None or project.archived_at is not None
            or getattr(project, "sealed_at", None) is not None):
        outcome.word = "closed_project"
    else:
        category = str((await db.execute(
            text(_CATEGORY_SQL), {"o": org, "status": str(task.status_id)},
        )).scalar() or "")
        after = await _apply_text(
            db, org, task, full_name, issue, marked, outcome,
            category=category, changed=seen != str(row.seen_hash))
        # The state. A close notes once. A reopen moves a done task.
        reopened = issue.state == "open" and (
            row.state == "closed"
            or (action == "reopened" and row.reopened_at != issue.updated_at))
        if issue.state == "closed" and row.state != "closed":
            await _note(db, task_id, "The GitHub issue was closed", full_name, issue.number)
            outcome.word = "updated"
        elif reopened:
            marked.reopened_at = issue.updated_at
            moved = await _reopen(
                db, after, category, full_name, issue.number, outcome)
            after = moved if moved is not None else after
            outcome.word = "updated"
    await db.execute(text(_ADVANCE_SQL), {
        **key, "updated": issue.updated_at, "state": issue.state, "seen": seen,
        "written": marked.written, "type": marked.written_type, "marks": marks,
        "reopened": marked.reopened_at,
    })
    if after is not task:
        # SF-1. Given `before`, nothing happens unless a watched field changed.
        await enqueue_embed(db, task_id, org, row=after, before=task)
    return outcome


@dataclass
class _Marks:
    """What the row remembers of Metorite's own writes."""

    written: str
    written_type: str | None
    reopened_at: datetime | None


async def _apply_text(
    db: Any, org: str, task: Any, full_name: str, issue: Issue, marked: _Marks,
    outcome: IssueOutcome, *, category: str, changed: bool,
) -> Any:
    """The text and the type of §4.2. Answers the task row after the write.

    Both write only while the task is in triage and holds what Metorite wrote
    last. A changed text that cannot be written is one note."""
    task_id = str(task.id)
    in_triage = category == TRIAGE_CATEGORY and task.archived_at is None
    values: dict[str, Any] = {}
    if changed:
        if in_triage and text_hash(task.title, task.description) == marked.written:
            values["title"] = _task_title(issue, full_name)
            values["description"] = issue.body
        else:
            await _note(db, task_id, "The GitHub issue changed", full_name, issue.number)
            outcome.word = "updated"
    if in_triage:
        wanted = await _type_for(db, org, str(task.root_project_id), issue)
        held = str(task.type_id) if task.type_id else None
        if held == marked.written_type and wanted != held:
            values["type_id"] = wanted
            marked.written_type = wanted
    if not values:
        return task
    after = await update_row(db, "pm_tasks", task_id, values)
    if "title" in values:
        marked.written = text_hash(after.title, after.description)
    outcome.word = "updated"
    return after


async def _reopen(
    db: Any, task: Any, category: str, full_name: str, number: int,
    outcome: IssueOutcome,
) -> Any:
    """Move a done task to the default open status, and answer its row. Any
    other task gets a note, and the answer is ``None``."""
    task_id = str(task.id)
    lane = None
    if category == COMPLETED_CATEGORY and task.archived_at is None:
        try:
            lane = await load_default_status(
                db, await status_owner_id(db, str(task.project_id)))
        except HTTPException:
            _log.warning("github.issues.no_open_lane", task_id=task_id)
    if lane is None:
        await _note(db, task_id, "The GitHub issue was reopened", full_name, number)
        return None
    moved = await apply_status_transition(
        db, task, str(lane.id), created_by=ACTOR, automation=True,
    )
    await record_activity(
        db, activity_type="system", created_by=ACTOR, task_id=task_id,
        body=(f"GitHub moved this to {moved['to'].name} because the issue was "
              f"reopened: {issue_url(full_name, number)}"),
        meta={"via": VIA, "github": {"repo": full_name, "number": number}},
        automation=True,
    )
    outcome.moved.append(task_id)
    outcome.events.append(("pm.task.updated", {"task_id": task_id}))
    outcome.events.append(("pm.task.status_changed", {
        "task_id": task_id, "from": moved["from"].name, "to": moved["to"].name,
        "to_category": moved["to"].category,
    }))
    return moved["row"]


# ── The GitHub reads ────────────────────────────────────────────────────────


def _checked(answer: github_app.Answer) -> github_app.Answer:
    if answer.rate_limited():
        raise github_sync.RateLimited
    return answer


async def list_installation_repositories(installation_id: int) -> dict[int, dict[str, Any]]:
    """The repositories of one installation, by repo id. No session is open
    here. Raises ``RateLimited``, ``GitHubCallFailed`` or
    ``GitHubAppNotConfigured``."""
    found: dict[int, dict[str, Any]] = {}
    for page in range(1, MAX_REPO_PAGES + 1):
        answer = _checked(await github_app.installation_call(
            installation_id, "GET",
            f"/installation/repositories?per_page=100&page={page}"))
        if not answer.ok or not isinstance(answer.body, dict):
            raise github_app.GitHubCallFailed(f"status_{answer.status}")
        items = answer.body.get("repositories")
        if not isinstance(items, list):
            raise github_app.GitHubCallFailed("bad_answer")
        for item in items:
            if not isinstance(item, dict):
                continue
            repo_id = positive_id(item.get("id"))
            name = full_name_of(item.get("full_name"))
            if repo_id is not None and name is not None:
                found[repo_id] = {"repo_id": repo_id, "full_name": name,
                                  "private": bool(item.get("private"))}
        if len(items) < 100:
            break
    return found


async def _list_issues(
    installation_id: int, repo: tuple[str, str], since: datetime, page: int, size: int,
) -> list[Any]:
    """The issues that changed at or after *since*, the oldest change first.
    GitHub's ``since`` includes the instant, and a pull request comes too."""
    when = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    answer = _checked(await github_app.installation_call(
        installation_id, "GET",
        f"/repos/{repo[0]}/{repo[1]}/issues?state=all&sort=updated&direction=asc"
        f"&since={when}&per_page={int(size)}&page={int(page)}"))
    if not answer.ok or not isinstance(answer.body, list):
        raise github_app.GitHubCallFailed(f"status_{answer.status}")
    return answer.body


# ── The reconcile (§4.2) ────────────────────────────────────────────────────

_ENABLED_SQL = (
    "SELECT repo_id, full_name, enabled_at, cursor_at FROM pm_github_repos "
    "WHERE organization_id = CAST(:o AS uuid) AND installation_id = :i "
    "AND issues_enabled ORDER BY cursor_at NULLS FIRST, repo_id"
)

#: Forward only, and only for the opt-in that the read belongs to.
_CURSOR_SQL = (
    "UPDATE pm_github_repos SET cursor_at = :cursor, updated_at = now() "
    "WHERE organization_id = CAST(:o AS uuid) AND repo_id = :r "
    "AND issues_enabled AND enabled_at = :enabled "
    "AND (cursor_at IS NULL OR cursor_at < :cursor)"
)


@dataclass
class ReconcileResult:
    """What one org's issues pass did. A test reads it."""

    repos: int = 0
    reads: int = 0
    created: int = 0
    deferred: int = 0


async def reconcile_org(org: str, installation_id: int) -> ReconcileResult:
    """Read the changed issues of each opted-in repo of *org*, and apply them.

    With no opted-in repo it calls GitHub never. No session is open across a
    GitHub call. Raises ``RateLimited``, which ends the tick of the org."""
    result = ReconcileResult()
    token = bind_tenant(org)
    try:
        async with tenant_session(org) as db:
            repos = list((await db.execute(
                text(_ENABLED_SQL), {"o": org, "i": installation_id},
            )).fetchall())
        if not repos:
            return result
        # The list holds the current name of each repo. So a rename is
        # followed, and a name that another repo now holds is never read.
        listed = await list_installation_repositories(installation_id)
        for repo in repos:
            live = listed.get(int(repo.repo_id))
            if live is None:
                _log.info("github.issues.repo_not_listed", repo_id=int(repo.repo_id))
                continue
            if live["full_name"] != repo.full_name:
                async with tenant_session(org) as db:
                    await db.execute(text(_NAME_SQL), {
                        "o": org, "r": int(repo.repo_id), "name": live["full_name"]})
            result.repos += 1
            try:
                await _reconcile_repo(org, installation_id, repo, live["full_name"], result)
            except github_app.GitHubCallFailed as exc:
                _log.info("github.issues.read_failed", code=exc.code,
                          repo_id=int(repo.repo_id))
                if exc.code == "installation_gone":
                    break
    finally:
        release_tenant(token)
    return result


async def _reconcile_repo(
    org: str, installation_id: int, repo: Any, full_name: str, result: ReconcileResult,
) -> None:
    """One repo. The cursor passes processed items only: the first deferred or
    failed item holds it, so the next tick reads that item again."""
    names = github_sync.split_repo(full_name)
    if names is None:
        return
    start = repo.cursor_at or repo.enabled_at
    since, done, held = start, start, False
    page, size_at = 1, 0
    try:
        for _ in range(MAX_ISSUE_READS):
            size = PAGE_SIZES[size_at]
            result.reads += 1
            try:
                items = await _list_issues(installation_id, names, since, page, size)
            except github_app.GitHubCallFailed as exc:
                if exc.code == "too_large" and size_at + 1 < len(PAGE_SIZES):
                    size_at, page = size_at + 1, 1
                    continue
                raise
            last = None
            for raw in items:
                changed = stamp(raw.get("updated_at")) if isinstance(raw, dict) else None
                last = changed or last
                issue = parse_issue(raw)
                if issue is not None:
                    try:
                        async with tenant_session(org) as db:
                            outcome = await apply_issue(
                                db, org, installation_id=installation_id,
                                repo_id=int(repo.repo_id), issue=issue)
                    except Exception as exc:  # one issue must not hide the others
                        _log.warning("github.issues.apply_failed", number=issue.number,
                                     repo_id=int(repo.repo_id), error=type(exc).__name__)
                        held = True
                        continue
                    if outcome.word == "off":
                        return
                    result.created += outcome.word == "created"
                    await outcome.emit_all()
                    if outcome.deferred:
                        result.deferred += 1
                        held = True
                if not held and changed is not None:
                    done = max(done, changed)
            if len(items) < size:
                break
            # Move `since` forward and start at page 1, so an issue that
            # changes during the read cannot shift another one past a page.
            # A whole page of one second takes the next page.
            if last is not None and last > since.replace(microsecond=0):
                since, page = last, 1
            else:
                page += 1
    finally:
        if done > start:
            async with tenant_session(org) as db:
                await db.execute(text(_CURSOR_SQL), {
                    "o": org, "r": int(repo.repo_id), "cursor": done,
                    "enabled": repo.enabled_at,
                })


# ── The opt-in (the routes of connect.py) ───────────────────────────────────

_REPOS_SQL = "SELECT * FROM pm_github_repos WHERE organization_id = CAST(:o AS uuid)"

_REPO_FOR_WRITE_SQL = _REPOS_SQL + " AND repo_id = :r FOR UPDATE"

#: The row names another installation than the write does.
_MOVED = "pm_github_repos.installation_id <> EXCLUDED.installation_id"

#: A turn from off to on, or a new installation, starts a new opt-in: a new
#: time, a new admin and a new cursor.
_NEW_OPT_IN = (
    "EXCLUDED.issues_enabled AND (NOT pm_github_repos.issues_enabled "
    f"OR {_MOVED})"
)

_UPSERT_SQL = (
    "INSERT INTO pm_github_repos (organization_id, repo_id, installation_id, full_name, "
    "issues_enabled, enabled_at, enabled_by, intake_project_id) "
    "VALUES (CAST(:o AS uuid), :r, :i, :name, CAST(:on AS boolean), "
    "CASE WHEN CAST(:on AS boolean) THEN now() END, "
    "CASE WHEN CAST(:on AS boolean) THEN CAST(:by AS text) END, CAST(:p AS uuid)) "
    "ON CONFLICT (organization_id, repo_id) DO UPDATE SET "
    "installation_id = EXCLUDED.installation_id, full_name = EXCLUDED.full_name, "
    "issues_enabled = EXCLUDED.issues_enabled, "
    f"enabled_at = CASE WHEN {_NEW_OPT_IN} THEN now() ELSE pm_github_repos.enabled_at END, "
    f"enabled_by = CASE WHEN {_NEW_OPT_IN} THEN EXCLUDED.enabled_by "
    "  ELSE pm_github_repos.enabled_by END, "
    f"cursor_at = CASE WHEN {_NEW_OPT_IN} THEN NULL ELSE pm_github_repos.cursor_at END, "
    # §4.2.1: a link of an old installation is no link, so it does not come back.
    f"linked_project_id = CASE WHEN {_MOVED} THEN NULL "
    "  ELSE pm_github_repos.linked_project_id END, "
    "intake_project_id = EXCLUDED.intake_project_id, updated_at = now() "
    "RETURNING *"
)


async def stored_repos(db: Any, org: str) -> dict[int, Any]:
    """The stored settings of *org*, by repo id."""
    rows = (await db.execute(text(_REPOS_SQL), {"o": org})).fetchall()
    return {int(r.repo_id): r for r in rows}


async def stored_repo_for_write(db: Any, org: str, repo_id: int) -> Any:
    """One stored repo, locked until the write commits, or ``None``."""
    return (await db.execute(
        text(_REPO_FOR_WRITE_SQL), {"o": org, "r": repo_id},
    )).fetchone()


async def save_repo(
    db: Any, org: str, *, repo_id: int, installation_id: int, full_name: str,
    issues_enabled: bool, intake_project_id: str | None, member: str,
) -> Any:
    """Write the opt-in of one repo. The caller has checked the repo, the
    project and the permission."""
    return (await db.execute(text(_UPSERT_SQL), {
        "o": org, "r": repo_id, "i": installation_id, "name": full_name,
        "on": issues_enabled, "by": member, "p": intake_project_id,
    })).fetchone()


_TICKET_PROJECTS_SQL = (
    "WITH RECURSIVE up AS ("
    "  SELECT id AS leaf, id, parent_project_id, 0 AS depth FROM pm_projects "
    "   WHERE organization_id = CAST(:vis_org AS uuid) AND id = ANY(CAST(:ids AS uuid[])) "
    "  UNION ALL "
    "  SELECT up.leaf, p.id, p.parent_project_id, up.depth + 1 FROM pm_projects p "
    "    JOIN up ON p.id = up.parent_project_id "
    "   WHERE p.organization_id = CAST(:vis_org AS uuid) AND up.depth < 64"
    ") "
    "SELECT up.leaf FROM up WHERE up.parent_project_id IS NULL AND EXISTS ("
    "  SELECT 1 FROM pm_task_types y WHERE y.organization_id = CAST(:vis_org AS uuid) "
    "  AND lower(btrim(y.name)) = :ticket "
    "  AND (y.project_id = up.id OR y.project_id IS NULL))"
)


async def open_projects(db: Any, vis: Any) -> list[Any]:
    """The projects that the caller can open. An archived one is in too."""
    rows: Sequence[Any] = (await db.execute(
        text(
            "SELECT * FROM pm_projects WHERE organization_id = CAST(:vis_org AS uuid) "
            f"AND {vis.project_clause()} ORDER BY lower(name), id"
        ),
        vis.params,
    )).fetchall()
    return list(rows)


async def with_ticket_type(db: Any, vis: Any, projects: Iterable[Any]) -> list[str]:
    """The ids of *projects* that have a Ticket type (``ticket_queues.md``
    §3.1): the type of their root, or an org-wide one. The order is kept."""
    ids = [str(p.id) for p in projects]
    if not ids:
        return []
    rows = (await db.execute(text(_TICKET_PROJECTS_SQL), {
        "vis_org": vis.organization_id, "ids": ids, "ticket": TICKET_TYPE,
    })).fetchall()
    have = {str(r.leaf) for r in rows}
    return [i for i in ids if i in have][:MAX_SUGGESTIONS]


# ── A project and its repository (§4.2.1) ───────────────────────────────────

#: The unique index of migration 560: one project links to one repo at most.
LINK_INDEX = "pm_github_repos_linked_project_idx"

_PROJECT_LINK_SQL = (
    "SELECT * FROM pm_github_repos WHERE organization_id = CAST(:o AS uuid) "
    "AND linked_project_id = CAST(:p AS uuid) AND installation_id = :i"
)

#: A link of this project on a row of another installation. It is no link, and
#: the unique index must not let it block the new one.
_DROP_OLD_LINK_SQL = (
    "UPDATE pm_github_repos SET linked_project_id = NULL, updated_at = now() "
    "WHERE organization_id = CAST(:o AS uuid) "
    "AND linked_project_id = CAST(:p AS uuid) AND installation_id <> :i"
)

#: The link of one repo. It writes the link when the repo has none, has this
#: one, or has one of another installation. Zero rows means that the repo has
#: another link. It never turns issues on: a new row is off, and a row of
#: another installation loses its opt-in. A row with no intake project takes
#: the linked one only when its issues are off after this write. With the issues
#: on, only the opt-in picks the place of the issue text, so a link never does.
_LINK_SQL = (
    "INSERT INTO pm_github_repos (organization_id, repo_id, installation_id, full_name, "
    "linked_project_id, intake_project_id) "
    "VALUES (CAST(:o AS uuid), :r, :i, :name, CAST(:p AS uuid), CAST(:p AS uuid)) "
    "ON CONFLICT (organization_id, repo_id) DO UPDATE SET "
    "installation_id = EXCLUDED.installation_id, full_name = EXCLUDED.full_name, "
    "linked_project_id = EXCLUDED.linked_project_id, "
    "intake_project_id = COALESCE(pm_github_repos.intake_project_id, "
    f"  CASE WHEN pm_github_repos.issues_enabled AND NOT ({_MOVED}) THEN NULL "
    "  ELSE EXCLUDED.intake_project_id END), "
    f"issues_enabled = pm_github_repos.issues_enabled AND NOT ({_MOVED}), "
    f"enabled_at = CASE WHEN {_MOVED} THEN NULL ELSE pm_github_repos.enabled_at END, "
    f"enabled_by = CASE WHEN {_MOVED} THEN NULL ELSE pm_github_repos.enabled_by END, "
    f"cursor_at = CASE WHEN {_MOVED} THEN NULL ELSE pm_github_repos.cursor_at END, "
    "updated_at = now() "
    "WHERE pm_github_repos.linked_project_id IS NULL "
    "OR pm_github_repos.linked_project_id = EXCLUDED.linked_project_id "
    f"OR {_MOVED} "
    "RETURNING *"
)

#: The unlink of one project, on a row of any installation.
_UNLINK_SQL = (
    "UPDATE pm_github_repos SET linked_project_id = NULL, updated_at = now() "
    "WHERE organization_id = CAST(:o AS uuid) AND linked_project_id = CAST(:p AS uuid) "
    "RETURNING repo_id, full_name"
)

_DEFAULT_PROJECT_SQL = (
    "SELECT p.* FROM pm_github_issues i "
    "JOIN pm_github_repos r ON r.organization_id = i.organization_id "
    "  AND r.repo_id = i.repo_id "
    "JOIN pm_projects p ON p.id = r.linked_project_id "
    "  AND p.organization_id = i.organization_id "
    "WHERE i.organization_id = CAST(:o AS uuid) AND i.task_id = CAST(:task AS uuid) "
    "AND r.installation_id = :i"
)

#: §4.2.1 "The Issues filter", over the task alias ``t``: the tasks that came
#: from the linked repo of one project. A project with no link matches none.
ISSUE_FILTER_SQL = (
    "EXISTS (SELECT 1 FROM pm_github_issues gi "
    "JOIN pm_github_repos gr ON gr.organization_id = gi.organization_id "
    "  AND gr.repo_id = gi.repo_id "
    "WHERE gi.task_id = t.id AND gi.organization_id = CAST(:gh_org AS uuid) "
    "AND gr.linked_project_id = CAST(:gh_project AS uuid) "
    "AND gr.installation_id = :gh_installation)"
)


#: SF-7 and SF-7b. The admin who turned on the repo of a GitHub task, while
#: the repo is on.
_PAYER_SQL = (
    "SELECT r.enabled_by FROM pm_github_issues i "
    "JOIN pm_github_repos r ON r.organization_id = i.organization_id "
    " AND r.repo_id = i.repo_id "
    "WHERE i.organization_id = CAST(:o AS uuid) "
    "AND i.task_id = CAST(:task_id AS uuid) AND r.issues_enabled "
)
_PAYER_INSTALLATION = "AND r.installation_id = :i "
_PAYER_ORDER = "ORDER BY r.repo_id"


async def payer_admins(db: Any, org: str, task_id: str, *,
                       installation_id: int | None = None) -> list[str]:
    """The ``enabled_by`` admins of the repos of the GitHub issue of
    *task_id*, while the repo is on (SF-7, SF-7b). The ONE payer read of a
    GitHub task: the task-vector job and the triage job both call it.

    *installation_id* adds the kill switch: only a repo of that installation
    counts. The triage job passes :func:`current_installation`. The vector
    job passes none, so its rule does not change. A NULL admin gives no
    entry. The caller checks that the admin is an active member of *org*.
    *db* is a session bound to *org*."""
    sql = _PAYER_SQL
    params: dict[str, Any] = {"o": org, "task_id": task_id}
    if installation_id is not None:
        sql += _PAYER_INSTALLATION
        params["i"] = installation_id
    rows = (await db.execute(text(sql + _PAYER_ORDER), params)).fetchall()
    return [str(r.enabled_by) for r in rows if r.enabled_by]


async def current_installation(db: Any, org: str) -> int | None:
    """The installation id of the org's live ``app`` row, read in *db*.

    ``None`` with the App off, with the org off ``GITHUB_APP_ORGS``, or with no
    installation. ``connections/github.installation_of`` decides."""
    row = await connection_store.get(
        db, org, github_connection.PROVIDER, github_connection.OWNING_APP)
    return github_connection.installation_of(row)


async def project_link(db: Any, org: str, project_id: str, installation_id: int) -> Any:
    """The repo row that links *project_id* under this installation, or ``None``.
    The caller has checked that the member can open the project."""
    return (await db.execute(text(_PROJECT_LINK_SQL), {
        "o": org, "p": project_id, "i": installation_id,
    })).fetchone()


async def link_project(
    db: Any, org: str, *, project_id: str, repo_id: int, installation_id: int,
    full_name: str,
) -> Any:
    """Link one repo to one project, and answer the repo row.

    ``None`` means that the repo links to another project. A project that links
    to another repo raises ``IntegrityError`` on :data:`LINK_INDEX`. The caller
    locks the repo row, then the project, and checks the repo, the project and
    the permission."""
    params = {"o": org, "p": project_id, "i": installation_id}
    await db.execute(text(_DROP_OLD_LINK_SQL), params)
    return (await db.execute(text(_LINK_SQL), {
        **params, "r": repo_id, "name": full_name,
    })).fetchone()


async def unlink_project(db: Any, org: str, project_id: str) -> list[Any]:
    """Clear the link of one project. Each task and the intake project stay. It
    calls GitHub never."""
    return list((await db.execute(
        text(_UNLINK_SQL), {"o": org, "p": project_id},
    )).fetchall())


async def default_project_for_task(db: Any, org: str, task_id: str) -> str | None:
    """The DEFAULT place of the verdict for one task (§4.2.1).

    The linked project of the repo of the task's GitHub issue, when that project
    can still take a task. Else ``None``: also for a task with no issue. *db* is
    a session bound to *org*. The caller of the verdict (SF-3b) passes the
    answer as ``default_project_id``. The verdict shows it only to a member who
    can open the project (``align/verdict.settle``)."""
    installation = await current_installation(db, org)
    if installation is None:
        return None
    project = (await db.execute(text(_DEFAULT_PROJECT_SQL), {
        "o": org, "task": task_id, "i": installation,
    })).fetchone()
    return str(project.id) if intake_refusal(project) is None else None


async def issue_filter(
    db: Any, org: str, project_id: str,
) -> tuple[list[str], dict[str, Any]]:
    """The WHERE clause and the bind values of the Issues filter of one project.

    With no installation it matches no task. The caller keeps its visibility
    and triage clauses, so this only narrows."""
    installation = await current_installation(db, org)
    return [ISSUE_FILTER_SQL], {
        "gh_org": org, "gh_project": project_id, "gh_installation": installation or 0,
    }


__all__ = [
    "ACTOR",
    "BODY_CLIP",
    "DAILY_CAP",
    "ISSUE_ACTIONS",
    "ISSUE_FILTER_SQL",
    "LINK_INDEX",
    "REFUSAL_WORDS",
    "SOURCE",
    "TITLE_CLIP",
    "Issue",
    "IssueOutcome",
    "ReconcileResult",
    "apply_issue",
    "current_installation",
    "default_project_for_task",
    "full_name_of",
    "intake_refusal",
    "issue_filter",
    "issue_url",
    "link_project",
    "list_installation_repositories",
    "open_project",
    "open_projects",
    "parse_issue",
    "payer_admins",
    "positive_id",
    "project_link",
    "reconcile_org",
    "save_repo",
    "stored_repo_for_write",
    "stored_repos",
    "text_hash",
    "unlink_project",
    "with_ticket_type",
]
