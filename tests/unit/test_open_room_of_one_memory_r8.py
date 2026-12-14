"""Task 6098, item 3: a room of one that other members can read takes the
memory scope of a shared room (R8).

``rooms.room_reads_as_shared`` decides the memory scope of the stream route
(``routes/agent.py``). It must be True for each room whose transcript another
member can read, and False only for the member's own private chat.

The rooms are real rows on the H3 rehearsal catalog, read through
``resolve_room_access`` as the app role (FORCE RLS). The memory store itself
is not in this test: the scope that the route hands to it is.

Mutations this suite catches (R7):

* ``room_reads_as_shared`` back to ``room.is_shared``: the org-visible and
  people-visible rooms of one read as not shared, and
  ``test_a_room_of_one_that_others_read_has_no_private_memory`` goes red.
* the route back to ``room.is_shared``:
  ``test_the_stream_route_keys_its_memory_scope_on_the_solo_rule`` goes red.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_open_room_of_one_memory_r8.py -v -rs
"""
from __future__ import annotations

from pathlib import Path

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
    """A chat of *owner* with *visibility*. Named *others* get member rows."""
    sid = _sid()
    with promoted.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_session (id, user_id, agent_name, visibility, "
            "organization_id) VALUES (:s, :u, 'orchestrator', :v, CAST(:o AS uuid))"),
            {"s": sid, "u": owner, "v": visibility, "o": org})
        rows = ((owner, "owner"), *((o, "member") for o in others)) if others else ()
        for subject, role in rows:
            c.execute(text(
                "INSERT INTO chat_session_participant (session_id, subject, role, "
                "organization_id) VALUES (:s, :p, :r, CAST(:o AS uuid))"),
                {"s": sid, "p": subject, "r": role, "o": org})
    return sid


def _scope(room, org: str):
    """The memory scope that the stream route builds for this room."""
    from acb_memory import resolve_clearance
    from gateway.rooms import room_reads_as_shared

    shared = room_reads_as_shared(room)
    return shared, resolve_clearance(
        actor=_ALICE, agent_name="orchestrator", thread_id=room.session_id,
        shared=shared, organization_id=org,
    )


@_DB_GATE
@pytest.mark.parametrize("visibility", ["org", "people"])
def test_a_room_of_one_that_others_read_has_no_private_memory(
        graph_as_app, monkeypatch, visibility):  # noqa: F811
    from gateway.rooms import resolve_room_access

    monkeypatch.setenv("ACB_GRAPH_TENANT_BIND", "true")
    a, b = graph_as_app.org_a, graph_as_app.org_b
    sid = _seed(graph_as_app, a, _ALICE, visibility)

    room = resolve_room_access(sid, _ALICE, organization_id=a)
    assert room.can_send and not room.is_shared  # one participant
    if visibility == "org":
        # The audience is real: Bob of the same org reads the transcript.
        assert resolve_room_access(sid, _BOB, organization_id=a).can_read
    # Carol of another org reads nothing.
    assert not resolve_room_access(sid, _CAROL, organization_id=b).can_read

    shared, clearance = _scope(room, a)
    assert shared is True
    assert _ALICE not in clearance.read
    assert clearance.write == f"room:{sid}"


@_DB_GATE
def test_the_members_own_private_chat_keeps_its_memory(graph_as_app, monkeypatch):  # noqa: F811
    from gateway.rooms import resolve_room_access

    monkeypatch.setenv("ACB_GRAPH_TENANT_BIND", "true")
    a = graph_as_app.org_a
    sid = _seed(graph_as_app, a, _ALICE, "private")
    room = resolve_room_access(sid, _ALICE, organization_id=a)
    assert not resolve_room_access(sid, _BOB, organization_id=a).can_read

    shared, clearance = _scope(room, a)
    assert shared is False
    assert _ALICE in clearance.read
    assert clearance.write == _ALICE


@_DB_GATE
def test_a_named_room_stays_shared(graph_as_app, monkeypatch):  # noqa: F811
    from gateway.rooms import resolve_room_access

    monkeypatch.setenv("ACB_GRAPH_TENANT_BIND", "true")
    a = graph_as_app.org_a
    sid = _seed(graph_as_app, a, _ALICE, "private", others=(_BOB,))
    room = resolve_room_access(sid, _ALICE, organization_id=a)

    shared, clearance = _scope(room, a)
    assert shared is True and _ALICE not in clearance.read


def test_a_chat_with_no_row_is_the_members_own() -> None:
    """``None`` is the member's own ephemeral chat. No database."""
    from gateway.rooms import room_reads_as_shared

    assert room_reads_as_shared(None) is False


def test_the_stream_route_keys_its_memory_scope_on_the_solo_rule() -> None:
    """Source fence. No database."""
    src = _ROUTE.read_text(encoding="utf-8")
    assert "_room_is_shared = room_reads_as_shared(room)" in src
    assert "_room_is_shared = room is not None and room.is_shared" not in src
