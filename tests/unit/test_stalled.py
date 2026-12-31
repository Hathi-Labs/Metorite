"""Task 7225: the stalled report (scripts/home_server/stalled.py).

A fake runner serves git, gh and claude, and a fake writer takes the comment.
"""

import datetime as dt
import importlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BOX = Path(__file__).resolve().parents[2] / "scripts" / "home_server"
NOW = 1_800_000_000.0
H, D = 3600.0, 86400.0
FILES = ("maint", "idle_work", "stalled")


@pytest.fixture
def st(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):  # a git hook sets them, and then `cwd` does not count
        monkeypatch.delenv(name, raising=False)
    monkeypatch.syspath_prepend(str(BOX.parent))
    monkeypatch.syspath_prepend(str(BOX))
    for name in FILES:
        monkeypatch.delitem(sys.modules, name, raising=False)
    mod = importlib.import_module("stalled")
    yield mod
    for name in FILES:
        sys.modules.pop(name, None)


def iso(ago_s):
    return dt.datetime.fromtimestamp(NOW - ago_s, dt.UTC).isoformat().replace("+00:00", "Z")


def finder(st, runner=lambda *a, **k: (1, ""), machine="metorite-home"):
    return st.idle_work.Finder(now=NOW, machine=machine, person=True, runner=runner)


def no_prs(st):
    return st.sweep.PRs({}, set())


def run_of(label, ago_s, host="metorite-home", status="in_progress"):
    return {"agent_label": {"untrusted_text": label}, "agent_host": {"untrusted_text": host}, "status": status,
            "task_id": "cb7a29ce-0000", "last_activity_at": iso(ago_s)}


def rows_of(st, runs, live=("lane-a",)):
    return [(r.kind, r.step) for r in st.run_rows(runs, [{"name": n, "pid": 1} for n in live], "metorite-home", NOW)]


def test_a_stopped_lane_and_a_quiet_hold_show(st):
    assert rows_of(st, [run_of("lane-gone", 3 * H)]) == [("lane", "continue")]
    assert rows_of(st, [run_of("lane-gone", 20 * D)]) == [("lane", "ask the owner")]
    assert rows_of(st, [run_of("lane-a", 25 * H)]) == [("hold", "continue")]
    assert rows_of(st, [run_of("a", 25 * H)]) == [("hold", "continue")]  # the label with no prefix


def test_work_that_moves_or_waits_on_a_person_or_is_elsewhere_does_not_show(st):
    assert rows_of(st, [run_of("lane-a", 23 * H), run_of("lane-gone", H)]) == []
    assert rows_of(st, [run_of("lane-a", 48 * H, status="awaiting")]) == []
    assert rows_of(st, [run_of("lane-gone", 48 * H, host="aroh-dev-1")]) == []


def test_a_hold_with_no_name_shows_after_24_h_and_not_as_a_stopped_lane(st):
    assert rows_of(st, [run_of("", 3 * H), run_of("", 30 * H, status="awaiting")]) == []
    assert rows_of(st, [run_of("", 25 * H)]) == [("hold", "continue")]


def test_a_hold_with_no_machine_or_on_another_machine_shows_on_the_home_box(st):
    runs = [run_of("a", 30 * H, host=""), run_of("b", 23 * H, host=""), run_of("c", 15 * D, host="VJ PC"),
            run_of("d", 13 * D, host="VJ PC"), run_of("e", 40 * D, host="VJ PC", status="awaiting"),
            run_of("f", 13 * D, host="", status="awaiting"), run_of("g", 40 * D, host="", status="awaiting")]
    rows = st.run_rows(runs, [], "metorite-home", NOW, home=True)
    assert [(r.target.split(",")[0], r.step) for r in rows] == [
        ("a", "continue"), ("g", "ask the owner"), ("tasks held on VJ PC", "ask the owner")]
    assert "waits on an answer" in rows[1].why
    assert rows[2].why.startswith("2 ")
    assert st.run_rows(runs, [], "aroh-dev-1", NOW) == []


def test_a_session_with_no_process_is_not_live(st):
    rows = st.run_rows([run_of("lane-a", 3 * H)], [{"name": "lane-a"}], "metorite-home", NOW)
    assert [r.kind for r in rows] == ["lane"]


def test_an_unread_source_is_a_row_and_never_silence(st):
    f = finder(st)
    assert [r.kind for r in st.run_rows(None, [], "m", NOW)] == ["not read"]
    assert [r.kind for r in st.run_rows([], None, "m", NOW)] == ["not read"]
    assert [r.kind for r in st.pr_rows(f, True)] == ["not read"]
    assert [(r.kind, r.target) for r in st.tree_rows(f, no_prs(st))] == [("not read", "the worktrees")]
    assert [r.kind for r in st.branch_rows(f)] == ["not read"]
    assert [r.kind for r in st.local_rows(f, no_prs(st))] == ["not read"]


def test_a_failed_git_log_is_never_no_commits(st, monkeypatch):
    f = finder(st, lambda argv, *a, **k: (124, "") if "log" in argv else (0, f"lost s1 {int(NOW - 9 * D)} me\n"))
    monkeypatch.setattr(f, "worktrees", lambda: [{"path": "/w/a", "head": "s1"}])
    monkeypatch.setattr(f, "tree_facts", lambda wt: {"dirty": 0, "unpushed": 1, "idle": 9 * D})
    assert [r.target for r in st.local_rows(f, no_prs(st))] == ["the local branches"]
    assert [r.target for r in st.tree_rows(f, no_prs(st))] == ["the commits of the worktrees"]


@pytest.mark.parametrize(("source", "kinds"), [
    ("the task holds", {"lane", "hold"}), ("the sessions", {"lane", "hold"}), ("the open PRs", {"PR"}),
    ("the worktrees", {"files", "commits"}), ("the commits of the worktrees", {"commits"}),
    ("the branches", {"commits"}), ("the local branches", {"commits"}),
])
def test_the_rows_of_an_unread_source_stay_known(st, source, kinds):
    old = st.keys_of([st.Row(k, "x", "y", "continue") for k in st.KINDS if k != "not read"], {})
    kept = st.keys_of([st.Row("not read", source, "y", "continue")], old)["keys"]
    assert {k[0] for k in kept} == kinds


def test_the_commits_of_real_worktrees_and_branches(st, tmp_path):
    """Real git, because a fake agrees with each flag. Only work that no remote and no PR has shows."""
    repo = tmp_path / "repo"

    def git(*argv, cwd=repo):
        who = ["-c", "user.name=me", "-c", "user.email=me@x", "-c", "commit.gpgsign=false"]
        return subprocess.run(["git", *who, *argv], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "--bare", "origin.git", cwd=tmp_path)
    git("clone", "-q", "origin.git", "repo", cwd=tmp_path)
    git("commit", "-q", "--allow-empty", "-m", "base")
    git("push", "-q", "origin", "HEAD:refs/heads/main")
    for name in ("lost", "pushed", "in-pr"):
        git("worktree", "add", "-q", "-b", name, f"../wt-{name}")
        git("commit", "-q", "--allow-empty", "-m", name, cwd=tmp_path / f"wt-{name}")
        git("branch", f"b-{name}", name)
    git("push", "-q", "origin", "pushed")
    head = git("rev-parse", "in-pr")
    prs = st.sweep.PRs({"other": [st.sweep.PR(1, "MERGED", "other", head, "main", 0.0, "me"),
                                  st.sweep.PR(2, "MERGED", "other", "0" * 39 + "1", "main", 0.0, "me")]}, set())
    f = st.idle_work.Finder(now=st.time.time() + 9 * D, machine="m", person=True, repo=repo)
    assert [(r.kind, r.target) for r in st.tree_rows(f, prs)] == [("commits", "wt-lost")]
    assert [(r.kind, r.target) for r in st.local_rows(f, prs)] == [("commits", "b-lost")]


def test_a_failed_git_read_of_one_branch_or_tree_is_a_row(st, monkeypatch, tmp_path):
    def broken(word):
        def runner(argv, *_a, **_k):
            line = " ".join(argv)
            if word in line:
                return 1, ""
            if "ls-remote" in line:
                return 0, "abc\trefs/heads/x\n"
            if "for-each-ref" in line:
                return 0, "" if "--merged" in line else "x\n"
            return 0, "1 me\n" if "%an" in line else "1\n" if "log" in argv or "rev-list" in line else ""
        return finder(st, runner)

    for word, name in (("for-each-ref --format", "the branches"), ("log -1 --format=%ct", "x")):
        assert [(r.kind, r.target) for r in st.branch_rows(broken(word))] == [("not read", name)], word
    f = finder(st, lambda *a, **k: (1, ""))  # the finder found it, and then git failed

    def find():
        f.branch_items["x"] = {"sha": "abc"}
        f.add("S3", "x", None, "pushed, no PR")

    monkeypatch.setattr(f, "find_branches", find)
    assert [(r.kind, r.target) for r in st.branch_rows(f)] == [("not read", "x")]
    assert "error" in broken("rev-list").tree_facts({"path": str(tmp_path)})
    assert "error" not in broken("nothing").tree_facts({"path": str(tmp_path)})


def test_a_local_branch_with_commits_that_no_remote_has_shows(st, monkeypatch, tmp_path):
    """The branch of a merged PR has another name here, or it is behind the head of the PR."""
    refs = {"lost": ("s1", 4, "me"), "fresh": ("s2", 2, "me"), "merge-bot/pr-1": ("s3", 9, "me"), "after": ("s4", 9, "me"),
            "in-tree": ("s5", 9, "me"), "pushed": ("s6", 9, "me"), "ishaan-x": ("s7", 9, "me"), "old": ("s8", 20, "me"),
            "behind": ("s9", 9, "me"), "his": ("s10", 9, "Ishaan K"), "gone-tree": ("s11", 9, "me")}
    holds = {"h1": {"s3"}, "h2": {"s9"}, "s0": set()}  # what the head of each PR holds

    def runner(argv, *_a, **_k):
        if "for-each-ref" in argv:
            return 0, "".join(f"{n} {s} {int(NOW - d * D)} {a}\n" for n, (s, d, a) in refs.items())
        assert "--ignore-missing" in argv
        out = {"s6"}.union(*(holds[a] for a in argv if a in holds))
        return 0, "\n".join(f"{s} {'s9 s1' if s == 's4' else 'p1 p2' if s == 's8' else 'p1'}" for s, _, _ in refs.values() if s not in out)

    f = finder(st, runner)
    monkeypatch.setattr(st, "HEADS", 1)  # more than one git call
    monkeypatch.setattr(f, "worktrees", lambda: [{"path": str(tmp_path), "branch": "in-tree"},
                                                 {"path": "/w/gone", "branch": "gone-tree"}])
    head = lambda name, sha: st.sweep.PR(1, "MERGED", name, sha, "main", 0.0, "me")  # noqa: E731
    prs = st.sweep.PRs({"x": [head("x", "h1")], "y": [head("y", "h2")], "after": [head("after", "s0")]}, set())
    assert [(r.target, r.step) for r in st.local_rows(f, prs)] == [
        ("lost", "continue"), ("after", "continue"), ("gone-tree", "continue"), ("old", "ask the owner")]
    assert ["merge commits" in r.why for r in st.local_rows(f, prs)] == [False, False, False, True]
    assert "its PR does not have" in st.local_rows(f, prs)[1].why
    assert [r.kind for r in st.local_rows(f, None)] == ["not read"]


def test_a_worktree_whose_commits_a_pr_holds_does_not_show(st, monkeypatch):
    """The usual worktree after a squash merge: no remote has its commits, and the PR has them."""
    def runner(argv, *_a, **_k):
        assert argv.index("t1") < argv.index("--not") < argv.index("h1")
        return 0, "t2 c1\nc1 base\nt0 base x\nt3 c1 base\n"

    f = finder(st, runner)
    monkeypatch.setattr(f, "worktrees", lambda: [{"path": f"/w/{h}", "head": h} for h in ("t1", "t3", "t2", "t0")])
    monkeypatch.setattr(f, "tree_facts", lambda wt: {"dirty": 0, "unpushed": 5, "idle": 9 * D})
    prs = st.sweep.PRs({"x": [st.sweep.PR(1, "MERGED", "x", "h1", "main", 0.0, "me")]}, set())
    assert [(r.target, r.why[:9]) for r in st.tree_rows(f, prs)] == [
        ("t2", "2 commits"), ("t3", "2 commits"), ("t0", "1 merge c")]
    rows = st.tree_rows(f, None)
    assert [(r.kind, r.target) for r in rows] == [("not read", "the commits of the worktrees")]
    assert rows[0].target in st.HIDES


def test_a_pr_list_that_can_be_cut_is_not_read(st, monkeypatch):
    monkeypatch.setattr(st, "PR_LIMIT", 2)
    assert _prs(st, [pr(1, 3 * D)]) == [("#1", "merge")]
    assert _prs(st, [pr(1, 3 * D), pr(2, 3 * D)]) == [("the open PRs", "continue")]


def _prs(st, prs, home=True, local=("here",)):
    def runner(argv, *_a, **_k):
        if argv[:2] == ["gh", "api"]:
            return 0, "me\n"
        return (0, json.dumps(prs)) if argv[0] == "gh" else (0, "\n".join(local))

    return [(r.target, r.step) for r in st.pr_rows(finder(st, runner), home)]


def pr(n, ago_s, state="CLEAN", draft=False, head="here", author="me"):
    return {"number": n, "updatedAt": iso(ago_s), "mergeStateStatus": state, "isDraft": draft, "headRefName": head,
            "author": {"login": author}}


def test_each_old_pr_gets_its_next_step(st):
    assert _prs(st, [pr(1, 3 * D), pr(2, 3 * D, "DIRTY"), pr(3, 3 * D, draft=True), pr(4, 15 * D), pr(5, D)]) == [
        ("#4", "ask the owner"), ("#1", "merge"), ("#2", "continue"), ("#3", "continue")]


def test_the_pr_of_another_person_never_shows(st):
    assert _prs(st, [pr(1, 9 * D, author="other"), pr(2, 9 * D, head="ishaan-x"), pr(3, 9 * D, head="auto-revert/1")]) == []


def test_a_pr_with_no_branch_here_shows_on_the_home_box_only(st):
    assert _prs(st, [pr(1, 3 * D, head="away")]) == [("#1", "merge")]
    assert _prs(st, [pr(1, 3 * D, head="away")], home=False) == []


def test_old_files_and_old_commits_show_and_fresh_ones_do_not(st, monkeypatch):
    f = finder(st, lambda *a, **k: (0, "c1 base\n"))
    facts = {
        "/w/old-files": {"dirty": 2, "unpushed": 0, "idle": 49 * H},
        "/w/new-files": {"dirty": 2, "unpushed": 0, "idle": 47 * H},
        "/w/commits": {"dirty": 0, "unpushed": 1, "idle": 73 * H},
        "/w/new-commits": {"dirty": 0, "unpushed": 1, "idle": 71 * H},
        "/w/slow": {"error": "git status ran past 600 s: state unknown"},
        "/w/gone": None,
    }
    monkeypatch.setattr(f, "worktrees", lambda: [{"path": p, "head": "c1"} for p in facts])
    monkeypatch.setattr(f, "tree_facts", lambda wt: facts[wt["path"]])
    assert [(r.kind, r.target) for r in st.tree_rows(f, no_prs(st))] == [
        ("commits", "commits"), ("files", "old-files"), ("not read", "slow")]


def test_the_worktree_of_another_person_never_shows(st, monkeypatch):
    f = finder(st, lambda *a, **k: (0, "c1 base\n"))
    monkeypatch.setattr(f, "worktrees", lambda: [{"path": "/w/x", "branch": "ishaan-x", "head": "c1"}])
    monkeypatch.setattr(f, "tree_facts", lambda wt: {"dirty": 2, "unpushed": 1, "idle": 9 * D})
    assert st.tree_rows(f, no_prs(st)) == []


def test_the_worktrees_stop_before_the_time_limit_and_say_so(st, monkeypatch):
    f = finder(st, lambda *a, **k: (0, ""))
    monkeypatch.setattr(f, "worktrees", lambda: [{"path": f"/w/{i}"} for i in range(5)])
    monkeypatch.setattr(f, "tree_facts", lambda wt: {"dirty": 1, "unpushed": 0, "idle": 9 * D})
    monkeypatch.setenv("METORITE_DEADLINE", str(st.time.time() + 5000))
    assert len(st.tree_rows(f, no_prs(st))) == 5
    monkeypatch.setenv("METORITE_DEADLINE", str(st.time.time() + 800))
    [row] = st.tree_rows(f, no_prs(st))
    assert (row.kind, row.target, row.why) == ("not read", "the worktrees", "no time for 5 of 5")
    assert row.target in st.HIDES


def test_a_pushed_branch_with_no_pr_shows_after_3_days(st, monkeypatch):
    f = finder(st, lambda argv, *a, **k: (0, f"{int(NOW - (D if 'new' in argv else 4 * D))} {'Ishaan K' if 'his' in argv else 'me'}"))

    def find():
        for name, sha in (("a", "old"), ("b", "new"), ("c", "his")):
            f.branch_items[name] = {"sha": sha}
            f.add("S3", name, None, "pushed, no PR")

    monkeypatch.setattr(f, "find_branches", find)
    assert [(r.kind, r.target) for r in st.branch_rows(f)] == [("commits", "a")]


def _job(name, ago_s, result="ok", mode="real"):
    return [iso(ago_s), iso(ago_s), name, mode, result, "abc"]


def test_a_job_that_did_not_run_shows(st):
    def late(runs, on=lambda j: True):
        return {r.target: r.why for r in st.job_rows(runs, NOW, on)}

    good = [_job("reaper", H), _job("sweep", 20 * H)]
    assert not {"reaper", "sweep"} & set(late(good))
    assert "no good run for" in late([_job("sweep", 20 * H), _job("reaper", 5 * H)])["reaper"]
    assert "freeze" in late([_job("reaper", H), _job("sweep", 60 * H), _job("sweep", H, "freeze")])["sweep"]
    assert late([_job("reaper", H), _job("sweep", H, mode="dry")])["sweep"] == "no good run yet"
    assert late(good, on=lambda j: j != "sweep")["sweep"] == "its timer is off"
    assert "stalled" not in late(good)  # its first run
    assert "exit 1" in late([*good, _job("stalled", 40 * H, "exit 1")])["stalled"]


def test_one_comment_a_day_and_only_when_the_rows_changed(st):
    sent = []

    def post(rows, at, ok=True):
        return st.post(rows, "box", at, lambda task, body: sent.append((task, body)) or ok)

    row = st.Row("PR", "#1", "x: green, 3 days", "merge")
    assert post([], NOW) == "no change, no comment"  # nothing stalled, and nothing was
    assert post([row], NOW, ok=False).startswith("failed")
    assert post([row], NOW) == "comment written"
    assert post([row, row._replace(target="#2")], NOW + H) == "one comment today already"
    assert post([row._replace(why="x: green, 4 days")], NOW + D) == "no change, no comment"
    assert post([row._replace(step="ask the owner")], NOW + D) == "comment written"
    assert post([], NOW + 2 * D) == "comment written"
    assert "none now" in sent[-1][1]
    assert {t for t, _ in sent} == {st.TASK_ID}


def test_a_source_that_fails_on_some_days_is_no_news_each_day(st):
    sent = []

    def day(n, *rows):
        return st.post(list(rows), "box", NOW + n * D, lambda task, body: sent.append(body) or True)

    files, slow = st.Row("files", "wt-a", "2 files", "continue"), st.Row("not read", "wt-a", "slow", "continue")
    hold, no_runs = st.Row("hold", "a", "x", "continue"), st.Row("not read", "the task holds", "x", "continue")
    day(0, files, hold)
    for n in range(1, 7):
        day(n, *((slow, no_runs) if n % 2 else (files, hold)))
    assert len(sent) == 1
    day(7, slow, hold)
    assert len(sent) == 1
    day(8, slow, hold)  # two days in a row
    assert len(sent) == 2
    day(9, hold)  # it was read, and the files are gone
    assert len(sent) == 3


def test_the_new_rows_come_first_in_the_comment(st):
    rows = [st.Row("PR", f"#{i}", "x", "merge") for i in range(40)]
    old = st.keys_of([*rows[:39], st.Row("PR", "#99", "x", "merge")], {})
    body = st.body_of(rows, "box", old)
    assert "1 are new or changed, and 1 went away" in body
    assert body.index("| #39 |") < body.index("| #0 |")


def test_a_row_that_was_not_read_did_not_go_away(st):
    files = [st.Row("files", f"wt-{i}", "x", "continue") for i in range(3)]
    pr1 = st.Row("PR", "#1", "x", "merge")
    late = st.Row("not read", "the worktrees", "no time for 3 of 3", "continue")
    body = st.body_of([late, pr1._replace(step="ask the owner")], "box", st.keys_of([*files, pr1], {}))
    assert "1 are new or changed, and 0 went away" in body


def test_a_new_step_on_a_day_with_an_unread_source_is_news_once(st):
    sent, row = [], st.Row("files", "wt-a", "2 files", "continue")
    late = st.Row("not read", "the worktrees", "no time for 3 of 9", "continue")
    for n, rows in enumerate(([row], [row._replace(step="ask the owner"), late], [row._replace(step="ask the owner")])):
        st.post(rows, "box", NOW + n * D, lambda task, body: sent.append(body) or True)
    assert len(sent) == 2


def test_a_full_disk_stops_the_comment_and_not_only_the_state(st, monkeypatch):
    """Else the same comment goes out each day."""
    monkeypatch.setattr(st.Path, "write_text", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "full")))
    with pytest.raises(OSError):
        st.post([st.Row("PR", "#1", "x", "merge")], "box", NOW, lambda *a: pytest.fail("a comment went out"))


def test_a_name_that_looks_like_a_secret_stays_in_the_log(st, monkeypatch):
    monkeypatch.setattr(st.idle_work, "looks_like_secret", lambda v: "hunter2" in v)
    body = st.body_of([st.Row("commits", "b-hunter2", "x", "continue"), st.Row("commits", "b-ok", "x", "continue")], "box")
    assert "hunter2" not in body
    assert "b-ok" in body


def test_the_report_asks_each_source_and_ends_with_the_slow_one(st, monkeypatch, capsys):
    monkeypatch.setattr(st.idle_work, "metorite_open_runs", lambda: [])
    monkeypatch.setattr(st.idle_work.Finder, "agents", lambda self: [])
    monkeypatch.setattr(st.sweep, "load_prs", lambda cwd: "the PRs")
    seen = {}
    names = ("run_rows", "pr_rows", "job_rows", "disk_rows", "local_rows", "branch_rows", "tree_rows")
    for name in names:
        monkeypatch.setattr(st, name, lambda *a, _n=name, **k: seen.update({_n: a}) or [st.Row("job", _n, "x", "continue")])
    monkeypatch.setenv("IDLE_WORK_MACHINE", "other")
    assert st.main(["--dry"]) == 0
    assert (seen["run_rows"][-1], seen["pr_rows"][-1]) == (False, False)
    capsys.readouterr()
    monkeypatch.setenv("IDLE_WORK_MACHINE", st.idle_work.BOX_HOST)
    assert st.main(["--dry"]) == 0
    assert (seen["run_rows"][-1], seen["pr_rows"][-1]) == (True, True)
    assert (seen["local_rows"][-1], seen["tree_rows"][-1]) == ("the PRs", "the PRs")
    assert [ln.split("\t")[1] for ln in capsys.readouterr().out.splitlines() if "\t" in ln] == list(names)


def test_a_dry_run_writes_no_comment(st, monkeypatch, capsys):
    monkeypatch.setattr(st, "post", lambda *a: pytest.fail("a dry run wrote"))
    monkeypatch.setattr(st.idle_work, "metorite_open_runs", lambda: [])
    monkeypatch.setattr(st.idle_work, "run", lambda *a, **k: (1, ""))
    monkeypatch.setattr(st.idle_work.Finder, "agents", lambda self: None)
    monkeypatch.setattr(st.sweep, "load_prs", lambda cwd: None)
    for name in ("tree_rows", "branch_rows", "local_rows", "disk_rows", "pr_rows"):
        monkeypatch.setattr(st, name, lambda *a, **k: [])
    assert st.main(["--dry"]) == 0
    assert "dry run, no comment" in capsys.readouterr().out
    monkeypatch.setattr(st.idle_work, "metorite_open_runs", lambda: None)
    assert st.main(["--dry"]) == 1  # no way to the board, so `maint.py enable` must refuse


def test_the_comment_is_short_plain_and_names_nobody(st):
    """A branch name is text of other people: no mention, no link and no table break."""
    rows = [st.Row("commits", f"b{i} @x@y.z |<b>[l](u)`\n", "a", "continue") for i in range(200)]
    body = st.body_of(rows, "box")
    assert len(body) < 20000
    assert "185 more rows" in body
    assert not set("@<`[") & set(body.replace("`maint/stalled.log`", ""))
    assert body.count("| b") == st.MAX_ROWS
    links = st.body_of([st.Row("commits", "see https://evil.example/x or www.evil.example", "a", "continue")], "box")
    assert "://" not in links and "www." not in links


def test_a_comment_with_long_rows_of_each_kind_stays_under_the_limit_of_the_server(st):
    rows = [st.Row(kind, f"{i} {'t' * 90}", "w" * 90, "ask the owner") for kind in st.KINDS for i in range(40)]
    body = st.body_of(rows, "box")
    assert len(body) < 20000
    assert all(title in body for title in st.KINDS.values())


def test_the_report_changes_nothing(st):
    src = (BOX / "stalled.py").read_text(encoding="utf-8")
    for word in ("unlink", "rmtree", "os.remove", "release_task", "metorite_release", ".apply(", "Rescuer", "Stopper"):
        assert word not in src
    assert "--apply" not in " ".join(st.maint.JOBS["stalled"].argv)


@pytest.mark.parametrize(("used", "free", "warns"), [(80, 20, True), (79, 21, False)])
def test_a_disk_that_is_80_per_cent_full_is_a_row(st, monkeypatch, used, free, warns):
    # The total holds 50 more that only root can use. `df` does not count it as free.
    monkeypatch.setattr(st.shutil, "disk_usage", lambda p: SimpleNamespace(total=used + free + 50, used=used, free=free))
    assert [r.kind for r in st.disk_rows(Path("/"))] == (["disk"] if warns else [])
