"""The TENANT migration ladder — discovered, never transcribed.

The analogue of ``_customer_console_ladder.py`` for the other database. A suite
that reads or writes tenant tables under R8 has to build the tenant schema
first, and ``_customer_console_ladder.py`` reads ``infra/customer_console/`` and
can never build one.

⚠️ **A second MECHANISM, not a second source of truth — and the divergence is
argued, per root ``CLAUDE.md`` §5 (*do not invent a second way to do an existing
thing*).** Tenant-ladder machinery already exists in CI: ``pr-check.yml``'s
``migrations`` job replays this exact ladder on ``pgvector/pgvector:pg16`` via
``psql -f infra/postgres/01_schema.sql`` and then the shell replayer three
times. It is the same ladder in the same order, and it is *not* the thing a
pytest fixture needs:

* **A pytest fixture cannot shell out to ``psql`` mid-suite.** That replayer is
  a bash script driving the ``psql`` client through docker/local modes, with a
  ledger table, a pre-migration backup hook and its own environment contract
  (``PG_MODE``, ``PG_USER``, ``PG_DB``, ``APP_DIR``, ``MIGRATIONS_DIR``). A
  suite needs a **programmatic** schema on a SQLAlchemy connection it already
  holds, inside the transaction it controls.
* **The two answer different questions.** That job proves the ladder is
  *idempotent against a real server* — replay it, replay it again, assert 0
  applied. This module proves a suite's assertions run against *the schema the
  ladder produces* rather than against a fake. Neither substitutes: a green
  ``migrations`` job says nothing about whether an R8 suite skipped.
* **One ladder, two readers, and the ladder is DISCOVERED by both.** Neither
  transcribes a file list, which is the property that matters — the failure
  ``_customer_console_ladder.py``'s docstring records (five hand-copied lists,
  three stale) is structurally impossible for either reader.
* **The order is mirrored, not re-invented.** ``01_schema.sql`` first, then the
  numbered ladder sorted on the leading integer, which is exactly what the
  shell replayer does across its init-only skip and its numeric sort (whose own
  comment records the "100 before 99" bug that makes lexical sorting wrong).
  **If the two ever disagree about order, the bash script is the fact and this
  module is the defect.**

Two differences from the Console ladder, both load-bearing:

1. **00/01 are init-only and not re-runnable.** ``00_create_databases.sql`` is a
   ``docker-entrypoint-initdb.d`` script for creating SIBLING databases and has
   nothing to say to a connection already inside one — it is applied **NEVER**.
   ``01_schema.sql`` is what initdb lays down on a fresh volume, so it is
   applied **once**, against the empty database, before ``02+``.
2. **``schema.generated.sql`` must never be replayed** — it is a raw ``pg_dump``
   snapshot and is not idempotent. The numbered-prefix regex already excludes
   it, and the ``generated/`` subdirectory is not read at all.
   *Rejected alternative, named so it is not re-proposed:* seeding a test
   database from that snapshot is faster and proves the **snapshot**, not the
   migrations — and a column added in a file newer than the snapshot would be
   missing, so the suite would test a schema without the thing under test.

⚠️ **The schema needs pgvector.** ``infra/postgres/01_schema.sql`` runs
``CREATE EXTENSION "uuid-ossp"`` **and** ``CREATE EXTENSION vector``; stock
``postgres:16`` ships neither the extension nor the type. Point
``TENANT_LADDER_DATABASE_URL`` at a ``pgvector/pgvector:pg16`` server, which is
the image the ``migrations`` job already names for exactly this file.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import os
import re
import time

#: Repository root — this file is ``<root>/tests/unit/_tenant_ladder.py``.
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_LADDER_DIR = os.path.join(_ROOT, "infra", "postgres")

_NUMBERED = re.compile(r"^(\d+)_.*\.sql$")

#: Applied by initdb on a fresh volume, never by the replayer. Skipped here for
#: the same reason and by the same rule: ``00_`` creates sibling DATABASES
#: (meaningless inside one) and ``01_`` is the init schema, applied separately
#: and exactly once by :func:`apply_ladder`.
_INIT_ONLY = ("00_", "01_")

#: The init schema, applied FIRST and by itself. Named rather than derived so
#: the ordering contract is legible at the point it is relied on.
INIT_SCHEMA = os.path.join(_LADDER_DIR, "01_schema.sql")


def ladder() -> tuple[str, ...]:
    """Absolute paths of every replayable tenant migration, in application order.

    ``01_schema.sql`` is NOT in this tuple — :func:`apply_ladder` applies it
    first and separately, mirroring the init-only skip the shell replayer makes.

    Raises rather than returning empty: an empty ladder would let an R8 suite
    "pass" against a database with no tables, which is the failure mode this
    module exists to remove.
    """
    found: list[tuple[int, str]] = []
    for name in os.listdir(_LADDER_DIR):
        match = _NUMBERED.match(name)
        if not match or name.startswith(_INIT_ONLY):
            continue
        found.append((int(match.group(1)), os.path.join(_LADDER_DIR, name)))

    if not found:
        raise RuntimeError(
            f"no numbered migrations found in {_LADDER_DIR} — the tenant "
            "ladder cannot be empty, and an empty one would make every R8 "
            "suite pass against a schema-less database"
        )

    numbers = [n for n, _ in found]
    duplicates = {n for n in numbers if numbers.count(n) > 1}
    if duplicates:
        # R1: migration numbers are taken at build time and re-checked at
        # merge. Two files claiming 177 apply in filesystem order, which is not
        # an order — and the collision is invisible until the second one loses.
        raise RuntimeError(
            f"duplicate tenant migration numbers {sorted(duplicates)} in "
            f"{_LADDER_DIR} — R1: renumber before merging"
        )

    # Sorted on the leading INTEGER, not the string: `010` sorts before `002`
    # lexically, and this ladder passed 99 long ago. `sort -V` in the shell
    # replayer is the same decision, and its comment records the bug.
    return tuple(path for _, path in sorted(found))


# ── A replay on the shared base (AROH-1i 2c-i, task 5295) ───────────────────
#
# A file of the ladder can hold its own ``COMMIT`` (207, 272, 296 and 413 do).
# So a caller's rollback does not undo a partial replay. On Cloud SQL the old
# one-transaction harness replayed 179 to 281 on the shared base, and 282 then
# failed. The COMMIT of 272 kept 200's body of ``provision_org_roles`` plus the
# rewrite of 272. The ledger then skipped 296 and 413 for good, so a new
# organization lost ``email:shared:manage`` and ``studio:publish``.
#
# Two rules stop it, and ``test_r8_shared_base_replay.py`` fences both:
#
# 1. :func:`exec_ladder_files` keeps no ledger, so it refuses the shared base.
# 2. :func:`_exec_file` refuses, on the shared base, a file whose function a
#    later file defines again or rewrites (:func:`superseded_definers`).
#    :func:`apply_ladder` is exempt: it runs the whole ladder in order, and it
#    follows the ledger for a login that is not a superuser.

#: ``CREATE [OR REPLACE] FUNCTION [public.]name(``.
_FUNCTION_DEF = re.compile(
    r"\bCREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(?:public\.)?\"?(\w+)\"?\s*\(", re.I)
#: A text rewrite of a live body names the function in ``proname = '...'``.
_FUNCTION_REWRITE = re.compile(r"\bproname\s*=\s*'(\w+)'", re.I)
_SQL_LINE_COMMENT = re.compile(r"--[^\n]*")

#: True while :func:`apply_ladder` or :func:`exec_ladder_files` runs files.
_IN_LADDER_RUN: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "tenant_ladder_run", default=False)


class SharedBaseReplay(RuntimeError):
    """A test tried to replay ladder files on the shared R8 base database."""


def _functions_of(sql: str) -> tuple[set[str], set[str]]:
    """The functions that *sql* defines, and the ones whose body it rewrites."""
    code = _SQL_LINE_COMMENT.sub("", sql)
    rewrites = set(_FUNCTION_REWRITE.findall(code)) if "pg_get_functiondef" in code else set()
    return set(_FUNCTION_DEF.findall(code)), rewrites


_SUPERSEDED: dict[tuple[str, ...], dict[str, dict[str, str]]] = {}


def superseded_definers() -> dict[str, dict[str, str]]:
    """``{file: {function: the last later file that defines or rewrites it}}``.

    A replay of such a file puts back an older body of the function, and no
    ledger runs the later file again. Found by content, never by number (R1).
    """
    files = ladder()
    if files not in _SUPERSEDED:
        touched = []
        for path in files:
            with open(path, encoding="utf-8") as fh:
                touched.append(_functions_of(fh.read()))
        found: dict[str, dict[str, str]] = {}
        for i, path in enumerate(files):
            for name in sorted(touched[i][0]):
                later = [os.path.basename(files[j]) for j in range(i + 1, len(files))
                         if name in touched[j][0] or name in touched[j][1]]
                if later:
                    found.setdefault(os.path.basename(path), {})[name] = later[-1]
        _SUPERSEDED.clear()
        _SUPERSEDED[files] = found
    return _SUPERSEDED[files]


def _current_database(conn) -> str:
    with conn.connection.dbapi_connection.cursor() as cur:
        cur.execute("SELECT current_database()")
        row = cur.fetchone()
    return str(row[0]) if row else ""


def _on_shared_base(conn) -> bool:
    base = ladder_base()
    return bool(base) and _current_database(conn) == base


def _refuse_superseded_on_base(conn, path: str) -> None:
    later = superseded_definers().get(os.path.basename(path))
    if later and _on_shared_base(conn):
        raise SharedBaseReplay(
            f"{os.path.basename(path)} defines {sorted(later)}, and a later file "
            f"defines or rewrites each one ({later}). A replay here puts an old "
            "body back on the shared R8 base, and the ledger never runs the later "
            "file again (task 5295). Replay it on a scratch database: "
            "create_scratch_db or the promoted fixture.")


_FUNCTION_DEFS_SQL = (
    "SELECT pg_get_functiondef(p.oid) FROM pg_catalog.pg_proc p "
    "JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace "
    "WHERE n.nspname = current_schema() AND p.prokind = 'f' "
    "AND p.proname = ANY(%s) ORDER BY p.oid"
)


@contextlib.contextmanager
def keep_function_bodies(engine, path):
    """Put back, on exit, the live body of each function that *path* defines.

    For a test that must replay an old migration on the shared base (task
    5295). It saves ``pg_get_functiondef`` of each such function before the
    block, and it runs each saved definition again in a ``finally``. A function
    that the block makes and that was absent before stays.
    """
    with open(path, encoding="utf-8") as fh:
        names = sorted(_functions_of(fh.read())[0])
    with engine.connect() as c:
        with c.connection.dbapi_connection.cursor() as cur:
            cur.execute(_FUNCTION_DEFS_SQL, (names,))
            saved = [str(row[0]) for row in cur.fetchall()]
        c.rollback()
    try:
        yield
    finally:
        with engine.begin() as c, c.connection.dbapi_connection.cursor() as cur:
            for definition in saved:
                cur.execute(definition)


_CONCURRENTLY = re.compile(
    r"(?i)\b(CREATE\s+(?:UNIQUE\s+)?INDEX|DROP\s+INDEX)\s+CONCURRENTLY\b")


def _without_concurrently(sql: str) -> str:
    """Drop ``CONCURRENTLY`` from a ``CREATE INDEX`` or a ``DROP INDEX``.

    Neither form with ``CONCURRENTLY`` can run inside a transaction block, and
    each caller of :func:`apply_ladder` holds one (``engine.begin()``). The
    real runner (``scripts/apply_migrations.sh``) pipes a file to psql with no
    single transaction, so it keeps the keyword. A scratch database has no
    concurrent writer, so a plain ``CREATE INDEX`` builds the same index here
    (migration 433, WS-STU C2c). A plain ``DROP INDEX`` drops the same index
    (``email_messages_drop_fts_gin``, FS-4, task 5831).
    """
    return _CONCURRENTLY.sub(r"\1", sql)


def _exec_file(conn, path: str) -> None:
    """Run one migration file verbatim on *conn*'s underlying DBAPI cursor.

    ⚠️ **Not ``exec_driver_sql``, and the reason is a real failure, not taste.**
    SQLAlchemy hands that call an (empty) parameter set, which makes psycopg3
    run its client-side placeholder pass over the SQL — and this ladder is full
    of ``LIKE '%status%'``. The first attempt died on::

        only '%s', '%b', '%t' are allowed as placeholders, got '%''

    The Console ladder never hit it because that SQL happens to contain no
    ``%``. Doubling every ``%`` to escape it was rejected: it is a text
    transformation on 176 files of production DDL, and it is wrong the day one
    of them legitimately contains ``%%``. Passing **no parameters at all** is
    the honest fix — psycopg3 skips interpolation entirely when ``params`` is
    None, and then uses the simple query protocol, which is also what lets one
    file carry many statements.

    The cursor comes from the connection the caller already opened, so this
    still runs inside the caller's transaction.

    Outside :func:`apply_ladder` and :func:`exec_ladder_files`, it refuses a
    file of :func:`superseded_definers` on the shared base (task 5295).
    """
    if not _IN_LADDER_RUN.get():
        _refuse_superseded_on_base(conn, path)
    with open(path, encoding="utf-8") as fh:
        sql = _without_concurrently(fh.read())
    with conn.connection.dbapi_connection.cursor() as cur:
        cur.execute(sql)


_IS_EMPTY_SQL = (
    "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"
)


#: Does row level security bind the LOGIN role? A new connection logs in as
#: ``session_user``, so that role decides, not a ``SET ROLE`` on the caller's.
_RLS_BINDS_SQL = (
    "SELECT NOT (rolsuper OR rolbypassrls) FROM pg_catalog.pg_roles "
    "WHERE rolname = session_user"
)

#: A lock that the caller's own transaction holds must fail a file, not hang it.
_PER_FILE_LOCK_TIMEOUT = "SET lock_timeout = '60s'"


def _rls_binds_owner(conn) -> bool:
    """Does RLS bind the LOGIN role (no superuser, no BYPASSRLS)?

    It reports the role's power, not what the role can see. After
    :func:`owner_parity` the login sees every row of a scratch database, and
    this still returns True (AROH-1i, task 5058)."""
    with conn.connection.dbapi_connection.cursor() as cur:
        cur.execute(_RLS_BINDS_SQL)
        row = cur.fetchone()
    return bool(row and row[0])


#: Is the LOGIN role a superuser? Only a superuser may replay the 9 lookup
#: files after migration 550. See :func:`ledger_applies`.
_SUPERUSER_SQL = (
    "SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = session_user"
)


def ledger_applies(conn) -> bool:
    """Does :func:`apply_ladder` follow the ledger for this login?

    Yes for every login that is not a superuser, BYPASSRLS or not. The 9 lookup
    files fail on FUNCTION OWNERSHIP, not on RLS. Migration 550 makes
    acb_definer the owner of the 9 and grants it WITH INHERIT FALSE to the
    owner. ``CREATE OR REPLACE`` checks ownership through ``has_privs_of_role``,
    which needs INHERIT, so the owner may not replace them. A BYPASSRLS owner
    is refused the same way (``deploy/gcp/db_init.sh`` lets the owner hold
    BYPASSRLS). A superuser passes every ownership check.

    A suite that proves a REPLAY can ask this and skip: for such a login a
    second :func:`apply_ladder` runs no file.
    """
    with conn.connection.dbapi_connection.cursor() as cur:
        cur.execute(_SUPERUSER_SQL)
        row = cur.fetchone()
    return not (row and row[0])


# ⚠️ The rules of the ledger belong to ``scripts/apply_migrations.sh``: the
# table and the read before its loop (about lines 104-160, ``ledger_state``
# and ``migration_state``), and the upsert after a file succeeds (about lines
# 311-319). This code mirrors them. When the two disagree, the runner is the
# fact and this module is the defect.

#: The runner's ledger, in the shape that ``scripts/apply_migrations.sh``
#: creates before its loop (and ``153_schema_migrations.sql`` documents). One
#: shape, so a database that either of them built reads as built to the other.
_LEDGER_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    " filename text PRIMARY KEY,"
    " checksum text NOT NULL,"
    " applied_at timestamptz NOT NULL DEFAULT now(),"
    " duration_ms integer)"
)

_LEDGER_READ = "SELECT filename, checksum FROM schema_migrations"

#: The runner's upsert, written after a file succeeds and never before.
_LEDGER_WRITE = (
    "INSERT INTO schema_migrations (filename, checksum, duration_ms) "
    "VALUES (:filename, :checksum, :duration_ms) "
    "ON CONFLICT (filename) DO UPDATE "
    "SET checksum = EXCLUDED.checksum, applied_at = now(), "
    "duration_ms = EXCLUDED.duration_ms"
)


def _checksum(path: str) -> str:
    """The runner's key: ``sha256sum`` of the RAW bytes of the file.

    Read in binary mode, before :func:`_without_concurrently` changes the
    text, so a file that carries ``CONCURRENTLY`` keeps the runner's checksum.
    """
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _read_ledger(conn) -> dict[str, str]:
    """Make the ledger if it is absent, then give ``{basename: checksum}``."""
    from sqlalchemy import text

    conn.execute(text(_LEDGER_DDL))
    return {name: sum_ for name, sum_ in conn.execute(text(_LEDGER_READ)).all()}


def _record(conn, path: str, checksum: str, started: float) -> None:
    from sqlalchemy import text

    conn.execute(text(_LEDGER_WRITE), {
        "filename": os.path.basename(path),
        "checksum": checksum,
        "duration_ms": int((time.monotonic() - started) * 1000),
    })


def _is_recorded(recorded: dict[str, str] | None, path: str, checksum: str) -> bool:
    return recorded is not None and recorded.get(os.path.basename(path)) == checksum


@contextlib.contextmanager
def _ledger_txn(engine):
    """One transaction on a new connection for a ledger read or write.

    It sets the same lock timeout as a file. A row of ``schema_migrations``
    that the caller's open transaction holds must fail the write, not hang it.
    """
    with engine.begin() as led:
        with led.connection.dbapi_connection.cursor() as cur:
            cur.execute(_PER_FILE_LOCK_TIMEOUT)
        yield led


def _exec_file_alone(engine, path: str) -> None:
    """Run one file on a new connection of ``engine``, in its own transaction."""
    with engine.begin() as file_conn:
        with file_conn.connection.dbapi_connection.cursor() as cur:
            cur.execute(_PER_FILE_LOCK_TIMEOUT)
        _exec_file(file_conn, path)


def exec_ladder_files(conn, paths, *, init_schema: bool = False) -> None:
    """Run some files of the ladder, in the order given, as :func:`apply_ladder`
    runs a file. It keeps no ledger. A suite that builds only part of the ladder,
    or runs it in two parts around a seed, uses this, not its own loop.

    For a superuser or BYPASSRLS login each file runs on *conn*, inside the
    caller's transaction. When RLS binds the login, each file runs on a new
    connection and commits on its own (:func:`_apply_per_file` gives the
    reason: after 241 the setting reads ``''`` on one connection, and 282 then
    fails with 22P02). ``init_schema=True`` runs ``01_schema.sql`` first.

    On that bound branch the files cannot see uncommitted work on *conn*, and
    they wait on its locks until the lock timeout. So commit each earlier
    write on *conn* (a seed, or ``owner_parity(conn, drop=True)``) in its own
    transaction before the call.

    It refuses the shared R8 base with :class:`SharedBaseReplay` (task 5295).
    It keeps no ledger, and a file can COMMIT on its own, so a part of the
    ladder there can put an old function body back for good.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    if _on_shared_base(conn):
        raise SharedBaseReplay(
            "exec_ladder_files runs part of the ladder with no ledger. On the "
            "shared R8 base that can put an old function body back for good, "
            "because a file can COMMIT on its own (task 5295). Run it on a "
            "database of create_scratch_db.")
    files = ([INIT_SCHEMA] if init_schema else []) + [str(p) for p in paths]
    with _ladder_run():
        if conn.dialect.is_async or not _rls_binds_owner(conn):
            for path in files:
                _exec_file(conn, path)
            return
        engine = create_engine(conn.engine.url, poolclass=NullPool, future=True)
        try:
            for path in files:
                _exec_file_alone(engine, path)
        finally:
            engine.dispose()


@contextlib.contextmanager
def _ladder_run():
    """Mark the files that run inside as a ladder run, which
    :func:`_exec_file` does not check."""
    token = _IN_LADDER_RUN.set(True)
    try:
        yield
    finally:
        _IN_LADDER_RUN.reset(token)


def _apply_per_file(conn, *, init_schema: bool, ledger: bool = False) -> None:
    """Run each file on a NEW connection, in its own transaction.

    That is what ``scripts/apply_migrations.sh`` does: one psql session for
    each file. A new connection reads ``app.tenant_id`` as NULL. The one
    connection of :func:`apply_ladder` cannot: once a file binds a tenant
    (``241_crm_tenancy.sql`` does, and then COMMITs), the setting reads ``''``
    on that connection for good. ``RESET`` and ``set_config(NULL)`` give ``''``
    too (measured, PG16). Under an old-form policy ``''::uuid`` raises 22P02,
    so the template build failed at 282 on Cloud SQL (AROH-1e, task 4420).

    With *ledger*, the ledger is read and written on new connections too, as
    the runner does. A row on the caller's *conn* would hold a lock that each
    file connection then waits for. Each row commits after its file commits.
    Each ledger connection has the lock timeout of a file connection.

    The engine is built from the URL OBJECT: ``str(url)`` hides the password
    as ``***``. It uses no pool, and it is disposed before this returns, so the
    template rename of ``test_h3_rls_promotion_rehearsal.py`` meets no session.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    engine = create_engine(conn.engine.url, poolclass=NullPool, future=True)

    def run(path: str) -> None:
        _exec_file_alone(engine, path)

    try:
        if init_schema:
            run(INIT_SCHEMA)  # init-only: the runner keeps no row for it
        recorded = None
        if ledger:
            with _ledger_txn(engine) as led:
                recorded = _read_ledger(led)
        for path in ladder():
            checksum = _checksum(path)
            if _is_recorded(recorded, path, checksum):
                continue
            started = time.monotonic()
            run(path)
            if recorded is not None:
                with _ledger_txn(engine) as led:
                    _record(led, path, checksum, started)
    finally:
        engine.dispose()


def apply_ladder(conn, *, per_file: bool | None = None) -> None:
    """Build the whole tenant schema on an open connection.

    Takes a connection rather than an engine so the caller decides the
    transaction. Every numbered migration is written to be idempotent
    (``IF NOT EXISTS``), which is what lets a suite apply it twice to prove
    replay-safety against a real server instead of against our reading of the
    DDL — and this function is therefore safe to call on every run.

    ``01_schema.sql`` is the exception and is applied **only to an empty
    database**, which is exactly when initdb would have applied it on a real
    box. It is not re-runnable (that is why the shell replayer skips it
    outright, leaving it to the container's entrypoint), so applying it to a
    database that already carries the schema would fail — and failing there
    would look like a migration bug rather than a fixture one.

    ⚠️ **Two paths (AROH-1e, task 4420).** ``per_file=None`` decides by the
    login role:

    * **It is a superuser or BYPASSRLS** (CI, the dev stack): every file runs
      on *conn*, inside the caller's transaction, as before. No policy binds
      the role, so an empty ``app.tenant_id`` cannot break a file, and CI pays
      nothing (CIV-9).
    * **RLS binds it** (Cloud SQL, where no role has BYPASSRLS): each file runs
      on a new connection and commits on its own, as the shell runner does.
      See :func:`_apply_per_file`. The files then do not roll back with the
      caller's transaction.

    ``per_file=True`` forces the second path, so a test can prove it on a
    superuser. An async driver (asyncpg, reached through ``run_sync``) always
    keeps the first path: a new asyncpg engine cannot run a file of many
    statements, and ``test_memory_tenant_guard.py`` needs the ladder to roll
    back with its outer transaction. So on Cloud SQL an async caller that is
    the FIRST to build an empty database still stops at 282 (241 leaves
    ``''`` and 608 has not run yet). On a database that a sync caller built
    first, it passes.

    ⚠️ **The ledger (AROH-1f, task 4814).** When the login role is not a
    superuser, both paths follow the runner's ledger, ``schema_migrations``. A file whose
    basename and sha256 match a row is skipped. A new or changed file runs, and
    then its row is upserted. ``01_schema.sql`` gets no row, as in the runner.
    On the first path the rows roll back with the caller's transaction.

    The reason: after migration 550, an owner that is not a superuser may not
    replay 222, 230, 236, 263, 282, 300, 425, 466 or 540, because acb_definer
    now owns the 9 lookups. BYPASSRLS does not help: the refusal is on
    function ownership, not on RLS (see :func:`ledger_applies`). Production
    never replays them, because of the ledger, and now the harness does not
    either for such an owner. A superuser login reads and writes no ledger,
    also with ``per_file=True``. It replays every file on each call, so CI
    still proves that a replay of the whole ladder is idempotent.

    The two gates differ on purpose. The ledger follows :func:`ledger_applies`
    (not a superuser). The per-file path follows :func:`_rls_binds_owner` (no
    superuser and no BYPASSRLS), because only RLS breaks the one connection.
    """
    with conn.connection.dbapi_connection.cursor() as cur:
        cur.execute(_IS_EMPTY_SQL)
        already_built = (cur.fetchone() or (0,))[0] > 0
    ledger = ledger_applies(conn)
    if per_file is None:
        per_file = conn.dialect.is_async is False and _rls_binds_owner(conn)
    with _ladder_run():
        if per_file:
            _apply_per_file(conn, init_schema=not already_built, ledger=ledger)
            return
        if not already_built:
            _exec_file(conn, INIT_SCHEMA)
        recorded = _read_ledger(conn) if ledger else None
        for path in ladder():
            checksum = _checksum(path)
            if _is_recorded(recorded, path, checksum):
                continue
            started = time.monotonic()
            _exec_file(conn, path)
            if recorded is not None:
                _record(conn, path, checksum, started)


@contextlib.asynccontextmanager
async def tenant_engine_scope(url: str):
    """Point ``acb_common.db`` at the tenant ladder DSN for one test.

    ⚠️ **Lives here rather than in a suite** *(moved 2026-08-19, WS-29 MT-1j
    slice 4)*. It was written inside ``test_deployment_resolve_cache.py``, and
    slice 4b's seam caller — ``acb_common.provisioning.
    provision_local_organization``, which goes through ``get_session_factory()``
    (the shared engine; deliberately NOT ``get_db()``, whose site-count ratchet
    may only go down — the module's own docstring carries the argument) — needs
    the same scope from ``test_org_provisioning.py``. A second copy of a process-
    singleton reset is exactly the mirror this module's docstring is about: the
    two would drift, and the one that forgot to dispose would leak sockets for
    the length of the run. The fences that were written against it
    (``test_the_scope_disposes_the_engine_it_finds_ALREADY_built``,
    ``test_the_ladder_dsn_does_not_leak_out_of_this_suite``) still exercise
    THIS function, by import.

    ⚠️ **The singletons are reset on SETUP as well as teardown.** ``_ENGINE``
    and ``_SESSION_FACTORY`` are module-level and process-wide; an earlier
    suite in the same process can have built one against a *different* DSN, and
    a scope that only cleaned up after itself would then run every assertion
    against that other database and pass or fail for reasons nothing here
    controls.

    The engine is disposed **inside the test's own event loop** — asyncpg
    connections belong to the loop that opened them, so a synchronous teardown
    running after the loop closed would leak them for the length of the run.

    ⚠️ **Setup DISPOSES what it drops** *(review note 2, 2026-08-18)*. It used
    to set ``_ENGINE = None`` and walk away, orphaning an engine an earlier
    suite had built with its pool still holding live sockets — once per suite,
    for the length of the run. Teardown always disposed; setup only forgot,
    which is the harder half to notice.
    """
    from acb_common import db as shared

    # ⚠️ **Two scopes of the SAME url at once share one scope** *(CIV-4e-2,
    # task 4499)*. ``asyncio.gather`` of two requests, each in its own scope,
    # interleaves: the first scope to end disposed the engine and took
    # DATABASE_URL away while the other request still ran. That request then
    # built a new engine from the default DSN and met "Connect call failed
    # ('127.0.0.1', 5432)" (pr-check run 46780912865, shard 1,
    # test_agent_limit_alerts_r8.py). Now a scope of the url of the newest
    # open scope joins it.
    #
    # Each scope keeps its own record (a frame), and its exit ends exactly that
    # record. Only the newest frame may change the engine and DATABASE_URL. A
    # frame that ends below an open one waits, and the newer frame keeps its
    # own url and engine; the waiting frame closes when the frames above it do.
    # So no exit order can point an open scope at another database.
    # Fence: test_tenant_engine_scope_joins.py.
    #
    # A join is for a CONCURRENT scope only: the newest frame is open in
    # another task, which this task did not open it in and does not run under.
    # A scope nested in the same task, or in a task that the frame's scope
    # started, pushes its own frame and disposes the engine it finds, as before
    # (test_deployment_resolve_cache.py::test_the_scope_disposes_the_engine_it_
    # finds_ALREADY_built). _LINEAGE holds the frames of this task's own line.
    top = _FRAMES[-1] if _FRAMES else None
    mine = _LINEAGE.get()
    if (top is not None and top["url"] == url and top["shares"] > 0
            and os.environ.get("DATABASE_URL") == url and id(top) not in mine):
        top["shares"] += 1
        token = _LINEAGE.set((*mine, id(top)))
        try:
            yield
        finally:
            _reset_lineage(token)
            await _leave(shared, top)
        return

    prior = os.environ.get("DATABASE_URL")
    stranded = shared._ENGINE
    shared._ENGINE = None
    shared._SESSION_FACTORY = None
    if stranded is not None:
        await stranded.dispose()
    os.environ["DATABASE_URL"] = url
    frame = {"url": url, "prior": prior, "shares": 1}
    _FRAMES.append(frame)
    token = _LINEAGE.set((*mine, id(frame)))
    try:
        yield
    finally:
        _reset_lineage(token)
        await _leave(shared, frame)


#: The open scopes, oldest first. Each frame holds its url, the DATABASE_URL
#: before it, and how many scopes share it.
_FRAMES: list[dict] = []

#: The ids of the frames that this task, or a task that started it, opened or
#: joined. A task copies it from the task that creates it.
_LINEAGE: contextvars.ContextVar[tuple[int, ...]] = contextvars.ContextVar(
    "tenant_engine_scope_lineage", default=())


def _reset_lineage(token) -> None:
    """Give back this task's line. An exit in another context cannot, and the
    frame still closes."""
    with contextlib.suppress(ValueError):
        _LINEAGE.reset(token)


async def _leave(shared, frame: dict) -> None:
    """End one share of *frame*. When the newest frames have no share left,
    close them: dispose the engine and give back the DATABASE_URL before each."""
    frame["shares"] -= 1
    while _FRAMES and _FRAMES[-1]["shares"] <= 0:
        done = _FRAMES.pop()
        engine = shared._ENGINE
        shared._ENGINE = None
        shared._SESSION_FACTORY = None
        if engine is not None:
            await engine.dispose()
        if done["prior"] is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = done["prior"]


#: The wait for the table lock of ALTER TABLE in :func:`triggers_off`. A seed
#: whose table another open transaction has written then fails with a lock
#: timeout, and it does not hang the run.
_TRIGGERS_OFF_LOCK_TIMEOUT = "15s"


@contextlib.contextmanager
def triggers_off(conn, *tables: str):
    """Turn the user triggers off for the writes inside the block (task 4421).

    A seed uses it to plant a row that a guard trigger refuses. *conn* is a
    SQLAlchemy connection in an open transaction. *tables* names each table
    whose triggers the writes in the block must skip.

    Two paths, chosen by the exact right of the role:

    * When the role may set ``session_replication_role`` (a superuser, as in
      CI), the block runs in ``replica`` mode. At the end the helper sets the
      earlier value again. Replica mode skips each trigger on each table, the
      foreign key checks too.
    * Else (a ``cloudsqlsuperuser`` on Cloud SQL), the helper disables by name
      each user trigger of *tables* that fires in ``origin`` mode. At the end it
      enables exactly those again. The role must own the tables. This path
      keeps the foreign key checks, and it skips no trigger of a table that
      *tables* does not name.

    Both paths stay inside the transaction of the caller. A rollback undoes
    each change. When the block raises, the helper tries the restore, and a
    failure of the restore never hides the first error.
    """
    from sqlalchemy import text

    if not tables:
        raise ValueError("triggers_off needs at least one table")
    # Resolve each name in both paths, so a wrong name fails in CI too.
    rels = [
        conn.execute(text("SELECT CAST(CAST(:t AS regclass) AS oid)::bigint"), {"t": t}).scalar_one()
        for t in tables
    ]
    may_set = conn.execute(text(
        "SELECT has_parameter_privilege(current_user, 'session_replication_role', 'SET')"
    )).scalar_one()

    if may_set:
        prior = conn.execute(text("SELECT current_setting('session_replication_role')")).scalar_one()
        conn.execute(text("SELECT set_config('session_replication_role', 'replica', true)"))

        def restore() -> None:
            conn.execute(text("SELECT set_config('session_replication_role', :v, true)"),
                         {"v": prior})
    else:
        # Only the triggers that fire in origin mode and not in replica mode.
        # A trigger that is off already ('D'), or ENABLE ALWAYS or ENABLE
        # REPLICA, stays as it is.
        names = [
            tuple(row) for rel in dict.fromkeys(rels) for row in conn.execute(text(
                "SELECT CAST(tgrelid AS regclass)::text, quote_ident(tgname) FROM pg_trigger "
                "WHERE tgrelid = CAST(:r AS oid) AND NOT tgisinternal AND tgenabled = 'O' "
                "ORDER BY tgname"), {"r": rel}).all()
        ]

        def alter(verb: str) -> None:
            if not names:
                return
            wait = conn.execute(text("SELECT current_setting('lock_timeout')")).scalar_one()
            conn.execute(text("SELECT set_config('lock_timeout', :v, true)"),
                         {"v": _TRIGGERS_OFF_LOCK_TIMEOUT})
            for rel, name in names:
                conn.execute(text(f"ALTER TABLE {rel} {verb} TRIGGER {name}"))
            conn.execute(text("SELECT set_config('lock_timeout', :v, true)"), {"v": wait})

        alter("DISABLE")

        def restore() -> None:
            alter("ENABLE")

    try:
        yield
    except BaseException:
        # A failed statement aborts the transaction, and the rollback of the
        # caller undoes the change. So an error here must not replace the
        # real one.
        with contextlib.suppress(Exception):
            restore()
        raise
    restore()


# ── Owner parity on a platform with no bypass (AROH-1i, task 5058) ───────────
#
# The R8 fixtures seed and read tenant rows through the LOGIN's own engine, with
# no tenant bound. In CI the login is a superuser, so RLS does not apply to it.
# On Cloud SQL the login (`postgres`) has no superuser and no BYPASSRLS, and no
# grant can give it BYPASSRLS. It owns the tables, and FORCE RLS binds the
# owner, so each unbound seed is refused and each unbound read sees no row.
#
# `owner_parity` gives that login the view of a superuser, in an R8 SCRATCH
# database only: one permissive policy per RLS table, TO the login and to no
# other role. Policies OR together, so the login sees and writes every row.
# FORCE stays on and every product policy stays as it is, so a suite app role
# (acb_app_*) is still bound. For a superuser or BYPASSRLS login it makes
# nothing, so CI tests the same catalog as before. Decision: Vijay,
# answer f85b6b99 on task 5058 (plan v2). Fence: tests/unit/test_r8_owner_parity.py.

#: The one harness-only policy name. A test that reads the exact policy set of a
#: table filters it out with :func:`product_policies`.
HARNESS_POLICY = "r8_owner_parity"

#: The comment that marks an R8 scratch database. Only the harness writes it,
#: with :func:`mark_scratch`, on a database that it created.
SCRATCH_COMMENT = "r8-scratch"


class NotScratch(RuntimeError):
    """owner_parity refused a database that is not an R8 scratch database."""


def ladder_base() -> str:
    """The database name of the R8 ladder DSN: the base of every scratch name.

    It reads the DSN as ``test_h3_rls_promotion_rehearsal`` does: the snapshot
    taken at launch first, then ``TENANT_LADDER_DATABASE_URL``."""
    from sqlalchemy.engine import make_url

    snap = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
    url = (snap if snap is not None else os.environ.get("TENANT_LADDER_DATABASE_URL", "")).strip()
    return (make_url(url).database or "") if url else ""


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def mark_scratch(conn, database: str) -> None:
    """Mark ``database`` as an R8 scratch database. Call it right after the
    CREATE DATABASE of a scratch copy. CREATE DATABASE ... TEMPLATE does not
    copy a database comment, so each copy needs its own mark."""
    from sqlalchemy import text

    conn.execute(text(
        f"COMMENT ON DATABASE {_quote_ident(database)} IS '{SCRATCH_COMMENT}'"))


def create_scratch_db(conn, database: str, *, owner: str | None = None) -> None:
    """CREATE DATABASE ``database`` and mark it with :func:`mark_scratch`.

    ``conn`` is an AUTOCOMMIT connection to the server (the ladder base). The
    caller builds the schema in the new database, then calls
    :func:`owner_parity` on a connection to it before a seed or a read that RLS
    would bind. ``owner`` (a role name, not a value from input) then gets the
    database. The mark comes first, while the login of ``conn`` still owns the
    database, so it does not need the INHERIT right on ``owner``. Fence 7
    (``test_r8_owner_parity_static.py``) counts a call of this function as a
    database of the file's own."""
    from sqlalchemy import text

    conn.execute(text(f"CREATE DATABASE {_quote_ident(database)}"))
    mark_scratch(conn, database)
    if owner:
        conn.execute(text(
            f"ALTER DATABASE {_quote_ident(database)} OWNER TO {_quote_ident(owner)}"))


def _guard_scratch(conn, base: str) -> None:
    from sqlalchemy import text

    db, comment = conn.execute(text(
        "SELECT d.datname, shobj_description(d.oid, 'pg_database') "
        "FROM pg_catalog.pg_database d WHERE d.datname = current_database()")).one()
    why = None
    if not base:
        why = "the R8 ladder DSN is unset, so no scratch base is known"
    elif db == base:
        why = f"it is the ladder base database {base!r} itself"
    elif not db.startswith(base + "_"):
        why = f"its name does not start with {base + '_'!r}"
    elif comment != SCRATCH_COMMENT:
        why = f"it has no {SCRATCH_COMMENT!r} comment (mark_scratch)"
    if why:
        raise NotScratch(f"owner_parity refuses database {db!r}: {why}.")


def owner_parity(conn, *, drop: bool = False, base: str | None = None) -> int:
    """Give the LOGIN of ``conn`` the RLS view of a superuser, in an R8 scratch
    database, when RLS binds that login. ``drop=True`` takes it away again.

    Returns the number of policies made (or dropped). It returns 0 and makes
    nothing for a superuser or BYPASSRLS login. For a bound login it first
    refuses, with :class:`NotScratch`, a database that is the ladder base, that
    is not named ``<base>_...``, or that has no :data:`SCRATCH_COMMENT`.

    ``drop=True`` is for a suite that tests an owner path that production runs
    as the owner (the tenant-bound SECURITY DEFINER functions), so that its
    owner stays bound as on Cloud SQL. Slice 2b of task 5058 adds those calls.
    """
    from sqlalchemy import text

    if not _rls_binds_owner(conn):
        return 0
    _guard_scratch(conn, ladder_base() if base is None else base)
    if drop:
        rels = conn.execute(text(
            "SELECT CAST(p.polrelid AS regclass)::text FROM pg_catalog.pg_policy p "
            "WHERE p.polname = :n ORDER BY 1"), {"n": HARNESS_POLICY}).scalars().all()
        for rel in rels:
            conn.execute(text(f"DROP POLICY {HARNESS_POLICY} ON {rel}"))
        return len(rels)
    login = conn.execute(text("SELECT session_user")).scalar_one()
    rows = conn.execute(text(
        "SELECT CAST(c.oid AS regclass)::text, "
        "       pg_catalog.pg_get_userbyid(c.relowner) = session_user "
        "  FROM pg_catalog.pg_class c "
        "  JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
        " WHERE c.relrowsecurity AND c.relkind IN ('r', 'p') "
        "   AND n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema' "
        " ORDER BY 1")).all()
    made, not_owned = 0, []
    for rel, owned in rows:
        if not owned:
            not_owned.append(rel)
            continue
        conn.execute(text(f"DROP POLICY IF EXISTS {HARNESS_POLICY} ON {rel}"))
        conn.execute(text(
            f"CREATE POLICY {HARNESS_POLICY} ON {rel} AS PERMISSIVE FOR ALL "
            f"TO {_quote_ident(login)} USING (true) WITH CHECK (true)"))
        made += 1
    if not_owned:
        import warnings

        warnings.warn(
            f"owner_parity: {login} does not own {len(not_owned)} RLS table(s), so "
            f"they keep the bound view: {', '.join(not_owned[:10])}", stacklevel=2)
    return made


def product_policies(conn, table: str) -> list[str]:
    """The names of the product policies on ``table``: every policy but
    :data:`HARNESS_POLICY`. A test that asserts the exact policy set of a table
    reads it through here, so owner parity on Cloud SQL does not change it."""
    from sqlalchemy import text

    return list(conn.execute(text(
        "SELECT policyname FROM pg_catalog.pg_policies "
        "WHERE tablename = :t AND policyname <> :h ORDER BY 1"),
        {"t": table, "h": HARNESS_POLICY}).scalars().all())
