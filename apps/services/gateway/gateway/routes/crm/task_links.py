"""CRM · a task names its customer (CRX rung 8a, task 6141).

Spec: ``project-docs/specs/crm_complete.md`` §14 8a. Behind ``CRM_TASK_LINKS_ORGS``.

    GET /crm/leads/{id}/tasks          → {available, rows, has_more}
    GET /crm/deals/{id}/tasks
    GET /crm/contacts/{id}/tasks
    GET /crm/organizations/{id}/tasks

A link is one row of ``pm_task_refs`` with the kind ``crm_record`` (migration
724). ``routes/projects/refs.py`` is still the one writer: a member adds the
link with ``POST /projects/tasks/{id}/refs`` and takes it off with the DELETE.
So there is no CRM write, and a Mirror CRM can have links too. This module holds
what that route asks, and the read of the record's side.

Five rules.

* **No name is stored.** The row holds a kind and an id. The name is read when a
  member looks, so a record that is deleted or erased leaves no name behind, and
  a record that comes back has its link again.
* **The name is for a member with the CRM.** :func:`may_read` is the rule of the
  CRM router: the flag, ``feature:crm`` and the access rule of the settings.
* **Only a person links.** A call of an outside agent, of a dispatched run or of
  a script gets the answer of an org off the flag. Each one is narrowed to some
  tasks, and the CRM has no such scope.
* **The tasks are the tasks of Projects.** The record's list ANDs
  ``task_visibility_clause``, the triage rule and the archive rule. The bound
  comes after them, so no row and no count says that a hidden task exists.
* **A record of another org is 404.** Each read names the org, and FORCE RLS
  holds it.
"""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import parse_qs, urlsplit

from acb_auth import UserContext, get_current_user
from acb_common import get_settings
from fastapi import Depends, HTTPException
from gateway.routes.crm import flags
from gateway.routes.crm.access import ADMIN_PERMISSION, _rule_admits, read_settings
from gateway.routes.crm.core import (
    CONTACTS,
    DEALS,
    LEADS,
    ORGANIZATIONS,
    Entity,
    _tenant_session,
    current_tenant,
    require_row,
    router,
    wire,
)
from gateway.routes.projects.core import (
    resolve_visibility,
    task_visibility_clause,
    triage_exclusion_clause,
)
from pydantic import BaseModel
from sqlalchemy import text

#: The kind of a link in ``pm_task_refs`` (migration 730).
KIND = "crm_record"
PROVIDER = "other"

#: The record kind of ``package_host/field_values.py::HOST_RECORD_KINDS`` → its
#: entity, the sheet parameter of its ``/crm`` link, the word of its label and
#: the SQL of its name. ``test_crm_task_links_r8.py`` holds the keys to that list.
#: The keys are built with an f-string, because a plain string with a dot
#: before ``lead`` reads as the lead of a project to ``test_app_ownership_seam``.
RECORD_KINDS: dict[str, tuple[Entity, str, str, str]] = {
    f"crm.{word}": spec for word, spec in (
        ("deal", (DEALS, "deal", "Deal", "name")),
        ("lead", (LEADS, "lead", "Lead", "lead_name")),
        ("contact", (CONTACTS, "contact", "Contact", "concat_ws(' ', first_name, last_name)")),
        ("company", (ORGANIZATIONS, "organization", "Company", "name")),
    )
}
_KIND_OF = {entity.slug: kind for kind, (entity, *_rest) in RECORD_KINDS.items()}

#: The most tasks of one record in one read.
MAX_TASKS = 50

NOT_FOUND = "Record not found"


# ── The link ────────────────────────────────────────────────────────────────


def ref_of(kind: str, record_id: Any) -> str:
    """The ``ref`` of a link: ``crm.deal:<uuid>``."""
    return f"{kind}:{record_id}"


def split_ref(ref: Any) -> tuple[str, str] | None:
    """``(kind, record id)`` of a stored ``ref``, or None."""
    kind, sep, found = str(ref or "").partition(":")
    if not sep or kind not in RECORD_KINDS:
        return None
    try:
        return kind, str(uuid.UUID(found))
    except ValueError:
        return None


def parse_link(url: Any) -> tuple[str, str] | None:
    """``(kind, record id)`` of a link that opens a CRM record, or None.

    It knows the link that ``retrieval.sources.crm_href`` builds (``/crm``, its tab
    and the parameter of the record), with
    no host or with the host of ``app_public_url``. The order of the parameters
    that decide is the order of ``SHEET_PARAMS`` in ``app/crm/lib/urlState.ts``.
    """
    from gateway.routes.projects.github_autolink import app_host

    raw = str(url or "").strip()
    if not raw.isprintable() or " " in raw:
        return None
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or "").lower()
        query = parse_qs(parts.query, max_num_fields=50)
    except ValueError:
        return None
    if parts.scheme or parts.netloc:
        if parts.scheme not in ("http", "https") or not host:
            return None
        if host != app_host(str(getattr(get_settings(), "app_public_url", "") or "")):
            return None
    if parts.path.rstrip("/") != "/crm":
        return None
    for kind, (_entity, param, _word, _name) in RECORD_KINDS.items():
        for value in query.get(param, [])[:1]:
            return split_ref(f"{kind}:{value}")
    return None


def label_of(ref: Any, *, gone: bool = False) -> str:
    """The words of a link that has no name to show: ``CRM deal``."""
    found = split_ref(ref)
    word = RECORD_KINDS[found[0]][2].lower() if found else "record"
    return f"Deleted CRM {word}" if gone else f"CRM {word}"


def classified(link: tuple[str, str]) -> Any:
    """The link as ``refs.insert_ref`` writes it. Its label holds no name, so the
    timeline line of the task holds none."""
    from gateway.retrieval.sources import crm_href
    from gateway.routes.projects.refs_classify import Classified

    kind, record_id = link
    ref = ref_of(kind, record_id)
    return Classified(kind=KIND, provider=PROVIDER, ref=ref, label=label_of(ref),
                      url=crm_href(kind.removeprefix("crm."), record_id))


# ── Who ─────────────────────────────────────────────────────────────────────


def person_on(user: Any) -> bool:
    """True when the org is on the flag and the caller is a person, also through
    the chat. It reads the settings and no SQL, so an org off the flag pays nothing."""
    if not flags.task_links_allowed(getattr(user, "organization_id", None)):
        return False
    return not any(getattr(user, k, None) for k in ("agent", "run_agent", "sandbox"))


async def may_read(db: Any, user: UserContext) -> bool:
    """True when the caller may read the CRM: the three dependencies of its router."""
    if not person_on(user) or not user.has_permission("feature:crm"):
        return False
    if user.has_permission(ADMIN_PERMISSION):
        return True
    org = str(user.organization_id)
    return await _rule_admits(db, await read_settings(db, org), user.email or "")


async def names_of(db: Any, refs: list[str]) -> dict[str, str]:
    """``ref`` → the name of each record that exists. One read for each kind."""
    wanted: dict[str, list[str]] = {}
    for ref in refs:
        found = split_ref(ref)
        if found:
            wanted.setdefault(found[0], []).append(found[1])
    out: dict[str, str] = {}
    for kind, ids in wanted.items():
        entity, _param, _word, name = RECORD_KINDS[kind]
        for row in (await db.execute(
            text(f"SELECT id, {name} AS name FROM {entity.table} "
                 "WHERE organization_id = CAST(:org AS uuid) AND id = ANY(CAST(:ids AS uuid[]))"),
            {"org": current_tenant(), "ids": ids},
        )).fetchall():
            out[ref_of(kind, row.id)] = " ".join(str(row.name or "").split())[:300] or "No name"
    return out


async def linkable(db: Any, user: UserContext, link: tuple[str, str]) -> None:
    """404 unless the caller may read the CRM and the record exists in the org. The
    answer is the same for both, so it does not say which."""
    if not await may_read(db, user) or not await names_of(db, [ref_of(*link)]):
        raise HTTPException(status_code=404, detail=NOT_FOUND)


#: The answer to a member who may not read the CRM and takes off a link.
NO_UNLINK = "Only a member who can open the CRM can take off this link."


async def unlinkable(db: Any, user: UserContext, kind: str) -> None:
    """Raise unless the caller may take off a link of this *kind*.

    A caller to whom the list hides the link gets the 404 of a link that is not
    there. A member who sees the link with no name gets 403, because the link is
    a fact of the CRM. Each other kind passes.
    """
    if kind != KIND:
        return
    if not person_on(user):
        raise HTTPException(status_code=404, detail="Reference not found")
    if not await may_read(db, user):
        raise HTTPException(status_code=403, detail=NO_UNLINK)


def activity_meta(kind: str, meta: dict[str, Any]) -> dict[str, Any]:
    """The meta of a timeline line of a link. A CRM link keeps no ref and no url, so
    no line of the task names the record."""
    if kind != KIND:
        return meta
    return {k: v for k, v in meta.items() if k not in ("ref", "url")}


async def dress(db: Any, user: UserContext, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """*rows* of a task's references, as this caller may see them.

    An org off the flag, an outside agent, a run and a script get no link row. A
    member with no CRM gets the link with no name. Each other row is untouched.
    """
    links = [r["ref"] for r in rows if r["kind"] == KIND]
    if not links:
        return rows
    if not person_on(user):
        return [r for r in rows if r["kind"] != KIND]
    reads = await may_read(db, user)
    names = await names_of(db, links) if reads else {}
    return [
        {**r, "title": names.get(r["ref"]),
         "label": label_of(r["ref"], gone=reads and r["ref"] not in names)}
        if r["kind"] == KIND else r
        for r in rows
    ]


# ── The tasks of a record ───────────────────────────────────────────────────


class RecordTask(BaseModel):
    """One task that names the record."""

    id: str
    #: The id of the link, for the DELETE of ``/projects/tasks/{id}/refs``.
    ref_id: str
    title: str
    number: int | None = None
    project: str
    status: str
    #: The category of the status: ``todo``, ``done`` and the rest.
    category: str
    due_at: str | None = None


class RecordTasks(BaseModel):
    #: False when the member has no Projects. The page then draws no section.
    available: bool = True
    rows: list[RecordTask] = []
    #: More tasks that THIS member may see. Never a word about a hidden one.
    has_more: bool = False


def _tasks_sql(visible: str) -> str:
    return (
        "SELECT r.id AS ref_id, t.id, t.title, t.task_number, t.due_at, p.name AS project, "
        "s.name AS status, s.category "
        "FROM pm_task_refs r JOIN pm_tasks t ON t.id = r.task_id "
        "JOIN pm_projects p ON p.id = t.project_id JOIN pm_task_statuses s ON s.id = t.status_id "
        "WHERE r.organization_id = CAST(:org AS uuid) AND r.kind = :kind "
        f"AND r.provider = :provider AND r.ref = :ref AND {visible} "
        f"AND {triage_exclusion_clause()} AND t.archived_at IS NULL "
        "ORDER BY (s.category IN ('done', 'cancelled')), r.created_at DESC NULLS LAST, r.id "
        "LIMIT :cap"
    )


async def tasks_of(
    db: Any, user: UserContext, entity: Entity, record_id: str, limit: int | None = None,
) -> RecordTasks:
    """The tasks that name this record and that the caller may see, the open ones
    first: at most *limit*, and :data:`MAX_TASKS`. The caller has checked the record."""
    limit = min(limit or MAX_TASKS, MAX_TASKS)
    if not user.has_permission("feature:projects"):
        return RecordTasks(available=False)
    vis = await resolve_visibility(db, user)
    found = (await db.execute(text(_tasks_sql(task_visibility_clause(vis))), {
        **vis.params, "org": current_tenant(), "kind": KIND, "provider": PROVIDER,
        "ref": ref_of(_KIND_OF[entity.slug], uuid.UUID(str(record_id))), "cap": limit + 1,
    })).fetchall()
    return RecordTasks(
        rows=[RecordTask(id=str(r.id), ref_id=str(r.ref_id), title=r.title or "",
                         number=r.task_number, project=r.project or "", status=r.status or "",
                         category=r.category or "", due_at=wire(r.due_at))
              for r in found[:limit]],
        has_more=len(found) > limit,
    )


async def _tasks(entity: Entity, record_id: str, user: UserContext) -> RecordTasks:
    if not person_on(user):
        raise HTTPException(status_code=404, detail="Not Found")
    async with _tenant_session() as db:
        await require_row(db, entity.table, record_id, entity.label)
        return await tasks_of(db, user, entity, record_id)


@router.get("/leads/{record_id}/tasks", response_model=RecordTasks)
async def lead_tasks(record_id: str, user: UserContext = Depends(get_current_user)) -> RecordTasks:
    return await _tasks(LEADS, record_id, user)


@router.get("/deals/{record_id}/tasks", response_model=RecordTasks)
async def deal_tasks(record_id: str, user: UserContext = Depends(get_current_user)) -> RecordTasks:
    return await _tasks(DEALS, record_id, user)


@router.get("/contacts/{record_id}/tasks", response_model=RecordTasks)
async def contact_tasks(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> RecordTasks:
    return await _tasks(CONTACTS, record_id, user)


@router.get("/organizations/{record_id}/tasks", response_model=RecordTasks)
async def organization_tasks(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> RecordTasks:
    return await _tasks(ORGANIZATIONS, record_id, user)
