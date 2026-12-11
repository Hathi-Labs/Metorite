"""The journey of one lead or deal against real Postgres (CRX 5a, task 6105, R8).

Spec: ``project-docs/specs/crm_complete.md`` §7a, "5a". ``routes/crm/journey.py``
owns the rules. Each test here holds one of them. The rows go through the real
routes where a route can make them, and through ``World`` where time has to pass.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _principal, _set_mode
from tests.unit.test_crm_funnel_v2_r8 import (  # noqa: F401 — fixtures
    TODAY,
    _admin,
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

_DAY = 86_400


@pytest.fixture
async def j(w, monkeypatch):  # noqa: F811 — a fixture
    """The funnel world (two Native CRMs, "Machines" and "Website"), with the
    journey strip on and today at day 30."""
    from gateway.routes.crm import journey

    monkeypatch.setattr(get_settings(), "crm_journey_strip_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_journey_log_orgs", "", raising=False)
    monkeypatch.setattr(journey, "now", lambda: day(TODAY))
    return w


async def read(j: Any, kind: str, record: str, user: Any = None) -> dict[str, Any]:
    res = await j.get(f"/{kind}s/{record}/journey", user=user)
    assert res.status_code == 200, res.text
    return res.json()


def brief(body: dict[str, Any]) -> list[tuple[Any, ...]]:
    """(stage, whole days, basis, mark) of each item."""
    return [
        ("→ deal" if i["kind"] == "converted" else i["stage"],
         None if i["seconds"] is None else round(i["seconds"] / _DAY, 1), i["basis"],
         "now" if i["now"] else i["outcome"])
        for i in body["items"]
    ]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_journey_strip_r8.py" in r8_lists.must_run()


# ── One half ────────────────────────────────────────────────────────────────


async def test_a_moved_deal_shows_each_visit_and_the_time_in_it(j) -> None:
    deal = j.deal("D", "Meet 1 > Quote 4 > Meet 5 > Trial 11", j.machines)
    body = await read(j, "deal", deal)
    # A step back is a visit of its own.
    assert brief(body) == [
        ("Meet", 3, "recorded", None), ("Quote", 1, "recorded", None),
        ("Meet", 6, "recorded", None), ("Trial", 19, "recorded", "now"),
    ]
    assert body["lead"] is None and body["deal"] == {"id": deal, "name": "D"}
    assert datetime.fromisoformat(body["items"][0]["at"]) == day(1)
    assert {i["note"] for i in body["items"]} == {None}


async def test_a_log_of_names_only_reads_the_same(j) -> None:
    deal = j.deal("D", "Meet 1 > Quote 4 > Trial 11", j.machines, log="names")
    assert brief(await read(j, "deal", deal)) == [
        ("Meet", 3, "recorded", None), ("Quote", 7, "recorded", None),
        ("Trial", 19, "recorded", "now"),
    ]


async def test_a_won_deal_ends_with_won_and_no_length(j) -> None:
    deal = j.deal("D", "Meet 1 > Won 4", j.machines)
    assert brief(await read(j, "deal", deal)) == [
        ("Meet", 3, "recorded", None), ("Closed Won", None, "recorded", "won")]


async def test_a_lost_record_ends_with_its_reason(j) -> None:
    deal = j.deal("D", "Meet 1 > Lost 4", j.machines, reason="Price")
    items = (await read(j, "deal", deal))["items"]
    assert (items[-1]["outcome"], items[-1]["lost_reason"], items[-1]["now"]) == (
        "lost", "Price", False)
    lead = j.lead("L", "Enquiry 1 > Lost 2")
    assert brief(await read(j, "lead", lead))[-1] == ("Lost", None, "recorded", "lost")


async def test_a_reopened_deal_says_so_and_runs_again(j) -> None:
    deal = j.deal("D", "Meet 1 > Won 4 > Quote 10", j.machines)
    items = (await read(j, "deal", deal))["items"]
    assert [(i["stage"], i["reopened"], i["outcome"], i["now"]) for i in items] == [
        ("Meet", False, None, False), ("Closed Won", False, None, False),
        ("Quote", True, None, True)]


async def test_a_lead_in_a_won_stage_that_is_no_deal_is_still_now(j) -> None:
    lead = j.lead("L", "Enquiry 1 > Won 4")
    assert brief(await read(j, "lead", lead))[-1] == ("Qualified", 26, "recorded", "now")


async def test_a_record_with_no_move_counts_from_its_first_day(j) -> None:
    deal = j.deal("D", "Meet 10", j.machines, log="none")
    body = await read(j, "deal", deal)
    assert brief(body) == [("Meet", 20, "estimated", "now")]
    assert "estimate" in body["items"][0]["note"]


# ── What is not a measured time ─────────────────────────────────────────────


async def test_an_imported_record_never_counts_from_the_import_day(j) -> None:
    deal = j.deal("D", "Meet 10", j.machines, log="none", imported=True)
    body = await read(j, "deal", deal)
    assert brief(body) == [("Meet", None, "unknown", "now")]
    assert body["items"][0]["at"] is None and "imported" in body["items"][0]["note"]
    # A move here dates the stage after it, and the time before stays unknown.
    moved = j.deal("D2", "Meet 10 > Quote 12", j.machines, log="moves", imported=True)
    assert brief(await read(j, "deal", moved)) == [
        ("Meet", None, "unknown", None), ("Quote", 18, "recorded", "now")]


@pytest.mark.parametrize("kind", ["deal", "lead"])
async def test_a_record_of_a_file_never_counts_from_the_import_day(j, kind: str) -> None:
    """A file import holds no outside id. The funnel reads it as imported, and
    so does the strip. Its live entry row holds the import day, so it gives no
    date. Mutation: no read of ``source`` -> red."""
    stages, home = (("Meet", "Quote"), j.machines) if kind == "deal" else (
        ("Enquiry", "Called"), j.website)

    def of_a_file(record: str) -> str:
        j.one(f"UPDATE crm_{kind}s SET source = 'import' WHERE id = CAST(:r AS uuid)", r=record)
        return record

    still = of_a_file(j.record(kind, "D", f"{stages[0]} 10", home, log="none"))
    body = await read(j, kind, still)
    assert brief(body) == [(stages[0], None, "unknown", "now")]
    assert "imported" in body["items"][0]["note"]
    moved = of_a_file(j.record(
        kind, "D2", f"{stages[0]} 10 > {stages[1]} 12", home, log="moves"))
    assert brief(await read(j, kind, moved)) == [
        (stages[0], None, "unknown", None), (stages[1], 18, "recorded", "now")]
    dated = of_a_file(j.record(kind, "D3", f"{stages[0]} 10", home))
    assert brief(await read(j, kind, dated)) == [(stages[0], None, "unknown", "now")]


async def test_a_backfilled_record_is_an_estimate(j) -> None:
    deal = j.deal("D", "Meet 1 > Quote 5", j.machines, log="backfill", imported=True)
    assert brief(await read(j, "deal", deal)) == [("Quote", 29, "estimated", "now")]
    # It moved after the backfill: the first stage is the one that it left.
    j.row("deal", deal, "Trial", 20, from_="Quote", pipeline=j.machines,
          to_id=j.stage_id("Trial"), from_id=j.stage_id("Quote"))
    j.one("UPDATE crm_deals SET status_id = CAST(:s AS uuid) WHERE id = CAST(:d AS uuid)",
          s=j.stage_id("Trial"), d=deal)
    assert brief(await read(j, "deal", deal)) == [
        ("Quote", 19, "estimated", None), ("Trial", 10, "recorded", "now")]


async def test_a_backfill_row_never_names_the_first_stage_of_a_record_with_moves(j) -> None:
    # The backfill ran last. It holds the stage of that day and the day it came in.
    deal = j.deal("D", "Meet 1 > Quote 5", j.machines, log="names")
    j.row("deal", deal, "Quote", 1, event="entered", origin="backfill_current",
          to_id=j.stage_id("Quote"), pipeline=j.machines)
    assert brief(await read(j, "deal", deal)) == [
        ("Meet", 4, "estimated", None), ("Quote", 25, "recorded", "now")]


async def test_a_change_with_no_row_is_unknown_and_not_hidden(j) -> None:
    deal = j.deal("D", "Meet 1 > Quote 5", j.machines)
    # Another path put it in Trial. No row says when.
    j.one("UPDATE crm_deals SET status_id = CAST(:s AS uuid) WHERE id = CAST(:d AS uuid)",
          s=j.stage_id("Trial"), d=deal)
    body = await read(j, "deal", deal)
    assert brief(body) == [
        ("Meet", 4, "recorded", None), ("Quote", None, "unknown", None),
        ("Trial", None, "unknown", "now")]
    assert "not recorded" in body["items"][1]["note"]
    # A row that leaves a stage that nothing put it in.
    j.row("deal", deal, "Closed Won", 9, from_="Trial", pipeline=j.machines,
          to_id=j.stage_id("Won"), from_id=j.stage_id("Trial"))
    j.one("UPDATE crm_deals SET status_id = CAST(:s AS uuid) WHERE id = CAST(:d AS uuid)",
          s=j.stage_id("Won"), d=deal)
    assert [(s, b) for s, _d, b, _m in brief(await read(j, "deal", deal))] == [
        ("Meet", "recorded"), ("Quote", "unknown"), ("Trial", "unknown"),
        ("Closed Won", "recorded")]


async def test_a_renamed_stage_shows_its_new_name_and_a_deleted_one_the_old(j) -> None:
    gone = j.stage("Demo", 140)
    deal = j.deal("D", "Meet 1 > Demo 3 > Quote 5", j.machines)
    j.one("UPDATE crm_deal_statuses SET name = 'Met' WHERE id = CAST(:s AS uuid)",
          s=j.stage_id("Meet"))
    j.one("DELETE FROM crm_deal_statuses WHERE id = CAST(:s AS uuid)", s=gone)
    items = (await read(j, "deal", deal))["items"]
    assert [(i["stage"], i["gone"], i["seconds"]) for i in items] == [
        ("Met", False, 2 * _DAY), ("Demo", True, 2 * _DAY), ("Quote", False, 25 * _DAY)]


# ── The two halves ──────────────────────────────────────────────────────────


def _convert(j: Any, lead: str, deal: str, at: float) -> None:
    j.one("UPDATE crm_leads SET converted_at = :at, converted_deal_id = CAST(:d AS uuid) "
          "WHERE id = CAST(:l AS uuid)", at=day(at), d=deal, l=lead)


async def test_a_deal_shows_the_way_of_its_lead_and_the_lead_the_way_of_its_deal(j) -> None:
    lead = j.lead("L", "Enquiry 1 > Called 4 > Won 10", j.website)
    deal = j.deal("D", "Meet 10 > Won 15", j.machines, lead=lead)
    _convert(j, lead, deal, 10)
    body = await read(j, "deal", deal)
    # The convert itself moves the lead to Qualified, so it is one act.
    assert brief(body) == [
        ("Enquiry", 3, "recorded", None), ("Called", 6, "recorded", None),
        ("→ deal", None, "recorded", None),
        ("Meet", 5, "recorded", None), ("Closed Won", None, "recorded", "won"),
    ]
    assert body["items"][2]["stage"] == "Qualified"
    assert (body["lead"]["name"], body["deal"]["name"]) == ("L", "D")
    assert await read(j, "lead", lead) == body
    # A move of the lead after the convert is no part of the way to the deal.
    j.row("lead", lead, "Called", 12, from_="Qualified", pipeline=j.website,
          to_id=j.stage_id("Called", "lead"), from_id=j.stage_id("Won", "lead"))
    j.one("UPDATE crm_leads SET status_id = CAST(:s AS uuid) WHERE id = CAST(:l AS uuid)",
          s=j.stage_id("Called", "lead"), l=lead)
    assert [b[0] for b in brief(await read(j, "deal", deal))] == [
        "Enquiry", "Called", "→ deal", "Meet", "Closed Won"]


async def test_a_lead_that_waited_in_qualified_keeps_that_time(j) -> None:
    lead = j.lead("L", "Enquiry 1 > Won 4", j.website)
    deal = j.deal("D", "Meet 10", j.machines, lead=lead)
    _convert(j, lead, deal, 10)
    assert brief(await read(j, "deal", deal)) == [
        ("Enquiry", 3, "recorded", None), ("Qualified", 6, "recorded", None),
        ("→ deal", None, "recorded", None), ("Meet", 20, "recorded", "now")]


async def test_a_second_deal_of_one_lead_starts_on_its_own_day(j) -> None:
    lead = j.lead("L", "Enquiry 1 > Won 10", j.website)
    first = j.deal("D1", "Meet 10", j.machines, lead=lead)
    second = j.deal("D2", "Meet 12", j.machines, lead=lead)
    _convert(j, lead, first, 10)
    items = (await read(j, "deal", second))["items"]
    turn = next(i for i in items if i["kind"] == "converted")
    assert datetime.fromisoformat(turn["at"]) == day(12)
    assert (await read(j, "lead", lead))["deal"]["id"] == first


async def test_a_converted_lead_whose_deal_is_deleted_is_open_again(j) -> None:
    """The rule of ``core.OPEN_LEAD_SQL``: a deal that is deleted opens its lead."""
    from gateway.routes.crm.core import OPEN_LEAD_SQL

    lead = j.lead("L", "Enquiry 1 > Won 10", j.website)
    deal = j.deal("D", "Meet 10", j.machines, lead=lead)
    _convert(j, lead, deal, 10)
    j.one("DELETE FROM crm_deals WHERE id = CAST(:d AS uuid)", d=deal)
    assert j.one(f"SELECT 1 FROM crm_leads WHERE id = CAST(:l AS uuid) AND {OPEN_LEAD_SQL}",
                 l=lead) == 1
    body = await read(j, "lead", lead)
    assert body["deal"] is None and "open again" in body["items"][1]["note"]
    assert brief(body) == [
        ("Enquiry", 9, "recorded", None), ("→ deal", None, "recorded", None),
        ("Qualified", 20, "recorded", "now")]
    # Each later move shows, and the last one is now.
    for to, at, from_ in (("Called", 15, "Won"), ("Enquiry", 20, "Called")):
        j.row("lead", lead, to, at, from_=from_, pipeline=j.website,
              to_id=j.stage_id(to, "lead"), from_id=j.stage_id(from_, "lead"))
    j.one("UPDATE crm_leads SET status_id = CAST(:s AS uuid) WHERE id = CAST(:l AS uuid)",
          s=j.stage_id("Enquiry", "lead"), l=lead)
    assert brief(await read(j, "lead", lead)) == [
        ("Enquiry", 9, "recorded", None), ("→ deal", None, "recorded", None),
        ("Qualified", 5, "recorded", None), ("Called", 5, "recorded", None),
        ("Enquiry", 10, "recorded", "now")]


async def test_an_open_again_lead_splits_the_stage_that_it_waited_in(j) -> None:
    lead = j.lead("L", "Enquiry 1 > Called 4", j.website)
    deal = j.deal("D", "Meet 10", j.machines, lead=lead)
    _convert(j, lead, deal, 10)
    j.one("DELETE FROM crm_deals WHERE id = CAST(:d AS uuid)", d=deal)
    assert brief(await read(j, "lead", lead)) == [
        ("Enquiry", 3, "recorded", None), ("Called", 6, "recorded", None),
        ("→ deal", None, "recorded", None), ("Called", 20, "recorded", "now")]


async def test_an_imported_lead_with_no_deal_stays_converted(j) -> None:
    lead = j.lead("L", "Enquiry 1 > Won 10", j.website, imported=True)
    j.one("UPDATE crm_leads SET converted_at = :at WHERE id = CAST(:l AS uuid)",
          at=day(10), l=lead)
    items = (await read(j, "lead", lead))["items"]
    assert items[-1]["kind"] == "converted" and not any(i["now"] for i in items)
    assert items[-1]["note"] == "The deal is not in this CRM."


async def test_a_very_long_log_reads_its_newest_rows_and_says_so(j, monkeypatch) -> None:
    from gateway.routes.crm import pipeline

    deal = j.deal("D", "Meet 1 > Quote 4 > Meet 5 > Trial 11", j.machines)
    monkeypatch.setattr(pipeline, "STAGE_LOG_MOST", 2)
    body = await read(j, "deal", deal)
    assert brief(body) == [("Quote", None, "unknown", None), ("Meet", 6, "recorded", None),
                           ("Trial", 19, "recorded", "now")]
    assert body["items"][0]["note"].startswith("Only the last")
    monkeypatch.setattr(pipeline, "STAGE_LOG_MOST", 4)
    assert len((await read(j, "deal", deal))["items"]) == 4


async def test_the_real_convert_route_makes_one_journey(j, monkeypatch) -> None:
    from gateway.routes.crm import journey

    monkeypatch.setattr(get_settings(), "crm_journey_log_orgs", "*", raising=False)
    admin = _admin(j.a)
    from tests.unit.test_crm_forms_r8 import _call

    made = await _call(j.p, admin, "POST", "/leads", {"lead_name": "Asha"})
    assert made.status_code == 201, made.text
    lead = made.json()["id"]
    moved = await _call(j.p, admin, "PATCH", f"/leads/{lead}",
                        {"status_id": j.stage_id("Called", "lead")})
    assert moved.status_code == 200, moved.text
    done = await _call(j.p, admin, "POST", f"/leads/{lead}/convert", {})
    assert done.status_code in (200, 201), done.text
    deal = str(j.one("SELECT converted_deal_id FROM crm_leads WHERE id = CAST(:l AS uuid)",
                     l=lead))
    monkeypatch.setattr(journey, "now", lambda: day(TODAY) + timedelta(days=365))
    body = await read(j, "deal", deal)
    kinds = [(i["kind"], i["half"]) for i in body["items"]]
    assert kinds == [("stage", "lead"), ("stage", "lead"), ("converted", "deal"),
                     ("stage", "deal")]
    assert body["items"][1]["stage"] == "Called" and body["items"][2]["stage"] == "Qualified"
    assert body["items"][3]["now"] and await read(j, "lead", lead) == body


# ── The door ────────────────────────────────────────────────────────────────


async def test_the_flag_off_is_404_and_the_mode_and_the_timeline_do_not_change(
    j, monkeypatch,
) -> None:
    deal = j.deal("D", "Meet 1 > Quote 4", j.machines)
    for orgs, on in (("", False), (j.b, False), (j.a.upper(), True), ("*", True)):
        monkeypatch.setattr(get_settings(), "crm_journey_strip_orgs", orgs, raising=False)
        for path in (f"/deals/{deal}/journey", "/leads/not-an-id/journey"):
            got = (await j.get(path)).status_code
            assert got == (404 if not on or "not" in path else 200), (path, orgs)
        assert (await j.get("/mode")).json().get("journey") is (True if on else None)
        page = (await j.get(f"/deals/{deal}/timeline", offset=0, limit=5)).json()
        assert ("journey" in page) is on
    monkeypatch.setattr(get_settings(), "crm_journey_strip_orgs", "", raising=False)
    with statements() as off:
        await j.get(f"/deals/{deal}/timeline", offset=0, limit=5)
    assert sum("crm_status_changes" in s for s in off) == 1
    assert not any("crm_deal_statuses" in s for s in off)


async def test_the_timeline_of_the_chat_holds_the_same_journey_on_its_first_page(j) -> None:
    lead = j.lead("L", "Enquiry 1 > Won 10", j.website)
    deal = j.deal("D", "Meet 10 > Quote 12", j.machines, lead=lead)
    _convert(j, lead, deal, 10)
    same = await read(j, "deal", deal)
    for kind, record in (("deals", deal), ("leads", lead)):
        page = (await j.get(f"/{kind}/{record}/timeline", offset=0, limit=5)).json()
        assert page["journey"] == same
    for ask in ({"offset": 1}, {}):
        assert "journey" not in (await j.get(f"/deals/{deal}/timeline", **ask)).json()


async def test_a_record_of_another_organization_is_404_and_never_leaks(j) -> None:
    j.stage("Meet", 101, org=j.b)
    j.stage("Enquiry", 101, kind="lead", org=j.b)
    theirs = j.deal("theirs", "Meet 1", None, org=j.b)
    their_lead = j.lead("their lead", "Enquiry 1", None, org=j.b)
    for path in (f"/deals/{theirs}/journey", f"/leads/{their_lead}/journey"):
        assert (await j.get(path)).status_code == 404
        assert (await j.get(path, user=_admin(j.b))).status_code == 200
    # Our deal that names their lead shows no half of it.
    ours = j.deal("ours", "Meet 1", j.machines, lead=their_lead)
    assert "their lead" not in str(await read(j, "deal", ours))
    # A row of theirs on our record is no visit of ours.
    j.row("deal", ours, "Trial", 2, from_="Meet", org=j.b)
    assert [b[0] for b in brief(await read(j, "deal", ours))] == ["Meet"]


async def test_the_log_read_names_its_organization_also_where_rls_hides_nothing(j) -> None:
    """The superuser bypasses RLS, so only the term of ``stage_log`` guards here."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm.core import DEALS
    from gateway.routes.crm.pipeline import stage_log

    deal = j.deal("ours", "Meet 1 > Quote 4", j.machines)
    j.row("deal", deal, "Trial", 2, from_="Meet", org=j.b)

    class _Db:
        async def execute(self, sql: Any, params: Any) -> Any:
            return conn.execute(sql, params)

    scope = bind_tenant(j.a)
    try:
        with j.p.admin_engine.connect() as conn:
            rows, cut = await stage_log(_Db(), DEALS, deal)
    finally:
        release_tenant(scope)
    assert [r.to_status for r in rows] == ["Meet", "Quote"] and cut is False


async def test_the_timeline_lives_when_the_journey_fails(j, monkeypatch) -> None:
    from gateway.routes.crm import journey
    from sqlalchemy import text

    async def broken(db: Any, *_a: Any) -> Any:
        await db.execute(text("SELECT no_such_column FROM crm_deals"))

    deal = j.deal("D", "Meet 1 > Quote 4", j.machines)
    monkeypatch.setattr(journey, "journey_of", broken)
    page = await j.get(f"/deals/{deal}/timeline", offset=0, limit=5)
    assert page.status_code == 200 and page.json()["entries"]
    assert "journey" not in page.json()


async def test_the_chat_reads_the_days_of_the_member(j) -> None:
    deal = j.deal("D", "Meet 1 > Quote 4", j.machines)
    admin = _admin(j.a)
    j.one("DELETE FROM user_settings WHERE user_id = :e", e=admin.email)
    j.one("INSERT INTO user_settings (user_id, organization_id, timezone) "
          "VALUES (:e, CAST(:o AS uuid), 'Asia/Kolkata')", e=admin.email, o=j.a)
    page = (await j.get(f"/deals/{deal}/timeline", offset=0, limit=5, user=admin)).json()
    j.one("DELETE FROM user_settings WHERE user_id = :e", e=admin.email)
    at = page["journey"]["items"][0]["at"]
    assert at.endswith("+05:30") and datetime.fromisoformat(at) == day(1)


async def test_the_access_rule_and_mirror_mode_hide_the_record(j) -> None:
    deal = j.deal("D", "Meet 1", j.machines)
    path = f"/deals/{deal}/journey"
    for perms in (("feature:crm",), ()):
        rep = _principal("rep@funnel-r8.test", j.a, *perms)
        assert (await j.get(path, user=rep)).status_code == 403
    _set_mode(j.p, j.a, "mirror")
    res = await j.get(path)
    assert res.status_code == 409 and res.json()["detail"]["code"] == "mirror_mode_journey"
    assert "journey" not in (await j.get("/mode")).json()
    assert "journey" not in (await j.get(f"/deals/{deal}/timeline", offset=0)).json()


async def test_the_read_writes_nothing_and_a_long_journey_costs_the_same(j) -> None:
    lead = j.lead("L", "Enquiry 1 > Won 2", j.website)
    short = j.deal("D1", "Meet 2", j.machines, lead=lead)
    long = j.deal("D2", " > ".join(
        f"{'Meet' if n % 2 else 'Quote'} {n}" for n in range(2, 30)), j.machines, lead=lead)
    costs = []
    for deal in (short, long):
        with statements() as seen:
            await read(j, "deal", deal)
        assert not any(s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
                       for s in seen)
        costs.append(len(seen))
    assert costs[0] == costs[1]
    assert len((await read(j, "deal", long))["items"]) == 1 + 1 + 28


def test_the_journey_writes_no_log() -> None:
    import inspect

    from gateway.routes.crm import journey

    source = inspect.getsource(journey)
    assert "crm_status_changes" not in source.split('"""', 2)[2]
