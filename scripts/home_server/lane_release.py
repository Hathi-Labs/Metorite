#!/usr/bin/env python3
"""LANE-LIFE-2 (task 4630): give back the resources of ONE lane.

Spec: ``docs/home_box.md`` §3.11.4. Run it through ``lane_release.sh``::

    bash scripts/home_server/lane_release.sh <lane> [--dry-run]

It joins seams that exist, and adds no parallel system (§3.11.1):

- ``idle_work.Finder``: the worktree list, the facts of a worktree, the age of
  a transcript and the names of ``idle-keep.txt``. ``idle_work.trees_of_runs``
  maps an open run to its worktrees. ``idle_work.metorite_open_runs`` and
  ``idle_work.metorite_release`` read and release the runs (the one MCP client
  of the box).
- ``reaper.plan``: the merged test of a worktree. ``reaper.recheck_lane_process``
  and ``reaper.stop_process``: the stop of a left process, by pid and start time.
- ``landing_sweeper.Sweeper.held_by_merger``: a hand-over with no result line.
- ``scripts/dev_up.sh --down``, ``scripts/dev_db.sh --down`` and
  ``scripts/worktree.sh remove`` (never ``--force``) do each removal.

**The mode.** ``KEEPER_LIFE_MODE`` is ``on`` (it acts), ``dry`` (it prints each
act that it would do, and writes no file) or ``off`` (it refuses with exit 2).
§3.11.4 does not say what a run by hand reads with no mode, so an unset mode is
``dry``. Any other value is ``off``. ``--dry-run`` runs dry in each mode.

**The exit codes** (§3.11.4). 0: it freed all items. 1: some items stay, and
the log names each one with its reason. 2: a usage error, or the mode is
``off``. 3: it cannot read ``state.tsv``, ``claude agents``, ``/proc`` (when
``/proc`` exists) or the worktree list, and it changed nothing. A machine with no
``/proc`` skips the process step, says "skipped: no /proc on this machine" in the
output and in the log line, and does the stack step only (LANE-LIFE-5). It also skips the sets, the worktrees and the runs, since only /proc shows a live user, a premerge or a live session. 4: the lane is ``working``, a session of
the lane is ``busy``, ``premerge.sh`` runs in a worktree of the lane, or another
release of the lane holds the lock. It changed nothing.

Fence: ``tests/unit/test_lane_release.py``.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import os
import re
import socket
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import idle_work  # noqa: E402 - the path above first
import landing_sweeper  # noqa: E402
import reaper  # noqa: E402
from lane_keeper import busy_lanes, read_states  # noqa: E402

EXIT_FREED, EXIT_SOME_STAY, EXIT_USAGE, EXIT_UNREAD, EXIT_WORKING = 0, 1, 2, 3, 4
SKIP_PROCS = "skipped: no /proc on this machine"
LANE_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
SET_RE = re.compile(r"^metorite-scratch-(console|tenant)-s([1-9]|[12][0-9])$")
DEFAULT_SET_RE = re.compile(r"^metorite-scratch-(console|tenant)$")
#: The database of each scratch container: (user, database), as dev_db.sh starts them.
SET_DB = {"console": ("cc", "cc_platform"), "tenant": ("acb", "acb_tenant")}
CLIENTS_SQL = ("SELECT count(*) FROM pg_stat_activity "
               "WHERE backend_type = 'client backend' AND pid <> pg_backend_pid()")
LOCK_WAIT_S = 60.0
#: dev_db.sh touches a lease file of a slot set at each start. A younger lease keeps the set.
LEASE_S = 3600.0
RUN_STATUSES = ("in_progress", "awaiting", "created")
HANDOFF_LEFT = "The work of this run may not be finished. Its branch and its task comments hold what was done."
HANDOFF_NEXT = "Claim the task again, read its comments and its branch, and go on from there."


def mode_of(env: dict[str, str]) -> str:
    """``on``, ``dry`` or ``off``. Unset is ``dry``. Any other value is ``off``."""
    v = env.get("KEEPER_LIFE_MODE")
    if v is None or not v.strip():
        return "dry"
    v = v.strip().lower()
    return v if v in ("on", "dry") else "off"


def wt_root(env: dict[str, str], home: Path) -> str:
    """The worktree root of ``worktree.sh``: METORITE_WT_ROOT, else ~/wt (on Linux)."""
    return (env.get("METORITE_WT_ROOT") or str(home / "wt")).rstrip("/")


def _iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _plain(v: object) -> str:
    return str(v.get("untrusted_text") if isinstance(v, dict) else v or "")


def _inside(outer: str, inner: str) -> bool:
    outer = outer.rstrip("/")
    return inner == outer or inner.startswith(outer + "/")


def _clean(s: str) -> str:
    return re.sub(r"[\t\r\n]+", " ", s).strip()


@dataclass
class Release:
    """One release of one lane. Every outside call goes through a field, so a
    test swaps each one for a fake and no test touches the real machine."""

    lane: str
    repo: Path
    lanes_dir: Path
    projects: Path
    keep_file: Path
    wt_root: str
    mode: str  # "on" or "dry"
    #: The session id of the caller (CLAUDE_CODE_SESSION_ID, as worktree.sh
    #: reads it). It exempts only that one session of the lane: a self-release.
    self_session: str = ""
    #: The cwd of the caller. A self-release never removes the worktree that holds it.
    cwd: str = field(default_factory=os.getcwd)
    machine: str = field(default_factory=socket.gethostname)
    now: float = field(default_factory=time.time)
    runner: Callable[..., tuple[int, str]] = idle_work.run
    agents: Callable[[], list[dict] | None] = lambda: None
    open_runs: Callable[[], list[dict] | None] = idle_work.metorite_open_runs
    releaser: Callable[[str, dict], bool] = idle_work.metorite_release
    #: Every row of ps, or None when the machine has no /proc.
    procs: Callable[[], list[reaper.Proc] | None] = lambda: None
    #: False on a machine with no /proc (the PC). The process step then reports a skip (LANE-LIFE-5).
    has_proc: Callable[[], bool] = lambda: True
    uid: int | None = None
    self_pid: int = field(default_factory=os.getpid)
    start_of: Callable[[int], int | None] = reaper.proc_start
    cwd_of: Callable[[int], str | None] = reaper.read_cwd
    environ_of: Callable[[int], dict[str, str] | None] = reaper.read_environ
    stop: Callable[..., str] = reaper.stop_process
    busy_paths: Callable[[], set[str]] = lambda: set()
    merged_heads: Callable[[str], set[str]] | None = None
    #: The folder of the slot leases of dev_db.sh (METORITE_SCRATCH_LEASE_DIR).
    lease_dir: Path = field(default_factory=lambda: Path.home() / ".cache" / "metorite")
    out: Callable[[str], None] = print
    #: The pid of the caller's session in a self-release, else None.
    me_pid: int | None = None

    freed: dict[str, list[str]] = field(default_factory=lambda: {
        "worktrees": [], "stacks": [], "sets": [], "pids": [], "runs": []})
    refused: list[str] = field(default_factory=list)
    #: A skipped step. It shows in the log line and never changes the exit code.
    skipped: list[str] = field(default_factory=list)

    # -- small helpers -----------------------------------------------------

    def say(self, text: str) -> None:
        self.out(f"lane_release {self.lane}: {text}")

    def refuse(self, item: str, why: str) -> None:
        self.refused.append(f"{item}: {why}")
        self.say(f"keep {item} ({why})")

    def act(self, what: str) -> bool:
        """True when the mode lets the act run. Dry prints it and returns False."""
        if self.mode != "on":
            self.say(f"would {what}")
            return False
        self.say(what)
        return True

    def git(self, *args: str, cwd: Path) -> tuple[int, str]:
        return self.runner([*idle_work.GIT, *args], cwd, timeout=60)

    def lane_file(self, path: str) -> str:
        """The lane that ``worktree.sh new`` wrote for this worktree, or ""."""
        rc, out = self.git("rev-parse", "--git-path", "metorite-lane", cwd=Path(path))
        if rc != 0 or not out.strip():
            return ""
        f = Path(out.strip())
        f = f if f.is_absolute() else Path(path) / f
        try:
            return f.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    # -- the run -----------------------------------------------------------

    def read_inputs(self) -> tuple[int, tuple[str, str], list[dict], list[reaper.Proc]]:
        """(0 or an exit code, (the state of the lane, its session id), the agent rows, the ps rows)."""
        try:
            text = (self.lanes_dir / "state.tsv").read_text(encoding="utf-8")
        except OSError:
            self.say("cannot read state.tsv: nothing changed")
            return EXIT_UNREAD, ("", ""), [], []
        row = read_states(text).get(self.lane)
        if row is None:
            self.say("state.tsv has no row for this lane: nothing changed")
            return EXIT_UNREAD, ("", ""), [], []
        agents = self.agents()
        if agents is None:
            self.say("cannot read claude agents: nothing changed")
            return EXIT_UNREAD, ("", ""), [], []
        if not self.has_proc():
            # LANE-LIFE-5: the machine has no /proc at all. Only the process step skips.
            self.skip_procs()
            sid = next((f[5] for f in (ln.split("\t") for ln in text.splitlines())
                        if len(f) == 9 and f[0] == self.lane), "-")
            return 0, (row[0], sid), agents, []
        procs = self.procs()
        if procs is None or self.uid is None:
            self.say("cannot read /proc: nothing changed")
            return EXIT_UNREAD, ("", ""), [], []
        sid = next((f[5] for f in (ln.split("\t") for ln in text.splitlines())
                    if len(f) == 9 and f[0] == self.lane), "-")
        return 0, (row[0], sid), agents, procs

    def skip_procs(self) -> None:
        self.skipped.append(f"processes {SKIP_PROCS}")
        self.skipped.append(f"sets {SKIP_PROCS}")
        self.skipped.append(f"worktrees {SKIP_PROCS}")
        self.skipped.append(f"runs {SKIP_PROCS}")
        self.say(f"processes {SKIP_PROCS}")

    def gate(self, state: tuple[str, str], agents: list[dict], procs: list[reaper.Proc]) -> tuple[int, dict | None]:
        """Step 1: (EXIT_WORKING or 0, the session of the caller or None).

        A self-release: the caller's session id equals the id of a session of
        the lane, AND the pid of that session is in the ancestor chain of the
        release. Only then that ONE session does not refuse the release. A row
        with no pid, or a pid outside the chain, gives no exemption. Each other
        busy session refuses, by ``lane_keeper.busy_lanes`` (it also counts a
        busy fork whose transcript header names the lane). A `working` state
        refuses unless its session is the caller's."""
        sessions = [a for a in agents if isinstance(a, dict) and str(a.get("name") or "") == self.lane]
        chain = self.protected(procs)
        me = next((a for a in sessions if self.self_session
                   and str(a.get("sessionId") or "") == self.self_session
                   and isinstance(a.get("pid"), int) and a["pid"] in chain), None)
        if state[0] == "working" and (me is None or state[1] != self.self_session):
            self.say("state.tsv says working: nothing changed")
            return EXIT_WORKING, me
        rest = [a for a in agents if isinstance(a, dict) and a is not me]
        working = [a for a in sessions if a is not me and a.get("state") == "working"]
        if busy_lanes(rest, {self.lane}, self.projects) or working:
            self.say("a session of the lane is busy: nothing changed")
            return EXIT_WORKING, me
        if me is not None:
            self.say(f"a self-release by session {self.self_session}")
        return 0, me

    def run(self) -> int:
        rc, state, agents, procs = self.read_inputs()
        if rc:
            return rc
        # Step 1. Never during a turn of the lane.
        sessions = [a for a in agents if isinstance(a, dict) and str(a.get("name") or "") == self.lane]
        rc, me = self.gate(state, agents, procs)
        if rc:
            return rc
        self.me_pid = me["pid"] if me is not None else None
        live = {a["pid"] for a in sessions if isinstance(a.get("pid"), int) and self.start_of(a["pid"]) is not None}

        finder = idle_work.Finder(now=self.now, machine=self.machine, person=False, repo=self.repo,
                                  runner=self.runner, projects=self.projects, keep_file=self.keep_file,
                                  lanes_dir=self.lanes_dir, proc=True)
        # IDLE-0 rule 7: no act for a session in idle-keep.txt.
        keep = finder.names(self.keep_file)
        ids = {self.lane} | {str(a.get(k) or "") for a in sessions for k in ("sessionId", "id")}
        if keep & (ids - {""}):
            self.refuse("lane", "a session of the lane is in idle-keep.txt (IDLE-0 rule 7)")
            return self.finish()
        # IDLE-0 rule 2: no act on a session with a transcript record in the last hour.
        # The caller is active by definition, so rule 2 binds only the OTHER sessions.
        ages = [finder.transcript_age(str(a.get("sessionId") or ""))
                for a in sessions if a.get("sessionId") and a is not me]
        recent = any(age is not None and age < idle_work.RECENT_S for age in ages)

        trees = finder.worktrees()
        if not finder.trees_ok:
            self.say("cannot read git worktree list: nothing changed")
            return EXIT_UNREAD
        runs = self.open_runs()
        mine = None if runs is None else [r for r in runs if self.run_here(r) and _plain(r.get("agent_label")) == self.lane]
        others = None if runs is None else [r for r in runs if self.run_here(r) and _plain(r.get("agent_label")) != self.lane]
        ours = self.lane_trees(trees, mine, others, self.other_cwds(agents))

        protect = self.protected(procs)
        mine_cwds = {self.cwd}
        if self.me_pid is not None:
            protect |= self.protected(procs, self.me_pid) | self.descendants(procs, self.me_pid)
            mine_cwds |= {c for c in (self.cwd_of(self.me_pid), str(me.get("cwd") or "")) if c}
        if self.premerge_runs(procs, [t["path"] for t in ours], live, protect):
            self.say("premerge.sh runs in a worktree of the lane: nothing changed")
            return EXIT_WORKING

        # Step 2. The refusals of each worktree. Steps 3 to 5 apply only to a
        # worktree that step 6 would remove too: merged at its HEAD, no open PR.
        free = self.free_trees(finder, ours, mine_cwds if me is not None else set())
        paths = [t["path"] for t in free]

        # Step 5, the read pass first: a worktree with a refused or a protected
        # process keeps all its resources, before any stop of steps 3 and 4.
        if self.skipped:  # LANE-LIFE-5: no /proc, so no process is read or stopped
            plan, kept = [], set()
        else:
            plan, kept = self.classify_processes(paths, live, protect, recent)
        paths = [x for x in paths if x not in kept]
        kept |= self.stop_stacks(paths)  # step 3: a refused stack keeps its worktree
        paths = [x for x in paths if x not in kept]
        if self.skipped:  # LANE-LIFE-5: no /proc, so no live user of a set can be seen
            self.say(f"sets: {SKIP_PROCS}")
        else:
            self.remove_sets(paths, procs, protect)  # step 4
        plan = [x for x in plan if not any(_inside(k, x[3]) for k in kept)]
        kept |= self.stop_processes(plan, paths, live, protect)  # step 5, the signals
        if self.skipped:  # LANE-LIFE-5: no /proc, so a premerge or a live session is not seen
            self.say(f"worktrees: {SKIP_PROCS}")
            self.say(f"runs: {SKIP_PROCS}")
        else:
            self.remove_trees([t for t in free if t["path"] not in kept])  # step 6
            self.release_runs(mine, live | ({0} if me is not None else set()), recent)  # step 7
        return self.finish()  # step 8

    def run_here(self, r: dict) -> bool:
        return _plain(r.get("agent_host")) == self.machine and r.get("status") in RUN_STATUSES

    def other_cwds(self, agents: list[dict]) -> list[tuple[str, str]]:
        """(name, cwd) of each live session that is not of this lane."""
        out = []
        for a in agents:
            if not isinstance(a, dict) or str(a.get("name") or "") == self.lane:
                continue
            pid = a.get("pid")
            if not isinstance(pid, int) or self.start_of(pid) is None:
                continue
            name = str(a.get("name") or a.get("sessionId") or pid)
            out += [(name, c) for c in {self.cwd_of(pid), str(a.get("cwd") or "")} if c]
        return out

    def descendants(self, procs: list[reaper.Proc], pid: int) -> set[int]:
        kids: dict[int, list[reaper.Proc]] = {}
        for x in procs:
            kids.setdefault(x.ppid, []).append(x)
        return {d.pid for d in reaper._descendants(pid, kids, cap=100_000)}

    def free_trees(self, finder: idle_work.Finder, ours: list[dict], mine_cwds: set[str]) -> list[dict]:
        sweeper = landing_sweeper.Sweeper({"LANDING_SWEEPER_LANES": str(self.lanes_dir),
                                           "LANDING_SWEEPER_MCP_DISABLE": "1"})
        free: list[dict] = []
        for t in ours:
            why = self.tree_refusal(finder, sweeper, t)
            if not why and any(_inside(t["path"], c) for c in mine_cwds):
                why = "it holds the cwd of the caller (a self-release)"
            if not why:
                why = self.not_removable(t)
            if why:
                self.refuse(t["path"], why)
            else:
                free.append(t)
        return free

    def not_removable(self, t: dict) -> str:
        """Why step 6 would keep this worktree (an open PR, or not merged at its HEAD), or ""."""
        if t.get("open_prs"):
            return f"open PR {t['open_prs'][0]}: CI or a review still needs it"
        branch = t.get("branch") or ""
        rc, head = self.git("rev-parse", "HEAD", cwd=Path(t["path"]))
        heads = (self.merged_heads or (lambda b: reaper.merged_heads_of(b, self.repo)))(branch) if branch else set()
        t["head"], t["heads"] = (head.strip() if rc == 0 else ""), heads
        if not reaper.merged_at_head(t["head"], branch, {branch: heads}):
            return "its PR is not merged at its HEAD"
        return ""

    def lane_trees(self, trees: list[dict], mine: list[dict] | None, others: list[dict] | None,
                   other_cwds: list[tuple[str, str]]) -> list[dict]:
        """The worktrees of the lane (§3.11.2): its metorite-lane file names the
        lane, or an open run of the lane maps to it and no file names another lane.

        The file does not follow a hand-over. So a worktree stays when an open
        run of ANOTHER lane maps to it, or when a live session of another lane
        has its cwd in it. With no read of the runs, no worktree goes."""
        by_run = {t["path"] for t in idle_work.trees_of_runs(trees, mine or [])}
        by_other = {t["path"] for t in idle_work.trees_of_runs(trees, others or [])}
        ours: list[dict] = []
        for t in trees:
            if t.get("primary"):
                continue
            path = t["path"]
            owner = self.lane_file(path)
            if owner and owner != self.lane:
                if path in by_run:
                    self.refuse(path, f"its metorite-lane file names {owner}")
                continue
            if not (owner or path in by_run):
                continue
            if mine is None or others is None:
                self.refuse(path, "the runs cannot be read, so a hand-over cannot be ruled out")
            elif path in by_other:
                self.refuse(path, "an open run of another lane maps to it (a hand-over)")
            elif any(_inside(path, c) for _, c in other_cwds):
                name = next(n for n, c in other_cwds if _inside(path, c))
                self.refuse(path, f"session {name} of another lane works in it")
            else:
                ours.append(t)
        return ours

    def protected(self, procs: list[reaper.Proc], pid: int | None = None) -> set[int]:
        """`pid` (default: the release itself) and each of its ancestors."""
        by_pid = {p.pid: p for p in procs}
        pid = self.self_pid if pid is None else pid
        out = {pid}
        cur = by_pid.get(pid)
        while cur is not None and cur.ppid > 1 and cur.ppid not in out:
            out.add(cur.ppid)
            cur = by_pid.get(cur.ppid)
        if cur is not None:
            out.add(cur.ppid)
        return out

    def premerge_runs(self, procs: list[reaper.Proc], paths: list[str], live: set[int],
                      protect: set[int]) -> bool:
        """True when a premerge.sh of this user runs in a worktree of the lane (§3.5)."""
        for p in procs:
            if p.uid != self.uid or p.pid in protect or "premerge.sh" not in p.cmd:
                continue
            cwd = self.cwd_of(p.pid) or ""
            if any(_inside(path, cwd) for path in paths):
                return True
        return False

    def tree_refusal(self, finder: idle_work.Finder, sweeper: landing_sweeper.Sweeper, t: dict) -> str:
        """Why this worktree of the lane stays with all its resources, or ""."""
        facts = finder.tree_facts(t)
        if facts is None:
            return "it cannot be read"
        if "error" in facts:
            return facts["error"]
        if facts["dirty"]:
            return f"{facts['dirty']} uncommitted or untracked file(s)"
        if facts["unpushed"]:
            return f"{facts['unpushed']} commit(s) that no remote holds"
        branch = t.get("branch") or ""
        if idle_work.PERSON_HEAD_RE.match(branch):
            return "the branch of a person"
        if facts["idle"] < idle_work.RECENT_S:
            return "a file change in the last hour (IDLE-0 rule 2)"
        for pr in self.handover_prs(t["path"]):
            held = sweeper.held_by_merger(pr)
            if held:
                return f"PR {pr} is {held}"
        if branch:
            prs = self.prs_of(branch)
            if prs is None:
                return "gh cannot read its PRs"
            for pr in prs:
                author = pr.get("author") or {}
                login = str(author.get("login") or "") if isinstance(author, dict) else ""
                if login and idle_work.PERSON_AUTHOR_RE.search(login):
                    return f"PR {pr.get('number')} is by a person ({login})"
            t["open_prs"] = [p.get("number") for p in prs if p.get("state") == "OPEN"]
        return ""

    def handover_prs(self, path: str) -> list[int]:
        try:
            lines = (self.lanes_dir / "merge-bot-queue.tsv").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for ln in lines:
            f = ln.rstrip("\r").split("\t")
            if len(f) == 7 and f[2] == path and f[0].isdigit():
                out.append(int(f[0]))
        return sorted(set(out))

    def prs_of(self, branch: str) -> list[dict] | None:
        rc, out = self.runner(["gh", "pr", "list", "--head", branch, "--state", "all",
                               "--json", "number,state,author", "--limit", "20"], self.repo, timeout=60)
        if rc != 0:
            return None
        try:
            data = json.loads(out or "[]")
        except ValueError:
            return None
        return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else None

    # -- step 3: dev stacks --------------------------------------------------

    def stop_stacks(self, paths: list[str]) -> set[str]:
        """Step 3. Returns the worktrees whose stack stays: they keep all their resources."""
        kept: set[str] = set()
        for path in paths:
            rc, out = self.runner(["docker", "ps", "-a", "--filter", f"label=metorite.dev_up={path}",
                                   "--format", "{{.Names}}"], None, timeout=60)
            if rc != 0:
                self.refuse(f"stack of {path}", "docker ps failed")
                kept.add(path)
                continue
            names = [n for n in out.split() if n.startswith(reaper.STACK_PREFIX)]
            if not names:
                continue
            script = Path(path) / "scripts" / "dev_up.sh"
            if not script.is_file():
                self.refuse(f"stack of {path}", "the worktree has no scripts/dev_up.sh")
                kept.add(path)
                continue
            if not self.act(f"stop the dev stack of {path}: {' '.join(names)}"):
                continue
            rc, _ = self.runner(["bash", str(script), "--down"], Path(path), timeout=300)
            if rc == 0:
                self.freed["stacks"].append(path)
            else:
                self.refuse(f"stack of {path}", "dev_up.sh --down failed")
                kept.add(path)
        return kept

    # -- step 4: scratch sets ------------------------------------------------

    def remove_sets(self, paths: list[str], procs: list[reaper.Proc], protect: set[int]) -> None:
        rc, out = self.runner(["docker", "ps", "-a", "--format",
                               '{{.Names}}\t{{.Label "metorite.scratch_starter"}}\t{{.State}}'],
                              None, timeout=60)
        if rc != 0:
            self.refuse("scratch sets", "docker ps failed")
            return
        sets: dict[int, list[tuple[str, str, str, bool]]] = {}
        for ln in out.splitlines():
            name, _, rest = ln.partition("\t")
            starter, _, state = rest.partition("\t")
            starter = starter.strip()
            if DEFAULT_SET_RE.match(name):
                if starter and any(_inside(p, starter) for p in paths):
                    self.refuse(name, "the default set never goes")
                continue
            m = SET_RE.match(name)
            if m:
                sets.setdefault(int(m.group(2)), []).append(
                    (name, m.group(1), starter, state.strip() == "running"))
        for slot, members in sorted(sets.items()):
            starters = {s for _, _, s, _ in members if s}
            if not starters or not any(any(_inside(p, s) for p in paths) for s in starters):
                continue  # a set of another lane, or one that no label names
            if not all(any(_inside(p, s) for p in paths) for s in starters):
                self.refuse(f"set s{slot}", "another worktree started a part of it")
                continue
            lease = self.lease_age(slot)
            if lease is not None and lease < LEASE_S:
                self.refuse(f"set s{slot}", f"its lease is {lease / 60:.0f} min old (dev_db.sh ran)")
                continue
            users = self.set_users(slot, members, procs, protect)
            if users:
                self.refuse(f"set s{slot}", f"it has a user: {users}")
                continue
            if not self.act(f"remove scratch set s{slot}"):
                continue
            rc, _ = self.runner(["bash", str(self.repo / "scripts" / "dev_db.sh"), "--down"], self.repo,
                                timeout=120, env={"METORITE_SCRATCH_SLOT": str(slot)})
            if rc == 0:
                self.freed["sets"].append(f"s{slot}")
            else:
                self.refuse(f"set s{slot}", "dev_db.sh --down failed")

    def lease_age(self, slot: int) -> float | None:
        try:
            return self.now - (self.lease_dir / f"scratch-s{slot}.lease").stat().st_mtime
        except OSError:
            return None

    def set_users(self, slot: int, members: list[tuple[str, str, str, bool]],
                  procs: list[reaper.Proc], protect: set[int]) -> str:
        """The first user of a slot set, or "". Any doubt is a user."""
        ports = (str(5433 + 10 * slot), str(5434 + 10 * slot))
        port_re = re.compile(rf"(?:^|[:@=])(?:{ports[0]}|{ports[1]})(?:$|\D)")
        for p in procs:
            # A protected process (the release, the caller's session) is a user too.
            if p.uid != self.uid or p.pid <= 1:
                continue
            env = self.environ_of(p.pid)
            if env is None:
                if self.start_of(p.pid) is None:
                    continue  # it ended
                return f"pid {p.pid}, whose env cannot be read"
            if env.get("METORITE_SCRATCH_SLOT") == str(slot):
                return f"pid {p.pid} has METORITE_SCRATCH_SLOT={slot}"
            if any(port_re.search(v) for v in env.values()):
                return f"pid {p.pid} names a port of the set"
        for name, kind, _, running in members:
            if not running:
                continue
            user, db = SET_DB[kind]
            rc, out = self.runner(["docker", "exec", name, "psql", "-U", user, "-d", db, "-tAc", CLIENTS_SQL],
                                  None, timeout=60)
            n = out.strip()
            if rc != 0 or not n.isdigit():
                return f"pg_stat_activity of {name} cannot be read"
            if int(n) > 0:
                return f"{n} client(s) in pg_stat_activity of {name}"
        return ""

    # -- step 5: left processes ----------------------------------------------

    def classify_processes(self, paths: list[str], live: set[int], protect: set[int],
                           recent: bool) -> tuple[list[tuple[int, int, str, str]], set[str]]:
        """Step 5, the read pass. It runs BEFORE step 3 and sends no signal.

        Returns (the plan: pid, start, label, cwd) and the worktrees that keep a
        refused or a protected process. Such a worktree drops out of steps 3 to 6,
        so a test of another lane, or of the caller, keeps its stack and its set."""
        kept: set[str] = set()
        plan: list[tuple[int, int, str, str]] = []
        if not paths:
            return plan, kept
        procs = self.procs() or []
        for p in procs:
            cwd = self.cwd_of(p.pid) or ""
            here = {x for x in paths if _inside(x, cwd)}
            if not here:
                continue
            if p.uid != self.uid:
                self.refuse(f"pid {p.pid}", "a process of another user")
                kept |= here
                continue
            if p.pid in protect:
                # The release, its chain, or the caller's session: it stays, and so does its worktree.
                mine = self.me_pid is not None and self.me_pid in self.protected(procs, p.pid)
                self.refuse(f"pid {p.pid}", "a process of the caller's session (a self-release)" if mine
                            else "the release itself, or an ancestor of it")
                kept |= here
                continue
            start = self.start_of(p.pid)
            if start is None:
                continue
            ok, why = self.recheck(p.pid, start, live, paths, protect, procs)
            if ok and recent and why.startswith("under session"):
                ok, why = False, "its session wrote in the last hour (IDLE-0 rule 2)"
            if ok:
                plan.append((p.pid, start, reaper.command_label(p.cmd), cwd))
            else:
                self.refuse(f"pid {p.pid}", why)
                kept |= here
        # A process of a kept worktree stays with it.
        plan = [x for x in plan if not any(_inside(k, x[3]) for k in kept)]
        return plan, kept

    def stop_processes(self, plan: list[tuple[int, int, str, str]], paths: list[str], live: set[int],
                       protect: set[int]) -> set[str]:
        """Step 5, the signal pass. Each pid is read again just before its signal.
        Returns the worktrees that keep a process that changed."""
        kept: set[str] = set()
        for pid, start, label, cwd in plan:
            ok, why = self.recheck(pid, start, live, paths, protect, None)
            if not ok:
                self.refuse(f"pid {pid}", f"changed before the signal: {why}")
                kept |= {x for x in paths if _inside(x, cwd)}
                continue
            if not self.act(f"stop pid {pid} ({why}): {label}"):
                continue
            if self.stop(pid, start, log=self.say) != "gone":
                self.freed["pids"].append(str(pid))
        return kept

    def recheck(self, pid: int, start: int, live: set[int], paths: list[str], protect: set[int],
                procs: list[reaper.Proc] | None) -> tuple[bool, str]:
        rows = procs if procs is not None else (self.procs() or [])
        if self.me_pid is not None and self.me_pid in self.protected(rows, pid):
            return False, "a process of the caller's session (a self-release)"
        return reaper.recheck_lane_process(pid, start, live, paths, procs=rows, protect=protect, uid=self.uid,
                                           start_of=self.start_of, cwd_of=self.cwd_of,
                                           environ_of=self.environ_of)

    # -- step 6: merged worktrees --------------------------------------------

    def remove_trees(self, free: list[dict]) -> None:
        if not free:
            return
        busy = self.busy_paths()
        for t in free:
            path, branch = t["path"], t.get("branch") or ""
            if t.get("open_prs"):
                self.refuse(path, f"open PR {t['open_prs'][0]}: CI or a review still needs it")
                continue
            if "head" not in t and self.not_removable(t):
                continue
            env = reaper.Env(now=self.now, busy_paths=busy, merged_heads={branch: t["heads"]},
                             worktrees=[reaper.Worktree(Path(path), branch, t["head"], False, None, 0.0)])
            if not [a for a in reaper.plan(env) if a["act"] == "remove-worktree"]:
                busy_here = any(_inside(path, b) for b in busy)
                self.refuse(path, "a process works in it" if busy_here else "its PR is not merged at its HEAD")
                continue
            if not path.startswith(self.wt_root + "-"):
                self.refuse(path, f"it is not under the worktree root {self.wt_root}")
                continue
            slug = path[len(self.wt_root) + 1:]
            if not self.act(f"remove the merged worktree {path}"):
                continue
            rc, out = self.runner(["bash", str(self.repo / "scripts" / "worktree.sh"), "remove", slug], self.repo,
                                  timeout=300, env={"METORITE_WT_ROOT": self.wt_root})
            if rc == 0:
                self.freed["worktrees"].append(path)
            else:
                self.refuse(path, f"worktree.sh refused: {_clean(out)[-160:]}")

    # -- step 7: runs --------------------------------------------------------

    def release_runs(self, mine: list[dict] | None, live: set[int], recent: bool) -> None:
        if mine is None:
            self.refuse("runs", "the runs cannot be read (no Metorite token)")
            return
        if not mine:
            return
        if live:
            # A self-release lands here too: the caller releases its own run (lane rule 12).
            self.say("a live session releases its own runs (lane rule 12)")
            return
        if recent:
            self.refuse("runs", "the session wrote in the last hour (IDLE-0 rule 2)")
            return
        done = (f"lane_release.sh gave back the resources of {self.lane} on {self.machine}. "
                f"The session of the lane has no process.")
        for r in mine:
            rid = str(r.get("id") or "")
            if not rid or not self.act(f"release run {rid}"):
                continue
            handoff = {"done": done, "left": HANDOFF_LEFT, "next": HANDOFF_NEXT, "to": {"lane": self.lane}}
            try:
                ok = bool(self.releaser(rid, handoff))
            except Exception:  # a failed release is reported, never raised
                ok = False
            if ok:
                self.freed["runs"].append(rid)
            else:
                self.refuse(f"run {rid}", "the release failed")

    # -- step 8: the log -----------------------------------------------------

    def finish(self) -> int:
        cols = [",".join(self.freed[k]) or "-" for k in ("worktrees", "stacks", "sets", "pids", "runs")]
        refused = "; ".join(_clean(r) for r in [*self.refused, *self.skipped]) or "-"
        line = "\t".join([_iso(self.now), self.lane, "FREED", *cols, refused])
        if self.mode == "on":
            self.lanes_dir.mkdir(parents=True, exist_ok=True)
            with (self.lanes_dir / "release.log").open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        else:
            self.say(f"dry run, no file written. The log line would be: {line}")
        return EXIT_SOME_STAY if self.refused else EXIT_FREED


@contextlib.contextmanager
def lane_lock(lanes_dir: Path, lane: str, wait_s: float = LOCK_WAIT_S):
    """Hold ``~/lanes/release-<lane>.lock``. Yields False when another release holds it."""
    import fcntl  # Linux only, as the release is

    lanes_dir.mkdir(parents=True, exist_ok=True)  # mode on only: dry takes no lock
    with (lanes_dir / f"release-{lane}.lock").open("a", encoding="utf-8") as fh:
        deadline = time.monotonic() + wait_s
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    yield False
                    return
                time.sleep(1)
        try:
            yield True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def read_agents(claude: str = "claude") -> list[dict] | None:
    rc, out = idle_work.run([claude, "agents", "--json"], None, timeout=60)
    try:
        data = json.loads(out) if rc == 0 else None
    except ValueError:
        return None
    if isinstance(data, dict):
        data = data.get("agents")
    return data if isinstance(data, list) else None


def read_procs() -> list[reaper.Proc] | None:
    if not idle_work.has_proc() or not hasattr(os, "getuid"):
        return None
    rows = reaper._ps()
    return rows or None


def main(argv: list[str] | None = None, *, env: dict[str, str] | None = None, **fakes) -> int:
    env = dict(os.environ) if env is None else env
    ap = argparse.ArgumentParser(prog="lane_release.sh", description=__doc__.splitlines()[0])
    ap.add_argument("lane")
    ap.add_argument("--dry-run", action="store_true", help="print each act, do none")
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return EXIT_USAGE
    if not LANE_RE.match(args.lane):
        print(f"lane_release: not a lane name: {args.lane!r}")
        return EXIT_USAGE
    mode = mode_of(env)
    if mode == "off":
        print("lane_release: KEEPER_LIFE_MODE is off, so it does nothing (home_box.md §3.11.9)")
        return EXIT_USAGE
    if args.dry_run:
        mode = "dry"
    home = Path(env.get("HOME") or Path.home())
    kw: dict = {
        "lane": args.lane, "repo": idle_work.REPO, "lanes_dir": idle_work.LANES_DIR,
        "projects": idle_work.PROJECTS, "keep_file": idle_work.KEEP_FILE,
        "wt_root": wt_root(env, home), "mode": mode, "agents": read_agents, "procs": read_procs, "has_proc": idle_work.has_proc,
        "uid": os.getuid() if hasattr(os, "getuid") else None, "busy_paths": reaper._busy_paths,
        "self_session": (env.get("CLAUDE_CODE_SESSION_ID") or "").strip(),
    }
    kw.update(fakes)
    kw.setdefault("lease_dir", Path(env.get("METORITE_SCRATCH_LEASE_DIR") or home / ".cache" / "metorite"))
    rel = Release(**kw)
    # Dry writes no file: no ~/lanes folder and no lock file.
    lock = lane_lock(rel.lanes_dir, rel.lane) if rel.mode == "on" else contextlib.nullcontext(True)
    with lock as got:
        if not got:
            rel.say("another release of this lane holds the lock: nothing changed")
            return EXIT_WORKING
        return rel.run()


if __name__ == "__main__":
    sys.exit(main())
