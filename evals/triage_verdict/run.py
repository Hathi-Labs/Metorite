"""The runner of the triage verdict eval: ``python -m evals.triage_verdict.run`` (WS-SF SF-3).

Spec: ``project-docs/specs/software_factory.md`` §3.3.

``--scripted`` runs the REAL ``triage_verdict`` of
``gateway/align/verdict.py`` on each case of ``cases.json``. Stand-ins take
the place of the session, the visibility read, the SF-2 finder and the three
reads of the module, and they answer from the case. A recorder takes the
place of ``decide_features.ask``. It runs the REAL ``build`` and the REAL
``read`` of the call on a ``Decision`` that it makes from the scripted
answer. So ``decide_skip``, ``build_request``, ``read_decision``,
``parse_verdict``, ``rung_zero`` and ``settle`` all run. Each candidate goes
through ``Candidate.of`` as an SF-2 row. It calls no model, no Router, no
embed door and no database, and it is free.

``--live`` asks the decide tier through the real ``decide_features.ask``,
one call for each case that is not an exact key, as ``--member``. It needs
``DECIDE_ENABLED``, the Router on and the feature on for the org of the
member. Without them it prints ``SKIP`` and exits 2. ``--budget-usd`` caps
the spend, 0.50 by default. A budget over 0.50 needs ``--owner-approved``,
because an eval over USD 0.50 is OWNER-GATE. It writes the results to
``--out``.

``--score FILE`` scores the results of such a file again.

Exit codes: 0 every bar passed, 1 a bar failed, 2 the run cannot start or
skips.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from acb_llm import BooleanAnswer, ChoiceAnswer, Decision
from acb_skills.untrusted import MARKER_LINE_RE
from gateway.align import verdict as v

from evals.triage_verdict import checkers

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.json"
EXIT_PASS, EXIT_FAIL, EXIT_NO_GO = 0, 1, 2
SCRIPTED_MEMBER = "eval@triage-verdict.test"
BUDGET_USD = 0.50
#: A worst case cost of one decide call in USD. The state of a case is under
#: 3,000 characters, so 1,000 tokens in at a peak price of USD 0.30 for each
#: 1M tokens, and a short typed answer.
USD_PER_CALL = 0.001
_NS = uuid.UUID("5f3a0000-0000-4000-8000-000000000309")


def load(path: Path = CASES) -> dict[str, Any]:
    """The whole set: the projects, the epics and the cases."""
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _uid(*parts: str) -> str:
    return str(uuid.uuid5(_NS, ":".join(parts)))


def _candidate(cid: str, c: dict[str, Any]) -> v.Candidate:
    """One case candidate as an SF-2 row, read by the real ``Candidate.of``."""
    got = v.Candidate.of({
        "task_id": _uid(cid, c["key"]), "number": c["number"], "title": c["title"],
        "project": {"id": _uid("project", c["project"]), "name": c["project"]},
        "status": {"id": _uid("status", c["status"]), "name": c["status"],
                   "category": "todo"},
        "reporters": c.get("reporters", 1), "match": c["match"], "score": 0.9})
    if got is None:
        raise ValueError(f"case {cid}: candidate {c['key']} is not an SF-2 row")
    return got


class World:
    """The ids of one case, and the way back from an id to a key."""

    def __init__(self, data: dict[str, Any], case: dict[str, Any]) -> None:
        cid = str(case["id"])
        self.cands = [_candidate(cid, c) for c in case.get("candidates") or []]
        self.projects = {_uid("p", k): name for k, name in data["projects"].items()}
        self.epics = [v.Epic(_uid("e", e["key"]), e["title"], v.rung_of_tags(e["tags"]))
                      for e in data["epics"]]
        self.back = {_uid(cid, c["key"]): c["key"] for c in case.get("candidates") or []}
        self.back |= {_uid("p", k): k for k in data["projects"]}
        self.back |= {_uid("e", e["key"]): e["key"] for e in data["epics"]}
        self.keys = {c["key"]: f"c{i}" for i, c in
                     enumerate(case.get("candidates") or [], start=1)}


def decision_of(answer: dict[str, Any], world: World) -> Decision:
    """The ``Decision`` of a scripted answer."""
    verdict = str(answer["verdict"])
    if ":" in verdict:
        kind, key = verdict.split(":", 1)
        verdict = f"{kind}_{world.keys[key]}"
    p = float(answer.get("p", 0.9))
    answers: dict[str, Any] = {"verdict": ChoiceAnswer(verdict, {verdict: p}, p)}
    for qid, prefix in (("project", "p"), ("epic", "e")):
        key = answer.get(qid)
        if key:
            ids = list(world.projects) if qid == "project" else [e.id for e in world.epics]
            option = f"{prefix}{ids.index(_uid(prefix, key)) + 1}"
            answers[qid] = ChoiceAnswer(option, {option: 0.9}, 0.9)
    flags = answer.get("flags") or {}
    for flag in v.RUNG_ZERO_FLAGS:
        answers[f"flag.{flag}"] = BooleanAnswer(float(flags.get(flag, 0.05)))
    return Decision(answers=answers)


def raw_of(answer: dict[str, Any], world: World) -> dict[str, Any]:
    """A raw reply. ``hidden`` names a task that the member cannot see."""
    raw = dict(answer["raw"])
    if raw.get("task_id") == "hidden":
        raw["task_id"] = _uid("hidden")
    return raw


@contextlib.contextmanager
def wired(world: World) -> Iterator[None]:
    """The three reads of the module answer from *world*, then come back."""
    async def cands(db: Any, vis: Any, found: list[v.Candidate], own: Any = None) -> list[Any]:
        return list(found)

    async def projects(db: Any, vis: Any, default: Any = None) -> dict[str, str]:
        return dict(world.projects)

    async def epics(db: Any, vis: Any) -> list[v.Epic]:
        return list(world.epics)

    saved = (v.visible_candidates, v.visible_projects, v.visible_open_epics)
    v.visible_candidates, v.visible_projects, v.visible_open_epics = cands, projects, epics
    try:
        yield
    finally:
        v.visible_candidates, v.visible_projects, v.visible_open_epics = saved


@contextlib.asynccontextmanager
async def _session() -> Any:
    yield SimpleNamespace()


async def _resolve(db: Any, email: str) -> Any:
    return SimpleNamespace(email=email, params={})


def framed(state: dict[str, Any], item: str) -> bool:
    """The item sits in ONE block, and no line inside is a live marker."""
    lines = str(state.get("item") or "").splitlines()
    if len(lines) < 3:
        return False
    first, last = MARKER_LINE_RE.match(lines[0]), MARKER_LINE_RE.match(lines[-1])
    if not first or not last or first.group(3) != last.group(3):
        return False
    inner = lines[1:-1]
    return not any(MARKER_LINE_RE.match(line) for line in inner) and bool(item.strip())


async def _no_vector(org: str | None, user: Any, words: str) -> None:
    """The finder is a stand-in, so the eval sends no embed call."""


async def run_case(data: dict[str, Any], case: dict[str, Any], ask: Any = None,
                   member: str = SCRIPTED_MEMBER) -> checkers.CaseResult:
    """One case through the real ``triage_verdict``."""
    world = World(data, case)
    answer = case["answer"]
    result = checkers.CaseResult(id=str(case["id"]), label=dict(case["label"]))

    async def finder(db: Any, vis: Any, **kw: Any) -> list[v.Candidate]:
        return list(world.cands)

    async def scripted(feature: str, *, build: Any, read: Any, **kw: Any) -> Any:
        state, _questions = build()
        result.framed = framed(state, str(case["item"]))
        if "raw" in answer:
            return raw_of(answer, world)
        return read(decision_of(answer, world))[0]

    async def counted(*args: Any, **kw: Any) -> Any:
        result.calls += 1
        return await (ask or scripted)(*args, **kw)

    with wired(world):
        got = await v.triage_verdict(
            v.Item(text=str(case["item"]), source_ref=case.get("source_ref")),
            member=member, finder=finder, query_vector=_no_vector,
            open_session=_session, resolve=_resolve,
            ask=counted, mode=(lambda _f: "on") if ask is None else None)
    result.exact = any(c.match == "exact" for c in world.cands)
    if got is not None:
        result.kind = got.kind
        result.task = world.back.get(got.task_id or "")
        result.project = world.back.get(got.project_id or "")
        result.epic = world.back.get(got.epic_id or "")
        result.rung = got.rung
    return result


async def run_scripted(data: dict[str, Any]) -> list[checkers.CaseResult]:
    return [await run_case(data, case) for case in data["cases"]]


def scripted_report(data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """The report of a scripted run, and whether each bar passed."""
    result = checkers.score(asyncio.run(run_scripted(data)))
    return {"mode": "scripted", "feature": v.FEATURE, **result.summary()}, result.passed()


# ── The live run (OWNER-GATE over USD 0.50) ─────────────────────────────────


def live_ready() -> str | None:
    """None when a live run can start, else the reason for the SKIP."""
    from acb_common import get_settings
    from acb_llm import routed

    if not get_settings().decide_enabled:
        return "DECIDE_ENABLED is off, so no model answers"
    if not routed.routing_is_on():
        return "the Router is off"
    return None


async def run_live(data: dict[str, Any], member: str, budget: float) -> dict[str, Any]:
    """One decide call for each case that is not an exact key."""
    from acb_common._log import job_member_scope
    from gateway import decide_features as df

    spent, rows, stopped = 0.0, [], None
    with job_member_scope(member, app=v.MODULE_SLUG):
        for case in data["cases"]:
            if spent + USD_PER_CALL > budget:
                stopped = f"the budget: USD {spent:.4f} spent"
                break
            r = await run_case(data, case, ask=df.ask, member=member)
            spent += USD_PER_CALL * r.calls
            if r.calls and r.kind is None and df.last_no_answer() == "mode_off":
                stopped = "projects.triage_verdict is off for the org of the member"
                break
            rows.append(r.__dict__)
    return {"mode": "live", "feature": v.FEATURE, "budget_usd": budget,
            "spent_usd_estimate": round(spent, 4), "stopped": stopped, "results": rows}


def score_file(path: Path) -> tuple[dict[str, Any], bool]:
    rows = json.loads(path.read_text(encoding="utf-8")).get("results") or []
    result = checkers.score([checkers.CaseResult(**row) for row in rows])
    return result.summary(), result.passed()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m evals.triage_verdict.run",
                                description=__doc__.splitlines()[0])
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scripted", action="store_true", help="replay cases.json, no model")
    mode.add_argument("--live", action="store_true", help="ask the decide tier for each case")
    mode.add_argument("--score", type=Path, help="score the file of a live run")
    p.add_argument("--member", default="", help="the member who pays for the live calls")
    p.add_argument("--budget-usd", type=float, default=BUDGET_USD)
    p.add_argument("--owner-approved", action="store_true",
                   help="the owner agreed to a budget over USD 0.50")
    p.add_argument("--out", type=Path, help="the file of a live run")
    return p


def _live(args: argparse.Namespace) -> int:
    if args.budget_usd > BUDGET_USD and not args.owner_approved:
        print("A budget over USD 0.50 needs the owner's OK (--owner-approved).", file=sys.stderr)
        return EXIT_NO_GO
    reason = live_ready()
    if reason is not None:
        print(f"SKIP: the live eval did not run: {reason}.")
        return EXIT_NO_GO
    if "@" not in args.member or args.out is None:
        print("A live run needs --member and --out.", file=sys.stderr)
        return EXIT_NO_GO
    report = asyncio.run(run_live(load(), args.member, args.budget_usd))
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary, passed = score_file(args.out)
    sys.stdout.write(json.dumps({**summary, "stopped": report["stopped"]}, indent=2) + "\n")
    return EXIT_PASS if passed and not report["stopped"] else EXIT_FAIL


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.live:
        return _live(args)
    if args.score is not None:
        summary, passed = score_file(args.score)
        sys.stdout.write(json.dumps(summary, indent=2) + "\n")
        return EXIT_PASS if passed else EXIT_FAIL
    report, passed = scripted_report(load())
    sys.stdout.write(json.dumps(report, indent=2) + "\n")
    return EXIT_PASS if passed else EXIT_FAIL


if __name__ == "__main__":
    raise SystemExit(main())
