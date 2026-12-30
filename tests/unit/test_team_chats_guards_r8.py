"""R8: a chat that read a team chat is never shared or saved (TC-3a, task 6044).

Spec: ``project-docs/specs/team_chats.md`` §6.1 and §7.3, D-TCH-8 and D271.
Module: ``gateway/team_chat_mark.py``, with the seam
``acb_skills.egress.mark_team_chat_read``. Migration:
``infra/postgres/<n>_chat_session_team_chat_read_at.sql``, found by its content.
The hermetic half is ``test_team_chats_guards.py``.

It runs on a real Postgres as the NON-privileged role of the phase-4
rehearsal, with two organizations: Alice, Bob and Dana in org A, Carol in
org B (the world of ``test_chat_pin_r8.py``). What it proves:

1. the save on close writes nothing from a chat that read a team chat, also
   when the read of that fact fails, and when the chat is gone. A chat that
   read mail saves as before. When Redis lost the mark, the column still holds
   the memory, the run trace and the search of past chats;
2. each door of a share refuses with a 409 and writes nothing: a person, a
   group, the whole org, and the visibility. A chat that read mail is shared
   as before, and the other person reads it;
3. a share and a mark at the same time: the one that comes first wins, and the
   other one refuses, in both orders;
4. a room, an open chat, a chat of another member and a chat of another org
   take no mark, and each answer says why. A Redis fault takes the column back,
   so a chat that read nothing is still shared;
5. ``query_history`` gives no row of a chat that read a team chat to another
   chat, which can be shared. It gives them to that chat itself;
6. the owner still deletes the chat;
7. with the org out of ``TEAM_CHATS_ORGS``, a run reads no column. A chat that
   was marked before stays closed for a share, for the save on close, for the
   search and for ``query_history``;
8. such a chat moves no file to ``agent-data/`` (FILES-3c, task 6785).

Mutations, each red here (R7): drop ``refuse_share`` from a door (2); drop the
check from ``routes/memory.py``, or read no row as clear there (1); drop the
predicate from ``chat_search`` (1); drop ``_LOCK_SQL`` from ``mark_chat`` (3) or
make ``refuse_share`` a plain read (3); drop ``SOLO_ROOM_SQL`` or the member from
``_WHO_SQL`` (4); run ``before_commit`` after the commit (4); drop the predicate
from ``history_tools``, or its ``:here`` (5); lock with ``FOR UPDATE`` (the insert
of a message then waits); drop ``_refuse_team_chat_promote`` from the promote, or
ask it before the bytes are read (8).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import threading
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import HTTPException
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

_ROOT = Path(__file__).resolve().parents[2]
_COLUMN = "ADD COLUMN IF NOT EXISTS team_chat_read_at TIMESTAMPTZ;"
_SAYS = ("This chat used a team chat, so it can't be shared. "
         "Start a new chat to share something else.")


# ── Helpers ─────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _no_room_events(monkeypatch):
    """The room events go to Redis in production. Nothing here reads one."""
    from gateway.routes import rooms

    async def _no_event(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(rooms, "publish_room_event", _no_event)


@pytest.fixture(autouse=True)
def _the_real_column(monkeypatch):
    """``tests/conftest.py`` gives each test no team chat. Here the read is real,
    and ``TEAM_CHATS_ORGS`` holds each org."""
    from acb_common import get_settings
    from acb_skills import egress

    from tests.unit._egress_mark_store import REAL_TEAM_CHAT_STATE

    monkeypatch.setattr(egress, "team_chat_state", REAL_TEAM_CHAT_STATE)
    monkeypatch.setattr(get_settings(), "team_chats_orgs", "*", raising=False)
    egress._TEAM_CHAT_CLEAR.clear()


@contextlib.contextmanager
def _run_of(member: str, org: str, sid: str):
    """The frame of a chat run of *member* in *sid*."""
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    token = bind_tenant(org)
    try:
        with artifact_context_scope():
            bind_artifact_context(session_id=sid, member=member, agent_name="orchestrator")
            yield
    finally:
        release_tenant(token)


async def _read_team_chat(ns, sid: str, *, member: str = _ALICE, org: str | None = None) -> str:
    """The seam that a tool calls before it gives a message, and its answer."""
    from acb_skills import egress

    with _run_of(member, org or ns.org_a, sid):
        return (await egress.mark_team_chat_read()).value


async def _read_mail(ns, sid: str) -> None:
    """The chat reads mail: the mark of today, in Redis."""
    from acb_skills import egress

    with _run_of(_ALICE, ns.org_a, sid):
        assert await egress.mark_untrusted_answer()
        assert await egress.session_is_known_marked()


def _used(ns, sid: str) -> None:
    """The chat read a team chat, as the column says it."""
    with ns.admin_engine.begin() as c:
        c.execute(text("UPDATE chat_session SET team_chat_read_at = now() WHERE id = :s"),
                  {"s": sid})


def _state(ns, sid: str) -> tuple[bool, str, list[str]]:
    """Read a team chat or not, the visibility, and the people of the chat."""
    with ns.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT team_chat_read_at IS NOT NULL AS used, visibility FROM chat_session "
            "WHERE id = :s"), {"s": sid}).one()
        people = c.execute(text(
            "SELECT subject FROM chat_session_participant WHERE session_id = :s "
            "ORDER BY subject"), {"s": sid}).scalars().all()
    return row.used, row.visibility, list(people)


def _say(ns, sid: str, words: str) -> None:
    """An answer of Mira in the chat."""
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
            "organization_id) SELECT :i, id, 'assistant', :w, 1000, organization_id "
            "FROM chat_session WHERE id = :s"),
            {"i": f"m-{uuid.uuid4().hex[:8]}", "s": sid, "w": words})


async def _share(ns, sid: str, subject: str = _BOB, *, by: str = _ALICE,
                 org: str | None = None) -> dict:
    """The route of the Share dialog."""
    from gateway.routes import rooms

    return await rooms.add_participant(
        sid, rooms.ParticipantRequest(subject=subject), user=_user(by, org or ns.org_a))


async def _open(ns, sid: str, **patch: str) -> dict:
    """The route of the settings of a chat."""
    from gateway.routes import rooms

    return await rooms.patch_room(sid, rooms.RoomPatch(**patch), user=_user(_ALICE, ns.org_a))


async def _refused(call: Any) -> None:
    with pytest.raises(HTTPException) as caught:
        await call
    assert (caught.value.status_code, caught.value.detail) == (409, _SAYS)


class _Mem0:
    def __init__(self) -> None:
        self.seen: list[Any] = []

    async def add(self, _scope: str, messages: Any, agent_id: str = "") -> None:
        self.seen.append(messages)


@pytest.fixture
def mem0(monkeypatch) -> _Mem0:
    from gateway.routes import memory

    client = _Mem0()
    monkeypatch.setattr(memory, "_get_mem0", lambda: client)
    return client


async def _close(ns, sid: str, *, member: str = _ALICE, org: str | None = None) -> dict:
    """The save that the chat sends when its panel closes."""
    from gateway.routes import memory

    out = await memory.add_memories(
        member,
        memory.AddRequest(messages=[{"role": "assistant", "content": "The group said: later."}],
                          thread_id=sid),
        user=_user(member, org or ns.org_a))
    for _ in range(5):  # the save runs in a task of its own
        await asyncio.sleep(0)
    return out


# ── The column ──────────────────────────────────────────────────────────────


def test_the_column_is_expand_only_and_the_file_runs_twice(db) -> None:  # noqa: F811
    hits = [p for p in sorted((_ROOT / "infra" / "postgres").glob("[0-9]*.sql"))
            if _COLUMN in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    sql = hits[0].read_text(encoding="utf-8")
    auto = db.admin_engine.execution_options(isolation_level="AUTOCOMMIT")
    with auto.connect() as c, c.connection.dbapi_connection.cursor() as cur:
        cur.execute(sql)
    with db.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name = 'chat_session' AND column_name = 'team_chat_read_at'")).one()
    assert tuple(row) == ("timestamp with time zone", "YES", None)


# ── 1. The save on close ────────────────────────────────────────────────────


async def test_1_a_team_chat_saves_nothing_on_close(db, mem0) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        assert (await _close(db, sid))["status"] == "queued"
        assert len(mem0.seen) == 1
        assert await _read_team_chat(db, sid) == "ok"
        assert await _close(db, sid) == {"status": "skipped", "reason": "team_chat"}
        assert len(mem0.seen) == 1
        # Another chat of the same member saves as before.
        assert (await _close(db, _chat(db, org=db.org_a, owner=_ALICE)))["status"] == "queued"


async def test_1_the_column_alone_holds_the_save(db, mem0) -> None:  # noqa: F811
    """A restart of Redis loses each mark. The column stays."""
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        _used(db, sid)
        assert (await _close(db, sid)).get("reason") == "team_chat"
    assert mem0.seen == []


async def test_1_a_fault_of_the_read_saves_nothing(db, mem0, monkeypatch) -> None:  # noqa: F811
    from gateway import team_chat_mark

    @contextlib.asynccontextmanager
    async def _broken(_org: str | None = None):
        raise RuntimeError("no database")
        yield  # pragma: no cover

    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        monkeypatch.setattr(team_chat_mark, "tenant_session", _broken)
        assert await _close(db, sid) == {"status": "skipped", "reason": "not_checked"}
    assert mem0.seen == []


async def test_1_a_chat_that_is_gone_saves_nothing(db, mem0) -> None:  # noqa: F811
    """The member deletes the chat in another tab. This tab still holds the
    messages, and it sends them when it closes."""
    from gateway.routes import chat

    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        assert await _read_team_chat(db, sid) == "ok"
        assert chat._delete_session(sid, _ALICE, organization_id=db.org_a)
        assert await _close(db, sid) == {"status": "skipped", "reason": "chat_gone"}
    assert mem0.seen == []


async def test_1_the_column_holds_a_run_when_redis_lost_the_mark(db, mem0) -> None:  # noqa: F811
    """The run end: the memory, and the run trace that an executive reads at
    ``/debug/runs/{id}``."""
    from acb_skills import egress
    from gateway import chat_fold
    from gateway.run_trace import build_run_trace_row

    from tests.unit._egress_mark_store import clear_marks

    async with tenant_engine_scope(_app_dsn(db)):
        sid, other = (_chat(db, org=db.org_a, owner=_ALICE) for _ in range(2))
        _used(db, sid)
        for chat, holds in ((sid, True), (other, False)):
            clear_marks()
            held = await chat_fold._run_holds_mail("orchestrator", chat, _ALICE, db.org_a)
            assert held is holds
            row = build_run_trace_row(
                run_id="r", thread_id=chat, agent_name="orchestrator", user_id=_ALICE,
                model=None, flagged=True, holds_mail=held, events=[],
                folded={"content": "The group said: later."})
            assert (row["trace"] is None) is holds
        with _run_of(_ALICE, db.org_a, other):
            assert await egress.run_holds_mail("orchestrator") is False


async def test_1_a_thanks_sends_no_history_to_memory(db, monkeypatch) -> None:  # noqa: F811
    """The run end sends the WHOLE history of the chat to Mem0. A later turn
    that reads nothing must not send the messages of an earlier one."""
    import acb_memory
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes import agent as routes_agent
    from orchestrator import executor

    from tests.unit._egress_mark_store import clear_marks

    stored: list[Any] = []

    async def _add(*_a: Any, **_k: Any) -> None:
        stored.append(_a)

    monkeypatch.setattr(acb_memory, "add_memories_background", _add)
    monkeypatch.setattr(acb_memory, "add_episode", _add)
    monkeypatch.setattr(executor, "run_was_no_egress", lambda _rid: False)

    async def _end(sid: str) -> bool:
        clear_marks()  # Redis lost the mark
        token = bind_tenant(db.org_a)
        try:
            return await routes_agent._extract_run_memory(
                "run-1", _ALICE, [{"role": "assistant", "content": "The group said: later."}],
                "thanks", {"content": "Any time."}, agent_name="orchestrator",
                thread_id=sid, member=_ALICE, organization_id=db.org_a,
                # Task 6098: a chat that the company reads, so the graph
                # episode goes too.
                org_readable=True)
        finally:
            release_tenant(token)

    async with tenant_engine_scope(_app_dsn(db)):
        sid, other = (_chat(db, org=db.org_a, owner=_ALICE) for _ in range(2))
        _used(db, sid)
        assert await _end(sid) is False and stored == []
        assert await _end(other) is True and len(stored) == 2


async def test_1_the_search_of_past_chats_reads_the_column(db, monkeypatch) -> None:  # noqa: F811
    """Redis lost the mark, so only the column says it."""
    from acb_skills import egress
    from gateway.chat_search import search_own_chats

    async def _no_marks(_sessions: Any) -> frozenset[str]:
        return frozenset()

    monkeypatch.setattr(egress, "marked_sessions", _no_marks)
    sid = _chat(db, org=db.org_a, owner=_ALICE)
    here = _chat(db, org=db.org_a, owner=_ALICE)
    word = f"quokka{uuid.uuid4().hex[:6]}"
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE chat_session SET title = :t WHERE id = :s"),
                  {"t": f"The {word} plan", "s": sid})

    async def _found() -> list[str]:
        hits = await search_own_chats(_user(_ALICE, db.org_a), word, 5, current=here)
        return [h.session_id for h in hits]

    async with tenant_engine_scope(_app_dsn(db)):
        assert await _found() == [sid]
        _used(db, sid)
        assert await _found() == []


async def test_1_a_chat_that_read_mail_saves_as_before(db, mem0) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        await _read_mail(db, sid)
        assert (await _close(db, sid))["status"] == "queued"
    assert len(mem0.seen) == 1


async def test_1_the_mark_of_org_a_says_nothing_in_org_b(db, mem0) -> None:  # noqa: F811
    """Carol names a chat of org A. The read binds HER org, so it finds no row,
    and she gets the answer of an id that no chat holds."""
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        _used(db, sid)
        out = await _close(db, sid, member=_CAROL, org=db.org_b)
        assert out == await _close(db, f"co11-{uuid.uuid4().hex[:12]}",
                                   member=_CAROL, org=db.org_b)
    assert out == {"status": "skipped", "reason": "chat_gone"}


# ── 2. The share ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("subject", [_BOB, "group:co11-sales", "org"])
async def test_2_a_team_chat_is_not_shared(db, subject: str) -> None:  # noqa: F811
    sid = _chat(db, org=db.org_a, owner=_ALICE)
    async with tenant_engine_scope(_app_dsn(db)):
        assert await _read_team_chat(db, sid) == "ok"
        await _refused(_share(db, sid, subject))
        # A second try gives the same answer, and no row stays from the first.
        await _refused(_share(db, sid, subject))
    assert _state(db, sid) == (True, "private", [_ALICE])


@pytest.mark.parametrize("visibility", ["people", "org"])
async def test_2_a_team_chat_is_not_opened(db, visibility: str) -> None:  # noqa: F811
    from gateway.routes import rooms

    sid = _chat(db, org=db.org_a, owner=_ALICE)
    _used(db, sid)
    async with tenant_engine_scope(_app_dsn(db)):
        await _refused(_open(db, sid, visibility=visibility))
        await _refused(_open(db, sid, visibility=visibility, floor_mode="driver"))
        # The second write of a share asks too.
        with pytest.raises(HTTPException) as caught:
            rooms._set_visibility(sid, visibility, db.org_a)
        assert caught.value.status_code == 409
        # What opens nothing works as before.
        assert (await _open(db, sid, floor_mode="driver"))["ok"] is True
        assert (await _open(db, sid, history_visibility="since_join"))["ok"] is True
        assert (await _open(db, sid, visibility="private"))["ok"] is True
    assert _state(db, sid) == (True, "private", [_ALICE])


def test_2_the_dialog_reads_the_sentence(db) -> None:  # noqa: F811
    """The wire: ``lib/rooms.ts`` throws the ``detail`` of the body, and
    ``ShareSheet.tsx`` shows it."""
    from acb_auth import get_current_user
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import rooms

    sid = _chat(db, org=db.org_a, owner=_ALICE)
    _used(db, sid)
    app = FastAPI()
    app.post("/chat/sessions/{session_id}/participants")(rooms.add_participant)
    app.dependency_overrides[get_current_user] = lambda: _user(_ALICE, db.org_a)
    res = TestClient(app).post(f"/chat/sessions/{sid}/participants",
                               json={"subject": _BOB, "role": "member"})
    assert (res.status_code, res.json()) == (409, {"detail": _SAYS})


async def test_2_a_chat_that_read_mail_is_shared_as_before(db) -> None:  # noqa: F811
    """Item 4. Bob then reads the chat, as he does today."""
    from gateway.rooms import resolve_room_access

    shared = _chat(db, org=db.org_a, owner=_ALICE)
    opened = _chat(db, org=db.org_a, owner=_ALICE)
    async with tenant_engine_scope(_app_dsn(db)):
        for sid in (shared, opened):
            await _read_mail(db, sid)
        assert (await _share(db, shared))["ok"] is True
        assert (await _open(db, opened, visibility="org"))["ok"] is True
    assert _state(db, shared) == (False, "people", [_ALICE, _BOB])
    assert _state(db, opened) == (False, "org", [_ALICE])
    for sid in (shared, opened):
        assert resolve_room_access(sid, _BOB, organization_id=db.org_a).can_read is True


async def test_2_the_share_asks_no_redis(db, monkeypatch) -> None:  # noqa: F811
    """Redis is down. A chat that read a team chat still refuses, and each
    other chat is shared as before (item 4)."""
    from acb_skills import egress

    team, plain = (_chat(db, org=db.org_a, owner=_ALICE) for _ in range(2))
    _used(db, team)

    def _down() -> Any:
        raise ConnectionError("no Redis")

    monkeypatch.setattr(egress, "get_tenant_redis", _down)
    async with tenant_engine_scope(_app_dsn(db)):
        await _refused(_share(db, team))
        assert (await _share(db, plain))["ok"] is True
    assert _state(db, plain)[2] == [_ALICE, _BOB]


async def test_2_a_chat_with_no_row_of_its_people(db) -> None:  # noqa: F811
    """A chat from before the people table, or from the browser: only its
    creator reads it, so it takes the mark. The refusal comes before the owner
    row that a first share writes."""
    sid = _chat(db, org=db.org_a, owner=_ALICE)
    with db.admin_engine.begin() as c:
        c.execute(text("DELETE FROM chat_session_participant WHERE session_id = :s"), {"s": sid})
    async with tenant_engine_scope(_app_dsn(db)):
        assert await _read_team_chat(db, sid) == "ok"
        await _refused(_share(db, sid))
    assert _state(db, sid) == (True, "private", [])


async def test_2_org_b_learns_nothing_from_the_refusal(db) -> None:  # noqa: F811
    sid = _chat(db, org=db.org_a, owner=_ALICE)
    _used(db, sid)
    async with tenant_engine_scope(_app_dsn(db)):
        with pytest.raises(HTTPException) as caught:
            await _share(db, sid, _CAROL, by=_CAROL, org=db.org_b)
    assert caught.value.status_code == 404


# ── 3. A share and a mark at the same time ──────────────────────────────────


async def _redis_ok() -> bool:
    """The Redis half of the mark, for a test of the database half."""
    return True


async def test_3_a_share_that_is_first_stops_the_mark(db, monkeypatch) -> None:  # noqa: F811
    """The share holds its new person, and it has not committed. The mark of a
    run in another tab waits, then sees that person and gives a no."""
    from gateway import team_chat_mark
    from gateway.routes import rooms

    sid = _chat(db, org=db.org_a, owner=_ALICE)
    inside, go = threading.Event(), threading.Event()
    real = rooms.clear_on_share

    def _slow(s: Any, session_id: str) -> Any:
        inside.set()
        assert go.wait(30)
        return real(s, session_id)

    monkeypatch.setattr(rooms, "clear_on_share", _slow)
    async with tenant_engine_scope(_app_dsn(db)):
        share = asyncio.create_task(asyncio.to_thread(
            rooms._add_participant, sid, _BOB, "member", _ALICE,
            waterline_ms=1, organization_id=db.org_a))
        mark = None
        try:
            assert await asyncio.to_thread(inside.wait, 30)
            mark = asyncio.create_task(team_chat_mark.mark_chat(
                db.org_a, sid, _ALICE, before_commit=_redis_ok))
            await asyncio.sleep(1.5)
            assert not mark.done(), "the mark did not wait for the share"
        finally:
            go.set()
        assert await asyncio.wait_for(share, 30) is True
        assert await asyncio.wait_for(mark, 30) == "shared"
    assert _state(db, sid) == (False, "private", [_ALICE, _BOB])


async def test_3_a_mark_that_is_first_stops_the_share(db) -> None:  # noqa: F811
    from gateway import team_chat_mark
    from gateway.routes import rooms

    sid = _chat(db, org=db.org_a, owner=_ALICE)
    inside, go = asyncio.Event(), asyncio.Event()

    async def _slow() -> bool:
        inside.set()
        await asyncio.wait_for(go.wait(), 30)  # Redis is slow, before the commit
        return True

    async with tenant_engine_scope(_app_dsn(db)):
        mark = asyncio.create_task(team_chat_mark.mark_chat(
            db.org_a, sid, _ALICE, before_commit=_slow))
        share = None
        try:
            await asyncio.wait_for(inside.wait(), 30)
            share = asyncio.create_task(asyncio.to_thread(
                rooms._add_participant, sid, _BOB, "member", _ALICE,
                waterline_ms=1, organization_id=db.org_a))
            await asyncio.sleep(1.5)
            assert not share.done(), "the share did not wait for the mark"
            # A message of the same chat never waits for that lock.
            with db.admin_engine.begin() as c:
                c.execute(text("SET LOCAL lock_timeout = '2s'"))
                c.execute(text(
                    "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
                    "organization_id) VALUES (:i, :s, 'user', 'hi', 1, CAST(:o AS uuid))"),
                    {"i": f"m-{uuid.uuid4().hex[:8]}", "s": sid, "o": db.org_a})
        finally:
            go.set()
        assert await asyncio.wait_for(mark, 30) == "ok"
        await _refused(asyncio.wait_for(share, 30))
    assert _state(db, sid) == (True, "private", [_ALICE])


# ── 4. What takes no mark ───────────────────────────────────────────────────


@pytest.mark.parametrize(("members", "visibility"), [
    ((_BOB,), "people"), ((_BOB,), "private"), (("group:co11-sales",), "private"),
    (("org",), "people"), ((), "org"), ((), "people"),
])
async def test_4_a_room_takes_no_mark(db, members, visibility) -> None:  # noqa: F811
    """Another person can read it, so the tool gives no message. The frame says
    nothing of that: the run started before the share, and the database knows."""
    from acb_skills import egress

    sid = _chat(db, org=db.org_a, owner=_ALICE, members=members, visibility=visibility)
    async with tenant_engine_scope(_app_dsn(db)):
        assert await _read_team_chat(db, sid) == "shared"
    assert _state(db, sid)[0] is False
    with _run_of(_ALICE, db.org_a, sid):
        assert await egress.session_mark_state() == egress.MARK_CLEAR


async def test_4_only_the_member_of_the_chat_in_the_org_marks_it(db) -> None:  # noqa: F811
    sid = _chat(db, org=db.org_a, owner=_ALICE)
    async with tenant_engine_scope(_app_dsn(db)):
        for answer in (
            await _read_team_chat(db, sid, member=_BOB),
            await _read_team_chat(db, sid, member=_CAROL, org=db.org_b),
            await _read_team_chat(db, sid, org=db.org_b),
            await _read_team_chat(db, f"co11-{uuid.uuid4().hex[:12]}"),
        ):
            assert answer == "not_a_chat"
        assert _state(db, sid)[0] is False
        # The member's own run marks it. The address can differ in its case.
        assert await _read_team_chat(db, sid, member=_ALICE.upper()) == "ok"
    assert _state(db, sid)[0] is True


async def test_4_a_redis_fault_takes_the_column_back(db, monkeypatch) -> None:  # noqa: F811
    """The chat read nothing, so the member still shares it."""
    from acb_skills import egress

    sid = _chat(db, org=db.org_a, owner=_ALICE)

    def _down() -> Any:
        raise ConnectionError("no Redis")

    async with tenant_engine_scope(_app_dsn(db)):
        with monkeypatch.context() as m:
            m.setattr(egress, "get_tenant_redis", _down)
            assert await _read_team_chat(db, sid) == "unavailable"
        assert _state(db, sid)[0] is False
        assert (await _share(db, sid))["ok"] is True


async def test_4_a_redis_that_hangs_frees_the_chat(db, monkeypatch) -> None:  # noqa: F811
    """The Redis client has no timeout, and the mark holds the row."""
    from gateway import team_chat_mark

    async def _hangs() -> bool:
        await asyncio.sleep(60)
        return True

    monkeypatch.setattr(team_chat_mark, "BEFORE_COMMIT_S", 0.3)
    sid = _chat(db, org=db.org_a, owner=_ALICE)
    async with tenant_engine_scope(_app_dsn(db)):
        found = await asyncio.wait_for(team_chat_mark.mark_chat(
            db.org_a, sid, _ALICE, before_commit=_hangs), 20)
        assert found == "unavailable"
        assert (await _share(db, sid))["ok"] is True


async def test_4_a_database_fault_is_unavailable(db, monkeypatch) -> None:  # noqa: F811
    from gateway import team_chat_mark

    @contextlib.asynccontextmanager
    async def _broken(_org: str | None = None):
        raise RuntimeError("no database")
        yield  # pragma: no cover

    sid = _chat(db, org=db.org_a, owner=_ALICE)
    monkeypatch.setattr(team_chat_mark, "tenant_session", _broken)
    assert await _read_team_chat(db, sid) == "unavailable"


async def test_4_the_first_read_keeps_its_time(db) -> None:  # noqa: F811
    sid = _chat(db, org=db.org_a, owner=_ALICE)

    def _when() -> Any:
        with db.admin_engine.connect() as c:
            return c.execute(text("SELECT team_chat_read_at FROM chat_session WHERE id = :s"),
                             {"s": sid}).scalar()

    async with tenant_engine_scope(_app_dsn(db)):
        assert await _read_team_chat(db, sid) == "ok"
        first = _when()
        assert first is not None
        assert await _read_team_chat(db, sid) == "ok"
    assert _when() == first


# ── 5. The other chats of the member ────────────────────────────────────────


def test_5_query_history_gives_no_row_of_a_team_chat(db, monkeypatch) -> None:  # noqa: F811
    from tests.unit.test_h201_readers_under_rls import _history

    monkeypatch.setenv("ACB_GRAPH_TENANT_BIND", "true")
    term = f"tc3a-{uuid.uuid4().hex[:8]}"
    team = _chat(db, org=db.org_a, owner=_ALICE)
    mail = _chat(db, org=db.org_a, owner=_ALICE)
    for sid in (team, mail):
        _say(db, sid, f"The answer is {term}.")

    def _seen(**criteria: Any) -> set[str]:
        return {r["thread_id"] for r in json.loads(_history(db.org_a, _ALICE, **criteria))}

    assert _seen(search=term) == {team, mail}
    _used(db, team)
    assert _seen(search=term) == {mail}
    assert _history(db.org_a, _ALICE, thread_id=team) == "[]"
    # The chat itself still finds its own messages, and no other run does.
    with _run_of(_ALICE, db.org_a, team):
        assert _seen(search=term) == {team, mail}
        assert _seen(thread_id=team) == {team}
    with _run_of(_ALICE, db.org_a, mail):
        assert _seen(search=term) == {mail}


# ── 6. The undo ─────────────────────────────────────────────────────────────


def test_6_the_owner_deletes_the_chat(db) -> None:  # noqa: F811
    from gateway.routes import chat

    sid = _chat(db, org=db.org_a, owner=_ALICE)
    _say(db, sid, "A message of the group.")
    _used(db, sid)
    chat._delete_session(sid, _ALICE, organization_id=db.org_a)
    with db.admin_engine.connect() as c:
        for table, key in (("chat_session", "id"), ("chat_message", "session_id")):
            assert c.execute(text(f"SELECT count(*) FROM {table} WHERE {key} = :s"),
                             {"s": sid}).scalar() == 0


# ── 7. The org leaves the flag ──────────────────────────────────────────────


async def test_7_a_chat_that_was_marked_stays_closed(db, mem0, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings
    from acb_skills import egress
    from gateway.chat_search import search_own_chats

    from tests.unit.test_h201_readers_under_rls import _history

    async def _no_marks(_sessions: Any) -> frozenset[str]:
        return frozenset()

    monkeypatch.setattr(egress, "marked_sessions", _no_marks)
    monkeypatch.setenv("ACB_GRAPH_TENANT_BIND", "true")
    async with tenant_engine_scope(_app_dsn(db)):
        sid = _chat(db, org=db.org_a, owner=_ALICE)
        _used(db, sid)
        _say(db, sid, "The group said: later.")
        word = f"quokka{uuid.uuid4().hex[:6]}"
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE chat_session SET title = :t WHERE id = :s"),
                      {"t": f"The {word} plan", "s": sid})

        monkeypatch.setattr(get_settings(), "team_chats_orgs", "", raising=False)
        with _run_of(_ALICE, db.org_a, sid):
            assert await egress.run_holds_mail("orchestrator") is False
        assert await _read_team_chat(db, sid) == "not_a_chat"

        await _refused(_share(db, sid))
        assert (await _close(db, sid))["reason"] == "team_chat"
        mine = _user(_ALICE, db.org_a)
        assert await search_own_chats(mine, word, 5, current="other") == []
        # Non-vacuity: the same words find the same chat when it read no team chat.
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE chat_session SET team_chat_read_at = NULL WHERE id = :s"),
                      {"s": sid})
        assert len(await search_own_chats(mine, word, 5, current="other")) == 1
        _used(db, sid)
        assert await asyncio.to_thread(_history, db.org_a, _ALICE, thread_id=sid) == "[]"
    assert mem0.seen == []


# ── 8. Promote (FILES-3c, §7.15.7 item 13) ──────────────────────────────────


@pytest.fixture
def promote(db, tmp_path, monkeypatch):  # noqa: F811
    """The route, on the working dir that a run of the assistant has. The
    answer is the status and the detail, or 200 and the path."""
    from types import SimpleNamespace

    from acb_common import get_settings
    from acb_skills.agent_paths import agent_state_dir, tenant_instance, thread_slug
    from gateway.routes import agent as agent_routes
    from gateway.routes import workspace

    monkeypatch.setattr(get_settings(), "agents_clone_dir", str(tmp_path / "agents"))
    clone = tmp_path / "agents" / "repos" / "orchestrator"
    clone.mkdir(parents=True)
    (clone / "config.json").write_text('{"name": "x"}', encoding="utf-8")
    monkeypatch.setattr(agent_routes, "_AGENT_REGISTRY", [{"name": "orchestrator"}])
    monkeypatch.setattr(agent_routes, "_load_dynamic_agents", lambda: [])
    sid = _chat(db, org=db.org_a, owner=_ALICE)
    root = agent_state_dir("orchestrator", tenant_instance(db.org_a))
    # The folder of the org can hold a file of another test of this module.
    rel, moved = f"inputs/{thread_slug(sid)}/{sid}.pdf", f"agent-data/{sid}.pdf"
    (root / rel).parent.mkdir(parents=True)
    (root / rel).write_bytes(b"%PDF-1.7 of a group")

    async def ask() -> tuple[int, str]:
        try:
            out = await workspace.promote_input_to_agent_data(
                sid, workspace.PromoteRequest(path=rel), _user=_user(_ALICE, db.org_a))
        except HTTPException as exc:
            return exc.status_code, exc.detail
        return 200, out.path

    def where() -> tuple[bool, bool]:
        """The file is in ``inputs/``, and it is in ``agent-data/``."""
        return (root / rel).is_file(), (root / moved).exists()

    yield SimpleNamespace(sid=sid, ask=ask, where=where, moved=moved)


@pytest.mark.parametrize("orgs", ["*", ""])
async def test_8_a_team_chat_moves_no_file_to_agent_data(
        db, promote, monkeypatch, orgs) -> None:  # noqa: F811
    """With the org off the flag too: a file that was saved stays, and so does
    the mark."""
    from acb_common import get_settings
    from gateway.routes.workspace import PROMOTE_TEAM_CHAT

    async with tenant_engine_scope(_app_dsn(db)):
        assert await _read_team_chat(db, promote.sid) == "ok"
        monkeypatch.setattr(get_settings(), "team_chats_orgs", orgs, raising=False)
        assert await promote.ask() == (409, PROMOTE_TEAM_CHAT)
    assert promote.where() == (True, False)


async def test_8_the_state_is_read_after_the_bytes(db, promote, monkeypatch) -> None:  # noqa: F811
    """The save of a group file can come between the first check of a promote and
    its read. The chat is marked before that save, so a later check sees it."""
    from acb_skills import safe_open

    real = safe_open.read_bytes

    def late(*args: Any, **kw: Any) -> bytes:
        _used(db, promote.sid)
        return real(*args, **kw)

    monkeypatch.setattr(safe_open, "read_bytes", late)
    async with tenant_engine_scope(_app_dsn(db)):
        assert (await promote.ask())[0] == 409
    assert promote.where() == (True, False)


async def test_8_a_chat_that_nobody_could_check_moves_nothing(
        db, promote, monkeypatch) -> None:  # noqa: F811
    from gateway import team_chat_mark
    from gateway.routes.workspace import PROMOTE_NOT_CHECKED

    @contextlib.asynccontextmanager
    async def _broken(_org: str | None = None):
        raise RuntimeError("no database")
        yield  # pragma: no cover

    monkeypatch.setattr(team_chat_mark, "tenant_session", _broken)
    async with tenant_engine_scope(_app_dsn(db)):
        assert await promote.ask() == (503, PROMOTE_NOT_CHECKED)
    assert promote.where() == (True, False)


async def test_8_another_chat_moves_its_file_as_before(db, promote) -> None:  # noqa: F811
    async with tenant_engine_scope(_app_dsn(db)):
        assert await promote.ask() == (200, promote.moved)
    assert promote.where() == (False, True)


async def test_8_a_chat_that_a_delete_took_moves_nothing(
        db, promote, monkeypatch) -> None:  # noqa: F811
    """The delete lands after the read of the bytes. The chat can have read a
    team chat, and nobody can say it now. Mutation: let GONE pass -> red."""
    from gateway import team_chat_mark

    async def _gone(_org: Any, _sid: Any) -> str:
        return team_chat_mark.GONE

    monkeypatch.setattr(team_chat_mark, "chat_state", _gone)
    async with tenant_engine_scope(_app_dsn(db)):
        assert (await promote.ask())[0] == 404
    assert promote.where()[1] is False


def test_8_the_panel_and_the_chat_show_the_sentence() -> None:
    """The panel throws the ``detail`` of the body. The chat tool passes it on
    only as one printable line under the cap."""
    from acb_skills import chat_pin_tools, chat_workspace_tools
    from gateway.routes.workspace import PROMOTE_TEAM_CHAT

    body = {"detail": PROMOTE_TEAM_CHAT}
    assert chat_pin_tools._detail(body) == PROMOTE_TEAM_CHAT
    assert PROMOTE_TEAM_CHAT in chat_workspace_tools._failed(409, body)
    ui = _ROOT / "workbench" / "control_plane" / "src"
    panel = (ui / "components" / "ArtifactSidebar.tsx").read_text(encoding="utf-8")
    assert "throw new Error(b.detail ?? `HTTP ${res.status}`);" in panel
    assert "alert(`Promote failed: ${err instanceof Error ? err.message : String(err)}`);" in panel
