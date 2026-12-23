"""Projects · the members of one project (WS-64 PJM-2, Metorite task 6512).

Spec: ``project-docs/specs/one_projects_app.md`` §9g.3 rule 7, D-OP-18.

    GET /projects/nodes/{id}/members   who can see the project, and who runs it

The one read of the Members panel and of the chat's ``project_access``. A
member is a grant (:data:`authority.MEMBER_PROJECTS_SQL`), so this reads
``pm_project_grants`` on the project and on each project above it, and it
writes nothing. The writes are the grant routes of ``tree.py``.

**The answer.** ``members_on`` is false while ``PROJECT_MEMBERS_ORGS`` does not
hold the organization, and then it is the only key. Else:

* ``rows``: one row for each person or group. A row has ``subject``, ``kind``
  (``person`` or ``group``), ``name``, ``role`` (``member`` or ``admin``),
  ``lead``, ``you``, ``active``, ``people`` (the active people of a group) and
  ``grant_id``. The lead reads as ``admin``, with or without a grant. A row
  of a project above has ``grant_id: null``, because it
  does not change here, and ``source`` names that project. ``stays_admin``
  says what keeps the subject a project admin without this grant.
* ``open_here`` is the id of the ``org`` grant of the project, or null.
  ``open_above`` is the project above that opens it to everyone, or null.
* ``may_write`` and ``refusal`` are the answer of
  :func:`authority.grant_write_refusal`, the rule of the write.
* ``admins`` names who to ask (rule 6).

**A hidden project above** gives ``{"id": null, "name": null, "hidden": true}``
as its ``source``, so it is never named (``project_management_app.md`` §14.9
rule 4). Its people do show: they can open this project, and the reader may
know who does. A project of a personal tree answers ``personal: true`` with no
rows, because it is not shared (D-OP-2).

The tenant and the caller come from the session (R5), and each query carries
the organization. Fence: ``tests/unit/test_project_members_panel_r8.py`` (R8).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends
from gateway.routes.projects.authority import (
    APP_WALK_MAX_DEPTH,
    MEMBERS_UP_SQL,
    grant_write_refusal,
    in_personal_tree,
    leads_above,
    members_on,
    project_admins,
    project_reach,
)
from gateway.routes.projects.core import (
    _tenant_session,
    can_manage_settings,
    load_visible_project,
    resolve_visibility,
    router,
)
from gateway.routes.projects.tree import visible_parent_ids
from sqlalchemy import text

#: Each grant that opens the project, on it and above it, nearest first. The
#: walk is the one of ``authority.py``, so a stray grant on a personal tree and
#: a grant above a sealed project do not show. ``people`` counts the active
#: people of a group. ``active`` is the state of a person. ``mine`` is true for
#: a grant that lets the caller in. ``in_groups`` names the groups of a person.
_MEMBERS_SQL = f"""
WITH RECURSIVE {MEMBERS_UP_SQL}
SELECT g.id AS grant_id, g.subject, g.role, up.id AS project_id, up.name AS project_name,
       up.depth,
       og.display_name AS group_name,
       (SELECT count(*) FROM org_group_member ogm
          JOIN app_user gu ON gu.id = ogm.user_id
         WHERE ogm.group_id = og.id AND gu.status = 'active'
           AND gu.organization_id = CAST(:org AS uuid)) AS people,
       EXISTS (SELECT 1 FROM app_user au
                WHERE lower(au.email) = lower(g.subject) AND au.status = 'active'
                  AND au.organization_id = CAST(:org AS uuid)) AS active,
       (g.subject = 'org' OR lower(g.subject) = :me OR EXISTS (
         SELECT 1 FROM org_group_member mm JOIN app_user mu ON mu.id = mm.user_id
          WHERE mm.group_id = og.id AND lower(mu.email) = :me AND mu.status = 'active'
            AND mu.organization_id = CAST(:org AS uuid))) AS mine,
       ARRAY(SELECT 'group:' || hg.slug FROM org_group_member hm
          JOIN app_user hu ON hu.id = hm.user_id JOIN org_group hg ON hg.id = hm.group_id
         WHERE lower(hu.email) = lower(g.subject) AND hu.status = 'active'
           AND hu.organization_id = CAST(:org AS uuid)
           AND hg.organization_id = CAST(:org AS uuid)) AS in_groups
FROM pm_project_grants g
JOIN up ON up.id = g.project_id
LEFT JOIN org_group og ON 'group:' || og.slug = g.subject
     AND og.organization_id = CAST(:org AS uuid)
WHERE g.organization_id = CAST(:org AS uuid)
  AND (up.owned_by IS NULL OR lower(g.subject) = up.owned_by)
ORDER BY up.depth, g.subject
"""

_COMPANY_SQL = "SELECT display_name FROM organization WHERE id = CAST(:org AS uuid)"


def merge_members(rows: list[Any]) -> list[Any]:
    """The rows to show, from the nearest project to the top.

    A subject shows once. The nearest grant wins, and a grant above it shows
    in addition only when it makes a project admin and the nearer one does
    not. Else a person who is an admin of the space would read as a member.
    """
    kept: list[Any] = []
    best: dict[str, bool] = {}
    for r in rows:
        if r.subject == "org":
            continue
        key, admin = str(r.subject).lower(), r.role == "admin"
        if key in best and (best[key] or not admin):
            continue
        best[key] = best.get(key, False) or admin
        kept.append(r)
    return kept


def what_goes(grants: list[Any], g: Any, *, sees_all: bool, runs_all: bool) -> dict[str, bool]:
    """What the caller loses when the grant *g* goes away.

    ``last_sight``: the project itself. ``last_admin``: the role of project
    admin. The dialog asks before such a write. It describes, and the write
    route decides.
    """
    others = [o for o in grants if o.mine and o.grant_id != g.grant_id]
    return {
        "last_sight": bool(g.mine) and not sees_all and not others,
        "last_admin": bool(g.mine) and g.role == "admin" and not runs_all
        and not any(o.role == "admin" for o in others),
    }


def stays_admin(grants: list[Any], leads: list[Any], g: Any) -> str | None:
    """What keeps the subject of *g* a project admin when *g* gives no role.

    ``lead``, ``above`` or ``group``, else ``None``. It reads each grant and
    each lead, and never the merged rows: the merge drops a second admin row.
    A right of the whole company (``projects:settings:write``) is not here.
    """
    who = str(g.subject).lower()
    if any(r.lead == who and not r.depth for r in leads):
        return "lead"
    others = [o for o in grants if o.role == "admin" and o.grant_id != g.grant_id]
    if any(r.lead == who for r in leads) or any(
        str(o.subject).lower() == who for o in others
    ):
        return "above"
    return "group" if {str(o.subject) for o in others} & set(g.in_groups or ()) else None


@router.get("/nodes/{project_id}/members")
async def list_members(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """Who is a member of one project, and who may change that."""
    from gateway.routes.people.core import names_of

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        if not members_on(user):
            return {"members_on": False}
        org = str(user.organization_id)
        company = (await db.execute(text(_COMPANY_SQL), {"org": org})).scalar()
        answer: dict[str, Any] = {
            "members_on": True, "personal": False, "company": company or "your company",
            "rows": [], "open_here": None, "open_above": None,
        }
        refusal = await grant_write_refusal(db, user, node)
        answer |= {"may_write": not refusal, "refusal": refusal}
        if await in_personal_tree(db, node):
            return answer | {"personal": True, "admins": []}
        me = str(vis.email or "").lower()
        walk = {"pid": str(node.id), "org": org, "max_depth": APP_WALK_MAX_DEPTH}
        grants = (await db.execute(text(_MEMBERS_SQL), {**walk, "me": me})).fetchall()
        leads = await leads_above(db, org, node.id)
        above = {str(g.project_id) for g in [*grants, *leads] if g.depth}
        seen = await visible_parent_ids(db, vis, above) if above else set()

        def source(g: Any) -> dict[str, Any] | None:
            if not g.depth:
                return None
            if str(g.project_id) not in seen:
                return {"id": None, "name": None, "hidden": True}
            return {"id": str(g.project_id), "name": g.project_name, "hidden": False}

        reach = await project_reach(db, user)
        # PJM-3: null for a person who only sees an open project, so Join shows.
        answer["my_role"] = (
            "admin" if str(node.id) in reach.admin
            else "member" if str(node.id) in reach.member else None
        )
        admins = await project_admins(db, org, project_id)
        lead_of = {str(r.project_id): r.lead for r in leads}
        people = [str(g.subject) for g in grants if not str(g.subject).startswith("group:")]
        names = await names_of(db, [*people, *admins])
        keeps = {
            "sees_all": bool(vis.unrestricted),
            "runs_all": can_manage_settings(user) or any(r.lead == me for r in leads),
        }
        for g in merge_members(grants):
            subject = str(g.subject)
            group = subject.startswith("group:")
            # The lead of the project that gives this grant (rule 3).
            lead = not group and lead_of.get(str(g.project_id)) == subject.lower()
            answer["rows"].append({
                "grant_id": None if g.depth else str(g.grant_id),
                "subject": subject,
                "kind": "group" if group else "person",
                "name": (g.group_name or subject[len("group:"):]) if group
                else names.get(subject.lower()),
                "role": "admin" if g.role == "admin" or lead else "member",
                "lead": lead,
                "you": not group and subject.lower() == me,
                "active": bool(group or g.active),
                "people": int(g.people or 0) if group else None,
                "source": source(g),
                "stays_admin": stays_admin(grants, leads, g),
                **what_goes(grants, g, **keeps),
            })
        shown = {r["subject"].lower() for r in answer["rows"] if r["role"] == "admin"}
        for r in leads:
            # A lead with no grant still runs the project, and so does the lead
            # of a project above it (rule 3).
            if r.lead not in admins or r.lead in shown:
                continue
            shown.add(r.lead)
            answer["rows"].append({
                "grant_id": None, "subject": r.lead, "kind": "person",
                "name": names.get(r.lead), "role": "admin", "lead": True,
                "you": r.lead == me, "active": True, "people": None,
                "source": source(r), "stays_admin": "above" if r.depth else "lead",
                "last_sight": False, "last_admin": False,
            })
        for g in grants:
            if g.subject != "org":
                continue
            if not g.depth:
                answer["open_here"] = str(g.grant_id)
                answer["open_last_sight"] = what_goes(grants, g, **keeps)["last_sight"]
            elif answer["open_above"] is None:
                answer["open_above"] = source(g)
        answer["admins"] = [{"address": a, "name": names.get(a)} for a in admins]
        return answer
