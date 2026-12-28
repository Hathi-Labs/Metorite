"""USG-2 (task 7035): the presence rows and the tenant rule, on a real database (R8).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §5.1 and §5.2.

How to run:

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_usage_rls_r8.py -v -rs

Without the database each R8 test SKIPS. A skip is not a pass.
"""
from __future__ import annotations

import uuid
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from acb_auth.roles import AgentScope
from acb_common.settings import get_settings
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._usage_r8 import TODAY, World, at, clean
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

ROOT = Path(__file__).resolve().parents[2]
TABLES = ("usage_minute", "usage_day")
MIGRATION = next((ROOT / "infra" / "postgres").glob("[0-9]*_usage_presence.sql"))


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_usage_rls_r8.py" in r8_lists.must_run()


@pytest.fixture
def w(promoted, monkeypatch):  # noqa: F811 — a fixture
    monkeypatch.setenv("USAGE_PRESENCE_ORGS", "*")
    monkeypatch.setenv("JOB_QUEUE", "1")
    get_settings.cache_clear()
    world = World(promoted)
    yield world
    clean(world)
    get_settings.cache_clear()


def _day_row(w: World, who: dict, **over) -> None:
    row = {"day": TODAY, "kind": "module", "key": "crm", "app": None, "count": 1, "minutes": 1,
           "dept": None, "role": "unknown", **over}
    w.run(who["org"], (
        "INSERT INTO usage_day (organization_id, user_id, day, kind, key, app_id, count, minutes, "
        "department, role) VALUES (CAST(:org AS uuid), CAST(:u AS uuid), :day, :kind, :key, "
        "CAST(:app AS uuid), :count, :minutes, :dept, :role)"), u=who["id"], **row)


# ── The write of the route ──────────────────────────────────────────────────


@_DB_GATE
async def test_a_send_writes_one_row_of_the_session_member(w) -> None:
    ana = w.person()
    assert await w.send(w.user(ana), "crm") is True
    first = w.minutes(ana)
    assert [(r["module"], r["app_id"]) for r in first] == [("crm", None)]
    assert first[0]["minute"] <= first[0]["at"]
    assert (first[0]["minute"].second, first[0]["minute"].microsecond) == (0, 0)


@_DB_GATE
async def test_the_same_minute_twice_changes_nothing(w) -> None:
    from gateway.usage_presence import RECORD_SQL

    ana = w.person()
    app = w.app(ana)
    p = {"org": w.a, "email": ana["email"], "module": "custom-app"}

    async def twice(db):
        # One transaction, so `now()` gives the same minute for each send.
        for one in (None, None, app, app):
            await db.execute(text(RECORD_SQL), {**p, "app": one})

    await w.in_org(w.a, twice)
    assert sorted(str(r["app_id"]) for r in w.minutes(ana)) == sorted(["None", app])


@_DB_GATE
async def test_an_app_of_the_org_stays_and_another_app_is_dropped(w) -> None:
    ana, bo = w.person(), w.person(w.b)
    mine, theirs = w.app(ana), w.app(bo)
    for app, kept in ((mine, mine), (theirs, None), (str(uuid.uuid4()), None)):
        w.run(w.a, "DELETE FROM usage_minute")
        await w.send(w.user(ana), "custom-app", app)
        assert [r["app_id"] for r in w.minutes(ana)] == [kept]


@_DB_GATE
@pytest.mark.parametrize("status", ["invited", "suspended", "removed"])
async def test_only_an_active_member_gets_a_row(w, status) -> None:
    ana = w.person(status=status)
    assert await w.send(w.user(ana), "crm") is True
    assert w.minutes(ana) == []


@_DB_GATE
async def test_an_agent_of_the_member_writes_nothing(w) -> None:
    ana = w.person()
    await w.send(w.user(ana, agent=AgentScope(connection_id=str(uuid.uuid4()))), "crm")
    assert w.minutes(ana) == []


@_DB_GATE
async def test_off_writes_nothing(w, monkeypatch) -> None:
    ana = w.person()
    monkeypatch.setenv("USAGE_PRESENCE_ORGS", w.b)
    get_settings.cache_clear()
    assert await w.send(w.user(ana), "crm") is False
    assert w.minutes(ana) == []


@_DB_GATE
async def test_a_slow_write_stops_at_the_limit_and_the_answer_stays(w, monkeypatch) -> None:
    from gateway import usage_presence

    ana = w.person()
    monkeypatch.setattr(usage_presence, "STATEMENT_MS", 100)
    monkeypatch.setattr(usage_presence, "RECORD_SQL",
                        "SELECT pg_sleep(20), CAST(:org AS text), CAST(:email AS text), "
                        "CAST(:module AS text), CAST(:app AS text)")
    lines: list[tuple] = []
    monkeypatch.setattr(usage_presence._log, "warning",
                        lambda event, **kw: lines.append((event, kw)), raising=False)
    assert await w.send(w.user(ana), "crm") is True
    assert [(e, list(kw)) for e, kw in lines] == [("usage_presence.write_failed", ["error"])]
    assert ana["email"] not in str(lines)


# ── The tenant rule (R5) ────────────────────────────────────────────────────


@_DB_GATE
async def test_a_session_of_another_org_writes_no_row_for_the_member(w) -> None:
    """The address is a member of org A, and the session is of org B."""
    ana = w.person()
    await w.send(w.user(ana, org=w.b), "crm")
    assert w.minutes(ana) == []
    assert w.run(w.b, "SELECT 1 AS x FROM usage_minute WHERE user_id = CAST(:u AS uuid)",
                 u=ana["id"]) == []


@_DB_GATE
def test_the_role_is_bound_and_the_tables_force_rls(w) -> None:
    eng = create_engine(w.ns.app_url, future=True)
    try:
        with eng.connect() as c:
            assert c.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles "
                                  "WHERE rolname = current_user")).scalar() is False
            for table in TABLES:
                assert c.execute(text(
                    "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class "
                    "WHERE oid = to_regclass(:t)"), {"t": table}).scalar() is True
    finally:
        eng.dispose()


@_DB_GATE
@pytest.mark.parametrize("table", TABLES)
def test_another_tenant_reads_no_row_and_writes_no_row(w, table) -> None:
    ana, bo = w.person(), w.person(w.b)
    w.seen(ana, "crm", at(10))
    _day_row(w, ana)
    columns, values = {
        "usage_minute": ("minute, module", "now(), 'crm'"),
        "usage_day": ("day, kind, key, count", "current_date, 'module', 'crm', 1"),
    }[table]
    insert = (f"INSERT INTO {table} (organization_id, user_id, {columns}) "
              f"VALUES (CAST(:o AS uuid), CAST(:u AS uuid), {values})")
    eng = create_engine(w.ns.app_url, future=True)
    try:
        def bound(c, org):
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})

        count = text(f"SELECT count(*) FROM {table} WHERE user_id = CAST(:u AS uuid)")
        for org, rows in ((w.a, 1), (w.b, 0), ("", 0)):
            with eng.begin() as c:
                bound(c, org)
                assert c.execute(count, {"u": ana["id"]}).scalar() == rows
        with eng.begin() as c:
            assert c.execute(count, {"u": ana["id"]}).scalar() == 0, "no tenant reads no row"
        with eng.begin() as c:
            bound(c, w.b)
            for sql in (f"DELETE FROM {table}", f"UPDATE {table} SET organization_id = organization_id"):
                c.execute(text(sql))
        with eng.begin() as c:
            bound(c, w.a)
            assert c.execute(count, {"u": ana["id"]}).scalar() == 1
        for who in (ana, bo):
            with pytest.raises(DBAPIError, match="row-level security"), eng.begin() as c:
                bound(c, w.b)
                c.execute(text(insert), {"o": w.a, "u": who["id"]})
        with pytest.raises(DBAPIError, match="row-level security"), eng.begin() as c:
            c.execute(text(insert), {"o": w.a, "u": ana["id"]})
    finally:
        eng.dispose()


# ── The shape of the rows ───────────────────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize("over", [
    {"key": "https://acme.example/deals"}, {"key": "Payroll of Acme"}, {"key": "app:acme"},
    {"kind": "page"}, {"count": -1}, {"minutes": 1441}, {"minutes": -1},
    {"kind": "act", "key": "app_made", "minutes": 1}, {"role": "Head of Sales"},
    {"dept": "x" * 61}, {"key": "crm", "app": str(uuid.uuid4())},
])
def test_a_totals_row_outside_the_shape_is_refused(w, over) -> None:
    ana = w.person()
    with pytest.raises(DBAPIError, match="check constraint"):
        _day_row(w, ana, **over)


@_DB_GATE
def test_a_minute_row_holds_no_text(w) -> None:
    ana = w.person()
    for module, app in (("/crm/acme", None), ("Acme", None), ("crm", str(uuid.uuid4()))):
        with pytest.raises(DBAPIError, match="check constraint"):
            w.seen(ana, module, at(10), app)


# ── The person goes ─────────────────────────────────────────────────────────


@_DB_GATE
def test_a_deleted_member_takes_the_rows(w) -> None:
    ana, bo = w.person(), w.person()
    for who in (ana, bo):
        w.seen(who, "crm", at(10))
        _day_row(w, who)
    w.run(w.a, "DELETE FROM app_user WHERE id = CAST(:u AS uuid)", u=ana["id"])
    assert (w.minutes(ana), w.totals(ana)) == ([], [])
    assert (len(w.minutes(bo)), len(w.totals(bo))) == (1, 1)


@_DB_GATE
async def test_the_purge_counts_and_deletes_the_rows(w) -> None:
    from gateway.routes.admin.members import _PURGE_DELETES

    ana, bo = w.person(), w.person()
    for who in (ana, bo):
        w.seen(who, "crm", at(10))
        w.seen(who, "tasks", at(11))
        _day_row(w, who)
    entries = {r.key: r for r in _PURGE_DELETES if r.table in TABLES}
    assert set(entries) == {"usage_minutes", "usage_days"}

    async def purge(db):
        counts = {}
        for key, rows in entries.items():
            counts[key] = (await db.execute(text(rows.count_sql), {"uid": ana["id"]})).scalar()
            await db.execute(text(rows.delete_sql), {"uid": ana["id"]})
        return counts

    assert await w.in_org(w.a, purge) == {"usage_minutes": 2, "usage_days": 1}
    assert (w.minutes(ana), w.totals(ana)) == ([], [])
    assert (len(w.minutes(bo)), len(w.totals(bo))) == (2, 1)


# ── The migration ───────────────────────────────────────────────────────────


@_DB_GATE
def test_a_second_run_of_the_migration_changes_nothing(w) -> None:
    ana = w.person()
    w.seen(ana, "crm", at(10))
    _day_row(w, ana)

    def shape() -> list[dict]:
        return w.run(w.a, (
            "SELECT relname, relrowsecurity, relforcerowsecurity, relfilenode FROM pg_class "
            "WHERE relname LIKE 'usage_minute%' OR relname LIKE 'usage_day%' ORDER BY 1"))

    before = shape()
    assert len(before) == 6, "two tables and four indexes"
    raw = w.ns.admin_engine.raw_connection()
    try:
        raw.driver_connection.autocommit = True
        with raw.cursor() as cur:
            cur.execute(MIGRATION.read_text(encoding="utf-8").replace("%", "%%"))
    finally:
        raw.close()
    assert shape() == before
    assert (len(w.minutes(ana)), len(w.totals(ana))) == (1, 1)


@_DB_GATE
def test_the_migration_alone_forces_rls_with_a_closed_policy(w) -> None:
    """The deploy runner applies the numbered file only. The ``promoted``
    fixture applies ``generated/04_policies.sql`` on top, so each other test
    here passes also when the file forces nothing."""
    schema = f"usg_alone_{uuid.uuid4().hex[:8]}"
    rule = "(organization_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid)"
    raw = w.ns.admin_engine.raw_connection()
    try:
        raw.driver_connection.autocommit = True
        with raw.cursor() as cur:
            cur.execute(f"CREATE SCHEMA {schema}")
            try:
                cur.execute(f"SET search_path = {schema}")
                cur.execute("CREATE TABLE organization (id uuid PRIMARY KEY)")
                cur.execute("CREATE TABLE app_user (id uuid PRIMARY KEY)")
                cur.execute(MIGRATION.read_text(encoding="utf-8").replace("%", "%%"))
                for table in TABLES:
                    cur.execute(
                        "SELECT c.relrowsecurity, c.relforcerowsecurity, p.polname, p.polcmd, "
                        "p.polpermissive, p.polroles::text, pg_get_expr(p.polqual, p.polrelid), "
                        "pg_get_expr(p.polwithcheck, p.polrelid) "
                        "FROM pg_class c LEFT JOIN pg_policy p ON p.polrelid = c.oid "
                        "AND p.polname <> 'r8_owner_parity' "
                        "WHERE c.oid = to_regclass(%s)", (f"{schema}.{table}",))
                    rows = cur.fetchall()
                    assert [tuple(r) for r in rows] == [
                        (True, True, f"{table}_tenant_isolation", "*", True, "{0}", rule, rule)]
            finally:
                cur.execute("RESET search_path")
                cur.execute("RESET lock_timeout")
                cur.execute(f"DROP SCHEMA {schema} CASCADE")
    finally:
        raw.driver_connection.autocommit = False
        raw.close()


def test_the_migration_has_one_number() -> None:
    number = MIGRATION.name.split("_")[0]
    twins = [p.name for p in MIGRATION.parent.glob(f"{number}_*.sql")]
    assert twins == [MIGRATION.name]
