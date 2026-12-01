"""CIV-33b: the merge logic of scripts/refresh_test_durations.py. No network.

CIV-4e-1c (task 4671): the refresh reads only a run whose tested code is on
main, and it moves ``DURATIONS_BASIS`` by the slowdown of the run.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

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


def _art(day: str, run_id: int, expired: bool = False) -> dict:
    return {
        "created_at": f"2026-11-{day}", "expired": expired,
        "workflow_run": {"id": run_id, "head_sha": f"sha{run_id}"},
    }


def _all_merged(sha: str) -> int:
    return int(sha.removeprefix("sha")) + 3000


def test_pick_artifact_takes_the_newest_live_green_run() -> None:
    arts = [_art("10", 1), _art("12", 2), _art("13", 3, expired=True), _art("11", 4)]
    verdict = {1: "success", 2: "failure", 4: "success"}
    got = mod.pick_artifact(arts, verdict.get, _all_merged)
    assert got["workflow_run"]["id"] == 4 and got["merged_pr"] == 3004
    assert mod.pick_artifact(arts, lambda _r: "failure", _all_merged) is None


def test_an_open_pr_run_is_never_read() -> None:
    # CIV-4e-1c. PR 3247 took run 46565190167 of the open PR 3176 (xdist -n 4).
    # The newest green run is of an open PR. The refresh skips it and reads
    # the older run of a merged PR.
    arts = [_art("10", 1), _art("12", 2)]
    merged = {"sha1": 3246}
    got = mod.pick_artifact(arts, lambda _r: "success", merged.get)
    assert got["workflow_run"]["id"] == 1 and got["merged_pr"] == 3246


def test_a_merged_pr_run_is_read_only_at_the_head_that_merged() -> None:
    pulls = [
        {"number": 3176, "merged_at": None, "head": {"sha": "abc"}},
        {"number": 3220, "merged_at": "2026-12-01T01:22:39Z", "head": {"sha": "def"}},
    ]
    assert mod.merged_pr(pulls, "def") == 3220
    # An open PR, and an older head of a merged PR: never.
    assert mod.merged_pr(pulls, "abc") is None
    assert mod.merged_pr([{"number": 3220, "merged_at": "2026-12-01", "head": {"sha": "new"}}], "old") is None
    # Closed with no merge.
    assert mod.merged_pr([{"number": 9, "merged_at": None, "head": {"sha": "x"}}], "x") is None
    assert mod.merged_pr([], "x") is None


def test_no_merged_pr_run_opens_no_pr(monkeypatch) -> None:
    arts = {"artifacts": [_art("12", 2), _art("13", 3)]}
    open_pulls = [{"number": 3176, "merged_at": None, "head": {"sha": "sha2"}}]

    def gh(*args: str, binary: bool = False):
        path = args[1]
        if "/artifacts?" in path:
            return json.dumps(arts)
        if path.endswith("/pulls"):
            return json.dumps(open_pulls)
        if "/actions/runs/" in path:
            return "success\n"
        raise AssertionError(f"the refresh read {path}")

    def no_write(*_a, **_k):
        raise AssertionError("the refresh wrote a file")

    monkeypatch.setattr(mod, "_gh", gh)
    monkeypatch.setattr(mod, "_open_pr", lambda *_a: pytest.fail("the refresh opened a PR"))
    monkeypatch.setattr(mod.Path, "write_text", no_write)
    with pytest.raises(SystemExit, match="merged PR") as exc:
        mod.main(["--pr"])
    assert "no refresh" in str(exc.value) and "No file changed, and no PR opened" in str(exc.value)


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
DURATIONS_BASIS: float = 1.0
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


def _probe_files(cost: float, n: int = 40) -> dict[str, float]:
    return {f"tests/unit/p{i}.py::t": cost + i / 10 for i in range(n)}


def test_an_xdist_refresh_moves_the_basis_and_flags_only_the_real_scanner() -> None:
    # CIV-4e-1c. Every file runs 1.7 times slower, as in run 46565190167.
    # tenant_redis.py-like files cross 30 s by contention alone. They stay off
    # the list. A real 60 s scanner is still recorded.
    sb = mod.scanner_budget
    old = _probe_files(10.0) | {"tests/unit/contended.py::t": 25.0, "tests/unit/listed.py::t": 50.0}
    run = {k: 1.7 * v for k, v in old.items()} | {"tests/unit/slow.py::t": 1.7 * 60.0}
    scanners = {"tests/unit/contended.py", "tests/unit/slow.py", "tests/unit/listed.py"}
    text, block = mod.update_budget_list(_BUDGET_TEXT, old, run, scanners, "2026-12-02", run=run)
    assert sb.basis(text) == 1.7
    assert "DURATIONS_BASIS: float = 1.7\n" in text
    added = set(sb.listed(text)) - set(sb.listed(_BUDGET_TEXT))
    assert added == {"tests/unit/slow.py"}
    assert "- tests/unit/slow.py: 102.0 s" in block and "contended" not in block
    assert "Run slowdown against the recorded file: 1.70" in block and "1.0 -> 1.7" in block
    # The fence reads the same basis, so the full audit of the refresh PR passes.
    assert sb.over_budget(run, scanners, sb.basis(text)) - set(sb.listed(text)) == set()


def test_the_slowdown_reads_the_run_and_not_the_merged_file() -> None:
    sb = mod.scanner_budget
    old = _probe_files(10.0)
    run = {k: 2.0 * v for i, (k, v) in enumerate(old.items()) if i % 2 == 0}
    merged = mod.merge(old, run)
    # Half the merged entries keep the old cost, so the merged file shows a smaller ratio.
    assert sb.run_slowdown(old, merged) < 2.0
    text, _ = mod.update_budget_list(_BUDGET_TEXT, old, merged, set(), "2026-12-02", run=run)
    assert sb.basis(text) == 2.0
