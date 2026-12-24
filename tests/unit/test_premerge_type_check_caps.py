"""`scripts/premerge.sh`: what a time limit does to the type check and its baseline.

These cases wait for real, so they have their own file (task 5747). One file
runs in one worker. The helpers and the short cases are in test_premerge.py.
"""
from __future__ import annotations

import pytest

from tests.unit.test_premerge import (
    _frontend_pair,
    _run,
    pytestmark,  # noqa: F401
    repo,  # noqa: F401
)


@pytest.mark.timeout(300)
def test_a_type_check_that_the_budget_cut_fails(repo):  # noqa: F811
    """Main gives tsc its full 300 s. A run that hits a cap the budget cut below that could
    have blocked on main, so it FAILs. Budget 270 and reserve 200 give the merged run about 68 s."""
    _frontend_pair(repo)
    res = _run(repo, PREMERGE_TOTAL_BUDGET="270", PREMERGE_RESERVE="200", PREMERGE_TSC_CMD="sleep 120")
    assert res.returncode == 1, res.stdout
    assert "the type check of the merge result had only" in res.stderr
    assert "stage type check:" in res.stdout


@pytest.mark.timeout(300)
def test_a_baseline_that_the_budget_cut_fails(repo):  # noqa: F811
    """The merged tsc takes 32 s and reports an error. With budget 70 and no reserve, under 20 s
    are left for the baseline on main, so it cannot give a verdict there. Main gives it 300 s."""
    _frontend_pair(repo)
    cmd = ('if [ -f src/a.ts ]; then sleep 32; echo "src/a.ts(1,1): error TS2322: boom"; exit 1; fi; '
           'sleep 100')
    res = _run(repo, PREMERGE_TOTAL_BUDGET="70", PREMERGE_RESERVE="0", PREMERGE_TSC_CMD=cmd)
    assert res.returncode == 1, res.stdout
    assert "the type check of origin/main alone had only" in res.stderr


@pytest.mark.timeout(300)
def test_a_long_merged_type_check_leaves_the_baseline_enough_time(repo):  # noqa: F811
    """Review of PR 2407 at e349723573, P1: the merged tsc spent the budget down to
    PREMERGE_RESERVE, the baseline got the same cap minus RESERVE, said UNPROVEN, and a type
    error that only the merge has passed with exit 0. A FAIL needs no later stage, so the
    baseline keeps only 20 s. Budget 270 and reserve 200 give the merged run about 70 s. It
    takes 52 s, so the old baseline cap is under 20 s and the new one is about 190 s."""
    _frontend_pair(repo)
    cmd = ('if [ -f src/a.ts ] && [ -f src/b.ts ]; then sleep 52; '
           'echo "src/a.ts(3,5): error TS2739: Type is missing the property layout"; exit 1; fi')
    res = _run(repo, PREMERGE_TOTAL_BUDGET="270", PREMERGE_RESERVE="200", PREMERGE_TSC_CMD=cmd)
    assert "type check on the merge result" in res.stdout, res.stdout
    assert res.returncode == 1, res.stdout
    assert "error TS2739" in res.stderr
