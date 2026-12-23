"""WS-64 PJM-5: move one company from "everyone sees it" to project members.

Spec: ``project-docs/specs/one_projects_app.md`` §9g.4 (D-OP-18). Run it
through ``scripts/project_members_switch.py``. Every read and write goes through
``tenant_session(org)``, so FORCE RLS checks the tenant, and each statement
names the organization too.

**One code path.** The dry run does the work of the apply in one transaction,
and then rolls it back. So the list that the owner reads is the list that the
apply writes.

**The rules.**

* The work is on each node that holds an ``org`` grant today, never on a
  personal project and never on a sealed one.
* The people of a node: who worked in its tree in the last
  :data:`WINDOW_DAYS` days, and who holds an open task there at any age. The
  creator and the lead of the node, and the lead of each project below it, get
  the role ``admin``. The statement is ``authority.SWITCH_PEOPLE_SQL``.
* A role never goes down. A row that exists stays, or goes from member to admin.
* A stale row goes too: a lead or a grant of a removed person, and a grant of a
  group that is gone. It goes through the doors of PJM-6. An undo does not put
  a stale row back.
* The list names what a run cannot repair: a person with open work who may not
  sign in now, a team channel whose group loses a project, and an open project
  under a personal one, which stays open.
* The undo record commits with the work, or neither does.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

#: How far back a change in a project counts as work there. (§9g.4.)
WINDOW_DAYS = 90

#: The nodes that an ``org`` grant opens by itself.
_OPEN_NODES_SQL = text("""
SELECT p.id, p.name, p.archived_at IS NOT NULL AS archived, EXISTS (
    WITH RECURSIVE up AS (
        SELECT p.parent_project_id AS next, false AS personal
        UNION
        SELECT q.parent_project_id, q.personal_owner IS NOT NULL
        FROM pm_projects q JOIN up ON q.id = up.next
        WHERE q.organization_id = CAST(:org AS uuid)
    ) SELECT 1 FROM up WHERE personal) AS under_personal
FROM pm_project_grants g JOIN pm_projects p ON p.id = g.project_id
WHERE g.organization_id = CAST(:org AS uuid) AND g.subject = 'org'
  AND p.organization_id = CAST(:org AS uuid)
  AND p.personal_owner IS NULL AND p.sealed_at IS NULL
ORDER BY p.name, p.id
""")

_ACTIVE_PEOPLE_SQL = text("""
SELECT lower(email) AS email FROM app_user
WHERE organization_id = CAST(:org AS uuid) AND status = 'active' ORDER BY 1
""")

#: A removal waits for the run, and the run for a removal. So a person who goes
#: meanwhile keeps no new grant. The person comes before the projects, as in
#: `routes/admin/members.py`.
_LOCK_PEOPLE_SQL = text("""
SELECT id FROM app_user WHERE organization_id = CAST(:org AS uuid) ORDER BY id FOR SHARE
""")

#: Who holds an open task of one tree and may not sign in now, such as an
#: invited person. The run adds active people only, so the list names these.
_WAITING_SQL = text("""
WITH RECURSIVE down AS (
    SELECT id FROM pm_projects
    WHERE id = CAST(:pid AS uuid) AND organization_id = CAST(:org AS uuid)
    UNION
    SELECT c.id FROM pm_projects c JOIN down d ON c.parent_project_id = d.id
    WHERE c.organization_id = CAST(:org AS uuid)
      AND c.personal_owner IS NULL AND c.sealed_at IS NULL
)
SELECT DISTINCT lower(au.email) AS email, au.status
FROM pm_task_assignees a
JOIN pm_tasks t ON t.id = a.task_id AND t.organization_id = CAST(:org AS uuid)
JOIN down ON down.id = t.project_id
JOIN pm_task_statuses s ON s.id = t.status_id
JOIN app_user au ON lower(au.email) = lower(a.assignee)
WHERE t.archived_at IS NULL AND s.category NOT IN ('done', 'cancelled')
  AND au.organization_id = CAST(:org AS uuid) AND au.status NOT IN ('active', 'removed')
ORDER BY 1
""")

#: The projects that the policy of each active team channel names.
_CHANNELS_SQL = text("""
SELECT c.title, p.group_subject, x.id AS project_id
FROM team_channel_policies p
JOIN team_channels c ON c.id = p.channel_id AND c.organization_id = p.organization_id
CROSS JOIN LATERAL jsonb_array_elements_text(
    CASE WHEN jsonb_typeof(p.scope -> 'projects') = 'array'
         THEN p.scope -> 'projects' ELSE '[]'::jsonb END) AS x(id)
WHERE p.organization_id = CAST(:org AS uuid) AND c.state = 'active'
ORDER BY c.title, c.id, x.id
""")

#: Does an ``org`` grant on one project, or above it, open it now?
_IS_OPEN_SQL = text("""
WITH RECURSIVE up AS (
    SELECT id, parent_project_id FROM pm_projects
    WHERE id = CAST(:pid AS uuid) AND organization_id = CAST(:org AS uuid)
    UNION
    SELECT p.id, p.parent_project_id FROM pm_projects p JOIN up ON p.id = up.parent_project_id
    WHERE p.organization_id = CAST(:org AS uuid)
)
SELECT 1 FROM up JOIN pm_project_grants g ON g.project_id = up.id
WHERE g.subject = 'org' AND g.organization_id = CAST(:org AS uuid) LIMIT 1
""")

#: The live grants of one project, by subject.
_GRANTS_SQL = text("""
SELECT subject, role FROM pm_project_grants
WHERE project_id = CAST(:pid AS uuid) AND organization_id = CAST(:org AS uuid)
""")

#: Grants that name nobody now. ``gone`` is a removed person, ``group`` is a group
#: that does not exist, and ``unknown`` is an address with no account. An
#: ``unknown`` one stays: an admin may name a person before the invitation.
_STALE_GRANTS_SQL = text("""
SELECT g.project_id, p.name, g.subject, g.role,
       CASE WHEN g.subject LIKE 'group:%' THEN 'group'
            WHEN au.id IS NULL THEN 'unknown' ELSE 'gone' END AS why
FROM pm_project_grants g
JOIN pm_projects p ON p.id = g.project_id AND p.personal_owner IS NULL
     AND p.sealed_at IS NULL
LEFT JOIN app_user au ON lower(au.email) = lower(g.subject)
     AND au.organization_id = CAST(:org AS uuid)
WHERE g.organization_id = CAST(:org AS uuid) AND g.subject <> 'org'
  AND CASE WHEN g.subject LIKE 'group:%' THEN NOT EXISTS (
          SELECT 1 FROM org_group og WHERE og.organization_id = CAST(:org AS uuid)
             AND lower('group:' || og.slug) = lower(g.subject))
      ELSE au.id IS NULL OR au.status = 'removed' END
ORDER BY p.name, g.subject
""")

#: Who changed a task of one tree in the window, by any act.
_CHANGED_SQL = text("""
WITH RECURSIVE down AS (
    SELECT id FROM pm_projects
    WHERE id = CAST(:pid AS uuid) AND organization_id = CAST(:org AS uuid)
    UNION
    SELECT c.id FROM pm_projects c JOIN down d ON c.parent_project_id = d.id
    WHERE c.organization_id = CAST(:org AS uuid)
      AND c.personal_owner IS NULL AND c.sealed_at IS NULL
)
SELECT DISTINCT lower(a.created_by) AS email
FROM pm_activities a JOIN pm_tasks t ON t.id = a.task_id JOIN down ON down.id = t.project_id
WHERE a.organization_id = CAST(:org AS uuid)
  AND a.created_at >= now() - make_interval(days => :days)
""")

_LIVE_RUN_SQL = text("""
SELECT id, created_at, ran_by FROM pm_member_switch_runs
WHERE organization_id = CAST(:org AS uuid) AND undone_at IS NULL
""")


class SwitchRefused(RuntimeError):
    """The run does not start. The text says why, for the person at the box."""


async def _org_readers(org: str) -> set[str]:
    """The active people who see each project by an org right, and lose nothing."""
    from acb_auth.access import resolve_access_in_org
    from gateway.db import tenant_session
    from gateway.routes.projects.core import ORG_READ

    async with tenant_session(org) as db:
        people = [r.email for r in (await db.execute(_ACTIVE_PEOPLE_SQL, {"org": org})).fetchall()]
    return {
        who for who in people
        if (await resolve_access_in_org(who, org, strict=True)).has(ORG_READ)
    }


async def _end_old_roles(db: Any, org: str, ran_by: str, out: dict[str, Any]) -> None:
    """List and end the roles that name a removed person or a group that is gone."""
    from gateway.routes.projects import authority

    stale = (await db.execute(_STALE_GRANTS_SQL, {"org": org})).fetchall()
    leads = (await db.execute(text(authority.STALE_LEADS_SQL), {"org": org})).fetchall()
    for r in stale:
        out["unknown" if r.why == "unknown" else "stale"].append({
            "project_id": str(r.project_id), "project": r.name,
            "subject": r.subject, "role": r.role, "why": r.why,
        })
    out["stale"] += [{"project_id": str(r.id), "project": r.name, "subject": r.email,
                      "role": "lead", "why": "gone"} for r in leads]
    for slug in sorted({r.subject.split(":", 1)[1] for r in stale if r.why == "group"}):
        await authority.drop_group_grants(db, org, slug, actor_email=ran_by)
    gone = {r.subject.lower() for r in stale if r.why == "gone"} | {r.email for r in leads}
    for who in sorted(gone):
        await authority.end_person_roles(db, org, who, actor_email=ran_by)


async def _add_people(
    db: Any, org: str, pid: str, ran_by: str, changes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Write the grants of one open node. Answers what it added or raised."""
    from gateway.routes.projects import authority

    plan: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in (await db.execute(text(authority.SWITCH_PEOPLE_SQL), {
        "org": org, "pid": pid, "days": WINDOW_DAYS,
    })).fetchall():
        item = plan.setdefault((str(r.project_id), r.project_name, r.email),
                               {"role": "member", "why": set()})
        item["why"].add(r.why)
        if r.role == "admin":
            item["role"] = "admin"
    adds: list[dict[str, Any]] = []
    held: dict[str, dict[str, str | None]] = {}
    for (target, name, who), item in sorted(plan.items(), key=lambda x: x[0]):
        if target not in held:
            rows = (await db.execute(_GRANTS_SQL, {"org": org, "pid": target})).fetchall()
            held[target] = {g.subject.lower(): g.role for g in rows}
        there, before = who in held[target], held[target].get(who)
        if there and (before == "admin" or item["role"] == "member"):
            continue
        await db.execute(
            text("INSERT INTO pm_project_grants (project_id, subject, created_by, role)"
                 " VALUES (CAST(:pid AS uuid), :who, :by, :role)"
                 " ON CONFLICT (project_id, subject) DO UPDATE SET role = EXCLUDED.role"),
            {"pid": target, "who": who, "by": ran_by, "role": item["role"]},
        )
        changes.append({"kind": "grant", "project_id": target, "subject": who,
                        "had_row": there, "before": before, "after": item["role"]})
        adds.append({"who": who, "project": name, "project_id": target, "role": item["role"],
                     "why": sorted(item["why"]), "was_member": there})
    return adds


async def _add_losses(
    db: Any, org: str, projects: list[dict[str, Any]], people: list[str],
) -> None:
    """Put who no longer sees each project in ``loses``. It runs after every
    write, so a grant on a node above counts. *people* are those with no org right."""
    from gateway.routes.projects import authority

    reach = {
        who: {str(r.id) for r in (await db.execute(
            text(authority.MEMBER_PROJECTS_SQL), {"org": org, "me": who},
        )).fetchall()} for who in people
    }
    for entry in projects:
        pid = entry["project_id"]
        changed = {r.email for r in (await db.execute(
            _CHANGED_SQL, {"org": org, "pid": pid, "days": WINDOW_DAYS},
        )).fetchall()}
        entry["loses"] = [{"who": who, "changed_a_task": who in changed}
                          for who in people if pid not in reach[who]]
        entry["waiting"] = [
            {"who": r.email, "status": r.status}
            for r in (await db.execute(_WAITING_SQL, {"org": org, "pid": pid})).fetchall()]


async def _channel_reads(db: Any, org: str) -> set[tuple[str, str, str]]:
    """``(channel, group, project id)`` for each project that a team channel names
    and that its group reads now. The read is the one of the channel policy."""
    from gateway.team_channels.group_read import bound_group_read
    from gateway.team_channels.policy import group_projects

    named: dict[tuple[str, str], list[str]] = {}
    for r in (await db.execute(_CHANNELS_SQL, {"org": org})).fetchall():
        named.setdefault((r.title, r.group_subject), []).append(str(r.project_id))
    seen: set[tuple[str, str, str]] = set()
    for (title, group), ids in named.items():
        read = await bound_group_read(db, group)
        if read is not None:
            seen |= {(title, group, pid) for pid in await group_projects(db, read.visibility, ids)}
    return seen


async def switch_org(org: str, *, ran_by: str, apply: bool = False) -> dict[str, Any]:
    """Switch *org* over, or with *apply* false list what a run would do.

    Answers ``run_id`` (``None`` for a dry run), ``projects``, ``stale``,
    ``unknown``, ``left_open`` and ``channels``. Raises :class:`SwitchRefused` when an apply may not run.
    """
    from gateway.db import tenant_session
    from gateway.routes.projects import authority
    from gateway.routes.projects.core import record_activity
    from gateway.routes.projects.flags import project_members_allowed

    if apply and not project_members_allowed(org):
        raise SwitchRefused(
            "The flag PROJECT_MEMBERS_ORGS does not hold this company. Flip it first."
        )
    readers = await _org_readers(org)
    bind = {"org": org}
    out: dict[str, Any] = {"run_id": None, "projects": [], "stale": [], "unknown": [],
                           "left_open": [], "channels": []}
    changes: list[dict[str, Any]] = []
    async with tenant_session(org) as db:
        # The locks come before the check, so a second run waits and then refuses.
        await db.execute(_LOCK_PEOPLE_SQL, bind)
        await db.execute(text(authority.LOCK_SWITCH_PROJECTS_SQL), bind)
        live = (await db.execute(_LIVE_RUN_SQL, bind)).fetchone()
        if live is not None and apply:
            raise SwitchRefused(
                f"Run {live.id} of {live.created_at:%Y-%m-%d %H:%M} by {live.ran_by} did"
                " this already. A second run would close the projects that an admin"
                " opened again."
            )
        nodes = (await db.execute(_OPEN_NODES_SQL, bind)).fetchall()
        channels = await _channel_reads(db, org)
        await _end_old_roles(db, org, ran_by, out)
        for node in nodes:
            pid = str(node.id)
            if node.under_personal:
                # With no `org` grant, it would read as a part of the personal tree.
                out["left_open"].append({"project_id": pid, "project": node.name})
                continue
            adds = await _add_people(db, org, pid, ran_by, changes)
            await db.execute(
                text("DELETE FROM pm_project_grants WHERE project_id = CAST(:pid AS uuid)"
                     " AND subject = 'org' AND organization_id = CAST(:org AS uuid)"),
                {**bind, "pid": pid},
            )
            changes.append({"kind": "org", "project_id": pid})
            await record_activity(
                db, activity_type="system", created_by=ran_by, project_id=pid, automation=True,
                body="The company moved to project members. This project is no longer open"
                     " to everyone.",
            )
            out["projects"].append({
                "project_id": pid, "project": node.name, "archived": bool(node.archived),
                "adds": adds,
            })
        for entry in out["projects"]:  # After the loop: an admin above counts too.
            entry["no_admin"] = not await authority.project_admins(
                db, org, entry["project_id"], granted_only=True)
        people = [r.email for r in (await db.execute(_ACTIVE_PEOPLE_SQL, bind)).fetchall()]
        await _add_losses(db, org, out["projects"], [p for p in people if p not in readers])
        out["channels"] = [
            {"channel": c, "group": g, "project_id": pid}
            for c, g, pid in sorted(channels - await _channel_reads(db, org))]
        if not apply:
            await db.rollback()
            return out
        changes += [{"kind": "stale", **row} for row in out["stale"]]
        row = (await db.execute(
            text("INSERT INTO pm_member_switch_runs (organization_id, ran_by, changes)"
                 " VALUES (CAST(:org AS uuid), :by, CAST(:changes AS jsonb)) RETURNING id"),
            {**bind, "by": ran_by, "changes": json.dumps(changes)},
        )).fetchone()
        out["run_id"] = str(row.id)
    return out


async def undo_switch(org: str, run_id: str, *, ran_by: str) -> dict[str, Any]:
    """Put back what one run changed. A row that changed since stays as it is.

    Answers ``opened`` (the projects that are open again), ``undone`` and ``kept``.
    """
    from gateway.db import tenant_session
    from gateway.routes.projects import authority
    from gateway.routes.projects.core import record_activity

    bind = {"org": org}
    out: dict[str, Any] = {"opened": [], "undone": 0, "kept": []}
    async with tenant_session(org) as db:
        run = (await db.execute(
            text("SELECT changes, undone_at FROM pm_member_switch_runs"
                 " WHERE id = CAST(:run AS uuid) AND organization_id = CAST(:org AS uuid)"
                 " FOR UPDATE"), {**bind, "run": run_id},
        )).fetchone()
        if run is None:
            raise SwitchRefused("This company has no such run.")
        if run.undone_at is not None:
            raise SwitchRefused(f"This run was undone on {run.undone_at:%Y-%m-%d %H:%M}.")
        changes = run.changes if isinstance(run.changes, list) else json.loads(run.changes)
        await db.execute(text(authority.LOCK_PROJECTS_SQL), {
            **bind, "ids": sorted({c["project_id"] for c in changes}),
        })
        # Each project opens first, so the check of a way in sees all of them.
        for c in sorted(changes, key=lambda c: c["kind"] != "org"):
            row = {**bind, "pid": c["project_id"], "who": c.get("subject"),
                   "before": c.get("before"), "after": c.get("after"), "by": ran_by}
            if c["kind"] == "org":
                # A project that is deleted, personal or sealed since stays shut.
                done = (await db.execute(
                    text("INSERT INTO pm_project_grants (project_id, subject, created_by)"
                         " SELECT id, 'org', :by FROM pm_projects"
                         " WHERE id = CAST(:pid AS uuid) AND organization_id = CAST(:org AS uuid)"
                         "   AND personal_owner IS NULL AND sealed_at IS NULL"
                         " ON CONFLICT (project_id, subject) DO NOTHING RETURNING id"), row,
                )).fetchone()
                if done is not None:
                    out["opened"].append(c["project_id"])
                    await record_activity(
                        db, activity_type="system", created_by=ran_by, automation=True,
                        project_id=c["project_id"],
                        body="The move to project members was undone. This project is open"
                             " to everyone again.",
                    )
            elif c["kind"] == "grant":
                where = (" WHERE project_id = CAST(:pid AS uuid) AND subject = :who"
                         " AND organization_id = CAST(:org AS uuid) AND role = :after RETURNING id")
                sql = ("UPDATE pm_project_grants SET role = CAST(:before AS text)"
                       if c["had_row"] else "DELETE FROM pm_project_grants")
                # A project that moved since can be shut, and the row is then the way in.
                shut = not c["had_row"] and (
                    await db.execute(_IS_OPEN_SQL, row)).fetchone() is None
                if shut or (await db.execute(text(sql + where), row)).fetchone() is None:
                    out["kept"].append({"project_id": c["project_id"], "subject": c["subject"]})
                else:
                    out["undone"] += 1
        await db.execute(
            text("UPDATE pm_member_switch_runs SET undone_at = now(), undone_by = :by"
                 " WHERE id = CAST(:run AS uuid) AND organization_id = CAST(:org AS uuid)"),
            {**bind, "run": run_id, "by": ran_by},
        )
    return out
