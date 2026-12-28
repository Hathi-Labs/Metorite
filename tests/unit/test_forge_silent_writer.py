"""FORGE-4c, K10 (task 6139). One statement of the gateway stores ``lost`` by itself.

These tests read the source and need no database. They are apart from
``test_forge_silent_r8.py``, because a database test file that scans the tree
counts against the cap of ``test_affected_tests.py``.
"""

from __future__ import annotations

import ast
from pathlib import Path

from gateway.routes.projects import agent_run_starts as starts

GATEWAY = Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway"


class TestOneWriter:
    """K10. One statement of the gateway stores ``lost`` by itself."""

    def test_one_statement_stores_lost(self) -> None:
        writes = {name: sql for name, sql in vars(starts).items()
                  if isinstance(sql, str) and "UPDATE pm_agent_run_starts" in sql}
        assert {n for n, sql in writes.items() if "'lost'" in sql} == {"_DECLARE_LOST_SQL"}
        assert "result = CAST(:result AS text)" in writes["_JOB_ENDED_SQL"]
        assert {n for n, sql in writes.items() if "result = " in sql.split(" WHERE ")[0]} == {
            "_DECLARE_LOST_SQL", "_JOB_ENDED_SQL"}

    def test_no_other_module_writes_an_order(self) -> None:
        writers = [p.name for p in GATEWAY.rglob("*.py")
                   for source in [p.read_text(encoding="utf-8")]
                   if "UPDATE pm_agent_run_starts" in source
                   or "INSERT INTO pm_agent_run_starts" in source]
        assert writers == ["agent_run_starts.py"]

    def test_only_the_press_declares_a_job_lost(self) -> None:
        """The callers, by the syntax tree. FORGE-20 adds its own name here,
        and it calls the same function."""
        users: dict[str, set[str]] = {}
        for path in GATEWAY.rglob("*.py"):
            for fn in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                for node in ast.walk(fn):
                    name = getattr(node, "id", None) or getattr(node, "attr", None)
                    if name in ("_DECLARE_LOST_SQL", "declare_order_lost", "_JOB_ENDED_SQL"):
                        users.setdefault(name, set()).add(fn.name)
        assert users == {"_DECLARE_LOST_SQL": {"declare_order_lost"},
                         "declare_order_lost": {"restart_silent_job"},
                         "_JOB_ENDED_SQL": {"_apply_job"}}
