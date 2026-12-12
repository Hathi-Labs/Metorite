"""R8 fence — leads by month, and which source pays (CRX rung 5d, task 6126).

Spec: ``project-docs/specs/crm_complete.md`` §7a 5d. Each rule of
``routes/crm/cohorts.py`` has a test here, on a real Postgres with RLS forced.
The test of random CRMs holds the numbers to Win/loss, to the funnel and to a
second count in Python. Each test names the mutation that turns it red.
"""

from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from statistics import median
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import event
from sqlalchemy.engine import Engine

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _principal, _set_mode
from tests.unit.test_crm_funnel_v2_r8 import (  # noqa: F401 — fixtures
    TODAY,
    _admin,
    day,
    reached,
    w,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MONTHS, _SOURCES = "/reports/cohorts", "/reports/sources"
_ROUTES = {
    _MONTHS: {}, _SOURCES: {},
    f"{_MONTHS}/records": {"month": "2026-10"},
    f"{_SOURCES}/records": {"source": "none"},
}


@pytest.fixture
async def c(w, monkeypatch):  # noqa: F811 — a fixture
    """The funnel world, with the two reports and the touch on."""
    for flag in ("crm_cohorts_orgs", "crm_touch_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_value_groups_orgs", "", raising=False)
    return w


async def read(c: Any, path: str, user: Any = None, **ask: Any) -> dict[str, Any]:
    res = await c.get(path, user=user, **ask)
    assert res.status_code == 200, res.text
    return res.json()


def worth(c: Any, deal: str, amount: float | None, currency: str = "INR",
          source: str | None = None, closed: float = 20) -> str:
    c.one("UPDATE crm_deals SET amount = :a, currency = :c, lead_source = :s, closed_at = :d "
          "WHERE id = CAST(:i AS uuid)", a=amount, c=currency, s=source, d=day(closed), i=deal)
    return deal


def touched(c: Any, lead: str, first: dict | None, latest: dict | None) -> str:
    c.one("UPDATE crm_leads SET first_touch = CAST(:f AS jsonb), latest_touch = "
          "CAST(:l AS jsonb) WHERE id = CAST(:i AS uuid)", i=lead,
          f=json.dumps(first) if first else None, l=json.dumps(latest) if latest else None)
    return lead


def brief(body: dict[str, Any]) -> dict[str, tuple[Any, ...]]:
    """The name of each source → (leads, deals, won, the money)."""
    return {r["name"]: (r["leads"], r["deals"], r["won"],
                        {m["currency"]: m["amount"] for m in r["won_amounts"]})
            for r in body["rows"]}


async def check_sources(c: Any, body: dict[str, Any], **ask: Any) -> None:
    """The rows add up to the total, and each number opens its records."""
    total = body["total"]
    for part in ("leads", "deals", "won"):
        assert sum(r[part] for r in body["rows"]) == total[part], part
    money: Counter[str] = Counter()
    for row in body["rows"]:
        for m in row["won_amounts"]:
            money[m["currency"]] += m["amount"]
        for what in ("leads", "deals", "won"):
            seen: list[dict[str, Any]] = []
            while True:
                page = await read(c, f"{_SOURCES}/records", source=row["key"], what=what,
                                  page=len(seen) // 50 + 1, **ask)
                assert page["total"] == row[what], (row["name"], what)
                assert len(page["rows"]) <= 50
                seen += page["rows"]
                if not page["rows"] or len(seen) >= page["total"]:
                    break
            assert len({r["id"] for r in seen}) == len(seen) == row[what]
            assert {r["kind"] for r in seen} <= {"lead" if what == "leads" else "deal"}
            if what == "won":
                for m in row["won_amounts"]:
                    assert m["amount"] == pytest.approx(sum(
                        r["amount"] or 0 for r in seen if r["currency"] == m["currency"]))
    assert dict(money) == pytest.approx({m["currency"]: m["amount"] for m in total["won_amounts"]})


async def check_months(c: Any, body: dict[str, Any], **ask: Any) -> None:
    for row in body["months"]:
        for what in ("entered", "deals", "won"):
            page = await read(c, f"{_MONTHS}/records", month=row["month"], what=what, **ask)
            assert page["total"] == row[what], (row["month"], what)
            assert len(page["rows"]) == min(50, row[what])
    page = await read(c, f"{_MONTHS}/records", month="undated", **ask)
    assert page["total"] == body["undated"]


def test_this_suite_is_named_in_the_must_run_list() -> None:
    assert "tests/unit/test_crm_cohorts_r8.py" in r8_lists.must_run()


# ── The months ──────────────────────────────────────────────────────────────


async def test_a_month_counts_the_leads_that_came_in_during_it(c) -> None:
    """Mutations: the month of UTC and not of the CRM; an undated lead in a
    month; a month with no lead left out."""
    c.lead("October", "New 5", None)
    c.deal("D1", "Meet 6 > Won 9", c.machines, lead=c.lead("won", "New 2", c.website))
    c.deal("D2", "Meet 8", c.sales(), lead=c.lead("a deal", "New 3", None))
    c.lead("July", "New -90", None)
    c.lead("undated", "New 1", None, log="none", imported=True)
    body = await read(c, _MONTHS)
    assert [(m["month"], m["entered"], m["deals"], m["won"]) for m in body["months"]] == [
        ("2026-10", 3, 2, 1), ("2026-09", 0, 0, 0), ("2026-08", 0, 0, 0), ("2026-07", 1, 0, 0)]
    assert body["undated"] == 1 and body["pipeline"] is None
    await check_months(c, body)
    # One lead pipeline, the default list, and the dates.
    one = await read(c, _MONTHS, pipeline=c.website)
    assert [m["entered"] for m in one["months"]] == [1] and one["pipeline"]["name"] == "Website"
    default = await read(c, _MONTHS, pipeline="leads")
    assert default["months"][0]["entered"] == 2
    dated = await read(c, _MONTHS, from_="2026-10-01", to="2026-10-03")
    assert [(m["month"], m["entered"]) for m in dated["months"]] == [("2026-10", 2)]
    await check_months(c, dated, from_="2026-10-01", to="2026-10-03")


async def test_a_month_is_a_month_of_the_crm_zone(c, monkeypatch) -> None:
    """Mutation: the month of UTC."""
    from gateway.routes.crm import cohorts

    async def zone(_db: Any, _org: Any) -> str:
        return "Asia/Kolkata"

    monkeypatch.setattr(cohorts, "crm_zone", zone)
    # 31 October, 20:00 UTC. It is November in India.
    c.lead("late", "New 31.34", None)
    body = await read(c, _MONTHS)
    assert [m["month"] for m in body["months"]] == ["2026-11"] and body["zone"] == "Asia/Kolkata"
    await check_months(c, body)
    assert (await read(c, _MONTHS, to="2026-10-31"))["months"] == []


async def test_the_days_are_a_median_of_5_recorded_leads(c) -> None:
    """Mutations: an estimate as a sample; a median of 4 samples."""
    for n in range(4):
        c.deal(f"D{n}", f"Meet {3 + n} > Won {10 + n}", c.machines,
               lead=c.lead(f"L{n}", "Enquiry 1", c.website))
    # An estimate: the lead has no history.
    c.deal("E", "Meet 30 > Won 30", c.machines,
           lead=c.lead("E", "Enquiry 1", c.website, log="none"))
    row = (await read(c, _MONTHS))["months"][0]
    assert (row["deals"], row["won"]) == (5, 5)
    assert (row["days_to_deal"], row["deal_samples"], row["days_to_won"]) == (None, 4, None)
    c.deal("D4", "Meet 7 > Won 14", c.machines, lead=c.lead("L4", "Enquiry 1", c.website))
    row = (await read(c, _MONTHS))["months"][0]
    assert (row["days_to_deal"], row["deal_samples"]) == (median([2, 3, 4, 5, 6]), 5)
    assert (row["days_to_won"], row["won_samples"]) == (median([9, 10, 11, 12, 13]), 5)


# ── The sources ─────────────────────────────────────────────────────────────


async def test_a_source_holds_its_leads_its_deals_and_its_money(c) -> None:
    """Mutations: two currencies in one sum; a lead counted once for each deal;
    a deal that is not won with money; an empty currency left out."""
    web = c.lead("L1", "Enquiry 1", c.website, source="Website")
    worth(c, c.deal("D1", "Meet 2 > Won 3", c.machines, lead=web), 100)
    worth(c, c.deal("D2", "Qualification 2 > Won 4", c.sales(), lead=web), 40, "USD")
    worth(c, c.deal("D3", "Meet 2", c.machines, lead=web), 900)
    c.lead("L2", "Enquiry 1", c.website, source="web site ")
    show = c.lead("L3", "New 1", None, source="Trade show")
    worth(c, c.deal("D4", "Meet 2 > Won 3 > Lost 4", c.machines, lead=show), 70)
    blank = c.lead("L4", "New 1", None, source="  ")
    worth(c, c.deal("D5", "Meet 2 > Won 3", c.machines, lead=blank), 5, "")
    c.lead("L5", "New 1", None)
    # The deal of a form, with no lead.
    worth(c, c.deal("D6", "Meet 2 > Won 3", c.machines), 7, "usd", source="Website")
    worth(c, c.deal("D7", "Meet 2 > Won 3", c.machines), None)
    body = await read(c, _SOURCES)
    assert brief(body) == {
        "Website": (2, 4, 3, {"INR": 100.0, "USD": 47.0}),
        "Trade show": (1, 1, 0, {}),
        "No source": (2, 2, 2, {"INR": 5.0}),
    }
    assert [r["name"] for r in body["rows"]] == ["Website", "Trade show", "No source"]
    assert body["total"]["leads"] == 5
    await check_sources(c, body)
    # One pipeline holds its leads, and no deal with no lead.
    one = await read(c, _SOURCES, pipeline=c.website)
    assert brief(one) == {"Website": (2, 3, 2, {"INR": 100.0, "USD": 40.0})}
    await check_sources(c, one, pipeline=c.website)
    dated = await read(c, _SOURCES, from_="2026-10-02")
    assert brief(dated) == {"Website": (0, 1, 1, {"USD": 7.0}), "No source": (0, 1, 1, {"INR": 0.0})}
    await check_sources(c, dated, from_="2026-10-02")


async def test_a_deal_of_a_lead_with_no_source_has_its_own(c) -> None:
    """The rule of ``funnel._filters``. Mutations: the deal under "No source"; its
    own source over the one of its lead."""
    blank = c.lead("L1", "New 1", None, source="  ")
    worth(c, c.deal("D1", "Meet 2 > Won 3", c.machines, lead=blank), 9, source="Website")
    show = c.lead("L2", "New 1", None, source="Trade show")
    worth(c, c.deal("D2", "Meet 2 > Won 3", c.machines, lead=show), 4, source="Website")
    for touch in ("first", "latest"):
        body = await read(c, _SOURCES, touch=touch)
        assert brief(body) == {"Website": (0, 1, 1, {"INR": 9.0}),
                               "Trade show": (1, 1, 1, {"INR": 4.0}), "No source": (1, 0, 0, {})}
        await check_sources(c, body, touch=touch)
    funnel = await c.funnel(c.machines, source="Website")
    assert (funnel["entered"], funnel["won"]) == (1, 1)


async def test_the_owner_of_the_lead_decides(c) -> None:
    mine = c.lead("mine", "New 1", None, owner=" Asha@X.test ", source="A")
    worth(c, c.deal("not mine", "Meet 2 > Won 3", c.machines, lead=mine, owner="b@x.test"), 9)
    c.lead("other", "New 1", None, owner="b@x.test", source="B")
    worth(c, c.deal("alone", "Meet 2 > Won 3", c.machines, owner="b@x.test"), 4, source="B")
    assert brief(await read(c, _SOURCES, owner="asha@x.test")) == {"A": (1, 1, 1, {"INR": 9.0})}
    assert brief(await read(c, _SOURCES, owner="b@x.test")) == {"B": (1, 1, 1, {"INR": 4.0})}
    assert (await read(c, _MONTHS, owner="asha@x.test"))["months"][0]["entered"] == 1


async def test_the_latest_touch_moves_a_deal_and_splits_no_money(c, monkeypatch) -> None:
    """Mutations: the tag of a first touch over the field; both touches of a
    lead; the switch for an org off the touch flag."""
    one, two = {"tag": "ads", "at": "2026-10-01"}, {"tag": "Newsletter", "at": "2026-10-09"}
    moved = touched(c, c.lead("moved", "New 1", None, source="Website"), one, two)
    worth(c, c.deal("D1", "Meet 2 > Won 3", c.machines, lead=moved), 100)
    # One form only: the field of the lead says more than the tag.
    touched(c, c.lead("one form", "New 1", None, source="Website"), one, one)
    # A later form with no tag says nothing.
    touched(c, c.lead("no tag", "New 1", None, source="Chat"), None, {"page": "x.test"})
    touched(c, c.lead("only later", "New 1", None), None, two)
    first = await read(c, _SOURCES)
    assert first["touch"] == "first"
    assert brief(first) == {"Website": (2, 1, 1, {"INR": 100.0}), "Chat": (1, 0, 0, {}),
                            "No source": (1, 0, 0, {})}
    latest = await read(c, _SOURCES, touch="latest")
    assert brief(latest) == {"Newsletter": (2, 1, 1, {"INR": 100.0}),
                             "Website": (1, 0, 0, {}), "Chat": (1, 0, 0, {})}
    assert first["total"] == latest["total"] and latest["touch"] == "latest"
    await check_sources(c, latest, touch="latest")
    monkeypatch.setattr(get_settings(), "crm_touch_orgs", c.b, raising=False)
    off = await read(c, _SOURCES, touch="latest")
    assert brief(off) == brief(first) and off["touch"] is None
    assert (await c.get(_SOURCES, touch="middle")).status_code == 422


@pytest.mark.parametrize("groups", [False, True])
async def test_a_source_row_has_the_count_of_the_funnel(c, monkeypatch, groups: bool) -> None:
    """One source has one count in the two reports. Mutations: no groups; a
    suggestion as a group; the groups of another company."""
    if groups:
        monkeypatch.setattr(get_settings(), "crm_value_groups_orgs", "*", raising=False)
        from tests.unit.test_crm_forms_r8 import _call

        for org, values in ((c.a, ["Website", "Chat"]), (c.b, ["Referral", "Expo"])):
            res = await _call(c.p, _admin(org), "POST", "/value-groups", {
                "entity": "leads", "field": "lead_source", "label": "Online", "values": values})
            assert res.status_code == 201, res.text
    for n, source in enumerate(("Website", "WEB site", "Web-site", "Chat", "Referral", "Expo",
                                "C++", "C", "--", None)):
        c.lead(f"L{n}", "Enquiry 1", c.website, source=source)
    body = await read(c, _SOURCES, pipeline=c.website)
    names = {r["name"] for r in body["rows"]}
    assert ("Online" in names) is groups and ("Chat" in names) is not groups
    assert {"Referral", "Expo", "C++", "C", "No source"} <= names
    assert next(r for r in body["rows"] if r["name"] in ("Online", "WEB site"))["leads"] == (
        4 if groups else 3)
    for row in body["rows"]:
        if row["name"] != "No source":
            funnel = await c.funnel(c.website, source=row["name"], chain=True)
            assert funnel["entered"] == row["leads"], row["name"]
    await check_sources(c, body, pipeline=c.website)


# ── Random CRMs ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("seed", range(5))
async def test_on_a_random_crm_the_money_is_the_one_of_win_loss(c, monkeypatch, seed: int) -> None:
    """Each deal of the CRM is in one source row. So the money of the rows is the
    money of Win/loss, for the same deals, in each currency. The leads of the
    rows are all the leads. Mutations: a join that drops or doubles a deal."""
    from gateway.routes.crm import reports

    monkeypatch.setattr(reports, "now", lambda: day(TODAY))
    rng = random.Random(seed)
    pick = rng.choice
    sources = ["Website", "web site", "Chat", "Trade show", "", None]
    leads: list[str] = []
    months: Counter[str] = Counter()
    undated = 0
    want: dict[str, Counter[str]] = defaultdict(Counter)
    for n in range(24):
        at, gone = pick([-70, -40, -10, 2, 9]), rng.random() < 0.15
        source = pick(sources)
        leads.append(c.lead(f"L{n}", f"New {at}", pick([None, c.website]), source=source,
                            log="none" if gone else "full", imported=gone))
        undated += gone
        if not gone:
            months[day(at).strftime("%Y-%m")] += 1
        want[{"Website": "w", "web site": "w", "Chat": "c", "Trade show": "t"}.get(source, "-")][
            "leads"] += 1
    # Noise of the other company.
    worth(c, c.deal("theirs", "Qualification 1 > Won 2", None, org=c.b,
                    lead=c.lead("theirs", "New 1", None, source="Website", org=c.b)), 1e6)
    for n in range(20):
        lead = pick(leads) if rng.random() < 0.7 else None
        end = pick(["Won", "Won", "Lost", "Meet"])
        path = f"Meet {10 + n % 5}" + ("" if end == "Meet" else f" > {end} {16 + n % 5}")
        worth(c, c.deal(f"D{n}", path, pick([c.machines, c.sales(), None]), lead=lead),
              pick([None, 10, 25.5, 400]), pick(["", "INR", "usd ", "EUR"]),
              source=pick(sources))
    loss = await read(c, "/reports/win-loss")
    for touch in ("first", "latest"):
        body = await read(c, _SOURCES, touch=touch)
        await check_sources(c, body, touch=touch)
        total = body["total"]
        assert (total["leads"], total["deals"], total["won"]) == (24, 20, loss["won"])
        money = {m["currency"]: m["amount"] for m in total["won_amounts"]}
        theirs = {loss["currency"]: loss["won_amount"],
                  **{o["currency"]: o["won_amount"] for o in loss["others"]}}
        assert {k: v for k, v in theirs.items() if v} == pytest.approx(
            {k: v for k, v in money.items() if v})
        assert body["rows"][-1]["key"] == "none"
        assert sorted(r["leads"] for r in body["rows"] if r["leads"]) == sorted(
            n["leads"] for n in want.values())
    by_month = await read(c, _MONTHS)
    assert {m["month"]: m["entered"] for m in by_month["months"] if m["entered"]} == dict(months)
    assert by_month["undated"] == undated
    await check_months(c, by_month)
    for pipeline in (c.website, "leads"):
        mine = await read(c, _MONTHS, pipeline=pipeline)
        funnel = await c.funnel(pipeline, chain=True)
        assert sum(m["entered"] for m in mine["months"]) + mine["undated"] == funnel["entered"]
        dated = await read(c, _MONTHS, pipeline=pipeline, from_="2026-01-01")
        funnel = await c.funnel(pipeline, chain=True, from_="2026-01-01")
        assert sum(m["entered"] for m in dated["months"]) == funnel["entered"]
        assert sum(m["deals"] for m in dated["months"]) == reached(funnel)["Deal created"]


# ── The pages of the records ────────────────────────────────────────────────


async def test_the_records_of_a_number_come_in_pages(c) -> None:
    """The deals with no lead come after the others, and none is missed or
    comes twice. Mutation: the second part starts at the skip of the page."""
    lead = c.lead("L", "New 1", None)
    for n in range(30):
        worth(c, c.deal(f"A{n}", "Meet 2 > Won 3", c.machines, lead=lead), 1)
        worth(c, c.deal(f"B{n}", "Meet 2 > Won 3", c.machines), 1)
    body = await read(c, _SOURCES)
    assert body["total"]["won"] == 60
    await check_sources(c, body)
    page = await read(c, f"{_SOURCES}/records", source="none", what="won", page=2)
    assert (page["total"], len(page["rows"]), page["rows"][0]["currency"]) == (60, 10, "INR")
    nothing = await read(c, f"{_SOURCES}/records", source="value:not here", what="won")
    assert (nothing["total"], nothing["rows"]) == (0, [])


# ── The door ────────────────────────────────────────────────────────────────


async def test_the_flag_off_is_404_and_no_sql(c, monkeypatch) -> None:
    """Both flags are needed. Mutation: one flag is enough."""
    said: list[str] = []

    def hear(_conn, _cur, statement, *_rest) -> None:
        if "crm_leads" in statement or "crm_deals" in statement:
            said.append(statement)

    for funnel, cohorts, on in (("*", "", False), ("*", c.b, False), ("", "*", False),
                                (c.a, c.a, True), ("*", f"{c.b},{c.a.upper()}", True)):
        monkeypatch.setattr(get_settings(), "crm_funnel_orgs", funnel, raising=False)
        monkeypatch.setattr(get_settings(), "crm_cohorts_orgs", cohorts, raising=False)
        for path, ask in _ROUTES.items():
            said.clear()
            event.listen(Engine, "before_cursor_execute", hear)
            try:
                res = await c.get(path, **ask)
            finally:
                event.remove(Engine, "before_cursor_execute", hear)
            assert res.status_code == (200 if on else 404), (path, funnel, cohorts)
            assert bool(said) is on, (path, said[:1])
            bad = await c.get(path, pipeline="nonsense", page=0, from_="soon")
            assert bad.status_code == (422 if on else 404)
        mode = (await c.get("/mode")).json()
        assert mode.get("cohorts") is (True if on else None)


async def test_a_member_with_no_win_loss_sees_no_money(c) -> None:
    for user in (_principal("rep@cohorts-r8.test", c.a, "feature:crm"),
                 _principal("nobody@cohorts-r8.test", c.a)):
        loss = await c.get("/reports/win-loss", user=user)
        for path, ask in _ROUTES.items():
            assert (await c.get(path, user=user, **ask)).status_code == loss.status_code == 403


async def test_a_mirror_organization_gets_409(c) -> None:
    _set_mode(c.p, c.a, "mirror")
    for path, ask in _ROUTES.items():
        res = await c.get(path, **ask)
        assert res.status_code == 409 and res.json()["detail"]["code"] == "mirror_mode_cohorts"
    assert "cohorts" not in (await c.get("/mode")).json()


async def test_another_organization_adds_nothing(c) -> None:
    """Mutation: a read with no organization."""
    lead = c.lead("theirs", "New 1", None, source="Website", org=c.b)
    theirs = c.pipeline("Website", ["New"], "lead", org=c.b)
    worth(c, c.deal("theirs", "Qualification 1 > Won 2", None, lead=lead, org=c.b), 500)
    worth(c, c.deal("theirs, alone", "Qualification 1 > Won 2", None, org=c.b), 500)
    c.lead("ours", "New 1", None, source="Website")
    body = await read(c, _SOURCES)
    assert brief(body) == {"Website": (1, 0, 0, {})}
    assert [m["entered"] for m in (await read(c, _MONTHS))["months"]] == [1]
    key = body["rows"][0]["key"]
    for what, n in (("leads", 1), ("deals", 0), ("won", 0)):
        page = await read(c, f"{_SOURCES}/records", source=key, what=what)
        assert page["total"] == n
    page = await read(c, f"{_MONTHS}/records", month="2026-10")
    assert [r["name"] for r in page["rows"]] == ["ours"]
    for path, ask in _ROUTES.items():
        assert (await c.get(path, pipeline=theirs, **ask)).status_code == 404
    other = brief(await read(c, _SOURCES, user=_admin(c.b)))
    assert other["Website"] == (1, 1, 1, {"INR": 500.0}) and other["No source"][2] == 1


async def test_a_bad_input_says_what_to_do(c) -> None:
    for path, ask in _ROUTES.items():
        for bad, status, words in (
            ({"pipeline": "not-an-id"}, 404, "does not exist"),
            ({"pipeline": c.machines}, 422, "That is a deal pipeline"),
            ({"from_": "2026-10-09", "to": "2026-10-08"}, 422, "after the end date"),
            ({"owner": "a\x00b"}, 422, "NUL"),
        ):
            res = await c.get(path, **{**ask, **bad})
            assert res.status_code == status and words in str(res.json()["detail"]), res.text
    for month in ("2026-13", "October", "2026-1", ""):
        assert (await c.get(f"{_MONTHS}/records", month=month)).status_code == 422
    empty = await read(c, _SOURCES)
    assert empty["rows"] == [] and empty["total"]["won_amounts"] == []
    assert (await read(c, _MONTHS))["months"] == []


# ── The journey strip ───────────────────────────────────────────────────────


async def test_the_strip_says_the_first_touch_for_an_org_on_the_flag(c, monkeypatch) -> None:
    """Mutation: the touch for an org off ``CRM_TOUCH_ORGS``."""
    monkeypatch.setattr(get_settings(), "crm_journey_strip_orgs", "*", raising=False)
    touch = {"tag": "ads", "at": "2026-10-01T09:00:00+00:00", "page": "https://x.test/pro"}
    lead = touched(c, c.lead("L", "New 1", None), touch, {"tag": "later"})
    deal = c.deal("D", "Meet 2", c.machines, lead=lead)
    alone = c.deal("a form", "Meet 2", c.machines)
    c.one("UPDATE crm_deals SET first_touch = CAST(:t AS jsonb) WHERE id = CAST(:i AS uuid)",
          t=json.dumps(touch), i=alone)
    plain = c.lead("plain", "New 1", None)
    said = {"words": "ads, /pro", "at": "2026-10-01T09:00:00+00:00"}
    for path in (f"/leads/{lead}", f"/deals/{deal}", f"/deals/{alone}"):
        assert (await read(c, f"{path}/journey"))["first_touch"] == said
    assert "first_touch" not in await read(c, f"/leads/{plain}/journey")
    timeline = await read(c, f"/leads/{lead}/timeline", offset=0)
    assert "first_touch" not in timeline["journey"]
    monkeypatch.setattr(get_settings(), "crm_touch_orgs", c.b, raising=False)
    for path in (f"/leads/{lead}", f"/deals/{deal}", f"/deals/{alone}"):
        assert "first_touch" not in await read(c, f"{path}/journey")
