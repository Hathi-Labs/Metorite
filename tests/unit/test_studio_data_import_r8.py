"""STU-MCP S3b-1 (``ai_studio.md`` §6.9, task 6508): the import that stages records (R8).

Code: ``gateway/studio/data_migrate.py`` and ``routes/studio/backups.py``. The world
and the callers come from ``test_studio_data_backup_r8.py``. Each case runs as the app
role, so FORCE RLS binds it.

Without the database every test here SKIPS, and the run reads green. A skip is not a pass.
"""
from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from fastapi import HTTPException
from gateway.routes.studio import backups as routes
from gateway.studio import data_backups, data_migrate, packages_store
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import _exec_file
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_data_backup_r8 import (
    VIA,
    _call,
    _export,
    _files,
)
from tests.unit.test_studio_data_backup_r8 import world as _backup_world  # noqa: F401
from tests.unit.test_studio_file_upload_r8 import (
    ANA,
    OWEN,
    ZED,
    _admin,
    _record,
    _run,
)
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def world(_backup_world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_data_migrate_orgs", "*")
    return _backup_world


class _Body:
    """A request whose body is *doc*, or raw bytes."""

    def __init__(self, doc: Any) -> None:
        self._raw = doc if isinstance(doc, bytes) else json.dumps(doc).encode()
        self.headers = {"content-length": str(len(self._raw))}

    async def stream(self):
        yield self._raw


async def _draft(w: Any, change: Any = None) -> str:
    """Save a draft with *change* on the manifest, and answer its ``tree_sha``."""
    async with tenant_session(w.a) as db:
        tree = await packages_store.get_draft_tree(db, OWEN, w.pid)
        if change is None:
            return tree.tree_sha
        package = await packages_store.get_package(db, OWEN, w.pid)
        doc = copy.deepcopy(package.manifest)
        change(doc)
        await db.execute(text("UPDATE apps SET manifest = CAST(:m AS jsonb) "
                              "WHERE id = CAST(:p AS uuid)"), {"m": json.dumps(doc), "p": w.pid})
        return (await packages_store.get_draft_tree(db, OWEN, w.pid)).tree_sha


def _object(doc: dict[str, Any], name: str) -> dict[str, Any]:
    return next(o for o in doc["objects"] if o["name"] == name)


def _total(doc: dict[str, Any]) -> None:
    """``title`` turns into ``name``, and ``amount`` and a formula come."""
    fields = _object(doc, "invoice")["fields"]
    fields[0]["key"] = "name"
    fields[0]["required"] = True
    fields += [{"key": "amount", "type": "number"}, {"key": "double", "type": "number"}]
    _object(doc, "invoice")["rules"] = [
        {"name": "sum", "kind": "formula", "target": "double", "rounding": "half_up",
         "expr": {"fn": "add", "args": [{"ref": "amount"}, {"ref": "amount"}]}}]


async def _import(w: Any, bid: str, sha: str, records: Any, name: str = "invoice",
                  member: str = OWEN, org: str | None = None, **kw: Any) -> Any:
    body = {"tree_sha": sha, "object": name, "records": records, "key": "import-1", **kw}
    token = kw.pop("agent", True)
    body.pop("agent", None)
    return await _call(org or w.a, member, _route, package_id=w.pid, backup_id=bid,
                       request=_Body(body), agent=token)


async def _route(user: Any, **kw: Any) -> Any:
    return await routes.import_records(user=routes.migrate_user(user), **kw)


def _staged(w: Any, bid: str) -> dict[str, tuple[Any, ...]]:
    return {str(r[0]): tuple(r[1:]) for r in _admin(
        w, "SELECT record_id, object_name, is_new, data FROM studio_migration_rows "
           "WHERE backup_id = CAST(:b AS uuid)", b=bid)}


def _live(w: Any) -> list[Any]:
    return [tuple(map(str, r)) for r in _admin(
        w, "SELECT id, object_id, data, updated_at FROM studio_records WHERE object_id IN "
           "(SELECT id FROM studio_objects WHERE package_id = CAST(:p AS uuid)) ORDER BY id",
        p=w.pid)]


def _problem(got: Any) -> tuple[Any, ...]:
    assert isinstance(got, HTTPException), got
    assert (got.status_code, got.detail["code"]) == (422, "records_do_not_fit"), got.detail
    [p] = got.detail["problems"]
    return p["index"], p["field"], p["message"]


def _level(w: Any, key: str, level: str, table: str = "invoice") -> None:
    assert _admin(w, "UPDATE studio_object_fields SET spec = jsonb_set(spec, '{sensitivity}', "
                     "to_jsonb(CAST(:v AS text))) WHERE key = :k AND object_id = (SELECT id FROM "
                     "studio_objects WHERE package_id = CAST(:p AS uuid) AND name = :t) "
                     "RETURNING 1", v=level, k=key, p=w.pid, t=table)


def test_r8_an_import_stages_and_changes_no_live_record(world) -> None:
    before = _live(world)

    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, _total)
        records = [{"id": world.r1, "data": {"name": "One", "amount": 2}},
                   {"id": world.r2, "data": None}, {"data": {"name": "Three"}}]
        first = await _import(world, bid, sha, records)
        return bid, sha, records, first, await _import(world, bid, sha, records)

    bid, sha, _, first, again = _run(world, go)
    assert not isinstance(first, HTTPException), first.detail
    # A repeat of the call stages the same three, and no second new record.
    assert first == again and (first["staged"], first["total"]) == (3, 3)
    new = first["ids"][2]
    assert first["ids"][:2] == [world.r1, world.r2]
    assert _staged(world, bid) == {
        world.r1: ("invoice", False, {"name": "One", "amount": 2}),
        world.r2: ("invoice", False, None), new: ("invoice", True, {"name": "Three"})}
    assert {tuple(r) for r in _admin(
        world, "SELECT created_by, via FROM studio_migration_rows")} == {(OWEN, VIA)}
    assert _live(world) == before

    # A new record takes a change by its id, and a null unstages it.
    async def more() -> Any:
        a = await _import(world, bid, sha, [{"id": new, "data": {"name": "3"}}], key="import-2")
        mid = _staged(world, bid)[new]
        b = await _import(world, bid, sha, [{"id": new, "data": None}], key="import-3")
        c = await _import(world, bid, sha, [{"data": {"name": "4"}}], key="import-4", start_over=True)
        return a, mid, b, c

    a, mid, b, c = _run(world, more)
    assert (a["ids"], a["total"], mid) == ([new], 3, ("invoice", True, {"name": "3"}))
    assert (b["ids"], b["total"]) == ([new], 2)
    assert (c["total"], list(_staged(world, bid))) == (1, c["ids"])


@pytest.mark.parametrize(("record", "field", "part"), [
    ({"id": "R1", "data": {"amount": 1}}, "name", "is required"),
    ({"id": "R1", "data": {"title": "x"}}, "title", "is not a field"),
    ({"id": "R1", "data": {"name": "SECRET-9", "amount": "SECRET-9"}}, "amount", "amount"),
    ({"id": "R1", "data": {"name": "a", "double": 9}}, "double", "The store fills"),
    ({"id": "R1", "data": {"name": "a", "pdf": {"id": str(uuid.uuid4())}}}, "pdf", "does not hold"),
    ({"id": str(uuid.uuid4()), "data": {"name": "a"}}, None, data_migrate.NOT_IN_BACKUP),
    ({"id": "RZ", "data": {"name": "a"}}, None, data_migrate.NOT_IN_BACKUP),
    ({"data": None}, None, data_migrate.NEW_IS_NULL),
    ({"id": 5, "data": {}}, None, data_migrate.NOT_A_RECORD),
    ({"id": "R1"}, None, data_migrate.NOT_A_RECORD),
    ({"id": "R2", "data": {"name": "b"}}, None, data_migrate.TWICE)])
def test_r8_one_bad_record_stages_nothing_of_the_call(world, record, field, part) -> None:
    ids = {"R1": world.r1, "R2": world.r2, "RZ": world.rz}
    record = {**record, **({"id": ids.get(record["id"], record["id"])} if "id" in record else {})}

    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, _total)
        return bid, await _import(world, bid, sha, [
            {"id": world.r2, "data": {"name": "Two"}}, record], start_over=True)

    bid, got = _run(world, go)
    index, key, message = _problem(got)
    assert (index, key) == (1, field) and part in message
    assert "SECRET" not in json.dumps(got.detail)
    assert _staged(world, bid) == {}


def test_r8_a_file_of_the_backup_moves_with_its_id(world) -> None:
    async def go() -> Any:
        _key, render = await _files(world)
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, _total)
        return bid, render, await _import(world, bid, sha, [
            {"id": world.r1, "data": {"name": "One", "photos": [{"id": render}]}}])

    bid, render, got = _run(world, go)
    assert not isinstance(got, HTTPException), got.detail
    assert _staged(world, bid)[world.r1][2]["photos"] == [{"id": render}]


async def _one(w: Any, change: Any, record: Any, name: str = "invoice") -> Any:
    bid = (await _export(w))["backup_id"]
    return bid, await _import(w, bid, await _draft(w, change), [record], name)


def test_r8_a_sensitive_value_stays_and_no_import_reaches_it(world) -> None:
    """``title`` is sensitive, and record 1 holds a value in it."""
    _level(world, "title", "personal")
    r1 = world.r1
    # Another field changes, and the staged row does not hold the value.
    bid, got = _run(world, lambda: _one(world, None, {"id": r1, "data": {}}))
    assert not isinstance(got, HTTPException), got.detail
    assert _staged(world, bid)[r1] == ("invoice", False, {})
    for record, name, change, key, part in (
            ({"id": r1, "data": {"title": "x"}}, "invoice", None, "title", "no import can set it"),
            ({"data": {"title": "x"}}, "invoice", None, "title", "no import can set it"),
            ({"id": r1, "data": None}, "invoice", None, None, "cannot remove"),
            ({"id": r1, "data": {"title": "x"}}, "claim", None, None, "cannot remove"),
            ({"id": r1, "data": {"name": "x"}}, "invoice", _total, "title", "cannot change or")):
        bid, got = _run(world, lambda r=record, n=name, c=change: _one(world, c, r, n))
        _, found, message = _problem(got)
        assert found == key and part in message, message
        assert _staged(world, bid) == {}


def _select(*options: str) -> Any:
    def change(d: Any) -> None:
        _object(d, "invoice")["fields"][0] = {
            "key": "title", "type": "select", "options": list(options)}
    return change


def test_r8_no_answer_tells_what_a_hidden_value_is(world) -> None:
    """The agent writes the draft, so a check of a hidden value against the draft
    answers a guess. Each pair is a right guess and a wrong one of the value of
    record 1, ``One``. The two answers must be equal."""
    _level(world, "title", "restricted")
    # Record 3 holds no title at all.
    r3 = _run(world, lambda: _record(world.a, OWEN, world.pid, "invoice", {}))

    base: list[Any] = []

    def seen(change: Any, record: Any) -> Any:
        def fresh(d: Any) -> None:
            # Each case starts from the published objects.
            base[:] = base or copy.deepcopy(d["objects"])
            d["objects"] = copy.deepcopy(base)
            if change is not None:
                change(d)
        bid, got = _run(world, lambda: _one(world, fresh, record))
        if isinstance(got, HTTPException):
            return got.status_code, got.detail, _staged(world, bid)
        return got["staged"], got["total"], _staged(world, bid)

    def required(d: Any) -> None:
        _object(d, "invoice")["fields"][0]["required"] = True
    guess = {"id": world.r1, "data": {}}
    right, wrong = seen(_select("gamma", "One"), guess), seen(_select("alpha", "beta"), guess)
    assert right == wrong and right[0] == 422 and "sensitive" in json.dumps(right[1])
    for change, data in ((required, {}), (_total, {"name": "x"}), (None, None)):
        a, b = (json.dumps(seen(change, {"id": r, "data": data})).replace(r, "R")
                for r in (world.r1, r3))
        assert a == b and a.startswith("[422")
    # A new label shows no value, so it passes.
    ok = seen(lambda d: _object(d, "invoice")["fields"][0].update(label="Name"), guess)
    assert ok[0] == 1


def test_r8_a_moved_record_sets_no_sensitive_field_of_its_new_table(world) -> None:
    """``claim.title`` is sensitive, and ``invoice.title`` is not."""
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        return bid, await _import(world, bid, await _draft(world), [
            {"id": world.r1, "data": {"title": "x"}}], "claim")

    _level(world, "title", "restricted", "claim")
    bid, got = _run(world, go)
    _, key, message = _problem(got)
    assert key == "title" and "no import can set it" in message
    assert _staged(world, bid) == {}


def test_r8_a_blank_text_of_a_new_record_is_no_value(world) -> None:
    """Task 6674: a create drops the empty phone of a form, and the import does too."""
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: _object(d, "invoice")["fields"].append(
            {"key": "phone", "type": "phone"}))
        got = await _import(world, bid, sha, [{"data": {"title": "New", "phone": ""}}])
        assert not isinstance(got, HTTPException), got.detail
        return _admin(world, "SELECT data FROM studio_migration_rows")

    assert _run(world, go)[0][0] == {"title": "New"}


def test_r8_one_key_on_two_tables_replaces_nothing(world) -> None:
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world)
        new = [{"data": {"title": "x"}}]
        a = await _import(world, bid, sha, new)
        b = await _import(world, bid, sha, new, "claim")
        # A new record of this key gets an id that the call names already.
        c = await _import(world, bid, sha, [*new, {"id": a["ids"][0], "data": {"title": "y"}}])
        return bid, a, b, c

    bid, a, b, c = _run(world, go)
    assert a["ids"] != b["ids"] and b["total"] == 2
    assert _problem(c)[2] == data_migrate.TWICE
    assert {v[0] for v in _staged(world, bid).values()} == {"invoice", "claim"}


def test_r8_the_limit_counts_each_backup_of_the_org(world, monkeypatch) -> None:
    async def go() -> Any:
        one = (await _export(world))["backup_id"]
        two = (await _export(world))["backup_id"]
        sha = await _draft(world)
        new = [{"data": {"title": "x"}}]
        out = [await _import(world, bid, sha, new) for bid in (one, two)]
        monkeypatch.setattr(data_migrate, "MAX_RECORDS_PER_ORG", 2)
        return two, [*out, await _import(world, two, sha, new, key="import-2")]

    two, (a, b, full) = _run(world, go)
    assert (a["total"], b["total"]) == (1, 1)
    assert (full.status_code, full.detail["code"]) == (409, "staged_full")
    assert len(_staged(world, two)) == 1
    sizes = _admin(world, "SELECT size_bytes, octet_length(data::text) FROM studio_migration_rows")
    assert sizes and all(r[0] == r[1] for r in sizes)


def test_r8_a_record_moves_to_another_table_and_a_null_names_its_own(world) -> None:
    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world)
        return (bid, await _import(world, bid, sha, [{"id": world.r1, "data": None}], "claim"),
                await _import(world, bid, sha, [{"id": world.r1, "data": {"title": "M"}}], "claim"))

    bid, null, moved = _run(world, go)
    assert _problem(null)[2] == data_migrate.OTHER_TABLE
    assert moved["ids"] == [world.r1]
    assert _staged(world, bid) == {world.r1: ("claim", False, {"title": "M"})}


def test_r8_who_and_when(world, monkeypatch) -> None:
    good = [{"id": world.r1, "data": {"title": "x"}}]

    async def go() -> Any:
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world)
        out = {
            "member": await _import(world, bid, sha, good, member=ANA),
            "other org": await _import(world, bid, sha, good, member=ZED, org=world.b),
            "old draft": await _import(world, bid, "0" * 64, good),
            "no backup": await _import(world, str(uuid.uuid4()), sha, good),
            "no table": await _import(world, bid, sha, good, "nothing"),
            "no records": await _import(world, bid, sha, []),
            "too many": await _import(world, bid, sha, good * 501),
            "no key": await _import(world, bid, sha, good, key=""),
            "bad key": await _import(world, bid, sha, good, key="\ud800" * 9),
            "too large": await _import(world, bid, sha, [
                {"data": {"title": "x" * routes.MAX_IMPORT_BYTES}}])}
        _admin(world, "UPDATE studio_data_backups SET used_at = now() WHERE id = "
                      "CAST(:b AS uuid) RETURNING 1", b=bid)
        out["used"] = await _import(world, bid, sha, good)
        monkeypatch.setattr(get_settings(), "studio_data_migrate_orgs", world.b)
        out["off"] = await _import(world, bid, sha, good, agent=False)
        return bid, out

    bid, out = _run(world, go)
    assert {k: v.status_code for k, v in out.items()} == {
        "member": 404, "other org": 404, "old draft": 409, "no backup": 404, "no table": 404,
        "no records": 422, "too many": 422, "no key": 422, "bad key": 422, "too large": 413, "used": 409,
        "off": 404}
    assert out["old draft"].detail["code"] == "draft_changed"
    assert out["used"].detail["code"] == "backup_used"
    assert _staged(world, bid) == {}


def test_r8_the_table_is_of_its_org_and_ends_with_the_backup(world) -> None:
    async def go() -> str:
        bid = (await _export(world))["backup_id"]
        await _import(world, bid, await _draft(world), [{"data": {"title": "x"}}])
        return bid

    bid = _run(world, go)
    count = "SELECT count(*) FROM studio_migration_rows"

    async def other() -> None:
        async with tenant_session(world.b) as db:
            assert (await db.execute(text(count))).scalar_one() == 0
            with pytest.raises(DBAPIError):
                await db.execute(text(
                    "INSERT INTO studio_migration_rows (organization_id, backup_id, record_id, "
                    "object_name, is_new, data, created_by) VALUES (CAST(:o AS uuid), "
                    "CAST(:b AS uuid), gen_random_uuid(), 'x', true, '{}', 'x')"),
                    {"o": world.a, "b": bid})

    _run(world, other)
    with world.p.admin_engine.begin() as c:
        _exec_file(c, _ROOT / "infra/postgres/818_studio_migration_rows.sql")
    assert _admin(world, count)[0][0] == 1
    _admin(world, "UPDATE studio_data_backups SET expires_at = now() WHERE id = "
                  "CAST(:b AS uuid) RETURNING 1", b=bid)
    assert _run(world, lambda: data_backups.drop_expired(world.a)) == 1
    assert _admin(world, count)[0][0] == 0


def test_the_import_route_asks_the_migration_flag() -> None:
    """R7. The cases above call ``migrate_user`` themselves, so this one reads the route."""
    [route] = [r for r in routes.router.routes if r.path.endswith("/backups/{backup_id}/import")]
    assert routes.migrate_user in [d.call for d in route.dependant.dependencies]
