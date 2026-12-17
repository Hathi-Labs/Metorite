"""Task 3844 and task 3886 — the notes keys are per org (R6).

Migration 125 made ``owner_email`` alone the primary key of ``copilot_config``
(``copilot_config_pkey``). Migration 99 made ``(user_id, lower(term))`` unique
over all orgs on ``notes_glossary`` (``notes_glossary_user_term_idx``). FORCE
RLS hides the row of another org, but a unique index does not. So the insert
of org B failed when org A held the key, and the error told org B that
another org held it.

The fix is an expand/contract pair (R6), because the deploy applies
migrations before it restarts the services:

* **Expand (the migration ``*_notes_keys_per_org.sql``, task 3844).** It
  adds ``copilot_config_org_owner_key`` on ``(organization_id, owner_email)``
  and ``notes_glossary_org_user_term_idx`` on
  ``(organization_id, user_id, lower(term))``. It keeps the old keys. The
  three writers name the new indexes as their conflict targets.
* **Contract (the migration ``*_notes_keys_per_org_contract.sql``, task
  3886, a later release).** It moves the primary key of ``copilot_config``
  to ``copilot_config_org_owner_key`` (``PRIMARY KEY USING INDEX``, as PR
  2719 does for ``agent_avatars``), so the table never has no primary key.
  Postgres renames the index to ``copilot_config_org_owner_pkey``. It drops
  ``notes_glossary_user_term_idx``, and ``notes_glossary`` keeps its ``id``
  primary key. Now each org keeps its own row for one key.

The DB tests run on a REAL, phase-4-promoted catalog, as the NOSUPERUSER
NOBYPASSRLS app role, through the real route functions and the real
``acb_common.db.tenant_session`` (``bind_tenant`` binds the org, as the auth
dependency does). The ladder applies both migrations, so the module's
promoted database is in the contract state.

Mutations this suite catches (R7):

* the contract removed, or its old primary key kept: the schema test goes
  red, the write of org B fails on the old key, and the old SQL strings
  still resolve;
* the glossary drop removed from the contract: the schema test and the
  cross-org glossary write go red;
* the NULL guard removed from the contract: the refusal test goes red;
* a contract that cannot run twice: the replay test goes red;
* a writer back to its old conflict target: the hermetic source fence goes
  red, and the write fails, because no unique rule on the old columns
  remains.

Run (a PRIVATE ladder database, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5434/<your_db> \\
        uv run pytest tests/unit/test_notes_keys_per_org_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]

_CFG_NEW = "copilot_config_org_owner_key"
_CFG_OLD = "copilot_config_pkey"
#: The primary key name that the contract release gives copilot_config.
_CFG_CONTRACT_PK = "copilot_config_org_owner_pkey"
_GLS_NEW = "notes_glossary_org_user_term_idx"
_GLS_OLD = "notes_glossary_user_term_idx"

#: The expand file, found by CONTENT, never by number (R1).
_EXPAND = sorted(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if f"CREATE UNIQUE INDEX IF NOT EXISTS {_CFG_NEW}" in p.read_text(encoding="utf-8")
)
#: The contract file, found by CONTENT, never by number (R1).
_CONTRACT = sorted(
    p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
    if f"PRIMARY KEY USING INDEX {_CFG_NEW}" in p.read_text(encoding="utf-8")
)

TAG = uuid.uuid4().hex[:8]
_DOMAIN = f"{TAG}.k3844.test"
_LIKE = f"%@{_DOMAIN}"

#: The SQL of the OLD gateway, word for word. After the contract no unique
#: rule matches its conflict targets, so it fails.
_OLD_CFG_SQL = (
    "INSERT INTO copilot_config (owner_email, instructions) "
    "VALUES (:e, :i) ON CONFLICT (owner_email) DO UPDATE "
    "SET instructions = EXCLUDED.instructions, updated_at = now()"
)
_OLD_GLS_SQL = (
    "INSERT INTO notes_glossary (user_id, term) VALUES (:u, :t) "
    "ON CONFLICT (user_id, lower(term)) DO UPDATE SET term=EXCLUDED.term "
    "RETURNING id, term"
)


def _email(name: str) -> str:
    return f"{name}-{uuid.uuid4().hex[:6]}@{_DOMAIN}"


# ==========================================================================
# 1. Hermetic: the migration and the writers. No database.
# ==========================================================================
def test_the_expand_migration_is_found_and_keeps_the_old_keys() -> None:
    """One file adds both new indexes. It drops no old key, because the old
    gateway's conflict targets need them until the restart (R6)."""
    assert len(_EXPAND) == 1, _EXPAND
    body = _EXPAND[0].read_text(encoding="utf-8")
    assert f"CREATE UNIQUE INDEX IF NOT EXISTS {_GLS_NEW}" in body
    code = "\n".join(
        line for line in body.splitlines() if not line.lstrip().startswith("--"))
    assert not re.search(r"\bDROP\b", code, re.I), "the expand file drops something"


def _code(path: Path) -> str:
    """The SQL of *path* with no ``--`` comment line."""
    return "\n".join(
        line for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--"))


def _number(path: Path) -> int:
    return int(path.name.split("_", 1)[0])


def test_the_contract_migration_is_found_and_drops_only_the_old_keys() -> None:
    """One file moves the primary key and drops the old glossary key. It runs
    after the expand file, it refuses a NULL org, and the drop and the add of
    the primary key are one statement, so the table always has a key."""
    assert len(_CONTRACT) == 1, _CONTRACT
    assert len(_EXPAND) == 1, _EXPAND
    assert _number(_CONTRACT[0]) > _number(_EXPAND[0]), (_CONTRACT, _EXPAND)
    code = _code(_CONTRACT[0])
    assert "SET LOCAL lock_timeout" in code
    assert code.count("RAISE EXCEPTION") == 2, "a NULL-org guard is missing"
    for table in ("copilot_config", "notes_glossary"):
        assert f"FROM {table} WHERE organization_id IS NULL" in code, table
    assert re.search(
        r"DROP CONSTRAINT %I,\s*'\s*'ADD CONSTRAINT " + _CFG_CONTRACT_PK, code), (
        "the drop and the add of the primary key are not one statement")
    assert f"DROP INDEX IF EXISTS {_GLS_OLD};" in code
    drops = re.findall(r"\bDROP\s+(\w+)", code)
    assert sorted(d.upper() for d in drops) == ["CONSTRAINT", "INDEX"], drops


#: The bound org, as the notes reads name it (the idiom of ``chat_search``).
_BOUND_ORG = (
    "organization_id = "
    "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"
)


def test_each_settings_read_names_the_bound_org() -> None:
    """Defence in depth (task 3886). Each org may now hold a row for one
    address, so a read by ``owner_email`` alone would pick any org's row for
    a role that bypasses RLS. Each read also names the bound org."""
    from gateway.routes.notes import copilot_agenda, settings

    for name, sql in (("settings._SETTINGS_SQL", settings._SETTINGS_SQL),
                      ("copilot_agenda._INSTRUCTIONS_SQL",
                       copilot_agenda._INSTRUCTIONS_SQL)):
        assert _BOUND_ORG in sql, f"{name} does not name the bound org: {sql}"
    assert not hasattr(copilot_agenda, "instructions_for_meeting")


#: The writers of each table, and the old conflict target that they must not
#: name. The contract release drops the unique rule that each one needs.
_OLD_TARGETS = {
    "copilot_config": re.compile(r"ON\s+CONFLICT\s*\(\s*owner_email\s*\)", re.I),
    "notes_glossary": re.compile(
        r"ON\s+CONFLICT\s*\(\s*user_id\s*,\s*lower\s*\(\s*term\s*\)\s*\)", re.I),
}


@pytest.mark.parametrize("table", sorted(_OLD_TARGETS))
def test_no_notes_writer_names_an_old_conflict_target(table: str) -> None:
    """Each file under ``apps/`` and ``packages/`` that inserts into the table
    names no old conflict target. The contract release drops the old key, and
    such a clause would then fail on each write."""
    insert = re.compile(rf"INSERT\s+INTO\s+{table}\s*\(", re.I)
    writers, offenders = [], []
    for top in ("apps", "packages"):
        for path in sorted((_ROOT / top).rglob("*.py")):
            if "node_modules" in path.parts:
                continue
            body = path.read_text(encoding="utf-8")
            if not insert.search(body):
                continue
            writers.append(path.relative_to(_ROOT).as_posix())
            if _OLD_TARGETS[table].search(body):
                offenders.append(path.relative_to(_ROOT).as_posix())
    assert writers, f"no writer of {table} found: the scan is broken"
    assert offenders == [], offenders


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_notes_keys_per_org_r8.py" in r8_lists.must_run()


# ==========================================================================
# 2. R8: the real catalog, the app role, the real routes.
# ==========================================================================
@pytest.fixture(scope="module")
def keys_db(promoted) -> Iterator[Any]:  # noqa: F811
    """The promoted catalog. The rows of this module go at the end."""
    yield promoted
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM copilot_config WHERE owner_email LIKE :l"),
                  {"l": _LIKE})
        c.execute(text("DELETE FROM notes_glossary WHERE user_id LIKE :l"),
                  {"l": _LIKE})


@pytest.fixture
def as_app(keys_db, monkeypatch) -> Iterator[Any]:
    """``acb_common.db.tenant_session`` opens as the app role, one fresh
    backend each (no pool, so no connection crosses an event loop)."""
    from acb_common import db as common_db
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    url = keys_db.app_url.set(drivername="postgresql+asyncpg")
    eng = create_async_engine(url, poolclass=NullPool)
    factory = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(common_db, "get_session_factory", lambda: factory)
    yield keys_db


@contextmanager
def _as_tenant(org: str) -> Iterator[None]:
    """Bind *org* the way the auth dependency does."""
    from acb_common.db import bind_tenant, release_tenant

    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


def _user(email: str, org: str) -> Any:
    from acb_auth import UserContext
    from acb_auth.roles import UserRole

    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org)


def _write_instructions(email: str, org: str, value: str) -> None:
    from gateway.routes.notes.copilot_agenda import (
        InstructionsRequest,
        write_instructions,
    )

    with _as_tenant(org):
        asyncio.run(write_instructions(InstructionsRequest(instructions=value),
                                       user=_user(email, org)))


def _put_settings(email: str, org: str, value: str) -> None:
    from gateway.routes.notes.settings import NotesSettings, put_settings

    with _as_tenant(org):
        asyncio.run(put_settings(NotesSettings(copilot_instructions=value),
                                 user=_user(email, org)))


def _add_term(email: str, org: str, term: str) -> Any:
    from gateway.routes.notes.glossary import AddTermRequest, add_term

    with _as_tenant(org):
        return asyncio.run(add_term(AddTermRequest(term=term), user=_user(email, org)))


def _cfg_rows(db, email: str) -> dict[str, str | None]:
    """Every settings row for *email*, as the owner sees it: ``{org: text}``."""
    with db.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text AS org, instructions FROM copilot_config "
            "WHERE owner_email = :e"), {"e": email}).all()
    return {r.org: r.instructions for r in rows}


def _gls_rows(db, email: str) -> dict[str, list[str]]:
    """Every glossary term for *email*, as the owner sees it: ``{org: terms}``."""
    with db.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text AS org, term FROM notes_glossary "
            "WHERE user_id = :u ORDER BY term"), {"u": email}).all()
    out: dict[str, list[str]] = {}
    for r in rows:
        out.setdefault(r.org, []).append(r.term)
    return out


def _index_def(db, name: str) -> str | None:
    with db.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT indexdef FROM pg_indexes WHERE indexname = :n"),
            {"n": name}).scalar()


# ── Contract: only the per-org keys exist ───────────────────────────────────

def _primary_key(db, table: str) -> tuple[str | None, str | None]:
    """The name and the index definition of the primary key of *table*."""
    with db.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT c.conname, pg_get_indexdef(c.conindid) FROM pg_constraint c "
            "WHERE c.conrelid = CAST(:t AS regclass) AND c.contype = 'p'"),
            {"t": table}).first()
    return (row[0], row[1]) if row is not None else (None, None)


@_DB_GATE
def test_the_contract_schema_holds_only_the_per_org_keys(keys_db) -> None:
    """The primary key of copilot_config is the per-org key, the old keys are
    gone, and the per-org glossary index stays."""
    name, indexdef = _primary_key(keys_db, "copilot_config")
    assert name == _CFG_CONTRACT_PK, name
    assert indexdef is not None
    assert indexdef.endswith("(organization_id, owner_email)"), indexdef
    assert _index_def(keys_db, _CFG_CONTRACT_PK) == indexdef
    assert _index_def(keys_db, _CFG_OLD) is None, "the old primary key stays"
    assert _index_def(keys_db, _CFG_NEW) is None, "the index kept its old name"
    assert _index_def(keys_db, _GLS_OLD) is None, "the old glossary key stays"
    gls_new = _index_def(keys_db, _GLS_NEW)
    assert gls_new is not None and "UNIQUE" in gls_new
    assert gls_new.endswith("(organization_id, user_id, lower(term))"), gls_new


def _apply_contract(db) -> None:
    """Run the contract file verbatim, as the runner does: in autocommit, so
    its own BEGIN and COMMIT hold the transaction. A raw DBAPI cursor with no
    parameters, so psycopg makes no placeholder pass over ``%I``."""
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    eng = create_engine(db.admin_engine.url, isolation_level="AUTOCOMMIT",
                        poolclass=NullPool)
    try:
        with eng.connect() as c, c.connection.dbapi_connection.cursor() as cur:
            cur.execute(_CONTRACT[0].read_text(encoding="utf-8"))
    finally:
        eng.dispose()


def _per_org_cfg_keys(db) -> int:
    """The unique indexes of copilot_config on (organization_id, owner_email)."""
    with db.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT count(*) FROM pg_indexes WHERE tablename = 'copilot_config' "
            "AND indexdef LIKE 'CREATE UNIQUE INDEX %' "
            "AND indexdef LIKE '%(organization_id, owner_email)'")).scalar_one()


@pytest.fixture
def expand_state(keys_db) -> Iterator[Any]:
    """The schema of the release before the contract: the old primary key, the
    per-org index under its expand name and the old glossary key. The rows of
    this module go first, because the old keys are over all orgs. At the end
    the contract file runs again, so the module ends in the contract state."""
    with keys_db.admin_engine.begin() as c:
        c.execute(text("DELETE FROM copilot_config WHERE owner_email LIKE :l"),
                  {"l": _LIKE})
        c.execute(text("DELETE FROM notes_glossary WHERE user_id LIKE :l"),
                  {"l": _LIKE})
        c.execute(text(f"ALTER TABLE copilot_config DROP CONSTRAINT {_CFG_CONTRACT_PK}"))
        c.execute(text(f"CREATE UNIQUE INDEX {_CFG_NEW} "
                       "ON copilot_config (organization_id, owner_email)"))
        c.execute(text(f"ALTER TABLE copilot_config ADD CONSTRAINT {_CFG_OLD} "
                       "PRIMARY KEY (owner_email)"))
        c.execute(text(f"CREATE UNIQUE INDEX {_GLS_OLD} "
                       "ON notes_glossary (user_id, lower(term))"))
    try:
        yield keys_db
    finally:
        _apply_contract(keys_db)


@_DB_GATE
def test_the_contract_runs_twice_from_the_expand_state(expand_state) -> None:
    """The first run moves the primary key and drops the old glossary key. The
    second run changes nothing and does not fail (the runner tries a file
    again after a lock timeout)."""
    db = expand_state
    assert _primary_key(db, "copilot_config")[0] == _CFG_OLD
    assert _index_def(db, _GLS_OLD) is not None
    for run in (1, 2):
        _apply_contract(db)
        name, indexdef = _primary_key(db, "copilot_config")
        assert name == _CFG_CONTRACT_PK, (run, name)
        assert indexdef is not None
        assert indexdef.endswith("(organization_id, owner_email)"), (run, indexdef)
        assert _index_def(db, _CFG_OLD) is None, run
        assert _index_def(db, _CFG_NEW) is None, run
        assert _index_def(db, _GLS_OLD) is None, run
        assert _index_def(db, _GLS_NEW) is not None, run
        assert _per_org_cfg_keys(db) == 1, run


@_DB_GATE
@pytest.mark.parametrize("table", ["copilot_config", "notes_glossary"])
def test_the_contract_refuses_a_row_with_no_org(expand_state, table: str) -> None:
    """A database that never ran the tenancy phases can hold a row with no
    org. The contract refuses it by name and changes nothing. RLS is off on
    the table for the case, so the owner sees the row, as a superuser does."""
    db = expand_state
    user_col = "owner_email" if table == "copilot_config" else "user_id"
    extra = "" if table == "copilot_config" else ", term"
    value = "" if table == "copilot_config" else ", 'NullOrg'"
    email = _email("null")
    with db.admin_engine.begin() as c:
        c.execute(text(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY"))
        c.execute(text(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY"))
        c.execute(text(f"ALTER TABLE {table} ALTER COLUMN organization_id DROP NOT NULL"))
        c.execute(text(f"INSERT INTO {table} ({user_col}, organization_id{extra}) "
                       f"VALUES (:e, NULL{value})"), {"e": email})
    try:
        # The raw DBAPI cursor raises the error class of the driver.
        with pytest.raises(Exception) as err:
            _apply_contract(db)
        assert f"{table} has rows with no organization" in str(err.value), err.value
        # The RAISE rolled back the whole file.
        assert _primary_key(db, "copilot_config")[0] == _CFG_OLD
        assert _index_def(db, _GLS_OLD) is not None
    finally:
        with db.admin_engine.begin() as c:
            c.execute(text(f"DELETE FROM {table} WHERE {user_col} = :e"), {"e": email})
            c.execute(text(f"ALTER TABLE {table} ALTER COLUMN organization_id SET NOT NULL"))
            c.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
            c.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))


@_DB_GATE
def test_a_same_org_settings_write_updates_through_the_new_key(as_app) -> None:
    """Both settings writers update one row in one org. Without the index, the
    conflict target matches no unique rule and each write fails."""
    a = as_app.org_a
    email = _email("ana")
    _write_instructions(email, a, "first")
    _write_instructions(email, a, "second")
    assert _cfg_rows(as_app, email) == {a: "second"}
    _put_settings(email, a, "third")
    _put_settings(email, a, "fourth")
    assert _cfg_rows(as_app, email) == {a: "fourth"}


@_DB_GATE
def test_a_same_org_glossary_add_is_idempotent_through_the_new_key(as_app) -> None:
    """A second add of one term, in another case, returns the same row."""
    a = as_app.org_a
    email = _email("ana")
    first = _add_term(email, a, "Kubernetes")
    second = _add_term(email, a, "kubernetes")
    assert first.id == second.id
    assert _gls_rows(as_app, email) == {a: ["kubernetes"]}


@_DB_GATE
@pytest.mark.parametrize("which", ["copilot_config", "notes_glossary"])
def test_the_old_conflict_targets_no_longer_resolve(as_app, which: str) -> None:
    """The OLD gateway's SQL, word for word, as the app role bound to org A.
    No unique rule on the old columns remains, so Postgres refuses it. This
    is why the contract ships only one release after the expand (R6)."""
    from sqlalchemy import create_engine
    from sqlalchemy.exc import ProgrammingError
    from sqlalchemy.pool import NullPool

    email = _email("old")
    sql, params = (
        (_OLD_CFG_SQL, {"e": email, "i": "one"}) if which == "copilot_config"
        else (_OLD_GLS_SQL, {"u": email, "t": "Grafana"}))
    eng = create_engine(as_app.app_url, future=True, poolclass=NullPool)
    try:
        with pytest.raises(ProgrammingError) as err, eng.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": as_app.org_a})
            c.execute(text(sql), params)
    finally:
        eng.dispose()
    assert "no unique or exclusion constraint" in str(err.value), err.value
    assert _cfg_rows(as_app, email) == {} and _gls_rows(as_app, email) == {}


@_DB_GATE
def test_a_key_another_org_holds_is_a_new_row_of_that_org(as_app) -> None:
    """The contract flips the expand pin. Org B's write of a key that org A
    holds inserts the row of org B. Org A's row stays as it was."""
    a, b = as_app.org_a, as_app.org_b
    email = _email("shared")
    _write_instructions(email, a, "a-value")
    _add_term(email, a, "Shared")

    _write_instructions(email, b, "b-value")
    _add_term(email, b, "shared")

    assert _cfg_rows(as_app, email) == {a: "a-value", b: "b-value"}
    assert _gls_rows(as_app, email) == {a: ["Shared"], b: ["shared"]}


# ── Contract: each org keeps its own row ────────────────────────────────────

@_DB_GATE
def test_after_the_contract_each_org_keeps_its_own_row(as_app) -> None:
    db = as_app
    a, b = db.org_a, db.org_b
    email = _email("both")

    # The contract never leaves copilot_config with no primary key.
    with db.admin_engine.connect() as c:
        pk = c.execute(text(
            "SELECT pg_get_indexdef(i.indexrelid) FROM pg_index i "
            "WHERE i.indrelid = 'copilot_config'::regclass AND i.indisprimary"
        )).scalar()
    assert pk is not None and "organization_id" in pk and "owner_email" in pk, (
        "the contract leaves copilot_config with no primary key on "
        f"(organization_id, owner_email): {pk!r}")

    # Each org writes one key, and a second write of each org updates its row.
    _write_instructions(email, a, "a-value")
    _write_instructions(email, b, "b-value")
    _put_settings(email, b, "b-second")
    assert _cfg_rows(db, email) == {a: "a-value", b: "b-second"}

    # Each org holds the same glossary term, and a re-add stays in its org.
    a_term = _add_term(email, a, "Shared")
    b_term = _add_term(email, b, "shared")
    b_again = _add_term(email, b, "SHARED")
    assert a_term.id != b_term.id
    assert b_term.id == b_again.id
    assert _gls_rows(db, email) == {a: ["Shared"], b: ["SHARED"]}
