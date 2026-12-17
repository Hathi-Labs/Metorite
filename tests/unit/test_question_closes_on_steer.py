"""ASK-1 (task 5887): words typed while a question card waits never sit unread.

Owner report, 2026-12-10. A card asked which address to use, with four
options and no text box. The owner typed the answer in the message box. The
chat sent the words as a steer, and the run read a steer only at the next tool
result. The question card WAS that tool, so the run never read the words, and
only "Not now" moved it on.

The rule: the words answer the card, or a NEW steer closes it on the server,
and the run reads them at once. Each rule names the mutation that turns it red
(R7):

1. **A new steer closes a question card** of each blocking path, and the tool
   says that the words come next. Mutation: drop ``watch_question`` from a
   path -> ``test_a_new_steer_closes_*``.
2. **The card closes in each tab**: ``question_resolved`` goes on the stream.
   Mutation: drop the publish -> the same tests.
3. **A note that waited before the card does not close it.** Mutation: an
   empty baseline -> ``test_an_older_note_does_not_close_the_question``.
4. **An answer and a steer never both count.** Mutation: set the result
   without the ``done()`` check -> ``test_an_answer_first_wins_once``.
5. **The picks made so far ride the steer**, only for their own card.
   Mutation: read picks of any request -> ``test_picks_of_another_card_*``.
6. **A CRM card records no pick from typed words.** Mutation: drop the guard
   in ``_record_crm_pick`` -> ``test_a_closed_crm_card_records_no_pick``.
7. **Every question card takes typed text, but a CRM card keeps its choice.**
   Mutation: the old default -> ``test_every_question_card_takes_typed_text``.
8. **A bare "stop" still stops the run.** Mutation: route a stop as a steer ->
   ``test_a_bare_stop_is_never_an_answer``.
9. **Picks count only from the run's member.** Mutation: drop the actor check
   in the steer route -> ``test_picks_from_another_member_are_dropped``.
10. **An approval card never reads picks or closes as a question.** Mutation:
    watch a confirmation in ``watch_question`` ->
    ``test_an_approval_card_never_takes_picks``.
"""
from __future__ import annotations

import asyncio
import importlib
import json

import pytest

from orchestrator import executor, steer

at = importlib.import_module("acb_skills.ask_tools")

THREAD = "t-ask1-question"
RID_OTHER = "f" * 32


def _clean() -> None:
    steer.clear_guidance(THREAD)


def _questions(*qs: dict) -> str:
    return json.dumps({"questions": list(qs)})


_ADDRESS = {
    "header": "Address",
    "question": "Which address do I use?",
    "options": [{"label": "Home"}, {"label": "Office"}],
}


async def _ask_a(questions: str):
    """Path A of ask_questions: the run queue."""
    q: asyncio.Queue = asyncio.Queue()
    executor._active_run_queue.set(q)
    executor._stream_relay_thread_id.set(THREAD)
    task = asyncio.ensure_future(at.ask_questions(questions))
    card = await asyncio.wait_for(q.get(), timeout=2)
    assert card["name"] == "elicitation_requested"
    return q, task, card


# ── 1, 2: each blocking path closes on a new steer ───────────────────────────

def test_a_new_steer_closes_the_question_card():
    _clean()

    async def run():
        q, task, card = await _ask_a(_questions(_ADDRESS))
        assert steer.buffer_guidance(THREAD, "jane", "the office one, 4th floor", typed=True)
        result = await asyncio.wait_for(task, timeout=3)
        return result, card, q.get_nowait()

    result, card, closed = asyncio.run(run())
    assert result == at.QUESTION_CLOSED_TEXT
    assert closed == {
        "type": "CUSTOM", "name": at.QUESTION_RESOLVED,
        "value": {"request_id": card["value"]["request_id"],
                  "answer": at.QUESTION_CLOSED_BY_MESSAGE},
    }
    # The note stays for the next model call, which reads it as a user turn,
    # with its typed mark.
    assert steer.drain_guidance(THREAD) == ["[steer from jane] the office one, 4th floor"]


def test_an_answer_closes_the_card_in_each_tab():
    _clean()

    async def run():
        q, task, card = await _ask_a(_questions(_ADDRESS))
        rid = card["value"]["request_id"]
        assert executor.resolve_user_input(
            rid, "Home", False, thread_id=executor._pending_user_input.owner_of(rid))
        result = await asyncio.wait_for(task, timeout=3)
        return result, rid, q.get_nowait()

    result, rid, closed = asyncio.run(run())
    assert result == "User response: Home"
    assert closed["name"] == at.QUESTION_RESOLVED
    assert closed["value"] == {"request_id": rid, "answer": at.QUESTION_ANSWERED}


def test_a_new_steer_closes_path_c(monkeypatch):
    """Path C: no run queue, the card goes to the relay by the thread."""
    _clean()
    pushed: list[str] = []

    async def _push(tid: str, line: str, **_kw) -> None:
        pushed.append(line)

    monkeypatch.setattr(executor, "_push_sse_to_stream", _push)
    monkeypatch.setattr(executor, "resolve_relay_thread_id", lambda: THREAD)

    async def run():
        executor._active_run_queue.set(None)
        executor._active_elicitation_request_id.set(None)
        task = asyncio.ensure_future(at.ask_questions(_questions(_ADDRESS)))
        for _ in range(100):
            if pushed:
                break
            await asyncio.sleep(0.02)
        steer.buffer_guidance(THREAD, "jane", "office")
        return await asyncio.wait_for(task, timeout=4)

    assert asyncio.run(run()) == at.QUESTION_CLOSED_TEXT
    assert '"elicitation_requested"' in pushed[0]
    assert '"question_resolved"' in pushed[-1] and at.QUESTION_CLOSED_BY_MESSAGE in pushed[-1]
    _clean()


def test_a_new_steer_closes_the_ask_user_card(monkeypatch):
    _clean()
    pushed: list[str] = []

    async def _push(tid: str, line: str, *, organization_id=None) -> None:
        pushed.append(line)

    monkeypatch.setattr(executor, "_push_sse_to_stream", _push)
    handler = executor._make_user_input_handler(THREAD)

    async def run():
        task = asyncio.ensure_future(handler(
            {"question": "Which address?", "choices": ["Home", "Office"],
             "allowFreeform": False}, {}))
        for _ in range(100):
            if pushed:
                break
            await asyncio.sleep(0.02)
        steer.buffer_guidance(THREAD, "jane", "office")
        return await asyncio.wait_for(task, timeout=4)

    result = asyncio.run(run())
    # The Copilot SDK run reads no steer inside the run: the model ends its turn.
    assert result == {"answer": at.QUESTION_CLOSED_TEXT + " " + at.END_TURN_TEXT,
                      "wasFreeform": True}
    assert '"question_resolved"' in pushed[-1] and at.QUESTION_CLOSED_BY_MESSAGE in pushed[-1]
    # The model asked for no text box, and the card draws one anyway.
    assert json.loads(pushed[0].split("data: ", 1)[-1])["value"]["allowFreeform"] is True
    _clean()


def test_a_new_steer_closes_a_blocking_generative_ui_card(monkeypatch):
    _clean()
    wa = importlib.import_module("acb_skills.write_artifact")
    q: asyncio.Queue = asyncio.Queue()
    monkeypatch.setattr(executor, "resolve_run_queue", lambda _sid: q)
    monkeypatch.setattr(executor, "resolve_relay_thread_id", lambda: THREAD)

    async def run():
        task = asyncio.ensure_future(wa.emit_generative_ui(json.dumps({
            "type": "template", "hitl": True, "props": {
                "name": "optionPicker",
                "data": {"title": "Pick a slot", "options": [{"label": "9"}, {"label": "10"}]}},
        })))
        card = await asyncio.wait_for(q.get(), timeout=3)
        steer.buffer_guidance(THREAD, "jane", "tomorrow at ten")
        result = await asyncio.wait_for(task, timeout=4)
        return card, result, q.get_nowait()

    card, result, closed = asyncio.run(run())
    assert card["name"] == "generative_ui"
    assert result["closed_by_message"] is True and result["note"] == at.QUESTION_CLOSED_TEXT
    assert closed["name"] == at.QUESTION_RESOLVED
    assert closed["value"]["answer"] == at.QUESTION_CLOSED_BY_MESSAGE
    _clean()


# ── 3, 4: the baseline and one answer ────────────────────────────────────────

def test_an_older_note_does_not_close_the_question():
    _clean()
    steer.buffer_guidance(THREAD, "jane", "also check my calendar")

    async def run():
        _q, task, card = await _ask_a(_questions(_ADDRESS))
        await asyncio.sleep(1.2)  # more than two polls
        assert not task.done()
        rid = card["value"]["request_id"]
        executor.resolve_user_input(
            rid, "Office", False, thread_id=executor._pending_user_input.owner_of(rid))
        return await asyncio.wait_for(task, timeout=2)

    assert asyncio.run(run()) == "User response: Office"
    _clean()


def test_an_answer_first_wins_once():
    """The card's answer and a steer in the same poll: the answer counts, and
    the steer stays a plain note for the next model call."""
    _clean()

    async def run():
        q, task, card = await _ask_a(_questions(_ADDRESS))
        rid = card["value"]["request_id"]
        executor.resolve_user_input(
            rid, "Home", False, thread_id=executor._pending_user_input.owner_of(rid))
        steer.buffer_guidance(THREAD, "jane", "and book a cab")
        result = await asyncio.wait_for(task, timeout=3)
        await asyncio.sleep(0.7)
        events = []
        while not q.empty():
            events.append(q.get_nowait())
        return result, events

    result, events = asyncio.run(run())
    assert result == "User response: Home"
    assert [e["value"]["answer"] for e in events if e.get("name") == at.QUESTION_RESOLVED] == [
        at.QUESTION_ANSWERED]
    assert steer.drain_guidance(THREAD) == ["[steer from jane] and book a cab"]


# ── 5: picks made so far ─────────────────────────────────────────────────────

_TWO = (
    {"header": "Address", "question": "Which address?",
     "options": [{"label": "Home"}, {"label": "Office"}]},
    {"header": "Time", "question": "What time?",
     "options": [{"label": "9"}, {"label": "10"}]},
)


def test_the_picks_so_far_ride_the_words():
    _clean()

    async def run():
        _q, task, card = await _ask_a(_questions(*_TWO))
        rid = card["value"]["request_id"]
        steer.buffer_guidance(
            THREAD, "jane", "not sure about the time yet",
            card_picks={"request_id": rid, "answer": "Address: Office"})
        return await asyncio.wait_for(task, timeout=3)

    text = asyncio.run(run())
    assert text.startswith(at.QUESTION_CLOSED_TEXT)
    assert "Address: Office" in text and "only for what is still missing" in text
    _clean()


def test_picks_of_another_card_are_not_read():
    _clean()

    async def run():
        _q, task, _card = await _ask_a(_questions(*_TWO))
        steer.buffer_guidance(
            THREAD, "jane", "hmm",
            card_picks={"request_id": RID_OTHER, "answer": "Address: Home"})
        return await asyncio.wait_for(task, timeout=3)

    assert asyncio.run(run()) == at.QUESTION_CLOSED_TEXT
    _clean()


def test_card_picks_take_one_shape():
    assert steer.clean_card_picks({"request_id": "a" * 32, "answer": " A:  1 "}) == {
        "request_id": "a" * 32, "answer": "A: 1"}
    assert steer.clean_card_picks({"request_id": "nope", "answer": "A"}) is None
    assert steer.clean_card_picks({"request_id": "a" * 32, "answer": ""}) is None
    assert steer.clean_card_picks("A: 1") is None


# ── 6, 7: CRM cards and the text box ─────────────────────────────────────────

def test_every_question_card_takes_typed_text():
    _clean()

    async def run():
        _q, task, card = await _ask_a(_questions(
            {**_ADDRESS, "allowFreeformInput": False},
            {"header": "Stage", "question": "Which stage?", "crm_question": "purpose:stage",
             "allowFreeformInput": False, "options": [{"label": "Won", "key": "won"}]},
        ))
        task.cancel()
        return card

    card = asyncio.run(run())
    first, crm = card["value"]["questions"]
    assert first["allowFreeformInput"] is True
    assert crm["allowFreeformInput"] is False
    _clean()


def test_a_closed_crm_card_records_no_pick(monkeypatch):
    crm = importlib.import_module("acb_skills.crm_tools")
    seen: list = []
    monkeypatch.setattr(crm, "record_card_answer", lambda *a: seen.append(a))
    cleaned = [{"header": "Stage", "question": "Which stage?", "crm_question": "purpose:stage"}]
    at._record_crm_pick(cleaned, {"answer": "", at.QUESTION_CLOSED_KEY: True, "picks": "Stage: Won"})
    assert seen == []
    at._record_crm_pick(cleaned, {"answer": "Stage: Won"})
    assert len(seen) == 1


# ── 8: a bare stop ───────────────────────────────────────────────────────────

def test_a_bare_stop_is_never_an_answer():
    d = steer.route_turn(author_kind="human", text="Stop!", run_active=True)
    assert d.route is steer.Route.ABORT
    d = steer.route_turn(author_kind="human", text="stop at the office", run_active=True)
    assert d.route is steer.Route.STEER


# ── 9: picks only from the run's member ──────────────────────────────────────

@pytest.mark.parametrize(("run_actor", "kept"), [
    ("jane@acme.test", True), ("ravi@acme.test", False), (None, False)])
def test_picks_from_another_member_are_dropped(monkeypatch, run_actor, kept):
    from orchestrator import stream_relay

    from gateway.routes import agent as agent_routes

    sent: list[dict] = []

    async def _send(thread_id, author, text, **kw):
        sent.append(kw)
        return {"id": "s1", "delivered": True}

    async def _floor(*_a, **_k):
        return None

    async def _actor(*_a, **_k):
        return run_actor

    monkeypatch.setattr(steer, "send_steer", _send)
    monkeypatch.setattr(stream_relay, "get_run_floor", _floor)
    monkeypatch.setattr(stream_relay, "get_run_actor", _actor)
    picks = {"request_id": "a" * 32, "answer": "Address: Office"}
    req = agent_routes.AgentRunRequest(
        agent="projects-assistant", thread_id=THREAD,
        payload={"message": "the time is open", "card_picks": picks})
    out = asyncio.run(agent_routes._apply_turn_decision(
        steer.TurnDecision(steer.Route.STEER, "folded_into_live_run"),
        req, "projects-assistant", "jane@acme.test", None, organization_id="org-1"))
    assert out is not None and out.status_code == 202
    assert sent[0]["card_picks"] == (picks if kept else None)
    # The picks never reach the model's payload.
    assert "card_picks" not in req.payload


# ── 10: an approval card ─────────────────────────────────────────────────────

def test_an_approval_card_never_takes_picks():
    """A confirmation keeps ``close_on_steer``: a steer with picks for its id
    closes it as REVISED (falsy, nothing approved), never as an answer."""
    _clean()

    async def run():
        q: asyncio.Queue = asyncio.Queue()
        executor._active_run_queue.set(q)
        executor._stream_relay_thread_id.set(THREAD)
        task = asyncio.ensure_future(at.request_confirmation(
            "Delete the deal?", "Acme", "", close_on_steer=True))
        card = await asyncio.wait_for(q.get(), timeout=2)
        rid = card["value"]["request_id"]
        steer.buffer_guidance(THREAD, "jane", "yes do it",
                              card_picks={"request_id": rid, "answer": "APPROVE"})
        return await asyncio.wait_for(task, timeout=3)

    result = asyncio.run(run())
    assert result is at.REVISED and not result
    _clean()


# ── review of ASK-1: the asked member, the stream push, the stop words ───────

def test_a_steer_from_another_member_does_not_close_the_card(monkeypatch):
    """In a room, the card asks one member. Another member's words never
    answer it; the asked member's words do."""
    _clean()

    async def _asked(_tid):
        return "jane@x.test"

    monkeypatch.setattr(at, "_asked_member", _asked)

    async def run():
        q, task, card = await _ask_a(_questions(_ADDRESS))
        steer.buffer_guidance(THREAD, "Bob@x.test", "I think home")
        await asyncio.sleep(at._STEER_POLL_S * 3)
        assert not task.done()
        steer.buffer_guidance(THREAD, "Jane@x.test", "the office")
        return await asyncio.wait_for(task, timeout=3)

    assert asyncio.run(run()) == at.QUESTION_CLOSED_TEXT
    _clean()


def test_the_parked_close_goes_onto_the_stream(monkeypatch):
    """The detached drain does not tee the lines that the run generator
    yields, so the close must go to the stream itself, after the run start."""
    from gateway.routes import agent as route
    from orchestrator import stream_relay

    pushed: list[tuple] = []

    async def _push(tid, event, *, organization_id):
        pushed.append((tid, event, organization_id))
        return "1-0"

    monkeypatch.setattr(stream_relay, "push_event", _push)
    closes = _closes(monkeypatch, route, ["a" * 32])

    async def gen():
        assert closes == []  # nothing closes before the run starts
        yield "data: RUN_STARTED"
        assert len(pushed) == 1  # pushed after the run start, before the next
        yield "data: TEXT"

    async def run():
        return [e async for e in route._after_first_event(gen(), "jane@x.test", THREAD, "org-1")]

    assert asyncio.run(run()) == ["data: RUN_STARTED", "data: TEXT"]
    assert closes == [("org-1", THREAD, "jane@x.test")]
    assert pushed == [(THREAD, at.question_resolved_event("a" * 32, at.QUESTION_CLOSED_BY_MESSAGE),
                       "org-1")]


def _closes(monkeypatch, route, closed: list[str]) -> list[tuple]:
    """Stand in for the close of the parked rows. It records each call."""
    calls: list[tuple] = []

    async def _close(organization_id, thread_id, actor):
        calls.append((organization_id, thread_id, actor))
        return closed

    monkeypatch.setattr(route, "_close_parked_questions", _close)
    return calls


def test_a_refused_start_closes_no_question(monkeypatch):
    """Review of PR 4282, P3. ``start_detached`` can refuse the run as its last
    step (another run took the thread). The generator then never runs, so the
    member's parked card stays open.

    Mutation caught: the close goes back before the start of the run."""
    import inspect

    from gateway.routes import agent as route

    closes = _closes(monkeypatch, route, ["a" * 32])

    async def gen():
        yield "data: RUN_STARTED"

    async def run():
        agen = route._after_first_event(gen(), "jane@x.test", THREAD, "org-1")
        await agen.aclose()  # the refusal: the run never started

    asyncio.run(run())
    assert closes == []
    # The one caller is the wrapper, which closes after the first event.
    assert inspect.getsource(route).count("await _close_parked_questions(") == 1


def test_the_client_stop_words_equal_the_server_stop_words():
    """`typedAnswer.ts` BARE_STOPS holds a copy of `steer._BARE_STOPS`, so a
    bare stop typed at a card ends the run and never answers the card."""
    import pathlib
    import re

    src = (pathlib.Path(__file__).resolve().parents[2] / "workbench" / "control_plane"
           / "src" / "lib" / "typedAnswer.ts").read_text(encoding="utf-8")
    body = re.search(r"BARE_STOPS: ReadonlySet<string> = new Set\(\[(.*?)\]\)", src, re.S)
    assert body
    assert set(re.findall(r'"([^"]+)"', body.group(1))) == set(steer._BARE_STOPS)


def test_the_owners_card_of_four_questions_takes_typed_words_under_each_header():
    """The owner's card of 2026-12-10 07:27 UTC (task 5887): 4 questions, 3
    with one pick and 1 with several, and the model asked for no text box.
    Each question draws its own text box, and the words typed for one
    question reach the model under its header."""
    _clean()
    single = [{"header": h, "question": f"{h}?", "allowFreeformInput": False,
               "options": [{"label": "A"}, {"label": "B"}]}
              for h in ("Audience", "Tone", "Length")]
    several = {"header": "Topics", "question": "Which topics?", "multiSelect": True,
               "allowFreeformInput": False,
               "options": [{"label": "Prices"}, {"label": "Dates"}]}
    answer = ("[Audience]\nSelected: A\n\n[Tone]\nSelected: B\n\n[Length]\nSelected: A"
              "\n\n[Topics]\nThe new office hours")

    async def run():
        _q, task, card = await _ask_a(_questions(*single, several))
        rid = card["value"]["request_id"]
        assert executor.resolve_user_input(
            rid, answer, True, thread_id=executor._pending_user_input.owner_of(rid))
        return card, await asyncio.wait_for(task, timeout=3)

    card, result = asyncio.run(run())
    qs = card["value"]["questions"]
    assert [q["header"] for q in qs] == ["Audience", "Tone", "Length", "Topics"]
    assert all(q["allowFreeformInput"] is True for q in qs)
    assert qs[3]["multiSelect"] is True
    assert "[Topics]\nThe new office hours" in result
    _clean()
