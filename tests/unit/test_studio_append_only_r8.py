"""The object options ``append_only`` and ``writer`` on a real database (OPM-1a, R8).

Spec: ``project-docs/specs/operations_apps.md`` §3.2 and the §13 row OPM-1a
(task 4608). Code: ``gateway/studio/objects_store.py``,
``gateway/studio/logic/apply.py``, the door ``gateway/routes/studio/invoke.py``
and the trigger of the migration ``studio_append_only`` (562 at build). The
hermetic half is ``test_studio_append_only.py``.

The real store and handlers run on a phase-4 promoted scratch database, as
the non-privileged app role, so FORCE RLS binds and the trigger runs as the
app runs it. Run it on a PRIVATE ladder database, one R8 suite at a time,
because the ``promoted`` fixture drops ``<db>_h3rls``::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_append_only_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (the §13 row).**

a. An update and a delete of a record of an append-only object fail at the
   store and at the database, as the app role.
b. An uninstall (``DELETE /studio/packages/{id}``) still purges its records,
   and an org removal still cascades.
c. ``drop_object`` refuses an append-only object that holds records.
d. After a purge, a direct DELETE in the same transaction still fails.
e. ``sync_objects`` (and so a publish) refuses to turn the option off.
f. A create from a form or the chat (the door) on an object with a
   ``writer`` fails, and the same create from that module's apply step passes.
g. Other objects keep update and delete.
h. Company B reads no row of company A, and changes none.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from gateway.routes.studio import invoke
from gateway.studio import logic, objects_store, packages_store
from gateway.studio.objects_store import Write
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit.test_studio_draft_live_r8 import go_live
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_action_door_r8 import (
    DIRECT_KEY,
    _headers,
    _Request,
    _run,
    _user,
)
from tests.unit.test_studio_package_delete_r8 import _call, _delete_all

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@opm1a.test"
BEN = f"ben.{TAG}@opm1a.test"
_VIEWER = Viewer(ANA)
_SLUG_LIKE = f"opm1a{TAG}-%"
#: The SQLSTATE of the trigger ``studio_records_append_only``.
RESTRICT = "23001"
POSTER = "test_poster"


def _objects() -> list[dict[str, Any]]:
    item = [{"key": "item", "type": "text"}, {"key": "qty", "type": "number"}]
    return [
        {"name": "ledger", "append_only": True, "fields": item},
        {"name": "journal", "append_only": True, "fields": item},
        {"name": "entry", "writer": POSTER, "fields": item},
        {"name": "note", "fields": item},
        # A writer and a role that only reads: the scope check comes first.
        {"name": "slip", "writer": POSTER, "access": [{"role": "clerk", "read": "all"}],
         "fields": item},
    ]


def _manifest(mid: str, objects: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": "Stock", "purpose": "Track stock moves.",
        "objects": _objects() if objects is None else objects, "roles": ["clerk"],
        "actions": [{"id": "add_entry", "uses": "object:entry.create"},
                    {"id": "post", "uses": f"logic:{POSTER}"}],
    }


class PostInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item: str
    object: str = "entry"


async def _post(inp: PostInput, reader: Any) -> list[logic.ProposedWrite]:
    return [logic.ProposedWrite(object=inp.object, op="create",
                                data={"item": inp.item, "qty": 1})]


def _poster() -> logic.LogicModule:
    return logic.LogicModule(
        name=POSTER, input_model=PostInput, reads=frozenset(),
        writes=frozenset({("entry", "create"), ("ledger", "create")}), run=_post, title="Post")


async def _package(org: str, mid: str) -> tuple[str, dict[str, str]]:
    """A draft package of Ana with the four objects, synced as a publish syncs."""
    manifest = _manifest(mid)
    async with tenant_session(org) as db:
        made = await packages_store.create_package(db, ANA, manifest, author=packages_store.NO_HISTORY)
        await go_live(db, ANA, made.id)
        result = await objects_store.sync_objects(db, ANA, package_id=made.id,
                                                  objects=manifest["objects"])
        assert result is not None and set(result.options_set) == {"ledger", "journal", "entry", "slip"}
        ids = {o.name: o.id for o in await objects_store.list_objects(db, made.id)}
    return made.id, ids


async def _create(org: str, pid: str, oid: str, item: str, **kw: Any) -> str:
    async with tenant_session(org) as db:
        [rec] = await objects_store.apply_writes(
            db, ANA, package_id=pid, writes=[Write("create", oid, data={"item": item, "qty": 2})],
            viewer=_VIEWER, **kw)
    assert isinstance(rec, objects_store.Record)
    return rec.id


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """Org A: a package of Ana with ``ledger`` (append-only, two records),
    ``journal`` (append-only, empty), ``entry`` (writer ``test_poster``) and
    ``note`` (plain, one record). Org B: nothing of A. The module is
    registered, and the logic flag is on for org A."""
    p = promoted
    run = uuid.uuid4().hex[:6]
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_logic_orgs", p.org_a)
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.setitem(logic.MODULES, POSTER, _poster())
    invoke._IN_FLIGHT.clear()
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, mid=f"opm1a{TAG}-{run}")

    async def setup() -> None:
        w.pkg, w.ids = await _package(w.a, f"{w.mid}-a")
        w.led1 = await _create(w.a, w.pkg, w.ids["ledger"], "bolt")
        w.led2 = await _create(w.a, w.pkg, w.ids["ledger"], "nut")
        w.note = await _create(w.a, w.pkg, w.ids["note"], "memo")

    _run(w, setup)
    yield w
    invoke._IN_FLIGHT.clear()
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE}).all()]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE})


def _count(w: Any, oid: str) -> int:
    with w.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM studio_records WHERE object_id = CAST(:o AS uuid)"),
            {"o": oid}).scalar_one())


def _data(w: Any, rid: str) -> dict[str, Any] | None:
    with w.p.admin_engine.connect() as c:
        row = c.execute(text("SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)"),
                        {"r": rid}).first()
    return None if row is None else dict(row[0])


def _state(exc: BaseException) -> str | None:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


async def _batch(org: str, pid: str, writes: list[Write], **kw: Any) -> Any:
    async with tenant_session(org) as db:
        return await objects_store.apply_writes(db, ANA, package_id=pid, writes=writes,
                                                viewer=_VIEWER, **kw)


async def _raw(org: str, sql: str, **params: Any) -> Any:
    """One statement as the app role, with *org* bound."""
    async with tenant_session(org) as db:
        return (await db.execute(text(sql), params)).rowcount


async def _door(org: str, pid: str, action: str, payload: Any) -> tuple[int, Any]:
    """The real door, with a signed direct call of Ana: the path of a form and
    of the chat."""
    path = f"/studio/apps/{pid}/actions/{action}"
    request = _Request(payload, headers=_headers(pid, action, ANA), path=path)
    token = bind_tenant(org)
    try:
        return 200, await invoke.invoke_action(pid, action, request=request,
                                               user=_user(org, ANA))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


# ── a. The store and the database refuse an update and a delete ────────────


@pytest.mark.parametrize("op", ["update", "delete"])
def test_r8_the_store_refuses_an_update_and_a_delete_of_an_append_only_record(world, op) -> None:
    w = world
    data = {"qty": 9} if op == "update" else None
    write = Write(op, w.ids["ledger"], w.led1, data)
    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, lambda: _batch(w.a, w.pkg, [Write("create", w.ids["note"], data={"item": "x"}),
                                            write]))
    assert isinstance(caught.value.cause, objects_store.AppendOnly)
    assert caught.value.index == 1 and "`ledger`" in str(caught.value.cause)
    # The batch wrote nothing: the create before it rolled back too.
    assert _count(w, w.ids["ledger"]) == 2 and _count(w, w.ids["note"]) == 1
    assert _data(w, w.led1) == {"item": "bolt", "qty": 2}


def test_r8_the_one_write_calls_refuse_too(world) -> None:
    w = world

    async def go() -> list[type]:
        seen: list[type] = []
        for call in (
            lambda db: objects_store.update_record(db, ANA, w.ids["ledger"], w.led1, {"qty": 3},
                                                   package_id=w.pkg, viewer=_VIEWER),
            lambda db: objects_store.delete_record(db, ANA, w.ids["ledger"], w.led1,
                                                   package_id=w.pkg, viewer=_VIEWER),
        ):
            try:
                async with tenant_session(w.a) as db:
                    await call(db)
            except objects_store.AppendOnly as exc:
                seen.append(type(exc))
        return seen

    assert _run(w, go) == [objects_store.AppendOnly, objects_store.AppendOnly]
    assert _count(w, w.ids["ledger"]) == 2


@pytest.mark.parametrize("sql", [
    "UPDATE studio_records SET data = data || '{\"qty\": 7}'::jsonb WHERE id = CAST(:r AS uuid)",
    "UPDATE studio_records SET updated_by = 'x@y.test' WHERE id = CAST(:r AS uuid)",
    "DELETE FROM studio_records WHERE id = CAST(:r AS uuid)",
], ids=["update-data", "update-actor", "delete"])
def test_r8_the_database_refuses_a_direct_update_and_delete_as_the_app_role(world, sql) -> None:
    w = world
    with pytest.raises(DBAPIError) as caught:
        _run(w, lambda: _raw(w.a, sql, r=w.led1))
    assert _state(caught.value) == RESTRICT, caught.value
    assert "studio_records_append_only" in str(caught.value.orig)
    assert _count(w, w.ids["ledger"]) == 2 and _data(w, w.led1) == {"item": "bolt", "qty": 2}


def test_r8_the_purge_setting_does_not_open_an_update(world) -> None:
    """``studio.purge`` lets a DELETE through, never an UPDATE."""
    w = world

    async def go() -> None:
        async with tenant_session(w.a) as db:
            await db.execute(text("SELECT set_config('studio.purge', 'on', true)"))
            await db.execute(text("UPDATE studio_records SET data = data "
                                  "WHERE id = CAST(:r AS uuid)"), {"r": w.led1})

    with pytest.raises(DBAPIError) as caught:
        _run(w, go)
    assert _state(caught.value) == RESTRICT


# ── b. An uninstall and an org removal still take the records ─────────────


def test_r8_an_uninstall_purges_the_append_only_records(world) -> None:
    w = world
    seen = _run(w, lambda: _delete_all(w.a, ANA, w.pkg))
    assert seen[-1] == 200, seen
    assert _count(w, w.ids["ledger"]) == 0 and _count(w, w.ids["note"]) == 0
    with w.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM apps WHERE id = CAST(:p AS uuid)"),
                         {"p": w.pkg}).scalar_one() == 0


def test_r8_an_org_removal_cascades_the_append_only_records(world) -> None:
    from acb_auth.offboard import purge_tenant_organization

    w = world
    slug = f"opm1a-{uuid.uuid4().hex[:8]}"
    with w.p.admin_engine.begin() as c:
        victim = str(c.execute(text(
            "INSERT INTO organization (slug, display_name) VALUES (:s, :s) RETURNING id"),
            {"s": slug}).scalar())
    try:
        async def seed() -> str:
            pid, ids = await _package(victim, f"{w.mid}-v")
            await _create(victim, pid, ids["ledger"], "bolt")
            return ids["ledger"]

        ledger = _run(w, seed)
        assert _count(w, ledger) == 1
        receipt = _run(w, lambda: purge_tenant_organization(slug=slug))
        assert receipt["deleted"]["organization"] == 1, receipt
        assert _count(w, ledger) == 0
        with w.p.admin_engine.connect() as c:
            assert c.execute(text("SELECT count(*) FROM studio_objects "
                                  "WHERE organization_id = CAST(:o AS uuid)"),
                             {"o": victim}).scalar_one() == 0
    finally:
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM organization WHERE id = CAST(:o AS uuid)"), {"o": victim})


# ── c. drop_object ─────────────────────────────────────────────────────────


def test_r8_drop_object_refuses_an_append_only_object_that_holds_records(world) -> None:
    w = world

    async def drop(name: str) -> bool:
        async with tenant_session(w.a) as db:
            return await objects_store.drop_object(db, w.ids[name])

    with pytest.raises(objects_store.AppendOnly):
        _run(w, lambda: drop("ledger"))
    assert _count(w, w.ids["ledger"]) == 2
    # An append-only object with no record, and a plain object with one, go.
    assert _run(w, lambda: drop("journal")) is True
    assert _run(w, lambda: drop("note")) is True
    assert _count(w, w.ids["note"]) == 0


# ── d. The purge, and a DELETE after it in the same transaction ───────────


def test_r8_the_purge_takes_append_only_records_and_a_later_delete_still_fails(world) -> None:
    w = world

    async def go() -> tuple[int, str]:
        async with tenant_session(w.a) as db:
            await objects_store.lock_org(db)
            first = await objects_store.purge_records(db, w.pkg, limit=1)
            mark = str((await db.execute(text(
                "SELECT current_setting('studio.purge', true)"))).scalar_one())
            # The same transaction: a direct DELETE meets the trigger again.
            await db.execute(text("DELETE FROM studio_records WHERE object_id = CAST(:o AS uuid)"),
                             {"o": w.ids["ledger"]})
        return first, mark

    with pytest.raises(DBAPIError) as caught:
        _run(w, go)
    assert _state(caught.value) == RESTRICT
    # The session rolled back, so all three records are still there.
    assert _count(w, w.ids["ledger"]) == 2 and _count(w, w.ids["note"]) == 1

    async def purge() -> tuple[int, str]:
        async with tenant_session(w.a) as db:
            await objects_store.lock_org(db)
            gone = await objects_store.purge_records(db, w.pkg)
            mark = str((await db.execute(text(
                "SELECT current_setting('studio.purge', true)"))).scalar_one())
        return gone, mark

    gone, mark = _run(w, purge)
    assert (gone, mark) == (3, "off")
    assert _count(w, w.ids["ledger"]) == 0


# ── e. One-way ─────────────────────────────────────────────────────────────


def test_r8_sync_objects_refuses_to_turn_append_only_off(world) -> None:
    w = world
    objects = _objects()
    objects[0] = {**objects[0], "append_only": False}

    async def go() -> None:
        async with tenant_session(w.a) as db:
            await objects_store.sync_objects(db, ANA, package_id=w.pkg, objects=objects)

    with pytest.raises(objects_store.ObjectsOutOfSync) as caught:
        _run(w, go)
    assert [(p.kind, p.object) for p in caught.value.problems] == [
        (objects_store.OPTION_CHANGED, "ledger")]
    with w.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT append_only FROM studio_objects WHERE id = CAST(:o AS uuid)"),
                         {"o": w.ids["ledger"]}).scalar_one() is True


def test_r8_a_publish_turns_it_on_and_cannot_turn_it_off(world) -> None:
    """The manifest key reaches the column through the publish route, and a
    second publish that drops it is 409 ``option_changed``."""
    w = world
    mid = f"{w.mid}-pub"
    on = _manifest(mid, [{"name": "ledger", "append_only": True,
                          "fields": [{"key": "item", "type": "text"}]}])
    on["actions"] = [{"id": "find", "uses": "object:ledger.list"}]
    off = {**on, "objects": [{**on["objects"][0], "append_only": False}]}

    async def go() -> tuple[str, Any, Any, Any]:
        status, got = await _call("create_package", w.a, ANA, payload=on)
        assert status in (200, 201), got
        pid = str(got["package"]["id"])
        first = await _call("publish", w.a, ANA, pid, payload={})
        saved = await _call("save_draft", w.a, ANA, pid, payload=off)
        second = await _call("publish", w.a, ANA, pid, payload={})
        return pid, first, saved, second

    pid, first, saved, (status, got) = _run(w, go)
    assert first[0] == 200 and first[1]["sync"]["options_set"] == ["ledger"], first
    assert saved[0] == 200, saved
    assert status == 409, got
    assert [(p["kind"], p["object"]) for p in got["problems"]] == [("option_changed", "ledger")]
    with w.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT append_only FROM studio_objects "
                              "WHERE package_id = CAST(:p AS uuid)"), {"p": pid}).scalar_one()


def test_r8_a_sync_may_turn_it_on_and_then_the_records_stay(world) -> None:
    w = world
    objects = _objects()
    objects[3] = {**objects[3], "append_only": True}

    async def go() -> Any:
        async with tenant_session(w.a) as db:
            return await objects_store.sync_objects(db, ANA, package_id=w.pkg, objects=objects)

    result = _run(w, go)
    assert result.options_set == ("note",) and result.changed
    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, lambda: _batch(w.a, w.pkg, [Write("delete", w.ids["note"], w.note)]))
    assert isinstance(caught.value.cause, objects_store.AppendOnly)
    assert _count(w, w.ids["note"]) == 1


# ── f. The writer ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("module", [None, "other_module"])
def test_r8_the_store_refuses_a_write_of_another_path_to_an_object_with_a_writer(
        world, module) -> None:
    w = world
    kw = {} if module is None else {"logic_module": module}
    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, lambda: _batch(w.a, w.pkg, [Write("create", w.ids["entry"], data={"item": "x"})],
                               **kw))
    assert isinstance(caught.value.cause, objects_store.WriterOnly)
    assert f"`{POSTER}`" in str(caught.value.cause)
    assert _count(w, w.ids["entry"]) == 0


def test_r8_a_form_or_chat_create_through_the_door_is_refused(world) -> None:
    w = world
    status, got = _run(w, lambda: _door(w.a, w.pkg, "add_entry", {"data": {"item": "bolt"}}))
    assert status == 422 and got["code"] == "access_denied", got
    assert f"`{POSTER}`" in got["message"]
    assert _count(w, w.ids["entry"]) == 0


def test_r8_the_same_create_from_the_apply_step_of_the_module_passes(world) -> None:
    w = world
    status, got = _run(w, lambda: _door(w.a, w.pkg, "post", {"item": "bolt"}))
    assert status == 200, got
    assert _count(w, w.ids["entry"]) == 1
    # The module also writes an append-only object with no writer.
    status, got = _run(w, lambda: _door(w.a, w.pkg, "post", {"item": "nut", "object": "ledger"}))
    assert status == 200, got
    assert _count(w, w.ids["ledger"]) == 3


def test_r8_the_apply_step_cannot_change_an_append_only_record(world) -> None:
    """A module that names the object as its writer still meets append_only."""
    w = world
    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, lambda: _batch(w.a, w.pkg, [Write("update", w.ids["ledger"], w.led1, {"qty": 5})],
                               logic_module=POSTER))
    assert isinstance(caught.value.cause, objects_store.AppendOnly)


# ── g. Other objects keep update and delete ───────────────────────────────


def test_r8_a_plain_object_keeps_update_and_delete(world) -> None:
    w = world
    [done] = _run(w, lambda: _batch(w.a, w.pkg, [Write("update", w.ids["note"], w.note,
                                                       {"qty": 5})]))
    assert isinstance(done, objects_store.Record) and done.data["qty"] == 5
    assert _run(w, lambda: _raw(w.a, "UPDATE studio_records SET data = data "
                                "WHERE id = CAST(:r AS uuid)", r=w.note)) == 1
    assert _run(w, lambda: _batch(w.a, w.pkg, [Write("delete", w.ids["note"], w.note)])) == [True]
    assert _count(w, w.ids["note"]) == 0


# ── h. Company B ───────────────────────────────────────────────────────────


def test_r8_company_b_reads_and_changes_no_row_of_company_a(world) -> None:
    w = world

    async def go() -> tuple[Any, int, int, int, int]:
        async with tenant_session(w.b) as db:
            got = await objects_store.get_record(db, w.ids["ledger"], w.led1, package_id=w.pkg,
                                                 viewer=_VIEWER)
            seen = int((await db.execute(text(
                "SELECT count(*) FROM studio_records WHERE id = CAST(:r AS uuid)"),
                {"r": w.led1})).scalar_one())
            objs = int((await db.execute(text(
                "SELECT count(*) FROM studio_objects WHERE id = CAST(:o AS uuid)"),
                {"o": w.ids["ledger"]})).scalar_one())
            changed = (await db.execute(text(
                "UPDATE studio_records SET data = '{}'::jsonb WHERE id = CAST(:r AS uuid)"),
                {"r": w.led1})).rowcount
            gone = (await db.execute(text(
                "DELETE FROM studio_records WHERE id = CAST(:r AS uuid)"), {"r": w.led1})).rowcount
        return got, seen, objs, changed, gone

    assert _run(w, go) == (None, 0, 0, 0, 0)
    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, lambda: _batch(w.b, w.pkg, [Write("create", w.ids["ledger"], data={"item": "x"})]))
    assert isinstance(caught.value.cause, objects_store.RecordNotFound)
    assert _count(w, w.ids["ledger"]) == 2 and _data(w, w.led1) == {"item": "bolt", "qty": 2}


# ── Repair round: search_path and the order of the checks ─────────────────


def test_r8_a_temp_studio_objects_table_does_not_hide_the_real_one(world) -> None:
    """The trigger reads ``public.studio_objects`` with a pinned search_path.
    A TEMP table of the same name, made by the app role, changes nothing."""
    w = world

    async def go() -> None:
        async with tenant_session(w.a) as db:
            may = (await db.execute(text(
                "SELECT has_database_privilege(current_user, current_database(), 'TEMP')"
            ))).scalar_one()
            assert may is True, "the app role has no TEMP right, so the hole cannot open"
            await db.execute(text(
                "CREATE TEMP TABLE studio_objects (organization_id uuid, id uuid, "
                "append_only boolean) ON COMMIT DROP"))
            await db.execute(text("UPDATE studio_records SET data = data "
                                  "WHERE id = CAST(:r AS uuid)"), {"r": w.led1})

    with pytest.raises(DBAPIError) as caught:
        _run(w, go)
    assert _state(caught.value) == RESTRICT, caught.value


def test_r8_a_viewer_with_no_write_role_gets_the_plain_refusal(world) -> None:
    """The scope check comes before the writer check, so a viewer with no
    write role learns nothing of the writer module."""
    w = world

    async def go() -> None:
        async with tenant_session(w.a) as db:
            await objects_store.apply_writes(
                db, BEN, package_id=w.pkg, viewer=Viewer(BEN, frozenset({"clerk"})),
                writes=[Write("create", w.ids["slip"], data={"item": "x"})])

    with pytest.raises(objects_store.BatchError) as caught:
        _run(w, go)
    cause = caught.value.cause
    assert type(cause) is objects_store.AccessDenied, cause
    assert POSTER not in str(cause)
    assert _count(w, w.ids["slip"]) == 0


def _rollup_manifest(mid: str, **options: Any) -> dict[str, Any]:
    roll = {"name": "how_many", "kind": "rollup", "target": "entries", "source": "entry",
            "via": "account", "agg": "count"}
    return {
        "studio": 1, "id": mid, "name": "Accounts", "purpose": "Count entries.",
        "objects": [
            {"name": "account", "fields": [{"key": "entries", "type": "number"}],
             "rules": [roll], **options},
            {"name": "entry", "fields": [
                {"key": "account", "type": "relation", "to": "account", "hot": True}]}],
        "actions": [{"id": "find", "uses": "object:account.list"},
                    {"id": "post", "uses": f"logic:{POSTER}"}],
    }


@pytest.mark.parametrize("options", [{}, {"append_only": True}, {"writer": POSTER}],
                         ids=["plain", "append_only", "writer"])
def test_r8_a_publish_refuses_a_rollup_onto_an_append_only_or_written_parent(
        world, options) -> None:
    w = world
    manifest = _rollup_manifest(f"{w.mid}-roll-{uuid.uuid4().hex[:4]}", **options)

    async def go() -> tuple[int, Any]:
        status, got = await _call("create_package", w.a, ANA, payload=manifest)
        assert status in (200, 201), got
        return await _call("publish", w.a, ANA, str(got["package"]["id"]), payload={})

    status, got = _run(w, go)
    if not options:
        assert status == 200, got
        return
    assert status == 409, got
    assert [(p["kind"], p["object"], p["rule"]) for p in got["problems"]] == [
        ("rules_refused", "account", "how_many")]
