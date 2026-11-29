"""R8: who is in a chat, from the chat, end to end (PAR-11 part b, task 4013).

Spec: ``project-docs/specs/chat_parity.md`` §6.4, "PAR-11 part b". Module:
``packages/acb_skills/acb_skills/chat_room_tools.py``. The hermetic half is
``test_chat_room_tools.py``. This file reuses the world of
``test_chat_pin_r8.py``: Alice, Bob and Dana in org A, Carol in org B, on a
real Postgres, as the NON-privileged role of the phase-4 rehearsal.

The tools send their requests through an ASGI transport to the REAL routes of
``gateway/routes/rooms.py`` and the REAL chat list of ``gateway/routes/chat.py``.
An override of ``get_current_user`` checks the internal bearer, takes
``X-User-Email`` as sent, and reads the org of that address from ``app_user``.
The room events go to Redis in production, and a no-op takes them here. The
run is the frame of a pack call of the main chat (``tool_packs.owner_scope``),
as the hermetic half proves through the real pack builder.

What this proves:

a. A share names Bob from the directory. After it, Bob reads the chat, and
   Dana of the same org and Carol of org B read nothing. The rows of the chat
   are Alice and Bob alone.
b. With ``since_join`` set first, Bob reads none of the older turns, and
   Alice reads them all. With ``full``, Bob reads them all.
c. An address of org B, and an address that no member holds, get no request
   to the share route and no row: the directory of org A does not list them.

Mutations, each red here: send the address as typed and not from the
directory (case c), and drop the ``history_visibility`` write (case b).
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Annotated, Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("httpx")

import httpx
from fastapi import Header  # at module level: FastAPI reads the string annotations here
from sqlalchemy import text

from tests.unit.test_chat_pin_r8 import (  # noqa: F401 (fixtures)
    _ALICE,
    _BOB,
    _CAROL,
    _DANA,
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

TOKEN = "internal-token-par11b-r8"
THIS = "par11b-r8-this-chat"
_GHOST = "nobody.here@co11.test"


@pytest.fixture
def tool(db, monkeypatch):  # noqa: F811 (a fixture)
    """The tools, wired to the real routes through an ASGI transport. The card
    approves. Yields the world with the list of the requests that the routes
    received."""
    from acb_auth import get_current_user
    from acb_common import get_settings
    from acb_skills import ask_tools
    from acb_skills import chat_pin_tools as cpt
    from fastapi import FastAPI
    from gateway.routes import rooms as room_routes
    from gateway.routes.chat import list_sessions

    seen: list[tuple[str, str]] = []

    def identity(
        x_user_email: Annotated[str | None, Header(alias="X-User-Email")] = None,
        authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    ):
        if authorization != f"Bearer {TOKEN}" or not x_user_email:
            return _user("", None)
        with db.admin_engine.connect() as c:
            org = c.execute(text(
                "SELECT organization_id::text FROM app_user WHERE lower(email) = lower(:e)"),
                {"e": x_user_email}).scalar()
        return _user(x_user_email, org)

    async def _no_event(*_a: Any, **_k: Any) -> None:
        return None

    async def _no_presence(*_a: Any, **_k: Any) -> list[Any]:
        return []

    monkeypatch.setattr(room_routes, "publish_room_event", _no_event)
    monkeypatch.setattr(room_routes, "read_presence", _no_presence)
    app = FastAPI()

    @app.middleware("http")
    async def _record(request, call_next):
        seen.append((request.method, request.url.path))
        return await call_next(request)

    app.get("/chat/sessions")(list_sessions)
    app.get("/chat/sessions/{session_id}/room")(room_routes.get_room)
    app.patch("/chat/sessions/{session_id}/room")(room_routes.patch_room)
    app.post("/chat/sessions/{session_id}/participants")(room_routes.add_participant)
    app.get("/chat/directory")(room_routes.directory)
    app.dependency_overrides[get_current_user] = identity
    monkeypatch.setattr(cpt, "_transport", lambda: httpx.ASGITransport(app=app))
    monkeypatch.setattr(get_settings(), "gateway_internal_token", TOKEN, raising=False)

    async def _approve(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", _approve)
    db.seen = seen
    return db


@contextlib.contextmanager
def _pack_call(member: str, org: str) -> Iterator[None]:
    """The frame of a pack call of the owner in *member*'s own solo chat."""
    from acb_common import bind_run_context, run_context_scope
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills import tool_packs as tp
    from acb_skills.memory_tools import _bind_memory_user_id, _unbind_memory_user_id
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
    from orchestrator.executor import _bind_solo_room, _release_solo_room

    tenant = bind_tenant(org)
    try:
        with run_context_scope(), artifact_context_scope():
            bind_run_context(run_id="r-par11b-r8", user=member, member_verified=True)
            bind_artifact_context(session_id=THIS, agent_name="orchestrator", member=member,
                                  run_id="r-par11b-r8", batch_thread=False, no_egress=False,
                                  **{tp.PACK_RUN_KEY: "rk-par11b-r8"})
            binding = _bind_memory_user_id(member)
            token = _bind_solo_room(True)
            try:
                with tp.owner_scope("org-admin", False):
                    yield
            finally:
                _release_solo_room(token)
                _unbind_memory_user_id(binding)
    finally:
        release_tenant(tenant)


def _turns(ns, sid: str, org: str) -> None:
    """Two older turns of Alice, seeded as the superuser."""
    with ns.admin_engine.begin() as c:
        for i, words in enumerate(("The old plan", "The old budget")):
            c.execute(text(
                "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
                "author_kind, author_email, organization_id) "
                "VALUES (:id, :s, 'user', :c, :t, 'human', :a, CAST(:o AS uuid))"),
                {"id": f"{sid}-m{i}", "s": sid, "c": words, "t": 1_000 + i, "a": _ALICE,
                 "o": org})


def _subjects(ns, sid: str) -> list[tuple[str, str]]:
    with ns.admin_engine.connect() as c:
        return sorted((r.subject, r.role) for r in c.execute(text(
            "SELECT subject, role FROM chat_session_participant WHERE session_id = :s"),
            {"s": sid}))


def _read(sid: str, who: str, org: str) -> tuple[bool, list[str]]:
    """What *who* may read of the chat, through the real room rule and the
    real history read (``_get_messages``), as the app role."""
    from gateway.rooms import resolve_room_access
    from gateway.routes.chat import _get_messages

    room = resolve_room_access(sid, who, organization_id=org)
    if not room.can_read:
        return False, []
    rows = _get_messages(sid, who, room=room, organization_id=org)
    return True, [r.get("content") for r in rows]


# ── a and b. A share reaches the named person only ──────────────────────────


async def test_a_and_b_a_since_join_share_reaches_bob_alone_and_hides_the_old_turns(
    tool,
) -> None:
    from acb_skills.chat_room_tools import set_chat_history, share_chat

    sid = _chat(tool, org=tool.org_a, owner=_ALICE)
    _turns(tool, sid, tool.org_a)
    with _pack_call(_ALICE, tool.org_a):
        set_out = await set_chat_history(chat_id=sid, history="since_join")
        share_out = await share_chat(chat_id=sid, person=_BOB, role="member")
    assert set_out["ok"] is True, set_out
    assert share_out["ok"] is True, share_out
    assert _subjects(tool, sid) == sorted([(_ALICE, "owner"), (_BOB, "member")])
    bob_reads, bob_turns = _read(sid, _BOB, tool.org_a)
    assert bob_reads is True and bob_turns == [], bob_turns
    alice_reads, alice_turns = _read(sid, _ALICE, tool.org_a)
    assert alice_reads is True and alice_turns == ["The old plan", "The old budget"]
    assert _read(sid, _DANA, tool.org_a) == (False, [])
    assert _read(sid, _CAROL, tool.org_b) == (False, [])
    posts = [p for m, p in tool.seen if m == "POST"]
    assert posts == [f"/chat/sessions/{sid}/participants"]


async def test_b_a_full_share_lets_the_person_read_the_old_turns(tool) -> None:
    """Non-vacuity of case b: with the default ``full``, Bob reads it all, and
    Dana, whom nobody named, reads nothing."""
    from acb_skills.chat_room_tools import share_chat

    sid = _chat(tool, org=tool.org_a, owner=_ALICE)
    _turns(tool, sid, tool.org_a)
    with _pack_call(_ALICE, tool.org_a):
        out = await share_chat(chat_id=sid, person=_BOB, role="viewer")
    assert out["ok"] is True, out
    assert _subjects(tool, sid) == sorted([(_ALICE, "owner"), (_BOB, "viewer")])
    assert _read(sid, _BOB, tool.org_a) == (True, ["The old plan", "The old budget"])
    assert _read(sid, _DANA, tool.org_a) == (False, [])


# ── c. An address that the directory of org A does not list ─────────────────


@pytest.mark.parametrize("person", [_CAROL, _GHOST])
async def test_c_an_address_outside_the_directory_gets_no_share(tool, person: str) -> None:
    from acb_skills.chat_room_tools import _NOT_IN_DIRECTORY, share_chat

    sid = _chat(tool, org=tool.org_a, owner=_ALICE)
    _turns(tool, sid, tool.org_a)
    with _pack_call(_ALICE, tool.org_a):
        out = await share_chat(chat_id=sid, person=person)
    assert out == {"ok": False, "error": _NOT_IN_DIRECTORY}
    assert _subjects(tool, sid) == [(_ALICE, "owner")]
    assert ("GET", "/chat/directory") in tool.seen
    assert not [p for m, p in tool.seen if m == "POST"]
