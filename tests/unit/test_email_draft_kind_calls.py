"""Each call of ``_upsert_local_draft`` names the kind of the draft (SG-5b).

Spec: ``email_app_master_plan.md`` §23.3.6 decisions 4 to 6 (task 2513, part 1).
A source scan with no database. ``test_email_draft_kind_r8.py`` holds the
database half. The two stay apart, because a test that lists Python files runs
for every Python change, and a database file must not (CIV-3d,
``test_affected_tests.py``).

Mutation this file catches (R7): a call with no ``kind=`` ->
``test_each_call_names_the_kind``.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _calls_with_no_kind(source: str) -> tuple[int, list[int]]:
    """How many calls of ``_upsert_local_draft`` *source* holds, and the line
    of each one that passes no ``kind=``."""
    calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
             and getattr(n.func, "id", getattr(n.func, "attr", "")) == "_upsert_local_draft"]
    return len(calls), [c.lineno for c in calls if "kind" not in {k.arg for k in c.keywords}]


def test_each_call_names_the_kind() -> None:
    found, bad = 0, []
    for path in sorted((ROOT / "apps").rglob("*.py")):
        source = path.read_text(encoding="utf-8-sig")
        if "_upsert_local_draft(" not in source:
            continue
        calls, lines = _calls_with_no_kind(source)
        found += calls
        bad += [f"{path.relative_to(ROOT)}:{line}" for line in lines]
    assert found >= 4, "the scan no longer finds the writers of a draft"
    assert not bad, f"pass kind= (new, reply, forward or None): {bad}"


def test_the_scan_finds_a_call_with_no_kind() -> None:
    planted = "async def f():\n    await d._upsert_local_draft(db, 'a', 'p', subject='s')\n"
    assert _calls_with_no_kind(planted) == (1, [2])
