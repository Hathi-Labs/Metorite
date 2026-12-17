"""Task 6075: a chat that the member deleted stays deleted (R8).

The bug: a member deletes a chat while the assistant still answers. The run
then saved its answer, and that save made the chat row again. So the chat came
back, and each mark of its old row was lost.

Each test uses the real routes and the real fold, as the app role under FORCE
RLS. The relay, the model and Redis are the only stubs. ``marks`` is the Redis:
a dict under the real tenant keys.

Mutations this suite catches (R7):

* ``_ensure_session`` ignores ``make``: the run, the erase and the mint cases;
* the fold drops ``run_chat_is_gone``: the run case and the trace case;
* the delete route writes no mark: the tab, retry and sweep cases;
* ``_post_row`` drops ``make_chat``, or a door drops ``refuse_if_deleted``;
* the mark refuses without reading the row: the kept-chat and new-chat cases;
* the mark drops the org: the other-company case.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_chat_delete_stays_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import types
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from gateway.routes import agent as _agent
from sqlalchemy import text

# Fixtures by name, so ruff sees F401 and F811.
from tests.unit.test_chat_prompt_saved_at_start import (  # noqa: F401
    _client,
    _run_body,
    _send_and_close,
    world,
)
from tests.unit.test_chat_write_under_rls import (  # noqa: F401
    _ALICE,
    _BOB,
    _CAROL,
    _admin_one,
    _browser_rows,
    _new_session,
    _sid,
    _user,
    graph_as_app,
    members,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_WORDS = "The quote is ready."
#: Taken before `world` stubs it.
_REAL_PREPARE = _agent._prepare_if_new_thread


@pytest.fixture(autouse=True)
def marks(monkeypatch):
    """The Redis of the marks: a dict, under the real tenant keys."""
    from acb_common import tenant_redis

    store: dict[str, str] = {}

    class _Redis:
        async def set(self, k, value, ex=None):
            assert ex, "a mark with no end"
            store[k.value] = value

        async def exists(self, k):
            return int(k.value in store)

    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_k: _Redis())
    return store


@pytest.fixture
def replay(monkeypatch):
    """The event log of a run that answered :data:`_WORDS`."""
    from gateway import chat_fold
    from orchestrator import stream_relay

    async def _replay(*_a, **_k):
        return [
            {"type": "RUN_STARTED"},
            {"type": "TEXT_MESSAGE_START", "messageId": "seg"},
            {"type": "TEXT_MESSAGE_CONTENT", "messageId": "seg", "delta": _WORDS},
            {"type": "TEXT_MESSAGE_END", "messageId": "seg"},
            {"type": "RUN_FINISHED"},
        ]

    async def _solo(*_a, **_k):
        return None

    monkeypatch.setattr(stream_relay, "replay_events", _replay)
    monkeypatch.setattr(chat_fold, "_run_authority", _solo)


def _delete(org: str, sid: str, email: str = _ALICE) -> Any:
    from gateway.routes.chat import delete_session

    return delete_session(sid, user=_user(email, org))


def _erase(db: Any, sid: str) -> None:
    """The row goes with no mark, as an account erase takes it."""
    with db.admin_engine.begin() as c:
        c.execute(text("DELETE FROM chat_session WHERE id = :s"), {"s": sid})


def _chat(db: Any, sid: str):
    return _admin_one(db, "SELECT * FROM chat_session WHERE id = :s", s=sid)


def _messages(db: Any, sid: str) -> int:
    return _admin_one(db, "SELECT count(*) AS n FROM chat_message WHERE session_id = :s", s=sid).n


@pytest.fixture
def mid_run(monkeypatch, world, replay):  # noqa: F811
    """``mid_run.act`` runs after the stream opens and before the run ends.
    ``mid_run.memory`` holds each memory write of the run end."""
    from orchestrator import stream_relay

    state = types.SimpleNamespace(act=None, memory=[], record={})

    async def _run_detached(thread_id, gen, *, on_complete, record, **_k):
        yield {"type": "RUN_STARTED", "threadId": thread_id}
        state.record = record
        if state.act is not None:
            await state.act()
        await on_complete()
        yield {"type": "RUN_FINISHED", "threadId": thread_id}

    async def _memory(run_id, *_a, **_k):
        state.memory.append(run_id)
        return True

    monkeypatch.setattr(stream_relay, "run_detached", _run_detached)
    monkeypatch.setattr(_agent, "_extract_run_memory", _memory)
    # `world` stubs the new-chat step. These cases need the real one.
    monkeypatch.setattr(_agent, "_prepare_if_new_thread", _REAL_PREPARE)
    return state


def _whole_run(client, sid: str, uid: str) -> int:
    with client.stream("POST", "/agent/run/stream", json=_run_body(sid, uid, "Quote?")) as r:
        for _ in r.iter_lines():
            pass
        return r.status_code


# ── 1. The run end ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("fresh", [False, True], ids=["old chat", "first message"])
@pytest.mark.parametrize("how", ["delete", "erase"])
def test_a_chat_deleted_during_a_run_does_not_come_back(graph_as_app, mid_run, how, fresh):  # noqa: F811
    org, sid, uid = graph_as_app.org_a, _sid(), f"u-{uuid.uuid4().hex[:8]}"
    alice = _client(_user(_ALICE, org))
    if not fresh:
        _new_session(alice, sid)
    seen: list[bool] = []

    async def _act() -> None:
        seen.append(_chat(graph_as_app, sid) is not None)
        if how == "delete":
            await _delete(org, sid)
        else:
            _erase(graph_as_app, sid)

    mid_run.act = _act
    assert _whole_run(alice, sid, uid) == 200
    assert seen == [True], "the chat was there when the run started"
    assert _chat(graph_as_app, sid) is None, "the deleted chat came back"
    assert _messages(graph_as_app, sid) == 0
    assert mid_run.memory == [], "a deleted chat reached memory"
    trace = _admin_one(graph_as_app, "SELECT * FROM agent_run WHERE thread_id = :s", s=sid)
    assert trace is None or _WORDS not in str(tuple(trace))


def test_a_chat_that_stays_is_saved_as_before(graph_as_app, mid_run):  # noqa: F811
    """A NEW chat: no row, no browser save. The run makes it and saves it."""
    org, sid, uid = graph_as_app.org_a, _sid(), f"u-{uuid.uuid4().hex[:8]}"
    alice = _client(_user(_ALICE, org))
    assert _whole_run(alice, sid, uid) == 200
    assert _chat(graph_as_app, sid).user_id == _ALICE
    assert [m["content"] for m in alice.get(f"/chat/sessions/{sid}/messages").json()] == [
        "Quote?", _WORDS]
    assert len(mid_run.memory) == 1
    owner = _admin_one(graph_as_app, "SELECT role FROM chat_session_participant "
                       "WHERE session_id = :s AND subject = :m", s=sid, m=_ALICE)
    assert owner.role == "owner"


def test_the_restart_sweep_saves_nothing_into_a_deleted_chat(graph_as_app, mid_run):  # noqa: F811
    """The process died, and the sweep folds the run after the delete."""
    from gateway.chat_recovery import persist_interrupted

    org, sid = graph_as_app.org_a, _sid()
    alice = _client(_user(_ALICE, org))
    assert _whole_run(alice, sid, "u-" + uuid.uuid4().hex[:8]) == 200
    record = {**mid_run.record, "runId": "", "threadId": sid, "org": org, "actor": _ALICE}
    assert asyncio.run(persist_interrupted([record])) == 1, "a live chat is still saved"
    _erase(graph_as_app, sid)
    assert asyncio.run(persist_interrupted([record])) == 0
    assert _chat(graph_as_app, sid) is None


def test_the_mark_stops_the_fold_of_a_run_that_knew_no_row(graph_as_app, replay):  # noqa: F811
    """A record from before this change names no ``chatHadRow``."""
    from gateway.chat_fold import persist_final_assistant_message

    org, sid = graph_as_app.org_a, _sid()
    _new_session(_client(_user(_ALICE, org)), sid)

    async def go():
        await _delete(org, sid)
        return await persist_final_assistant_message(
            sid, f"m-{sid}", user_id=_ALICE, run_id="r", organization_id=org, holds_mail=False)

    assert asyncio.run(go()) is None
    assert _chat(graph_as_app, sid) is None


def test_a_late_mint_and_a_late_steer_bring_nothing_back(graph_as_app):  # noqa: F811
    from gateway.routes.agent import PromptToSave, _mint_run_row, _save_steered_prompt

    org, sid = graph_as_app.org_a, _sid()
    words = PromptToSave(message_id="u1", content="Quote?", timestamp_ms=1)
    _mint_run_row(sid, "m1", member=_ALICE, agent_name="orchestrator",
                  organization_id=org, prompt=words, make_chat=False)
    assert _save_steered_prompt(sid, words, member=_ALICE, agent_name="orchestrator",
                                organization_id=org, make_chat=False) is False
    assert _chat(graph_as_app, sid) is None


def test_the_sdk_session_id_makes_no_row(graph_as_app, monkeypatch):  # noqa: F811
    """``executor._store_session_id`` updates the row of the run. It made it."""
    from acb_graph import tenant_session
    from orchestrator import executor

    org, sid = graph_as_app.org_a, _sid()
    monkeypatch.setattr(executor, "_graph_session_opener",
                        lambda _t: lambda: tenant_session(org))

    async def go() -> None:
        executor._store_session_id(sid, "svc-1")
        await asyncio.get_running_loop().shutdown_default_executor()

    asyncio.run(go())
    assert _chat(graph_as_app, sid) is None
    _new_session(_client(_user(_ALICE, org)), sid)
    asyncio.run(go())
    assert _chat(graph_as_app, sid).service_session_id == "svc-1"


def test_a_whatsapp_reply_brings_no_deleted_thread_back(graph_as_app):  # noqa: F811
    from gateway.chat_deleted import ChatDeleted
    from gateway.routes.whatsapp_channel import bot_run

    org, sid = graph_as_app.org_a, _sid()
    with pytest.raises(ChatDeleted):
        asyncio.run(bot_run._write_session(
            org, _ALICE, sid, agent="orchestrator", preview="x", count=1, make=False))
    assert _chat(graph_as_app, sid) is None


# ── 2. Another tab, and a retry ─────────────────────────────────────────────

def test_another_tab_and_a_retry_get_the_sentence(graph_as_app, mid_run):  # noqa: F811
    org, sid = graph_as_app.org_a, _sid()
    alice = _client(_user(_ALICE, org))
    assert _whole_run(alice, sid, "u-" + uuid.uuid4().hex[:8]) == 200
    asyncio.run(_delete(org, sid))
    answers = {
        "retry": alice.post("/agent/run/stream", json=_run_body(sid, "u9", "Quote?")),
        "save": alice.post(f"/chat/sessions/{sid}/messages", json=_browser_rows("u9")),
        "list save": alice.post("/chat/sessions", json={"id": sid, "agent_name": "orchestrator"}),
        "poll": alice.get(f"/chat/sessions/{sid}/messages"),
    }
    for name, res in answers.items():
        assert res.status_code == 410, (name, res.text)
        assert res.json()["detail"] == {
            "error": "chat_deleted", "message": "This chat was deleted. Start a new chat."}
    assert _chat(graph_as_app, sid) is None
    assert _messages(graph_as_app, sid) == 0


def test_the_mark_stays_inside_the_company(graph_as_app, mid_run):  # noqa: F811
    org, sid = graph_as_app.org_a, _sid()
    _new_session(_client(_user(_ALICE, org)), sid)
    asyncio.run(_delete(org, sid))
    carol = _client(_user(_CAROL, graph_as_app.org_b))
    assert carol.post("/chat/sessions", json={"id": sid}).status_code == 200


def test_a_delete_that_fails_changes_nothing(graph_as_app, mid_run, monkeypatch):  # noqa: F811
    """The mark goes before the delete, so it can outlive a failed one. The
    chat still has its row, so every door works. So does a refused delete."""
    from fastapi import HTTPException
    from gateway.routes import workspace

    org, sid = graph_as_app.org_a, _sid()
    alice = _client(_user(_ALICE, org))
    _new_session(alice, sid)

    async def _no(*_a, **_k):
        raise workspace.ThreadPurgeFailed("x")

    with monkeypatch.context() as m:
        m.setattr(workspace, "purge_thread_files", _no)
        with pytest.raises(HTTPException) as err:
            asyncio.run(_delete(org, sid))
    assert err.value.status_code == 503
    with pytest.raises(HTTPException) as err:
        asyncio.run(_delete(org, sid, _BOB))
    assert err.value.status_code == 404
    assert _whole_run(alice, sid, "u-" + uuid.uuid4().hex[:8]) == 200
    assert alice.post("/chat/sessions", json={"id": sid, "title": "T"}).status_code == 200
    assert len(alice.get(f"/chat/sessions/{sid}/messages").json()) == 2


def test_a_list_save_that_meets_the_delete_makes_no_row(graph_as_app, monkeypatch):  # noqa: F811
    """The delete lands after the save read the row, and before its write."""
    from gateway.routes import chat

    org, sid = graph_as_app.org_a, _sid()
    alice = _client(_user(_ALICE, org))
    _new_session(alice, sid)

    def _is_new(_id, *, organization_id):
        _erase(graph_as_app, sid)
        return False

    monkeypatch.setattr(chat, "_session_is_new", _is_new)
    assert alice.post("/chat/sessions", json={"id": sid}).status_code == 410
    assert _chat(graph_as_app, sid) is None


# ── 3. The lock ─────────────────────────────────────────────────────────────

def test_a_delete_waits_for_a_write_that_holds_the_row(graph_as_app):  # noqa: F811
    """The check and the write are one step: no delete lands between them."""
    from acb_graph import tenant_session
    from gateway.chat_deleted import hold_row
    from sqlalchemy.exc import DBAPIError

    org, sid = graph_as_app.org_a, _sid()
    _new_session(_client(_user(_ALICE, org)), sid)
    with tenant_session(org) as s:
        hold_row(s, sid)
        with pytest.raises(DBAPIError, match="lock timeout"), tenant_session(org) as other:
            other.execute(text("SET LOCAL lock_timeout = '200ms'"))
            other.execute(text("DELETE FROM chat_session WHERE id = :s"), {"s": sid})
    assert _chat(graph_as_app, sid) is not None


def test_the_delete_stops_the_live_run(graph_as_app, monkeypatch):  # noqa: F811
    from orchestrator import stream_relay

    org, sid = graph_as_app.org_a, _sid()
    _new_session(_client(_user(_ALICE, org)), sid)
    stopped: list[tuple[str, str]] = []

    async def _active(_t, *, organization_id):
        return True

    async def _cancel(thread_id, *, organization_id):
        assert _chat(graph_as_app, sid) is None, "the stop comes after the delete"
        stopped.append((thread_id, organization_id))
        raise RuntimeError("a failed stop must not undo the delete")

    monkeypatch.setattr(stream_relay, "is_active", _active)
    monkeypatch.setattr(stream_relay, "cancel_run", _cancel)
    asyncio.run(_delete(org, sid))
    assert stopped == [(sid, org)]
