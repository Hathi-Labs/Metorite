"""Task 5635 (Rung 0): an undecided room answers 503 with a retry hint.

These need no database. ``test_chat_new_race_r8.py`` holds the R8 cases.

* A room resolve that cannot decide (no tenant, a NULL existence bit, a lock
  wait that ran out) answers 503 with ``Retry-After``. The client keeps the
  chat id and tries again.
* A row of another tenant answers 403, with no hint and nothing about that
  tenant (``_elsewhere()``).
* The room resolve takes the same lock key, with the same wait, as the create
  of a new chat (``routes/chat.py`` ``_open_new_session_locked``).
"""
from __future__ import annotations

import pathlib

import pytest

pytest.importorskip("fastapi")

_ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
_BOB = "bob@a.test"
_ROOT = pathlib.Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway"


class _FakeSession:
    def __init__(self, value):
        self.value = value

    def execute(self, *_a, **_k):
        return self

    def scalar(self):
        return self.value


@pytest.mark.parametrize(("bit", "anywhere", "elsewhere"), [
    (True, True, True), (False, False, False), (None, None, True),
])
def test_the_existence_bit_keeps_null_apart(bit, anywhere, elsewhere):
    """The room resolve reads three answers. The write helpers keep their
    bool, where NULL still counts as elsewhere."""
    from gateway import rooms

    assert rooms.session_exists_anywhere(_FakeSession(bit), "s") is anywhere
    assert rooms.session_exists_elsewhere(_FakeSession(bit), "s") is elsewhere


def test_no_tenant_answers_503_with_a_retry_hint():
    """A failed identity resolve gives no org. ``tenant_session(None)`` raises
    ``TenantUnbound``, and the answer is ``_undecidable()``."""
    from gateway import rooms

    access = rooms.resolve_room_access("some-chat", _BOB, organization_id=None)
    assert access.resolve_failed is True
    assert access.can_send is False
    assert access.refusal_status == 503
    assert access.refusal_headers == {"Retry-After": "2", "X-Metorite-Refusal": "room_check"}


def test_a_null_existence_bit_answers_503(monkeypatch):
    from gateway import rooms

    def _null(*_a):
        raise rooms.SessionExistenceUnknown("some-chat")

    monkeypatch.setattr(rooms, "_load_room", _null)
    access = rooms.resolve_room_access("some-chat", _BOB, organization_id=_ORG)
    assert (access.resolve_failed, access.refusal_status) == (True, 503)


def test_the_lock_key_and_wait_match_the_create():
    from gateway import rooms
    from gateway.routes import chat

    assert rooms._NEW_CHAT_LOCK_TIMEOUT == chat._NEW_CHAT_LOCK_TIMEOUT
    key = "hashtextextended('chat_new:' || :id, 0)"
    assert key in (_ROOT / "rooms.py").read_text(encoding="utf-8")
    assert key in (_ROOT / "routes/chat.py").read_text(encoding="utf-8")


def test_every_503_room_refusal_carries_the_hint():
    """Each raise that takes its status from the room passes its headers."""
    import re

    for name in ("routes/agent.py", "routes/chat.py"):
        src = (_ROOT / name).read_text(encoding="utf-8")
        starts = [m.start() for m in re.finditer(r"status_code=room\.refusal_status", src)]
        assert starts, name
        for at in starts:
            call = src[at:src.index("\n        )", at)]
            assert "headers=room.refusal_headers" in call, (name, call)


def _stream(monkeypatch, loaded):
    """``POST /agent/run/stream`` through FastAPI, with ``_load_room`` faked."""
    from acb_auth import UserContext, get_current_user
    from acb_auth.roles import UserRole
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway import rooms
    from gateway.routes import agent

    def _load(*_a):
        if isinstance(loaded, Exception):
            raise loaded
        return loaded

    async def _never(*_a, **_k):
        raise AssertionError("the route went past the room refusal")

    monkeypatch.setattr(rooms, "_load_room", _load)
    monkeypatch.setattr(agent, "_prepare_if_new_thread", _never)
    monkeypatch.setattr(agent, "_route_incoming_turn", _never)
    user = UserContext(email=_BOB, role=UserRole.EMPLOYEE, organization_id=_ORG)
    app = FastAPI()
    app.post("/agent/run/stream")(agent.run_agent_stream_endpoint)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app).post("/agent/run/stream", json={
        "agent": "orchestrator", "thread_id": "t-5635",
        "payload": {"mode": "chat", "message": "hello", "messages": []},
    })


def test_the_run_answers_503_with_retry_after_when_the_room_is_undecided(monkeypatch):
    from gateway import rooms

    r = _stream(monkeypatch, rooms.SessionExistenceUnknown("t-5635"))
    assert r.status_code == 503, r.text
    assert r.headers.get("retry-after") == "2"
    assert r.headers.get("x-metorite-refusal") == "room_check"
    assert "try again" in r.text.lower()


def test_the_run_answers_403_with_no_hint_for_another_tenants_room(monkeypatch):
    from gateway import rooms

    r = _stream(monkeypatch, rooms._ELSEWHERE)
    assert r.status_code == 403, r.text
    assert "retry-after" not in r.headers
    assert "x-metorite-refusal" not in r.headers
    assert "not a participant" in r.text.lower()


def test_a_message_save_answers_503_with_retry_after(monkeypatch):
    from acb_auth import UserContext, get_current_user
    from acb_auth.roles import UserRole
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway import rooms
    from gateway.routes.chat import save_messages

    def _boom(*_a):
        raise RuntimeError("pool")

    monkeypatch.setattr(rooms, "_load_room", _boom)
    user = UserContext(email=_BOB, role=UserRole.EMPLOYEE, organization_id=_ORG)
    app = FastAPI()
    app.post("/chat/sessions/{session_id}/messages")(save_messages)
    app.dependency_overrides[get_current_user] = lambda: user
    r = TestClient(app).post("/chat/sessions/t-5635/messages", json=[])
    assert r.status_code == 503, r.text
    assert r.headers.get("retry-after") == "2"
    assert r.headers.get("x-metorite-refusal") == "room_check"


def _get_messages(monkeypatch, loaded):
    """``GET /chat/sessions/{id}/messages`` through FastAPI, ``_load_room`` faked."""
    from acb_auth import UserContext, get_current_user
    from acb_auth.roles import UserRole
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway import rooms
    from gateway.routes.chat import get_messages

    def _load(*_a):
        if isinstance(loaded, Exception):
            raise loaded
        return loaded

    monkeypatch.setattr(rooms, "_load_room", _load)
    user = UserContext(email=_BOB, role=UserRole.EMPLOYEE, organization_id=_ORG)
    app = FastAPI()
    app.get("/chat/sessions/{session_id}/messages")(get_messages)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app).get("/chat/sessions/t-5635/messages")


def test_a_history_read_answers_503_when_the_room_is_undecided(monkeypatch):
    """An empty list read as an empty chat, and the screen polled in silence."""
    r = _get_messages(monkeypatch, RuntimeError("pool"))
    assert r.status_code == 503, r.text
    assert r.headers.get("retry-after") == "2"
    assert r.headers.get("x-metorite-refusal") == "room_check"


def test_a_history_read_of_another_tenants_room_stays_an_empty_list(monkeypatch):
    """A refusal keeps the old answer, and it says nothing about that tenant."""
    from gateway import rooms

    r = _get_messages(monkeypatch, rooms._ELSEWHERE)
    assert r.status_code == 200, r.text
    assert r.json() == []
