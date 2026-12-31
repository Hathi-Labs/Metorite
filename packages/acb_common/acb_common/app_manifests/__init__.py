"""The app manifests: one table for each app, read by both doors (MCP-P1a, D136).

Spec: ``project-docs/specs/external_agent_access.md`` §19.3 and AD-1 to AD-3.

:mod:`acb_common.app_manifests.base` holds the shared types and readers.
Each app module holds one :class:`App`. This module holds the registry: the
apps of the door, in the order of ``list_apps``, and the readers that the
edge, branch 0 of ``acb_auth.deps`` and the gateway call.

* :data:`APPS` are the apps of the four door tools (``door = "ops"``).
* :data:`TOOL_APPS` are the apps whose door is their own typed tools.
  Projects is the one. Its manifest stays in ``skill_projects`` and its
  allowlist stays ``agent_oauth.MCP_ROUTES`` (§19.3). Only its header is
  here, for ``list_apps``.
* :mod:`acb_common.app_manifests.projects` holds the door table of Projects
  (MCP-G24, D208). It is in neither tuple, so the door serves none of its
  ops until a later slice registers it (§19.16).

Each reader reads :data:`APPS` when it runs, so a test can register a test
manifest with ``monkeypatch.setattr(app_manifests, "APPS", ...)``.
"""

from __future__ import annotations

from collections.abc import Mapping

from acb_common.app_manifests.base import (
    APP_ID_PATTERN,
    ARG_KEY_PATTERN,
    CLASSES,
    IF_MATCH_PATTERN,
    OP_PATTERN,
    UUID_PATTERN,
    VERSION_ARG,
    App,
    BadCall,
    Call,
    DoorOp,
    Page,
    Route,
    build_call,
    door_ops,
    path_params,
    route_for,
    scopes_of,
    studio_view,
    studio_write_view,
)
from acb_common.app_manifests.base import door_routes as _door_routes
from acb_common.app_manifests.connections import CONNECTIONS_DOOR
from acb_common.app_manifests.crm import CRM
from acb_common.app_manifests.knowledge import KNOWLEDGE
from acb_common.app_manifests.projects import PROJECTS_DOOR

#: The Projects header (§19.1). Its door is the typed tools of §9.
PROJECTS = App(
    id="projects",
    name="Projects",
    reach="The projects and tasks that the member can see.",
    pane="/projects",
    feature="projects",
    router="gateway.routes.projects",
    door="tools",
)

#: The apps of the four door tools, in the order of ``list_apps``.
APPS: tuple[App, ...] = (KNOWLEDGE,)

#: The apps whose door is their own typed tools.
TOOL_APPS: tuple[App, ...] = (PROJECTS,)


def every_app() -> tuple[App, ...]:
    """Each app that ``list_apps`` may show: the tool apps, then the door apps."""
    return (*TOOL_APPS, *APPS)


def app(app_id: object) -> App | None:
    """The app with the id *app_id*, a door app or a tool app, or ``None``."""
    if not isinstance(app_id, str):
        return None
    for one in every_app():
        if one.id == app_id:
            return one
    return None


def door_app(app_id: object) -> App | None:
    """The door app with the id *app_id*, or ``None`` for any other value."""
    found = app(app_id)
    return found if found is not None and found.door == "ops" else None


def door_routes() -> Mapping[tuple[str, str], DoorOp]:
    """Each ``(method, template)`` of a door op of :data:`APPS` (AD-3)."""
    return _door_routes(APPS)


def door_route(pair: tuple[str, str | None]) -> DoorOp | None:
    """The door op of one ``(method, template)``, or ``None``."""
    method, template = pair
    if template is None:
        return None
    return door_routes().get((method, template))


def app_scopes() -> tuple[str, ...]:
    """The scopes of the door apps (§19.6), in the order of :data:`APPS`."""
    return scopes_of(APPS)


def door_op(app_id: object, op: object) -> DoorOp | None:
    """The door op *op* of the door app *app_id*, or ``None``."""
    found = door_app(app_id)
    if found is None or not isinstance(op, str):
        return None
    return door_ops(found).get(op)


# ── The core reads of a Studio app (BRAIN-8a, ``ai_studio.md`` §14) ─────────
#
# A Studio app reads a CRM record or a project task as the member who uses it.
# A row joins only with ``studio_op=`` on its own line (AD-3, D136). These
# views are not in :data:`APPS`, so ``list_apps``, the scopes and branch 0
# serve none of them. Fence: ``tests/unit/test_studio_core_reads.py``.

#: The apps whose ``studio_op`` rows a Studio app reads, as views.
STUDIO_APPS: tuple[App, ...] = (studio_view(CRM), studio_view(PROJECTS_DOOR))


def studio_read_op(app_id: object, op: object) -> DoorOp | None:
    """The core read *op* of the app *app_id* for a Studio app, or ``None``.
    The caller checks ``STUDIO_CORE_READS_ORGS`` first."""
    if not isinstance(app_id, str) or not isinstance(op, str):
        return None
    return next((found for one in STUDIO_APPS if one.id == app_id
                 and (found := door_ops(one).get(op)) is not None), None)


#: BRAIN-8b-2: the columns that a table view may show of each core list, by its
#: ``uses``, for example ``crm.list_deals``. The twin of the page is
#: ``coreColumns.ts``. Fence: ``tests/unit/test_studio_core_reads.py``.
STUDIO_LIST_COLUMNS: Mapping[str, tuple[tuple[str, str, str], ...]] = {
    f"{one.id}.{r.op}": r.studio_columns
    for one in STUDIO_APPS for r in one.routes if r.studio_columns}


# ── The core writes of a Studio app (BRAIN-8c) ──────────────────────────────
#
# A Studio app asks to change a CRM deal or to add a project task. The member
# approves a card for each call. These views are apart from
# :data:`STUDIO_APPS`, because each reader of that tuple takes a row for a
# read, and they are not in :data:`APPS`. Fence:
# ``tests/unit/test_studio_core_writes.py`` holds the two pairs by hand.

#: The apps whose ``studio_write`` rows a Studio app changes, as views.
STUDIO_WRITE_APPS: tuple[App, ...] = (
    studio_write_view(CRM), studio_write_view(PROJECTS_DOOR))


def studio_write_op(app_id: object, op: object) -> DoorOp | None:
    """The core write *op* of the app *app_id* for a Studio app, or ``None``.
    The caller checks ``STUDIO_CORE_WRITES_ORGS`` first."""
    if not isinstance(app_id, str) or not isinstance(op, str):
        return None
    return next((found for one in STUDIO_WRITE_APPS if one.id == app_id
                 and (found := door_ops(one).get(op)) is not None), None)


# ── The sandbox door (SBX-2, ``agent_sandbox.md`` §12.2 decisions 2 and 7) ──
#
# The code of a user tool reads the CRM and Projects through the existing
# routes, as the member. A row joins only with ``sandbox=True`` on its own
# line (AD-3, D136). These apps are not in :data:`APPS`, so the MCP door
# serves none of their ops. Fence: ``tests/unit/test_sandbox_routes_coverage.py``.
#
# SBX-2d (task 3993): ``CONNECTIONS_DOOR`` adds one POST read of class A,
# ``POST /connections/api/{name}/read``. It is not in :data:`SANDBOX_ROUTES`,
# which holds GET reads only. The door admits it only through the hand-held
# set :data:`SANDBOX_POST_READ_PAIRS`.

#: The apps whose rows the sandbox door may read. No other app.
SANDBOX_APPS: tuple[App, ...] = (CRM, PROJECTS_DOOR, CONNECTIONS_DOOR)

#: Each ``(method, template)`` pair that a ``sandbox=True`` row names, mapped
#: to the read scope of its one app. The GET reads and the POST reads.
_SANDBOX_SCOPES: Mapping[tuple[str, str], str] = {
    (row.method, row.path): one.read_scope
    for one in SANDBOX_APPS for row in one.routes if row.sandbox
}

#: The allowlist of the sandbox door: GET reads of class A only.
SANDBOX_ROUTES: frozenset[tuple[str, str]] = frozenset(
    pair for pair in _SANDBOX_SCOPES if pair[0] == "GET")

#: SBX-2d: the POST reads of class A that the door admits with no ticket. A
#: person holds this set by hand. A row that sets ``sandbox_post_read`` with
#: no edit here stays refused, and the coverage fence fails.
SANDBOX_POST_READ_PAIRS: frozenset[tuple[str, str]] = frozenset({
    ("POST", "/connections/api/{name}/read"),
})

#: The read scope of each app of :data:`SANDBOX_APPS`.
SANDBOX_READ_SCOPES: frozenset[str] = frozenset(one.read_scope for one in SANDBOX_APPS)

#: SBX-2d (review finding F1): the read scopes that the build of a user tool
#: may offer. Only an app with a sandbox row that is not ``sandbox_post_read``
#: counts, because the box client sends GET only (decision 6). The client
#: slice removes this filter. Fence:
#: ``tests/unit/test_user_tool_build.py::test_sbx2d_clean_scopes_refuses_the_post_read_scope``.
SANDBOX_BUILD_READ_SCOPES: frozenset[str] = frozenset(
    one.read_scope for one in SANDBOX_APPS
    if any(row.sandbox and not row.sandbox_post_read for row in one.routes))

#: Each class X pair of :data:`SANDBOX_APPS`. The door answers 403 for it.
_SANDBOX_EXCLUDED: frozenset[tuple[str, str]] = frozenset(
    (row.method, row.path) for one in SANDBOX_APPS for row in one.routes if row.cls == "X"
)


def sandbox_scope(pair: tuple[str, str | None]) -> str | None:
    """The read scope that a pair of :data:`SANDBOX_ROUTES` or of
    :data:`SANDBOX_POST_READ_PAIRS` needs, or ``None`` for any pair off both
    lists."""
    method, template = pair
    if template is None:
        return None
    return _SANDBOX_SCOPES.get((method, template))


def sandbox_excluded(pair: tuple[str, str | None]) -> bool:
    """True when *pair* is a class X row of :data:`SANDBOX_APPS`."""
    method, template = pair
    return template is not None and (method, template) in _SANDBOX_EXCLUDED


# ── The writes of the sandbox door (SBX-3a, ``agent_sandbox.md`` §12.5) ─────
#
# Code in the sandbox writes only through the batch route. The gateway holds
# each row for a card, and runs an approved row as the member, through the
# route's own handler. A row joins only with ``sandbox_write=True`` on its own
# line. Fence: ``tests/unit/test_sandbox_routes_coverage.py``.

#: The one path in for a write of the sandbox door (decision 4).
SANDBOX_BATCH_PAIR: tuple[str, str] = ("POST", "/sandbox/v1/batch")

#: Each ``(method, template)`` pair that a ``sandbox_write=True`` row names,
#: mapped to the write scope of its one app.
_SANDBOX_WRITE_SCOPE_OF: Mapping[tuple[str, str], str] = {
    (row.method, row.path): one.write_scope
    for one in SANDBOX_APPS for row in one.routes if row.sandbox_write
}

#: The write rows of the sandbox door, each mapped to its class (B or C).
SANDBOX_WRITE_ROUTES: Mapping[tuple[str, str], str] = {
    (row.method, row.path): row.cls
    for one in SANDBOX_APPS for row in one.routes if row.sandbox_write
}

#: The write scope of each app of :data:`SANDBOX_APPS` that has a write row.
#: ``CONNECTIONS_DOOR`` has none, so the door has no ``connections:write``.
SANDBOX_WRITE_SCOPES: frozenset[str] = frozenset(
    one.write_scope for one in SANDBOX_APPS if any(row.sandbox_write for row in one.routes))


def sandbox_write_scope(pair: tuple[str, str | None]) -> str | None:
    """The write scope that a pair of :data:`SANDBOX_WRITE_ROUTES` needs, or
    ``None`` for any pair off the list."""
    method, template = pair
    if template is None:
        return None
    return _SANDBOX_WRITE_SCOPE_OF.get((method, template))


__all__ = [
    "APPS",
    "APP_ID_PATTERN",
    "ARG_KEY_PATTERN",
    "CLASSES",
    "CONNECTIONS_DOOR",
    "IF_MATCH_PATTERN",
    "KNOWLEDGE",
    "OP_PATTERN",
    "PROJECTS",
    "SANDBOX_APPS",
    "SANDBOX_BATCH_PAIR",
    "SANDBOX_BUILD_READ_SCOPES",
    "SANDBOX_POST_READ_PAIRS",
    "SANDBOX_READ_SCOPES",
    "SANDBOX_ROUTES",
    "SANDBOX_WRITE_ROUTES",
    "SANDBOX_WRITE_SCOPES",
    "STUDIO_APPS",
    "STUDIO_LIST_COLUMNS",
    "STUDIO_WRITE_APPS",
    "TOOL_APPS",
    "UUID_PATTERN",
    "VERSION_ARG",
    "App",
    "BadCall",
    "Call",
    "DoorOp",
    "Page",
    "Route",
    "app",
    "app_scopes",
    "build_call",
    "door_app",
    "door_op",
    "door_ops",
    "door_route",
    "door_routes",
    "every_app",
    "path_params",
    "route_for",
    "sandbox_excluded",
    "sandbox_scope",
    "sandbox_write_scope",
    "studio_read_op",
    "studio_write_op",
]

