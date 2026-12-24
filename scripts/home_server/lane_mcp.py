#!/usr/bin/env python3
"""LANE-LIFE-4 (task 4632): the Metorite reads and writes of the dead-lane recovery.

Spec: ``docs/home_box.md`` §3.11.7. The lane keeper runs this file as a child
process, from the checkout ``~/Metorite``, the way it runs ``lane_release.sh``::

    python3 scripts/home_server/lane_mcp.py read --lane <lane> --host <host>
    python3 scripts/home_server/lane_mcp.py release --run <run id>   < handoff JSON
    python3 scripts/home_server/lane_mcp.py comment --task <task id> < body text

**Why a child process.** The installed keeper runs alone from
``~/.local/lib/metorite``, with no ``idle_work.py`` beside it. ``idle_work.py``
loads ``secret_shapes.py`` from ``../packages``, so a copy beside the keeper
cannot load. The child process runs in the checkout, where each import works.
It also has a timeout, so each call fits in the pass budget of the keeper.

**No new MCP client.** Each call goes through the box-token wrappers of
``idle_work.py``: ``metorite_open_runs``, ``metorite_task_number``,
``metorite_release`` and ``metorite_comment``. They sit on
``answer_watcher.py``, the one MCP client of the box (task 1731).
``landing_sweeper.Sweeper.held_by_merger`` finds a PR that the merge bot holds.

``read`` prints one JSON object: ``{"runs": [{"run", "task_id", "task",
"model", "prs": [{"number", "url"}], "held": [<number>]}]}``. A run counts when
its ``agent_label`` is the lane, its ``agent_host`` is the host, and its status
is open. ``task`` is the task number, or null. ``prs`` are the open PRs whose
branch carries the ``mt-<8 hex>`` id of the task, and that the merge bot does
not hold. ``held`` are the PRs that it holds.

Exit: 0 done, 1 the write failed, 2 a usage error, 3 a read failed (no token,
or ``gh`` failed). It never prints a token.
Fence: ``tests/unit/test_lane_dead.py``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import idle_work  # noqa: E402 - the path above first
import landing_sweeper  # noqa: E402

EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_UNREAD = 0, 1, 2, 3
RUN_STATUSES = ("in_progress", "awaiting", "created")
PR_LIMIT = "200"


def _plain(v: object) -> str:
    return idle_work._plain(v)


def short_of(task_id: str) -> str:
    """The ``mt-<8 hex>`` id of a task, as ``idle_work.trees_of_runs`` reads it."""
    return "mt-" + task_id.replace("-", "").lower()[:8]


def open_prs(runner=idle_work.run) -> list[dict] | None:
    """The open PRs of the repo, with their branch, or None when ``gh`` fails."""
    rc, out = runner(["gh", "pr", "list", "--state", "open", "--json", "number,url,headRefName",
                      "--limit", PR_LIMIT], idle_work.REPO, timeout=60)
    if rc != 0:
        return None
    try:
        data = json.loads(out or "[]")
    except ValueError:
        return None
    return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else None


def prs_of_task(task_id: str, prs: list[dict]) -> list[dict]:
    s = re.escape(short_of(task_id))
    return [p for p in prs if isinstance(p.get("number"), int)
            and re.search(rf"(?:^|[/_-]){s}(?=$|[/_-])", str(p.get("headRefName") or ""))]


def read(lane: str, host: str, *, runs=None, prs=None, number=None, held=None) -> dict | None:
    """The open runs of one lane on one host, with the task number and the PRs
    of each. None when the runs or the PRs cannot be read."""
    runs = idle_work.metorite_open_runs() if runs is None else runs
    if runs is None:
        return None
    mine = [r for r in runs if _plain(r.get("agent_label")) == lane
            and _plain(r.get("agent_host")) == host and r.get("status") in RUN_STATUSES]
    if not mine:
        return {"runs": []}
    prs = open_prs() if prs is None else prs
    if prs is None:
        return None
    number = idle_work.metorite_task_number if number is None else number
    if held is None:
        sweeper = landing_sweeper.Sweeper({"LANDING_SWEEPER_LANES": str(idle_work.LANES_DIR),
                                           "LANDING_SWEEPER_MCP_DISABLE": "1"})
        held = sweeper.held_by_merger
    out = []
    for r in mine:
        rid, tid = str(r.get("id") or ""), str(r.get("task_id") or "")
        if not rid or not tid:
            continue
        pr_rows = prs_of_task(tid, prs)
        kept = [p for p in pr_rows if not held(p["number"])]
        out.append({
            "run": rid,
            "task_id": tid,
            "task": number(tid),
            "model": _plain(r.get("agent_model")),
            "prs": [{"number": p["number"], "url": str(p.get("url") or "")} for p in kept],
            "held": [p["number"] for p in pr_rows if p not in kept],
        })
    return {"runs": out}


def main(argv: list[str] | None = None, stdin=None) -> int:
    ap = argparse.ArgumentParser(prog="lane_mcp.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read")
    r.add_argument("--lane", required=True)
    r.add_argument("--host", required=True)
    rel = sub.add_parser("release")
    rel.add_argument("--run", required=True)
    c = sub.add_parser("comment")
    c.add_argument("--task", required=True)
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return EXIT_USAGE
    stdin = sys.stdin if stdin is None else stdin
    if args.cmd == "read":
        data = read(args.lane, args.host)
        if data is None:
            return EXIT_UNREAD
        print(json.dumps(data))
        return EXIT_OK
    if args.cmd == "release":
        try:
            handoff = json.loads(stdin.read())
        except ValueError:
            return EXIT_USAGE
        if not isinstance(handoff, dict):
            return EXIT_USAGE
        return EXIT_OK if idle_work.metorite_release(args.run, handoff) else EXIT_FAILED
    body = stdin.read().strip()
    if not body:
        return EXIT_USAGE
    return EXIT_OK if idle_work.metorite_comment(args.task, body) else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
