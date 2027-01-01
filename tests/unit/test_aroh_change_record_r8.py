"""Task 7485: the switch of the change record on Aroh, on a real database.

Runbook: ``deploy/gcp/CHANGE_RECORD.md``. The source half is
``test_aroh_change_record.py``. R8: a real Postgres, set with
``TENANT_LADDER_DATABASE_URL``. Each test takes a clone of the migrated database,
takes the record away, and so stands on the version before the record. Then it
runs the real ``change_record.sh`` with the real steps of ``infra/postgres``
through ``psql``. The saves come from the NON-privileged role of the app.

**What it proves**, each with the change that turns it red (R7):

1. Off: a member makes, changes, moves and deletes a tree with rows in all fifteen
   tables,
   and the record has no row. Red: no stop, and the triggers stay on.
2. Off: a save of the old version between two steps leaves no row. Red: run
   ``change_record_before`` after the steps.
3. Off, and the triggers are still on: each act works with the stop alone.
4. On: the same acts write rows, and a company never reads the rows of another.
   Red: the switch leaves the stop.
5. On, off, on: the old rows stay, and only "on" adds rows. Red: remove rows.
6. Two runs give the same state, and a step that runs again keeps it off.
7. The purge of a member, the purge of a company and the daily clean-up work.
8. The table is equal, made by the script or by the step alone.
9. An empty database: no row, and off.
10. A release that breaks off after the first step: no row, a save works, and the
    next run passes.
11. A database where the first step ran with no switch and holds rows: they stay, no
    new one comes, and the release stops, because the record was never on.
12. An entry that must not be there stops the release, and nobody removes it. Never
    on: it stops EACH release. On before: one that came during the steps, beside old
    entries in the same page, and a private one. Red: read the size of the table
    only, or take the last number as the line where the record was never on.
13. The same for an owner that row security binds, as on Cloud SQL. Red: ask with no
    company, or with the private entries closed.
14. A plain restart never stays down for an entry: it says the alarm and goes on,
    with the record off. It also puts a lost stop back. Red: stop in each phase.
"""
from __future__ import annotations

import itertools
import os
import re
import subprocess
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from tests.unit import test_pm_change_log_parts_r8 as log5
from tests.unit import test_pm_change_log_privacy_r8 as log4
from tests.unit._tenant_ladder import (
    apply_ladder,
    create_scratch_db,
    ladder,
    ladder_base,
    mark_scratch,
    owner_parity,
    tenant_engine_scope,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (
    _DB_GATE,
    _TERMINATE_SQL,
    promoted,  # noqa: F401  (a fixture)
)
from tests.unit.test_mcp_edge_writes import _Seeder

pytestmark = _DB_GATE

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
STOP = "aroh_change_record_stop"
#: The steps of the record, by content, because a merge can change a number.
STEPS = [Path(p) for p in ladder()
         if "CREATE OR REPLACE FUNCTION pm_change_log" in Path(p).read_text(encoding="utf-8")]
ALL = [f"step{i}" for i in range(len(STEPS))]
KINDS = {"project", "grant", "task", "assignee", *log5.PARTS}
_n = itertools.count()

WRITERS = (
    "SELECT t.tgenabled::text FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid"
    " WHERE NOT t.tgisinternal AND p.proname LIKE 'pm\\_change\\_log\\_write%'")

#: One save of the old version: a project, a status and a task. With an owner, the
#: project is a personal one, so its entries are private.
SAVE = """
BEGIN;
SELECT set_config('app.tenant_id', :'org', true) \\g /dev/null
INSERT INTO pm_projects (name, status, source, created_by, owns_statuses, organization_id,
                         personal_owner)
  VALUES ('Old version', 'active', 'manual', 'x', true, :'org', nullif(:'owner', ''))
  RETURNING id AS p \\gset
INSERT INTO pm_task_statuses (project_id, name, category, organization_id)
  VALUES (:'p', 'To do', 'todo', :'org') RETURNING id AS s \\gset
INSERT INTO pm_tasks (title, project_id, root_project_id, status_id, created_by,
                      organization_id, task_number)
  SELECT 'Saved', :'p', :'p', :'s', 'x', :'org', coalesce(max(task_number), 0) + 1
    FROM pm_tasks;
COMMIT;
"""

#: db_init.sh around its step 4. ``q`` and ``qv`` are its own lines. Each word of
#: the call is one act.
RUN = """
set -euo pipefail
say() { echo "$*"; }; note() { echo "$*"; }
fail() { echo "!! $*" >&2; exit 1; }
%s
. "$GCP/change_record.sh"
for word in "$@"; do
  case "$word" in
    read|before|after) "change_record_$word" ;;
    save|private)
          owner=""; [ "$word" = save ] || owner="$RANDOM@x.test"
          PGUSER="$APP_USER" PGPASSWORD="$APP_PW" psql -X -q -v ON_ERROR_STOP=1 -d "$db" \\
            -v org="$ORG" -v owner="$owner" -f "$SAVE_SQL" ;;
    on_again) q -c "$WRITERS_ON" ;;
    lose) q -c 'DROP TRIGGER %s ON pm_change_log' ;;
    *) PGOPTIONS='-c lock_timeout=5s' q -f "$STEP_DIR/$word.sql" ;;
  esac
done
"""


class Box:
    """One database of an Aroh box, and the release steps that touch the record."""

    def __init__(self, tmp: Path, url: Any, app_url: Any, orgs: tuple[str, str]) -> None:
        self.url, self.app_url, (self.a, self.b) = url, app_url, orgs
        self.admin = create_engine(url, future=True, poolclass=NullPool)
        self.tmp = tmp
        self.saves = 0
        self._engines: list[Any] = [self.admin]
        (tmp / "infra").mkdir()
        (tmp / "infra" / "postgres").symlink_to(ROOT / "infra" / "postgres")
        (tmp / "steps").mkdir()
        for word, step in zip(ALL, STEPS, strict=True):
            (tmp / "steps" / f"{word}.sql").symlink_to(step)
        (tmp / "save.sql").write_text(SAVE, encoding="utf-8")
        (tmp / "gcp").mkdir()
        (tmp / "gcp" / "change_record.sh").symlink_to(GCP / "change_record.sh")

    def run(self, setting: str, *words: str, ok: bool = True, phase: str = "build") -> str:
        """Run the *words* in one shell, as db_init.sh does. The output. The *phase*
        is the one of deploy.sh: ``build`` is a release, and ``all`` is a restart."""
        # The script finds its setting beside itself, so the folder is a copy.
        (self.tmp / "gcp" / "change_record.conf").write_text(
            f"CHANGE_RECORD={setting}\n", encoding="utf-8")
        own = "\n".join(re.findall(r"^qv?\(\).*$", (GCP / "db_init.sh").read_text(
            encoding="utf-8"), re.M))
        assert own.count("psql") == 2
        u, a = self.url, self.app_url
        # With no address, psql would take a default one. This box has others.
        assert u.host and u.port and u.username and u.database, "the slot has no full address"
        env = {**os.environ, "PGHOST": u.host, "PGPORT": str(u.port),
               "PGUSER": u.username, "PGPASSWORD": u.password or "", "db": u.database,
               "APP_USER": a.username, "APP_PW": a.password, "ORG": self.a,
               "GCP": str(self.tmp / "gcp"), "STEP_DIR": str(self.tmp / "steps"),
               "SAVE_SQL": str(self.tmp / "save.sql"), "CHANGE_RECORD_RETRY_S": "0", "AROH_DEPLOY_PHASE": phase,
               # The script turned off only the writers, so USER turns on only them.
               "WRITERS_ON": "".join(f"ALTER TABLE {t} ENABLE TRIGGER USER;"
                                     for t in ("pm_projects", "pm_tasks"))}
        got = subprocess.run(["bash", "-c", RUN % (own, STOP), "run", *words], cwd=self.tmp,
                             env=env, capture_output=True, text=True, timeout=300, check=False)
        assert (got.returncode == 0) is ok, got.stdout + got.stderr
        self.saves += words.count("save") if ok else 0
        return got.stdout + got.stderr

    def release(self, setting: str) -> str:
        return self.run(setting, "read", "before", *ALL, "after")

    def sql(self, sql: str, **params: Any) -> list[Any]:
        with self.admin.begin() as c:
            got = c.execute(text(sql), params)
            return list(got) if got.returns_rows else []

    def rows(self) -> list[Any]:
        with self.admin.begin() as c:
            owner_parity(c)  # only where row security binds the owner (Cloud SQL)
            return list(c.execute(text("SELECT * FROM pm_change_log ORDER BY seq")))

    def size(self) -> int:
        return self.sql("SELECT pg_relation_size('pm_change_log')")[0][0]

    def state(self) -> tuple[bool, set[str]]:
        """Is the stop there, and the states of the triggers that fill the table."""
        stop = self.sql("SELECT 1 FROM pg_trigger WHERE tgname = :s AND tgenabled = 'O'", s=STOP)
        return bool(stop), {r[0] for r in self.sql(WRITERS)}

    def member(self, org: str) -> SimpleNamespace:
        """The role of the app, bound to *org*, in the form the seed helpers take."""
        engine = create_engine(self.app_url, future=True, poolclass=NullPool,
                               connect_args={"options": f"-c app.tenant_id={org}"})
        self._engines.append(engine)
        return SimpleNamespace(org=org, admin=engine, seeder=_Seeder(engine, org))

    def close(self) -> None:
        for engine in self._engines:
            engine.dispose()


OFF = (True, {"D"})
WRONG = "there is an entry that must not be there"
ON = (False, {"O"})


@pytest.fixture
def box(promoted, tmp_path):  # noqa: F811
    """A migrated database of the version BEFORE the record."""
    base = promoted.admin_engine.url
    name = f"{base.database}_cr{next(_n)}"
    promoted.admin_engine.dispose()
    maint = create_engine(make_url(base).set(database=ladder_base()),
                          isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        for each in (base.database, name):
            c.execute(text(_TERMINATE_SQL), {"d": each})
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        c.execute(text(f'CREATE DATABASE "{name}" TEMPLATE "{base.database}"'))
        mark_scratch(c, name)
        c.execute(text(f'GRANT CONNECT ON DATABASE "{name}" TO {promoted.app_url.username}'))
    made = Box(tmp_path, base.set(database=name), promoted.app_url.set(database=name),
               (promoted.org_a, promoted.org_b))
    try:
        made.sql("DROP TABLE pm_change_log CASCADE")
        for (fn,) in made.sql("SELECT CAST(p.oid AS regprocedure)::text FROM pg_proc p"
                              " WHERE p.pronamespace = 'public'::regnamespace"
                              " AND p.proname LIKE 'pm\\_change\\_log%'"):
            made.sql(f"DROP FUNCTION {fn} CASCADE")
        assert made.sql(WRITERS) == []
        # Production gives the role of the app its rights on each new table this way.
        made.sql("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE,"
                 f" DELETE ON TABLES TO {promoted.app_url.username}")
        yield made
    finally:
        made.close()
        with maint.connect() as c:
            c.execute(text(_TERMINATE_SQL), {"d": name})
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        maint.dispose()


def _acts(live: SimpleNamespace, word: str) -> set[str]:
    """Make, change, move and delete a tree with each kind. The ids of it."""
    s, sql = live.seeder, lambda q, **p: log4._sql(live, q, **p)
    pid, other = s.project(f"Tree {word}", in_space=True), s.project(f"Other {word}")
    todo, there = s.status(pid, "To do", "todo", 0), s.status(other, "There", "todo", 0)
    one, two = s.task(pid, todo, "Steel"), s.task(pid, todo, "Bolts")
    log4._assign(live, one)
    kind = log4._type(live, s.root(pid), f"Bug {word}")
    tag, field = log5._tag(live, pid, f"tag-{word}"), log5._field(live, pid, "cost")
    repeat, link = log5._repeat(live, pid, one), log5._link(live, one, two)
    log5._contract(live, one, "Steel in the yard")
    _page, pin = log5._pin(live, pid)
    log5._policy(live, pid, "ask")
    rule = log5._guidance(live, pid, "Write short")
    stand_in = log5._id(live, "INSERT INTO pm_answer_stand_ins (organization_id, giver, stand_in)"
                              " VALUES (CAST(:o AS uuid), :g, 'other@x.test') RETURNING id",
                        g=f"{word}@x.test")
    # A change of each kind that has one.
    for table, change, row in (
        ("pm_projects", "name = 'Renamed'", pid), ("pm_tasks", "title = 'Steel bars'", one),
        ("pm_task_statuses", "name = 'Next'", todo), ("pm_task_types", "name = 'Fault'", kind),
        ("pm_tags", "color = 'red'", tag), ("pm_custom_fields", "name = 'Price'", field),
        ("pm_recurrences", "interval = 3", repeat),
        ("pm_project_authorities", "state = 'removed', removed_by = 'y', removed_at = now()", pin),
        ("pm_answer_stand_ins", "revoked_at = now(), revoked_by = 'y'", stand_in),
    ):
        sql(f"UPDATE {table} SET {change} WHERE id = CAST(:i AS uuid)", i=row)
    # Move one task to the other project.
    sql("UPDATE pm_tasks SET project_id = CAST(:p AS uuid), root_project_id = CAST(:p AS uuid),"
        " status_id = CAST(:s AS uuid) WHERE id = CAST(:t AS uuid)", p=other, s=there, t=two)
    # Delete some alone, and the rest with the tree.
    sql("DELETE FROM pm_task_assignees WHERE task_id = CAST(:t AS uuid)", t=one)
    for table, row in (("pm_task_links", link), ("pm_agent_guidance", rule), ("pm_tags", tag),
                       ("pm_custom_fields", field)):
        sql(f"DELETE FROM {table} WHERE id = CAST(:i AS uuid)", i=row)
    sql("DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)", p=pid)
    with live.admin.begin() as c:
        left = {str(r[0]): r[1] for r in c.execute(text(
            "SELECT id, title FROM pm_tasks WHERE id = ANY(CAST(:i AS uuid[]))"),
            {"i": [one, two]})}
    assert left == {two: "Bolts"}, "an act of the member did not work"
    return {pid, other, one, two, tag, link}


def _saved(box: Box) -> int:
    return box.sql("SELECT count(*) FROM pm_tasks WHERE title = 'Saved'")[0][0]


def _steps_hold() -> None:
    assert len(STEPS) >= 3, "the steps of the record are not found"


def test_1_off_no_act_leaves_a_row(box) -> None:
    _steps_hold()
    out = box.release("off")
    assert re.search(r"off\. Stop present, triggers on 0, triggers off \d+, old entries no", out)
    assert box.state() == OFF
    for org, word in ((box.a, "a"), (box.b, "b")):
        _acts(box.member(org), word)
    assert (box.rows(), box.size()) == ([], 0)


def test_2_off_a_save_of_the_old_version_during_the_steps_leaves_no_row(box) -> None:
    between = [w for step in ALL for w in (step, "save")]
    box.run("off", "read", "save", "before", "save", *between, "after", "save")
    assert _saved(box) == box.saves == len(ALL) + 3
    assert (box.rows(), box.size(), box.state()) == ([], 0, OFF)


def test_3_the_stop_alone_is_enough(box) -> None:
    box.run("off", "read", "before", *ALL)
    assert box.state() == (True, {"O"})
    _acts(box.member(box.a), "a")
    assert (box.rows(), box.size()) == ([], 0)


def test_4_on_each_kind_writes_and_a_company_reads_its_own(box) -> None:
    out = box.release("on")
    assert re.search(r"on\. Stop absent, triggers on \d+, triggers off 0", out)
    assert box.state() == ON
    a, b = box.member(box.a), box.member(box.b)
    of_a, of_b = _acts(a, "a"), _acts(b, "b")
    for org, ids in ((box.a, of_a), (box.b, of_b)):
        rows = [r for r in box.rows() if str(r.organization_id) == org]
        assert {r.entity for r in rows} >= KINDS
        assert {str(r.entity_id) for r in rows} >= ids
        assert {r.action for r in rows} >= {"create", "change", "delete"}
    for live, org in ((a, box.a), (b, box.b)):
        with live.admin.begin() as c:
            seen = {str(r[0]) for r in c.execute(text(
                "SELECT organization_id FROM pm_change_log"))}
        assert seen == {org}


def test_5_on_off_on_keeps_the_old_rows(box) -> None:
    live = box.member(box.a)
    box.release("on")
    _acts(live, "first")
    old = box.rows()
    assert old
    out = box.release("off")
    assert "old entries yes" in out and box.state() == OFF
    _acts(live, "second")
    assert box.rows() == old
    box.release("on")
    assert box.state() == ON
    _acts(live, "third")
    rows = box.rows()
    assert rows[:len(old)] == old and len(rows) > len(old)


@pytest.mark.parametrize(("setting", "state"), [("off", OFF), ("on", ON)])
def test_6_a_second_run_and_a_step_that_runs_again(box, setting, state) -> None:
    box.release(setting)
    triggers = box.sql(WRITERS)
    box.run(setting, "read", "before", "after")  # a release with no new step
    assert box.state() == state and box.sql(WRITERS) == triggers
    # A changed step runs again: it turns its triggers on.
    box.run(setting, "read", "before", *ALL, "save", "after")
    assert box.state() == state and box.sql(WRITERS) == triggers
    assert bool(box.rows()) is (setting == "on")


@pytest.mark.parametrize("setting", ["off", "on"])
async def test_7_the_purges_and_the_clean_up_work(box, monkeypatch, setting) -> None:
    from acb_auth.offboard import purge_tenant_organization
    from gateway import change_log_prune as prune
    from gateway.routes.admin import members
    from gateway.routes.admin._common import get_member
    from gateway.routes.crm import questions

    async def _no_keys(org: str, email: str) -> int:
        return 0

    monkeypatch.setattr(members, "record_admin_change", lambda *a, **k: None)
    monkeypatch.setattr(questions, "forget_member_keys", _no_keys)
    box.release(setting)
    for org, word in ((box.a, "a"), (box.b, "b")):
        _acts(box.member(org), word)
    with box.admin.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": box.a})
        c.execute(text("INSERT INTO org_role (organization_id, slug, display_name, is_system,"
                       " rank) VALUES (CAST(:o AS uuid), 'owner', 'Owner', true, 0)"
                       " ON CONFLICT DO NOTHING"), {"o": box.a})
        c.execute(text("INSERT INTO user_role (user_id, role_id, organization_id)"
                       " SELECT u.id, r.id, r.organization_id FROM app_user u, org_role r"
                       " WHERE u.email = 'owner@h3rls.test' AND r.slug = 'owner'"
                       " AND r.organization_id = CAST(:o AS uuid) ON CONFLICT DO NOTHING"),
                  {"o": box.a})
        c.execute(text("INSERT INTO app_user (email, display_name, role, status, organization_id)"
                       " VALUES ('leaver@cr.test', 'L', 'employee', 'active',"
                       " CAST(:o AS uuid))"), {"o": box.a})
        # One entry from before the year. Off, the stop drops it too.
        c.execute(text("INSERT INTO pm_change_log (organization_id, at, entity, action, channel,"
                       " is_private) VALUES (CAST(:o AS uuid), clock_timestamp()"
                       " - interval '366 days', 'task', 'create', 'app', false)"), {"o": box.a})
    async with tenant_engine_scope(box.app_url.render_as_string(hide_password=False)):
        async with tenant_session(box.a) as db:
            member = await get_member(db, box.a, "leaver@cr.test")
            await members.purge_member_rows(db, box.a, member, actor_email="owner@h3rls.test")
        async with tenant_session(box.a) as db:
            assert await prune.prune(db) == (1 if setting == "on" else 0)
        got = await purge_tenant_organization(slug="h3rls-b")
    assert got["already_absent"] is False
    assert box.sql("SELECT 1 FROM app_user WHERE email = 'leaver@cr.test'") == []
    assert box.sql("SELECT 1 FROM organization WHERE id = CAST(:o AS uuid)", o=box.b) == []
    assert {str(r.organization_id) for r in box.rows()} == ({box.a} if setting == "on" else set())


SHAPE = (
    "SELECT attnum::text, attname, format_type(atttypid, atttypmod), attnotnull::text,"
    " attidentity::text, pg_get_expr(d.adbin, d.adrelid) FROM pg_attribute a"
    " LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum"
    " WHERE a.attrelid = 'pm_change_log'::regclass AND a.attnum > 0 ORDER BY attnum",
    "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint"
    " WHERE conrelid = 'pm_change_log'::regclass ORDER BY 1",
    "SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'pm_change_log' ORDER BY 1",
    "SELECT policyname, permissive, roles::text, cmd, qual, with_check FROM pg_policies"
    " WHERE tablename = 'pm_change_log' AND policyname <> 'r8_owner_parity' ORDER BY 1",
    "SELECT relrowsecurity, relforcerowsecurity, relacl::text, pg_get_userbyid(relowner),"
    " obj_description(oid, 'pg_class') FROM pg_class WHERE oid = 'pm_change_log'::regclass",
    "SELECT tgname, pg_get_triggerdef(oid) FROM pg_trigger WHERE NOT tgisinternal"
    f" AND tgrelid = 'pm_change_log'::regclass AND tgname <> '{STOP}' ORDER BY 1",
)


def test_8_the_script_and_the_step_make_the_same_table(box) -> None:
    def shape() -> list[list[tuple]]:
        return [[tuple(r) for r in box.sql(q)] for q in SHAPE]

    box.run("on", *ALL)  # the steps alone, as on Metorite
    alone = shape()
    assert all(alone)
    box.sql("DROP TABLE pm_change_log CASCADE")
    box.release("off")
    assert shape() == alone


def test_9_an_empty_database_is_off_and_empty(promoted, tmp_path) -> None:  # noqa: F811
    base = promoted.admin_engine.url
    name = f"{ladder_base()}_cr_empty"
    maint = create_engine(base.set(database=ladder_base()), isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        create_scratch_db(c, name)
    new = Box(tmp_path, base.set(database=name), promoted.app_url.set(database=name), ("", ""))
    try:
        assert "an empty database" in new.run("off", "read", "before")
        with new.admin.begin() as c:
            apply_ladder(c)
        assert "Stop present, triggers on 0" in new.run("off", "read", "after")
        assert (new.state(), new.size()) == (OFF, 0)
    finally:
        new.close()
        with maint.connect() as c:
            c.execute(text(_TERMINATE_SQL), {"d": name})
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        maint.dispose()


def test_10_a_release_that_breaks_off_leaves_no_row(box) -> None:
    box.run("off", "read", "before", ALL[0], "save")
    # The release ends here. The old version serves on.
    box.run("off", "save")
    _acts(box.member(box.a), "a")
    assert _saved(box) == 2 and (box.rows(), box.size()) == ([], 0)
    box.release("off")
    assert (box.state(), box.size()) == (OFF, 0)


def test_11_rows_from_before_the_switch_stay(box) -> None:
    box.run("off", ALL[0], "save")  # a version with the record and no switch
    old = box.rows()
    assert old
    out = box.run("off", "read", "before", "save", *ALL, "save", "after", ok=False)
    assert WRONG in out and "old entries yes" in out and box.state() == OFF
    box.run("off", "save")  # the old version serves on
    assert box.rows() == old and _saved(box) == 4


def _a_new_entry_stops_it(box: Box, save: str) -> None:
    """An entry that comes while the stop is away, beside old ones in one page."""
    box.run("on", "read", "before", *ALL, "after", "save")
    old, size = box.rows(), box.size()
    assert old
    out = box.run("off", "read", "before", "lose", save, "after", ok=False)
    assert WRONG in out
    rows = box.rows()
    assert rows[:len(old)] == old and len(rows) > len(old), "nobody removes an entry"
    # Not a claim of the script: this is why the size alone is no proof.
    assert box.size() == size, "give this test an entry that fits in the page"
    assert {r.is_private for r in rows[len(old):]} == {save == "private"}
    assert box.state() == OFF


@pytest.mark.parametrize("save", ["save", "private"])
def test_12_a_new_entry_stops_the_release(box, save) -> None:
    _a_new_entry_stops_it(box, save)


@pytest.mark.parametrize("save", ["save", "private"])
def test_12_never_on_one_entry_stops_each_release(box, save) -> None:
    box.release("off")
    for word in ("lose", "on_again", save):  # one entry, as by a fault
        box.run("off", word)
    planted = box.rows()
    assert planted
    for _ in range(3):
        out = box.run("off", "read", "before", *ALL, "after", ok=False)
        assert WRONG in out and box.state() == OFF
        assert box.rows() == planted, "nobody removes an entry"


@pytest.fixture
def bound_owner(box):
    """The box as on Cloud SQL: the owner of the tables has no right to skip row
    security. Only the script and the steps run as this role."""
    if not box.sql("SELECT rolsuper OR rolbypassrls FROM pg_roles"
                   " WHERE rolname = session_user")[0][0]:
        yield box  # the login is such an owner already
        return
    role, password = f"cr_owner_{uuid.uuid4().hex[:8]}", uuid.uuid4().hex
    box.sql(f"CREATE ROLE {role} LOGIN PASSWORD '{password}' NOSUPERUSER NOBYPASSRLS")
    first = box.url
    try:
        for (rel,) in box.sql("SELECT CAST(c.oid AS regclass)::text FROM pg_class c"
                              " WHERE c.relnamespace = 'public'::regnamespace"
                              " AND c.relkind IN ('r', 'p')"):
            box.sql(f"ALTER TABLE {rel} OWNER TO {role}")
        box.sql(f"ALTER SCHEMA public OWNER TO {role}")
        box.sql(f"ALTER DEFAULT PRIVILEGES FOR ROLE {role} IN SCHEMA public GRANT SELECT,"
                f" INSERT, UPDATE, DELETE ON TABLES TO {box.app_url.username}")
        box.url = first.set(username=role, password=password)
        yield box
    finally:
        box.url = first
        for last in (f"REASSIGN OWNED BY {role} TO CURRENT_USER", f"DROP OWNED BY {role}",
                     f"DROP ROLE {role}"):
            box.sql(last)


@pytest.mark.parametrize("save", ["save", "private"])
def test_13_an_owner_that_row_security_binds(bound_owner, save) -> None:
    _a_new_entry_stops_it(bound_owner, save)
    # The next release passes: the entry is an old one now.
    assert "old entries yes" in bound_owner.release("off")


def test_14_a_restart_says_the_alarm_and_goes_on(box) -> None:
    box.release("off")
    # A stop that is lost, and one entry: the restart repairs the one, and says the other.
    out = box.run("off", "read", "before", "lose", "on_again", "save", "after", phase="all")
    assert "AROH-CHANGE-RECORD state=alarm" in out and WRONG in out
    planted = box.rows()
    assert planted and box.state() == OFF
    for _ in range(2):  # each restart says it
        assert WRONG in box.run("off", "read", "before", "after", phase="all")
    _acts(box.member(box.a), "a")
    assert box.rows() == planted
    # A release stops all the same, and so does a run that gives no phase.
    for phase in ("build", ""):
        out = box.run("off", "read", "before", "after", ok=False, phase=phase)
        assert WRONG in out and "state=alarm" not in out


def test_14_a_restart_with_nothing_wrong_says_no_alarm(box) -> None:
    box.release("off")
    assert "alarm" not in box.run("off", "read", "before", "after", phase="all")


def test_a_step_that_fails_to_answer_is_not_an_empty_database(box) -> None:
    """A database that is gone stops the script, and it never reads as "no table"."""
    gone = box.url.database
    box.url = box.url.set(database=f"{gone}_{uuid.uuid4().hex[:6]}")
    assert "the database does not answer" in box.run("off", "read", "before", ok=False)
