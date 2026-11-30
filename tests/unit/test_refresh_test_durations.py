"""CIV-33b: the merge logic of scripts/refresh_test_durations.py. No network."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "refresh_test_durations",
    Path(__file__).resolve().parents[2] / "scripts" / "refresh_test_durations.py",
)
assert _SPEC and _SPEC.loader
mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mod)


def test_new_entries_win_and_a_fresh_file_drops_its_stale_ids() -> None:
    old = {"tests/a.py::t1": 1.0, "tests/a.py::gone": 9.0, "tests/b.py::t": 2.0}
    new = {"tests/a.py::t1": 3.0, "tests/c.py::t": 5.0}
    out = mod.merge(old, new)
    assert out == {"tests/a.py::t1": 3.0, "tests/b.py::t": 2.0, "tests/c.py::t": 5.0}


def test_entries_of_deleted_files_drop_out() -> None:
    old = {"tests/a.py::t": 1.0, "tests/dead.py::t": 4.0}
    out = mod.merge(old, {"tests/new.py::t": 1.0}, exists=lambda f: f != "tests/dead.py")
    assert list(out) == ["tests/a.py::t", "tests/new.py::t"]


def test_render_is_sorted_stable_and_round_trips() -> None:
    text = mod.render({"b::t": 2.0, "a::t": 1.5})
    assert text.index('"a::t"') < text.index('"b::t"')
    assert text.endswith("\n")
    assert json.loads(text) == {"a::t": 1.5, "b::t": 2.0}
    assert mod.render(json.loads(text)) == text


def test_pick_artifact_takes_the_newest_live_green_run() -> None:
    arts = [
        {"created_at": "2026-11-10", "workflow_run": {"id": 1}},
        {"created_at": "2026-11-12", "workflow_run": {"id": 2}},
        {"created_at": "2026-11-13", "workflow_run": {"id": 3}, "expired": True},
        {"created_at": "2026-11-11", "workflow_run": {"id": 4}},
    ]
    verdict = {1: "success", 2: "failure", 4: "success"}
    assert mod.pick_artifact(arts, verdict.get)["workflow_run"]["id"] == 4
    assert mod.pick_artifact(arts, lambda _r: "failure") is None


def test_the_body_states_the_recorded_and_measured_totals() -> None:
    # CIV-4e-1: 128 min recorded against 226 min measured is a stale file.
    old = {"tests/a.py::t": 128 * 60.0}
    new = {"tests/a.py::t": 200 * 60.0, "tests/b.py::t": 26 * 60.0}
    line = mod.totals_line(old, new)
    assert line == "recorded total 128.0 min, measured total 226.0 min, measured / recorded = 1.77"


def test_the_ratio_of_an_empty_file_is_not_a_number() -> None:
    assert mod.totals_line({}, {"tests/a.py::t": 60.0}).endswith("measured / recorded = n/a")


#: A small copy of the shape of tests/unit/test_scanner_budget.py.
_BUDGET_TEXT = '''X = 1
OVER_BUDGET: dict[str, str] = {
    "tests/unit/listed.py": "task 1, listed",
    "tests/unit/cooled.py": "task 2, listed",
}


def test_x() -> None:
    pass
'''
_SCANNERS = {
    "tests/unit/new.py", "tests/unit/old_over.py", "tests/unit/listed.py",
    "tests/unit/cooled.py", "tests/unit/small.py",
}
_OLD = {
    "tests/unit/new.py::t": 10.0, "tests/unit/old_over.py::t": 35.0,
    "tests/unit/listed.py::t": 50.0, "tests/unit/cooled.py::t": 40.0,
}
_NEW = {
    "tests/unit/new.py::t1": 20.0, "tests/unit/new.py::t2": 22.5,
    "tests/unit/old_over.py::t": 36.0, "tests/unit/listed.py::t": 55.0,
    "tests/unit/cooled.py::t": 5.0, "tests/unit/small.py::t": 3.0,
    "tests/unit/not_a_scanner.py::t": 99.0,
}


def test_a_scanner_that_crosses_the_budget_lands_in_the_body_and_the_list() -> None:
    sb = mod.scanner_budget
    text, block = mod.update_budget_list(_BUDGET_TEXT, _OLD, _NEW, _SCANNERS, "2026-12-01")
    listed = sb.listed(text)
    # It crosses 30 s in this refresh, so it is recorded with a task and named in the body.
    assert "tests/unit/new.py" in listed and "task " in listed["tests/unit/new.py"]
    assert "New over budget" in block and "- tests/unit/new.py: 42.5 s" in block
    # Over the budget and unlisted, even if it was over in the old file too: it
    # is recorded, so a later full audit of a refresh PR stays green.
    assert "tests/unit/old_over.py" in listed and "- tests/unit/old_over.py: 36.0 s" in block
    # Not a scanner: never recorded.
    assert "tests/unit/not_a_scanner.py" not in listed and "not_a_scanner" not in block
    assert "tests/unit/listed.py" in listed and "tests/unit/listed.py:" not in block
    # A listed file under 20 s leaves the list, so the full audit of the PR stays green.
    assert "tests/unit/cooled.py" not in listed
    assert "Left OVER_BUDGET" in block and "- tests/unit/cooled.py" in block
    assert text.endswith("def test_x() -> None:\n    pass\n")


def test_a_refresh_with_no_crossing_leaves_the_list_alone() -> None:
    old = {"tests/unit/listed.py::t": 50.0, "tests/unit/cooled.py::t": 40.0}
    new = {"tests/unit/listed.py::t": 51.0, "tests/unit/cooled.py::t": 25.0, "tests/unit/small.py::t": 3.0}
    text, block = mod.update_budget_list(_BUDGET_TEXT, old, new, _SCANNERS, "2026-12-01")
    assert text == _BUDGET_TEXT
    assert block.splitlines()[1] == "- none"


def test_the_refresh_commits_the_budget_list_with_the_timings() -> None:
    src = Path(mod.__file__).read_text(encoding="utf-8")
    assert 'git("add", ".test_durations", scanner_budget.TEST_FILE)' in src
    assert mod.scanner_budget.TEST_FILE == "tests/unit/test_scanner_budget.py"
