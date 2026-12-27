"""Projects · who may delete, and who may write a grant (WS-64 OP-8).

Spec: ``project-docs/specs/one_projects_app.md`` D-OP-11, D-OP-12 and §9 OP-8.

THE one rule of each act. Every door calls this module, and no door has a
copy of the rule: ``DELETE /tasks/{id}``, ``POST /tasks/{id}/agent-delete``,
the bulk delete, ``DELETE /nodes/{id}``, the two grant routes, and the
``can_delete`` flag that the task and project reads give the app and the chat.

**Delete (D-OP-12).** A task, a project or a sub-project is deleted by:

1. the member who created it (``created_by``, NOT NULL on ``pm_tasks`` and
   ``pm_projects`` since migration 146, compared without case);
2. a lead of its project. For a task that is the task's own project. For a
   project it is the project itself. In both cases the lead of ANY ancestor
   project counts too, because a lead is accountable for the subtree below
   (``pm_projects.lead``, an email, nullable);
3. a member who may manage Projects settings (``core.can_manage_settings``,
   the permission ``projects:settings:write``).

A member who only sees the row cannot delete it. The rule is checked on the
row the member names. The subtasks of a task delete, and the tasks and
sub-projects inside a project delete, follow that one check, because the
owner's rule is about what the member deletes.

**Grants (D-OP-11).** Only a lead of the project, or of an ancestor, and a
``can_manage_settings`` member write a grant.

**A personal tree (WS-64 OP-6b, fix round 1).** No grant on a node of a
member's personal tree changes by a grant route, for anyone. The owner, a
lead and a Projects admin all get :data:`PERSONAL_GRANT_REFUSED`. See
:func:`grant_write_refusal`.

**The lead (D-OP-11, fix round 1).** The ``lead`` column IS the authority
above, so a write to it is a grant write. A change of ``lead`` on a project
needs :func:`may_write_grant` on that project. A new project that names a
lead needs :func:`may_write_grant` on its parent. One exception: a member
who creates a new ROOT may name themself its lead, because a member may
lead the space they create. Doors: ``POST /nodes`` and ``PATCH /nodes/{id}``.
The chat tools ``create_project`` and ``update_project`` call those routes.

**Moves (D-OP-14).** A move changes who sees a row, so a move needs more
than a view. A re-parent of a project needs :func:`may_write_grant` on the
moved project. A move of a task to another project needs
:func:`may_delete_task` on the task where it is now. The two rules are the
same rule, so :func:`may_move_task` is that function, and a client that
hides Move reads ``can_delete``. A reorder under the same parent, and a
status move inside one project, need only a view. Doors:
``POST /nodes/{id}/move``, ``tasks.move_task_in`` (``POST /tasks/{id}/move``
and the My Tasks organize) and ``POST /tasks/move`` with its preview. The
chat tools ``move_project`` and ``move_task`` call those routes. A subtask
that a move carries follows the one check on the task the member names,
as a delete does.

**A folder becomes a project (WS-64 OP-10, D-OP-16).** The conversion
changes the shape of the tree, so it needs :func:`may_write_grant` on the
folder: a lead of a project above it, or a Projects admin. In a personal
tree the owner of the tree may also convert their own folder. Door:
``POST /nodes/{id}/convert``. The tree and node reads carry
``can_convert`` through :func:`attach_can_convert`.

**Members and project admins (WS-64 PJM-1, D-OP-18, §9g).** Dark behind
``PROJECT_MEMBERS_ORGS`` (:func:`members_on`). With the flag on for the org:

* a MEMBER is named by an email grant or a ``group:`` grant, on the project
  or above it. An ``org`` grant makes nobody a member. A member deletes and
  moves any task of the project, and changes its status set
  (:func:`may_edit_statuses`);
* a PROJECT ADMIN has a grant of the role ``admin``, on the project or above
  it. A lead is one too. A project admin holds every right that the text
  above gives to a lead, and archives and restores the project
  (:func:`may_archive_project`).

:func:`project_reach` is the one read of both sets. With the flag off, both
sets are :func:`led_projects`, so each rule above is the rule of before.
Three rules keep the LEAD only, and read ``_leads``: the approval of agent
work, the own apps and the claim scope.

**Agent work that waits for review (WS-MCP SW-18a).** The named reviewer of
the task, or a lead of its project or of an ancestor, approves it. Nobody
else does, a Projects admin too: the setting names who accepts the work. A
signed agent never approves. Door: ``POST /tasks/{id}/agent-review``
(``agent_review.py``). The setting is two keys of the policy store
(``review_required`` and ``review_reviewer``, SW-94). Its one writer is
``POST /agent-policies``, and a lead writes a project row through
:func:`guidance_write_refusal`, the floor of :func:`may_write_grant`.

Each read runs inside the caller's tenant session, so RLS bounds it.
Fences: ``tests/unit/test_projects_write_authority.py`` (R8),
``tests/unit/test_project_members_r8.py`` (R8) and
``tests/unit/test_pm_agent_review_r8.py`` (R8).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from gateway.routes.projects.core import (
    SETTINGS_REFUSAL,
    actor,
    can_manage_settings,
    record_activity,
    record_field_change,
)
from gateway.routes.projects.core import personal_tree_owner as _tree_owner
from gateway.routes.projects.flags import project_members_allowed
from gateway.routes.projects.seal import PERSONAL_TREE_SQL
from sqlalchemy import text

#: The 403 of a task delete. The chat (``skill_projects.guarded``) and the
#: MCP edge (``agent_edge.tools``) hold copies, and a test pins them equal.
TASK_DELETE_REFUSED = (
    "Only the person who created this task, the project lead or a Projects "
    "admin can delete it."
)
#: The 403 of a project delete.
PROJECT_DELETE_REFUSED = (
    "Only the person who created this project, the project lead or a Projects "
    "admin can delete it."
)
#: The 403 of a project update delete (WS-39 LP-1a). The chat holds no copy.
UPDATE_DELETE_REFUSED = (
    "Only the author of this update or a Projects admin can delete it."
)
#: The 403 of a grant write.
GRANT_WRITE_REFUSED = (
    "Only the project lead or a Projects admin can change who can see this project."
)

#: The 403 of a grant write on a personal tree (WS-64 OP-6b, fix round 1).
#: D-OP-2 and §8 Q4: a personal space is not shared, so its grants do not
#: change by the grant routes. The bootstraps of the tree write the owner's
#: grant directly (``personal._grant_owner``, ``item_lens``), not through a
#: route, so this rule does not touch them.
PERSONAL_GRANT_REFUSED = (
    "Access to a personal space cannot be changed. Move the work to a team "
    "project to share it."
)

#: The 403 of a change of ``lead``.
LEAD_WRITE_REFUSED = (
    "Only the project lead or a Projects admin can change who leads this project."
)
#: The 403 of a new project that names a lead under a parent.
LEAD_CREATE_REFUSED = (
    "Only the lead of the parent project or a Projects admin can name a lead "
    "here. Create the project without a lead, or ask them."
)
#: The 403 of a new root that names a lead other than its creator.
LEAD_ROOT_REFUSED = (
    "You can name only yourself as the lead of a new space. A Projects admin "
    "can name another member."
)
#: The 403 of a re-parent of a project.
PROJECT_MOVE_REFUSED = (
    "Only the project lead or a Projects admin can move this project to "
    "another place."
)
#: The 403 of a move of a task to another project.
TASK_MOVE_REFUSED = (
    "Only the person who created this task, the project lead or a Projects "
    "admin can move it to another project."
)

#: The 403 of a folder that becomes a project (WS-64 OP-10, D-OP-16).
CONVERT_REFUSED = (
    "Only the project lead or a Projects admin can turn this folder into a "
    "project."
)

# ── The words with PROJECT_MEMBERS_ORGS on (D-OP-18 rule 6) ─────────────────
#
# They name who can act, in plain words, and never a permission. The MCP edge
# holds copies of the two task sentences, and a test pins them equal.

#: The 403 of a task delete, for an org with members.
TASK_DELETE_REFUSED_MEMBERS = (
    "Only a member of this project or the person who created this task can delete it."
)
#: The 403 of a move of a task to another project, for an org with members.
TASK_MOVE_REFUSED_MEMBERS = (
    "Only a member of this project or the person who created this task can move "
    "it to another project."
)
#: The 403 of a write of a status set, for an org with members.
STATUS_EDIT_REFUSED = (
    "Only a member of the project that owns these statuses can change them. "
    "Ask a project admin to add you."
)
#: The 403 of a project delete, for an org with members.
PROJECT_DELETE_REFUSED_MEMBERS = (
    "Only a project admin or the person who created this project can delete it."
)
#: The 403 of an archive or a restore, for an org with members.
PROJECT_ARCHIVE_REFUSED = (
    "Only a project admin or the person who created this project can archive "
    "or restore it."
)
#: The 403 of a grant write, for an org with members.
GRANT_WRITE_REFUSED_MEMBERS = (
    "Only a project admin can add or remove people and choose who can see this project."
)
#: The 403 of a change of the lead, for an org with members.
LEAD_WRITE_REFUSED_MEMBERS = "Only a project admin can change who leads this project."
#: The 403 of a new project that names a lead under a parent, with members.
LEAD_CREATE_REFUSED_MEMBERS = (
    "Only a project admin of the parent project can name a lead here. Create "
    "the project without a lead, or ask them."
)
#: The 403 of a guidance write, for an org with members.
GUIDANCE_WRITE_REFUSED_MEMBERS = (
    "Only a project admin can change the agent guidance of this project."
)
#: The 403 of a re-parent of a project, for an org with members.
PROJECT_MOVE_REFUSED_MEMBERS = "Only a project admin can move this project to another place."
#: The 403 of a folder that becomes a project, for an org with members.
CONVERT_REFUSED_MEMBERS = "Only a project admin can turn this folder into a project."
#: The 409 of a grant write that leaves a project with no admin (rule 8).
LAST_ADMIN_REFUSED = "Make another person a project admin first."
#: The 422 of the role ``admin`` on an ``org`` grant (rule 2).
ORG_ROLE_REFUSED = (
    "Everyone in the company cannot be a project admin. Give the role to a "
    "person or a group."
)

#: The two roles of a grant (``pm_project_grants.role``). NULL reads as the first.
GRANT_ROLES = ("member", "admin")

#: Each project that the member leads, and each project below one. ``UNION``
#: and not ``UNION ALL``, so a cycle in the tree ends the walk. It binds
#: ``:me``. SW-48 embeds this text in ``agent_runs.person_may_end_sql``. Do
#: not copy it (``tests/unit/test_app_ownership_seam.py``).
LED_SUBTREE_SQL = (
    "WITH RECURSIVE led AS ("
    "  SELECT id FROM pm_projects WHERE lower(lead) = :me"
    "  UNION"
    "  SELECT p.id FROM pm_projects p JOIN led ON p.parent_project_id = led.id"
    ") SELECT id FROM led"
)


def no_lead_sql(alias: str = "p") -> str:
    """True for a project row that has no lead of its own (WS-MCP SW-44).

    The walk above reads ``lower(lead) = :me``, so a NULL, empty or blank
    ``lead`` names nobody and gives no authority. This predicate reads the
    column the same way. It looks at the row only, and not at an ancestor.
    The Needs attention kind ``no_lead`` reads it (``needs_attention.py``),
    so no other module spells the lead test (§3.10 rule 1).
    """
    return f"btrim(coalesce({alias}.lead, '')) = ''"


def _me(user: Any) -> str:
    """The caller's email in lower case, or ``""`` when the context has none."""
    who = actor(user).strip().lower()
    return "" if who == "anonymous" else who


def _made_by(row: Any, me: str) -> bool:
    made = getattr(row, "created_by", None)
    if made is None and isinstance(row, dict):
        made = row.get("created_by")
    return bool(me) and str(made or "").strip().lower() == me


def _field(row: Any, name: str) -> Any:
    return row.get(name) if isinstance(row, dict) else getattr(row, name, None)


async def led_projects(db: Any, user: Any) -> frozenset[str]:
    """The ids of the projects that *user* leads, with every project below them."""
    me = _me(user)
    if not me:
        return frozenset()
    rows = (await db.execute(text(LED_SUBTREE_SQL), {"me": me})).fetchall()
    return frozenset(str(r.id) for r in rows)


# ── Members and project admins (WS-64 PJM-1, D-OP-18) ──────────────────────

#: Each project that a grant to the caller, or to a group of the caller,
#: reaches, with ``is_admin`` true when one of those grants has the role
#: ``admin``. It is ``core._VISIBLE_PROJECTS_SQL`` without its ``org`` arm, and
#: it keeps each other line of that walk: the tenant on both arms, the seal,
#: and the personal owner. So a stray grant on a personal tree, a grant on a
#: sealed tree and a grant of another organization give no right. ``UNION``
#: on ``(id, is_admin)`` ends the walk on a cycle.
#: Fence: ``tests/unit/test_project_members_r8.py``.
MEMBER_PROJECTS_SQL = """
WITH RECURSIVE named AS (
    SELECT g.project_id AS id, coalesce(g.role = 'admin', false) AS is_admin
    FROM pm_project_grants g
    JOIN pm_projects gp ON gp.id = g.project_id
    WHERE g.organization_id = CAST(:org AS uuid)
      AND gp.sealed_at IS NULL
      AND g.subject <> 'org'
      AND (lower(g.subject) = :me
           OR g.subject IN (
               SELECT 'group:' || og.slug
               FROM org_group og
               JOIN org_group_member ogm ON ogm.group_id = og.id
               JOIN app_user au ON au.id = ogm.user_id
               WHERE lower(au.email) = :me AND au.status = 'active'
                 AND og.organization_id = CAST(:org AS uuid)
                 AND au.organization_id = CAST(:org AS uuid)))
      AND (gp.personal_owner IS NULL OR lower(gp.personal_owner) = :me)
    UNION
    SELECT p.id, n.is_admin
    FROM pm_projects p
    JOIN named n ON p.parent_project_id = n.id
    WHERE p.organization_id = CAST(:org AS uuid)
      AND p.sealed_at IS NULL
      AND (p.personal_owner IS NULL OR lower(p.personal_owner) = :me)
)
SELECT id, bool_or(is_admin) AS is_admin FROM named GROUP BY id
"""

#: Each project that an ``org`` grant opens, on it or above it (PJM-3). It is
#: ``core._VISIBLE_PROJECTS_SQL`` with the ``org`` arm only, and it never
#: enters a personal tree or a sealed one. ``UNION`` ends the walk on a cycle.
OPEN_PROJECTS_SQL = """
WITH RECURSIVE open AS (
    SELECT g.project_id AS id
    FROM pm_project_grants g JOIN pm_projects gp ON gp.id = g.project_id
    WHERE g.organization_id = CAST(:org AS uuid) AND g.subject = 'org'
      AND gp.organization_id = CAST(:org AS uuid)
      AND gp.sealed_at IS NULL AND gp.personal_owner IS NULL
    UNION
    SELECT p.id FROM pm_projects p JOIN open o ON p.parent_project_id = o.id
    WHERE p.organization_id = CAST(:org AS uuid)
      AND p.sealed_at IS NULL AND p.personal_owner IS NULL
)
SELECT id FROM open
"""

#: The walk from one project up to the top, for a read that names its members.
#: It keeps the lines of :data:`MEMBER_PROJECTS_SQL`, seen from below. It stops
#: at a sealed project. ``owned_by`` is the owner of a personal project on the way:
#: from there up, a grant opens the project to that person and to nobody else.
#: So a stray grant on a personal tree never reads as a member.
MEMBERS_UP_SQL = """up AS (
    SELECT id, parent_project_id, name, lead, 0 AS depth,
           lower(personal_owner) AS owned_by
    FROM pm_projects
    WHERE id = CAST(:pid AS uuid) AND organization_id = CAST(:org AS uuid)
      AND sealed_at IS NULL
    UNION ALL
    SELECT p.id, p.parent_project_id, p.name, p.lead, up.depth + 1,
           coalesce(up.owned_by, lower(p.personal_owner))
    FROM pm_projects p JOIN up ON p.id = up.parent_project_id
    WHERE up.depth < :max_depth AND p.organization_id = CAST(:org AS uuid)
      AND p.sealed_at IS NULL
)"""

#: The active people of the organization who are a project admin of one
#: project, on it or above it. ``granted`` is true for a person with the role
#: ``admin``, or a member of a group with that role. It is false for a person
#: who is only a lead: the ``lead`` column opens nothing by itself, so rule 8
#: does not count it.
PROJECT_ADMINS_SQL = f"""
WITH RECURSIVE {MEMBERS_UP_SQL}, own_groups AS (
    SELECT id, 'group:' || slug AS subject FROM org_group
    WHERE organization_id = CAST(:org AS uuid)
), roles AS (
    SELECT g.subject, up.owned_by FROM pm_project_grants g JOIN up ON up.id = g.project_id
    WHERE g.organization_id = CAST(:org AS uuid) AND g.role = 'admin'
), who AS (
    SELECT lower(btrim(lead)) AS email, false AS granted FROM up
    WHERE nullif(btrim(lead), '') IS NOT NULL
    UNION
    SELECT lower(subject), true FROM roles
    WHERE subject NOT LIKE 'group:%' AND (owned_by IS NULL OR lower(subject) = owned_by)
    UNION
    SELECT lower(gu.email), true
    FROM roles r
    JOIN own_groups og ON og.subject = r.subject
    JOIN org_group_member ogm ON ogm.group_id = og.id
    JOIN app_user gu ON gu.id = ogm.user_id
    WHERE r.owned_by IS NULL OR lower(gu.email) = r.owned_by
)
SELECT lower(au.email) AS email, bool_or(who.granted) AS granted
FROM app_user au JOIN who ON who.email = lower(au.email)
WHERE au.status = 'active' AND au.organization_id = CAST(:org AS uuid)
GROUP BY 1 ORDER BY 1
"""


@dataclass(frozen=True)
class ProjectReach:
    """The projects where the caller is a project admin, and those where the
    caller is a member. Each admin project is a member project too."""

    admin: frozenset[str]
    member: frozenset[str]


_NO_REACH = ProjectReach(admin=frozenset(), member=frozenset())


def members_on(user: Any) -> bool:
    """Is ``PROJECT_MEMBERS_ORGS`` on for the caller's organization?"""
    return project_members_allowed(getattr(user, "organization_id", None))


async def project_reach(db: Any, user: Any) -> ProjectReach:
    """THE one read of who the caller is in each project. (D-OP-18.)

    Flag off: both sets are the led projects, so each rule that reads them is
    the rule of before, with the same one query. A page reads it once.
    """
    led = await led_projects(db, user)
    me = _me(user)
    if not me or not members_on(user):
        return ProjectReach(admin=led, member=led)
    rows = (await db.execute(
        text(MEMBER_PROJECTS_SQL), {"me": me, "org": str(user.organization_id)},
    )).fetchall()
    admin = led | {str(r.id) for r in rows if r.is_admin}
    return ProjectReach(admin=admin, member=admin | {str(r.id) for r in rows})


async def open_projects(db: Any, user: Any) -> frozenset[str]:
    """The ids of the projects that are open to everyone in the company."""
    rows = (await db.execute(
        text(OPEN_PROJECTS_SQL), {"org": str(user.organization_id)},
    )).fetchall()
    return frozenset(str(r.id) for r in rows)


#: The lead of one project and of each project above it, nearest first.
LEADS_ABOVE_SQL = f"""
WITH RECURSIVE {MEMBERS_UP_SQL}
SELECT lower(btrim(lead)) AS lead, id AS project_id, name AS project_name, depth
FROM up WHERE nullif(btrim(lead), '') IS NOT NULL ORDER BY depth
"""


async def leads_above(db: Any, organization_id: Any, project_id: Any) -> list[Any]:
    """The rows of :data:`LEADS_ABOVE_SQL`, for the members read (rule 3)."""
    return list((await db.execute(text(LEADS_ABOVE_SQL), {
        "pid": str(project_id), "org": str(organization_id),
        "max_depth": APP_WALK_MAX_DEPTH,
    })).fetchall())


async def project_admins(
    db: Any, organization_id: Any, project_id: Any, *, granted_only: bool = False,
) -> list[str]:
    """The addresses of the project admins of *project_id*, in order.

    *granted_only* leaves out a person who is only a lead, with no grant.
    """
    if not organization_id or not project_id:
        return []
    rows = (await db.execute(text(PROJECT_ADMINS_SQL), {
        "pid": str(project_id), "org": str(organization_id),
        "max_depth": APP_WALK_MAX_DEPTH,
    })).fetchall()
    return [str(r.email) for r in rows if r.granted or not granted_only]


#: Each address that a grant lets into one project, on it or above it (PJM-4):
#: a person by name, with a login or not, and each active person of a group.
#: The lead is in it (rule 3). ``org`` is not: :data:`OPEN_PROJECTS_SQL` has it.
PROJECT_PEOPLE_SQL = f"""
WITH RECURSIVE {MEMBERS_UP_SQL}, own_groups AS (
    SELECT id, 'group:' || slug AS subject FROM org_group
    WHERE organization_id = CAST(:org AS uuid)
), named AS (
    SELECT g.subject, up.owned_by FROM pm_project_grants g JOIN up ON up.id = g.project_id
    WHERE g.organization_id = CAST(:org AS uuid) AND g.subject <> 'org'
)
SELECT lower(btrim(lead)) AS email FROM up WHERE nullif(btrim(lead), '') IS NOT NULL
UNION
SELECT lower(subject) FROM named
WHERE subject NOT LIKE 'group:%' AND (owned_by IS NULL OR lower(subject) = owned_by)
UNION
SELECT lower(gu.email)
FROM named n
JOIN own_groups og ON og.subject = n.subject
JOIN org_group_member ogm ON ogm.group_id = og.id
JOIN app_user gu ON gu.id = ogm.user_id
WHERE gu.status = 'active' AND gu.organization_id = CAST(:org AS uuid)
  AND (n.owned_by IS NULL OR lower(gu.email) = n.owned_by)
"""


#: The 403 of an assign that would add a person to the project. (Rule 10.)
ASSIGN_ADD_REFUSED = "Only a project admin can add people."


@dataclass(frozen=True)
class AssignScope:
    """Who a task of one project may go to without a new member. (Rule 10.)"""

    people: frozenset[str]
    may_add: bool

    def joiners(self, user: Any, asked: Iterable[str]) -> list[str]:
        """The people of *asked* whom an assign would make members, sorted.

        Never the caller, an agent, or a free text name (a delegation to
        "Bob"), which can never be a member.
        """
        clean = {str(a).strip().lower() for a in asked} - {_me(user)}
        return sorted(
            a for a in clean - self.people if "@" in a and not a.startswith("agent:"))


async def assign_scope(db: Any, user: Any, project_id: Any) -> AssignScope | None:
    """The one answer for the picker and for each assign door. (Rule 10.)

    ``None`` when the rule does not apply: the flag is off, the project is
    open to everyone, or it is in a personal tree, which has its own guard
    (``core.assert_assignable_here``).
    """
    if not project_id or not members_on(user):
        return None
    node = {"id": str(project_id)}
    if node["id"] in await open_projects(db, user) or await in_personal_tree(db, node):
        return None
    rows = (await db.execute(text(PROJECT_PEOPLE_SQL), {
        "pid": node["id"], "org": str(user.organization_id),
        "max_depth": APP_WALK_MAX_DEPTH,
    })).fetchall()
    return AssignScope(
        people=frozenset(str(r.email) for r in rows),
        may_add=await may_write_grant(db, user, node),
    )


#: The 422 of a new role for a person who is removed. (Rule 13.)
REMOVED_REFUSED = "Removed from the organization: {who}. Invite them again first."

ACCOUNTS_SQL = """
SELECT lower(email) AS email, status FROM app_user
WHERE organization_id = CAST(:org AS uuid) AND lower(email) = ANY(:who)
ORDER BY id
"""


async def removed_among(
    db: Any, organization_id: Any, people: Iterable[Any], *, hold: bool = True,
) -> list[str]:
    """Which of *people* an admin removed from the organization. (Rule 13.)

    With *hold*, the account rows stay locked to the end of the transaction. So
    a removal waits for the new role and then ends it, or the new role waits
    for the removal and is refused. A removal locks the account and then the
    projects, so a door calls this BEFORE it locks a project. An address with
    no account keeps its rule of before. A purge deletes the account, so an
    account that vanished during the wait counts as removed.
    """
    who = sorted({str(p or "").strip().lower() for p in people} - {""})
    if not who:
        return []
    params = {"org": str(organization_id), "who": who}
    before = (await db.execute(text(ACCOUNTS_SQL), params)).fetchall()
    if not before:
        return []
    rows = before if not hold else (
        await db.execute(text(ACCOUNTS_SQL + " FOR SHARE"), params)).fetchall()
    vanished = {str(r.email) for r in before} - {str(r.email) for r in rows}
    return sorted(vanished | {str(r.email) for r in rows if r.status == "removed"})


async def removed_people(db: Any, organization_id: Any) -> list[str]:
    """Each address that an admin removed, for a list that leaves them out."""
    rows = (await db.execute(
        text("SELECT lower(email) AS email FROM app_user"
             " WHERE organization_id = CAST(:org AS uuid) AND status = 'removed'"),
        {"org": str(organization_id)},
    )).fetchall()
    return [str(r.email) for r in rows]


def refuse_removed(gone: list[str]) -> None:
    if gone:
        raise HTTPException(
            status_code=422, detail=REMOVED_REFUSED.format(who=", ".join(gone)))


async def admit_assignees(
    db: Any, user: Any, project_id: Any, added: Iterable[str], *, write: bool = True,
) -> list[dict[str, str]]:
    """Make each new assignee a member of the project, or refuse. (Rule 10.)

    Each door calls it in the transaction of the assign and before its first
    write, so the member and the assign commit together or not at all. The
    answer names each grant that it wrote, for Undo, and the person, for the
    message.

    The caller is never refused: "Assign to me" works for each person who sees
    the task. A signed agent adds nobody, and
    ``tasks._refuse_agent_assignees`` is its guard. ``user`` is ``None`` for a
    subtask that a checked move carries. With *write* false it only refuses, for
    the bulk door, which checks a task before it edits the task.
    """
    if user is None or not members_on(user) or getattr(user, "agent", None) is not None:
        return []
    asked = list(added)
    scope = await assign_scope(db, user, project_id) if asked else None
    joiners = scope.joiners(user, asked) if scope is not None else []
    if scope is None or not joiners:
        return []
    if not scope.may_add:
        who = ", ".join(joiners)
        admins = await project_admins(db, user.organization_id, project_id)
        raise HTTPException(status_code=403, detail=" ".join(filter(None, (
            f"Not in this project: {who}.", ASSIGN_ADD_REFUSED,
            f"Ask {', '.join(admins)}." if admins else "",
        ))))
    # Imported here: `core` and `activities` import this module's callers.
    from gateway.routes.projects.core import record_activity, validate_grant_subject

    subjects = [validate_grant_subject(who) for who in joiners]
    # The create and the move hold the project already. A removal locks only the
    # projects where the person has a role, and a joiner has none here. So two
    # acts cannot deadlock. A chain of three can, and Postgres then stops one.
    # The first check of the bulk door holds too. The second can still fail when a
    # removal ends a membership between them, and then nothing is written.
    refuse_removed(await removed_among(db, user.organization_id, subjects))
    if not write:
        return []
    # No `lock_grants` here. The insert only adds a `member`, so it can never
    # take the last admin (rule 8). The doors hold the project FOR SHARE, and a
    # lock upgrade would deadlock with a create of a task that waits on them.
    written: list[dict[str, str]] = []
    for subject in subjects:
        row = (await db.execute(
            text(
                "INSERT INTO pm_project_grants (project_id, subject, created_by, role) "
                "VALUES (CAST(:pid AS uuid), :subject, :who, 'member') "
                "ON CONFLICT (project_id, subject) DO NOTHING RETURNING id"
            ),
            {"pid": str(project_id), "subject": subject, "who": actor(user)},
        )).fetchone()
        if row is None:
            continue
        written.append({
            "grant_id": str(row.id), "subject": subject, "project_id": str(project_id),
        })
        await record_activity(
            db, activity_type="system", created_by=actor(user),
            project_id=str(project_id), body=f"Granted to {subject} with a task",
        )
    if written:
        # The message after the assign shows a name, not an address (PJM-8).
        # An address that the directory does not name has no `name`.
        from gateway.routes.people.core import names_of

        names = await names_of(db, [grant["subject"] for grant in written])
        for grant in written:
            if grant["subject"] in names:
                grant["name"] = names[grant["subject"]]
    return written


#: The 409 of an Undo that would take a membership in use. (PJM-4.)
GRANT_IN_USE = "This person has other work or a role in the project now."

#: Did one person get a task, not archived, in one project or beneath it since
#: *since*? A task that they held before the grant is no use of the grant.
GOT_TASKS_SQL = """
WITH RECURSIVE down AS (
    SELECT id FROM pm_projects
    WHERE id = CAST(:pid AS uuid) AND organization_id = CAST(:org AS uuid)
    UNION
    SELECT c.id FROM pm_projects c JOIN down d ON c.parent_project_id = d.id
    WHERE c.organization_id = CAST(:org AS uuid)
)
SELECT 1 FROM pm_task_assignees a
JOIN pm_tasks t ON t.id = a.task_id AND t.organization_id = CAST(:org AS uuid)
JOIN down ON down.id = t.project_id
WHERE lower(a.assignee) = lower(:who) AND a.assigned_at >= :since
  AND t.archived_at IS NULL
LIMIT 1
"""


async def got_tasks(db: Any, user: Any, project_id: Any, who: str, since: Any) -> bool:
    """Did *who* get a task of *project_id*, or of one beneath it, after *since*?"""
    return (await db.execute(text(GOT_TASKS_SQL), {
        "pid": str(project_id), "org": str(user.organization_id), "who": who, "since": since,
    })).fetchone() is not None


async def grant_lead(db: Any, user: Any, project: Any) -> None:
    """Give a new lead of *project* a grant of the role ``admin``. (Rule 3.)

    The ``lead`` column alone opens nothing, so a lead with no grant could not
    see the project. Flag off, nothing is written, as before. A person who is
    already an admin by a grant gets no second row, and a name that is not an
    active member of the organization gets none. A personal tree is private.
    """
    lead = str(_field(project, "lead") or "").strip().lower()
    if not lead or not members_on(user) or await in_personal_tree(db, project):
        return
    pid, org = str(_field(project, "id")), str(user.organization_id)
    if lead in await project_admins(db, org, pid, granted_only=True):
        return
    await db.execute(
        text(
            "INSERT INTO pm_project_grants (project_id, subject, created_by, role) "
            "SELECT CAST(:pid AS uuid), lower(au.email), :who, 'admin' FROM app_user au "
            " WHERE lower(au.email) = :lead AND au.status = 'active' "
            "   AND au.organization_id = CAST(:org AS uuid) "
            "ON CONFLICT (project_id, subject) DO UPDATE SET role = 'admin'"
        ),
        {"pid": pid, "who": actor(user), "lead": lead, "org": org},
    )


async def _record_revokes(db: Any, rows: Any, actor_email: str | None) -> int:
    """The timeline line of each grant that went, as ``DELETE .../grants`` writes."""
    for row in rows:
        await record_activity(
            db, activity_type="system", created_by=_who(actor_email),
            project_id=str(row.project_id), body=f"Revoked {row.subject}",
        )
    return len(rows)


def _who(actor_email: str | None) -> str:
    return (actor_email or "system").strip().lower()


async def drop_group_grants(
    db: Any, organization_id: Any, slug: str, *, actor_email: str | None,
) -> int:
    """Delete each project grant of a group that the caller deletes. (Rule 13.)

    A grant names the slug and not the row. So a new group with the same slug
    would get the projects, and the admin role, of the old one. The caller holds
    the group row ``FOR UPDATE``, and ``core.assert_grant_group_exists`` waits
    for it, so no grant can slip in behind this delete.
    """
    bind = {"subject": f"group:{slug}", "org": str(organization_id)}
    # The project before the grant, as in LOCK_PERSON_PROJECTS_SQL. KEY SHARE is
    # enough against a project delete. A stronger lock would deadlock with
    # `create_grant`, which holds the project and then waits for the group.
    await db.execute(
        text("SELECT id FROM pm_projects WHERE organization_id = CAST(:org AS uuid)"
             " AND id IN (SELECT project_id FROM pm_project_grants"
             "   WHERE lower(subject) = lower(:subject) AND organization_id = CAST(:org AS uuid))"
             " ORDER BY id FOR KEY SHARE"), bind,
    )
    rows = (await db.execute(
        text("DELETE FROM pm_project_grants WHERE lower(subject) = lower(:subject)"
             " AND organization_id = CAST(:org AS uuid) RETURNING project_id, subject"), bind,
    )).fetchall()
    return await _record_revokes(db, rows, actor_email)


#: The company projects that a removed person leads lose their lead. (Rule 13.)
CLEAR_LEAD_SQL = f"""
UPDATE pm_projects SET lead = NULL, updated_at = now()
WHERE lower(btrim(lead)) = :who AND organization_id = CAST(:org AS uuid)
  AND id NOT IN ({PERSONAL_TREE_SQL})
RETURNING id
"""

#: Each project that :func:`end_person_roles` writes. A delete of the project
#: holds the project row before the grant row, so a removal does too, with the
#: flag on or off. The other order is a deadlock. A revoke in Share takes this
#: order only with the flag on. A delete of a whole subtree locks the parent
#: first, so it can still meet a deadlock, and then one act rolls back.
LOCK_PERSON_PROJECTS_SQL = f"""
SELECT id FROM pm_projects
WHERE organization_id = CAST(:org AS uuid) AND id NOT IN ({PERSONAL_TREE_SQL})
  AND (lower(btrim(lead)) = :who OR id IN (
    SELECT project_id FROM pm_project_grants
    WHERE lower(subject) = :who AND organization_id = CAST(:org AS uuid)))
ORDER BY id FOR NO KEY UPDATE
"""


async def end_person_roles(
    db: Any, organization_id: Any, email: str, *, actor_email: str | None,
) -> int:
    """Take a removed person out of each company project. (Rule 13.)

    Every door that removes a person calls this in its transaction, before the
    person can come back with the same address. Answers the number of grants.

    - The grants on the person's own personal tree stay. ``seal.py`` closes
      that tree, and an unseal must give it back whole.
    - The lead is a project admin too (rule 3), so it goes as well. Only while
      the flag holds the organization: without members, the lead stays as it is
      today.
    - The timeline of each project records what went.
    """
    who = {"who": (email or "").strip().lower(), "org": str(organization_id)}
    if not who["who"]:
        return 0
    members = project_members_allowed(who["org"])
    await db.execute(text(LOCK_PERSON_PROJECTS_SQL), who)
    rows = (await db.execute(
        text("DELETE FROM pm_project_grants WHERE lower(subject) = :who"
             " AND organization_id = CAST(:org AS uuid)"
             f" AND project_id NOT IN ({PERSONAL_TREE_SQL})"
             " RETURNING project_id, subject"), who,
    )).fetchall()
    if members:
        for project in (await db.execute(text(CLEAR_LEAD_SQL), who)).fetchall():
            await record_field_change(
                db, created_by=_who(actor_email), project_id=str(project.id),
                changes=[{"field": "lead", "old": who["who"], "new": None}],
            )
    return await _record_revokes(db, rows, actor_email)


# ── The switch-over (PJM-5, §9g.4) ─────────────────────────────────────────

#: Who the switch-over adds to one open node, with the role and the reason. The
#: walk goes down from the node, and never enters a personal or a sealed tree.
#: Only an active person of the organization comes out. A lead of a project
#: below gets a row on that project, and each other row is on the node itself.
SWITCH_PEOPLE_SQL = """
WITH RECURSIVE down AS (
    SELECT id, name, lead, created_by FROM pm_projects
    WHERE id = CAST(:pid AS uuid) AND organization_id = CAST(:org AS uuid)
      AND personal_owner IS NULL AND sealed_at IS NULL
    UNION
    SELECT c.id, c.name, c.lead, c.created_by
    FROM pm_projects c JOIN down d ON c.parent_project_id = d.id
    WHERE c.organization_id = CAST(:org AS uuid)
      AND c.personal_owner IS NULL AND c.sealed_at IS NULL
), work AS (
    SELECT t.id, t.created_by, t.created_at, t.archived_at, s.category
    FROM pm_tasks t JOIN down ON down.id = t.project_id
    LEFT JOIN pm_task_statuses s ON s.id = t.status_id
    WHERE t.organization_id = CAST(:org AS uuid)
), who AS (
    SELECT id AS project_id, lower(btrim(lead)) AS email, 'admin' AS role, 'leads it' AS why
    FROM down WHERE nullif(btrim(lead), '') IS NOT NULL
    UNION
    SELECT id, lower(btrim(created_by)), 'admin', 'made the project'
    FROM down WHERE id = CAST(:pid AS uuid)
    UNION
    SELECT CAST(:pid AS uuid), lower(created_by), 'member', 'made a task'
    FROM work WHERE created_at >= now() - make_interval(days => :days)
    UNION
    SELECT CAST(:pid AS uuid), lower(a.assignee), 'member',
           CASE WHEN w.archived_at IS NULL AND w.category NOT IN ('done', 'cancelled')
                THEN 'holds an open task' ELSE 'got a task' END
    FROM pm_task_assignees a JOIN work w ON w.id = a.task_id
    WHERE a.assigned_at >= now() - make_interval(days => :days)
       OR (w.archived_at IS NULL AND w.category NOT IN ('done', 'cancelled'))
    UNION
    SELECT CAST(:pid AS uuid), lower(c.created_by), 'member', 'commented'
    FROM pm_activities c JOIN work w ON w.id = c.task_id
    WHERE c.type = 'comment' AND c.deleted_at IS NULL
      AND c.created_at >= now() - make_interval(days => :days)
)
SELECT who.project_id, p.name AS project_name, who.email, who.role, who.why
FROM who JOIN pm_projects p ON p.id = who.project_id
JOIN app_user au ON lower(au.email) = who.email
WHERE au.status = 'active' AND au.organization_id = CAST(:org AS uuid)
"""

#: Each project of a personal or a sealed tree, down to the last level. The
#: switch-over reads none of them and writes none of them.
CLOSED_TREES_SQL = """
WITH RECURSIVE shut AS (
    SELECT id FROM pm_projects WHERE organization_id = CAST(:org AS uuid)
      AND (personal_owner IS NOT NULL OR sealed_at IS NOT NULL)
    UNION
    SELECT c.id FROM pm_projects c JOIN shut s ON c.parent_project_id = s.id
    WHERE c.organization_id = CAST(:org AS uuid)
) SELECT id FROM shut
"""

#: The company projects whose lead is a removed person. (Rule 13, old rows.)
STALE_LEADS_SQL = f"""
SELECT p.id, p.name, lower(btrim(p.lead)) AS email
FROM pm_projects p JOIN app_user au ON lower(au.email) = lower(btrim(p.lead))
WHERE p.organization_id = CAST(:org AS uuid) AND p.id NOT IN ({CLOSED_TREES_SQL})
  AND au.organization_id = CAST(:org AS uuid) AND au.status = 'removed'
ORDER BY p.name, p.id
"""

CLEAR_STALE_LEAD_SQL = """
UPDATE pm_projects SET lead = NULL, updated_at = now()
WHERE id = CAST(:pid AS uuid) AND organization_id = CAST(:org AS uuid)
"""

#: Every company project, in the lock order of :data:`LOCK_PERSON_PROJECTS_SQL`.
LOCK_SWITCH_PROJECTS_SQL = """
SELECT id FROM pm_projects WHERE organization_id = CAST(:org AS uuid)
  AND personal_owner IS NULL ORDER BY id FOR NO KEY UPDATE
"""



async def end_stale_role(
    db: Any, organization_id: Any, project_id: str, subject: str, *,
    lead: bool, actor_email: str,
) -> None:
    """End one old role that the switch-over listed, and no other one. (§9g.4.)

    :func:`end_person_roles` ends the roles of one person in each project, also
    in a sealed one. The switch-over must write only what its list says, so it
    names the project here. The caller holds the project row.
    """
    bind = {"org": str(organization_id), "pid": project_id}
    if lead:
        await db.execute(text(CLEAR_STALE_LEAD_SQL), bind)
        await record_field_change(
            db, created_by=_who(actor_email), project_id=project_id,
            changes=[{"field": "lead", "old": subject, "new": None}],
        )
        return
    rows = (await db.execute(
        text("DELETE FROM pm_project_grants WHERE project_id = CAST(:pid AS uuid)"
             " AND subject = :subject AND organization_id = CAST(:org AS uuid)"
             " RETURNING project_id, subject"), {**bind, "subject": subject},
    )).fetchall()
    await _record_revokes(db, rows, actor_email)


LOCK_PROJECTS_SQL = """
SELECT id FROM pm_projects WHERE organization_id = CAST(:org AS uuid)
  AND id = ANY(CAST(:ids AS uuid[])) ORDER BY id FOR NO KEY UPDATE
"""


async def grant_creator(db: Any, organization_id: Any, project_id: Any, who: str) -> None:
    """The first project admin of a new node: the person who makes it. (Rule 11.)

    Only while the flag holds the organization. The importer has no caller
    context, so this takes the organization and not a user.
    """
    if not who or who == "anonymous" or not project_members_allowed(str(organization_id)):
        return
    await db.execute(
        text("INSERT INTO pm_project_grants (project_id, subject, created_by, role)"
             " VALUES (CAST(:pid AS uuid), :who, :who, 'admin')"
             " ON CONFLICT (project_id, subject) DO UPDATE SET role = 'admin'"),
        {"pid": str(project_id), "who": who.strip().lower()},
    )


async def _is_admin_of(
    db: Any, user: Any, project_id: Any, reach: ProjectReach | None,
) -> bool:
    if not project_id:
        return False
    return str(project_id) in (reach or await project_reach(db, user)).admin


async def _is_member_of(
    db: Any, user: Any, project_id: Any, reach: ProjectReach | None,
) -> bool:
    if not project_id:
        return False
    return str(project_id) in (reach or await project_reach(db, user)).member


async def may_edit_statuses(
    db: Any, user: Any, project_id: Any, *, reach: ProjectReach | None = None,
) -> bool:
    """May *user* change the status set that *project_id* owns or will own?

    An org admin may. With the flag on, a member of *project_id* may too. The
    caller names the OWNER of the set for a write of a lane, and the project
    itself for a switch of its set, because a switch changes that project.
    """
    if can_manage_settings(user):
        return True
    return members_on(user) and await _is_member_of(db, user, project_id, reach)


def status_edit_refusal(user: Any) -> str:
    """The words of the 403 of a status write, for the caller's org."""
    return STATUS_EDIT_REFUSED if members_on(user) else SETTINGS_REFUSAL


async def assert_may_edit_statuses(db: Any, user: Any, project_id: Any) -> None:
    """403 with :func:`status_edit_refusal`, or return. After the load."""
    if not await may_edit_statuses(db, user, project_id):
        raise HTTPException(status_code=403, detail=status_edit_refusal(user))


def task_delete_refusal(user: Any) -> str:
    return TASK_DELETE_REFUSED_MEMBERS if members_on(user) else TASK_DELETE_REFUSED


def project_delete_refusal(user: Any) -> str:
    return PROJECT_DELETE_REFUSED_MEMBERS if members_on(user) else PROJECT_DELETE_REFUSED


async def assert_may_archive_project(db: Any, user: Any, project: Any) -> None:
    """403 with :data:`PROJECT_ARCHIVE_REFUSED`, or return. (D-OP-18.)

    Flag off, a view is enough, as before. On, the rule is the rule of the
    project delete. The owner of a personal tree files their own areas.
    """
    if not members_on(user) or await may_delete_project(db, user, project):
        return
    if await personal_tree_owner(db, project) == _me(user) != "":
        return
    raise HTTPException(status_code=403, detail=PROJECT_ARCHIVE_REFUSED)


def grant_role(user: Any, subject: str, role: Any) -> str | None:
    """The role that a grant write stores, or ``None`` to keep the stored one.

    Flag off, a role in the body is not read, as before. An ``org`` grant
    takes no ``admin`` (422), and neither does a word outside the two roles.
    """
    if not members_on(user) or role is None:
        return None
    wanted = str(role).strip().lower()
    if wanted not in GRANT_ROLES:
        raise HTTPException(status_code=422, detail="A role is 'member' or 'admin'.")
    if subject == "org" and wanted == "admin":
        raise HTTPException(status_code=422, detail=ORG_ROLE_REFUSED)
    return wanted


async def lock_grants(db: Any, user: Any, project_id: Any) -> None:
    """Serialize the grant writes of one project. (Rule 8.)

    Two project admins who leave at the same moment must not both read the
    other one as still there. ``NO KEY`` lets an insert of a task go on.
    """
    if members_on(user):
        await db.execute(
            text("SELECT id FROM pm_projects WHERE id = CAST(:pid AS uuid)"
                 " FOR NO KEY UPDATE"),
            {"pid": str(project_id)},
        )


async def assert_admin_remains(db: Any, user: Any, project_id: Any, was: Any) -> None:
    """409 with :data:`LAST_ADMIN_REFUSED` when the write that just ran took
    the last project admin away. The raise rolls the write back. (Rule 8.)

    *was* is the role that the row held before. Only the loss of an ``admin``
    counts, and an org admin may still do it.
    """
    if was != "admin" or not members_on(user) or can_manage_settings(user):
        return
    if not await project_admins(db, user.organization_id, project_id, granted_only=True):
        raise HTTPException(status_code=409, detail=LAST_ADMIN_REFUSED)


async def _leads(db: Any, user: Any, project_id: Any, led: frozenset[str] | None) -> bool:
    if not project_id:
        return False
    if led is None:
        led = await led_projects(db, user)
    return str(project_id) in led


# ── Own apps (WS-MCP SW-45, agent_coordination.md §3.10.1) ──────────────────
#
# A member's own apps are the projects where the member may write a grant
# WITHOUT a role: the lead of the project or of an ancestor.
# ``can_manage_settings`` is a role, and a role does not count. A project
# admin (``pm_project_grants.role``, PJM-1) does not answer for the app, so
# that role makes no own app (D-OP-18). This module is the one reader of
# ``pm_projects.lead`` (``tests/unit/test_app_ownership_seam.py``).

#: The deepest walk of the two SQL texts below. A cycle in the tree ends there.
APP_WALK_MAX_DEPTH = 64

#: Each project of :data:`LED_SUBTREE_SQL`, with ``app_id``: the nearest
#: project at or above it that the member leads. A nested lead resets
#: ``app_id``, so the shallowest row of an id holds its nearest app. The lead
#: compare is ``lower(btrim(lead))``, as in :data:`APP_LEADS_SQL`, so a lead
#: that is stored with a space gives the same answer in both.
OWN_APPS_SQL = (
    "WITH RECURSIVE own AS ("
    "  SELECT id, id AS app_id, 0 AS depth FROM pm_projects WHERE lower(btrim(lead)) = :me"
    "  UNION ALL"
    "  SELECT p.id,"
    "         CASE WHEN lower(btrim(coalesce(p.lead, ''))) = :me THEN p.id ELSE own.app_id END,"
    "         own.depth + 1"
    "    FROM pm_projects p JOIN own ON p.parent_project_id = own.id"
    "   WHERE own.depth < :max_depth"
    ") SELECT DISTINCT ON (id) id, app_id FROM own ORDER BY id, depth"
)

#: The leads of one project and of each ancestor, nearest first. A blank
#: lead is no lead.
APP_LEADS_SQL = (
    "WITH RECURSIVE up AS ("
    "  SELECT id, parent_project_id, lead, 0 AS depth FROM pm_projects"
    "   WHERE id = CAST(:pid AS uuid)"
    "  UNION ALL"
    "  SELECT p.id, p.parent_project_id, p.lead, up.depth + 1"
    "    FROM pm_projects p JOIN up ON p.id = up.parent_project_id"
    "   WHERE up.depth < :max_depth"
    ") SELECT id, lower(btrim(lead)) AS lead FROM up"
    "   WHERE nullif(btrim(lead), '') IS NOT NULL ORDER BY depth"
)


async def own_apps(db: Any, user: Any) -> dict[str, str]:
    """Each project in the member's own apps, with the id of its nearest app.

    The keys are the subtree of :func:`led_projects`. The value is the
    nearest project at or above the key that the member leads, which is the
    ``app_project`` of a ``my_work`` row. Empty for a caller with no email.
    """
    me = _me(user)
    if not me:
        return {}
    rows = (await db.execute(
        text(OWN_APPS_SQL), {"me": me, "max_depth": APP_WALK_MAX_DEPTH},
    )).fetchall()
    return {str(r.id): str(r.app_id) for r in rows}


async def app_owner(db: Any, user: Any, project_id: Any,
                    vis: Any = None) -> tuple[str | None, bool]:
    """``(lead, own)`` for the app of *project_id*. (SW-45.)

    *lead* is the lead of the nearest project at or above *project_id* that
    has one, in lower case. It is the first addressee of a routing note
    (§3.10.1). It is ``None`` when no project on the path has a lead, or when
    *vis* is given and that project is outside it. A connection that is
    pinned to a child project does not read the lead of a parent outside its
    pins (review P2). *own* is True when *user* leads the project or an
    ancestor. No role counts, on the member or on a grant. *own*
    reads the whole path, because it is a fact about the member.
    """
    if not project_id:
        return None, False
    rows = (await db.execute(
        text(APP_LEADS_SQL),
        {"pid": str(project_id), "max_depth": APP_WALK_MAX_DEPTH},
    )).fetchall()
    leads = [str(r.lead) for r in rows]
    me = _me(user)
    own = bool(me) and me in leads
    if not rows:
        return None, own
    lead: str | None = leads[0]
    if vis is not None and not await project_visible(db, vis, rows[0].id):
        lead = None
    return lead, own


async def project_visible(db: Any, vis: Any, project_id: Any) -> bool:
    """True when *vis* can see the project *project_id*. (SW-45.)"""
    found = (await db.execute(
        text("SELECT 1 FROM pm_projects WHERE id = CAST(:vis_pid AS uuid)"
             f" AND {vis.project_clause('id')}"),
        {"vis_pid": str(project_id), **vis.params},
    )).fetchone()
    return found is not None


def made_by_member(row: Any, user: Any) -> bool:
    """True when *user* created *row*, a task or a project row. (SW-45.)

    The compare of the delete rule (D-OP-12): ``created_by`` and the session
    email, trimmed and in lower case. A caller with no email made nothing.
    """
    return _made_by(row, _me(user))


async def in_own_personal_tree(db: Any, user: Any, project_id: Any) -> bool:
    """True when *project_id* is in the personal tree of *user*. (SW-45.)

    The root of the tree and each Area below it count. The answer is
    :func:`personal_tree_owner`, the one walk of a personal tree, so a team
    node below the tree is not in it.
    """
    me = _me(user)
    if not me or not project_id:
        return False
    return await personal_tree_owner(db, {"id": str(project_id)}) == me


async def may_delete_task(
    db: Any, user: Any, task: Any, *, reach: ProjectReach | None = None,
) -> bool:
    """May *user* delete *task*, a row of ``pm_tasks``? (D-OP-12, D-OP-18.)

    The two cheap arms go first, so a creator or an admin costs no query.
    *reach* is :func:`project_reach`, when the caller already read it for a page.
    """
    if can_manage_settings(user) or _made_by(task, _me(user)):
        return True
    return await _is_member_of(db, user, _field(task, "project_id"), reach)


async def may_delete_project(
    db: Any, user: Any, project: Any, *, reach: ProjectReach | None = None,
) -> bool:
    """May *user* delete *project*, a row of ``pm_projects``? (D-OP-12.)"""
    if can_manage_settings(user) or _made_by(project, _me(user)):
        return True
    return await _is_admin_of(db, user, _field(project, "id"), reach)


async def may_write_grant(
    db: Any, user: Any, project: Any, *, reach: ProjectReach | None = None,
) -> bool:
    """May *user* add or remove a grant on *project*? (D-OP-11, D-OP-18.)

    The ``created_by`` column does NOT give this. A lead, a Projects admin
    and, with the flag on, a project admin do.
    """
    if can_manage_settings(user):
        return True
    return await _is_admin_of(db, user, _field(project, "id"), reach)


async def in_personal_tree(db: Any, project: Any) -> bool:
    """Is *project* a node of a member's personal tree? (WS-64 OP-6b.)

    The same line that ``core.assert_move_keeps_privacy`` holds for a move:
    a personal tree is private, whoever acts. The answer is
    :func:`personal_tree_owner`, so a team node that migration 297 kept
    unstamped under a private tree is NOT in it (task #304, fix round 2).
    """
    return bool(await personal_tree_owner(db, project))


async def grant_write_refusal(db: Any, user: Any, project: Any) -> str:
    """The 403 words of a grant write on *project*, or ``""`` when it may go.

    THE one answer for both grant routes and for the ``can_write_grants``
    flag. A personal tree is refused first and for everyone, the owner and a
    Projects admin too. Then :func:`may_write_grant` decides.
    """
    if await in_personal_tree(db, project):
        return PERSONAL_GRANT_REFUSED
    if not await may_write_grant(db, user, project):
        return GRANT_WRITE_REFUSED_MEMBERS if members_on(user) else GRANT_WRITE_REFUSED
    return ""


async def personal_tree_owner(db: Any, project: Any) -> str:
    """The lower-case owner of the personal tree that holds *project*, or ``""``.

    A row that carries ``personal_owner`` answers without a query. Else
    ``core.personal_tree_owner`` walks up, the ONE walk with the stop rule of
    migration 297. This function only adapts a row to it.
    """
    own = str(_field(project, "personal_owner") or "").strip()
    if own:
        return own.lower()
    pid = _field(project, "id")
    if not pid:
        return ""
    return await _tree_owner(db, str(pid)) or ""


def _own_email_grant(user: Any, subject: Any) -> bool:
    """Is *subject* the caller's own address, written by the caller?

    ``False`` with the flag off, so Join and Leave do not exist there. A signed
    agent never joins or leaves for its member (rule 9).
    """
    me = _me(user)
    return (
        bool(me) and members_on(user) and getattr(user, "agent", None) is None
        and str(subject or "").strip().lower() == me
    )


async def assert_may_add_grant(
    db: Any, user: Any, project: Any, subject: str, role: Any,
) -> None:
    """403 or return, for a new grant to *subject* on *project*.

    It is :func:`assert_may_write_grant`, with one more way in: **Join**
    (WS-64 PJM-3, rule 9). A person may add their own address as a member
    where an ``org`` grant opens the project. They can see it already, so the
    grant opens nothing new. It never makes a project admin, and it never
    enters a personal tree, because :func:`open_projects` holds none.
    """
    if _own_email_grant(user, subject) and role in (None, "member") and (
        str(_field(project, "id")) in await open_projects(db, user)
    ):
        return
    await assert_may_write_grant(db, user, project)


async def assert_may_revoke_grant(db: Any, user: Any, project: Any, subject: str) -> None:
    """403 or return, for a revoke of the grant to *subject* on *project*.

    Outside a personal tree this is :func:`assert_may_write_grant`. Inside one,
    a revoke can only make the tree MORE private, so it is not refused like a
    grant (OP-6b review round 2): the owner's own grant never goes, and any
    other grant (a stray one written before OP-6b) may be removed by the
    owner, a lead or a Projects admin.
    """
    owner = await personal_tree_owner(db, project)
    if not owner:
        # PJM-3 (rule 9): Leave. The removal of one's own access takes nothing
        # from another person. ``assert_admin_remains`` keeps rule 8.
        if not _own_email_grant(user, subject):
            await assert_may_write_grant(db, user, project)
        return
    if str(subject or "").strip().lower() == owner:
        raise HTTPException(status_code=403, detail=PERSONAL_GRANT_REFUSED)
    if _me(user) == owner or await may_write_grant(db, user, project):
        return
    raise HTTPException(status_code=403, detail=GRANT_WRITE_REFUSED)


#: D-OP-14. The rule of a task move IS the rule of a task delete, so the
#: two are one function and the ``can_delete`` flag answers both.
may_move_task = may_delete_task


async def assert_may_move_task(db: Any, user: Any, task: Any) -> None:
    """403 with :data:`TASK_MOVE_REFUSED`, or return. (D-OP-14.)"""
    if not await may_move_task(db, user, task):
        raise HTTPException(
            status_code=403,
            detail=TASK_MOVE_REFUSED_MEMBERS if members_on(user) else TASK_MOVE_REFUSED,
        )


async def assert_may_move_project(db: Any, user: Any, project: Any) -> None:
    """403 with :data:`PROJECT_MOVE_REFUSED`, or return. (D-OP-14.)

    The caller calls this only for a re-parent. A reorder under the same
    parent changes nobody's view.
    """
    if not await may_write_grant(db, user, project):
        raise HTTPException(
            status_code=403,
            detail=PROJECT_MOVE_REFUSED_MEMBERS if members_on(user) else PROJECT_MOVE_REFUSED,
        )


def _same_person(a: Any, b: Any) -> bool:
    return str(a or "").strip().lower() == str(b or "").strip().lower()


async def assert_may_change_lead(
    db: Any, user: Any, project: Any, values: dict[str, Any],
) -> None:
    """A PATCH that changes ``lead`` needs :func:`may_write_grant`.

    A body that sends the lead the row already has changes nothing, so it
    passes. A ``null`` clears the lead, and that is a change.
    """
    if "lead" not in values or _same_person(values["lead"], _field(project, "lead")):
        return
    if not await may_write_grant(db, user, project):
        raise HTTPException(
            status_code=403,
            detail=LEAD_WRITE_REFUSED_MEMBERS if members_on(user) else LEAD_WRITE_REFUSED,
        )
    refuse_removed(await removed_among(db, user.organization_id, [values["lead"]]))


async def assert_may_name_lead(
    db: Any, user: Any, parent: Any | None, lead: Any,
) -> None:
    """A new project that names *lead*. *parent* is ``None`` for a new root.

    Under a parent, the caller needs :func:`may_write_grant` on the parent.
    A new root passes when the lead is the creator, because a member may
    lead the space they create. Any other lead of a new root needs a
    Projects admin, because no project above it has a lead to ask.
    """
    if not str(lead or "").strip():
        return
    if parent is None:
        if _same_person(lead, _me(user)) or can_manage_settings(user):
            return
        raise HTTPException(status_code=403, detail=LEAD_ROOT_REFUSED)
    if not await may_write_grant(db, user, parent):
        raise HTTPException(status_code=403, detail=(
            LEAD_CREATE_REFUSED_MEMBERS if members_on(user) else LEAD_CREATE_REFUSED))


async def assert_may_delete_task(db: Any, user: Any, task: Any) -> None:
    """403 with :func:`task_delete_refusal`, or return."""
    if not await may_delete_task(db, user, task):
        raise HTTPException(status_code=403, detail=task_delete_refusal(user))


def may_delete_update(user: Any, update: Any) -> bool:
    """May *user* delete *update*, a row of ``pm_project_updates``? (LP-1a.)

    The author, or a member who may manage Projects settings
    (``core.can_manage_settings``), as for a task. A lead who did not write
    the update may not delete it: an update is the author's own statement.
    No query, so a list can ask it for each row.
    """
    me = _me(user)
    return can_manage_settings(user) or (bool(me) and _same_person(_field(update, "author"), me))


def assert_may_delete_update(user: Any, update: Any) -> None:
    """403 with :data:`UPDATE_DELETE_REFUSED`, or return."""
    if not may_delete_update(user, update):
        raise HTTPException(status_code=403, detail=UPDATE_DELETE_REFUSED)


async def assert_may_delete_project(db: Any, user: Any, project: Any) -> None:
    """403 with :func:`project_delete_refusal`, or return."""
    if not await may_delete_project(db, user, project):
        raise HTTPException(status_code=403, detail=project_delete_refusal(user))


async def assert_may_write_grant(db: Any, user: Any, project: Any) -> None:
    """403 with :data:`PERSONAL_GRANT_REFUSED` on a personal tree, or with
    :data:`GRANT_WRITE_REFUSED`, or return. (:func:`grant_write_refusal`.)"""
    refused = await grant_write_refusal(db, user, project)
    if refused:
        raise HTTPException(status_code=403, detail=refused)


#: The 403 of a guidance write by a member who is not a lead (WS-MCP SW-31a).
GUIDANCE_WRITE_REFUSED = (
    "Only the project lead or a Projects admin can change the agent guidance of this project."
)

#: The 403 of a guidance write on a personal tree. A personal space is not
#: shared, so no org rule for agents belongs there (SW-31a, as D-OP-2).
PERSONAL_GUIDANCE_REFUSED = (
    "A personal space has no shared guidance for agents. Write the guidance on a team project."
)


async def guidance_write_refusal(db: Any, user: Any, project: Any) -> str:
    """The 403 words of a guidance write on *project*, or ``""`` when it may go.

    SW-31a. The write floor of guidance is the write floor of a grant
    (:func:`may_write_grant`): a lead of the project or of an ancestor, and a
    ``projects:settings:write`` holder. No second rule exists. A personal tree
    is refused first and for everyone, as :func:`grant_write_refusal` does.
    """
    if await in_personal_tree(db, project):
        return PERSONAL_GUIDANCE_REFUSED
    if not await may_write_grant(db, user, project):
        return GUIDANCE_WRITE_REFUSED_MEMBERS if members_on(user) else GUIDANCE_WRITE_REFUSED
    return ""


async def assert_may_write_guidance(db: Any, user: Any, project: Any) -> None:
    """403 with the words of :func:`guidance_write_refusal`, or return."""
    refused = await guidance_write_refusal(db, user, project)
    if refused:
        raise HTTPException(status_code=403, detail=refused)


#: The 403 of an approve of agent work by a member who may not decide
#: (WS-MCP SW-18a).
AGENT_REVIEW_REFUSED = (
    "Only the reviewer of this task or the project lead can approve the agent's work."
)


async def may_approve_agent_work(db: Any, user: Any, task: Any) -> bool:
    """May *user* approve the agent work that waits on *task*? (SW-18a.)

    The named reviewer (``pm_tasks.agent_reviewer``, compared without case),
    or a lead of the task's project or of an ancestor. A signed agent never
    may, whoever its member is: a person accepts the work. The cheap arm
    goes first, so the reviewer costs no query.
    """
    if getattr(user, "agent", None) is not None:
        return False
    me = _me(user)
    if not me:
        return False
    if _same_person(_field(task, "agent_reviewer"), me):
        return True
    return await _leads(db, user, _field(task, "project_id"), None)


async def assert_may_approve_agent_work(db: Any, user: Any, task: Any) -> None:
    """403 with :data:`AGENT_REVIEW_REFUSED`, or return. (SW-18a.)"""
    if not await may_approve_agent_work(db, user, task):
        raise HTTPException(status_code=403, detail=AGENT_REVIEW_REFUSED)


async def attach_can_write_grants(db: Any, user: Any, row: dict[str, Any]) -> dict[str, Any]:
    """Set ``can_write_grants`` on one project row, through :func:`may_write_grant`.

    WS-64 OP-6b. The chat reads it from ``GET /projects/nodes/{id}`` and
    refuses before its grant card where it is false. A row with the flag
    false also carries ``grant_refusal``, the words of the 403, which the chat
    quotes. The chat holds no copy of the rule, and the route still decides.
    """
    refused = await grant_write_refusal(db, user, row)
    row["can_write_grants"] = not refused
    if refused:
        row["grant_refusal"] = refused
    return row


async def attach_can_delete(
    db: Any, user: Any, rows: list[dict[str, Any]], *, kind: str,
) -> list[dict[str, Any]]:
    """Set ``can_delete`` on each row, through the rule above. One query.

    *kind* is ``"task"`` or ``"project"``. The app hides Delete where the
    flag is false, and the chat refuses before its card. Neither has a copy
    of the rule. A row with ``can_delete`` false also carries
    ``delete_refusal``, the words of the 403, which the chat quotes.
    """
    if kind not in ("task", "project"):
        raise ValueError(f"unknown kind {kind!r}")
    if not rows:
        return rows
    check = may_delete_task if kind == "task" else may_delete_project
    me = _me(user)
    # The reach is read once for the page, and only when a row needs it.
    reach = _NO_REACH
    if not can_manage_settings(user) and any(not _made_by(r, me) for r in rows):
        reach = await project_reach(db, user)
    words = task_delete_refusal(user) if kind == "task" else project_delete_refusal(user)
    for row in rows:
        row["can_delete"] = await check(db, user, row, reach=reach)
        if not row["can_delete"]:
            # The 403's own words, so the chat quotes the server and holds
            # no copy of who may act.
            row["delete_refusal"] = words
    return rows


async def may_convert_node(
    db: Any, user: Any, project: Any, *,
    reach: ProjectReach | None = None, walk: bool = True,
) -> bool:
    """May *user* turn the folder *project* into a project? (D-OP-16.)

    The grant rule (:func:`may_write_grant`), because a conversion changes
    the shape of the tree. The owner of a personal tree may also convert a
    folder in their own tree. The cheap arms go first.

    *walk* False reads the row's own ``personal_owner`` column and makes no
    query. A tree read uses it, because migration 297 and ``create_node``
    stamp each node of a personal tree. The single-node routes keep the walk.
    """
    if await may_write_grant(db, user, project, reach=reach):
        return True
    me = _me(user)
    if not me:
        return False
    if not walk:
        return str(_field(project, "personal_owner") or "").strip().lower() == me
    return await personal_tree_owner(db, project) == me


def _convert_refusal(user: Any) -> str:
    return CONVERT_REFUSED_MEMBERS if members_on(user) else CONVERT_REFUSED


async def assert_may_convert_node(db: Any, user: Any, project: Any) -> None:
    """403 with :data:`CONVERT_REFUSED`, or return. (D-OP-16.)"""
    if not await may_convert_node(db, user, project):
        raise HTTPException(status_code=403, detail=_convert_refusal(user))


async def attach_can_convert(
    db: Any, user: Any, rows: list[dict[str, Any]], *, walk: bool = True,
) -> list[dict[str, Any]]:
    """Set ``can_convert`` on each row, through :func:`may_convert_node`.

    WS-64 OP-10. Only a folder converts, so a project row reads false. A
    folder row that the member may not convert also carries
    ``convert_refusal``, the words of the 403, which the chat quotes. The
    app shows "Convert to project" only where the flag is true. The reach
    is read once for the page.

    *walk* goes to :func:`may_convert_node`. A page of rows passes False and
    carries ``personal_owner`` on each row, so the page costs one query and
    not one walk per folder (OP-10 fix round 1).
    """
    folders = [r for r in rows if str(_field(r, "kind") or "project") == "folder"]
    reach = _NO_REACH
    if folders and not can_manage_settings(user):
        reach = await project_reach(db, user)
    for row in rows:
        row["can_convert"] = False
    for row in folders:
        row["can_convert"] = await may_convert_node(
            db, user, row, reach=reach, walk=walk,
        )
        if not row["can_convert"]:
            row["convert_refusal"] = _convert_refusal(user)
    return rows
