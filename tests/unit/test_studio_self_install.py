"""STU-CF-1a — the solo org install, with no database (hermetic).

Owner decision on epic 5541, 2026-12-07: "yes go". Spec:
``project-docs/specs/package_host.md`` §6.2 (PKG-Q10) and §13. Code:
``gateway/studio/packages_store.py`` (``self_approve_for_org``, the moves
``self_auto`` and ``self_pending`` of ``REVIEW_MOVES``) and the org branch of
``POST /studio/packages/{id}/install`` (``routes/studio/packages.py``
``_org_gate``). The flag is ``STUDIO_SELF_INSTALL_ORGS``
(``routes/studio/flags.self_install_allowed``). The R8 twin is
``tests/unit/test_studio_self_install_r8.py``.

What this suite holds:

a. The store: the owner moves an ``auto`` or ``pending`` version to
   ``approved`` with the version and the stored ``files_sha256``, read under
   the row lock. One audit row holds ``source: self`` and the hash.
b. The store refuses a missing or another hash or version, a tool version, a
   code version without the code flags, another member and no right. Each
   writes nothing.
c. ``approve_version`` and ``review_for_account`` still refuse the owner.
d. The route: the flag off keeps the ask of today. The flag on approves, then
   installs. An agent, a run and a sandbox call are 403, and nothing is
   written. A tool version asks, as with the flag off.
e. ``self_approve_for_org`` has one caller: ``_org_gate``.

**R7.** M1: drop the hash compare in ``self_approve_for_org``. The tests
"a missing hash" and "another hash" go red. M2: drop ``_acting_agent`` from
``_org_gate``. The agent tests go red. M3: call the self move with the flag
off. "the flag off asks as today" goes red.
"""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes.studio import actions, flags, packages
from gateway.studio import packages_store as store

from tests.unit.test_studio_package_approval import OWNER, PID, _FakeDb, _Result
from tests.unit.test_studio_package_install import (  # noqa: F401 - the fixture
    HASH,
    ORG,
    OWEN,
    PUBLISHER,
    _install,
    _World,
    world,
)
from tests.unit.test_studio_package_install import PID as INSTALL_PID

ROOT = Path(__file__).resolve().parents[2]
SHA = "b" * 64
MODULE_PATHS = ["modules/count/SKILL.md", "modules/count/main.py"]
SCREEN_PATHS = ["screens/kiosk/index.tsx"]
TOOL_PATHS = ["SKILL.md", "tool.json", "main.py", "requirements.lock", "smoke.json"]


class _FilesDb(_FakeDb):
    """The fake of the approval suite, with the file paths and the hash of
    the version (``_REVIEW_FILE_PATHS_SQL``), the reject guard
    (``_REJECT_GUARD_SQL``, review P2-3: *other* is its ``R`` or None) and the
    source of the newest review row (``_REVIEW_SOURCE_SQL``, review P2-2)."""

    def __init__(self, *, paths: list[str] | None = None, sha: str | None = None,
                 other: int | None = None, source: str | None = None, **kw: Any) -> None:
        super().__init__(**kw)
        self.paths, self.sha, self.other, self.source = paths, sha, other, source

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql = str(stmt)
        if sql == store._REVIEW_FILE_PATHS_SQL:
            self.calls.append((sql, dict(params or {})))
            return _Result([(self.paths, self.sha)])
        if sql == store._REJECT_GUARD_SQL:
            self.calls.append((sql, dict(params or {})))
            return _Result([] if self.other is None else [(self.other,)])
        if sql == store._REVIEW_SOURCE_SQL:
            self.calls.append((sql, dict(params or {})))
            return _Result([] if self.source is None else [(self.source,)])
        return await super().execute(stmt, params)


def _self(db: _FakeDb, who: str = OWNER, *, seen: Any = 3, sha: Any = None, can: Any = True,
          code_approval: bool = False, code_screens: bool = False) -> Any:
    return asyncio.run(store.self_approve_for_org(
        db, who, PID, 3, can_publish=can, seen_version=seen, files_sha256=sha,
        code_approval=code_approval, code_screens=code_screens))


def _audits(db: _FakeDb) -> list[dict[str, Any]]:
    return [json.loads(p["detail"]) for sql, p in db.calls if sql == store._AUDIT_SQL]


# ── a. The store moves the version of the owner ────────────────────────────


def test_the_owner_moves_an_auto_version_with_no_files_to_approved() -> None:
    db = _FilesDb(state="auto")
    got = _self(db)
    assert got is not None and got.version.review_status == "approved" and got.moved
    [(_sql, p)] = [c for c in db.calls if c[0] == store._REVIEW_MOVE_SQL]
    assert (p["expected"], p["to"], p["v"]) == ("auto", "approved", 3)
    assert _audits(db) == [{"op": store.REVIEW_OP, "review": "approved", "by": OWNER,
                            "requested_by": OWNER, "source": "self", "files_sha256": None}]


def test_the_owner_moves_a_pending_version_of_modules_with_the_hash() -> None:
    db = _FilesDb(state="pending", paths=MODULE_PATHS, sha=SHA, requester="rita@x.test")
    got = _self(db, sha=SHA, code_approval=True)
    assert got is not None and got.version.review_status == "approved" and got.moved
    [(_sql, p)] = [c for c in db.calls if c[0] == store._REVIEW_MOVE_SQL]
    assert (p["expected"], p["to"]) == ("pending", "approved")
    [row] = _audits(db)
    assert (row["source"], row["files_sha256"], row["requested_by"]) == (
        "self", SHA, "rita@x.test")


def test_the_hash_is_compared_after_the_row_lock() -> None:
    db = _FilesDb(state="auto", paths=MODULE_PATHS, sha=SHA)
    _self(db, sha=SHA, code_approval=True)
    sqls = db.sqls()
    assert sqls[:2] == [store._REVIEW_APP_SHARE_SQL, store._REVIEW_READ_SQL]
    assert store._REVIEW_READ_SQL.endswith("FOR UPDATE OF v")
    assert sqls.index(store._REVIEW_READ_SQL) < sqls.index(store._REVIEW_FILE_PATHS_SQL)
    assert sqls.index(store._REVIEW_FILE_PATHS_SQL) < sqls.index(store._REVIEW_MOVE_SQL)
    assert [w[0] for w in db.writes()] == [store._REVIEW_MOVE_SQL, store._AUDIT_SQL]


def test_an_approved_version_answers_as_it_is_and_writes_nothing() -> None:
    db = _FilesDb(state="approved")
    got = _self(db)
    assert got is not None and got.version.review_status == "approved"
    assert got.moved is False, "no move in this call, so the route logs no self approval"
    assert db.writes() == []


# ── b. The refusals write nothing ──────────────────────────────────────────


@pytest.mark.parametrize("sha", [None, "c" * 64, SHA.upper(), True])
def test_a_missing_or_another_hash_is_a_conflict(sha: Any) -> None:
    db = _FilesDb(state="auto", paths=MODULE_PATHS, sha=SHA)
    with pytest.raises(store.ApprovalConflict) as exc:
        _self(db, sha=sha, code_approval=True)
    assert str(exc.value) == store.SELF_NOT_READ and exc.value.current is None
    assert db.writes() == []


@pytest.mark.parametrize("seen", [None, 2, 4, True, "3", 3.0])
def test_a_missing_or_another_version_is_a_conflict(seen: Any) -> None:
    db = _FilesDb(state="auto")
    with pytest.raises(store.ApprovalConflict) as exc:
        _self(db, seen=seen)
    assert str(exc.value) == store.SELF_NOT_READ
    assert db.writes() == []


def test_a_hash_sent_for_a_version_with_no_files_is_a_conflict() -> None:
    db = _FilesDb(state="auto")
    with pytest.raises(store.ApprovalConflict):
        _self(db, sha=SHA)
    assert db.writes() == []


def test_a_tool_version_takes_no_self_move() -> None:
    db = _FilesDb(state="auto", paths=TOOL_PATHS, sha=SHA)
    with pytest.raises(store.SelfApproveClosed):
        _self(db, sha=SHA, code_approval=True, code_screens=True)
    assert db.writes() == []


@pytest.mark.parametrize(("paths", "code_approval", "code_screens"), [
    (MODULE_PATHS, False, False),
    (SCREEN_PATHS, False, False),
    (SCREEN_PATHS, True, False),
    (SCREEN_PATHS, False, True),
    (["screens/App.tsx", "screens/App.js"], True, True),
])
def test_a_code_version_needs_the_code_flags_of_an_approve(
        paths: list[str], code_approval: bool, code_screens: bool) -> None:
    db = _FilesDb(state="auto", paths=paths, sha=SHA)
    with pytest.raises(store.ApprovalConflict) as exc:
        _self(db, sha=SHA, code_approval=code_approval, code_screens=code_screens)
    assert str(exc.value) == store.SCREEN_REVIEW_WAITS and exc.value.current is None
    assert db.writes() == []


def test_a_screen_version_moves_with_both_code_flags() -> None:
    db = _FilesDb(state="auto", paths=SCREEN_PATHS + MODULE_PATHS, sha=SHA)
    got = _self(db, sha=SHA, code_approval=True, code_screens=True)
    assert got is not None and got.version.review_status == "approved" and got.moved


def test_a_rejected_version_is_a_conflict_with_its_state() -> None:
    db = _FilesDb(state="rejected")
    with pytest.raises(store.ApprovalConflict) as exc:
        _self(db)
    assert exc.value.current == "rejected"
    assert db.writes() == []


def test_another_member_and_an_unknown_version_answer_none() -> None:
    assert _self(_FilesDb(state="auto"), who="abe@x.test") is None
    assert _self(_FilesDb(state=None)) is None


@pytest.mark.parametrize("can", [False, None, 1, "yes"])
def test_no_right_refuses_before_any_statement(can: Any) -> None:
    db = _FilesDb(state="auto")
    with pytest.raises(store.ApprovalRefused):
        _self(db, can=can)
    assert db.calls == []


# ── b2. A reject of another holder stops the self move (review P2-3) ────────


def test_a_reject_of_another_member_closes_the_self_move() -> None:
    db = _FilesDb(state="auto", other=2)
    with pytest.raises(store.SelfApproveClosed):
        _self(db)
    assert db.writes() == []
    [(_sql, p)] = [c for c in db.calls if c[0] == store._REJECT_GUARD_SQL]
    assert (p["owner"], p["op"]) == (OWNER, store.REVIEW_OP)
    sqls = db.sqls()
    assert sqls.index(store._REVIEW_APP_SHARE_SQL) < sqls.index(store._REVIEW_READ_SQL)
    assert sqls.index(store._REVIEW_READ_SQL) < sqls.index(store._REJECT_GUARD_SQL)


def test_no_guard_row_keeps_the_self_move_open() -> None:
    got = _self(_FilesDb(state="auto", other=None))
    assert got is not None and got.moved


def test_the_guard_compares_version_numbers() -> None:
    """Review round 2, P1. ``R`` is the highest version that another member
    rejected. Only an approve of another member of a version NUMBER above
    ``R`` lifts it, and an account approval row counts under the same test.
    No ``ORDER BY``: the newest row does not decide."""
    sql = store._REJECT_GUARD_SQL
    assert "max(app_version)" in sql and "a.app_version > r.v" in sql
    assert "detail->>'review' = 'rejected'" in sql and "a.detail->>'review' = 'approved'" in sql
    assert sql.count("<> lower(btrim(:owner))") == 2
    assert "ORDER BY" not in sql


def test_a_reject_locks_the_package_row_first() -> None:
    """Review round 2. The reject and the self move take the package row in
    modes that conflict, before the version row. ``FOR KEY SHARE`` of an FK
    check conflicts with neither."""
    db = _FilesDb(state="pending")
    asyncio.run(store.reject_version(db, "abe@x.test", PID, 3, can_publish=True))
    sqls = db.sqls()
    assert sqls[:2] == [store._REVIEW_APP_LOCK_SQL, store._REVIEW_READ_SQL]
    assert store._REVIEW_APP_LOCK_SQL.endswith("FOR NO KEY UPDATE")
    assert store._REVIEW_APP_SHARE_SQL.endswith("FOR SHARE")


# ── c. The approve of a second holder still refuses the owner ──────────────


def test_approve_version_and_review_for_account_still_refuse_the_owner() -> None:
    for call in (store.approve_version, store.review_for_account):
        db = _FilesDb(state="pending", published_by="pat@x.test", owner=OWNER)
        with pytest.raises(store.ApprovalRefused) as exc:
            asyncio.run(call(db, OWNER, PID, 3, can_publish=True))
        assert str(exc.value) == store.SELF_APPROVAL
        assert db.writes() == []


# ── c2. The org account of a self-approved version (review P2-2) ────────────


def _account(db: _FakeDb, sha: Any = None, *, code_approval: bool = True,
             code_screens: bool = False) -> Any:
    return asyncio.run(store.review_for_account(
        db, "abe@x.test", PID, 3, can_publish=True, code_approval=code_approval,
        files_sha256=sha, code_screens=code_screens))


@pytest.mark.parametrize("sha", [None, "c" * 64])
def test_an_account_of_a_self_approved_code_version_needs_the_hash(sha: Any) -> None:
    db = _FilesDb(state="approved", paths=MODULE_PATHS, sha=SHA, source="self")
    with pytest.raises(store.ApprovalConflict) as exc:
        _account(db, sha)
    assert str(exc.value) == store.FILES_NOT_READ
    assert db.writes() == []


def test_an_account_of_a_self_approved_code_version_passes_with_the_hash() -> None:
    db = _FilesDb(state="approved", paths=MODULE_PATHS, sha=SHA, source="self")
    got = _account(db, SHA)
    assert got is not None and got.files_sha256 == SHA
    screens = _FilesDb(state="approved", paths=SCREEN_PATHS, sha=SHA, source="self")
    with pytest.raises(store.ApprovalConflict) as exc:
        _account(screens, SHA)
    assert str(exc.value) == store.ACCOUNT_CODE_SCREENS_OFF, "a screen needs both code flags"
    assert _account(screens, SHA, code_screens=True).files_sha256 == SHA


def test_an_account_of_a_version_another_holder_approved_needs_no_hash() -> None:
    db = _FilesDb(state="approved", paths=MODULE_PATHS, sha=SHA, source=None)
    got = _account(db)
    assert got is not None and got.files_sha256 is None
    assert store._REVIEW_FILE_PATHS_SQL not in db.sqls()


@pytest.mark.parametrize(("paths", "code_approval", "code_screens", "text"), [
    (MODULE_PATHS, False, False, "ACCOUNT_CODE_APPROVAL_OFF"),
    (SCREEN_PATHS, False, True, "ACCOUNT_CODE_APPROVAL_OFF"),
    (SCREEN_PATHS, True, False, "ACCOUNT_CODE_SCREENS_OFF"),
    (["screens/App.tsx", "screens/App.js"], True, True, "ACCOUNT_CODE_OUTSIDE"),
])
def test_an_account_with_a_code_setting_off_names_the_setting(
        paths: list[str], code_approval: bool, code_screens: bool, text: str) -> None:
    """Review round 2. The version is approved, so the text never says that it
    needs an approval before other people get it. PR A review P3: the
    settings are operator settings, so the text never tells an org admin to
    turn one on. It names what is off and a step that the reader can take."""
    db = _FilesDb(state="approved", paths=paths, sha=SHA, source="self")
    with pytest.raises(store.ApprovalConflict) as exc:
        _account(db, SHA, code_approval=code_approval, code_screens=code_screens)
    said = str(exc.value)
    assert said == getattr(store, text) and exc.value.current == "approved"
    assert "before other people" not in said
    assert "Turn on" not in said and "turn on" not in said
    assert "not on" in said or "is not a module file" in said
    assert "publish" in said, "a step that the reader can take"
    assert db.writes() == []


def test_modules_and_agents_md_with_screens_off_name_a_true_cause() -> None:
    """Fix round P2 (L1b-2 D9): a version of module files and ``AGENTS.md``
    with Studio code approval on and Studio code screens off. Which versions
    pass does not change: it waits. Each text names ``AGENTS.md`` as a file
    that needs Studio code screens, and never says that the version holds
    screen files only."""
    paths = [*MODULE_PATHS, "AGENTS.md"]
    assert store._review_waits(paths, True, False)
    assert not store._review_waits(paths, True, True), "both flags still open it"
    db = _FilesDb(state="approved", paths=paths, sha=SHA, source="self")
    with pytest.raises(store.ApprovalConflict) as exc:
        _account(db, SHA, code_approval=True, code_screens=False)
    said = str(exc.value)
    assert said == store.ACCOUNT_CODE_SCREENS_OFF
    assert "screen files or AGENTS.md" in said and "Studio code screens" in said
    assert not said.startswith("This version holds screen files,")
    waits = store.SCREEN_REVIEW_WAITS
    assert "screens or AGENTS.md needs Studio code approval and Studio code screens" in waits
    pending = _FilesDb(state="auto", paths=paths, sha=SHA)
    with pytest.raises(store.ApprovalConflict) as asked:
        _self(pending, sha=SHA, code_approval=True, code_screens=False)
    assert str(asked.value) == waits and pending.writes() == []


def test_an_account_of_the_mira_shape_needs_no_outside_refusal() -> None:
    """L1b-2 D9: a helper file beside ``screens/App.tsx`` is a screen file,
    so the account of a self-approved Mira-shape version passes with the
    hash and both code flags."""
    db = _FilesDb(state="approved", paths=["screens/App.tsx", "lib/helpers.ts", "AGENTS.md"],
                  sha=SHA, source="self")
    got = _account(db, SHA, code_approval=True, code_screens=True)
    assert got is not None and got.files_sha256 == SHA


def test_the_account_audit_row_names_the_hash_it_read() -> None:
    db = _FilesDb(state="approved", paths=MODULE_PATHS, sha=SHA, source="self")
    review = _account(db, SHA)
    asyncio.run(store.record_account_review(db, review, {"provider": "p"}))
    [row] = _audits(db)
    assert (row["review"], row["files_sha256"]) == ("approved", SHA)


def test_the_reviewer_read_serves_a_version_only_its_owner_approved() -> None:
    sql = store._REVIEW_VERSION_SQL
    assert "v.review_status = 'pending' OR (v.review_status = 'approved'" in sql
    assert "ORDER BY r.id DESC LIMIT 1) = 'self'" in sql


# ── d. The route ───────────────────────────────────────────────────────────


@pytest.fixture
def self_on(world: _World, monkeypatch: pytest.MonkeyPatch) -> _World:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_self_install_orgs", ORG)
    world.review = "auto"
    return world


def test_the_flag_reader_is_off_by_default_and_reads_the_org(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_self_install_orgs", "")
    assert flags.self_install_allowed(ORG) is False
    monkeypatch.setattr(get_settings(), "studio_self_install_orgs", ORG.upper())
    assert flags.self_install_allowed(ORG) is True
    assert flags.self_install_allowed(None) is False
    monkeypatch.setattr(get_settings(), "studio_self_install_orgs", "*")
    assert flags.self_install_allowed("any") is True


def test_the_flag_off_asks_as_today(world: _World,  # noqa: F811
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_self_install_orgs", "")
    world.review = "auto"
    r = _install(PUBLISHER, {"scope": "org", "version": 3, "files_sha256": SHA})
    assert r.status_code == 202, r.text
    assert world.calls[-1] == "ask:3" and world.self_calls == [] and world.audits == []


def test_the_flag_on_approves_then_installs(self_on: _World) -> None:
    r = _install(PUBLISHER, {"scope": "org", "version": 3, "files_sha256": SHA.upper()})
    assert r.status_code == 201, r.text
    assert self_on.calls == ["owner", "lock", "version:3", "at_scope", "self:3",
                             "keep:org:org:3", "audit"]
    [call] = self_on.self_calls
    assert (call["member"], call["seen_version"], call["files_sha256"]) == (OWEN, 3, SHA)
    assert call["can_publish"] is True
    assert (call["code_approval"], call["code_screens"]) == (False, False)
    assert self_on.audits[-1]["detail"]["op"] == "package.install"


def test_the_route_passes_the_code_flags(self_on: _World,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", ORG)
    monkeypatch.setattr(get_settings(), "studio_code_screens_orgs", "")
    r = _install(PUBLISHER, {"scope": "org", "version": 3})
    assert r.status_code == 201, r.text
    [call] = self_on.self_calls
    assert (call["code_approval"], call["code_screens"], call["files_sha256"]) == (
        True, False, None)


def test_a_store_conflict_is_409_and_installs_nothing(self_on: _World) -> None:
    self_on.self_answer = store.ApprovalConflict(store.SELF_NOT_READ, None)
    r = _install(PUBLISHER, {"scope": "org", "version": 3})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": packages.REVIEW_CONFLICT,
                                  "message": store.SELF_NOT_READ, "review_status": None}
    assert not any(c.startswith(("keep:", "ask:")) for c in self_on.calls)
    assert self_on.audits == []


def test_a_version_approved_under_the_lock_logs_no_self_approval(
        self_on: _World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Review round 2. The pre-read said ``auto``, but the store found the
    version approved under its lock and made no move. The route installs and
    logs no ``self_approved`` line. A real move logs it."""
    seen: list[str] = []
    monkeypatch.setattr(packages._log, "info", lambda event, **kw: seen.append(event))
    self_on.self_answer = "kept"
    assert _install(PUBLISHER, {"scope": "org", "version": 3}).status_code == 201
    assert "studio.packages.self_approved" not in seen
    assert "studio.packages.installed" in seen
    seen.clear()
    self_on.review, self_on.self_answer = "auto", "approved"
    assert _install(PUBLISHER, {"scope": "org", "version": 3}).status_code in (200, 201)
    assert "studio.packages.self_approved" in seen


def test_a_tool_version_asks_as_with_the_flag_off(self_on: _World) -> None:
    self_on.self_answer = "closed"
    r = _install(PUBLISHER, {"scope": "org", "version": 3})
    assert r.status_code == 202, r.text
    assert self_on.calls[-2:] == ["self:3", "ask:3"] and self_on.audits == []


def test_no_version_of_the_member_is_404(self_on: _World) -> None:
    self_on.self_answer = None
    r = _install(PUBLISHER, {"scope": "org", "version": 3})
    assert r.status_code == 404, r.text
    assert self_on.audits == []


def test_an_approved_or_paused_package_takes_no_self_move(self_on: _World) -> None:
    self_on.review = "approved"
    assert _install(PUBLISHER, {"scope": "org", "version": 3}).status_code == 201
    self_on.review, self_on.paused = "auto", True
    r = _install(PUBLISHER, {"scope": "org", "version": 3})
    assert r.status_code == 423, r.text
    assert self_on.self_calls == []


def test_a_group_install_takes_no_self_move(self_on: _World) -> None:
    r = _install(PUBLISHER, {"scope": "group:ops", "version": 3})
    assert r.status_code == 201, r.text
    assert self_on.self_calls == []


@pytest.mark.parametrize("bad", ["", "abc", "g" * 64, 7, ["x"], True])
def test_a_bad_files_hash_is_422_and_locks_nothing(self_on: _World, bad: Any) -> None:
    r = _install(PUBLISHER, {"scope": "org", "files_sha256": bad})
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["errors"][0]["path"] == "$.files_sha256"
    assert self_on.calls == ["owner"]


def _as(user: UserContext, body: dict[str, Any]) -> Any:
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app).post(f"/studio/packages/{INSTALL_PID}/install",
                                json={"consent_hash": HASH, **body})


_PERSON = UserContext(email=OWEN, role=UserRole.EMPLOYEE, organization_id=ORG,
                      access=build_access(PUBLISHER))


@pytest.mark.parametrize("user", [
    dataclasses.replace(_PERSON, run_agent="agent-sales"),
    dataclasses.replace(_PERSON, sandbox=SimpleNamespace(slug="t")),
    dataclasses.replace(_PERSON, agent=SimpleNamespace(name="outside")),
    dataclasses.replace(_PERSON, role=UserRole.AGENT),
], ids=["run_agent", "sandbox", "agent", "is_agent"])
def test_an_agent_a_run_or_a_sandbox_is_refused_and_nothing_is_written(
        self_on: _World, user: UserContext) -> None:
    r = _as(user, {"scope": "org", "version": 3})
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == {"code": packages.FORBIDDEN,
                                  "message": packages.SELF_INSTALL_AGENT}
    assert self_on.self_calls == [] and self_on.audits == []
    assert not any(c.startswith(("keep:", "ask:", "self:")) for c in self_on.calls)


def test_the_person_passes_the_agent_check() -> None:
    assert packages._acting_agent(_PERSON) is False


# ── e. One caller ──────────────────────────────────────────────────────────


def test_the_self_move_has_one_caller_the_org_gate() -> None:
    """No other route, store or chat tool calls the self move."""
    callers: list[str] = []
    for base in ("apps", "packages"):
        for path in (ROOT / base).rglob("*.py"):
            if "node_modules" in path.parts or ".venv" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            if "self_approve_for_org" not in source:
                continue
            for fn in ast.walk(ast.parse(source)):
                if isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef) and any(
                        isinstance(n, ast.Attribute) and n.attr == "self_approve_for_org"
                        for n in ast.walk(fn)):
                    callers.append(f"{path.relative_to(ROOT).as_posix()}::{fn.name}")
    assert callers == ["apps/services/gateway/gateway/routes/studio/packages.py::_org_gate"]


def test_the_self_approved_line_is_logged_after_the_commit() -> None:
    """Review P3: ``_org_gate`` runs inside the session, so it logs no
    ``self_approved`` line. ``install_package`` logs it after the
    ``async with`` of the session ends, beside ``studio.packages.installed``."""
    tree = ast.parse((ROOT / "apps/services/gateway/gateway/routes/studio/packages.py")
                     .read_text(encoding="utf-8"))
    fns = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)}

    def logs(node: ast.AST) -> list[str]:
        return [c.args[0].value for c in ast.walk(node) if isinstance(c, ast.Call)
                and ast.unparse(c.func) == "_log.info" and c.args
                and isinstance(c.args[0], ast.Constant)]

    assert "studio.packages.self_approved" not in logs(fns["_org_gate"])
    install = fns["install_package"]
    [session] = [n for n in install.body if isinstance(n, ast.AsyncWith)]
    assert "studio.packages.self_approved" not in logs(session)
    after = install.body[install.body.index(session) + 1:]
    assert "studio.packages.self_approved" in [x for n in after for x in logs(n)]


def test_the_r8_twin_is_in_the_must_run_list() -> None:
    from tests.unit import _r8_lists as r8_lists

    assert "tests/unit/test_studio_self_install_r8.py" in r8_lists.must_run()
