"""WS-51 S4: the server saves the member's turn when the run starts (R8).

``chat_run_continuity.md`` §4 S4. Before S4 only the browser saved the
member's turn (``lib/sessions.ts``). A tab that closed before that save
dropped the turn, and the run went on without it. Now ``/agent/run/stream``
saves the turn under the browser's own id, before the run starts, through
the one upsert seam (``_upsert_messages``). The browser's save then updates
that row and adds no second one.

This suite drives the REAL ``run_agent_stream_endpoint`` and the REAL chat
handlers against the H3 rehearsal's phase-4 catalog, as its NOSUPERUSER
NOBYPASSRLS role. It reuses the fixtures of ``test_chat_write_under_rls.py``.
Only the world outside the database is faked: the executor, the Redis relay,
the steer router and memory. Each test reads the turn back from Postgres.

Mutations this suite catches (R7):

* the save at run start removed: the tab-closed case finds no row;
* a server-minted id in place of the browser's id: the browser save adds a
  second row;
* the author taken from the payload, or no author at all: the author case
  goes red, and a member can overwrite another member's turn;
* the ``can_send`` check removed from ``prompt_to_save``: the unit case goes
  red;
* the history filter removed: the model reads the current turn twice;
* the prompt save split from the mint again, with its own time budget: a
  stalled database holds the first byte for two budgets, not one;
* the steered save awaited before the 202: a stalled database holds the
  answer to a steer;
* the seam's kind check removed: a browser id that names an AGENT row
  rewrites that reply as the member's turn;
* the run cap's refusal moved below the save point (WS-51 D-3): the cap
  case finds the refused turn in Postgres;
* the save moved in front of the supersede: no failure, because the keep
  list protects the new turn. That order is a choice, not a fence.

Run::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5434/acb_tenant \\
        uv run pytest tests/unit/test_chat_prompt_saved_at_start.py -v -rs
"""
from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

# Fixtures resolved by name (F401/F811 are expected; the imports are load-bearing).
from tests.unit.test_chat_write_under_rls import (  # noqa: F401
    _ALICE,
    _BOB,
    _CAROL,
    _DB_GATE,
    _new_session,
    _user,
    app_engine,
    graph_as_app,
    members,
    promoted,
)

_T0 = 1_790_000_000_000


def _sid() -> str:
    return f"s4-{uuid.uuid4().hex[:12]}"


# ── The world outside the database ──────────────────────────────────────────

class _World:
    """What the faked executor saw, and how the steer router answers."""

    def __init__(self) -> None:
        self.route = "ENGAGE"
        self.payloads: list[dict[str, Any]] = []
        #: The org that each edit gave ``settle_active_run`` (task 4831).
        self.settled_orgs: list[str | None] = []


@pytest.fixture
def world(monkeypatch):
    """Fake everything the route reaches that is not Postgres.

    The relay yields RUN_STARTED and then ends, and it never calls the fold.
    So a row that exists after the first event was written at run start.
    """
    import acb_memory
    import orchestrator.executor as executor
    import orchestrator.stream_relay as relay
    from fastapi import status
    from fastapi.responses import JSONResponse
    from gateway import chat_supersede
    from gateway.routes import agent
    from orchestrator.steer import Route, TurnDecision

    w = _World()

    async def _noop(*_a, **_k):
        return None

    async def _route(thread_id, actor, text_, *, organization_id):
        return TurnDecision(getattr(Route, w.route), "test")

    async def _apply(decision, req, agent_name, actor, room, *, organization_id):
        if decision.route is Route.ENGAGE:
            return None
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content={"steered": True, "threadId": req.thread_id},
        )

    async def _no_redis():
        raise RuntimeError("no Redis in this suite")

    async def _no_memory(**_k):
        return ""

    async def _gen():
        yield "unused"

    def _run_agent_stream(agent_name, payload, **_k):
        w.payloads.append(payload)
        return _gen()

    async def _run_detached(thread_id, gen, **_k):
        yield {"type": "RUN_STARTED", "threadId": thread_id}
        yield {"type": "RUN_FINISHED", "threadId": thread_id}

    async def _no_run(thread_id, actor, *, organization_id):
        # Task 4831: the edit names the session's org, so `cancel_run` can
        # refuse a run of another org. A keyword-only argument, not `**kw`:
        # a call that leaves it out fails here.
        w.settled_orgs.append(organization_id)
        return False

    monkeypatch.setattr(agent, "assert_can_run_agent_in_session", _noop)
    monkeypatch.setattr(agent, "_prepare_if_new_thread", _noop)
    monkeypatch.setattr(agent, "_refuse_if_another_run_is_active", _noop)
    monkeypatch.setattr(agent, "_route_incoming_turn", _route)
    monkeypatch.setattr(agent, "_apply_turn_decision", _apply)
    monkeypatch.setattr(agent, "publish_room_event", _noop)
    monkeypatch.setattr(
        agent, "_address_agent", lambda req, room, org=None: "orchestrator",
    )
    monkeypatch.setattr(relay, "_get_client", _no_redis)
    monkeypatch.setattr(relay, "run_detached", _run_detached)
    monkeypatch.setattr(executor, "run_agent_stream", _run_agent_stream)
    monkeypatch.setattr(acb_memory, "get_session_memory", _no_memory)
    monkeypatch.setattr(acb_memory, "add_episode", _noop)
    monkeypatch.setattr(chat_supersede, "settle_active_run", _no_run)

    # Task 4831: no live run on these threads. With no Redis, the run guard
    # of a thread with no row (`rooms.refuse_run_of_another_org`) answers 503.
    from orchestrator import run_liveness

    async def _idle(_thread_id, _org):
        return run_liveness.RUN_IDLE

    monkeypatch.setattr(run_liveness, "run_control_verdict", _idle)
    return w


def _client(user):
    from acb_auth import get_current_user
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes.agent import run_agent_stream_endpoint
    from gateway.routes.chat import get_messages, save_messages, upsert_session

    app = FastAPI()
    app.post("/agent/run/stream")(run_agent_stream_endpoint)
    app.post("/chat/sessions")(upsert_session)
    app.post("/chat/sessions/{session_id}/messages")(save_messages)
    app.get("/chat/sessions/{session_id}/messages")(get_messages)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def _timed_client(user, clock: dict[str, float]):
    """``_client``, with the time of the first body byte in ``clock``.

    A TestClient call returns only after the app ends, background tasks
    included. So the wall time of the call cannot tell when the member got
    the first byte. This wrapper records it at the ASGI ``send``.
    """
    import time

    from fastapi.testclient import TestClient

    inner = _client(user).app

    async def app(scope, receive, send):
        start = time.monotonic()

        async def _send(message):
            if (message["type"] == "http.response.body" and message.get("body")
                    and "first_byte" not in clock):
                clock["first_byte"] = time.monotonic() - start
            await send(message)

        await inner(scope, receive, _send)
        clock["app_done"] = time.monotonic() - start

    return TestClient(app)


def _run_body(sid: str, uid: str, words: str, **payload: Any) -> dict[str, Any]:
    """The body ``app/api/agent/chat/route.ts`` sends for one turn."""
    return {
        "agent": "orchestrator",
        "thread_id": sid,
        "assistant_message_id": f"a-{uid}",
        "payload": {
            "mode": "chat", "message": words, "messages": [],
            "user_message_id": uid, "user_message_ts": _T0, **payload,
        },
    }


def _send_and_close(client, body: dict[str, Any]) -> tuple[int, str]:
    """Send a turn, read the first event, then close: the tab goes away."""
    with client.stream("POST", "/agent/run/stream", json=body) as r:
        if r.status_code != 200:
            r.read()
            return r.status_code, r.text
        first = next(r.iter_lines())
    return 200, first


def _browser_row(uid: str, words: str, ts: int = _T0, **extra: Any) -> dict:
    """The body ``lib/sessions.ts`` ``saveMessages`` sends for one turn."""
    return {"id": uid, "role": "user", "content": words, "timestamp": ts,
            "tool_events": [], "progress_lines": [], "agent_state": None,
            "custom_events": [], **extra}


def _rows(promoted, sid: str):  # noqa: F811
    """Every row of a thread, as the superuser sees it (RLS bypassed)."""
    with promoted.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT id, role, content, timestamp_ms, author_email, author_kind, "
            "custom_events, organization_id::text AS org FROM chat_message "
            "WHERE session_id = :s ORDER BY timestamp_ms, id"), {"s": sid}))


def _user_rows(promoted, sid: str):  # noqa: F811
    return [r for r in _rows(promoted, sid) if r.role == "user"]


# ── The fence of the spec: a tab closed after the first event ───────────────

@_DB_GATE
def test_a_tab_closed_after_the_first_event_keeps_the_prompt(graph_as_app, world):
    """No browser save at all, and no session row from the browser. The run
    route makes the chat row and saves the turn before the first event."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    code, first = _send_and_close(alice, _run_body(sid, "u1", "Plan the release"))
    assert code == 200, first
    assert json.loads(first.removeprefix("data: "))["type"] == "RUN_STARTED"

    rows = _user_rows(graph_as_app, sid)
    assert [(r.id, r.content, r.timestamp_ms) for r in rows] == [
        ("u1", "Plan the release", _T0)]
    assert (rows[0].author_email, rows[0].author_kind) == (_ALICE, "human")
    assert rows[0].org == a
    with graph_as_app.admin_engine.connect() as c:
        sess = c.execute(text(
            "SELECT user_id, organization_id::text AS org FROM chat_session "
            "WHERE id = :s"), {"s": sid}).one()
    assert (sess.user_id, sess.org) == (_ALICE, a)

    # The next open: the member's own read shows the turn.
    shown = alice.get(f"/chat/sessions/{sid}/messages").json()
    assert [(m["id"], m["content"]) for m in shown] == [("u1", "Plan the release")]
    # The executor never saw the routing keys.
    assert "user_message_id" not in world.payloads[0]
    assert "user_message_ts" not in world.payloads[0]


# ── No double rows ──────────────────────────────────────────────────────────

@_DB_GATE
def test_the_browser_save_after_the_server_adds_no_row(graph_as_app, world):
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    assert _send_and_close(alice, _run_body(sid, "u1", "Plan the release"))[0] == 200

    saved = alice.post(f"/chat/sessions/{sid}/messages",
                       json=[_browser_row("u1", "Plan the release")])
    assert saved.status_code == 200 and saved.json()["unchanged"] == [], saved.text
    assert [r.id for r in _user_rows(graph_as_app, sid)] == ["u1"]


@_DB_GATE
def test_the_browser_save_before_the_server_adds_no_row(graph_as_app, world):
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    _new_session(alice, sid)
    saved = alice.post(f"/chat/sessions/{sid}/messages",
                       json=[_browser_row("u1", "Plan the release")])
    assert saved.status_code == 200, saved.text

    assert _send_and_close(alice, _run_body(sid, "u1", "Plan the release"))[0] == 200
    rows = _user_rows(graph_as_app, sid)
    assert [(r.id, r.content, r.timestamp_ms) for r in rows] == [
        ("u1", "Plan the release", _T0)]


@_DB_GATE
def test_a_held_send_that_goes_out_twice_is_one_row(graph_as_app, world):
    """#797: a send that reached the server and lost its answer is held, and
    goes out again with the same bubble and id. One row, not two."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    body = _run_body(sid, "u-held", "Continue the draft")
    assert _send_and_close(alice, body)[0] == 200
    world.route = "STEER"   # the first run still runs, so the second steers
    assert _send_and_close(alice, _run_body(sid, "u-held", "Continue the draft"))[0] == 202
    assert [r.id for r in _user_rows(graph_as_app, sid)] == ["u-held"]


# ── The tenant and the author come from the session ─────────────────────────

@_DB_GATE
def test_the_tenant_and_the_author_come_from_the_session(graph_as_app, world):
    """The payload names another org and another author. Neither reaches
    the row. A turn of another member is not Alice's to overwrite by id."""
    a, b = graph_as_app.org_a, graph_as_app.org_b
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    bob = _client(_user(_BOB, a))
    _new_session(alice, sid)
    # Alice owns the room, Bob joins as a member, and his turn is in it.
    with graph_as_app.admin_engine.begin() as c:
        for who, role in ((_ALICE, "owner"), (_BOB, "member")):
            c.execute(text(
                "INSERT INTO chat_session_participant (session_id, subject, "
                "role, organization_id) VALUES (:s, :e, :r, :o)"),
                {"s": sid, "e": who, "r": role, "o": a})
    assert bob.post(f"/chat/sessions/{sid}/messages",
                    json=[_browser_row("u-bob", "Bob asks")]).status_code == 200

    body = _run_body(sid, "u1", "Alice asks", organization_id=b,
                     author_email="mallory@else.test", author_kind="agent")
    assert _send_and_close(alice, body)[0] == 200
    # Alice names Bob's row: the seam declines it, and Bob's words stay.
    assert _send_and_close(alice, _run_body(sid, "u-bob", "Forged"))[0] == 200

    rows = {r.id: r for r in _user_rows(graph_as_app, sid)}
    assert set(rows) == {"u1", "u-bob"}
    assert (rows["u1"].author_email, rows["u1"].author_kind, rows["u1"].org) == (
        _ALICE, "human", a)
    assert (rows["u-bob"].content, rows["u-bob"].author_email) == ("Bob asks", _BOB)


# ── A member who may not send writes nothing ────────────────────────────────

@_DB_GATE
def test_a_viewer_and_a_member_of_another_org_write_nothing(graph_as_app, world):
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    _new_session(alice, sid)
    with graph_as_app.admin_engine.begin() as c:
        for who, role in ((_ALICE, "owner"), (_BOB, "viewer")):
            c.execute(text(
                "INSERT INTO chat_session_participant (session_id, subject, "
                "role, organization_id) VALUES (:s, :e, :r, :o)"),
                {"s": sid, "e": who, "r": role, "o": a})

    bob = _client(_user(_BOB, a))
    code, _ = _send_and_close(bob, _run_body(sid, "u-viewer", "Viewer words"))
    assert code == 403
    carol = _client(_user(_CAROL, graph_as_app.org_b))
    code, _ = _send_and_close(carol, _run_body(sid, "u-carol", "Other org"))
    assert code in (403, 404)

    assert _rows(graph_as_app, sid) == []
    assert world.payloads == []


def test_prompt_to_save_needs_an_id_a_room_and_the_right_to_send():
    """The pure gate, so a later caller cannot skip the room check."""
    from gateway.routes.agent import prompt_to_save

    room = SimpleNamespace(can_send=True, resolve_failed=False)
    ok = dict(thread_id="t1", message_id="u1", text="Hi", timestamp=_T0,
              actor=_ALICE, room=room)
    got = prompt_to_save(**ok)
    assert got is not None
    assert (got.message_id, got.content, got.timestamp_ms, got.custom_events) == (
        "u1", "Hi", _T0, [])

    assert prompt_to_save(**{**ok, "room": SimpleNamespace(
        can_send=False, resolve_failed=False)}) is None
    assert prompt_to_save(**{**ok, "room": SimpleNamespace(
        can_send=False, resolve_failed=True)}) is None
    assert prompt_to_save(**{**ok, "room": None}) is None
    assert prompt_to_save(**{**ok, "message_id": ""}) is None   # an old bundle
    assert prompt_to_save(**{**ok, "message_id": "x" * 129}) is None
    assert prompt_to_save(**{**ok, "thread_id": None}) is None
    assert prompt_to_save(**{**ok, "actor": ""}) is None
    assert prompt_to_save(**{**ok, "text": "  "}) is None
    # A time stamp that is not a sane integer falls back to the server clock.
    for bad in (None, "1790000000000", True, -5, 2**60):
        assert prompt_to_save(**{**ok, "timestamp": bad}).timestamp_ms > _T0 - 10**12
    edit = prompt_to_save(**{**ok, "supersedes": "u0"})
    assert edit.custom_events == [{"name": "edited", "value": {"supersedes": "u0"}}]
    # Task 7135: a tapped example question. It is never typed.
    tap = prompt_to_save(**ok, example_ask=True)
    assert tap.custom_events == [{"name": "example_ask", "value": {}}]
    assert tap.member_typed is False
    assert prompt_to_save(**ok, example_ask="true").custom_events == []
    card = prompt_to_save(**ok, example_ask=True, card_answer={"question": "Send it?"})
    assert {"name": "example_ask", "value": {}} not in card.custom_events


# ── An edit replaces the server-saved prompt (#795) ─────────────────────────

@_DB_GATE
def test_an_edit_replaces_the_server_saved_prompt_with_no_orphan(graph_as_app, world):
    """The first turn was saved only by the server (the tab closed). The
    edit names it. The old turn and its reply go, and the edited turn is
    saved with its marker, so it draws "Edited" after a reload."""
    from gateway.routes.chat import MessageRecord, _upsert_messages

    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    assert _send_and_close(alice, _run_body(sid, "u1", "Make three tasks"))[0] == 200
    # The reply that the run's fold would write.
    _upsert_messages(sid, [MessageRecord(
        id="a-u1", role="assistant", content="Made three tasks.",
        timestamp=_T0 + 5, author_kind="agent",
    )], actor_email=_ALICE, agent_name="orchestrator", author_from_run=True,
        organization_id=a)

    edit = _run_body(sid, "u2", "Make two tasks", supersedes="u1")
    edit["payload"]["user_message_ts"] = _T0 + 10
    assert _send_and_close(alice, edit)[0] == 200
    # Task 4831: the stream door's edit stops the old run with the org of
    # the session.
    assert world.settled_orgs == [a]

    rows = _rows(graph_as_app, sid)
    ids = [r.id for r in rows]
    assert "u1" not in ids and "a-u1" not in ids
    assert [r.id for r in rows if r.role == "user"] == ["u2"]
    (u2,) = [r for r in rows if r.id == "u2"]
    assert u2.content == "Make two tasks" and u2.author_email == _ALICE
    assert u2.custom_events == [{"name": "edited", "value": {"supersedes": "u1"}}]
    # The model reads the edit with the platform's note, and the row holds
    # only the member's words.
    assert world.payloads[-1]["message"].endswith("Make two tasks")
    assert world.payloads[-1]["message"] != "Make two tasks"


# ── A card answer keeps its display (owner report, 2026-10-13) ──────────────

@_DB_GATE
def test_a_card_answer_turn_is_saved_with_its_display(graph_as_app, world):
    """The card's run died, so the answer went as a new message. The tab
    closed at once. The row holds the envelope the model read, and the
    ``card_answer`` display the chat draws in its place after a reload."""
    from gateway.chat_recovery import card_resend

    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    rid = "d" * 32
    card = {
        "title": "Create 2 tasks in «Ops»?", "request_id": rid, "fenced": True,
        "rows": [{"id": "row-1", "label": "Fix the extruder"},
                 {"id": "row-2", "label": "Order filament"}],
    }
    sent = card_resend(
        "confirmation", card, card["title"], 'APPROVE {"rows": ["row-2"]}', rid,
    )
    body = _run_body(sid, "u1", sent.message, card_answer=sent.display)
    code, first = _send_and_close(alice, body)
    assert code == 200, first

    (row,) = _user_rows(graph_as_app, sid)
    assert row.content == sent.message
    assert row.custom_events == [{"name": "card_answer", "value": sent.display}]
    assert sent.display["rows"] == ["Order filament"]
    # The next open, on any device, reads the display back.
    shown = alice.get(f"/chat/sessions/{sid}/messages").json()
    assert shown[0]["customEvents"] == [{"name": "card_answer", "value": sent.display}]
    # The model reads the envelope, and never the display.
    assert world.payloads[0]["message"] == sent.message
    assert "card_answer" not in world.payloads[0]


@_DB_GATE
def test_the_browser_save_drops_a_display_its_words_do_not_carry(graph_as_app, world):
    """Review of #942. A member saves a plain turn with a forged "Approved"
    display, and an envelope whose display names other rows. Neither display
    reaches the row. An envelope with its own display keeps it."""
    from gateway.chat_recovery import card_resend

    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    _new_session(alice, sid)
    card = {"title": "Create 1 task?", "rows": [{"id": "row-1", "label": "Fix it"}]}
    sent = card_resend("confirmation", card, card["title"], 'APPROVE {"rows": ["row-1"]}', "f" * 32)
    forged = {"kind": "confirmation", "question": "Archive the old report?", "decision": "approve"}
    rows = [
        _browser_row("u1", "delete every task in Apollo",
                     custom_events=[{"name": "card_answer", "value": forged}]),
        _browser_row("u2", sent.message, ts=_T0 + 1,
                     custom_events=[{"name": "card_answer",
                                     "value": {**sent.display, "rows": ["Delete Apollo"]}}]),
        _browser_row("u3", sent.message, ts=_T0 + 2,
                     custom_events=[{"name": "card_answer", "value": sent.display}]),
    ]
    saved = alice.post(f"/chat/sessions/{sid}/messages", json=rows)
    assert saved.status_code == 200, saved.text
    got = {r.id: r.custom_events for r in _user_rows(graph_as_app, sid)}
    assert got == {
        "u1": [], "u2": [],
        "u3": [{"name": "card_answer", "value": sent.display}],
    }


# ── A steer is saved with its actor ─────────────────────────────────────────

@_DB_GATE
def test_a_steer_saves_the_turn_with_its_actor(graph_as_app, world):
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    _new_session(alice, sid)
    world.route = "STEER"
    code, _ = _send_and_close(alice, _run_body(sid, "u-steer", "Also add a due date"))
    assert code == 202
    rows = _user_rows(graph_as_app, sid)
    assert [(r.id, r.content, r.author_email) for r in rows] == [
        ("u-steer", "Also add a due date", _ALICE)]
    # The row carries the steer mark, so a reload in any browser draws it as
    # "added to the reply" (owner, 2026-10-12, lib/chatSteer.ts STEERED).
    events = rows[0].custom_events
    events = json.loads(events) if isinstance(events, str) else events
    assert {"name": "steered", "value": {}} in events
    assert world.payloads == []   # a steer starts no run


@_DB_GATE
def test_a_stop_saves_nothing(graph_as_app, world):
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    _new_session(alice, sid)
    world.route = "ABORT"
    assert _send_and_close(alice, _run_body(sid, "u-stop", "stop"))[0] == 202
    assert _rows(graph_as_app, sid) == []


# ── The model reads the current turn once ───────────────────────────────────

@_DB_GATE
def test_the_history_from_the_store_leaves_out_the_current_turn(graph_as_app, world):
    """A first turn sends no history, so the executor rebuilds it from the
    store. The turn saved at run start must not come back as history."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    _new_session(alice, sid)
    alice.post(f"/chat/sessions/{sid}/messages",
               json=[_browser_row("u0", "An earlier turn", ts=_T0 - 100)])
    assert _send_and_close(alice, _run_body(sid, "u1", "Plan the release"))[0] == 200

    history = world.payloads[0]["_history_loader"]()
    assert history == [{"role": "user", "content": "An earlier turn"}]
    assert [r.id for r in _user_rows(graph_as_app, sid)] == ["u0", "u1"]


@_DB_GATE
@pytest.mark.parametrize(("visibility", "reads_old"), [("since_join", False), ("full", True)])
def test_a_late_joiners_run_reads_only_the_turns_they_may_read(
    graph_as_app, world, visibility, reads_old,  # noqa: F811
):
    """Task 5883, the review's privacy finding. A run with no browser history
    rebuilds it from the store. In a ``since_join`` room, the model must not
    read the turns from before the caller joined, because its answer could
    quote them. The ``full`` case proves that the room is the cause."""
    from acb_llm.context import assemble_run_context

    a = graph_as_app.org_a
    sid = _sid()
    alice, bob = _client(_user(_ALICE, a)), _client(_user(_BOB, a))
    _new_session(alice, sid)
    alice.post(f"/chat/sessions/{sid}/messages",
               json=[_browser_row("u0", "The secret old plan", ts=_T0 - 1_000)])
    alice.post(f"/chat/sessions/{sid}/messages",
               json=[_browser_row("u1", "The new plan", ts=_T0 - 100)])
    with graph_as_app.admin_engine.begin() as c:
        c.execute(text("UPDATE chat_session SET history_visibility = :v WHERE id = :s"),
                  {"v": visibility, "s": sid})
        for who, role, joined in ((_ALICE, "owner", None), (_BOB, "member", _T0 - 500)):
            c.execute(text(
                "INSERT INTO chat_session_participant (session_id, subject, role, "
                "join_message_ts, organization_id) VALUES (:s, :w, :r, :j, "
                "CAST(:o AS uuid)) ON CONFLICT (session_id, subject) DO UPDATE "
                "SET join_message_ts = EXCLUDED.join_message_ts"),
                {"s": sid, "w": who, "r": role, "j": joined, "o": a})

    code, first = _send_and_close(bob, _run_body(sid, "u2", "What is the plan?"))
    assert code == 200, first
    loader = world.payloads[0]["_history_loader"]
    model_reads = [m["content"] for m in assemble_run_context(
        current_message="What is the plan?", history_loader=loader)]

    assert ("The secret old plan" in model_reads) is reads_old, model_reads
    assert model_reads[-2:] == ["The new plan", "What is the plan?"]
    # The same rows as the member's own read, the rule of every other door.
    shown = [m["content"] for m in bob.get(f"/chat/sessions/{sid}/messages").json()]
    assert [m["content"] for m in loader()] == [t for t in shown if t != "What is the plan?"]


def test_the_stored_history_is_bounded_and_leaves_out_a_redacted_turn(monkeypatch):
    from gateway.routes import agent as agent_routes
    from gateway.routes import chat as chat_routes

    asked: dict[str, Any] = {}

    def _rows(session_id, user_id, limit=None, before=None, **kw):
        asked.update(limit=limit, **kw)
        return [{"id": "a", "role": "assistant", "content": "a notice", "redacted": True},
                {"id": "b", "role": "user", "content": "hello"}]

    monkeypatch.setattr(chat_routes, "_get_messages", _rows)
    room = object()

    out = agent_routes._stored_history("t", _ALICE, room=room, organization_id="o")

    assert out == [{"role": "user", "content": "hello"}]
    assert asked["limit"] == 200 and asked["room"] is room


# ── A browser id that names an agent row ────────────────────────────────────

@_DB_GATE
def test_a_prompt_id_that_names_an_agent_row_changes_nothing(graph_as_app, world):
    """The id comes from the browser. One that names the reply of an
    earlier run must not turn that reply into the member's turn, on the run
    path or on the steer path. The seam declines it, and no user row with
    that id appears."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    assert _send_and_close(alice, _run_body(sid, "u1", "Plan the release"))[0] == 200
    # The fold fills the reply that the mint created (`a-u1`).
    from gateway.routes.chat import MessageRecord, _upsert_messages
    _upsert_messages(sid, [MessageRecord(
        id="a-u1", role="assistant", content="Here is the plan.",
        timestamp=_T0 + 5, author_kind="agent",
    )], actor_email=_ALICE, agent_name="orchestrator", author_from_run=True,
        organization_id=a)

    def _reply():
        (row,) = [r for r in _rows(graph_as_app, sid) if r.id == "a-u1"]
        return (row.role, row.content, row.author_email, row.author_kind,
                row.timestamp_ms)

    before = _reply()
    assert before[:4] == ("assistant", "Here is the plan.", "orchestrator", "agent")

    assert _send_and_close(alice, _run_body(sid, "a-u1", "Forged turn"))[0] == 200
    world.route = "STEER"
    assert _send_and_close(alice, _run_body(sid, "a-u1", "Forged steer"))[0] == 202

    assert _reply() == before
    assert [r.id for r in _user_rows(graph_as_app, sid)] == ["u1"]


# ── Latency: one budget before the first byte ───────────────────────────────

def _slow_ensure_session(monkeypatch, seconds: float) -> list[float]:
    """``_ensure_session`` that stalls, as a slow database does. Returns the
    list that each call appends its start time to."""
    import time

    from gateway.routes import chat

    real = chat._ensure_session
    calls: list[float] = []

    def _slow(*a, **k):
        calls.append(time.monotonic())
        time.sleep(seconds)
        return real(*a, **k)

    monkeypatch.setattr(chat, "_ensure_session", _slow)
    return calls


def _wait_for(predicate, timeout: float = 5.0) -> bool:
    import time

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.05)
    return False


@_DB_GATE
def test_a_stalled_database_holds_the_first_byte_for_one_budget(
        graph_as_app, world, monkeypatch):
    """The prompt save and the agent row share ONE worker call, ONE
    ``_ensure_session`` and ONE budget. Two budgets in a row would hold the
    first byte twice as long. The late write still lands."""
    from gateway.routes import agent

    budget = 0.5
    monkeypatch.setattr(agent, "_MINT_TIMEOUT_S", budget)
    calls = _slow_ensure_session(monkeypatch, 2.0)

    a = graph_as_app.org_a
    sid = _sid()
    clock: dict[str, float] = {}
    alice = _timed_client(_user(_ALICE, a), clock)
    code, first = _send_and_close(alice, _run_body(sid, "u1", "Plan the release"))
    assert code == 200, first
    # One budget is 0.5 s. Two budgets in a row would be 1.0 s.
    assert budget <= clock["first_byte"] < 1.6 * budget, clock
    assert len(calls) == 1
    # The worker goes on after the budget, and the turn still lands.
    assert _wait_for(lambda: [r.id for r in _user_rows(graph_as_app, sid)] == ["u1"])


@_DB_GATE
def test_a_stalled_database_does_not_hold_the_answer_to_a_steer(
        graph_as_app, world, monkeypatch):
    """A steer starts no run. Its save runs after the 202 is sent."""
    _slow_ensure_session(monkeypatch, 2.0)

    a = graph_as_app.org_a
    sid = _sid()
    _new_session(_client(_user(_ALICE, a)), sid)
    world.route = "STEER"
    clock: dict[str, float] = {}
    alice = _timed_client(_user(_ALICE, a), clock)
    assert _send_and_close(alice, _run_body(sid, "u-steer", "Add a due date"))[0] == 202
    assert clock["first_byte"] < 1.0, clock
    assert _wait_for(lambda: [r.id for r in _user_rows(graph_as_app, sid)] == ["u-steer"])


# ── The run cap (WS-51 D-3) ─────────────────────────────────────────────────

@_DB_GATE
def test_a_run_the_cap_refuses_saves_no_prompt_and_mints_no_row(
        graph_as_app, world, monkeypatch):
    """The cap answers before the save point, so the refused turn leaves no
    row: no member's turn, no agent row, and no chat row from the mint.
    ``tests/unit/test_run_cap.py`` holds the count and the race."""
    import orchestrator.run_cap as run_cap

    async def _refuse(**_k):
        return run_cap.Admission(False, 5, ("t-1", "t-2", "t-3", "t-4", "t-5"))

    monkeypatch.setattr(run_cap, "admit_member_run", _refuse)
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    code, body = _send_and_close(alice, _run_body(sid, "u-cap", "Plan the release"))
    assert code == 429, body
    assert json.loads(body) == {
        "error": "too_many_runs", "limit": 5,
        "running": ["t-1", "t-2", "t-3", "t-4", "t-5"],
    }
    assert _rows(graph_as_app, sid) == []
    with graph_as_app.admin_engine.connect() as c:
        assert c.execute(text(
            "SELECT count(*) FROM chat_session WHERE id = :s"), {"s": sid}).scalar() == 0
    assert world.payloads == []


# ── The saved order never trusts a fast browser clock (task 4146) ───────────
#
# The prompt carries the browser's stamp, and the reply carries the server's
# (the mint, the chat proxy's checkpoint). A browser clock ahead of the
# server sorted the reply above its prompt for every later read: a reload,
# a poll, another device. Mutations these cases catch (R7):
#
# * the clamp in ``prompt_to_save`` removed: the fast-clock cases go red;
# * the mint stamped at the server clock alone, not after the prompt: the
#   same-millisecond case goes red, because the ids then decide;
# * the clamp of a browser save removed: no case here goes red. Its fence is
#   ``test_rooms.py::test_the_reply_sorts_after_its_prompt_when_the_browser_clock_is_fast``;
# * one stamp for every row that is ahead: the tie case goes red.

def _now_ms() -> int:
    import time

    return int(time.time() * 1000)


def _reply_row(mid: str, words: str, ts: int) -> dict:
    """The reply row that the chat proxy's checkpoint, or the browser's own
    save (``turnTs + 1``), sends."""
    return {"id": mid, "role": "assistant", "content": words, "timestamp": ts,
            "tool_events": [], "progress_lines": [], "agent_state": None,
            "custom_events": []}


def _shown(client, sid: str) -> list[str]:
    """The ids that a reload draws, in the gateway's order."""
    return [m["id"] for m in client.get(f"/chat/sessions/{sid}/messages").json()]


def _save(client, sid: str, rows: list[dict]) -> None:
    saved = client.post(f"/chat/sessions/{sid}/messages", json=rows)
    assert saved.status_code == 200 and saved.json()["unchanged"] == [], saved.text


def test_prompt_to_save_never_stamps_after_the_server_clock(monkeypatch):
    """The pure rule: a browser stamp ahead of the server becomes the
    server's clock. A stamp behind it stays, as before."""
    import time

    from gateway.routes.agent import prompt_to_save

    now = 1_795_816_137_000
    monkeypatch.setattr(time, "time", lambda: now / 1000)
    room = SimpleNamespace(can_send=True, resolve_failed=False)
    ok = dict(thread_id="t1", message_id="u1", text="Hi", actor=_ALICE, room=room)
    assert prompt_to_save(**ok, timestamp=now + 60_000).timestamp_ms == now
    assert prompt_to_save(**ok, timestamp=now - 5_000).timestamp_ms == now - 5_000


def test_rows_that_are_ahead_in_one_save_keep_their_order():
    """Task 4207. Two new rows of one body must not tie on the cap."""
    from gateway.routes.chat import MessageRecord, _bounded_by_server_clock

    now = 1_795_816_137_000

    def _row(mid: str, ts: int) -> MessageRecord:
        return MessageRecord(id=mid, role="user", content=mid, timestamp=ts)

    out = _bounded_by_server_clock(
        [_row("old", now - 5), _row("z", now + 100), _row("a", now + 200),
         _row("b", now + 200)],
        now_ms=now,
    )
    assert [m.id for m in out] == ["old", "z", "a", "b"]
    assert [m.timestamp for m in out] == [now - 5, now - 2, now - 1, now]


@_DB_GATE
def test_a_fast_browser_clock_still_saves_the_prompt_before_the_reply(graph_as_app, world):
    """The browser is 60 s ahead. The chat proxy's first checkpoint stamps
    the reply with the server's clock. A reload draws the prompt first."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    body = _run_body(sid, "u1", "There should be an email that Akram sent me")
    body["payload"]["user_message_ts"] = _now_ms() + 60_000
    assert _send_and_close(alice, body)[0] == 200
    _save(alice, sid, [_reply_row("a-u1", "I found it. Akram's email", _now_ms())])
    assert _shown(alice, sid) == ["u1", "a-u1"]
    # No row carries a stamp from the browser's future.
    assert max(r.timestamp_ms for r in _rows(graph_as_app, sid)) <= _now_ms()


@_DB_GATE
def test_a_reply_minted_in_the_same_millisecond_still_sorts_after_its_prompt(
        graph_as_app, world, monkeypatch):
    """The incident's ids: a random id sorts the reply ("5…") before the
    prompt ("k…"). The clock stands still, so the prompt and the mint share
    one millisecond, and only a later stamp keeps the order."""
    import time

    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    frozen = _now_ms()
    body = _run_body(sid, "kjcbswcqf", "There should be an email that Akram sent me")
    body["assistant_message_id"] = "5bk4rcdmn"
    body["payload"]["user_message_ts"] = frozen
    with monkeypatch.context() as m:
        m.setattr(time, "time", lambda: frozen / 1000)
        assert _send_and_close(alice, body)[0] == 200
        _save(alice, sid, [_reply_row("5bk4rcdmn", "I found it. Akram's email", frozen)])
    assert _shown(alice, sid) == ["kjcbswcqf", "5bk4rcdmn"]


@_DB_GATE
def test_a_fast_browser_save_of_the_reply_never_sorts_the_next_prompt_above_it(
        graph_as_app, world):
    """The browser's own save writes reply 1 first, with its fast clock.
    Turn 2 comes 30 s later on that clock. Prompt 2 still sorts after
    reply 1, so a clamp of the prompt alone makes no new flip."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    t1 = _now_ms() + 60_000
    body = _run_body(sid, "u1", "First question")
    body["payload"]["user_message_ts"] = t1
    assert _send_and_close(alice, body)[0] == 200
    _save(alice, sid, [_reply_row("a-u1", "First answer.", t1 + 1)])
    body2 = _run_body(sid, "u2", "Second question")
    body2["payload"]["user_message_ts"] = t1 + 30_000
    assert _send_and_close(alice, body2)[0] == 200
    _save(alice, sid, [_reply_row("a-u2", "Second answer.", t1 + 30_001)])
    assert _shown(alice, sid) == ["u1", "a-u1", "u2", "a-u2"]


@_DB_GATE
def test_a_fast_browser_save_of_the_prompt_before_the_run_keeps_the_reply_after_it(
        graph_as_app, world):
    """The browser saves the turn first, 60 s ahead. The run route's write
    then keeps that stamp, because the row holds words. The reply, on the
    server's clock, still sorts after the prompt."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    _new_session(alice, sid)
    ahead = _now_ms() + 60_000
    _save(alice, sid, [_browser_row("u1", "Plan the release", ahead)])
    body = _run_body(sid, "u1", "Plan the release")
    body["payload"]["user_message_ts"] = ahead
    assert _send_and_close(alice, body)[0] == 200
    _save(alice, sid, [_reply_row("a-u1", "Here is the plan.", _now_ms())])
    assert _shown(alice, sid) == ["u1", "a-u1"]


# ── A new turn sorts after every row of its chat (task 4146) ────────────────
#
# Mutation this block catches (R7): the floor at the newest stamp of the
# chat removed from ``_mint_run_row`` or ``_save_steered_prompt``. A row
# that old code saved with a fast stamp, or a slow browser clock, then
# sorts the new turn above the reply before it.

def _old_turn(sid: str, org: str, ts: int) -> None:
    """A turn that code from before task 4146 saved with a fast stamp."""
    from gateway.routes.chat import MessageRecord, _upsert_messages

    _upsert_messages(sid, [MessageRecord(
        id="u0", role="user", content="An old question", timestamp=ts,
    )], actor_email=_ALICE, agent_name="orchestrator", organization_id=org)
    _upsert_messages(sid, [MessageRecord(
        id="a-u0", role="assistant", content="An old answer.", timestamp=ts + 1,
        author_kind="agent",
    )], actor_email=_ALICE, agent_name="orchestrator", author_from_run=True,
        organization_id=org)


@_DB_GATE
def test_a_turn_after_rows_saved_with_a_fast_stamp_still_sorts_last(graph_as_app, world):
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    _new_session(alice, sid)
    _old_turn(sid, a, _now_ms() + 60_000)
    body = _run_body(sid, "u1", "A new question")
    body["payload"]["user_message_ts"] = _now_ms() + 65_000
    assert _send_and_close(alice, body)[0] == 200
    _save(alice, sid, [_reply_row("a-u1", "A new answer.", _now_ms())])
    assert _shown(alice, sid) == ["u0", "a-u0", "u1", "a-u1"]


@_DB_GATE
def test_a_slow_browser_clock_still_sorts_the_new_prompt_after_the_last_reply(
        graph_as_app, world):
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    body = _run_body(sid, "u0", "First question")
    body["payload"]["user_message_ts"] = _now_ms()
    assert _send_and_close(alice, body)[0] == 200
    _save(alice, sid, [_reply_row("a-u0", "First answer.", _now_ms())])
    body2 = _run_body(sid, "u1", "Second question")
    body2["payload"]["user_message_ts"] = _now_ms() - 60_000
    assert _send_and_close(alice, body2)[0] == 200
    _save(alice, sid, [_reply_row("a-u1", "Second answer.", _now_ms())])
    assert _shown(alice, sid) == ["u0", "a-u0", "u1", "a-u1"]


@_DB_GATE
def test_a_steer_from_a_slow_browser_clock_sorts_after_the_reply_it_follows(
        graph_as_app, world):
    a = graph_as_app.org_a
    sid = _sid()
    alice = _client(_user(_ALICE, a))
    body = _run_body(sid, "u0", "Find the mail")
    body["payload"]["user_message_ts"] = _now_ms()
    assert _send_and_close(alice, body)[0] == 200
    _save(alice, sid, [_reply_row("a-u0", "I found two mails.", _now_ms())])
    world.route = "STEER"
    steer = _run_body(sid, "s1", "Only from Akram")
    steer["payload"]["user_message_ts"] = _now_ms() - 60_000
    assert _send_and_close(alice, steer)[0] == 202
    assert _shown(alice, sid) == ["u0", "a-u0", "s1"]
