"""FORGE-6b (task 5959), N11: the fence of the server prompt.

Only the hand-over writes a server prompt. This file needs no database. It
reads the Python source of the tree, so it is a scanner and lives apart from
the R8 files (``test_affected_tests.py`` keeps the R8 scanner count low).
"""

from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path

import pytest
from gateway.routes.projects import agent_run_starts as starts
from gateway.routes.projects import agent_runs

ROOT = Path(__file__).resolve().parents[2]
HANDOFF_MARKER = starts.HANDOFF_MARKER

#: N11. The text of a module that can write a row of ``pm_agent_run_activities``.
_ACTIVITY_WRITERS = ("pm_agent_run_activities", "_write_activity(", "_system_activity(")
_JSON_SYSTEM = re.compile(r"""["']system["']\s*:\s*true\b""", re.IGNORECASE)


def _system_writers(tree: ast.AST) -> list[str]:
    """N11. The name of each function (or ``<module>``) of *tree* that sets a
    ``system`` key to True: a dict literal, ``x["system"] = True``, a keyword
    ``system=True`` (``dict(...)``, ``.update(...)``), or a JSON text."""
    out: list[str] = []

    def true(node: ast.AST | None) -> bool:
        return isinstance(node, ast.Constant) and node.value is True

    def visit(node: ast.AST, owner: str) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            owner = node.name
        hit = (
            (isinstance(node, ast.Dict) and any(
                isinstance(k, ast.Constant) and k.value == "system" and true(v)
                for k, v in zip(node.keys, node.values, strict=True)))
            or (isinstance(node, ast.Assign) and true(node.value) and any(
                isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant)
                and t.slice.value == "system" for t in node.targets))
            or (isinstance(node, ast.Call) and any(
                k.arg == "system" and true(k.value) for k in node.keywords))
            or (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and _JSON_SYSTEM.search(node.value) is not None)
        )
        if hit:
            out.append(owner)
        for child in ast.iter_child_nodes(node):
            visit(child, owner)

    visit(tree, "<module>")
    return out


class TestTheFenceFindsEachForm:
    """N11. The detector of the fence finds each way to write the key."""

    @pytest.mark.parametrize("snippet", [
        'def w():\n    c = {"body": "x", "system": True}\n',
        'def w():\n    c = {}\n    c["system"] = True\n',
        'def w():\n    c = dict(body="x", system=True)\n',
        'def w():\n    c.update(system=True)\n',
        'def w():\n    c = \'{"body": "x", "system": true}\'\n',
    ], ids=["literal", "item", "dict_call", "update", "json_text"])
    def test_each_form_is_found(self, snippet) -> None:
        assert _system_writers(ast.parse(snippet)) == ["w"]

    def test_a_false_value_is_not_found(self) -> None:
        tree = ast.parse('def w():\n    c = {"system": False}\n    c["system"] = False\n')
        assert _system_writers(tree) == []



class TestTheServerPrompt:
    """§4.9 "The fence of the prompt"."""

    def test_only_the_hand_over_writes_a_server_prompt(self) -> None:
        """N11. A ``system`` key set to True exists in two places only:
        ``agent_runs._system_activity``, which writes a ``response``, and
        ``agent_run_starts._hand_over``. :func:`_system_writers` finds a dict
        literal, an item assignment, a keyword and a JSON text. And only
        ``_SERVER_PROMPT_SQL`` inserts a ``'prompt'`` row by a fixed type."""
        found: list[str] = []
        fixed_prompt: list[str] = []
        for base in ("apps", "packages"):
            for path in sorted((ROOT / base).rglob("*.py")):
                if "tests" in path.parts or "node_modules" in path.parts:
                    continue
                source = path.read_text(encoding="utf-8-sig")
                if "system" not in source and "'prompt'" not in source:
                    continue
                tree = ast.parse(source)
                rel = path.relative_to(ROOT).as_posix()
                # Only a module that can write a row of a run: it names the
                # table, or it calls the one write path of an activity.
                if any(w in source for w in _ACTIVITY_WRITERS):
                    found.extend(f"{rel}:{name}" for name in _system_writers(tree))
                for node in ast.walk(tree):
                    if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                            and "'prompt'" in node.value and "VALUES" in node.value):
                        fixed_prompt.append(rel)
        assert sorted(set(found)) == [
            "apps/services/gateway/gateway/routes/projects/agent_run_starts.py:_hand_over",
            "apps/services/gateway/gateway/routes/projects/agent_runs.py:_system_activity",
        ], found
        assert fixed_prompt == [
            "apps/services/gateway/gateway/routes/projects/agent_run_starts.py"], fixed_prompt
        assert "'response'" in inspect.getsource(agent_runs._system_activity)
        hand = inspect.getsource(starts._hand_over)
        assert '{"body": f"{HANDOFF_MARKER} {rid}", "system": True}' in hand
        assert starts.HANDOFF_MARKER == "ANSWER WATCHER HAND-OFF for run"
