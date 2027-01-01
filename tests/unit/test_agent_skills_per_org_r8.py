"""R8 — the skill toggles of one agent are per organization (H2, task 566).

``gateway.routes.agent_skills`` opened its session with ``get_db()``: no tenant
bound. ``agent_skill_setting`` is a tenant table (FORCE row-level security after
the generated phase 4). An unbound session reads no row, and its insert is
refused by the policy, so no toggle could be saved. The route
now opens ``tenant_session()``, the tenant that ``get_current_user`` bound.

This suite runs the REAL route functions as the NON-privileged role of the
phase-4 rehearsal (``acb_app_h3rls``: no superuser, no BYPASSRLS), on a catalog
with two organizations. A hermetic fake would agree with any SQL it is handed.

Mutations this suite catches (R7):

* ``_tenant_session`` back to the unbound ``get_db()``: Postgres refuses every
  insert (the row-level security policy), so all five tests fail;
* an explicit ``db.commit()`` back in ``set_agent_skills``: the answer is read
  after the commit has dropped the bind, so the read raises (an empty string is
  not a uuid) and the first test fails.

Task 3861 (H-201f, migration 934): the key starts with the organization, so two
organizations hold one family of one agent. One release carries the key, because
the one writer names no conflict target. ``test_the_sql_of_the_old_gateway_*``
runs the statements of the gateway before it on the new key. The second half
runs each reader and the writer under the OWNER role. It bypasses RLS, so only
the statement keeps the other organization out.

More mutations this suite catches (R7):

* remove migration 934, or give it the old key columns: the same-family tests;
* drop the organization filter of a SELECT or of the DELETE: the owner-role
  tests;
* make the filter of the orchestrator strict: the unbound read loses the
  switches, and a disabled family comes back.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_skills_per_org_r8.py -v -rs
"""
from __future__ import annotations

import contextlib
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import TenantUnbound, bind_tenant, clear_tenant, release_tenant
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

# The two-org phase-4 fixture and its DB gate. Used by name for injection.
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.r8_roles import member_in_tx
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

psycopg = pytest.importorskip("psycopg")

ADMIN = SimpleNamespace(email="admin@h2-skills.test")


def _agent() -> str:
    return f"h2-agent-{uuid.uuid4().hex[:8]}"


@pytest.fixture
def db(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The promoted catalog, with this module's rows removed after."""
    from gateway.routes import agent_skills

    made: list[str] = []
    promoted.made = made
    # The registry and the audit writer are other seams with their own fences.
    monkeypatch.setattr(agent_skills, "_known_agent_names", lambda: None)
    monkeypatch.setattr(agent_skills, "_record_change", lambda *a, **k: None)
    yield promoted
    with promoted.admin_engine.begin() as c:
        for name in made:
            c.execute(text("DELETE FROM agent_skill_setting WHERE agent_name = :n"),
                      {"n": name})


@contextlib.contextmanager
def _tenant(org: str | None):
    token = bind_tenant(org) if org else clear_tenant()
    try:
        yield
    finally:
        release_tenant(token)


def _app_dsn(ns) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _owner_dsn(ns) -> str:
    """The SUPERUSER. It bypasses RLS, so only the statement filters."""
    return ns.admin_engine.url.render_as_string(hide_password=False)


_BOTH_ROLES = pytest.mark.parametrize("dsn", [_app_dsn, _owner_dsn],
                                      ids=["app role", "owner role"])


@pytest.fixture
def graph_as_owner(db, monkeypatch):
    """``acb_graph`` sessions open as the SUPERUSER."""
    import acb_graph.db as graph_db

    eng = create_engine(db.admin_engine.url, poolclass=NullPool, future=True)
    factory = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
    yield db
    eng.dispose()


async def _put(org: str | None, name: str, settings: list[dict]) -> dict:
    from gateway.routes.agent_skills import (
        SkillSettingEntry,
        SkillSettingsRequest,
        set_agent_skills,
    )

    req = SkillSettingsRequest(settings=[SkillSettingEntry(**s) for s in settings])
    with _tenant(org):
        return await set_agent_skills(name, req, admin=ADMIN)


async def _get(org: str | None, name: str) -> dict:
    from gateway.routes.agent_skills import get_agent_skills

    with _tenant(org):
        return await get_agent_skills(name, user=ADMIN)


def _rows(ns, name: str) -> list[tuple[str, str, bool]]:
    """Every row for *name*, as the owner sees it: ``(org, family, enabled)``."""
    with ns.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT coalesce(organization_id::text, 'NONE'), family, enabled "
            "FROM agent_skill_setting WHERE agent_name = :n ORDER BY 1, 2"),
            {"n": name})]


# ── The route, bound to the tenant ──────────────────────────────────────────


async def test_a_toggle_lands_in_the_admins_org_and_reads_back_there(db) -> None:
    """The answer of the PUT is read inside the bound block, so it carries the
    row. The row is stamped org A, and org B reads none of it."""
    name = _agent()
    db.made.append(name)
    async with tenant_engine_scope(_app_dsn(db)):
        put = await _put(db.org_a, name, [{"family": "memory", "enabled": False,
                                           "reason": "context budget"}])
        a = await _get(db.org_a, name)
        b = await _get(db.org_b, name)
    assert put["disabled_families"] == ["memory"], "the PUT read its answer unbound"
    assert a["disabled_families"] == ["memory"]
    assert [s["reason"] for s in a["settings"]] == ["context budget"]
    assert b["settings"] == [] and b["disabled_families"] == []
    assert _rows(db, name) == [(db.org_a, "memory", False)]


async def test_a_replace_in_one_org_deletes_nothing_of_another(db) -> None:
    """``PUT`` replaces the agent's rows wholesale. Under RLS the DELETE reaches
    the bound org only, so org B emptying its list leaves org A's row."""
    name = _agent()
    db.made.append(name)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, name, [{"family": "memory", "enabled": False}])
        await _put(db.org_b, name, [])
        a = await _get(db.org_a, name)
    assert a["disabled_families"] == ["memory"]
    assert _rows(db, name) == [(db.org_a, "memory", False)]


async def test_two_orgs_toggle_different_families_of_one_agent(db) -> None:
    name = _agent()
    db.made.append(name)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, name, [{"family": "memory", "enabled": False}])
        await _put(db.org_b, name, [{"family": "documents", "enabled": False}])
        a = await _get(db.org_a, name)
        b = await _get(db.org_b, name)
    assert a["disabled_families"] == ["memory"]
    assert b["disabled_families"] == ["documents"]
    assert _rows(db, name) == sorted([(db.org_a, "memory", False),
                                      (db.org_b, "documents", False)])


async def test_with_no_tenant_the_route_refuses_and_writes_nothing(db) -> None:
    """Fail closed: no bound tenant is ``TenantUnbound``, never an unbound read
    or a row with no organization."""
    name = _agent()
    db.made.append(name)
    async with tenant_engine_scope(_app_dsn(db)):
        with pytest.raises(TenantUnbound):
            await _put(None, name, [{"family": "memory", "enabled": False}])
        with pytest.raises(TenantUnbound):
            await _get(None, name)
    assert _rows(db, name) == []


# ── One switch for each organization (task 3861) ────────────────────────────


@_BOTH_ROLES
async def test_two_orgs_hold_the_same_family_of_one_agent(db, dsn) -> None:
    """Each org saves the same family with its own choice, and saves it again.
    Each answer and each read shows the row of its own org."""
    name = _agent()
    db.made.append(name)
    async with tenant_engine_scope(dsn(db)):
        for _ in range(2):
            put_a = await _put(db.org_a, name, [{"family": "memory", "enabled": False,
                                                 "reason": "a"}])
            put_b = await _put(db.org_b, name, [{"family": "memory", "enabled": True,
                                                 "reason": "b"}])
        a = await _get(db.org_a, name)
        b = await _get(db.org_b, name)
    for answer in (put_a, a):
        assert [(r["reason"], r["enabled"]) for r in answer["settings"]] == [("a", False)]
    for answer in (put_b, b):
        assert [(r["reason"], r["enabled"]) for r in answer["settings"]] == [("b", True)]
    assert _rows(db, name) == sorted([(db.org_a, "memory", False),
                                      (db.org_b, "memory", True)])


@_BOTH_ROLES
async def test_an_empty_save_deletes_only_the_rows_of_its_org(db, dsn) -> None:
    name = _agent()
    db.made.append(name)
    async with tenant_engine_scope(dsn(db)):
        for org in (db.org_a, db.org_b):
            await _put(org, name, [{"family": "memory", "enabled": False}])
        cleared = await _put(db.org_b, name, [])
    assert cleared["settings"] == []
    assert _rows(db, name) == [(db.org_a, "memory", False)]


async def test_the_sql_of_the_old_gateway_works_on_the_new_key(db) -> None:
    """R6, and the reason for one release. The deploy applies the migration
    before the restart, so the gateway before task 3861 writes on the new key.
    These are its two statements, word for word."""
    from acb_common.db import tenant_session

    name = _agent()
    db.made.append(name)
    async with tenant_engine_scope(_app_dsn(db)):
        for org in (db.org_a, db.org_b, db.org_b):
            with _tenant(org):
                async with tenant_session() as s:
                    await s.execute(text(
                        "DELETE FROM agent_skill_setting "
                        " WHERE agent_name = :name AND instance = ''"), {"name": name})
                    await s.execute(text(
                        "INSERT INTO agent_skill_setting "
                        "  (agent_name, instance, family, enabled, reason, set_by) "
                        "VALUES (:name, '', :family, :enabled, :reason, :by)"),
                        {"name": name, "family": "memory", "enabled": False,
                         "reason": "", "by": ADMIN.email})
    assert _rows(db, name) == sorted([(db.org_a, "memory", False),
                                      (db.org_b, "memory", False)])


def _seed(ns, name: str, org: str, family: str) -> None:
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO agent_skill_setting (organization_id, agent_name, family, "
            "enabled, set_by) VALUES (CAST(:o AS uuid), :n, :f, false, :e)"),
            {"o": org, "n": name, "f": family, "e": ADMIN.email})


def test_the_catalog_read_names_the_org_under_the_owner_role(graph_as_owner) -> None:
    from gateway.routes.integrations_skills import _disabled_families_by_agent

    db, name = graph_as_owner, _agent()
    db.made.append(name)
    _seed(db, name, db.org_a, "memory")
    _seed(db, name, db.org_b, "documents")
    assert _disabled_families_by_agent(db.org_a)[name] == {"memory"}
    assert _disabled_families_by_agent(db.org_b)[name] == {"documents"}
    assert _disabled_families_by_agent(None) == {}


def test_a_run_reads_the_switches_of_its_own_org_under_the_owner_role(
        graph_as_owner, monkeypatch) -> None:
    """Bound, the run reads its org only. With the flag off the session has no
    tenant, and the read keeps each stored switch: a strict filter would turn a
    disabled family back on. With the flag on and no org it opens no session."""
    from orchestrator import _tool_injection as ti
    from orchestrator import executor

    db, name = graph_as_owner, _agent()
    db.made.append(name)
    _seed(db, name, db.org_a, "memory")
    _seed(db, name, db.org_b, "documents")

    def read(org: str | None, bind: str) -> frozenset[str]:
        monkeypatch.setenv("ACB_GRAPH_TENANT_BIND", bind)
        monkeypatch.setattr(executor, "_current_run_org", lambda: org)
        return ti._load_disabled_skill_families(name)

    assert read(db.org_a, "true") == {"memory"}
    assert read(db.org_b, "true") == {"documents"}
    assert read(None, "false") == {"memory", "documents"}
    assert read(None, "true") == frozenset()


# ── Migration 934, replayed in a scratch schema ─────────────────────────────

_NEW_KEY = ("agent_skill_setting_org_pkey",
            "PRIMARY KEY (organization_id, agent_name, instance, family)")
_OLD_KEY = ("agent_skill_setting_pkey", "PRIMARY KEY (agent_name, instance, family)")
_PG = Path(__file__).resolve().parents[2] / "infra" / "postgres"

_LADDER_SHAPE = """
CREATE TABLE organization (id UUID PRIMARY KEY);
CREATE TABLE agent_skill_setting (
    agent_name TEXT NOT NULL, instance TEXT NOT NULL DEFAULT '', family TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT false, set_by TEXT NOT NULL DEFAULT 'x',
    PRIMARY KEY (agent_name, instance, family));
"""
_TENANT_COLUMN = """
ALTER TABLE agent_skill_setting ADD COLUMN organization_id UUID
    DEFAULT current_setting('app.tenant_id', true)::uuid;
ALTER TABLE agent_skill_setting ADD CONSTRAINT agent_skill_setting_org_fk
    FOREIGN KEY (organization_id) REFERENCES organization (id) ON DELETE CASCADE;
"""


def _body() -> str:
    """934, found by content (R1), without its own BEGIN and COMMIT."""
    [path] = [p for p in _PG.glob("[0-9]*_*.sql")
              if "$h201f_rekey$" in p.read_text(encoding="utf-8")]
    lines = path.read_text(encoding="utf-8").splitlines()
    kept = [ln for ln in lines if ln.strip() not in ("BEGIN;", "COMMIT;")]
    assert len(kept) == len(lines) - 2, "934 lost its one transaction"
    return "\n".join(kept)


@contextlib.contextmanager
def _scratch(ns):
    """A fresh connection with no tenant, on a new schema, rolled back."""
    schema = f"h201f_{uuid.uuid4().hex[:8]}"
    eng = create_engine(ns.admin_engine.url, poolclass=NullPool)
    conn = eng.connect()
    trans = conn.begin()
    try:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        conn.execute(text(f"SET LOCAL search_path = {schema}"))
        yield conn, schema
    finally:
        trans.rollback()
        conn.close()
        eng.dispose()


def _run(conn, sql: str) -> None:
    with conn.connection.dbapi_connection.cursor() as cur:
        cur.execute(sql)


def _orgs(conn, count: int) -> list[str]:
    made = [str(uuid.uuid4()) for _ in range(count)]
    for org in made:
        conn.execute(text("INSERT INTO organization VALUES (CAST(:o AS uuid))"), {"o": org})
    return made


def _constraints(conn, kind: str) -> list[tuple[str, str]]:
    return [tuple(r) for r in conn.execute(text(
        "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid = 'agent_skill_setting'::regclass AND contype = :k"), {"k": kind})]


def _switches(conn) -> list[tuple]:
    return [tuple(r) for r in conn.execute(text(
        "SELECT agent_name, family, organization_id::text FROM agent_skill_setting "
        "ORDER BY 1, 2, 3"))]


def test_the_ladder_keys_a_switch_by_organization(db) -> None:
    with db.admin_engine.connect() as conn:
        assert _constraints(conn, "p") == [_NEW_KEY]


def test_934_gives_the_rows_of_a_ladder_database_to_its_only_org(db) -> None:
    with _scratch(db) as (conn, _schema):
        _run(conn, _LADDER_SHAPE)
        [org] = _orgs(conn, 1)
        conn.execute(text("INSERT INTO agent_skill_setting (agent_name, family) "
                          "VALUES ('x', 'memory'), ('y', 'memory')"))
        assert _constraints(conn, "p") == [_OLD_KEY]
        for _ in range(2):  # the second run changes nothing
            _run(conn, _body())
            assert _constraints(conn, "p") == [_NEW_KEY]
            assert _switches(conn) == [("x", "memory", org), ("y", "memory", org)]
            [(_name, fk)] = _constraints(conn, "f")
            assert "ON DELETE CASCADE" in fk
        # The file sets its own limit, so it never waits long for the lock.
        assert conn.execute(text("SHOW lock_timeout")).scalar() == "5s"


def test_934_on_the_production_shape_moves_only_the_key(db) -> None:
    with _scratch(db) as (conn, _schema):
        _run(conn, _LADDER_SHAPE + _TENANT_COLUMN)
        o1, o2 = sorted(_orgs(conn, 2))
        add = text("INSERT INTO agent_skill_setting (agent_name, family, organization_id) "
                   "VALUES ('x', :f, CAST(:o AS uuid))")
        conn.execute(add, {"f": "documents", "o": o1})
        conn.execute(add, {"f": "memory", "o": o2})
        _run(conn, "ALTER TABLE agent_skill_setting ALTER organization_id SET NOT NULL")
        before, fks = _switches(conn), _constraints(conn, "f")
        for _ in range(2):
            _run(conn, _body())
            assert _constraints(conn, "p") == [_NEW_KEY]
            assert (_switches(conn), _constraints(conn, "f")) == (before, fks)
        conn.execute(add, {"f": "memory", "o": o1})
        with pytest.raises(IntegrityError), conn.begin_nested():
            conn.execute(add, {"f": "memory", "o": o1})


@pytest.mark.parametrize("forced_rls", [False, True], ids=["no RLS", "forced RLS"])
def test_934_refuses_a_row_that_no_rule_can_place(db, forced_rls: bool) -> None:
    """Two orgs, and a row with none. The old key and the row stay. Under FORCE
    RLS with no tenant the count sees no row, and the ALTER TABLE refuses."""
    role = f"h201f_owner_{uuid.uuid4().hex[:8]}"
    with _scratch(db) as (conn, schema):
        _run(conn, _LADDER_SHAPE + _TENANT_COLUMN)
        _orgs(conn, 2)
        conn.execute(text("INSERT INTO agent_skill_setting (agent_name, family) "
                          "VALUES ('ghost', 'memory')"))
        if forced_rls:
            conn.execute(text(f"CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS"))
            member_in_tx(conn, role)  # Cloud SQL: alter the table after OWNER TO
            conn.execute(text(f"GRANT USAGE, CREATE ON SCHEMA {schema} TO {role}"))
            conn.execute(text(f"GRANT SELECT, REFERENCES ON organization TO {role}"))
            # OWNER TO refuses a table with a pending foreign key check.
            _run(conn, "SET CONSTRAINTS ALL IMMEDIATE")
            conn.execute(text(f"ALTER TABLE agent_skill_setting OWNER TO {role}"))
            _run(conn, "ALTER TABLE agent_skill_setting ENABLE ROW LEVEL SECURITY;"
                       "ALTER TABLE agent_skill_setting FORCE ROW LEVEL SECURITY;"
                       "CREATE POLICY p ON agent_skill_setting USING (organization_id = "
                       "current_setting('app.tenant_id', true)::uuid);")
        wanted = "contains null values" if forced_rls else "rows with no organization"
        with pytest.raises(psycopg.Error, match=wanted), conn.begin_nested():
            if forced_rls:
                conn.execute(text(f"SET LOCAL ROLE {role}"))
            _run(conn, _body())
        assert _constraints(conn, "p") == [_OLD_KEY]
        if not forced_rls:
            assert _switches(conn) == [("ghost", "memory", None)]
