"""CIV-30b: the verdict of a push batch is its unit batch job, not its run.

scripts/batch_verdict.py holds the rule for the readers on the home box
(bisect_poll.sh) and for the weekly metrics (delivery_metrics.py). The range
step of unit-batch.yml keeps its own copy of the job names, because a slot
run checks out the green tree. This file fails when the copies differ, or
when a reader goes back to the run-level conclusion.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "batch_verdict.py"
DEPLOY = ROOT / ".github" / "workflows" / "deploy.yml"
BATCH = ROOT / ".github" / "workflows" / "unit-batch.yml"
POLL = ROOT / "scripts" / "home_server" / "bisect_poll.sh"
STOP_LINE = ROOT / "scripts" / "home_server" / "stop_the_line.sh"
#: The shell helper of the rule. Each shell reader sources it.
HELPER = ROOT / "scripts" / "home_server" / "batch_verdict.sh"
METRICS = ROOT / "scripts" / "delivery_metrics.py"

if str(SCRIPT.parent) not in sys.path:
    sys.path.insert(0, str(SCRIPT.parent))

import batch_verdict as bv  # noqa: E402  scripts/batch_verdict.py


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_the_names_are_the_names_of_the_workflows() -> None:
    caller = _load(DEPLOY)["jobs"]["test"]["name"]
    aggregate = _load(BATCH)["jobs"]["aggregate"]["name"]
    assert caller == bv.SUITE_JOB_BEFORE
    assert f"{caller} / {aggregate}" == bv.SUITE_JOB


def test_the_release_names_are_the_names_of_the_workflow() -> None:
    """Task 6915. The gate of a release asks the jobs API for these names. A
    renamed shard, or a ninth one, must not drop out of the check."""
    caller = _load(DEPLOY)["jobs"]["test"]["name"]
    jobs = _load(BATCH)["jobs"]
    shards = jobs["shard"]["strategy"]["matrix"]["shard"]
    names = [jobs["tip"]["name"],
             *(jobs["shard"]["name"].replace("${{ matrix.shard }}", str(n)) for n in shards)]
    assert [f"{caller} / {name}" for name in names] == list(bv.RELEASE_JOBS)


def test_the_shards_mode_names_each_job_that_did_not_pass() -> None:
    jobs = [{"name": n, "conclusion": "success"} for n in bv.RELEASE_JOBS]
    assert bv.unproven_shards(jobs) == []
    # A job that a rerun lists twice counts as its worst entry.
    assert bv.unproven_shards([*jobs, {"name": bv.RELEASE_JOBS[3], "conclusion": "cancelled"}]) == [
        f"{bv.RELEASE_JOBS[3]}: success, cancelled"]
    assert bv.unproven_shards(jobs[:-1]) == [f"{bv.RELEASE_JOBS[-1]}: not in the run"]
    assert len(bv.unproven_shards(None)) == 1 + bv.SHARDS


def test_the_range_step_uses_the_same_names() -> None:
    steps = _load(BATCH)["jobs"]["tip"]["steps"]
    step = next(s for s in steps if s.get("name") == "Name the tested range")
    assert step["env"]["SUITE_JOB"] == bv.SUITE_JOB
    assert step["env"]["SUITE_JOB_BEFORE"] == bv.SUITE_JOB_BEFORE


@pytest.mark.parametrize(("jobs", "want"), [
    ([{"name": bv.SUITE_JOB, "conclusion": "success"},
      {"name": "Mark green/main", "conclusion": "failure"}], "success"),
    ([{"name": bv.SUITE_JOB, "conclusion": "failure"}], "failure"),
    ([{"name": bv.SUITE_JOB, "conclusion": "timed_out"}], "failure"),
    ([{"name": bv.SUITE_JOB_BEFORE, "conclusion": "success"}], "success"),
    ([{"name": bv.SUITE_JOB_BEFORE, "conclusion": "failure"}], "failure"),
    # Fail closed: no suite job, or one with no verdict, is never green.
    ([{"name": "Mark green/main", "conclusion": "success"}], None),
    # A cancelled aggregate is red: a fold has no aggregate job (CIV-30b).
    ([{"name": bv.SUITE_JOB, "conclusion": "cancelled"}], "failure"),
    # The caller entry of a fold keeps no verdict.
    ([{"name": bv.SUITE_JOB_BEFORE, "conclusion": "cancelled"}], None),
    ([{"name": bv.SUITE_JOB_BEFORE, "conclusion": "skipped"}], None),
    ([{"name": bv.SUITE_JOB_BEFORE + " / Unit batch (shard 1/8)", "conclusion": "success"}], None),
    ([], None),
    (None, None),
])
def test_the_verdict(jobs, want) -> None:
    assert bv.verdict(jobs) == want


def test_the_gate_names_are_the_names_of_the_workflow() -> None:
    """Task 6303: a renamed gate job must not drop out of the rule."""
    names = {job.get("name") for job in _load(DEPLOY)["jobs"].values()}
    for gate in bv.GATE_JOBS:
        assert gate in names, gate


@pytest.mark.parametrize(("conclusion", "red"), [
    ("failure", True), ("timed_out", True), ("cancelled", True),
    ("success", False), ("skipped", False),
])
def test_a_gate_does_not_change_the_suite_verdict(conclusion: str, red: bool) -> None:
    """The suite verdict stays about the unit tests (bisect_poll.sh, the
    metrics). Only red_gates reads the gate jobs."""
    jobs = [{"name": bv.SUITE_JOB, "conclusion": "success"},
            {"name": bv.GATE_JOBS[0], "conclusion": conclusion}]
    assert bv.verdict(jobs) == "success"
    assert bv.red_gates(jobs) == ([bv.GATE_JOBS[0]] if red else [])


def _cli(text: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(SCRIPT), "-"], input=text,
                          capture_output=True, text=True, encoding="utf-8", timeout=30)


def test_the_command_line() -> None:
    red = {"jobs": [{"name": bv.SUITE_JOB, "conclusion": "failure"}]}
    assert _cli(json.dumps(red)).stdout.strip() == "failure"
    assert _cli(json.dumps({"jobs": []})).stdout.strip() == "unknown"
    jobs = {"jobs": [{"name": "a", "conclusion": "failure"}, {"name": "b", "conclusion": "success"},
                     {"name": "c", "conclusion": "timed_out"}]}
    assert subprocess.run([sys.executable, "-I", str(SCRIPT), "--failed", "-"], input=json.dumps(jobs),
                          capture_output=True, text=True, encoding="utf-8",
                          timeout=30).stdout.strip() == "a, c"
    gates = {"jobs": [{"name": bv.GATE_JOBS[0], "conclusion": "failure"},
                      {"name": "a", "conclusion": "failure"}]}
    assert subprocess.run([sys.executable, "-I", str(SCRIPT), "--gates", "-"], input=json.dumps(gates),
                          capture_output=True, text=True, encoding="utf-8",
                          timeout=30).stdout.strip() == bv.GATE_JOBS[0]
    for bad in ("not json", json.dumps({"total_count": 0})):
        proc = _cli(bad)
        assert proc.returncode == 1 and proc.stdout == ""


#: Ways a reader can judge a batch by the run-level conclusion.
_RUN_LEVEL = (
    '"conclusion") == "failure"',
    '"conclusion") == "success"',
    '.get("conclusion") in (',
    '["conclusion"] in RED',
    '"$conclusion" = success',
    "--status success",
)


@pytest.mark.parametrize("reader", [POLL, STOP_LINE], ids=lambda p: p.name)
def test_the_shell_readers_use_the_rule_and_not_the_run(reader: Path) -> None:
    text = reader.read_text(encoding="utf-8")
    assert '. "$ROOT/scripts/home_server/batch_verdict.sh"' in text
    for needle in _RUN_LEVEL:
        assert needle not in text, f"{reader.name} judges the batch by the run: {needle}"


def test_the_shell_helper_calls_the_rule() -> None:
    text = HELPER.read_text(encoding="utf-8")
    assert "batch_verdict.py" in text
    for needle in _RUN_LEVEL:
        assert needle not in text


def test_the_metrics_use_the_rule_and_not_the_run() -> None:
    metrics = METRICS.read_text(encoding="utf-8")
    assert "from batch_verdict import" in metrics
    assert 'r["conclusion"] == "success" and red_since' not in metrics
    assert "def _batch_red(run):\n    return run.get(UNIT_BATCH)" in metrics
