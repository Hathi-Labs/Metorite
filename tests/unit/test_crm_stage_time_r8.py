"""The time in a stage against real Postgres (CRX 5b, task 6112, R8).

Spec: ``project-docs/specs/crm_complete.md`` §7a, "5b". ``routes/crm/stage_time.py``
owns the rules. Each test here holds one of them.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _principal, _set_mode
from tests.unit.test_crm_funnel_v2_r8 import (  # noqa: F401 — fixtures
    _admin,
    statements,
    w,
)
from tests.unit.test_crm_journey_strip_r8 import j, read  # noqa: F401 — a fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

#: The stays of :func:`meets`. The median is 6 days and the 90th percentile 15.2.
STAYS = (2, 4, 6, 8, 20)


@pytest.fixture
async def s(j, monkeypatch):  # noqa: F811 — a fixture
    """The journey world, with the time in stage on."""
    monkeypatch.setattr(get_settings(), "crm_stage_time_orgs", "*", raising=False)
    return j


def meets(s: Any, pipeline: str | None, stays: Any = STAYS, **more: Any) -> None:
    """One deal for each stay in Meet. Each one is in Quote now."""
    for n, days in enumerate(stays):
        s.deal(f"M{n}", f"Meet 1 > Quote {1 + days}", pipeline, **more)


async def dwell(s: Any, user: Any = None, **ask: Any) -> dict[str, tuple[Any, ...]]:
    """Stage name → (samples, median, p90)."""
    res = await s.get("/aggregate/stage-dwell", user=user, **ask)
    assert res.status_code == 200, res.text
    return {x["name"]: (x["samples"], x["median_days"], x["p90_days"])
            for x in res.json()["stages"]}


async def now_item(s: Any, kind: str, record: str) -> dict[str, Any]:
    return (await read(s, kind, record))["items"][-1]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_stage_time_r8.py" in r8_lists.must_run()


async def test_the_strip_and_the_dwell_say_one_median_for_deals(s) -> None:
    meets(s, s.machines)
    here = s.deal("here", "Meet 20", s.machines)
    seen = await dwell(s, entity="deals", pipeline_id=s.machines)
    assert seen["Meet"] == (5, 6.0, 15.2)
    # A record that is still in the stage gives no stay.
    assert seen["Quote"] == (0, None, None)
    item = await now_item(s, "deal", here)
    assert item["now"] and item["usual"] == {"median_days": 6.0, "samples": 5}
    # Only the stage of now says it.
    moved = s.deal("moved", "Meet 1 > Quote 3", s.machines)
    assert all("usual" not in i for i in (await read(s, "deal", moved))["items"])


async def test_the_same_for_leads(s) -> None:
    for n, days in enumerate(STAYS):
        s.lead(f"L{n}", f"Enquiry 1 > Called {1 + days}", s.website)
    here = s.lead("here", "Enquiry 20", s.website)
    assert (await dwell(s, entity="leads", pipeline_id=s.website))["Enquiry"] == (5, 6.0, 15.2)
    item = await now_item(s, "lead", here)
    assert item["usual"] == {"median_days": 6.0, "samples": 5}
    assert "past_limit_days" not in item
    body = (await s.get("/aggregate/stage-dwell", entity="leads")).json()
    assert body["overdue"] == [] and body["overdue_total"] == 0


async def test_under_five_stays_there_is_no_number(s) -> None:
    meets(s, s.machines, STAYS[:4])
    here = s.deal("here", "Meet 20", s.machines)
    assert (await dwell(s, entity="deals", pipeline_id=s.machines))["Meet"] == (4, None, None)
    assert "usual" not in await now_item(s, "deal", here)


async def test_only_recorded_stays_count(s) -> None:
    meets(s, s.machines)
    # The import day is no start, and nor is a row of the backfill. An entry
    # row of a file import holds the import day, and a file has no other id.
    s.deal("imported", "Meet 1 > Quote 29", s.machines, log="moves", imported=True)
    backfilled = s.deal("backfilled", "Meet 1", s.machines, log="backfill", imported=True)
    s.deal("file", "Meet 1 > Quote 29", s.machines)
    s.deal("file2", "Meet 1 > Quote 29", s.machines, log="moves")
    s.one("UPDATE crm_deals SET source = 'import' WHERE name LIKE 'file%'")
    # A gap: the row before put it in Trial, and the move leaves Meet.
    gap = s.deal("gap", "Trial 1", s.machines)
    for deal in (backfilled, gap):
        s.row("deal", deal, "Quote", 29, from_="Meet", pipeline=s.machines,
              from_id=s.stage_id("Meet"), to_id=s.stage_id("Quote"))
    seen = await dwell(s, entity="deals", pipeline_id=s.machines)
    assert seen["Meet"] == (5, 6.0, 15.2)
    assert seen["Trial"] == (0, None, None)
    # The next stay of an imported deal has both its days.
    s.deal("later", "Meet 1 > Quote 10 > Trial 13", s.machines, log="moves", imported=True)
    assert (await dwell(s, entity="deals", pipeline_id=s.machines))["Quote"][0] == 1


async def test_the_times_of_the_zoho_history_count(s) -> None:
    """A deal of the import, as ``zoho_history.py`` leaves it: the true first day
    and the true moves. It was imported on day 25."""
    from gateway.routes.crm import pipeline
    from gateway.routes.crm.core import DEALS

    assert pipeline.ORIGIN_ZOHO == "zoho_history" and DEALS.slug == "deals"
    for n, days in enumerate(STAYS):
        deal = s.deal(f"Z{n}", f"Meet 1 > Quote {1 + days}", s.machines, log="none",
                      imported=True, made=25)
        s.one("UPDATE crm_deals SET source = 'import' WHERE id = CAST(:d AS uuid)", d=deal)
        s.row("deal", deal, "Meet", 1, event="entered", origin="zoho_history",
              to_id=s.stage_id("Meet"), pipeline=s.machines)
        s.row("deal", deal, "Quote", 1 + days, from_="Meet", origin="zoho_history",
              from_id=s.stage_id("Meet"), to_id=s.stage_id("Quote"), pipeline=s.machines)
    assert (await dwell(s, entity="deals", pipeline_id=s.machines))["Meet"] == (5, 6.0, 15.2)
    items = (await read(s, "deal", deal))["items"]
    assert [(i["basis"], i["seconds"], i["note"]) for i in items] == [
        ("recorded", 20 * 86_400, None), ("recorded", 9 * 86_400, None)]
    # A move here after the switch ends a stay that Zoho started.
    s.row("deal", deal, "Trial", 24, from_="Quote", pipeline=s.machines,
          from_id=s.stage_id("Quote"), to_id=s.stage_id("Trial"))
    assert (await dwell(s, entity="deals", pipeline_id=s.machines))["Quote"][0] == 1


async def test_the_day_of_a_file_import_is_not_recorded_on_the_strip(s) -> None:
    for log in ("full", "moves"):
        deal = s.deal(log, "Meet 1 > Quote 11", s.machines, log=log)
        s.one("UPDATE crm_deals SET source = 'import' WHERE id = CAST(:d AS uuid)", d=deal)
        items = (await read(s, "deal", deal))["items"]
        assert [(i["stage"], i["at"] is None, i["basis"]) for i in items] == [
            ("Meet", True, "unknown"), ("Quote", False, "recorded")]
        assert "imported" in items[0]["note"]


async def test_the_stages_are_in_the_order_of_the_board(s, monkeypatch) -> None:
    ask = {"entity": "deals", "pipeline_id": s.machines}
    plain = list(await dwell(s, **ask))
    for place, name in enumerate(reversed(plain)):
        s.one("UPDATE crm_pipeline_stages SET position = :n WHERE pipeline_id = "
              "CAST(:p AS uuid) AND status_id = (SELECT id FROM crm_deal_statuses WHERE "
              "name = :name AND organization_id = CAST(:o AS uuid))",
              n=place, p=s.machines, name=name, o=s.a)
    s.sales()
    assert list(await dwell(s, **ask)) == plain
    monkeypatch.setattr(get_settings(), "crm_pipelines_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_stage_edit_orgs", "*", raising=False)
    assert list(await dwell(s, **ask)) == plain[::-1]


async def test_the_birth_of_a_record_made_here_is_a_start(s) -> None:
    meets(s, s.machines, log="moves")
    assert (await dwell(s, entity="deals", pipeline_id=s.machines))["Meet"] == (5, 6.0, 15.2)


async def test_a_log_of_names_only_counts_under_the_stage_of_now(s) -> None:
    meets(s, s.machines, log="names")
    assert (await dwell(s, entity="deals", pipeline_id=s.machines))["Meet"] == (5, 6.0, 15.2)
    # With ids, a rename keeps the stays.
    meets(s, s.machines)
    s.one("UPDATE crm_deal_statuses SET name = 'Met' WHERE id = CAST(:s AS uuid)",
          s=s.stage_id("Meet"))
    assert (await dwell(s, entity="deals", pipeline_id=s.machines))["Met"][0] == 5


async def test_each_pipeline_has_its_own_number(s) -> None:
    meets(s, s.machines)
    other = s.pipeline("Service", ["Meet", "Quote"])
    meets(s, other, (10, 10, 10, 10, 10))
    assert (await dwell(s, entity="deals", pipeline_id=s.machines))["Meet"][1] == 6.0
    assert (await dwell(s, entity="deals", pipeline_id=other))["Meet"][1] == 10.0
    assert (await dwell(s, entity="deals"))["Meet"][0] == 10
    assert (await now_item(s, "deal", s.deal("a", "Meet 20", other)))["usual"]["median_days"] == 10
    # The list holds the stages of the pipeline only.
    assert "Trial" not in await dwell(s, entity="deals", pipeline_id=other)
    # A deal that went to the other pipeline later: its stay stays here.
    s.one("UPDATE crm_deals SET pipeline_id = CAST(:p AS uuid) WHERE name = 'M0' "
          "AND pipeline_id = CAST(:m AS uuid)", p=other, m=s.machines)
    assert (await dwell(s, entity="deals", pipeline_id=s.machines))["Meet"][0] == 5


async def test_a_record_with_no_pipeline(s) -> None:
    sales = s.sales()
    s.lists(sales, "Meet", 7)
    meets(s, None)
    # A deal with none is in the default deal pipeline.
    assert (await dwell(s, entity="deals", pipeline_id=sales))["Meet"] == (5, 6.0, 15.2)
    assert (await now_item(s, "deal", s.deal("d", "Meet 20")))["usual"]["samples"] == 5
    assert (await dwell(s, entity="deals", pipeline_id=s.machines))["Meet"][0] == 0
    for n, days in enumerate(STAYS):
        s.lead(f"L{n}", f"Enquiry 1 > Called {1 + days}")
    assert (await dwell(s, entity="leads", pipeline_id="none"))["Enquiry"] == (5, 6.0, 15.2)
    assert (await dwell(s, entity="leads", pipeline_id=s.website))["Enquiry"][0] == 0
    assert (await now_item(s, "lead", s.lead("l", "Enquiry 20")))["usual"]["samples"] == 5
    assert "usual" not in await now_item(s, "lead", s.lead("w", "Enquiry 20", s.website))


async def test_the_warning_days_of_the_stage(s) -> None:
    over = s.deal("over", "Meet 10", s.machines)
    guess = s.deal("guess", "Meet 10", s.machines, log="none")
    under = s.deal("under", "Meet 25", s.machines)
    unknown = s.deal("unknown", "Meet 1", s.machines, log="none", imported=True)
    # No warning days: no mark (the default of the owner).
    assert "past_limit_days" not in await now_item(s, "deal", over)
    s.one("UPDATE crm_pipeline_stages SET max_dwell_days = 10 WHERE "
          "pipeline_id = CAST(:p AS uuid) AND status_id = CAST(:s AS uuid)",
          p=s.machines, s=s.stage_id("Meet"))
    assert (await now_item(s, "deal", over))["past_limit_days"] == 10
    # A time that is an estimate, or not known, passes no limit.
    for deal in (under, unknown, guess):
        assert "past_limit_days" not in await now_item(s, "deal", deal)
    # A deal that is won is not in a stage now.
    won = await now_item(s, "deal", s.deal("won", "Meet 1 > Won 2", s.machines))
    assert won["outcome"] == "won" and "past_limit_days" not in won
    body = (await s.get("/aggregate/stage-dwell", entity="deals", pipeline_id=s.machines)).json()
    assert next(x for x in body["stages"] if x["name"] == "Meet")["max_dwell_days"] == 10


async def test_the_overdue_deals_are_those_of_the_pipeline(s) -> None:
    other = s.pipeline("Service", ["Meet"])
    for name, pipeline in (("mine", s.machines), ("theirs", other)):
        deal = s.deal(name, "Meet 1", pipeline)
        s.one("UPDATE crm_deals SET status_changed_at = now() - interval '9 days' "
              "WHERE id = CAST(:d AS uuid)", d=deal)
    body = (await s.get("/aggregate/stage-dwell", pipeline_id=other, days=5)).json()
    assert [d["name"] for d in body["overdue"]] == ["theirs"] and body["overdue_total"] == 1


async def test_another_organization_adds_nothing(s) -> None:
    s.stage("Meet", 101, org=s.b)
    s.stage("Quote", 102, org=s.b)
    meets(s, None, (20, 20, 20, 20, 20), org=s.b)
    assert (await dwell(s, entity="deals"))["Meet"] == (0, None, None)
    theirs = await dwell(s, user=_admin(s.b), entity="deals")
    assert theirs["Meet"][:2] == (5, 20.0)
    # A row of theirs on our deal is no stay of ours, also where RLS hides nothing.
    deal = s.deal("ours", "Meet 1", s.machines)
    s.row("deal", deal, "Quote", 9, from_="Meet", from_id=s.stage_id("Meet"), org=s.b)
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm.core import DEALS
    from gateway.routes.crm.stage_time import lanes, stage_times

    class _Db:
        async def execute(self, sql: Any, params: Any) -> Any:
            return conn.execute(sql, params)

    scope = bind_tenant(s.a)
    try:
        with s.p.admin_engine.connect() as conn:
            assert await stage_times(_Db(), DEALS) == {}
            stages = [r.name for r in await lanes(_Db(), DEALS, None)]
    finally:
        release_tenant(scope)
    assert stages.count("Meet") == 1


async def test_the_flag_off_is_the_answer_of_before(s, monkeypatch) -> None:
    meets(s, s.machines)
    here = s.deal("here", "Meet 20", s.machines)
    on = (await s.get("/aggregate/stage-dwell")).json()
    for orgs, allowed in (("", False), (s.b, False), (s.a.upper(), True)):
        monkeypatch.setattr(get_settings(), "crm_stage_time_orgs", orgs, raising=False)
        for ask in ({"entity": "leads"}, {"pipeline_id": s.machines}):
            res = await s.get("/aggregate/stage-dwell", **ask)
            assert res.status_code == (200 if allowed else 404)
            if not allowed:
                assert res.json()["detail"]["code"] == "stage_time_off"
        # With no new input, the body never changes.
        assert (await s.get("/aggregate/stage-dwell")).json() == on
        assert (await s.get("/mode")).json().get("stage_time") is (True if allowed else None)
        item = await now_item(s, "deal", here)
        assert ("usual" in item) is allowed
    monkeypatch.setattr(get_settings(), "crm_stage_time_orgs", "", raising=False)
    with statements() as seen:
        await read(s, "deal", here)
    assert not any("percentile_cont" in x for x in seen)


async def test_the_timeline_of_the_chat_holds_the_same_number(s) -> None:
    meets(s, s.machines)
    here = s.deal("here", "Meet 20", s.machines)
    page = (await s.get(f"/deals/{here}/timeline", offset=0, limit=5)).json()
    assert page["journey"]["items"][-1]["usual"] == {"median_days": 6.0, "samples": 5}


async def test_the_refusals(s) -> None:
    for ask, code in (({"entity": "contacts"}, 422), ({"entity": "deals", "pipeline_id": "x"}, 404),
                      ({"entity": "deals", "pipeline_id": s.website}, 404),
                      ({"entity": "leads", "pipeline_id": s.machines}, 404),
                      ({"entity": "deals", "pipeline_id": "none"}, 404)):
        assert (await s.get("/aggregate/stage-dwell", **ask)).status_code == code, ask
    rep = _principal("rep@funnel-r8.test", s.a, "feature:crm")
    assert (await s.get("/aggregate/stage-dwell", user=rep, entity="leads")).status_code == 403
    _set_mode(s.p, s.a, "mirror")
    body = (await s.get("/aggregate/stage-dwell", entity="leads")).json()
    assert body["stages"] == [] and "Zoho" in body["reason"]
    assert "stage_time" not in (await s.get("/mode")).json()
