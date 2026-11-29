"""R8 (P-3e, task 3955): the card of each new write names the row that the route
writes, on the real ``/crm`` router and a real database.

Three tools of ``apps/agents/agent-crm/agents.py``, each through the tool
transport, as the member, on the app role:

1. ``crm_undo_dismissal``: the card names the question id and the label of
   its module from the catalogue. The route removes that one dismissal, and
   no other, and the question is open again.
2. ``crm_clear_my_question_pick``: the card names the pick that the route
   holds for the member. The route removes that pick, and the pick of
   another member stays.
3. ``crm_change_setup_answer``: the card names the answer in use and the new
   answer. The approved plan then holds the new answer, and no other part of
   the module changes.

Mutation: build a card from the arguments of the model, or send another id,
pick or part -> the card and the row differ -> red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

from typing import Any

from tests.unit._crm_agent_fakes import approve, load_agent_module
from tests.unit.test_crm_answer_first_r8 import (  # noqa: F401
    QID,
    _through_the_crm,
    af,
    member,
    seed_dewin,
)
from tests.unit.test_crm_questions_answer_r8 import item_of
from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    _user,
    call,
    cursor_state,
    q_env,
    seed_a,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_M = load_agent_module("crm_assistant_question_undo_tools_r8")


async def _as_tool(p: Any, user: Any, monkeypatch: Any, fn: Any) -> Any:
    """*fn()* through the tool transport, as *user*, on the real router."""
    async def run() -> Any:
        monkeypatch.setattr(_M, "_current_user_email", lambda: user.email)
        monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "x")
        return await fn()

    return await _through_the_crm(p, user, monkeypatch, run)


def _dismissed(p: Any, org: str) -> dict:
    return dict((cursor_state(p, org, "zoho:questions") or {}).get("dismissed") or {})


async def test_the_undo_card_names_the_one_dismissal_that_the_route_removes(
    q_env, app_engine, monkeypatch,
) -> None:
    p = q_env
    seed_a(p)
    admin = _user(p.org_a)
    body = (await call(p, admin, "GET", "/crm/questions?limit=200")).json()
    module_ids = [q["id"] for q in body["shown"] if q["id"].startswith(("purpose:", "key:"))]
    assert len(module_ids) >= 2, body
    gone, other = module_ids[0], module_ids[1]
    for qid in (gone, other):
        got = await call(p, admin, "POST", f"/crm/questions/{qid}/dismiss")
        assert got.status_code == 200, got.text
    assert {gone, other} <= set(_dismissed(p, p.org_a))
    labels = {e["module"]: e["label"]
              for e in (await call(p, admin, "GET", "/crm/catalogue")).json()["entries"]}
    module = gone.split(":")[1]
    cards = approve(monkeypatch)

    out = await _as_tool(p, admin, monkeypatch, lambda: _M.crm_undo_dismissal(gone))

    assert len(cards) == 1, out
    assert cards[0]["detail"] == f"«{labels[module]}» · ask again", cards[0]
    assert f"«{labels[module]}»" in cards[0]["context"]
    # The written row: that one dismissal goes, and the other stays.
    left = _dismissed(p, p.org_a)
    assert gone not in left and other in left, left
    again = (await call(p, admin, "GET", "/crm/questions?limit=200")).json()
    assert gone in {q["id"] for q in again["shown"]}
    assert "It is open again." in out, out


async def test_the_clear_card_names_the_pick_that_the_route_removes(
    af, app_engine, monkeypatch,
) -> None:
    p = af
    seed_dewin(p, p.org_a)
    m1, m2 = member(p.org_a, 1), member(p.org_a, 2)
    for who, value in ((m1, "IP"), (m2, "Rent")):
        got = await call(p, who, "POST", f"/crm/questions/{QID}/reply", {"choice": value})
        assert got.status_code == 200 and got.json()["result"] == "proposal", got.text
    mine = (await call(p, m1, "GET", "/crm/questions/mine")).json()["choices"]
    assert [(c["id"], c["value"]) for c in mine] == [(QID, "IP")]
    cards = approve(monkeypatch)

    out = await _as_tool(p, m1, monkeypatch, lambda: _M.crm_clear_my_question_pick(QID))

    assert len(cards) == 1, out
    # The card names the label of the pick that the route held for m1.
    assert f"your pick: «{mine[0]['label']}»" in cards[0]["context"]
    left = cursor_state(p, p.org_a, "zoho:questions")["proposals"][QID]
    assert [(x["member"], x["value"]) for x in left] == [("member2@crm-q33.test", "Rent")]
    assert (await call(p, m1, "GET", "/crm/questions/mine")).json()["choices"] == []
    assert "Cleared your pick" in out


async def test_the_change_card_names_the_answer_that_the_plan_gets(
    af, app_engine, monkeypatch,
) -> None:
    p = af
    seed_dewin(p, p.org_a)
    admin = _user(p.org_a)
    qid = "purpose:Payment_Received"
    body = (await call(p, admin, "GET", "/crm/questions?limit=200&all=1")).json()
    q = next(x for x in body["answered"] if x["id"] == qid)
    assert q["current"] == "payment_in", q
    labels = {o["value"]: o["label"] for o in [*q["choices"], *(q.get("options") or [])]}
    before = item_of(p, p.org_a, "Payment_Received")
    cards = approve(monkeypatch)

    out = await _as_tool(p, admin, monkeypatch,
                         lambda: _M.crm_change_setup_answer(qid, "invoice"))

    assert len(cards) == 1, out
    context = cards[0]["context"]
    assert f"in use now: «{labels['payment_in']}»" in context, context
    assert f"new answer: «{labels['invoice']}»" in context, context
    after = item_of(p, p.org_a, "Payment_Received")
    # The written row is the answer of the card, and no other part moved.
    assert after["purpose"] == "invoice", after
    assert after.get("amount") == before.get("amount")
    assert after["by"]["purpose"] == "admin"
    assert "Changed the answer about" in out, out


async def test_the_change_card_names_the_picks_that_the_route_clears(
    af, app_engine, monkeypatch,
) -> None:
    """F1: ``PUT /crm/catalogue/{module}`` clears each waiting pick on the
    question (``questions.after_admin_write``). The card names the picks that
    the read shows, and after the write those picks are gone."""
    p = af
    seed_dewin(p, p.org_a)
    admin = _user(p.org_a)
    qid = "purpose:Payment_Received"
    m1, m2 = member(p.org_a, 1), member(p.org_a, 2)
    for who, value in ((m1, "invoice"), (m2, "receivable")):
        got = await call(p, who, "POST", f"/crm/questions/{qid}/reply", {"choice": value})
        assert got.status_code == 200 and got.json()["result"] == "proposal", got.text
    body = (await call(p, admin, "GET", "/crm/questions?limit=200&all=1")).json()
    q = next(x for x in body["answered"] if x["id"] == qid)
    shown = [(x["name"], x["label"]) for x in q["proposals"]]
    assert len(shown) == 2, q
    cards = approve(monkeypatch)

    out = await _as_tool(p, admin, monkeypatch,
                         lambda: _M.crm_change_setup_answer(qid, "invoice"))

    assert len(cards) == 1, out
    context = cards[0]["context"]
    assert "picks that go: " in context and "cannot show" in context, context
    for name, label in shown:
        assert f"«{name}» («{label}»)" in context, context
    # The written row: each pick on the card is gone, and the answer is in use.
    left = (cursor_state(p, p.org_a, "zoho:questions") or {}).get("proposals") or {}
    assert qid not in left, left
    assert item_of(p, p.org_a, "Payment_Received")["purpose"] == "invoice"


async def test_a_key_part_of_a_core_record_is_refused_and_writes_nothing(
    q_env, app_engine, monkeypatch,
) -> None:
    """F5: ``aggregate.py`` sums the fixed column of a core record, so a
    catalogue change of ``key:Deals:amount`` moves no total. The tool refuses
    it before any card, and the plan gets no version."""
    from tests.unit.test_crm_questions_answer_r8 import versions

    p = q_env
    seed_a(p)
    admin = _user(p.org_a)
    body = (await call(p, admin, "GET", "/crm/questions?limit=200&all=1")).json()
    assert "key:Deals:amount" in {x["id"] for x in body["answered"]}, body["answered"]
    before = versions(p, p.org_a)
    cards = approve(monkeypatch)
    for choice in ("none", "Amount"):
        out = await _as_tool(p, admin, monkeypatch,
                             lambda c=choice: _M.crm_change_setup_answer("key:Deals:amount", c))
        assert out == _M._NO_CORE.format(label="«Deals»"), out
    assert cards == []
    assert versions(p, p.org_a) == before


async def _invoice_total(p: Any, admin: Any) -> Any:
    got = await call(p, admin, "GET", "/crm/aggregate?entity=module:Invoices&measure=sum_amount")
    assert got.status_code == 200, got.text
    return got.json()


async def test_a_change_of_a_module_amount_moves_its_real_total(
    q_env, app_engine, monkeypatch,
) -> None:
    """The card line "Totals of «Invoices» now use «Billed_Value»" is true: the
    sum of the module moves from the old field to the new one."""
    p = q_env
    seed_a(p)
    admin = _user(p.org_a)
    body = (await call(p, admin, "GET", "/crm/questions?limit=200&all=1")).json()
    q = next(x for x in body["answered"] if x["id"] == "key:Invoices:amount")
    assert q["current"] == "Net_Value", q
    label = next(o["label"] for o in [*q["choices"], *(q.get("options") or [])]
                 if o["value"] == "Billed_Value")
    before = await _invoice_total(p, admin)
    cards = approve(monkeypatch)

    out = await _as_tool(p, admin, monkeypatch,
                         lambda: _M.crm_change_setup_answer("key:Invoices:amount", "Billed_Value"))

    assert len(cards) == 1, out
    assert f"what changes: Totals of «Invoices» now use «{label}»." in cards[0]["context"]
    after = await _invoice_total(p, admin)
    # Three records hold Billed_Value 4242 and no Net_Value.
    assert (before["field"], before["total"]) == ("Net_Value", None), before
    assert (after["field"], float(after["total"])) == ("Billed_Value", 3 * 4242.0), after
