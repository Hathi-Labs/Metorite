"""The check of a relation to an object of a system package (WS-OPS OPM-1f, R8).

Spec: ``project-docs/specs/operations_apps.md`` §13 row OPM-1f (task 4736) and
OPS-Q5 (option a). Code: ``objects_store._check_cross_relations`` and
``_CROSS_TARGETS_SQL``. The door half (the ``operations`` item form) is in
``test_ops_listings_r8.py``.

The store runs as the app role with no BYPASSRLS, so FORCE RLS binds each
statement. Without the database every test here SKIPS, and the run reads
green. A skip is not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_cross_package_relation_r8.py -v -rs

**Acceptance (the §13 row).**

a. A create or an update with a covered id that names no record refuses with a
   ``FieldError`` on the key (the door answers 422 ``field_invalid``).
b. A live product passes, and its upper-case id passes too.
c. A product of another org refuses with the same text.
d. A product that the row rule of the target object hides refuses with the
   same text. So does a deleted product, a malformed id and an org with no
   catalog anchor. A role of the source package never reads the target.
e. A relation inside one package, and to ``crm.company`` or ``crm.account``,
   behaves as before, and runs no statement of the check.
f. An update that keeps a dangling id passes.
g. A batch of 50 creates runs 2 statements of the check: 1 resolve and 1 read.
   The test prints the time of the batch.
h. A timeout in the check gives ``query_timeout``, and the batch store fails
   only the item with the bad id.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import studio_query
from acb_common.db import bind_tenant, get_engine, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from acb_common.studio_fields import FieldError
from gateway.routes.crm import products as crm_products
from gateway.studio import batch_store
from gateway.studio import objects_store as store
from gateway.studio.objects_store import BatchError, Write
from sqlalchemy import event, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@opm1f.test"
ZED = f"zed.{TAG}@opm1f.test"
_VIEWER = Viewer(ANA)

_PACKAGE_INSERT = (
    "INSERT INTO apps (slug, name, owner_email, workspace_path, organization_id, "
    "format, manifest) VALUES (:s, 'opm1f', :oe, '', CAST(:org AS uuid), 'manifest', "
    "CAST(:manifest AS jsonb)) RETURNING id"
)
_PACKAGE_MANIFEST = json.dumps(
    {"studio": 1, "id": "opm1f", "name": "opm1f", "purpose": "The OPM-1f R8 suite."})

_SITE = [{"key": "name", "type": "text"}]
_VISIT = [
    {"key": "name", "type": "text"},
    {"key": "product", "type": "relation", "to": "crm.product"},
    {"key": "products", "type": "relation", "to": "crm.product", "many": True},
    {"key": "account", "type": "relation", "to": "crm.account"},
    {"key": "company", "type": "relation", "to": "crm.company"},
    {"key": "site", "type": "relation", "to": "site"},
]

#: The markers of the two statements of the check, as the driver sees them.
_RESOLVE = "FROM apps a JOIN studio_objects o ON"
_READ = "SELECT id::text FROM studio_records WHERE organization_id"


def _text(key: str) -> str:
    return f"Field `{key}` names no `crm.product` record that you can read."


def _dsn(url: Any) -> str:
    return url.render_as_string(hide_password=False)


@pytest.fixture
def world(promoted):  # noqa: F811
    """A package of Ana in org A with the objects `site` and `visit`. Org A holds
    two products, and org B holds one. Teardown deletes the package and the
    catalog anchor of both orgs, with their objects and records."""
    p = promoted
    run = uuid.uuid4().hex[:6]
    slug = f"opm1f-{TAG}-{run}"
    with p.admin_engine.begin() as c:
        pid = str(c.execute(text(_PACKAGE_INSERT), {
            "s": slug, "oe": ANA, "org": p.org_a, "manifest": _PACKAGE_MANIFEST}).scalar_one())
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, pid=pid)

    async def setup() -> None:
        async with tenant_session(w.a) as db:
            site = await store.define_object(db, ANA, package_id=pid, name="site", fields=_SITE)
            visit = await store.define_object(db, ANA, package_id=pid, name="visit",
                                              fields=_VISIT)
        assert site is not None and visit is not None
        w.site, w.visit = site.id, visit.id
        w.p1 = await _add_product(w.a, ANA)
        w.p2 = await _add_product(w.a, ANA)
        w.pb = await _add_product(w.b, ZED)

    _go(w, setup)
    yield w
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM studio_objects WHERE package_id = CAST(:p AS uuid)"),
                  {"p": pid})
        c.execute(text("DELETE FROM apps WHERE id = CAST(:p AS uuid)"), {"p": pid})
        c.execute(text("DELETE FROM apps WHERE owner_email = 'system:crm' "
                       "AND organization_id = ANY(CAST(:orgs AS uuid[]))"),
                  {"orgs": [p.org_a, p.org_b]})


def _go(w: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    """Run ``fn()`` in a new event loop, on the app role's engine."""
    async def go() -> Any:
        async with tenant_engine_scope(_dsn(w.p.app_url)):
            return await fn()
    return asyncio.run(go())


async def _add_product(org: str, email: str) -> str:
    """One catalog product, through the one write path of a product."""
    token = bind_tenant(org)
    try:
        async with tenant_session(org) as db:
            record = await crm_products.add_product(db, Viewer(email), {
                "sku": f"SKU-{uuid.uuid4().hex[:12]}", "name": "Part"})
    finally:
        release_tenant(token)
    return record.id


async def _write(w: Any, *writes: Write, seen: list[str] | None = None,
                 viewer: Viewer = _VIEWER) -> list[Any]:
    """One batch of Ana in org A. *seen* collects each statement of the batch."""
    eng = get_engine().sync_engine

    def _on(conn: Any, cursor: Any, statement: str, *a: Any) -> None:
        if seen is not None:
            seen.append(statement)

    async with tenant_session(w.a) as db:
        event.listen(eng, "before_cursor_execute", _on)
        try:
            return await store.apply_writes(db, ANA, package_id=w.pid, writes=list(writes),
                                            viewer=viewer)
        finally:
            event.remove(eng, "before_cursor_execute", _on)


def _create(w: Any, data: dict[str, Any]) -> Write:
    return Write("create", w.visit, data={"name": "Visit", **data})


def _refused(w: Any, *writes: Write, seen: list[str] | None = None,
             viewer: Viewer = _VIEWER) -> BatchError:
    with pytest.raises(BatchError) as caught:
        _go(w, lambda: _write(w, *writes, seen=seen, viewer=viewer))
    return caught.value


def _visits(w: Any) -> int:
    with w.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM studio_records WHERE object_id = CAST(:o AS uuid)"),
            {"o": w.visit}).scalar_one())


def _check_statements(seen: list[str]) -> tuple[int, int]:
    return (sum(_RESOLVE in s for s in seen),
            sum(s.lstrip().startswith(_READ) for s in seen))


def _assert_refused(err: BatchError, key: str, *ids: str) -> None:
    assert isinstance(err.cause, FieldError), repr(err.cause)
    assert err.cause.field == key
    assert err.cause.message == _text(key)
    for rid in ids:
        assert rid not in err.cause.message and rid.lower() not in str(err).lower()


async def _product_object(w: Any) -> tuple[str, str]:
    """The catalog anchor of org A and its product object."""
    async with tenant_session(w.a) as db:
        row = (await db.execute(text(
            "SELECT a.id::text, o.id::text FROM apps a JOIN studio_objects o "
            "ON o.package_id = a.id AND o.name = 'product' "
            "WHERE a.owner_email = 'system:crm'"))).one()
    return str(row[0]), str(row[1])


# ── a, b. A live product passes, a missing one refuses ────────────────────


def test_r8_a_live_product_passes_and_its_upper_case_id_too(world) -> None:
    w = world
    seen: list[str] = []
    made = _go(w, lambda: _write(
        w, _create(w, {"product": {"id": w.p1}}),
        _create(w, {"product": {"id": w.p1.upper()}, "products": [
            {"id": w.p1}, {"id": w.p2.upper()}]}), seen=seen))
    assert len(made) == 2 and _visits(w) == 2
    # One target object: one resolve and one read, for two fields and two writes.
    assert _check_statements(seen) == (1, 1)


def test_r8_an_id_that_names_no_product_refuses_on_the_key(world) -> None:
    w = world
    ghost = str(uuid.uuid4())
    err = _refused(w, _create(w, {"product": {"id": w.p1}}), _create(w, {"product": {"id": ghost}}))
    _assert_refused(err, "product", ghost)
    assert err.index == 1
    # A `many` field checks each id.
    err = _refused(w, _create(w, {"products": [{"id": w.p1}, {"id": ghost}]}))
    _assert_refused(err, "products", ghost)
    assert _visits(w) == 0


def test_r8_a_single_create_raises_the_field_error_and_never_answers_none(world) -> None:
    """`_one_write` turns `RecordNotFound` into None. The check raises a
    `FieldError`, so a single create refuses and never reads as a missing record."""
    w = world
    ghost = str(uuid.uuid4())

    async def go() -> Any:
        async with tenant_session(w.a) as db:
            return await store.create_record(db, ANA, w.visit, {"product": {"id": ghost}},
                                             package_id=w.pid, viewer=_VIEWER)

    with pytest.raises(FieldError) as caught:
        _go(w, go)
    assert caught.value.field == "product" and caught.value.message == _text("product")


# ── c. Another org ────────────────────────────────────────────────────────


def test_r8_a_product_of_another_org_refuses_with_the_same_text(world) -> None:
    w = world
    err = _refused(w, _create(w, {"product": {"id": w.pb}}))
    _assert_refused(err, "product", w.pb)
    assert _visits(w) == 0


# ── d. Hidden, deleted, malformed, no anchor ──────────────────────────────


def test_r8_a_product_that_the_target_row_rule_hides_refuses(world) -> None:
    """The test sets `access` on the product object. Ana has no role there, so
    she reads no product, also as the owner of the source package."""
    w = world

    async def close() -> None:
        pkg, oid = await _product_object(w)
        async with tenant_session(w.a) as db:
            done = await store.set_access(db, oid, [{"role": "buyer", "read": "all"}],
                                          package_id=pkg)
        assert done is not None

    _go(w, close)
    seen: list[str] = []
    err = _refused(w, _create(w, {"product": {"id": w.p1}}), seen=seen)
    _assert_refused(err, "product", w.p1)
    # The rule refuses before the read: the resolve runs, the read does not.
    assert _check_statements(seen) == (1, 0)
    assert _visits(w) == 0


def test_r8_a_role_of_the_source_package_never_reads_the_target(world) -> None:
    """The check reads the target as `Viewer(email)` with NO roles. A role
    belongs to the source package. So a viewer with the role `stock_clerk`
    still reads no product, also when a grant of the product object names a
    role with the same name. The resolve runs, and the read does not."""
    w = world

    async def close() -> None:
        pkg, oid = await _product_object(w)
        async with tenant_session(w.a) as db:
            done = await store.set_access(db, oid, [{"role": "stock_clerk", "read": "all"}],
                                          package_id=pkg)
        assert done is not None

    _go(w, close)
    clerk = Viewer(ANA, roles=frozenset({"stock_clerk"}))
    seen: list[str] = []
    err = _refused(w, _create(w, {"product": {"id": w.p1}}), seen=seen, viewer=clerk)
    _assert_refused(err, "product", w.p1)
    assert _check_statements(seen) == (1, 0)
    assert _visits(w) == 0


def test_r8_a_deleted_product_refuses_with_the_same_text(world) -> None:
    w = world

    async def drop() -> None:
        pkg, oid = await _product_object(w)
        async with tenant_session(w.a) as db:
            assert await store.delete_record(db, ANA, oid, w.p2, package_id=pkg,
                                             viewer=_VIEWER) is True

    _go(w, drop)
    err = _refused(w, _create(w, {"product": {"id": w.p2}}))
    _assert_refused(err, "product", w.p2)


@pytest.mark.parametrize("bad", ["abc", "urn:uuid:{}", "uuid:{}", "{}.x"])
def test_r8_an_id_that_is_not_a_uuid_refuses_before_any_statement(world, bad) -> None:
    w = world
    raw = bad.format(w.p1)
    seen: list[str] = []
    err = _refused(w, _create(w, {"product": {"id": raw}}), seen=seen)
    _assert_refused(err, "product", raw)
    assert _check_statements(seen) == (0, 0)


def test_r8_an_org_with_no_catalog_anchor_refuses(world) -> None:
    """The covered set comes from `SYSTEM_MANIFESTS`, not from the database. So
    a missing anchor row refuses each covered id, and never passes it."""
    w = world
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM apps WHERE owner_email = 'system:crm' "
                       "AND organization_id = CAST(:o AS uuid)"), {"o": w.a})
    seen: list[str] = []
    err = _refused(w, _create(w, {"product": {"id": w.p1}}), seen=seen)
    _assert_refused(err, "product", w.p1)
    assert _check_statements(seen) == (1, 0)
    with w.p.admin_engine.connect() as c:
        anchors = int(c.execute(text(
            "SELECT count(*) FROM apps WHERE owner_email = 'system:crm' "
            "AND organization_id = CAST(:o AS uuid)"), {"o": w.a}).scalar_one())
    assert anchors == 0, "the check never makes the anchor row"


# ── e. The targets that the check does not cover ──────────────────────────


def test_r8_one_package_and_core_crm_targets_behave_as_before(world) -> None:
    w = world
    seen: list[str] = []
    made = _go(w, lambda: _write(w, _create(w, {
        "account": {"id": "acct-1"}, "company": {"id": str(uuid.uuid4())},
        "site": {"id": str(uuid.uuid4())}}), seen=seen))
    assert len(made) == 1 and _visits(w) == 1
    assert _check_statements(seen) == (0, 0)


# ── f. An update that keeps a dangling id ─────────────────────────────────


def test_r8_an_update_that_keeps_a_dangling_id_passes(world) -> None:
    w = world
    (made,) = _go(w, lambda: _write(w, _create(w, {"product": {"id": w.p1},
                                                   "products": [{"id": w.p1}]})))

    async def drop() -> None:
        pkg, oid = await _product_object(w)
        async with tenant_session(w.a) as db:
            assert await store.delete_record(db, ANA, oid, w.p1, package_id=pkg,
                                             viewer=_VIEWER) is True

    _go(w, drop)
    # Another field changes, and the dangling id stays: no check.
    seen: list[str] = []
    _go(w, lambda: _write(w, Write("update", w.visit, made.id, {"name": "Renamed"}), seen=seen))
    assert _check_statements(seen) == (0, 0)
    # The same id in capitals is no change of the relation.
    _go(w, lambda: _write(w, Write("update", w.visit, made.id, {
        "product": {"id": w.p1.upper()}, "products": [{"id": w.p1}, {"id": w.p2}]})))
    # A new dangling id refuses. A live one passes.
    ghost = str(uuid.uuid4())
    err = _refused(w, Write("update", w.visit, made.id, {"product": {"id": ghost}}))
    _assert_refused(err, "product", ghost)
    _go(w, lambda: _write(w, Write("update", w.visit, made.id, {"product": {"id": w.p2}})))
    # A null value checks nothing.
    _go(w, lambda: _write(w, Write("update", w.visit, made.id, {"product": None})))


# ── g. The cost ───────────────────────────────────────────────────────────


def test_r8_fifty_creates_run_two_statements_of_the_check(world) -> None:
    w = world
    plain: list[str] = []
    checked: list[str] = []
    start = time.perf_counter()
    _go(w, lambda: _write(w, *[_create(w, {}) for _ in range(50)], seen=plain))
    plain_s = time.perf_counter() - start
    start = time.perf_counter()
    _go(w, lambda: _write(w, *[_create(w, {"product": {"id": (w.p1, w.p2)[i % 2]}})
                               for i in range(50)], seen=checked))
    checked_s = time.perf_counter() - start
    assert _check_statements(plain) == (0, 0)
    assert _check_statements(checked) == (1, 1)
    print(f"\nOPM-1f: 50 creates with no covered value: {len(plain)} statements, "
          f"{plain_s * 1000:.0f} ms. With a covered value: {len(checked)} statements, "
          f"{checked_s * 1000:.0f} ms.")
    assert _visits(w) == 100


# ── h. The deadline and the batch store ───────────────────────────────────


def test_r8_a_timeout_in_the_check_gives_query_timeout(world, monkeypatch) -> None:
    w = world
    monkeypatch.setattr(studio_query, "TIMEOUT_MS", 0)
    err = _refused(w, _create(w, {"product": {"id": w.p1}}))
    assert isinstance(err.cause, studio_query.QueryError)
    assert err.cause.code == studio_query.TIMEOUT
    assert _visits(w) == 0


def test_r8_the_batch_store_fails_only_the_item_with_the_bad_id(world) -> None:
    w = world
    ghost = str(uuid.uuid4())
    items = {key: (_create(w, {"product": {"id": rid}}),)
             for key, rid in (("one", w.p1), ("two", ghost), ("three", w.p2))}

    async def go() -> batch_store.ChunkResult:
        async with tenant_session(w.a) as db:
            made = await batch_store.open_batch(
                db, ANA, package_id=w.pid, action="visit_create",
                items=[batch_store.BatchItem(k, v) for k, v in items.items()])
        async with tenant_session(w.a) as db:
            return await batch_store.run_chunk(db, ANA, made.id, items, viewer=_VIEWER)

    result = _go(w, go)
    assert set(result.written) == {"one", "three"}
    assert result.failed == {"two": "FieldError"}
    assert _visits(w) == 2


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_studio_cross_package_relation_r8.py" in r8_lists.must_run()
