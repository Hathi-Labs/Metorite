"""CIV-33d (task 3074): no scanner test file costs more than 30 s in total.

``affected_tests.scanning_tests`` adds every scanner file to each selection
that holds a Python change. A scanner file is any file with one scan fence
that lists Python files. A large file with one slow scan fence therefore ran
on every pull request. The fix is to keep each scan fence in a small file
beside the large file.

The cost of a file is the sum of its entries in ``.test_durations``.
``OVER_BUDGET`` lists the files that exceed the budget and that no slice has
fixed yet. A listed file that falls under ``LEAVE_BELOW_S`` must leave the list,
so the list only shrinks. ``scripts/scanner_budget.py`` holds the budget and the
helpers. This file holds the list.

CIV-4e-1 (task 4495): both rules read the diff.

- A pull request fails when it edits a scanner file that costs more than the
  budget and is not listed. A new scanner has no timing at its own pull
  request. The next daily refresh catches it: ``refresh_test_durations.py``
  adds it to ``OVER_BUDGET`` and names it in the refresh PR body.
- A change to a listed file must remove that file when it is stale.
- A change to ``AUDIT_PATHS`` (this file or the shared module) is a full audit.
  Both rules then check every file.
- A refresh that changes only ``.test_durations`` checks no file here.

CIV-4e-1c (task 4671): both rules multiply their limit by ``DURATIONS_BASIS``,
the slowdown of the timings in ``.test_durations``. The daily refresh writes
it. So a run that is slower as a whole, as under pytest-xdist, flags no file.

``changed_paths`` reads the diff the way pr-check's ``changes`` job does. On the
merge ref of a pull request it is ``HEAD^1..HEAD``. The unit shard checks out
at depth 2 for that. Elsewhere it is the diff from ``origin/main``, which is
empty on main itself. On a pull request a git error fails the test. Elsewhere
it warns, prints the error to stderr, and checks no file.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import affected_tests  # noqa: E402
import scanner_budget  # noqa: E402
from scanner_budget import (  # noqa: E402
    AUDIT_PATHS,
    BUDGET_S,
    LEAVE_BELOW_S,
    PROBE_MIN_FILES,
    TEST_FILE,
    file_costs,
    over_budget,
    run_slowdown,
    scanner_files,
    stale_entries,
)

#: CIV-4e-1c. The slowdown of the timings in ``.test_durations`` against the
#: timings that ``BUDGET_S`` was set on. The daily refresh writes it. Do not
#: edit it by hand.
DURATIONS_BASIS: float = 1.0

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


def _durations() -> dict[str, float]:
    return json.loads((ROOT / ".test_durations").read_text(encoding="utf-8"))


_GIT_ERRORS = (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, IndexError)


class DiffUnknown(RuntimeError):
    """git gave no diff on the merge ref of a pull request."""


def _on_pull_request() -> bool:
    return os.environ.get("GITHUB_EVENT_NAME") == "pull_request"


def diff_base(root: Path = ROOT) -> str:
    """``HEAD^1`` on the merge ref of a pull request, as pr-check's ``changes``
    job reads it. Else ``origin/main``."""
    if not _on_pull_request():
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
    """The paths that this change adds or edits.

    On a pull request a git error raises ``DiffUnknown``, because the checkout
    has depth 2 and git must work. Elsewhere it warns, prints one line to
    stderr, and gives an empty set."""
    base = diff_base(root)
    try:
        return set(affected_tests.changed_files(base, root))
    except _GIT_ERRORS as exc:
        err = getattr(exc, "stderr", "") or ""
        msg = f"scanner budget: git gave no diff from {base}: {exc!r} {str(err).strip()}"
        if _on_pull_request():
            raise DiffUnknown(msg) from exc
        print(msg, file=sys.stderr)
        warnings.warn(msg + ". The budget checks no file.", stacklevel=2)
        return set()


def _judged(changed: set[str]) -> set[str]:
    """Show the changed set in the CI log (the warnings summary)."""
    shown = sorted(changed)
    more = f" and {len(shown) - 20} more" if len(shown) > 20 else ""
    warnings.warn(f"scanner budget judged {len(shown)} changed paths: {shown[:20]}{more}", stacklevel=2)
    return changed


def _audit(changed: set[str]) -> bool:
    return bool(changed & AUDIT_PATHS)


def new_over_budget(
    durations: dict[str, float], scanners: set[str], changed: set[str], basis: float = 1.0
) -> set[str]:
    """The scanner files over the budget that this change must fix and that
    ``OVER_BUDGET`` does not list. A full audit checks every scanner."""
    over = over_budget(durations, scanners, basis)
    return (over if _audit(changed) else over & changed) - set(OVER_BUDGET)


def stale_to_fix(durations: dict[str, float], changed: set[str], basis: float = 1.0) -> set[str]:
    """The stale entries that this change must remove. A full audit checks
    every entry. A change to a listed file checks that file."""
    stale = stale_entries(durations, set(OVER_BUDGET), basis)
    return stale if _audit(changed) else stale & changed


def test_no_new_scanner_file_costs_more_than_the_budget() -> None:
    durations, scanners = _durations(), scanner_files()
    limit = BUDGET_S * DURATIONS_BASIS
    over = new_over_budget(durations, scanners, _judged(changed_paths()), DURATIONS_BASIS)
    assert not over, (
        f"Scanner files over {limit:.1f} s ({BUDGET_S:.0f} s x DURATIONS_BASIS). Move the scan "
        f"fence into a small file beside it, or list the file in OVER_BUDGET with a task: {sorted(over)}"
    )
    rest = sorted(over_budget(durations, scanners, DURATIONS_BASIS) - set(OVER_BUDGET))
    if rest:
        warnings.warn(f"Scanner files over {limit:.1f} s that this change does not edit: {rest}", stacklevel=1)


def test_a_listed_file_that_is_back_under_the_budget_leaves_the_list() -> None:
    durations = _durations()
    leave = LEAVE_BELOW_S * DURATIONS_BASIS
    stale = sorted(stale_to_fix(durations, _judged(changed_paths()), DURATIONS_BASIS))
    assert not stale, (
        f"Remove these files from OVER_BUDGET, they cost less than {leave:.1f} s: {stale}"
    )
    rest = sorted(stale_entries(durations, set(OVER_BUDGET), DURATIONS_BASIS))
    if rest:
        warnings.warn(f"OVER_BUDGET lists files under {leave:.1f} s: {rest}", stacklevel=1)


def test_the_list_parses_the_way_the_refresh_reads_it() -> None:
    text = (ROOT / TEST_FILE).read_text(encoding="utf-8")
    assert scanner_budget.listed(text) == OVER_BUDGET
    assert scanner_budget.basis(text) == DURATIONS_BASIS > 0
    assert TEST_FILE == "tests/unit/test_scanner_budget.py" == Path(__file__).relative_to(ROOT).as_posix()


def test_a_timing_refresh_alone_never_asks_to_shrink_the_list() -> None:
    listed = next(iter(OVER_BUDGET))
    durations = {f"{listed}::t": 1.0}
    assert stale_to_fix(durations, {".test_durations"}) == set()
    assert stale_to_fix(durations, {listed}) == {listed}
    assert listed in stale_to_fix(durations, {TEST_FILE})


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
    assert file_costs(durations)["tests/unit/a.py"] == 31.0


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


def test_an_edit_of_the_budget_file_audits_every_scanner() -> None:
    durations = {"tests/unit/a.py::t": 45.0, "tests/unit/b.py::t": 45.0}
    scanners = {"tests/unit/a.py", "tests/unit/b.py"}
    for path in AUDIT_PATHS:
        assert new_over_budget(durations, scanners, {path}) == scanners


def _serial_run(n: int = 300) -> dict[str, float]:
    """A serial FULL run in small: n files of 5 s to 29.9 s, and one listed file."""
    run = {f"tests/unit/s{i}.py::t": 5.0 + (i % 250) / 10 for i in range(n)}
    run[f"{next(iter(OVER_BUDGET))}::t"] = 50.0
    return run


def test_a_uniform_xdist_slowdown_flags_no_scanner() -> None:
    # CIV-4e-1c. Under xdist -n 4 every test runs slower. On 2026-12-01 the
    # absolute rule flagged 13 scanners in run 46565190167, against 2 to 8 in
    # the serial runs of the same days. A uniform 2x slowdown must flag none.
    serial = _serial_run()
    xdist = {k: 2 * v for k, v in serial.items()}
    scanners = {k.partition("::")[0] for k in serial} - set(OVER_BUDGET)
    slowdown = run_slowdown(serial, xdist)
    assert slowdown == pytest.approx(2.0)
    assert len(over_budget(xdist, scanners)) > 100  # the old absolute rule
    assert over_budget(xdist, scanners, slowdown) == set()
    assert new_over_budget(xdist, scanners, {TEST_FILE}, slowdown) == set()
    # A listed file stays listed: 100 s at a basis of 2 is 50 s on the serial basis.
    assert stale_entries(xdist, set(OVER_BUDGET), slowdown) == {
        f for f in OVER_BUDGET if f"{f}::t" not in xdist
    }


def test_a_real_60_s_scanner_is_still_flagged_under_xdist() -> None:
    # The case of CIV-4e-1: a new scanner of 60 s (test_auto_revert.py, 61 s).
    serial = _serial_run()
    scanners = ({k.partition("::")[0] for k in serial} | {"tests/unit/slow.py"}) - set(OVER_BUDGET)
    for factor in (1.0, 1.69, 2.0):  # serial, run 46565190167, the fence case
        run = {k: factor * v for k, v in serial.items()} | {"tests/unit/slow.py::t": factor * 60.0}
        slowdown = run_slowdown(serial, run)
        assert slowdown == pytest.approx(factor)
        assert over_budget(run, scanners, slowdown) == {"tests/unit/slow.py"}, factor
        changed = {"tests/unit/slow.py"}
        assert new_over_budget(run, scanners, changed, slowdown) == {"tests/unit/slow.py"}


def test_a_file_that_grew_more_than_the_run_crosses() -> None:
    serial = _serial_run() | {"tests/unit/grew.py::t": 25.0}
    run = {k: 1.5 * v for k, v in serial.items()} | {"tests/unit/grew.py::t": 25.0 * 3}
    slowdown = run_slowdown(serial, run)
    assert slowdown == pytest.approx(1.5)
    assert "tests/unit/grew.py" in over_budget(run, {"tests/unit/grew.py"}, slowdown)


def test_too_few_probe_files_keep_the_basis() -> None:
    old = {f"tests/unit/p{i}.py::t": 10.0 for i in range(PROBE_MIN_FILES - 1)}
    assert run_slowdown(old, {k: 3 * v for k, v in old.items()}) == 1.0
    # Files under the probe floor do not count.
    old |= {f"tests/unit/q{i}.py::t": 1.0 for i in range(100)}
    assert run_slowdown(old, {k: 3 * v for k, v in old.items()}) == 1.0


def test_no_diff_off_a_pull_request_warns_and_checks_no_file(tmp_path: Path, monkeypatch, capsys) -> None:
    # Not a git checkout: git fails. Off a pull request, the test warns and checks nothing.
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    with pytest.warns(UserWarning, match="git gave no diff"):
        assert changed_paths(tmp_path) == set()
    assert "git gave no diff" in capsys.readouterr().err


def test_no_diff_on_a_pull_request_fails_closed(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    with pytest.raises(DiffUnknown, match="git gave no diff"):
        changed_paths(tmp_path)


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
    with pytest.warns(UserWarning, match="git gave no diff"):
        assert changed_paths(tmp_path) == set()


def test_the_unit_shard_keeps_both_parents_of_the_merge_ref() -> None:
    # At depth 1, HEAD^1 does not resolve, and the budget would fail on every pull request.
    import yaml

    jobs = yaml.safe_load((ROOT / ".github/workflows/pr-check.yml").read_text(encoding="utf-8"))["jobs"]
    checkout = jobs["test"]["steps"][0]
    assert "actions/checkout" in checkout.get("uses", ""), checkout
    assert checkout["with"]["fetch-depth"] == 2, checkout
