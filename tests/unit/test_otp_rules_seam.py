"""SEAM: one set of numbers for a sign-in code by mail (OPC-PK-1a, task 7028).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §8.1 and threat T25.
``acb_auth.email_otp`` runs the live sign-in of the customers on both brands,
so this file pins each value that it had before the move.

This file holds both halves, and threat T26: no file of the Console imports
``acb_auth``. ``customer_console.operator_code`` is the Console half (OPC-PK-1b).
No case needs a database.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from acb_auth import email_otp
from acb_common import otp_rules

_REPO = Path(__file__).resolve().parents[2]
_RULES = _REPO / "packages/acb_common/acb_common/otp_rules.py"
_EMAIL_OTP = _REPO / "packages/acb_auth/acb_auth/email_otp.py"

#: The owner's numbers of 2026-08-23 (B3). A new value is an owner decision.
_NUMBERS = {
    "VERIFY_MAX_ATTEMPTS": 5,
    "VERIFY_WINDOW_S": 600,
    "SEND_MAX_PER_WINDOW": 3,
    "SEND_WINDOW_S": 3600,
}
_CONSOLE = _REPO / "apps/services/customer_console/customer_console"
_FUNCTIONS = {"canonical_identifier", "send_allowed", "try_allowed"}


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _defined(tree: ast.AST) -> set[str]:
    """Each name that *tree* binds itself. An import is not a definition."""
    names = {
        node.id for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
    }
    return names | {
        node.name for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
    }


@pytest.mark.parametrize(("name", "value"), sorted(_NUMBERS.items()))
def test_each_number_keeps_its_value(name: str, value: int) -> None:
    assert getattr(otp_rules, name) == value
    assert getattr(email_otp, name) == value


def test_the_customer_code_defines_no_rule_of_its_own() -> None:
    tree = _tree(_EMAIL_OTP)
    assert not _defined(tree) & (set(_NUMBERS) | _FUNCTIONS)
    imported = {
        alias.name for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "acb_common.otp_rules"
        for alias in node.names if alias.asname in (None, alias.name)
    }
    assert imported == set(_NUMBERS) | _FUNCTIONS


def test_each_moved_name_has_an_explicit_re_export() -> None:
    """``X as X`` is the form that mypy accepts as a re-export.

    The gateway route and 3 test files read these names from ``email_otp``.
    """
    exported = {
        alias.name for node in ast.walk(_tree(_EMAIL_OTP))
        if isinstance(node, ast.ImportFrom) and node.module == "acb_common.otp_rules"
        for alias in node.names if alias.asname == alias.name
    }
    assert exported == {*_NUMBERS, "canonical_identifier"}


def test_the_customer_code_compares_through_the_seam() -> None:
    """The three limits are ``used >= 3``, ``spent >= 5`` and ``charged >= 5``.

    Each one is ``not send_allowed(...)`` or ``not try_allowed(...)`` now, and
    no comparison names a number.
    """
    tree = _tree(_EMAIL_OTP)
    refused = sorted(
        ast.unparse(node.operand) for node in ast.walk(tree)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not)
        and isinstance(node.operand, ast.Call)
        and ast.unparse(node.operand.func) in {"send_allowed", "try_allowed"}
    )
    assert refused == ["send_allowed(used)", "try_allowed(charged)", "try_allowed(spent)"]
    calls = [
        node for node in ast.walk(tree) if isinstance(node, ast.Call)
        and ast.unparse(node.func) in {"send_allowed", "try_allowed"}
    ]
    assert len(calls) == 3
    compared = {
        name.id for node in ast.walk(tree) if isinstance(node, ast.Compare)
        for name in ast.walk(node) if isinstance(name, ast.Name)
    }
    assert not compared & set(_NUMBERS)


@pytest.mark.parametrize(
    ("raw", "canonical"),
    [
        ("Alice@X.com", "alice@x.com"),
        ("  alice@x.com\n", "alice@x.com"),
        ("alice@x.com", "alice@x.com"),
        ("   ", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_the_canonical_form(raw: str | None, canonical: str) -> None:
    assert otp_rules.canonical_identifier(raw) == canonical
    assert email_otp.canonical_identifier is otp_rules.canonical_identifier


def test_the_third_send_passes_and_the_fourth_does_not() -> None:
    assert otp_rules.send_allowed(2) is True and otp_rules.send_allowed(3) is False
    assert [otp_rules.send_allowed(n) for n in range(5)] == [True, True, True, False, False]


def test_the_fifth_try_passes_and_the_sixth_does_not() -> None:
    assert otp_rules.try_allowed(4) is True and otp_rules.try_allowed(5) is False
    assert [otp_rules.try_allowed(n) for n in range(7)] == [True] * 5 + [False] * 2


class _Answer:
    def __init__(self, value: int) -> None:
        self._value = value

    def scalar_one(self) -> int:
        return self._value


class _Session:
    """Answers each count with one number, and keeps the parameters."""

    def __init__(self, count: int) -> None:
        self.count = count
        self.params: dict[str, Any] = {}

    async def execute(self, _sql: Any, params: dict[str, Any]) -> _Answer:
        self.params = params
        return _Answer(self.count)


async def test_the_send_gate_asks_the_seam() -> None:
    """The window, the limit and the message are those of before the move.

    ``test_email_otp_token.py`` proves both limits on a real Postgres.
    """
    from datetime import UTC, datetime

    expires = datetime(2026, 12, 28, tzinfo=UTC)
    sql = email_otp._ROW_COUNT_SQL
    session = _Session(2)
    await email_otp._gate_send(session, "a@example.test", expires, sql=sql)
    assert session.params["window_s"] == 3600.0
    with pytest.raises(email_otp.OtpRateLimited) as caught:
        await email_otp._gate_send(_Session(3), "a@example.test", expires, sql=sql)
    assert caught.value.code == "SendRateLimited"
    assert caught.value.detail == "3 codes already sent to this address in the last 60 minutes"


def test_the_seam_is_pure() -> None:
    """No database, no I/O and no plane: it imports nothing at all."""
    imports = [n for n in ast.walk(_tree(_RULES)) if isinstance(n, ast.Import | ast.ImportFrom)]
    assert [ast.unparse(n) for n in imports] == ["from __future__ import annotations"]


def _imported_roots(tree: ast.AST) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def test_both_planes_read_one_set_of_numbers() -> None:
    """T25. Each name that the Console holds is the OBJECT of the seam."""
    from customer_console import operator_code

    held = {n for n in (*_NUMBERS, *_FUNCTIONS) if hasattr(operator_code, n)}
    assert held == {"SEND_WINDOW_S", "VERIFY_WINDOW_S", *_FUNCTIONS}
    for name in held:
        assert getattr(operator_code, name) is getattr(otp_rules, name), name
        assert getattr(email_otp, name) is getattr(otp_rules, name), name


def test_the_console_defines_no_number_of_its_own() -> None:
    """No Console file binds a name of the seam, and the code store asks the seam.

    The two counts of 3 and 5 stay inside ``send_allowed`` and ``try_allowed``.
    The two windows go to the SQL as the names, so no literal can differ.
    """
    names = set(_NUMBERS) | _FUNCTIONS
    files = [p for p in _CONSOLE.rglob("*.py") if "__pycache__" not in p.parts]
    assert {p.name: _defined(_tree(p)) & names for p in files if _defined(_tree(p)) & names} == {}

    tree = _tree(_CONSOLE / "operator_code.py")
    imported = {
        alias.name for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "acb_common.otp_rules"
        for alias in node.names
    }
    assert imported == names - {"SEND_MAX_PER_WINDOW", "VERIFY_MAX_ATTEMPTS"}
    calls = {
        ast.unparse(node.func).split(".")[-1]: node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    }
    assert {"send_allowed", "try_allowed"} <= set(calls)
    windows = {
        name: next(ast.unparse(k.value) for k in calls[name].keywords if k.arg == "window_s")
        for name in ("operator_code_sends", "operator_code_tries")
    }
    assert windows == {"operator_code_sends": "SEND_WINDOW_S",
                       "operator_code_tries": "VERIFY_WINDOW_S"}


def test_the_console_does_not_import_acb_auth() -> None:
    """T26. ``acb_auth`` opens the tenant database, and the Console has its own.

    It reads the syntax tree, so an import inside a function counts too.
    """
    assert "acb_auth" in _imported_roots(ast.parse("def f():\n    from acb_auth.x import y"))
    files = [p for p in _CONSOLE.rglob("*.py") if "__pycache__" not in p.parts]
    assert _CONSOLE / "operator_mail.py" in files and len(files) > 40
    assert [p.name for p in files if "acb_auth" in _imported_roots(_tree(p))] == []
