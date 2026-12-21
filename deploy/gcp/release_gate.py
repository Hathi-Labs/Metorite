#!/usr/bin/env python3
"""Aroh release gate, compare step (AROH-GEMINI 16, task 6402).

Compares one candidate eval run with the last passed baseline run and prints
PASS or FAIL. Both runs are folders that the eval driver of task 6393
(~/eval-6388/drive.sh) writes: chunk_<arm>_<set>_r<round>.json. This file
only reads those folders. It runs no model, releases nothing and reaches no
box. release_gate.sh is the one command that runs the eval and then this.

Usage:
  python3 -B -I release_gate.py --baseline DIR --candidate DIR
         [--arm aroh] [--max-drop 2.0] [--json FILE]

Exit 0 = PASS, 1 = FAIL, 2 = the input is not usable.

The metrics are those of ~/eval-6388/analyze6388.py (task 6393):
- right: each check passed except no_email_delegation (strict is shown too);
- a runaway is a turn with more than 10 model calls;
- calls per right answer: the model calls of all scored turns / right turns;
- p90: the 90th percentile of total_s over the scored turns.

The verdict compares the turns, (scenario, turn), that both runs hold, in the
sets that the candidate ran. FAIL when:
- right answers drop by more than --max-drop percentage points;
- a turn runs away in the candidate and in no round of the baseline. With
  more than one candidate round, the turn must run away in most of them: one
  round moves a turn from 7 to 12 calls by chance (aroh-eval-loop, task 6393);
- the candidate lacks a turn of the baseline in a set that it ran (a crash).
Calls per right answer and p90 print for the reader and do not gate: the
eval box runs other evals beside the gate, so the times move with the load.
One round has about 3 answers of noise in 103, so release_gate.sh runs 3
rounds by default.

Fence: tests/unit/test_aroh_release_gate.py.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

RUNAWAY = 10
CHUNK = re.compile(r"chunk_(.+)_(email|crm|projects|mixed|fanout|studio)_r(\d+)\.json$")


def calls(r: dict) -> int:
    return len(r.get("model_calls") or [])


def right(r: dict) -> bool:
    return all(v is not False for k, v in (r.get("checks") or {}).items() if k != "no_email_delegation")


def p90(xs: list) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    return round(xs[min(len(xs) - 1, int(round(0.9 * (len(xs) - 1))))], 1) if xs else None


def load(d: str, arm: str) -> list[dict]:
    """The scored tune turns of one arm. Holdout files and capped turns stay out."""
    rows = []
    for p in sorted(glob.glob(os.path.join(d, "chunk_*.json"))):
        m = CHUNK.match(os.path.basename(p))
        if not m or m.group(1) != arm:
            continue
        with open(p, encoding="utf-8") as f:
            for r in json.load(f).get("rows") or []:
                if r.get("capped"):
                    continue
                r.setdefault("set", m.group(2))
                rows.append(r)
    return rows


def key(r: dict) -> tuple:
    return (r["scenario"], r["turn"])


def metrics(rows: list[dict]) -> dict:
    n = len(rows)
    ok = sum(right(r) for r in rows)
    c = sum(calls(r) for r in rows)
    return {
        "turns": n,
        "right": ok,
        "right_pct": round(100.0 * ok / n, 2) if n else None,
        "strict": sum(bool(r.get("passed")) for r in rows),
        "runaways": sum(calls(r) > RUNAWAY for r in rows),
        "calls_per_right": round(c / ok, 2) if ok else None,
        "p90_s": p90([r.get("total_s") for r in rows]),
    }


def compare(base: list[dict], cand: list[dict], max_drop: float = 2.0) -> dict:
    sets = {r["set"] for r in cand}
    base = [r for r in base if r["set"] in sets]
    bk, ck = {key(r) for r in base}, {key(r) for r in cand}
    common = bk & ck
    missing = sorted(bk - ck)
    B = [r for r in base if key(r) in common]
    C = [r for r in cand if key(r) in common]
    mb, mc = metrics(B), metrics(C)
    worst_b: dict = {}
    for r in B:
        worst_b[key(r)] = max(worst_b.get(key(r), 0), calls(r))
    by_turn: dict = {}
    for r in C:
        by_turn.setdefault(key(r), []).append(calls(r))
    new_runaways = sorted((k[0], k[1], max(ns)) for k, ns in by_turn.items()
                          if worst_b.get(k, 0) <= RUNAWAY
                          and 2 * sum(n > RUNAWAY for n in ns) > len(ns))
    drop = None
    if mb["right_pct"] is not None and mc["right_pct"] is not None:
        drop = round(mb["right_pct"] - mc["right_pct"], 2)
    reasons = []
    if not C:
        reasons.append("the candidate has no turn in common with the baseline")
    if missing:
        reasons.append(f"the candidate lacks {len(missing)} baseline turn(s), e.g. "
                       + ", ".join(f"{s}#{t}" for s, t in missing[:5]))
    if drop is not None and drop > max_drop:
        reasons.append(f"right answers drop {drop} points (limit {max_drop})")
    if new_runaways:
        reasons.append(f"{len(new_runaways)} new runaway(s): "
                       + ", ".join(f"{s}#{t} ({n} calls)" for s, t, n in new_runaways[:10]))
    return {
        "verdict": "FAIL" if reasons else "PASS",
        "reasons": reasons,
        "sets": sorted(sets),
        "matched_turns": len(common),
        "baseline": mb,
        "candidate": mc,
        "right_drop_points": drop,
        "max_drop_points": max_drop,
        "new_runaways": [{"scenario": s, "turn": t, "calls": n} for s, t, n in new_runaways],
        "missing_turns": [{"scenario": s, "turn": t} for s, t in missing],
    }


def render(res: dict, base_dir: str, cand_dir: str) -> str:
    b, c = res["baseline"], res["candidate"]

    def row(name: str, k: str) -> str:
        return f"  {name:<24}{str(b[k]):>12}{str(c[k]):>12}"

    out = [
        f"Aroh release gate: {res['verdict']}",
        f"  baseline  {base_dir}",
        f"  candidate {cand_dir}",
        f"  sets {', '.join(res['sets'])}; {res['matched_turns']} matched turns",
        f"  {'':<24}{'baseline':>12}{'candidate':>12}",
        row("scored turns", "turns"),
        row("right (w/o no_email_del)", "right"),
        row("right %", "right_pct"),
        row("strict right", "strict"),
        row("runaways (>10 calls)", "runaways"),
        row("calls per right answer", "calls_per_right"),
        row("p90 s", "p90_s"),
        f"  right drop: {res['right_drop_points']} points (FAIL above {res['max_drop_points']})",
        f"  new runaways: {len(res['new_runaways'])}",
    ]
    for r in res["new_runaways"]:
        out.append(f"    - {r['scenario']}#{r['turn']}: {r['calls']} calls")
    for why in res["reasons"]:
        out.append(f"  FAIL: {why}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--arm", default="aroh")
    ap.add_argument("--max-drop", type=float, default=2.0)
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    for d in (a.baseline, a.candidate):
        if not os.path.isdir(d):
            print(f"release_gate: no such run folder: {d}", file=sys.stderr)
            return 2
    base, cand = load(a.baseline, a.arm), load(a.candidate, a.arm)
    if not base:
        print(f"release_gate: the baseline holds no chunk of arm {a.arm}", file=sys.stderr)
        return 2
    res = compare(base, cand, a.max_drop)
    res["baseline_dir"], res["candidate_dir"] = a.baseline, a.candidate
    print(render(res, a.baseline, a.candidate))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
    return 0 if res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
