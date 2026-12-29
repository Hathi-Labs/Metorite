"""One name means one function in each file of the Customer Console.

Two branches can each add a function with the same name. Git merges them with no
conflict, and Python keeps the last one, so each caller of the first gets wrong
code. Ruff F811 misses a pair when something uses the first one in between.
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

import pytest

_SERVICE = Path(__file__).parents[2] / "apps/services/customer_console/customer_console"
_FILES = sorted(_SERVICE.rglob("*.py"))


def _twice(source: str) -> list[str]:
    """The names that two top-level functions or classes of *source* share."""
    names = Counter(
        node.name for node in ast.parse(source).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    )
    return sorted(name for name, count in names.items() if count > 1)


@pytest.mark.parametrize("path", _FILES, ids=lambda p: str(p.relative_to(_SERVICE)))
def test_no_top_level_name_is_there_twice(path: Path):
    assert _twice(path.read_text(encoding="utf-8")) == []


def test_the_fence_sees_the_files_and_a_double_name():
    assert _SERVICE / "store.py" in _FILES
    assert _twice("def a(): ...\nx = a()\nasync def a(): ...\nclass B: ...\n") == ["a"]
    assert _twice("def a(): ...\nclass B:\n    def a(self): ...\n") == []
