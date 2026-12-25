"""LOOK-4a: the look rubric as a pure function (specs/studio_layouts.md section 11.6)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from acb_common import studio_look
from acb_common.studio_look import LayoutReport, check_look
from acb_common.studio_manifest import NAV_ICONS, Manifest

FIX = Path(__file__).parent / "fixtures" / "studio_look"
NAMES = sorted(p.stem for p in FIX.glob("check*.json"))


def _load(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def _run(name: str, *, drop_report: bool = False):
    f = _load(name)
    rep = None if drop_report or f["report"] is None else LayoutReport.model_validate(f["report"])
    return f, check_look(f["manifest"], rep, f["audience"])


def _status(v, n: int) -> str:
    return next(c.status for c in v.checks if c.n == n)


@pytest.mark.parametrize("name", NAMES)
def test_fixture_verdict(name: str) -> None:
    f, v = _run(name)
    n, want = f["expect"]["check"], f["expect"]["status"]
    assert _status(v, n) == want, f"check {n} should be {want}: {v.checks[n - 1].evidence}"
    assert (n in v.failed) == (want == "fail")
    # The fixture fails only the check that it names.
    assert v.failed == ([n] if want == "fail" else [])


def test_each_check_1_to_7_has_a_pass_and_a_fail_fixture() -> None:
    seen = {(_load(n)["expect"]["check"], _load(n)["expect"]["status"]) for n in NAMES}
    for n in range(1, 8):
        assert (n, "pass") in seen and (n, "fail") in seen, n


@pytest.mark.parametrize("name", [n for n in NAMES if n not in ("check1_clerk_pass", "check7_fail")])
def test_manifest_fixtures_are_valid_manifests(name: str) -> None:
    Manifest.model_validate(_load(name)["manifest"])


def test_check3_cap_is_4_not_5() -> None:
    assert _status(_run("check3_pass")[1], 3) == "pass"
    assert _status(_run("check3_fail")[1], 3) == "fail"


def test_check3_tile_without_label_fails() -> None:
    v = _run("check3_nolabel_fail")[1]
    assert v.failed == [3]
    assert "s2" in v.checks[2].evidence


def test_check7_reads_nav_icons() -> None:
    assert "rocket-ship" not in NAV_ICONS and "Calendar" in NAV_ICONS
    assert "rocket-ship" in _run("check7_fail")[1].checks[6].evidence


def test_check1_table_first_only_for_clerk() -> None:
    f = _load("check1_clerk_pass")
    assert _status(check_look(f["manifest"], None, "clerk"), 1) == "pass"
    for aud in (None, "field", "manager", "pipeline", "requests", "record"):
        assert _status(check_look(f["manifest"], None, aud), 1) == "fail", aud


@pytest.mark.parametrize("name", ["check2_pass", "check3_pass", "check5_pass", "check6_pass"])
def test_no_report_is_not_measured_never_pass(name: str) -> None:
    v = _run(name, drop_report=True)[1]
    for n in (2, 3, 5, 6):
        assert _status(v, n) == "not_measured"


def test_check8_is_always_not_measured() -> None:
    for name in NAMES:
        for drop in (False, True):
            assert _status(_run(name, drop_report=drop)[1], 8) == "not_measured"


def test_fix_is_one_plain_sentence_for_a_fail_only() -> None:
    for name in NAMES:
        for c in _run(name)[1].checks:
            if c.status == "fail":
                assert c.fix.endswith(".") and c.fix.count(".") == 1 and len(c.fix.split()) <= 25
            else:
                assert c.fix == ""


def test_report_is_strict() -> None:
    bad = _load("check2_pass")["report"]
    bad["desktop"]["extra"] = 1
    with pytest.raises(ValueError):
        LayoutReport.model_validate(bad)


def test_module_is_pure() -> None:
    tree = ast.parse(Path(studio_look.__file__).read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    banned = {"os", "sys", "socket", "http", "urllib", "requests", "httpx", "aiohttp", "pathlib",
              "io", "shutil", "subprocess", "sqlite3", "redis", "asyncpg", "psycopg", "tempfile"}
    assert not (mods & banned), mods & banned
    assert mods <= {"__future__", "typing", "pydantic", "acb_common"}, mods


def test_check6_probe_flag() -> None:
    v = _run("check6_unprobed_nm")[1]
    assert _status(v, 6) == "not_measured" and v.failed == []
    assert _status(_run("check6_empty_probed_pass")[1], 6) == "pass"
    assert _status(_run("check6_fail")[1], 6) == "fail"


def test_check4_name_and_evidence_are_honest() -> None:
    c = _run("check4_pass")[1].checks[3]
    assert c.name == "At most 2 actions on a page"
    assert "not measured from the manifest" in c.evidence


def test_the_landing_page_is_the_first_menu_row_that_names_a_page() -> None:
    """Task 6781. The look check, the plan card and the frame use one rule. Mutation: read
    only the first row, and the case with an unknown page goes red."""
    from acb_common.studio_look import landing_page

    a, b = {"id": "a"}, {"id": "b"}
    assert landing_page({"pages": [a, b]}) == a
    assert landing_page({"pages": [a, b], "nav": [{"rows": [{"page": "b"}]}]}) == b
    assert landing_page({"pages": [a, b], "nav": [{"rows": []}, {"rows": [{"page": "gone"}, {"page": "b"}]}]}) == b
    assert landing_page({"pages": [a], "nav": [{"rows": [{"page": "gone"}]}]}) == a
    assert landing_page({"pages": []}) is None
