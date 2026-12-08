"""WS-STU G16a (task 4787): the file tools of Mira on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/G16.md``, section G16a. Code:
``studio_files``, ``studio_file_save`` and ``code_right_writable`` in
``packages/acb_skills/acb_skills/studio_tools.py``, over the REAL routes
``GET`` and ``PUT /studio/packages/{id}/files`` (G8a) and ``GET
/studio/settings/code/mine`` (G16a). The hermetic half is
``test_studio_code_tools.py``.

The tools run as they do in a chat. They call the routes over HTTP: an
``httpx.ASGITransport`` carries each request into a FastAPI app that holds the
REAL Studio router. The app reads the member from ``X-User-Email``, as the
internal bearer path of the gateway does. The routes ask the real resolver
(``studio/access.members_holding_studio``), and the store calls the real gate
(``code_right.code_refusal``). Each statement runs on a phase-4 promoted
scratch database as the non-privileged app role, so FORCE RLS binds. The
world (the members, their real roles and the writer list) is the world of
``test_studio_draft_files_r8.py``: ana and bob may write code, out may not.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_code_tools_r8.py -v -rs -p no:randomly

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Acceptance (G16a).**

2. ``GET /studio/settings/code/mine`` answers ``writable: true`` for a listed
   member, ``code_off`` for a member who is not listed, and ``code_paused``
   when the org is paused. It answers 404 outside ``STUDIO_ORGS`` and 403
   without ``feature:studio``. It writes nothing.
3. ``studio_file_save`` with a stale ``based_on`` writes nothing and answers
   ``draft_changed``, also when the other save lands while the card is open.
   A call with no ``based_on`` sends nothing.
5. A text with a key shape writes nothing, and the answer holds no file text.

**G16b decision D (task 4901).** A file save needs a live approved plan of the
app with a custom screen or module. Each save below first records that plan
(:func:`_planned`), as ``studio_plan`` does after "approved".
``test_r8_a_save_with_no_plan_writes_nothing`` runs the refusal on the real
routes.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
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
from fastapi import FastAPI, Request
from gateway.routes.studio import router as studio_router
from gateway.studio import code_right
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_draft_files_r8 import (  # noqa: F401
    _assert_non_priv,
    _create,
    _email,
    _put,
    _stored,
    _user,
    world,
)

pytestmark = _DB_GATE

APP = "export default function App() {\n  return null\n}\n"
AWS_KEY = "AKIA" + "Q" * 16


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


class _Chat:
    """The member and the org of the run, as the run boundary binds them."""

    def __init__(self) -> None:
        self.email = ""
        self.org = ""
        self.grants: list[str] = ["feature:studio"]


@pytest.fixture
def tool(world, monkeypatch):  # noqa: F811
    """The world of the G8a suite, with ana and bob on the writer list and the
    switch off, and the tools wired to the REAL router as the member of the
    chat. A held chat shows a card that answers Approve, and ``between`` runs
    while the card is open."""
    import acb_auth.access as access_mod

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    access_mod.invalidate()
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_settings WHERE key = :k AND organization_id = ANY("
                       "CAST(:orgs AS uuid[]))"),
                  {"k": code_right.SETTING_KEY, "orgs": [world.a, world.b]})
    chat = _Chat()
    app = FastAPI()
    app.include_router(studio_router)
    seen: list[tuple[str, str]] = []

    async def as_member(request: Request) -> UserContext:
        seen.append((request.method, request.url.path))
        return UserContext(email=request.headers.get("X-User-Email", ""),
                           role=UserRole.EMPLOYEE, organization_id=chat.org,
                           access=build_access(list(chat.grants)))

    app.dependency_overrides[get_current_user] = as_member
    real = httpx.AsyncClient
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.ASGITransport(app=app), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: chat.email)
    monkeypatch.setattr(st, "_run_org", lambda: chat.org)
    plans = _Plans()
    monkeypatch.setattr(st, "_plan_redis", lambda: plans)
    monkeypatch.setattr(st, "_UNWITHDRAWN", {})
    mark = {"held": False}

    async def held(ctx=None) -> bool:
        return mark["held"]

    monkeypatch.setattr(egress, "write_must_show_card", held)
    monkeypatch.setattr(egress, "chat_is_held", held)
    cards: list[dict[str, Any]] = []
    hooks: dict[str, Any] = {"between": None}

    async def card(title, detail="", context="", **kw):
        cards.append({"title": title, "context": str(context)})
        if hooks["between"] is not None:
            await hooks["between"]()
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    t = SimpleNamespace(w=world, a=world.a, b=world.b, chat=chat, cards=cards, hooks=hooks,
                        seen=seen, mark=mark)

    async def writers() -> None:
        async with tenant_session(world.a) as db:
            await code_right.save_writers(db, writers=[_email("ana"), _email("bob")],
                                          by=_email("admin"))

    _run(t, writers)
    return t


class _Plans:
    """The tenant Redis client of the plan record, in memory (G16b)."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def setex(self, k: Any, seconds: int, value: str) -> bool:
        self.data[k.value] = value
        return True

    async def mget(self, keys: Any) -> list[Any]:
        return [self.data.get(k.value) for k in keys]

    async def delete(self, *keys: Any) -> int:
        return sum(self.data.pop(k.value, None) is not None for k in keys)


async def _planned(t: Any, key: str, pid: str) -> None:
    """The approved plan of the app of *pid*, with a custom screen, as the
    member *key* (G16b decision D). It reads the stored manifest through the
    REAL route, as the member."""
    async def record() -> None:
        reply = await st._pkg_get(f"{st.PACKAGES_PATH}/{pid}")
        assert reply.ok, reply.status
        manifest = st._package_of(reply)["manifest"]
        assert await st._record_plan(manifest, pid=pid, custom=("screen",))

    await _as(t, key, record)


def _run(t: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(t.w.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


async def _as(t: Any, key: str, call: Callable[[], Awaitable[Any]]) -> Any:
    """Run one tool *call* as the member *key* of org A, with the org bound as
    the run boundary of a chat binds it."""
    t.chat.org, t.chat.email = t.a, _email(key)
    token = bind_tenant(t.a)
    try:
        return await call()
    finally:
        release_tenant(token)


def _setting_row(t: Any) -> Any:
    with t.w.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT value::text, updated_at, updated_by FROM org_settings "
            "WHERE key = :k AND organization_id = CAST(:o AS uuid)"),
            {"k": code_right.SETTING_KEY, "o": t.a}).all()


async def _mine(t: Any, key: str) -> httpx.Response:
    headers = {"X-User-Email": _email(key)}
    t.chat.org = t.a
    token = bind_tenant(t.a)
    try:
        async with st.httpx.AsyncClient(base_url="http://gw") as client:
            return await client.get(st.CODE_MINE_PATH, headers=headers)
    finally:
        release_tenant(token)


# ── 2. The read route ──────────────────────────────────────────────────────


def test_r8_the_mine_route_answers_the_gate(tool, app_engine, monkeypatch) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    before = _setting_row(tool)

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key in ("ana", "out"):
            resp = await _mine(tool, key)
            out[key] = (resp.status_code, resp.json())
            out[f"{key}_helper"] = await _as(tool, key, st.code_right_writable)
        return out

    got = _run(tool, go)
    assert got["ana"] == (200, {"writable": True, "code": None})
    assert got["out"] == (200, {"writable": False, "code": "code_off"})
    assert got["ana_helper"] is True and got["out_helper"] is False
    assert _setting_row(tool) == before, "a read writes nothing"

    async def pause() -> None:
        async with tenant_session(tool.a) as db:
            await code_right.pause_code(db, by=_email("admin"))

    _run(tool, pause)
    paused = _setting_row(tool)
    got = _run(tool, lambda: _mine(tool, "ana"))
    assert (got.status_code, got.json()) == (200, {"writable": False, "code": "code_paused"})
    assert _run(tool, lambda: _as(tool, "ana", st.code_right_writable)) is False
    assert _setting_row(tool) == paused, "a read writes nothing"
    # Without feature:studio: the router gate answers 403.
    tool.chat.grants = ["feature:chat"]
    assert _run(tool, lambda: _mine(tool, "ana")).status_code == 403
    tool.chat.grants = ["feature:studio"]
    # Outside STUDIO_ORGS: 404.
    monkeypatch.setattr(get_settings(), "studio_orgs", str(tool.b))
    assert _run(tool, lambda: _mine(tool, "ana")).status_code == 404
    assert _setting_row(tool) == paused


# ── The round trip ─────────────────────────────────────────────────────────


def test_r8_a_writer_writes_patches_and_reads_the_files(tool) -> None:
    ana = _user("ana", tool.a)

    async def go() -> tuple[str, Any, Any, Any, Any]:
        pid = await _create(ana)
        await _planned(tool, "ana", pid)
        listed = await _as(tool, "ana", lambda: st.studio_files(pid))
        saved = await _as(tool, "ana", lambda: st.studio_file_save(
            pid, listed["based_on"], [{"path": "screens/App.tsx", "op": "write", "text": APP}]))
        patched = await _as(tool, "ana", lambda: st.studio_file_save(
            pid, saved["based_on"], [{"path": "screens/App.tsx", "op": "patch",
                                      "find": "return null", "replace": "return 1"}]))
        read = await _as(tool, "ana", lambda: st.studio_files(pid, "screens/App.tsx"))
        return pid, listed, saved, patched, read

    pid, listed, saved, patched, read = _run(tool, go)
    assert listed["based_on"] == st.EMPTY_DRAFT and listed["writable"] is True
    assert saved["ok"] is True and patched["ok"] is True, (saved, patched)
    want = {"screens/App.tsx": APP.replace("return null", "return 1")}
    assert _stored(tool.w, pid) == (want, _sha(want))
    assert patched["based_on"] == _sha(want) == read["based_on"]
    assert "return 1" in read["text"] and read["text"].startswith("<<<")
    assert ("PUT", f"/studio/packages/{pid}/files") in tool.seen


# ── 3. A stale based_on writes nothing ─────────────────────────────────────


def test_r8_a_stale_based_on_writes_nothing(tool) -> None:
    ana = _user("ana", tool.a)
    other = {"screens/App.tsx": APP + "// another tab\n"}

    async def go() -> tuple[str, Any, Any, Any]:
        pid = await _create(ana)
        await _planned(tool, "ana", pid)
        first = await _put(ana, pid, {"screens/App.tsx": APP})
        old = first["draft_files_sha256"]
        await _put(ana, pid, other, based_on=old)
        stale = await _as(tool, "ana", lambda: st.studio_file_save(
            pid, old, [{"path": "screens/App.tsx", "op": "write", "text": "x\n"}]))
        before = len(tool.seen)
        empty = await _as(tool, "ana", lambda: st.studio_file_save(
            pid, "", [{"path": "screens/App.tsx", "op": "write", "text": "x\n"}]))
        return pid, stale, empty, tool.seen[before:]

    pid, stale, empty, sent = _run(tool, go)
    assert stale["ok"] is False and stale["code"] == "draft_changed", stale
    assert empty["ok"] is False and sent == [], "no based_on sends nothing"
    assert _stored(tool.w, pid) == (other, _sha(other))


def test_r8_a_stale_based_on_after_own_saves_is_refused_off_the_code_first_flag(tool) -> None:
    """STU-LAND (task 5554). Off STUDIO_CODE_FIRST_ORGS a save keeps the rule of main: a stale based_on
    gives the 409, even when only the saves of this run moved the files, and the store keeps the first save."""
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    ana = _user("ana", tool.a)

    def one(pid: str, based_on: str, name: str):
        async def inner() -> Any:
            with artifact_context_scope():
                bind_artifact_context(no_egress=False, run_id="run-r8-r4-off")
                return await st.studio_file_save(
                    pid, based_on, [{"path": f"screens/{name}.tsx", "op": "write", "text": f"// {name}\n"}])
        return _as(tool, "ana", inner)

    async def go() -> tuple[str, Any, Any]:
        pid = await _create(ana)
        await _planned(tool, "ana", pid)
        first = await one(pid, st.EMPTY_DRAFT, "A")
        second = await one(pid, st.EMPTY_DRAFT, "B")
        return pid, first, second

    pid, first, second = _run(tool, go)
    assert first["ok"] is True, first
    assert second["ok"] is False and second["code"] == "draft_changed", second
    assert "changed_paths" not in second and "note" not in second, second
    assert _stored(tool.w, pid) == ({"screens/A.tsx": "// A\n"}, first["based_on"])


def test_r8_a_stale_based_on_after_own_saves_rebases_on_the_real_store(tool, monkeypatch) -> None:
    """STU-CF-R4 (task 5554). Two saves of one run were sent with the read of the first. The store holds the
    first save, so the second one is stale by it only. The tool reads again and applies once, and both files
    stay. A write of another writer in between gives the fresh based_on and the changed path. The org is on
    STUDIO_CODE_FIRST_ORGS (dark by STU-LAND)."""
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", str(tool.a))
    ana = _user("ana", tool.a)

    def one(pid: str, based_on: str, name: str):
        async def inner() -> Any:
            with artifact_context_scope():
                bind_artifact_context(no_egress=False, run_id="run-r8-r4")
                return await st.studio_file_save(
                    pid, based_on, [{"path": f"screens/{name}.tsx", "op": "write", "text": f"// {name}\n"}])
        return _as(tool, "ana", inner)

    async def go() -> tuple[str, Any, Any, Any, Any]:
        pid = await _create(ana)
        await _planned(tool, "ana", pid)
        first = await one(pid, st.EMPTY_DRAFT, "A")
        second = await one(pid, st.EMPTY_DRAFT, "B")
        await _put(ana, pid, {"screens/A.tsx": "// A\n", "screens/B.tsx": "// B changed elsewhere\n"},
                   based_on=second["based_on"])
        third = await one(pid, first["based_on"], "C")
        return pid, first, second, third, None

    pid, first, second, third, _ = _run(tool, go)
    assert first["ok"] is True and second["ok"] is True, (first, second)
    assert "applied to the fresh files" in second["note"]
    assert third["ok"] is False and third["code"] == "draft_changed"
    assert third["changed_paths"] == ["screens/B.tsx"], third
    assert third["based_on"] == _sha({"screens/A.tsx": "// A\n", "screens/B.tsx": "// B changed elsewhere\n"})
    stored, _hash = _stored(tool.w, pid)
    assert set(stored) == {"screens/A.tsx", "screens/B.tsx"}


def test_r8_a_save_that_lands_while_the_card_is_open_writes_nothing(tool) -> None:
    """The store compares the hash of the read under its row lock. Another
    save lands while the card of a held chat is open, so the PUT of the tool
    gets 409 ``draft_changed`` and the other save stays."""
    ana = _user("ana", tool.a)
    other = {"screens/App.tsx": "// the other tab won\n"}
    tool.mark["held"] = True

    async def go() -> tuple[str, Any]:
        pid = await _create(ana)
        await _planned(tool, "ana", pid)
        first = await _put(ana, pid, {"screens/App.tsx": APP})

        async def between() -> None:
            await _put(ana, pid, other, based_on=first["draft_files_sha256"])

        tool.hooks["between"] = between
        out = await _as(tool, "ana", lambda: st.studio_file_save(
            pid, first["draft_files_sha256"],
            [{"path": "screens/App.tsx", "op": "write", "text": "mine\n"}]))
        return pid, out

    pid, out = _run(tool, go)
    assert len(tool.cards) == 1
    assert out["ok"] is False and out["code"] == "draft_changed" and out["status"] == 409, out
    assert _stored(tool.w, pid) == (other, _sha(other))


# ── The gate ───────────────────────────────────────────────────────────────


def test_r8_a_member_without_the_right_or_a_paused_org_writes_nothing(tool) -> None:
    out_member = _user("out", tool.a)
    ana = _user("ana", tool.a)

    async def go() -> tuple[str, str, Any, Any]:
        pid_out = await _create(out_member)
        await _planned(tool, "out", pid_out)
        refused = await _as(tool, "out", lambda: st.studio_file_save(
            pid_out, st.EMPTY_DRAFT, [{"path": "screens/App.tsx", "op": "write", "text": APP}]))
        pid_ana = await _create(ana)
        await _planned(tool, "ana", pid_ana)
        async with tenant_session(tool.a) as db:
            await code_right.pause_code(db, by=_email("admin"))
        paused = await _as(tool, "ana", lambda: st.studio_file_save(
            pid_ana, st.EMPTY_DRAFT, [{"path": "screens/App.tsx", "op": "write", "text": APP}]))
        return pid_out, pid_ana, refused, paused

    pid_out, pid_ana, refused, paused = _run(tool, go)
    assert refused["ok"] is False and refused["code"] == "code_off", refused
    assert paused["ok"] is False and paused["code"] == "code_paused", paused
    assert _stored(tool.w, pid_out) == (None, None)
    assert _stored(tool.w, pid_ana) == (None, None)


# ── 5. A key shape writes nothing ──────────────────────────────────────────


def test_r8_a_key_shape_is_refused_by_the_tool_and_by_the_store(tool, monkeypatch) -> None:
    """The tool refuses first. With the check of the tool off, the store
    refuses with its own 422. Neither answer holds the file text."""
    ana = _user("ana", tool.a)
    body = f"const key = '{AWS_KEY}'\nexport const LINE = 'private-line-of-the-file'\n"
    change = [{"path": "screens/App.tsx", "op": "write", "text": body}]

    async def go() -> tuple[str, Any, Any]:
        pid = await _create(ana)
        await _planned(tool, "ana", pid)
        first = await _as(tool, "ana", lambda: st.studio_file_save(pid, st.EMPTY_DRAFT, change))
        monkeypatch.setattr(st, "_holds_key", lambda *_a: False)
        second = await _as(tool, "ana", lambda: st.studio_file_save(pid, st.EMPTY_DRAFT, change))
        return pid, first, second

    pid, first, second = _run(tool, go)
    for out in (first, second):
        assert out["ok"] is False, out
        dumped = json.dumps(out)
        assert AWS_KEY not in dumped and "private-line-of-the-file" not in dumped
    assert second["status"] == 422
    assert _stored(tool.w, pid) == (None, None)


# ── G16b decision D: a save needs a plan ───────────────────────────────────


def test_r8_a_save_with_no_plan_writes_nothing(tool) -> None:
    """A writer with no approved plan of the app reads no file and writes
    nothing. A plan of the app of another package opens nothing either."""
    ana = _user("ana", tool.a)
    change = [{"path": "screens/App.tsx", "op": "write", "text": APP}]

    async def go() -> tuple[str, Any, Any, list[tuple[str, str]]]:
        pid = await _create(ana)
        other = await _create(ana)
        before = len(tool.seen)
        bare = await _as(tool, "ana", lambda: st.studio_file_save(pid, st.EMPTY_DRAFT, change))
        sent = tool.seen[before:]
        await _planned(tool, "ana", other)
        crossed = await _as(tool, "ana", lambda: st.studio_file_save(pid, st.EMPTY_DRAFT, change))
        return pid, bare, crossed, sent

    pid, bare, crossed, sent = _run(tool, go)
    for out in (bare, crossed):
        assert out["ok"] is False and out["errors"][0]["message"] == st._FILES_NO_PLAN, out
    assert sent == [("GET", f"/studio/packages/{pid}")], "no file read and no PUT"
    assert _stored(tool.w, pid) == (None, None)
