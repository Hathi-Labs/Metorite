"""WS-STU C23b-1 — the code list store, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/C23b.md``. Code:
``gateway/studio/code_lists_store.py`` and the migration that adds
``studio_code_lists`` and ``studio_codes`` (616 at build). The hermetic twin
is ``tests/unit/test_studio_code_lists.py``.

The store runs on a phase-4 promoted scratch database, as the non-privileged
app role, so FORCE RLS binds each statement. Org A imports a list of 50,000
made-up codes (``X-00001`` to ``X-50000``, made by ``generate_series``). NO
code of a real code system is in this file.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_code_lists_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**The time limit.** The row asks for less than 300 ms for a search of a list
of 50,000 codes. The box that runs this suite is often loaded, so the test
takes the MEDIAN of several warm runs of the store call, and each run is the
whole call (the list read and both statements).

**R7: red first, then mutate.** Each mutation ran on 2026-12-04, and each
named test went red.

* M1. ``escape_like`` returns the query as it is:
  ``test_r8_a_second_import_replaces_the_codes`` (and the next test, which
  reads its list) go red.
* M2. ``_IN_PREFIX`` reads ``lower(code)`` in place of the stored
  ``code_key``: ``test_r8_the_prefix_search_uses_its_index_under_the_app_role``
  goes red, because ``lower()`` is not leakproof and the range becomes a
  filter.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import time
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from gateway.studio import code_lists_store as store
from gateway.studio.code_lists_store import CodeListError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

BIG = "X-SYS"
SMALL = "X-SMALL"
BAD = "X-BAD"
SIZE = 50_000
LICENCE = "Made-up list for the tests. No licence applies."
ANA = "Ana@Example.test"
ZED = "zed@example.test"
#: Ten made-up words. A display is ``Made-up finding <n> <word>``.
WORDS = ("amber", "birch", "cedar", "delta", "ember", "fjord", "grove", "heath",
         "inlet", "juniper")
LIMIT_MS = 300.0
WARM_RUNS = 7


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    """Run ``fn()`` in a new event loop, on the app role's engine."""
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


def _sqlstate(exc: DBAPIError) -> str | None:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    """Org A holds the list ``X-SYS`` of 50,000 made-up codes, imported by the
    store as the app role. The rows come from ``generate_series``."""
    p = promoted
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    words = "ARRAY[" + ", ".join(f"'{x}'" for x in WORDS) + "]"
    with p.admin_engine.connect() as c:
        rows = [tuple(r) for r in c.execute(text(
            "SELECT 'X-' || lpad(i::text, 5, '0'), "
            "'Made-up finding ' || lpad(i::text, 5, '0') || ' ' || "
            f"({words})[1 + i % 10] "
            f"FROM generate_series(1, {SIZE}) AS i ORDER BY i")).all()]
    assert len(rows) == SIZE

    async def load() -> Any:
        async with tenant_session(w.a) as db:
            return await store.import_list(
                db, system=BIG, name="Made-up findings", licence_note=LICENCE,
                rows=rows, imported_by=ANA)

    started = time.perf_counter()
    w.head = _run(w, load)
    w.import_ms = (time.perf_counter() - started) * 1000
    with p.admin_engine.begin() as c:
        c.execute(text("ANALYZE studio_code_lists"))
        c.execute(text("ANALYZE studio_codes"))
    return w


async def _search(org: str, system: str, q: str, limit: int = 20) -> Any:
    async with tenant_session(org) as db:
        return await store.search(db, system=system, q=q, limit=limit)


def _median_ms(world: Any, org: str, system: str, q: str) -> tuple[float, Any]:
    async def go() -> tuple[float, Any]:
        await _search(org, system, q)
        await _search(org, system, q)
        times: list[float] = []
        got = None
        for _ in range(WARM_RUNS):
            started = time.perf_counter()
            got = await _search(org, system, q)
            times.append((time.perf_counter() - started) * 1000)
        return statistics.median(times), got
    return _run(world, go)


# ── The tables ─────────────────────────────────────────────────────────────


def test_r8_both_tables_force_rls_and_hold_the_org_of_the_session(world) -> None:
    with world.p.admin_engine.connect() as c:
        for table in ("studio_code_lists", "studio_codes"):
            row = c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE oid = CAST(:t AS regclass)"), {"t": table}).one()
            assert tuple(row) == (True, True), table
        orgs = c.execute(text(
            "SELECT DISTINCT organization_id::text FROM studio_codes "
            "WHERE list_id = CAST(:l AS uuid)"), {"l": world.head.id}).scalars().all()
        count = c.execute(text(
            "SELECT count(*) FROM studio_codes WHERE list_id = CAST(:l AS uuid)"),
            {"l": world.head.id}).scalar_one()
    assert orgs == [world.a]
    assert count == SIZE


def test_r8_the_import_writes_the_head_with_the_licence(world) -> None:
    async def go() -> Any:
        async with tenant_session(world.a) as db:
            return await store.get_list(db, BIG)

    head = _run(world, go)
    assert head is not None and head.id == world.head.id
    assert head.code_count == SIZE and head.licence_note == LICENCE
    assert head.imported_by == ANA.lower() and head.name == "Made-up findings"
    print(f"\nimport of {SIZE} codes: {world.import_ms:.0f} ms")


# ── The search ─────────────────────────────────────────────────────────────


def test_r8_a_prefix_search_answers_under_the_limit(world) -> None:
    ms, got = _median_ms(world, world.a, BIG, "x-0424")
    print(f"\nprefix search, median of {WARM_RUNS} warm runs: {ms:.1f} ms")
    assert [c.code for c in got.codes] == [f"X-0424{i}" for i in range(10)]
    assert got.licence_note == LICENCE and got.system == BIG
    assert ms < LIMIT_MS, ms


def test_r8_a_display_search_answers_under_the_limit(world) -> None:
    ms, got = _median_ms(world, world.a, BIG, "finding 04242")
    print(f"\ndisplay search, median of {WARM_RUNS} warm runs: {ms:.1f} ms")
    assert [(c.code, c.display) for c in got.codes] == [
        ("X-04242", "Made-up finding 04242 cedar")]
    assert got.licence_note == LICENCE
    assert ms < LIMIT_MS, ms


def test_r8_a_broad_display_search_answers_under_the_limit(world) -> None:
    """One word in 10 rows matches 5,000 codes. The answer is the first 20."""
    ms, got = _median_ms(world, world.a, BIG, "Juniper")
    print(f"\nbroad display search, median of {WARM_RUNS} warm runs: {ms:.1f} ms")
    assert len(got.codes) == 20
    assert all(c.display.endswith("juniper") for c in got.codes)
    assert got.codes[0].code == "X-00009"
    assert ms < LIMIT_MS, ms


def _plan(world: Any, sql: str, binds: dict[str, Any]) -> str:
    async def go() -> str:
        async with tenant_session(world.a) as db:
            rows = (await db.execute(text("EXPLAIN (FORMAT JSON) " + sql), binds)).all()
        value = rows[0][0]
        return value if isinstance(value, str) else json.dumps(value)
    return _run(world, go)


def _nodes(plan: Any) -> list[dict[str, Any]]:
    """Each node of a JSON plan."""
    out: list[dict[str, Any]] = []
    todo = [step["Plan"] for step in plan]
    while todo:
        node = todo.pop()
        out.append(node)
        todo.extend(node.get("Plans", []))
    return out


def _binds(world: Any, q: str) -> dict[str, Any]:
    return {"lid": world.head.id, "p": q, "q": store.escape_like(q), "n": 20}


def test_r8_the_prefix_search_uses_its_index_under_the_app_role(world) -> None:
    """The app role runs EXPLAIN with RLS on and the tenant bound. The range
    on ``code_key`` is leakproof, so it is an index condition."""
    with world.p.admin_engine.connect() as c:
        bypass = c.execute(text(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = :r"),
            {"r": world.p.app_url.username}).scalar_one()
    assert bypass is False
    plan = _plan(world, store._PREFIX_SQL, _binds(world, "x-0424"))
    [scan] = [n for n in _nodes(json.loads(plan))
              if n.get("Index Name") == "studio_codes_prefix_idx"]
    assert "code_key >=" in scan["Index Cond"] and "code_key <" in scan["Index Cond"], scan
    assert "Filter" not in scan, scan
    assert "Seq Scan" not in plan and '"Sort"' not in plan, plan


def test_r8_the_display_search_is_a_scan_of_one_list(world) -> None:
    """The display search is a substring match with no index of its own. LIKE
    is not leakproof, so under FORCE RLS no index could serve it as the app
    role (docs/rls_and_indexes.md). With the sequential scan off, the plan of
    the app role reads the rows of one list by the key of the table, and the
    LIKE is a filter. The time is the tests above. No GIN index exists on
    ``studio_codes``."""
    with world.p.admin_engine.connect() as c:
        methods = c.execute(text(
            "SELECT am.amname FROM pg_index i JOIN pg_class x ON x.oid = i.indexrelid "
            "JOIN pg_am am ON am.oid = x.relam "
            "WHERE i.indrelid = CAST('studio_codes' AS regclass)")).scalars().all()
    assert set(methods) == {"btree"}, methods
    sql = "EXPLAIN (FORMAT JSON) " + store._DISPLAY_SQL
    binds = _binds(world, "finding 04242")

    async def go() -> str:
        async with tenant_session(world.a) as db:
            await db.execute(text("SET LOCAL enable_seqscan = off"))
            value = (await db.execute(text(sql), binds)).scalar_one()
        return value if isinstance(value, str) else json.dumps(value)

    plan = json.loads(_run(world, go))
    scans = [n for n in _nodes(plan) if "Index Cond" in n]
    assert scans and all("list_id" in n["Index Cond"] for n in scans), plan
    assert all("display" not in n["Index Cond"] for n in scans), plan


# ── A second import, and the wildcards ─────────────────────────────────────


def test_r8_a_second_import_replaces_the_codes(world) -> None:
    async def go() -> Any:
        async with tenant_session(world.a) as db:
            first = await store.import_list(
                db, system=SMALL, name="Small list", licence_note=None,
                rows=[("X_1", "Under score"), ("XA1", "Letter A"), ("X%1", "Per cent"),
                      ("X-9", "Gone soon")], imported_by=ANA)
        async with tenant_session(world.a) as db:
            second = await store.import_list(
                db, system=SMALL, name="Small list two", licence_note="  ",
                rows=[("X_1", "Under score"), ("XA1", "Letter A"), ("X%1", "Per cent"),
                      ("Y-1", "Fixed item")],
                imported_by=ANA)
        return (first, second, await _search(world.a, SMALL, "X_"),
                await _search(world.a, SMALL, "x%"), await _search(world.a, SMALL, "X-9"),
                await _search(world.a, SMALL, ""))

    first, second, under, cent, gone, empty = _run(world, go)
    assert second.id == first.id and second.code_count == 4
    assert second.name == "Small list two" and second.licence_note is None
    assert [c.code for c in under.codes] == ["X_1"]
    assert [c.code for c in cent.codes] == ["X%1"]
    assert gone.codes == () and empty.codes == ()
    assert under.licence_note is None


def test_r8_a_bad_code_is_refused(world) -> None:
    """Independent of the other tests: it imports its own list ``X-BAD``.
    The store and the CHECK agree on the control characters: U+0001 to
    U+001F and U+007F are refused, and a C1 character (U+0080 to U+009F)
    passes both."""
    c1 = "X\u00851"

    async def store_says(rows: list[tuple[str, str]]) -> str:
        async with tenant_session(world.a) as db:
            try:
                head = await store.import_list(db, system=BAD, name="Bad", licence_note=None,
                                               rows=rows, imported_by=ANA)
            except CodeListError as exc:
                return str(exc)
        return f"taken {head.code_count}"

    async def check_says(lid: str, code: str, key: str | None = None) -> str | None:
        try:
            async with tenant_session(world.a) as db:
                await db.execute(text(
                    "INSERT INTO studio_codes (list_id, code, code_key, display) "
                    "VALUES (CAST(:l AS uuid), :c, COALESCE(:k, lower(:c)), 'd')"),
                    {"l": lid, "c": code, "k": key})
        except DBAPIError as exc:
            return _sqlstate(exc)
        return None

    async def go() -> Any:
        good = await store_says([("X-1", "ok")])
        async with tenant_session(world.a) as db:
            lid = (await store.get_list(db, BAD)).id
        return (good, await store_says([("X-1", "ok"), ("X-2 ", "space")]),
                await store_says([("X-1", "ok"), ("X\x011", "control")]),
                await check_says(lid, " X-1"), await check_says(lid, "X" * 65),
                await check_says(lid, "X\t1"), await check_says(lid, "X\x011"),
                await check_says(lid, "X\x7f1"), await check_says(lid, "X-77777", key="X-77777"),
                await check_says(lid, c1),
                await _search(world.a, BAD, "X"),
                await store_says([("X-1", "ok"), (c1, "next line")]))

    (good, space, control, lead, long, tab, c0, delete, key, c1_check, after,
     c1_store) = _run(world, go)
    assert good == "taken 1"
    assert space.startswith("Row 2:") and control.startswith("Row 2:")
    assert (lead, long, tab, c0, delete, key) == ("23514",) * 6
    # The CHECK takes the C1 code, as is_code does.
    assert c1_check is None
    assert sorted(c.code for c in after.codes) == sorted(["X-1", c1])
    # The store takes it too, and the import replaces the row above.
    assert c1_store == "taken 2"


# ── Org B ──────────────────────────────────────────────────────────────────


def test_r8_org_b_sees_nothing_of_org_a(world) -> None:
    async def go() -> Any:
        async with tenant_session(world.b) as db:
            seen = [int((await db.execute(text(f"SELECT count(*) FROM {t}"))).scalar_one())
                    for t in ("studio_code_lists", "studio_codes")]
            head = await store.get_list(db, BIG)
        return seen, head, await _search(world.b, BIG, "x-0424")

    seen, head, found = _run(world, go)
    assert seen == [0, 0] and head is None and found is None


def test_r8_org_b_cannot_write_with_the_id_of_org_a(world) -> None:
    async def attempt(sql: str, binds: dict[str, Any]) -> str | None:
        try:
            async with tenant_session(world.b) as db:
                await db.execute(text(sql), binds)
        except DBAPIError as exc:
            return _sqlstate(exc)
        return None

    async def go() -> Any:
        head = await attempt(
            "INSERT INTO studio_code_lists (organization_id, system, name, imported_by) "
            "VALUES (CAST(:a AS uuid), 'Y-SYS', 'Stolen', :z)", {"a": world.a, "z": ZED})
        code = await attempt(
            "INSERT INTO studio_codes (organization_id, list_id, code, code_key, display) "
            "VALUES (CAST(:a AS uuid), CAST(:l AS uuid), 'X-99999', 'x-99999', 'Stolen')",
            {"a": world.a, "l": world.head.id})
        own = await attempt(
            "INSERT INTO studio_codes (list_id, code, code_key, display) "
            "VALUES (CAST(:l AS uuid), 'X-99999', 'x-99999', 'Stolen')", {"l": world.head.id})
        async with tenant_session(world.b) as db:
            mine = await store.import_list(
                db, system=BIG, name="Org B list", licence_note=None,
                rows=[("X-00001", "Org B code")], imported_by=ZED)
        return head, code, own, mine, await _search(world.a, BIG, "x-00001")

    head, code, own, mine, a_view = _run(world, go)
    assert head == "42501" and code == "42501"
    # A code of org B that names the list of org A fails the composite key.
    assert own == "23503"
    assert mine.code_count == 1 and mine.id != world.head.id
    assert a_view.name == "Made-up findings" and a_view.licence_note == LICENCE
    assert [c.display for c in a_view.codes] == ["Made-up finding 00001 birch"]
    with world.p.admin_engine.connect() as c:
        count = c.execute(text(
            "SELECT count(*) FROM studio_codes WHERE list_id = CAST(:l AS uuid)"),
            {"l": world.head.id}).scalar_one()
    assert count == SIZE
