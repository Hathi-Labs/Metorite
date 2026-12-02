"""WS-WB WB-5b part 2 — take, hand back and resolve, on a real database (R8).

Spec: ``project-docs/specs/whatsapp_bots.md`` §14.3 (WB-5b, "Take, hand back
and resolve"). Task 2656.

This suite calls the REAL routes ``POST /whatsapp/org/chats/{id}/take``,
``.../hand-back`` and ``.../resolve`` through the REAL router of the package,
with its ``feature:whatsapp`` gate. It runs against the phase-4 catalog of
``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role
``acb_app_h3rls``, and it skips nothing when a database is set. The audit
write is real too: ``acb_graph`` writes ``audit_event`` in the same catalog,
with ``ACB_GRAPH_TENANT_BIND`` on. Meta is a fake at the one network point of
a send, and no act may reach it.

R7 fences named here:

* ``wa-act-table``: each act moves only from its From states to its To state.
  Each other state gives 409 ``wrong_state`` and writes nothing.
* ``wa-act-cas``: a stale ``state_version`` gives 409 ``stale_version``. A
  second click gives 409, and no second line or event. Two acts at once on
  one chat, on two real connections: one wins and one gets 409.
* ``wa-act-dark``: with ``WHATSAPP_BOTS_ORGS`` off for the org, each act
  answers 404 and writes nothing.
* ``wa-act-visible``: only a member who can open the hand-over task acts. A
  member who cannot, a member of org B, a chat with no task, a deleted task
  and a bad id all give the same 404. ``feature:whatsapp`` gates the router.
* ``wa-act-trail``: each act leaves one audit event in the org of the session
  and one timeline line by the member. Neither holds a text of the contact,
  and the answer holds no phone and no ``wa_chat_id``.
* ``wa-act-merged``: the act follows the one hop of a merge, writes its line on
  the target and moves the key to it. A lost thread reads as NULL.
* ``wa-act-quiet``: an act never writes ``wa_event``, never sends, and never
  takes the capture lock or the outbound lock. It runs while another session
  holds both.
* ``wa-act-race``: an act against a running consumer pass waits on the chat
  row. A late message after a resolve opens nothing.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=5 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_handover_acts_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

import httpx
from acb_auth import UserContext, UserRole, build_access
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from tests.unit import _github_r8 as g
from tests.unit._tenant_ladder import tenant_engine_scope

# Fixtures used by name, so the imports are load-bearing even though ruff
# reads them as unused. ``_env`` is autouse here too.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_wa_handover_r8 import (  # noqa: F401
    _TEXT,
    W,
    _all,
    _assert_non_priv,
    _chat_row,
    _comments,
    _env,
    _exec,
    _flag,
    _ledger,
    _lock_waiters,
    _merge,
    _one,
    _set_thread,
    _settle,
    _tasks,
    _url,
    granted,
    meta,
)

pytestmark = _DB_GATE

REAL_CLIENT = httpx.AsyncClient
_ACTOR = "staff@wb5b-acts.test"
_HIDDEN = "nosee@wb5b-acts.test"
_ASSIGNEE = "helper@wb5b-acts.test"
_STAFF_B = "staff@wb5b-acts-b.test"
_KEY = "whatsapp_handover"
_PATHS = {"take": "take", "hand_back": "hand-back", "resolve": "resolve"}


# ── The world ───────────────────────────────────────────────────────────────


@pytest.fixture()
def audit_db(granted, monkeypatch):  # noqa: F811
    """``acb_graph`` writes ``audit_event`` in the promoted catalog, as the app
    role, bound to the org of the event (``test_admin_audit_org_r8.py``)."""
    import acb_audit.log as audit
    from acb_graph import db as graph_db

    eng = create_engine(_url(granted), future=True, poolclass=NullPool)
    factory = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
    monkeypatch.setattr(audit, "_OPERATOR_ORG_ID", None)
    monkeypatch.delenv("OPERATOR_ORG_ID", raising=False)
    monkeypatch.setenv("ACB_GRAPH_TENANT_BIND", "1")
    try:
        yield
    finally:
        eng.dispose()


@pytest.fixture()
def world(granted, monkeypatch, meta, audit_db):  # noqa: F811
    p = granted
    _settle(p)
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    a = W(p, p.org_a)
    a.setting()
    for email, org in ((_ACTOR, p.org_a), (_HIDDEN, p.org_a), (_ASSIGNEE, p.org_a),
                       (_STAFF_B, p.org_b)):
        g.seed_member(p, org, email)
    # The actor opens the tree of the queue. _HIDDEN and _ASSIGNEE do not.
    _exec(p, "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
          "created_by) VALUES (CAST(:o AS uuid), CAST(:pr AS uuid), :s, 'seed')",
          o=p.org_a, pr=a.root, s=_ACTOR)
    yield a
    _exec(p, "DELETE FROM org_settings WHERE key = :k", k=_KEY)
    _settle(p)


def _user(email: str, org: str, perms: tuple[str, ...] = ("feature:whatsapp",)) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(perms)), organization_id=org)


async def _call(p: Any, who: UserContext, act: str, chat: str, body: Any) -> httpx.Response:
    import acb_audit
    from gateway.routes.whatsapp import router

    resp = await g.call(p, who, [router], "POST", f"/whatsapp/org/chats/{chat}/{_PATHS[act]}",
                        real_client=REAL_CLIENT, body=body)
    await acb_audit.drain()
    return resp


def _act(w: W, act: str, chat: str, version: Any = 3, *, who: str = _ACTOR,
         org: str | None = None, perms: tuple[str, ...] = ("feature:whatsapp",),
         body: Any = None) -> httpx.Response:
    payload = {"state_version": version} if body is None else body
    return asyncio.run(asyncio.wait_for(
        _call(w.p, _user(who, org or w.org, perms), act, chat, payload), timeout=60))


def _audits(p: Any, chat: str) -> list[Any]:
    return _all(p, "SELECT organization_id::text AS org, actor, action, payload "
                "FROM audit_event WHERE target = :t ORDER BY at", t=f"wa_chat:{chat}")


def _lines(p: Any, task: str) -> list[Any]:
    return _all(p, "SELECT type, body, meta, created_by FROM pm_activities "
                "WHERE task_id = CAST(:t AS uuid) AND meta ? 'whatsapp' AND type = 'system' "
                "ORDER BY created_at", t=task)


def _thread(w: W, state: str | None, *, category: str = "todo",
            archived: bool = False) -> tuple[str, str, str]:
    """A chat that a hand-over holds in *state*, at version 3. Returns
    ``(chat id, wa_chat_id, task id)``."""
    chat, phone = w.chat()
    task = w.task(category=category, archived=archived)
    _set_thread(w.p, chat, state=state, task=task, at=datetime.now(UTC) - timedelta(hours=1))
    return chat, phone, task


def _wrote_nothing(w: W, chat: str, task: str, *, state: str | None) -> None:
    row = _chat_row(w.p, chat)
    assert (row.conversation_state, row.state_version, row.task) == (state, 3, task)
    assert _lines(w.p, task) == [] and _audits(w.p, chat) == []


def _db_now(p: Any) -> datetime:
    return _one(p, "SELECT clock_timestamp() AS at_").at_


# ── wa-act-table ────────────────────────────────────────────────────────────


def test_the_suite_runs_as_a_role_with_no_bypass(granted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)


_TABLE = {
    "take": ({"pending"}, "open"),
    "hand_back": ({"open"}, None),
    "resolve": ({"pending", "open"}, "resolved"),
}


@pytest.mark.parametrize("act", sorted(_TABLE))
@pytest.mark.parametrize("state", ["pending", "open", "resolved", None])
def test_each_act_moves_only_from_its_from_states(world, meta, act, state):  # noqa: F811
    chat, phone, task = _thread(world, state)
    froms, to = _TABLE[act]
    before = _db_now(world.p)

    resp = _act(world, act, chat)

    if state not in froms:
        assert resp.status_code == 409, resp.text
        assert resp.json()["detail"]["code"] == "wrong_state"
        assert resp.json()["detail"]["state"] == state
        _wrote_nothing(world, chat, task, state=state)
        return
    assert resp.status_code == 200, resp.text
    row = _chat_row(world.p, chat)
    assert (row.conversation_state, row.state_version, row.task) == (to, 4, task), (
        "the act keeps handover_task_id and adds 1 to state_version")
    assert before - timedelta(seconds=5) <= row.conversation_state_at <= _db_now(world.p)
    body = resp.json()
    assert body == {"chat_id": chat, "state": to, "state_version": 4,
                    "state_at": body["state_at"], "handover_task_id": task}
    # wa-act-trail: one line by the member, one audit event in org A.
    [line] = _lines(world.p, task)
    assert line.created_by == _ACTOR and line.meta["whatsapp"] == {"chat_id": chat, "act": act}
    assert "automation" not in line.meta
    [audit] = _audits(world.p, chat)
    assert (audit.org, audit.actor, audit.action) == (
        world.org, f"user:{_ACTOR}", f"whatsapp.handover.{act}")
    assert audit.payload["task_id"] == task and audit.payload["state_version"] == 4
    shown = repr((resp.text, line.body, line.meta, audit.payload))
    for secret in (_TEXT, phone, "Meena"):
        assert secret not in shown, secret
    # wa-act-quiet
    assert meta["payloads"] == [] and meta["events"] == [] and meta["add_comment"] == 0


# ── wa-act-cas ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("version", [2, 4, 0])
def test_a_stale_version_writes_nothing(world, version):
    chat, _, task = _thread(world, "pending")
    resp = _act(world, "take", chat, version)
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"] == {
        "code": "stale_version", "state": "pending", "state_version": 3,
        "message": resp.json()["detail"]["message"]}
    _wrote_nothing(world, chat, task, state="pending")


def test_a_null_version_reads_as_zero(world):
    chat, _, _task = _thread(world, "pending")
    _exec(world.p, "UPDATE wa_chats SET state_version = NULL WHERE id = CAST(:c AS uuid)", c=chat)
    assert _act(world, "take", chat, 0).status_code == 200
    assert _chat_row(world.p, chat).state_version == 1


@pytest.mark.parametrize("body", [{}, {"state_version": "3"}, {"state_version": -1},
                                  {"state_version": 3, "organization_id": "x"}])
def test_a_bad_body_gets_422_and_writes_nothing(world, body):
    chat, _, task = _thread(world, "pending")
    assert _act(world, "take", chat, body=body).status_code == 422
    _wrote_nothing(world, chat, task, state="pending")


def test_a_second_click_gets_409_and_no_second_trail(world):
    chat, _, task = _thread(world, "pending")
    assert _act(world, "resolve", chat).status_code == 200
    again = _act(world, "resolve", chat)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "stale_version"
    assert len(_lines(world.p, task)) == 1 and len(_audits(world.p, chat)) == 1
    assert _chat_row(world.p, chat).state_version == 4


def test_two_acts_at_once_on_one_chat_one_wins(world, meta):  # noqa: F811
    """Two acts with one version, on two real connections. A third session
    holds the chat row until both acts wait on it, so they overlap."""
    chat, _, task = _thread(world, "pending")
    who = _user(_ACTOR, world.org)

    async def go() -> list[httpx.Response]:
        import acb_audit
        from gateway.routes.whatsapp import router

        holder = world.p.admin_engine.connect()
        tx = holder.begin()
        holder.execute(text("SELECT 1 FROM wa_chats WHERE id = CAST(:c AS uuid) FOR UPDATE"),
                       {"c": chat})
        try:
            app = _app(router, who)
            async with tenant_engine_scope(_url(world.p)), REAL_CLIENT(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://gateway.test") as client:
                calls = [asyncio.create_task(client.post(
                    f"/whatsapp/org/chats/{chat}/{path}", json={"state_version": 3}))
                    for path in ("take", "resolve")]
                deadline = time.monotonic() + 60  # a hang guard, not a budget
                while _lock_waiters(world.p) < 2:
                    assert time.monotonic() < deadline, "the two acts never overlapped"
                    assert not any(c.done() for c in calls), [c.result() for c in calls
                                                              if c.done()]
                    await asyncio.sleep(0.02)
                tx.commit()
                out = await asyncio.wait_for(asyncio.gather(*calls), timeout=60)
            await acb_audit.drain()
            return out
        finally:
            holder.close()

    out = asyncio.run(go())
    codes = sorted(r.status_code for r in out)
    assert codes == [200, 409], [r.text for r in out]
    [lost] = [r for r in out if r.status_code == 409]
    assert lost.json()["detail"]["code"] == "stale_version"
    assert _chat_row(world.p, chat).state_version == 4
    assert len(_lines(world.p, task)) == 1 and len(_audits(world.p, chat)) == 1


def _app(router: Any, who: UserContext) -> Any:
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI

    async def _caller() -> Any:
        bind_tenant(who.organization_id)
        return who

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = _caller
    return app


# ── wa-act-dark ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("flag", ["", "other"])
@pytest.mark.parametrize("act", sorted(_TABLE))
def test_with_the_flag_off_each_act_is_404(world, monkeypatch, act, flag):
    chat, _, task = _thread(world, "open")
    _flag(monkeypatch, world.p.org_b if flag == "other" else "")
    resp = _act(world, act, chat)
    assert resp.status_code == 404 and resp.json()["detail"] == "Thread not found"
    _wrote_nothing(world, chat, task, state="open")


# ── wa-act-visible ──────────────────────────────────────────────────────────


def test_the_router_needs_feature_whatsapp(world):
    chat, _, task = _thread(world, "pending")
    assert _act(world, "take", chat, perms=()).status_code == 403
    _wrote_nothing(world, chat, task, state="pending")


def test_a_member_who_cannot_open_the_task_gets_404(world):
    chat, _, task = _thread(world, "pending")
    resp = _act(world, "take", chat, who=_HIDDEN)
    assert resp.status_code == 404 and resp.json()["detail"] == "Thread not found"
    _wrote_nothing(world, chat, task, state="pending")


def test_the_assignee_of_the_task_may_act(world):
    chat, _, task = _thread(world, "pending")
    _exec(world.p, "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, "
          "assigned_by) VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :a, 'seed')",
          o=world.org, t=task, a=_ASSIGNEE)
    assert _act(world, "take", chat, who=_ASSIGNEE).status_code == 200
    [line] = _lines(world.p, task)
    assert line.created_by == _ASSIGNEE


def test_org_b_cannot_move_a_thread_of_org_a(world):
    chat, _, task = _thread(world, "pending")
    # Org B grants its member the whole org, and still cannot see org A.
    resp = _act(world, "take", chat, who=_STAFF_B, org=world.p.org_b,
                perms=("feature:whatsapp", "data:org:read"))
    assert resp.status_code == 404
    _wrote_nothing(world, chat, task, state="pending")


@pytest.mark.parametrize("case", ["no_task", "deleted", "bad_id", "unknown"])
def test_no_hand_over_gives_the_same_404(world, case):
    chat, _, task = _thread(world, "pending")
    target = chat
    if case == "no_task":
        _exec(world.p, "UPDATE wa_chats SET handover_task_id = NULL WHERE id = CAST(:c AS uuid)",
              c=chat)
    elif case == "deleted":
        _exec(world.p, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=task)
    elif case == "bad_id":
        target = "not-a-uuid"
    else:
        target = str(uuid.uuid4())
    resp = _act(world, "resolve", target)
    assert resp.status_code == 404 and resp.json()["detail"] == "Thread not found"
    row = _chat_row(world.p, chat)
    assert (row.conversation_state, row.state_version) == ("pending", 3)
    assert _audits(world.p, chat) == []


# ── wa-act-merged ───────────────────────────────────────────────────────────


def test_an_act_follows_the_merge_hop(world):
    chat, _ = world.chat()
    stub, target = world.task(), world.task()
    _merge(world.p, stub, target)
    _set_thread(world.p, chat, state="pending", task=stub,
                at=datetime.now(UTC) - timedelta(hours=1))

    resp = _act(world, "take", chat)

    assert resp.status_code == 200, resp.text
    assert resp.json()["handover_task_id"] == target
    row = _chat_row(world.p, chat)
    assert (row.conversation_state, row.task, row.state_version) == ("open", target, 4)
    assert len(_lines(world.p, target)) == 1 and _lines(world.p, stub) == []


def test_the_hop_reads_visibility_on_the_target(world):
    """The stub is in the tree of the actor. The target is in a project that
    only its creator opens, so the act gives 404."""
    chat, _ = world.chat()
    stub = world.task()
    other_root, lanes = g.seed_project(world.p, world.org, _HIDDEN)
    target = g.seed_task(world.p, world.org, _HIDDEN, project=other_root, lanes=lanes)
    _merge(world.p, stub, target)
    _set_thread(world.p, chat, state="pending", task=stub,
                at=datetime.now(UTC) - timedelta(hours=1))
    assert _act(world, "take", chat).status_code == 404
    _wrote_nothing(world, chat, stub, state="pending")


@pytest.mark.parametrize("loss", ["archived", "done", "cancelled", "stub_of_deleted"])
@pytest.mark.parametrize("act", sorted(_TABLE))
def test_a_lost_thread_reads_as_null(world, act, loss):
    if loss == "stub_of_deleted":
        chat, _ = world.chat()
        task, target = world.task(), world.task()
        _merge(world.p, task, target)
        _exec(world.p, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=target)
        _set_thread(world.p, chat, state="open", task=task,
                    at=datetime.now(UTC) - timedelta(hours=1))
    else:
        chat, _, task = _thread(world, "open",
                                category=loss if loss != "archived" else "todo",
                                archived=loss == "archived")
    resp = _act(world, act, chat)
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"]["code"] == "wrong_state"
    assert resp.json()["detail"]["state"] is None
    _wrote_nothing(world, chat, task, state="open")


# ── wa-act-quiet ────────────────────────────────────────────────────────────


def test_an_act_never_takes_the_capture_or_the_outbound_lock(world, meta):  # noqa: F811
    """Another session holds ``wa_cap`` and ``wa_out`` of the number, and the
    act still ends. An act that took either lock would wait here."""
    from gateway.routes.whatsapp import org_events

    chat, _, _task = _thread(world, "open")
    ledger = _one(world.p, "SELECT count(*) AS n, max(updated_at) AS u FROM wa_event")
    holder = world.p.admin_engine.connect()
    tx = holder.begin()
    try:
        for key in (org_events.capture_lock_key(world.account),
                    org_events.outbound_lock_key(world.account)):
            holder.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                           {"k": key})
        resp = _act(world, "resolve", chat)
    finally:
        tx.rollback()
        holder.close()
    assert resp.status_code == 200, resp.text
    assert _one(world.p, "SELECT count(*) AS n, max(updated_at) AS u FROM wa_event") == ledger
    assert meta["payloads"] == []
    assert _all(world.p, "SELECT 1 FROM wa_messages WHERE chat_id = CAST(:c AS uuid) "
                "AND direction = 'out'", c=chat) == []


def test_a_task_that_another_session_holds_gives_409_busy(world):
    """The act never waits for the task row (``NOWAIT``). A session that holds
    the task ``FOR UPDATE`` makes the act answer 409 ``busy`` at once."""
    chat, _, task = _thread(world, "pending")
    holder = world.p.admin_engine.connect()
    tx = holder.begin()
    try:
        holder.execute(text("SELECT 1 FROM pm_tasks WHERE id = CAST(:t AS uuid) FOR UPDATE"),
                       {"t": task})
        resp = _act(world, "take", chat)
    finally:
        tx.rollback()
        holder.close()
    assert resp.status_code == 409 and resp.json()["detail"]["code"] == "busy", resp.text
    _wrote_nothing(world, chat, task, state="pending")


def _held_act(world: W, task: str, chat: str, **kw: Any) -> httpx.Response:
    """One act while another real connection holds *task* ``FOR UPDATE``."""
    holder = world.p.admin_engine.connect()
    tx = holder.begin()
    try:
        holder.execute(text("SELECT 1 FROM pm_tasks WHERE id = CAST(:t AS uuid) FOR UPDATE"),
                       {"t": task})
        return _act(world, "take", chat, **kw)
    finally:
        tx.rollback()
        holder.close()


def _same_answer(a: httpx.Response, b: httpx.Response) -> None:
    keep = lambda r: {k: v for k, v in r.headers.items() if k not in ("date",)}  # noqa: E731
    assert (a.status_code, a.content, keep(a)) == (b.status_code, b.content, keep(b))


@pytest.mark.parametrize("shape", ["plain", "merged_target"])
def test_a_hidden_task_gives_the_same_404_held_or_free(world, shape):
    """wa-act-visible-first. A member who cannot open the task gets the same
    404 while another connection holds the task ``FOR UPDATE``, and while it is
    free. The check runs before the lock, so a held task never gives 409."""
    chat, _, task = _thread(world, "pending")
    locked = task
    if shape == "merged_target":
        other_root, lanes = g.seed_project(world.p, world.org, _HIDDEN)
        locked = g.seed_task(world.p, world.org, _HIDDEN, project=other_root, lanes=lanes)
        _merge(world.p, task, locked)
    free = _act(world, "take", chat, who=_HIDDEN)
    held = _held_act(world, locked, chat, who=_HIDDEN)
    assert free.status_code == 404 and free.json()["detail"] == "Thread not found"
    _same_answer(free, held)
    # A task that does not exist gives the very same answer.
    _exec(world.p, "UPDATE wa_chats SET handover_task_id = NULL WHERE id = CAST(:c AS uuid)",
          c=chat)
    _same_answer(free, _act(world, "take", chat, who=_HIDDEN))
    _exec(world.p, "UPDATE wa_chats SET handover_task_id = CAST(:t AS uuid) "
          "WHERE id = CAST(:c AS uuid)", t=task, c=chat)
    _wrote_nothing(world, chat, task, state="pending")


def test_a_task_the_member_can_open_and_another_holds_still_gives_409(world):
    chat, _, task = _thread(world, "pending")
    resp = _held_act(world, task, chat)
    assert resp.status_code == 409 and resp.json()["detail"]["code"] == "busy", resp.text


# ── The second guards of the acts ───────────────────────────────────────────
# The suite role cannot show them: RLS and the row lock make them true. The
# admin connection of the suite bypasses RLS and takes no lock, so it runs
# the SQL of the act as the one guard that is left.


def test_the_chat_read_names_the_bound_org_by_itself(world):
    from gateway.routes.whatsapp import org_handover

    chat, _, _task = _thread(world, "pending")
    with world.p.admin_engine.begin() as c:  # a superuser: RLS does not apply
        for org, rows in ((world.org, 1), (world.p.org_b, 0)):
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            got = c.execute(text(org_handover._ACT_CHAT_SQL), {"chat": chat}).fetchall()
            assert len(got) == rows


def test_the_update_guards_the_version_by_itself(world):
    from gateway.routes.whatsapp import org_handover

    chat, _, task = _thread(world, "pending")
    with world.p.admin_engine.begin() as c:
        for version, rows in ((2, 0), (3, 1)):
            got = c.execute(text(org_handover._ACT_SQL), {
                "to": "open", "t": task, "chat": chat, "v": version,
                "froms": ["pending"]}).fetchall()
            assert len(got) == rows


def test_a_task_delete_during_an_act_never_deadlocks(world, monkeypatch):
    """The act holds the chat row. A delete of the task then holds the task
    row and waits for the chat row (``ON DELETE SET NULL``). The act does not
    wait for the task row, so it answers 409 ``busy``, and the delete ends."""
    from gateway.routes.whatsapp import org_handover

    chat, _, task = _thread(world, "open")
    real = org_handover.task_view
    seen: dict = {"waited": False}

    async def gated(db: Any, task_id: Any, *, nowait: bool = False) -> Any:
        if nowait:
            deleting = asyncio.ensure_future(asyncio.to_thread(
                _exec, world.p, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=task))
            seen["delete"] = deleting
            deadline = time.monotonic() + 60  # a hang guard, not a budget
            while not _lock_waiters(world.p):
                assert time.monotonic() < deadline, "the delete never waited on the chat row"
                await asyncio.sleep(0.02)
            seen["waited"] = True
        return await real(db, task_id, nowait=nowait)

    monkeypatch.setattr(org_handover, "task_view", gated)

    async def go() -> httpx.Response:
        resp = await _call(world.p, _user(_ACTOR, world.org), "resolve", chat,
                           {"state_version": 3})
        await asyncio.wait_for(seen["delete"], timeout=60)
        return resp

    resp = asyncio.run(asyncio.wait_for(go(), timeout=120))

    assert seen["waited"]
    assert resp.status_code == 409 and resp.json()["detail"]["code"] == "busy", resp.text
    row = _chat_row(world.p, chat)
    assert (row.conversation_state, row.task, row.state_version) == ("open", None, 3)
    assert _audits(world.p, chat) == []


# ── wa-act-race ─────────────────────────────────────────────────────────────


def test_an_act_waits_for_a_running_consumer_pass(world, meta, monkeypatch):  # noqa: F811
    """The consumer holds the chat row and comments on the held thread. The
    take waits on the row, then reads the version that the comment left."""
    from gateway.routes.whatsapp import org_handover

    chat, _, task = _thread(world, "pending")
    row, _ = world.message(chat)
    real = org_handover._comment
    inside = asyncio.Event()
    seen = {"waited": False}

    async def gated(*a: Any, **k: Any) -> Any:
        inside.set()
        deadline = time.monotonic() + 60  # a hang guard, not a budget
        while not _lock_waiters(world.p):
            assert time.monotonic() < deadline, "the act never waited on the chat row"
            await asyncio.sleep(0.02)
        seen["waited"] = True
        return await real(*a, **k)

    monkeypatch.setattr(org_handover, "_comment", gated)

    async def act_after_lock() -> httpx.Response:
        await asyncio.wait_for(inside.wait(), timeout=60)
        return await _call(world.p, _user(_ACTOR, world.org), "take", chat,
                           {"state_version": 3})

    async def go() -> tuple[Any, httpx.Response]:
        async with tenant_engine_scope(_url(world.p)):
            return await asyncio.wait_for(asyncio.gather(
                org_handover.consume_org(world.org), act_after_lock()), timeout=120)

    _counts, resp = asyncio.run(go())

    assert seen["waited"] and resp.status_code == 200, resp.text
    assert _ledger(world.p, row) == ("done", None)
    assert len(_comments(world.p, task)) == 1 and meta["payloads"] == []
    state = _chat_row(world.p, chat)
    assert (state.conversation_state, state.state_version) == ("open", 4)


def test_a_late_message_after_a_resolve_opens_nothing(world, meta):  # noqa: F811
    """The contact writes before the resolve, and the sweep reads it after.
    The late rule reads ``conversation_state_at``, which the act wrote."""
    from gateway.routes.whatsapp import org_handover

    chat, _, task = _thread(world, "pending")
    early = datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=10)
    assert _act(world, "resolve", chat).status_code == 200
    row, _ = world.message(chat, sent_at=early)

    async def go() -> dict:
        async with tenant_engine_scope(_url(world.p)):
            return await asyncio.wait_for(org_handover.consume_org(world.org), timeout=120)

    asyncio.run(go())

    assert _ledger(world.p, row) == ("done", "late")
    assert _tasks(world.p, chat) == [] and meta["payloads"] == []
    assert len(_comments(world.p, task)) == 1
    assert _chat_row(world.p, chat).conversation_state == "resolved"


def test_a_newer_message_after_a_hand_back_opens_a_new_hand_over(world, meta):  # noqa: F811
    from gateway.routes.whatsapp import org_handover

    chat, _, task = _thread(world, "open")
    assert _act(world, "hand_back", chat).status_code == 200
    later = datetime.now(UTC).replace(microsecond=0) + timedelta(seconds=2)
    row, _ = world.message(chat, sent_at=later)

    async def go() -> dict:
        async with tenant_engine_scope(_url(world.p)):
            return await asyncio.wait_for(org_handover.consume_org(world.org), timeout=120)

    asyncio.run(go())

    assert _ledger(world.p, row) == ("done", None)
    [new] = _tasks(world.p, chat)
    assert new.id != task and len(meta["payloads"]) == 1
    state = _chat_row(world.p, chat)
    assert (state.conversation_state, state.task, state.state_version) == ("pending", new.id, 5)
