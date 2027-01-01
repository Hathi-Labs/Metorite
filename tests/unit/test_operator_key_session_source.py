"""A route that makes a key or an elevation window for staff reads the session after the
write (WS-31, tasks 7109 and 7244).

The rule is in ``apps/AGENTS.md``, at ``main._live_caller``. Each write of a
credential or a window in ``main.py`` has a call of ``main._live_caller`` after it, in the same
transaction. The last test is the time limit of an ask. This file reads the source and
needs no database.
"""
from __future__ import annotations

import ast
import pathlib
import re

import pytest

_REPO = pathlib.Path(__file__).resolve().parents[2]
_CONSOLE = _REPO / "apps" / "services" / "customer_console" / "customer_console"
_MAIN, _STORE = _CONSOLE / "main.py", _CONSOLE / "store.py"
_STAFF_APP = _REPO / "workbench" / "operator_console" / "src" / "lib" / "operatorTicket.ts"

#: Each table that holds a credential of a route for staff, or the window of a person.
TABLES = ("llm_api_key", "provider_credential", "discount_code", "deployment_key",
          "app_connection", "operator_elevation")

#: Each function that writes a credential or a window.
WRITERS = {"issue_key", "provider_credential_insert", "issue_discount_code",
           "issue_deployment_key", "save_app_connection_settings", "deployment_keys.mint",
           "operator_elevation_open"}

#: A helper of ``main.py`` that writes a credential and does not read the session, with
#: the reason. A call of the helper is then a write of a credential too.
HELPERS = {
    "_mint_missing_key": "it gets the actor of the record, and not the staff person",
}


def _name(node: ast.expr) -> str:
    """``issue_key`` for ``store.issue_key``, and the full name for ``deployment_keys.mint``."""
    if isinstance(node, ast.Attribute):
        full = f"{getattr(node.value, 'id', '')}.{node.attr}"
        return full if full in WRITERS else node.attr
    return getattr(node, "id", "")


def _reads_session(node: ast.stmt) -> bool:
    return (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
            and _name(node.value.func) == "_live_caller")


def _next(parent: ast.AST, child: ast.AST) -> list[ast.stmt]:
    """The statements after *child* in the same block of *parent*."""
    for _, block in ast.iter_fields(parent):
        if isinstance(block, list) and child in block:
            return [n for n in block[block.index(child) + 1:] if isinstance(n, ast.stmt)]
    return []


def _opens_transaction(node: ast.AST) -> bool:
    return isinstance(node, ast.With) and any(
        isinstance(c, ast.Attribute) and c.attr in ("begin", "connect")
        for item in node.items for c in ast.walk(item))


def _ends(node: ast.stmt) -> bool:
    """True when the transaction can end in *node*: a return, a raise or a commit."""
    return isinstance(node, ast.Raise) or any(
        isinstance(n, ast.Return) or (isinstance(n, ast.Call) and _name(n.func) == "commit")
        for n in ast.walk(node))


def inserts(source: str) -> set[str]:
    """Each function of *source* whose SQL inserts a row into one of ``TABLES``."""
    sql = re.compile(rf"\bINSERT\s+INTO\s+({'|'.join(TABLES)})\b", re.IGNORECASE)
    return {
        function.name for function in ast.walk(ast.parse(source))
        if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef)
        for node in ast.walk(function)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and sql.search(node.value)
    }


def writes(source: str) -> list[tuple[str, str, bool]]:
    """``(function, writer, good)`` for each write of a credential in *source*."""
    tree = ast.parse(source)
    up = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found, names = [], WRITERS | set(HELPERS)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute | ast.Name) or _name(node) not in names:
            continue
        good, ended, at = False, False, node
        while not isinstance(at, ast.FunctionDef | ast.AsyncFunctionDef | ast.Module):
            for later in [] if ended else _next(up[at], at):
                good = good or _reads_session(later)
                ended = good or _ends(later)
                if ended:
                    break
            at = up[at]
            ended = ended or _opens_transaction(at)
        found.append((getattr(at, "name", ""), _name(node), good))
    return found


def test_each_write_of_a_credential_has_a_read_of_the_session_after_it() -> None:
    found = writes(_MAIN.read_text(encoding="utf-8"))
    bad = [(where, what) for where, what, good in found if not good and where not in HELPERS]
    assert not bad, f"call `_live_caller` after the write, in the same transaction: {bad}"


def test_the_fence_knows_each_writer() -> None:
    """A function of ``store.py`` that inserts a credential is in ``WRITERS``. A route
    of ``main.py`` holds no such SQL."""
    assert inserts(_STORE.read_text(encoding="utf-8")) == WRITERS - {"deployment_keys.mint"}
    assert inserts(_MAIN.read_text(encoding="utf-8")) == set()


def test_each_writer_and_each_helper_has_a_call() -> None:
    found = writes(_MAIN.read_text(encoding="utf-8"))
    assert {what for _, what, _ in found} == (WRITERS | set(HELPERS)) - {"issue_deployment_key"}
    assert {where for where, _, _ in found} >= set(HELPERS)


@pytest.mark.parametrize(("body", "good"), [
    ("store.issue_key(conn)\n  _live_caller(conn, staff)", True),
    ("if a:\n   store.issue_key(conn)\n  _live_caller(conn, staff)", True),
    ("made = deployment_keys.mint(conn)\n  _live_caller(conn, staff)", True),
    ("store.issue_key(conn)", False),
    ("_live_caller(conn, staff)\n  store.issue_key(conn)", False),
    ("store.issue_key(conn)\n  if a:\n   _live_caller(conn, staff)", False),
    ("if a:\n   store.issue_key(conn)\n   return 1\n  _live_caller(conn, staff)", False),
    ("store.issue_key(conn)\n with e.begin() as conn:\n  _live_caller(conn, staff)", False),
    ("store.issue_key(conn)\n _live_caller(conn, staff)", False),
    ("_mint_missing_key(conn)", False),
    ("make(store.issue_key)", False),
    ("store.issue_key(conn)\n  if a: return x\n  _live_caller(conn, staff)", False),
    ("store.issue_key(conn)\n  conn.commit()\n  _live_caller(conn, staff)", False),
])
def test_the_fence_reads_the_order(body: str, good: bool) -> None:
    source = f"def route():\n with e.begin() as conn:\n  {body}\n"
    assert [ok for _, _, ok in writes(source)] == [good]


def test_the_time_limit_of_an_ask_fits_the_staff_app() -> None:
    """An ask takes the lock of the person and the lock of the customer, and two limits
    are under the deadline of the staff app. The limit counts for each lock wait."""
    limit = re.search(r'^_ASK_LOCK_TIMEOUT = "(\d+)s"$', _MAIN.read_text(encoding="utf-8"), re.M)
    deadline = re.search(r"^const DEADLINE_MS = ([\d_]+);$",
                         _STAFF_APP.read_text(encoding="utf-8"), re.M)
    assert limit and deadline
    assert 0 < 2 * int(limit[1]) * 1000 < int(deadline[1].replace("_", ""))
