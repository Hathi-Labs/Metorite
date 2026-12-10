"""WS-STU STU-FILE slice 5 — the daily sweep of the uploads of Studio apps (R8).

Row: ``project-docs/specs/ai_studio_rows/STU-FILE.md`` Q9 and slice 5 (task
5773). Code: ``gateway/studio/files_sweep.py`` over the SQL of
``gateway/studio/files_store.py``, and ``acb_common/object_store.list_keys``.
The model is ``test_package_expiry_loop_r8.py``.

The tick runs as the app role, through ``tenant_engine_scope``, so FORCE RLS
binds each statement. The keys run on a fake of the store under the seam
(``object_store._sync_list`` and ``_sync_delete``), so the tenant check and the
prefix of the real seam run in each case. The world and its helpers come from
``test_studio_file_upload_r8.py``: org A has Owen, and org B has Zed.

Run (one R8 suite at a time, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_files_sweep_r8.py -v -rs

Without the database each R8 test here SKIPS, and the run reads green. A skip
is not a pass. The hermetic tests run with no database.

**Acceptance.**

a. A staged row older than 48 hours goes with its object. A younger one and a
   saved row stay.
b. A released row goes, and its object goes in the same tick. A render row
   stays.
c. An orphan object older than one hour goes. A young one and a held one stay.
d. The sweep of org A never lists, reads or deletes a row or a key of org B.
e. A failed list writes ``studio.files_sweep.list_failed`` and deletes no
   object of that org. A failed delete writes an error, and the next tick
   tries again.
f. A claim that holds its row lock while a tick runs keeps the row.
g. The rows commit before any object goes. A skewed clock skips the org.
h. With the switch off, or the store off, a tick reads nothing. ``main.py``
   starts and stops the loop.
i. Only the sweep deletes an object of Studio.
"""

from __future__ import annotations

import ast
import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings, object_store
from acb_common.db import tenant_session
from gateway.studio import files_store
from gateway.studio import files_sweep as sweep

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_file_upload_r8 import (  # noqa: F401
    OWEN,
    ZED,
    _admin,
    _app_conn,
    _bind,
    _claim_sql,
    _key,
    _render,
    _row,
    _run,
    _stage,
    world,
)

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
r8 = _DB_GATE


@pytest.fixture(autouse=True)
def _fresh_stop(monkeypatch: Any) -> Any:
    """Each test gets a new stop event. An event that waited once is bound to
    the event loop of that test."""
    monkeypatch.setattr(sweep, "_stopping", asyncio.Event())
    monkeypatch.setattr(sweep, "_task", None)
    yield


@pytest.fixture
def logs(monkeypatch: Any) -> list[tuple[str, str, dict[str, Any]]]:
    """Each log line of the sweep: its level, its event and its fields."""
    seen: list[tuple[str, str, dict[str, Any]]] = []

    class _Spy:
        def __getattr__(self, level: str) -> Any:
            return lambda event, **kw: seen.append((level, event, kw))

    monkeypatch.setattr(sweep, "_log", _Spy())
    return seen


@pytest.fixture
def bucket(monkeypatch: Any) -> SimpleNamespace:
    """The sweep on, and the objects of a fake store by key, with the time of
    each one. ``stuck`` holds the keys whose delete fails."""
    b = SimpleNamespace(objects={}, deleted=[], lists=[], stuck=set(), list_error={}, on_delete=None)

    def _list(prefix: str, token: str | None) -> Any:
        assert token is None
        b.lists.append(prefix)
        for org, error in b.list_error.items():
            if prefix.startswith(org):
                raise error
        return [(k, t) for k, t in sorted(b.objects.items()) if k.startswith(prefix)], None

    def _delete(key: str) -> None:
        if b.on_delete is not None:
            b.on_delete(key)
        if key in b.stuck:
            raise object_store.ObjectStoreError("the object store refused delete: 500")
        b.deleted.append(key)
        del b.objects[key]

    monkeypatch.setattr(get_settings(), "studio_file_sweep_enabled", True)
    monkeypatch.setattr(object_store, "enabled", lambda: True)
    monkeypatch.setattr(object_store, "_sync_list", _list)
    monkeypatch.setattr(object_store, "_sync_delete", _delete)
    return b


def _ago(**kw: float) -> datetime:
    return datetime.now(UTC) - timedelta(**kw)


def _put(bucket: SimpleNamespace, org: str, when: datetime | None = None) -> str:
    """A new object of *org*, two hours old unless *when* says it."""
    key = _key(org)
    bucket.objects[key] = when or _ago(hours=2)
    return key


def _staged(world: Any, bucket: SimpleNamespace, *, hours: float = 0,  # noqa: F811
            org: str | None = None, member: str = OWEN) -> tuple[str, str]:
    """A staged upload *hours* old with its object: the id of the row, and the
    key. The object is two hours old."""
    at = org or world.a
    pid, oid = (world.pid, world.inv) if at == world.a else (world.pid_b, world.inv_b)
    key = _put(bucket, at)
    fid = _run(world, lambda: _stage(at, member, pid, oid, object_key=key))
    _admin(world, "UPDATE studio_record_files SET created_at = now() - make_interval(mins => :m) "
                  "WHERE id = CAST(:f AS uuid)", f=fid, m=int(hours * 60))
    return fid, key


def _claim(world: Any, fid: str) -> None:  # noqa: F811
    async def go() -> None:
        async with tenant_session(world.a) as db:
            assert await files_store.claim_staged(
                db, OWEN, package_id=world.pid, object_id=world.inv, record_id=world.r1,
                wanted=[("pdf", fid)])

    _run(world, go)


def _release(world: Any, fid: str) -> None:  # noqa: F811
    async def go() -> None:
        async with tenant_session(world.a) as db:
            assert await files_store.release_files(
                db, package_id=world.pid, object_id=world.inv, record_id=world.r1,
                released=[("pdf", fid)]) == 1

    _run(world, go)


def _tick(world: Any, monkeypatch: Any, **kw: Any) -> sweep.TickResult:  # noqa: F811
    """One tick over the two orgs of the world. The promoted database can hold
    other orgs, and they are not the business of the test."""
    async def orgs() -> list[str]:
        return [world.a, world.b]

    monkeypatch.setattr(sweep, "_organization_ids", orgs)
    # A tick that waits for a row lock never ends, so a guard fails it.
    return _run(world, lambda: asyncio.wait_for(sweep.run_tick(**kw), 60))


# ── a, b and c. What goes, and what stays ─────────────────────────────────


@r8
def test_r8_a_stale_staged_row_goes_and_a_saved_row_stays(world, bucket, monkeypatch):  # noqa: F811
    stale, stale_key = _staged(world, bucket, hours=48.1)
    young, young_key = _staged(world, bucket, hours=47.9)
    saved, saved_key = _staged(world, bucket, hours=100)
    _claim(world, saved)
    result = _tick(world, monkeypatch)
    assert (result.staged, result.released, result.objects) == (1, 0, 1)
    assert _row(world, stale) is None and bucket.deleted == [stale_key]
    assert _row(world, young) is not None and _row(world, saved)["record_id"] == world.r1
    assert set(bucket.objects) == {young_key, saved_key}
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2), "a second tick finds nothing"


@r8
def test_r8_a_released_row_goes_with_its_object_in_one_tick(world, bucket, monkeypatch):  # noqa: F811
    """Owner question Q3: the bytes of a removed file go at the next sweep. A
    render row and the file that the field holds now stay."""
    old, old_key = _staged(world, bucket)
    _claim(world, old)
    _release(world, old)
    now, now_key = _staged(world, bucket)
    _claim(world, now)
    render = _run(world, lambda: _render(world.a, OWEN, world.pid, world.inv, world.r1, "receipt"))
    result = _tick(world, monkeypatch)
    assert (result.staged, result.released, result.objects) == (0, 1, 1)
    assert _row(world, old) is None and bucket.deleted == [old_key]
    assert _row(world, now)["record_id"] == world.r1 and now_key in bucket.objects
    assert _row(world, render) is not None


@r8
def test_r8_an_old_orphan_goes_and_a_young_one_and_a_held_one_stay(
        world, bucket, monkeypatch):  # noqa: F811
    """A put whose row never committed leaves an object with no row. The route
    puts the object before the row, so a young orphan can still get one.
    Mutation: drop the age rule, and the young one goes."""
    orphan = _put(bucket, world.a, _ago(minutes=61))
    young = _put(bucket, world.a, _ago(minutes=59))
    _, held = _staged(world, bucket)
    result = _tick(world, monkeypatch)
    assert result == sweep.TickResult(orgs=2, objects=1)
    assert bucket.deleted == [orphan] and set(bucket.objects) == {young, held}


@r8
def test_r8_the_orphans_of_a_deleted_package_go(world, bucket, monkeypatch):  # noqa: F811
    """The rows cascade with the package, and the sweep finds the keys."""
    _, key = _staged(world, bucket)
    _admin(world, "DELETE FROM studio_record_files WHERE package_id = CAST(:p AS uuid)", p=world.pid)
    assert _tick(world, monkeypatch).objects == 1
    assert bucket.deleted == [key]


@r8
def test_r8_more_keys_than_one_read_takes_are_all_checked(world, bucket, monkeypatch):  # noqa: F811
    monkeypatch.setattr(files_store, "MAX_KEYS_PER_READ", 2)
    orphans = {_put(bucket, world.a) for _ in range(5)}
    held = {_staged(world, bucket)[1] for _ in range(3)}
    assert _tick(world, monkeypatch).objects == 5
    assert set(bucket.deleted) == orphans and set(bucket.objects) == held


# ── d. Two orgs ────────────────────────────────────────────────────────────


@r8
def test_r8_the_sweep_of_org_a_touches_nothing_of_org_b(world, bucket, monkeypatch):  # noqa: F811
    """FORCE RLS binds the rows, and the seam binds the keys. Org B has a stale
    row and an orphan. The share of org A leaves both, and lists one prefix."""
    stale_b, stale_b_key = _staged(world, bucket, hours=60, org=world.b, member=ZED)
    orphan_b = _put(bucket, world.b)
    stale_a, stale_a_key = _staged(world, bucket, hours=60)
    result = sweep.TickResult()
    _run(world, lambda: sweep.run_org(world.a, result))
    assert (result.staged, result.objects) == (1, 1)
    assert bucket.deleted == [stale_a_key] and _row(world, stale_a) is None
    assert _row(world, stale_b) is not None
    assert set(bucket.objects) == {stale_b_key, orphan_b}
    assert bucket.lists == [f"{world.a}/studio-files/"]
    # The share of org B then takes its own two objects.
    _run(world, lambda: sweep.run_org(world.b, result))
    assert _row(world, stale_b) is None and bucket.objects == {}
    assert bucket.lists[1:] == [f"{world.b}/studio-files/"]


@r8
def test_r8_a_key_of_org_a_that_only_org_b_lists_is_refused(world, bucket, monkeypatch):  # noqa: F811
    """A store that answers a key of org A for org B deletes nothing: the seam
    leaves the key out of the list, and refuses it in a delete too."""
    _, key = _staged(world, bucket)
    when = bucket.objects[key]
    monkeypatch.setattr(object_store, "_sync_list", lambda prefix, token: ([(key, when)], None))
    result = sweep.TickResult()
    _run(world, lambda: sweep.run_org(world.b, result))
    assert result.objects == 0 and bucket.deleted == [] and key in bucket.objects


@r8
def test_r8_a_tick_lists_each_org_of_the_database(world, bucket):  # noqa: F811
    """The real discovery read, as the app role."""
    got = _run(world, sweep._organization_ids)
    assert {world.a, world.b} <= set(got) and len(got) == len(set(got))


# ── e. A store that fails ──────────────────────────────────────────────────


@r8
def test_r8_a_failed_list_deletes_no_object_of_that_org(
        world, bucket, monkeypatch, logs):  # noqa: F811
    """The stale row still goes, and its object waits for the next tick. Org B
    is swept. Mutation: read a failed list as no keys, or as the keys so far,
    and the error line is gone."""
    stale, key = _staged(world, bucket, hours=60)
    orphan_b = _put(bucket, world.b)
    bucket.list_error[world.a] = object_store.ObjectStoreError("refused list: 503")
    result = _tick(world, monkeypatch)
    assert (result.staged, result.objects, result.list_failed) == (1, 1, 1)
    assert _row(world, stale) is None
    assert bucket.deleted == [orphan_b] and key in bucket.objects
    errors = [(event, kw) for level, event, kw in logs if level == "error"]
    assert errors == [("studio.files_sweep.list_failed",
                       {"org": world.a, "error": "ObjectStoreError"})]
    bucket.list_error.clear()
    assert _tick(world, monkeypatch).objects == 1 and bucket.deleted[-1] == key


@r8
def test_r8_a_failed_delete_is_an_error_and_the_next_tick_tries_again(
        world, bucket, monkeypatch, logs):  # noqa: F811
    first, second = sorted([_put(bucket, world.a), _put(bucket, world.a)])
    bucket.stuck = {first}
    result = _tick(world, monkeypatch)
    assert (result.objects, result.delete_failed) == (1, 1)
    assert bucket.deleted == [second]
    errors = [(event, kw) for level, event, kw in logs if level == "error"]
    assert errors == [("studio.files_sweep.delete_failed",
                       {"org": world.a, "count": 1, "error": "ObjectStoreError"})]
    assert first not in str(logs), "no log line holds a key"
    bucket.stuck = set()
    assert _tick(world, monkeypatch).objects == 1 and bucket.objects == {}


@r8
def test_r8_a_store_that_refuses_each_delete_ends_the_share_of_the_org(
        world, bucket, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sweep, "MAX_DELETE_FAILURES", 3)
    bucket.stuck = {_put(bucket, world.a) for _ in range(10)}
    orphan_b = _put(bucket, world.b)
    result = _tick(world, monkeypatch)
    assert result.delete_failed == 3 and bucket.deleted == [orphan_b]


# ── f. A claim in flight ───────────────────────────────────────────────────


@r8
def test_r8_a_claim_in_flight_survives_the_sweep(world, bucket, monkeypatch):  # noqa: F811
    """STU-FILE Q9, on two connections as the app role. A write claims a stale
    upload and holds its row lock while a whole tick runs. The tick waits for
    nothing, keeps the row and keeps its object. After the claim commits, no
    tick deletes either. Mutation: drop ``SKIP LOCKED`` and the outer
    predicate, and the tick hangs or deletes the row."""
    fid, key = _staged(world, bucket, hours=60)
    eng = _app_conn(world)
    try:
        with eng.connect() as claim:
            tx = claim.begin()
            _bind(claim, world.a)
            assert len(_claim_sql(claim, world, fid)) == 1
            during = _tick(world, monkeypatch)
            assert during == sweep.TickResult(orgs=2)
            tx.commit()
    finally:
        eng.dispose()
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2)
    assert _row(world, fid)["record_id"] == world.r1
    assert bucket.deleted == [] and key in bucket.objects


@r8
def test_r8_a_claim_that_waited_for_the_sweep_claims_nothing(world, bucket, monkeypatch):  # noqa: F811
    """The other order. The sweep commits first, so the claim finds no row."""
    fid, _ = _staged(world, bucket, hours=60)
    assert _tick(world, monkeypatch).staged == 1
    eng = _app_conn(world)
    try:
        with eng.begin() as claim:
            _bind(claim, world.a)
            assert _claim_sql(claim, world, fid) == []
    finally:
        eng.dispose()


# ── g. The commit and the clock ────────────────────────────────────────────


@r8
def test_r8_the_rows_commit_before_any_object_goes(world, bucket, monkeypatch):  # noqa: F811
    """A rollback after a delete would leave a row with no bytes. So each
    delete runs after the delete of its row committed. Mutation: run the list
    and the deletes inside the session of the rows, and this goes red."""
    fid, _ = _staged(world, bucket, hours=60)
    seen: list[Any] = []
    bucket.on_delete = lambda key: seen.append(_row(world, fid))
    assert _tick(world, monkeypatch).objects == 1
    assert seen == [None]


@r8
@pytest.mark.parametrize("days", [2, -2])
def test_r8_a_skewed_clock_skips_the_org(world, bucket, monkeypatch, logs, days):  # noqa: F811
    """The host clock is 2 days wrong. Nothing goes: no row, no object, and no
    list runs. Mutation: drop the guard, and the stale row goes."""
    fid, key = _staged(world, bucket, hours=60)
    result = _tick(world, monkeypatch, clock=lambda: datetime.now(UTC) + timedelta(days=days))
    assert result == sweep.TickResult(orgs=2, skipped_skew=2)
    assert _row(world, fid) is not None and bucket.lists == [] and key in bucket.objects
    assert {kw["skew_secs"] for _, event, kw in logs
            if event == "studio.files_sweep.clock_skew"} <= set(range(172790, 172811))


# ── h. The switch, the start and the stop (hermetic) ──────────────────────


def test_the_switch_ships_off_and_a_reload_does_not_change_it() -> None:
    from gateway.flag_reload import reloadable

    assert type(get_settings()).model_fields["studio_file_sweep_enabled"].default is False
    assert not reloadable("STUDIO_FILE_SWEEP_ENABLED")


@pytest.mark.parametrize(("on", "store"), [(False, True), (True, False), (False, False)])
def test_the_switch_off_or_the_store_off_reads_nothing(monkeypatch: Any, on, store) -> None:
    """Each door of the module is a spy that fails the test."""
    async def no_db() -> Any:
        raise AssertionError("the tick opened an unbound session")

    def no_session(org: str) -> Any:
        raise AssertionError("the tick opened a tenant session")

    async def no_list(*a: Any, **kw: Any) -> Any:
        raise AssertionError("the tick listed the store")

    monkeypatch.setattr(get_settings(), "studio_file_sweep_enabled", on)
    monkeypatch.setattr(object_store, "enabled", lambda: store)
    monkeypatch.setattr(sweep, "get_db", no_db)
    monkeypatch.setattr(sweep, "tenant_session", no_session)
    monkeypatch.setattr(object_store, "list_keys", no_list)
    assert asyncio.run(sweep.run_tick()) == sweep.TickResult()


def test_the_switch_off_starts_no_task(monkeypatch: Any) -> None:
    monkeypatch.setattr(get_settings(), "studio_file_sweep_enabled", False)

    async def go() -> bool:
        started = await sweep.start_files_sweep()
        assert not sweep.loop_running()
        return started

    assert asyncio.run(go()) is False


def test_the_switch_on_starts_the_loop_and_the_first_tick_waits(monkeypatch: Any) -> None:
    monkeypatch.setattr(get_settings(), "studio_file_sweep_enabled", True)
    ticks: list[int] = []

    async def tick(**kw: Any) -> Any:
        ticks.append(1)
        return sweep.TickResult()

    monkeypatch.setattr(sweep, "run_tick", tick)

    async def go() -> None:
        assert await sweep.start_files_sweep() is True
        assert sweep.loop_running()
        assert await sweep.start_files_sweep() is True  # idempotent
        await asyncio.sleep(0.05)
        await sweep.stop_files_sweep()
        assert not sweep.loop_running()

    asyncio.run(go())
    assert ticks == []
    assert sweep.TICK_SECONDS == 86400.0 and sweep.FIRST_DELAY_SECONDS >= 600


def test_a_tick_that_throws_does_not_end_the_loop(monkeypatch: Any) -> None:
    calls: list[int] = []

    async def tick(**kw: Any) -> Any:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("a bad tick")
        sweep._stopping.set()
        return sweep.TickResult()

    monkeypatch.setattr(sweep, "run_tick", tick)
    monkeypatch.setattr(sweep, "FIRST_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(sweep, "TICK_SECONDS", 0.01)
    asyncio.run(asyncio.wait_for(sweep._loop(), timeout=5))
    assert len(calls) == 2


def test_one_org_that_fails_leaves_the_others_swept(monkeypatch: Any) -> None:
    monkeypatch.setattr(get_settings(), "studio_file_sweep_enabled", True)
    monkeypatch.setattr(object_store, "enabled", lambda: True)
    done: list[str] = []

    async def orgs() -> list[str]:
        return ["org-a", "org-b", "org-c"]

    async def run_org(org: str, result: Any, **kw: Any) -> None:
        if org == "org-b":
            raise RuntimeError("a bad org")
        done.append(org)

    monkeypatch.setattr(sweep, "_organization_ids", orgs)
    monkeypatch.setattr(sweep, "run_org", run_org)
    result = asyncio.run(sweep.run_tick())
    assert done == ["org-a", "org-c"] and (result.orgs, result.failed) == (3, 1)


def test_a_stop_in_a_tick_deletes_no_more(monkeypatch: Any) -> None:
    """A stop between two deletes ends the share of the org."""
    deleted: list[str] = []

    class _Session:
        async def __aenter__(self) -> Any:
            return object()

        async def __aexit__(self, *exc: Any) -> None:
            return None

    async def held(db: Any, keys: Any) -> set[str]:
        return set()

    async def delete(key: str, **kw: Any) -> None:
        deleted.append(key)
        sweep._stopping.set()

    monkeypatch.setattr(sweep, "tenant_session", lambda org: _Session())
    monkeypatch.setattr(files_store, "held_keys", held)
    monkeypatch.setattr(object_store, "delete", delete)
    result = sweep.TickResult()
    asyncio.run(sweep._drop_orphans("org-a", [uuid.uuid4().hex for _ in range(3)], result))
    assert len(deleted) == 1 and result.objects == 1


def test_main_starts_and_stops_it_and_never_reads_the_switch() -> None:
    src = (_GATEWAY / "main.py").read_text(encoding="utf-8")
    assert "await start_files_sweep()" in src and "await stop_files_sweep()" in src
    assert "studio_file_sweep_enabled" not in src
    assert "STUDIO_FILE_SWEEP_ENABLED" in src  # the comment names the switch


def test_the_ages_are_the_ages_of_the_row() -> None:
    assert timedelta(hours=48) == sweep.STAGED_AGE
    assert timedelta(hours=1) == sweep.ORPHAN_AGE
    assert timedelta(minutes=5) == sweep.MAX_CLOCK_SKEW


# ── i. One module deletes an object ────────────────────────────────────────


def _deletes_an_object(source: str) -> bool:
    """True when *source* calls ``object_store.delete``, or imports ``delete``
    or the module under another name."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "acb_common.object_store":
            if any(a.name in ("delete", "_sync_delete") for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom) and node.module == "acb_common":
            if any(a.name == "object_store" and a.asname for a in node.names):
                return True
        elif isinstance(node, ast.Attribute) and node.attr == "delete" \
                and ast.unparse(node.value).endswith("object_store"):
            return True
    return False


def test_the_delete_scan_sees_each_form() -> None:
    for src in ("await object_store.delete(key)", "files.object_store.delete(key)",
                "from acb_common.object_store import delete",
                "from acb_common import object_store as s"):
        assert _deletes_an_object(f"async def f():\n    {src}"), src
    assert not _deletes_an_object("from acb_common import object_store\nobject_store.enabled()")


def test_only_the_sweep_deletes_an_object_of_studio() -> None:
    """STU-FILE Q9. The bytes leave in one place only. A delete in a route or a
    write would miss each cascade, and a rollback after it would leave a row
    with no bytes. Mutation: delete an object in ``routes/studio/files.py``,
    and this goes red."""
    hits = sorted(p.relative_to(_GATEWAY).as_posix()
                  for top in ("studio", "routes/studio") for p in (_GATEWAY / top).rglob("*.py")
                  if _deletes_an_object(p.read_text(encoding="utf-8")))
    assert hits == ["studio/files_sweep.py"], hits
