"""AROH-1i (task 5058): owner parity for an R8 login that RLS binds (Cloud SQL).

`_tenant_ladder.owner_parity` gives the LOGIN of an R8 scratch database the
RLS view of a superuser, with one permissive policy per RLS table TO that login
and to no other role. These fences prove it on the shape of Cloud SQL:

1. Without parity, the bound owner's unbound seed is refused, and its unbound
   read sees no row. (The test reproduces Cloud SQL, or it fails.)
2. With parity, the same seed works, and the read sees both tenants.
3. ``drop=True`` removes every parity policy, and 1 holds again.
4. The policy is TO the login only: no other bound role inherits the login,
   FORCE stays, the product policies do not change, and a suite app role is
   still bound to its own tenant.
5. For a superuser login it makes nothing (CI's catalog does not change).
6. It refuses a database that is not an R8 scratch database.

On a superuser server (CI) the module emulates Cloud SQL: a NOSUPERUSER
NOBYPASSRLS role owns every table of a scratch copy, as
``test_definer_lookups_r8._emulate_cloud_sql_owner`` does. The role names here
are private to this module, because a role is cluster-wide and another suite
may drop its own role while this one runs. On a server whose login is already
bound (Cloud SQL itself), the login is the owner, and no emulation is needed.

Decision: Vijay, answer f85b6b99 on task 5058 (plan v2).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.pool import NullPool

from tests.unit._tenant_ladder import (
    HARNESS_POLICY,
    NotScratch,
    _rls_binds_owner,
    mark_scratch,
    owner_parity,
    product_policies,
)
from tests.unit.r8_roles import alter_role
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, _URL, _clone_promoted_database

pytestmark = _DB_GATE

#: Suite-private role names. A role is cluster-wide, and each xdist worker has
#: its own ladder database. So the names hold the name of that database, or one
#: worker drops the role that another one still uses (task 7277).
_WORKER = re.sub(r"\W", "_", (make_url(_URL).database or "") if _URL else "").lower()
_OWNER = f"acb_owner_parity_{_WORKER}"
_OWNER_PW = "parity_owner_scratch_pw"
_APP = f"acb_app_parity_{_WORKER}"
_APP_PW = "parity_app_scratch_pw"

_DOMAIN = "@parity.test"


def _engine(url: Any) -> Any:
    return create_engine(url, future=True, poolclass=NullPool)


def _own_every_relation(admin: Any, database: str, owner: str) -> None:
    """Give the database, the schema and every relation of ``public`` to
    ``owner``: the Cloud SQL shape, where the login that owns the tables has no
    bypass. Functions keep their owners, so no SECURITY DEFINER changes."""
    with admin.begin() as c:
        c.execute(text(f'ALTER DATABASE "{database}" OWNER TO {owner}'))
        c.execute(text(f"ALTER SCHEMA public OWNER TO {owner}"))
        c.execute(text(f"""
            DO $$ DECLARE r record; BEGIN
              FOR r IN SELECT c.oid::regclass AS n, c.relkind FROM pg_class c
                        WHERE c.relnamespace = 'public'::regnamespace
                          AND c.relkind IN ('r', 'p', 'v', 'm', 'S')
                          AND NOT (c.relkind = 'S' AND EXISTS (
                                SELECT 1 FROM pg_depend d WHERE d.objid = c.oid
                                   AND d.deptype IN ('a', 'i')))
              LOOP
                EXECUTE format('ALTER %s %s OWNER TO {owner}',
                  CASE r.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW'
                       WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END, r.n);
              END LOOP;
            END $$;"""))


def _make_role(c: Any, role: str, pw: str, *, extra: str = "") -> None:
    c.execute(text(
        f"DO $$ BEGIN CREATE ROLE {role} LOGIN; "
        f"EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$;"))
    alter_role(c, f"ALTER ROLE {role} WITH LOGIN PASSWORD '{pw}' "
                  f"NOSUPERUSER NOBYPASSRLS NOCREATEDB {extra}".strip())


def _seed(conn: Any, org: str, email: str) -> None:
    conn.execute(text(
        "INSERT INTO app_user (email, display_name, role, status, organization_id) "
        "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid))"), {"e": email, "o": org})


def _bound_count(conn: Any) -> int:
    return conn.execute(text(
        "SELECT count(*) FROM app_user WHERE email LIKE :d"), {"d": "%" + _DOMAIN}).scalar_one()


def _parity_count(conn: Any) -> int:
    return conn.execute(text(
        "SELECT count(*) FROM pg_catalog.pg_policy WHERE polname = :n"),
        {"n": HARNESS_POLICY}).scalar_one()


@pytest.fixture(scope="module")
def bound() -> Iterator[SimpleNamespace]:
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_parity"
    _clone_promoted_database(admin_url, dedicated)
    url = admin_url.set(database=dedicated)
    admin = _engine(url)
    owner = None
    with admin.connect() as c:
        is_free = not _rls_binds_owner(c)
    try:
        with admin.begin() as c:
            _make_role(c, _APP, _APP_PW)
            c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP}'))
            c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP}"))
            c.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {_APP}"))
            c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP}"))
            if is_free:
                _make_role(c, _OWNER, _OWNER_PW)
        if is_free:
            _own_every_relation(admin, dedicated, _OWNER)
            owner_url = url.set(username=_OWNER, password=_OWNER_PW)
        else:
            owner_url = url  # Cloud SQL itself: the login is the bound owner.
        owner = _engine(owner_url)

        org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
        with owner.begin() as c:
            owner_parity(c, drop=True)  # start bound, even on a template with parity
            for org, slug in ((org_a, "parity-a"), (org_b, "parity-b")):
                c.execute(text("INSERT INTO organization (id, slug, display_name) "
                               "VALUES (:i, :s, :s)"), {"i": org, "s": slug})
        for org, who in ((org_a, "a"), (org_b, "b")):
            with owner.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
                _seed(c, org, f"seed-{who}{_DOMAIN}")
        with owner.connect() as c:
            forced = set(c.execute(text(
                "SELECT c.oid::regclass::text FROM pg_class c "
                "WHERE c.relforcerowsecurity")).scalars().all())
            product = c.execute(text(
                "SELECT count(*) FROM pg_policy WHERE polname <> :n"),
                {"n": HARNESS_POLICY}).scalar_one()
            login = c.execute(text("SELECT session_user")).scalar_one()
        yield SimpleNamespace(
            admin=admin, owner=owner, url=url, dedicated=dedicated, base=admin_url.database,
            org_a=org_a, org_b=org_b, forced=forced, product=product, login=login,
            is_free=is_free)
    finally:
        if owner is not None:
            owner.dispose()  # before the DROP DATABASE, even after a failure
        admin.dispose()
        maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with maint.connect() as c:
            c.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": dedicated})
            c.execute(text(f'DROP DATABASE IF EXISTS "{dedicated}"'))
            for role in (_OWNER, _APP):
                c.execute(text(f"DROP ROLE IF EXISTS {role}"))
        maint.dispose()


def _set_parity(b: SimpleNamespace, on: bool) -> int:
    with b.owner.begin() as c:
        return owner_parity(c, drop=not on)


# ── 1, 2, 3: red without it, green with it, and drop restores red ────────────


def test_without_parity_the_bound_owner_is_refused_and_sees_no_row(bound) -> None:
    _set_parity(bound, on=False)
    with bound.owner.connect() as c:
        assert _rls_binds_owner(c), "the owner must be bound, as on Cloud SQL"
        assert _bound_count(c) == 0
    with pytest.raises(ProgrammingError) as err, bound.owner.begin() as c:
        _seed(c, bound.org_a, f"unbound-1{_DOMAIN}")
    assert getattr(err.value.orig, "sqlstate", None) == "42501"


def test_with_parity_the_owner_seeds_and_reads_both_tenants(bound) -> None:
    made = _set_parity(bound, on=True)
    try:
        assert made > 0
        with bound.owner.begin() as c:
            _seed(c, bound.org_a, f"unbound-2{_DOMAIN}")
        with bound.owner.connect() as c:
            orgs = set(c.execute(text(
                "SELECT organization_id::text FROM app_user WHERE email LIKE :d"),
                {"d": "%" + _DOMAIN}).scalars().all())
        assert orgs == {bound.org_a, bound.org_b}
    finally:
        _set_parity(bound, on=False)


def test_drop_removes_every_parity_policy_and_the_refusal_returns(bound) -> None:
    _set_parity(bound, on=True)
    dropped = _set_parity(bound, on=False)
    with bound.owner.connect() as c:
        assert dropped > 0
        assert _parity_count(c) == 0
        assert _bound_count(c) == 0
    with pytest.raises(ProgrammingError), bound.owner.begin() as c:
        _seed(c, bound.org_b, f"unbound-3{_DOMAIN}")


# ── 4: the policy is TO the login only, and an app role stays bound ──────────


def test_the_policy_is_scoped_to_the_login_and_the_app_role_stays_bound(bound) -> None:
    _set_parity(bound, on=True)
    try:
        with bound.owner.connect() as c:
            roles = c.execute(text(
                "SELECT DISTINCT array_to_string(ARRAY(SELECT pg_get_userbyid(r) "
                "FROM unnest(polroles) r), ',') FROM pg_policy WHERE polname = :n"),
                {"n": HARNESS_POLICY}).scalars().all()
            inheritors = c.execute(text(
                "SELECT r.rolname FROM pg_roles r "
                "WHERE r.rolname <> :l AND NOT (r.rolsuper OR r.rolbypassrls) "
                "  AND pg_has_role(r.oid, :l, 'USAGE') ORDER BY 1"),
                {"l": bound.login}).scalars().all()
            forced = set(c.execute(text(
                "SELECT c.oid::regclass::text FROM pg_class c "
                "WHERE c.relforcerowsecurity")).scalars().all())
            product = c.execute(text(
                "SELECT count(*) FROM pg_policy WHERE polname <> :n"),
                {"n": HARNESS_POLICY}).scalar_one()
            app_member = c.execute(text(
                "SELECT pg_has_role(:a, :l, 'MEMBER')"),
                {"a": _APP, "l": bound.login}).scalar_one()
        assert roles == [bound.login], "each parity policy names the login and no other role"
        assert inheritors == [], f"a bound role inherits the login's view: {inheritors}"
        assert forced == bound.forced
        assert product == bound.product
        assert app_member is False

        app = _engine(bound.url.set(username=_APP, password=_APP_PW))
        try:
            with app.connect() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, false)"),
                          {"o": bound.org_a})
                seen = set(c.execute(text(
                    "SELECT organization_id::text FROM app_user WHERE email LIKE :d"),
                    {"d": "%" + _DOMAIN}).scalars().all())
            assert seen == {bound.org_a}
            with pytest.raises(ProgrammingError) as err, app.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                          {"o": bound.org_a})
                _seed(c, bound.org_b, f"cross{_DOMAIN}")
            assert getattr(err.value.orig, "sqlstate", None) == "42501"
        finally:
            app.dispose()
    finally:
        _set_parity(bound, on=False)


def test_product_policies_leaves_out_the_harness_policy(bound) -> None:
    with bound.owner.connect() as c:
        before = product_policies(c, "app_user")
    _set_parity(bound, on=True)
    try:
        with bound.owner.connect() as c:
            after = product_policies(c, "app_user")
            every = c.execute(text(
                "SELECT policyname FROM pg_policies WHERE tablename = 'app_user'")).scalars().all()
        assert before and after == before
        assert HARNESS_POLICY in every
    finally:
        _set_parity(bound, on=False)


# ── 5: no-op for a superuser ─────────────────────────────────────────────────


def test_parity_makes_nothing_for_a_superuser_login(bound) -> None:
    if not bound.is_free:
        pytest.skip("the login of this server is bound, so tests 1 to 4 ran on it")
    with bound.admin.begin() as c:
        before = _parity_count(c)
        assert owner_parity(c) == 0
        assert owner_parity(c, drop=True) == 0
        assert _parity_count(c) == before


# ── 6: the scratch guard ─────────────────────────────────────────────────────


def test_the_guard_refuses_a_database_that_is_not_scratch(bound) -> None:
    with bound.owner.begin() as c, pytest.raises(NotScratch, match="ladder base"):
        owner_parity(c, base=bound.dedicated)
    with bound.owner.begin() as c, pytest.raises(NotScratch, match="does not start"):
        owner_parity(c, base="acb_not_this_ladder")
    with bound.owner.begin() as c, pytest.raises(NotScratch, match="unset"):
        owner_parity(c, base="")
    with bound.admin.begin() as c:
        c.execute(text(f'COMMENT ON DATABASE "{bound.dedicated}" IS NULL'))
    try:
        with bound.owner.begin() as c, pytest.raises(NotScratch, match="comment"):
            owner_parity(c, base=bound.base)
        with bound.owner.connect() as c:
            assert _parity_count(c) == 0
    finally:
        with bound.admin.begin() as c:
            mark_scratch(c, bound.dedicated)
