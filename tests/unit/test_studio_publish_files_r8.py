"""The publish and the rollback of the draft files on a real database (WS-STU G8b, R8).

Spec: ``project-docs/specs/ai_studio_rows/G8.md``, section G8b (task 4858).
Code: ``gateway/studio/packages_store.py`` (``publish_version``, ``rollback``,
``runnable_tool_files`` and ``approve_version``) and the publish route of
``gateway/routes/studio/packages.py``. The hermetic half is
``test_studio_publish_files.py``.

Each member holds a REAL system role of org A, seeded by the real
``provision_org_roles``. The routes ask the real resolver
(``studio/access.members_holding_studio``), and the store calls the real gate
(``code_right.code_refusal``). Each statement runs on a phase-4 promoted
scratch database as the non-privileged app role, so FORCE RLS binds. The
trigger of 534 keeps the files of a version fixed, and the CHECK of 589 holds
the draft files.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_publish_files_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Acceptance (G8b).**

1. A writer saves files, then publishes. Version N+1 holds the same map, and
   ``files_sha256`` equals ``draft_files_sha256``.
2. Without the right, or in a paused org, a publish of a draft with files is
   403 ``code_off`` or ``code_paused``. No version, no audit row and no install
   move is written.
3. Without the right, a publish of a draft with no files goes on.
4. A draft with files onto a stored tool is 409
   ``sandbox_tool_publish_refused``, and nothing is written.
5. A manifest-only publish after a live TS version stores NULL files. Over a
   live tool version it is still refused.
6. A rollback to a TS version writes the files and their hash into the
   draft, and a PUT with that hash saves. A rollback to a version with no
   files clears the draft. The gate refuses a rollback to a TS version.
7. A stale ``files_based_on`` is 409 ``draft_changed``.
8. Org B never reads or publishes the files of org A.
9. The version is ``auto``, and ``GET /approvals`` does not list it.
Decision 4: an empty map clears without the right. Decision 5: an approve of
a ``pending`` TS version is 409 ``review_conflict``, and so is a request of a
TS version (G8b review, P3). G8b review, P2: a publish of a draft with files
and no ``files_based_on`` is 409 ``draft_changed``, and nothing is written.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_skills import ask_tools, egress
from acb_skills import studio_tools as st
from fastapi import FastAPI, HTTPException, Request
from gateway.routes.studio import packages
from gateway.routes.studio import router as studio_router
from gateway.routes.studio.actions import NOT_FOUND
from gateway.studio import code_right
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
DOMAIN = "stug8b.test"

#: The people of org A: a key and the system role. Each is active.
PEOPLE = {"admin": "admin", "ana": "member", "bob": "member", "out": "member"}


def _email(key: str) -> str:
    return f"{key}.{TAG}@{DOMAIN}"


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


APP = {"screens/App.tsx": "export default function App() { return null }\n"}
APP_TWO = {"screens/App.tsx": "export default function App() { return 2 }\n",
           "lib/util.ts": "export const two = 2\n"}
TOOL = {"SKILL.md": "# Count\n", "tool.json": "{}", "main.py": "print(1)\n",
        "requirements.lock": "", "smoke.json": "{}"}


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    a, b = p.org_a, p.org_b
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": a})
        c.execute(text("SELECT provision_org_roles(:o)"), {"o": a})
        roles = {str(slug): str(rid) for slug, rid in c.execute(text(
            "SELECT slug, id FROM org_role WHERE organization_id = CAST(:o AS uuid)"),
            {"o": a}).all()}
        for key, role in PEOPLE.items():
            uid = c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id"),
                {"e": _email(key), "o": a}).scalar()
            c.execute(text(
                "INSERT INTO user_role (user_id, role_id, organization_id) "
                "VALUES (:u, CAST(:r AS uuid), CAST(:o AS uuid))"),
                {"u": uid, "r": roles[role], "o": a})
    yield SimpleNamespace(p=p, a=a, b=b)
    like = f"%.{TAG}@{DOMAIN}"
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE owner_email LIKE :t"), {"t": like}).all()]
        for table, col in (("app_audit", "app_id"), ("package_install", "app_id"),
                           ("studio_objects", "package_id"), ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE owner_email LIKE :t"), {"t": like})
        c.execute(text("DELETE FROM org_settings WHERE key = :k AND organization_id = ANY("
                       "CAST(:orgs AS uuid[]))"), {"k": code_right.SETTING_KEY, "orgs": [a, b]})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": like})


@pytest.fixture(autouse=True)
def _each(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The resolver reads ``app_user`` on a bound session. The code setting
    starts with ana and bob as the writers, not paused. The package host is
    on for both orgs, so a publish moves the private install."""
    import acb_auth.access as access_mod

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{world.a},{world.b}")
    access_mod.invalidate()
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_settings WHERE key = :k AND organization_id = ANY("
                       "CAST(:orgs AS uuid[]))"),
                  {"k": code_right.SETTING_KEY, "orgs": [world.a, world.b]})
    _run(world, lambda: _writers(world, ["ana", "bob"]))


async def _writers(world: Any, keys: list[str]) -> None:
    async with tenant_session(world.a) as db:
        await code_right.save_writers(db, writers=[_email(k) for k in keys], by=_email("admin"))


async def _pause(world: Any) -> None:
    async with tenant_session(world.a) as db:
        await code_right.pause_code(db, by=_email("admin"))


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], "RLS is bypassed"


class _Request:
    """The parts of a request that a body handler reads."""

    def __init__(self, payload: Any = None) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "PUT", {}
        self.query_params: dict[str, str] = {}
        self.url = SimpleNamespace(path="/studio/packages")

    async def stream(self) -> Any:
        yield self._raw


def _user(key: str, org: str, *, publish_right: bool = False) -> UserContext:
    grants = ["feature:studio", "studio:publish"] if publish_right else ["feature:studio"]
    return UserContext(email=_email(key), role=UserRole.EMPLOYEE,
                       access=build_access(grants), organization_id=org)


def _manifest(mid: str) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": "Visits", "purpose": "Track install visits.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:visit.list"},
                    *({"id": f"visit_{v}", "uses": f"object:visit.{v}"}
                      for v in ("get", "create", "update", "delete"))],
    }


async def _call(user: UserContext, fn: Callable[..., Awaitable[Any]], **kwargs: Any) -> Any:
    """Call a real handler with the org of *user* bound, as the auth layer does.
    Answers the result, or the HTTPException."""
    token = bind_tenant(user.organization_id)
    try:
        return await fn(user=user, **kwargs)
    except HTTPException as exc:
        return exc
    finally:
        release_tenant(token)


async def _create(user: UserContext) -> str:
    mid = f"g8b{TAG}-{uuid.uuid4().hex[:6]}"
    made = await _call(user, packages.create_package, request=_Request(_manifest(mid)))
    assert not isinstance(made, HTTPException), made.detail
    return str(made["package"]["id"])


async def _put(user: UserContext, pid: str, files: Any, based_on: str | None = None) -> Any:
    return await _call(user, packages.save_draft_files, package_id=pid,
                       request=_Request(files), based_on=based_on)


async def _publish(user: UserContext, pid: str, **body: Any) -> Any:
    return await _call(user, packages.publish, package_id=pid,
                       request=_Request({"notes": "", **body}))


async def _store_publish(org: str, member: str, pid: str, files: dict[str, str]) -> Any:
    """A version with explicit files, as the build of a stored tool writes it."""
    async with tenant_session(org) as db:
        return await store.publish_version(db, member, pid, "", catalog={}, files=files)


def _versions(world: Any, pid: str) -> list[tuple[Any, ...]]:
    with world.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT version, files, files_sha256, review_status FROM app_versions "
            "WHERE app_id = CAST(:p AS uuid) ORDER BY version"), {"p": pid}).all()]


def _draft(world: Any, pid: str) -> tuple[Any, Any]:
    with world.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT draft_files, draft_files_sha256 FROM apps WHERE id = CAST(:p AS uuid)"),
            {"p": pid}).one()
    return row[0], row[1]


def _counts(world: Any, pid: str) -> tuple[int, int, list[tuple[Any, ...]]]:
    """The audit rows, the versions, and each install with its version."""
    with world.p.admin_engine.connect() as c:
        audits = c.execute(text("SELECT count(*) FROM app_audit WHERE app_id = CAST(:p AS uuid)"),
                           {"p": pid}).scalar()
        versions = c.execute(text(
            "SELECT count(*) FROM app_versions WHERE app_id = CAST(:p AS uuid)"),
            {"p": pid}).scalar()
        installs = [tuple(r) for r in c.execute(text(
            "SELECT scope_kind, version FROM package_install WHERE app_id = CAST(:p AS uuid) "
            "ORDER BY scope_kind"), {"p": pid}).all()]
    return int(audits), int(versions), installs


def _is_http(got: Any, status: int, code: str) -> bool:
    return isinstance(got, HTTPException) and got.status_code == status and isinstance(
        got.detail, dict) and got.detail.get("code") == code


# ── 1 and 9. A writer publishes the draft files ────────────────────────────


def test_r8_a_writer_publishes_the_draft_files(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        published = await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        approvals = await _call(admin, packages.list_approvals, state=None)
        async with tenant_session(world.a) as db:
            live = await store.runnable_tool_files(db, ana.email, pid)
        return pid, saved, published, approvals, live

    pid, saved, published, approvals, live = _run(world, go)
    assert not isinstance(published, HTTPException), published.detail
    assert published["version"]["version"] == 1
    assert _versions(world, pid) == [(1, APP, _sha(APP), "auto")]
    assert saved["draft_files_sha256"] == _sha(APP) == _draft(world, pid)[1]
    assert _counts(world, pid)[2] == [("private", 1)]
    assert not isinstance(approvals, HTTPException), approvals.detail
    assert pid not in json.dumps(approvals, default=str), "an auto version is not listed"
    # Decision 3: a version of TS files is no stored tool.
    assert live is not None and live.version == 1
    assert (live.files, live.files_sha256) == (None, None)


# ── 2. The gate refuses a publish of draft files ───────────────────────────


def test_r8_a_publish_without_the_right_writes_nothing(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        await _writers(world, ["bob"])
        before = _counts(world, pid)
        refused = await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        return pid, before, refused

    pid, before, refused = _run(world, go)
    assert _is_http(refused, 403, "code_off"), refused
    assert _counts(world, pid) == before == (before[0], 0, [])
    assert _draft(world, pid) == (APP, _sha(APP))


def test_r8_a_paused_org_refuses_a_publish_of_draft_files(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        one = await _publish(ana, pid, files_based_on=first["draft_files_sha256"])
        second = await _put(ana, pid, APP_TWO, based_on=first["draft_files_sha256"])
        await _pause(world)
        before = _counts(world, pid)
        refused = await _publish(ana, pid, files_based_on=second["draft_files_sha256"])
        return pid, one, before, refused

    pid, one, before, refused = _run(world, go)
    assert not isinstance(one, HTTPException), one.detail
    assert _is_http(refused, 403, "code_paused"), refused
    after = _counts(world, pid)
    assert after == before and after[1] == 1 and after[2] == [("private", 1)]
    # A published version stays published after the pause (decision 2).
    assert _versions(world, pid) == [(1, APP, _sha(APP), "auto")]


# ── 3 and decision 4. No files, no gate ────────────────────────────────────


def test_r8_without_the_right_a_clear_and_a_manifest_publish_go_on(world) -> None:
    ana, out = _user("ana", world.a), _user("out", world.a)

    async def go() -> Any:
        plain = await _create(out)
        out_publish = await _publish(out, plain)
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        await _writers(world, ["bob"])
        refused = await _put(ana, pid, APP_TWO, based_on=saved["draft_files_sha256"])
        cleared = await _put(ana, pid, {}, based_on=saved["draft_files_sha256"])
        published = await _publish(ana, pid)
        return plain, out_publish, pid, refused, cleared, published

    plain, out_publish, pid, refused, cleared, published = _run(world, go)
    assert not isinstance(out_publish, HTTPException), out_publish.detail
    assert _versions(world, plain) == [(1, None, None, "auto")]
    assert _is_http(refused, 403, "code_off"), refused
    assert not isinstance(cleared, HTTPException), cleared.detail
    assert cleared["files"] == {} and cleared["draft_files_sha256"] is None
    # The clear asks no gate, so its answer cannot say the right. GET says it.
    assert not isinstance(published, HTTPException), published.detail
    assert _versions(world, pid) == [(1, None, None, "auto")]
    assert _draft(world, pid) == (None, None)


# ── 4 and 5. The tool rule ─────────────────────────────────────────────────


def test_r8_a_ts_draft_onto_a_stored_tool_is_refused(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        tool = await _create(ana)
        await _store_publish(world.a, ana.email, tool, TOOL)
        saved = await _put(ana, tool, APP)
        before = _counts(world, tool)
        with_files = await _publish(ana, tool, files_based_on=saved["draft_files_sha256"])
        await _put(ana, tool, {}, based_on=saved["draft_files_sha256"])
        manifest_only = await _publish(ana, tool)
        screen = await _create(ana)
        first = await _put(ana, screen, APP)
        one = await _publish(ana, screen, files_based_on=first["draft_files_sha256"])
        await _put(ana, screen, {}, based_on=first["draft_files_sha256"])
        two = await _publish(ana, screen)
        return tool, before, with_files, manifest_only, screen, one, two

    tool, before, with_files, manifest_only, screen, one, two = _run(world, go)
    for got in (with_files, manifest_only):
        assert _is_http(got, 409, "sandbox_tool_publish_refused"), got
    assert _counts(world, tool) == before
    assert _versions(world, tool) == [(1, TOOL, _sha(TOOL), "auto")]
    assert not isinstance(one, HTTPException) and not isinstance(two, HTTPException)
    assert _versions(world, screen) == [(1, APP, _sha(APP), "auto"), (2, None, None, "auto")]


# ── 6. The rollback ────────────────────────────────────────────────────────


def test_r8_a_rollback_writes_the_files_back_and_the_hash_saves(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        await _publish(ana, pid)  # v1: no files
        first = await _put(ana, pid, APP)
        await _publish(ana, pid, files_based_on=first["draft_files_sha256"])  # v2: APP
        second = await _put(ana, pid, APP_TWO, based_on=first["draft_files_sha256"])
        await _publish(ana, pid, files_based_on=second["draft_files_sha256"])  # v3: APP_TWO
        async with tenant_session(world.a) as db:
            back = await store.rollback(db, ana.email, pid, 2, catalog={}, author=store.NO_HISTORY, studio_held=True)
        after_ts = _draft(world, pid)
        saved = await _put(ana, pid, {"screens/App.tsx": "export {}\n"},
                           based_on=after_ts[1])
        async with tenant_session(world.a) as db:
            cleared = await store.rollback(db, ana.email, pid, 1, catalog={}, author=store.NO_HISTORY, studio_held=True)
        after_none = _draft(world, pid)
        await _pause(world)
        try:
            async with tenant_session(world.a) as db:
                await store.rollback(db, ana.email, pid, 3, catalog={}, author=store.NO_HISTORY, studio_held=True)
            refused = None
        except store.CodeRefused as exc:
            refused = exc.code
        return pid, second, back, after_ts, saved, cleared, after_none, refused

    pid, second, back, after_ts, saved, cleared, after_none, refused = _run(world, go)
    assert second["draft_files_sha256"] == _sha(APP_TWO)
    assert back.version == 4 and after_ts == (APP, _sha(APP))
    assert not isinstance(saved, HTTPException), saved.detail
    assert cleared.version == 5 and after_none == (None, None)
    assert refused == "code_paused"
    rows = _versions(world, pid)
    assert [r[0] for r in rows] == [1, 2, 3, 4, 5], "the refused rollback wrote no version"
    assert rows[3][1:3] == (APP, _sha(APP)) and rows[4][1:3] == (None, None)
    assert _draft(world, pid) == (None, None)


def test_r8_a_rollback_to_a_tool_version_leaves_the_draft_files(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        await _store_publish(world.a, ana.email, pid, TOOL)
        await _store_publish(world.a, ana.email, pid, {**TOOL, "main.py": "print(2)\n"})
        await _put(ana, pid, APP)
        await _writers(world, ["bob"])
        async with tenant_session(world.a) as db:
            back = await store.rollback(db, ana.email, pid, 1, catalog={}, author=store.NO_HISTORY, studio_held=False)
        return pid, back

    pid, back = _run(world, go)
    assert back.version == 3
    assert _draft(world, pid) == (APP, _sha(APP))
    assert _versions(world, pid)[2][1:3] == (TOOL, _sha(TOOL))


# ── 7. The hash of the draft files ─────────────────────────────────────────


def test_r8_a_stale_files_based_on_is_409(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        await _put(ana, pid, APP_TWO, based_on=first["draft_files_sha256"])
        stale = await _publish(ana, pid, files_based_on=first["draft_files_sha256"])
        return pid, stale

    pid, stale = _run(world, go)
    assert _is_http(stale, 409, "draft_changed"), stale
    assert _versions(world, pid) == []


# ── 8. Two orgs ────────────────────────────────────────────────────────────


def test_r8_org_b_never_reads_or_publishes_the_files_of_org_a(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    ana_in_b = _user("ana", world.b)

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        out: dict[str, Any] = {"route": await _publish(ana_in_b, pid)}
        async with tenant_session(world.b) as db:
            out["publish"] = await store.publish_version(db, ana.email, pid, "", catalog={},
                                                         studio_held=True)
            out["rollback"] = await store.rollback(db, ana.email, pid, 1, catalog={},
                                                   author=store.NO_HISTORY,
                                                   studio_held=True)
            out["live"] = await store.runnable_tool_files(db, ana.email, pid)
            out["versions"] = (await db.execute(text(
                "SELECT files FROM app_versions WHERE app_id = CAST(:p AS uuid)"),
                {"p": pid})).all()
            out["paths"] = (await db.execute(text(store._REVIEW_FILE_PATHS_SQL),
                                             {"id": pid, "v": 1})).all()
            out["draft"] = (await db.execute(text(
                "SELECT draft_files FROM apps WHERE id = CAST(:p AS uuid)"), {"p": pid})).all()
        return pid, out

    pid, out = _run(world, go)
    assert isinstance(out["route"], HTTPException) and out["route"].status_code == 404
    assert out["route"].detail == NOT_FOUND
    assert out["publish"] is None and out["rollback"] is None and out["live"] is None
    assert out["versions"] == [] and out["paths"] == [] and out["draft"] == []
    assert _versions(world, pid) == [(1, APP, _sha(APP), "auto")]


# ── Decision 5. No approval of a TS version yet ────────────────────────────


def test_r8_an_approve_of_a_ts_version_is_409_review_conflict(world) -> None:
    """The request refuses a TS version (G8b review, P3), so the test makes a
    ``pending`` TS version by hand, as a row from before this rule would be."""
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_versions SET review_status = 'pending' "
                           "WHERE app_id = CAST(:p AS uuid) AND version = 1"), {"p": pid})
        approve = await _call(admin, packages.approve_approval, request=_Request(),
                              package_id=pid, version="1")
        plain = await _create(ana)
        await _publish(ana, plain)
        await _call(ana, packages.request_approval, package_id=plain, version="1")
        control = await _call(admin, packages.approve_approval, request=_Request(),
                              package_id=plain, version="1")
        return pid, approve, plain, control

    pid, approve, plain, control = _run(world, go)
    assert _is_http(approve, 409, "review_conflict"), approve
    assert approve.detail["message"] == store.SCREEN_REVIEW_WAITS
    assert _versions(world, pid) == [(1, APP, _sha(APP), "pending")]
    assert not isinstance(control, HTTPException), control.detail
    assert _versions(world, plain) == [(1, None, None, "approved")]


# ── G8b review, P3. No request of a TS version ────────────────────────────


def test_r8_a_request_of_a_ts_version_is_409_and_writes_nothing(world) -> None:
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        before = _counts(world, pid)
        asked = await _call(ana, packages.request_approval, package_id=pid, version="1")
        after = _counts(world, pid)
        tool = await _create(ana)
        await _store_publish(world.a, ana.email, tool, TOOL)
        tool_asked = await _call(ana, packages.request_approval, package_id=tool, version="1")
        plain = await _create(ana)
        await _publish(ana, plain)
        plain_asked = await _call(ana, packages.request_approval, package_id=plain, version="1")
        approvals = await _call(admin, packages.list_approvals, state=None)
        return pid, before, asked, after, tool, tool_asked, plain, plain_asked, approvals

    pid, before, asked, after, tool, tool_asked, plain, plain_asked, approvals = _run(world, go)
    assert _is_http(asked, 409, "review_conflict"), asked
    assert asked.detail["message"] == store.SCREEN_REVIEW_WAITS
    assert after == before, "the refused request wrote no audit row"
    assert _versions(world, pid) == [(1, APP, _sha(APP), "auto")]
    for got in (tool_asked, plain_asked):
        assert not isinstance(got, HTTPException), got.detail
        assert got["review_status"] == "pending"
    assert _versions(world, tool)[0][3] == "pending"
    assert _versions(world, plain)[0][3] == "pending"
    listed = json.dumps(approvals, default=str)
    assert pid not in listed and tool in listed and plain in listed


# ── G8b review, P2. A publish names the draft files, or copies none ────────


def test_r8_a_publish_of_draft_files_needs_their_hash(world) -> None:
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        before = _counts(world, pid)
        unnamed = await _publish(ana, pid)
        after = _counts(world, pid)
        named = await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        plain = await _create(ana)
        plain_one = await _publish(ana, plain)
        built = await _create(ana)
        await _put(ana, built, APP)
        explicit = await _store_publish(world.a, ana.email, built, TOOL)
        return pid, before, unnamed, after, named, plain, plain_one, built, explicit

    pid, before, unnamed, after, named, plain, plain_one, built, explicit = _run(world, go)
    assert _is_http(unnamed, 409, "draft_changed"), unnamed
    assert unnamed.detail["message"] == store.DRAFT_FILES_UNNAMED_TEXT
    assert unnamed.detail["reason"] == "files_unnamed", "G16a, task 4887: not a race"
    assert after == before == (before[0], 0, []), "no version, no audit row, no install"
    assert not isinstance(named, HTTPException), named.detail
    assert _versions(world, pid) == [(1, APP, _sha(APP), "auto")]
    assert not isinstance(plain_one, HTTPException), plain_one.detail
    assert _versions(world, plain) == [(1, None, None, "auto")]
    # An explicit files= (the build of persist_tool) reads no draft.
    assert explicit is not None and explicit.version == 1
    assert _versions(world, built) == [(1, TOOL, _sha(TOOL), "auto")]
    assert _draft(world, built) == (APP, _sha(APP))


# ── STU-IDE-PUB (task 5989). The body that the Studio editor posts ────────


async def _editor_body(user: UserContext, pid: str, notes: str = "  v1  ") -> dict[str, Any]:
    """The body of ``publishDraft`` in ``src/lib/studio/publish.ts``, built as the
    editor builds it: the notes trimmed, ``based_on`` from the draft read, and
    ``files_based_on`` from the files read, with no key for a draft with no files."""
    pkg = await _call(user, packages.get_package, package_id=pid)
    read = await _call(user, packages.get_draft_files, package_id=pid)
    assert not isinstance(pkg, HTTPException) and not isinstance(read, HTTPException)
    body: dict[str, Any] = {"notes": notes.strip(), "based_on": pkg["package"]["manifest_hash"]}
    if read["draft_files_sha256"]:
        body["files_based_on"] = read["draft_files_sha256"]
    return body


async def _post_publish(user: UserContext, pid: str, body: dict[str, Any]) -> Any:
    return await _call(user, packages.publish, package_id=pid, request=_Request(body))


def test_r8_the_editor_body_publishes_an_app_with_code(world) -> None:
    """The fault: the editor sent {notes, based_on} only, so every app with code got 409."""
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        await _put(ana, pid, APP)
        old = await _post_publish(ana, pid, {"notes": "", "based_on": (await _editor_body(ana, pid))["based_on"]})
        body = await _editor_body(ana, pid)
        return pid, old, body, await _post_publish(ana, pid, body)

    pid, old, body, got = _run(world, go)
    assert _is_http(old, 409, "draft_changed") and old.detail["reason"] == "files_unnamed", old
    assert set(body) == {"notes", "based_on", "files_based_on"}
    assert not isinstance(got, HTTPException), got.detail
    assert _versions(world, pid) == [(1, APP, _sha(APP), "auto")]


def test_r8_the_editor_body_with_a_stale_files_hash_is_409(world) -> None:
    """The member saw one version of the files. Mira then wrote another. Nothing goes live."""
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        first = await _put(ana, pid, APP)
        body = await _editor_body(ana, pid)
        assert body["files_based_on"] == first["draft_files_sha256"]
        await _put(ana, pid, APP_TWO, based_on=first["draft_files_sha256"])
        return pid, await _post_publish(ana, pid, body)

    pid, got = _run(world, go)
    assert _is_http(got, 409, "draft_changed"), got
    assert got.detail.get("reason") != "files_unnamed"
    assert _versions(world, pid) == []


def test_r8_the_editor_body_of_an_app_with_no_files_names_no_files_hash(world) -> None:
    """A draft with no files reads ``draft_files_sha256`` null. The editor then sends no
    ``files_based_on``. The hash of an empty map is NOT the answer: the store compares with null."""
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        body = await _editor_body(ana, pid)
        empty = await _post_publish(ana, pid, {**body, "files_based_on": hashlib.sha256(b"{}").hexdigest()})
        return pid, body, empty, await _post_publish(ana, pid, body)

    pid, body, empty, got = _run(world, go)
    assert "files_based_on" not in body
    assert _is_http(empty, 409, "draft_changed"), empty
    assert not isinstance(got, HTTPException), got.detail
    assert _versions(world, pid) == [(1, None, None, "auto")]


# ── G16b: a chat publishes the files that its plan card names ──────────────


class _Plans:
    """The tenant Redis client of the plan record, in memory."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def setex(self, k: Any, seconds: int, value: str) -> bool:
        self.data[k.value] = value
        return True

    async def mget(self, keys: Any) -> list[Any]:
        return [self.data.get(k.value) for k in keys]

    async def delete(self, *keys: Any) -> int:
        return sum(self.data.pop(k.value, None) is not None for k in keys)


@pytest.fixture
def chat(world, monkeypatch):
    """The Studio tools of ana, over the REAL Studio router, in a clear chat.
    Each card answers Approve."""
    app = FastAPI()
    app.include_router(studio_router)

    async def as_member(request: Request) -> UserContext:
        return UserContext(email=request.headers.get("X-User-Email", ""), role=UserRole.EMPLOYEE,
                           access=build_access(["feature:studio"]), organization_id=world.a)

    app.dependency_overrides[get_current_user] = as_member
    real = httpx.AsyncClient
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.ASGITransport(app=app), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: _email("ana"))
    monkeypatch.setattr(st, "_run_org", lambda: world.a)
    plans = _Plans()
    monkeypatch.setattr(st, "_plan_redis", lambda: plans)
    monkeypatch.setattr(st, "_UNWITHDRAWN", {})
    cards: list[str] = []

    async def card(title, detail="", context="", **kw):
        cards.append(str(context))
        return True

    async def clear(ctx=None) -> bool:
        return False

    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    monkeypatch.setattr(egress, "write_must_show_card", clear)
    monkeypatch.setattr(egress, "chat_is_held", clear)
    return SimpleNamespace(cards=cards, plans=plans)


def test_r8_a_chat_publishes_the_files_that_its_plan_card_names(world, chat,
                                                               app_engine) -> None:  # noqa: F811
    """G16b acceptance 1, 5 and 7, on the real routes and store. The plan with
    the package id names the files, and the publish sends the recorded hash,
    so version 1 holds them. The publish ends the plan, so a file save is
    refused. A new plan opens the save, and the save changes the files after
    that plan, so the next publish writes nothing."""
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    pieces = [{"need": "scan a barcode", "source": "custom", "kind": "screen",
               "gap": "No block scans a barcode."}]
    patch = [{"path": "screens/App.tsx", "op": "patch", "find": "return null",
              "replace": "return 2"}]

    async def go() -> dict[str, Any]:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        token = bind_tenant(world.a)
        try:
            reply = await st._pkg_get(f"{st.PACKAGES_PATH}/{pid}")
            assert reply.ok, (reply.status, reply.data)
            manifest = st._package_of(reply)["manifest"]
            plan = await st.studio_plan(manifest, pieces, package_id=pid)
            first = await st.studio_publish(pid)
            ended = await st.studio_file_save(pid, saved["draft_files_sha256"], patch)
            again = await st.studio_plan(manifest, pieces, package_id=pid)
            edit = await st.studio_file_save(pid, saved["draft_files_sha256"], patch)
            second = await st.studio_publish(pid)
        finally:
            release_tenant(token)
        return {"pid": pid, "saved": saved, "plan": plan, "first": first, "ended": ended,
                "again": again, "edit": edit, "second": second}

    got = _run(world, go)
    pid, sha = got["pid"], got["saved"]["draft_files_sha256"]
    assert got["plan"]["decision"] == "approved", got["plan"]
    assert f"hash {sha[:12]}" in chat.cards[0] and "- «screens/App.tsx»: 1 line" in chat.cards[0]
    assert got["first"]["ok"] is True and got["first"]["version"] == 1, got["first"]
    [(version, files, files_sha, status)] = _versions(world, pid)
    assert (version, files, files_sha, status) == (1, APP, sha, "auto")
    assert got["ended"]["ok"] is False
    assert got["ended"]["errors"][0]["message"] == st._FILES_NO_PLAN
    assert got["again"]["decision"] == "approved" and got["edit"]["ok"] is True, got["edit"]
    second = got["second"]
    assert second["ok"] is False and second["code"] == "draft_changed", second
    assert second["errors"][0]["message"] == st._PKG_FILES_MOVED
    assert len(_versions(world, pid)) == 1, "the file save after the plan published nothing"


# ── The publish card of the code-first flow ────────────────────────────────


def test_r8_one_version_gives_its_files_to_its_owner_only(world, app_engine) -> None:  # noqa: F811
    """``GET /studio/packages/{id}/versions/{n}?files=1``: the files of THAT version, not of the draft and
    not of the live one. Without the key, the answer holds none. Another member, and the same address in
    another org, read nothing."""
    _assert_non_priv(app_engine)
    ana, bob, ana_in_b = _user("ana", world.a), _user("bob", world.a), _user("ana", world.b)

    async def go() -> dict[str, Any]:
        pid = await _create(ana)
        await _publish(ana, pid)  # version 1 holds no files
        saved = await _put(ana, pid, APP)
        await _publish(ana, pid, files_based_on=saved["draft_files_sha256"])
        await _put(ana, pid, APP_TWO, based_on=saved["draft_files_sha256"])

        async def read(user: UserContext, version: str, **kw: Any) -> Any:
            return await _call(user, packages.get_version, package_id=pid, version=version, **kw)

        out = {"one": await read(ana, "1", files="1"), "two": await read(ana, "2", files="1"),
               "plain": await read(ana, "2"), "bob": await read(bob, "2", files="1"),
               "b": await read(ana_in_b, "2", files="1"), "none": await read(ana, "9", files="1")}
        async with tenant_session(world.b) as db:
            out["store_b"] = await store.version_files(db, ana.email, pid, 2)
        async with tenant_session(world.a) as db:
            out["store_bob"] = await store.version_files(db, bob.email, pid, 2)
        return out

    got = _run(world, go)
    assert got["one"]["files"] == {} and got["two"]["files"] == APP
    assert got["two"]["version"]["version"] == 2 and "manifest" in got["two"]["version"]
    assert "files" not in got["plain"]
    for key in ("bob", "b", "none"):
        assert isinstance(got[key], HTTPException) and got[key].status_code == 404, (key, got[key])
    assert got["store_b"] == {} and got["store_bob"] == {}


def test_r8_the_publish_card_publishes_what_it_showed_or_nothing(
    world, app_engine, monkeypatch,  # noqa: F811
) -> None:
    """The code-first flow on the real routes and store. The first publish and an update each show one card,
    and no plan card shows. A save that lands while the card is open is never published, though the member
    pressed Publish: the store compares the two hashes of the card under its row lock. The next card says
    what changed since. Mutation: send the hash of a read after the card -> red (version 3 holds the
    files that no card showed)."""
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", world.a)
    app = FastAPI()
    app.include_router(studio_router)

    async def as_member(request: Request) -> UserContext:
        return UserContext(email=request.headers.get("X-User-Email", ""), role=UserRole.EMPLOYEE,
                           access=build_access(["feature:studio"]), organization_id=world.a)

    app.dependency_overrides[get_current_user] = as_member
    real = httpx.AsyncClient
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.ASGITransport(app=app), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: _email("ana"))
    monkeypatch.setattr(st, "_run_org", lambda: world.a)
    plans = _Plans()
    monkeypatch.setattr(st, "_plan_redis", lambda: plans)
    monkeypatch.setattr(st, "_UNWITHDRAWN", {})
    cards: list[dict[str, Any]] = []
    during: list[Callable[[], Awaitable[Any]]] = []

    async def card(title, detail="", context="", **kw):
        cards.append({"title": title, "context": str(context), **kw})
        if during:
            await during.pop()()
        return True

    async def clear(ctx=None) -> bool:
        return False

    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    monkeypatch.setattr(egress, "write_must_show_card", clear)
    monkeypatch.setattr(egress, "chat_is_held", clear)

    unseen = {**APP_TWO, "screens/Secret.tsx": "export default () => null\n"}

    async def go() -> dict[str, Any]:
        pid = await _create(ana)
        saved = await _put(ana, pid, APP)
        token = bind_tenant(world.a)
        try:
            first = await st.studio_publish(pid)
            same = await st.studio_publish(pid)
            two = await _put(ana, pid, APP_TWO, based_on=saved["draft_files_sha256"])

            async def race() -> None:
                landed = await _put(ana, pid, unseen, based_on=two["draft_files_sha256"])
                assert not isinstance(landed, HTTPException), landed.detail

            during.append(race)
            raced = await st.studio_publish(pid)
            after_race = len(_versions(world, pid))
            update = await st.studio_publish(pid)
        finally:
            release_tenant(token)
        return {"pid": pid, "first": first, "same": same, "raced": raced, "after": after_race,
                "update": update}

    got = _run(world, go)
    pid = got["pid"]
    assert got["first"]["ok"] and got["first"]["version"] == 1, got["first"]
    assert got["same"]["ok"] is False and "live already" in got["same"]["errors"][0]["message"], got["same"]
    assert got["raced"]["ok"] is False and got["raced"]["errors"][0]["message"] == st._PUBLISH_MOVED, got["raced"]
    assert got["after"] == 1, "the raced publish wrote nothing"
    assert got["update"]["ok"] and got["update"]["version"] == 2, got["update"]
    assert [c["title"] for c in cards] == ["Publish Visits?", "Publish version 2 of Visits?",
                                           "Publish version 2 of Visits?"]
    assert all(c["plan"]["kind"] == "publish" for c in cards)
    texts = [r["text"] for c in cards[1:2] for g in c["plan"]["groups"] for r in g["rows"]]
    assert "Secret" not in texts and "Secret" in [r["text"] for r in cards[2]["plan"]["groups"][0]["rows"]]
    assert cards[2]["plan"]["since"] == ["Secret: new screen"]
    assert [(v, files) for v, files, _sha256, _r in _versions(world, pid)] == [(1, APP), (2, unseen)]
