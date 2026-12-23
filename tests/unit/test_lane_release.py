"""Fence for LANE-LIFE-2 (task 4630): lane_release.sh, the metorite-lane file of
`worktree.sh new`, and `reaper.recheck_lane_process`.

Spec: docs/home_box.md §3.11.2 and §3.11.4.

Every test runs on temp git repos, temp folders and fakes. A fake answers each
`gh` and `docker` call, and a fake records each signal. No test reads the real
`~/lanes`, `claude agents`, `/proc` or the real containers, and no test sends a
signal to a real process.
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

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts" / "home_server")]

import idle_work  # noqa: E402
import lane_release as lr  # noqa: E402
import reaper  # noqa: E402

pytestmark = pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None,
                                reason="the release runs on Linux only")

OLD = "2026-01-01T00:00:00+00:00"  # older than one hour: IDLE-0 rule 2 lets it go
UID = 1000
LANE = "lane-a"
FAKE_DEV_UP = '#!/usr/bin/env bash\necho "$PWD $*" >> "$LR_MARKS/dev_up"\n'
FAKE_DEV_DB = '#!/usr/bin/env bash\necho "slot=${METORITE_SCRATCH_SLOT:-} $*" >> "$LR_MARKS/dev_db"\n'
CLAUDE = "/home/dev/.local/bin/claude --remote-control"


def _git(cwd: Path, *args: str, env: dict | None = None) -> str:
    full = {**os.environ, "GIT_AUTHOR_DATE": OLD, "GIT_COMMITTER_DATE": OLD, **(env or {})}
    full = {k: v for k, v in full.items() if v is not None}  # None unsets a name
    r = subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd, env=full,
                       check=True, capture_output=True, text=True, encoding="utf-8")
    return r.stdout


class Box:
    """A temp repo with worktrees, a lanes folder, and fakes for each outside call."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.origin = tmp / "origin.git"
        _git(tmp, "init", "-q", "--bare", str(self.origin))
        self.main = tmp / "app"
        (self.main / "scripts").mkdir(parents=True)
        shutil.copy(ROOT / "scripts" / "worktree.sh", self.main / "scripts" / "worktree.sh")
        for name, body in (("dev_up.sh", FAKE_DEV_UP), ("dev_db.sh", FAKE_DEV_DB)):
            (self.main / "scripts" / name).write_text(body, encoding="utf-8", newline="\n")
        (self.main / ".gitignore").write_text(".dev_up/\n", encoding="utf-8")
        _git(self.main, "init", "-q", "-b", "main")
        _git(self.main, "add", "-A")
        _git(self.main, "commit", "-q", "-m", "init")
        _git(self.main, "remote", "add", "origin", str(self.origin))
        _git(self.main, "push", "-q", "origin", "main")
        self.wt_root = str(tmp / "wt")
        self.lanes = tmp / "lanes"
        self.lanes.mkdir()
        self.marks = tmp / "marks"
        self.marks.mkdir()
        self.projects = tmp / "projects"
        self.projects.mkdir()
        self.keep = tmp / "idle-keep.txt"
        self.state(LANE, "free")
        self.docker_ps = ""  # the lines of `docker ps -a --format <names, starter, state>`
        self.dev_up_names: dict[str, str] = {}  # worktree path -> container names
        self.pg_clients: dict[str, str] = {}  # container -> count of clients
        self.prs: dict[str, list[dict]] = {}  # branch -> PRs
        self.merged: dict[str, set[str]] = {}  # branch -> merged heads
        self.calls: list[list[str]] = []
        self.signals: list[tuple[int, int]] = []
        self.released: list[tuple[str, dict]] = []
        self.agents: list[dict] = []
        self.procs: list[reaper.Proc] = []
        self.starts: dict[int, int] = {}
        self.cwds: dict[int, str] = {}
        self.environs: dict[int, dict[str, str]] = {}
        self.runs: list[dict] | None = []
        self.busy: set[str] = set()
        self.self_pid = 1
        self.docker_filter_fail = False

    def state(self, lane: str, state: str, session: str = "-") -> None:
        row = "\t".join([lane, state, "-", "-", "2026-12-01T00:00:00Z", session, "-", "-", "test"])
        (self.lanes / "state.tsv").write_text(f"# machine=box updated=2026-12-01T00:00:00Z\n{row}\n",
                                              encoding="utf-8")

    def tree(self, slug: str, lane: str | None = LANE, *, merged: bool = True) -> Path:
        """A pushed worktree. `lane` goes to its metorite-lane file (None: no file)."""
        path = Path(f"{self.wt_root}-{slug}")
        _git(self.main, "worktree", "add", "-q", "-b", slug, str(path), "main")
        (path / f"{slug}.txt").write_text(slug, encoding="utf-8")
        _git(path, "add", "-A")
        _git(path, "commit", "-q", "-m", slug)
        _git(path, "push", "-q", "origin", slug)
        if lane:
            f = Path(_git(path, "rev-parse", "--git-path", "metorite-lane").strip())
            (f if f.is_absolute() else path / f).write_text(lane + "\n", encoding="utf-8")
        if merged:
            self.merged[slug] = {_git(path, "rev-parse", "HEAD").strip()}
        return path

    def runner(self, argv, cwd=None, timeout=120, env=None):
        argv = list(argv)
        self.calls.append(argv)
        if argv[0] == "gh":
            branch = argv[argv.index("--head") + 1]
            return 0, json.dumps(self.prs.get(branch, []))
        if argv[0] == "docker":
            if argv[1:3] == ["ps", "-a"] and "--filter" in argv:
                if self.docker_filter_fail:
                    return 1, ""
                path = argv[argv.index("--filter") + 1].split("=", 2)[2]
                return 0, self.dev_up_names.get(path, "")
            if argv[1:3] == ["ps", "-a"]:
                return 0, self.docker_ps
            if argv[1] == "exec":
                return 0, self.pg_clients.get(argv[2], "0") + "\n"
            return 1, ""
        return idle_work.run(argv, cwd, timeout=timeout,
                             env={**(env or {}), "LR_MARKS": str(self.marks)})

    def release(self, mode: str = "on", **kw) -> lr.Release:
        args = dict(
            lane=LANE, repo=self.main, lanes_dir=self.lanes, projects=self.projects, keep_file=self.keep,
            wt_root=self.wt_root, mode=mode, machine="box", runner=self.runner,
            agents=lambda: self.agents, open_runs=lambda: self.runs,
            releaser=lambda rid, h: self.released.append((rid, h)) or True,
            procs=lambda: self.procs, uid=UID, self_pid=self.self_pid, start_of=self.starts.get,
            cwd_of=self.cwds.get, environ_of=lambda pid: self.environs.get(pid, {}),
            stop=lambda pid, start, log=print: self.signals.append((pid, start)) or "term",
            busy_paths=lambda: self.busy, merged_heads=lambda b: self.merged.get(b, set()),
            out=lambda s: None, lease_dir=self.tmp / "lease",
        )
        args.update(kw)
        return lr.Release(**args)

    def proc(self, pid: int, ppid: int, cmd: str, cwd: str | None = None, uid: int = UID,
             env: dict | None = None) -> None:
        self.procs.append(reaper.Proc(pid, ppid, 100, uid, cmd, pid * 10))
        self.starts[pid] = pid * 10
        if cwd:
            self.cwds[pid] = cwd
        if env is not None:
            self.environs[pid] = env

    def mark(self, name: str) -> list[str]:
        f = self.marks / name
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []


@pytest.fixture()
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


def _snapshot(path: Path) -> dict[str, tuple[bytes, int]]:
    out = {}
    for p in sorted(path.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(path))] = (p.read_bytes(), p.stat().st_mtime_ns)
    return out


def _log(box: Box) -> list[list[str]]:
    f = box.lanes / "release.log"
    return [ln.split("\t") for ln in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


# -- the refusals ------------------------------------------------------------


def test_a_worktree_with_uncommitted_work_is_refused_and_stays_byte_equal(box):
    path = box.tree("dirty")
    (path / "dirty.txt").write_text("changed", encoding="utf-8")
    (path / "new.txt").write_text("untracked", encoding="utf-8")
    old = time.time() - 7200
    for f in ("dirty.txt", "new.txt"):
        os.utime(path / f, (old, old))
    box.dev_up_names[str(path)] = "metorite-dev-dirty-pg"
    box.proc(500, 1, "bash -c 'sleep 999'", cwd=str(path))
    before = _snapshot(path)
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert _snapshot(path) == before
    assert path.is_dir()
    assert box.mark("dev_up") == []
    assert box.signals == []
    line = _log(box)[-1]
    assert line[2] == "FREED" and line[3] == "-"
    assert "uncommitted or untracked" in line[-1]


def test_another_lanes_worktree_is_refused_and_left_alone(box):
    run_mapped = box.tree("x-mt-1234abcd", lane="lane-b")
    unmapped = box.tree("other", lane="lane-b")
    box.dev_up_names[str(run_mapped)] = "metorite-dev-x-pg"
    box.dev_up_names[str(unmapped)] = "metorite-dev-other-pg"
    box.runs = [{"id": "r1", "task_id": "1234abcd-0000", "agent_host": "box", "agent_label": LANE,
                 "status": "in_progress"}]
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert run_mapped.is_dir() and unmapped.is_dir()
    assert box.mark("dev_up") == []
    refused = _log(box)[-1][-1]
    assert f"{run_mapped}: its metorite-lane file names lane-b" in refused
    assert str(unmapped) not in refused  # not of this lane: no word about it


def test_another_lanes_process_is_never_signalled(box):
    path = box.tree("mine")
    own = box.tree("mine2")
    box.agents = [{"name": LANE, "sessionId": "s-a", "id": "a1", "pid": 100, "status": "idle"},
                  {"name": "lane-b", "sessionId": "s-b", "id": "b1", "pid": 200, "status": "idle"}]
    box.proc(100, 1, CLAUDE)
    box.proc(200, 1, CLAUDE)
    box.proc(300, 200, "bash -c 'npm run dev'", cwd=str(path))  # lane-b works in our tree
    box.proc(310, 1, "bash -c 'sleep 999'", cwd=str(path), env={"CLAUDE_PID": "200"})  # an orphan of lane-b
    box.proc(320, 100, "bash -c 'npm run dev'", cwd=str(path), uid=UID + 1)  # another user
    box.proc(330, 100, "node mcp-server.js", cwd="/home/dev/Metorite")  # outside the tree
    box.proc(340, 100, "bash -c 'uvicorn app'", cwd=str(own / "sub"))  # the lane's own, in its own tree
    box.proc(350, 100, "bash -c 'uvicorn app'", cwd=str(path))  # the lane's own, beside lane-b
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert box.signals == [(340, 3400)]  # 350 stays with the worktree that lane-b uses
    refused = _log(box)[-1][-1]
    assert "pid 300: under a session of another lane" in refused
    assert "pid 310: an orphan of session 200" in refused
    assert "pid 320: a process of another user" in refused
    assert path.is_dir() and not own.exists()


def test_a_test_of_another_lane_keeps_the_stack_and_the_set_of_the_worktree(box):
    t1 = box.tree("t1")
    box.dev_up_names[str(t1)] = "metorite-dev-t1-pg"
    box.docker_ps = f"metorite-scratch-console-s2\t{t1}\trunning"
    box.agents = [{"name": "lane-b", "sessionId": "b", "pid": 700, "status": "idle"}]
    box.proc(700, 1, CLAUDE, cwd="/home/dev/Metorite")
    box.proc(701, 700, "bash -c 'uv run pytest'", cwd=str(t1))
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert box.mark("dev_up") == [] and box.mark("dev_db") == [] and box.signals == []
    assert t1.is_dir()
    assert "pid 701: under a session of another lane" in _log(box)[-1][-1]


def test_a_self_release_keeps_the_set_of_the_callers_background_test(box):
    t = box.tree("bgtest")
    elsewhere = box.tree("free2")
    _self_box(box)
    box.docker_ps = f"metorite-scratch-console-s2\t{t}\trunning\nmetorite-scratch-console-s3\t{elsewhere}\trunning"
    # The caller's background test runs outside both trees, on slot 2.
    box.proc(720, 100, "python -m pytest", cwd="/home/dev/Metorite", env={"METORITE_SCRATCH_SLOT": "2"})
    box.release(self_session="me", cwd="/tmp").run()
    assert box.mark("dev_db") == ["slot=3 --down"]
    assert "set s2: it has a user: pid 720 has METORITE_SCRATCH_SLOT=2" in _log(box)[-1][-1]


def test_a_slot_set_with_a_live_user_stays_and_a_free_one_goes(box):
    path = box.tree("db")
    box.docker_ps = "\n".join([
        f"metorite-scratch-console-s2\t{path}\trunning",
        f"metorite-scratch-tenant-s2\t{path}\trunning",
        f"metorite-scratch-console-s4\t{path}\trunning",
        "metorite-scratch-tenant-s4\t\trunning",
        f"metorite-scratch-console-s5\t{path}\trunning",
        f"metorite-scratch-console-s3\t{path}\trunning",
        f"metorite-scratch-tenant-s3\t{path}\trunning",
        "metorite-scratch-console-s7\t/home/dev/wt-someone-else\trunning",
    ])
    box.proc(400, 1, "python -m pytest", env={"METORITE_SCRATCH_SLOT": "2"})
    box.proc(410, 1, "python -m pytest",
             env={"TENANT_LADDER_DATABASE_URL": "postgresql+psycopg://acb:acb@127.0.0.1:5474/acb_tenant"})
    box.pg_clients["metorite-scratch-console-s5"] = "1"
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert box.mark("dev_db") == ["slot=3 --down"]
    refused = _log(box)[-1][-1]
    assert "set s2: it has a user: pid 400 has METORITE_SCRATCH_SLOT=2" in refused
    assert "set s4: it has a user: pid 410 names a port of the set" in refused
    assert "set s5: it has a user: 1 client(s) in pg_stat_activity" in refused
    assert "s7" not in refused  # a set of another worktree: not ours to judge
    assert _log(box)[-1][5] == "s3"


def test_the_default_set_never_goes(box):
    path = box.tree("dflt")
    box.docker_ps = f"metorite-scratch-console\t{path}\trunning\nmetorite-scratch-tenant\t{path}\trunning"
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert box.mark("dev_db") == []
    assert "the default set never goes" in _log(box)[-1][-1]


def test_a_session_in_idle_keep_is_refused_and_nothing_changes(box):
    path = box.tree("kept")
    box.dev_up_names[str(path)] = "metorite-dev-kept-pg"
    box.agents = [{"name": LANE, "sessionId": "sid-kept", "id": "k1", "pid": 100, "status": "idle"}]
    box.keep.write_text("# keep these\nsid-kept\n", encoding="utf-8")
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert path.is_dir() and box.mark("dev_up") == [] and box.signals == []
    assert not [c for c in box.calls if c[0] in ("docker", "gh")]
    assert "idle-keep.txt (IDLE-0 rule 7)" in _log(box)[-1][-1]


def test_a_file_change_in_the_last_hour_keeps_the_worktree(box):
    path = box.tree("fresh")
    _git(path, "commit", "-q", "--allow-empty", "-m", "now",
         env={"GIT_AUTHOR_DATE": None, "GIT_COMMITTER_DATE": None})
    _git(path, "push", "-q", "origin", "fresh")
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert path.is_dir()
    assert "IDLE-0 rule 2" in _log(box)[-1][-1]


def test_a_person_branch_and_a_person_pr_are_refused(box):
    p1 = box.tree("ishaan-x")
    p2 = box.tree("plain")
    box.prs["plain"] = [{"number": 9, "state": "MERGED", "author": {"login": "ishaanpilar"}}]
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert p1.is_dir() and p2.is_dir()
    refused = _log(box)[-1][-1]
    assert "the branch of a person" in refused and "by a person (ishaanpilar)" in refused


def test_a_pending_handover_keeps_the_worktree(box):
    path = box.tree("handed")
    head = _git(path, "rev-parse", "HEAD").strip()
    (box.lanes / "merge-bot-queue.tsv").write_text(
        f"# header\n12\tmt-1\t{path}\t{LANE}\t{head}\tLOW\tnote\n", encoding="utf-8")
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert path.is_dir()
    assert "PR 12 is held by the merge bot" in _log(box)[-1][-1]


# -- the full release ----------------------------------------------------------


def test_a_free_lane_loses_its_stack_its_set_and_its_merged_worktree(box):
    path = box.tree("done")
    box.dev_up_names[str(path)] = "metorite-dev-done-pg metorite-dev-done-redis"
    box.docker_ps = f"metorite-scratch-console-s3\t{path}\trunning\nmetorite-scratch-tenant-s3\t{path}\texited"
    box.runs = [{"id": "r9", "task_id": "abcdef12", "agent_host": "box", "agent_label": LANE,
                 "status": "in_progress"}]
    assert box.release().run() == lr.EXIT_FREED
    assert not path.exists()
    assert box.mark("dev_up") == [f"{path} --down"]
    assert box.mark("dev_db") == ["slot=3 --down"]
    assert box.released and box.released[0][0] == "r9"
    assert box.released[0][1]["to"] == {"lane": LANE}
    assert all(box.released[0][1][k] for k in ("done", "left", "next"))
    line = _log(box)[-1]
    assert line[1:4] == [LANE, "FREED", str(path)]
    assert line[4] == str(path) and line[5] == "s3" and line[7] == "r9" and line[8] == "-"
    remove = [c for c in box.calls if c[:1] == ["bash"] and c[-2:] == ["remove", "done"]]
    assert remove and "--force" not in remove[0]


def test_an_unmerged_worktree_and_an_open_pr_stay(box):
    a = box.tree("open")
    b = box.tree("unmerged", merged=False)
    box.prs["open"] = [{"number": 5, "state": "OPEN", "author": {"login": "bot"}}]
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert a.is_dir() and b.is_dir()
    refused = _log(box)[-1][-1]
    assert "open PR 5" in refused and "not merged at its HEAD" in refused


def test_a_run_of_the_same_lane_on_another_machine_is_never_released(box):
    """Two machines can hold a lane of one name. Each gives back its own runs only."""
    box.tree("done")
    box.runs = [{"id": "far", "task_id": "x", "agent_host": "other-box", "agent_label": LANE, "status": "in_progress"},
                {"id": "none", "task_id": "y", "agent_label": LANE, "status": "in_progress"},
                {"id": "near", "task_id": "z", "agent_host": "box", "agent_label": LANE, "status": "in_progress"}]
    assert box.release().run() == lr.EXIT_FREED
    assert [rid for rid, _ in box.released] == ["near"]


def test_a_live_session_keeps_its_runs(box):
    box.tree("live")
    box.agents = [{"name": LANE, "sessionId": "s", "id": "a", "pid": 100, "status": "idle"}]
    box.proc(100, 1, CLAUDE)
    box.runs = [{"id": "r1", "task_id": "x", "agent_host": "box", "agent_label": LANE, "status": "in_progress"}]
    assert box.release().run() == lr.EXIT_FREED
    assert box.released == []


def test_dry_mode_changes_nothing_and_writes_no_log(box):
    path = box.tree("dry")
    box.dev_up_names[str(path)] = "metorite-dev-dry-pg"
    said = []
    assert box.release(mode="dry", out=said.append).run() == lr.EXIT_FREED
    assert path.is_dir() and box.mark("dev_up") == []
    assert not (box.lanes / "release.log").exists()
    assert any("would remove the merged worktree" in s for s in said)
    assert any("would stop the dev stack" in s for s in said)


# -- the exit codes ------------------------------------------------------------


def test_a_working_lane_exits_4_and_changes_nothing(box):
    path = box.tree("w")
    box.state(LANE, "working")
    assert box.release().run() == lr.EXIT_WORKING
    box.state(LANE, "free")
    box.agents = [{"name": LANE, "sessionId": "s", "pid": 100, "status": "busy"}]
    assert box.release().run() == lr.EXIT_WORKING
    assert path.is_dir() and not (box.lanes / "release.log").exists()


def test_premerge_in_a_lane_worktree_exits_4(box):
    path = box.tree("pm")
    box.proc(600, 1, "bash scripts/premerge.sh 12", cwd=str(path))
    assert box.release().run() == lr.EXIT_WORKING
    assert path.is_dir()


def test_what_cannot_be_read_exits_3(box):
    (box.lanes / "state.tsv").unlink()
    assert box.release().run() == lr.EXIT_UNREAD
    box.state("lane-other", "free")
    assert box.release().run() == lr.EXIT_UNREAD  # no row for the lane
    box.state(LANE, "free")
    assert box.release(agents=lambda: None).run() == lr.EXIT_UNREAD
    assert box.release(procs=lambda: None).run() == lr.EXIT_UNREAD
    assert not (box.lanes / "release.log").exists()


def test_mode_and_usage(box):
    assert lr.mode_of({}) == "dry"
    assert lr.mode_of({"KEEPER_LIFE_MODE": "ON"}) == "on"
    assert lr.mode_of({"KEEPER_LIFE_MODE": "off"}) == "off"
    assert lr.mode_of({"KEEPER_LIFE_MODE": "yes"}) == "off"
    assert lr.main(["lane-a"], env={"KEEPER_LIFE_MODE": "off"}) == lr.EXIT_USAGE
    assert lr.main([], env={}) == lr.EXIT_USAGE
    assert lr.main(["bad name!"], env={}) == lr.EXIT_USAGE


def test_main_holds_the_lock_and_passes_the_fakes(box):
    path = box.tree("viamain")
    rc = lr.main([LANE], env={"KEEPER_LIFE_MODE": "on", "HOME": str(box.tmp)},
                 **{k: v for k, v in box.release().__dict__.items()
                    if k not in ("freed", "refused", "mode", "lane")})
    assert rc == lr.EXIT_FREED and not path.exists()
    assert (box.lanes / f"release-{LANE}.lock").exists()


# -- a self-release (the lane runs the script before its final message) ------


def _self_box(box: Box, status: str = "busy") -> None:
    """The caller is session `me` (pid 100) of the lane. Its transcript is fresh."""
    box.agents = [{"name": LANE, "sessionId": "me", "id": "m1", "pid": 100, "status": status}]
    box.proc(100, 1, CLAUDE, cwd="/home/dev/Metorite")
    box.proc(155, 100, "python3 lane_release.py lane-a", cwd="/home/dev/Metorite")
    box.self_pid = 155
    (box.projects / "p").mkdir(exist_ok=True)
    (box.projects / "p" / "me.jsonl").write_text("{}\n", encoding="utf-8")  # written now: rule 2 would bind


def test_a_self_release_passes_with_the_callers_session_busy_and_working(box):
    path = box.tree("selfdone")
    box.dev_up_names[str(path)] = "metorite-dev-selfdone-pg"
    _self_box(box)
    box.state(LANE, "working", session="me")
    box.runs = [{"id": "r1", "task_id": "x", "agent_host": "box", "agent_label": LANE, "status": "in_progress"}]
    assert box.release(self_session="me").run() == lr.EXIT_FREED
    assert not path.exists() and box.mark("dev_up") == [f"{path} --down"]
    assert box.released == []  # the caller releases its own run


def test_another_busy_session_of_the_lane_still_exits_4(box):
    path = box.tree("two")
    _self_box(box)
    box.agents.append({"name": LANE, "sessionId": "other", "id": "o1", "pid": 200, "status": "busy"})
    assert box.release(self_session="me").run() == lr.EXIT_WORKING
    box.agents.pop()
    box.state(LANE, "working", session="other")  # the working turn is another session's
    assert box.release(self_session="me").run() == lr.EXIT_WORKING
    assert path.is_dir() and not (box.lanes / "release.log").exists()


def test_a_spoofed_session_id_gives_no_exemption(box):
    path = box.tree("spoof")
    _self_box(box)
    assert box.release(self_session="not-a-lane-session").run() == lr.EXIT_WORKING
    assert box.release(self_session="").run() == lr.EXIT_WORKING
    box.agents.append({"name": "lane-b", "sessionId": "b", "pid": 300, "status": "idle"})
    assert box.release(self_session="b").run() == lr.EXIT_WORKING  # a session of another lane
    assert path.is_dir()


def test_a_self_release_keeps_the_callers_chain_and_its_cwd_worktree(box):
    here = box.tree("here")  # merged, but it holds the caller's cwd
    gone = box.tree("gone")
    _self_box(box)
    box.proc(150, 100, "bash -c 'lane_release.sh lane-a'", cwd=str(gone))  # the caller's shell
    box.proc(160, 150, "python3 lane_release.py lane-a", cwd=str(gone))  # the release itself
    box.proc(170, 100, "bash -c 'npm run dev'", cwd=str(here))  # in the caller's cwd worktree
    box.proc(180, 100, "node mcp-server.js", cwd=str(gone))  # a child of the caller's session
    box.proc(185, 1, "bash -c 'uvicorn app'", cwd=str(gone))  # an orphan beside the caller's processes
    other = box.tree("orphan-only")
    box.proc(186, 1, "bash -c 'uvicorn app'", cwd=str(other))  # a left orphan of the lane, alone
    box.dev_up_names[str(here)] = "metorite-dev-here-pg"
    rc = box.release(self_session="me", self_pid=160, cwd=str(here / "sub")).run()
    assert rc == lr.EXIT_SOME_STAY
    assert here.is_dir() and box.mark("dev_up") == []
    # Never 100, 150, 160, 170 or 180. And 185 stays with the worktree of the caller's processes.
    assert box.signals == [(186, 1860)]
    refused = _log(box)[-1][-1]
    assert f"{here}: it holds the cwd of the caller (a self-release)" in refused
    assert "pid 180: a process of the caller's session" in refused
    assert gone.is_dir()  # a refused process keeps its worktree


def test_a_self_release_keeps_the_worktree_of_the_sessions_cwd(box):
    w = box.tree("sessiontree")
    _self_box(box)
    box.cwds[100] = str(w)  # the session started in W, and the release runs elsewhere
    box.proc(190, 1, "bash -c 'sleep 9'", cwd=str(w))
    box.dev_up_names[str(w)] = "metorite-dev-w-pg"
    assert box.release(self_session="me", cwd="/tmp").run() == lr.EXIT_SOME_STAY
    assert w.is_dir() and box.mark("dev_up") == [] and box.signals == []
    box.cwds[100] = "/home/dev/Metorite"
    box.agents[0]["cwd"] = str(w)  # the recorded cwd of the session counts too
    assert box.release(self_session="me", cwd="/tmp").run() == lr.EXIT_SOME_STAY
    assert w.is_dir() and box.signals == []


def test_a_matching_id_gives_no_exemption_when_the_caller_is_not_a_descendant(box):
    path = box.tree("nodesc")
    _self_box(box)
    box.self_pid = 1  # the release does not run under session 100
    assert box.release(self_session="me").run() == lr.EXIT_WORKING
    box.self_pid = 155
    del box.agents[0]["pid"]  # a row with no pid
    assert box.release(self_session="me").run() == lr.EXIT_WORKING
    assert path.is_dir()


# -- the fix round ----------------------------------------------------------------


def test_a_busy_fork_whose_header_names_the_lane_exits_4(box):
    path = box.tree("fork")
    box.agents = [{"name": "auto-name-7", "sessionId": "fk", "pid": 400, "status": "busy"}]
    (box.projects / "p").mkdir()
    (box.projects / "p" / "fk.jsonl").write_text(json.dumps({"type": "agent-name", "agentName": LANE}) + "\n",
                                                 encoding="utf-8")
    assert box.release().run() == lr.EXIT_WORKING
    assert path.is_dir()


def test_an_open_pr_or_unmerged_tree_keeps_its_stack_sets_and_processes(box):
    a = box.tree("waits")
    b = box.tree("notmerged", merged=False)
    box.prs["waits"] = [{"number": 5, "state": "OPEN", "author": {"login": "bot"}}]
    for t in (a, b):
        box.dev_up_names[str(t)] = "metorite-dev-x-pg"
    box.docker_ps = f"metorite-scratch-console-s6\t{a}\trunning\nmetorite-scratch-console-s8\t{b}\trunning"
    box.proc(700, 1, "bash -c 'sleep 9'", cwd=str(a))
    box.proc(710, 1, "bash -c 'sleep 9'", cwd=str(b))
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert box.mark("dev_up") == [] and box.mark("dev_db") == [] and box.signals == []
    assert a.is_dir() and b.is_dir()


def test_a_refused_stack_keeps_its_worktree(box):
    path = box.tree("stackfail")
    box.docker_filter_fail = True
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert path.is_dir()
    assert not [c for c in box.calls if c[:1] == ["bash"] and "remove" in c]


def test_a_hand_over_keeps_the_worktree_even_with_this_lanes_file(box):
    t1 = box.tree("ho-mt-1234abcd")  # lane file names lane-a
    t2 = box.tree("cwd-of-b")
    t3 = box.tree("task-mt-5678abcd", lane=None)  # no file, mapped by task
    box.runs = [
        {"id": "r1", "task_id": "1234abcd", "agent_host": "box", "agent_label": "lane-b", "status": "in_progress"},
        {"id": "r2", "task_id": "5678abcd", "agent_host": "box", "agent_label": LANE, "status": "in_progress"},
        {"id": "r3", "task_id": "5678abcd", "agent_host": "box", "agent_label": "lane-c", "status": "awaiting"},
    ]
    box.agents = [{"name": "lane-b", "sessionId": "b", "pid": 300, "status": "idle"}]
    box.proc(300, 1, CLAUDE, cwd=str(t2 / "src"))
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert t1.is_dir() and t2.is_dir() and t3.is_dir()
    refused = _log(box)[-1][-1]
    assert f"{t1}: an open run of another lane maps to it" in refused
    assert f"{t2}: session lane-b of another lane works in it" in refused
    assert f"{t3}: an open run of another lane maps to it" in refused


def test_no_read_of_the_runs_keeps_every_worktree(box):
    path = box.tree("noruns")
    box.runs = None
    assert box.release().run() == lr.EXIT_SOME_STAY
    assert path.is_dir()


def test_a_young_lease_keeps_a_set(box):
    young, old_tree = box.tree("leased"), box.tree("oldlease")
    box.docker_ps = f"metorite-scratch-console-s3\t{young}\trunning\nmetorite-scratch-console-s4\t{old_tree}\trunning"
    (box.tmp / "lease").mkdir()
    for slot, age in ((3, 60), (4, 2 * 3600)):
        f = box.tmp / "lease" / f"scratch-s{slot}.lease"
        f.write_text("", encoding="utf-8")
        os.utime(f, (time.time() - age, time.time() - age))
    box.release().run()
    assert box.mark("dev_db") == ["slot=4 --down"]
    assert "set s3: its lease is 1 min old" in _log(box)[-1][-1]


def test_a_set_started_by_a_refused_worktree_of_the_lane_stays(box):
    path = box.tree("dirtyset")
    (path / "x.txt").write_text("x", encoding="utf-8")
    old = time.time() - 7200
    os.utime(path / "x.txt", (old, old))
    box.docker_ps = f"metorite-scratch-console-s9\t{path}\trunning"
    box.release().run()
    assert box.mark("dev_db") == []


def test_a_pid_already_gone_is_not_counted_as_freed(box):
    path = box.tree("gonepid")
    box.proc(800, 1, "bash -c 'sleep 9'", cwd=str(path))
    rel = box.release(stop=lambda pid, start, log=print: "gone")
    assert rel.run() == lr.EXIT_FREED
    assert _log(box)[-1][6] == "-"


def test_dry_mode_through_main_creates_no_lanes_folder_and_no_lock(box, tmp_path):
    path = box.tree("drymain")
    lanes = tmp_path / "no-lanes-here"
    kw = {k: v for k, v in box.release().__dict__.items() if k not in ("freed", "refused", "mode", "lane")}
    kw["lanes_dir"] = lanes
    (box.lanes / "state.tsv").rename(tmp_path / "state.tsv")
    assert lr.main([LANE, "--dry-run"], env={"KEEPER_LIFE_MODE": "on", "HOME": str(tmp_path)}, **kw) == lr.EXIT_UNREAD
    assert lr.main([LANE], env={"HOME": str(tmp_path)}, **kw) == lr.EXIT_UNREAD
    assert not lanes.exists()
    assert path.is_dir()


def test_the_script_runs_the_module():
    r = subprocess.run(["bash", str(ROOT / "scripts/home_server/lane_release.sh")],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == lr.EXIT_USAGE


# -- reaper.recheck_lane_process -------------------------------------------------


def _P(pid, ppid, cmd, uid=UID):
    return reaper.Proc(pid, ppid, 100, uid, cmd, pid * 10)


TREE = "/home/dev/wt-x"


def _recheck(pid, procs, cwds, *, sessions=frozenset({100}), env=None, protect=frozenset(), start=None):
    return reaper.recheck_lane_process(
        pid, pid * 10 if start is None else start, set(sessions), [TREE], procs=procs, protect=set(protect),
        uid=UID, start_of=lambda p: p * 10 if any(x.pid == p for x in procs) else None,
        cwd_of=cwds.get, environ_of=lambda p: (env or {}).get(p, {}))


def test_recheck_lane_process_says_yes_only_for_the_same_process_of_the_lane():
    procs = [_P(100, 1, CLAUDE), _P(200, 1, CLAUDE), _P(10, 100, "bash -c x"), _P(11, 200, "bash -c x"),
             _P(12, 1, "bash -c 'sleep 9'"), _P(13, 100, "bash -c x"), _P(14, 100, "bash -c x", uid=UID + 1),
             _P(15, 1, "bash -c y"), _P(16, 100, "claude -p job")]
    cwds = {10: TREE + "/a", 11: TREE, 12: TREE, 13: "/home/dev/Metorite", 14: TREE, 15: TREE, 16: TREE,
            100: "/home/dev/Metorite", 200: "/home/dev/Metorite"}
    assert _recheck(10, procs, cwds)[0] is True
    assert _recheck(10, procs, cwds, start=999) == (False, "gone, or the pid names another process")
    assert _recheck(11, procs, cwds) == (False, "under a session of another lane")
    # Pid 11 of lane-b works in the tree, so the orphan 12 there stays.
    ok, why = _recheck(12, procs, cwds)
    assert ok is False and "where session 200 of another lane works" in why
    alone = [p for p in procs if p.pid != 11]
    assert _recheck(12, alone, cwds)[0] is True  # an orphan in the tree, no other claim
    assert _recheck(12, alone, cwds, env={12: {"CLAUDE_PID": "200"}})[0] is False
    assert _recheck(13, procs, cwds) == (False, "its cwd is not in a worktree of the lane")
    assert _recheck(14, procs, cwds) == (False, "a process of another user")
    assert _recheck(10, procs, cwds, protect={10}) == (False, "the release itself, or an ancestor of it")
    assert _recheck(16, procs, cwds) == (False, "a claude process")
    assert _recheck(99, procs, cwds)[0] is False  # gone
    # A child of a `claude -p` that the lane started is of the lane.
    nested = [*procs, _P(17, 16, "bash -c z")]
    assert _recheck(17, nested, {**cwds, 17: TREE})[0] is True
    # A process of lane-b in a subfolder of the tree keeps an orphan there too.
    assert _recheck(15, procs, {**cwds, 11: TREE + "/b"})[0] is False


# -- worktree.sh new writes the metorite-lane file ------------------------------


def _new_tree(tmp: Path, slug: str, **env: str) -> tuple[Path, subprocess.CompletedProcess]:
    origin = tmp / "o.git"
    main = tmp / "m"
    if not main.exists():
        _git(tmp, "init", "-q", "--bare", str(origin))
        main.mkdir()
        (main / "scripts").mkdir()
        shutil.copy(ROOT / "scripts" / "worktree.sh", main / "scripts" / "worktree.sh")
        _git(main, "init", "-q", "-b", "main")
        _git(main, "add", "-A")
        _git(main, "commit", "-q", "-m", "init")
        _git(main, "remote", "add", "origin", str(origin))
        _git(main, "push", "-q", "origin", "main")
    full = {k: v for k, v in os.environ.items() if k not in ("METORITE_LANE", "CLAUDE_CODE_SESSION_ID")}
    full.update(METORITE_WT_ROOT=str(tmp / "wt"), **env)
    r = subprocess.run(["bash", "scripts/worktree.sh", "new", slug], cwd=main, env=full,
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    return Path(f"{tmp / 'wt'}-{slug}"), r


def _lane_file(path: Path) -> Path:
    f = Path(_git(path, "rev-parse", "--git-path", "metorite-lane").strip())
    return f if f.is_absolute() else path / f


def test_worktree_new_writes_the_lane_in_the_private_git_folder(tmp_path):
    path, r = _new_tree(tmp_path, "one", METORITE_LANE="lane-devx")
    assert r.returncode == 0, r.stdout + r.stderr
    f = _lane_file(path)
    assert f.read_text(encoding="utf-8") == "lane-devx\n"
    assert path not in f.parents  # in the private git folder, not the working tree
    assert _git(path, "status", "--porcelain") == ""


def test_worktree_new_takes_the_session_name_from_claude_agents(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    agents = [{"sessionId": "other", "name": "lane-x"}, {"sessionId": "sid-7", "name": "lane-fo-bk"}]
    (bin_dir / "claude").write_text(f"#!/usr/bin/env bash\necho '{json.dumps(agents)}'\n", encoding="utf-8")
    (bin_dir / "claude").chmod(0o755)
    path, r = _new_tree(tmp_path, "two", CLAUDE_CODE_SESSION_ID="sid-7",
                        PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _lane_file(path).read_text(encoding="utf-8") == "lane-fo-bk\n"
    assert _git(path, "status", "--porcelain") == ""


def test_worktree_new_with_no_name_writes_no_file(tmp_path):
    path, r = _new_tree(tmp_path, "three")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not _lane_file(path).exists()
    bad, r = _new_tree(tmp_path, "four", METORITE_LANE="bad name; rm -rf /")
    assert r.returncode == 0 and not _lane_file(bad).exists()


# -- LANE-LIFE-5 (task 4633): a machine with no /proc ------------------------------


def test_no_proc_stops_no_process(box):
    path = box.tree("np")
    box.proc(500, 1, "bash -c 'sleep 999'", cwd=str(path))  # never read: there is no /proc
    lines: list[str] = []
    rel = box.release(has_proc=lambda: False, procs=lambda: None, out=lines.append)
    assert rel.run() == lr.EXIT_FREED  # the skip is not a refusal
    assert any(lr.SKIP_PROCS in ln for ln in lines)
    assert path.is_dir()  # the worktree step skips too
    assert box.signals == []  # no process was stopped
    log = (box.lanes / "release.log").read_text(encoding="utf-8")
    assert lr.SKIP_PROCS in log


def test_no_proc_dry_run_says_so(box):
    lines: list[str] = []
    assert box.release("dry", has_proc=lambda: False, procs=lambda: None, out=lines.append).run() == lr.EXIT_FREED
    assert any("skipped: no /proc on this machine" in ln for ln in lines)


def test_unreadable_proc_still_exits_3(box):
    assert box.release(has_proc=lambda: True, procs=lambda: None).run() == lr.EXIT_UNREAD


def test_lane_life_scripts_hold_no_home_dev_literal():
    here = Path(__file__).resolve().parents[2] / "scripts" / "home_server"
    names = ["lane_keeper.py", "lane_release.py", "lane_release.sh", "lane_queue.py", "queue.sh",
             "lane_mcp.py", "orch_watch.py", "orch_watch.sh"]
    for n in names:
        text = (here / n).read_text(encoding="utf-8")
        assert "/home/dev" not in text, n


def test_no_proc_removes_no_set_and_says_so(box):
    box.tree("ns")
    lines: list[str] = []
    rel = box.release(has_proc=lambda: False, procs=lambda: None, out=lines.append)
    assert rel.run() == lr.EXIT_FREED
    assert not any("dev_db.sh" in " ".join(c) for c in box.calls)
    log = (box.lanes / "release.log").read_text(encoding="utf-8")
    assert f"sets {lr.SKIP_PROCS}" in log and f"processes {lr.SKIP_PROCS}" in log


def test_no_proc_leaves_the_worktree_and_the_run(box):
    path = box.tree("nw")
    box.runs = [{"id": "r1", "agent_label": LANE, "agent_host": "box", "status": "running"}]
    box.proc(600, 1, "bash scripts/premerge.sh 12", cwd=str(path))  # unseen: there is no /proc
    lines: list[str] = []
    rel = box.release(has_proc=lambda: False, procs=lambda: None, out=lines.append)
    assert rel.run() == lr.EXIT_FREED
    assert path.is_dir()  # the merged worktree stays
    assert box.released == []
    assert not any("worktree.sh" in " ".join(c) and "remove" in c for c in box.calls)
    log = (box.lanes / "release.log").read_text(encoding="utf-8")
    for step in ("processes", "sets", "worktrees", "runs"):
        assert f"{step} {lr.SKIP_PROCS}" in log
