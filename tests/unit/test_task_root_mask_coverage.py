"""Task 6656 (row HP-3b, B3): each task that goes out passes the root mask.

``project_management_app.md`` §14.9 rule 4: a hidden space is never named. A
``pm_tasks`` row holds ``root_project_id``, the space above the project of the
task. ``core.mask_task_roots`` nulls the id of a hidden root. This source fence
holds a new route to it, for the shapes below. The real visibility runs in
``test_hidden_task_root_r8.py``.

The rule reads the gateway, and it holds no list of routes:

1. A function that uses ``TaskModel``, or an alias of it, makes a RAW wire
   row, with the real root. That is ``row_to_dict(…, TaskModel)``,
   ``TaskModel(**…).model_dump()`` and ``TaskModel.model_validate(…)``. An
   annotation is no use. The function must pass the row to ``mask_task_roots``
   or to ``drop_task_roots``. When it does not, each of its callers must.
   ``task_rows`` and ``task_row`` do both steps, so a route uses those.
2. A 412 body of a task comes from ``require_task_precondition`` only.
3. Only the feeds named below may drop the root and not mask it.
4. In a module that names ``pm_tasks`` or the root, ``r._mapping`` and
   ``r._asdict()`` are a whole row. Only the functions of ``WHOLE_ROW`` use one.
5. Outside ``core.py``, a dict display or a ``dict(…)`` call that holds the key
   ``root_project_id`` is in a function of ``ROOT_KEY`` only.

**The limits.** The fence reads one function at a time, and it follows a raw
row up one caller. It does not see a key that a statement adds later
(``row["root_project_id"] = …``), a key or a model held in a variable, a second
model with the same field, a JSON body that SQL builds, or the root id in a
text or under another name. It does not check that the mask got the raw row,
only that the function calls it. The R8 file and the review hold those.

**The mutations (R7).** Each one turned the named test red.

* M20. ``delta.py``: build the page with ``row_to_dict(r, TaskModel)``.
  ``test_each_raw_task_row_passes_the_mask``.
* M21. ``personal.my_calendar``: drop its ``mask_task_roots`` call.
  ``test_each_raw_task_row_passes_the_mask``.
* M22. ``tasks.patch_task``: call ``require_precondition`` with the plain row.
  ``test_a_412_of_a_task_comes_from_the_one_helper``.
* M29. ``delta.py``: build the page with ``dict(r._mapping)``.
  ``test_a_whole_row_goes_out_of_the_named_functions_only``.
* M30. ``delta.py``: build the page with ``TaskModel.model_validate``.
  ``test_each_raw_task_row_passes_the_mask``.
* M31. ``delta.py``: build the page with a dict that holds the root.
  ``test_the_root_key_is_in_the_named_functions_only``.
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

#: The functions that turn a whole result row into a dict. None reads a task:
#: a reminder card, and the records that a team channel message names.
WHOLE_ROW = {
    "routes/projects/reminders.py:my_open_cards",
    "team_channels/read_scope.py:_readable",
    "team_channels/read_scope.py:reads_record",
    "team_channels/read_scope.py:asker_opens_record",
}

#: The functions that write the key ``root_project_id`` in a dict. The first one
#: counts the roots, and its answer does not hold them. The others make the
#: values of an INSERT or an UPDATE.
ROOT_KEY = {
    "routes/projects/analytics_conflicts.py:conflicts_body",
    "routes/projects/import_writer.py:_write_tasks",
    "routes/projects/intake.py:capture_task_in",
    "routes/projects/personal.py:create_personal_task",
    "routes/projects/tasks.py:_cross_root_values",
}

Func = ast.FunctionDef | ast.AsyncFunctionDef


@cache
def _functions() -> dict[tuple[str, str], Func]:
    out: dict[tuple[str, str], Func] = {}
    for path in sorted(GATEWAY.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if not any(w in source for w in (
                "TaskModel", "_project_task", "task_root", "pm_tasks", "root_project_id",
                *MASKS)):
            continue
        out.update(_index(path.relative_to(GATEWAY).as_posix(), source))
    return out


def _index(path: str, source: str) -> dict[tuple[str, str], Func]:
    """The functions of one module. Each alias of ``TaskModel`` reads as its name."""
    tree = ast.parse(source)
    aliases = {a.asname for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
               for a in n.names if a.name == "TaskModel" and a.asname}
    aliases |= {t.id for n in tree.body if isinstance(n, ast.Assign) and _names_the_model(n.value)
                for t in n.targets if isinstance(t, ast.Name)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id in aliases:
            n.id = "TaskModel"
    # Two functions of one name (a method, a nested one) must both be read.
    out: dict[tuple[str, str], Func] = {}
    for n in ast.walk(tree):
        if isinstance(n, Func):
            twin = (path, n.name) in out
            out[(path, f"{n.name}@{n.lineno}" if twin else n.name)] = n
    return out


def _names_the_model(node: ast.AST) -> bool:
    return isinstance(node, (ast.Name, ast.Attribute)) and (
        getattr(node, "id", "") or getattr(node, "attr", "")) == "TaskModel"


def _called(node: ast.AST) -> set[str]:
    names = set()
    for c in ast.walk(node):
        if isinstance(c, ast.Call):
            f = c.func
            names.add(f.id if isinstance(f, ast.Name) else getattr(f, "attr", ""))
    return names


def _is_raw(node: ast.AST) -> bool:
    """True when the body uses ``TaskModel`` for more than an annotation."""
    notes = {id(x) for n in ast.walk(node)
             for note in (getattr(n, "annotation", None), getattr(n, "returns", None)) if note
             for x in ast.walk(note)}
    return any(_names_the_model(n) and id(n) not in notes for n in ast.walk(node))


def _is_whole_row(node: ast.AST) -> bool:
    return any(isinstance(n, ast.Attribute) and n.attr in ("_mapping", "_asdict")
               for n in ast.walk(node))


def _has_root_key(node: ast.AST) -> bool:
    return any(
        (isinstance(n, ast.Dict) and any(
            isinstance(k, ast.Constant) and k.value == "root_project_id" for k in n.keys))
        or (isinstance(n, ast.Call) and getattr(n.func, "id", "") == "dict"
            and any(k.arg == "root_project_id" for k in n.keywords))
        for n in ast.walk(node))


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


def test_the_fence_finds_each_raw_shape() -> None:
    functions = _index("x.py", (
        "from core import TaskModel as T\n"
        "Wire = core.TaskModel\n"
        "def dumped():\n    return TaskModel(**r).model_dump()\n"
        "def validated():\n    return [core.TaskModel.model_validate(r) for r in rows]\n"
        "def imported():\n    return row_to_dict(r, T)\n"
        "def assigned():\n    return row_to_dict(r, Wire)\n"
        "def local():\n    M = TaskModel\n    return row_to_dict(r, M)\n"
        "def noted(r: TaskModel) -> TaskModel:\n    return r.title\n"
        "def mapped():\n    return dict(r._mapping)\n"
        "def as_dict():\n    return r._asdict()\n"
        "def display():\n    return {'root_project_id': str(r.root_project_id)}\n"
        "def called():\n    return dict(root_project_id=r.x)\n"
    ))
    assert {n for (_, n), f in functions.items() if _is_raw(f)} == {
        "dumped", "validated", "imported", "assigned", "local"}
    assert {n for (_, n), f in functions.items() if _is_whole_row(f)} == {"mapped", "as_dict"}
    assert {n for (_, n), f in functions.items() if _has_root_key(f)} == {"display", "called"}


def test_a_whole_row_goes_out_of_the_named_functions_only() -> None:
    assert {f"{p}:{n}" for (p, n), f in _functions().items() if _is_whole_row(f)} == WHOLE_ROW, (
        "A whole row of pm_tasks holds the root. Build it with core.task_rows.")


def test_the_root_key_is_in_the_named_functions_only() -> None:
    assert {f"{p}:{n}" for (p, n), f in _functions().items()
            if _has_root_key(f) and p != "routes/projects/core.py"} == ROOT_KEY, (
        "Do not send root_project_id by hand. Build the task with core.task_rows.")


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
