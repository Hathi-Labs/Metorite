#!/usr/bin/env python3
"""stalled: the daily report of the work that stopped on this machine (task 7225).

``maint.py`` starts it each day (task 7194). It deletes nothing and changes no
worktree. It adds at most one comment a day for this machine to the task of
``MAINT_TASK_ID``, and only when the rows are not the rows of the last comment.

| Row | Found when |
|---|---|
| lane | A session name holds a task, and no session of that name is live |
| hold | A live session holds a task, with no activity for 24 h |
| PR | An open PR of this ``gh`` login, with no change for 2 days |
| files | Uncommitted files in a worktree, with no change for 2 days |
| commits | A worktree with commits on no remote, or a pushed branch with no PR, for 3 days |
| job | A maintenance job of this machine with no good run in its time |
| not read | A source that could not be read. It is never "nothing stalled" |

Each row ends with the next step: continue, merge, or ask the owner.

It adds no finder and no client. ``idle_work.Finder`` (engineering_practice.md
§7b.11) reads the worktrees and the branches. The box token client of
``answer_watcher.py`` reads the runs and writes the comment. A PR belongs to the
machine that has its branch. The home box also reports each old PR whose branch
it does not have, so each one shows at least once.

    stalled.py --dry    print the report, and write no comment

Fence: tests/unit/test_stalled.py.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import socket
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import idle_work  # noqa: E402 - the path above first
import maint  # noqa: E402

HOUR, DAY = 3600.0, 86400.0
HOLD_QUIET_S = DAY
LANE_GONE_S = 2 * HOUR
PR_QUIET_S = 2 * DAY
FILES_S = 2 * DAY
COMMITS_S = 3 * DAY
#: Work older than this has no session that remembers it.
OLD_S = 14 * DAY
MAX_ROWS = 15  # of one kind, in the comment
PR_LIMIT = 500
TREE_JOBS = 4  # worktrees read at once, on a slow disk
TASK_ID = os.environ.get("MAINT_TASK_ID") or "5b708d15-6bff-4519-aa33-6a4a77be95a3"
STATE = maint.STATE / "stalled.json"
KINDS = {
    "lane": "Lanes that stopped with open work",
    "hold": "Tasks held with no activity for 24 h",
    "PR": "Open PRs with no change for 2 days",
    "files": "Uncommitted files older than 2 days",
    "commits": "Commits with no PR for 3 days",
    "job": "Maintenance jobs that did not run",
    "not read": "Not read, so not known",
}
CONTINUE, MERGE, ASK = "continue", "merge", "ask the owner"


class Row(NamedTuple):
    kind: str
    target: str  # the same text from day to day. The age changes, so it is in `why`
    why: str
    step: str


def age(s: float) -> str:
    return f"{s / DAY:.0f} days" if s >= 2 * DAY else f"{s / HOUR:.0f} h"


def plain(v: object) -> str:
    """One short line of plain text. A label or a branch name is text that other people wrote."""
    return re.sub(r"[|`<>@\[\]\s]+", " ", idle_work._plain(v)).strip()[:90]


def when(v: object) -> float | None:
    try:
        return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def step_of(quiet_s: float) -> str:
    return ASK if quiet_s > OLD_S else CONTINUE


def not_read(what: str, why: str) -> list[Row]:
    return [Row("not read", what, why, CONTINUE)]


# --- the sources ----------------------------------------------------------------


def tree_rows(f: idle_work.Finder) -> list[Row]:
    """The worktrees, from the finder of IDLE-0."""
    trees = f.worktrees()
    if not f.trees_ok:
        return not_read("the worktrees", "git worktree list failed")
    out: list[Row] = []
    with ThreadPoolExecutor(max_workers=TREE_JOBS) as pool:
        all_facts = list(pool.map(f.tree_facts, trees))
    for wt, facts in zip(trees, all_facts, strict=True):
        if facts is None:
            continue
        name = Path(wt["path"]).name
        if "error" in facts:
            out += not_read(name, facts["error"])
            continue
        quiet = facts["idle"]
        if facts["dirty"] and quiet > FILES_S:
            out.append(Row("files", name, f"{facts['dirty']} files, {age(quiet)}", step_of(quiet)))
        if facts["unpushed"] and quiet > COMMITS_S:
            why = f"{facts['unpushed']} commits on no remote, {age(quiet)}"
            out.append(Row("commits", name, why, step_of(quiet)))
    return out


def branch_rows(f: idle_work.Finder) -> list[Row]:
    """The pushed branches with no PR, from the finder of IDLE-0."""
    start = len(f.lines)
    f.find_branches()
    out: list[Row] = []
    for state, target, _task, reason in f.lines[start:]:
        if state != "S3":
            out += not_read("the branches", reason)
            continue
        rc, t = f.git("log", "-1", "--format=%ct", f.branch_items[target]["sha"], "--")
        quiet = f.now - float(t) if rc == 0 and t.strip().isdigit() else 0.0
        if quiet > COMMITS_S:
            out.append(Row("commits", target, f"a pushed branch with no PR, {age(quiet)}", step_of(quiet)))
    return out


def pr_step(pr: dict, quiet_s: float) -> str:
    if quiet_s > OLD_S:
        return ASK
    return MERGE if pr.get("mergeStateStatus") == "CLEAN" and not pr.get("isDraft") else CONTINUE


def pr_state(pr: dict) -> str:
    if pr.get("isDraft"):
        return "draft"
    return {"CLEAN": "green", "DIRTY": "conflict"}.get(str(pr.get("mergeStateStatus")), "not green")


def pr_rows(f: idle_work.Finder, home: bool) -> list[Row]:
    fail = not_read("the open PRs", "gh or git failed")
    rc, me = f.run([f.gh, "api", "user", "--jq", ".login"], f.repo, timeout=60)
    if rc != 0 or not me.strip():
        return fail
    rc, out = f.run([f.gh, "pr", "list", "--state", "open", "--limit", str(PR_LIMIT), "--json",
                     "number,updatedAt,mergeStateStatus,isDraft,headRefName,author"], f.repo, timeout=300)
    try:
        prs = json.loads(out) if rc == 0 else None
    except ValueError:
        prs = None
    rc, local = f.git("for-each-ref", "--format=%(refname:short)", "refs/heads")
    if not isinstance(prs, list) or len(prs) >= PR_LIMIT or rc != 0:
        return fail
    here, rows = set(local.split()), []
    for pr in sorted(prs, key=lambda p: str(p.get("updatedAt"))):
        head, at = str(pr.get("headRefName")), when(pr.get("updatedAt"))
        if (pr.get("author") or {}).get("login") != me.strip() or idle_work.PERSON_HEAD_RE.match(head):
            continue  # the PR of another person
        if at is None or f.now - at < PR_QUIET_S or not (head in here or home):
            continue
        where = "" if head in here else ", its branch is not on this machine"
        why = f"{plain(head)}: {pr_state(pr)}, {age(f.now - at)}{where}"
        rows.append(Row("PR", f"#{pr.get('number')}", why, pr_step(pr, f.now - at)))
    return rows


def run_rows(runs: list[dict] | None, agents: list[dict] | None, machine: str, now: float) -> list[Row]:
    """The task holds of this machine. A live session that waits on a person is not stalled."""
    if runs is None:
        return not_read("the task holds", "no answer from Metorite")
    if agents is None:
        return not_read("the sessions", "claude agents failed")
    live = {str(a.get("name") or "") for a in agents if a.get("pid")}
    out = []
    for r in runs:
        at = when(r.get("last_activity_at"))
        if idle_work._plain(r.get("agent_host")) != machine or at is None:
            continue
        label, quiet = idle_work._plain(r.get("agent_label")), now - at
        # A lane sends its label with or without the prefix of its session name.
        alive = bool(label) and bool(live & {label, f"lane-{label}", label.removeprefix("lane-")})
        target = f"{plain(label) or 'no name'}, task mt-{str(r.get('task_id'))[:8]}"
        if not alive and quiet > LANE_GONE_S:
            asks = ", it waits on an answer" if r.get("status") == "awaiting" else ""
            out.append(Row("lane", target, f"no live session, quiet for {age(quiet)}{asks}", step_of(quiet)))
        elif alive and quiet > HOLD_QUIET_S and r.get("status") != "awaiting":
            out.append(Row("hold", target, f"quiet for {age(quiet)}", step_of(quiet)))
    return out


def job_rows(runs: list[list[str]], now: float, on: Callable[[str], bool]) -> list[Row]:
    """The jobs of ``maint.py`` that are late. The report does not name itself."""
    out = []
    for name, job in maint.JOBS.items():
        if name == "stalled":
            continue
        if not on(name):
            out.append(Row("job", name, "its timer is off", ASK))
            continue
        real = [r for r in runs if r[2] == name and r[3] == "real"]
        good = [t for r in real if r[4] == "ok" and (t := when(r[1])) is not None]
        if good and now - good[-1] <= job.every_h * HOUR * 1.5 + 2 * HOUR:
            continue
        why = f"no good run for {age(now - good[-1])}" if good else "no good run yet"
        if real:
            why += f", the last result is {plain(real[-1][4])}"
        out.append(Row("job", name, why, CONTINUE))
    return out


# --- the comment -----------------------------------------------------------------


def body_of(rows: list[Row], machine: str) -> str:
    if not rows:
        return f"**Stalled work on {machine}: none now.**"
    parts = [f"**Stalled work on {machine}: {len(rows)} rows.** This report deletes nothing."]
    for kind, title in KINDS.items():
        some = [r for r in rows if r.kind == kind]
        if not some:
            continue
        table = [f"| {plain(r.target)} | {plain(r.why)} | {r.step} |" for r in some[:MAX_ROWS]]
        head = f"**{title} ({len(some)})**\n\n| What | State | Next step |\n|---|---|---|\n"
        parts.append(head + "\n".join(table))
        if len(some) > MAX_ROWS:
            parts.append(f"{len(some) - MAX_ROWS} more rows are in the log on {machine}: `maint/stalled.log`.")
    return "\n\n".join(parts)


def digest(rows: list[Row]) -> str:
    """What the rows say, without the ages. An age changes each day, and that is no news."""
    return hashlib.sha256(json.dumps(sorted([r.kind, r.target, r.step] for r in rows)).encode()).hexdigest()


def read_state() -> dict:
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def post(rows: list[Row], machine: str, now: float,
         comment: Callable[[str, str], bool] = idle_work.metorite_comment) -> str:
    """Write the comment, or say why not. The state changes only after a good write."""
    day, state, new = time.strftime("%Y-%m-%d", time.gmtime(now)), read_state(), digest(rows)
    if state.get("digest", digest([])) == new:
        return "no change, no comment"
    if state.get("day") == day:
        return "one comment today already"
    if not comment(TASK_ID, body_of(rows, machine)):
        return "failed"
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"day": day, "digest": new}), encoding="utf-8")
    return "comment written"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--dry", action="store_true", help="print the report, and write no comment")
    a = ap.parse_args(argv)
    now, machine = time.time(), os.environ.get("IDLE_WORK_MACHINE") or socket.gethostname()
    idle_work.STATUS_TIMEOUT_S = 600  # a cold worktree on the slow disk
    f = idle_work.Finder(now=now, machine=machine, person=True, repo=maint.REPO)
    rows = run_rows(idle_work.metorite_open_runs(), f.agents(), machine, now)
    rows += pr_rows(f, home=machine == idle_work.BOX_HOST)
    rows += tree_rows(f) + branch_rows(f)
    rows += job_rows(maint.runs(), now, maint.is_on)
    for r in rows:
        print("\t".join(r))
    said = "dry run, no comment" if a.dry else post(rows, machine, now)
    print(f"stalled: {len(rows)} rows on {machine}: {said}")
    return 1 if said == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
