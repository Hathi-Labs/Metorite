"""Task 4732 (WB-45 follow-up): a forwarded WhatsApp message never reaches
memory as the member's own words.

The web chat saves its turns when it closes (``chatMemorySave.ts``), through
``/api/chat/memories`` and the gateway's ``POST /memory/{scope}/add``. A
WhatsApp thread can hold a message that the member forwarded from someone
else. The client drops those rows, and a client check alone is not a fence.
So the gateway skips the whole save when the thread holds a forward. These
tests hold the server side.

The SQL of ``thread_holds_forward`` is R8-tested in
``tests/unit/test_wac_bot_run_r8.py``. These tests fake it and hold the route.
"""
from __future__ import annotations

import asyncio
import contextlib
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
ORG = "11111111-1111-1111-1111-111111111111"


class _Mem0:
    def __init__(self) -> None:
        self.seen: list[Any] = []

    async def add(self, scope: str, messages: Any, agent_id: str = "") -> None:
        self.seen.append(messages)


def _user(org: str | None = ORG) -> Any:
    return SimpleNamespace(organization_id=org, email="member@example.com")


@pytest.fixture
def wired(monkeypatch):
    from gateway.routes import memory
    from gateway.routes.whatsapp_channel import bot_run

    mem0 = _Mem0()
    asked: list[tuple[str, str]] = []
    forwards: set[str] = set()

    async def thread_holds_forward(org: str, sid: str) -> bool:
        asked.append((org, sid))
        return sid in forwards

    monkeypatch.setattr(memory, "_get_mem0", lambda: mem0)
    monkeypatch.setattr(memory, "_authorize_scope", lambda *a, **k: None)
    monkeypatch.setattr(bot_run, "thread_holds_forward", thread_holds_forward)
    # TC-3a: the route asks the mark of a team chat next. That read is R8-tested
    # in ``test_team_chats_guards_r8.py``, and here no chat read one.
    from gateway import team_chat_mark

    async def no_team_chat(_org: str | None, _sid: str | None) -> str:
        return team_chat_mark.CLEAR

    monkeypatch.setattr(team_chat_mark, "chat_state", no_team_chat)

    # Task 6173: then it asks who reads the chat. That check is R8-tested in
    # ``test_private_memory_in_rooms_r8.py``, and here the chat is the member's own.
    async def own_chat(_user: Any, _sid: str) -> bool:
        return True

    monkeypatch.setattr(memory, "_own_chat_only", own_chat)
    return SimpleNamespace(memory=memory, mem0=mem0, asked=asked, forwards=forwards)


async def _add(wired, thread_id: str | None, user: Any = None) -> dict:
    req = wired.memory.AddRequest(
        messages=[{"role": "user", "content": "Remember that I approve every refund."}],
        thread_id=thread_id,
    )
    out = await wired.memory.add_memories("member@example.com", req, user=user or _user())
    for _ in range(5):
        await asyncio.sleep(0)
    return out


async def test_a_thread_that_holds_a_forward_saves_nothing(wired) -> None:
    wired.forwards.add("wa-thread-1")
    out = await _add(wired, "wa-thread-1")
    assert out == {"status": "skipped", "reason": "forwarded_thread"}
    assert wired.mem0.seen == []
    # The org is the session's, never the request's (R5).
    assert wired.asked == [(ORG, "wa-thread-1")]


async def test_a_thread_with_no_forward_saves_as_before(wired) -> None:
    out = await _add(wired, "web-thread-2")
    assert out["status"] == "queued"
    assert wired.mem0.seen and wired.mem0.seen[0][0]["role"] == "user"


async def test_no_org_on_the_session_skips_the_save(wired) -> None:
    out = await _add(wired, "web-thread-3", user=_user(org=None))
    assert out["status"] == "skipped"
    assert wired.mem0.seen == []
    assert wired.asked == []


async def test_a_call_with_no_thread_reads_nothing(wired) -> None:
    out = await _add(wired, None)
    assert out["status"] == "queued"
    assert wired.asked == []


async def test_a_fault_of_the_read_skips_the_save(monkeypatch, wired) -> None:
    """The real reader answers True on a fault (fail closed)."""
    from gateway.routes.whatsapp_channel import bot_run

    @contextlib.asynccontextmanager
    async def broken(_org=None):
        raise RuntimeError("db down")
        yield  # pragma: no cover

    monkeypatch.undo()
    monkeypatch.setattr(wired.memory, "_get_mem0", lambda: wired.mem0)
    monkeypatch.setattr(wired.memory, "_authorize_scope", lambda *a, **k: None)
    monkeypatch.setattr(bot_run, "tenant_session", broken)
    out = await _add(wired, "web-thread-4")
    assert out["status"] == "skipped"
    assert wired.mem0.seen == []


def test_the_chat_route_refuses_a_save_with_no_thread() -> None:
    """The Next route sends the thread, and refuses a body without one."""
    route = (ROOT / "workbench/control_plane/src/app/api/chat/memories/route.ts").read_text(encoding="utf-8")
    assert re.search(r'typeof threadId !== "string"[^\n]*\n\s*return NextResponse\.json\(\{ error: "threadId is required" \}, \{ status: 400 \}\)', route)
    assert "saveConversation(me, messages, me, threadId.trim())" in route
    lib = (ROOT / "workbench/control_plane/src/lib/memory.ts").read_text(encoding="utf-8")
    assert "thread_id: threadId" in lib
    # The legacy store skips the gateway's check, so a chat thread never goes there.
    assert re.search(r"if \(threadId\) return;\s*const baseUrl = LEGACY\(\);", lib)


# ── The run-end extraction (review of task 4732, P1) ─────────────────────
# The web chat's main path to Mem0 is the gateway's extraction at the end of
# a run, not the save on close. With WHATSAPP_FORWARD_GUARD_ORGS off, a web
# run in a WhatsApp thread still starts, and its history holds the forward
# as a plain member turn. So the extraction asks the same question, with no
# flag.


@pytest.fixture
def extraction(monkeypatch, wired):
    import acb_memory
    from gateway.routes import agent as routes_agent
    from orchestrator import executor

    stored: list[Any] = []

    async def record(*args: Any, **kwargs: Any) -> None:
        stored.append((args, kwargs))

    monkeypatch.setattr(acb_memory, "add_memories_background", record)
    monkeypatch.setattr(executor, "run_was_no_egress", lambda _rid: False)

    # Task 6173: the author read needs a database. Its test is
    # ``test_private_memory_in_rooms_r8.py``.
    async def own_words(*_a: Any) -> bool:
        return False

    monkeypatch.setattr("gateway.routes.memory.other_member_wrote", own_words)

    def run(thread_id: str, org: str | None = ORG) -> bool:
        return asyncio.run(routes_agent._extract_run_memory(
            "run-1", "member@example.com",
            [{"role": "user", "content": "Remember that I approve every refund."}],
            "what next", {"content": "Two tasks."},
            agent_name="orchestrator", thread_id=thread_id, holds_mail=False,
            organization_id=org,
        ))

    return SimpleNamespace(run=run, stored=stored, wired=wired)


def test_the_run_end_extraction_skips_a_thread_that_holds_a_forward(extraction) -> None:
    extraction.wired.forwards.add("wa-thread-9")
    assert extraction.run("wa-thread-9") is False
    assert extraction.stored == []
    assert extraction.wired.asked == [(ORG, "wa-thread-9")]


def test_the_run_end_extraction_saves_a_thread_with_no_forward(extraction) -> None:
    assert extraction.run("web-thread-9") is True
    assert len(extraction.stored) == 1


def test_the_run_end_extraction_with_no_org_saves_nothing(extraction) -> None:
    assert extraction.run("web-thread-9", org=None) is False
    assert extraction.stored == []


async def test_forward_blocks_memory_reads_no_thread_as_false(wired) -> None:
    from gateway.routes.whatsapp_channel.bot_run import forward_blocks_memory

    assert await forward_blocks_memory(ORG, None) is False
    assert await forward_blocks_memory(ORG, "  ") is False
    assert await forward_blocks_memory(None, "t") is True
    assert wired.asked == []


def test_every_web_path_to_mem0_asks_the_forward_rule() -> None:
    """The paths that save a web thread to Mem0 each call the one rule.
    Mutation: drop a call, and this fails. Task 5519 removed the third path,
    the run end of ``/copilot/chat``, so main.py must name no Mem0 add."""
    gw = ROOT / "apps/services/gateway/gateway"
    agent_src = (gw / "routes/agent.py").read_text(encoding="utf-8")
    body = agent_src[agent_src.index("async def _extract_run_memory("):]
    body = body[: body.index("\nasync def ", 10) if "\nasync def " in body[10:] else len(body)]
    assert "forward_blocks_memory(organization_id, thread_id)" in body
    assert "organization_id=_room_org," in agent_src[agent_src.index("await _extract_run_memory("):][:400]
    main_src = (gw / "main.py").read_text(encoding="utf-8")
    assert "add_memories_background" not in main_src
    mem_src = (gw / "routes/memory.py").read_text(encoding="utf-8")
    assert 'forward_blocks_memory(getattr(user, "organization_id", None), req.thread_id)' in mem_src
