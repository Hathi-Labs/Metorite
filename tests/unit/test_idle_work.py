"""Fence of scripts/idle_work.py, IDLE-1 and IDLE-2 (tasks 4216, 4217), engineering_practice.md §7b.11.

A fake machine: a bare origin, a clone with worktrees in each state, rescue
refs, and fake ``gh`` and ``claude`` scripts. Real ``git`` runs on it. The
finder only reads, so each test also proves that no worktree changed.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("idle_work", REPO / "scripts" / "idle_work.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


iw = _load()
NOW = time.time()
OLD = NOW - 30 * 3600  # older than every limit
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def git(cwd: Path, *args: str, when: float | None = None) -> str:
    env = dict(ENV)
    if when is not None:
        stamp = f"@{int(when)} +0000"
        env.update(GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp)
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True,
                          capture_output=True, text=True).stdout


def commit(cwd: Path, name: str, msg: str, when: float = OLD) -> None:
    (cwd / name).write_text(msg, encoding="utf-8")
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", msg, when=when)


def age(path: Path, when: float) -> None:
    os.utime(path, (when, when))


def script(path: Path, body: str) -> str:
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o755)
    return str(path)


@pytest.fixture
def machine(tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    repo = tmp_path / "repo"
    git(tmp_path, "clone", "-q", str(origin), str(repo))
    git(repo, "checkout", "-q", "-b", "main")
    commit(repo, "README", "base")
    git(repo, "push", "-q", "origin", "main")

    def tree(slug: str, branch: str) -> Path:
        path = tmp_path / f"wt-{slug}"
        git(repo, "worktree", "add", "-q", "-b", branch, str(path), "main")
        return path

    # S1: a dirty file, idle 30 h.
    dirty = tree("dirty", "devx-dirty-mt-aaaa1111")
    (dirty / "wip.txt").write_text("unsaved", encoding="utf-8")
    age(dirty / "wip.txt", OLD)
    # S2: a commit on no remote, idle 30 h.
    unpushed = tree("unpushed", "devx-unpushed-mt-bbbb2222")
    commit(unpushed, "local.txt", "local only")
    # Active: a dirty file changed now. Rule 2: no item.
    active = tree("active", "devx-active-mt-cccc3333")
    (active / "now.txt").write_text("just now", encoding="utf-8")
    # S3: a pushed branch with no PR, its commit 30 h old.
    git(repo, "checkout", "-q", "-b", "devx-nopr-mt-dddd4444", "main")
    commit(repo, "nopr.txt", "work with no PR")
    git(repo, "push", "-q", "origin", "devx-nopr-mt-dddd4444")
    git(repo, "checkout", "-q", "main")
    # Not S3: a branch that main holds (a direct merge), with no PR.
    git(repo, "checkout", "-q", "-b", "devx-merged-mt-9999aaaa", "main")
    commit(repo, "merged.txt", "merged work")
    git(repo, "push", "-q", "origin", "devx-merged-mt-9999aaaa")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "merge", "devx-merged-mt-9999aaaa", when=OLD)
    git(repo, "push", "-q", "origin", "main")
    # S3 with no short id in its name: the task comes from ITS commit.
    git(repo, "checkout", "-q", "-b", "devx-plain", "main")
    commit(repo, "plain.txt", "work for mt-1234abcd")
    git(repo, "push", "-q", "origin", "devx-plain")
    git(repo, "checkout", "-q", "main")
    commit(repo, "head.txt", "main head names mt-deadbeef")
    # Not S3: a branch with a PR, and a person's branch.
    for b in ("devx-haspr-mt-eeee5555", "ishaan-feature"):
        git(repo, "branch", b, "main")
        git(repo, "push", "-q", "origin", b)
    # A rescue ref whose commit names its source branch.
    rescue = tree("rescue", "devx-saved-mt-ffff6666")
    commit(rescue, "saved.txt", "rescue: no review, do not merge (from devx-saved-mt-ffff6666)")
    git(rescue, "push", "-q", "origin", "HEAD:refs/heads/rescue/devx-saved/20261128")
    git(repo, "worktree", "remove", "--force", str(rescue))
    # A box rescue ref whose message names no task. Its parent is the tip of
    # devx-boxsave-mt-77778888. devx-aaa-later-mt-12121212 holds that commit too,
    # with more on top, so "contains" would name it. Only the tip may count.
    box = tree("boxsave", "devx-boxsave-mt-77778888")
    commit(box, "box.txt", "box work")
    git(box, "push", "-q", "origin", "devx-boxsave-mt-77778888")
    git(box, "checkout", "-q", "-b", "devx-aaa-later-mt-12121212")
    commit(box, "later.txt", "later work")
    git(box, "push", "-q", "origin", "devx-aaa-later-mt-12121212")
    git(box, "checkout", "-q", "devx-boxsave-mt-77778888")
    commit(box, "saved2.txt", "WIP rescue of a box worktree")
    git(box, "push", "-q", "origin", "HEAD:refs/heads/rescue/box-wt-boxsave/20261128")
    git(repo, "fetch", "-q", "origin")
    git(repo, "worktree", "remove", "--force", str(box))

    projects = tmp_path / "projects" / "p"
    projects.mkdir(parents=True)
    agents = []
    for name, sid, cwd in [("lane-idle", "s1", str(tmp_path / "elsewhere")),
                           ("lane-keep", "s2", str(tmp_path / "elsewhere")),
                           ("lane-keeper", "s3", str(tmp_path / "elsewhere")),
                           ("lane-heldtree", "s4", str(dirty)),
                           ("lane-fresh", "s5", str(tmp_path / "elsewhere"))]:
        t = projects / f"{sid}.jsonl"
        t.write_text("{}\n", encoding="utf-8")
        age(t, NOW if name == "lane-fresh" else OLD)
        agents.append({"name": name, "sessionId": sid, "cwd": cwd, "state": "idle",
                       "kind": "background", "id": sid, "startedAt": 0})
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    agents_file = tmp_path / "agents.json"
    agents_file.write_text(json.dumps(agents), encoding="utf-8")
    prs_file = tmp_path / "prs.json"
    prs_file.write_text("devx-haspr-mt-eeee5555\n", encoding="utf-8")  # gh api --jq .[].head.ref
    lanes = tmp_path / "lanes"
    lanes.mkdir()
    (lanes / "keeper-lanes.txt").write_text("lane-keeper\n", encoding="utf-8")
    keep = tmp_path / "idle-keep.txt"
    keep.write_text("lane-keep  # the owner's local server\n", encoding="utf-8")

    class M:
        pass

    m = M()
    m.repo, m.dirty, m.unpushed, m.active, m.lanes, m.keep = repo, dirty, unpushed, active, lanes, keep
    m.origin, m.tree = origin, tree
    m.projects = projects.parent
    calls = tmp_path / "gh-calls"
    calls.mkdir()
    haspr = tmp_path / "haspr"
    haspr.write_text("", encoding="utf-8")
    # A gh that answers by subcommand, and keeps each call's argv (NUL-separated).
    m.gh = script(bin_ / "gh", (
        f'n=$(ls "{calls}" | wc -l); for a in "$@"; do printf "%s\\0" "$a"; done > "{calls}/$n"\n'
        'case "$1 $2" in\n'
        f'  "api --paginate") cat "{prs_file}" ;;\n'
        f'  "pr list") if grep -qx "$4" "{haspr}"; then echo \'[{{"number": 9}}]\'; else echo "[]"; fi ;;\n'
        '  "pr create") echo "https://github.com/example/repo/pull/$n" ;;\n'
        "esac\n"))
    m.gh_calls, m.haspr = calls, haspr
    stopped = tmp_path / "stopped"
    m.claude = script(bin_ / "claude", (
        'case "$1" in\n'
        f'  agents) cat "{agents_file}" ;;\n'
        f'  stop) echo "$2" >> "{stopped}" ;;\n'
        "esac\n"))
    m.agents_file, m.stopped = agents_file, stopped
    return m


def finder(m, cls=None, **kw):
    args = dict(now=NOW, machine="metorite-home", person=False, repo=m.repo, gh=m.gh,
                claude=m.claude, projects=m.projects, keep_file=m.keep, lanes_dir=m.lanes,
                proc=False, runs_reader=lambda: None)
    args.update(kw)
    return (cls or iw.Finder)(**args)


def by_state(lines):
    out: dict[str, list] = {}
    for s, t, k, r in lines:
        out.setdefault(s, []).append((t, k, r))
    return out


def snapshot(path: Path) -> tuple:
    return (git(path, "status", "--porcelain"), git(path, "rev-parse", "HEAD"),
            git(path, "rev-parse", "--abbrev-ref", "HEAD"))


def test_one_line_for_each_state_on_a_fake_machine(machine):
    s = by_state(finder(machine).scan())
    assert [(t, k) for t, k, _ in s["S1"]] == [(str(machine.dirty), "mt-aaaa1111")]
    assert [(t, k) for t, k, _ in s["S2"]] == [(str(machine.unpushed), "mt-bbbb2222")]
    assert sorted((t, k) for t, k, _ in s["S3"]) == [
        ("devx-aaa-later-mt-12121212", "mt-12121212"), ("devx-boxsave-mt-77778888", "mt-77778888"),
        ("devx-nopr-mt-dddd4444", "mt-dddd4444"), ("devx-plain", "mt-1234abcd")]
    assert dict((t, k) for t, k, _ in s["RESCUE"]) == {
        "rescue/devx-saved/20261128": "mt-ffff6666",
        "rescue/box-wt-boxsave/20261128": "mt-77778888",
    }
    assert {"LBB-3", "REAPER", "S4", "S5"} <= set(s)


def test_a_worktree_changed_in_the_last_hour_gives_no_item(machine):
    lines = finder(machine).scan()
    assert all(str(machine.active) != t for _, t, _, _ in lines)


def test_a_branch_with_a_pr_and_a_persons_branch_are_not_s3(machine):
    s3 = [t for st, t, _, _ in finder(machine).scan() if st == "S3"]
    assert "devx-haspr-mt-eeee5555" not in s3 and "ishaan-feature" not in s3 and "main" not in s3


def test_s4_names_why_a_session_is_never_stopped(machine):
    s4 = {t: r for st, t, _, r in finder(machine).scan() if st == "S4"}
    assert "lane-fresh" not in s4  # its transcript changed now
    assert "lane-heldtree" not in s4  # its worktree holds S1: save first
    assert "idle-keep.txt: never stopped" in s4["lane-keep"]
    assert "keeper lane: never stopped" in s4["lane-keeper"]
    assert "never" not in s4["lane-idle"]


def test_on_a_persons_machine_s4_only_reports(machine):
    s4 = {t: r for st, t, _, r in finder(machine, machine="vj-pc", person=True).scan() if st == "S4"}
    assert "a person's machine: report only" in s4["lane-idle"]
    assert "idle-keep.txt: never stopped" in s4["lane-keep"]


def test_s5_reports_a_free_run_of_this_machine_whose_session_is_gone(machine):
    runs = [
        {"id": "r-gone", "task_id": "t1", "state": "stale", "holder_free": True, "stranded": None,
         "agent_host": {"untrusted_text": "metorite-home"}, "agent_label": {"untrusted_text": "lane-old"}},
        {"id": "r-live", "task_id": "t2", "state": "stale", "holder_free": True, "stranded": None,
         "agent_host": {"untrusted_text": "metorite-home"}, "agent_label": {"untrusted_text": "lane-idle"}},
        {"id": "r-other", "task_id": "t3", "state": "stale", "holder_free": True, "stranded": None,
         "agent_host": {"untrusted_text": "vj-pc"}, "agent_label": {"untrusted_text": "pc-x"}},
        {"id": "r-working", "task_id": "t4", "state": "working", "holder_free": False, "stranded": None,
         "agent_host": {"untrusted_text": "metorite-home"}, "agent_label": {"untrusted_text": "lane-old"}},
    ]
    s5 = [t for st, t, _, _ in finder(machine, runs_reader=lambda: runs).scan() if st == "S5"]
    assert s5 == ["r-gone"]


def test_s5_reads_holder_free_and_never_state(machine):
    """SW-124, FM 10. ``stale`` means five quiet minutes, not a lost lease.
    S5 selects a run when ``stranded`` is set or ``holder_free`` is true.
    ``holder_free`` null (a gateway before SW-123) selects nothing."""
    def run(rid, **kw):
        return {"id": rid, "task_id": "t-" + rid, "stranded": None, **kw,
                "agent_host": {"untrusted_text": "metorite-home"},
                "agent_label": {"untrusted_text": "lane-gone"}}
    runs = [
        run("quiet-but-held", state="stale", holder_free=False),
        run("quiet-unknown", state="stale", holder_free=None),
        run("quiet-no-key", state="stale"),
        run("lease-ended", state="answered", holder_free=True),
        run("stranded", state="working", holder_free=False, stranded={"reason": "agent_quiet"}),
    ]
    s5 = [t for st, t, _, _ in finder(machine, runs_reader=lambda: runs).scan() if st == "S5"]
    assert s5 == ["lease-ended", "stranded"]


def test_s5_with_no_token_says_so(machine):
    s5 = [r for st, _, _, r in finder(machine).scan() if st == "S5"]
    assert s5 == ["skipped: no Metorite token on this machine"]


def test_windows_skips_the_reaper(machine):
    calls = []

    def runner(argv, cwd, **kw):
        calls.append(argv)
        return iw.run(argv, cwd, **kw)

    lines = finder(machine, proc=False, runner=runner).scan()
    assert [r for st, _, _, r in lines if st == "REAPER"] == ["skipped: no /proc on this machine (Windows)"]
    assert not any("reaper.py" in " ".join(a) for a in calls)


def test_the_finder_changes_no_worktree(machine):
    before = {p: snapshot(p) for p in (machine.dirty, machine.unpushed, machine.active)}
    finder(machine).scan()
    assert {p: snapshot(p) for p in before} == before


def test_the_finder_only_reads(machine):
    """No push, no commit, no PR write, no session stop: IDLE-1 has no action."""
    calls = []

    def runner(argv, cwd, **kw):
        calls.append(argv)
        return iw.run(argv, cwd, **kw)

    finder(machine, runner=runner).scan()
    words = [" ".join(a) for a in calls]
    for bad in ("push", "commit", "pr create", "pr edit", "pr merge", "agents stop", "reset", "checkout"):
        assert not any(f" {bad}" in w for w in words), bad


def test_a_tab_in_a_name_cannot_break_the_report(machine):
    f = finder(machine)
    f.add("S3", "bad\tname\nx", None, "r\tr")
    assert f.report()[-1].count("\t") == 6


def test_off_runs_nothing(monkeypatch, capsys):
    monkeypatch.setenv("IDLE_WORK_MODE", "off")
    monkeypatch.setattr(iw, "Finder", lambda **kw: pytest.fail("the finder must not run"))
    assert iw.main([]) == 0
    monkeypatch.delenv("IDLE_WORK_MODE")
    assert iw.main([]) == 0
    assert "Nothing runs" in capsys.readouterr().out


def test_apply_runs_dry_and_says_so(machine, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("IDLE_WORK_MODE", "apply:S9")
    monkeypatch.setenv("IDLE_WORK_NOW", str(NOW))
    made = []
    real = iw.Finder

    def make(**kw):
        f = finder(machine, cls=real)
        made.append(f)
        return f

    monkeypatch.setattr(iw, "Finder", make)
    out = tmp_path / "report.tsv"
    assert iw.main(["--report", str(out)]) == 0
    assert "no action is built yet for S9" in capsys.readouterr().out
    assert made and isinstance(made[0], real)
    rows = out.read_text(encoding="utf-8").splitlines()
    assert rows and all(r.split("\t")[3] == "would" for r in rows)


def test_a_status_that_runs_too_long_is_unknown_and_holds_its_session(machine):
    def runner(argv, cwd, **kw):
        if "status" in argv and str(cwd) == str(machine.dirty):
            return 124, ""
        return iw.run(argv, cwd, **kw)

    lines = finder(machine, runner=runner).scan()
    s = by_state(lines)
    assert [t for t, _, _ in s["UNKNOWN"]] == [str(machine.dirty)]
    assert str(machine.dirty) not in [t for t, _, _ in s.get("S1", [])]


def test_every_git_read_takes_no_optional_lock(machine):
    """A read must never refresh the index of a worktree (7b.11.4)."""
    calls = []

    def runner(argv, cwd, **kw):
        calls.append(argv)
        return iw.run(argv, cwd, **kw)

    finder(machine, runner=runner).scan()
    gits = [a for a in calls if a[0] == "git"]
    assert gits and all(a[1] == "--no-optional-locks" for a in gits)


def test_s3_skips_a_branch_that_main_holds(machine):
    s3 = [t for st, t, _, _ in finder(machine).scan() if st == "S3"]
    assert "devx-merged-mt-9999aaaa" not in s3


def test_s3_takes_the_task_from_its_own_commit_not_the_checkout_head(machine):
    s3 = {t: k for st, t, k, _ in finder(machine).scan() if st == "S3"}
    assert s3["devx-plain"] == "mt-1234abcd"  # main's HEAD names mt-deadbeef


# ── IDLE-2: the rescue ref (§7b.11.3) ───────────────────────────────────────

DAY = time.strftime("%Y%m%d", time.gmtime(NOW))


def full_snapshot(path: Path) -> tuple:
    """Files, index bytes, HEAD and branch: what a save must leave byte-equal."""
    index = Path(git(path, "rev-parse", "--path-format=absolute", "--git-path", "index").strip())
    files = sorted((str(f.relative_to(path)), f.read_bytes()) for f in path.rglob("*")
                   if f.is_file() and ".git" not in f.parts)
    return snapshot(path), index.read_bytes(), files


def origin_refs(m) -> dict[str, str]:
    out = git(m.origin, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads/rescue/")
    return {r: sha for r, sha in (ln.split() for ln in out.splitlines())}


def rescue(m, states=("S1", "S2"), **kw):
    f = finder(m, **kw)
    f.scan()
    f.apply(set(states))
    return f


def rows(f, path) -> list[str]:
    return [ln for ln in f.report() if ln.split("\t")[4] == str(path)]


def test_rescue_saves_s1_and_changes_nothing_in_the_worktree(machine):
    before = full_snapshot(machine.dirty)
    head = git(machine.dirty, "rev-parse", "HEAD").strip()
    f = rescue(machine)
    assert full_snapshot(machine.dirty) == before
    ref = f"refs/heads/rescue/devx-dirty-mt-aaaa1111/{DAY}"
    sha = origin_refs(machine)[ref]
    assert git(machine.origin, "show", f"{sha}:wip.txt") == "unsaved"
    assert git(machine.origin, "rev-parse", f"{sha}^").strip() == head
    msg = git(machine.origin, "log", "-1", "--format=%B", sha)
    for want in ("rescue: no review, do not merge", "machine: metorite-home",
                 f"worktree: {machine.dirty}", "task: mt-aaaa1111", "idle: 30 h"):
        assert want in msg
    [row] = rows(f, machine.dirty)
    assert row.split("\t")[3] == "did" and f"saved to rescue/devx-dirty-mt-aaaa1111/{DAY}" in row


def test_rescue_of_s2_pushes_the_local_commits_as_they_are(machine):
    before = full_snapshot(machine.unpushed)
    head = git(machine.unpushed, "rev-parse", "HEAD").strip()
    rescue(machine)
    assert full_snapshot(machine.unpushed) == before
    assert origin_refs(machine)[f"refs/heads/rescue/devx-unpushed-mt-bbbb2222/{DAY}"] == head
    # The branch itself is still on no remote: the save never pushes it.
    assert git(machine.origin, "branch", "--list", "devx-unpushed-mt-bbbb2222") == ""


def test_rescue_takes_the_next_name_when_the_ref_holds_other_content(machine):
    git(machine.repo, "push", "-q", "origin", f"main:refs/heads/rescue/devx-dirty-mt-aaaa1111/{DAY}")
    rescue(machine)
    refs = origin_refs(machine)
    assert f"refs/heads/rescue/devx-dirty-mt-aaaa1111/{DAY}-2" in refs
    # A second run finds its own save and pushes nothing new, though it makes
    # a new commit (a new time) for the same content.
    time.sleep(1.1)
    f = rescue(machine)
    assert origin_refs(machine) == refs
    assert "saved to an existing rescue ref" in rows(f, machine.dirty)[0]


def test_a_detached_head_uses_the_worktree_slug(machine):
    git(machine.dirty, "checkout", "-q", "--detach")
    rescue(machine)
    assert f"refs/heads/rescue/wt-dirty/{DAY}" in origin_refs(machine)


def test_a_secret_shaped_line_stops_the_save_and_the_report_names_only_the_file(machine):
    value = "sk-ant-" + "a1B2c3D4e5F6g7H8i9J0" * 3
    (machine.dirty / "notes.txt").write_text(f"api_key = {value}\n", encoding="utf-8")
    iw_age = OLD
    os.utime(machine.dirty / "notes.txt", (iw_age, iw_age))
    f = rescue(machine)
    assert not any("devx-dirty" in r for r in origin_refs(machine))
    [row] = rows(f, machine.dirty)
    assert "not saved: secret-shaped content in notes.txt" in row and row.split("\t")[3] == "would"
    assert value not in "\n".join(f.report())


def test_a_secret_shaped_file_name_stops_the_save(machine):
    (machine.dirty / ".env").write_text("X=1\n", encoding="utf-8")
    os.utime(machine.dirty / ".env", (OLD, OLD))
    f = rescue(machine)
    assert not any("devx-dirty" in r for r in origin_refs(machine))
    assert "secret-shaped content in .env" in rows(f, machine.dirty)[0]


def test_a_secret_in_an_unpushed_commit_stops_the_save(machine):
    (machine.unpushed / "cfg.txt").write_text("token: ghp_" + "A" * 36 + "\n", encoding="utf-8")
    git(machine.unpushed, "add", "cfg.txt")
    git(machine.unpushed, "commit", "-q", "-m", "cfg", when=OLD)
    f = rescue(machine)
    assert not any("devx-unpushed" in r for r in origin_refs(machine))
    assert "secret-shaped content in cfg.txt" in rows(f, machine.unpushed)[0]


def test_every_push_is_a_new_rescue_ref_and_never_uses_force(machine):
    calls = []

    def runner(argv, cwd, **kw):
        calls.append(argv)
        return iw.run(argv, cwd, **kw)

    rescue(machine, runner=runner)
    pushes = [a for a in calls if "push" in a]
    assert len(pushes) == 2
    for a in pushes:
        assert a[:4] == ["git", "--no-optional-locks", "push", "origin"] and len(a) == 5
        src, _, dst = a[4].partition(":")
        assert not src.startswith("+") and dst.startswith("refs/heads/rescue/")
        assert not any(x in a for x in ("-f", "--force", "--force-with-lease", "--mirror", "--delete"))
    # No command writes the worktree: no checkout, reset, stash, commit or plain add.
    for a in calls:
        w = " ".join(a)
        for bad in (" checkout", " reset", " stash", " commit ", " clean", " rm "):
            assert bad not in w, w


def test_the_temp_index_carries_every_write(machine):
    """``add`` and ``read-tree`` run only with GIT_INDEX_FILE set to a temp file."""
    seen = []

    def runner(argv, cwd, **kw):
        if "add" in argv or "read-tree" in argv or "write-tree" in argv:
            seen.append(kw.get("env") or {})
        return iw.run(argv, cwd, **kw)

    rescue(machine, runner=runner)
    assert seen and all("idle-rescue-" in e.get("GIT_INDEX_FILE", "") for e in seen)


def test_the_primary_checkout_is_never_saved(machine):
    (machine.repo / "loose.txt").write_text("primary wip", encoding="utf-8")
    os.utime(machine.repo / "loose.txt", (OLD, OLD))
    f = rescue(machine)
    assert not any("/main/" in r for r in origin_refs(machine))
    assert "primary checkout is report only" in rows(f, machine.repo)[0]


def test_another_persons_branch_is_never_saved(machine):
    wt = machine.tree("person", "ishaan-wip")
    (wt / "p.txt").write_text("theirs", encoding="utf-8")
    os.utime(wt / "p.txt", (OLD, OLD))
    f = rescue(machine)
    assert not any("ishaan" in r for r in origin_refs(machine))
    assert "another person's or a protected branch" in rows(f, wt)[0]


def test_a_change_after_the_scan_stops_the_save(machine):
    """Rule 2 again, right before the save: the scan saw it idle, now it is not."""
    f = finder(machine)
    f.scan()
    (machine.dirty / "wip.txt").write_text("typed just now", encoding="utf-8")
    f.apply({"S1"})
    assert not any("devx-dirty" in r for r in origin_refs(machine))
    assert "changed since the scan (rule 2)" in rows(f, machine.dirty)[0]


def test_apply_acts_only_on_the_named_states(machine):
    rescue(machine, states=("S2",))
    refs = origin_refs(machine)
    assert any("devx-unpushed" in r for r in refs) and not any("devx-dirty" in r for r in refs)


def test_main_apply_saves_and_reports_did(machine, monkeypatch, tmp_path):
    monkeypatch.delenv("IDLE_WORK_MODE", raising=False)
    real = iw.Finder
    monkeypatch.setattr(iw, "Finder", lambda **kw: finder(machine, cls=real))
    out = tmp_path / "report.tsv"
    assert iw.main(["--apply", "S1,S2", "--report", str(out)]) == 0
    verbs = {r.split("\t")[2]: r.split("\t")[3] for r in out.read_text(encoding="utf-8").splitlines()
             if r.split("\t")[2] in ("S1", "S2", "S3")}
    assert verbs == {"S1": "did", "S2": "did", "S3": "would"}


def test_s3_reads_every_pr_head_not_a_capped_list(machine):
    calls = []

    def runner(argv, cwd, **kw):
        calls.append(argv)
        return iw.run(argv, cwd, **kw)

    finder(machine, runner=runner).scan()
    [gh] = [a for a in calls if a[0] == machine.gh and a[1] == "api"]
    assert "--paginate" in gh and not any("--limit" in x for x in gh)


def test_a_third_save_name_takes_dash_3(machine):
    for n in ("", "-2"):
        git(machine.repo, "push", "-q", "origin", f"main:refs/heads/rescue/devx-dirty-mt-aaaa1111/{DAY}{n}")
    rescue(machine)
    assert f"refs/heads/rescue/devx-dirty-mt-aaaa1111/{DAY}-3" in origin_refs(machine)


def test_a_protected_branch_is_never_saved(machine):
    wt = machine.tree("green", "green/batch-1")
    (wt / "g.txt").write_text("batch", encoding="utf-8")
    os.utime(wt / "g.txt", (OLD, OLD))
    f = rescue(machine)
    assert not any("green" in r for r in origin_refs(machine))
    assert "protected branch" in rows(f, wt)[0]


def test_an_ignored_file_stays_out_of_the_rescue(machine):
    (machine.dirty / ".gitignore").write_text("secret.log\nbuild/\n", encoding="utf-8")
    (machine.dirty / "secret.log").write_text("ignored", encoding="utf-8")
    (machine.dirty / "build").mkdir()
    (machine.dirty / "build" / "o.bin").write_bytes(b"\0\1")
    for f in (".gitignore", "secret.log", "build/o.bin"):
        os.utime(machine.dirty / f, (OLD, OLD))
    rescue(machine)
    sha = origin_refs(machine)[f"refs/heads/rescue/devx-dirty-mt-aaaa1111/{DAY}"]
    files = git(machine.origin, "ls-tree", "-r", "--name-only", sha).split()
    assert "wip.txt" in files and ".gitignore" in files
    assert "secret.log" not in files and "build/o.bin" not in files


def test_a_deleted_file_is_absent_from_the_rescue(machine):
    (machine.dirty / "README").unlink()
    rescue(machine)
    sha = origin_refs(machine)[f"refs/heads/rescue/devx-dirty-mt-aaaa1111/{DAY}"]
    assert "README" not in git(machine.origin, "ls-tree", "-r", "--name-only", sha).split()
    assert not (machine.dirty / "README").exists()  # and the worktree keeps the deletion


def test_a_secret_added_then_removed_in_unpushed_commits_stops_the_save(machine):
    """The push sends every commit, so each commit is read, not the net diff."""
    leak = machine.unpushed / "leak.cfg"
    leak.write_text("GITHUB_TOKEN=ghp_" + "B" * 36 + "\n", encoding="utf-8")
    git(machine.unpushed, "add", "leak.cfg")
    git(machine.unpushed, "commit", "-q", "-m", "add", when=OLD)
    git(machine.unpushed, "rm", "-q", "leak.cfg")
    git(machine.unpushed, "commit", "-q", "-m", "remove", when=OLD)
    f = rescue(machine)
    assert not any("devx-unpushed" in r for r in origin_refs(machine))
    assert "secret-shaped content in leak.cfg" in rows(f, machine.unpushed)[0]


def test_a_secret_in_a_binary_file_stops_the_save(machine):
    (machine.dirty / "cache.bin").write_bytes(b"k\0token: ghp_" + b"C" * 36 + b"\n")
    os.utime(machine.dirty / "cache.bin", (OLD, OLD))
    f = rescue(machine)
    assert not any("devx-dirty" in r for r in origin_refs(machine))
    assert "secret-shaped content in cache.bin" in rows(f, machine.dirty)[0]


def test_a_line_that_starts_with_plus_plus_is_still_read(machine):
    """With -U0, an added '++ x' line prints as '+++ x', the shape of a file header."""
    (machine.dirty / "plus.txt").write_text("++ token=ghp_" + "D" * 36 + "\n", encoding="utf-8")
    os.utime(machine.dirty / "plus.txt", (OLD, OLD))
    f = rescue(machine)
    assert not any("devx-dirty" in r for r in origin_refs(machine))
    assert "secret-shaped content in plus.txt" in rows(f, machine.dirty)[0]


def test_a_worktree_that_changes_during_the_save_gets_an_error_line(machine):
    def runner(argv, cwd, **kw):
        res = iw.run(argv, cwd, **kw)
        if "push" in argv and str(cwd) == str(machine.dirty):
            git(machine.dirty, "add", "wip.txt")  # someone writes the real index now
        return res

    f = rescue(machine, runner=runner)
    assert ("ERROR", str(machine.dirty)) in [(s, t) for s, t, _, _ in f.lines]


def test_the_script_runs_on_plain_python(tmp_path):
    """§7b.11.5: standard library only. The tests run under uv, so run a bare python."""
    plain = next((p for p in ("/usr/bin/python3", "/usr/local/bin/python3") if Path(p).exists()), None)
    if plain is None:
        pytest.skip("no system python3 on this machine")
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH")}
    env["IDLE_WORK_MODE"] = "off"
    res = subprocess.run([plain, "-I", str(REPO / "scripts" / "idle_work.py")], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    assert "Nothing runs" in res.stdout


def test_a_secret_in_a_merge_resolution_stops_the_save(machine):
    """A merge commit's own lines (a conflict resolution) are read too (--cc)."""
    w = machine.unpushed
    git(w, "checkout", "-q", "-b", "side")
    (w / "x.txt").write_text("side\n", encoding="utf-8")
    git(w, "add", "x.txt")
    git(w, "commit", "-q", "-m", "side", when=OLD)
    git(w, "checkout", "-q", "devx-unpushed-mt-bbbb2222")
    (w / "x.txt").write_text("ours\n", encoding="utf-8")
    git(w, "add", "x.txt")
    git(w, "commit", "-q", "-m", "ours", when=OLD)
    subprocess.run(["git", "merge", "-q", "side"], cwd=w, env=ENV, capture_output=True)
    (w / "x.txt").write_text("token=ghp_" + "E" * 36 + "\n", encoding="utf-8")
    git(w, "add", "x.txt")
    git(w, "commit", "-q", "--no-edit", when=OLD)
    assert len(git(w, "rev-parse", "HEAD^@").split()) == 2
    f = rescue(machine)
    assert not any("devx-unpushed" in r for r in origin_refs(machine))
    assert "secret-shaped content in x.txt" in rows(f, w)[0]


def test_a_found_save_reports_the_sha_origin_holds(machine):
    rescue(machine)
    held = origin_refs(machine)[f"refs/heads/rescue/devx-dirty-mt-aaaa1111/{DAY}"]
    time.sleep(1.1)
    f = rescue(machine)
    assert f"saved to an existing rescue ref at {held[:10]}" in rows(f, machine.dirty)[0]



# ── IDLE-3: a draft PR for S3 ───────────────────────────────────────────────


def gh_calls(m) -> list[list[str]]:
    out = []
    for f in sorted(m.gh_calls.iterdir(), key=lambda p: int(p.name)):
        out.append(f.read_bytes().decode("utf-8").split("\0")[:-1])
    return out


def creates(m) -> list[list[str]]:
    return [c for c in gh_calls(m) if c[:2] == ["pr", "create"]]


def drafts(m, **kw):
    f = finder(m, **kw)
    f.scan()
    f.apply({"S3"})
    return f


def s3_row(f, name) -> str:
    return next(ln for ln in f.report() if ln.split("\t")[2] == "S3" and ln.split("\t")[4] == name)


LINKED = {"devx-nopr-mt-dddd4444", "devx-boxsave-mt-77778888", "devx-aaa-later-mt-12121212"}


def heads(m) -> list[str]:
    return [c[c.index("--head") + 1] for c in creates(m)]


def test_a_draft_pr_carries_the_task_and_rescue_lines(machine, monkeypatch):
    monkeypatch.setattr(iw, "MAX_DRAFTS", 5)
    f = drafts(machine)
    made = {c[c.index("--head") + 1]: c for c in creates(machine)}
    assert set(made) == LINKED
    c = made["devx-nopr-mt-dddd4444"]
    assert "--draft" in c and c[c.index("--base") + 1] == "main"
    body = c[c.index("--body") + 1]
    assert body.splitlines()[:2] == ["Task: mt-dddd4444", "Rescue: no review"]
    row = s3_row(f, "devx-nopr-mt-dddd4444")
    assert row.split("\t")[3] == "did" and "draft PR https://github.com/example/repo/pull/" in row


def test_a_task_only_in_a_commit_message_gets_no_draft(machine, monkeypatch):
    """The App links a draft by the mt- id in its head name. With the id only in
    a commit message, the draft would not be linked to its task."""
    monkeypatch.setattr(iw, "MAX_DRAFTS", 5)
    f = drafts(machine)
    assert "devx-plain" not in heads(machine)
    assert "the task is not in the branch name" in s3_row(f, "devx-plain")


def test_a_draft_never_pushes_and_never_touches_a_branch_with_a_pr(machine, monkeypatch):
    monkeypatch.setattr(iw, "MAX_DRAFTS", 5)
    calls = []

    def runner(argv, cwd, **kw):
        calls.append((argv, kw))
        return iw.run(argv, cwd, **kw)

    drafts(machine, runner=runner)
    assert not any("push" in a for a, _ in calls)
    assert "devx-haspr-mt-eeee5555" not in heads(machine) and "ishaan-feature" not in heads(machine)
    made = [kw for a, kw in calls if a[1:3] == ["pr", "create"]]
    assert made and all(kw.get("env", {}).get("GH_PROMPT_DISABLED") == "1" for kw in made)


def test_a_branch_with_no_task_gets_no_draft(machine):
    git(machine.repo, "checkout", "-q", "-b", "devx-notask", "main")
    commit(machine.repo, "nt.txt", "work that names no task")
    git(machine.repo, "push", "-q", "origin", "devx-notask")
    git(machine.repo, "checkout", "-q", "main")
    f = drafts(machine)
    assert "devx-notask" not in heads(machine)
    assert "no draft: no task (report only)" in s3_row(f, "devx-notask")


def _their_commit(cwd, name):
    (cwd / name).write_text("theirs", encoding="utf-8")
    git(cwd, "add", name)
    subprocess.run(["git", "commit", "-q", "-m", "their work"], cwd=cwd, check=True,
                   env={**ENV, "GIT_AUTHOR_NAME": "Ishaan P", "GIT_AUTHOR_EMAIL": "i@example.com",
                        "GIT_AUTHOR_DATE": f"@{int(OLD)} +0000", "GIT_COMMITTER_DATE": f"@{int(OLD)} +0000"})


def test_another_persons_commits_get_no_draft(machine):
    """Rule 3 for a branch with no PR: its head name is plain, its author is not ours."""
    git(machine.repo, "checkout", "-q", "-b", "devx-pair-mt-abcd0001", "main")
    _their_commit(machine.repo, "p.txt")
    git(machine.repo, "push", "-q", "origin", "devx-pair-mt-abcd0001")
    git(machine.repo, "checkout", "-q", "main")
    f = drafts(machine)
    assert "devx-pair-mt-abcd0001" not in heads(machine)
    assert "another person's commits (rule 3)" in s3_row(f, "devx-pair-mt-abcd0001")


def test_a_persons_commit_that_only_origin_holds_still_stops_the_draft(machine, tmp_path):
    """The local ref is stale: another clone pushed a person's commit to origin.
    The check reads the ORIGIN tip, not the local ref."""
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(machine.origin), str(other))
    git(other, "checkout", "-q", "devx-nopr-mt-dddd4444")
    _their_commit(other, "q.txt")
    git(other, "push", "-q", "origin", "devx-nopr-mt-dddd4444")
    git(machine.repo, "fetch", "-q", "origin")  # moves origin/<name>, never refs/heads/<name>
    f = drafts(machine)
    assert "devx-nopr-mt-dddd4444" not in heads(machine)
    assert "another person's commits (rule 3)" in s3_row(f, "devx-nopr-mt-dddd4444")


def test_a_branch_checked_out_in_a_live_worktree_gets_no_draft(machine, monkeypatch):
    monkeypatch.setattr(iw, "MAX_DRAFTS", 5)
    wt = machine.repo.parent / "wt-live"
    git(machine.repo, "worktree", "add", "-q", str(wt), "devx-nopr-mt-dddd4444")
    (wt / "edit.txt").write_text("typed an hour ago", encoding="utf-8")
    age(wt / "edit.txt", NOW - 2 * 3600)
    f = drafts(machine)
    assert "devx-nopr-mt-dddd4444" not in heads(machine)
    assert "checked out and changed it lately" in s3_row(f, "devx-nopr-mt-dddd4444")


def test_two_failed_creates_stop_the_drafts_of_the_run(machine, monkeypatch):
    monkeypatch.setattr(iw, "MAX_DRAFTS", 5)
    seen = []

    def runner(argv, cwd, **kw):
        if argv[1:3] == ["pr", "create"]:
            seen.append(argv)
            return 1, ""
        return iw.run(argv, cwd, **kw)

    f = drafts(machine, runner=runner)
    assert len(seen) == 2
    assert sum("gh pr create failed twice" in ln for ln in f.report()) == 1


def test_a_run_opens_at_most_the_cap(machine, monkeypatch):
    monkeypatch.setattr(iw, "MAX_DRAFTS", 2)
    f = drafts(machine)
    assert len(creates(machine)) == 2
    assert sum("the cap of 2 is reached" in ln for ln in f.report()) == 1


def test_a_branch_that_got_a_pr_since_the_scan_gets_no_draft(machine, monkeypatch):
    monkeypatch.setattr(iw, "MAX_DRAFTS", 5)
    f = finder(machine)
    f.scan()
    machine.haspr.write_text("devx-nopr-mt-dddd4444\n", encoding="utf-8")
    f.apply({"S3"})
    assert "devx-nopr-mt-dddd4444" not in heads(machine)
    assert "it has a PR now" in s3_row(f, "devx-nopr-mt-dddd4444")


def test_a_branch_that_moved_since_the_scan_gets_no_draft(machine, monkeypatch):
    monkeypatch.setattr(iw, "MAX_DRAFTS", 5)
    f = finder(machine)
    f.scan()
    git(machine.repo, "checkout", "-q", "devx-nopr-mt-dddd4444")
    commit(machine.repo, "more.txt", "more work", when=NOW)
    git(machine.repo, "push", "-q", "origin", "devx-nopr-mt-dddd4444")
    git(machine.repo, "checkout", "-q", "main")
    f.apply({"S3"})
    assert "devx-nopr-mt-dddd4444" not in heads(machine)
    assert "the branch moved since the scan" in s3_row(f, "devx-nopr-mt-dddd4444")


def test_no_draft_opens_when_the_worktree_list_cannot_be_read(machine, monkeypatch):
    monkeypatch.setattr(iw, "MAX_DRAFTS", 5)

    def runner(argv, cwd, **kw):
        if argv[2:4] == ["worktree", "list"]:
            return 128, ""
        return iw.run(argv, cwd, **kw)

    f = drafts(machine, runner=runner)
    assert creates(machine) == []
    assert "the worktree list cannot be read" in s3_row(f, "devx-nopr-mt-dddd4444")



# ── IDLE-4: stop an idle session (S4), release a stale run (S5) ─────────────

TASK_ID = "0000abcd-1111-2222-3333-444444444444"  # short id mt-0000abcd


class Runs:
    """The Metorite side: the open runs, and each release with its handoff."""

    def __init__(self, runs=None, ok=True):
        self.runs = runs if runs is not None else [
            {"id": "run-idle", "task_id": TASK_ID, "status": "in_progress",
             "agent_label": {"untrusted_text": "lane-idle"}, "agent_host": {"untrusted_text": "metorite-home"}},
            {"id": "run-other-host", "task_id": TASK_ID, "status": "in_progress", "agent_label": "lane-idle",
             "agent_host": "VJ laptop"},
            {"id": "run-done", "task_id": TASK_ID, "status": "completed", "agent_label": "lane-idle",
             "agent_host": "metorite-home"},
        ]
        self.ok = ok
        self.released: list[tuple[str, dict]] = []

    def release(self, run_id, handoff):
        self.released.append((run_id, handoff))
        return self.ok


def stopped(m) -> list[str]:
    return m.stopped.read_text(encoding="utf-8").split() if m.stopped.exists() else []


def task_tree(m, when=OLD, dirty=False):
    """The worktree of lane-idle's task: a branch that carries mt-0000abcd, pushed and with a PR."""
    wt = m.tree("idle4", "devx-idle4-mt-0000abcd")
    commit(wt, "w.txt", "work", when=when)
    git(wt, "push", "-q", "origin", "devx-idle4-mt-0000abcd")
    prs = m.gh_calls.parent / "prs.json"
    prs.write_text(prs.read_text(encoding="utf-8") + "devx-idle4-mt-0000abcd\n", encoding="utf-8")
    if dirty:
        (wt / "wip.txt").write_text("unsaved", encoding="utf-8")
        age(wt / "wip.txt", OLD)
    return wt


def stop_run(m, runs=None, states=("S4",), **kw):
    runs = runs or Runs()
    kw.setdefault("open_runs_reader", lambda: runs.runs)
    f = finder(m, releaser=runs.release, **kw)
    f.scan()
    f.apply(set(states))
    return f, runs


def s4_row(f, name) -> str:
    return next(ln for ln in f.report() if ln.split("\t")[2] == "S4" and ln.split("\t")[4] == name)


def test_an_idle_session_is_stopped_and_its_run_released_with_a_handoff(machine):
    task_tree(machine)
    f, runs = stop_run(machine)
    assert stopped(machine) == ["s1"]  # lane-idle only
    assert [r for r, _ in runs.released] == ["run-idle"]  # not another host's run, not a done one
    handoff = runs.released[0][1]
    assert all(handoff[k] for k in ("done", "left", "next"))
    row = s4_row(f, "lane-idle")
    assert row.split("\t")[3] == "did" and "1 run(s) released with a handoff" in row


def test_a_keeper_lane_and_a_keep_listed_session_are_never_stopped(machine):
    """Rule 4 (keeper-lanes.txt) and rule 7 (idle-keep.txt)."""
    task_tree(machine)
    f, _runs = stop_run(machine)
    assert "s2" not in stopped(machine) and "s3" not in stopped(machine)
    assert "never stopped" in s4_row(f, "lane-keep") and "never stopped" in s4_row(f, "lane-keeper")
    assert s4_row(f, "lane-keep").split("\t")[3] == "would"


def test_on_a_persons_machine_nothing_is_stopped(machine):
    task_tree(machine)
    _f, runs = stop_run(machine, person=True)
    assert stopped(machine) == [] and runs.released == []


def test_a_session_whose_worktree_changed_in_the_last_hour_is_not_stopped(machine):
    """Rule 2: the worktree of its task is clean and pushed, and its last change
    (a commit) is 30 minutes old. Only the one-hour rule can stop the stop."""
    task_tree(machine, when=NOW - 1800)
    f, runs = stop_run(machine)
    assert stopped(machine) == [] and runs.released == []
    assert "changed in the last hour (rule 2)" in s4_row(f, "lane-idle")


def test_a_session_whose_task_worktree_holds_unsaved_work_is_not_stopped(machine):
    task_tree(machine, dirty=True)
    f, _runs = stop_run(machine)
    assert stopped(machine) == []
    assert "holds unsaved work" in s4_row(f, "lane-idle")


def test_a_session_with_no_mapped_worktree_is_not_stopped(machine):
    """Its cwd is the primary checkout, as on the box: with no worktree for its
    runs' tasks there is nothing to check, so it keeps running."""
    f, runs = stop_run(machine)
    assert stopped(machine) == [] and runs.released == []
    assert "no worktree here maps to its runs' tasks" in s4_row(f, "lane-idle")


def test_two_sessions_with_one_name_stop_nothing(machine):
    """An old session and a new one share a name: their runs cannot be told
    apart, so the stop of the old one could release the new one's run."""
    task_tree(machine)
    agents = json.loads(machine.agents_file.read_text(encoding="utf-8"))
    agents.append({**next(a for a in agents if a["name"] == "lane-idle"), "sessionId": "s9", "id": "s9",
                   "state": "working"})
    machine.agents_file.write_text(json.dumps(agents), encoding="utf-8")
    f, runs = stop_run(machine)
    assert stopped(machine) == [] and runs.released == []
    assert "another session here has the same name" in s4_row(f, "lane-idle")


def test_a_session_that_is_working_now_is_not_stopped(machine):
    task_tree(machine)
    agents = json.loads(machine.agents_file.read_text(encoding="utf-8"))
    f = finder(machine, releaser=Runs().release, open_runs_reader=lambda: Runs().runs)
    f.scan()
    for a in agents:
        if a["name"] == "lane-idle":
            a["state"] = "working"
    machine.agents_file.write_text(json.dumps(agents), encoding="utf-8")
    f.apply({"S4"})
    assert stopped(machine) == []
    assert "it is working now" in s4_row(f, "lane-idle")


def test_unreadable_runs_leave_the_session_running(machine):
    task_tree(machine)
    f, runs = stop_run(machine, open_runs_reader=lambda: None)
    assert stopped(machine) == [] and runs.released == []
    assert "its runs cannot be read" in s4_row(f, "lane-idle")


def test_a_failed_release_is_reported_and_left_for_s5(machine):
    task_tree(machine)
    f, _runs = stop_run(machine, runs=Runs(ok=False))
    assert stopped(machine) == ["s1"]
    assert "1 release(s) failed (S5 next pass)" in s4_row(f, "lane-idle")


def test_a_release_never_goes_out_without_a_handoff(machine, monkeypatch):
    task_tree(machine)
    monkeypatch.setattr(iw, "STOP_HANDOFF", {"done": "x", "left": "", "next": "y"})
    f, runs = stop_run(machine)
    assert runs.released == []  # the empty "left" stops the release itself
    assert "1 release(s) failed" in s4_row(f, "lane-idle")


def test_a_stale_run_whose_session_is_gone_is_released_with_a_handoff(machine):
    stale = [{"id": "run-stale", "task_id": "t1", "stranded": True, "agent_label": "lane-gone",
              "agent_host": "metorite-home"},
             {"id": "run-live", "task_id": "t2", "stranded": True, "agent_label": "lane-idle",
              "agent_host": "metorite-home"}]
    runs = Runs()
    f = finder(machine, runs_reader=lambda: stale, releaser=runs.release,
               open_runs_reader=lambda: runs.runs)
    f.scan()
    f.apply({"S5"})
    assert [r for r, _ in runs.released] == ["run-stale"]
    assert all(runs.released[0][1][k] for k in ("done", "left", "next"))
    assert stopped(machine) == []



# ── IDLE-5: route each rescued item (S6 a person, S7 a lane) ────────────────

BOX = "box@example.com"
TASKS = {
    "mt-ffff6666": {"id": "task-ffff", "project_id": "proj-x", "assignees": [BOX, "agent:lane-docx"]},
    "mt-77778888": {"id": "task-7777", "project_id": "proj-mapped", "assignees": [BOX]},
}


class Board:
    def __init__(self, tasks=None, ok=True):
        self.tasks = tasks if tasks is not None else dict(TASKS)
        self.ok = ok
        self.comments: list[tuple[str, str]] = []

    def read(self, short):
        return self.tasks.get(short)

    def comment(self, task_id, body):
        self.comments.append((task_id, body))
        return self.ok


def route_run(m, board=None, states=("S6", "S7"), now=NOW, **kw):
    board = board or Board()
    f = finder(m, task_reader=board.read, commenter=board.comment, member=BOX, now=now, **kw)
    f.scan()
    f.apply(set(states))
    return f, board


def rows_of(f, state):
    return [ln.split("\t") for ln in f.report() if ln.split("\t")[2] == state]


def notes(m) -> list[str]:
    p = m.lanes / "merge-queue.log"
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def test_an_agent_assignee_routes_the_item_to_that_lane(machine):
    f, board = route_run(machine)
    [row] = [r for r in rows_of(f, "S7") if r[5] == "mt-ffff6666"]
    assert row[3] == "did" and "landing lane lane-docx (its agent: assignee)" in row[6]
    assert any("FOR lane-docx" in n and "rescue/devx-saved/20261128" in n for n in notes(machine))
    assert ("task-ffff", board.comments[0][1]) == board.comments[0] and "lane-docx" in board.comments[0][1]


def test_a_mapped_project_routes_to_its_lane_and_an_unknown_lane_is_ignored(machine):
    (machine.lanes / "lane-projects.tsv").write_text(
        "proj-mapped\tlane-keeper\nproj-other\tlane-nobody\n", encoding="utf-8")
    f, _board = route_run(machine)
    [row] = [r for r in rows_of(f, "S7") if r[5] == "mt-77778888"]
    assert "landing lane lane-keeper (lane-projects.tsv)" in row[6]
    errors = [r for r in rows_of(f, "ERROR") if "lane-nobody" in r[6]]
    assert errors and "not on keeper-lanes.txt" in errors[0][6]


def test_a_person_gets_one_digest_a_day_and_never_a_second(machine):
    tasks = {"mt-ffff6666": {"id": "task-ffff", "project_id": "p", "assignees": [BOX, "ishaan@example.com"]},
             "mt-77778888": {"id": "task-7777", "project_id": "p", "assignees": ["ishaan@example.com"]}}
    f, board = route_run(machine, board=Board(tasks))
    assert len(board.comments) == 1  # ONE digest for both items
    body = board.comments[0][1]
    assert body.startswith("@ishaan@example.com") and "mt-ffff6666" in body and "mt-77778888" in body
    assert all(r[3] == "did" for r in rows_of(f, "S6"))
    # The same day: no second digest.
    _f2, board2 = route_run(machine, board=Board(tasks))
    assert board2.comments == []
    # The next day: one more.
    _f3, board3 = route_run(machine, board=Board(tasks), now=NOW + 86400)
    assert len(board3.comments) == 1


def test_the_box_member_alone_is_never_asked(machine):
    tasks = {"mt-ffff6666": {"id": "t1", "project_id": "p", "assignees": [BOX]},
             "mt-77778888": {"id": "t2", "project_id": "p", "assignees": []}}
    f, board = route_run(machine, board=Board(tasks))
    assert board.comments == [] and rows_of(f, "S6") == []
    assert len(rows_of(f, "DIGEST")) == 2


def test_a_lane_note_goes_out_once_per_item(machine):
    route_run(machine)
    first = len(notes(machine))
    f, board = route_run(machine)
    assert len(notes(machine)) == first and board.comments == []
    assert any("already sent to lane-docx" in r[6] for r in rows_of(f, "S7"))


def test_a_failed_comment_sends_no_note_and_is_retried_next_run(machine):
    f, _board = route_run(machine, board=Board(ok=False))
    assert notes(machine) == []
    assert any("the task comment failed" in r[6] for r in rows_of(f, "S7"))
    _f2, board2 = route_run(machine)
    assert board2.comments  # retried


def test_no_token_means_no_route(machine):
    f = finder(machine)
    f.scan()
    f.apply({"S6", "S7"})
    assert rows_of(f, "S7") == [] and notes(machine) == []
    assert any("no Metorite token" in r[6] for r in rows_of(f, "S6"))


def test_an_idle3_draft_is_routed_too(machine, tmp_path):
    drafts = tmp_path / "drafts.json"
    drafts.write_text(json.dumps([{"number": 42, "title": "Rescue: devx-x-mt-ffff6666 (mt-ffff6666)",
                                   "isDraft": True},
                                  {"number": 43, "title": "Rescue: y (mt-77778888)", "isDraft": False}]),
                      encoding="utf-8")

    def runner(argv, cwd, **kw):
        if argv[:3] == [machine.gh, "pr", "list"] and "isDraft" in " ".join(argv):
            return 0, drafts.read_text(encoding="utf-8")
        return iw.run(argv, cwd, **kw)

    f, _board = route_run(machine, runner=runner)
    targets = [r[4] for r in rows_of(f, "S7")]
    assert "PR #42" in targets and "PR #43" not in targets


def test_an_agent_assignee_wins_over_the_project_map(machine):
    (machine.lanes / "lane-projects.tsv").write_text("proj-x\tlane-keeper\n", encoding="utf-8")
    f, _board = route_run(machine)
    [row] = [r for r in rows_of(f, "S7") if r[5] == "mt-ffff6666"]
    assert "landing lane lane-docx" in row[6]



def test_two_items_on_one_task_get_one_comment_and_one_note(machine):
    """One question per task: the rescue ref and a draft of the same task share it."""
    tasks = {"mt-ffff6666": {"id": "task-same", "project_id": "p", "assignees": ["agent:lane-docx"]},
             "mt-77778888": {"id": "task-same", "project_id": "p", "assignees": ["agent:lane-docx"]}}
    f, board = route_run(machine, board=Board(tasks))
    assert len(board.comments) == 1
    assert "rescue/devx-saved/20261128" in board.comments[0][1]
    assert "rescue/box-wt-boxsave/20261128" in board.comments[0][1]
    assert sum("FOR lane-docx" in n for n in notes(machine)) == 1
    assert all(r[3] == "did" for r in rows_of(f, "S7"))


def test_an_unknown_box_member_asks_nobody(machine):
    """whoami failed: the box member could be any assignee, so no S6 at all."""
    tasks = {"mt-ffff6666": {"id": "t1", "project_id": "p", "assignees": [BOX]},
             "mt-77778888": {"id": "t2", "project_id": "p", "assignees": ["ishaan@example.com"]}}
    board = Board(tasks)
    f = finder(machine, task_reader=board.read, commenter=board.comment, member="")
    f.scan()
    f.apply({"S6", "S7"})
    assert board.comments == [] and rows_of(f, "S6") == []


def test_a_broken_state_file_is_replaced_not_a_crash(machine):
    (machine.lanes / "idle-routed.json").write_text("[1, 2]", encoding="utf-8")
    _f, board = route_run(machine)
    assert board.comments
    assert isinstance(json.loads((machine.lanes / "idle-routed.json").read_text(encoding="utf-8")), dict)
