"""R8 — the flow chart and the cumulative flow (CRX rung 5c, task 6113).

Spec: ``project-docs/specs/crm_complete.md`` §7a, "5c". Code:
``gateway/routes/crm/flow.py``, whose module docstring holds the rules.

Against a REAL Postgres, through the real ``/crm`` router, as the role with no
BYPASSRLS, with two organizations. The seed is the one of
``test_crm_funnel_v2_r8.py``: day *n* is *n* October 2026 at noon, UTC, and today
is day 30, a Friday. The Sundays are the days 4, 11, 18 and 25.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _principal, _set_mode
from tests.unit.test_crm_funnel_v2_r8 import (  # noqa: F401 — fixtures
    TODAY,
    Dice,
    day,
    statements,
    w,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROUTES = ("/reports/flow", "/reports/flow/records", "/reports/cumulative",
           "/reports/cumulative/records")
_OCTOBER = {"from": "2026-10-01", "to": "2026-10-30"}


@pytest.fixture
async def f(w, monkeypatch):  # noqa: F811 — a fixture
    """The funnel world (two Native CRMs, "Machines" and "Website"), with the
    flow charts on and today at day 30."""
    from gateway.routes.crm import flow

    monkeypatch.setattr(get_settings(), "crm_flow_orgs", "*", raising=False)
    monkeypatch.setattr(flow, "now", lambda: day(TODAY))
    return w


async def ok(f: Any, path: str, **ask: Any) -> dict[str, Any]:
    res = await f.get(path, **ask)
    assert res.status_code == 200, (ask, res.text)
    return res.json()


def counts(nodes: list[dict[str, Any]]) -> dict[str, int]:
    return {n["label"]: n["records"] for n in nodes}


async def flow_of(f: Any, pipeline: str, **ask: Any) -> dict[str, Any]:
    """The flow, with each rule that ties it to the funnel checked on every one."""
    body = await ok(f, "/reports/flow", pipeline=pipeline, **ask)
    leads = body["feeds"] is not None
    funnel = await f.funnel(pipeline, **{**ask, "chain": leads})
    for key in ("entered", "estimated", "undated", "estimates_left_out", "source_values", "zone",
                "pipeline", "feeds"):
        assert body[key] == funnel[key], key
    # Each column, and each side of a node, adds up.
    assert sum(n["records"] for n in body["sources"]) == body["entered"]
    if leads:
        assert sum(n["records"] for n in body["lead_outcomes"]) == body["entered"]
    for node in [*body["sources"], *body["lead_outcomes"], *body["deal_outcomes"]]:
        into = sum(b["records"] for b in body["bands"] if b["end"] == node["key"])
        out = sum(b["records"] for b in body["bands"] if b["start"] == node["key"])
        assert node["records"] in (into, out) and node["records"] > 0
        if into and out:
            assert into == out == node["records"]
    # The outcomes are the ones of the funnel.
    node = {n["key"]: n["records"] for n in [*body["lead_outcomes"], *body["deal_outcomes"]]}
    steps = funnel["steps"]
    turn = next((i for i, s in enumerate(steps) if s["kind"] == "deal_created"), 0)
    if leads:
        assert node.get("lead:deal", 0) == steps[turn]["reached"]
        assert node.get("lead:lost", 0) == sum(s["drop"]["lost"] for s in steps[:turn])
        assert node.get("lead:open", 0) == sum(s["drop"]["open"] for s in steps[:turn])
        assert node.get("deal:elsewhere", 0) == funnel["deals_elsewhere"]
    assert node.get("deal:won", 0) == funnel["won"]
    ended = sum(s["drop"]["records"] for s in steps[turn:-1])
    assert (node.get("deal:lost", 0) + node.get("deal:open", 0)
            + node.get("deal:elsewhere", 0)) == ended
    return body


async def check_bands(f: Any, pipeline: str, body: dict[str, Any], **ask: Any) -> None:
    """The list of each band holds the records that its count counted."""
    for band in body["bands"]:
        page = await ok(f, "/reports/flow/records", pipeline=pipeline, start=band["start"],
                        end=band["end"], **ask)
        assert page["total"] == band["records"] == len({r["id"] for r in page["rows"]}), band


async def weeks_of(f: Any, pipeline: str, **ask: Any) -> dict[str, Any]:
    body = await ok(f, "/reports/cumulative", pipeline=pipeline, **ask)
    for stage in body["stages"]:
        assert len(stage["counts"]) == len(body["points"])
        assert min(stage["counts"]) >= 0
    return body


async def lanes(f: Any, kind: str, **ask: Any) -> dict[str, int]:
    """The lanes of the real board: the list route, by stage."""
    out: dict[str, int] = {}
    page = 1
    while True:
        res = await f.get(f"/{kind}s", page=page, page_size=100, **ask)
        assert res.status_code == 200, res.text
        rows = res.json()["rows"]
        for r in rows:
            key = f"{kind}:{r['status_id']}"
            out[key] = out.get(key, 0) + 1
        if len(rows) < 100:
            return out
        page += 1


def bands_of(body: dict[str, Any]) -> dict[str, list[int]]:
    return {s["label"]: s["counts"] for s in body["stages"]}


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_flow_r8.py" in r8_lists.must_run()


# ── The flow ────────────────────────────────────────────────────────────────


def _six(f: Any) -> None:
    f.lead("L1", "Enquiry 1", f.website, source="web")
    f.lead("L2", "Enquiry 2 > Lost 5", f.website, source="Web ")
    won = f.lead("L3", "Enquiry 3 > Called 4", f.website, source="web")
    lost = f.lead("L4", "Enquiry 4 > Called 5", f.website, source="Expo")
    still = f.lead("L5", "Enquiry 5", f.website, source="  ")
    other = f.lead("L6", "Enquiry 6", f.website, source="Expo")
    f.deal("K3", "Meet 6 > Won 9", f.machines, lead=won)
    f.deal("K4", "Meet 6 > Lost 9", f.machines, lead=lost)
    f.deal("K5", "Meet 6 > Won 8 > Quote 9", f.machines, lead=still)
    f.deal("K6", "Qualification 7 > Closed Won 8", f.sales(), lead=other)
    f.lead("other org", "New 1", None, source="web", org=f.b)


async def test_the_flow_matches_the_hand_count(f) -> None:
    """6 leads. L3 and L5 reached Won: the deal of L5 was opened again, as rule 3
    says. The deal of L6 is in another pipeline, where it was won."""
    _six(f)
    body = await flow_of(f, f.website)
    assert (body["entered"], body["pipeline"]["name"], body["feeds"]["name"]) == (
        6, "Website", "Machines")
    assert [(n["label"], n["records"]) for n in body["sources"]] == [
        ("web", 3), ("Expo", 2), ("No source", 1)]
    assert counts(body["lead_outcomes"]) == {"Became a deal": 4, "Lost": 1, "Still open": 1}
    assert counts(body["deal_outcomes"]) == {"Won": 2, "Lost": 1, "In another pipeline": 1}
    assert [(b["start"], b["end"], b["records"]) for b in body["bands"]] == [
        ("source:web", "lead:deal", 1), ("source:web", "lead:lost", 1),
        ("source:web", "lead:open", 1), ("source:Expo", "lead:deal", 2),
        ("none", "lead:deal", 1), ("lead:deal", "deal:won", 2),
        ("lead:deal", "deal:lost", 1), ("lead:deal", "deal:elsewhere", 1)]
    await check_bands(f, f.website, body)
    # The caller cannot turn the chain off: the flow of leads is one thing.
    assert await ok(f, "/reports/flow", pipeline=f.website, chain=False) == body
    page = await ok(f, "/reports/flow/records", pipeline=f.website, start="lead:deal",
                    end="deal:won")
    assert [(r["kind"], r["name"], r["deal_name"], r["stage"]) for r in page["rows"]] == [
        ("lead", "L3", "K3", "Closed Won"), ("lead", "L5", "K5", "Quote")]
    blank = await ok(f, "/reports/flow/records", pipeline=f.website, start="none",
                     end="lead:deal")
    assert [r["name"] for r in blank["rows"]] == ["L5"]


async def test_the_flow_of_a_deal_pipeline_has_two_columns(f) -> None:
    _six(f)
    f.deal("alone", "Meet 2", f.machines)
    body = await flow_of(f, f.machines)
    assert body["lead_outcomes"] == [] and body["feeds"] is None
    assert counts(body["sources"]) == {"web": 1, "Expo": 1, "No source": 2}
    assert counts(body["deal_outcomes"]) == {"Won": 2, "Lost": 1, "Still open": 1}
    await check_bands(f, f.machines, body)


async def test_the_window_the_source_and_the_owner_are_the_ones_of_the_funnel(f) -> None:
    _six(f)
    f.lead("old", "Enquiry 1", f.website, imported=True, log="none", source="web")
    for ask, entered in (({"from": "2026-10-02", "to": "2026-10-04"}, 3),
                         ({"source": "WEB"}, 4), ({"recorded_only": True}, 6),
                         ({"owner": "nobody@x.test"}, 0)):
        body = await flow_of(f, f.website, **ask)
        assert body["entered"] == entered, ask
        await check_bands(f, f.website, body, **ask)
    assert (await flow_of(f, f.website, **_OCTOBER))["undated"] == 1


async def test_more_than_six_sources_fold_into_one(f) -> None:
    for n in range(8):
        for _ in range(9 - n):
            f.lead(f"L{n}", "Enquiry 1", f.website, source=f"Source {n}")
    f.lead("LX", "Enquiry 1", f.website)
    body = await flow_of(f, f.website)
    assert [(n["key"], n["records"]) for n in body["sources"]] == [
        *((f"source:Source {n}", 9 - n) for n in range(6)), ("other", 3 + 2), ("none", 1)]
    await check_bands(f, f.website, body)


async def test_a_value_group_is_one_source(f, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "crm_value_groups_orgs", "*", raising=False)
    from tests.unit.test_crm_forms_r8 import _call
    from tests.unit.test_crm_funnel_v2_r8 import _admin

    for source in ("Website", "Chat", "Expo"):
        f.lead(source, "Enquiry 1", f.website, source=source)
    res = await _call(f.p, _admin(f.a), "POST", "/value-groups", {
        "entity": "leads", "field": "lead_source", "label": "Online",
        "values": ["Website", "Chat"]})
    assert res.status_code == 201, res.text
    body = await flow_of(f, f.website)
    assert counts(body["sources"]) == {"Online": 2, "Expo": 1}
    await check_bands(f, f.website, body)
    assert (await flow_of(f, f.website, source="Online"))["entered"] == 2


async def test_a_band_that_is_gone_is_a_404(f) -> None:
    _six(f)
    for start, end in (("source:gone", "lead:deal"), ("lead:deal", "nothing"), ("x", "deal:won")):
        res = await f.get("/reports/flow/records", pipeline=f.website, start=start, end=end)
        assert res.status_code == 404, (start, end)


# ── The cumulative flow ─────────────────────────────────────────────────────


def _nine(f: Any) -> None:
    ids = {n: f.stage_id(n) for n in ("Meet", "Quote")}
    f.deal("D1", "Meet 1", f.machines)
    f.deal("D2", "Meet 2 > Quote 6", f.machines)
    f.deal("D3", "Meet 3 > Quote 5 > Won 12", f.machines)
    f.deal("D4", "Meet 9 > Lost 20", f.machines)
    f.deal("D5", "Quote 1", f.machines, log="none", imported=True)
    f.deal("D6", "Trial 5", f.machines, log="backfill")
    f.deal("D7", "Quote 26", f.machines, log="none")
    f.deal("D8", "Meet 1 > Trial 14", f.machines, log="moves")
    # The backfill dated D9 on day 8, and then it moved. So it was in Meet before.
    d9 = f.deal("D9", "Quote 8", f.machines, log="backfill")
    f.row("deal", d9, "Quote", 22, from_="Meet", pipeline=f.machines,
          from_id=ids["Meet"], to_id=ids["Quote"])


async def test_the_weeks_match_the_hand_count(f) -> None:
    """Rules 1 to 4. D5 was imported, so no week holds it. D6 and D7 have no move,
    so they are estimates."""
    _nine(f)
    body = await weeks_of(f, f.machines, **_OCTOBER)
    assert [(p["day"][-2:], p["now"]) for p in body["points"]] == [
        ("04", False), ("11", False), ("18", False), ("25", False), ("30", True)]
    assert bands_of(body) == {
        "Meet": [4, 4, 3, 1, 1], "Quote": [0, 2, 1, 2, 3], "Trial": [0, 1, 2, 2, 2],
        "Closed Won": [0, 0, 1, 1, 1], "Closed Lost": [0, 0, 0, 1, 1]}
    assert (body["unit"], body["cut"], body["no_date"], body["estimated"]) == (
        "week", False, 1, 2)
    quote = next(s for s in body["stages"] if s["label"] == "Quote")
    assert (quote["no_date"], quote["type"], quote["half"]) == (1, "ongoing", "deal")
    # The order is the one of the board.
    assert [s["label"] for s in body["stages"]][:3] != [] and [
        s["label"] for s in body["stages"] if s["type"] == "ongoing"] == ["Meet", "Quote", "Trial"]


async def test_each_cell_opens_its_records(f) -> None:
    _nine(f)
    body = await weeks_of(f, f.machines, **_OCTOBER)
    for stage in body["stages"]:
        cells = [*zip((p["day"] for p in body["points"]), stage["counts"], strict=True),
                 (None, stage["no_date"])]
        for on, count in cells:
            ask = {"on": on} if on else {}
            page = await ok(f, "/reports/cumulative/records", pipeline=f.machines,
                            stage=stage["key"], **_OCTOBER, **ask)
            assert page["total"] == count == len(page["rows"]), (stage["label"], on)
    meet = next(s["key"] for s in body["stages"] if s["label"] == "Meet")
    page = await ok(f, "/reports/cumulative/records", pipeline=f.machines, stage=meet,
                    on="2026-10-18", **_OCTOBER)
    assert [(r["name"], r["stage"]) for r in page["rows"]] == [
        ("D1", "Meet"), ("D4", "Closed Lost"), ("D9", "Quote")]
    for bad in ("deal:gone-stage", "lead:" + meet[5:], "x"):
        res = await f.get("/reports/cumulative/records", pipeline=f.machines, stage=bad)
        assert res.status_code == 404, bad


async def test_a_day_ends_at_midnight_of_the_crm_zone(f) -> None:
    """Sunday 4 October holds a move at 23:59, and not the one at 00:00 on Monday."""
    f.deal("in", "Meet 4.4993", f.machines)
    f.deal("out", "Meet 4.5", f.machines)
    f.deal("left", "Meet 1 > Quote 4.5", f.machines)
    body = await weeks_of(f, f.machines, **_OCTOBER)
    assert bands_of(body)["Meet"] == [2, 2, 2, 2, 2]
    assert bands_of(body)["Quote"] == [0, 1, 1, 1, 1]
    for stage, names in (("Meet", ["in", "left"]), ("Quote", [])):
        page = await ok(f, "/reports/cumulative/records", pipeline=f.machines,
                        stage=f"deal:{f.stage_id(stage)}", on="2026-10-04", **_OCTOBER)
        assert [r["name"] for r in page["rows"]] == names


async def test_a_record_with_no_date_is_in_no_week_also_with_moves(f) -> None:
    """The log holds a move of an imported deal. Its entry has no date (rule 1), so
    no week draws it."""
    f.deal("D", "Meet 5 > Quote 12", f.machines, log="moves", imported=True)
    body = await weeks_of(f, f.machines, **_OCTOBER)
    assert (body["no_date"], {n for s in body["stages"] for n in s["counts"]}) == (1, {0})


async def test_the_chain_is_the_two_boards_and_a_lead_that_converted_leaves(f) -> None:
    lead = f.lead("L1", "Enquiry 1 > Called 8", f.website)
    deal = f.deal("K1", "Meet 13 > Quote 20", f.machines, lead=lead)
    f.one("UPDATE crm_leads SET converted_deal_id = CAST(:d AS uuid), converted_at = :at "
          "WHERE id = CAST(:l AS uuid)", d=deal, l=lead, at=day(13))
    f.lead("L2", "Enquiry 2", f.website)
    f.deal("alone", "Meet 3", f.machines)
    body = await weeks_of(f, f.website, chain=True, **_OCTOBER)
    got = {(s["half"], s["label"]): s["counts"] for s in body["stages"] if any(s["counts"])}
    assert got == {
        ("lead", "Enquiry"): [2, 1, 1, 1, 1], ("lead", "Called"): [0, 1, 0, 0, 0],
        ("deal", "Meet"): [1, 1, 2, 1, 1], ("deal", "Quote"): [0, 0, 0, 1, 1]}
    alone = await weeks_of(f, f.website, **_OCTOBER)
    assert {s["half"] for s in alone["stages"]} == {"lead"}


async def test_a_record_from_another_pipeline_counts_from_its_first_row_here(f) -> None:
    sid = f.stage_id("Meet")
    moved = f.deal("moved", "Quote 1", f.machines, log="none")
    f.row("deal", moved, "Meet", 1, event="entered", pipeline=f.sales(), to_id=sid)
    f.row("deal", moved, "Quote", 14, from_="Meet", pipeline=f.machines, from_id=sid,
          to_id=f.stage_id("Quote"))
    got = bands_of(await weeks_of(f, f.machines, **_OCTOBER))
    assert got["Quote"] == [0, 0, 1, 1, 1] and got["Meet"] == [0] * 5


async def test_a_deal_that_changed_pipeline_with_no_row_is_an_estimate(f) -> None:
    """The log does not say when it came, so the jump at Now is not a measure."""
    sid = f.stage_id("Meet")
    f.deal("here", "Meet 1", f.machines)
    away = f.deal("away", "Meet 1", f.machines, log="none")
    f.row("deal", away, "Meet", 1, event="entered", pipeline=f.sales(), to_id=sid)
    # It was here, it went away, and no row says that it came back.
    back = f.deal("back", "Meet 1", f.machines)
    f.row("deal", back, "Meet", 9, from_="Meet", pipeline=f.sales(), from_id=sid, to_id=sid)
    body = await weeks_of(f, f.machines, **_OCTOBER)
    assert bands_of(body)["Meet"] == [2, 1, 1, 1, 3]
    assert body["estimated"] == 2


async def test_a_deleted_stage_is_named_so(f) -> None:
    deal = f.deal("D", "Quote 1", f.machines, log="none")
    f.row("deal", deal, "Old name", 1, event="entered", pipeline=f.machines)
    f.row("deal", deal, "Quote", 14, from_="Old name", pipeline=f.machines,
          to_id=f.stage_id("Quote"))
    body = await weeks_of(f, f.machines, **_OCTOBER)
    assert bands_of(body)["Deleted stages"] == [1, 1, 0, 0, 0]
    page = await ok(f, "/reports/cumulative/records", pipeline=f.machines, stage="deal:gone",
                    on="2026-10-04", **_OCTOBER)
    assert [r["name"] for r in page["rows"]] == ["D"]


async def test_a_window_that_ended_ends_at_its_last_day(f) -> None:
    _nine(f)
    body = await weeks_of(f, f.machines, **{"from": "2026-10-01", "to": "2026-10-18"})
    assert [(p["day"][-2:], p["now"]) for p in body["points"]] == [
        ("04", False), ("11", False), ("18", False)]
    assert bands_of(body)["Meet"] == [4, 4, 3]


async def test_recorded_only_leaves_the_estimates_out_and_says_how_many(f) -> None:
    _nine(f)
    body = await weeks_of(f, f.machines, recorded_only=True, **_OCTOBER)
    assert (body["estimates_left_out"], body["estimated"]) == (3, 0)  # D5, D6, D7
    assert bands_of(body)["Trial"] == [0, 0, 1, 1, 1]


def test_the_points_are_weeks_and_then_months() -> None:
    from gateway.routes.crm.flow import _points

    end = date(2026, 10, 30)
    unit, cut, days = _points(date(2026, 10, 30), end)
    assert (unit, cut, days) == ("week", False, [end])
    assert _points(date(2026, 11, 5), end)[2] == [end]  # a window of tomorrow
    # 182 days is 26 weeks. One day more is in months.
    unit, _cut, days = _points(date(2026, 5, 1), end)
    assert (unit, len(days)) == ("week", 27)
    unit, cut, days = _points(date(2026, 4, 30), end)
    assert (unit, cut) == ("month", False)
    assert [d.isoformat() for d in days] == [
        "2026-04-30", "2026-05-31", "2026-06-30", "2026-07-31", "2026-08-31", "2026-09-30",
        "2026-10-30"]
    unit, cut, days = _points(date(2019, 1, 1), end)
    assert (unit, cut, len(days), days[0].isoformat()) == ("month", True, 24, "2024-11-30")
    # A Sunday as the last day is one point, and not two.
    assert _points(date(2026, 10, 12), date(2026, 10, 18))[2] == [date(2026, 10, 18)]


# ── Each random CRM ties up ─────────────────────────────────────────────────


@pytest.mark.parametrize("seed", range(6))
async def test_the_charts_tie_up_on_a_random_crm(f, seed: int) -> None:
    """The flow has the numbers of the funnel, and the last week plus the "no
    date" line is the board, lane by lane."""
    dice = Dice(f, seed)
    dice.fill()
    for pipeline, ask in ((f.website, {}), (f.website, {"owner": "asha@x.test"}),
                          (f.website, {"from": "2026-10-03", "to": "2026-10-06"}),
                          (f.machines, {"recorded_only": True}), (f.machines, {})):
        body = await flow_of(f, pipeline, **ask)
        await check_bands(f, pipeline, body, **ask)
    for pipeline, kind in ((f.website, "lead"), (f.machines, "deal")):
        for ask in ({}, {"recorded_only": True}):
            body = await weeks_of(f, pipeline, **_OCTOBER, **ask)
            board = await lanes(f, kind, pipeline_id=pipeline)
            assert sum(board.values()) > 5
            got = {s["key"]: s["counts"][-1] + s["no_date"] + s["left_out"]
                   for s in body["stages"]}
            assert {k: n for k, n in got.items() if n} == board, (kind, ask)
    chain = await weeks_of(f, f.website, chain=True, **_OCTOBER)
    both = {**await lanes(f, "lead", pipeline_id=f.website),
            **await lanes(f, "deal", pipeline_id=f.machines)}
    got = {s["key"]: s["counts"][-1] + s["no_date"] for s in chain["stages"]}
    assert {k: n for k, n in got.items() if n} == both


# ── The door ────────────────────────────────────────────────────────────────


_ASK = {"start": "lead:deal", "end": "deal:won", "stage": "deal:gone"}


async def test_the_flag_off_is_404_before_any_input_is_checked(f, monkeypatch) -> None:
    for flow, funnel, on in (("", "*", False), (f.b, "*", False), ("*", f.b, False),
                             (f.a, f.a, True)):
        monkeypatch.setattr(get_settings(), "crm_flow_orgs", flow, raising=False)
        monkeypatch.setattr(get_settings(), "crm_funnel_orgs", funnel, raising=False)
        for path in _ROUTES:
            assert (await f.get(path, pipeline=f.machines, **_ASK)).status_code == (
                200 if on else 404), (path, flow, funnel)
            bad = await f.get(path, pipeline="nonsense", recorded_only="maybe", page=0)
            assert bad.status_code == (422 if on else 404), (path, flow)
        assert (await f.get("/mode")).json().get("flow") is (True if on else None)


async def test_a_member_whom_the_access_rule_does_not_admit_gets_403(f) -> None:
    rep = _principal("rep@flow-r8.test", f.a, "feature:crm")
    for path in _ROUTES:
        assert (await f.get(path, user=rep, pipeline=f.machines, **_ASK)).status_code == 403


async def test_a_mirror_organization_gets_409(f) -> None:
    _set_mode(f.p, f.a, "mirror")
    for path in _ROUTES:
        assert (await f.get(path, pipeline=f.machines, **_ASK)).status_code == 409
    assert "flow" not in (await f.get("/mode")).json()


async def test_another_organization_shows_nothing(f) -> None:
    for n in range(3):
        f.lead(f"B{n}", "New 1", None, source="Theirs", org=f.b)
    theirs = f.pipeline("Theirs", [], org=f.b)
    stage = f.stage_id("New", "lead", f.b)
    for path in _ROUTES:
        res = await f.get(path, pipeline=theirs, **_ASK)
        assert res.status_code == 404, path
        assert "Theirs" not in (await f.get(path, pipeline="leads", **_ASK)).text
    res = await f.get("/reports/cumulative/records", pipeline="leads", stage=f"lead:{stage}")
    assert res.status_code == 404
    body = await flow_of(f, "leads")
    assert body["entered"] == 0 and body["bands"] == []
    # The default list of leads goes on into the default deal pipeline.
    assert body["feeds"]["id"] == f.sales()


async def test_an_empty_pipeline_and_a_bad_day(f) -> None:
    body = await weeks_of(f, f.machines)
    assert [p["now"] for p in body["points"]] == [True]
    assert {n for s in body["stages"] for n in s["counts"]} == {0}
    for ask in ({"on": "soon"}, {"on": "2026-10-04", "stage": "deal:\x00"},
                {"from": "2026-10-05", "to": "2026-10-01"}):
        res = await f.get("/reports/cumulative/records",
                          **{"pipeline": f.machines, "stage": "deal:gone", **ask})
        assert res.status_code == 422, ask
    # A window of tomorrow: the point is now.
    ahead = await weeks_of(f, f.machines, **{"from": "2027-01-01", "to": "2027-02-01"})
    assert [p["day"] for p in ahead["points"]] == ["2026-10-30"]


async def test_the_statements_do_not_grow_with_the_records(f) -> None:
    async def cost() -> list[int]:
        out = []
        for path in ("/reports/flow", "/reports/cumulative"):
            with statements() as seen:
                await ok(f, path, pipeline=f.website, chain=True, **_OCTOBER)
            log = next(i for i, s in enumerate(seen) if "crm_status_changes" in s)
            assert any("enable_nestloop" in s for s in seen[:log])
            out.append(len(seen))
        return out

    before = await cost()
    for n in range(10):
        lead = f.lead(f"L{n}", "Enquiry 1 > Called 2 > Won 3", f.website, source=f"S{n}")
        f.deal(f"D{n}", "Meet 3", f.machines, lead=lead)
    assert await cost() == before
