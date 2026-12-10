"""AROH-1f (task 4814), R8: the harness follows the runner's ledger.

After migration 550, ``acb_definer`` owns the 9 cross-tenant lookups. An
owner with no SUPERUSER and no BYPASSRLS (Cloud SQL) may then not replay 222,
230, 236, 263, 282, 300, 425, 466 or 540. Production never replays them,
because ``scripts/apply_migrations.sh`` skips a file that its ledger
``schema_migrations`` records. ``apply_ladder`` now does the same for such an
owner, and a superuser login keeps the full replay.

What this file proves, on a real Postgres:

1. As an owner that RLS binds, two ``apply_ladder`` calls on a new database
   both pass, and the second runs 0 files. The ledger holds one row for each
   file of ``ladder()`` with the sha256 of its bytes, and no row for
   ``01_schema.sql``.
2. Rows written exactly as the runner writes them (basename, ``sha256sum``)
   make the harness run 0 files. The harness rows are the rows that the
   runner's skip check reads as recorded.
3. A changed checksum makes the harness run exactly that file, and write the
   true checksum back. The one-connection path follows the ledger too, and
   its rows roll back with the caller. A ledger row that the caller holds
   fails the write with a lock timeout, and does not hang it.
4. The async path (asyncpg through ``run_sync``) runs 0 files on that
   database.
5. A superuser login runs every file on each call and writes no ledger row,
   also with ``per_file=True``. A NOSUPERUSER BYPASSRLS owner follows the
   ledger: the 9 files fail on function ownership, not on RLS.
6. The owner does not inherit ``acb_definer``, and FORCE RLS still binds it on
   a definer table.

The URL login may be a superuser (CI, the dev stack). Then this file makes a
random owner with no bypass, and its database, and drops both. When the URL
login is itself bound by RLS, it is the owner, and part 5 skips.

Run::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://postgres:pw@127.0.0.1:5432/acb_tenant \\
        uv run pytest tests/unit/test_tenant_ladder_ledger_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import subprocess
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from tests.unit import _tenant_ladder as tl
from tests.unit._tenant_ladder import (
    _rls_binds_owner,
    apply_ladder,
    create_scratch_db,
    ladder,
    owner_parity,
)
from tests.unit.r8_roles import session_is_superuser

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (
    _SNAPSHOT
    if _SNAPSHOT is not None
    else os.environ.get("TENANT_LADDER_DATABASE_URL", "")
).strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres with "
        "pgvector. A skip here is not a pass; CI must set it."
    ),
)

#: The 9 files that an owner without bypass may not replay after 550.
_REFUSED_ON_REPLAY = {222, 230, 236, 263, 282, 300, 425, 466, 540}

#: A file outside the nine, whose replay is plain DDL with IF NOT EXISTS.
_CHANGED_FILE = "153_schema_migrations.sql"

#: The runner's upsert, as ``scripts/apply_migrations.sh`` sends it to psql:
#: literal values, no bound parameters.
_RUNNER_INSERT = (
    "INSERT INTO schema_migrations (filename, checksum, duration_ms)\n"
    "VALUES ('{base}', '{sum}', 7)\n"
    "ON CONFLICT (filename) DO UPDATE\n"
    "  SET checksum = EXCLUDED.checksum, applied_at = now(),\n"
    "      duration_ms = EXCLUDED.duration_ms;"
)

#: The runner's read of the ledger, and its skip key ``"<base> <sum>"``.
_RUNNER_READ = "SELECT filename || ' ' || checksum FROM schema_migrations"

#: A definer table of 550 (``github_installation_org`` reads it) that carries
#: FORCE RLS after the ladder alone. ``chat_session`` gets its tenant column
#: only from ``generated/``, which this file does not apply.
_DEFINER_TABLE = "integration_connections"


def _engine(url: Any) -> Any:
    return create_engine(url, future=True, poolclass=NullPool)


@contextlib.contextmanager
def _spy() -> Iterator[list[str]]:
    """Count each file that the harness runs, by basename."""
    ran: list[str] = []
    real = tl._exec_file

    def counting(conn: Any, path: str) -> None:
        ran.append(os.path.basename(path))
        real(conn, path)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(tl, "_exec_file", counting)
        yield ran


def _sha256sum(paths: list[str]) -> dict[str, str]:
    """The runner's checksum, from the ``sha256sum`` binary it calls."""
    exe = shutil.which("sha256sum")
    if exe is None:
        pytest.skip("sha256sum is not on PATH, and the runner calls it")
    out = subprocess.run([exe, *paths], check=True, capture_output=True,
                         text=True, encoding="utf-8").stdout
    sums: dict[str, str] = {}
    for line in out.splitlines():
        digest, _, path = line.partition("  ")
        sums[os.path.basename(path.lstrip("*"))] = digest
    return sums


def _ledger(url: Any) -> dict[str, str]:
    eng = _engine(url)
    try:
        with eng.connect() as c:
            return dict(c.execute(text(
                "SELECT filename, checksum FROM schema_migrations")).all())
    finally:
        eng.dispose()


def _drop_database(maint: Any, name: str) -> None:
    with maint.connect() as c:
        c.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))


#: 550's own statement for the role, with the duplicate of a parallel build
#: tolerated.
_MAKE_DEFINER = """
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'acb_definer') THEN
        CREATE ROLE acb_definer NOLOGIN NOINHERIT;
    END IF;
EXCEPTION WHEN duplicate_object OR unique_violation THEN
    NULL;
END
$$"""


def _join_definer(c: Any, role: str) -> None:
    """As the superuser, make ``acb_definer`` if it is missing, and grant it to
    ``role`` as 550 wants (task 5051).

    550 makes the role once for the server. Under parallel workers another
    worker's ladder can make it, as the superuser login, at any moment. A
    NOSUPERUSER owner then holds no ADMIN on it and 550 refuses ("cannot join
    acb_definer, which another role made"). So the fixture never only checks
    whether the role exists: it makes it, then grants it, every time."""
    c.execute(text(_MAKE_DEFINER))
    c.execute(text(f"GRANT acb_definer TO {role} WITH INHERIT FALSE, SET TRUE"))


@pytest.fixture(scope="module")
def owner() -> Iterator[SimpleNamespace]:
    """A new database, owned by a login that RLS binds."""
    admin_url = make_url(_URL)
    suffix = uuid.uuid4().hex[:10]
    database = f"{admin_url.database}_ledger_{suffix}"
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with maint.connect() as c:
        superuser = session_is_superuser(c)
        binds = _rls_binds_owner(c)
    role = None
    try:
        if superuser:
            role, password = f"acb_ledger_{suffix}", f"lg_{suffix}"
            with maint.connect() as c:
                c.execute(text(
                    f"CREATE ROLE {role} LOGIN PASSWORD '{password}' NOSUPERUSER "
                    "NOBYPASSRLS CREATEDB CREATEROLE"))
                create_scratch_db(c, database, owner=role)
                _join_definer(c, role)
            owner_url = admin_url.set(database=database, username=role, password=password)
        elif binds:
            with maint.connect() as c:
                create_scratch_db(c, database)
            owner_url = admin_url.set(database=database)
        else:
            pytest.skip("the URL login has BYPASSRLS but is no superuser: it "
                        "cannot make an owner that RLS binds")
        setup = create_engine(admin_url.set(database=database),
                              isolation_level="AUTOCOMMIT", poolclass=NullPool)
        try:
            with setup.connect() as c:
                for ext in ('"uuid-ossp"', "vector", "pg_trgm"):
                    c.execute(text(f"CREATE EXTENSION IF NOT EXISTS {ext}"))
        finally:
            setup.dispose()
        yield SimpleNamespace(url=owner_url, admin_url=admin_url, maint=maint,
                              superuser=superuser,
                              rolname=role or admin_url.username)
    finally:
        _drop_database(maint, database)
        if role is not None:
            with maint.connect() as c:
                c.execute(text(f"DROP ROLE IF EXISTS {role}"))
        maint.dispose()


@pytest.fixture(scope="module")
def built(owner) -> SimpleNamespace:
    """Part 1: two calls of ``apply_ladder`` on the new database, as the owner,
    each in its own ``engine.begin()``."""
    eng = _engine(owner.url)
    runs = []
    try:
        for _ in range(2):
            with _spy() as ran, eng.begin() as conn:
                assert _rls_binds_owner(conn), "the precondition: RLS binds the owner"
                apply_ladder(conn)
            runs.append(ran)
        with eng.begin() as conn:
            # No parity: these tests prove the path of an owner that RLS binds.
            # drop=True asserts the guard takes this scratch and no policy exists.
            assert owner_parity(conn, drop=True) == 0
    finally:
        eng.dispose()
    return SimpleNamespace(first=runs[0], second=runs[1], ledger=_ledger(owner.url))


def _files() -> list[str]:
    return list(ladder())


def test_a_second_call_runs_no_file_and_the_ledger_matches_the_bytes(built) -> None:
    names = [os.path.basename(p) for p in _files()]
    assert built.first == ["01_schema.sql", *names], "the first call builds all"
    assert built.second == [], "the second call replays nothing"
    assert set(built.ledger) == set(names)
    assert "01_schema.sql" not in built.ledger
    for path in _files():
        assert built.ledger[os.path.basename(path)] == tl._checksum(path)
    nine = {n for n in names if int(n.split("_", 1)[0]) in _REFUSED_ON_REPLAY}
    assert len(nine) == len(_REFUSED_ON_REPLAY), nine


def test_the_runner_reads_the_harness_rows_and_the_harness_reads_the_runners(owner, built) -> None:
    paths = _files()
    runner_sums = _sha256sum(paths)
    expected_keys = {f"{base} {s}" for base, s in runner_sums.items()}
    eng = _engine(owner.url)
    try:
        with eng.connect() as c:
            # The ledger's shape is the runner's shape.
            cols = c.execute(text(
                "SELECT column_name, data_type, is_nullable, column_default "
                "  FROM information_schema.columns "
                " WHERE table_schema = 'public' AND table_name = 'schema_migrations' "
                " ORDER BY ordinal_position")).all()
            assert [tuple(r) for r in cols] == [
                ("filename", "text", "NO", None),
                ("checksum", "text", "NO", None),
                ("applied_at", "timestamp with time zone", "NO", "now()"),
                ("duration_ms", "integer", "YES", None),
            ]
            # The runner's skip check counts each harness row as recorded.
            keys = set(c.execute(text(_RUNNER_READ)).scalars())
            assert keys == expected_keys
        # The ledger, as the runner would have written it.
        with eng.begin() as c:
            c.execute(text("DELETE FROM schema_migrations"))
            for base, digest in runner_sums.items():
                c.exec_driver_sql(_RUNNER_INSERT.format(base=base, sum=digest))
        with _spy() as ran, eng.begin() as conn:
            apply_ladder(conn)
        assert ran == []
        assert _ledger(owner.url) == runner_sums
    finally:
        eng.dispose()


def test_a_changed_checksum_runs_exactly_that_file(owner, built) -> None:
    path = next(p for p in _files() if os.path.basename(p) == _CHANGED_FILE)
    assert int(_CHANGED_FILE.split("_", 1)[0]) not in _REFUSED_ON_REPLAY
    eng = _engine(owner.url)
    try:
        with eng.begin() as c:
            c.execute(text(
                "UPDATE schema_migrations SET checksum = 'stale' WHERE filename = :f"),
                {"f": _CHANGED_FILE})
        with _spy() as ran, eng.begin() as conn:
            apply_ladder(conn)
        assert ran == [_CHANGED_FILE]
        assert _ledger(owner.url)[_CHANGED_FILE] == tl._checksum(path)
    finally:
        eng.dispose()


def _applied_at(eng: Any, filename: str) -> Any:
    with eng.connect() as c:
        return c.execute(text(
            "SELECT applied_at FROM schema_migrations WHERE filename = :f"),
            {"f": filename}).scalar_one_or_none()


def test_the_one_connection_path_follows_the_ledger_and_rolls_back(owner, built) -> None:
    path = next(p for p in _files() if os.path.basename(p) == _CHANGED_FILE)
    eng = _engine(owner.url)
    try:
        before = _applied_at(eng, _CHANGED_FILE)
        assert before is not None
        with eng.connect() as conn:
            tx = conn.begin()
            try:
                conn.execute(text(
                    "DELETE FROM schema_migrations WHERE filename = :f"),
                    {"f": _CHANGED_FILE})
                with _spy() as ran:
                    apply_ladder(conn, per_file=False)
                assert ran == [_CHANGED_FILE]
                assert conn.execute(text(
                    "SELECT checksum FROM schema_migrations WHERE filename = :f"),
                    {"f": _CHANGED_FILE}).scalar_one() == tl._checksum(path)
            finally:
                tx.rollback()
        # The rollback took back the DELETE and the new row: the old row is
        # there again, with its old applied_at.
        assert _applied_at(eng, _CHANGED_FILE) == before
    finally:
        eng.dispose()


# The hang guard: pytest-timeout fails the test after 120 s, and only a hang
# reaches it. It also counts the setup of the module fixtures (about 25 s when
# this test runs alone), so 120 s leaves room on a loaded box. The event is the
# 55P03 of the 2 s lock_timeout, asserted below. test_no_new_clock_flakes
# refuses a wall-clock budget here (task 5169).
@pytest.mark.timeout(120)
def test_a_held_ledger_row_fails_the_write_and_does_not_hang(owner, built) -> None:
    """The caller's open transaction holds the row that ``_record`` must
    upsert. The ledger connection has the lock timeout of a file connection,
    so the write raises 55P03 and does not wait for ever."""
    path = next(p for p in _files() if os.path.basename(p) == _CHANGED_FILE)
    eng = _engine(owner.url)
    try:
        with eng.begin() as c:
            c.execute(text(
                "UPDATE schema_migrations SET checksum = 'stale' WHERE filename = :f"),
                {"f": _CHANGED_FILE})
        done: list[str] = []
        real = tl._exec_file

        def after(conn: Any, p: str) -> None:
            real(conn, p)
            done.append(os.path.basename(p))

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(tl, "_PER_FILE_LOCK_TIMEOUT", "SET lock_timeout = '2s'")
            mp.setattr(tl, "_exec_file", after)
            with eng.connect() as conn:
                tx = conn.begin()
                try:
                    conn.execute(text(
                        "SELECT 1 FROM schema_migrations WHERE filename = :f FOR UPDATE"),
                        {"f": _CHANGED_FILE})
                    with pytest.raises(DBAPIError) as err:
                        apply_ladder(conn, per_file=True)
                finally:
                    tx.rollback()
        assert getattr(err.value.orig, "sqlstate", None) == "55P03"
        assert done == [_CHANGED_FILE], "the file ran, and then the ledger write failed"
        # The next call writes the true checksum back.
        with eng.begin() as conn:
            apply_ladder(conn)
        assert _ledger(owner.url)[_CHANGED_FILE] == tl._checksum(path)
    finally:
        eng.dispose()


def test_the_async_path_runs_no_file(owner, built) -> None:
    pytest.importorskip("asyncpg")
    from sqlalchemy.ext.asyncio import create_async_engine

    async def go() -> list[str]:
        eng = create_async_engine(owner.url.set(drivername="postgresql+asyncpg"),
                                  poolclass=NullPool)
        try:
            with _spy() as ran:
                async with eng.begin() as conn:
                    await conn.run_sync(apply_ladder)
            return ran
        finally:
            await eng.dispose()

    assert asyncio.run(go()) == []


def test_a_superuser_replays_every_file_and_writes_no_row(owner) -> None:
    if not owner.superuser:
        pytest.skip("the URL login is no superuser")
    database = f"{owner.admin_url.database}_ledger_su_{uuid.uuid4().hex[:10]}"
    with owner.maint.connect() as c:
        create_scratch_db(c, database)
    su_url = owner.admin_url.set(database=database)
    eng = _engine(su_url)
    names = [os.path.basename(p) for p in _files()]
    try:
        with _spy() as ran, eng.begin() as conn:
            assert not _rls_binds_owner(conn)
            apply_ladder(conn)
        assert ran == ["01_schema.sql", *names]
        assert _ledger(su_url) == {}
        with _spy() as ran, eng.begin() as conn:
            apply_ladder(conn, per_file=True)
        assert ran == names
        assert _ledger(su_url) == {}
    finally:
        eng.dispose()
        _drop_database(owner.maint, database)


@pytest.fixture
def bypass_owner(owner) -> Iterator[Any]:
    """A NOSUPERUSER BYPASSRLS owner and a new database. Only a superuser may
    give BYPASSRLS, so this needs a superuser URL."""
    if not owner.superuser:
        pytest.skip("the URL login is no superuser, and only one gives BYPASSRLS")
    suffix = uuid.uuid4().hex[:10]
    role, password = f"acb_ledger_bp_{suffix}", f"bp_{suffix}"
    database = f"{owner.admin_url.database}_ledger_bp_{suffix}"
    try:
        with owner.maint.connect() as c:
            c.execute(text(
                f"CREATE ROLE {role} LOGIN PASSWORD '{password}' NOSUPERUSER "
                "BYPASSRLS CREATEDB CREATEROLE"))
            create_scratch_db(c, database, owner=role)
            _join_definer(c, role)
        setup = create_engine(owner.admin_url.set(database=database),
                              isolation_level="AUTOCOMMIT", poolclass=NullPool)
        try:
            with setup.connect() as c:
                for ext in ('"uuid-ossp"', "vector", "pg_trgm"):
                    c.execute(text(f"CREATE EXTENSION IF NOT EXISTS {ext}"))
        finally:
            setup.dispose()
        yield owner.admin_url.set(database=database, username=role, password=password)
    finally:
        _drop_database(owner.maint, database)
        with owner.maint.connect() as c:
            c.execute(text(f"DROP ROLE IF EXISTS {role}"))


def test_a_bypassrls_owner_follows_the_ledger_too(bypass_owner) -> None:
    """The 9 files fail on function ownership, not on RLS, so BYPASSRLS does
    not let an owner replay them. Such an owner keeps the one connection and
    follows the ledger."""
    eng = _engine(bypass_owner)
    names = [os.path.basename(p) for p in _files()]
    try:
        runs = []
        for _ in range(2):
            with _spy() as ran, eng.begin() as conn:
                assert not _rls_binds_owner(conn), "the precondition: BYPASSRLS"
                assert tl.ledger_applies(conn)
                apply_ladder(conn)
            runs.append(ran)
        assert runs[0] == ["01_schema.sql", *names]
        assert runs[1] == []
        assert set(_ledger(bypass_owner)) == set(names)
    finally:
        eng.dispose()


def test_the_owner_still_does_not_inherit_the_definer_role(owner, built) -> None:
    org = str(uuid.uuid4())
    eng = _engine(owner.url)
    try:
        with eng.connect() as c:
            assert c.execute(text(
                "SELECT pg_has_role(:r, 'acb_definer', 'USAGE')"),
                {"r": owner.rolname}).scalar_one() is False
            assert c.execute(text(
                "SELECT relforcerowsecurity FROM pg_class "
                " WHERE oid = to_regclass(:t)"), {"t": _DEFINER_TABLE}).scalar_one()
        with eng.begin() as c:
            c.execute(text(
                "INSERT INTO organization (id, slug, display_name) "
                "VALUES (:o, :s, 'ledger r8')"), {"o": org, "s": f"ledger-{org[:8]}"})
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
            c.execute(text(
                f"INSERT INTO {_DEFINER_TABLE} (organization_id, provider, owning_app) "
                "VALUES (:o, 'github', 'ledger-r8')"), {"o": org})
        with eng.connect() as c:
            assert c.execute(text(
                "SELECT current_setting('app.tenant_id', true)")).scalar() in (None, "")
            assert c.execute(text(
                f"SELECT count(*) FROM {_DEFINER_TABLE}")).scalar_one() == 0
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
            assert c.execute(text(
                f"SELECT count(*) FROM {_DEFINER_TABLE}")).scalar_one() == 1
    finally:
        eng.dispose()
