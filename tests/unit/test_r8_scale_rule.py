"""Task 5372: the tier rule of R8 scale and timing cases.

The owner's rule (answer 31e0f78e, 2026-12-06): a case marked
``@pytest.mark.r8_scale`` skips on an R8 database with under 2 vCPU, and runs
everywhere else. ``tests/conftest.py`` holds the rule. ``scripts/aroh/sql_test.sh``
exports the tier for its shards. CI sets nothing, so CI runs every case.

This file needs no database. It reads the R8 file by ``ast`` and does not
import it, so ``scripts/affected_tests.py`` does not count it as an R8 file.
"""
from __future__ import annotations

import ast
import tomllib
from pathlib import Path

import pytest

from tests import conftest

ROOT = Path(__file__).resolve().parents[2]
FTS = ROOT / "tests" / "unit" / "test_email_fts_column_r8.py"


@pytest.mark.parametrize(("env", "skips"), [
    ({}, False),                                   # CI and the local slots
    ({"R8_DB_VCPU": ""}, False),
    ({"R8_DB_VCPU": "0"}, True),                   # a shared-core tier
    ({"R8_DB_VCPU": "1"}, True),                   # db-custom-1-3840
    ({"R8_DB_VCPU": " 1 "}, True),
    ({"R8_DB_VCPU": "2"}, False),
    ({"R8_DB_VCPU": "8"}, False),
    ({"R8_DB_VCPU": "one"}, False),                # a typo never hides a case
    ({"R8_DB_VCPU": "-1"}, False),
], ids=["unset", "empty", "zero", "one", "one-padded", "two", "eight", "word", "negative"])
def test_the_rule_skips_only_under_two_vcpu(env, skips) -> None:
    """Mutation: make the minimum 1, or skip on any value -> red."""
    reason = conftest.r8_scale_skip_reason(env)
    assert (reason is not None) is skips


def test_the_reason_names_the_tier_and_starts_with_the_mark() -> None:
    """cmd_summary counts a skip apart by the text ``r8_scale:``."""
    reason = conftest.r8_scale_skip_reason({"R8_DB_VCPU": "1", "R8_DB_TIER": "db-custom-1-3840"})
    assert reason is not None
    assert reason.startswith("r8_scale:")
    assert "db-custom-1-3840" in reason and "1 vCPU" in reason


class _Item:
    def __init__(self, marked: bool) -> None:
        self._marked = marked

    def get_closest_marker(self, name: str):
        return object() if self._marked and name == "r8_scale" else None


def test_the_hook_skips_a_marked_case_on_the_small_tier(monkeypatch) -> None:
    """Mutation: drop the hook's skip -> red."""
    monkeypatch.setenv("R8_DB_VCPU", "1")
    with pytest.raises(pytest.skip.Exception, match="r8_scale:"):
        conftest.pytest_runtest_setup(_Item(marked=True))


def test_the_hook_runs_an_unmarked_case_on_the_small_tier(monkeypatch) -> None:
    monkeypatch.setenv("R8_DB_VCPU", "1")
    assert conftest.pytest_runtest_setup(_Item(marked=False)) is None


def test_the_hook_runs_a_marked_case_where_no_tier_is_set(monkeypatch) -> None:
    """CI: R8_DB_VCPU is unset, so every marked case runs in full."""
    monkeypatch.delenv("R8_DB_VCPU", raising=False)
    assert conftest.pytest_runtest_setup(_Item(marked=True)) is None


def test_the_marker_is_registered() -> None:
    """--strict-markers refuses an unregistered marker at collection."""
    with (ROOT / "pyproject.toml").open("rb") as fh:
        markers = tomllib.load(fh)["tool"]["pytest"]["ini_options"]["markers"]
    assert any(m.startswith("r8_scale:") for m in markers)


def _marked_cases(path: Path) -> dict[str, bool]:
    """Each test function of *path*, and whether it carries ``r8_scale``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            out[node.name] = any(ast.unparse(d) == "pytest.mark.r8_scale"
                                 for d in node.decorator_list)
    return out


def test_the_email_fts_file_marks_its_scale_and_timing_cases_only() -> None:
    """The three cases of size and clock skip on the small tier. The logic
    cases (the migration, the trigger and the plan) still run there."""
    assert _marked_cases(FTS) == {
        "test_the_migration_is_found_by_content": False,
        "test_the_trigger_fills_on_insert_and_on_a_change_of_its_text": False,
        "test_the_email_app_gets_the_same_answer_filled_or_null": True,
        "test_the_backfill_is_idempotent_and_resumable": True,
        "test_the_plan_tests_the_stored_column_first": False,
        "test_the_email_source_answers_inside_its_budget": True,
    }
