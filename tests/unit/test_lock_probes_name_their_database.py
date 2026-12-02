"""CIV-4e-2 (task 4499): a lock probe of a test names its own database.

Under pytest-xdist each worker has its own databases, and they share one
Postgres server. ``pg_locks`` and ``pg_stat_activity`` show the whole server.
A probe that counts lock waiters with no filter on the database sees the
waiters of another worker, and a race test then stops its wait too early.
The Opus review of PR 3176 found three such probes (test_crm_change_history.py,
test_h227_thread_scope.py, test_interview_stop_backfill_r8.py), and the verifier
found a fourth (test_mcp_registry_r8.py).

The rule, by AST over tests/unit: each string literal (an f-string counts as
one) that reads ``FROM pg_locks`` or ``FROM pg_stat_activity`` also holds a
filter: ``datname =``, ``database =``, ``current_database()``, ``pid =``
or ``pg_blocking_pids``. ``pid <> pg_backend_pid()`` leaves out the probe
itself and filters nothing. A probe that must read the whole server goes in
``CLUSTER_WIDE`` with its reason.

Not covered: the filter must also be right. ``pg_locks.database`` is NULL for a
``transactionid`` lock, so a row-lock probe needs ``pg_stat_activity.datname``
(test_crm_change_history.py). The review of each probe still checks that.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

_UNIT = Path(__file__).resolve().parent

_SOURCE = re.compile(r"(?i)\bFROM\s+pg_(?:locks|stat_activity)\b")
_FILTER = re.compile(
    r"(?i)\bdatname\s*(?:=|IN\b)|\bdatabase\s*=|(?<![.\w])pid\s*(?:=|IN\b)"
    r"|pg_blocking_pids|current_database\(\)")

#: The probes that read the whole server on purpose, by ``file::function``.
CLUSTER_WIDE: dict[str, str] = {
    "test_reach_push.py::_foreign_waiters":
        "it waits until two waiters that it made itself exist, one of them in "
        "another database on purpose. Each key comes from hashtextextended of "
        "a fresh organization id, so no other worker holds it",
}


def _text(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


def unfiltered_probes(path: Path, tree: ast.AST) -> set[str]:
    """Each ``file::function`` with a probe that names no database or pid."""
    found: set[str] = set()

    def walk(node: ast.AST, func: str) -> None:
        for child in ast.iter_child_nodes(node):
            name = child.name if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef) else func
            sql = _text(child)
            if sql is not None and _SOURCE.search(sql) and not _FILTER.search(sql):
                found.add(f"{path.name}::{name}")
            if not isinstance(child, ast.JoinedStr):
                walk(child, name)

    walk(tree, "<module>")
    return found


def _scan() -> set[str]:
    found: set[str] = set()
    for path in sorted(_UNIT.glob("test_*.py")):
        text = path.read_text(encoding="utf-8")
        if "pg_locks" in text or "pg_stat_activity" in text:
            found |= unfiltered_probes(path, ast.parse(text))
    return found


def test_each_lock_probe_names_its_database() -> None:
    bad = sorted(_scan() - set(CLUSTER_WIDE))
    assert not bad, (
        "A probe of pg_locks or pg_stat_activity reads the whole server. Under "
        "xdist it sees the lock waiters of another worker. Add "
        "`datname = current_database()` (pg_stat_activity), "
        "`database = (SELECT oid FROM pg_database WHERE datname = current_database())` "
        "(pg_locks, not for a row lock), or a pid filter. Or list it in "
        f"CLUSTER_WIDE with its reason: {bad}")


def test_the_allowlist_holds_no_stale_entry() -> None:
    stale = sorted(set(CLUSTER_WIDE) - _scan())
    assert not stale, f"Remove these from CLUSTER_WIDE: {stale}"
    assert all(reason.strip() for reason in CLUSTER_WIDE.values())


def test_the_rule_finds_the_shapes_it_names() -> None:
    tree = ast.parse(
        "def bad():\n"
        "    c.execute(text('SELECT count(*) FROM pg_locks WHERE NOT granted'))\n"
        "def also_bad():\n"
        "    c.execute(text(f'SELECT count(*) FROM pg_locks WHERE {KEY}'))\n"
        "def good():\n"
        "    c.execute(text(\"SELECT count(*) FROM pg_stat_activity \"\n"
        "                   \"WHERE wait_event_type = 'Lock' AND datname = current_database()\"))\n"
        "def only_not_me():\n"
        "    c.execute(text('SELECT count(*) FROM pg_stat_activity WHERE pid <> pg_backend_pid()'))\n"
        "def by_pid():\n"
        "    c.execute(text('SELECT wait_event FROM pg_stat_activity WHERE pid = :pid'))\n"
        "def prose():\n"
        "    '''It reads pg_locks for the waiters.'''\n")
    assert unfiltered_probes(_UNIT / "test_shape.py", tree) == {
        "test_shape.py::bad", "test_shape.py::also_bad", "test_shape.py::only_not_me"}
