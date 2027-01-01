"""STU-MCP S3c (``ai_studio.md`` §6.9, task 6509): the restore of a backup (R8).

Code: ``gateway/studio/data_restore.py``, the writers of a restore at the end of
``objects_store.py`` and ``files_store.py``, and ``routes/studio/backups.py``. The
world and the callers come from the tests of the backup, the import and the publish
that migrates. Each case runs as the app role, so FORCE RLS binds it.

**The rule under test.** After overwrite, migrate and restore, each row of the app
equals the row of before, byte for byte. A refusal changes no row.

Without the database every test here SKIPS, and the run reads green. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from acb_skills import child_confine, studio_child
from fastapi import HTTPException
from gateway.package_host import promotion
from gateway.package_host import store as host_store
from gateway.routes.studio import backups as routes
from gateway.routes.studio import packages
from gateway.studio import data_backups, data_restore, files_store, objects_store, packages_store

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_data_backup_r8 import VIA, _call, _export, _files
from tests.unit.test_studio_data_backup_r8 import world as _backup_world  # noqa: F401
from tests.unit.test_studio_data_import_r8 import (  # noqa: F401
    _Body,
    _draft,
    _import,
    _level,
    _object,
    _total,
    world,
)
from tests.unit.test_studio_data_migrate_r8 import (  # noqa: F401
    _data,
    _no,
    _ok,
    _publish,
    _state,
    connection,
)
from tests.unit.test_studio_file_upload_r8 import (
    ANA,
    OWEN,
    PDF,
    ZED,
    _admin,
    _oid,
    _record,
    _run,
    _serve,
)
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401

pytestmark = _DB_GATE

#: The parts of the app that a restore makes equal. The version and the installs move on.
_DATA = ("objects", "fields", "counters", "records", "hot", "history", "usage")


async def _route(user: Any, **kw: Any) -> Any:
    return await routes.restore_backup(user=routes.migrate_user(user), **kw)


async def _restore(w: Any, bid: str, *, key: str = "restore-1", member: str = OWEN,
                   org: str | None = None, agent: Any = True, wait: bool = True,
                   sha: str | None = "now") -> Any:
    if sha == "now":
        sha = await _draft(w)
    for _ in range(60):
        got = await _call(org or w.a, member, _route, package_id=w.pid, backup_id=bid,
                          request=_Body({"tree_sha": sha, "key": key}), agent=agent)
        if not (wait and isinstance(got, dict) and got["state"] == "running"):
            return got
        await asyncio.sleep(0.25)
    raise AssertionError("the job never ended")


def _parts(state: dict[str, Any], *names: str) -> dict[str, Any]:
    return {k: state[k] for k in names or _DATA}


def _live_files(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [r[0] for r in state["files"] if r[0]["record_id"]]


def _more(d: Any) -> None:
    """A table with a number, an index and a relation to `invoice`."""
    _object(d, "invoice")["fields"][0]["hot"] = True
    d["objects"].append({"name": "line", "fields": [
        {"key": "no", "type": "autonumber", "prefix": "L-"},
        {"key": "invoice", "type": "relation", "to": "invoice", "hot": True},
        {"key": "price", "type": "number", "hot": True}]})


def _less(d: Any) -> None:
    """The table goes, and `title` turns into `name`."""
    d["objects"] = [o for o in d["objects"] if o["name"] != "line"]
    _object(d, "invoice")["fields"][0].pop("hot")
    _total(d)


async def _overwrite(w: Any) -> tuple[str, dict[str, Any]]:
    """Two tables with records, an index, a number and files. Then the agent overwrites
    the app and migrates. Answers the backup and the state of before."""
    _ok(await _publish(w, await _draft(w, _more), None))
    for price in (1.5, 2, 12345678901234.25):
        await _record(w.a, OWEN, w.pid, "line", {"invoice": {"id": w.r1}, "price": price})
    await _files(w)
    before = _state(w)
    bid = (await _export(w))["backup_id"]
    sha = await _draft(w, _less)
    up = _data(w)[w.r1]["pdf"]
    _ok(await _import(w, bid, sha, [
        {"id": w.r1, "data": {"name": "One", "amount": 2, "pdf": up}}, {"id": w.r2, "data": None}]))
    _ok(await _publish(w, sha, bid, remove_objects=["line"]))
    return bid, before


def test_r8_overwrite_migrate_restore_gives_each_row_back(world) -> None:  # noqa: F811
    async def go() -> Any:
        bid, before = await _overwrite(world)
        # A member makes a record on the new version, and it goes with the restore.
        extra = await _record(world.a, OWEN, world.pid, "invoice", {"name": "Late", "amount": 1})
        moved = _state(world)
        got = _ok(await _restore(world, bid))
        back = _state(world)
        again = _ok(await _restore(world, bid))
        assert _state(world) == back
        undo = _ok(await _restore(world, got["before_backup_id"], key="undo-0001"))
        return bid, before, extra, moved, got, back, again, undo

    bid, before, extra, moved, got, back, again, undo = _run(world, go)
    assert _parts(back) == _parts(before)
    assert before["counters"] and before["hot"] and _parts(moved) != _parts(before)
    # Each file is there with its bytes. The render of the live version is current.
    old, new = _live_files(before), _live_files(back)
    assert [{**f, "app_version": 0} for f in new] == [{**f, "app_version": 0} for f in old]
    assert len(new) == 2
    assert [f["app_version"] for f in new] == [
        4 if f["app_version"] == 2 else f["app_version"] for f in old]
    assert (got["state"], got["version"]["version"], got["created"]) == ("done", 4, True)
    assert (got["removed_records"], got["removed_objects"], got["unindexed"]) == (1, [], [])
    assert back["app"] == [(4,)] and again == got
    # The backup of the restore holds the data of just before, so it undoes the restore.
    now = _state(world)
    assert undo["version"]["version"] == 5 and undo["removed_objects"] == ["line"]
    assert _parts(now, "records", "history", "hot", "objects", "fields") == _parts(
        moved, "records", "history", "hot", "objects", "fields")
    assert extra in _data(world)
    ops = _admin(world, "SELECT detail FROM app_audit WHERE detail->>'op' = "
                        "'package.data_restore' ORDER BY id")
    assert ops[0][0] == {"op": "package.data_restore", "backup": bid, "via": VIA, "newer": 1,
                         "key": "restore-1",
                         "before": got["before_backup_id"], "counts": got["counts"]}


@pytest.mark.skipif(
    sys.platform == "linux" and child_confine.landlock_abi() < studio_child.LANDLOCK_ABI,
    reason="SKIPPED LOUDLY: this Linux has no Landlock, so no large app is checked")
def test_r8_a_restore_of_a_large_app_copies_its_data_once(world, monkeypatch) -> None:  # noqa: F811
    """STU-ISO-1. A large check takes the transaction back, and the restore starts again. So each
    of them comes before the copy of now. Mutation: call ``data_restore.begin`` before
    ``_check_ahead`` in ``_restore``."""
    order: list[str] = []
    copy, run = data_backups.copy_now, studio_child._run

    async def copied(*args: Any) -> None:
        order.append("copy")
        await copy(*args)

    async def checked(job: Any, *args: Any) -> Any:
        order.append(job.step)
        return await run(job, *args)

    async def go() -> Any:
        bid, before = await _overwrite(world)
        monkeypatch.setattr(studio_child, "CHILD_AT", -1)  # each check is a large one
        monkeypatch.setattr(studio_child, "_run", checked)
        monkeypatch.setattr(data_backups, "copy_now", copied)
        got = _ok(await _restore(world, bid))
        return before, got, _state(world)

    before, got, back = _run(world, go)
    assert got["state"] == "done" and _parts(back) == _parts(before)
    assert order.count("copy") == 1 and order[-1] == "copy", order
    assert {"publishable", "diff"} <= set(order), order


def test_r8_the_version_that_is_live_still_gets_its_data_back(world) -> None:  # noqa: F811
    """No new version comes, so the draft stays too."""
    async def go() -> Any:
        before = _state(world)
        bid = (await _export(world))["backup_id"]
        await _record(world.a, OWEN, world.pid, "invoice", {"title": "Late"})
        sha = await _draft(world, _total)
        got = _ok(await _restore(world, bid))
        return before, got, sha, await _draft(world)

    before, got, sha, now = _run(world, go)
    assert _parts(_state(world), *_DATA, "app") == _parts(before, *_DATA, "app")
    assert (got["created"], got["version"]["version"], got["removed_records"]) == (False, 1, 1)
    assert sha == now


def test_r8_no_number_comes_twice(world) -> None:  # noqa: F811
    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, _more), None))
        await _record(world.a, OWEN, world.pid, "line", {"price": 1})
        bid = (await _export(world))["backup_id"]
        await _record(world.a, OWEN, world.pid, "line", {"price": 2})
        _ok(await _restore(world, bid))
        await _record(world.a, OWEN, world.pid, "line", {"price": 3})

    _run(world, go)
    assert sorted(r["no"][-1] for r in _data(world, "line").values()) == ["1", "3"]


def test_r8_a_field_with_no_room_comes_back_without_its_index(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        bid, _ = await _overwrite(world)
        # The org has room for one field beside the hot fields of its other apps.
        [(others,)] = _admin(
            world, "SELECT count(*) FROM studio_object_fields f JOIN studio_objects o "
                   "ON o.id = f.object_id WHERE f.hot AND o.package_id <> CAST(:p AS uuid) "
                   "AND f.organization_id = CAST(:a AS uuid)", p=world.pid, a=world.a)
        monkeypatch.setattr(objects_store, "MAX_HOT_PER_ORG", others + 1)
        return _ok(await _restore(world, bid))

    got = _run(world, go)
    hot = {(r[0], r[1]) for r in _admin(
        world, "SELECT o.name, f.key FROM studio_object_fields f JOIN studio_objects o "
               "ON o.id = f.object_id WHERE f.hot AND o.package_id = CAST(:p AS uuid)",
        p=world.pid)}
    # The fixture has one hot field too.
    want = {("invoice", "title"), ("line", "invoice"), ("line", "price"), ("claim_line", "claim")}
    assert len(hot) == 1
    assert {(u["object"], u["field"]) for u in got["unindexed"]} == want - hot
    assert len(_data(world, "line")) == 3


@pytest.mark.parametrize("name, limit, part", [
    ("MAX_OBJECTS_PER_ORG", 1, "tables"), ("MAX_RECORDS_PER_ORG", 2, "records"),
    ("MAX_RECORD_BYTES_PER_ORG", 10, "bytes")])
def test_r8_a_cap_of_the_org_changes_nothing(world, monkeypatch, name, limit, part) -> None:  # noqa: F811
    async def go() -> Any:
        bid, _ = await _overwrite(world)
        mark = _state(world)
        monkeypatch.setattr(objects_store, name, limit)
        return mark, await _restore(world, bid)

    mark, got = _run(world, go)
    detail = _no(got, "org_full")
    assert part in detail["message"] and detail["limit"] == limit < detail["holds"]
    assert _state(world) == mark


def test_r8_an_append_only_table_keeps_its_rows(world) -> None:  # noqa: F811
    def ledger(d: Any) -> None:
        d["objects"].append({"name": "led", "append_only": True,
                             "fields": [{"key": "note", "type": "text"}]})

    async def go() -> Any:
        first = (await _export(world))["backup_id"]
        _ok(await _publish(world, await _draft(world, ledger), None))
        await _record(world.a, OWEN, world.pid, "led", {"note": "a"})
        bid = (await _export(world))["backup_id"]
        await _record(world.a, OWEN, world.pid, "led", {"note": "b"})
        late = await _record(world.a, OWEN, world.pid, "invoice", {"title": "Late"})
        led = _data(world, "led")
        got = _ok(await _restore(world, bid))
        assert _data(world, "led") == led and late not in _data(world)
        mark = _state(world)
        # The first backup has no such table, so its restore must remove the ledger.
        return got, mark, await _restore(world, first, key="restore-2")

    got, mark, no = _run(world, go)
    # `log` is the append-only table of the fixture.
    assert got["kept_objects"] == ["led", "log"] and got["removed_records"] == 1
    _no(no, "append_only")
    assert _state(world) == mark


def test_r8_a_restore_opens_no_closed_value(world) -> None:  # noqa: F811
    """The field became sensitive after the backup. The value and the level stay closed."""
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        _level(world, "title", "restricted")
        got = _ok(await _restore(world, bid))
        page = await _call(world.a, OWEN, routes.list_backup_records, package_id=world.pid,
                           backup_id=got["before_backup_id"], object="invoice", cursor=None,
                           limit=500, agent=True)
        return got, page

    got, page = _run(world, go)
    assert [tuple(r) for r in _admin(
        world, "SELECT spec->>'sensitivity' FROM studio_object_fields WHERE key = 'title' "
               "AND object_id = CAST(:o AS uuid)", o=world.inv)] == [("restricted",)]
    assert page["withheld"] == ["title"]
    assert "title" not in json.dumps(got["counts"])


def test_r8_each_refusal_changes_nothing(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> None:
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, _total)
        mark = _state(world)
        _no(await _restore(world, bid, sha="b" * 64), "draft_changed")
        for kw, status in (({"member": ANA}, (403, 404)), ({"member": ZED, "org": world.b}, (404,)),
                           ({"key": "short"}, (422,)), ({"sha": None}, (422,))):
            got = await _restore(world, bid, **{"key": "restore-9", "sha": sha, **kw})
            assert isinstance(got, HTTPException) and got.status_code in status, kw
        got = await _restore(world, str(uuid.uuid4()), key="restore-8")
        assert got.status_code == 404
        monkeypatch.setattr(get_settings(), "studio_data_migrate_orgs", "")
        assert (await _restore(world, bid, key="restore-7")).status_code == 404
        monkeypatch.setattr(get_settings(), "studio_data_migrate_orgs", "*")
        assert _state(world) == mark
        # The refusal of the first key stays its answer, and another backup cannot take it.
        _no(await _restore(world, bid), "draft_changed")
        _no(await _restore(world, (await _export(world))["backup_id"]), "key_used")
        # A person sends no tree.
        _ok(await _restore(world, bid, key="restore-6", sha=None, agent=False))

    _run(world, go)


def test_r8_a_version_that_no_rule_takes_keeps_its_backup(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        bid, _ = await _overwrite(world)
        mark = _state(world)

        async def refuse(*_a: Any, **_k: Any) -> Any:
            raise packages_store.PackageStoreError("The action is gone.")
        monkeypatch.setattr(packages_store, "rollback", refuse)
        no = await _restore(world, bid)
        rows = (await _call(world.a, OWEN, routes.list_backups, package_id=world.pid))["backups"]
        return bid, mark, no, rows

    bid, mark, no, rows = _run(world, go)
    assert isinstance(no, HTTPException) and no.status_code == 422
    assert no.detail["message"] == "The action is gone."
    assert _state(world) == mark
    kept = {r["backup_id"]: r["expires_at"] for r in rows}
    assert kept[bid] is None
    assert _admin(world, "SELECT expires_at = 'infinity' FROM studio_data_backups WHERE id = "
                         "CAST(:b AS uuid)", b=bid)[0][0] is True


def test_r8_a_late_fault_changes_nothing(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        bid, _ = await _overwrite(world)
        mark = _state(world)

        async def fault(*_a: Any, **_k: Any) -> Any:
            raise RuntimeError("SECRET")
        monkeypatch.setattr(data_restore, "finish", fault)
        return bid, mark, await _restore(world, bid)

    bid, mark, no = _run(world, go)
    _no(no, "restore_stopped")
    assert "SECRET" not in json.dumps(no.detail) and _state(world) == mark
    # The copy went with the transaction.
    assert _admin(world, "SELECT count(*) FROM studio_backup_rows WHERE backup_id <> "
                         "CAST(:b AS uuid)", b=bid)[0][0] == 0


def test_r8_one_job_of_an_app_runs_at_a_time(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> None:
        bid = (await _export(world))["backup_id"]
        go_on, real = asyncio.Event(), data_restore.begin

        async def wait(*a: Any, **k: Any) -> Any:
            await go_on.wait()
            return await real(*a, **k)
        monkeypatch.setattr(data_restore, "begin", wait)
        monkeypatch.setattr(routes, "MOVE_WAIT_SECONDS", 0.2)
        sha = await _draft(world)
        first = await _restore(world, bid, wait=False, sha=sha)
        assert first["state"] == "running"
        assert (await _restore(world, bid, wait=False, sha=sha))["before_backup_id"] == (
            first["before_backup_id"])
        _no(await _restore(world, bid, key="restore-2", sha=sha), "backup_runs")
        busy = await _call(world.a, OWEN, routes.start_backup, package_id=world.pid)
        assert isinstance(busy, HTTPException) and busy.status_code == 503
        held = await _call(world.a, OWEN, routes.delete_backup, package_id=world.pid,
                           backup_id=first["before_backup_id"])
        _no(held, "backup_in_use")
        go_on.set()
        _ok(await _restore(world, bid, sha=sha))

    _run(world, go)


def test_r8_the_list_and_the_delete_of_the_page(world) -> None:  # noqa: F811
    async def go() -> None:
        a = (await _export(world))["backup_id"]
        b = (await _export(world))["backup_id"]
        kw = {"package_id": world.pid}
        got = await _call(world.a, OWEN, routes.list_backups, **kw)
        assert [r["backup_id"] for r in got["backups"]] == [b, a] and got["can_restore"]
        assert datetime.now(UTC) + timedelta(days=29) < got["backups"][0]["expires_at"]
        for member, org in ((ANA, world.a), (ZED, world.b)):
            assert isinstance(await _call(org, member, routes.list_backups, **kw), HTTPException)
            assert isinstance(await _call(org, member, routes.delete_backup, backup_id=a, **kw),
                              HTTPException)
        gone = await _call(world.a, OWEN, routes.delete_backup, backup_id=a, **kw)
        assert gone.status_code == 204
        await asyncio.gather(*data_backups._JOBS)
        assert [r["backup_id"] for r in (await _call(
            world.a, OWEN, routes.list_backups, **kw))["backups"]] == [b]
        assert _admin(world, "SELECT count(*) FROM studio_backup_rows WHERE backup_id = "
                             "CAST(:b AS uuid)", b=a)[0][0] == 0

    _run(world, go)


def test_r8_the_writer_names_each_column(world) -> None:  # noqa: F811
    """A new column of a live table must go into the restore too, or a restore drops it."""
    def cols(table: str) -> set[str]:
        return {r[0] for r in _admin(
            world, "SELECT column_name FROM information_schema.columns WHERE table_name = :t "
                   "AND table_schema = current_schema()", t=table)} - {"organization_id"}

    for table, sql in (("studio_objects", objects_store._BACK_OBJECTS_SQL),
                       ("studio_object_fields", objects_store._BACK_FIELDS_SQL),
                       ("studio_object_counters", objects_store._BACK_COUNTERS_SQL),
                       ("studio_records", objects_store._BACK_RECORDS_SQL),
                       ("studio_record_changes", objects_store._BACK_HISTORY_SQL),
                       ("studio_record_files", files_store._PUT_COPY_BACK_SQL)):
        named = {c.strip() for c in sql.split("(", 1)[1].split(")", 1)[0].split(",")}
        # A released upload is not in a backup.
        assert cols(table) - {"released_at"} == named, table


async def _publish_again(w: Any) -> None:
    """The owner changes one label of the restored draft and publishes it."""
    def label(d: Any) -> None:
        _object(d, "invoice")["label"] = "Bill"
    _ok(await _publish(w, await _draft(w, label), None))


def _case(d: Any) -> None:
    """`led` is a table of records. `floor` reads two hot fields of `case`."""
    d["objects"] += [
        {"name": "led", "fields": [{"key": "note", "type": "text"}]},
        {"name": "case", "fields": [
            {"key": "status", "type": "text", "hot": True}, {"key": "qty", "type": "number", "hot": True},
            {"key": "city", "type": "text", "hot": True}, {"key": "pay", "type": "number"}],
         "rules": [{"name": "floor", "kind": "group_sum_min", "field": "qty",
                    "group_by": ["status"], "min": 0}]}]


@pytest.mark.parametrize("was", [True, False])
def test_r8_a_ledger_that_changed_keeps_its_shape(world, was) -> None:  # noqa: F811
    """The table got a field, or turned append-only, after the backup."""
    def first(d: Any) -> None:
        _case(d)
        _object(d, "led")["append_only"] = was

    def second(d: Any) -> None:
        _object(d, "led")["append_only"] = True
        _object(d, "led")["fields"].append({"key": "x", "type": "text"})

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, first), None))
        await _record(world.a, OWEN, world.pid, "led", {"note": "a"})
        bid = (await _export(world))["backup_id"]
        _ok(await _publish(world, await _draft(world, second), None))
        await _record(world.a, OWEN, world.pid, "led", {"note": "b", "x": "c"})
        rows = _data(world, "led")
        got = _ok(await _restore(world, bid))
        assert _data(world, "led") == rows and len(rows) == 2
        await _record(world.a, OWEN, world.pid, "led", {"note": "d", "x": "e"})
        await _publish_again(world)
        rows = _data(world, "led")
        # The undo finds the ledger as it was, with the rows of now.
        _ok(await _restore(world, got["before_backup_id"], key="undo-0001"))
        assert _data(world, "led") == rows
        await _publish_again(world)
        return got

    assert "led" in _run(world, go)["kept_objects"]


@pytest.mark.parametrize("old, new", [("personal", "restricted"), ("normal", "personal"),
                                      (None, "restricted")])
def test_r8_a_level_that_rose_does_not_stop_a_restore(
        world, monkeypatch, old, new) -> None:  # noqa: F811
    """The old version declares a lower level, or its table is open to each member."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    def first(d: Any) -> None:
        _case(d)
        if old is not None:
            _object(d, "case")["fields"][3]["sensitivity"] = old

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, first), None))
        await _record(world.a, OWEN, world.pid, "case", {"status": "a", "qty": 1, "pay": 5})
        bid = (await _export(world))["backup_id"]

        def second(d: Any) -> None:
            o = _object(d, "case")
            o["fields"][3]["sensitivity"] = new
            o["fields"].append({"key": "owner", "type": "person", "hot": True})
            o["access"] = [
                {"role": "hr", "read": "all", "write": "all", "hide": ["owner"], "reveal": ["pay"]},
                {"role": "staff", "read": {"where": "owner = $me"}}]
            d["roles"] = [*d.get("roles", []), "hr"]
        _ok(await _publish(world, await _draft(world, second), None))
        _ok(await _restore(world, bid))
        await _publish_again(world)

    _run(world, go)
    [(access,)] = _admin(world, "SELECT access FROM studio_objects WHERE name = 'case' "
                                "AND package_id = CAST(:p AS uuid)", p=world.pid)
    # Only a restricted field keeps the table closed, less what names the new field.
    assert access == ([{"role": "hr", "read": "all", "write": "all", "reveal": ["pay"]}]
                      if new == "restricted" else None)
    assert [tuple(r) for r in _admin(
        world, "SELECT f.spec->>'sensitivity' FROM studio_object_fields f JOIN studio_objects o "
               "ON o.id = f.object_id WHERE o.name = 'case' AND f.key = 'pay'")] == [(new,)]
    assert [r["pay"] for r in _data(world, "case").values()] == [5]


@pytest.mark.parametrize("closed", [None, ("case", 3), ("led", 0)])
def test_r8_an_old_pdf_opens_for_a_viewer_only_when_no_table_is_more_closed(
        world, monkeypatch, closed) -> None:  # noqa: F811
    """A PDF prints the values that were open at its version. A field of any table that
    is sensitive now can be in it, so the file then stays shut for a viewer (404).
    Mutation: let ``objects_store.same_reach`` answer True -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    async def serve(member: str, rid: str, fid: str) -> int:
        return (await _serve(world.a, member, world.pid, rid, fid, "case"))[0]

    async def go() -> Any:
        def first(d: Any) -> None:
            _case(d)
            _object(d, "case")["fields"].append({"key": "pdf", "type": "file"})
            d["actions"] = [*d.get("actions", []), {"id": "case_get", "uses": "object:case.get"}]
        was = _ok(await _publish(world, await _draft(world, first), None))["version"]["version"]
        await _record(world.a, OWEN, world.pid, "led", {"note": "x"})
        rid = await _record(world.a, OWEN, world.pid, "case", {"status": "a", "qty": 1, "pay": 5})
        oid = await _oid(world.a, world.pid, "case")
        async with tenant_session(world.a) as db:
            fid = await files_store.put_file(
                db, OWEN, package_id=world.pid, object_id=oid, record_id=rid, field_key="pdf",
                name="case.pdf", mime="application/pdf", content=PDF, app_version=was)
            assert await objects_store.update_record(
                db, OWEN, oid, rid, {"pdf": {"id": fid}}, package_id=world.pid, viewer=Viewer(OWEN))
            mine = await host_store.install_at_scope(
                db, app_id=world.pid, scope_kind="private", scope_subject=OWEN)
            await promotion.share_with_people(db, install_id=mine.id, emails=[ANA], sharer=OWEN)
        out = [await serve(ANA, rid, fid)]
        bid = (await _export(world))["backup_id"]

        def second(d: Any) -> None:
            if closed is None:
                d["purpose"] = "Version three."
            else:
                _object(d, closed[0])["fields"][closed[1]]["sensitivity"] = "personal"
        _ok(await _publish(world, await _draft(world, second), None))
        out.append(await serve(ANA, rid, fid))
        got = _ok(await _restore(world, bid))
        assert got["version"]["version"] == was + 2
        return [*out, await serve(ANA, rid, fid), await serve(OWEN, rid, fid)]

    assert _run(world, go) == [200, 404, 200 if closed is None else 404, 200]


def test_r8_an_old_pdf_keeps_its_number_when_only_the_access_differs(world) -> None:  # noqa: F811
    """No level changes. The ledger `led` has a new field, so it keeps its entry of now with its
    `access`, and the PDF of a `case` can print its lines. Mutation: drop the `access` from
    ``objects_store.same_reach`` -> red."""
    async def go() -> Any:
        def first(d: Any) -> None:
            _case(d)
            _object(d, "led")["append_only"] = True
            _object(d, "case")["fields"].append({"key": "pdf", "type": "file"})
        was = _ok(await _publish(world, await _draft(world, first), None))["version"]["version"]
        rid = await _record(world.a, OWEN, world.pid, "case", {"status": "a", "qty": 1, "city": "Pune"})
        oid = await _oid(world.a, world.pid, "case")
        async with tenant_session(world.a) as db:
            fid = await files_store.put_file(
                db, OWEN, package_id=world.pid, object_id=oid, record_id=rid, field_key="pdf",
                name="case.pdf", mime="application/pdf", content=PDF, app_version=was)
            assert await objects_store.update_record(
                db, OWEN, oid, rid, {"pdf": {"id": fid}}, package_id=world.pid, viewer=Viewer(OWEN))
        bid = (await _export(world))["backup_id"]

        def second(d: Any) -> None:
            _object(d, "led")["fields"].append({"key": "extra", "type": "text"})
            _object(d, "led")["access"] = [{"role": "staff", "read": "all", "hide": ["note"]}]
        _ok(await _publish(world, await _draft(world, second), None))
        _ok(await _restore(world, bid))
        return was, fid

    was, fid = _run(world, go)
    assert [r[0] for r in _admin(world, "SELECT access IS NOT NULL FROM studio_objects WHERE "
                                        "name = 'led' AND package_id = CAST(:p AS uuid)", p=world.pid)] == [True]
    assert [r[0] for r in _admin(world, "SELECT app_version FROM studio_record_files WHERE "
                                        "id = CAST(:f AS uuid)", f=fid)] == [was]


@pytest.mark.parametrize("records", [0, 1])
def test_r8_a_restore_lowers_no_level_and_a_view_of_then_does_not_stop_it(
        world, monkeypatch, records) -> None:  # noqa: F811
    """SHARE-2c-2. With no record and no history, a publish can lower a level. A restore
    never does. A publish refuses a view that sorts by a restricted field, and a restore
    does not: the door refuses that read, and a member must be able to undo."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)
    view = {"id": "cases", "block": "table", "object": "case",
            "source": {"object": "case", "args": {"sort": [{"field": "pay", "dir": "desc"}]}}}
    # A region of a layout takes one block type, so the restore must keep the stat a stat.
    stat = {"id": "paid", "block": "stat", "title": "Paid", "source": {"action": "paysum", "args": {
        "measures": [{"op": "sum", "field": "pay"}]}}}
    page = {"id": "money", "title": "Money", "layout": "dashboard", "regions": {"kpis": ["paid"]}}

    def drop(d: Any) -> None:
        d["views"] = [v for v in d["views"] if v["id"] not in ("cases", "paid")]
        d["pages"] = [p for p in d["pages"] if p["id"] != "money"]

    async def go() -> Any:
        def first(d: Any) -> None:
            _case(d)
            _object(d, "case")["fields"][3]["sensitivity"] = "personal"
            d["views"] = [*d.get("views", []), view, stat]
            d["pages"] = [*d.get("pages", []), page]
            d["actions"] = [*d.get("actions", []), {"id": "paysum", "uses": "object:case.aggregate"}]
        _ok(await _publish(world, await _draft(world, first), None))
        for _ in range(records):
            await _record(world.a, OWEN, world.pid, "case", {"status": "a", "qty": 1, "pay": 5})
        bid = (await _export(world))["backup_id"]

        def second(d: Any) -> None:
            _object(d, "case")["fields"][3]["sensitivity"] = "restricted"
            _object(d, "case")["access"] = [{"role": "hr", "read": "all", "write": "all"}]
            d["roles"] = [*d.get("roles", []), "hr"]
        no = await _publish(world, await _draft(world, second), None)
        assert isinstance(no, HTTPException) and "`cases`" in json.dumps(no.detail)
        _ok(await _publish(world, await _draft(world, drop), None))
        _ok(await _restore(world, bid))
        [(views,)] = _admin(
            world, "SELECT v.manifest->'views' FROM app_versions v JOIN apps a ON a.id = v.app_id "
                   "AND a.live_version = v.version WHERE a.id = CAST(:p AS uuid)", p=world.pid)
        assert [v["source"] for v in views if v["id"] == "cases"] == [view["source"]]
        assert [v["block"] for v in views if v["id"] == "paid"] == ["stat"]
        # The next publish names each view, and it works after the change.
        no = await _publish(world, await _draft(world, lambda d: d.update(purpose="Next.")), None)
        assert isinstance(no, HTTPException)
        assert "`cases`" in json.dumps(no.detail) and "`paid`" in json.dumps(no.detail)
        _ok(await _publish(world, await _draft(world, drop), None))

    _run(world, go)
    assert [tuple(r) for r in _admin(
        world, "SELECT f.spec->>'sensitivity' FROM studio_object_fields f JOIN studio_objects o "
               "ON o.id = f.object_id WHERE o.name = 'case' AND f.key = 'pay'")] == [("restricted",)]
    assert [r["pay"] for r in _data(world, "case").values()] == [5] * records


def test_r8_an_export_of_then_leaves_out_a_field_that_is_sensitive_now(
        world, monkeypatch) -> None:  # noqa: F811
    """BRAIN-9a. No version may export a field with a level. The level rose after the
    version, so the restore takes that field out of `exports`, and it is not refused."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    async def go() -> Any:
        def first(d: Any) -> None:
            _case(d)
            d["exports"] = [{"object": "case", "fields": ["qty", "pay"]}]
        _ok(await _publish(world, await _draft(world, first), None))
        await _record(world.a, OWEN, world.pid, "case", {"status": "a", "qty": 1, "pay": 5})
        bid = (await _export(world))["backup_id"]

        def second(d: Any) -> None:
            _object(d, "case")["fields"][3]["sensitivity"] = "personal"
        no = await _publish(world, await _draft(world, second), None)
        assert isinstance(no, HTTPException) and "exports" in json.dumps(no.detail)
        _ok(await _publish(world, await _draft(world, lambda d: d.pop("exports")), None))
        _ok(await _restore(world, bid))
        # The version that came back is the draft too, and the next publish takes it.
        _ok(await _publish(world, await _draft(world, lambda d: d.update(purpose="Next.")), None))

    _run(world, go)
    kept = _admin(world, "SELECT manifest->'exports' FROM app_versions "
                         "WHERE app_id = CAST(:p AS uuid) ORDER BY version DESC LIMIT 2", p=world.pid)
    assert [r[0] for r in kept] == [[{"object": "case", "fields": ["qty"]}]] * 2
    assert [r["pay"] for r in _data(world, "case").values()] == [5]


def test_an_export_with_no_open_field_goes() -> None:
    """Also a total of a sensitive field: the taint of the rules counts, as in the sync."""
    import types

    spec = objects_store.FieldSpec
    row = types.SimpleNamespace(
        id="1", name="case", constraints=(), append_only=False, access=None,
        fields=(spec(key="pay", type="number", sensitivity="personal"),
                spec(key="twice", type="number"), spec(key="qty", type="number")))
    old = {"objects": [{"name": "case", "rules": [
        {"name": "two", "kind": "formula", "target": "twice", "rounding": "up",
         "expr": {"fn": "mul", "args": [{"ref": "pay"}, {"num": "2"}]}}], "fields": [
            {"key": k, "type": "number"} for k in ("pay", "twice", "qty")]}]}

    def left(*fields: str) -> Any:
        doc = {**old, "exports": [{"object": "case", "fields": list(fields)}]}
        return objects_store.fit_to_rows(doc, [], [row], [row], ()).manifest["exports"]
    assert left("pay", "twice") == []
    assert left("pay", "twice", "qty") == [{"object": "case", "fields": ["qty"]}]
    assert "exports" not in objects_store.fit_to_rows(old, [], [row], [row], ()).manifest


def _room(w: Any, n: int) -> int:
    """The cap that leaves room for *n* hot fields beside the other apps of the org."""
    [(others,)] = _admin(
        w, "SELECT count(*) FROM studio_object_fields f JOIN studio_objects o ON o.id = f.object_id "
           "WHERE f.hot AND o.package_id <> CAST(:p AS uuid) "
           "AND f.organization_id = CAST(:a AS uuid)", p=w.pid, a=w.a)
    return int(others) + n


def test_r8_the_index_room_goes_to_the_rules_first(world, monkeypatch) -> None:  # noqa: F811
    """A cold field under a rule would stop each write of its table."""
    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, _case), None))
        await _record(world.a, OWEN, world.pid, "case", {"status": "a", "qty": 1, "city": "x"})
        bid = (await _export(world))["backup_id"]
        monkeypatch.setattr(objects_store, "MAX_HOT_PER_ORG", _room(world, 1))
        mark = _state(world)
        no = await _restore(world, bid)
        assert _state(world) == mark
        monkeypatch.setattr(objects_store, "MAX_HOT_PER_ORG", _room(world, 2))
        got = _ok(await _restore(world, bid, key="restore-2"))
        await _record(world.a, OWEN, world.pid, "case", {"status": "a", "qty": 2})
        # The next backup holds `city` with no index, and the org still has no room.
        cold = (await _export(world))["backup_id"]
        return no, got, _ok(await _restore(world, cold, key="restore-3"))

    no, got, again = _run(world, go)
    detail = _no(no, "org_full")
    assert detail["holds"] == detail["limit"] + 1
    for done in (got, again):
        assert [u["field"] for u in done["unindexed"] if u["object"] == "case"] == ["city"]


def test_r8_a_kept_backup_never_goes_for_a_newer_one(world) -> None:  # noqa: F811
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        async with tenant_session(world.a) as db:
            await data_backups.keep(db, bid)
        for _ in range(data_backups.KEEP_UNUSED + 1):
            await _export(world)
        return bid

    bid = _run(world, go)
    assert _admin(world, "SELECT expires_at = 'infinity' FROM studio_data_backups "
                         "WHERE id = CAST(:b AS uuid)", b=bid)[0][0] is True


def test_r8_a_busy_store_ends_the_job_and_a_new_key_works(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        with monkeypatch.context() as m:
            async def busy(*_: Any, **__: Any) -> None:
                raise objects_store.StoreBusy("busy")
            m.setattr(data_restore, "begin", busy)
            first = await _restore(world, bid)
        return first, await _restore(world, bid), await _restore(world, bid, key="restore-2")

    first, same, new = _run(world, go)
    assert _no(first, "restore_stopped") == _no(same, "restore_stopped")
    assert _ok(new)["state"] == "done"


def test_r8_a_repeat_does_not_wait_and_outlives_the_backup(world, monkeypatch) -> None:  # noqa: F811
    """The job holds its own row while it works. A repeat of the key reads past it."""
    async def go() -> Any:
        monkeypatch.setattr(routes, "MOVE_WAIT_SECONDS", 0.1)
        bid = (await _export(world))["backup_id"]
        held, go_on, real = asyncio.Event(), asyncio.Event(), data_restore.put_back

        async def slow(*a: Any, **kw: Any) -> Any:
            held.set()
            await go_on.wait()
            return await real(*a, **kw)
        monkeypatch.setattr(data_restore, "put_back", slow)
        sha = await _draft(world)
        await _restore(world, bid, wait=False, sha=sha)
        await asyncio.wait_for(held.wait(), 20)
        again = await asyncio.wait_for(_restore(world, bid, wait=False, sha=sha), 3)
        go_on.set()
        done = _ok(await _restore(world, bid, sha=sha))
        async with tenant_session(world.a) as db:
            assert await data_backups.end(db, world.pid, bid)
        return again, done, _ok(await _restore(world, bid, sha=sha))

    again, done, late = _run(world, go)
    assert (again["state"], done["state"]) == ("running", "done") and late == done


def _paid(d: Any, currency: str | None = None) -> None:
    """`acct` holds two totals over the append-only `pay`, and a formula that reads one."""
    kind = {"type": "money" if currency else "number"}
    amount = {"key": "amt", **kind, "hot": True}
    total = {"name": "paid", "kind": "rollup", "source": "pay", "via": "acct", "agg": "sum",
             "field": "amt", "target": "paid", **({"currency": currency} if currency else {})}
    if currency:
        d["objects"] += [
            {"name": "acct", "fields": [{"key": "name", "type": "text"}, {"key": "paid", **kind}],
             "rules": [total]},
            {"name": "pay", "label": "Payments made", "append_only": True, "fields": [
                {"key": "acct", "type": "relation", "to": "acct", "hot": True}, amount]}]
        return
    d["objects"] += [
        {"name": "acct", "fields": [
            {"key": "name", "type": "text"}, {"key": "paid", "type": "number", "hot": True},
            {"key": "n", "type": "number"}, {"key": "twice", "type": "number", "hot": True}],
         "rules": [total,
                   {"name": "count", "kind": "rollup", "source": "pay", "via": "acct",
                    "agg": "count", "target": "n"},
                   {"name": "twice", "kind": "formula", "target": "twice", "rounding": "half_up",
                    "expr": {"fn": "add", "args": [{"ref": "paid"}, {"ref": "paid"}]}}]},
        {"name": "pay", "label": "Payments made", "append_only": True, "fields": [
            {"key": "acct", "type": "relation", "to": "acct", "hot": True}, amount]}]


def test_r8_a_total_over_a_ledger_follows_the_rows_of_now(world) -> None:  # noqa: F811
    async def pay(acct: str, amt: float) -> None:
        await _record(world.a, OWEN, world.pid, "pay", {"acct": {"id": acct}, "amt": amt})

    def index(acct: str) -> dict[str, float]:
        return {k: float(v) for k, v in _admin(
            world, "SELECT field_key, v_num FROM studio_record_hot "
                   "WHERE record_id = CAST(:r AS uuid)", r=acct)}

    async def go() -> None:
        _ok(await _publish(world, await _draft(world, _paid), None))
        acct = await _record(world.a, OWEN, world.pid, "acct", {"name": "A"})
        still = await _record(world.a, OWEN, world.pid, "acct", {"name": "B"})
        await pay(acct, 10)
        bid = (await _export(world))["backup_id"]
        times = _admin(world, "SELECT updated_at FROM studio_records WHERE id = CAST(:r AS uuid)",
                       r=acct)
        await pay(acct, 20)
        _ok(await _restore(world, bid))
        found = _data(world, "acct")
        assert found[acct] == {"name": "A", "paid": 30, "n": 2, "twice": 60}
        assert found[still] == {"name": "B", "paid": 0, "n": 0, "twice": 0}
        assert index(acct) == {"paid": 30, "twice": 60}
        assert _admin(world, "SELECT updated_at FROM studio_records WHERE id = CAST(:r AS uuid)",
                      r=acct) == times
        # The next payment counts from the right total.
        await pay(acct, 1)
        assert _data(world, "acct")[acct]["paid"] == 31

    _run(world, go)


def test_r8_a_restore_reads_only_the_totals_that_can_differ(world, monkeypatch) -> None:  # noqa: F811
    """Mutation: compute each parent, and the count of the aggregates goes red."""
    async def go() -> int:
        monkeypatch.setattr(objects_store, "MOVE_PAGE", 1)
        _ok(await _publish(world, await _draft(world, _paid), None))
        accts = [await _record(world.a, OWEN, world.pid, "acct", {"name": str(n)})
                 for n in range(5)]
        for acct in accts:
            await _record(world.a, OWEN, world.pid, "pay", {"acct": {"id": acct}, "amt": 10})
        bid = (await _export(world))["backup_id"]
        for acct in accts[:2]:
            await _record(world.a, OWEN, world.pid, "pay", {"acct": {"id": acct}, "amt": 5})
        calls, real = [], objects_store.build_rollup
        with monkeypatch.context() as m:
            m.setattr(objects_store, "build_rollup",
                      lambda *a, **kw: calls.append(kw["parent_id"]) or real(*a, **kw))
            _ok(await _restore(world, bid))
        found = _data(world, "acct")
        assert [found[a]["paid"] for a in accts] == [15, 15, 10, 10, 10]
        assert set(calls) == set(accts[:2])
        return len(calls)

    assert _run(world, go) == 4  # two parents, each with two roll-ups


def test_r8_a_total_that_the_old_version_refuses_stops_the_restore(world) -> None:  # noqa: F811
    """The old version holds a limit, and the ledger of now is past it."""
    def limit(d: Any) -> None:
        _paid(d)
        _object(d, "acct")["rules"].append(
            {"name": "most", "kind": "range", "field": "paid", "max": 25})

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, limit), None))
        acct = await _record(world.a, OWEN, world.pid, "acct", {"name": "A"})
        pay = {"acct": {"id": acct}, "amt": 20}
        await _record(world.a, OWEN, world.pid, "pay", pay)
        bid = (await _export(world))["backup_id"]
        _ok(await _publish(world, await _draft(
            world, lambda d: _object(d, "acct")["rules"].pop()), None))
        await _record(world.a, OWEN, world.pid, "pay", pay)
        mark = _state(world)
        no = await _restore(world, bid)
        assert _state(world) == mark
        return no

    assert "tables Payments made changed" in _no(_run(world, go), "append_only")["message"]


def test_r8_a_money_total_follows_the_ledger_in_one_currency(world) -> None:  # noqa: F811
    async def go() -> Any:
        async def pay(minor: int, currency: str) -> None:
            await _record(world.a, OWEN, world.pid, "pay", {
                "acct": {"id": acct}, "amt": {"minor": minor, "currency": currency}})
        _ok(await _publish(world, await _draft(world, lambda d: _paid(d, "INR")), None))
        acct = await _record(world.a, OWEN, world.pid, "acct", {"name": "A"})
        await pay(1000, "INR")
        bid = (await _export(world))["backup_id"]
        await pay(500, "INR")
        _ok(await _restore(world, bid))
        assert _data(world, "acct")[acct]["paid"] == {"minor": 1500, "currency": "INR"}
        # The next version takes no total, so a payment in another currency passes.
        _ok(await _publish(world, await _draft(
            world, lambda d: _object(d, "acct").pop("rules")), None))
        await pay(5, "USD")
        mark = _state(world)
        no = await _restore(world, bid, key="restore-2")
        assert _state(world) == mark
        return no

    _no(_run(world, go), "append_only")


def test_r8_a_restore_waits_for_a_batch_an_install_and_a_fresh_backup(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> None:
        bid = (await _export(world))["backup_id"]
        # The install of a version that is still live does not move, so another one goes live.
        await _publish_again(world)
        mark = _state(world)
        _admin(world, "INSERT INTO studio_batches (organization_id, package_id, action, "
                      "list_digest, total, created_by) VALUES (CAST(:o AS uuid), "
                      "CAST(:p AS uuid), 'x', :d, 1, :me)", o=world.a, p=world.pid, me=OWEN, d="a" * 64)
        _no(await _restore(world, bid, key="refuse-1"), "batch_open")
        _admin(world, "DELETE FROM studio_batches")

        async def behind(*a: Any, **kw: Any) -> Any:
            return [("org", 1)], 0
        with monkeypatch.context() as m:
            m.setattr(packages.host_store, "reach_of_publish", behind)
            _no(await _restore(world, bid, key="refuse-2"), "installs_behind")
        _admin(world, "UPDATE studio_data_backups SET app_version = NULL "
                      "WHERE id = CAST(:b AS uuid)", b=bid)
        _no(await _restore(world, bid, key="refuse-3"), "no_version")
        _admin(world, "UPDATE studio_data_backups SET expires_at = now() "
                      "WHERE id = CAST(:b AS uuid)", b=bid)
        assert (await _restore(world, bid, key="refuse-4")).status_code == 404
        assert _state(world) == mark

    _run(world, go)


def test_r8_the_copy_of_now_has_no_size_limit(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> None:
        bid = (await _export(world))["backup_id"]
        monkeypatch.setattr(data_backups, "BACKUP_ORG_BYTES", 1)
        _ok(await _restore(world, bid))

    _run(world, go)


def test_r8_a_key_stays_used_after_its_backup_went(world) -> None:  # noqa: F811
    async def go() -> None:
        bid = (await _export(world))["backup_id"]
        got = _ok(await _restore(world, bid))
        async with tenant_session(world.a) as db:
            assert await data_backups.end(db, world.pid, got["before_backup_id"])
        _admin(world, "DELETE FROM studio_data_backups WHERE id = CAST(:b AS uuid)",
               b=got["before_backup_id"])
        mark = _state(world)
        _no(await _restore(world, bid), "key_used")
        assert _state(world) == mark

    _run(world, go)


def test_r8_a_ledger_keeps_a_formula_that_came_later(world) -> None:  # noqa: F811
    """No computed field can come to a table with records, so the undo needs it to stay."""
    def first(d: Any) -> None:
        _case(d)
        _object(d, "led").update(append_only=True, fields=[
            {"key": "a", "type": "number"}, {"key": "double", "type": "number"}])

    def second(d: Any) -> None:
        _object(d, "led")["rules"] = [
            {"name": "sum", "kind": "formula", "target": "double", "rounding": "half_up",
             "expr": {"fn": "add", "args": [{"ref": "a"}, {"ref": "a"}]}}]

    async def go() -> None:
        _ok(await _publish(world, await _draft(world, first), None))
        bid = (await _export(world))["backup_id"]
        _ok(await _publish(world, await _draft(world, second), None))
        await _record(world.a, OWEN, world.pid, "led", {"a": 2})
        got = _ok(await _restore(world, bid))
        await _record(world.a, OWEN, world.pid, "led", {"a": 3})
        _ok(await _restore(world, got["before_backup_id"], key="undo-0001"))
        await _publish_again(world)

    _run(world, go)
    assert sorted(r["double"] for r in _data(world, "led").values()) == [4, 6]


def test_r8_a_ledger_that_names_a_newer_table_stops_the_restore(world) -> None:  # noqa: F811
    def first(d: Any) -> None:
        _case(d)
        _object(d, "led").update(append_only=True, label="Stock moves")

    def second(d: Any) -> None:
        d["objects"].append({"name": "rate", "fields": [{"key": "name", "type": "text"}]})
        _object(d, "led")["fields"].append({"key": "rate", "type": "relation", "to": "rate"})

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, first), None))
        bid = (await _export(world))["backup_id"]
        _ok(await _publish(world, await _draft(world, second), None))
        mark = _state(world)
        no = await _restore(world, bid)
        assert _state(world) == mark
        return bid, no

    bid, no = _run(world, go)
    assert "tables Stock moves changed" in _no(no, "append_only")["message"]
    assert _admin(world, "SELECT expires_at = 'infinity' FROM studio_data_backups "
                         "WHERE id = CAST(:b AS uuid)", b=bid)[0][0] is True


def test_only_the_view_refusal_of_sensitive_fields_passes_in_a_restore() -> None:
    """Each other refusal of the validator stays, also on the same view."""
    from acb_common.studio_manifest import validate_manifest
    from gateway.studio import packages_store as store

    doc = {"studio": 1, "id": "pay", "name": "Pay", "purpose": "Test.", "roles": ["hr"],
           "objects": [{"name": "case", "label": "Case", "access": [{"role": "hr", "read": "all"}],
                        "fields": [{"key": "pay", "type": "number", "sensitivity": "restricted"}]}],
           "actions": [{"id": "sum", "uses": "object:case.aggregate"}],
           "views": [{"id": "top", "block": "stat", "source": {"action": "sum", "args": {
               "measures": [{"op": "sum", "field": "pay"}]}}}]}
    assert [e.path for e in validate_manifest(doc)] == ["$.views[0].source.args.measures[0].field"]
    with pytest.raises(store.PackageStoreError):
        store._check_publishable(doc, {}, str(uuid.uuid4()))
    store._check_publishable(doc, {}, str(uuid.uuid4()), old_views=True)
    doc["views"].append({"id": "top", "block": "table", "object": "gone"})
    with pytest.raises(store.PackageStoreError) as no:
        store._check_publishable(doc, {}, str(uuid.uuid4()), old_views=True)
    assert no.value.errors and all("restricted" not in e.message for e in no.value.errors)


def test_an_old_view_of_a_core_read_never_stops_a_restore() -> None:
    """BRAIN-8b-2 (task 6649). The check took a table of a core list with no columns before that
    slice. Such a version still restores, and a new publish names the fault. Mutation: drop
    ``core_read_problems`` from ``_view_refusals``."""
    from gateway.studio import packages_store as store

    catalog = {"crm.list_deals": "A"}
    doc = {"studio": 1, "id": "claims", "name": "Claims", "purpose": "Test.",
           "actions": [{"id": "deals", "uses": "crm.list_deals"}],
           "views": [{"id": "top", "block": "table", "source": {"action": "deals"}}]}
    store._check_publishable(doc, catalog, str(uuid.uuid4()), old_views=True)
    with pytest.raises(store.PackageStoreError) as no:
        store._check_publishable(doc, catalog, str(uuid.uuid4()))
    assert [e.path for e in no.value.errors] == ["$.views[0].columns"]
    # The same version with a menu count, and with the table as the list of a queue.
    doc["objects"] = [{"name": "visit", "fields": [{"key": "who", "type": "text"}]}]
    doc["views"].append({"id": "one", "block": "detail", "object": "visit"})
    doc["pages"] = [{"id": "p", "title": "P", "layout": "table_workspace", "regions": {"main": ["top"]}},
                    {"id": "q", "title": "Q", "layout": "work_queue", "regions": {"list": ["top"], "detail": ["one"]}}]
    doc["nav"] = [{"title": "Main", "rows": [{"page": "p", "label": "P", "count": True}, {"page": "q", "label": "Q", "count": True}]}]
    store._check_publishable(doc, catalog, str(uuid.uuid4()), old_views=True)
    with pytest.raises(store.PackageStoreError) as no:
        store._check_publishable(doc, catalog, str(uuid.uuid4()))
    assert sorted(e.path for e in no.value.errors) == [
        "$.nav[0].rows[0].count", "$.nav[0].rows[1].count", "$.pages[1].regions.list[0]", "$.views[0].columns"]
    doc["views"].append({"id": "top", "block": "table", "object": "gone"})
    with pytest.raises(store.PackageStoreError) as no:
        store._check_publishable(doc, catalog, str(uuid.uuid4()), old_views=True)
    assert all("column" not in e.message for e in no.value.errors)


def test_the_roles_of_a_kept_access_never_pass_the_limit() -> None:
    """Past 16 roles, one role that nobody has keeps the table closed."""
    import types

    pay = objects_store.FieldSpec(key="pay", type="number", sensitivity="restricted")
    grants = tuple(objects_store.Grant(role=f"new{n}") for n in range(8))
    row = types.SimpleNamespace(id="1", name="case", fields=(pay,), constraints=(),
                                append_only=False, access=grants)
    old = {"roles": [f"old{n}" for n in range(12)],
           "objects": [{"name": "case", "fields": [{"key": "pay", "type": "number"}]}]}
    got = objects_store.fit_to_rows(old, [], [row], [row], ())
    assert got.manifest["objects"][0]["access"] == [{"role": "restored_closed", "read": "all"}]
    assert got.manifest["roles"] == [*old["roles"], "restored_closed"]
    few = objects_store.fit_to_rows({**old, "roles": []}, [], [row], [row], ())
    assert len(few.manifest["objects"][0]["access"]) == 8


def _hr(d: Any, reveal: bool, level: str | None = "restricted") -> None:
    """`hr` reads each case, and the salary only with a ``reveal``."""
    case = _object(d, "case")
    case["fields"][3].pop("sensitivity", None)
    if level:
        case["fields"][3]["sensitivity"] = level
    case["access"] = [{"role": "hr", "read": "all", "write": "all",
                       **({"reveal": ["pay"]} if reveal else {})}]
    d["roles"] = sorted({*d.get("roles", []), "hr"})


def test_r8_a_restore_says_who_reads_a_sensitive_field_again(world, monkeypatch) -> None:  # noqa: F811
    """S3f (task 6864). A later version took the salary from `hr`, and the backup gives it back. The
    owner reads that before the press, and the answer and the audit row say it too. A table that
    was open again closes. Mutation: ``_opens`` over the rows of after for both sides -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    async def read(bid: str, **kw: Any) -> Any:
        return await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid, **kw)

    async def go() -> Any:
        def first(d: Any) -> None:
            _case(d)
            _hr(d, True)
            _object(d, "case")["label"] = "Case"
            _object(d, "led")["access"] = [{"role": "hr", "read": "all", "write": "all"}]
        _ok(await _publish(world, await _draft(world, first), None))
        await _record(world.a, OWEN, world.pid, "case", {"status": "a", "qty": 1, "pay": 5})
        bid = (await _export(world))["backup_id"]
        same = await read(bid)

        def second(d: Any) -> None:
            _hr(d, False)
            _object(d, "led").pop("access")
        _ok(await _publish(world, await _draft(world, second), None))
        mark = _state(world)
        early, agent = await read(bid), await read(bid, agent=True)
        assert _state(world) == mark
        done = _ok(await _restore(world, bid, agent=False))
        undo = await read(done["before_backup_id"])
        return same, early, agent, done, undo

    same, early, agent, done, undo = _run(world, go)
    opens = {"revealed": [["case", "hr", "pay"]], "lowered": [], "chat_readers": []}
    assert same["restore"]["sync"] == {"revealed": [], "lowered": [], "chat_readers": []} and same["restore"]["closed_objects"] == []
    assert early["restore"]["sync"] == done["sync"] == opens
    assert early["restore"]["closed_objects"] == done["closed_objects"] == ["led"]
    assert early["restore"]["labels"]["case"] == "Case"
    assert "restore" not in agent
    assert undo["restore"]["sync"]["revealed"] == [], "the undo closes the field"
    [(detail,)] = _admin(world, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                                "AND detail->>'op' = 'package.data_restore'", p=world.pid)
    assert detail["revealed"] == ["case.hr.pay"]


def test_r8_a_restore_says_who_reads_a_sensitive_field_in_the_chat(world, monkeypatch) -> None:  # noqa: F811
    """Task 6886. `case` is open now, so each member reads the salary in the app, and no AI chat gets it. The
    backup gives `hr` the ``reveal``, so the chat of `hr` gets it again. Mutation: no ``chat_readers`` -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    async def go() -> Any:
        def first(d: Any) -> None:
            _case(d)
            _hr(d, True, "personal")
        _ok(await _publish(world, await _draft(world, first), None))
        bid = (await _export(world))["backup_id"]
        _ok(await _publish(world, await _draft(world, lambda d: _object(d, "case").pop("access")), None))
        early = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid)
        return early["restore"], _ok(await _restore(world, bid, agent=False))

    early, done = _run(world, go)
    assert early["sync"] == done["sync"] == {"revealed": [], "lowered": [], "chat_readers": [["case", "hr", "pay"]]}
    [(detail,)] = _admin(world, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                                "AND detail->>'op' = 'package.data_restore'", p=world.pid)
    assert detail["chat_readers"] == ["case.hr.pay"] and "revealed" not in detail


def _gives(fields: list[str], copy: bool, *, first: bool = False) -> Any:
    """Export *fields* of `case`. The draft of a later version has the tables."""
    def edit(d: Any) -> None:
        if first:
            _case(d)
        d["exports"] = [{"object": "case", "fields": fields, **({"copy": True} if copy else {})}]
    return edit


PAY, QTY = ["case", "pay"], ["case", "qty"]


@pytest.mark.parametrize(("was", "now", "exported", "copied"), [
    ((["pay", "qty"], True), (["qty"], False), [PAY], [PAY, QTY]),
    # The entry of now leaves out `pay`, so no app copies `qty` until the restore.
    ((["pay", "qty"], True), (["qty"], True), [PAY], [PAY, QTY]),
    # The version of now gave `qty` too, and the entry of the backup leaves it out: no copy at all.
    ((["pay"], True), (["pay", "qty"], False), None, None),
], ids=["mark and field dropped", "field dropped", "no copy"])
def test_r8_a_restore_says_what_other_apps_can_read_again(
        world, monkeypatch, was, now, exported, copied) -> None:  # noqa: F811
    """BRAIN-9f (task 6885). The backup gives back what a later version dropped. The owner reads it
    before the press, the answer says the same, and the door of a copy (``CopyTerms.allows``) agrees.
    Mutations: ``_opens`` leaves out ``newly_open``, or ``newly_open`` reads the mark and not the
    history -> red."""
    monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", world.a)

    async def read(bid: str) -> Any:
        return (await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid))["restore"]["sync"]

    async def door() -> bool:
        async with tenant_session(world.a) as db:
            terms = (await packages_store.copy_terms(db, {world.pid}))[world.pid]
        return terms.allows(terms.live, "case")

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, _gives(*was, first=True)), None))
        bid = (await _export(world))["backup_id"]
        same = await read(bid)
        _ok(await _publish(world, await _draft(world, _gives(*now)), None))
        early, shut = await read(bid), await door()
        done = _ok(await _restore(world, bid, agent=False))
        return same, early, done["sync"], shut, await door()

    same, early, done, shut, opened = _run(world, go)
    nothing = {"revealed": [], "lowered": [], "chat_readers": []}
    assert same == nothing
    assert early == done == {**nothing, **({"exported": exported} if exported else {}),
                             **({"copied": copied} if copied else {}),
                             # BRAIN-9e. The mark of the backup gives no copy, and the owner reads why.
                             **({} if copied else {"copy_blocked": [["case", "qty", "older", "waits"]]})}
    assert (shut, opened) == (False, copied is not None)


def test_r8_the_audit_row_names_what_other_apps_read_again(world, monkeypatch) -> None:  # noqa: F811
    """Task 6900. The backup exports three fields, and the live version one. The owner reads what comes back
    before the press, and the answer and the audit row say it too. `pay` is sensitive now, so no line gives
    it, and one line says that it blocks the copy. A publish that changes its exports only has an audit row. Mutation:
    only ``result.changed`` in ``_sync_audited`` -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    async def go() -> Any:
        def first(d: Any) -> None:
            _case(d)
            d["exports"] = [{"object": "case", "fields": ["status", "qty", "pay"], "copy": True}]
        _ok(await _publish(world, await _draft(world, first), None))
        bid = (await _export(world))["backup_id"]

        def second(d: Any) -> None:
            d["exports"] = [{"object": "case", "fields": ["status"]}]
        _ok(await _publish(world, await _draft(world, second), None))

        def third(d: Any) -> None:
            _object(d, "case")["fields"][3]["sensitivity"] = "personal"
        _ok(await _publish(world, await _draft(world, third), None))
        early = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid)
        done = _ok(await _restore(world, bid, agent=False))
        undo = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=done["before_backup_id"])
        # The records and the tables stay, and the export of a field comes back.
        _ok(await _publish(world, await _draft(world, lambda d: d.pop("exports")), None))
        _ok(await _publish(world, await _draft(
            world, lambda d: d.update(exports=[{"object": "case", "fields": ["qty"]}])), None))
        return early["restore"], done, undo["restore"]

    early, done, undo = _run(world, go)
    assert early["sync"] == done["sync"] == {
        "revealed": [], "lowered": [], "chat_readers": [],
        "exported": [["case", "qty"]], "copy_blocked": [["case", "pay", "level", "waits"]]}
    assert not {"exported", "copied", "copy_blocked"} & undo["sync"].keys(), "the undo gives nothing"
    [(detail,)] = _admin(world, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                                "AND detail->>'op' = 'package.data_restore'", p=world.pid)
    assert detail["exported"] == ["case.qty"] and "copied" not in detail
    rows = _admin(world, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                         "AND detail->>'op' = 'package.objects_sync' AND detail ? 'exported' "
                         "ORDER BY app_version", p=world.pid)
    assert [r["exported"] for (r,) in rows] == [["case.pay", "case.qty", "case.status"], ["case.qty"]]
    assert rows[1][0]["fields"] == [], "a publish that changes its exports only has a row"


def test_r8_a_restore_says_what_text_goes_out_again(world, monkeypatch) -> None:  # noqa: F811
    """BRAIN-10g. The publish, the read before the press, the restore and both audit rows name the field whose
    text goes to the vendor. The two later publishes name nothing. Mutations, each red: ``_newly_given``
    returns early with no export, ``_opens`` leaves out ``newly_sent``, or ``data_restore`` leaves ``sent``
    out of its row."""
    for name in ("search_meaning", "search", "field_sensitivity"):
        monkeypatch.setattr(get_settings(), f"studio_{name}_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")

    def on(d: Any) -> None:
        _object(d, "invoice")["search"] = {"fields": ["title"], "semantic": True}
        d.setdefault("shell", {})["search"] = ["invoice"]

    async def go() -> Any:
        first = _ok(await _publish(world, await _draft(world, on), None))
        same = _ok(await _publish(world, await _draft(world, lambda d: d.update(purpose="Same.")), None))
        bid = (await _export(world))["backup_id"]
        off = _ok(await _publish(world, await _draft(
            world, lambda d: _object(d, "invoice").pop("search")), None))
        early = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid)
        return [x["sync"].get("sent") for x in (first, same, off, early["restore"],
                                                _ok(await _restore(world, bid, agent=False)))]

    title = [["invoice", "title"]]
    assert _run(world, go) == [title, None, None, title, title]
    rows = _admin(world, "SELECT detail->>'op', detail->'sent' FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                         "AND detail ? 'sent' ORDER BY 1", p=world.pid)
    assert [tuple(r) for r in rows] == [
        ("package.data_restore", ["invoice.title"]), ("package.objects_sync", ["invoice.title"])]


def test_r8_a_restore_says_what_two_roles_read_together(world, monkeypatch) -> None:  # noqa: F811
    """S3f. `total` adds two personal fields, and `hr` and `boss` read one each. The backup reveals
    `total` to `hr`, who still needs both. So no role reads it alone, and a member with both roles does.
    A restore also refuses when a newer version went live after the read. Mutation: no
    ``more_roles`` -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    def table(total: bool) -> Any:
        def change(d: Any) -> None:
            d["objects"] = [o for o in d["objects"] if o["name"] != "wage"]
            d["objects"].append({
                "name": "wage", "fields": [
                    {"key": "a", "type": "number", "sensitivity": "personal"},
                    {"key": "b", "type": "number", "sensitivity": "personal"}, {"key": "total", "type": "number"}],
                "rules": [{"name": "sum", "kind": "formula", "target": "total", "rounding": "half_up",
                           "expr": {"fn": "add", "args": [{"ref": "a"}, {"ref": "b"}]}}],
                "access": [{"role": "hr", "read": "all", "reveal": ["a", *(["total"] if total else [])]},
                           {"role": "boss", "read": "all", "reveal": ["b"]}]})
            d["roles"] = sorted({*d.get("roles", []), "hr", "boss"})
        return change

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, table(True)), None))
        bid = (await _export(world))["backup_id"]
        live = _ok(await _publish(world, await _draft(world, table(False)), None))["version"]["version"]
        early = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid)
        mark = _state(world)
        old = await _call(world.a, OWEN, _route, package_id=world.pid, backup_id=bid,
                          request=_Body({"key": "restore-old", "live_version": live - 1}))
        bad = await _call(world.a, OWEN, _route, package_id=world.pid, backup_id=bid,
                          request=_Body({"key": "restore-bad", "live_version": True}))
        assert _state(world) == mark
        done = _ok(await _call(world.a, OWEN, _route, package_id=world.pid, backup_id=bid,
                               request=_Body({"key": "restore-new", "live_version": live})))
        return live, early["restore"], old, bad, done

    live, early, old, bad, done = _run(world, go)
    assert early["live_version"] == live
    assert early["sync"] == done["sync"] == {"revealed": [], "lowered": [], "chat_readers": []}
    assert early["more_roles"] == done["more_roles"] == [["wage", "total"]]
    _no(old, "app_changed")
    assert bad.status_code == 422
    [(detail,)] = _admin(world, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                                "AND detail->>'op' = 'package.data_restore'", p=world.pid)
    assert detail["more_roles"] == ["wage.total"]


def test_r8_the_read_of_a_table_that_went_equals_the_restore(world, monkeypatch) -> None:  # noqa: F811
    """S3f. The table went after the backup and came back with no level, then the backup of the
    old version comes back. The version names the level of the store, so ``declared_levels`` never
    says less than the store. Mutation: ``_name_levels`` answers *entries* -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    async def levels() -> Any:
        async with tenant_session(world.a) as db:
            live = await packages_store.live_version(db, world.pid)
            return (await packages_store.declared_levels(db, OWEN, world.pid, live))["case"]["pay"]

    async def go() -> Any:
        empty = (await _export(world))["backup_id"]

        def first(d: Any) -> None:
            _case(d)
            _hr(d, True, "personal")
        _ok(await _publish(world, await _draft(world, first), None))
        _ok(await _publish(world, await _draft(world, lambda d: _hr(d, True, None)), None))
        await _record(world.a, OWEN, world.pid, "case", {"status": "a", "qty": 1, "pay": 5})
        bid = (await _export(world))["backup_id"]
        # No migration removes a table with a sensitive field, but a restore can.
        _ok(await _restore(world, empty, key="empty-001", agent=False))

        def again(d: Any) -> None:
            _case(d)
            _object(d, "case")["fields"][3]["sensitivity"] = "normal"
        _ok(await _publish(world, await _draft(world, again), None))
        assert await levels() == "normal"
        early = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid)
        done = _ok(await _restore(world, bid, agent=False))
        return early["restore"], done, await levels()

    early, done, level = _run(world, go)
    assert level == "personal"
    assert [tuple(r) for r in _admin(
        world, "SELECT f.spec->>'sensitivity' FROM studio_object_fields f JOIN studio_objects o "
               "ON o.id = f.object_id WHERE o.name = 'case' AND f.key = 'pay'")] == [("personal",)]
    assert early["sync"] == done["sync"] == {"revealed": [["case", "hr", "pay"]], "lowered": [], "chat_readers": []}
    assert early["closed_objects"] == done["closed_objects"] == ["case"]


def test_a_computed_level_above_the_store_is_not_named() -> None:
    """S3f. `total` reads `pay`, whose level rose. The sync raises `total` from its rule, and a lower
    level in the manifest would be refused. The terms of the old version hold no new level."""
    import types

    def field(key: str, level: str | None) -> Any:
        return objects_store.FieldSpec(key=key, type="number", sensitivity=level)

    rule = {"name": "sum", "kind": "formula", "target": "total",
            "expr": {"fn": "add", "args": [{"ref": "pay"}, {"ref": "pay"}]}}
    row = types.SimpleNamespace(
        id="1", name="case", fields=(field("pay", "restricted"), field("total", "personal"), field("tip", "personal")),
        constraints=objects_store.stored_rules([rule]), append_only=False,
        access=(objects_store.Grant(role="hr"),))
    keys = [{"key": k, "type": "number"} for k in ("pay", "total", "tip")]
    old = {"roles": ["hr"], "objects": [{"name": "case", "fields": keys, "rules": [rule],
                                         "access": [{"role": "hr", "read": "all"}]}]}
    got = objects_store.fit_to_rows(old, [], [row], [row], ())
    assert [f.get("sensitivity") for f in got.manifest["objects"][0]["fields"]] == ["restricted", None, "personal"]
    assert got.agreed["objects"] == old["objects"]
    assert all("sensitivity" not in f for f in got.objects[0]["fields"]), "the sync keeps the stored level"
