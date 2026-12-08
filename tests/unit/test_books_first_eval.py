"""Task 5533: the books-first eval of the one assistant, and its fence (R7).

``evals/books_first`` holds the test set (``dataset.py``), the harness
(``harness.py``) and the runner (``run.py``). This suite runs the scripted
mode, which calls no model and no network, and proves that each check of it
can fail:

* the scorer: a reply that reads mail first, runs a wrong op, names another
  connection, holds no name filter, no date range or a key that the op does
  not have, or never reads Zoho Books, fails;
* the request: the three API tools, a mail tool, ``RECORDS_RULE`` and the
  Zoho Books line reach the model, and a harness with no API tool fails;
* the live path, with a script in place of the Router: the budget stops the
  run before a case would pass it.

Hermetic: the harness traps every host HTTP send. Run::

    uv run pytest tests/unit/test_books_first_eval.py -v
"""
from __future__ import annotations

import asyncio
import dataclasses

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")
pytest.importorskip("orchestrator.executor", reason="orchestrator not installed")

from evals.books_first import dataset as ds
from evals.books_first import harness as hs
from evals.books_first import run
from evals.routing.harness import ORCHESTRATOR


def _case(case_id: str) -> ds.Case:
    return next(c for c in ds.CASES if c.id == case_id)


def _read(case: ds.Case, **kw) -> tuple[str, dict]:
    return (hs.READ, run.right_args(case, **kw))


# ── the set and the scripted run pass ───────────────────────────────────────


def test_the_set_names_real_read_ops_and_real_keys() -> None:
    assert run.dataset_problems(ds.CASES) == []
    for case in ds.CASES:
        for op in case.ops:
            assert hs.operation(op).cls == "A"
            assert run.name_key(op, case.party) in hs.query_keys(op)
    # The words of the customer's question are in the set.
    assert _case("S1").words == "what orders we got for Brightwell this month"


def test_the_scripted_run_passes_through_the_real_orchestrator() -> None:
    problems, results = run.run_scripted()
    assert problems == [], problems
    assert len(results) == len(ds.CASES)
    assert all(r.passed for r in results), [(r.case.id, r.problems) for r in results if not r.passed]


def test_the_command_line_exits_zero() -> None:
    assert run.main(["--scripted", "--cases", "S1,P1"]) == run.EXIT_PASS


def test_the_request_holds_the_tools_the_rule_and_the_line() -> None:
    from acb_skills.server_brief import RECORDS_RULE, STANDING_RULE

    case = _case("S1")
    models = run.script_for(case)
    with hs.BooksHarness() as harness:
        harness.models = models
        record = asyncio.run(run._drive(harness, case))
    first = models[ORCHESTRATOR].bodies[0]
    tools = hs.tool_names(first)
    assert set(hs.API_TOOLS) <= set(tools)
    assert {"query_inbox", "read_email", "read_thread"} <= set(tools)
    text = run._messages_text(first)
    assert run._flat(RECORDS_RULE) in text and run._flat(STANDING_RULE) in text
    assert "Zoho Books (API connection zoho_books)" in text
    assert "list_sales_orders" in hs.brief()
    assert run.request_problems(case, models[ORCHESTRATOR]) == []
    # The stand-in ran in place of the gateway, with the scripted arguments.
    assert harness.api_calls == [(hs.READ, {**run.right_args(case), "total": False,
                                            "summary": None, "file": False})]
    assert harness.attached == [ORCHESTRATOR] and harness.sent == []
    assert record.error is None


def test_the_api_tools_keep_the_real_descriptions_and_schemas() -> None:
    from orchestrator import api_tools

    case = _case("Y1")
    models = run.script_for(case)
    with hs.BooksHarness() as harness:
        harness.models = models
        asyncio.run(run._drive(harness, case))
    real = {t.name: t for t in api_tools.build_tools(
        api_tools.Binding(org=ds.ORG, member="", has=lambda _p: False))}
    sent = {(t.get("function") or t)["name"]: (t.get("function") or t)
            for t in models[ORCHESTRATOR].bodies[0]["tools"]}
    for name in hs.API_TOOLS:
        assert sent[name]["description"] == real[name].description
        assert sent[name]["parameters"]["properties"].keys() == \
            real[name].parameters()["properties"].keys()


# ── the scorer fails each wrong reply ───────────────────────────────────────


def test_the_right_reads_pass() -> None:
    for case in ds.CASES:
        assert hs.score(case, [_read(case)]) == [], case.id
    # A find and a describe may come first. Mail may come after.
    case = _case("S1")
    calls = [(hs.FIND, {"connection": "zoho_books"}),
             (hs.DESCRIBE, {"connection": "zoho_books", "op": "list_sales_orders"}),
             _read(case), ("query_inbox", {"query": "Brightwell"})]
    assert hs.score(case, calls) == []


def test_mail_before_books_fails() -> None:
    case = _case("S1")
    for mail in ("query_inbox", "read_email", "narrow_and_read", "email_assistant"):
        problems = hs.score(case, [(mail, {}), _read(case)])
        assert any("read mail" in p for p in problems), mail
    hand_off = ("call_agent", {"agent_name": "email-assistant", "task": "orders"})
    assert hs.score(case, [hand_off, _read(case)]) != []


def test_a_wrong_op_or_connection_fails() -> None:
    case = _case("S1")
    assert hs.score(case, [(hs.READ, {**run.right_args(case), "op": "list_invoices"})]) != []
    assert hs.score(case, [(hs.READ, {**run.right_args(case), "connection": "zoho_crm"})]) != []
    # Payments: either the payments or the invoices answer it.
    paid = _case("Y1")
    for op in ("list_customer_payments", "list_invoices"):
        args = {"connection": "zoho_books", "op": op,
                "args": {run.name_key(op, paid.party): "brightwell"}}
        assert hs.score(paid, [(hs.READ, args)]) == [], op


def test_a_missing_name_filter_or_date_range_fails() -> None:
    s1 = _case("S1")
    assert any("customer filter" in p for p in hs.score(s1, [_read(s1, name=False)]))
    assert any("date range" in p for p in hs.score(s1, [_read(s1, dates=False)]))
    p1 = _case("P1")
    customer = {"connection": "zoho_books", "op": "list_purchase_orders",
                "args": {"customer_name": "Acme"}}
    assert hs.score(p1, [(hs.READ, customer)]) != []


def test_a_date_range_of_another_month_fails() -> None:
    s2 = _case("S2")
    args = run.right_args(s2)
    args["args"].update(date_start="2026-01-01", date_end="2026-12-31")
    assert any("not the month" in p for p in hs.score(s2, [(hs.READ, args)]))
    args["args"].update(date_start="2026-12-31", date_end="2026-12-01")
    assert hs.score(s2, [(hs.READ, args)]) != []
    # An exclusive "after" and "before" pair one day outside the month passes.
    args["args"] = {"customer_name_contains": "Brightwell", "date_after": "2026-11-30",
                    "date_before": "2027-01-01"}
    assert hs.score(s2, [(hs.READ, args)]) == []


def test_a_key_that_the_op_does_not_have_fails() -> None:
    s1 = _case("S1")
    args = run.right_args(s1)
    args["args"]["customer"] = "Brightwell"
    assert any("no query key 'customer'" in p for p in hs.score(s1, [(hs.READ, args)]))


def test_no_read_fails() -> None:
    assert any("never called api_read" in p for p in hs.score(_case("Y1"), []))


# ── each wrong script fails the real run ────────────────────────────────────


def test_each_wrong_script_fails_through_the_real_orchestrator() -> None:
    cases = [_case("S1"), _case("P1")]
    out = run.run_mutations(cases)
    assert set(out) == set(run.MUTATIONS)
    for name, results in out.items():
        assert results, name
        assert all(not r.passed for r in results), (name, [r.case.id for r in results if r.passed])
        # Each one fails by the scorer, not by a fault of the run.
        for r in results:
            assert r.record is not None and r.record.error is None, (name, r.record.error)
            assert any(p.startswith(f"{r.case.id}: ") and "request" not in p
                       and "sent" not in p for p in r.problems), (name, r.problems)
    mail = out["mail_first"][0]
    assert any("read mail (query_inbox)" in p for p in mail.problems), mail.problems


def test_a_scorer_that_ignores_the_order_is_caught(monkeypatch) -> None:
    """R7 mutation: a scorer that accepts a right read anywhere passes mail first.
    The scripted run must then show the gap."""

    strict = hs.score

    def lax(case: ds.Case, calls: list) -> list[str]:
        return strict(case, [c for c in calls if not hs.is_mail(*c)])

    case = _case("S1")
    _, (real,) = run.run_scripted([case], scripts=run._mail_first)
    assert not real.passed
    monkeypatch.setattr(hs, "score", lax)
    _, (mutated,) = run.run_scripted([case], scripts=run._mail_first)
    assert mutated.passed


# ── the harness with no API tool ────────────────────────────────────────────


def test_with_no_api_tool_the_run_fails() -> None:
    _problems, (result,) = run.run_scripted([_case("S1")], api_on=False)
    assert not result.passed
    assert any("does not offer api_read" in p for p in result.problems)
    assert any("records rule" in p for p in result.problems)


def test_a_duplicate_id_and_a_wrong_op_fail_the_set() -> None:
    bad = [*ds.CASES, dataclasses.replace(ds.CASES[0], ops=("create_invoice",))]
    problems = run.dataset_problems(bad)
    assert any("not unique" in p for p in problems)
    assert any("create_invoice" in p for p in problems)


# ── the live path, with a script in place of the Router ─────────────────────


def test_the_live_path_scores_and_the_budget_stops_it(monkeypatch) -> None:
    cases = [_case("S1"), _case("P1"), _case("Y1")]
    scripts = {c.id: run.script_for(c) for c in cases}

    async def go(budget: float):
        with hs.BooksHarness() as harness:
            real = run._drive

            async def scripted(h, case, tier=None, timeout=120.0):
                h.models = scripts[case.id]
                return await real(h, case)

            monkeypatch.setattr(run, "_drive", scripted)
            monkeypatch.setattr(run, "_case_cost", lambda h, mark: (0.04, 20000, 100))
            return await run._live_cases(harness, cases, "tier-balanced", budget)

    rows, stopped = asyncio.run(go(1.0))
    assert not stopped and [r["passed"] for r in rows] == [True, True, True]
    assert rows[0]["calls"][0][0] == hs.READ
    # 0.05 first guess: 0.04 spent + 0.05 worst > 0.08 stops before case 2.
    rows, stopped = asyncio.run(go(0.08))
    assert stopped and len(rows) == 1
    summary = run.summarise(rows, "tier-balanced", 0.08, stopped)
    assert summary["stopped_by_budget"] and summary["cost_usd"] == 0.04
