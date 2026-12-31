"""The read rule of a team channel run: ``channel_read_scope`` (CH-TEAM-1b).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-1,
"The read rule", and §19.1b (D-CHT-1, D-CHT-2). ``front_office_apps.md``
§2.7 rule 3. Task 5124.

:func:`channel_read_scope` is the ONE read rule of a channel run. No other
code decides what a channel run may read. A record passes only when all
four are true:

* The reader can open it with the reader's own read. The reader is the asker
  of a tag run, or the ``run_as`` member of a workflow post (D-CHT-2). A
  task also needs ``feature:projects``, the gate of the Projects router.
  With no such grant, the scope holds no project and no reason (task 6073).
* The bound ``group:<slug>`` can read it. That read comes from
  ``group_read.bound_group_read``, and this module keeps no copy of it.
* The policy of the channel names its project, its app and its kind
  (``policy.read_policy``). A CRM row keeps only its id, its title
  (``policy.TITLE_FIELDS``) and the fields that the policy names.
* The channel is not paused (``audience.channel_audience``).

A channel with no policy row reads nothing (D-CHT-1). A paused channel reads
nothing. A reader who is not an active member of the channel's org reads
nothing.

Rules that must stay true:

* The read never calls ``resolve_session_access`` (D-CHT-2). The reader's
  own read comes from ``routes/projects/core.resolve_visibility_for`` and
  ``routes/crm/access.crm_access_for``. Each reads the grant tables, with no
  fall back to the access of an actor.
* Each read runs in the caller's tenant session, and each statement names
  the bound org beside RLS. No function takes an org from its arguments.
* The scope that :func:`channel_read_scope` gives is data. Its methods make
  no read, so a tool can ask it about each row. :func:`reads_record` reads
  the record again, for the send check (D-CHT-3).
* :func:`asker_opens_record` is the asker check of the hand-off (FO-43c,
  rule 3b). It reads ONLY the asker's own read, with no policy cut and no
  group cut. It never calls ``resolve_session_access`` either.

Fences: ``tests/unit/test_team_channel_read_scope_r8.py`` (R8 and hermetic)
and ``tests/unit/test_team_channel_private_part_r8.py`` (the asker check).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text

from gateway.team_channels.audience import channel_audience
from gateway.team_channels.group_read import bound_group_read
from gateway.team_channels.policy import (
    CRM_KINDS,
    TITLE_FIELDS,
    action_allowed,
    crm_core_fields,
    group_projects,
    read_policy,
)
from gateway.team_channels.store import _BOUND_ORG, _channel_uuid

#: Why a scope reads nothing. None in :attr:`ChannelReadScope.reason` means
#: that the scope reads what its sets hold.
NO_CHANNEL = "no_channel"
NO_POLICY = "no_policy"
NO_GROUP = "no_group"
NO_READER = "reader_not_in_org"
#: The prefix of a pause. ``audience.PAUSE_ARCHIVED`` or
#: ``audience.PAUSE_OUTSIDER`` follows it.
PAUSED = "paused:"

#: The kind of a task reference. A CRM reference takes its kind from
#: ``policy.CRM_KINDS``.
TASK_KIND = "task"

#: The id of one task in the bound org, and its project.
_TASK_PROJECT_SQL = f"""
SELECT project_id::text AS project_id
  FROM pm_tasks
 WHERE id = CAST(:rid AS uuid)
   AND organization_id = {_BOUND_ORG}
"""

#: The org that the session binds, as text, or NULL.
_BOUND_ORG_SQL = f"SELECT {_BOUND_ORG}::text AS org"

#: One CRM record in the bound org. The table name comes from
#: ``routes/crm/core.ENTITIES``, never from caller text.
_CRM_RECORD_SQL = """
SELECT 1
  FROM {table}
 WHERE id = CAST(:rid AS uuid)
   AND organization_id = {bound}
"""


@dataclass(frozen=True)
class ChannelReadScope:
    """What one channel run may read, for one reader. It is data.

    ``projects`` holds the projects that the policy names and that both the
    bound group and the reader can read. It is empty when the reader holds
    no ``feature:projects``. ``crm_kinds`` holds the kinds that
    the policy names, when both the group and the reader can read the CRM.
    ``fields`` holds, for each of those kinds, the fields that the policy
    names. ``actions`` holds the actions that the policy names and that
    ``policy.action_allowed`` admits for its scope (FO-43c-2a). A scope with
    a reason holds no action. An action is no read: the run gets the write
    tool of an action only through ``run_tools.write_tool_admitted``.
    """

    channel_id: str
    reader: str
    participants_version: int
    reason: str | None
    group_subject: str = ""
    projects: frozenset[str] = frozenset()
    crm_kinds: frozenset[str] = frozenset()
    fields: Mapping[str, frozenset[str]] = field(default_factory=dict)
    actions: frozenset[str] = frozenset()
    #: True while a guest is in the channel (D241.13). The scope then reads no
    #: record and holds no action, and it has no reason: a post may go out.
    guest: bool = False

    @property
    def paused(self) -> bool:
        """True when the audience pauses the channel."""
        return bool(self.reason and self.reason.startswith(PAUSED))

    @property
    def reads_nothing(self) -> bool:
        """True when no record can pass."""
        return self.reason is not None or not (self.projects or self.crm_kinds)

    def reads_crm(self, kind: str) -> bool:
        """True when a record of the CRM kind *kind* can pass."""
        return self.reason is None and kind in self.crm_kinds

    def crm_row(self, kind: str, row: Mapping[str, Any]) -> dict[str, Any] | None:
        """*row* cut to its id, its title and the named fields, or None.

        A row with no uuid id never passes, because the send check could
        not read it again.
        """
        if not self.reads_crm(kind) or not isinstance(row, Mapping):
            return None
        rid = _channel_uuid(row.get("id"))
        if rid is None:
            return None
        keep = {*TITLE_FIELDS.get(kind, ()), *self.fields.get(kind, frozenset())}
        out: dict[str, Any] = {"id": rid}
        out.update({k: row[k] for k in sorted(keep) if k in row})
        return out

    def task_row(self, row: Mapping[str, Any]) -> dict[str, Any] | None:
        """*row* of a task, or None. A task passes when its own project is a
        project of :attr:`projects`. A task posts what ``list_tasks`` prints
        (A8 of the FO-43b block)."""
        if self.reason is not None or not isinstance(row, Mapping):
            return None
        if _channel_uuid(row.get("id")) is None:
            return None
        project = _channel_uuid(row.get("project_id"))
        if project is None or project not in self.projects:
            return None
        return dict(row)


def _nothing(channel_id: str, reader: str, version: int, reason: str) -> ChannelReadScope:
    return ChannelReadScope(channel_id=channel_id, reader=reader,
                            participants_version=version, reason=reason)


async def _readable(db: Any, visibility: Any, ids: list[str]) -> set[str]:
    """The projects among *ids* that *visibility* admits. The statement is
    the one of the FO-43b save (``policy.group_projects``)."""
    return await group_projects(db, visibility, ids)


async def channel_read_scope(db: Any, channel_id: Any, reader: str) -> ChannelReadScope:
    """The read of one channel run for *reader*, in the bound org.

    *reader* is the email of the asker of a tag run, or of the ``run_as``
    member of a workflow post. The caller takes it from the bound identity
    of the run, never from a model or a request body (R5).

    It never raises for a refusal. A scope that reads nothing names the
    reason in :attr:`ChannelReadScope.reason`.
    """
    # Inside the function: the packages `routes/crm` and `routes/projects`
    # import the admin routes, and those import this package.
    from gateway.routes.crm.access import crm_access_for
    from gateway.routes.projects.core import resolve_visibility_for

    who = (reader or "").strip().lower()
    cid = _channel_uuid(channel_id) or ""
    audience = await channel_audience(db, cid) if cid else None
    if audience is None:
        return _nothing(cid, who, 0, NO_CHANNEL)
    version = audience.participants_version
    if audience.paused:
        return _nothing(cid, who, version, f"{PAUSED}{audience.reason}")
    policy = await read_policy(db, cid)
    if policy is None:
        return _nothing(cid, who, version, NO_POLICY)
    group = await bound_group_read(db, policy.group_subject)
    if group is None:
        return _nothing(cid, who, version, NO_GROUP)
    mine = await resolve_visibility_for(db, who)
    if not who or mine.organization_id != audience.organization_id:
        return _nothing(cid, who, version, NO_READER)
    if audience.guests:
        return ChannelReadScope(channel_id=cid, reader=who, participants_version=version,
                                reason=None, group_subject=group.group_subject, guest=True)

    scope = policy.scope
    apps = set(scope.get("apps") or ())
    projects: frozenset[str] = frozenset()
    named = [p for p in (_channel_uuid(x) for x in scope.get("projects") or ()) if p]
    # Task 6073: the Projects router needs `feature:projects`. A reader with
    # no such grant reads no task, and the CRM half of the scope stays.
    if "projects" in apps and named and await _has_permission(db, who, "feature:projects"):
        # An archived project leaves the page of the admin, so it leaves the run.
        both = (await group_projects(db, group.visibility, named, live=True)
                & await _readable(db, mine, named))
        projects = frozenset(p for p in named if p in both)
    kinds: frozenset[str] = frozenset()
    wanted = [k for k in scope.get("crm_kinds") or () if k in CRM_KINDS]
    if ("crm" in apps and wanted and group.crm
            and await crm_access_for(db, who, audience.organization_id)):
        kinds = frozenset(wanted)
    named_fields = scope.get("fields") or {}
    fields = {
        kind: frozenset(n for n in named_fields.get(kind) or () if n in crm_core_fields(kind))
        for kind in kinds
    }
    # FO-43c-2a: the actions come from the policy only. The reader's own
    # rights add none, so an admin reader gets no more than a member.
    actions = frozenset(a for a in policy.actions if action_allowed(a, scope))
    return ChannelReadScope(
        channel_id=cid, reader=who, participants_version=version, reason=None,
        group_subject=group.group_subject, projects=projects, crm_kinds=kinds,
        fields=fields, actions=actions,
    )


async def reads_record(db: Any, scope: ChannelReadScope, kind: str, record_id: Any) -> bool:
    """True when *scope* reads the record *record_id* of *kind* NOW.

    The send check calls it for each typed reference (D-CHT-3). It reads the
    record again in the bound org. A kind that it does not know fails.
    """
    rid = _channel_uuid(record_id)
    if rid is None or scope.reads_nothing:
        return False
    if kind in CRM_KINDS:
        if not scope.reads_crm(kind):
            return False
        from gateway.routes.crm.core import ENTITIES

        sql = _CRM_RECORD_SQL.format(table=ENTITIES[kind].table, bound=_BOUND_ORG)
        return (await db.execute(text(sql), {"rid": rid})).first() is not None
    if kind == TASK_KIND:
        row = (await db.execute(text(_TASK_PROJECT_SQL), {"rid": rid})).first()
        if row is None:
            return False
        return scope.task_row({"id": rid, "project_id": row._mapping["project_id"]}) is not None
    return False


async def _has_permission(db: Any, who: str, permission: str) -> bool:
    """True when the active member *who* holds *permission*.

    It reads the grants as ``routes/crm/access.crm_access_for`` does: the
    one statement ``_EFFECTIVE_PERMISSIONS_SQL``, matched by the REAL
    ``build_access``. It keeps no copy of that statement.
    """
    from acb_auth import build_access

    from gateway.routes.projects.core import _EFFECTIVE_PERMISSIONS_SQL

    rows = (await db.execute(text(_EFFECTIVE_PERMISSIONS_SQL), {"email": who})).fetchall()
    access = build_access(
        [r.permission for r in rows if getattr(r, "from_role", False)],
        [(r.permission, r.effect) for r in rows if not getattr(r, "from_role", False)],
    )
    return bool(access.has(permission))


async def asker_opens_record(db: Any, asker: str, kind: str, record_id: Any) -> bool:
    """True when *asker* can open the record *record_id* of *kind* alone.

    It is the asker check of the hand-off (``front_office_apps.md`` §2.7 rule
    3b, D-CHT-5). It reads only the asker's own read. A task needs
    ``feature:projects`` (the gate of the Projects router) and a project that
    ``resolve_visibility_for`` admits. A CRM kind needs ``crm_access_for``,
    which checks ``feature:crm``. It uses no policy cut and no group cut. It
    never calls ``resolve_session_access`` (D-CHT-2).

    The record must be in the bound org, and the asker must be an active
    member of it. A kind that it does not know fails. The caller takes
    *asker* from the bound identity of the run, never from a model (R5).

    It has no assignee arm: a task that the asker can open only as its
    assignee, in a project that the asker cannot read, fails. So the check
    fails closed, and the asker gets "cannot share".
    """
    from gateway.routes.crm.access import crm_access_for
    from gateway.routes.projects.core import resolve_visibility_for

    who = (asker or "").strip().lower()
    rid = _channel_uuid(record_id)
    if not who or rid is None or (kind not in CRM_KINDS and kind != TASK_KIND):
        return False
    org = (await db.execute(text(_BOUND_ORG_SQL))).scalar()
    if not org:
        return False
    if kind in CRM_KINDS:
        if not await crm_access_for(db, who, str(org)):
            return False
        from gateway.routes.crm.core import ENTITIES

        sql = _CRM_RECORD_SQL.format(table=ENTITIES[kind].table, bound=_BOUND_ORG)
        return (await db.execute(text(sql), {"rid": rid})).first() is not None
    if not await _has_permission(db, who, "feature:projects"):
        return False
    mine = await resolve_visibility_for(db, who)
    if mine.organization_id != str(org):
        return False
    row = (await db.execute(text(_TASK_PROJECT_SQL), {"rid": rid})).first()
    if row is None:
        return False
    project = _channel_uuid(row._mapping["project_id"])
    return project is not None and project in await _readable(db, mine, [project])
