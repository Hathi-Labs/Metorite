"""WS-STU I8a — Connect in place, the backend half, with no database.

Spec: ``project-docs/specs/ai_studio.md`` §8.1 and §14 I8a, and
``project-docs/specs/integrations_console.md`` §3.2 and §3.5. Code: the route
``GET /studio/packages/{id}/connections`` (``routes/studio/connections.py``)
and the provider-level map ``setup_href_for`` with ``may_connect`` in
``routes/integrations_connections.py``. The R8 twin is
``tests/unit/test_studio_connect_in_place_r8.py``.

The checks here:

1. ``setup_href_for``. Each provider of the connector list (IN-11) links to
   the connect flow of its owning app. Calendar opens its settings sheet and
   Drive opens the Sources view of Knowledge (the fix of I8a). WhatsApp opens
   the API keys view of the console (D241.18). The IN-11 name
   ``console`` is the registry's ``integrations``. ``mcp:<server>`` opens the
   Add form of the console with the name. A bad server name and an unknown id
   open the console.
2. The registry row of a calendar or a Drive connection names its own app
   and links to it, not to the console.
3. ``may_connect``. A holder of ``integrations:manage`` may connect each
   name. A member may connect a member connection of the list only: an org
   connection, an MCP server and an unknown id need the right (§3.5).
4. The read's shape. One row for each name of the draft, in order, with the
   seven keys ``name``, ``label``, ``met``, ``checkable``, ``setup_href``,
   ``can_connect`` and ``asked`` (I8b-1a). ``met`` is the answer of ``met_connections`` for the
   session member. A provider outside the registry (a mailbox, a number, a
   key of the console) is not checkable and offers no Connect.
   ``OUTSIDE_REGISTRY`` comes from the connector list, and it agrees with the
   registry writers and with each ``_MET*`` statement.
5. The order of the checks. ``STUDIO_ORGS`` off, a bad id and the gate off
   each answer 404 and open no session. With the gate off nothing reads the
   registry. Another member's package is 404, and the met set is not read.
   A draft with no connection reads no met set.
6. The source. The route module reads no right, keeps no copy of the map,
   runs no SQL, and calls ``met_connections`` once and ``met_providers``
   never. The handler reads the switch on its first line.
7. The R8 twin is in the ``--must-run`` lists of both workflows.
8. WS-STU I10a-3. A ``member`` line that reads ``missing`` reads ``broken``
   when the caller's OWN row of the name stopped working. A connected row
   with too few scopes stays ``reconnect``, and an ``org`` need stays
   ``org_approval``. With no unmet ``member`` need, the read of the own rows
   is never called.

**R7.** M1: drop ``calendar`` from ``_SETUP_HREF``. Checks 1 and 2 go red.
M2: return ``True`` from ``may_connect`` for every caller. Check 3 goes red.
M3: move the gate check below the session. Check 5 goes red. M4: drop
``checkable(name) and`` from ``can_connect``. Check 4 goes red.
"""

from __future__ import annotations

import ast
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import connector_list as cl
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.connections import store as conn_store
from gateway.package_host.resolve import Met
from gateway.routes import integrations_connections as ic
from gateway.routes.studio import actions, connections
from gateway.studio import packages_store as store

ROOT = Path(__file__).resolve().parents[2]
ORG = str(uuid.uuid4())
OWEN = "owen@i8a.test"
BEN = "ben@i8a.test"
PID = str(uuid.uuid4())
PATH = f"/studio/packages/{PID}/connections"
NOT_FOUND = {"detail": "Not found"}
MEMBER = ["feature:studio"]
ADMIN = ["feature:studio", "integrations:manage"]
ROW_KEYS = {"name", "label", "as", "met", "reason", "checkable", "setup_href", "can_connect",
            "asked"}
SRC = ROOT / "apps/services/gateway/gateway/routes/studio/connections.py"


def _user(email: str = OWEN, grants: list[str] | None = None) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(grants if grants is not None else MEMBER))


# ── 1. setup_href_for ──────────────────────────────────────────────────────


@pytest.mark.parametrize("provider,href", [
    ("zoho", "/crm"),
    ("mailbox", "/email"),
    # D241.18 (QW-4): no link goes into the WhatsApp app. The link names the tile.
    ("whatsapp", "/integrations?view=keys&service=whatsapp"),
    ("google_calendar", "/calendar?settings=1"),
    ("outlook_calendar", "/calendar?settings=1"),
    ("google_drive", "/knowledge/sources"),
    ("github", "/integrations"),
    ("apollo", "/integrations"),
    ("mcp", "/integrations"),
    ("not_a_provider", "/integrations"),
    ("mcp:tally", "/integrations?add=mcp&name=tally"),
    ("mcp:my-erp-2", "/integrations?add=mcp&name=my-erp-2"),
    ("mcp:Bad_Name", "/integrations"),
    ("mcp:a/../b", "/integrations"),
    ("mcp:", "/integrations"),
])
def test_setup_href_for_each_provider(provider: str, href: str) -> None:
    assert ic.setup_href_for(provider) == href


def test_each_owning_app_of_the_list_has_its_own_link() -> None:
    """No row of the connector list falls through to the console by
    accident. Only ``console`` and ``integrations`` link to the console."""
    for row in cl.connector_rows():
        app = row["owning_app"]
        expected = "integrations" if app == "console" else app
        assert ic._app_of(app) == expected, row["id"]
        assert ic.setup_href_for(row["id"]) == ic._SETUP_HREF[expected], row["id"]


def test_the_console_name_is_the_registry_name() -> None:
    assert ic._app_of("console") == "integrations"
    assert ic._app_of("integrations") == "integrations"
    assert ic._app_of("nope") == "integrations"
    assert ic._app_of(None) == "integrations"


# ── 2. The registry row of a calendar and a Drive connection ───────────────


def _conn(provider: str, app: str) -> conn_store.Connection:
    now = datetime(2026, 11, 14, tzinfo=UTC)
    return conn_store.Connection(
        id=str(uuid.uuid4()), organization_id=ORG, provider=provider, owning_app=app,
        scope_kind=conn_store.SCOPE_MEMBER, member_email=BEN, status="connected",
        provider_meta={}, scopes=(), connected_by=BEN, last_sync_at=None, last_error=None,
        created_at=now, updated_at=now)


@pytest.mark.parametrize("provider,app,href", [
    ("google_calendar", "calendar", "/calendar?settings=1"),
    ("outlook_calendar", "calendar", "/calendar?settings=1"),
    ("google_drive", "knowledge", "/knowledge/sources"),
])
def test_a_calendar_or_drive_row_links_to_its_own_app(provider: str, app: str, href: str) -> None:
    row = ic._registry_row(_conn(provider, app), _user(grants=ADMIN))
    assert (row.owning_app, row.setup_href) == (app, href)


def test_an_unknown_app_of_a_row_still_links_to_the_console() -> None:
    row = ic._registry_row(_conn("acme", "acme_app"), _user(grants=ADMIN))
    assert (row.owning_app, row.setup_href) == ("integrations", "/integrations")


# ── 3. may_connect ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("provider", [
    "zoho", "github", "apollo", "mcp:tally", "not_a_provider", "google_calendar", "mailbox",
])
def test_a_holder_of_integrations_manage_may_connect_each_name(provider: str) -> None:
    assert ic.may_connect(_user(grants=ADMIN), provider) is True


@pytest.mark.parametrize("provider,allowed", [
    ("google_calendar", True),
    ("outlook_calendar", True),
    ("google_drive", True),
    ("mailbox", True),
    ("whatsapp", True),
    ("zoho", False),
    ("github", False),
    ("apollo", False),
    ("mcp", False),
    ("mcp:tally", False),
    ("not_a_provider", False),
])
def test_a_member_may_connect_a_member_connection_only(provider: str, allowed: bool) -> None:
    assert ic.may_connect(_user(grants=MEMBER), provider) is allowed


def test_the_member_scope_comes_from_the_list() -> None:
    member = {r["id"] for r in cl.connector_rows() if r["scope"] == "member"}
    assert member == {"mailbox", "whatsapp", "google_calendar", "outlook_calendar",
                      "google_drive"}
    for row in cl.connector_rows():
        assert ic.may_connect(_user(grants=MEMBER), row["id"]) is (row["id"] in member)


# ── 4 and 5. The read ──────────────────────────────────────────────────────


class _World:
    def __init__(self) -> None:
        self.sessions = 0
        self.met_reads: list[str] = []
        self.owner = OWEN
        self.names: Any = ["zoho", "mcp:tally", "google_calendar"]
        self.met_org: Any = frozenset({"zoho"})
        self.met_member: Any = frozenset()
        #: I8b-1a: the reads of the asks, and the names that the caller asked for.
        self.asked_reads: list[tuple[str, list[str]]] = []
        self.asked: frozenset[str] = frozenset()
        #: I10a-3: the reads of the own broken rows, and the names whose own row broke.
        self.broken_reads: list[tuple[str, str, list[str]]] = []
        self.broken: frozenset[str] = frozenset()


def _package(manifest: dict[str, Any]) -> store.Package:
    now = datetime(2026, 11, 14, tzinfo=UTC)
    return store.Package(
        id=PID, slug="app-12345678", name="App", description="", owner_email=OWEN,
        visibility="private", status="draft", manifest=manifest, live_version=None,
        created_at=now, updated_at=now)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> _World:
    w = _World()

    @asynccontextmanager
    async def session() -> Any:
        w.sessions += 1
        yield object()

    async def get_package(db: Any, member: str, pid: str, **_k: Any) -> store.Package | None:
        if member != w.owner or pid != PID:
            return None
        manifest: dict[str, Any] = {"studio": 1, "id": "app", "name": "App", "purpose": "T"}
        if w.names is not None:
            manifest["connections"] = w.names
        return _package(manifest)

    async def met_connections(db: Any, *, viewer: str) -> Met:
        w.met_reads.append(viewer)
        # I9a: the real answer is a Met pair. A set here hid a merge bug once.
        org = w.met_org if isinstance(w.met_org, dict) else frozenset(w.met_org)
        member = w.met_member if isinstance(w.met_member, dict) else frozenset(w.met_member)
        return Met(org=org, member=member)

    async def asked_by(db: Any, org: str, member: str, providers: Any) -> frozenset[str]:
        w.asked_reads.append((member, list(providers)))
        return w.asked & frozenset(providers)

    monkeypatch.setattr(connections, "_tenant_session", session)
    monkeypatch.setattr(connections.store, "get_package", get_package)
    monkeypatch.setattr(connections.host_resolve, "met_connections", met_connections)
    async def own_broken_providers(db: Any, org: str, member: str,
                                   providers: Any) -> frozenset[str]:
        w.broken_reads.append((org, member, list(providers)))
        return w.broken & frozenset(providers)

    monkeypatch.setattr(connections.attention, "asked_by", asked_by)
    monkeypatch.setattr(connections.connections_store, "own_broken_providers",
                        own_broken_providers)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "*")
    return w


def _client(user: UserContext) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app, raise_server_exceptions=False)


def test_the_read_answers_one_row_for_each_name_in_order(world: _World) -> None:
    r = _client(_user()).get(PATH)
    assert r.status_code == 200, r.text
    rows = r.json()["connections"]
    assert [x["name"] for x in rows] == ["zoho", "mcp:tally", "google_calendar"]
    assert all(set(x) == ROW_KEYS for x in rows)
    # I9b-1: a draft is never an approved install, so an org need with an org row waits
    # for an admin (`org_approval`), and `met` is False.
    assert rows[0] == {"name": "zoho", "label": "Zoho CRM", "as": "org", "met": False,
                       "reason": "org_approval", "checkable": True, "setup_href": "/crm",
                       "can_connect": False, "asked": False}
    assert rows[1] == {"name": "mcp:tally", "label": "tally", "as": "org", "met": False,
                       "reason": "org_approval", "checkable": True,
                       "setup_href": "/integrations?add=mcp&name=tally", "can_connect": False,
                       "asked": False}
    assert rows[2] == {"name": "google_calendar", "label": "Google Calendar", "as": "member",
                       "met": False, "reason": "missing", "checkable": True,
                       "setup_href": "/calendar?settings=1", "can_connect": True, "asked": False}
    assert world.sessions == 1
    assert world.met_reads == [OWEN]
    # I8b-1a: one read of the asks, for the names that are not met only. I9b-1: an org
    # need of a draft is never met, so its name is read too.
    assert world.asked_reads == [(OWEN, ["zoho", "mcp:tally", "google_calendar"])]


def test_a_row_is_met_by_the_set_of_its_own_need(world: _World) -> None:
    """I9a: a ``member`` need is met only by a row of the caller, an ``org`` need
    only by an org row. The step reads the SAME set as the door, per need."""
    world.names = [{"name": "zoho", "as": "org"}, {"name": "google_drive", "as": "member"},
                   {"name": "mcp:tally", "as": "org"}, {"name": "google_calendar", "as": "member"}]
    world.met_org = frozenset({"zoho", "google_calendar"})   # a member need, an org row only
    world.met_member = frozenset({"google_drive", "mcp:tally"})  # an org need, a member row only
    rows = _client(_user()).get(PATH).json()["connections"]
    assert [(x["name"], x["met"]) for x in rows] == [
        ("zoho", False), ("google_drive", True), ("mcp:tally", False), ("google_calendar", False)]
    assert [x["reason"] for x in rows] == ["org_approval", "ok", "org_approval", "missing"]


def test_i9b1_the_step_says_the_reason_of_each_need(world: _World) -> None:
    """I9b-1. ``reason`` is ok, missing, reconnect or org_approval. A draft is never an
    approved install, so an org need with a good org row is ``org_approval``."""
    world.names = [
        {"name": "google_drive", "as": "member", "scopes": ["a", "b"]},
        {"name": "google_calendar", "as": "member", "scopes": ["a", "b"]},
        {"name": "github", "as": "member", "scopes": ["a"]},
        {"name": "zoho", "as": "org", "scopes": ["a"]},
        {"name": "mcp:tally", "as": "org", "scopes": ["a"]},
        {"name": "outlook_calendar", "as": "member"},
    ]
    world.met_member = {"google_drive": (frozenset({"a", "b", "c"}),),
                        "google_calendar": (frozenset({"a"}),),
                        "github": (frozenset(),),
                        "outlook_calendar": (frozenset(),)}
    world.met_org = {"zoho": (frozenset({"a"}),), "mcp:tally": (frozenset({"b"}),)}
    rows = _client(_user()).get(PATH).json()["connections"]
    assert [(x["name"], x["met"], x["reason"]) for x in rows] == [
        ("google_drive", True, "ok"), ("google_calendar", False, "reconnect"),
        ("github", False, "reconnect"), ("zoho", False, "org_approval"),
        ("mcp:tally", False, "org_approval"), ("outlook_calendar", True, "ok")]
    # Each row names its account, so the IDE can word the reconnect of an org need.
    assert [x["as"] for x in rows] == ["member", "member", "member", "org", "org", "member"]


def test_connection_rows_need_a_scopes_item_and_fail_closed() -> None:
    """I9b-1 review. A need of two items has no default of "no scopes": it raises."""
    with pytest.raises(IndexError):
        connections.connection_rows([("zoho", "member")], Met(member=frozenset({"zoho"})), _user())
    rows = connections.connection_rows([("zoho", "member", ())],
                                       Met(member=frozenset({"zoho"})), _user())
    assert rows[0]["met"] is True


def test_asked_follows_the_set_of_its_own_need(world: _World) -> None:
    """I8b-1a with I9a and I9b-1: the read asks for the asks of each line that the
    rule of its own need does not meet. A member row of the caller leaves an ``org``
    line unmet, so its ask shows. An org row never meets an ``org`` need of a draft
    (``org_approval``), so that ask shows too. A met line reads ``asked`` False, and
    its name is not read."""
    world.names = [{"name": "zoho", "as": "org"}, {"name": "google_drive", "as": "member"},
                   {"name": "mcp:tally", "as": "org"}, {"name": "outlook_calendar", "as": "member"}]
    world.met_org = frozenset({"google_drive", "mcp:tally"})  # a member need, an org row only
    world.met_member = frozenset({"zoho", "outlook_calendar"})  # an org need, a member row only
    world.asked = frozenset({"zoho", "google_drive", "mcp:tally", "outlook_calendar"})
    rows = _client(_user()).get(PATH).json()["connections"]
    assert [(x["name"], x["met"], x["asked"]) for x in rows] == [
        ("zoho", False, True), ("google_drive", False, True), ("mcp:tally", False, True),
        ("outlook_calendar", True, False)]
    assert world.asked_reads == [(OWEN, ["zoho", "google_drive", "mcp:tally"])]


def test_a_plain_name_takes_its_as_from_the_connector_list(world: _World) -> None:
    """``zoho`` is an org need and ``google_calendar`` a member need, as the door reads them."""
    world.met_org = frozenset()
    world.met_member = frozenset({"zoho", "google_calendar"})
    rows = _client(_user()).get(PATH).json()["connections"]
    assert {x["name"]: x["met"] for x in rows} == {
        "zoho": False, "mcp:tally": False, "google_calendar": True}


def test_a_declared_as_that_differs_from_the_connector_scope_offers_no_connect(world: _World) -> None:
    """I9a review P2. A Connect writes a row of the scope of the connector, so when the
    declared `as` differs, no Connect can meet the need: ``can_connect`` is False."""
    world.names = [{"name": "google_calendar", "as": "org"}, {"name": "zoho", "as": "member"},
                   {"name": "google_calendar", "as": "member"}, {"name": "zoho", "as": "org"}]
    rows = _client(_user(grants=ADMIN)).get(PATH).json()["connections"]
    assert [x["can_connect"] for x in rows] == [False, False, True, True]


def test_an_admin_may_connect_each_row(world: _World) -> None:
    rows = _client(_user(grants=ADMIN)).get(PATH).json()["connections"]
    assert [x["can_connect"] for x in rows] == [True, True, True]


@pytest.mark.parametrize("grants", [MEMBER, ADMIN])
def test_an_unknown_provider_id_reads_its_own_id_and_is_blocked(world: _World, grants: list[str]) -> None:
    """Round 3. No registry writer writes an id off the list, so the read never
    meets it: it is not checkable and offers no Connect, for an admin too."""
    world.names = ["acme"]
    rows = _client(_user(grants=grants)).get(PATH).json()["connections"]
    assert rows == [{"name": "acme", "label": "acme", "as": "org", "met": False,
                     "reason": "org_approval", "checkable": False,
                     "setup_href": "/integrations", "can_connect": False, "asked": False}]


@pytest.mark.parametrize("grants", [MEMBER, ADMIN])
def test_a_bare_mcp_and_an_id_off_the_list_are_blocked(world: _World, grants: list[str]) -> None:
    """Round 3 P1. The grammar takes the bare id ``mcp`` and any id such as
    ``slack``. No writer writes either (a server is ``mcp:<server>``), so both
    are blocked: ``checkable`` and ``can_connect`` are False for each caller.
    A real ``mcp:<server>`` stays checkable."""
    world.names = ["mcp", "slack", "mcp:tally"]
    rows = _client(_user(grants=grants)).get(PATH).json()["connections"]
    assert [(r["name"], r["label"], r["met"], r["checkable"], r["can_connect"]) for r in rows] == [
        ("mcp", "Another system", False, False, False),
        ("slack", "slack", False, False, False),
        ("mcp:tally", "tally", False, True, grants == ADMIN),
    ]


@pytest.mark.parametrize("name,expected", [
    ("mcp:tally", True), ("mcp:my-erp-2", True), ("zoho", True), ("github", True),
    ("google_calendar", True), ("outlook_calendar", True), ("google_drive", True),
    ("mcp", False), ("slack", False), ("mailbox", False), ("whatsapp", False), ("apollo", False),
    ("smtp", False), ("mcp:", False), ("mcp:Bad_Name", False),
])
def test_checkable_is_true_only_for_a_name_the_registry_can_hold(name: str, expected: bool) -> None:
    assert connections.checkable(name) is expected


@pytest.mark.parametrize("grants", [MEMBER, ADMIN])
def test_a_provider_outside_the_registry_is_not_checkable_and_offers_no_connect(
    world: _World, grants: list[str],
) -> None:
    """A mailbox and a WhatsApp number live outside the registry, so the read
    cannot meet them (I9). Their row says so, and a Connect would never turn
    the line connected, so there is none, for an admin too."""
    world.names = ["mailbox", "whatsapp", "apollo", "zoho"]
    rows = _client(_user(grants=grants)).get(PATH).json()["connections"]
    assert [(r["name"], r["met"], r["checkable"], r["can_connect"]) for r in rows] == [
        ("mailbox", False, False, False), ("whatsapp", False, False, False),
        ("apollo", False, False, False), ("zoho", False, True, grants == ADMIN)]
    assert rows[0]["label"] == "Email account"


#: The three store functions that write a provider into the registry.
_REGISTRY_WRITES = frozenset({"save_credential", "save_credential_by_id", "save_no_secret", "save_headers"})


def _registry_writers() -> dict[str, set[str]]:
    """Each module that writes a row of the registry, with the provider values
    it writes, read from its own code. ``mcp:`` is a family: one row for each
    server. :func:`_writer_files` fails when a new writer module appears."""
    from gateway.connections import github as gh
    from gateway.connections import mcp as mcp_registry
    from gateway.routes import integrations_api_connect as api_connect
    from gateway.routes.crm import connection as crm
    from gateway.routes.knowledge import sources as drive
    from gateway.routes.tasks import calendar_connections as cal_routes

    return {
        "apps/services/gateway/gateway/connections/github.py": {gh.PROVIDER},
        "apps/services/gateway/gateway/routes/integrations_api_connect.py": {
            api_connect.PROVIDER, api_connect.SALESFORCE_PROVIDER},
        "apps/services/gateway/gateway/connections/mcp.py": {mcp_registry.PREFIX},
        "apps/services/gateway/gateway/routes/crm/connection.py": {crm.PROVIDER},
        "apps/services/gateway/gateway/routes/knowledge/sources.py": {drive.GOOGLE_DRIVE},
        "apps/services/gateway/gateway/routes/tasks/calendar_connections.py":
            set(cal_routes.ROWS.values()),
    }


def _calls_a_registry_write(text: str) -> bool:
    """True when *text* calls a registry write of the store: ``store.save_headers(...)``,
    a bare ``save_headers(...)`` after ``from ... import save_headers``, or a
    name that such an import aliases (``import save_headers as put``)."""
    tree = ast.parse(text)
    names = set(_REGISTRY_WRITES)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names |= {a.asname for a in node.names if a.name in _REGISTRY_WRITES and a.asname}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Attribute) and node.func.attr in _REGISTRY_WRITES:
            return True
        if isinstance(node.func, ast.Name) and node.func.id in names:
            return True
    return False


def _writer_files(roots: tuple[Path, ...] | None = None, base: Path = ROOT) -> set[str]:
    """Each Python file under *roots* (``apps/`` and ``packages/``) that calls a
    registry write of the store, by the syntax tree."""
    found: set[str] = set()
    for top in roots or (ROOT / "apps", ROOT / "packages"):
        for path in top.rglob("*.py"):
            rel = path.relative_to(base).as_posix()
            if "/.venv/" in rel or rel.endswith("gateway/connections/store.py"):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if any(w in text for w in _REGISTRY_WRITES) and _calls_a_registry_write(text):
                found.add(rel)
    return found


@pytest.mark.parametrize("source", [
    "from gateway.connections import store\n\nasync def f(db):\n"
    "    await store.save_headers(db, 'o', 'slack', 'x', {}, provider_meta={}, connected_by='a')\n",
    "from gateway.connections.store import save_headers\n\nasync def f(db):\n"
    "    await save_headers(db, 'o', 'slack', 'x', {}, provider_meta={}, connected_by='a')\n",
    "from gateway.connections.store import save_credential as put\n\nasync def f(db, c):\n"
    "    await put(db, 'o', 'slack', 'x', c, connected_by='a')\n",
])
def test_the_writer_scan_sees_each_form_of_a_registry_write(tmp_path: Path, source: str) -> None:
    """Round 3 P2, the mutation proof: a scratch module in a temp dir, fed to
    the scanner, is found in each form. Nothing is written to the repo."""
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "rogue.py").write_text(source, encoding="utf-8")
    (tmp_path / "pkg" / "quiet.py").write_text("def save_headers_note():\n    return 1\n", encoding="utf-8")
    assert _writer_files((tmp_path / "pkg",), base=tmp_path) == {"pkg/rogue.py"}


def _met_sql_texts() -> list[str]:
    """Every ``_MET*`` SQL text of the store, so a second met statement counts too."""
    return [v for k, v in vars(conn_store).items() if k.startswith("_MET") and isinstance(v, str)]


def test_each_listed_provider_has_a_registry_writer_or_an_outside_entry() -> None:
    """Review rounds 2 and 3. ``met_providers`` meets a provider only when a
    module writes its row into the registry. Each id of the connector list has
    such a writer, or an entry of ``OUTSIDE_REGISTRY``, or it is the family row
    ``mcp`` (signin ``mcp_address``): the writer of ``mcp:`` writes
    ``mcp:<server>``, never the bare id. An id with a writer is never outside.
    ``connections.checkable`` is True exactly for the ids with a writer. A new
    writer module fails until this test names its providers."""
    writers = _registry_writers()
    assert _writer_files() == set(writers), "a module writes the registry that this test does not name"
    written = set().union(*writers.values())
    outside = conn_store.OUTSIDE_REGISTRY
    rows = {r["id"]: r for r in cl.connector_rows()}
    family = {pid for pid, r in rows.items() if r["signin"] == "mcp_address"}
    assert family == {"mcp"}
    for pid in sorted(rows):
        has_writer = pid in written
        assert has_writer or pid in outside or pid in family, (
            f"{pid}: no registry writer, no OUTSIDE_REGISTRY entry and no family rule")
        assert not (has_writer and pid in outside), f"{pid}: a registry writer AND an outside entry"
        assert connections.checkable(pid) is has_writer, pid
    assert set(outside) <= set(rows)
    # A provider that a writer saves but the list does not hold would be met by the door and drawn
    # as blocked by the route: keep every written provider on the list (or the `mcp:` family).
    from gateway.connections import mcp as mcp_registry

    assert written <= set(rows) | {mcp_registry.PREFIX}, sorted(written - set(rows))


def test_the_api_connection_of_zoho_books_is_a_listed_org_row() -> None:
    """API-5 (``api_connections.md`` §2.11, gap 4). The connect flow of API-2
    writes ``api:zoho_books``, so the connector list holds it with no
    exemption. It is an org connection of the console, and only a holder of
    ``integrations:manage`` may connect it."""
    from gateway.routes import integrations_api_connect as api_connect

    row = cl.connector(api_connect.PROVIDER)
    assert row is not None
    assert (row["owning_app"], row["scope"], row["signin"]) == (
        api_connect.OWNING_APP, "org", "admin_consent")
    assert ic.setup_href_for(api_connect.PROVIDER) == "/integrations"
    assert connections.checkable(api_connect.PROVIDER) is True
    assert ic.may_connect(_user(grants=MEMBER), api_connect.PROVIDER) is False
    assert ic.may_connect(_user(grants=ADMIN), api_connect.PROVIDER) is True


def test_the_outside_set_is_computed_from_the_list_and_names_the_tables_the_console_reads() -> None:
    """The set comes from the connector list (the keys of the console, and the
    owning apps Email and WhatsApp), never from a second hand list. Each table is
    a table that the console reads for that provider, and no ``_MET*`` statement
    reads it. When I9 or IN-3 makes a met statement read one, this fails until
    its rows leave the set."""
    outside = conn_store.OUTSIDE_REGISTRY
    keys = {r["id"] for r in cl.connector_rows() if r["signin"] == "key" and r["owning_app"] == "console"}
    assert {p for p, t in outside.items() if t == "provider_keys"} == keys
    assert len(keys) == 8, keys
    assert {outside["mailbox"], outside["whatsapp"]} == {"email_accounts", "wa_accounts"}
    console_reads = {"email_accounts": ic._MAILBOX_SQL, "wa_accounts": ic._WHATSAPP_SQL,
                     "provider_keys": ic._KEY_NAMES_SQL}
    met_texts = _met_sql_texts()
    assert met_texts, "the store holds no _MET* statement"
    for pid, table in outside.items():
        assert table in console_reads[table], (pid, table)
        assert not any(table in sql for sql in met_texts), (pid, table)


def test_the_gate_off_answers_nothing_and_reads_no_registry(
    world: _World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
    r = _client(_user()).get(PATH)
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert (world.sessions, world.met_reads) == (0, [])
    # Another org on the list is not this org.
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", str(uuid.uuid4()))
    assert _client(_user()).get(PATH).status_code == 404
    assert (world.sessions, world.met_reads) == (0, [])


def test_studio_off_answers_404_with_no_session(
    world: _World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    r = _client(_user()).get(PATH)
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert (world.sessions, world.met_reads) == (0, [])


def test_a_bad_id_answers_404_with_no_session(world: _World) -> None:
    r = _client(_user()).get("/studio/packages/not-a-uuid/connections")
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert world.sessions == 0


def test_another_member_gets_404_and_no_met_read(world: _World) -> None:
    r = _client(_user(BEN)).get(PATH)
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert world.met_reads == []


@pytest.mark.parametrize("names", [None, [], "zoho", ["zoho", 3]])
def test_a_draft_with_no_list_of_names_reads_no_met_set(world: _World, names: Any) -> None:
    world.names = names
    r = _client(_user()).get(PATH)
    assert (r.status_code, r.json()) == (200, {"connections": []})
    assert world.met_reads == []


def test_the_query_changes_nothing(world: _World) -> None:
    r = _client(_user()).get(PATH + "?member=" + BEN + "&org=" + str(uuid.uuid4()))
    assert r.status_code == 200
    assert world.met_reads == [OWEN]


# ── 8. I10a-3: the broken reason ───────────────────────────────────────────


def test_i10a3_an_own_broken_member_row_reads_broken(world: _World) -> None:
    """The caller's own member row of ``google_calendar`` stopped working, so the
    line reads ``broken``, not ``missing``. The read asks once, for the org and
    member of the session, and only for the unmet checkable member names."""
    world.names = [{"name": "google_calendar", "as": "member"},
                   {"name": "google_drive", "as": "member"},
                   {"name": "zoho", "as": "org"}]
    world.broken = frozenset({"google_calendar"})
    rows = _client(_user()).get(PATH).json()["connections"]
    assert [(x["name"], x["met"], x["reason"]) for x in rows] == [
        ("google_calendar", False, "broken"), ("google_drive", False, "missing"),
        ("zoho", False, "org_approval")]
    assert world.broken_reads == [(ORG, OWEN, ["google_calendar", "google_drive"])]


def test_i10a3_a_connected_row_with_too_few_scopes_stays_reconnect(world: _World) -> None:
    world.names = [{"name": "google_calendar", "as": "member", "scopes": ["a", "b"]}]
    world.met_member = {"google_calendar": (frozenset({"a"}),)}
    world.broken = frozenset({"google_calendar"})
    rows = _client(_user()).get(PATH).json()["connections"]
    assert [(x["met"], x["reason"]) for x in rows] == [(False, "reconnect")]
    # No unmet member need reads `missing`, so the read of the own rows is never called.
    assert world.broken_reads == []


def test_i10a3_an_org_need_never_reads_broken(world: _World) -> None:
    """I9b-1: an org need of a draft reads ``org_approval``, whatever the rows hold."""
    world.names = [{"name": "zoho", "as": "org"}, {"name": "mcp:tally", "as": "org"}]
    world.met_org = frozenset()
    world.broken = frozenset({"zoho", "mcp:tally"})
    rows = _client(_user()).get(PATH).json()["connections"]
    assert [x["reason"] for x in rows] == ["org_approval", "org_approval"]
    assert world.broken_reads == []


def test_i10a3_the_pure_rows_upgrade_only_a_missing_member_line() -> None:
    """``connection_rows`` gives ``broken`` only to a ``member`` line that reads
    ``missing``. An org line and a met line ignore the set."""
    needs = [("google_calendar", "member", ()), ("zoho", "org", ()),
             ("google_drive", "member", ())]
    met = Met(member=frozenset({"google_drive"}))
    rows = connections.connection_rows(
        needs, met, _user(), broken=frozenset({"google_calendar", "zoho", "google_drive"}))
    assert [(x["met"], x["reason"]) for x in rows] == [
        (False, "broken"), (False, "org_approval"), (True, "ok")]
    assert connections.REASON_BROKEN == "broken"


def test_i10a3_a_draft_with_no_unmet_member_need_sends_no_broken_read(world: _World) -> None:
    world.names = [{"name": "google_calendar", "as": "member"}, {"name": "zoho", "as": "org"}]
    world.met_member = frozenset({"google_calendar"})
    rows = _client(_user()).get(PATH).json()["connections"]
    assert [x["reason"] for x in rows] == ["ok", "org_approval"]
    assert world.broken_reads == []


def test_i10a3_an_unmet_member_need_off_the_registry_sends_no_broken_read(
        world: _World) -> None:
    """A ``mailbox`` lives outside the registry, so no own row of it can break."""
    world.names = [{"name": "mailbox", "as": "member"}]
    rows = _client(_user()).get(PATH).json()["connections"]
    assert [x["reason"] for x in rows] == ["missing"]
    assert world.broken_reads == []


# ── 6. The source ──────────────────────────────────────────────────────────


def _tree() -> ast.Module:
    return ast.parse(SRC.read_text(encoding="utf-8"))


def test_the_module_reads_no_right_and_keeps_no_copy_of_the_map() -> None:
    text = SRC.read_text(encoding="utf-8")
    calls = [ast.unparse(n.func) for n in ast.walk(_tree()) if isinstance(n, ast.Call)]
    assert not [c for c in calls if c.endswith(("has_permission", ".has"))], calls
    assert "integrations:manage" not in text
    assert "_SETUP_HREF" not in text
    assert "/calendar" not in text and "/crm" not in text
    assert "text(" not in text and "SELECT" not in text.upper().replace("SELECTED", "")


def test_the_module_uses_the_one_met_read() -> None:
    calls = [ast.unparse(n.func) for n in ast.walk(_tree()) if isinstance(n, ast.Call)]
    assert calls.count("host_resolve.met_connections") == 1, calls
    assert not [c for c in calls if "met_providers" in c], calls
    assert "console.setup_href_for" in calls and "console.may_connect" in calls


def test_the_handler_reads_the_switch_first() -> None:
    fn = next(n for n in ast.walk(_tree())
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "package_connections")
    body = [s for s in fn.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    assert "flags.studio_allowed(user.organization_id)" in ast.unparse(body[0])
    assert "connection_gate_on(user.organization_id)" in ast.unparse(body[2])
    assert isinstance(body[3], ast.AsyncWith)


# ── 7. The R8 twin runs in CI ──────────────────────────────────────────────


def test_the_r8_twin_is_in_the_must_run_list() -> None:
    """A skip is not a pass. Both workflows read the R8 guard lists from
    tests/fences.json (CIV-33c-2), so the R8 twin is named there."""
    from tests.unit import _r8_lists as r8_lists

    assert "tests/unit/test_studio_connect_in_place_r8.py" in r8_lists.must_run()
