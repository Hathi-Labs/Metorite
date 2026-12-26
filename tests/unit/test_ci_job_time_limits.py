"""Each CI job has a time limit (task 6904).

GitHub stops a job with no ``timeout-minutes`` only after 6 hours. On 2026-12-26
the job "Backup/restore rehearsal" of PR 5098 hung in a step that takes 1
minute. The PR waited 6 hours for a red check, and a runner was busy for the
whole time. In ``deploy.yml``, the same hang holds a release.

The limits come from the longest run of each job in the newest 40 to 120 runs
of its workflow (2026-12-26), times about three, and at least 10 minutes.

A job that fetches the whole history (``fetch-depth: 0``) gets at least 45
minutes. Its checkout normally takes 1 minute. On 2026-12-25 it took 29 minutes
in two healthy jobs (runs 51783228373 and 51781623256).

Mutation: delete one ``timeout-minutes`` line of a job, or set the one of
``secret-scan`` to 15. Its case goes red.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

_DIR = Path(__file__).resolve().parents[2] / ".github" / "workflows"
#: A higher limit is no backstop. The deploy job needs the most (120).
_MOST = 120
#: The least limit of a job that fetches the whole history.
_FULL_CHECKOUT = 45
#: Older limits below it. ``release-record`` holds nothing up, and the wait of
#: ``pull-delivery`` has its own tests (test_deploy_reach.py).
_OLDER = {("deploy.yml", "pull-delivery"), ("deploy.yml", "release-record")}


def _load(file: str) -> dict:
    return yaml.safe_load((_DIR / file).read_text(encoding="utf-8"))["jobs"]


def _jobs() -> list[tuple[str, str]]:
    files = sorted(p.name for p in _DIR.iterdir() if p.suffix in {".yml", ".yaml"})
    return [(file, name) for file in files for name in _load(file)]


def test_the_scan_finds_the_jobs() -> None:
    files = {f for f, _ in _jobs()}
    assert {"pr-check.yml", "deploy.yml", "unit-batch.yml"} <= files


@pytest.mark.parametrize(("file", "job"), _jobs())
def test_each_job_has_a_time_limit(file: str, job: str) -> None:
    found = _load(file)[job]
    if "uses" in found:
        # GitHub refuses a limit on a job that calls another workflow. A called
        # workflow of this folder has its own cases here. Another one has none.
        assert found["uses"].startswith("./.github/workflows/"), f"{file}: {job} calls a foreign workflow"
        return
    limit = found.get("timeout-minutes")
    assert isinstance(limit, int), f"{file}: job {job} needs a timeout-minutes number. Else a hang lasts 6 hours"
    assert 0 < limit <= _MOST, f"{file}: job {job} has a limit of {limit} minutes, which is no backstop"
    full = any(str((step.get("with") or {}).get("fetch-depth")) == "0" for step in found["steps"])
    if full and (file, job) not in _OLDER:
        assert limit >= _FULL_CHECKOUT, f"{file}: job {job} fetches the whole history. A slow checkout took 29 minutes"
