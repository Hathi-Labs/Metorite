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
        _deal(c, a, "S1", "Proposal", 1000, sales)
        _deal(c, a, "S2", "Qualification", 500, sales)
        _deal(c, a, "S3", "Needs Analysis", 200, None)
        _deal(c, a, "S-won", "Closed Won", 9000, sales, closed_days=5)
        _deal(c, a, "S-lost", "Closed Lost", 70, sales, closed_days=6)
        # Website enquiries.
        _deal(c, a, "W1", "Proposal", 3000, web)
        _deal(c, a, "W2", "Qualification", 400, web)
        held = _deal(c, a, "W3", "Negotiation", 800, web)
        won = _deal(c, a, "W-won", "Closed Won", 1000, web, closed_days=3)
        _deal(c, a, "W-lost", "Closed Lost", 100, web, closed_days=4, reason=price)
        _deal(c, a, "W-undated", "Closed Lost", 55, web)
        # Lead pipelines. A lead of another org must reach no figure.
        for org in (a, b):
            for name, kind, pos in (("New", "open", 10), ("Qualified", "won", 40)):
                c.execute(text(
                    "INSERT INTO crm_lead_statuses (organization_id, name, type, position) "
                    "VALUES (CAST(:o AS uuid), :n, :t, :p)"),
                    {"o": org, "n": name, "t": kind, "p": pos})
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
_BEFORE: dict[str, Any] = {}

_ROUTES = {
    "pipeline": "/crm/reports/pipeline",
    "funnel": "/crm/reports/funnel",
    "win-loss": "/crm/reports/win-loss",
}


async def test_no_pipeline_id_gives_the_answer_of_before(ns, app_engine) -> None:  # noqa: F811
    got = {k: _scrub(await _get(ns, ns.org_a, path)) for k, path in _ROUTES.items()}
    import os

    if os.environ.get("M3F_DUMP"):
        with open(os.environ["M3F_DUMP"], "w", encoding="utf-8") as fh:
            json.dump(got, fh, sort_keys=True, indent=1)
    assert json.dumps(got, sort_keys=True) == json.dumps(_BEFORE, sort_keys=True)
    # An empty value is no filter, the same bytes.
    for key, path in _ROUTES.items():
        assert _scrub(await _get(ns, ns.org_a, f"{path}?pipeline_id=")) == got[key]


async def test_the_forecast_of_one_pipeline_has_its_own_order_and_win_chance(ns, app_engine) -> None:  # noqa: F811
    body = await _get(ns, ns.org_a, f"/crm/reports/pipeline?pipeline_id={ns.ids['web']}")
    # Its own saved order: Proposal before Qualification. Negotiation is not
    # listed, still holds a deal, and so comes last.
    assert [s["status"]["name"] for s in body["stages"]] == [
        "Proposal", "Qualification", "Negotiation"]
    proposal = _lane(body, "Proposal")
    assert (proposal["count"], proposal["amount"]) == (1, 3000)
    assert proposal["weighted"] == 2700            # 90% of this pipeline
    assert _lane(body, "Qualification")["weighted"] == 20   # 5%
    assert _lane(body, "Negotiation")["weighted"] == 600    # the stage row, 75%
    assert (body["count"], body["amount"], body["weighted"]) == (3, 4200, 3320)


async def test_the_default_pipeline_keeps_the_deal_with_no_pipeline(ns, app_engine) -> None:  # noqa: F811
    body = await _get(ns, ns.org_a, f"/crm/reports/pipeline?pipeline_id={ns.ids['sales']}")
    assert [s["status"]["name"] for s in body["stages"]] == [
        "Qualification", "Needs Analysis", "Proposal"]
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


async def test_the_forecast_equals_the_tile_of_the_crm_home(ns, app_engine) -> None:  # noqa: F811
    home = await _get(ns, ns.org_a, "/crm/home")
    tiles = {t["id"]: t for t in home["places"]["pipelines"]}
    for key in ("sales", "web"):
        body = await _get(ns, ns.org_a, f"/crm/reports/pipeline?pipeline_id={ns.ids[key]}")
        tile = tiles[ns.ids[key]]
        assert (body["count"], body["amount"]) == (tile["open_count"], tile["amount"])


async def test_win_loss_of_one_pipeline(ns, app_engine) -> None:  # noqa: F811
    body = await _get(ns, ns.org_a, f"/crm/reports/win-loss?pipeline_id={ns.ids['web']}")
    assert (body["won"], body["lost"], body["win_rate"]) == (1, 1, 50.0)
    assert (body["won_amount"], body["lost_amount"]) == (1000, 100)
    assert body["closed_without_date"] == 1
    assert [r["label"] for r in body["lost_reasons"]] == ["Price"]


async def test_the_funnel_of_one_pipeline_reads_its_lanes_in_its_order(ns, app_engine) -> None:  # noqa: F811
    body = await _get(ns, ns.org_a, f"/crm/reports/funnel?pipeline_id={ns.ids['web']}")
    names = [s["status"]["name"] for s in body["stages"]]
    assert names[:2] == ["Proposal", "Qualification"]
    assert body["deals"] == 6
    entered = {s["status"]["name"]: s["entered"] for s in body["stages"]}
    assert entered["Proposal"] == 1 and entered["Qualification"] == 1
    # A name of another pipeline is no orphan.
    assert body["unmatched"] == []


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
