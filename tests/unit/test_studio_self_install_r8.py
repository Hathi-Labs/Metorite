"""STU-CF-1a — the solo org install, on a real database (R8).

Owner decision on epic 5541, 2026-12-07: "yes go". Spec:
``project-docs/specs/package_host.md`` §6.2 (PKG-Q10). Code: the org branch
of ``POST /studio/packages/{id}/install`` (``routes/studio/packages.py``
``_org_gate``) over ``packages_store.self_approve_for_org``, and the
``files_sha256`` of ``GET .../install/consent``. The flag is
``STUDIO_SELF_INSTALL_ORGS``. No migration. The hermetic twin is
``tests/unit/test_studio_self_install.py``.

The world, the people and the route helpers come from
``test_studio_publish_files_r8.py`` (G8b) and ``test_studio_code_approval_r8.py``
(CE-4a). Each statement runs on a phase-4 promoted scratch database as the
non-privileged app role, so FORCE RLS binds.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_self_install_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Done when (STU-CF-1a).**

1. The owner with ``studio:publish`` org-installs their own ``auto`` or
   ``pending`` version with the version and the ``files_sha256`` of the
   consent read. The version becomes ``approved``, with one
   ``package.review`` row (``source: self``, with the hash) and one
   ``package.install`` row.
2. A missing or another hash, or no version, is 409, and nothing is written.
3. Another member is 404. No ``studio:publish`` is 403. Another org is 404.
   An agent, a run and a sandbox call are 403. Nothing is written.
4. ``approve_version`` and ``review_for_account`` still refuse the owner.
5. A tool version takes no self move: the install asks (202).
6. The flag off keeps the ask of today. A code version needs the code flags.
7. Review P2-3 and round 2: let R be the highest version that another
   holder rejected. While no other holder approved a version above R, a
   publish of the same draft and a self install ask (202), and nothing is
   approved. An approve of an OLDER version, and a new approval of the
   account of an older version, do not lift R. An approve of a later version
   does. A reject that holds its locks makes the self install wait, then ask.
8. Review P2-2: a second holder reads the files of a self-approved version,
   and the approval of its org account needs their ``files_sha256``.
9. L1b-2 D9 (``ai_studio_rows/L1.md``): an app of the Mira shape
   (``screens/App.tsx`` and a helper file) self installs with the code flags
   on, and a viewer reads each TS file outside ``modules/``, under the hash
   that the self approval names.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserRole
from acb_common import get_settings
from acb_common.db import tenant_session
from fastapi import HTTPException, Response
from gateway.connections import store as connections_store
from gateway.routes.studio import packages
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_code_approval_r8 import MODULES, _approve, _ask, _modules_package
from tests.unit.test_studio_code_screen_r8 import SCREEN, _screen_package
from tests.unit.test_studio_publish_files_r8 import (  # noqa: F401 - fixtures
    TOOL,
    _assert_non_priv,
    _call,
    _create,
    _each,
    _is_http,
    _publish,
    _Request,
    _run,
    _sha,
    _store_publish,
    _user,
    world,
)

pytestmark = _DB_GATE


@pytest.fixture
def self_on(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """``STUDIO_SELF_INSTALL_ORGS`` holds org A only. The code flags are off."""
    monkeypatch.setattr(get_settings(), "studio_self_install_orgs", world.a)
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", "")
    monkeypatch.setattr(get_settings(), "studio_code_screens_orgs", "")


@pytest.fixture
def code_on(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    both = f"{world.a},{world.b}"
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", both)
    monkeypatch.setattr(get_settings(), "studio_code_screens_orgs", both)


async def _manifest_package(owner: Any) -> str:
    """A package of *owner* with one published version and no files."""
    pid = await _create(owner)
    published = await _publish(owner, pid)
    assert not isinstance(published, HTTPException), published.detail
    return pid


async def _consent(user: Any, pid: str) -> Any:
    return await _call(user, packages.install_consent, package_id=pid, scope="org")


async def _install(user: Any, pid: str, body: dict[str, Any]) -> tuple[int, Any]:
    response = Response()
    response.status_code = None  # type: ignore[assignment]
    got = await _call(user, packages.install_package, package_id=pid,
                      request=_Request({"scope": "org", **body}), response=response)
    if isinstance(got, HTTPException):
        return got.status_code, got.detail
    return response.status_code or 201, got


async def _read_and_install(user: Any, pid: str, **over: Any) -> tuple[int, Any]:
    """Read the consent as *user*, then install with what it names, and *over*."""
    read = await _consent(user, pid)
    assert not isinstance(read, HTTPException), read.detail
    body = {"consent_hash": read["consent_hash"], "version": read["version"],
            "files_sha256": read["files_sha256"], **over}
    return await _install(user, pid, {k: v for k, v in body.items() if v is not None})


def _state(w: Any, pid: str) -> dict[str, Any]:
    """The review states, the audit rows and the org installs of *pid*."""
    with w.p.admin_engine.connect() as c:
        states = [tuple(r) for r in c.execute(text(
            "SELECT version, review_status FROM app_versions WHERE app_id = CAST(:p AS uuid) "
            "ORDER BY version"), {"p": pid}).all()]
        audits = [r[0] if isinstance(r[0], dict) else json.loads(r[0]) for r in c.execute(text(
            "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) ORDER BY id"),
            {"p": pid}).all()]
        org = [tuple(r) for r in c.execute(text(
            "SELECT version FROM package_install WHERE app_id = CAST(:p AS uuid) "
            "AND scope_kind = 'org'"), {"p": pid}).all()]
    return {"states": states, "audits": audits, "org": org}


def _ops(state: dict[str, Any]) -> list[str]:
    return [a.get("op") for a in state["audits"]]


# ── 1. The owner installs their own version ────────────────────────────────


def test_r8_the_owner_installs_an_auto_version_with_no_files(
        world, app_engine, self_on) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _manifest_package(ana)
        before = _state(world, pid)
        read = await _consent(ana, pid)
        installed = await _read_and_install(ana, pid)
        return pid, before, read, installed

    pid, before, read, (status, got) = _run(world, go)
    assert read["files_sha256"] is None
    assert status == 201, got
    after = _state(world, pid)
    assert after["states"] == [(1, "approved")] and after["org"] == [(1,)]
    new = after["audits"][len(before["audits"]):]
    assert [a["op"] for a in new] == ["package.review", "package.install"]
    review = new[0]
    assert (review["review"], review["by"], review["source"], review["files_sha256"]) == (
        "approved", ana.email, "self", None)


def test_r8_the_owner_installs_a_version_of_modules_with_its_hash(
        world, self_on, code_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        before = _state(world, pid)
        read = await _consent(ana, pid)
        return pid, before, read, await _read_and_install(ana, pid)

    pid, before, read, (status, got) = _run(world, go)
    assert read["files_sha256"] == _sha(MODULES)
    assert status == 201, got
    after = _state(world, pid)
    assert after["states"] == [(1, "approved")] and after["org"] == [(1,)]
    new = after["audits"][len(before["audits"]):]
    assert [a["op"] for a in new] == ["package.review", "package.install"]
    assert (new[0]["source"], new[0]["files_sha256"]) == ("self", _sha(MODULES))


def test_r8_the_owner_installs_a_pending_screen_version(
        world, self_on, code_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        asked = await _ask(ana, pid)
        assert not isinstance(asked, HTTPException), asked.detail
        before = _state(world, pid)
        return pid, before, await _read_and_install(ana, pid)

    pid, before, (status, got) = _run(world, go)
    assert before["states"] == [(1, "pending")]
    assert status == 201, got
    after = _state(world, pid)
    assert after["states"] == [(1, "approved")] and after["org"] == [(1,)]
    new = after["audits"][len(before["audits"]):]
    assert [a["op"] for a in new] == ["package.review", "package.install"]
    assert (new[0]["source"], new[0]["files_sha256"], new[0]["requested_by"]) == (
        "self", _sha(SCREEN), ana.email)


# ── L1b-2 D9. A Mira-shape app, from publish to the viewer (task 5543) ─────
#
# The fixture is the one file that ``screenFiles.test.ts`` compiles with node
# esbuild, so the files that this viewer read gives are the files that the
# client cell compiles. Mutation: put back the ``screens/<name>/`` rule of
# L1b D3 in ``packages_store.is_screen_source`` -> the install gets 409
# ``SCREEN_REVIEW_WAITS`` and this case fails.

MIRA_FIXTURE = (Path(__file__).resolve().parents[2] / "workbench" / "control_plane" / "src"
                / "lib" / "studio" / "__fixtures__" / "miraScreen.json")


def test_r8_l1b2_a_mira_shape_app_self_installs_and_reaches_a_viewer(
        world, app_engine, self_on, code_on) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    fixture = json.loads(MIRA_FIXTURE.read_text(encoding="utf-8"))
    files = fixture["files"]
    ana = _user("ana", world.a, publish_right=True)
    bob = _user("bob", world.a)
    outsider = _user("bob", world.b)

    async def go() -> Any:
        pid = await _modules_package(world, ana, files)
        before = await _call(bob, packages.get_screen_files, package_id=pid)
        installed = await _read_and_install(ana, pid)
        seen = await _call(bob, packages.get_screen_files, package_id=pid)
        other = await _call(outsider, packages.get_screen_files, package_id=pid)
        return pid, before, installed, seen, other

    pid, before, (status, got), seen, other = _run(world, go)
    assert isinstance(before, HTTPException) and before.status_code == 404, "no install yet"
    assert status == 201, got
    held = {**files, **MODULES}
    after = _state(world, pid)
    assert after["states"] == [(1, "approved")] and after["org"] == [(1,)]
    assert after["audits"][-2]["files_sha256"] == _sha(held), "the hash covers each file"
    assert not isinstance(seen, HTTPException), seen.detail
    assert set(seen) == {"files", "files_sha256"}
    # Each TS file outside modules/, and never a module file or AGENTS.md.
    assert seen["files"] == {k: v for k, v in files.items() if k != "AGENTS.md"}
    assert seen["files_sha256"] == _sha(held)
    assert all(store.is_screen_source(p) for p in seen["files"])
    assert isinstance(other, HTTPException) and other.status_code == 404, "another org"


# ── 2. A missing or another hash, or no version ────────────────────────────


@pytest.mark.parametrize("over", [
    {"files_sha256": None}, {"files_sha256": "0" * 64}, {"version": None},
], ids=["no hash", "another hash", "no version"])
def test_r8_a_missing_or_another_value_is_409_and_writes_nothing(
        world, self_on, code_on, over) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        before = _state(world, pid)
        return pid, before, await _read_and_install(ana, pid, **over)

    pid, before, (status, got) = _run(world, go)
    assert status == 409, got
    assert got["code"] == packages.REVIEW_CONFLICT and got["message"] == store.SELF_NOT_READ
    assert _state(world, pid) == before
    assert before["states"] == [(1, "auto")] and before["org"] == []


# ── 3. Who may not ─────────────────────────────────────────────────────────


def test_r8_another_member_no_right_and_another_org_write_nothing(
        world, self_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    bob = _user("bob", world.a, publish_right=True)
    plain = _user("ana", world.a)
    zed = _user("ana", world.b, publish_right=True)

    async def go() -> Any:
        pid = await _manifest_package(ana)
        read = await _consent(ana, pid)
        body = {"consent_hash": read["consent_hash"], "version": 1}
        before = _state(world, pid)
        out = {"bob": await _install(bob, pid, body), "plain": await _install(plain, pid, body),
               "zed": await _install(zed, pid, body)}
        return pid, before, out

    pid, before, out = _run(world, go)
    assert out["bob"][0] == 404, out["bob"]
    assert out["plain"][0] == 403, out["plain"]
    assert out["zed"][0] == 404, out["zed"]
    assert _state(world, pid) == before


def test_r8_an_agent_a_run_and_a_sandbox_are_refused(world, self_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    acting = {
        "run_agent": dataclasses.replace(ana, run_agent="agent-sales"),
        "sandbox": dataclasses.replace(ana, sandbox=SimpleNamespace(slug="t")),
        "agent": dataclasses.replace(ana, agent=SimpleNamespace(name="outside")),
        "is_agent": dataclasses.replace(ana, role=UserRole.AGENT),
    }

    async def go() -> Any:
        pid = await _manifest_package(ana)
        read = await _consent(ana, pid)
        body = {"consent_hash": read["consent_hash"], "version": 1}
        before = _state(world, pid)
        return pid, before, {k: await _install(u, pid, body) for k, u in acting.items()}

    pid, before, out = _run(world, go)
    for key, (status, got) in out.items():
        assert status == 403, (key, got)
        assert got == {"code": packages.FORBIDDEN, "message": packages.SELF_INSTALL_AGENT}, key
    assert _state(world, pid) == before


# ── 4. The approve of a second holder still refuses the owner ──────────────


def test_r8_the_owner_still_cannot_approve_through_the_approve_route(
        world, self_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _manifest_package(ana)
        asked = await _ask(ana, pid)
        assert not isinstance(asked, HTTPException), asked.detail
        mine = await _approve(ana, pid)
        async with tenant_session(world.a) as db:
            try:
                await store.review_for_account(db, ana.email, pid, 1, can_publish=True)
                account = None
            except store.ApprovalRefused as exc:
                account = str(exc)
        return pid, mine, account

    pid, mine, account = _run(world, go)
    assert _is_http(mine, 403, "forbidden") and mine.detail["message"] == store.SELF_APPROVAL
    assert account == store.SELF_APPROVAL
    assert _state(world, pid)["states"] == [(1, "pending")]


# ── 5. A tool version ──────────────────────────────────────────────────────


def test_r8_a_tool_version_takes_no_self_move(world, self_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _create(ana)
        await _store_publish(world.a, ana.email, pid, TOOL)
        return pid, await _read_and_install(ana, pid)

    pid, (status, got) = _run(world, go)
    assert status == 202, got
    assert got["review_status"] == "pending"
    state = _state(world, pid)
    assert state["states"] == [(1, "pending")] and state["org"] == []
    assert "self" not in [a.get("source") for a in state["audits"]]


# ── 6. The flags ───────────────────────────────────────────────────────────


def test_r8_the_flag_off_asks_as_today(world, code_on, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_self_install_orgs", "")
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        return pid, await _read_and_install(ana, pid)

    pid, (status, got) = _run(world, go)
    assert status == 202, got
    state = _state(world, pid)
    assert state["states"] == [(1, "pending")] and state["org"] == []
    assert "self" not in [a.get("source") for a in state["audits"]]


def test_r8_the_flag_off_keeps_the_refusal_of_a_code_version(
        world, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_self_install_orgs", "")
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", "")
    monkeypatch.setattr(get_settings(), "studio_code_screens_orgs", "")
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        before = _state(world, pid)
        return pid, before, await _read_and_install(ana, pid)

    pid, before, (status, got) = _run(world, go)
    assert status == 409, got
    assert got["message"] == store.SCREEN_REVIEW_WAITS
    assert _state(world, pid) == before


@pytest.mark.parametrize("approval,screens", [("", ""), ("a", "")], ids=["none", "approval only"])
def test_r8_self_install_never_skips_the_code_flags(
        world, self_on, monkeypatch, approval, screens) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs",
                        world.a if approval else "")
    monkeypatch.setattr(get_settings(), "studio_code_screens_orgs", world.a if screens else "")
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _screen_package(ana, SCREEN)
        before = _state(world, pid)
        return pid, before, await _read_and_install(ana, pid)

    pid, before, (status, got) = _run(world, go)
    assert status == 409, got
    assert got["code"] == packages.REVIEW_CONFLICT
    assert got["message"] == store.SCREEN_REVIEW_WAITS
    assert _state(world, pid) == before


# ── 7. A reject of another holder stops the self move (review P2-3) ─────────


async def _decide_v(user: Any, pid: str, v: int, move: str) -> Any:
    fn = packages.approve_approval if move == "approve" else packages.reject_approval
    kwargs: dict[str, Any] = {"request": _Request(None)} if move == "approve" else {}
    return await _call(user, fn, package_id=pid, version=str(v), **kwargs)


async def _ask_v(user: Any, pid: str, v: int) -> Any:
    return await _call(user, packages.request_approval, package_id=pid, version=str(v))


def test_r8_a_reject_of_another_holder_stops_the_self_move_until_an_approve(
        world, self_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    bob = _user("bob", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _manifest_package(ana)
        asked = await _ask_v(ana, pid, 1)
        assert not isinstance(asked, HTTPException), asked.detail
        rejected = await _decide_v(bob, pid, 1, "reject")
        assert not isinstance(rejected, HTTPException), rejected.detail
        # The owner publishes the same draft again, then installs it.
        again = await _publish(ana, pid)
        assert not isinstance(again, HTTPException), again.detail
        blocked = await _read_and_install(ana, pid)
        after_block = _state(world, pid)
        # Another holder approves the later version 2. Then version 3 self installs.
        approved = await _decide_v(bob, pid, 2, "approve")
        assert not isinstance(approved, HTTPException), approved.detail
        third = await _publish(ana, pid)
        assert not isinstance(third, HTTPException), third.detail
        before = _state(world, pid)
        opened = await _read_and_install(ana, pid)
        return pid, blocked, after_block, before, opened

    pid, (b_status, b_got), after_block, before, (o_status, o_got) = _run(world, go)
    assert b_status == 202, b_got
    assert b_got["review_status"] == "pending"
    assert after_block["states"] == [(1, "rejected"), (2, "pending")]
    assert after_block["org"] == []
    assert "self" not in [a.get("source") for a in after_block["audits"]]
    assert o_status == 201, o_got
    after = _state(world, pid)
    assert after["states"] == [(1, "rejected"), (2, "approved"), (3, "approved")]
    assert after["org"] == [(3,)]
    new = after["audits"][len(before["audits"]):]
    assert [a["op"] for a in new] == ["package.review", "package.install"]
    assert (new[0]["source"], new[0]["by"]) == ("self", ana.email)


def test_r8_the_owner_s_own_reject_does_not_stop_the_self_move(
        world, self_on) -> None:  # noqa: F811
    """Only the decision of ANOTHER member counts. In an org with one holder,
    the owner's own reject never closes the solo path."""
    ana = _user("ana", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _manifest_package(ana)
        assert not isinstance(await _ask_v(ana, pid, 1), HTTPException)
        mine = await _decide_v(ana, pid, 1, "reject")
        assert not isinstance(mine, HTTPException), mine.detail
        assert not isinstance(await _publish(ana, pid), HTTPException)
        return pid, await _read_and_install(ana, pid)

    pid, (status, got) = _run(world, go)
    assert status == 201, got
    assert _state(world, pid)["states"] == [(1, "rejected"), (2, "approved")]


# ── 8. The org account of a self-approved version (review P2-2) ────────────


def test_r8_a_second_holder_reads_the_files_and_sends_their_hash_for_an_account(
        world, self_on, code_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    bob = _user("bob", world.a, publish_right=True)
    provider = f"mcp:cf1a-{uuid.uuid4().hex[:8]}"

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        status, got = await _read_and_install(ana, pid)
        assert status == 201, got
        read = await _call(bob, packages.read_approval, package_id=pid, version="1")
        async with tenant_session(world.a) as db:
            row = await connections_store.save_no_secret(
                db, world.a, provider, "integrations", provider_meta={"r8": "cf1a"},
                connected_by=bob.email)
            consent = (await db.execute(text(
                "SELECT CAST(consent_id AS text) FROM integration_connections "
                "WHERE id = CAST(:i AS uuid)"), {"i": row.id})).scalar_one()
        body = {"provider": provider, "connection_id": row.id, "consent_id": str(consent)}
        before = _state(world, pid)

        async def account(extra: dict[str, Any]) -> Any:
            return await _call(bob, packages.approve_account_approval, package_id=pid,
                               version="1", request=_Request({**body, **extra}))

        out = {"none": await account({}), "other": await account({"files_sha256": "0" * 64})}
        unchanged = _state(world, pid)
        out["hash"] = await account({"files_sha256": read["files_sha256"]})
        return pid, read, before, unchanged, out, row.id

    try:
        pid, read, before, unchanged, out, conn = _run(world, go)
    finally:
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM integration_connections WHERE provider = :p"),
                      {"p": provider})
    assert not isinstance(read, HTTPException), read.detail
    assert read["files_sha256"] == _sha(MODULES) and read["files"] == MODULES
    for key in ("none", "other"):
        assert _is_http(out[key], 409, packages.REVIEW_CONFLICT), (key, out[key])
        assert out[key].detail["message"] == store.FILES_NOT_READ, key
    assert unchanged == before, "a refused account approval writes nothing"
    got = out["hash"]
    assert not isinstance(got, HTTPException), got.detail
    assert (got["review_status"], got["connection_id"]) == ("approved", conn)
    after = _state(world, pid)
    [row] = after["audits"][len(before["audits"]):]
    assert (row["op"], row["by"], row["files_sha256"]) == ("package.review", bob.email,
                                                            _sha(MODULES))


def test_r8_the_files_of_an_approve_by_another_holder_stay_hidden(
        world, code_on) -> None:  # noqa: F811
    """The read widens only to a version that ONLY its owner approved."""
    ana = _user("ana", world.a, publish_right=True)
    bob = _user("bob", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        assert not isinstance(await _ask(ana, pid), HTTPException)
        approved = await _approve(bob, pid, {"files_sha256": _sha(MODULES)})
        assert not isinstance(approved, HTTPException), approved.detail
        return await _call(bob, packages.read_approval, package_id=pid, version="1")

    got = _run(world, go)
    assert isinstance(got, HTTPException) and got.status_code == 404, got


# ── Review round 2: the guard compares version numbers ────────────────────


async def _connect_account(org: str, provider: str, by: str) -> dict[str, Any]:
    """A connected org row of *provider*, through the REAL writer. The body of
    ``.../approval/account`` that names it."""
    async with tenant_session(org) as db:
        row = await connections_store.save_no_secret(
            db, org, provider, "integrations", provider_meta={"r8": "cf1a"}, connected_by=by)
        consent = (await db.execute(text(
            "SELECT CAST(consent_id AS text) FROM integration_connections "
            "WHERE id = CAST(:i AS uuid)"), {"i": row.id})).scalar_one()
    return {"provider": provider, "connection_id": row.id, "consent_id": str(consent)}


def _drop_account(world: Any, provider: str) -> None:  # noqa: F811
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_connections WHERE provider = :p"),
                  {"p": provider})


def test_r8_an_approve_of_an_older_version_does_not_lift_a_reject(
        world, self_on) -> None:  # noqa: F811
    """Round 2, P1 case 1. v1 and v2 wait. Bob rejects v2, then the admin
    approves v1. R is 2, and 1 is not above it. The owner publishes the
    rejected draft as v3, and the self install asks."""
    ana = _user("ana", world.a, publish_right=True)
    bob = _user("bob", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _manifest_package(ana)
        assert not isinstance(await _ask_v(ana, pid, 1), HTTPException)
        assert not isinstance(await _publish(ana, pid), HTTPException)
        assert not isinstance(await _ask_v(ana, pid, 2), HTTPException)
        rejected = await _decide_v(bob, pid, 2, "reject")
        assert not isinstance(rejected, HTTPException), rejected.detail
        approved = await _decide_v(admin, pid, 1, "approve")
        assert not isinstance(approved, HTTPException), approved.detail
        assert not isinstance(await _publish(ana, pid), HTTPException)
        return pid, await _read_and_install(ana, pid)

    pid, (status, got) = _run(world, go)
    assert status == 202, got
    state = _state(world, pid)
    assert state["states"] == [(1, "approved"), (2, "rejected"), (3, "pending")]
    assert state["org"] == []
    assert "self" not in [a.get("source") for a in state["audits"]]


def test_r8_an_account_approval_of_an_older_version_does_not_lift_a_reject(
        world, self_on) -> None:  # noqa: F811
    """Round 2, P1 case 2. v1 is approved and live. Bob rejects v2. A routine
    new approval of the org account of v1 writes ``review: approved`` for v1,
    and 1 is not above R = 2. The self install of v3 asks."""
    ana = _user("ana", world.a, publish_right=True)
    bob = _user("bob", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    provider = f"mcp:cf1a-{uuid.uuid4().hex[:8]}"

    async def go() -> Any:
        pid = await _manifest_package(ana)
        assert not isinstance(await _ask_v(ana, pid, 1), HTTPException)
        assert not isinstance(await _decide_v(bob, pid, 1, "approve"), HTTPException)
        assert not isinstance(await _publish(ana, pid), HTTPException)
        assert not isinstance(await _ask_v(ana, pid, 2), HTTPException)
        assert not isinstance(await _decide_v(bob, pid, 2, "reject"), HTTPException)
        body = await _connect_account(world.a, provider, admin.email)
        account = await _call(admin, packages.approve_account_approval, package_id=pid,
                              version="1", request=_Request(body))
        assert not isinstance(account, HTTPException), account.detail
        assert not isinstance(await _publish(ana, pid), HTTPException)
        return pid, await _read_and_install(ana, pid)

    try:
        pid, (status, got) = _run(world, go)
    finally:
        _drop_account(world, provider)
    assert status == 202, got
    state = _state(world, pid)
    assert state["states"] == [(1, "approved"), (2, "rejected"), (3, "pending")]
    assert [a.get("account") is not None for a in state["audits"]
            if a.get("review") == "approved" and a.get("by") == admin.email] == [True]
    assert "self" not in [a.get("source") for a in state["audits"]]


def test_r8_a_code_version_another_holder_approved_needs_no_hash_for_an_account(
        world, code_on) -> None:  # noqa: F811
    """Round 2. Only a version that ONLY its owner approved needs the hash.
    Bob read the files and approved them with their hash, so the admin
    approves the account with no hash."""
    ana = _user("ana", world.a, publish_right=True)
    bob = _user("bob", world.a, publish_right=True)
    admin = _user("admin", world.a, publish_right=True)
    provider = f"mcp:cf1a-{uuid.uuid4().hex[:8]}"

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        assert not isinstance(await _ask(ana, pid), HTTPException)
        approved = await _approve(bob, pid, {"files_sha256": _sha(MODULES)})
        assert not isinstance(approved, HTTPException), approved.detail
        body = await _connect_account(world.a, provider, admin.email)
        return pid, await _call(admin, packages.approve_account_approval, package_id=pid,
                                version="1", request=_Request(body))

    try:
        pid, got = _run(world, go)
    finally:
        _drop_account(world, provider)
    assert not isinstance(got, HTTPException), got.detail
    assert got["review_status"] == "approved"
    [row] = [a for a in _state(world, pid)["audits"] if a.get("account")]
    assert "files_sha256" not in row


def test_r8_a_reject_that_holds_its_locks_makes_the_self_install_wait(
        world, self_on) -> None:  # noqa: F811
    """Round 2. Bob rejects v1 in a transaction that stays open. The owner's
    self install of v2 (another version row) waits on the package row, then
    reads the reject and asks. Without the package row locks, the install
    reads the guard before the commit and approves v2."""
    ana = _user("ana", world.a, publish_right=True)
    bob = _user("bob", world.a, publish_right=True)

    async def setup() -> str:
        pid = await _manifest_package(ana)
        assert not isinstance(await _ask_v(ana, pid, 1), HTTPException)
        assert not isinstance(await _publish(ana, pid), HTTPException)
        return pid

    pid = _run(world, setup)
    held = threading.Event()

    def rejecter() -> None:
        async def go() -> None:
            async with tenant_session(world.a) as db:
                await store.reject_version(db, bob.email, pid, 1, can_publish=True)
                held.set()
                await asyncio.sleep(1.5)
        _run(world, go)

    t = threading.Thread(target=rejecter)
    t.start()
    assert held.wait(10)
    started = time.monotonic()
    status, got = _run(world, lambda: _read_and_install(ana, pid))
    waited = time.monotonic() - started
    t.join(10)
    assert status == 202, got
    assert waited > 0.5, "the install did not wait for the reject"
    state = _state(world, pid)
    assert state["states"] == [(1, "rejected"), (2, "pending")] and state["org"] == []
