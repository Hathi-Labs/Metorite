"""R8 (P-3g, task 3957): the record tools of the CRM agent, on the real
``/crm`` router and a real database.

Five tools of ``apps/agents/agent-crm/agents.py``, each through the tool
transport, as the member, on the app role, with two organizations:

1. ``crm_delete_record``: the card counts the activities and the contact links
   that go, and says that the Zoho twin stays in Zoho. The delete takes the
   deal, its activities and its links. Each contact stays. The route keeps a
   tombstone, which no engine sends now. The deal of org B stays.
2. ``crm_update_module_record`` and ``crm_module_timeline``: the card shows the
   label and the old value, and the row holds the new value under its key. The
   record of org B stays. The timeline reads the activity of the record.
3. ``crm_add_deal_contact`` and ``crm_remove_deal_contact``: the first contact
   of a deal is its primary one, a second one is not, and a removal leaves the
   contact record.

Mutation: build a card from the arguments of the model, or send another id or
key -> the card and the rows differ -> red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._crm_agent_fakes import approve, load_agent_module
from tests.unit.test_crm_answer_first_r8 import _through_the_crm, member
from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    _user,
    call,
    defs,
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

pytestmark = _DB_GATE

_M = load_agent_module("crm_assistant_record_tools_r8")

TOKEN = "t3957-test-internal-token-0123456789abcdef"


@pytest.fixture
def rec(q_env):
    """Both orgs in Native mode with the module Products, a deal stage, and
    clean tombstones and activities after."""
    p = q_env
    for org in (p.org_a, p.org_b):
        mirror(p, org, [module_row("Products", singular="Product")], mode="native")
        with p.admin_engine.begin() as c:
            c.execute(text("INSERT INTO crm_deal_statuses (organization_id, name, position, "
                           "type, is_default) VALUES (CAST(:o AS uuid), 'P3g New', 1, 'open', "
                           "true)"), {"o": org})
            c.execute(text("INSERT INTO crm_lead_statuses (organization_id, name, position, "
                           "type, is_default) VALUES (CAST(:o AS uuid), 'P3g Open', 1, 'open', "
                           "true)"), {"o": org})
    yield p
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            for table in ("crm_zoho_tombstones", "crm_activities", "crm_deal_contacts"):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": org})


async def _as_tool(p: Any, user: Any, monkeypatch: Any, fn: Any) -> Any:
    async def run() -> Any:
        monkeypatch.setattr(_M, "_current_user_email", lambda: user.email)
        monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", TOKEN)
        return await fn()

    return await _through_the_crm(p, user, monkeypatch, run)


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.begin() as c:
        return list(c.execute(text(sql), params))


async def _made(p: Any, user: Any, path: str, body: dict) -> str:
    got = await call(p, user, "POST", path, body)
    assert got.status_code in (200, 201), got.text
    return str(got.json()["id"] if "id" in got.json() else got.json()["contact"]["id"])


async def _deal_with_people(p: Any, user: Any, org: str) -> tuple[str, list[str]]:
    deal = await _made(p, user, "/crm/deals", {"name": "P3g Pumps AMC"})
    people = [await _made(p, user, "/crm/contacts", {"first_name": name, "last_name": "R8"})
              for name in ("Priya", "Ravi")]
    for i, person in enumerate(people):
        got = await call(p, user, "POST", f"/crm/deals/{deal}/contacts",
                         {"contact_id": person, "is_primary": i == 0})
        assert got.status_code == 201, got.text
    for subject in ("Site visit", "Send quote"):
        got = await call(p, user, "POST", f"/crm/deals/{deal}/activities",
                         {"type": "note", "subject": subject})
        assert got.status_code in (200, 201), got.text
    return deal, people


async def test_a_record_delete_takes_its_activities_and_links_and_keeps_a_tombstone(
    rec, app_engine, monkeypatch,
) -> None:
    p = rec
    m1 = member(p.org_a, 1)
    deal, people = await _deal_with_people(p, m1, p.org_a)
    other, _ = await _deal_with_people(p, member(p.org_b, 1), p.org_b)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_deals SET zoho_id = 'P3G-ZOHO-1' WHERE id = CAST(:d AS uuid)"),
                  {"d": deal})
    cards = approve(monkeypatch)

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_delete_record("deals", deal))

    assert len(cards) == 1, out
    context = cards[0]["context"]
    assert cards[0]["title"] == "Delete the deal «P3g Pumps AMC» for good?"
    assert "notes: 2 activities logged on it go too" in context
    assert "links: 2 contact links of the deal go. Each contact stays." in context
    assert "This record has a twin in Zoho." in context
    assert "So the record stays in Zoho." in context
    assert "2 activities and 2 deal contact links" in out
    assert "The record stays in Zoho: no sync sends a delete to Zoho now." in out
    assert _q(p, "SELECT id FROM crm_deals WHERE id = CAST(:d AS uuid)", d=deal) == []
    assert _q(p, "SELECT id FROM crm_activities WHERE deal_id = CAST(:d AS uuid)", d=deal) == []
    assert _q(p, "SELECT 1 FROM crm_deal_contacts WHERE deal_id = CAST(:d AS uuid)", d=deal) == []
    assert len(_q(p, "SELECT id FROM crm_contacts WHERE id = ANY(CAST(:ids AS uuid[]))",
                  ids=people)) == 2
    stones = _q(p, "SELECT organization_id::text AS org, zoho_id, module FROM "
                   "crm_zoho_tombstones WHERE zoho_id = 'P3G-ZOHO-1'")
    assert [(s.org, s.module) for s in stones] == [(p.org_a, "Deals")]
    # Org B keeps its deal, its notes and its links.
    assert len(_q(p, "SELECT id FROM crm_activities WHERE deal_id = CAST(:d AS uuid)",
                  d=other)) == 2


async def test_a_module_record_edit_and_its_timeline(rec, app_engine, monkeypatch) -> None:
    p = rec
    for org in (p.org_a, p.org_b):
        records(p, org, "Products", [{"Name": "Pump P-200", "Region": "South"}])
        defs(p, org, "Products", [("Region", "text", None)])
    mine = _q(p, "SELECT id::text AS id FROM crm_module_records WHERE organization_id = "
                 "CAST(:o AS uuid)", o=p.org_a)[0].id
    with p.admin_engine.begin() as c:
        c.execute(text("INSERT INTO crm_activities (organization_id, type, subject, created_by, "
                       "module_record_id) VALUES (CAST(:o AS uuid), 'note', 'Asked for a "
                       "discount', 'r8@test', CAST(:r AS uuid))"), {"o": p.org_a, "r": mine})
    m1 = member(p.org_a, 1)
    cards = approve(monkeypatch)

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_update_module_record(
        "Products", mine, fields={"region": "North"}))

    assert len(cards) == 1, out
    assert "field Region: «South» → «North»" in cards[0]["context"]
    rows = _q(p, "SELECT organization_id::text AS org, fields FROM crm_module_records "
                 "WHERE module = 'Products' ORDER BY organization_id = CAST(:o AS uuid) DESC",
              o=p.org_a)
    values = [json.loads(r.fields) if isinstance(r.fields, str) else dict(r.fields)
              for r in rows]
    assert [v["Region"] for v in values] == ["North", "South"], values
    read = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_module_timeline("Products", mine))
    assert "note: «Asked for a discount»" in read, read


async def test_a_deal_contact_add_and_removal(rec, app_engine, monkeypatch) -> None:
    p = rec
    m1 = member(p.org_a, 1)
    deal = await _made(p, m1, "/crm/deals", {"name": "P3g Valves"})
    asha, ravi = [await _made(p, m1, "/crm/contacts", {"first_name": n, "last_name": "R8"})
                  for n in ("Asha", "Ravi")]
    cards = approve(monkeypatch)

    await _as_tool(p, m1, monkeypatch, lambda: _M.crm_add_deal_contact(deal, asha))
    await _as_tool(p, m1, monkeypatch, lambda: _M.crm_add_deal_contact(deal, ravi))

    assert "field Primary contact: (none) → «Asha R8»" in cards[0]["context"]
    assert "field Primary contact: no" in cards[1]["context"]
    links = _q(p, "SELECT contact_id::text AS c, is_primary FROM crm_deal_contacts WHERE "
                  "deal_id = CAST(:d AS uuid) ORDER BY is_primary DESC", d=deal)
    assert [(r.c, r.is_primary) for r in links] == [(asha, True), (ravi, False)]

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_remove_deal_contact(deal, asha))

    assert "The deal then has no primary contact." in cards[2]["context"], out
    links = _q(p, "SELECT contact_id::text AS c FROM crm_deal_contacts WHERE "
                  "deal_id = CAST(:d AS uuid)", d=deal)
    assert [r.c for r in links] == [ravi]
    assert _q(p, "SELECT id FROM crm_contacts WHERE id = CAST(:c AS uuid)", c=asha) != []


async def test_a_lead_delete_takes_the_lead_history_from_its_deal(
    rec, app_engine, monkeypatch,
) -> None:
    """The deal timeline shows the notes of its lead (``crm_deals.lead_id``).
    A lead delete takes them, and the deal stays with no lead link."""
    p = rec
    m1 = member(p.org_a, 1)
    lead = await _made(p, m1, "/crm/leads", {"lead_name": "P3g Veena"})
    got = await call(p, m1, "POST", f"/crm/leads/{lead}/activities",
                     {"type": "note", "subject": "P3g first call"})
    assert got.status_code in (200, 201), got.text
    deal = await _made(p, m1, "/crm/deals", {"name": "P3g Veena AMC", "lead_id": lead})

    async def deal_subjects() -> list[str]:
        got = await call(p, m1, "GET", f"/crm/deals/{deal}/timeline")
        assert got.status_code == 200, got.text
        return [(e.get("activity") or {}).get("subject") for e in got.json()["entries"]
                if e.get("origin") == "lead"]

    assert await deal_subjects() == ["P3g first call"]
    cards = approve(monkeypatch)

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_delete_record("leads", lead))

    assert len(cards) == 1, out
    assert "Its timeline no longer shows the activities of this lead." in cards[0]["context"]
    assert await deal_subjects() == []
    [row] = _q(p, "SELECT lead_id FROM crm_deals WHERE id = CAST(:d AS uuid)", d=deal)
    assert row.lead_id is None
