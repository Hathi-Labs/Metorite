"""STU-RUN-2 (task 6019) — a draft never runs on real records, on a real database (R8).

Spec: ``project-docs/specs/ai_studio.md`` §6.3 and §5.5 (owner decision of
2026-12-10). Code: ``studio/reach.live_package`` and its callers (the action
door, the files of a record, the CSV import), ``packages_store.list_live_packages``
(company search), ``packages_store.owner_screen_files`` and the routes
``get_package`` (``?live=1``), ``get_screen_files`` and ``get_version`` of
``routes/studio/packages.py``. No migration and no flag.

Before this slice, the door read the DRAFT manifest for the owner, and the page
of the owner drew the DRAFT files. So a file save alone ran on the real records
of the owner (the review of PR 4257, P2-1).

The world: Ana owns one app. Version 1 is published, approved and installed for
the org, so Bob reads it. The draft is another app: another screen, other
actions, one action id that points at a delete, and one more table.

The people and the route helpers come from ``test_studio_publish_files_r8.py``
(G8b) and ``test_studio_code_screen_r8.py`` (L1b). Each statement runs on a
phase-4 promoted scratch database as the non-privileged app role, so FORCE RLS
binds.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_draft_live_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** Each result was run on 2026-12-10.

* M1. ``invoke._check``: keep ``package = owned`` for the owner. The four door
  tests go red.
* M2. ``packages_store._OWNER_SCREEN_SQL``: read ``a.draft_files``.
  ``test_r8_the_owner_gets_only_the_published_files`` goes red.
* M3. ``packages._live_package``: answer None. The same test and the test of the
  hashes go red.
* M4. ``reach.live_package``: answer *owned* with no version.
  ``test_r8_an_app_with_no_published_version_runs_nothing`` goes red.
* M5. ``files._runs``: answer ``reached.owned``.
  ``test_r8_a_draft_declaration_opens_no_other_door`` goes red.
* M6. ``csv_import._owned_object``: ask ``package.manifest``. The same test.
* M7. ``search._candidates``: read ``list_packages``. The same test.
* M8. ``packages_store._OWNER_SCREEN_SQL``: drop ``a.owner_email = :m``.
  ``test_r8_another_member_and_another_org_get_nothing`` goes red.
* M9. ``packages_store.owner_screen_files``: drop the ``rejected`` check.
  ``test_r8_a_paused_or_rejected_version_does_not_run`` goes red.
* M10. ``invoke._draft_read``: answer True for each source.
  ``test_r8_a_preview_of_a_draft_action_reaches_no_record`` goes red.
* M11. ``packages._owner_screen``: drop the paused check.
  ``test_r8_a_paused_or_rejected_version_does_not_run`` goes red.
* M12. ``packages._owner_screen``: drop the pause of the org. The same test.
* M13. ``packages_store._LIVE_LIST_SQL``: drop ``a.owner_email = :m``.
  ``test_r8_another_member_and_another_org_get_nothing`` goes red.
* M14. ``files._read``: take the file fields of the owner from the draft
  manifest. ``test_r8_a_file_of_the_published_version_opens`` goes red.
* M15. ``files._runs``: answer ``reached.owned``, as M5. The same test.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException
from gateway.package_host.viewer import InstalledApp
from gateway.routes.studio import csv_import, files, invoke, packages
from gateway.routes.studio.actions import NOT_FOUND
from gateway.studio import files_store, objects_store, search
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_code_screen_r8 import (  # noqa: F401 - fixtures
    _approved_and_installed,
    _door,
    _screen,
    flags_on,
)
from tests.unit.test_studio_publish_files_r8 import (  # noqa: F401 - fixtures
    _assert_non_priv,
    _call,
    _each,
    _is_http,
    _pause,
    _publish,
    _put,
    _Request,
    _run,
    _sha,
    _user,
    world,
)

pytestmark = _DB_GATE

LIVE_FILES = {"screens/kiosk/index.tsx": "export default function Kiosk() { return 'live' }\n"}
DRAFT_FILES = {
    "screens/kiosk/index.tsx": "export default function Kiosk() { return 'draft' }\n",
    "screens/Secret.tsx": "export default function Secret() { return 'draft only' }\n",
}


async def go_live(db: Any, member: str, package_id: str, *,
                  files: dict[str, str] | None = None) -> int:
    """Publish the stored draft manifest of *package_id* of *member* as it is,
    with *files*, and answer the version number. *db* is a ``tenant_session``
    of the org of the package.

    The other suites use it: each real door runs the published version, so a
    suite that makes a package through the store must put it live first.
    ``packages_store.publish_version`` checks the manifest against the catalog,
    and some suites hold a manifest that it refuses on purpose. So this helper
    writes the row with the statements of the store, and it runs no check."""
    package = await store.get_package(db, member, package_id)
    assert package is not None, "go_live: the member owns no such package"
    encoded = json.dumps(package.manifest)
    held = None if files is None else json.dumps(files, sort_keys=True)
    row = (await db.execute(text(store._VERSION_INSERT_SQL), {
        "id": package_id, "manifest": encoded, "notes": "", "m": member.strip().lower(),
        "sha": hashlib.sha256(encoded.encode()).hexdigest(), "files": held,
        "files_sha": None if held is None else hashlib.sha256(held.encode()).hexdigest(),
        "rev": None, "prepared": None})).first()
    version = int(row[1])
    await db.execute(text(store._PUBLISH_POINT_SQL), {
        "m": member.strip().lower(), "id": package_id, "v": version})
    return version


def _live_manifest(mid: str) -> dict[str, Any]:
    """Version 1: one table, a read and a create, and one screen."""
    return {
        "studio": 1, "id": mid, "name": "Kiosk", "purpose": "Log site visits.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:visit.list"},
                    {"id": "add", "uses": "object:visit.create"}],
        "views": [{"id": "kiosk", "block": "code", "screen": "kiosk"}],
    }


def _draft_manifest(mid: str) -> dict[str, Any]:
    """The draft: ``find`` now deletes, ``wipe`` and ``attach`` are new, one more
    table and one more field exist, and company search opens on the table."""
    return {
        "studio": 1, "id": mid, "name": "Kiosk", "purpose": "Log site visits, and more.",
        "objects": [
            {"name": "visit", "fields": [{"key": "site", "type": "text"},
                                         {"key": "photo", "type": "file"}]},
            {"name": "toy", "fields": [{"key": "title", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:visit.delete"},
                    {"id": "see", "uses": "object:visit.list"},
                    {"id": "wipe", "uses": "object:visit.delete"},
                    {"id": "change", "uses": "object:visit.update"},
                    {"id": "make_toy", "uses": "object:toy.create"}],
        "views": [{"id": "secret", "block": "code", "screen": "secret"}],
        "shell": {"search": ["visit"]},
    }


async def _publish_now(owner: Any, pid: str) -> int:
    """Publish the stored draft, with the hash of its files, as the IDE does."""
    read = await _call(owner, packages.get_draft_files, package_id=pid)
    assert not isinstance(read, HTTPException), read.detail
    body = {} if read["draft_files_sha256"] is None else {
        "files_based_on": read["draft_files_sha256"]}
    done = await _publish(owner, pid, **body)
    assert not isinstance(done, HTTPException), done.detail
    return int(done["version"]["version"])


async def _save_draft(owner: Any, pid: str, manifest: dict[str, Any],
                      draft_files: dict[str, str] | None = None) -> None:
    """A save of the draft: the manifest, and then the files."""
    saved = await _call(owner, packages.save_draft, package_id=pid, request=_Request(manifest))
    assert not isinstance(saved, HTTPException), saved.detail
    if draft_files is not None:
        read = await _call(owner, packages.get_draft_files, package_id=pid)
        put = await _put(owner, pid, draft_files, based_on=read["draft_files_sha256"])
        assert not isinstance(put, HTTPException), put.detail


async def _live_app(ana: Any, admin: Any) -> SimpleNamespace:
    """The app of the module header: version 1 for the org, one record, and a
    draft that nobody published."""
    mid = f"dl{uuid.uuid4().hex[:8]}"
    made = await _call(ana, packages.create_package, request=_Request(_live_manifest(mid)))
    assert not isinstance(made, HTTPException), made.detail
    pid = str(made["package"]["id"])
    put = await _put(ana, pid, LIVE_FILES)
    assert not isinstance(put, HTTPException), put.detail
    assert await _publish_now(ana, pid) == 1
    await _approved_and_installed(ana, admin, pid)
    async with tenant_session(ana.organization_id) as db:
        obj = await objects_store.get_object_by_name(db, "visit", package_id=pid)
        assert obj is not None
        rec = await objects_store.create_record(db, ana.email, obj.id, {"site": "Plant 4"},
                                                package_id=pid, viewer=Viewer(ana.email))
        assert rec is not None
    await _save_draft(ana, pid, _draft_manifest(mid), DRAFT_FILES)
    return SimpleNamespace(pid=pid, mid=mid, rec=rec.id)


def _people(world: Any) -> SimpleNamespace:  # noqa: F811
    return SimpleNamespace(
        ana=_user("ana", world.a, publish_right=True),
        admin=_user("admin", world.a, publish_right=True),
        bob=_user("bob", world.a),
        outsider=_user("ana", world.b, publish_right=True))


def _records(world: Any, pid: str) -> list[str]:  # noqa: F811
    """The ids of the records of the app that are there, read past RLS."""
    with world.p.admin_engine.connect() as c:
        return [str(r[0]) for r in c.execute(text(
            "SELECT r.id FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
            "WHERE o.package_id = CAST(:p AS uuid) "
            "ORDER BY r.created_at"), {"p": pid}).all()]


def _set_review(world: Any, pid: str, version: int, state: str) -> None:  # noqa: F811
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_versions SET review_status = :s "
                       "WHERE app_id = CAST(:p AS uuid) AND version = :v"),
                  {"s": state, "p": pid, "v": version})


@pytest.fixture
def direct(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each call is a DIRECT call of a member, as the proof of the BFF makes it.
    So a write action that opens RUNS: nothing but the declaration stands
    between a draft action and the record."""
    monkeypatch.setattr(invoke, "_is_direct", lambda request, user: True)


# ── The action door ────────────────────────────────────────────────────────


def test_r8_an_action_of_the_draft_never_runs(world, app_engine, flags_on, direct) -> None:  # noqa: F811
    """The owner in Live runs the actions of the published version. A draft
    action is refused, and a draft that re-points a live id at a delete changes
    nothing. A member who is not the owner is unchanged."""
    _assert_non_priv(app_engine)
    who = _people(world)

    async def go() -> dict[str, Any]:
        app = await _live_app(who.ana, who.admin)
        got: dict[str, Any] = {"app": app}
        got["wipe"] = await _door(who.ana, app.pid, "wipe", {"id": app.rec})
        got["change"] = await _door(who.ana, app.pid, "change",
                                    {"id": app.rec, "data": {"site": "Gone"}})
        got["see"] = await _door(who.ana, app.pid, "see", {})
        got["toy"] = await _door(who.ana, app.pid, "make_toy", {"data": {"title": "Ball"}})
        # `find` is a list in version 1, and a delete in the draft.
        got["repointed"] = await _door(who.ana, app.pid, "find", {"id": app.rec})
        got["read"] = await _door(who.ana, app.pid, "find", {})
        got["bob"] = await _door(who.bob, app.pid, "find", {})
        # The request cannot name a version.
        got["named"] = await _door(who.ana, app.pid, "wipe", {"id": app.rec},
                                   {"version": "2", "live": "0", "draft": "1"})
        # A write of the published version still runs, as the owner.
        got["add"] = await _door(who.ana, app.pid, "add", {"data": {"site": "Plant 5"}})
        return got

    got = _run(world, go)
    for key in ("wipe", "change", "see", "toy", "named"):
        status, body = got[key]
        assert (status, body["code"]) == (403, "not_declared"), (key, got[key])
        assert body["message"] == invoke.DRAFT_ONLY_TEXT, key
    assert got["repointed"][0] == 422, "a list body has no id, so the delete of the draft ran"
    for key in ("read", "bob"):
        status, body = got[key]
        assert status == 200 and [r["id"] for r in body["records"]] == [got["app"].rec], key
    assert got["add"][0] == 200, got["add"]
    assert len(_records(world, got["app"].pid)) == 2, "no draft action touched a record"


def test_r8_a_publish_opens_the_action_and_a_rollback_closes_it(
        world, flags_on, direct) -> None:  # noqa: F811
    who = _people(world)

    async def go() -> dict[str, Any]:
        app = await _live_app(who.ana, who.admin)
        got: dict[str, Any] = {"app": app}
        got["before"] = await _door(who.ana, app.pid, "see", {})
        assert await _publish_now(who.ana, app.pid) == 2
        got["after"] = await _door(who.ana, app.pid, "see", {})
        got["old"] = await _door(who.ana, app.pid, "add", {"data": {"site": "x"}})
        async with tenant_session(world.a) as db:
            back = await store.rollback(db, who.ana.email, app.pid, 1, catalog={},
                                        author=store.member_author(who.ana.email),
                                        studio_held=True)
            assert back is not None and back.version == 3
        got["rolled"] = await _door(who.ana, app.pid, "see", {})
        got["again"] = await _door(who.ana, app.pid, "add", {"data": {"site": "Plant 6"}})
        return got

    got = _run(world, go)
    assert got["before"][0] == 403 and got["after"][0] == 200, (got["before"], got["after"])
    assert got["rolled"][0] == 403 and got["again"][0] == 200, (got["rolled"], got["again"])
    # Version 2 dropped the action `add`, so a publish closes it too.
    assert (got["old"][0], got["old"][1]["code"]) == (403, "not_declared"), got["old"]


def test_r8_a_preview_of_a_draft_action_reaches_no_record(
        world, flags_on, direct) -> None:  # noqa: F811
    """``preview=1`` runs a write in a SAVEPOINT that rolls back, and it returns
    the record. So it takes the published version too."""
    who = _people(world)

    async def go() -> dict[str, Any]:
        app = await _live_app(who.ana, who.admin)
        return {"app": app,
                "wipe": await _door(who.ana, app.pid, "wipe", {"id": app.rec}, {"preview": "1"}),
                "see": await _door(who.ana, app.pid, "see", {}, {"preview": "1"}),
                "add": await _door(who.ana, app.pid, "add", {"data": {"site": "Plant 9"}},
                                   {"preview": "1"})}

    got = _run(world, go)
    for key in ("wipe", "see"):
        status, body = got[key]
        assert (status, body["code"]) == (403, "not_declared"), (key, got[key])
    assert got["add"][0] == 200 and got["add"][1]["preview"] is True, got["add"]
    assert _records(world, got["app"].pid) == [got["app"].rec]


def test_r8_an_app_with_no_published_version_runs_nothing(
        world, flags_on, direct) -> None:  # noqa: F811
    who = _people(world)

    async def go() -> dict[str, Any]:
        mid = f"dl{uuid.uuid4().hex[:8]}"
        made = await _call(who.ana, packages.create_package,
                           request=_Request(_live_manifest(mid)))
        pid = str(made["package"]["id"])
        await _put(who.ana, pid, LIVE_FILES)
        return {"find": await _door(who.ana, pid, "find", {}),
                "add": await _door(who.ana, pid, "add", {"data": {"site": "x"}}),
                "screen": await _screen(who.ana, pid),
                "read": await _call(who.ana, packages.get_package, package_id=pid, live="1")}

    got = _run(world, go)
    for key in ("find", "add"):
        status, body = got[key]
        assert (status, body["code"]) == (409, "not_published"), got[key]
        assert body["message"] == invoke.NOT_PUBLISHED_TEXT
    assert _is_http(got["screen"], 404) if not isinstance(got["screen"], HTTPException) \
        else got["screen"].status_code == 404
    package = got["read"]["package"]
    assert package["live_version"] is None and "live" not in package


# ── The other doors that a declaration opens ───────────────────────────────


def test_r8_a_draft_declaration_opens_no_other_door(
        world, flags_on, monkeypatch) -> None:  # noqa: F811
    """The upload of a file, the CSV import, company search and the write of a
    workflow each read the published version for the owner."""
    who = _people(world)
    org = world.a
    monkeypatch.setattr(get_settings(), "studio_search_orgs", org, raising=False)

    async def go() -> dict[str, Any]:
        app = await _live_app(who.ana, who.admin)
        got: dict[str, Any] = {"app": app}

        async def doors() -> dict[str, Any]:
            out: dict[str, Any] = {}
            async with tenant_session(org) as db:
                up = files._Upload(org=org, member=who.ana.email, package_id=app.pid,
                                   object_name="visit", field="photo", name="a.png")
                fail, _obj = await files._may_upload(db, who.ana, up)
                out["upload"] = None if fail is None else (
                    fail.reason, getattr(fail.error, "status_code", None))
                try:
                    await csv_import._owned_object(db, who.ana, app.pid, "visit", write=True)
                    out["csv"] = "open"
                except HTTPException as exc:
                    out["csv"] = exc.detail["code"]
                found = await search._candidates(db, who.ana.email, org)
                out["search"] = [str(p.id) for p, _viewer in found if str(p.id) == app.pid]
                plan = await invoke.plan_workflow_write(
                    db, member=who.ana.email, package_id=app.pid, action="make_toy",
                    data={"title": "Ball"}, record_id=None)
                out["workflow"] = None if plan is None else plan.op
                live = await invoke.plan_workflow_write(
                    db, member=who.ana.email, package_id=app.pid, action="add",
                    data={"site": "x"}, record_id=None)
                out["workflow_live"] = None if live is None else live.op
            return out

        # Version 1 declares a create, so the upload stops at the field and the import opens.
        got["live"] = await doors()
        # A version with no create and no update: the draft holds both, and neither opens.
        bare = _live_manifest(app.mid)
        bare["actions"] = bare["actions"][:1]
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_versions SET manifest = CAST(:m AS jsonb) "
                           "WHERE app_id = CAST(:p AS uuid) AND version = 1"),
                      {"m": json.dumps(bare), "p": app.pid})
        got["bare"] = await doors()
        return got

    got = _run(world, go)
    live, bare = got["live"], got["bare"]
    assert live["upload"] == ("field_invalid", 422), "version 1 has no field `photo`"
    assert live["csv"] == "open"
    assert live["search"] == [], "only the draft opens company search"
    assert (live["workflow"], live["workflow_live"]) == (None, "create")
    assert bare["upload"] == ("not_declared", 403), bare
    assert bare["csv"] == "not_declared"
    assert bare["workflow_live"] is None


def test_r8_a_file_of_the_published_version_opens(world, flags_on) -> None:  # noqa: F811
    """The owner opens a file of a record of the published version, while the
    draft has dropped the field and the read of the table. The draft changes
    nothing, and its publish is refused, so the file stays open. With no
    published version, no file opens for the owner."""
    who = _people(world)
    pdf = b"%PDF-1.4\n\x00\xff live \x80\n%%EOF"

    async def go() -> dict[str, Any]:
        mid = f"dl{uuid.uuid4().hex[:8]}"
        live = _live_manifest(mid)
        live["objects"][0]["fields"].append({"key": "paper", "type": "file"})
        live["actions"] = [{"id": "open", "uses": "object:visit.get"},
                           {"id": "add", "uses": "object:visit.create"}]
        made = await _call(who.ana, packages.create_package, request=_Request(live))
        assert not isinstance(made, HTTPException), made.detail
        pid = str(made["package"]["id"])
        put = await _put(who.ana, pid, LIVE_FILES)
        assert not isinstance(put, HTTPException), put.detail
        assert await _publish_now(who.ana, pid) == 1
        async with tenant_session(world.a) as db:
            obj = await objects_store.get_object_by_name(db, "visit", package_id=pid)
            rec = await objects_store.create_record(
                db, who.ana.email, obj.id, {"site": "Plant 4"}, package_id=pid,
                viewer=Viewer(who.ana.email))
            fid = await files_store.put_file(
                db, who.ana.email, package_id=pid, object_id=obj.id, record_id=rec.id,
                field_key="paper", name="Paper.pdf", mime="application/pdf", content=pdf,
                app_version=1)
            assert await objects_store.update_record(
                db, who.ana.email, obj.id, rec.id, {"paper": {"id": fid}}, package_id=pid,
                viewer=Viewer(who.ana.email)) is not None

        async def read(user: Any) -> Any:
            return await _call(user, files.get_record_file, package_id=pid, object_name="visit",
                               record_id=rec.id, file_id=fid)

        got: dict[str, Any] = {"before": await read(who.ana)}
        # The draft drops the field, and the action that reads a record.
        draft = _live_manifest(mid)
        draft["actions"] = [{"id": "add", "uses": "object:visit.create"}]
        await _save_draft(who.ana, pid, draft)
        got["drafted"] = await read(who.ana)
        got["bob"], got["outsider"] = await read(who.bob), await read(who.outsider)
        got["publish"] = await _publish(who.ana, pid, files_based_on=_sha(LIVE_FILES))
        got["refused"] = await read(who.ana)
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE apps SET live_version = NULL WHERE id = CAST(:p AS uuid)"),
                      {"p": pid})
        got["no_version"] = await read(who.ana)
        return got

    got = _run(world, go)
    assert _is_http(got["publish"], 409, "objects_out_of_sync"), got["publish"]
    for step in ("before", "drafted", "refused"):
        assert not isinstance(got[step], HTTPException), (step, got[step])
        assert bytes(got[step].body) == pdf, step
    # Bob has no install, and Ana of the other org is not the owner.
    for step in ("bob", "outsider", "no_version"):
        assert isinstance(got[step], HTTPException), (step, got[step])
        assert got[step].status_code == 404, step


# ── What the owner reads in Live ───────────────────────────────────────────


def test_r8_the_owner_gets_only_the_published_files(world, app_engine, flags_on) -> None:  # noqa: F811
    """``?live=1`` and ``/screen`` give the owner the manifest, the tables and
    the files of version 1. Bob, who is not the owner, reads what he read."""
    _assert_non_priv(app_engine)
    who = _people(world)

    async def go() -> dict[str, Any]:
        app = await _live_app(who.ana, who.admin)

        async def read(user: Any, live: str | None) -> Any:
            return await _call(user, packages.get_package, package_id=app.pid, live=live)

        return {
            "app": app, "draft": await read(who.ana, None), "live": await read(who.ana, "1"),
            # The query picks no version: any other value reads the draft, for the IDE.
            "other": await read(who.ana, "2"),
            "bob": await read(who.bob, None), "bob_live": await read(who.bob, "1"),
            "screen": await _screen(who.ana, app.pid), "bob_screen": await _screen(who.bob, app.pid),
            "draft_files": await _call(who.ana, packages.get_draft_files, package_id=app.pid),
        }

    got = _run(world, go)
    live, draft = got["live"], got["draft"]
    package = live["package"]
    assert package["live"] is True and package["access"] == "owner"
    assert (package["version"], package["live_version"]) == (1, 1)
    assert [a["id"] for a in package["manifest"]["actions"]] == ["find", "add"]
    assert [o["name"] for o in live["objects"]] == ["visit"]
    assert [f["key"] for o in live["objects"] for f in o["fields"]] == ["site"]
    assert package["files_sha256"] == _sha(LIVE_FILES)
    for mark in ("wipe", "toy", "secret", "photo"):
        assert mark not in str(live), f"the draft leaks `{mark}` into the live answer"
        assert mark in str(draft["package"]["manifest"]), "the draft read is the draft"
    assert got["other"] == draft and "live" not in draft["package"]

    assert got["screen"] == {"files": LIVE_FILES, "files_sha256": _sha(LIVE_FILES)}
    assert got["bob_screen"] == got["screen"]
    assert got["draft_files"]["files"] == DRAFT_FILES, "the IDE still reads the draft"
    assert got["bob"] == got["bob_live"] and got["bob"]["package"]["access"] == "viewer"


def test_r8_another_member_and_another_org_get_nothing(world, flags_on, direct) -> None:  # noqa: F811
    """Another organization gets the one 404 on each route. A member who does not
    own the app gets no file from the read of the owner."""
    who = _people(world)

    async def go() -> dict[str, Any]:
        app = await _live_app(who.ana, who.admin)
        got: dict[str, Any] = {
            "read": await _call(who.outsider, packages.get_package, package_id=app.pid, live="1"),
            "screen": await _screen(who.outsider, app.pid),
            "version": await _call(who.outsider, packages.get_version, package_id=app.pid,
                                   version="1")}
        got["door"] = await _door(who.outsider, app.pid, "find", {})
        async with tenant_session(world.a) as db:
            got["bob_store"] = await store.owner_screen_files(db, who.bob.email, app.pid)
            got["bob_list"] = [p.id for p in await store.list_live_packages(db, who.bob.email)]
            got["ana_list"] = [p.id for p in await store.list_live_packages(db, who.ana.email)]
        async with tenant_session(world.b) as db:
            # The same address in org B: the bound org decides.
            got["b_store"] = await store.owner_screen_files(db, who.ana.email, app.pid)
            got["b_list"] = [p.id for p in await store.list_live_packages(db, who.ana.email)]
        return {**got, "pid": app.pid}

    got = _run(world, go)
    for key in ("read", "screen", "version"):
        answer = got[key]
        assert isinstance(answer, HTTPException) and answer.status_code == 404, (key, answer)
    assert got["door"] == (404, NOT_FOUND)
    assert got["bob_store"] is None and got["b_store"] is None
    assert got["pid"] in got["ana_list"]
    assert got["pid"] not in got["bob_list"] and got["pid"] not in got["b_list"]


def test_r8_a_paused_or_rejected_version_does_not_run(world, flags_on, direct) -> None:  # noqa: F811
    """A version that a member cannot run does not run for the owner either: an
    admin paused the app, an admin rejected the version, or the org paused code."""
    who = _people(world)

    async def go() -> dict[str, Any]:
        app = await _live_app(who.ana, who.admin)
        got: dict[str, Any] = {"pid": app.pid}
        _set_review(world, app.pid, 1, "rejected")
        got["rejected"] = (await _screen(who.ana, app.pid), await _screen(who.bob, app.pid))
        _set_review(world, app.pid, 1, "approved")
        got["approved"] = await _screen(who.ana, app.pid)
        async with tenant_session(world.a) as db:
            assert await store.pause_package(db, who.ana.email, app.pid) is not None
        got["paused_screen"] = await _screen(who.ana, app.pid)
        got["paused_door"] = await _door(who.ana, app.pid, "find", {})
        got["paused_bob"] = await _screen(who.bob, app.pid)
        async with tenant_session(world.a) as db:
            got["paused_store"] = await store.owner_screen_files(db, who.ana.email, app.pid)
            assert await store.resume_package(db, who.ana.email, app.pid) is not None
        got["resumed"] = await _screen(who.ana, app.pid)
        await _pause(world)
        got["code_paused"] = (await _screen(who.ana, app.pid), await _screen(who.bob, app.pid))
        return got

    got = _run(world, go)
    for answer in got["rejected"]:
        assert _is_http(answer, 403, "not_approved"), answer
    assert not isinstance(got["approved"], HTTPException) and not isinstance(
        got["resumed"], HTTPException)
    assert _is_http(got["paused_screen"], 423, "package_paused"), got["paused_screen"]
    assert got["paused_door"][0] == 423, got["paused_door"]
    assert isinstance(got["paused_bob"], HTTPException) and got["paused_bob"].status_code == 404
    assert got["paused_store"] is None
    for answer in got["code_paused"]:
        assert _is_http(answer, 403, "code_paused"), answer


# ── The hashes that the switch compares ────────────────────────────────────


def test_r8_the_hashes_say_when_the_draft_differs(world, flags_on) -> None:  # noqa: F811
    """The Studio IDE compares the two hashes of the draft with the two hashes
    of the live version (``lib/studio/draftLive.ts``). They are equal right
    after a publish and after a rollback, also with no files. A save of the
    manifest moves one, and a save of a file moves the other."""
    who = _people(world)

    async def go() -> dict[str, Any]:
        mid = f"dl{uuid.uuid4().hex[:8]}"
        made = await _call(who.ana, packages.create_package,
                           request=_Request(_live_manifest(mid)))
        pid = str(made["package"]["id"])

        async def same() -> tuple[bool, bool]:
            draft = await _call(who.ana, packages.get_package, package_id=pid)
            held = await _call(who.ana, packages.get_draft_files, package_id=pid)
            version = await _call(who.ana, packages.get_version, package_id=pid,
                                  version=str(draft["package"]["live_version"]))
            live = await _call(who.ana, packages.get_package, package_id=pid, live="1")
            assert live["package"]["manifest_hash"] == version["manifest_hash"]
            assert live["package"]["files_sha256"] == version["files_sha256"]
            return (draft["package"]["manifest_hash"] == version["manifest_hash"],
                    held["draft_files_sha256"] == version["files_sha256"])

        got: dict[str, Any] = {}
        assert await _publish_now(who.ana, pid) == 1
        got["no_files"] = await same()
        await _put(who.ana, pid, LIVE_FILES)
        got["first_file"] = await same()
        await _publish_now(who.ana, pid)
        got["published"] = await same()
        await _save_draft(who.ana, pid, _draft_manifest(mid))
        got["manifest"] = await same()
        read = await _call(who.ana, packages.get_draft_files, package_id=pid)
        await _put(who.ana, pid, DRAFT_FILES, based_on=read["draft_files_sha256"])
        got["both"] = await same()
        async with tenant_session(world.a) as db:
            assert await store.rollback(db, who.ana.email, pid, 1, catalog={},
                                        author=store.member_author(who.ana.email),
                                        studio_held=True) is not None
        got["rolled"] = await same()
        return got

    got = _run(world, go)
    assert got["no_files"] == (True, True)
    assert got["first_file"] == (True, False)
    assert got["published"] == (True, True)
    assert got["manifest"] == (False, True)
    assert got["both"] == (False, False)
    assert got["rolled"] == (True, True)


def test_r8_the_record_tools_of_mira_read_the_published_version(world, flags_on) -> None:  # noqa: F811
    """The record tools take each action id from ``?live=1``, because the door
    runs that version. An action that only the draft holds gets the sentence
    that says to publish, and not only to add an action (task 6019)."""
    from acb_skills import studio_tools as st

    who = _people(world)

    async def go() -> Any:
        app = await _live_app(who.ana, who.admin)
        assert st._run_path(app.pid) == f"/studio/packages/{app.pid}?live=1"
        return await _call(who.ana, packages.get_package, package_id=app.pid, live="1")

    body = _run(world, go)
    reply = SimpleNamespace(ok=True, status=200, data=json.loads(json.dumps(body, default=str)))
    assert st._declared_actions(reply) == [
        {"id": "find", "uses": "object:visit.list"}, {"id": "add", "uses": "object:visit.create"}]
    assert st._write_target(reply, "", "create", "visit", ask=True, data={"site": "x"}) == (
        "add", None)
    refused = st._write_target(reply, "", "delete", "visit", ask=True, data=None)
    assert isinstance(refused, str) and "publish the app first" in refused
    named = st._write_target(reply, "wipe", "delete", "visit", ask=True, data=None)
    assert isinstance(named, str) and "publish the app first" in named
    assert st._fields_problem(reply, "visit", "create", {"data": {"site": "x"}}) is None
    assert "photo" in str(st._fields_problem(reply, "visit", "create", {"data": {"photo": "x"}}))


def test_r8_the_owner_stays_the_owner(world, flags_on) -> None:  # noqa: F811
    """The owner runs the published manifest as a ``Package``, never as the
    ``InstalledApp`` of a viewer, so the owner keeps the writes of an owner."""
    from gateway.studio.reach import live_package

    who = _people(world)

    async def go() -> Any:
        app = await _live_app(who.ana, who.admin)
        async with tenant_session(world.a) as db:
            owned = await store.get_package(db, who.ana.email, app.pid)
            assert owned is not None
            return owned, await live_package(db, owned)

    owned, live = _run(world, go)
    assert isinstance(live, store.Package) and not isinstance(live, InstalledApp)
    assert live.owner_email == owned.owner_email and live.paused_at is None
    assert [a["id"] for a in live.manifest["actions"]] == ["find", "add"]
    assert "wipe" in [a["id"] for a in owned.manifest["actions"]]
