"""Task 5186 (INT-WALK-1): an add with ``create_only`` never replaces a server.

``POST /integrations/mcp`` adds a server, or replaces the one of that name.
The console asks the member before a replace, but only from its own list.
So a second admin, a stale page or an API client could replace a server with
no question. With ``create_only: true``, a name that the org already uses
answers 409 ``name_taken``, and the stored row stays as it was.

These tests run the real route and the real ``mcp.save``. Only the store
under ``save`` is an in-memory dict, so the order of the checks in ``save``
is the code under test. The R8 half is in ``test_mcp_register_r8.py``.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway import outbound_guard
from gateway.connections import mcp, profile_trigger, store
from gateway.routes import integrations

ORG = "00000000-0000-0000-0000-00000000a186"
NAME = "brave-search"
URL_A = "https://a.example.com/mcp"
URL_B = "https://b.example.com/mcp"
T0 = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)
T1 = datetime(2026, 12, 4, 9, 5, tzinfo=UTC)


class _Rows:
    """The registry rows of one org, by provider, and a log of each write."""

    def __init__(self) -> None:
        self.rows: dict[str, store.Connection] = {}
        self.writes: list[str] = []
        self.locks: list[str] = []

    def put(self, name: str, meta: dict[str, Any]) -> store.Connection:
        conn = store.Connection(
            id=f"id-{name}", organization_id=ORG, provider=f"{mcp.PREFIX}{name}",
            owning_app=mcp.OWNING_APP, scope_kind="org", member_email=None,
            status=store.STATUS_CONNECTED, provider_meta=dict(meta), scopes=(),
            connected_by="first@example.test", last_sync_at=None, last_error=None,
            created_at=T0, updated_at=T0,
        )
        self.rows[conn.provider] = conn
        return conn


@pytest.fixture
def rows(monkeypatch: pytest.MonkeyPatch) -> _Rows:
    r = _Rows()

    @asynccontextmanager
    async def session(org: str):
        assert org == ORG
        yield object()

    async def lock_name(db: Any, org: str, name: str) -> None:
        r.locks.append(f"name:{name}")

    async def lock_row(db: Any, org: str, provider: str, owning_app: str):
        r.locks.append(f"row:{provider}")
        conn = r.rows.get(provider)
        return None if conn is None else (conn, None)

    async def save_headers(db: Any, org: str, provider: str, owning_app: str,
                           headers: Any, *, provider_meta: dict[str, Any],
                           connected_by: str, enabled: bool,
                           break_hook: bool = True, sealed_url: str = "") -> store.Connection:
        # Task 5292: the real save_headers takes break_hook since #3816.
        # Task 4722 (INT-SEC-1): and sealed_url, empty with the flag off.
        assert sealed_url == "", "the flag is off in this suite"
        r.writes.append(provider)
        old = r.rows.get(provider)
        conn = store.Connection(
            id=f"id-{provider}", organization_id=org, provider=provider,
            owning_app=owning_app, scope_kind="org", member_email=None,
            status=store.STATUS_CONNECTED if enabled else store.STATUS_DISCONNECTED,
            provider_meta=dict(provider_meta), scopes=(), connected_by=connected_by,
            last_sync_at=None, last_error=None,
            created_at=old.created_at if old else T1, updated_at=T1,
        )
        r.rows[provider] = conn
        return conn

    async def update_oauth_public(db: Any, conn: store.Connection, extra: dict[str, Any],
                                  *, enabled: bool, credential: Any = None) -> store.Connection:
        assert credential is None, "the flag is off in this suite, so the blob stays"
        r.writes.append(conn.provider)
        new = replace(conn, provider_meta={**conn.provider_meta, **extra}, updated_at=T1)
        r.rows[conn.provider] = new
        return new

    async def no_check(url: str) -> None:
        return None

    async def no_sealed_url(db: Any, org: str, provider: str, owning_app: str) -> str:
        # Task 4722 (INT-SEC-1): no row of this suite seals its URL.
        return ""

    async def no_queue(*a: Any, **kw: Any) -> None:
        return None

    monkeypatch.setattr(mcp, "tenant_session", session)
    monkeypatch.setattr(mcp, "_lock_name", lock_name)
    monkeypatch.setattr(store, "lock_row", lock_row)
    monkeypatch.setattr(store, "save_headers", save_headers)
    monkeypatch.setattr(store, "update_oauth_public", update_oauth_public)
    monkeypatch.setattr(store, "load_sealed_url", no_sealed_url)
    monkeypatch.setattr(outbound_guard, "check_mcp_url", no_check)
    monkeypatch.setattr(profile_trigger, "queue_profile", no_queue)
    monkeypatch.setattr(integrations, "audit_integration", lambda *a, **kw: None)
    monkeypatch.setattr(integrations, "current_tenant", lambda: ORG)
    return r


@pytest.fixture
def client(rows: _Rows) -> TestClient:
    app = FastAPI()
    app.include_router(integrations.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email="admin@example.test", role=UserRole.EXECUTIVE,
        access=build_access(["feature:integrations", "integrations:manage"]),
    )
    return TestClient(app, raise_server_exceptions=False)


def _add(client: TestClient, url: str, **body: Any):
    return client.post("/integrations/mcp", json={
        "name": NAME, "transport": "http-sse", "url": url,
        "headers": {"Authorization": "Bearer t"}, **body,
    })


def test_an_add_with_create_only_on_a_free_name_answers_201(client, rows) -> None:
    res = _add(client, URL_A, create_only=True)
    assert res.status_code == 201, res.text
    assert res.json() == {"ok": True, "name": NAME}
    assert rows.rows[f"mcp:{NAME}"].provider_meta["url"] == URL_A
    # The name lock comes before the row lock, as for every writer.
    assert rows.locks == [f"name:{NAME}", f"row:mcp:{NAME}"]


def test_a_second_add_with_create_only_answers_409_and_keeps_the_row(client, rows) -> None:
    assert _add(client, URL_A, create_only=True).status_code == 201
    before = rows.rows[f"mcp:{NAME}"]
    writes = list(rows.writes)

    res = _add(client, URL_B, create_only=True)

    assert res.status_code == 409, res.text
    assert res.json()["detail"] == {
        "code": "name_taken",
        "message": "A server with this name is already connected. "
                   "Choose another name, or replace it.",
    }
    assert rows.rows[f"mcp:{NAME}"] == before
    assert rows.writes == writes, "a refused add wrote a row"
    # The refusal came under both locks.
    assert rows.locks[-2:] == [f"name:{NAME}", f"row:mcp:{NAME}"]


def test_an_add_with_no_create_only_still_replaces(client, rows) -> None:
    assert _add(client, URL_A, create_only=True).status_code == 201
    res = _add(client, URL_B)
    assert res.status_code == 201, res.text
    assert rows.rows[f"mcp:{NAME}"].provider_meta["url"] == URL_B


def test_create_only_false_is_today_behaviour(client, rows) -> None:
    rows.put(NAME, {"url": URL_A, "transport": "http-sse"})
    res = _add(client, URL_B, create_only=False)
    assert res.status_code == 201, res.text
    assert rows.rows[f"mcp:{NAME}"].provider_meta["url"] == URL_B


def test_create_only_is_strict(client, rows) -> None:
    """A string "false" is 422, so a loose client never replaces by mistake."""
    rows.put(NAME, {"url": URL_A, "transport": "http-sse"})
    res = _add(client, URL_B, create_only="false")
    assert res.status_code == 422, res.text
    assert rows.writes == []


def test_a_link_row_with_create_only_still_answers_the_link_409(client, rows) -> None:
    rows.put(NAME, {"transport": "link"})
    before = rows.rows[f"mcp:{NAME}"]
    res = _add(client, URL_B, create_only=True)
    assert res.status_code == 409, res.text
    assert res.json()["detail"].startswith("A local connector uses this name")
    assert rows.rows[f"mcp:{NAME}"] == before
    assert rows.writes == []


def test_an_oauth_row_with_create_only_answers_name_taken(client, rows) -> None:
    rows.put(NAME, {"url": URL_A, "transport": "http-sse", "auth": store.AUTH_OAUTH})
    before = rows.rows[f"mcp:{NAME}"]
    # Even the same URL is refused: create_only means a new name only.
    res = _add(client, URL_A, create_only=True)
    assert res.status_code == 409, res.text
    assert res.json()["detail"]["code"] == "name_taken"
    assert rows.rows[f"mcp:{NAME}"] == before
    assert rows.writes == []


async def test_save_raises_mcp_name_taken_before_any_write(rows) -> None:
    rows.put(NAME, {"url": URL_A, "transport": "http-sse"})
    with pytest.raises(mcp.McpNameTaken):
        await mcp.save(ORG, name=NAME, url=URL_B, headers=None,
                       connected_by="b@example.test", create_only=True)
    assert rows.writes == []
    assert issubclass(mcp.McpNameTaken, ValueError)
