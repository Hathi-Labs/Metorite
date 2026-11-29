"""R8 — a word for a field links before the 422, through the real router (SEM-2b).

Spec: ``project-docs/specs/semantic_model.md`` §5 step 3 and §10.2 row SEM-2b.
Task 3843. Against a REAL Postgres, as the non-privileged role of the phase-4
rehearsal. The fixture is synthetic: no name or value of a real org.

1. A label in a measure, a filter, a range, a group, a split and a ``query``
   leaf gives the total of its key, and the answer names it (``linked_as``).
2. A linked text filter keeps its spelling counts, and the alias fact is
   seeded under the KEY, never under the word.
3. A word that two fields share is a 422 that names the keys. It picks none.
4. A hidden field is never a target. Its exact key reads as before.
5. Org B never links a word of org A, and never reads a record of org A.
6. An admin's answer of a term links its field, only on ``CRM_QUESTIONS_ORGS``,
   and only with the GST evidence in its cache. A name with an operator links
   nothing, and two names of one field are refused.
7. Off ``SEMANTIC_MODEL_ORGS`` the answer is the answer of before: a word in a
   filter is the old 422, and a call with keys is byte for byte the same.
8. The chat tool names the linked field and words the filter with the key.

Non-vacuity (each mutation was run once, and the named test went red):

* let ``_fold`` drop ``!`` and a dash at an end:
  ``test_a_name_with_an_operator_never_links`` fails;
* drop the twin check of ``link_names``:
  ``test_two_names_of_one_field_are_refused`` fails;
* link a term with no evidence:
  ``test_a_term_with_no_checked_evidence_picks_nothing`` fails;
* take an answer with no ``same_term`` check:
  ``test_a_term_that_shares_its_id_picks_nothing`` fails;
* let a word of a hidden answer fall to a label:
  ``test_a_term_answer_of_a_hidden_field_links_nothing`` fails;
* drop ``visible`` from ``linkable``: ``test_a_hidden_field_is_never_linked``
  fails;
* link before the flag check in ``link_names``:
  ``test_off_the_flag_each_answer_is_the_one_of_before`` fails;
* keep the asked ``pairs`` in ``_read``:
  ``test_a_worded_date_range_keeps_its_baseline`` fails.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlencode

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import HTTPException
from sqlalchemy import text

from tests.unit._crm_redis_fake import RawRedis, tenant_client
from tests.unit.test_crm_answer_first_r8 import _through_the_crm, member
from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    _user,
    bound,
    call,
    cursor,
    fills,
    mirror,
    module_row,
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

#: key, label, type, visible.
FIELDS_A: list[tuple[str, str, str, bool]] = [
    ("Name", "Name", "text", True),
    ("Circle", "Region", "text", True),
    ("Invoice_Date", "Raised On", "date", True),
    ("Item_Type", "Item Kind", "select", True),
    ("IPF_Charges", "IP Fee", "currency", True),
    ("Rent_Amt", "Rent Amount", "currency", True),
    ("Deposit_A", "Deposit", "currency", True),
    ("Deposit_B", "Deposit", "currency", True),
    ("Margin_Secret", "Hidden Margin", "currency", False),
    ("Margin_Open", "Margin", "currency", True),
]
#: Org B holds the module with the SAME keys, and other labels.
FIELDS_B: list[tuple[str, str, str, bool]] = [
    ("Name", "Name", "text", True),
    ("Circle", "Zone Code", "text", True),
    ("Invoice_Date", "Day", "date", True),
    ("IPF_Charges", "Other Charge", "currency", True),
]


def _row(i: int, circle: str, day: str, ipf: int, kind: str = "Rent") -> dict[str, Any]:
    return {"Name": f"INV-{i}", "Circle": circle, "Invoice_Date": day, "Item_Type": kind,
            "IPF_Charges": ipf, "Rent_Amt": ipf * 2, "Deposit_A": 1, "Deposit_B": 2,
            "Margin_Secret": 5}


ROWS_A = [
    _row(1, "Mumbai", "2026-09-10", 100),
    _row(2, "MUM", "2026-09-12", 200, "Power"),
    _row(3, "MUMBAI", "2026-09-20", 300),
    _row(4, "Pune", "2026-09-15", 1000),
    _row(5, "Mumbai", "2025-09-15", 5000),
]
ROWS_B = [_row(1, "Mumbai", "2026-09-10", 99999)]


class _Cache(RawRedis):
    """The fake Redis with ``ttl``, which the evidence cache reads."""

    async def ttl(self, name: str) -> int:
        self._check()
        found = self.store.get(name)
        return found[0] if found is not None else -2


def _fields(p: Any, org: str, module: str, rows: list[tuple[str, str, str, bool]]) -> None:
    with p.admin_engine.begin() as c:
        for position, (key, label, kind, visible) in enumerate(rows):
            c.execute(text(
                "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, "
                "source, provider_api_name, position, visible) VALUES (CAST(:o AS uuid), "
                ":e, :k, :l, :t, 'zoho', :k, :pos, :v)"),
                {"o": org, "e": f"module:{module}", "k": key, "l": label, "t": kind,
                 "pos": position, "v": visible})


@pytest.fixture
def lk(q_env, monkeypatch):
    """Org A and org B mirror Invoices. The semantic flag starts empty, and
    ``flag(value)`` sets it. The module find words are on, for the two-group
    page."""
    from acb_common import get_settings

    p = q_env
    for org, defs, rows in ((p.org_a, FIELDS_A, ROWS_A), (p.org_b, FIELDS_B, ROWS_B)):
        mirror(p, org, [module_row("Invoices", custom=False, singular="Invoice")])
        _fields(p, org, "Invoices", defs)
        fills(p, org, "Invoices", {key: 1.0 for key, _l, _t, _v in defs})
        records(p, org, "Invoices", rows)
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_module_find_orgs", "*", raising=False)
    # The GST evidence cache of the term step, as a fake Redis.
    from gateway.routes.crm import questions

    raw = _Cache()
    p.cache = raw
    monkeypatch.setattr(questions, "_redis", lambda: tenant_client(raw))

    def flag(value: str) -> None:
        monkeypatch.setattr(settings, "semantic_model_orgs", value, raising=False)

    p.flag = flag
    flag("")
    return p


def _path(**query: Any) -> str:
    return "/crm/aggregate?" + urlencode({"entity": "module:Invoices", **query})


async def _get(p: Any, org: str, **query: Any) -> Any:
    return await call(p, member(org), "GET", _path(**query))


async def _ok(p: Any, org: str, **query: Any) -> dict[str, Any]:
    res = await _get(p, org, **query)
    assert res.status_code == 200, (query, res.text)
    return res.json()


async def _refused(p: Any, org: str, **query: Any) -> dict[str, Any]:
    res = await _get(p, org, **query)
    assert res.status_code == 422, (query, res.text)
    return res.json()["detail"]


BY_KEY = {"measure": "sum", "field": "IPF_Charges", "field.Circle": "mumbai",
          "field.Invoice_Date.from": "2026-09-01", "field.Invoice_Date.to": "2026-09-30"}
BY_WORD = {"measure": "sum", "field": "ip fee", "field.region": "mumbai",
           "field.raised on.from": "2026-09-01", "field.raised on.to": "2026-09-30"}


# ── 1 and 2. A word reads as its key ────────────────────────────────────────


async def test_a_label_gives_the_same_total_as_its_key(lk, app_engine) -> None:
    lk.flag(lk.org_a)
    keyed = await _ok(lk, lk.org_a, **BY_KEY)
    worded = await _ok(lk, lk.org_a, **BY_WORD)
    assert keyed["total"] == 600 and keyed["records"] == 3
    assert (worded["total"], worded["records"]) == (keyed["total"], keyed["records"])
    assert worded["field"] == "IPF_Charges"
    # The spelling counts follow the key, so the total counts every spelling.
    assert worded["matched"] == keyed["matched"] == {"Circle": ["Mumbai", "MUM", "MUMBAI"]}
    assert {(w["word"], w["key"], w["step"]) for w in worded["linked_as"]} == {
        ("ip fee", "IPF_Charges", "label"), ("region", "Circle", "label"),
        ("raised on", "Invoice_Date", "label")}
    # A linked answer holds `linked_as` and never `resolved` (task 3864).
    assert "resolved" not in worded and "linked_as" not in keyed


async def test_a_worded_date_range_keeps_its_baseline(lk, app_engine, monkeypatch) -> None:
    """NUM-2 reads the pairs again after the filters, so each reader must take
    the linked pairs. With the asked pairs, the worded range has no day field
    and no baseline."""
    from acb_common import get_settings

    lk.flag(lk.org_a)
    monkeypatch.setattr(get_settings(), "crm_answer_first_orgs", lk.org_a, raising=False)
    keyed = await _ok(lk, lk.org_a, **BY_KEY)
    worded = await _ok(lk, lk.org_a, **BY_WORD)
    assert keyed["baseline"], keyed
    assert worded["baseline"] == keyed["baseline"]
    assert worded.get("coverage") == keyed.get("coverage")


async def test_the_alias_fact_is_seeded_under_the_key(lk, app_engine) -> None:
    lk.flag(lk.org_a)
    await _ok(lk, lk.org_a, **BY_WORD)
    with lk.admin_engine.begin() as c:
        state = c.execute(text(
            "SELECT cursor_state FROM crm_sync_cursors WHERE organization_id = "
            "CAST(:o AS uuid) AND module = 'zoho:questions'"), {"o": lk.org_a}).scalar()
    names = list((state or {}).get("aliases", {}))
    assert "Invoices.Circle.Mumbai" in names, names
    assert not [n for n in names if "region" in n.lower()], names


async def test_a_group_a_split_and_a_query_leaf_link_too(lk, app_engine) -> None:
    lk.flag(lk.org_a)
    grouped = await _ok(lk, lk.org_a, measure="sum", field="ip fee", group_field="item kind")
    assert grouped["group_field"] == "Item_Type" and grouped["total"] == 6600
    split = await _ok(lk, lk.org_a, measure="sum", fields="ip fee,rent amount")
    assert [s["field"] for s in split["split"]] == ["IPF_Charges", "Rent_Amt"]
    assert [s["total"] for s in split["split"]] == [6600, 13200]
    query = json.dumps([{"field": "region", "op": "eq", "value": "Pune"}])
    asked = await _ok(lk, lk.org_a, measure="sum", field="ip fee", query=query)
    assert asked["total"] == 1000 and asked["records"] == 1
    assert ("region", "Circle") in {(w["word"], w["key"]) for w in asked["linked_as"]}


async def test_two_group_fields_page_by_their_keys(lk, app_engine) -> None:
    lk.flag(lk.org_a)
    paged = await _ok(lk, lk.org_a, measure="sum", field="ip fee", group_field="item kind",
                      group_field2="raised on", bucket="month")
    assert (paged["group_field"], paged["group_field2"]) == ("Item_Type", "Invoice_Date")
    assert paged["total"] == 6600 and paged["group_count"] == 3
    assert {w["key"] for w in paged["linked_as"]} == {
        "IPF_Charges", "Item_Type", "Invoice_Date"}


# ── An operator in a name, and two names of one field ───────────────────────


@pytest.mark.parametrize("query", [
    {"measure": "count", "field.region !": "Mumbai"},
    {"measure": "count", "field.-region": "Mumbai"},
    {"measure": "count", "field.region-": "Mumbai"},
    {"measure": "count", "field.rent amount>": "600"},
    {"measure": "count", "field.rent amount<": "600"},
    {"measure": "count", "field.raised on >": "2026-09-01"},
    {"measure": "count", "field.region*": "Mum"},
])
async def test_a_name_with_an_operator_never_links(lk, app_engine, query) -> None:
    """The operator must never fold away: "region !=" is not "equals"."""
    lk.flag(lk.org_a)
    detail = await _refused(lk, lk.org_a, **query)
    assert detail["code"] == "unknown_field", detail


@pytest.mark.parametrize("query", [
    {"field.Circle": "mumbai", "field.region": "Pune"},
    {"field.Invoice_Date.from": "2026-09-01", "field.raised on.from": "2026-09-14"},
])
async def test_two_names_of_one_field_are_refused(lk, app_engine, query) -> None:
    lk.flag(lk.org_a)
    detail = await _refused(lk, lk.org_a, measure="count", **query)
    assert detail["code"] == "duplicate_filter", detail


async def test_two_ends_of_one_range_by_word_are_fine(lk, app_engine) -> None:
    lk.flag(lk.org_a)
    got = await _ok(lk, lk.org_a, measure="count",
                    **{"field.Invoice_Date.from": "2026-09-01",
                       "field.raised on.to": "2026-09-30"})
    assert got["records"] == 4


# ── 3. A close pair never picks ─────────────────────────────────────────────


@pytest.mark.parametrize("query", [
    {"measure": "sum", "field": "deposit"},
    {"measure": "count", "field.deposit": "1"},
    {"measure": "count", "group_field": "deposit"},
])
async def test_a_word_that_two_fields_share_names_both_and_picks_none(
    lk, app_engine, query,
) -> None:
    lk.flag(lk.org_a)
    detail = await _refused(lk, lk.org_a, **query)
    assert detail["code"] == "ambiguous_field", detail
    assert detail["keys"] == ["Deposit_A", "Deposit_B"]
    assert "'Deposit_A'" in detail["message"] and "'Deposit_B'" in detail["message"]


# ── 4. A hidden field ───────────────────────────────────────────────────────


@pytest.mark.parametrize("query", [
    {"measure": "sum", "field": "hidden margin"},
    {"measure": "count", "field.hidden margin": "5"},
    {"measure": "count", "group_field": "margin_secret"},
])
async def test_a_hidden_field_is_never_linked(lk, app_engine, query) -> None:
    lk.flag(lk.org_a)
    detail = await _refused(lk, lk.org_a, **query)
    assert detail["code"] == "unknown_field", detail
    # The suggestions never point at the hidden field.
    assert "Margin_Secret" not in detail["message"].split("Its fields are:")[0], detail


async def test_the_exact_key_of_a_hidden_field_reads_as_before(lk, app_engine) -> None:
    lk.flag(lk.org_a)
    got = await _ok(lk, lk.org_a, measure="sum", field="Margin_Secret")
    assert got["total"] == 25 and "linked_as" not in got


# ── Only the route links ────────────────────────────────────────────────────


async def test_the_digest_and_a_verified_question_link_nothing(lk, app_engine) -> None:
    """``aggregate.compute`` takes stored keys. A key that is gone stays a 422,
    so a saved read never moves to a field that has the same label."""
    from gateway.crm_sync.digest import _list_params
    from gateway.routes.crm.aggregate import compute

    lk.flag(lk.org_a)

    async def saved(db: Any) -> Any:
        with pytest.raises(HTTPException) as exc:
            await compute("module:Invoices", measure="sum", field="IPF_Charges",
                          pairs=[("region", "mumbai")], params=_list_params())
        return exc.value.detail

    detail = await bound(lk, lk.org_a, saved)
    assert detail["code"] == "unknown_field", detail


# ── 5. Another org ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("query", [
    {"measure": "sum", "field": "ip fee"},
    {"measure": "count", "field.region": "Mumbai"},
])
async def test_org_b_never_links_a_word_of_org_a(lk, app_engine, query) -> None:
    lk.flag(f"{lk.org_a},{lk.org_b}")
    detail = await _refused(lk, lk.org_b, **query)
    assert detail["code"] == "unknown_field", detail
    assert "IP Fee" not in detail["message"] and "Region" not in detail["message"]


async def test_org_b_links_its_own_word_over_its_own_records(lk, app_engine) -> None:
    lk.flag(f"{lk.org_a},{lk.org_b}")
    got = await _ok(lk, lk.org_b, measure="sum", field="other charge",
                    **{"field.zone code": "mumbai"})
    assert got["total"] == 99999 and got["records"] == 1
    assert got["matched"] == {"Circle": ["Mumbai"]}


# ── 6. An admin's term answer ───────────────────────────────────────────────


def _answer_term(p: Any, org: str, word: str, key: str) -> None:
    """An admin's answer, with the word that the chat asked about, as the term
    route stores both."""
    from gateway.crm_sync.terms import term_id

    qid = term_id("Invoices", word)
    cursor(p, org, "zoho:questions",
           {"terms": {qid: {"module": "Invoices", "word": word}},
            "term_answers": {qid: {"field": key}}})


async def _warm(p: Any, org: str, word: str) -> None:
    """The term route computes the GST evidence of the module and caches it."""
    res = await call(p, member(org), "GET", "/crm/terms/resolve?" + urlencode(
        {"entity": "module:Invoices", "term": word}))
    assert res.status_code == 200, res.text


async def test_a_term_with_no_checked_evidence_picks_nothing(lk, app_engine) -> None:
    """A cold cache must not change the field that a total reads."""
    lk.flag(lk.org_a)
    _answer_term(lk, lk.org_a, "ip fee", "Rent_Amt")
    cold = await _refused(lk, lk.org_a, measure="sum", field="ip fee")
    assert cold["code"] == "term_not_ready", cold
    filtered = await _refused(lk, lk.org_a, measure="count", **{"field.ip fee": "100"})
    assert filtered["code"] == "term_not_ready", filtered
    await _warm(lk, lk.org_a, "ip fee")
    warm = await _ok(lk, lk.org_a, measure="sum", field="ip fee")
    assert warm["linked_as"] and warm["field"] == warm["linked_as"][0]["key"]
    # A Redis fault reads as no check, so it refuses too. It never switches field.
    lk.cache.fail = RuntimeError("redis down")
    down = await _refused(lk, lk.org_a, measure="sum", field="ip fee")
    assert down["code"] == "term_not_ready", down


async def test_an_admin_term_answer_links_its_field(lk, app_engine) -> None:
    lk.flag(f"{lk.org_a},{lk.org_b}")
    _answer_term(lk, lk.org_a, "ipf billing", "IPF_Charges")
    await _warm(lk, lk.org_a, "ipf billing")
    got = await _ok(lk, lk.org_a, measure="sum", field="IPF billing")
    assert got["total"] == 6600 and got["field"] == "IPF_Charges"
    assert [(w["key"], w["step"]) for w in got["linked_as"]] == [("IPF_Charges", "term")]
    other = await _refused(lk, lk.org_b, measure="sum", field="IPF billing")
    assert other["code"] == "unknown_field", other


@pytest.mark.parametrize(("answered", "word"), [
    ("slab 1.5", "slab 1-5"),
    ("slab 1.5", "slab 1.5"),
    ("ip fee %", "ip fee"),
])
async def test_a_term_that_shares_its_id_picks_nothing(
    lk, app_engine, answered: str, word: str,
) -> None:
    """One term id holds many words. The answer of "ip fee %" must not decide
    "ip fee", and "slab 1.5" reads no term step at all."""
    lk.flag(lk.org_a)
    _answer_term(lk, lk.org_a, answered, "Rent_Amt")
    detail = await _refused(lk, lk.org_a, measure="sum", field=word)
    assert detail["code"] == "term_shared_name", (word, detail)


async def test_the_tool_words_a_padded_key_with_its_filter(lk, app_engine, monkeypatch) -> None:
    lk.flag(lk.org_a)
    out = await _tool(lk, member(lk.org_a), monkeypatch, measure="count",
                      field_filters={" Circle.not": "Pune"})
    assert "Circle is not Pune" in out and 'Read "Circle"' not in out, out


async def test_a_term_answer_waits_for_the_questions_flag(lk, app_engine, monkeypatch) -> None:
    from acb_common import get_settings

    lk.flag(lk.org_a)
    _answer_term(lk, lk.org_a, "ipf billing", "IPF_Charges")
    monkeypatch.setattr(get_settings(), "crm_questions_orgs", "", raising=False)
    detail = await _refused(lk, lk.org_a, measure="sum", field="IPF billing")
    assert detail["code"] == "unknown_field", detail


async def test_a_term_answer_of_a_hidden_field_links_nothing(lk, app_engine) -> None:
    """A visible field holds the label "Margin", and the admin set the word to
    a hidden field. The word never falls to the label."""
    lk.flag(lk.org_a)
    _answer_term(lk, lk.org_a, "margin", "Margin_Secret")
    detail = await _refused(lk, lk.org_a, measure="sum", field="margin")
    assert detail["code"] == "term_field_hidden", detail
    assert "Margin_Secret" not in detail["message"], detail
    filtered = await _refused(lk, lk.org_a, measure="count", **{"field.margin": "5"})
    assert filtered["code"] == "term_field_hidden", filtered


# ── 7. The flag off ─────────────────────────────────────────────────────────


async def test_off_the_flag_each_answer_is_the_one_of_before(lk, app_engine) -> None:
    detail = await _refused(lk, lk.org_a, measure="count", **{"field.region": "Mumbai"})
    assert detail["code"] == "unknown_field", detail
    # The task 3864 label match of a measure stays, with `resolved`.
    labelled = await _ok(lk, lk.org_a, measure="sum", field="ip fee")
    assert labelled["resolved"] == {"ip fee": "IPF_Charges"} and "linked_as" not in labelled
    ambiguous = await _refused(lk, lk.org_a, measure="sum", field="deposit")
    assert ambiguous["code"] == "unknown_field", ambiguous
    off = await _get(lk, lk.org_a, **BY_KEY)
    lk.flag(lk.org_a)
    on = await _get(lk, lk.org_a, **BY_KEY)
    assert off.status_code == on.status_code == 200
    assert off.json() == on.json()


async def test_another_org_on_the_list_leaves_org_a_off(lk, app_engine) -> None:
    lk.flag(lk.org_b)
    detail = await _refused(lk, lk.org_a, measure="count", **{"field.region": "Mumbai"})
    assert detail["code"] == "unknown_field", detail


# ── 8. The chat tool ────────────────────────────────────────────────────────


async def _tool(p: Any, user: Any, monkeypatch: Any, **args: Any) -> str:
    from acb_skills import crm_tools

    return await _through_the_crm(
        p, user, monkeypatch, lambda: crm_tools.crm_aggregate("module:Invoices", **args))


async def test_the_tool_names_the_linked_field_and_words_the_key(
    lk, app_engine, monkeypatch,
) -> None:
    lk.flag(lk.org_a)
    out = await _tool(
        lk, member(lk.org_a), monkeypatch, measure="sum", field="ip fee",
        field_filters={"region": "mumbai", "raised on.from": "2026-09-01",
                       "raised on.to": "2026-09-30"})
    assert 'Read "ip fee" as the field "IPF_Charges" by its label.' in out, out
    assert 'Read "region" as the field "Circle" by its label.' in out, out
    assert "Circle is mumbai (counted Mumbai, MUM and MUMBAI)" in out, out
    assert "Invoice_Date from 2026-09-01 to 2026-09-30" in out, out
    assert "600" in out.splitlines()[0], out


async def test_the_tool_never_reads_an_operator_as_equals(
    lk, app_engine, monkeypatch,
) -> None:
    lk.flag(lk.org_a)
    out = await _tool(lk, member(lk.org_a), monkeypatch, measure="sum", field="ip fee",
                      field_filters={"region !=": "mumbai"})
    assert "Refused" in out and "Read \"region !=\"" not in out, out


async def test_the_tool_passes_on_the_keys_of_a_shared_word(
    lk, app_engine, monkeypatch,
) -> None:
    lk.flag(lk.org_a)
    out = await _tool(lk, member(lk.org_a), monkeypatch, measure="sum", field="deposit")
    assert "Deposit_A" in out and "Deposit_B" in out, out
