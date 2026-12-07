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
"""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserRole
from acb_common import get_settings
from acb_common.db import tenant_session
from fastapi import HTTPException, Response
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
