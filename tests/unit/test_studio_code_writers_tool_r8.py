"""WS-STU J7-CHAT (task 5031): ``studio_code_writers`` over the real routes, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/J7.md``, section J7-CHAT. The hermetic twin is
``test_studio_code_writers_tool.py``. The world is that of ``test_studio_code_right_r8.py``: two orgs
on a phase-4 promoted scratch database, and the app role, so FORCE RLS binds each statement. The
REAL tool calls the REAL routers of the setting and of the directory over ``httpx.ASGITransport``.
Only the card is a stand-in. The REAL gate ``code_refusal`` says who can write code after each act.
Without the database each test SKIPS, and a skip is no pass.

**The mutations (R7).** Each one makes the named test red.

* ``code_settings._write_gate``: no ``_acting_agent``. ``test_r8_an_agent_gets_404_on_each_write``.
* ``_write``: no ``restricted`` in the PUT. ``test_r8_the_last_name_off_does_not_open_the_org``.
* ``_still``: no second read. ``test_r8_a_change_behind_the_card_sends_nothing``.
* ``_one``: take an address that the directory does not hold. ``test_r8_a_person_of_another_org``.
* ``rooms._directory``: compare ``lower()`` again. ``test_r8_a_twin_with_an_accent_gives_choices``.
* ``_write``: no ``if_match``. ``test_r8_a_change_between_the_check_and_the_write``.
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import acb_graph.db as graph_db
import httpx
from acb_auth import AgentScope, UserContext, UserRole, build_access, get_current_user
from acb_auth.roles import SandboxScope
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from acb_skills import ask_tools, egress
from acb_skills import studio_tools as st
from acb_skills import studio_writer_tools as wt
from fastapi import FastAPI, Request
from gateway.routes import rooms
from gateway.routes.studio import router as studio_router
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_studio_code_right_r8 import (  # noqa: F401 (fixtures)
    _DB_GATE,
    ADMIN_GRANTS,
    GROUP,
    PEOPLE,
    TAG,
    _answers,
    _each,
    _email,
    _run,
    _stored,
    app_engine,
    promoted,
    world,
)

#: ``affected_tests.r8_files`` finds the file by this name, so a CI shard runs it.
pytestmark = _DB_GATE

ADMIN, ANA, GUS, OUT = (_email(k) for k in ("admin", "ana", "gus", "out"))
FAR = f"far.{TAG}@stuj7a.test"
GRANTS = [*ADMIN_GRANTS, "feature:chat"]
OFF = {key: "code_off" for key in PEOPLE}


@pytest.fixture
def chat(world, monkeypatch):  # noqa: F811
    """The tool as the admin of org A. Each card answers ``answer``."""
    t = SimpleNamespace(w=world, org=world.a, grants=GRANTS, more={}, cards=[], answer=True,
                        between=None, before_write=None, sent=[])
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET display_name = 'Ana Diaz' WHERE email = :e"), {"e": ANA})
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.b})
        c.execute(text("INSERT INTO app_user (email, display_name, role, status, organization_id) "
                       "VALUES (:e, 'Farah Zenith', 'employee', 'active', CAST(:o AS uuid))"),
                  {"e": FAR, "o": world.b})
    # The directory reads on the sync seam, as the same app role, so FORCE RLS binds it too.
    eng = create_engine(world.p.app_url, poolclass=NullPool, future=True)
    factory = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)

    app = FastAPI()
    app.include_router(studio_router)
    app.include_router(rooms.router)

    async def as_member(request: Request) -> UserContext:
        return UserContext(email=request.headers.get("X-User-Email", ""), role=UserRole.EMPLOYEE,
                           organization_id=t.org, access=build_access(list(t.grants)), **t.more)

    app.dependency_overrides[get_current_user] = as_member
    real = httpx.AsyncClient

    class Client(real):
        async def request(self, method: str, url: Any, **kw: Any) -> httpx.Response:
            if method != "GET":
                t.sent.append((method, str(url).rsplit("/settings/", 1)[1]))
                if t.before_write is not None:
                    t.before_write()
            return await super().request(method, url, **kw)

    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: Client(transport=httpx.ASGITransport(app=app), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: ADMIN)

    async def clear(ctx: Any = None) -> bool:
        return False

    async def card(title: str, detail: str = "", context: str = "", **kw: Any) -> Any:
        t.cards.append(f"{title}\n{detail}\n{context}")
        if t.between is not None:
            t.between()
        return t.answer

    monkeypatch.setattr(egress, "write_must_show_card", clear)
    monkeypatch.setattr(egress, "chat_is_held", clear)
    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    try:
        yield t
    finally:
        eng.dispose()
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM app_user WHERE email = :e"), {"e": FAR})


def _do(t: Any, act: str, *who: str) -> dict[str, Any]:
    async def go() -> dict[str, Any]:
        token = bind_tenant(t.org)
        try:
            return await wt.studio_code_writers(act, list(who) or None)
        finally:
            release_tenant(token)
    return _run(t.w, go)


def _said(out: dict[str, Any]) -> str:
    return " ".join(e["message"] for e in out["errors"])


def _gates(t: Any) -> dict[str, Any]:
    return _run(t.w, lambda: _answers(t.w))


def _sql(t: Any, sql: str, **params: Any) -> None:
    with t.w.p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def test_this_suite_is_on_the_must_run_list() -> None:
    assert "tests/unit/test_studio_code_writers_tool_r8.py" in r8_lists.must_run()


def test_r8_an_add_by_name_and_by_group_gives_the_right(chat) -> None:
    out = _do(chat, "add", "ana diaz", f"group:{GROUP}")
    assert out["ok"] is True and out["names_on_the_list"] == 2, out
    [card] = chat.cards
    assert f"Person 1: «Ana Diaz», «{ANA}»." in card
    assert f"Group 1: «{GROUP}», «group:{GROUP}», 3 members." in card
    assert chat.sent == [("PUT", "code")]
    assert _gates(chat) == OFF | {"ana": None, "gus": None}
    assert len(chat.w.audits) == 1
    event = chat.w.audits[0]
    assert event.actor == f"user:{ADMIN}" and event.organization_id == chat.w.a
    assert event.payload["new"]["writers"] == [ANA, f"group:{GROUP}"]
    assert _stored(chat.w, chat.w.b) is None
    # The list shows both, with no card and no write.
    listed = _do(chat, "list")
    assert ANA in listed["setting"] and len(chat.cards) == 1 and len(chat.sent) == 1


def test_r8_a_removed_person_still_writes_through_a_group(chat) -> None:
    assert _do(chat, "add", ANA, GUS, f"group:{GROUP}")["ok"] is True
    assert _do(chat, "remove", "Ana", GUS)["ok"] is True
    assert "A person who is also in a group of the list" in chat.cards[1]
    assert _gates(chat) == OFF | {"gus": None}
    assert _do(chat, "remove", f"group:{GROUP}")["ok"] is True
    assert "Nobody can write code then." in chat.cards[2] and _gates(chat) == OFF


def test_r8_a_person_who_left_goes_off_the_list(chat) -> None:
    assert _do(chat, "add", OUT)["ok"] is True
    _sql(chat, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=OUT)
    try:
        assert _said(_do(chat, "add", OUT)) == f"Entry 1: {wt._NONE_ADDRESS}"
        assert _do(chat, "remove", OUT)["ok"] is True
        assert _stored(chat.w, chat.w.a)["writers"] == []
    finally:
        _sql(chat, "UPDATE app_user SET status = 'active' WHERE email = :e", e=OUT)


@pytest.mark.parametrize("who", [FAR, "Farah", "Farah Zenith", f"nobody.{TAG}@stuj7a.test"],
                         ids=["address", "name", "full name", "unknown"])
def test_r8_a_person_of_another_org_is_nobody(chat, who: str) -> None:
    out = _do(chat, "add", who)
    words = wt._NONE_ADDRESS if "@" in who else wt._NONE_NAME
    assert _said(out) == f"Entry 1: {words}" and chat.cards == [] and chat.sent == []
    assert _stored(chat.w, chat.w.a) is None


@pytest.mark.parametrize("twin", ["Ana Díaz", "Ána Díaz", "Ana Di\u0301az"],
                         ids=["one word", "each word", "decomposed"])
def test_r8_a_twin_with_an_accent_gives_choices(chat, twin: str) -> None:
    """Task 7520. A right must not go to one of two people with no choice."""
    _sql(chat, "UPDATE app_user SET display_name = :n WHERE email = :e", n=twin, e=GUS)
    try:
        for words in ("diaz", "ana diaz", "Díaz"):
            out = _do(chat, "add", words)
            assert _said(out) == f"Entry 1: {wt._MANY}" and ANA in out["choices"] and GUS in out["choices"]
        assert chat.cards == [] and chat.sent == []
        for name, words in (("Kim O\u2019Brien", "O'Brien"), ("Kim Strauß", "strauss"), ("Kim Di\u200baz", "diaz"),
                            ("Kim Weiss", "Weiß"), ("ΝΊΚΟΣ", "Νίκος"), ("Νίκος", "ΝΙΚΟΣ"), ("अनी\u200dता", "अनीता")):
            chat.cards.clear()
            chat.answer = False
            _sql(chat, "UPDATE app_user SET display_name = :n WHERE email = :e", n=name, e=GUS)
            out = _do(chat, "add", words)
            assert GUS in str(chat.cards) + str(out.get("choices")), (name, _said(out))
    finally:
        _sql(chat, "UPDATE app_user SET display_name = NULL WHERE email = :e", e=GUS)


def test_r8_a_change_behind_the_card_sends_nothing(chat) -> None:
    chat.between = lambda: _sql(
        chat, "UPDATE app_user SET display_name = 'Ana Moss' WHERE email = :e", e=ANA)
    assert _said(_do(chat, "add", ANA)) == wt._MOVED
    assert len(chat.cards) == 1 and chat.sent == [] and chat.w.audits == []


def test_r8_a_change_between_the_check_and_the_write(chat) -> None:
    """Another admin saves after the second read. The server answers 412, and nothing is lost."""
    assert _do(chat, "add", ANA)["ok"] is True
    chat.before_write = lambda: _sql(
        chat, "UPDATE org_settings SET value = jsonb_set(CAST(value AS jsonb), '{writers}', "
              "CAST(:v AS jsonb)), updated_at = now() + interval '1 second' "
              "WHERE key = 'studio_code' AND organization_id = CAST(:o AS uuid)",
        v=f'["{ANA}", "{OUT}"]', o=chat.w.a)
    out = _do(chat, "add", GUS)
    assert _said(out) == wt._MOVED and out["status"] == 412 and len(chat.sent) == 2
    assert _stored(chat.w, chat.w.a)["writers"] == [ANA, OUT]


def test_r8_a_pause_and_a_resume(chat) -> None:
    assert _do(chat, "add", ANA)["ok"] is True
    assert _do(chat, "pause")["paused"] is True
    assert set(_gates(chat).values()) == {"code_paused"}
    assert _do(chat, "pause")["changed"] is False and len(chat.cards) == 2
    assert _do(chat, "resume")["ok"] is True
    assert f"by «{ADMIN}»." in chat.cards[2] and _gates(chat) == OFF | {"ana": None}
    assert chat.sent == [("PUT", "code"), ("POST", "code/pause"), ("POST", "code/resume")]


def test_r8_the_last_name_off_does_not_open_the_org(chat, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_code_open_orgs", chat.w.a)
    everyone = OFF | {"admin": None, "ana": None, "gus": None, "out": None}
    assert _gates(chat) == everyone
    assert _do(chat, "add", ANA)["changed"] is False
    assert _do(chat, "restrict", ANA)["ok"] is True
    assert _gates(chat) == OFF | {"ana": None}
    assert _do(chat, "remove", ANA)["ok"] is True
    assert _gates(chat) == OFF, "an empty list must not open the org"
    assert _do(chat, "open")["ok"] is True and _gates(chat) == everyone


@pytest.mark.parametrize("more", [
    {"agent": AgentScope(connection_id=str(uuid.uuid4()))}, {"run_agent": "agent-x"},
    {"sandbox": SandboxScope(run_id="r", thread_id="t", phase="run")},
], ids=["agent", "run_agent", "sandbox"])
def test_r8_an_agent_gets_404_on_each_write(chat, more: dict[str, Any]) -> None:
    for act, who in (("add", (ANA,)), ("pause", ()), ("resume", ())):
        chat.more, chat.between = {}, None
        if act == "resume":  # a person pauses first, so that the resume has something to do
            assert _stored(chat.w, chat.w.a) is None and chat.w.audits == []
            assert _do(chat, "pause")["ok"] is True
        # The card is of a person. The write itself then comes from an agent.
        chat.between = lambda: chat.more.update(more)
        out = _do(chat, act, *who)
        assert out["ok"] is False and out["status"] == 404 and _said(out) == wt._NO_SETTING, out
    assert _stored(chat.w, chat.w.a)["paused_at"] and len(chat.w.audits) == 1


def test_r8_only_an_admin_and_only_a_studio_org(chat, monkeypatch) -> None:
    chat.grants = ["feature:studio", "feature:chat"]
    assert _do(chat, "list")["ok"] is False and _do(chat, "add", ANA)["ok"] is False
    chat.grants = GRANTS
    monkeypatch.setattr(get_settings(), "studio_orgs", chat.w.b)
    assert _said(_do(chat, "list")) == wt._NO_SETTING
    assert chat.cards == [] and chat.sent == [] and _stored(chat.w, chat.w.a) is None
