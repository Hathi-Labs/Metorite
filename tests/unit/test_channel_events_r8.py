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

WB-46b-1 (task 6518), the engine of a conversation:

* ``wb46b-key``: one run of a key lives at a time. A second start raises
  ``ConversationBusy`` and writes no row, and the door writes no skipped run.
* ``wb46b-hold``: the pause and the status commit together, with no proposal.
* ``wb46b-resume``: only a message with the pause id resumes the run, once.
* ``wb46b-idle``: the scan ends an idle run and a lost run, also for an org
  on no list, and it leaves a healthy run alone.

WB-46b-2 (task 6519), the consumer of a conversation. The lines a to e of rule
5a:

* ``wb46b-c``: the second message of a chat resumes its run, and starts none,
  also when no workflow is published any more. A resume that raises never
  stops the others. When none wins, a person gets the message.
* ``wb46b-b``: a message waits while a run of its chat is busy, or while a row
  of the chat is claimed. After 10 minutes a person gets it.
* ``wb46b-a``: a message never goes before an older held one of its chat, and
  the held rows of one chat never stop another chat.
* ``wb46b-d``: a run at another gate gives the message to a person.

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

import itertools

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
    _comments,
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


def _talk() -> dict:
    """trigger -> set -> wait for a message -> wait for a message -> output."""
    from gateway.routes.workflows.engine.graph import compile_graph

    nodes = [_node("start", "trigger", {"kind": "manual"}),
             _node("keep", "set", {"assignments": {"step": "two"}}),
             _node("ask", "wait_for_message"), _node("ask2", "wait_for_message"),
             _node("done", "output", {"value": "{{vars.step}}"})]
    ids = [n["id"] for n in nodes]
    return compile_graph({"nodes": nodes, "edges": [
        {"id": f"{a}->{b}", "source": a, "target": b}
        for a, b in itertools.pairwise(ids)]})


def _gate_talk() -> dict:
    """trigger -> wait one day -> wait for a message -> output."""
    from gateway.routes.workflows.engine.graph import compile_graph

    ids = ["start", "day", "ask", "done"]
    return compile_graph({"nodes": [
        _node("start", "trigger", {"kind": "manual"}),
        _node("day", "wait", {"seconds": 86400}),
        _node("ask", "wait_for_message"), _node("done", "output", {"value": "end"})],
        "edges": [{"id": f"{a}->{b}", "source": a, "target": b}
                  for a, b in itertools.pairwise(ids)]})


#: name -> (org tag, graph kind).
_WORKFLOWS = {
    "Flow 1 in A": ("A", "trivial"),
    "Flow 2 in A": ("A", "trivial"),
    "Agent flow in A": ("A", "agent"),
    "Flow in B": ("B", "trivial"),
    "Talk in A": ("A", "talk"),
    "Talk 2 in A": ("A", "talk"),
    "Gate talk in A": ("A", "gate talk"),
    "Talk in B": ("B", "talk"),
}


@pytest.fixture(scope="module")
def flows(granted) -> dict[str, str]:  # noqa: F811
    """The ``channel.message`` workflows of two orgs. Each case enables the
    ones it needs (:func:`_only`)."""
    p = granted
    graphs = {"trivial": json.dumps(_graph()),
              "agent": json.dumps(_graph(("agent", {"agent": "ask_mira",
                                                    "message": "hello"}))),
              "talk": json.dumps(_talk()), "gate talk": json.dumps(_gate_talk())}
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
    assert len(_comments(p, task)) == 1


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


# ── WB-46b-1: the conversation run ──────────────────────────────────────────


def _payload(chat: str) -> dict[str, str]:
    return {"wa_event_id": str(uuid.uuid4()), "account_id": str(uuid.uuid4()),
            "chat_id": chat, "message_id": str(uuid.uuid4())}


def _go(p: Any, org: str, work: Any) -> Any:
    """Run *work()* as org *org*, and wait for each run that it starts."""
    from acb_common.db import bind_tenant, release_tenant

    async def go() -> Any:
        async with tenant_engine_scope(_url(p)):
            token = bind_tenant(org)
            try:
                return await asyncio.wait_for(work(), timeout=60)
            finally:
                await _drain_runs()
                release_tenant(token)

    return asyncio.run(go())


def _say(p: Any, org: str, chat: str, key: str | None = None) -> list:
    from gateway.routes.workflows import triggers

    return _go(p, org, lambda: triggers.dispatch_event(
        _SOURCE, _EVENT, _payload(chat), delivery_key=key or f"wa_event:{uuid.uuid4()}"))


def _state(p: Any, run_id: str) -> Any:
    return _one(p, "SELECT status, error, conversation_key AS ck, variables, node_results, "
                "output, finished_at FROM workflow_runs WHERE id = CAST(:i AS uuid)", i=run_id)


def _pauses(p: Any, run_id: str) -> list[Any]:
    return _all(p, "SELECT id::text AS id, node_id, reason, status, snapshot "
                "FROM workflow_run_pauses WHERE run_id = CAST(:i AS uuid) ORDER BY created_at",
                i=run_id)


def _resume(p: Any, org: str, run_id: str, pause_id: str | None, message: Any) -> dict:
    from gateway.routes.workflows import service

    return _go(p, org, lambda: service.resume_run(
        run_id, resumed_by="event:whatsapp", organization_id=org, pause_id=pause_id,
        message=message))


def _idle_scan(p: Any, org: str) -> int:
    from gateway.routes.workflows import conversation

    return _go(p, org, lambda: conversation.end_idle_runs(org))


def _expire(p: Any, pause_id: str) -> None:
    _exec(p, "UPDATE workflow_run_pauses SET snapshot = jsonb_set(snapshot, '{expires_at}', "
          "'1'::jsonb) WHERE id = CAST(:i AS uuid)", i=pause_id)


@pytest.fixture()
def talk(world, flows) -> tuple[Any, str, str]:
    """A run of the conversation of one chat of org A, at its first step."""
    p = world.p
    _only(p, flows, "Talk in A")
    chat = str(uuid.uuid4())
    [started] = _say(p, world.org, chat)
    return p, chat, started["run_id"]


def test_a_conversation_holds_at_the_step_in_one_write(talk, flows):
    p, chat, run_id = talk
    run = _state(p, run_id)
    assert (run.status, run.error, run.finished_at) == ("paused", None, None)
    assert run.ck == f"wa:{flows['Talk in A']}:{chat}"
    [pause] = _pauses(p, run_id)
    assert (pause.node_id, pause.reason, pause.status) == ("ask", "message", "pending")
    assert pause.snapshot["idle_timeout_minutes"] == 30
    assert pause.snapshot["expires_at"] > 0 and pause.snapshot["action_id"] is None
    assert _one(p, "SELECT count(*) AS n FROM pending_actions "
                "WHERE payload->>'run_id' = :r", r=run_id).n == 0


def test_one_run_of_a_chat_lives_at_a_time(talk, world, flows):
    p, chat, run_id = talk
    assert _say(p, world.org, chat) == []
    [only] = _runs(p, flows, "Talk in A")
    assert only.id == run_id  # and no skipped run is in the history
    # Another chat has its own run.
    [other] = _say(p, world.org, str(uuid.uuid4()))
    assert other["run_id"] != run_id


def test_a_replayed_delivery_is_a_duplicate_and_not_a_busy_chat(world, flows):
    p = world.p
    _only(p, flows, "Talk in A")
    chat, key = str(uuid.uuid4()), f"wa_event:{uuid.uuid4()}"
    [first] = _say(p, world.org, chat, key)
    [again] = _say(p, world.org, chat, key)
    assert again["run_id"] == first["run_id"] and again["duplicate"] == "true"


def test_the_message_resumes_the_run_to_its_next_step_and_its_end(talk, world, flows):
    p, chat, run_id = talk
    [pause] = _pauses(p, run_id)
    ids = _payload(chat)
    out = _resume(p, world.org, run_id, pause.id, {**ids, "text": _TEXT})
    assert out["ok"] is True, out
    run = _state(p, run_id)
    assert run.status == "paused" and run.node_results["ask"]["output"] == ids
    assert _TEXT not in json.dumps(run.node_results) + json.dumps(run.variables)
    first, second = _pauses(p, run_id)
    assert first.status == "resolved" and (second.node_id, second.status) == ("ask2", "pending")
    assert second.snapshot["variables"]["channel_message"] == ids
    # The same pause resumes nothing a second time.
    assert _resume(p, world.org, run_id, pause.id, ids)["ok"] is False

    assert _resume(p, world.org, run_id, second.id, _payload(chat))["ok"] is True
    run = _state(p, run_id)
    # wb46b-vars: the variable of the replayed `set` node is there at the end.
    assert run.status == "succeeded" and run.output == ["two"], run.error
    # The key is free: the next message starts a new run.
    [new] = _say(p, world.org, chat)
    assert new["run_id"] != run_id


def test_two_messages_at_once_resume_the_run_one_time(talk, world):
    from gateway.routes.workflows import service

    p, chat, run_id = talk
    [pause] = _pauses(p, run_id)

    async def both() -> list[dict]:
        return await asyncio.gather(*[service.resume_run(
            run_id, organization_id=world.org, pause_id=pause.id,
            message=_payload(chat)) for _ in range(2)])

    assert sorted(r["ok"] for r in _go(p, world.org, both)) == [False, True]


def test_no_other_door_resumes_a_message_pause(talk, world):
    p, chat, run_id = talk
    [pause] = _pauses(p, run_id)
    ids = _payload(chat)
    for pause_id, message in ((None, None), (pause.id, None), (None, ids),
                              (pause.id, {"chat_id": chat})):
        assert _resume(p, world.org, run_id, pause_id, message)["ok"] is False
    assert _resume(p, p.org_b, run_id, pause.id, ids)["ok"] is False  # RLS
    # A message never clears an approval.
    _exec(p, "UPDATE workflow_run_pauses SET reason = 'approval' WHERE id = CAST(:i AS uuid)",
          i=pause.id)
    assert _resume(p, world.org, run_id, pause.id, ids)["ok"] is False
    assert _state(p, run_id).status == "paused"


def test_the_scan_ends_an_idle_run_and_only_that_one(talk, world, monkeypatch):
    p, _chat, run_id = talk
    [fresh] = _say(p, world.org, str(uuid.uuid4()))
    [pause] = _pauses(p, run_id)
    assert _idle_scan(p, world.org) == 0
    _expire(p, pause.id)
    assert _idle_scan(p, p.org_b) == 0  # RLS: the scan of org B sees nothing
    # No list gates the end: a flag that goes off leaves no run behind.
    _set_flags(monkeypatch, bots="", events="", unattended="")
    assert _idle_scan(p, world.org) == 1
    run = _state(p, run_id)
    assert (run.status, run.error) == ("cancelled", "timed_out") and run.finished_at
    assert [x.status for x in _pauses(p, run_id)] == ["rejected"]
    assert _state(p, fresh["run_id"]).status == "paused"
    assert _resume(p, world.org, run_id, pause.id, _payload(str(uuid.uuid4())))["ok"] is False


@pytest.mark.parametrize("status", ["running", "paused"])
def test_the_scan_frees_the_key_of_a_lost_run(talk, world, status):
    """A crash left the run ``running``, or ``paused`` with no pending pause."""
    p, chat, run_id = talk
    _exec(p, "UPDATE workflow_runs SET status = :s, started_at = now() - interval '2 hours' "
          "WHERE id = CAST(:i AS uuid)", i=run_id, s=status)
    # The newest resume is the last start, so a run that just resumed is alive.
    _exec(p, "UPDATE workflow_run_pauses SET status = 'resolved', resolved_at = now() "
          "WHERE run_id = CAST(:i AS uuid)", i=run_id)
    assert _idle_scan(p, world.org) == 0
    assert _say(p, world.org, chat) == []
    _exec(p, "UPDATE workflow_run_pauses SET resolved_at = now() - interval '17 minutes' "
          "WHERE run_id = CAST(:i AS uuid)", i=run_id)
    assert _idle_scan(p, world.org) == 1
    assert _state(p, run_id).status == "failed"
    assert len(_say(p, world.org, chat)) == 1


_APPROVAL_FAILED = (
    "This run stopped at its last approval. No step after that approval ran. "
    "The steps before it ran already, so check their results before you run "
    "the workflow again."
)


@pytest.mark.parametrize("card,ends", [
    ("pending", None), ("approved", None), ("decision", None),
    ("rejected", "approval rejected"),
    ("failed", _APPROVAL_FAILED),
    ("approved long ago", _APPROVAL_FAILED),
    (None, "the approval could not be sent or applied"),
])
def test_the_scan_ends_a_run_whose_approval_nobody_can_give(talk, world, card, ends):
    """A refused card, or a card that was never made, must not hold the chat."""
    p, chat, run_id = talk
    action = str(uuid.uuid4())
    keys: dict[str, str | None] = {"action_id": action}
    if card is None:
        keys = {"action_id": None}
    elif card == "decision":
        keys = {"action_id": None, "decision_id": action}
    else:
        _exec(p, "INSERT INTO pending_actions (id, organization_id, actor, action, target, "
              "authority, disposition, status, reviewed_at) VALUES (CAST(:i AS uuid), CAST(:o AS uuid), 'workflow:x', "
              "'workflow.resume_run', :t, 'suggest', 'needs_approval', :s, "
              "now() - make_interval(secs => :ago))", i=action, o=world.org,
              t=f"workflow_run:{run_id}", s=str(card).split()[0],
              ago=3600 if "long ago" in str(card) else 0)
    _exec(p, "UPDATE workflow_run_pauses SET reason = 'approval', "
          "snapshot = snapshot || CAST(:k AS jsonb) WHERE run_id = CAST(:i AS uuid)",
          k=json.dumps(keys), i=run_id)
    assert _idle_scan(p, p.org_b) == 0
    assert _idle_scan(p, world.org) == int(bool(ends))
    run = _state(p, run_id)
    assert (run.status, run.error) == (("cancelled", ends) if ends
                                       else ("paused", None))
    assert len(_say(p, world.org, chat)) == int(bool(ends))


def test_a_late_write_never_wakes_a_run_that_the_scan_ended(talk, world):
    from types import SimpleNamespace

    from gateway.routes.workflows import conversation, service

    p, _chat, run_id = talk
    _exec(p, "UPDATE workflow_runs SET status = 'failed' WHERE id = CAST(:i AS uuid)", i=run_id)
    outcome = SimpleNamespace(state={}, node_results={}, outputs=[])

    async def late() -> Any:
        await service._finish_run(run_id, status="paused", error=None, variables={},
                                  node_results={}, outputs=[], organization_id=world.org,
                                  only_running=True)
        return await conversation.hold(
            organization_id=world.org, run_id=run_id, node_id="ask",
            conversation=conversation.Conversation("k"), snapshot={}, outcome=outcome)

    assert _go(p, world.org, late)[0] == "failed"
    assert _state(p, run_id).status == "failed" and len(_pauses(p, run_id)) == 1


def test_a_hold_that_cannot_write_its_pause_fails_the_run(world, flows, monkeypatch):
    from gateway.routes.workflows import conversation

    p = world.p
    _only(p, flows, "Talk in A")
    monkeypatch.setattr(conversation, "_HOLD_PAUSE_SQL",
                        conversation._HOLD_PAUSE_SQL.replace("'message'", "'no_such_reason'"))
    chat = str(uuid.uuid4())
    [started] = _say(p, world.org, chat)
    run = _state(p, started["run_id"])
    assert (run.status, run.error) == ("failed", conversation.HOLD_FAILED_ERROR)
    assert _pauses(p, started["run_id"]) == []


def test_the_idle_time_of_the_trigger_reaches_the_pause(world, flows):
    p = world.p
    _only(p, flows, "Talk in B")
    _exec(p, "UPDATE workflow_triggers SET config = config || "
          "'{\"idle_timeout_minutes\": 5}'::jsonb WHERE workflow_id = CAST(:w AS uuid)",
          w=flows["Talk in B"])
    [started] = _say(p, p.org_b, str(uuid.uuid4()))
    [pause] = _pauses(p, started["run_id"])
    assert pause.snapshot["idle_timeout_minutes"] == 5
    # The second wait of the run has the idle time of the first.
    assert _resume(p, p.org_b, started["run_id"], pause.id, _payload(str(uuid.uuid4())))["ok"]
    assert [x.snapshot["idle_timeout_minutes"] for x in _pauses(p, started["run_id"])] == [5, 5]


def test_the_scan_of_each_org_reads_no_list_and_keeps_a_healthy_run(talk, world, monkeypatch):
    """The door that the loop calls. A run that waited for hours is healthy.

    Mutations: gate the scan by an org list, or end a run with a pending pause
    as a lost run."""
    from gateway.routes.workflows import scheduler

    p, _chat, run_id = talk
    [healthy] = _say(p, world.org, str(uuid.uuid4()))
    _exec(p, "UPDATE workflow_runs SET started_at = now() - interval '5 hours' "
          "WHERE id = ANY(CAST(:i AS uuid[]))", i=[run_id, healthy["run_id"]])
    _expire(p, _pauses(p, run_id)[0].id)
    _set_flags(monkeypatch, bots="", events="", unattended="")

    async def _orgs() -> list[str]:
        return [p.org_b, world.org]

    monkeypatch.setattr(scheduler, "_organization_ids", _orgs)

    async def _scan() -> int:
        async with tenant_engine_scope(_url(p)):
            return await scheduler.scan_idle_conversations()

    assert asyncio.run(_scan()) == 1
    assert _state(p, run_id).error == "timed_out"
    assert _state(p, healthy["run_id"]).status == "paused"


def test_the_scheduler_loop_calls_the_scan_in_its_own_try():
    import ast
    import inspect

    from gateway.routes.workflows import scheduler

    tree = ast.parse(inspect.getsource(scheduler._scheduler_loop))
    calls = [[c.func.id for c in ast.walk(t.body[0]) if isinstance(c, ast.Call)
              and isinstance(c.func, ast.Name)]
             for t in ast.walk(tree) if isinstance(t, ast.Try)]
    assert ["scan_idle_conversations"] in calls


@pytest.mark.parametrize("crash", [False, True])
def test_each_end_of_a_keyed_run_is_a_guarded_write(world, flows, monkeypatch, crash):
    """The write names ``status = 'running'``, so it never wakes an ended run."""
    from gateway.routes.workflows import service

    p = world.p
    _only(p, flows, "Talk in A")
    seen: list[bool] = []
    real = service._finish_run

    async def _spy(*a, **kw):
        seen.append(kw.get("only_running", False))
        return await real(*a, **kw)

    async def _boom(*a, **kw):
        raise RuntimeError("engine")

    monkeypatch.setattr(service, "_finish_run", _spy)
    if crash:
        monkeypatch.setattr(service, "execute_workflow", _boom)
    [started] = _say(p, world.org, str(uuid.uuid4()))
    if not crash:
        for _ in range(2):  # the second message ends the run
            pause = _pauses(p, started["run_id"])[-1]
            _resume(p, world.org, started["run_id"], pause.id, _payload(str(uuid.uuid4())))
    assert _state(p, started["run_id"]).status == ("failed" if crash else "succeeded")
    assert seen and all(seen)


def test_a_gate_before_the_step_keeps_the_idle_time(world, flows):
    """Mutation: the snapshot of another gate drops the idle time."""
    p = world.p
    _only(p, flows, "Gate talk in A")
    _exec(p, "UPDATE workflow_triggers SET config = config || "
          "'{\"idle_timeout_minutes\": 7}'::jsonb WHERE workflow_id = CAST(:w AS uuid)",
          w=flows["Gate talk in A"])
    [started] = _say(p, world.org, str(uuid.uuid4()))
    [pause] = _pauses(p, started["run_id"])
    assert pause.reason == "wait"
    assert _resume(p, world.org, started["run_id"], pause.id, None)["ok"]
    [_, asked_pause] = _pauses(p, started["run_id"])
    assert asked_pause.reason == "message"
    assert asked_pause.snapshot["idle_timeout_minutes"] == 7


def test_only_the_whatsapp_source_makes_a_key(world, flows):
    """An event of another source can carry the same four ids."""
    from gateway.routes.workflows import triggers

    p = world.p
    _only(p, flows, "Talk in A")
    _exec(p, "UPDATE workflow_triggers SET config = config || "
          "'{\"source\": \"crm\"}'::jsonb WHERE workflow_id = CAST(:w AS uuid)",
          w=flows["Talk in A"])
    try:
        [started] = _go(p, world.org, lambda: triggers.dispatch_event(
            "crm", _EVENT, _payload(str(uuid.uuid4())), delivery_key=f"crm:{uuid.uuid4()}"))
    finally:
        _exec(p, "UPDATE workflow_triggers SET config = CAST(:c AS jsonb) "
              "WHERE workflow_id = CAST(:w AS uuid)", c=json.dumps(_TRIGGER),
              w=flows["Talk in A"])
    assert _state(p, started["run_id"]).ck is None


# ── WB-46b-2: the consumer of a conversation ────────────────────────────────


def _error(p: Any, row: str) -> tuple[str, str | None, int]:
    r = _one(p, "SELECT state, error_code, tries FROM wa_event WHERE id = CAST(:i AS uuid)",
             i=row)
    return r.state, r.error_code, r.tries


def _force(p: Any, run_id: str, status: str) -> None:
    _exec(p, "UPDATE workflow_runs SET status = :s WHERE id = CAST(:i AS uuid)",
          s=status, i=run_id)


def _older(p: Any, row: str, seconds: int) -> None:
    _exec(p, "UPDATE wa_event SET received_at = received_at - make_interval(secs => :n) "
          "WHERE id = CAST(:i AS uuid)", n=seconds, i=row)


@pytest.fixture()
def asked(world, flows, calls, meta) -> tuple[Any, str, str]:  # noqa: F811
    """A chat of org A whose first message started a run that now waits."""
    p = world.p
    _only(p, flows, "Talk in A")
    chat, _ = world.chat()
    row, _ = world.message(chat)
    _run(p, world.org)
    assert _ledger(p, row) == ("done", "to_flow")
    [run] = _runs(p, flows, "Talk in A")
    assert _state(p, run.id).status == "paused"
    return p, chat, run.id


def test_the_second_message_continues_the_run_and_a_second_chat_gets_its_own(
    asked, world, flows, calls, meta,  # noqa: F811
):
    p, chat, run_id = asked
    # Line c needs no published workflow: the run that waits still gets it.
    _only(p, flows)
    row, wamid = world.message(chat)
    _run(p, world.org)

    assert _ledger(p, row) == ("done", "to_flow")
    assert [r.id for r in _runs(p, flows, "Talk in A")] == [run_id]
    msg = _one(p, "SELECT id::text AS id FROM wa_messages WHERE wa_message_id = :w", w=wamid)
    got = _state(p, run_id).node_results["ask"]["output"]
    assert got == {"wa_event_id": row, "account_id": world.account, "chat_id": chat,
                   "message_id": msg.id}
    assert len(calls) == 1, "the second message started a run"
    # No message goes to the contact, and no task opens.
    assert meta["payloads"] == [] and _tasks(p, chat) == []

    _only(p, flows, "Talk in A")
    other, _ = world.chat()
    world.message(other)
    _run(p, world.org)
    assert len(_runs(p, flows, "Talk in A")) == 2


def test_three_messages_reach_the_run_in_their_order(world, flows, calls, meta):  # noqa: F811
    p = world.p
    _only(p, flows, "Talk in A")
    chat, _ = world.chat()
    rows = [world.message(chat)[0] for _ in range(3)]
    for i, row in enumerate(rows):
        _older(p, row, 30 - 10 * i)
    for _ in range(6):
        _run(p, world.org)
    assert [_ledger(p, r) for r in rows] == [("done", "to_flow")] * 3
    [run] = _runs(p, flows, "Talk in A")
    done = _state(p, run.id)
    assert done.status == "succeeded"
    assert [done.node_results[n]["output"]["wa_event_id"] for n in ("ask", "ask2")] == rows[1:]


def test_a_message_waits_while_the_run_is_busy_and_goes_on_after_it(asked, world, flows):
    p, chat, run_id = asked
    _force(p, run_id, "running")
    first, _ = world.message(chat)
    second, _ = world.message(chat)
    _older(p, first, 20)
    _older(p, second, 10)
    _run(p, world.org)
    for row in (first, second):
        assert _error(p, row) == ("received", "flow_busy", 0)
    _force(p, run_id, "paused")
    # Line a: the older one goes first, also when the younger one is read first.
    _exec(p, "UPDATE wa_event SET updated_at = now() + interval '1 hour' "
          "WHERE id = CAST(:i AS uuid)", i=first)
    _run(p, world.org)
    assert _error(p, first)[:2] == ("done", "to_flow")
    assert _error(p, second)[:2] == ("received", "flow_busy")
    _run(p, world.org)
    assert _error(p, second)[:2] == ("done", "to_flow")
    assert _state(p, run_id).status == "succeeded"
    assert _tasks(p, chat) == []


def test_a_paused_run_with_no_pause_row_is_busy(asked, world):
    p, chat, run_id = asked
    _exec(p, "DELETE FROM workflow_run_pauses WHERE run_id = CAST(:i AS uuid)", i=run_id)
    row, _ = world.message(chat)
    _run(p, world.org)
    assert _error(p, row)[:2] == ("received", "flow_busy")


def test_a_claimed_row_of_the_chat_holds_the_next_one(world, flows, calls, meta):  # noqa: F811
    p = world.p
    _only(p, flows, "Talk in A")
    chat, _ = world.chat()
    claimed, _ = world.message(chat)
    _exec(p, "UPDATE wa_event SET state = 'running', error_code = 'flow_due', "
          "updated_at = now() WHERE id = CAST(:i AS uuid)", i=claimed)
    row, _ = world.message(chat)
    other, _ = world.chat()
    free, _ = world.message(other)
    _run(p, world.org)
    assert _error(p, row)[:2] == ("received", "flow_busy")
    assert _ledger(p, free) == ("done", "to_flow"), "another chat waited"


def test_a_run_that_another_gateway_resumes_between_the_two_reads_is_not_missed(
    asked, world, flows, meta, monkeypatch,  # noqa: F811
):
    """Gateway A claimed the message before this one. It resumes the run and
    ends its row between the two reads of gateway B. B must not take the pause
    that A settled, and no person gets the message.

    Mutation: read the runs first and the rows second."""
    from gateway.routes.whatsapp import org_events
    from gateway.routes.workflows import conversation

    p, chat, run_id = asked
    [pause] = _pauses(p, run_id)
    first, _ = world.message(chat)
    _exec(p, "UPDATE wa_event SET state = 'running', error_code = 'flow_due', "
          "updated_at = now() WHERE id = CAST(:i AS uuid)", i=first)
    row, _ = world.message(chat)
    reads: list[str] = []

    def _between(mod: Any, name: str) -> None:
        real = getattr(mod, name)

        async def _read(*a, **kw):
            reads.append(name)
            if len(reads) == 2:  # gateway A commits now
                _exec(p, "UPDATE workflow_run_pauses SET status = 'resolved', "
                      "resolved_at = now() WHERE id = CAST(:i AS uuid)", i=pause.id)
                _force(p, run_id, "running")
                _exec(p, "UPDATE wa_event SET state = 'done', error_code = 'to_flow' "
                      "WHERE id = CAST(:i AS uuid)", i=first)
            return await real(*a, **kw)

        monkeypatch.setattr(mod, name, _read)

    _between(org_events, "chat_ahead")
    _between(conversation, "live_runs")
    _run(p, world.org)
    assert len(reads) == 2
    assert _error(p, row) == ("received", "flow_busy", 0)
    assert _tasks(p, chat) == []


def test_two_old_messages_never_swap(asked, world, flows, meta):  # noqa: F811
    """Both are past the 10 minutes, and the younger one is read first."""
    p, chat, run_id = asked
    _force(p, run_id, "running")
    first, _ = world.message(chat)
    second, _ = world.message(chat)
    _run(p, world.org)
    _older(p, first, 700)
    _older(p, second, 650)
    _exec(p, "UPDATE wa_event SET updated_at = now() + interval '1 hour' "
          "WHERE id = CAST(:i AS uuid)", i=first)
    _run(p, world.org)
    assert _ledger(p, first) == ("done", None)
    assert _error(p, second)[:2] == ("received", "flow_busy")
    _run(p, world.org)
    assert _ledger(p, second) == ("done", None)
    assert len(_tasks(p, chat)) == 1


def test_a_message_waits_behind_an_older_one_that_failed_once(
    asked, world, monkeypatch,
):
    from gateway.routes.whatsapp import org_handover

    p, chat, run_id = asked
    first, _ = world.message(chat)
    second, _ = world.message(chat)
    _older(p, first, 20)
    real, left = org_handover._apply_rules, [1]

    async def _once(db, org, row):
        if left[0] and str(row.id) == first:
            left[0] = 0
            raise RuntimeError("a deadlock")
        return await real(db, org, row)

    monkeypatch.setattr(org_handover, "_apply_rules", _once)
    _run(p, world.org)
    assert _error(p, first) == ("received", None, 1)
    assert _error(p, second)[:2] == ("received", "flow_busy")
    _run(p, world.org)
    assert _state(p, run_id).node_results["ask"]["output"]["wa_event_id"] == first


def test_a_row_held_for_ten_minutes_goes_to_a_person(asked, world, flows, meta):  # noqa: F811
    p, chat, run_id = asked
    _force(p, run_id, "running")
    row, _ = world.message(chat)
    _run(p, world.org)
    assert _error(p, row)[:2] == ("received", "flow_busy") and _tasks(p, chat) == []
    _older(p, row, 601)
    _run(p, world.org)
    assert _ledger(p, row) == ("done", None)
    assert len(_tasks(p, chat)) == 1
    assert [r.id for r in _runs(p, flows, "Talk in A")] == [run_id]


@pytest.mark.parametrize("live", [True, False])
def test_an_old_message_never_overtakes_a_claimed_one(asked, world, flows, meta, live):  # noqa: F811
    """Another gateway claimed the message before this one. After 10 minutes a
    person gets this one, and no run gets it before the claimed one.

    Mutation: let the row go on to the lines c and e."""
    p, chat, run_id = asked
    if not live:
        chat, _ = world.chat()  # no run of this chat yet
        _only(p, flows, "Talk in A")
    before = len(_runs(p, flows, "Talk in A"))
    first, _ = world.message(chat)
    row, _ = world.message(chat)
    _older(p, first, 700)
    _older(p, row, 650)
    _exec(p, "UPDATE wa_event SET state = 'running', error_code = 'flow_due', "
          "updated_at = now() WHERE id = CAST(:i AS uuid)", i=first)
    _run(p, world.org)
    assert _ledger(p, row) == ("done", None)
    assert len(_tasks(p, chat)) == 1
    assert len(_runs(p, flows, "Talk in A")) == before
    assert _state(p, run_id).status == "paused"


def test_an_old_message_goes_to_a_person_while_one_of_two_runs_is_busy(
    world, flows, meta,  # noqa: F811
):
    p = world.p
    chat, ids = _two_runs(world, flows)
    _force(p, ids[0], "running")
    row, _ = world.message(chat)
    _older(p, row, 650)
    _run(p, world.org)
    assert _ledger(p, row) == ("done", None)
    assert len(_tasks(p, chat)) == 1
    assert _state(p, ids[1]).status == "paused"


def test_25_held_rows_of_one_chat_never_stop_another_chat(asked, world, flows):
    p, chat, run_id = asked
    _force(p, run_id, "running")
    held = [world.message(chat)[0] for _ in range(25)]
    _run(p, world.org)
    _run(p, world.org)
    assert {_error(p, r)[:2] for r in held} == {("received", "flow_busy")}
    other, _ = world.chat()
    row, _ = world.message(other)
    _run(p, world.org)
    assert _ledger(p, row) == ("done", "to_flow")


def test_a_run_at_another_gate_gives_the_message_to_a_person(asked, world, flows, calls):
    p, chat, run_id = asked
    _exec(p, "UPDATE workflow_run_pauses SET reason = 'approval' "
          "WHERE run_id = CAST(:i AS uuid)", i=run_id)
    row, _ = world.message(chat)
    _run(p, world.org)
    assert _ledger(p, row) == ("done", None) and len(_tasks(p, chat)) == 1
    assert _state(p, run_id).status == "paused" and len(calls) == 1


def test_past_the_cap_a_message_resumes_nothing(asked, world, monkeypatch):
    from gateway.routes.whatsapp import org_handover

    p, chat, run_id = asked
    monkeypatch.setattr(org_handover, "FLOW_CAP", 1)
    row, _ = world.message(chat)
    _run(p, world.org)
    assert _ledger(p, row) == ("done", None) and len(_tasks(p, chat)) == 1
    assert _state(p, run_id).status == "paused"


def _two_runs(world: Any, flows: dict[str, str]) -> tuple[str, list[str]]:
    """One chat with a waiting run of each of two conversation workflows."""
    p = world.p
    _only(p, flows, "Talk in A", "Talk 2 in A")
    chat, _ = world.chat()
    world.message(chat)
    _run(p, world.org)
    ids = [_runs(p, flows, n)[0].id for n in ("Talk in A", "Talk 2 in A")]
    assert [_state(p, i).status for i in ids] == ["paused", "paused"]
    return chat, ids


@pytest.mark.parametrize("faults", [1, 2])
def test_one_resume_that_raises_never_stops_the_other(
    world, flows, calls, meta, monkeypatch, faults,  # noqa: F811
):
    from gateway.routes.workflows import service

    p = world.p
    chat, ids = _two_runs(world, flows)
    real, left = service.resume_run, [faults]

    async def _raise(*a, **kw):
        if left[0]:
            left[0] -= 1
            raise RuntimeError("no")
        return await real(*a, **kw)

    monkeypatch.setattr(service, "resume_run", _raise)
    row, _ = world.message(chat)
    _run(p, world.org)
    moved = sum("output" in _state(p, i).node_results["ask"] for i in ids)
    if faults == 1:
        assert moved == 1 and _ledger(p, row) == ("done", "to_flow")
        assert _tasks(p, chat) == []
    else:  # none won, so a person gets it
        assert moved == 0 and _ledger(p, row) == ("done", "flow_fallback")
        assert len(_tasks(p, chat)) == 1
    assert meta["payloads"] == []


def test_a_message_after_the_idle_end_starts_a_new_run(asked, world, flows):
    p, chat, run_id = asked
    [pause] = _pauses(p, run_id)
    _expire(p, pause.id)
    assert _idle_scan(p, world.org) == 1
    row, _ = world.message(chat)
    _run(p, world.org)
    assert _ledger(p, row) == ("done", "to_flow")
    assert len(_runs(p, flows, "Talk in A")) == 2


def test_the_flag_that_goes_off_gives_a_held_row_to_a_person(asked, world, monkeypatch):
    p, chat, run_id = asked
    _force(p, run_id, "running")
    row, _ = world.message(chat)
    _run(p, world.org)
    assert _error(p, row)[:2] == ("received", "flow_busy")
    both = f"{p.org_a},{p.org_b}"
    _set_flags(monkeypatch, bots=both, events="", unattended=both)
    _run(p, world.org)
    assert _ledger(p, row) == ("done", None) and len(_tasks(p, chat)) == 1
