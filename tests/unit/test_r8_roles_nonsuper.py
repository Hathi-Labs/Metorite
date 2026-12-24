"""AROH-1g (task 4822): the R8 role setup works for a non-superuser owner.

PG16 refuses ``ALTER ROLE ... NOSUPERUSER``, ``... NOBYPASSRLS`` and the
REPLICATION words from a session that is not a superuser. Cloud SQL's
``postgres`` is such a session. This suite connects as a NOSUPERUSER
NOBYPASSRLS CREATEDB CREATEROLE login role and proves two things. The shared
helper ``alter_role`` sets up the app role there, and the app role reads
rolsuper=false and rolbypassrls=false. The old statement fails as that role.
It needs a real Postgres: R8, set ``TENANT_LADDER_DATABASE_URL``.
"""
from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from tests.unit.r8_roles import alter_role, session_is_superuser

_URL = os.environ.get("TENANT_LADDER_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason="TENANT_LADDER_DATABASE_URL unset - R8 requires a real Postgres",
)

_OLD = (
    "ALTER ROLE {role} WITH LOGIN PASSWORD 'pw1g' "
    "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT"
)


@pytest.fixture()
def owner_engine():
    """A NOSUPERUSER NOBYPASSRLS CREATEDB CREATEROLE login role, and its engine."""
    tag = uuid.uuid4().hex[:8]
    owner, app = f"r8roles_owner_{tag}", f"r8roles_app_{tag}"
    admin_url = make_url(_URL)
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(
            f"CREATE ROLE {owner} LOGIN PASSWORD 'pw1g' NOSUPERUSER NOBYPASSRLS "
            f"CREATEDB CREATEROLE"))
    eng = create_engine(
        admin_url.set(username=owner, password="pw1g"),
        isolation_level="AUTOCOMMIT")
    try:
        yield eng, app
    finally:
        eng.dispose()
        # The owner made the app role, so the owner drops it first.
        with create_engine(
                admin_url.set(username=owner, password="pw1g"),
                isolation_level="AUTOCOMMIT").connect() as oc:
            oc.execute(text(f"DROP ROLE IF EXISTS {app}"))
        with admin.connect() as c:
            c.execute(text(f"DROP ROLE IF EXISTS {owner}"))
        admin.dispose()


def test_the_helper_sets_up_the_app_role_as_a_non_superuser(owner_engine):
    eng, app = owner_engine
    with eng.connect() as c:
        assert session_is_superuser(c) is False
        c.execute(text(f"CREATE ROLE {app} LOGIN"))
        alter_role(c, _OLD.format(role=app))
        row = c.execute(text(
            "SELECT rolsuper, rolbypassrls, rolcanlogin FROM pg_roles "
            "WHERE rolname = :r"), {"r": app}).one()
    assert (row.rolsuper, row.rolbypassrls, row.rolcanlogin) == (False, False, True)


def test_the_old_statement_fails_as_a_non_superuser(owner_engine):
    eng, app = owner_engine
    with eng.connect() as c:
        c.execute(text(f"CREATE ROLE {app} LOGIN"))
        with pytest.raises(DBAPIError) as err:
            c.execute(text(_OLD.format(role=app)))
    assert "SUPERUSER" in str(err.value).upper()
