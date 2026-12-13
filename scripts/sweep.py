#!/usr/bin/env python3
"""The sweep: find the worktrees and branches that are safe to remove, and remove them (task 6299).

Owner directive, 2026-12-13: the clean-up of sessions, worktrees and branches
happens without a request, or the orchestrator asks the owner to run it. It is
part of the harness, so every checkout gets it. `/sweep`
(`.claude/commands/sweep.md`) runs this script. The session-start notice in
`.claude/hooks/worktree-notice.mjs` reads the cache that this script writes.

    uv run python scripts/sweep.py                    # dry run: sort, remove nothing
    uv run python scripts/sweep.py --apply            # remove what passes every rule
    uv run python scripts/sweep.py --json             # the summary as JSON
    uv run python scripts/sweep.py --no-process-scan  # no process list: idle limit 12 h

A WORKTREE goes only when every rule passes:
  1. It is not the primary checkout, not this checkout, not locked, and not a
     lane (`wt-lane-*`, or a branch `lane-*`). Its path is `<dir>/wt-<slug>`,
     so `scripts/worktree.sh remove <slug>` can remove it.
  2. Its files are idle 2 h or more. The script reads the file times BEFORE
     `git status`, and runs `git status` with `--no-optional-locks`.
  3. `git status` shows no change, and no commit is on no remote.
  4. No process runs in it, and no open Claude session has its cwd in it. When
     the process list or the session list is not available, the idle limit is
     12 h. On Windows the process list has program paths and command lines but
     no cwd, so the session list is what sees an idle session.
  5. Its branch is not the head or base of an open PR. Its PR is MERGED or
     CLOSED and HEAD is inside the PR head (safe after a squash merge), or HEAD
     is in origin/main.

A BRANCH (local or remote) goes only when:
  1. Its name is not protected (main, release, staging, `lane-*` and more),
     and no worktree that stays has it checked out.
  2. Its last commit, and each of its PRs, changed 24 h ago or more.
  3. It is not the head or base of an open PR.
  4. Its PR is MERGED or CLOSED and the tip is inside the PR head, or the tip
     is in origin/main. A remote branch with no PR stays. A local branch with
     no PR goes only when its tip is in origin/main.

Every unknown keeps: a failed `gh`, a PR list as long as its limit, a failed
git call, a PR head that is not local. A dry run changes nothing but the cache.
The script stops no process: `scripts/reaper.py` owns that job (CIV-16). It
ends no session: it names the sessions that look done, and `/sweep` tells the
owner.

Fence: tests/unit/test_sweep.py (a fake git, gh, claude and clock).
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import importlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path

HOUR = 3600.0
IDLE_HOURS = 2.0
IDLE_HOURS_NO_SCAN = 12.0
BRANCH_MIN_AGE_HOURS = 24.0
PR_LIMIT = 20000
REMOTE_BATCH = 100
WORKTREE_SH_TIMEOUT = 600
STAMP_NAME = "metorite-sweep.json"
ORIGIN_MAIN = "refs/remotes/origin/main"
# Long-lived names. `origin/release` and `origin/staging` exist on this repo.
PROTECTED = frozenset({"main", "master", "HEAD", "release", "staging", "production", "gh-pages"})
LANE_BRANCH_PREFIXES = ("lane-", "wt-lane-")
LANE_SESSION_PREFIXES = ("lane-", "gcp-")
FORGE_PREFIX = "forge-"
ENDED_STATES = frozenset({"stopped", "done", "completed", "exited", "failed"})
IDLE_STATES = frozenset({"idle"})
HERE = Path(__file__).resolve().parent
WORKTREE_SH = HERE / "worktree.sh"

# The clock. The tests swap it.
clock = time.time


# --- one seam for every outside command --------------------------------------


@dataclass(frozen=True)
class Result:
    code: int
    out: str
    err: str


def run(argv: list[str], cwd: str | None = None, timeout: float = 120, env: dict | None = None) -> Result:
    """Run one command. A missing program or a timeout is a failed Result, never an exception."""
    try:
        r = subprocess.run(
            argv, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, env=env, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return Result(124, "", f"timed out after {timeout:.0f} s")
    except (OSError, subprocess.SubprocessError) as exc:
        return Result(127, "", str(exc))
    return Result(r.returncode, r.stdout or "", r.stderr or "")


def git(*args: str, cwd: str | None = None, timeout: float = 120) -> Result:
    return run(["git", *args], cwd=cwd, timeout=timeout)


# --- paths ------------------------------------------------------------------


def norm(p: str) -> str:
    """One spelling for a path: forward slashes, no end slash, lower case on Windows."""
    return os.path.normcase(os.path.normpath(str(p))).replace("\\", "/").rstrip("/")


def _inside(child: str, parent: str) -> bool:
    c, p = norm(child), norm(parent)
    return c == p or c.startswith(p + "/")


def _path_forms(path: str) -> list[str]:
    p = norm(path)
    m = re.match(r"^([a-zA-Z]):/(.*)$", p)
    return [p, f"/{m.group(1).lower()}/{m.group(2)}"] if m else [p]


def mentions(text: str, path: str) -> bool:
    """True when a process cwd or command line names `path` or a file in it."""
    t = text.replace("\\", "/")
    if os.name == "nt":
        t = t.lower()
    return any(re.search(re.escape(f) + r"(?=$|[/\s\"'])", t) for f in _path_forms(path))


def bash_path(p: str) -> str:
    """`C:\\wt` -> `/c/wt` for Git Bash. A POSIX path stays as it is."""
    s = str(p).replace("\\", "/")
    m = re.match(r"^([A-Za-z]):/?(.*)$", s)
    return f"/{m.group(1).lower()}/{m.group(2)}" if m else s


def worktree_sh_args(path: str) -> tuple[str, str] | None:
    """(METORITE_WT_ROOT, slug) for `worktree.sh remove`, or None when the path is not `<dir>/wt-<slug>`."""
    pp = Path(path)
    if not pp.name.startswith("wt-") or len(pp.name) <= 3:
        return None
    return bash_path(str(pp.parent / "wt")), pp.name[3:]


def find_bash() -> str | None:
    """Git's bash. A bare `bash` on Windows can be WSL's bash.exe, so never use it there."""
    if os.name != "nt":
        return shutil.which("bash")
    cands = []
    g = shutil.which("git")
    if g:
        cands.append(Path(g).resolve().parent.parent / "bin" / "bash.exe")
    cands.append(Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Git" / "bin" / "bash.exe")
    return next((str(c) for c in cands if c.is_file()), None)


# --- facts --------------------------------------------------------------------


@dataclass
class Worktree:
    path: str
    head: str = ""
    branch: str = ""  # short name. Empty when HEAD is detached
    locked: bool = False
    prunable: bool = False


@dataclass(frozen=True)
class PR:
    number: int
    state: str  # OPEN | MERGED | CLOSED
    head: str
    head_oid: str
    base: str
    updated: float


@dataclass
class PRs:
    by_head: dict[str, list[PR]]
    open_refs: set[str]  # the heads and bases of open PRs


@dataclass
class Facts:
    now: float
    here: str  # the checkout that runs the sweep
    primary: str  # the primary checkout
    common_dir: str  # the shared .git
    prs: PRs | None  # None: gh failed, so every rule that needs a PR keeps
    procs: list[str] | None  # cwds and command lines. None: no process list (12 h rule)
    sessions: list[dict] | None  # `claude agents --json --all`. None: not known


@dataclass
class Verdict:
    kind: str  # worktree | local | remote | session
    name: str
    remove: bool
    why: str
    branch: str = ""
    sha: str = ""
    action: str = ""  # worktree: remove | prune
    held_by: str = ""  # worktree: the session that is the only reason it stays


def list_worktrees(cwd: str) -> list[Worktree] | None:
    r = git("worktree", "list", "--porcelain", cwd=cwd)
    if r.code != 0:
        return None
    out: list[Worktree] = []
    cur: Worktree | None = None
    for line in [*r.out.splitlines(), ""]:
        key, _, val = line.strip().partition(" ")
        if not key:
            if cur:
                out.append(cur)
            cur = None
        elif key == "worktree":
            cur = Worktree(path=val)
        elif cur is None:
            continue
        elif key == "HEAD":
            cur.head = val
        elif key == "branch":
            cur.branch = val.removeprefix("refs/heads/")
        elif key == "locked":
            cur.locked = True
        elif key == "prunable":
            cur.prunable = True
    return out


def _when(iso: str) -> float:
    try:
        return _dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return math.inf  # unknown: it counts as new, so the branch stays


def load_prs(cwd: str) -> PRs | None:
    """Every PR of the repo, in one `gh` call. None when gh fails or the list may be cut."""
    r = run(
        ["gh", "pr", "list", "--state", "all", "--limit", str(PR_LIMIT),
         "--json", "number,state,headRefName,headRefOid,baseRefName,updatedAt"],
        cwd=cwd, timeout=900,
    )
    if r.code != 0:
        return None
    try:
        rows = json.loads(r.out or "null")
    except ValueError:
        return None
    if not isinstance(rows, list) or len(rows) >= PR_LIMIT:
        return None
    prs = PRs({}, set())
    for row in rows:
        try:
            p = PR(int(row["number"]), str(row["state"]).upper(), str(row["headRefName"]),
                   str(row["headRefOid"]), str(row["baseRefName"]), _when(row.get("updatedAt", "")))
        except (KeyError, TypeError, ValueError):
            return None
        prs.by_head.setdefault(p.head, []).append(p)
        if p.state == "OPEN":
            prs.open_refs.update((p.head, p.base))
    return prs


def load_sessions() -> list[dict] | None:
    """The Claude sessions of this machine, ended ones too. None when `claude` is not here."""
    r = run([shutil.which("claude") or "claude", "agents", "--json", "--all"], timeout=60)
    if r.code != 0:
        return None
    try:
        data = json.loads(r.out or "null")
    except ValueError:
        return None
    if isinstance(data, dict):
        data = data.get("agents")
    return [a for a in data if isinstance(a, dict)] if isinstance(data, list) else None


def process_scan() -> list[str] | None:
    """The cwds and command lines of the running processes. None when the list is not available.

    Linux: the reaper's /proc read (one seam). Windows: the program path and the
    command line of each process, because Windows gives no cwd. A refusal or a
    timeout gives None, and the idle limit goes to 12 h.
    """
    if os.path.isdir("/proc"):
        try:
            if str(HERE) not in sys.path:
                sys.path.insert(0, str(HERE))
            return sorted(importlib.import_module("reaper")._busy_paths())
        except Exception:
            return None
    if os.name == "nt":
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "Get-CimInstance Win32_Process | ForEach-Object { $_.ExecutablePath; $_.CommandLine }"],
                timeout=90)
        lines = [ln.strip() for ln in r.out.splitlines() if ln.strip()]
        return lines if r.code == 0 and lines else None
    return None


def gather(cwd: str, scan: bool = True) -> Facts | None:
    top = git("rev-parse", "--show-toplevel", cwd=cwd)
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=cwd)
    wts = list_worktrees(cwd)
    if top.code or common.code or not wts:
        return None
    return Facts(
        now=clock(), here=norm(top.out.strip()), primary=norm(wts[0].path),
        common_dir=common.out.strip(), prs=load_prs(cwd),
        procs=process_scan() if scan else None, sessions=load_sessions(),
    )


# --- shared checks --------------------------------------------------------------


def _ancestor(a: str, b: str, cwd: str) -> bool:
    return git("merge-base", "--is-ancestor", a, b, cwd=cwd).code == 0


def _have(oid: str, cwd: str) -> bool:
    return git("cat-file", "-e", f"{oid}^{{commit}}", cwd=cwd).code == 0


def merged_by(tip: str, branch: str, facts: Facts, cwd: str) -> tuple[bool, str]:
    """Is the work of `tip` safe elsewhere? In origin/main, or inside the head of a closed PR."""
    if not tip:
        return False, "no HEAD commit"
    if _ancestor(tip, ORIGIN_MAIN, cwd):
        return True, "in origin/main"
    plist = (facts.prs.by_head.get(branch, []) if facts.prs and branch else [])
    if not plist:
        return False, "commits with no PR"
    missing = False
    for p in plist:
        if p.state not in ("MERGED", "CLOSED"):
            continue
        if tip == p.head_oid:
            return True, f"at the head of PR #{p.number} ({p.state.lower()})"
        if not _have(p.head_oid, cwd):
            missing = True
        elif _ancestor(tip, p.head_oid, cwd):
            return True, f"inside the head of PR #{p.number} ({p.state.lower()})"
    return False, "the head of its PR is not local" if missing else "commits after the head of its PR"


def _session_key(s: dict) -> str:
    return str(s.get("sessionId") or s.get("id") or "")


def _session_label(s: dict) -> str:
    return f"{s.get('name') or '?'} [{_session_key(s)[:8]}]"


def _session_state(s: dict) -> str:
    return str(s.get("state") or s.get("status") or "").lower()


def live_session_in(path: str, sessions: list[dict] | None) -> dict | None:
    for s in sessions or []:
        cwd = s.get("cwd")
        if cwd and _session_state(s) not in ENDED_STATES and _inside(str(cwd), path):
            return s
    return None


# --- worktrees --------------------------------------------------------------------


def _gitdir(path: str) -> Path | None:
    dot = Path(path) / ".git"
    try:
        if dot.is_dir():
            return dot
        text = dot.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not text.startswith("gitdir:"):
        return None
    g = Path(text.split(":", 1)[1].strip())
    return g if g.is_absolute() else Path(path) / g


def _mtime(p: Path) -> float:
    try:
        return os.lstat(p).st_mtime
    except OSError:
        return 0.0


def last_activity(path: str, gitdir: Path, cutoff: float) -> float | None:
    """The newest file time of a worktree. None when it cannot tell.

    ⚠️ Call it BEFORE `git status`. `git status` can write the index, and a
    fresh index time makes every worktree look active. The cheap marks come
    first. The time of each tracked file is read only when they are older
    than `cutoff`.
    """
    marks = [Path(path), Path(path) / ".dev_up" / "state", gitdir / "index", gitdir / "HEAD", gitdir / "logs" / "HEAD"]
    newest = max(_mtime(m) for m in marks)
    if newest >= cutoff:
        return newest
    r = git("--no-optional-locks", "ls-files", "-z", cwd=path)
    if r.code != 0:
        return None
    for f in r.out.split("\0"):
        if f:
            newest = max(newest, _mtime(Path(path) / f))
    return newest


def _worktree_shape(wt: Worktree, facts: Facts) -> str:
    """The reason a worktree stays before any git call, or ''."""
    p, name = norm(wt.path), Path(wt.path).name
    if p == facts.primary:
        return "the primary checkout"
    if p == facts.here:
        return "this sweep runs here"
    if name.startswith("wt-lane-") or wt.branch.startswith(LANE_BRANCH_PREFIXES):
        return "a lane worktree"
    if wt.locked:
        return "locked"
    return ""


def _worktree_state(wt: Worktree, facts: Facts, limit: float) -> str:
    """The reason a worktree stays from its files, git and processes, or ''."""
    gitdir = _gitdir(wt.path)
    if gitdir is None:
        return "no .git link"
    # The file times first. `git status` comes after it.
    last = last_activity(wt.path, gitdir, facts.now - limit * HOUR)
    st = git("--no-optional-locks", "status", "--porcelain", cwd=wt.path)
    if st.code != 0:
        return "git status failed"
    dirty = [ln for ln in st.out.splitlines() if ln.strip()]
    if dirty:
        return f"{len(dirty)} uncommitted or untracked files"
    ahead = git("rev-list", "--count", "HEAD", "--not", "--remotes", cwd=wt.path)
    if ahead.code != 0 or ahead.out.strip() != "0":
        return f"{ahead.out.strip() or 'some'} commits on no remote"
    if facts.procs is not None and any(mentions(x, wt.path) for x in facts.procs):
        return "a process runs here"
    if last is None:
        return "file times not known"
    idle = (facts.now - last) / HOUR
    if idle < limit:
        return f"active {idle:.1f} h ago (limit {limit:g} h)"
    return ""


def classify_worktree(wt: Worktree, facts: Facts) -> Verdict:
    def v(remove: bool, why: str, **kw: str) -> Verdict:
        return Verdict("worktree", wt.path, remove, why, branch=wt.branch, sha=wt.head, **kw)

    why = _worktree_shape(wt, facts)
    if why:
        return v(False, why)
    if not os.path.isdir(wt.path):
        return v(True, "its folder is gone (git worktree prune)", action="prune")
    if wt.prunable:
        return v(False, "git marks it prunable, but its folder is here")
    if worktree_sh_args(wt.path) is None:
        return v(False, "not a worktree.sh path (<dir>/wt-<slug>)")
    # With no process list, or no session list, nothing sees an idle session
    # in the folder (Windows gives no process cwd). So the limit is 12 h.
    known = facts.procs is not None and facts.sessions is not None
    limit = IDLE_HOURS if known else IDLE_HOURS_NO_SCAN
    why = _worktree_state(wt, facts, limit)
    if why:
        return v(False, why)
    if facts.prs is None:
        return v(False, "PR state not known (gh failed)")
    if wt.branch and wt.branch in facts.prs.open_refs:
        return v(False, "head or base of an open PR")
    ok, why = merged_by(wt.head, wt.branch, facts, wt.path)
    if not ok:
        return v(False, why)
    s = live_session_in(wt.path, facts.sessions)
    if s is not None:
        return v(False, f"session {_session_label(s)} is open here", held_by=_session_key(s))
    return v(True, why, action="remove")


# --- branches ---------------------------------------------------------------------


def list_refs(prefix: str, cwd: str) -> list[tuple[str, str, float]] | None:
    """(name, sha, commit time) for each ref under `prefix`. A ref name has no space."""
    r = git("for-each-ref", "--format=%(refname) %(objectname) %(committerdate:unix)", prefix, cwd=cwd)
    if r.code != 0:
        return None
    out = []
    for line in r.out.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        name = parts[0].removeprefix(prefix)
        when = float(parts[2]) if len(parts) > 2 and parts[2].isdigit() else math.inf
        out.append((name, parts[1], when))
    return out


def classify_branch(kind: str, name: str, sha: str, when: float, facts: Facts, held: set[str]) -> Verdict:
    def v(remove: bool, why: str) -> Verdict:
        return Verdict(kind, name, remove, why, branch=name, sha=sha)

    if name in PROTECTED or name.startswith(LANE_BRANCH_PREFIXES):
        return v(False, "a protected name")
    if name in held:
        return v(False, "checked out in a worktree that stays")
    if (facts.now - when) / HOUR < BRANCH_MIN_AGE_HOURS:
        return v(False, "a commit less than 24 h old")
    if facts.prs is None:
        return v(False, "PR state not known (gh failed)")
    if name in facts.prs.open_refs:
        return v(False, "head or base of an open PR")
    plist = facts.prs.by_head.get(name, [])
    if any((facts.now - p.updated) / HOUR < BRANCH_MIN_AGE_HOURS for p in plist):
        return v(False, "its PR changed less than 24 h ago")
    if kind == "remote" and not plist:
        return v(False, "no PR (a remote branch with no PR stays)")
    ok, why = merged_by(sha, name, facts, facts.here)
    return v(ok, why)


def plan_branches(facts: Facts, held: set[str]) -> list[Verdict]:
    out: list[Verdict] = []
    logs = Path(facts.common_dir) / "logs" / "refs" / "heads"
    for name, sha, when in list_refs("refs/heads/", facts.here) or []:
        # The reflog time catches a local move (reset, rebase) that keeps an old commit.
        out.append(classify_branch("local", name, sha, max(when, _mtime(logs / name)), facts, held))
    for name, sha, when in list_refs("refs/remotes/origin/", facts.here) or []:
        if name != "HEAD":
            out.append(classify_branch("remote", name, sha, when, facts, held))
    return out


# --- sessions ---------------------------------------------------------------------


def classify_session(s: dict, held: dict[str, str]) -> Verdict:
    name, cwd, state = str(s.get("name") or ""), str(s.get("cwd") or ""), _session_state(s)
    key = _session_key(s)

    def v(done: bool, why: str) -> Verdict:
        return Verdict("session", _session_label(s), done, why, sha=key)

    if name.startswith(LANE_SESSION_PREFIXES) or Path(norm(cwd)).name.startswith("wt-lane-"):
        return v(False, "a lane session: never end it")
    if name.startswith(FORGE_PREFIX):
        return v(False, "a forge job: only `forge stop` ends it")
    if state in ENDED_STATES:
        if s.get("kind") == "background":
            return v(True, f"it ended: `claude rm {s.get('id') or key}` clears it")
        return v(True, "it ended")
    if cwd and not os.path.isdir(cwd):
        return v(True, "its folder is gone")
    if key in held and state in IDLE_STATES:
        return v(True, f"idle in {held[key]}, which can go when the session closes")
    return v(False, state or "state not known")


def plan_sessions(facts: Facts, worktrees: list[Verdict]) -> list[Verdict]:
    held = {w.held_by: w.name for w in worktrees if w.held_by}
    return [classify_session(s, held) for s in facts.sessions or []]


# --- apply ------------------------------------------------------------------------


def _has_link(path: str) -> bool:
    """True when a symlink or a junction is anywhere inside `path`. It never follows one."""
    stack = [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    if e.is_symlink() or (hasattr(e, "is_junction") and e.is_junction()):
                        return True
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
        except OSError:
            return True  # cannot tell: treat it as a link, so nothing is deleted
    return False


def _rmtree_long(path: str) -> None:
    target = path
    if os.name == "nt":
        target = "\\\\?\\" + os.path.abspath(path).replace("/", "\\")
    shutil.rmtree(target, ignore_errors=True)


def _registered(path: str, cwd: str) -> bool | None:
    wts = list_worktrees(cwd)
    return None if wts is None else any(norm(w.path) == norm(path) for w in wts)


def remove_worktree(v: Verdict, facts: Facts, bash: str) -> tuple[bool, str]:
    """Run `worktree.sh remove <slug>`. Clear a long-path leftover only when git let it go."""
    root, slug = worktree_sh_args(v.name) or ("", "")
    env = {**os.environ, "METORITE_WT_ROOT": root}
    r = run([bash, str(WORKTREE_SH), "remove", slug], cwd=facts.here, timeout=WORKTREE_SH_TIMEOUT, env=env)
    if not os.path.exists(v.name):
        return True, "removed"
    tail = (r.out.strip() or r.err.strip()).splitlines()[-1:] or [f"exit {r.code}"]
    # A long Windows path can stay after git let the worktree go. Then
    # `git worktree remove` drops the registration and still exits non-zero
    # (measured: exit 255, folder left). So the registration decides, not the
    # exit code. A real refusal (a change, a link it cannot unlink) stops
    # worktree.sh before git runs, so git still lists the worktree.
    if _registered(v.name, facts.here) is not False:
        return False, f"worktree.sh did not remove it (exit {r.code}): {tail[0][:200]}"
    if _has_link(v.name):
        return False, "a link is still inside the leftover folder: delete it by hand"
    _rmtree_long(v.name)
    git("worktree", "prune", cwd=facts.here)
    return (not os.path.exists(v.name)), "removed (long-path leftover cleared)"


def apply_worktrees(verdicts: list[Verdict], facts: Facts, scan: bool, log) -> list[Verdict]:
    done: list[Verdict] = []
    prune = [v for v in verdicts if v.remove and v.action == "prune"]
    # `git worktree prune` drops EVERY registration whose folder is gone. So it
    # runs only when no worktree that stays (a lane, say) has lost its folder.
    if prune and any(not v.remove and not os.path.isdir(v.name) for v in verdicts):
        log("no prune: a worktree that stays has no folder either")
    elif prune and git("worktree", "prune", cwd=facts.here).code == 0:
        done += prune
        log(f"pruned {len(prune)} registrations whose folders are gone")
    bash = find_bash()
    for v in verdicts:
        if not (v.remove and v.action == "remove"):
            continue
        if bash is None:
            log("no Git Bash: worktree.sh cannot run, so no worktree was removed")
            break
        # Read the machine again just before the removal. Another session may
        # have started work in this folder since the plan.
        wt = next((w for w in list_worktrees(facts.here) or [] if norm(w.path) == norm(v.name)), None)
        if wt is None:
            log(f"skip {v.name}: another actor removed it")
            continue
        fresh = replace(facts, now=clock(), procs=process_scan() if scan else None, sessions=load_sessions())
        again = classify_worktree(wt, fresh)
        if not again.remove:
            log(f"skip {v.name}: {again.why}")
            continue
        ok, why = remove_worktree(v, facts, bash)
        log(f"{'removed' if ok else 'FAILED '} {v.name}: {why}")
        if ok:
            done.append(v)
    return done


def apply_local(verdicts: list[Verdict], cwd: str, log) -> list[Verdict]:
    done = []
    for v in verdicts:
        if not (v.kind == "local" and v.remove):
            continue
        cur = git("rev-parse", "--verify", "-q", f"refs/heads/{v.name}", cwd=cwd)
        if cur.code != 0 or cur.out.strip() != v.sha:
            log(f"skip branch {v.name}: it moved or is gone")
            continue
        r = git("branch", "-D", v.name, cwd=cwd)
        if r.code == 0:
            done.append(v)
        else:
            log(f"FAILED branch -D {v.name}: {r.err.strip()[:200]}")
    return done


def apply_remote(verdicts: list[Verdict], cwd: str, log, batch: int = REMOTE_BATCH) -> list[Verdict]:
    """Delete remote branches in batches. Stop at the first failed batch."""
    todo = [v for v in verdicts if v.kind == "remote" and v.remove]
    if not todo:
        return []
    live = git("ls-remote", "--heads", "origin", cwd=cwd, timeout=300)
    if live.code != 0:
        log("ls-remote failed: no remote branch was deleted")
        return []
    tips = {}
    for line in live.out.splitlines():
        sha, _, ref = line.partition("\t")
        tips[ref.strip().removeprefix("refs/heads/")] = sha.strip()
    ready = []
    for v in todo:
        if tips.get(v.name) == v.sha:
            ready.append(v)
        else:
            log(f"skip origin/{v.name}: its tip on the remote moved or is gone")
    done: list[Verdict] = []
    for i in range(0, len(ready), batch):
        chunk = ready[i:i + batch]
        r = git("push", "origin", "--delete", *[v.name for v in chunk], cwd=cwd, timeout=600)
        if r.code != 0:
            log(f"STOP: push --delete failed, so the sweep sent no more batches: {r.err.strip()[-300:]}")
            break
        done += chunk
    return done


# --- the stamp and the report ------------------------------------------------------


def stamp_path(common_dir: str) -> Path:
    """The stamp lives in the shared .git, so it is never a tracked file."""
    return Path(common_dir) / STAMP_NAME


def read_stamp(common_dir: str) -> dict:
    try:
        data = json.loads(stamp_path(common_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def summarize(facts: Facts, plan: list[Verdict], done: list[Verdict], applied: bool) -> dict:
    gone = {(v.kind, v.name) for v in done}
    left = [v for v in plan if v.remove and (v.kind, v.name) not in gone]

    def n(kinds: tuple[str, ...], rows: list[Verdict]) -> int:
        return sum(1 for v in rows if v.kind in kinds)

    prev = read_stamp(facts.common_dir)
    return {
        "version": 1,
        "checked_at": facts.now,
        "swept_at": facts.now if applied else prev.get("swept_at"),
        "applied": applied,
        "process_scan": facts.procs is not None,
        "sessions_known": facts.sessions is not None,
        "pr_state_known": facts.prs is not None,
        "can_go": {
            "worktrees": n(("worktree",), [v for v in left if v.action == "remove"]),
            "branches": n(("local", "remote"), left),
            "sessions": n(("session",), left),
        },
        "removed": {
            "worktrees": n(("worktree",), done),
            "local_branches": n(("local",), done),
            "remote_branches": n(("remote",), done),
        },
        "kept": {
            "worktrees": sum(1 for v in plan if v.kind == "worktree" and not v.remove),
            "branches": sum(1 for v in plan if v.kind in ("local", "remote") and not v.remove),
        },
    }


def write_stamp(common_dir: str, summary: dict) -> None:
    with contextlib.suppress(OSError):
        stamp_path(common_dir).write_text(json.dumps(summary, indent=1), encoding="utf-8")


def _section(title: str, rows: list[Verdict], go: str, stay: str, show: int, log) -> None:
    gone = [v for v in rows if v.remove]
    kept = [v for v in rows if not v.remove]
    log(f"{title}: {len(gone)} {go}, {len(kept)} {stay}")
    for v in gone[:show]:
        log(f"  go    {v.name}  ({v.why})")
    if len(gone) > show:
        log(f"  go    ... and {len(gone) - show} more")
    if len(kept) <= show:
        for v in kept:
            log(f"  stay  {v.name}  ({v.why})")
    else:
        for why, count in Counter(v.why for v in kept).most_common():
            log(f"  stay  {count:5d}  {why}")


def report(summary: dict, plan: list[Verdict], log=print) -> None:
    mode = "APPLY" if summary["applied"] else "dry run. Nothing was removed. Add --apply to remove the go rows"
    log(f"sweep: {mode}")
    if not summary["process_scan"]:
        log(f"process list: off, so a worktree must be idle {IDLE_HOURS_NO_SCAN:g} h")
    if not summary["sessions_known"]:
        log(f"session list: not known (claude agents failed), so a worktree must be idle {IDLE_HOURS_NO_SCAN:g} h")
    if not summary["pr_state_known"]:
        log("PR state: not known (gh failed), so every branch and worktree that needs it stays")
    _section("worktrees", [v for v in plan if v.kind == "worktree"], "can go", "stay", 200, log)
    _section("local branches", [v for v in plan if v.kind == "local"], "can go", "stay", 40, log)
    _section("remote branches", [v for v in plan if v.kind == "remote"], "can go", "stay", 40, log)
    _section("sessions", [v for v in plan if v.kind == "session"], "look done", "stay", 60, log)
    if summary["applied"]:
        r = summary["removed"]
        log(f"removed: {r['worktrees']} worktrees, {r['local_branches']} local branches, "
            f"{r['remote_branches']} remote branches")
    log("The sweep stops no process and ends no session. scripts/reaper.py stops left processes on a Linux box.")


# --- main -------------------------------------------------------------------------


def sweep(cwd: str, apply: bool, scan: bool, log=print) -> tuple[dict, list[Verdict]] | None:
    facts = gather(cwd, scan=scan)
    if facts is None:
        return None
    wts = list_worktrees(cwd) or []
    wt_plan = [classify_worktree(w, facts) for w in wts]
    sessions = plan_sessions(facts, wt_plan)
    done: list[Verdict] = []
    if apply:
        done += apply_worktrees(wt_plan, facts, scan, log)
        held = {w.branch for w in list_worktrees(cwd) or wts if w.branch}
    else:
        held = {v.branch for v in wt_plan if v.branch and not v.remove}
    branches = plan_branches(facts, held)
    if apply:
        done += apply_local(branches, facts.here, log)
        done += apply_remote(branches, facts.here, log)
    plan = wt_plan + branches + sessions
    summary = summarize(facts, plan, done, apply)
    write_stamp(facts.common_dir, summary)
    return summary, plan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="remove what passes every rule")
    ap.add_argument("--json", action="store_true", help="print the summary as JSON")
    ap.add_argument("--no-process-scan", action="store_true", help="no process list: the idle limit is 12 h")
    ap.add_argument("--repo", default=os.getcwd(), help="a checkout of the repo (default: the cwd)")
    args = ap.parse_args(argv)
    with contextlib.suppress(AttributeError, ValueError):
        sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]
    lines: list[str] = []
    log = lines.append if args.json else print
    got = sweep(args.repo, args.apply, not args.no_process_scan, log)
    if got is None:
        print("sweep: not inside a git checkout")
        return 2
    summary, plan = got
    if args.json:
        print(json.dumps({**summary, "log": lines, "items": [asdict(v) for v in plan]}, indent=1))
    else:
        report(summary, plan)
    return 0


if __name__ == "__main__":
    sys.exit(main())
