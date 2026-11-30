"""CIV-33d (task 3074): no scanner test file costs more than 30 s in total.

``affected_tests.scanning_tests`` adds every scanner file to each selection
that holds a Python change. A scanner file is any file with one scan fence
that lists Python files. A large file with one slow scan fence therefore ran
on every pull request. The fix is to keep each scan fence in a small file
beside the large file. This test blocks a new slow scanner.

The cost of a file is the sum of its entries in ``.test_durations``.
``OVER_BUDGET`` lists the files that exceed the budget today and that no
slice has fixed yet. A listed file that falls under ``LEAVE_BELOW_S`` fails
this test, so the list only shrinks. The gap between 20 s and 30 s stops a
file near the line from turning main red at each timing refresh.

CIV-4e-1 (task 4495): the budget binds only a scanner file that the diff adds
or changes. A timing refresh changes ``.test_durations`` and no scanner file,
so new timings alone never fail it. A file that a pull request edits, and that
costs more than the budget, still fails. ``changed_paths`` reads the diff the
way pr-check's ``changes`` job does. On the merge ref of a pull request it is
``HEAD^1..HEAD``, and the unit shard checks out at depth 2 for that. Elsewhere
it is the diff from ``origin/main``, which is empty on main itself. When git
cannot give a diff, the set is empty, so the test checks no file. The rule
that the list only shrinks reads the same diff. A change to this file, or to a
listed file, must remove the stale entries that it reaches.
"""

from __future__ import annotations

import functools
import json
import os
import subprocess
import sys
import warnings
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import affected_tests  # noqa: E402

BUDGET_S = 30.0
#: A listed file must leave the list only below this cost. The margin
#: absorbs the normal drift between two timing refreshes.
LEAVE_BELOW_S = 20.0

#: Scanner files over the budget, dated 2026-11-13. Each names its task.
#: ``test_affected_tests.py`` waits for CIV-33c-1 (PR 2205) to merge.
OVER_BUDGET: dict[str, str] = {
    "tests/unit/test_affected_tests.py": "task 3074, follow-up after PR 2205 (CIV-33c-1)",
    "tests/unit/test_data_engine.py": "task 3074, tmp-dir listings in many tests",
    "tests/unit/test_agent_run_exclusive.py": "task 3074, f-string migration globs",
    "tests/unit/test_no_person_present.py": "task 3074, every test is a scan",
    "tests/unit/test_flag_reload.py": "task 3074, every test is a scan",
    "tests/unit/test_email_self_reader_tenant_fence.py": "task 3074, every test is a scan",
    # Over the budget in the refresh of 2026-11-19 (CIV-33b). Each needs its scan fence in a small file.
    "tests/unit/test_auto_revert.py": "task 3074, dated 2026-11-19, 61 s",
    "tests/unit/test_merge_bot.py": "task 3074, dated 2026-11-19, 36 s",
    # Over the budget in the refresh of 2026-11-26 (CIV-33b).
    "tests/unit/test_credential_tenant_threading.py": "task 4037, dated 2026-11-26, 33 s",
    "tests/unit/test_service_identity_and_webhook_auth.py": "task 4037, dated 2026-11-26, 39 s",
}


def file_costs(durations: dict[str, float]) -> dict[str, float]:
    cost: dict[str, float] = defaultdict(float)
    for key, seconds in durations.items():
        cost[key.partition("::")[0]] += seconds
    return cost


@functools.cache
def _scanner_files_cached(root: Path) -> frozenset[str]:
    tests = affected_tests._texts(sorted((root / "tests" / "unit").glob("test_*.py")), root)
    return frozenset(affected_tests.scanning_tests(tests))


def scanner_files(root: Path = ROOT) -> set[str]:
    return set(_scanner_files_cached(root))


def over_budget(durations: dict[str, float], scanners: set[str]) -> set[str]:
    cost = file_costs(durations)
    return {f for f in scanners if cost[f] > BUDGET_S}


def _durations() -> dict[str, float]:
    return json.loads((ROOT / ".test_durations").read_text(encoding="utf-8"))


_GIT_ERRORS = (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, IndexError)


def diff_base(root: Path = ROOT) -> str:
    """``HEAD^1`` on the merge ref of a pull request, as pr-check's ``changes``
    job reads it. Else ``origin/main``."""
    if os.environ.get("GITHUB_EVENT_NAME") != "pull_request":
        return "origin/main"
    try:
        subprocess.run(
            ["git", "rev-parse", "-q", "--verify", "HEAD^2"],
            cwd=root, capture_output=True, check=True, timeout=60,
        )
    except _GIT_ERRORS:
        return "origin/main"
    return "HEAD^1"


def changed_paths(root: Path = ROOT) -> set[str]:
    """The paths that this change adds or edits. Empty when git cannot say."""
    try:
        return set(affected_tests.changed_files(diff_base(root), root))
    except _GIT_ERRORS:
        return set()


def new_over_budget(durations: dict[str, float], scanners: set[str], changed: set[str]) -> set[str]:
    """The changed scanner files over the budget that ``OVER_BUDGET`` does not list."""
    return (over_budget(durations, scanners) & changed) - set(OVER_BUDGET)


def test_no_new_scanner_file_costs_more_than_the_budget() -> None:
    durations, scanners = _durations(), scanner_files()
    over = new_over_budget(durations, scanners, changed_paths())
    assert not over, (
        f"Scanner files over {BUDGET_S:.0f} s. Move the scan fence into a small file "
        f"beside it, or list the file in OVER_BUDGET with a task: {sorted(over)}"
    )
    rest = sorted(over_budget(durations, scanners) - set(OVER_BUDGET))
    if rest:
        warnings.warn(f"Scanner files over {BUDGET_S:.0f} s that this change does not edit: {rest}", stacklevel=1)


def stale_entries(durations: dict[str, float], listed: set[str]) -> set[str]:
    cost = file_costs(durations)
    return {f for f in listed if cost[f] < LEAVE_BELOW_S}


THIS_FILE = "tests/unit/test_scanner_budget.py"


def stale_to_fix(durations: dict[str, float], changed: set[str]) -> set[str]:
    """CIV-4e-1. The stale entries that this change must remove. A change to
    this file must remove every one. A change to a listed file must remove that
    file. A timing refresh changes neither, so it never fails here."""
    stale = stale_entries(durations, set(OVER_BUDGET))
    return stale if THIS_FILE in changed else stale & changed


def test_a_listed_file_that_is_back_under_the_budget_leaves_the_list() -> None:
    durations = _durations()
    stale = sorted(stale_to_fix(durations, changed_paths()))
    assert not stale, (
        f"Remove these files from OVER_BUDGET, they cost less than {LEAVE_BELOW_S:.0f} s: {stale}"
    )
    rest = sorted(stale_entries(durations, set(OVER_BUDGET)))
    if rest:
        warnings.warn(f"OVER_BUDGET lists files under {LEAVE_BELOW_S:.0f} s: {rest}", stacklevel=1)


def test_a_timing_refresh_alone_never_asks_to_shrink_the_list() -> None:
    listed = next(iter(OVER_BUDGET))
    durations = {f"{listed}::t": 1.0}
    assert stale_to_fix(durations, {".test_durations"}) == set()
    assert stale_to_fix(durations, {listed}) == {listed}
    assert listed in stale_to_fix(durations, {THIS_FILE})


def test_a_listed_file_near_the_budget_stays_listed() -> None:
    durations = {"tests/unit/a.py::t": 28.0, "tests/unit/b.py::t": 19.0}
    assert stale_entries(durations, {"tests/unit/a.py", "tests/unit/b.py"}) == {"tests/unit/b.py"}


def test_every_listed_file_exists_and_names_a_task() -> None:
    for name, why in OVER_BUDGET.items():
        assert (ROOT / name).is_file(), name
        assert "task " in why, name


def test_the_check_counts_a_file_over_the_budget() -> None:
    durations = {"tests/unit/a.py::t1": 20.0, "tests/unit/a.py::t2": 11.0, "tests/unit/b.py::t": 5.0}
    scanners = {"tests/unit/a.py", "tests/unit/b.py"}
    assert over_budget(durations, scanners) == {"tests/unit/a.py"}
    assert over_budget(durations, {"tests/unit/b.py"}) == set()


def test_a_timing_refresh_alone_passes() -> None:
    # A refresh PR changes only .test_durations. A scanner over the budget is not in the diff.
    durations = {"tests/unit/a.py::t": 45.0}
    assert new_over_budget(durations, {"tests/unit/a.py"}, {".test_durations"}) == set()


def test_a_changed_scanner_over_the_budget_fails() -> None:
    durations = {"tests/unit/a.py::t": 45.0, "tests/unit/b.py::t": 45.0}
    changed = {".test_durations", "tests/unit/a.py"}
    assert new_over_budget(durations, {"tests/unit/a.py", "tests/unit/b.py"}, changed) == {"tests/unit/a.py"}
    listed = next(iter(OVER_BUDGET))
    assert new_over_budget({f"{listed}::t": 99.0}, {listed}, {listed}) == set()


def test_no_diff_checks_no_file(tmp_path: Path) -> None:
    # Not a git checkout: git fails, so the set is empty and nothing is checked.
    assert changed_paths(tmp_path) == set()


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
        cwd=root, capture_output=True, check=True, timeout=60,
    )


def test_a_pull_request_merge_ref_reads_only_its_own_change(tmp_path: Path, monkeypatch) -> None:
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "base.txt").write_text("1", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "switch", "-q", "-c", "pr")
    (tmp_path / "pr.txt").write_text("1", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "pr")
    _git(tmp_path, "switch", "-q", "main")
    (tmp_path / "main.txt").write_text("1", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "main moved")
    # The merge ref of pr-check: the first parent is main, the second is the PR head.
    _git(tmp_path, "merge", "-q", "--no-ff", "-m", "merge", "pr")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    assert diff_base(tmp_path) == "HEAD^1"
    assert changed_paths(tmp_path) == {"pr.txt"}
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    assert diff_base(tmp_path) == "origin/main"
    assert changed_paths(tmp_path) == set()


def test_the_unit_shard_keeps_both_parents_of_the_merge_ref() -> None:
    # At depth 1, HEAD^1 does not resolve. changed_paths is then empty, and the budget checks no file.
    import yaml

    jobs = yaml.safe_load((ROOT / ".github/workflows/pr-check.yml").read_text(encoding="utf-8"))["jobs"]
    checkout = jobs["test"]["steps"][0]
    assert "actions/checkout" in checkout.get("uses", ""), checkout
    assert checkout["with"]["fetch-depth"] == 2, checkout
