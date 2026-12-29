"""WS-KG KG-8 — ``search_company`` and ``get_entity`` on a real database (R8).

Spec: ``project-docs/specs/knowledge_graph.md`` §9 (the KG-8 row),
``project-docs/specs/external_agent_access.md`` §9.1 and MCP-Q7 of §19.14.
Task 793. The checks with no database are in ``test_mcp_company_search.py``.

**R8.** The real edge app takes a real token from the real store. Each tool
signs its call of ``GET /search/company`` or ``GET /search/names``, and
branch 0 of the REAL gateway app admits it as the member of the connection.
Each source runs as a NON-privileged role on a promoted catalog of its own,
so FORCE RLS binds every read. The seed:

* organization A: the member ``me``, the member ``other`` and an ``admin``
  with the CRM admin right. An open project with ``me``'s task, a private
  project of ``other`` with a task, a mail of ``me``, a mail of ``other``, a
  CRM deal and a CRM company. Every title holds one word.
* organization B: one member and one task that holds the same word.

The cases:

1. ``me`` with ``projects:read`` finds the own task, and gets no private task
   of ``other``, no mail, no CRM record and no record of org B. The mail and
   the CRM are in ``left_out``, because no scope opens them yet (MCP-Q7). The
   gateway does not read them at all (``sources.agent_closed``).
2. Org B finds its own task and no record of org A, with the word of A.
3. With the mail and the CRM opened at the edge (a stand-in for the scopes of
   MCP-P2a, patched once, so the gateway and the edge both see it), the
   gateway still decides each record as the member: ``me``
   finds the own mail and never the mail of ``other``. ``me`` gets no CRM
   record, and the CRM is in ``skipped`` because its access rule refused.
   The admin finds the deal, so the gate is the reason.
4. ``get_entity`` with ``projects:read`` sends no request and says ``scope``.
   With the CRM opened, ``me`` gets no card and no id of the company, and the
   admin gets the card of the company.

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mcp_company_search_r8.py -p no:xdist -rs -q

**The mutations (R7).**

* ``agent_oauth.search_apps_open`` returns every app ->
  ``test_c1_the_member_finds_the_own_task_and_nothing_hidden``.
* ``tools.search_record`` drops the open check ->
  ``test_c1_the_member_finds_the_own_task_and_nothing_hidden``.
* ``tools._get_entity`` asks the gateway with no open card kind ->
  ``test_c4_get_entity_sends_nothing_without_a_card_scope``.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")

from acb_auth import access as access_module
from acb_auth import agent_oauth
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from agent_edge import gateway_client, tools
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_mcp_edge_task_writes as tw
from tests.unit import test_mcp_edge_writes as w
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit._warm_gateway import warm
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_mcp_edge_company_context_r8 import _connection

pytestmark = w._DB_GATE

_APP_ROLE = "acb_app_mcpkg8"
_APP_PW = "mcpkg8_scratch_pw"
TAG = uuid.uuid4().hex[:8]
WORD = f"osprey{TAG}"
COMPANY = f"Fracktal{TAG}"
ME = w.MEMBER
OTHER = "kg8-other@mcpwrites.test"
ADMIN = "kg8-admin@mcpwrites.test"
MEMBER_B = "kg8-b@mcpwrites.test"

redis_fake = tw.redis_fake


def _project(seeder: w._Seeder, name: str, subject: str) -> tuple[str, str]:
    """One project with one grant to *subject* and one lane."""
    pid = str(seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
        " timezone, owns_statuses) VALUES (:n, 'active', 'manual', :a, CAST(:o AS uuid),"
        " 'Asia/Kolkata', true) RETURNING id", n=name, a=w.OWNER, o=seeder.org))
    seeder.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
               " organization_id) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid))"
               " RETURNING project_id", p=pid, s=subject, a=w.OWNER, o=seeder.org)
    return pid, seeder.status(pid, "To do", "todo", 0)


def _mail(seeder: w._Seeder, owner: str, subject: str) -> str:
    """One mail in a new mailbox of *owner*, as ``test_find_stored_edges_r8``."""
    account = str(seeder.one(
        "INSERT INTO email_accounts (user_id, provider, email_address,"
        " credentials_encrypted, in_all_inboxes, organization_id) VALUES (:u,"
        " 'microsoft', :m, 'x', true, CAST(:o AS uuid)) RETURNING id",
        u=owner, m=f"box-{uuid.uuid4().hex[:8]}@kg8.test", o=seeder.org))
    return str(seeder.one(
        "INSERT INTO email_messages (account_id, provider_message_id, folder,"
        " from_address, to_addresses, subject, body_text, received_at, organization_id)"
        " VALUES (CAST(:a AS uuid), :p, 'inbox',"
        " '{\"name\": \"S\", \"email\": \"s@x.test\"}'::jsonb, '[]'::jsonb, :s, 'body',"
        " now(), CAST(:o AS uuid)) RETURNING id",
        a=account, p=uuid.uuid4().hex, s=subject, o=seeder.org))


def _deal(seeder: w._Seeder, name: str) -> str:
    status = str(seeder.one(
        "INSERT INTO crm_deal_statuses (name, position, type, organization_id)"
        " VALUES (:n, 1, 'open', CAST(:o AS uuid)) RETURNING id",
        n=f"Open {TAG}", o=seeder.org))
    return str(seeder.one(
        "INSERT INTO crm_deals (name, status_id, organization_id) VALUES (:n,"
        " CAST(:s AS uuid), CAST(:o AS uuid)) RETURNING id", n=name, s=status, o=seeder.org))


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog, two tenants, the rows of the docstring."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_mcpkg8"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                       "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))

    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org_a, "kg8-alpha"), (org_b, "kg8-beta")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"), {"id": oid, "s": slug})
    a, b = w._Seeder(eng, org_a), w._Seeder(eng, org_b)
    a.member(ME, ["feature:projects", "feature:email", "feature:crm"])
    a.member(OTHER, ["feature:projects", "feature:email"])
    a.member(ADMIN, ["feature:projects", "feature:crm", "admin:access:manage"])
    b.member(MEMBER_B, ["feature:projects"])

    rows = SimpleNamespace()
    open_p = _project(a, f"Open {TAG}", "org")
    private_p = _project(a, f"Private {TAG}", OTHER)
    rows.my_task = a.task(open_p[0], open_p[1], f"Alpha {WORD} plan")
    rows.private_task = a.task(private_p[0], private_p[1], f"Private {WORD} task")
    rows.my_mail = _mail(a, ME, f"My {WORD} mail")
    rows.their_mail = _mail(a, OTHER, f"Their {WORD} mail")
    rows.deal = _deal(a, f"Deal {WORD}")
    rows.company = str(a.one(
        "INSERT INTO crm_companies (name, organization_id) VALUES (:n,"
        " CAST(:o AS uuid)) RETURNING id", n=COMPANY, o=org_a))
    b_open = _project(b, f"Beta {TAG}", "org")
    rows.b_task = b.task(b_open[0], b_open[1], f"Beta {WORD} secret")

    world_ = SimpleNamespace(admin=eng, org=org_a, org_b=org_b, rows=rows, c={}, tok={})
    for name, seeder, member in (("read", a, ME), ("admin", a, ADMIN), ("b", b, MEMBER_B)):
        world_.c[name], world_.tok[name] = _connection(seeder, member, ("projects:read",))
    world_.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield world_

    eng.dispose()
    w._drop_database(admin_url, dedicated)


@pytest.fixture
def live_app(monkeypatch, world, redis_fake):
    """The real gateway app at ``agent_edge_gateway_url`` (EA3-20), with the CRM
    on, and room in each budget for a cold scratch database."""
    from gateway.main import app as gateway_app
    from gateway.retrieval import company

    settings = get_settings()
    for name, value in (
            ("agent_access_enabled", True), ("agent_access_orgs", "*"),
            ("agent_edge_signing_key", w.KEY), ("agent_edge_signing_key_previous", ""),
            ("agent_issuer", w.ISSUER), ("agent_resource", w.RESOURCE),
            ("agent_edge_gateway_url", "http://gateway.test"), ("agent_door_apps", "")):
        monkeypatch.setattr(settings, name, value)
    for name, value in (("crm_enabled", True), ("crm_orgs", "*"),
                        ("context_recency", False), ("find_orgs", ""),
                        ("graph_search_orgs", "")):
        monkeypatch.setattr(settings, name, value, raising=False)
    monkeypatch.setattr(company, "SOURCE_TIMEOUT_S", 30.0)
    monkeypatch.setattr(company, "TOTAL_BUDGET_S", 60.0)
    monkeypatch.setattr(gateway_client, "REQUEST_TIMEOUT_S", 60.0)
    monkeypatch.setattr(tools, "TOOL_TIMEOUT_S", 90.0)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", w.INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", "mcpwrites.test")
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    with gateway_client.use_transport(httpx.ASGITransport(app=warm(gateway_app))):
        try:
            yield world
        finally:
            invalidate_access()


@pytest.fixture
async def live(live_app):
    """:func:`live_app`, after one warm-up call (see ``test_mcp_edge_task_writes``)."""
    if not getattr(live_app, "warmed", False):
        r = await tw._send(live_app, "GET", "/projects/tree", signed="read")
        assert r.status_code == 200, r.text
        live_app.warmed = True
    return live_app


async def _call(world, name: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """One ``tools/call`` to the real edge, as connection *name*."""
    from agent_edge import app as edge_app_module

    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": tool, "arguments": arguments}}

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                base_url=w.ISSUER) as client:
            return await client.post("/mcp", content=json.dumps(message), headers={
                "authorization": f"Bearer {world.tok[name]}",
                "content-type": "application/json", "mcp-protocol-version": "2025-11-25"})

    async with tenant_engine_scope(world.app_dsn):
        r = await asyncio.create_task(go())
    assert r.status_code == 200, r.text
    return r.json()["result"]


def _ok(result: dict[str, Any]) -> dict[str, Any]:
    assert result["isError"] is False, result
    return result["structuredContent"]


def _ids(body: dict[str, Any]) -> set[str]:
    return {h["id"] for h in body["hits"]} | {h["id"] for h in body["related"]}


@pytest.fixture
def mail_and_crm_open(monkeypatch):
    """A stand-in for the scopes of MCP-P2a: the edge opens the mail and the
    CRM beside the tasks. The gateway still decides each record."""
    monkeypatch.setattr(agent_oauth, "search_apps_open",
                        lambda scopes: frozenset({"tasks", "email", "crm"}))


class TestCompanySearchThroughTheEdge:

    async def test_c1_the_member_finds_the_own_task_and_nothing_hidden(self, live):
        rows = live.rows
        body = _ok(await _call(live, "read", "search_company", {"query": WORD}))
        assert rows.my_task in _ids(body), body
        dumped = json.dumps(body)
        for hidden in (rows.private_task, rows.my_mail, rows.their_mail, rows.deal,
                       rows.company, rows.b_task):
            assert hidden not in dumped
        assert {h["app"] for h in body["hits"]} == {"tasks"}
        assert {"email", "crm", "people", "knowledge"} <= set(body["left_out"])
        assert "tasks" not in body["left_out"] and body["skipped"] == []

    async def test_c2_org_b_reads_only_its_own(self, live):
        rows = live.rows
        body = _ok(await _call(live, "b", "search_company", {"query": WORD}))
        assert rows.b_task in _ids(body), body
        dumped = json.dumps(body)
        for hidden in (rows.my_task, rows.private_task, rows.my_mail, rows.their_mail,
                       rows.deal):
            assert hidden not in dumped

    async def test_c3_with_the_mail_and_the_crm_open_the_member_still_decides(
            self, live, mail_and_crm_open):
        rows = live.rows
        body = _ok(await _call(live, "read", "search_company", {"query": WORD}))
        found = _ids(body)
        assert rows.my_task in found and rows.my_mail in found, body
        dumped = json.dumps(body)
        for hidden in (rows.private_task, rows.their_mail, rows.deal, rows.b_task):
            assert hidden not in dumped
        # The CRM access rule refused the member, so the CRM is skipped, and
        # an empty CRM answer cannot pass on a broken source.
        assert "crm" in body["skipped"], body
        admin = _ok(await _call(live, "admin", "search_company", {"query": WORD}))
        assert rows.deal in _ids(admin), admin


class TestGetEntityThroughTheEdge:

    async def test_c4_get_entity_sends_nothing_without_a_card_scope(self, live, monkeypatch):
        sent: list[str] = []
        real = gateway_client.get

        async def spy(key, caller, template, **kwargs):
            sent.append(template)
            return await real(key, caller, template, **kwargs)

        monkeypatch.setattr(tools, "gateway_get", spy)
        body = _ok(await _call(live, "read", "get_entity", {"name": COMPANY}))
        assert body["card"] is None and body["reason"] == "scope"
        assert "/search/names" not in sent
        assert live.rows.company not in json.dumps(body)

    async def test_c5_the_card_follows_the_member(self, live, monkeypatch, mail_and_crm_open):
        settings = get_settings()
        monkeypatch.setattr(settings, "find_orgs", "*", raising=False)
        monkeypatch.setattr(settings, "graph_search_orgs", "*", raising=False)
        rows = live.rows
        mine = _ok(await _call(live, "read", "get_entity", {"name": COMPANY}))
        assert mine["card"] is None and mine["reason"] == "not_one", mine
        assert rows.company not in json.dumps(mine)
        admin = _ok(await _call(live, "admin", "get_entity", {"name": COMPANY}))
        assert admin["card"] is not None, admin
        assert admin["card"]["record"]["id"] == rows.company
        assert admin["card"]["record"]["kind"] == "company"

    async def test_c6_the_card_mode_off_says_so(self, live, mail_and_crm_open):
        result = await _call(live, "admin", "get_entity", {"name": COMPANY})
        assert result["isError"] is True
        assert result["content"][0]["text"] == tools.TEXT_ENTITY_OFF
