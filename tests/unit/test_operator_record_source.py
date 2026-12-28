"""The source fences of the record — OPC-ID-3, task 6971.

Spec: ``operator_signin_and_record.md`` §7.1 done-whens 16, 17 and 21. The
behaviour is in ``test_operator_record.py`` (R8). These read the source only,
so they need no database.
"""
from __future__ import annotations

import ast
import pathlib
import re

from customer_console.audit import TARGET_KINDS

_CC = (
    pathlib.Path(__file__).resolve().parents[2]
    / "apps" / "services" / "customer_console" / "customer_console"
)


def _calls() -> list[tuple[str, ast.Call]]:
    """Each call that leads to a record, in each module of the service."""
    names = {"_audit", "_audit_try", "_record", "write_audit"}
    return [
        (f"{path.name}:{node.lineno}", node)
        for path in sorted(_CC.glob("**/*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id in names
    ]


def test_each_call_names_a_target():
    """``_audit_refusals``, ``_audit_try`` and ``_record`` swallow each error, so
    a missing target there would lose the record with no sign of it."""
    calls = _calls()
    assert len(calls) >= 70, "the fence reads too few calls: did a writer change its name?"
    bad = []
    for where, call in calls:
        # `app_releases._audit` takes no target: it computes one for its callers,
        # and its own call of `write_audit` is in this list.
        if where.startswith("app_releases.py") and call.func.id == "_audit":
            continue
        given = {k.arg: k.value for k in call.keywords}
        kind = given.get("target_kind")
        if kind is None or "target_id" not in given:
            bad.append(f"{where} names no target")
        elif isinstance(kind, ast.Constant):
            if kind.value not in TARGET_KINDS:
                bad.append(f"{where} says {kind.value!r}, which TARGET_KINDS does not hold")
        elif not (isinstance(kind, ast.Name) and kind.id == "target_kind"):
            bad.append(f"{where} computes the kind, so nobody can check it")
    assert not bad, "\n".join(bad)


def test_the_word_staff_has_three_homes():
    """The session property, and the two rows of the sign-in that MAKES the
    session. A fourth home is a place that could forge a staff record."""
    homes = []
    for path in sorted(_CC.glob("**/*.py")):
        for fn in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for node in ast.walk(fn):
                made = (
                    isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "Actor"
                    and any(isinstance(a, ast.Constant) and a.value == "staff"
                            for a in [*node.args, *(k.value for k in node.keywords)])
                )
                if made or (fn.name == "actor_kind" and isinstance(node, ast.Constant)
                            and node.value == "staff"):
                    homes.append(f"{path.name}:{fn.name}")
    assert homes == ["auth.py:actor_kind", "main.py:operator_sign_in", "main.py:operator_sign_in"]


def test_one_insert_of_control_audit_in_the_service():
    homes = [
        path.name
        for path in sorted(_CC.glob("**/*.py"))
        for _ in re.finditer(r"INSERT\s+INTO\s+control_audit\b",
                             path.read_text(encoding="utf-8"), re.IGNORECASE)
    ]
    assert homes == ["audit.py"]
