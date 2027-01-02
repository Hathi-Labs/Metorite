"""CIV-33d (task 3074): no scanner test file costs more than ``BUDGET_S`` in total.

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

CIV-4e-1c (task 4671): both rules multiply their limit by the basis of
``.test_durations``: its median slowdown against the fixed anchor
``scripts/scanner_budget_anchor.json`` (``scanner_budget.durations_basis``).
So a run that is slower as a whole, as under pytest-xdist, flags no file. A
change to the anchor is a full audit.

``changed_paths`` reads the diff the way pr-check's ``changes`` job does. On the
merge ref of a pull request it is ``HEAD^1..HEAD``. The unit shard checks out
at depth 2 for that. Elsewhere it is the diff from ``origin/main``, which is
empty on main itself. On a pull request a git error fails the test. Elsewhere
it warns, prints the error to stderr, and checks no file.
"""

from __future__ import annotations

import json
import os
import random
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
    ANCHOR_FILE,
    AUDIT_PATHS,
    BASIS_BAND,
    BUDGET_S,
    LEAVE_BELOW_S,
    PROBE_MIN_FILES,
    PROBE_MIN_S,
    TEST_FILE,
    BasisError,
    durations_basis,
    file_costs,
    load_anchor,
    make_anchor,
    over_budget,
    scanner_files,
    stale_entries,
)

#: Scanner files over the budget, dated 2026-11-13. Each names its task.
#: ``test_affected_tests.py`` waits for CIV-33c-1 (PR 2205) to merge.
OVER_BUDGET: dict[str, str] = {
    "tests/unit/test_affected_tests.py": "task 3074, follow-up after PR 2205 (CIV-33c-1)",
    "tests/unit/test_data_engine.py": "task 3074, tmp-dir listings in many tests",
    "tests/unit/test_no_person_present.py": "task 3074, every test is a scan",
    "tests/unit/test_flag_reload.py": "task 3074, every test is a scan",
    "tests/unit/test_email_self_reader_tenant_fence.py": "task 3074, every test is a scan",
    # Over the budget in the refresh of 2026-11-19 (CIV-33b). Each needs its scan fence in a small file.
    "tests/unit/test_auto_revert.py": "task 3074, dated 2026-11-19, 61 s",
    "tests/unit/test_merge_bot.py": "task 3074, dated 2026-11-19, 36 s",
    # Over the budget in the refresh of 2026-11-26 (CIV-33b).
    # Over the budget in the refresh of 2026-12-01 (CIV-4e-1).
    "tests/unit/test_aroh_sql_test_script.py": "task 4495, new in the refresh of 2026-12-01, 41 s",
    "tests/unit/test_fold_keeps_frames_whole.py": "task 4495, new in the refresh of 2026-12-01, 43 s",
    # Over the budget in the refresh of 2026-12-03 (CIV-4e-1).
    # Over the budget in the refresh of 2026-12-04 (CIV-4e-1).
    "tests/unit/test_background_ai_member.py": "task 4495, new in the refresh of 2026-12-04, 64 s",
    "tests/unit/test_router_schema_budget.py": "task 4495, new in the refresh of 2026-12-04, 67 s",
    "tests/unit/test_run_member_address.py": "task 4495, new in the refresh of 2026-12-04, 60 s",
    # Over the budget in the refresh of 2026-12-13 (CIV-4e-1).
    "tests/unit/test_brand_backend.py": "task 4495, new in the refresh of 2026-12-13, 69 s",
    "tests/unit/test_mail_text_linear.py": "task 4495, new in the refresh of 2026-12-13, 83 s",
    "tests/unit/test_r8_shared_base_replay.py": "task 4495, new in the refresh of 2026-12-13, 75 s",
    "tests/unit/test_tenant_redis.py": "task 4495, new in the refresh of 2026-12-13, 68 s",
    # Over the budget in the refresh of 2026-12-17 (CIV-4e-1).
    "tests/unit/test_flag_flip.py": "task 4495, new in the refresh of 2026-12-17, 80 s",
    "tests/unit/test_r8_owner_parity_static.py": "task 4495, new in the refresh of 2026-12-17, 62 s",
    # Over the budget in the refresh of 2026-12-21 (CIV-4e-1).
    # Over the budget in the refresh of 2026-12-22 (CIV-4e-1).
    "tests/unit/test_box_connect_served.py": "task 4495, new in the refresh of 2026-12-22, 56 s",
    # Over the budget in the refresh of 2026-12-23 (CIV-4e-1).
    "tests/unit/test_attachment_ocr_allow_list.py": "task 4495, new in the refresh of 2026-12-23, 58 s",
    # Over the budget in the refresh of 2026-12-24 (CIV-4e-1).
    "tests/unit/test_affected_tests_real_tree.py": "task 4495, new in the refresh of 2026-12-24, 104 s",
    "tests/unit/test_email_insights_store.py": "task 4495, new in the refresh of 2026-12-24, 57 s",
    # Over the budget in the refresh of 2026-12-25 (CIV-4e-1).
    "tests/unit/test_email_html_hot_only.py": "task 4495, new in the refresh of 2026-12-25, 54 s",
    "tests/unit/test_heavy_sh.py": "task 4495, new in the refresh of 2026-12-25, 54 s",
    "tests/unit/test_studio_workflow_write_r8.py": "task 4495, new in the refresh of 2026-12-25, 58 s",
    # Over the budget in the refresh of 2026-12-26 (CIV-4e-1).
    "tests/unit/test_idle_work.py": "task 4495, new in the refresh of 2026-12-26, 51 s",
    # Over the budget in the refresh of 2027-01-02 (CIV-4e-1).
    "tests/unit/test_aroh_github_app.py": "task 4495, new in the refresh of 2027-01-02, 72 s",
    "tests/unit/test_aroh_map_routes.py": "task 4495, new in the refresh of 2027-01-02, 115 s",
    "tests/unit/test_child_env_seam.py": "task 4495, new in the refresh of 2027-01-02, 75 s",
    "tests/unit/test_email_mailbox_purge_durable.py": "task 4495, new in the refresh of 2027-01-02, 51 s",
    "tests/unit/test_email_signature_resolver.py": "task 4495, new in the refresh of 2027-01-02, 52 s",
    "tests/unit/test_pm_change_log_writers.py": "task 4495, new in the refresh of 2027-01-02, 72 s",
    "tests/unit/test_workflow_runs_record_link.py": "task 4495, new in the refresh of 2027-01-02, 53 s",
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


def _basis(durations: dict[str, float]) -> float:
    """The basis of the tree's timings. It fails loud (``BasisError``)."""
    return durations_basis(durations, load_anchor(ROOT))


def test_no_new_scanner_file_costs_more_than_the_budget() -> None:
    durations, scanners = _durations(), scanner_files()
    basis = _basis(durations)
    limit = BUDGET_S * basis
    over = new_over_budget(durations, scanners, _judged(changed_paths()), basis)
    assert not over, (
        f"Scanner files over {limit:.1f} s ({BUDGET_S:.0f} s x the basis {basis}). Move the scan "
        f"fence into a small file beside it, or list the file in OVER_BUDGET with a task: {sorted(over)}"
    )
    rest = sorted(over_budget(durations, scanners, basis) - set(OVER_BUDGET))
    if rest:
        warnings.warn(f"Scanner files over {limit:.1f} s that this change does not edit: {rest}", stacklevel=1)


def test_a_listed_file_that_is_back_under_the_budget_leaves_the_list() -> None:
    durations = _durations()
    basis = _basis(durations)
    leave = LEAVE_BELOW_S * basis
    stale = sorted(stale_to_fix(durations, _judged(changed_paths()), basis))
    assert not stale, (
        f"Remove these files from OVER_BUDGET, they cost less than {leave:.1f} s: {stale}"
    )
    rest = sorted(stale_entries(durations, set(OVER_BUDGET), basis))
    if rest:
        warnings.warn(f"OVER_BUDGET lists files under {leave:.1f} s: {rest}", stacklevel=1)


def test_the_list_parses_the_way_the_refresh_reads_it() -> None:
    text = (ROOT / TEST_FILE).read_text(encoding="utf-8")
    assert scanner_budget.listed(text) == OVER_BUDGET
    assert TEST_FILE == "tests/unit/test_scanner_budget.py" == Path(__file__).relative_to(ROOT).as_posix()


def test_a_timing_refresh_alone_never_asks_to_shrink_the_list() -> None:
    listed = next(iter(OVER_BUDGET))
    durations = {f"{listed}::t": 1.0}
    assert stale_to_fix(durations, {".test_durations"}) == set()
    assert stale_to_fix(durations, {listed}) == {listed}
    assert listed in stale_to_fix(durations, {TEST_FILE})


def test_a_listed_file_near_the_budget_stays_listed() -> None:
    durations = {"tests/unit/a.py::t": 47.0, "tests/unit/b.py::t": 32.0}
    assert stale_entries(durations, {"tests/unit/a.py", "tests/unit/b.py"}) == {"tests/unit/b.py"}


def test_every_listed_file_exists_and_names_a_task() -> None:
    for name, why in OVER_BUDGET.items():
        assert (ROOT / name).is_file(), name
        assert "task " in why, name


def test_the_check_counts_a_file_over_the_budget() -> None:
    durations = {"tests/unit/a.py::t1": 40.0, "tests/unit/a.py::t2": 11.0, "tests/unit/b.py::t": 5.0}
    scanners = {"tests/unit/a.py", "tests/unit/b.py"}
    assert over_budget(durations, scanners) == {"tests/unit/a.py"}
    assert over_budget(durations, {"tests/unit/b.py"}) == set()
    assert file_costs(durations)["tests/unit/a.py"] == 51.0


def test_a_timing_refresh_alone_passes() -> None:
    # A refresh PR changes only .test_durations. A scanner over the budget is not in the diff.
    durations = {"tests/unit/a.py::t": 45.0}
    assert new_over_budget(durations, {"tests/unit/a.py"}, {".test_durations"}) == set()


def test_a_changed_scanner_over_the_budget_fails() -> None:
    durations = {"tests/unit/a.py::t": 75.0, "tests/unit/b.py::t": 75.0}
    changed = {".test_durations", "tests/unit/a.py"}
    assert new_over_budget(durations, {"tests/unit/a.py", "tests/unit/b.py"}, changed) == {"tests/unit/a.py"}
    listed = next(iter(OVER_BUDGET))
    assert new_over_budget({f"{listed}::t": 99.0}, {listed}, {listed}) == set()


def test_an_edit_of_the_budget_file_audits_every_scanner() -> None:
    durations = {"tests/unit/a.py::t": 75.0, "tests/unit/b.py::t": 75.0}
    scanners = {"tests/unit/a.py", "tests/unit/b.py"}
    for path in AUDIT_PATHS:
        assert new_over_budget(durations, scanners, {path}) == scanners


def test_the_anchor_is_audited_and_names_its_source() -> None:
    # CIV-4e-1c. A change to the anchor moves every limit, so it is a full audit.
    assert ANCHOR_FILE == "scripts/scanner_budget_anchor.json" and ANCHOR_FILE in AUDIT_PATHS
    data = json.loads((ROOT / ANCHOR_FILE).read_text(encoding="utf-8"))
    assert "merged PR" in data["source"] and "run" in data["source"].lower()
    assert data["min_s"] == PROBE_MIN_S
    anchor = load_anchor(ROOT)
    assert len(anchor) >= 2 * PROBE_MIN_FILES
    assert min(anchor.values()) >= PROBE_MIN_S


#: Real-shaped noise. On 2026-12-01 one file ran 23 s to 49 s across 19 serial
#: runs (test_idle_work.py). So each file gets its own log-normal factor, and
#: one file in 20 an outlier of 0.3x to 2.5x.
_SIGMA = 0.2


def _true_costs(n: int = 300, seed: int = 7) -> dict[str, float]:
    rnd = random.Random(seed)
    return {f"tests/unit/s{i}.py": round(2 ** rnd.uniform(0, 5.5), 3) for i in range(n)}


def _noisy_run(true: dict[str, float], speed: float, seed: int) -> dict[str, float]:
    rnd = random.Random(seed)
    out = {}
    for f, c in true.items():
        k = rnd.lognormvariate(0, _SIGMA)
        if rnd.random() < 0.05:
            k *= rnd.choice((0.3, 2.5))
        out[f"{f}::t"] = round(speed * c * k, 3)
    return out


def _anchor(true: dict[str, float]) -> dict[str, float]:
    return make_anchor([_noisy_run(true, 1.0, seed) for seed in range(100, 105)])


def test_a_uniform_xdist_slowdown_flags_no_scanner() -> None:
    # CIV-4e-1c. Under xdist -n 4 every test runs slower. On 2026-12-01 the
    # absolute rule flagged 13 scanners in run 46565190167, against 5 to 13 in
    # the serial runs of the same days. A noisy 2x run flags no small scanner.
    true = _true_costs()
    anchor = _anchor(true)
    scanners = {f for f, c in true.items() if 25.0 <= c <= 42.0}
    serial, xdist = _noisy_run(true, 1.0, seed=1), _noisy_run(true, 2.0, seed=1)
    basis = durations_basis(xdist, anchor)
    assert basis == pytest.approx(2.0, rel=0.1)
    # The noise of a serial run flags a few files near the limit. The same draw
    # at 2x flags about as many: the two bases are not exactly 2 apart, so a
    # file at the limit can move. The absolute rule flags nearly all.
    noise = over_budget(serial, scanners, durations_basis(serial, anchor))
    flagged = over_budget(xdist, scanners, basis)
    assert len(noise) < len(scanners) // 4 and len(flagged) <= len(noise) + 2
    assert len(over_budget(xdist, scanners)) > len(scanners) // 2
    assert new_over_budget(xdist, scanners, {TEST_FILE}, basis) == flagged


def test_a_real_slow_scanner_is_still_flagged_under_xdist() -> None:
    # The case of CIV-4e-1: a new slow scanner (test_auto_revert.py, 61 s serial).
    # It has no anchor cost, so it does not move the basis.
    true = _true_costs()
    anchor = _anchor(true)
    for speed in (1.0, 1.35, 2.0):  # serial, run 46565190167, the fence case
        run = _noisy_run(true, speed, seed=2) | {"tests/unit/slow.py::t": speed * 100.0}
        basis = durations_basis(run, anchor)
        assert basis == pytest.approx(speed, rel=0.1), speed
        assert "tests/unit/slow.py" in over_budget(run, {"tests/unit/slow.py"}, basis), speed
        changed = {"tests/unit/slow.py"}
        assert new_over_budget(run, {"tests/unit/slow.py"}, changed, basis) == changed


def test_a_file_that_grew_more_than_the_run_crosses() -> None:
    true = _true_costs()
    anchor = _anchor(true)
    run = _noisy_run(true, 1.5, seed=3) | {"tests/unit/grew.py::t": 25.0 * 1.5 * 3}
    basis = durations_basis(run, anchor)
    assert "tests/unit/grew.py" in over_budget(run, {"tests/unit/grew.py"}, basis)


def test_the_basis_is_never_under_one() -> None:
    # A run faster than the anchor keeps the limit at BUDGET_S, the rule of CIV-4e-1.
    true = _true_costs()
    run = _noisy_run(true, 0.8, seed=4)
    assert durations_basis(run, _anchor(true)) == 1.0


def test_a_serial_run_passes_the_band_and_a_halved_file_does_not() -> None:
    # CIV-4e-1d. Against the xdist anchor a serial run reads about 0.6. A hand
    # edit that halves the file reads 0.5, and it must never be a quiet green.
    anchor = _anchor(_true_costs())
    assert durations_basis({f"{f}::t": 0.6 * c for f, c in anchor.items()}, anchor) == 1.0
    with pytest.raises(BasisError, match="outside"):
        durations_basis({f"{f}::t": 0.5 * c for f, c in anchor.items()}, anchor)


def test_a_basis_outside_the_band_fails_loud() -> None:
    true = _true_costs()
    anchor = _anchor(true)
    lo, hi = BASIS_BAND
    for speed in (lo * 0.8, hi * 1.3):
        with pytest.raises(BasisError, match="outside"):
            durations_basis(_noisy_run(true, speed, seed=5), anchor)
    # The anchor files select the probe set, so files under PROBE_MIN_S never count.
    few = {f"{f}::t": c for f, c in list(anchor.items())[: PROBE_MIN_FILES - 1]}
    with pytest.raises(BasisError, match="Re-anchor"):
        durations_basis(few, anchor)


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
