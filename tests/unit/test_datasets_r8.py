"""R8: the dataset store (WS-DATA DATA-2a, task 5408).

Spec: ``project-docs/specs/datasets.md`` §4.4, §5.2 to §5.4 and §11.2.
Module: ``gateway/datasets/store.py``, the one writer. Migration:
``infra/postgres/<n>_data_sets.sql``, found by its content.

What this proves against a REAL Postgres (R8), as the NON-privileged role of
the phase-4 rehearsal (no superuser, no BYPASSRLS), with two organizations.
One case for each line of "done when" of §17.2:

1. the tables: FORCE RLS on both, the policy, and a second run of the
   migration that changes nothing;
2. a second org reads 0 rows: the handle of org A gives None to a member of
   org B, and a session of org B counts 0 rows in both tables;
3. a member purge (``members.purge_member_rows``) leaves 0 rows of the
   member, and the sets of another member stay;
4. a run that holds mail gets the fixed refusal and writes no row: the mail
   agent, a marked session and a run with no session;
5. set 21 of one member is refused, and the refusal names the oldest set;
6. the sweep of org A deletes the expired sets of A and no row of org B;
7. a disconnect (``connections.store.disconnect``) leaves 0 rows of its
   sets, and a set of a deleted connection reads None;
8. a reconnect under the same name reads none of the old sets: the connect
   writes a new consent id, and the read refuses the pinned old one;
9. a set of ``MAX_ROWS_PER_SET`` rows (200,000, above the owner's floor of
   100,000) is accepted, and one row more is refused with ``rows``.

Plus the read check: another member of the same org reads None, and a
revoked grant reads None. With the flag off, a write refuses with ``off``
and a read gives None.

Without the database the suite SKIPS, and the run reads green. A skip is not
a pass.

Mutations, each red here: drop ``member_email = :member`` from the read
(the other-member case). Drop the consent compare of ``_readable`` (case 8).
Drop the call of ``_drop_data_sets`` in ``connections.store.disconnect``
(case 7). Drop the purge call of ``members.purge_member_rows`` (case 3).
Drop the ``_holds_mail`` check (case 4). Drop the quota check (case 5).
DATA-2b: make ``_holds_mail`` read the ref's own session and not the bound
context (case 4, the ref of another session).
"""

from __future__ import annotations

import contextlib
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

# Task 5520: skip with no database, as the sibling R8 suites do. Without the
# gate, the module-scoped ``promoted`` fixture parses an empty URL and errors.
pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION_MARK = "CREATE TABLE IF NOT EXISTS data_sets ("
_TABLES = ("data_sets", "data_set_rows")
_TEMPLATE = "zoho_books"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_datasets_r8.py" in r8_lists.must_run()


def _migration() -> Path:
    hits = [p for p in sorted((_ROOT / "infra" / "postgres").glob("[0-9]*.sql"))
            if _MIGRATION_MARK in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0]


class _Caller:
    """The caller of the store: the org and the member of the run binding,
    and a permission check. ``ChatCaller`` of ``routes/api_connections`` has
    the same three fields."""

    def __init__(self, org: str, email: str, *, granted: bool = True) -> None:
        self.organization_id = org
        self.email = email
        self.granted = granted

    def has_permission(self, _perm: str) -> bool:
        return self.granted


def _run(thread: str | None = None, agent: str = "orchestrator") -> Any:
    from gateway.datasets.store import RunRef

    return RunRef(agent_name=agent, thread_id=thread or f"t-{uuid.uuid4().hex[:12]}",
                  run_id=f"r-{uuid.uuid4().hex[:8]}")


@contextlib.contextmanager
def _bound(run: Any, *, session: str | None = None) -> Any:
    """The artifact context that the executor binds for *run* (DATA-2b: the
    store reads the bound context, never the ref alone). *session* binds
    another session than the ref names."""
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    with artifact_context_scope():
        if run is not None:
            bind_artifact_context(session_id=session or run.thread_id,
                                  agent_name=run.agent_name, run_id=run.run_id)
        yield


def _dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


@pytest.fixture
def db(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The world with ``DATASETS_ORGS=*``. No set and no test connection is
    left before or after a test."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)

    def _clean() -> None:
        with promoted.admin_engine.begin() as c:
            c.execute(text("DELETE FROM data_sets"))
            c.execute(text(
                "DELETE FROM integration_connections WHERE provider = :p"),
                {"p": f"api:{_TEMPLATE}"})

    _clean()
    try:
        yield promoted
    finally:
        _clean()


async def _in(ns: Any, fn: Any, *args: Any, **kw: Any) -> Any:
    """Run one store call with the app role as the engine."""
    async with tenant_engine_scope(_dsn(ns)):
        return await fn(*args, **kw)


async def _in_session(ns: Any, org: str, fn: Any, *args: Any, **kw: Any) -> Any:
    """Run *fn(db, ...)* on a session bound to *org*, as the app role."""
    from acb_common.db import tenant_session

    async with tenant_engine_scope(_dsn(ns)), tenant_session(org) as s:
        return await fn(s, *args, **kw)


async def _connect(ns: Any, org: str) -> Any:
    """Connect the org's API template through the real writer. A second call
    is a reconnect under the same name: same row, new consent id."""
    from gateway.connections import store as connections
    from gateway.routes.api_connections import OWNING_APP

    return await _in_session(
        ns, org, connections.save_no_secret, org, f"api:{_TEMPLATE}", OWNING_APP,
        provider_meta={"grant": "use"}, connected_by="admin@data.test")


async def _new_set(ns: Any, caller: _Caller, cid: str | None = None, **kw: Any) -> Any:
    from gateway.datasets import store

    kind = "api" if cid else "file"
    run = kw.pop("run", None) or _run()
    with _bound(run, session=kw.pop("session", None)):
        return await _in(ns, store.create_data_set, caller, run,
                         source_kind=kind, connection_id=cid, op="list_invoices",
                         args={"status": "unpaid"},
                         columns=[{"name": "total", "type": "money"}], **kw)


async def _fill(ns: Any, caller: _Caller, handle: str, n: int, *, finish: bool = True) -> Any:
    from gateway.datasets import store

    result = await _in(ns, store.append_rows, caller, handle,
                       [{"i": i, "total": i * 10} for i in range(n)])
    if finish:
        await _in(ns, store.finish_set, caller, handle, "ready")
    return result


def _count(ns: Any, sql: str, **params: Any) -> int:
    with ns.admin_engine.connect() as c:
        return int(c.execute(text(sql), params).scalar() or 0)


def _rows_of(ns: Any, handle: str) -> int:
    return _count(ns, "SELECT count(*) FROM data_set_rows WHERE data_set_id = :h", h=handle)


def _sets_of(ns: Any, org: str, member: str | None = None) -> int:
    if member is None:
        return _count(ns, "SELECT count(*) FROM data_sets WHERE organization_id = CAST(:o AS uuid)",
                      o=org)
    return _count(ns, "SELECT count(*) FROM data_sets WHERE organization_id = CAST(:o AS uuid) "
                      "AND member_email = :m", o=org, m=member)


# ── 1. The tables ───────────────────────────────────────────────────────────


def test_1_the_tables_force_rls_with_the_tenant_policy(db) -> None:
    with db.admin_engine.connect() as c:
        for table in _TABLES:
            rls = c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE oid = to_regclass(:t)"), {"t": table}).first()
            policy = c.execute(text(
                "SELECT qual, with_check FROM pg_policies "
                "WHERE policyname <> 'r8_owner_parity' AND tablename = :t"), {"t": table}).first()
            assert tuple(rls) == (True, True), table
            assert "app.tenant_id" in policy.qual and "app.tenant_id" in policy.with_check
        fk = c.execute(text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = 'data_set_rows_set'")).scalar()
    assert "(organization_id, data_set_id)" in fk and "ON DELETE CASCADE" in fk


def test_1_the_migration_runs_twice(db) -> None:
    sql = _migration().read_text(encoding="utf-8")
    auto = db.admin_engine.execution_options(isolation_level="AUTOCOMMIT")
    with auto.connect() as c, c.connection.dbapi_connection.cursor() as cur:
        cur.execute(sql)
    test_1_the_tables_force_rls_with_the_tenant_policy(db)


# ── 2. A second org reads 0 rows ────────────────────────────────────────────


async def test_2_a_second_org_reads_0_rows(db) -> None:
    from gateway.datasets import store

    alice = _Caller(db.org_a, "alice@data.test")
    made = await _new_set(db, alice)
    await _fill(db, alice, made.handle, 25)
    assert len(await _in(db, store.read_rows, alice, made.handle)) == 25

    # The same address in org B, with the handle of org A.
    other = _Caller(db.org_b, "alice@data.test")
    assert await _in(db, store.read_set, other, made.handle) is None
    assert await _in(db, store.read_rows, other, made.handle) is None

    async def counts(s: Any) -> tuple[int, ...]:
        return tuple([int((await s.execute(text(f"SELECT count(*) FROM {t}"))).scalar())
                      for t in _TABLES])

    assert await _in_session(db, db.org_b, counts) == (0, 0)
    assert await _in_session(db, db.org_a, counts) == (1, 25)


async def test_2_another_member_and_a_revoked_grant_read_none(db) -> None:
    from gateway.datasets import store

    conn = await _connect(db, db.org_a)
    alice = _Caller(db.org_a, "alice@data.test")
    made = await _new_set(db, alice, conn.id)
    await _fill(db, alice, made.handle, 3)
    assert (await _in(db, store.read_set, alice, made.handle)).row_count == 3
    assert await _in(db, store.read_rows, _Caller(db.org_a, "bob@data.test"), made.handle) is None
    revoked = _Caller(db.org_a, "alice@data.test", granted=False)
    assert await _in(db, store.read_rows, revoked, made.handle) is None


async def test_2_with_the_flag_off_a_write_refuses_and_a_read_gives_none(db, monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.datasets import store

    alice = _Caller(db.org_a, "alice@data.test")
    made = await _new_set(db, alice)
    await _fill(db, alice, made.handle, 2)
    monkeypatch.setattr(get_settings(), "datasets_orgs", db.org_b, raising=False)
    assert await _in(db, store.read_rows, alice, made.handle) is None
    with pytest.raises(store.DataSetRefused) as err:
        await _new_set(db, alice)
    assert err.value.reason == "off"
    assert _sets_of(db, db.org_a) == 1


# ── 3. A member purge leaves 0 rows of the member ───────────────────────────


@pytest.fixture
def purge_world(db, monkeypatch):
    """An owner in org A who survives the purge, a leaver in org A, and the
    off-Postgres hops stubbed, as ``test_chat_topic_r8.py`` does."""
    from gateway.routes.admin import members
    from gateway.routes.crm import questions

    async def _no_keys(org: str, email: str) -> int:
        return 0

    monkeypatch.setattr(members, "record_admin_change", lambda *a, **k: None)
    monkeypatch.setattr(questions, "forget_member_keys", _no_keys)
    with db.admin_engine.begin() as c:
        role = c.execute(text(
            "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
            "VALUES (CAST(:o AS uuid), 'owner', 'Owner', true, 0) "
            "ON CONFLICT DO NOTHING RETURNING id"), {"o": db.org_a}).scalar()
        if role is None:
            role = c.execute(text(
                "SELECT id FROM org_role WHERE organization_id = CAST(:o AS uuid) "
                "AND slug = 'owner'"), {"o": db.org_a}).scalar()
        c.execute(text(
            "INSERT INTO user_role (user_id, role_id, organization_id) "
            "SELECT id, :r, CAST(:o AS uuid) FROM app_user WHERE email = :e "
            "ON CONFLICT DO NOTHING"), {"r": role, "e": db.owner_email, "o": db.org_a})
    leaver = f"leaver.{uuid.uuid4().hex[:8]}@data.test"
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid))"),
            {"e": leaver, "o": db.org_a})
    db.leaver = leaver
    yield db
    with db.admin_engine.begin() as c:
        c.execute(text("DELETE FROM app_user WHERE lower(email) = :e"), {"e": leaver})


async def test_3_a_member_purge_leaves_0_rows_of_the_member(purge_world) -> None:
    from acb_common.db import tenant_session
    from gateway.routes.admin._common import get_member
    from gateway.routes.admin.members import purge_member_rows

    ns = purge_world
    leaver = _Caller(ns.org_a, ns.leaver)
    stays = _Caller(ns.org_a, "stays@data.test")
    same_address_b = _Caller(ns.org_b, ns.leaver)
    gone = [await _new_set(ns, leaver) for _ in range(2)]
    for one in gone:
        await _fill(ns, leaver, one.handle, 40)
    kept = await _new_set(ns, stays)
    await _fill(ns, stays, kept.handle, 5)
    kept_b = await _new_set(ns, same_address_b)
    await _fill(ns, same_address_b, kept_b.handle, 7)

    async with tenant_engine_scope(_dsn(ns)), tenant_session(ns.org_a) as session:
        member = await get_member(session, ns.org_a, ns.leaver)
        await purge_member_rows(session, ns.org_a, member, actor_email=ns.owner_email)

    assert _sets_of(ns, ns.org_a, ns.leaver) == 0
    assert all(_rows_of(ns, one.handle) == 0 for one in gone)
    assert _rows_of(ns, kept.handle) == 5
    assert _rows_of(ns, kept_b.handle) == 7


# ── 4. A run that holds mail gets the refusal ───────────────────────────────


async def test_4_a_run_that_holds_mail_gets_the_refusal(db) -> None:
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills import egress
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
    from gateway.datasets import store

    alice = _Caller(db.org_a, "alice@data.test")
    marked = f"t-mail-{uuid.uuid4().hex[:10]}"
    token = bind_tenant(db.org_a)
    try:
        with artifact_context_scope():
            bind_artifact_context(session_id=marked, agent_name="orchestrator",
                                  member="alice@data.test")
            assert await egress.mark_untrusted_answer() is True
    finally:
        release_tenant(token)

    no_session = store.RunRef(agent_name="orchestrator", thread_id=None)
    for run in (_run(agent="email-assistant"), _run(marked), no_session):
        with pytest.raises(store.DataSetRefused) as err:
            await _new_set(db, alice, run=run)
        assert err.value.reason == "mail"
        assert err.value.text == store.MAIL_REFUSED
    # DATA-2b (the DATA-2a review, P2-2): a ref that names a clear session
    # while the run is bound to the marked one is refused. The store reads the
    # bound context, so a ref from a tool argument cannot pass.
    with pytest.raises(store.DataSetRefused) as err:
        await _new_set(db, alice, run=_run(), session=marked)
    assert err.value.reason == "mail"
    # A ref with no bound context at all is refused too.
    with pytest.raises(store.DataSetRefused) as err:
        await _in(db, store.create_data_set, alice, _run(), source_kind="file",
                  connection_id=None, op=None)
    assert err.value.reason == "mail"
    assert _sets_of(db, db.org_a) == 0
    # A clear session of the same member writes.
    await _new_set(db, alice)
    assert _sets_of(db, db.org_a) == 1


# ── 5. Set 21 of one member is refused ──────────────────────────────────────


async def test_5_set_21_of_one_member_is_refused(db) -> None:
    from gateway.datasets import bounds, store

    alice = _Caller(db.org_a, "alice@data.test")
    made = [await _new_set(db, alice) for _ in range(bounds.MAX_LIVE_SETS_PER_MEMBER)]
    assert bounds.MAX_LIVE_SETS_PER_MEMBER == 20
    with pytest.raises(store.DataSetRefused) as err:
        await _new_set(db, alice)
    assert err.value.reason == "sets"
    assert err.value.oldest == made[0].handle
    assert made[0].handle in err.value.text and "You have 20 datasets." in err.value.text
    assert _sets_of(db, db.org_a, "alice@data.test") == 20
    # Another member and the same address in org B are not at the quota.
    await _new_set(db, _Caller(db.org_a, "bob@data.test"))
    await _new_set(db, _Caller(db.org_b, "alice@data.test"))
    # A dropped set frees a place.
    assert await _in(db, store.drop_set, alice, made[0].handle) is True
    await _new_set(db, alice)


# ── 6. The sweep of org A deletes no row of org B ───────────────────────────


async def test_6_the_sweep_of_org_a_deletes_no_row_of_org_b(db) -> None:
    from gateway.datasets import sweep

    alice_a = _Caller(db.org_a, "alice@data.test")
    alice_b = _Caller(db.org_b, "alice@data.test")
    old_a = await _new_set(db, alice_a)
    await _fill(db, alice_a, old_a.handle, 30)
    live_a = await _new_set(db, alice_a)
    await _fill(db, alice_a, live_a.handle, 4)
    old_b = await _new_set(db, alice_b)
    await _fill(db, alice_b, old_b.handle, 9)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE data_sets SET created_at = now() - interval '3 days', "
            "expires_at = now() - interval '1 hour' WHERE id IN (:a, :b)"),
            {"a": old_a.handle, "b": old_b.handle})

    result = sweep.TickResult()
    await _in(db, sweep.run_org, db.org_a, result)
    assert (result.sets, result.rows) == (1, 30)
    assert _rows_of(db, old_a.handle) == 0
    assert _count(db, "SELECT count(*) FROM data_sets WHERE id = :h", h=old_a.handle) == 0
    assert _rows_of(db, live_a.handle) == 4
    assert _rows_of(db, old_b.handle) == 9, "the sweep of org A deleted a row of org B"
    # The sweep of org B deletes its own expired set.
    await _in(db, sweep.run_org, db.org_b, sweep.TickResult())
    assert _rows_of(db, old_b.handle) == 0


# ── 7. A disconnect leaves 0 rows of its sets ───────────────────────────────


async def test_7_a_disconnect_leaves_0_rows_of_its_sets(db) -> None:
    from gateway.connections import store as connections

    conn = await _connect(db, db.org_a)
    alice = _Caller(db.org_a, "alice@data.test")
    sets = [await _new_set(db, alice, conn.id) for _ in range(2)]
    for one in sets:
        await _fill(db, alice, one.handle, 50)
    file_set = await _new_set(db, alice)
    await _fill(db, alice, file_set.handle, 6)

    await _in_session(db, db.org_a, connections.disconnect, db.org_a, conn.id)

    assert all(_rows_of(db, one.handle) == 0 for one in sets)
    assert _count(db, "SELECT count(*) FROM data_sets WHERE connection_id = CAST(:c AS uuid)",
                  c=conn.id) == 0
    assert _rows_of(db, file_set.handle) == 6


async def test_7_a_set_of_a_deleted_connection_reads_none(db) -> None:
    """No API row is deleted in the product (each API disconnect goes through
    ``store.disconnect``). If a row goes all the same, its set reads "not
    found", and the sweep deletes it at its expiry."""
    from gateway.connections import store as connections
    from gateway.datasets import store
    from gateway.routes.api_connections import OWNING_APP

    conn = await _connect(db, db.org_a)
    alice = _Caller(db.org_a, "alice@data.test")
    made = await _new_set(db, alice, conn.id)
    await _fill(db, alice, made.handle, 12)
    assert await _in_session(db, db.org_a, connections.delete, db.org_a,
                             f"api:{_TEMPLATE}", OWNING_APP) is True
    assert await _in(db, store.read_rows, alice, made.handle) is None
    assert await _in(db, store.read_set, alice, made.handle) is None


# ── 8. A reconnect under the same name reads none of the old sets ───────────


async def test_8_a_reconnect_under_the_same_name_reads_none_of_the_old_sets(db) -> None:
    from gateway.connections import store as connections
    from gateway.datasets import store

    first = await _connect(db, db.org_a)
    alice = _Caller(db.org_a, "alice@data.test")
    kept = await _new_set(db, alice, first.id)
    await _fill(db, alice, kept.handle, 8)
    assert len(await _in(db, store.read_rows, alice, kept.handle)) == 8

    # A connect again over the live row: the same id, a new consent id.
    again = await _connect(db, db.org_a)
    assert again.id == first.id and again.consent_id != first.consent_id
    assert await _in(db, store.read_set, alice, kept.handle) is None
    assert await _in(db, store.read_rows, alice, kept.handle) is None

    # A disconnect, then a connect under the same name: no old set is left.
    old = await _new_set(db, alice, again.id)
    await _fill(db, alice, old.handle, 4)
    await _in_session(db, db.org_a, connections.disconnect, db.org_a, again.id)
    third = await _connect(db, db.org_a)
    assert third.id == first.id
    assert await _in(db, store.read_rows, alice, old.handle) is None
    assert _rows_of(db, old.handle) == 0
    # A new fetch on the new consent reads.
    fresh = await _new_set(db, alice, third.id)
    await _fill(db, alice, fresh.handle, 2)
    assert len(await _in(db, store.read_rows, alice, fresh.handle)) == 2


# ── 9. The bound of rows ────────────────────────────────────────────────────


async def test_9_a_set_at_the_row_bound_is_accepted_and_one_row_more_is_refused(db) -> None:
    from gateway.datasets import bounds, store

    assert bounds.MAX_ROWS_PER_SET >= 100_000, "the owner's floor (2026-12-06)"
    alice = _Caller(db.org_a, "alice@data.test")
    made = await _new_set(db, alice)
    step = 50_000
    for start in range(0, bounds.MAX_ROWS_PER_SET, step):
        got = await _in(db, store.append_rows, alice, made.handle,
                        [{"i": i} for i in range(start, start + step)])
        assert got.stopped_by is None and got.written == step
    assert _rows_of(db, made.handle) == bounds.MAX_ROWS_PER_SET

    more = await _in(db, store.append_rows, alice, made.handle, [{"i": -1}])
    assert (more.written, more.stopped_by) == (0, "rows")
    assert more.row_count == bounds.MAX_ROWS_PER_SET
    assert _rows_of(db, made.handle) == bounds.MAX_ROWS_PER_SET
    info = await _in(db, store.read_set, alice, made.handle)
    assert (info.state, info.stopped_by, info.row_count) == (
        "partial", "rows", bounds.MAX_ROWS_PER_SET)
    # A cut set is complete. A later append refuses.
    with pytest.raises(store.DataSetRefused) as err:
        await _in(db, store.append_rows, alice, made.handle, [{"i": -2}])
    assert err.value.reason == "closed"
    # The page reads the last rows in order.
    tail = await _in(db, store.read_rows, alice, made.handle,
                     offset=bounds.MAX_ROWS_PER_SET - 2, limit=10)
    assert tail == [{"i": bounds.MAX_ROWS_PER_SET - 2}, {"i": bounds.MAX_ROWS_PER_SET - 1}]


async def test_9_a_batch_that_crosses_the_bound_writes_the_rows_that_fit(db) -> None:
    from gateway.datasets import bounds, store

    alice = _Caller(db.org_a, "alice@data.test")
    made = await _new_set(db, alice)
    first = bounds.MAX_ROWS_PER_SET - 3
    await _in(db, store.append_rows, alice, made.handle, [{"i": i} for i in range(first)])
    got = await _in(db, store.append_rows, alice, made.handle,
                    [{"i": i} for i in range(first, first + 10)])
    assert (got.written, got.row_count, got.stopped_by) == (3, bounds.MAX_ROWS_PER_SET, "rows")
    assert _rows_of(db, made.handle) == bounds.MAX_ROWS_PER_SET
