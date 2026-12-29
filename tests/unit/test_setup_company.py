"""SH-12: the company list of Setup (``personalization.md`` §18.15).

Hermetic. The R8 half is ``test_setup_company_r8.py``, and it runs each SQL
check on real rows. This file proves the shape of the registry, the flag, who
sees a row, who may write, the books rule, and that no check reads content. The
rows of the connection registry are real ``Row`` objects of the console.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway import connect_surfaces, setup_org_store
from gateway import setup_company as sc
from gateway import setup_status as ss
from gateway.routes import integrations_connections as registry
from gateway.setup_company import Fact

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "workbench" / "control_plane" / "src" / "app"
ORG = "00000000-0000-0000-0000-0000000000a1"
ME = "admin@sh12.test"
IDS = ["co.profile", "co.members", "co.reporting_lines", "co.member_mailboxes",
       "co.crm", "co.website_form", "co.books", "co.documents"]
READ = "admin:members:read"
FIXES = ("admin:settings:manage", "admin:members:invite", "admin:members:manage",
         "admin:access:manage", "integrations:manage")
FEATURES = ("crm", "integrations", "knowledge", "people")


def _user(*perms: str, features: tuple[str, ...] = FEATURES) -> UserContext:
    return UserContext(
        email=ME, role=UserRole.EMPLOYEE, organization_id=ORG,
        access=build_access([*(f"feature:{f}" for f in features), *perms], roles=["x"]))


def _admin(**kw) -> UserContext:
    return _user(READ, *FIXES, **kw)


def _row(provider: str = "api:zoho_books", status: str = "connected", *, scope: str = "org",
         kind: str = "oauth", **more: object) -> registry.Row:
    return registry.Row(id="row:1", kind=kind, provider=provider, label="secret-label",
                        owning_app="integrations", scope=scope, status=status, **more)


def _link(status: str = "connected", kind: str | None = "tally", **more: object) -> registry.Row:
    detail = {"transport": "link"} | ({"connector_kind": kind} if kind is not None else {})
    return _row("mcp", status, kind="mcp", detail=detail, **more)


#: Each real flag that a row needs. ``True`` is a switch, and the rest are lists.
FLAGS = {"setup_health_orgs": ORG, "crm_enabled": True, "crm_orgs": ORG, "crm_forms_orgs": ORG,
         "api_connections_orgs": ORG, "link_connector_orgs": ORG, "knowledge_enabled": True,
         "knowledge_orgs": ORG, "knowledge_sources": ORG, "knowledge_source_google": ORG}


@pytest.fixture
def world(monkeypatch):
    """Every flow is on, by the real flags. ``facts``, ``choices``, ``rows`` and
    ``down`` are what the database and the connection registry answer."""
    state = SimpleNamespace(facts={}, choices={}, rows=[], down=[], crm_open=True,
                            mirror=False, asked=[], written=[], sources=None)
    for name, value in FLAGS.items():
        monkeypatch.setattr(get_settings(), name, value, raising=False)

    async def _facts(org, member, steps):
        assert (org, member) == (ORG, ME)
        state.asked += [s.id for s in steps]
        return ({s.id: state.facts.get(s.id, Fact()) for s in steps if sc._sql_of(s)},
                state.choices)

    async def _build(org, _user, *, sources=None):
        assert org == ORG
        state.sources = sources
        if isinstance(state.rows, Exception):
            raise state.rows
        return list(state.rows), list(state.down)

    async def _opens(_user):
        return state.crm_open

    async def _form(org):
        if isinstance(state.mirror, Exception):
            raise state.mirror
        from gateway.routes.crm.flags import forms_allowed

        return forms_allowed(org) and not state.mirror

    async def _choose(org, user, step, field, value):
        state.written.append((step.id, field, value))
        return {"id": step.id}

    monkeypatch.setattr(sc, "_sql_facts", _facts)
    monkeypatch.setattr(registry, "build_rows", _build)
    monkeypatch.setattr(connect_surfaces, "_crm_opens", _opens)
    monkeypatch.setitem(sc._FLOWS, "co.website_form", _form)
    monkeypatch.setattr(sc, "choose", _choose)
    return state


def _client(user: UserContext) -> TestClient:
    from gateway.routes import shell

    app = FastAPI()
    app.include_router(shell.router)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def _items(user: UserContext) -> dict[str, dict]:
    res = _client(user).get("/shell/setup/company")
    assert res.status_code == 200, res.text
    return {i["id"]: i for i in res.json()["items"]}


def _ahead(days: float) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).replace(microsecond=0).isoformat()


_SNOOZE = {"field": "snoozed_until", "value": _ahead(7)}


# ── The registry ────────────────────────────────────────────────────────────


def test_the_registry_holds_the_company_rows_of_the_spec() -> None:
    rows = ss.rows_of(ss.COMPANY)
    assert [(s.id, s.area, s.weight, s.fix_permission) for s in rows] == [
        ("co.profile", "company", 2, "admin:settings:manage"),
        ("co.members", "company", 5, "admin:members:invite"),
        ("co.reporting_lines", "company", 3, "admin:members:manage"),
        ("co.member_mailboxes", "communication", 3, None),
        ("co.crm", "sales", 5, "admin:access:manage"),
        ("co.website_form", "sales", 4, "admin:access:manage"),
        ("co.books", "finance", 5, "integrations:manage"),
        ("co.documents", "product_design", 3, None),
    ]
    assert len(ss.REGISTRY) == len(ss.rows_of(ss.START)) + len(rows)
    assert len({s.id for s in ss.REGISTRY}) == len(ss.REGISTRY)
    for s in rows:
        assert s.area in ss.AREAS and s.unlocks and s.needs == (), s.id
        assert s.permission is None and s.feature is None and s.offered is None, s.id
        # One way to know the fact, and no second query for a fact that a step has.
        assert sum(x is not None for x in (s.done_sql, s.same_as, s.reader)) == 1, s.id
        assert s.reader is None or s.reader in sc._READERS, s.id
    assert {s.id: s.same_as for s in rows if s.same_as} == {
        "co.profile": "org_profile", "co.members": "invite_team"}
    assert set(sc._FLOWS) <= {s.id for s in rows}


def test_each_area_of_the_pack_is_in_the_tuple() -> None:
    """The list of ``company_model.md`` §3.6. ONT-1c makes the pack itself the source."""
    spec = (_ROOT / "project-docs/specs/company_model.md").read_text(encoding="utf-8")
    table = spec[spec.index("### 3.6"):spec.index("**Links (examples).**")]
    names = re.findall(r"^\| ([A-Z][A-Za-z -]+?)(?: \(D263[^|]*)? \|", table, re.MULTILINE)
    ids = {n.lower().replace(" ", "_").replace("-", "_") for n in names if n != "Area"}
    assert len(ids) == 8 and set(ss.AREAS) == ids | {"company", "communication"}


def test_a_company_row_never_reaches_the_card_or_the_chat_view() -> None:
    """``GET /shell/setup`` and ``home_read`` both read ``setup_status``."""
    assert not {s.id for s in ss.visible_steps(ORG, ME)} & set(IDS)
    from gateway.routes.shell.prefs import setup_step_ids

    assert setup_step_ids() == {s.id for s in ss.rows_of(ss.START)}


@pytest.mark.parametrize("body", [
    {"key": "setup", "change": {"field": "skipped", "item": "co.books",
                                "value": "2026-11-02T10:00:00Z"}},
    {"key": "setup", "value": {"skipped": {"co.books": "2026-11-02T10:00:00Z"}}},
])
def test_the_member_store_refuses_a_company_id(body) -> None:
    assert _client(_admin()).put("/shell/feed/prefs", json=body).status_code == 422


def test_each_link_opens_a_real_page() -> None:
    org_tabs = (_WEB / "settings/organization/OrganizationAdmin.tsx").read_text(encoding="utf-8")
    crm = (_WEB / "crm/page.tsx").read_text(encoding="utf-8")
    links = {s.id: s.href for s in ss.rows_of(ss.COMPANY)}
    for item, href in links.items():
        if href is None:
            assert item == "co.member_mailboxes"
            continue
        path, _, query = href.partition("?")
        assert (_WEB / path.lstrip("/") / "page.tsx").is_file(), item
        tab = query.removeprefix("tab=")
        if path == "/settings/organization":
            assert f'id: "{tab}"' in org_tabs, item
        elif tab:
            assert f'view.tab === "{tab}"' in crm, item


# ── No check reads content ──────────────────────────────────────────────────

#: Each word of a check that is no SQL keyword: a table, a column of a count, a
#: date or a setting, or a name of the statement itself. A column that holds
#: content (an answer, a subject, a label, a deal name) is not in it. A new word
#: needs a reason.
_WORDS = {
    # tables
    "people", "app_user", "email_accounts", "crm_deals", "crm_settings", "crm_forms",
    "crm_form_submissions", "kb_sources", "integration_connections", "org_settings",
    # columns: ids, states, dates and settings
    "id", "organization_id", "manager_id", "status", "state", "employment_type", "email",
    "user_id", "created_at", "invited_at", "joined_at", "updated_at", "deleted_at",
    "discovered_at", "shared_since", "outcome", "form_id", "mode", "scope_kind", "provider", "key", "value",
    # names of the statement
    "n", "done_at", "have", "total", "attention", "live", "broken", "first_at", "m",
    "tally", "box", "member", "link", "deal", "form", "enquiry", "sent", "door",
}
_SQL_WORDS = {
    "select", "from", "where", "and", "or", "as", "in", "is",
    "not", "null", "with", "case", "when", "then", "else", "end",
    "count", "min", "filter", "exists", "distinct", "join", "on", "least",
    "lower", "coalesce", "cast", "nullif", "current_setting", "uuid", "true", "jsonb_typeof",
}


def test_no_check_reads_content_and_each_names_the_bound_org() -> None:
    for step in ss.rows_of(ss.COMPANY):
        sql = sc._sql_of(step)
        if sql is None:
            continue
        words = set(re.findall(r"[a-z_]+", re.sub(r"'[^']*'", "", sql.lower())))
        assert words - _SQL_WORDS - _WORDS == set(), step.id
        # Each table is read under the bound org, beside RLS.
        tables = re.findall(r"(?:FROM|JOIN) ([a-z_]+)", sql)
        real = [t for t in tables if (t in _WORDS and "_" in t) or t == "people"]
        bound = len(re.findall(r"organization_id = CAST\(NULLIF\(current_setting\('app.tenant_id'", sql))
        assert bound == len(real) > 0, step.id
    # The one JSON value is the setting "branding", and only the type of its logo.
    assert "jsonb_typeof(value->'logo')" in sc._sql_of(sc.company_item("co.profile"))


def test_the_org_store_is_one_merge_in_one_module() -> None:
    read, write = setup_org_store._READ_SQL, setup_org_store._write_sql()
    assert "app.tenant_id" in read and "app.tenant_id" in write
    assert "ON CONFLICT (organization_id, key) DO UPDATE" in write and "jsonb_set" not in write
    gateway = _ROOT / "apps/services/gateway/gateway"
    users = {p.name for p in gateway.rglob("*.py")
             if "ORG_SETUP_KEY" in p.read_text(encoding="utf-8")}
    assert users == {"setup_org_store.py"}
    for base in ("apps", "packages"):
        for p in (_ROOT / base).rglob("*.py"):
            src = p.read_text(encoding="utf-8")
            assert not re.search(r"(?:save|load)_org_setting\(\s*[\"']setup[\"']", src), p


def test_the_route_holds_no_sql_and_no_connection_query() -> None:
    src = Path(sc.__file__).read_text(encoding="utf-8").split('"""', 2)[2]
    for word in ("SELECT", "integration_connections WHERE", "FROM ", "credentials"):
        assert word not in src, word


# ── The flag and the order of refusals ──────────────────────────────────────


def test_the_flag_is_off_by_default_and_has_one_reader(monkeypatch) -> None:
    from acb_common.flag_registry import FlagRegistry
    from gateway.flag_reload import reloadable

    assert FlagRegistry.model_fields["setup_health_orgs"].default == ""
    assert reloadable("SETUP_HEALTH_ORGS")
    for value, on in (("", False), (ORG.upper(), True), (f"x, {ORG}", True), ("*", True), ("x", False)):
        monkeypatch.setattr(get_settings(), "setup_health_orgs", value, raising=False)
        assert sc.setup_health_on(ORG) is on, value
    monkeypatch.setattr(get_settings(), "setup_health_orgs", "*", raising=False)
    assert sc.setup_health_on(None) is False
    readers = {p.name for base in ("apps", "packages") for p in (_ROOT / base).rglob("*.py")
               if '"setup_health_orgs"' in p.read_text(encoding="utf-8")}
    assert readers == {"setup_company.py"}


def _both(user: UserContext, item: str = "co.crm") -> tuple[int, int]:
    client = _client(user)
    return (client.get("/shell/setup/company").status_code,
            client.put(f"/shell/setup/company/{item}", json=_SNOOZE).status_code)


def test_a_dark_org_and_an_agent_get_404_before_any_read(world, monkeypatch) -> None:
    agent = _admin()
    object.__setattr__(agent, "agent", SimpleNamespace(name="x"))
    assert _both(agent) == (404, 404)
    monkeypatch.setattr(get_settings(), "setup_health_orgs", "", raising=False)
    assert _both(_admin()) == (404, 404)
    # A member learns nothing from the refusal either.
    assert _both(_user()) == (404, 404)
    assert _client(_admin()).put("/shell/setup/company/co.crm", content=b"{").status_code == 404
    assert world.asked == [] and world.written == [] and world.sources is None


def test_a_member_gets_403(world) -> None:
    assert _both(_user(*FIXES)) == (403, 403)
    assert world.asked == [] and world.written == []


def test_a_write_without_the_fix_permission_gets_403(world) -> None:
    """Each item, with every permission but its own. An item with no fix
    permission needs ``admin:settings:manage``."""
    for step in ss.rows_of(ss.COMPANY):
        needed = step.fix_permission or "admin:settings:manage"
        lacks = _user(READ, *(p for p in FIXES if p != needed))
        path = f"/shell/setup/company/{step.id}"
        assert _client(lacks).put(path, json=_SNOOZE).status_code == 403, step.id
        assert world.written == [], step.id
        assert _client(_user(READ, needed)).put(path, json=_SNOOZE).status_code == 200, step.id
        world.written.clear()


def test_a_write_names_a_known_item_that_shows(world) -> None:
    client = _client(_admin())
    for item in ("nope", "invite_team", "connect_email"):
        assert client.put(f"/shell/setup/company/{item}", json=_SNOOZE).status_code == 404, item
    world.crm_open = False
    assert client.put("/shell/setup/company/co.crm", json=_SNOOZE).status_code == 404
    # The refusal of the item comes before the refusal of the body.
    assert client.put("/shell/setup/company/co.crm", json={"field": "x"}).status_code == 404
    assert _client(_admin(features=("crm",))).put(
        "/shell/setup/company/co.books", json=_SNOOZE).status_code == 404
    assert world.written == []


@pytest.mark.parametrize("body", [
    {}, [], None, "x",
    {"field": "snoozed_until"},                                 # no value
    {"field": "hidden_at", "value": None},
    {"field": "skipped", "value": "2026-11-02T10:00:00Z"},      # the server writes the time
    {"field": "skipped", "value": None},
    {"field": "skipped", "value": 1},
    {"field": "snoozed_until", "value": True},
    {"field": "snoozed_until", "value": "2027-11-02T10:00:00"},  # no offset
    {"field": "snoozed_until", "value": _ahead(-1)},
    {"field": "snoozed_until", "value": _ahead(367)},
    {"field": "snoozed_until", "value": _ahead(7).replace("T", "\0")},
    {"field": "skipped", "value": True, "by": "other@sh12.test"},
    {"field": "skipped", "value": True, "org": ORG},
])
def test_a_bad_body_gets_422(world, body) -> None:
    res = _client(_admin()).put("/shell/setup/company/co.crm", json=body)
    assert res.status_code == 422, res.text
    assert world.written == []


def test_a_body_that_is_no_json_or_too_long_gets_422(world) -> None:
    client = _client(_admin())
    good = json.dumps(_SNOOZE).encode()
    assert client.put("/shell/setup/company/co.crm", content=good + b" " * 100).status_code == 200
    world.written.clear()
    for raw in (b"{", b"\xff", good + b" " * 5_000):
        assert client.put("/shell/setup/company/co.crm", content=raw).status_code == 422
    assert world.written == []


def test_the_good_bodies_are_saved(world) -> None:
    client, at = _client(_admin()), _ahead(365)
    for field, value in (("snoozed_until", at), ("snoozed_until", None),
                         ("skipped", True), ("skipped", False)):
        res = client.put("/shell/setup/company/co.crm", json={"field": field, "value": value})
        assert res.status_code == 200, res.text
    assert world.written == [("co.crm", "snoozed_until", at), ("co.crm", "snoozed_until", None),
                             ("co.crm", "skipped", True), ("co.crm", "skipped", False)]


def test_a_fault_gives_503_and_never_an_empty_list(world, monkeypatch) -> None:
    async def _boom(*_a):
        raise RuntimeError("db secret")

    monkeypatch.setattr(sc, "_sql_facts", _boom)
    monkeypatch.setattr(sc, "choose", _boom)
    client = _client(_admin())
    for res in (client.get("/shell/setup/company"),
                client.put("/shell/setup/company/co.crm", json=_SNOOZE)):
        assert res.status_code == 503 and "secret" not in res.text


# ── Who sees a row ──────────────────────────────────────────────────────────


def test_an_admin_sees_each_row_in_the_order_of_the_registry(world) -> None:
    got = _items(_admin())
    assert list(got) == IDS
    assert {i["status"] for i in got.values()} == {"open"}
    assert all(i["can_fix"] and i["can_snooze"] for i in got.values())
    assert {k: v["href"] for k, v in got.items()} == {
        s.id: s.href for s in ss.rows_of(ss.COMPANY)}
    assert got["co.crm"] == {
        "id": "co.crm", "app": "crm", "area": "sales",
        "unlocks": "Your pipeline, and the deals that went quiet", "needs": [], "weight": 5,
        "status": "open", "done_at": None, "attention": False,
        "fix_permission": "admin:access:manage", "can_fix": True, "can_snooze": True,
        "href": "/crm"}
    assert world.sources == {"registry", "mcp"}


def test_an_admin_whom_the_crm_refuses_gets_no_crm_row(world) -> None:
    """The gate of the router, and the feature on its own: the gate alone passes
    any holder of ``admin:access:manage``."""
    world.crm_open = False
    assert [i for i in IDS if i not in _items(_admin())] == ["co.crm", "co.website_form"]
    world.crm_open = True
    no_crm = _items(_admin(features=("integrations", "knowledge")))
    assert [i for i in IDS if i not in no_crm] == ["co.crm", "co.website_form"]


def test_the_crm_rows_ask_the_gate_of_the_router(monkeypatch) -> None:
    import asyncio

    from gateway.routes.crm import access

    for name, raised in {"yes": None, "refused": HTTPException(403),
                         "fault": RuntimeError("db")}.items():
        async def _gate(_user, raised=raised):
            if raised:
                raise raised

        monkeypatch.setattr(access, "require_crm_access", _gate)
        assert asyncio.run(sc._crm_opens(_admin())) is (name == "yes"), name


def test_a_viewer_with_no_integrations_feature_gets_no_books_row(world) -> None:
    got = _items(_admin(features=("crm", "knowledge", "people")))
    assert [i for i in IDS if i not in got] == ["co.books"]
    assert world.sources is None  # and nobody read the connections


def test_a_viewer_with_no_knowledge_feature_gets_no_documents_row(world) -> None:
    got = _items(_admin(features=("crm", "integrations", "people")))
    assert [i for i in IDS if i not in got] == ["co.documents"]


def test_a_manager_sees_rows_with_no_link(world) -> None:
    """The built-in role ``manager`` reads the members and holds no fix."""
    got = _items(_user(READ))
    assert list(got) == IDS
    for item in ("co.profile", "co.members", "co.reporting_lines", "co.crm",
                 "co.website_form", "co.books"):
        assert (got[item]["can_fix"], got[item]["href"]) == (False, None), item
        assert got[item]["fix_permission"], item
    # Each member connects their own source, so this link stays.
    assert (got["co.documents"]["can_fix"], got["co.documents"]["href"]) == (
        True, "/knowledge/sources")
    assert not any(i["can_snooze"] for i in got.values())


def test_the_chart_link_needs_the_feature_of_its_page(world) -> None:
    got = _items(_admin(features=("crm",)))["co.reporting_lines"]
    assert (got["can_fix"], got["href"]) == (True, None)


# ── The fix flow ────────────────────────────────────────────────────────────

#: The flags that hide each row when they are off, and if a done row then stays.
OFF = [
    (("crm_enabled",), ["co.crm", "co.website_form"], False),
    (("crm_orgs",), ["co.crm", "co.website_form"], False),
    (("crm_forms_orgs",), ["co.website_form"], True),
    (("api_connections_orgs", "link_connector_orgs"), ["co.books"], True),
    (("knowledge_source_google",), ["co.documents"], True),
    (("knowledge_sources",), ["co.documents"], False),
    (("knowledge_orgs",), ["co.documents"], False),
]


@pytest.mark.parametrize(("flags", "gone", "stays"), OFF)
def test_a_flow_that_is_off_hides_an_open_row(world, monkeypatch, flags, gone, stays) -> None:
    """A done row stays with no link while its app still opens. An app that is
    off for the org answers 404, so there no row stays."""
    for name in flags:
        monkeypatch.setattr(get_settings(), name, False if FLAGS[name] is True else "", raising=False)
    assert [i for i in IDS if i not in _items(_admin())] == gone
    client = _client(_admin())
    for item in gone:
        assert client.put(f"/shell/setup/company/{item}", json=_SNOOZE).status_code == 404
    world.facts = dict.fromkeys(IDS, Fact(done=True, attention=True))
    world.rows = [_row(status="needs_reconnect")]
    got = _items(_admin())
    assert [i for i in IDS if i not in got] == ([] if stays else gone)
    for item in gone if stays else []:
        assert (got[item]["status"], got[item]["href"]) == ("done", None)
        assert client.put(f"/shell/setup/company/{item}", json=_SNOOZE).status_code == 200


def test_a_read_that_failed_keeps_the_row_when_its_flow_is_off(world, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "crm_forms_orgs", "", raising=False)
    world.facts = {"co.website_form": Fact(failed=True)}
    got = _items(_admin())["co.website_form"]
    assert (got["status"], got["href"]) == ("unknown", None)
    res = _client(_admin()).put("/shell/setup/company/co.website_form", json=_SNOOZE)
    assert res.status_code == 503 and world.written == []


def test_one_books_flow_is_enough(world, monkeypatch) -> None:
    for name in ("api_connections_orgs", "link_connector_orgs"):
        with monkeypatch.context() as one:
            one.setattr(get_settings(), name, "", raising=False)
            assert "co.books" in _items(_admin()), name


def test_a_mirror_org_gets_no_form_row(world) -> None:
    world.mirror = True
    assert [i for i in IDS if i not in _items(_admin())] == ["co.website_form"]


def test_a_mode_that_did_not_read_gives_unknown(world) -> None:
    world.mirror = RuntimeError("db")
    got = _items(_admin())
    assert got["co.website_form"]["status"] == "unknown" and got["co.website_form"]["href"] is None
    assert got["co.crm"]["status"] == "open"
    res = _client(_admin()).put("/shell/setup/company/co.website_form", json=_SNOOZE)
    assert res.status_code == 503 and world.written == []


# ── The books ───────────────────────────────────────────────────────────────

BOOKS = {
    "zoho books": (_row(), "done", False),
    "zoho books that needs a new sign-in": (_row(status="needs_reconnect"), "done", True),
    "zoho books with no template": (_row(status="error"), "done", True),
    "tally": (_link(), "done", False),
    "an old tally row with no kind": (_link(kind=None), "done", False),
    "business central": (_link(kind="Business-Central "), "done", False),
    "tally with its computer off": (_link("error", last_error="link_no_poll"), "done", True),
    "a link that somebody revoked": (
        _link("needs_reconnect", last_error="link_revoked"), "done", True),
    "a pairing with its first poll": (
        _link("needs_reconnect", link_first_poll_at="2026-12-01T00:00:00+00:00"), "done", False),
    "a pairing with no poll": (_link("needs_reconnect"), "open", False),
    "a link of another kind": (_link(kind="forge"), "open", False),
    "a disabled link": (_link("disconnected"), "open", False),
    "disconnected books": (_row(status="disconnected"), "open", False),
    "books of one member": (_row(scope="member"), "open", False),
    "another api": (_row("api:zoho_crm"), "open", False),
    "another mcp server": (
        _row("mcp", kind="mcp", detail={"transport": "http"}), "open", False),
}


@pytest.mark.parametrize("name", list(BOOKS))
def test_the_books_are_done_when_somebody_finished_a_connection(world, name) -> None:
    row, status, attention = BOOKS[name]
    world.rows = [row]
    got = _items(_admin())
    assert (got["co.books"]["status"], got["co.books"]["attention"]) == (status, attention)
    assert "secret-label" not in repr(got)


def test_one_healthy_connection_needs_no_attention(world) -> None:
    world.rows = [_row(status="needs_reconnect"), _link()]
    assert _items(_admin())["co.books"]["attention"] is False


@pytest.mark.parametrize("source", ["registry", "mcp"])
def test_a_source_that_failed_reads_unknown_and_never_open(world, source) -> None:
    world.down = [source]
    got = _items(_admin())
    assert got["co.books"]["status"] == "unknown"
    assert got["co.crm"]["status"] == "open"
    world.rows = [_link()]  # the other source answered with books
    assert _items(_admin())["co.books"]["status"] == "done"


def test_a_fault_of_the_registry_costs_the_books_row_only(world) -> None:
    world.rows = RuntimeError("down")
    got = _items(_admin())
    assert [i for i in IDS if got[i]["status"] == "unknown"] == ["co.books"]


# ── The states ──────────────────────────────────────────────────────────────


def test_done_wins_then_skipped_then_snoozed(world) -> None:
    end, at = _ahead(30), "2026-12-01T10:00:00+00:00"
    who = {"by": "other@sh12.test", "at": at}
    both = {"skipped_at": at, "snoozed_until": end, **who}
    world.facts = {"co.profile": Fact(done=True, done_at=at)}
    world.choices = {
        "co.profile": both, "co.members": both, "co.crm": {"snoozed_until": end, **who},
        "co.website_form": {"snoozed_until": _ahead(-1), **who},
        "co.books": {"skipped_at": None, "snoozed_until": None, **who},
        "co.documents": {"skipped_at": 7, "snoozed_until": "soon", "by": 5},
    }
    got = _items(_admin())
    chosen = {i: {k: got[i][k] for k in ("status", "skipped_at", "snoozed_until", "by", "at")
                  if k in got[i]} for i in IDS}
    assert chosen["co.profile"] == {"status": "done"}
    assert chosen["co.members"] == {"status": "skipped", "skipped_at": at, **who}
    assert chosen["co.crm"] == {"status": "open", "snoozed_until": end, **who}
    for item in ("co.website_form", "co.books", "co.documents", "co.member_mailboxes"):
        assert chosen[item] == {"status": "open"}, item


def test_a_choice_that_did_not_read_gives_unknown_and_never_open(world) -> None:
    world.choices = None
    world.facts = {"co.profile": Fact(done=True)}
    got = _items(_admin())
    assert got["co.profile"]["status"] == "done"
    assert {got[i]["status"] for i in IDS[1:]} == {"unknown"}


def test_a_failed_check_reads_unknown(world) -> None:
    world.facts = {"co.crm": Fact(failed=True)}
    got = _items(_admin())
    assert [i for i in IDS if got[i]["status"] == "unknown"] == ["co.crm"]


def test_the_counts_and_the_live_form_ride_on_the_row(world) -> None:
    world.facts = {"co.member_mailboxes": Fact(have=2, total=5), "co.website_form": Fact(live=True)}
    got = _items(_admin())
    assert (got["co.member_mailboxes"]["have"], got["co.member_mailboxes"]["total"]) == (2, 5)
    assert got["co.website_form"]["live"] is True and "have" not in got["co.website_form"]
