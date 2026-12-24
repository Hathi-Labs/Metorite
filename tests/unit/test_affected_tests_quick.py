"""Fence for `scripts/affected_tests.py --quick`, the check before a push, and for its
list `tests/red_fences.txt` that scripts/red_fences.py writes (task 2329)."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import affected_tests as sel  # noqa: E402
import red_fences as red  # noqa: E402

A, B, C = (f"tests/unit/test_{x}.py" for x in "abc")
TODAY = dt.date(2026, 12, 24)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    d = tmp_path / "tests" / "unit"
    d.mkdir(parents=True)
    (tmp_path / A).write_text("def test_1(): pass\n", encoding="utf-8")
    (tmp_path / B).write_text(f"X = '{sel.R8_VARS[0]}'\n", encoding="utf-8")
    (tmp_path / C).write_text("def test_1(): pass\n", encoding="utf-8")
    (tmp_path / "tests" / "red_fences.txt").write_text(
        f"# a comment line\n2026-12-23 {A}\n2026-12-23 {B}\n2026-12-20 tests/unit/test_gone.py\n", encoding="utf-8"
    )
    return tmp_path


def test_quick_takes_the_changed_tests_and_the_list(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for v in sel.R8_VARS:
        monkeypatch.setenv(v, "postgresql://x")
    monkeypatch.setenv("R8_REDIS_URL", "redis://x/1")
    assert sel.quick_selection([C, "docs/x.md", "tests/unit/_helper.py"], tree) == ([A, B, C], [])


def test_a_database_file_runs_and_is_named_with_no_database(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """It can hold tests that need no database, so it runs. A skip is no check, so it is named."""
    for v in sel.R8_VARS:
        monkeypatch.delenv(v, raising=False)
    assert sel.quick_selection([C], tree) == ([A, B, C], [B])


def test_a_file_that_needs_redis_is_named_when_only_the_database_is_there(
    tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Task 1856 put the Redis suites in the R8 list. With a database alone they still skip."""
    for v in sel.R8_VARS:
        monkeypatch.setenv(v, "postgresql://x")
    for v in ("R8_REDIS_URL", *sel.R8_REDIS_VARS):
        monkeypatch.delenv(v, raising=False)
    (tree / A).write_text(f"X = '{sel.R8_REDIS_VARS[0]}'\n", encoding="utf-8")
    link = next(v for v in sel.R8_REDIS_VARS if v.startswith("LINK"))  # in full, it puts this file in the list
    (tree / C).write_text(f"X = '{link}'\n", encoding="utf-8")
    assert sel.quick_selection([C], tree)[1] == [A, C]
    monkeypatch.setenv("R8_REDIS_URL", "redis://x/1")  # it fills each one but the link one
    assert sel.quick_selection([C], tree)[1] == [C]


def test_the_command_runs_the_list_with_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}

    def fake(target: list[str], extra: list[str], args_file: Path) -> list[str]:
        seen.update(target=target, extra=extra)
        return ["true"]

    monkeypatch.setattr(sel, "pytest_command", fake)
    # A change of uv.lock makes the full selection run the whole tree. --quick must not.
    monkeypatch.setattr(sel, "changed_files", lambda base: ["uv.lock"])
    assert sel.main(["--quick", "--run", "--dry-run"]) == 0
    assert str(sel.TESTS) not in seen["target"]
    assert "tests/unit/test_flag_doc_sorted.py" in seen["target"]
    assert seen["extra"][:4] == ["-n", str(sel.QUICK_WORKERS), "--dist", "loadfile"]


def test_a_worker_count_of_the_caller_keeps_the_file_split() -> None:
    assert sel.quick_plan([], ["-n8"])[1] == ["--dist", "loadfile", "-n8"]


@pytest.mark.parametrize("argv", [["--", "-x"], ["-n", "0"], ["scripts/x.py"]])
def test_quick_refuses_a_loose_value(argv: list[str], capsys: pytest.CaptureFixture) -> None:
    """It would replace the git diff, and the changed tests would not run with no word of it."""
    with pytest.raises(SystemExit) as stop:
        sel.main(["--quick", "--run", "--dry-run", *argv])
    assert stop.value.code == 2
    assert "--quick reads the git diff" in capsys.readouterr().err


def test_the_merge_keeps_the_newest_day_and_drops_old_slow_and_deleted_files(tree: Path) -> None:
    old = {A: "2026-12-10", B: "2026-11-01", "tests/unit/test_gone.py": "2026-12-23"}
    new = {A: "2026-12-23", C: "2026-12-23"}
    assert red.merge(old, new, TODAY, {C: 99.0}, tree) == {A: "2026-12-23"}
    assert red.merge({A: "2026-12-23"}, {A: "2026-12-01"}, TODAY, {}, tree) == {A: "2026-12-23"}


def test_a_junit_file_gives_its_red_files(tmp_path: Path) -> None:
    x = tmp_path / "j.xml"
    x.write_text(
        '<testsuites><testsuite>'
        '<testcase classname="tests.unit.test_a.TestIt" name="t"><failure message="m"/></testcase>'
        '<testcase classname="tests.unit.test_b" name="t"><error message="m"/></testcase>'
        '<testcase classname="tests.unit.test_c" name="t"/>'
        '<testcase classname="" name="t"><error message="m"/></testcase>'
        '<testcase classname="" name="tests.unit.test_d" file="tests/unit/test_d.py"><error message="i"/></testcase>'
        "</testsuite></testsuites>", encoding="utf-8")
    assert red.red_files(x) == {A, B, "tests/unit/test_d.py"}


def test_the_real_list_is_cheap() -> None:
    """The writer holds the list under MAX_TOTAL. The slack is for a durations refresh that
    came with no new list. A listed file that a branch deletes is no fault: --quick drops it."""
    rows = red.read_list()
    seconds = sel.file_durations()
    assert rows
    assert sum(seconds.get(n, 0.0) for n in rows) <= 2 * red.MAX_TOTAL


def test_the_list_has_a_total_limit_and_the_oldest_files_leave_first(
    tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(red, "MAX_TOTAL", 20.0)
    days = {A: "2026-12-20", B: "2026-12-23", C: "2026-12-22"}
    assert red.merge({}, days, TODAY, dict.fromkeys(days, 9.0), tree) == {B: "2026-12-23", C: "2026-12-22"}


def test_a_slow_github_ends_the_fetch(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(red, "FETCH_SECONDS", -1)
    monkeypatch.setattr(red, "gh", lambda *a: '[{"databaseId": 1, "createdAt": "2026-12-24T00:00:00Z"}]')
    assert red.fetch(2, TODAY) == {}
    assert "Not read: 1 runs" in capsys.readouterr().out


def test_the_nightly_pr_carries_the_list_and_survives_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    import refresh_test_durations as nightly

    def boom(argv: list[str]) -> int:
        raise RuntimeError("gh is down")

    monkeypatch.setattr(red, "main", boom)
    assert nightly.refresh_red_fences() == "tests/red_fences.txt was not refreshed: RuntimeError"
    calls: list[list[str]] = []
    monkeypatch.setattr(nightly.subprocess, "run", lambda cmd, **_k: calls.append(cmd))
    monkeypatch.setattr(nightly, "_gh", lambda *_a, **_k: "")
    nightly._open_pr("2026-12-24", "note")
    assert "tests/red_fences.txt" in next(c for c in calls if c[1] == "add")


def test_one_failed_call_does_not_lose_the_other_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    def gh(*args: str) -> str:
        if args[1] == "list":
            return '[{"databaseId": 1, "createdAt": "2026-12-24"}, {"databaseId": 2, "createdAt": "2026-12-23"}]'
        if args[2] == "1":
            raise red.subprocess.CalledProcessError(1, "gh")
        return '{"jobs": [{"name": "Unit tests (shard 3)", "conclusion": "failure"}]}'

    def download(cmd: list[str], **_k: object) -> None:
        to = Path(cmd[-1]) / "junit-shard-3"
        to.mkdir(parents=True)
        (to / "j.xml").write_text(
            '<testsuite><testcase classname="tests.unit.test_b" name="t"><failure/></testcase></testsuite>',
            encoding="utf-8",
        )

    monkeypatch.setattr(red, "gh", gh)
    monkeypatch.setattr(red.subprocess, "run", download)
    assert red.fetch(2, TODAY) == {B: "2026-12-23"}
    assert "Not read: 1 runs" in capsys.readouterr().out
