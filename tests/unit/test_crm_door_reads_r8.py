"""R8: the CRM reads for the scripts of the chat, through the sandbox door
(CRX rung 5f).

Spec: ``project-docs/specs/crm_complete.md`` §7a, "5f", and
``project-docs/specs/agent_sandbox.md`` §12.2 decision 2.

The six rows of 5f are the funnel and the list of one drop (4c), the lead
pipelines, the two journeys (5a) and the aggregate. Each test calls them
through the REAL door as the NOBYPASSRLS role: the real ``mint`` and
``lookup``, the real CRM router, and ``SandboxDoorLimits``. Redis is the
stand-in of the door kit. The database is a promoted catalog of its own.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import sandbox_capabilities
from acb_common import get_settings
from sqlalchemy import text

from tests.unit import _branch_zero_tripwire as tripwire
from tests.unit import _r8_lists as r8_lists
from tests.unit import _sandbox_door_kit as kit
from tests.unit.r8_roles import alter_role
from tests.unit.test_crm_funnel_v2_r8 import World, statements
from tests.unit.test_crm_questions_r8 import mirror, module_row, records
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE
from tests.unit.test_sandbox_capability import _gateway, _scoped, _Seeder
from tests.unit.test_sandbox_door_timeline_mail_r8 import _URL

# Without the gate the suite ERRORS where no ladder URL is set (deploy.yml).
pytestmark = _DB_GATE

_APP_ROLE = "acb_app_crmdoor"
_APP_PW = "crmdoor_scratch_pw"
#: A fresh suffix for each run, so a rerun never meets the rows of a first try.
_RUN = uuid.uuid4().hex[:8]
DOMAIN = "crmdoor.test"
REP, NOBODY, REP_B = (f"{n}-{_RUN}@{DOMAIN}" for n in ("rep", "nobody", "rep-b"))

#: The flag of each read that has one. The CRM itself is dark behind CRM_ORGS.
_FLAGS = {"funnel": "crm_funnel_orgs", "dropped": "crm_funnel_orgs",
          "lead_journey": "crm_journey_strip_orgs", "deal_journey": "crm_journey_strip_orgs"}

#: What a script may read of one record of a drop: the columns of the screen.
RECORD_KEYS = {
    "id", "kind", "name", "owner_email", "stage", "state", "lost_reason", "idle_days",
    "idle", "estimated", "entered_at", "deal_id", "deal_name",
}
#: What a script may read of one item of a journey: what the strip shows.
ITEM_KEYS = {
    "kind", "half", "stage", "gone", "at", "seconds", "basis", "note", "now", "outcome",
    "lost_reason", "reopened",
}


def _fill(world: World, seed: _Seeder, org: str) -> SimpleNamespace:
    """One Native CRM: a lead that became a deal, and a deal pipeline that a
    lead pipeline feeds. The lead has a touch and the module has spellings."""
    mirror(seed_engine(seed), org, [module_row("Invoices", custom=False)], mode="native")
    for kind, won in (("lead", "Qualified"), ("deal", "Closed Won")):
        lost = "Lost" if kind == "lead" else "Closed Lost"
        world.stage(won, 50, "won", kind, org)
        world.stage(lost, 60, "lost", kind, org)
    world.stage("Meet", 1, org=org)
    world.stage("Enquiry", 1, kind="lead", org=org)
    machines = world.pipeline("Machines", ["Meet"], org=org)
    website = world.pipeline("Website", ["Enquiry"], "lead", machines, org=org)
    lead = world.lead("Lead one", "Enquiry 1 > Won 3", website, org=org, owner=REP)
    deal = world.deal("Deal one", "Meet 3 > Lost 9", machines, org=org, lead=lead, owner=REP)
    world.one("UPDATE crm_leads SET converted_deal_id = CAST(:d AS uuid), converted_at = now(), "
              "first_touch = CAST(:t AS jsonb), latest_touch = CAST(:t AS jsonb) "
              "WHERE id = CAST(:l AS uuid)",
              d=deal, l=lead, t='{"source": "SECRET-TOUCH", "landing_url": "SECRET-TOUCH"}')
    for n in range(60):
        world.deal(f"Drop {n}", "Meet 3 > Lost 9", machines, org=org)
    records(seed_engine(seed), org, "Invoices", [
        {"Name": f"INV-{i}", "Circle": word} for i, word in enumerate(("Mumbai", "Mumbai", "MUM", "Pune"))])
    world.one("INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source, "
              "provider_api_name, position, visible) VALUES (CAST(:o AS uuid), "
              "'module:Invoices', 'Circle', 'Circle', 'text', 'zoho', 'Circle', 0, true)", o=org)
    return SimpleNamespace(machines=machines, website=website, lead=lead, deal=deal,
                           meet=world.stage_id("Meet", "deal", org))


def seed_engine(seed: _Seeder) -> Any:
    return SimpleNamespace(admin_engine=seed.engine)


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog, two organizations with a CRM, and a
    NOBYPASSRLS app role."""
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_crmdoor"
    _clone_promoted_database(admin_url, dedicated)
    ded_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_url, future=True)
    with create_engine(ded_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
            f"rolname='{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                   f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))
    orgs = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, name in zip(orgs, ("a", "b"), strict=True):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :slug, :slug)"),
                      {"id": oid, "slug": f"crmdoor-{name}-{_RUN}"})
    crm = World(SimpleNamespace(admin_engine=eng, org_a=orgs[0], org_b=orgs[1]))
    seeds = [_Seeder(eng, org) for org in orgs]
    seeds[0].member(REP, ["feature:crm"])
    seeds[0].member(NOBODY, ["feature:projects"])
    seeds[1].member(REP_B, ["feature:crm"])
    out = SimpleNamespace(
        admin=eng, crm=crm, org_a=orgs[0], org_b=orgs[1],
        a=_fill(crm, seeds[0], orgs[0]), b=_fill(crm, seeds[1], orgs[1]),
        app_dsn=admin_url.set(database=dedicated, username=_APP_ROLE, password=_APP_PW)
        .render_as_string(hide_password=False),
    )
    yield out
    eng.dispose()
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        c.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                       "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": dedicated})
        c.execute(text(f'DROP DATABASE IF EXISTS "{dedicated}"'))
    maint.dispose()


@pytest.fixture
def door(monkeypatch: pytest.MonkeyPatch, world: Any):
    """The real door, with each flag on. A test may turn one off."""
    from acb_auth import access as access_module
    from acb_auth import deps
    from acb_auth.access import invalidate as invalidate_access
    from acb_common import tenant_redis

    settings = get_settings()
    for flag in ("sandbox_door_orgs", "crm_orgs", "crm_funnel_orgs", "crm_journey_strip_orgs",
                 "crm_questions_orgs", "crm_catalogue_orgs", "crm_mirror_orgs"):
        monkeypatch.setattr(settings, flag, "*", raising=False)
    monkeypatch.setattr(settings, "self_serve_signup_enabled", "")
    monkeypatch.setattr(settings, "crm_enabled", True)
    monkeypatch.setattr(settings, "crm_mirror", True, raising=False)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: store)
    store = kit.FakeRedis()
    armed = tripwire.arm(monkeypatch, deps)

    async def mint(member: str = REP, org: str = "") -> str:
        made = await _scoped(world, lambda: sandbox_capabilities.mint(
            org=org or world.org_a, member=member, run_id=f"run-{uuid.uuid4().hex[:8]}",
            thread_id=f"thread-{_RUN}", phase="run", read_scopes=("crm:read",)))
        return made.token

    async def send(token: str, path: str, method: str = "GET") -> Any:
        import httpx

        async def go() -> Any:
            transport = httpx.ASGITransport(app=_gateway(armed))
            async with httpx.AsyncClient(transport=transport, base_url="http://gw") as client:
                return await client.request(method, path,
                                            headers={"X-Sandbox-Capability": token})

        return await _scoped(world, go)

    def rule(sql: str, org: str = "", **params: Any) -> None:
        world.crm.one(f"UPDATE crm_settings SET {sql} WHERE organization_id = "
                      "CAST(:o AS uuid)", o=org or world.org_a, **params)

    try:
        yield SimpleNamespace(world=world, mint=mint, send=send, rule=rule, settings=settings)
    finally:
        rule("mode = 'native', access = 'everyone'")
        invalidate_access()
    tripwire.assert_clean()


def paths(seed: SimpleNamespace) -> dict[str, str]:
    """The six reads of 5f, for the CRM *seed*."""
    return {
        "funnel": f"/crm/reports/funnel/v2?pipeline={seed.machines}",
        "dropped": f"/crm/reports/funnel/v2/dropped?pipeline={seed.machines}&step={seed.meet}",
        "lead_pipelines": "/crm/reports/lead-pipelines",
        "lead_journey": f"/crm/leads/{seed.lead}/journey",
        "deal_journey": f"/crm/deals/{seed.deal}/journey",
        "aggregate": "/crm/aggregate?entity=deals&measure=count&group_by=status",
    }


NAMES = tuple(paths(SimpleNamespace(machines="", meet="", lead="", deal="")))


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_door_reads_r8.py" in r8_lists.must_run()


def test_the_app_role_has_no_bypassrls(world: Any) -> None:
    from sqlalchemy import create_engine

    eng = create_engine(world.app_dsn)
    try:
        with eng.connect() as c:
            row = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles "
                                 "WHERE rolname = current_user")).first()
    finally:
        eng.dispose()
    assert row is not None and not row[0] and not row[1]


# ── Who reads ───────────────────────────────────────────────────────────────


async def test_a_member_of_the_crm_reads_each_of_the_six(door: Any) -> None:
    """Mutation: drop ``sandbox=True`` from one of the six rows -> red."""
    seed = door.world.a
    token = await door.mint()
    got = {}
    for name, path in paths(seed).items():
        answer = await door.send(token, path)
        assert answer.status_code == 200, (name, answer.text)
        got[name] = answer.json()
    assert got["funnel"]["entered"] == 61
    assert got["dropped"]["total"] == 61
    assert [p["id"] for p in got["lead_pipelines"]["pipelines"] if p["id"] == seed.website]
    assert got["deal_journey"]["lead"]["id"] == seed.lead
    assert got["lead_journey"]["items"] == got["deal_journey"]["items"]
    assert got["aggregate"]["total"] == 61


@pytest.mark.parametrize("name", NAMES)
async def test_a_member_with_no_crm_access_gets_403(door: Any, name: str) -> None:
    """Done-when of 5f. Mutation: read as the org of the row, with no member."""
    answer = await door.send(await door.mint(NOBODY), paths(door.world.a)[name])
    assert answer.status_code == 403, answer.text


@pytest.mark.parametrize("name", NAMES)
async def test_the_access_rule_of_the_crm_binds_a_script_too(door: Any, name: str) -> None:
    """A member with ``feature:crm`` that the rule of the org leaves out."""
    door.rule("access = 'admins'")
    answer = await door.send(await door.mint(), paths(door.world.a)[name])
    assert answer.status_code == 403, answer.text


async def test_a_record_of_another_organization_is_404(door: Any) -> None:
    token = await door.mint()
    theirs = paths(door.world.b)
    for name in ("funnel", "dropped", "lead_journey", "deal_journey"):
        answer = await door.send(token, theirs[name])
        assert answer.status_code == 404, (name, answer.text)
    # The two reads with no id count the own records only.
    door.world.crm.deal("Only in B", "Meet 1", door.world.b.machines, org=door.world.org_b)
    total = (await door.send(token, theirs["aggregate"])).json()["total"]
    assert total == 61
    lists = (await door.send(token, theirs["lead_pipelines"])).json()["pipelines"]
    assert door.world.b.website not in [p["id"] for p in lists]


# ── The flags ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("orgs", ["", "another"])
async def test_the_flag_of_the_screen_is_the_flag_of_the_script(
        door: Any, name: str, orgs: str) -> None:
    """404 for an org off the flag of the read, and off ``CRM_ORGS``."""
    token = await door.mint()
    value = door.world.org_b if orgs else ""
    setattr(door.settings, _FLAGS.get(name, "crm_orgs"), value)
    if name not in _FLAGS:
        door.settings.crm_enabled = False
    answer = await door.send(token, paths(door.world.a)[name])
    assert answer.status_code == 404, answer.text


@pytest.mark.parametrize("name", NAMES)
async def test_a_dark_door_is_401(door: Any, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    token = await door.mint()
    monkeypatch.setattr(door.settings, "sandbox_door_orgs", "")
    assert (await door.send(token, paths(door.world.a)[name])).status_code == 401


async def test_a_mirror_crm_is_409(door: Any) -> None:
    token = await door.mint()
    door.rule("mode = 'mirror'")
    for name in ("funnel", "dropped", "lead_journey", "deal_journey"):
        answer = await door.send(token, paths(door.world.a)[name])
        assert answer.status_code == 409, (name, answer.text)


# ── What a script may not do ────────────────────────────────────────────────


def _writes(seen: list[str]) -> list[str]:
    """The statements on a CRM table that change a row, or lock one."""
    return [s for s in seen if "crm_" in s
            and any(w in s.upper() for w in ("INSERT INTO", "UPDATE CRM", "DELETE FROM",
                                             "FOR UPDATE"))]


async def test_no_read_of_a_script_writes_a_row(door: Any) -> None:
    """The aggregate of a person keeps the spellings of a filter as a fact of the
    org (``_seed_aliases``). A script writes none.

    Mutation: drop ``_AT_THE_DOOR`` from ``_seed_aliases`` -> red."""
    word = "/crm/aggregate?entity=module:Invoices&measure=count&field.Circle=mumbai"
    token = await door.mint()
    with statements() as seen:
        for path in (*paths(door.world.a).values(), word):
            answer = await door.send(token, path)
            assert answer.status_code == 200, (path, answer.text)
    assert answer.json()["total"] == 3, "two spellings, so a person would leave a fact"
    assert _writes(seen) == []
    # Non-vacuity: the same read by a person does write the fact.
    from gateway.routes.crm import aggregate

    calls: list[Any] = []

    async def note(_db: Any, _org: str, _row: str, _bucket: str, name: str, _v: Any) -> None:
        calls.append(name)

    from gateway.crm_sync import runs
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runs, "merge_cursor_entry", note)
        patch.setattr(aggregate, "_AT_THE_DOOR",
                      SimpleNamespace(get=lambda: False, set=lambda _v: None,
                                      reset=lambda _t: None))
        assert (await door.send(token, word)).status_code == 200
    assert calls == ["Invoices.Circle.Mumbai"], "the test no longer reaches the write"


async def test_a_script_takes_no_long_read(door: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The long read holds a slot that people share.

    Mutation: pass ``long_read`` on at the door -> red."""
    from gateway.routes.crm import aggregate

    monkeypatch.setattr(door.settings, "crm_long_read_orgs", "*", raising=False)

    def refuse(*_a: Any) -> Any:
        raise AssertionError("a script took the slot of the long reads")

    monkeypatch.setattr(aggregate, "long_read_slot", refuse)
    answer = await door.send(await door.mint(),
                             paths(door.world.a)["aggregate"] + "&long_read=true")
    assert answer.status_code == 200, answer.text


async def test_a_slow_read_of_a_script_is_never_told_of_the_long_read(
        door: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The answer that is too slow offers ``long_read`` to a person only.

    Mutation: offer it at the door too -> red."""
    from gateway.routes.crm import aggregate

    monkeypatch.setattr(aggregate, "long_read_allowed", lambda _org: True)
    monkeypatch.setattr(aggregate, "current_tenant", lambda: "org")

    async def compute(*_a: Any, **kw: Any) -> Any:
        return kw["timed_out"]

    monkeypatch.setattr(aggregate, "_compute", compute)

    async def told(script: bool) -> bool:
        token = aggregate._AT_THE_DOOR.set(script)
        try:
            got = await aggregate.compute("deals", params=None)
        finally:
            aggregate._AT_THE_DOOR.reset(token)
        return "long_read" in got

    assert (await told(False), await told(True)) == (True, False)


async def test_the_list_of_a_drop_and_a_journey_hold_the_columns_of_the_screen(
        door: Any) -> None:
    """An exact list, so a new column of the answer asks if a script may read it."""
    token = await door.mint()
    ask = paths(door.world.a)
    drop = (await door.send(token, ask["dropped"])).json()
    assert set(drop) == {"step", "label", "total", "page", "page_size", "rows"}
    assert all(set(row) == RECORD_KEYS for row in drop["rows"])
    for name in ("lead_journey", "deal_journey"):
        walk = (await door.send(token, ask[name])).json()
        assert set(walk) == {"lead", "deal", "items"}
        assert set(walk["lead"]) == set(walk["deal"]) == {"id", "name"}
        assert walk["items"] and all(set(i) == ITEM_KEYS for i in walk["items"])


async def test_no_answer_holds_the_touch_of_a_lead(door: Any) -> None:
    token = await door.mint()
    for name, path in paths(door.world.a).items():
        assert "SECRET-TOUCH" not in (await door.send(token, path)).text, name


async def test_the_aggregate_cannot_group_by_the_touch_or_a_form(door: Any) -> None:
    token = await door.mint()
    for ask in ("entity=leads&measure=count&group_by=first_touch",
                "entity=leads&measure=count&group_field=first_touch",
                "entity=leads&measure=count&field.first_touch=SECRET-TOUCH",
                "entity=forms&measure=count", "entity=form_submissions&measure=count"):
        answer = await door.send(token, f"/crm/aggregate?{ask}")
        assert answer.status_code in (404, 422), (ask, answer.text)
        assert "landing_url" not in answer.text


async def test_the_size_of_an_answer_is_bounded(door: Any) -> None:
    """A page of a drop is 50 rows, and 100 at most. A bad ``page_size`` is a 422."""
    token = await door.mint()
    ask = paths(door.world.a)
    for more, size, rows in (("", 50, 50), ("&limit=100", 50, 50), ("&page_size=100", 100, 61),
                             ("&page_size=20", 20, 20), ("&page=4&page_size=20", 20, 1)):
        page = (await door.send(token, ask["dropped"] + more)).json()
        assert (len(page["rows"]), page["total"], page["page_size"]) == (rows, 61, size), more
    rest = (await door.send(token, ask["dropped"] + "&page=2")).json()
    assert len(rest["rows"]) == 11
    for more in ("&page_size=101", "&page_size=0", "&limit=1000"):
        assert (await door.send(token, ask["dropped"] + more)).status_code == 422
    # The log of one record has a bound of its own, and the aggregate 50 groups.
    from gateway.routes.crm.aggregate import GROUP_PAGE_MAX, MAX_GROUPS
    from gateway.routes.crm.pipeline import STAGE_LOG_MOST

    assert (STAGE_LOG_MOST, MAX_GROUPS, GROUP_PAGE_MAX) == (500, 50, 200)


async def test_a_write_the_flow_and_the_import_stay_off(door: Any) -> None:
    token = await door.mint()
    seed = door.world.a
    for path in paths(seed).values():
        assert (await door.send(token, path, "POST")).status_code == 405, path
    for path, method in (("/crm/leads", "POST"), (f"/crm/leads/{seed.lead}", "PATCH"),
                         (f"/crm/leads/{seed.lead}", "DELETE"), ("/crm/settings", "PATCH")):
        answer = await door.send(token, path, method)
        assert (answer.status_code, answer.json()) == (
            403, {"detail": sandbox_capabilities.READ_ONLY}), (method, path)
    for path in ("/crm/reports/flow", "/crm/reports/flow/records", "/crm/reports/cumulative",
                 "/crm/reports/cumulative/records", "/crm/imports", "/crm/value-groups"):
        answer = await door.send(token, path)
        assert (answer.status_code, answer.json()) == (
            403, {"detail": sandbox_capabilities.ROUTE_EXCLUDED}), path
    for path in ("/crm/settings", "/crm/field-rules", "/crm/conversion-mapping"):
        answer = await door.send(token, path)
        assert (answer.status_code, answer.json()) == (
            404, {"detail": sandbox_capabilities.ROUTE_UNKNOWN}), path
