"""Each fixture of a Console suite that makes a database engine also closes it.

An open engine keeps its connection until the garbage collector runs. CI runs many
suites in one process, so the connections of all of them add up to the limit of the
server. Then an innocent test fails with "too many clients already".
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

_HERE = Path(__file__).parent


def _is_engine(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] == "create_engine"


def _left_open(source: str) -> list[str]:
    """The fixtures of *source* that call ``create_engine`` and never ``dispose``."""
    return [
        f.name
        for f in ast.walk(ast.parse(source))
        if isinstance(f, ast.FunctionDef)
        and any("fixture" in ast.unparse(d) for d in f.decorator_list)
        and any(_is_engine(n) for n in ast.walk(f))
        and not any(isinstance(n, ast.Attribute) and n.attr == "dispose" for n in ast.walk(f))
    ]


def test_each_fixture_that_makes_an_engine_closes_it():
    found = {}
    for path in sorted(_HERE.glob("test_*.py")):
        source = path.read_text(encoding="utf-8")
        if "CUSTOMER_CONSOLE_DATABASE_URL" in source and (names := _left_open(source)):
            found[path.name] = names
    assert not found, "yield the engine, then call eng.dispose()"


@pytest.mark.parametrize(("body", "want"), [
    ("    return create_engine(URL)", ["db"]),
    ("    eng = sa.create_engine(URL)\n    yield eng", ["db"]),
    ("    eng = create_engine(URL)\n    yield eng\n    eng.dispose()", []),
])
def test_the_check_can_fail(body, want):
    assert _left_open(f"@pytest.fixture\ndef db():\n{body}\n") == want
