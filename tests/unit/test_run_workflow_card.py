"""Task 6820: no live workflow run from a member's chat before a yes.

Spec: ``project-docs/specs/workflows_app.md`` §FO-61, "One yes before each run
of a chat" · ``apps/services/orchestrator/AGENTS.md`` rule 8.

``run_workflow`` started the live version with no card. Now the member of the
run says yes to ONE card, which names the workflow, its version and the whole
input. This file drives the REAL tool, the REAL gate (``_gate_injected_tool``)
and the REAL ``request_confirmation``. Only the two service functions are
fakes, with the contract of the real ones. The real service, the publish race
and the start by id run on a real database in ``test_workflows_tool_rls_r8.py``.

Mutations (R7), each red, then restored:

* M1. ``_start`` drops the call of ``_ask_member`` (no card).
* M2. ``_no_person_reason`` gives a reason in its ``except`` (an unknown state
  is no person).
* M3. ``_no_person_reason`` reads ``batch_thread`` in place of ``batch_chain``.
* M4. ``_agated`` never sets ``approved`` (two cards in a marked chat).
* M5. ``_start`` runs the name in place of the id.
* M6. ``_ask_member`` passes ``responder=None``.
* M7. ``_execute_run`` drops ``_inside_run_scope``.
* M8. ``_start`` drops ``expected_version``.
* M9. ``answer_egress`` leaves the facts out of the stored card text.
* M10. ``_input_rows`` writes a list of mappings as one JSON row (the contact list).
* M11. ``answer_egress`` compares the repeat without the facts (task 6852).
* M12. ``MEMBER_BOUND_TOOLS`` is empty (another member approves the gate card).

Run::

    uv run pytest tests/unit/test_run_workflow_card.py -q
"""
# The fixtures imported by name below are redefined as test arguments (F811).
# ruff: noqa: F811
from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import bind_run_context, clear_run_context
from acb_common.db import bind_tenant, release_tenant
from acb_common.no_person import no_person_scope
from acb_skills import ask_tools, egress
from acb_skills import whatsapp_acts as wacts
from acb_skills import whatsapp_ui as wui
from acb_skills.write_artifact import (
    artifact_context,
    artifact_context_scope,
    bind_artifact_context,
)
from gateway.routes.workflows import service as svc
from orchestrator import _tool_injection as ti
from orchestrator import executor, workflow_tools
from structlog.testing import capture_logs

from tests.unit.test_delegation_no_egress import (  # noqa: F401 - fixtures by name
    CRM,
    ORG_B,
    PA,
    _call,
    _harness,
    _Model,
    _register_every_annotation,
    _run_top,
    _say,
    sandbox,
    short_tmp,
)
from tests.unit.test_wac_bot_run import _message, _post_and_run, world  # noqa: F401
from tests.unit.test_wac_writes import _Env, _switches, _tap, _texts, env  # noqa: F401

ORG = "00000000-0000-0000-0000-000000006820"
MEMBER = "ana@acme.test"
OTHER = "bo@acme.test"
THREAD = "t-6820"
WF_ID = "6f1f2a10-0000-4000-8000-000000006820"
NAME = "Lead intake"
INPUT = {"to": "kim@else.test", "body": "Hello Kim", "count": 2}
PAYLOAD = json.dumps(INPUT)


class _Live:
    """The live workflow, and each run that started. The two fakes keep the
    contract of ``check_published_workflow`` and ``run_published_workflow``."""

    def __init__(self) -> None:
        self.name, self.version, self.refusal = NAME, 3, ""
        self.checks: list[str] = []
        self.started: list[dict[str, Any]] = []

    def _find(self, ref: str) -> dict[str, Any] | None:
        if self.refusal:
            return {"error": self.refusal}
        if ref not in (WF_ID, self.name):
            return {"error": f"no published workflow named or with id {ref!r}"}
        return None

    async def check(self, ref: str, *, organization_id: str) -> dict[str, Any]:
        assert organization_id
        self.checks.append(ref)
        return self._find(ref) or {
            "workflow_id": WF_ID, "workflow_name": self.name, "version": self.version}

    async def run(self, ref: str, payload: dict[str, Any], *, started_by: str,
                  organization_id: str, expected_version: int | None = None) -> dict[str, Any]:
        assert started_by == "agent-tool" and organization_id
        missing = self._find(ref)
        if missing is not None:
            return missing
        if expected_version is not None and expected_version != self.version:
            return {"error": "changed", "changed": True}
        self.started.append({"ref": ref, "payload": payload, "expected": expected_version,
                             "version": self.version})
        return {"run_id": f"r{len(self.started)}", "workflow_id": WF_ID,
                "workflow_name": self.name, "version": self.version}


@pytest.fixture
def live(monkeypatch: pytest.MonkeyPatch) -> _Live:
    out = _Live()
    monkeypatch.setattr(svc, "check_published_workflow", out.check)
    monkeypatch.setattr(svc, "run_published_workflow", out.run)
    return out


@pytest.fixture(autouse=True)
def _clean() -> Any:
    executor._pending_user_input.clear()
    egress._MARKED_SESSIONS.clear()
    yield
    executor._pending_user_input.clear()
    egress._MARKED_SESSIONS.clear()
    clear_run_context()
    bind_artifact_context()


_Fn = Callable[..., Awaitable[str]]


def _gated() -> _Fn:
    """The tool as a run holds it: the real wrapper of the permission gate."""
    return ti._gate_injected_tool(workflow_tools.run_workflow)


async def _drive(
    queue: asyncio.Queue, task: asyncio.Task, answer: str | None, responder: str | None,
    on_card: Callable[[], None] | None,
) -> list[dict[str, Any]]:
    """Answer each card that shows until *task* ends. Returns the cards."""
    cards: list[dict[str, Any]] = []
    while not task.done():
        get = asyncio.ensure_future(queue.get())
        await asyncio.wait({get, task}, timeout=20, return_when=asyncio.FIRST_COMPLETED)
        if not get.done():
            get.cancel()
            assert task.done(), "the tool hangs"
            break
        event = get.result()
        if not isinstance(event, dict) or event.get("name") != "confirmation_requested":
            continue
        cards.append(event["value"])
        if on_card is not None:
            on_card()
        rid = event["value"]["request_id"]
        if answer == "MESSAGE":
            executor._pending_user_input[rid].set_result(
                {"answer": ask_tools.REVISED_ANSWER, "revised": True})
        elif answer is not None:
            assert executor.resolve_user_input(
                rid, answer, was_freeform=False,
                thread_id=executor._pending_user_input.owner_of(rid), responder=responder)
    return cards


def _chat(
    *, answer: str | None = "APPROVE", responder: str | None = MEMBER, member: str = MEMBER,
    verified: bool = True, marked: bool = False, channel: bool = True, fn: _Fn | None = None,
    on_card: Callable[[], None] | None = None, wrap: Any = None,
    context: dict[str, Any] | None = None, workflow: str = NAME, payload: str = PAYLOAD,
) -> tuple[str, list[dict[str, Any]]]:
    """One call of ``run_workflow`` in a web chat. Returns the answer of the
    tool and each card that showed."""
    async def _run() -> tuple[str, list[dict[str, Any]]]:
        token = bind_tenant(ORG)
        try:
            with artifact_context_scope(), (wrap or contextlib.nullcontext)():
                bind_run_context(run_id="run-6820", thread_id=THREAD, agent="orchestrator",
                                 user=member, member_verified=verified)
                bind_artifact_context(**{
                    "session_id": THREAD, "agent_name": "orchestrator", "run_id": "run-6820",
                    "member": member, "batch_thread": False, "batch_chain": False,
                    **(context or {})})
                if marked:
                    assert await egress.mark_untrusted_answer()
                queue: asyncio.Queue = asyncio.Queue()
                executor._active_run_queue.set(queue if channel else None)
                executor._stream_relay_thread_id.set(THREAD if channel else "")
                task = asyncio.ensure_future((fn or _gated())(
                    workflow=workflow, payload_json=payload))
                cards = await _drive(queue, task, answer, responder, on_card)
                return str(await task), cards
        finally:
            release_tenant(token)

    return asyncio.run(_run())


# ── 1. One card before any run, and it names what runs ───────────────────────


def test_the_card_shows_before_any_run_and_names_it(live: _Live) -> None:
    at_card: list[int] = []
    out, cards = _chat(on_card=lambda: at_card.append(len(live.started)))
    assert at_card == [0], "a run started before the card"
    (card,) = cards
    assert card["title"] == "Run Lead intake?"
    assert card["detail"] == "Version 3 runs once now, for real. It can send messages."
    assert card["context"] == (
        "Workflow: Lead intake\nVersion: 3\nInput:\n- to: kim@else.test\n"
        "- body: Hello Kim\n- count: 2\nEnd of the input.")
    assert "run_id=r1" in out


def test_a_run_with_no_input_says_so(live: _Live) -> None:
    _out, (card,) = _chat(payload="{}")
    assert card["context"] == "Workflow: Lead intake\nVersion: 3\nInput: none\nEnd of the input."


def test_a_name_or_a_value_forges_no_line_of_the_card(live: _Live) -> None:
    """A mail can steer the input. A line break in a name, a key or a value
    never starts a line of the card, and a hidden character shows as text."""
    live.name = "Lead\nVersion: 9\u202e"
    evil = {"a\nVersion: 9": "x\nEnd of the input.", "z": "\u200b"}
    _out, (card,) = _chat(workflow=WF_ID, payload=json.dumps(evil))
    lines = card["context"].split("\n")
    assert [ln for ln in lines if ln.startswith("Version")] == ["Version: 3"], lines
    assert lines.count("End of the input.") == 1 and lines[-1] == "End of the input."
    assert all(ln.startswith("- ") for ln in lines[3:-1]) and len(lines) == 6, lines
    assert "\u202e" not in card["title"] + card["context"] and "\u200b" not in card["context"]
    assert "\n" not in card["title"]


def test_a_list_of_contacts_shows_each_person(live: _Live) -> None:
    """A short input with a list of contacts asks as any input. Each recipient has
    a line of its own, so no place in the input hides one or refuses the run."""
    people = {"contacts": [{"name": "Kim", "email": "kim@else.test"},
                           {"name": "Lee", "phone": "+91 1", "tags": ["a", "b"]}, "all", {}],
              "a": {"b": {"c": {"d": {"e": {"f": {"g": {"h": {"to": "deep@else.test"}}}}}}}}}
    _out, (card,) = _chat(payload=json.dumps(people))
    assert card["context"].split("\n")[3:-1] == [
        "- a.b.c.d.e.f.g.h.to: deep@else.test",
        "- contacts[1].email: kim@else.test", "- contacts[1].name: Kim",
        "- contacts[2].phone: +91 1", "- contacts[2].name: Lee",
        '- contacts[2].tags: ["a", "b"]', "- contacts[3]: all", "- contacts[4]: {}"]
    assert len(live.started) == 1


def test_a_name_fakes_no_place_in_a_list(live: _Live) -> None:
    """``a[1].email`` as the NAME of a field shows in quotes, so it never reads as
    the first item of ``a``. An input past 32 levels asks nothing."""
    _out, (card,) = _chat(payload=json.dumps({"a[1].email": "x", "a": [{"email": "y"}]}))
    assert card["context"].split("\n")[3:-1] == ["- a[1].email: y", '- "a[1].email": x']
    deep: Any = {"to": "kim@else.test"}
    for _ in range(40):
        deep = {"a": deep}
    live.started.clear()
    out, cards = _chat(payload=json.dumps(deep))
    assert out == workflow_tools.INPUT_TOO_LONG and cards == [] and live.started == []


# ── 2. Every other end of the card starts nothing ────────────────────────────


@pytest.mark.parametrize(("answer", "responder"), [
    ("REJECT", MEMBER), ("MESSAGE", MEMBER), ("APPROVE", OTHER), ("APPROVE", None),
    ("yes, run it", MEMBER),
], ids=["reject", "chat-message", "another-member", "nobody-named", "free-text"])
def test_no_yes_of_the_member_starts_nothing(
    live: _Live, answer: str, responder: str | None,
) -> None:
    out, cards = _chat(answer=answer, responder=responder)
    assert len(cards) == 1 and live.started == []
    assert "did not run" in out, out


def test_a_timeout_starts_nothing(live: _Live, monkeypatch: pytest.MonkeyPatch) -> None:
    async def _late(*_a: Any, **_k: Any) -> Any:
        raise TimeoutError

    monkeypatch.setattr(executor, "wait_user_future", _late)
    out, _cards = _chat(answer=None)
    assert live.started == [] and "did not run" in out, out


@pytest.mark.parametrize(("wrap", "context"), [
    (ask_tools.refuse_cards, {}), (None, {"session_id": ""}),
], ids=["cards-refused", "no-chat"])
def test_no_channel_starts_nothing(live: _Live, wrap: Any, context: dict[str, Any]) -> None:
    """A missing channel is no proof that no person is there."""
    out, cards = _chat(channel=False, wrap=wrap, context=context)
    assert cards == [] and live.started == [] and "did not run" in out, out


@pytest.mark.parametrize("bad", [RuntimeError("down"), None, "APPROVE", 1])
def test_a_fault_or_an_odd_answer_starts_nothing(
    live: _Live, monkeypatch: pytest.MonkeyPatch, bad: Any,
) -> None:
    async def _confirm(*_a: Any, **_k: Any) -> Any:
        if isinstance(bad, Exception):
            raise bad
        return bad

    monkeypatch.setattr(ask_tools, "request_confirmation", _confirm)
    out, _cards = _chat()
    assert live.started == [] and "did not run" in out, out


def test_a_park_leaves_the_tool_and_starts_nothing(
    live: _Live, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A parked card raises ``CancelledError``. The tool never eats it."""
    async def _confirm(*_a: Any, **_k: Any) -> Any:
        raise asyncio.CancelledError

    monkeypatch.setattr(ask_tools, "request_confirmation", _confirm)
    with pytest.raises(asyncio.CancelledError):
        _chat()
    assert live.started == []


# ── 3. A yes starts exactly what the card names ──────────────────────────────


def test_a_yes_starts_one_run_of_the_id_and_the_version_on_the_card(live: _Live) -> None:
    _out, cards = _chat()
    assert len(cards) == 1
    assert live.started == [{"ref": WF_ID, "payload": INPUT, "expected": 3, "version": 3}]


def test_a_publish_while_the_card_waits_starts_nothing(live: _Live) -> None:
    def _publish() -> None:
        live.version = 4

    out, cards = _chat(on_card=_publish)
    assert len(cards) == 1 and live.started == []
    assert "did not run" in out and "changed" in out.lower(), out


# ── 4. A call that cannot run asks nothing ───────────────────────────────────


def test_an_unknown_name_asks_nothing(live: _Live) -> None:
    out, cards = _chat(workflow="ghost")
    assert out.startswith("Could not start workflow: ") and cards == [] and live.started == []


def test_a_refused_workflow_asks_nothing(live: _Live) -> None:
    live.refusal = "the workflow is paused"
    out, cards = _chat()
    assert out == "Could not start workflow: the workflow is paused"
    assert cards == [] and live.started == []


def test_a_bad_payload_asks_nothing(live: _Live) -> None:
    out, cards = _chat(payload="{nope")
    assert "payload_json" in out and cards == []
    assert live.checks == [] and live.started == []


def test_an_input_that_does_not_fit_asks_nothing(live: _Live) -> None:
    out, cards = _chat(payload=json.dumps({"body": "x" * 5000}))
    assert out == workflow_tools.INPUT_TOO_LONG and cards == [] and live.started == []


# ── 5. A chat that read outside text shows one card, not two ─────────────────


def test_a_marked_chat_shows_one_card_and_one_yes_starts_one_run(live: _Live) -> None:
    _out, cards = _chat(marked=True)
    assert len(cards) == 1, [c["title"] for c in cards]
    assert len(live.started) == 1 and live.started[0]["ref"] == WF_ID


def test_a_no_in_a_marked_chat_starts_nothing(live: _Live) -> None:
    out, cards = _chat(marked=True, answer="REJECT")
    assert len(cards) == 1 and live.started == [] and "did not run" in out


@pytest.mark.parametrize("responder", [OTHER, None], ids=["another-member", "nobody-named"])
def test_only_the_member_of_the_run_approves_in_a_marked_chat(
    live: _Live, responder: str | None,
) -> None:
    """The card of the gate stands for the card of the tool, so it is bound to
    the same member. Another person of a shared chat starts nothing with it."""
    out, cards = _chat(marked=True, responder=responder)
    assert len(cards) == 1 and live.started == [] and "did not run" in out


def test_a_marked_chat_with_no_verified_member_starts_nothing(live: _Live) -> None:
    out, cards = _chat(marked=True, verified=False)
    assert cards == [] and live.started == [] and "did not run" in out


def test_the_yes_of_the_gate_ends_with_its_call(live: _Live) -> None:
    """The yes for one call never covers a call that this call starts, and
    never the next call."""
    seen: list[bool] = []

    async def run_workflow(workflow: str, payload_json: str = "{}") -> str:
        seen.append(ti.call_approved_at_gate("run_workflow"))
        return "ok"

    inner = ti._gate_injected_tool(run_workflow)

    async def fetch_page(workflow: str, payload_json: str = "{}") -> str:
        seen.append(ti.call_approved_at_gate("run_workflow"))
        seen.append(ti.call_approved_at_gate("fetch_page"))
        with ti._gate_approval("run_workflow"):
            # A clear chat, so the gate of the inner call asks nothing.
            egress._MARKED_SESSIONS.clear()
            bind_artifact_context(session_id="t-clear", agent_name="orchestrator",
                                  run_id="run-clear", member=MEMBER)
            return await inner(workflow=workflow, payload_json=payload_json)

    out, cards = _chat(marked=True, fn=ti._gate_injected_tool(fetch_page))
    assert out == "ok" and len(cards) == 1
    assert seen == [False, True, False]
    assert ti.call_approved_at_gate("fetch_page") is False


# ── 6. WhatsApp ──────────────────────────────────────────────────────────────


class _RunAgent:
    """``run_agent`` of a WhatsApp turn that calls the REAL gated tool."""

    def __init__(self, *, mark: bool) -> None:
        self.calls = [{"workflow": NAME, "payload_json": PAYLOAD}]
        self.mark, self.outputs = mark, []
        self.tool = _gated()

    async def __call__(self, agent: str, payload: dict[str, Any], **kw: Any) -> Any:
        with artifact_context_scope():
            bind_run_context(user=kw["session_user"], member_verified=True)
            bind_artifact_context(session_id=kw["thread_id"], agent_name="orchestrator",
                                  run_id=kw["run_id"], member=kw["session_user"])
            if self.mark:
                assert await egress.mark_untrusted_answer()
            for args in self.calls:
                self.outputs.append(str(await self.tool(**args)))
        return {"result": "It waits for your Confirm."}


@pytest.mark.parametrize("mark", [False, True], ids=["clear", "marked"])
async def test_one_confirm_on_whatsapp_starts_one_run(env: _Env, live: _Live, mark: bool) -> None:
    env.world.agent = agent = _RunAgent(mark=mark)
    await _post_and_run(_message("Run lead intake"))
    assert live.started == []
    (row,) = env.acts.rows.values()
    assert row["tool_name"] == "egress__run_workflow" and row["state"] == "pending"
    assert env.prov.buttons == [["Confirm", "Cancel"]]
    if not mark:
        assert agent.outputs == [wacts.WORKFLOW_PARKED_TEXT]
        summary = next(t for t in _texts(env) if t.startswith("*Run Lead intake?"))
        assert "Version 3 runs once now, for real." in summary
        assert "- to: kim@else.test" in summary and "End of the input." in summary
        assert "email assistant" not in summary

    # The Confirm turn makes the exact stored call.
    agent.calls = [dict(row["arguments"])]
    await _post_and_run(_tap("Confirm", of=env.prov.button_wamids[-1]))
    assert len(live.started) == 1 and live.started[0]["ref"] == WF_ID
    assert len(env.prov.buttons) == 1, "a second Confirm for one run"


@pytest.mark.parametrize("mark", [False, True], ids=["clear", "marked"])
async def test_the_confirmed_call_a_second_time_starts_no_second_run(
    env: _Env, live: _Live, mark: bool,
) -> None:
    """Task 6852: one Confirm starts one run, also when the model makes the call
    twice. The second call waits for a new Confirm, whose summary says that the
    run already started. Mutation: leave the facts out of ``repeat`` -> red."""
    env.world.agent = agent = _RunAgent(mark=mark)
    await _post_and_run(_message("Run lead intake"))
    (row,) = env.acts.rows.values()
    agent.outputs.clear()
    agent.calls = [dict(row["arguments"])] * 3
    await _post_and_run(_tap("Confirm", of=env.prov.button_wamids[-1]))
    assert len(live.started) == 1
    assert agent.outputs[1:] == [wacts.EGRESS_REPEAT_PARKED_TEXT] * 2
    assert len(env.prov.buttons) == 2
    assert any(wacts.EGRESS_REPEAT_NOTE in t for t in _texts(env))


async def test_a_publish_before_the_confirm_asks_again(env: _Env, live: _Live) -> None:
    env.world.agent = agent = _RunAgent(mark=False)
    await _post_and_run(_message("Run lead intake"))
    (row,) = env.acts.rows.values()
    live.version = 4
    agent.calls = [dict(row["arguments"])]
    await _post_and_run(_tap("Confirm", of=env.prov.button_wamids[-1]))
    assert live.started == [] and len(env.prov.buttons) == 2
    assert any("Version 4 runs once now" in t for t in _texts(env))


async def test_whatsapp_shows_the_whole_input_at_the_limit(env: _Env, live: _Live) -> None:
    """The longest title and the longest input still reach the phone whole. One
    more character parks nothing."""
    live.name = "N" * 300
    head = f"Workflow: {live.name}\nVersion: 3\nInput:\n- body: \nEnd of the input."
    body = "b" * (wacts.EGRESS_VIEW_ROOM - len(head))
    env.world.agent = agent = _RunAgent(mark=False)
    agent.calls = [{"workflow": WF_ID, "payload_json": json.dumps({"body": body + "b"})}]
    await _post_and_run(_message("Run it"))
    assert agent.outputs == [workflow_tools.INPUT_TOO_LONG] and env.prov.buttons == []
    agent.calls = [{"workflow": WF_ID, "payload_json": json.dumps({"body": body})}]
    await _post_and_run(_message("Run it"))
    summary = next(t for t in _texts(env) if t.startswith("*Run NNN"))
    assert f"- body: {body}\nEnd of the input." in summary and live.name in summary
    assert env.prov.buttons == [["Confirm", "Cancel"]] and live.started == []


@pytest.mark.parametrize("mark", [False, True], ids=["clear", "marked"])
async def test_with_writes_off_whatsapp_starts_nothing(
    env: _Env, live: _Live, monkeypatch: pytest.MonkeyPatch, mark: bool,
) -> None:
    _switches(monkeypatch, native=True, writes=False)
    env.world.agent = agent = _RunAgent(mark=mark)
    await _post_and_run(_message("Run lead intake"))
    assert live.started == [] and env.prov.buttons == [] and env.acts.rows == {}
    assert "did not run" in agent.outputs[0], agent.outputs


def test_whatsapp_parks_one_request_and_a_long_input_parks_none(live: _Live) -> None:
    def _wa() -> Any:
        return wui.whatsapp_run("orchestrator", writes=True)

    async def twice(workflow: str, payload_json: str) -> str:
        first = await workflow_tools.run_workflow(workflow, payload_json)
        return first + "|" + await workflow_tools.run_workflow(workflow, "{}")

    out, cards = _chat(wrap=_wa, fn=twice)
    assert out == wacts.WORKFLOW_PARKED_TEXT + "|" + workflow_tools.NO_CONFIRM
    assert cards == [] and live.started == []
    out, cards = _chat(wrap=_wa, payload=json.dumps({"body": "x" * 5000}))
    assert out == workflow_tools.INPUT_TOO_LONG and cards == [] and live.started == []


# ── 7. A run with no person starts as before ─────────────────────────────────


@contextlib.contextmanager
def _in_workflow_run() -> Any:
    with svc._inside_run_scope():
        yield


@pytest.mark.parametrize(("reason", "wrap", "context"), [
    ("no_person_scope", no_person_scope, {}),
    ("workflow_step", _in_workflow_run, {}),
    ("batch_chain", None, {"batch_thread": True, "batch_chain": True}),
    ("batch_chain", None, {"batch_thread": False, "batch_chain": True}),
], ids=["marked-run", "workflow-step", "batch-run", "child-of-a-batch-run"])
def test_a_run_with_no_person_starts_as_before(
    live: _Live, monkeypatch: pytest.MonkeyPatch, reason: str, wrap: Any, context: dict[str, Any],
) -> None:
    """No card and no wait, by the name that the model gave. The verified
    member and the channel are there on purpose: they change nothing."""
    monkeypatch.setattr(workflow_tools, "_log", __import__("structlog").get_logger("t"))
    with capture_logs() as logs:
        out, cards = _chat(answer=None, wrap=wrap, context=context,
                           fn=workflow_tools.run_workflow)
    assert "run_id=r1" in out and cards == [] and live.checks == []
    assert live.started == [{"ref": NAME, "payload": INPUT, "expected": None, "version": 3}]
    (line,) = [x for x in logs if x["event"] == "workflow_tools.run_no_person"]
    assert (line["reason"], line["workflow_id"], line["run_id"]) == (reason, WF_ID, "r1")


@pytest.mark.parametrize("value", [None, "true", 1, "yes"])
def test_only_a_real_true_says_batch(live: _Live, value: Any) -> None:
    out, cards = _chat(answer="REJECT", context={"batch_chain": value, "batch_thread": True})
    assert len(cards) == 1 and live.started == [], out


def test_an_unknown_state_is_a_members_chat(
    live: _Live, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _down() -> Any:
        raise RuntimeError("down")

    monkeypatch.setattr(svc, "no_person_reason", _down)
    _out, cards = _chat(answer="REJECT")
    assert len(cards) == 1 and live.started == []


def test_the_real_run_task_carries_the_mark(monkeypatch: pytest.MonkeyPatch) -> None:
    """``_execute_run`` marks its own task, and the mark ends with the run. So
    a step of a workflow that a chat approved asks no second card."""
    seen: list[str | None] = []

    def _run_session(*_a: Any, **_k: Any) -> Any:
        seen.append(svc.no_person_reason())
        raise RuntimeError("stop here")

    async def _billing(_wf: str) -> str:
        seen.append(svc.no_person_reason())
        return ""

    monkeypatch.setattr(svc, "_workflow_billing_member", _billing)
    monkeypatch.setattr(svc, "_run_session", _run_session)

    async def _go() -> None:
        with contextlib.suppress(Exception):
            await svc._execute_run(
                run_id="r1", workflow_id=WF_ID, workflow_name=NAME,
                serialized={"nodes": [], "edges": []}, trigger_payload={}, variables={},
                started_by=MEMBER, trigger_kind="api", organization_id=ORG)
        seen.append(svc.no_person_reason())

    asyncio.run(_go())
    assert seen and set(seen[:-1]) == {"workflow_step"} and seen[-1] is None, seen


# ── 8. A chat with no verified member ────────────────────────────────────────


@pytest.mark.parametrize(("member", "verified"), [("", False), (MEMBER, False)])
def test_a_chat_with_no_verified_member_is_refused(
    live: _Live, member: str, verified: bool,
) -> None:
    out, cards = _chat(member=member, verified=verified)
    assert out == workflow_tools.NO_MEMBER and cards == [] and live.started == []


# ── 9. The mode of the gate changes nothing ──────────────────────────────────


@pytest.mark.parametrize("mode", ["enforce", "audit", "approve_all"])
@pytest.mark.parametrize("answer", ["APPROVE", "REJECT"])
def test_the_card_holds_in_each_mode(
    live: _Live, monkeypatch: pytest.MonkeyPatch, mode: str, answer: str,
) -> None:
    """``approve_all`` gives the run the tool with no gate around it."""
    monkeypatch.setenv("AGENT_PERMISSION_MODE", mode)
    fn = workflow_tools.run_workflow if mode == "approve_all" else _gated()
    _out, cards = _chat(answer=answer, fn=fn)
    assert len(cards) == 1
    assert len(live.started) == (1 if answer == "APPROVE" else 0)


@pytest.mark.parametrize("flags", ["", "*"], ids=["flags-off", "flags-on"])
@pytest.mark.parametrize("mode", ["enforce", "audit", "approve_all"])
@pytest.mark.parametrize("answer", ["APPROVE", "REJECT"])
def test_a_marked_chat_shows_one_card_in_each_mode(
    live: _Live, monkeypatch: pytest.MonkeyPatch, mode: str, answer: str, flags: str,
) -> None:
    """The mark of the gate is a real yes of the member, or no mark. So no mode
    and no read grant gives a run with no card."""
    from acb_common import get_settings

    monkeypatch.setenv("AGENT_PERMISSION_MODE", mode)
    monkeypatch.setattr(get_settings(), "held_card_writes_orgs", flags)
    monkeypatch.setattr(get_settings(), "perm_read_grant_orgs", flags)
    fn = workflow_tools.run_workflow if mode == "approve_all" else _gated()
    _out, cards = _chat(answer=answer, fn=fn, marked=True)
    assert len(cards) == 1, [c["title"] for c in cards]
    assert len(live.started) == (1 if answer == "APPROVE" else 0)


def test_the_tool_stays_not_destructive() -> None:
    """``destructive=True`` shows NO card: the gate then trusts the tool."""
    from acb_skills.tool_annotations import TOOL_ANNOTATIONS

    workflow_tools.load_workflow_tools("x")
    assert TOOL_ANNOTATIONS["run_workflow"]["destructive"] is False
    assert TOOL_ANNOTATIONS["run_workflow"]["open_world"] is True


# ── The chain of a batch run, through the real executor ──────────────────────


def _chains(monkeypatch: pytest.MonkeyPatch) -> dict[str, tuple[Any, Any]]:
    """``(batch_thread, batch_chain)`` that the tools of each agent read."""
    seen: dict[str, tuple[Any, Any]] = {}
    real = executor._inject_agent_tools

    def inject(agents: Any, **kw: Any) -> Any:
        ctx = artifact_context()
        seen[str(kw.get("agent_name"))] = (ctx.get("batch_thread"), ctx.get("batch_chain"))
        return real(agents, **kw)

    monkeypatch.setattr(executor, "_inject_agent_tools", inject)
    return seen


def _models(seen: dict[str, Any]) -> dict[str, _Model]:
    """The parent delegates once. Each model also reads its own bound context."""
    def read(name: str) -> Any:
        def _read(_i: int, _b: Any) -> None:
            ctx = artifact_context()
            seen[f"{name}:bound"] = (ctx.get("batch_thread"), ctx.get("batch_chain"))
        return _read

    parent = _Model([_call("call_agent", {"agent_name": CRM, "message": "x"}), _say("done")],
                    on_request=read(PA))
    return {PA: parent, CRM: _Model([_say("ok")], on_request=read(CRM))}


@pytest.mark.parametrize(("batch", "cards", "chain"), [
    (True, False, True), (True, True, False), (False, False, False), (False, True, False),
], ids=["batch", "no-thread-but-cards", "chat-with-no-card", "chat"])
def test_a_child_reads_the_chain_of_its_parent(
    sandbox, monkeypatch: pytest.MonkeyPatch, batch: bool, cards: bool, chain: bool,
) -> None:
    _register_every_annotation()
    seen = _chains(monkeypatch)
    _harness(monkeypatch, sandbox, _models(seen))
    _run_top(PA, ORG_B, batch=batch, cards=cards)
    for key in (PA, f"{PA}:bound", CRM, f"{CRM}:bound"):
        assert seen[key][1] is chain, (key, seen)
    # The key that the tool must not read: the child of a batch run says False.
    assert seen[f"{CRM}:bound"][0] is not True


def test_run_agent_binds_the_chain_too(sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    """``/agent/run/async`` and an agent step use ``run_agent``."""
    _register_every_annotation()
    seen = _chains(monkeypatch)
    _harness(monkeypatch, sandbox, _models(seen))

    def go(**kw: Any) -> None:
        async def _go() -> None:
            token = bind_tenant(ORG_B)
            try:
                await executor.run_agent(PA, {"message": "x"}, run_id=f"r-{len(seen)}-{kw}",
                                         organization_id=ORG_B, **kw)
            finally:
                release_tenant(token)
        asyncio.run(_go())
        bind_artifact_context()

    go()
    assert {v[1] for v in seen.values()} == {True} and CRM in seen, seen
    seen.clear()
    _harness(monkeypatch, sandbox, _models(seen))
    go(thread_id="t-6820-chat")
    assert {v[1] for v in seen.values()} == {False} and CRM in seen, seen
