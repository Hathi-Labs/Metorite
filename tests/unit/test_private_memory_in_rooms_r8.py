"""Task 6173: the private memory of a member and a chat that others read (R8).

Four paths kept or read a member's own memory with no room check:

1. the save that the chat sends when its panel closes
   (``routes/memory.py::add_memories``);
2. ``POST /copilot/chat``, which also ran in a chat of another member;
3. the stored native session (``native_session_store.load_turn``);
4. ``POST /agent/run`` and ``/agent/run/async`` (task 6876).

The chats are real rows on the H3 rehearsal catalog, read as the app role
under FORCE RLS. The memory store is a fake, and the tests hold what reaches it.

Mutations this suite catches (R7):

* the ``_own_chat_only`` check out of ``add_memories``: the shared chats save;
* the author read out of ``_own_chat_only``: a chat that was shared and is
  private again saves the words of the other member;
* the author read out of ``_extract_run_memory``: the run end keeps them too;
* ``assert_can_run_agent_in_session`` out of ``copilot_chat``: a member with
  no grant runs the assistant;
* ``state.visibility`` out of the call in ``begin_turn``: an open chat of one
  loads its stored session;
* ``_guard_run_thread`` out of ``copilot_chat``: Bob runs in Alice's chat;
* ``not _shared_room`` out of ``copilot_chat``: a room gets private memory;
* the visibility out of ``solo_thread``: an open chat of one loads a session;
* ``_bind_room_memory`` out of a batch route, or ``in_room`` out of
  ``executor._bind_run_identity``: ``save_memory`` of a run in a shared chat
  writes to the private memory of the caller.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_private_memory_in_rooms_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import contextvars
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_chat_pin_r8 import (  # noqa: F401 (fixtures)
    _ALICE,
    _BOB,
    _CAROL,
    _app_dsn,
    _chat,
    _user,
    db,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


def _say(ns, sid: str, author: str | None, words: str = "Remember this.") -> None:
    """A member message in the chat."""
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
            "author_email, organization_id) SELECT :i, id, 'user', :w, 1000, :a, "
            "organization_id FROM chat_session WHERE id = :s"),
            {"i": f"m-{uuid.uuid4().hex[:8]}", "s": sid, "w": words, "a": author})


# ── 1. The save on close ────────────────────────────────────────────────────


class _Mem0:
    def __init__(self) -> None:
        self.scopes: list[str] = []

    async def add(self, scope: str, _messages: Any, agent_id: str = "") -> None:
        self.scopes.append(scope)


@pytest.fixture
def mem0(monkeypatch) -> _Mem0:
    from gateway.routes import memory

    client = _Mem0()
    monkeypatch.setattr(memory, "_get_mem0", lambda: client)
    return client


async def _close(ns, sid: str, *, scope: str = _ALICE, member: str = _ALICE) -> dict:
    from gateway.routes import memory

    out = await memory.add_memories(
        scope,
        memory.AddRequest(messages=[{"role": "user", "content": "Remember this."}],
                          thread_id=sid),
        user=_user(member, ns.org_a))
    for _ in range(5):  # the save runs in a task of its own
        await asyncio.sleep(0)
    return out


_SKIPPED = {"status": "skipped", "reason": "shared_room"}


async def test_a_members_own_chat_still_saves(db, mem0) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        _say(db, sid, None)  # an old row with no author
        _say(db, sid, _ALICE.upper())
        assert (await _close(db, sid))["status"] == "queued"
        assert mem0.scopes == [_ALICE]


@pytest.mark.parametrize(("members", "visibility"), [
    ((_BOB,), "people"), ((_BOB,), "private"), ((), "org"), ((), "people"),
    (("group:eng",), "private"),
])
async def test_a_chat_that_others_read_saves_nothing(
        db, mem0, members, visibility) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE, members=members, visibility=visibility)
        assert await _close(db, sid) == _SKIPPED
        assert mem0.scopes == []


async def test_a_chat_that_was_shared_keeps_the_words_of_the_other_out(
        db, mem0) -> None:  # noqa: F811
    """Bob wrote, then left. The chat is Alice's alone again."""
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        _say(db, sid, _BOB)
        assert await _close(db, sid) == _SKIPPED
        assert mem0.scopes == []


async def test_an_old_row_with_no_author_is_of_the_creator(db, mem0) -> None:  # noqa: F811
    """Bob made the chat and left it. Alice is its one participant now."""
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        _say(db, sid, None)
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE chat_session SET user_id = :u WHERE id = :s"),
                      {"u": _BOB, "s": sid})
        assert await _close(db, sid) == _SKIPPED
        assert mem0.scopes == []


async def test_a_member_saves_nothing_of_the_chat_of_another(db, mem0) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_BOB)
        assert await _close(db, sid) == _SKIPPED
        assert mem0.scopes == []


async def test_the_room_keeps_its_own_memory(db, mem0) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE, members=(_BOB,), visibility="people")
        assert (await _close(db, sid, scope=f"room:{sid}"))["status"] == "queued"
        assert mem0.scopes == [f"room:{sid}"]


async def test_a_fault_of_the_check_saves_nothing(db, mem0, monkeypatch) -> None:  # noqa: F811
    from gateway import rooms

    def broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("no database")

    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        monkeypatch.setattr(rooms, "resolve_room_access", broken)
        assert await _close(db, sid) == _SKIPPED


@pytest.mark.parametrize(("author", "scope", "kept"), [
    (_ALICE, _ALICE, True), (_BOB, _ALICE, False), (_BOB, "room:", True),
])
async def test_the_run_end_keeps_the_words_of_the_member_only(
        db, monkeypatch, author, scope, kept) -> None:  # noqa: F811
    import acb_memory
    from gateway.routes import agent as routes_agent

    saved: list[str] = []

    async def add(user_id: str, _conv: Any, **_k: Any) -> None:
        saved.append(user_id)

    monkeypatch.setattr(acb_memory, "add_memories_background", add)
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        _say(db, sid, author)
        scope = f"room:{sid}" if scope == "room:" else scope
        done = await routes_agent._extract_run_memory(
            f"run-{sid}", scope, [{"role": "user", "content": "Bob likes tea."}], "And I?",
            {"content": "Noted."}, agent_name="orchestrator", thread_id=sid,
            member=_ALICE, holds_mail=False, organization_id=db.org_a)
    assert done is kept and saved == ([scope] if kept else [])


# ── 2. POST /copilot/chat ───────────────────────────────────────────────────


class _Stop(Exception):
    """The door went on to the run."""


@pytest.fixture
def copilot(db, monkeypatch):  # noqa: F811
    """The real handler. It stops after the memory step, before the run."""
    pytest.importorskip("agent_framework_ag_ui")
    import gateway.main as main
    import orchestrator._tool_injection as injection
    import orchestrator.agents as agents
    from acb_skills import memory_tools
    from agent_framework_ag_ui import AGUIRequest

    seen = SimpleNamespace(read=[], bound=[])

    async def enrich(_agent: Any, user_id: str, _q: str, **_k: Any) -> str:
        seen.read.append(user_id)
        return ""

    def stop(_agent: Any) -> None:
        raise _Stop

    monkeypatch.setattr(agents, "build_orchestrator_agent",
                        lambda **_k: SimpleNamespace(default_options={}))
    monkeypatch.setattr(agents, "enrich_instructions_with_memory", enrich)
    monkeypatch.setattr(injection, "withhold_store_writes", stop)
    monkeypatch.setattr(memory_tools, "_set_memory_user_id", seen.bound.append)
    (door,) = [r for r in main.app.routes if getattr(r, "path", "") == "/copilot/chat"]

    async def call(sid: str, member: str, org: str) -> None:
        body = AGUIRequest.model_validate(
            {"messages": [{"role": "user", "content": "What do you know?"}], "thread_id": sid})
        await door.endpoint(body, BackgroundTasks(), user=_user(member, org))

    seen.call = call
    return seen


@pytest.fixture(autouse=True)
def _runs_the_assistant(monkeypatch):
    """The members of this catalog hold no role. The agent grant is not the
    subject here, and ``test_session_authority.py`` tests it."""
    import acb_auth

    async def allowed(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(acb_auth, "assert_can_run_agent_in_session", allowed)


async def test_the_copilot_door_refuses_the_chat_of_another_member(
        db, copilot) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        for member, org in ((_BOB, db.org_a), (_CAROL, db.org_b)):
            with pytest.raises(HTTPException) as refused:
                await copilot.call(sid, member, org)
            assert refused.value.status_code == 403
        open_chat = _chat(db, org=db.org_a, owner=_ALICE, visibility="org")
        with pytest.raises(HTTPException):  # a reader may not send
            await copilot.call(open_chat, _BOB, db.org_a)
        assert copilot.read == [] and copilot.bound == []


async def test_the_copilot_door_asks_for_the_agent_grant(
        db, copilot, monkeypatch) -> None:  # noqa: F811
    import acb_auth

    async def denied(*_a: Any, **_k: Any) -> None:
        raise HTTPException(status_code=403, detail="no grant")

    monkeypatch.setattr(acb_auth, "assert_can_run_agent_in_session", denied)
    async with tenant_engine_scope(_app_dsn(db)):
        with pytest.raises(HTTPException):
            await copilot.call(_chat(db, org=db.org_a, owner=_ALICE), _ALICE, db.org_a)
    assert copilot.read == [] and copilot.bound == []


async def test_the_copilot_door_reads_private_memory_in_the_members_own_chat_only(
        db, copilot) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        own = _chat(db, org=db.org_a, owner=_ALICE)
        with pytest.raises(_Stop):
            await copilot.call(own, _ALICE, db.org_a)
        assert copilot.read == [_ALICE] and copilot.bound == [_ALICE]

        copilot.read.clear()
        copilot.bound.clear()
        rooms = [_chat(db, org=db.org_a, owner=_ALICE, members=(_BOB,), visibility="people"),
                 _chat(db, org=db.org_a, owner=_ALICE, visibility="org")]
        for sid in rooms:
            with pytest.raises(_Stop):
                await copilot.call(sid, _ALICE, db.org_a)
        assert copilot.read == []
        assert copilot.bound == [f"room:{sid}" for sid in rooms]


# ── 3. The stored native session ────────────────────────────────────────────


@pytest.mark.parametrize(("visibility", "members", "alone"), [
    ("private", (), True), ("org", (), False), ("people", (), False),
    ("private", (_BOB,), False),
])
async def test_a_stored_session_loads_only_in_a_private_chat_of_one(
        db, visibility, members, alone) -> None:  # noqa: F811
    from orchestrator import native_session_store as store
    from orchestrator.native_session_store import read_state, solo_thread

    sid = _chat(db, org=db.org_a, owner=_ALICE, members=members, visibility=visibility)
    state = read_state(db.org_a, sid, "orchestrator")
    assert state.chat_exists and state.visibility == visibility
    assert solo_thread(
        state.participants, state.session_user, _ALICE, state.visibility) is alone
    turn = await store.begin_turn(
        organization_id=db.org_a, thread_id=sid, agent_name="orchestrator", instance="",
        current_message="And now?", browser_history=None, token_budget=50_000, actor=_ALICE)
    assert (turn is not None) is alone


# ── 4. POST /agent/run and /agent/run/async ─────────────────────────────────


@pytest.mark.parametrize("name", ["run_agent_sync", "run_agent_async"])
async def test_a_plain_run_in_a_room_writes_no_message_and_is_never_solo(
        db, monkeypatch, name) -> None:  # noqa: F811
    """The answer goes to the caller only. The run gets no ``solo_room``, so
    ``run_is_solo`` is False in it and the memory tools refuse a private read
    (``test_open_room_of_one_memory_r8.py``, task 6098)."""
    from gateway.routes import agent as routes_agent
    from orchestrator import executor

    ran: list[dict[str, Any]] = []

    async def run_agent(_agent: str, _payload: Any, **kw: Any) -> dict[str, Any]:
        ran.append(kw)
        return {"result": "Alice's private plan."}

    monkeypatch.setattr(executor, "run_agent", run_agent)
    monkeypatch.setattr(routes_agent, "assert_can_run_agent_in_session",
                        _runs, raising=False)
    monkeypatch.setattr(routes_agent, "_refuse_if_another_run_is_active", _runs)
    background = BackgroundTasks()
    extra = (background,) if name == "run_agent_async" else ()
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE, members=(_BOB,), visibility="people")
        request = routes_agent.AgentRunRequest(
            agent="orchestrator", payload={"message": "Plan"}, thread_id=sid)
        await getattr(routes_agent, name)(request, *extra, user=_user(_ALICE, db.org_a))
        await background()
        with pytest.raises(HTTPException):  # Carol's org never runs in it
            await getattr(routes_agent, name)(request, *extra, user=_user(_CAROL, db.org_b))
    assert len(ran) == 1 and "solo_room" not in ran[0]
    with db.admin_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM chat_message WHERE session_id = :s"),
                         {"s": sid}).scalar() == 0


async def _runs(*_a: Any, **_k: Any) -> None:
    return None


# ── 5. The two batch routes (task 6876) ─────────────────────────────────────


@pytest.fixture
def batch(monkeypatch):
    """The real routes, the real identity step of the executor and the real tool."""
    import acb_memory
    import orchestrator.executor as executor
    from acb_skills import memory_tools
    from gateway.routes import agent

    seen = SimpleNamespace(saved=[], payloads=[])

    async def keep(scope: str, _messages: Any, **_k: Any) -> None:
        seen.saved.append(scope)

    async def run_agent(name: str, payload: dict, **_k: Any) -> dict:
        seen.payloads.append(dict(payload))
        binding = executor._bind_run_identity(payload, name)
        try:
            return {"result": await memory_tools.save_memory("Asha likes tea.")}
        finally:
            memory_tools._unbind_memory_user_id(binding)

    async def no_run(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(acb_memory, "add_memories_background", keep)
    monkeypatch.setattr(memory_tools, "_mem0_on", lambda: True)
    monkeypatch.setattr(executor, "run_agent", run_agent)
    monkeypatch.setattr(agent, "_refuse_if_another_run_is_active", no_run)
    # The module may hold the real grant check from an earlier import.
    monkeypatch.setattr(agent, "assert_can_run_agent_in_session", no_run)

    async def call(path: str, sid: str | None, org: str) -> list[str]:
        seen.saved.clear()
        req = agent.AgentRunRequest(
            agent="orchestrator", thread_id=sid,
            payload={"message": "Hi", "user_email": _ALICE, "user_id": _ALICE})
        if path == "sync":
            out = await agent.run_agent_sync(req, user=_user(_ALICE, org))
            assert out.result == "Memory saved.", out
        else:
            jobs = BackgroundTasks()
            await agent.run_agent_async(req, jobs, user=_user(_ALICE, org))
            # The job runs in a context of its own, as after a sent answer.
            await asyncio.create_task(jobs(), context=contextvars.Context())
        return list(seen.saved)

    seen.call = call
    return seen


@pytest.mark.parametrize("path", ["sync", "async"])
async def test_a_batch_run_in_a_shared_chat_saves_to_the_room(
        db, batch, path) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        for members, visibility in (((_BOB,), "private"), ((), "org")):
            sid = _chat(db, org=db.org_a, owner=_ALICE, members=members,
                        visibility=visibility)
            assert await batch.call(path, sid, db.org_a) == [f"room:{sid}"]
            # The claim stays: it is the key of the folder of a personal agent.
            assert batch.payloads[-1]["user_email"] == _ALICE


@pytest.mark.parametrize("path", ["sync", "async"])
async def test_a_batch_run_in_the_members_own_chat_saves_to_the_member(
        db, batch, path) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        own = _chat(db, org=db.org_a, owner=_ALICE)
        for sid in (own, None):
            assert await batch.call(path, sid, db.org_a) == [_ALICE]
