#!/usr/bin/env python3
"""CIV-30b: the verdict of a push batch is its unit batch JOB, not its run.

A push run of deploy.yml on main is red when any job fails. That includes
`mark-green`, which moves the pointer after a green batch. So the run-level
`conclusion` is not the verdict of the suite. This module reads the job.

The rule is the rule of the range step "Name the tested range" in
.github/workflows/unit-batch.yml (SUITE_JOB and SUITE_JOB_BEFORE there):

- Since CIV-4d the suite is the aggregate job. The jobs API names it
  "<caller name> / Unit batch (every shard)".
- A run from before CIV-4d has the single job "<caller name>".

The range step keeps its own copy of the two names, because a slot run
checks out the green tree, which may not hold this file. The fence
tests/unit/test_batch_verdict.py fails when the two copies differ.

FAIL CLOSED. With no suite job, or a suite job with no verdict, the result
is None. A reader must never count None as green.

A CANCELLED AGGREGATE IS RED. A fold cancels the caller before unit-batch.yml
starts, so a fold has no aggregate job. An aggregate that exists and has the
conclusion `cancelled` hit its 15-min timeout, or a person cancelled it while
it ran. Neither is a green batch, and a release reads it as not green too. A
cancelled SUITE_JOB_BEFORE stays None: that name is also the caller's own
entry, which a fold can leave.

    python3 -I scripts/batch_verdict.py [--failed | --gates | --shards] <jobs.json | ->

The input is the jobs JSON of one run: `gh api .../runs/<id>/jobs` or
`gh run view <id> --json jobs`. Both have the key `jobs`. The script prints
`success`, `failure` or `unknown`. With `--failed` it prints the names of
the failed jobs instead, joined by ", " (stop_the_line.sh shows them).
With `--gates` it prints the names of the red GATE jobs, joined by ", ".
Input that does not parse exits 1.

GATE JOBS (task 6303). A gate job is not the suite, so `verdict` never reads
it, and bisect_poll.sh and the metrics stay about the unit tests. Every slot
release needs it green, so a red gate on main ships nothing.
stop_the_line.sh stops the merge line on it. A cancelled gate is red too,
because GitHub gives a job that hits its timeout the conclusion `cancelled`.

A RELEASE (task 6915). The aggregate does not run there, and the job
`release-gate` of deploy.yml does its checks. That job must see each shard by
itself, because a skipped inner job does not change the result of the caller.
`--shards` exits 0 only when the tip job and each of the 8 shards has the
conclusion `success`. Else it prints each other one and exits 1. It does not
read `jobs.<id>.result` of unit-batch.yml: GitHub gives an empty text for it
(actions/runner issues 2495 and 3087).
"""

from __future__ import annotations

import json
import sys

#: The caller job in deploy.yml, and the single suite job before CIV-4d.
SUITE_JOB_BEFORE = "Unit tests (a signal on a push, a gate on a release)"
#: The aggregate job of unit-batch.yml, as the jobs API names it.
SUITE_JOB = SUITE_JOB_BEFORE + " / Unit batch (every shard)"
SUITE_JOBS = (SUITE_JOB, SUITE_JOB_BEFORE)
RED = ("failure", "timed_out")
#: The jobs that a release must see green, as the jobs API names them. The
#: count is ci_unit_guard.ALL_SHARDS. Fence: tests/unit/test_batch_verdict.py.
SHARDS = 8
RELEASE_JOBS = (SUITE_JOB_BEFORE + " / Unit batch (tested commit)",
                *(f"{SUITE_JOB_BEFORE} / Unit batch (shard {n}/{SHARDS})" for n in range(1, SHARDS + 1)))
#: The jobs of deploy.yml that gate every release, beside the suite. The
#: jobs API names them by their `name`. Fence: tests/unit/test_batch_verdict.py.
GATE_JOBS = ("Workbench type check",)


def verdict(jobs) -> str | None:
    """`success`, `failure`, or None when no suite job has a verdict."""
    seen = [(j.get("name"), j.get("conclusion")) for j in (jobs or [])
            if isinstance(j, dict) and j.get("name") in SUITE_JOBS]
    if any(c in RED or (n == SUITE_JOB and c == "cancelled") for n, c in seen):
        return "failure"
    if any(c == "success" for _, c in seen):
        return "success"
    return None


def failed_jobs(jobs) -> list[str]:
    """The names of the jobs that failed, in the order of the input."""
    return [str(j.get("name")) for j in (jobs or [])
            if isinstance(j, dict) and j.get("conclusion") in RED]


def red_gates(jobs) -> list[str]:
    """The names of the gate jobs that failed, timed out or were cancelled."""
    return [str(j.get("name")) for j in (jobs or [])
            if isinstance(j, dict) and j.get("name") in GATE_JOBS
            and j.get("conclusion") in (*RED, "cancelled")]


def unproven_shards(jobs) -> list[str]:
    """One line for each job of RELEASE_JOBS that did not pass, or is not there."""
    out = []
    for name in RELEASE_JOBS:
        seen = [j.get("conclusion") or j.get("status") or "no conclusion" for j in (jobs or [])
                if isinstance(j, dict) and j.get("name") == name]
        if not seen or any(c != "success" for c in seen):
            out.append(f"{name}: {', '.join(map(str, seen)) or 'not in the run'}")
    return out


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) == 3 and argv[1] in ("--failed", "--gates", "--shards") else ""
    failed = mode == "--failed"
    if mode:
        argv = [argv[0], argv[2]]
    if len(argv) != 2:
        print("usage: batch_verdict.py [--failed | --gates | --shards] <jobs.json | ->", file=sys.stderr)
        return 2
    try:
        if argv[1] == "-":
            doc = json.load(sys.stdin)
        else:
            with open(argv[1], encoding="utf-8") as fh:
                doc = json.load(fh)
    except (OSError, ValueError) as e:
        print(f"batch_verdict: cannot read the jobs: {e}", file=sys.stderr)
        return 1
    jobs = doc.get("jobs") if isinstance(doc, dict) else doc
    if not isinstance(jobs, list):
        print("batch_verdict: the input has no list of jobs", file=sys.stderr)
        return 1
    if mode == "--shards":
        bad = unproven_shards(jobs)
        print("\n".join(bad) or f"The tip job and the {SHARDS} shards passed.")
        return 1 if bad else 0
    if mode == "--gates":
        print(", ".join(red_gates(jobs)))
        return 0
    print(", ".join(failed_jobs(jobs)) if failed else verdict(jobs) or "unknown")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
