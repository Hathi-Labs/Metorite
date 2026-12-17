"""Task 6367 reopen: the spend limit must count a STREAMED answer.

The 3-round eval (task 6367 comment 73321436) saw three turns pass USD 0.50
on Aroh with no ``chat.spend_limit_reached`` and no ``chat.spend_unpriced``.
Every chat request of Aroh streams. These tests stream replies with a known
usage through the real MAF layers and assert that the count grows and the
limit closes the tools.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterable
from typing import Any

import pytest
from acb_llm import budget_stop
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
from orchestrator import _tool_injection, answer_limits


@pytest.fixture
def settings():
    from acb_common import get_settings

    return get_settings()


@pytest.fixture
def spend_on(monkeypatch, settings):
    monkeypatch.setattr(settings, "chat_step_limit_orgs", "")
    monkeypatch.setattr(settings, "chat_spend_limit_orgs", "*")
    monkeypatch.setattr(settings, "chat_spend_limit_usd", 0.50)


@pytest.fixture
def turn():
    tok = budget_stop.open_turn()
    budget_stop.turn_slot("answer_limits", answer_limits.AnswerCount)
    try:
        yield tok
    finally:
        budget_stop.close_turn(tok)


# Vertex usage of one request: 100k in, 10k out on gemini-4-hydrogen.
USAGE = {"input_token_count": 100_000, "output_token_count": 10_000}
MODEL = "gemini-4-hydrogen"


class StreamClient(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    """Streams each step: a tool call, or text. The last update holds usage."""

    def __init__(self, script: list[Any], *, usage_in: str = "content",
                 model: str = MODEL) -> None:
        super().__init__()
        self.model_name = model
        self.script = list(script)
        self.options: list[dict[str, Any]] = []
        self.usage_in = usage_in
        self.n = 0

    def _inner_get_response(self, *, messages, stream, options, **kwargs):  # type: ignore[override]
        self.n += 1
        self.options.append(dict(options or {}))
        step = self.script.pop(0) if self.script else ("text", "end")
        if step[0] == "calls":
            contents = [Content.from_function_call(f"c{self.n}", step[1],
                                                   arguments=json.dumps({"q": "x"}))]
        else:
            contents = [Content.from_text(step[1])]
        n = self.n
        usage_in = self.usage_in
        name = self.model_name

        if stream:
            async def _gen() -> AsyncIterable[ChatResponseUpdate]:
                for content in contents:
                    yield ChatResponseUpdate(contents=[content], role="assistant",
                                             response_id=f"r{n}", message_id=f"m{n}",
                                             model=name)
                if usage_in == "content":
                    yield ChatResponseUpdate(contents=[Content.from_usage(dict(USAGE))],
                                             role="assistant", response_id=f"r{n}",
                                             message_id=f"m{n}", model=name)
            return self._build_response_stream(_gen())

        async def _one() -> ChatResponse:
            return ChatResponse(messages=[Message("assistant", contents)], response_id=f"r{n}",
                                usage_details=dict(USAGE), model=name)
        return _one()


def _view(agent: Agent) -> Any:
    agents: list[Any] = [agent]
    _tool_injection._apply_answer_limits(agents, "probe")
    return agents[0]


async def lookup(q: str) -> str:
    """Look up one thing."""
    return f"found {q}"


def _per_request_usd() -> float:
    from acb_llm.client import token_cost_usd

    try:
        return token_cost_usd(f"vertex_ai/{MODEL}", 100_000, 10_000)
    except Exception:  # a box with the bundled map only
        return answer_limits._fallback_price(MODEL, 100_000, 10_000)


async def _drain(view: Any, text: str) -> None:
    stream = view.run(text, stream=True)
    async for _ in stream:
        pass
    await stream.get_final_response()


def test_a_streamed_tool_loop_counts_its_usd_and_closes_the_tools(spend_on, turn):
    """Each request costs about USD 0.225. The third request must go with
    tool_choice none, because the first two passed USD 0.45 and the third
    starts at 0.45 < 0.50; the FOURTH starts past 0.50."""
    per = _per_request_usd()
    assert 0.2 < per < 0.25
    client = StreamClient([("calls", "lookup")] * 5 + [("text", "done")])
    view = _view(Agent(client=client, name="probe", tools=[lookup]))
    asyncio.run(_drain(view, "go"))
    count = answer_limits.answer_count()
    assert count.usd >= 0.5, f"a streamed answer must count its USD, got {count.usd}"
    closed = [o.get("tool_choice") == "none" for o in client.options]
    assert closed[:3] == [False, False, False]
    assert closed[3] is True, closed


def test_a_streamed_answer_on_another_run_counts_too(spend_on, turn):
    """Two streamed runs of one turn share the count."""
    client = StreamClient([("text", "a"), ("text", "b"), ("text", "c")])
    view = _view(Agent(client=client, name="probe"))

    async def three() -> None:
        for word in ("a", "b", "c"):
            await _drain(view, word)

    asyncio.run(three())
    assert answer_limits.answer_count().usd == pytest.approx(3 * _per_request_usd(), rel=1e-6)


async def _iterate_only(view: Any, text: str) -> None:
    """The executor's way: it reads the updates and never asks for the final response."""
    async for _ in view.run(text, stream=True):
        pass


def test_a_stream_that_is_only_iterated_counts_its_usd(spend_on, turn):
    client = StreamClient([("calls", "lookup")] * 5 + [("text", "done")])
    view = _view(Agent(client=client, name="probe", tools=[lookup]))
    asyncio.run(_iterate_only(view, "go"))
    count = answer_limits.answer_count()
    assert count.usd >= 0.5, f"an iterated stream must count its USD, got {count.usd}"
    assert [o.get("tool_choice") == "none" for o in client.options][3] is True


# ── The served name behind an alias (the eval router, a LiteLLM proxy) ───────


@pytest.fixture
def learned():
    from acb_llm import served_family

    served_family.reset()
    yield served_family
    served_family.reset()


def test_an_alias_reply_is_priced_by_the_model_the_proxy_headers_name(learned):
    """The body names "tier-balanced". The headers named the Gemini model.
    The price is the Gemini price, not the price of this box's tier map."""
    learned.learn_from_headers({"x-litellm-model-group": "tier-balanced",
                                "x-litellm-model-name": "gemini/gemini-4-hydrogen"})
    assert learned.served_model("tier-balanced") == "gemini/gemini-4-hydrogen"
    reply = ChatResponse(messages=[], model="tier-balanced", usage_details=dict(USAGE))
    assert answer_limits.usd_of(reply, "tier-balanced") == pytest.approx(_per_request_usd())
    nameless = ChatResponse(messages=[], usage_details=dict(USAGE))
    assert answer_limits.usd_of(nameless, "tier-balanced") == pytest.approx(_per_request_usd())


def test_a_streamed_alias_answer_reaches_the_limit(spend_on, turn, learned):
    learned.learn("tier-balanced", "gemini/gemini-4-hydrogen")
    client = StreamClient([("calls", "lookup")] * 5 + [("text", "done")], model="tier-balanced")
    view = _view(Agent(client=client, name="probe", tools=[lookup]))
    asyncio.run(_iterate_only(view, "go"))
    assert answer_limits.answer_count().usd >= 0.5
    assert [o.get("tool_choice") == "none" for o in client.options][3] is True


def test_a_zero_cost_for_spent_tokens_is_not_a_price():
    zero = ChatResponse(messages=[], model="no-such-model-6367",
                        usage_details={**USAGE, "cost": 0.0})
    assert answer_limits.usd_of(zero, "") is None
    priced = ChatResponse(messages=[], model=MODEL, usage_details={**USAGE, "cost": 0.0})
    assert answer_limits.usd_of(priced, "") == pytest.approx(_per_request_usd())
    unknown = ChatResponse(messages=[], model="deepseek-v9-6367", usage_details=dict(USAGE))
    assert answer_limits.usd_of(unknown, "") is None, "0.0 under a known prefix is no price"
    empty = ChatResponse(messages=[], model=MODEL,
                         usage_details={"input_token_count": 0, "output_token_count": 0})
    assert answer_limits.usd_of(empty, "") == 0.0


# ── A box that cannot fetch the online price map (the bundled copy only) ─────


def _offline(monkeypatch) -> None:
    """litellm's bundled map has no gemini-4 model: each lookup raises."""
    from acb_llm import client as llm_client

    def _no_price(model: str, *a: Any, **k: Any) -> float:
        if "gemini-4" in model:
            raise ValueError(f"no price for {model}")
        raise AssertionError("only gemini-4 names reach the map in these tests")

    monkeypatch.setattr(llm_client, "token_cost_usd", _no_price)


#: 100k in (40k of them cached) and 10k out, by the online rates of 17 Dec.
OFFLINE_USD = {
    "hydrogen": 60_000 * 1.5e-06 + 40_000 * 7.5e-08 + 10_000 * 7.5e-06,
    "argon": 60_000 * 4e-06 + 40_000 * 2e-07 + 10_000 * 2e-05,
}


@pytest.mark.parametrize("name", ["gemini-4-hydrogen", "vertex_ai/gemini-4-hydrogen",
                                  "gemini/gemini-4-argon", "gemini-4-argon"])
def test_an_offline_box_prices_the_aroh_models_by_the_fallback(monkeypatch, name):
    _offline(monkeypatch)
    reply = ChatResponse(messages=[], model=name,
                         usage_details={**USAGE, "cache_read_input_token_count": 40_000})
    want = OFFLINE_USD["hydrogen" if "hydrogen" in name else "argon"]
    assert answer_limits.usd_of(reply, "") == pytest.approx(want, rel=1e-9)


@pytest.mark.parametrize("model", ["gemini-4-hydrogen", "gemini-4-argon"])
def test_the_fixed_rates_equal_the_online_map(model):
    from acb_llm.client import token_cost_usd

    try:
        online = token_cost_usd(f"vertex_ai/{model}", 100_000, 10_000, cached=40_000)
    except Exception:
        pytest.skip("this box has the bundled price map only")
    assert answer_limits._fallback_price(model, 100_000, 10_000, 40_000) == pytest.approx(online)


def test_the_map_wins_over_the_fixed_rate_for_a_bare_name(monkeypatch):
    """Review P2: a bare served name must reach the vertex_ai/ map price."""
    from acb_llm import client as llm_client

    def _priced(model: str, *a: Any, **k: Any) -> float:
        if model == f"vertex_ai/{MODEL}":
            return 999.0
        raise ValueError(model)

    monkeypatch.setattr(llm_client, "token_cost_usd", _priced)
    reply = ChatResponse(messages=[], model=MODEL, usage_details=dict(USAGE))
    assert answer_limits.usd_of(reply, "") == 999.0


def test_an_offline_streamed_answer_still_reaches_the_limit(monkeypatch, spend_on, turn):
    _offline(monkeypatch)
    client = StreamClient([("calls", "lookup")] * 5 + [("text", "done")])
    view = _view(Agent(client=client, name="probe", tools=[lookup]))
    asyncio.run(_iterate_only(view, "go"))
    assert answer_limits.answer_count().usd >= 0.5
    assert [o.get("tool_choice") == "none" for o in client.options][3] is True


def test_the_fallback_prices_no_other_model():
    assert answer_limits._fallback_price("deepseek-chat", 1000, 100) is None
    assert answer_limits._fallback_price("tier-balanced", 1000, 100) is None
