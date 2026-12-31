"""STU-CAP-1 (task 7349): the checks of a whole app run in a thread.

A manifest may take 1 MiB and the files of an app 5 MiB. Their checks are pure
Python and take up to some seconds. The gateway is ONE process, so a check on
the event loop holds each request of each tenant. This fence reads the source:
an ``async def`` of the package store or of its routes never CALLS one of the
checks. It passes the function to ``asyncio.to_thread``.

The mutation: put ``check_manifest(manifest)`` back in ``update_manifest``, and
the first test goes red.
"""

import ast
from pathlib import Path

import pytest

GATEWAY = Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway"
FILES = ("studio/packages_store.py", "routes/studio/packages.py")
HEAVY = {"check_manifest", "check_draft_files", "_check_publishable", "_join_checked"}


def _name(node: ast.expr) -> str:
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def _on_the_loop(source: str) -> list[tuple[str, str, int]]:
    """Each direct call of a heavy check in the body of an ``async def``."""
    found: list[tuple[str, str, int]] = []

    def walk(node: ast.AST, owner: str | None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.AsyncFunctionDef):
                walk(child, child.name)
            elif isinstance(child, ast.FunctionDef | ast.Lambda):
                walk(child, None)
            else:
                if owner and isinstance(child, ast.Call) and _name(child.func) in HEAVY:
                    found.append((owner, _name(child.func), child.lineno))
                walk(child, owner)

    walk(ast.parse(source), None)
    return found


@pytest.mark.parametrize("name", FILES)
def test_no_async_function_runs_a_whole_app_check_on_the_loop(name):
    source = (GATEWAY / name).read_text(encoding="utf-8")
    assert _on_the_loop(source) == []
    assert "asyncio.to_thread(" in source


def test_the_reader_sees_a_direct_call_and_takes_a_thread():
    bad = "async def save(m):\n    return store.check_manifest(m)\n"
    good = "async def save(m):\n    return await asyncio.to_thread(store.check_manifest, m)\n"
    assert _on_the_loop(bad) == [("save", "check_manifest", 2)]
    assert _on_the_loop(good) == []
