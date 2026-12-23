"""SHARE-4 — each writer that can end the access of a member ends the run-as
consent too (the fence of R7).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-4.md`` (task 6555). Code:
``gateway/routes/admin/_run_as.py``. The R8 half is
``test_studio_run_as_access_r8.py``.

The scan reads the SQL of the gateway and of ``acb_auth``. A function that
writes a status, a role, an override or a group membership must call
``end_lost_run_as``, or :data:`EXEMPT` must name it with a reason. A new writer
is in neither place, so it fails here.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TREES = (ROOT / "apps" / "services" / "gateway" / "gateway",
         ROOT / "packages" / "acb_auth" / "acb_auth")

#: A statement that can take access away, or give it.
_WRITES = re.compile(
    r"(?:UPDATE|DELETE\s+FROM|INSERT\s+INTO)\s+"
    r"(user_role|user_permission_override|org_role_permission|org_group_member|org_role|org_group)\b"
    r"|UPDATE\s+app_user\s+SET\s+status\b|DELETE\s+FROM\s+app_user\b", re.I)

#: ``<file>::<function>`` -> why this writer ends no access, or who ends it.
EXEMPT = {
    "_common.py::set_roles": "each caller calls end_lost_run_as, see test_each_caller_of_set_roles",
    "groups.py::create_group": "a new group has no member",
    "groups.py::update_group": "it writes the name and the text of a group, never its slug",
    "groups.py::delete_group": "the route refuses a group that still has a member",
    "groups.py::add_group_member": "it gives a group and an allow, and takes nothing away",
    "roles.py::create_role": "a new role has no holder",
    "roles.py::delete_role": "the route refuses a role that a member still holds",
    "access.py::<module>": "the first owner and the invited member who signs in: both give access",
}


def _writers() -> dict[str, str]:
    """Each function whose text holds a write, with its source."""
    found: dict[str, str] = {}
    for tree in TREES:
        for path in sorted(tree.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            if not _WRITES.search(" ".join(source.split())):
                continue
            module = ast.parse(source)
            spans = [n for n in ast.walk(module)
                     if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
            for node in ast.walk(module):
                if not (isinstance(node, ast.Constant) and isinstance(node.value, str)
                        and _WRITES.search(" ".join(node.value.split()))):
                    continue
                inside = [f for f in spans if f.lineno <= node.lineno <= (f.end_lineno or 0)]
                inner = max(inside, key=lambda f: f.lineno, default=None)
                if inner is not None and ast.get_docstring(inner, clean=False) == node.value:
                    continue
                if inner is None and ast.get_docstring(module, clean=False) == node.value:
                    continue
                name = "<module>" if inner is None else inner.name
                found[f"{path.name}::{name}"] = (
                    "" if inner is None else ast.get_source_segment(source, inner) or "")
    return found


def test_each_writer_of_access_ends_the_run_as_consent():
    writers = _writers()
    missing = sorted(k for k, body in writers.items()
                     if k not in EXEMPT and "end_lost_run_as(" not in body)
    assert not missing, (
        f"{missing} write the access of a member and never call _run_as.end_lost_run_as. "
        "Call it after the write, in the same transaction, or add an EXEMPT reason.")


def test_the_scan_finds_the_writers_that_call_it():
    """A scan that finds nothing passes, so name what it must find."""
    writers = _writers()
    calls = {k for k, body in writers.items() if "end_lost_run_as(" in body}
    assert {"members.py::update_member", "members.py::remove_member_rows",
            "members.py::set_member_overrides", "groups.py::remove_group_member",
            "roles.py::update_role"} <= calls


def test_each_exemption_still_names_a_writer():
    assert sorted(set(EXEMPT) - set(_writers())) == []


def test_each_caller_of_set_roles_ends_the_consent():
    """``set_roles`` replaces the roles. The operator door only adds the owner
    role to the roles of before, so it takes nothing away."""
    for tree in TREES:
        for path in sorted(tree.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            if "await set_roles(" not in source:
                continue
            for node in ast.walk(ast.parse(source)):
                if not isinstance(node, ast.AsyncFunctionDef):
                    continue
                body = ast.get_source_segment(source, node) or ""
                if "await set_roles(" not in body or path.name == "operator.py":
                    continue
                assert "end_lost_run_as(" in body, f"{path.name}::{node.name}"
