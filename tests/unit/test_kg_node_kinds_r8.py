"""R8 — the five node kinds of CI-R1c on a real database (task 4172).

Spec: ``project-docs/specs/knowledge_graph.md`` §3.1a. Migration:
``infra/postgres/521_kb_links_node_kinds_ci_r1c.sql``. The checks with no
database are in ``tests/unit/test_kg_node_kinds.py`` and
``tests/unit/test_kg_links_writer.py``.

Against a REAL Postgres with migration 521, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS):

1. each new kind writes as the source and as the target of a graph row, and
   ``graph.read_edges`` reads it back in both directions;
2. a kind that is not a node kind is still refused by the CHECK;
3. org B reads no row of org A that names a new kind.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_kb_pages_r8 import (  # noqa: F401
    CAPABILITY,
    _address,
    _app_dsn,
    _assert_non_priv,
    _principal,
    ns,
)

# ⚠️ Every test here needs the real database. Without this gate the suite
# ERRORS where no ladder URL is set (the deploy run), and the deploy stops.
pytestmark = _DB_GATE

NEW_KINDS = ("project", "calendar_event", "document", "studio_record", "connection_record")
RELATION = "kg_r1c_probe"

_INSERT = (
    "INSERT INTO kb_links (organization_id, page_id, source_kind, source_id, "
    "relation, target_kind, target_id, provenance, confidence, created_by) "
    "VALUES (CAST(:org AS uuid), NULL, :sk, :s, :rel, :tk, :t, 'EXTRACTED', 1.0, "
    "'system')"
)


def _rid(kind: str) -> str:
    # A connection record id is '<connection_id>:<record key>', as text (§3.1a).
    if kind == "connection_record":
        return f"{uuid.uuid4()}:CUST-{uuid.uuid4().hex[:6]}"
    return str(uuid.uuid4())


async def _in_org(p: Any, org: str, fn: Any) -> Any:
    """Run ``fn(db)`` in ``tenant_session(org)``, as the app role."""
    from acb_common.db import clear_tenant, release_tenant, tenant_session

    from tests.unit._tenant_ladder import tenant_engine_scope

    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)), tenant_session(org) as db:
            return await fn(db)
    finally:
        release_tenant(scope)


def _manager(org: str) -> Any:
    return _principal(_address("admin"), org, CAPABILITY)


@pytest.fixture
def kinds(ns):  # noqa: F811 — a fixture
    yield ns
    with ns.admin_engine.begin() as c:
        c.execute(text("DELETE FROM kb_links WHERE relation = :r"), {"r": RELATION})


@_DB_GATE
async def test_each_new_kind_writes_and_reads_both_ways(kinds, app_engine) -> None:  # noqa: F811
    from gateway.kb_entities import graph

    _assert_non_priv(app_engine)
    admin = _manager(kinds.org_a)
    for kind in NEW_KINDS:
        assert kind in graph.NODE_KINDS
        rid, task = _rid(kind), str(uuid.uuid4())

        async def write(db: Any, kind: str = kind, rid: str = rid, task: str = task) -> None:
            org = kinds.org_a
            await db.execute(text(_INSERT), {"org": org, "sk": kind, "s": rid,
                                             "rel": RELATION, "tk": "task", "t": task})
            await db.execute(text(_INSERT), {"org": org, "sk": "task", "s": task,
                                             "rel": RELATION, "tk": kind, "t": rid})
            await db.commit()

        await _in_org(kinds, kinds.org_a, write)
        edges = await _in_org(kinds, kinds.org_a,
                              lambda db, k=kind, r=rid: graph.read_edges(db, admin, k, r))
        ends = {(e.source_kind, e.target_kind) for e in edges if e.relation == RELATION}
        assert ends == {(kind, "task"), ("task", kind)}, kind


@_DB_GATE
async def test_a_kind_that_is_no_node_is_still_refused(kinds) -> None:
    for column in ("sk", "tk"):
        params = {"org": kinds.org_a, "sk": "task", "s": str(uuid.uuid4()),
                  "rel": RELATION, "tk": "task", "t": str(uuid.uuid4())}
        params[column] = "invoice"  # not a node kind yet (§3.1a, "Not now")

        async def write(db: Any, params: dict[str, Any] = params) -> None:
            await db.execute(text(_INSERT), params)
            await db.commit()

        with pytest.raises(DBAPIError, match="kind_check"):
            await _in_org(kinds, kinds.org_a, write)


@_DB_GATE
async def test_org_b_reads_no_new_kind_row_of_org_a(kinds) -> None:
    from gateway.kb_entities import graph

    rid, task = _rid("connection_record"), str(uuid.uuid4())

    async def write(db: Any) -> None:
        await db.execute(text(_INSERT), {"org": kinds.org_a, "sk": "connection_record",
                                         "s": rid, "rel": RELATION, "tk": "task", "t": task})
        await db.commit()

    await _in_org(kinds, kinds.org_a, write)
    admin_a, admin_b = _manager(kinds.org_a), _manager(kinds.org_b)
    seen_a = await _in_org(kinds, kinds.org_a,
                           lambda db: graph.read_edges(db, admin_a, "connection_record", rid))
    seen_b = await _in_org(kinds, kinds.org_b,
                           lambda db: graph.read_edges(db, admin_b, "connection_record", rid))
    assert len(seen_a) == 1
    assert seen_b == []

    async def count(db: Any) -> int:
        return (await db.execute(text(
            "SELECT count(*) FROM kb_links WHERE source_kind = 'connection_record' "
            "AND source_id = :s"), {"s": rid})).scalar_one()

    assert await _in_org(kinds, kinds.org_b, count) == 0
