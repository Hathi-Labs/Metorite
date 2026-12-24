"""WS-STU C23c — the favourite codes of each member, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/C23c.md``. Code:
``gateway/studio/code_lists_store.py`` (``add_favourite``,
``remove_favourite``, ``list_favourites`` and ``search(..., member=)``), the
member purge entry in ``routes/admin/members.py`` and the migration that adds
``studio_code_favourites`` (619 at build). The hermetic half is in
``tests/unit/test_studio_code_lists.py`` (section g).

The store runs on a phase-4 promoted scratch database, as the non-privileged
app role, so FORCE RLS binds each statement. Org A imports a list of 50,000
made-up codes (``X-00001`` to ``X-50000``, made by ``generate_series``). NO
code of a real code system is in this file.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_code_favourites_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**R7: red first, then mutate.** Each mutation ran on 2026-12-04, and each
named test went red.

* M1. ``_FAV_SEARCH_SQL`` loses ``AND f.member_email = :member``:
  ``test_r8_a_favourite_comes_first_for_its_member_only`` goes red, because
  Ben sees the favourite of Ana.
* M2. ``search`` keeps a favourite that the prefix statement answers again
  (the ``not in seen`` test goes): ``test_r8_a_code_shows_once`` goes red.
* M3. ``add_favourite`` skips ``_FAV_LOCK_SQL``:
  ``test_r8_the_cap_holds_under_two_concurrent_adds`` goes red, because both
  adds read 199.
* M4. ``_FAV_SEARCH_SQL`` reads ``lower(f.member_email)``:
  ``test_r8_the_favourite_join_reads_by_index_under_the_app_role`` goes red,
  because ``lower()`` is not leakproof and ``member_email`` leaves the index
  condition. The test checks the plain index shape and the bitmap shape.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import time
import uuid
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
SIZE = 50_000
ANA = "Ana@Example.test"
ANA_LOW = ANA.lower()
BEN = "ben@example.test"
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
    """Org A holds the list ``X-SYS`` of 50,000 made-up codes. Ana marks
    ``X-04245`` (a prefix match of ``x-0424``) and ``X-00011`` (its display
    ends in ``birch``)."""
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
            head = await store.import_list(
                db, system=BIG, name="Made-up findings", licence_note=None,
                rows=rows, imported_by=ANA)
        async with tenant_session(w.a) as db:
            for code in ("X-04245", "X-00011"):
                assert await store.add_favourite(db, system=BIG, code=code, member=ANA)
        return head

    w.head = _run(w, load)
    with p.admin_engine.begin() as c:
        c.execute(text("ANALYZE studio_codes"))
        c.execute(text("ANALYZE studio_code_favourites"))
    return w


async def _search(org: str, system: str, q: str, limit: int = 20,
                  member: str | None = None) -> Any:
    async with tenant_session(org) as db:
        return await store.search(db, system=system, q=q, limit=limit, member=member)


async def _import(org: str, system: str, codes: list[str], who: str = ANA) -> Any:
    async with tenant_session(org) as db:
        return await store.import_list(
            db, system=system, name="Small list", licence_note=None,
            rows=[(c, f"Made-up item {c}") for c in codes], imported_by=who)


def _shown(result: Any) -> list[tuple[str, bool]]:
    return [(c.code, c.favourite) for c in result.codes]


# ── The table ──────────────────────────────────────────────────────────────


def test_r8_the_table_forces_rls_and_holds_the_org_and_the_member(world) -> None:
    with world.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = CAST('studio_code_favourites' AS regclass)")).one()
        got = c.execute(text(
            "SELECT organization_id::text, member_email, code FROM studio_code_favourites "
            "WHERE list_id = CAST(:l AS uuid) ORDER BY code"),
            {"l": world.head.id}).all()
    assert tuple(row) == (True, True)
    assert [tuple(r) for r in got] == [(world.a, ANA_LOW, "X-00011"),
                                      (world.a, ANA_LOW, "X-04245")]


# ── The order ──────────────────────────────────────────────────────────────


def test_r8_a_favourite_comes_first_for_its_member_only(world) -> None:
    async def go() -> Any:
        return (await _search(world.a, BIG, "x-0424", member=ANA),
                await _search(world.a, BIG, "x-0424", member=BEN),
                await _search(world.a, BIG, "x-0424"))

    ana, ben, plain = _run(world, go)
    rest = [f"X-0424{i}" for i in range(10) if i != 5]
    assert _shown(ana) == [("X-04245", True)] + [(c, False) for c in rest]
    expected = [(f"X-0424{i}", False) for i in range(10)]
    assert _shown(ben) == expected
    assert _shown(plain) == expected


def test_r8_a_code_shows_once(world) -> None:
    """``X-00011`` is a favourite and a display match of ``birch``. It shows
    once, first, and the total stays at the limit."""
    got = _run(world, lambda: _search(world.a, BIG, "birch", member=ANA))
    codes = [c.code for c in got.codes]
    assert codes[0] == "X-00011" and got.codes[0].favourite
    assert codes.count("X-00011") == 1 and len(codes) == 20
    assert codes[1:] == [f"X-{i:05d}" for i in range(1, 300, 10) if i != 11][:19]
    assert not any(c.favourite for c in got.codes[1:])


def test_r8_the_limit_counts_the_favourites(world) -> None:
    got = _run(world, lambda: _search(world.a, BIG, "x-0424", limit=1, member=ANA))
    assert _shown(got) == [("X-04245", True)]


def test_r8_an_empty_query_shows_the_favourites_of_the_member(world) -> None:
    async def go() -> Any:
        return (await _search(world.a, BIG, "", member=ANA),
                await _search(world.a, BIG, "  ", member=BEN),
                await _search(world.a, BIG, ""))

    ana, ben, plain = _run(world, go)
    assert _shown(ana) == [("X-00011", True), ("X-04245", True)]
    assert ben.codes == () and plain.codes == ()


def test_r8_list_favourites_answers_the_member_only(world) -> None:
    async def go() -> Any:
        async with tenant_session(world.a) as db:
            return (await store.list_favourites(db, system=BIG, member=ANA),
                    await store.list_favourites(db, system=BIG, member=BEN),
                    await store.list_favourites(db, system="X-NONE", member=ANA))

    ana, ben, none = _run(world, go)
    assert [(f.code, f.display) for f in ana] == [
        ("X-00011", "Made-up finding 00011 birch"), ("X-04245", "Made-up finding 04245 fjord")]
    assert ben == () and none is None


# ── The add, the cap and the remove ────────────────────────────────────────


def test_r8_the_store_refuses_an_unknown_code_and_a_missing_list(world) -> None:
    async def attempt(system: str, code: str) -> str:
        async with tenant_session(world.a) as db:
            try:
                return str(await store.add_favourite(db, system=system, code=code, member=BEN))
            except CodeListError as exc:
                return str(exc)

    async def go() -> Any:
        return (await attempt(BIG, "X-99999"), await attempt("X-NONE", "X-00001"),
                await attempt(BIG, "X-00001"), await attempt(BIG, "X-00001"))

    unknown, missing, first, again = _run(world, go)
    assert unknown == "The list does not hold this code."
    assert missing == "The org holds no list of this code system."
    assert (first, again) == ("True", "False")

    async def undo() -> Any:
        async with tenant_session(world.a) as db:
            return (await store.remove_favourite(db, system=BIG, code="X-00001", member=BEN),
                    await store.remove_favourite(db, system=BIG, code="X-00001", member=BEN))

    assert _run(world, undo) == (True, False)


def test_r8_the_cap_refuses_the_201st_favourite(world) -> None:
    cap = "cap@example.test"

    async def go() -> Any:
        async with tenant_session(world.a) as db:
            for i in range(1, store.MAX_FAVOURITES + 1):
                assert await store.add_favourite(db, system=BIG, code=f"X-{i:05d}", member=cap)
        async with tenant_session(world.a) as db:
            again = await store.add_favourite(db, system=BIG, code="X-00001", member=cap)
            try:
                await store.add_favourite(db, system=BIG, code="X-00999", member=cap)
            except CodeListError as exc:
                return again, str(exc)
        return again, None

    again, refused = _run(world, go)
    assert again is False
    assert refused == "A member holds at most 200 favourites in one list."


def test_r8_the_cap_holds_under_two_concurrent_adds(world) -> None:
    who = "race@example.test"

    async def one(code: str) -> str:
        async with tenant_session(world.a) as db:
            try:
                await store.add_favourite(db, system=BIG, code=code, member=who)
            except CodeListError:
                return "refused"
            # Hold the transaction open, so the other add waits on the lock.
            await asyncio.sleep(0.3)
            return "added"

    async def go() -> Any:
        async with tenant_session(world.a) as db:
            for i in range(1, store.MAX_FAVOURITES):
                await store.add_favourite(db, system=BIG, code=f"X-{i:05d}", member=who)
        return sorted(await asyncio.gather(one("X-01001"), one("X-01002")))

    assert _run(world, go) == ["added", "refused"]
    with world.p.admin_engine.connect() as c:
        count = c.execute(text(
            "SELECT count(*) FROM studio_code_favourites WHERE member_email = :m"),
            {"m": who}).scalar_one()
    assert count == store.MAX_FAVOURITES


# ── The import and the list delete ─────────────────────────────────────────


def test_r8_a_second_import_keeps_or_hides_the_favourite(world) -> None:
    system = "X-REIMPORT"

    async def view() -> Any:
        async with tenant_session(world.a) as db:
            listed = await store.list_favourites(db, system=system, member=ANA)
        return (_shown(await _search(world.a, system, "", member=ANA)),
                _shown(await _search(world.a, system, "x-", member=ANA)),
                [(f.code, f.display) for f in listed])

    async def go() -> Any:
        await _import(world.a, system, ["X-1", "X-2", "X-3"])
        async with tenant_session(world.a) as db:
            assert await store.add_favourite(db, system=system, code="X-2", member=ANA)
        await _import(world.a, system, ["X-1", "X-2", "X-4"])
        kept = await view()
        await _import(world.a, system, ["X-1", "X-4"])
        hidden = await view()
        await _import(world.a, system, ["X-1", "X-2"])
        back = await view()
        return kept, hidden, back

    kept, hidden, back = _run(world, go)
    assert kept == ([("X-2", True)], [("X-2", True), ("X-1", False), ("X-4", False)],
                    [("X-2", "Made-up item X-2")])
    assert hidden == ([], [("X-1", False), ("X-4", False)], [("X-2", None)])
    assert back == ([("X-2", True)], [("X-2", True), ("X-1", False)],
                    [("X-2", "Made-up item X-2")])


def test_r8_a_list_delete_removes_its_favourites(world) -> None:
    system = "X-GONE"

    async def go() -> str:
        head = await _import(world.a, system, ["X-1", "X-2"])
        async with tenant_session(world.a) as db:
            assert await store.add_favourite(db, system=system, code="X-1", member=ANA)
            assert await store.add_favourite(db, system=system, code="X-2", member=BEN)
        async with tenant_session(world.a) as db:
            await db.execute(text("DELETE FROM studio_code_lists WHERE id = CAST(:l AS uuid)"),
                             {"l": head.id})
        return head.id

    lid = _run(world, go)
    with world.p.admin_engine.connect() as c:
        count = c.execute(text(
            "SELECT count(*) FROM studio_code_favourites WHERE list_id = CAST(:l AS uuid)"),
            {"l": lid}).scalar_one()
    assert count == 0


# ── The member purge ───────────────────────────────────────────────────────


def test_r8_the_purge_of_a_member_removes_only_their_favourites(world) -> None:
    """The clause of the purge, run as the app role in org A. Ana's
    favourites in org A go. Ben's stay, and Ana's in org B stay."""
    from gateway.routes.admin.members import _PURGE_DELETES, _purge_params

    [gone] = [r for r in _PURGE_DELETES if r.table == "studio_code_favourites"]
    a_sys, b_sys = "X-PURGE-A", "X-PURGE-B"

    async def go() -> Any:
        await _import(world.a, a_sys, ["X-1", "X-2"])
        await _import(world.b, b_sys, ["X-1"], who=BEN)
        async with tenant_session(world.a) as db:
            await store.add_favourite(db, system=a_sys, code="X-1", member=ANA)
            await store.add_favourite(db, system=a_sys, code="X-2", member=BEN)
        async with tenant_session(world.b) as db:
            await store.add_favourite(db, system=b_sys, code="X-1", member=ANA)
        async with tenant_session(world.a) as db:
            before = int((await db.execute(text(
                "SELECT count(*) FROM studio_code_favourites WHERE member_email = :m"),
                {"m": ANA_LOW})).scalar_one())
            params = _purge_params(gone, uid=str(uuid.uuid4()), email=ANA_LOW)
            counted = int((await db.execute(text(gone.count_sql), params)).scalar_one())
            deleted = int((await db.execute(text(gone.delete_sql), params)).rowcount)
        async with tenant_session(world.a) as db:
            ana_a = await store.list_favourites(db, system=a_sys, member=ANA)
            ben_a = await store.list_favourites(db, system=a_sys, member=BEN)
            ana_big = await store.list_favourites(db, system=BIG, member=ANA)
        async with tenant_session(world.b) as db:
            ana_b = await store.list_favourites(db, system=b_sys, member=ANA)
        return before, counted, deleted, ana_a, ben_a, ana_big, ana_b

    before, counted, deleted, ana_a, ben_a, ana_big, ana_b = _run(world, go)
    assert counted == before == deleted
    assert ana_a == () and ana_big == ()
    assert [f.code for f in ben_a] == ["X-2"]
    assert [f.code for f in ana_b] == ["X-1"]

    async def again() -> None:
        async with tenant_session(world.a) as db:
            for code in ("X-04245", "X-00011"):
                assert await store.add_favourite(db, system=BIG, code=code, member=ANA)

    _run(world, again)


# ── Org B ──────────────────────────────────────────────────────────────────


def test_r8_org_b_reads_no_favourite_of_org_a(world) -> None:
    async def go() -> Any:
        async with tenant_session(world.b) as db:
            seen = int((await db.execute(text(
                "SELECT count(*) FROM studio_code_favourites "
                "WHERE list_id = CAST(:l AS uuid)"), {"l": world.head.id})).scalar_one())
            listed = await store.list_favourites(db, system=BIG, member=ANA)
        return seen, listed, await _search(world.b, BIG, "", member=ANA)

    seen, listed, found = _run(world, go)
    assert seen == 0 and listed is None and found is None


def test_r8_org_b_cannot_insert_with_the_id_of_org_a(world) -> None:
    async def attempt(sql: str) -> str | None:
        try:
            async with tenant_session(world.b) as db:
                await db.execute(text(sql), {"a": world.a, "l": world.head.id, "m": BEN})
        except DBAPIError as exc:
            return _sqlstate(exc)
        return None

    async def go() -> Any:
        return (
            await attempt("INSERT INTO studio_code_favourites "
                          "(organization_id, list_id, member_email, code) "
                          "VALUES (CAST(:a AS uuid), CAST(:l AS uuid), :m, 'X-00001')"),
            await attempt("INSERT INTO studio_code_favourites (list_id, member_email, code) "
                          "VALUES (CAST(:l AS uuid), :m, 'X-00001')"),
        )

    stolen, own = _run(world, go)
    assert stolen == "42501"
    # A favourite of org B that names the list of org A fails the composite key.
    assert own == "23503"


def test_r8_the_checks_refuse_a_bad_row(world) -> None:
    async def attempt(member: str, code: str) -> str | None:
        try:
            async with tenant_session(world.a) as db:
                await db.execute(text(
                    "INSERT INTO studio_code_favourites (list_id, member_email, code) "
                    "VALUES (CAST(:l AS uuid), :m, :c)"),
                    {"l": world.head.id, "m": member, "c": code})
        except DBAPIError as exc:
            return _sqlstate(exc)
        return None

    async def go() -> Any:
        return (await attempt("Ana@example.test", "X-1"), await attempt("", "X-1"),
                await attempt("a@" + "x" * 320, "X-1"), await attempt(BEN, " X-1"),
                await attempt(BEN, "X\x011"), await attempt(BEN, "X" * 65))

    assert _run(world, go) == ("23514",) * 6


# ── The plan and the time ──────────────────────────────────────────────────


def _nodes(plan: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    todo = [step["Plan"] for step in plan]
    while todo:
        node = todo.pop()
        out.append(node)
        todo.extend(node.get("Plans", []))
    return out


def _bitmap_children(node: dict[str, Any]) -> list[dict[str, Any]]:
    """The Bitmap Index Scan nodes under a Bitmap Heap Scan, through any
    BitmapAnd or BitmapOr."""
    out: list[dict[str, Any]] = []
    todo = list(node.get("Plans", []))
    while todo:
        child = todo.pop()
        if child.get("Node Type") == "Bitmap Index Scan":
            out.append(child)
        elif child.get("Node Type") in ("BitmapAnd", "BitmapOr"):
            todo.extend(child.get("Plans", []))
    return out


def _reads(plan: Any, relation: str) -> list[tuple[str, str, str]]:
    """Each read of *relation* in *plan*, as (node type, index name, index
    condition). A Bitmap Heap Scan holds only a Recheck Cond, and its child
    Bitmap Index Scan names no relation. So the read of a bitmap heap scan
    is each child index scan, with its index and its condition."""
    out: list[tuple[str, str, str]] = []
    for node in _nodes(plan):
        if node.get("Relation Name") != relation:
            continue
        kind = node.get("Node Type", "")
        if kind == "Bitmap Heap Scan":
            children = _bitmap_children(node)
            out += [(kind, c.get("Index Name", ""), c.get("Index Cond", ""))
                    for c in children] or [(kind, "", "")]
        else:
            out.append((kind, node.get("Index Name", ""), node.get("Index Cond", "")))
    return out


#: The planner settings of each plan shape. Each shape turns the sequential
#: scan off. ``bitmap`` forces the bitmap heap scan, and ``index`` forces the
#: plain index scan, so the test checks both shapes on each run.
_SHAPES = {
    "planner": (),
    "bitmap": ("enable_indexscan", "enable_indexonlyscan"),
    "index": ("enable_bitmapscan",),
}


def test_r8_the_favourite_join_reads_by_index_under_the_app_role(world) -> None:
    """Each comparison on the keys is leakproof, so the app role may read
    both tables by index under FORCE RLS. The test runs ANALYZE first, so
    the statistics do not change under it. With the sequential scan off,
    each read of both tables is an index read, in the plain index shape and
    in the bitmap shape. The favourites are read by
    ``studio_code_favourites_pkey`` with ``member_email`` in the index
    condition. With the planner free, it never scans the 50,000 codes."""
    with world.p.admin_engine.begin() as c:
        bypass = c.execute(text(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = :r"),
            {"r": world.p.app_url.username}).scalar_one()
        c.execute(text("ANALYZE studio_codes"))
        c.execute(text("ANALYZE studio_code_favourites"))
    assert bypass is False
    binds = {"lid": world.head.id, "p": "x-0424", "q": store.escape_like("x-0424"),
             "n": 20, "member": ANA_LOW}
    sql = "EXPLAIN (FORMAT JSON) " + store._FAV_SEARCH_SQL

    async def plan(off: tuple[str, ...]) -> Any:
        async with tenant_session(world.a) as db:
            for setting in off:
                await db.execute(text(f"SET LOCAL {setting} = off"))
            value = (await db.execute(text(sql), binds)).scalar_one()
        return json.loads(value) if isinstance(value, str) else value

    kinds: dict[str, set[str]] = {}
    for shape, extra in _SHAPES.items():
        forced = _run(world, lambda extra=extra: plan(("enable_seqscan", *extra)))
        assert not [n for n in _nodes(forced) if n.get("Node Type") == "Seq Scan"], (
            shape, forced)
        fav = _reads(forced, "studio_code_favourites")
        assert fav, (shape, forced)
        for kind, index, cond in fav:
            assert index == "studio_code_favourites_pkey", (shape, kind, forced)
            assert "member_email" in cond, (shape, kind, forced)
        codes = _reads(forced, "studio_codes")
        assert codes, (shape, forced)
        for kind, index, cond in codes:
            assert index in ("studio_codes_pkey", "studio_codes_prefix_idx"), (
                shape, kind, forced)
            assert cond, (shape, kind, forced)
        kinds[shape] = {kind for kind, _, _ in fav}
    print(f"\nplan shapes of the favourite read: {kinds}")
    # Each forced shape gave the shape it asked for.
    assert kinds["bitmap"] == {"Bitmap Heap Scan"}, kinds
    assert "Bitmap Heap Scan" not in kinds["index"], kinds
    free = _run(world, lambda: plan(()))
    assert not [n for n in _nodes(free) if n.get("Node Type") == "Seq Scan"
                and n.get("Relation Name") == "studio_codes"], free


def _median_ms(world: Any, q: str, member: str) -> tuple[float, Any]:
    async def go() -> tuple[float, Any]:
        await _search(world.a, BIG, q, member=member)
        await _search(world.a, BIG, q, member=member)
        times: list[float] = []
        got = None
        for _ in range(WARM_RUNS):
            started = time.perf_counter()
            got = await _search(world.a, BIG, q, member=member)
            times.append((time.perf_counter() - started) * 1000)
        return statistics.median(times), got
    return _run(world, go)


@pytest.mark.parametrize("q", ["x-0424", "finding 04242", "Juniper"])
def test_r8_a_search_with_a_member_answers_under_the_limit(world, q: str) -> None:
    ms, got = _median_ms(world, q, ANA)
    print(f"\nsearch {q!r} with a member, median of {WARM_RUNS} warm runs: {ms:.1f} ms")
    assert got.codes
    assert ms < LIMIT_MS, ms
