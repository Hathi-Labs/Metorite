"""CIV-10: the weekly delivery metrics (scripts/delivery_metrics.py).

A fake gh_json serves canned run and job JSON, so no network is used.
"""

import contextlib
import importlib.util
import json
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "delivery_metrics.py"
COMMAND = ROOT / ".claude" / "commands" / "delivery-review.md"

NOW = datetime(2026, 11, 7, 12, 0, 0, tzinfo=UTC)


def _load():
    spec = importlib.util.spec_from_file_location("delivery_metrics", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["delivery_metrics"] = mod
    spec.loader.exec_module(mod)
    return mod


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _run(rid, minutes, conclusion, sha=None, event="pull_request", status="completed"):
    start = NOW - timedelta(days=1, hours=rid % 5)
    return {
        "id": rid,
        "status": status,
        "conclusion": conclusion,
        "event": event,
        "head_sha": sha or f"sha{rid}",
        "run_started_at": _iso(start),
        "updated_at": _iso(start + timedelta(minutes=minutes)),
        "created_at": _iso(start),
    }


def _job(name, conclusion, wait_s):
    created = NOW - timedelta(days=1)
    return {
        "name": name,
        "conclusion": conclusion,
        "status": "completed",
        "created_at": _iso(created),
        "started_at": _iso(created + timedelta(seconds=wait_s)),
    }


# The suite jobs of deploy.yml, as the jobs API names them (CIV-4d, CIV-30b).
SUITE_JOB_BEFORE = "Unit tests (a signal on a push, a gate on a release)"
SUITE_JOB = SUITE_JOB_BEFORE + " / Unit batch (every shard)"


def _batch_jobs(conclusion, *, name=SUITE_JOB, mark="success"):
    """The jobs of a push run: the unit batch aggregate and `mark-green`."""
    return [_job(name, conclusion, 0), _job("Mark green/main", mark, 0)]


def _jobs_like_the_run(runs):
    """A unit batch with the conclusion of its run, as before CIV-30b."""
    return {r["id"]: _batch_jobs(r["conclusion"]) for r in runs}


class FakeGh:
    """Serves runs for pr-check and deploy, jobs per run, pulls per commit."""

    def __init__(self, pr_runs, jobs, batch_runs=(), commit_pulls=None, open_prs=(), fail=(),
                 dispatch_runs=(), merged_prs=()):
        self.dispatch_runs = list(dispatch_runs)
        self.merged_prs = list(merged_prs)
        self.pr_runs = list(pr_runs)
        self.batch_runs = list(batch_runs)
        self.jobs = jobs
        self.commit_pulls = commit_pulls or {}
        self.open_prs = list(open_prs)
        self.fail = fail
        self.calls = []

    def __call__(self, path, timeout=None):
        self.calls.append(path)
        for needle in self.fail:
            if needle in path:
                raise RuntimeError(f"gh failed for {needle}")
        st = re.search(r"status=(\w+)", path)
        want = st.group(1) if st else None

        def serve(runs):
            if not re.search(r"page=1(?!\d)", path):
                return {"workflow_runs": []}
            return {"workflow_runs": [r for r in runs if want is None or r.get("status") == want]}

        if "workflows/pr-check.yml/runs" in path:
            return serve(self.pr_runs)
        if "workflows/deploy.yml/runs" in path:
            if "event=workflow_dispatch" in path:
                return serve(self.dispatch_runs)
            assert "event=push" in path and "branch=main" in path
            return serve(self.batch_runs)
        if "pulls?state=closed" in path:
            return self.merged_prs if re.search(r"page=1(?!\d)", path) else []
        m = re.search(r"actions/runs/(\d+)/jobs", path)
        if m:
            return {"jobs": self.jobs.get(int(m.group(1)), [])}
        m = re.search(r"commits/(\w+)/pulls", path)
        if m:
            return self.commit_pulls.get(m.group(1), [])
        if "pulls?state=open" in path:
            return self.open_prs if re.search(r"page=1(?!\d)", path) else []
        raise AssertionError(path)


@pytest.fixture
def dm():
    return _load()


def _durations_file(tmp_path, data):
    p = tmp_path / ".test_durations"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def _pr_fixture():
    # durations 10,20,30,40,50 minutes ; two red runs
    runs = [
        _run(1, 10, "success"),
        _run(2, 20, "failure"),
        _run(3, 30, "success"),
        _run(4, 40, "failure"),
        _run(5, 50, "success"),
        _run(6, 5, "cancelled"),
    ]
    jobs = {
        1: [_job("lint", "success", 60)],
        2: [_job("unit-tests", "failure", 120), _job("lint", "success", 0)],
        3: [_job("lint", "success", 180)],
        4: [_job("unit-tests", "failure", 240), _job("e2e", "failure", 0)],
        5: [_job("lint", "success", 300)],
        6: [_job("lint", "cancelled", 0)],
    }
    return runs, jobs


def test_pr_check_median_p90_red_rate_and_top_jobs(dm, tmp_path):
    runs, jobs = _pr_fixture()
    gh = FakeGh(runs, jobs)
    out = dm.collect(gh, days=7, max_runs=200, now=NOW, durations=_durations_file(tmp_path, {}))
    pc = out["pr_check"]
    assert pc["runs"] == 5  # the cancelled run does not count
    assert pc["median_min"] == 30.0
    assert pc["p90_min"] == 50.0  # nearest rank
    assert pc["red_rate"] == 0.4
    assert pc["top_failing_jobs"] == [
        {"name": "unit-tests", "count": 2},
        {"name": "e2e", "count": 1},
    ]


def test_queue_wait(dm, tmp_path):
    runs, jobs = _pr_fixture()
    out = dm.collect(FakeGh(runs, jobs), days=7, max_runs=200, now=NOW,
                     durations=_durations_file(tmp_path, {}))
    qw = out["queue_wait"]
    assert qw["jobs"] == 7  # the cancelled run is skipped
    assert qw["max_min"] == 5.0
    # waits in seconds: 60,120,0,180,240,0,300 -> sorted, the median is 120 s
    assert qw["median_min"] == 2.0
    assert qw["p90_min"] == 5.0


def test_batch_main_and_selection_miss(dm, tmp_path):
    runs, jobs = _pr_fixture()
    pr_runs = [*runs, _run(7, 12, "success", sha="prhead")]
    jobs[7] = [_job("lint", "success", 0)]
    batch = [
        _run(100, 60, "success", sha="m1", event="push"),
        _run(101, 80, "failure", sha="m2", event="push"),
        _run(102, 100, "failure", sha="m3", event="push"),
    ]
    pulls = {"m2": [{"number": 9, "head": {"sha": "prhead"}}], "m3": []}
    jobs.update(_jobs_like_the_run(batch))
    gh = FakeGh(pr_runs, jobs, batch_runs=batch, commit_pulls=pulls)
    out = dm.collect(gh, days=7, max_runs=200, now=NOW, durations=_durations_file(tmp_path, {}))
    bm = out["batch_main"]
    assert bm["runs"] == 3
    assert bm["median_min"] == 80.0
    assert bm["p90_min"] == 100.0
    assert bm["red_rate"] == round(2 / 3, 4)
    assert bm["no_verdict"] == 0
    sm = out["selection_misses"]
    assert sm["batch_red_after_pr_green"] == 1
    assert sm["red_batches"] == 2
    assert sm["matched"] == 1


def test_slowest_tests_sums_per_file(dm, tmp_path):
    data = {}
    for i in range(12):
        data[f"tests/unit/test_f{i}.py::test_a"] = float(i)
        data[f"tests/unit/test_f{i}.py::TestC::test_b"] = 1.0
    path = _durations_file(tmp_path, data)
    runs, jobs = _pr_fixture()
    out = dm.collect(FakeGh(runs, jobs), days=7, max_runs=200, now=NOW, durations=path)
    top = out["slowest_tests"]
    assert len(top) == 10
    assert top[0] == {"file": "tests/unit/test_f11.py", "seconds": 12.0}
    assert top[1]["file"] == "tests/unit/test_f10.py"
    assert top[-1]["file"] == "tests/unit/test_f2.py"


def test_open_prs_older_than_2d(dm, tmp_path):
    prs = [
        {"number": 1, "title": "old", "created_at": _iso(NOW - timedelta(days=5)), "draft": False},
        {"number": 2, "title": "new", "created_at": _iso(NOW - timedelta(hours=5)), "draft": False},
        {"number": 3, "title": "mid", "created_at": _iso(NOW - timedelta(days=2, hours=1)), "draft": False},
    ]
    runs, jobs = _pr_fixture()
    gh = FakeGh(runs, jobs, open_prs=prs)
    out = dm.collect(gh, days=7, max_runs=200, now=NOW, durations=_durations_file(tmp_path, {}))
    got = out["open_prs_older_than_2d"]
    assert [p["number"] for p in got] == [1, 3]
    assert got[0] == {"number": 1, "title": "old", "age_days": 5.0}


def test_built_not_live(dm, tmp_path):
    prs = [
        {"number": 1, "title": "old", "created_at": _iso(NOW - timedelta(days=5)), "draft": False},
        {"number": 2, "title": "fresh", "created_at": _iso(NOW - timedelta(hours=23)), "draft": False},
        {"number": 3, "title": "draft", "created_at": _iso(NOW - timedelta(days=9)), "draft": True},
        {"number": 4, "title": "day", "created_at": _iso(NOW - timedelta(hours=30)), "draft": False},
    ]
    runs, jobs = _pr_fixture()
    gh = FakeGh(runs, jobs, open_prs=prs)
    out = dm.collect(gh, days=7, max_runs=200, now=NOW, durations=_durations_file(tmp_path, {}))
    got = out["built_not_live"]
    assert got["open_prs"] == 3
    assert [p["number"] for p in got["over_24h"]] == [1, 4]
    assert got["over_24h"][0] == {"number": 1, "title": "old", "age_days": 5.0}
    assert got["oldest_days"] == 5.0
    assert [p["number"] for p in out["open_prs_older_than_2d"]] == [3, 1]


def test_built_not_live_with_no_open_pr(dm, tmp_path):
    runs, jobs = _pr_fixture()
    out = dm.collect(FakeGh(runs, jobs), days=7, max_runs=200, now=NOW,
                     durations=_durations_file(tmp_path, {}))
    assert out["built_not_live"] == {"open_prs": 0, "over_24h": [], "oldest_days": 0.0}


def test_failing_gh_call_gives_null_and_error(dm, tmp_path):
    runs, jobs = _pr_fixture()
    gh = FakeGh(runs, jobs, fail=("workflows/deploy.yml", "pulls?state=open"))
    out = dm.collect(gh, days=7, max_runs=200, now=NOW, durations=_durations_file(tmp_path, {}))
    assert out["batch_main"] is None
    assert out["open_prs_older_than_2d"] is None
    assert out["built_not_live"] is None
    assert any("built_not_live" in e for e in out["errors"])
    assert out["selection_misses"] is None
    assert out["pr_check"]["runs"] == 5
    assert any("batch_main" in e for e in out["errors"])
    assert any("open_prs_older_than_2d" in e for e in out["errors"])


def test_failing_runs_call_nulls_dependent_metrics(dm, tmp_path):
    gh = FakeGh([], {}, fail=("workflows/pr-check.yml",))
    out = dm.collect(gh, days=7, max_runs=200, now=NOW, durations=_durations_file(tmp_path, {}))
    assert out["pr_check"] is None
    assert out["queue_wait"] is None
    assert out["errors"]


def test_missing_test_durations_is_null_with_error(dm, tmp_path):
    runs, jobs = _pr_fixture()
    out = dm.collect(FakeGh(runs, jobs), days=7, max_runs=200, now=NOW,
                     durations=tmp_path / "absent")
    assert out["slowest_tests"] is None
    assert any("slowest_tests" in e for e in out["errors"])


def test_run_cap(dm, tmp_path):
    runs = [_run(i, 10, "success") for i in range(1, 31)]
    gh = FakeGh(runs, {})
    out = dm.collect(gh, days=7, max_runs=7, now=NOW, durations=_durations_file(tmp_path, {}))
    assert out["pr_check"]["runs"] == 7
    jobs_calls = [c for c in gh.calls if "/jobs" in c]
    assert len(jobs_calls) == 7


def test_compare_adds_numeric_deltas(dm):
    cur = {"pr_check": {"runs": 5, "median_min": 30.0, "top_failing_jobs": [1]},
           "batch_main": None, "slowest_tests": [{"file": "a", "seconds": 1.0}], "errors": []}
    prev = {"pr_check": {"runs": 8, "median_min": 25.5, "top_failing_jobs": [2]},
            "batch_main": {"runs": 3}}
    d = dm.compute_delta(cur, prev)
    assert d == {"pr_check": {"runs": -3, "median_min": 4.5}}


def test_main_writes_out_file_and_compare(dm, tmp_path, monkeypatch, capsys):
    runs, jobs = _pr_fixture()
    monkeypatch.setattr(dm, "gh_json", FakeGh(runs, jobs))
    monkeypatch.setattr(dm, "DURATIONS", _durations_file(tmp_path, {}))
    prev = tmp_path / "prev.json"
    prev.write_text(json.dumps({"pr_check": {"runs": 4}}), encoding="utf-8")
    out = tmp_path / "out.json"
    rc = dm.main(["--days", "7", "--compare", str(prev), "--out", str(out)])
    assert rc == 0
    printed = json.loads(capsys.readouterr().out)
    assert json.loads(out.read_text(encoding="utf-8")) == printed
    assert printed["delta"]["pr_check"]["runs"] == 1


def test_command_file_names_every_metric_key_and_holds_thresholds():
    text = COMMAND.read_text(encoding="utf-8")
    for key in ("pr_check", "queue_wait", "batch_main", "slowest_tests",
                "open_prs_older_than_2d", "built_not_live", "over_24h", "oldest_days",
                "selection_misses",
                "median_min", "p90_min", "red_rate", "top_failing_jobs",
                "max_min", "batch_red_after_pr_green"):
        assert key in text, key
    assert "## Thresholds" in text
    assert text.count("| ") > 20
    for word in ("1628", "ed3027f8-bf27-4f56-9a40-2c89141606d0",
                 "519d9f0d-8dde-4910-b733-b4fa2ed3c2b9", "Owner queue"):
        assert word in text


def test_a_backlog_of_queued_runs_does_not_hide_the_finished_ones(dm, tmp_path):
    """Verifier finding 2026-11-07: the cap cut the newest runs (all queued)
    before the finished filter, so the report showed 'no data'."""
    queued = [_run(1000 + i, 0, None, status="queued") for i in range(150)]
    done = [_run(i, 10, "success") for i in range(1, 4)]
    gh = FakeGh([*queued, *done], {})
    out = dm.collect(gh, days=7, max_runs=20, now=NOW, durations=_durations_file(tmp_path, {}))
    assert out["pr_check"]["runs"] == 3
    assert out["pr_check"]["median_min"] == 10.0
    assert not any("status=" in c for c in gh.calls)  # GitHub leaves finished runs out of that list


def test_a_job_that_still_waits_counts_until_now(dm, tmp_path):
    """Queued jobs are the longest waits. Leaving them out biased the p90 low."""
    runs = [_run(1, 10, "success"), _run(2, 0, None, status="queued")]
    waiting = {"name": "unit", "status": "queued", "conclusion": None,
               "created_at": _iso(NOW - timedelta(minutes=90)), "started_at": None}
    out = dm.collect(FakeGh(runs, {1: [_job("lint", "success", 60)], 2: [waiting]}), days=7,
                     max_runs=20, now=NOW, durations=_durations_file(tmp_path, {}))
    qw = out["queue_wait"]
    assert qw["jobs"] == 2 and qw["max_min"] == 90.0


def test_the_cap_is_reported_as_truncated(dm, tmp_path):
    runs = [_run(i, 10, "success") for i in range(1, 31)]
    out = dm.collect(FakeGh(runs, {}), days=7, max_runs=7, now=NOW,
                     durations=_durations_file(tmp_path, {}))
    assert out["truncated"] and "at least 7 finished runs" in out["truncated"][0]


# CIV-10, task 5755: the metrics read the whole week.
class PagedGh(FakeGh):
    """Serves the run lists as GitHub does: by `created` window, newest first,
    100 a page. A read with a part of `slow` in its path times out on the first
    try. One with a part of `dead` times out always."""

    def __init__(self, *args, slow=(), dead=(), **kw):
        super().__init__(*args, **kw)
        self.slow, self.dead, self.timeouts = slow, dead, []

    def __call__(self, path, timeout=None):
        self.timeouts.append((path, timeout))
        tries = sum(1 for p, _ in self.timeouts if p == path)
        if any(x in path for x in self.dead) or (tries == 1 and any(x in path for x in self.slow)):
            raise subprocess.TimeoutExpired("gh", timeout or 60)
        m = re.search(r"workflows/([\w.-]+)/runs.*created=(\S+?)\.\.(\S+?)&page=(\d+)", path)
        if not m or "workflow_dispatch" in path:
            return super().__call__(path, timeout)
        self.calls.append(path)
        name, lo, hi, page = m.groups()
        runs = self.pr_runs if name == "pr-check.yml" else self.batch_runs
        hit = sorted((r for r in runs if lo <= r["created_at"] <= hi),
                     key=lambda r: r["created_at"], reverse=True)[:1000]
        return {"workflow_runs": hit[(int(page) - 1) * 100:int(page) * 100]}


def _spread(n, days=7, conclusion=lambda i: "success"):
    """`n` pr-check runs, spread evenly over the window. Run 1 is the newest."""
    out = []
    for i in range(1, n + 1):
        t = NOW - timedelta(days=days) * (i / (n + 1))
        out.append({**_run(i, 10, conclusion(i)), "created_at": _iso(t), "run_started_at": _iso(t),
                    "updated_at": _iso(t + timedelta(minutes=10))})
    return out


def _collect(dm, gh, tmp_path, **kw):
    return dm.collect(gh, days=7, now=NOW, durations=_durations_file(tmp_path, {}), **kw)


def test_250_runs_are_all_read_and_the_span_is_the_whole_week(dm, tmp_path):
    out = _collect(dm, PagedGh(_spread(250), {}), tmp_path)
    assert out["pr_check"]["runs"] == 250
    assert out["truncated"] == []
    for key in ("pr_check", "queue_wait"):
        assert (out[key]["from"], out[key]["to"]) == (_iso(NOW - timedelta(days=7)), _iso(NOW)), key


def test_a_busy_day_is_read_past_its_first_page_and_no_run_counts_twice(dm):
    runs = _spread(450, days=2)
    runs.append({**runs[0], "id": 999, "created_at": _iso(NOW - timedelta(days=1))})  # on the edge of two days
    got, since = dm._fetch_runs(PagedGh(runs, {}), dm.PR_WORKFLOW, "", NOW - timedelta(days=7), NOW, 5000)
    assert len(got) == 451 and len({r["id"] for r in got}) == 451
    assert since == NOW - timedelta(days=7)


def test_a_cut_list_says_from_when_it_is_complete(dm):
    runs, trunc = _spread(250), []
    got, since = dm._fetch_runs(PagedGh(runs, {}), dm.PR_WORKFLOW, "", NOW - timedelta(days=7), NOW, 200, trunc=trunc)
    assert len(got) == 200 and _iso(since) == runs[199]["created_at"]
    assert _iso(since) in trunc[0]


def test_the_limit_of_github_for_one_query_is_reported(dm):
    trunc: list[str] = []
    got, since = dm._fetch_runs(PagedGh(_spread(1200, days=0.9), {}), dm.PR_WORKFLOW, "",
                                NOW - timedelta(days=7), NOW, 5000, trunc=trunc)
    assert len(got) == 1000 and since > NOW - timedelta(days=1)
    assert "1000 runs in one day" in trunc[0]


def test_red_minutes_are_per_day_of_the_span_that_was_read(dm, tmp_path):
    """2 days read, 120 red minutes: 60 a day. Divided by the 7 days asked for, it was 17."""
    batch = [_push(301, NOW - timedelta(days=2), 0, "success"),
             _push(302, NOW - timedelta(hours=10), 0, "failure"),
             _push(303, NOW - timedelta(hours=8), 0, "success"),
             _push(304, NOW - timedelta(days=5), 0, "success")]
    out = _collect(dm, PagedGh([], _jobs_like_the_run(batch), batch_runs=batch), tmp_path, max_runs=3)
    assert out["batch_main"]["from"] == _iso(NOW - timedelta(days=2))
    assert out["quality"]["red_main_minutes_per_day"] == 60.0


def test_a_slow_jobs_read_gets_a_second_longer_try(dm, tmp_path):
    runs = [_run(1, 10, "success"), _run(2, 10, "success"), _run(3, 10, "success")]
    jobs = {1: [_job("a", "success", 60)], 2: [_job("a", "success", 600)], 3: [_job("a", "success", 60)]}
    gh = PagedGh(runs, jobs, slow=("runs/2/jobs",), dead=("runs/3/jobs",))
    out = _collect(dm, gh, tmp_path)
    assert out["queue_wait"]["max_min"] == 10.0  # the busy hour is in the numbers
    assert out["queue_wait"]["runs_read"] == 2
    tries = [t for p, t in gh.timeouts if "runs/2/jobs" in p]
    assert tries == [dm.CALL_TIMEOUT_S, dm.RETRY_TIMEOUT_S] and tries[1] > tries[0]
    assert [e for e in out["errors"] if "run 3" in e] and not [e for e in out["errors"] if "run 2" in e]


def test_the_jobs_sample_is_even_and_red_runs_do_not_bias_the_queue_wait(dm, tmp_path, monkeypatch):
    """Runs 1 to 20: each second one is red and waited 10 min, the others waited 1 min."""
    monkeypatch.setattr(dm, "JOBS_SAMPLE", 4)
    runs = _spread(20, conclusion=lambda i: "failure" if i % 2 == 0 else "success")
    jobs = {r["id"]: [_job("unit", r["conclusion"], 600 if r["conclusion"] == "failure" else 60)] for r in runs}
    out = _collect(dm, PagedGh(runs, jobs), tmp_path)
    assert out["pr_check"]["runs"] == 20 and out["pr_check"]["red_rate"] == 0.5
    assert out["pr_check"]["red_runs_read"] == 4
    assert out["pr_check"]["top_failing_jobs"] == [{"name": "unit", "count": 4}]
    assert out["queue_wait"]["runs_read"] == 4
    assert [r["id"] for r in dm._sample(runs, 4)] == [1, 6, 11, 16]
    assert out["queue_wait"]["median_min"] == 5.5  # 2 of the 4 sampled runs are red, not 4 of 6


@pytest.mark.parametrize("part", ["workflows/pr-check.yml", "workflows/deploy.yml", "pulls?state=closed",
                                  "pulls?state=open", "commits/"])
def test_every_kind_of_read_gets_a_second_try(dm, tmp_path, part):
    batch = [_push(302, NOW - timedelta(hours=10), 0, "failure")]
    gh = PagedGh(_spread(3), _jobs_like_the_run(batch), batch_runs=batch, slow=(part,))
    out = _collect(dm, gh, tmp_path)
    assert any(part in p for p, _ in gh.timeouts)
    assert out["errors"] == []


def test_no_jobs_read_starts_late_and_the_note_names_the_group(dm, tmp_path, monkeypatch):
    """A slow GitHub: the script ends by itself with its JSON, before the session kills it."""
    monkeypatch.setattr(dm, "JOBS_END_S", -1)
    batch = [_push(302, NOW - timedelta(hours=10), 0, "failure")]
    out = _collect(dm, PagedGh(_spread(3), {}, batch_runs=batch), tmp_path)
    assert "jobs of the main batches: 1 of 1 runs not read, the time ended" in out["errors"]
    assert "jobs of pr-check: 3 of 3 runs not read, the time ended" in out["errors"]
    assert out["pr_check"]["runs"] == 3
    # Nothing was read, so there is no number. A 0 would read as a quiet week.
    assert out["batch_main"] is None and out["queue_wait"] is None
    assert out["quality"]["red_main_minutes_per_day"] is None


def _cut_after(dm, monkeypatch, reads):
    """The time for jobs reads ends after `reads` of them. One worker, so the order is fixed."""
    left = [reads]

    def fake_left(self, end):
        if end != dm.JOBS_END_S:
            return 1000.0
        left[0] -= 1
        return 1.0 if left[0] >= 0 else -1.0

    monkeypatch.setattr(dm.Reader, "left", fake_left)
    monkeypatch.setattr(dm, "JOBS_WORKERS", 1)


def test_batches_that_the_time_cut_leave_the_span(dm, tmp_path, monkeypatch):
    """60 red minutes on each of 7 days. With 3 of 7 days read it is still 60 a day, not 26."""
    batch = []
    for d in range(7):
        red = NOW - timedelta(days=d, hours=12)
        batch += [_push(400 + 2 * d, red + timedelta(hours=1), 0, "success"), _push(401 + 2 * d, red, 0, "failure")]
    whole = _collect(dm, PagedGh([], _jobs_like_the_run(batch), batch_runs=batch), tmp_path)
    assert whole["quality"]["red_main_minutes_per_day"] == 60.0
    _cut_after(dm, monkeypatch, 6)
    out = _collect(dm, PagedGh([], _jobs_like_the_run(batch), batch_runs=batch), tmp_path)
    assert "jobs of the main batches: 8 of 14 runs not read, the time ended" in out["errors"]
    assert out["batch_main"]["runs"] == 6 and out["batch_main"]["no_verdict"] == 0
    assert out["batch_main"]["from"] == _iso(NOW - timedelta(days=3, hours=11) + timedelta(seconds=1))
    assert 50 < out["quality"]["red_main_minutes_per_day"] < 60


@pytest.mark.parametrize("dead", [("runs/401/jobs",), ("runs/402/jobs",)])
def test_one_unread_batch_leaves_no_red_time_and_no_miss_count(dm, tmp_path, dead):
    """An unread red batch hides red time, and an unread green one makes it longer."""
    batch = [_push(400, NOW - timedelta(hours=9), 0, "success"), _push(401, NOW - timedelta(hours=10), 0, "failure"),
             _push(402, NOW - timedelta(hours=20), 0, "success"), _push(403, NOW - timedelta(hours=21), 0, "failure")]
    out = _collect(dm, PagedGh([], _jobs_like_the_run(batch), batch_runs=batch, dead=dead), tmp_path)
    assert out["quality"]["red_main_minutes_per_day"] is None and out["selection_misses"] is None
    assert out["batch_main"]["runs"] == 4 and out["batch_main"]["no_verdict"] == 1
    assert "quality.red_main_minutes_per_day: the jobs of 1 batch runs were not read" in out["errors"]


def test_no_batch_that_could_be_read_is_no_data(dm, tmp_path):
    batch = [_push(400, NOW - timedelta(hours=9), 0, "failure"), _push(401, NOW - timedelta(hours=10), 0, "failure")]
    out = _collect(dm, PagedGh([], {}, batch_runs=batch, dead=("/jobs",)), tmp_path)
    assert out["batch_main"] is None and out["selection_misses"] is None
    assert out["quality"]["red_main_minutes_per_day"] is None


def test_a_cut_sample_is_still_even_over_the_window(dm, tmp_path, monkeypatch):
    _cut_after(dm, monkeypatch, 8)
    runs = _spread(64)
    gh = PagedGh(runs, {r["id"]: [_job("a", "success", 60)] for r in runs})
    out = _collect(dm, gh, tmp_path)
    read = sorted(int(m.group(1)) for c in gh.calls if (m := re.search(r"runs/(\d+)/jobs", c)))
    assert out["queue_wait"]["runs_read"] == 8 == len(read)
    assert read == [1, 9, 17, 25, 33, 41, 49, 57]
    assert sorted(r["id"] for r in dm._spread_order(runs)) == [r["id"] for r in runs]


def test_the_waiting_runs_are_read_first_and_at_most_live_runs_per_state(dm, tmp_path, monkeypatch):
    monkeypatch.setattr(dm, "LIVE_RUNS", 2)
    live = [{**r, "id": 900 + r["id"], "status": st, "conclusion": None}
            for st, r in zip(["queued"] * 4 + ["in_progress"] * 4, _spread(8), strict=True)]
    gh = PagedGh([*live, *_spread(3)], {})
    _collect(dm, gh, tmp_path)
    order = [int(m.group(1)) for c in gh.calls if (m := re.search(r"runs/(\d+)/jobs", c))]
    assert sorted(order[:4]) == [901, 902, 905, 906] and sorted(order[4:]) == [1, 2, 3]


def test_a_release_that_still_runs_is_no_hotfix_yet(dm):
    run = {**_dispatch(12, NOW - timedelta(hours=3)), "status": "in_progress", "conclusion": None}
    gh = FakeGh([], {}, dispatch_runs=[run])
    assert dm._hotfix_ids(gh, NOW - timedelta(days=1), NOW, 100, []) == []
    run["status"] = "completed"
    assert dm._hotfix_ids(gh, NOW - timedelta(days=1), NOW, 100, []) == [12]


def test_the_time_limits_fit_in_the_ten_minutes_of_the_session(dm):
    assert 0 < dm.JOBS_END_S < dm.END_S < 600


def test_no_read_passes_the_end_of_the_script(dm, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(dm.time, "monotonic", lambda: clock[0])
    seen: list[float] = []

    def gh(path, timeout):
        seen.append(timeout)
        clock[0] += timeout
        raise subprocess.TimeoutExpired("gh", timeout)

    read = dm.Reader(gh)
    clock[0] = dm.END_S - 100.0
    with pytest.raises(dm.OutOfTime):
        for _ in range(5):
            with contextlib.suppress(subprocess.TimeoutExpired):
                read("x")
    assert seen == [60, 40.0] and clock[0] == dm.END_S < 600


def test_a_job_that_a_rerun_copied_is_no_wait(dm):
    copied = {"created_at": "2026-11-07T10:30:00Z", "started_at": "2026-11-07T10:00:00Z", "status": "completed"}
    real = {"created_at": "2026-11-07T10:30:00Z", "started_at": "2026-11-07T10:32:00Z", "status": "completed"}
    out = dm._queue_wait({1: [copied, real]}, NOW)
    assert out["jobs"] == 1 and out["median_min"] == 2.0


def test_a_negative_wait_counts_as_zero(dm):
    job = {"created_at": "2026-11-07T10:00:10Z", "started_at": "2026-11-07T10:00:00Z", "status": "completed"}
    assert dm._queue_wait({1: [job]}, NOW)["max_min"] == 0.0


# CIV-38 (D218): the quality block.
def _merged(n, title="Add x", body="", days_ago=2):
    t = _iso(NOW - timedelta(days=days_ago))
    return {"number": n, "title": title, "body": body, "merged_at": t, "updated_at": t}


def _push(rid, start, minutes, conclusion, unit_batch="like the run"):
    """A push run. `unit_batch` is the verdict that collect() puts on it. A
    direct call of a reader needs it. By default it is the run's conclusion."""
    if unit_batch == "like the run":
        unit_batch = conclusion if conclusion in ("success", "failure") else None
    s = {"id": rid, "status": "completed", "conclusion": conclusion, "event": "push",
         "head_sha": f"b{rid}", "run_started_at": _iso(start), "created_at": _iso(start),
         "updated_at": _iso(start + timedelta(minutes=minutes)), "unit_batch": unit_batch}
    return s


def _dispatch(rid, start):
    return {"id": rid, "status": "completed", "conclusion": "success", "event": "workflow_dispatch",
            "head_sha": f"d{rid}", "run_started_at": _iso(start), "created_at": _iso(start),
            "updated_at": _iso(start + timedelta(minutes=30))}


def _quality(dm, tmp_path, batch_jobs=None, **kw):
    runs, jobs = _pr_fixture()
    jobs.update(_jobs_like_the_run(kw.get("batch_runs", ())))
    jobs.update(batch_jobs or {})
    gh = FakeGh(runs, jobs, **kw)
    return dm.collect(gh, days=7, max_runs=200, now=NOW, durations=_durations_file(tmp_path, {}))


def test_revert_share(dm, tmp_path):
    prs = [_merged(i) for i in range(1, 19)]
    prs += [_merged(30, title="Revert: Add x"), _merged(31, body="This reverts commit abc123.")]
    prs.append(_merged(99, days_ago=30))  # outside the window
    q = _quality(dm, tmp_path, merged_prs=prs)["quality"]
    assert (q["reverts"], q["merged_prs"], q["revert_share"]) == (1, 20, 0.05)
    prs = [_merged(i) for i in range(1, 18)]
    prs += [_merged(30, title="Revert x"), _merged(31, body="This reverts commit 1"),
            _merged(32, body="Auto-Revert: red main")]
    q = _quality(dm, tmp_path, merged_prs=prs)["quality"]
    assert (q["reverts"], q["merged_prs"], q["revert_share"]) == (3, 20, 0.15)
    prs = [_merged(i) for i in range(1, 19)] + [_merged(30, title="Revert x"),
                                                _merged(31, body="This reverts commit 1")]
    q = _quality(dm, tmp_path, merged_prs=prs)["quality"]
    assert (q["reverts"], q["merged_prs"], q["revert_share"]) == (2, 20, 0.1)


def test_red_main_minutes_per_day_clips_to_the_window(dm, tmp_path):
    start = NOW - timedelta(days=7)
    runs = [
        # red completes 60 min before the window start, green 60 min after it: 60 red minutes
        _push(201, start - timedelta(minutes=90), 30, "failure"),
        _push(202, start + timedelta(minutes=30), 30, "success"),
        # red then red then green: one stretch of 110 minutes
        _push(203, NOW - timedelta(days=3), 10, "failure"),
        _push(204, NOW - timedelta(days=3) + timedelta(minutes=30), 10, "failure"),
        _push(205, NOW - timedelta(days=3) + timedelta(minutes=110), 10, "success"),
        # red that never turns green: red until NOW, here 300 minutes
        _push(206, NOW - timedelta(minutes=310), 10, "failure"),
    ]
    q = _quality(dm, tmp_path, batch_runs=runs)["quality"]
    assert q["red_main_minutes_per_day"] == round((60 + 110 + 300) / 7, 2)


def test_a_cancelled_run_does_not_end_a_red_stretch(dm):
    """Red, cancelled, green: main stays red until the green run completes."""
    start = NOW - timedelta(days=7)
    runs = [_push(201, NOW - timedelta(days=2), 10, "failure"),
            _push(202, NOW - timedelta(days=2) + timedelta(minutes=20), 10, "cancelled"),
            _push(203, NOW - timedelta(days=2) + timedelta(minutes=100), 10, "success")]
    assert dm._red_main_minutes_per_day(runs, start, NOW, 7) == round(100 / 7, 2)


# ── CIV-30b: the verdict is the unit batch job, not the run ─────────────────


def test_a_red_run_with_a_green_unit_batch_ends_a_red_stretch(dm, tmp_path):
    """Run 202 is red because only `mark-green` failed. Its tests passed, so
    main is green from its completion: 50 red minutes, not 2 days."""
    t = NOW - timedelta(days=2)
    runs = [_push(201, t, 10, "failure"), _push(202, t + timedelta(minutes=50), 10, "failure")]
    out = _quality(dm, tmp_path, batch_runs=runs,
                   batch_jobs={202: _batch_jobs("success", mark="failure")})
    assert out["quality"]["red_main_minutes_per_day"] == round(50 / 7, 2)
    assert out["batch_main"]["red_rate"] == 0.5


def test_a_red_run_with_a_green_unit_batch_is_not_a_red_batch(dm, tmp_path):
    runs, jobs = _pr_fixture()
    batch = [_run(100, 60, "success", sha="m1", event="push"),
             _run(101, 80, "failure", sha="m2", event="push")]
    jobs.update({100: _batch_jobs("success"), 101: _batch_jobs("success", mark="failure")})
    gh = FakeGh(runs, jobs, batch_runs=batch, commit_pulls={"m2": []})
    out = dm.collect(gh, days=7, max_runs=200, now=NOW, durations=_durations_file(tmp_path, {}))
    assert out["batch_main"]["red_rate"] == 0.0
    assert out["selection_misses"]["red_batches"] == 0
    assert not any("commits/m2/pulls" in c for c in gh.calls)


def test_the_single_suite_job_of_a_run_from_before_civ4d_counts(dm, tmp_path):
    t = NOW - timedelta(days=2)
    runs = [_push(201, t, 10, "failure"), _push(202, t + timedelta(minutes=30), 10, "success")]
    out = _quality(dm, tmp_path, batch_runs=runs, batch_jobs={
        201: _batch_jobs("failure", name=SUITE_JOB_BEFORE),
        202: _batch_jobs("success", name=SUITE_JOB_BEFORE)})
    assert out["quality"]["red_main_minutes_per_day"] == round(30 / 7, 2)
    assert out["batch_main"]["red_rate"] == 0.5


def test_a_run_with_no_unit_batch_verdict_is_never_green(dm, tmp_path):
    """Fail closed. Runs 202 and 203 passed, but no suite job is in their jobs.
    Neither ends the stretch. Run 204 does. A failed read is another case:
    test_one_unread_batch_leaves_no_red_time_and_no_miss_count."""
    t = NOW - timedelta(days=2)
    runs = [_push(201, t, 10, "failure"), _push(202, t + timedelta(minutes=20), 10, "success"),
            _push(203, t + timedelta(minutes=40), 10, "success"),
            _push(204, t + timedelta(minutes=90), 10, "success")]
    out = _quality(dm, tmp_path, batch_runs=runs,
                   batch_jobs={202: [_job("Lint & type-check", "success", 0)], 203: []})
    assert out["quality"]["red_main_minutes_per_day"] == round(90 / 7, 2)
    bm = out["batch_main"]
    assert bm["runs"] == 4 and bm["no_verdict"] == 2
    assert bm["red_rate"] == 0.5


def test_the_verdict_reads_only_the_suite_jobs(dm):
    import batch_verdict as bv  # scripts/ is on sys.path once delivery_metrics loads
    assert bv.verdict([{"name": "Mark green/main", "conclusion": "failure"}]) is None
    assert bv.verdict([{"name": SUITE_JOB, "conclusion": "skipped"}]) is None
    assert bv.verdict([{"name": SUITE_JOB, "conclusion": "timed_out"}]) == "failure"
    assert bv.verdict(None) is None


def test_no_batch_run_is_no_data_not_zero(dm, tmp_path):
    out = _quality(dm, tmp_path, batch_runs=[])
    assert out["quality"]["red_main_minutes_per_day"] is None
    assert any(e.startswith("quality.red_main_minutes_per_day") for e in out["errors"])


def test_a_capped_merged_read_says_so(dm):
    old = _iso(NOW - timedelta(hours=1))
    page = [{"number": i, "title": "Add x", "body": "", "merged_at": old, "updated_at": old}
            for i in range(100)]
    trunc: list[str] = []
    prs = dm._merged_prs(lambda path: page, NOW - timedelta(days=7), trunc)
    assert len(prs) == 100 * dm.MERGED_PAGES
    assert trunc and "merged_prs" in trunc[0]


def test_hotfix_releases_skip_the_slots(dm, tmp_path):
    day = datetime(2026, 11, 6, tzinfo=UTC)
    disp = [_dispatch(11, day + timedelta(hours=5, minutes=40)),   # slot 05:30 + 10 min
            _dispatch(12, day + timedelta(hours=9)),               # hotfix
            _dispatch(13, day + timedelta(hours=21, minutes=31))]  # slot
    q = _quality(dm, tmp_path, dispatch_runs=disp)["quality"]
    assert q["hotfix_releases"] == 1
    assert q["hotfix_run_ids"] == [12]
    assert q["selection_misses"] == "selection_misses.batch_red_after_pr_green"


def test_a_failing_quality_call_gives_null_and_an_error(dm, tmp_path):
    out = _quality(dm, tmp_path, fail=("pulls?state=closed",))
    q = out["quality"]
    assert q["revert_share"] is None and q["reverts"] is None and q["merged_prs"] is None
    assert q["hotfix_releases"] == 0
    assert any(e.startswith("quality.merged_prs") for e in out["errors"])


def test_delta_covers_the_quality_numbers(dm):
    d = dm.compute_delta({"quality": {"revert_share": 0.1, "hotfix_run_ids": [1]}},
                         {"quality": {"revert_share": 0.04}})
    assert d == {"quality": {"revert_share": 0.06}}
