"""The landing sweeper: LBB-3a a dry report (task 4043), LBB-3b the acts of `on` (task 4410).

Spec ``project-docs/specs/engineering_practice.md`` section 7b.5. Hermetic: a
fake ``gh`` that answers from JSON files and records every call, a fake freeze
command, temp queue files, and a temp git repo (the "origin" of the sweeper's
clone) so that ancestry and patch-ids are real.

Done-when map:
1. test_off_*                       off, no env, any other value: no gh call
2. test_dry_*                       one line for each open PR, only read calls, no queue write
3. test_rule*, test_skip_*          each rule in order, each ``would`` value, each skip reason
4. test_freeze_*                    exit 75 (and 1) turn every action into WAIT
5. test_different_patch_id_*        a different patch-id gives no HANDOVER or REQUEUE
6. test_units_*                     the timer, the env file with a "-", no secret
LBB-3b (task 4410):
- test_on_makes_exactly_*           `on` makes only the calls of section 7b.5, with a fake gh and hand-over
- test_on_update_budget_*           the fifth update in a run gets no call
- test_on_freeze_*                  a freeze (75 or 1), even one that starts mid-run, gives no act
- test_dry_and_off_make_no_write_*  off and dry make no write call and write no queue line
- test_close_date_*                 a refresh date that does not parse gives no CLOSE
- test_on_close_*                   CLOSE stays report-only in `on` (LBB-3d needs an owner yes)
- test_on_run_time_budget_*         after 600 s of run time, no UPDATE and no HANDOVER call
Review round (task 4410):
- test_back_*                       a BACK at the current head gives LAND, not a hand-over loop
- test_on_ask_*                     ASK is a NOTE FOR metorite-78 in merge-queue.log
- test_conflict_*, test_pending_*   no UPDATE for a conflict or a pending check
- test_on_update_budget_counts_*    only an update call that worked counts
- test_on_handover_*_head_*         a fresh head read pins the hand-over
- test_run_lock_*                   a held run lock ends the run with no call
- test_report_cut_*                 the act result is after the cut of the reason
- test_on_untrusted_*               a tab or a newline in a title cannot break a line
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import pathlib
import shutil
import subprocess
import sys

import pytest

from tests.unit._own_files import entries

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is missing")

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_DIR = _ROOT / "scripts/home_server"

FAKE_GH = r'''
import json, os, sys
d = os.environ["FAKE_GH_DIR"]
a = sys.argv[1:]
with open(os.path.join(d, "calls.txt"), "a", encoding="utf-8") as f:
    f.write(json.dumps(a) + "\n")
if "-X" in a or a[:2] == ["pr", "close"]:
    fail = [x for x in os.environ.get("FAKE_GH_WRITE_FAIL_PRS", "").split(",") if x]
    if any("/pulls/%s/" % x in " ".join(a) for x in fail):
        sys.exit(1)
    sys.exit(int(os.environ.get("FAKE_GH_WRITE_RC", "0")))
if a[:2] == ["pr", "list"]:
    name = "list.json"
elif a[:2] == ["pr", "view"]:
    name = "view-%s.json" % a[2]
elif a[:2] == ["pr", "checks"]:
    name = "checks-%s.json" % a[2]
elif a[:1] == ["api"]:
    name = "required.json"
else:
    sys.exit(2)
p = os.path.join(d, name)
if not os.path.exists(p):
    sys.exit(1)
sys.stdout.write(open(p, encoding="utf-8").read())
'''

FAKE_HANDOVER = r'''
import json, os, sys
with open(os.environ["FAKE_HANDOVER_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "lane": os.environ.get("HAND_OVER_LANE"),
                        "run": os.environ.get("METORITE_RUN_ID")}) + "\n")
sys.exit(int(os.environ.get("FAKE_HANDOVER_RC", "0")))
'''

REQUIRED = ["lint", "test"]


def _load():
    spec = importlib.util.spec_from_file_location("landing_sweeper", _DIR / "landing_sweeper.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["landing_sweeper"] = mod
    spec.loader.exec_module(mod)
    return mod


def _iso(hours_ago: float) -> str:
    t = dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours_ago)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class World:
    """An origin repo, a fake gh, a lanes folder, and one place to run the sweeper."""

    def __init__(self, tmp: pathlib.Path):
        self.tmp = tmp
        self.origin = tmp / "origin"
        self.lanes = tmp / "lanes"
        self.gh_dir = tmp / "ghdata"
        self.lanes.mkdir()
        self.gh_dir.mkdir()
        (tmp / "fake_gh.py").write_text(FAKE_GH, encoding="utf-8")
        (tmp / "fake_handover.py").write_text(FAKE_HANDOVER, encoding="utf-8")
        self.origin.mkdir()
        self.g("init", "-q", "-b", "main")
        self.base = self.commit("a.txt", "base\n")
        self.main = self.commit("m.txt", "main moved\n", parent=self.base, branch_main=True)
        self.prs: list[dict] = []
        self.write("required.json", {"contexts": REQUIRED, "checks": []})
        self.freeze_rc = 0
        self.freeze = tmp / "freeze.py"

    # -- git --
    def g(self, *args: str) -> str:
        p = subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "commit.gpgsign=false", *args],
            cwd=self.origin, capture_output=True, text=True, encoding="utf-8", check=True,
        )
        return p.stdout.strip()

    def commit(self, name: str, text: str, parent: str | None = None, branch_main: bool = False, msg: str = "c") -> str:
        if parent:
            self.g("checkout", "-q", "--detach", parent)
        (self.origin / name).write_text(text, encoding="utf-8")
        self.g("add", name)
        self.g("commit", "-q", "-m", msg)
        sha = self.g("rev-parse", "HEAD")
        if branch_main:
            self.g("update-ref", "refs/heads/main", sha)
            self.g("checkout", "-q", "--detach", sha)
        return sha

    def pull_ref(self, n: int, sha: str) -> None:
        self.g("update-ref", f"refs/pull/{n}/head", sha)

    # -- gh data --
    def write(self, name: str, data) -> None:
        (self.gh_dir / name).write_text(json.dumps(data), encoding="utf-8")

    def add_pr(self, n: int, sha: str, *, checks="green", commit_age=30, created_age=100, ref=True, **over) -> dict:
        pr = {
            "number": n, "author": {"login": "lane"}, "headRefName": f"feat-{n}", "headRefOid": sha,
            "baseRefName": "main", "isDraft": False, "isCrossRepository": False,
            "mergeable": "MERGEABLE", "title": f"PR {n}", "body": "", "createdAt": _iso(created_age),
        }
        pr.update(over)
        self.prs.append(pr)
        self.write("list.json", self.prs)
        self.write(f"view-{n}.json", {"headRefOid": sha,
                                      "commits": [{"committedDate": _iso(commit_age + 5)}, {"committedDate": _iso(commit_age)}]})
        rows = {
            "green": [{"name": r, "bucket": "pass"} for r in REQUIRED],
            "red": [{"name": "lint", "bucket": "fail"}, {"name": "test", "bucket": "pass"}],
            "none": [],
            "pending": [{"name": r, "bucket": "pending"} for r in REQUIRED],
        }[checks] if isinstance(checks, str) else checks
        self.write(f"checks-{n}.json", rows)
        if ref:
            self.pull_ref(n, sha)
        return pr

    def queue(self, name: str, lines: list[str]) -> None:
        (self.lanes / name).write_text("\n".join(lines) + "\n", encoding="utf-8")

    # -- run --
    def env(self, mode="dry") -> dict:
        self.freeze.write_text(f"import sys; sys.exit({self.freeze_rc})\n", encoding="utf-8")
        return {
            "LANDING_SWEEPER_MODE": mode,
            "LANDING_SWEEPER_GH": f"{pathlib.Path(sys.executable).as_posix()} {(self.tmp / 'fake_gh.py').as_posix()}",
            "LANDING_SWEEPER_FREEZE_CMD": f"{pathlib.Path(sys.executable).as_posix()} {self.freeze.as_posix()}",
            "LANDING_SWEEPER_LANES": str(self.lanes),
            "LANDING_SWEEPER_SRC": str(self.tmp / "clone"),
            "LANDING_SWEEPER_REPO_URL": str(self.origin),
            "LANDING_SWEEPER_UNKNOWN_WAIT_S": "0",
            "LANDING_SWEEPER_HANDOVER_CMD": f"{pathlib.Path(sys.executable).as_posix()} {(self.tmp / 'fake_handover.py').as_posix()}",
            "FAKE_HANDOVER_LOG": str(self.tmp / "handover.log"),
            "FAKE_GH_DIR": str(self.gh_dir),
        }

    def sweep(self, mode="dry") -> int:
        import os
        env = self.env(mode)
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            return _load().main(env)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def calls(self) -> list[list[str]]:
        p = self.gh_dir / "calls.txt"
        if not p.exists():
            return []
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]

    def report(self) -> dict[int, tuple[str, str, str]]:
        """PR -> (head sha, would, reason)."""
        p = self.lanes / "landing-sweeper.tsv"
        out = {}
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                _t, n, sha, would, reason = line.split("\t")
                out[int(n)] = (sha, would, reason)
        return out

    def verdict(self, n: int) -> tuple[str, str]:
        r = self.report()[n]
        return r[1], r[2]


@pytest.fixture
def w(tmp_path):
    return World(tmp_path)


def _hand_row(n: int, sha: str, tier="STANDARD", lane="lane-a") -> str:
    return "\t".join([str(n), "1", "-", lane, sha, tier, "note"])


def _verified_world(w: World, n=10, body_extra="", title="PR (STANDARD slice)"):
    """A green PR whose head holds main and has the verified own diff. Returns (vsha, head)."""
    x = w.commit("f.txt", "feature\n", parent=w.base, msg="feature")
    head = w.g("merge", "--no-ff", "-q", "-m", "merge main", w.main) if False else None
    w.g("checkout", "-q", "--detach", x)
    w.g("merge", "--no-ff", "-q", "-m", "merge main", w.main)
    head = w.g("rev-parse", "HEAD")
    w.add_pr(n, head, title=title, body=f"VERIFY: PASS {x[:10]}\n{body_extra}")
    return x, head


# ── 1. off ──────────────────────────────────────────────────────────────────


def test_off_mode_makes_no_gh_call(w):
    w.add_pr(1, w.main)
    assert w.sweep("off") == 0
    assert w.calls() == []
    assert w.report() == {}


def test_off_unset_mode_and_missing_env_make_no_gh_call(w, capsys):
    w.add_pr(1, w.main)
    mod = _load()
    env = w.env()
    del env["LANDING_SWEEPER_MODE"]
    assert mod.main(env) == 0
    assert w.calls() == []


def test_off_any_other_value_logs_one_line_and_makes_no_gh_call(w, capsys):
    w.add_pr(1, w.main)
    for val in ("ON", "dry-run", "1", "true"):
        assert w.sweep(val) == 0
    assert w.calls() == []
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 4 and all("read as off" in x for x in out)


# ── 2. dry ──────────────────────────────────────────────────────────────────


def test_dry_one_line_for_each_open_pr_and_read_calls_only(w):
    w.add_pr(1, w.main, author={"login": "ishaanpilar"})
    w.add_pr(2, w.main, isDraft=True)
    w.add_pr(3, w.main)
    q = ["#hdr", _hand_row(3, w.main)]
    w.queue("merge-bot-queue.tsv", q)
    w.queue("merge-bot.log", ["DONE 3 x"])
    w.queue("merge-queue.tsv", ["REQUEUE\t9\t1\tbox\tn"])
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in entries(w.lanes)}
    assert w.sweep() == 0
    rep = w.report()
    assert sorted(rep) == [1, 2, 3]
    assert rep[1][0] == w.main
    for argv in w.calls():
        assert argv[0] in ("pr", "api")
        assert argv[:2] in (["pr", "list"], ["pr", "view"], ["pr", "checks"]) or argv[0] == "api"
        assert "-X" not in argv and "--method" not in argv
        assert not set(argv) & {"merge", "edit", "comment", "ready", "close"}
    own = ("landing-sweeper.tsv", "landing-sweeper.lock")  # the report and the empty run lock
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in entries(w.lanes) if p.name not in own}
    assert {k: v for k, v in before.items()} == after
    # one run, one line per PR, appended (a second run appends again)
    w.sweep()
    assert len((w.lanes / "landing-sweeper.tsv").read_text(encoding="utf-8").splitlines()) == 6


def test_dry_report_line_shape(w):
    w.add_pr(1, w.main, isDraft=True)
    w.sweep()
    t, n, sha, would, reason = (w.lanes / "landing-sweeper.tsv").read_text(encoding="utf-8").rstrip("\n").split("\t")
    assert t.endswith("Z") and n == "1" and sha == w.main and would == "SKIP" and reason == "draft"


def test_dry_unparseable_list_ends_run_with_exit_0_and_no_report(w):
    (w.gh_dir / "list.json").write_text("not json", encoding="utf-8")
    assert w.sweep() == 0
    assert w.report() == {}


def test_dry_gh_list_failure_ends_run_with_exit_0(w):
    assert w.sweep() == 0
    assert w.report() == {}


# ── 3. rule 1: SKIP ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "over,reason",
    [
        ({"author": {"login": "ishaanpilar"}}, "author ishaanpilar"),
        ({"headRefName": "ishaan-foo"}, "not for the sweeper"),
        ({"headRefName": "auto-revert/x"}, "not for the sweeper"),
        ({"headRefName": "release/2026"}, "not for the sweeper"),
        ({"headRefName": "green/x"}, "not for the sweeper"),
        ({"isDraft": True}, "draft"),
        ({"baseRefName": "dev"}, "is not main"),
        ({"isCrossRepository": True}, "fork"),
        ({"mergeable": "UNKNOWN"}, "mergeable is UNKNOWN"),
    ],
)
def test_skip_name_rules(w, over, reason):
    w.add_pr(1, w.main, **over)
    w.sweep()
    would, why = w.verdict(1)
    assert would == "SKIP" and reason in why


def _view_with(w: World, n: int, **fields) -> None:
    """Add *fields* to the view file of PR *n*, beside its commits."""
    p = w.gh_dir / f"view-{n}.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    data.update(fields)
    p.write_text(json.dumps(data), encoding="utf-8")


def _mergeable_reads(w: World, n: int) -> list[list[str]]:
    return [c for c in w.calls() if c[:3] == ["pr", "view", str(n)] and c[-1] == "mergeable"]


def test_lazy_unknown_reads_the_view_and_gets_a_rule_verdict(w):
    """LBB-3a2 (task 4408): a list UNKNOWN, then a view MERGEABLE, gives a verdict of rules 2 to 7."""
    w.add_pr(1, w.main, mergeable="UNKNOWN")
    _view_with(w, 1, mergeable="MERGEABLE")
    w.sweep()
    would, why = w.verdict(1)
    assert "UNKNOWN" not in why
    assert would != "SKIP" or why == "nothing to do"
    assert len(_mergeable_reads(w, 1)) == 1


def test_two_unknown_views_give_the_skip(w):
    w.add_pr(1, w.main, mergeable="UNKNOWN")
    _view_with(w, 1, mergeable="UNKNOWN")
    w.sweep()
    assert w.verdict(1) == ("SKIP", "mergeable is UNKNOWN")
    assert len(_mergeable_reads(w, 1)) == 2


def test_a_known_list_state_makes_no_extra_read(w):
    w.add_pr(1, w.main)
    w.sweep()
    assert _mergeable_reads(w, 1) == []


def test_the_mergeable_reads_are_reads_only(w):
    w.add_pr(1, w.main, mergeable="UNKNOWN")
    _view_with(w, 1, mergeable="UNKNOWN")
    w.sweep()
    writes = [c for c in w.calls() if c[:2] in (["pr", "merge"], ["pr", "edit"], ["pr", "comment"], ["pr", "close"])
              or (c[:1] == ["api"] and "-X" in c)]
    assert writes == []


def test_skip_head_is_base_of_another_pr(w):
    w.add_pr(1, w.main, headRefName="stack-base")
    w.add_pr(2, w.main, baseRefName="stack-base")
    w.sweep()
    assert w.verdict(1) == ("SKIP", "head is the base of another open PR")


def test_skip_last_commit_under_24_hours(w):
    w.add_pr(1, w.main, commit_age=23)
    w.sweep()
    assert w.verdict(1) == ("SKIP", "last commit is less than 24 hours old")


def test_skip_error_commits(w):
    w.add_pr(1, w.main)
    (w.gh_dir / "view-1.json").unlink()
    w.sweep()
    assert w.verdict(1) == ("SKIP", "error commits")


def test_skip_error_required(w):
    w.add_pr(1, w.main)
    (w.gh_dir / "required.json").unlink()
    w.sweep()
    assert w.verdict(1) == ("SKIP", "error required")


def test_unparseable_required_ends_run_with_no_report(w):
    w.add_pr(1, w.main)
    (w.gh_dir / "required.json").write_text("nope", encoding="utf-8")
    assert w.sweep() == 0
    assert w.report() == {}


def test_skip_error_checks(w):
    w.add_pr(1, w.main)
    (w.gh_dir / "checks-1.json").unlink()
    w.sweep()
    assert w.verdict(1) == ("SKIP", "error checks")


def test_skip_error_fetch(w):
    w.add_pr(1, w.main, ref=False)
    w.sweep()
    assert w.verdict(1) == ("SKIP", "error fetch")


def test_skip_error_verify_sha(w):
    _x, _head = _verified_world(w)
    w.prs[0]["body"] = "VERIFY: PASS deadbeef"
    w.write("list.json", w.prs)
    w.sweep()
    assert w.verdict(10) == ("SKIP", "error verify sha")


def test_skip_error_verify_sha_when_sha_is_in_neither_main_nor_head(w):
    _x, _head = _verified_world(w)
    stray = w.commit("z.txt", "stray\n", parent=w.base, msg="stray")  # in origin, but on no fetched ref
    w.prs[0]["body"] = f"VERIFY: PASS {stray}"
    w.write("list.json", w.prs)
    w.sweep()
    assert w.verdict(10) == ("SKIP", "error verify sha")


def test_rule7_skip_nothing_to_do(w):
    # green, holds main, no VERIFY line, but only 40 hours old: not rule 6
    w.add_pr(1, w.main, created_age=40)
    w.sweep()
    assert w.verdict(1) == ("SKIP", "nothing to do")


# ── 3. rule 2: WAIT ─────────────────────────────────────────────────────────


def test_rule2_wait_handovers_outnumber_results(w):
    w.add_pr(1, w.main)
    w.queue("merge-bot-queue.tsv", ["#hdr", _hand_row(1, "a" * 40), _hand_row(1, "b" * 40)])
    w.queue("merge-bot.log", ["BACK 1 first"])
    w.sweep()
    would, why = w.verdict(1)
    assert would == "WAIT" and "2 hand-over" in why


def test_rule2_a_done_line_ends_the_hold(w):
    w.add_pr(1, w.main)
    w.queue("merge-bot-queue.tsv", [_hand_row(1, "a" * 40), _hand_row(1, "b" * 40)])
    w.queue("merge-bot.log", ["DONE 1 merged"])
    w.sweep()
    assert w.verdict(1)[0] != "WAIT"


def test_rule2_invalid_queue_rows_do_not_count(w):
    w.add_pr(1, w.main)
    w.queue("merge-bot-queue.tsv", ["1\tshort\trow", _hand_row(1, "xyz"), _hand_row(1, "a" * 40, tier="NONE")])
    w.sweep()
    assert w.verdict(1)[0] != "WAIT"


def test_rule2_wait_on_requeue_line(w):
    w.add_pr(2487, w.main)
    w.queue("merge-queue.tsv", ["REQUEUE\t2487\t3590\tbox-loop\tCI red cause found: x"])
    w.sweep()
    assert w.verdict(2487) == ("WAIT", "REQUEUE line in merge-queue.tsv")


def test_rule2_requeue_line_of_another_pr_does_not_hold(w):
    w.add_pr(2, w.main)
    w.queue("merge-queue.tsv", ["REQUEUE\t24\t1\tbox\tn"])
    w.sweep()
    assert w.verdict(2)[0] != "WAIT"


# ── 3. rule 3: LAND ─────────────────────────────────────────────────────────


def test_rule3_land_on_conflict_when_older_than_48h(w):
    w.add_pr(1, w.main, mergeable="CONFLICTING")
    w.sweep()
    would, why = w.verdict(1)
    assert would == "LAND" and "conflict" in why


def test_rule3_land_on_red_check_names_it(w):
    w.add_pr(1, w.main, checks="red")
    w.sweep()
    would, why = w.verdict(1)
    assert would == "LAND" and "lint" in why and "test" not in why.replace("older", "")


def test_rule3_conflict_under_48h_does_not_land(w):
    w.add_pr(1, w.main, mergeable="CONFLICTING", created_age=47)
    w.sweep()
    assert w.verdict(1)[0] != "LAND"


def test_rule3_wins_over_rule_4(w):
    # red, behind main, older than 48h: LAND, not UPDATE
    w.add_pr(1, w.base, checks="red")
    w.sweep()
    assert w.verdict(1)[0] == "LAND"


# ── 3. rule 4: UPDATE ───────────────────────────────────────────────────────


def test_rule4_update_when_behind_and_no_check_green(w):
    w.add_pr(1, w.base, checks=[{"name": r, "bucket": "fail"} for r in REQUIRED], created_age=40)
    w.sweep()
    assert w.verdict(1)[0] == "UPDATE"


def test_rule4_update_with_no_check_rows_at_all(w):
    w.add_pr(1, w.base, checks="none")
    w.sweep()
    assert w.verdict(1)[0] == "UPDATE"


def test_rule4_green_but_behind_is_not_updated(w):
    w.add_pr(1, w.base, checks="green", created_age=40)
    w.sweep()
    assert w.verdict(1)[0] != "UPDATE"


def test_rule4_ahead_of_main_with_pending_checks_is_not_updated(w):
    w.add_pr(1, w.main, checks="pending")
    w.sweep()
    assert w.verdict(1)[0] != "UPDATE"


# ── 3. rule 5: HANDOVER and REQUEUE ─────────────────────────────────────────


def test_rule5_handover_with_an_earlier_handover_at_the_same_patch_id(w):
    x, _head = _verified_world(w)
    w.queue("merge-bot-queue.tsv", ["#hdr", _hand_row(10, x)])
    w.queue("merge-bot.log", ["BACK 10 sent back"])
    w.sweep()
    would, why = w.verdict(10)
    assert would == "HANDOVER" and "lane-a" in why


def test_rule5_requeue_when_no_earlier_handover(w):
    _verified_world(w)
    w.sweep()
    would, why = w.verdict(10)
    assert would == "REQUEUE" and "no earlier hand-over" in why


def test_rule5_requeue_when_the_earlier_handover_has_another_patch_id(w):
    _x, _head = _verified_world(w)
    other = w.commit("o.txt", "other\n", parent=w.base, msg="other")
    w.g("update-ref", "refs/pull/99/head", other)  # makes it fetchable only if the PR 99 is listed
    w.add_pr(99, other, headRefName="other-pr")
    w.queue("merge-bot-queue.tsv", [_hand_row(10, other)])
    w.queue("merge-bot.log", ["BACK 10 sent back"])
    w.sweep()
    assert w.verdict(10)[0] == "REQUEUE"


def test_rule5_high_tier_is_always_requeue(w):
    x, _head = _verified_world(w, title="PR (HIGH slice)")
    w.queue("merge-bot-queue.tsv", [_hand_row(10, x)])
    w.queue("merge-bot.log", ["BACK 10 x"])
    w.sweep()
    would, why = w.verdict(10)
    assert would == "REQUEUE" and "tier HIGH" in why


def test_rule5_no_tier_named_means_high(w):
    x, _head = _verified_world(w, title="PR with no tier")
    w.queue("merge-bot-queue.tsv", [_hand_row(10, x)])
    w.queue("merge-bot.log", ["BACK 10 x"])
    w.sweep()
    assert w.verdict(10) == ("REQUEUE", f"verified at {x[:10]}, tier HIGH")


def test_rule5_tier_line_in_body_beats_the_title(w):
    x, _head = _verified_world(w, title="PR (HIGH x)", body_extra="Tier: LOW\n")
    w.queue("merge-bot-queue.tsv", [_hand_row(10, x)])
    w.queue("merge-bot.log", ["BACK 10 x"])
    w.sweep()
    assert w.verdict(10)[0] == "HANDOVER"


def test_rule5_the_last_verify_line_wins(w):
    x, _head = _verified_world(w)
    w.prs[0]["body"] = f"VERIFY: PASS deadbeef\nVERIFY: PASS {x}\n"
    w.write("list.json", w.prs)
    w.sweep()
    assert w.verdict(10)[0] == "REQUEUE"


def test_newest_check_row_wins_over_an_older_red_one(w):
    _x, _head = _verified_world(w)
    rows = [
        {"name": "lint", "bucket": "fail", "startedAt": _iso(5)},
        {"name": "lint", "bucket": "pass", "startedAt": _iso(1)},
        {"name": "test", "bucket": "pass", "startedAt": _iso(1)},
    ]
    w.write("checks-10.json", rows)
    w.sweep()
    assert w.verdict(10)[0] == "REQUEUE"


def test_a_required_check_with_no_row_is_not_green(w):
    _x, _head = _verified_world(w)
    w.write("checks-10.json", [{"name": "lint", "bucket": "pass"}])
    w.sweep()
    assert w.verdict(10)[0] != "REQUEUE"


# ── 5. a different patch-id ─────────────────────────────────────────────────


def test_different_patch_id_gives_no_handover_or_requeue(w):
    x, head = _verified_world(w)
    # the head gets one more commit after the verified one
    w.g("checkout", "-q", "--detach", head)
    newer = w.commit("extra.txt", "more\n", parent=head, msg="after verify")
    w.prs[0]["headRefOid"] = newer
    w.write("list.json", w.prs)
    w.pull_ref(10, newer)
    w.queue("merge-bot-queue.tsv", [_hand_row(10, x)])
    w.queue("merge-bot.log", ["BACK 10 x"])
    w.sweep()
    would, _ = w.verdict(10)
    assert would not in ("HANDOVER", "REQUEUE")
    assert would == "SKIP"


# ── 3. rule 6 ───────────────────────────────────────────────────────────────


def test_rule6_land_no_verify_sha_when_green_and_old(w):
    w.add_pr(1, w.main, created_age=100)
    w.sweep()
    assert w.verdict(1) == ("LAND", "no verify sha")


def test_rule6_not_when_a_verify_line_exists(w):
    _x, _head = _verified_world(w)
    w.sweep()
    assert w.verdict(10)[1] != "no verify sha"


# ── 4. the freeze ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("rc", [75, 1])
def test_freeze_turns_every_action_into_wait(w, rc):
    w.freeze_rc = rc
    _x, _head = _verified_world(w, n=10)
    w.add_pr(11, w.main, mergeable="CONFLICTING")      # would LAND
    w.add_pr(12, w.base, checks="none")                # would UPDATE
    w.add_pr(13, w.main, created_age=100)              # would LAND (no verify sha)
    w.sweep()
    rep = w.report()
    for n in (10, 11, 12, 13):
        assert rep[n][1] == "WAIT", n
        assert "release freeze" in rep[n][2]
    assert "would REQUEUE" in rep[10][2] and "would LAND" in rep[11][2] and "would UPDATE" in rep[12][2]


def test_freeze_does_not_turn_a_skip_into_a_wait(w):
    w.freeze_rc = 75
    w.add_pr(1, w.main, isDraft=True)
    w.sweep()
    assert w.verdict(1)[0] == "SKIP"


def test_no_freeze_leaves_the_actions(w):
    w.freeze_rc = 0
    w.add_pr(11, w.main, mergeable="CONFLICTING")
    w.sweep()
    assert w.verdict(11)[0] == "LAND"


# ── mirrors of merge_bot.sh ─────────────────────────────────────────────────


def test_protected_head_regex_mirrors_merge_bot():
    src = (_ROOT / "scripts/home_server/merge_bot.sh").read_text(encoding="utf-8")
    assert "PROTECTED_HEAD_RE='^(main|master|release|release/.*|green/.*|HEAD)$'" in src
    assert _load().PROTECTED_HEAD_RE.pattern == "^(main|master|release|release/.*|green/.*|HEAD)$"


def test_check_rule_mirrors_merge_bot_py_checks():
    src = (_ROOT / "scripts/home_server/merge_bot.sh").read_text(encoding="utf-8")
    assert 'if not start and r.get("bucket") == "pending":' in src and 'return "9999"' in src
    m = _load()
    best = m.newest_check_rows([
        {"name": "a", "bucket": "fail", "startedAt": "2026-01-01T00:00:00Z"},
        {"name": "a", "bucket": "pending"},
    ])
    assert best["a"]["bucket"] == "pending"


@pytest.mark.parametrize("answer", [
    {"contexts": ["Lint", "Unit tests (shard 1)"]},
    {"checks": [{"context": "Lint"}, {"context": ""}, {"app_id": 1}]},
    {"contexts": ["Lint", "Lint", ""], "checks": [{"context": "Lint"}, {"context": "Secret scan"}]},
    {},
])
def test_required_names_mirrors_merge_bot_py_required(answer):
    # The verifier of PR 2907 found this mirror unpinned (task 4043, P3). Run
    # the bot's own PY_REQUIRED program and compare its answer, not its text.
    import json
    import re
    import subprocess

    src = (_ROOT / "scripts/home_server/merge_bot.sh").read_text(encoding="utf-8")
    found = re.search(r"^PY_REQUIRED='\r?\n(.*?)^'\r?$", src, re.S | re.M)
    assert found, "merge_bot.sh no longer defines PY_REQUIRED='...'"
    out = subprocess.run(
        [sys.executable, "-c", found.group(1)], input=json.dumps(answer).encode("utf-8"),
        capture_output=True, check=True, timeout=30,
    ).stdout.decode("utf-8")
    assert out.splitlines() == _load().required_names(answer)


# ── 6. the units ────────────────────────────────────────────────────────────


def test_units_timer_runs_every_two_hours():
    timer = (_ROOT / "scripts/home_server/metorite-landing-sweeper.timer").read_text(encoding="utf-8")
    assert "OnUnitActiveSec=2h" in timer
    assert "WantedBy=timers.target" in timer


def test_units_service_reads_env_file_with_a_dash_and_holds_no_secret():
    svc = (_ROOT / "scripts/home_server/metorite-landing-sweeper.service").read_text(encoding="utf-8")
    assert "EnvironmentFile=-%h/.config/metorite/landing-sweeper.env" in svc
    assert "Type=oneshot" in svc
    assert "ExecStart=/usr/bin/python3 %h/.local/lib/metorite/landing_sweeper.py" in svc
    assert "TimeoutStartSec=900" in svc
    for bad in ("mbt_", "TOKEN=", "SECRET", "PASSWORD", "GH_TOKEN", "ghp_"):
        assert bad not in svc
    assert "LANDING_SWEEPER_MODE" not in [ln.split("=")[0] for ln in svc.splitlines() if not ln.startswith("#")]


def test_script_has_no_merge_push_or_edit():
    """LBB-3b: the writes are the acts of `on`, all in Sweeper.act. Never a merge, a push or an edit."""
    src = (_DIR / "landing_sweeper.py").read_text(encoding="utf-8")
    code = "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("#"))
    for bad in ('"merge"', '"edit"', '"ready"', '"push"', '"--force"', '"--admin"', '"--auto"'):
        assert bad not in code
    act = code.split("    def act(self")[1].split("\n    def ")[0]
    rest = code.replace(act, "")
    for write in ('"-X"', "self.handover_cmd,", '"merge-queue.tsv", row', '"merge-queue.log", note'):
        assert write in act and write not in rest, write
    assert '"close"' not in code


# ── LBB-3c (task 4409): ASK and CLOSE ───────────────────────────────────────

TASK_ID = "6dde6b6c-0000-4000-8000-000000000001"
TASK_LINE = f"Task: https://app.metorite.com/projects?task={TASK_ID}\n"


def _ready(w, n, sha=None, **over):
    """A PR that rules 1 to 6 leave to rule 7."""
    sha = sha or w.main
    over.setdefault("created_age", 40)
    w.add_pr(n, sha, **over)


def _questions(w, data):
    p = w.tmp / "questions.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return str(p)


def _sweep_q(w, data=None, extra=None):
    add = dict(extra or {})
    if data is not None:
        add["LANDING_SWEEPER_QUESTIONS"] = _questions(w, data)
    base = w.env
    w.env = lambda mode="dry": {**base(mode), **add}
    return w.sweep()


def test_ask_owner_wait_with_no_open_question(w):
    _ready(w, 1, body="Owner preview first.\n" + TASK_LINE)
    _sweep_q(w, {TASK_ID: False})
    would, why = w.verdict(1)
    assert would == "ASK" and TASK_ID in why


def test_ask_not_given_when_task_has_open_question(w):
    _ready(w, 1, body="the OWNER MUST APPROVE\n" + TASK_LINE)
    _sweep_q(w, {TASK_ID: True})
    assert w.verdict(1) == ("SKIP", "nothing to do")


def test_ask_no_task_line_still_asks(w):
    _ready(w, 1, body="Hold the merge until the owner says so.\n")
    _sweep_q(w, {})
    assert w.verdict(1) == ("ASK", "owner wait, no Task line")


def test_ask_question_unknown_is_skip(w):
    _ready(w, 1, body="owner answers\n" + TASK_LINE)
    _sweep_q(w, None, {"LANDING_SWEEPER_MCP_DISABLE": "1"})
    assert w.verdict(1) == ("SKIP", "owner wait, question unknown")


def test_ask_body_without_owner_line_gives_no_ask(w):
    _ready(w, 1, body="Plain body.\n" + TASK_LINE)
    _sweep_q(w, {TASK_ID: False})
    assert w.verdict(1) == ("SKIP", "nothing to do")


def test_ask_keeps_the_verdict_of_rules_2_to_6(w):
    _ready(w, 1, body="Owner preview first\n" + TASK_LINE, created_age=100, checks="red")
    _sweep_q(w, {TASK_ID: False})
    assert w.verdict(1)[0] == "LAND"


def test_close_older_refresh_with_newer_twin(w):
    _ready(w, 1, headRefName="durations-refresh-2026-11-20")
    _ready(w, 2, headRefName="durations-refresh-2026-11-27")
    w.sweep()
    assert w.verdict(1) == ("CLOSE", "replaced by PR 2")
    assert w.verdict(2) == ("SKIP", "nothing to do")


def test_close_refresh_without_newer_twin_gives_no_close(w):
    _ready(w, 1, headRefName="durations-refresh-2026-11-27")
    _ready(w, 2, headRefName="durations-refresh-2026-11-20")
    _ready(w, 3, headRefName="other-2026-12-01")
    w.sweep()
    assert w.verdict(1) == ("SKIP", "nothing to do")
    assert w.verdict(3) == ("SKIP", "nothing to do")


def test_ask_close_dry_makes_no_write(w, monkeypatch):
    calls = []

    class FakeAW:
        @staticmethod
        def token_from_helper():
            return "secret-token"

        @staticmethod
        def open_session(token):
            return "sid"

        @staticmethod
        def _rpc(token, session, rid, name, args):
            calls.append(name)
            return {"name": name}

        @staticmethod
        def _payload(msg):
            return {"task": {}, "agent_runs": [{"open_question": None}], "work_stage": {"waiting_on_person": False}}

    monkeypatch.setitem(sys.modules, "answer_watcher", FakeAW)
    _ready(w, 1, headRefName="durations-refresh-2026-11-20", body="Owner preview first\n" + TASK_LINE)
    _ready(w, 2, headRefName="durations-refresh-2026-11-27")
    w.sweep()
    assert w.verdict(1)[0] == "ASK"
    assert calls == ["get_task"]
    for c in w.calls():
        assert c[:2] in (["pr", "list"], ["pr", "view"], ["pr", "checks"]) or c[:1] == ["api"]
        assert "close" not in c and "comment" not in c
    assert not (w.lanes / "merge-queue.tsv").exists()


# ── LBB-3b (task 4410): the acts of `on` ────────────────────────────────────


def _writes(w: World) -> list[list[str]]:
    """The gh calls that write: anything other than list, view, checks and the required read."""
    return [c for c in w.calls()
            if not (c[:2] in (["pr", "list"], ["pr", "view"], ["pr", "checks"])
                    or (c[:1] == ["api"] and "-X" not in c))]


def _handovers(w: World) -> list[dict]:
    p = w.tmp / "handover.log"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def _lane_file(w: World, name: str) -> list[str]:
    p = w.lanes / name
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def _full_world(w: World) -> dict[str, int]:
    """One PR for each act. Returns the PR number of each verdict."""
    x10, _ = _verified_world(w, n=10, title="PR (STANDARD slice) task 4410")
    w.queue("merge-bot-queue.tsv", ["#hdr", _hand_row(10, x10)])
    w.queue("merge-bot.log", ["BACK 10 sent back"])
    x11 = w.commit("h.txt", "high\n", parent=w.base, msg="high")
    w.g("checkout", "-q", "--detach", x11)
    w.g("merge", "--no-ff", "-q", "-m", "merge main", w.main)
    w.add_pr(11, w.g("rev-parse", "HEAD"), title="PR (HIGH) task 4410", body=f"VERIFY: PASS {x11[:10]}\n")
    w.add_pr(12, w.base, checks="none")                                     # UPDATE
    w.add_pr(13, w.main, mergeable="CONFLICTING", title="old PR")           # LAND
    _ready(w, 14, body="Owner preview first\n" + TASK_LINE)                 # ASK
    _ready(w, 15, headRefName="durations-refresh-2026-11-20")               # CLOSE
    _ready(w, 16, headRefName="durations-refresh-2026-11-27")               # SKIP
    return {"HANDOVER": 10, "REQUEUE": 11, "UPDATE": 12, "LAND": 13, "ASK": 14, "CLOSE": 15}


def test_on_makes_exactly_the_calls_of_the_spec(w):
    kinds = _full_world(w)
    base = w.env
    w.env = lambda mode="dry": {**base(mode), "LANDING_SWEEPER_QUESTIONS": _questions(w, {TASK_ID: False})}
    w.sweep("on")
    rep = w.report()
    for kind, n in kinds.items():
        assert rep[n][1] == kind, (n, rep[n])
        if kind == "CLOSE":
            assert rep[n][2].endswith("(not done: report only, LBB-3d)"), rep[n]
        else:
            assert "(done:" in rep[n][2], (n, rep[n])
    head12 = w.base
    assert _writes(w) == [
        ["api", "-X", "PUT", "repos/{owner}/{repo}/pulls/12/update-branch", "-f", f"expected_head_sha={head12}"],
    ]
    [ho] = _handovers(w)
    assert ho["argv"][:3] == ["10", "1", "STANDARD"] and ho["argv"][3].startswith("landing sweeper: verified at")
    assert len(ho["argv"]) == 4 and ho["lane"] == "landing-sweeper" and ho["run"] is None
    tsv = [ln.split("\t") for ln in _lane_file(w, "merge-queue.tsv")]
    assert tsv[0][:4] == ["REQUEUE", "11", "4410", "landing-sweeper"] and len(tsv[0]) == 5
    assert "tier HIGH" in tsv[0][4]
    assert len(tsv) == 1
    land, ask = (n.split("\t") for n in _lane_file(w, "merge-queue.log"))
    assert len(land) == 3 and land[:2] == ["NOTE", "landing-sweeper"]
    assert " UTC: FOR metorite-78: LAND PR 13 (old PR): merge conflict" in land[2]
    assert len(ask) == 3 and ask[:2] == ["NOTE", "landing-sweeper"]
    assert " UTC: FOR metorite-78: ASK PR 14 (PR 14): owner wait, no open question on task " + TASK_ID in ask[2]


def test_on_requeue_line_holds_the_pr_in_the_next_run(w):
    _full_world(w)
    w.sweep("on")
    w.sweep("on")
    lines = (w.lanes / "landing-sweeper.tsv").read_text(encoding="utf-8").splitlines()
    second = {int(x.split("\t")[1]): x.split("\t") for x in lines[len(lines) // 2:]}
    assert second[11][3:] == ["WAIT", "REQUEUE line in merge-queue.tsv"]
    assert len([ln for ln in _lane_file(w, "merge-queue.tsv") if ln.startswith("REQUEUE")]) == 1


def test_on_land_note_goes_out_once_for_a_head(w):
    w.add_pr(13, w.main, mergeable="CONFLICTING")
    w.sweep("on")
    w.sweep("on")
    assert len(_lane_file(w, "merge-queue.log")) == 1
    last = (w.lanes / "landing-sweeper.tsv").read_text(encoding="utf-8").splitlines()[-1]
    assert "not done: a NOTE for this head went out at" in last


def test_on_update_budget_stops_the_fifth_update(w):
    for n in range(21, 27):
        w.add_pr(n, w.base, checks="none")
    w.sweep("on")
    puts = [c for c in _writes(w) if "-X" in c]
    assert len(puts) == 4
    rep = w.report()
    skipped = [n for n in range(21, 27) if "update budget of 4" in rep[n][2]]
    assert len(skipped) == 2 and all(rep[n][1] == "UPDATE" for n in skipped)


@pytest.mark.parametrize("rc", [75, 1])
def test_on_freeze_gives_no_act(w, rc):
    w.freeze_rc = rc
    _full_world(w)
    base = w.env
    w.env = lambda mode="dry": {**base(mode), "LANDING_SWEEPER_QUESTIONS": _questions(w, {TASK_ID: False})}
    w.sweep("on")
    assert _writes(w) == []
    assert _handovers(w) == []
    assert _lane_file(w, "merge-queue.log") == []
    assert [ln for ln in _lane_file(w, "merge-queue.tsv")] == []
    for n, (_sha, would, why) in w.report().items():
        assert "(done:" not in why, (n, would, why)


def test_on_freeze_that_starts_mid_run_gives_no_act(w):
    """classify reads the freeze once, as clear. Each act reads it again, as frozen."""
    _full_world(w)
    count = w.tmp / "freeze-count"
    base = w.env

    def env(mode="dry"):
        e = base(mode)
        w.freeze.write_text(
            "import pathlib, sys\n"
            f"p = pathlib.Path({str(count)!r})\n"
            "n = int(p.read_text()) if p.exists() else 0\n"
            "p.write_text(str(n + 1))\n"
            "sys.exit(0 if n == 0 else 75)\n", encoding="utf-8")
        e["LANDING_SWEEPER_QUESTIONS"] = _questions(w, {TASK_ID: False})
        return e

    w.env = env
    w.sweep("on")
    rep = w.report()
    # PR 10 is first: its classify read says clear, its act read says frozen.
    assert rep[10][1] == "HANDOVER" and "not done: release freeze" in rep[10][2]
    # The fresh read stays for the PRs after it, so they WAIT.
    assert rep[12][1] == "WAIT" and "would UPDATE" in rep[12][2]
    assert all("(done:" not in r[2] for r in rep.values())
    assert _writes(w) == [] and _handovers(w) == []
    assert _lane_file(w, "merge-queue.tsv") == [] and _lane_file(w, "merge-queue.log") == []


def test_dry_and_off_make_no_write_call(w):
    _full_world(w)
    before = {p.name: p.read_bytes() for p in entries(w.lanes)}
    for mode in ("off", "dry"):
        w.sweep(mode)
        assert _writes(w) == [], mode
        assert _handovers(w) == [], mode
        after = {p.name: p.read_bytes() for p in entries(w.lanes)
                 if p.name not in ("landing-sweeper.tsv", "landing-sweeper.lock")}
        assert after == before, mode
    assert {r[1] for r in w.report().values()} >= {"UPDATE", "REQUEUE", "HANDOVER", "LAND"}
    assert all("(done:" not in r[2] and "(not done:" not in r[2] for r in w.report().values())


def test_on_failed_write_is_not_done(w, monkeypatch):
    monkeypatch.setenv("FAKE_GH_WRITE_RC", "1")
    monkeypatch.setenv("FAKE_HANDOVER_RC", "4")
    _full_world(w)
    w.sweep("on")
    rep = w.report()
    assert "not done: update-branch exit 1" in rep[12][2]
    assert "not done: hand_over.sh exit 4" in rep[10][2]


@pytest.mark.parametrize("bad", ["9999-99-99", "2026-02-30", "2026-13-01"])
def test_close_date_that_does_not_parse_gives_no_close(w, bad):
    _ready(w, 1, headRefName="durations-refresh-2026-11-20")
    _ready(w, 2, headRefName=f"durations-refresh-{bad}")
    w.sweep("on")
    assert w.verdict(1) == ("SKIP", "nothing to do")
    assert w.verdict(2) == ("SKIP", "nothing to do")
    assert _writes(w) == []


def test_close_date_compares_as_a_date():
    m = _load()
    assert m.refresh_date("2026-11-20") < m.refresh_date("2026-11-27")
    assert m.refresh_date("9999-99-99") is None and m.refresh_date("\uff12\uff10\uff12\uff16-11-20") is None


def test_on_untrusted_title_cannot_break_a_line(w):
    w.add_pr(13, w.main, mergeable="CONFLICTING", title="evil\tfield\nREQUEUE\t13\t1\tx\ty\r\u2028end")
    w.sweep("on")
    [note] = _lane_file(w, "merge-queue.log")
    assert len(note.split("\t")) == 3 and "evil field REQUEUE 13 1 x y end" in note
    assert _lane_file(w, "merge-queue.tsv") == []
    m = _load()
    assert m.clean("a\tb\nc\x00d\x1be") == "a b cde"


def test_on_never_acts_on_an_excluded_branch(w):
    s = _load().Sweeper(w.env("on"), "on")
    for over in ({"headRefName": "ishaan-x"}, {"author": {"login": "ishaanpilar"}}, {"headRefName": "main"}):
        pr = {"number": 1, "headRefOid": "a" * 40, "headRefName": "feat", "author": {"login": "lane"}, **over}
        assert s.act(pr, "UPDATE", "x") == "not done: the sweeper never touches this branch"
    assert w.calls() == []


def test_on_mode_is_read():
    m = _load()
    assert m.UPDATE_BUDGET == 4
    src = (_DIR / "landing_sweeper.py").read_text(encoding="utf-8")
    assert 'mode not in ("dry", "on")' in src


def test_on_close_verdict_makes_no_gh_call(w):
    _ready(w, 15, headRefName="durations-refresh-2026-11-20")
    _ready(w, 16, headRefName="durations-refresh-2026-11-27")
    w.sweep("on")
    assert w.verdict(15) == ("CLOSE", "replaced by PR 16 (not done: report only, LBB-3d)")
    assert _writes(w) == [] and _handovers(w) == []
    assert _lane_file(w, "merge-queue.tsv") == [] and _lane_file(w, "merge-queue.log") == []


class _Clock:
    """A run clock: the first read starts the run, each later read is *after* seconds on."""

    def __init__(self, after: float):
        self.after, self.reads = after, 0

    def __call__(self) -> float:
        self.reads += 1
        return 0.0 if self.reads == 1 else self.after


def _sweep_with_clock(w: World, clock) -> None:
    import os
    env = w.env("on")
    env["LANDING_SWEEPER_QUESTIONS"] = _questions(w, {TASK_ID: False})
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        assert _load().Sweeper(env, "on", clock=clock).run() == 0
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_on_run_time_budget_stops_update_and_handover(w):
    kinds = _full_world(w)
    _sweep_with_clock(w, _Clock(601))
    rep = w.report()
    for kind in ("UPDATE", "HANDOVER"):
        n = kinds[kind]
        assert rep[n][1] == kind and rep[n][2].endswith("(not done: the run time budget of 600 s is used)"), rep[n]
    assert [c for c in _writes(w) if "-X" in c] == [] and _handovers(w) == []
    # The queue-line acts are cheap, so they still go out.
    assert "(done:" in rep[kinds["REQUEUE"]][2] and "(done:" in rep[kinds["LAND"]][2]


def test_on_run_time_budget_not_used_leaves_the_acts(w):
    kinds = _full_world(w)
    _sweep_with_clock(w, _Clock(599))
    rep = w.report()
    assert "(done:" in rep[kinds["UPDATE"]][2] and "(done:" in rep[kinds["HANDOVER"]][2]


# ── Review round (task 4410) ────────────────────────────────────────────────


def _back_world(w: World, reason: str) -> str:
    """A verified STANDARD PR 10 with a hand-over row at its CURRENT head, and a BACK for it."""
    _x, head = _verified_world(w, n=10, title="PR (STANDARD slice) task 4410")
    w.queue("merge-bot-queue.tsv", ["#hdr", _hand_row(10, head)])
    w.queue("merge-bot.log", [f"BACK 10 {reason}"])
    return head


def test_back_at_the_current_head_gives_land_and_no_handover_over_three_runs(w):
    _back_world(w, "premerge: test_x failed")
    for _ in range(3):
        w.sweep("on")
    assert _handovers(w) == []
    lines = [ln.split("\t") for ln in (w.lanes / "landing-sweeper.tsv").read_text(encoding="utf-8").splitlines()]
    assert [ln[3] for ln in lines] == ["LAND"] * 3
    assert lines[0][4] == "the bot sent this head back: premerge: test_x failed (done: NOTE in merge-queue.log)"
    assert all("not done: a NOTE for this head went out at" in ln[4] for ln in lines[1:])
    assert len(_lane_file(w, "merge-queue.log")) == 1


@pytest.mark.parametrize("reason", ["main moved during premerge", "cancelled twice: run 123"])
def test_back_for_a_transient_reason_hands_over_again(w, reason):
    _back_world(w, reason)
    w.sweep("on")
    assert w.verdict(10)[0] == "HANDOVER"
    assert len(_handovers(w)) == 1


def test_back_at_an_older_head_still_hands_over(w):
    x, _head = _verified_world(w, n=10)
    w.queue("merge-bot-queue.tsv", [_hand_row(10, x)])
    w.queue("merge-bot.log", ["BACK 10 premerge: old failure"])
    w.sweep("on")
    assert w.verdict(10)[0] == "HANDOVER"


def test_on_ask_is_a_note_for_metorite_78_in_the_log(w):
    _ready(w, 14, body="Owner preview first\n" + TASK_LINE, title="t\tx")
    _sweep_q(w, {TASK_ID: False})
    w.sweep("on")
    [note] = _lane_file(w, "merge-queue.log")
    assert note.split("\t")[:2] == ["NOTE", "landing-sweeper"] and len(note.split("\t")) == 3
    assert "FOR metorite-78: ASK PR 14 (t x): owner wait" in note
    assert _lane_file(w, "merge-queue.tsv") == []


def test_conflict_gives_wait_and_leaves_the_budget(w):
    for n in range(31, 35):
        w.add_pr(n, w.base, checks="none", mergeable="CONFLICTING", created_age=40)
    w.add_pr(35, w.base, checks="none")
    w.sweep("on")
    rep = w.report()
    for n in range(31, 35):
        assert rep[n][1:] == ("WAIT", "merge conflict, PR younger than 48 hours")
    assert rep[35][1] == "UPDATE" and "(done: update-branch asked)" in rep[35][2]
    assert [c[3] for c in _writes(w)] == ["repos/{owner}/{repo}/pulls/35/update-branch"]


def test_pending_check_gives_wait_not_update(w):
    w.add_pr(1, w.base, checks="pending", created_age=40)
    w.sweep("on")
    assert w.verdict(1) == ("WAIT", "a required check is pending")
    assert _writes(w) == []


def test_on_update_budget_counts_only_calls_that_worked(w, monkeypatch):
    monkeypatch.setenv("FAKE_GH_WRITE_FAIL_PRS", "21,22")
    for n in range(21, 28):
        w.add_pr(n, w.base, checks="none")
    w.sweep("on")
    rep = w.report()
    assert "not done: update-branch exit 1" in rep[21][2] and "not done: update-branch exit 1" in rep[22][2]
    assert all("(done: update-branch asked)" in rep[n][2] for n in range(23, 27))
    assert "update budget of 4" in rep[27][2]
    assert len([c for c in _writes(w) if "-X" in c]) == 6


def test_on_handover_with_a_moved_head_makes_no_call(w):
    x10, _head = _verified_world(w, n=10)
    w.queue("merge-bot-queue.tsv", [_hand_row(10, x10)])
    w.queue("merge-bot.log", ["BACK 10 x"])
    _view_with(w, 10, headRefOid="f" * 40)
    w.sweep("on")
    would, why = w.verdict(10)
    assert would == "HANDOVER" and why.endswith("(not done: the head moved)")
    assert _handovers(w) == []
    assert ["pr", "view", "10", "--json", "headRefOid,commits"] in w.calls()


def test_on_handover_fresh_read_checks_the_24_hours_again(w, monkeypatch):
    monkeypatch.setenv("FAKE_GH_DIR", str(w.gh_dir))
    w.write("view-7.json", {"headRefOid": "a" * 40, "commits": [{"committedDate": _iso(1)}]})
    s = _load().Sweeper(w.env("on"), "on")
    s.src.mkdir(parents=True, exist_ok=True)
    assert s.head_moved(7, "a" * 40) == "last commit is less than 24 hours old"
    w.write("view-7.json", {"headRefOid": "a" * 40, "commits": [{"committedDate": _iso(30)}]})
    assert s.head_moved(7, "a" * 40) is None
    (w.gh_dir / "view-7.json").unlink()
    assert s.head_moved(7, "a" * 40) == "cannot read the head again"


@pytest.mark.skipif(sys.platform == "win32", reason="the run lock needs fcntl")
def test_run_lock_held_ends_the_run_with_no_call(w, capsys):
    import fcntl

    w.add_pr(12, w.base, checks="none")
    with open(w.lanes / "landing-sweeper.lock", "a", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert w.sweep("on") == 0
    assert w.calls() == [] and w.report() == {}
    assert "another run holds the lock" in capsys.readouterr().out
    assert w.sweep("on") == 0
    assert w.verdict(12)[0] == "UPDATE"


def test_report_cut_keeps_the_act_result(w):
    _back_world(w, "premerge: " + "x" * 900)
    w.sweep("on")
    w.sweep("on")
    lines = (w.lanes / "landing-sweeper.tsv").read_text(encoding="utf-8").splitlines()
    assert lines[0].endswith("(done: NOTE in merge-queue.log)")
    assert "not done: a NOTE for this head went out at" in lines[1]
    assert len(_lane_file(w, "merge-queue.log")) == 1
