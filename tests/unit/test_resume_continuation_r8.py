"""RESUME-2a: a late Approve runs the stored call once, on a REAL database (R8).

Spec: ``project-docs/specs/chat_run_continuity.md`` §4.12.4 item 2, case B,
and the RESUME-2a row of §4.12.7 (task 3261). The hermetic half is
``test_resume_continuation.py``.

The rows of ``chat_pending_ask`` run as real SQL on the phase-4 catalog of
``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role (the
fixtures of ``test_pending_ask_store.py``). The late-approve records run on a
PRIVATE real Redis, through the real ``TenantRedis`` wrapper. The card is a
real ``request_confirmation`` that parks and stores its call (RESUME-1a). The
late answer is the real ``respond_user_input`` route, with the real claim.
The continuation is the real executor prologue (``_resume_prologue``) with
the run's own wrapped stand-in tool. Only the stream relay is the fake of
``test_chat_deploy_recovery.py``, and the run route that starts the
continuation is a stand-in that calls the prologue: the stand-in CRM tool
counts each write as one PATCH, and no third party is reached.

R7, each with the mutation that turns it red:

* ``test_the_production_sequence_writes_once_with_one_card`` — the replay of
  2026-11-14. One card, one write, 200 ``resumed``, no 409. Skip the yes, or
  call the raw function, and a second card shows.
* ``test_two_claims_at_once_and_exactly_one_wins`` — the claim is ONE
  statement. Split it into a read and a move, and both win.
* ``test_another_member_thread_or_org_runs_nothing`` — drop the actor or the
  thread predicate of the claim.
* ``test_a_changed_deal_makes_no_write_and_draws_a_new_card`` — compare the
  act keys only.
* ``test_twin_cards_with_both_flags_never_write_twice`` — drop the SPENT read
  of the yes.
* ``test_twin_rows_approved_at_the_same_moment_write_once`` (review, P1-A
  (d)) — split the ONE ``SET … GET`` of ``late_approve._spend`` into a GET
  and a SET, and both continuations write.
* ``test_the_spent_mark_outlives_the_twin_row`` (review, P1-A (c)) — drop the
  row life from ``late_approve.spent_ttl_s``.
* ``test_a_twin_claim_in_the_window_of_a_drop_still_writes_once`` (follow-up,
  P2-1) — put back the GET and then the DELETE in ``late_approve.drop_offer``,
  and the twin writes a second time.
* ``test_flag_off_the_answer_is_as_before`` (review, P1-A (a)) — RESUME with
  ``CHAT_LATE_APPROVE_ORGS`` off resumes, so the twin guard has no mark.
* ``test_a_refusal_after_the_claim_gives_the_row_back`` (review, P2) — drop
  ``_give_back_claim``, or a predicate of ``pending_ask._RESTORE_SQL``.

RESUME-2b (task 3460), case A. These tests run the stream relay on the
PRIVATE real Redis too, and the real run route with a stand-in executor that
writes its events to that stream. The fold, the mint and the rows are real.

* ``test_case_a_goes_on_in_the_same_reply`` — a parked turn that is the last
  turn goes on in ONE reply row, with the parked run's id, and the stream
  keeps the parked part with no parked end. Reset the stream, or mint a new
  row, and the old words or the one row are gone.
* ``test_the_case_a_checks_on_real_rows`` — ``reply_is_last_turn`` under RLS
  and ``parked_end_of`` on the real stream. Drop the later-row test, the org
  predicate, or the run id test, and a doubt reads as case A.
* ``test_a_lost_parked_end_keeps_the_old_row_and_opens_a_new_reply`` — the
  stream goes between the check and the start. Fall through to a reset, and
  the fold writes the tail over the old words.
* ``test_a_real_park_keeps_the_stream_24h`` (D-RES-7) — the real
  ``pending_ask.park`` and the real drain. Expire with ``STREAM_TTL_SECONDS``
  in ``mark_inactive``, and the life is 1 hour.
* ``test_a_late_decline_of_a_case_a_card_takes_the_path_of_4a_2`` — drop
  ``None if declined else`` in ``_resume_from_row``, and the decline takes
  the parked run's id and writes over part one.
* ``test_a_true_twin_takes_the_old_path_and_never_case_a`` — the REAL
  HRD-22b witness. Drop the ``twin_ran`` check, and case A runs.

RESUME-5 (task 3265, §4.12.5), the park at the stop:

* ``test_a_card_parked_at_the_stop_goes_on_in_the_same_reply`` — a real
  detached run waits on a real card. ``pending_ask.park_at_stop`` parks it
  in its own task, and its drain folds the reply and forgets the record. The
  next process sweeps no ``run_interrupted`` mark, the stream lives past one
  hour, and the Approve goes on in the ONE reply row. Drop the park, and the
  card never parks. Drop the forget, and the sweep can mark the stream.

The relay tests stub ``late_approve.twin_ran`` to "no twin", as ``scene``
does, and each card has a title of its own thread (``_title_of``). Only
the twin test puts the real witness back.

RESUME-4a-2 (task 3478, D-RES-9), the late decline:

* ``test_a_late_decline_closes_once_and_no_tool_runs`` — the 200 body, the
  row ``closed`` once, the note of a decline, and ZERO PATCHes. Let the
  decline run the tool, and a PATCH goes out.
* ``test_two_declines_at_once_and_exactly_one_wins`` — split the decline
  claim into a read and a move, and both win.
* ``test_another_member_thread_or_org_declines_nothing`` — drop the actor
  predicate of ``_CLAIM_DECLINED_SQL``, and Bob closes Alice's card.
* ``test_an_expired_row_declines_nothing``.
* ``test_a_refusal_after_the_decline_claim_keeps_the_row_closed`` (review
  of 4a-2, P2-1) — give the declined claim back and raise after a refused
  start, and the answer is a 409 with a row that waits.
* ``test_a_cap_refusal_of_a_decline_closes_the_row_as_before`` — answer the
  429 for a decline, and the row stays parked.
* ``test_flag_off_a_late_decline_is_as_before`` — drop the flag test.

``HELD_R8_REDIS_URL`` names a PRIVATE Redis, because the suite runs FLUSHDB.
Never point it at a shared server. With it or the database unset, the suite
skips, and a skip is not a pass. Run::

    docker run -d --rm --name resume2-r8-redis -p 127.0.0.1:16401:6379 redis:7-alpine
    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5434/<private_db> \\
    HELD_R8_REDIS_URL=redis://127.0.0.1:16401/0 \\
        uv run pytest tests/unit/test_resume_continuation_r8.py -v -rs

The tests of RESUME-2b point the stream relay at the same private Redis.
"""
# The fixtures imported by name below are redefined as test arguments (F811).
# ruff: noqa: F811
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import functools
import json
import os
import threading
import uuid
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def _no_forward_in_the_thread(monkeypatch):
    """Task 4732: each Mem0 save of a chat thread asks first whether the
    thread holds a forwarded WhatsApp turn. These tests hold other rules, and
    their threads hold no forward. ``test_memory_forward_guard.py`` holds the
    forward rule itself."""
    from gateway.routes.whatsapp_channel import bot_run

    async def _none(_org, _thread):
        return False

    monkeypatch.setattr(bot_run, "forward_blocks_memory", _none)


pending_ask = pytest.importorskip("orchestrator.pending_ask")
stream_relay = pytest.importorskip("orchestrator.stream_relay")
executor = pytest.importorskip("orchestrator.executor")
pytest.importorskip("sqlalchemy")

from acb_skills import late_approve  # noqa: E402

_REAL_TWIN_RAN = late_approve.twin_ran
from acb_skills.ask_tools import card_call, request_confirmation  # noqa: E402
from sqlalchemy import text  # noqa: E402

# Fixtures, resolved by name. The imports are load-bearing.
from tests.unit.test_chat_deploy_recovery import (  # noqa: E402, F401
    fake_redis,
    liveness,
    no_persist,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402, F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_pending_ask_store import (  # noqa: E402, F401
    _ALICE,
    _CAROL,
    as_app,
    world,
)

REDIS_URL_ENV = "HELD_R8_REDIS_URL"
REDIS_URL = os.environ.get(REDIS_URL_ENV, "").strip()

pytestmark = [
    _DB_GATE,
    pytest.mark.skipif(not REDIS_URL, reason=f"{REDIS_URL_ENV} unset: R8 needs a PRIVATE "
                       "real Redis. A skip is not a pass."),
]

_BOB = "bob@pa-a.test"
#: True inside a continuation run of the stand-in run route.
IN_CONT: contextvars.ContextVar[bool] = contextvars.ContextVar("r8_in_cont", default=False)
#: Each PATCH of the stand-in CRM transport, in order.
PATCHES: list[tuple[str, str]] = []
DEALS: dict[str, str] = {}
#: The continuation runs that the stand-in run route started.
STARTED: list[asyncio.Task[Any]] = []
NOTES: list[str] = []
#: Each entry makes the stand-in run route refuse ONE start after the claim.
REFUSE: list[bool] = []


async def update_deal_status(deal_id: str, stage: str, lost_reason: str | None = None) -> str:
    """A stand-in of ``agent-crm`` ``update_deal_status``, with its pinned
    parameters and its annotation: one card, then one PATCH on approve. The
    PATCH goes to a fake transport, never to Zoho."""
    title = DEALS[deal_id]
    ok = await request_confirmation(
        title=f"Move this deal to {stage}?",
        detail=f"{title} → {stage}",
        context=f"deal: {title}\nstage: {stage}",
    )
    if not ok:
        return "not moved"
    PATCHES.append((deal_id, stage))
    return f"{title} moved to {stage}."


update_deal_status.__tool_risk__ = {  # type: ignore[attr-defined]
    "read_only": False, "destructive": True, "idempotent": False,
    "open_world": True, "card_write": True}


def _wrapped(fn: Any) -> Any:
    """The gate wrapper's part that the yes needs: ``card_call``."""

    @functools.wraps(fn)
    async def _agated(*args: Any, **kwargs: Any) -> Any:
        with card_call(fn, args, kwargs):
            return await fn(*args, **kwargs)

    return _agated


class _Tool:
    def __init__(self, func: Any) -> None:
        self.func = func
        self.name = func.__name__


class _Agent:
    def __init__(self) -> None:
        self.default_options = {"tools": [_Tool(_wrapped(update_deal_status))]}


@pytest.fixture
def scene(as_app, liveness, no_persist, monkeypatch):
    """The real rows, the flags on, a short park window, and the stand-in
    run route that starts the real prologue."""
    from acb_common import get_settings
    from gateway.routes import agent as agent_routes

    monkeypatch.setattr(get_settings(), "chat_durable_asks", True)
    orgs = f"{as_app.org_a},{as_app.org_b}"
    monkeypatch.setattr(get_settings(), "chat_resume_orgs", orgs)
    # Review, P1-A (a): RESUME needs the late-approve flag too.
    monkeypatch.setattr(get_settings(), "chat_late_approve_orgs", orgs)
    monkeypatch.setattr(pending_ask, "park_after_seconds", lambda: 0.05)

    # HRD-22b (review, P1): the resume path also asks the Postgres witness
    # (``late_approve.twin_ran``). These scenes test the REDIS layer (the mark,
    # the ONE ``SET … GET``, the drop), so the witness answers "no twin ran"
    # here. ``test_a_twin_that_ran_takes_the_old_path_with_no_redis_mark`` puts
    # the real one back.
    async def _no_twin(*_a: Any, **_k: Any) -> bool:
        return False

    monkeypatch.setattr(late_approve, "twin_ran", _no_twin)

    def _no_shared_redis() -> Any:
        raise RuntimeError("this test runs with no Redis: never a shared server")

    # A test that needs Redis calls `_use_redis` with the PRIVATE server.
    monkeypatch.setattr(late_approve, "_redis", _no_shared_redis)

    async def _ok(*_a, **_k):
        return None

    async def _endpoint(req, _request, *, user, background_tasks, _continuation):
        launch = _continuation
        if REFUSE:
            # Review, P2: the run route refuses after the claim (another
            # member's run took the thread in the window).
            from fastapi import HTTPException

            REFUSE.pop()
            raise HTTPException(status_code=409, detail={"error": "run_in_progress"})

        async def _cont() -> None:
            IN_CONT.set(True)
            _bind_run(req.thread_id, user.organization_id, user.email)
            payload: dict[str, Any] = {"message": ""}
            async for _line in executor._resume_prologue(
                    [_Agent()], "orchestrator", launch.as_kwarg(), payload):
                pass
            NOTES.append(payload["message"])

        task = asyncio.create_task(_cont())
        stream_relay._DETACHED_TASKS[req.thread_id] = task
        STARTED.append(task)
        return agent_routes._ContinuationStarted(run_id=req.run_id, thread_id=req.thread_id)

    monkeypatch.setattr(agent_routes, "run_agent_stream_endpoint", _endpoint)
    monkeypatch.setattr(agent_routes, "assert_can_run_agent_in_session", _ok)
    pending_ask._reset_for_tests()
    executor._pending_user_input.clear()
    PATCHES.clear()
    STARTED.clear()
    NOTES.clear()
    REFUSE.clear()
    DEALS.clear()
    DEALS.update({"d-neuro": "Neuropeak", "d-orbit": "Orbit"})
    yield as_app, liveness
    pending_ask._reset_for_tests()
    executor._pending_user_input.clear()


def _bind_run(tid: str, org: str, member: str) -> None:
    from acb_common import bind_run_context
    from acb_common.db import bind_tenant

    executor._stream_relay_thread_id.set(tid)
    bind_tenant(org)
    bind_run_context(user=member, member_verified=True, agent="orchestrator", thread_id=tid)


async def _client():
    import redis.asyncio as aioredis

    client = aioredis.from_url(REDIS_URL, decode_responses=True)
    await client.flushdb()
    return client


def _use_redis(monkeypatch, client) -> None:
    from acb_common.tenant_redis import TenantRedis

    monkeypatch.setattr(late_approve, "_redis", lambda: TenantRedis(client))


def _cards(r, tid: str) -> list[dict[str, Any]]:
    """The cards in the run stream of *tid*. Since MT-1e slice 2b-2b (task
    4923) the stream is ``cc:<org>:stream:<thread>``, and the org of this
    suite comes from the catalog. Each thread id here is new, so the fake
    holds one stream of it at most."""
    keys = [k for k in r.store if k.startswith("cc:") and k.endswith(f":stream:{tid}")]
    assert len(keys) <= 1, keys
    events = [json.loads(f["event"]) for _eid, f in (r.store.get(keys[0], []) if keys else [])]
    return [e["value"] for e in events if e.get("name") == "confirmation_requested"]


async def _park(r, tid: str, org: str, *, member: str = _ALICE,
                deal_id: str = "d-neuro", stage: str = "Payment Complete") -> str:
    """One chat run on *tid* whose card parks. The request id of its card."""
    from orchestrator.run_liveness import record_instance_run

    r.store[f"cc:{org}:runactor:{tid}"] = member
    await record_instance_run(tid, {"agent": "orchestrator", "runId": uuid.uuid4().hex,
                                    "org": org})
    seen = len(_cards(r, tid))

    async def _the_run() -> None:
        _bind_run(tid, org, member)
        await _wrapped(update_deal_status)(deal_id=deal_id, stage=stage)

    run = asyncio.create_task(_the_run())
    stream_relay._DETACHED_TASKS[tid] = run
    with __import__("contextlib").suppress(asyncio.CancelledError):
        await asyncio.wait_for(run, timeout=60)
    assert len(_cards(r, tid)) == seen + 1, "the card showed"
    stream_relay._DETACHED_TASKS.pop(tid, None)
    await r.delete(f"cc:{org}:active:{tid}")
    return _cards(r, tid)[-1]["request_id"]


async def _answer(tid: str, rid: str, member: str, org: str, *, answer: str = "APPROVE") -> Any:
    """``POST /agent/respond-input`` as *member* of *org*: the route itself."""
    from acb_auth import UserContext, UserRole
    from fastapi import HTTPException
    from gateway.routes import agent as agent_routes

    req = agent_routes.UserInputResponseRequest(request_id=rid, answer=answer, thread_id=tid)
    user = UserContext(email=member, role=UserRole.EMPLOYEE, organization_id=org)
    try:
        return await agent_routes.respond_user_input(req, user)
    except HTTPException as exc:
        return exc


async def _decline(tid: str, rid: str, member: str, org: str) -> Any:
    """A late "Not now" (``declined: true``) as *member* of *org*."""
    from acb_auth import UserContext, UserRole
    from fastapi import HTTPException
    from gateway.routes import agent as agent_routes

    req = agent_routes.UserInputResponseRequest(
        request_id=rid, answer="", thread_id=tid, declined=True)
    user = UserContext(email=member, role=UserRole.EMPLOYEE, organization_id=org)
    try:
        return await agent_routes.respond_user_input(req, user)
    except HTTPException as exc:
        return exc


async def _settle() -> None:
    """Let each continuation run end. A new card that waits is answered
    REJECT, so the run ends and writes nothing."""
    for _ in range(600):
        if all(t.done() for t in STARTED):
            return
        for fut in list(executor._pending_user_input.values()):
            if not fut.done():
                fut.set_result({"answer": "REJECT"})
        await asyncio.sleep(0.01)
    raise AssertionError("a continuation did not end")


def _row(w, org: str, rid: str) -> tuple[Any, ...]:
    with w.admin_engine.connect() as c:
        return tuple(c.execute(text(
            "SELECT state, answer, stored_call IS NULL FROM chat_pending_ask "
            "WHERE organization_id = CAST(:o AS uuid) AND request_id = :r"),
            {"o": org, "r": rid}).one())


def _user_rows(w, tid: str) -> int:
    with w.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM chat_message WHERE session_id = :t AND role = 'user'"),
            {"t": tid}).scalar_one())


# ---------------------------------------------------------------------------

def test_the_production_sequence_writes_once_with_one_card(scene, monkeypatch):
    """The replay of 2026-11-14: one card, a park, a late Approve, one PATCH,
    200 ``resumed``, no 409 and no member turn."""
    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            rid = await _park(r, tid, w.org_a)
            assert _row(w, w.org_a, rid)[0] == "parked"
            assert pending_ask.read_stored_call(w.org_a, rid) is not None
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict), res
            assert res["ok"] is True and res["resumed"] is True and res["threadId"] == tid
            await _settle()
            assert PATCHES == [("d-neuro", "Payment Complete")]
            assert len(_cards(r, tid)) == 1, "the member saw ONE card"
            assert _row(w, w.org_a, rid) == ("answered", "APPROVE", True)
            assert NOTES and "Metorite ran the tool" in NOTES[0]
            assert _user_rows(w, tid) == 0, "no member turn"
            again = await _answer(tid, rid, _ALICE, w.org_a)
            assert getattr(again, "status_code", None) == 409
            await _settle()
            assert PATCHES == [("d-neuro", "Payment Complete")], "a second Approve runs nothing"
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_two_claims_at_once_and_exactly_one_wins(scene):
    w, r = scene
    tid = w.t_alice
    rid = asyncio.run(_park(r, tid, w.org_a))
    results: list[Any] = []
    gate = threading.Barrier(2)

    def _claim() -> None:
        gate.wait()
        results.append(pending_ask.claim_stored_call(
            w.org_a, rid, member=_ALICE, thread_id=tid, answer="APPROVE"))

    threads = [threading.Thread(target=_claim) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    won = [x for x in results if x is not None]
    assert len(results) == 2 and len(won) == 1, results
    assert won[0]["tool"] == "update_deal_status" and won[0]["arguments"]["deal_id"] == "d-neuro"
    assert _row(w, w.org_a, rid) == ("answered", "APPROVE", True)


def test_another_member_thread_or_org_runs_nothing(scene, monkeypatch):
    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            from gateway.routes import agent as agent_routes

            rid = await _park(r, tid, w.org_a)
            real_room = agent_routes._resolve_room

            class _SharedRoom:
                can_send = True
                is_shared = True

            # Bob may send in Alice's shared room of org A, and the card asked
            # Alice. The room alone is not enough.
            monkeypatch.setattr(agent_routes, "_resolve_room", lambda *_a, **_k: _SharedRoom())
            bob = await _answer(tid, rid, _BOB, w.org_a)
            assert getattr(bob, "status_code", None) == 409
            monkeypatch.setattr(agent_routes, "_resolve_room", real_room)
            # Another thread, and Carol of org B: the real room gate.
            other = await _answer("t-other-thread", rid, _ALICE, w.org_a)
            assert getattr(other, "status_code", None) in (403, 409)
            carol = await _answer(tid, rid, _CAROL, w.org_b)
            assert getattr(carol, "status_code", None) in (403, 409)
            assert STARTED == [] and PATCHES == []
            assert _row(w, w.org_a, rid)[0] == "parked", "nobody moved the row"
            # The claim itself refuses each of them too.
            for member, thread, org in ((_BOB, tid, w.org_a), (_ALICE, "t-x", w.org_a),
                                        (_ALICE, tid, w.org_b)):
                assert pending_ask.claim_stored_call(
                    org, rid, member=member, thread_id=thread, answer="APPROVE") is None
            assert _row(w, w.org_a, rid)[0] == "parked"
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_changed_deal_makes_no_write_and_draws_a_new_card(scene, monkeypatch):
    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            rid = await _park(r, tid, w.org_a)
            DEALS["d-neuro"] = "Neuropeak Labs"  # the record changed after the card
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict) and res["resumed"] is True
            await _settle()
            assert PATCHES == [], "no PATCH"
            assert len(_cards(r, tid)) == 2, "a new card showed"
            assert "The record changed after the card was made" in NOTES[0]
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_an_expired_row_runs_nothing(scene, monkeypatch):
    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            rid = await _park(r, tid, w.org_a)
            with w.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE chat_pending_ask SET expires_at = now() - interval '1 minute' "
                    "WHERE organization_id = CAST(:o AS uuid) AND request_id = :r"),
                    {"o": w.org_a, "r": rid})
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert getattr(res, "status_code", None) == 409
            assert pending_ask.claim_stored_call(
                w.org_a, rid, member=_ALICE, thread_id=tid, answer="APPROVE") is None
            assert STARTED == [] and PATCHES == []
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


@pytest.mark.parametrize("flag", ["chat_resume_orgs", "chat_late_approve_orgs"])
def test_flag_off_the_answer_is_as_before(flag, scene, monkeypatch):
    """Either flag off: no stored call is read, nothing resumes and no PATCH
    goes out. The answer is the 409 ``run_restarted`` of before, so the new
    run draws its card (review, P1-A (a))."""
    from acb_common import get_settings

    w, r = scene
    tid = w.t_alice
    reads: list[str] = []
    real = pending_ask.read_stored_call

    def _spy(org, rid):
        reads.append(rid)
        return real(org, rid)

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            rid = await _park(r, tid, w.org_a)
            monkeypatch.setattr(get_settings(), flag, "")
            monkeypatch.setattr(pending_ask, "read_stored_call", _spy)
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert getattr(res, "status_code", None) == 409
            assert res.detail["error"] == "run_restarted"
            assert reads == [] and STARTED == [] and PATCHES == []
            assert _row(w, w.org_a, rid)[:2] == ("answered", "APPROVE")
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_twin_cards_with_both_flags_never_write_twice(scene, monkeypatch):
    """Both flags on. Two parked cards of ONE act: the first late Approve
    writes and marks the act SPENT. The twin's late Approve writes nothing:
    its new card shows instead."""
    from acb_common import get_settings

    w, r = scene
    tid = w.t_alice
    monkeypatch.setattr(get_settings(), "chat_late_approve_orgs", w.org_a)

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            first = await _park(r, tid, w.org_a)
            twin = await _park(r, tid, w.org_a)
            res = await _answer(tid, first, _ALICE, w.org_a)
            assert isinstance(res, dict) and res["resumed"] is True
            await _settle()
            assert PATCHES == [("d-neuro", "Payment Complete")]
            res2 = await _answer(tid, twin, _ALICE, w.org_a)
            assert isinstance(res2, dict) and res2["resumed"] is True
            await _settle()
            assert PATCHES == [("d-neuro", "Payment Complete")], "no second write"
            assert "already ran in this chat" in NOTES[-1]
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


# ---------------------------------------------------------------------------
# Review of RESUME-2a: P1-A (c) and (d), and P2
# ---------------------------------------------------------------------------

class _Meet:
    """The real ``TenantRedis``, with ONE meeting point: in a continuation
    run, the first op of each run on the offer key waits until both runs
    reached it. So the two stored-call yeses race in the worst order. The
    real code then still writes once, because its mark and its test are ONE
    ``SET … GET``."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self._seen: set[int] = set()
        self._here = 0
        self._both = asyncio.Event()

    async def _meet(self, k: Any) -> None:
        task = asyncio.current_task()
        if (not IN_CONT.get() or getattr(k, "namespace", "") != late_approve.OFFER_NAMESPACE
                or task is None or id(task) in self._seen):
            return
        self._seen.add(id(task))
        self._here += 1
        if self._here >= 2:
            self._both.set()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._both.wait(), timeout=10)

    async def get(self, k: Any) -> Any:
        await self._meet(k)
        return await self._inner.get(k)

    async def set(self, k: Any, value: Any, **kwargs: Any) -> Any:
        await self._meet(k)
        return await self._inner.set(k, value, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def test_twin_rows_approved_at_the_same_moment_write_once(scene, monkeypatch):
    """P1-A (d). Two parked twin cards of ONE act, approved at the same
    moment. Each claim takes its own row, and two continuations run at once.
    Their yeses meet at the offer key, and exactly one writes. The other
    shows its card. Mutation: a GET, then a SET in ``late_approve._spend`` ->
    both read no mark -> two PATCHes -> red."""
    from acb_common.tenant_redis import TenantRedis

    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        try:
            _use_redis(monkeypatch, client)
            first = await _park(r, tid, w.org_a)
            twin = await _park(r, tid, w.org_a)
            meet = _Meet(TenantRedis(client))
            monkeypatch.setattr(late_approve, "_redis", lambda: meet)
            a, b = await asyncio.gather(
                _answer(tid, first, _ALICE, w.org_a), _answer(tid, twin, _ALICE, w.org_a))
            assert isinstance(a, dict) and a["resumed"] is True, a
            assert isinstance(b, dict) and b["resumed"] is True, b
            assert len(STARTED) == 2, "two continuations ran"
            await _settle()
            assert meet._here == 2, "non-vacuity: both yeses met at the offer key"
            assert PATCHES == [("d-neuro", "Payment Complete")], "ONE write"
            assert len(_cards(r, tid)) == 3, "two parked cards, and one new card"
            assert sum("already ran in this chat" in n for n in NOTES) == 1
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


class _DropWindow:
    """The real ``TenantRedis``, with ONE window in a route's drop of the
    offer (outside a continuation run): the hook runs after a GET of the
    offer key, or just before the one atomic step of ``delete_unless``. A
    continuation's first write of the mark waits for :attr:`release`, so it
    can only land inside that window."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.hook: Any = None
        self.fired = 0
        self.release = asyncio.Event()

    async def set(self, k: Any, value: Any, **kwargs: Any) -> Any:
        if (IN_CONT.get() and getattr(k, "namespace", "") == late_approve.OFFER_NAMESPACE
                and not self.release.is_set()):
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.release.wait(), timeout=20)
        return await self._inner.set(k, value, **kwargs)

    async def _gap(self, k: Any) -> None:
        if (self.hook is None or IN_CONT.get()
                or getattr(k, "namespace", "") != late_approve.OFFER_NAMESPACE):
            return
        hook, self.hook = self.hook, None
        self.fired += 1
        await hook()

    async def get(self, k: Any) -> Any:
        out = await self._inner.get(k)
        await self._gap(k)
        return out

    async def delete_unless(self, k: Any, value: str) -> Any:
        await self._gap(k)
        return await self._inner.delete_unless(k, value)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def test_a_twin_claim_in_the_window_of_a_drop_still_writes_once(scene, monkeypatch):
    """RESUME-2a follow-up, P2-1, end to end. Twin rows A and B of one act,
    approved seconds apart. B's ``_resume_from_row`` drops its offer, and
    A's continuation runs its claim in the window of that drop (SPENT). The
    drop keeps the mark, so B's continuation reads SPENT, shows its card,
    and writes nothing: ONE PATCH. Mutation: put back the GET and then the
    DELETE in ``late_approve.drop_offer`` -> the mark goes -> two PATCHes
    -> red."""
    from acb_common.tenant_redis import TenantRedis

    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        try:
            _use_redis(monkeypatch, client)
            first = await _park(r, tid, w.org_a)
            twin = await _park(r, tid, w.org_a)
            win = _DropWindow(TenantRedis(client))
            monkeypatch.setattr(late_approve, "_redis", lambda: win)
            a = await _answer(tid, first, _ALICE, w.org_a)
            assert isinstance(a, dict) and a["resumed"] is True, a
            # A's continuation waits at its claim. B's drop opens the window,
            # and A's claim and write land in it.
            async def _a_claims_in_the_window() -> None:
                win.release.set()
                await _settle()

            win.hook = _a_claims_in_the_window
            b = await _answer(tid, twin, _ALICE, w.org_a)
            assert isinstance(b, dict) and b["resumed"] is True, b
            assert win.fired == 1, "non-vacuity: A's claim landed in B's drop"
            assert PATCHES == [("d-neuro", "Payment Complete")], "A wrote in the window"
            await _settle()
            assert len(STARTED) == 2, "two continuations ran"
            assert PATCHES == [("d-neuro", "Payment Complete")], "ONE write"
            assert len(_cards(r, tid)) == 3, "two parked cards, and one new card"
            assert "Metorite ran the tool" in NOTES[0]
            assert "already ran in this chat" in NOTES[1]
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_the_spent_mark_outlives_the_twin_row(scene, monkeypatch):
    """P1-A (c). After the first card writes, the SPENT mark on the real
    Redis lives at least as long as the twin row that still waits, so the
    twin never finds it gone. Mutation: drop the row life from
    ``spent_ttl_s`` -> a TTL of 1800 s against a row of 7 days -> red."""
    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            first = await _park(r, tid, w.org_a)
            twin = await _park(r, tid, w.org_a)
            res = await _answer(tid, first, _ALICE, w.org_a)
            assert isinstance(res, dict) and res["resumed"] is True
            await _settle()
            assert PATCHES == [("d-neuro", "Payment Complete")]
            spent = [k for k in await client.keys(f"cc:{w.org_a}:{late_approve.OFFER_NAMESPACE}:*")
                     if await client.get(k) == late_approve._SPENT]
            assert len(spent) == 1, "non-vacuity: one SPENT mark"
            ttl = await client.ttl(spent[0])
            with w.admin_engine.connect() as c:
                left = float(c.execute(text(
                    "SELECT EXTRACT(EPOCH FROM expires_at - now()) FROM chat_pending_ask "
                    "WHERE organization_id = CAST(:o AS uuid) AND request_id = :r"),
                    {"o": w.org_a, "r": twin}).scalar_one())
            assert ttl >= left - 5, (ttl, left)
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_refusal_after_the_claim_gives_the_row_back(scene, monkeypatch):
    """P2 on the real rows. The run route refuses once after the claim. The
    real ``restore_stored_call`` puts the row back to ``parked`` with its
    stored call, so a second Approve resumes it and writes once. The give-back
    of another member, another thread and another org moves nothing.
    Mutation: drop ``_give_back_claim`` -> the second Approve is the plain 409
    and nothing writes -> red."""
    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            rid = await _park(r, tid, w.org_a)
            REFUSE.append(True)
            refused = await _answer(tid, rid, _ALICE, w.org_a)
            assert getattr(refused, "status_code", None) == 409, refused
            assert _row(w, w.org_a, rid) == ("parked", None, False), "the row waits again"
            stored = pending_ask.read_stored_call(w.org_a, rid)
            assert stored is not None and stored["arguments"]["deal_id"] == "d-neuro"
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict) and res["resumed"] is True, res
            await _settle()
            assert PATCHES == [("d-neuro", "Payment Complete")]
            assert _row(w, w.org_a, rid) == ("answered", "APPROVE", True)
            # The give-back keeps each predicate of the claim.
            for member, thread, org in ((_BOB, tid, w.org_a), (_ALICE, "t-x", w.org_a),
                                        (_ALICE, tid, w.org_b)):
                assert pending_ask.restore_stored_call(
                    org, rid, member=member, thread_id=thread, stored=stored) is False
            assert _row(w, w.org_a, rid) == ("answered", "APPROVE", True)
            assert pending_ask.restore_stored_call(
                w.org_a, rid, member=_ALICE, thread_id=tid, stored=stored) is True
            assert pending_ask.restore_stored_call(
                w.org_a, rid, member=_ALICE, thread_id=tid, stored=stored) is False, "once"
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


# ---------------------------------------------------------------------------
# RESUME-2b (task 3460): case A, the same reply, on the real stream and rows
# ---------------------------------------------------------------------------

_TITLE_A = "Move this deal to Payment Complete?"


def _title_of(tid: str) -> str:
    """The title of each card of the chat *tid* (verifier of PR 2583). A
    title of its own thread, so the real HRD-22b witness
    (``pending_ask.twin_approved_since``, the same member and title in ANY
    thread) never takes a card of another test for a twin. A clock that
    steps back on the box made an earlier approve read as "after"."""
    return f"{_TITLE_A} ({tid})"
_CAROL_A = "carol@pa-a.test"
#: The events of each stand-in continuation run, by thread.
RUNS: dict[str, list[dict[str, Any]]] = {}
#: Each entry makes ONE stand-in continuation drop the head entry of its
#: stream first, as a MAXLEN trim does (review of 2026-11-17, P2-1).
TRIM_HEAD: list[bool] = []
#: The caps of each member, for the stand-in of ``resolve_session_access``.
#: The intersection of the members' caps is the run's (review round 2, P1).
CAPS: dict[str, set[str]] = {}
#: Each entry is a hook that ONE stand-in continuation awaits right after
#: the check, before its own start (review round 2, P1: the window).
IN_WINDOW: list[Any] = []
#: Each entry makes ONE stand-in continuation raise before its start
#: (review round 2, P2-a: a continuation that never started).
RAISE_BEFORE_START: list[bool] = []
#: Each entry is an event that ONE stand-in continuation awaits before its
#: start, so the test can let its process "die" there (review round 3, P2-1).
HOLD_BEFORE_START: list[asyncio.Event] = []
#: Each entry makes ONE stand-in continuation delete each entry up to and
#: with its own start after it pushed its events, as a trim of a part two
#: longer than MAXLEN does (review round 3, P2-1).
TRIM_THROUGH_START: list[bool] = []
#: Each entry makes ONE stand-in continuation end in a park, as a new card
#: of part two does (review round 2, P2-a: three parts).
PARK_AT_END: list[bool] = []
_ZOHO = "integrations:use:zoho-crm"


def _stand_in_run_agent_stream(agent_name, payload, *, run_id=None, thread_id=None,
                                resume_call=None, **_kw):
    """The stand-in executor of the relay tests. It tees each event to the
    relay, as `_sse` does. It marks the start of a same-reply run (P2-a), as
    the executor does. A late decline (RESUME-4a-2, ``declined``) runs NO
    tool: it closes the card as REJECT and says that nothing was done."""
    declined = (resume_call or {}).get("declined") is True

    async def _gen():
        rid = (resume_call or {}).get("request_id")
        start = {"type": "RUN_STARTED", "runId": run_id, "threadId": thread_id,
                 **({"resumed": True} if (resume_call or {}).get("same_reply")
                    and not declined else {})}
        n = len(RUNS.get(thread_id, [])) + 2
        events = [start, {"type": "CUSTOM", "name": "confirmation_resolved",
                          "value": {"request_id": rid,
                                    "answer": "REJECT" if declined else "APPROVE"}}]
        if declined:
            events.append({"type": "TEXT_MESSAGE_CONTENT", "messageId": f"seg-{n}",
                           "delta": "Nothing was done."})
        else:
            events += [
                {"type": "TOOL_CALL_START", "toolCallId": "call_abc",
                 "toolCallName": "update_deal_status"},
                {"type": "TOOL_CALL_RESULT", "toolCallId": "call_abc",
                 "content": "Neuropeak moved to Payment Complete.", "success": True},
                {"type": "TEXT_MESSAGE_CONTENT", "messageId": f"seg-{n}",
                 "delta": "The deal moved." if n == 2 else f" Part {n}."},
            ]
        events.append({"type": "RUN_FINISHED", "threadId": thread_id, "parked": True}
                      if PARK_AT_END and PARK_AT_END.pop() else
                      {"type": "RUN_FINISHED", "threadId": thread_id})
        RUNS.setdefault(thread_id, []).append({"run_id": run_id, "resume": resume_call})
        await _stand_in_hooks(thread_id)
        for evt in events:
            await stream_relay.push_event(thread_id, evt, organization_id=_kw.get("organization_id"))
            yield f"data: {json.dumps(evt)}\n\n"
        if TRIM_THROUGH_START:
            TRIM_THROUGH_START.pop()
            await _trim_through_start(thread_id)
    return _gen()


async def _stand_in_hooks(thread_id: str) -> None:
    """The controls that act before the stand-in's own start."""
    if IN_WINDOW:
        await IN_WINDOW.pop()()
    if RAISE_BEFORE_START:
        RAISE_BEFORE_START.pop()
        raise RuntimeError("the run died before its start")
    if HOLD_BEFORE_START:
        await HOLD_BEFORE_START.pop().wait()
    if TRIM_HEAD:
        TRIM_HEAD.pop()
        r = await stream_relay._get_client()
        key = await _stream_key_of(r, thread_id)
        head = await r.xrange(key, count=1)
        assert head and await r.xdel(key, head[0][0]) == 1


async def _stream_key_of(r: Any, thread_id: str) -> str:
    """The one run stream of *thread_id* on the private Redis. Since MT-1e
    slice 2b-2b (task 4923) it is ``cc:<org>:stream:<thread>``, and a
    stand-in does not know the org of its run."""
    keys = await r.keys(f"cc:*:stream:{thread_id}")
    assert len(keys) == 1, keys
    return keys[0]


async def _trim_through_start(thread_id: str) -> None:
    """Delete each entry up to and with the stand-in's own start."""
    r = await stream_relay._get_client()
    key = await _stream_key_of(r, thread_id)
    gone = []
    for eid, fields in await r.xrange(key):
        gone.append(eid)
        if json.loads(fields["event"]).get("resumed") is True:
            break
    assert await r.xdel(key, *gone) == len(gone)


@pytest.fixture
def relay_scene(as_app, monkeypatch):
    """The flags on, and the real run route with stand-ins for the agent
    check, the memory and the executor. The relay and the late-approve
    records go to the PRIVATE Redis that :func:`_real_relay` binds."""
    import types

    import acb_auth
    import gateway.memory_preread as mp
    from acb_common import get_settings
    from acb_skills import egress
    from gateway.routes import agent as agent_routes
    from orchestrator import run_liveness

    monkeypatch.setattr(get_settings(), "chat_durable_asks", True)
    orgs = f"{as_app.org_a},{as_app.org_b}"
    monkeypatch.setattr(get_settings(), "chat_resume_orgs", orgs)
    monkeypatch.setattr(get_settings(), "chat_late_approve_orgs", orgs)
    monkeypatch.setattr(stream_relay, "_DETACHED_TASKS", {})
    monkeypatch.setattr(stream_relay, "_LOCAL_CONTROL_HANDLERS", {})
    monkeypatch.setattr(stream_relay, "_CONTROL_LISTENERS", {})
    monkeypatch.setattr(stream_relay, "_PARKED_STREAMS", {})
    monkeypatch.setattr(stream_relay, "CONTROL_ACK_TIMEOUT", 0.05)
    monkeypatch.setattr(run_liveness, "_LOCAL_RUNS", set())
    monkeypatch.setattr(run_liveness, "ensure_heartbeat", lambda: None)
    monkeypatch.setattr(run_liveness, "_ON_INTERRUPTED", None)

    async def _ok(*_a, **_k):
        return None

    async def _no_mail(*_a, **_k):
        return False

    async def _memory(**_kw):
        return ""

    async def _session_access(session_id, actor):
        # The real `resolve_session_access` opens the async engine of
        # DATABASE_URL, which is not this suite's database. This is its email
        # branch on the REAL participant rows, under RLS, as the app role.
        from acb_graph import tenant_session

        emails = {str(actor or "").strip().lower()} - {""}
        for org in (as_app.org_a, as_app.org_b):
            with tenant_session(org) as s:
                for (subject,) in s.execute(text(
                        "SELECT subject FROM chat_session_participant WHERE session_id = :sid"),
                        {"sid": session_id}):
                    if "@" in str(subject):
                        emails.add(str(subject).strip().lower())
        if len(emails) < 2:
            return types.SimpleNamespace(allowed=frozenset()), sorted(emails)
        allowed = frozenset.intersection(*(frozenset(CAPS.get(m, ())) for m in emails))
        return types.SimpleNamespace(allowed=allowed), sorted(emails)

    monkeypatch.setattr(acb_auth, "resolve_session_access", _session_access)

    monkeypatch.setattr(agent_routes, "assert_can_run_agent_in_session", _ok)
    monkeypatch.setattr(agent_routes, "_prepare_if_new_thread", _ok)
    monkeypatch.setattr(agent_routes, "_apply_turn_decision", _ok)
    monkeypatch.setattr(agent_routes, "_address_agent", lambda req, room, org=None: "orchestrator")
    monkeypatch.setattr(agent_routes, "_extract_run_memory", _ok)
    monkeypatch.setattr(mp, "memory_preread", _memory)
    monkeypatch.setattr(egress, "run_holds_mail", _no_mail)
    monkeypatch.setattr(executor, "run_agent_stream", _stand_in_run_agent_stream)

    # HRD-22b: the resume path asks the Postgres witness of a twin
    # (``late_approve.twin_ran``) before the claim. These scenes test the
    # stream and the rows, so the witness answers "no twin ran", as in
    # ``scene``. ``test_a_true_twin_takes_the_old_path_and_never_case_a`` puts
    # the real witness back (verifier of PR 2583).
    async def _no_twin(*_a: Any, **_k: Any) -> bool:
        return False

    monkeypatch.setattr(late_approve, "twin_ran", _no_twin)
    pending_ask._reset_for_tests()
    RUNS.clear()
    TRIM_HEAD.clear()
    CAPS.clear()
    IN_WINDOW.clear()
    RAISE_BEFORE_START.clear()
    HOLD_BEFORE_START.clear()
    TRIM_THROUGH_START.clear()
    PARK_AT_END.clear()
    yield as_app
    pending_ask._reset_for_tests()


def _real_relay(monkeypatch, client) -> None:
    """The stream relay, the run liveness, the run cap and the late-approve
    records all on the PRIVATE real Redis."""
    async def _get_client():
        return client

    monkeypatch.setattr(stream_relay, "_get_client", _get_client)
    _use_redis(monkeypatch, client)


def _new_chat(w, org: str, member: str = _ALICE) -> str:
    tid = f"r2b-{uuid.uuid4().hex[:10]}"
    with w.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_session (id, user_id, agent_name, title, organization_id) "
            "VALUES (:id, :u, 'orchestrator', 'a chat', :o)"), {"id": tid, "u": member, "o": org})
    return tid


def _room_rows(w, tid: str, org: str, *members: str) -> None:
    """Participant rows: the first member is the owner, the rest members."""
    with w.admin_engine.begin() as c:
        for i, m in enumerate(members):
            c.execute(text(
                "INSERT INTO chat_session_participant (session_id, subject, role, organization_id) "
                "VALUES (:s, :m, :r, CAST(:o AS uuid))"),
                {"s": tid, "m": m, "r": "owner" if i == 0 else "member", "o": org})


def _chat_row(w, tid: str, org: str, mid: str, *, role: str, content: str, ts: int,
              kind: str) -> None:
    with w.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
            "  organization_id, author_email, author_kind) "
            "VALUES (:id, :s, :r, :c, :t, CAST(:o AS uuid), :a, :k)"),
            {"id": mid, "s": tid, "r": role, "c": content, "t": ts, "o": org,
             "a": _ALICE if kind == "human" else "orchestrator", "k": kind})


async def _parked_turn(w, tid: str, org: str) -> tuple[str, str, str]:
    """A turn whose card parked, as the real run leaves it: the member's
    turn, the parked stream, the reply row folded at the park, and the
    parked row with its stored call. ``(request id, run id, reply id)``."""
    import time

    from gateway.chat_fold import persist_final_assistant_message
    from gateway.routes import agent as agent_routes

    rid, run_id, mid = uuid.uuid4().hex, f"run-{uuid.uuid4().hex[:8]}", f"m-{uuid.uuid4().hex[:8]}"
    _chat_row(w, tid, org, f"u-{uuid.uuid4().hex[:8]}", role="user",
              content="Move Neuropeak to Payment Complete.",
              ts=int(time.time() * 1000) - 60_000, kind="human")
    agent_routes._mint_run_row(tid, mid, member=_ALICE, agent_name="orchestrator",
                               organization_id=org)
    for evt in (
        {"type": "RUN_STARTED", "runId": run_id, "threadId": tid},
        {"type": "TEXT_MESSAGE_CONTENT", "messageId": "seg-1", "delta": "Let me move it."},
        {"type": "TOOL_CALL_START", "toolCallId": "call_abc",
         "toolCallName": "update_deal_status"},
        {"type": "CUSTOM", "name": "confirmation_requested",
         "value": {"request_id": rid, "title": _title_of(tid)}},
        {"type": "RUN_FINISHED", "threadId": tid, "parked": True},
    ):
        await stream_relay.push_event(tid, evt, organization_id=org)
    folded = await persist_final_assistant_message(
        tid, mid, user_id=_ALICE, agent_name="orchestrator", run_id=run_id,
        organization_id=org, expect_run_id=run_id, holds_mail=False)
    assert folded is not None and "Let me move it." in folded["content"]
    stored = {"v": 1, "kind": "confirmation", "tool": "update_deal_status",
              "module": "agent:orchestrator", "agent": "orchestrator",
              "arguments": {"deal_id": "d-neuro", "stage": "Payment Complete"},
              "call_id": "call_abc", "card_text": "x", "act_keys": [], "digest": "d",
              "message_id": mid}
    assert pending_ask.insert_ask(org, {
        "request_id": rid, "thread_id": tid, "run_id": run_id, "actor_email": _ALICE,
        "agent_name": "orchestrator", "kind": "confirmation", "question": _title_of(tid),
        "payload": {"request_id": rid, "title": _title_of(tid)}, "stored_call": stored})
    assert pending_ask.move_ask(org, rid, to="parked", from_states=("open",)) is not None
    return rid, run_id, mid


async def _run_ends(tid: str) -> None:
    for _ in range(500):
        task = stream_relay._DETACHED_TASKS.get(tid)
        if task is None or task.done():
            if task is not None:
                with contextlib.suppress(BaseException):
                    await task
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the continuation did not end")


async def _quiet() -> None:
    """Let each detached run of the test end before the client closes, so
    a failed assertion fails fast and never hangs the loop at its end."""
    for task in list(stream_relay._DETACHED_TASKS.values()):
        with contextlib.suppress(BaseException):
            await asyncio.wait_for(asyncio.shield(task), timeout=10)


async def _stream(client, tid: str) -> list[dict[str, Any]]:
    keys = await client.keys(f"cc:*:stream:{tid}")
    assert len(keys) <= 1, keys
    if not keys:
        return []
    return [json.loads(f["event"]) for _eid, f in await client.xrange(keys[0])]


def _assistant_rows(w, tid: str) -> list[Any]:
    with w.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT id, content, tool_events, custom_events FROM chat_message "
            "WHERE session_id = :t AND role = 'assistant' ORDER BY timestamp_ms, id"),
            {"t": tid}))


def test_case_a_goes_on_in_the_same_reply(relay_scene, monkeypatch):
    """The production sequence of case A on the real stream and rows: one
    reply row, the parked run's id, the parked part kept, and no parked end."""
    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            rid, run_id, mid = await _parked_turn(w, tid, w.org_a)
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict), res
            assert res["resumed"] is True and res["sameReply"] is True, res
            assert res["runId"] == run_id and res["messageId"] == mid
            await _run_ends(tid)
            assert [r["run_id"] for r in RUNS[tid]] == [run_id]
            assert RUNS[tid][0]["resume"]["request_id"] == rid
            events = await _stream(client, tid)
            assert events[0]["type"] == "RUN_STARTED" and events[0]["runId"] == run_id
            assert not [e for e in events if e.get("parked") is True], "the parked end went"
            texts = [e.get("delta") for e in events if e["type"] == "TEXT_MESSAGE_CONTENT"]
            assert texts == ["Let me move it.", "The deal moved."], "no reset"
            assert events[-1]["type"] == "RUN_FINISHED"
            rows = _assistant_rows(w, tid)
            assert [r[0] for r in rows] == [mid], "ONE reply row"
            assert "Let me move it." in rows[0][1] and "The deal moved." in rows[0][1]
            tools = rows[0][2]
            assert [(t["id"], t["status"]) for t in tools] == [("call_abc", "done")]
            names = [e["name"] for e in rows[0][3]]
            assert "confirmation_requested" in names and "confirmation_resolved" in names
            assert _user_rows(w, tid) == 1, "no member turn"
            assert _row(w, w.org_a, rid) == ("answered", "APPROVE", True)
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_late_decline_of_a_case_a_card_takes_the_path_of_4a_2(relay_scene, monkeypatch):
    """Verifier of PR 2583, the R8 fence of the decline rule. The card is
    ready for case A: it parked, its reply is the last turn, and the room did
    not change. A late "Not now" still takes the path of RESUME-4a-2: a NEW
    run id, the 200 of 4a-2 with no ``sameReply`` and no ``messageId``, the
    row ``closed``, the stream reset, no tool, and part one kept in the
    parked row. Mutation: drop ``None if declined else`` in
    ``_resume_from_row`` -> the decline takes the parked run's id and its
    reply row -> red."""
    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            rid, run_id, mid = await _parked_turn(w, tid, w.org_a)
            before = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            res = await _decline(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict), res
            assert res == {"ok": True, "resumed": True, "declined": True,
                           "threadId": tid, "runId": res["runId"]}, res
            assert res["runId"] != run_id, "a new run, never the parked one"
            await _run_ends(tid)
            await _quiet()
            (cont,) = RUNS[tid]
            assert cont["run_id"] == res["runId"] and cont["resume"]["declined"] is True
            assert "same_reply" not in cont["resume"], "no case A kwarg"
            assert _row(w, w.org_a, rid) == ("closed", None, True)
            events = await _stream(client, tid)
            assert events[0]["type"] == "RUN_STARTED" and events[0]["runId"] == res["runId"]
            assert not events[0].get("resumed"), "the start of a decline is never marked"
            texts = [e.get("delta") for e in events if e["type"] == "TEXT_MESSAGE_CONTENT"]
            assert texts == ["Nothing was done."], "the stream was reset"
            assert not [e for e in events if e["type"] == "TOOL_CALL_START"], "no tool"
            rows = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            assert rows[mid] == before[mid], "part one is kept in the parked row"
            (new,) = set(rows) - {mid}
            assert "Nothing was done." in rows[new] and "Let me move it." not in rows[new]
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_true_twin_takes_the_old_path_and_never_case_a(relay_scene, monkeypatch):
    """Verifier of PR 2583: the REAL HRD-22b witness composes with case A.
    The card is ready for case A, and a twin of it (the same member, title,
    detail and context) was approved after it was asked, in another thread.
    ``_resume_from_row`` asks ``twin_ran`` before the claim, so the late
    Approve takes the old path: the 409 ``run_restarted``, no continuation,
    no kept stream, and the parked reply as it was. The twin is approved one
    minute after the card by the database clock, so a clock that steps back
    cannot hide it. Mutation: drop the ``twin_ran`` check -> case A runs ->
    red."""
    w = relay_scene
    monkeypatch.setattr(late_approve, "twin_ran", _REAL_TWIN_RAN)

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            rid, _run_id, _mid = await _parked_turn(w, tid, w.org_a)
            before = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            stream_before = await _stream(client, tid)
            with w.admin_engine.begin() as c:
                c.execute(text(
                    "INSERT INTO chat_pending_ask (organization_id, request_id, thread_id, "
                    "  actor_email, agent_name, kind, question, payload, state, answer, "
                    "  answered_at) "
                    "VALUES (CAST(:o AS uuid), :r, :t, :a, 'orchestrator', 'confirmation', "
                    "  :q, CAST(:p AS jsonb), 'answered', 'APPROVE', "
                    "  now() + interval '1 minute')"),
                    {"o": w.org_a, "r": uuid.uuid4().hex, "t": f"{tid}-twin", "a": _ALICE,
                     "q": _title_of(tid), "p": json.dumps({"title": _title_of(tid)})})
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert getattr(res, "status_code", None) == 409, res
            assert res.detail["error"] == "run_restarted"
            assert RUNS.get(tid) is None, "no continuation ran"
            assert await _stream(client, tid) == stream_before, "the stream is as it was"
            assert {r[0]: r[1] for r in _assistant_rows(w, tid)} == before
            assert _row(w, w.org_a, rid)[:2] == ("answered", "APPROVE"), "the old path"
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_the_case_a_checks_on_real_rows(relay_scene, monkeypatch):
    """``reply_is_last_turn`` under RLS, and ``parked_end_of`` on the real
    stream, through ``_same_reply_of``. P2-2: a shown row with the same
    ``timestamp_ms`` and a larger id comes after the reply, as
    ``_get_messages`` orders it. Mutation: ``>=``, or the id left out of the
    order -> red."""
    import functools
    import time

    from gateway.routes import agent as agent_routes
    from gateway.routes.chat import reply_is_last_turn

    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            rid, run_id, mid = await _parked_turn(w, tid, w.org_a)
            row = pending_ask.read_ask(w.org_a, rid)
            stored = pending_ask.read_stored_call(w.org_a, rid)
            assert stored is not None and stored["message_id"] == mid
            same = functools.partial(agent_routes._same_reply_of, member=_ALICE)
            assert reply_is_last_turn(tid, mid, organization_id=w.org_a) is True

            # P2-2, the tie: the same millisecond as the reply.
            with w.admin_engine.connect() as c:
                ts = int(c.execute(text("SELECT timestamp_ms FROM chat_message WHERE id = :m"),
                                   {"m": mid}).scalar_one())
            _chat_row(w, tid, w.org_a, "a-tie", role="user", content="Before, in display order",
                      ts=ts, kind="human")
            assert reply_is_last_turn(tid, mid, organization_id=w.org_a) is True, "a smaller id"
            _chat_row(w, tid, w.org_a, "zz-tie", role="user", content="After, in display order",
                      ts=ts, kind="human")
            assert reply_is_last_turn(tid, mid, organization_id=w.org_a) is False, "a larger id"
            assert await same(w.org_a, tid, row, stored) is None
            with w.admin_engine.begin() as c:
                c.execute(text("DELETE FROM chat_message WHERE id IN ('a-tie', 'zz-tie')"))
            assert reply_is_last_turn(tid, mid, organization_id=w.org_a) is True
            assert reply_is_last_turn(tid, mid, organization_id=w.org_b) is False, "RLS"
            assert reply_is_last_turn(tid, "m-none", organization_id=w.org_a) is False
            assert await same(w.org_a, tid, row, stored) == (run_id, mid)

            later = int(time.time() * 1000) + 60_000
            # The empty agent row of a refused start shows to no reader.
            _chat_row(w, tid, w.org_a, "hidden-1", role="assistant", content="",
                      ts=later, kind="agent")
            assert reply_is_last_turn(tid, mid, organization_id=w.org_a) is True
            _chat_row(w, tid, w.org_a, "u-later", role="user", content="And Orbit?",
                      ts=later, kind="human")
            assert reply_is_last_turn(tid, mid, organization_id=w.org_a) is False
            assert await same(w.org_a, tid, row, stored) is None, "not the last turn"
            with w.admin_engine.begin() as c:
                c.execute(text("DELETE FROM chat_message WHERE id = 'u-later'"))
            assert await same(w.org_a, tid, row, stored) == (run_id, mid), "non-vacuity"

            assert await same(w.org_a, tid, row, {**stored, "message_id": None}) is None
            assert await same(w.org_a, tid, {**row, "run_id": "run-other"}, stored) is None
            assert await same(w.org_a, tid, {**row, "state": "open"}, stored) is None
            await stream_relay.push_event(tid, {"type": "RUN_FINISHED", "cancelled": True}, organization_id=w.org_a)
            assert await stream_relay.parked_end_of(tid, run_id, organization_id=w.org_a) is None, "a Stop came after"
            assert await same(w.org_a, tid, row, stored) is None
            await client.delete(f"cc:{w.org_a}:stream:{tid}")
            assert await same(w.org_a, tid, row, stored) is None, "the stream expired"
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


@pytest.mark.parametrize("how", ["expired", "taken"])
def test_a_lost_parked_end_keeps_the_old_row_and_opens_a_new_reply(how, relay_scene, monkeypatch):
    """The parked end goes after ``_same_reply_of`` read it. ``expired``: the
    stream goes before the start. ``taken`` (P2-1): another party takes the
    entry after the check of the start, so the XDEL deletes 0. The real
    ``start_detached`` refuses before the thread reads as active, and the
    same claim opens a NEW reply. The old row keeps its words."""
    w = relay_scene
    real_start = stream_relay.start_detached
    real_end = stream_relay.parked_end_of

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        lost: list[str] = []

        async def _start(thread_id, gen, **kw):
            if kw.get("keep_stream") and not lost and how == "expired":
                lost.append(thread_id)
                await client.delete(f"cc:{w.org_a}:stream:{thread_id}")  # it expired just now
            return await real_start(thread_id, gen, **kw)

        reads: list[str] = []

        async def _end_then_taken(thread_id, run_id, *, organization_id):
            end = await real_end(thread_id, run_id, organization_id=organization_id)
            reads.append(thread_id)
            if how == "taken" and end is not None and len(reads) == 2 and not lost:
                # The second read is the start's own check. Another party
                # takes the entry right after it.
                assert await client.xdel(f"cc:{w.org_a}:stream:{thread_id}", end) == 1
                lost.append(thread_id)
            return end

        monkeypatch.setattr(stream_relay, "start_detached", _start)
        monkeypatch.setattr(stream_relay, "parked_end_of", _end_then_taken)
        try:
            tid = _new_chat(w, w.org_a)
            rid, run_id, mid = await _parked_turn(w, tid, w.org_a)
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict), res
            assert lost == [tid], "non-vacuity: the stream went at the start"
            assert res["resumed"] is True and res["sameReply"] is False, res
            assert res["runId"] != run_id and res["messageId"] != mid
            await _run_ends(tid)
            rows = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            assert set(rows) == {mid, res["messageId"]}, "the old row and ONE new row"
            assert "Let me move it." in rows[mid] and "The deal moved." not in rows[mid]
            assert "The deal moved." in rows[res["messageId"]]
            assert _row(w, w.org_a, rid) == ("answered", "APPROVE", True), "ONE claim"
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


@pytest.mark.parametrize(("at_park", "now", "same"), [
    ((_ALICE,), (_ALICE, _CAROL_A), False),
    ((_ALICE, _BOB), (_ALICE, _BOB, _CAROL_A), False),
    ((_ALICE, _BOB), (_ALICE,), False),
    ((_ALICE, _BOB), (_ALICE, _BOB), True),
], ids=["solo-then-joined", "shared-then-joined", "shared-then-left", "shared-same"])
def test_a_changed_room_gives_a_new_reply(at_park, now, same, relay_scene, monkeypatch):
    """P1 on the real rows. A member who joined after the park has a
    waterline after part one, and a member who left must not shape the
    label. So each change of the members gives case B under the same claim:
    a new run, a new row, and the old row keeps part one. The same members
    give case A (non-vacuity). Mutation: drop the member check of
    ``_same_reply_of`` -> the joined and left cases resume in the old reply
    -> red."""
    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            _room_rows(w, tid, w.org_a, *at_park)
            rid, run_id, mid = await _parked_turn(w, tid, w.org_a)
            with w.admin_engine.connect() as c:
                label = c.execute(text("SELECT authority FROM chat_message WHERE id = :m"),
                                  {"m": mid}).scalar_one()
            if len(at_park) > 1:
                assert label["members"] == sorted(at_park), "the park wrote the label"
            else:
                assert label is None, "a solo park writes no label"
            with w.admin_engine.begin() as c:
                for m in set(at_park) - set(now):
                    c.execute(text("DELETE FROM chat_session_participant "
                                   "WHERE session_id = :s AND subject = :m"), {"s": tid, "m": m})
            _room_rows(w, tid, w.org_a, *[m for m in now if m not in at_park])  # joined
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict), res
            assert res["resumed"] is True and res["sameReply"] is same, res
            await _run_ends(tid)
            rows = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            if same:
                assert res["runId"] == run_id and set(rows) == {mid}
            else:
                assert res["runId"] != run_id and set(rows) == {mid, res["messageId"]}
                assert "The deal moved." not in rows[mid], "part one is kept as it was"
                assert [r["run_id"] for r in RUNS[tid]] == [res["runId"]], "ONE run"
            assert _row(w, w.org_a, rid) == ("answered", "APPROVE", True), "ONE claim"
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_trimmed_head_never_writes_over_part_one(relay_scene, monkeypatch):
    """P2-1 on the real stream and rows. Case A starts, then a trim takes the
    head of the stream (part one's ``RUN_STARTED``). The fold then holds one
    ``RUN_STARTED`` of the run, so it writes part two into a NEW row, and the
    reply row keeps part one. Mutation: fold a same-reply run with no
    fallback -> the reply row loses part one -> red."""
    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            rid, _run_id, mid = await _parked_turn(w, tid, w.org_a)
            TRIM_HEAD.append(True)
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict) and res["sameReply"] is True, res
            await _run_ends(tid)
            assert TRIM_HEAD == [], "non-vacuity: the head went"
            rows = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            assert len(rows) == 2 and mid in rows, rows
            assert "Let me move it." in rows[mid] and "The deal moved." not in rows[mid]
            (other,) = set(rows) - {mid}
            assert "The deal moved." in rows[other] and "Let me move it." not in rows[other]
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def _label(w, mid: str) -> Any:
    with w.admin_engine.connect() as c:
        return c.execute(text("SELECT authority FROM chat_message WHERE id = :m"),
                         {"m": mid}).scalar_one()


@pytest.mark.parametrize("change", ["cap granted", "cap taken"])
def test_a_cap_that_changed_after_the_park_gives_a_new_reply(change, relay_scene, monkeypatch):
    """Review round 2, P1. Alice and Bob share the room, and the members do
    not change. A cap that Bob gains, or loses, after the park changes the
    intersection of part two. So the label now differs from the label of the
    row, and the late Approve gives case B under the same claim. Mutation:
    compare the members only -> case A -> red."""
    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            CAPS[_ALICE] = {_ZOHO}
            CAPS[_BOB] = set() if change == "cap granted" else {_ZOHO}
            tid = _new_chat(w, w.org_a)
            _room_rows(w, tid, w.org_a, _ALICE, _BOB)
            rid, run_id, mid = await _parked_turn(w, tid, w.org_a)
            at_park = _label(w, mid)
            assert at_park["caps"] == ([] if change == "cap granted" else [_ZOHO])
            CAPS[_BOB] = {_ZOHO} if change == "cap granted" else set()
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict), res
            assert res["sameReply"] is False and res["runId"] != run_id, res
            await _run_ends(tid)
            await _quiet()
            rows = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            assert set(rows) == {mid, res["messageId"]} and "The deal moved." not in rows[mid]
            assert _label(w, mid) == at_park, "the old row keeps its label"
            assert _row(w, w.org_a, rid) == ("answered", "APPROVE", True), "ONE claim"
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_change_in_the_window_sends_part_two_to_its_own_row(relay_scene, monkeypatch):
    """Review round 2, P1, the window. The check passes, and case A starts.
    Then Bob gains a cap before part two runs. The final fold reads the
    label of now, sees that it differs from the row's label, and writes part
    two into the fallback row. The reply row keeps part one and its label.
    Mutation: drop the label test of the fold -> part two lands in the
    reply row -> red."""
    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            CAPS[_ALICE], CAPS[_BOB] = {_ZOHO}, set()
            tid = _new_chat(w, w.org_a)
            _room_rows(w, tid, w.org_a, _ALICE, _BOB)
            rid, run_id, mid = await _parked_turn(w, tid, w.org_a)
            at_park = _label(w, mid)

            async def _grant() -> None:
                CAPS[_BOB] = {_ZOHO}

            IN_WINDOW.append(_grant)
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict) and res["sameReply"] is True, res
            assert res["runId"] == run_id and res["messageId"] == mid
            await _run_ends(tid)
            await _quiet()
            assert IN_WINDOW == [], "non-vacuity: the grant came in the window"
            rows = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            assert len(rows) == 2 and mid in rows, rows
            assert "Let me move it." in rows[mid] and "The deal moved." not in rows[mid]
            (other,) = set(rows) - {mid}
            assert "The deal moved." in rows[other] and "Let me move it." not in rows[other]
            assert _label(w, mid) == at_park
            assert _label(w, other)["caps"] == [_ZOHO], "part two has the label of now"
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_member_who_left_and_came_back_gives_a_new_reply(relay_scene, monkeypatch):
    """Review round 2, P2-b. Bob leaves and comes back after the park. The
    set of members is the same, but his history waterline is later than the
    reply row, so a reload would hide part two from him. Case B. Mutation:
    drop the waterline test of ``_LAST_TURN_SQL`` -> case A -> red."""
    import time

    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            _room_rows(w, tid, w.org_a, _ALICE, _BOB)
            rid, run_id, _mid = await _parked_turn(w, tid, w.org_a)
            with w.admin_engine.begin() as c:
                c.execute(text("UPDATE chat_session_participant SET join_message_ts = :t "
                               "WHERE session_id = :s AND subject = :m"),
                          {"t": int(time.time() * 1000) + 5_000, "s": tid, "m": _BOB})
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict), res
            assert res["sameReply"] is False and res["runId"] != run_id, res
            await _run_ends(tid)
            await _quiet()
            assert _row(w, w.org_a, rid) == ("answered", "APPROVE", True), "ONE claim"
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


@pytest.mark.parametrize("how", ["raise", "death", "trim through the start"])
def test_a_continuation_with_no_start_never_writes_part_one_again(how, relay_scene, monkeypatch):
    """Review round 2, P2-a (a), and round 3, P2-1. No start of the
    continuation is in the replay, and the reply row keeps part one as it
    was in each case.

    * ``raise``: the run raises after the XDEL and before its start. Its
      RUN_ERROR folds into no row, so nothing new is written.
    * ``death``: the process dies there. The sweep (``recover_dead_run``)
      pushes ``run_interrupted``. The fold cuts the stream at the deleted end
      (``parkedEndId`` of the run record), so the marker lands on the
      fallback row.
    * ``trim through the start``: a part two longer than MAXLEN loses part
      one AND its own start to a trim. The rest of part two still lands on
      the fallback row.

    Mutation: give back "nothing new" when no start is in the replay ->
    ``death`` and ``trim`` write no row -> red. Fold the whole replay into
    the fallback row -> part one shows twice -> red."""
    from gateway.chat_recovery import recover_dead_run
    from orchestrator import run_liveness

    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            rid, _run_id, mid = await _parked_turn(w, tid, w.org_a)
            before = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            hold = asyncio.Event()
            if how == "raise":
                RAISE_BEFORE_START.append(True)
            elif how == "death":
                HOLD_BEFORE_START.append(hold)
            else:
                TRIM_THROUGH_START.append(True)
            parked_end = (await client.xrevrange(f"cc:{w.org_a}:stream:{tid}", count=1))[0][0]
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict) and res["sameReply"] is True, res
            if how == "death":
                # The process "dies": this process no longer holds the run,
                # so its owner reads as dead, and the sweep closes it.
                raw = None
                for _ in range(200):
                    raw = await client.hget(
                        run_liveness.instance_runs_key(run_liveness.INSTANCE_ID), tid)
                    if raw:
                        break
                    await asyncio.sleep(0.01)
                # Round 3 delta, P2-2: the sweep's OWN copy of the cut, in the
                # record of the run (the hset of `record_instance_run`).
                assert raw and json.loads(raw)["parkedEndId"] == parked_end, raw
                run_liveness._LOCAL_RUNS.discard(tid)
                assert await run_liveness.run_liveness(tid, organization_id=w.org_a) == "dead"
                assert await recover_dead_run(tid, why="test", organization_id=w.org_a) is not None
                # The sweep alone wrote the fallback row and its marker. The
                # task that waits has not folded anything yet.
                swept = {r[0]: r[1] for r in _assistant_rows(w, tid)}
                assert swept[mid] == before[mid] and len(swept) == 2, swept
                (swept_row,) = set(swept) - {mid}
                with w.admin_engine.connect() as c:
                    swept_names = [e["name"] for e in c.execute(text(
                        "SELECT custom_events FROM chat_message WHERE id = :m"),
                        {"m": swept_row}).scalar_one()]
                assert run_liveness.INTERRUPTED_EVENT in swept_names, swept_names
                # The dead process never runs again: its task ends here, and
                # its own fold (the drain's finally) writes the same row.
                task = stream_relay._DETACHED_TASKS.get(tid)
                assert task is not None and not task.done()
                task.cancel()
            await _run_ends(tid)
            await _quiet()
            rows = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            assert rows[mid] == before[mid], "part one is never written again"
            if how == "raise":
                assert rows == before, "nothing new"
                return
            (other,) = set(rows) - {mid}
            with w.admin_engine.connect() as c:
                names = [e["name"] for e in c.execute(text(
                    "SELECT custom_events FROM chat_message WHERE id = :m"),
                    {"m": other}).scalar_one()]
            if how == "death":
                assert run_liveness.INTERRUPTED_EVENT in names, names
                assert "Let me move it." not in rows[other]
            else:
                assert "The deal moved." in rows[other], rows
                assert "Let me move it." not in rows[other]
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_case_b_run_that_parks_again_can_go_on_in_its_own_reply(relay_scene, monkeypatch):
    """Advisor of round 2. A case B run starts a stream of its own, and its
    start carries no mark. So when that run parks again, a late Approve of
    its new card goes on in ITS reply (case A). Mutation: mark every
    continuation start -> the head of the case B stream is marked -> case
    B again -> red."""
    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            rid, _run_id, mid = await _parked_turn(w, tid, w.org_a)
            await client.delete(f"cc:{w.org_a}:stream:{tid}")  # the stream expired: case B
            PARK_AT_END.append(True)
            first = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(first, dict) and first["sameReply"] is False, first
            await _run_ends(tid)
            await _quiet()
            run_b, row_b = first["runId"], first["messageId"]
            starts = [e.get("resumed") for e in await _stream(client, tid)
                      if e["type"] == "RUN_STARTED"]
            assert starts == [None], "a case B start carries no mark"
            rid2 = uuid.uuid4().hex
            assert pending_ask.insert_ask(w.org_a, {
                "request_id": rid2, "thread_id": tid, "run_id": run_b,
                "actor_email": _ALICE, "agent_name": "orchestrator", "kind": "confirmation",
                "question": _title_of(tid),
                "payload": {"request_id": rid2, "title": _title_of(tid)},
                "stored_call": {"v": 1, "kind": "confirmation", "tool": "update_deal_status",
                                "module": "agent:orchestrator", "agent": "orchestrator",
                                "arguments": {"deal_id": "d-orbit", "stage": "Won"},
                                "call_id": "call_def", "card_text": "y", "act_keys": [],
                                "digest": "e", "message_id": row_b}})
            assert pending_ask.move_ask(w.org_a, rid2, to="parked",
                                        from_states=("open",)) is not None
            second = await _answer(tid, rid2, _ALICE, w.org_a)
            assert isinstance(second, dict) and second["sameReply"] is True, second
            assert second["runId"] == run_b and second["messageId"] == row_b
            await _run_ends(tid)
            await _quiet()
            rows = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            assert set(rows) == {mid, row_b}, rows
            assert "The deal moved." in rows[row_b] and "Part 3." in rows[row_b]
            assert "The deal moved." not in rows[mid]
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


@pytest.mark.parametrize("trim", [False, True], ids=["whole", "trimmed head, two starts left"])
def test_three_parts_go_into_one_row_unless_a_trim_took_part_one(trim, relay_scene, monkeypatch):
    """Review round 2, P2-a (b). Part one parks, a late Approve goes on, part
    two parks again, and a second late Approve goes on. Whole: the one row
    holds the three parts. A trim of part one's start before part three
    leaves two continuation starts: part three goes into its own row, and
    the reply row keeps parts one and two. Mutation: decide by the count of
    starts -> the trimmed replay writes over the reply row -> red."""
    w = relay_scene

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            rid, run_id, mid = await _parked_turn(w, tid, w.org_a)
            PARK_AT_END.append(True)
            first = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(first, dict) and first["sameReply"] is True, first
            await _run_ends(tid)
            await _quiet()
            # The second card of part two, as its park leaves it.
            rid2 = uuid.uuid4().hex
            assert pending_ask.insert_ask(w.org_a, {
                "request_id": rid2, "thread_id": tid, "run_id": run_id,
                "actor_email": _ALICE, "agent_name": "orchestrator", "kind": "confirmation",
                "question": _title_of(tid),
                "payload": {"request_id": rid2, "title": _title_of(tid)},
                "stored_call": {"v": 1, "kind": "confirmation", "tool": "update_deal_status",
                                "module": "agent:orchestrator", "agent": "orchestrator",
                                "arguments": {"deal_id": "d-orbit", "stage": "Won"},
                                "call_id": "call_def", "card_text": "y", "act_keys": [],
                                "digest": "e", "message_id": mid}})
            assert pending_ask.move_ask(w.org_a, rid2, to="parked",
                                        from_states=("open",)) is not None
            if trim:
                TRIM_HEAD.append(True)
            second = await _answer(tid, rid2, _ALICE, w.org_a)
            assert isinstance(second, dict) and second["sameReply"] is True, second
            await _run_ends(tid)
            await _quiet()
            starts = [e.get("resumed") for e in await _stream(client, tid)
                      if e["type"] == "RUN_STARTED"]
            rows = {r[0]: r[1] for r in _assistant_rows(w, tid)}
            if not trim:
                assert starts == [None, True, True]
                assert set(rows) == {mid}
                assert all(t in rows[mid] for t in ("Let me move it.", "The deal moved.",
                                                    "Part 3."))
            else:
                assert starts == [True, True], "part one's start went"
                assert len(rows) == 2 and mid in rows, rows
                assert "Let me move it." in rows[mid] and "The deal moved." in rows[mid]
                assert "Part 3." not in rows[mid]
                (other,) = set(rows) - {mid}
                assert "Part 3." in rows[other] and "Let me move it." not in rows[other]
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


@pytest.mark.parametrize("both", [True, False], ids=["both flags", "late approve off"])
def test_a_real_park_keeps_the_stream_24h(both, relay_scene, monkeypatch):
    """D-RES-7 with the real ``pending_ask.park`` and the real drain of
    ``start_detached``. The second ``mark_inactive`` stands for the
    executor's. With a flag off, the stream keeps the life of before."""
    from acb_common import get_settings

    w = relay_scene
    if not both:
        monkeypatch.setattr(get_settings(), "chat_late_approve_orgs", "")

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            rid = uuid.uuid4().hex
            assert pending_ask.insert_ask(w.org_a, {
                "request_id": rid, "thread_id": tid, "run_id": "run-p", "actor_email": _ALICE,
                "agent_name": "orchestrator", "kind": "confirmation",
                "question": _title_of(tid), "payload": {"request_id": rid, "title": _title_of(tid)}})
            hold = asyncio.Event()

            async def _waits():
                await stream_relay.push_event(
                    tid, {"type": "RUN_STARTED", "runId": "run-p", "threadId": tid}, organization_id=w.org_a)
                await hold.wait()
                yield ""

            task = await stream_relay.start_detached(
                tid, _waits(), actor=_ALICE, organization_id=w.org_a,
                record={"runId": "run-p", "messageId": "m-p", "agent": "orchestrator"})
            for _ in range(200):
                if await client.exists(f"cc:{w.org_a}:stream:{tid}"):
                    break
                await asyncio.sleep(0.01)

            async def _org() -> str:
                return w.org_a

            pending_ask._INSERTS[rid] = asyncio.ensure_future(_org())
            fut = asyncio.get_running_loop().create_future()
            assert await pending_ask.park(rid, tid, fut) is True
            with contextlib.suppress(BaseException):
                await asyncio.wait_for(task, timeout=10)
            await stream_relay.mark_inactive(tid, organization_id=w.org_a)
            events = await _stream(client, tid)
            assert events[-1] == {"type": "RUN_FINISHED", "threadId": tid, "parked": True}
            ttl = await client.ttl(f"cc:{w.org_a}:stream:{tid}")
            if both:
                assert stream_relay.STREAM_TTL_SECONDS < ttl <= stream_relay.PARKED_STREAM_TTL_SECONDS
            else:
                assert 0 < ttl <= stream_relay.STREAM_TTL_SECONDS, ttl
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_card_parked_at_the_stop_goes_on_in_the_same_reply(relay_scene, monkeypatch):
    """RESUME-5 on the real stream, the real rows and the real fold. A real
    detached run asks the Neuropeak card and waits. The stop parks it in its
    own task. The next process sweeps nothing onto it, and a late Approve
    goes on in the same reply row, with the parked run's id."""
    import time

    from gateway.chat_fold import persist_final_assistant_message
    from gateway.routes import agent as agent_routes
    from orchestrator import run_liveness

    w = relay_scene
    monkeypatch.setattr(pending_ask, "park_after_seconds", lambda: 30.0)
    DEALS.clear()
    DEALS.update({"d-neuro": "Neuropeak", "d-orbit": "Orbit"})

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            run_id, mid = f"run-{uuid.uuid4().hex[:8]}", f"m-{uuid.uuid4().hex[:8]}"
            _chat_row(w, tid, w.org_a, f"u-{uuid.uuid4().hex[:8]}", role="user",
                      content="Move Neuropeak to Payment Complete.",
                      ts=int(time.time() * 1000) - 60_000, kind="human")
            agent_routes._mint_run_row(tid, mid, member=_ALICE, agent_name="orchestrator",
                                       organization_id=w.org_a)

            async def _fold() -> None:
                await persist_final_assistant_message(
                    tid, mid, user_id=_ALICE, agent_name="orchestrator", run_id=run_id,
                    organization_id=w.org_a, expect_run_id=run_id, holds_mail=False)

            async def _the_run():
                _bind_run(tid, w.org_a, _ALICE)
                await stream_relay.push_event(
                    tid, {"type": "RUN_STARTED", "runId": run_id, "threadId": tid}, organization_id=w.org_a)
                await stream_relay.push_event(tid, {
                    "type": "TEXT_MESSAGE_CONTENT", "messageId": "seg-1",
                    "delta": "Let me move it."}, organization_id=w.org_a)
                await _wrapped(update_deal_status)(deal_id="d-neuro", stage="Payment Complete")
                yield ""  # never reached: the park ends the run

            await stream_relay.start_detached(
                tid, _the_run(), actor=_ALICE, organization_id=w.org_a, on_complete=_fold,
                record={"runId": run_id, "messageId": mid, "agent": "orchestrator"})
            for _ in range(1000):
                waits = list(pending_ask._STOP_WAITS)
                if waits:
                    break
                await asyncio.sleep(0.01)
            else:
                raise AssertionError("the card never waited")
            (rid,) = waits
            await pending_ask._insert_org(rid, pop=False)
            assert await pending_ask.park_at_stop() == {"tried": 1, "parked": 1}
            await _run_ends(tid)
            assert _row(w, w.org_a, rid) == ("parked", None, False), "parked, call kept"
            old = run_liveness.INSTANCE_ID
            assert not await client.hexists(run_liveness.instance_runs_key(old), tid)
            assert not await client.exists(f"cc:{w.org_a}:active:{tid}")

            # The next process: a new instance id, and no heartbeat for the old.
            await client.sadd(run_liveness.INSTANCES_KEY, old)
            await client.delete(run_liveness.instance_key(old))
            monkeypatch.setattr(run_liveness, "INSTANCE_ID", f"next:{uuid.uuid4().hex[:8]}")
            monkeypatch.setattr(stream_relay, "_PARKED_STREAMS", {})
            assert await run_liveness.sweep_dead_instances() == []
            events = await _stream(client, tid)
            assert not [e for e in events if e.get("name") == run_liveness.INTERRUPTED_EVENT]
            assert events[-1] == {"type": "RUN_FINISHED", "threadId": tid, "parked": True}
            assert await client.ttl(f"cc:{w.org_a}:stream:{tid}") > stream_relay.STREAM_TTL_SECONDS
            (before,) = _assistant_rows(w, tid)
            assert before[0] == mid and "Let me move it." in before[1]

            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict), res
            assert res["resumed"] is True and res["sameReply"] is True, res
            assert res["runId"] == run_id and res["messageId"] == mid
            await _run_ends(tid)
            rows = _assistant_rows(w, tid)
            assert [r[0] for r in rows] == [mid], "ONE reply row"
            assert "Let me move it." in rows[0][1] and "The deal moved." in rows[0][1]
            assert _user_rows(w, tid) == 1, "no member turn"
            assert _row(w, w.org_a, rid) == ("answered", "APPROVE", True)
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


# ---------------------------------------------------------------------------
# RESUME-4a-2 (task 3478, D-RES-9): a late decline reaches the model
# ---------------------------------------------------------------------------

def test_a_late_decline_closes_once_and_no_tool_runs(scene, monkeypatch):
    """A late "Not now" of a parked plain card: 200 ``resumed`` and
    ``declined``, the row ``closed`` once with no stored call, ONE
    continuation whose note says that nothing was done, no new card, no
    member turn, and ZERO writes on the fake CRM transport."""
    from acb_skills.ask_tools import CARD_DECLINED, card_outcome_text

    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            rid = await _park(r, tid, w.org_a)
            res = await _decline(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict), res
            assert res == {"ok": True, "resumed": True, "declined": True,
                           "threadId": tid, "runId": res["runId"]}
            assert isinstance(res["runId"], str) and res["runId"]
            await _settle()
            assert PATCHES == [], "no tool ran"
            assert _row(w, w.org_a, rid) == ("closed", None, True)
            assert len(STARTED) == 1 and len(NOTES) == 1
            assert card_outcome_text(CARD_DECLINED) in NOTES[0]
            assert "<<<card-values>>>" in NOTES[0] and "Metorite ran the tool" not in NOTES[0]
            assert len(_cards(r, tid)) == 1, "no new card"
            assert _user_rows(w, tid) == 0, "no member turn"
            again = await _decline(tid, rid, _ALICE, w.org_a)
            assert getattr(again, "status_code", None) == 409
            approve = await _answer(tid, rid, _ALICE, w.org_a)
            assert getattr(approve, "status_code", None) == 409
            await _settle()
            assert len(STARTED) == 1 and PATCHES == [], "a second answer runs nothing"
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_two_declines_at_once_and_exactly_one_wins(scene):
    w, r = scene
    tid = w.t_alice
    rid = asyncio.run(_park(r, tid, w.org_a))
    results: list[Any] = []
    gate = threading.Barrier(2)

    def _claim() -> None:
        gate.wait()
        results.append(pending_ask.claim_declined_call(
            w.org_a, rid, member=_ALICE, thread_id=tid))

    threads = [threading.Thread(target=_claim) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    won = [x for x in results if x is not None]
    assert len(results) == 2 and len(won) == 1, results
    assert won[0]["tool"] == "update_deal_status" and won[0]["arguments"]["deal_id"] == "d-neuro"
    assert _row(w, w.org_a, rid) == ("closed", None, True)
    assert pending_ask.claim_stored_call(
        w.org_a, rid, member=_ALICE, thread_id=tid, answer="APPROVE") is None, "no Approve after"


def test_another_member_thread_or_org_declines_nothing(scene, monkeypatch):
    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            from gateway.routes import agent as agent_routes

            rid = await _park(r, tid, w.org_a)
            real_room = agent_routes._resolve_room

            class _SharedRoom:
                can_send = True
                is_shared = True

            monkeypatch.setattr(agent_routes, "_resolve_room", lambda *_a, **_k: _SharedRoom())
            bob = await _decline(tid, rid, _BOB, w.org_a)
            assert getattr(bob, "status_code", None) == 409
            monkeypatch.setattr(agent_routes, "_resolve_room", real_room)
            other = await _decline("t-other-thread", rid, _ALICE, w.org_a)
            assert getattr(other, "status_code", None) in (403, 409)
            carol = await _decline(tid, rid, _CAROL, w.org_b)
            assert getattr(carol, "status_code", None) in (403, 409)
            assert STARTED == [] and PATCHES == []
            assert _row(w, w.org_a, rid)[0] == "parked", "nobody moved the row"
            for member, thread, org in ((_BOB, tid, w.org_a), (_ALICE, "t-x", w.org_a),
                                        (_ALICE, tid, w.org_b)):
                assert pending_ask.claim_declined_call(
                    org, rid, member=member, thread_id=thread) is None
            assert _row(w, w.org_a, rid) == ("parked", None, False)
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_an_expired_row_declines_nothing(scene, monkeypatch):
    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            rid = await _park(r, tid, w.org_a)
            with w.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE chat_pending_ask SET expires_at = now() - interval '1 minute' "
                    "WHERE organization_id = CAST(:o AS uuid) AND request_id = :r"),
                    {"o": w.org_a, "r": rid})
            res = await _decline(tid, rid, _ALICE, w.org_a)
            assert getattr(res, "status_code", None) == 409
            assert pending_ask.claim_declined_call(
                w.org_a, rid, member=_ALICE, thread_id=tid) is None
            assert STARTED == [] and PATCHES == []
            assert _row(w, w.org_a, rid)[0] == "parked"
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_refusal_after_the_decline_claim_keeps_the_row_closed(scene, monkeypatch):
    """Review of 4a-2, P2-1 (b), on the real rows. The run route refuses once
    after the decline claim. A decline ALWAYS closes the card: the row stays
    ``closed`` with no stored call, the answer is the 200 of a late decline
    (no ``resumed``), no tool runs, and the slot goes. A later Approve and a
    second decline find nothing. The real restore never moves the closed row.
    Mutation: give the declined claim back and raise -> 409 and a row that
    waits -> red."""
    from orchestrator import run_cap

    w, r = scene
    tid = w.t_alice
    released: list[str] = []
    real_release = run_cap.release_member_slot

    async def _release(*, organization_id, thread_id):
        released.append(thread_id)
        await real_release(organization_id=organization_id, thread_id=thread_id)

    monkeypatch.setattr(run_cap, "release_member_slot", _release)

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            rid = await _park(r, tid, w.org_a)
            stored = pending_ask.read_stored_call(w.org_a, rid)
            assert stored is not None and stored["arguments"]["deal_id"] == "d-neuro"
            REFUSE.append(True)
            refused = await _decline(tid, rid, _ALICE, w.org_a)
            assert refused == {"ok": True, "declined": True}, refused
            assert _row(w, w.org_a, rid) == ("closed", None, True), "the card closed"
            assert pending_ask.read_stored_call(w.org_a, rid) is None
            assert released == [tid], "the slot went"
            await _settle()
            assert STARTED == [] and PATCHES == [], "no run and no tool"
            again = await _decline(tid, rid, _ALICE, w.org_a)
            assert getattr(again, "status_code", None) == 409
            approve = await _answer(tid, rid, _ALICE, w.org_a)
            assert getattr(approve, "status_code", None) == 409
            await _settle()
            assert STARTED == [] and PATCHES == [], "an Approve after it runs nothing"
            assert pending_ask.restore_stored_call(
                w.org_a, rid, member=_ALICE, thread_id=tid, stored=stored) is False, \
                "the restore never moves a closed row"
            assert _row(w, w.org_a, rid) == ("closed", None, True)
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_cap_refusal_of_a_decline_closes_the_row_as_before(scene, monkeypatch):
    """Review of 4a-2, P2-1 (a), on the real rows. A member at the run cap
    declines: no claim, no run, and the late decline of before closes the
    row with a 200. Mutation: answer the 429 for a decline -> red."""
    from orchestrator import run_cap

    w, r = scene
    tid = w.t_alice

    async def _full(**_k):
        return run_cap.Admission(False, 5, ("t1", "t2"))

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            rid = await _park(r, tid, w.org_a)
            monkeypatch.setattr(run_cap, "admit_member_run", _full)
            res = await _decline(tid, rid, _ALICE, w.org_a)
            assert res == {"ok": True, "declined": True}, res
            assert _row(w, w.org_a, rid) == ("closed", None, True)
            assert STARTED == [] and PATCHES == []
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


@pytest.mark.parametrize("flag", ["chat_resume_orgs", "chat_late_approve_orgs"])
def test_flag_off_a_late_decline_is_as_before(flag, scene, monkeypatch):
    """Either flag off: no stored call is read, no run starts, and the answer
    is the late decline of before (``{"ok": true, "declined": true}``)."""
    from acb_common import get_settings

    w, r = scene
    tid = w.t_alice
    reads: list[str] = []
    real = pending_ask.read_stored_call

    def _spy(org, rid):
        reads.append(rid)
        return real(org, rid)

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            rid = await _park(r, tid, w.org_a)
            monkeypatch.setattr(get_settings(), flag, "")
            monkeypatch.setattr(pending_ask, "read_stored_call", _spy)
            res = await _decline(tid, rid, _ALICE, w.org_a)
            assert res == {"ok": True, "declined": True}, res
            assert reads == [] and STARTED == [] and PATCHES == []
            assert _row(w, w.org_a, rid) == ("closed", None, True)
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


def test_a_twin_that_ran_takes_the_old_path_with_no_redis_mark(scene, monkeypatch):
    """HRD-22b (review, P1). Both flags on. Twin rows A and B park. A is
    approved and writes (one PATCH), and a stall of Redis leaves NO SPENT mark.
    B's late Approve then reads Postgres: A was answered APPROVE after B was
    asked, so ``_resume_from_row`` takes no claim. B gets the old path (the 409
    ``run_restarted``, a card shows), and no second PATCH goes out. Mutation:
    drop the ``twin_ran`` call of ``_resume_from_row`` -> B resumes and the
    stored call writes again."""
    monkeypatch.setattr(late_approve, "twin_ran", _REAL_TWIN_RAN)
    w, r = scene
    tid = w.t_alice

    async def go() -> None:
        client = await _client()
        _use_redis(monkeypatch, client)
        try:
            first = await _park(r, tid, w.org_a)
            twin = await _park(r, tid, w.org_a)
            res = await _answer(tid, first, _ALICE, w.org_a)
            assert isinstance(res, dict) and res["resumed"] is True
            await _settle()
            assert PATCHES == [("d-neuro", "Payment Complete")]
            await client.flushdb()  # the stall: no mark of the act survives
            res2 = await _answer(tid, twin, _ALICE, w.org_a)
            assert getattr(res2, "status_code", None) == 409
            assert res2.detail["error"] == "run_restarted"
            await _settle()
            assert PATCHES == [("d-neuro", "Payment Complete")], "no second write"
            assert _row(w, w.org_a, twin)[:2] == ("answered", "APPROVE")
        finally:
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())


# ---------------------------------------------------------------------------
# RESUME-2e (task 3818): the memory extraction of case A, on the real stream
# and rows
# ---------------------------------------------------------------------------

def test_the_case_a_extraction_reads_only_the_part_after_the_park(relay_scene, monkeypatch):
    """The production sequence of case A, with a recorder for the run end's
    memory extraction. The reply row gets both parts, as RESUME-2b built.
    The fold that the extraction gets holds part two only, under
    ``MEMORY_CONTENT_KEY``. The fold at the park has no key, so the end of
    the park extracts part one as before. Mutation: drop the key in
    ``persist_final_assistant_message`` -> part one reaches memory again ->
    red."""
    from gateway.chat_fold import MEMORY_CONTENT_KEY, build_extraction_conversation
    from gateway.routes import agent as agent_routes

    w = relay_scene
    seen: list[tuple[Any, ...]] = []

    async def _record(run_id, extract_user, history, message, folded, **_kw):
        seen.append((run_id, history, message, folded))
        return False

    monkeypatch.setattr(agent_routes, "_extract_run_memory", _record)

    async def go() -> None:
        client = await _client()
        _real_relay(monkeypatch, client)
        try:
            tid = _new_chat(w, w.org_a)
            rid, run_id, mid = await _parked_turn(w, tid, w.org_a)
            res = await _answer(tid, rid, _ALICE, w.org_a)
            assert isinstance(res, dict) and res["sameReply"] is True, res
            await _run_ends(tid)
            rows = _assistant_rows(w, tid)
            assert [r[0] for r in rows] == [mid], "ONE reply row"
            assert "Let me move it." in rows[0][1] and "The deal moved." in rows[0][1]
            (got,) = seen
            assert got[0] == run_id and got[1] == [] and got[2] == "", "no words"
            folded = got[3]
            assert "Let me move it." in folded["content"], "the row's fold, both parts"
            assert folded[MEMORY_CONTENT_KEY] == "The deal moved."
            # No words: no user turn, so the run end extracts nothing.
            assert build_extraction_conversation(got[1], got[2], folded) == []
            # A replayed steer gives a user turn. Memory then reads part two.
            conv = build_extraction_conversation([], "Also tell Bob.", folded)
            assert [m["content"] for m in conv if m["role"] == "assistant"] == [
                "The deal moved."]
        finally:
            await _quiet()
            await client.flushdb()
            await client.aclose()

    asyncio.run(go())
