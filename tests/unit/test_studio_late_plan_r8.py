"""A late "Build it" still counts, on a REAL database (task 6012, R8, HIGH).

Spec: ``project-docs/specs/ai_studio_rows/G16.md``, "A late Build it", and ``chat_run_continuity.md``
§4.12. The hermetic half is ``test_studio_late_plan.py``.

The owner's sequence of 2026-12-10, end to end. The plan card is a real ``request_confirmation`` of the real
``studio_plan``. It parks, and its row and its stored call are real SQL under the non-privileged app role. The
late answer is the real ``respond_user_input`` route, with the real claim. The continuation is the real
``executor._resume_prologue``. The app, its draft and its files are real rows, through the real Studio routes.
The records of the plan and of the late yes are in a PRIVATE real Redis. Only the stream relay and the run
route that starts the continuation are stand-ins (the ``scene`` of ``test_resume_continuation_r8.py``).

R7, each with the mutation that turns it red:

* ``test_r8_a_late_build_it_starts_the_build`` - take ``studio_plan`` off ``late_approve.BUILD_TOOLS``, and
  the answer is the 409 of before, with a second card.
* ``test_r8_a_draft_that_moved_shows_a_new_card`` - drop the hash of the draft from the facts.
* ``test_r8_a_plan_card_that_publishes_takes_no_late_yes`` - bind the facts off the flag.
* ``test_r8_a_late_not_now_closes_the_plan`` - drop ``_close_late_plan`` from the route.
* ``test_r8_nobody_else_gives_the_yes`` - the seam's own checks (the member, the thread and the org).

Run (a PRIVATE ladder database and a PRIVATE Redis, one R8 suite at a time)::

    docker run -d --rm --name late-plan-r8 -p 127.0.0.1:16412:6379 redis:7-alpine
    LINK_R8_REDIS_URL=redis://127.0.0.1:16412/0 TENANT_LADDER_DATABASE_URL=... \\
        uv run pytest tests/unit/test_studio_late_plan_r8.py -v -rs

CI starts that Redis for the link suites (``LINK_R8_REDIS_URL``, database 0). This suite runs FLUSHDB, so it
takes database 9 of it, which no other suite names. Without the database or the Redis, every test here SKIPS,
and ``scripts/ci_unit_guard.py`` reads that skip as a disarmed gate.
"""
# The fixtures imported by name below are redefined as test arguments (F811).
# ruff: noqa: F811
from __future__ import annotations

import asyncio
import contextlib
import copy
import json
import os
import uuid
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("orchestrator.executor")

import httpx
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_run_context, get_settings
from acb_common.assistant_profile import member_typed
from acb_common.db import tenant_session
from acb_common.tenant_redis import TenantRedis
from acb_skills import egress
from acb_skills import studio_tools as st
from fastapi import FastAPI, Request
from gateway.routes.studio import router as studio_router
from gateway.studio import code_right
from sqlalchemy import text

from tests.unit import test_resume_continuation_r8 as resume
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_resume_continuation_r8 import (  # noqa: F401 - the fixtures
    _no_forward_in_the_thread,
    as_app,
    fake_redis,
    liveness,
    no_persist,
    promoted,
    scene,
    world,
)

#: The private Redis of this suite: the one of a person, or database 9 of the one that CI starts.
_LINK = os.environ.get("LINK_R8_REDIS_URL", "").strip()
REDIS_URL = os.environ.get("HELD_R8_REDIS_URL", "").strip() or (
    urlsplit(_LINK)._replace(path="/9").geturl() if _LINK else "")

pytestmark = [
    resume._DB_GATE,
    pytest.mark.skipif(not REDIS_URL, reason="LINK_R8_REDIS_URL unset, and no HELD_R8_REDIS_URL: R8 needs a "
                       "real Redis. A skip is not a pass."),
]

ALICE, BOB, CAROL = resume._ALICE, resume._BOB, resume._CAROL
GAP = [{"need": "scan a barcode", "source": "custom", "kind": "screen", "gap": "No block scans a barcode."}]
SCREEN = "export default function Screen() {\n  return null\n}\n"


def _manifest() -> dict[str, Any]:
    return {
        "studio": 1, "id": f"late-{uuid.uuid4().hex[:10]}", "name": "Visits", "purpose": "Track install visits.",
        "objects": [{"name": "visit", "label": "Visits", "fields": [{"key": "site", "type": "text", "label": "Site"}]}],
        "actions": [{"id": f"visit_{v}", "uses": f"object:visit.{v}"}
                    for v in ("list", "get", "create", "update", "delete")],
        "views": [{"id": "main", "block": "code", "screen": "visits", "title": "Visits"}],
    }


class _Mira:
    """The tool list of a run of Mira: the real ``studio_plan``, as the gate wraps it."""

    def __init__(self) -> None:
        self.default_options = {"tools": [resume._Tool(resume._wrapped(st.studio_plan))]}


@pytest.fixture
def stage(scene, monkeypatch):
    """The scene of a late answer, with the real Studio routes, for Alice of org A on the code-first flow."""
    import acb_auth.access as access_mod

    w, r = scene
    monkeypatch.setattr(resume, "REDIS_URL", REDIS_URL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    for name, value in (("studio_orgs", "*"), ("package_host_orgs", w.org_a), ("studio_code_first_orgs", w.org_a)):
        monkeypatch.setattr(get_settings(), name, value)
    access_mod.invalidate()
    with w.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org_a})
        c.execute(text("SELECT provision_org_roles(:o)"), {"o": w.org_a})
        c.execute(text(
            "INSERT INTO user_role (user_id, role_id, organization_id) "
            "SELECT u.id, r.id, u.organization_id FROM app_user u JOIN org_role r "
            "  ON r.organization_id = u.organization_id AND r.slug = 'member' "
            "WHERE u.email = :e AND u.organization_id = CAST(:o AS uuid) ON CONFLICT DO NOTHING"),
            {"e": ALICE, "o": w.org_a})
    app = FastAPI()
    app.include_router(studio_router)

    async def as_member(request: Request) -> UserContext:
        return UserContext(email=request.headers.get("X-User-Email", ""), role=UserRole.EMPLOYEE,
                           access=build_access(["feature:studio"]), organization_id=w.org_a)

    app.dependency_overrides[get_current_user] = as_member
    real = httpx.AsyncClient
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.ASGITransport(app=app), **kw))
    held = SimpleNamespace(on=False)

    async def read(_ctx: Any = None) -> bool:
        return held.on

    monkeypatch.setattr(egress, "write_must_show_card", read)
    monkeypatch.setattr(egress, "chat_is_held", read)
    monkeypatch.setattr(resume, "_Agent", _Mira)
    monkeypatch.setattr(st, "_current_user_email", lambda: str((get_run_context() or {}).get("user") or ""))
    monkeypatch.setattr(st, "_UNWITHDRAWN", {})
    yield SimpleNamespace(w=w, r=r, tid=w.t_alice, org=w.org_a, held=held, monkeypatch=monkeypatch)


def _run(stage: Any, go: Any) -> Any:
    """*go* with the app engine of the suite and a private Redis."""
    async def main() -> Any:
        client = await resume._client()
        resume._use_redis(stage.monkeypatch, client)
        stage.monkeypatch.setattr(st, "_plan_redis", lambda: TenantRedis(client))
        try:
            async with tenant_engine_scope(stage.w.app_url.render_as_string(hide_password=False)):
                async with tenant_session(stage.org) as db:
                    await code_right.save_writers(db, writers=[ALICE], by=ALICE)
                return await go()
        finally:
            await client.flushdb()
            await client.aclose()

    return asyncio.run(main())


async def _turn(stage: Any, fn: Any, words: str = "") -> Any:
    """One call of a tool in a run of Alice's chat that ends by itself. *words* are what she sent."""
    async def call() -> Any:
        resume._bind_run(stage.tid, stage.org, ALICE)
        with member_typed(words, sent=words, click=not words):
            return await fn()

    return await asyncio.wait_for(asyncio.create_task(call()), 60)


async def _park(stage: Any, manifest: dict[str, Any], pid: str, words: str = "Build me a visits app") -> str:
    """One chat run whose plan card parks. The request id of the card."""
    from orchestrator import stream_relay
    from orchestrator.run_liveness import record_instance_run

    r, tid, org = stage.r, stage.tid, stage.org
    r.store[f"cc:{org}:runactor:{tid}"] = ALICE
    await record_instance_run(tid, {"agent": "orchestrator", "runId": uuid.uuid4().hex, "org": org})
    seen = len(resume._cards(r, tid))

    async def the_run() -> None:
        resume._bind_run(tid, org, ALICE)
        with member_typed(words, sent=words):
            await resume._wrapped(st.studio_plan)(
                manifest=copy.deepcopy(manifest), pieces=copy.deepcopy(GAP), package_id=pid)

    run = asyncio.create_task(the_run())
    stream_relay._DETACHED_TASKS[tid] = run
    with contextlib.suppress(asyncio.CancelledError):
        await asyncio.wait_for(run, timeout=60)
    stream_relay._DETACHED_TASKS.pop(tid, None)
    await r.delete(f"cc:{org}:active:{tid}")
    cards = resume._cards(r, tid)
    assert len(cards) == seen + 1, "the plan card showed"
    rid = cards[-1]["request_id"]
    assert resume._row(stage.w, org, rid)[0] == "parked"
    with stage.w.admin_engine.begin() as c:  # the member answers one hour later
        c.execute(text("UPDATE chat_pending_ask SET asked_at = asked_at - interval '1 hour', "
                       "parked_at = parked_at - interval '1 hour' WHERE request_id = :r"), {"r": rid})
    return rid


async def _new_app(stage: Any, manifest: dict[str, Any]) -> str:
    saved = await _turn(stage, lambda: st.studio_save(copy.deepcopy(manifest)))
    assert saved["ok"], saved
    return str(saved["package_id"])


async def _plan_of(stage: Any, manifest: dict[str, Any]) -> Any:
    return await _turn(stage, lambda: st._approved_plan(manifest))


def _app_row(stage: Any, pid: str) -> tuple[Any, ...]:
    with stage.w.admin_engine.connect() as c:
        return tuple(c.execute(text(
            "SELECT live_version, draft_files, (SELECT count(*) FROM app_versions v WHERE v.app_id = a.id) "
            "FROM apps a WHERE id = CAST(:p AS uuid)"), {"p": pid}).one())


def _titles(stage: Any) -> list[str]:
    return [c["title"] for c in resume._cards(stage.r, stage.tid)]


# ── 1. The owner's sequence ────────────────────────────────────────────────


def test_r8_a_late_build_it_starts_the_build(stage) -> None:
    """Plan, park, "Build it" one hour later, and Mira saves the files. The member saw ONE card. The yes
    publishes nothing, and it is for one use."""
    m = _manifest()

    async def go() -> None:
        pid = await _new_app(stage, m)
        rid = await _park(stage, m, pid)
        stored = resume.pending_ask.read_stored_call(stage.org, rid)
        assert stored is not None and stored["tool"] == "studio_plan" and stored["agent"] == "orchestrator"
        res = await resume._answer(stage.tid, rid, ALICE, stage.org)
        assert isinstance(res, dict) and res["resumed"] is True, res
        await resume._settle()
        assert _titles(stage) == ["Build «Visits»?"], "no second card"
        assert resume._row(stage.w, stage.org, rid) == ("answered", "APPROVE", True)
        assert "Go on with the build now." in resume.NOTES[0] and "do not ask again" in resume.NOTES[0]
        found = await _plan_of(stage, m)
        assert found is not None and found.first is True and found.pid == pid
        assert found.hash == st.manifest_hash(m) and found.custom == ("screen",)
        # Mira goes on in the same run, with no words of the member. No card shows.
        read = await _turn(stage, lambda: st.studio_files(pid))
        saved = await _turn(stage, lambda: st.studio_file_save(pid, read["based_on"], [
            {"path": "screens/visits/index.tsx", "op": "write", "text": SCREEN}]))
        assert saved["ok"], saved
        again = await _turn(stage, lambda: st.studio_plan(copy.deepcopy(m), GAP, pid))
        assert again["ok"] and "decision" not in again and len(_titles(stage)) == 1, again
        live, files, versions = _app_row(stage, pid)
        assert live is None and versions == 0 and files == {"screens/visits/index.tsx": SCREEN}
        # A second press of the same card runs nothing.
        second = await resume._answer(stage.tid, rid, ALICE, stage.org)
        assert getattr(second, "status_code", None) == 409
        await resume._settle()
        assert len(resume.STARTED) == 1

    _run(stage, go)


def test_r8_a_late_build_it_with_no_stored_call_counts_too(stage) -> None:
    """With ``CHAT_RESUME_ORGS`` off, the late yes is the grant of HRD-22. Mira plans again in a new run, and
    the equal card does not show."""
    stage.monkeypatch.setattr(get_settings(), "chat_resume_orgs", "")
    m = _manifest()

    async def go() -> None:
        pid = await _new_app(stage, m)
        rid = await _park(stage, m, pid)
        res = await resume._answer(stage.tid, rid, ALICE, stage.org)
        assert getattr(res, "status_code", None) == 409 and res.detail["error"] == "run_restarted"
        assert "I approved this card after the chat had stopped" in res.detail["resumeMessage"]
        out = await _turn(stage, lambda: resume._wrapped(st.studio_plan)(
            manifest=copy.deepcopy(m), pieces=copy.deepcopy(GAP), package_id=pid))
        assert out["decision"] == "approved" and len(_titles(stage)) == 1, out
        found = await _plan_of(stage, m)
        assert found is not None and found.first is True

    _run(stage, go)


def _plan_for_the_model() -> dict[str, Any]:
    """The plan that the note of the last continuation gives to the model."""
    note = resume.NOTES[-1]
    return json.loads(note.split("<<<approved-plan>>>")[1].split("<<<end-approved-plan>>>")[0])


def test_r8_a_new_app_with_no_saved_draft_goes_on(stage) -> None:
    """The normal order of a new app: plan, park, "Build it" one hour later, and only then the first save. The
    model of the next run gets the WHOLE plan, over 4,000 characters. It saves it, saves the files, edits the
    app, and the member sees one card. P1 of the review of PR 4302. Mutation: give the model the result alone
    -> red."""
    m = _manifest()
    m["purpose"] = "Track each install visit — «site», crew & <cost>. " + "Each visit has a long story. " * 150
    del m["actions"][3:]  # the check adds the record actions, so the plan is not the manifest of the call

    async def go() -> None:
        rid = await _park(stage, m, "")
        assert (await resume._answer(stage.tid, rid, ALICE, stage.org))["resumed"] is True
        await resume._settle()
        assert len(resume.NOTES) == 1 and "Go on with the build now." in resume.NOTES[0]
        plan = _plan_for_the_model()
        found = await _plan_of(stage, m)
        assert found is not None and found.hash == st.manifest_hash(plan) and found.late is True
        assert plan["purpose"] == m["purpose"] and len(json.dumps(plan)) > 4_000

        saved = await _turn(stage, lambda: st.studio_save(copy.deepcopy(plan)))
        assert saved["ok"], saved
        pid = saved["package_id"]
        read = await _turn(stage, lambda: st.studio_files(pid))
        files = await _turn(stage, lambda: st.studio_file_save(pid, read["based_on"], [
            {"path": "screens/visits/index.tsx", "op": "write", "text": SCREEN}]))
        assert files["ok"], files
        edit = {**copy.deepcopy(plan), "purpose": "A shorter purpose."}
        assert (await _turn(stage, lambda: st.studio_save(edit, pid, saved["based_on"])))["ok"], "an edit"
        assert _titles(stage) == ["Build «Visits»?"], "the member saw ONE card"
        assert _app_row(stage, pid)[0] is None and _app_row(stage, pid)[2] == 0, "nothing is live"

    _run(stage, go)


@pytest.mark.parametrize("what", ["the same id", "another id"])
def test_r8_the_yes_is_for_one_plan(stage, what) -> None:
    """The model of the next run makes another manifest. No save of it opens the files, and its own plan shows
    a card."""
    m = _manifest()

    async def go() -> None:
        rid = await _park(stage, m, "")
        assert (await resume._answer(stage.tid, rid, ALICE, stage.org))["resumed"] is True
        await resume._settle()
        other = {**copy.deepcopy(m), "purpose": "Another app."}
        pid = ""
        if what == "another id":
            other["id"] = f"other-{uuid.uuid4().hex[:8]}"
            saved = await _turn(stage, lambda: st.studio_save(copy.deepcopy(other)))
            pid = saved["package_id"]
            out = await _turn(stage, lambda: st.studio_file_save(pid, st.EMPTY_DRAFT, [
                {"path": "screens/visits/index.tsx", "op": "write", "text": SCREEN}]))
            assert out["errors"][0]["message"] == st._FILES_NO_PLAN_FIRST, out
        else:
            out = await _turn(stage, lambda: st.studio_save(copy.deepcopy(other)))
            assert out["ok"] is False and out["errors"][0]["message"] == st._SAVE_NOT_APPROVED, out
        await _park(stage, other, pid)  # it asserts that the card shows
        assert len(_titles(stage)) == 2

    _run(stage, go)


# ── 2. What moved shows a new card ─────────────────────────────────────────


def test_r8_a_draft_that_moved_shows_a_new_card(stage) -> None:
    """The member changed the draft after the card. The late yes writes no plan, and a new card shows the
    draft as it is now, with what changed."""
    m = _manifest()
    now = copy.deepcopy(m)
    now["objects"][0]["fields"].append({"key": "crew", "type": "text", "label": "Crew"})

    async def go() -> None:
        pid = await _new_app(stage, m)
        rid = await _park(stage, m, pid)
        moved = await _turn(stage, lambda: st.studio_save(copy.deepcopy(now), pid, st.manifest_hash(m)))
        assert moved["ok"], moved
        res = await resume._answer(stage.tid, rid, ALICE, stage.org)
        assert isinstance(res, dict) and res["resumed"] is True, res
        await resume._settle()  # the new card gets a Not now
        cards = resume._cards(stage.r, stage.tid)
        assert len(cards) == 2, "a new card showed"
        assert cards[0]["plan"]["notes"] == []
        assert cards[1]["plan"]["notes"] == ["Changed since the last card:", "Visits: new field Crew"]
        assert await _plan_of(stage, m) is None, "the late yes approved nothing"
        # That card got a Not now. So the note of the run hands over no plan, and says the decision.
        [note] = resume.NOTES
        assert "'decision': 'stopped'" in note and "<<<approved-plan>>>" not in note, note
        assert "crew" not in note and st._PLAN_DRAFT_MOVED not in note, note
        assert _app_row(stage, pid)[0] is None

    _run(stage, go)


# ── 3. The yes is the member's own, and it publishes nothing ───────────────


def test_r8_nobody_else_gives_the_yes(stage) -> None:
    m = _manifest()

    async def go() -> None:
        pid = await _new_app(stage, m)
        rid = await _park(stage, m, pid)
        for tid, who, org in ((stage.tid, BOB, stage.org), ("t-other-thread", ALICE, stage.org),
                              (stage.tid, CAROL, stage.w.org_b)):
            got = await resume._answer(tid, rid, who, org)
            assert getattr(got, "status_code", None) in (403, 409), (tid, who)
        assert resume.STARTED == [] and await _plan_of(stage, m) is None
        assert resume._row(stage.w, stage.org, rid)[0] == "parked"

    _run(stage, go)


@pytest.mark.parametrize("why", ["the card publishes", "the chat read outside mail"])
def test_r8_a_plan_card_that_publishes_takes_no_late_yes(stage, why) -> None:
    """Off the flag, Approve of the plan opens a publish. And a chat that read outside mail keeps the rules of
    before. Such a card stores no call and leaves no grant, so the late answer is the 409 of before."""
    m = _manifest()

    async def go() -> None:
        pid = await _new_app(stage, m)
        if why == "the card publishes":
            stage.monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
        else:
            stage.held.on = True
        rid = await _park(stage, m, pid)
        assert resume.pending_ask.read_stored_call(stage.org, rid) is None
        res = await resume._answer(stage.tid, rid, ALICE, stage.org)
        assert getattr(res, "status_code", None) == 409 and res.detail["error"] == "run_restarted"
        assert "I approved this card after" not in res.detail["resumeMessage"], "no grant"
        assert resume.STARTED == [] and await _plan_of(stage, m) is None
        out = await _turn(stage, lambda: st.studio_publish(pid)) if why == "the card publishes" else None
        assert out is None or out["ok"] is False
        assert _app_row(stage, pid)[0] is None, "nothing went live"

    _run(stage, go)


def test_r8_a_late_yes_never_publishes_off_the_flag(stage) -> None:
    """The yes counted on the flag, and then the org left it. The plan starts a build, so it opens no
    publish."""
    m = _manifest()

    async def go() -> None:
        pid = await _new_app(stage, m)
        rid = await _park(stage, m, pid)
        assert (await resume._answer(stage.tid, rid, ALICE, stage.org))["resumed"] is True
        await resume._settle()
        assert await _plan_of(stage, m) is not None
        stage.monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
        out = await _turn(stage, lambda: st.studio_publish(pid))
        assert out["ok"] is False and out["errors"][0]["message"] == st._PLAN_BUILDS_ONLY, out
        assert _app_row(stage, pid)[0] is None and _app_row(stage, pid)[2] == 0

    _run(stage, go)


# ── 4. A late "Not now" ────────────────────────────────────────────────────


@pytest.mark.parametrize("how", ["REJECT", "declined"])
def test_r8_a_late_not_now_closes_the_plan(stage, how) -> None:
    """The web card sends ``REJECT``, and another client sends ``declined``. Each closes the plan. Mira shows
    it again only in a run that holds words of the member."""
    m = _manifest()

    async def go() -> None:
        pid = await _new_app(stage, m)
        rid = await _park(stage, m, pid)
        if how == "REJECT":
            res = await resume._answer(stage.tid, rid, ALICE, stage.org, answer="REJECT")
            assert getattr(res, "status_code", None) == 409 and res.detail["error"] == "run_restarted"
        else:
            res = await resume._decline(stage.tid, rid, ALICE, stage.org)
            assert isinstance(res, dict) and res["declined"] is True, res
            await resume._settle()
        out = await _turn(stage, lambda: st.studio_plan(copy.deepcopy(m), GAP, pid))
        assert out["ok"] is False and out["errors"][0]["message"] == st._PLAN_CLOSED, out
        assert len(_titles(stage)) == 1 and await _plan_of(stage, m) is None
        # The member asks for it in words. The card shows, and a late yes to it counts.
        rid = await _park(stage, m, pid, words="OK, build the visits app now")
        assert (await resume._answer(stage.tid, rid, ALICE, stage.org))["resumed"] is True
        await resume._settle()
        assert len(_titles(stage)) == 2 and await _plan_of(stage, m) is not None

    _run(stage, go)


def test_r8_a_not_now_of_another_member_closes_nothing(stage) -> None:
    m = _manifest()

    async def go() -> None:
        pid = await _new_app(stage, m)
        rid = await _park(stage, m, pid)
        got = await resume._answer(stage.tid, rid, BOB, stage.org, answer="REJECT")
        assert getattr(got, "status_code", None) in (403, 409)
        out = await _turn(stage, lambda: st._read_last_card(m))
        assert out is not None and out[1] is False, "the plan stays open"

    _run(stage, go)
