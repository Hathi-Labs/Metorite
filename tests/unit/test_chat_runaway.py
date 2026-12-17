"""Task 6367: the hand-off guard, the step limit and the spend limit of one answer.

Live eval, task 6364: one chat turn made about 13 sub-runs and 73 model calls.
Three flags, each dark by default, and only Aroh turns them on.

1. ``CHAT_HANDOFF_GUARD_ORGS``: the streaming seam asks the cycle and depth
   rule, the chain starts at the root agent, and the depth counts the first
   hop. ``call_agent`` does not get a second check.
2. ``CHAT_STEP_LIMIT_ORGS``: after ``CHAT_STEP_LIMIT`` model requests of one
   answer, each next request goes out with ``tool_choice`` "none", and a tool
   call that still comes does not run.
3. ``CHAT_SPEND_LIMIT_ORGS``: the same at ``CHAT_SPEND_LIMIT_USD``.

Off, each path is as before: the same refusal text, the same chain, the same
call arguments and no middleware.
"""
from __future__ import annotations

import asyncio
import inspect
import json
from collections.abc import AsyncIterable
from typing import Any

import pytest
from acb_llm import budget_stop
from acb_skills import agent_tools as at
from agent_framework import (
    Agent,
    BaseChatClient,
    ChatMiddlewareLayer,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationLayer,
    Message,
)
from orchestrator import _tool_injection, answer_limits, executor

ORG = "org-runaway-6367"


@pytest.fixture
def settings():
    from acb_common import get_settings

    return get_settings()


@pytest.fixture
def guard_on(monkeypatch, settings):
    monkeypatch.setattr(settings, "chat_handoff_guard_orgs", "*")


@pytest.fixture
def guard_off(monkeypatch, settings):
    monkeypatch.setattr(settings, "chat_handoff_guard_orgs", "")


@pytest.fixture
def root_orchestrator():
    """The run binding of the member's own turn with the main assistant."""
    from acb_common import bind_run_context, run_context_scope

    with run_context_scope():
        bind_run_context(agent="orchestrator")
        yield


def _seam(body: Any) -> Any:
    """The guard of the streaming seam around *body*, as the executor wraps it."""
    return executor._handoff_guarded(body)


# ── 1. The hand-off guard ────────────────────────────────────────────────────


def test_the_streaming_seam_carries_the_guard():
    src = inspect.getsource(executor._run_sub_agent_streaming)
    assert src.lstrip().startswith("@_handoff_guarded\n")
    assert executor._run_sub_agent_streaming.__wrapped__.__name__ == "_run_sub_agent_streaming"


async def test_a_specialist_cannot_call_the_orchestrator(guard_on, root_orchestrator):
    seen: dict[str, Any] = {}

    async def email_body(agent_name, message, run_id, queue=None, model=None):
        seen["chain"] = at._delegation_chain.get()
        seen["answer"] = await at.call_agent("orchestrator", "check again")
        return "done"

    out = await _seam(email_body)("email", "read mail", "r1", None, model=None)
    assert out == "done"
    assert seen["chain"] == ("orchestrator", "email")
    assert seen["answer"].startswith("Delegation refused: cycle detected (orchestrator → email → orchestrator)")
    assert at._delegation_chain.get() == (), "the root run keeps an empty chain"


async def test_the_literal_orchestrator_is_refused_under_another_root(guard_on):
    from acb_common import bind_run_context, run_context_scope

    with run_context_scope():
        bind_run_context(agent="email")
        refusal = at._delegation_refusal("orchestrator")
    assert refusal is not None and "cycle detected" in refusal


async def test_the_depth_counts_the_first_hop(guard_on, root_orchestrator):
    ran: list[str] = []

    def body(nxt: str | None):
        async def _run(agent_name, message, run_id, queue=None, model=None):
            ran.append(agent_name)
            if nxt is None:
                return "leaf"
            return await executor._handoff_guarded(body(None if nxt == "c" else "c"))(
                nxt, "go", "r", None, model=None)
        return _run

    # root → a is hop 1, a → b is hop 2, b → c is hop 3 and is refused.
    out = await _seam(body("b"))("a", "go", "r", None, model=None)
    assert ran == ["a", "b"]
    assert out.startswith("Delegation refused: max delegation depth 2 reached")
    assert "(chain: orchestrator → a → b)" in out
    assert at._delegation_chain.get() == ()


async def test_call_agent_is_not_checked_twice(guard_on, root_orchestrator, monkeypatch):
    seen: dict[str, Any] = {}

    async def body(agent_name, message, run_id, queue=None, model=None):
        seen["chain"] = at._delegation_chain.get()
        return "answer"

    monkeypatch.setattr(executor, "_run_sub_agent_streaming", _seam(body))
    monkeypatch.setattr(at, "_pack_refusal", lambda *a, **k: None)
    monkeypatch.setattr(at, "_worker_refusal", lambda *a, **k: None)

    async def _not_marked() -> bool:
        return False

    monkeypatch.setattr(at, "_session_marked", _not_marked)
    token = executor._active_run_queue.set(asyncio.Queue())
    try:
        out = await at.call_agent("crm-assistant", "find the deal")
    finally:
        executor._active_run_queue.reset(token)
    assert out == "answer", "the seam saw chain_recorded and did not refuse"
    assert seen["chain"] == ("orchestrator", "crm-assistant")


def test_flag_off_the_refusal_is_as_before(guard_off, root_orchestrator):
    assert at._delegation_refusal("orchestrator") is None
    assert at._delegation_refusal("agent-a") is None
    tok = at._delegation_chain.set(("agent-a",))
    try:
        assert at._delegation_refusal("agent-a") == (
            "Delegation refused: cycle detected (agent-a → agent-a). "
            "'agent-a' is already an ancestor of this run — answer "
            "with the information you already have instead of delegating.")
        assert at._delegation_refusal("agent-b") is None
        assert at._chain_with("agent-b") == ("agent-a", "agent-b")
    finally:
        at._delegation_chain.reset(tok)
    tok = at._delegation_chain.set(("agent-a", "agent-b"))
    try:
        assert at._delegation_refusal("agent-c") == (
            "Delegation refused: max delegation depth 2 reached "
            "(chain: agent-a → agent-b). Complete this "
            "sub-task yourself with your own tools.")
    finally:
        at._delegation_chain.reset(tok)
    assert at._chain_with("x") == ("x",)
    assert at._recorded_kw() == {}
    assert at.handoff_enter("x") is None


class _Rec:
    def __init__(self) -> None:
        self.lines: list[tuple[str, dict[str, Any]]] = []

    def info(self, event: str, **kw: Any) -> None:
        self.lines.append((event, kw))


@pytest.fixture
def log_rec(monkeypatch):
    import acb_common

    rec = _Rec()
    monkeypatch.setattr(acb_common, "get_logger", lambda *a, **k: rec)
    return rec


def test_a_guard_refusal_logs_handoff_refused(guard_on, root_orchestrator, log_rec):
    tok = at._delegation_chain.set(("orchestrator", "email"))
    try:
        assert at._delegation_refusal("orchestrator") is not None
        tok2 = at._delegation_chain.set(("orchestrator", "email", "crm"))
        try:
            assert at._delegation_refusal("projects") is not None  # depth 2 reached
        finally:
            at._delegation_chain.reset(tok2)
    finally:
        at._delegation_chain.reset(tok)
    assert log_rec.lines == [
        ("chat.handoff_refused", {"target": "orchestrator", "chain": "orchestrator → email",
                                  "depth": 1, "reason": "cycle"}),
        ("chat.handoff_refused", {"target": "projects", "chain": "orchestrator → email → crm",
                                  "depth": 2, "reason": "depth"}),
    ]


def test_flag_off_a_refusal_logs_nothing_new(guard_off, root_orchestrator, log_rec):
    tok = at._delegation_chain.set(("agent-a", "agent-b"))
    try:
        assert at._delegation_refusal("agent-a") is not None
        assert at._delegation_refusal("agent-c") is not None
    finally:
        at._delegation_chain.reset(tok)
    assert log_rec.lines == []


def test_the_refusal_log_never_raises(monkeypatch):
    import acb_common

    def _boom(*a: Any, **k: Any) -> Any:
        raise RuntimeError("no logger")

    monkeypatch.setattr(acb_common, "get_logger", _boom)
    at._log_handoff_refused("x", ("orchestrator",), "cycle")


async def test_flag_off_the_seam_asks_nothing_and_keeps_the_chain(
    guard_off, root_orchestrator, monkeypatch,
):
    asked: list[str] = []
    monkeypatch.setattr(at, "_delegation_refusal", lambda name: asked.append(name))
    seen: dict[str, Any] = {}

    async def body(*args, **kwargs):
        seen["chain"] = at._delegation_chain.get()
        seen["args"], seen["kwargs"] = args, kwargs
        return "ok"

    out = await _seam(body)("email", "read", "r1", None, model="tier-x")
    assert out == "ok" and asked == []
    assert seen["chain"] == ()
    assert seen["args"] == ("email", "read", "r1", None)
    assert seen["kwargs"] == {"model": "tier-x"}


async def test_flag_off_call_agent_passes_the_arguments_of_before(
    guard_off, root_orchestrator, monkeypatch,
):
    seen: dict[str, Any] = {}

    async def fake(agent_name, message, run_id, queue, model=None):
        seen["chain"] = at._delegation_chain.get()
        return "answer"

    monkeypatch.setattr(executor, "_run_sub_agent_streaming", fake)
    monkeypatch.setattr(at, "_pack_refusal", lambda *a, **k: None)
    monkeypatch.setattr(at, "_worker_refusal", lambda *a, **k: None)

    async def _not_marked() -> bool:
        return False

    monkeypatch.setattr(at, "_session_marked", _not_marked)
    token = executor._active_run_queue.set(asyncio.Queue())
    try:
        out = await at.call_agent("crm-assistant", "find the deal")
    finally:
        executor._active_run_queue.reset(token)
    assert out == "answer"
    assert seen["chain"] == ("crm-assistant",)


def test_the_guard_reads_the_bound_org(monkeypatch, settings):
    from acb_common.settings import Settings

    assert Settings.model_fields["chat_handoff_guard_orgs"].default == ""
    monkeypatch.setattr(settings, "chat_handoff_guard_orgs", f"x, {ORG.upper()}")
    assert at.handoff_guard_on(ORG)
    assert not at.handoff_guard_on("org-other")
    monkeypatch.setattr(settings, "chat_handoff_guard_orgs", "")
    assert not at.handoff_guard_on(ORG)


# ── 2. The step limit ────────────────────────────────────────────────────────


class ScriptedClient(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    """Answers each request from a step: ``("calls", [(name, args)])``,
    ``("text", words)`` or ``("cost", words, usd)``. It keeps the options and
    the tool results of each request."""

    def __init__(self, script: list[Any]) -> None:
        super().__init__()
        self.script = list(script)
        self.n = 0
        self.options: list[dict[str, Any]] = []
        self.results: list[str] = []

    def _inner_get_response(self, *, messages, stream, options, **kwargs):  # type: ignore[override]
        self.n += 1
        self.options.append(dict(options or {}))
        self.results = [
            str(getattr(c, "result", ""))
            for m in messages for c in (getattr(m, "contents", None) or [])
            if getattr(c, "type", "") == "function_result"
        ]
        step = self.script.pop(0) if self.script else ("text", "end")
        usage = None
        if step[0] == "calls":
            contents = [
                Content.from_function_call(f"c{self.n}-{i}", name, arguments=json.dumps(args))
                for i, (name, args) in enumerate(step[1])
            ]
        else:
            contents = [Content.from_text(step[1])]
            if step[0] == "cost":
                usage = {"cost": step[2]}
        n = self.n
        if stream:
            async def _gen() -> AsyncIterable[ChatResponseUpdate]:
                for content in contents:
                    yield ChatResponseUpdate(contents=[content], role="assistant",
                                             response_id=f"r{n}", message_id="m")
            return self._build_response_stream(_gen())

        async def _one() -> ChatResponse:
            return ChatResponse(messages=[Message("assistant", contents)], response_id=f"r{n}",
                                usage_details=usage)
        return _one()


def _lookup(ran: list[str]):
    async def lookup(q: str) -> str:
        """Look up one thing."""
        ran.append(q)
        return f"found {q}"
    return lookup


@pytest.fixture
def steps_on(monkeypatch, settings):
    monkeypatch.setattr(settings, "chat_step_limit_orgs", "*")
    monkeypatch.setattr(settings, "chat_spend_limit_orgs", "")
    monkeypatch.setattr(settings, "chat_step_limit", 20)


@pytest.fixture
def turn():
    """A chat answer: the turn, and the count that the chat entry opens."""
    tok = budget_stop.open_turn()
    budget_stop.turn_slot("answer_limits", answer_limits.AnswerCount)
    try:
        yield tok
    finally:
        budget_stop.close_turn(tok)


def _view(agent: Agent, name: str = "probe") -> Any:
    agents: list[Any] = [agent]
    _tool_injection._apply_answer_limits(agents, name)
    assert agents[0] is not agent, "a native agent gets a per-run view"
    return agents[0]


def test_requests_1_to_20_go_as_before_and_21_closes_the_tools(steps_on, turn):
    ran: list[str] = []
    script = [("calls", [("lookup", {"q": f"q{i}"})]) for i in range(1, 21)]
    client = ScriptedClient([*script, ("calls", [("lookup", {"q": "late"})]), ("text", "Here.")])
    view = _view(Agent(client=client, name="probe", tools=[_lookup(ran)]))
    asyncio.run(view.run("go"))
    for opts in client.options[:20]:
        assert opts.get("tool_choice") != "none"
    assert client.options[20].get("tool_choice") == "none"
    assert client.options[20].get("tools"), "the tools stay in the request"
    assert ran == [f"q{i}" for i in range(1, 21)], "the late call did not run"
    assert answer_limits.STEP_STOP_TEXT in client.results
    assert answer_limits.answer_count().steps == 22


def test_two_sub_runs_add_to_one_count_and_a_new_turn_starts_at_zero(steps_on):
    tok = budget_stop.open_turn()
    assert answer_limits.open_answer_count() is not None
    try:
        a = _view(Agent(client=ScriptedClient([("calls", [("lookup", {"q": "a"})]), ("text", "A")]),
                        name="a", tools=[_lookup([])]), "a")
        b = _view(Agent(client=ScriptedClient([("text", "B")]), name="b"), "b")

        async def both() -> None:
            await asyncio.gather(a.run("one"), b.run("two"))

        asyncio.run(both())
        assert answer_limits.answer_count().steps == 3
    finally:
        budget_stop.close_turn(tok)
    assert answer_limits.answer_count() is None, "no turn, no count"
    tok = budget_stop.open_turn()
    try:
        assert answer_limits.open_answer_count().steps == 0
    finally:
        budget_stop.close_turn(tok)


def test_no_turn_counts_nothing_and_changes_nothing(steps_on, monkeypatch, settings):
    monkeypatch.setattr(settings, "chat_step_limit", 1)
    client = ScriptedClient([("calls", [("lookup", {"q": "a"})]), ("text", "A")])
    view = _view(Agent(client=client, name="probe", tools=[_lookup([])]))
    asyncio.run(view.run("go"))
    assert all(o.get("tool_choice") != "none" for o in client.options)


def test_flag_off_attaches_nothing(monkeypatch, settings):
    monkeypatch.setattr(settings, "chat_step_limit_orgs", "")
    monkeypatch.setattr(settings, "chat_spend_limit_orgs", "")
    agent = Agent(client=ScriptedClient([]), name="probe")
    agents: list[Any] = [agent]
    _tool_injection._apply_answer_limits(agents, "probe")
    assert agents == [agent] and agents[0] is agent


def test_the_limits_read_their_settings(monkeypatch, settings):
    from acb_common.settings import Settings

    assert Settings.model_fields["chat_step_limit_orgs"].default == ""
    assert Settings.model_fields["chat_spend_limit_orgs"].default == ""
    assert Settings.model_fields["chat_step_limit"].default == 20
    assert Settings.model_fields["chat_spend_limit_usd"].default == 0.50
    monkeypatch.setattr(settings, "chat_step_limit_orgs", ORG)
    assert answer_limits.step_limit_on(ORG) and not answer_limits.step_limit_on("org-other")
    monkeypatch.setattr(settings, "chat_step_limit", 0)
    assert answer_limits.step_limit() == 20
    monkeypatch.setattr(settings, "chat_spend_limit_usd", -1.0)
    assert answer_limits.spend_limit_usd() == 0.50


def test_the_seam_is_wired_after_the_tool_turn_budget():
    src = inspect.getsource(_tool_injection._inject_agent_tools)
    tail = src.split("    _apply_tool_turn_budget(agents)\n", 1)[1]
    assert tail.index("_apply_answer_limits(agents, agent_name)") < tail.index(
        "_apply_progress_notice(agents)")


# ── 3. The spend limit ───────────────────────────────────────────────────────


@pytest.fixture
def spend_on(monkeypatch, settings):
    monkeypatch.setattr(settings, "chat_step_limit_orgs", "")
    monkeypatch.setattr(settings, "chat_spend_limit_orgs", "*")
    monkeypatch.setattr(settings, "chat_spend_limit_usd", 0.50)


def test_the_spend_closes_the_tools_at_the_limit(spend_on, turn):
    client = ScriptedClient([("cost", "one", 0.3), ("cost", "two", 0.3), ("text", "three")])
    view = _view(Agent(client=client, name="probe"))

    async def three() -> None:
        for word in ("a", "b", "c"):
            await view.run(word)

    asyncio.run(three())
    assert [o.get("tool_choice") == "none" for o in client.options] == [False, False, True]
    assert answer_limits.answer_count().usd == pytest.approx(0.6)


def test_usage_tokens_are_priced_and_an_unknown_model_adds_nothing():
    priced = ChatResponse(messages=[], model="gpt-4o",
                          usage_details={"input_token_count": 1000, "output_token_count": 100})
    usd = answer_limits.usd_of(priced)
    assert usd is not None and usd > 0
    unknown = ChatResponse(messages=[], model="no-such-model-6367",
                           usage_details={"input_token_count": 1000, "output_token_count": 100})
    assert answer_limits.usd_of(unknown) is None
    assert answer_limits.usd_of(ChatResponse(messages=[])) is None


def test_a_bare_vertex_gemini_name_gets_the_vertex_price():
    """Review P1: Vertex names the served model with no prefix."""
    from acb_llm.client import token_cost_usd

    usage = {"input_token_count": 100_000, "output_token_count": 10_000}
    for name in ("gemini-4-hydrogen", "gemini-4-argon"):
        out = answer_limits.usd_of(ChatResponse(messages=[], model=name, usage_details=usage),
                                   "tier-balanced")
        assert out == pytest.approx(token_cost_usd(f"vertex_ai/{name}", 100_000, 10_000))


def test_a_bare_deepseek_name_gets_a_price(monkeypatch):
    """Review P1 round 2: litellm names a DeepSeek reply "deepseek-chat"."""
    from acb_llm import context as llm_context
    from acb_llm.client import token_cost_usd

    usage = {"input_token_count": 100_000, "output_token_count": 10_000}
    want = token_cost_usd("deepseek/deepseek-chat", 100_000, 10_000)
    out = answer_limits.usd_of(ChatResponse(messages=[], model="deepseek-chat", usage_details=usage), "")
    assert out == pytest.approx(want)

    # A tier alias that resolves to the same model prices it too.
    real = llm_context.resolve_underlying_model
    monkeypatch.setattr(llm_context, "resolve_underlying_model",
                        lambda m: "deepseek/deepseek-chat" if m == "tier-x" else real(m))
    monkeypatch.setattr(answer_limits, "_BARE_FAMILIES", ())
    out = answer_limits.usd_of(ChatResponse(messages=[], model="deepseek-chat", usage_details=usage), "tier-x")
    assert out == pytest.approx(want)
    # A tier alias of another model does not.
    assert answer_limits.usd_of(
        ChatResponse(messages=[], model="deepseek-chat", usage_details=usage), "gpt-4o") is None


def test_an_unpriced_served_name_does_not_take_the_run_model_price():
    """Review P1: the tier alias resolves to another vendor's price."""
    usage = {"input_token_count": 1000, "output_token_count": 100}
    named = ChatResponse(messages=[], model="no-such-model-6367", usage_details=usage)
    assert answer_limits.usd_of(named, "gpt-4o") is None
    nameless = ChatResponse(messages=[], usage_details=usage)
    assert answer_limits.usd_of(nameless, "gpt-4o") is not None


def test_an_unpriced_answer_adds_zero(spend_on, turn):
    client = ScriptedClient([("text", "one")])
    view = _view(Agent(client=client, name="probe"))
    asyncio.run(view.run("a"))
    assert answer_limits.answer_count().usd == 0.0
    assert "chat.spend_unpriced" in answer_limits.answer_count().logged


def test_the_stream_hook_adds_the_final_usage(turn):
    limits = answer_limits._Limits("probe", steps=False, spend=True)
    count = answer_limits.answer_count()
    hook = answer_limits.AnswerLimitChat(limits)._stream_hook(count)
    response = ChatResponse(messages=[], usage_details={"cost": 0.2})
    assert hook(response) is response
    assert count.usd == pytest.approx(0.2)


# ── 4. Only a chat answer has a count (review P2-1) ──────────────────────────


def test_a_top_level_batch_run_with_many_requests_is_not_limited(steps_on):
    """A workflow node or /agents/<name>/run opens a turn but no count."""
    tok = budget_stop.open_turn()
    try:
        ran: list[str] = []
        script = [("calls", [("lookup", {"q": f"q{i}"})]) for i in range(1, 25)]
        client = ScriptedClient([*script, ("text", "Done.")])
        view = _view(Agent(client=client, name="probe", tools=[_lookup(ran)]))
        asyncio.run(view.run("go"))
        assert len(client.options) == 25
        assert all(o.get("tool_choice") != "none" for o in client.options)
        assert ran == [f"q{i}" for i in range(1, 25)]
        assert answer_limits.answer_count() is None
    finally:
        budget_stop.close_turn(tok)


def test_the_count_opens_only_with_a_limit_flag(monkeypatch, settings):
    monkeypatch.setattr(settings, "chat_step_limit_orgs", "")
    monkeypatch.setattr(settings, "chat_spend_limit_orgs", "")
    tok = budget_stop.open_turn()
    try:
        assert answer_limits.open_answer_count(ORG) is None
        assert answer_limits.answer_count() is None
        monkeypatch.setattr(settings, "chat_spend_limit_orgs", ORG)
        assert answer_limits.open_answer_count("org-other") is None
        assert answer_limits.open_answer_count(ORG) is answer_limits.answer_count()
    finally:
        budget_stop.close_turn(tok)


async def _inner_count(*_a: Any, **_k: Any) -> dict[str, Any]:
    return {"count": answer_limits.answer_count()}


@pytest.mark.parametrize(("mode", "counted"), [("chat", True), ("sub_task", False), (None, False)])
async def test_run_agent_opens_the_count_only_for_a_top_level_chat(
    steps_on, monkeypatch, mode, counted,
):
    monkeypatch.setattr(executor, "_run_agent_inner", _inner_count)
    payload = {"message": "hi"} if mode is None else {"message": "hi", "mode": mode}
    out = await executor.run_agent("probe", payload, run_id="r-6367", organization_id=ORG)
    assert (out["count"] is not None) is counted
    assert answer_limits.answer_count() is None, "the count ends with the turn"


async def test_a_sub_run_in_a_chat_turn_joins_the_chat_count(steps_on, monkeypatch):
    monkeypatch.setattr(executor, "_run_agent_inner", _inner_count)
    tok = budget_stop.open_turn()
    try:
        chat = answer_limits.open_answer_count(ORG)
        for mode in ("sub_task", "chat"):  # call_agent, and delegate_to_agent's batch path
            out = await executor.run_agent("probe", {"message": "x", "mode": mode},
                                           run_id="r-sub", organization_id=ORG)
            assert out["count"] is chat
    finally:
        budget_stop.close_turn(tok)


def test_both_chat_entries_open_the_count():
    stream = inspect.getsource(executor.run_agent_stream)
    assert "if _budget_turn.opened:\n        _open_answer_count(organization_id)" in stream
    batch = inspect.getsource(executor.run_agent)
    assert 'event_payload.get("mode") == "chat"' in batch
    assert "_open_answer_count(organization_id)" in batch


# ── 5. Cached tokens (review P2-2) ───────────────────────────────────────────


def test_cached_input_tokens_are_priced_at_the_cache_read_rate():
    def usd(**usage: int) -> float:
        out = answer_limits.usd_of(ChatResponse(messages=[], model="gpt-4o", usage_details=usage))
        assert out is not None
        return out

    full = usd(input_token_count=1000, output_token_count=0)
    cached = usd(input_token_count=1000, output_token_count=0, cache_read_input_token_count=800)
    assert cached < full
    # gpt-4o: 200 tokens at the input rate and 800 at the cache-read rate (half).
    assert cached == pytest.approx(full * (200 + 800 * 0.5) / 1000)
    # A cache count above the input count is never priced twice.
    capped = usd(input_token_count=100, output_token_count=0, cache_read_input_token_count=500)
    assert capped == pytest.approx(full * 100 * 0.5 / 1000)
