"""Task 6272: the backfill of ``*_pm_tasks_recurrence_copy.sql`` on a real
database (R8), under FORCE ROW LEVEL SECURITY and as a bound owner.

Spec: ``project-docs/specs/launch_surface.md`` §12.

The shape is that of ``test_task_fields_at_backfill_r8.py``: the whole ladder
EXCEPT this migration, then the four ``generated/`` phases, then a
``NOSUPERUSER NOBYPASSRLS`` owner of ``pm_tasks`` runs the file, as the runner
of a Cloud SQL box does. A bare UPDATE by that role changes no row.

Each of two orgs holds the same tasks:

* ``first`` and ``copy``: a series with its rule. ``copy`` is a copy.
* ``orphan``: a copy whose first row was deleted. The rule still names it.
* ``stopped_first`` and ``stopped_copy``: "Stop repeating" cleared the link.
  Only the ``successor_id`` activity still names the copy.
* ``plain``: a task with no series, newer than each rule.

Run on a PRIVATE database (``scripts/dev_db.sh``)::

    uv run pytest tests/unit/test_recurrence_copy_backfill_r8.py -v -rs

**Mutations (R7).**

| # | Mutation of the migration | Test that fails |
|---|---|---|
| B1 | the loop loses ``set_config`` | ``test_each_copy_of_each_org_is_marked`` |
| B2 | the rule arm loses ``t.created_at > r.created_at`` | the same |
| B3 | the activity arm goes away | the same |
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit._tenant_ladder import (
    _exec_file,
    create_scratch_db,
    exec_ladder_files,
    ladder,
    owner_parity,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (
    _DB_GATE,
    _URL,
    _apply_generated_phase,
)

pytestmark = _DB_GATE

_MIGRATION = next(
    (Path(__file__).resolve().parents[2] / "infra" / "postgres").glob(
        "*_pm_tasks_recurrence_copy.sql"))

#: Suite-private: a role is cluster-wide.
_OWNER_ROLE = "acb_t6272_fill_owner"
_OWNER_PW = "t6272_fill_scratch_pw"

ME = "maker@recurrence-copy.test"
#: A fixed instant. Only the order of the ages below matters, never today.
NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
COPIES = {"copy", "orphan", "stopped_copy"}
TASKS = COPIES | {"first", "stopped_first", "plain"}


def _drop(admin_url: Any, name: str) -> None:
    with create_engine(admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))


def _seed(c: Any, org: str) -> dict[str, str]:
    project, status = str(uuid.uuid4()), str(uuid.uuid4())
    c.execute(text(
        "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
        "VALUES (:id, :o, 'series', :e, true)"), {"id": project, "o": org, "e": ME})
    c.execute(text(
        "INSERT INTO pm_task_statuses (id, organization_id, project_id, name, category, "
        "position) VALUES (:id, :o, :p, 'To do', 'todo', 10)"),
        {"id": status, "o": org, "p": project})

    def rule(days: int) -> str:
        return str(c.execute(text(
            "INSERT INTO pm_recurrences (organization_id, project_id, freq, created_by, "
            "created_at) VALUES (:o, :p, 'daily', :e, :at) RETURNING id"),
            {"o": org, "p": project, "e": ME, "at": NOW - timedelta(days=days)}).scalar())

    out: dict[str, str] = {}

    def task(name: str, days: int, link: str | None = None) -> None:
        out[name] = str(uuid.uuid4())
        c.execute(text(
            "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
            "task_number, status_id, title, created_by, created_at, recurrence_id) VALUES "
            "(:id, :o, :p, :p, :n, :s, 'x', :e, :at, CAST(:r AS uuid))"),
            {"id": out[name], "o": org, "p": project, "n": len(out), "s": status, "e": ME,
             "at": NOW - timedelta(days=days), "r": link})

    kept, cut = rule(50), rule(40)
    task("first", 60, kept)
    task("copy", 30, kept)
    task("orphan", 20, cut)
    task("stopped_first", 60)
    task("stopped_copy", 10)
    task("plain", 1)
    c.execute(text(
        "INSERT INTO pm_activities (organization_id, task_id, type, body, meta, created_by) "
        "VALUES (:o, :t, 'system', 'Recurred', "
        "jsonb_build_object('successor_id', CAST(:s AS text)), :e)"),
        {"o": org, "t": out["stopped_first"], "s": out["stopped_copy"], "e": ME})
    return out


@pytest.fixture(scope="module")
def migrated():
    """The seeded catalog, with the migration run ONCE by the bound owner."""
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_t6272"
    _drop(admin_url, dedicated)
    with create_engine(admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        create_scratch_db(c, dedicated)
    ded_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_url, future=True)
    with eng.begin() as conn:
        exec_ladder_files(conn, [p for p in ladder() if Path(p).name != _MIGRATION.name],
                          init_schema=True)
    for phase in ("01_add_columns.sql", "02_backfill.sql",
                  "03_constraints.sql", "04_policies.sql"):
        with eng.begin() as conn:
            _apply_generated_phase(conn, phase)
    with eng.begin() as conn:
        owner_parity(conn)

    with create_engine(ded_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
            f"rolname='{_OWNER_ROLE}') THEN CREATE ROLE {_OWNER_ROLE} LOGIN; "
            f"END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_OWNER_ROLE} WITH LOGIN PASSWORD '{_OWNER_PW}' "
                   f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT "{_OWNER_ROLE}" TO CURRENT_USER WITH SET TRUE'))
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_OWNER_ROLE}'))
        c.execute(text(f"GRANT USAGE, CREATE ON SCHEMA public TO {_OWNER_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_OWNER_ROLE}"))
        c.execute(text(f'ALTER TABLE pm_tasks OWNER TO "{_OWNER_ROLE}"'))

    ns = SimpleNamespace(eng=eng, tasks=[])
    with eng.begin() as c:
        for slug in ("t6272-a", "t6272-b"):
            org = str(uuid.uuid4())
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :slug, :slug)"), {"id": org, "slug": slug})
            ns.tasks.append(_seed(c, org))
        ns.stamps = dict(c.execute(text("SELECT id::text, updated_at FROM pm_tasks")).all())
    ns.owner = create_engine(
        admin_url.set(database=dedicated, username=_OWNER_ROLE, password=_OWNER_PW),
        future=True)
    with ns.owner.connect() as c:
        # The trap, checked: the unbound owner sees no task.
        assert c.execute(text("SELECT count(*) FROM pm_tasks")).scalar() == 0
    with ns.owner.begin() as conn:
        _exec_file(conn, str(_MIGRATION))
    yield ns
    ns.owner.dispose()
    eng.dispose()
    _drop(admin_url, dedicated)


def _marked(ns: Any) -> list[dict[str, Any]]:
    with ns.eng.connect() as c:
        got = dict(c.execute(text("SELECT id::text, recurrence_copy FROM pm_tasks")).all())
    return [{name: got[tid] for name, tid in tasks.items()} for tasks in ns.tasks]


WANT = {name: name in COPIES for name in TASKS}


def test_each_copy_of_each_org_is_marked(migrated) -> None:
    assert _marked(migrated) == [WANT, WANT]


def test_the_backfill_moves_no_updated_at(migrated) -> None:
    with migrated.eng.connect() as c:
        now = dict(c.execute(text("SELECT id::text, updated_at FROM pm_tasks")).all())
    assert now == migrated.stamps


def test_a_run_by_a_superuser_gives_the_same_marks(migrated) -> None:
    """The other path of the file (the VPS login), after a reset of the marks."""
    with migrated.eng.begin() as c:
        c.execute(text("UPDATE pm_tasks SET recurrence_copy = FALSE"))
    assert _marked(migrated) == [dict.fromkeys(WANT, False)] * 2
    with migrated.eng.begin() as conn:
        _exec_file(conn, str(_MIGRATION))
    assert _marked(migrated) == [WANT, WANT]


def test_a_second_run_changes_nothing(migrated) -> None:
    def state() -> list[Any]:
        with migrated.eng.connect() as c:
            return c.execute(text(
                # xmin moves on each write of a row, also one that changes nothing.
                "SELECT id, xmin::text, recurrence_copy, fields_at, updated_at FROM pm_tasks "
                "ORDER BY id")).all()

    before = state()
    with migrated.owner.begin() as conn:
        _exec_file(conn, str(_MIGRATION))
    assert state() == before


def test_a_new_task_is_no_copy_by_default(migrated) -> None:
    with migrated.eng.connect() as c:
        row = c.execute(text(
            "SELECT is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name = 'pm_tasks' AND column_name = 'recurrence_copy'")).one()
    assert (row.is_nullable, row.column_default) == ("YES", "false")
