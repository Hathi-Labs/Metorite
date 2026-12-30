"""R8 — the sales stretch of the Company map (MAP-3, task 5812).

Spec: ``project-docs/specs/proactive_agent.md`` §13.10. Code:
``gateway/routes/crm/company_map.py``. Its module docstring holds the rules that
this file calls by number.

Against a REAL Postgres, through the real ``/crm`` router, as the role with no
BYPASSRLS, with two organizations. The seed reads as the one of the funnel
(``test_crm_funnel_v2_r8.py``): ``"Meet 3 > Quote 5 > Won 20"`` came in at Meet
on day 3. Day *n* is *n* October 2026 at noon, and today is day 30. So each
number below is counted by hand, and the comment beside it says how.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _call, _principal
from tests.unit.test_crm_funnel_v2_r8 import (  # noqa: F401 — fixtures
    TODAY,
    _admin,
    day,
    w,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MAP, _RECORDS = "/reports/company-map", "/reports/company-map/records"


@pytest.fixture
async def m(w, monkeypatch):  # noqa: F811 — a fixture
    """The funnel world, with the map on and its clock frozen at day 30."""
    from gateway.routes.crm import company_map

    monkeypatch.setattr(get_settings(), "company_map_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_value_groups_orgs", "", raising=False)
    monkeypatch.setattr(company_map, "now", lambda: day(TODAY))
    return w


async def read(m: Any, path: str = _MAP, user: Any = None, **ask: Any) -> dict[str, Any]:
    res = await m.get(path, user=user, **ask)
    assert res.status_code == 200, res.text
    return res.json()


def worth(m: Any, deal: str, amount: float | None, currency: str = "INR",
          source: str | None = None, company: str | None = None) -> str:
    """The amount of a deal, its source and its account, by the industry."""
    firm = None
    if company is not None:
        firm = m.one(
            "INSERT INTO crm_companies (organization_id, name, industry) "
            "VALUES (CAST(:o AS uuid), :n, :i) RETURNING id",
            o=m.a, n=f"Firm of {deal[:8]}", i=company)
    m.one("UPDATE crm_deals SET amount = :a, currency = :c, lead_source = :s, "
          "company_id = CAST(:f AS uuid) WHERE id = CAST(:i AS uuid)",
          a=amount, c=currency, s=source, f=str(firm) if firm else None, i=deal)
    return deal


def logged(m: Any, lead: str, at: float, type_: str = "call", source: str | None = None,
           by: str = "rep@map-r8.test") -> str:
    """One activity on a lead, at noon of day *at*. *source* stands in ``meta``."""
    import json

    m.one("INSERT INTO crm_activities (organization_id, type, subject, lead_id, created_by, "
          "meta, created_at, occurred_at) VALUES (CAST(:o AS uuid), :t, 'x', CAST(:l AS uuid), "
          ":b, CAST(:meta AS jsonb), :at, :at)", o=m.a, t=type_, l=lead, b=by,
          meta=json.dumps({"source": source}) if source else None, at=day(at))
    return lead


def kind(m: Any, lead: str, industry: str | None) -> str:
    m.one("UPDATE crm_leads SET industry = :x WHERE id = CAST(:i AS uuid)", x=industry, i=lead)
    return lead


def seed(m: Any) -> dict[str, str]:
    """The hand-counted CRM of org A. Each line says where the enquiry ends."""
    ids: dict[str, str] = {}
    # Not answered: open, never moved, never touched, 28 and 25 days old. The
    # web form that made L3 wrote its note: a creation, not an answer.
    ids["L1"] = kind(m, m.lead("L1", "New 2", source="Web"), "Medical")
    ids["L3"] = kind(m, m.lead("L3", "New 5", source="web"), "medical ")
    logged(m, ids["L3"], 5, "note", source="form", by="visitor@site.test")
    # Waiting: 2 days old, so not late yet.
    ids["L2"] = m.lead("L2", "New 28")
    # Waiting: a call on day 10 answered it.
    ids["L4"] = logged(m, m.lead("L4", "New 5"), 10)
    # Waiting: it moved, and it moved back to New.
    ids["L5"] = m.lead("L5", "New 3 > Contacted 4 > New 6")
    # Lost before a quote, by a lead stage and by a deal with no amount.
    ids["L6"] = kind(m, m.lead("L6", "New 2 > Lost 6", reason="No budget"), "Auto")
    ids["L11"] = m.lead("L11", "New 3")
    m.deal("X11", "Meet 4 > Lost 8", m.machines, lead=ids["L11"], reason="Price")
    # Won: 1,00,000 by Medical. Its quote came 2 days after the enquiry.
    ids["L7"] = m.lead("L7", "New 1 > Contacted 2")
    ids["X7"] = worth(m, m.deal("X7", "Meet 3 > Quote 5 > Won 20", m.machines,
                                lead=ids["L7"]), 100000, company="Medical")
    # Lost after its quote: 50,000 by Auto (the account has no industry, the lead has).
    ids["L8"] = kind(m, m.lead("L8", "New 1"), "Auto")
    ids["X8"] = worth(m, m.deal("X8", "Meet 4 > Quote 6 > Lost 9", m.machines,
                                lead=ids["L8"], reason="Price"), 50000, company="")
    # Open quotes: 30,000 with no segment, and 10,000 by Auto.
    ids["L9"] = m.lead("L9", "New 2", source="Expo")
    ids["X9"] = worth(m, m.deal("X9", "Meet 5", m.machines, lead=ids["L9"]), 30000)
    ids["L16"] = kind(m, m.lead("L16", "New 4"), "Auto")
    ids["X16"] = worth(m, m.deal("X16", "Meet 6 > Quote 7", m.machines, lead=ids["L16"]), 10000)
    # A deal with no amount is no quote: it waits at Enquiries.
    ids["L10"] = m.lead("L10", "New 2")
    m.deal("X10", "Meet 5", m.machines, lead=ids["L10"])
    # Won in dollars: it counts, and it adds no rupee.
    ids["L12"] = kind(m, m.lead("L12", "New 1"), "Tools")
    worth(m, m.deal("X12", "Meet 2 > Won 9", m.machines, lead=ids["L12"]), 20000, "USD")
    # A deal with no lead is an enquiry too: won, 40,000 by Medical, from a partner.
    ids["D15"] = worth(m, m.deal("D15", "Meet 6 > Won 12", m.machines), 40000,
                       source="Partner", company="Medical")
    # Out of the period: an import with no entry day, and a lead of last year
    # with a quote that is open now.
    ids["L13"] = m.lead("L13", "New 1", log="none", imported=True)
    ids["L14"] = m.lead("L14", "New -400")
    worth(m, m.deal("X14", "Meet -399 > Quote -390", m.machines, lead=ids["L14"]), 70000)
    # Org B: a won deal that A never counts.
    m.deal("B1", "Qualification 2 > Won 5", org=m.b)
    return ids


def stage(body: dict[str, Any], key: str) -> dict[str, Any]:
    return next(s for s in body["stages"] if s["key"] == key)


def leak(body: dict[str, Any], key: str) -> dict[str, Any]:
    return next(x for x in [*body["money_leaks"], *body["count_leaks"]] if x["key"] == key)


def parts(item: dict[str, Any]) -> dict[str, tuple[int, float]]:
    return {p["label"]: (p["records"], p["value"]) for p in item["parts"]}


def check_sums(body: dict[str, Any]) -> None:
    """Rule 4: the period adds up on the wire, with no term that a test derives.
    Rule 7: each part list adds up."""
    enq, quo, won = (stage(body, k) for k in ("enquiries", "quotes", "won"))
    lost = leak(body, "lost")
    assert enq["records"] == (enq["went_on"] + leak(body, "not_answered")["records"]
                              + leak(body, "lost_before_quote")["records"]
                              + enq["waiting_records"])
    assert quo["records"] == won["records"] + lost["records"] + quo["waiting_records"]
    assert quo["value"] == pytest.approx(won["value"] + lost["value"] + quo["waiting_value"])
    for item in [*body["stages"], *body["money_leaks"], *body["count_leaks"]]:
        assert sum(p["records"] for p in item["parts"]) == item["records"], item["key"]
    for item in [*body["stages"], *body["money_leaks"]]:
        assert sum(p["value"] for p in item["parts"]) == pytest.approx(item["value"]), item["key"]
    assert enq["value"] == quo["value"], "an enquiry has no value of its own"


def test_this_suite_is_named_in_the_must_run_list() -> None:
    assert "tests/unit/test_crm_company_map_r8.py" in r8_lists.must_run()


# ── The hand count ──────────────────────────────────────────────────────────


async def test_the_stretch_matches_the_hand_count(m) -> None:
    """Rules 1 to 7, split by segment. Mutations: a deal with no lead left out
    (D15 is gone); two currencies added (the won value grows by 20,000); the
    lead industry not read (L8 and L16 leave Auto); the period not read (L14 counts)."""
    seed(m)
    body = await read(m)
    check_sums(body)
    assert (body["stretch"], body["period"], body["split"]) == ("sales", "12m", "segment")
    assert (body["date_from"], body["date_to"], body["zone"]) == ("2025-10-31", "2026-10-30", "UTC")
    assert (body["scope"], body["owner"], body["currency"]) == ("all", None, "INR")
    assert (body["quote_source"], body["discounts_known"]) == ("deal_amount", False)
    # L1-L12, L16 and D15. L13 has no entry day, and L14 came in last year.
    enq, quo, won = (stage(body, k) for k in ("enquiries", "quotes", "won"))
    assert (enq["records"], enq["value"]) == (14, 230000)
    # X7, X8, X9, X12, X16 and D15. X12 is in dollars.
    assert (quo["records"], quo["value"]) == (6, 230000)
    # X7, X12 and D15.
    assert (won["records"], won["value"]) == (3, 140000)
    assert body["other_currencies"] == [
        {"currency": "USD", "quotes": 20000, "won": 20000, "lost": 0}]
    # The period: L2, L4, L5 and L10 wait (L1 and L3 are not answered). X9 and
    # X16 are the open quotes, 40,000. And 14 = 6 + 2 + 2 + 4, 6 = 3 + 1 + 2.
    assert (enq["went_on"], enq["waiting_records"], enq["waiting_value"]) == (6, 4, None)
    assert (quo["went_on"], quo["waiting_records"], quo["waiting_value"]) == (3, 2, 40000)
    assert (won["went_on"], won["waiting_records"], won["waiting_value"]) == (0, 0, None)
    # Now, of any entry day: L1, L2, L3, L4, L5, L10 and the undated L13 wait with
    # no quote. X9, X16 and last year's X14 are open quotes.
    assert (enq["now_records"], enq["now_value"]) == (7, None)
    assert (quo["now_records"], quo["now_value"]) == (3, 110000)
    assert (won["now_records"], won["now_value"]) == (0, None)
    # Days to the quote: 2, 3, 3, 1 and 2 (X7, X8, X9, X12, X16). D15 had no lead.
    assert (enq["median_days"], enq["median_samples"]) == (2.0, 5)
    # Days to Won: 17, 7 and 6. Three samples give no median.
    assert (quo["median_days"], quo["median_samples"]) == (None, 3)
    assert (body["undated"], body["estimated"], body["converted_apart"]) == (1, 0, 0)

    # The parts, by quoted money: Medical (X7, D15), Auto (X8, X16), Tools.
    assert parts(enq) == {"Medical": (4, 140000), "Auto": (3, 60000), "Tools": (1, 0),
                          "No segment": (6, 30000)}
    assert [p["key"] for p in enq["parts"]][-1] == "none"
    assert parts(quo) == {"Medical": (2, 140000), "Auto": (2, 60000), "Tools": (1, 0),
                          "No segment": (1, 30000)}
    assert parts(won) == {"Medical": (2, 140000), "Tools": (1, 0)}

    lost = leak(body, "lost")
    assert (lost["at"], lost["records"], lost["value"]) == ("quotes", 1, 50000)
    assert parts(lost) == {"Auto": (1, 50000)}
    assert lost["reasons"] == [
        {"label": "Price", "records": 1, "value": 50000, "attributed": True}]
    # Auto holds all of it, and lost 50,000 of its 60,000 of quotes.
    assert lost["why"] == {"key": lost["parts"][0]["key"], "label": "Auto",
                           "share": 100.0, "rate": 83.3}

    early = leak(body, "lost_before_quote")
    assert (early["at"], early["records"]) == ("enquiries", 2)
    assert parts(early) == {"Auto": (1, 0), "No segment": (1, 0)}
    assert [(r["label"], r["records"], r["value"]) for r in early["reasons"]] == [
        ("No budget", 1, None), ("Price", 1, None)]
    assert early["why"]["label"] == "Auto" and early["why"]["rate"] == 33.3

    na = leak(body, "not_answered")
    assert (na["at"], na["records"]) == ("enquiries", 2)
    assert parts(na) == {"Medical": (2, 0)}
    assert na["why"] == {"key": na["parts"][0]["key"], "label": "Medical",
                         "share": 100.0, "rate": 50.0}
    assert [s["key"] for s in body["later"]] == ["invoiced", "cash_in", "kept"]
    assert body["answer_days"] == 3 and "answer_grace_hours" not in body


async def test_not_answered_has_a_count_and_never_a_value(m) -> None:
    """MAP-Q3: the leak has no money field, and its enquiries add no rupee.
    Mutation: a value field on ``CountLeak`` fails the first line."""
    seed(m)
    body = await read(m)
    for item in body["count_leaks"]:
        assert "value" not in item
        assert all(p["value"] == 0 for p in item["parts"])
        assert all(r["value"] is None for r in item["reasons"])
    assert {x["key"] for x in body["count_leaks"]} == {"not_answered", "lost_before_quote"}
    assert [x["key"] for x in body["money_leaks"]] == ["lost"]


@pytest.mark.parametrize(("path", "touch", "unanswered"), [
    ("New 2", None, True),
    # Mutation: no wait of 3 days. The enquiry came in 2 days ago.
    ("New 28", None, False),
    # Mutation: a window of grace after the entry. A call 20 minutes after the
    # entry is an answer, and so is a call days later.
    ("New 2", (2 + 20 / 1440, "call", None), False),
    ("New 2", (9, "note", None), False),
    # A side effect of the creation is no answer: the note of a web form, and
    # the mail that made the lead (`system`). Mutation: any activity counts.
    ("New 2", (2, "note", "form"), True),
    ("New 2", (2, "system", "auto_lead"), True),
    # Mutation: the move term left out. It moved, and it came back to New.
    ("New 2 > Contacted 3 > New 4", None, False),
    # Mutation: the type term left out. Contacted is `ongoing`: the lead came in
    # there, so a person already spoke to it, and it never moved.
    ("Contacted 2", None, False),
    ("New 2 > Contacted 3", None, False),
    ("New 2 > Lost 4", None, False),
])
async def test_the_rule_of_not_answered(m, path: str, touch: tuple | None,
                                        unanswered: bool) -> None:
    """Rule 6: the definition, one term at a time."""
    lead = m.lead("Q", path)
    if touch:
        at, type_, source = touch
        logged(m, lead, at, type_, source=source)
    na = leak(await read(m), "not_answered")
    assert na["records"] == (1 if unanswered else 0)


async def test_a_lead_with_a_deal_is_answered(m) -> None:
    lead = m.lead("Q", "New 2")
    m.deal("D", "Meet 3", m.machines, lead=lead)
    assert leak(await read(m), "not_answered")["records"] == 0


async def test_a_converted_lead_whose_deal_does_not_name_it_counts_once(m) -> None:
    """Rule 1. An import converts a lead to a deal with no ``lead_id``. The deal
    stands for the enquiry, so the lead never waits and never counts twice.
    Mutation: the converted lead kept (2 enquiries, and 1 waiting)."""
    deal = worth(m, m.deal("D", "Meet 3", m.machines), 5000)
    lead = m.lead("L", "New 2")
    m.one("UPDATE crm_leads SET converted_deal_id = CAST(:d AS uuid), converted_at = :t "
          "WHERE id = CAST(:i AS uuid)", d=deal, t=day(3), i=lead)
    body = await read(m)
    enq = stage(body, "enquiries")
    assert (enq["records"], enq["now_records"], body["converted_apart"]) == (1, 0, 1)
    assert stage(body, "quotes")["records"] == 1
    assert leak(body, "not_answered")["records"] == 0


async def test_the_period_is_the_last_twelve_months_with_both_ends(m) -> None:
    """Rule 1. Mutation: a period of 365 days from the end, or one that drops a day."""
    m.lead("first day", "New -334")  # 31 October 2025
    m.lead("day before", "New -335")  # 30 October 2025
    m.lead("today", "New 30")
    assert stage(await read(m), "enquiries")["records"] == 2


# ── The splits (rule 7) ─────────────────────────────────────────────────────


async def test_the_channel_split_reads_the_source_of_the_lead_then_the_deal(m) -> None:
    """Mutation: the source of a deal with no lead not read (Partner leaves)."""
    seed(m)
    body = await read(m, split="channel")
    check_sums(body)
    enq = stage(body, "enquiries")
    assert parts(enq) == {"Partner": (1, 40000), "Expo": (1, 30000), "Web": (2, 0),
                          "No source": (10, 160000)}
    assert parts(leak(body, "not_answered")) == {"Web": (2, 0)}


async def test_the_channel_split_counts_an_approved_value_group(m, monkeypatch) -> None:
    """2b: an approved group is one part. Mutation: the groups not read."""
    seed(m)
    monkeypatch.setattr(get_settings(), "crm_value_groups_orgs", "*", raising=False)
    res = await _call(m.p, _admin(m.a), "POST", "/value-groups", {
        "entity": "leads", "field": "lead_source", "label": "Shows",
        "values": ["Expo", "Partner"]})
    assert res.status_code == 201, res.text
    enq = stage(await read(m, split="channel"), "enquiries")
    assert parts(enq)["Shows"] == (2, 70000)


async def test_the_team_split_and_the_owner_filter(m) -> None:
    """Rule 7 and the scope. Mutation: ``owner=me`` ignored (the scope reads all)."""
    me = _admin(m.a)
    mine = m.lead("mine", "New 2", owner=me.email)
    worth(m, m.deal("my deal", "Meet 3", m.machines, lead=mine), 9000)
    m.lead("theirs", "New 2", owner="Asha@x.test")
    body = await read(m, split="team")
    assert parts(stage(body, "enquiries")) == {
        me.email: (1, 9000), "Asha@x.test": (1, 0)}
    alone = await read(m, owner="me")
    assert (alone["scope"], alone["owner"]) == ("owner", me.email.lower())
    assert stage(alone, "enquiries")["records"] == 1
    assert stage(alone, "quotes")["value"] == 9000


async def test_the_eighth_part_folds_into_other(m) -> None:
    for n in range(9):
        lead = kind(m, m.lead(f"S{n}", "New 2"), f"Segment {n}")
        worth(m, m.deal(f"Q{n}", "Meet 3", m.machines, lead=lead), 1000 * (n + 1))
    enq = stage(await read(m), "enquiries")
    labels = [p["label"] for p in enq["parts"]]
    assert labels == [f"Segment {n}" for n in range(8, 1, -1)] + ["Other segments"]
    assert parts(enq)["Other segments"] == (2, 3000)


# ── Who sees what ───────────────────────────────────────────────────────────


async def test_another_org_never_counts(m) -> None:
    """RLS keeps each other org out. The org term of each join is a second
    guard: with one term left out the test stays green, because RLS still holds
    (run on 2026-12-12). Mutation that turns it red: a read as a role that
    bypasses RLS, which the app role is not."""
    seed(m)
    m.deal("B2", "Qualification 2 > Won 5", org=m.b)
    a = await read(m)
    b = await read(m, user=_admin(m.b))
    assert stage(a, "won")["records"] == 3
    assert stage(b, "enquiries")["records"] == 2 and stage(b, "won")["records"] == 2
    assert stage(b, "quotes")["value"] == 0


async def test_a_member_sees_the_deals_that_the_access_rule_lets_them_open(m) -> None:
    """D-CRM-3: the access rule decides who opens the CRM, and it filters no row.
    A member that it refuses gets 403, and an admitted member reads every deal."""
    seed(m)
    rep = _principal(f"rep.{m.a[:8]}@map-r8.test", m.a, "feature:crm")
    res = await m.get(_MAP, user=rep)
    assert res.status_code == 403
    res = await m.get(_RECORDS, user=rep, leak="lost")
    assert res.status_code == 403
    m.one("UPDATE crm_settings SET access = 'everyone' WHERE organization_id = CAST(:o AS uuid)",
          o=m.a)
    as_rep = await read(m, user=rep)
    as_admin = await read(m)
    assert as_rep["stages"] == as_admin["stages"] and as_rep["scope"] == "all"
    nobody = _principal(f"no.{m.a[:8]}@map-r8.test", m.a)
    assert (await m.get(_MAP, user=nobody)).status_code == 403


async def test_the_flag_off_is_404_for_every_ask(m, monkeypatch) -> None:
    """Mutation: the dependency left out of a route."""
    monkeypatch.setattr(get_settings(), "company_map_orgs", "", raising=False)
    for path, ask in ((_MAP, {}), (_MAP, {"split": "nope"}), (_RECORDS, {"leak": "lost"})):
        res = await m.get(path, **ask)
        assert res.status_code == 404, path
        assert res.json()["detail"] == "Not Found"
    monkeypatch.setattr(get_settings(), "company_map_orgs", m.b, raising=False)
    assert (await m.get(_MAP)).status_code == 404
    assert (await m.get(_MAP, user=_admin(m.b))).status_code == 200


async def test_the_mode_answer_shows_the_sales_map_only_where_the_map_reads(m, monkeypatch) -> None:
    """MAP-10 (D283): the CRM draws "Sales map" from ``company_map`` of ``GET /crm/mode``.
    A member whom the CRM refuses gets neither. Mutation: the mode or the flag left out."""
    mode = "/mode"
    assert (await m.get(mode)).json()["company_map"] is True
    assert (await m.get(_MAP)).status_code == 200
    rep = _principal(f"rep.{m.a[:8]}@map-r8.test", m.a, "feature:crm")
    assert [(await m.get(p, user=rep)).status_code for p in (mode, _MAP)] == [403, 403]
    monkeypatch.setattr(get_settings(), "company_map_orgs", m.b, raising=False)
    assert "company_map" not in (await m.get(mode)).json()
    assert (await m.get(mode, user=_admin(m.b))).json()["company_map"] is True
    monkeypatch.setattr(get_settings(), "company_map_orgs", "*", raising=False)
    m.one("UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = CAST(:o AS uuid)",
          o=m.a)
    assert "company_map" not in (await m.get(mode)).json()
    assert (await m.get(_MAP)).status_code == 409


@pytest.mark.parametrize("ask", [
    {"stretch": "books"}, {"period": "3m"}, {"split": "product"},
])
async def test_an_input_that_does_not_fit_is_a_422(m, ask) -> None:
    assert (await m.get(_MAP, **ask)).status_code == 422


async def test_a_mirror_crm_gets_409(m) -> None:
    m.one("UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = CAST(:o AS uuid)",
          o=m.a)
    assert (await m.get(_MAP)).status_code == 409


# ── The records behind a leak (rule 8) ─────────────────────────────────────


#: An independent count of each leak of the seed, in plain SQL over the tables,
#: with none of the route's code. Each record of the seed that a leak may hold
#: came in after day -334, so the created day stands for the entry day.
_BY_HAND = {
    "not_answered": """
        SELECT l.id FROM crm_leads l JOIN crm_lead_statuses s ON s.id = l.status_id
        WHERE l.organization_id = CAST(:o AS uuid) AND s.type = 'open'
          AND l.ext_source IS NULL AND l.created_at < :late AND l.created_at >= :since
          AND l.converted_deal_id IS NULL
          AND NOT EXISTS (SELECT 1 FROM crm_deals d WHERE d.lead_id = l.id)
          AND NOT EXISTS (SELECT 1 FROM crm_status_changes c
                          WHERE c.entity_id = l.id AND c.event = 'move')
          AND NOT EXISTS (SELECT 1 FROM crm_activities a WHERE a.lead_id = l.id
                          AND a.type IN ('note', 'call', 'meeting', 'task')
                          AND COALESCE(a.meta ->> 'source', '') <> 'form')""",
    "lost_before_quote": """
        SELECT l.id FROM crm_leads l JOIN crm_lead_statuses s ON s.id = l.status_id
        WHERE l.organization_id = CAST(:o AS uuid) AND l.created_at >= :since
          AND l.created_at <= :today
          AND NOT EXISTS (SELECT 1 FROM crm_deals d JOIN crm_deal_statuses t ON t.id = d.status_id
                          WHERE d.lead_id = l.id AND (COALESCE(d.amount, 0) > 0 OR t.type = 'won'))
          AND (s.type = 'lost' AND NOT EXISTS (SELECT 1 FROM crm_deals d WHERE d.lead_id = l.id)
               OR EXISTS (SELECT 1 FROM crm_deals d JOIN crm_deal_statuses t ON t.id = d.status_id
                          WHERE d.lead_id = l.id AND t.type = 'lost'))""",
    "lost": """
        SELECT d.id FROM crm_deals d JOIN crm_deal_statuses t ON t.id = d.status_id
        LEFT JOIN crm_leads l ON l.id = d.lead_id
        WHERE d.organization_id = CAST(:o AS uuid) AND t.type = 'lost'
          AND COALESCE(d.amount, 0) > 0
          AND COALESCE(l.created_at, d.created_at) >= :since""",
}


def by_hand(m: Any, leak_key: str) -> set[str]:
    with m.p.admin_engine.begin() as c:
        rows = c.execute(text(_BY_HAND[leak_key]), {
            "o": m.a, "since": day(-334), "today": day(TODAY), "late": day(TODAY - 3)})
        return {str(r[0]) for r in rows}


async def test_each_list_holds_the_records_that_a_plain_count_finds(m) -> None:
    """Rule 8. Each list equals a count in plain SQL (``_BY_HAND``), and each
    part of each split equals its count on the map. Mutation: the list picks
    rows of its own (a total that differs)."""
    seed(m)
    body = await read(m)
    for item in [*body["money_leaks"], *body["count_leaks"]]:
        page = await read(m, _RECORDS, leak=item["key"])
        assert {r["id"] for r in page["rows"]} == by_hand(m, item["key"]), item["key"]
        assert page["total"] == item["records"] == len(by_hand(m, item["key"])), item["key"]
    for split in ("segment", "channel", "team"):
        body = await read(m, split=split)
        for item in [*body["money_leaks"], *body["count_leaks"]]:
            for part in item["parts"]:
                one = await read(m, _RECORDS, leak=item["key"], split=split, part=part["key"])
                assert one["total"] == part["records"], (split, item["key"], part["label"])
                assert len(one["rows"]) == part["records"]


async def test_a_list_of_more_than_one_page_has_its_second_page(m) -> None:
    """Rule 8: the page is in SQL. 55 lost quotes give 50, then 5, with no record
    twice. Mutation: each cohort reads only one page (page 2 is empty)."""
    for n in range(55):
        lead = m.lead(f"P{n:02d}", f"New {1 + n % 20}")
        worth(m, m.deal(f"Q{n:02d}", f"Meet {2 + n % 20} > Lost {3 + n % 20}", m.machines,
                        lead=lead, reason="Price"), 1000)
    # Five of them have no lead, so both cohorts fill the pages.
    for n in range(5):
        worth(m, m.deal(f"R{n}", "Meet 4 > Lost 6", m.machines, reason="Price"), 1000)
    first = await read(m, _RECORDS, leak="lost")
    second = await read(m, _RECORDS, leak="lost", page=2)
    assert (first["total"], second["total"]) == (60, 60)
    assert (len(first["rows"]), len(second["rows"])) == (50, 10)
    ids = [r["id"] for r in first["rows"] + second["rows"]]
    assert len(set(ids)) == 60
    assert set(ids) == by_hand(m, "lost"), "the two pages hold each lost quote once"
    days = [r["entered_at"] for r in first["rows"] + second["rows"]]
    assert days == sorted(days), "the one that came in first comes first"
    assert (await read(m, _RECORDS, leak="lost", page=3))["rows"] == []


async def test_a_list_with_only_mine_holds_only_my_enquiries(m) -> None:
    """``owner=me`` on a list: the enquiries that the member owns, and the lost
    quotes of those enquiries, each deal with the owner of the deal."""
    me = _admin(m.a)
    mine = m.lead("mine", "New 2", owner=me.email)
    m.lead("theirs", "New 2", owner="asha@x.test")
    my_lost = m.lead("my lost", "New 2", owner=me.email)
    deal = worth(m, m.deal("theirs on mine", "Meet 3 > Lost 5", m.machines, lead=my_lost,
                           reason="Price", owner="ravi@x.test"), 7000)
    na = await read(m, _RECORDS, leak="not_answered", owner="me")
    assert [r["id"] for r in na["rows"]] == [mine]
    lost = await read(m, _RECORDS, leak="lost", owner="me")
    assert [(r["id"], r["owner_email"]) for r in lost["rows"]] == [(deal, "ravi@x.test")]
    assert (await read(m, _RECORDS, leak="not_answered"))["total"] == 2


async def test_each_deal_of_a_lead_counts_in_the_money(m, monkeypatch) -> None:
    """B1 of the review, rules 2 and 3: a lead with a won deal and a lost deal is
    one enquiry with two quotes. Each deal keeps its money, and the won money
    equals the Sources report for the same records. Mutation: one deal for each
    lead (the won 1,00,000 or the lost 50,000 is gone)."""
    lead = m.lead("two deals", "New 2")
    worth(m, m.deal("won one", "Meet 3 > Won 9", m.machines, lead=lead), 100000)
    worth(m, m.deal("lost one", "Meet 4 > Lost 8", m.machines, lead=lead, reason="Price"), 50000)
    worth(m, m.deal("open one", "Meet 5", m.machines, lead=lead), 20000)
    body = await read(m)
    check_sums(body)
    enq, quo, won = (stage(body, k) for k in ("enquiries", "quotes", "won"))
    assert (enq["records"], enq["went_on"], enq["value"]) == (1, 1, 170000)
    assert (quo["records"], quo["value"], quo["waiting_value"]) == (3, 170000, 20000)
    assert (won["records"], won["value"]) == (1, 100000)
    assert (leak(body, "lost")["records"], leak(body, "lost")["value"]) == (1, 50000)
    monkeypatch.setattr(get_settings(), "crm_cohorts_orgs", "*", raising=False)
    sources = await read(m, "/reports/sources", from_=body["date_from"], to=body["date_to"])
    assert sources["total"]["won"] == won["records"]
    assert sources["total"]["won_amounts"] == [{"currency": "INR", "amount": won["value"]}]


async def test_the_seed_agrees_with_the_sources_report(m, monkeypatch) -> None:
    """The won deals and the won money of the map equal the Sources report over
    the same period, in each currency."""
    seed(m)
    monkeypatch.setattr(get_settings(), "crm_cohorts_orgs", "*", raising=False)
    body = await read(m)
    sources = await read(m, "/reports/sources", from_=body["date_from"], to=body["date_to"])
    won = stage(body, "won")
    assert sources["total"]["won"] == won["records"] == 3
    money = {x["currency"]: x["amount"] for x in sources["total"]["won_amounts"]}
    assert money == {"INR": won["value"], "USD": body["other_currencies"][0]["won"]}


async def test_a_lost_quote_opens_its_deal_and_an_enquiry_opens_its_lead(m) -> None:
    ids = seed(m)
    lost = await read(m, _RECORDS, leak="lost")
    assert [(r["id"], r["kind"], r["name"], r["amount"], r["currency"]) for r in lost["rows"]] == [
        (ids["X8"], "deal", "X8", 50000, "INR")]
    na = await read(m, _RECORDS, leak="not_answered")
    # The one that came in first waited longest.
    assert [(r["id"], r["kind"], r["amount"]) for r in na["rows"]] == [
        (ids["L1"], "lead", None), (ids["L3"], "lead", None)]


async def test_an_unknown_leak_or_part_is_404(m) -> None:
    seed(m)
    assert (await m.get(_RECORDS, leak="discounts")).status_code == 404
    assert (await m.get(_RECORDS, leak="lost", part="segment:nothing")).status_code == 404
