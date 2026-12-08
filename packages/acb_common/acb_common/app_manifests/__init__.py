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
)
from acb_common.app_manifests.base import door_routes as _door_routes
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


# ── The sandbox door (SBX-2, ``agent_sandbox.md`` §12.2 decisions 2 and 7) ──
#
# The code of a user tool reads the CRM and Projects through the existing
# routes, as the member. A row joins only with ``sandbox=True`` on its own
# line (AD-3, D136). These two apps are not in :data:`APPS`, so the MCP door
# serves none of their ops. Fence: ``tests/unit/test_sandbox_routes_coverage.py``.

#: The apps whose rows the sandbox door may read. No other app.
SANDBOX_APPS: tuple[App, ...] = (CRM, PROJECTS_DOOR)

#: Each ``(method, template)`` pair that a ``sandbox=True`` row names, mapped
#: to the read scope of its one app.
_SANDBOX_SCOPES: Mapping[tuple[str, str], str] = {
    (row.method, row.path): one.read_scope
    for one in SANDBOX_APPS for row in one.routes if row.sandbox
}

#: The allowlist of the sandbox door: GET reads of class A only.
SANDBOX_ROUTES: frozenset[tuple[str, str]] = frozenset(_SANDBOX_SCOPES)

#: The read scope of each app of :data:`SANDBOX_APPS`.
SANDBOX_READ_SCOPES: frozenset[str] = frozenset(one.read_scope for one in SANDBOX_APPS)

#: Each class X pair of :data:`SANDBOX_APPS`. The door answers 403 for it.
_SANDBOX_EXCLUDED: frozenset[tuple[str, str]] = frozenset(
    (row.method, row.path) for one in SANDBOX_APPS for row in one.routes if row.cls == "X"
)


def sandbox_scope(pair: tuple[str, str | None]) -> str | None:
    """The read scope that a pair of :data:`SANDBOX_ROUTES` needs, or ``None``
    for any pair off the list."""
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

#: The write scope of each app of :data:`SANDBOX_APPS`.
SANDBOX_WRITE_SCOPES: frozenset[str] = frozenset(one.write_scope for one in SANDBOX_APPS)


def sandbox_write_scope(pair: tuple[str, str | None]) -> str | None:
    """The write scope that a pair of :data:`SANDBOX_WRITE_ROUTES` needs, or
    ``None`` for any pair off the list."""
    method, template = pair
    if template is None:
        return None
    return _SANDBOX_WRITE_SCOPE_OF.get((method, template))


# ── The screen door (STU-CF-R3 B1, ``ai_studio.md`` §14 Group R3) ────────────
#
# A custom screen of a Studio app reads the CRM, tasks and the calendar list as
# the viewer, with a ``core:<app>.<kind>.<verb>`` action. The allowlist is the
# rows that already set ``sandbox=True``: they mean "member code reaches this
# core row as the member". No row gets an ``op``, so the MCP door serves none
# of them (MCP-P2a and AD-3 own that). The table below names only the reads of
# R3. A pair that is not a ``sandbox`` row stops the import, so no write and no
# calendar create can join. Fence: ``tests/unit/test_sandbox_routes_coverage.py``.

#: ``(app, kind, verb)`` of each core read of a screen, mapped to its
#: ``(method, template)``. ``companies`` is the CRM kind ``organizations``.
SCREEN_OPS: Mapping[tuple[str, str, str], tuple[str, str]] = {
    ("crm", "deals", "list"): ("GET", "/crm/deals"),
    ("crm", "deals", "get"): ("GET", "/crm/deals/{record_id}"),
    ("crm", "companies", "list"): ("GET", "/crm/organizations"),
    ("crm", "companies", "get"): ("GET", "/crm/organizations/{record_id}"),
    ("crm", "contacts", "list"): ("GET", "/crm/contacts"),
    ("crm", "contacts", "get"): ("GET", "/crm/contacts/{record_id}"),
    ("projects", "tasks", "list"): ("GET", "/projects/tasks"),
    ("projects", "tasks", "get"): ("GET", "/projects/tasks/{task_id}"),
    ("projects", "calendar", "list"): ("GET", "/projects/calendar"),
}


#: The query key of the page size of each core list of a screen that pages,
#: by its ``(method, template)``. Each route reads ``page`` in units of this
#: key, so the door sets it to at most 50 and a page skips no row. The calendar
#: list has no page: it reads one window, and the door cuts it to 50 rows.
#: Fence: ``tests/unit/test_studio_screen_sdk.py``.
SCREEN_PAGE_KEYS: Mapping[tuple[str, str], str] = {
    ("GET", "/crm/deals"): "page_size",
    ("GET", "/crm/organizations"): "page_size",
    ("GET", "/crm/contacts"): "page_size",
    ("GET", "/projects/tasks"): "page_size",
}

if not set(SCREEN_PAGE_KEYS) <= set(SCREEN_OPS.values()):
    raise ValueError("SCREEN_PAGE_KEYS names a pair that is not a screen op")


def screen_page_key(door: DoorOp) -> str | None:
    """The query key of the page size of the core read *door* of a screen, or
    ``None`` for a read with no page."""
    return SCREEN_PAGE_KEYS.get((door.route.method, door.route.path))


def _screen_rows() -> Mapping[tuple[str, str, str], DoorOp]:
    """The row of each entry of :data:`SCREEN_OPS`. Each pair must be a
    ``sandbox`` read of its app, else the import stops."""
    apps = {"crm": CRM, "projects": PROJECTS_DOOR}
    out: dict[tuple[str, str, str], DoorOp] = {}
    for key, pair in SCREEN_OPS.items():
        one = apps.get(key[0])
        row = next((r for r in one.routes if (r.method, r.path) == pair), None) if one else None
        if row is None or not row.sandbox or pair not in SANDBOX_ROUTES:
            raise ValueError(f"screen op {key}: {pair} is not a sandbox read")
        out[key] = DoorOp(app=one, route=row)  # type: ignore[arg-type]
    return out


_SCREEN_ROWS: Mapping[tuple[str, str, str], DoorOp] = _screen_rows()


def screen_ids() -> tuple[str, ...]:
    """The ``uses`` of each core read of a screen, as the catalog lists them."""
    return tuple(f"core:{a}.{k}.{v}" for a, k, v in SCREEN_OPS)


def screen_op(app_id: object, kind: object, verb: object) -> DoorOp | None:
    """The row of one core read of a screen, or ``None``. Its ``route`` is a
    ``sandbox`` GET of class A, and its ``op`` is empty."""
    if not all(isinstance(x, str) for x in (app_id, kind, verb)):
        return None
    return _SCREEN_ROWS.get((str(app_id), str(kind), str(verb)))


# ── The core writes of a screen (STU-CF-R3 B2, ``ai_studio.md`` §14 Group R3) ─
#
# A custom screen changes a CRM record or a task as the viewer, after a click
# of the viewer. Each write is a ``sandbox_write`` row with a fixed method and
# path, and no row gets an ``op``. The table names only the writes of B2: no
# create of a deal, a company or a contact, no delete, and no calendar create.
# A pair that is not a ``sandbox_write`` row of class B stops the import.
# Fence: ``tests/unit/test_sandbox_routes_coverage.py``.

#: ``(app, kind, verb)`` of each core write of a screen, mapped to its
#: ``(method, template)``. ``companies`` is the CRM kind ``organizations``.
SCREEN_WRITE_OPS: Mapping[tuple[str, str, str], tuple[str, str]] = {
    ("crm", "deals", "update"): ("PATCH", "/crm/deals/{record_id}"),
    ("crm", "companies", "update"): ("PATCH", "/crm/organizations/{record_id}"),
    ("crm", "contacts", "update"): ("PATCH", "/crm/contacts/{record_id}"),
    ("projects", "tasks", "create"): ("POST", "/projects/tasks"),
    ("projects", "tasks", "update"): ("PATCH", "/projects/tasks/{task_id}"),
}

_TASK_FIELDS = ("title", "description", "importance", "leveraged", "estimate_mins",
                "start_date", "due_at", "tags", "status_id")

#: The ONLY keys of ``values`` that each core write of a screen takes: plain
#: fields of the record, read from ``DealIn``, ``OrganizationIn`` and
#: ``ContactIn`` of ``crm/core.py``, and ``TaskIn``, ``TaskPatchIn`` and
#: ``TaskCreateIn`` of Projects. The door refuses each other key with 422
#: ``bad_args``, so a key that a model drops, or adds later, never reaches the
#: app. No relation id is here: the CRM does not check ``company_id`` or
#: ``lead_id`` for the tenant. ``status_id`` is here because Projects checks it
#: against the project (``require_status_in_project``). ``project_id`` is the
#: target of a create, and Projects gives 404 for a project that the viewer
#: cannot see. ``expected_version`` becomes the ``If-Match`` of a task update.
#: Fence: ``tests/unit/test_studio_screen_core_writes.py``.
SCREEN_WRITE_FIELDS: Mapping[tuple[str, str, str], frozenset[str]] = {
    ("crm", "deals", "update"): frozenset({
        "name", "amount", "currency", "probability", "expected_close_date",
        "next_step", "description"}),
    ("crm", "companies", "update"): frozenset({
        "name", "website", "industry", "no_of_employees", "annual_revenue", "phone",
        "email", "address", "description", "linkedin_url"}),
    ("crm", "contacts", "update"): frozenset({
        "first_name", "last_name", "email", "phone", "mobile", "title", "description",
        "linkedin_url"}),
    ("projects", "tasks", "create"): frozenset({"project_id", *_TASK_FIELDS}),
    ("projects", "tasks", "update"): frozenset({"expected_version", *_TASK_FIELDS}),
}

#: The keys of ``values`` that a core write must hold.
SCREEN_WRITE_REQUIRED: Mapping[tuple[str, str, str], frozenset[str]] = {
    ("projects", "tasks", "create"): frozenset({"project_id"}),
}

#: The keys that no row of :data:`SCREEN_WRITE_FIELDS` may ever hold. Each one
#: names an org, a member or an agent, sets who sees a record, links a record
#: that the app does not check for the tenant, or runs a command. The import
#: stops when a row allows one. Fence:
#: ``tests/unit/test_sandbox_routes_coverage.py``.
SCREEN_WRITE_REFUSED_KEYS: frozenset[str] = frozenset({
    "organization_id", "org_id", "tenant_id", "created_by", "updated_by",
    "owner_email", "owner", "assignees", "agent_label", "check_text",
    "epic_contract", "goal_task_id", "parent_task_id", "company_id", "lead_id",
    "contact_ids", "deal_id", "contact_id", "pipeline_id", "lost_reason_id",
    "type_id", "custom", "custom_fields", "source", "completed_at", "visibility",
    "private", "is_private", "zoho_id"})


def _screen_write_rows() -> Mapping[tuple[str, str, str], DoorOp]:
    """The row of each entry of :data:`SCREEN_WRITE_OPS`. Each pair must be a
    ``sandbox_write`` row of class B with no op, else the import stops."""
    apps = {"crm": CRM, "projects": PROJECTS_DOOR}
    out: dict[tuple[str, str, str], DoorOp] = {}
    for key, pair in SCREEN_WRITE_OPS.items():
        one = apps.get(key[0])
        row = next((r for r in one.routes if (r.method, r.path) == pair), None) if one else None
        if (row is None or not row.sandbox_write or row.cls != "B" or row.op
                or pair not in SANDBOX_WRITE_ROUTES or row.method not in ("POST", "PATCH")):
            raise ValueError(f"screen write {key}: {pair} is not a sandbox write of class B")
        out[key] = DoorOp(app=one, route=row)  # type: ignore[arg-type]
    return out


_SCREEN_WRITE_ROWS: Mapping[tuple[str, str, str], DoorOp] = _screen_write_rows()


def _screen_write_fields() -> Mapping[tuple[str, str], tuple[frozenset[str], frozenset[str]]]:
    """The allowed and the required keys of each core write, by its
    ``(method, template)``. A row with no list, a list that holds a key of
    :data:`SCREEN_WRITE_REFUSED_KEYS` or a path parameter, or a required key
    that is not allowed stops the import."""
    if set(SCREEN_WRITE_FIELDS) != set(SCREEN_WRITE_OPS):
        raise ValueError("each screen write needs its list of fields, and only those")
    out: dict[tuple[str, str], tuple[frozenset[str], frozenset[str]]] = {}
    for key, pair in SCREEN_WRITE_OPS.items():
        allowed = SCREEN_WRITE_FIELDS[key]
        required = SCREEN_WRITE_REQUIRED.get(key, frozenset())
        bad = (allowed & SCREEN_WRITE_REFUSED_KEYS) | (allowed & set(path_params(pair[1])))
        if bad or not required <= allowed:
            raise ValueError(f"screen write {key}: the fields {sorted(bad or required)} are refused")
        out[pair] = (allowed, required)
    return out


_SCREEN_WRITE_FIELDS_BY_ROUTE = _screen_write_fields()

if set(SCREEN_WRITE_OPS) & set(SCREEN_OPS):
    raise ValueError("a screen op is a read or a write, not both")


def screen_write_ids() -> tuple[str, ...]:
    """The ``uses`` of each core write of a screen, as the catalog lists them."""
    return tuple(f"core:{a}.{k}.{v}" for a, k, v in SCREEN_WRITE_OPS)


def screen_write_op(app_id: object, kind: object, verb: object) -> DoorOp | None:
    """The row of one core write of a screen, or ``None``. Its ``route`` is a
    ``sandbox_write`` POST or PATCH of class B, and its ``op`` is empty."""
    if not all(isinstance(x, str) for x in (app_id, kind, verb)):
        return None
    return _SCREEN_WRITE_ROWS.get((str(app_id), str(kind), str(verb)))


def screen_write_fields(door: DoorOp) -> tuple[frozenset[str], frozenset[str]] | None:
    """The allowed and the required keys of ``values`` of the core write
    *door*, or ``None`` for a row that is not a core write of a screen."""
    return _SCREEN_WRITE_FIELDS_BY_ROUTE.get((door.route.method, door.route.path))


__all__ = [
    "APPS",
    "APP_ID_PATTERN",
    "ARG_KEY_PATTERN",
    "CLASSES",
    "IF_MATCH_PATTERN",
    "KNOWLEDGE",
    "OP_PATTERN",
    "PROJECTS",
    "SANDBOX_APPS",
    "SANDBOX_BATCH_PAIR",
    "SANDBOX_READ_SCOPES",
    "SANDBOX_ROUTES",
    "SANDBOX_WRITE_ROUTES",
    "SANDBOX_WRITE_SCOPES",
    "SCREEN_OPS",
    "SCREEN_PAGE_KEYS",
    "SCREEN_WRITE_FIELDS",
    "SCREEN_WRITE_OPS",
    "SCREEN_WRITE_REFUSED_KEYS",
    "SCREEN_WRITE_REQUIRED",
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
    "screen_ids",
    "screen_op",
    "screen_page_key",
    "screen_write_fields",
    "screen_write_ids",
    "screen_write_op",
]

