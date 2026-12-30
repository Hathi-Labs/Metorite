#!/usr/bin/env python3
"""IDLE-1 and IDLE-2 (tasks 4216, 4217): find the idle work on ONE machine,
report it, and save an idle worktree to a rescue ref.

Spec: ``project-docs/specs/engineering_practice.md`` §7b.11 (IDLE-0, task 4204).

**What it reports.** One TSV line for each item, in this form::

    <UTC time>\t<machine>\t<state>\twould\t<target>\t<task>\t<reason>

- S1: a worktree with uncommitted files, idle more than 6 h.
- S2: a worktree with commits that no remote holds, idle more than 6 h.
- S3: a pushed local branch with no PR, its last commit older than 24 h.
- S4: a session idle more than 12 h whose worktree holds no S1 to S3 item.
- S5: a run of this machine past its lease, whose session is gone. It needs a
  Metorite token. With none, the report says so in one line.
- RESCUE: a rescue ref on origin (``refs/heads/rescue/*/*``), with its task.
  IDLE-5 decides S6 (a person) or S7 (a box lane).
- LBB-3 and REAPER: one summary line each, for the states those tools own.

**The actions.** S1 and S2 (IDLE-2) save the worktree to a rescue ref
(§7b.11.3) and change nothing in it: no file, no index, no branch. See
``Rescuer``. S6 and S7 (IDLE-5) route each rescued item with a task: a NOTE and a
task comment for its landing lane, or one daily digest comment for another
person on the task. See ``Router``. S4 and S5 (IDLE-4) stop an idle session and release its runs, or
release a run whose lease ended (``holder_free``) or that is stranded, and
whose session is gone, each with a handoff. See
``Stopper``. S3 (IDLE-3) opens a draft PR for the branch, with a ``Task:``
line and a ``Rescue: no review`` line, at most ``MAX_DRAFTS`` in one run. It
pushes nothing. See ``Drafter``. ``IDLE_WORK_MODE`` is ``off`` (the default: it exits 0 and runs
nothing), ``dry``, or ``apply:<states>``. ``--apply S1,S2`` does the same as
the mode. A state whose slice is not built stays dry, and the run says so.
``--dry-run`` runs dry whatever the mode is.

**What it never reads.** No file content, no secret, except the secret check
of a save, which reads the added lines and reports only the file name. A target is a path, a
branch or a session name. It reads one machine, and the report holds only
that machine (7b.11.4 rule 6).

**Windows.** A check that needs ``/proc`` (the reaper) is skipped, and the
report says so. Git, ``gh`` and ``claude`` work the same on Git Bash.

Fence: ``tests/unit/test_idle_work.py``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOME = Path(os.environ.get("HOME", "~")).expanduser()
HERE = Path(__file__).resolve().parent


def _load_secret_shapes():
    """The one credential list, loaded by its path. ``secret_shapes.py`` is stdlib
    only, and this skips the package ``__init__`` (structlog), so the script runs
    on plain Python (§7b.11.5)."""
    import importlib.util
    path = HERE.parent / "packages" / "acb_common" / "acb_common" / "secret_shapes.py"
    spec = importlib.util.spec_from_file_location("_idle_secret_shapes", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod.looks_like_secret


looks_like_secret = _load_secret_shapes()

REPO = Path(os.environ.get("IDLE_WORK_REPO", str(HOME / "Metorite")))
LANES_DIR = Path(os.environ.get("KEEPER_LANES_DIR", str(HOME / "lanes")))
PROJECTS = Path(os.environ.get("IDLE_WORK_PROJECTS", str(HOME / ".claude" / "projects")))
KEEP_FILE = Path(os.environ.get("IDLE_WORK_KEEP", str(HOME / ".claude" / "idle-keep.txt")))

DIRTY_IDLE_S = 6 * 3600
BRANCH_IDLE_S = 24 * 3600
SESSION_IDLE_S = 12 * 3600
#: Never touch, never even report as idle, what changed in the last hour (rule 2).
RECENT_S = 3600
BOX_HOST = "metorite-home"

#: 7b.11.4 rule 3: another person's branch. merge_bot.sh holds PROTECTED_HEAD_RE.
PERSON_HEAD_RE = re.compile(r"^(ishaan-|auto-revert/)")
PROTECTED_HEAD_RE = re.compile(r"^(main|master|release|release/.*|green/.*|HEAD)$")
SHORT_ID_RE = re.compile(r"\bmt-([0-9a-f]{8})\b")
#: The states whose action is built. IDLE-3 to IDLE-5 add the others.
BUILT_ACTIONS = frozenset({"S1", "S2", "S3", "S4", "S5", "S6", "S7"})
#: The most draft PRs one run opens (IDLE-3). A backlog drains over several
#: runs, so one pass never floods the repo or the reviewers' lists.
#: Each draft starts a pr-check run, so the default is small.
try:
    MAX_DRAFTS = max(0, int(os.environ.get("IDLE_WORK_MAX_DRAFTS", "2")))
except ValueError:
    MAX_DRAFTS = 0  # a bad value opens nothing
#: Two failed creates in a row stop the drafts of this run (gh is down, or a token lacks scope).
MAX_DRAFT_FAILURES = 2
#: The branch name form the GitHub App links to a task (``github_autolink._BRANCH_SHORT_RE``).
#: A draft opens only for such a name, so it is linked to its task on creation.
LINKED_BRANCH_RE = re.compile(r"(?:^|[/_-])mt-[0-9a-f]{8}(?=$|[/_-])")
#: 7b.11.4 rule 3, for a branch with no PR: a commit author who is another person.
PERSON_AUTHOR_RE = re.compile(os.environ.get("IDLE_WORK_PERSON_AUTHORS", r"ishaan"), re.I)
RESCUE_PREFIX = "refs/heads/rescue/"
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
#: File names that hold a credential by their name alone. A rescue stops on them.
SECRET_NAME_RE = re.compile(
    r"(?:^|/)(?:\.env(?:\.[^/]*)?|[^/]*\.(?:pem|key|p12|pfx|jks|keystore)|id_(?:rsa|ed25519|ecdsa)|"
    r"credentials\.json|\.netrc|\.npmrc|\.pypirc)$")

Runner = Callable[..., tuple[int, str]]
#: A cold worktree can take minutes in ``git status``. One that passes this
#: limit gets an UNKNOWN line, never an action.
STATUS_TIMEOUT_S = float(os.environ.get("IDLE_WORK_STATUS_TIMEOUT_S", "60"))
#: Worktrees read at once.
JOBS = int(os.environ.get("IDLE_WORK_JOBS", "8"))
#: Every git read goes through this. ``--no-optional-locks`` keeps a read from
#: refreshing the index of a worktree, so the finder writes no file there.
GIT = ["git", "--no-optional-locks"]


def run(argv: list[str], cwd: Path | None = None, timeout: float = 120,
        env: dict[str, str] | None = None) -> tuple[int, str]:
    """Run one command. A missing tool or a timeout is a failure, never a raise.

    A timeout returns 124, as ``timeout(1)`` does. *env* is added to the
    environment of this process."""
    try:
        res = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False,
                             env={**os.environ, **env} if env else None,
                             encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return 124, ""
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return res.returncode, res.stdout


def has_proc() -> bool:
    return os.name != "nt" and Path("/proc").is_dir()


def _iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _h(s: float) -> str:
    return f"{s / 3600:.0f} h"


class Finder:
    """One dry pass over one machine. Every outside call goes through ``self.run``."""

    def __init__(self, *, now: float, machine: str, person: bool, repo: Path = REPO,
                 runner: Runner = run, gh: str = "gh", claude: str = "claude",
                 projects: Path = PROJECTS, keep_file: Path = KEEP_FILE,
                 lanes_dir: Path = LANES_DIR, proc: bool | None = None,
                 runs_reader: Callable[[], list[dict] | None] | None = None,
                 open_runs_reader: Callable[[], list[dict] | None] | None = None,
                 releaser: Callable[[str, dict], bool] | None = None,
                 task_reader: Callable[[str], dict | None] | None = None,
                 commenter: Callable[[str, str], bool] | None = None,
                 member: str = ""):
        self.now, self.machine, self.person, self.repo = now, machine, person, repo
        self.run, self.gh, self.claude = runner, gh, claude
        self.projects, self.keep_file, self.lanes_dir = projects, keep_file, lanes_dir
        self.proc = has_proc() if proc is None else proc
        self.runs_reader = runs_reader
        #: IDLE-4: the open runs of this member (status in_progress or awaiting),
        #: and the release of one run with a handoff. None: no Metorite token.
        self.open_runs_reader = open_runs_reader
        self.releaser = releaser
        #: IDLE-5: a task by its short id (id, project_id, assignees), a task
        #: comment, and the email of the box member. None: no Metorite token.
        self.task_reader = task_reader
        self.commenter = commenter
        self.member = member.lower()
        self.lines: list[tuple[str, str, str, str]] = []
        #: The index of each line whose action ran ("did" in the report).
        self.did: set[int] = set()
        #: S1 and S2 worktrees, by path: the worktree, its task and its line indexes.
        self.tree_items: dict[str, dict] = {}
        #: S3 branches, by name: the tip on origin, its task and its line index.
        self.branch_items: dict[str, dict] = {}
        #: Branches that a worktree on this machine has checked out, with the
        #: seconds since that worktree last changed (None: unknown, so busy).
        self.checked_out: dict[str, float | None] = {}
        #: S4 sessions and S5 runs, for the actions of IDLE-4.
        self.session_items: dict[str, dict] = {}
        self.run_items: dict[str, dict] = {}
        #: IDLE-5: the rescued items (rescue refs and IDLE-3 drafts) with a task,
        #: and their routes (state, item).
        self.rescued: list[tuple[str, str]] = []
        self.route_items: list[tuple[str, dict]] = []
        #: False when ``git worktree list`` failed: then no draft opens (the
        #: live-worktree guard of IDLE-3 has nothing to read).
        self.trees_ok = True

    def add(self, state: str, target: str, task: str | None, reason: str) -> None:
        clean = lambda v: re.sub(r"[\t\r\n]", " ", v)  # noqa: E731 - one line, one field
        self.lines.append((state, clean(target), clean(task or "-"), clean(reason)))

    def git(self, *args: str, cwd: Path | None = None, timeout: float = 120,
            env: dict[str, str] | None = None) -> tuple[int, str]:
        if env:
            return self.run([*GIT, *args], cwd or self.repo, timeout=timeout, env=env)
        return self.run([*GIT, *args], cwd or self.repo, timeout=timeout)

    # ── worktrees: S1, S2 ───────────────────────────────────────────────────

    def worktrees(self) -> list[dict]:
        rc, out = self.git("worktree", "list", "--porcelain")
        if rc != 0:
            self.trees_ok = False
            self.add("ERROR", str(self.repo), None, "git worktree list failed")
            return []
        trees, cur = [], {}
        for line in [*out.splitlines(), ""]:
            if not line.strip():
                if cur.get("path") and not cur.get("bare"):
                    trees.append(cur)
                cur = {}
                continue
            key, _, val = line.partition(" ")
            if key == "worktree":
                cur["path"] = val
            elif key == "HEAD":
                cur["head"] = val
            elif key == "branch":
                cur["branch"] = val.removeprefix("refs/heads/")
            elif key == "detached":
                cur["branch"] = None
            elif key == "bare":
                cur["bare"] = True
        if trees:
            trees[0]["primary"] = True
        return trees

    def tree_facts(self, wt: dict) -> dict | None:
        """Dirty files, unpushed commits and the last change of one worktree.

        It runs in a worker thread, so it never calls ``self.add``. A failure
        comes back as ``{"error": reason}``."""
        path = Path(wt["path"])
        if not path.is_dir():
            return None
        rc, status = self.git("status", "--porcelain", cwd=path, timeout=STATUS_TIMEOUT_S)
        if rc == 124:
            return {"error": f"git status ran past {STATUS_TIMEOUT_S:.0f} s: state unknown"}
        if rc != 0:
            return {"error": "git status failed"}
        files = [ln[3:].split(" -> ")[-1].strip('"') for ln in status.splitlines() if len(ln) > 3]
        times = []
        for f in files:
            try:
                times.append((path / f).stat().st_mtime)
            except OSError:
                continue
        rc, head_t = self.git("log", "-1", "--format=%ct", cwd=path)
        if rc == 0 and head_t.strip().isdigit():
            times.append(float(head_t.strip()))
        rc, cnt = self.git("rev-list", "--count", "HEAD", "--not", "--remotes", cwd=path)
        if rc != 0 or not cnt.strip().isdigit():
            return {"error": "git rev-list failed"}  # 0 would say that every commit is safe
        unpushed = int(cnt.strip())
        last = max(times) if times else 0.0
        return {"dirty": len(files), "unpushed": unpushed, "idle": self.now - last}

    def find_trees(self) -> set[str]:
        """S1 and S2. Returns the paths that hold an item, for S4."""
        held: set[str] = set()
        trees = self.worktrees()
        with ThreadPoolExecutor(max_workers=max(1, JOBS)) as pool:
            all_facts = list(pool.map(self.tree_facts, trees))
        for wt, facts in zip(trees, all_facts, strict=True):
            if wt.get("branch"):
                self.checked_out[wt["branch"]] = (
                    facts["idle"] if facts and "error" not in facts else None)
            if facts is None:
                continue
            if "error" in facts:
                held.add(wt["path"])  # unknown: never stop its session
                self.add("UNKNOWN", wt["path"], None, facts["error"])
                continue
            if facts["idle"] < RECENT_S:
                # Rule 2. The 6 h limits below hold it too. This line keeps it
                # when a later slice lowers a limit.
                continue
            task = self.task_of(wt.get("branch") or "", Path(wt["path"]))
            note = "primary checkout, report only" if wt.get("primary") else ""
            item = {"wt": wt, "task": task, "lines": []}
            if facts["dirty"] and facts["idle"] > DIRTY_IDLE_S:
                held.add(wt["path"])
                item["lines"].append(len(self.lines))
                self.add("S1", wt["path"], task, " ".join(filter(None, [
                    f"{facts['dirty']} uncommitted file(s), idle {_h(facts['idle'])}", note])))
            if facts["unpushed"] and facts["idle"] > DIRTY_IDLE_S:
                held.add(wt["path"])
                item["lines"].append(len(self.lines))
                self.add("S2", wt["path"], task, " ".join(filter(None, [
                    f"{facts['unpushed']} commit(s) on no remote, idle {_h(facts['idle'])}", note])))
            if item["lines"]:
                self.tree_items[wt["path"]] = item
        return held

    def task_of(self, branch: str, cwd: Path | None = None, rev: str = "HEAD") -> str | None:
        """The ``mt-`` short id of the branch name, else of the commit at *rev*.

        For a worktree, *rev* is its HEAD in *cwd*. For a branch with no
        worktree, *rev* is the branch itself, never the HEAD of the checkout."""
        m = SHORT_ID_RE.search(branch)
        if m:
            return f"mt-{m.group(1)}"
        rc, msg = self.git("log", "-1", "--format=%B", rev, "--", cwd=cwd)
        m = SHORT_ID_RE.search(msg) if rc == 0 else None
        return f"mt-{m.group(1)}" if m else None

    # ── branches: S3 ────────────────────────────────────────────────────────

    def find_branches(self) -> None:
        rc, remote = self.git("ls-remote", "--heads", "origin")
        if rc != 0:
            self.add("ERROR", "origin", None, "git ls-remote failed")
            return
        on_origin = {ln.split("\t")[1].removeprefix("refs/heads/"): ln.split("\t")[0]
                     for ln in remote.splitlines() if "\t" in ln}
        # Every PR head, paged. A list capped at the newest N counts an older
        # PR as no PR (metorite-78, 2026-11-28: about 2975 PRs exist).
        rc, prs = self.run([self.gh, "api", "--paginate",
                            "repos/{owner}/{repo}/pulls?state=all&per_page=100",
                            "--jq", ".[].head.ref"], self.repo, timeout=600)
        with_pr = set(prs.split()) if rc == 0 else None
        if with_pr is None:
            self.add("ERROR", "gh pr list", None, "cannot read the PR list, S3 skipped")
            return
        # A branch that main already holds needs no PR (a direct merge).
        rc, merged_out = self.git("for-each-ref", "--merged=origin/main", "--format=%(refname:short)", "refs/heads")
        merged = set(merged_out.split()) if rc == 0 else set()
        rc, local = self.git("for-each-ref", "--format=%(refname:short)", "refs/heads")
        if rc != 0:
            self.add("ERROR", "local branches", None, "git for-each-ref failed, S3 skipped")
            return
        for name in local.split():
            if (name not in on_origin or name in with_pr or name in merged or name.startswith("rescue/")
                    or PROTECTED_HEAD_RE.match(name) or PERSON_HEAD_RE.match(name)):
                continue
            # The age of the ORIGIN tip, never of the local ref: another machine
            # may go on with the branch, and a fetch moves only origin/<name>.
            rc, t = self.git("log", "-1", "--format=%ct", on_origin[name], "--")
            if rc != 0 or not t.strip().isdigit():
                self.add("UNKNOWN", name, None, "pushed, no PR, and its origin tip is not fetched here")
                continue
            age = self.now - float(t)
            if age > BRANCH_IDLE_S:
                task = self.task_of(name, rev=on_origin[name])
                self.branch_items[name] = {"sha": on_origin[name], "task": task, "line": len(self.lines)}
                self.add("S3", name, task, f"pushed, no PR, last commit {_h(age)} ago")

    # ── sessions: S4 ────────────────────────────────────────────────────────

    def agents(self) -> list[dict] | None:
        rc, out = self.run([self.claude, "agents", "--json"], None, timeout=60)
        try:
            data = json.loads(out) if rc == 0 else None
        except ValueError:
            data = None
        if isinstance(data, dict):
            data = data.get("agents")
        return data if isinstance(data, list) else None

    def transcript_age(self, session_id: str) -> float | None:
        for p in self.projects.glob(f"*/{session_id}.jsonl"):
            return self.now - p.stat().st_mtime
        return None

    def names(self, path: Path) -> set[str]:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return set()
        return {ln.split("#", 1)[0].strip() for ln in text.splitlines()} - {""}

    def find_sessions(self, held: set[str], agents: list[dict] | None) -> None:
        if agents is None:
            self.add("ERROR", "claude agents", None, "cannot read the sessions, S4 skipped")
            return
        keeper = self.names(self.lanes_dir / "keeper-lanes.txt")
        keep = self.names(self.keep_file)
        for a in agents:
            sid, name = str(a.get("sessionId") or ""), str(a.get("name") or a.get("id") or "")
            age = self.transcript_age(sid) if sid else None
            if age is None or age < SESSION_IDLE_S:
                continue
            if any(str(a.get("cwd") or "").startswith(p) for p in held):
                continue  # its worktree holds unsaved work: S1 or S2 first
            why = [f"idle {_h(age)}"]
            blocked = True
            if name in keep:
                why.append("in idle-keep.txt: never stopped")
            elif name in keeper:
                why.append("keeper lane: never stopped")
            elif self.person:
                why.append("a person's machine: report only")
            else:
                blocked = False
            if name and not blocked:
                self.session_items[name] = {"sid": sid, "short": str(a.get("id") or ""),
                                            "cwd": str(a.get("cwd") or ""), "line": len(self.lines)}
            self.add("S4", name or sid, None, ", ".join(why))

    # ── runs: S5 ────────────────────────────────────────────────────────────

    def find_runs(self, agents: list[dict] | None) -> None:
        runs = self.runs_reader() if self.runs_reader else None
        if runs is None:
            self.add("S5", "-", None, "skipped: no Metorite token on this machine")
            return
        live = {str(a.get("name") or "") for a in agents or []}

        def plain(v: object) -> str:
            return str(v.get("untrusted_text") if isinstance(v, dict) else v or "")

        for r in runs:
            if plain(r.get("agent_host")) != self.machine:
                continue
            # SW-124 (FM 10): read the lease from holder_free, never from
            # state. ``stale`` means five quiet minutes, and a live agent
            # can be quiet. A gateway before SW-123 sends no holder_free,
            # so only a stranded run is selected then.
            if not (r.get("stranded") or r.get("holder_free") is True):
                continue
            label = plain(r.get("agent_label"))
            if label and label in live:
                continue  # its session lives: the run sweep nudges it
            self.run_items[str(r.get("id"))] = {"label": label, "line": len(self.lines)}
            self.add("S5", str(r.get("id")), str(r.get("task_id") or "-"),
                     f"past its lease, session {label or 'unknown'} is gone")

    # ── rescue refs ─────────────────────────────────────────────────────────

    def find_rescues(self) -> None:
        rc, out = self.git("ls-remote", "origin", "refs/heads/rescue/*")
        if rc != 0:
            self.add("ERROR", "origin", None, "cannot list the rescue refs")
            return
        refs = [ln.split("\t") for ln in out.splitlines() if "\t" in ln]
        if not refs:
            return
        self.git("fetch", "-q", "origin", "+refs/heads/rescue/*:refs/remotes/origin/rescue/*")
        for sha, ref in refs:
            name = ref.removeprefix("refs/heads/")
            task = self.rescue_task(sha)
            self.add("RESCUE", name, task, "routed below (S6 or S7)" if task else "no task found: report only")
            if task:
                self.rescued.append((name, task))

    def find_drafts(self) -> None:
        """The open draft PRs that IDLE-3 opened (title ``Rescue: <head> (mt-...)``)."""
        rc, out = self.run([self.gh, "pr", "list", "--state", "open", "--limit", "300",
                            "--json", "number,title,isDraft"], self.repo, timeout=300)
        try:
            prs = json.loads(out) if rc == 0 else []
        except ValueError:
            prs = []
        for pr in prs if isinstance(prs, list) else []:
            title = str(pr.get("title") or "")
            m = SHORT_ID_RE.search(title)
            if pr.get("isDraft") and title.startswith("Rescue: ") and m:
                self.rescued.append((f"PR #{pr.get('number')}", f"mt-{m.group(1)}"))

    def lane_projects(self) -> dict[str, str]:
        """``~/lanes/lane-projects.tsv``: project id TAB lane. A lane that is not on
        keeper-lanes.txt is dropped, with an ERROR line (fenced in the tests)."""
        keeper = self.names(self.lanes_dir / "keeper-lanes.txt")
        out: dict[str, str] = {}
        path = self.lanes_dir / "lane-projects.tsv"
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return out
        for ln in lines:
            ln = ln.split("#", 1)[0].strip()
            if not ln:
                continue
            project, _, lane = (x.strip() for x in ln.partition("\t"))
            if not project or not lane:
                continue
            if lane not in keeper:
                self.add("ERROR", str(path), None, f"lane {lane} is not on keeper-lanes.txt: ignored")
                continue
            out[project] = lane
        return out

    def route(self) -> None:
        """S6 and S7 for each rescued item with a task (7b.11.2, metorite-78 2026-11-29).

        1. S7 when the task has an ``agent:<lane>`` assignee: that lane.
        2. Else S7 when ``lane-projects.tsv`` maps the task's project: that lane.
        3. Else S6 when an assignee is a person who is not the box member.
        4. Else the item stays in the digest of the report, with no question."""
        if not self.rescued:
            return
        if self.task_reader is None:
            self.add("S6", "-", None, "skipped: no Metorite token on this machine, so no task to read")
            return
        lanes = self.lane_projects()
        for target, short in self.rescued:
            task = self.task_reader(short)
            if not task:
                self.add("DIGEST", target, short, "the task cannot be read")
                continue
            assignees = [str(a) for a in task.get("assignees") or []]
            agent = next((a.split(":", 1)[1] for a in assignees if a.startswith("agent:")), None)
            lane = agent or lanes.get(str(task.get("project_id") or ""))
            item = {"target": target, "short": short, "task_id": str(task.get("id") or ""),
                    "line": len(self.lines)}
            if lane:
                item["lane"] = lane
                self.route_items.append(("S7", item))
                self.add("S7", target, short, f"landing lane {lane}"
                         + (" (its agent: assignee)" if agent else " (lane-projects.tsv)"))
                continue
            # With no box member known, every person might be the box member: no S6.
            people = [a for a in assignees if "@" in a and a.lower() != self.member] if self.member else []
            if people:
                item["person"] = people[0]
                self.route_items.append(("S6", item))
                self.add("S6", target, short, f"ask {people[0]} (in the daily digest)")
            else:
                self.add("DIGEST", target, short, "no lane and no other person: report only")

    def rescue_task(self, sha: str) -> str | None:
        """The task through the source branch, never the ref name (7b.11.3)."""
        rc, msg = self.git("log", "-1", "--format=%B", sha)
        m = SHORT_ID_RE.search(msg) if rc == 0 else None
        if m:
            return f"mt-{m.group(1)}"
        # Only a branch whose TIP is the parent commit. A branch that only
        # contains it shares history, and names some other task.
        rc, out = self.git("for-each-ref", f"--points-at={sha}^", "--format=%(refname:short)", "refs/remotes")
        for ln in out.splitlines() if rc == 0 else []:
            if "rescue/" in ln:
                continue
            m = SHORT_ID_RE.search(ln)
            if m:
                return f"mt-{m.group(1)}"
        return None

    # ── the states that other tools own (7b.11.1) ───────────────────────────

    def find_delegated(self) -> None:
        sweep = self.lanes_dir / "landing-sweeper.tsv"
        try:
            rows = [ln.split("\t") for ln in sweep.read_text(encoding="utf-8").splitlines() if ln]
        except OSError:
            rows = []
        if rows:
            last = rows[-1][0][:13]  # the hour of its last run
            acts = [r for r in rows if r[0].startswith(last) and len(r) > 3 and r[3] != "SKIP"]
            self.add("LBB-3", str(sweep), None, f"{len(acts)} PR action(s) in its last run")
        else:
            self.add("LBB-3", str(sweep), None, "no sweeper report on this machine")
        if not self.proc:
            self.add("REAPER", "scripts/reaper.py", None, "skipped: no /proc on this machine (Windows)")
            return
        # The reaper's own dry run takes more than 10 minutes on the box, so
        # this pass does not run it. The line points to the tools that own
        # left processes and merged worktrees (7b.12).
        self.add("REAPER", "scripts/reaper.py", None,
                 "owns left processes and stacks: see python scripts/reaper.py --dry-run. "
                 "scripts/sweep.py owns merged worktrees")

    # ── the pass ────────────────────────────────────────────────────────────

    def scan(self) -> list[tuple[str, str, str, str]]:
        held = self.find_trees()
        self.find_branches()
        agents = self.agents()
        self.find_sessions(held, agents)
        self.find_runs(agents)
        self.find_rescues()
        self.find_drafts()
        self.route()
        self.find_delegated()
        return self.lines

    def report(self) -> list[str]:
        stamp = _iso(self.now)
        return [f"{stamp}\t{self.machine}\t{s}\t{'did' if i in self.did else 'would'}\t{t}\t{k}\t{r}"
                for i, (s, t, k, r) in enumerate(self.lines)]

    # ── actions ─────────────────────────────────────────────────────────────

    def apply(self, states: set[str]) -> None:
        """Run the built action of each named state on the items of the scan."""
        if states & {"S1", "S2"}:
            rescuer = Rescuer(self)
            for path, item in self.tree_items.items():
                mine = [i for i in item["lines"] if self.lines[i][0] in states]
                if mine:
                    rescuer.save(path, item, mine)
        if "S3" in states:
            drafter = Drafter(self)
            for name, item in sorted(self.branch_items.items()):
                drafter.open(name, item)
        if states & {"S6", "S7"}:
            Router(self).act(states)
        if states & {"S4", "S5"}:
            stopper = Stopper(self)
            if "S4" in states:
                for name, item in sorted(self.session_items.items()):
                    stopper.stop(name, item)
            if "S5" in states:
                for run_id, item in sorted(self.run_items.items()):
                    stopper.release_stale(run_id, item)


class Router:
    """IDLE-5: act on the routes of :meth:`Finder.route`.

    S7 writes one NOTE for the landing lane in ``~/lanes/merge-queue.log`` and
    one comment on the task, once for each TASK, for all its items. S6 sends each person ONE
    digest a day: a single task comment that names them (an ``@`` mention
    rings their bell) and lists all their items. ``ask_on_task`` asks only
    the member of the connection, so it cannot reach another person. The
    state file ``~/lanes/idle-routed.json`` keeps what was sent, so a run never
    repeats an item, and never sends a second digest to a person on one day.
    Fence: ``tests/unit/test_idle_work.py``."""

    def __init__(self, finder: Finder):
        self.f = finder
        self.path = finder.lanes_dir / "idle-routed.json"
        self.day = dt.datetime.fromtimestamp(finder.now, dt.UTC).strftime("%Y-%m-%d")
        try:
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.state = {}
        if not isinstance(self.state, dict):
            self.state = {}
        for key in ("s7", "s6"):
            if not isinstance(self.state.get(key), dict):
                self.state[key] = {}

    def save(self) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps(self.state, indent=1, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self.path)  # a crash mid-write never leaves half a file
        except OSError:
            self.f.add("ERROR", str(self.path), None, "cannot write the routing state")

    def note(self, i: int, text: str, *, did: bool = False) -> None:
        s, t, k, r = self.f.lines[i]
        self.f.lines[i] = (s, t, k, f"{r}; {text}")
        if did:
            self.f.did.add(i)

    def act(self, states: set[str]) -> None:
        if self.f.commenter is None:
            return
        if "S7" in states:
            by_task: dict[str, list[dict]] = {}
            for state, item in self.f.route_items:
                if state == "S7":
                    by_task.setdefault(item["task_id"], []).append(item)
            for _task_id, items in sorted(by_task.items()):
                self.land(items)
        if "S6" in states:
            by_person: dict[str, list[dict]] = {}
            for state, item in self.f.route_items:
                if state == "S6":
                    by_person.setdefault(item["person"], []).append(item)
            for person, items in sorted(by_person.items()):
                self.digest(person, items)
        self.save()

    def land(self, items: list[dict]) -> None:
        """ONE comment and ONE NOTE for a task, for all its items, and never a second."""
        first = items[0]
        task_id, lane = first["task_id"], first["lane"]
        if task_id in self.state["s7"]:
            for it in items:
                self.note(it["line"], f"already sent to {lane} on {self.state['s7'][task_id]}")
            return
        listed = ", ".join(it["target"] for it in items)
        text = (f"{lane}: rescued work on your task {first['short']}: {listed}. Take it over and "
                "land it, or close it (scripts/idle_work.py, IDLE-5).")
        if not self.f.commenter(task_id, text):
            for it in items:
                self.note(it["line"], "not sent: the task comment failed")
            return
        line = f"NOTE\tidle_work ({self.f.machine})\t{_iso(self.f.now)}: FOR {lane}: {text}\n"
        try:
            with open(self.f.lanes_dir / "merge-queue.log", "a", encoding="utf-8") as fh:
                fh.write(line)
        except OSError:
            for it in items:
                self.note(it["line"], "task comment sent, the NOTE failed")
            return
        self.state["s7"][task_id] = self.day
        for it in items:
            self.note(it["line"], f"sent to {lane}", did=True)

    def digest(self, person: str, items: list[dict]) -> None:
        sent = self.state["s6"].get(person)
        if sent == self.day:
            for it in items:
                self.note(it["line"], f"digest to {person} already sent today")
            return
        body = (f"@{person}, idle work holds {len(items)} rescued item(s) on your tasks. "
                "Take each over, or say to close it:\n"
                + "".join(f"- {it['target']} (task {it['short']})\n" for it in items)
                + "\n(scripts/idle_work.py, IDLE-5: one digest a day.)")
        if not self.f.commenter(items[0]["task_id"], body):
            for it in items:
                self.note(it["line"], "not sent: the digest comment failed")
            return
        self.state["s6"][person] = self.day
        for it in items:
            self.note(it["line"], f"in today's digest to {person}", did=True)


#: The handoff that every release of IDLE-4 carries (a run is released only with one).
STOP_HANDOFF = {
    "done": "The session of this run was idle for more than 12 hours, with nothing "
            "unsaved in its worktree, so scripts/idle_work.py (IDLE-4) stopped it.",
    "left": "The work of this run may not be finished. Its branch and its task comments hold what was done.",
    "next": "Claim the task again, read its comments and its branch, and go on from there.",
}
GONE_HANDOFF = {
    "done": "The session of this run is gone and the run was past its lease, so "
            "scripts/idle_work.py (IDLE-4) released it.",
    "left": "The work of this run may not be finished. Its branch and its task comments hold what was done.",
    "next": "Claim the task again, read its comments and its branch, and go on from there.",
}


class Stopper:
    """IDLE-4: stop an idle session (S4) and release its runs, or release a
    run whose lease ended (``holder_free``) or that is stranded, and whose
    session is gone (S5). Each release carries a handoff.

    The finder already left out a keeper lane (rule 4), a session in
    ``idle-keep.txt`` (rule 7), a person's machine and a session whose
    worktree holds S1 or S2 work. Just before a stop it reads again: the
    session is still idle and not working, its worktree changed nothing in the
    last hour (rule 2) and can be read, and its runs can be read. The session
    is read by its id, never by its name, and a name that two sessions share
    stops nothing. Its worktrees come from its open runs' tasks (a session's
    cwd is the primary checkout on the box), and a session with no mapped
    worktree is not stopped. Any doubt leaves the session running. The session stops first, then each run is
    released: a run whose release fails becomes S5 for the next pass.
    Fence: ``tests/unit/test_idle_work.py``."""

    def __init__(self, finder: Finder):
        self.f = finder
        self._agents: list[dict] | None = None
        self._open: list[dict] | None = None

    def note(self, i: int, text: str, *, did: bool = False) -> None:
        s, t, k, r = self.f.lines[i]
        self.f.lines[i] = (s, t, k, f"{r}; {text}")
        if did:
            self.f.did.add(i)

    def fresh_agents(self) -> list[dict] | None:
        if self._agents is None:
            self._agents = self.f.agents()
        return self._agents

    def open_runs(self) -> list[dict] | None:
        if self._open is None and self.f.open_runs_reader is not None:
            self._open = self.f.open_runs_reader()
        return self._open

    def release(self, run_id: str, handoff: dict) -> bool:
        if not self.f.releaser or not all(handoff.get(k) for k in ("done", "left", "next")):
            return False
        try:
            return bool(self.f.releaser(run_id, handoff))
        except Exception:  # a failed release is reported, never raised
            return False

    def stop(self, name: str, item: dict) -> None:
        i = item["line"]
        if not item["short"] or not item["sid"]:
            return self.note(i, "not stopped: no session id")
        agents = self.fresh_agents()
        if agents is None:
            return self.note(i, "not stopped: the sessions cannot be read again")
        # By its session id, never by name: an old and a new session can share one.
        now_a = next((a for a in agents if str(a.get("sessionId") or "") == item["sid"]), None)
        if now_a is None:
            return self.note(i, "not stopped: the session cannot be read again")
        if sum(1 for a in agents if str(a.get("name") or "") == name) > 1:
            return self.note(i, "not stopped: another session here has the same name, "
                                "so its runs cannot be told apart")
        if str(now_a.get("state") or "") == "working":
            return self.note(i, "not stopped: it is working now")
        age = self.f.transcript_age(item["sid"])
        if age is None or age < SESSION_IDLE_S:
            return self.note(i, "not stopped: its transcript changed since the scan")
        runs = self.open_runs()
        if runs is None:
            return self.note(i, "not stopped: its runs cannot be read")
        mine = [r for r in runs
                if _plain(r.get("agent_host")) == self.f.machine and _plain(r.get("agent_label")) == name
                and r.get("status") in ("in_progress", "awaiting", "created")]
        why = self.trees_block(mine)
        if why:
            return self.note(i, f"not stopped: {why}")
        rc, _ = self.f.run([self.f.claude, "stop", item["short"]], None, timeout=60)
        if rc != 0:
            return self.note(i, "not stopped: claude stop failed")
        failed = [r for r in mine if not self.release(str(r.get("id")), STOP_HANDOFF)]
        tail = f", {len(mine) - len(failed)} run(s) released with a handoff"
        if failed:
            tail += f", {len(failed)} release(s) failed (S5 next pass)"
        self.note(i, "stopped" + tail, did=True)

    def trees_block(self, runs: list[dict]) -> str | None:
        """Why the worktrees of these runs stop the stop, or None when all are safe.

        A session's cwd is the primary checkout on the box, so the map goes
        through the task of each open run, to the worktrees whose branch name
        carries that task's short id. No mapped worktree is a reason too."""
        trees = trees_of_runs(self.f.worktrees(), runs)
        if not trees:
            return "no worktree here maps to its runs' tasks"
        for t in trees:
            facts = self.f.tree_facts(t)
            if not facts or "error" in facts:
                return f"worktree {t['path']} cannot be read"
            if facts["idle"] < RECENT_S:
                return f"worktree {t['path']} changed in the last hour (rule 2)"
            if facts["dirty"] or facts["unpushed"]:
                return f"worktree {t['path']} holds unsaved work (S1 or S2 first)"
            if t["branch"] in self.f.branch_items:
                return f"branch {t['branch']} has no PR (S3 first)"
        return None

    def release_stale(self, run_id: str, item: dict) -> None:
        i = item["line"]
        live = {str(a.get("name") or "") for a in self.fresh_agents() or []}
        if self.fresh_agents() is None or (item["label"] and item["label"] in live):
            return self.note(i, "not released: its session lives, or the sessions cannot be read")
        if self.release(run_id, GONE_HANDOFF):
            self.note(i, "released with a handoff", did=True)
        else:
            self.note(i, "not released: the release failed or no Metorite token")


def trees_of_runs(trees: list[dict], runs: list[dict]) -> list[dict]:
    """The worktrees whose branch name carries the short id of a run's task.

    ``Stopper.trees_block`` and ``lane_release.py`` (LANE-LIFE-2) map a run to
    its worktrees through this one function."""
    shorts = {"mt-" + str(r.get("task_id") or "").replace("-", "").lower()[:8] for r in runs if r.get("task_id")}
    return [t for t in trees
            if t.get("branch") and any(re.search(rf"(?:^|[/_-]){s}(?=$|[/_-])", t["branch"]) for s in shorts)]


def _plain(v: object) -> str:
    return str(v.get("untrusted_text") if isinstance(v, dict) else v or "")


class Drafter:
    """IDLE-3: a draft PR for a pushed branch with no PR (S3), linked to its task.

    It pushes nothing: the branch is on origin already, and ``gh pr create
    --head`` only names it. The body carries a ``Task:`` line and a ``Rescue:
    no review`` line, and the ``mt-`` id in the branch name links the draft to
    its task through the GitHub App. It skips:

    - a branch with no task, or whose name does not carry the id (no link);
    - another person's branch (7b.11.4 rule 3: the head name, or an author or
      committer of any commit on the ORIGIN tip);
    - a branch that a worktree here has checked out and changed lately;
    - a branch whose tip moved, or that got a PR, since the scan.

    It opens at most ``MAX_DRAFTS`` in one run (each draft starts a pr-check
    run) and stops after ``MAX_DRAFT_FAILURES`` failed creates in a row.
    Fence: ``tests/unit/test_idle_work.py``."""

    def __init__(self, finder: Finder):
        self.f = finder
        self.opened = 0
        self.failures = 0

    def note(self, item: dict, text: str, *, did: bool = False) -> None:
        i = item["line"]
        s, t, k, r = self.f.lines[i]
        self.f.lines[i] = (s, t, k, f"{r}; {text}")
        if did:
            self.f.did.add(i)

    def open(self, name: str, item: dict) -> None:
        task = item["task"]
        if not task:
            return self.note(item, "no draft: no task (report only)")
        if PERSON_HEAD_RE.match(name) or PROTECTED_HEAD_RE.match(name):
            return self.note(item, "no draft: another person's or a protected branch (rule 3)")
        if not LINKED_BRANCH_RE.search(name):
            return self.note(item, "no draft: the task is not in the branch name, so a draft "
                                   "would not link to it (report only)")
        if not self.f.trees_ok:
            return self.note(item, "no draft: the worktree list cannot be read")
        if name in self.f.checked_out:
            idle = self.f.checked_out[name]
            if idle is None or idle <= BRANCH_IDLE_S:
                return self.note(item, "no draft: a worktree here has it checked out and changed it lately")
        if self.failures >= MAX_DRAFT_FAILURES:
            return self.note(item, "no draft: gh pr create failed twice in this run")
        # Authors and committers of every commit the draft would show, read
        # from the ORIGIN tip. Rule 3: any commit by another person stops it.
        rc, authors = self.f.git("log", "--format=%an <%ae>%n%cn <%ce>", f"origin/main..{item['sha']}", "--")
        if rc != 0:
            return self.note(item, "no draft: its commits cannot be read")
        if any(PERSON_AUTHOR_RE.search(a) for a in authors.splitlines()):
            return self.note(item, "no draft: another person's commits (rule 3)")
        if self.opened >= MAX_DRAFTS:
            return self.note(item, f"no draft this run: the cap of {MAX_DRAFTS} is reached")
        # Read again just before the write: the tip on origin, and any PR.
        rc, tip = self.f.git("ls-remote", "origin", f"refs/heads/{name}")
        if rc != 0 or tip.split()[:1] != [item["sha"]]:
            return self.note(item, "no draft: the branch moved since the scan")
        rc, prs = self.f.run([self.f.gh, "pr", "list", "--head", name, "--state", "all",
                              "--json", "number"], self.f.repo, timeout=120)
        try:
            has_pr = rc != 0 or bool(json.loads(prs or "[]"))
        except ValueError:
            has_pr = True
        if has_pr:
            return self.note(item, "no draft: it has a PR now, or the PR list cannot be read")
        title = f"Rescue: {name} ({task})"
        body = (f"Task: {task}\nRescue: no review\n\n"
                f"An idle pushed branch with no PR, found by scripts/idle_work.py (IDLE-3) on "
                f"{self.f.machine}. It is a draft so that the work is visible on its task. "
                f"Do not merge it as it is: its owner takes it over or closes it.\n")
        rc, out = self.f.run([self.f.gh, "pr", "create", "--draft", "--base", "main", "--head", name,
                              "--title", title, "--body", body], self.f.repo, timeout=120,
                             env={"GH_PROMPT_DISABLED": "1"})
        url = out.strip().splitlines()[-1] if rc == 0 and out.strip() else ""
        if not url.startswith("https://"):
            self.failures += 1
            return self.note(item, "no draft: gh pr create failed")
        self.failures = 0
        self.opened += 1
        self.note(item, f"draft PR {url}", did=True)


class Rescuer:
    """IDLE-2: save an idle worktree to a rescue ref (§7b.11.3), and change nothing in it.

    The commit comes from a temporary index (``GIT_INDEX_FILE``), so the
    worktree's files, its index and its branch stay byte-equal. The push names
    a new ``rescue/`` ref and never uses force. A secret-shaped file name or
    added line stops the save, and the report names the file, never the value.
    Fence: ``tests/unit/test_idle_work.py`` (the ``rescue`` tests)."""

    def __init__(self, finder: Finder):
        self.f = finder
        self.day = dt.datetime.fromtimestamp(finder.now, dt.UTC).strftime("%Y%m%d")
        self.held = ""  # the sha origin holds when free_ref finds this save there

    def note(self, idx: list[int], text: str, *, did: bool = False) -> None:
        for i in idx:
            s, t, k, r = self.f.lines[i]
            self.f.lines[i] = (s, t, k, f"{r}; {text}")
            if did:
                self.f.did.add(i)

    def state_of(self, cwd: Path) -> tuple | None:
        """HEAD, the branch and the bytes of the index: what a save must not change."""
        rc, head = self.f.git("rev-parse", "HEAD", cwd=cwd)
        rc2, branch = self.f.git("symbolic-ref", "-q", "HEAD", cwd=cwd)
        rc3, index = self.f.git("rev-parse", "--path-format=absolute", "--git-path", "index", cwd=cwd)
        if rc != 0 or rc3 != 0:
            return None
        try:
            data = Path(index.strip()).read_bytes()
        except OSError:
            data = b""
        return head.strip(), branch.strip() if rc2 == 0 else "", hashlib.sha256(data).hexdigest()

    def save(self, path: str, item: dict, idx: list[int]) -> None:
        wt, task = item["wt"], item["task"]
        cwd = Path(path)
        branch = wt.get("branch") or ""
        if wt.get("primary"):
            return self.note(idx, "not saved: the primary checkout is report only")
        if branch and (PERSON_HEAD_RE.match(branch) or PROTECTED_HEAD_RE.match(branch)):
            return self.note(idx, "not saved: another person's or a protected branch (rule 3)")
        facts = self.f.tree_facts(wt)  # read again just before the save
        if not facts or "error" in facts:
            return self.note(idx, "not saved: the worktree cannot be read now")
        if facts["idle"] < RECENT_S or facts["idle"] <= DIRTY_IDLE_S:
            return self.note(idx, "not saved: it changed since the scan (rule 2)")
        before = self.state_of(cwd)
        if before is None:
            return self.note(idx, "not saved: no HEAD")
        head = before[0]
        sha, why = self.build(cwd, head, facts, task, path, branch)
        if sha is None:
            return self.note(idx, f"not saved: {why}")
        bad = self.secret_check(cwd, sha)
        if bad:
            return self.note(idx, f"not saved: secret-shaped content in {bad}")
        ref, why = self.free_ref(branch or cwd.name, sha)
        if ref is None:
            return self.note(idx, f"not saved: {why}")
        if ref != "already":
            if not ref.startswith(RESCUE_PREFIX) or looks_like_secret(ref):
                return self.note(idx, "not saved: the ref name failed its check")
            rc, _ = self.f.git("push", "origin", f"{sha}:{ref}", cwd=cwd, timeout=600)
            if rc != 0:
                return self.note(idx, f"not saved: the push of {ref} failed")
        after = self.state_of(cwd)
        if after != before:
            self.f.add("ERROR", path, task, "the worktree changed during the save: look at it")
        if ref == "already":
            sha, name = self.held, "an existing rescue ref"
        else:
            name = ref.removeprefix("refs/heads/")
        self.note(idx, f"saved to {name} at {sha[:10]}", did=True)

    def build(self, cwd: Path, head: str, facts: dict, task: str | None,
              path: str, branch: str) -> tuple[str | None, str]:
        """The rescue commit: HEAD plus every change and untracked file, via a temp index."""
        if not facts["dirty"]:
            return head, ""  # S2 alone: the commits are already made
        with tempfile.TemporaryDirectory(prefix="idle-rescue-") as tmp:
            env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
            for args in (("read-tree", head), ("add", "-A", "--", ".")):
                rc, _ = self.f.git(*args, cwd=cwd, timeout=600, env=env)
                if rc != 0:
                    return None, f"git {args[0]} failed"
            rc, tree = self.f.git("write-tree", cwd=cwd, env=env)
            if rc != 0:
                return None, "git write-tree failed"
        msg = (f"rescue: no review, do not merge\n\nmachine: {self.f.machine}\nworktree: {path}\n"
               f"branch: {branch or '-'}\ntask: {task or '-'}\n"
               f"idle: {_h(facts['idle'])}\nby: scripts/idle_work.py (IDLE-2)\n")
        rc, sha = self.f.git("commit-tree", tree.strip(), "-p", head, "-m", msg, cwd=cwd,
                             env={"GIT_AUTHOR_NAME": "idle_work", "GIT_AUTHOR_EMAIL": "idle-work@metorite.invalid",
                                  "GIT_COMMITTER_NAME": "idle_work",
                                  "GIT_COMMITTER_EMAIL": "idle-work@metorite.invalid"})
        return (sha.strip(), "") if rc == 0 and sha.strip() else (None, "git commit-tree failed")

    def secret_check(self, cwd: Path, sha: str) -> str | None:
        """The first file whose name or added line has a credential shape, else None.

        It reads EVERY commit that the push sends (``sha --not --remotes``), one
        by one, not the net diff: a line that one commit adds and a later one
        removes still goes to origin. ``--text`` reads a binary file as lines.
        ``--cc`` reads what a merge commit adds itself, such as a conflict
        resolution: its lines that start with ``++`` are new in the result."""
        span = (sha, "--not", "--remotes")
        rc, names = self.f.git("log", "--format=", "--name-only", "--cc", "--no-renames", *span, cwd=cwd, timeout=600)
        if rc != 0:
            return "the history (it cannot be read)"
        for name in names.splitlines():
            if name and (SECRET_NAME_RE.search(name) or looks_like_secret(name)):
                return name
        rc, diff = self.f.git("log", "--format=", "-p", "--cc", "-U0", "--text", "--no-renames", "--no-color",
                              "--no-ext-diff", "--no-textconv", *span, cwd=cwd, timeout=600)
        if rc != 0:
            return "the history (it cannot be read)"
        current, header = "?", False
        for line in diff.splitlines():
            if line.startswith(("diff --git ", "diff --cc ", "diff --combined ")):
                header, current = True, "?"
            elif header:
                if line.startswith("+++ "):
                    current = line[4:].removeprefix("b/")
                elif line.startswith("@@"):
                    header = False
            elif line.startswith("+") and looks_like_secret(line[1:]):
                return current
        return None

    def free_ref(self, name: str, sha: str) -> tuple[str | None, str]:
        """``refs/heads/rescue/<name>/<day>``, or ``-2``, ``-3`` when it holds other content."""
        base = f"{RESCUE_PREFIX}{name}/{self.day}"
        for n in range(1, 20):
            ref = base if n == 1 else f"{base}-{n}"
            rc, out = self.f.git("ls-remote", "origin", ref)
            if rc != 0:
                return None, "git ls-remote failed"
            have = out.split()[0] if out.split() else ""
            if not have:
                return ref, ""
            if have == sha or self.same_save(have, sha, ref):
                self.held = have
                return "already", ""
        return None, "no free rescue ref name"

    def same_save(self, have: str, sha: str, ref: str) -> bool:
        """True when the ref already holds this save: the same tree on the same parent.

        A new run makes a new commit (a new time, new idle hours) for the same
        content. Without this, each 2 h run pushes one more ref."""
        if self.f.git("cat-file", "-e", f"{have}^{{commit}}")[0] != 0:
            self.f.git("fetch", "-q", "--no-tags", "origin", ref, timeout=300)
        pairs = []
        for c in (have, sha):
            rc, out = self.f.git("rev-parse", f"{c}^{{tree}}", f"{c}^@")
            if rc != 0:
                return False
            pairs.append(out.split())
        return pairs[0] == pairs[1]


def metorite_runs() -> list[dict] | None:
    """The runs that wait for an agent, through the box token. None with no token."""
    sys.path[:0] = [str(HERE), str(HERE / "home_server")]
    try:
        import answer_watcher as aw  # the one MCP client of the box (task 1731)
    except ImportError:
        return None
    token = os.environ.get("METORITE_WATCHER_TOKEN", "").strip() or aw.token_from_helper()
    if not token:
        return None
    try:
        sid = aw.open_session(token)
        return aw.fetch_runs(token, sid)
    except Exception:  # a read failure is a skipped state, never a crash
        return None


def _metorite() -> tuple[str, str | None, object] | None:
    """The box token, an MCP session and the answer watcher module, or None."""
    sys.path[:0] = [str(HERE), str(HERE / "home_server")]
    try:
        import answer_watcher as aw  # the one MCP client of the box (task 1731)
    except ImportError:
        return None
    token = os.environ.get("METORITE_WATCHER_TOKEN", "").strip() or aw.token_from_helper()
    if not token:
        return None
    try:
        return token, aw.open_session(token), aw
    except Exception:
        return None


def metorite_open_runs() -> list[dict] | None:
    """The member's runs in progress or awaiting, every page. None on any failure."""
    m = _metorite()
    if m is None:
        return None
    token, sid, aw = m
    out: list[dict] = []
    try:
        for status in ("in_progress", "awaiting"):
            cursor = None
            for _ in range(50):
                args: dict = {"status": status}
                if cursor:
                    args["cursor"] = cursor
                page = aw._payload(aw._rpc(token, sid, 3, "list_agent_runs", args))
                out += [r for r in page.get("runs") or [] if isinstance(r, dict)]
                cursor = page.get("nextCursor")
                if not cursor:
                    break
    except Exception:
        return None
    return out


def metorite_release(run_id: str, handoff: dict) -> bool:
    """``release_task`` for one run, with its handoff. False on any failure."""
    m = _metorite()
    if m is None:
        return False
    token, sid, aw = m
    try:
        aw._rpc(token, sid, 4, "release_task", {"run_id": run_id, "handoff": handoff})
    except Exception:
        return False
    return True


def metorite_task(short: str) -> dict | None:
    """The task with this short id (search_tasks, then get_task), or None."""
    m = _metorite()
    if m is None:
        return None
    token, sid, aw = m
    try:
        hits = aw._payload(aw._rpc(token, sid, 5, "search_tasks", {"query": short, "limit": 2})).get("hits") or []
        if len(hits) != 1:
            return None  # no hit, or two tasks share the prefix: never guess
        task = aw._payload(aw._rpc(token, sid, 6, "get_task", {"task_id": hits[0]["id"]})).get("task") or {}
    except Exception:
        return None
    return {"id": task.get("id"), "project_id": task.get("project_id"),
            "assignees": [_plain(a) for a in task.get("assignees") or []]}


def metorite_task_number(task_id: str) -> int | None:
    """The ``task_number`` of the task with this id (get_task), or None.

    LANE-LIFE-4 (task 4632): a queue row names a task by its number."""
    m = _metorite()
    if m is None or not task_id:
        return None
    token, sid, aw = m
    try:
        task = aw._payload(aw._rpc(token, sid, 9, "get_task", {"task_id": task_id})).get("task") or {}
    except Exception:
        return None
    n = task.get("task_number")
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else None


def metorite_comment(task_id: str, body: str) -> bool:
    """One task comment. False on any failure."""
    m = _metorite()
    if m is None or not task_id:
        return False
    token, sid, aw = m
    key = "idle5-" + hashlib.sha256(f"{task_id}|{body}".encode()).hexdigest()[:40]
    try:
        aw._rpc(token, sid, 7, "add_comment", {"task_id": task_id, "body": body, "idempotency_key": key})
    except Exception:
        return False
    return True


def metorite_member() -> str:
    """The email of the member that the box token acts for, or ""."""
    m = _metorite()
    if m is None:
        return ""
    token, sid, aw = m
    try:
        return str(aw._payload(aw._rpc(token, sid, 8, "whoami", {})).get("email") or "")
    except Exception:
        return ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Report the idle work on this machine, and act on the built states.")
    ap.add_argument("--dry-run", action="store_true", help="report, whatever IDLE_WORK_MODE says")
    ap.add_argument("--apply", help="act on these states, such as S1,S2 (only the built ones)")
    ap.add_argument("--report", help="append the report here; '-' is stdout")
    a = ap.parse_args(argv)
    mode = os.environ.get("IDLE_WORK_MODE", "off").strip() or "off"
    if a.apply and not a.dry_run:
        mode = f"apply:{a.apply}"
    if not a.dry_run and mode == "off":
        print("idle_work: IDLE_WORK_MODE is off. Nothing runs.")
        return 0
    asked: set[str] = set()
    if not a.dry_run and mode.startswith("apply"):
        asked = {x.strip().upper() for x in mode.partition(":")[2].split(",") if x.strip()}
        if asked - BUILT_ACTIONS:
            print(f"idle_work: no action is built yet for {','.join(sorted(asked - BUILT_ACTIONS))}. "
                  "Those states stay dry.")
        asked &= BUILT_ACTIONS
    machine = re.sub(r"[\t\r\n]", " ", os.environ.get("IDLE_WORK_MACHINE") or socket.gethostname())
    person = os.environ.get("IDLE_WORK_PERSON", "0" if machine == BOX_HOST else "1") == "1"
    now = float(os.environ.get("IDLE_WORK_NOW") or time.time())
    f = Finder(now=now, machine=machine, person=person, runs_reader=metorite_runs,
               open_runs_reader=metorite_open_runs, releaser=metorite_release,
               task_reader=metorite_task, commenter=metorite_comment, member=metorite_member(),
               gh=os.environ.get("IDLE_WORK_GH", "gh"), claude=os.environ.get("IDLE_WORK_CLAUDE", "claude"))
    f.scan()
    if asked:
        f.apply(asked)
    lines = f.report()
    dest = a.report or os.environ.get("IDLE_WORK_REPORT") or (
        str(LANES_DIR / "idle-work.tsv") if LANES_DIR.is_dir() else "-")
    if dest == "-":
        print("\n".join(lines))
    else:
        with open(dest, "a", encoding="utf-8") as fh:
            fh.write("".join(ln + "\n" for ln in lines))
    counts: dict[str, int] = {}
    for s, *_ in f.lines:
        counts[s] = counts.get(s, 0) + 1
    print("idle_work: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + f" ({dest})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
