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

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from fastapi import HTTPException, Response
from gateway.routes.studio import packages
from gateway.routes.studio.actions import NOT_FOUND
from gateway.studio import code_right
from gateway.studio import packages_store as store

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
