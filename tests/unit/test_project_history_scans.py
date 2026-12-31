"""WS-39 LOG-1 — the history of a project: the two fences that read the source.

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.9. The flag has one
reader, and each body that a writer puts on a project has its own words. The
route has its tests in ``test_project_history_r8.py``. These two read no
database, so they have a file of their own (``affected_tests`` counts an R8
file that lists the tree as a scanner).

* M6. Take one row out of ``_BODIES`` -> the words test goes red.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

_ROOT = Path(__file__).resolve().parents[2]
_PROJECTS = _ROOT / "apps" / "services" / "gateway" / "gateway" / "routes" / "projects"


def _say(body: str) -> str:
    from gateway.routes.projects import project_history

    row = SimpleNamespace(type="system", body=body)
    return project_history._sentence(row, {}, "project", lambda subject: subject)


def test_the_flag_has_one_reader_in_the_tree() -> None:
    readers = []
    for base in (_ROOT / "apps", _ROOT / "packages"):
        for path in base.rglob("*.py"):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            if "projects_history_orgs" in path.read_text(encoding="utf-8", errors="replace"):
                readers.append(path.relative_to(_ROOT).as_posix())
    assert sorted(readers) == [
        "apps/services/gateway/gateway/routes/projects/project_history.py",
        "packages/acb_common/acb_common/flag_registry.py",
    ], readers


def _sample(node: ast.expr) -> list[str]:
    """Each text that a ``body=`` expression can give, with a sample in the
    place of each value."""
    if isinstance(node, ast.Constant):
        return [str(node.value)]
    if isinstance(node, ast.IfExp):
        return _sample(node.body) + _sample(node.orelse)
    if isinstance(node, ast.BinOp):
        return [a + b for a in _sample(node.left) for b in _sample(node.right)]
    if isinstance(node, ast.Name):
        assert node.id == "CONVERTED_BODY", node.id
        from gateway.routes.projects.tree import CONVERTED_BODY

        return [CONVERTED_BODY]
    assert isinstance(node, ast.JoinedStr), ast.dump(node)
    said = [""]
    for part in node.values:
        if isinstance(part, ast.Constant):
            values = [str(part.value)]
        else:
            source = ast.unparse(part)
            values = (
                ["On track", "At risk", "Off track"] if "HEALTH_LABELS" in source
                else ["archived", "deleted"] if "outcome" in source
                else ["3"] if "remapped" in source or "written" in source
                else ["someone@x.test"] if "subject" in source
                else ["A 'quoted' name"])
        said = [a + b for a in said for b in values]
    return said


def test_each_body_that_a_writer_puts_on_a_project_has_its_own_words() -> None:
    """A new writer of a project row adds its words to ``_BODIES``. Without
    them the row says "Changed the project", which tells a member nothing."""
    bodies: list[tuple[str, str]] = []
    for path in sorted(_PROJECTS.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call)
                    and getattr(node.func, "id", "") == "record_activity"):
                continue
            named = {k.arg: k.value for k in node.keywords}
            if "project_id" in named and "task_id" not in named and "body" in named:
                bodies += [(path.name, b) for b in _sample(named["body"])]
    assert len(bodies) >= 20, "the scan lost the writers"
    plain = [b for b in bodies if _say(b[1]) == "Changed the project"]
    assert plain == [], plain
    for name, body in bodies:
        said = _say(body)
        assert "A 'quoted' name" not in said or "area" in said, (name, said)
