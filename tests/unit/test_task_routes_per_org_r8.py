"""R8 - the task routes name the bound org on three member tables (H-312b).

The fault this fences. Ten statements in ``gateway/routes/tasks`` named the
member only (``WHERE user_id = :uid``): the day state of the Calendar, the
rollover log and the connected task accounts. Under the owner role RLS does not
apply, so a member of two organizations read and changed the rows of the other
one too. Each statement now also names ``settings._BOUND_ORG``, and each INSERT
names the org. Migration 515 puts ``organization_id`` on the numbered ladder
for the three tables.

The route halves run the REAL functions on the phase-4 catalog of
``test_h3_rls_promotion_rehearsal.py``, with two organizations. The owner half
points the shared engine at the SUPERUSER, which bypasses RLS as the owner role
of production does, so only the statement keeps the other org out. The RLS half
runs as the non-privileged ``acb_app_h3rls`` role. A hermetic fake would agree
with any SQL it is handed.

The key of ``calendar_day_state`` is ``(organization_id, user_id, day)`` (task
3915, migration 932). Before it, one address held one row for each day across
its orgs, and a save in the second org was lost.

The replay half runs the body of 515 and of 932 in a scratch schema, in a
transaction that rolls back, on a fresh connection with no tenant bound. A bound
tenant would fill the old rows through the column default and hide the backfill.
"""
from __future__ import annotations

import contextlib
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, release_tenant, tenant_session
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool

# The two-org phase-4 fixture and its DB gate. Used by name for injection.
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.r8_roles import member_in_tx, rows_in_org
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

# ⚠️ Every test here needs the real database. Without this gate the suite
# ERRORS where no ladder URL is set (the deploy run), and the deploy stops.
pytestmark = _DB_GATE

psycopg = pytest.importorskip("psycopg")

_ROOT = Path(__file__).resolve().parents[2]

#: The day of org A, and the next day for org B. A read of the other org's day
#: then answers nothing, and not the row of the reader.
DAY_A = date(2031, 3, 10)
DAY_B = DAY_A + timedelta(days=1)
DAY_NEW = DAY_A + timedelta(days=2)

_TABLES = ("calendar_day_state", "calendar_rollover_log", "task_accounts")


def _address() -> str:
    return f"two.orgs.{uuid.uuid4().hex[:8]}@h312b.test"


@pytest.fixture
def db(promoted):  # noqa: F811 - a fixture
    """The promoted catalog, with this module's member rows removed after."""
    made: list[str] = []
    promoted.made = made
    yield promoted
    with promoted.admin_engine.begin() as c:
        for email in made:
            for table in _TABLES:
                c.execute(text(f"DELETE FROM {table} WHERE user_id = :u"), {"u": email})


@contextlib.contextmanager
def _tenant(org: str):
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


@contextlib.asynccontextmanager
async def _as_owner(ns, org: str):
    """Bind ``org``, and point the shared engine at the SUPERUSER. It bypasses
    RLS, as the owner role of production does, so only the statement filters."""
    with _tenant(org):
        async with tenant_engine_scope(
                ns.admin_engine.url.render_as_string(hide_password=False)):
            yield


@contextlib.asynccontextmanager
async def _as_member(ns, org: str):
    """Bind ``org`` as the non-privileged app role, under FORCE RLS."""
    with _tenant(org):
        async with tenant_engine_scope(
                ns.app_url.render_as_string(hide_password=False)):
            yield


def _user(email: str) -> SimpleNamespace:
    return SimpleNamespace(email=email)


def _plan_json(tag: str) -> str:
    """A fresh stored plan, in the shape that ``_store_pending_plan`` writes."""
    from gateway.routes.tasks.calendar import DayPlan

    plan = DayPlan(blocks=[], unplaced=[], used_mins=0, capacity_mins=60, notes=tag)
    return json.dumps({"kind": "plan", "at": datetime.now(UTC).isoformat(),
                       "plan": plan.model_dump()})


def _seed_day(c, *, email: str, org: str, day: date, one: str, seed: str,
              tag: str) -> None:
    c.execute(text(
        "INSERT INTO calendar_day_state (user_id, day, one_thing_id, seed_ids, "
        "pending_plan, organization_id) VALUES (:u, :d, CAST(:one AS uuid), "
        "CAST(:seeds AS jsonb), CAST(:p AS jsonb), CAST(:o AS uuid))"),
        {"u": email, "d": day, "one": one, "seeds": json.dumps([seed]),
         "p": _plan_json(tag), "o": org})


def _day_rows(ns, email: str) -> list[tuple]:
    """Each day row of ``email``, as the superuser sees it, ordered by day."""
    with ns.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT day, organization_id::text, one_thing_id::text, seed_ids, "
            "pending_plan->'plan'->>'notes' FROM calendar_day_state "
            "WHERE user_id = :u ORDER BY day"), {"u": email}).all()
    return [tuple(r) for r in rows]


# ── The day state: the reads ────────────────────────────────────────────────


async def test_the_day_state_reads_return_only_the_bound_orgs_row_under_the_owner_role(
        db) -> None:
    """Org A holds DAY_A and org B holds DAY_B. Under the owner role RLS does
    not help, so only the statement keeps the row of the other org out. Each
    negative read has a positive twin: a broken statement also reads nothing."""
    from gateway.routes.tasks.calendar import _one_thing_for, get_day_state

    email = _address()
    db.made.append(email)
    one_a, one_b = str(uuid.uuid4()), str(uuid.uuid4())
    seed_a, seed_b = str(uuid.uuid4()), str(uuid.uuid4())
    with db.admin_engine.begin() as c:
        _seed_day(c, email=email, org=db.org_a, day=DAY_A, one=one_a, seed=seed_a,
                  tag="plan-orga")
        _seed_day(c, email=email, org=db.org_b, day=DAY_B, one=one_b, seed=seed_b,
                  tag="plan-orgb")

    async with _as_owner(db, db.org_b):
        async with tenant_session() as s:
            b_on_a = await _one_thing_for(s, email, DAY_A)
            b_on_b = await _one_thing_for(s, email, DAY_B)
        state_b_on_a = await get_day_state(DAY_A.isoformat(), _user(email))
        state_b_on_b = await get_day_state(DAY_B.isoformat(), _user(email))
    async with _as_owner(db, db.org_a):
        async with tenant_session() as s:
            a_on_a = await _one_thing_for(s, email, DAY_A)
            a_on_b = await _one_thing_for(s, email, DAY_B)
        state_a_on_a = await get_day_state(DAY_A.isoformat(), _user(email))

    assert (b_on_a, b_on_b) == (None, one_b)
    assert (a_on_a, a_on_b) == (one_a, None)
    assert (state_b_on_a.one_thing_id, state_b_on_a.seed_ids) == (None, [])
    assert (state_b_on_b.one_thing_id, state_b_on_b.seed_ids) == (one_b, [seed_b])
    assert (state_a_on_a.one_thing_id, state_a_on_a.seed_ids) == (one_a, [seed_a])


async def test_a_pending_plan_is_taken_only_in_its_own_org_under_the_owner_role(
        db) -> None:
    """``_take_pending_plan`` reads the plan and clears it. In org B it must
    neither return nor clear the plan of org A."""
    from gateway.routes.tasks.calendar import _take_pending_plan

    email = _address()
    db.made.append(email)
    with db.admin_engine.begin() as c:
        _seed_day(c, email=email, org=db.org_a, day=DAY_A, one=str(uuid.uuid4()),
                  seed=str(uuid.uuid4()), tag="plan-orga")
        _seed_day(c, email=email, org=db.org_b, day=DAY_B, one=str(uuid.uuid4()),
                  seed=str(uuid.uuid4()), tag="plan-orgb")
    now = datetime.now(UTC)

    async with _as_owner(db, db.org_b), tenant_session() as s:
        b_on_a = await _take_pending_plan(s, email, DAY_A, "plan", now)
        b_on_b = await _take_pending_plan(s, email, DAY_B, "plan", now)
    # Org A's plan is still there: the org-B take neither read nor cleared it.
    assert [r[4] for r in _day_rows(db, email)] == ["plan-orga", None]

    async with _as_owner(db, db.org_a), tenant_session() as s:
        a_on_a = await _take_pending_plan(s, email, DAY_A, "plan", now)

    assert b_on_a is None
    assert b_on_b is not None and b_on_b.notes == "plan-orgb"
    assert a_on_a is not None and a_on_a.notes == "plan-orga"
    assert [r[4] for r in _day_rows(db, email)] == [None, None]


async def test_a_take_leaves_the_plan_of_the_other_org_on_the_same_day(db) -> None:
    """Both orgs hold a plan on DAY_A. The take in org B returns and clears the
    plan of org B only. Under the owner role only the org filter of the UPDATE
    keeps it off the row of org A."""
    from gateway.routes.tasks.calendar import _take_pending_plan

    email = _address()
    db.made.append(email)
    with db.admin_engine.begin() as c:
        for org, tag in ((db.org_a, "plan-orga"), (db.org_b, "plan-orgb")):
            _seed_day(c, email=email, org=org, day=DAY_A, one=str(uuid.uuid4()),
                      seed=str(uuid.uuid4()), tag=tag)

    async with _as_owner(db, db.org_b), tenant_session() as s:
        taken = await _take_pending_plan(s, email, DAY_A, "plan", datetime.now(UTC))

    assert taken is not None and taken.notes == "plan-orgb"
    assert {r[1]: r[4] for r in _day_rows(db, email)} == {
        db.org_a: "plan-orga", db.org_b: None}


# ── The day state: the writes ───────────────────────────────────────────────


async def test_a_save_of_a_day_that_another_org_holds_makes_its_own_row(db) -> None:
    """Org A holds DAY_A. A save of DAY_A in org B makes the row of org B, and
    the row of org A stays as it was. Before H-312b the two UPDATEs named the
    member only, so under the owner role they overwrote it. Before the key of
    task 3915 the save of org B was lost, and the route answered the empty day."""
    from gateway.routes.tasks.calendar import DayStatePatch, put_day_state

    email = _address()
    db.made.append(email)
    one_a, seed_a = str(uuid.uuid4()), str(uuid.uuid4())
    one_b, seed_b = str(uuid.uuid4()), str(uuid.uuid4())
    with db.admin_engine.begin() as c:
        _seed_day(c, email=email, org=db.org_a, day=DAY_A, one=one_a, seed=seed_a,
                  tag="plan-orga")

    async with _as_owner(db, db.org_b):
        echoed = await put_day_state(
            DayStatePatch(day=DAY_A.isoformat(), one_thing_id=one_b, seed_ids=[seed_b]),
            _user(email))

    assert (echoed.one_thing_id, echoed.seed_ids) == (one_b, [seed_b])
    rows = _day_rows(db, email)
    assert len(rows) == 2
    assert {r[1]: r for r in rows} == {
        db.org_a: (DAY_A, db.org_a, one_a, [seed_a], "plan-orga"),
        db.org_b: (DAY_A, db.org_b, one_b, [seed_b], None)}


async def test_a_save_of_a_free_day_writes_a_row_of_the_bound_org(db) -> None:
    """The positive twin: on a day that no org holds, the save of org B makes
    org B's row, with the org named by the INSERT, and the echo reads it."""
    from gateway.routes.tasks.calendar import DayStatePatch, put_day_state

    email = _address()
    db.made.append(email)
    one_b, seed_b = str(uuid.uuid4()), str(uuid.uuid4())
    async with _as_owner(db, db.org_b):
        echoed = await put_day_state(
            DayStatePatch(day=DAY_NEW.isoformat(), one_thing_id=one_b,
                          seed_ids=[seed_b]),
            _user(email))

    assert (echoed.one_thing_id, echoed.seed_ids) == (one_b, [seed_b])
    assert _day_rows(db, email) == [(DAY_NEW, db.org_b, one_b, [seed_b], None)]


async def test_a_pending_plan_store_never_writes_the_row_of_another_org(db) -> None:
    """``_store_pending_plan`` inserts the bare row with DO NOTHING, and then
    updates the row of the bound org. Org A holds DAY_A, and org B holds DAY_B.
    The store of org B leaves the row of org A as it was, and it makes its own
    row on DAY_A and on DAY_NEW. It rewrites the plan of its own DAY_B and keeps
    the rest of that row.
    Under the owner role only the org filter of the UPDATE keeps org B off the
    row of org A."""
    from gateway.routes.tasks.calendar import DayPlan, _store_pending_plan

    email = _address()
    db.made.append(email)
    with db.admin_engine.begin() as c:
        _seed_day(c, email=email, org=db.org_a, day=DAY_A, one=str(uuid.uuid4()),
                  seed=str(uuid.uuid4()), tag="plan-orga")
        _seed_day(c, email=email, org=db.org_b, day=DAY_B, one=str(uuid.uuid4()),
                  seed=str(uuid.uuid4()), tag="plan-orgb-old")
    before = _day_rows(db, email)
    plan = DayPlan(blocks=[], unplaced=[], used_mins=0, capacity_mins=60,
                   notes="plan-orgb")
    now = datetime.now(UTC)

    async with _as_owner(db, db.org_b), tenant_session() as s:
        for day in (DAY_A, DAY_B, DAY_NEW):
            await _store_pending_plan(s, email, day, "plan", plan, now)

    rows = _day_rows(db, email)
    assert [r for r in rows if r[1] == db.org_a] == [before[0]]
    of_b = [r for r in rows if r[1] == db.org_b]
    assert of_b[1][:4] == before[1][:4]
    assert [(r[0], r[4]) for r in of_b] == [
        (DAY_A, "plan-orgb"), (DAY_B, "plan-orgb"), (DAY_NEW, "plan-orgb")]


@pytest.mark.parametrize("role", [_as_owner, _as_member], ids=["owner role", "app role"])
async def test_each_org_saves_and_reads_its_own_row_of_the_same_day(db, role) -> None:
    """Task 3915. Org A holds DAY_A. A save and a plan store of DAY_A in org B
    make org B's own row, and the row of org A stays. Then each org reads its
    own row back."""
    from gateway.routes.tasks.calendar import (
        DayPlan,
        DayStatePatch,
        _store_pending_plan,
        get_day_state,
        put_day_state,
    )

    email = _address()
    db.made.append(email)
    saved = {}
    for org, tag in ((db.org_a, "plan-orga"), (db.org_b, "plan-orgb")):
        one, seed = str(uuid.uuid4()), str(uuid.uuid4())
        plan = DayPlan(blocks=[], unplaced=[], used_mins=0, capacity_mins=60, notes=tag)
        async with role(db, org):
            # The store comes first in org B, so each INSERT makes a row once.
            if org == db.org_b:
                async with tenant_session() as s:
                    await _store_pending_plan(s, email, DAY_A, "plan", plan, datetime.now(UTC))
            for _ in range(2):  # the second save meets the row of its own org
                echoed = await put_day_state(
                    DayStatePatch(day=DAY_A.isoformat(), one_thing_id=one, seed_ids=[seed]),
                    _user(email))
            async with tenant_session() as s:
                await _store_pending_plan(s, email, DAY_A, "plan", plan, datetime.now(UTC))
        assert (echoed.one_thing_id, echoed.seed_ids) == (one, [seed])
        saved[org] = (DAY_A, org, one, [seed], tag)

    rows = _day_rows(db, email)
    assert len(rows) == 2
    assert {r[1]: r for r in rows} == saved
    for org, (_day, _org, one, seeds, _tag) in saved.items():
        async with role(db, org):
            state = await get_day_state(DAY_A.isoformat(), _user(email))
        assert (state.one_thing_id, state.seed_ids) == (one, seeds)


async def test_the_writes_hold_under_force_rls_as_the_app_role(db) -> None:
    """The same writes as the non-privileged role. Each save stamps its own
    org. Org A holds DAY_A. In org B, a save of DAY_A and a plan store on DAY_A
    make org B's own row. The store also rewrites the plan of org B's own DAY_B
    and makes org B's row on DAY_NEW. The row of org A stays as it was."""
    from gateway.routes.tasks.calendar import (
        DayPlan,
        DayStatePatch,
        _store_pending_plan,
        put_day_state,
    )

    email = _address()
    db.made.append(email)
    one_a, one_b, one_c = (str(uuid.uuid4()) for _ in range(3))
    async with _as_member(db, db.org_a):
        await put_day_state(DayStatePatch(day=DAY_A.isoformat(), one_thing_id=one_a),
                            _user(email))
    async with _as_member(db, db.org_b):
        await put_day_state(DayStatePatch(day=DAY_B.isoformat(), one_thing_id=one_b),
                            _user(email))
    before = _day_rows(db, email)
    async with _as_member(db, db.org_b):
        echoed = await put_day_state(
            DayStatePatch(day=DAY_A.isoformat(), one_thing_id=one_c),
            _user(email))
    plan = DayPlan(blocks=[], unplaced=[], used_mins=0, capacity_mins=60,
                   notes="plan-orgb")
    async with _as_member(db, db.org_b), tenant_session() as s:
        for day in (DAY_A, DAY_B, DAY_NEW):
            await _store_pending_plan(s, email, day, "plan", plan, datetime.now(UTC))

    assert before == [(DAY_A, db.org_a, one_a, [], None),
                      (DAY_B, db.org_b, one_b, [], None)]
    assert (echoed.one_thing_id, echoed.seed_ids) == (one_c, [])
    rows = _day_rows(db, email)
    assert [r for r in rows if r[1] == db.org_a] == [before[0]]
    assert [r for r in rows if r[1] == db.org_b] == [
        (DAY_A, db.org_b, one_c, [], "plan-orgb"),
        (DAY_B, db.org_b, one_b, [], "plan-orgb"),
        (DAY_NEW, db.org_b, None, [], "plan-orgb"),
    ]


# ── The rollover log ────────────────────────────────────────────────────────


async def test_the_rollover_log_reads_only_the_bound_orgs_rows_under_the_owner_role(
        db) -> None:
    from gateway.routes.tasks.calendar import rollover_log

    email = _address()
    db.made.append(email)
    with db.admin_engine.begin() as c:
        for org, tag in ((db.org_a, "moved-orga"), (db.org_b, "moved-orgb")):
            c.execute(text(
                "INSERT INTO calendar_rollover_log (user_id, item_id, title, "
                "rolled_from, organization_id) VALUES (:u, CAST(:i AS uuid), :t, "
                "now() - interval '1 day', CAST(:o AS uuid))"),
                {"u": email, "i": str(uuid.uuid4()), "t": tag, "o": org})

    async with _as_owner(db, db.org_b):
        log_b = await rollover_log(limit=30, user=_user(email))
    async with _as_owner(db, db.org_a):
        log_a = await rollover_log(limit=30, user=_user(email))

    assert [r["title"] for r in log_b] == ["moved-orgb"]
    assert [r["title"] for r in log_a] == ["moved-orga"]


# ── The connected task accounts ─────────────────────────────────────────────


def _seed_account(c, *, email: str, org: str, tag: str) -> str:
    account_id = str(uuid.uuid4())
    c.execute(text(
        "INSERT INTO task_accounts (id, user_id, provider, workspace_id, label, "
        "credentials_encrypted, schema_cache, organization_id) VALUES "
        "(CAST(:id AS uuid), :u, 'clickup', :ws, :label, '', "
        "CAST(:cache AS jsonb), CAST(:o AS uuid))"),
        {"id": account_id, "u": email, "ws": f"ws-{tag}", "label": f"label-{tag}",
         "cache": json.dumps({"members": [
             {"name": f"Person {tag}", "provider_user_id": f"pid-{tag}"}]}),
         "o": org})
    return account_id


async def test_the_three_account_reads_return_only_the_bound_orgs_rows_under_the_owner_role(
        db, monkeypatch) -> None:
    """``task_accounts`` is UNIQUE on ``(user_id, provider, workspace_id)``, so
    each org gets its own workspace. Org A's row goes in first, so a read that
    drops the org filter would most likely find it."""
    from gateway.routes.tasks import people as people_mod
    from gateway.routes.tasks.ai import _clarify_accounts, _enrich_people
    from gateway.routes.tasks.capture_email import _find_pm_account_for_person

    async def _no_directory(_db) -> list:
        # The people directory wins over the account members when it is not
        # empty, and the seeded owner of the fixture has a directory row.
        return []

    monkeypatch.setattr(people_mod, "fetch_people_for_clarify", _no_directory)
    email = _address()
    db.made.append(email)
    with db.admin_engine.begin() as c:
        acct_a = _seed_account(c, email=email, org=db.org_a, tag="orga")
        acct_b = _seed_account(c, email=email, org=db.org_b, tag="orgb")

    async def _reads(org: str) -> tuple:
        async with _as_owner(db, org), tenant_session() as s:
            accounts = await _clarify_accounts(s, email)
            people = await _enrich_people(s, email)
            find_a = await _find_pm_account_for_person(s, email, {"name": "Person orga"})
            find_b = await _find_pm_account_for_person(s, email, {"name": "Person orgb"})
        return ([(str(a.id), a.label) for a in accounts],
                [p["name"] for p in people],
                find_a and find_a[0], find_b and find_b[0])

    assert await _reads(db.org_b) == (
        [(acct_b, "label-orgb")], ["Person orgb"], None, acct_b)
    assert await _reads(db.org_a) == (
        [(acct_a, "label-orga")], ["Person orga"], acct_a, None)


# ── The two migrations, replayed in a scratch schema ────────────────────────

_BACKFILL = "$h312b_backfill$"  # migration 515
_REKEY = "$h312c_rekey$"        # migration 932


def _migration(marker: str) -> Path:
    """One migration, found by content, never by number (R1)."""
    hits = [p for p in sorted((_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql"))
            if marker in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0]


def _body(marker: str = _BACKFILL) -> str:
    """The file without its own BEGIN and COMMIT, so a test can roll it back."""
    lines = _migration(marker).read_text(encoding="utf-8").splitlines()
    kept = [ln for ln in lines if ln.strip() not in ("BEGIN;", "COMMIT;")]
    assert len(kept) == len(lines) - 2, f"{marker} lost its one transaction"
    return "\n".join(kept)


_PRE_TENANCY = """
CREATE TABLE organization (id UUID PRIMARY KEY);
CREATE TABLE app_user (email TEXT, organization_id UUID);
CREATE TABLE calendar_day_state (
    user_id TEXT NOT NULL, day DATE NOT NULL, one_thing_id UUID,
    PRIMARY KEY (user_id, day));
CREATE TABLE calendar_rollover_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id TEXT NOT NULL,
    item_id UUID NOT NULL DEFAULT gen_random_uuid(), title TEXT);
CREATE TABLE task_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'clickup',
    workspace_id TEXT NOT NULL DEFAULT gen_random_uuid()::text);
"""


@contextlib.contextmanager
def _scratch(ns):
    """A fresh connection (no tenant GUC at all) in a transaction that rolls
    back, with ``search_path`` on a new schema. The migration's unqualified
    names then reach the scratch tables, and the real catalog stays as it is.
    Yields the connection, the list of the notices it raised, and the schema."""
    schema = f"h312b_{uuid.uuid4().hex[:8]}"
    eng = create_engine(ns.admin_engine.url, poolclass=NullPool)
    conn = eng.connect()
    raw = conn.connection.dbapi_connection
    notices: list[tuple[str, str]] = []

    def _on_notice(diag) -> None:
        notices.append((diag.severity_nonlocalized or diag.severity,
                        diag.message_primary or ""))

    raw.add_notice_handler(_on_notice)
    trans = conn.begin()
    try:
        assert conn.execute(text(
            "SELECT current_setting('app.tenant_id', true)")).scalar() is None
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        conn.execute(text(f"SET LOCAL search_path = {schema}"))
        yield conn, notices, schema
    finally:
        trans.rollback()
        raw.remove_notice_handler(_on_notice)
        conn.close()
        eng.dispose()


def _run(conn, sql: str) -> None:
    with conn.connection.dbapi_connection.cursor() as cur:
        cur.execute(sql)


def _orgs_of(conn, table: str) -> dict[str, str | None]:
    rows = conn.execute(text(
        f"SELECT user_id, organization_id::text FROM {table}")).all()
    return {r[0]: r[1] for r in rows}


def _seed_old_rows(conn, addresses: list[str]) -> None:
    for addr in addresses:
        conn.execute(text(
            "INSERT INTO calendar_day_state (user_id, day) VALUES (:u, :d)"),
            {"u": addr, "d": DAY_A})
        conn.execute(text(
            "INSERT INTO calendar_rollover_log (user_id, title) VALUES (:u, 't')"),
            {"u": addr})
        conn.execute(text("INSERT INTO task_accounts (user_id) VALUES (:u)"),
                     {"u": addr})


def _warnings(notices: list[tuple[str, str]]) -> list[str]:
    return [m for sev, m in notices if sev == "WARNING"]


def test_515_tenants_old_rows_from_app_user_and_leaves_the_rest_null(db) -> None:
    """Two orgs, a fresh ladder shape (no column). An address that `app_user`
    holds in one org gives its rows to that org, in any case and with spaces.
    An address in two orgs, and an address that no member has, stay NULL, and
    the WARNING says so for each table. A second run changes nothing."""
    o1, o2 = str(uuid.uuid4()), str(uuid.uuid4())
    with _scratch(db) as (conn, notices, _schema):
        _run(conn, _PRE_TENANCY)
        conn.execute(text("INSERT INTO organization (id) VALUES "
                          "(CAST(:a AS uuid)), (CAST(:b AS uuid))"), {"a": o1, "b": o2})
        for email, org in (("a@h312b.test", o1), (" B@H312B.test", o2),
                           ("two@h312b.test", o1), ("two@h312b.test", o2)):
            conn.execute(text("INSERT INTO app_user (email, organization_id) "
                              "VALUES (:e, CAST(:o AS uuid))"), {"e": email, "o": org})
        _seed_old_rows(conn, ["A@h312b.test", "b@h312b.test ", "two@h312b.test",
                              "ghost@h312b.test"])

        _run(conn, _body())
        expected = {"A@h312b.test": o1, "b@h312b.test ": o2,
                    "two@h312b.test": None, "ghost@h312b.test": None}
        for table in _TABLES:
            assert _orgs_of(conn, table) == expected, table
        first = _warnings(notices)
        assert len(first) == 3
        for table, warning in zip(_TABLES, first, strict=True):
            assert warning.startswith(f"515: {table} has 2 row(s)"), warning

        _run(conn, _body())
        for table in _TABLES:
            assert _orgs_of(conn, table) == expected, table

        # The column: nullable, the tenant default, and one cascade to the org.
        for table in _TABLES:
            null_ok, default = conn.execute(text(
                "SELECT NOT a.attnotnull, pg_get_expr(d.adbin, d.adrelid) "
                "FROM pg_attribute a LEFT JOIN pg_attrdef d "
                "  ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
                "WHERE a.attrelid = CAST(:t AS regclass) "
                "AND a.attname = 'organization_id'"), {"t": table}).one()
            assert null_ok, table
            assert "current_setting('app.tenant_id'" in default, default
            fks = conn.execute(text(
                "SELECT confdeltype FROM pg_constraint "
                "WHERE conrelid = CAST(:t AS regclass) AND contype = 'f'"),
                {"t": table}).scalars().all()
            assert fks == ["c"], (table, fks)


def test_515_gives_each_other_row_to_the_only_org(db) -> None:
    o1 = str(uuid.uuid4())
    with _scratch(db) as (conn, notices, _schema):
        _run(conn, _PRE_TENANCY)
        conn.execute(text("INSERT INTO organization (id) VALUES (CAST(:a AS uuid))"),
                     {"a": o1})
        conn.execute(text("INSERT INTO app_user (email, organization_id) "
                          "VALUES ('a@h312b.test', CAST(:o AS uuid))"), {"o": o1})
        _seed_old_rows(conn, ["a@h312b.test", "ghost@h312b.test"])

        _run(conn, _body())

        for table in _TABLES:
            assert _orgs_of(conn, table) == {
                "a@h312b.test": o1, "ghost@h312b.test": o1}, table
        assert _warnings(notices) == []


_PROD_SHAPE = """
CREATE TABLE organization (id UUID PRIMARY KEY);
CREATE TABLE app_user (email TEXT, organization_id UUID NOT NULL);
ALTER TABLE app_user ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_user FORCE ROW LEVEL SECURITY;
CREATE POLICY app_user_tenant_isolation ON app_user
    USING (organization_id = current_setting('app.tenant_id', true)::uuid);
CREATE TABLE calendar_day_state (
    user_id TEXT NOT NULL, day DATE NOT NULL,
    organization_id UUID NOT NULL
        DEFAULT current_setting('app.tenant_id', true)::uuid,
    PRIMARY KEY (user_id, day));
CREATE TABLE calendar_rollover_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id TEXT NOT NULL,
    item_id UUID NOT NULL DEFAULT gen_random_uuid(), title TEXT,
    organization_id UUID NOT NULL
        DEFAULT current_setting('app.tenant_id', true)::uuid);
CREATE TABLE task_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'clickup',
    workspace_id TEXT NOT NULL DEFAULT gen_random_uuid()::text,
    organization_id UUID NOT NULL
        DEFAULT current_setting('app.tenant_id', true)::uuid);
"""


def test_515_on_the_production_shape_changes_nothing(db) -> None:
    """Production: the column is there, NOT NULL, with its named foreign key,
    and RLS is forced. The deploy runs the file as an owner that RLS binds,
    with no tenant. The file changes no row and adds no second foreign key."""
    o1, o2 = str(uuid.uuid4()), str(uuid.uuid4())
    role = f"h312b_owner_{uuid.uuid4().hex[:8]}"
    with _scratch(db) as (conn, notices, schema):
        _run(conn, _PROD_SHAPE)
        conn.execute(text("INSERT INTO organization (id) VALUES "
                          "(CAST(:a AS uuid)), (CAST(:b AS uuid))"), {"a": o1, "b": o2})
        conn.execute(text(f"CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS"))
        member_in_tx(conn, role)  # Cloud SQL: alter the table after OWNER TO (5379)
        conn.execute(text(f"GRANT USAGE ON SCHEMA {schema} TO {role}"))
        conn.execute(text(f"GRANT SELECT, REFERENCES ON organization TO {role}"))
        conn.execute(text(f"GRANT SELECT ON app_user TO {role}"))
        for i, table in enumerate(_TABLES):
            conn.execute(text(
                f"ALTER TABLE {table} ADD CONSTRAINT {table}_org_fk FOREIGN KEY "
                "(organization_id) REFERENCES organization (id) ON DELETE CASCADE"))
            # The rows go in before RLS: a login that is not a superuser
            # (Cloud SQL) could not write them with no tenant after it.
            for j, org in enumerate((o1, o2)):
                cols, vals = "user_id, organization_id", ":u, CAST(:o AS uuid)"
                params: dict[str, object] = {"u": f"m{i}{j}@h312b.test", "o": org}
                if table == "calendar_day_state":
                    cols, vals = f"{cols}, day", f"{vals}, :d"
                    params["d"] = DAY_A
                conn.execute(text(f"INSERT INTO {table} ({cols}) VALUES ({vals})"),
                             params)
            conn.execute(text(f"ALTER TABLE {table} OWNER TO {role}"))
            conn.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
            conn.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
            conn.execute(text(
                f"CREATE POLICY {table}_tenant_isolation ON {table} USING "
                "(organization_id = current_setting('app.tenant_id', true)::uuid) "
                "WITH CHECK "
                "(organization_id = current_setting('app.tenant_id', true)::uuid)"))

        def _fks(table: str) -> int:
            return conn.execute(text(
                "SELECT count(*) FROM pg_constraint "
                "WHERE conrelid = CAST(:t AS regclass) AND contype = 'f'"),
                {"t": table}).scalar()

        def _seen(table: str) -> dict:
            # FORCE RLS binds a login that is not a superuser, so read each
            # org with its tenant bound. A row in no org of the two is lost
            # here, and then the state differs, as it should.
            return {r[0]: r[1] for org in (o1, o2) for r in rows_in_org(
                conn, org, f"SELECT user_id, organization_id::text FROM {table} "
                "WHERE organization_id = CAST(:org AS uuid)")}

        # The rows before the run are the rows the test wrote. A read with a
        # bound tenant here would leave app.tenant_id at '' and not unset, so
        # the run would not be "no tenant" (task 5379).
        before = {t: ({f"m{i}{j}@h312b.test": org for j, org in enumerate((o1, o2))},
                      _fks(t)) for i, t in enumerate(_TABLES)}
        conn.execute(text(f"SET LOCAL ROLE {role}"))
        _run(conn, _body())
        _run(conn, _body())
        conn.execute(text("RESET ROLE"))

        assert {t: (_seen(t), _fks(t)) for t in _TABLES} == before
        assert all(fk_count == 1 for _rows, fk_count in before.values())
        assert all(len(rows) == 2 for rows, _fk in before.values())
        assert _warnings(notices) == []


# ── Migration 932, the key of each organization (task 3915) ─────────────────

_NEW_KEY = ("calendar_day_state_org_user_day_pkey",
            "PRIMARY KEY (organization_id, user_id, day)")
#: Migration 92 renamed the table, and a rename keeps the name of the key.
_OLD_KEY = ("gtd_day_state_pkey", "PRIMARY KEY (user_id, day)")

_OLD_DAY_STATE = """
CREATE TABLE calendar_day_state (
    user_id TEXT NOT NULL, day DATE NOT NULL, one_thing_id UUID,
    organization_id UUID DEFAULT current_setting('app.tenant_id', true)::uuid,
    CONSTRAINT gtd_day_state_pkey PRIMARY KEY (user_id, day));
"""


def _key_of(conn) -> tuple[str, str]:
    return tuple(conn.execute(text(
        "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid = 'calendar_day_state'::regclass AND contype = 'p'")).one())


def _add_day(conn, user: str, org: str | None) -> None:
    conn.execute(text(
        "INSERT INTO calendar_day_state (user_id, day, organization_id) "
        "VALUES (:u, :d, CAST(:o AS uuid))"), {"u": user, "d": DAY_A, "o": org})


def _all_days(conn) -> list[tuple]:
    return [tuple(r) for r in conn.execute(text(
        "SELECT user_id, day, organization_id::text FROM calendar_day_state "
        "ORDER BY user_id, organization_id"))]


def test_the_ladder_keys_the_day_state_by_organization(db) -> None:
    """The real catalog, after each numbered file and the generated phases."""
    with db.admin_engine.connect() as conn:
        assert _key_of(conn) == _NEW_KEY


def test_932_moves_the_key_keeps_each_row_and_runs_twice(db) -> None:
    o1, o2 = sorted((str(uuid.uuid4()), str(uuid.uuid4())))
    with _scratch(db) as (conn, _notices, _schema):
        _run(conn, _OLD_DAY_STATE)
        _add_day(conn, "a@h312c.test", o1)
        _add_day(conn, "b@h312c.test", o2)
        before = _all_days(conn)
        assert _key_of(conn) == _OLD_KEY

        for _ in range(2):
            _run(conn, _body(_REKEY))
            assert _key_of(conn) == _NEW_KEY
            assert _all_days(conn) == before
        # The file sets its own limit, so it never waits long for the lock.
        assert conn.execute(text("SHOW lock_timeout")).scalar() == "5s"

        # The second organization of one member now holds the same day.
        _add_day(conn, "a@h312c.test", o2)
        assert len(_all_days(conn)) == 3
        with pytest.raises(IntegrityError), conn.begin_nested():
            _add_day(conn, "a@h312c.test", o2)


@pytest.mark.parametrize("forced_rls", [False, True], ids=["no RLS", "forced RLS"])
def test_932_refuses_a_row_with_no_organization(db, forced_rls: bool) -> None:
    """The file stops, and the old key and the row stay. Under FORCE RLS with no
    tenant the count of the file sees no row, and the ALTER TABLE refuses."""
    role = f"h312c_owner_{uuid.uuid4().hex[:8]}"
    with _scratch(db) as (conn, _notices, schema):
        _run(conn, _OLD_DAY_STATE)
        _add_day(conn, "ghost@h312c.test", None)
        if forced_rls:
            conn.execute(text(f"CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS"))
            member_in_tx(conn, role)  # Cloud SQL: alter the table after OWNER TO
            conn.execute(text(f"GRANT USAGE, CREATE ON SCHEMA {schema} TO {role}"))
            conn.execute(text(f"ALTER TABLE calendar_day_state OWNER TO {role}"))
            _run(conn, "ALTER TABLE calendar_day_state ENABLE ROW LEVEL SECURITY;"
                       "ALTER TABLE calendar_day_state FORCE ROW LEVEL SECURITY;"
                       "CREATE POLICY p ON calendar_day_state USING (organization_id = "
                       "current_setting('app.tenant_id', true)::uuid);")
        wanted = "contains null values" if forced_rls else "rows with no organization"
        with pytest.raises(psycopg.Error, match=wanted), conn.begin_nested():
            if forced_rls:
                conn.execute(text(f"SET LOCAL ROLE {role}"))
            _run(conn, _body(_REKEY))

        assert _key_of(conn) == _OLD_KEY
        if not forced_rls:
            assert _all_days(conn) == [("ghost@h312c.test", DAY_A, None)]


# ── The member purge (task 3916) ────────────────────────────────────────────


async def test_a_member_purge_keeps_the_task_accounts_of_the_other_org_under_the_owner_role(
        db) -> None:
    """The purge in org A counts and deletes the account of org A only. The
    statements are the ones that ``purge_member_rows`` runs."""
    from gateway.routes.admin.members import _PURGE_DELETES

    email = _address()
    db.made.append(email)
    with db.admin_engine.begin() as c:
        for org in (db.org_a, db.org_b):
            c.execute(text(
                "INSERT INTO task_accounts (user_id, provider, workspace_id, "
                "credentials_encrypted, organization_id) "
                "VALUES (:u, 'clickup', :w, '', CAST(:o AS uuid))"),
                {"u": email, "o": str(org), "w": f"ws-{org}"})
    [rows] = [r for r in _PURGE_DELETES if r.table == "task_accounts"]

    async with _as_owner(db, db.org_a), tenant_session() as s:
        counted = (await s.execute(text(rows.count_sql), {"email": email})).scalar()
        deleted = (await s.execute(text(rows.delete_sql), {"email": email})).rowcount

    with db.admin_engine.connect() as c:
        left = c.execute(text(
            "SELECT organization_id::text FROM task_accounts WHERE user_id = :u"),
            {"u": email}).scalars().all()
    assert (counted, deleted) == (1, 1)
    assert left == [str(db.org_b)]
