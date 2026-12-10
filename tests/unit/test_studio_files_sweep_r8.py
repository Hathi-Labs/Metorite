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

a. A staged row older than 48 hours goes. A younger one and a saved row stay. Its
   object waits 30 days, as each other orphan does.
b. A released row goes, and its object goes in the same tick. It is the only
   object that goes with no wait (Q3). A render row stays.
c. An orphan object older than one hour goes after its wait. A young one and a
   held one stay.
d. The sweep of org A never lists, reads or deletes a row or a key of org B.
e. A failed list writes ``studio.files_sweep.list_failed`` and deletes no
   object of that org. A failed delete writes an error, and the next tick
   tries again.
f. A claim that holds its row lock while a tick runs keeps the row.
g. The rows commit before any object goes. A skewed clock skips the org.
j. A database that lost rows loses no file for 30 days, and past 20 files and a
   tenth of its keys it loses none at all. The error line names the org, the
   counts and what to do. A key that a row names again loses its marks.
k. The keys of each choice are in an audit row, which commits before the first
   delete.
h. With the switch off, or the store off, a tick reads nothing. ``main.py``
   starts and stops the loop.
i. Only the sweep deletes an object of Studio.
"""

from __future__ import annotations

import ast
import asyncio
import json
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
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_file_upload_r8 import (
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
    _seed_audit,
    _stage,
)
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401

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
def world(_upload_world):  # noqa: F811
    """The world of the upload suite. The audit rows of the sweep name no app, so
    that suite does not clear them."""
    yield _upload_world
    _admin(_upload_world, "DELETE FROM app_audit WHERE app_id = CAST(:n AS uuid)", n=sweep.NO_APP)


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


def _trace(world: Any, org: str, key: str) -> None:
    """The audit row of the upload of *key*, as the route of slice 2 writes it."""
    pid, member = (world.pid, OWEN) if org == world.a else (world.pid_b, ZED)
    _admin(world, "INSERT INTO app_audit (organization_id, app_id, user_email, kind, detail) "
                  "VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :e, 'action', CAST(:d AS jsonb))",
           o=org, p=pid, e=member, d=json.dumps(
               {"op": "upload", "outcome": "ok", "key": key.rsplit("/", 1)[1]}))


def _put(world: Any, bucket: SimpleNamespace, org: str, when: datetime | None = None, *,
         seen: bool = True) -> str:
    """A new object of *org* with no row, two hours old unless *when* says it. The
    database saw its upload unless *seen* is False."""
    key = _key(org)
    bucket.objects[key] = when or _ago(hours=2)
    if seen:
        _trace(world, org, key)
    return key


def _staged(world: Any, bucket: SimpleNamespace, *, hours: float = 0, org: str | None = None,
            member: str = OWEN, when: datetime | None = None) -> tuple[str, str]:
    """A staged upload whose row is *hours* old, with its object: the id of the
    row, and the key. The object is two hours old unless *when* says it."""
    at = org or world.a
    pid, oid = (world.pid, world.inv) if at == world.a else (world.pid_b, world.inv_b)
    key = _put(world, bucket, at, when)
    fid = _run(world, lambda: _stage(at, member, pid, oid, object_key=key))
    _admin(world, "UPDATE studio_record_files SET created_at = now() - make_interval(mins => :m) "
                  "WHERE id = CAST(:f AS uuid)", f=fid, m=int(hours * 60))
    return fid, key


def _sweeps(world: Any, org: str, op: str = sweep.OP_DELETE) -> list[str]:
    """The keys that the audit rows of the sweep name, in order."""
    rows = _admin(world, "SELECT detail->'keys' FROM app_audit WHERE app_id = CAST(:n AS uuid) "
                         "AND organization_id = CAST(:o AS uuid) AND detail->>'op' = :op "
                         "ORDER BY id", n=sweep.NO_APP, o=org, op=op)
    return [f"{org}/studio-files/{name}" for r in rows for name in r[0]]


def _errors(logs: list[tuple[str, str, dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
    return [(event, kw) for level, event, kw in logs if level == "error"]


def _place(world: Any, org: str) -> dict[str, str]:
    return ({"package_id": world.pid, "object_id": world.inv, "record_id": world.r1}
            if org == world.a else
            {"package_id": world.pid_b, "object_id": world.inv_b, "record_id": world.rz})


def _claim(world: Any, fid: str, org: str | None = None) -> None:
    at = org or world.a

    async def go() -> None:
        async with tenant_session(at) as db:
            assert await files_store.claim_staged(
                db, OWEN if at == world.a else ZED, wanted=[("pdf", fid)], **_place(world, at))

    _run(world, go)


def _release(world: Any, fid: str, org: str | None = None) -> None:
    at = org or world.a

    async def go() -> None:
        async with tenant_session(at) as db:
            assert await files_store.release_files(
                db, released=[("pdf", fid)], **_place(world, at)) == 1

    _run(world, go)


def _released(world: Any, bucket: SimpleNamespace, org: str | None = None) -> tuple[str, str]:
    """A file that a member saved and then removed: the id of its row, and its
    key."""
    at = org or world.a
    fid, key = _staged(world, bucket, org=at, member=OWEN if at == world.a else ZED)
    _claim(world, fid, at)
    _release(world, fid, at)
    return fid, key


def _age(world: Any, days: int) -> None:
    """Make each audit row of the sweep *days* old."""
    _admin(world, "UPDATE app_audit SET at = now() - make_interval(days => :d) "
                  "WHERE app_id = CAST(:n AS uuid)", d=days, n=sweep.NO_APP)


def _tick(world: Any, monkeypatch: Any, **kw: Any) -> sweep.TickResult:
    """One tick over the two orgs of the world. The promoted database can hold
    other orgs, and they are not the business of the test."""
    async def orgs() -> list[str]:
        return [world.a, world.b]

    monkeypatch.setattr(sweep, "_organization_ids", orgs)
    # A tick that waits for a row lock never ends, so a guard fails it.
    return _run(world, lambda: asyncio.wait_for(sweep.run_tick(**kw), 60))


# ── a, b and c. What goes, and what stays ─────────────────────────────────


@r8
def test_r8_a_stale_staged_row_goes_and_a_saved_row_stays(world, bucket, monkeypatch, logs):
    """The row goes at once, and its object waits 30 days. Mutation: choose the
    key of a stale row, and its object goes at the first tick."""
    stale, stale_key = _staged(world, bucket, hours=48.1)
    young, young_key = _staged(world, bucket, hours=47.9)
    saved, saved_key = _staged(world, bucket, hours=100)
    _claim(world, saved)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2, staged=1, kept=1)
    assert _row(world, stale) is None and bucket.deleted == []
    _age(world, 29)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2, kept=1)
    _age(world, 31)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2, objects=1)
    assert bucket.deleted == [stale_key] and set(bucket.objects) == {young_key, saved_key}
    assert _row(world, young) is not None and _row(world, saved)["record_id"] == world.r1
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2), "nothing is left to do"
    assert _errors(logs) == []


@r8
def test_r8_a_file_staged_at_backup_time_survives_a_restore(world, bucket, monkeypatch):
    """The second review. At the backup the file was staged, and the member saved it
    later. The restored row is staged again and old, so it goes. Its object
    does not: a person brings the saved row back, and the file is whole."""
    _, key = _staged(world, bucket, hours=60)
    _staged(world, bucket)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2, staged=1, kept=1)
    back = _run(world, lambda: _stage(world.a, OWEN, world.pid, world.inv, object_key=key))
    _claim(world, back)
    _age(world, 31)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2)
    assert bucket.deleted == [] and _sweeps(world, world.a, sweep.OP_CLEAR) == [key]


@r8
def test_r8_a_released_row_goes_with_its_object_in_one_tick(world, bucket, monkeypatch):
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
        world, bucket, monkeypatch, logs):
    """The normal orphan: a refused upload left an object with no row. It goes after
    its wait, with no error line. The route puts the object before the row, so a
    young object is no orphan yet. Mutation: drop the age rule, and the young
    one waits too."""
    orphan = _put(world, bucket, world.a, _ago(minutes=61))
    young = _put(world, bucket, world.a, _ago(minutes=59))
    _, held = _staged(world, bucket)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2, kept=1)
    assert _sweeps(world, world.a, sweep.OP_KEEP) == [orphan]
    _age(world, 31)
    assert _tick(world, monkeypatch).objects == 1
    assert bucket.deleted == [orphan] and set(bucket.objects) == {young, held}
    assert _errors(logs) == [] and _sweeps(world, world.a) == [orphan]


@r8
def test_r8_the_files_of_a_deleted_record_go(world, bucket, monkeypatch, logs):
    """The rows cascade with the record, and the sweep finds the keys. A full
    ``many`` field holds 20 files, so that many orphans never reach the brake."""
    keep = {_staged(world, bucket)[1]}
    gone = {_staged(world, bucket)[1] for _ in range(sweep.MAX_ORPHANS)}
    _lose_rows(world, *gone)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2, kept=sweep.MAX_ORPHANS)
    _age(world, 31)
    assert _tick(world, monkeypatch).objects == sweep.MAX_ORPHANS
    assert set(bucket.deleted) == gone and set(bucket.objects) == keep
    assert _errors(logs) == []


@r8
def test_r8_more_keys_than_one_read_takes_are_all_checked(world, bucket, monkeypatch):
    monkeypatch.setattr(files_store, "MAX_KEYS_PER_READ", 2)
    orphans = {_put(world, bucket, world.a) for _ in range(5)}
    held = {_staged(world, bucket)[1] for _ in range(3)}
    _tick(world, monkeypatch)
    _age(world, 31)
    assert _tick(world, monkeypatch).objects == 5
    assert set(bucket.deleted) == orphans and set(bucket.objects) == held
    assert set(_sweeps(world, world.a)) == orphans, "each key is in an audit row"


# ── d. Two orgs ────────────────────────────────────────────────────────────


@r8
def test_r8_the_sweep_of_org_a_touches_nothing_of_org_b(world, bucket, monkeypatch):
    """FORCE RLS binds the rows and the marks, and the seam binds the keys. Org B
    has a stale row, a removed file and an orphan. The share of org A leaves all
    three, and lists one prefix."""
    stale_b, _ = _staged(world, bucket, hours=60, org=world.b, member=ZED)
    removed_b, _ = _released(world, bucket, world.b)
    _put(world, bucket, world.b)
    of_b = {key for key in bucket.objects if key.startswith(world.b)}
    removed_a, removed_a_key = _released(world, bucket)
    orphan_a = _put(world, bucket, world.a)
    result = sweep.TickResult()
    _run(world, lambda: sweep.run_org(world.a, result))
    _age(world, 31)
    _run(world, lambda: sweep.run_org(world.a, result))
    assert (result.released, result.objects) == (1, 2)
    assert bucket.deleted == [removed_a_key, orphan_a] and _row(world, removed_a) is None
    assert _row(world, stale_b) is not None and _row(world, removed_b) is not None
    assert set(bucket.objects) == of_b
    assert set(bucket.lists) == {f"{world.a}/studio-files/"}
    assert _sweeps(world, world.a) == [removed_a_key, orphan_a]
    assert _sweeps(world, world.b) == _sweeps(world, world.b, sweep.OP_KEEP) == []
    # The share of org B then takes the removed file, and the other two wait.
    _run(world, lambda: sweep.run_org(world.b, result))
    assert _row(world, stale_b) is None and _row(world, removed_b) is None
    assert len(of_b - set(bucket.objects)) == 1 and result.kept == 3
    assert set(_sweeps(world, world.b, sweep.OP_KEEP)) == set(bucket.objects)


@r8
def test_r8_a_key_of_org_a_that_only_org_b_lists_is_refused(world, bucket, monkeypatch):
    """A store that answers a key of org A for org B deletes nothing: the seam
    leaves the key out of the list, and refuses it in a delete too."""
    _, key = _staged(world, bucket)
    when = bucket.objects[key]
    monkeypatch.setattr(object_store, "_sync_list", lambda prefix, token: ([(key, when)], None))
    result = sweep.TickResult()
    _run(world, lambda: sweep.run_org(world.b, result))
    assert result.objects == 0 and bucket.deleted == [] and key in bucket.objects


@r8
def test_r8_a_tick_lists_each_org_of_the_database(world, bucket):
    """The real discovery read, as the app role."""
    got = _run(world, sweep._organization_ids)
    assert {world.a, world.b} <= set(got) and len(got) == len(set(got))


# ── e. A store that fails ──────────────────────────────────────────────────


@r8
def test_r8_a_failed_list_deletes_no_object_of_that_org(world, bucket, monkeypatch, logs):
    """The removed row still goes, and its object waits for the next tick. Org B is
    swept. Mutation: read a failed list as no keys, or as the keys so far, and
    the error line is gone."""
    fid, key = _released(world, bucket)
    _, key_b = _released(world, bucket, world.b)
    bucket.list_error[world.a] = object_store.ObjectStoreError("refused list: 503")
    result = _tick(world, monkeypatch)
    assert (result.released, result.objects, result.list_failed) == (2, 1, 1)
    assert _row(world, fid) is None
    assert bucket.deleted == [key_b] and key in bucket.objects
    assert _errors(logs) == [("studio.files_sweep.list_failed",
                              {"org": world.a, "error": "ObjectStoreError"})]
    bucket.list_error.clear()
    assert _tick(world, monkeypatch).objects == 1 and bucket.deleted[-1] == key


@r8
def test_r8_a_failed_delete_is_an_error_and_the_next_tick_tries_again(
        world, bucket, monkeypatch, logs):
    first, second = (_released(world, bucket)[1] for _ in range(2))
    bucket.stuck = {first}
    result = _tick(world, monkeypatch)
    assert (result.objects, result.delete_failed) == (1, 1)
    assert bucket.deleted == [second]
    assert _errors(logs) == [("studio.files_sweep.delete_failed",
                              {"org": world.a, "count": 1, "error": "ObjectStoreError"})]
    assert first.rsplit("/", 1)[1] not in str(logs), "no log line holds a key"
    bucket.stuck = set()
    assert _tick(world, monkeypatch).objects == 1 and bucket.objects == {}
    assert sorted(_sweeps(world, world.a)) == sorted([first, second]), "one mark for each key"


@r8
def test_r8_a_store_that_refuses_each_delete_ends_the_share_of_the_org(
        world, bucket, monkeypatch):
    monkeypatch.setattr(sweep, "MAX_DELETE_FAILURES", 3)
    bucket.stuck = {_released(world, bucket)[1] for _ in range(5)}
    _, key_b = _released(world, bucket, world.b)
    result = _tick(world, monkeypatch)
    assert result.delete_failed == 3 and bucket.deleted == [key_b]


# ── f. A claim in flight ───────────────────────────────────────────────────


@r8
def test_r8_a_claim_in_flight_survives_the_sweep(world, bucket, monkeypatch):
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
def test_r8_a_claim_that_waited_for_the_sweep_claims_nothing(world, bucket, monkeypatch):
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
def test_r8_the_rows_commit_before_any_object_goes(world, bucket, monkeypatch):
    """A rollback after a delete would leave a row with no bytes. So each
    delete runs after the delete of its row committed. Mutation: run the list
    and the deletes inside the session of the rows, and this goes red."""
    fid, key = _released(world, bucket)
    seen: list[Any] = []
    bucket.on_delete = lambda key: seen.append((_row(world, fid), _sweeps(world, world.a)))
    assert _tick(world, monkeypatch).objects == 1
    assert seen == [(None, [key])]


@r8
@pytest.mark.parametrize("days", [2, -2])
def test_r8_a_skewed_clock_skips_the_org(world, bucket, monkeypatch, logs, days):
    """The host clock is 2 days wrong. Nothing goes: no row, no object, and no
    list runs. Mutation: drop the guard, and the stale row goes."""
    fid, key = _staged(world, bucket, hours=60)
    result = _tick(world, monkeypatch, clock=lambda: datetime.now(UTC) + timedelta(days=days))
    assert result == sweep.TickResult(orgs=2, skipped_skew=2)
    assert _row(world, fid) is not None and bucket.lists == [] and key in bucket.objects
    assert {kw["skew_secs"] for _, event, kw in logs
            if event == "studio.files_sweep.clock_skew"} <= set(range(172790, 172811))


# ── j. A database that lost rows ───────────────────────────────────────────


def _lose_rows(world: Any, *keys: str) -> None:
    """Take the rows of *keys* out, as a restore does that lacks them, or as the
    cascade of a record delete does."""
    _admin(world, "DELETE FROM studio_record_files WHERE object_key = ANY(CAST(:k AS text[]))",
           k=list(keys))


@r8
def test_r8_a_lost_table_deletes_no_live_file(world, bucket, monkeypatch, logs):
    """The case of the first review. Three live files, and a restore that lost their
    rows. One tick deletes nothing, and the error line names the org, the counts
    and what to do. Mutation: drop the wait, and all three go."""
    keys = set()
    for _ in range(3):
        fid, key = _staged(world, bucket)
        _claim(world, fid)
        keys.add(key)
    _lose_rows(world, *keys)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2, kept=3)
    assert bucket.deleted == [] and set(bucket.objects) == keys
    [(event, kw)] = _errors(logs)
    assert event == "studio.files_sweep.kept"
    assert kw == {"org": world.a, "reason": "no_row_left", "kept": 3, "listed": 3, "held": 0,
                  "do": sweep.KEPT_TEXT}
    assert "STUDIO_FILE_SWEEP_ENABLED=false" in sweep.KEPT_TEXT
    assert set(_sweeps(world, world.a, sweep.OP_KEEP)) == keys and _sweeps(world, world.a) == []


@r8
@pytest.mark.parametrize("new_files", [0, 1])
def test_r8_a_small_loss_waits_30_days_whatever_comes_after(
        world, bucket, monkeypatch, logs, new_files):
    """The second review: 5 live files of a small org went at the first tick. No
    later upload shortens the wait. After 30 days the files go, with at most one
    error line before it: the blind spot of the runbook. Mutation: let one new
    file end the wait."""
    lost = {_staged(world, bucket)[1] for _ in range(5)}
    _lose_rows(world, *lost)
    assert _tick(world, monkeypatch).kept == 5
    new = {_staged(world, bucket)[1] for _ in range(new_files)}
    for days in (1, 14, 29):
        _age(world, days)
        result = _tick(world, monkeypatch)
        assert (result.objects, result.kept) == (0, 5), days
    assert bucket.deleted == []
    assert [kw["reason"] for _, kw in _errors(logs)] == ["no_row_left"]
    _age(world, 31)
    assert _tick(world, monkeypatch).objects == 5
    assert set(bucket.deleted) == lost and set(bucket.objects) == new


@r8
def test_r8_the_last_file_of_an_org_logs_one_error_and_then_clears(
        world, bucket, monkeypatch, logs):
    """The second review: the last file of an org went with its record. The error
    line comes once, and a later tick has none. The bytes go after the wait.
    Mutation: write the line at each tick."""
    fid, key = _staged(world, bucket)
    _claim(world, fid)
    _lose_rows(world, key)
    for _ in range(3):
        _tick(world, monkeypatch)
    assert [(event, kw["reason"]) for event, kw in _errors(logs)] == [
        ("studio.files_sweep.kept", "no_row_left")]
    _age(world, 31)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2, objects=1)
    assert bucket.deleted == [key] and len(_errors(logs)) == 1


@r8
def test_r8_an_object_that_the_database_never_saw_logs_one_error(
        world, bucket, monkeypatch, logs):
    """The mark of a restore to an older night: the restored database holds neither
    the row nor the audit row of the files of the last hours. An orphan that it
    saw gives no line, whatever the time of each one. Mutation: match the time
    of the upload, and not its key."""
    _staged(world, bucket)
    seen = _put(world, bucket, world.a)
    assert _tick(world, monkeypatch).kept == 1 and _errors(logs) == []
    gap = {_put(world, bucket, world.a, seen=False) for _ in range(2)}
    for _ in range(2):
        assert _tick(world, monkeypatch).kept == 3
    [(event, kw)] = _errors(logs)
    assert (event, kw["org"], kw["reason"], kw["kept"]) == (
        "studio.files_sweep.kept", world.a, "unseen", 3)
    assert bucket.deleted == [] and gap | {seen} < set(bucket.objects)


@r8
@pytest.mark.parametrize("new_files", [0, 1])
def test_r8_a_big_loss_deletes_no_file_on_any_day(world, bucket, monkeypatch, logs, new_files):
    """Nobody brings the rows back. Past the two numbers, the age of an orphan is no
    reason to delete it, and each tick writes the error line. Mutation: let an
    aged key pass the brake, and day 31 deletes each file."""
    lost = {_put(world, bucket, world.a) for _ in range(sweep.MAX_ORPHANS + 1)}
    for _ in range(new_files):
        _staged(world, bucket)
    for days in (0, 31, 45, 61):
        _age(world, days)
        result = _tick(world, monkeypatch)
        assert (result.objects, result.kept) == (0, len(lost)), days
        assert _errors(logs)[-1][1]["reason"] == "too_many"
    assert len(_errors(logs)) == 4
    assert bucket.deleted == [] and lost <= set(bucket.objects)


@r8
def test_r8_the_removed_files_of_a_tick_never_loosen_the_brake(world, bucket, monkeypatch, logs):
    """The second review: 40 released files made 3 lost ones a small share. The keys
    that the sweep chose itself count on neither side. Mutation: count them in
    the list, and 3 of 10 is under the half."""
    monkeypatch.setattr(sweep, "MAX_ORPHANS", 2)
    monkeypatch.setattr(sweep, "MAX_ORPHAN_SHARE", 0.5)
    _staged(world, bucket)
    lost = {_put(world, bucket, world.a) for _ in range(3)}
    for _ in range(6):
        _released(world, bucket)
    result = _tick(world, monkeypatch)
    assert (result.objects, result.kept) == (6, 3)
    [(_, kw)] = _errors(logs)
    assert (kw["reason"], kw["listed"], kw["held"], kw["kept"]) == ("too_many", 4, 1, 3)
    assert lost < set(bucket.objects)


@r8
def test_r8_the_brake_of_one_org_stops_no_other_org(world, bucket, monkeypatch):
    for _ in range(sweep.MAX_ORPHANS + 1):
        _put(world, bucket, world.a)
    _staged(world, bucket, org=world.b, member=ZED)
    orphan_b = _put(world, bucket, world.b)
    _tick(world, monkeypatch)
    _age(world, 31)
    result = _tick(world, monkeypatch)
    assert (result.objects, result.kept) == (1, sweep.MAX_ORPHANS + 1)
    assert bucket.deleted == [orphan_b]


@r8
def test_r8_a_removed_file_goes_also_when_it_was_the_last_one(world, bucket, monkeypatch, logs):
    """Owner question Q3 binds: a removed file never waits, and the brake never holds
    it. A delete that failed is tried again, also after the list failed once.
    Mutation: let the removed file wait."""
    _, key = _released(world, bucket)
    bucket.list_error[world.a] = object_store.ObjectStoreError("refused list: 503")
    assert _tick(world, monkeypatch).released == 1
    bucket.list_error.clear()
    bucket.stuck = {key}
    assert _tick(world, monkeypatch).delete_failed == 1
    bucket.stuck = set()
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2, objects=1)
    assert bucket.deleted == [key] and _sweeps(world, world.a) == [key]
    assert "studio.files_sweep.kept" not in [event for event, _ in _errors(logs)]


@r8
@pytest.mark.parametrize("op", [sweep.OP_DELETE, sweep.OP_KEEP])
def test_r8_a_row_that_comes_back_clears_the_marks_of_its_key(
        world, bucket, monkeypatch, logs, op):
    """The second review: on a second loss, 5 of 5 live keys went at once, with no
    error line, because their old marks still counted. The sweep takes the marks
    off when a row names the key again, so a second loss waits again. Mutation:
    drop the ``OP_CLEAR`` row, and all five go."""
    keys = [_staged(world, bucket)[1] for _ in range(5)]
    _admin(world, "INSERT INTO app_audit (organization_id, app_id, user_email, kind, detail) "
                  "VALUES (CAST(:o AS uuid), CAST(:n AS uuid), 'ops@example.test', 'action', "
                  "CAST(:d AS jsonb))", o=world.a, n=sweep.NO_APP,
           d=json.dumps({"op": op, "keys": [k.rsplit("/", 1)[1] for k in keys]}))
    _age(world, 31)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2)
    assert sorted(_sweeps(world, world.a, sweep.OP_CLEAR)) == sorted(keys)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2)
    assert len(_sweeps(world, world.a, sweep.OP_CLEAR)) == 5, "one clear row for each mark"
    _lose_rows(world, *keys)
    assert _tick(world, monkeypatch) == sweep.TickResult(orgs=2, kept=5)
    assert bucket.deleted == [] and _errors(logs)[-1][1]["reason"] == "no_row_left"


def _runbook_sql() -> str:
    """The "let them go" SQL of ``backup_and_restore.md`` section 3b, as printed."""
    book = (_ROOT / "project-docs/specs/backup_and_restore.md").read_text(encoding="utf-8")
    start = book.index("INSERT INTO app_audit")
    return book[start:book.index("```", start)].strip().rstrip(";")


@r8
def test_r8_a_person_lets_the_files_of_a_real_bulk_delete_go(world, bucket, monkeypatch):
    """The SQL of the runbook takes one day, and no key that a row names. The next
    tick deletes the rest. Mutation: drop the day, or the ``NOT EXISTS``."""
    gone = [_put(world, bucket, world.a) for _ in range(2)]
    back = _put(world, bucket, world.a)
    assert _tick(world, monkeypatch).kept == 3
    _age(world, 5)
    later = _put(world, bucket, world.a)
    assert _tick(world, monkeypatch).kept == 4
    _run(world, lambda: _stage(world.a, OWEN, world.pid, world.inv, object_key=back))
    _admin(world, _runbook_sql().replace("<org>", world.a).replace(
        "<your address>", "ops@example.test").replace(
        "<day>", (datetime.now(UTC) - timedelta(days=5)).date().isoformat()))
    marked = _admin(world, "SELECT detail->'keys' FROM app_audit WHERE app_id = "
                           "CAST(:n AS uuid) AND user_email = 'ops@example.test'", n=sweep.NO_APP)
    assert [sorted(r[0]) for r in marked] == [sorted(k.rsplit("/", 1)[1] for k in gone)]
    result = _tick(world, monkeypatch)
    assert (result.objects, result.kept) == (2, 1)
    assert sorted(bucket.deleted) == sorted(gone) and set(bucket.objects) == {back, later}


@r8
def test_r8_no_audit_row_means_no_delete(world, bucket, monkeypatch, logs):
    """The mark commits first, so a person can always read which keys went. A fault
    of the audit deletes no row and no object. Mutation: write the mark after
    the delete, and the object is gone."""
    fid, _ = _released(world, bucket)

    async def refuse(db: Any, **kw: Any) -> None:
        raise RuntimeError("no audit")

    monkeypatch.setattr(sweep, "record_app_audit_in", refuse)
    result = _tick(world, monkeypatch)
    assert result.failed == 1 and bucket.deleted == []
    assert _row(world, fid) is not None


@r8
def test_r8_the_two_reads_of_the_audit_use_an_index(world, monkeypatch):
    """The reads of ``app_audit`` run as the app role, for each org, each day. With
    5000 rows of other actions, neither one scans the table. Mutation: make
    ``'upload'`` a bind, and the first plan goes red."""
    _seed_audit(world)

    async def plan(sql: str, **binds: Any) -> str:
        async with tenant_session(world.a) as db:
            rows = (await db.execute(text("EXPLAIN " + sql), binds)).all()
            return "\n".join(str(r[0]) for r in rows)

    seen = _run(world, lambda: plan(sweep._SEEN_SQL, names=[uuid.uuid4().hex]))
    assert "studio_upload_rate_idx" in seen and "Seq Scan on app_audit" not in seen, seen
    past = _run(world, lambda: plan(sweep._PAST_SQL, app=sweep.NO_APP, days=sweep.PAST_DAYS))
    assert "idx_app_audit_app" in past and "Seq Scan on app_audit" not in past, past


@pytest.mark.parametrize(("keys", "orphans", "want"), [
    (0, 0, False), (3, 3, False), (21, 20, False), (22, 21, True), (210, 21, False),
    (209, 21, True), (1000, 100, False), (1000, 101, True)])
def test_the_brake_is_a_count_and_a_share(keys, orphans, want) -> None:
    assert (sweep.MAX_ORPHANS, sweep.MAX_ORPHAN_SHARE) == (20, 0.10)
    assert sweep.brake(keys, orphans) is want


def test_a_stop_ends_the_list_with_no_error(monkeypatch: Any, logs: Any) -> None:
    """The list asks the stop event before each page, and a stop is no fault."""
    sweep._stopping.set()

    class _Session:
        async def __aenter__(self) -> Any:
            return object()

        async def __aexit__(self, *exc: Any) -> None:
            return None

    async def rows(org: str, **kw: Any) -> Any:
        return datetime.now(UTC), 0, 0

    async def list_keys(app: str, *, organization_id: str, stop: Any) -> Any:
        assert stop() is True
        raise object_store.ObjectListStopped("stopped")

    monkeypatch.setattr(sweep, "tenant_session", lambda org: _Session())
    monkeypatch.setattr(sweep, "_drop_rows", rows)
    monkeypatch.setattr(object_store, "list_keys", list_keys)
    result = sweep.TickResult()
    asyncio.run(sweep.run_org("org-a", result))
    assert result == sweep.TickResult() and _errors(logs) == []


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

    async def delete(key: str, **kw: Any) -> None:
        deleted.append(key)
        sweep._stopping.set()

    monkeypatch.setattr(object_store, "delete", delete)
    result = sweep.TickResult()
    asyncio.run(sweep._delete("org-a", [uuid.uuid4().hex for _ in range(3)], result))
    assert len(deleted) == 1 and result.objects == 1


def test_main_starts_and_stops_it_and_never_reads_the_switch() -> None:
    src = (_GATEWAY / "main.py").read_text(encoding="utf-8")
    assert "await start_files_sweep()" in src and "await stop_files_sweep()" in src
    assert "studio_file_sweep_enabled" not in src
    assert "STUDIO_FILE_SWEEP_ENABLED" in src  # the comment names the switch


def test_the_ages_are_the_ages_of_the_row() -> None:
    assert timedelta(hours=48) == sweep.STAGED_AGE
    assert timedelta(hours=1) == sweep.ORPHAN_AGE
    # The box keeps 14 nights of backups, and the marks are read back for longer.
    assert timedelta(days=14) < sweep.KEPT_AGE < timedelta(days=sweep.PAST_DAYS)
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
