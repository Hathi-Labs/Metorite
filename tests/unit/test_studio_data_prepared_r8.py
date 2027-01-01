"""STU-MCP S3d (``ai_studio.md`` §6.9, task 6516): the migration of an app that the
organization or a group installed (R8).

Code: ``routes/studio/packages.py`` (``_land``, ``_open_installs``,
``_publish_prepared``) and ``routes/studio/backups.py`` (the read, the press and the
installs of a restore).

**The rule under test.** No version goes live before a person approves it. The agent
gets the counts of the real run, and no row changes. The press of the owner then moves
the version, the records and each install in one transaction, or nothing.

Without the database every test here SKIPS, and the run reads green. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.studio import backups as routes
from gateway.routes.studio import packages
from gateway.studio import code_right, data_publish

from tests.unit import test_studio_data_backup_r8 as backup
from tests.unit import test_studio_file_upload_r8 as upload
from tests.unit._tenant_ladder import triggers_off
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_data_backup_r8 import _call, _export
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
from tests.unit.test_studio_data_restore_r8 import _case, _hr, _restore
from tests.unit.test_studio_file_upload_r8 import (
    ANA,
    BEN,
    OPS,
    OWEN,
    ZED,
    _admin,
    _record,
    _route,
    _run,
)
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401

pytestmark = _DB_GATE

PLAIN = upload._user  # Before the fixture below gives OWEN the right to publish.


@pytest.fixture(autouse=True)
def self_on(world, monkeypatch) -> None:  # noqa: F811
    """The owner approves their own version for the org (STU-CF-1a). OWEN and BEN hold
    ``studio:publish``."""
    monkeypatch.setattr(get_settings(), "studio_self_install_orgs", world.a)
    real = upload._user

    def user(org: str, email: str, grants: Any = None) -> Any:
        return real(org, email, upload.PUBLISHER if email in (OWEN, BEN) else upload.STUDIO)
    for module in (upload, backup):
        monkeypatch.setattr(module, "_user", user)


def _installs(w: Any) -> dict[str, int]:
    return {str(r[0]): r[1] for r in _admin(
        w, "SELECT scope_subject, version FROM package_install "
           "WHERE app_id = CAST(:p AS uuid) AND scope_kind <> 'private'", p=w.pid)}


def _live(w: Any) -> int:
    return _admin(w, "SELECT live_version FROM apps WHERE id = CAST(:p AS uuid)", p=w.pid)[0][0]


async def _install(w: Any, *scopes: str) -> None:
    [(version, sha)] = _admin(
        w, "SELECT v.version, v.files_sha256 FROM app_versions v JOIN apps a ON a.id = v.app_id "
           "AND a.live_version = v.version WHERE a.id = CAST(:p AS uuid)", p=w.pid)
    for scope in scopes:
        status, body = await _route("install_package", w.a, OWEN, w.pid, {
            "scope": scope, "version": version, "files_sha256": sha})
        assert status in (200, 201), body


async def _prepare(w: Any) -> tuple[str, str, dict[str, Any]]:
    """The agent overwrites the app and migrates. The app has installs."""
    bid = (await _export(w))["backup_id"]
    sha = await _draft(w, lambda d: (_total(d), _object(d, "invoice").update(label="Bills")))
    up = _data(w)[w.r1].get("pdf")
    row = {"name": "One", "amount": 2, **({"pdf": up} if up else {})}
    _ok(await _import(w, bid, sha, [{"id": w.r1, "data": row}, {"id": w.r2, "data": None}]))
    return bid, sha, await _publish(w, sha, bid)


async def _read(w: Any, bid: str, member: str = OWEN, org: str | None = None) -> Any:
    return await _call(org or w.a, member, routes.read_prepared, package_id=w.pid, backup_id=bid)


async def _press(w: Any, bid: str, seen: dict[str, Any], *, member: str = OWEN,
                 org: str | None = None, agent: bool = False, **over: Any) -> Any:
    body = {"version": seen["version"]["version"], "files_sha256": seen["files_sha256"],
            "consent_hash": seen["consent_hash"],
            "installs": {i["scope"]: i["version"] for i in seen["installs"]}, **over}
    for _ in range(40):
        got = await _call(org or w.a, member, routes.publish_prepared, package_id=w.pid,
                          backup_id=bid, request=_Body(body), agent=agent)
        if not (isinstance(got, dict) and got["state"] == "running"):
            return got
        await asyncio.sleep(0.25)
    raise AssertionError("the job never ended")


def test_r8_no_version_goes_live_before_a_person_presses(world) -> None:  # noqa: F811
    async def go() -> Any:
        await _install(world, "org", OPS)
        # One person has a share, so the press reaches that person too.
        _admin(world, "INSERT INTO app_grants (organization_id, app_id, subject, role, granted_by) "
                      "SELECT organization_id, id, :s, 'use', owner_email FROM apps "
                      "WHERE id = CAST(:p AS uuid)", p=world.pid, s=BEN)
        was, live, installs = _state(world), _live(world), _installs(world)
        bid, sha, got = await _prepare(world)
        assert _state(world) == was and (_live(world), _installs(world)) == (live, installs)
        # The same call again reads it, and makes no second version.
        assert _ok(await _publish(world, sha, bid)) == got
        seen = _ok(await _read(world, bid))
        done = _ok(await _press(world, bid, seen))
        assert _ok(await _press(world, bid, seen)) == done
        return live, _ok(got), seen, done

    live, got, seen, done = _run(world, go)
    assert got["state"] == "prepared" and got["version"]["version"] == live + 1
    assert got["migrated"]["invoice"] == {"kept": 0, "changed": 1, "added": 0, "removed": 1}
    # The version changes the label to "Bills". The owner knows the name of now.
    assert seen["labels"]["invoice"] == "invoice"
    assert seen["migrated"] == got["migrated"] == done["migrated"]
    assert {i["scope"] for i in seen["installs"]} == {"org", OPS}
    assert seen["shared_people"] == 1
    assert not seen["needs_approval"] and not seen["data_changed"] and seen["can_install"]
    assert (_live(world), _installs(world)) == (live + 1, {"org": live + 1, OPS: live + 1})
    assert done["installs_behind"] == []
    assert _data(world) == {world.r1: {"name": "One", "amount": 2, "double": 4}}
    ops = [r[0] for r in _admin(
        world, "SELECT detail->>'op' FROM app_audit WHERE app_id = CAST(:p AS uuid) "
               "AND app_version = :v ORDER BY id", p=world.pid, v=live + 1)]
    assert ops[0] == "package.prepare" and ops.count("package.install") == 2
    assert ops.count("package.data_migrate") == 1


def test_r8_only_the_owner_presses_and_each_refusal_writes_nothing(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        await _install(world, "org")
        bid, _, _ = await _prepare(world)
        seen = _ok(await _read(world, bid))
        mark = _state(world)
        out = {
            "agent": await _press(world, bid, seen, agent=True),
            "member": await _press(world, bid, seen, member=ANA),
            "org": await _press(world, bid, seen, member=ZED, org=world.b),
            "read": await _read(world, bid, ANA),
            "read_org": await _read(world, bid, ZED, world.b),
            "version": await _press(world, bid, seen, version=seen["version"]["version"] + 1),
            "files": await _press(world, bid, seen, files_sha256="0" * 64),
            "consent": await _press(world, bid, seen, consent_hash="0" * 64),
            "shape": await _press(world, bid, seen, version="2"),
            # An install that the box did not show, and one that it showed at another version.
            "installs": await _press(world, bid, seen, installs={}),
            "older": await _press(world, bid, seen, installs={"org": 99}),
            # An install that the box showed, and that a member removed before the press.
            "went": await _press(world, bid, seen, installs={
                **{i["scope"]: i["version"] for i in seen["installs"]}, OPS: 1}),
        }

        async def broken(*a: Any, **kw: Any) -> Any:
            raise RuntimeError("SECRET")
        with monkeypatch.context() as m:
            m.setattr(packages, "_move_installs", broken)
            out["fault"] = await _press(world, bid, seen)
        # An uninstall landed after the read of the scopes, so the press puts nothing back.
        with monkeypatch.context() as m:
            async def none(*a: Any, **kw: Any) -> None:
                return None
            m.setattr(packages.host_store, "install_at_scope", none)
            out["removed"] = await _press(world, bid, seen)
        with monkeypatch.context() as m:
            m.setattr(get_settings(), "studio_data_migrate_orgs", "")
            out["off"] = await _press(world, bid, seen)
        assert _state(world) == mark
        return mark, out, _ok(await _press(world, bid, seen))

    _, out, done = _run(world, go)
    assert {k: v.status_code for k, v in out.items()} == {
        "agent": 403, "member": 404, "org": 404, "read": 404, "read_org": 404, "version": 409,
        "files": 409, "consent": 409, "shape": 422, "installs": 409, "older": 409, "went": 409, "removed": 409,
        "fault": 503, "off": 404}
    assert "SECRET" not in json.dumps(out["fault"].detail)
    assert done["state"] == "done"


def test_r8_the_data_or_the_records_that_change_take_the_version_back(world) -> None:  # noqa: F811
    async def go() -> Any:
        await _install(world, "org")
        bid, sha, _ = await _prepare(world)
        seen = _ok(await _read(world, bid))
        # The agent stages another record, so the counts that the owner read are old.
        _ok(await _import(world, bid, sha, [{"data": {"name": "New", "amount": 1}}], key="more-0001"))
        old, gone = await _press(world, bid, seen), await _read(world, bid)
        again = _ok(await _publish(world, sha, bid))
        seen = _ok(await _read(world, bid))
        # A member of the org makes a record on the live version.
        await _record(world.a, OWEN, world.pid, "invoice", {"title": "Late"})
        late = _ok(await _read(world, bid))
        mark = _state(world)
        changed = await _press(world, bid, seen)
        assert _state(world) == mark
        return old, gone, again, late, changed

    old, gone, again, late, changed = _run(world, go)
    _no(old, "prepared_changed")
    _no(gone, "not_prepared", 404)
    assert again["migrated"]["invoice"]["added"] == 1
    assert late["data_changed"] is True
    _no(changed, "data_changed")


def test_r8_with_no_self_approval_another_holder_approves_first(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        await _install(world, "org")
        bid, _, got = await _prepare(world)
        n = got["version"]["version"]
        monkeypatch.setattr(get_settings(), "studio_self_install_orgs", "")
        seen = _ok(await _read(world, bid))
        mark = _state(world)
        early = await _press(world, bid, seen)
        assert _state(world) == mark
        status, _ = await _route2("request_approval", world, OWEN, n)
        assert status == 202
        status, _ = await _route2("approve_approval", world, BEN, n)
        assert status == 200 and _state(world) == mark
        ready = _ok(await _read(world, bid))
        return seen, early, ready, _ok(await _press(world, bid, ready)), n

    seen, early, ready, done, n = _run(world, go)
    assert seen["needs_approval"] is True and ready["needs_approval"] is False
    _no(early, "approval_needed")
    assert done["state"] == "done" and _installs(world) == {"org": n}


def test_r8_an_import_between_the_run_and_the_store_ends_the_job(world, monkeypatch) -> None:  # noqa: F811
    """The job lets the rows go between its two transactions. An import that lands there
    must not leave the counts of the old rows on the version."""
    real = packages._store_prepared

    async def go() -> Any:
        await _install(world, "org")
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, _total)
        row = {"id": world.r1, "data": {"name": "One", "amount": 2}}
        _ok(await _import(world, bid, sha, [row, {"id": world.r2, "data": None}]))
        late: list[Any] = []

        async def slow(*a: Any) -> Any:
            if not late:
                late.append(await _import(
                    world, bid, sha, [{"data": {"name": "New", "amount": 1}}], key="late-0001"))
            return await real(*a)
        with monkeypatch.context() as m:
            m.setattr(packages, "_store_prepared", slow)
            got = _ok(await _publish(world, sha, bid))
        _ok(late[0])
        return got, _ok(await _read(world, bid))

    got, seen = _run(world, go)
    assert got["migrated"]["invoice"]["added"] == seen["migrated"]["invoice"]["added"] == 1
    assert _admin(world, "SELECT count(*) FROM app_versions WHERE app_id = CAST(:p AS uuid) "
                         "AND version > (SELECT live_version FROM apps WHERE id = app_id)",
                  p=world.pid)[0][0] == 1


def test_r8_a_press_that_fails_keeps_the_version_and_the_page_knows_the_reject_guard(
        world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        await _install(world, "org")
        bid, sha, got = await _prepare(world)
        seen = _ok(await _read(world, bid))

        async def broken(*a: Any, **kw: Any) -> Any:
            raise RuntimeError("x")
        with monkeypatch.context() as m:
            m.setattr(packages, "_move_installs", broken)
            assert (await _press(world, bid, seen)).status_code == 503
        assert _ok(await _publish(world, sha, bid)) == got
        # Another holder rejected a version, so the owner cannot approve this one.
        with monkeypatch.context() as m:
            async def guard(*a: Any) -> bool:
                return True
            m.setattr(packages.store, "_other_rejected", guard)
            shut = _ok(await _read(world, bid))
            _no(await _press(world, bid, shut), "approval_needed")
        return seen, shut, _ok(await _press(world, bid, _ok(await _read(world, bid))))

    seen, shut, done = _run(world, go)
    assert (seen["needs_approval"], shut["needs_approval"]) == (False, True)
    assert done["state"] == "done"


def test_r8_a_listing_is_no_code_for_a_group(world) -> None:  # noqa: F811
    """PUB-2a: the page and the install read one rule."""
    from acb_common.db import tenant_session
    from gateway.studio import packages_store as store

    async def go() -> list[bool]:
        out = []
        for files in ('{"listing.json": "{}"}', '{"lib/a.ts": "1"}', None):
            with world.p.admin_engine.begin() as c, triggers_off(c, "app_versions"):
                from sqlalchemy import text
                # The trigger refuses new files of a stored version.
                c.execute(text("UPDATE app_versions SET files = CAST(:f AS jsonb), review_status = 'auto', "
                               "files_sha256 = CASE WHEN CAST(:f AS jsonb) IS NULL THEN NULL "
                               "ELSE repeat('a', 64) END "
                               "WHERE app_id = CAST(:p AS uuid) AND version = 1"),
                          {"f": files, "p": world.pid})
            async with tenant_session(world.a) as db:
                page = await store.approval_waits(
                    db, OWEN, world.pid, 1, org=False, group=True, self_install=False,
                    code_approval=False, code_screens=False)
                door = (await store.lock_for_install(db, OWEN, world.pid)).approval_required
            assert page == door, files
            out.append(page)
        return out

    assert _run(world, go) == [False, True, False]


@pytest.mark.parametrize(("approval", "screens", "waits"), [
    (False, False, True), (True, False, True), (True, True, False)])
def test_r8_the_page_says_that_a_code_app_waits_like_the_approval_does(
        world, monkeypatch, approval, screens, waits) -> None:  # noqa: F811
    """S3f. A screen file opens with both flags only. Mutation: no ``_review_waits``
    in ``approval_waits`` -> red."""
    from acb_common.db import tenant_session
    from gateway.studio import packages_store as store
    from sqlalchemy import text

    async def go() -> bool:
        with world.p.admin_engine.begin() as c, triggers_off(c, "app_versions"):
            c.execute(text("UPDATE app_versions SET files = CAST(:f AS jsonb), review_status = 'auto', "
                           "files_sha256 = repeat('a', 64) WHERE app_id = CAST(:p AS uuid) AND version = 1"),
                      {"f": '{"screens/a.tsx": "1"}', "p": world.pid})
        async with tenant_session(world.a) as db:
            return await store.approval_waits(
                db, OWEN, world.pid, 1, org=True, group=False, self_install=True,
                code_approval=approval, code_screens=screens)

    assert _run(world, go) is waits


async def _route2(name: str, w: Any, member: str, version: int) -> tuple[int, Any]:
    """An approval route, which takes the version in its path."""
    got = await _call(w.a, member, getattr(packages, name), package_id=w.pid, version=str(version),
                      **({"request": _Body({})} if name == "approve_approval" else {}))
    if isinstance(got, HTTPException):
        return got.status_code, got.detail
    return (202 if name == "request_approval" else 200), got


def test_r8_a_person_restores_an_installed_app_and_an_agent_does_not(world, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        await _install(world, "org", OPS)
        rows = _data(world)
        bid, _, _ = await _prepare(world)
        _ok(await _press(world, bid, _ok(await _read(world, bid))))
        mark = _state(world)
        agent = await _restore(world, bid)
        assert _state(world) == mark
        done = _ok(await _restore(world, bid, key="restore-2", agent=False))
        assert _data(world) == rows
        # A removal ends the agreement of the group. Its new install never agreed to these terms.
        gone = await _call(world.a, OWEN, packages.uninstall_package, package_id=world.pid,
                           request=_Body({"scope": OPS}))
        assert not isinstance(gone, HTTPException), gone.detail
        await _install(world, OPS)
        mark = _state(world)
        fresh = await _restore(world, done["before_backup_id"], key="undo-0000", agent=False)
        _no(fresh, "approval_needed")
        assert _state(world) == mark
        await _call(world.a, OWEN, packages.uninstall_package, package_id=world.pid,
                    request=_Body({"scope": OPS}))
        with monkeypatch.context() as m:
            async def none(*a: Any, **kw: Any) -> None:
                return None
            m.setattr(packages.host_store, "install_at_scope", none)
            _no(await _restore(world, done["before_backup_id"], key="undo-0002", agent=False),
                "installs_changed")
        undo = _ok(await _restore(world, done["before_backup_id"], key="undo-0001", agent=False))
        return agent, done, undo

    agent, done, undo = _run(world, go)
    _no(agent, "installs_behind")
    assert done["installs_behind"] == undo["installs_behind"] == []
    v = undo["version"]["version"]
    assert _installs(world) == {"org": v}
    assert _data(world) == {world.r1: {"name": "One", "amount": 2, "double": 4}}


def test_r8_a_restore_names_an_export_that_an_older_install_gets(world, monkeypatch) -> None:  # noqa: F811
    """BRAIN-9f. The live version gives the field, and the org has an older version that does not.
    The restore moves the org to the version of the backup, so the apps of its members can read the
    field. Mutation: ``_installed`` answers no version -> red."""
    monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", world.a)

    async def give(on: bool, first: bool = False) -> None:
        def edit(d: Any) -> None:
            if first:
                _case(d)
            d.pop("exports", None)
            if on:
                d["exports"] = [{"object": "case", "fields": ["qty"]}]
        _ok(await _publish(world, await _draft(world, edit), None))

    async def go() -> Any:
        await give(True, first=True)
        await _install(world, "org")
        bid = (await _export(world))["backup_id"]
        await give(False)
        await _install(world, "org")
        await give(True)
        early = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid)
        done = _ok(await _restore(world, bid, agent=False))
        return early["restore"]["sync"], done["sync"], done["version"]["version"]

    early, done, version = _run(world, go)
    assert early == done == {"revealed": [], "lowered": [], "chat_readers": [], "exported": [["case", "qty"]]}
    assert _installs(world) == {"org": version}


def test_r8_a_restore_names_a_role_right_that_an_older_install_gets(world, monkeypatch) -> None:  # noqa: F811
    """Task 6901. Each version from the backup to the live one gives `hr` the salary, but the org stays on the
    one that does not. The restore moves the org, so its members read the salary again. Mutation:
    ``_opens`` compares ``revealed`` with the live version only -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    async def give(on: bool, first: bool = False) -> None:
        def edit(d: Any) -> None:
            if first:
                _case(d)
            _hr(d, on)
        _ok(await _publish(world, await _draft(world, edit), None))

    async def go() -> Any:
        await give(True, first=True)
        await _install(world, "org")
        bid = (await _export(world))["backup_id"]
        await give(False)
        await _install(world, "org")
        await give(True)
        early = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid)
        done = _ok(await _restore(world, bid, agent=False))
        after = await _call(world.a, OWEN, routes.get_backup, package_id=world.pid, backup_id=bid)
        return early["restore"], done, after["restore"]

    early, done, after = _run(world, go)
    assert early["sync"]["revealed"] == done["sync"]["revealed"] == [["case", "hr", "pay"]]
    assert early["sync"]["lowered"] == done["sync"]["lowered"] == []
    assert after["sync"]["revealed"] == [], "each install has the right now"
    assert _installs(world) == {"org": done["version"]["version"]}


def test_r8_a_later_publish_takes_the_place_of_a_prepared_version(world) -> None:  # noqa: F811
    """S3f. The owner publishes the draft and not the prepared version. No press can publish that
    version any more, so the list stops to offer it. Mutation: the list gives each number -> red."""
    async def offered(bid: str) -> Any:
        got = _ok(await _call(world.a, OWEN, routes.list_backups, package_id=world.pid))
        return next(b["prepared_version"] for b in got["backups"] if b["backup_id"] == bid)

    async def go() -> Any:
        await _install(world, "org")
        bid, _, _ = await _prepare(world)
        first = await offered(bid)
        # The draft of the owner is the live version with another purpose.
        [(live,)] = _admin(world, "SELECT v.manifest FROM app_versions v JOIN apps a ON a.id = v.app_id "
                                  "AND a.live_version = v.version WHERE a.id = CAST(:p AS uuid)", p=world.pid)
        sha = await _draft(world, lambda d: (d.clear(), d.update({**live, "purpose": "Next."})))
        _ok(await _publish(world, sha, None))
        return first, await offered(bid)

    first, later = _run(world, go)
    assert isinstance(first, int) and later is None


def test_r8_a_level_that_the_copy_names_asks_no_member_again(world, monkeypatch) -> None:  # noqa: F811
    """S3f. The version of the backup leaves out the level of `pay`, and the store keeps it. The version
    of the restore names it, so its consent has one more sensitive field. The org agreed to the terms
    before, and a level closes a field, so the restore goes on. Mutation: only ``{asks}`` -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    async def go() -> Any:
        await _install(world, "org")
        empty = (await _export(world))["backup_id"]

        def first(d: Any) -> None:
            _case(d)
            _hr(d, True, "personal")
        _ok(await _publish(world, await _draft(world, first), None))
        _ok(await _publish(world, await _draft(world, lambda d: _hr(d, True, None)), None))
        await _install(world, "org")
        bid = (await _export(world))["backup_id"]
        _ok(await _restore(world, empty, key="empty-001", agent=False))
        return _ok(await _restore(world, bid, agent=False))

    done = _run(world, go)
    assert _installs(world) == {"org": done["version"]["version"]}
    [(objects,)] = _admin(world, "SELECT v.manifest->'objects' FROM app_versions v WHERE v.app_id = "
                                 "CAST(:p AS uuid) AND v.version = :v", p=world.pid,
                          v=done["version"]["version"])
    pay = next(f for o in objects if o["name"] == "case" for f in o["fields"] if f["key"] == "pay")
    assert pay["sensitivity"] == "personal"


def test_r8_the_counts_use_the_labels_of_the_live_version(world) -> None:  # noqa: F811
    """The store keeps the label of the creation of a table. A later version changed it, and
    the owner knows that one."""
    async def go() -> Any:
        sha = await _draft(world, lambda d: _object(d, "invoice").update(label="Invoices"))
        _ok(await _publish(world, sha, None))
        await _install(world, "org")
        bid, _, _ = await _prepare(world)
        return _ok(await _read(world, bid))

    assert _run(world, go)["labels"]["invoice"] == "Invoices"


def test_r8_no_run_and_no_press_lowers_a_level(world, monkeypatch) -> None:  # noqa: F811
    """SHARE-2. The records are out of the tables in the sync, and it must know that the
    tables held a value. The history of a record is a value too, so it goes first here.
    Mutation: no ``held=`` in ``_land`` -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    def level() -> Any:
        return _admin(world, "SELECT spec->>'sensitivity' FROM studio_object_fields WHERE key = 'title' "
                             "AND object_id = CAST(:o AS uuid)", o=world.inv)[0][0]

    def lower(d: Any) -> None:
        next(f for f in _object(d, "invoice")["fields"] if f["key"] == "title")["sensitivity"] = "normal"

    async def go() -> Any:
        await _install(world, "org")
        _admin(world, "DELETE FROM studio_record_changes WHERE object_id = CAST(:o AS uuid)", o=world.inv)
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lower)
        rows = [{"id": world.r1, "data": {}}, {"id": world.r2, "data": {}}]
        _ok(await _import(world, bid, sha, rows))
        # The level rose before the run of the agent.
        _level(world, "title", "personal")
        run = await _publish(world, sha, bid)
        assert level() == "personal"
        # It rose between the run and the press.
        _level(world, "title", "normal")
        _ok(await _publish(world, sha, bid, notes="again"))
        seen = _ok(await _read(world, bid))
        _level(world, "title", "personal")
        mark = _state(world)
        with monkeypatch.context() as m:
            async def same(*a: Any, **kw: Any) -> str:
                return backup_mark(world, bid)
            m.setattr(data_publish.objects_store, "data_mark", same)
            press = await _press(world, bid, seen)
        assert _state(world) == mark and level() == "personal"
        return run, press

    for got in _run(world, go):
        assert isinstance(got, HTTPException), got
        assert "sensitivity" in json.dumps(got.detail), got.detail


def test_r8_the_read_names_each_sensitive_field_that_the_press_opens(world, monkeypatch) -> None:  # noqa: F811
    """A role reads a personal field with the new version, and a table takes roles. The owner sees both before
    the press. An install of the live version has the stored levels, so no read of the old versions runs.
    Mutations: ``version.version`` for ``live`` or for ``levels_of``, or no ``closed_objects`` -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    def show(d: Any) -> None:
        title = next(f for f in _object(d, "invoice")["fields"] if f["key"] == "title")
        title["sensitivity"] = "personal"
        _object(d, "invoice")["access"][0]["reveal"] = ["title"]
        other = next(o for o in d["objects"] if o["name"] != "invoice" and not o.get("access"))
        # Task 6886: an open table with a field that was personal all along. Mutation: ``chat_readers`` of the
        # stored answer, without the key -> red.
        other["access"] = [{"role": "staff", "read": "all", "reveal": ["fee"]}]
        shut.append(other["name"])
        chat.append([other["name"], "staff", "fee"])

    def fee(d: Any) -> None:
        next(o for o in d["objects"] if o["name"] != "invoice" and not o.get("access"))["fields"].append(
            {"key": "fee", "type": "number", "sensitivity": "personal"})

    shut: list[str] = []
    chat: list[list[str]] = []
    folds: list[int] = []
    declared = packages.store.declared_levels

    async def told(db: Any, member: str, pid: str, version: int) -> Any:
        folds.append(version)
        return await declared(db, member, pid, version)

    monkeypatch.setattr(packages.store, "declared_levels", told)

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, fee), None))
        await _install(world, "org")
        _level(world, "title", "personal")
        bid = (await _export(world))["backup_id"]
        rows = [{"id": r, "data": {}} for r in (world.r1, world.r2)]
        seen = []
        for change in (lambda d: d.update(purpose="Same."), show):
            sha = await _draft(world, change)
            _ok(await _import(world, bid, sha, rows))
            _ok(await _publish(world, sha, bid))
            seen.append(_ok(await _read(world, bid)))
        # An older gateway prepared the version, so its stored answer has no list. The read computes it.
        assert _admin(world, "UPDATE studio_data_backups SET prepared = prepared #- '{answer,sync,chat_readers}' "
                             "WHERE id = CAST(:b AS uuid) AND prepared #> '{answer,sync,chat_readers}' IS NOT NULL "
                             "RETURNING 1", b=bid)
        assert _ok(await _read(world, bid))["sync"] == seen[1]["sync"]
        _ok(await _press(world, bid, seen[1]))
        return seen

    quiet, opens = _run(world, go)
    assert quiet["sync"]["chat_readers"] == []
    assert opens["sync"] == {"revealed": [["invoice", "staff", "title"]], "chat_readers": chat} and chat
    assert quiet["closed_objects"] == [] and opens["closed_objects"] == shut and shut
    assert folds == []


def test_r8_the_read_names_each_field_that_other_apps_can_read_after_the_press(world) -> None:  # noqa: F811
    """BRAIN-9d. The owner sees a new export before the press. Mutations: no ``exported`` in the
    read, or the prepared version stands for the live one in ``_land`` -> red."""
    async def go() -> Any:
        await _install(world, "org")
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: d.update(exports=[{"object": "invoice", "fields": ["title"], "copy": True}]))
        _ok(await _import(world, bid, sha, [{"id": r, "data": {}} for r in (world.r1, world.r2)]))
        _ok(await _publish(world, sha, bid))
        seen = _ok(await _read(world, bid))
        _ok(await _press(world, bid, seen))
        return seen

    assert _run(world, go)["sync"] == {
        "exported": [["invoice", "title"]], "copied": [["invoice", "title"]], "chat_readers": []}


def test_r8_the_read_names_the_text_that_goes_out_after_the_press(world, monkeypatch) -> None:  # noqa: F811
    """BRAIN-10g. The owner sees it before the press, with no export in the app. Mutation: no ``sent`` in
    the keys of the read -> red."""
    for name in ("studio", "studio_search", "studio_search_meaning", "studio_field_sensitivity"):
        monkeypatch.setattr(get_settings(), f"{name}_orgs", "*")

    def on(d: Any) -> None:
        _object(d, "invoice")["search"] = {"fields": ["title"], "semantic": True}
        d.setdefault("shell", {})["search"] = ["invoice"]

    async def go() -> Any:
        await _install(world, "org")
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, on)
        _ok(await _import(world, bid, sha, [{"id": r, "data": {}} for r in (world.r1, world.r2)]))
        _ok(await _publish(world, sha, bid))
        return _ok(await _read(world, bid))

    assert _run(world, go)["sync"]["sent"] == [["invoice", "title"]]


def test_r8_the_read_counts_the_version_that_the_org_has_now(world) -> None:  # noqa: F811
    """BRAIN-9e. The live version gives a field that the version of the org does not. The press moves
    the org, so its other apps get the field then. Mutation: ``_land`` gives no installs to
    ``_newly_given`` -> red."""
    gives = [{"object": "invoice", "fields": ["title"], "copy": True}]

    async def go() -> Any:
        await _install(world, "org")
        _ok(await _publish(world, await _draft(world, lambda d: d.update(exports=gives)), None))
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: d.update(exports=gives, name="Next"))
        _ok(await _import(world, bid, sha, [{"id": r, "data": {}} for r in (world.r1, world.r2)]))
        _ok(await _publish(world, sha, bid))
        return _ok(await _read(world, bid))

    assert _run(world, go)["sync"] == {
        "exported": [["invoice", "title"]], "copied": [["invoice", "title"]], "chat_readers": []}


def test_r8_the_read_counts_a_table_that_the_door_refuses_to_the_org(world) -> None:  # noqa: F811
    """Task 6942. The version of the org gives the field too, but its table has another ``access`` than the
    live one. So the door gives other apps nothing there until the press moves the org. Mutation:
    ``_install_gives`` answers the installed version alone -> red."""
    def gives(d: Any) -> None:
        d["exports"] = [{"object": "invoice", "fields": ["title"], "copy": True}]

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, gives), None))
        await _install(world, "org")
        seen = []
        for change in (lambda d: d.update(purpose="Same."),
                       lambda d: (d["roles"].append("clerk"),
                                  _object(d, "invoice")["access"].append({"role": "clerk", "read": "all"}))):
            _ok(await _publish(world, await _draft(world, change), None))
            bid = (await _export(world))["backup_id"]
            sha = await _draft(world, lambda d: d.update(name=f"{d['name']} next"))
            _ok(await _import(world, bid, sha, [{"id": r, "data": {}} for r in (world.r1, world.r2)]))
            _ok(await _publish(world, sha, bid))
            seen.append(_ok(await _read(world, bid))["sync"])
        return seen

    same, moved = _run(world, go)
    assert same == {"chat_readers": []}
    assert moved["exported"] == moved["copied"] == [["invoice", "title"]]


def test_r8_no_copy_stops_when_only_the_version_of_the_org_had_the_mark(world) -> None:  # noqa: F811
    """BRAIN-9e. The live version has no mark, so no copy works. The mark of the version that the org
    has opens nothing alone. Mutation: ``effect`` asks each version of *before* -> red."""
    def gives(*fields: str, **mark: bool) -> Any:
        def change(d: Any) -> None:
            [own] = [o["fields"] for o in d["objects"] if o["name"] == "invoice"]
            if not any(f["key"] == "amount" for f in own):
                own.append({"key": "amount", "type": "number"})
            d["exports"] = [{"object": "invoice", "fields": list(fields), **mark}]
        return change

    async def go() -> Any:
        _ok(await _publish(world, await _draft(world, gives("title", "amount", copy=True)), None))
        await _install(world, "org")
        _ok(await _publish(world, await _draft(world, gives("title", "amount")), None))
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, gives("title", copy=True))
        _ok(await _import(world, bid, sha, [{"id": r, "data": {}} for r in (world.r1, world.r2)]))
        _ok(await _publish(world, sha, bid))
        return _ok(await _read(world, bid))

    assert _run(world, go)["sync"] == {
        "copy_blocked": [["invoice", "amount", "older", "waits"]], "chat_readers": []}


def test_r8_the_read_names_the_other_app_that_the_version_reads(world, monkeypatch) -> None:  # noqa: F811
    """BRAIN-9a. The owner agrees to a read of another app, so the box gets its name and owner."""
    monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", world.a)

    async def go() -> Any:
        [(doc,)] = _admin(world, "SELECT manifest FROM apps WHERE id = CAST(:p AS uuid)", p=world.pid2)
        doc["exports"] = [{"object": "invoice", "fields": ["title"]}]
        for name, body in (("save_draft", doc), ("publish", {})):
            status, got = await _route(name, world.a, OWEN, world.pid2, payload=body)
            assert status == 200, got
        await _install(world, "org")
        bid = (await _export(world))["backup_id"]
        sha = await _draft(world, lambda d: d["actions"].append(
            {"id": "others", "uses": f"app:{world.pid2}.invoice.list"}))
        _ok(await _import(world, bid, sha, [{"id": r, "data": {}} for r in (world.r1, world.r2)]))
        _ok(await _publish(world, sha, bid))
        return doc["name"], _ok(await _read(world, bid))

    name, seen = _run(world, go)
    assert any(world.pid2 in line for line in seen["installs"][0]["widens"])
    assert seen["app_reads"] == [{"app": world.pid2, "object": "invoice", "ops": ["list"]}]
    assert seen["apps"] == {world.pid2: {"name": name, "owner": OWEN}}


def backup_mark(w: Any, bid: str) -> str:
    return _admin(w, "SELECT data_mark FROM studio_data_backups WHERE id = CAST(:b AS uuid)", b=bid)[0][0]


def test_r8_a_restore_of_a_code_app_of_a_group_says_what_to_do(world, monkeypatch) -> None:  # noqa: F811
    """The copy of the old version has no approval, and the gate of a group names that copy.
    The restore takes it back, so its own text says the step."""
    async def go() -> Any:
        await _install(world, OPS)
        bid, _, _ = await _prepare(world)
        _ok(await _press(world, bid, _ok(await _read(world, bid))))
        with world.p.admin_engine.begin() as c, triggers_off(c, "app_versions"):
            from sqlalchemy import text
            c.execute(text("UPDATE app_versions SET files = CAST(:f AS jsonb), review_status = 'approved', "
                           "files_sha256 = repeat('a', 64) WHERE app_id = CAST(:p AS uuid)"),
                      {"f": '{"lib/a.ts": "1"}', "p": world.pid})

        async def may(*a: Any, **kw: Any) -> None:
            return None
        monkeypatch.setattr(code_right, "code_refusal", may)
        mark = _state(world)
        got = await _restore(world, bid, key="group-01", agent=False)
        assert _state(world) == mark
        # The step of the text works.
        gone = await _call(world.a, OWEN, packages.uninstall_package, package_id=world.pid,
                           request=_Body({"scope": OPS}))
        assert not isinstance(gone, HTTPException), gone.detail
        _ok(await _restore(world, bid, key="group-02", agent=False))
        return got

    got = _run(world, go)
    _no(got, "approval_needed")
    assert "Remove that install" in got.detail["message"]


def test_r8_the_press_for_a_group_asks_for_a_person_with_the_right(world, monkeypatch) -> None:  # noqa: F811
    """No approval of the org stands behind these two gates, so each one holds alone."""
    async def go() -> Any:
        await _install(world, OPS)
        bid, _, _ = await _prepare(world)
        seen = _ok(await _read(world, bid))
        mark = _state(world)
        out = [await _press(world, bid, seen, agent=True)]
        with monkeypatch.context() as m:
            m.setattr(backup, "_user", lambda org, email, grants=None: PLAIN(org, email, upload.STUDIO))
            assert _ok(await _read(world, bid))["can_install"] is False
            out.append(await _press(world, bid, seen))
        assert _state(world) == mark
        _ok(await _press(world, bid, seen))
        return out

    assert [got.status_code for got in _run(world, go)] == [403, 403]
    assert _installs(world) == {OPS: _live(world)}


def _workflow(w: Any, name: str, owner: str, *filters: dict[str, Any]) -> None:
    from sqlalchemy import text
    with w.p.admin_engine.begin() as c:
        wid = c.execute(text(
            "INSERT INTO workflows (name, owner_email, organization_id, status) "
            "VALUES (:n, :o, CAST(:a AS uuid), :s) RETURNING id"),
            {"n": name, "o": owner, "a": w.a,
             "s": "draft" if name == "s3d draft" else "published"}).scalar_one()
        for flt in filters:
            c.execute(text(
                "INSERT INTO workflow_triggers (workflow_id, kind, config, organization_id) "
                "VALUES (:w, 'event', CAST(:c AS jsonb), CAST(:a AS uuid))"),
                {"w": wid, "a": w.a, "c": json.dumps(
                    {"source": "studio", "filter": {"package_id": w.pid, **flt}})})


def test_r8_a_start_condition_that_no_record_can_meet_is_stale(world, monkeypatch) -> None:  # noqa: F811
    """S3g. The migration removes `kind`, makes `note` a number, takes the option Approved
    away, makes `pay` sensitive and lets a formula fill `sum`. A workflow with two triggers is
    there once, and the workflow of Ana has no name. Mutation: no ``when`` in ``stale_triggers`` -> red."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", world.a)

    def first(d: dict[str, Any]) -> None:
        _object(d, "invoice")["fields"] += [
            {"key": "kind", "type": "text"}, {"key": "note", "type": "text"}, {"key": "pay", "type": "number"},
            {"key": "sum", "type": "number"}, {"key": "base", "type": "number"},
            {"key": "stage", "type": "select", "options": ["New", "Approved"]}]

    def then(d: dict[str, Any]) -> None:
        obj = _object(d, "invoice")
        obj["fields"] = [f for f in obj["fields"] if f["key"] not in ("kind", "note", "pay", "stage")] + [
            {"key": "note", "type": "number"}, {"key": "pay", "type": "number", "sensitivity": "personal"},
            {"key": "stage", "type": "select", "options": ["New"]}]
        obj["rules"] = [*(obj.get("rules") or []), {
            "name": "total", "kind": "formula", "target": "sum", "rounding": "half_up",
            "expr": {"fn": "add", "args": [{"ref": "base"}, {"ref": "base"}]}}]

    for name, key, value in (("kind", "kind", "x"), ("note", "note", "x"), ("option", "stage", "Approved"),
                             ("pay", "pay", 5), ("same", "stage", "New"), ("sum", "sum", 5)):
        _workflow(world, f"s3d {name}", OWEN, {"object": "invoice", "when": {"field": key, "value": value}})
    gone = {"object": "invoice", "when": {"field": "kind", "value": "x"}}
    _workflow(world, "s3d theirs", ANA, gone, gone)
    _workflow(world, "s3d void", OWEN, {"object": "invoice", "when": None})
    try:
        async def go() -> Any:
            _ok(await _publish(world, await _draft(world, first), None))
            bid = (await _export(world))["backup_id"]
            return _ok(await _publish(world, await _draft(world, then), bid))

        got = _run(world, go)
    finally:
        with world.p.admin_engine.begin() as c:
            from sqlalchemy import text
            c.execute(text("DELETE FROM workflows WHERE name LIKE 's3d %'"))
    assert got["state"] == data_publish.DONE
    assert got["stale_workflows"] == [
        {"object": "invoice", "name": n and f"s3d {n}"}
        for n in ("kind", "note", "option", "pay", "sum", None, "void")]


def test_r8_the_stale_workflows_name_only_my_own(world) -> None:  # noqa: F811
    _workflow(world, "s3d mine", OWEN, {"object": "ticket"})
    _workflow(world, "s3d theirs", ANA, {"object": "ticket"})
    _workflow(world, "s3d timer", OWEN, {"object": "invoice", "op": "breach", "timer": "gone"})
    _workflow(world, "s3d fine", OWEN, {"object": "invoice"})
    _workflow(world, "s3d draft", OWEN, {"object": "ticket"})
    try:
        async def go() -> Any:
            bid = (await _export(world))["backup_id"]
            sha = await _draft(world, lambda d: d.update(
                objects=[o for o in d["objects"] if o["name"] != "ticket"]))
            return _ok(await _publish(world, sha, bid, remove_objects=["ticket"]))

        got = _run(world, go)
    finally:
        with world.p.admin_engine.begin() as c:
            from sqlalchemy import text
            c.execute(text("DELETE FROM workflows WHERE name LIKE 's3d %'"))
    assert got["state"] == data_publish.DONE
    assert got["stale_workflows"] == [
        {"object": "ticket", "name": "s3d mine"}, {"object": "ticket", "name": None},
        {"object": "invoice", "name": "s3d timer"}]
