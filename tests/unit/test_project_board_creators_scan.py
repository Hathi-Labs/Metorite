"""Task 6725: each function that makes a project or a folder makes its Board view.

Spec: ``project-docs/specs/project_management_app.md`` §3.9. This test reads the
source of ``apps/services`` and needs no database. It is a file of its own, so
the test picker does not run the database tests of
``test_project_board_views_r8.py`` for each Python change (CIV-3d, CIV-33d).

**Mutation (R7).** One creator loses ``seed_order_board``: the test goes red.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
_PROJECTS = _REPO / "apps/services/gateway/gateway/routes/projects"

#: Each function that inserts a node, and what gives that node its board.
CREATORS = {
    ("tree.py", "create_node_in"): {"seed_order_board", "_seed_root"},
    ("import_writer.py", "_write_nodes"): {"seed_order_board", "_seed_root"},
    ("personal.py", "ensure_personal_project"): {"seed_order_board"},
    ("personal.py", "mint_personal_child"): {"seed_order_board"},
    ("item_lens.py", "plan_apply"): {"seed_order_board"},
}


def _calls(node: ast.AST) -> list[ast.Call]:
    return [n for n in ast.walk(node) if isinstance(n, ast.Call)]


def _name(call: ast.Call) -> str:
    return getattr(call.func, "id", getattr(call.func, "attr", ""))


def _functions(path: Path) -> list[Any]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef)]


def test_each_creator_of_a_node_makes_its_board() -> None:
    found = {}
    for path in (_REPO / "apps/services").rglob("*.py"):
        if ".venv" in path.parts or "pm_projects" not in (src := path.read_text(encoding="utf-8")):
            continue
        assert "INSERT INTO pm_projects " not in src, f"{path}: use core.insert_row"
        for fn in _functions(path):
            if any(_name(c) == "insert_row" and any(
                isinstance(a, ast.Constant) and a.value == "pm_projects" for a in c.args)
                for c in _calls(fn)
            ):
                found[(path.name, fn.name)] = {
                    _name(c) for c in _calls(fn)} & {"seed_order_board", "_seed_root"}
    assert found == CREATORS
    # The import and the route seed a root through `_seed_root`, and each other
    # node here. A wrong test leaves a folder with no board, or a root with two.
    guards = {}
    for name, function in (("import_writer.py", "_write_nodes"), ("tree.py", "create_node_in")):
        fn = next(f for f in _functions(_PROJECTS / name) if f.name == function)
        for node in ast.walk(fn):
            for branch, body in (("then", getattr(node, "body", [])),
                                 ("else", getattr(node, "orelse", []))):
                if isinstance(node, ast.If) and any(
                    isinstance(s, ast.Expr) and isinstance(s.value, ast.Await)
                    and _name(s.value.value) in {"seed_order_board", "_seed_root"} for s in body
                ):
                    call = next(_name(s.value.value) for s in body if isinstance(s, ast.Expr)
                                and isinstance(s.value, ast.Await))
                    guards[(function, call)] = (ast.unparse(node.test), branch)
    assert guards == {
        ("_write_nodes", "seed_order_board"): ("spec.kind != 'space'", "then"),
        ("_write_nodes", "_seed_root"): ("spec.kind == 'space'", "then"),
        ("create_node_in", "_seed_root"): ("parent_id is None", "then"),
        ("create_node_in", "seed_order_board"): ("parent_id is None", "else"),
    }
    root = next(f for f in _functions(_PROJECTS / "tree.py") if f.name == "_seed_root")
    assert [_name(c) for c in _calls(root)].count("seed_order_board") == 1
