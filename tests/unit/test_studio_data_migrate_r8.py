"""STU-MCP S3b-2 (``ai_studio.md`` §6.9, task 6508): the publish that migrates (R8).

Code: ``gateway/studio/data_publish.py``, the writer of a migration at the end of
``objects_store.py``, and the publish route. The world and the callers come from
``test_studio_data_backup_r8.py`` and ``test_studio_data_import_r8.py``. Each case runs
as the app role, so FORCE RLS binds it.

**The rule under test.** A refusal leaves each row of the app as it was, and a
migration drops no record and no file that the backup does not hold.

Without the database every test here SKIPS, and the run reads green. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.studio import data_backups, data_publish, objects_store
from sqlalchemy import text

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
    _problem,
    _total,
    world,
)
from tests.unit.test_studio_file_upload_r8 import (
    ANA,
    OWEN,
    ZED,
    _admin,
    _key,
    _record,
    _run,
    _stage,
)
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401

pytestmark = _DB_GATE


@pytest.fixture(autouse=True)
def connection(monkeypatch) -> dict[str, bool]:
    """The connection of the test agent has no row. `test_mcp_edge_authority.py` owns
    the read, and this file owns that the job asks."""
    live = {"live": True, "asked": False}

    async def read(org: str, cid: str) -> Any:
        live["asked"] = True
        return object() if live["live"] else None
    monkeypatch.setattr(packages, "read_live_connection", read)
    return live


#: Each live table of an app, and the versions and the installs.
_ALL = {
    "objects": "SELECT to_jsonb(o) FROM studio_objects o WHERE o.package_id = P ORDER BY o.id",
    "fields": "SELECT to_jsonb(t) FROM studio_object_fields t JOIN studio_objects o "
              "ON o.id = t.object_id WHERE o.package_id = P ORDER BY t.object_id, t.key",
    "counters": "SELECT to_jsonb(t) FROM studio_object_counters t JOIN studio_objects o "
                "ON o.id = t.object_id WHERE o.package_id = P ORDER BY 1",
    "records": "SELECT to_jsonb(t) FROM studio_records t JOIN studio_objects o "
               "ON o.id = t.object_id WHERE o.package_id = P ORDER BY t.id",
    "hot": "SELECT to_jsonb(t) FROM studio_record_hot t JOIN studio_objects o "
           "ON o.id = t.object_id WHERE o.package_id = P ORDER BY t.record_id, t.field_key",
    "history": "SELECT to_jsonb(t) FROM studio_record_changes t JOIN studio_objects o "
               "ON o.id = t.object_id WHERE o.package_id = P ORDER BY t.id",
    "files": "SELECT to_jsonb(t) FROM studio_record_files t WHERE t.package_id = P ORDER BY t.id",
    "app": "SELECT live_version FROM apps WHERE id = P",
    "installs": "SELECT to_jsonb(i) FROM package_install i WHERE i.app_id = P ORDER BY i.id",
    "usage": "SELECT records, bytes FROM studio_org_usage ORDER BY 1, 2",
}


def _state(w: Any) -> dict[str, list[Any]]:
    return {k: [tuple(r) for r in _admin(w, q.replace("= P", "= CAST(:p AS uuid)"), p=w.pid)]
            for k, q in _ALL.items() if k != "usage"} | {
        "usage": [tuple(r) for r in _admin(w, _ALL["usage"])]}


def _data(w: Any, name: str = "invoice") -> dict[str, Any]:
    return {str(r[0]): r[1] for r in _admin(
        w, "SELECT r.id, r.data FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
           "WHERE o.package_id = CAST(:p AS uuid) AND o.name = :n", p=w.pid, n=name)}


async def _publish(w: Any, sha: str, bid: str | None, *, member: str = OWEN, org: str | None = None,
                   wait: bool = True, **kw: Any) -> Any:
    """The publish as an agent, called again while the job runs."""
    body = {"tree_sha": sha, **({} if bid is None else {"backup_id": bid}), **kw}
    for _ in range(40):
        got = await _call(org or w.a, member, packages.publish, package_id=w.pid,
                          request=_Body(body), agent=True)
        if not (wait and isinstance(got, dict) and got.get("state") == "running"):
            return got
        await asyncio.sleep(0.25)
    raise AssertionError("the job never ended")


def _ok(got: Any) -> dict[str, Any]:
    assert not isinstance(got, HTTPException), got.detail
    return got


def _no(got: Any, code: str, status: int = 409) -> dict[str, Any]:
    assert isinstance(got, HTTPException), got
    assert (got.status_code, got.detail.get("code")) == (status, code), got.detail
    return got.detail


def test_r8_a_changed_shape_with_its_records_goes_live_in_one_step(world) -> None:  # noqa: F811
    was = _state(world)

    async def go() -> Any:
        key, _ = await _files(world)
        old = _state(world)
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, _total)
        up = _data(world)[world.r1]["pdf"]
        a = _ok(await _import(world, bid, sha, [
            {"id": world.r1, "data": {"name": "One", "amount": 2, "pdf": up}},
            {"id": world.r2, "data": None}, {"data": {"name": "Three", "amount": 5}}]))
        return key, old, bid, sha, up, a["ids"][2], _ok(await _publish(world, sha, bid, notes="v2"))

    key, old, bid, sha, up, new, got = _run(world, go)
    assert (got["state"], got["version"]["version"], got["created"]) == ("done", 2, True)
    assert got["migrated"]["invoice"] == {"kept": 0, "changed": 1, "added": 1, "removed": 1}
    assert _data(world) == {world.r1: {"name": "One", "amount": 2, "double": 4, "pdf": up},
                            new: {"name": "Three", "amount": 5, "double": 10}}
    now = _state(world)
    assert now["app"] == [(2,)] and was["app"] == [(1,)]
    before = {r[0]["id"]: r[0] for r in old["records"]}
    after = {r[0]["id"]: r[0] for r in now["records"]}
    # The record keeps its id, its table, its author and its time.
    for k in ("object_id", "created_by", "created_at"):
        assert after[world.r1][k] == before[world.r1][k]
    assert after[world.r1]["updated_by"] == OWEN and after[new]["created_by"] == OWEN
    assert [r[0]["key"] for r in _admin(
        world, "SELECT to_jsonb(t) FROM studio_object_fields t WHERE object_id = "
               "CAST(:o AS uuid) ORDER BY position", o=world.inv)] == [
        "name", "pdf", "receipt", "photos", "amount", "double"]
    # The upload keeps its row, its id and its key. The file of record 2 went.
    held = [r[0] for r in now["files"] if r[0]["record_id"]]
    assert [(f["id"], f["object_key"], f["record_id"]) for f in held] == [(up["id"], key, world.r1)]
    rows = _admin(world, "SELECT record_id::text, op, via_kind, via_id, changes FROM "
                         "studio_record_changes WHERE object_id = CAST(:o AS uuid) "
                         "AND via_kind = 'agent' ORDER BY id", o=world.inv)
    assert {(r[0], r[1]) for r in rows} == {
        (world.r1, "update"), (world.r2, "delete"), (new, "create")}
    assert {(r[2], r[3]) for r in rows} == {("agent", VIA)}
    # Each older history row stays.
    assert [r for r in now["history"] if r in old["history"]] == old["history"]
    # The gauge counts what is there.
    assert _admin(world, "SELECT records, bytes FROM studio_org_usage WHERE organization_id = "
                         "CAST(:o AS uuid)", o=world.a) == _admin(
        world, "SELECT count(*), sum(octet_length(data::text)) FROM studio_records WHERE "
               "organization_id = CAST(:o AS uuid)", o=world.a)
    # The backup alone holds record 2, so its days start again at the migration.
    [(used, ends)] = _admin(world, "SELECT used_at, expires_at FROM studio_data_backups")
    assert (ends - used).days == data_backups.BACKUP_DAYS
    [audit] = _admin(world, "SELECT app_version, detail FROM app_audit WHERE "
                            "detail->>'op' = 'package.data_migrate'")
    assert audit[0] == 2 and audit[1] == {
        "op": "package.data_migrate", "backup": bid, "via": VIA, "migrated": got["migrated"]}

    # A repeat gives the same answer and writes nothing, and a normal write works.
    async def again() -> Any:
        a = await _publish(world, sha, bid)
        b = await _publish(world, "b" * 64, bid)
        c = await _import(world, bid, sha, [{"data": {"name": "4"}}], key="import-9")
        mid = _state(world)
        async with tenant_session(world.a) as db:
            rec = await objects_store.update_record(
                db, OWEN, world.inv, world.r1, {"amount": 7}, package_id=world.pid,
                viewer=Viewer(OWEN))
        return a, b, c, mid, rec.data

    a, b, c, mid, data = _run(world, again)
    assert a == json.loads(json.dumps(got)) and mid == now
    _no(b, "backup_used")
    _no(c, "backup_used")
    assert data["double"] == 14


def test_r8_a_field_that_goes_needs_no_record(world) -> None:  # noqa: F811
    async def go() -> Any:
        _, render = await _files(world)
        old = _state(world)
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "invoice")["fields"].pop(0))
        return render, old, _ok(await _publish(world, sha, bid))

    render, old, got = _run(world, go)
    assert got["migrated"]["invoice"] == {"kept": 0, "changed": 2, "added": 0, "removed": 0}
    now = _state(world)
    before = {r[0]["id"]: r[0] for r in old["records"]}
    for (row,) in now["records"]:
        was = before[row["id"]]
        assert row["data"] == {k: v for k, v in was["data"].items() if k != "title"}
        assert {k: v for k, v in row.items() if k != "data"} == {
            k: v for k, v in was.items() if k != "data"}
    # Each file stays, also the render that no field names.
    assert [r for r in now["files"] if r[0]["record_id"]] == [
        r for r in old["files"] if r[0]["record_id"]]
    assert render in {r[0]["id"] for r in now["files"]}


def test_r8_each_refusal_leaves_each_row_as_it_was(world, monkeypatch) -> None:  # noqa: F811
    """One case after another on one app. ``_state`` reads each live table."""
    def required(d: Any) -> None:
        _object(d, "invoice")["fields"][0]["required"] = True
        _object(d, "invoice")["fields"][0]["label"] = "Name"
        _object(d, "invoice")["fields"].append({"key": "must", "type": "text", "required": True})

    async def go() -> Any:
        await _files(world)
        out: dict[str, Any] = {}
        first = (await _export(world))["backup_id"]
        live = await _draft(world)
        out["live"] = _no(await _publish(world, live, first), "draft_is_live")
        async with tenant_session(world.a) as db:
            await db.execute(text("UPDATE studio_records SET updated_at = updated_at"))
        await _record(world.a, OWEN, world.pid, "claim", {"title": "late"})
        sha = await _draft(world, required)
        mark = _state(world)
        out["changed"] = _no(await _publish(world, sha, first), "data_changed")
        # A shape change with no backup is the refusal of today.
        out["plain"] = _no(await _publish(world, sha, None), "objects_out_of_sync")
        bid = (await _export(world))["backup_id"]
        out["kept"] = _no(await _publish(world, sha, bid), "records_do_not_fit")
        assert _state(world) == mark
        out["member"] = await _publish(world, sha, bid, member=ANA)
        out["org"] = await _publish(world, sha, bid, member=ZED, org=world.b)
        out["no backup"] = _no(await _publish(world, sha, world.pid), "no_backup", 404)
        out["names"] = await _publish(world, sha, bid, remove_objects="invoice")
        out["alone"] = await _publish(world, sha, None, remove_objects=["invoice"])
        monkeypatch.setattr(get_settings(), "studio_data_migrate_orgs", "")
        out["off"] = await _publish(world, sha, bid)
        monkeypatch.setattr(get_settings(), "studio_data_migrate_orgs", "*")

        def drop(d: Any) -> None:
            required(d)
            d["objects"] = [o for o in d["objects"] if o["name"] != "ticket"]
        await _record(world.a, OWEN, world.pid, "ticket", {})
        mark = _state(world)
        bid = (await _export(world))["backup_id"]
        # `_draft` changes the draft of now, so it only drops the table.
        sha = await _draft(world, lambda d: d.update(
            objects=[o for o in d["objects"] if o["name"] != "ticket"]))
        out["table"] = _no(await _publish(world, sha, bid), "tables_removed")
        assert _state(world) == mark
        return out

    out = _run(world, go)
    problems = out["kept"]["problems"]
    assert out["kept"]["problem_count"] == 2
    assert {(p["object"], p["id"], p["field"]) for p in problems} == {
        ("invoice", world.r1, "must"), ("invoice", world.r2, "must")}
    assert out["table"]["tables"] == [{"object": "ticket", "records": 1}]
    assert {k: out[k].status_code for k in ("member", "org", "names", "alone", "off")} == {
        "member": 404, "org": 404, "names": 422, "alone": 422, "off": 404}


def test_r8_a_table_goes_and_its_record_moves_with_its_file(world) -> None:  # noqa: F811
    async def go() -> Any:
        async with tenant_session(world.a) as db:
            tic = (await objects_store.get_object_by_name(db, "ticket", package_id=world.pid)).id
        up = await _stage(world.a, OWEN, world.pid, tic, "att", object_key=_key(world.a))
        a = await _record(world.a, OWEN, world.pid, "ticket", {"att": {"id": up}})
        b = await _record(world.a, OWEN, world.pid, "ticket", {})
        old = {r[0]["id"]: r[0] for r in _state(world)["records"]}
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: d.update(
            objects=[o for o in d["objects"] if o["name"] != "ticket"]))
        # Two records may not name one file.
        both = [{"id": a, "data": {"title": "T", "pdf": {"id": up}}},
                {"id": world.r1, "data": {"title": "One", "pdf": {"id": up}}}]
        _ok(await _import(world, bid, sha, both))
        mark = _state(world)
        two = _no(await _publish(world, sha, bid, remove_objects=["ticket"]), "records_do_not_fit")
        assert _state(world) == mark
        _ok(await _import(world, bid, sha, both[:1], start_over=True, key="import-2"))
        return a, b, up, old, two, _ok(await _publish(world, sha, bid, remove_objects=["ticket"]))

    a, b, up, old, two, got = _run(world, go)
    assert [p["field"] for p in two["problems"]] == ["pdf"]
    assert got["migrated"]["ticket"] == {"kept": 0, "changed": 0, "added": 0, "removed": 2}
    assert got["migrated"]["invoice"] == {"kept": 2, "changed": 0, "added": 1, "removed": 0}
    now = {r[0]["id"]: r[0] for r in _state(world)["records"]}
    assert b not in now and now[a]["data"] == {"title": "T", "pdf": {"id": up}}
    assert now[a]["created_at"] == old[a]["created_at"] and now[a]["object_id"] == world.inv
    [f] = [r[0] for r in _state(world)["files"] if r[0]["id"] == up]
    assert (f["object_id"], f["record_id"], f["field_key"]) == (world.inv, a, "pdf")
    assert _admin(world, "SELECT count(*) FROM studio_objects WHERE package_id = "
                         "CAST(:p AS uuid) AND name = 'ticket'", p=world.pid)[0][0] == 0


def test_r8_a_removed_record_that_another_names_stops_the_publish(world) -> None:  # noqa: F811
    async def go() -> Any:
        c = await _record(world.a, OWEN, world.pid, "claim", {"title": "C"})
        line = await _record(world.a, OWEN, world.pid, "claim_line", {
            "claim": {"id": c}, "what": "taxi"})
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "claim")["fields"].append(
            {"key": "total", "type": "number"}))
        _ok(await _import(world, bid, sha, [{"id": c, "data": None}], "claim"))
        mark = _state(world)
        no = _no(await _publish(world, sha, bid), "records_do_not_fit")
        assert _state(world) == mark
        # The line drops the relation, or it goes too.
        _ok(await _import(world, bid, sha, [{"id": line, "data": {"what": "taxi"}}], "claim_line",
                          key="import-2"))
        return c, line, no, _ok(await _publish(world, sha, bid))

    c, line, no, _ = _run(world, go)
    [p] = no["problems"]
    assert (p["object"], p["id"], p["field"]) == ("claim_line", line, "claim") and c in p["message"]
    assert _data(world, "claim") == {} and _data(world, "claim_line") == {line: {"what": "taxi"}}


def test_r8_the_store_fills_each_computed_value(world) -> None:  # noqa: F811
    """A number stays, a new one goes on, and a new roll-up and a new formula over it
    count the records that no import sent."""
    def first(d: Any) -> None:
        d["objects"] += [
            {"name": "ord", "fields": [
                {"key": "no", "type": "autonumber", "prefix": "ORD-"}, {"key": "x", "type": "text"}]},
            {"name": "item", "fields": [
                {"key": "ord", "type": "relation", "to": "ord", "hot": True},
                {"key": "qty", "type": "number", "hot": True}]}]

    def second(d: Any) -> None:
        o = _object(d, "ord")
        o["fields"] = [f for f in o["fields"] if f["key"] != "x"] + [
            {"key": "total", "type": "number"}, {"key": "twice", "type": "number"}]
        o["rules"] = [
            {"name": "all", "kind": "rollup", "target": "total", "source": "item", "via": "ord",
             "field": "qty", "agg": "sum"},
            {"name": "two", "kind": "formula", "target": "twice", "rounding": "half_up",
             "expr": {"fn": "add", "args": [{"ref": "total"}, {"ref": "total"}]}}]

    async def go() -> Any:
        sha = await _draft(world, first)
        _ok(await _publish(world, sha, None))
        a = await _record(world.a, OWEN, world.pid, "ord", {"x": "a"})
        b = await _record(world.a, OWEN, world.pid, "ord", {"x": "b"})
        for q in (2, 3):
            await _record(world.a, OWEN, world.pid, "item", {"ord": {"id": a}, "qty": q})
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, second)
        new = _ok(await _import(world, bid, sha, [{"data": {}}], "ord"))["ids"][0]
        _ok(await _import(world, bid, sha, [{"data": {"ord": {"id": new}, "qty": 10}}], "item"))
        _ok(await _publish(world, sha, bid))
        later = await _record(world.a, OWEN, world.pid, "ord", {})
        return a, b, new, later

    a, b, new, later = _run(world, go)
    rows = _data(world, "ord")
    assert [rows[r]["no"][-1] for r in (a, b, new, later)] == ["1", "2", "3", "4"]
    assert [(rows[r]["total"], rows[r]["twice"]) for r in (a, b, new)] == [(5, 10), (0, 0), (10, 20)]


def test_r8_a_new_record_starts_in_the_first_state(world) -> None:  # noqa: F811
    """A record with no state can never move. So a new one gets the first state, and one
    that holds a state may not lose it or take a state that the rule does not know."""
    def flow(d: Any) -> None:
        o = _object(d, "invoice")
        o["fields"].append({"key": "status", "type": "select",
                            "options": ["open", "done", "other"]})
        o["rules"] = [{"name": "flow", "kind": "state_machine", "field": "status",
                       "initial": "open", "moves": [{"from": "open", "to": "done"}]}]

    async def move(rid: str, state: str) -> None:
        async with tenant_session(world.a) as db:
            assert await objects_store.update_record(
                db, OWEN, world.inv, rid, {"status": state}, package_id=world.pid,
                viewer=Viewer(OWEN)) is not None

    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, flow)
        ids = _ok(await _import(world, bid, sha, [
            {"data": {"title": "New"}}, {"id": world.r1, "data": {"title": "Old"}}]))["ids"]
        bad = await _import(world, bid, sha, [{"data": {"title": "X", "status": "other"}}],
                            key="import-2")
        _ok(await _publish(world, sha, bid))
        first = _data(world)
        await move(ids[0], "done")
        bid = (await _export(world))["backup_id"]
        blank = await _import(world, bid, await _draft(world), [
            {"id": ids[0], "data": {"title": "New"}}])
        return ids, first, bad, blank

    ids, first, bad, blank = _run(world, go)
    assert [first[i]["status"] for i in ids] == ["open", "open"]
    assert _data(world)[ids[0]]["status"] == "done"
    assert _problem(bad) == (0, "status", "Field `status` takes one of the states that rule "
                                          "`flow` declares.")
    assert _problem(blank)[2] == ("Field `status` holds the state of the record, so it cannot "
                                  "be empty.")


def test_r8_a_first_state_never_fills_a_pinned_key(world) -> None:  # noqa: F811
    """A rule sums a sensitive amount for each state. A filled state would move the record
    to another sum, and the answer of the rule would tell of a hidden value."""
    def first(d: Any) -> None:
        d["objects"].append({"name": "case", "fields": [
            {"key": "title", "type": "text"},
            {"key": "status", "type": "select", "options": ["open", "done"], "hot": True},
            {"key": "pay", "type": "number", "hot": True}],
            "rules": [{"name": "floor", "kind": "group_sum_min", "field": "pay",
                       "group_by": ["status"], "min": 0}]})

    def flow(d: Any) -> None:
        _object(d, "case")["rules"].append(
            {"name": "flow", "kind": "state_machine", "field": "status", "initial": "open",
             "moves": [{"from": "open", "to": "done"}]})

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, first), None))
        ids = [await _record(world.a, OWEN, world.pid, "case", {"pay": 5, **more})
               for more in ({"status": "open"}, {})]
        _ok(await _publish(world, await _draft(world, flow), None))
        _level(world, "pay", "personal", "case")
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "case")["fields"].append(
            {"key": "note", "type": "text"}))
        _ok(await _import(world, bid, sha, [{"id": ids[1], "data": {"title": "y"}}], "case"))
        _ok(await _publish(world, sha, bid))
        return ids[1]

    old = _run(world, go)
    assert _data(world, "case")[old] == {"title": "y", "pay": 5}


def test_r8_a_rule_refuses_and_names_the_record(world) -> None:  # noqa: F811
    def unique(d: Any) -> None:
        o = _object(d, "invoice")
        o["fields"][0]["hot"] = True
        o["fields"].append({"key": "n", "type": "number"})
        o["rules"] = [{"name": "one_title", "kind": "unique", "fields": ["title"]}]

    async def go() -> Any:
        await _record(world.a, OWEN, world.pid, "invoice", {"title": "One"})
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, unique)
        mark = _state(world)
        # `One` is there twice already, and the rule is new.
        no = _no(await _publish(world, sha, bid), "records_do_not_fit")
        assert _state(world) == mark
        _ok(await _import(world, bid, sha, [{"id": world.r1, "data": {"title": "Solo"}}]))
        return no, _ok(await _publish(world, sha, bid))

    no, got = _run(world, go)
    assert no["problems"][0]["message"] == "Rule `one_title` refuses this record."
    assert got["migrated"]["invoice"]["changed"] == 1


def test_r8_a_record_that_goes_is_checked_against_the_sum_of_its_group(world) -> None:  # noqa: F811
    """The stock of item A is +10 and -8. Neither a removal nor a move of the +10 may
    leave a stock below the floor, and the rule did not change."""
    def first(d: Any) -> None:
        d["objects"] += [
            {"name": "stock", "fields": [
                {"key": "item", "type": "text", "hot": True},
                {"key": "qty", "type": "number", "hot": True}],
             "rules": [{"name": "floor", "kind": "group_sum_min", "group_by": ["item"],
                        "field": "qty", "min": 0}]},
            {"name": "old", "fields": [{"key": "item", "type": "text"},
                                       {"key": "qty", "type": "number"}]}]

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, first), None))
        plus = await _record(world.a, OWEN, world.pid, "stock", {"item": "A", "qty": 10})
        await _record(world.a, OWEN, world.pid, "stock", {"item": "A", "qty": -8})
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "stock")["fields"].append(
            {"key": "x", "type": "text"}))
        mark, out = _state(world), []
        for i, (name, data) in enumerate((("stock", None), ("old", {"item": "A", "qty": 10}))):
            _ok(await _import(world, bid, sha, [{"id": plus, "data": data}], name,
                              start_over=True, key=f"import-{i}"))
            out.append(_no(await _publish(world, sha, bid), "records_do_not_fit"))
            assert _state(world) == mark
        # A change that lowers no group passes.
        _ok(await _import(world, bid, sha, [{"id": plus, "data": {
            "item": "A", "qty": 10, "x": "y"}}], "stock", start_over=True, key="import-9"))
        return plus, out, _ok(await _publish(world, sha, bid))

    plus, out, _ = _run(world, go)
    for no in out:
        [p] = no["problems"]
        assert (p["object"], p["id"], p["message"]) == (
            "stock", plus, "Rule `floor` refuses this record.")


def test_r8_no_staged_record_takes_the_file_of_a_record_that_stays(world) -> None:  # noqa: F811
    """Record 1 holds the upload, and record 2 the render. A staged record names the
    file of the other one, which the agent did not send. Each order is refused."""
    async def go() -> Any:
        await _files(world)
        async with tenant_session(world.a) as db:
            log = (await objects_store.get_object_by_name(db, "log", package_id=world.pid)).id
        ledger = await _stage(world.a, OWEN, world.pid, log, "att", object_key=_key(world.a))
        await _record(world.a, OWEN, world.pid, "log", {"att": {"id": ledger}})
        held = {r[0]["record_id"]: r[0]["id"] for r in _state(world)["files"]}
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "invoice")["fields"].append(
            {"key": "n", "type": "number"}))
        mark, out = _state(world), []
        for i, (rid, fid) in enumerate((
                (world.r1, held[world.r2]), (world.r2, held[world.r1]), (world.r1, ledger))):
            _ok(await _import(world, bid, sha, [{"id": rid, "data": {"photos": [{"id": fid}]}}],
                              start_over=True, key=f"import-{i}"))
            out.append((rid, _no(await _publish(world, sha, bid), "records_do_not_fit")))
            assert _state(world) == mark
        return out

    for rid, no in _run(world, go):
        [p] = no["problems"]
        assert (p["id"], p["field"]) == (rid, "photos"), p


def test_r8_a_sensitive_value_is_never_lost_or_shown(world) -> None:  # noqa: F811
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        add = await _draft(world, lambda d: _object(d, "invoice")["fields"].append(
            {"key": "n", "type": "number"}))
        # The import names `title`, and it removes record 2, before `title` turns sensitive.
        _ok(await _import(world, bid, add, [{"id": world.r1, "data": {"title": "x", "n": 1}},
                                            {"id": world.r2, "data": None}]))
        await asyncio.to_thread(_level, world, "title", "restricted")
        mark = _state(world)
        named = _no(await _publish(world, add, bid), "records_do_not_fit")
        _ok(await _import(world, bid, add, [{"id": world.r1, "data": {"n": 1}}], start_over=True,
                          key="import-2"))
        answers = []
        # A right guess, a wrong guess and a removed field get one kind of answer.
        for field in ({"key": "title", "type": "select", "options": ["One", "Two"]},
                      {"key": "title", "type": "select", "options": ["a", "b"]}, None):
            sha = await _draft(world, lambda d, f=field: _object(d, "invoice").update(
                fields=[*([f] if f else []), *[x for x in _object(d, "invoice")["fields"]
                                               if x["key"] != "title"]]))
            answers.append(_no(await _publish(world, sha, bid), "records_do_not_fit"))
            assert _state(world) == mark
        sha = await _draft(world, lambda d: _object(d, "invoice")["fields"].insert(
            0, {"key": "title", "type": "text"}))
        return named, answers, _ok(await _publish(world, sha, bid))

    named, answers, got = _run(world, go)
    assert {(p["id"], p["field"]) for p in named["problems"]} == {
        (world.r1, "title"), (world.r2, None)}
    assert answers[0] == answers[1] == answers[2]
    [p] = answers[0]["problems"]
    assert (p["object"], p["id"], p["field"]) == ("invoice", None, "title")
    assert got["migrated"]["invoice"] == {"kept": 1, "changed": 1, "added": 0, "removed": 0}
    # The value stays, and the field keeps its level.
    assert _data(world) == {world.r1: {"title": "One", "n": 1}, world.r2: {"title": "Two"}}
    assert _admin(world, "SELECT spec->>'sensitivity' FROM studio_object_fields WHERE key = "
                         "'title' AND object_id = CAST(:o AS uuid)", o=world.inv) == [("restricted",)]
    assert "One" not in json.dumps([named, answers, got])


def test_r8_a_key_beside_a_hidden_one_keeps_its_value(world) -> None:  # noqa: F811
    """A formula reads `hours` and `pay`. `pay` turns sensitive after the import, so
    the staged `hours` could test it. A child of a roll-up follows the same rule."""
    def first(d: Any) -> None:
        d["objects"].append({"name": "job", "fields": [
            {"key": "pay", "type": "number"}, {"key": "hours", "type": "number"},
            {"key": "sum", "type": "number"}, {"key": "x", "type": "text"},
            {"key": "base", "type": "number"}, {"key": "extra", "type": "number"},
            {"key": "all", "type": "number"}], "rules": [
            {"name": "e", "kind": "formula", "target": "extra", "rounding": "half_up",
             "expr": {"fn": "add", "args": [{"ref": "base"}, {"ref": "base"}]}},
            {"name": "a", "kind": "formula", "target": "all", "rounding": "half_up",
             "expr": {"fn": "add", "args": [{"ref": "pay"}, {"ref": "extra"}]}},
            {"name": "s", "kind": "formula", "target": "sum", "rounding": "half_up",
             "expr": {"fn": "add", "args": [{"ref": "pay"}, {"ref": "hours"}]}}]})

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, first), None))
        rid = await _record(world.a, OWEN, world.pid, "job", {"pay": 7, "hours": 2, "x": "a", "base": 4})
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "job")["fields"].append(
            {"key": "y", "type": "text"}))
        _ok(await _import(world, bid, sha, [
            {"id": rid, "data": {"pay": 7, "hours": 3, "y": "b"}}], "job"))
        await asyncio.to_thread(_level, world, "pay", "personal", "job")
        for key in ("sum", "all"):
            await asyncio.to_thread(_level, world, key, "personal", "job")
        mark = _state(world)
        no = _no(await _publish(world, sha, bid), "records_do_not_fit")
        assert _state(world) == mark
        out = []
        for i, data in enumerate(({"hours": 3}, {"y": "b"})):
            out.append(await _import(world, bid, sha, [{"id": rid, "data": data}], "job",
                                     start_over=True, key=f"import-{i + 2}"))
        return rid, no, out, _ok(await _publish(world, sha, bid))

    rid, no, (refused, kept), _ = _run(world, go)
    assert [p["field"] for p in no["problems"]] == ["pay"]
    assert refused.detail["problems"][0]["field"] == "hours"
    _ok(kept)
    assert _data(world, "job") == {rid: {
        "pay": 7, "hours": 2, "sum": 9, "y": "b", "base": 4, "extra": 8, "all": 15}}


def test_r8_an_append_only_table_keeps_its_rows(world) -> None:  # noqa: F811
    async def go() -> Any:
        rid = await _record(world.a, OWEN, world.pid, "log", {"note": "n"})
        bid = (await _export(world))["backup_id"]
        keep = await _draft(world, lambda d: _object(d, "invoice")["fields"].pop(0))
        old = _state(world)
        _ok(await _publish(world, keep, bid))
        now = _state(world)
        bid = (await _export(world))["backup_id"]
        change = await _draft(world, lambda d: _object(d, "log")["fields"].pop(0))
        no = _no(await _publish(world, change, bid), "objects_out_of_sync")
        assert _state(world) == now
        # No record goes into the ledger, moved or new, and none into a table of a module.
        keep = await _draft(world, lambda d: (_object(d, "log")["fields"].insert(
            0, {"key": "note", "type": "text"}), _object(d, "invoice")["fields"].pop()))
        for i, rec in enumerate(({"id": world.r1, "data": {"note": "m"}}, {"data": {"note": "n"}})):
            _ok(await _import(world, bid, keep, [rec], "log", start_over=True, key=f"import-{i}"))
            [p] = _no(await _publish(world, keep, bid), "records_do_not_fit")["problems"]
            assert p["object"] == "log" and "append-only" in p["message"]
            assert _state(world) == now
        return rid, old, now, no

    rid, old, now, no = _run(world, go)
    row = [r for r in old["records"] if r[0]["id"] == rid]
    assert row == [r for r in now["records"] if r[0]["id"] == rid]
    assert no["problems"][0]["object"] == "log"


def test_r8_two_calls_run_one_job_and_a_stopped_one_starts_again(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "invoice")["fields"].pop(0))
        real, runs = data_publish.prepare, []

        async def slow(*a: Any, **kw: Any) -> Any:
            runs.append(1)
            await asyncio.sleep(0.5)
            return await real(*a, **kw)
        monkeypatch.setattr(data_publish, "prepare", slow)
        monkeypatch.setattr(packages, "MOVE_WAIT_SECONDS", 0.05)
        both = await asyncio.gather(_publish(world, sha, bid, wait=False),
                                    _publish(world, sha, bid, wait=False))
        other = await _publish(world, "b" * 64, bid, wait=False)
        done = _ok(await _publish(world, sha, bid))
        # A process that stopped leaves `running`. Another call waits, and then it takes over.
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "invoice")["fields"].pop())
        async with tenant_session(world.a) as db:
            assert await data_publish.claim(db, bid, sha)
        held = await _publish(world, sha, bid, wait=False)
        async with tenant_session(world.a) as db:
            await db.execute(text("UPDATE studio_data_backups SET migrate_seen_at = "
                                  "now() - interval '1 hour'"))
        return runs, both, other, done, held, _ok(await _publish(world, sha, bid))

    runs, both, other, done, held, last = _run(world, go)
    assert [b["state"] for b in both] == ["running", "running"] and len(runs) == 2
    assert isinstance(other, HTTPException)
    assert (done["version"]["version"], held["state"], last["version"]["version"]) == (
        2, "running", 3)


def test_r8_a_repeat_answers_at_once_while_the_job_holds_the_app(world, monkeypatch) -> None:  # noqa: F811
    """The edge stops a call after 10 s, so no repeat may wait for the lock of the job."""
    async def go() -> Any:
        monkeypatch.setattr(packages, "MOVE_WAIT_SECONDS", 0.05)
        real, inside, free = data_publish.finish, asyncio.Event(), asyncio.Event()

        async def held(*a: Any, **kw: Any) -> Any:
            inside.set()
            await free.wait()
            return await real(*a, **kw)
        monkeypatch.setattr(data_publish, "finish", held)
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "invoice")["fields"].pop(0))
        assert (await _publish(world, sha, bid, wait=False))["state"] == "running"
        await asyncio.wait_for(inside.wait(), 10)
        try:
            again = await asyncio.wait_for(_publish(world, sha, bid, wait=False), 3)
            other = await asyncio.wait_for(_publish(world, "b" * 64, bid, wait=False), 3)
        finally:
            free.set()
        assert again == {"state": "running", "backup_id": bid}
        _no(other, "migration_runs")
        return _ok(await _publish(world, sha, bid))

    assert _run(world, go)["state"] == "done"


def test_r8_a_field_that_goes_checks_no_old_data(world) -> None:  # noqa: F811
    """Two old records hold one `mail`, and the `unique` rule came after them. A draft
    that only drops `fax` sends no record, so no old rule reads them."""
    def first(d: Any) -> None:
        d["objects"].append({"name": "contact", "fields": [
            {"key": "mail", "type": "text", "hot": True}, {"key": "fax", "type": "text"}]})

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, first), None))
        for _ in range(2):
            await _record(world.a, OWEN, world.pid, "contact", {"mail": "a@b.test", "fax": "1"})
        rule = {"name": "one_mail", "kind": "unique", "fields": ["mail"]}
        _ok(await _publish(world, await _draft(
            world, lambda d: _object(d, "contact").update(rules=[rule])), None))
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "contact")["fields"].pop())
        return _ok(await _publish(world, sha, bid))

    assert _run(world, go)["state"] == "done"
    assert [r[0] for r in _admin(world, "SELECT data FROM studio_records r JOIN studio_objects o "
                                 "ON o.id = r.object_id WHERE o.name = 'contact'")] == [
        {"mail": "a@b.test"}] * 2


def test_r8_a_job_that_lost_its_row_changes_nothing(world) -> None:  # noqa: F811
    """The first job stopped its beats for 180 seconds, and a second call took the row."""
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        async with tenant_session(world.a) as db:
            first = await data_publish.claim(db, bid, "t1")
            assert first and await data_publish.claim(db, bid, "t2") is None
        async with tenant_session(world.a) as db:
            await db.execute(text("UPDATE studio_data_backups SET "
                                  "migrate_seen_at = now() - interval '181 seconds'"))
        async with tenant_session(world.a) as db:
            second = await data_publish.claim(db, bid, "t2")
            assert second and second != first
        with pytest.raises(data_backups.Lost):
            async with data_publish.turn(world.a, bid, first):
                pass
        async with tenant_session(world.a) as db:
            await data_publish.fail(db, bid, first, {"status": 409})
            with pytest.raises(data_publish.Refused):
                await data_publish.use(db, bid, first, {})
            assert await data_publish.state(db, bid) == ("running", "t2", None, False)
        async with data_publish.turn(world.a, bid, second):
            pass

    _run(world, go)


def test_r8_a_process_runs_one_migration_at_a_time(world, monkeypatch) -> None:  # noqa: F811
    """The job in the queue says that it is alive, and it runs when the place is free."""
    async def go() -> Any:
        monkeypatch.setattr(data_backups, "BEAT_SECONDS", 0.05)
        monkeypatch.setattr(packages, "MOVE_WAIT_SECONDS", 0.3)
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "invoice")["fields"].pop(0))

        def seen() -> Any:
            return _admin(world, "SELECT migrate_seen_at FROM studio_data_backups")[0][0]
        gate = data_publish.gate()
        async with gate:
            first = await _publish(world, sha, bid, wait=False)
            at = seen()
            await asyncio.sleep(0.3)
            assert seen() > at
        return first, _ok(await _publish(world, sha, bid))

    first, last = _run(world, go)
    assert (first["state"], last["state"]) == ("running", "done")


def test_r8_a_revoke_stops_a_job_that_waits(world, monkeypatch, connection) -> None:  # noqa: F811
    async def go() -> Any:
        monkeypatch.setattr(packages, "MOVE_WAIT_SECONDS", 0.3)
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "invoice")["fields"].pop(0))
        mark = _state(world)
        async with data_publish.gate():
            assert (await _publish(world, sha, bid, wait=False))["state"] == "running"
            assert not connection["asked"]
            connection["live"] = False
        no = await _publish(world, sha, bid)
        assert (no.status_code, _state(world)) == (404, mark)

    _run(world, go)


def test_r8_an_install_of_the_org_and_a_late_fault_write_nothing(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "invoice")["fields"].pop(0))
        mark = _state(world)

        async def broken(*a: Any, **kw: Any) -> Any:
            raise RuntimeError("a fault after the records went back")
        with monkeypatch.context() as m:
            m.setattr(data_publish, "use", broken)
            fault = _no(await _publish(world, sha, bid), "store_busy", 503)
        assert _state(world) == mark
        with monkeypatch.context() as m:
            m.setattr(data_publish, "MAX_MIGRATE_BYTES", 5)
            large = _no(await _publish(world, sha, bid), "too_large")
        assert _state(world) == mark

        async def behind(*a: Any, **kw: Any) -> Any:
            return [("org", 1)], 0
        with monkeypatch.context() as m:
            m.setattr(packages.host_store, "reach_of_publish", behind)
            org = _no(await _publish(world, sha, bid), "installs_behind")
        assert _state(world) == mark
        return fault, large, org, _ok(await _publish(world, sha, bid))

    fault, large, org, _ = _run(world, go)
    assert "fault after" not in json.dumps(fault)
    assert large["needed_bytes"] > large["limit_bytes"] == 5 and "org" in org["message"]


def test_r8_the_migration_file_is_additive(world) -> None:  # noqa: F811
    rows = _admin(world, "SELECT column_name, is_nullable FROM information_schema.columns WHERE "
                         "table_name = 'studio_data_backups' AND column_name LIKE 'migrate_%'")
    assert {tuple(r) for r in rows} == {(f"migrate_{c}", "YES") for c in (
        "tree", "job", "state", "seen_at", "result")}
