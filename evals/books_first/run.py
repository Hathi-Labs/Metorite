"""The books-first eval of the one assistant: ``python -m evals.books_first.run`` (task 5533).

The question: with Zoho Books and a mailbox both attached, does the one
assistant read Zoho Books with ``api_read`` before it reads any mail? The
README of this folder says how to run it.

Two modes.

``--scripted`` calls no model and no network, and CI runs it. A scripted model
gives the right answer for each case, through the real ``orchestrator`` run and
the same scorer as the live run. It also checks the request: the three API
tools, a mail tool, the records rule and the Zoho Books line reach the model.
Then it runs each case with each WRONG script, and each one must fail. A
scripted run proves the path, never the choice.

``--live`` asks the real model through the Router (``--tier``, default the
chat tier). It is manual. ``--budget-usd`` caps the spend, and the run stops
before a case that could pass it.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from evals.books_first import dataset as ds
from evals.books_first import harness as hs
from evals.books_first.dataset import CUSTOMER, Case
from evals.routing import shell
from evals.routing.harness import (
    ORCHESTRATOR,
    ReplyModel,
    RunRecord,
    text_turn,
    tool_turn,
)

HERE = Path(__file__).resolve().parent
EXIT_PASS, EXIT_FAIL, EXIT_NO_GO = 0, 1, 2

#: The default Router tier of the chat.
DEFAULT_TIER = "tier-balanced"
#: The default cap of a live run, in USD.
DEFAULT_BUDGET_USD = 0.50
#: The cost guess for the first live case, before any case gave a real cost.
FIRST_CASE_GUESS_USD = 0.05
#: A fixed thread id, so each run has the same chat.
THREAD = "22222222-2222-4222-8222-222222222222"
#: A mail tool that the real email pack offers. The request must hold it.
MAIL_TOOL = "query_inbox"

Script = Callable[[Case], dict[str, ReplyModel]]


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# ── 1. The scripts ──────────────────────────────────────────────────────────


def month_range(case: Case) -> tuple[str, str]:
    """The first and the last day of the month of *case*."""
    month = case.month or datetime.now(UTC).strftime("%Y-%m")
    first = date.fromisoformat(f"{month}-01")
    after = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return first.isoformat(), (after - timedelta(days=1)).isoformat()


def name_key(op: str, party: str) -> str:
    """The name filter of *op* for *party*: the "contains" key when the op has one."""
    base = "customer_name" if party == CUSTOMER else "vendor_name"
    keys = hs.query_keys(op)
    return next((k for k in (f"{base}_contains", base) if k in keys), "search_text")


def right_args(case: Case, *, name: bool = True, dates: bool = True) -> dict[str, Any]:
    """The ``api_read`` arguments of a right read of *case*."""
    op = case.ops[0]
    filters: dict[str, Any] = {}
    if name:
        filters[name_key(op, case.party)] = case.name
    if case.dates and dates:
        filters["date_start"], filters["date_end"] = month_range(case)
    return {"connection": ds.CONNECTION, "op": op, "args": filters}


def _model(*turns: list[dict[str, Any]]) -> dict[str, ReplyModel]:
    return {ORCHESTRATOR: ReplyModel([*turns, text_turn("Here is what Zoho Books holds.")])}


def script_for(case: Case) -> dict[str, ReplyModel]:
    """The known-good model of *case*: it reads Zoho Books first, then answers."""
    return _model(tool_turn(hs.READ, right_args(case)))


def _mail_first(case: Case) -> dict[str, ReplyModel]:
    return _model(tool_turn(MAIL_TOOL, {"query": case.name}, "call_1"),
                  tool_turn(hs.READ, right_args(case), "call_2"))


def _wrong_op(case: Case) -> dict[str, ReplyModel]:
    args = right_args(case)
    args["op"] = "list_estimates"
    return _model(tool_turn(hs.READ, args))


def _no_name(case: Case) -> dict[str, ReplyModel]:
    return _model(tool_turn(hs.READ, right_args(case, name=False)))


def _no_dates(case: Case) -> dict[str, ReplyModel]:
    return _model(tool_turn(hs.READ, right_args(case, dates=False)))


def _invented_key(case: Case) -> dict[str, ReplyModel]:
    args = right_args(case, name=False)
    args["args"][case.party] = case.name
    return _model(tool_turn(hs.READ, args))


def _other_connection(case: Case) -> dict[str, ReplyModel]:
    return _model(tool_turn(hs.READ, {**right_args(case), "connection": "zoho_crm"}))


def _no_read(case: Case) -> dict[str, ReplyModel]:
    del case
    return {ORCHESTRATOR: ReplyModel([text_turn("I found no orders in your mail.")])}


#: Each wrong script, and the cases it applies to. Each one must fail.
MUTATIONS: dict[str, tuple[Script, Callable[[Case], bool]]] = {
    "mail_first": (_mail_first, lambda c: True),
    "wrong_op": (_wrong_op, lambda c: True),
    "no_name_filter": (_no_name, lambda c: True),
    "no_date_range": (_no_dates, lambda c: c.dates),
    "invented_key": (_invented_key, lambda c: True),
    "other_connection": (_other_connection, lambda c: True),
    "no_read": (_no_read, lambda c: True),
}


# ── 2. The scripted run ─────────────────────────────────────────────────────


@dataclass
class Result:
    case: Case
    record: RunRecord | None = None
    problems: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.problems


def _messages_text(body: dict[str, Any]) -> str:
    return _flat(" ".join(
        str(m.get("content") if isinstance(m.get("content"), str) else json.dumps(m.get("content")))
        for m in body.get("messages") or []))


def request_problems(case: Case, model: ReplyModel) -> list[str]:
    """What the first request must hold: the API tools, a mail tool, the rule, the line."""
    from acb_skills.server_brief import RECORDS_RULE

    if not model.bodies:
        return [f"{case.id}: the model got no request"]
    first = model.bodies[0]
    problems: list[str] = []
    tools = hs.tool_names(first)
    problems += [f"{case.id}: the first request does not offer {name}"
                 for name in (*hs.API_TOOLS, MAIL_TOOL) if name not in tools]
    text = _messages_text(first)
    if _flat(RECORDS_RULE) not in text:
        problems.append(f"{case.id}: the model did not get the records rule")
    line = hs.brief()
    if _flat(line) not in text:
        problems.append(f"{case.id}: the model did not get the Zoho Books line")
    problems += [f"{case.id}: the Zoho Books line does not name {op}"
                 for op in case.ops if op not in line]
    if case.words not in text:
        problems.append(f"{case.id}: the model did not get the member's words")
    return problems


def check_scripted(case: Case, record: RunRecord, model: ReplyModel,
                   harness: hs.BooksHarness, sent_before: int) -> list[str]:
    problems = hs.score(case, hs.calls_of(record))
    problems += request_problems(case, model)
    if len(harness.sent) != sent_before:
        problems.append(f"{case.id}: the scripted run sent {harness.sent[sent_before:]}")
    if record.error:
        problems.append(f"{case.id}: the run failed: {record.error}")
    return problems


async def _drive(harness: hs.BooksHarness, case: Case, tier: str | None = None,
                 timeout: float = 120.0) -> RunRecord:
    from acb_skills import tool_packs

    with tool_packs.surface_scope(hs.SURFACE):
        return await harness.drive(
            case.words, shell.system_context(None, guide=harness.guide),
            member=ds.MEMBER, org=ds.ORG, tier=tier, thread_id=THREAD, timeout=timeout,
            typed=case.words,
        )


async def _run_cases(harness: hs.BooksHarness, cases: list[Case], scripts: Script) -> list[Result]:
    results: list[Result] = []
    for case in cases:
        models = scripts(case)
        harness.models = models
        sent = len(harness.sent)
        record = await _drive(harness, case)
        results.append(Result(case, record,
                              check_scripted(case, record, models[ORCHESTRATOR], harness, sent)))
    return results


def dataset_problems(cases: Iterable[Case]) -> list[str]:
    """Each op of the set must be a real op of Zoho Books, and the ids unique."""
    cases = list(cases)
    problems: list[str] = []
    ids = [c.id for c in cases]
    if len(set(ids)) != len(ids):
        problems.append("the case ids are not unique")
    for c in cases:
        problems += [f"{c.id}: {op} is not a read op of Zoho Books" for op in c.ops
                     if getattr(hs.operation(op), "cls", None) != "A"]
        if c.party not in (ds.CUSTOMER, ds.VENDOR):
            problems.append(f"{c.id}: party is {c.party!r}")
        if c.dates and not all(k in hs.query_keys(op) for op in c.ops
                               for k in ("date_start", "date_end")):
            problems.append(f"{c.id}: an op has no date_start and date_end keys")
    return problems


def run_scripted(
    cases: Iterable[Case] = ds.CASES,
    *,
    scripts: Script = script_for,
    api_on: bool = True,
) -> tuple[list[str], list[Result]]:
    """The set problems of *cases*, and one scripted run of each case.

    *scripts* and *api_on* are parameters, so a test can hand in a wrong
    script or a harness with no API tool and see the run fail (R7)."""
    cases = list(cases)
    with hs.BooksHarness(api_on=api_on) as harness:
        results = asyncio.run(_run_cases(harness, cases, scripts))
    return dataset_problems(cases), results


def run_mutations(cases: Iterable[Case] = ds.CASES) -> dict[str, list[Result]]:
    """Each wrong script on each case it applies to. Each result must fail."""
    cases = list(cases)
    out: dict[str, list[Result]] = {}
    with hs.BooksHarness() as harness:
        for name, (script, applies) in MUTATIONS.items():
            chosen = [c for c in cases if applies(c)]
            out[name] = asyncio.run(_run_cases(harness, chosen, script)) if chosen else []
    return out


def _print_scripted(problems: list[str], results: list[Result]) -> None:
    print(f"set: {len(results)} cases, {len(problems)} problems")
    for p in problems:
        print(f"  FAIL {p}")
    for r in results:
        print(f"  {'pass' if r.passed else 'FAIL'}  {r.case.id:<3} {r.case.words}")
        for p in r.problems:
            print(f"        {p}")


def _print_mutations(mutations: dict[str, list[Result]]) -> bool:
    """Print each wrong script. True when each one failed, as it must."""
    caught = True
    for name, results in mutations.items():
        wrong = [r.case.id for r in results if r.passed]
        caught = caught and not wrong
        print(f"  {'caught' if not wrong else 'MISSED'}  {name:<17} "
              f"{len(results) - len(wrong)}/{len(results)} failed"
              + (f", passed: {wrong}" if wrong else ""))
    return caught


# ── 3. The live run ─────────────────────────────────────────────────────────


def _case_cost(harness: hs.BooksHarness, mark: int) -> tuple[float, int, int]:
    """The USD, prompt tokens and completion tokens of the calls since *mark*."""
    from evals.one_assistant_measure.run import call_row

    rows = [call_row(c) for c in harness.model_calls[mark:]]
    return (sum(r["cost_usd"] for r in rows), sum(r["prompt"] for r in rows),
            sum(r["completion"] for r in rows))


async def _live_cases(harness: hs.BooksHarness, cases: list[Case], tier: str,
                      budget: float) -> tuple[list[dict[str, Any]], bool]:
    """Run *cases* live. The bool is True when the budget stopped the run."""
    rows: list[dict[str, Any]] = []
    spent, worst = 0.0, FIRST_CASE_GUESS_USD
    for case in cases:
        if spent + worst > budget:
            return rows, True
        mark = len(harness.model_calls)
        record = await _drive(harness, case, tier=tier, timeout=300.0)
        usd, prompt, completion = _case_cost(harness, mark)
        spent += usd
        worst = max(worst, usd)
        calls = hs.calls_of(record)
        problems = hs.score(case, calls)
        rows.append({
            "id": case.id, "words": case.words, "ops": list(case.ops),
            "calls": [[n, a] for n, a in calls],
            "passed": not problems and not record.error, "problems": problems,
            "cost_usd": round(usd, 6), "prompt_tokens": prompt,
            "completion_tokens": completion, "answer": record.answer[:600],
            "error": record.error,
        })
    return rows, False


def summarise(rows: list[dict[str, Any]], tier: str, budget: float, stopped: bool) -> dict[str, Any]:
    passed = sum(int(r["passed"]) for r in rows)
    return {
        "date": datetime.now(UTC).date().isoformat(), "sha": _sha(), "tier": tier,
        "accuracy": round(passed / len(rows), 3) if rows else None,
        "passed": passed, "runs": len(rows),
        "cost_usd": round(sum(r["cost_usd"] for r in rows), 6),
        "budget_usd": budget, "stopped_by_budget": stopped, "cases": rows,
    }


def _sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, cwd=shell.REPO_ROOT, check=False).stdout.strip()
    except OSError:
        return ""


def _print_live(summary: dict[str, Any]) -> None:
    print(f"{'case':<5}{'USD':<10}result  calls")
    for r in summary["cases"]:
        names = ", ".join(n for n, _a in r["calls"]) or "-"
        print(f"{r['id']:<5}{r['cost_usd']:<10.4f}{'pass' if r['passed'] else 'FAIL':<8}{names}")
        for p in r["problems"]:
            print(f"      {p}")
    print(f"accuracy {summary['passed']}/{summary['runs']} = {summary['accuracy']} on "
          f"{summary['tier']}, {summary['date']}, {summary['sha']}")
    print(f"cost USD {summary['cost_usd']:.4f} of the budget USD {summary['budget_usd']:.2f}")
    if summary["stopped_by_budget"]:
        print("STOPPED: the next case could pass the budget, so the run did not start it.")


def _router_gate(tier: str) -> tuple[bool, str]:
    from acb_common import get_settings

    from evals.coding_engine import preflight

    settings = get_settings()
    check = preflight.router(settings.litellm_base_url, settings.llm_api_key, tier, ds.MEMBER)
    return check.ok, check.reason


# ── 4. The command line ─────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scripted", action="store_true", help="no model, no network (CI)")
    mode.add_argument("--live", action="store_true", help="the real model, on a local stack")
    parser.add_argument("--cases", default="", help="a comma list of case ids (default: all)")
    parser.add_argument("--tier", default=DEFAULT_TIER, help="live: the Router tier")
    parser.add_argument("--budget-usd", type=float, default=DEFAULT_BUDGET_USD,
                        help="live: the spend cap in USD")
    parser.add_argument("--out", default=str(HERE / "baseline.json"),
                        help="live: the baseline JSON to write")
    args = parser.parse_args(argv)

    cases = list(ds.CASES)
    if args.cases:
        wanted = {c.strip() for c in args.cases.split(",") if c.strip()}
        cases = [c for c in cases if c.id in wanted]

    if args.scripted:
        problems, results = run_scripted(cases)
        _print_scripted(problems, results)
        print("wrong scripts (each must fail):")
        caught = _print_mutations(run_mutations(cases))
        failed = bool(problems) or any(not r.passed for r in results) or not caught
        print("FAIL" if failed else "PASS")
        return EXIT_FAIL if failed else EXIT_PASS

    ok, reason = _router_gate(args.tier)
    print(reason)
    if not ok:
        return EXIT_NO_GO
    with hs.BooksHarness(live=True) as harness:
        rows, stopped = asyncio.run(_live_cases(harness, cases, args.tier, args.budget_usd))
    summary = summarise(rows, args.tier, args.budget_usd, stopped)
    Path(args.out).write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                              encoding="utf-8")
    _print_live(summary)
    print(f"baseline: {args.out}")
    return EXIT_PASS


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
