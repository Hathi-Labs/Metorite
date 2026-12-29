"""STU-MCP S3h (``ai_studio.md`` §6.9, task 6531): a safe change of a published field (R8).

Code: ``safe_edit``, ``edit_field``, ``_sync_edits`` and ``fit_to_rows`` of
``studio/objects_store.py``, ``_land`` of ``routes/studio/packages.py`` and
``InstalledApp.relabel``. The world and the callers come from the tests of S3b to S3d. Each
case runs as the app role, so FORCE RLS binds it.

**The rule under test.** A new label, added options, and required to optional land in place
and touch no record. Each other change needs a migration. Only the publish path asks for it.

Without the database every test here SKIPS, and the run reads green. A skip is not a pass.
"""
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.package_host import viewer
from gateway.studio import objects_store

from tests.unit import test_studio_data_backup_r8 as backup
from tests.unit import test_studio_file_upload_r8 as upload
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_data_backup_r8 import _export
from tests.unit.test_studio_data_backup_r8 import world as _backup_world  # noqa: F401
from tests.unit.test_studio_data_import_r8 import _draft, _import, _object, world  # noqa: F401
from tests.unit.test_studio_data_migrate_r8 import (  # noqa: F401
    _data,
    _no,
    _ok,
    _publish,
    _state,
    connection,
)
from tests.unit.test_studio_data_prepared_r8 import _install
from tests.unit.test_studio_data_restore_r8 import _publish_again, _restore
from tests.unit.test_studio_file_upload_r8 import ANA, OWEN, _admin, _record, _run
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401
from tests.unit.test_studio_zip_replace_r8 import _check, _edited, _tree

pytestmark = _DB_GATE

ALL_PARTS = [["case", "status", "options"], ["case", "status", "required"], ["case", "status", "label"]]


def _case(d: Any) -> None:
    d["objects"].append({"name": "case", "fields": [
        {"key": "status", "type": "select", "label": "Status", "options": ["new", "done"], "required": True},
        {"key": "tags", "type": "multiSelect", "options": ["a"]},
        {"key": "code", "type": "text", "required": True},
        {"key": "note", "type": "text"}]})


def _field(d: Any, key: str, name: str = "case") -> dict[str, Any]:
    return next(f for f in _object(d, name)["fields"] if f["key"] == key)


def _set(key: str, name: str = "case", **parts: Any) -> Any:
    """A change of one field. None takes the part away."""
    def change(d: Any) -> None:
        f = _field(d, key, name)
        for part, value in parts.items():
            if value is None:
                f.pop(part, None)
            else:
                f[part] = value
    return change


async def _go(w: Any, change: Any) -> Any:
    return await _publish(w, await _draft(w, change), None)


def _edits(got: Any) -> Any:
    return _ok(got)["sync"].get("fields_edited")


def _audits(w: Any) -> list[Any]:
    return [r[0] for r in _admin(w, "SELECT detail FROM app_audit WHERE detail ? 'fields_edited'")]


async def _stored(w: Any, name: str = "case") -> dict[str, Any]:
    async with tenant_session(w.a) as db:
        obj = await objects_store.get_object_by_name(db, name, package_id=w.pid)
        return {f.key: f for f in obj.fields}


def test_r8_the_three_safe_changes_land_in_place(world) -> None:  # noqa: F811
    async def go() -> Any:
        _ok(await _go(world, _case))
        await _record(world.a, OWEN, world.pid, "case", {"status": "new", "code": "x"})
        was = _state(world)
        got = await _go(world, _set("status", label="Stage", options=["open", "done", "new"], required=None))
        now, fields = _state(world), await _stored(world)
        # A record of now takes the new option, and no value too.
        await _record(world.a, OWEN, world.pid, "case", {"status": "open", "code": "y"})
        await _record(world.a, OWEN, world.pid, "case", {"code": "z"})
        many = await _go(world, _set("tags", options=["a", "b"]))
        gone = await _go(world, _set("tags", label=None))
        return was, got, now, fields, many, gone

    was, got, now, fields, many, gone = _run(world, go)
    assert _edits(got) == ALL_PARTS and got["version"]["version"] == 3
    assert (fields["status"].label, fields["status"].options, fields["status"].required) == (
        "Stage", ("open", "done", "new"), False)
    # No record, no history row and no counter changed.
    assert {k: now[k] for k in ("records", "history", "hot", "counters", "files", "usage")} == {
        k: was[k] for k in ("records", "history", "hot", "counters", "files", "usage")}
    assert fields["code"].required and _edits(many) == [["case", "tags", "options"]]
    assert gone["created"] is False and "sync" not in gone
    # A publish with ONLY an edit writes its audit row, with names and no value.
    assert [a["fields_edited"] for a in _audits(world)] == [
        ["case.status.options", "case.status.required", "case.status.label"], ["case.tags.options"]]


@pytest.mark.parametrize("change", [
    _set("status", options=["new"]), _set("status", options=["new", "finished"]),
    _set("note", required=True), _set("note", type="number"),
    _set("status", type="text", options=None),
    # A safe part beside one that is not safe carries nothing.
    _set("status", label="Stage", options=["new"]), _set("note", label="Text", required=True)])
def test_r8_each_other_change_is_refused(world, change) -> None:  # noqa: F811
    async def go() -> Any:
        _ok(await _go(world, _case))
        was = _state(world)
        no = await _go(world, change)
        assert _state(world) == was
        return no

    detail = _no(_run(world, go), "objects_out_of_sync")
    assert {p["kind"] for p in detail["problems"]} == {"field_changed"}


def test_r8_with_the_flag_off_a_safe_change_is_refused(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        _ok(await _go(world, _case))
        with monkeypatch.context() as m:
            # The flag of another org opens nothing here.
            m.setattr(get_settings(), "studio_data_migrate_orgs", world.b)
            no = await _go(world, _set("status", label="Stage"))
        return no, await _go(world, None)

    no, got = _run(world, go)
    assert _no(no, "objects_out_of_sync")["problems"][0]["kind"] == "field_changed"
    assert _edits(got) == [["case", "status", "label"]]


def test_r8_a_sync_that_asks_for_no_edit_refuses(world) -> None:  # noqa: F811
    """The path of a system package. The writer compares again under its locks too."""
    async def go() -> None:
        _ok(await _go(world, _case))
        doc: dict[str, Any] = {"objects": []}
        _case(doc)
        _set("status", label="Stage")(doc)
        fields = await _stored(world)
        async with tenant_session(world.a) as db:
            obj = await objects_store.get_object_by_name(db, "case", package_id=world.pid)
            found = await objects_store.data_changes(db, world.pid, doc["objects"])
            assert not found.edited and [p.kind for p in found.refused + found.shape if p.object == "case"]
            unsafe = objects_store.replace(fields["status"], options=("new",))
            with pytest.raises(objects_store.ObjectStoreError):
                await objects_store.edit_field(db, obj.id, unsafe)
        async with tenant_session(world.b) as db:
            safe = objects_store.replace(fields["status"], label="Stolen")
            assert await objects_store.edit_field(db, obj.id, safe) is False
        assert (await _stored(world))["status"].label == "Status"

    _run(world, go)


def test_r8_a_new_rule_reads_the_edited_field(world) -> None:  # noqa: F811
    """A formula on a field that turns optional, and a state move to a new option."""
    def change(d: Any) -> None:
        _set("code", required=None)(d)
        _set("status", options=["new", "done", "open"])(d)
        _object(d, "case")["rules"] = [
            {"name": "calc", "kind": "formula", "target": "code", "expr": {"ref": "note"}},
            {"name": "flow", "kind": "state_machine", "field": "status", "initial": "new",
             "moves": [{"from": "new", "to": "open"}]}]

    async def go() -> Any:
        _ok(await _go(world, _case))
        return await _go(world, change)

    assert _edits(_run(world, go)) == [["case", "status", "options"], ["case", "code", "required"]]


def test_r8_a_ledger_with_a_safe_change_restores_an_older_backup(world) -> None:  # noqa: F811
    def ledger(d: Any) -> None:
        _case(d)
        _object(d, "case")["append_only"] = True

    async def go() -> None:
        _ok(await _go(world, ledger))
        await _record(world.a, OWEN, world.pid, "case", {"status": "new", "code": "x"})
        bid = (await _export(world))["backup_id"]
        got = await _go(world, _set("status", label="Stage", options=["new", "done", "open"], required=None))
        assert _edits(got) == ALL_PARTS
        await _record(world.a, OWEN, world.pid, "case", {"status": "open", "code": "y"})
        rows = _data(world, "case")
        back = _ok(await _restore(world, bid))
        assert _data(world, "case") == rows and len(rows) == 2
        assert (await _stored(world))["status"].options == ("new", "done", "open")
        await _publish_again(world)
        _ok(await _restore(world, back["before_backup_id"], key="undo-0001"))
        assert _data(world, "case") == rows
        await _publish_again(world)

    _run(world, go)


def test_r8_an_older_install_keeps_its_label(world, monkeypatch) -> None:  # noqa: F811
    # The owner approves their own version for the org, and holds ``studio:publish``.
    monkeypatch.setattr(get_settings(), "studio_self_install_orgs", world.a)
    real = upload._user
    for module in (upload, backup):
        monkeypatch.setattr(module, "_user", lambda org, email, grants=None: real(
            org, email, upload.PUBLISHER))

    async def go() -> None:
        _ok(await _go(world, _case))
        await _install(world, "org")
        _ok(await _go(world, _set("status", label="Stage", options=["new", "done", "open"], required=None)))
        async with tenant_session(world.a) as db:
            app = await viewer.installed_app(db, viewer=ANA, app_id=world.pid)
            assert app is not None and app.version == 2
            obj = await objects_store.get_object_by_name(db, "case", package_id=world.pid)
            shown = {f.key: f for f in app.project(obj).fields}["status"]
            # The label that they agreed to, and the options and `required` of the store.
            assert (shown.label, shown.options, shown.required) == ("Status", ("new", "done", "open"), False)
            who = viewer.row_viewer(ANA, app, world.a)
            rec = await objects_store.create_record(db, ANA, obj.id, {"code": "b"},
                                                    package_id=world.pid, viewer=who)
            assert rec is not None

    _run(world, go)


def test_r8_a_migration_names_its_safe_changes(world) -> None:  # noqa: F811
    """`reshape` writes the whole field before the sync, so the list comes from before it."""
    def change(d: Any) -> None:
        _set("title", name="invoice", label="Name")(d)
        _object(d, "case")["fields"].pop()

    async def go() -> Any:
        _ok(await _go(world, _case))
        bid = (await _export(world))["backup_id"]
        return await _publish(world, await _draft(world, change), bid)

    got = _run(world, go)
    assert got["state"] == "done" and _edits(got) == [["invoice", "title", "label"]]


def test_r8_the_folder_check_names_each_edit_and_writes_nothing(world) -> None:  # noqa: F811
    async def go() -> Any:
        _ok(await _go(world, _case))
        _, folder = await _tree(world)

        def label(doc: Any) -> None:
            next(f for f in doc["fields"] if f["key"] == "status").update(label="Stage")
        was = _state(world)
        got = _ok(await _check(world, _edited(folder, label, "case")))
        assert _state(world) == was
        return got["changes"]["data"]

    data = _run(world, go)
    assert data["edited"] == [{"object": "case", "field": "status", "part": "label"}]
    assert data["shape"] == [] == data["refused"]
