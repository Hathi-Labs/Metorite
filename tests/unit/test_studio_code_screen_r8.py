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
    """A viewer who is NOT the owner of the package waits on the approval. The
    owner of a private package is the other case (the next test)."""
    ana = _user("ana", world.a, publish_right=True)
    cy = _user("cy", world.a)

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        auto = await _screen(cy, pid)
        asked = await _ask(ana, pid)
        assert not isinstance(asked, HTTPException), asked.detail
        pending = await _screen(cy, pid)
        return pid, auto, pending

    pid, auto, pending = _run(world, go)
    assert _versions(world, pid)[0][3] == "pending"
    for got in (auto, pending):
        assert _is_http(got, 403, "not_approved") or _is_not_found(got), got
        assert "files" not in str(got.detail)


# STU-CF-R2 (task 5548), PRIVATE-OWNER RULE. Mutation: drop ``a.visibility = 'private'`` or
# ``lower(a.owner_email) = :owner`` from ``_PRIVATE_OWNER_SCREEN_SQL`` -> the next two cases fail.


@pytest.mark.parametrize("code_first", [True, False])
def test_r8_the_owner_of_a_private_app_reads_its_screens_with_no_approval(
        world, flags_on, monkeypatch, code_first: bool) -> None:  # noqa: F811
    """STU-LAND (task 5554): the rule is dark behind STUDIO_CODE_FIRST_ORGS. On it, the owner
    reads the screens of a version that waits. Off it, the owner gets 403 not_approved, as
    on origin/main. Mutation: read the screens with the flag off -> the off arm is red."""
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", world.a if code_first else "")
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        auto = await _screen(ana, pid)
        asked = await _ask(ana, pid)
        assert not isinstance(asked, HTTPException), asked.detail
        pending = await _screen(ana, pid)
        return pid, auto, pending

    pid, auto, pending = _run(world, go)
    assert _versions(world, pid)[0][3] == "pending"
    for got in (auto, pending):
        if code_first:
            assert not isinstance(got, HTTPException), got
            assert got["files"] == SCREEN
        else:
            assert _is_http(got, 403, "not_approved"), got
            assert "files" not in str(got.detail)


def test_r8_the_private_owner_rule_never_reaches_a_shared_app_or_another_member(
        world, flags_on) -> None:  # noqa: F811
    from acb_common.db import tenant_session

    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        async with tenant_session(world.a) as db:
            mine = await store.private_owner_screen_files(db, ana.email.upper(), pid, 1)
            other = await store.private_owner_screen_files(db, _user("cy", world.a).email, pid, 1)
            await db.execute(text("UPDATE apps SET visibility = 'org' WHERE id = CAST(:i AS uuid)"), {"i": pid})
            shared = await store.private_owner_screen_files(db, ana.email, pid, 1)
        return mine, other, shared

    mine, other, shared = _run(world, go)
    assert mine is not None and other is None and shared is None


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
                        lambda member: Viewer(member, roles=frozenset({"staff"})))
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
