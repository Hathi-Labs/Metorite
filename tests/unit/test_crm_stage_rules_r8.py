"""R8 — the rules of a stage, on the screen (CRX 9d, task 6150).

Spec: ``project-docs/specs/crm_complete.md`` §15, slice 9d. Code:
``routes/crm/admin.py``, ``routes/crm/pipeline.py`` (``entry_rules`` and
``_require_entry_fields``) and ``routes/crm/records.py``.

What this proves against a REAL Postgres, as the NON-privileged role under
FORCE RLS, through the real ``/crm`` router, with two organizations:

1. Migration 761 runs again, and it gives the lead statuses the column.
2. ``GET /crm/mode`` says ``stage_rules`` only on the flag.
3. The admin write takes ``custom.<key>`` of a field of THIS org only. A field
   of the other org is invisible under RLS, so it is a 422.
4. A move with a missing value is refused with the plain words, and it writes
   nothing. ONE PATCH with the values moves the record and saves the values.
   A refused value moves nothing: never a half state.
5. A lead status needs its fields the same way.
6. Off the flag, each answer is the answer of before, and a stored rule of a
   lead status or of a company field stops acting.
7. A retired field is no rule.
8. An import (6a) is not stopped by the rule: it starts a new lead in the
   stage of the file, and it never moves the stage of a known lead.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit.test_crm_imports_r8 import _import, _leads, ns  # noqa: F401
from tests.unit.test_crm_product_r8 import _admin, _call, _member, _scalar
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"
_WIPE = ("crm_status_changes", "crm_activities", "crm_deals", "crm_leads",
         "crm_change_log", "crm_deal_statuses", "crm_lead_statuses", "crm_field_defs",
         "crm_settings")


@pytest.fixture
def sr(promoted, monkeypatch):
    """Two Native orgs with the CRM and the rules on. Org A made the deal field
    `budget` and the lead field `visit`. Org B made the deal field `po_number`."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_stage_rules_orgs", "*", raising=False)
    orgs = (promoted.org_a, promoted.org_b)

    def wipe(c: Any) -> None:
        for org in orgs:
            for table in _WIPE:
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = "
                               "CAST(:o AS uuid)"), {"o": org})

    with promoted.admin_engine.begin() as c:
        wipe(c)
        for org in orgs:
            o = {"o": org}
            c.execute(text("INSERT INTO crm_settings (organization_id, mode, access) "
                           "VALUES (CAST(:o AS uuid), 'native', 'everyone')"), o)
            c.execute(text("INSERT INTO crm_deal_statuses (organization_id, name, position, "
                           "type, is_default, probability) VALUES "
                           "(CAST(:o AS uuid), 'Open', 0, 'open', true, 10), "
                           "(CAST(:o AS uuid), 'Proposal', 10, 'ongoing', false, 50)"), o)
            c.execute(text("INSERT INTO crm_lead_statuses (organization_id, name, position, "
                           "type, is_default) VALUES (CAST(:o AS uuid), 'New', 0, 'open', true), "
                           "(CAST(:o AS uuid), 'Qualified', 10, 'ongoing', false)"), o)
        c.execute(text("INSERT INTO crm_field_defs (organization_id, entity, key, label, type, "
                       "source) VALUES (CAST(:a AS uuid), 'deal', 'budget', 'Budget', "
                       "'decimal', 'manual'), (CAST(:a AS uuid), 'lead', 'visit', 'Visit', "
                       "'date', 'manual'), (CAST(:b AS uuid), 'deal', 'po_number', 'PO number', "
                       "'text', 'manual')"), {"a": promoted.org_a, "b": promoted.org_b})
    yield promoted
    with promoted.admin_engine.begin() as c:
        wipe(c)


def _id(p: Any, org: str, table: str, name: str) -> str:
    return str(_scalar(p, f"SELECT id FROM {table} WHERE organization_id = CAST(:o AS uuid) "
                          "AND name = :n", o=org, n=name))


def _deal(p: Any, org: str, **over: Any) -> str:
    cols = {"name": "Printer order", "amount": None}
    cols.update(over)
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO crm_deals (organization_id, name, amount, status_id) VALUES "
            "(CAST(:o AS uuid), :n, :a, (SELECT id FROM crm_deal_statuses WHERE "
            "organization_id = CAST(:o AS uuid) AND name = 'Open')) RETURNING id"),
            {"o": org, "n": cols["name"], "a": cols["amount"]}).scalar())


def _lead(p: Any, org: str) -> str:
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO crm_leads (organization_id, lead_name, status_id) VALUES "
            "(CAST(:o AS uuid), 'Asha', (SELECT id FROM crm_lead_statuses WHERE "
            "organization_id = CAST(:o AS uuid) AND name = 'New')) RETURNING id"),
            {"o": org}).scalar())


def _store_rules(p: Any, org: str, table: str, stage: str, *names: str) -> None:
    """Rules as a write of an earlier flag state left them."""
    with p.admin_engine.begin() as c:
        c.execute(text(f"UPDATE {table} SET required_fields = CAST(:f AS text[]) "
                       "WHERE organization_id = CAST(:o AS uuid) AND name = :n"),
                  {"f": list(names), "o": org, "n": stage})


def _row(p: Any, table: str, record_id: str) -> Any:
    with p.admin_engine.connect() as c:
        return c.execute(text(f"SELECT * FROM {table} WHERE id = CAST(:i AS uuid)"),
                         {"i": record_id}).first()


def _moves(p: Any, record_id: str) -> int:
    return int(_scalar(p, "SELECT count(*) FROM crm_status_changes WHERE entity_id = "
                          "CAST(:i AS uuid) AND event = 'move'", i=record_id) or 0)


async def _rules(p: Any, org: str, kind: str, stage: str, names: list[str]) -> Any:
    table = "crm_deal_statuses" if kind == "deal" else "crm_lead_statuses"
    return await _call(p, _admin(org), "PATCH",
                       f"/crm/statuses/{kind}/{_id(p, org, table, stage)}",
                       {"required_fields": names})


# ── 1. The migration ────────────────────────────────────────────────────────


def test_r8_the_migration_runs_again_and_gives_leads_the_column(sr) -> None:
    adds = re.compile(r"ALTER\s+TABLE\s+crm_lead_statuses\s+ADD\s+COLUMN\s+IF\s+NOT\s+"
                      r"EXISTS\s+required_fields\b")
    found = [f for f in _MIGRATIONS.glob("*.sql") if adds.search(f.read_text(encoding="utf-8"))]
    assert len(found) == 1
    sql = found[0].read_text(encoding="utf-8")
    raw = sr.admin_engine.raw_connection()
    try:
        raw.autocommit = True
        with raw.cursor() as cur:
            cur.execute(sql)
            cur.execute(sql)
    finally:
        raw.close()
    with sr.admin_engine.connect() as c:
        col = c.execute(text(
            "SELECT is_nullable, column_default, data_type FROM information_schema.columns "
            "WHERE table_name = 'crm_lead_statuses' AND column_name = 'required_fields'")).first()
        empty = c.execute(text(
            "SELECT count(*) FROM crm_lead_statuses WHERE cardinality(required_fields) <> 0 "
            "AND organization_id IN (CAST(:a AS uuid), CAST(:b AS uuid))"),
            {"a": sr.org_a, "b": sr.org_b}).scalar()
    assert col.is_nullable == "NO" and col.data_type == "ARRAY"
    assert "'{}'" in col.column_default
    assert empty == 0, "each status of before needs nothing"


# ── 2. The mode ─────────────────────────────────────────────────────────────


async def test_r8_the_mode_says_stage_rules_only_on_the_flag(sr, app_engine, monkeypatch) -> None:
    r = await _call(sr, _member(sr.org_a), "GET", "/crm/mode")
    assert r.status_code == 200 and r.json().get("stage_rules") is True
    monkeypatch.setattr(get_settings(), "crm_stage_rules_orgs", "", raising=False)
    r = await _call(sr, _member(sr.org_a), "GET", "/crm/mode")
    assert r.status_code == 200 and "stage_rules" not in r.json()


# ── 3. The admin write: a field of this org only ────────────────────────────


async def test_r8_the_admin_takes_a_field_of_this_org_only(sr, app_engine) -> None:
    ok = await _rules(sr, sr.org_a, "deal", "Proposal", ["amount", "custom.budget"])
    assert ok.status_code == 200, ok.text
    assert ok.json()["required_fields"] == ["amount", "custom.budget"]
    # Org B's field is invisible to org A under RLS, and the other way round.
    other = await _rules(sr, sr.org_a, "deal", "Proposal", ["custom.po_number"])
    assert other.status_code == 422
    assert "custom.po_number is not a field of your deals" in other.text
    theirs = await _rules(sr, sr.org_b, "deal", "Proposal", ["custom.budget"])
    assert theirs.status_code == 422
    # A refused write changed nothing.
    stored = _scalar(sr, "SELECT required_fields FROM crm_deal_statuses WHERE id = "
                         "CAST(:i AS uuid)", i=_id(sr, sr.org_a, "crm_deal_statuses", "Proposal"))
    assert stored == ["amount", "custom.budget"]
    # A member who is no admin writes no rule.
    member = await _call(sr, _member(sr.org_a), "PATCH",
                         f"/crm/statuses/deal/{_id(sr, sr.org_a, 'crm_deal_statuses', 'Proposal')}",
                         {"required_fields": []})
    assert member.status_code == 403


# ── 4. The move ─────────────────────────────────────────────────────────────


async def test_r8_a_move_with_a_missing_value_is_refused_and_writes_nothing(sr, app_engine) -> None:
    assert (await _rules(sr, sr.org_a, "deal", "Proposal", ["amount", "custom.budget"])
            ).status_code == 200
    deal = _deal(sr, sr.org_a)
    proposal = _id(sr, sr.org_a, "crm_deal_statuses", "Proposal")
    r = await _call(sr, _admin(sr.org_a), "PATCH", f"/crm/deals/{deal}", {"status_id": proposal})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "stage_needs_fields"
    assert detail["message"] == (
        "Proposal needs Amount and Budget before a deal can enter it. Fill them in, "
        "then move the deal again.")
    assert [f["key"] for f in detail["fields"]] == ["amount", "custom.budget"]
    row = _row(sr, "crm_deals", deal)
    assert str(row.status_id) == _id(sr, sr.org_a, "crm_deal_statuses", "Open")
    assert _moves(sr, deal) == 0


async def test_r8_one_save_writes_the_values_and_moves(sr, app_engine) -> None:
    assert (await _rules(sr, sr.org_a, "deal", "Proposal", ["amount", "custom.budget"])
            ).status_code == 200
    deal = _deal(sr, sr.org_a)
    proposal = _id(sr, sr.org_a, "crm_deal_statuses", "Proposal")
    r = await _call(sr, _admin(sr.org_a), "PATCH", f"/crm/deals/{deal}",
                    {"status_id": proposal, "amount": 400000, "custom": {"budget": 5000}})
    assert r.status_code == 200, r.text
    row = _row(sr, "crm_deals", deal)
    assert str(row.status_id) == proposal
    assert float(row.amount) == 400000.0
    assert row.custom == {"budget": 5000}
    assert _moves(sr, deal) == 1


async def test_r8_a_refused_value_moves_nothing(sr, app_engine) -> None:
    """Never a half state: the values and the stage are one statement."""
    assert (await _rules(sr, sr.org_a, "deal", "Proposal", ["amount", "custom.budget"])
            ).status_code == 200
    deal = _deal(sr, sr.org_a)
    proposal = _id(sr, sr.org_a, "crm_deal_statuses", "Proposal")
    r = await _call(sr, _admin(sr.org_a), "PATCH", f"/crm/deals/{deal}",
                    {"status_id": proposal, "amount": 10, "custom": {"budget": "lots"}})
    assert r.status_code == 422
    row = _row(sr, "crm_deals", deal)
    assert str(row.status_id) == _id(sr, sr.org_a, "crm_deal_statuses", "Open")
    assert row.amount is None and not row.custom
    assert _moves(sr, deal) == 0


# ── 5. A lead status ────────────────────────────────────────────────────────


async def test_r8_a_lead_status_needs_its_fields(sr, app_engine) -> None:
    ok = await _rules(sr, sr.org_a, "lead", "Qualified", ["email", "custom.visit"])
    assert ok.status_code == 200, ok.text
    listed = await _call(sr, _member(sr.org_a), "GET", "/crm/statuses/lead")
    by_name = {s["name"]: s for s in listed.json()}
    assert by_name["Qualified"]["required_fields"] == ["email", "custom.visit"]
    assert by_name["New"]["required_fields"] == []
    lead = _lead(sr, sr.org_a)
    qualified = _id(sr, sr.org_a, "crm_lead_statuses", "Qualified")
    r = await _call(sr, _admin(sr.org_a), "PATCH", f"/crm/leads/{lead}", {"status_id": qualified})
    assert r.status_code == 422
    assert r.json()["detail"]["message"] == (
        "Qualified needs Email and Visit before a lead can enter it. Fill them in, "
        "then move the lead again.")
    r = await _call(sr, _admin(sr.org_a), "PATCH", f"/crm/leads/{lead}",
                    {"status_id": qualified, "email": "asha@example.com",
                     "custom": {"visit": "2026-12-25"}})
    assert r.status_code == 200, r.text
    row = _row(sr, "crm_leads", lead)
    assert str(row.status_id) == qualified and row.custom == {"visit": "2026-12-25"}


# ── 6. Off the flag ─────────────────────────────────────────────────────────


async def test_r8_off_the_flag_each_answer_is_of_before(sr, app_engine, monkeypatch) -> None:
    _store_rules(sr, sr.org_a, "crm_deal_statuses", "Proposal", "custom.budget")
    _store_rules(sr, sr.org_a, "crm_lead_statuses", "Qualified", "email")
    monkeypatch.setattr(get_settings(), "crm_stage_rules_orgs", "", raising=False)
    refused = await _rules(sr, sr.org_a, "lead", "New", ["email"])
    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        "Lead statuses have no required_fields — that column is deal-only.")
    custom = await _rules(sr, sr.org_a, "deal", "Open", ["custom.budget"])
    assert custom.status_code == 422 and "cannot be required on a stage" in custom.text
    # A stored rule of a company field, or of a lead status, stops acting.
    deal = _deal(sr, sr.org_a)
    r = await _call(sr, _admin(sr.org_a), "PATCH", f"/crm/deals/{deal}",
                    {"status_id": _id(sr, sr.org_a, "crm_deal_statuses", "Proposal")})
    assert r.status_code == 200, r.text
    lead = _lead(sr, sr.org_a)
    r = await _call(sr, _admin(sr.org_a), "PATCH", f"/crm/leads/{lead}",
                    {"status_id": _id(sr, sr.org_a, "crm_lead_statuses", "Qualified")})
    assert r.status_code == 200, r.text
    # A plain column keeps the rule and the sentence of before.
    _store_rules(sr, sr.org_a, "crm_deal_statuses", "Open", "amount")
    other = _deal(sr, sr.org_a, name="Second")
    with sr.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_deals SET status_id = CAST(:s AS uuid) WHERE id = "
                       "CAST(:i AS uuid)"),
                  {"s": _id(sr, sr.org_a, "crm_deal_statuses", "Proposal"), "i": other})
    r = await _call(sr, _admin(sr.org_a), "PATCH", f"/crm/deals/{other}",
                    {"status_id": _id(sr, sr.org_a, "crm_deal_statuses", "Open")})
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "'Open' requires ['amount'] before a deal can enter it. Send the missing "
        "field(s) in the same request.")


# ── 7. A retired field ──────────────────────────────────────────────────────


async def test_r8_a_retired_field_is_no_rule(sr, app_engine) -> None:
    assert (await _rules(sr, sr.org_a, "deal", "Proposal", ["custom.budget"])).status_code == 200
    with sr.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_field_defs SET retired_at = now() WHERE organization_id = "
                       "CAST(:o AS uuid) AND key = 'budget'"), {"o": sr.org_a})
    deal = _deal(sr, sr.org_a)
    r = await _call(sr, _admin(sr.org_a), "PATCH", f"/crm/deals/{deal}",
                    {"status_id": _id(sr, sr.org_a, "crm_deal_statuses", "Proposal")})
    assert r.status_code == 200, r.text


# ── 8. An import is not stopped ─────────────────────────────────────────────


async def test_r8_an_import_is_not_stopped_by_the_rule(ns, app_engine, monkeypatch) -> None:
    """D-CRM-13 and `gateway/AGENTS.md`: the import create path stays ungated.
    ⚠️ So a new lead of a file starts in the status that the file names, with
    no email. The import of a known lead keeps its stage. Both facts are
    reported to the owner as a question (task 6150)."""
    monkeypatch.setattr(get_settings(), "crm_stage_rules_orgs", "*", raising=False)
    with ns.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_lead_statuses SET required_fields = "
                       "ARRAY['email', 'custom.visit'] WHERE organization_id = "
                       "CAST(:o AS uuid) AND name = 'Talking'"), {"o": ns.org_a})
    done = await _import(ns, ns.org_a, "Name,Phone,Status\nCara Das,+91 98765 43210,Talking\n")
    assert done["counts"]["made"] == 1
    cara = next(x for x in _leads(ns, ns.org_a) if x.lead_name == "Cara Das")
    assert cara.email is None
    assert _scalar(ns, "SELECT name FROM crm_lead_statuses WHERE id = :i",
                   i=cara.status_id) == "Talking"
