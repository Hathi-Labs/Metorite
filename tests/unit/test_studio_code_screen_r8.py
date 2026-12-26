"""WS-STU L1b — a viewer reads the screen files of an approved version, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/L1.md``, section L1b, decision D4
(task 4877). Code: the route ``get_screen_files`` of
``gateway/routes/studio/packages.py``, over ``viewer.installed_app``,
``packages_store.screen_paused`` and ``packages_store.approved_screen_files``.
The flag is ``STUDIO_CODE_SCREENS_ORGS`` (``routes/studio/flags.code_screens_allowed``).
No migration.

The world, the people and the route helpers come from
``test_studio_publish_files_r8.py`` (G8b) and ``test_studio_code_approval_r8.py``
(CE-4a). Each statement runs on a phase-4 promoted scratch database as the
non-privileged app role, so FORCE RLS binds.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_code_screen_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Done when (L1b items 3 to 6).**

3. Another org under FORCE RLS, no install and the flag off each give the one
   404 body.
4. A paused org gives 403 ``code_paused``, with no ``code_refusal`` and no
   ``code_off`` in the body.
5. An ``auto`` or ``pending`` installed version gives 403 ``not_approved``.
6. An approved version gives exactly ``files`` and ``files_sha256``. ``files``
   holds only screen paths, and the hash is the stored one. A later live
   version that is not approved does not reach the viewer. A fault of the
   pause read gives 403 ``code_paused``.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from acb_common.db import tenant_session as _tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException, Response
from fastapi.responses import JSONResponse
from gateway import app_requests
from gateway.package_host import store as host_store
from gateway.routes.studio import invoke, packages
from gateway.routes.studio.actions import NOT_FOUND
from gateway.studio import code_right, objects_store
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_code_approval_r8 import MODULES, _approve, _ask, _modules_package
from tests.unit.test_studio_publish_files_r8 import (  # noqa: F401 - fixtures
    TOOL,
    _assert_non_priv,
    _call,
    _create,
    _each,
    _is_http,
    _pause,
    _publish,
    _put,
    _Request,
    _run,
    _sha,
    _store_publish,
    _user,
    _versions,
    world,
)

pytestmark = _DB_GATE

SCREEN = {
    "screens/kiosk/index.tsx": "export default function Kiosk() { return null }\n",
    "screens/kiosk/parts/Tile.tsx": "export const Tile = () => null\n",
}
SCREEN_TWO = {"screens/kiosk/index.tsx": "export default function Kiosk() { return 2 }\n"}


@pytest.fixture
def flags_on(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Both code flags hold both orgs, so only RLS and the rules of the route
    stand between a caller and a screen."""
    both = f"{world.a},{world.b}"
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", both)
    monkeypatch.setattr(get_settings(), "studio_code_screens_orgs", both)


async def _screen_package(owner: Any, files: dict[str, str]) -> str:
    pid = await _create(owner)
    saved = await _put(owner, pid, files)
    assert not isinstance(saved, HTTPException), saved.detail
    published = await _publish(owner, pid, files_based_on=saved["draft_files_sha256"])
    assert not isinstance(published, HTTPException), published.detail
    return pid


async def _org_install(owner: Any, pid: str) -> Any:
    consent = await _call(owner, packages.install_consent, package_id=pid, scope="org")
    assert not isinstance(consent, HTTPException), consent.detail
    body = {"scope": "org", "consent_hash": consent["consent_hash"]}
    return await _call(owner, packages.install_package, package_id=pid,
                       request=_Request(body), response=Response())


async def _approved_and_installed(owner: Any, admin: Any, pid: str) -> None:
    """Ask, approve with the stored hash, then install for the org."""
    asked = await _ask(owner, pid)
    assert not isinstance(asked, HTTPException), asked.detail
    read = await _call(admin, packages.read_approval, package_id=pid, version="1")
    assert not isinstance(read, HTTPException), read.detail
    approved = await _approve(admin, pid, {"files_sha256": read["files_sha256"]})
    assert not isinstance(approved, HTTPException), approved.detail
    installed = await _org_install(owner, pid)
    assert not isinstance(installed, HTTPException), installed.detail


async def _screen(user: Any, pid: str) -> Any:
    return await _call(user, packages.get_screen_files, package_id=pid)


def _is_not_found(got: Any) -> bool:
    return isinstance(got, HTTPException) and got.status_code == 404 and got.detail == NOT_FOUND


# ── 6. An approved version reaches the viewer, and nothing else does ───────


def test_r8_an_approved_version_gives_its_screen_files_and_its_hash(
        world, app_engine, flags_on) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    bob = _user("bob", world.a)

    async def go() -> Any:
        pid = await _modules_package(world, ana, SCREEN)
        await _approved_and_installed(ana, admin, pid)
        return pid, await _screen(bob, pid)

    pid, first = _run(world, go)
    held = {**SCREEN, **MODULES}
    assert not isinstance(first, HTTPException), first.detail
    assert set(first) == {"files", "files_sha256"}
    assert first["files"] == SCREEN, "only the screen paths, never a module file"
    assert first["files_sha256"] == _sha(held) == _versions(world, pid)[0][2]


def test_r8_a_later_live_version_that_is_not_approved_never_reaches_the_viewer(
        world, flags_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    bob = _user("bob", world.a)

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        await _approved_and_installed(ana, admin, pid)
        draft = await _call(ana, packages.get_draft_files, package_id=pid)
        assert not isinstance(draft, HTTPException), draft.detail
        saved = await _put(ana, pid, SCREEN_TWO, based_on=draft["draft_files_sha256"])
        assert not isinstance(saved, HTTPException), saved.detail
        second = await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        assert not isinstance(second, HTTPException), second.detail
        return pid, await _screen(bob, pid)

    pid, got = _run(world, go)
    versions = _versions(world, pid)
    assert [(v[0], v[3]) for v in versions] == [(1, "approved"), (2, "auto")]
    assert not isinstance(got, HTTPException), got.detail
    assert got == {"files": SCREEN, "files_sha256": _sha(SCREEN)}


def test_r8_an_approved_version_with_no_screen_file_gives_the_404(world, flags_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    bob = _user("bob", world.a)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        await _approved_and_installed(ana, admin, pid)
        return await _screen(bob, pid)

    assert _is_not_found(_run(world, go))


def test_r8_a_fault_of_the_pause_read_gives_403_code_paused(
        world, flags_on, monkeypatch) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    bob = _user("bob", world.a)

    async def broken(_db: Any) -> Any:
        raise code_right.CodeSettingCorrupt("the stored value is not an object")

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        await _approved_and_installed(ana, admin, pid)
        monkeypatch.setattr(code_right, "read_setting", broken)
        return await _screen(bob, pid)

    got = _run(world, go)
    assert _is_http(got, 403, "code_paused"), got


# ── 3. The one 404 body ────────────────────────────────────────────────────


def test_r8_another_org_no_install_and_the_flag_off_give_the_one_404(
        world, app_engine, flags_on, monkeypatch) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    bob = _user("bob", world.a)
    outsider = _user("admin", world.b, publish_right=True)

    async def go() -> Any:
        installed = await _screen_package(ana, SCREEN)
        await _approved_and_installed(ana, admin, installed)
        private = await _screen_package(ana, SCREEN)
        got = {
            "other_org": await _screen(outsider, installed),
            "no_install": await _screen(bob, private),
            "no_package": await _screen(bob, "00000000-0000-4000-8000-000000000000"),
        }
        seen = await _screen(bob, installed)
        monkeypatch.setattr(get_settings(), "studio_code_screens_orgs", "")
        got["flag_off"] = await _screen(bob, installed)
        monkeypatch.setattr(get_settings(), "studio_code_screens_orgs", world.b)
        got["flag_of_another_org"] = await _screen(bob, installed)
        monkeypatch.setattr(get_settings(), "studio_code_screens_orgs", world.a)
        monkeypatch.setattr(get_settings(), "package_host_orgs", world.b)
        got["host_off"] = await _screen(bob, installed)
        return seen, got

    seen, got = _run(world, go)
    assert not isinstance(seen, HTTPException), seen.detail
    for key, answer in got.items():
        assert _is_not_found(answer), (key, answer)


# ── 4. A paused org ────────────────────────────────────────────────────────


def test_r8_a_paused_org_gives_403_code_paused_and_names_no_writer_code(
        world, flags_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    bob = _user("bob", world.a)

    async def go() -> Any:
        approved = await _screen_package(ana, SCREEN)
        await _approved_and_installed(ana, admin, approved)
        waiting = await _screen_package(ana, SCREEN)
        await _pause(world)
        return await _screen(bob, approved), await _screen(ana, waiting)

    paused, paused_first = _run(world, go)
    for got in (paused, paused_first):
        assert _is_http(got, 403, "code_paused"), got
        assert got.detail == {"code": "code_paused", "message": packages.ERROR_CODES["code_paused"]}
        assert "code_refusal" not in str(got.detail) and "code_off" not in str(got.detail)


# ── 5. A version that is not approved ──────────────────────────────────────


def test_r8_an_auto_or_pending_installed_version_gives_403_not_approved(
        world, flags_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    bob = _user("bob", world.a)

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        # A viewer sees an install of this version. The org install needs an
        # approval, so Bob gets a private install of his own.
        async with _tenant_session(world.a) as db:
            await host_store.install(
                db, app_id=pid, version=1, scope_subject=bob.email, scope_kind="private",
                installed_by=bob.email, ends_at=None, contributions=())
        auto = await _screen(bob, pid)
        asked = await _ask(ana, pid)
        assert not isinstance(asked, HTTPException), asked.detail
        pending = await _screen(bob, pid)
        # STU-RUN-2 (task 6019): the owner runs their own published version.
        return pid, auto, pending, await _screen(ana, pid)

    pid, auto, pending, owner = _run(world, go)
    assert _versions(world, pid)[0][3] == "pending"
    assert owner == {"files": SCREEN, "files_sha256": _sha(SCREEN)}
    for got in (auto, pending):
        assert _is_http(got, 403, "not_approved"), got
        assert got.detail == {"code": "not_approved",
                              "message": packages.ERROR_CODES["not_approved"]}
        assert "files" not in str(got.detail)


def test_r8_the_store_read_refuses_a_version_that_is_not_approved(world, flags_on) -> None:  # noqa: F811
    """``approved_screen_files`` holds the rule too, so a caller that skips
    the route check still reads no file of an ``auto`` version."""
    from acb_common.db import tenant_session

    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        async with tenant_session(world.a) as db:
            return await store.approved_screen_files(db, pid, 1)

    assert _run(world, go) is None


# Fix round (review P3). Mutation: drop ``is_tool_version(files)`` from
# ``approved_screen_files`` -> this case fails.
def test_r8_an_approved_tool_version_with_screen_paths_gives_no_screen(world, flags_on) -> None:  # noqa: F811
    """A tool version is never a screen, even when it holds ``screens/`` paths
    and its row reads approved. The control version without ``tool.json``
    gives its screen, so the format filter is not what refuses the tool."""
    from acb_common.db import tenant_session
    from sqlalchemy import text

    ana = _user("ana", world.a, publish_right=True)

    async def go() -> tuple[Any, Any]:
        tool = await _create(ana)
        plain = await _create(ana)
        await _store_publish(world.a, ana.email, tool, {**TOOL, **SCREEN})
        await _store_publish(world.a, ana.email, plain, dict(SCREEN))
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_versions SET review_status = 'approved' "
                           "WHERE app_id = ANY(CAST(:ids AS uuid[])) AND version = 1"),
                      {"ids": [tool, plain]})
        async with tenant_session(world.a) as db:
            return (await store.approved_screen_files(db, tool, 1),
                    await store.approved_screen_files(db, plain, 1))

    got_tool, got_plain = _run(world, go)
    assert got_tool is None
    assert got_plain is not None and set(got_plain.files) == set(SCREEN)


# ── STU-L1c D7. A version stores source and no bundle (rule 15) ────────────
#
# Spec: ``ai_studio_rows/L1.md``, section L1c, D7 and audit H9 (task 4878). L1c
# adds no store change. This named fence holds the rule: the draft save takes a
# map of paths, and it refuses each key that is not a ``.ts``, a ``.tsx`` or a
# module path. Mutation (run 2026-12-05): add ``.js`` to
# ``packages_store.FILE_EXTENSIONS`` -> this case fails.

BUNDLE_PATHS = (
    "screens/kiosk/index.js", "screens/kiosk/index.mjs", "screens/kiosk/kit.css",
    "screens/kiosk/index.js.map", "screens/kiosk/index.html", "screens/kiosk/data.json",
    "screens/kiosk/index",
)


def test_a_version_stores_source_and_no_bundle(world, app_engine, flags_on) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    bob = _user("bob", world.a)

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        draft = await _call(ana, packages.get_draft_files, package_id=pid)
        assert not isinstance(draft, HTTPException), draft.detail
        refused = {}
        for path in BUNDLE_PATHS:
            refused[path] = await _put(ana, pid, {**SCREEN, path: "var compiled = 1;\n"},
                                       based_on=draft["draft_files_sha256"])
        after = await _call(ana, packages.get_draft_files, package_id=pid)
        await _approved_and_installed(ana, admin, pid)
        return pid, draft, refused, after, await _screen(bob, pid)

    pid, draft, refused, after, seen = _run(world, go)
    for path, got in refused.items():
        assert isinstance(got, HTTPException) and got.status_code == 422, (path, got)
        assert path not in str(got.detail), "the refusal names the rule, never the path"
    assert not isinstance(after, HTTPException), after.detail
    assert after["draft_files_sha256"] == draft["draft_files_sha256"], "a refused save wrote"
    # The version row holds the source map, and the bundle column is empty.
    with world.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT files, bundle_html FROM app_versions WHERE app_id = CAST(:p AS uuid) "
            "AND version = 1"), {"p": pid}).one()
    assert row[0] == SCREEN and row[1] == ""
    # The viewer read answers exactly the two keys, and each file is a screen path.
    assert not isinstance(seen, HTTPException), seen.detail
    assert set(seen) == {"files", "files_sha256"}
    assert seen["files"] == SCREEN and all(store.is_screen_source(p) for p in seen["files"])


# ── STU-L1c D8. A screen call runs as the viewer (rule 8) ──────────────────
#
# Spec: ``ai_studio_rows/L1.md``, section L1c, D8 (task 4878). L1c adds no
# gateway change. A screen write is a delegated call with ``ask=1`` (the BFF
# signs no proof for it, D1), and the spend names the request. This named fence
# drives the real door (``invoke.invoke_action``) on a package with a ``code``
# view, on two orgs under FORCE RLS, as the non-privileged app role.
#
# Mutation (run 2026-12-05): drop BOTH viewer guards of the door, the
# ``read_only`` branch of ``invoke.refusal_for`` and the ``Package`` check of
# the second check -> case a fails. One guard alone still holds, so case a
# stays green with only one of them dropped.

def _code_manifest(mid: str) -> dict[str, Any]:
    """A package with a ``code`` view, one object with a row rule, a list and a
    create. The role ``staff`` reads the records whose ``assignee`` is the
    member."""
    return {
        "studio": 1, "id": mid, "name": "Kiosk", "purpose": "Log site visits from a screen.",
        "roles": ["staff"],
        "objects": [{
            "name": "visit",
            "fields": [{"key": "site", "type": "text"},
                       {"key": "assignee", "type": "person", "hot": True}],
            "access": [{"role": "staff", "read": {"where": "assignee = $me"}, "write": "all"}],
        }],
        "actions": [{"id": "find", "uses": "object:visit.list"},
                    {"id": "add", "uses": "object:visit.create"}],
        "views": [{"id": "kiosk", "block": "code", "screen": "kiosk"}],
    }


class _DoorRequest:
    """The parts of a request that the door reads: the body, the method, the
    path, the headers (no proof) and the query."""

    def __init__(self, pid: str, action: str, payload: Any, query: dict[str, str]) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path=f"/studio/apps/{pid}/actions/{action}")
        self.query_params = dict(query)
        self.reads = 0

    async def stream(self) -> Any:
        self.reads += 1
        yield self._raw


async def _door(user: Any, pid: str, action: str, payload: Any = None,
                query: dict[str, str] | None = None) -> tuple[int, Any]:
    """The real door with the org of *user* bound and no proof. Answers the
    status and the body, or the detail of a refusal."""
    token = bind_tenant(user.organization_id)
    try:
        got = await invoke.invoke_action(pid, action, user=user,
                                         request=_DoorRequest(pid, action, payload, query or {}))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)
    if isinstance(got, JSONResponse):
        return got.status_code, json.loads(got.body)
    return 200, got


@pytest.fixture
def asks_on(world: Any, flags_on: None, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """The request store holds both orgs, and a member who is not the owner
    gets the role ``staff`` (C8b gives the roles of an install, and until then
    this stands in for it, as in ``test_studio_record_files_r8.py``). The open
    requests of the members of this file are removed after each test."""
    monkeypatch.setattr(get_settings(), "app_requests_orgs", f"{world.a},{world.b}")
    monkeypatch.setattr(invoke, "_row_viewer",
                        lambda member, *_: Viewer(member, roles=frozenset({"staff"})))
    invoke._IN_FLIGHT.clear()
    yield world
    invoke._IN_FLIGHT.clear()
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs WHERE app = 'studio' AND member_email LIKE :e"),
                  {"e": "%" + _user("ana", world.a).email.split(".", 1)[1]})


def _visit_rows(world: Any, pid: str) -> list[dict[str, Any]]:  # noqa: F811
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT r.data, r.updated_by, r.organization_id::text FROM studio_records r "
            "JOIN studio_objects o ON o.id = r.object_id "
            "WHERE o.package_id = CAST(:p AS uuid) ORDER BY r.created_at"), {"p": pid}).all()
    return [{"data": r[0] if isinstance(r[0], dict) else json.loads(r[0]), "by": r[1], "org": r[2]}
            for r in rows]


def _requests(world: Any, email: str) -> int:  # noqa: F811
    with world.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM pm_agent_runs WHERE app = 'studio' AND member_email = :e"),
            {"e": email}).scalar_one())


def test_a_screen_call_runs_as_the_viewer(world, app_engine, asks_on) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    bob = _user("bob", world.a)
    outsider = _user("ana", world.b, publish_right=True)
    card = {"data": {"site": "From the screen", "assignee": ana.email}}

    async def go() -> dict[str, Any]:
        made = await _call(ana, packages.create_package,
                           request=_Request(_code_manifest(f"l1c{uuid.uuid4().hex[:8]}")))
        assert not isinstance(made, HTTPException), made.detail
        pid = str(made["package"]["id"])
        saved = await _put(ana, pid, SCREEN)
        assert not isinstance(saved, HTTPException), saved.detail
        published = await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        assert not isinstance(published, HTTPException), published.detail
        await _approved_and_installed(ana, admin, pid)
        # One record that the row rule gives to Bob, written by the owner.
        async with _tenant_session(world.a) as db:
            obj = await objects_store.get_object_by_name(db, "visit", package_id=pid)
            assert obj is not None
            mine = await objects_store.create_record(
                db, ana.email, obj.id, {"site": "For Bob", "assignee": bob.email},
                package_id=pid, viewer=Viewer(ana.email))
            assert mine is not None
        got: dict[str, Any] = {"pid": pid, "bobs": mine.id, "rows0": len(_visit_rows(world, pid))}
        # a. A viewer's write with ask=1 gets read_only and opens no request.
        got["viewer_ask"] = await _door(bob, pid, "add", card, {"ask": "1"})
        got["viewer_requests"] = _requests(world, bob.email)
        # b. The owner's write with ask=1 gets 202, writes no row and opens one request.
        got["asked"] = await _door(ana, pid, "add", card, {"ask": "1"})
        got["rows_after_ask"] = len(_visit_rows(world, pid))
        got["ana_requests"] = _requests(world, ana.email)
        rid = got["asked"][1]["request_id"]
        # c. A spend before the approve writes nothing.
        got["early"] = await _door(ana, pid, "add", None, {"request_id": rid})
        got["rows_after_early"] = len(_visit_rows(world, pid))
        # f. Another org gets the one 404 body for the read, the ask and the spend.
        got["other_read"] = await _door(outsider, pid, "find", {})
        got["other_ask"] = await _door(outsider, pid, "add", card, {"ask": "1"})
        got["other_spend"] = await _door(outsider, pid, "add", None, {"request_id": rid})
        # d. After the approve, the spend writes one row as the owner. A second writes nothing.
        async with _tenant_session(world.a) as db:
            await app_requests.decide(db, org=world.a, member=ana.email, request_id=rid,
                                      decision="approve", idempotency_key=uuid.uuid4().hex)
        got["spent"] = await _door(ana, pid, "add", None, {"request_id": rid})
        got["rows_after_spend"] = _visit_rows(world, pid)
        got["again"] = await _door(ana, pid, "add", None, {"request_id": rid})
        got["rows_after_again"] = len(_visit_rows(world, pid))
        # e. A read of a viewer returns only the rows that the viewer's row rules give.
        got["viewer_read"] = await _door(bob, pid, "find", {})
        got["owner_read"] = await _door(ana, pid, "find", {})
        return got

    got = _run(world, go)
    status, body = got["viewer_ask"]
    assert (status, body["code"]) == (403, "read_only"), got["viewer_ask"]
    assert got["viewer_requests"] == 0
    status, body = got["asked"]
    assert status == 202 and set(body) == {"state", "request_id", "expires_at"}, got["asked"]
    assert body["state"] == "awaiting"
    assert got["rows_after_ask"] == got["rows0"] == 1 and got["ana_requests"] == 1
    status, body = got["early"]
    assert (status, body["code"]) == (409, "request_awaiting"), got["early"]
    assert got["rows_after_early"] == 1
    for key in ("other_read", "other_ask", "other_spend"):
        assert got[key] == (404, NOT_FOUND), (key, got[key])
    status, body = got["spent"]
    assert status == 200, got["spent"]
    assert body["record"]["data"]["site"] == "From the screen"
    rows = got["rows_after_spend"]
    assert len(rows) == 2
    assert rows[-1] == {"data": card["data"], "by": ana.email, "org": world.a}
    status, body = got["again"]
    assert (status, body["code"]) == (409, "request_spent"), got["again"]
    assert got["rows_after_again"] == 2
    status, body = got["viewer_read"]
    assert status == 200, got["viewer_read"]
    assert [r["id"] for r in body["records"]] == [got["bobs"]], "the row rule of the viewer binds"
    status, body = got["owner_read"]
    assert status == 200 and len(body["records"]) == 2


# ── STU-L1e. A real click on Save stores at once (task 6191) ──────────────
#
# Spec: ``ai_studio_rows/L1.md``, section L1e (owner answer 106acb63). The
# parent page posts a click write with the BFF's direct proof and the query
# key ``click=<uuid>``. These named fences drive the real door
# (``invoke.invoke_action``) on two orgs under FORCE RLS, as the
# non-privileged app role. Redis is an in-memory store behind the real
# tenant wrapper (``acb_common.tenant_redis``), as in
# ``test_public_door_r8.py``.
#
# Mutations run on 2026-12-12, each turned this case red:
#   - ``click_write.refusal`` ignores the flag -> case a.
#   - ``click_write.EXECUTORS`` holds the delete -> case e.
# ``test_studio_click_write.py`` holds the mutations of ``admit`` (nx, the cap, an outage).

from acb_auth import direct_proof  # noqa: E402
from acb_common import tenant_redis  # noqa: E402
from acb_common.tenant_redis import TenantRedis  # noqa: E402
from gateway.routes.studio import click_write  # noqa: E402

from tests.unit._door_clock import hold_door_clock  # noqa: E402
from tests.unit.test_studio_click_write import _Raw  # noqa: E402

CLICK_KEY = "r8-click-direct-key-" + "k" * 30


def _click_manifest(mid: str) -> dict[str, Any]:
    """The kiosk of L1c with an update and a delete too."""
    m = _code_manifest(mid)
    m["actions"] = [*m["actions"], {"id": "edit", "uses": "object:visit.update"},
                    {"id": "drop", "uses": "object:visit.delete"}]
    return m


class _ClickRequest(_DoorRequest):
    """A door request that carries the direct proof of the BFF for *email*."""

    def __init__(self, pid: str, action: str, payload: Any, query: dict[str, str],
                 email: str | None) -> None:
        super().__init__(pid, action, payload, query)
        if email is not None:
            self.headers = {direct_proof.HEADER: direct_proof.sign(
                CLICK_KEY, email, "POST", f"/studio/apps/{pid}/actions/{action}")}


async def _click(user: Any, pid: str, action: str, payload: Any, key: str | None,
                 *, signed: bool = True) -> tuple[int, Any]:
    """The real door with the proof of *user* and the click key *key*."""
    query = {} if key is None else {"click": key}
    token = bind_tenant(user.organization_id)
    try:
        got = await invoke.invoke_action(pid, action, user=user, request=_ClickRequest(
            pid, action, payload, query, user.email if signed else None))
    except HTTPException as exc:
        return exc.status_code, (exc.detail, dict(exc.headers or {}))
    finally:
        release_tenant(token)
    if isinstance(got, JSONResponse):
        return got.status_code, json.loads(got.body)
    return 200, got


def _audits(world: Any, pid: str) -> list[dict[str, Any]]:  # noqa: F811
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) AND kind = 'action' "
            "ORDER BY id"), {"p": pid}).all()
    return [r[0] if isinstance(r[0], dict) else json.loads(r[0]) for r in rows]


@pytest.fixture
def clicks_on(world: Any, flags_on: None, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """The flag holds both orgs, the BFF key signs the proof, and Redis is in memory."""
    monkeypatch.setattr(get_settings(), "studio_orgs", f"{world.a},{world.b}", raising=False)
    monkeypatch.setattr(get_settings(), "studio_screen_click_writes_orgs",
                        f"{world.a},{world.b}", raising=False)
    monkeypatch.setattr(get_settings(), "studio_direct_key", CLICK_KEY)
    monkeypatch.setattr(invoke, "_row_viewer",
                        lambda member, *_: Viewer(member, roles=frozenset({"staff"})))
    raw = _Raw()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(raw))
    invoke._IN_FLIGHT.clear()
    yield SimpleNamespace(world=world, raw=raw)
    invoke._IN_FLIGHT.clear()


def test_a_click_write_runs_once_as_the_member(world, app_engine, clicks_on,  # noqa: F811
                                               monkeypatch) -> None:
    """L1e done-when 1, 2, 3 (server half), 5 (the key) and 6."""
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    bob = _user("bob", world.a)
    outsider = _user("ana", world.b, publish_right=True)
    card = {"data": {"site": "By a click", "assignee": ana.email}}

    async def go() -> dict[str, Any]:
        made = await _call(ana, packages.create_package,
                           request=_Request(_click_manifest(f"l1e{uuid.uuid4().hex[:8]}")))
        assert not isinstance(made, HTTPException), made.detail
        pid = str(made["package"]["id"])
        saved = await _put(ana, pid, SCREEN)
        assert not isinstance(saved, HTTPException), saved.detail
        published = await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        assert not isinstance(published, HTTPException), published.detail
        await _approved_and_installed(ana, admin, pid)
        got: dict[str, Any] = {"pid": pid, "rows0": len(_visit_rows(world, pid))}
        # a. The flag leaves the org out: approval_required, and no row.
        monkeypatch.setattr(get_settings(), "studio_screen_click_writes_orgs", world.b)
        got["off"] = await _click(ana, pid, "add", card, str(uuid.uuid4()))
        got["rows_off"] = len(_visit_rows(world, pid))
        monkeypatch.setattr(get_settings(), "studio_screen_click_writes_orgs", f"{world.a},{world.b}")
        # b. A click write of the owner: one row and one audit row with click: true.
        key = str(uuid.uuid4())
        audits0 = len(_audits(world, pid))
        got["ran"] = await _click(ana, pid, "add", card, key)
        got["rows_ran"] = _visit_rows(world, pid)
        got["audits_ran"] = _audits(world, pid)[audits0:]
        # c. The same key again writes nothing.
        got["again"] = await _click(ana, pid, "add", card, key)
        got["rows_again"] = len(_visit_rows(world, pid))
        rid = got["ran"][1]["record"]["id"] if got["ran"][0] == 200 else None
        # d. An update by a click.
        got["edit"] = await _click(ana, pid, "edit", {"id": rid, "data": {"site": "Edited"}},
                                   str(uuid.uuid4()))
        # e. A delete with a click key: approval_required, and the row stays.
        got["drop"] = await _click(ana, pid, "drop", {"id": rid}, str(uuid.uuid4()))
        got["rows_drop"] = len(_visit_rows(world, pid))
        # f. No proof: approval_required, and no row.
        got["unsigned"] = await _click(ana, pid, "add", card, str(uuid.uuid4()), signed=False)
        # g. A viewer of the install: read_only, before any count or slot.
        slots0 = len(clicks_on.raw.data)
        got["viewer"] = await _click(bob, pid, "add", card, str(uuid.uuid4()))
        got["viewer_slots"] = len(clicks_on.raw.data) - slots0
        # h. Another org: the one 404 body, before any count or slot.
        got["other"] = await _click(outsider, pid, "add", card, str(uuid.uuid4()))
        got["other_slots"] = len(clicks_on.raw.data) - slots0
        # i. A bad key is 422 before any read.
        got["bad"] = await _click(ana, pid, "add", card, "not-a-uuid")
        got["rows_end"] = _visit_rows(world, pid)
        return got

    got = _run(world, go)
    rows0 = got["rows0"]
    status, (detail, _) = got["off"]
    assert (status, detail["code"]) == (403, "approval_required"), got["off"]
    assert got["rows_off"] == rows0
    status, body = got["ran"]
    assert status == 200, got["ran"]
    assert body["record"]["data"]["site"] == "By a click"
    assert len(got["rows_ran"]) == rows0 + 1
    assert got["rows_ran"][-1] == {"data": card["data"], "by": ana.email, "org": world.a}
    ran = [a for a in got["audits_ran"] if a.get("click")]
    assert len(ran) == 1 and ran[0]["outcome"] == "ran" and ran[0]["action"] == "add", got["audits_ran"]
    assert ran[0]["record_id"] == body["record"]["id"]
    assert "click_key" not in json.dumps(got["audits_ran"])
    status, (detail, _) = got["again"]
    assert (status, detail["code"]) == (409, "click_repeated"), got["again"]
    assert got["rows_again"] == rows0 + 1
    status, body = got["edit"]
    assert status == 200 and body["record"]["data"]["site"] == "Edited", got["edit"]
    status, (detail, _) = got["drop"]
    assert (status, detail["code"]) == (403, "approval_required"), got["drop"]
    assert got["rows_drop"] == rows0 + 1
    status, (detail, _) = got["unsigned"]
    assert (status, detail["code"]) == (403, "approval_required"), got["unsigned"]
    status, (detail, _) = got["viewer"]
    assert (status, detail["code"]) == (403, "read_only"), got["viewer"]
    assert got["viewer_slots"] == 0
    status, (detail, _) = got["other"]
    assert (status, detail) == (404, NOT_FOUND), got["other"]
    assert got["other_slots"] == 0
    status, (detail, _) = got["bad"]
    assert (status, detail["code"]) == (422, "bad_click"), got["bad"]
    assert len(got["rows_end"]) == rows0 + 1
    assert [r["data"]["site"] for r in got["rows_end"]][-1] == "Edited"
    for k in clicks_on.raw.data:
        assert k.startswith((f"cc:{world.a}:", f"cc:{world.b}:")), k


def test_the_cap_of_a_member_refuses_a_click_write(world, app_engine, clicks_on,  # noqa: F811
                                                   monkeypatch) -> None:
    """L1e done-when 5 (the cap): past the cap of the member, 429 and no row.
    A write that the cap refused claims no key."""
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a, publish_right=True)
    hold_door_clock(monkeypatch)
    monkeypatch.setattr(click_write, "WINDOWS", (click_write.door_limiter.Window("minute", 60, 1),))
    card = {"data": {"site": "Capped", "assignee": ana.email}}

    async def go() -> dict[str, Any]:
        made = await _call(ana, packages.create_package,
                           request=_Request(_click_manifest(f"l1e{uuid.uuid4().hex[:8]}")))
        assert not isinstance(made, HTTPException), made.detail
        pid = str(made["package"]["id"])
        saved = await _put(ana, pid, SCREEN)
        assert not isinstance(saved, HTTPException), saved.detail
        published = await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        assert not isinstance(published, HTTPException), published.detail
        got: dict[str, Any] = {"rows0": len(_visit_rows(world, pid))}
        got["first"] = await _click(ana, pid, "add", card, str(uuid.uuid4()))
        got["second"] = await _click(ana, pid, "add", card, str(uuid.uuid4()))
        got["rows"] = len(_visit_rows(world, pid))
        return got

    got = _run(world, go)
    assert got["first"][0] == 200, got["first"]
    status, (detail, headers) = got["second"]
    assert (status, detail["code"]) == (429, "click_capped"), got["second"]
    assert int(headers["Retry-After"]) >= 1
    assert got["rows"] == got["rows0"] + 1
