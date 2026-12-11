"""R8 — the CRM reports for ONE deal pipeline (CRM-M3f, task 2046).

Spec: ``project-docs/specs/crm_complete.md`` 3g and ``crm_conversational.md``
CRM-M3 item 7.

Against a REAL Postgres, through the real ``/crm`` router, as the
non-privileged role of the phase-4 rehearsal. Organization A holds two deal
pipelines ("Sales", the default, and "Website enquiries") with other stage
orders and other win chances on the membership rows, and two lead pipelines.
Organization B holds a pipeline and a lead pipeline of its own.

1. No ``pipeline_id`` gives the answer that the routes gave before the slice.
2. ``pipeline_id`` narrows the forecast, the funnel and win/loss to that
   pipeline, in its own stage order and with its own win chance.
3. The counts and the amounts of the pipelines add up to the total.
4. The filtered forecast equals the tile of that pipeline on the CRM Home.
5. An id of another organization, or an unknown id, is 404. A lead pipeline
   is 422. Each answer says what to do in plain words.
6. ``GET /crm/reports/lead-pipelines`` counts the leads and the conversions of
   each lead pipeline, in one read, and counts the leads with no pipeline as
   one more row.

A hermetic fake agrees with any SQL it is handed, so none of this is proved
without the database.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# Without the gate the suite ERRORS where no ladder URL is set (deploy.yml).
pytestmark = _DB_GATE

_TABLES = (
    "crm_status_changes", "crm_deal_contacts", "crm_activities", "crm_deals",
    "crm_leads", "crm_contacts", "crm_companies", "crm_field_defs",
    "crm_pipeline_stages", "crm_pipelines", "crm_settings",
    "crm_deal_statuses", "crm_lead_statuses", "crm_lost_reasons",
)

_ZERO = "00000000-0000-0000-0000-000000000000"


def _admin(org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email="admin@m3f-r8.test", role=UserRole.EMPLOYEE,
        access=build_access(["feature:crm", "admin:access:manage"]),
        organization_id=org,
    )


async def _call(p: Any, user: Any, method: str, path: str, body: dict | None = None) -> Any:
    """One request through the real router. The tenant comes from the user."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    from tests.unit._crm_app import crm_app

    app = crm_app()
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(p.app_url.render_as_string(hide_password=False)),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://crm.test",
            ) as client,
        ):
            return await client.request(method, path, json=body)
    finally:
        release_tenant(scope)


async def _get(p: Any, org: str, path: str) -> Any:
    res = await _call(p, _admin(org), "GET", path)
    assert res.status_code == 200, res.text
    return res.json()


def _one(c: Any, sql: str, **params: Any) -> Any:
    return c.execute(text(sql), params).scalar()


def _stage(c: Any, org: str, name: str) -> str:
    return str(_one(
        c, "SELECT id FROM crm_deal_statuses WHERE organization_id = CAST(:o AS uuid) "
           "AND name = :n", o=org, n=name))


def _pipeline(c: Any, org: str, name: str, kind: str = "deal", position: int = 5) -> str:
    return str(_one(
        c, "INSERT INTO crm_pipelines (organization_id, name, position, kind) "
           "VALUES (CAST(:o AS uuid), :n, :p, :k) RETURNING id",
        o=org, n=name, p=position, k=kind))


def _member(c: Any, org: str, pipeline: str, stage: str, position: int,
            probability: int | None) -> None:
    c.execute(text(
        "INSERT INTO crm_pipeline_stages (organization_id, pipeline_id, status_id, "
        "position, probability) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), "
        "CAST(:s AS uuid), :pos, :prob)"),
        {"o": org, "p": pipeline, "s": _stage(c, org, stage), "pos": position,
         "prob": probability})


def _deal(c: Any, org: str, name: str, stage: str, amount: float, pipeline: str | None,
          *, closed_days: int | None = None, reason: str | None = None) -> str:
    return str(_one(
        c, "INSERT INTO crm_deals (organization_id, name, status_id, amount, pipeline_id, "
           "closed_at, lost_reason_id) VALUES (CAST(:o AS uuid), :n, CAST(:s AS uuid), :a, "
           "CAST(:pl AS uuid), CASE WHEN CAST(:d AS int) IS NULL THEN NULL "
           "ELSE now() - make_interval(days => CAST(:d AS int)) END, CAST(:r AS uuid)) "
           "RETURNING id",
        o=org, n=name, s=_stage(c, org, stage), a=amount, pl=pipeline, d=closed_days,
        r=reason))


def _new_stage(c: Any, org: str, name: str, position: int, member_of: str | None = None,
               member_position: int = 5) -> None:
    c.execute(text(
        "INSERT INTO crm_deal_statuses (organization_id, name, color, position, type, "
        "is_default, probability) VALUES (CAST(:o AS uuid), :n, 'gray', :p, 'open', false, 20)"),
        {"o": org, "n": name, "p": position})
    if member_of:
        _member(c, org, member_of, name, member_position, None)


def _lead(c: Any, org: str, name: str, status: str, pipeline: str | None,
          deal: str | None = None) -> None:
    c.execute(text(
        "INSERT INTO crm_leads (organization_id, lead_name, status_id, pipeline_id, "
        "converted_deal_id) VALUES (CAST(:o AS uuid), :n, CAST(:s AS uuid), "
        "CAST(:pl AS uuid), CAST(:d AS uuid))"),
        {"o": org, "n": name, "pl": pipeline, "d": deal,
         "s": str(_one(c, "SELECT id FROM crm_lead_statuses WHERE organization_id = "
                          "CAST(:o AS uuid) AND name = :n", o=org, n=status))})


@pytest.fixture
async def ns(promoted, monkeypatch):  # noqa: F811 - a fixture
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    for org in (promoted.org_a, promoted.org_b):
        res = await _call(promoted, _admin(org), "PATCH", "/crm/settings",
                          {"mode": "native"})
        assert res.status_code == 200, res.text
    a, b = promoted.org_a, promoted.org_b
    with promoted.admin_engine.begin() as c:
        sales = str(_one(
            c, "SELECT id FROM crm_pipelines WHERE organization_id = CAST(:o AS uuid) "
               "AND kind = 'deal'", o=a))
        web = _pipeline(c, a, "Website enquiries")
        # Its own order and its own win chance. Negotiation is NOT listed.
        _member(c, a, web, "Proposal", 1, 90)
        _member(c, a, web, "Qualification", 2, 5)
        _member(c, a, web, "Closed Won", 3, 100)
        _member(c, a, web, "Closed Lost", 4, 0)
        price = str(_one(
            c, "SELECT id FROM crm_lost_reasons WHERE organization_id = CAST(:o AS uuid) "
               "AND label = 'Price'", o=a))
        # Sales: one deal has no pipeline, and so belongs to the default.
        s1 = _deal(c, a, "S1", "Proposal", 1000, sales)
        _deal(c, a, "S2", "Qualification", 500, sales)
        _deal(c, a, "S3", "Needs Analysis", 200, None)
        _deal(c, a, "S-won", "Closed Won", 9000, sales, closed_days=5)
        _deal(c, a, "S-lost", "Closed Lost", 70, sales, closed_days=6)
        # Website enquiries.
        w1 = _deal(c, a, "W1", "Proposal", 3000, web)
        _deal(c, a, "W2", "Qualification", 400, web)
        held = _deal(c, a, "W3", "Negotiation", 800, web)
        won = _deal(c, a, "W-won", "Closed Won", 1000, web, closed_days=3)
        _deal(c, a, "W-lost", "Closed Lost", 100, web, closed_days=4, reason=price)
        _deal(c, a, "W-undated", "Closed Lost", 55, web)
        # Lead pipelines (the seed holds the lead statuses). A lead of org B must reach no figure.
        lead_web = _pipeline(c, a, "Web", "lead", 1)
        lead_show = _pipeline(c, a, "Trade show", "lead", 2)
        _lead(c, a, "L1", "New", lead_web)
        _lead(c, a, "L2", "Qualified", lead_web, deal=held)
        _lead(c, a, "L3", "New", lead_web)
        _lead(c, a, "L4", "New", None)
        _lead(c, a, "L5", "Qualified", None, deal=won)
        b_deal = _pipeline(c, b, "B sales")
        b_lead = _pipeline(c, b, "B web", "lead", 1)
        _lead(c, b, "BL1", "New", b_lead)
    promoted.deals = {"s1": s1, "w1": w1, "w3": held, "won": won}
    promoted.ids = {"sales": sales, "web": web, "lead_web": lead_web,
                    "lead_show": lead_show, "b_deal": b_deal, "b_lead": b_lead}
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (a, b):
            for table in _TABLES:
                c.execute(text(
                    f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": org})


def _scrub(value: Any) -> Any:
    """The body without the random row ids and the moving window start."""
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items() if k not in ("id", "since")}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def _lane(body: dict, name: str) -> dict:
    return {s["status"]["name"]: s for s in body["stages"]}[name]


# The answers of the routes BEFORE the slice: run on the base commit with this
# seed, scrubbed of the row ids and the window start (`_scrub`).
_BEFORE: dict[str, Any] = json.loads(
    '{"funnel":{"deals":11,"stages":[{"advanced":0,"conversion_forward":0.0,"dwell_samples":0,"'
    'entered":2,"median_dwell_days":null,"status":{"admin_order":false,"color":"gray","ext_id":'
    'null,"forecast_category":null,"hidden":false,"is_default":true,"max_dwell_days":null,"name'
    '":"Qualification","position":10,"probability":10,"required_fields":[],"source_color":"gray'
    '","source_gone_at":null,"source_position":10,"source_probability":10,"type":"open","ui_col'
    'or":null,"ui_position":null,"ui_probability":null}},{"advanced":0,"conversion_forward":0.0'
    ',"dwell_samples":0,"entered":1,"median_dwell_days":null,"status":{"admin_order":false,"col'
    'or":"blue","ext_id":null,"forecast_category":null,"hidden":false,"is_default":false,"max_d'
    'well_days":null,"name":"Needs Analysis","position":20,"probability":25,"required_fields":['
    '],"source_color":"blue","source_gone_at":null,"source_position":20,"source_probability":25'
    ',"type":"ongoing","ui_color":null,"ui_position":null,"ui_probability":null}},{"advanced":0'
    ',"conversion_forward":0.0,"dwell_samples":0,"entered":2,"median_dwell_days":null,"status":'
    '{"admin_order":false,"color":"violet","ext_id":null,"forecast_category":null,"hidden":fals'
    'e,"is_default":false,"max_dwell_days":null,"name":"Proposal","position":30,"probability":5'
    '0,"required_fields":[],"source_color":"violet","source_gone_at":null,"source_position":30,'
    '"source_probability":50,"type":"ongoing","ui_color":null,"ui_position":null,"ui_probabilit'
    'y":null}},{"advanced":0,"conversion_forward":0.0,"dwell_samples":0,"entered":1,"median_dwe'
    'll_days":null,"status":{"admin_order":false,"color":"amber","ext_id":null,"forecast_catego'
    'ry":null,"hidden":false,"is_default":false,"max_dwell_days":null,"name":"Negotiation","pos'
    'ition":40,"probability":75,"required_fields":[],"source_color":"amber","source_gone_at":nu'
    'll,"source_position":40,"source_probability":75,"type":"ongoing","ui_color":null,"ui_posit'
    'ion":null,"ui_probability":null}},{"advanced":0,"conversion_forward":0.0,"dwell_samples":0'
    ',"entered":2,"median_dwell_days":null,"status":{"admin_order":false,"color":"green","ext_i'
    'd":null,"forecast_category":null,"hidden":false,"is_default":false,"max_dwell_days":null,"'
    'name":"Closed Won","position":50,"probability":100,"required_fields":[],"source_color":"gr'
    'een","source_gone_at":null,"source_position":50,"source_probability":100,"type":"won","ui_'
    'color":null,"ui_position":null,"ui_probability":null}},{"advanced":0,"conversion_forward":'
    '0.0,"dwell_samples":0,"entered":3,"median_dwell_days":null,"status":{"admin_order":false,"'
    'color":"red","ext_id":null,"forecast_category":null,"hidden":false,"is_default":false,"max'
    '_dwell_days":null,"name":"Closed Lost","position":60,"probability":0,"required_fields":[],'
    '"source_color":"red","source_gone_at":null,"source_position":60,"source_probability":0,"ty'
    'pe":"lost","ui_color":null,"ui_position":null,"ui_probability":null}}],"transitions":0,"un'
    'matched":[]},"pipeline":{"amount":5900.0,"count":6,"currency":"INR","others":[],"stages":['
    '{"amount":900.0,"count":2,"currency":"INR","others":[],"status":{"admin_order":false,"colo'
    'r":"gray","ext_id":null,"forecast_category":null,"hidden":false,"is_default":true,"max_dwe'
    'll_days":null,"name":"Qualification","position":10,"probability":10,"required_fields":[],"'
    'source_color":"gray","source_gone_at":null,"source_position":10,"source_probability":10,"t'
    'ype":"open","ui_color":null,"ui_position":null,"ui_probability":null},"weighted":90.0},{"a'
    'mount":200.0,"count":1,"currency":"INR","others":[],"status":{"admin_order":false,"color":'
    '"blue","ext_id":null,"forecast_category":null,"hidden":false,"is_default":false,"max_dwell'
    '_days":null,"name":"Needs Analysis","position":20,"probability":25,"required_fields":[],"s'
    'ource_color":"blue","source_gone_at":null,"source_position":20,"source_probability":25,"ty'
    'pe":"ongoing","ui_color":null,"ui_position":null,"ui_probability":null},"weighted":50.0},{'
    '"amount":4000.0,"count":2,"currency":"INR","others":[],"status":{"admin_order":false,"colo'
    'r":"violet","ext_id":null,"forecast_category":null,"hidden":false,"is_default":false,"max_'
    'dwell_days":null,"name":"Proposal","position":30,"probability":50,"required_fields":[],"so'
    'urce_color":"violet","source_gone_at":null,"source_position":30,"source_probability":50,"t'
    'ype":"ongoing","ui_color":null,"ui_position":null,"ui_probability":null},"weighted":2000.0'
    '},{"amount":800.0,"count":1,"currency":"INR","others":[],"status":{"admin_order":false,"co'
    'lor":"amber","ext_id":null,"forecast_category":null,"hidden":false,"is_default":false,"max'
    '_dwell_days":null,"name":"Negotiation","position":40,"probability":75,"required_fields":[]'
    ',"source_color":"amber","source_gone_at":null,"source_position":40,"source_probability":75'
    ',"type":"ongoing","ui_color":null,"ui_position":null,"ui_probability":null},"weighted":600'
    '.0}],"weighted":2740.0},"win-loss":{"average_cycle_days":0.0,"closed_without_date":1,"curr'
    'ency":"INR","lost":2,"lost_amount":170.0,"lost_reasons":[{"amount":100.0,"attributed":true'
    ',"currency":"INR","deals":1,"label":"Price","others":[]},{"amount":70.0,"attributed":false'
    ',"currency":"INR","deals":1,"label":"Not recorded","others":[]}],"others":[],"win_rate":50'
    '.0,"window_days":90,"won":2,"won_amount":10000.0}}'
)

_ROUTES = {
    "pipeline": "/crm/reports/pipeline",
    "funnel": "/crm/reports/funnel",
    "win-loss": "/crm/reports/win-loss",
}


async def test_no_pipeline_id_gives_the_answer_of_before(ns, app_engine) -> None:  # noqa: F811
    got = {k: _scrub(await _get(ns, ns.org_a, path)) for k, path in _ROUTES.items()}
    assert json.dumps(got, sort_keys=True) == json.dumps(_BEFORE, sort_keys=True)
    # An empty value is no filter, the same bytes.
    for key, path in _ROUTES.items():
        assert _scrub(await _get(ns, ns.org_a, f"{path}?pipeline_id=")) == got[key]


async def test_the_forecast_of_one_pipeline_has_its_own_order_and_win_chance(ns, app_engine) -> None:  # noqa: F811
    body = await _get(ns, ns.org_a, f"/crm/reports/pipeline?pipeline_id={ns.ids['web']}")
    # The order of the board (Native: the org order). Negotiation is not
    # listed, still holds a deal, and sits in its place.
    assert [s["status"]["name"] for s in body["stages"]] == [
        "Qualification", "Proposal", "Negotiation"]
    proposal = _lane(body, "Proposal")
    assert (proposal["count"], proposal["amount"]) == (1, 3000)
    assert proposal["weighted"] == 2700            # 90% of this pipeline
    assert _lane(body, "Qualification")["weighted"] == 20   # 5%
    assert _lane(body, "Negotiation")["weighted"] == 600    # the stage row, 75%
    assert (body["count"], body["amount"], body["weighted"]) == (3, 4200, 3320)


async def test_the_default_pipeline_keeps_the_deal_with_no_pipeline(ns, app_engine) -> None:  # noqa: F811
    body = await _get(ns, ns.org_a, f"/crm/reports/pipeline?pipeline_id={ns.ids['sales']}")
    assert [s["status"]["name"] for s in body["stages"]] == [
        "Qualification", "Needs Analysis", "Proposal", "Negotiation"]
    assert (body["count"], body["amount"]) == (3, 1700)
    # The default pipeline's own chances: 10%, 25%, 50%.
    assert body["weighted"] == 50 + 50 + 500


async def test_the_pipelines_add_up_to_the_total(ns, app_engine) -> None:  # noqa: F811
    total = await _get(ns, ns.org_a, "/crm/reports/pipeline")
    parts = [await _get(ns, ns.org_a, f"/crm/reports/pipeline?pipeline_id={ns.ids[k]}")
             for k in ("sales", "web")]
    assert sum(p["count"] for p in parts) == total["count"] == 6
    assert sum(p["amount"] for p in parts) == total["amount"] == 5900
    wl_total = await _get(ns, ns.org_a, "/crm/reports/win-loss")
    wl = [await _get(ns, ns.org_a, f"/crm/reports/win-loss?pipeline_id={ns.ids[k]}")
          for k in ("sales", "web")]
    assert sum(w["won"] for w in wl) == wl_total["won"] == 2
    assert sum(w["lost"] for w in wl) == wl_total["lost"] == 2
    assert sum(w["won_amount"] for w in wl) == wl_total["won_amount"]
    assert sum(w["closed_without_date"] for w in wl) == wl_total["closed_without_date"] == 1
    fun_total = await _get(ns, ns.org_a, "/crm/reports/funnel")
    fun = [await _get(ns, ns.org_a, f"/crm/reports/funnel?pipeline_id={ns.ids[k]}")
           for k in ("sales", "web")]
    assert sum(f["deals"] for f in fun) == fun_total["deals"] == 11


async def test_the_forecast_equals_the_tile_of_the_crm_home(ns, app_engine, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "app_home_orgs", "*", raising=False)
    home = await _get(ns, ns.org_a, "/crm/home")
    tiles = {t["id"]: t for t in home["places"]["pipelines"]}
    for key in ("sales", "web"):
        body = await _get(ns, ns.org_a, f"/crm/reports/pipeline?pipeline_id={ns.ids[key]}")
        tile = tiles[ns.ids[key]]
        # The same lanes in the same order as the tile (`pipeline._board_lanes`).
        open_lanes = [t["name"] for t in tile["stages"] if t["type"] not in ("won", "lost")]
        assert sorted(s["status"]["name"] for s in body["stages"]) == sorted(open_lanes)
        assert (body["count"], body["amount"]) == (tile["open_count"], tile["amount"])


async def test_win_loss_of_one_pipeline(ns, app_engine) -> None:  # noqa: F811
    body = await _get(ns, ns.org_a, f"/crm/reports/win-loss?pipeline_id={ns.ids['web']}")
    assert (body["won"], body["lost"], body["win_rate"]) == (1, 1, 50.0)
    assert (body["won_amount"], body["lost_amount"]) == (1000, 100)
    assert body["closed_without_date"] == 1
    assert [r["label"] for r in body["lost_reasons"]] == ["Price"]


def _move(c: Any, org: str, deal: str, before: str | None, after: str) -> None:
    c.execute(text(
        "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
        "from_status, to_status, changed_by) VALUES (CAST(:o AS uuid), 'deal', "
        "CAST(:d AS uuid), :f, :t, 'r8@test')"),
        {"o": org, "d": deal, "f": before, "t": after})


async def test_the_funnel_of_one_pipeline_reads_its_lanes_in_its_order(ns, app_engine) -> None:  # noqa: F811
    with ns.admin_engine.begin() as c:
        # W3: Proposal to Negotiation (a HELD stage of this pipeline).
        _move(c, ns.org_a, ns.deals["w3"], "Proposal", "Negotiation")
        # W-won: Proposal, then the held Negotiation, then Closed Won.
        _move(c, ns.org_a, ns.deals["won"], "Proposal", "Negotiation")
        _move(c, ns.org_a, ns.deals["won"], "Negotiation", "Closed Won")
        # W1: came from a stage that was renamed, so its name matches no stage.
        _move(c, ns.org_a, ns.deals["w1"], "Old Qualify", "Proposal")
    body = await _get(ns, ns.org_a, f"/crm/reports/funnel?pipeline_id={ns.ids['web']}")
    names = [s["status"]["name"] for s in body["stages"]]
    assert names == ["Qualification", "Proposal", "Negotiation", "Closed Won", "Closed Lost"]
    got = {s["status"]["name"]: (s["entered"], s["advanced"], s["conversion_forward"])
           for s in body["stages"]}
    # By hand. Visited: W1 {Proposal, Old Qualify}, W2 {Qualification},
    # W3 {Negotiation, Proposal}, W-won {Closed Won, Proposal, Negotiation},
    # W-lost and W-undated {Closed Lost}. The held Negotiation sits between
    # Qualification and Closed Won, by the order of the organization.
    assert got == {
        "Proposal": (3, 2, 66.7),       # W3 and W-won went on, W1 did not
        "Qualification": (1, 0, 0.0),
        "Closed Won": (1, 0, 0.0),      # nothing is later than Closed Won
        "Closed Lost": (2, 0, 0.0),
        "Negotiation": (2, 1, 50.0),    # W-won went on to Closed Won, W3 stayed
    }
    assert body["deals"] == 6 and body["transitions"] == 4
    # The renamed stage is an orphan. A stage of another pipeline is not.
    assert body["unmatched"] == [{"name": "Old Qualify", "deals": 1, "mentions": 1}]


async def test_a_stage_taken_out_of_the_pipeline_still_sits_where_it_was(ns, app_engine) -> None:  # noqa: F811
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "DELETE FROM crm_pipeline_stages WHERE pipeline_id = CAST(:p AS uuid) AND "
            "status_id = CAST(:s AS uuid)"),
            {"p": ns.ids["sales"], "s": _stage(c, ns.org_a, "Qualification")})
        _move(c, ns.org_a, ns.deals["s1"], "Qualification", "Proposal")
    body = await _get(ns, ns.org_a, f"/crm/reports/funnel?pipeline_id={ns.ids['sales']}")
    got = {s["status"]["name"]: (s["entered"], s["advanced"]) for s in body["stages"]}
    # Qualification is held (S2 sits in it) and comes first by the order of the
    # organization. S1 left it for Proposal, so one of its two deals went on.
    assert body["stages"][0]["status"]["name"] == "Qualification"
    assert got["Qualification"] == (2, 1)


async def test_a_stage_added_and_dragged_before_proposal_ranks_by_the_board_order(ns, app_engine) -> None:  # noqa: F811
    with ns.admin_engine.begin() as c:
        # Native: a new stage joins the pipeline's list AFTER Closed Lost, and the
        # Settings reorder then moves its `position` before Proposal (30).
        _new_stage(c, ns.org_a, "Demo", 25, member_of=ns.ids["web"], member_position=5)
        d = _deal(c, ns.org_a, "W-demo", "Closed Won", 500, ns.ids["web"], closed_days=2)
        _move(c, ns.org_a, d, "Demo", "Proposal")
        _move(c, ns.org_a, d, "Proposal", "Closed Won")
    body = await _get(ns, ns.org_a, f"/crm/reports/funnel?pipeline_id={ns.ids['web']}")
    got = {s["status"]["name"]: (s["entered"], s["advanced"], s["conversion_forward"])
           for s in body["stages"]}
    # Visited: W-demo {Demo, Proposal, Closed Won}, W-won {Closed Won}, W1 {Proposal}.
    assert got["Demo"] == (1, 1, 100.0)
    assert got["Proposal"] == (2, 1, 50.0)
    assert got["Closed Won"] == (2, 0, 0.0)     # the old list order read 100% here
    # The rows draw in the same order, so Demo sits before Proposal.
    names = [s["status"]["name"] for s in body["stages"]]
    assert names.index("Demo") < names.index("Proposal")
    fore = await _get(ns, ns.org_a, f"/crm/reports/pipeline?pipeline_id={ns.ids['web']}")
    fnames = [s["status"]["name"] for s in fore["stages"]]
    assert fnames.index("Demo") < fnames.index("Proposal")


async def test_a_stage_that_was_not_dragged_still_ranks_before_won_and_lost(ns, app_engine) -> None:  # noqa: F811
    with ns.admin_engine.begin() as c:
        # An admin adds Demo and does not drag it: its org position (70) is
        # after Closed Lost (60), but a closing stage follows every open one.
        _new_stage(c, ns.org_a, "Demo", 70, member_of=ns.ids["web"], member_position=5)
        d = _deal(c, ns.org_a, "W-demo", "Closed Won", 500, ns.ids["web"], closed_days=2)
        _move(c, ns.org_a, d, "Demo", "Closed Won")
    body = await _get(ns, ns.org_a, f"/crm/reports/funnel?pipeline_id={ns.ids['web']}")
    got = {s["status"]["name"]: (s["entered"], s["advanced"], s["conversion_forward"])
           for s in body["stages"]}
    assert got["Demo"] == (1, 1, 100.0)
    assert got["Closed Won"] == (2, 0, 0.0)


async def test_the_reports_rank_by_the_own_order_of_the_board(ns, app_engine, monkeypatch) -> None:  # noqa: F811
    """CRM-M3c: "Website enquiries" lists Proposal before Qualification, and its
    board draws that order. So does the forecast, and "advanced" counts it.
    The default pipeline keeps the lanes. Mutations: no own order; an own order
    for the default; a place before the won and lost rule."""
    from acb_common import get_settings

    for flag, orgs in (("crm_pipelines_orgs", "*"), ("crm_stage_edit_orgs", ns.org_b)):
        monkeypatch.setattr(get_settings(), flag, orgs, raising=False)
    with ns.admin_engine.begin() as c:
        # W1 went from Qualification to Proposal: forward by the lanes only.
        _move(c, ns.org_a, ns.deals["w1"], "Qualification", "Proposal")
        # The default lists Proposal first too, and its places say nothing.
        c.execute(text("UPDATE crm_pipeline_stages SET position = -9 WHERE pipeline_id = "
                       "CAST(:p AS uuid) AND status_id = CAST(:s AS uuid)"),
                  {"p": ns.ids["sales"], "s": _stage(c, ns.org_a, "Proposal")})
        # An admin dragged Closed Won to the front. It still ends the funnel.
        c.execute(text("UPDATE crm_pipeline_stages SET position = -9 WHERE pipeline_id = "
                       "CAST(:p AS uuid) AND status_id = CAST(:s AS uuid)"),
                  {"p": ns.ids["web"], "s": _stage(c, ns.org_a, "Closed Won")})

    async def both(key: str) -> tuple[list[str], dict[str, int]]:
        fore = await _get(ns, ns.org_a, f"/crm/reports/pipeline?pipeline_id={ns.ids[key]}")
        fun = await _get(ns, ns.org_a, f"/crm/reports/funnel?pipeline_id={ns.ids[key]}")
        assert [s["status"]["name"] for s in fun["stages"]][-2:] == ["Closed Won", "Closed Lost"]
        return ([s["status"]["name"] for s in fore["stages"]],
                {s["status"]["name"]: s["advanced"] for s in fun["stages"]})

    sales = await both("sales")
    lanes, advanced = await both("web")
    assert lanes == ["Qualification", "Proposal", "Negotiation"]
    assert advanced["Qualification"] == 1
    monkeypatch.setattr(get_settings(), "crm_stage_edit_orgs", ns.org_a, raising=False)
    lanes, advanced = await both("web")
    # Negotiation is not listed, so it follows the places.
    assert lanes == ["Proposal", "Qualification", "Negotiation"]
    assert advanced["Qualification"] == 0 and advanced["Proposal"] == 1
    assert await both("sales") == sales


async def test_two_held_stages_keep_their_own_places(ns, app_engine) -> None:  # noqa: F811
    with ns.admin_engine.begin() as c:
        _new_stage(c, ns.org_a, "Held A", 22)
        _new_stage(c, ns.org_a, "Held B", 23)
        _deal(c, ns.org_a, "W-held-a", "Held A", 10, ns.ids["web"])
        _deal(c, ns.org_a, "W-held-b", "Held B", 10, ns.ids["web"])
        h = _deal(c, ns.org_a, "W-held-h", "Held B", 10, ns.ids["web"])
        _move(c, ns.org_a, h, "Held A", "Held B")
    body = await _get(ns, ns.org_a, f"/crm/reports/funnel?pipeline_id={ns.ids['web']}")
    got = {s["status"]["name"]: (s["entered"], s["advanced"]) for s in body["stages"]}
    assert got["Held A"] == (2, 1)    # a tie would read 0
    assert got["Held B"] == (2, 0)


async def test_a_pipeline_of_another_organization_or_none_is_404(ns, app_engine) -> None:  # noqa: F811
    for path in _ROUTES.values():
        for bad in (ns.ids["b_deal"], "5b1d2f1e-0000-4000-8000-000000000001"):
            res = await _call(ns, _admin(ns.org_a), "GET", f"{path}?pipeline_id={bad}")
            assert res.status_code == 404, (path, res.text)
            assert "does not exist" in res.json()["detail"]


async def test_a_lead_pipeline_on_a_deal_report_is_422_with_words(ns, app_engine) -> None:  # noqa: F811
    for path in _ROUTES.values():
        res = await _call(ns, _admin(ns.org_a), "GET",
                          f"{path}?pipeline_id={ns.ids['lead_web']}")
        assert res.status_code == 422, (path, res.text)
        assert "lead pipeline" in res.json()["detail"]
    res = await _call(ns, _admin(ns.org_a), "GET", "/crm/reports/pipeline?pipeline_id=nope")
    assert res.status_code == 422
    assert "not a valid id" in res.json()["detail"]


async def test_lead_pipelines_count_leads_and_conversions(ns, app_engine) -> None:  # noqa: F811
    body = await _get(ns, ns.org_a, "/crm/reports/lead-pipelines")
    rows = {r["name"]: r for r in body["pipelines"]}
    assert [r["name"] for r in body["pipelines"]] == ["Web", "Trade show", "Default list"]
    assert (rows["Web"]["leads"], rows["Web"]["converted"], rows["Web"]["percent"]) == (3, 1, 33.3)
    assert (rows["Trade show"]["leads"], rows["Trade show"]["percent"]) == (0, 0.0)
    assert rows["Default list"]["id"] is None
    assert (rows["Default list"]["leads"], rows["Default list"]["converted"]) == (2, 1)
    # The sum is every lead of the org, and no lead of organization B.
    assert sum(r["leads"] for r in body["pipelines"]) == 5
    assert ns.ids["b_lead"] not in str(body)
    other = await _get(ns, ns.org_b, "/crm/reports/lead-pipelines")
    assert [(r["name"], r["leads"]) for r in other["pipelines"]] == [("B web", 1)]


async def test_the_lead_pipelines_read_is_one_statement(ns, app_engine) -> None:  # noqa: F811
    from gateway.routes.crm import reports

    assert reports._LEAD_PIPELINES_SQL.count("FROM crm_leads") == 1
