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
    ([{"name": bv.SUITE_JOB, "conclusion": "cancelled"}], None),
    ([{"name": bv.SUITE_JOB_BEFORE, "conclusion": "skipped"}], None),
    ([{"name": bv.SUITE_JOB_BEFORE + " / Unit batch (shard 1/8)", "conclusion": "success"}], None),
    ([], None),
    (None, None),
])
def test_the_verdict(jobs, want) -> None:
    assert bv.verdict(jobs) == want


def _cli(text: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(SCRIPT), "-"], input=text,
                          capture_output=True, text=True, encoding="utf-8", timeout=30)


def test_the_command_line() -> None:
    red = {"jobs": [{"name": bv.SUITE_JOB, "conclusion": "failure"}]}
    assert _cli(json.dumps(red)).stdout.strip() == "failure"
    assert _cli(json.dumps({"jobs": []})).stdout.strip() == "unknown"
    for bad in ("not json", json.dumps({"total_count": 0})):
        proc = _cli(bad)
        assert proc.returncode == 1 and proc.stdout == ""


def test_the_readers_use_the_rule_and_not_the_run() -> None:
    poll = POLL.read_text(encoding="utf-8")
    assert "scripts/batch_verdict.py" in poll
    assert '"conclusion") == "failure"' not in poll
    assert '"conclusion") == "success"' not in poll
    assert "--status success" not in poll
    metrics = METRICS.read_text(encoding="utf-8")
    assert "from batch_verdict import" in metrics
    assert 'r["conclusion"] == "success" and red_since' not in metrics
