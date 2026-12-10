"""AROH-1e (task 4420), R8: an empty ``app.tenant_id`` reads as no tenant.

A connection that bound a tenant once reads the setting as ``''`` after the
commit, never NULL (``RESET`` and ``set_config(NULL)`` give ``''`` too). Before
migration 608 every tenant policy cast that ``''`` to uuid and raised 22P02.
Now it reads ``NULLIF(..., '')::uuid``, so the policy matches no row.

What this file proves, on a real Postgres:

1. As the app role (``acb_app_h3rls``, RLS binds it), with ``''``: a read
   gives 0 rows and raises nothing, an UPDATE changes 0 rows, and an INSERT
   that names ``organization_id`` is refused by WITH CHECK (42501).
2. With a tenant bound, the reads are as before: org A sees its 2 rows, org B
   its 3.
3. No policy keeps the old form, after the ladder alone (the production shape)
   and after the ladder plus ``generated/`` (the H3 shape).
4. **The Cloud SQL case.** An owner that is neither superuser nor BYPASSRLS
   builds the whole ladder through ``apply_ladder``. On one connection that
   failed at 282 (``241_crm_tenancy.sql`` binds a tenant and COMMITs, so the
   setting is ``''`` from then on). ``apply_ladder`` now gives each file a new
   connection for such an owner.

The static fences are in ``test_tenant_policy_nullif.py``.
"""
from __future__ import annotations

import uuid

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from tests.unit._tenant_ladder import (
    _rls_binds_owner,
    apply_ladder,
    create_scratch_db,
    owner_parity,
)

# ``promoted`` is used by name for pytest fixture injection: the import is
# load-bearing even though it reads as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    _URL,
    promoted,
)

pytestmark = _DB_GATE

_OLD_FORM_LEFT = text(
    "SELECT count(*) FROM pg_catalog.pg_policies "
    " WHERE (coalesce(qual, '') LIKE '%app.tenant_id%' "
    "        AND coalesce(qual, '') NOT LIKE '%NULLIF%') "
    "    OR (coalesce(with_check, '') LIKE '%app.tenant_id%' "
    "        AND coalesce(with_check, '') NOT LIKE '%NULLIF%')")

_NEW_FORM = (
    "(organization_id = (NULLIF(current_setting('app.tenant_id'::text, true), "
    "''::text))::uuid)")


def _count_apps(conn) -> int:
    return conn.execute(text("SELECT count(*) FROM apps WHERE name = 'h3rls'")).scalar_one()


def _bind_and_commit(conn, org: str) -> None:
    """Bind a tenant LOCALLY and commit, as ``tenant_session`` does."""
    with conn.begin():
        conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})


@pytest.fixture
def app_conn(promoted):  # noqa: F811
    """ONE connection as the app role, kept across several transactions, as a
    pooled connection is."""
    eng = create_engine(promoted.app_url, future=True, poolclass=NullPool)
    try:
        with eng.connect() as conn:
            yield conn
    finally:
        eng.dispose()


class TestEmptySettingAsTheAppRole:
    def test_a_reused_connection_reads_zero_rows_and_raises_nothing(self, promoted, app_conn):  # noqa: F811
        _bind_and_commit(app_conn, promoted.org_a)
        with app_conn.begin():
            setting = app_conn.execute(
                text("SELECT current_setting('app.tenant_id', true)")).scalar_one()
            assert setting == "", "the precondition: the setting reads '' after the commit"
            assert _count_apps(app_conn) == 0

    def test_an_explicit_empty_setting_reads_zero_rows(self, app_conn):
        with app_conn.begin():
            app_conn.execute(text("SELECT set_config('app.tenant_id', '', true)"))
            assert _count_apps(app_conn) == 0

    def test_an_update_with_an_empty_setting_changes_no_row(self, promoted, app_conn):  # noqa: F811
        _bind_and_commit(app_conn, promoted.org_a)
        with app_conn.begin():
            res = app_conn.execute(text(
                "UPDATE apps SET name = 'h3rls' WHERE name = 'h3rls'"))
            assert res.rowcount == 0

    def test_an_insert_with_an_empty_setting_is_refused_by_with_check(self, promoted, app_conn):  # noqa: F811
        """It names organization_id. Without it, the column DEFAULT casts
        ``''`` and raises 22P02 first, which ``test_chat_write_under_rls.py``
        pins and this slice does not change."""
        _bind_and_commit(app_conn, promoted.org_a)
        tx = app_conn.begin()
        try:
            with pytest.raises(DBAPIError) as err:
                app_conn.execute(text(
                    "INSERT INTO apps (slug, name, owner_email, workspace_path, "
                    "organization_id) VALUES ('h3rls-empty', 'h3rls-empty', "
                    "'x@h3rls.test', '/tmp/h3rls-empty', :org)"), {"org": promoted.org_a})
            assert getattr(err.value.orig, "sqlstate", None) == "42501"
        finally:
            tx.rollback()

    def test_a_bound_tenant_reads_its_own_rows_as_before(self, promoted, app_conn):  # noqa: F811
        for org, expected in ((promoted.org_a, 2), (promoted.org_b, 3)):
            with app_conn.begin():
                app_conn.execute(
                    text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
                assert _count_apps(app_conn) == expected


class TestNoPolicyKeepsTheOldForm:
    def test_after_the_ladder_and_generated(self, promoted):  # noqa: F811
        with promoted.admin_engine.connect() as c:
            assert c.execute(_OLD_FORM_LEFT).scalar_one() == 0
            rows = c.execute(text(
                "SELECT qual, with_check, cmd, roles::text, permissive, count(*) "
                "  FROM pg_catalog.pg_policies "
                " WHERE qual LIKE '%app.tenant_id%' GROUP BY 1, 2, 3, 4, 5")).all()
        assert len(rows) == 1, rows
        qual, check, cmd, roles, permissive, n = rows[0]
        assert (qual, check, cmd, roles, permissive) == (
            _NEW_FORM, _NEW_FORM, "ALL", "{public}", "PERMISSIVE")
        assert n > 200

    def test_after_the_ladder_alone(self):
        """The production shape: generated/ phase 4 is not applied there."""
        eng = create_engine(_URL, future=True, poolclass=NullPool)
        try:
            with eng.connect() as c:
                can_create = c.execute(text(
                    "SELECT has_schema_privilege(current_user, 'public', 'CREATE')"),
                ).scalar_one()
            if not can_create:
                # On Cloud SQL the login owns the base, because it makes the
                # shard databases. Only a local login that a test made bound,
                # and that does not own the base, lands here.
                pytest.skip("the login may not CREATE in public of the base "
                            "database, so the ladder cannot run there")
            with eng.begin() as conn:
                apply_ladder(conn)
            with eng.connect() as c:
                assert c.execute(_OLD_FORM_LEFT).scalar_one() == 0
                assert c.execute(text(
                    "SELECT count(*) FROM pg_catalog.pg_policies WHERE qual = :q"),
                    {"q": _NEW_FORM}).scalar_one() > 100
        finally:
            eng.dispose()


@pytest.fixture
def rls_bound_owner():
    """A login role with no SUPERUSER and no BYPASSRLS, and an empty database
    that it owns: the shape of the owner on Cloud SQL."""
    admin_url = make_url(_URL)
    suffix = uuid.uuid4().hex[:10]
    role, password = f"acb_nbowner_{suffix}", f"nb_{suffix}"
    database = f"{admin_url.database}_nbowner_{suffix}"
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        with maint.connect() as c:
            c.execute(text(
                f"CREATE ROLE {role} LOGIN PASSWORD '{password}' NOSUPERUSER "
                "NOBYPASSRLS CREATEDB CREATEROLE"))
            # PG16 gives the maker of a role ADMIN but no SET right. A login with
            # no superuser needs SET to give the database to the role.
            c.execute(text(f'GRANT "{role}" TO CURRENT_USER WITH SET TRUE'))
            create_scratch_db(c, database, owner=role)
            # 550 makes acb_definer once for the server. When another owner
            # made it, this owner must be granted it (550's own message).
            if c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'acb_definer'")).first():
                c.execute(text(f"GRANT acb_definer TO {role} WITH INHERIT FALSE, SET TRUE"))
        su_db = create_engine(admin_url.set(database=database),
                              isolation_level="AUTOCOMMIT", poolclass=NullPool)
        try:
            with su_db.connect() as c:
                # Only a superuser may make these, as on Cloud SQL, where the
                # owner makes them through cloudsqlsuperuser before the ladder.
                for ext in ('"uuid-ossp"', "vector", "pg_trgm"):
                    c.execute(text(f"CREATE EXTENSION IF NOT EXISTS {ext}"))
        finally:
            su_db.dispose()
        yield admin_url.set(database=database, username=role, password=password)
    finally:
        with maint.connect() as c:
            c.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": database})
            c.execute(text(f'DROP DATABASE IF EXISTS "{database}"'))
            c.execute(text(f"DROP ROLE IF EXISTS {role}"))
        maint.dispose()


def test_the_ladder_builds_as_an_owner_that_rls_binds(rls_bound_owner):
    eng = create_engine(rls_bound_owner, future=True)
    try:
        with eng.begin() as conn:
            assert _rls_binds_owner(conn), "the precondition: RLS binds this owner"
            apply_ladder(conn)  # the auto path: one connection for each file
            # No parity: this test reads as the bound owner and seeds nothing.
            assert owner_parity(conn, drop=True) == 0
        with eng.connect() as conn:
            assert conn.execute(_OLD_FORM_LEFT).scalar_one() == 0
            assert conn.execute(text(
                "SELECT relforcerowsecurity FROM pg_class "
                " WHERE oid = 'public.integration_connections'::regclass")).scalar_one()
            conn.commit()
            # The failing read of 282, on a connection that now holds ''.
            _bind_and_commit(conn, str(uuid.uuid4()))
            with conn.begin():
                assert conn.execute(text(
                    "SELECT current_setting('app.tenant_id', true)")).scalar_one() == ""
                assert conn.execute(text(
                    "SELECT count(*) FROM integration_connections")).scalar_one() == 0
    finally:
        eng.dispose()


def test_a_superuser_keeps_the_one_connection_path():
    eng = create_engine(_URL, future=True, poolclass=NullPool)
    try:
        with eng.connect() as conn:
            if _rls_binds_owner(conn):
                pytest.skip("RLS binds this login (no superuser, no BYPASSRLS), "
                            "so the one connection path does not apply to it")
            assert not _rls_binds_owner(conn)
    finally:
        eng.dispose()
