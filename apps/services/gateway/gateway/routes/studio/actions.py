"""``GET /studio/actions`` — the action catalog (STU-B1, ``ai_studio.md`` §3.2).

A read. No action runs here. These sources feed it:

1. ``manifest``: each door op of each app in ``app_manifests.every_app()``.
   A row with no ``op`` never appears, so class X rows stay off.
2. ``integration``: each workflow tool that names an integration.
3. ``workflow``: each published workflow of the caller's org.

**The class mapping (a proposal, ``ai_studio.md`` §3.2).**

* A manifest row keeps ``route.cls``.
* An integration tool: ``read_only`` is A. ``destructive`` or ``open_world``
  is C. Every other tool is B.
* A published workflow is B. Its ``input_schema`` is null until a workflow
  declares a trigger input (``workflows.variables`` are start values).

5. ``logic`` (STU-B4a): each first-party logic module of
   ``gateway.studio.logic.MODULES``, as ``logic:<name>``, class B. A row shows
   only for an org on ``STUDIO_LOGIC_ORGS``. OPM-1c: the registry holds
   ``ops_post_stock``, and a module with a ``flag`` shows only for an org on
   that flag too (``flags.module_flag_allowed``).

6. ``mcp`` (STU-B1b-1): each tool of an MCP server of the org, as
   ``mcp:<server>.<tool>``, class A or B (``gateway.studio.mcp_actions``).
   B1b-2 reads the rows from the cache of ``gateway.connections.mcp_tools``
   only, so the catalog NEVER calls a server. A cold cache gives no row,
   and the GET answers ``stale: true``. ``POST /studio/mcp/{server}/refresh``
   is the one member action that reads a server and fills the cache.
   B1b-3: a tool whose text an admin has not approved is ``changed: true``
   and class B. ``POST /studio/mcp/{server}/tools/{tool}/approve`` is the
   admin action that approves the text of the fresh cached list. It needs
   ``integrations:manage``, the right that connects and edits an MCP server.

Source 2 is empty until a tool registers with an integration. Today the
registry holds only tools with ``integration=None``.

4. ``package`` (STU-B1c): the object actions and named actions of the
   caller's own packages. ``package_rows`` builds them for this route only.
   ``catalog_rows`` never holds one, because two packages can both hold
   ``object:items.list``, and the callers of ``catalog_rows`` key on the id.

7. ``tool`` (TOF-1a): each chat tool of the CRM, Email, Projects and Calendar
   packs, as ``tool:<name>``, class A, B or C by the one fail-closed rule of
   ``gateway.studio.chat_tool_actions``. A row shows only for an org on
   ``STUDIO_CHAT_TOOLS_ORGS``. No package and no door runs one.

8. ``module`` (CE-4b): each module of an approved version that reaches the
   member, as ``module:<package uuid>.<name>``, class B and ``runnable:
   false``. ``module_rows`` builds them for ``?modules=true`` only, behind
   ``STUDIO_MODULE_ACTIONS_ORGS``. ``catalog_rows`` never holds one, so the
   door, the skill check, publish and the tool gap never see one. Nothing
   runs the row, and ``_USES_RE`` does not take ``module:``.

9. ``app_export`` (BRAIN-9a): a list and a get of each object that another app
   exports, as ``app:<package uuid>.<object>.<op>``, class A. A row shows only
   for an org on ``STUDIO_APP_EXPORTS_ORGS``, and only when the member reads
   that app now. ``catalog_rows`` holds one only with *exports_for*, so the skill
   check, the tool gap and the build of a user tool never see one.

10. ``api`` (CONN-3, task 7440): each class A operation of an "Add API"
   connection that the member may use, as ``integration:<name>.<op>``. A row
   shows only while ``studio_flags.api_reads_on`` holds the org, and only with
   *exports_for*, as a row of an export. An id that a tool of a workflow holds
   gives no row, so the tool keeps its meaning.

A manifest row takes ``input_schema`` from ``agent_apps.args_schema`` (AD-9).

No row is class X. ``output_schema`` is null for every row until a later
slice defines it. ``connection`` names the integration, or is null. The
integration probe (``build_integrations``) is never called, so the catalog
reports no availability.

**The chat tool of each row (STU-F6a, ``ai_studio.md`` §14 F6a).** ``tool``
is ``acb_skills.skill_packs.action_tool`` of the row id, or null. That is the
ONE map from an action to a chat tool, and no route keeps a second one. The
skill offer of the chat maps each call of a turn to a row through it.
Fence: ``tests/unit/test_studio_catalog.py``.

**The gate of every Studio route (STU-J1, ``ai_studio.md`` §9).** The router
below carries ``require_feature_router("studio")``. Each module of this
package registers its routes on this one router, so a new route has the gate
by construction. A caller without ``feature:studio`` gets 403 before a
handler runs, so the 403 comes before the 404 of ``STUDIO_ORGS``. A member,
a manager and an admin hold the feature through ``feature:*``, and the owner
through ``*``. A guest and a member with a deny override do not. No route
adds a second feature gate. Two handlers read the share verb of J2: the
org and group install of WS-PKG PKG-8b (``packages.install_package``) and
its uninstall of PKG-8e (``packages.uninstall_package``), in their bodies and
not as a gate. Fence: ``tests/unit/test_studio_route_gate.py``
(``EXPECTED_ROUTES``) and ``tests/unit/test_studio_route_gate_r8.py``.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Annotated, Any

from acb_auth import UserContext, get_current_user, require_feature_router
from acb_common import get_logger
from acb_common.app_manifests import (
    STUDIO_APPS,
    STUDIO_WRITE_APPS,
    door_ops,
    every_app,
    studio_read_op,
    studio_write_op,
)
from acb_common.brand import branded
from acb_common.db import current_tenant
from acb_common.studio_fields import NAME_PATTERN
from acb_common.studio_flags import api_reads_on
from acb_common.studio_manifest import (
    CONNECTION_REFUSED,
    OBJECT_OP_CLASSES,
    OBJECT_OPS,
    RENDER_OP,
    action_class,
    parse_uses,
)
from acb_skills.skill_packs import action_tool
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from gateway.connections import mcp_tools, profile_trigger
from gateway.connections.mcp import LinkFilter
from gateway.db import tenant_session as _tenant_session
from gateway.routes import integrations as _integrations
from gateway.routes.agent_apps import args_schema
from gateway.routes.studio import flags
from gateway.routes.workflows.engine.tool_args import parse_args_schema
from gateway.routes.workflows.tools import list_tools
from gateway.studio import app_exports, chat_tool_actions, packages_store
from gateway.studio import logic as _logic
from sqlalchemy import text

router = APIRouter(
    prefix="/studio",
    tags=["studio"],
    dependencies=[require_feature_router("studio")],
)

NOT_FOUND = "Not found"

_log = get_logger("studio.actions")

#: CE-4c-1: ``owner_email`` decides the title under ``?names=own``. It never
#: goes onto a row, so no email leaves the route.
_WORKFLOWS_SQL = text(
    "SELECT id, name, owner_email FROM workflows "
    "WHERE status = 'published' ORDER BY name, id"
)


def tool_class(read_only: bool, destructive: bool, open_world: bool) -> str:
    """The class of an integration tool. ``destructive`` and ``open_world``
    win over ``read_only``, so a tool that flags both is C."""
    if destructive or open_world:
        return "C"
    return "A" if read_only else "B"


def _manifest_rows(org: str | None = None) -> list[dict[str, Any]]:
    """The door ops of the apps, the core reads of BRAIN-8a while
    ``STUDIO_CORE_READS_ORGS`` holds *org*, and the core writes of BRAIN-8c
    while ``flags.core_writes_allowed`` holds it."""
    core = (*(STUDIO_APPS if flags.core_reads_allowed(org) else ()),
            *(STUDIO_WRITE_APPS if flags.core_writes_allowed(org) else ()))
    rows: list[dict[str, Any]] = []
    for app in (*every_app(), *core):
        if app.door != "ops":
            continue
        for name, op in door_ops(app).items():
            action_id = f"{app.id}.{name}"
            rows.append({
                "id": action_id,
                "title": branded(op.route.title),
                "source": "manifest",
                "class": op.route.cls,
                "input_schema": args_schema(app.id, name, studio=app in core),
                "output_schema": None,
                "connection": None,
                "app": app.id,
                "tool": action_tool(action_id),
            })
    return rows


def is_core_read(action_id: str) -> bool:
    """True when *action_id* is a core read of a Studio app (BRAIN-8a)."""
    app_id, _, op = action_id.partition(".")
    return studio_read_op(app_id, op) is not None


def is_core_write(action_id: str) -> bool:
    """True when *action_id* is a core write of a Studio app (BRAIN-8c)."""
    app_id, _, op = action_id.partition(".")
    return studio_write_op(app_id, op) is not None


def only_for_apps(action_id: str) -> bool:
    """True when only an app may name *action_id*: a core read (BRAIN-8a) or a
    core write (BRAIN-8c). No skill and no chat tool offers one."""
    return is_core_read(action_id) or is_core_write(action_id)


def _integration_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in list_tools():
        if not spec.integration:
            continue
        args = parse_args_schema(spec.args_schema)
        action_id = f"integration:{spec.action}"
        rows.append({
            "id": action_id,
            "title": spec.label,
            "source": "integration",
            "class": tool_class(spec.read_only, spec.destructive, spec.open_world),
            "input_schema": {
                "type": "object",
                "properties": {
                    a.name: {"type": a.type, "description": a.description} for a in args
                },
                "required": [a.name for a in args if a.required],
            },
            "output_schema": None,
            "connection": spec.integration,
            "app": None,
            "tool": action_tool(action_id),
        })
    return rows


def is_workflow_tool(action_id: str) -> bool:
    """True when a tool of a workflow has the id *action_id* (CONN-3). Each tool
    counts, also one with no integration. An "Add API" read of the same id is
    then closed in the catalog and at the door."""
    return any(f"integration:{spec.action}" == action_id for spec in list_tools())


async def _api_rows(member: str | None,
                    may_use: Callable[[str], bool] | None) -> list[dict[str, Any]]:
    """CONN-3. The class A operations of the "Add API" connections that *member*
    may use now. No row for no member, for no check of the member, or while the
    two flags do not hold the bound org. It opens its own session and it sends
    no request to an API. The class of a row opens nothing: the door takes the
    class from the template at each read."""
    org = current_tenant()
    if member is None or may_use is None or not api_reads_on(org):
        return []
    from gateway.routes import api_connections

    caller = api_connections.ChatCaller(organization_id=str(org), email=member,
                                        has_permission=may_use)
    rows: list[dict[str, Any]] = []
    for read in await api_connections.app_reads(caller):
        action_id = f"integration:{read.name}.{read.op}"
        if is_workflow_tool(action_id):
            continue
        rows.append({
            "id": action_id,
            "title": read.title or action_id,
            "source": "api",
            "class": "A",
            "input_schema": {
                "type": "object",
                "properties": {key: {"type": "string"}
                               for key in (*read.required, *read.optional)},
                "required": list(read.required),
            },
            "output_schema": None,
            "connection": f"api:{read.name}",
            "app": None,
            "tool": None,
        })
    return rows


def _owns(owner: Any, member: str) -> bool:
    """True when *owner* is *member*, in lower case on both sides (CE-4c-1)."""
    return isinstance(owner, str) and owner.strip().lower() == member.strip().lower()


async def _workflow_rows(own_names_of: str | None = None,
                         reader: str | None = None) -> list[dict[str, Any]]:
    """Published workflows. RLS binds the tenant, so the query has no org.

    CE-4c-1: with *own_names_of* (the member of the session), a workflow of
    another owner shows its id as its title. Its name is text that another
    member wrote. Without it, each row keeps its name.

    Task 7410: with *reader* (the member of the session), each row says
    ``other_member``, and no row holds an address. An unknown owner gives True."""
    async with _tenant_session() as db:
        found = (await db.execute(_WORKFLOWS_SQL)).fetchall()
    rows: list[dict[str, Any]] = []
    for row in found:
        action_id = f"workflow:{row.id}"
        mine = own_names_of is None or _owns(row.owner_email, own_names_of)
        rows.append({
            "id": action_id,
            "title": row.name if mine else action_id,
            "source": "workflow",
            "class": "B",
            "input_schema": None,
            "output_schema": None,
            "connection": None,
            "app": None,
            "tool": action_tool(action_id),
            **({"other_member": not _owns(row.owner_email, reader)} if reader is not None else {}),
        })
    return rows


def _logic_rows() -> list[dict[str, Any]]:
    """The logic modules of the registry (B4a), for an org on ``STUDIO_LOGIC_ORGS``.
    The org is the bound tenant. A dark org, and an empty registry, give no row.
    OPM-1c: a module with a ``flag`` shows only for an org that the flag opens."""
    org = current_tenant()
    if not flags.logic_allowed(org):
        return []
    return [{
        "id": f"logic:{name}",
        "title": module.title or name,
        "source": "logic",
        "class": _logic.LOGIC_CLASS,
        "input_schema": module.input_model.model_json_schema(),
        "output_schema": None,
        "connection": None,
        "app": None,
    } for name, module in sorted(_logic.MODULES.items())
        if flags.module_flag_allowed(module.flag, org)]


def _chat_tool_rows() -> list[dict[str, Any]]:
    """The chat tools of the packs (TOF-1a), for an org on ``STUDIO_CHAT_TOOLS_ORGS``.
    The org is the bound tenant. A dark org gives no row and loads no tool."""
    if not flags.chat_tools_allowed(current_tenant()):
        return []
    return chat_tool_actions.chat_tool_rows(defer_cold=True)  # TOF-1e: never a cold build here


def member_check(user: Any) -> Callable[[str], bool] | None:
    """The permission check of the member *user*, for :func:`catalog_rows`
    (STU-I11a-f1). It is ``UserContext.has_permission``, the seam that the
    agent run and the live read use. A caller with no member (no ``@`` in
    the email: the anonymous context, or ``system:internal`` of a job) gets
    None, so it sees no ``mcp`` row."""
    email = getattr(user, "email", None)
    if not isinstance(email, str) or "@" not in email:
        return None
    check = getattr(user, "has_permission", None)
    return check if callable(check) else None


async def _mcp_rows(may_use: Callable[[str], bool] | None,
                    states: list[dict[str, Any]] | None = None, *,
                    link_filter: LinkFilter = "fresh",
                    ) -> tuple[list[dict[str, Any]], bool]:
    """The MCP tools of the bound org from the cache (B1b-2), and ``stale``.

    ``mcp_tools.catalog_tools`` reads the cache and the server list of the
    org (``enabled_meta``). It NEVER calls a server. With no bound org it
    gives no row. The rows come from ``mcp_actions.mcp_rows``. STU-I11a-f1:
    *may_use* is the member's check, and a server that the member may not
    use gives no row and no ``stale``. *link_filter* goes to
    ``catalog_tools`` (LNK-4b part b)."""
    org = current_tenant()
    if not org:
        return [], True
    return await mcp_tools.catalog_tools(str(org), may_use=may_use, states=states,
                                         link_filter=link_filter)


async def _export_rows(member: str | None) -> list[dict[str, Any]]:
    """BRAIN-9a. The exports of the other apps that *member* reads now, or no row
    for no member or while ``STUDIO_APP_EXPORTS_ORGS`` does not hold the bound org.
    It opens its own session."""
    org = current_tenant()
    if member is None or not flags.app_exports_allowed(org):
        return []
    async with _tenant_session() as db:
        return await app_exports.export_rows(db, member=member, org=org)


class CatalogRows(list):
    """The rows of :func:`catalog_rows`, a plain list with one more field.

    ``stale`` is the answer of the MCP source (B1b-2): true when the cache may
    not hold every MCP tool of the org. A caller that keys on the rows reads
    a list as before."""

    stale: bool = True
    #: B1b-5: the MCP servers of the member, with no tool data.
    servers: Sequence[dict[str, Any]] = ()


async def catalog_rows(*, may_use: Callable[[str], bool] | None,
                       own_names_of: str | None = None,
                       link_filter: LinkFilter = "fresh",
                       exports_for: str | None = None,
                       ) -> CatalogRows:
    """Every row of the catalog for ONE member: the door ops, the integration
    tools, the published workflows of the bound org, the logic modules (B4a),
    the MCP tools (B1b-1, from the cache of B1b-2) and the chat tools of the
    packs (TOF-1a). The one source of the catalog.
    ``routes/studio/skills.py`` checks a skill's actions against it.

    STU-I11a-f1: *may_use* is :func:`member_check` of the caller, and it has
    no default. The MCP rows hold only the servers that the member may use.
    None gives no MCP row.

    CE-4c-1: *own_names_of* goes to :func:`_workflow_rows`. Only the
    ``?names=own`` branch of :func:`list_actions` sends it, as the session
    member. Each other caller gets the rows as before.

    LNK-4b part b: *link_filter* sets the filter of the ``link`` rows of the
    MCP read (``mcp.enabled_meta``). The default ``"fresh"`` keeps a link
    server only with a poll in the last 60 s. Only the catalog check of a
    skill sends ``"flag"``.

    BRAIN-9a: *exports_for* is the session member. With it, the rows hold the
    exports that this member can read now (:func:`_export_rows`). Only
    :func:`list_actions` and the publish check of a package send it. A workflow
    row then says ``other_member`` too (task 7410). CONN-3: the
    reads of an "Add API" connection (:func:`_api_rows`) come with it too.

    ⚠️ It opens its own ``_tenant_session()`` for the workflows. A caller runs
    it BEFORE it opens a session of its own, so no request holds two. The MCP
    read opens a session for the server list of the org."""
    servers: list[dict[str, Any]] = []
    mcp, stale = await _mcp_rows(may_use, servers, link_filter=link_filter)
    rows = CatalogRows([*_manifest_rows(current_tenant()), *_integration_rows(),
                        *await _workflow_rows(own_names_of, exports_for),
                        *_logic_rows(), *mcp, *_chat_tool_rows(),
                        *await _export_rows(exports_for),
                        *await _api_rows(exports_for, may_use)])
    rows.stale = stale
    rows.servers = servers
    return rows


class MemberClasses(Mapping[str, str]):
    """``{id: class}`` of the catalog of one member, for a publish check
    (STU-I11a-f1).

    An ``mcp:`` id that is not a row, and whose server the member may not
    use (``mcp_tools.grant_refused``), maps to ``CONNECTION_REFUSED``. So
    ``validate_manifest`` gives the plain sentence of a missing right, and
    not the sentence of a missing action. The answer does not depend on
    whether the server exists. Iteration gives the rows only."""

    def __init__(self, rows: Iterable[Mapping[str, Any]],
                 may_use: Callable[[str], bool] | None) -> None:
        self._rows = {str(r["id"]): str(r["class"]) for r in rows}
        self._may_use = may_use

    def __getitem__(self, key: str) -> str:
        found = self._rows.get(key)
        if found is not None:
            return found
        if isinstance(key, str) and mcp_tools.grant_refused(key, self._may_use):
            return CONNECTION_REFUSED
        raise KeyError(key)

    def __iter__(self) -> Iterator[str]:
        return iter(self._rows)

    def __len__(self) -> int:
        return len(self._rows)


#: A stored object name that A2 would refuse gives no row. Only a write past the
#: store can make one, and a row id must stay a short, plain name.
_OBJECT_NAME = re.compile(NAME_PATTERN)


def _object_row(package_id: str, name: str, op: str) -> dict[str, Any]:
    uses = f"object:{name}.{op}"
    return {
        "id": uses,
        "title": f"{op.capitalize()} {name}",
        "source": "package",
        "class": OBJECT_OP_CLASSES[op],
        "input_schema": None,
        "output_schema": None,
        "connection": None,
        "app": package_id,
        "tool": action_tool(uses),
    }


def _named_row(package_id: str, found: tuple[str, str, str | None],
               catalog: dict[str, str], *, documents: bool = False) -> dict[str, Any] | None:
    """The row of a named action, or None when its target is class X or the
    catalog does not serve it. An object target takes its class from
    ``OBJECT_OP_CLASSES``. Each other target takes the class of the catalog.
    D13c: a target ``object:<name>.render`` gives a row only with *documents*,
    the switch ``STUDIO_DOCUMENTS_ORGS`` of the bound org."""
    action_id, uses, title = found
    ref = parse_uses(uses)
    if ref is None:
        return None
    if ref.source == "object" and ref.op == RENDER_OP and not documents:
        return None
    cls = action_class(uses, catalog)  # the one rule of a class (STU-J2b-3c)
    if cls not in ("A", "B", "C"):
        return None
    return {
        "id": action_id,
        "uses": uses,
        "title": title or action_id,
        "source": "package",
        "class": cls,
        "input_schema": None,
        "output_schema": None,
        "connection": None,
        "app": package_id,
        # A named action's id is local to its package, so it maps no chat tool.
        "tool": action_tool(action_id),
    }


async def package_rows(
    member: str, catalog: dict[str, str], *, app: str | None = None
) -> list[dict[str, Any]]:
    """The rows of the packages that *member* owns in the bound org (B1c).
    *catalog* maps an id to its class, from ``catalog_rows``. One statement
    reads every package. ``routes/studio/actions.py`` is the only caller.

    ⚠️ It opens its own ``_tenant_session()``. The caller runs it after
    ``catalog_rows`` has closed its session.

    D13c: while ``STUDIO_DOCUMENTS_ORGS`` does not hold the bound org, no row
    names the render (``object:<name>.render``). Fences:
    ``test_studio_catalog.py`` and ``test_studio_catalog_r8.py``."""
    documents = flags.documents_allowed(current_tenant())
    ops = OBJECT_OPS if documents else tuple(op for op in OBJECT_OPS if op != RENDER_OP)
    async with _tenant_session() as db:
        found = await packages_store.list_package_actions(db, member, package_id=app)
    rows: list[dict[str, Any]] = []
    for package in found:
        for name in package.objects:
            if not _OBJECT_NAME.fullmatch(name):
                continue
            rows.extend(_object_row(package.id, name, op) for op in ops)
        for named in package.actions:
            row = _named_row(package.id, named, catalog, documents=documents)
            if row is not None:
                rows.append(row)
    return rows


def _module_row(found: packages_store.ModuleName) -> dict[str, Any]:
    """The row of one module (CE-4b decision 4). It reads no text of
    ``tool.json`` or ``SKILL.md``, because a model wrote them. The title is
    the name from the path."""
    return {
        "id": f"module:{found.package_id}.{found.name}",
        "title": found.name,
        "source": "module",
        "class": "B",
        "input_schema": None,
        "output_schema": None,
        "connection": None,
        "app": found.package_id,
        "version": found.version,
        "runnable": False,
        "tool": None,
    }


async def module_rows(member: str) -> dict[str, Any]:
    """The answer of ``?modules=true`` (CE-4b): one row for each module of an
    approved version that reaches *member* in the bound org.

    The reach is ``resolve.reaching_installs``, then ``widest_per_app``. Then
    only an install with a version whose ``review_status`` is ``approved``
    stays. The widest install is chosen first, on purpose: a narrower
    approved install gives no row when the widest one is not approved.
    ``INSTALLS_SQL`` already drops a paused or archived package or install
    and an ended install, so this adds no second filter.

    With ``STUDIO_MODULE_ACTIONS_ORGS`` off for the bound org, the answer is
    ``{"actions": []}``. The org comes from the bound session, and *member*
    from the session user (R5). It opens ONE ``_tenant_session()``, and the
    caller holds no other."""
    if not flags.module_actions_allowed(current_tenant()):
        return {"actions": []}
    from gateway.package_host.resolve import reaching_installs, widest_per_app

    async with _tenant_session() as db:
        seen, _groups = await reaching_installs(db, viewer=member)
        pairs = [(i.app_id, int(i.version)) for i in widest_per_app(seen)
                 if i.version is not None and i.review_status == "approved"]
        found = await packages_store.approved_module_names(db, member, pairs)
    out: dict[str, Any] = {"actions": [_module_row(m) for m in found.rows]}
    if found.truncated:
        out["truncated"] = True
    return out


#: The one value of ``?names`` (CE-4c-1).
NAMES_OWN = "own"

#: CE-4c-1: the sources whose titles stay under ``?names=own``. Code writes
#: the titles of ``manifest``, ``integration``, ``logic`` and ``tool``.
#: ``package`` rows are of the member's own packages only
#: (``list_package_actions`` binds ``owner_email``). ``workflow`` rows are
#: decided in :func:`_workflow_rows`. Each other source (``mcp``,
#: ``module`` and any later one) shows its id: it fails closed.
_OWN_TITLE_SOURCES = frozenset(
    {"manifest", "integration", "logic", "tool", "package", "workflow"})


def _own_titles(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows of ``?names=own`` (CE-4c-1). A row of a source that is not in
    :data:`_OWN_TITLE_SOURCES` shows its id as its title, and no description.
    The other text of such a row was written by another member or a server."""
    out: list[dict[str, Any]] = []
    for row in rows:
        if row.get("source") in _OWN_TITLE_SOURCES:
            out.append(row)
            continue
        safe = {**row, "title": row.get("id")}
        if "description" in safe:
            safe["description"] = None
        out.append(safe)
    return out


@router.get("/actions")
async def list_actions(
    user: UserContext = Depends(get_current_user),
    app: Annotated[str | None, Query()] = None,
    modules: Annotated[bool, Query()] = False,
    names: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    """The catalog. 404 while ``STUDIO_ORGS`` does not hold the caller's org.

    The rows of the caller's own packages come with it (B1c). ``?app=<uuid>``
    keeps only the rows whose ``app`` is that package. ``?modules=true``
    (CE-4b) gives only the module rows of :func:`module_rows`, and with
    ``app`` too it is 422. The default answer holds no module row.

    CE-4c-1: ``?names=own`` keeps a title only when the member of the session
    wrote it, or code wrote it (:func:`_own_titles`). Each other row shows its
    id as its title. Any other value of ``names`` is 422. The member comes
    from the session, never from input (R5)."""
    if not flags.studio_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if names is not None and names != NAMES_OWN:
        raise HTTPException(status_code=422, detail="names must be own")
    own = names == NAMES_OWN
    if modules:
        if app is not None:
            raise HTTPException(status_code=422, detail="modules and app do not go together")
        found = await module_rows(user.email)
        if own:
            found = {**found, "actions": _own_titles(found["actions"])}
        return found
    only: str | None = None
    if app is not None:
        try:
            only = str(uuid.UUID(app))
        except ValueError:
            raise HTTPException(status_code=422, detail="app must be a UUID") from None
    base = await catalog_rows(may_use=member_check(user),
                              own_names_of=str(user.email) if own else None,
                              exports_for=str(user.email))
    mine = await package_rows(
        user.email, {str(r["id"]): str(r["class"]) for r in base}, app=only)
    if only is not None:
        return {"actions": _own_titles(mine) if own else mine}
    # BRAIN-8a: this list shows a core read or write only to a member with the
    # feature of its app. The door still asks the app, and the app decides.
    closed = {app.id for app in (*STUDIO_APPS, *STUDIO_WRITE_APPS)
              if not user.has_permission(f"feature:{app.feature}")}
    rows: list[dict[str, Any]] = [
        *(r for r in base if r.get("source") != "manifest" or r.get("app") not in closed),
        *mine]
    # B1b-2: ``stale`` is true when the cache may not hold every MCP tool.
    # B1b-5: ``servers`` names each MCP server of the member, with no tool data.
    return {"actions": _own_titles(rows) if own else rows,
            "stale": bool(getattr(base, "stale", True)),
            "servers": list(getattr(base, "servers", ()))}


#: The words of a failed refresh. They never hold the text of an exception.
_REFRESH_FAILED = "The server did not give its list of tools. Try again later."
_REFRESH_SOON = "This server was read a moment ago. Try again in {s} seconds."
_REFRESH_DOWN = "The tool list cannot be read now. Try again later."
_REFRESH_REFUSED = (
    "You cannot refresh this server: it is not a connected server of your organization, "
    "or you may not use it.")


@router.post("/mcp/{server}/refresh")
async def refresh_mcp_tools(
    server: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Read the ``tools/list`` of ONE MCP server of the caller's org (B1b-2).

    The one member action that calls a server. It fills the cache that the
    catalog reads. The org is the bound session's, never request input, so
    a server of another org is 403 ``mcp_not_allowed``, as a server that the
    member may not use (the grant ``integrations:use:mcp-<server>`` or the
    agent scope) is. A bad key is 404. The answer holds the server key, the
    count and the result, and never a url, a header or an error text."""
    org = getattr(user, "organization_id", None)
    if not flags.studio_allowed(org):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    try:
        done = await mcp_tools.refresh(str(org), server, may_use=user.has_permission)
    except mcp_tools.ServerNotFound:
        raise HTTPException(status_code=404, detail=NOT_FOUND) from None
    except mcp_tools.RefreshRefused:
        # I11a review: no grant, no agent scope and no such server give one
        # answer, so the answer does not say that a server exists.
        raise HTTPException(status_code=403, detail={
            "code": "mcp_not_allowed", "message": _REFRESH_REFUSED}) from None
    except mcp_tools.RefreshTooSoon as soon:
        raise HTTPException(
            status_code=429, detail=_REFRESH_SOON.format(s=soon.retry_after),
            headers={"Retry-After": str(soon.retry_after)}) from None
    except Exception as exc:
        _log.warning("studio.mcp_refresh_unavailable", kind=type(exc).__name__)
        raise HTTPException(status_code=503, detail=_REFRESH_DOWN) from None
    if not done.ok:
        raise HTTPException(status_code=502, detail={
            "code": f"mcp_{done.reason}", "message": _REFRESH_FAILED, "server": done.server})
    return {"server": done.server, "ok": True, "tools": done.tools,
            "truncated": done.truncated, "items": list(done.items)}


#: The words of an approval. They never hold the text of the tool.
_APPROVE_REFUSED = (
    "You cannot approve a tool. Approval needs the right to manage the connections "
    "of your organization.")
_APPROVE_STALE = (
    "The tool list of this server is not fresh. Refresh the server, then approve the tool.")
_APPROVE_SOON = "This tool was approved a moment ago. Try again in {s} seconds."
_APPROVE_DOWN = "The approval cannot be saved now. Try again later."
_APPROVE_NO_TOOL = "The tool list of this server holds no tool of that name."
#: B1b-6 S2: the title, the description or a schema is over the approve cap.
_APPROVE_TOO_LARGE = (
    "This tool has too much text to check, so it cannot be approved. Ask the owner of "
    "the server to make its description or its schema shorter.")
#: B1b-6 S2 review P1: the text of the tool holds a hidden character.
_APPROVE_HIDDEN = (
    "This tool holds hidden characters in its text, so it cannot be approved. Ask the "
    "owner of the server to remove them.")
_APPROVE_TEXT_CHANGED = (
    "The text of this tool changed after you read it. Read the catalog again, check the "
    "tool, then approve it.")
_APPROVE_BAD_BODY = (
    'Send {"expected_hash": "<text_hash>"}: the 64 hex characters of the catalog row '
    "that you read.")
#: The most bytes of the body of an approval.
APPROVE_BODY_BYTES = 4096
_HASH_RE = re.compile(r"[0-9a-f]{64}")


async def _expected_hash(request: Request) -> str:
    """``expected_hash`` of the JSON body, or a 422. The read stops past
    :data:`APPROVE_BODY_BYTES`. The hash is no secret."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > APPROVE_BODY_BYTES:
            break
        chunks.append(chunk)
    bad = HTTPException(status_code=422, detail={
        "code": "mcp_expected_hash", "message": _APPROVE_BAD_BODY})
    if size > APPROVE_BODY_BYTES:
        raise bad
    try:
        body = json.loads(b"".join(chunks) or b"null")
    except (ValueError, RecursionError):
        raise bad from None
    found = body.get("expected_hash") if isinstance(body, dict) else None
    if not isinstance(found, str) or not _HASH_RE.fullmatch(found):
        raise bad
    return found


@router.post("/mcp/{server}/tools/{tool}/approve")
async def approve_mcp_tool(
    server: str,
    tool: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Approve the CURRENT text of ONE tool of an MCP server of the caller's
    org (B1b-3).

    The right is ``integrations:manage``, the right of the routes that
    connect and edit an MCP server (``routes/integrations.py``). It is a
    member write, not a role write. The grant ``integrations:use:mcp-<server>``
    alone is not enough. The org and the member come from the session. The
    approval takes the hash of the tool in the cached list, which must be
    fresh and of the server of now (409 ``mcp_list_stale`` else). A server
    that the org does not hold is 404 and writes nothing. One audit event
    names the server, the tool and the hash, and no text of the tool.

    **Compare and approve** (B1b-3 review). The body is
    ``{"expected_hash": "<64 hex>"}``, the ``text_hash`` of the catalog row
    that the admin read (422 ``mcp_expected_hash`` without it). A tool whose
    text hashes another way now is 409 ``mcp_tool_text_changed``, and
    nothing is written. B1b-6 S2: a tool over the approve cap of
    ``mcp_actions`` is 409 ``mcp_tool_too_large``, and a tool with a hidden
    character is 409 ``mcp_tool_hidden_text``. Nothing is written."""
    org = getattr(user, "organization_id", None)
    if not flags.studio_allowed(org):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not user.has_permission(_integrations.MANAGE_PERMISSION):
        raise HTTPException(status_code=403, detail={
            "code": "mcp_approve_not_allowed", "message": _APPROVE_REFUSED})
    expected = await _expected_hash(request)
    try:
        done = await mcp_tools.approve_tool(str(org), server, tool, member=str(user.email),
                                            expected_hash=expected)
    except mcp_tools.ServerNotFound:
        raise HTTPException(status_code=404, detail=NOT_FOUND) from None
    except mcp_tools.ToolNotListed:
        raise HTTPException(status_code=404, detail={
            "code": "mcp_tool_unknown", "message": _APPROVE_NO_TOOL}) from None
    except mcp_tools.ToolTooLarge:
        raise HTTPException(status_code=409, detail={
            "code": "mcp_tool_too_large", "message": _APPROVE_TOO_LARGE}) from None
    except mcp_tools.ToolHiddenText:
        raise HTTPException(status_code=409, detail={
            "code": "mcp_tool_hidden_text", "message": _APPROVE_HIDDEN}) from None
    except mcp_tools.TextChanged:
        raise HTTPException(status_code=409, detail={
            "code": "mcp_tool_text_changed", "message": _APPROVE_TEXT_CHANGED}) from None
    except mcp_tools.ListNotFresh:
        raise HTTPException(status_code=409, detail={
            "code": "mcp_list_stale", "message": _APPROVE_STALE}) from None
    except mcp_tools.RefreshTooSoon as soon:
        raise HTTPException(
            status_code=429, detail=_APPROVE_SOON.format(s=soon.retry_after),
            headers={"Retry-After": str(soon.retry_after)}) from None
    except Exception as exc:
        _log.warning("studio.mcp_approve_unavailable", kind=type(exc).__name__)
        raise HTTPException(status_code=503, detail=_APPROVE_DOWN) from None
    _integrations.audit_integration(
        user, str(org), f"mcp:{done.server}", action="integration.mcp.tool_approved",
        tool=done.tool, text_hash=done.text_hash)
    # SEM-13e-3: queue a profile of the server, due 90 s later. Dark behind
    # CONNECTION_MODEL_ORGS and JOB_QUEUE. The org is of the session. The
    # trigger guards the import and the call, so a fault never changes this
    # answer.
    await profile_trigger.queue_profile(str(org), done.server, profile_trigger.APPROVE)
    return {"server": done.server, "tool": done.tool, "changed": False, "class": done.cls}
