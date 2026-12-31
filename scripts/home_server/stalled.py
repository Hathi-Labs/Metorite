#!/usr/bin/env python3
"""stalled: the daily report of the work that stopped on this machine (task 7225).

``maint.py`` starts it each day (task 7194). It deletes nothing and changes no
worktree. It adds at most one comment a day for this machine to the task of
``MAINT_TASK_ID``, and only when the rows are not the rows of the last comment.

| Row | Found when |
|---|---|
| lane | A session name holds a task, and no session of that name is live |
| hold | A live session, or a run with no name, holds a task with no activity for 24 h |
| PR | An open PR of this ``gh`` login, with no change for 2 days |
| files | Uncommitted files in a worktree, with no change for 2 days |
| commits | Commits on no remote, or a pushed branch with no PR, for 3 days |
| job | A maintenance job of this machine with no good run in its time |
| not read | A source that could not be read. It is never "nothing stalled" |

Each row ends with the next step: continue, merge, or ask the owner.

It adds no finder and no client. ``idle_work.Finder`` (engineering_practice.md
§7b.11) reads the worktrees and the branches. The box token client of
``answer_watcher.py`` reads the runs and writes the comment. A PR belongs to the
machine that has its branch. The home box also reports each old PR whose branch
it does not have, each old hold with no machine name, and each other machine with a
hold of more than 14 days. So each one shows at least once.

    stalled.py --dry    print the report, and write no comment

Fence: tests/unit/test_stalled.py.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import re
import shutil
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
import sweep  # noqa: E402

HOUR, DAY = 3600.0, 86400.0
HOLD_QUIET_S = DAY
LANE_GONE_S = 2 * HOUR
PR_QUIET_S = 2 * DAY
FILES_S = 2 * DAY
COMMITS_S = 3 * DAY
#: Work older than this has no session that remembers it.
OLD_S = 14 * DAY
DISK_FULL = 80  # per cent
MAX_ROWS = 15  # of one kind, in the comment
MAX_BODY = 18000  # the server refuses a comment of more than 20,000 characters
PR_LIMIT = 500
TREE_JOBS = 4  # worktrees read at once, on a slow disk
TREE_ROOM_S = 900.0  # the last read of a worktree can take 600 s, and the comment comes after it
HEADS = 400  # PR heads in one git call: a command line has a limit, on Windows 32,000 characters
TASK_ID = os.environ.get("MAINT_TASK_ID") or "5b708d15-6bff-4519-aa33-6a4a77be95a3"
STATE = maint.STATE / "stalled.json"
KINDS = {
    "lane": "Lanes that stopped with open work",
    "hold": "Tasks held with no activity for 24 h",
    "PR": "Open PRs with no change for 2 days",
    "files": "Uncommitted files older than 2 days",
    "commits": "Commits with no PR for 3 days",
    "job": "Maintenance jobs that did not run",
    "disk": "A disk that is 80 % full",
    "not read": "Not read, so not known",
}
#: The kinds of row that are not complete when this source is not read.
HIDES = {
    "the task holds": ("lane", "hold"),
    "the sessions": ("lane", "hold"),
    "the open PRs": ("PR",),
    "the worktrees": ("files", "commits"),
    "the commits of the worktrees": ("commits",),
    "the branches": ("commits",),
    "the local branches": ("commits",),
    "the disk": ("disk",),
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
    """One short line of plain text, with no link. A label or a branch name is text that other people wrote."""
    text = re.sub(r"(?i)[a-z]*://|www\.", " ", idle_work._plain(v))
    return re.sub(r"[|`<>@\[\]\s]+", " ", text).strip()[:90]


def public(v: object) -> str:
    return "(it looks like a secret, so read the log)" if idle_work.looks_like_secret(str(v)) else plain(v)


def when(v: object) -> float | None:
    try:
        return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def step_of(quiet_s: float) -> str:
    return ASK if quiet_s > OLD_S else CONTINUE


def not_read(what: str, why: str) -> list[Row]:
    return [Row("not read", what, why, CONTINUE)]


def another_person(branch: str, author: str = "") -> bool:
    return bool(idle_work.PERSON_HEAD_RE.match(branch) or idle_work.PERSON_AUTHOR_RE.search(author))


# --- the sources ----------------------------------------------------------------


class Loose:
    """The commits of *revs* that no remote and no PR has. None in ``commits`` when that is not known.

    A squash merge leaves the commits of its PR on no remote, often under another local name
    (`merge-bot/pr-<n>`). So the head of ANY PR counts. `sweep` has the PR list with each head."""

    def __init__(self, f: idle_work.Finder, prs: sweep.PRs | None, revs: list[str]) -> None:
        self.commits: dict[str, list[str]] | None = None  # each one with its parents
        if prs is None:
            return
        heads, found = sorted({p.head_oid for plist in prs.by_head.values() for p in plist}), None
        for i in range(0, max(len(heads), 1), HEADS):
            # `--ignore-missing`: the head of an old PR can be absent here, and then no local branch has it.
            rc, said = f.git("log", "--format=%H %P", "--ignore-missing", *revs,
                             "--not", "--remotes", *heads[i:i + HEADS], timeout=600)
            if rc != 0:
                return
            some = {c[0]: c[1:] for c in map(str.split, said.splitlines()) if c}
            found = some if found is None else {k: v for k, v in found.items() if k in some}
        self.commits = found

    def of(self, sha: str) -> tuple[int, bool]:
        """How many of them *sha* holds, and if all are merges. A landing merge of main holds little.
        It still shows, because it can hold a conflict repair."""
        todo, done = [sha], set()
        while todo:
            c = todo.pop()
            if c not in done and c in (self.commits or {}):
                done.add(c)
                todo += self.commits[c]
        return len(done), all(len(self.commits[c]) > 1 for c in done)


def tree_rows(f: idle_work.Finder, prs: sweep.PRs | None) -> list[Row]:
    """The worktrees, from the finder of IDLE-0. It stops before the time limit of ``maint.py``, so the
    report always gets out. The order is random, so a slow disk does not hide the same ones each day."""
    trees = [t for t in f.worktrees() if not another_person(t.get("branch") or "")]
    if not f.trees_ok:
        return not_read("the worktrees", "git worktree list failed")
    out: list[Row] = []
    loose = Loose(f, prs, [t["head"] for t in trees if t.get("head")])  # before the slow part
    if loose.commits is None:
        out += not_read("the commits of the worktrees", "gh or git failed")
    random.shuffle(trees)
    end = float(os.environ.get("METORITE_DEADLINE") or "inf") - TREE_ROOM_S
    late = object()
    with ThreadPoolExecutor(max_workers=TREE_JOBS) as pool:
        all_facts = list(pool.map(lambda t: late if time.time() > end else f.tree_facts(t), trees))
    if left := all_facts.count(late):
        out += not_read("the worktrees", f"no time for {left} of {len(trees)}")
    merges = []
    for wt, facts in sorted(zip(trees, all_facts, strict=True), key=lambda x: x[0]["path"]):
        if facts is None or facts is late:
            continue
        name = Path(wt["path"]).name
        if "error" in facts:
            out += not_read(name, facts["error"])
            continue
        quiet = facts["idle"]
        if facts["dirty"] and quiet > FILES_S:
            out.append(Row("files", name, f"{facts['dirty']} files, {age(quiet)}", step_of(quiet)))
        if facts["unpushed"] and quiet > COMMITS_S:
            n, less = loose.of(wt.get("head", ""))
            if n:
                why = f"{n} {'merge ' if less else ''}commits in no PR and on no remote, {age(quiet)}"
                (merges if less else out).append(Row("commits", name, why, step_of(quiet)))
    return out + merges


def branch_rows(f: idle_work.Finder) -> list[Row]:
    """The pushed branches with no PR, from the finder of IDLE-0."""
    start = len(f.lines)
    f.find_branches()
    out: list[Row] = []
    for state, target, _task, reason in f.lines[start:]:
        if state != "S3":
            out += not_read("the branches" if state == "ERROR" else target, reason)
            continue
        rc, said = f.git("log", "-1", "--format=%ct %an", f.branch_items[target]["sha"], "--")
        t, _, author = said.strip().partition(" ")
        if rc != 0 or not t.isdigit():
            out += not_read(target, "git log failed")
            continue
        if another_person(target, author):
            continue
        quiet = f.now - float(t)
        if quiet > COMMITS_S:
            out.append(Row("commits", target, f"a pushed branch with no PR, {age(quiet)}", step_of(quiet)))
    return out


def local_rows(f: idle_work.Finder, prs: sweep.PRs | None) -> list[Row]:
    """The local branches with commits on no remote and in no PR, and with no worktree."""
    trees, loose = f.worktrees(), Loose(f, prs, ["--branches"])
    rc, refs = f.git("for-each-ref", "--sort=-committerdate",
                     "--format=%(refname:short) %(objectname) %(committerdate:unix) %(authorname)", "refs/heads")
    if rc != 0 or not f.trees_ok or prs is None or loose.commits is None:
        return not_read("the local branches", "gh or git failed")
    out, merges = [], []
    seen = {t.get("branch") for t in trees if Path(t["path"]).is_dir()}  # tree_rows has them
    for line in refs.splitlines():
        name, sha, when_s, author = (line + " ").split(" ", 3)
        quiet = f.now - float(when_s or f.now)
        n, less = loose.of(sha)
        if not n or name in seen or quiet < COMMITS_S or another_person(name, author):
            continue
        what = "commits that its PR does not have" if name in prs.by_head else "commits with no PR"
        why = f"{n} {'merge ' if less else ''}{what}, {age(quiet)}, on this machine only"
        (merges if less else out).append(Row("commits", name, why, step_of(quiet)))
    return out + merges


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
        why = f"{pr_state(pr)}, {age(f.now - at)}{where}: {plain(head)}"
        rows.append(Row("PR", f"#{pr.get('number')}", why, pr_step(pr, f.now - at)))
    return rows


def run_rows(runs: list[dict] | None, agents: list[dict] | None, machine: str, now: float,
             home: bool = False) -> list[Row]:
    """The task holds of this machine. A live session that waits on a person is not stalled."""
    if runs is None:
        return not_read("the task holds", "no answer from Metorite")
    if agents is None:
        return not_read("the sessions", "claude agents failed")
    live = {str(a.get("name") or "") for a in agents if a.get("pid")}
    out, away = [], {}
    for r in runs:
        at, host = when(r.get("last_activity_at")), idle_work._plain(r.get("agent_host"))
        if at is None:
            continue
        label, quiet = idle_work._plain(r.get("agent_label")), now - at
        waits = r.get("status") == "awaiting"
        asks = ", it waits on an answer" if waits else ""
        if host != machine and host:
            if home and quiet > OLD_S:
                away[host] = away.get(host, 0) + 1
            continue
        if not host and not home:
            continue
        if not label or not host:  # nothing tells if its session lives
            if quiet > (OLD_S if waits else HOLD_QUIET_S):  # a question gets 14 days
                out.append(Row("hold", f"{plain(label) or 'no name'}{'' if host else ', no machine'}, task mt-{str(r.get('task_id'))[:8]}",
                               f"quiet for {age(quiet)}, its session is not known{asks}", step_of(quiet)))
            continue
        # A lane sends its label with or without the prefix of its session name.
        alive = bool(live & {label, f"lane-{label}", label.removeprefix("lane-")})
        target = f"{plain(label)}, task mt-{str(r.get('task_id'))[:8]}"
        if not alive and quiet > LANE_GONE_S:
            out.append(Row("lane", target, f"no live session, quiet for {age(quiet)}{asks}", step_of(quiet)))
        elif alive and quiet > HOLD_QUIET_S and not waits:
            out.append(Row("hold", target, f"quiet for {age(quiet)}", step_of(quiet)))
    out += [Row("hold", f"tasks held on {plain(h)}", f"{n} are quiet for more than 14 days", ASK)
            for h, n in sorted(away.items())]
    return out


def job_rows(runs: list[list[str]], now: float, on: Callable[[str], bool]) -> list[Row]:
    """The jobs of ``maint.py`` that are late. The report itself is a row only after its runs failed."""
    out = []
    for name, job in maint.jobs().items():
        if name == "stalled" and not any(r[2] == name and r[3] == "real" for r in runs):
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


def disk_rows(path: Path) -> list[Row]:
    """The disk of the repo. The per cent is what `df` shows, so space that only root can use is not free."""
    try:
        d = shutil.disk_usage(path)
    except OSError:
        return not_read("the disk", "its size cannot be read")
    full = 100 * d.used / max(d.used + d.free, 1)
    return [Row("disk", "the disk of the repo", f"{full:.0f} % full, {d.free / 1e9:.0f} GB free", ASK)] if full >= DISK_FULL else []


# --- the comment -----------------------------------------------------------------


def body_of(rows: list[Row], machine: str, old: dict | None = None, most: int = MAX_ROWS) -> str:
    """The comment. The rows that the last comment did not have come first in each table."""
    if not rows:
        return f"**Stalled work on {machine}: none now.**"
    was = {tuple(k) for k in (old or {}).get("keys", [])}
    # `keys_of` keeps the old rows of a source that was not read: they did not go away.
    now = {tuple(k) for k in keys_of(rows, old or {})["keys"]}
    gone = {k[:2] for k in was} - {k[:2] for k in now}
    parts = [f"**Stalled work on {machine}: {len(rows)} rows.** Since the last comment, {len(now - was)} are new or "
             f"changed, and {len(gone)} went away. This report deletes nothing."]
    for kind, title in KINDS.items():
        some = sorted((r for r in rows if r.kind == kind), key=lambda r: (r.kind, r.target, r.step) in was)
        if not some:
            continue
        table = [f"| {public(r.target)} | {public(r.why)} | {r.step} |" for r in some[:most]]
        head = f"**{title} ({len(some)})**\n\n| What | State | Next step |\n|---|---|---|\n"
        parts.append(head + "\n".join(table))
        if len(some) > most:
            parts.append(f"{len(some) - most} more rows are in the log on {machine}: `maint/stalled.log`.")
    body = "\n\n".join(parts)
    return body if len(body) <= MAX_BODY or most <= 1 else body_of(rows, machine, old, most // 2)


def keys_of(rows: list[Row], old: dict) -> dict[str, list]:
    """What the rows say, without the ages. An age changes each day, and that is no news.

    A slow disk makes a source unreadable on one day and not on the next. So an unread
    source counts from its second day, and its old rows stay in the keys until it is read."""
    unread = sorted({r.target for r in rows if r.kind == "not read"})
    keys = {(r.kind, r.target, r.step) for r in rows if r.kind != "not read"}
    keys |= {("not read", t, CONTINUE) for t in unread if t in old.get("unread", [])}
    hidden = {k for t in unread for k in HIDES.get(t, ())}
    today = {k[:2] for k in keys}  # a row that was read today has its new step only
    keys |= {tuple(k) for k in old.get("keys", []) if (k[0] in hidden or k[1] in unread) and tuple(k[:2]) not in today}
    return {"keys": sorted(map(list, keys)), "unread": unread}


def read_state() -> dict:
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def post(rows: list[Row], machine: str, now: float,
         comment: Callable[[str, str], bool] = idle_work.metorite_comment) -> str:
    """Write the comment, or say why not. The state changes only after a good write."""
    day, state = time.strftime("%Y-%m-%d", time.gmtime(now)), read_state()
    new = keys_of(rows, state)

    def draft(**kw: object) -> Path:
        """The next state, on the disk but not in use. A full disk fails here, before the comment."""
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps({**state, **kw}), encoding="utf-8")
        return tmp

    if new["keys"] == state.get("keys", []):
        os.replace(draft(unread=new["unread"]), STATE)
        return "no change, no comment"
    if state.get("day") == day:
        return "one comment today already"
    tmp = draft(day=day, **new)
    if not comment(TASK_ID, body_of(rows, machine, state)):
        return "failed: Metorite did not take the comment. Read ~/.config/metorite/box.env and docs/home_box.md section 5.2"
    os.replace(tmp, STATE)
    return "comment written"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--dry", action="store_true", help="print the report, and write no comment")
    a = ap.parse_args(argv)
    now, machine = time.time(), os.environ.get("IDLE_WORK_MACHINE") or socket.gethostname()
    idle_work.STATUS_TIMEOUT_S = 600  # a cold worktree on the slow disk
    f = idle_work.Finder(now=now, machine=machine, person=True, repo=maint.REPO,
                         claude=shutil.which("claude") or "claude")  # on Windows it can be claude.cmd
    runs, rows, home = idle_work.metorite_open_runs(), [], machine == idle_work.BOX_HOST
    prs = sweep.load_prs(str(f.repo))
    for source in (  # the worktrees are slow, so they are last, and each source prints when it ends
        lambda: run_rows(runs, f.agents(), machine, now, home),
        lambda: pr_rows(f, home),
        lambda: job_rows(maint.runs(), now, maint.is_on),
        lambda: disk_rows(f.repo),
        lambda: local_rows(f, prs),
        lambda: branch_rows(f),
        lambda: tree_rows(f, prs),
    ):
        some = source()
        rows += some
        for r in some:
            print("\t".join(r), flush=True)
    said = "dry run, no comment" if a.dry else post(rows, machine, now)
    print(f"stalled: {len(rows)} rows on {machine}: {said}")
    # A dry run with no way to the board is a failed one, so `maint.py enable` refuses.
    return 1 if said.startswith("failed") or runs is None else 0


if __name__ == "__main__":
    sys.exit(main())
