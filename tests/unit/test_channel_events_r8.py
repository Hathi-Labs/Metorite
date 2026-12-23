"""WS-WB WB-46a — rule 5a of the hand-over consumer starts a workflow, on a real database (R8).

Spec: ``project-docs/specs/whatsapp_bots.md`` §14.3 WB-46 ("The path of rule
5a", "The cap" and "WB-46a. The start"). Task 5116.

This suite runs the REAL consumer (``org_handover.consume_org``), the REAL
trigger door (``triggers.dispatch_event``) and the REAL ``start_run``. It runs
against the phase-4 catalog of ``test_h3_rls_promotion_rehearsal``, as its
NOSUPERUSER NOBYPASSRLS role. Meta is a fake at the one network point of a
send. No test here reaches Meta or another outside service.

R7 fences named here, one for each done-when of WB-46a:

* ``wb46-dark``: with ``WHATSAPP_CHANNEL_EVENTS_ORGS`` off, the consumer makes
  no ``dispatch_event`` call, and the message goes to rule 6 and on.
* ``wb46-start``: with both flags on, one message starts one run of each
  published ``channel.message`` workflow of org A. The row ends ``done``,
  ``to_flow``. A replay of the same ``wa_event`` starts no second run.
* ``wb46-payload``: the payload of the run holds the four ids and nothing
  else, and no text, name or phone.
* ``wb46-tenant``: the workflow of org B with the same trigger starts no run.
* ``wb46-unattended``: an org off ``WORKFLOW_UNATTENDED_ORGS`` never matches
  rule 5a.
* ``wb46-thread``: a thread in ``pending`` or ``open`` with a live task, or in
  ``resolved``, never starts a run. A lost thread starts a run.
* ``wb46-model``: a workflow with an agent node starts no run. With a
  hand-over setting the row ends ``flow_fallback`` with a task and no reply.
  With no setting it ends ``ignored``, ``no_setting``.
* ``wb46-taken``: a person takes the thread while the door runs, and no run
  starts. The message becomes a comment on that task, and no second task opens.
  A person who resolves it in that time gets a late comment. A lost thread
  still opens a new task. A deadlock gets one second try.
* ``wb46-lock``: the fallback locks the chat row before the ledger row.
* ``wb46-cap``: the 201st start of one number in 24 hours goes to rule 6.
* ``wb46-stale``: a row that stays ``running`` with ``flow_due`` for 10
  minutes ends ``failed``, ``flow_stale``.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_channel_events_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# The fixtures are used by name, so each import is load-bearing even though
# ruff reads it as unused. ``_env`` is autouse: it sets the app secret and
# empties ``WHATSAPP_BOTS_ORGS`` for each case.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_wa_handover_r8 import (  # noqa: F401
    _KEY,
    _TEXT,
    W,
    _all,
    _assert_non_priv,
    _chat_row,
    _env,
    _exec,
    _ledger,
    _one,
    _set_thread,
    _settle,
    _tasks,
    _url,
    granted,
    meta,
)

pytestmark = _DB_GATE

_OWNER = "owner@wb46-r8.test"
_SOURCE, _EVENT = "whatsapp", "channel.message"
_TRIGGER = {"source": _SOURCE, "event_type": _EVENT}


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


def _graph(middle: tuple[str, dict] | None = None) -> dict:
    """trigger -> (one node) -> output. A trivial run touches no other table."""
    from gateway.routes.workflows.engine.graph import compile_graph

    nodes = [_node("start", "trigger", {"kind": "manual"})]
    edges = []
    last = "start"
    if middle is not None:
        nodes.append(_node("step", middle[0], middle[1]))
        edges.append({"id": "start->step", "source": "start", "target": "step"})
        last = "step"
    nodes.append(_node("done", "output", {"value": "end"}))
    edges.append({"id": f"{last}->done", "source": last, "target": "done"})
    return compile_graph({"nodes": nodes, "edges": edges})


#: name -> (org tag, graph kind).
_WORKFLOWS = {
    "Flow 1 in A": ("A", "trivial"),
    "Flow 2 in A": ("A", "trivial"),
    "Agent flow in A": ("A", "agent"),
    "Flow in B": ("B", "trivial"),
}


@pytest.fixture(scope="module")
def flows(granted) -> dict[str, str]:  # noqa: F811
    """The ``channel.message`` workflows of two orgs. Each case enables the
    ones it needs (:func:`_only`)."""
    p = granted
    graphs = {"trivial": json.dumps(_graph()),
              "agent": json.dumps(_graph(("agent", {"agent": "ask_mira",
                                                    "message": "hello"})))}
    out: dict[str, str] = {}
    for name, (tag, kind) in _WORKFLOWS.items():
        org = p.org_a if tag == "A" else p.org_b
        wid = str(uuid.uuid4())
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text(
                "INSERT INTO workflows (id, name, description, owner_email, status, "
                "latest_version, organization_id) VALUES (CAST(:id AS uuid), :n, '', :o, "
                "'published', 1, CAST(:org AS uuid))"),
                {"id": wid, "n": name, "o": _OWNER, "org": org})
            c.execute(text(
                "INSERT INTO workflow_versions (workflow_id, version, serialized, "
                "published_by, organization_id) VALUES (CAST(:w AS uuid), 1, "
                "CAST(:s AS jsonb), 'seed', CAST(:org AS uuid))"),
                {"w": wid, "s": graphs[kind], "org": org})
            c.execute(text(
                "INSERT INTO workflow_triggers (workflow_id, kind, config, enabled, "
                "organization_id) VALUES (CAST(:w AS uuid), 'event', CAST(:c AS jsonb), "
                "false, CAST(:org AS uuid))"),
                {"w": wid, "c": json.dumps(_TRIGGER), "org": org})
        out[name] = wid
    return out


def _only(p: Any, flows: dict[str, str], *names: str) -> None:
    """Enable the triggers of *names*, and disable each other one."""
    _exec(p, "UPDATE workflow_triggers SET enabled = (workflow_id = ANY(CAST(:on AS uuid[]))) "
          "WHERE workflow_id = ANY(CAST(:all AS uuid[]))",
          on=[flows[n] for n in names], all=list(flows.values()))


def _runs(p: Any, flows: dict[str, str], name: str) -> list[Any]:
    return _all(p, "SELECT id::text AS id, trigger_payload, delivery_key, started_by, "
                "organization_id::text AS org FROM workflow_runs "
                "WHERE workflow_id = CAST(:w AS uuid) ORDER BY started_at",
                w=flows[name])


def _set_flags(monkeypatch: pytest.MonkeyPatch, *, bots: str, events: str,
               unattended: str) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_bots_orgs", bots, raising=False)
    monkeypatch.setattr(s, "whatsapp_channel_events_orgs", events, raising=False)
    monkeypatch.setattr(s, "workflow_unattended_orgs", unattended, raising=False)


@pytest.fixture()
def calls(monkeypatch: pytest.MonkeyPatch) -> list:
    """A record of each ``dispatch_event`` call. The REAL door still runs."""
    from gateway.routes.workflows import triggers

    seen: list = []
    real = triggers.dispatch_event

    async def _spy(source, event_type, payload, **kw):
        seen.append((source, event_type, dict(payload), dict(kw)))
        return await real(source, event_type, payload, **kw)

    monkeypatch.setattr(triggers, "dispatch_event", _spy)
    return seen


@pytest.fixture()
def world(granted, flows, monkeypatch, meta):  # noqa: F811
    """Org A with a number and a hand-over setting. Both orgs on each flag.
    No workflow is enabled until a case enables it."""
    p = granted
    _settle(p)
    _exec(p, "DELETE FROM workflow_runs WHERE workflow_id = ANY(CAST(:ids AS uuid[]))",
          ids=list(flows.values()))
    _only(p, flows)
    both = f"{p.org_a},{p.org_b}"
    _set_flags(monkeypatch, bots=both, events=both, unattended=both)
    a = W(p, p.org_a)
    a.setting()
    yield a
    _exec(p, "DELETE FROM org_settings WHERE key = :k", k=_KEY)
    _settle(p)


async def _drain_runs() -> None:
    tasks = [t for t in asyncio.all_tasks()
             if t.get_name().startswith(("workflow-run:", "workflow-resume:"))]
    if tasks:
        await asyncio.wait(tasks, timeout=30)


def _run(p: Any, org: str) -> dict:
    from gateway.routes.whatsapp import org_handover

    async def go() -> dict:
        async with tenant_engine_scope(_url(p)):
            try:
                return await asyncio.wait_for(org_handover.consume_org(org), timeout=120)
            finally:
                await _drain_runs()

    return asyncio.run(go())


# ── The role ────────────────────────────────────────────────────────────────


def test_the_suite_runs_as_a_role_with_no_bypass(granted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)


# ── wb46-dark ───────────────────────────────────────────────────────────────


def test_the_flag_off_makes_no_dispatch_call(world, flows, calls, meta, monkeypatch):  # noqa: F811
    p = world.p
    _only(p, flows, "Flow 1 in A")
    both = f"{p.org_a},{p.org_b}"
    _set_flags(monkeypatch, bots=both, events="", unattended=both)
    chat, _ = world.chat()
    row, _ = world.message(chat)

    _run(p, world.org)

    assert calls == []
    assert _runs(p, flows, "Flow 1 in A") == []
    # Rule 10, as before WB-46a: one task and one reply.
    assert _ledger(p, row) == ("done", None)
    assert len(_tasks(p, chat)) == 1 and len(meta["payloads"]) == 1


def test_the_catalog_serves_the_topic_only_to_an_org_on_the_flag(world, monkeypatch):
    from gateway.routes.workflows import catalog

    p = world.p
    _set_flags(monkeypatch, bots=p.org_a, events=p.org_a, unattended=p.org_a)
    assert catalog.CHANNEL_EVENT_TOPIC in catalog.event_topics(p.org_a)
    assert catalog.event_topics(p.org_b) is catalog.EVENT_TOPICS
    assert catalog.CHANNEL_EVENT_TOPIC not in catalog.EVENT_TOPICS


# ── wb46-start, wb46-payload and wb46-tenant ────────────────────────────────


def test_one_message_starts_one_run_of_each_workflow_and_a_replay_none(
    world, flows, calls, meta,  # noqa: F811
):
    p = world.p
    _only(p, flows, "Flow 1 in A", "Flow 2 in A", "Flow in B")
    chat, phone = world.chat()
    row, wamid = world.message(chat)
    msg_id = _one(p, "SELECT id::text AS id FROM wa_messages WHERE wa_message_id = :w",
                  w=wamid).id

    _run(p, world.org)

    assert _ledger(p, row) == ("done", "to_flow")
    [call] = calls
    assert call[:2] == (_SOURCE, _EVENT)
    assert call[2] == {"wa_event_id": row, "account_id": world.account, "chat_id": chat,
                       "message_id": msg_id}
    assert call[3] == {"delivery_key": f"wa_event:{row}"}
    for name in ("Flow 1 in A", "Flow 2 in A"):
        [run] = _runs(p, flows, name)
        assert run.org == p.org_a and run.delivery_key == f"wa_event:{row}"
        assert run.started_by == "event:whatsapp"
        # wb46-payload: the four ids, the source and the event type. No text.
        assert set(run.trigger_payload) == {"source", "event_type", "wa_event_id",
                                            "account_id", "chat_id", "message_id"}
        shown = json.dumps(run.trigger_payload)
        for secret in (_TEXT, "Meena", phone, wamid):
            assert secret not in shown, secret
    # wb46-tenant: org B's workflow with the same trigger starts nothing.
    assert _runs(p, flows, "Flow in B") == []
    # No hand-over: no task, no reply, and the thread stays NULL.
    assert _tasks(p, chat) == [] and meta["payloads"] == []
    assert _chat_row(p, chat).conversation_state is None

    # The replay of the same ledger row: no second run, and no fallback task.
    _exec(p, "UPDATE wa_event SET state = 'received', error_code = NULL "
          "WHERE id = CAST(:i AS uuid)", i=row)
    _run(p, world.org)
    assert _ledger(p, row) == ("done", "to_flow")
    assert len(calls) == 2
    for name in ("Flow 1 in A", "Flow 2 in A"):
        assert len(_runs(p, flows, name)) == 1, name
    assert _tasks(p, chat) == [] and meta["payloads"] == []


def test_org_b_starts_nothing_on_a_message_of_its_own_with_no_workflow(
    world, flows, calls,
):
    """Org B has a number but its one workflow is off. Org A's workflows are
    on. The message of org B starts no run of org A (RLS and the bound org)."""
    p = world.p
    _only(p, flows, "Flow 1 in A", "Flow 2 in A")
    b = W(p, p.org_b)
    chat, _ = b.chat()
    row, _ = b.message(chat)

    _run(p, p.org_b)

    assert calls == []
    assert _ledger(p, row) == ("ignored", "no_setting")
    for name in _WORKFLOWS:
        assert _runs(p, flows, name) == [], name


# ── wb46-unattended ─────────────────────────────────────────────────────────


def test_an_org_off_the_unattended_list_goes_to_rule_6(world, flows, calls, meta, monkeypatch):  # noqa: F811
    p = world.p
    _only(p, flows, "Flow 1 in A")
    both = f"{p.org_a},{p.org_b}"
    _set_flags(monkeypatch, bots=both, events=both, unattended=p.org_b)
    chat, _ = world.chat()
    row, _ = world.message(chat)

    _run(p, world.org)

    assert calls == [] and _runs(p, flows, "Flow 1 in A") == []
    assert _ledger(p, row) == ("done", None)
    assert len(_tasks(p, chat)) == 1 and len(meta["payloads"]) == 1


# ── wb46-thread ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("state", ["pending", "open", "resolved"])
def test_a_held_or_resolved_thread_never_starts_a_run(world, flows, calls, meta, state):  # noqa: F811
    from datetime import UTC, datetime, timedelta

    p = world.p
    _only(p, flows, "Flow 1 in A")
    chat, _ = world.chat()
    task = world.task()
    _set_thread(p, chat, state=state, task=task,
                at=datetime.now(UTC) - timedelta(hours=1))
    row, _ = world.message(chat)

    _run(p, world.org)

    assert calls == [] and _runs(p, flows, "Flow 1 in A") == []
    if state == "resolved":
        # Rule 6 and on: a new hand-over with one reply.
        assert _ledger(p, row) == ("done", None)
        assert len(meta["payloads"]) == 1
    else:
        # Rule 3: one comment on the live task, and no reply.
        assert _ledger(p, row) == ("done", None)
        assert meta["payloads"] == []


def test_a_lost_thread_starts_a_run(world, flows, calls, meta):  # noqa: F811
    from datetime import UTC, datetime, timedelta

    p = world.p
    _only(p, flows, "Flow 1 in A")
    chat, _ = world.chat()
    task = world.task(archived=True)
    _set_thread(p, chat, state="pending", task=task,
                at=datetime.now(UTC) - timedelta(hours=1))
    row, _ = world.message(chat)

    _run(p, world.org)

    assert len(calls) == 1
    assert len(_runs(p, flows, "Flow 1 in A")) == 1
    assert _ledger(p, row) == ("done", "to_flow")
    assert meta["payloads"] == []


# ── wb46-model ──────────────────────────────────────────────────────────────


def test_an_agent_node_starts_no_run_and_falls_back_to_a_person(world, flows, calls, meta):  # noqa: F811
    p = world.p
    _only(p, flows, "Agent flow in A")
    chat, _ = world.chat()
    row, _ = world.message(chat)

    _run(p, world.org)

    assert len(calls) == 1
    assert _runs(p, flows, "Agent flow in A") == []
    assert _ledger(p, row) == ("done", "flow_fallback")
    [task] = _tasks(p, chat)
    assert task.created_by == "system:whatsapp" and task.project_id == world.project
    state = _chat_row(p, chat)
    assert (state.conversation_state, state.task) == ("pending", task.id)
    assert meta["payloads"] == [], "the fallback sent a reply"
    assert meta["events"] == [] and meta["add_comment"] == 0


def test_an_agent_node_with_no_setting_ends_no_setting(world, flows, calls, meta):  # noqa: F811
    p = world.p
    _exec(p, "DELETE FROM org_settings WHERE key = :k", k=_KEY)
    _only(p, flows, "Agent flow in A")
    chat, _ = world.chat()
    row, _ = world.message(chat)

    _run(p, world.org)

    assert len(calls) == 1
    assert _runs(p, flows, "Agent flow in A") == []
    assert _ledger(p, row) == ("ignored", "no_setting")
    assert _tasks(p, chat) == [] and meta["payloads"] == []
    assert _chat_row(p, chat).conversation_state is None


# ── wb46-taken and wb46-lock ────────────────────────────────────────────────


@pytest.mark.parametrize("state", ["pending", "open"])
@pytest.mark.parametrize("capped", [False, True])
def test_a_thread_that_a_person_took_gets_no_second_task(
    world, flows, meta, monkeypatch, state, capped,  # noqa: F811
):
    from datetime import UTC, datetime

    from gateway.routes.whatsapp import org_handover
    from gateway.routes.workflows import triggers

    p = world.p
    _only(p, flows, "Flow 1 in A")
    chat, _ = world.chat()
    task = world.task()
    row, _ = world.message(chat)
    if capped:
        monkeypatch.setattr(org_handover, "COMMENT_CAP", 0)

    async def _door(*_a, **_kw):
        _set_thread(p, chat, state=state, task=task, at=datetime.now(UTC))
        return []

    monkeypatch.setattr(triggers, "dispatch_event", _door)
    _run(p, world.org)

    assert _ledger(p, row) == (("ignored", "comment_cap") if capped else ("done", None))
    assert _tasks(p, chat) == [], "a second task opened"
    held = _chat_row(p, chat)
    assert (held.conversation_state, held.task) == (state, task)
    comments = _all(p, "SELECT id FROM pm_activities WHERE task_id = CAST(:t AS uuid) "
                    "AND type = 'comment'", t=task)
    assert len(comments) == (0 if capped else 1)
    assert meta["payloads"] == []


@pytest.mark.parametrize("state", ["resolved", None])
def test_a_thread_that_a_person_ended_in_the_window_gets_a_late_comment(
    world, flows, meta, monkeypatch, state,  # noqa: F811
):
    from datetime import UTC, datetime, timedelta

    from gateway.routes.workflows import triggers

    p = world.p
    _only(p, flows, "Flow 1 in A")
    chat, _ = world.chat()
    task = world.task()
    row, _ = world.message(chat)

    async def _door(*_a, **_kw):
        _set_thread(p, chat, state=state, task=task,
                    at=datetime.now(UTC) + timedelta(minutes=1))
        return []

    monkeypatch.setattr(triggers, "dispatch_event", _door)
    _run(p, world.org)

    assert _ledger(p, row) == ("done", "late")
    assert _tasks(p, chat) == [], "a second task opened"
    after = _chat_row(p, chat)
    assert (after.conversation_state, after.task) == (state, task)
    assert meta["payloads"] == []
    assert _one(p, "SELECT count(*) AS n FROM pm_task_comments "
                "WHERE task_id = CAST(:t AS uuid)", t=task).n == 1


def test_a_lost_thread_opens_a_new_task_in_the_fallback(world, flows, meta):  # noqa: F811
    from datetime import UTC, datetime, timedelta

    p = world.p
    _only(p, flows, "Agent flow in A")
    chat, _ = world.chat()
    gone = world.task(archived=True)
    _set_thread(p, chat, state="pending", task=gone,
                at=datetime.now(UTC) - timedelta(hours=1))
    row, _ = world.message(chat)

    _run(p, world.org)

    assert _ledger(p, row) == ("done", "flow_fallback")
    [task] = _tasks(p, chat)
    assert task.id != gone and _chat_row(p, chat).task == task.id


@pytest.mark.parametrize("sqlstate,faults,left_after,state", [
    ("40P01", 1, 0, ("done", "flow_fallback")),
    ("40P01", 2, 0, ("running", "flow_due")),
    # An error that is not transient gets no second try.
    ("23505", 2, 1, ("running", "flow_due")),
])
def test_a_deadlock_of_the_fallback_gets_one_second_try(
    world, flows, meta, monkeypatch, sqlstate, faults, left_after, state,  # noqa: F811
):
    from gateway.routes.whatsapp import org_handover

    class _Fault(Exception):
        pass

    _Fault.sqlstate = sqlstate

    p = world.p
    _only(p, flows, "Agent flow in A")
    chat, _ = world.chat()
    row, _ = world.message(chat)
    left = [faults]
    real = org_handover._open_handover

    async def _open(*a, **kw):
        out = await real(*a, **kw)
        if left[0]:
            left[0] -= 1
            raise _Fault
        return out

    monkeypatch.setattr(org_handover, "_open_handover", _open)
    _run(p, world.org)

    assert left == [left_after] and _ledger(p, row) == state
    assert len(_tasks(p, chat)) == (1 if state[0] == "done" else 0)


def test_the_fallback_locks_the_chat_before_the_ledger_row(
    world, flows, meta, monkeypatch,  # noqa: F811
):
    from gateway.routes.whatsapp import org_events
    from sqlalchemy.exc import OperationalError

    p = world.p
    _only(p, flows, "Agent flow in A")
    chat, _ = world.chat()
    row, _ = world.message(chat)
    locked: list[bool] = []
    real = org_events.claim_flow_fallback

    async def _probe(db, event_pk):
        with p.admin_engine.connect() as c:
            try:
                c.execute(text("SELECT id FROM wa_chats WHERE id = CAST(:c AS uuid) "
                               "FOR UPDATE NOWAIT"), {"c": chat}).fetchone()
                locked.append(False)
            except OperationalError:
                locked.append(True)
        return await real(db, event_pk)

    monkeypatch.setattr(org_events, "claim_flow_fallback", _probe)
    _run(p, world.org)

    assert locked == [True]
    assert _ledger(p, row) == ("done", "flow_fallback")


# ── wb46-cap ────────────────────────────────────────────────────────────────


def _past_starts(world: Any, n: int) -> None:
    _exec(world.p, "INSERT INTO wa_event (organization_id, account_id, event_id, kind, "
          "state, error_code, received_at, updated_at) SELECT CAST(:o AS uuid), "
          "CAST(:a AS uuid), :pfx || g, 'message', 'done', 'to_flow', now(), now() "
          "FROM generate_series(1, :n) g",
          o=world.org, a=world.account, pfx=f"{world.pnid}:wb46cap{uuid.uuid4().hex}:", n=n)


def test_the_200th_start_runs_and_the_201st_goes_to_rule_6(world, flows, calls, meta):  # noqa: F811
    p = world.p
    _only(p, flows, "Flow 1 in A")
    _past_starts(world, 199)
    chat, _ = world.chat()
    row, _ = world.message(chat)

    _run(p, world.org)
    assert _ledger(p, row) == ("done", "to_flow")
    assert len(_runs(p, flows, "Flow 1 in A")) == 1

    other, _ = world.chat()
    late, _ = world.message(other)
    _run(p, world.org)

    assert len(calls) == 1, "the 201st start called the door"
    assert len(_runs(p, flows, "Flow 1 in A")) == 1
    assert _ledger(p, late) == ("done", None)
    assert len(_tasks(p, other)) == 1 and len(meta["payloads"]) == 1


# ── wb46-stale ──────────────────────────────────────────────────────────────


def test_a_flow_row_that_stays_due_ends_flow_stale(world, flows, calls, meta):  # noqa: F811
    p = world.p
    chat, _ = world.chat()
    fresh, _ = world.message(chat)
    old, _ = world.message(chat)
    _exec(p, "UPDATE wa_event SET state = 'running', error_code = 'flow_due', updated_at = "
          "now() - interval '11 minutes' WHERE id = CAST(:i AS uuid)", i=old)
    _exec(p, "UPDATE wa_event SET state = 'running', error_code = 'flow_due', updated_at = "
          "now() - interval '9 minutes' WHERE id = CAST(:i AS uuid)", i=fresh)

    counts = _run(p, world.org)

    assert counts["stale"] == 1
    assert _ledger(p, old) == ("failed", "flow_stale")
    assert _ledger(p, fresh) == ("running", "flow_due")
    assert calls == [] and _tasks(p, chat) == [] and meta["payloads"] == []
