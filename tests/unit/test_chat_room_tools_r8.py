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
_ERIN = "erin.par11b@co11.test"  # org A, an owner that Share added
_GROUP = "par11b-ops"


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
    app.delete("/chat/sessions/{session_id}/participants/{subject}")(
        room_routes.remove_participant)
    app.get("/chat/directory")(room_routes.directory)
    app.dependency_overrides[get_current_user] = identity
    monkeypatch.setattr(cpt, "_transport", lambda: httpx.ASGITransport(app=app))
    monkeypatch.setattr(get_settings(), "gateway_internal_token", TOKEN, raising=False)

    cards: list[str] = []

    async def _approve(_title: str, detail: str = "", *_a: Any, **_k: Any) -> bool:
        cards.append(detail)
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", _approve)
    db.seen = seen
    db.cards = cards
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, 'Erin', 'employee', 'active', CAST(:o AS uuid)) "
            "ON CONFLICT DO NOTHING"), {"e": _ERIN, "o": db.org_a})
        dana = c.execute(text("SELECT id FROM app_user WHERE email = :e"),
                         {"e": _DANA}).scalar_one()
        bob = c.execute(text("SELECT id FROM app_user WHERE email = :e"),
                        {"e": _BOB}).scalar_one()
        gid = c.execute(text(
            "INSERT INTO org_group (organization_id, slug, display_name) "
            "VALUES (CAST(:o AS uuid), :s, 'Ops R8') RETURNING id"),
            {"o": db.org_a, "s": _GROUP}).scalar_one()
        c.execute(text(
            "INSERT INTO org_group_member (group_id, user_id, organization_id) "
            "VALUES (:g, :u, CAST(:o AS uuid))"), {"g": gid, "u": dana, "o": db.org_a})
        # Round 3: Bob is in the group too, so a group row can still hold him.
        c.execute(text(
            "INSERT INTO org_group_member (group_id, user_id, organization_id) "
            "VALUES (:g, :u, CAST(:o AS uuid))"), {"g": gid, "u": bob, "o": db.org_a})
    try:
        yield db
    finally:
        with db.admin_engine.begin() as c:
            c.execute(text("DELETE FROM org_group WHERE slug = :s"), {"s": _GROUP})
            c.execute(text("DELETE FROM app_user WHERE email = :e"), {"e": _ERIN})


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
                                  chat_marked=False,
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


@pytest.mark.parametrize(("typed", "names"), [
    ("Ana Diaz", ("Ana Diaz", "Ana Díaz")), ("Mia O'Brien", ("Mia O'Brien", "Mia O\u2019Brien")),
    ("Mia O\u2019Brien", ("Mia O'Brien", "Mia O\u2019Brien")),
])
async def test_c_two_people_with_near_names_get_no_share(tool, typed: str, names) -> None:
    """Task 7548, with the search of the real route. The address of one still works."""
    from acb_skills.chat_room_tools import _MANY, share_chat

    people = [f"near{i}.par11b@co11.test" for i in range(2)]
    add = text("INSERT INTO app_user (email, display_name, role, status, organization_id) "
               "VALUES (:e, :n, 'employee', 'active', CAST(:o AS uuid))")
    with tool.admin_engine.begin() as c:
        for email, name in zip(people, names, strict=True):
            c.execute(add, {"e": email, "n": name, "o": tool.org_a})
    try:
        sid = _chat(tool, org=tool.org_a, owner=_ALICE)
        _turns(tool, sid, tool.org_a)
        with _pack_call(_ALICE, tool.org_a):
            out = await share_chat(chat_id=sid, person=typed)
            assert out == {"ok": False, "error": _MANY}
            assert _subjects(tool, sid) == [(_ALICE, "owner")] and tool.cards == []
            out = await share_chat(chat_id=sid, person=people[1])
        assert out["ok"] is True, out
        assert _subjects(tool, sid) == sorted([(_ALICE, "owner"), (people[1], "member")])
    finally:
        with tool.admin_engine.begin() as c:
            c.execute(text("DELETE FROM app_user WHERE email = ANY(:e)"), {"e": people})


# ── d to g. Round 2: the cards say what the room rule does ──────────────────


def _row(ns, sid: str, subject: str, role: str, *, shared: bool) -> None:
    """A row as the share route writes it (``shared``, with a join mark of
    now), or as the creator's own row and the backfills write it (no mark)."""
    import time

    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_session_participant (session_id, subject, role, added_by, "
            "join_message_ts, organization_id) VALUES (:s, :subject, :r, :by, :ts, "
            "CAST(:o AS uuid))"),
            {"s": sid, "subject": subject, "r": role, "by": _ALICE if shared else None,
             "ts": int(time.time() * 1000) if shared else None, "o": ns.org_a})


def _can_send(sid: str, who: str, org: str) -> bool:
    from gateway.rooms import resolve_room_access

    return resolve_room_access(sid, who, organization_id=org).can_send


OLD = ["The old plan", "The old budget"]


async def test_d_the_since_join_card_is_what_each_person_then_reads(tool) -> None:
    """Bob (shared by the tool) and Erin (an OWNER that Share added) read
    nothing older. Alice (the creator's row) and Dana (through a group row)
    read it all. The card names each of them so."""
    from acb_skills.chat_room_tools import set_chat_history, share_chat

    sid = _chat(tool, org=tool.org_a, owner=_ALICE)
    _turns(tool, sid, tool.org_a)
    _row(tool, sid, _ERIN, "owner", shared=True)
    _row(tool, sid, f"group:{_GROUP}", "viewer", shared=True)
    with _pack_call(_ALICE, tool.org_a):
        assert (await share_chat(chat_id=sid, person=_BOB))["ok"] is True
        out = await set_chat_history(chat_id=sid, history="since_join")
    assert out["ok"] is True, out
    card = tool.cards[-1]
    assert card == (
        'In "Pin me", these people then read only the messages from when Share added '
        f"them: {_ERIN} (Erin), {_BOB} (bob co11.test). These people still read the whole "
        f"chat: you ({_ALICE}). A person who reads through the group group:{_GROUP} "
        "(Ops R8), and whom no row names, still reads the whole chat. A person whom Share "
        "adds later reads only from then on.")
    assert _read(sid, _BOB, tool.org_a) == (True, [])
    assert _read(sid, _ERIN, tool.org_a) == (True, [])
    assert _read(sid, _ALICE, tool.org_a) == (True, OLD)
    assert _read(sid, _DANA, tool.org_a) == (True, OLD)


async def test_e_an_org_visible_chat_card_says_the_organization_reads_it_all(tool) -> None:
    from acb_skills.chat_room_tools import set_chat_history, share_chat

    sid = _chat(tool, org=tool.org_a, owner=_ALICE, visibility="org")
    _turns(tool, sid, tool.org_a)
    with _pack_call(_ALICE, tool.org_a):
        assert (await share_chat(chat_id=sid, person=_BOB))["ok"] is True
        assert (await set_chat_history(chat_id=sid, history="since_join"))["ok"] is True
    assert ("A member of the organization whom no row names still reads the whole chat."
            in tool.cards[-1])
    assert _read(sid, _DANA, tool.org_a) == (True, OLD)
    assert _read(sid, _BOB, tool.org_a) == (True, [])


@pytest.mark.parametrize(("org_row", "tail", "reads", "sends"), [
    (None, " They can no longer open it, read it or send in it.", False, False),
    ("viewer", " But the row of the whole organization stays, so they can still open it "
     "and read it. They can no longer send in it.", True, False),
    ("member", " But the row of the whole organization stays, so they can still open it, "
     "read it and send in it.", True, True),
])
async def test_f_the_remove_card_is_what_the_person_keeps(
    tool, org_row: str | None, tail: str, reads: bool, sends: bool,
) -> None:
    from acb_skills.chat_room_tools import remove_from_chat, share_chat

    sid = _chat(tool, org=tool.org_a, owner=_ALICE)
    _turns(tool, sid, tool.org_a)
    if org_row:
        _row(tool, sid, "org", org_row, shared=True)
    with _pack_call(_ALICE, tool.org_a):
        assert (await share_chat(chat_id=sid, person=_BOB))["ok"] is True
        out = await remove_from_chat(chat_id=sid, person=_BOB)
    assert out["ok"] is True, out
    assert tool.cards[-1].endswith(tail), tool.cards[-1]
    assert _read(sid, _BOB, tool.org_a)[0] is reads
    assert _can_send(sid, _BOB, tool.org_a) is sends


async def test_g_a_mixed_case_address_and_a_marked_target_add_nobody(tool) -> None:
    from acb_skills import egress
    from acb_skills.chat_room_tools import _MIXED_CASE, _TARGET_MARKED, share_chat

    sid = _chat(tool, org=tool.org_a, owner=_ALICE)
    _turns(tool, sid, tool.org_a)
    with _pack_call(_ALICE, tool.org_a):
        mixed = await share_chat(chat_id=sid, person=_DANA)
        assert await egress.mark_untrusted_answer({"session_id": sid, "member": _ALICE})
        marked = await share_chat(chat_id=sid, person=_BOB)
    assert mixed == {"ok": False, "error": _MIXED_CASE}
    assert marked == {"ok": False, "error": _TARGET_MARKED}
    assert _subjects(tool, sid) == [(_ALICE, "owner")]
    assert not [p for m, p in tool.seen if m == "POST"]


# ── h. Round 3: every path that stays, for read and for send ────────────────

_GROUP_WORDS = f"the group group:{_GROUP} (Ops R8)"


@pytest.mark.parametrize("leave", [False, True])
@pytest.mark.parametrize(("org_row", "visibility", "source"), [
    ("viewer", "people", "the row of the whole organization stays"),
    (None, "org", "the chat is open to the whole organization"),
])
async def test_h_a_group_member_row_keeps_send_and_the_card_says_so(
    tool, org_row: str | None, visibility: str, source: str, leave: bool,
) -> None:
    """Bob goes, by a remove or by his own leave. The org path keeps read
    only, and a group row with the role member keeps send for its members.
    So the card never says that Bob cannot send. After the change, Bob (in
    the group) reads and sends, and Erin (in the org, not in the group) reads
    and does not send."""
    from acb_skills.chat_room_tools import remove_from_chat, share_chat

    sid = _chat(tool, org=tool.org_a, owner=_ALICE, visibility=visibility)
    _turns(tool, sid, tool.org_a)
    if org_row:
        _row(tool, sid, "org", org_row, shared=True)
    _row(tool, sid, f"group:{_GROUP}", "member", shared=True)
    with _pack_call(_ALICE, tool.org_a):
        assert (await share_chat(chat_id=sid, person=_BOB, role="viewer"))["ok"] is True
    if leave:
        with _pack_call(_BOB, tool.org_a):
            out = await remove_from_chat(chat_id=sid, person="me")
        tail = (f" But {source}, so you can still open it and read it. You can send in it "
                f"only if {_GROUP_WORDS} holds you.")
    else:
        with _pack_call(_ALICE, tool.org_a):
            out = await remove_from_chat(chat_id=sid, person=_BOB)
        tail = (f" But {source}, so they can still open it and read it. They can send in "
                f"it only if {_GROUP_WORDS} holds them.")
    assert out["ok"] is True, out
    assert tool.cards[-1].endswith(tail), tool.cards[-1]
    assert "can no longer send" not in tool.cards[-1]
    assert (_read(sid, _BOB, tool.org_a)[0], _can_send(sid, _BOB, tool.org_a)) == (True, True)
    assert (_read(sid, _ERIN, tool.org_a)[0],
            _can_send(sid, _ERIN, tool.org_a)) == (True, False)


async def test_h_a_long_history_card_counts_and_stays_true(tool) -> None:
    """Twelve people whom Share added (as the route writes them). The card
    names the first ones and counts the rest, and each of them reads nothing
    older afterwards."""
    from acb_skills.chat_room_tools import CARD_DETAIL_MAX, set_chat_history

    sid = _chat(tool, org=tool.org_a, owner=_ALICE)
    _turns(tool, sid, tool.org_a)
    many = [f"many{i:02d}.par11b@co11.test" for i in range(12)]
    with tool.admin_engine.begin() as c:
        for email in many:
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) "
                "ON CONFLICT DO NOTHING"), {"e": email, "o": tool.org_a})
    try:
        for email in many:
            _row(tool, sid, email, "member", shared=True)
        with _pack_call(_ALICE, tool.org_a):
            out = await set_chat_history(chat_id=sid, history="since_join")
        assert out["ok"] is True, out
        card = tool.cards[-1]
        assert len(card) <= CARD_DETAIL_MAX
        named = [e for e in many if e in card]
        assert 0 < len(named) < len(many)
        assert f" and {len(many) - len(named)} more people." in card, card
        assert f"These people still read the whole chat: you ({_ALICE})." in card
        for email in many:
            assert _read(sid, email, tool.org_a) == (True, [])
        assert _read(sid, _ALICE, tool.org_a) == (True, OLD)
    finally:
        with tool.admin_engine.begin() as c:
            c.execute(text("DELETE FROM app_user WHERE email LIKE 'many%.par11b@co11.test'"))
