"""AROH-1i 2c-i (task 5295): no test puts an old function body back on the
shared R8 base.

The shared base is the database of ``TENANT_LADDER_DATABASE_URL`` (one for
each worker or shard). On Cloud SQL the harness follows the runner's ledger
there, so it never runs a recorded file again. A replay of an OLD migration
that defines a function then wins for good. On aroh-sql-test three shards lost
``email:shared:manage`` and ``studio:publish`` from ``provision_org_roles``:
the one-transaction harness of before #3359 and #3444 ran 179 to 281, 282
failed, and the ``COMMIT`` inside 272 kept 200's body. 296 and 413 never ran
again.

The seams are in ``tests/unit/_tenant_ladder.py``:

* ``superseded_definers()`` names each file whose function a later file
  defines again or rewrites by text.
* ``_exec_file`` refuses such a file on the shared base, outside a ladder run.
* ``exec_ladder_files`` refuses the shared base. It keeps no ledger.
* ``keep_function_bodies`` puts the live bodies back after a replay that a
  test must make on the shared base.

The fences here are hermetic. The runtime refusals run on a fake connection.
The static scan reads the test files.

⚠️ **Advisory, not fenced (R7):** the static scan finds a superseded file by
its file name or its stem in the test source. A test that finds the file by
CONTENT, and runs its text with ``cur.execute`` on the shared base, is out of
reach of a text scan. ``_exec_file`` refuses it at run time, so use
``_exec_file`` for a replay.

Mutation (run 2026-12-05): take ``keep_function_bodies`` out of
``test_people_from_membership.py``, and
``test_a_replay_of_a_superseded_file_restores_or_uses_its_own_database``
fails.
"""
from __future__ import annotations

import ast
import os
import re
import warnings
from pathlib import Path
from typing import Any

import pytest

from tests.unit import _tenant_ladder as tl

_HERE = Path(__file__).resolve().parent
_SELF = Path(__file__).name

#: A call that runs SQL text that the test read from a file.
_RUNS_FILE_TEXT = re.compile(
    r"\b_exec_file\s*\(|\breplay_as_owners\s*\(|\bexec_driver_sql\s*\("
    r"|\.execute\s*\(\s*(?:text\s*\(\s*)?(?:sql|body|\w+\.read_text\s*\()")

#: A test that uses one of these runs its replay on its own database, or puts
#: the live bodies back.
_SAFE_HOMES = re.compile(
    r"\bkeep_function_bodies\(|\bcreate_scratch_db\(|\b_clone_promoted_database\("
    # The promoted fixture, imported or taken as a parameter.
    r"|(?m:^\s+promoted,)|\bimport promoted\b|\bdef \w+\([^)]*\bpromoted\b")


# ── The scan of the ladder ──────────────────────────────────────────────────


def test_the_scan_names_the_old_definers_of_provision_org_roles() -> None:
    found = {name: later for name, funcs in tl.superseded_definers().items()
             for fn, later in funcs.items() if fn == "provision_org_roles"}
    assert len(found) >= 2, found
    for name, last in found.items():
        assert "'studio:publish'" in (Path(tl._LADDER_DIR) / last).read_text(
            encoding="utf-8"), (name, last)
        body = (Path(tl._LADDER_DIR) / name).read_text(encoding="utf-8")
        assert re.search(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+provision_org_roles",
                         body), name


def test_a_text_rewrite_counts_as_a_later_definition() -> None:
    defines, rewrites = tl._functions_of(
        "-- CREATE FUNCTION in_a_comment()\n"
        "CREATE OR REPLACE FUNCTION public.f(x int) RETURNS int AS $$ $$;\n"
        "DO $$ BEGIN SELECT pg_get_functiondef(p.oid) FROM pg_proc p "
        "WHERE p.proname = 'g'; END $$;")
    assert defines == {"f"}
    assert rewrites == {"g"}


def test_the_last_definer_of_a_function_is_not_superseded() -> None:
    sup = tl.superseded_definers()
    for name, funcs in sup.items():
        for fn, last in funcs.items():
            assert fn not in sup.get(last, {}), (name, fn, last)


# ── The refusals, on a fake connection ──────────────────────────────────────


class _Cursor:
    def __init__(self, db: str, ran: list[str]) -> None:
        self._db, self._ran = db, ran

    def __enter__(self) -> _Cursor:
        return self

    def __exit__(self, *exc: Any) -> None:
        return None

    def execute(self, sql: str, *args: Any) -> None:
        self._ran.append(sql)

    def fetchone(self) -> tuple[str]:
        return (self._db,)


class _Conn:
    """The parts of a SQLAlchemy connection that the guards read."""

    def __init__(self, db: str) -> None:
        self.ran: list[str] = []
        cursor = _Cursor(db, self.ran)
        dbapi = type("D", (), {"cursor": lambda _self: cursor})()
        self.connection = type("C", (), {"dbapi_connection": dbapi})()
        self.dialect = type("Dl", (), {"is_async": True})()


@pytest.fixture
def base(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("_ACB_TENANT_LADDER_URL_AT_LAUNCH",
                       "postgresql+psycopg://u@h:5432/acb_tenant_s9")
    return "acb_tenant_s9"


def _superseded_path() -> str:
    name = next(n for n, f in tl.superseded_definers().items() if "provision_org_roles" in f)
    return os.path.join(tl._LADDER_DIR, name)


def test_exec_file_refuses_a_superseded_file_on_the_shared_base(base: str) -> None:
    conn = _Conn(base)
    with pytest.raises(tl.SharedBaseReplay, match="provision_org_roles"):
        tl._exec_file(conn, _superseded_path())
    assert not [s for s in conn.ran if "provision_org_roles" in s]


def test_exec_file_runs_a_superseded_file_on_a_scratch_database(base: str) -> None:
    conn = _Conn(base + "_h3rls")
    tl._exec_file(conn, _superseded_path())
    assert [s for s in conn.ran if "FUNCTION provision_org_roles" in s]


def test_a_ladder_run_does_not_check_each_file(base: str) -> None:
    conn = _Conn(base)
    with tl._ladder_run():
        tl._exec_file(conn, _superseded_path())
    assert "SELECT current_database()" not in conn.ran


def test_exec_ladder_files_refuses_the_shared_base(base: str) -> None:
    conn = _Conn(base)
    with pytest.raises(tl.SharedBaseReplay, match="no ledger"):
        tl.exec_ladder_files(conn, tl.ladder()[:3])
    assert conn.ran == ["SELECT current_database()"]


# ── The static scan of the test files (R7) ──────────────────────────────────


def _test_sources() -> dict[str, str]:
    out = {}
    for path in sorted(_HERE.glob("*.py")):
        # _customer_console_ladder.py builds the OTHER database, and its own
        # ladder() is the whole Console ladder.
        if path.name in (_SELF, "_tenant_ladder.py", "_customer_console_ladder.py"):
            continue
        out[path.name] = path.read_text(encoding="utf-8-sig")
    return out


def _names_a_superseded_file(source: str) -> list[str]:
    hits = []
    for name in tl.superseded_definers():
        stem = name[:-len(".sql")]
        if re.search(rf"(?<![\w]){re.escape(stem)}(?:\.sql)?\b", source):
            hits.append(name)
    return hits


def test_a_replay_of_a_superseded_file_restores_or_uses_its_own_database() -> None:
    """A test file that names an old definer and runs file text must use a
    database of its own, or ``keep_function_bodies``."""
    offenders = {
        name: hits
        for name, source in _test_sources().items()
        if (hits := _names_a_superseded_file(source))
        and _RUNS_FILE_TEXT.search(source)
        and not _SAFE_HOMES.search(source)
    }
    assert not offenders, (
        "These files replay a migration whose function a later file defines "
        "again, and they use the shared R8 base with no restore. On Cloud SQL "
        "the ledger never runs the later file, so the old body stays (task "
        f"5295). Use keep_function_bodies or create_scratch_db: {offenders}")


def _parse(source: str) -> ast.AST:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(source)


def _loops_over_the_ladder(tree: ast.AST) -> list[int]:
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.For):
            continue
        if "ladder()" not in ast.unparse(node.iter):
            continue
        body = ast.unparse(ast.Module(body=node.body, type_ignores=[]))
        if re.search(r"\b(_exec_file|execute|exec_driver_sql)\s*\(", body):
            lines.append(node.lineno)
    return lines


def test_a_loop_over_the_ladder_runs_on_a_database_of_its_own() -> None:
    """A test that runs part of the ladder in its own loop keeps no ledger.
    It builds a database of its own, or calls ``exec_ladder_files``."""
    offenders = {
        name: lines
        for name, source in _test_sources().items()
        if (lines := _loops_over_the_ladder(_parse(source)))
        and "create_scratch_db(" not in source
    }
    assert not offenders, (
        "A loop over ladder() that runs files keeps no ledger. On the shared "
        "base a file that COMMITs on its own keeps a part of the ladder after a "
        f"failure (task 5295). Build a create_scratch_db database: {offenders}")


def test_the_static_scan_sees_a_known_replay() -> None:
    """Not vacuous: the scan finds the replay that keep_function_bodies covers."""
    source = (_HERE / "test_people_from_membership.py").read_text(encoding="utf-8")
    assert _names_a_superseded_file(source)
    assert _RUNS_FILE_TEXT.search(source)
    assert "keep_function_bodies(" in source
    sample = "for p in ladder():\n    _exec_file(c, p)\n"
    assert _loops_over_the_ladder(ast.parse(sample)) == [1]
