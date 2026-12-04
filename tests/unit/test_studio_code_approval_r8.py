"""WS-STU CE-4a — approve a version of modules with its files hash, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/CE-4.md``, section "CE-4a
decisions" (task 5044). Code: ``gateway/studio/packages_store.py``
(``only_module_files``, ``request_org_approval``, ``approve_version``) and
the routes ``request_approval``, ``read_approval`` and ``approve_approval``
of ``gateway/routes/studio/packages.py``. The flag is
``STUDIO_CODE_APPROVAL_ORGS`` (``routes/studio/flags.code_approval_allowed``).
No migration.

The world, the people and the route helpers come from
``test_studio_publish_files_r8.py`` (G8b). Each statement runs on a phase-4
promoted scratch database as the non-privileged app role, so FORCE RLS binds.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_code_approval_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Done when (CE-4a).**

a. With the flag on, a request and an approve of a version of modules move it
   to ``pending``, then to ``approved``. ``runnable_tool_files`` gives no files.
b. A version with a screen file, alone or beside modules, keeps 409
   ``SCREEN_REVIEW_WAITS``.
c. With the flag off, a version of modules keeps the 409.
d. A missing or wrong ``files_sha256`` gives 409, and nothing changes.
e. A tool version still approves with no hash.
f. A self-approval gives 403. Another org gives 404.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_publish_files_r8 import (  # noqa: F401 - fixtures
    APP,
    TOOL,
    _assert_non_priv,
    _call,
    _counts,
    _create,
    _each,
    _is_http,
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

MODULE = {"SKILL.md": "# Count\n", "tool.json": "{\"name\": \"count\"}",
          "main.py": "print(1)\n", "requirements.lock": "", "smoke.json": "{}"}


def _under(name: str, files: dict[str, str]) -> dict[str, str]:
    return {f"modules/{name}/{k}": v for k, v in files.items()}


MODULES = _under("count", MODULE)


@pytest.fixture
def flag_on(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """``STUDIO_CODE_APPROVAL_ORGS`` holds org A, and no other org."""
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", world.a)


@pytest.fixture
def flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", "")


async def _modules_package(w: Any, owner: Any, extra: dict[str, str] | None = None) -> str:
    """A package of *owner* whose version 1 holds the module ``count``, and
    *extra* beside it. The merge is the one writer of a module (CE-3a)."""
    pid = await _create(owner)
    based_on = None
    if extra:
        saved = await _put(owner, pid, extra)
        based_on = saved["draft_files_sha256"]
    async with tenant_session(w.a) as db:
        merged = await store.merge_module_files(db, owner.email, pid, "count", MODULE,
                                                based_on=based_on, studio_held=True)
    published = await _publish(owner, pid, files_based_on=merged.sha256)
    assert not isinstance(published, HTTPException), published.detail
    return pid


def _pend(w: Any, pid: str) -> None:
    """Make version 1 ``pending`` by hand, as a row from before a rule would be."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_versions SET review_status = 'pending' "
                       "WHERE app_id = CAST(:p AS uuid) AND version = 1"), {"p": pid})


async def _ask(user: Any, pid: str) -> Any:
    return await _call(user, packages.request_approval, package_id=pid, version="1")


async def _approve(user: Any, pid: str, body: Any = None) -> Any:
    return await _call(user, packages.approve_approval, request=_Request(body),
                       package_id=pid, version="1")


# ── a. The flag on: request, read, approve ─────────────────────────────────


def test_r8_a_version_of_modules_is_asked_read_and_approved(
        world, app_engine, flag_on) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        before = _counts(world, pid)
        asked = await _ask(ana, pid)
        read = await _call(admin, packages.read_approval, package_id=pid, version="1")
        approved = await _approve(admin, pid, {"files_sha256": read["files_sha256"]})
        after = _counts(world, pid)
        async with tenant_session(world.a) as db:
            live = await store.runnable_tool_files(db, ana.email, pid)
        return pid, before, asked, read, approved, after, live

    pid, before, asked, read, approved, after, live = _run(world, go)
    assert not isinstance(asked, HTTPException), asked.detail
    assert asked["review_status"] == "pending"
    assert not isinstance(read, HTTPException), read.detail
    assert read["files"] == MODULES and read["files_sha256"] == _sha(MODULES)
    assert not isinstance(approved, HTTPException), approved.detail
    assert approved["review_status"] == "approved"
    assert _versions(world, pid) == [(1, MODULES, _sha(MODULES), "approved")]
    assert after[0] == before[0] + 2, "one audit row for the request, one for the approve"
    # Decision 4: a module runs nowhere, after the approval too.
    assert live is not None and live.version == 1
    assert live.files is None and live.files_sha256 is None


# ── b. A screen file keeps the 409 ─────────────────────────────────────────


def test_r8_a_screen_file_alone_or_beside_modules_keeps_the_409(world, flag_on) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        screen = await _create(ana)
        saved = await _put(ana, screen, APP)
        await _publish(ana, screen, files_based_on=saved["draft_files_sha256"])
        mixed = await _modules_package(world, ana, APP)
        got: dict[str, Any] = {}
        for key, pid in (("screen", screen), ("mixed", mixed)):
            got[f"{key}_ask"] = await _ask(ana, pid)
            _pend(world, pid)
            sha = _versions(world, pid)[0][2]
            got[f"{key}_approve"] = await _approve(admin, pid, {"files_sha256": sha})
        return screen, mixed, got

    screen, mixed, got = _run(world, go)
    for key, answer in got.items():
        assert _is_http(answer, 409, "review_conflict"), (key, answer)
        assert answer.detail["message"] == store.SCREEN_REVIEW_WAITS, key
    assert _versions(world, screen)[0][3] == "pending"
    held = {**APP, **MODULES}
    assert _versions(world, mixed) == [(1, held, _sha(held), "pending")]


# ── c. The flag off keeps the 409 ──────────────────────────────────────────


def test_r8_with_the_flag_off_a_version_of_modules_keeps_the_409(world, flag_off) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        before = _counts(world, pid)
        asked = await _ask(ana, pid)
        _pend(world, pid)
        approve = await _approve(admin, pid, {"files_sha256": _sha(MODULES)})
        return pid, before, asked, approve, _counts(world, pid)

    pid, before, asked, approve, after = _run(world, go)
    for answer in (asked, approve):
        assert _is_http(answer, 409, "review_conflict"), answer
        assert answer.detail["message"] == store.SCREEN_REVIEW_WAITS
    assert after == before
    assert _versions(world, pid)[0][3] == "pending"


def test_r8_the_flag_of_another_org_does_not_open_org_a(world, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", world.b)
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        return pid, await _ask(ana, pid)

    pid, asked = _run(world, go)
    assert _is_http(asked, 409, "review_conflict"), asked
    assert _versions(world, pid)[0][3] == "auto"


def test_r8_the_org_install_asks_for_the_approval_with_the_flag_on(
        world, monkeypatch) -> None:  # noqa: F811
    """The org install (``_org_gate``) passes the flag too. With the flag on
    it asks for the approval of a version of modules and installs nothing.
    With the flag off it keeps the 409."""
    from fastapi import Response
    owner = _user("ana", world.a, publish_right=True)

    async def install(pid: str) -> Any:
        consent = await _call(owner, packages.install_consent, package_id=pid, scope="org")
        assert not isinstance(consent, HTTPException), consent.detail
        body = {"scope": "org", "consent_hash": consent["consent_hash"]}
        return await _call(owner, packages.install_package, package_id=pid,
                           request=_Request(body), response=Response())

    async def go() -> Any:
        monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", "")
        off = await _modules_package(world, owner)
        refused = await install(off)
        monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", world.a)
        on = await _modules_package(world, owner)
        asked = await install(on)
        return off, refused, on, asked

    off, refused, on, asked = _run(world, go)
    assert _is_http(refused, 409, "review_conflict"), refused
    assert refused.detail["message"] == store.SCREEN_REVIEW_WAITS
    assert _versions(world, off)[0][3] == "auto"
    assert not isinstance(asked, HTTPException), asked.detail
    assert asked["install"] is None and asked["review_status"] == "pending", asked
    assert _versions(world, on)[0][3] == "pending"


# ── d. A missing or wrong hash writes nothing ──────────────────────────────


def test_r8_a_missing_or_wrong_files_sha256_is_409_and_writes_nothing(
        world, flag_on) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        asked = await _ask(ana, pid)
        before = _counts(world, pid)
        got = {
            "none": await _approve(admin, pid),
            "empty": await _approve(admin, pid, {}),
            "null": await _approve(admin, pid, {"files_sha256": None}),
            "wrong": await _approve(admin, pid, {"files_sha256": "0" * 64}),
            "other": await _approve(admin, pid, {"files_sha256": _sha(APP)}),
        }
        after = _counts(world, pid)
        bad = await _approve(admin, pid, {"files_sha256": "not-a-hash"})
        right = await _approve(admin, pid, {"files_sha256": _sha(MODULES).upper()})
        return pid, asked, before, got, after, bad, right

    pid, asked, before, got, after, bad, right = _run(world, go)
    assert not isinstance(asked, HTTPException), asked.detail
    for key, answer in got.items():
        assert _is_http(answer, 409, "review_conflict"), (key, answer)
        assert answer.detail["message"] == store.FILES_NOT_READ, key
        assert answer.detail["review_status"] == "pending", key
    assert after == before, "no audit row and no version"
    assert isinstance(bad, HTTPException) and bad.status_code == 422, bad
    assert bad.detail["message"] == packages.BAD_FILES_SHA
    assert not isinstance(right, HTTPException), right.detail
    assert _versions(world, pid)[0][3] == "approved"


def test_r8_no_approved_row_appears_after_a_wrong_hash(world, flag_on) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        await _ask(ana, pid)
        wrong = await _approve(admin, pid, {"files_sha256": "f" * 64})
        return pid, wrong

    pid, wrong = _run(world, go)
    assert _is_http(wrong, 409, "review_conflict"), wrong
    assert _versions(world, pid) == [(1, MODULES, _sha(MODULES), "pending")]
    with world.p.admin_engine.connect() as c:
        approved = c.execute(text(
            "SELECT count(*) FROM app_audit WHERE app_id = CAST(:p AS uuid) "
            "AND detail->>'review' = 'approved'"), {"p": pid}).scalar()
    assert approved == 0


# ── e. A tool version approves with no hash ────────────────────────────────


def test_r8_a_tool_version_still_approves_with_no_hash(world, flag_on) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        tool = await _create(ana)
        await _store_publish(world.a, ana.email, tool, TOOL)
        asked = await _ask(ana, tool)
        approved = await _approve(admin, tool)
        plain = await _create(ana)
        await _publish(ana, plain)
        await _ask(ana, plain)
        plain_approved = await _approve(admin, plain)
        return tool, asked, approved, plain, plain_approved

    tool, asked, approved, plain, plain_approved = _run(world, go)
    for answer in (asked, approved, plain_approved):
        assert not isinstance(answer, HTTPException), answer.detail
    assert _versions(world, tool)[0][3] == "approved"
    assert _versions(world, plain) == [(1, None, None, "approved")]


# ── f. A self-approval and another org ─────────────────────────────────────


def test_r8_a_self_approval_is_403_and_another_org_is_404(world, flag_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    outsider = _user("admin", world.b, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        await _ask(ana, pid)
        before = _counts(world, pid)
        mine = await _approve(ana, pid, {"files_sha256": _sha(MODULES)})
        other = await _approve(outsider, pid, {"files_sha256": _sha(MODULES)})
        return pid, before, mine, other, _counts(world, pid)

    pid, before, mine, other, after = _run(world, go)
    assert _is_http(mine, 403, "forbidden"), mine
    assert mine.detail["message"] == store.SELF_APPROVAL
    assert isinstance(other, HTTPException) and other.status_code == 404, other
    assert after == before
    assert _versions(world, pid)[0][3] == "pending"
