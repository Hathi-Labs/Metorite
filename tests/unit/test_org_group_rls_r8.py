"""R8: ``org_group`` holds the groups of one company under row level security.

Task 6061, slice 6061b. Migration ``734_org_group_force_rls.sql`` gives the
table the tenant policy in the NULLIF form of 608, and ENABLE and FORCE row
level security. ``generated/04_policies.sql`` carries the same policy.

What this proves on a real Postgres, as the NON-privileged role of the phase-4
rehearsal (NOSUPERUSER, NOBYPASSRLS). Org A and org B each hold a group with
the same slug, and org B holds one more:

1. the catalog: the table has ENABLE and FORCE, and one policy with NULLIF in
   USING and in WITH CHECK;
2. a session bound to org A sees only the groups of org A;
3. a session with no tenant bound sees no group. A connection that bound a
   tenant once and committed reads ``''``, and it sees no group either, with
   no error;
4. a session bound to org A cannot write a group of org B. An INSERT that
   names org B and an UPDATE that moves a group to org B fail WITH CHECK. An
   UPDATE or a DELETE of a group of org B by its id changes no row;
5. ``_MY_GROUPS_SQL`` holds the group to the org of the member, also on a
   role that bypasses row level security.

Each fixed name carries a uuid, so a rerun in the same database finds no old
row. Mutations, each red here: take the ENABLE, the FORCE or the policy out of
734 and out of ``generated/04`` (cases 1 to 4); take
``AND g.organization_id = au.organization_id`` out of ``_MY_GROUPS_SQL`` (case
5).

── The readers and writers of ``org_group``, and their binding (6061b) ────

Each one below runs under 6061a's code, with ``IDENTITY_CUTOVER`` on:

* ``routes/admin/groups.py``: each read, the INSERT, the UPDATE and the
  DELETE run in ``_tenant_session()``, bound to the org of the admin.
* ``routes/admin/integration_access.py`` ``_KNOWN_GROUPS_SQL``: in
  ``write_rule``, which runs in ``_tenant_session()`` or in
  ``tenant_session(org)`` of ``integrations_connectors._approve_in``.
* ``routes/projects/core.py`` ``org_groups``: from ``tree.py`` and
  ``reports.py`` in ``_tenant_session()``, and from ``team_scope`` after a
  read of the groups of the member on the same session.
* ``routes/projects/imports.py`` and ``import_writer.py``
  ``GROUP_EXISTS_SQL``: in ``_tenant_session()``, or in
  ``_tenant_session(organization_id)`` of the run row.
* ``routes/projects/report_scope.py``: from ``reports.py`` and
  ``analytics.py``, in ``_tenant_session()``.
* ``routes/rooms.py``, the directory and the room: in
  ``acb_graph.tenant_session(org)``, which refuses no org.
* ``routes/people/chart.py``, ``team_channels/group_read.py`` and
  ``team_channels/policy.py``: the statement compares with the bound setting,
  so an unbound session read no row before 734 too.
* ``package_host/store.py``: it reads the bound setting, and refuses with
  ``TenantUnbound`` when none is bound.
* Each statement that joins ``org_group_member`` or ``app_user`` with an
  INNER JOIN (``_MY_GROUPS_SQL`` and its users, ``acb_auth.access``,
  ``rooms.py``, ``kb_access/filing.py``, ``admin/groups.active_memberships``).
  Both tables have FORCE row level security since phase 4, so an unbound read
  of the join found no row before 734 too.
* Migration 141 seeds groups. It runs before 734 in a new database.
* ``tests/live/live_ws29e.py`` and ``live_ws28ml.py`` write the table with the
  DSN of the operator. They are not code of a service.

No sweep, job, script or login path reads ``org_group`` alone with no tenant.
"""

from __future__ import annotations

import uuid

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    _URL,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_BIND = "SELECT set_config('app.tenant_id', :o, true)"


@pytest.fixture
def groups(promoted):  # noqa: F811 (a fixture)
    """Org A holds ``<tag>-team``. Org B holds ``<tag>-team`` and
    ``<tag>-only-b``. Each name carries a new uuid."""
    tag = f"t6061b-{uuid.uuid4().hex[:10]}"
    ids: dict[str, str] = {}
    for key, org, slug in (
        ("a", promoted.org_a, f"{tag}-team"),
        ("b", promoted.org_b, f"{tag}-team"),
        ("b_only", promoted.org_b, f"{tag}-only-b"),
    ):
        with promoted.admin_engine.begin() as c:
            c.execute(text(_BIND), {"o": org})
            ids[key] = str(c.execute(text(
                "INSERT INTO org_group (organization_id, slug, display_name) "
                "VALUES (CAST(:o AS uuid), :s, :s) RETURNING id"),
                {"o": org, "s": slug}).scalar_one())
    try:
        yield {"tag": tag, "ids": ids, "a": promoted.org_a, "b": promoted.org_b}
    finally:
        for org in (promoted.org_a, promoted.org_b):
            with promoted.admin_engine.begin() as c:
                c.execute(text(_BIND), {"o": org})
                c.execute(text("DELETE FROM org_group WHERE slug LIKE :t"),
                          {"t": f"{tag}-%"})


def _slugs(conn, tag: str) -> list[tuple[str, str]]:
    return [(str(r.organization_id), str(r.slug)) for r in conn.execute(text(
        "SELECT organization_id, slug FROM org_group WHERE slug LIKE :t "
        "ORDER BY organization_id, slug"), {"t": f"{tag}-%"})]


def _sqlstate(exc: DBAPIError) -> str | None:
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


def test_this_suite_is_on_the_must_run_list() -> None:
    assert "tests/unit/test_org_group_rls_r8.py" in r8_lists.must_run()


# ── 1. The catalog ──────────────────────────────────────────────────────────


def test_1_the_table_has_force_and_one_nullif_policy(promoted, app_engine) -> None:  # noqa: F811
    with app_engine.connect() as c:
        assert c.execute(text(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).scalar_one() is False
        enabled, forced = c.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'org_group'::regclass")).one()
        policies = c.execute(text(
            "SELECT policyname, cmd, qual, with_check FROM pg_policies "
            "WHERE schemaname = 'public' AND tablename = 'org_group' "
            "AND policyname <> 'r8_owner_parity'")).all()
    assert (enabled, forced) == (True, True)
    assert [(p.policyname, p.cmd) for p in policies] == [("org_group_tenant_isolation", "ALL")]
    for clause in (policies[0].qual, policies[0].with_check):
        assert "NULLIF" in clause and "app.tenant_id" in clause


def test_1_the_plain_ladder_alone_puts_org_group_under_force_rls() -> None:
    """Migration 734 does the work, with no help from ``generated/04``.

    ``promoted`` is a clone that also applies the generated phases, so it would
    pass with a 734 that did nothing. This test replays the numbered
    migrations only, into its own scratch database, and reads the catalog."""
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from tests.unit._tenant_ladder import apply_ladder, mark_scratch, owner_parity

    admin_url = make_url(_URL)
    name = f"{admin_url.database}_og734_{uuid.uuid4().hex[:8]}"
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
        mark_scratch(c, name)
    eng = create_engine(admin_url.set(database=name), future=True)
    try:
        with eng.begin() as conn:
            apply_ladder(conn)
            owner_parity(conn)
        with eng.connect() as c:
            enabled, forced = c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE oid = 'org_group'::regclass")).one()
            names = [r[0] for r in c.execute(text(
                "SELECT policyname FROM pg_policies "
                "WHERE schemaname = 'public' AND tablename = 'org_group' "
                "AND policyname <> 'r8_owner_parity'"))]
    finally:
        eng.dispose()
        with maint.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        maint.dispose()
    assert enabled is True, "relrowsecurity is off on the plain ladder"
    assert forced is True, "relforcerowsecurity is off on the plain ladder"
    assert names == ["org_group_tenant_isolation"]


# ── 2. A bound session ──────────────────────────────────────────────────────


@pytest.mark.parametrize("side", ["a", "b"])
def test_2_a_bound_session_sees_only_its_own_groups(groups, app_engine, side) -> None:  # noqa: F811
    tag, org = groups["tag"], groups[side]
    want = {
        "a": [(groups["a"], f"{tag}-team")],
        "b": sorted([(groups["b"], f"{tag}-only-b"), (groups["b"], f"{tag}-team")]),
    }[side]
    with app_engine.begin() as c:
        c.execute(text(_BIND), {"o": org})
        assert _slugs(c, tag) == want


# ── 3. No tenant bound ──────────────────────────────────────────────────────


def test_3_an_unbound_session_sees_no_group(groups, app_engine) -> None:  # noqa: F811
    with app_engine.connect() as c:
        assert _slugs(c, groups["tag"]) == []


def test_3_an_empty_setting_sees_no_group_and_raises_nothing(groups, app_engine) -> None:  # noqa: F811
    """After a bind and a commit, the connection reads ``''``. The NULLIF
    form reads it as no tenant. The old form raised 22P02 here."""
    with app_engine.connect() as c:
        with c.begin():
            c.execute(text(_BIND), {"o": groups["a"]})
            assert len(_slugs(c, groups["tag"])) == 1
        assert c.execute(text(
            "SELECT current_setting('app.tenant_id', true)")).scalar_one() == ""
        assert _slugs(c, groups["tag"]) == []


def test_3_the_superuser_still_sees_both_orgs(groups, promoted) -> None:  # noqa: F811
    """Non-vacuity: the rows are there. A role that bypasses row level
    security sees all three, so each empty answer above is the policy."""
    with promoted.admin_engine.connect() as c:
        free = c.execute(text(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).scalar_one()
        if not free:
            pytest.skip("the admin login is bound by row level security (Cloud SQL)")
        assert len(_slugs(c, groups["tag"])) == 3


# ── 4. No write into another org ────────────────────────────────────────────


def test_4_an_insert_that_names_another_org_fails_with_check(groups, app_engine) -> None:  # noqa: F811
    with app_engine.connect() as c, pytest.raises(DBAPIError) as caught, c.begin():
        c.execute(text(_BIND), {"o": groups["a"]})
        c.execute(text(
            "INSERT INTO org_group (organization_id, slug, display_name) "
            "VALUES (CAST(:o AS uuid), :s, :s)"),
            {"o": groups["b"], "s": f"{groups['tag']}-planted"})
    assert _sqlstate(caught.value) == "42501"


def test_4_an_update_that_moves_a_group_to_another_org_fails_with_check(
    groups, app_engine,  # noqa: F811
) -> None:
    with app_engine.connect() as c, pytest.raises(DBAPIError) as caught, c.begin():
        c.execute(text(_BIND), {"o": groups["a"]})
        c.execute(text(
            "UPDATE org_group SET organization_id = CAST(:b AS uuid) "
            "WHERE id = CAST(:g AS uuid)"),
            {"b": groups["b"], "g": groups["ids"]["a"]})
    assert _sqlstate(caught.value) == "42501"


@pytest.mark.parametrize("statement", [
    "UPDATE org_group SET display_name = 'taken' WHERE id = CAST(:g AS uuid)",
    "DELETE FROM org_group WHERE id = CAST(:g AS uuid)",
])
def test_4_a_write_of_a_group_of_another_org_changes_no_row(
    groups, app_engine, promoted, statement: str,  # noqa: F811
) -> None:
    """The id of org B's group, from a session bound to org A."""
    target = groups["ids"]["b"]
    with app_engine.begin() as c:
        c.execute(text(_BIND), {"o": groups["a"]})
        assert c.execute(text(statement), {"g": target}).rowcount == 0
    with promoted.admin_engine.begin() as c:
        c.execute(text(_BIND), {"o": groups["b"]})
        row = c.execute(text(
            "SELECT display_name FROM org_group WHERE id = CAST(:g AS uuid)"),
            {"g": target}).one()
    assert row.display_name == f"{groups['tag']}-team"


def test_4_the_same_write_in_its_own_org_changes_the_row(groups, app_engine) -> None:  # noqa: F811
    """Non-vacuity: the statement of the case above works on a group of the
    bound org."""
    with app_engine.begin() as c:
        c.execute(text(_BIND), {"o": groups["b"]})
        assert c.execute(text(
            "UPDATE org_group SET display_name = display_name "
            "WHERE id = CAST(:g AS uuid)"), {"g": groups["ids"]["b"]}).rowcount == 1


# ── 5. _MY_GROUPS_SQL on a role that bypasses row level security ────────────


def test_5_my_groups_names_only_the_groups_of_the_members_org(groups, promoted) -> None:  # noqa: F811
    """A member of org A, in the group of org A, and by a planted row in a
    group of org B. The superuser reads with no policy, so only the last line
    of the statement keeps org B's group out."""
    from gateway.routes.projects.core import _MY_GROUPS_SQL

    email = f"{groups['tag']}-member@t6061b.test"
    with promoted.admin_engine.connect() as c:
        if not c.execute(text(
                "SELECT rolsuper OR rolbypassrls FROM pg_roles "
                "WHERE rolname = current_user")).scalar_one():
            pytest.skip("the admin login is bound by row level security (Cloud SQL)")
    with promoted.admin_engine.begin() as c:
        uid = c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'executive', 'active', CAST(:o AS uuid)) RETURNING id"),
            {"e": email, "o": groups["a"]}).scalar_one()
        for gid in (groups["ids"]["a"], groups["ids"]["b_only"]):
            c.execute(text(
                "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                "VALUES (CAST(:g AS uuid), :u, CAST(:o AS uuid))"),
                {"g": gid, "u": uid, "o": groups["a"]})
    try:
        with promoted.admin_engine.connect() as c:
            got = sorted(r.subject for r in c.execute(text(_MY_GROUPS_SQL), {"email": email}))
            planted = c.execute(text(
                "SELECT count(*) FROM org_group_member WHERE user_id = :u"),
                {"u": uid}).scalar_one()
        assert planted == 2, "the planted row is not there, so the case proves nothing"
        assert got == [f"group:{groups['tag']}-team"]
    finally:
        with promoted.admin_engine.begin() as c:
            c.execute(text("DELETE FROM app_user WHERE id = :u"), {"u": uid})
