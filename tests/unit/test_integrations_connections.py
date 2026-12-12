"""WS-54 IN-1 - the Integrations console read model, rules that need no database.

Spec: ``project-docs/specs/integrations_console.md`` §3.2, §3.5, §7.2 (IN-1)
and §9. ``tests/unit/test_integrations_connections_r8.py`` holds the rules that
need a real Postgres: two orgs, the sentinel fence, disconnect and the MCP test.

* ``_is_configured`` answers False for an unknown service (IN-D8).
* The read needs ``admin:members:read``. Each write needs
  ``integrations:manage``. A route walk pins both.
* No SELECT in the module names a credential column or a message column.
* The row model has no field that can hold a secret.
* ``main.py`` includes the router.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes import integrations
from gateway.routes import integrations_connections as mod

_GATEWAY = Path(mod.__file__).resolve().parents[1]


class _Settings:
    apollo_api_key = "x"


def test_an_unknown_service_is_not_configured() -> None:
    assert integrations._is_configured("no-such-service", _Settings()) is False
    assert integrations._is_configured("", _Settings()) is False


def test_a_known_service_still_reads_its_settings() -> None:
    assert integrations._is_configured("apollo", _Settings()) is True
    assert integrations._is_configured("instantly", _Settings()) is False
    assert integrations._is_configured("whatsapp", _Settings()) is False


def _client(permissions: list[str]) -> TestClient:
    app = FastAPI()
    app.include_router(mod.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email="member@example.test", role=UserRole.EMPLOYEE,
        access=build_access(permissions), organization_id="00000000-0000-0000-0000-000000000001",
    )
    return TestClient(app, raise_server_exceptions=False)


def test_a_non_admin_gets_403_on_the_read() -> None:
    client = _client(["feature:integrations"])
    res = client.get("/integrations/connections")
    assert res.status_code == 403
    assert "admin:members:read" in res.json()["detail"]


@pytest.mark.parametrize("path", [
    "/integrations/connections/zoho:abc/disconnect",
    "/integrations/connections/mcp:x/disconnect",
    "/integrations/connections/key:apollo/disconnect",
    "/integrations/mcp/x/test",
])
def test_a_writer_without_manage_gets_403(path: str) -> None:
    client = _client(["feature:integrations", "admin:members:read"])
    res = client.post(path)
    assert res.status_code == 403, res.text
    assert "integrations:manage" in res.json()["detail"]


def _permissions_of(route: Any) -> set[str]:
    found: set[str] = set()
    for dep in route.dependencies:
        closure = getattr(dep.dependency, "__closure__", None) or ()
        for cell in closure:
            value = cell.cell_contents
            if isinstance(value, tuple) and all(isinstance(v, str) for v in value):
                found.update(value)
    return found


def test_the_route_walk_every_writer_needs_manage_and_the_read_needs_admin() -> None:
    seen: dict[tuple[str, str], set[str]] = {}
    for route in mod.router.routes:
        for method in route.methods:
            seen[(method, route.path)] = _permissions_of(route)
    assert seen == {
        ("GET", "/integrations/connections"): {"admin:members:read"},
        # IN-10a: the used-by read is a read, so it takes the read floor.
        ("GET", "/integrations/connections/{connection_id}/users"): {"admin:members:read"},
        ("POST", "/integrations/connections/{connection_id}/disconnect"): {"integrations:manage"},
        ("POST", "/integrations/mcp/{name}/test"): {"integrations:manage"},
    }


_FORBIDDEN = (
    "credentials_encrypted", "encrypted", "body_text", "body_html", "snippet",
    "subject", "access_token", "refresh_token", "webhook_verify_token",
)


def _string_constants(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {
        id(n.body[0].value)
        for n in ast.walk(tree)
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and n.body and isinstance(n.body[0], ast.Expr)
        and isinstance(n.body[0].value, ast.Constant)
    }
    return [
        n.value for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
    ]


def test_no_query_in_the_module_names_a_credential_or_message_column() -> None:
    path = Path(mod.__file__)
    bad = [
        (word, text) for text in _string_constants(path) for word in _FORBIDDEN
        if word in text.lower()
    ]
    assert bad == [], f"the read model must never select these: {bad}"


def test_the_mcp_list_shape_names_no_value() -> None:
    """IN-4: the list reads the registry, and keeps the shape of IN-0.

    Header names, never a value. No stdio server is stored, so no command
    and no env var name is listed.
    """
    from gateway.connections.mcp import StoredServer

    secret = "Bearer sentinel-in4-shape"
    srv = StoredServer(
        name="srv", label="Srv", description="", transport="http-sse",
        url="https://mcp.example.com/mcp", agent_scope=("*",), enabled=True,
        header_names=("Authorization",), headers={"Authorization": secret},
    )
    out = integrations.mcp_out(srv)
    assert set(out) == {
        "name", "label", "description", "transport", "command", "url",
        "env_var_names", "header_names", "agent_scope", "enabled",
        "always_confirm", "read_only_key", "created_at", "updated_at",
    }
    assert out["header_names"] == ["Authorization"] and out["env_var_names"] == []
    assert out["command"] is None
    assert secret not in repr(out) and secret not in repr(srv)


def test_the_row_model_has_no_field_that_can_hold_a_secret() -> None:
    assert set(mod.Row.model_fields) == {
        "id", "kind", "provider", "label", "owning_app", "scope", "owner", "status",
        "last_sync_at", "last_error", "setup_href", "can_disconnect", "detail",
        # LCJ-1b: an ISO poll time. It holds no secret.
        "link_first_poll_at",
        # LCJ-5: a state word of a closed list (`needs_pairing`, `not_polling`).
        "link_attention",
        # IN-8c (D98): an admin email and a flag. Neither can hold a secret.
        "acts_as", "can_connect",
        # INT-WALK-2: the last Test, a boolean, a short code and a time, and
        # the flag of the console as a boolean.
        "last_test", "test_state",
        # WS-STU I9b-2: the id and the consent of an org row. Two UUIDs, never a secret.
        "connection_id", "consent_id",
        # CSY-12: the health of an MCP row. Times, counts and a reason code.
        "health",
        # FLOW-1 (§3.11.3): a state word, codes of a closed list, and ids and
        # titles of the template. None can hold a secret.
        "attention", "reasons", "missing",
    }
    assert set(mod.LastTestOut.model_fields) == {"ok", "code", "at"}
    assert set(mod.HealthOut.model_fields) == {
        "state", "since", "reason", "last_ok_at", "fails_in_row", "breaker_open"}
    assert mod.Row.model_fields["attention"].annotation == str | None
    assert mod.Row.model_fields["reasons"].annotation == list[str]
    assert mod.Row.model_fields["missing"].annotation == dict[str, list[dict[str, str]]]
    assert mod.Row.model_fields["connection_id"].annotation == str | None
    assert mod.Row.model_fields["consent_id"].annotation == str | None
    assert mod.Row.model_fields["detail"].annotation == dict[str, str]
    assert mod.Row.model_fields["acts_as"].annotation == str | None
    assert mod.Row.model_fields["can_connect"].annotation is bool
    assert mod.Row.model_fields["link_attention"].annotation == str | None
    assert set(mod.McpTestOut.model_fields) == {"ok", "tools", "error"}


def test_main_includes_the_router() -> None:
    source = (_GATEWAY / "main.py").read_text(encoding="utf-8")
    assert "from gateway.routes.integrations_connections import router" in source
    assert "app.include_router(_connections_router)" in source


def test_the_module_writes_no_environment_and_opens_no_connection() -> None:
    tree = ast.parse(Path(mod.__file__).read_text(encoding="utf-8"))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert "environ" not in attrs and "putenv" not in attrs
    assert not ({"create_engine", "create_async_engine", "psycopg", "Redis"} & (names | attrs))


# ── IN-8c (D98): the acts-as label and the Connect offer of an MCP row ──────


def _stored(name: str, **kw: Any) -> Any:
    from gateway.connections.mcp import StoredServer

    base: dict[str, Any] = dict(
        name=name, label=name.title(), description="", transport="http-sse",
        url=f"https://{name}.example.com/mcp", agent_scope=("*",), enabled=True,
        header_names=(),
    )
    base.update(kw)
    return StoredServer(**base)


_ROWS = [
    _stored("notion", oauth=True, connected_by="dana@fracktal.test"),
    _stored("linear", oauth=True, connected_by="dana@fracktal.test",
            status="needs_reconnect", last_error="invalid_grant", enabled=False),
    _stored("fresh"),
    _stored("keyed", header_names=("Authorization",), connected_by="dana@fracktal.test"),
    _stored("off", enabled=False, status="disconnected"),
]


def _user(*permissions: str) -> UserContext:
    return UserContext(
        email="admin@example.test", role=UserRole.EMPLOYEE,
        access=build_access(list(permissions)),
        organization_id="00000000-0000-0000-0000-000000000001",
    )


async def _rows(monkeypatch, *, flag: bool, user: UserContext) -> dict[str, Any]:
    from acb_common import get_settings
    from gateway.connections import mcp as mcp_registry

    async def _list(_org: str) -> list[Any]:
        return list(_ROWS)

    monkeypatch.setattr(mcp_registry, "list_servers", _list)
    monkeypatch.setattr(get_settings(), "mcp_oauth_enabled", flag, raising=False)
    return {r.detail["name"]: r for r in await mod._mcp_rows("org", user)}


async def test_with_the_flag_on_an_oauth_row_names_its_admin_and_offers_a_consent(
        monkeypatch) -> None:
    rows = await _rows(monkeypatch, flag=True, user=_user("integrations:manage"))
    assert rows["notion"].acts_as == "dana@fracktal.test"
    assert rows["linear"].acts_as == "dana@fracktal.test"
    assert rows["linear"].status == "needs_reconnect"
    assert rows["linear"].last_error == "invalid_grant"
    # A key row acts as nobody, whoever saved it.
    assert rows["keyed"].acts_as is None and rows["fresh"].acts_as is None
    offered = {name for name, r in rows.items() if r.can_connect}
    assert offered == {"notion", "linear", "fresh"}, (
        "Connect is for an OAuth row, or a row with no header. Never a key row "
        "or a disabled row")


async def test_with_the_flag_off_the_row_is_the_row_of_in4(monkeypatch) -> None:
    rows = await _rows(monkeypatch, flag=False, user=_user("integrations:manage"))
    assert all(r.acts_as is None and r.can_connect is False for r in rows.values())


async def test_a_reader_without_manage_is_never_offered_a_consent(monkeypatch) -> None:
    rows = await _rows(monkeypatch, flag=True, user=_user("admin:members:read"))
    assert not any(r.can_connect for r in rows.values())
    # The label is a fact about the connection, so a reader sees it too.
    assert rows["notion"].acts_as == "dana@fracktal.test"


# -- CSY-7: PATCH /integrations/mcp/{name} also takes the description ----------


def _mcp_client(permissions: list[str]) -> TestClient:
    app = FastAPI()
    app.include_router(integrations.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email="member@example.test", role=UserRole.EMPLOYEE,
        access=build_access(permissions), organization_id="00000000-0000-0000-0000-000000000001",
    )
    return TestClient(app, raise_server_exceptions=False)


def test_the_mcp_patch_body_takes_a_trimmed_description() -> None:
    body = integrations.McpSwitchesRequest(description="  Orders of the shop.  ")
    assert body.description == "Orders of the shop."
    assert body.always_confirm is None and body.read_only_key is None
    # An empty text is a value: it clears the description.
    assert integrations.McpSwitchesRequest(description="   ").description == ""


def test_the_mcp_patch_body_keeps_the_switches_beside_the_description() -> None:
    body = integrations.McpSwitchesRequest(always_confirm=False, description="Data.")
    assert body.always_confirm is False and body.description == "Data."


@pytest.mark.parametrize("body", [{}, {"description": None}])
def test_the_mcp_patch_with_no_field_is_422(body: dict) -> None:
    client = _mcp_client(["feature:integrations", "integrations:manage"])
    res = client.patch("/integrations/mcp/x", json=body)
    assert res.status_code == 422, res.text


def test_the_mcp_patch_with_a_too_long_description_is_422() -> None:
    client = _mcp_client(["feature:integrations", "integrations:manage"])
    long = "x" * (integrations.MCP_DESCRIPTION_MAX + 1)
    assert client.patch("/integrations/mcp/x", json={"description": long}).status_code == 422
    # A text of exactly the bound passes validation. The gateway then finds no tenant.
    ok = client.patch("/integrations/mcp/x", json={"description": "x" * integrations.MCP_DESCRIPTION_MAX})
    assert ok.status_code != 422


def test_the_mcp_patch_description_must_be_a_string() -> None:
    client = _mcp_client(["feature:integrations", "integrations:manage"])
    assert client.patch("/integrations/mcp/x", json={"description": 5}).status_code == 422


def test_the_mcp_patch_without_manage_is_403() -> None:
    client = _mcp_client(["feature:integrations"])
    res = client.patch("/integrations/mcp/x", json={"description": "Data."})
    assert res.status_code == 403, res.text
    assert "integrations:manage" in res.json()["detail"]


# ── LNK-4: the flag signal and the facts of a local connector row ──────────


def test_the_list_says_whether_link_connectors_are_on_for_the_org(monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.routes import integrations_connections as m

    async def _rows(_org: str, _user: Any) -> tuple[list[Any], list[str]]:
        return [], []

    monkeypatch.setattr(m, "build_rows", _rows)
    client = _client(["admin:members:read", "feature:integrations"])
    org = "00000000-0000-0000-0000-000000000001"
    monkeypatch.setattr(get_settings(), "link_connector_orgs", "", raising=False)
    assert client.get("/integrations/connections").json()["link_connectors"] is False
    monkeypatch.setattr(get_settings(), "link_connector_orgs", org, raising=False)
    assert client.get("/integrations/connections").json()["link_connectors"] is True
    other = "00000000-0000-0000-0000-000000000002"
    monkeypatch.setattr(get_settings(), "link_connector_orgs", other, raising=False)
    assert client.get("/integrations/connections").json()["link_connectors"] is False


async def test_a_link_row_sends_its_display_facts_and_no_secret(monkeypatch) -> None:
    from gateway.connections import mcp as mcp_registry

    link = _stored(
        "tally-office", transport="link", url="", status="needs_reconnect",
        connector={
            "kind": "tally", "machine": "OFFICE-PC", "version": "0.1.0",
            "domain": "acme.in", "notice_version": "lnk-q2-draft",
            "notice_accepted_at": "2026-12-02T10:00:00+00:00",
            "credential_hash": "deadbeef", "token": "mlc_secret",
        },
    )

    async def _list(_org: str) -> list[Any]:
        return [link, _stored("fresh")]

    monkeypatch.setattr(mcp_registry, "list_servers", _list)
    rows = {r.detail["name"]: r for r in await mod._mcp_rows("org", _user("integrations:manage"))}
    detail = rows["tally-office"].detail
    assert detail["transport"] == "link"
    assert detail["machine"] == "OFFICE-PC"
    assert detail["version"] == "0.1.0"
    assert detail["notice_accepted_at"] == "2026-12-02T10:00:00+00:00"
    blob = repr(rows["tally-office"].model_dump())
    assert "deadbeef" not in blob and "mlc_" not in blob and "credential" not in blob
    assert "machine" not in rows["fresh"].detail
    # The domain stays in the row, and the console never gets it.
    assert "domain" not in detail and "kind" not in detail and "notice_version" not in detail
    # BC-OP-4a (BC-D3): the kind goes as ``connector_kind``, never as ``kind``.
    assert detail["connector_kind"] == "tally"
    assert "connector_kind" not in rows["fresh"].detail


async def _link_rows(monkeypatch, *, allowed: bool, health: Any, status: str = "connected",
                     fault: bool = False, connector: dict[str, str] | None = None,
                     bc_allowed: bool | None = None) -> tuple[Any, list[str]]:
    """The row of one connected link server, and the ids that were read."""
    import time

    from acb_auth import connector_link, connector_pairing
    from gateway.connections import link_transport
    from gateway.connections import mcp as mcp_registry

    link = _stored("tally-office", transport="link", url="", status=status,
                   connection_id="conn-1",
                   connector=connector or {"machine": "OFFICE-PC"})
    reads: list[str] = []

    async def _list(_org: str) -> list[Any]:
        return [link]

    async def _read(_org: str, cid: str) -> Any:
        reads.append(cid)
        if fault:
            raise ConnectionError("redis down")
        return health

    class _Slots:
        async def __aenter__(self) -> None:
            return None

        async def __aexit__(self, *_a: Any) -> None:
            return None

    monkeypatch.setattr(mcp_registry, "list_servers", _list)
    monkeypatch.setattr(connector_link, "read_health", _read)
    monkeypatch.setattr(link_transport, "redis_slots", lambda: _Slots())
    monkeypatch.setattr(connector_pairing, "link_connector_allowed", lambda _o: allowed)
    if bc_allowed is not None:
        monkeypatch.setattr(connector_pairing, "bc_connector_allowed", lambda _o: bc_allowed)
    monkeypatch.setattr(time, "time", lambda: 1_000.0)
    rows = await mod._mcp_rows("org", _user("integrations:manage"))
    return rows[0], reads


def _health(at: float, tally: str, copy_at: str | None = None) -> Any:
    from acb_auth.connector_link import Health

    return Health(at=at, tally=tally, version="0.1.0", copy_at=copy_at)


async def test_an_org_off_the_flag_sends_the_stored_row_and_reads_no_redis(monkeypatch) -> None:
    row, reads = await _link_rows(monkeypatch, allowed=False, health=_health(999.0, "down"))
    assert reads == []
    assert (row.status, row.last_error, row.last_sync_at) == ("connected", None, None)
    assert "copy_at" not in row.detail


async def test_a_fresh_poll_with_tally_down_is_source_down_with_the_copy_age(monkeypatch) -> None:
    row, reads = await _link_rows(
        monkeypatch, allowed=True, health=_health(990.0, "down", "2026-12-08T14:05:00+05:30"))
    assert reads == ["conn-1"]
    assert (row.status, row.last_error) == ("error", "link_source_down")
    assert row.last_sync_at.startswith("1970-01-01T00:16:30")
    assert row.detail["copy_at"] == "2026-12-08T14:05:00+05:30"


async def test_source_down_with_no_copy_sends_no_copy_at(monkeypatch) -> None:
    row, _ = await _link_rows(monkeypatch, allowed=True, health=_health(990.0, "down"))
    assert row.last_error == "link_source_down"
    assert "copy_at" not in row.detail


async def test_a_stale_or_missing_poll_is_no_poll(monkeypatch) -> None:
    row, _ = await _link_rows(monkeypatch, allowed=True, health=_health(100.0, "up"))
    assert (row.status, row.last_error) == ("error", "link_no_poll")
    assert row.last_sync_at is not None
    row, _ = await _link_rows(monkeypatch, allowed=True, health=None)
    assert (row.status, row.last_error, row.last_sync_at) == ("error", "link_no_poll", None)


async def test_a_fresh_poll_with_tally_up_stays_connected_and_sends_the_poll_time(
        monkeypatch) -> None:
    row, _ = await _link_rows(monkeypatch, allowed=True, health=_health(995.0, "up"))
    assert (row.status, row.last_error) == ("connected", None)
    assert row.last_sync_at is not None


async def test_a_redis_fault_keeps_the_stored_row(monkeypatch) -> None:
    row, reads = await _link_rows(monkeypatch, allowed=True, health=None, fault=True)
    assert reads == ["conn-1"]
    assert (row.status, row.last_error, row.last_sync_at) == ("connected", None, None)


async def test_a_needs_reconnect_link_row_with_no_fresh_poll_reads_no_credential(
        monkeypatch) -> None:
    """LCJ-1b: one health read, and no database read without a fresh poll."""
    from acb_auth import connector_pairing
    from gateway.connections import mcp as mcp_registry

    def _no_db(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("no credential read without a fresh poll")

    monkeypatch.setattr(mcp_registry, "tenant_session", _no_db)
    monkeypatch.setattr(connector_pairing, "live_credential_at", _no_db)
    row, reads = await _link_rows(monkeypatch, allowed=True, health=_health(100.0, "up"),
                                  status="needs_reconnect")
    assert reads == ["conn-1"]
    assert (row.status, row.last_sync_at) == ("needs_reconnect", None)


class _Session:
    async def __aenter__(self) -> str:
        return "db"

    async def __aexit__(self, *_a: Any) -> None:
        return None


def _live_credential(monkeypatch, claimed: float | None) -> None:
    """Make the credential read answer *claimed*, or no live credential."""
    from datetime import UTC, datetime

    from acb_auth import connector_pairing
    from gateway.connections import mcp as mcp_registry

    async def _since(_db: Any, _org: str, _cid: str) -> Any:
        return None if claimed is None else datetime.fromtimestamp(claimed, tz=UTC)

    monkeypatch.setattr(mcp_registry, "tenant_session", lambda _o: _Session())
    monkeypatch.setattr(connector_pairing, "live_credential_at", _since)


async def test_a_needs_reconnect_link_row_with_a_fresh_poll_carries_the_first_poll(
        monkeypatch) -> None:
    """LCJ-1b: the stored status and error stay, as the Test and the run
    filters read them. The derived fact rides in ``link_first_poll_at``."""
    _live_credential(monkeypatch, 500.0)
    row, reads = await _link_rows(monkeypatch, allowed=True, health=_health(990.0, "up"),
                                  status="needs_reconnect")
    assert reads == ["conn-1"]
    assert (row.status, row.last_error, row.last_sync_at) == ("needs_reconnect", None, None)
    assert row.link_first_poll_at.startswith("1970-01-01T00:16:30")
    assert "link_first_poll_at" not in row.detail
    # An ended credential keeps the stored row, with no field.
    _live_credential(monkeypatch, None)
    row, _ = await _link_rows(monkeypatch, allowed=True, health=_health(990.0, "up"),
                              status="needs_reconnect")
    assert (row.status, row.link_first_poll_at) == ("needs_reconnect", None)
    # Tally down at the first poll: the guide must not say it is open.
    _live_credential(monkeypatch, 500.0)
    row, _ = await _link_rows(monkeypatch, allowed=True, health=_health(990.0, "down"),
                              status="needs_reconnect")
    assert (row.status, row.link_first_poll_at) == ("needs_reconnect", None)


async def test_a_connected_link_row_carries_no_first_poll(monkeypatch) -> None:
    row, _ = await _link_rows(monkeypatch, allowed=True, health=_health(995.0, "up"))
    assert row.link_first_poll_at is None


async def test_an_org_off_the_flag_reads_no_health_for_a_needs_reconnect_row(
        monkeypatch) -> None:
    row, reads = await _link_rows(monkeypatch, allowed=False, health=_health(990.0, "up"),
                                  status="needs_reconnect")
    assert reads == []
    assert (row.status, row.link_first_poll_at) == ("needs_reconnect", None)


async def test_a_redis_fault_on_a_needs_reconnect_row_keeps_the_row(monkeypatch) -> None:
    row, reads = await _link_rows(monkeypatch, allowed=True, health=None, fault=True,
                                  status="needs_reconnect")
    assert reads == ["conn-1"]
    assert (row.status, row.link_first_poll_at) == ("needs_reconnect", None)


async def test_a_credential_read_fault_keeps_the_row_and_the_list(monkeypatch) -> None:
    """P2: a fault of the credential read must not drop the MCP rows."""
    from acb_auth import connector_pairing
    from gateway.connections import mcp as mcp_registry

    async def _boom(*_a: Any) -> Any:
        raise RuntimeError("db down with a secret value")

    monkeypatch.setattr(mcp_registry, "tenant_session", lambda _o: _Session())
    monkeypatch.setattr(connector_pairing, "live_credential_at", _boom)
    row, reads = await _link_rows(monkeypatch, allowed=True, health=_health(990.0, "up"),
                                  status="needs_reconnect")
    assert reads == ["conn-1"]
    assert (row.status, row.link_first_poll_at) == ("needs_reconnect", None)

    def _no_session(_o: str) -> Any:
        raise RuntimeError("no session")

    monkeypatch.setattr(mcp_registry, "tenant_session", _no_session)
    row, _ = await _link_rows(monkeypatch, allowed=True, health=_health(990.0, "up"),
                              status="needs_reconnect")
    assert (row.status, row.link_first_poll_at) == ("needs_reconnect", None)


async def test_a_bc_row_with_the_kind_off_gets_no_first_poll(monkeypatch) -> None:
    _live_credential(monkeypatch, 500.0)
    row, reads = await _link_rows(
        monkeypatch, allowed=True, health=_health(990.0, "up"), status="needs_reconnect",
        connector={"machine": "OFFICE-PC", "kind": "business-central"}, bc_allowed=False)
    assert reads == []
    assert (row.status, row.link_first_poll_at) == ("needs_reconnect", None)
    row, reads = await _link_rows(
        monkeypatch, allowed=True, health=_health(990.0, "up"), status="needs_reconnect",
        connector={"machine": "OFFICE-PC", "kind": "business-central"}, bc_allowed=True)
    assert reads == ["conn-1"]
    assert row.link_first_poll_at is not None


async def _link_test(monkeypatch, *, allowed: bool, health: Any, status: str = "connected",
                     fault: bool = False, last_error: str | None = None,
                     writes: list[Any] | None = None,
                     claimed_at: float | None = 500.0) -> tuple[Any, list[str]]:
    """LNK-4b part (d): the answer of the Test of one link row, and the Redis reads.
    ``handshake`` and ``get_one`` are the only other doors, and a call to the
    handshake fails the test."""
    import time

    from acb_auth import connector_link, connector_pairing
    from gateway.connections import link_transport, mcp_tools
    from gateway.connections import mcp as mcp_registry

    link = _stored("tally-office", transport="link", url="", status=status,
                   connection_id="conn-1", last_error=last_error)
    reads: list[str] = []

    async def _get(_org: str, _name: str) -> Any:
        return link

    # Task 5860: the registry row that the settle read finds, and the writer.
    from dataclasses import replace
    from datetime import UTC, datetime

    from gateway.connections import store as conn_store

    registry_row = conn_store.Connection(
        id="conn-1", organization_id="org", provider="mcp:tally-office",
        owning_app="integrations", scope_kind="org", member_email=None, status=status,
        provider_meta={"transport": "link"}, scopes=(), connected_by=None,
        last_sync_at=None, last_error=last_error, created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC))

    class _Db:
        async def __aenter__(self) -> None:
            return None

        async def __aexit__(self, *_a: Any) -> None:
            return None

    async def _by_id(_db: Any, _org: str, _cid: str) -> Any:
        return registry_row

    async def _write(_org: str, conn: Any, h: Any, now: float) -> Any:
        # The one rule of the run read decides, as in production.
        since = None if claimed_at is None else datetime.fromtimestamp(claimed_at, UTC)
        target = mcp_registry._link_target(conn, since, h, now)
        if target is None:
            return None
        if writes is not None:
            writes.append(target)
        return replace(conn, status=target[0], last_error=target[1])

    monkeypatch.setattr(mcp_registry, "tenant_session", lambda _o: _Db())
    monkeypatch.setattr(conn_store, "get_by_id", _by_id)
    monkeypatch.setattr(mcp_registry, "_write_link_state", _write)

    async def _read(_org: str, cid: str) -> Any:
        reads.append(cid)
        if fault:
            raise ConnectionError("redis down")
        return health

    async def _no_call(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the Test of a link row must make no call")

    class _Slots:
        async def __aenter__(self) -> None:
            return None

        async def __aexit__(self, *_a: Any) -> None:
            return None

    async def _rec(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(mcp_registry, "get_one", _get)
    monkeypatch.setattr(mcp_tools, "handshake", _no_call)
    monkeypatch.setattr(mod, "_record_test", _rec)
    monkeypatch.setattr(connector_link, "read_health", _read)
    monkeypatch.setattr(link_transport, "redis_slots", lambda: _Slots())
    monkeypatch.setattr(connector_pairing, "link_connector_allowed", lambda _o: allowed)
    monkeypatch.setattr(time, "time", lambda: 1_000.0)
    user = UserContext(email="admin@example.test", role=UserRole.EMPLOYEE,
                       access=build_access(["integrations:manage"]),
                       organization_id="org")
    out = await mod.run_stored_mcp_test("tally-office", user)
    return out, reads


async def test_the_test_of_a_link_row_answers_ok_for_a_fresh_poll_with_tally_up(
        monkeypatch) -> None:
    out, reads = await _link_test(monkeypatch, allowed=True, health=_health(995.0, "up"))
    assert (out.ok, out.tools, out.error) == (True, None, None)
    assert reads == ["conn-1"]


async def test_the_test_of_a_link_row_answers_source_down_and_no_poll(monkeypatch) -> None:
    out, _ = await _link_test(monkeypatch, allowed=True, health=_health(990.0, "down"))
    assert (out.ok, out.error) == (False, "link_source_down")
    out, _ = await _link_test(monkeypatch, allowed=True, health=_health(100.0, "up"))
    assert (out.ok, out.error) == (False, "link_no_poll")
    out, _ = await _link_test(monkeypatch, allowed=True, health=None)
    assert (out.ok, out.error) == (False, "link_no_poll")


async def test_the_test_of_a_link_row_answers_no_poll_for_a_redis_fault(monkeypatch) -> None:
    out, reads = await _link_test(monkeypatch, allowed=True, health=None, fault=True)
    assert (out.ok, out.error) == (False, "link_no_poll")
    assert reads == ["conn-1"]


async def test_the_test_of_a_revoked_link_row_is_revoked_with_no_read_and_no_write(
        monkeypatch) -> None:
    writes: list[Any] = []
    out, reads = await _link_test(monkeypatch, allowed=True, health=_health(995.0, "up"),
                                  status="needs_reconnect", last_error="link_revoked",
                                  writes=writes)
    assert (out.ok, out.error) == (False, "link_revoked")
    assert reads == []
    assert writes == []


async def test_the_test_of_a_waiting_link_row_with_a_fresh_poll_moves_it_to_connected(
        monkeypatch) -> None:
    writes: list[Any] = []
    out, reads = await _link_test(monkeypatch, allowed=True, health=_health(995.0, "up"),
                                  status="needs_reconnect", writes=writes)
    assert (out.ok, out.error) == (True, None)
    assert writes == [("connected", None)]
    assert reads and set(reads) == {"conn-1"}


async def test_the_test_of_a_waiting_link_row_with_a_fresh_poll_and_no_live_credential_waits(
        monkeypatch) -> None:
    """A fresh poll is not enough: no live credential, or a credential claimed
    after the poll, leaves the row waiting. The answer is ``link_no_poll``."""
    for claimed_at in (None, 996.0):
        writes: list[Any] = []
        out, reads = await _link_test(
            monkeypatch, allowed=True, health=_health(995.0, "up"),
            status="needs_reconnect", writes=writes, claimed_at=claimed_at)
        assert (out.ok, out.error) == (False, "link_no_poll")
        assert writes == []
        assert reads == ["conn-1"]


async def test_the_test_of_a_waiting_link_row_with_no_poll_says_no_poll_and_writes_nothing(
        monkeypatch) -> None:
    writes: list[Any] = []
    for health in (None, _health(100.0, "up")):
        out, _ = await _link_test(monkeypatch, allowed=True, health=health,
                                  status="needs_reconnect", writes=writes)
        assert (out.ok, out.error) == (False, "link_no_poll")
    assert writes == []


async def test_the_test_of_a_link_row_of_an_org_off_the_flag_reads_no_redis(
        monkeypatch) -> None:
    out, reads = await _link_test(monkeypatch, allowed=False, health=_health(995.0, "up"))
    assert (out.ok, out.error) == (False, "link_off")
    assert reads == []
    writes: list[Any] = []
    out, reads = await _link_test(monkeypatch, allowed=False, health=_health(995.0, "up"),
                                  status="needs_reconnect", writes=writes)
    assert (out.ok, out.error) == (False, "link_off")
    assert reads == [] and writes == []


def test_the_server_row_keeps_only_the_named_connector_keys() -> None:
    from gateway.connections import mcp as mcp_registry

    facts = mcp_registry._connector_facts(
        {"connector": {"machine": "PC", "credential_hash": "x"}})
    assert facts == {"machine": "PC"}
    assert mcp_registry._connector_facts({}) == {}
    assert mcp_registry._connector_facts({"connector": "no"}) == {}


# ── API-10a-ui: an API row whose template gained ops ───────────────────────


def _api_conn(row_id: str, provider: str, ops: str | None, status: str = "connected") -> Any:
    from gateway.connections import store
    from gateway.connections.api import connect

    return store.Connection(
        id=row_id, organization_id="o-1", provider=provider, scope_kind="org", member_email=None,
        created_at=None, updated_at=None,
        owning_app="integrations", status=status,
        # D-API-10: for Zoho Books only a change of a write asks again, so a
        # stale row holds a stale write hash too.
        provider_meta={} if ops is None else (
            {"ops_hash": ops, "write_ops_hash": ops} if ops == "sha256:old"
            else {"ops_hash": ops}),
        scopes=connect.ZOHO_BOOKS_SCOPES if provider == "api:zoho_books" else (),
        connected_by="dana@fracktal.test", last_sync_at=None, last_error=None,
        consent_id="c-1",
    )


async def test_an_api_row_that_serves_no_call_never_reads_connected() -> None:
    from gateway.connections import api as api_templates
    from gateway.connections.api import connect

    current = connect.ops_hash(api_templates.TEMPLATES["zoho_books"])
    conns = [
        _api_conn("ok", "api:zoho_books", current),
        _api_conn("old", "api:zoho_books", "sha256:old"),
        _api_conn("none", "api:zoho_books", None),
        _api_conn("gone", "api:no_such_template", current),
        _api_conn("dead", "api:zoho_books", "sha256:old", status="needs_reconnect"),
        _api_conn("crm", "zoho", None),
    ]
    codes = await mod._approvals(object(), "00000000-0000-0000-0000-000000000001", conns)
    assert codes == {
        "old": "operations_changed", "none": "operations_changed",
        "gone": "template_unavailable",
    }
    user = _user("integrations:manage")
    shown = {c.id: mod._unapproved(mod._registry_row(c, user), codes.get(c.id)) for c in conns}
    assert (shown["ok"].status, shown["ok"].last_error) == ("connected", None)
    assert (shown["old"].status, shown["old"].last_error) == (
        "needs_reconnect", "operations_changed")
    assert (shown["gone"].status, shown["gone"].last_error) == ("error", "template_unavailable")
    assert shown["old"].can_disconnect is True
    assert (shown["dead"].status, shown["dead"].last_error) == ("needs_reconnect", None)


# ── FLOW-1 (task 5240): the one state of an API connection ─────────────────
#
# Spec: ``integrations_console.md`` §3.11.2 and §3.11.3. ``connect.attention``
# is the one function. Mutations made by hand on 2026-12-05, each killed by
# the named test:
#
# | # | Mutation | Test that fails |
# |---|---|---|
# | S1 | ``_ORDER`` puts ``reconnect`` before ``disconnected`` | ``test_the_order_of_the_states`` |
# | S2 | ``_ORDER`` puts ``more_access`` before ``reconnect`` | ``test_the_order_of_the_states`` |
# | S3 | ``attention`` fills ``missing`` for each state | ``test_the_order_of_the_states`` |
# | S4 | ``_row_reasons`` reads ``ops_approved`` and not ``ops_verdict`` | ``test_the_state_reads_the_verdict_and_logs_nothing`` |
# | S5 | an ``error`` row with a template reads ``none`` | ``test_one_case_for_each_state_and_reason`` |
# | S6 | ``_with_attention`` skips the ``api:`` rows | ``test_the_list_carries_the_state_and_never_finishing`` |
# | S7 | ``missing.scopes`` takes the title of the scope id | ``test_one_case_for_each_state_and_reason`` |

_ZB_SETTINGS = "ZohoBooks.settings.READ"
_ZB_INVOICES = "ZohoBooks.invoices.READ"
_ZB_CONTACTS = "ZohoBooks.contacts.READ"
_TWO = (_ZB_SETTINGS, _ZB_INVOICES)
_SECRET = "SENTINEL-FLOW1-SECRET-3c9e"
_EMPTY = {"scopes": [], "operations": []}


def _templates() -> tuple[Any, Any, Any]:
    import dataclasses

    from gateway.connections.api.salesforce import SALESFORCE
    from gateway.connections.api.template import Operation
    from gateway.connections.api.zoho_books import ZOHO_BOOKS

    with_write = dataclasses.replace(ZOHO_BOOKS, operations=(*ZOHO_BOOKS.operations, Operation(
        name="create_invoice", method="POST", path="/books/v3/invoices", cls="B",
        title="Make an invoice.", always_confirm=True)))
    return ZOHO_BOOKS, with_write, SALESFORCE


def _missing_of(template: Any, granted: tuple[str, ...]) -> dict[str, list[dict[str, str]]]:
    """The ``missing`` that *granted* gives, derived from the ops of the
    template. API-10c-2 (task 5219) added ops of more scopes, so the cases
    derive it here and pin no op list (a change on purpose)."""
    from gateway.connections.api import connect

    need = {connect.op_scope(template, op): op for op in template.operations}
    scopes = sorted(s for s in need if s not in granted)
    return {
        "scopes": [{"id": s, "title": connect.ZOHO_BOOKS_SCOPE_TITLES[s]} for s in scopes],
        "operations": sorted(
            ({"id": op.name, "title": op.title} for op in template.operations
             if connect.op_scope(template, op) in scopes), key=lambda o: o["id"]),
    }


def _meta(template: Any, **extra: str) -> dict[str, str]:
    from gateway.connections.api import connect

    return {**connect.provider_meta(template, {}, organization_id="60001"), **extra}


def _cases() -> list[tuple[str, dict[str, Any], str, list[str]]]:
    from gateway.connections.api import connect

    zb, zb_write, sf = _templates()
    full = connect.ZOHO_BOOKS_SCOPES
    ok = _meta(zb)
    return [
        ("no row", dict(status=None, template=zb), "none", []),
        ("no row, pick waits", dict(status=None, template=zb, finishing=True),
         "finishing", ["pick_organization"]),
        ("connected", dict(status="connected", template=zb, meta=ok, scopes=full), "none", []),
        ("connected, the mark only", dict(status="connected", template=zb, scopes=full, meta={
            **ok, connect.META_SCOPES_UNCONFIRMED: "1"}), "none", []),
        ("disconnected", dict(status="disconnected", template=zb, meta=ok, scopes=full),
         "disconnected", ["disconnected"]),
        ("token refused", dict(status="needs_reconnect", template=zb, meta=ok, scopes=full),
         "reconnect", ["token_refused"]),
        ("operations changed", dict(status="connected", template=zb_write, meta=ok, scopes=full),
         "reconnect", ["operations_changed"]),
        ("missing scope", dict(status="connected", template=zb, meta=ok, scopes=_TWO),
         "more_access", ["missing_scope"]),
        ("template unavailable, by the row",
         dict(status="error", last_error="template_unavailable", template=zb, meta=ok,
              scopes=full), "reconnect", ["template_unavailable"]),
        ("template unavailable, no template", dict(status="connected", template=None, meta=ok),
         "reconnect", ["template_unavailable"]),
        ("salesforce error", dict(status="error", last_error="sync_failed", template=sf,
                                  meta={connect.META_OPS_HASH: connect.ops_hash(sf)}),
         "reconnect", ["connection_error"]),
        ("zoho books error", dict(status="error", template=zb, meta=ok, scopes=full),
         "reconnect", ["connection_error"]),
        ("an unknown status", dict(status="paused", template=zb, meta=ok, scopes=full),
         "reconnect", ["connection_error"]),
    ]


def _attention(status: str | None, template: Any, *, meta: Any = None, scopes: Any = (),
               last_error: str | None = None, finishing: bool = False) -> Any:
    from gateway.connections.api import connect

    return connect.attention(status, last_error, template, meta, scopes, finishing=finishing)


@pytest.mark.parametrize(("name", "kw", "state", "reasons"), _cases(),
                         ids=[c[0] for c in _cases()])
def test_one_case_for_each_state_and_reason(
    name: str, kw: dict[str, Any], state: str, reasons: list[str],
) -> None:
    from gateway.connections.api import connect

    found = _attention(kw.pop("status"), kw.pop("template"), **kw)
    assert (found.attention, list(found.reasons)) == (state, reasons), name
    assert set(found.reasons) <= set(connect.REASONS)
    assert "new_operations" not in found.reasons, "FLOW-2 owns new_operations"
    if state == "more_access":
        expected = _missing_of(_templates()[0], _TWO)
        assert {"id": _ZB_CONTACTS, "title": "Contacts"} in expected["scopes"]
        assert found.missing() == expected
    else:
        assert found.missing() == _EMPTY


def test_two_of_fifteen_scopes_names_each_missing_scope_of_the_template() -> None:
    """Two of the 15 granted: ``missing`` names each scope that an op of the
    template needs and the row lacks, with its title, and each op of those
    scopes, sorted by id. A scope that no op needs is never ``missing``."""
    import dataclasses

    from gateway.connections.api import connect

    full, _, _ = _templates()
    # API-10c-4 (task 5392): the bank ops need the banking scope, and each of
    # the 15 scopes now has an op. So the case takes the template with no
    # banking op, and the banking scope is the scope that no op needs (a
    # change on purpose: the case took the whole template).
    zb = dataclasses.replace(full, operations=tuple(
        op for op in full.operations if connect.op_scope(full, op) != "ZohoBooks.banking.READ"))
    assert len(zb.operations) < len(full.operations)
    found = _attention("connected", zb, meta=_meta(zb),
                       scopes=("ZohoBooks.estimates.READ", "ZohoBooks.banking.READ"))
    assert found.attention == "more_access"
    # API-10c-2 (task 5219): the sales ops need more scopes, so the list
    # derives from the template (a change on purpose).
    # API-10c-3 (task 5391): the bill ops need the bills scope, so the scope
    # that no op needs is now the banking scope (a change on purpose).
    need = {connect.op_scope(zb, op) for op in zb.operations}
    assert [s["id"] for s in found.missing()["scopes"]] == sorted(need - {"ZohoBooks.estimates.READ"})
    assert {_ZB_CONTACTS, _ZB_INVOICES, _ZB_SETTINGS} <= need
    assert "ZohoBooks.banking.READ" not in need, "a scope that no op needs is never missing"
    ops = [o["id"] for o in found.missing()["operations"]]
    assert ops == sorted(op.name for op in zb.operations
                         if connect.op_scope(zb, op) != "ZohoBooks.estimates.READ")
    assert all(s["id"] in connect.ZOHO_BOOKS_SCOPES for s in found.missing()["scopes"])


def test_the_order_of_the_states() -> None:
    from gateway.connections.api import connect

    # The order of §3.11.3. A disconnected row has no other reason, so the
    # pin of the order is the fence of disconnected before reconnect.
    assert connect._ORDER == ("finishing", "disconnected", "reconnect", "more_access", "none")
    zb, zb_write, _ = _templates()
    ok = _meta(zb)
    finishing = _attention("disconnected", zb, meta=ok, finishing=True)
    assert (finishing.attention, finishing.reasons) == (
        "finishing", ("pick_organization", "disconnected"))
    dead = _attention("needs_reconnect", zb, meta=ok, scopes=_TWO)
    assert (dead.attention, dead.reasons) == ("reconnect", ("token_refused", "missing_scope"))
    assert dead.missing() == _EMPTY, "missing is empty unless the state is more_access"
    both = _attention("connected", zb_write, meta=ok, scopes=_TWO)
    assert (both.attention, both.reasons) == ("reconnect", ("operations_changed", "missing_scope"))
    assert both.missing() == _EMPTY
    pick_first = _attention("connected", zb, meta=ok, scopes=_TWO, finishing=True)
    assert (pick_first.attention, pick_first.reasons) == (
        "finishing", ("pick_organization", "missing_scope"))
    assert pick_first.missing() == _EMPTY


def test_the_state_reads_the_verdict_and_logs_nothing(monkeypatch) -> None:
    """A soft change of Books reads ``none``, and ``attention`` writes no
    line of ``ops_approved``."""
    import dataclasses

    from gateway.connections.api import connect

    zb, _, _ = _templates()
    first = dataclasses.replace(zb, operations=zb.operations[:2])
    lines: list[Any] = []

    class _Log:
        def info(self, *a: Any, **k: Any) -> None:
            lines.append((a, k))

    monkeypatch.setattr(connect, "_log", _Log())
    monkeypatch.setattr(connect, "_soft_seen", set())
    found = _attention("connected", zb, meta=_meta(first), scopes=connect.ZOHO_BOOKS_SCOPES)
    assert found.attention == "none" and lines == []


def test_each_scope_has_one_title() -> None:
    from gateway.connections.api import connect

    assert set(connect.ZOHO_BOOKS_SCOPE_TITLES) == set(connect.ZOHO_BOOKS_SCOPES)
    assert all(t and t[0].isupper() for t in connect.ZOHO_BOOKS_SCOPE_TITLES.values())
    assert set(connect.ZOHO_BOOKS_SCOPE_OF_MODULE.values()) <= set(connect.ZOHO_BOOKS_SCOPE_TITLES)


class _NoDb:
    async def execute(self, *a: Any, **k: Any) -> Any:
        raise RuntimeError("no table here")


async def test_the_list_carries_the_state_and_never_finishing(monkeypatch) -> None:
    """Each ``api:`` row of the list carries the three keys. Each other row
    has ``attention`` None. ``status`` and ``last_error`` stay (R6). The
    list never sends ``finishing`` or a pick choice, and no key holds a
    secret, a non-public meta value or a provider text."""
    import contextlib
    import json

    from gateway.connections import store
    from gateway.connections.api import connect

    zb, _, _ = _templates()
    current = connect.ops_hash(zb)

    def conn(row_id: str, provider: str, *, status: str = "connected",
             scopes: Any = connect.ZOHO_BOOKS_SCOPES, last_error: str | None = None) -> Any:
        return store.Connection(
            id=row_id, organization_id="o-1", provider=provider, scope_kind="org",
            member_email=None, created_at=None, updated_at=None, owning_app="integrations",
            status=status, provider_meta={
                **_meta(zb), "access_token": _SECRET, connect.META_OPS_HASH: current},
            scopes=scopes, connected_by="dana@fracktal.test", last_sync_at=None,
            last_error=last_error, consent_id="c-1")

    conns = [
        conn("full", "api:zoho_books"),
        conn("two", "api:zoho_books", scopes=(*_TWO, f"ZohoBooks.{_SECRET[:8]}.READ")),
        conn("gone", "api:zoho_books", status="disconnected"),
        conn("dead", "api:zoho_books", status="needs_reconnect", last_error=f"x {_SECRET}"),
        conn("lost", "api:no_such_template"),
        conn("crm", "zoho"),
    ]

    @contextlib.asynccontextmanager
    async def _session(org: str) -> Any:
        yield _NoDb()

    async def _list_all(db: Any, org: str) -> list[Any]:
        return list(conns)

    async def _none(*a: Any, **k: Any) -> list[Any]:
        return []

    monkeypatch.setattr(mod, "tenant_session", _session)
    monkeypatch.setattr(store, "list_all", _list_all)
    monkeypatch.setattr(mod, "_mcp_rows", _none)
    monkeypatch.setattr(mod, "_key_names", _none)
    rows, _ = await mod.build_rows("00000000-0000-0000-0000-000000000001",
                                   _user("admin:members:read"))
    by_id = {r.id.rsplit(":", 1)[1]: r for r in rows}
    assert (by_id["full"].attention, by_id["full"].reasons) == ("none", [])
    assert (by_id["two"].attention, by_id["two"].reasons) == ("more_access", ["missing_scope"])
    assert by_id["two"].missing["scopes"] == _missing_of(_templates()[0], _TWO)["scopes"]
    assert by_id["two"].status == "needs_reconnect", "status stays as it was (R6)"
    assert (by_id["gone"].attention, by_id["gone"].reasons) == ("disconnected", ["disconnected"])
    assert (by_id["dead"].attention, by_id["dead"].reasons) == ("reconnect", ["token_refused"])
    assert (by_id["lost"].attention, by_id["lost"].reasons) == (
        "reconnect", ["template_unavailable"])
    assert (by_id["lost"].status, by_id["lost"].last_error) == ("error", "template_unavailable")
    crm = by_id["crm"]
    assert (crm.attention, crm.reasons, crm.missing) == (None, [], _EMPTY)
    dumped = json.dumps([r.model_dump() for r in rows])
    assert "finishing" not in dumped and "choices" not in dumped
    assert _SECRET not in dumped and _SECRET[:8] not in dumped
