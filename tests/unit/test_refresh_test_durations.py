"""CIV-33b: the merge logic of scripts/refresh_test_durations.py. No network.

CIV-4e-1c (task 4671): the refresh reads only a run whose tested code is on
main. The budget reads the slowdown of the merged file against a fixed anchor,
so the basis holds no state from one refresh to the next.
"""

from __future__ import annotations

import importlib.util
import json
import random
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
            return json.dumps(arts if path.endswith("&page=1") else {"artifacts": []})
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
    "tests/unit/new.py::t": 10.0, "tests/unit/old_over.py::t": 55.0,
    "tests/unit/listed.py::t": 70.0, "tests/unit/cooled.py::t": 60.0,
}
_NEW = {
    "tests/unit/new.py::t1": 30.0, "tests/unit/new.py::t2": 32.5,
    "tests/unit/old_over.py::t": 56.0, "tests/unit/listed.py::t": 75.0,
    "tests/unit/cooled.py::t": 5.0, "tests/unit/small.py::t": 3.0,
    "tests/unit/not_a_scanner.py::t": 99.0,
}


#: CIV-4e-1c. 120 anchor files at 10 s. A fixture that holds them at 10 s has a basis of 1.0.
_ANCHOR = {f"tests/unit/p{i}.py": 10.0 for i in range(120)}
_PROBES = {f"{f}::t": c for f, c in _ANCHOR.items()}


def test_a_scanner_that_crosses_the_budget_lands_in_the_body_and_the_list() -> None:
    sb = mod.scanner_budget
    text, block = mod.update_budget_list(
        _BUDGET_TEXT, _OLD | _PROBES, _NEW | _PROBES, _SCANNERS, "2026-12-01", _ANCHOR
    )
    listed = sb.listed(text)
    # It crosses the budget in this refresh, so it is recorded with a task and named in the body.
    assert "tests/unit/new.py" in listed and "task " in listed["tests/unit/new.py"]
    assert "New over budget" in block and "- tests/unit/new.py: 62.5 s" in block
    # Over the budget and unlisted, even if it was over in the old file too: it
    # is recorded, so a later full audit of a refresh PR stays green.
    assert "tests/unit/old_over.py" in listed and "- tests/unit/old_over.py: 56.0 s" in block
    # Not a scanner: never recorded.
    assert "tests/unit/not_a_scanner.py" not in listed and "not_a_scanner" not in block
    assert "tests/unit/listed.py" in listed and "tests/unit/listed.py:" not in block
    # A listed file under LEAVE_BELOW_S leaves the list, so the full audit of the PR stays green.
    assert "tests/unit/cooled.py" not in listed
    assert "Left OVER_BUDGET" in block and "- tests/unit/cooled.py" in block
    assert text.endswith("def test_x() -> None:\n    pass\n")


def test_a_refresh_with_no_crossing_leaves_the_list_alone() -> None:
    old = {"tests/unit/listed.py::t": 70.0, "tests/unit/cooled.py::t": 60.0}
    new = {"tests/unit/listed.py::t": 71.0, "tests/unit/cooled.py::t": 40.0, "tests/unit/small.py::t": 3.0}
    text, block = mod.update_budget_list(
        _BUDGET_TEXT, old | _PROBES, new | _PROBES, _SCANNERS, "2026-12-01", _ANCHOR
    )
    assert text == _BUDGET_TEXT
    assert block.splitlines()[1] == "- none"


def test_the_refresh_commits_the_budget_list_with_the_timings() -> None:
    src = Path(mod.__file__).read_text(encoding="utf-8")
    assert 'git("add", ".test_durations", scanner_budget.TEST_FILE, "tests/red_fences.txt", "tests/scan_map.json")' in src
    assert mod.scanner_budget.TEST_FILE == "tests/unit/test_scanner_budget.py"


def test_an_xdist_refresh_flags_only_the_real_scanner() -> None:
    # CIV-4e-1c. Every file runs 1.7 times slower, as in run 46565190167.
    # tenant_redis.py-like files cross the budget by contention alone. They stay off
    # the list. A real 100 s scanner is still recorded.
    sb = mod.scanner_budget
    old = _PROBES | {"tests/unit/contended.py::t": 42.0, "tests/unit/listed.py::t": 70.0}
    run = {k: 1.7 * v for k, v in old.items()} | {"tests/unit/slow.py::t": 1.7 * 100.0}
    scanners = {"tests/unit/contended.py", "tests/unit/slow.py", "tests/unit/listed.py"}
    text, block = mod.update_budget_list(_BUDGET_TEXT, old, run, scanners, "2026-12-02", _ANCHOR)
    added = set(sb.listed(text)) - set(sb.listed(_BUDGET_TEXT))
    assert added == {"tests/unit/slow.py"}
    assert "- tests/unit/slow.py: 170.0 s" in block and "contended" not in block
    assert "scanner_budget_anchor.json: 1.700" in block and "The basis is 1.7 " in block
    # The fence computes the same basis from the same file, so the full audit passes.
    basis = sb.durations_basis(run, _ANCHOR)
    assert basis == 1.7
    assert sb.over_budget(run, scanners, basis) - set(sb.listed(text)) == set()


#: Real-shaped noise, as in test_scanner_budget.py: a log-normal factor for
#: each file, and one file in 20 an outlier.
def _true_costs(n: int = 300, seed: int = 7) -> dict[str, float]:
    rnd = random.Random(seed)
    return {f"tests/unit/s{i}.py": round(2 ** rnd.uniform(0, 5.5), 3) for i in range(n)}


def _noisy_run(true: dict[str, float], speed: float, seed: int) -> dict[str, float]:
    rnd = random.Random(seed)
    out = {}
    for f, c in true.items():
        k = rnd.lognormvariate(0, 0.2)
        if rnd.random() < 0.05:
            k *= rnd.choice((0.3, 2.5))
        out[f"{f}::t"] = round(speed * c * k, 3)
    return out


def _chain(true: dict[str, float], anchor: dict[str, float], start: dict[str, float], seeds) -> list[float]:
    """The basis of each refresh in a chain. Each refresh reads the file that
    the one before it wrote."""
    sb, old, text, out = mod.scanner_budget, start, _BUDGET_TEXT, []
    for seed in seeds:
        merged = mod.merge(old, _noisy_run(true, 1.0, seed))
        text, _a, _d, basis = sb.refresh_list(text, old, merged, set(), "2026-12-02", anchor)
        out.append(basis)
        old = merged
    return out


def test_a_chain_of_refreshes_at_one_speed_keeps_its_basis() -> None:
    # CIV-4e-1c, fix round. A cumulative basis (the old run_slowdown times the
    # last basis) fell to 0.749 in 16 real refreshes, and to 0.02 in a year.
    # The anchored basis reads no earlier basis, so the noise cannot add up.
    true = _true_costs()
    anchor = mod.scanner_budget.make_anchor([_noisy_run(true, 1.0, s) for s in range(100, 105)])
    chain = _chain(true, anchor, _noisy_run(true, 1.0, 0), range(1, 41))
    assert all(abs(b / chain[0] - 1) <= 0.10 for b in chain), chain


def test_a_hand_edit_does_not_move_the_basis_of_the_next_refresh() -> None:
    # CIV-4e-1c, fix round. d77b079afd and 390e7c2d7f edited .test_durations by hand.
    sb = mod.scanner_budget
    true = _true_costs()
    anchor = sb.make_anchor([_noisy_run(true, 1.0, s) for s in range(100, 105)])
    clean = _noisy_run(true, 1.0, 0)
    for factor in (0.5, 2.0):
        edited = {k: factor * v for k, v in clean.items()}
        assert _chain(true, anchor, edited, range(1, 6)) == _chain(true, anchor, clean, range(1, 6))
    # In the tree, a 0.5x hand edit fails loud. It is never a quiet green.
    with pytest.raises(sb.BasisError, match="outside"):
        sb.durations_basis({k: 0.5 * v for k, v in clean.items()}, anchor)


def test_a_run_outside_the_band_opens_no_pr(monkeypatch) -> None:
    current = json.loads(mod.DURATIONS.read_text(encoding="utf-8"))
    art = {"created_at": "2026-12-02", "merged_pr": 3241, "workflow_run": {"id": 7}}
    monkeypatch.setattr(mod, "fetch_newest", lambda: (art, {k: 5.0 * v for k, v in current.items()}))
    monkeypatch.setattr(mod, "_open_pr", lambda *_a: pytest.fail("the refresh opened a PR"))

    def no_write(*_a, **_k):
        raise AssertionError("the refresh wrote a file")

    monkeypatch.setattr(mod.Path, "write_text", no_write)
    with pytest.raises(SystemExit, match="outside") as exc:
        mod.main(["--pr"])
    assert "No file changed, and no PR opened" in str(exc.value)


def test_the_refresh_pages_to_an_older_merged_run() -> None:
    # CIV-4e-1c, fix round. One page of 100 held only 2.2 days on 2026-12-01.
    # On a quiet day the newest merged run is on a later page.
    pages = {
        1: [_art("13", i) for i in range(100, 200)],
        2: [_art("12", i) for i in range(200, 300)],
        3: [_art("11", 7), _art("10", 8, expired=True)],
        4: [_art("09", 9, expired=True)],
    }
    asked: list[int] = []

    def gh(*args: str, binary: bool = False):
        page = int(args[1].rsplit("&page=", 1)[1])
        asked.append(page)
        return json.dumps({"artifacts": pages.get(page, [])})

    arts = mod.live_artifacts(gh)
    assert asked == [1, 2, 3, 4] and len(arts) == 201
    got = mod.pick_artifact(arts, lambda _r: "success", {"sha7": 3241}.get)
    assert got["workflow_run"]["id"] == 7 and got["merged_pr"] == 3241


def test_an_api_error_is_named_and_writes_nothing(monkeypatch) -> None:
    # CIV-4e-1c, fix round. A failed pulls call must not read as "no merged PR".
    arts = {"artifacts": [_art("12", 2)]}

    def gh(*args: str, binary: bool = False):
        path = args[1]
        if "/artifacts?" in path:
            return json.dumps(arts if path.endswith("&page=1") else {"artifacts": []})
        if "/actions/runs/" in path:
            return "success\n"
        raise mod.GhError(f"gh api {path} failed (1): HTTP 502")

    def no_write(*_a, **_k):
        raise AssertionError("the refresh wrote a file")

    monkeypatch.setattr(mod, "_gh", gh)
    monkeypatch.setattr(mod, "_open_pr", lambda *_a: pytest.fail("the refresh opened a PR"))
    monkeypatch.setattr(mod.Path, "write_text", no_write)
    with pytest.raises(SystemExit, match="the GitHub API failed") as exc:
        mod.main(["--pr"])
    assert "HTTP 502" in str(exc.value) and "merged PR" not in str(exc.value)


def test_a_re_anchor_names_the_median_ratio(tmp_path, monkeypatch) -> None:
    sb = mod.scanner_budget
    (tmp_path / "scripts").mkdir()
    (tmp_path / ".test_durations").write_text(json.dumps({k: 2 * v for k, v in _PROBES.items()}), encoding="utf-8")
    (tmp_path / sb.ANCHOR_FILE).write_text(json.dumps({"files": _ANCHOR}), encoding="utf-8")
    monkeypatch.setattr(sb, "ROOT", tmp_path)
    body = sb.reanchor_body({f: 2 * c for f, c in _ANCHOR.items()}, "runs 1 and 2 (PR 3241)")
    assert "120 files" in body and "runs 1 and 2 (PR 3241)" in body
    assert "against the old anchor: 2.000 over 120 files" in body
    assert "against the new anchor: 1.000 over 120 files" in body


def test_the_body_says_re_anchor_due_when_the_anchor_is_old() -> None:
    # CIV-4e-1c (ADVISORY rule). The basis follows the growth of the suite as
    # well as the run speed. On 2026-12-01 the runs outside the anchor went
    # from 0.78 to 1.0 in two weeks.
    sb = mod.scanner_budget
    anchor = {f"tests/unit/p{i}.py": 10.0 for i in range(250)}
    probes = {f"{f}::t": c for f, c in anchor.items()}

    def block(run: dict[str, float]) -> str:
        return mod.update_budget_list(_BUDGET_TEXT, run, run, set(), "2026-12-02", anchor)[1]

    assert "RE-ANCHOR DUE" not in block(probes)
    assert "250 of them ran" in block(probes)
    # xdist after PR 3176: about 1.35. The line names the raw basis and the count.
    slow = block({k: 1.35 * v for k, v in probes.items()})
    assert "RE-ANCHOR DUE: the raw basis is 1.350" in slow and "250 anchor files ran" in slow
    assert "RE-ANCHOR DUE: the raw basis is 0.850" in block({k: 0.85 * v for k, v in probes.items()})
    # Fewer than 200 anchor files ran, at a good speed.
    few = dict(list(probes.items())[:150])
    assert "RE-ANCHOR DUE: the raw basis is 1.000" in block(few) and "150 anchor files ran" in block(few)
    assert sb.REANCHOR_BAND == (0.9, 1.1) and sb.REANCHOR_MIN_FILES == 200
