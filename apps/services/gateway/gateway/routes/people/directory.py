"""People Center · the directory and the person page (WS-28b).

Spec: ``project-docs/specs/people_center_app.md`` §3.1, §3.2, §5.2.

Three reads. Every one of them answers the same two questions in the same
order — *may this caller reach the surface at all* (``feature:people``, on the
router) and *may they see the HR half* (``admin:members:read``, projected) —
and neither answer is computed here. Both are imported.
"""

from __future__ import annotations

import asyncio
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import name_match
from fastapi import Depends, HTTPException
from gateway.routes.people.absences import away_today
from gateway.routes.people.core import (  # noqa: F401 — re-exports
    MINUTES_PER_HOUR,
    STATUSES,
    _tenant_session,
    can_manage_people,
    can_read_hr_fields,
    compute_load,
    find_self_row,
    has_login,
    is_self,
    person_payload,
    router,
)
from gateway.routes.people.dashboard import _scope
from gateway.routes.tasks.people import _row_to_person
from pydantic import BaseModel
from sqlalchemy import text


class DirectoryResponse(BaseModel):
    rows: list[dict[str, Any]]
    total: int
    #: False when the HR half came back nulled. The UI needs this to say
    #: "restricted" rather than "none" — a blank skills strip meaning "you may
    #: not see this" and one meaning "nobody filled it in" are different facts,
    #: and a UI that cannot tell them apart will pick the wrong one (§3.1).
    hr_visible: bool
    #: True when the caller holds `admin:members:manage`. The third of this
    #: app's "say what the answer's shape is" flags, and the one the editor
    #: needs: §3.2 renders write controls **absent** rather than disabled, and
    #: the only alternative to being told is drawing the button and letting the
    #: click discover a 403 — which teaches people to hunt for permissions they
    #: may never get.
    can_manage: bool = False
    #: Which row in this list is the caller, if any (spec §4.1, D-PC-1). One id
    #: rather than a per-row flag: the answer is a property of the caller, and a
    #: flag repeated on every row is a fact that can be wrong on some of them.
    #: `None` means "no row carries your address" — which is exactly the state
    #: `/people/me` explains, so the directory links there rather than
    #: re-explaining it.
    self_person_id: str | None = None


class WorkResponse(BaseModel):
    rows: list[dict[str, Any]]
    total: int
    #: False when the caller does not hold `feature:projects`. Same distinction
    #: as `hr_visible`: "this surface is not yours" is not "they have no work".
    available: bool


def build_directory_filters(
    *,
    hr: bool,
    q: str = "",
    department: str | None = None,
    team: str | None = None,
    status: str | None = None,
    skill: str | None = None,
    has_capacity: bool = False,
) -> tuple[list[str], dict[str, Any]]:
    """The directory's WHERE clauses and binds — pure, so the rules are testable.

    Extracted from the route deliberately: the interesting decisions here are
    all *whether a clause is included at all*, and that is a question about
    permissions, not about rows. Proving it through a database fake would prove
    it about the fake.

    Three of them are the same rule wearing different hats — **an HR-derived
    filter is dropped entirely without `admin:members:read`**:

    - the ``q`` skills clause, because matching on a column that is then
      stripped from the response turns the search box into an oracle for the
      very field the projection exists to hide;
    - ``skill``, for the same reason, more directly;
    - ``has_capacity``, which is derived from the restricted capacity trio.

    Dropping them silently would be wrong on its own, which is why the response
    carries ``hr_visible``: the UI must be able to say the filter did not apply
    rather than present an unfiltered list as a filtered one.
    """
    clauses: list[str] = ["true"]
    params: dict[str, Any] = {}
    if (q or "").strip():
        match = "(name ILIKE :q OR role ILIKE :q OR title ILIKE :q OR department ILIKE :q"
        if hr:
            match += " OR EXISTS (SELECT 1 FROM unnest(skills) s WHERE s ILIKE :q)"
        clauses.append(match + ")")
        params["q"] = f"%{q.strip()}%"
    if department:
        clauses.append("lower(department) = :department")
        params["department"] = department.strip().lower()
    if team:
        clauses.append("lower(team) = :team")
        params["team"] = team.strip().lower()
    if status:
        clauses.append("status = :status")
        params["status"] = status
    if hr and skill:
        clauses.append("EXISTS (SELECT 1 FROM unnest(skills) s WHERE s ILIKE :skill)")
        params["skill"] = f"%{skill.strip()}%"
    if hr and has_capacity:
        clauses.append("COALESCE(available_hours_per_week, 0) > 0")
    return clauses, params


@router.get("/", response_model=DirectoryResponse)
async def list_directory(
    user: UserContext = Depends(get_current_user),
    q: str = "",
    department: str | None = None,
    team: str | None = None,
    status: str | None = None,
    skill: str | None = None,
    has_capacity: bool = False,
) -> DirectoryResponse:
    """The directory (§3.1).

    ``q`` matches name, title/role and department for everyone — and skills
    **only** for a caller who may see skills. Matching on a column that is then
    stripped from the response turns the search box into an oracle for the very
    field the projection exists to hide; ``/tasks/people`` already made that
    call and this repeats it deliberately rather than diverging.

    ``skill`` and ``has_capacity`` are HR-derived filters, so they are ignored
    outright without ``admin:members:read`` — for the same reason, and stated
    in the response via ``hr_visible`` so the UI does not silently show an
    unfiltered list as though the filter had applied.
    """
    hr = can_read_hr_fields(user)
    if status is not None and status not in STATUSES:
        raise HTTPException(
            status_code=422, detail=f"Unknown status. One of: {list(STATUSES)}.",
        )
    clauses, params = build_directory_filters(
        hr=hr, q=q, department=department, team=team, status=status,
        skill=skill, has_capacity=has_capacity,
    )

    async with _tenant_session() as db:
        rows = (await db.execute(
            text(
                "SELECT * FROM people WHERE " + " AND ".join(clauses)
                + " ORDER BY department NULLS LAST, name"
            ),
            params,
        )).fetchall()
        # The HR half follows the caller's GRANT here, not the self door: a
        # list is a cross-row read, and one row being yours cannot widen what
        # comes back about the other forty. The same reasoning keeps the three
        # HR filters dropped (§4.2) — a self door on one row must not license a
        # query that runs across every row.
        #
        # `include_private` is likewise left False for everybody. A list is
        # never the place for phone numbers; the person page and `/people/me`
        # are, and they decide it per row.
        people = [_row_to_person(r, include_hr=hr).model_dump() for r in rows]
        # WS-28k — who is away, in ONE query for the whole page rather than one
        # per row. Directory tier: "do not chase them this week" is the single
        # most useful thing on a directory row, and it is the same tier as the
        # working hours already there. The SPANS stay HR tier on the person
        # page; this is only the fact and its end date.
        away = await away_today(db, [str(r.id) for r in rows])
        for person, row in zip(people, rows, strict=True):
            person["away"] = away.get(str(row.id))
        # Resolved by its own query rather than scanned out of `rows`: "which
        # row is me" must not depend on whether my row survived the caller's
        # search filter.
        own = await find_self_row(db, user)
        mine = str(own.id) if own is not None else None
    return DirectoryResponse(rows=people, total=len(people), hr_visible=hr,
                             can_manage=can_manage_people(user),
                             self_person_id=mine)


#: The names that the near lookup of the company search reads (HRD-18b,
#: ``find_engine.md`` §4.3 and §6): the name and the preferred name of each
#: person of the directory, the newest first. The directory lists every
#: person, so the lookup does too. It names the bound tenant beside row level
#: security, so an unbound GUC matches no row.
NEAR_NAME_SQL = (
    "SELECT name, preferred_name FROM people "
    "WHERE organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) "
    "ORDER BY updated_at DESC NULLS LAST, id LIMIT :cap"
)


async def near_names(
    user: UserContext, words: list[str], k: int,
) -> dict[str, list[name_match.NearName]]:
    """The directory names near each of *words*, for the company search.

    No route: ``retrieval/sources.py`` calls it only for a member who holds
    ``feature:people``, the gate of this router. A name is no HR field, so
    the HR projection does not apply. ``acb_common.name_match`` scores the
    names in Python, off the event loop.
    """
    async with _tenant_session() as db:
        rows = (await db.execute(
            text(NEAR_NAME_SQL), {"cap": name_match.NEAR_VOCABULARY},
        )).fetchall()
    names = [str(n) for r in rows for n in (r.preferred_name, r.name) if n]
    return await asyncio.to_thread(
        name_match.near_lookup, words, names, k, deadline=name_match.scoring_deadline())


#: The bound tenant, beside row level security, so an unbound GUC matches no
#: row (as :data:`NEAR_NAME_SQL`).
_BOUND = "organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: The work address of each person: ``people.email``, a directory field. No
#: private field (``tasks.people.PRIVATE_FIELDS``) is read.
RELATED_ADDRESS_SQL = (
    "SELECT id, lower(btrim(email)) AS email FROM people "
    f"WHERE id = ANY(CAST(:ids AS uuid[])) AND {_BOUND} ORDER BY id"
)

#: The people of a set of ids, as the directory reads them: active people
#: only, the rule of ``open`` in ``knowledge_graph.md`` §6 (FIND-3 fix round,
#: P2-2). An alumni, an invited person and a row with no status never open.
OPEN_PEOPLE_SQL = (
    "SELECT * FROM people WHERE id = ANY(CAST(:ids AS uuid[])) "
    f"AND status = 'active' AND {_BOUND} ORDER BY name"
)


async def related_addresses(user: UserContext, ids: list[str]) -> list[tuple[str, str, str]]:
    """The work address of each person of *ids*, as the key ``address`` of
    the related step of the company search (FIND-3, ``find_engine.md`` §4.3).

    No route: ``retrieval/sources.py`` calls it for a member who holds
    ``feature:people``, with ids that it checked as UUIDs. An id and an
    address only.
    """
    async with _tenant_session() as db:
        rows = (await db.execute(text(RELATED_ADDRESS_SQL), {"ids": ids})).fetchall()
    out: list[tuple[str, str, str]] = []
    for row in rows:
        email = str(row.email or "")
        local, at, host = email.partition("@")
        if at and local and "." in host and "@" not in host and " " not in email:
            out.append((f"person:{row.id}", "address", f"address:{email}"))
    return out


async def open_people(user: UserContext, ids: list[str]) -> list[dict[str, Any]]:
    """The people of *ids* that the member can open, for the company search
    (FIND-3, ``knowledge_graph.md`` §6).

    Active people only, the rule of §6. The HR half follows the caller's
    grant, as in :func:`list_directory`, and no private field comes back.
    """
    hr = can_read_hr_fields(user)
    async with _tenant_session() as db:
        rows = (await db.execute(text(OPEN_PEOPLE_SQL), {"ids": ids})).fetchall()
    return [_row_to_person(r, include_hr=hr).model_dump() for r in rows]


@router.get("/facets")
async def list_facets(user: UserContext = Depends(get_current_user)) -> dict:
    """The filter vocabulary, derived from the rows rather than configured.

    A department list somebody has to maintain is a department list that goes
    stale the first time the org changes — the same call ``/projects/my/contexts``
    made for GTD contexts.
    """
    async with _tenant_session() as db:
        rows = (await db.execute(
            text(
                "SELECT department, team, count(*) AS total FROM people "
                "WHERE department IS NOT NULL GROUP BY department, team "
                "ORDER BY department, team"
            ),
        )).fetchall()
    departments: dict[str, int] = {}
    teams: list[dict[str, Any]] = []
    for row in rows:
        departments[row.department] = departments.get(row.department, 0) + int(row.total)
        if row.team:
            teams.append({"department": row.department, "team": row.team,
                          "total": int(row.total)})
    return {
        "departments": [{"department": d, "total": t} for d, t in departments.items()],
        "teams": teams,
        "statuses": list(STATUSES),
    }


@router.get("/{person_id}")
async def get_person(
    person_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """One person (§5.2's panels).

    404 for a person who does not exist. There is deliberately no 403 anywhere
    in this READ app: the directory is open to feature holders, and what varies
    is the *shape* of the answer, not whether one comes back. (The write route
    in ``profile.py`` does answer 403 — refusing a change and refusing to
    describe somebody are different acts.)
    """
    async with _tenant_session() as db:
        row = (await db.execute(
            text("SELECT * FROM people WHERE id = CAST(:id AS uuid)"),
            {"id": person_id},
        )).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="No such person")
        return await person_payload(db, row, user)


@router.get("/{person_id}/work", response_model=WorkResponse)
async def get_person_work(
    person_id: str, user: UserContext = Depends(get_current_user),
) -> WorkResponse:
    """This person's open tasks, scoped by the **viewer's** grants (§3.2 panel 4).

    Scoped by the viewer and not the subject, deliberately: a Sales lead looking
    at an Operations colleague should see the work they share, not that
    person's whole life. The Projects grant model already answers exactly that
    question, so it is imported rather than approximated.

    A caller without ``feature:projects`` gets ``available: false`` and an empty
    list rather than a bare empty list — "this surface is not yours" and "they
    have nothing open" must not render identically.
    """
    from gateway.routes.projects.core import on_lists_clause, resolve_visibility

    if not user.has_permission("feature:projects"):
        return WorkResponse(rows=[], total=0, available=False)

    async with _tenant_session() as db:
        person = (await db.execute(
            text("SELECT email FROM people WHERE id = CAST(:id AS uuid)"),
            {"id": person_id},
        )).fetchone()
        if person is None:
            raise HTTPException(status_code=404, detail="No such person")
        email = str(getattr(person, "email", "") or "").strip().lower()
        if not email:
            # Directory-only with no address: assignment targets are addresses,
            # so there is nothing to look up rather than nothing assigned.
            return WorkResponse(rows=[], total=0, available=True)

        vis = await resolve_visibility(db, user)
        params: dict[str, Any] = {"who": email}
        clauses = [
            "t.archived_at IS NULL",
            "s.category NOT IN ('done', 'cancelled')",
            "EXISTS (SELECT 1 FROM pm_task_assignees a "
            "WHERE a.task_id = t.id AND lower(a.assignee) = :who)",
        ]
        # ⚠️ **APPLIED FOR THE UNRESTRICTED CALLER TOO**, and the `if not`
        # this replaces was a cross-tenant leak. `data:org:read` — which the
        # `manager` role holds — means unrestricted *within a tenant*, never
        # across them. Skipping the clause left this query with an assignee
        # predicate and no tenant fence, so a manager opening a colleague's
        # work saw every task in ANY organization assigned to that address.
        #
        # It is not hypothetical: WS-28j measured it on the scratch cluster
        # (no FORCE RLS, which is production's state while H-104 is open) and
        # a second organization's task landed on the row. `dashboard.py`'s
        # `_scope` docstring has named this endpoint as the one that skips
        # the clause since 2026-08-14 — "a finding for the board, not a
        # pattern to copy". This is that finding, closed.
        #
        # `_scope` is imported rather than re-derived: one answer to "what may
        # this viewer see", and the dashboard already owns it.
        # WS-64 OP-9 (D-OP-15): scoped on the task's OWN node. A team node under
        # a personal root is visible, and its tasks carry that root as
        # ``root_project_id``, so a root scope would hide them. Both arms hold
        # every visible node at any depth, so this is the task read's own set.
        clauses.append(_scope(vis, params, "t.project_id"))
        # §9.8.5: the same rule as the dashboard's `_OPEN`.
        clauses.append(on_lists_clause("t"))
        rows = (await db.execute(
            text(
                "SELECT t.id, t.title, t.task_number, t.due_at, t.project_id, "
                "       s.name AS status_name, s.category AS status_category, "
                "       p.name AS project_name "
                "  FROM pm_tasks t "
                "  JOIN pm_task_statuses s ON s.id = t.status_id "
                "  LEFT JOIN pm_projects p ON p.id = t.project_id "
                " WHERE " + " AND ".join(clauses)
                + " ORDER BY t.due_at NULLS LAST, t.created_at"
            ),
            params,
        )).fetchall()

    items = [
        {
            "id": str(r.id), "title": r.title, "task_number": r.task_number,
            "due_at": r.due_at.isoformat() if getattr(r, "due_at", None) else None,
            "project_id": str(r.project_id) if r.project_id else None,
            "project_name": getattr(r, "project_name", None),
            "status_name": r.status_name, "status_category": r.status_category,
        }
        for r in rows
    ]
    return WorkResponse(rows=items, total=len(items), available=True)
