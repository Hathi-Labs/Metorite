"""Task 6656 (row HP-3b, B3): each task that goes out passes the root mask.

``project_management_app.md`` §14.9 rule 4: a hidden space is never named. A
``pm_tasks`` row holds ``root_project_id``, the space above the project of the
task. ``core.mask_task_roots`` nulls the id of a hidden root. This source fence
holds each route to it, so a new route cannot send the plain row. The real
visibility runs in ``test_hidden_task_root_r8.py``.

The rule reads the gateway, and it holds no list of routes:

1. ``row_to_dict(…, TaskModel)`` is a RAW wire row, with the real root. A
   function that makes one must pass it to ``mask_task_roots`` or to
   ``drop_task_roots``. When it does not, each of its callers must.
   ``task_rows`` and ``task_row`` do both steps, so a route uses those.
2. A 412 body of a task comes from ``require_task_precondition`` only.
3. Only the feeds named below may drop the root and not mask it.

**The mutations (R7).** Each one turned the named test red.

* M20. ``delta.py``: build the page with ``row_to_dict(r, TaskModel)``.
  ``test_each_raw_task_row_passes_the_mask``.
* M21. ``personal.my_calendar``: drop its ``mask_task_roots`` call.
  ``test_each_raw_task_row_passes_the_mask``.
* M22. ``tasks.patch_task``: call ``require_precondition`` with the plain row.
  ``test_a_412_of_a_task_comes_from_the_one_helper``.
"""

from __future__ import annotations

import ast
from functools import cache
from pathlib import Path

GATEWAY = Path(__file__).parents[2] / "apps/services/gateway/gateway"

#: What makes a raw row safe.
MASKS = {"mask_task_roots", "drop_task_roots"}

#: The feeds of My Day. No reader of their rows uses the root, and a mask
#: would cost each load a visibility read. The other two mask when the caller
#: gives a reader, and drop the root when it does not.
MAY_DROP = {
    "my_due_rows", "my_quiet_tasks", "my_unblocked_since", "my_due_ahead",
    "led_projects_for", "_read_my_task",
}

#: The modules whose ``require_precondition`` is about another kind of row.
NOT_A_TASK = {"core.py", "tree.py", "cycles.py"}

Func = ast.FunctionDef | ast.AsyncFunctionDef


@cache
def _functions() -> dict[tuple[str, str], Func]:
    out: dict[tuple[str, str], Func] = {}
    for path in sorted(GATEWAY.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if not any(w in source for w in ("TaskModel", "_project_task", "task_root", *MASKS)):
            continue
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, Func):
                out[(path.relative_to(GATEWAY).as_posix(), node.name)] = node
    return out


def _called(node: ast.AST) -> set[str]:
    names = set()
    for c in ast.walk(node):
        if isinstance(c, ast.Call):
            f = c.func
            names.add(f.id if isinstance(f, ast.Name) else getattr(f, "attr", ""))
    return names


def _is_raw(node: ast.AST) -> bool:
    """A call of ``row_to_dict`` or ``row_to_model`` on ``TaskModel``."""
    return any(
        isinstance(c, ast.Call)
        and (getattr(c.func, "id", "") or getattr(c.func, "attr", ""))
        in ("row_to_dict", "row_to_model")
        and any(isinstance(a, (ast.Name, ast.Attribute))
                and (getattr(a, "id", "") or getattr(a, "attr", "")) == "TaskModel"
                for a in [*c.args, *(k.value for k in c.keywords)])
        for c in ast.walk(node)
    )


def unmasked(functions: dict[tuple[str, str], Func]) -> list[str]:
    """The functions that hand out a raw task row with no mask."""
    bad = []
    for (path, name), fn in functions.items():
        if not _is_raw(fn) or _called(fn) & MASKS:
            continue
        callers = [(p, n, f) for (p, n), f in functions.items()
                   if n != name and name in _called(f)]
        if not callers:
            bad.append(f"{path}:{name}")
        bad += [f"{p}:{n} (through {name})" for p, n, f in callers
                if not _called(f) & MASKS]
    return sorted(bad)


def test_each_raw_task_row_passes_the_mask() -> None:
    assert unmasked(_functions()) == [], (
        "Build a task that goes out with core.task_rows or core.task_row. A plain "
        "row_to_dict(…, TaskModel) sends the id of a space that the reader may not see.")


def test_the_fence_finds_a_raw_row() -> None:
    """The fence sees a raw row in a route, and one behind a projection."""
    tree = ast.parse(
        "async def route():\n    return row_to_dict(r, TaskModel)\n"
        "def shape(r):\n    return row_to_dict(r, core.TaskModel)\n"
        "async def other():\n    return shape(r)\n"
        "async def good():\n    return await mask_task_roots(db, vis, [shape(r)])\n"
    )
    found = {("x.py", n.name): n for n in ast.walk(tree) if isinstance(n, Func)}
    assert unmasked(found) == ["x.py:other (through shape)", "x.py:route"]
    raw = {name for (path, name), fn in _functions().items() if _is_raw(fn)}
    assert raw == {"task_rows", "_project_task"}, (
        "A new projection of a raw row. Check that the mask is on the rows that go out.")


def test_only_the_named_feeds_drop_the_root() -> None:
    droppers = {name for (_, name), fn in _functions().items()
                if "drop_task_roots" in _called(fn)}
    assert droppers == MAY_DROP


def test_a_412_of_a_task_comes_from_the_one_helper() -> None:
    """No module of the Projects routes calls ``require_precondition`` for a
    task. The helper builds the body on the 412 path, through the mask."""
    bad = []
    for path in sorted((GATEWAY / "routes/projects").glob("*.py")):
        if path.name in NOT_A_TASK:
            continue
        if "require_precondition" in _called(ast.parse(path.read_text(encoding="utf-8"))):
            bad.append(path.name)
    assert bad == []
