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
    uv run python scripts/sweep.py --mine             # keep the work of each other GitHub author
    uv run python scripts/sweep.py --include-closed   # the owner's choice only, see below

THE MERGED TEST is `reaper.merged_at_head`: a MERGED PR of the branch has the
tip as its head. `reaper.py` job 2 and `lane_release.py` step 6 use the same
function, so two rules never act on one tree. A PR that CLOSED without a merge
does not count: its work is only on GitHub's PR ref. Such a row stays, with the
reason "closed, not merged". `--include-closed` lets it go. `/sweep` and the
CLAUDE.md rule never pass that flag.

THE TIMER (`scripts/home_server/maint.py`, task 7210) passes `--mine`. Then a
worktree or a branch with a PR of another GitHub author stays, and so does each
one when the login of `gh` is not known. No person reads the list of a timer.

A WORKTREE goes only when every rule passes:
  1. It is not the primary checkout, not this checkout, not locked, and not a
     lane (`wt-lane-*`, `wt-gcp-*`, a branch `lane-*` or `gcp-*`). Its path is
     `<dir>/wt-<slug>`, so `scripts/worktree.sh remove <slug>` can remove it.
     No other worktree is inside it (the Agent tool makes them in
     `.claude/worktrees/`).
  2. Its `metorite-lane` owner file names no live lane, and no `lane-` or
     `gcp-` lane. A file that cannot be read keeps the tree.
  3. Its branch is not the head or base of an open PR. It passes the merged
     test, or HEAD has no commits of its own (HEAD is in origin/main).
  4. Its files are idle 2 h or more. The script reads the file times BEFORE
     `git status`, and runs `git status` with `--no-optional-locks`.
  5. `git status` shows no change, and no commit is on no remote.
  6. No process runs in it, and no open Claude session has its cwd in it. When
     the process list or the session list is not available, the idle limit is
     12 h. On Windows the process list has program paths and command lines but
     no cwd, so the session list is what sees an idle session.
  `git worktree lock <path>` keeps any tree, at every run.

A BRANCH (local or remote) goes only when:
  1. Its name is not protected (main, release, staging, `lane-*`, `gcp-*` and
     more), and no worktree that stays has it checked out.
  2. Its last commit, and each of its PRs, changed 24 h ago or more.
  3. It is not the head or base of an open PR.
  4. It passes the merged test, or its tip is in origin/main. A remote branch
     with no PR stays. A local branch with no PR goes only when its tip is in
     origin/main.

Just before the branch deletes, `--apply` reads the open PRs again. Just before
each remote batch, it reads the remote tips again, and each batch is atomic.

Every unknown keeps: a failed `gh`, a PR list as long as its limit, a failed
git call. A dry run changes nothing but the cache. The script stops no process:
`scripts/reaper.py` owns that job (CIV-16). It ends no session: it names the
sessions that look done, and `/sweep` tells the owner.

Fence: tests/unit/test_sweep.py (a fake git, gh, claude and clock).
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import reaper  # noqa: E402 - the path above first. The merged test and the /proc read live there

HOUR = 3600.0
IDLE_HOURS = 2.0
IDLE_HOURS_NO_SCAN = 12.0
# With --mine (the timer). A lane that did not write its owner file and works by
# `cd` shows in no list, and no person reads the plan. So a day must pass.
IDLE_HOURS_MINE = 24.0
BRANCH_MIN_AGE_HOURS = 24.0
# maint.py sets a long limit: the repo of the home box is on a slow disk.
GIT_TIMEOUT = float(os.environ.get("METORITE_GIT_TIMEOUT") or 120)
PR_LIMIT = 20000
OPEN_PR_LIMIT = 2000
REMOTE_BATCH = 100
WORKTREE_SH_TIMEOUT = 600
# maint.py stops the job at this Unix time. A removal that is stopped in the
# middle leaves a folder that no later pass can judge, so none starts near it.
REMOVAL_ROOM_S = 1800
BRANCH_ROOM_S = 1000  # one batch: an ls-remote of 300 s and a push of 600 s
STAMP_NAME = "metorite-sweep.json"
LANE_FILE = "metorite-lane"  # written by `worktree.sh new` (LANE-LIFE-2)
ORIGIN_MAIN = "refs/remotes/origin/main"
# Long-lived names. `origin/release` and `origin/staging` exist on this repo.
PROTECTED = frozenset({"main", "master", "HEAD", "release", "staging", "production", "gh-pages"})
LANE_BRANCH_PREFIXES = ("lane-", "wt-lane-", "gcp-", "wt-gcp-")
LANE_TREE_PREFIXES = ("wt-lane-", "wt-gcp-")
LANE_SESSION_PREFIXES = ("lane-", "gcp-")
FORGE_PREFIX = "forge-"
ENDED_STATES = frozenset({"stopped", "done", "completed", "exited", "failed"})
IDLE_STATES = frozenset({"idle"})
CLOSED_WHY = "closed, not merged"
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
    return run(["git", *args], cwd=cwd, timeout=max(timeout, GIT_TIMEOUT))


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
    author: str = ""  # the GitHub login. Empty: not known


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
    main_tips: set[str] = field(default_factory=set)  # branch tips that are in origin/main
    worktree_paths: list[str] = field(default_factory=list)  # every registered worktree
    include_closed: bool = False  # the owner's choice: a closed, unmerged PR counts as done
    mine: bool = False  # keep each row with a PR of another author
    me: str = ""  # the login of `gh`, with `mine` only. Empty: not known, so `mine` keeps every row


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
    closed: bool = False  # the reason is a PR that closed without a merge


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


def _gh_rows(fields: str, state: str, limit: int, cwd: str) -> list | None:
    r = run(["gh", "pr", "list", "--state", state, "--limit", str(limit), "--json", fields], cwd=cwd, timeout=900)
    if r.code != 0:
        return None
    try:
        rows = json.loads(r.out or "null")
    except ValueError:
        return None
    # A list as long as its limit may be cut, so it counts as unknown.
    return rows if isinstance(rows, list) and len(rows) < limit else None


def load_prs(cwd: str) -> PRs | None:
    """Every PR of the repo, in one `gh` call. None when gh fails or the list may be cut."""
    rows = _gh_rows("number,state,headRefName,headRefOid,baseRefName,updatedAt,author", "all", PR_LIMIT, cwd)
    if rows is None:
        return None
    prs = PRs({}, set())
    for row in rows:
        try:
            p = PR(int(row["number"]), str(row["state"]).upper(), str(row["headRefName"]),
                   str(row["headRefOid"]), str(row["baseRefName"]), _when(row.get("updatedAt", "")),
                   str((row.get("author") or {}).get("login") or ""))
        except (KeyError, TypeError, ValueError):
            return None
        prs.by_head.setdefault(p.head, []).append(p)
        if p.state == "OPEN":
            prs.open_refs.update((p.head, p.base))
    return prs


def load_open_refs(cwd: str) -> set[str] | None:
    """The heads and bases of the open PRs NOW. `--apply` reads them just before the branch deletes."""
    rows = _gh_rows("headRefName,baseRefName", "open", OPEN_PR_LIMIT, cwd)
    if rows is None:
        return None
    try:
        return {str(r[k]) for r in rows for k in ("headRefName", "baseRefName")}
    except (KeyError, TypeError):
        return None


def load_me(cwd: str) -> str:
    """The GitHub login of this machine. Empty when `gh` cannot say."""
    r = run(["gh", "api", "user", "--jq", ".login"], cwd=cwd, timeout=60)
    return r.out.strip() if r.code == 0 else ""


def other_author(branch: str, facts: Facts) -> str:
    """With `--mine`: why the work can be of another person, or ''. An unknown author is another person."""
    if not facts.mine:
        return ""
    from idle_work import PERSON_HEAD_RE  # the one list (engineering_practice.md 7b.11.4 rule 3)

    if PERSON_HEAD_RE.match(branch):
        return "a branch of another person (--mine)"
    if not facts.me:
        return "the GitHub login of this machine is not known (--mine)"
    plist = facts.prs.by_head.get(branch, []) if facts.prs and branch else []
    if any(p.author != facts.me for p in plist):
        return "a PR of another author (--mine)"
    return ""


def load_sessions(mine: bool = False) -> list[dict] | None:
    """The Claude sessions of this machine, ended ones too. None when `claude` is not here.

    With `mine`, an empty list is None too: a timer with another CLAUDE_CONFIG_DIR gets []."""
    r = run([shutil.which("claude") or "claude", "agents", "--json", "--all"], timeout=GIT_TIMEOUT)
    if r.code != 0:
        return None
    try:
        data = json.loads(r.out or "null")
    except ValueError:
        return None
    if isinstance(data, dict):
        data = data.get("agents")
    rows = [a for a in data if isinstance(a, dict)] if isinstance(data, list) else None
    return None if mine and not rows else rows


def process_scan() -> list[str] | None:
    """The cwds and command lines of the running processes. None when the list is not available.

    Linux: the reaper's /proc read (one seam). Windows: the program path and the
    command line of each process, because Windows gives no cwd. A refusal or a
    timeout gives None, and the idle limit goes to 12 h.
    """
    if os.path.isdir("/proc"):
        try:
            return sorted(reaper._busy_paths())
        except Exception:
            return None
    if os.name == "nt":
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "Get-CimInstance Win32_Process | ForEach-Object { $_.ExecutablePath; $_.CommandLine }"],
                timeout=90)
        lines = [ln.strip() for ln in r.out.splitlines() if ln.strip()]
        return lines if r.code == 0 and lines else None
    return None


def load_main_tips(cwd: str) -> set[str]:
    """Every local and remote branch tip that is in origin/main, in ONE git call. Empty on a failure."""
    r = git("for-each-ref", f"--merged={ORIGIN_MAIN}", "--format=%(objectname)",
            "refs/heads", "refs/remotes/origin", cwd=cwd, timeout=300)
    return {ln.strip() for ln in r.out.splitlines() if ln.strip()} if r.code == 0 else set()


def gather(cwd: str, scan: bool = True, include_closed: bool = False, mine: bool = False) -> Facts | None:
    top = git("rev-parse", "--show-toplevel", cwd=cwd)
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=cwd)
    wts = list_worktrees(cwd)
    if top.code or common.code or not wts:
        return None
    return Facts(
        now=clock(), here=norm(top.out.strip()), primary=norm(wts[0].path),
        common_dir=common.out.strip(), prs=load_prs(cwd),
        procs=process_scan() if scan else None, sessions=load_sessions(mine),
        main_tips=load_main_tips(cwd), worktree_paths=[w.path for w in wts],
        include_closed=include_closed, mine=mine, me=load_me(cwd) if mine else "",
    )


# --- the merged test ------------------------------------------------------------


def _in_main(tip: str, facts: Facts, cwd: str, exact: bool) -> bool:
    """Is `tip` in origin/main? A branch tip is in `main_tips` (exact). A worktree HEAD may need git."""
    if tip in facts.main_tips:
        return True
    return not exact and git("merge-base", "--is-ancestor", tip, ORIGIN_MAIN, cwd=cwd).code == 0


def merged_by(tip: str, branch: str, facts: Facts, cwd: str, exact: bool = False) -> tuple[bool, str, bool]:
    """(safe to remove, why, a closed-unmerged PR decides). One merged test: `reaper.merged_at_head`."""
    if not tip:
        return False, "no HEAD commit", False
    plist = (facts.prs.by_head.get(branch, []) if facts.prs and branch else [])
    merged = {p.head_oid: p for p in plist if p.state == "MERGED"}
    if reaper.merged_at_head(tip, branch, {branch: set(merged)}):
        return True, f"at the head of merged PR #{merged[tip].number}", False
    if _in_main(tip, facts, cwd, exact):
        return True, "no commits of its own (in origin/main)", False
    closed = next((p for p in plist if p.state == "CLOSED" and p.head_oid == tip), None)
    if closed is not None:
        if facts.include_closed:
            return True, f"at the head of PR #{closed.number} ({CLOSED_WHY}, --include-closed)", True
        return False, CLOSED_WHY, True
    if not plist:
        return False, "commits with no PR", False
    if merged:
        return False, "HEAD is not the head of its merged PR", False
    return False, "its PR is not merged", False


# --- sessions and lanes -----------------------------------------------------------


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


_NAMED: dict[tuple[str, int, int], set[bytes]] = {}


SESSION_ID_RE = re.compile(r"[\w-]+")
MOVED_S = 30 * 86400  # a lane that did not name its tree for a month does not work in it


def _named_trees(f: Path) -> set[bytes]:
    """The `wt-<slug>` names in the assistant records of one transcript. A file that did not change is read once."""
    st = f.stat()
    key = (str(f), st.st_size, st.st_mtime_ns)
    if key not in _NAMED:
        with f.open("rb") as lines:
            _NAMED[key] = {n.rstrip(b".") for ln in lines if b'"type":"assistant"' in ln
                           for n in re.findall(rb"wt-[\w.-]+", ln)}
    return _NAMED[key]


def origins(sid: str) -> list[str]:
    """The conversation, and each one that it is a copy of. A copy starts at the last compaction, so the
    older actions are in its origin only. Claude Code writes the origin in the state of the record."""
    out = [sid]
    while True:
        state = _claude_dir() / "jobs" / out[-1][:8] / "state.json"
        try:
            data = json.loads(state.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return out
        except ValueError as exc:
            raise OSError(f"{state} is not JSON") from exc
        older = str(data.get("copiedFromSessionId") or "") if isinstance(data, dict) else ""
        if not SESSION_ID_RE.fullmatch(older) or older in out:
            return out
        out.append(older)


def _claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def _transcripts(root: Path, sid: str) -> list[Path]:
    """Its own transcript, and the ones of its sub-agents."""
    return [*root.glob(f"*/{sid}.jsonl"), *root.glob(f"*/{sid}/subagents/**/*.jsonl")]


def named_by_a_live_session(path: str, sessions: list[dict] | None) -> str:
    """With --mine: why a live session keeps this tree, or ''. A session that works by `cd` shows in no
    cwd, and it can wait for days. So its own actions tell: an assistant record of its transcript that
    names the folder. A list that a tool printed is no such record, or one `git worktree list` would keep all."""
    if sessions is None:
        return "the session list is not known (--mine)"
    root, name = _claude_dir() / "projects", Path(path).name.encode()
    # The lane keeper moves the origin of a copied lane here (task 7141), and the copy names no origin.
    # It moves the transcript only. The ones of the sub-agents stay.
    moved = _claude_dir() / "switched-sessions"
    try:
        for f in [g for m in moved.glob("*/*.jsonl") for g in (m, *_transcripts(root, m.stem))]:
            if time.time() - f.stat().st_mtime < MOVED_S and name in _named_trees(f):
                return "a lane that continues in a copy worked in it (--mine)"
    except OSError:
        return "a moved transcript cannot be read (--mine)"
    running = read = False
    for s in sessions:
        if _session_state(s) in ENDED_STATES:
            continue
        sid = str(s.get("sessionId") or "")
        files, older = [], []
        try:
            if SESSION_ID_RE.fullmatch(sid):
                files = _transcripts(root, sid)
                older = [f for o in origins(sid)[1:] for f in _transcripts(root, o)]
            if any(name in _named_trees(f) for f in [*files, *older]):
                return f"the live session {_session_label(s)} works in it (--mine)"
        except OSError:
            return f"the transcript of the live session {_session_label(s)} cannot be read (--mine)"
        running, read = running or bool(s.get("pid")), read or bool(files)
    # One session with no transcript is new, or it runs on another machine. It protects no tree here.
    # When NONE has one, this looks in the wrong folder.
    return "no transcript of a live session was found (--mine)" if running and not read else ""


def lane_owner_reason(gitdir: Path, sessions: list[dict] | None) -> str:
    """Why the `metorite-lane` owner file keeps the tree, or ''. A lane `cd`s into a tree for
    each command, so no cwd shows it, and a fresh lane tree has no commits of its own."""
    try:
        owner = (gitdir / LANE_FILE).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""
    except OSError:
        return "its lane owner file cannot be read"
    if not owner:
        return ""
    if owner.startswith(LANE_SESSION_PREFIXES):
        return f"a lane worktree (owner {owner})"
    if sessions is None:
        return f"lane {owner} cannot be checked (no session list)"
    if any(str(s.get("name") or "") == owner and _session_state(s) not in ENDED_STATES for s in sessions):
        return f"lane {owner} is live"
    return ""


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


def reflog_time(p: Path) -> float:
    """The time of the last entry of a reflog. `git gc` writes each reflog again, so the
    time of the file says nothing. No file, or an empty one: 0. An entry that it cannot read: now."""
    try:
        lines = p.read_bytes().splitlines()
    except FileNotFoundError:
        return 0.0
    except OSError:
        return math.inf
    m = re.search(rb"> (\d+) [+-]\d{4}(\t|$)", lines[-1]) if lines else None
    return float(m[1]) if m else math.inf if lines else 0.0


def last_activity(path: str, gitdir: Path, cutoff: float) -> float | None:
    """The newest file time of a worktree. None when it cannot tell.

    ⚠️ Call it BEFORE `git status`. `git status` can write the index, and a
    fresh index time makes every worktree look active. The cheap marks come
    first. The time of each tracked file is read only when they are older
    than `cutoff`.
    """
    marks = [Path(path), Path(path) / ".dev_up" / "state", gitdir / "index", gitdir / "HEAD"]
    newest = max(reflog_time(gitdir / "logs" / "HEAD"), *(_mtime(m) for m in marks))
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
    """The reason a worktree stays from its name and registration, before any git call, or ''."""
    p, name = norm(wt.path), Path(wt.path).name
    if p == facts.primary:
        return "the primary checkout"
    if p == facts.here:
        return "this sweep runs here"
    if name.startswith(LANE_TREE_PREFIXES) or wt.branch.startswith(LANE_BRANCH_PREFIXES):
        return "a lane worktree"
    if wt.locked:
        return "locked"
    return ""


def _worktree_place(wt: Worktree, facts: Facts) -> str:
    """The reason a worktree stays from its path: its shape and what is inside it, or ''."""
    if worktree_sh_args(wt.path) is None:
        return "not a worktree.sh path (<dir>/wt-<slug>)"
    # Removing the outer tree deletes a nested one, and the outer `git status`
    # does not see the nested work (`.claude/worktrees/` is in .gitignore).
    if any(norm(o) != norm(wt.path) and _inside(o, wt.path) for o in facts.worktree_paths):
        return "another worktree is inside it"
    return ""


def _worktree_state(wt: Worktree, gitdir: Path, facts: Facts, limit: float) -> str:
    """The reason a worktree stays from its files, git and processes, or ''."""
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
    """The cheap rules first (names, PR state), so `git status` runs only for a candidate."""
    def v(remove: bool, why: str, **kw) -> Verdict:
        return Verdict("worktree", wt.path, remove, why, branch=wt.branch, sha=wt.head, **kw)

    why = _worktree_shape(wt, facts)
    if why:
        return v(False, why)
    if not os.path.isdir(wt.path):
        # The registration can be the only ref to an unpushed commit (a detached HEAD).
        if facts.mine:
            return v(False, "its folder is gone, and a timer drops no registration (--mine)")
        return v(True, "its folder is gone (git worktree prune)", action="prune")
    if wt.prunable:
        return v(False, "git marks it prunable, but its folder is here")
    gitdir = _gitdir(wt.path)
    why = _worktree_place(wt, facts) or ("no .git link" if gitdir is None else "")
    why = why or lane_owner_reason(gitdir, facts.sessions)  # type: ignore[arg-type]
    if why:
        return v(False, why)
    if facts.prs is None:
        return v(False, "PR state not known (gh failed)")
    if wt.branch and wt.branch in facts.prs.open_refs:
        return v(False, "head or base of an open PR")
    why = other_author(wt.branch, facts)
    if why:
        return v(False, why)
    ok, merged_why, closed = merged_by(wt.head, wt.branch, facts, wt.path)
    if not ok:
        return v(False, merged_why, closed=closed)
    # With no process list, or no session list, nothing sees an idle session
    # in the folder. So the limit is 12 h.
    known = facts.procs is not None and facts.sessions is not None
    limit = IDLE_HOURS_MINE if facts.mine else IDLE_HOURS if known else IDLE_HOURS_NO_SCAN
    why = _worktree_state(wt, gitdir, facts, limit)  # type: ignore[arg-type]
    if why:
        return v(False, why)
    s = live_session_in(wt.path, facts.sessions)
    if s is not None:
        return v(False, f"session {_session_label(s)} is open here", held_by=_session_key(s))
    why = named_by_a_live_session(wt.path, facts.sessions) if facts.mine else ""
    if why:
        return v(False, why)
    return v(True, merged_why, action="remove", closed=closed)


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
    """No git call: the merged test reads the PR list, and `main_tips` came from one call."""
    def v(remove: bool, why: str, closed: bool = False) -> Verdict:
        return Verdict(kind, name, remove, why, branch=name, sha=sha, closed=closed)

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
    why = other_author(name, facts)
    if why:
        return v(False, why)
    plist = facts.prs.by_head.get(name, [])
    if any((facts.now - p.updated) / HOUR < BRANCH_MIN_AGE_HOURS for p in plist):
        return v(False, "its PR changed less than 24 h ago")
    if kind == "remote" and not plist:
        return v(False, "no PR (a remote branch with no PR stays)")
    ok, why, closed = merged_by(sha, name, facts, facts.here, exact=True)
    return v(ok, why, closed)


def plan_branches(facts: Facts, held: set[str]) -> list[Verdict]:
    out: list[Verdict] = []
    logs = Path(facts.common_dir) / "logs" / "refs" / "heads"
    for name, sha, when in list_refs("refs/heads/", facts.here) or []:
        # The reflog time catches a local move (reset, rebase) that keeps an old commit.
        out.append(classify_branch("local", name, sha, max(when, reflog_time(logs / name)), facts, held))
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

    if name.startswith(LANE_SESSION_PREFIXES) or Path(norm(cwd)).name.startswith(LANE_TREE_PREFIXES):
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


def removal_time() -> float:
    """The seconds that one removal may take. 0: the job ends too soon to start one."""
    deadline = os.environ.get("METORITE_DEADLINE")
    if not deadline:
        return WORKTREE_SH_TIMEOUT
    left = float(deadline) - clock()
    return left - 60 if left >= REMOVAL_ROOM_S else 0


def branch_time_over(log) -> bool:
    deadline = os.environ.get("METORITE_DEADLINE")
    over = bool(deadline) and float(deadline) - clock() < BRANCH_ROOM_S
    if over:
        log("no time left for more branches: the next run goes on")
    return over


def remove_worktree(v: Verdict, facts: Facts, bash: str, limit: float = WORKTREE_SH_TIMEOUT) -> tuple[bool, str]:
    """Run `worktree.sh remove <slug>`. Clear a long-path leftover only when git let it go."""
    root, slug = worktree_sh_args(v.name) or ("", "")
    env = {**os.environ, "METORITE_WT_ROOT": root}
    r = run([bash, str(WORKTREE_SH), "remove", slug], cwd=facts.here, timeout=limit, env=env)
    if not os.path.exists(v.name):
        return True, "removed"
    tail = (r.out.strip() or r.err.strip()).splitlines()[-1:] or [f"exit {r.code}"]
    # A long Windows path can stay after git let the worktree go. Then
    # `git worktree remove` drops the registration and still exits non-zero
    # (measured: exit 255, folder left). So the registration decides, not the
    # exit code. A real refusal (a change, a link it cannot unlink) stops
    # worktree.sh before git runs, so git still lists the worktree. No
    # `git worktree prune` here: it would drop every registration whose folder
    # is gone, a lane's too, and git already dropped this one.
    if _registered(v.name, facts.here) is not False:
        return False, f"worktree.sh did not remove it (exit {r.code}): {tail[0][:200]}"
    if _has_link(v.name):
        return False, "a link is still inside the leftover folder: delete it by hand"
    _rmtree_long(v.name)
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
        wts = list_worktrees(facts.here) or []
        wt = next((w for w in wts if norm(w.path) == norm(v.name)), None)
        if wt is None:
            log(f"skip {v.name}: another actor removed it")
            continue
        fresh = replace(facts, now=clock(), procs=process_scan() if scan else None, sessions=load_sessions(facts.mine),
                        worktree_paths=[w.path for w in wts])
        again = classify_worktree(wt, fresh)
        if not again.remove:
            log(f"skip {v.name}: {again.why}")
            continue
        limit = removal_time()  # after the second look, which can take minutes on a slow disk
        if not limit:
            log("no time left for one more removal: the next run goes on")
            break
        ok, why = remove_worktree(v, facts, bash, limit)
        log(f"{'removed' if ok else 'FAILED '} {v.name}: {why}")
        if ok:
            done.append(v)
    return done


def apply_local(verdicts: list[Verdict], cwd: str, log, open_refs: set[str]) -> list[Verdict]:
    done = []
    for v in verdicts:
        if not (v.kind == "local" and v.remove):
            continue
        if v.name in open_refs:
            log(f"skip branch {v.name}: it became the head or base of an open PR")
            continue
        if branch_time_over(log):
            break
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


def _remote_tips(names: list[str], cwd: str) -> dict[str, str] | None:
    """The tips of these branches on the remote now, in one `ls-remote`. None on a failure."""
    r = git("ls-remote", "--heads", "origin", *[f"refs/heads/{n}" for n in names], cwd=cwd, timeout=300)
    if r.code != 0:
        return None
    tips = {}
    for line in r.out.splitlines():
        sha, _, ref = line.partition("\t")
        tips[ref.strip().removeprefix("refs/heads/")] = sha.strip()
    return tips


def apply_remote(verdicts: list[Verdict], cwd: str, log, open_refs: set[str],
                 batch: int = REMOTE_BATCH) -> list[Verdict]:
    """Delete remote branches in atomic batches. Stop at the first failed batch.

    Just before each batch, read the tips on the remote again, and keep a
    branch whose tip moved. A push with a lease would close the last gap, but
    plan-guard refuses every `--force*` push (an owner gate that no grant
    unlocks), so the batch is short and its re-read comes just before it.
    """
    todo = []
    for v in verdicts:
        if v.kind == "remote" and v.remove:
            if v.name in open_refs:
                log(f"skip origin/{v.name}: it became the head or base of an open PR")
            else:
                todo.append(v)
    done: list[Verdict] = []
    for i in range(0, len(todo), batch):
        if branch_time_over(log):
            break
        chunk = todo[i:i + batch]
        tips = _remote_tips([v.name for v in chunk], cwd)
        if tips is None:
            log("STOP: ls-remote failed, so the sweep sent no more batches")
            break
        ready = [v for v in chunk if tips.get(v.name) == v.sha]
        for v in chunk:
            if v not in ready:
                log(f"skip origin/{v.name}: its tip on the remote moved or is gone")
        if not ready:
            continue
        r = git("push", "--atomic", "origin", "--delete", *[v.name for v in ready], cwd=cwd, timeout=600)
        if r.code != 0:
            log(f"STOP: push --delete failed, so the sweep sent no more batches: {r.err.strip()[-300:]}")
            break
        done += ready
    return done


def apply_branches(branches: list[Verdict], cwd: str, log) -> list[Verdict]:
    """Read the open PRs again, then delete the local branches, then the remote ones."""
    if not any(v.remove for v in branches):
        return []
    open_refs = load_open_refs(cwd)
    if open_refs is None:
        log("the open PRs cannot be read again: no branch was deleted")
        return []
    return apply_local(branches, cwd, log, open_refs) + apply_remote(branches, cwd, log, open_refs)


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
        "include_closed": facts.include_closed,
        "process_scan": facts.procs is not None,
        "sessions_known": facts.sessions is not None,
        "pr_state_known": facts.prs is not None,
        "can_go": {
            "worktrees": n(("worktree",), [v for v in left if v.action == "remove"]),
            "branches": n(("local", "remote"), left),
            "sessions": n(("session",), left),
        },
        "closed_not_merged": {
            "worktrees": sum(1 for v in plan if v.kind == "worktree" and v.closed),
            "branches": sum(1 for v in plan if v.kind in ("local", "remote") and v.closed),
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
    closed = [v for v in plan if v.closed]
    state = "they can go (--include-closed)" if summary["include_closed"] else "they stay; only --include-closed lets them go"
    log(f"closed, not merged: {len(closed)} rows, and {state}")
    for v in closed[:40]:
        log(f"  {v.kind:8s} {v.name}")
    if summary["applied"]:
        r = summary["removed"]
        log(f"removed: {r['worktrees']} worktrees, {r['local_branches']} local branches, "
            f"{r['remote_branches']} remote branches")
    log("The sweep stops no process and ends no session. scripts/reaper.py stops left processes on a Linux box.")
    log("To keep a worktree at every run, lock it: git worktree lock --reason \"<why>\" <path>")


# --- main -------------------------------------------------------------------------


def sweep(cwd: str, apply: bool, scan: bool, log=print, include_closed: bool = False,
          mine: bool = False) -> tuple[dict, list[Verdict]] | None:
    facts = gather(cwd, scan=scan, include_closed=include_closed, mine=mine)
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
        done += apply_branches(branches, facts.here, log)
    plan = wt_plan + branches + sessions
    summary = summarize(facts, plan, done, apply)
    write_stamp(facts.common_dir, summary)
    return summary, plan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="remove what passes every rule")
    ap.add_argument("--json", action="store_true", help="print the summary as JSON")
    ap.add_argument("--no-process-scan", action="store_true", help="no process list: the idle limit is 12 h")
    ap.add_argument("--mine", action="store_true", help="keep each row with a PR of another GitHub author (the timer)")
    ap.add_argument("--include-closed", action="store_true",
                    help="the owner's choice: a PR closed without a merge counts as done. /sweep never passes it")
    ap.add_argument("--repo", default=os.getcwd(), help="a checkout of the repo (default: the cwd)")
    args = ap.parse_args(argv)
    with contextlib.suppress(AttributeError, ValueError):
        sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]
    lines: list[str] = []
    log = lines.append if args.json else print
    got = sweep(args.repo, args.apply, not args.no_process_scan, log, include_closed=args.include_closed, mine=args.mine)
    if got is None:
        print("sweep: not inside a git checkout")
        return 2
    summary, plan = got
    if args.json:
        print(json.dumps({**summary, "log": lines, "items": [asdict(v) for v in plan]}, indent=1))
    else:
        report(summary, plan)
    # A timer has no reader, so a pass that could not read the PRs is a failed pass.
    return 1 if args.mine and not summary["pr_state_known"] else 0


if __name__ == "__main__":
    sys.exit(main())
