"""Fence for `scripts/affected_tests.py --quick`, the check before a push (task 2329).

From 2026-12-18 to 2026-12-24, 98 of 603 finished pr-check runs were red. The largest
group was cheap fences that read the source and want one line from the author. --quick
runs the cheapest files of the picker's own selection.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import affected_tests as sel  # noqa: E402

A, B, C = (f"tests/unit/test_{x}.py" for x in "abc")


def test_the_cheapest_files_run_and_the_rest_is_named() -> None:
    keep, left = sel.quick_selection([A, B, C], [], {A: 50.0, B: 1.0, C: 2.0}, budget=10)
    assert (keep, left) == ([B, C], [A])


def test_a_changed_test_file_always_runs() -> None:
    keep, left = sel.quick_selection([A, B, C], [A], {A: 50.0, B: 1.0, C: 2.0}, budget=10)
    assert A in keep and sorted(keep + left) == [A, B, C]


def test_a_file_with_no_record_runs() -> None:
    assert sel.quick_selection([A, B], [], {A: 99.0}, budget=10) == ([B], [A])


def _tree(tmp_path: Path) -> Path:
    d = tmp_path / "tests" / "unit"
    d.mkdir(parents=True)
    (d / "test_a.py").write_text("def test_1(): pass\n", encoding="utf-8")
    (d / "test_b.py").write_text(f"X = '{sel.R8_VARS[0]}'\n", encoding="utf-8")
    (tmp_path / ".test_durations").write_text(
        json.dumps({f"{A}::test_1": 1.5, f"{A}::test_2": 2.0, f"{B}::test_1": 1.0}), encoding="utf-8"
    )
    return tmp_path


def test_durations_are_summed_for_each_file(tmp_path: Path) -> None:
    assert sel.file_durations(_tree(tmp_path)) == {A: 3.5, B: 1.0}
    assert sel.file_durations(tmp_path / "none") == {}


def test_a_database_file_with_no_database_is_named_and_not_skipped_in_silence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _tree(tmp_path)
    for v in sel.R8_VARS:
        monkeypatch.delenv(v, raising=False)
    keep, left = sel.quick([], [A, B], [], root)
    assert (keep, left) == ([A], [B])
    assert "1 files need a database and did not run" in capsys.readouterr().out
    for v in sel.R8_VARS:
        monkeypatch.setenv(v, "postgresql://x")
    assert sel.quick([], [A, B], [], root) == ([A, B], [])


def test_a_full_diff_still_picks_the_cheap_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for v in sel.R8_VARS:
        monkeypatch.setenv(v, "postgresql://x")
    assert sel.quick(["uv.lock"], [], ["uv.lock"], _tree(tmp_path))[0] == [A, B]


def test_the_command_runs_the_quick_list_and_not_the_tree(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """FULL with --run takes the whole tree. With --quick it must take the list."""
    seen: dict = {}

    def fake(target: list[str], extra: list[str], args_file: Path) -> list[str]:
        seen.update(target=target, extra=extra)
        return ["true"]

    monkeypatch.setattr(sel, "pytest_command", fake)
    monkeypatch.setattr(sel, "local_selection", lambda changed, base: ([], ["uv.lock"], []))
    monkeypatch.setattr(sel, "changed_files", lambda base: ["uv.lock"])
    assert sel.main(["--quick", "--run", "--dry-run"]) == 0
    assert str(sel.TESTS) not in seen["target"]
    assert "tests/unit/test_flag_doc_sorted.py" in seen["target"]
    assert seen["extra"][:2] == ["-n", str(sel.QUICK_WORKERS)]
    assert "FULL" not in capsys.readouterr().out


def test_the_cheap_fences_that_went_red_most_fit_in_the_budget() -> None:
    """On a FULL diff, the worst case for the budget. These were red on 6 to 11 runs."""
    tree = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / sel.TESTS).rglob("test_*.py"))
    keep, _ = sel.quick_selection(tree, [], sel.file_durations())
    for name in ("flag_doc_sorted", "sort_fence_lists", "integration_kinds_chat_reach", "flag_registry"):
        assert f"tests/unit/test_{name}.py" in keep, name
