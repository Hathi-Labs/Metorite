"""STU-MCP S2b (``ai_studio.md`` §6.9, task 6521): the zip upload that replaces an app (R8).

Code: ``check_draft_tree``, ``_replace_changes`` and ``publish`` of ``routes/studio/packages.py``,
``objects_store.data_changes`` and ``packages_store.folder_changes``. The world and the callers
come from ``test_studio_data_migrate_r8.py``. Each case runs as the app role, so FORCE RLS binds it.

**The rule under test.** The check names each change of an overwrite and writes nothing. The
chain of the page, which is overwrite, backup, publish and restore, brings each record back.

Without the database every test here SKIPS, and the run reads green. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from gateway.routes.studio import backups as routes
from gateway.routes.studio import packages

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_data_backup_r8 import _call, _export
from tests.unit.test_studio_data_backup_r8 import world as _backup_world  # noqa: F401
from tests.unit.test_studio_data_import_r8 import _Body, _import, _level, world  # noqa: F401
from tests.unit.test_studio_data_migrate_r8 import _data, _no, _ok, _state
from tests.unit.test_studio_file_upload_r8 import OWEN, ZED, _admin, _run, _user
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401

pytestmark = _DB_GATE

NOTE = "export const note = 1;\n"


async def _tree(w: Any) -> tuple[str, dict[str, str]]:
    got = _ok(await _call(w.a, OWEN, packages.get_draft_tree, package_id=w.pid))
    return got["tree_sha"], {f["path"]: f["text"] for f in got["files"]}


async def _check(w: Any, files: dict[str, str], *, member: str = OWEN, org: str | None = None,
                 replace: bool = True, **kw: Any) -> Any:
    return await _call(org or w.a, member, packages.check_draft_tree, package_id=w.pid,
                       request=_Body({"files": files, **({"replace": True} if replace else {})}), **kw)


async def _put(w: Any, base: str, files: dict[str, str]) -> Any:
    return await _call(w.a, OWEN, packages.save_draft_tree, package_id=w.pid,
                       request=_Body({"base": base, "files": files, "replace": True}))


async def _hashes(w: Any) -> dict[str, str]:
    """The two hashes that the Publish box holds."""
    [(manifest, files)] = _admin(w, "SELECT manifest, draft_files_sha256 FROM apps WHERE id = "
                                    "CAST(:p AS uuid)", p=w.pid)
    return {"based_on": packages.manifest_hash(manifest),
            **({"files_based_on": files} if files else {})}


def _seen(live: int = 1, staged: int = 0, removed: int = 0) -> dict[str, dict[str, int]]:
    """What the box named to the member before the press."""
    return {"seen": {"live_version": live, "staged": staged, "staged_removed": removed}}


async def _job(w: Any, fn: Any, body: dict[str, Any], **kw: Any) -> Any:
    """A route that starts a job, called again while it runs."""
    for _ in range(40):
        got = await _call(w.a, OWEN, fn, package_id=w.pid, request=_Body(body), **kw)
        if not (isinstance(got, dict) and got.get("state") == "running"):
            return got
        await asyncio.sleep(0.25)
    raise AssertionError("the job never ended")


def _path(folder: dict[str, str], name: str) -> str:
    return next(p for p in folder if p == f"data/{name}.json")


def _edited(folder: dict[str, str], change: Any, name: str = "invoice") -> dict[str, str]:
    path = _path(folder, name)
    doc = json.loads(folder[path])
    change(doc)
    # Other spaces than the split writes, as an outside tool would.
    return {**folder, path: json.dumps(doc, indent=7)}


def _drop_title(doc: dict[str, Any]) -> None:
    """The field ``title`` goes, and ``city`` comes."""
    doc["fields"] = [f for f in doc["fields"] if f["key"] != "title"] + [
        {"key": "city", "type": "text"}]


def test_r8_the_check_names_each_change_and_writes_nothing(world) -> None:  # noqa: F811
    async def settle() -> None:
        # The first save adds the record actions that the draft of this world does not have.
        base, folder = await _tree(world)
        _ok(await _put(world, base, folder))

    _run(world, settle)
    was = _state(world)

    async def go() -> Any:
        sha, folder = await _tree(world)
        same = await _check(world, {p: json.dumps(json.loads(t), indent=5) if p.endswith(".json") else t
                                    for p, t in folder.items()})
        new = {**_edited(folder, _drop_title), "lib/note.ts": NOTE}
        found = await _check(world, new)
        plain = await _check(world, new, replace=False)
        agent = await _check(world, new, agent=True)
        other = await _check(world, new, member=ZED, org=world.b)
        return sha, folder, _ok(same), _ok(found), _ok(plain), _ok(agent), other, await _tree(world)

    sha, folder, same, found, plain, agent, other, after = _run(world, go)
    # Other spaces are no change.
    assert same["changes"] == {"files": {"added": [], "changed": [], "removed": [], "kept": []},
                               "data": {"added": [], "shape": [], "refused": [], "labels": same["changes"]["data"]["labels"]}}
    assert found["base"] == sha
    files, data = found["changes"]["files"], found["changes"]["data"]
    assert files["added"] == ["lib/note.ts"] and files["removed"] == []
    assert _path(folder, "invoice") in files["changed"]
    assert data["added"] == [{"object": "invoice", "field": "city"}]
    assert data["labels"]["invoice"]
    assert [(p["kind"], p["object"], p["field"]) for p in data["shape"]] == [
        ("field_removed", "invoice", "title")]
    assert "changes" not in plain and "base" not in plain
    # An agent keeps the answer of S2.
    assert "changes" not in agent and "base" not in agent
    assert isinstance(other, HTTPException) and other.status_code == 404
    assert after == (sha, folder) and _state(world) == was


def test_r8_a_ledger_takes_no_shape_change(world) -> None:  # noqa: F811
    _admin(world, "UPDATE studio_objects SET append_only = true WHERE id = CAST(:o AS uuid) RETURNING 1",
           o=world.inv)

    async def go() -> Any:
        _, folder = await _tree(world)

        def change(doc: dict[str, Any]) -> None:
            _drop_title(doc)
            doc["append_only"] = True
        return _ok(await _check(world, _edited(folder, change)))

    data = _run(world, go)["changes"]["data"]
    assert data["shape"] == []
    assert ("field_removed", "title") in [(p["kind"], p["field"]) for p in data["refused"]]


def test_r8_the_flag_opens_the_choice_for_a_person_only(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        on = await _call(world.a, OWEN, packages.list_packages, scope=None)
        agent = await _call(world.a, OWEN, packages.list_packages, scope=None, agent=True)
        monkeypatch.setattr(get_settings(), "studio_mcp_publish_orgs", "")
        # `_call` goes through `handover_user`, which needs the flag, so this call is direct.
        bound = bind_tenant(world.a)
        try:
            off = await packages.list_packages(scope=None, user=_user(world.a, OWEN))
        finally:
            release_tenant(bound)
        return on, agent, off

    on, agent, off = _run(world, go)
    assert on["can_replace"] is True and world.pid in [p["id"] for p in on["packages"]]
    assert "can_replace" not in agent and "can_replace" not in off


def test_r8_the_whole_chain_of_the_page_brings_each_record_back(world, monkeypatch) -> None:  # noqa: F811
    """Overwrite, back up, publish with the two hashes, and restore."""
    monkeypatch.setattr(get_settings(), "studio_data_migrate_orgs", "*")
    first = _data(world)
    assert any(r.get("title") for r in first.values())

    async def go() -> Any:
        base, folder = await _tree(world)
        new = _edited(folder, _drop_title)
        _ok(await _put(world, base, new))
        stale = await _put(world, base, folder)
        mid = _data(world)
        hashes = await _hashes(world)
        plain = await _job(world, packages.publish, hashes)
        bid = (await _export(world))["backup_id"]
        wrong = await _job(world, packages.publish, {**hashes, "based_on": "c" * 64, "backup_id": bid, **_seen()})
        agent = await _call(world.a, OWEN, packages.publish, package_id=world.pid,
                            request=_Body({**hashes, "backup_id": bid}), agent=True)
        done = _ok(await _job(world, packages.publish, {**hashes, "backup_id": bid, **_seen()}))
        moved = _data(world)
        live = _ok(await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid))
        back = _ok(await _job(world, routes.restore_backup, {
            "key": "restore-0001", "live_version": live["restore"]["live_version"]}, backup_id=bid))
        return stale, mid, plain, wrong, agent, done, moved, back

    stale, mid, plain, wrong, agent, done, moved, back = _run(world, go)
    _no(stale, "draft_changed")
    assert mid == first
    out = _no(plain, "objects_out_of_sync")
    assert [p["kind"] for p in out["problems"]] == ["field_removed"]
    assert out["move"] == {"possible": True, "live_version": 1, "tables": [], "fields": [["invoice", "title"]]}
    _no(wrong, "draft_changed")
    assert isinstance(agent, HTTPException) and agent.status_code == 422
    assert done["state"] == "done" and done["version"]["version"] == 2
    assert moved.keys() == first.keys() and not any("title" in r for r in moved.values())
    assert back["state"] == "done" and _data(world) == first


def test_r8_a_new_formula_over_records_needs_a_migration(world) -> None:  # noqa: F811
    """The plan of a publish finds it only in the write phase. The check names it before."""
    def change(doc: dict[str, Any]) -> None:
        doc["fields"] += [{"key": "amount", "type": "number"}, {"key": "double", "type": "number"}]
        doc["rules"] = [{"name": "sum", "kind": "formula", "target": "double", "rounding": "half_up",
                         "expr": {"fn": "add", "args": [{"ref": "amount"}, {"ref": "amount"}]}}]

    async def go() -> Any:
        base, folder = await _tree(world)
        new = _edited(folder, change)
        found = _ok(await _check(world, new))
        _ok(await _put(world, base, new))
        return found, await _job(world, packages.publish, await _hashes(world))

    found, plain = _run(world, go)
    [p] = found["changes"]["data"]["shape"]
    assert (p["kind"], p["object"], p["field"]) == ("rules_refused", "invoice", "double")
    assert found["changes"]["data"]["refused"] == []
    # The publish refuses the same thing, so the check does not cry wolf.
    assert [q["kind"] for q in _no(plain, "objects_out_of_sync")["problems"]] == ["rules_refused"]


def test_r8_a_rule_that_reads_a_sensitive_field_is_refused_and_not_offered(world, monkeypatch) -> None:  # noqa: F811
    """The guard names the rule and no field. The change must not read as carried too."""
    monkeypatch.setattr(get_settings(), "studio_data_migrate_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", "*")

    def fields(doc: dict[str, Any]) -> None:
        doc["fields"] += [{"key": "amount", "type": "number"}, {"key": "double", "type": "number"}]

    def rule(doc: dict[str, Any]) -> None:
        doc["rules"] = [{"name": "sum", "kind": "formula", "target": "double", "rounding": "half_up",
                         "expr": {"fn": "add", "args": [{"ref": "amount"}, {"ref": "amount"}]}}]

    async def go() -> Any:
        base, folder = await _tree(world)
        _ok(await _put(world, base, _edited(folder, fields)))
        _ok(await _job(world, packages.publish, await _hashes(world)))
        _level(world, "amount", "restricted")
        base, folder = await _tree(world)
        new = _edited(folder, rule)
        found = _ok(await _check(world, new))
        _ok(await _put(world, base, new))
        return found, await _job(world, packages.publish, await _hashes(world))

    found, plain = _run(world, go)
    data = found["changes"]["data"]
    assert data["shape"] == []
    assert [p for p in data["refused"] if "`sum`" in p["message"]]
    assert _no(plain, "objects_out_of_sync")["move"]["possible"] is False


def test_r8_a_sensitive_field_is_refused_with_the_words_for_a_person(world, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_data_migrate_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", "*")
    _level(world, "title", "restricted")
    was = _data(world)

    async def go() -> Any:
        base, folder = await _tree(world)
        new = _edited(folder, _drop_title)
        found = _ok(await _check(world, new))
        _ok(await _put(world, base, new))
        bid = (await _export(world))["backup_id"]
        plain = await _job(world, packages.publish, await _hashes(world))
        return found, plain, await _job(
            world, packages.publish, {**await _hashes(world), "backup_id": bid, **_seen()})

    found, plain, press = _run(world, go)
    # No migration carries this change, so the box offers none.
    assert _no(plain, "objects_out_of_sync")["move"]["possible"] is False
    data = found["changes"]["data"]
    assert data["shape"] == []
    said = [p["message"] for p in data["refused"] if p["field"] == "title"]
    assert said and all("in Studio" not in m for m in said)
    problems = _no(press, "records_do_not_fit")["problems"]
    assert problems and all("in Studio" not in p["message"] for p in problems)
    assert _data(world) == was


def test_r8_the_list_says_which_backup_holds_the_records_of_the_agent(world, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_data_migrate_orgs", "*")

    async def go() -> Any:
        base, folder = await _tree(world)
        saved = _ok(await _put(world, base, _edited(folder, _drop_title)))
        bid = (await _export(world))["backup_id"]
        _ok(await _import(world, bid, saved["tree_sha"], [
            {"id": world.r1, "data": {"city": "Pune"}}, {"id": world.r2, "data": None}]))
        other = (await _export(world))["backup_id"]
        before = _ok(await _call(world.a, OWEN, routes.list_backups, package_id=world.pid))
        press = {**await _hashes(world), "backup_id": bid}
        was = _data(world)
        # The box named other records, another live version, or nothing at all.
        for wrong in (_seen(), _seen(1, 2, 0), _seen(1, 1, 1)):
            _no(await _job(world, packages.publish, {**press, **wrong}), "staged_changed")
        _no(await _job(world, packages.publish, {**press, **_seen(2, 2, 1)}), "live_changed")
        for bad in ({}, {"seen": None}, {"seen": {"live_version": 1, "staged": True, "staged_removed": 0}}):
            none = await _job(world, packages.publish, {**press, **bad})
            assert isinstance(none, HTTPException) and none.status_code == 422
        assert _data(world) == was
        _ok(await _job(world, packages.publish, {**press, **_seen(1, 2, 1)}))
        return bid, other, before, _ok(await _call(world.a, OWEN, routes.list_backups, package_id=world.pid))

    bid, other, before, after = _run(world, go)
    assert before["live_version"] == 1
    assert {b["backup_id"]: (b["used"], b["staged"], b["staged_removed"]) for b in before["backups"]} == {
        bid: (False, 2, 1), other: (False, 0, 0)}
    assert {b["backup_id"]: b["used"] for b in after["backups"]}[bid] is True
    # The publish of the page took the records of the agent.
    assert _data(world)[world.r1] == {"city": "Pune"} and world.r2 not in _data(world)
