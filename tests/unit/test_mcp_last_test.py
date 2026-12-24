"""Task 5187 (INT-WALK-2): the MCP Test leaves its result on the row.

An MCP row in the console said "Connected" from its status alone, although
no Test had passed. Now the Test of ``POST /integrations/mcp/{name}/test``
writes ``provider_meta.last_test`` through ``mcp.record_test``: ``ok``, a
short code and the UTC time. The list returns it as ``last_test``, and the
console reads it behind ``MCP_TEST_STATE_ORGS``.

These tests run the real ``record_test``, the real ``save`` and the real
route. Only the store under them is an in-memory dict. The R8 half is
``test_mcp_last_test_r8.py``.
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.connections import mcp, mcp_probe, mcp_tools, store
from gateway.routes import integrations_connections as routes

ORG = "00000000-0000-0000-0000-00000000a187"
NAME = "brave-search"
URL_A = "https://a.example.com/mcp"
URL_B = "https://b.example.com/mcp"
SECRET = "Bearer sentinel-int-walk-2-5187"
T0 = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)


class _Rows:
    """The registry rows of one org, with their header maps."""

    def __init__(self) -> None:
        self.rows: dict[str, store.Connection] = {}
        self.headers: dict[str, dict[str, str] | None] = {}
        #: Task 4722 (INT-SEC-1): the URL that the blob of a row seals.
        self.sealed: dict[str, str] = {}

    def put(self, name: str, meta: dict[str, Any], headers: dict[str, str] | None) -> None:
        provider = mcp.provider_for(name)
        self.rows[provider] = store.Connection(
            id="00000000-0000-0000-0000-0000000000b1", organization_id=ORG,
            provider=provider, owning_app=mcp.OWNING_APP, scope_kind="org",
            member_email=None, status=store.STATUS_CONNECTED, provider_meta=dict(meta),
            scopes=(), connected_by="admin@example.test", last_sync_at=None,
            last_error=None, created_at=T0, updated_at=T0)
        self.headers[provider] = headers

    def meta(self, name: str) -> dict[str, Any]:
        return dict(self.rows[mcp.provider_for(name)].provider_meta)


@pytest.fixture
def rows(monkeypatch: pytest.MonkeyPatch) -> _Rows:
    found = _Rows()

    @asynccontextmanager
    async def _session(org: str):
        assert org == ORG, "the write left the org of the caller"
        yield object()

    async def _lock_row(db: Any, org: str, provider: str, app: str) -> Any:
        conn = found.rows.get(provider)
        return (conn, None) if conn is not None and org == ORG else None

    async def _headers(db: Any, org: str, prefix: str, app: str) -> dict[str, Any]:
        return dict(found.headers) if org == ORG else {}

    async def _sealed_url(db: Any, org: str, provider: str, app: str) -> str:
        return found.sealed.get(provider, "") if org == ORG else ""

    async def _merge(db: Any, org: str, provider: str, app: str, extra: dict[str, Any]) -> Any:
        conn = found.rows[provider]
        found.rows[provider] = replace(conn, provider_meta={**conn.provider_meta, **extra})
        return found.rows[provider]

    async def _save_headers(db: Any, org: str, provider: str, app: str, headers: Any, *,
                            provider_meta: dict[str, Any], connected_by: str,
                            enabled: bool = True, **_: Any) -> Any:
        found.put(provider.removeprefix(mcp.PREFIX), provider_meta, dict(headers or {}))
        return found.rows[provider]

    async def _nothing(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(mcp, "tenant_session", _session)
    monkeypatch.setattr(mcp, "_utcnow", lambda: T0)
    monkeypatch.setattr(store, "lock_row", _lock_row)
    monkeypatch.setattr(store, "load_headers_by_prefix", _headers)
    monkeypatch.setattr(store, "load_sealed_url", _sealed_url)
    monkeypatch.setattr(store, "merge_meta_by_key", _merge)
    monkeypatch.setattr(store, "save_headers", _save_headers)
    monkeypatch.setattr(mcp, "_lock_name", _nothing)
    return found


def _meta(url: str = URL_A, **extra: Any) -> dict[str, Any]:
    return {"name": NAME, "label": NAME, "transport": "http-sse", "url": url,
            "agent_scope": ["*"], **extra}


def _tested(url: str = URL_A, headers: dict[str, str] | None = None, *,
            oauth: bool = False, transport: str = "http-sse",
            consent: str = "") -> mcp.StoredServer:
    return mcp.StoredServer(
        name=NAME, label=NAME, description="", transport=transport, url=url,
        agent_scope=("*",), enabled=True, header_names=tuple(headers or {}),
        headers=dict(headers or {}), oauth=oauth, consent=consent)


# ── record_test ─────────────────────────────────────────────────────────────


async def test_a_passed_test_writes_ok_and_the_time(rows: _Rows) -> None:
    rows.put(NAME, _meta(), {"Authorization": SECRET})
    assert await mcp.record_test(ORG, _tested(headers={"Authorization": SECRET}), ok=True)
    assert rows.meta(NAME)["last_test"] == {"ok": True, "code": None, "at": T0.isoformat()}


async def test_a_failed_test_writes_its_code(rows: _Rows) -> None:
    rows.put(NAME, _meta(), {})
    assert await mcp.record_test(ORG, _tested(), ok=False, code=mcp_probe.UNAUTHORIZED)
    assert rows.meta(NAME)["last_test"] == {
        "ok": False, "code": "unauthorized", "at": T0.isoformat()}


async def test_an_unknown_code_is_stored_as_none(rows: _Rows) -> None:
    rows.put(NAME, _meta(), {})
    assert await mcp.record_test(ORG, _tested(), ok=False, code=f"failed {SECRET}")
    assert rows.meta(NAME)["last_test"]["code"] is None


async def test_the_record_holds_no_secret(rows: _Rows) -> None:
    rows.put(NAME, _meta(), {"Authorization": SECRET})
    tested = _tested(headers={"Authorization": SECRET})
    await mcp.record_test(ORG, tested, ok=False, code=SECRET)
    stored = json.dumps(rows.meta(NAME)["last_test"])
    assert "sentinel" not in stored and "Authorization" not in stored
    assert set(rows.meta(NAME)["last_test"]) == {"ok", "code", "at"}


@pytest.mark.parametrize(("label", "tested"), [
    ("a new URL", _tested(url=URL_B)),
    ("new headers", _tested(headers={"Authorization": "Bearer other"})),
    ("a header row that became OAuth", _tested(oauth=True)),
    # Only the transport differs: the URL, the headers and the kind match.
    ("a new transport", _tested(transport="http")),
])
async def test_a_save_during_the_test_takes_no_result(rows: _Rows, label: str,
                                                      tested: mcp.StoredServer) -> None:
    rows.put(NAME, _meta(), {})
    assert not await mcp.record_test(ORG, tested, ok=True), label
    assert "last_test" not in rows.meta(NAME)


async def test_an_oauth_row_takes_the_result_of_its_own_consent(rows: _Rows) -> None:
    rows.put(NAME, _meta(auth="oauth", consent_id="c1"), None)
    assert await mcp.record_test(ORG, _tested(oauth=True, consent="c1"), ok=True)
    assert rows.meta(NAME)["last_test"]["ok"] is True


async def test_a_consent_during_the_test_drops_the_result(rows: _Rows) -> None:
    # The Test read the row with consent c1. A new consent wrote c2 and
    # removed the old result before the old token's answer came back.
    rows.put(NAME, _meta(auth="oauth", consent_id="c2"), None)
    assert not await mcp.record_test(ORG, _tested(oauth=True, consent="c1"), ok=True)
    assert "last_test" not in rows.meta(NAME)
    # An old OAuth row with no consent id cannot take a result from a Test
    # that began after a consent wrote one.
    rows.put(NAME, _meta(auth="oauth"), None)
    assert not await mcp.record_test(ORG, _tested(oauth=True, consent="c1"), ok=True)


def test_the_row_reads_its_consent_id() -> None:
    conn = store.Connection(
        id="00000000-0000-0000-0000-0000000000b1", organization_id=ORG,
        provider=mcp.provider_for(NAME), owning_app=mcp.OWNING_APP, scope_kind="org",
        member_email=None, status=store.STATUS_CONNECTED,
        provider_meta=_meta(auth="oauth", consent_id="c9"), scopes=(),
        connected_by=None, last_sync_at=None, last_error=None,
        created_at=None, updated_at=None)
    assert mcp._server(conn, {}, with_headers=False).consent == "c9"


async def test_a_row_with_a_sealed_url_takes_only_a_test_of_that_url(rows: _Rows) -> None:
    """INT-SEC-1 (task 4722): the run and the Test send to the URL that the
    blob seals, so the row takes a result only for that URL."""
    rows.put(NAME, _meta(url=URL_A), {})
    rows.sealed[mcp.provider_for(NAME)] = URL_B
    assert not await mcp.record_test(ORG, _tested(url=URL_A), ok=True)
    assert "last_test" not in rows.meta(NAME)
    assert await mcp.record_test(ORG, _tested(url=URL_B), ok=True)
    assert rows.meta(NAME)["last_test"]["ok"] is True


async def test_a_link_row_and_a_missing_row_take_no_result(rows: _Rows) -> None:
    assert not await mcp.record_test(ORG, _tested(), ok=True)
    # The link row matches the Test in every other fact: no URL, the same
    # transport, no OAuth and the same (empty) header map. Only the link
    # check can refuse it.
    rows.put(NAME, {"name": NAME, "transport": "link"}, {})
    assert not await mcp.record_test(ORG, _tested(url="", transport="link"), ok=True)
    assert "last_test" not in rows.meta(NAME)


async def test_a_save_that_replaces_the_server_clears_the_result(rows: _Rows) -> None:
    rows.put(NAME, _meta(), {})
    await mcp.record_test(ORG, _tested(), ok=True)
    assert rows.meta(NAME)["last_test"]["ok"] is True
    await mcp.save(ORG, name=NAME, url=URL_B, headers={"Authorization": SECRET},
                   connected_by="admin@example.test")
    assert "last_test" not in rows.meta(NAME)


# ── The one parse ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "want"), [
    ({"ok": True, "code": None, "at": "t"}, {"ok": True, "code": None, "at": "t"}),
    ({"ok": False, "code": "timeout", "at": "t"}, {"ok": False, "code": "timeout", "at": "t"}),
    ({"ok": False, "code": "token_expired", "at": "t"},
     {"ok": False, "code": "token_expired", "at": "t"}),
    ({"ok": False, "code": "<b>x</b>", "at": "t"}, {"ok": False, "code": None, "at": "t"}),
    ({"ok": True, "code": "timeout", "at": "t"}, {"ok": True, "code": None, "at": "t"}),
    ({"ok": "true", "at": "t"}, None),
    ({"ok": True}, None),
    ("passed", None),
    (None, None),
])
def test_the_row_reads_only_a_clean_result(raw: Any, want: Any) -> None:
    meta = {} if raw is None else {"last_test": raw}
    assert mcp._last_test(meta) == want


# ── The route ───────────────────────────────────────────────────────────────


def _client(monkeypatch: pytest.MonkeyPatch, srv: mcp.StoredServer | None,
            recorded: list[dict[str, Any]], *, handshake: Any) -> TestClient:
    async def _get_one(org: str, name: str) -> Any:
        return srv

    async def _record(org: str, tested: Any, *, ok: bool, code: str | None = None) -> bool:
        recorded.append({"org": org, "name": tested.name, "ok": ok, "code": code})
        return True

    monkeypatch.setattr(mcp, "get_one", _get_one)
    monkeypatch.setattr(mcp, "record_test", _record)
    monkeypatch.setattr(mcp_tools, "handshake", handshake)
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email="admin@example.test", role=UserRole.EMPLOYEE, organization_id=ORG,
        access=build_access(["feature:integrations", "integrations:manage",
                             "admin:members:read"]))
    return TestClient(app, raise_server_exceptions=False)


async def _passes(srv: Any) -> int:
    return 3


async def _refused(srv: Any) -> int:
    raise mcp_tools.NotMcp("not an MCP server")


def test_the_route_records_a_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[dict[str, Any]] = []
    client = _client(monkeypatch, _tested(), recorded, handshake=_passes)
    res = client.post(f"/integrations/mcp/{NAME}/test")
    assert res.json() == {"ok": True, "tools": 3, "error": None}
    assert recorded == [{"org": ORG, "name": NAME, "ok": True, "code": None}]


def test_the_route_records_a_failure_with_its_code(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[dict[str, Any]] = []
    client = _client(monkeypatch, _tested(), recorded, handshake=_refused)
    res = client.post(f"/integrations/mcp/{NAME}/test")
    assert res.json()["error"] == "not_mcp"
    assert recorded == [{"org": ORG, "name": NAME, "ok": False, "code": "not_mcp"}]


def test_an_ended_sign_in_records_token_expired(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[dict[str, Any]] = []
    client = _client(monkeypatch, _tested(oauth=True), recorded, handshake=_passes)

    async def _expired(org: str, name: str) -> tuple[str, dict[str, str]]:
        return mcp.TEST_BEARER_EXPIRED, {}

    monkeypatch.setattr(mcp, "oauth_test_header", _expired)
    assert client.post(f"/integrations/mcp/{NAME}/test").json()["error"] == "token_expired"
    assert recorded == [{"org": ORG, "name": NAME, "ok": False, "code": "token_expired"}]


def test_a_row_with_no_url_records_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[dict[str, Any]] = []
    client = _client(monkeypatch, _tested(url=""), recorded, handshake=_passes)
    assert client.post(f"/integrations/mcp/{NAME}/test").json()["error"] == "no_url"
    assert recorded == []


def test_a_failed_record_keeps_the_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _tested(), [], handshake=_passes)

    async def _broken(*_a: Any, **_k: Any) -> bool:
        raise RuntimeError(SECRET)

    monkeypatch.setattr(mcp, "record_test", _broken)
    res = client.post(f"/integrations/mcp/{NAME}/test")
    assert res.status_code == 200 and res.json()["ok"] is True


# ── The list ────────────────────────────────────────────────────────────────


async def test_the_list_returns_the_result_and_no_other_key(monkeypatch: pytest.MonkeyPatch) -> None:
    passed = replace(_tested(headers={"Authorization": SECRET}),
                     last_test={"ok": False, "code": "timeout", "at": T0.isoformat()})
    fresh = replace(_tested(), name="fresh")

    async def _list(org: str) -> list[Any]:
        return [passed, fresh]

    monkeypatch.setattr(mcp, "list_servers", _list)
    user = UserContext(email="admin@example.test", role=UserRole.EMPLOYEE,
                       organization_id=ORG, access=build_access(["integrations:manage"]))
    out = {r.detail["name"]: r for r in await routes._mcp_rows(ORG, user)}
    assert all(r.test_state is False for r in out.values())  # the flag is off by default
    assert out[NAME].last_test is not None
    assert out[NAME].last_test.model_dump() == {
        "ok": False, "code": "timeout", "at": T0.isoformat()}
    assert out["fresh"].last_test is None
    assert "sentinel" not in json.dumps([r.model_dump() for r in out.values()])


@pytest.mark.parametrize(("value", "want"), [
    ("", False),
    ("*", True),
    (f" {ORG.upper()} , other", True),
    ("00000000-0000-0000-0000-000000000999", False),
])
def test_the_flag_reads_the_org_of_the_session(monkeypatch: pytest.MonkeyPatch,
                                               value: str, want: bool) -> None:
    monkeypatch.setattr(get_settings(), "mcp_test_state_orgs", value, raising=False)
    assert routes.mcp_test_state_allowed(ORG) is want
    assert routes.mcp_test_state_allowed(None) is False


async def test_the_flag_rides_on_each_mcp_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """One read gives the rows and the flag, so the console never draws a
    row before it knows the flag."""
    async def _list(org: str) -> list[Any]:
        return [_tested()]

    monkeypatch.setattr(mcp, "list_servers", _list)
    monkeypatch.setattr(get_settings(), "mcp_test_state_orgs", ORG, raising=False)
    user = UserContext(email="admin@example.test", role=UserRole.EMPLOYEE,
                       organization_id=ORG, access=build_access(["integrations:manage"]))
    (row,) = await routes._mcp_rows(ORG, user)
    assert row.test_state is True
    assert "mcp_test_state" not in routes.ConnectionsOut.model_fields


def test_only_the_operator_writes_the_flag() -> None:
    from acb_common import env_guard

    assert env_guard.is_platform_env("MCP_TEST_STATE_ORGS")
    assert env_guard.is_platform_env("mcp_test_state_orgs")
