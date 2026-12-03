"""SBX-6b and SBX-6c — the review of a stored tool, the hermetic half (SBX-F13).

SBX-6c (task 4801, §12.7 decisions 7 and 11) adds the tests of the done-when
16 to 18 at the end of this file: the rule ``InstallTarget.approval_required``,
the place of ``_approval_gate`` in the two routes, and the refusals of the
approver's read. The R8 half is in ``test_user_tool_review_r8.py``.

Spec: ``project-docs/specs/agent_sandbox.md`` §12.7 decisions 5 and 6, and
the done-when 14 and 15 of SBX-6b (task 4800). Code:
``acb_skills/user_tool_build._stored_tool`` and ``run_tool``,
``orchestrator/tool_gap_path.runnable_tool`` and
``gateway/studio/packages_store.runnable_tool_files``. The R8 half (done-when
8 to 13) is ``tests/unit/test_user_tool_review_r8.py``.

The run tests take the fake broker, the fake stores and the web pack turn of
``test_user_tool_build.py`` (the fixtures ``engine`` and ``chat``). The fake
store read gives a version to the CALLER of the run, a member who does not
own the package, as a share or an install does.

The mutations (R7) are in ``MUTATIONS`` below.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
from pathlib import Path
from typing import Any

import pytest

from tests.unit.test_user_tool_build import (  # noqa: F401
    CHAT_RUN,
    ENGINE_MEMBER,
    ENGINE_ORG,
    INPUTS,
    _texts,
    _writer_files,
    chat,
    engine,
    package_files,
    passing,
)

ROOT = Path(__file__).resolve().parents[2]
#: The package of another member, which the fake read gives the caller.
SHARED_PKG = "00000000-0000-4000-8000-0000000006b0"
#: The owner of :data:`SHARED_PKG`. No run may name this address.
OWNER = "owner@example.com"

MUTATIONS = """
Run on 2026-12-02 on the branch of SBX-6b. Each mutation ran this file, and
git checkout restored the code after it. Each named test went red.

* H1. _stored_tool reads packages_store.get_package in place of
  runnable_tool_files. test_the_two_callers_read_only_the_one_seam.
* H2. A new module in apps/ calls packages_store.live_tool_files.
  test_live_tool_files_has_no_caller_left.
* H3. _stored_tool drops the check of live.refusal.
  test_a_refused_version_runs_nothing.
* H4. runnable_tool ignores live.refusal.
  test_runnable_tool_follows_the_refusal.
* H5. _stored_tool keeps the owner-only rule of SBX-5b4: a row with a
  ``via`` other than ``owner`` reads as not_found.
  test_the_run_row_and_the_capability_name_the_caller.
* H6. tool_share_open ignores the list, or honours ``*`` while signup is
  on. test_flag_reload.py::test_user_tool_share_orgs_reloads_and_its_reader_follows.
"""


# ── Done-when 14 ───────────────────────────────────────────────────────────


def _store_calls(fn: Any) -> set[str]:
    """Each attribute of ``packages_store`` that the source of *fn* calls."""
    tree = ast.parse(inspect.getsource(fn).lstrip())
    return {node.func.attr for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "packages_store"}


def test_the_two_callers_read_only_the_one_seam() -> None:
    """Done-when 14. ``_stored_tool`` and ``runnable_tool`` call
    ``packages_store.runnable_tool_files`` and no other read of the store."""
    from acb_skills import user_tool_build as ute
    from orchestrator import tool_gap_path as tgp

    assert _store_calls(ute._stored_tool) == {"runnable_tool_files"}
    assert _store_calls(tgp.runnable_tool) == {"runnable_tool_files"}


def test_live_tool_files_has_no_caller_left() -> None:
    """Done-when 14. No source file of a service or a package names
    ``live_tool_files``: the owner-only reader is gone, and the one read of
    what a member runs is ``runnable_tool_files``."""
    from gateway.studio import packages_store

    assert not hasattr(packages_store, "live_tool_files")
    found = [str(p.relative_to(ROOT)) for top in ("apps", "packages")
             for p in (ROOT / top).rglob("*.py")
             if "node_modules" not in p.parts
             and "live_tool_files" in p.read_text(encoding="utf-8", errors="replace")]
    assert found == []


def test_the_read_row_names_no_owner() -> None:
    """Done-when 15, by shape. The row that a run reads holds no field of an
    owner, so no caller can mint for the owner or write the owner's run row.
    The codes of the store and of ``run_tool`` are one text."""
    from acb_skills import user_tool_build as ute
    from gateway.studio import packages_store as store

    names = {f.name for f in dataclasses.fields(store.RunnableToolFiles)}
    assert not any("owner" in n or "email" in n or "member" in n for n in names), names
    assert (store.TOOL_PAUSED, store.TOOL_ARCHIVED, store.TOOL_NOT_APPROVED) == (
        ute.PKG_PAUSED, ute.PKG_ARCHIVED, ute.PKG_NOT_APPROVED)


# ── Done-when 15 ───────────────────────────────────────────────────────────


def _shared_read(monkeypatch: pytest.MonkeyPatch, w: Any, files: dict[str, str] | None = None,
                 **over: Any) -> list[tuple[Any, ...]]:
    """A fake ``runnable_tool_files`` that gives :data:`SHARED_PKG` of
    :data:`OWNER` to the caller only, through an install. A read with
    another member or org gives None. It gives each read as (org, member,
    package id)."""
    from gateway.studio import packages_store as store

    files = _texts(package_files()) if files is None else dict(files)
    values: dict[str, Any] = {"package_id": SHARED_PKG, "status": "live", "paused": False,
                              "version": 3, "files": files,
                              "files_sha256": store.check_files(files)[1],
                              "via": store.VIA_INSTALL}
    values.update(over)
    row = store.RunnableToolFiles(**values)
    reads: list[tuple[Any, ...]] = []

    async def runnable_tool_files(db: Any, member: str, package_id: str) -> Any:
        org = getattr(db, "org", None)
        reads.append((org, member, package_id))
        return row if (org, member, package_id) == (ENGINE_ORG, ENGINE_MEMBER, SHARED_PKG) \
            else None

    monkeypatch.setattr(store, "runnable_tool_files", runnable_tool_files)
    return reads


@pytest.mark.parametrize("writes", [(), ("crm:write",)])
async def test_the_run_row_and_the_capability_name_the_caller(
        chat: Any, monkeypatch: pytest.MonkeyPatch, writes: tuple[str, ...]) -> None:  # noqa: F811
    """Done-when 15 (SBX-F13). A member runs a tool of another member, which
    an install gives them. The read, the capability and the ``run`` row each
    name the caller and the bound org, never the owner. A tool that writes
    mints its write scopes for the caller too: a share shares code, never
    authority. No gap row moves, and no card shows."""
    from tests.unit.test_user_tool_build import _fake_watcher

    w = chat
    passing(w.broker)
    if writes:
        _fake_watcher(monkeypatch, w)
    files = _writer_files(list(writes)) if writes else None
    reads = _shared_read(monkeypatch, w, files=files)
    told = await w.ute.run_tool(f"pkg:{SHARED_PKG}", dict(INPUTS))
    assert told.startswith("Version 3 of the package"), told
    assert reads == [(ENGINE_ORG, ENGINE_MEMBER, SHARED_PKG)]
    stores = w.engine.stores
    (mint,) = stores.mints
    assert (mint["org"], mint["member"], mint["phase"]) == (ENGINE_ORG, ENGINE_MEMBER, "run")
    assert (mint["thread_id"], mint["run_id"]) == (w.engine.thread, CHAT_RUN)
    assert tuple(mint["write_scopes"]) == writes
    if writes:
        assert (mint["app_id"], mint["version"]) == (SHARED_PKG, 3)
    (run,) = stores.rows
    assert (run["member"], run["phase"], run["app_id"], run["version"]) == (
        ENGINE_MEMBER, "run", SHARED_PKG, 3)
    assert run["gap_id"] is None
    assert OWNER not in repr(stores.mints) + repr(stores.rows)
    assert w.moves == [] and w.cards == [] and w.persisted == []


@pytest.mark.parametrize("code", ["not_approved", "paused", "archived"])
async def test_a_refused_version_runs_nothing(
        chat: Any, monkeypatch: pytest.MonkeyPatch, code: str) -> None:  # noqa: F811
    """Done-when 9 and 10, the call. A refusal of the read refuses the run
    with its code. Nothing is acquired, minted or run, and no row is
    written."""
    from tests.unit.test_user_tool_build import _acquired

    w = chat
    passing(w.broker)
    _shared_read(monkeypatch, w, files={}, files_sha256=None, refusal=code)
    told = await w.ute.run_tool(f"pkg:{SHARED_PKG}", dict(INPUTS))
    assert told == w.ute.RUN_REFUSED_PACKAGE.format(package=SHARED_PKG, why=code), told
    assert _acquired(w) == 0 and w.engine.stores.mints == [] and w.broker.execs() == []
    assert w.engine.stores.rows == []


async def test_runnable_tool_follows_the_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 14, the reuse sentence. ``runnable_tool`` is True only for a
    version that the seam gives with no refusal and with files."""
    from gateway.studio import packages_store as store
    from orchestrator import tool_gap_path as tgp

    files = _texts(package_files())
    good = store.RunnableToolFiles(package_id=SHARED_PKG, status="live", paused=False,
                                   version=1, files=files,
                                   files_sha256=store.check_files(files)[1],
                                   via=store.VIA_INSTALL)
    answers: dict[str, Any] = {}

    async def read(db: Any, member: str, package_id: str) -> Any:
        return answers.get(member)

    monkeypatch.setattr(store, "runnable_tool_files", read)
    answers.update({
        "ok@x.test": good,
        "no@x.test": dataclasses.replace(good, files=None, files_sha256=None,
                                         refusal=store.TOOL_NOT_APPROVED),
        "files@x.test": dataclasses.replace(good, refusal=store.TOOL_NOT_APPROVED),
    })
    assert await tgp.runnable_tool(object(), "ok@x.test", SHARED_PKG) is True
    assert await tgp.runnable_tool(object(), "no@x.test", SHARED_PKG) is False
    assert await tgp.runnable_tool(object(), "files@x.test", SHARED_PKG) is False
    assert await tgp.runnable_tool(object(), "none@x.test", SHARED_PKG) is False


# ── SBX-6c: the approval at each scope (done-when 16 and 17) ──────────────

APPROVAL_MUTATIONS = """
Run on 2026-12-02 on the branch of SBX-6c. Each mutation ran this file, and
git checkout restored the code after it. Each named test went red.

* H7. approval_required returns live_review != "approved" for any package.
  test_approval_required_holds_only_for_code_that_is_not_approved.
* H8. share_package calls _approval_gate after promotion.share_with_people.
  test_the_group_install_and_the_share_check_the_approval_before_a_write.
* H9. tool_version_for_review checks the right after its statement.
  test_the_reader_refuses_a_caller_with_no_right_before_any_statement.
* H10 (repair round 1). approval_required ignores live_missing.
  test_a_live_version_with_no_row_fails_closed and
  test_the_lock_reads_the_live_version_in_a_second_statement.
* H11 (repair round 1). _approval_gate always sends NEEDS_APPROVAL.
  test_a_screen_version_gets_the_text_of_the_screen_review.
"""


@pytest.mark.parametrize(("code", "review", "refused"), [
    (True, "auto", True), (True, "pending", True), (True, "rejected", True),
    (True, None, True), (True, "approved", False),
    (False, "auto", False), (False, "pending", False), (False, None, False),
])
def test_approval_required_holds_only_for_code_that_is_not_approved(
        code: bool, review: str | None, refused: bool) -> None:
    """Done-when 16 and 17 (decision 7). A code package (its live version
    holds files) needs ``approved``. A declarative package is never
    refused, so it keeps the behaviour of today."""
    from gateway.studio import packages_store as store

    target = store.InstallTarget(package_id=SHARED_PKG, live_version=1,
                                 live_review=review, live_holds_code=code)
    assert target.approval_required is refused
    plain = store.InstallTarget(package_id=SHARED_PKG, live_version=1)
    assert plain.approval_required is False, "the defaults keep the behaviour of today"


def _calls(name: str) -> dict[str, list[int]]:
    from gateway.routes.studio import packages

    tree = ast.parse(Path(packages.__file__).read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name)
    out: dict[str, list[int]] = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            out.setdefault(ast.unparse(node.func), []).append(node.lineno)
    return out


def test_the_group_install_and_the_share_check_the_approval_before_a_write() -> None:
    """Done-when 16, by source. Each of the two routes calls
    ``_approval_gate`` once, after the row lock and before its first write
    and its audit row. The install calls it on the group branch only: the
    org branch keeps ``_org_gate`` (J2b-1)."""
    from gateway.routes.studio import packages

    install = _calls("install_package")
    (gate,) = install["_approval_gate"]
    assert min(install["store.lock_for_install"]) < gate
    assert gate < min(install["studio_app.keep_scope_install"])
    assert gate < min(install["record_app_audit_in"])
    branch = next(n for n in ast.walk(ast.parse(Path(packages.__file__).read_text(
        encoding="utf-8"))) if isinstance(n, ast.If) and ast.unparse(n.test) == "kind == 'org'"
        and any(isinstance(c, ast.Call) and ast.unparse(c.func) == "_org_gate"
                for c in ast.walk(n)))
    assert [ast.unparse(c.func) for s in branch.orelse for c in ast.walk(s)
            if isinstance(c, ast.Call)] == ["_approval_gate"]
    share = _calls("share_package")
    (gate,) = share["_approval_gate"]
    assert min(share["_owned_private_install"]) < gate
    assert gate < min(share["promotion.share_with_people"])
    assert gate < min(share["record_app_audit_in"])


def test_the_gate_answers_409_approval_required_with_the_live_version() -> None:
    """Done-when 16. The refusal is 409 ``approval_required``, with the live
    version and its state. A declarative package passes."""
    from fastapi import HTTPException
    from gateway.routes.studio import packages
    from gateway.studio import packages_store as store

    code = store.InstallTarget(package_id=SHARED_PKG, live_version=4, live_review="pending",
                               live_holds_code=True)
    with pytest.raises(HTTPException) as caught:
        packages._approval_gate(SHARED_PKG, code)
    assert caught.value.status_code == 409
    assert caught.value.detail == {"code": "approval_required",
                                   "message": packages.NEEDS_APPROVAL,
                                   "version": 4, "review_status": "pending"}
    packages._approval_gate(SHARED_PKG, dataclasses.replace(code, live_holds_code=False))
    packages._approval_gate(SHARED_PKG, dataclasses.replace(code, live_review="approved"))


def test_a_screen_version_gets_the_text_of_the_screen_review() -> None:
    """Repair round 1 (review). A live version of TS screen files keeps the
    409, but its text is ``SCREEN_REVIEW_WAITS``, the one text of the screen
    review. "Ask for the approval" would name a step that cannot succeed."""
    from fastapi import HTTPException
    from gateway.routes.studio import packages
    from gateway.studio import packages_store as store

    screen = store.InstallTarget(package_id=SHARED_PKG, live_version=2, live_review="auto",
                                 live_holds_code=True, live_screen=True)
    with pytest.raises(HTTPException) as caught:
        packages._approval_gate(SHARED_PKG, screen)
    assert caught.value.status_code == 409
    assert caught.value.detail == {"code": "approval_required",
                                   "message": store.SCREEN_REVIEW_WAITS,
                                   "version": 2, "review_status": "auto"}


def test_a_live_version_with_no_row_fails_closed() -> None:
    """Repair round 1 (verifier). A package that names a live version with
    no version row needs the approval, whatever the other fields say."""
    from gateway.studio import packages_store as store

    lost = store.InstallTarget(package_id=SHARED_PKG, live_version=2, live_missing=True)
    assert lost.approval_required is True
    assert dataclasses.replace(lost, live_review="approved").approval_required is True
    assert dataclasses.replace(lost, live_version=None).approval_required is False


class _Rows:
    def __init__(self, row: Any) -> None:
        self._row = row

    def first(self) -> Any:
        return self._row


class _TwoStatements:
    """A fake session that gives *rows* in order and keeps each statement."""

    def __init__(self, *rows: Any) -> None:
        self.rows = list(rows)
        self.seen: list[tuple[str, dict[str, Any]]] = []

    async def execute(self, statement: Any, params: dict[str, Any]) -> Any:
        self.seen.append((str(statement), dict(params)))
        return _Rows(self.rows.pop(0))


@pytest.mark.parametrize(("state", "want"), [
    (None, {"live_missing": True, "approval_required": True}),
    (("pending", ["tool.json", "main.py"]), {"live_holds_code": True, "live_screen": False,
                                             "approval_required": True}),
    (("approved", ["tool.json"]), {"live_holds_code": True, "approval_required": False}),
    (("auto", ["src/App.tsx"]), {"live_screen": True, "approval_required": True}),
    (("auto", None), {"live_holds_code": False, "approval_required": False}),
])
async def test_the_lock_reads_the_live_version_in_a_second_statement(
        state: Any, want: dict[str, Any]) -> None:
    """Repair round 1 (verifier, the race). ``lock_for_install`` takes the
    row lock in one statement, then reads the state of the version that the
    locked row names in a second statement. A missing row fails closed."""
    from gateway.studio import packages_store as store

    db = _TwoStatements((2, False), state)
    got = await store.lock_for_install(db, "owen@x.test", SHARED_PKG)
    assert got is not None
    assert [s for s, _ in db.seen] == [store._INSTALL_LOCK_SQL, store._LIVE_STATE_SQL]
    assert db.seen[1][1] == {"id": SHARED_PKG, "v": 2}
    for key, value in want.items():
        assert getattr(got, key) == value, key
    none = _TwoStatements((None, False))
    found = await store.lock_for_install(none, "owen@x.test", SHARED_PKG)
    assert found is not None and found.approval_required is False
    assert len(none.seen) == 1, "no live version: no second statement"


# ── SBX-6c: the approver's read (done-when 18) ────────────────────────────


class _NoDb:
    async def execute(self, *_a: Any, **_k: Any) -> Any:
        raise AssertionError("the read ran a statement")


@pytest.mark.parametrize("can", [False, None, "yes", 1])
async def test_the_reader_refuses_a_caller_with_no_right_before_any_statement(can: Any) -> None:
    """Done-when 18. Only ``can_publish is True`` passes, and a refusal runs
    no statement."""
    from gateway.studio import packages_store as store

    with pytest.raises(store.ApprovalRefused):
        await store.tool_version_for_review(_NoDb(), SHARED_PKG, 1, can)


@pytest.mark.parametrize("limit", [0, 6, True, "5"])
async def test_last_runs_refuses_a_bad_limit_before_any_statement(limit: Any) -> None:
    """Decision 11: at most 5 rows, and a bad value runs no statement."""
    from gateway.studio import user_tool_runs

    with pytest.raises(user_tool_runs.ToolRunError):
        await user_tool_runs.last_runs(_NoDb(), SHARED_PKG, limit)


def test_the_run_row_of_the_approver_names_no_member() -> None:
    """Decision 11. The approver reads how the code ran, not who ran it."""
    from gateway.studio import user_tool_runs

    names = {f.name for f in dataclasses.fields(user_tool_runs.ToolRun)}
    assert not any("email" in n or "member" in n or n in ("run_id", "thread_id") for n in names)
    assert "member_email" not in user_tool_runs._LAST_RUNS_SQL


def test_the_read_route_is_403_for_a_caller_with_no_right_and_opens_no_session(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 18, the route. A caller with ``feature:studio`` only gets
    403 before any session. A bad version is 422, and a bad id is 404."""
    from contextlib import asynccontextmanager

    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from acb_common import get_settings
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes.studio import actions, packages

    opened: list[int] = []

    @asynccontextmanager
    async def session() -> Any:
        opened.append(1)
        yield _NoDb()

    monkeypatch.setattr(packages, "_tenant_session", session)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email="ana@x.test", role=UserRole.EMPLOYEE, organization_id=ENGINE_ORG,
        access=build_access(["feature:studio"]))
    client = TestClient(app)
    r = client.get(f"/studio/approvals/{SHARED_PKG}/versions/1")
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == {"code": "forbidden", "message": packages.NO_REVIEW_RIGHT}
    assert client.get(f"/studio/approvals/{SHARED_PKG}/versions/x").status_code == 422
    assert client.get("/studio/approvals/nope/versions/1").status_code == 404
    assert opened == []
