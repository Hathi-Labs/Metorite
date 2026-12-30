"""Fence for scripts/sweep.py (task 6299, HARNESS-SWEEP).

The sweep deletes worktrees and branches, local and remote. Each rule below
keeps work that is not safe somewhere else. These tests pin each rule with a
fake git, gh and claude (a stub of `subprocess.run`), a fixed clock and real
file times in a temp folder. No network, no real repo.

Each worktree and branch test starts from one baseline that can go, changes
one fact, and asserts the REASON it stays. A test that asserts only "stays"
would pass when an earlier rule hides a rule that was removed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import sweep

NOW = 1_790_000_000.0
H = 3600.0
MAIN = sweep.ORIGIN_MAIN


def _reflog(path: Path, *ages_h: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{'0' * 40} {'c' * 40} A <a@b.c> {int(NOW - h * H)} +0530\tcommit: x > 9 +0000\n" for h in ages_h),
                    encoding="utf-8")


def _touch(p: Path, when: float) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_text("x", encoding="utf-8")
    os.utime(p, (when, when))


class Fake:
    """A fake git, gh, claude and Git Bash. It records every call."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.primary = tmp / "primary"
        self.primary.mkdir()
        self.common = tmp / "common"
        self.common.mkdir()
        self.top = self.primary
        self.calls: list[tuple[tuple[str, ...], str | None, dict | None]] = []
        self.worktrees: list[dict] = [{"path": self.primary, "head": "p0", "branch": "main"}]
        self.status: dict[str, list[str]] = {}
        self.ahead: dict[str, str] = {}
        self.files: dict[str, list[str]] = {}
        self.ancestors: set[tuple[str, str]] = set()
        self.objects: set[str] = set()
        self.prs: list[dict] = []
        self.gh_code = 0
        self.local: list[tuple[str, str, float]] = []
        self.remote: list[tuple[str, str, float]] = []
        self.remote_tips: dict[str, str] | None = None
        self.push_codes: list[int] = []
        self.sessions: list[dict] | None = []
        self.open_now: list[dict] | None = None  # the open PRs at --apply time. None: from self.prs
        self.gh_open_code = 0
        self.on_status = None
        self.worktree_sh = None
        self.procs: list[str] | None = []
        self.me = "me"  # the login of `gh`. Empty: the call fails

    # -- builders --
    def worktree(self, name: str, *, age_h: float = 3.0, branch: str | None = None, head: str = "aaa",
                 in_main: bool = True, **extra) -> Path:
        path = self.tmp / name
        gitdir = self.tmp / "gitdirs" / name
        path.mkdir()
        (path / ".git").write_text(f"gitdir: {gitdir}\n", encoding="utf-8")
        when = NOW - age_h * H
        for f in ("index", "HEAD", "logs/HEAD"):
            _touch(gitdir / f, when)
        _reflog(gitdir / "logs" / "HEAD", age_h)
        os.utime(path / ".git", (when, when))
        os.utime(path, (when, when))
        self.worktrees.append({"path": path, "head": head, "branch": branch if branch is not None else name, **extra})
        self.status[sweep.norm(str(path))] = [""]
        self.ahead[sweep.norm(str(path))] = "0"
        if in_main:
            self.ancestors.add((head, MAIN))
        return path

    def pr(self, number: int, head: str, oid: str, state: str = "MERGED", base: str = "main",
           updated_h: float = 48.0, author: str = "me") -> None:
        stamp = sweep._dt.datetime.fromtimestamp(NOW - updated_h * H, sweep._dt.UTC)
        self.prs.append({"number": number, "state": state, "headRefName": head, "headRefOid": oid,
                         "baseRefName": base, "author": {"login": author}, "updatedAt": stamp.isoformat().replace("+00:00", "Z")})

    # -- the stub --
    def run(self, argv, cwd=None, env=None, **_kw):
        argv = tuple(str(a) for a in argv)
        self.calls.append((argv, cwd, env))
        code, out = self._dispatch(argv, cwd, env)
        return subprocess.CompletedProcess(argv, code, out, "fake error" if code else "")

    def _dispatch(self, argv, cwd, env):
        exe = Path(argv[0]).name.lower()
        if exe == "git":
            return self._git([a for a in argv[1:] if a != "--no-optional-locks"], cwd)
        if exe == "gh" and argv[1] == "api":
            return (0, self.me + "\n") if self.me else (1, "")
        if exe == "gh":
            if "open" in argv:
                if self.gh_open_code:
                    return 1, ""
                rows = self.open_now if self.open_now is not None else [p for p in self.prs if p["state"] == "OPEN"]
                return 0, json.dumps([{"headRefName": r["headRefName"], "baseRefName": r["baseRefName"]} for r in rows])
            return (self.gh_code, json.dumps(self.prs)) if self.gh_code == 0 else (1, "")
        if exe.startswith("claude"):
            return (0, json.dumps(self.sessions)) if self.sessions is not None else (1, "")
        if len(argv) > 1 and argv[1].endswith("worktree.sh"):
            return self.worktree_sh(argv, env) if self.worktree_sh else (1, "no handler")
        raise AssertionError(f"unexpected command {argv}")

    def _porcelain(self) -> str:
        rows = []
        for w in self.worktrees:
            rows.append(f"worktree {Path(w['path']).as_posix()}")
            rows.append(f"HEAD {w['head']}")
            rows.append(f"branch refs/heads/{w['branch']}" if w["branch"] else "detached")
            rows += [k for k in ("locked", "prunable") if w.get(k)]
            rows.append("")
        return "\n".join(rows)

    def _git(self, args, cwd):  # noqa: C901 - one branch for each git verb the sweep uses
        key = sweep.norm(cwd) if cwd else ""
        verb = args[0]
        if verb == "rev-parse" and "--show-toplevel" in args:
            return 0, str(self.top)
        if verb == "rev-parse" and "--git-common-dir" in args:
            return 0, str(self.common)
        if verb == "rev-parse" and "--verify" in args:
            name = args[-1].removeprefix("refs/heads/")
            sha = next((s for n, s, _ in self.local if n == name), None)
            return (0, sha) if sha else (1, "")
        if verb == "worktree" and args[1] == "list":
            return 0, self._porcelain()
        if verb == "worktree" and args[1] == "prune":
            return 0, ""
        if verb == "status":
            outs = self.status.get(key, [""])
            out = outs.pop(0) if len(outs) > 1 else outs[0]
            if self.on_status:
                self.on_status(cwd)
            return 0, out
        if verb == "rev-list":
            return 0, self.ahead.get(key, "0")
        if verb == "ls-files":
            return 0, "\0".join(self.files.get(key, []))
        if verb == "merge-base":
            a, b = args[-2], args[-1]
            return (0 if a == b or (a, b) in self.ancestors else 1), ""
        if verb == "cat-file":
            return (0 if args[-1].removesuffix("^{commit}") in self.objects else 1), ""
        if verb == "for-each-ref" and any(a.startswith("--merged") for a in args):
            shas = {sha for _, sha, _ in self.local + self.remote if (sha, MAIN) in self.ancestors}
            return 0, "\n".join(sorted(shas))
        if verb == "for-each-ref":
            prefix = args[-1]
            rows = self.local if prefix == "refs/heads/" else self.remote
            return 0, "\n".join(f"{prefix}{n} {s} {int(t)}" for n, s, t in rows)
        if verb == "branch" and args[1] == "-D":
            self.local = [r for r in self.local if r[0] != args[2]]
            return 0, ""
        if verb == "ls-remote":
            tips = self.remote_tips if self.remote_tips is not None else {n: s for n, s, _ in self.remote}
            asked = {a.removeprefix("refs/heads/") for a in args[3:]}
            return 0, "\n".join(f"{s}\trefs/heads/{n}" for n, s in tips.items() if n in asked)
        if verb == "push":
            return (self.push_codes.pop(0) if self.push_codes else 0), ""
        raise AssertionError(f"unexpected git {args}")

    def mutating(self) -> list[tuple[str, ...]]:
        """Every call that changes the repo, a remote or a folder."""
        out = []
        for argv, _, _ in self.calls:
            words = [a for a in argv[1:] if a != "--no-optional-locks"]
            if (len(argv) > 1 and argv[1].endswith("worktree.sh")) or words[:2] in (
                ["branch", "-D"], ["worktree", "prune"], ["worktree", "remove"]
            ) or words[:1] in (["push"], ["fetch"], ["update-ref"]):
                out.append(argv)
        return out


@pytest.fixture()
def fake(tmp_path, monkeypatch) -> Fake:
    f = Fake(tmp_path)
    monkeypatch.setattr(sweep.subprocess, "run", f.run)
    monkeypatch.setattr(sweep, "clock", lambda: NOW)
    monkeypatch.setattr(sweep, "process_scan", lambda: f.procs)
    monkeypatch.setattr(sweep, "find_bash", lambda: "/fake/git/bin/bash")
    return f


def dry(fake: Fake, scan: bool = True):
    got = sweep.sweep(str(fake.top), apply=False, scan=scan, log=lambda _m: None)
    assert got is not None
    return got


def verdict(plan, kind: str, name: str) -> sweep.Verdict:
    hits = [v for v in plan if v.kind == kind and (v.name == name or Path(v.name).name == name)]
    assert len(hits) == 1, (kind, name, [(v.kind, v.name) for v in plan])
    return hits[0]


def wt_of(fake: Fake, name: str, scan: bool = True) -> sweep.Verdict:
    return verdict(dry(fake, scan)[1], "worktree", name)


# --- worktrees: the baseline and the merge rules ----------------------------------


def test_baseline_worktree_can_go(fake):
    fake.worktree("wt-done")
    v = wt_of(fake, "wt-done")
    assert (v.remove, v.action, v.why) == (True, "remove", "no commits of its own (in origin/main)")


def test_squash_merge_where_head_is_the_merged_pr_head_can_go(fake):
    fake.worktree("wt-done", in_main=False)
    fake.pr(7, "wt-done", "aaa")
    v = wt_of(fake, "wt-done")
    assert v.remove and v.why == "at the head of merged PR #7"


def test_head_that_differs_from_the_merged_pr_head_stays(fake):
    """The shared merged test of reaper.py is strict: HEAD equals the merged head."""
    fake.worktree("wt-done", in_main=False)
    fake.pr(7, "wt-done", "bbb")
    fake.ancestors.add(("aaa", "bbb"))
    v = wt_of(fake, "wt-done")
    assert (v.remove, v.why) == (False, "HEAD is not the head of its merged PR")


def test_a_pr_closed_without_merge_stays_by_default(fake):
    """Review P1: only refs/pull/N/head keeps the work of a closed, unmerged PR."""
    fake.worktree("wt-done", in_main=False)
    fake.pr(7, "wt-done", "aaa", state="CLOSED")
    v = wt_of(fake, "wt-done")
    assert (v.remove, v.why, v.closed) == (False, "closed, not merged", True)


def test_include_closed_lets_a_closed_pr_go_and_says_so(fake):
    fake.worktree("wt-done", in_main=False)
    fake.pr(7, "wt-done", "aaa", state="CLOSED")
    got = sweep.sweep(str(fake.top), apply=False, scan=True, log=lambda _m: None, include_closed=True)
    v = verdict(got[1], "worktree", "wt-done")
    assert v.remove and v.closed and "--include-closed" in v.why
    assert got[0]["closed_not_merged"]["worktrees"] == 1


def test_the_merged_test_is_the_one_in_reaper(fake, monkeypatch):
    """One seam: sweep.py, reaper.py job 2 and lane_release step 6 share reaper.merged_at_head."""
    fake.worktree("wt-done", in_main=False)
    fake.pr(7, "wt-done", "aaa")
    monkeypatch.setattr(sweep.reaper, "merged_at_head", lambda *_a: False)
    assert wt_of(fake, "wt-done").why == "HEAD is not the head of its merged PR"


def test_commits_with_no_pr_stay(fake):
    fake.worktree("wt-done", in_main=False)
    v = wt_of(fake, "wt-done")
    assert (v.remove, v.why) == (False, "commits with no PR")


def test_head_or_base_of_an_open_pr_stays(fake):
    fake.worktree("wt-done")
    fake.pr(9, "wt-done", "aaa", state="OPEN")
    assert wt_of(fake, "wt-done").why == "head or base of an open PR"
    fake.prs.clear()
    fake.pr(10, "other", "zzz", state="OPEN", base="wt-done")
    assert wt_of(fake, "wt-done").why == "head or base of an open PR"


def test_a_failed_gh_keeps_every_worktree(fake):
    fake.worktree("wt-done")
    fake.gh_code = 1
    v = wt_of(fake, "wt-done")
    assert (v.remove, v.why) == (False, "PR state not known (gh failed)")


def test_a_pr_list_as_long_as_its_limit_counts_as_unknown(fake, monkeypatch):
    monkeypatch.setattr(sweep, "PR_LIMIT", 2)
    fake.worktree("wt-done")
    fake.pr(1, "a", "x1")
    fake.pr(2, "b", "x2")
    assert wt_of(fake, "wt-done").why == "PR state not known (gh failed)"


# --- worktrees: files, git and processes ------------------------------------------


def test_a_pr_that_is_not_merged_stays(fake):
    fake.worktree("wt-done", in_main=False)
    fake.pr(7, "other", "zzz", state="OPEN", base="main")
    fake.prs.append({**fake.prs[0], "number": 8, "headRefName": "wt-done", "headRefOid": "bbb", "state": "CLOSED"})
    assert wt_of(fake, "wt-done").why == "its PR is not merged"


def test_a_dirty_worktree_stays(fake):
    p = fake.worktree("wt-done")
    fake.status[sweep.norm(str(p))] = [" M app.py\n?? new.txt"]
    v = wt_of(fake, "wt-done")
    assert (v.remove, v.why) == (False, "2 uncommitted or untracked files")


def test_unpushed_commits_stay(fake):
    p = fake.worktree("wt-done")
    fake.ahead[sweep.norm(str(p))] = "3"
    v = wt_of(fake, "wt-done")
    assert (v.remove, v.why) == (False, "3 commits on no remote")


def test_a_worktree_active_in_the_last_2_hours_stays(fake):
    fake.worktree("wt-done", age_h=1.0)
    v = wt_of(fake, "wt-done")
    assert (v.remove, v.why) == (False, "active 1.0 h ago (limit 2 h)")


def test_a_recent_tracked_file_counts_as_activity(fake):
    p = fake.worktree("wt-done", age_h=5.0)
    _touch(p / "src" / "a.py", NOW - 0.5 * H)
    os.utime(p, (NOW - 5 * H, NOW - 5 * H))
    fake.files[sweep.norm(str(p))] = ["src/a.py"]
    assert wt_of(fake, "wt-done").why == "active 0.5 h ago (limit 2 h)"


def test_the_idle_time_is_read_before_git_status(fake):
    """`git status` can write the index. Read after it, every worktree looks active."""
    fake.worktree("wt-done")

    def status_writes_the_index(cwd):
        gitdir = Path((Path(cwd) / ".git").read_text(encoding="utf-8").split(":", 1)[1].strip())
        os.utime(gitdir / "index", (NOW, NOW))

    fake.on_status = status_writes_the_index
    v = wt_of(fake, "wt-done")
    assert v.remove, v.why
    # And status never takes the index lock.
    status = [a for a, _, _ in fake.calls if "status" in a]
    assert status and all("--no-optional-locks" in a for a in status)


def test_a_process_in_the_worktree_keeps_it(fake):
    p = fake.worktree("wt-done")
    fake.procs = [f"python {p}{os.sep}serve.py"]
    v = wt_of(fake, "wt-done")
    assert (v.remove, v.why) == (False, "a process runs here")


def test_a_process_in_a_longer_sibling_path_is_not_a_hit(fake):
    p = fake.worktree("wt-done")
    fake.procs = [f"python {p}-other{os.sep}serve.py"]
    assert wt_of(fake, "wt-done").remove


@pytest.mark.parametrize(("age", "go"), [(11.0, False), (13.0, True)])
def test_with_no_process_list_the_idle_limit_is_12_hours(fake, age, go):
    fake.worktree("wt-done", age_h=age)
    fake.procs = None
    v = wt_of(fake, "wt-done")
    assert v.remove is go
    if not go:
        assert v.why == f"active {age:.1f} h ago (limit 12 h)"


def test_an_unknown_session_list_uses_the_12_hour_limit(fake):
    """On Windows only the session list sees an idle session in a folder."""
    fake.worktree("wt-done", age_h=3.0)
    fake.sessions = None
    assert wt_of(fake, "wt-done").why == "active 3.0 h ago (limit 12 h)"


def test_no_process_scan_flag_uses_the_12_hour_limit(fake):
    fake.worktree("wt-done", age_h=3.0)
    v = wt_of(fake, "wt-done", scan=False)
    assert v.why == "active 3.0 h ago (limit 12 h)"


# --- worktrees: names and shapes --------------------------------------------------


def test_a_lane_worktree_stays(fake):
    fake.worktree("wt-lane-merge-pc")
    fake.worktree("wt-other", branch="lane-chat")
    assert wt_of(fake, "wt-lane-merge-pc").why == "a lane worktree"
    assert wt_of(fake, "wt-other").why == "a lane worktree"


def test_a_locked_worktree_stays(fake):
    fake.worktree("wt-done", locked=True)
    assert wt_of(fake, "wt-done").why == "locked"


def test_the_primary_checkout_and_this_checkout_stay(fake):
    p = fake.worktree("wt-done")
    fake.top = p
    plan = dry(fake)[1]
    assert verdict(plan, "worktree", "wt-done").why == "this sweep runs here"
    assert verdict(plan, "worktree", "primary").why == "the primary checkout"


def test_a_path_that_worktree_sh_cannot_name_stays(fake):
    fake.worktree("scratch-done")
    assert wt_of(fake, "scratch-done").why == "not a worktree.sh path (<dir>/wt-<slug>)"


def test_a_registered_worktree_with_no_folder_is_pruned(fake):
    fake.worktrees.append({"path": fake.tmp / "wt-gone", "head": "x", "branch": "gone", "prunable": True})
    v = wt_of(fake, "wt-gone")
    assert (v.remove, v.action) == (True, "prune")


def test_an_open_session_holds_the_worktree_and_looks_done_when_idle(fake):
    p = fake.worktree("wt-done")
    fake.sessions = [{"sessionId": "s1234567", "name": "fix", "cwd": str(p), "kind": "interactive", "status": "idle"}]
    summary, plan = dry(fake)
    w = verdict(plan, "worktree", "wt-done")
    assert (w.remove, w.why) == (False, "session fix [s1234567] is open here")
    s = verdict(plan, "session", "fix [s1234567]")
    assert s.remove and s.why.startswith("idle in ")
    assert summary["can_go"] == {"worktrees": 0, "branches": 0, "sessions": 1}


# --- sessions ---------------------------------------------------------------------


def test_lane_gcp_and_forge_sessions_never_look_done(fake, tmp_path):
    fake.sessions = [
        {"id": "a1", "name": "lane-merge", "kind": "background", "state": "stopped", "cwd": str(tmp_path)},
        {"id": "b2", "name": "gcp-chat", "kind": "background", "state": "stopped", "cwd": str(tmp_path)},
        {"id": "c3", "name": "chat-search", "kind": "background", "state": "stopped",
         "cwd": str(tmp_path / "wt-lane-chat-search")},
        {"id": "d4", "name": "forge-crx-1", "kind": "background", "state": "stopped", "cwd": str(tmp_path)},
    ]
    plan = dry(fake)[1]
    whys = {v.name: v.why for v in plan if v.kind == "session"}
    assert whys == {
        "lane-merge [a1]": "a lane session: never end it",
        "gcp-chat [b2]": "a lane session: never end it",
        "chat-search [c3]": "a lane session: never end it",
        "forge-crx-1 [d4]": "a forge job: only `forge stop` ends it",
    }


def test_an_ended_background_session_names_claude_rm(fake, tmp_path):
    fake.sessions = [
        {"id": "e5", "name": "fixer", "kind": "background", "state": "stopped", "cwd": str(tmp_path)},
        {"id": "f6", "name": "busy one", "kind": "interactive", "status": "busy", "cwd": str(tmp_path)},
    ]
    plan = dry(fake)[1]
    assert verdict(plan, "session", "fixer [e5]").why == "it ended: `claude rm e5` clears it"
    busy = verdict(plan, "session", "busy one [f6]")
    assert (busy.remove, busy.why) == (False, "busy")


# --- branches ---------------------------------------------------------------------


def _merged_branch(fake: Fake, name: str = "old", sha: str = "ccc", age_h: float = 48.0, remote: bool = False):
    (fake.remote if remote else fake.local).append((name, sha, NOW - age_h * H))
    fake.pr(len(fake.prs) + 1, name, sha)


def test_baseline_branches_can_go(fake):
    _merged_branch(fake)
    _merged_branch(fake, remote=True)
    plan = dry(fake)[1]
    for kind in ("local", "remote"):
        v = verdict(plan, kind, "old")
        assert v.remove and v.why.startswith("at the head of merged PR #"), (kind, v.why)


@pytest.mark.parametrize("name", ["main", "release", "staging", "HEAD", "lane-chat"])
def test_protected_names_stay(fake, name):
    _merged_branch(fake, name=name)
    assert verdict(dry(fake)[1], "local", name).why == "a protected name"


def test_a_commit_less_than_24_hours_old_stays(fake):
    _merged_branch(fake, age_h=23.0)
    _merged_branch(fake, age_h=23.0, remote=True)
    plan = dry(fake)[1]
    assert verdict(plan, "local", "old").why == "a commit less than 24 h old"
    assert verdict(plan, "remote", "old").why == "a commit less than 24 h old"


def test_a_recent_local_ref_move_counts_as_new(fake):
    _merged_branch(fake)
    log = fake.common / "logs" / "refs" / "heads" / "old"

    def moved(*ages_h):
        _reflog(log, *ages_h)
        return verdict(dry(fake)[1], "local", "old")

    assert moved(90, 1).why == "a commit less than 24 h old"
    # `git gc` writes each reflog again, so the file is new and its last entry is old.
    assert moved(90, 48).remove
    log.write_text("not a reflog\n", encoding="utf-8")
    assert verdict(dry(fake)[1], "local", "old").why == "a commit less than 24 h old"
    log.write_text("", encoding="utf-8")
    assert verdict(dry(fake)[1], "local", "old").remove
    log.unlink()
    log.mkdir()  # it cannot be read
    assert verdict(dry(fake)[1], "local", "old").why == "a commit less than 24 h old"


def test_a_move_of_the_head_of_a_worktree_counts_as_activity(fake):
    fake.worktree("wt-a", age_h=48)
    fake.sessions = [{"name": "x", "state": "done"}]

    def moved(age_h):
        _reflog(fake.tmp / "gitdirs" / "wt-a" / "logs" / "HEAD", age_h)
        return verdict(_mine(fake), "worktree", str(fake.tmp / "wt-a"))

    assert "active 2.0 h ago" in moved(2).why
    assert moved(47).remove  # `git gc` wrote the file again now


def test_a_pr_changed_less_than_24_hours_ago_stays(fake):
    fake.local.append(("old", "ccc", NOW - 48 * H))
    fake.pr(5, "old", "ccc", updated_h=2.0)
    assert verdict(dry(fake)[1], "local", "old").why == "its PR changed less than 24 h ago"


def test_head_or_base_of_an_open_pr_branch_stays(fake):
    _merged_branch(fake)
    _merged_branch(fake, name="base", sha="ddd")
    fake.pr(20, "old", "ccc", state="OPEN")
    fake.pr(21, "feature", "eee", state="OPEN", base="base")
    plan = dry(fake)[1]
    assert verdict(plan, "local", "old").why == "head or base of an open PR"
    assert verdict(plan, "local", "base").why == "head or base of an open PR"


def test_a_branch_with_commits_and_no_pr_stays(fake):
    fake.local.append(("work", "fff", NOW - 48 * H))
    assert verdict(dry(fake)[1], "local", "work").why == "commits with no PR"


def test_no_pr_but_in_main_local_goes_and_remote_stays(fake):
    fake.local.append(("tidy", "ggg", NOW - 48 * H))
    fake.remote.append(("tidy", "ggg", NOW - 48 * H))
    fake.ancestors.add(("ggg", MAIN))
    plan = dry(fake)[1]
    assert verdict(plan, "local", "tidy").why == "no commits of its own (in origin/main)"
    assert verdict(plan, "local", "tidy").remove
    assert verdict(plan, "remote", "tidy").why == "no PR (a remote branch with no PR stays)"


def test_a_branch_checked_out_in_a_worktree_that_stays_stays(fake):
    p = fake.worktree("wt-busy", branch="old")
    fake.status[sweep.norm(str(p))] = [" M x.py"]
    _merged_branch(fake)
    _merged_branch(fake, remote=True)
    plan = dry(fake)[1]
    assert verdict(plan, "local", "old").why == "checked out in a worktree that stays"
    assert verdict(plan, "remote", "old").why == "checked out in a worktree that stays"


def test_the_branch_of_a_worktree_that_goes_is_free_in_the_plan(fake):
    fake.worktree("wt-done", branch="old", head="ccc")
    _merged_branch(fake)
    plan = dry(fake)[1]
    assert verdict(plan, "worktree", "wt-done").remove
    assert verdict(plan, "local", "old").remove


def test_a_failed_gh_keeps_every_branch(fake):
    _merged_branch(fake)
    fake.gh_code = 1
    assert verdict(dry(fake)[1], "local", "old").why == "PR state not known (gh failed)"


# --- the dry run and the apply ----------------------------------------------------


def _full(fake: Fake) -> Path:
    p = fake.worktree("wt-done")
    fake.worktrees.append({"path": fake.tmp / "wt-gone", "head": "x", "branch": "gone", "prunable": True})
    _merged_branch(fake)
    _merged_branch(fake, remote=True)
    return p


def test_a_dry_run_sends_no_command_that_changes_anything(fake):
    _full(fake)
    summary, _ = dry(fake)
    assert fake.mutating() == []
    assert summary["can_go"] == {"worktrees": 1, "branches": 2, "sessions": 0}
    assert (fake.tmp / "wt-done").is_dir()


def _remove_like_worktree_sh(fake: Fake, *, keep_folder: bool = False, code: int = 0):
    def handler(argv, env):
        assert env["METORITE_WT_ROOT"].endswith("/wt")
        target = next(w for w in fake.worktrees if Path(w["path"]).name == f"wt-{argv[3]}")
        if code == 0:
            fake.worktrees.remove(target)
            if not keep_folder:
                shutil.rmtree(target["path"])
        return code, "done" if code == 0 else "!! refused"
    return handler


def test_apply_removes_through_worktree_sh_and_deletes_the_branches(fake):
    p = _full(fake)
    fake.worktree_sh = _remove_like_worktree_sh(fake)
    summary = sweep.sweep(str(fake.top), apply=True, scan=True, log=lambda _m: None)[0]
    sh = [(a, e) for a, _, e in fake.calls if len(a) > 1 and a[1].endswith("worktree.sh")]
    assert len(sh) == 1
    argv, env = sh[0]
    assert argv == ("/fake/git/bin/bash", str(sweep.WORKTREE_SH), "remove", "done")
    assert "--force" not in argv
    assert env["METORITE_WT_ROOT"] == sweep.bash_path(str(p.parent / "wt"))
    assert ("git", "branch", "-D", "old") in [a for a, _, _ in fake.calls]
    assert ("git", "push", "--atomic", "origin", "--delete", "old") in [a for a, _, _ in fake.calls]
    assert ("git", "worktree", "prune") in [a for a, _, _ in fake.calls]
    assert summary["removed"] == {"worktrees": 2, "local_branches": 1, "remote_branches": 1}
    assert summary["can_go"] == {"worktrees": 0, "branches": 0, "sessions": 0}


def test_apply_reads_the_worktree_again_just_before_removal(fake):
    p = fake.worktree("wt-done")
    fake.status[sweep.norm(str(p))] = ["", "?? started.txt"]  # clean in the plan, dirty at removal
    fake.worktree_sh = _remove_like_worktree_sh(fake)
    logs: list[str] = []
    sweep.sweep(str(fake.top), apply=True, scan=True, log=logs.append)
    assert p.is_dir()
    assert not [a for a, _, _ in fake.calls if len(a) > 1 and a[1].endswith("worktree.sh")]
    assert any("skip" in m and "uncommitted" in m for m in logs), logs


def test_a_refused_removal_never_falls_back_to_rmtree(fake):
    """worktree.sh refuses (exit 1) before git runs, so git still lists the worktree."""
    p = fake.worktree("wt-done")
    fake.worktree_sh = _remove_like_worktree_sh(fake, code=1)
    logs: list[str] = []
    sweep.sweep(str(fake.top), apply=True, scan=True, log=logs.append)
    assert p.is_dir() and (p / ".git").is_file()
    assert any("FAILED" in m and "did not remove it (exit 1)" in m for m in logs), logs


def test_a_failed_git_remove_that_dropped_the_registration_is_cleared(fake):
    """Measured on Windows: `git worktree remove` exits 255 on a long or held path, and
    still drops the registration. The leftover is cleared, because git let it go."""
    p = fake.worktree("wt-done")

    def git_failed_after_unregister(argv, env):
        fake.worktrees[:] = [w for w in fake.worktrees if Path(w["path"]).name != "wt-done"]
        return 255, "error: failed to delete"

    fake.worktree_sh = git_failed_after_unregister
    logs: list[str] = []
    sweep.sweep(str(fake.top), apply=True, scan=True, log=logs.append)
    assert not p.exists()
    assert any("long-path leftover cleared" in m for m in logs), logs


def test_merged_by_never_counts_an_open_pr(fake):
    """The open-PR rule keeps such a branch first. This pins the second guard inside merged_by."""
    fake.pr(3, "wip", "aaa", state="OPEN")
    facts = sweep.Facts(now=NOW, here=sweep.norm(str(fake.top)), primary="", common_dir=str(fake.common),
                        prs=sweep.load_prs(str(fake.top)), procs=[], sessions=[])
    assert sweep.merged_by("aaa", "wip", facts, str(fake.top)) == (False, "its PR is not merged", False)


def test_a_long_path_leftover_is_cleared_only_when_git_let_it_go(fake, monkeypatch):
    p = fake.worktree("wt-done")
    fake.worktree_sh = _remove_like_worktree_sh(fake, keep_folder=True)
    sweep.sweep(str(fake.top), apply=True, scan=True, log=lambda _m: None)
    assert not p.exists()
    # git already dropped this registration. A prune here would drop a lane's too.
    assert ("git", "worktree", "prune") not in [a for a, _, _ in fake.calls]


def test_a_leftover_that_git_still_lists_is_not_deleted(fake):
    p = fake.worktree("wt-done")

    def exits_0_but_keeps_everything(argv, env):
        return 0, "done"

    fake.worktree_sh = exits_0_but_keeps_everything
    logs: list[str] = []
    sweep.sweep(str(fake.top), apply=True, scan=True, log=logs.append)
    assert p.is_dir() and (p / ".git").is_file()
    assert any("did not remove it (exit 0)" in m for m in logs), logs


def test_no_prune_when_a_worktree_that_stays_lost_its_folder(fake):
    fake.worktrees.append({"path": fake.tmp / "wt-gone", "head": "x", "branch": "gone", "prunable": True})
    fake.worktrees.append({"path": fake.tmp / "wt-lane-gone", "head": "y", "branch": "lane-y", "prunable": True})
    logs: list[str] = []
    sweep.sweep(str(fake.top), apply=True, scan=True, log=logs.append)
    assert ("git", "worktree", "prune") not in [a for a, _, _ in fake.calls]
    assert any(m.startswith("no prune") for m in logs), logs


def test_a_leftover_with_a_link_inside_is_not_deleted(fake, monkeypatch):
    p = fake.worktree("wt-done")
    fake.worktree_sh = _remove_like_worktree_sh(fake, keep_folder=True)
    monkeypatch.setattr(sweep, "_has_link", lambda _path: True)
    logs: list[str] = []
    sweep.sweep(str(fake.top), apply=True, scan=True, log=logs.append)
    assert p.is_dir()
    assert any("link" in m for m in logs), logs


def test_has_link_sees_a_symlink_and_does_not_follow_it(tmp_path):
    target = tmp_path / "target"
    (target / "deep").mkdir(parents=True)
    tree = tmp_path / "tree" / "a"
    tree.mkdir(parents=True)
    assert not sweep._has_link(str(tmp_path / "tree"))
    try:
        os.symlink(target, tree / "node_modules", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this host cannot make a symlink")
    assert sweep._has_link(str(tmp_path / "tree"))


def test_a_local_branch_that_moved_after_the_plan_stays(fake):
    plan = [sweep.Verdict("local", "old", True, "in origin/main", branch="old", sha="ccc")]
    fake.local.append(("old", "ddd", NOW - 48 * H))
    done = sweep.apply_local(plan, str(fake.top), log=lambda _m: None, open_refs=set())
    assert done == []
    assert not [a for a, _, _ in fake.calls if a[1:3] == ("branch", "-D")]


def test_a_remote_branch_whose_tip_moved_is_not_deleted(fake):
    plan = [sweep.Verdict("remote", "old", True, "in origin/main", branch="old", sha="ccc")]
    fake.remote_tips = {"old": "ddd"}
    assert sweep.apply_remote(plan, str(fake.top), log=lambda _m: None, open_refs=set()) == []
    assert not [a for a, _, _ in fake.calls if "push" in a]


def test_remote_deletes_stop_at_the_first_failed_batch(fake):
    plan = [sweep.Verdict("remote", f"b{i}", True, "x", branch=f"b{i}", sha=f"s{i}") for i in range(250)]
    fake.remote_tips = {f"b{i}": f"s{i}" for i in range(250)}
    fake.push_codes = [0, 1, 0]
    logs: list[str] = []
    done = sweep.apply_remote(plan, str(fake.top), log=logs.append, open_refs=set(), batch=100)
    pushes = [a for a, _, _ in fake.calls if "push" in a]
    assert len(pushes) == 2
    assert len(done) == 100
    assert any(m.startswith("STOP") for m in logs)


# --- the stamp and the JSON ---------------------------------------------------------


def test_the_stamp_is_in_the_shared_git_folder_with_two_times(fake):
    _full(fake)
    (fake.common / sweep.STAMP_NAME).write_text(json.dumps({"swept_at": 123.0}), encoding="utf-8")
    dry(fake)
    stamp = json.loads((fake.common / sweep.STAMP_NAME).read_text(encoding="utf-8"))
    assert stamp["checked_at"] == NOW and stamp["swept_at"] == 123.0 and stamp["applied"] is False
    assert stamp["can_go"] == {"worktrees": 1, "branches": 2, "sessions": 0}
    fake.worktree_sh = _remove_like_worktree_sh(fake)
    sweep.sweep(str(fake.top), apply=True, scan=True, log=lambda _m: None)
    stamp = json.loads((fake.common / sweep.STAMP_NAME).read_text(encoding="utf-8"))
    assert stamp["swept_at"] == NOW and stamp["applied"] is True


def test_json_flag_prints_a_machine_summary(fake, capsys):
    _full(fake)
    assert sweep.main(["--json", "--repo", str(fake.top)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["can_go"]["worktrees"] == 1
    assert {i["kind"] for i in data["items"]} >= {"worktree", "local", "remote"}


def test_the_report_names_what_goes_and_why_the_rest_stays(fake, capsys):
    p = fake.worktree("wt-dirty")
    fake.status[sweep.norm(str(p))] = [" M a.py"]
    fake.worktree("wt-done")
    assert sweep.main(["--repo", str(fake.top)]) == 0
    out = capsys.readouterr().out
    assert "dry run" in out
    assert "go    " in out and "in origin/main" in out
    assert "stay  " in out and "1 uncommitted or untracked files" in out
    assert "scripts/reaper.py" in out


# --- review round 1: lanes, nested trees, links, held branches, fresh PR reads ------


def _owner(fake: Fake, path: Path, owner: str) -> None:
    gitdir = Path((path / ".git").read_text(encoding="utf-8").split(":", 1)[1].strip())
    (gitdir / sweep.LANE_FILE).write_text(owner + "\n", encoding="utf-8")


def test_a_tree_of_a_live_lane_stays_even_with_no_commits_of_its_own(fake):
    """A lane `cd`s into a tree for each command, and a fresh lane tree is "in origin/main"."""
    p = fake.worktree("wt-chat-fix")
    _owner(fake, p, "chat-search")
    fake.sessions = [{"id": "c1", "name": "chat-search", "kind": "background", "state": "working", "cwd": str(fake.tmp)}]
    assert wt_of(fake, "wt-chat-fix").why == "lane chat-search is live"


def test_a_tree_of_an_ended_lane_follows_the_other_rules(fake):
    p = fake.worktree("wt-chat-fix")
    _owner(fake, p, "chat-search")
    fake.sessions = [{"id": "c1", "name": "chat-search", "kind": "background", "state": "stopped", "cwd": str(fake.tmp)}]
    assert wt_of(fake, "wt-chat-fix").remove


def test_a_lane_owner_that_cannot_be_checked_keeps_the_tree(fake):
    p = fake.worktree("wt-chat-fix")
    _owner(fake, p, "chat-search")
    fake.sessions = None
    assert wt_of(fake, "wt-chat-fix").why == "lane chat-search cannot be checked (no session list)"


def test_a_lane_owner_file_that_cannot_be_read_keeps_the_tree(fake):
    p = fake.worktree("wt-chat-fix")
    gitdir = Path((p / ".git").read_text(encoding="utf-8").split(":", 1)[1].strip())
    (gitdir / sweep.LANE_FILE).mkdir()  # a folder: reading it fails
    assert wt_of(fake, "wt-chat-fix").why == "its lane owner file cannot be read"


def test_a_gcp_lane_protects_its_tree(fake):
    p = fake.worktree("wt-crm-fix")
    _owner(fake, p, "gcp-crm")
    fake.worktree("wt-gcp-mail", branch="mail-fix")
    assert wt_of(fake, "wt-crm-fix").why == "a lane worktree (owner gcp-crm)"
    assert wt_of(fake, "wt-gcp-mail").why == "a lane worktree"


def test_a_worktree_with_another_worktree_inside_stays(fake):
    outer = fake.worktree("wt-outer")
    (outer / ".claude" / "worktrees").mkdir(parents=True)
    fake.worktree("wt-outer/.claude/worktrees/wt-agent-1")
    os.utime(outer, (NOW - 3 * H, NOW - 3 * H))
    assert wt_of(fake, "wt-outer").why == "another worktree is inside it"


def test_has_link_sees_a_windows_junction(tmp_path):
    if os.name != "nt":
        pytest.skip("a junction exists on Windows only")
    import _winapi

    target = tmp_path / "target"
    (target / "deep").mkdir(parents=True)
    tree = tmp_path / "tree"
    tree.mkdir()
    _winapi.CreateJunction(str(target), str(tree / "node_modules"))
    assert not os.path.islink(tree / "node_modules")  # so only the junction clause sees it
    assert sweep._has_link(str(tree))


def test_after_a_refused_removal_the_branch_stays_local_and_remote(fake):
    fake.worktree("wt-done", branch="old", head="ccc")
    _merged_branch(fake)
    _merged_branch(fake, remote=True)
    fake.worktree_sh = _remove_like_worktree_sh(fake, code=1)
    plan = sweep.sweep(str(fake.top), apply=True, scan=True, log=lambda _m: None)[1]
    assert verdict(plan, "local", "old").why == "checked out in a worktree that stays"
    assert verdict(plan, "remote", "old").why == "checked out in a worktree that stays"
    assert not [a for a, _, _ in fake.calls if a[1:3] == ("branch", "-D") or "push" in a]


def test_apply_reads_the_open_prs_again_before_the_branch_deletes(fake):
    _merged_branch(fake)
    _merged_branch(fake, remote=True)
    _merged_branch(fake, name="other", sha="ooo")
    fake.open_now = [{"headRefName": "feature", "baseRefName": "old"}]  # opened after the plan
    logs: list[str] = []
    sweep.sweep(str(fake.top), apply=True, scan=True, log=logs.append)
    calls = [a for a, _, _ in fake.calls]
    assert ("git", "branch", "-D", "old") not in calls
    assert not [a for a in calls if "push" in a]
    assert ("git", "branch", "-D", "other") in calls
    assert any("became the head or base of an open PR" in m for m in logs), logs


def test_no_branch_is_deleted_when_the_open_prs_cannot_be_read_again(fake):
    _merged_branch(fake)
    _merged_branch(fake, remote=True)
    fake.gh_open_code = 1
    logs: list[str] = []
    sweep.sweep(str(fake.top), apply=True, scan=True, log=logs.append)
    assert fake.mutating() == []
    assert any("cannot be read again" in m for m in logs), logs


def test_each_remote_batch_reads_the_remote_tips_just_before_its_push(fake):
    plan = [sweep.Verdict("remote", f"b{i}", True, "x", branch=f"b{i}", sha=f"s{i}") for i in range(150)]
    fake.remote_tips = {f"b{i}": f"s{i}" for i in range(150)}
    done = sweep.apply_remote(plan, str(fake.top), log=lambda _m: None, open_refs=set(), batch=100)
    verbs = [a[1] for a, _, _ in fake.calls]
    assert verbs == ["ls-remote", "push", "ls-remote", "push"]
    assert all("--atomic" in a for a, _, _ in fake.calls if a[1] == "push")
    assert len(done) == 150


def test_the_report_lists_closed_unmerged_rows_apart(fake, capsys):
    fake.worktree("wt-done", in_main=False)
    fake.pr(7, "wt-done", "aaa", state="CLOSED")
    assert sweep.main(["--repo", str(fake.top)]) == 0
    out = capsys.readouterr().out
    assert "closed, not merged: 1 rows, and they stay; only --include-closed lets them go" in out
    assert "git worktree lock" in out


# --- small helpers ----------------------------------------------------------------


def test_worktree_sh_args_and_bash_paths():
    assert sweep.bash_path("C:\\wt") == "/c/wt"
    assert sweep.bash_path("/home/dev/wt") == "/home/dev/wt"
    assert sweep.worktree_sh_args("/home/dev/wt-fix-1") == ("/home/dev/wt", "fix-1")
    assert sweep.worktree_sh_args("/home/dev/scratch") is None
    assert sweep.worktree_sh_args("/home/dev/wt-") is None


# --- task 7210: the timer passes --mine -------------------------------------------


def _mine(fake: Fake, apply: bool = False):
    return sweep.sweep(str(fake.top), apply, True, lambda *_: None, mine=True)[1]


def test_mine_keeps_the_worktree_and_the_branches_of_another_author(fake):
    fake.sessions = [{"name": "x", "state": "done"}]
    fake.worktree("wt-theirs", head="ttt", in_main=False, age_h=48)
    fake.pr(7, "wt-theirs", "ttt", author="other")
    fake.worktree("wt-ours", head="ooo", in_main=False, age_h=48)
    fake.pr(8, "wt-ours", "ooo")
    for name, sha, author in (("theirs", "bbb", "other"), ("ours", "ccc", "me")):
        fake.local.append((name, sha, NOW - 48 * H))
        fake.remote.append((name, sha, NOW - 48 * H))
        fake.pr(ord(name[0]), name, sha, author=author)
    plan = _mine(fake)
    assert "another author" in verdict(plan, "worktree", str(fake.tmp / "wt-theirs")).why
    assert verdict(plan, "worktree", str(fake.tmp / "wt-ours")).remove
    for kind in ("local", "remote"):
        assert not verdict(plan, kind, "theirs").remove
        assert verdict(plan, kind, "ours").remove


def test_mine_keeps_a_branch_when_only_one_of_its_prs_is_of_another_author(fake):
    fake.remote.append(("shared", "bbb", NOW - 48 * H))
    fake.pr(1, "shared", "bbb")
    fake.pr(2, "shared", "old", author="other")
    assert not verdict(_mine(fake), "remote", "shared").remove


def test_mine_keeps_everything_when_the_login_or_the_author_is_not_known(fake):
    fake.worktree("wt-a")
    fake.remote.append(("a", "bbb", NOW - 48 * H))
    fake.pr(1, "a", "bbb")
    fake.me = ""
    plan = _mine(fake)
    assert not any(v.remove for v in plan)
    assert "not known" in verdict(plan, "remote", "a").why
    fake.me = "me"
    fake.prs[0]["author"] = None
    assert not verdict(_mine(fake), "remote", "a").remove


def test_a_timer_drops_no_registration_of_a_gone_folder(fake):
    """It can be the only ref to an unpushed commit: a detached HEAD."""
    fake.worktrees.append({"path": fake.tmp / "wt-gone", "head": "ttt", "branch": "", "prunable": True})
    assert not verdict(_mine(fake, apply=True), "worktree", str(fake.tmp / "wt-gone")).remove
    assert fake.mutating() == []


def _transcript(fake, monkeypatch, state, record=None):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(fake.tmp / "cfg"))
    fake.sessions = [{"name": "x", "state": state, "sessionId": "abc-1", "pid": 7}]
    if record:
        folder = fake.tmp / "cfg" / "projects" / "p"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "abc-1.jsonl").write_text(record + "\n", encoding="utf-8")


def test_a_timer_keeps_a_tree_that_a_live_session_works_in(fake, monkeypatch):
    """The session waits for two days on a person. Its cwd is the main checkout, and there is no owner file."""
    fake.worktree("wt-a", age_h=48)
    fake.worktree("wt-a-2", age_h=48)
    tree, other = str(fake.tmp / "wt-a"), str(fake.tmp / "wt-a-2")
    for state in ("working", "blocked", "idle"):
        _transcript(fake, monkeypatch, state, '{"type":"assistant","input":"cd ~/wt-a && ls"}')
        plan = _mine(fake)
        assert "works in it" in verdict(plan, "worktree", tree).why
        assert verdict(plan, "worktree", other).remove
    _transcript(fake, monkeypatch, "working", '{"type":"assistant","text":"I work in wt-a."}')  # the end of a sentence
    assert not verdict(_mine(fake), "worktree", tree).remove
    _transcript(fake, monkeypatch, "done")
    assert verdict(_mine(fake), "worktree", tree).remove
    _transcript(fake, monkeypatch, "working", '{"type":"user","result":"wt-a wt-a-2"}')  # a list that a tool printed
    assert verdict(_mine(fake), "worktree", tree).remove


def test_a_timer_keeps_a_tree_that_only_a_sub_agent_works_in(fake, monkeypatch):
    fake.worktree("wt-a", age_h=48)
    _transcript(fake, monkeypatch, "working", '{"type":"assistant"}')
    sub = fake.tmp / "cfg" / "projects" / "p" / "abc-1" / "subagents"
    sub.mkdir(parents=True)
    (sub / "agent-1.jsonl").write_text('{"type":"assistant","input":"cd ~/wt-a"}\n', encoding="utf-8")
    assert "works in it" in verdict(_mine(fake), "worktree", str(fake.tmp / "wt-a")).why


@pytest.mark.parametrize("sub", ["", "/subagents/agent-1"])
def test_a_timer_keeps_a_tree_that_only_the_origin_of_a_copy_names(fake, monkeypatch, sub):
    """A copy starts at the last compaction. The old actions are in the origin of its origin."""
    fake.worktree("wt-a", age_h=48)
    tree, cfg = str(fake.tmp / "wt-a"), fake.tmp / "cfg"
    _transcript(fake, monkeypatch, "working", '{"type":"assistant"}')
    f = cfg / "projects" / "p" / f"old-1{sub}.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text('{"type":"assistant","input":"cd ~/wt-a"}\n', encoding="utf-8")
    assert verdict(_mine(fake), "worktree", tree).remove  # no link to the session that lives
    for sid, older in (("abc-1", "mid-1"), ("mid-1", "old-1"), ("old-1", "abc-1")):  # the last one is a circle
        d = cfg / "jobs" / sid[:8]
        d.mkdir(parents=True)
        (d / "state.json").write_text(json.dumps({"copiedFromSessionId": older}), encoding="utf-8")
    assert "works in it" in verdict(_mine(fake), "worktree", tree).why
    (cfg / "jobs" / "mid-1" / "state.json").write_text("{cut", encoding="utf-8")
    assert "cannot be read" in verdict(_mine(fake), "worktree", tree).why
    (cfg / "jobs" / "mid-1" / "state.json").unlink()
    assert verdict(_mine(fake), "worktree", tree).remove
    (cfg / "jobs" / "mid-1" / "state.json").mkdir()
    assert "cannot be read" in verdict(_mine(fake), "worktree", tree).why


@pytest.mark.parametrize("sub", [False, True])
def test_a_timer_keeps_a_tree_of_a_lane_that_the_keeper_moved(fake, monkeypatch, sub):
    """Task 7141: after an account change, the keeper moves the origin, and the copy does not name it."""
    fake.worktree("wt-a", age_h=48)
    tree = str(fake.tmp / "wt-a")
    _transcript(fake, monkeypatch, "working", '{"type":"assistant"}')
    f = fake.tmp / "cfg" / "switched-sessions" / "p" / "old-1.jsonl"
    f.parent.mkdir(parents=True)
    if sub:  # the keeper moves the transcript, and the ones of the sub-agents stay
        f.write_text('{"type":"assistant"}\n', encoding="utf-8")
        f = fake.tmp / "cfg" / "projects" / "p" / "old-1" / "subagents" / "agent-1.jsonl"
        f.parent.mkdir(parents=True)
    f.write_text('{"type":"assistant","input":"cd ~/wt-a"}\n', encoding="utf-8")
    assert "continues in a copy" in verdict(_mine(fake), "worktree", tree).why
    os.utime(f, (time.time() - 29 * 86400,) * 2)
    assert "continues in a copy" in verdict(_mine(fake), "worktree", tree).why
    os.utime(f, (time.time() - 31 * 86400,) * 2)
    assert verdict(_mine(fake), "worktree", tree).remove


def test_a_timer_keeps_a_tree_when_it_cannot_read_a_moved_transcript(fake, monkeypatch):
    fake.worktree("wt-a", age_h=48)
    _transcript(fake, monkeypatch, "working", '{"type":"assistant"}')
    (fake.tmp / "cfg" / "switched-sessions" / "p" / "old-1.jsonl").mkdir(parents=True)
    assert "moved transcript cannot be read" in verdict(_mine(fake), "worktree", str(fake.tmp / "wt-a")).why


def test_a_timer_keeps_a_tree_when_it_cannot_read_the_live_sessions(fake, monkeypatch):
    fake.worktree("wt-a", age_h=48)
    tree = str(fake.tmp / "wt-a")
    _transcript(fake, monkeypatch, "working")
    assert "no transcript" in verdict(_mine(fake), "worktree", tree).why
    _transcript(fake, monkeypatch, "working", '{"type":"assistant"}')
    fake.sessions.append({"name": "new", "state": "idle", "sessionId": "abc-2", "pid": 8})  # it did no work yet
    assert verdict(_mine(fake), "worktree", tree).remove
    monkeypatch.setattr(sweep, "_named_trees", lambda f: (_ for _ in ()).throw(OSError()))
    assert "cannot be read" in verdict(_mine(fake), "worktree", tree).why
    fake.sessions = None
    assert "not known" in verdict(_mine(fake), "worktree", tree).why


def test_a_timer_waits_a_day_for_a_tree_with_no_owner_file(fake):
    fake.sessions = [{"name": "x", "state": "done"}]
    fake.worktree("wt-new", age_h=23)
    fake.worktree("wt-old", age_h=25)
    plan = _mine(fake)
    assert "limit 24 h" in verdict(plan, "worktree", str(fake.tmp / "wt-new")).why
    assert verdict(plan, "worktree", str(fake.tmp / "wt-old")).remove


def test_a_timer_reads_an_empty_session_list_as_not_known(fake):
    fake.worktree("wt-a", age_h=48)
    (fake.tmp / "gitdirs" / "wt-a" / sweep.LANE_FILE).write_text("forge-abc\n", encoding="utf-8")
    fake.sessions = []
    assert "no session list" in verdict(_mine(fake), "worktree", str(fake.tmp / "wt-a")).why


def test_no_removal_starts_near_the_end_of_the_job(fake, monkeypatch):
    fake.worktree("wt-a", age_h=48)
    fake.sessions = [{"name": "x", "state": "done"}]
    fake.worktree_sh = lambda argv, env: (0, "")
    monkeypatch.setenv("METORITE_DEADLINE", str(NOW + 1700))
    _mine(fake, apply=True)
    assert not any("worktree.sh" in " ".join(a) for a, _, _ in fake.calls)
    monkeypatch.setenv("METORITE_DEADLINE", str(NOW + 1900))
    limits = []
    monkeypatch.setattr(sweep, "remove_worktree", lambda v, facts, bash, limit: limits.append(limit) or (True, "removed"))
    _mine(fake, apply=True)
    assert limits == [1840]


def test_no_branch_goes_near_the_end_of_the_job(fake, monkeypatch):
    _merged_branch(fake)
    _merged_branch(fake, remote=True)

    def deletes():
        return [a for a, _, _ in fake.calls if a[1:3] == ("branch", "-D") or "push" in a]

    monkeypatch.setenv("METORITE_DEADLINE", str(NOW + 999))
    _mine(fake, apply=True)
    assert not deletes()
    monkeypatch.setenv("METORITE_DEADLINE", str(NOW + 1001))
    _mine(fake, apply=True)
    assert len(deletes()) == 2


def test_the_time_of_a_removal_is_read_after_the_second_look(fake, monkeypatch):
    """The second look can take minutes on a slow disk."""
    fake.worktree("wt-a", age_h=48)
    fake.sessions = [{"name": "x", "state": "done"}]
    monkeypatch.setenv("METORITE_DEADLINE", str(NOW + 1900))
    looks = []

    def late(cwd):  # the plan is the first look
        looks.append(cwd)
        if len(looks) > 1:
            monkeypatch.setattr(sweep, "clock", lambda: NOW + 300)

    fake.on_status = late
    monkeypatch.setattr(sweep, "remove_worktree", lambda *a: pytest.fail("it started too near the end"))
    _mine(fake, apply=True)
    assert len(looks) == 2


def test_a_timer_looks_again_with_its_own_session_rule(fake, monkeypatch):
    """The list can turn empty between the plan and the removal."""
    fake.worktree("wt-a", age_h=48)
    fake.sessions = [{"name": "x", "state": "done"}]
    assert verdict(_mine(fake), "worktree", str(fake.tmp / "wt-a")).remove
    fake.on_status = lambda cwd: setattr(fake, "sessions", [])
    monkeypatch.setattr(sweep, "remove_worktree", lambda *a: pytest.fail("it removed a tree with no session list"))
    _mine(fake, apply=True)


@pytest.mark.parametrize("mine", [True, False])
def test_the_mine_flag_reaches_the_rules(fake, monkeypatch, mine):
    seen = []
    monkeypatch.setattr(sweep, "gather", lambda *a, **k: seen.append(k["mine"]))
    sweep.main(["--repo", str(fake.top), *(["--mine"] if mine else [])])
    assert seen == [mine]


def test_a_timer_pass_with_no_pr_state_is_a_failed_pass(fake, capsys):
    args = ["--repo", str(fake.top), "--mine"]
    assert sweep.main(args) == 0
    fake.gh_code = 1
    assert sweep.main(args) == 1
    assert sweep.main(args[:2]) == 0  # a person reads this one


@pytest.mark.parametrize("name", ["ishaan-mail", "auto-revert/123"])
def test_mine_keeps_a_branch_with_the_name_of_another_person(fake, name):
    fake.local.append((name, "bbb", NOW - 48 * H))
    fake.ancestors.add(("bbb", MAIN))
    assert "another person" in verdict(_mine(fake), "local", name).why


def test_without_mine_the_author_changes_nothing(fake):
    fake.remote.append(("a", "bbb", NOW - 48 * H))
    fake.pr(1, "a", "bbb", author="other")
    assert verdict(dry(fake)[1], "remote", "a").remove


def test_the_git_limit_is_never_shorter_than_the_setting(fake, monkeypatch):
    seen = []
    monkeypatch.setattr(sweep, "run", lambda argv, cwd=None, timeout=0, env=None: seen.append(timeout))
    monkeypatch.setattr(sweep, "GIT_TIMEOUT", 900.0)
    sweep.git("status")
    sweep.git("push", timeout=1200)
    assert seen == [900.0, 1200]
