"""Task 4421 (AROH-1d): ``triggers_off`` writes past a guard trigger with no superuser (R8).

Fifteen seed sites of the R8 suites plant a row that a guard trigger refuses.
They used ``SET LOCAL session_replication_role = replica``. On Cloud SQL the
admin is a ``cloudsqlsuperuser``, and that role may not set the parameter. So
the seeds now call ``triggers_off`` of ``_tenant_ladder.py``. As a superuser it
uses replica mode, as before. As a table owner with no superuser it disables
the user triggers of the named tables by name, and enables them again.

**What this file proves, on a private scratch database.**

* The scratch role is NOSUPERUSER, and it may not set replica mode (the Cloud
  SQL refusal).
* As that role, the owner of a table with a guard trigger: a plain write is
  refused, a write inside the helper passes, and after the block the guard
  refuses again.
* The restore holds after a Python error and after a database error. The
  database error reaches the caller, not "current transaction is aborted".
* A trigger that was disabled before stays disabled. An ENABLE ALWAYS trigger
  stays as it was and still fires, as in replica mode.
* A nested block keeps the triggers off until the outer block ends.
* As the CI admin (a superuser), the helper uses replica mode and changes no
  trigger, and it sets the earlier mode again at the end.
* A static fence with no database: no file under ``tests/unit`` sets
  ``session_replication_role`` by SQL, except ``_tenant_ladder.py``.

Run, on a private database (one R8 suite at a time)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5434/<private db>
    uv run pytest tests/unit/test_triggers_off_r8.py -q -rs

Without the database each database test SKIPS, and the run reads green. A
skip is not a pass.
"""

from __future__ import annotations

import contextlib
import re
import uuid
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import triggers_off
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, _URL

_UNIT = Path(__file__).resolve().parent
_TABLE = "trg.guarded"
_REFUSED = "guarded row refused"


def _sqlstate(err: BaseException) -> str | None:
    orig = getattr(err, "orig", None)
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


@pytest.fixture(scope="module")
def scratch():
    """A private database, a NOSUPERUSER role, and a table that the role owns.

    The table has three user triggers. ``guard`` refuses each write.
    ``dormant`` refuses each write too, and it is disabled before each test.
    ``always`` is ENABLE ALWAYS and stamps the row, so it fires in replica mode.
    """
    admin_url = make_url(_URL)
    tag = uuid.uuid4().hex[:8]
    dbname = f"{admin_url.database}_trgoff_{tag}"
    role = f"trgoff_{tag}"
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    eng = create_engine(admin_url.set(database=dbname), future=True)
    try:
        with maint.connect() as c:
            c.execute(text(f'CREATE DATABASE "{dbname}"'))
            c.execute(
                text(f"CREATE ROLE {role} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
            )
            # PG16 gives the maker of a role no SET right. An admin with no
            # superuser needs it for AUTHORIZATION and for SET ROLE.
            c.execute(text(f"GRANT {role} TO CURRENT_USER WITH SET TRUE"))
        with eng.begin() as c:
            c.execute(text(f"CREATE SCHEMA trg AUTHORIZATION {role}"))
            c.execute(text(f"SET LOCAL ROLE {role}"))
            c.execute(text("CREATE TABLE trg.guarded (id int PRIMARY KEY, stamp text)"))
            c.execute(
                text(
                    "CREATE FUNCTION trg.refuse() RETURNS trigger LANGUAGE plpgsql AS $$ "
                    "BEGIN RAISE EXCEPTION '% (%)', '" + _REFUSED + "', TG_NAME "
                    "USING ERRCODE = '23503'; END $$"
                )
            )
            c.execute(
                text(
                    "CREATE FUNCTION trg.stamp() RETURNS trigger LANGUAGE plpgsql AS $$ "
                    "BEGIN NEW.stamp := 'always'; RETURN NEW; END $$"
                )
            )
            for name, fn in (("guard", "refuse"), ("dormant", "refuse"), ("always", "stamp")):
                c.execute(
                    text(
                        f"CREATE TRIGGER {name} BEFORE INSERT OR UPDATE ON trg.guarded "
                        f"FOR EACH ROW EXECUTE FUNCTION trg.{fn}()"
                    )
                )
            c.execute(text("ALTER TABLE trg.guarded DISABLE TRIGGER dormant"))
            c.execute(text("ALTER TABLE trg.guarded ENABLE ALWAYS TRIGGER always"))
        yield eng, role
    finally:
        eng.dispose()
        with maint.connect() as c:
            # Only our own sessions. An admin with no superuser may not stop an
            # autovacuum worker, and DROP DATABASE stops that one itself.
            c.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :d AND usename = current_user "
                    "AND pid <> pg_backend_pid()"
                ),
                {"d": dbname},
            )
            c.execute(text(f'DROP DATABASE IF EXISTS "{dbname}"'))
            c.execute(text(f"DROP ROLE IF EXISTS {role}"))
        maint.dispose()


def _states(c) -> dict[str, str]:
    rows = c.execute(
        text(
            "SELECT tgname, tgenabled::text FROM pg_trigger "
            "WHERE tgrelid = CAST(:t AS regclass) AND NOT tgisinternal"
        ),
        {"t": _TABLE},
    ).all()
    return dict(rows)


_AT_REST = {"guard": "O", "dormant": "D", "always": "A"}


def _insert(c, rid: int) -> None:
    c.execute(text("INSERT INTO trg.guarded (id) VALUES (:i)"), {"i": rid})


def _refused(c, rid: int) -> str:
    """Try one insert in a savepoint, and return the error text."""
    with pytest.raises(DBAPIError) as caught, c.begin_nested():
        _insert(c, rid)
    assert _sqlstate(caught.value) == "23503", caught.value
    return str(caught.value)


def _as_owner(c, role: str) -> None:
    c.execute(text(f"SET LOCAL ROLE {role}"))


@contextlib.contextmanager
def _tx(eng, role: str | None = None):
    """One transaction that always rolls back. With *role*, it runs as that role."""
    with eng.connect() as c:
        tx = c.begin()
        try:
            if role is not None:
                _as_owner(c, role)
            yield c
        finally:
            tx.rollback()


@_DB_GATE
class TestTheOwnerPath:
    """As the owner with no superuser, the Cloud SQL case."""

    def test_the_role_may_not_set_replica_mode(self, scratch) -> None:
        eng, role = scratch
        with _tx(eng, role) as c:
            assert (
                c.execute(
                    text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
                ).scalar_one()
                is False
            )
            assert (
                c.execute(
                    text(
                        "SELECT has_parameter_privilege(current_user, 'session_replication_role', "
                        "'SET')"
                    )
                ).scalar_one()
                is False
            )
            with pytest.raises(DBAPIError) as caught:
                c.execute(text("SET LOCAL session_replication_role = replica"))
            assert _sqlstate(caught.value) == "42501", caught.value

    def test_a_write_inside_passes_and_the_guard_refuses_after(self, scratch) -> None:
        eng, role = scratch
        with eng.connect() as c:
            with c.begin():
                _as_owner(c, role)
                assert _states(c) == _AT_REST
                assert "(guard)" in _refused(c, 1)
                with triggers_off(c, _TABLE):
                    assert _states(c) == {**_AT_REST, "guard": "D"}
                    _insert(c, 1)
                assert _states(c) == _AT_REST
                assert "(guard)" in _refused(c, 2)
            # Committed: the row stays, and the triggers are as before.
            with c.begin():
                _as_owner(c, role)
                assert _states(c) == _AT_REST
                stamp = c.execute(text("SELECT stamp FROM trg.guarded WHERE id = 1")).scalar_one()
                assert stamp == "always", "the ENABLE ALWAYS trigger fires, as in replica mode"
                c.execute(text("DELETE FROM trg.guarded"))

    def test_the_restore_holds_after_a_python_error(self, scratch) -> None:
        eng, role = scratch
        with _tx(eng, role) as c:
            with pytest.raises(RuntimeError, match="seed broke"), triggers_off(c, _TABLE):
                _insert(c, 3)
                raise RuntimeError("seed broke")
            assert _states(c) == _AT_REST
            assert "(guard)" in _refused(c, 4)

    def test_a_database_error_reaches_the_caller(self, scratch) -> None:
        eng, role = scratch
        with eng.connect() as c:
            with pytest.raises(DBAPIError) as caught, c.begin():
                _as_owner(c, role)
                with triggers_off(c, _TABLE):
                    c.execute(text("SELECT 1 / 0"))
            assert _sqlstate(caught.value) == "22012", caught.value
            with c.begin():
                _as_owner(c, role)
                assert _states(c) == _AT_REST
                assert c.execute(text("SELECT count(*) FROM trg.guarded")).scalar_one() == 0

    def test_a_nested_block_keeps_the_triggers_off_to_the_outer_end(self, scratch) -> None:
        eng, role = scratch
        with _tx(eng, role) as c:
            with triggers_off(c, _TABLE):
                with triggers_off(c, _TABLE, _TABLE):
                    _insert(c, 5)
                assert _states(c) == {**_AT_REST, "guard": "D"}
                _insert(c, 6)
            assert _states(c) == _AT_REST
            assert "(guard)" in _refused(c, 7)

    def test_an_unknown_table_fails(self, scratch) -> None:
        eng, role = scratch
        with _tx(eng, role) as c, pytest.raises(DBAPIError), triggers_off(c, "trg.no_such_table"):
            pass
        with pytest.raises(ValueError), triggers_off(None):
            pass


@_DB_GATE
class TestTheSuperuserPath:
    """As the CI admin: replica mode, no ALTER TABLE."""

    @pytest.fixture(autouse=True)
    def _admin_may_set_the_parameter(self, scratch) -> None:
        """A superuser always may, so CI never skips here."""
        eng, _role = scratch
        with _tx(eng) as c:
            may_set = c.execute(
                text(
                    "SELECT has_parameter_privilege(current_user, 'session_replication_role', "
                    "'SET')"
                )
            ).scalar_one()
        if not may_set:
            pytest.skip(
                "the admin may not set session_replication_role (no superuser, "
                "as on Cloud SQL), so the superuser path cannot run"
            )

    def test_the_admin_uses_replica_mode_and_restores_the_mode(self, scratch) -> None:
        eng, _role = scratch
        with _tx(eng) as c:
            assert (
                c.execute(
                    text(
                        "SELECT has_parameter_privilege(current_user, 'session_replication_role', "
                        "'SET')"
                    )
                ).scalar_one()
                is True
            )
            assert "(guard)" in _refused(c, 8)
            with triggers_off(c, _TABLE):
                assert (
                    c.execute(
                        text("SELECT current_setting('session_replication_role')")
                    ).scalar_one()
                    == "replica"
                )
                assert _states(c) == _AT_REST, "the superuser path alters no trigger"
                _insert(c, 8)
                with triggers_off(c, _TABLE):
                    _insert(c, 9)
                assert (
                    c.execute(
                        text("SELECT current_setting('session_replication_role')")
                    ).scalar_one()
                    == "replica"
                )
            assert (
                c.execute(text("SELECT current_setting('session_replication_role')")).scalar_one()
                == "origin"
            )
            assert "(guard)" in _refused(c, 10)


# ── The static fence: one place sets the parameter ──────────────────────────

_SETS = re.compile(
    r"\bSET\s+(?:LOCAL\s+|SESSION\s+)?session_replication_role\b"
    r"|set_config\(\s*'session_replication_role'",
    re.IGNORECASE,
)

#: The helper sets it, and this file names it in its own probes.
_ALLOWED = {"_tenant_ladder.py", Path(__file__).name}


def test_only_the_helper_sets_session_replication_role() -> None:
    """A seed that sets the parameter fails on Cloud SQL. It calls
    ``triggers_off`` instead."""
    found = sorted(
        path.relative_to(_UNIT).as_posix()
        for path in _UNIT.rglob("*.py")
        if path.name not in _ALLOWED and _SETS.search(path.read_text(encoding="utf-8"))
    )
    assert found == [], f"call triggers_off of _tenant_ladder.py, do not set it: {found}"


def test_the_fence_reads_the_cloud_sql_refusal_as_legal() -> None:
    """The fake error text of test_aroh_sql_test_script.py names the parameter
    and sets nothing, so the fence lets it pass."""
    assert not _SETS.search('permission denied to set parameter "session_replication_role"')
    assert _SETS.search("SET LOCAL session_replication_role = replica")
