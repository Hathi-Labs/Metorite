"""Task 6098, item 2: a chat that the whole company cannot read writes no
episode into the company knowledge graph (R8).

The knowledge graph of an organization is one group, and every member's run
can search it (``recall_timeline``, the memory block). So the run end of the
stream route (``routes/agent.py`` ``_extract_run_memory``) writes the
member's message there only when the chat has the visibility ``org``
(``rooms.room_is_org_readable``).

The rooms are real rows on the H3 rehearsal catalog, read through
``resolve_room_access`` as the app role (FORCE RLS). The graph write
(``acb_memory.add_episode``) and the Mem0 write stand in, and record.

Mutations this suite catches (R7):

* the ``org_readable`` check in ``_extract_run_memory`` removed: the private
  chat and the named room write an episode, and
  ``test_only_a_chat_that_the_company_reads_feeds_the_graph`` goes red.
* ``room_is_org_readable`` True for each room: the same test goes red.
* the route passes no ``org_readable``:
  ``test_the_stream_route_passes_the_audience_of_the_chat`` goes red.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_chat_episode_audience_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_chat_write_under_rls import (  # noqa: F401
    _ALICE,
    _BOB,
    _CAROL,
    _sid,
    graph_as_app,
    members,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROUTE = (Path(__file__).resolve().parents[2] / "apps" / "services" / "gateway"
          / "gateway" / "routes" / "agent.py")


def _seed(promoted, org: str, owner: str, visibility: str,  # noqa: F811
          others: tuple[str, ...] = ()) -> str:
    """A chat of *owner* with *visibility*, its owner row, and a member row
    for each of *others*."""
    sid = _sid()
    with promoted.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_session (id, user_id, agent_name, visibility, "
            "organization_id) VALUES (:s, :u, 'orchestrator', :v, CAST(:o AS uuid))"),
            {"s": sid, "u": owner, "v": visibility, "o": org})
        for subject, role in ((owner, "owner"), *((o, "member") for o in others)):
            c.execute(text(
                "INSERT INTO chat_session_participant (session_id, subject, role, "
                "organization_id) VALUES (:s, :p, :r, CAST(:o AS uuid))"),
                {"s": sid, "p": subject, "r": role, "o": org})
    return sid


@pytest.fixture
def stores(monkeypatch) -> dict[str, list[Any]]:
    """The two memory writes record. No forward, no mail, no sandbox."""
    import acb_memory
    from gateway.routes.whatsapp_channel import bot_run
    from orchestrator import executor

    seen: dict[str, list[Any]] = {"episodes": [], "mem0": []}

    async def episode(**kw: Any) -> None:
        seen["episodes"].append(kw)

    async def mem0(*a: Any, **kw: Any) -> None:
        seen["mem0"].append(a)

    async def no_forward(*_a: Any) -> bool:
        return False

    monkeypatch.setattr(acb_memory, "add_episode", episode)
    monkeypatch.setattr(acb_memory, "add_memories_background", mem0)
    monkeypatch.setattr(bot_run, "forward_blocks_memory", no_forward)
    monkeypatch.setattr(executor, "run_was_no_egress", lambda _rid: False)

    # Task 6173: the author read needs a database. Its test is
    # ``test_private_memory_in_rooms_r8.py``.
    async def own_words(*_a: Any) -> bool:
        return False

    monkeypatch.setattr("gateway.routes.memory.other_member_wrote", own_words)
    return seen


def _run_end(sid: str, org: str, room: Any) -> None:
    """The run end of the stream route for a turn of Alice in *room*."""
    from gateway.rooms import room_is_org_readable
    from gateway.routes import agent as routes_agent

    asyncio.run(routes_agent._extract_run_memory(
        "run-6098", _ALICE, [], f"plan for {sid}", {"content": "Noted."},
        agent_name="orchestrator", thread_id=sid, member=_ALICE,
        holds_mail=False, organization_id=org,
        org_readable=room_is_org_readable(room),
    ))


@_DB_GATE
def test_only_a_chat_that_the_company_reads_feeds_the_graph(
        graph_as_app, monkeypatch, stores):  # noqa: F811
    from gateway.rooms import resolve_room_access

    monkeypatch.setenv("ACB_GRAPH_TENANT_BIND", "true")
    a, b = graph_as_app.org_a, graph_as_app.org_b
    own = _seed(graph_as_app, a, _ALICE, "private")
    named = _seed(graph_as_app, a, _ALICE, "private", others=(_BOB,))
    company = _seed(graph_as_app, a, _ALICE, "org")

    # The audiences are real: Bob reads the company chat and the named room,
    # not Alice's own chat. Carol of another org reads none of them.
    assert not resolve_room_access(own, _BOB, organization_id=a).can_read
    assert resolve_room_access(named, _BOB, organization_id=a).can_read
    assert resolve_room_access(company, _BOB, organization_id=a).can_read
    for sid in (own, named, company):
        assert not resolve_room_access(sid, _CAROL, organization_id=b).can_read

    for sid in (own, named, company):
        _run_end(sid, a, resolve_room_access(sid, _ALICE, organization_id=a))

    written = [e["content"] for e in stores["episodes"]]
    assert written == [f"plan for {company}"]
    # Mem0 is a store of its own, and this change leaves it alone.
    assert len(stores["mem0"]) == 3


def test_a_chat_with_no_row_feeds_no_graph(stores) -> None:
    """The member's own ephemeral chat (no room) writes no episode."""
    _run_end("t6098-none", "00000000-0000-0000-0000-000000000000", None)
    assert stores["episodes"] == []


def test_the_stream_route_passes_the_audience_of_the_chat() -> None:
    """Source fence. No database."""
    src = _ROUTE.read_text(encoding="utf-8")
    call = src[src.index("await _extract_run_memory("):][:500]
    assert "org_readable=room_is_org_readable(room)," in call
