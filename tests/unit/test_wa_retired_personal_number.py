"""FO-70d (task 6492): an old row of the retired personal WhatsApp number.

Spec: project-docs/specs/front_office_apps.md §2.7 TR9.

``wa_accounts.provider`` can still be ``whatsmeow``, because migration 112
stays (R6). Its driver is gone. So the row must list and read as before, and
each path that needs a driver refuses in plain words. The routes of the bridge
and of the calls are gone from the app.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from acb_auth import UserContext, get_current_user
from acb_auth.access import build_access
from acb_auth.roles import UserRole
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway.routes.whatsapp import core
from gateway.routes.whatsapp.automation import outbound, transcription
from gateway.routes.whatsapp.transport import accounts, messages, send
from whatsapp_ingestion.providers import factory

WORDS = factory.RETIRED_PROVIDERS["whatsmeow"]
ACC = "11111111-1111-4111-8111-111111111111"
CHAT = "22222222-2222-4222-8222-222222222222"

_ACCOUNT = SimpleNamespace(
    id=ACC, phone_number="+910000000000", phone_number_id=f"bridge-{ACC}", waba_id=None,
    display_name="My phone", avatar_color=None, sync_status="live", sync_error=None,
    history_import_phase=0, quality_rating=None, last_synced_at=None, is_default=True,
    provider="whatsmeow", history_sync_state=None, history_sync_error=None,
    history_import_progress=None, created_at=None, credentials_encrypted="NOT-A-CIPHER")
_CHAT = SimpleNamespace(id=CHAT, account_id=ACC, wa_chat_id="91@s.whatsapp.net",
                        service_window_expires_at=None)
_MESSAGE = SimpleNamespace(
    id="m1", chat_id=CHAT, account_id=ACC, wa_message_id="w1", direction="in", kind="text",
    sender={"name": "Asha"}, body_text="the old message", transcript_text=None,
    quoted_wa_message_id=None, categories=[], intent=None, send_regime=None, sent_at=None)


def _member() -> UserContext:
    return UserContext(email="old@x.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:whatsapp"]))


class _DB:
    """Answers each read from the row it names, and records each statement."""

    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, stmt, params=None):
        sql = " ".join(str(stmt).split())
        self.sql.append(sql)
        if "FROM wa_messages" in sql or "FROM wa_media" in sql:
            rows = [_MESSAGE]
        elif "FROM wa_chats" in sql:
            rows = [_CHAT]
        else:
            rows = [_ACCOUNT]
        return SimpleNamespace(fetchone=lambda: rows[0], fetchall=lambda: rows,
                               scalar=lambda: 1, rowcount=1)

    async def commit(self) -> None: ...

    async def close(self) -> None: ...

    def writes(self) -> list[str]:
        return [s for s in self.sql if s.startswith(("INSERT", "UPDATE", "DELETE"))]


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> _DB:
    fake = _DB()

    @asynccontextmanager
    async def session():
        yield fake

    async def get_db():
        return fake

    for mod in (accounts, messages, outbound, send, transcription):
        monkeypatch.setattr(mod, "_tenant_session", session)
    monkeypatch.setattr(transcription, "_get_db", get_db)

    import acb_llm.key_store as ks

    def no_store():
        raise AssertionError("a refused row read the credential store")

    monkeypatch.setattr(ks, "get_key_store", no_store)
    return fake


@pytest.fixture
def client(db: _DB) -> TestClient:
    app = FastAPI()
    app.include_router(core.router)
    app.dependency_overrides[get_current_user] = _member
    return TestClient(app)


def test_the_list_shows_the_row_as_disconnected(client: TestClient) -> None:
    got = client.get("/whatsapp/accounts")
    assert got.status_code == 200
    row = got.json()[0]
    assert (row["provider"], row["sync_status"], row["sync_error"]) == (
        "whatsmeow", "disconnected", WORDS)


def test_its_stored_messages_still_read(client: TestClient) -> None:
    got = client.get(f"/whatsapp/chats/{CHAT}/messages")
    assert got.status_code == 200
    assert [m["body_text"] for m in got.json()] == ["the old message"]


def test_a_member_can_still_remove_it(client: TestClient) -> None:
    assert client.delete(f"/whatsapp/accounts/{ACC}").status_code == 204


@pytest.mark.parametrize("body", [{"text": "hi"}, {"template_name": "t"}])
def test_a_send_refuses_in_plain_words_and_writes_nothing(
    client: TestClient, db: _DB, body: dict,
) -> None:
    """The window is closed. The answer must not advise a template, because
    this number can send none."""
    got = client.post(f"/whatsapp/chats/{CHAT}/send", json=body)
    assert (got.status_code, got.json()["detail"]) == (409, WORDS)
    assert db.writes() == []


def test_a_voice_note_refuses_in_the_same_words(client: TestClient, db: _DB) -> None:
    got = client.post("/whatsapp/messages/m1/transcribe")
    assert (got.status_code, got.json()["detail"]) == (409, WORDS)
    assert db.writes() == []


async def test_the_two_background_paths_refuse_and_write_nothing(db: _DB) -> None:
    proposal = SimpleNamespace(payload={"account_id": ACC, "text": "hi",
                                        "targets": [{"wa_chat_id": "x", "chat_id": CHAT}]})
    # The approver reads the words, and never "It may have run" (task 6760).
    assert await outbound._wa_broadcast_handler(proposal) == {
        "ok": False, "error": WORDS, "sent": 0, "failed": 1, "total": 1}
    with pytest.raises(HTTPException) as refused:
        await transcription.transcribe_pending(ACC)
    assert (refused.value.status_code, refused.value.detail) == (409, WORDS)
    assert db.writes() == []


def test_the_connections_page_shows_it_as_broken() -> None:
    from gateway.routes import integrations_connections as page

    raw = SimpleNamespace(**{**vars(_ACCOUNT), "user_id": "old@x.test", "owner_kind": "member"})
    row = page._whatsapp_row(raw, _member())
    assert (row.status, row.last_error) == ("error", page._ERR_RETIRED)
    raw.provider = "cloud_api"
    assert page._whatsapp_row(raw, _member()).status == "connected"


def test_the_factory_builds_no_driver_for_it() -> None:
    with pytest.raises(ValueError) as refused:
        factory.build_provider("whatsmeow", {"session": ACC})
    assert str(refused.value) == WORDS
    assert factory.capabilities_of("whatsmeow") == frozenset()
    assert set(factory._PROVIDERS) == {"cloud_api"}
    assert not set(factory._PROVIDERS) & set(factory.RETIRED_PROVIDERS)
    assert factory.retired_reason("cloud_api") is None and factory.retired_reason(None) is None
    for word in ("whatsmeow", "bridge", "provider"):
        assert word not in WORDS


def test_the_sweep_takes_cloud_api_rows_only() -> None:
    """The SQL runs on Postgres in tests/unit/test_wa_event_pipeline_r8.py."""
    from gateway.routes.whatsapp.scheduler import LIVE_ACCOUNTS_SQL

    assert "provider = 'cloud_api'" in LIVE_ACCOUNTS_SQL


# ── The routes are gone ─────────────────────────────────────────────────────

_GONE = ("/whatsapp/bridge", "/whatsapp/calls")


def test_the_app_serves_no_bridge_and_no_call_route() -> None:
    from gateway.main import PUBLIC_ROUTES, app

    from tests.unit.test_websocket_routes_skip_get_current_user import _routes

    paths = {getattr(r, "path", "") for r in _routes(app)}
    assert "/whatsapp/webhook" in paths, "the walk read no route of the app"
    assert [p for p in sorted(paths) if p.startswith(_GONE)] == []
    assert [p for p in sorted(PUBLIC_ROUTES) if p.startswith(_GONE)] == []


@pytest.mark.parametrize(("method", "path"), [
    ("POST", "/whatsapp/bridge/ingest"), ("POST", "/whatsapp/bridge/reclassify"),
    ("POST", "/whatsapp/bridge/labels"), ("POST", "/whatsapp/bridge/avatars"),
    ("POST", "/whatsapp/bridge/paired"), ("POST", "/whatsapp/bridge/call-event"),
    ("POST", "/whatsapp/bridge/connect"), ("GET", "/whatsapp/bridge/status?account_id=a"),
    ("GET", "/whatsapp/calls?account_id=a"), ("POST", "/whatsapp/calls"),
    ("POST", "/whatsapp/calls/hangup"), ("GET", "/whatsapp/calls/diagnostics?account_id=a"),
    ("GET", "/whatsapp/calls/c1/recording?account_id=a"),
    ("POST", "/whatsapp/calls/c1/audio-token?account_id=a"),
])
def test_an_old_call_gets_no_answer(
    monkeypatch: pytest.MonkeyPatch, method: str, path: str,
) -> None:
    """An old bridge can still run on a box and post with its old secret."""
    from gateway.main import app

    monkeypatch.setenv("WHATSAPP_BRIDGE_SECRET", "s3cr3t")
    got = TestClient(app).request(method, path, json={"account_id": ACC},
                                  headers={"X-Bridge-Secret": "s3cr3t"})
    assert got.status_code in (401, 404), got.text
