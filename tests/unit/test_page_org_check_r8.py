"""MT-1k on a real database (R8): a save names the organization of its page.

Spec: ``project-docs/specs/saas_multitenancy.md`` §11 MT-1k. Two organizations
and the ``NOBYPASSRLS`` role. The caller comes from the REAL
``get_current_user`` behind the REAL app gate: the internal bearer, the address
header, and a member that the database resolves. No dependency is overridden.

For a CRM form, a Knowledge page, a rule for AI agents and the row of a chat:

1. ``refuse`` and another organization: 409, and no row.
2. ``refuse`` and another member: 409, and no row.
3. ``refuse`` and the organization of the session: the row is there.
4. Each other mode and value has the outcome of ``docs/flag_reload.md``.

Then two sequences. A form that needs a second try names its page there too. A
new chat has two calls, the save of its row and its run. In this test both name
the page. In each order 409 stores no chat, no message and no run. The
last test counts the statements: the check adds none.

Mutations. Each one turns this file red: the call in ``require_authenticated``
goes away, ``check`` refuses a missing value, or ``mode_for`` ignores ``off``.

Without the database every test here SKIPS. A skip is not a pass::

    uv run pytest tests/unit/test_page_org_check_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.chat", reason="gateway not installed")

import httpx
from acb_auth import access as access_module
from acb_auth import page_org_check, require_authenticated
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from fastapi import FastAPI
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    promoted,
)
from tests.unit.test_projects_mine_r8 import _Seeder

INTERNAL = "page-org-r8-internal-token"
DOMAIN = "page-org-r8.test"
PERMISSIONS = ["feature:crm", "feature:knowledge", "feature:projects", "feature:chat",
               "agents:run:*", "admin:settings:manage"]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_page_org_check_r8.py" in r8_lists.must_run()


@pytest.fixture
def w(promoted, monkeypatch):  # noqa: F811 — a fixture
    """One member in each organization, and the four apps on. Each name is new
    in each test, because CI runs a failed test again on the same database."""
    from tests.unit._crm_fakes import crm_switch_on

    p = promoted
    settings = get_settings()
    crm_switch_on(monkeypatch, "*")
    for name, value in (("crm_forms_orgs", "*"), ("knowledge_enabled", True),
                        ("knowledge_orgs", "*"), ("agent_guidance_orgs", "*")):
        monkeypatch.setattr(settings, name, value, raising=False)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    monkeypatch.setattr(page_org_check, "_logged", {})

    tag = uuid.uuid4().hex[:8]
    here = SimpleNamespace(org=p.org_a, email=f"asha.{tag}@{DOMAIN}")
    there = SimpleNamespace(org=p.org_b, email=f"ben.{tag}@{DOMAIN}")
    for one in (here, there):
        _Seeder(p.admin_engine, one.org, "page-org").member(one.email, PERMISSIONS)
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": one.org})
            c.execute(text(
                "INSERT INTO crm_settings (organization_id, mode, access) VALUES "
                "(CAST(:o AS uuid), 'native', 'everyone') ON CONFLICT (organization_id) "
                "DO UPDATE SET mode = 'native', access = 'everyone'"), {"o": one.org})
            one.id = str(c.execute(text(
                "SELECT id FROM user_identity WHERE email = :e"), {"e": one.email}).scalar_one())
    with p.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION public.chat_session_exists(text) TO {_APP_ROLE}"))

    # The chat routes use the sync engine.
    import acb_graph.db as graph_db

    sync = create_engine(p.app_url, poolclass=NullPool, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: sessionmaker(
        bind=sync, expire_on_commit=False, future=True))
    invalidate_access()
    try:
        yield SimpleNamespace(p=p, tag=tag, here=here, there=there)
    finally:
        invalidate_access()
        sync.dispose()


def _app() -> FastAPI:
    from gateway.routes import agent, agent_guidance, chat, crm, knowledge

    app = FastAPI(dependencies=[require_authenticated(public=frozenset())])
    for package in (crm, knowledge, agent_guidance, chat, agent):
        app.include_router(package.router)
    return app


@pytest.fixture(scope="module")
def app() -> FastAPI:
    """One app for the file. It holds no state of a request."""
    return _app()


async def _post(app: FastAPI, w: Any, path: str, body: Any, *,
                page: dict[str, str] | None = None) -> httpx.Response:
    """One save of the member ``w.here``, with the headers of *page*."""
    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gw",
        ) as client:
            return await client.post(path, json=body, headers={
                "Authorization": f"Bearer {INTERNAL}", "X-User-Email": w.here.email,
                **(page or {})})

    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        # A task of its own, so the bound tenant ends with the request.
        return await asyncio.create_task(go())


def _page(org: str | None = None, member: str | None = None) -> dict[str, str]:
    out = {"X-Page-Call": "1"}
    if org:
        out["X-Expected-Organization"] = org
    if member:
        out["X-Expected-Member"] = member
    return out


def _form(name: str, **over: Any) -> dict[str, Any]:
    return {"name": name, "privacy_contact": "privacy@shop.example", "fields": [
        {"key": "email", "label": "Email", "type": "email", "required": True,
         "maps_to": {"target_id": "lead", "field_key": "email"}}], **over}


#: The save, its path, its body for a unique *name*, its status, and the rows
#: of that name in every organization.
SAVES: dict[str, tuple[str, Any, int, str]] = {
    "a CRM form": (
        "/crm/forms", _form, 201, "SELECT organization_id FROM crm_forms WHERE name = :n"),
    "a Knowledge page": (
        "/knowledge/pages", lambda n: {"title": n, "body_md": "words"}, 201,
        "SELECT organization_id FROM kb_pages WHERE title = :n"),
    "a rule for AI agents": (
        "/agent-guidance", lambda n: {"project_id": None, "body": n}, 201,
        "SELECT organization_id FROM pm_agent_guidance WHERE body = :n"),
    "the row of a chat": (
        "/chat/sessions", lambda n: {"id": n, "agent_name": "orchestrator", "title": "t",
                                     "last_preview": None, "message_count": 1}, 200,
        "SELECT organization_id FROM chat_session WHERE id = :n"),
}


def _orgs(w: Any, sql: str, name: str) -> list[str]:
    """The organization of each row, read as the owner, so RLS hides none."""
    found: list[str] = []
    for org in (w.p.org_a, w.p.org_b):
        with w.p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            found += [str(r[0]) for r in c.execute(text(sql), {"n": name})
                      if str(r[0]) == org]
    return found


def _refused(answer: httpx.Response) -> None:
    assert answer.status_code == 409, answer.text
    assert answer.json()["detail"] == {
        "code": "other_organization", "message": page_org_check.OTHER_ORGANIZATION_TEXT}


@_DB_GATE
@pytest.mark.parametrize("save", SAVES)
async def test_a_save_names_the_organization_of_its_page(app, w, monkeypatch, save) -> None:
    path, body, made, sql = SAVES[save]
    monkeypatch.setattr(get_settings(), "page_org_check_modes", f"{w.here.org}=refuse")

    for page in (_page(w.there.org, w.there.id), _page(w.there.org, w.here.id),
                 _page(w.here.org, w.there.id), _page(w.there.org)):
        name = f"page-{uuid.uuid4().hex}"
        _refused(await _post(app, w, path, body(name), page=page))
        assert _orgs(w, sql, name) == [], page

    for page in (_page(w.here.org, w.here.id), _page(), _page(w.here.org), _page(member=w.here.id)):
        name = f"page-{uuid.uuid4().hex}"
        answer = await _post(app, w, path, body(name), page=page)
        assert answer.status_code == made, answer.text
        assert _orgs(w, sql, name) == [w.here.org], page


@_DB_GATE
@pytest.mark.parametrize("mode", ["", "*=log", "refuse for the other organization"])
@pytest.mark.parametrize("save", SAVES)
async def test_off_and_log_answer_as_before(app, w, monkeypatch, save, mode) -> None:
    path, body, made, sql = SAVES[save]
    value = f"{w.there.org}=refuse" if mode.startswith("refuse") else mode
    monkeypatch.setattr(get_settings(), "page_org_check_modes", value)
    for page in (None, _page(w.there.org, w.there.id)):
        name = f"page-{uuid.uuid4().hex}"
        answer = await _post(app, w, path, body(name), page=page)
        assert answer.status_code == made, answer.text
        # The session alone gives the organization of a row (R5).
        assert _orgs(w, sql, name) == [w.here.org]


@_DB_GATE
async def test_the_second_try_of_a_form_names_its_page_too(app, w, monkeypatch) -> None:
    """The first try names an owner who is no member. The member picks another
    owner and saves again. Each try names the page, so each one gets 409."""
    path, body, made, sql = SAVES["a CRM form"]
    page = _page(w.there.org, w.there.id)
    first = {"owner_rule": {"kind": "member", "email": w.there.email}}
    second = {"owner_rule": {"kind": "member", "email": w.here.email}}

    monkeypatch.setattr(get_settings(), "page_org_check_modes", "")
    name = f"page-{uuid.uuid4().hex}"
    answer = await _post(app, w, path, body(name, **first), page=page)
    assert (answer.status_code, answer.json()["detail"]["code"]) == (422, "owner_not_member")

    monkeypatch.setattr(get_settings(), "page_org_check_modes", "*=refuse")
    for owner in (first, second):
        _refused(await _post(app, w, path, body(name, **owner), page=page))
    assert _orgs(w, sql, name) == []

    # The page of this organization saves the same form.
    answer = await _post(app, w, path, body(name, **second), page=_page(w.here.org, w.here.id))
    assert answer.status_code == made, answer.text
    assert _orgs(w, sql, name) == [w.here.org]


def _count(w: Any, sql: str, name: str) -> int:
    """The rows for *name*, read as the owner in each organization."""
    total = 0
    for org in (w.p.org_a, w.p.org_b):
        with w.p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            total += int(c.execute(text(sql), {"n": name}).scalar_one())
    return total


@_DB_GATE
@pytest.mark.parametrize("first", ["the row", "the run"])
async def test_both_calls_of_a_new_chat_name_their_page(app, w, monkeypatch, first) -> None:
    """The product saves the row and then sends. The save does not hold the
    send, so the run call can also come first, on a thread with no row. Then
    the real route makes the row in ``_prepare_if_new_thread``. The test ends
    the route there, so no model runs. The two reads of Redis before it are
    stand-ins."""
    import gateway.chat_deleted as chat_deleted
    import gateway.rooms as rooms
    from fastapi import HTTPException
    from gateway.routes import agent

    prepare = agent._prepare_if_new_thread
    began: list[str] = []

    async def no_live_run(*_a: Any, **_k: Any) -> None:
        return None

    async def not_deleted(*_a: Any, **_k: Any) -> bool:
        return False

    async def then_end(room: Any, thread_id: str, *rest: Any) -> None:
        await prepare(room, thread_id, *rest)
        began.append(thread_id)
        raise HTTPException(status_code=418, detail="the test ends the route here")

    monkeypatch.setattr(rooms, "refuse_run_of_another_org", no_live_run)
    monkeypatch.setattr(chat_deleted, "marked", not_deleted)
    monkeypatch.setattr(agent, "_prepare_if_new_thread", then_end)
    monkeypatch.setattr(get_settings(), "page_org_check_modes", "*=refuse")
    save, row, made, chats = SAVES["the row of a chat"]

    def run(chat: str) -> dict[str, Any]:
        return {"agent": "orchestrator", "thread_id": chat,
                "payload": {"mode": "chat", "message": "words", "messages": [],
                            "user_message_id": f"u-{uuid.uuid4().hex}"},
                "assistant_message_id": f"a-{uuid.uuid4().hex}"}

    for page in (_page(w.there.org, w.there.id), _page(w.here.org, w.there.id)):
        chat = f"page-{uuid.uuid4().hex}"
        calls = [(save, row(chat)), ("/agent/run/stream", run(chat))]
        for path, body in calls if first == "the row" else reversed(calls):
            _refused(await _post(app, w, path, body, page=page))
        assert began == []
        assert _orgs(w, chats, chat) == []
        assert _count(w, "SELECT count(*) FROM chat_message WHERE session_id = :n", chat) == 0
        assert _count(w, "SELECT count(*) FROM agent_run WHERE thread_id = :n", chat) == 0

    chat, page = f"page-{uuid.uuid4().hex}", _page(w.here.org, w.here.id)
    if first == "the row":
        answer = await _post(app, w, save, row(chat), page=page)
        assert answer.status_code == made, answer.text
    answer = await _post(app, w, "/agent/run/stream", run(chat), page=page)
    assert answer.status_code == 418, answer.text
    assert began == [chat]
    assert _orgs(w, chats, chat) == [w.here.org]


@_DB_GATE
async def test_the_check_adds_no_statement(app, w, monkeypatch) -> None:
    """The same save, with the switch off and on. The same statements."""
    path, body, made, _sql = SAVES["a rule for AI agents"]
    page = _page(w.here.org, w.here.id)
    # The first save fills each cache that this test does not look at.
    monkeypatch.setattr(get_settings(), "page_org_check_modes", "")
    await _post(app, w, path, body(f"page-{uuid.uuid4().hex}"), page=page)

    async def statements(mode: str) -> list[str]:
        monkeypatch.setattr(get_settings(), "page_org_check_modes", mode)
        invalidate_access()
        seen: list[str] = []

        def heard(_c: Any, _cur: Any, statement: str, *_a: Any) -> None:
            seen.append(statement)

        event.listen(Engine, "before_cursor_execute", heard)
        try:
            answer = await _post(app, w, path, body(f"page-{uuid.uuid4().hex}"), page=page)
        finally:
            event.remove(Engine, "before_cursor_execute", heard)
        assert answer.status_code == made, answer.text
        return sorted(seen)

    off = await statements("")
    assert any("pm_agent_guidance" in s for s in off), "the counter hears nothing"
    assert await statements("*=refuse") == off
