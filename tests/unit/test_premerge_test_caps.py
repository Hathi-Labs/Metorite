"""`scripts/premerge.sh`: what a time limit does to the picker and the test run.

These cases wait for real, so they have their own file (task 5747). One file
runs in one worker. The helpers and the short cases are in test_premerge.py.
"""
from __future__ import annotations

import os

import pytest

from tests.unit.test_premerge import (
    _PICKER_CRLF,
    _advance_main,
    _bash_stub,
    _commit,
    _run,
    _stub_picker,
    pytestmark,  # noqa: F401
    repo,  # noqa: F401
)


@pytest.mark.timeout(300)
def test_a_test_stage_inside_mains_cap_passes_as_on_main(repo):  # noqa: F811
    """Review of PR 2407 at d874c32dfc, P2: the tests get exactly the cap that main sets before
    the picker, and the picker takes its time from the rest. Budget 160 and re-runs of 40 s
    give main's cap about 77 s. The picker takes 20 s, so the old cap after it was 60 s. The
    two phases of the tests take 66 s: past the old cap, inside main's. Main passes, so this does."""
    _stub_picker(repo, "import time\ntime.sleep(20)\n" + _PICKER_CRLF)
    _advance_main(repo, "other.py")
    slow = _bash_stub(repo, "slow_pytest.sh", "sleep 33\n")
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_TOTAL_BUDGET="160",
               PREMERGE_RERUN_TIMEOUT="40", PREMERGE_PYTEST_CMD=slow)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "PASS" in res.stdout


def test_a_picker_that_ignores_the_stop_is_killed_and_fails(repo):  # noqa: F811
    """timeout -k ends with 137 when the child ignores TERM. The picker gave no verdict: FAIL."""
    _stub_picker(repo, _PICKER_CRLF)
    _advance_main(repo, "other.py")
    py = _bash_stub(repo, "deaf.sh", "trap '' TERM\nsleep 60\n")
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY=py, PREMERGE_PICKER_TIMEOUT="20",
               PREMERGE_PYTEST_CMD="false")
    assert res.returncode == 1, res.stdout
    assert "the picker did not stop at its cap of 20 s, so it was killed (exit 137)" in res.stderr


@pytest.mark.timeout(300)
def test_an_npm_ci_that_the_budget_cut_fails(repo):  # noqa: F811
    """No node_modules, so npm ci runs. Budget 270 leaves the type check about 68 s, and npm ci
    half of it, below its own 240 s. A fake npm that does not finish in that time FAILs."""
    _commit(repo, "workbench/control_plane/src/a.ts", "export const a = 1\n")
    _advance_main(repo, "workbench/control_plane/src/b.ts", "export const b = 2\n")
    bindir = repo.parent / "bin"
    bindir.mkdir()
    (bindir / "npm").write_text("#!/bin/bash\nsleep 100\n", encoding="utf-8")
    (bindir / "npm").chmod(0o755)
    res = _run(repo, PREMERGE_TOTAL_BUDGET="270", PREMERGE_TSC_CMD="true",
               PATH=f"{bindir}{os.pathsep}{os.environ['PATH']}")
    assert res.returncode == 1, res.stdout + res.stderr
    assert "npm ci had only" in res.stderr
