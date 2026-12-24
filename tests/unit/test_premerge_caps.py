"""`scripts/premerge.sh`: what a time limit does to each stage.

These cases wait for a real time limit, so they have their own file (task 5747).
One file runs in one worker. The cases sleep, so they run at the same time: the
fixture starts each one on its own repo, and the file takes as long as its longest
case (CIV-17). Each test then judges its own result. A budget leaves at least 13 s
for the steps before the type check. The helpers and the short cases are in
test_premerge.py.
"""
from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import pytest

from tests.unit import test_premerge as _premerge
from tests.unit.test_premerge import (
    _PICKER_CRLF,
    _R8_VARS,
    _advance_main,
    _bash_stub,
    _commit,
    _fake_pytest,
    _frontend_pair,
    _pytest_ran,
    _run,
    _run_auto,
    _stub_picker,
    _stub_r8,
    make_repo,
)

pytestmark = [_premerge.pytestmark, pytest.mark.timeout(300)]

_Done = tuple[Path, subprocess.CompletedProcess[str]]


def _go(name: str, repo: Path) -> _Done:
    return repo, globals()[name.replace("test_", "_case_", 1)](repo)


@pytest.fixture(scope="module")
def started(request: pytest.FixtureRequest,
            tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Future[_Done]]]:
    """Each case of this run, started. A test that the run left out starts nothing.

    Use ``--dist loadfile`` with xdist, as pr-check does. Else each worker starts each case."""
    names = [i.name for i in request.session.items if i.path == request.path]
    repos = {n: make_repo(tmp_path_factory.mktemp("premerge")) for n in names}
    with ThreadPoolExecutor(len(names)) as pool:
        yield {n: pool.submit(_go, n, repo) for n, repo in repos.items()}


@pytest.fixture()
def done(started: dict[str, Future[_Done]], request: pytest.FixtureRequest,
         tmp_path_factory: pytest.TempPathFactory) -> _Done:
    """The repo and the result of the case of this test. A second try (``--reruns``) runs it again."""
    if getattr(request.node, "execution_count", 1) > 1:
        return _go(request.node.name, make_repo(tmp_path_factory.mktemp("again")))
    return started[request.node.name].result()


def _case_a_picker_that_hits_its_cap_fails(repo):
    _stub_picker(repo, "import time\ntime.sleep(60)\n")
    _advance_main(repo, "other.py")
    fake = _fake_pytest(repo)
    return _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_PICKER_TIMEOUT="20",
                PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")


def test_a_picker_that_hits_its_cap_fails(done):
    """Verifier of PR 2407 at 4cdde6256d, 3a: main has no picker cap and blocked a red-together
    test. A picker with no verdict is a FAIL, never a pass. The cap is 20 s, so the real
    `timeout` in sel() must end the 60 s stub (task 4052)."""
    repo, res = done
    assert res.returncode == 1, res.stdout
    assert "the picker hit its cap of 20 s with no verdict" in res.stderr
    assert "stage picker:" in res.stdout
    assert not (repo.parent / "pytest-args").exists(), "no test may run after a picker timeout"


def _case_a_type_check_at_its_full_cap_is_unproven(repo):
    _frontend_pair(repo)
    return _run(repo, PREMERGE_TSC_TIMEOUT="20", PREMERGE_TSC_CMD="sleep 60")


def test_a_type_check_at_its_full_cap_is_unproven(done):
    """A tsc run that hits its own full cap (PREMERGE_TSC_TIMEOUT) has no verdict, as on main:
    UNPROVEN, exit 0. Only a cap that the budget cut FAILs."""
    _repo, res = done
    assert res.returncode == 0, res.stdout + res.stderr
    assert "UNPROVEN. The type check hit its time cap" in res.stdout


def _case_auto_fails_when_the_picker_hits_its_cap(repo):
    _stub_picker(repo, "import time\ntime.sleep(60)\n")
    _stub_r8(repo)
    fake = _fake_pytest(repo)
    _advance_main(repo, "infra/postgres/316_other.sql")
    return _run_auto(repo, db=_R8_VARS, PREMERGE_PICKER_TIMEOUT="20",
                     PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")


def test_auto_fails_when_the_picker_hits_its_cap(done):
    """Fence 7, the time-out case."""
    repo, res = done
    assert res.returncode == 1, res.stdout
    assert "the picker hit its cap of 20 s with no verdict" in res.stderr
    assert _pytest_ran(repo) == ""


def _case_a_type_check_that_the_budget_cut_fails(repo):
    _frontend_pair(repo)
    return _run(repo, PREMERGE_TOTAL_BUDGET="275", PREMERGE_RESERVE="200", PREMERGE_TSC_CMD="sleep 120")


def test_a_type_check_that_the_budget_cut_fails(done):
    """Main gives tsc its full 300 s. A run that hits a cap the budget cut below that could
    have blocked on main, so it FAILs. Budget 275 and reserve 200 give the merged run about 73 s."""
    _repo, res = done
    assert res.returncode == 1, res.stdout
    assert "the type check of the merge result had only" in res.stderr
    assert "stage type check:" in res.stdout


def _case_a_baseline_that_the_budget_cut_fails(repo):
    _frontend_pair(repo)
    cmd = ('if [ -f src/a.ts ]; then sleep 37; echo "src/a.ts(1,1): error TS2322: boom"; exit 1; fi; '
           'sleep 100')
    return _run(repo, PREMERGE_TOTAL_BUDGET="75", PREMERGE_RESERVE="0", PREMERGE_TSC_CMD=cmd)


def test_a_baseline_that_the_budget_cut_fails(done):
    """The merged tsc takes 37 s and reports an error. With budget 75 and no reserve, under 20 s
    are left for the baseline on main, so it cannot give a verdict there. Main gives it 300 s."""
    _repo, res = done
    assert res.returncode == 1, res.stdout
    assert "the type check of origin/main alone had only" in res.stderr


def _case_a_long_merged_type_check_leaves_the_baseline_enough_time(repo):
    _frontend_pair(repo)
    cmd = ('if [ -f src/a.ts ] && [ -f src/b.ts ]; then sleep 57; '
           'echo "src/a.ts(3,5): error TS2739: Type is missing the property layout"; exit 1; fi')
    return _run(repo, PREMERGE_TOTAL_BUDGET="275", PREMERGE_RESERVE="200", PREMERGE_TSC_CMD=cmd)


def test_a_long_merged_type_check_leaves_the_baseline_enough_time(done):
    """Review of PR 2407 at e349723573, P1: the merged tsc spent the budget down to
    PREMERGE_RESERVE, the baseline got the same cap minus RESERVE, said UNPROVEN, and a type
    error that only the merge has passed with exit 0. A FAIL needs no later stage, so the
    baseline keeps only 20 s. Budget 275 and reserve 200 give the merged run about 75 s. It
    takes 57 s, so the old baseline cap is under 20 s and the new one is about 190 s."""
    _repo, res = done
    assert "type check on the merge result" in res.stdout, res.stdout
    assert res.returncode == 1, res.stdout
    assert "error TS2739" in res.stderr


def _case_a_test_stage_inside_mains_cap_passes_as_on_main(repo):
    _stub_picker(repo, "import time\ntime.sleep(20)\n" + _PICKER_CRLF)
    _advance_main(repo, "other.py")
    slow = _bash_stub(repo, "slow_pytest.sh", "sleep 33\n")
    return _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_TOTAL_BUDGET="160",
                PREMERGE_RERUN_TIMEOUT="40", PREMERGE_PYTEST_CMD=slow)


def test_a_test_stage_inside_mains_cap_passes_as_on_main(done):
    """Review of PR 2407 at d874c32dfc, P2: the tests get exactly the cap that main sets before
    the picker, and the picker takes its time from the rest. Budget 160 and re-runs of 40 s
    give main's cap about 77 s. The picker takes 20 s, so the old cap after it was 60 s. The
    two phases of the tests take 66 s: past the old cap, inside main's. Main passes, so this does."""
    _repo, res = done
    assert res.returncode == 0, res.stdout + res.stderr
    assert "PASS" in res.stdout
    assert "passed no verdict" not in res.stdout, "the tests got less than the cap of main"


def _case_a_picker_that_ignores_the_stop_is_killed_and_fails(repo):
    _stub_picker(repo, _PICKER_CRLF)
    _advance_main(repo, "other.py")
    py = _bash_stub(repo, "deaf.sh", "trap '' TERM\nsleep 60\n")
    return _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY=py, PREMERGE_PICKER_TIMEOUT="20",
                PREMERGE_PYTEST_CMD="false")


def test_a_picker_that_ignores_the_stop_is_killed_and_fails(done):
    """timeout -k ends with 137 when the child ignores TERM. The picker gave no verdict: FAIL."""
    _repo, res = done
    assert res.returncode == 1, res.stdout
    assert "the picker did not stop at its cap of 20 s, so it was killed (exit 137)" in res.stderr


def _case_an_npm_ci_that_the_budget_cut_fails(repo):
    _commit(repo, "workbench/control_plane/src/a.ts", "export const a = 1\n")
    _advance_main(repo, "workbench/control_plane/src/b.ts", "export const b = 2\n")
    bindir = repo.parent / "bin"
    bindir.mkdir()
    (bindir / "npm").write_text("#!/bin/bash\nsleep 100\n", encoding="utf-8")
    (bindir / "npm").chmod(0o755)
    return _run(repo, PREMERGE_TOTAL_BUDGET="275", PREMERGE_TSC_CMD="true",
                PATH=f"{bindir}{os.pathsep}{os.environ['PATH']}")


def test_an_npm_ci_that_the_budget_cut_fails(done):
    """No node_modules, so npm ci runs. Budget 275 leaves the type check about 73 s, and npm ci
    half of it, below its own 240 s. A fake npm that does not finish in that time FAILs."""
    _repo, res = done
    assert res.returncode == 1, res.stdout + res.stderr
    assert "npm ci had only" in res.stderr
