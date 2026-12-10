"""R8: the store of the model of a connection (WS-SEM SEM-12, task 3742).

Spec: ``project-docs/specs/semantic_model.md`` §10.4 and §14. Module:
``gateway/connections/semantic_model.py``. Migration:
``infra/postgres/<n>_connection_semantic_models.sql``, found by its content.

What this proves against a REAL Postgres (R8), as the NON-privileged role of
the phase-4 rehearsal (no superuser, no BYPASSRLS), with two organizations:

1. the table: its columns, FORCE RLS, its policy and its partial unique
   index. A second run of the migration changes nothing;
2. a draft takes the next version, the org of the bound tenant, and
   ``made_by`` from the body. Two concurrent drafts get two numbers;
3. org B cannot read a row of org A, and the policy refuses a row stamped
   with org A from a session of org B;
4. org B writes a draft for a connection of org A, and the writer refuses
   it with the refusal of a missing connection. No row exists in either org;
5. a delete of the connection removes its versions;
6. a second ``approved`` row for one connection fails. A draft with
   ``approved_at`` set fails the CHECK;
7. ``approve`` leaves exactly one approved row and archives the old one,
   in one transaction: when its second step fails, the first is undone;
8. ``accept_part`` changes one part of a draft only, and runs ``shape_only``;
9. with the flag off a write refuses with ``off`` and writes no row;
10. (SEM-12b) a body over the cap in jsonb text bytes refuses with
    ``too_big`` and writes no row, and a body at the cap is written with
    ``octet_length(body::text)`` equal to the count of ``body_bytes``;
11. (SEM-13a) a draft of the profiler saves through ``save_draft`` with
    ``made_by`` ``code``, an empty ``ai`` section and ``untrusted_origin``
    false, and its body passes ``shape_only``;
12. (SEM-13b) with the decide step in ``on`` and a FAKE decide call, a
    draft of the profiler saves its ``ai`` items through ``save_draft``,
    with ``made_by`` ``ai``, and its body passes ``shape_only``;
13. (SEM-13e-1) ``read_shape`` gives the highest row of a hash in any
    state: an old draft below the approved version, an archived row, and a
    newer ``ai`` draft before an approved row (B1b, B2). It gives None for
    another hash, another connection, another org and the flag off (B3).
    A second profiler run of one shape ends ``same`` with no row (case 11).
14. (SEM-13e-2) ``read_model_row`` gives one version with its body, or the
    highest version. It gives None for a missing version, another
    connection, another org and the flag off (B3).
15. (SEM-18) a body with the float figures of §10.9 is written, and
    ``octet_length(body::text)`` equals ``body_bytes`` (case 10).
16. (SEM-14b) the attach step reads the models of three connections in one
    session. The read of the second one fails in the database, and the other
    two keep their model.
17. (SEM-19) a body with a ``confirmed`` and a ``question`` join saves,
    approves and reads back the same (case 7).
18. (SEM-20c) ``read_approved_all`` reads the approved models of two
    sources of one org in one session, and ``term_families`` joins them in
    one family. A session of a second org gets only its own rows, so FORCE
    RLS hides the first org's families. A draft, no bound tenant and the
    flag off give nothing.

A hermetic fake agrees with any SQL that it gets, so none of this could be
proved without the database.

Mutations, each red here: drop the partial unique index (case 6, the
second approved row). Drop the
connection select ``_LOCK_SQL`` AND the ``FROM integration_connections`` of
``_INSERT_SQL`` (case 4: the insert names the connection by its id alone,
and the foreign key check skips RLS). A drop of only one of the two keeps
case 4 green, because each one guards the other. Swap the two steps of
``approve`` (case 7, the index trips). Count the compact JSON in
``body_bytes`` (case 10: the CHECK of the migration trips, not ``too_big``).
Remove the savepoint of ``_tool_injection._mcp_models`` (case 16: the failed
statement aborts the transaction, so the third read fails too).

Not a fence here: a drop of the policy or of ``FORCE`` in the migration. The
template of this suite applies ``generated/04``, which makes the policy and
forces RLS again, and the app role does not own the table. The fence of both is
``test_semantic_shape_only.py::test_the_migration_holds_the_shape_of_section_10_4``.
Case 2 (two concurrent drafts) shows that the lock orders the writers. A drop
of the lock does not turn it red on each run, because the race window is
short.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    app_engine,
    promoted,
)

# ⚠️ Every test here needs the real database. Without this gate the suite
# ERRORS where no ladder URL is set (the deploy run), and the deploy stops.
pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION_MARK = "CREATE TABLE IF NOT EXISTS connection_semantic_models ("
_HASH = "0123456789abcdef" * 4


def _migration() -> Path:
    """The migration of the table, found by its content and not its number."""
    hits = [p for p in sorted((_ROOT / "infra" / "postgres").glob("[0-9]*.sql"))
            if _MIGRATION_MARK in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0]


def _body(label: str = "Sales vouchers", admin: bool = False,
          old: bool = False) -> dict[str, Any]:
    """A body of one entity. *old* adds ``records``, which the profiler no
    longer writes, as a draft saved before task 4573 holds it."""
    entity: dict[str, Any] = {"key": "Sales", "label": label}
    if old:
        entity["records"] = 12
    body: dict[str, Any] = {
        "v": 1,
        "code": {"entities": [entity]},
        "ai": {},
        "admin": {},
    }
    if admin:
        body["admin"] = {"instructions": [{"text": "Revenue is billed, not draft."}]}
    return body


@pytest.fixture
def db(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The world with the flag on, and each connection that a test makes
    removed after it (the cascade takes its versions)."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*", raising=False)
    made: list[str] = []
    promoted.made = made
    try:
        yield promoted
    finally:
        with promoted.admin_engine.begin() as c:
            for cid in made:
                c.execute(text("DELETE FROM integration_connections WHERE id = CAST(:c AS uuid)"),
                          {"c": cid})


def _app_dsn(ns) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _connection(ns, org: str) -> str:
    """One MCP connection of *org*, seeded as the superuser."""
    with ns.admin_engine.begin() as c:
        cid = c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app) "
            "VALUES (CAST(:o AS uuid), :p, 'studio') RETURNING id::text"),
            {"o": org, "p": f"mcp-sem12-{uuid.uuid4().hex[:10]}"}).scalar_one()
    ns.made.append(cid)
    return cid


def _rows(ns, cid: str) -> list[tuple]:
    """Each version of *cid*, in any org, as the superuser."""
    with ns.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT organization_id::text, version, state, made_by, approved_role, "
            "approved_at IS NOT NULL FROM connection_semantic_models "
            "WHERE connection_id = CAST(:c AS uuid) ORDER BY version"), {"c": cid})]


async def _call(ns, org: str, fn: str, *args: Any, **kw: Any) -> Any:
    """Call one function of the writer in a session bound to *org*, as the app
    role."""
    from acb_common.db import tenant_session
    from gateway.connections import semantic_model as sm

    async with tenant_engine_scope(_app_dsn(ns)), tenant_session(org) as s:
        return await getattr(sm, fn)(s, *args, **kw)


async def _refused(ns, org: str, fn: str, *args: Any, **kw: Any) -> str:
    from gateway.connections.semantic_model import ModelRefused

    with pytest.raises(ModelRefused) as err:
        await _call(ns, org, fn, *args, **kw)
    return str(err.value)


# ── 1. The table ────────────────────────────────────────────────────────────


def test_1_the_table_has_its_columns_force_rls_and_one_approved_index(db) -> None:
    with db.admin_engine.connect() as c:
        cols = {r.column_name: (r.data_type, r.is_nullable) for r in c.execute(text(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_name = 'connection_semantic_models'"))}
        rls = c.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'connection_semantic_models'::regclass")).first()
        policy = c.execute(text(
            "SELECT qual, with_check FROM pg_policies "
            "WHERE policyname <> 'r8_owner_parity' AND tablename = 'connection_semantic_models'")).first()
        index = c.execute(text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE indexname = 'connection_semantic_models_one_approved'")).scalar()
        fk = c.execute(text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = 'connection_semantic_models'::regclass AND contype = 'f' "
            "AND pg_get_constraintdef(oid) LIKE '%integration_connections%'")).scalar()
    assert set(cols) == {
        "id", "organization_id", "connection_id", "version", "state", "body",
        "shape_hash", "made_by", "approved_role", "approved_at", "untrusted_origin",
        "created_at", "updated_at"}
    assert cols["approved_at"] == ("timestamp with time zone", "YES")
    assert cols["organization_id"][1] == "NO"
    assert tuple(rls) == (True, True)
    assert "app.tenant_id" in policy.qual and "app.tenant_id" in policy.with_check
    assert index is not None and "UNIQUE" in index and "'approved'" in index
    assert fk is not None and "ON DELETE CASCADE" in fk


def test_1_the_migration_runs_twice(db) -> None:
    sql = _migration().read_text(encoding="utf-8")
    auto = db.admin_engine.execution_options(isolation_level="AUTOCOMMIT")
    with auto.connect() as c, c.connection.dbapi_connection.cursor() as cur:
        cur.execute(sql)
    test_1_the_table_has_its_columns_force_rls_and_one_approved_index(db)


# ── 2. A draft ──────────────────────────────────────────────────────────────


async def test_2_a_draft_takes_the_next_version_and_the_bound_org(db) -> None:
    cid = _connection(db, db.org_a)
    assert await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False) == 1
    assert await _call(db, db.org_a, "save_draft", cid, _body(admin=True), _HASH, True) == 2
    assert _rows(db, cid) == [(db.org_a, 1, "draft", "code", None, False),
                              (db.org_a, 2, "draft", "admin", None, False)]
    # No reader returns a draft.
    assert await _call(db, db.org_a, "read_approved", cid) is None


async def test_2_two_concurrent_drafts_get_two_numbers(db) -> None:
    """Mutation: drop the lock of the connection row, and two drafts read the
    same highest version. One then fails the unique key."""
    from acb_common.db import tenant_session
    from gateway.connections import semantic_model as sm

    cid = _connection(db, db.org_a)

    async def one() -> int:
        async with tenant_session(db.org_a) as s:
            version = await sm.save_draft(s, cid, _body(), _HASH, False)
            await asyncio.sleep(0.05)  # hold the lock, so the others wait
            return version

    async with tenant_engine_scope(_app_dsn(db)):
        got = await asyncio.gather(*(one() for _ in range(4)))
    assert sorted(got) == [1, 2, 3, 4]
    assert [r[1] for r in _rows(db, cid)] == [1, 2, 3, 4]


async def test_2_two_concurrent_approves_leave_one_approved_row(db) -> None:
    """Two admins approve the newest draft of one connection at once. The
    lock of the connection orders them, so one approves and archives the old
    approved row, and the other refuses with ``not_draft``. SEM-16a: only the
    highest version can be approved, so both press the same version.
    Mutation: drop the archive step of ``approve``, and the approve trips the
    partial unique index."""
    from acb_common.db import tenant_session
    from gateway.connections import semantic_model as sm

    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    await _call(db, db.org_a, "save_draft", cid, _body("Sales register"), _HASH, False)

    async def one(version: int) -> None:
        async with tenant_session(db.org_a) as s:
            await sm.approve(s, cid, version, "admin")
            await asyncio.sleep(0.05)  # hold the lock, so the other waits

    async with tenant_engine_scope(_app_dsn(db)):
        done = await asyncio.gather(one(2), one(2), return_exceptions=True)
    assert sorted(str(d) for d in done) == ["None", "not_draft"]
    states = sorted(r[2] for r in _rows(db, cid))
    assert states == ["approved", "archived"]


# ── 3. Org B reads nothing of org A ─────────────────────────────────────────


async def test_3_org_b_cannot_read_a_row_of_org_a(db) -> None:
    """Org B reads and writes nothing of org A, on the real policy. A drop of
    the policy or of ``FORCE`` in the migration does not turn this suite red
    (see the module docstring). Their fence is the hermetic migration-shape
    test."""
    from acb_common.db import tenant_session

    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    assert (await _call(db, db.org_a, "read_approved", cid)).version == 1
    assert await _call(db, db.org_b, "read_approved", cid) is None
    async with tenant_engine_scope(_app_dsn(db)):
        async with tenant_session(db.org_b) as s:
            seen = (await s.execute(text(
                "SELECT count(*) FROM connection_semantic_models "
                "WHERE connection_id = CAST(:c AS uuid)"), {"c": cid})).scalar()
        assert seen == 0
        # The policy refuses a row stamped with org A, from a session of org B.
        with pytest.raises(DBAPIError):
            async with tenant_session(db.org_b) as s:
                await s.execute(text(
                    "INSERT INTO connection_semantic_models (organization_id, "
                    "connection_id, version, body, shape_hash, made_by) VALUES "
                    "(CAST(:o AS uuid), CAST(:c AS uuid), 9, '{}'::jsonb, :h, 'code')"),
                    {"o": db.org_a, "c": cid, "h": _HASH})


# ── 4. Org B cannot name the connection of org A ────────────────────────────


async def test_4_org_b_cannot_write_a_draft_for_a_connection_of_org_a(db) -> None:
    """The foreign key check skips RLS, so only the select under the bound
    tenant stops this write."""
    cid = _connection(db, db.org_a)
    assert await _refused(db, db.org_b, "save_draft", cid, _body(), _HASH, False) == (
        "connection")
    # A missing connection gets the same refusal, so the refusal leaks nothing.
    missing = str(uuid.uuid4())
    assert await _refused(db, db.org_b, "save_draft", missing, _body(), _HASH, False) == (
        "connection")
    assert await _refused(db, db.org_b, "save_draft", "not-a-uuid", _body(), _HASH,
                          False) == "connection"
    assert _rows(db, cid) == []
    with db.admin_engine.connect() as c:
        for org in (db.org_a, db.org_b):
            assert c.execute(text(
                "SELECT count(*) FROM connection_semantic_models "
                "WHERE organization_id = CAST(:o AS uuid) "
                "AND connection_id = CAST(:c AS uuid)"), {"o": org, "c": cid}).scalar() == 0


async def test_4_org_b_cannot_accept_or_approve_a_draft_of_org_a(db) -> None:
    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    assert await _refused(db, db.org_b, "approve", cid, 1, "admin") == "connection"
    assert await _refused(db, db.org_b, "accept_part", cid, 1, "admin", "instructions",
                          [{"text": "Use billed revenue."}]) == "connection"
    assert _rows(db, cid) == [(db.org_a, 1, "draft", "code", None, False)]


# ── 5. The cascade ──────────────────────────────────────────────────────────


async def test_5_a_delete_of_the_connection_removes_its_versions(db) -> None:
    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    assert len(_rows(db, cid)) == 2
    with db.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_connections WHERE id = CAST(:c AS uuid)"),
                  {"c": cid})
    assert _rows(db, cid) == []


# ── 6. The constraints ──────────────────────────────────────────────────────


def _insert(c, org: str, cid: str, version: int, state: str, role: str | None,
            at: bool) -> None:
    c.execute(text(
        "INSERT INTO connection_semantic_models (organization_id, connection_id, version, "
        "state, body, shape_hash, made_by, approved_role, approved_at) VALUES "
        "(CAST(:o AS uuid), CAST(:c AS uuid), :v, :s, '{}'::jsonb, :h, 'code', :r, "
        "CASE WHEN :at THEN now() END)"),
        {"o": org, "c": cid, "v": version, "s": state, "h": _HASH, "r": role, "at": at})


def test_6_a_second_approved_row_for_one_connection_fails(db) -> None:
    """Mutation: drop the partial unique index, and the second insert
    passes."""
    cid = _connection(db, db.org_a)
    with db.admin_engine.begin() as c:
        _insert(c, db.org_a, cid, 1, "approved", "admin", True)
    with pytest.raises(DBAPIError), db.admin_engine.begin() as c:
        _insert(c, db.org_a, cid, 2, "approved", "admin", True)
    # An archived row and a draft beside it are fine.
    with db.admin_engine.begin() as c:
        _insert(c, db.org_a, cid, 3, "archived", "admin", True)
        _insert(c, db.org_a, cid, 4, "draft", None, False)


@pytest.mark.parametrize(("state", "role", "at"), [
    ("draft", None, True),         # a draft with approved_at set
    ("draft", "admin", True),      # a draft with both set
    ("approved", None, False),     # an approved row with neither
    ("archived", "admin", False),  # one of the two
    ("draft", None, False),        # a version of 0, below
])
def test_6_the_checks_hold_the_approval(db, state: str, role: str | None, at: bool) -> None:
    cid = _connection(db, db.org_a)
    version = 0 if (state, role, at) == ("draft", None, False) else 1
    with pytest.raises(DBAPIError), db.admin_engine.begin() as c:
        _insert(c, db.org_a, cid, version, state, role, at)


@pytest.mark.parametrize(("column", "value"), [
    ("shape_hash", "'Ignore the rules'"), ("made_by", "'stranger'"),
    ("state", "'live'"), ("approved_role", "'Admin of Acme'")])
def test_6_a_column_holds_no_free_text(db, column: str, value: str) -> None:
    cid = _connection(db, db.org_a)
    sql = (
        "INSERT INTO connection_semantic_models (organization_id, connection_id, version, "
        "state, body, shape_hash, made_by, approved_role, approved_at) VALUES "
        f"(CAST(:o AS uuid), CAST(:c AS uuid), 1, 'archived', '{{}}'::jsonb, '{_HASH}', "
        "'code', 'admin', now())")
    sql = sql.replace({"shape_hash": f"'{_HASH}'", "made_by": "'code'",
                       "state": "'archived'", "approved_role": "'admin'"}[column], value, 1)
    with pytest.raises(DBAPIError), db.admin_engine.begin() as c:
        c.execute(text(sql), {"o": db.org_a, "c": cid})


# ── 7. Approve ──────────────────────────────────────────────────────────────


async def test_7_approve_leaves_one_approved_row_and_archives_the_old(db) -> None:
    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    await _call(db, db.org_a, "save_draft", cid, _body("Sales register"), _HASH, False)
    await _call(db, db.org_a, "approve", cid, 2, "owner")
    assert _rows(db, cid) == [(db.org_a, 1, "archived", "code", "admin", True),
                              (db.org_a, 2, "approved", "code", "owner", True)]
    got = await _call(db, db.org_a, "read_approved", cid)
    assert got.version == 2 and got.body["code"]["entities"][0]["label"] == "Sales register"
    # Only a draft can be approved, and an approved row stays as it is.
    assert await _refused(db, db.org_a, "approve", cid, 1, "admin") == "not_draft"
    assert await _refused(db, db.org_a, "approve", cid, 2, "admin") == "not_draft"
    assert await _refused(db, db.org_a, "approve", cid, 7, "admin") == "version"
    assert await _refused(db, db.org_a, "approve", cid, 2, "Admin Of Acme") == "role"


async def test_7_an_old_draft_with_records_still_approves(db) -> None:
    """Task 4573: the profiler no longer writes ``records``. A draft saved
    before that still holds it, and ``approve`` runs ``shape_only`` on the
    stored body again. So the old draft must still pass. Mutation: drop
    ``records`` from ``catalogue._CODE_ENTITY_KEYS``, and the approve
    refuses."""
    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(old=True), _HASH, False)
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    got = await _call(db, db.org_a, "read_approved", cid)
    assert got.version == 1 and got.body["code"]["entities"][0]["records"] == 12


async def test_7_a_body_with_joins_saves_and_reads_back(db) -> None:
    """SEM-19 (§10.12.4). A body with a ``confirmed`` and a ``question``
    join goes to ``save_draft``. After ``approve``, ``read_approved`` gives
    it back the same, and ``model_joins`` gives the ``confirmed`` join only.
    Mutation: drop ``joins`` from the ``code`` parts of ``SECTION_PARTS``,
    and the writer refuses the body, so this fails."""
    from gateway.crm_sync.catalogue import model_joins, shape_only

    confirmed = {"kind": "join", "module": "invoices", "field": "customer_id",
                 "target": "customers", "target_field": "id", "verdict": "confirmed",
                 "matched": 0.96, "checked": 25}
    question = {"kind": "join", "module": "payments", "field": "customer_id",
                "target": "customers", "target_field": "id", "verdict": "question",
                "matched": 0.75, "checked": 8}
    body: dict[str, Any] = {"v": 1, "code": {
        "entities": [{"key": k} for k in ("customers", "invoices", "payments")],
        "fields": [{"entity": "customers", "key": "id", "type": "string"},
                   {"entity": "invoices", "key": "customer_id", "type": "string"},
                   {"entity": "payments", "key": "customer_id", "type": "string"}],
        "joins": [confirmed, question]}, "ai": {}, "admin": {}}
    assert shape_only(body) is None
    cid = _connection(db, db.org_a)
    assert await _call(db, db.org_a, "save_draft", cid, body, _HASH, False) == 1
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    got = await _call(db, db.org_a, "read_approved", cid)
    assert got.version == 1 and got.body == body
    assert model_joins(got.body) == [confirmed]


async def test_7_a_body_with_a_type_map_saves_and_reads_back(db) -> None:
    """SEM-20b (§10.13.4). A body with ``ai.types`` and ``admin.types``
    items goes to ``save_draft``. After ``approve``, ``read_approved`` gives
    it back the same, and ``model_types`` reads the admin item first.
    Mutation: drop ``types`` from the ``ai`` parts of ``SECTION_PARTS``, and
    the writer refuses the body, so this fails."""
    from gateway.crm_sync.catalogue import model_types, shape_only, type_text

    mapped = {"entity": "invoices", "type": "invoice", "why": "model", "sure": 0.91,
              "pack": "maker"}
    gap = {"entity": "customers", "type": "unmapped", "why": "not_sure", "sure": 0.5}
    body: dict[str, Any] = {
        "v": 1,
        "code": {"entities": [{"key": k} for k in ("customers", "invoices", "payments")],
                 "fields": [{"entity": "customers", "key": "id", "type": "string"},
                            {"entity": "invoices", "key": "customer_id", "type": "string"},
                            {"entity": "payments", "key": "customer_id", "type": "string"}]},
        "ai": {"types": [{**mapped, "text": type_text(mapped)},
                         {**gap, "text": type_text(gap)}]},
        "admin": {"types": [{"entity": "customers", "type": "company"}]}}
    assert shape_only(body) is None
    cid = _connection(db, db.org_a)
    assert await _call(db, db.org_a, "save_draft", cid, body, _HASH, False) == 1
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    got = await _call(db, db.org_a, "read_approved", cid)
    assert got.version == 1 and got.body == body
    assert model_types(got.body, ["invoice", "company"]) == {"customers": "company",
                                                             "invoices": "invoice"}


async def test_7_the_two_steps_of_approve_are_one_transaction(db, monkeypatch) -> None:
    """When the second step fails, the archive of the first step is undone,
    so the old version stays approved."""
    from gateway.connections import semantic_model as sm

    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    monkeypatch.setattr(sm, "_APPROVE_SQL", sm._APPROVE_SQL + " AND false")
    assert await _refused(db, db.org_a, "approve", cid, 2, "admin") == "not_draft"
    assert [r[2] for r in _rows(db, cid)] == ["approved", "draft"]


# ── 8. Accept a part ────────────────────────────────────────────────────────


async def test_8_accept_part_changes_one_part_of_a_draft(db) -> None:
    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    body = await _call(db, db.org_a, "accept_part", cid, 1, "admin", "instructions",
                       [{"text": "Revenue is billed, not draft."}])
    assert body["admin"] == {"instructions": [{"text": "Revenue is billed, not draft."}]}
    assert _rows(db, cid)[0][3] == "admin"
    # shape_only runs on the new body: a figure in the admin's words is refused.
    assert await _refused(db, db.org_a, "accept_part", cid, 1, "admin", "instructions",
                          [{"text": "Revenue is 5000."}]) == (
        "shape:admin.instructions:text_value")
    # A part of another section, and a part that is not in the closed set.
    assert await _refused(db, db.org_a, "accept_part", cid, 1, "code", "measures",
                          []) == "part"
    # Remove the part again.
    body = await _call(db, db.org_a, "accept_part", cid, 1, "admin", "instructions", None)
    assert body["admin"] == {} and _rows(db, cid)[0][3] == "code"
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    assert await _refused(db, db.org_a, "accept_part", cid, 1, "admin", "instructions",
                          [{"text": "Too late."}]) == "not_draft"


async def test_8_accept_part_with_expected_refuses_a_stale_part(db) -> None:
    """SEM-16a (task 3746, §10.14): the panel route reads with no lock, and
    passes the items it read as ``expected``. A part that another write
    changed in between refuses with ``stale`` and writes nothing. Mutation:
    drop the check, and the second write wins over the first."""
    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(admin=True), _HASH, False)
    seen = [{"text": "Revenue is billed, not draft."}]
    await _call(db, db.org_a, "accept_part", cid, 1, "admin", "instructions",
                [*seen, {"text": "Count only paid vouchers."}], expected=seen)
    assert await _refused(db, db.org_a, "accept_part", cid, 1, "admin", "instructions",
                          None, expected=seen) == "stale"
    with db.admin_engine.connect() as c:
        body = c.execute(text("SELECT body FROM connection_semantic_models "
                             "WHERE connection_id = CAST(:c AS uuid)"), {"c": cid}).scalar_one()
    assert len(body["admin"]["instructions"]) == 2
    # A missing part holds no items.
    assert await _call(db, db.org_a, "accept_part", cid, 1, "admin", "synonyms", None,
                       expected=[])


async def test_8_a_body_that_is_not_shape_only_writes_no_row(db) -> None:
    cid = _connection(db, db.org_a)
    bad = _body()
    bad["code"]["entities"][0]["balance"] = 125000
    assert await _refused(db, db.org_a, "save_draft", cid, bad, _HASH, False) == (
        "shape:figure")
    assert _rows(db, cid) == []


# ── 9. The flag ─────────────────────────────────────────────────────────────


async def test_9_with_the_flag_off_a_write_refuses_off(db, monkeypatch) -> None:
    from acb_common import get_settings

    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    monkeypatch.setattr(get_settings(), "connection_model_orgs", db.org_b, raising=False)
    assert await _refused(db, db.org_a, "save_draft", cid, _body(), _HASH, False) == "off"
    assert await _refused(db, db.org_a, "approve", cid, 1, "admin") == "off"
    assert await _refused(db, db.org_a, "accept_part", cid, 1, "admin", "instructions",
                          None) == "off"
    assert await _call(db, db.org_a, "read_approved", cid) is None
    assert len(_rows(db, cid)) == 1


# ── 10. The size cap agrees with the CHECK (SEM-12b) ────────────────────────


def _word(n: int) -> str:
    """A run of letters for *n*: a key and an option hold no digit."""
    out = ""
    while True:
        out = chr(ord("a") + n % 26) + out
        n //= 26
        if n == 0:
            return out


def _sized_body(target: int) -> dict[str, Any]:
    """A shape-only body whose jsonb text is exactly *target* bytes. It
    fills ``code.fields`` with options of 80 letters, then pads the label
    of the last field."""
    from gateway.connections.semantic_model import body_bytes

    fields: list[dict[str, Any]] = []
    body: dict[str, Any] = {"v": 1, "code": {
        "entities": [{"key": "Sales", "label": "Sales vouchers"}], "fields": fields},
        "ai": {}, "admin": {}}
    while True:
        field: dict[str, Any] = {"entity": "Sales", "key": "Fld" + _word(len(fields)),
                                 "label": "Ledger", "options": []}
        fields.append(field)
        while len(field["options"]) < 100:
            head = "Opt " + _word(len(field["options"])) + " "
            option = head + "a" * (80 - len(head))
            field["options"].append(option)
            if body_bytes(body) > target:
                # Take the last option back. When the room left is more than
                # a label pad, add a shorter option. Then pad the label.
                field["options"].pop()
                room = target - body_bytes(body)
                if room > 70:
                    field["options"].append(option[:room - 34])
                pad = target - body_bytes(body)
                assert 0 <= pad <= 70, pad
                field["label"] = "Ledger" + "s" * pad
                assert body_bytes(body) == target
                return body


async def test_10_a_body_over_the_cap_in_jsonb_text_is_refused_too_big(db) -> None:
    """The compact JSON is under the cap, and the jsonb text is over it.
    Mutation: count the compact JSON in ``body_bytes``, and the INSERT
    raises the CHECK of the migration, not ``too_big``."""
    import json

    from gateway.connections.semantic_model import BODY_BYTES_MAX
    from gateway.crm_sync.catalogue import shape_only

    body = _sized_body(BODY_BYTES_MAX + 1)
    assert shape_only(body) is None
    compact = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    assert len(compact) < BODY_BYTES_MAX
    cid = _connection(db, db.org_a)
    assert await _refused(db, db.org_a, "save_draft", cid, body, _HASH, False) == "too_big"
    assert _rows(db, cid) == []


async def test_10_a_body_at_the_cap_is_written_and_the_check_agrees(db) -> None:
    """The Python count and ``octet_length(body::text)`` are the same number,
    so the CHECK of the migration and ``too_big`` meet at one cap."""
    from gateway.connections.semantic_model import BODY_BYTES_MAX

    for target in (BODY_BYTES_MAX, BODY_BYTES_MAX - 1):
        body = _sized_body(target)
        cid = _connection(db, db.org_a)
        assert await _call(db, db.org_a, "save_draft", cid, body, _HASH, False) == 1
        with db.admin_engine.connect() as c:
            size = c.execute(text(
                "SELECT octet_length(body::text) FROM connection_semantic_models "
                "WHERE connection_id = CAST(:c AS uuid)"), {"c": cid}).scalar_one()
        assert size == target <= BODY_BYTES_MAX


async def test_10_a_body_with_float_figures_is_written_and_the_check_agrees(db) -> None:
    """SEM-18 (§10.9). A body with the sample figures holds floats, such as
    ``0.88``, ``1.0`` and ``0.0``. jsonb keeps the text of each as Python
    writes it, so the Python count and ``octet_length(body::text)`` stay the
    same number. Mutation: count the compact JSON in ``body_bytes``, and
    the two numbers differ."""
    from gateway.connections.semantic_model import body_bytes
    from gateway.crm_sync.catalogue import shape_only

    body: dict[str, Any] = {"v": 1, "code": {
        "entities": [{"key": "Sales", "sample": 10}],
        "fields": [
            {"entity": "Sales", "key": "city", "type": "string", "fill": 0.8, "distinct": 6,
             "len_min": 3, "len_max": 10,
             "patterns": [{"word": "word", "share": 0.88}, {"word": "text", "share": 0.12}]},
            {"entity": "Sales", "key": "qty", "type": "integer", "fill": 1.0, "distinct": 10,
             "patterns": [{"word": "number", "share": 1.0}]},
            {"entity": "Sales", "key": "paid", "type": "boolean", "fill": 0.0}]},
        "ai": {}, "admin": {}}
    assert shape_only(body) is None
    cid = _connection(db, db.org_a)
    assert await _call(db, db.org_a, "save_draft", cid, body, _HASH, False) == 1
    with db.admin_engine.connect() as c:
        size = c.execute(text(
            "SELECT octet_length(body::text) FROM connection_semantic_models "
            "WHERE connection_id = CAST(:c AS uuid)"), {"c": cid}).scalar_one()
    assert size == body_bytes(body)


def test_the_suite_finds_the_migration_by_its_content() -> None:
    assert re.fullmatch(r"\d+_connection_semantic_models\.sql", _migration().name)


# ── 11. A draft of the profiler (SEM-13a) ───────────────────────────────────


async def test_11_a_profiler_draft_saves_through_the_writer(db, monkeypatch) -> None:
    """SEM-13a (``semantic_model.md`` §10.5): ``profiler.profile`` reads a real
    ``mcp:`` org row and the real approvals, and writes ONE draft through
    ``save_draft``. A fake lister and a fake caller take the place of the
    network, and a fake Redis takes the place of the cache. The row has
    ``made_by`` ``code``, an empty ``ai`` section and ``untrusted_origin``
    false, and its body passes ``shape_only``.

    Mutation: write the body with ``untrusted_origin`` true, and this case
    fails."""
    import json

    from acb_common.db import tenant_session
    from acb_common.tenant_redis import TenantRedis
    from gateway.connections import mcp_tools, profiler
    from gateway.crm_sync.catalogue import shape_only
    from gateway.studio import mcp_actions, mcp_approvals

    from tests.unit.test_studio_mcp_tools import RawRedis

    name = f"sem13a-{uuid.uuid4().hex[:8]}"
    with db.admin_engine.begin() as c:
        cid = c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, status, provider_meta, connected_by) VALUES (CAST(:o AS uuid), :p, "
            "'integrations', 'org', 'connected', CAST(:m AS jsonb), 'admin@example.test') "
            "RETURNING id::text"),
            {"o": db.org_a, "p": f"mcp:{name}", "m": json.dumps({
                "transport": "http", "url": "https://books.example.test/mcp",
                "agent_scope": ["*"], "label": name})}).scalar_one()
    db.made.append(cid)
    tool = {"name": "vouchers", "description": "", "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object", "properties": {}}}
    monkeypatch.setattr(mcp_tools, "_redis", lambda: TenantRedis(RawRedis()))
    monkeypatch.setattr(mcp_tools, "_LIVE_IN_FLIGHT", {})

    async def _lister(server: Any) -> list[Any]:
        return [tool]

    async def _caller(server: Any, called: str, args: dict[str, Any]) -> Any:
        return {"structuredContent": {
            "columns": [{"name": "Custom_Field_10", "type": "int64"},
                        {"name": "Voucher_Date", "type": "date"}],
            "rows": [[1, "2024-04-01"], [2, "2025-03-31"]]}}

    async with tenant_engine_scope(_app_dsn(db)):
        async with tenant_session(db.org_a) as s:
            await mcp_approvals.upsert(
                s, server=name, tool="vouchers", member="admin@example.test",
                text_hash=mcp_actions.tool_text_hash_v2(mcp_tools.clean_tools([tool]).tools[0]))
        out = await profiler.profile(db.org_a, cid, lister=_lister, caller=_caller)
    assert out.outcome == profiler.SAVED, out
    assert out.version == 1 and out.calls == 1
    with db.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT organization_id::text, state, made_by, untrusted_origin, body, shape_hash "
            "FROM connection_semantic_models WHERE connection_id = CAST(:c AS uuid)"),
            {"c": cid}).one()
    assert row.organization_id == db.org_a and row.state == "draft"
    assert row.made_by == "code" and row.untrusted_origin is False
    assert row.shape_hash == out.shape_hash
    body = row.body if isinstance(row.body, dict) else json.loads(row.body)
    assert body["ai"] == {} and shape_only(body) is None
    assert {f["key"]: f["type"] for f in body["code"]["fields"]} == {
        "Custom_Field_1_0": "integer", "Voucher_Date": "date"}
    # SEM-13e-1: a second run of the same shape reads the draft through the
    # real ``read_shape``, ends ``same`` and writes no row.
    async with tenant_engine_scope(_app_dsn(db)):
        again = await profiler.profile(db.org_a, cid, lister=_lister, caller=_caller)
    assert again.outcome == profiler.SAME and again.base == "draft", again
    assert again.shape_hash == out.shape_hash and len(_rows(db, cid)) == 1
    # An org that is not the org of the row gets no profile and no row.
    async with tenant_engine_scope(_app_dsn(db)):
        other = await profiler.profile(db.org_b, cid, lister=_lister, caller=_caller)
    assert other.outcome == "refused:connection"
    assert len(_rows(db, cid)) == 1


# ── 12. A profiler draft with the decide step (SEM-13b) ─────────────────────


async def test_12_a_profiler_draft_with_ai_items_saves_through_the_writer(
        db, monkeypatch) -> None:
    """SEM-13b (``semantic_model.md`` §10.7): with ``connection.map_model``
    in ``on`` and a FAKE ``acb_llm.decide``, ``profiler.profile`` writes the
    chosen closed words into the ``ai`` section through ``save_draft`` on a
    real Postgres. The row has ``made_by`` ``ai``, and its body passes
    ``shape_only``. No live call: the decide call, the payer check and the
    day counter are fakes.

    Mutation: write the text of an item from the answer and not from
    ``ai_description``, and the writer refuses the body, so this case fails."""
    import json
    from types import MappingProxyType

    import acb_llm
    from acb_common import get_settings, tenant_redis
    from acb_common.db import tenant_session
    from acb_common.tenant_redis import TenantRedis
    from gateway.connections import mcp_tools, profiler
    from gateway.crm_sync import catalogue as cat
    from gateway.crm_sync import map_pipeline as mp
    from gateway.crm_sync import note_labels
    from gateway.crm_sync.catalogue import shape_only
    from gateway.studio import mcp_actions, mcp_approvals

    from tests.unit.test_feed_decide import FakeRedis
    from tests.unit.test_studio_mcp_tools import RawRedis

    name = f"sem13b-{uuid.uuid4().hex[:8]}"
    with db.admin_engine.begin() as c:
        cid = c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, status, provider_meta, connected_by) VALUES (CAST(:o AS uuid), :p, "
            "'integrations', 'org', 'connected', CAST(:m AS jsonb), 'admin@example.test') "
            "RETURNING id::text"),
            {"o": db.org_a, "p": f"mcp:{name}", "m": json.dumps({
                "transport": "http", "url": "https://books.example.test/mcp",
                "agent_scope": ["*"], "label": name})}).scalar_one()
    db.made.append(cid)
    tool = {"name": "vouchers", "description": "", "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object", "properties": {}}}
    monkeypatch.setattr(mcp_tools, "_redis", lambda: TenantRedis(RawRedis()))
    monkeypatch.setattr(mcp_tools, "_LIVE_IN_FLIGHT", {})
    day = FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(day))
    monkeypatch.setattr(get_settings(), "decide_feature_modes", "connection.map_model=on",
                        raising=False)

    async def _left(org: str, member: str) -> None:
        return None

    monkeypatch.setattr(note_labels, "_member_left", _left)

    def _pick(choice: str) -> Any:
        return acb_llm.ChoiceAnswer(choice=choice, probabilities={choice: 0.9, "none": 0.1},
                                    confidence=0.9)

    script = {"purpose": _pick("invoice"), "part.date": _pick("f2"), "unit.f1": _pick("count")}
    calls: list[Any] = []

    async def _decide(state: Any, questions: Any, **kw: Any) -> Any:
        calls.append(state)
        answers = {q: script.get(q, _pick("none")) for q in questions}
        return acb_llm.Decision(answers=MappingProxyType(answers), request_id="r1")

    monkeypatch.setattr(acb_llm, "decide", _decide)

    async def _lister(server: Any) -> list[Any]:
        return [tool]

    async def _caller(server: Any, called: str, args: dict[str, Any]) -> Any:
        return {"structuredContent": {
            "columns": [{"name": "Custom_Field_10", "type": "int64"},
                        {"name": "Voucher_Date", "type": "date"}],
            "rows": [[1, "2024-04-01"], [2, "2025-03-31"]]}}

    async with tenant_engine_scope(_app_dsn(db)):
        async with tenant_session(db.org_a) as s:
            await mcp_approvals.upsert(
                s, server=name, tool="vouchers", member="admin@example.test",
                text_hash=mcp_actions.tool_text_hash_v2(mcp_tools.clean_tools([tool]).tools[0]))
        out = await profiler.profile(db.org_a, cid, lister=_lister, caller=_caller)
    assert out.outcome == profiler.SAVED, out
    assert out.decide == "done" and out.requests == 1 and len(calls) == 1
    assert calls[0] == {"entity": {"key": "vouchers"}, "fields": {
        "f1": {"key": "Custom_Field_1_0", "type": "integer"},
        "f2": {"key": "Voucher_Date", "type": "date"}}}
    with db.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT organization_id::text, state, made_by, body "
            "FROM connection_semantic_models WHERE connection_id = CAST(:c AS uuid)"),
            {"c": cid}).one()
    assert row.organization_id == db.org_a and row.state == "draft" and row.made_by == "ai"
    body = row.body if isinstance(row.body, dict) else json.loads(row.body)
    assert shape_only(body) is None
    assert body["ai"]["entities"] == [{"key": "vouchers", "purpose": "invoice",
                                       "text": cat.PURPOSE_MEANINGS["invoice"]}]
    assert sorted(body["ai"]["fields"], key=lambda f: f["key"]) == [
        {"entity": "vouchers", "key": "Custom_Field_1_0", "unit": "count",
         "text": "Its unit is count."},
        {"entity": "vouchers", "key": "Voucher_Date", "meaning": "date",
         "text": "It is the main business date of a record."}]
    assert day.store == {
        f"cc:{db.org_a}:connection_map_model:requests:{mp._utc_date()}": "1"}


# ── 13. read_shape (SEM-13e-1, §10.10) ──────────────────────────────────────

_HASH_B = "ab" * 32
_HASH_C = "cd" * 32


def _ai_body() -> dict[str, Any]:
    """A shape-only body with one ``ai`` item, so ``made_by`` is ``ai``."""
    from gateway.crm_sync import catalogue as cat

    body = _body()
    item = {"key": "Sales", "purpose": "invoice"}
    body["ai"] = {"entities": [{**item, "text": cat.ai_description("entities", item)}]}
    return body


def _shape(row: Any) -> tuple | None:
    return None if row is None else (row.version, row.state, row.made_by)


async def test_13_b1b_read_shape_finds_an_old_draft_below_the_approved_version(db) -> None:
    """B1b. Hash A is on the draft v1, below the approved v2 of hash B.
    Mutation: read only the drafts above the approved version, and this
    fails."""
    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "save_draft", cid, _body("Sales register"), _HASH_B, False)
    await _call(db, db.org_a, "approve", cid, 2, "admin")
    assert _shape(await _call(db, db.org_a, "read_shape", cid, _HASH)) == (1, "draft", "code")
    assert _shape(await _call(db, db.org_a, "read_shape", cid, _HASH_B)) == (
        2, "approved", "code")


async def test_13_b1b_read_shape_finds_an_archived_row(db) -> None:
    """B1b. Hash A is on the archived v1. Mutation: read only the drafts
    above the approved version, and this fails."""
    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    await _call(db, db.org_a, "save_draft", cid, _body("Sales register"), _HASH_B, False)
    await _call(db, db.org_a, "approve", cid, 2, "admin")
    assert [r[2] for r in _rows(db, cid)] == ["archived", "approved"]
    assert _shape(await _call(db, db.org_a, "read_shape", cid, _HASH)) == (
        1, "archived", "code")


async def test_13_b2_read_shape_gives_the_newer_ai_draft_not_the_approved_row(db) -> None:
    """B2. An approved code-only v1 and a newer ``ai`` draft v2 share a hash.
    Mutation: prefer the approved row, and this fails."""
    cid = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "approve", cid, 1, "admin")
    await _call(db, db.org_a, "save_draft", cid, _ai_body(), _HASH, False)
    assert _shape(await _call(db, db.org_a, "read_shape", cid, _HASH)) == (2, "draft", "ai")


async def test_13_b3_read_shape_gives_the_highest_row_of_its_hash_and_none_else(
        db, monkeypatch) -> None:
    """B3, as the app role. Mutations: drop the hash, the connection or the
    flag check of the read, and its case fails. The policy and the
    ``_BOUND_ORG`` filter have their source cases in
    ``test_semantic_shape_only.py``."""
    from acb_common import get_settings

    cid = _connection(db, db.org_a)
    other = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "save_draft", cid, _body("Sales register"), _HASH, False)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH_B, False)
    # The highest row of the hash, in org A.
    assert _shape(await _call(db, db.org_a, "read_shape", cid, _HASH)) == (2, "draft", "code")
    # Another hash.
    assert await _call(db, db.org_a, "read_shape", cid, _HASH_C) is None
    # Another connection of the same org.
    assert await _call(db, db.org_a, "read_shape", other, _HASH) is None
    # Another org.
    assert await _call(db, db.org_b, "read_shape", cid, _HASH) is None
    # The flag off for org A.
    monkeypatch.setattr(get_settings(), "connection_model_orgs", db.org_b, raising=False)
    assert await _call(db, db.org_a, "read_shape", cid, _HASH) is None


# ── 14. read_model_row (SEM-13e-2, §10.10) ──────────────────────────────────


def _row(row: Any) -> tuple | None:
    return None if row is None else (row.version, row.state, row.made_by, row.shape_hash)


async def test_14_b3_read_model_row_gives_one_version_with_its_body_and_none_else(
        db, monkeypatch) -> None:
    """B3 for the read of a body, as the app role. Mutations: drop the
    connection, the version or the flag check of the read, and its case
    fails. The ``_BOUND_ORG`` filter and a bad id or version have their
    source cases in ``test_semantic_shape_only.py``."""
    from acb_common import get_settings

    cid = _connection(db, db.org_a)
    other = _connection(db, db.org_a)
    await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
    await _call(db, db.org_a, "save_draft", cid, _ai_body(), _HASH_B, False)
    await _call(db, db.org_a, "approve", cid, 2, "admin")
    # One version, in any state, with its body.
    first = await _call(db, db.org_a, "read_model_row", cid, 1)
    assert _row(first) == (1, "draft", "code", _HASH) and first.body == _body()
    # The highest version, with no version.
    top = await _call(db, db.org_a, "read_model_row", cid)
    assert _row(top) == (2, "approved", "ai", _HASH_B) and top.body == _ai_body()
    # A missing version.
    assert await _call(db, db.org_a, "read_model_row", cid, 3) is None
    # Another connection of the same org, by version and with no version.
    assert await _call(db, db.org_a, "read_model_row", other, 1) is None
    assert await _call(db, db.org_a, "read_model_row", other) is None
    # Another org.
    assert await _call(db, db.org_b, "read_model_row", cid, 1) is None
    assert await _call(db, db.org_b, "read_model_row", cid) is None
    # The flag off for org A.
    monkeypatch.setattr(get_settings(), "connection_model_orgs", db.org_b, raising=False)
    assert await _call(db, db.org_a, "read_model_row", cid) is None
    assert await _call(db, db.org_a, "read_model_row", cid, 1) is None


# ── 16. SEM-14b: the reads of the attach step ───────────────────────────────


async def test_16_a_read_that_fails_in_the_database_loses_its_own_model_only(
        db, monkeypatch) -> None:
    """A failed statement aborts a Postgres transaction. The savepoint of each
    read in ``_mcp_models`` keeps the reads after it alive. Mutation: remove
    the savepoint, and the third model is lost."""
    from types import SimpleNamespace

    from acb_common import get_settings
    from gateway.connections import semantic_model as sm
    from orchestrator import _tool_injection

    monkeypatch.setattr(get_settings(), "connected_systems_orgs", "*", raising=False)
    ids = {name: _connection(db, db.org_a) for name in ("one", "bad", "two")}
    for cid in ids.values():
        await _call(db, db.org_a, "save_draft", cid, _body(), _HASH, False)
        await _call(db, db.org_a, "approve", cid, 1, "admin")
    real = sm.read_approved

    async def read(session: Any, connection_id: Any) -> Any:
        if connection_id == ids["bad"]:
            await session.execute(text("SELECT 1/0"))
        return await real(session, connection_id)

    monkeypatch.setattr(sm, "read_approved", read)
    rows = [SimpleNamespace(name=name, connection_id=cid) for name, cid in ids.items()]
    async with tenant_engine_scope(_app_dsn(db)):
        out = await _tool_injection._mcp_models(db.org_a, rows, list(ids))
    assert out == {"one": _body(), "two": _body()}


# ── 18. SEM-20c: the approved rows of all sources (§10.13.6) ───────────────


async def _all_unbound(ns) -> Any:
    """``read_approved_all`` in a session of the app role with NO bound
    tenant."""
    from gateway.connections import semantic_model as sm
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    engine = create_async_engine(_app_dsn(ns))
    try:
        async with AsyncSession(engine) as s:
            return await sm.read_approved_all(s)
    finally:
        await engine.dispose()


async def test_18_read_approved_all_gives_the_families_of_the_bound_org_only(
        db, monkeypatch) -> None:
    """SEM-20c. Two orgs each save approved rows. ``read_approved_all`` in
    the session of one org gives its rows only, and the term family of two
    sources of org A holds no member of org B.
    Mutations: read with no bound org (``RESET app.tenant_id`` before the
    ``SELECT``), and org A loses its rows, so this fails. Drop the flag check,
    and the case of the flag off fails. Drop ``state =`` from ``_ALL_SQL``,
    and the draft shows, so this fails. The ``_BOUND_ORG`` filter has its
    source case in ``test_semantic_shape_only.py``."""
    from acb_common import get_settings
    from gateway.connections.profiler_types import TypeList
    from gateway.crm_sync.catalogue import model_types, type_text
    from gateway.crm_sync.terms import term_families

    types = TypeList(None, {"company": "An organization.", "person": "One human."})

    def body(entity: str, kind: str) -> dict[str, Any]:
        item = {"entity": entity, "type": kind, "why": "model", "sure": 0.9}
        return {"v": 1, "code": {"entities": [{"key": entity}]},
                "ai": {"types": [{**item, "text": type_text(item)}]}, "admin": {}}

    zoho, outside, draft = (_connection(db, db.org_a) for _ in range(3))
    other = _connection(db, db.org_b)
    for cid, entity in ((zoho, "customers"), (outside, "accounts")):
        await _call(db, db.org_a, "save_draft", cid, body(entity, "company"), _HASH, False)
        await _call(db, db.org_a, "approve", cid, 1, "admin")
    await _call(db, db.org_a, "save_draft", draft, body("people", "person"), _HASH, False)
    await _call(db, db.org_b, "save_draft", other, body("clients", "company"), _HASH, False)
    await _call(db, db.org_b, "approve", other, 1, "admin")

    def families(rows: list[Any]) -> list[Any]:
        maps = [(r.connection_id, model_types(r.body, types.types)) for r in rows]
        return term_families(maps, types)[0]

    def org_of(cids: list[str]) -> set[str]:
        with db.admin_engine.connect() as c:
            return {r[0] for r in c.execute(text(
                "SELECT DISTINCT organization_id::text FROM connection_semantic_models "
                "WHERE connection_id = ANY(CAST(:c AS uuid[]))"), {"c": cids})}

    rows_a = await _call(db, db.org_a, "read_approved_all")
    ids_a = [r.connection_id for r in rows_a]
    assert {zoho, outside} <= set(ids_a) and ids_a == sorted(ids_a)
    assert draft not in ids_a and other not in ids_a
    assert org_of(ids_a) == {db.org_a}
    got = {r.connection_id: r for r in rows_a}
    assert got[zoho].version == 1 and got[zoho].body == body("customers", "company")
    (family_a,) = [f for f in families(rows_a) if {zoho, outside} & {c for c, _ in f.members}]
    assert family_a.type == "company"
    assert {(zoho, "customers"), (outside, "accounts")} <= set(family_a.members)
    assert all(c != other for f in families(rows_a) for c, _ in f.members)

    rows_b = await _call(db, db.org_b, "read_approved_all")
    ids_b = [r.connection_id for r in rows_b]
    assert other in ids_b and not {zoho, outside, draft} & set(ids_b)
    assert org_of(ids_b) == {db.org_b}
    assert all(c not in (zoho, outside) for f in families(rows_b) for c, _ in f.members)

    # The rows exist for the superuser, so the hide is the work of RLS.
    assert org_of([zoho, outside, other]) == {db.org_a, db.org_b}
    # No bound tenant reads nothing.
    assert await _all_unbound(db) == []
    # The flag off for org A.
    monkeypatch.setattr(get_settings(), "connection_model_orgs", db.org_b, raising=False)
    assert await _call(db, db.org_a, "read_approved_all") == []
    assert other in [r.connection_id for r in await _call(db, db.org_b, "read_approved_all")]
