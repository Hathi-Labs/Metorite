"""STU-MCP S3a-1 (``ai_studio.md`` §6.9, task 6507): the backup of the data of a Studio app (R8).

Code: ``gateway/studio/data_backups.py`` over the copy statements of
``objects_store.py`` and ``files_store.py``, ``routes/studio/backups.py`` and
``studio/backups_loop.py``. The world comes from
``test_studio_file_upload_r8.py``: Owen owns two apps in org A, and Zed owns
one in org B. Each case runs as the app role, so FORCE RLS binds it.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance.** The list "What S3a-1 proves" of §6.9. The tool of the edge is
in ``test_mcp_edge_studio_export.py``.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.roles import AgentScope
from acb_common import get_settings, object_store
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from gateway.routes.studio import backups as routes
from gateway.studio import backups_loop, data_backups, files_store, objects_store, packages_store
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import _exec_file
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_file_upload_r8 import (
    ANA,
    OWEN,
    ZED,
    _admin,
    _key,
    _record,
    _render,
    _route,
    _run,
    _stage,
    _user,
)
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
VIA = "mcp:claude.ai:claude-code"
_TABLES = ("studio_data_backups", "studio_backup_rows", "studio_backup_files")


@pytest.fixture
def world(_upload_world, monkeypatch):  # noqa: F811
    for name in ("studio_folder_orgs", "studio_mcp_publish_orgs", "studio_data_handover_orgs"):
        monkeypatch.setattr(get_settings(), name, "*")
    return _upload_world


async def _call(org: str, member: str, fn: Any, **kw: Any) -> Any:
    """A route as *member*, or its HTTPException."""
    agent = kw.pop("agent", False)
    connection = agent if isinstance(agent, str) else "c1"
    user = _user(org, member)
    if agent:
        user = dataclasses.replace(user, agent=AgentScope(
            connection_id=connection, scopes=("studio:write", "studio:release"), actor_via=VIA))
    token = bind_tenant(org)
    try:
        return await fn(user=routes.handover_user(user), **kw)
    except HTTPException as exc:
        return exc
    finally:
        release_tenant(token)


async def _export(w: Any, pid: str | None = None, **kw: Any) -> dict[str, Any]:
    got = await _call(w.a, OWEN, routes.start_backup, package_id=pid or w.pid, **kw)
    assert not isinstance(got, HTTPException), got.detail
    return got


async def _records(w: Any, bid: str, name: str, **kw: Any) -> Any:
    kw = {"cursor": None, "limit": 500, **kw}
    return await _call(w.a, OWEN, routes.list_backup_records, package_id=w.pid, backup_id=bid,
                       object=name, **kw)


async def _update(w: Any, rid: str, data: dict[str, Any]) -> None:
    async with tenant_session(w.a) as db:
        assert await objects_store.update_record(
            db, OWEN, w.inv, rid, data, package_id=w.pid, viewer=Viewer(OWEN)) is not None


async def _files(w: Any) -> tuple[str, str]:
    """An upload that record 1 holds, and a render of record 2: the key and the id."""
    key = _key(w.a)
    up = await _stage(w.a, OWEN, w.pid, w.inv, object_key=key)
    await _update(w, w.r1, {"pdf": {"id": up}})
    return key, await _render(w.a, OWEN, w.pid, w.inv, w.r2, "receipt")


def _count(w: Any, table: str, bid: str) -> int:
    col = "id" if table == "studio_data_backups" else "backup_id"
    return _admin(w, f"SELECT count(*) FROM {table} WHERE {col} = CAST(:b AS uuid)", b=bid)[0][0]


#: The live rows of each kind, in the form of the backup.
_LIVE = {
    "object": "SELECT o.id::text, to_jsonb(o) FROM studio_objects o WHERE package_id = :p",
    "field": "SELECT t.key, to_jsonb(t) FROM studio_object_fields t",
    "counter": "SELECT t.field_key || '|' || t.period, to_jsonb(t) FROM studio_object_counters t",
    "record": "SELECT t.id::text, to_jsonb(t) FROM studio_records t",
    "history": "SELECT t.id::text, to_jsonb(t) FROM studio_record_changes t",
}


def test_r8_the_backup_equals_the_data(world) -> None:
    async def go() -> Any:
        key, render = await _files(world)
        # A staged upload has no record, so it does not go in.
        await _stage(world.a, OWEN, world.pid, world.inv)
        return key, render, await _export(world, agent=True)

    key, render, got = _run(world, go)
    bid = got["backup_id"]
    assert (got["state"], got["created"], got["app_version"]) == ("ready", True, 1)
    for kind, sql in _LIVE.items():
        if kind != "object":
            sql += " JOIN studio_objects o ON o.id = t.object_id WHERE o.package_id = :p"
        live = {(r[0], r[1].get("object_id", r[1]["id"] if kind == "object" else "")): {
            k: v for k, v in r[1].items() if k != "organization_id"}
            for r in _admin(world, sql.replace(":p", "CAST(:p AS uuid)"), p=world.pid)}
        kept = {(r[0], r[1] if kind != "object" else r[0]): r[2] for r in _admin(
            world, "SELECT row_key, object_id::text, body FROM studio_backup_rows "
                   "WHERE backup_id = CAST(:b AS uuid) AND kind = :k", b=bid, k=kind)}
        if kind == "object":
            live = {(k[0], k[0]): v for k, v in live.items()}
        assert kept == live, kind
        assert got["counts"][kind] == len(live)
        assert kind == "counter" or live, kind
    cols = files_store._FILE_COPY_COLUMNS
    live_files = _admin(world, f"SELECT {cols} FROM studio_record_files WHERE package_id = "
                               "CAST(:p AS uuid) AND record_id IS NOT NULL ORDER BY id", p=world.pid)
    kept_files = _admin(world, f"SELECT {cols} FROM studio_backup_files WHERE backup_id = "
                               "CAST(:b AS uuid) ORDER BY id", b=bid)
    assert [tuple(map(str, r)) for r in kept_files] == [tuple(map(str, r)) for r in live_files]
    assert len(kept_files) == got["counts"]["file"] == 2
    homes = {str(r.id): (r.object_key, r.content is None) for r in kept_files}
    assert homes.pop(render) == (None, False) and list(homes.values()) == [(key, True)]
    inv = next(o for o in got["objects"] if o["name"] == "invoice")
    assert (inv["records"], inv["files"]) == (2, 2)
    assert {"key": "pdf", "type": "file"} in inv["fields"]
    audit = _admin(world, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) AND "
                          "detail->>'op' = 'package.data_backup'", p=world.pid)
    assert [r[0] for r in audit] == [
        {"op": "package.data_backup", "backup": bid, "via": VIA, "counts": got["counts"]}]


def test_r8_the_first_read_of_each_connection_writes_one_audit_row(world) -> None:
    async def go() -> str:
        bid = (await _export(world))["backup_id"]
        for agent in (True, False, True, "c2", "c2"):
            assert (await _records(world, bid, "invoice", agent=agent, cursor="0"))["records"]
        return bid

    bid = _run(world, go)
    rows = _admin(world, "SELECT detail, user_email, app_version FROM app_audit WHERE "
                         "app_id = CAST(:p AS uuid) AND detail->>'op' = 'package.data_read' "
                         "ORDER BY id", p=world.pid)
    base = {"op": "package.data_read", "backup": bid}
    assert sorted((tuple(r) for r in rows), key=lambda r: r[0].get("connection", "")) == [
        (base, OWEN, 1), ({**base, "via": VIA, "connection": "c1"}, OWEN, 1),
        ({**base, "via": VIA, "connection": "c2"}, OWEN, 1)]


def test_r8_a_backup_gives_a_file_that_the_app_lost(world, monkeypatch) -> None:
    """S3a-2. The list pages in id order. The bytes come from the backup, for
    an upload and for a render, also after the app lost both files."""
    async def body(got: Any) -> bytes:
        if isinstance(got, StreamingResponse):
            return b"".join([bytes(c) async for c in got.body_iterator])
        return bytes(got.body)

    async def chunks(key: str, *, organization_id: str):
        async def go():
            yield f"{organization_id} {key}".encode()
        return go()

    monkeypatch.setattr(object_store, "iter_chunks", chunks)

    async def go() -> None:
        key, render = await _files(world)
        bid = (await _export(world))["backup_id"]
        want = {str(r[0]): bytes(r[1]) if r[1] is not None else f"{world.a} {key}".encode()
                for r in _admin(world, "SELECT id, content FROM studio_backup_files WHERE "
                                       "backup_id = CAST(:b AS uuid)", b=bid)}
        assert render in want and len(want) == 2
        _admin(world, "DELETE FROM studio_record_files WHERE package_id = CAST(:p AS uuid) "
                      "RETURNING 1", p=world.pid)
        kw = {"package_id": world.pid, "backup_id": bid}
        rows, cursor = [], None
        while True:
            page = await _call(world.a, OWEN, routes.list_backup_files, object="invoice",
                               cursor=cursor, limit=1, agent=True, **kw)
            rows += page["files"]
            if page["next_cursor"] is None:
                break
            cursor = uuid.UUID(page["next_cursor"])
        assert [r["id"] for r in rows] == sorted(want)
        assert all(set(r) == {"id", "record_id", "field", "name", "mime", "size_bytes",
                              "withheld"} and r["withheld"] is False for r in rows)
        for fid, data in want.items():
            assert await body(await _call(world.a, OWEN, routes.get_backup_file,
                                          file_id=uuid.UUID(fid), **kw)) == data
        # Another member, another org and a file of no backup get no byte.
        fid = uuid.UUID(render)
        for org, member, file_id in ((world.a, ANA, fid), (world.b, ZED, fid),
                                     (world.a, OWEN, uuid.uuid4())):
            got = await _call(org, member, routes.get_backup_file, file_id=file_id, **kw)
            assert isinstance(got, HTTPException) and got.status_code in (403, 404)
        got = await _call(world.a, OWEN, routes.list_backup_files, object="nothing",
                          cursor=None, limit=1, **kw)
        assert got.status_code == 404
        # The store lost the bytes of the upload: not the answer of an old backup.
        async def lost(key: str, *, organization_id: str):
            raise object_store.ObjectNotFound(key)

        monkeypatch.setattr(object_store, "iter_chunks", lost)
        [upload] = set(want) - {render}
        got = await _call(world.a, OWEN, routes.get_backup_file, file_id=uuid.UUID(upload), **kw)
        assert (got.status_code, got.detail["code"]) == (410, "file_lost")

    _run(world, go)


@pytest.mark.parametrize("level", ["personal", "restricted", "a level of a later release"])
def test_r8_an_export_gives_no_value_of_a_sensitive_field(world, level) -> None:
    """The rule of SHARE-2. The level of the backup binds, and one that the live
    field gets after the copy binds too. The backup itself keeps each value."""
    def put(value: str | None) -> None:
        change = ("spec - 'sensitivity'" if value is None
                  else "jsonb_set(spec, '{sensitivity}', to_jsonb(CAST(:v AS text)))")
        _admin(world, f"UPDATE studio_object_fields SET spec = {change} WHERE object_id = "
                      "CAST(:o AS uuid) AND key = :k RETURNING 1",
               o=world.inv, k=key, **({"v": value} if value is not None else {}))

    async def page(bid: str) -> Any:
        return await _records(world, bid, "invoice", agent=True)

    plain = _run(world, lambda: _export(world))["backup_id"]
    before = _run(world, lambda: page(plain))
    key = next(k for r in before["records"] for k, v in r["data"].items() if v is not None)
    assert before["withheld"] == []
    put(level)
    marked = _run(world, lambda: _export(world))["backup_id"]
    late = _run(world, lambda: page(plain))
    put(None)
    early = _run(world, lambda: page(marked))
    for got in (late, early):
        assert got["withheld"] == [key]
        assert [r["id"] for r in got["records"]] == [r["id"] for r in before["records"]]
        assert all(key not in r["data"] for r in got["records"])
    held = _admin(world, "SELECT body->'data'->:k FROM studio_backup_rows WHERE kind = 'record' "
                         "AND backup_id = CAST(:b AS uuid) AND object_id = CAST(:o AS uuid)",
                  k=key, b=marked, o=world.inv)
    assert any(r[0] is not None for r in held)


def test_r8_a_sensitive_field_of_any_table_withholds_each_pdf_of_the_app(world) -> None:
    """A PDF prints the lines and the relations of its record, so the level of
    another table binds too. The list keeps the id, and an upload still opens."""
    async def go() -> None:
        _key_of, render = await _files(world)
        bid = (await _export(world))["backup_id"]
        kw = {"package_id": world.pid, "backup_id": bid}
        for level in (None, "personal"):
            if level:
                assert _admin(world, "UPDATE studio_object_fields SET spec = jsonb_set(spec, "
                                     "'{sensitivity}', to_jsonb(CAST(:v AS text))) WHERE "
                                     "key = 'what' AND object_id = (SELECT id FROM studio_objects "
                                     "WHERE package_id = CAST(:p AS uuid) AND name = 'claim_line') "
                                     "RETURNING 1", p=world.pid, v=level)
            page = await _call(world.a, OWEN, routes.list_backup_files, object="invoice",
                               cursor=None, limit=100, agent=True, **kw)
            rows = {r["id"]: r for r in page["files"]}
            got = await _call(world.a, OWEN, routes.get_backup_file, file_id=uuid.UUID(render), **kw)
            [upload] = set(rows) - {render}
            assert rows[upload]["withheld"] is False and rows[upload]["name"]
            if level is None:
                assert rows[render]["withheld"] is False and bytes(got.body)
            else:
                assert (rows[render]["withheld"], rows[render]["name"]) == (True, None)
                assert (got.status_code, got.detail["code"]) == (422, "file_withheld")

    _run(world, go)


def test_r8_a_formula_that_the_app_dropped_still_binds_its_old_values(world) -> None:
    """The backup holds ``twice`` = ``pay`` + ``pay``. The app then drops the
    formula, and ``pay`` gets a level. The old values of ``twice`` stay in."""
    def field(key: str) -> None:
        _admin(world, "INSERT INTO studio_backup_rows (organization_id, backup_id, kind, "
                      "object_id, row_key, body) SELECT organization_id, backup_id, kind, "
                      "object_id, :k, body || jsonb_build_object('key', CAST(:k AS text), "
                      "'type', 'number', 'spec', jsonb_build_object('sensitivity', "
                      "CAST(:v AS text))) FROM studio_backup_rows WHERE backup_id = "
                      "CAST(:b AS uuid) AND kind = 'field' AND object_id = CAST(:o AS uuid) "
                      "ORDER BY row_key LIMIT 1 RETURNING 1",
               k=key, v="restricted" if key == "pay" else "normal", b=bid, o=world.inv)

    bid = _run(world, lambda: _export(world))["backup_id"]
    field("pay")
    field("twice")
    got = _run(world, lambda: _records(world, bid, "invoice"))
    assert got["withheld"] == ["pay"]
    rule = [{"name": "sum", "kind": "formula", "target": "twice", "rounding": "half_up",
             "expr": {"fn": "add", "args": [{"ref": "pay"}, {"ref": "pay"}]}}]
    _admin(world, "UPDATE studio_backup_rows SET body = jsonb_set(body, '{constraints}', "
                  "CAST(:r AS jsonb)) WHERE backup_id = CAST(:b AS uuid) AND kind = 'object' "
                  "AND object_id = CAST(:o AS uuid) RETURNING 1",
           r=json.dumps(rule), b=bid, o=world.inv)
    got = _run(world, lambda: _records(world, bid, "invoice"))
    assert got["withheld"] == ["pay", "twice"]


def test_a_system_package_declares_no_sensitive_field() -> None:
    """A PDF may print the title of a record of a system package. ``sensitive_keys``
    reads the levels of the app alone, so a level there needs a new rule first."""
    for manifest in packages_store.SYSTEM_MANIFESTS.values():
        assert "sensitivity" not in json.dumps(manifest, default=str)


def test_r8_a_delete_and_a_render_do_not_wait_for_the_copy_of_the_renders(
        world, monkeypatch) -> None:
    """Between the copy of the renders and the copy of the uploads, a member
    renders record 2 again and deletes the record. Neither waits, and the
    backup holds the old state. A lock on the renders makes both time out."""
    seen: list[str] = []
    run_sql = files_store._COPY_UPLOADS_SQL
    real = files_store.text

    async def go() -> Any:
        _, render = await _files(world)
        copy = files_store.copy_files_to_backup

        async def between(db: Any, pid: str, bid: str) -> int:
            async def during() -> None:
                async with asyncio.timeout(5):
                    seen.append(await _render(world.a, OWEN, world.pid, world.inv, world.r2,
                                              "receipt"))
                    async with tenant_session(world.a) as other:
                        await objects_store.delete_record(
                            other, OWEN, world.inv, world.r2, package_id=world.pid,
                            viewer=Viewer(OWEN))

            class Db:
                async def execute(self, stmt: Any, params: Any) -> Any:
                    if str(stmt) == str(real(run_sql)):
                        await during()
                    return await db.execute(stmt, params)

            return await copy(Db(), pid, bid)

        monkeypatch.setattr(files_store, "copy_files_to_backup", between)
        return render, await _export(world)

    render, got = _run(world, go)
    assert (got["state"], got["counts"]["file"], got["counts"]["record"]) == ("ready", 2, 2)
    assert len(seen) == 1 and seen != [render]
    kept = _admin(world, "SELECT id::text FROM studio_backup_files WHERE backup_id = "
                         "CAST(:b AS uuid) AND content IS NOT NULL", b=got["backup_id"])
    assert [r[0] for r in kept] == [render]


@pytest.mark.parametrize("state,faults,end", [
    ("40P01", 2, "ready"), ("40001", 2, "ready"), ("40P01", 3, "failed"), ("23505", 1, "failed")])
def test_r8_a_deadlock_runs_the_copy_again(world, monkeypatch, state, faults, end) -> None:
    copy, runs = files_store.copy_files_to_backup, []

    async def broken(db: Any, pid: str, bid: str) -> int:
        runs.append(bid)
        if len(runs) <= faults:
            raise DBAPIError("x", {}, type("E", (Exception,), {"sqlstate": state})())
        return await copy(db, pid, bid)

    monkeypatch.setattr(files_store, "copy_files_to_backup", broken)
    got = _run(world, lambda: _export(world))
    assert got["state"] == end and len(runs) == min(faults + 1, 1 if state == "23505" else 3)


def test_r8_a_write_during_the_copy_does_not_wait_and_is_not_in_it(world, monkeypatch) -> None:
    """The write commits after the first statement of the copy. At READ
    COMMITTED the later statements would copy the late record."""
    copy = objects_store.copy_to_backup
    late: list[str] = []

    async def slow(db: Any, pid: str, bid: str) -> dict[str, int]:
        async with asyncio.timeout(5):
            late.append(await _record(world.a, OWEN, world.pid, "invoice", {"title": "Late"}))
        return await copy(db, pid, bid)

    async def mark() -> str:
        async with tenant_session(world.a) as db:
            return await objects_store.data_mark(db, world.pid, 1)

    async def go() -> Any:
        before = await mark()
        assert await mark() == before  # a read changes nothing
        monkeypatch.setattr(objects_store, "copy_to_backup", slow)
        got = await _export(world)
        page = await _records(world, got["backup_id"], "invoice")
        return before, got, page, await mark()

    before, got, page, after = _run(world, go)
    assert got["state"] == "ready" and len(late) == 1
    assert {r["id"] for r in page["records"]} == {world.r1, world.r2}
    kept = _admin(world, "SELECT data_mark FROM studio_data_backups WHERE id = CAST(:b AS uuid)",
                  b=got["backup_id"])[0][0]
    assert kept == before != after


def test_r8_the_copy_knows_each_table_under_an_app(world) -> None:
    """A new child table of the records must go into the backup, or into the
    list of the tables that need no copy."""
    rows = _admin(world, """
        WITH RECURSIVE t AS (
            SELECT 'studio_objects'::regclass::oid AS id
            UNION SELECT c.conrelid FROM pg_constraint c JOIN t ON c.confrelid = t.id
            WHERE c.contype = 'f' AND c.confdeltype = 'c')
        SELECT id::regclass::text FROM t""")
    copied = {"studio_objects", "studio_object_fields", "studio_object_counters",
              "studio_records", "studio_record_changes", "studio_record_files"}
    # The store computes the hot rows again from the records.
    # The sweep of the search by meaning makes the vectors again (BRAIN-10a).
    computed = {"studio_record_hot", "studio_record_vectors"}
    assert {r[0] for r in rows} == copied | computed


def test_the_gateway_starts_and_stops_the_daily_loop() -> None:
    src = (_ROOT / "apps/services/gateway/gateway/main.py").read_text(encoding="utf-8")
    assert "await start_studio_backups()" in src and "await stop_studio_backups()" in src


def test_r8_an_update_and_a_delete_change_the_mark(world) -> None:
    async def go() -> list[str]:
        marks = []
        for step in range(3):
            if step == 1:
                await _update(world, world.r1, {"title": "New"})
            async with tenant_session(world.a) as db:
                if step == 2:
                    await objects_store.delete_record(db, OWEN, world.inv, world.r2,
                                                      package_id=world.pid, viewer=Viewer(OWEN))
                marks.append(await objects_store.data_mark(db, world.pid, 1))
        return marks

    assert len(set(_run(world, go))) == 3


def test_r8_only_the_owner_reads_a_backup(world, monkeypatch) -> None:
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        out = []
        for org, who, pid in ((world.a, ANA, world.pid), (world.b, ZED, world.pid),
                              (world.a, OWEN, world.pid2), (world.b, ZED, world.pid_b)):
            out.append(await _call(org, who, routes.get_backup, package_id=pid, backup_id=bid))
            out.append(await _call(org, who, routes.list_backup_records, package_id=pid,
                                   backup_id=bid, object="invoice", cursor=None, limit=5))
        out.append(await _call(world.a, ANA, routes.start_backup, package_id=world.pid))
        out.append(await _call(world.b, ZED, routes.start_backup, package_id=world.pid))
        async with tenant_session(world.b) as db:
            seen = [(await db.execute(text(f"SELECT count(*) FROM {t}"))).scalar_one()
                    for t in _TABLES]
        monkeypatch.setattr(get_settings(), "studio_data_handover_orgs", world.b)
        off = [await _call(world.a, OWEN, routes.start_backup, package_id=world.pid),
               await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid),
               await _records(world, bid, "invoice")]
        return out, seen, off

    out, seen, off = _run(world, go)
    assert all(isinstance(e, HTTPException) and e.status_code in (403, 404) for e in out), out
    assert seen == [0, 0, 0]
    assert [e.status_code for e in off] == [404, 404, 404]


def test_r8_the_pages_give_each_record_once(world, monkeypatch) -> None:
    async def walk(bid: str, **kw: Any) -> list[list[str]]:
        pages, cursor = [], None
        while True:
            got = await _records(world, bid, "invoice", cursor=cursor, **kw)
            pages.append([r["id"] for r in got["records"]])
            cursor = got["next_cursor"]
            if cursor is None:
                return pages

    async def go() -> Any:
        for n in range(5):
            await _record(world.a, OWEN, world.pid, "invoice", {"title": f"{n} " + "x" * 200})
        bid = (await _export(world))["backup_id"]
        by_count = await walk(bid, limit=3)
        monkeypatch.setattr(data_backups, "PAGE_BYTES", 10)  # each record is larger
        by_size = await walk(bid)
        missing = await _records(world, bid, "nothing")
        empty = await _records(world, bid, "ticket")
        return by_count, by_size, missing, empty

    by_count, by_size, missing, empty = _run(world, go)
    assert [len(p) for p in by_count] == [3, 3, 1]
    assert [len(p) for p in by_size] == [1] * 7
    flat = [i for p in by_count for i in p]
    assert flat == sorted(set(flat)) == [i for p in by_size for i in p]
    assert missing.status_code == 404 and missing.detail["code"] == "no_object"
    assert empty["records"] == [] and empty["next_cursor"] is None


def test_r8_the_sweep_keeps_a_key_that_only_a_backup_names(world) -> None:
    async def held(key: str) -> set[str]:
        async with tenant_session(world.a) as db:
            return await files_store.held_keys(db, [key])

    async def go() -> Any:
        key, _ = await _files(world)
        bid = (await _export(world))["backup_id"]
        _admin(world, "DELETE FROM studio_record_files WHERE object_key = :k", k=key)
        kept = await held(key)
        _admin(world, "UPDATE studio_data_backups SET expires_at = now() WHERE id = "
                      "CAST(:b AS uuid)", b=bid)
        assert await data_backups.drop_expired(world.a) == 1
        return key, kept, await held(key)

    key, kept, after = _run(world, go)
    assert kept == {key} and after == set()


@pytest.mark.parametrize("fault,why", [("raise", "fault"), ("slow", "timed_out"),
                                       ("large", "too_large")])
def test_r8_a_copy_that_fails_leaves_no_row_and_the_next_works(
        world, monkeypatch, fault: str, why: str) -> None:
    async def bad(*_: Any) -> int:
        if fault == "slow":
            await asyncio.sleep(5)
        raise RuntimeError("a fault")

    async def go() -> Any:
        with monkeypatch.context() as m:
            if fault == "large":
                m.setattr(data_backups, "BACKUP_ORG_BYTES", 1)
            else:
                m.setattr(files_store, "copy_files_to_backup", bad)
            if fault == "slow":
                m.setattr(data_backups, "BACKUP_TIMEOUT_MS", 300)
            first = await _export(world)
            page = await _records(world, first["backup_id"], "invoice")
        return first, page, await _export(world)

    first, page, second = _run(world, go)
    assert (first["state"], first["failure"]) == ("failed", why)
    assert first["objects"] == [] and first["counts"] == {}
    assert (first["limit_bytes"] == 1 and first["needed_bytes"] > 1) is (fault == "large")
    assert page.status_code == 409 and page.detail["code"] == "backup_not_ready"
    assert _count(world, "studio_backup_rows", first["backup_id"]) == 0
    assert second["state"] == "ready" and second["backup_id"] != first["backup_id"]


def test_r8_an_upload_that_goes_during_the_copy_runs_the_copy_again(world, monkeypatch) -> None:
    copy, runs = files_store.copy_files_to_backup, []

    async def racing(db: Any, pid: str, bid: str) -> int:
        runs.append(bid)
        if len(runs) == 1:
            _admin(world, "DELETE FROM studio_record_files WHERE record_id = CAST(:r AS uuid)",
                   r=world.r1)
        return await copy(db, pid, bid)

    async def go() -> Any:
        await _files(world)
        monkeypatch.setattr(files_store, "copy_files_to_backup", racing)
        return await _export(world)

    got = _run(world, go)
    assert len(runs) == 2 and got["state"] == "ready" and got["counts"]["file"] == 1


def _stopped(w: Any, bid: str) -> None:
    _admin(w, "UPDATE studio_data_backups SET seen_at = now() - make_interval(secs => :s) "
              "WHERE id = CAST(:b AS uuid)", b=bid, s=data_backups.STALE_SECONDS + 1)


@pytest.mark.parametrize("by", ["read", "loop"])
def test_r8_a_stopped_copy_reads_as_failed_with_no_new_export(world, monkeypatch, by) -> None:
    async def go() -> Any:
        monkeypatch.setattr(data_backups, "launch",
                            lambda *_: asyncio.ensure_future(asyncio.sleep(0)))
        bid = (await _export(world))["backup_id"]
        _stopped(world, bid)
        if by == "loop":
            await data_backups.drop_expired(world.a)
            return _admin(world, "SELECT state, failure FROM studio_data_backups WHERE id = "
                                 "CAST(:b AS uuid)", b=bid)[0]
        got = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid)
        return got["state"], got["failure"]

    assert tuple(_run(world, go)) == ("failed", "stopped")


def test_r8_a_job_in_the_queue_is_not_a_stopped_one(world, monkeypatch) -> None:
    monkeypatch.setattr(data_backups, "BEAT_SECONDS", 0.05)
    monkeypatch.setattr(routes, "START_WAIT_SECONDS", 0.1)

    beat, beats = data_backups.beat, []

    async def busy(org: str, bid: str) -> None:
        beats.append(bid)
        if len(beats) == 1:
            raise TimeoutError  # no free slot: a missed beat does not end the job
        await beat(org, bid)

    monkeypatch.setattr(data_backups, "beat", busy)

    async def go() -> Any:
        gate = data_backups._gate()
        for _ in range(data_backups.MAX_JOBS):
            await gate.acquire()
        first = await _export(world)
        _stopped(world, first["backup_id"])
        await asyncio.sleep(0.5)  # the job beats
        again = await _export(world)
        for _ in range(data_backups.MAX_JOBS):
            gate.release()
        await asyncio.wait(set(data_backups._JOBS), timeout=20)
        return first, again, await _call(world.a, OWEN, routes.get_backup, package_id=world.pid,
                                         backup_id=first["backup_id"])

    first, again, done = _run(world, go)
    assert (first["state"], again["backup_id"], again["created"]) == (
        "running", first["backup_id"], False)
    assert done["state"] == "ready"


def test_r8_a_new_export_replaces_the_oldest_when_the_bytes_leave_no_room(
        world, monkeypatch) -> None:
    async def go() -> Any:
        other = await _export(world, world.pid2)
        made = [await _export(world)]
        size = made[0]["bytes"]
        # Room for the other app and two backups of this one.
        monkeypatch.setattr(data_backups, "BACKUP_ORG_BYTES", other["bytes"] + 2 * size)
        made += [await _export(world) for _ in range(3)]
        monkeypatch.setattr(data_backups, "BACKUP_ORG_BYTES", other["bytes"] + size - 1)
        return other, made, await _export(world)

    other, made, last = _run(world, go)
    assert [m["state"] for m in made] == ["ready"] * 4
    # A copy that has no room even then fails, and it takes no backup away.
    assert (last["state"], last["failure"]) == ("failed", "too_large")
    left = {str(r[0]) for r in _admin(
        world, "SELECT id FROM studio_data_backups WHERE state = 'ready' AND expires_at > now() "
               "AND organization_id = CAST(:o AS uuid)", o=world.a)}
    assert left == {other["backup_id"], made[2]["backup_id"], made[3]["backup_id"]}


def test_r8_one_copy_runs_and_a_stopped_one_is_closed(world, monkeypatch) -> None:
    async def go() -> Any:
        with monkeypatch.context() as m:
            m.setattr(data_backups, "launch", lambda *_: asyncio.ensure_future(asyncio.sleep(0)))
            first = await _export(world)
            again = await _export(world)
        _stopped(world, first["backup_id"])
        third = await _export(world)
        return first, again, third, await _call(
            world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=first["backup_id"])

    first, again, third, closed = _run(world, go)
    assert (first["state"], first["created"]) == ("running", True)
    assert (again["backup_id"], again["created"]) == (first["backup_id"], False)
    assert third["state"] == "ready" and third["backup_id"] != first["backup_id"]
    assert (closed["state"], closed["failure"]) == ("failed", "stopped")


def test_r8_a_sixth_unused_backup_replaces_the_oldest(world) -> None:
    async def go() -> list[str]:
        made = [(await _export(world))["backup_id"]]
        # A migration used the first one, so it does not count and it stays.
        _admin(world, "UPDATE studio_data_backups SET used_at = now() WHERE id = "
                      "CAST(:b AS uuid)", b=made[0])
        made += [(await _export(world))["backup_id"] for _ in range(6)]
        other = await _export(world, world.pid2)
        assert other["state"] == "ready"
        return made

    made = _run(world, go)
    left = {str(r[0]) for r in _admin(
        world, "SELECT id FROM studio_data_backups WHERE package_id = CAST(:p AS uuid)", p=world.pid)}
    assert left == set(made) - {made[1]}


def test_r8_the_daily_loop_deletes_an_expired_backup(world, monkeypatch) -> None:
    monkeypatch.setattr(backups_loop, "_stopping", asyncio.Event())
    monkeypatch.setattr(data_backups, "PURGE_ROWS", 3)
    # The loop has no switch: it runs also when the hand-over is off again.

    async def go() -> Any:
        old = (await _export(world))["backup_id"]
        new = (await _export(world))["backup_id"]
        days = _admin(world, "SELECT extract(day FROM expires_at - created_at)::int FROM "
                             "studio_data_backups WHERE id = CAST(:b AS uuid)", b=new)[0][0]
        _admin(world, "UPDATE studio_data_backups SET expires_at = now() - interval '1 s' "
                      "WHERE id = CAST(:b AS uuid)", b=old)
        gone = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=old)
        monkeypatch.setattr(get_settings(), "studio_data_handover_orgs", "")
        return old, new, days, gone, await backups_loop.run_tick()

    old, new, days, gone, tick = _run(world, go)
    assert days == 30 and gone.status_code == 404
    assert (tick.backups, tick.failed) == (1, 0)
    assert [_count(world, t, old) for t in _TABLES] == [0, 0, 0]
    assert _count(world, "studio_backup_rows", new) > 0


def test_r8_a_delete_of_the_app_takes_its_backups(world, monkeypatch) -> None:
    async def go() -> Any:
        await _files(world)
        bids = [(await _export(world))["backup_id"] for _ in range(2)]
        other = (await _export(world, world.pid2))["backup_id"]
        status, preview = await _route("delete_preview", world.a, OWEN, world.pid)
        assert status == 200, preview
        steps = []
        async with tenant_session(world.a) as db:
            step = await packages_store.delete_package(
                db, OWEN, world.pid, confirm=preview["confirm"], chunk=4)
        while not step.deleted:
            steps.append(step)
            async with tenant_session(world.a) as db:
                step = await packages_store.delete_package(
                    db, OWEN, world.pid, names=step.names, chunk=4)
        return bids, other, preview, steps

    bids, other, preview, steps = _run(world, go)
    assert preview["totals"]["data_backups"] == 2
    assert len(steps) > 4 and all(s.history_left or s.removed for s in steps)
    for bid in bids:
        assert [_count(world, t, bid) for t in _TABLES] == [0, 0, 0]
    assert _count(world, "studio_backup_rows", other) > 0


def test_r8_a_delete_during_a_copy_does_not_wait(world, monkeypatch) -> None:
    """The delete holds the org lock, so it must not wait for a long copy."""
    copy, seen = files_store.copy_files_to_backup, []

    async def during(db: Any, pid: str, bid: str) -> int:
        async with asyncio.timeout(5):
            try:
                async with tenant_session(world.a) as other:
                    await data_backups.purge_chunk(other, pid)
            except objects_store.StoreBusy as exc:
                seen.append(str(exc))
        return await copy(db, pid, bid)

    monkeypatch.setattr(files_store, "copy_files_to_backup", during)
    got = _run(world, lambda: _export(world))
    assert seen == [data_backups.BACKUP_RUNS] and got["state"] == "ready"


def test_r8_the_tables_hold_only_rows_of_their_org(world, app_engine) -> None:  # noqa: F811
    """The migration runs twice, the policies are forced, and a file of a
    backup never names the key of another org."""
    path = next(p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
                if "CREATE TABLE IF NOT EXISTS studio_data_backups" in p.read_text(encoding="utf-8"))
    with world.p.admin_engine.connect() as c:
        _exec_file(c, path)
    forced = _admin(world, "SELECT count(*) FROM pg_class WHERE relname = ANY(:t) AND "
                           "relrowsecurity AND relforcerowsecurity", t=list(_TABLES))[0][0]
    assert forced == 3
    bid = _run(world, lambda: _export(world))["backup_id"]
    with pytest.raises(Exception, match="studio_backup_files_key_org"):
        _admin(world, "INSERT INTO studio_backup_files (organization_id, backup_id, id, object_id, "
                      "record_id, field_key, name, mime, size_bytes, created_by, created_at, "
                      "object_key) VALUES (CAST(:o AS uuid), CAST(:b AS uuid), CAST(:i AS uuid), "
                      "CAST(:i AS uuid), CAST(:i AS uuid), 'pdf', 'x', 'x', 1, 'x', now(), :k)",
               o=world.a, b=bid, i=str(uuid.uuid4()), k=_key(world.b))
