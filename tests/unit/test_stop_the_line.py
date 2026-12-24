"""CIV-25 2a/2c: the stop-the-line script and the pins on the trial merge."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/home_server/stop_the_line.sh"


# The suite jobs of deploy.yml, as the jobs API names them (CIV-4d, CIV-30b).
SUITE_JOB_BEFORE = "Unit tests (a signal on a push, a gate on a release)"
SUITE_JOB = SUITE_JOB_BEFORE + " / Unit batch (every shard)"

# A stand-in for gh. It answers `gh run view <id> --json jobs` from
# $STL_TEST_JOBS. A run with no entry stands for a failed read.
FAKE_GH = """#!/bin/sh
[ "$1 $2 $4 $5" = "run view --json jobs" ] || exit 9
exec python3 -I -c '
import json, sys
jobs = json.load(open(sys.argv[1], encoding="utf-8"))
if sys.argv[2] not in jobs:
    sys.exit(1)
print(json.dumps({"jobs": jobs[sys.argv[2]]}))
' "$STL_TEST_JOBS" "$3"
"""


def batch(conclusion, mark="success"):
    """The jobs of a push run: the unit batch aggregate and `mark-green`.
    A fold has no aggregate: only the caller entry, cancelled."""
    if conclusion == "cancelled":
        return [{"name": SUITE_JOB_BEFORE, "conclusion": "cancelled"}]
    return [{"name": SUITE_JOB, "conclusion": conclusion},
            {"name": "Mark green/main", "conclusion": mark}]


def run(runs, tmp_path, title="feat: x", jobs=None, failed_jobs="Unit tests"):
    """By default the unit batch of a run has the conclusion of the run."""
    tmp = Path(tmp_path)
    if jobs is None:
        jobs = {str(x["databaseId"]): batch(x["conclusion"]) for x in runs}
    (tmp / "jobs.json").write_text(json.dumps(jobs), encoding="utf-8")
    (tmp / "bin").mkdir(exist_ok=True)
    (tmp / "bin" / "gh").write_text(FAKE_GH, encoding="utf-8")
    (tmp / "bin" / "gh").chmod(0o755)
    env = {**os.environ, "STL_RUNS_JSON": json.dumps(runs), "STL_PR_TITLE": title,
           "STL_TEST_JOBS": str(tmp / "jobs.json"),
           "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}"}
    if failed_jobs is not None:
        env["STL_FAILED_JOBS"] = failed_jobs
    return subprocess.run(["bash", str(SCRIPT), "7"], env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=60)


def r(i, c):
    return {"databaseId": i, "conclusion": c, "headSha": "abcdef1234567", "status": "completed"}


def test_green_main_lets_the_pr_go(tmp_path):
    p = run([r(2, "success"), r(1, "failure")], tmp_path)
    assert p.returncode == 0 and p.stdout.startswith("GO")


def test_red_main_stops_a_feature_pr(tmp_path):
    p = run([r(2, "failure"), r(1, "success")], tmp_path)
    assert p.returncode == 10
    assert p.stdout.startswith("STOP 2 abcdef123 Unit tests")


def test_red_main_lets_a_marked_fix_go(tmp_path):
    p = run([r(2, "failure")], tmp_path, title="Fix pin [fixes-main]")
    assert p.returncode == 0 and p.stdout.startswith("GO")


def test_a_cancelled_newest_run_is_skipped(tmp_path):
    p = run([r(3, "cancelled"), r(2, "success")], tmp_path)
    assert p.returncode == 0 and "GO" in p.stdout


def test_no_run_does_not_freeze_the_queue(tmp_path):
    p = run([], tmp_path)
    assert p.returncode == 0 and "UNKNOWN" in p.stderr


# ── CIV-30b: the verdict is the unit batch job, not the run ─────────────────


def test_a_red_run_with_a_green_unit_batch_lets_the_pr_go(tmp_path):
    """Only `mark-green` failed. The run is red, and the tests passed."""
    p = run([r(2, "failure")], jobs={"2": batch("success", mark="failure")}, tmp_path=tmp_path)
    assert p.returncode == 0, p.stderr
    assert p.stdout.startswith("GO main is green at abcdef123 (run 2)")


def test_a_run_with_no_unit_batch_verdict_is_never_green(tmp_path):
    """Run 3 passed, but no suite job is in its jobs. The script looks past it."""
    jobs = {"3": [{"name": "Lint & type-check", "conclusion": "success"}],
            "2": batch("failure")}
    p = run([r(3, "success"), r(2, "failure")], jobs=jobs, tmp_path=tmp_path)
    assert p.returncode == 10
    assert p.stdout.startswith("STOP 2 ")


def test_the_single_suite_job_of_a_run_from_before_civ4d_counts(tmp_path):
    jobs = {"2": [{"name": SUITE_JOB_BEFORE, "conclusion": "failure"}]}
    p = run([r(2, "success")], jobs=jobs, tmp_path=tmp_path)
    assert p.returncode == 10


def test_a_failed_jobs_read_is_unknown_and_never_green(tmp_path):
    """Fail closed the merge line's way: UNKNOWN, exit 0, never a green GO."""
    p = run([r(2, "success")], jobs={}, tmp_path=tmp_path)
    assert p.returncode == 0
    assert p.stdout == ""
    assert "UNKNOWN gh cannot read the jobs of run 2" in p.stderr


def test_stop_names_the_failed_jobs_from_the_same_read(tmp_path):
    jobs = {"2": [{"name": SUITE_JOB_BEFORE + " / Unit batch (shard 3/8)", "conclusion": "failure"},
                  {"name": SUITE_JOB, "conclusion": "failure"}]}
    p = run([r(2, "failure")], jobs=jobs, tmp_path=tmp_path, failed_jobs=None)
    assert p.returncode == 10
    assert p.stdout.strip() == f"STOP 2 abcdef123 {jobs['2'][0]['name']}, {SUITE_JOB}"


def test_a_red_run_whose_aggregate_was_cancelled_stops_the_line(tmp_path):
    """(a) The aggregate hit its 15-min timeout. It is not a fold: a fold has
    no aggregate job. An older green run must not let the line go."""
    jobs = {"3": [{"name": SUITE_JOB, "conclusion": "cancelled"},
                  {"name": "Mark green/main", "conclusion": "skipped"}],
            "2": batch("success")}
    p = run([r(3, "failure"), r(2, "success")], tmp_path, jobs=jobs)
    assert p.returncode == 10, p.stdout
    assert p.stdout.startswith("STOP 3 ")


def test_a_red_run_whose_lint_failed_stops_the_line(tmp_path):
    """(b) Lint failed, so `test` was skipped. The suite has no verdict, the
    run is red, and main is broken. The line stops on this run."""
    jobs = {"3": [{"name": "Lint & type-check", "conclusion": "failure"},
                  {"name": SUITE_JOB_BEFORE, "conclusion": "skipped"}],
            "2": batch("success")}
    p = run([r(3, "failure"), r(2, "success")], tmp_path, jobs=jobs, failed_jobs=None)
    assert p.returncode == 10, p.stdout
    assert p.stdout.strip() == "STOP 3 abcdef123 Lint & type-check"


def test_a_fold_costs_no_jobs_read(tmp_path):
    """A fold (run conclusion cancelled) is dropped before the jobs read. Its
    jobs are missing here, so a read of it would print UNKNOWN."""
    runs = [r(i, "cancelled") for i in range(60, 10, -1)] + [r(5, "failure")]
    p = run(runs, tmp_path, jobs={"5": batch("failure")})
    assert p.returncode == 10, p.stderr
    assert p.stdout.startswith("STOP 5 ")


def test_a_bad_argument_exits_2():
    assert subprocess.run(["bash", str(SCRIPT), "x"], capture_output=True).returncode == 2


def test_premerge_runs_the_exact_list_pins_on_the_trial_merge():
    body = (ROOT / "scripts/premerge.sh").read_text(encoding="utf-8")
    for t in ("test_projects_chat_x_pin.py", "test_index_union.py", "test_chat_parity.py"):
        assert t in body
        assert (ROOT / "tests/unit" / t).is_file(), t


# ── Task 6303: a red gate job stops the line ────────────────────────────────

TYPES_JOB = "Workbench type check"


def test_a_red_type_check_with_a_green_unit_batch_stops_the_line(tmp_path):
    """Every slot needs the type check, so a red one ships nothing."""
    jobs = {"2": [*batch("success"), {"name": TYPES_JOB, "conclusion": "failure"}]}
    p = run([r(2, "failure")], tmp_path, jobs=jobs, failed_jobs=None)
    assert p.returncode == 10, p.stdout + p.stderr
    assert p.stdout.strip() == f"STOP 2 abcdef123 {TYPES_JOB}"


def test_a_cancelled_type_check_stops_the_line_and_names_it(tmp_path):
    """A job that hits its timeout ends `cancelled`."""
    jobs = {"2": [*batch("success"), {"name": TYPES_JOB, "conclusion": "cancelled"}]}
    p = run([r(2, "failure")], tmp_path, jobs=jobs, failed_jobs=None)
    assert p.returncode == 10, p.stdout + p.stderr
    assert p.stdout.strip() == f"STOP 2 abcdef123 {TYPES_JOB}"


def test_a_green_type_check_and_a_green_unit_batch_go(tmp_path):
    jobs = {"2": [*batch("success"), {"name": TYPES_JOB, "conclusion": "success"}]}
    p = run([r(2, "success")], tmp_path, jobs=jobs)
    assert p.returncode == 0, p.stderr
    assert p.stdout.startswith("GO main is green at abcdef123 (run 2)")


def test_a_red_type_check_lets_a_marked_fix_go(tmp_path):
    jobs = {"2": [*batch("success"), {"name": TYPES_JOB, "conclusion": "failure"}]}
    p = run([r(2, "failure")], tmp_path, jobs=jobs, title="Fix types [fixes-main]")
    assert p.returncode == 0 and p.stdout.startswith("GO")
