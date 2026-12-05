"""What uses one connection (WS-54 IN-10a, ``integrations_console.md`` §3.7).

The read of ``GET /integrations/connections/{id}/users``. It lists each app,
workflow and skill of the org that names the connection, and it never writes.

**The names.** A connection name has the grammar ``CONNECTION_NAME_RE`` of
``acb_common.studio_manifest``: ``mcp:<server>``, ``api:<name>`` or a provider
id. :func:`connection_name_of` maps a console row to that name. A registry row
is its provider. An MCP row is its row id ``mcp:<name>``. A mailbox, a WhatsApp
number and a stored key have no such name, so no list exists for them.

**The three users.**

* An app names it in the ``connections`` of the manifest of an active install:
  the installed version (``app_versions.manifest``), or the app for a draft
  (``apps.manifest``). ``package_host/resolve.org_installs`` is the one read,
  with no reach rule.
* A workflow names it in ``data.config.connections`` of a trigger node of its
  LIVE version (``workflow_versions.graph`` at ``workflows.latest_version``),
  never of the draft ``workflows.graph``. Only a ``published`` workflow runs.
* A skill names it in the ``connections`` of a version body that runs: the
  ``current_version`` of the owner, or the ``shared_version`` of the org.

**Who sees a name (§3.7 rule 2).** The caller sees the NAME of an item only
when an existing reader lets the caller open it. Every other item is a count.
This module adds no rule of who sees what:

* an app: ``resolve.visible_installs`` of the caller holds an install of it;
* a workflow: the caller holds ``feature:workflows``, the router gate of the
  Workflows app, where each member sees every workflow (``workflows/crud.py``);
* a skill: ``skills_store.loadable_versions`` of the caller holds it.

**Tenancy (R5).** The caller passes a session that it opened with
``tenant_session(org)``, so FORCE RLS binds each statement, and each statement
names the bound org too. The org and the member come from the session member,
never from the request. Fences: ``tests/unit/test_integrations_used_by.py``
and ``tests/unit/test_integrations_used_by_r8.py`` (R8).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text

#: The kinds of a user, in the order of the answer.
KIND_APP = "app"
KIND_WORKFLOW = "workflow"
KIND_SKILL = "skill"
KINDS = (KIND_APP, KIND_WORKFLOW, KIND_SKILL)

#: The kinds of a console row that carry a connection name (the ``kind`` of
#: ``routes/integrations_connections.Row``).
_REGISTRY_KIND = "oauth"
_MCP_KIND = "mcp"

#: The feature of the Workflows router gate (``routes/workflows/core.py``).
WORKFLOWS_FEATURE = "workflows"

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: The live version of each published workflow of the bound org. It reads the
#: snapshot at ``latest_version``, never the draft ``workflows.graph``.
LIVE_WORKFLOWS_SQL = (
    "SELECT CAST(w.id AS text), w.name, v.graph FROM workflows AS w"
    " JOIN workflow_versions AS v ON v.workflow_id = w.id"
    " AND v.version = w.latest_version AND v.organization_id = w.organization_id"
    f" WHERE w.organization_id = {_BOUND_ORG} AND w.status = 'published'"
    " AND w.latest_version IS NOT NULL"
)

#: Each version body of a published skill of the bound org that runs: the
#: newest one of the owner and the one that the org shares.
RUNNING_SKILLS_SQL = (
    "SELECT CAST(s.id AS text), s.name, v.body FROM studio_skills AS s"
    " JOIN studio_skill_versions AS v ON v.organization_id = s.organization_id"
    " AND v.skill_id = s.id"
    " AND (v.version = s.current_version OR v.version = s.shared_version)"
    f" WHERE s.organization_id = {_BOUND_ORG} AND s.state = 'published'"
)

#: The names of the apps of the bound org in ``:ids``.
APP_NAMES_SQL = (
    "SELECT CAST(id AS text), name FROM apps"
    f" WHERE organization_id = {_BOUND_ORG} AND id = ANY(CAST(:ids AS uuid[]))"
)


def connection_name_of(row: Mapping[str, Any]) -> str | None:
    """The connection name of one console row, or None when it has none.

    *row* holds ``id``, ``kind`` and ``provider`` of a row of
    ``GET /integrations/connections``. A registry row (``oauth``) is its
    provider, the value of the ``provider`` column of the connections store. An MCP row is
    its id, ``mcp:<name>``. A mailbox, a WhatsApp number and a key row give
    None. A name that breaks ``CONNECTION_NAME_RE`` gives None too. Pure."""
    from acb_common.studio_manifest import CONNECTION_NAME_RE

    kind = row.get("kind")
    if kind == _REGISTRY_KIND:
        name = row.get("provider")
    elif kind == _MCP_KIND:
        name = row.get("id")
    else:
        return None
    if not isinstance(name, str) or not CONNECTION_NAME_RE.fullmatch(name):
        return None
    return name


def names_connection(holder: Any, name: str) -> bool:
    """True when the ``connections`` of *holder* names *name*. *holder* is a
    manifest, a skill body or a trigger config. A value that the parser
    refuses names nothing. Pure."""
    from gateway.package_host.resolve import connection_names

    found = connection_names(holder)
    return bool(found) and name in found


def graph_names_connection(graph: Any, name: str) -> bool:
    """True when a trigger node of *graph* names *name* in its
    ``data.config.connections`` (WS-STU I1b). Pure."""
    from gateway.routes.workflows.engine.graph import trigger_configs

    return any(names_connection(cfg, name) for _nid, cfg in trigger_configs(graph))


@dataclass(frozen=True)
class Item:
    """One user that the caller may open."""

    kind: str
    id: str
    name: str


@dataclass
class UsedBy:
    """The users of one connection, as the caller may see them.

    ``total`` counts each user by kind. ``items`` names each user that the
    caller may open. ``hidden`` counts the rest, by kind."""

    items: list[Item] = field(default_factory=list)
    total: dict[str, int] = field(default_factory=lambda: dict.fromkeys(KINDS, 0))
    hidden: dict[str, int] = field(default_factory=lambda: dict.fromkeys(KINDS, 0))


def split(kind: str, found: Mapping[str, str], openable: Iterable[str], out: UsedBy) -> None:
    """Put each user of *found* (an id to its name) in *out*: a named item
    when *openable* holds its id, else one more in ``hidden``. Pure."""
    may = set(openable)
    out.total[kind] += len(found)
    for item_id, name in sorted(found.items(), key=lambda kv: (kv[1].lower(), kv[0])):
        if item_id in may:
            out.items.append(Item(kind=kind, id=item_id, name=name))
        else:
            out.hidden[kind] += 1


async def _apps(db: Any, name: str, viewer: str) -> tuple[dict[str, str], set[str]]:
    """The apps that name *name*, and the ids that *viewer* may open."""
    from gateway.package_host import resolve

    using = {i.app_id for i in await resolve.org_installs(db)
             if names_connection(i.manifest, name)}
    if not using:
        return {}, set()
    seen = {i.app_id for i in await resolve.visible_installs(db, viewer=viewer)}
    rows = (await db.execute(text(APP_NAMES_SQL), {"ids": sorted(using)})).all()
    return {str(r[0]): str(r[1]) for r in rows}, seen & using


async def _workflows(db: Any, name: str) -> dict[str, str]:
    rows = (await db.execute(text(LIVE_WORKFLOWS_SQL))).all()
    return {str(r[0]): str(r[1]) for r in rows if graph_names_connection(r[2], name)}


async def _skills(db: Any, name: str, viewer: str) -> tuple[dict[str, str], set[str]]:
    from gateway.studio import skills_store

    found: dict[str, str] = {}
    for r in (await db.execute(text(RUNNING_SKILLS_SQL))).all():
        if names_connection(r[2], name):
            found[str(r[0])] = str(r[1])
    if not found:
        return {}, set()
    pairs = await skills_store.loadable_versions(db, viewer, sorted(found))
    return found, {skill.id for skill, _version in pairs}


async def read_used_by(db: Any, name: str, *, viewer: str, can_open_workflows: bool) -> UsedBy:
    """Each app, workflow and skill of the bound org that names *name*.

    *db* is a session of ``tenant_session(org)``. *viewer* is the address of
    the session member. *can_open_workflows* is the caller's
    ``feature:workflows``. A name is shown only by the rule of each reader."""
    out = UsedBy()
    member = (viewer or "").strip().lower()
    apps, apps_open = await _apps(db, name, member)
    split(KIND_APP, apps, apps_open, out)
    workflows = await _workflows(db, name)
    split(KIND_WORKFLOW, workflows, workflows if can_open_workflows else (), out)
    skills, skills_open = await _skills(db, name, member)
    split(KIND_SKILL, skills, skills_open, out)
    return out
