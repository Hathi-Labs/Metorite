"""R8 — CRM answers are consistent and fast, through the real router (WS-53 §18.16).

Spec: ``project-docs/specs/crm_platform.md`` §18.16. Against a REAL
Postgres, as the non-privileged role of the phase-4 rehearsal.

The fixture is the shape of the incident of 2026-10-19, with synthetic
values: an Invoices module whose word for a fee can mean three fields, a
region field with three spellings of one value, and the totals of one
month in two years. The tool transport points at the real ``/crm`` router,
so the term route, the aggregate, the question store, the rules and the
facts all run as in production.

The acceptance replay is a fake model's script: the tool calls that a
model makes for "the total of the fee for the region for September", and
nothing else. It must take at most 4 CRM tool calls.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_crm_answer_first_r8 import (  # noqa: F401
    _through_the_crm,
    add_rule,
    af,
    member,
)
from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    _user,
    bound,
    call,
    fills,
    mirror,
    module_row,
    plan,
    q_env,
    records,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# Without the gate the suite ERRORS where no ladder URL is set (deploy.yml).
pytestmark = _DB_GATE

TERM = "IP billing"
QID = "term:Invoices:ip-billing"
RULE = "IP billing means IPF charges"
SEPTEMBER = {"Circle": "Mumbai", "Invoice_Date.from": "2026-09-01",
             "Invoice_Date.to": "2026-09-30"}

#: key, label, type, fill.
FIELDS = [
    ("Name", "Name", "text", 1.0), ("Circle", "Circle", "text", 0.96),
    ("Invoice_Date", "Invoice Date", "date", 1.0),
    ("Item_Type", "Item Type", "select", 0.05),
    ("Total_Product_Amount", "Total Invoice Amount.", "currency", 0.999),
    ("Total_Invoice_Amount", "Total Tax Invoice Amount", "currency", 0.565),
    ("IPF_Charges", "IPF Charges", "currency", 0.5417),
    ("Total_IP_Infra", "Total (IP + Infra)", "number", 0.4954),
    ("Base_IP_Fees", "Base  IP", "currency", 0.4784),
    ("Total_SGST", "Total SGST", "currency", 0.979),
]


def _row(i: int, circle: str, day: str, ipf: int, infra: int, base: int,
         product: int, **more: Any) -> dict[str, Any]:
    return {"Name": f"INV-{i}", "Circle": circle, "Invoice_Date": day, "IPF_Charges": ipf,
            "Total_IP_Infra": infra, "Base_IP_Fees": base, "Total_Product_Amount": product,
            "Total_Invoice_Amount": round(product * 1.18, 2),
            "Total_SGST": round(product * 0.09, 2), **more}


def _rows() -> list[dict[str, Any]]:
    out = [_row(i, "Mumbai", "2026-09-10", 650000, 360000, 300000, 2000000)
           for i in range(10)]
    out[0]["Item_Type"] = "Ip_Rent"
    out.append(_row(10, "MUM", "2026-09-12", 800000, 400000, 100000, 1500000))
    out.append(_row(11, "MUMBAI", "2026-09-20", 642000, 371000, 100000, 1200000))
    # The same month a year before, and another region.
    out.append(_row(12, "Mumbai", "2025-09-15", 5586000, 3202000, 900000, 9000000))
    out.append(_row(13, "Pune", "2026-09-15", 1000000, 500000, 400000, 3000000))
    return out


def seed(p: Any, org: str) -> None:
    mirror(p, org, [module_row("Invoices", custom=False, singular="Invoice")])
    with p.admin_engine.begin() as c:
        for position, (key, label, kind, _fill) in enumerate(FIELDS):
            c.execute(text(
                "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, "
                "source, provider_api_name, position) VALUES (CAST(:o AS uuid), "
                "'module:Invoices', :k, :l, :t, 'zoho', :k, :pos)"),
                {"o": org, "k": key, "l": label, "t": kind, "pos": position})
    fills(p, org, "Invoices", {k: f for k, _l, _t, f in FIELDS})
    records(p, org, "Invoices", _rows())
    # The mapping as the AI left it: a sparse amount, and the date.
    plan(p, org, [{"kind": "catalogue", "module": "Invoices", "amount": "Base_IP_Fees",
                   "date": "Invoice_Date", "by": {"amount": "ai", "date": "ai"}}])


def _crm_calls(script: list[tuple[str, dict[str, Any]]]) -> int:
    return sum(1 for name, _args in script if name.startswith("crm_") or name == "org_facts")


async def _replay(p: Any, user: Any, monkeypatch: Any,
                  script: list[tuple[str, dict[str, Any]]]) -> list[str]:
    """Run a fake model's script of tool calls through the real router, in
    one run with a card channel, as the web chat holds it."""
    from acb_skills import ask_tools, crm_tools

    monkeypatch.setattr(ask_tools, "cards_refused", lambda: False)
    token = crm_tools.open_asks_for_run()
    crm_tools.mark_answer_tool(True)
    outs: list[str] = []
    try:
        for name, args in script:
            fn = getattr(crm_tools, name)
            outs.append(await _through_the_crm(p, user, monkeypatch, lambda f=fn, a=args: f(**a)))
    finally:
        crm_tools.release_asks(token)
    return outs


SCRIPT = [
    ("crm_list_modules", {}),
    ("crm_aggregate", {"entity": "module:Invoices", "term": TERM,
                       "field_filters": SEPTEMBER}),
]


async def test_the_replay_with_no_rule_asks_first_with_the_two_totals(
    af, app_engine, monkeypatch,
) -> None:
    """The acceptance case, unsure: the word means two fields whose totals
    differ, so the chat asks ONE question first, with each total, for
    September of the current year and all three spellings of the region."""
    from acb_common.today import today_line
    from acb_skills import crm_tools

    p = af
    seed(p, p.org_a)
    # The run knows the date, so "September" is September 2026.
    assert "October 2026" in today_line(datetime(2026, 10, 19, 6, tzinfo=UTC))
    outs = await _replay(p, member(p.org_a), monkeypatch, SCRIPT)
    assert _crm_calls(SCRIPT) <= 4
    out = outs[-1]
    assert out.startswith(crm_tools.ASK_FIRST), out
    assert "IPF Charges" in out and "₹79.4 lakh" in out
    assert "Total (IP + Infra)" in out and "₹43.7 lakh" in out
    payload = json.loads(next(ln for ln in out.splitlines() if ln.startswith("{")))
    card = payload["questions"][0]
    assert card["crm_question"] == QID
    assert [o["key"] for o in card["options"]][:2] == ["IPF_Charges", "Total_IP_Infra"]
    # The question is in the store for the admin, as a term.
    listed = await call(p, _user(p.org_a), "GET", "/crm/questions")
    assert listed.status_code == 200, listed.text
    term = next(q for q in listed.json()["shown"] if q["id"] == QID)
    assert term["kind"] == "term" and term["value"] == TERM


async def test_the_replay_with_the_rule_answers_79_42_lakh_for_sep_2026(
    af, app_engine, monkeypatch,
) -> None:
    """The acceptance case, clear: a business rule names the field, so the
    answer comes first: September 2026, IPF Charges, the three spellings."""
    from acb_skills import crm_tools

    p = af
    seed(p, p.org_a)
    saved = await add_rule(p, _user(p.org_a), RULE, "org")
    assert saved.status_code == 200, saved.text
    outs = await _replay(p, member(p.org_a), monkeypatch, SCRIPT)
    out = outs[-1]
    first = out.splitlines()[0]
    assert first.endswith("INR 7,942,000 across 12 matching records."), out
    assert crm_tools.ASK_FIRST not in out
    note = next(ln for ln in out.splitlines() if ln.startswith(crm_tools.SHOW_NOTE))
    assert '"IP billing" reads IPF Charges (IPF_Charges), because a business rule names it.' \
        in note
    assert "Circle is Mumbai (counted Mumbai, MUM and MUMBAI)" in note
    assert "Invoice_Date from 2026-09-01 to 2026-09-30" in note
    assert "₹43.7 lakh" in note  # the one other total
    assert _crm_calls(SCRIPT) <= 4


async def test_a_member_s_pick_answers_them_and_the_next_member_is_not_asked(
    af, app_engine, monkeypatch,
) -> None:
    from acb_skills import crm_tools

    p = af
    seed(p, p.org_a)
    first, second = member(p.org_a, 1), member(p.org_a, 2)
    await _replay(p, first, monkeypatch, SCRIPT)
    picked = await call(p, first, "POST", f"/crm/questions/{QID}/reply",
                        {"choice": "IPF_Charges"})
    assert picked.status_code == 200 and picked.json()["result"] == "proposal", picked.text
    for who, by in ((first, "me"), (second, "member")):
        got = await call(p, who, "GET",
                         "/crm/terms/resolve?entity=module:Invoices&term=IP%20billing")
        assert got.status_code == 200, got.text
        assert (got.json()["by"], got.json()["field"]) == (by, "IPF_Charges")
    outs = await _replay(p, second, monkeypatch, SCRIPT)
    assert outs[-1].splitlines()[0].endswith("INR 7,942,000 across 12 matching records.")
    assert crm_tools.ASK_FIRST not in outs[-1]


async def test_an_admin_answer_decides_for_everyone_and_another_org_sees_nothing(
    af, app_engine, monkeypatch,
) -> None:
    p = af
    seed(p, p.org_a)
    seed(p, p.org_b)
    await _replay(p, member(p.org_a), monkeypatch, SCRIPT)
    done = await call(p, _user(p.org_a), "POST", f"/crm/questions/{QID}/answer",
                      {"value": "Total_IP_Infra"})
    assert done.status_code == 200, done.text
    got = await call(p, member(p.org_a, 3), "GET",
                     "/crm/terms/resolve?entity=module:Invoices&term=ip%20BILLING")
    assert (got.json()["by"], got.json()["field"]) == ("admin", "Total_IP_Infra")
    other = await call(p, member(p.org_b), "GET",
                       "/crm/terms/resolve?entity=module:Invoices&term=IP%20billing")
    assert other.json()["by"] is None
    # A bad value of a term is refused, and writes nothing.
    bad = await call(p, _user(p.org_a), "POST", f"/crm/questions/{QID}/reply",
                     {"choice": "Total_SGST"})
    assert bad.status_code == 422


def _questions_row(p: Any, org: str) -> str:
    """The stored state of ``zoho:questions`` of *org*, as text."""
    with p.admin_engine.begin() as c:
        found = c.execute(text(
            "SELECT cursor_state::text FROM crm_sync_cursors WHERE organization_id = "
            "CAST(:o AS uuid) AND module = 'zoho:questions'"), {"o": org}).scalar()
    assert found and "ip-billing" in found, found
    return str(found)


@pytest.mark.parametrize("word", [
    f"{TERM} \u092e\u093e\u0938\u093f\u0915", f"{TERM} %", f"\u0928\u092f\u093e {TERM}",
])
async def test_an_answer_decides_only_the_word_of_its_question(
    af, app_engine, monkeypatch, word: str,
) -> None:
    """Task 4343: one question id holds many words, so an admin's answer of
    "IP billing" reached each of them."""
    from urllib.parse import quote

    p = af
    seed(p, p.org_a)
    await _replay(p, member(p.org_a), monkeypatch, SCRIPT)
    # The question is open: the other word gets no card.
    open_read = (await call(p, member(p.org_a, 4), "GET",
                            f"/crm/terms/resolve?entity=module:Invoices&term={quote(word)}")
                 ).json()
    assert open_read["ask"] is None and open_read["other_word"] is True, open_read
    # A member's own pick, and then an admin's answer.
    picked = await call(p, member(p.org_a, 3), "POST", f"/crm/questions/{QID}/reply",
                        {"choice": "IPF_Charges"})
    assert picked.status_code == 200, picked.text
    mine = (await call(p, member(p.org_a, 3), "GET",
                       f"/crm/terms/resolve?entity=module:Invoices&term={quote(word)}")).json()
    assert mine["by"] is None and mine["field"] is None, mine
    theirs = (await call(p, member(p.org_a, 5), "GET",
                         f"/crm/terms/resolve?entity=module:Invoices&term={quote(word)}")).json()
    assert theirs["by"] is None, theirs
    done = await call(p, _user(p.org_a), "POST", f"/crm/questions/{QID}/answer",
                      {"value": "Total_IP_Infra"})
    assert done.status_code == 200, done.text
    before = _questions_row(p, p.org_a)
    got = (await call(p, member(p.org_a, 3), "GET",
                      f"/crm/terms/resolve?entity=module:Invoices&term={quote(word)}")).json()
    assert got["id"] == QID and got["by"] is None and got["field"] is None, got
    assert got["ask"] is None and got["held"] is False and got["other_word"] is True
    # The stored question and its answer stay as they were.
    assert _questions_row(p, p.org_a) == before
    # The word of the question still reads its answer, and the wire is as before.
    same = (await call(p, member(p.org_a, 3), "GET",
                       "/crm/terms/resolve?entity=module:Invoices&term=ip-BILLING")).json()
    assert (same["by"], same["field"]) == ("admin", "Total_IP_Infra")
    assert "other_word" not in same
    out = await _replay(p, member(p.org_a, 3), monkeypatch, [
        ("crm_aggregate", {"entity": "module:Invoices", "term": word,
                           "field_filters": SEPTEMBER})])
    from acb_skills import crm_tools

    assert out[0].startswith(crm_tools.ASK_FIRST) and "Give no total yet" in out[0], out[0]
    assert "and with no term" in out[0]


async def test_a_text_filter_counts_each_spelling_and_seeds_the_alias_fact(
    af, app_engine,
) -> None:
    p = af
    seed(p, p.org_a)
    got = await call(p, member(p.org_a), "GET",
                     "/crm/aggregate?entity=module:Invoices&measure=sum&field=IPF_Charges"
                     "&field.Circle=mumbai&field.Invoice_Date.from=2026-09-01"
                     "&field.Invoice_Date.to=2026-09-30")
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["total"] == 7942000 and body["records"] == 12
    assert body["matched"] == {"Circle": ["Mumbai", "MUM", "MUMBAI"]}
    # The year before stays out, and so does another region.
    year_before = await call(p, member(p.org_a), "GET",
                             "/crm/aggregate?entity=module:Invoices&measure=sum"
                             "&field=IPF_Charges&field.Circle=Mumbai"
                             "&field.Invoice_Date.from=2025-09-01"
                             "&field.Invoice_Date.to=2025-09-30")
    assert year_before.json()["total"] == 5586000
    facts = await call(p, member(p.org_a), "GET", "/org/facts?app=crm")
    if facts.status_code == 404:  # the org-facts route is not on the CRM router
        from gateway.routes.crm.facts import crm_facts

        rows = await bound(p, p.org_a, lambda db: crm_facts(db, member(p.org_a)))
        meanings = [r.meaning for r in rows]
    else:
        meanings = [r["meaning"] for r in facts.json()["facts"]]
    assert any('Circle "Mumbai" also reads as MUM and MUMBAI' in m for m in meanings), meanings


async def test_a_filter_of_another_script_counts_only_its_own_value(
    af, app_engine, monkeypatch,
) -> None:
    """Task 4280: each value of another script folded to the same empty value,
    so a filter on one city counted every other such city."""
    from urllib.parse import quote

    p = af
    seed(p, p.org_a)
    mumbai, delhi = "\u092e\u0941\u0902\u092c\u0908", "\u0926\u093f\u0932\u094d\u0932\u0940"
    with p.admin_engine.begin() as c:
        for row in (_row(100, mumbai, "2027-01-10", 100, 1, 1, 1),
                    _row(101, delhi, "2027-01-11", 900, 1, 1, 1)):
            c.execute(text(
                "INSERT INTO crm_module_records (organization_id, module, ext_source, "
                "ext_id, name, fields) VALUES (CAST(:o AS uuid), 'Invoices', 'zoho', :e, "
                ":e, CAST(:f AS jsonb))"),
                {"o": p.org_a, "e": row["Name"], "f": json.dumps(row)})
    got = await call(p, member(p.org_a), "GET",
                     "/crm/aggregate?entity=module:Invoices&measure=sum&field=IPF_Charges"
                     f"&field.Circle={quote(mumbai)}"
                     "&field.Invoice_Date.from=2027-01-01&field.Invoice_Date.to=2027-01-31")
    assert got.status_code == 200, got.text
    body = got.json()
    assert (body["total"], body["records"]) == (100, 1), body
    assert body["matched"] in (None, {"Circle": [mumbai]}), body
    # The leaf of a `query` reads the same match (SEM-1b).
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "semantic_model_orgs", p.org_a, raising=False)
    leaf = quote(json.dumps([{"field": "Circle", "op": "eq", "value": mumbai}]))
    asked = await call(p, member(p.org_a), "GET",
                       "/crm/aggregate?entity=module:Invoices&measure=sum"
                       f"&field=IPF_Charges&query={leaf}")
    assert asked.status_code == 200, asked.text
    assert (asked.json()["total"], asked.json()["records"]) == (100, 1), asked.json()


async def test_a_symbol_and_a_no_break_space_keep_each_value(
    af, app_engine, monkeypatch,
) -> None:
    """Task 4282: "C++" counted "C" and "C#", and a value that ends in a
    no-break space counted nothing."""
    from urllib.parse import quote

    p = af
    seed(p, p.org_a)
    rows = [("C", 1), ("C++", 10), ("C#", 100), ("Nashik\u00a0", 1000), ("Nashik", 20000)]
    with p.admin_engine.begin() as c:
        for i, (circle, ipf) in enumerate(rows):
            row = _row(200 + i, circle, "2027-02-10", ipf, 1, 1, 1)
            c.execute(text(
                "INSERT INTO crm_module_records (organization_id, module, ext_source, "
                "ext_id, name, fields) VALUES (CAST(:o AS uuid), 'Invoices', 'zoho', :e, "
                ":e, CAST(:f AS jsonb))"),
                {"o": p.org_a, "e": row["Name"], "f": json.dumps(row)})

    async def total(circle: str) -> tuple[Any, int]:
        got = await call(p, member(p.org_a), "GET",
                         "/crm/aggregate?entity=module:Invoices&measure=sum&field=IPF_Charges"
                         f"&field.Circle={quote(circle)}"
                         "&field.Invoice_Date.from=2027-02-01"
                         "&field.Invoice_Date.to=2027-02-28")
        assert got.status_code == 200, got.text
        return got.json()["total"], got.json()["records"]

    assert await total("C") == (1, 1)
    assert await total("C++") == (10, 1)
    assert await total("C#") == (100, 1)
    assert await total("Nashik") == (21000, 2)
    # The leaf of a `query` reads the same match (SEM-1b).
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "semantic_model_orgs", p.org_a, raising=False)
    leaf = quote(json.dumps([{"field": "Circle", "op": "eq", "value": "C++"}]))
    asked = await call(p, member(p.org_a), "GET",
                       "/crm/aggregate?entity=module:Invoices&measure=sum"
                       f"&field=IPF_Charges&query={leaf}")
    assert (asked.json()["total"], asked.json()["records"]) == (10, 1), asked.json()


async def test_a_filter_reads_every_value_of_a_large_field(
    af, app_engine, monkeypatch,
) -> None:
    """Task 4339: the read took the 500 most frequent values, so a second
    owner of a short form, and a rare spelling, were not seen."""
    p = af
    seed(p, p.org_a)
    rows = [(f"Zone {i:04d}", 1) for i in range(600)] * 2
    # "Nagpur" sits in the first 500 values by count, "Nagina Road" past them.
    rows += [("Nagpur", 10)] * 4 + [("Nagina Road", 20), ("North East", 100),
                                    ("North East", 100), ("North-East", 1000)]
    with p.admin_engine.begin() as c:
        for i, (circle, ipf) in enumerate(rows):
            row = _row(1000 + i, circle, "2027-03-10", ipf, 1, 1, 1)
            c.execute(text(
                "INSERT INTO crm_module_records (organization_id, module, ext_source, "
                "ext_id, name, fields) VALUES (CAST(:o AS uuid), 'Invoices', 'zoho', :e, "
                ":e, CAST(:f AS jsonb))"),
                {"o": p.org_a, "e": row["Name"], "f": json.dumps(row)})

    async def total(circle: str) -> tuple[Any, int]:
        got = await call(p, member(p.org_a), "GET",
                         "/crm/aggregate?entity=module:Invoices&measure=sum&field=IPF_Charges"
                         f"&field.Circle={circle}&field.Invoice_Date.from=2027-03-01"
                         "&field.Invoice_Date.to=2027-03-31")
        assert got.status_code == 200, got.text
        return got.json()["total"], got.json()["records"]

    # Two values start with "Nag", so it counts neither.
    assert (await total("Nag"))[1] == 0
    assert await total("Nagp") == (40, 4)
    # The rare spelling counts with the frequent one.
    assert await total("north%20east") == (1200, 3)
    # A read that passes the guard counts the equal values that it read, and
    # no short form.
    from gateway.routes.crm import field_sql

    monkeypatch.setattr(field_sql, "ALIAS_VALUES", 400)
    assert (await total("Nagp"))[1] == 0
    assert await total("nagpur") == (40, 4)
    assert await total("north%20east") == (200, 2)


async def test_a_text_filter_counts_each_value_that_the_answer_states(
    af, app_engine, monkeypatch,
) -> None:
    """Task 4377: Python and Postgres lower some letters in two ways, and
    Python trims more spaces. The filter bound the Python form, so a value
    that the answer stated was not always counted."""
    from urllib.parse import quote

    from acb_common import get_settings

    # The words `.not` and `.in` belong to the module find flag.
    monkeypatch.setattr(get_settings(), "crm_module_find_orgs", "*", raising=False)
    p = af
    seed(p, p.org_a)
    rows = {"\u0130stanbul": 1, "istanbul": 10, "\u039f\u0394\u039f\u03a3": 100,
            "\u03bf\u03b4\u03bf\u03c2": 1000, "Mu\u2003": 10000, "Mu": 100000,
            "Mu\u3000": 1000000}
    with p.admin_engine.begin() as c:
        for i, (circle, ipf) in enumerate(rows.items()):
            row = _row(3000 + i, circle, "2027-04-10", ipf, 1, 1, 1)
            c.execute(text(
                "INSERT INTO crm_module_records (organization_id, module, ext_source, "
                "ext_id, name, fields) VALUES (CAST(:o AS uuid), 'Invoices', 'zoho', :e, "
                ":e, CAST(:f AS jsonb))"),
                {"o": p.org_a, "e": row["Name"], "f": json.dumps(row)})

    async def read(circle: str, how: str = "") -> dict[str, Any]:
        got = await call(p, member(p.org_a), "GET",
                         "/crm/aggregate?entity=module:Invoices&measure=sum&field=IPF_Charges"
                         f"&field.Circle{how}={quote(circle)}"
                         "&field.Invoice_Date.from=2027-04-01"
                         "&field.Invoice_Date.to=2027-04-30")
        assert got.status_code == 200, got.text
        return got.json()

    for asked in ("istanbul", "\u0130stanbul", "\u03bf\u03b4\u03bf\u03c2", "\u039f\u0394\u039f\u03a3",
                  "mu", "Mu\u2003"):
        got = await read(asked)
        stated = set(got["matched"]["Circle"])
        assert got["total"] == sum(rows[v] for v in stated), (ascii(asked), got)
        assert got["records"] == len(stated), (ascii(asked), got)
        assert len(stated) >= 2, (ascii(asked), stated)
    # `.not` is the complement, and `.in` counts the values of each part.
    whole = sum(rows.values())
    one = await read("istanbul")
    assert (await read("istanbul", ".not"))["total"] == whole - one["total"]
    both = await read("istanbul,mu", ".in")
    assert both["total"] == one["total"] + (await read("mu"))["total"]


async def test_a_field_with_no_stated_values_matches_as_before(af, app_engine) -> None:
    """Task 4377: a multiselect has no ``matched``. A value with a wide space,
    a dotted capital I or a last capital sigma still finds the records that it
    found before, and its own."""
    from urllib.parse import quote

    p = af
    seed(p, p.org_a)
    stored = {"\u039f\u0394\u039f\u03a3": 1, "\u03bf\u03b4\u03bf\u03c2": 10,
              "Mu": 100, "Mu\u2003": 1000, "\u0130stanbul": 10000,
              "i\u0307stanbul": 100000}
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, "
            "source, provider_api_name, position) VALUES (CAST(:o AS uuid), "
            "'module:Invoices', 'Tags', 'Tags', 'multiselect', 'zoho', 'Tags', 90)"),
            {"o": p.org_a})
        for i, (tag, ipf) in enumerate(stored.items()):
            row = _row(4000 + i, "Z", "2027-05-10", ipf, 1, 1, 1, Tags=[tag])
            c.execute(text(
                "INSERT INTO crm_module_records (organization_id, module, ext_source, "
                "ext_id, name, fields) VALUES (CAST(:o AS uuid), 'Invoices', 'zoho', :e, "
                ":e, CAST(:f AS jsonb))"),
                {"o": p.org_a, "e": row["Name"], "f": json.dumps(row)})

    async def total(tag: str) -> Any:
        got = await call(p, member(p.org_a), "GET",
                         "/crm/aggregate?entity=module:Invoices&measure=sum&field=IPF_Charges"
                         f"&field.Tags={quote(tag)}&field.Invoice_Date.from=2027-05-01"
                         "&field.Invoice_Date.to=2027-05-31")
        assert got.status_code == 200, got.text
        assert "matched" not in got.json(), got.json()
        return got.json()["total"]

    assert await total("\u039f\u0394\u039f\u03a3") == 11
    assert await total("Mu\u2003") == 1100
    assert await total("mu") == 100
    assert await total("\u0130stanbul") == 110000


async def test_a_query_in_of_a_text_field_states_each_part(af, app_engine, monkeypatch) -> None:
    from urllib.parse import quote

    from acb_common import get_settings

    p = af
    seed(p, p.org_a)
    monkeypatch.setattr(get_settings(), "semantic_model_orgs", p.org_a, raising=False)
    leaf = quote(json.dumps([{"field": "Circle", "op": "in", "value": ["Mumbai", "Pune"]}]))
    got = (await call(p, member(p.org_a), "GET",
                      "/crm/aggregate?entity=module:Invoices&measure=count"
                      f"&query={leaf}")).json()
    assert {"Mumbai", "MUM", "MUMBAI", "Pune"} <= set(got["matched"]["Circle"]), got


async def test_the_term_fact_reaches_the_facts(af, app_engine, monkeypatch) -> None:
    from gateway.routes.crm.facts import crm_facts

    p = af
    seed(p, p.org_a)
    await _replay(p, member(p.org_a), monkeypatch, SCRIPT)
    rows = await bound(p, p.org_a, lambda db: crm_facts(db, member(p.org_a)))
    term = next(r for r in rows if r.subject == f"term:{TERM}")
    assert "may mean IPF Charges, Total (IP + Infra) and Base  IP" in term.meaning


async def test_the_evidence_moves_the_sparse_amount_to_the_ex_gst_field(af, app_engine) -> None:
    """Part 5: the amount pick of the pipeline reads the arithmetic (the
    tax total is the amount times 1.18), and prefers the most filled field
    that excludes GST. The admin's answer would stay: ``merge_item``."""
    from gateway.crm_sync import catalogue as cat
    from gateway.crm_sync.map_pipeline import DbSource
    from gateway.routes.crm.questions import load

    p = af
    seed(p, p.org_a)
    inputs = await bound(p, p.org_a, lambda db: load(db, p.org_a, full=False))
    src = inputs.sources["Invoices"]

    async def evidence(db: Any) -> Any:
        from gateway.routes.crm.questions import module_evidence

        return await module_evidence(db, p.org_a, src, cat.amount_evidence_fields(src))

    found = await bound(p, p.org_a, evidence)
    assert "excludes_gst" in found["Total_Product_Amount"]
    assert "includes_gst" in found["Total_Invoice_Amount"]
    assert cat.code_amount_ex_gst(src, found).key == "Total_Product_Amount"
    # The pipeline's own read gives the same, in its own tenant session.
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._tenant_ladder import tenant_engine_scope

    scope = clear_tenant()
    token = bind_tenant(p.org_a)
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            again = await DbSource(p.org_a).amount_evidence(src)
    finally:
        release_tenant(token)
        release_tenant(scope)
    assert again == found
