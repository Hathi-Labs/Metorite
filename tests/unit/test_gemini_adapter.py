"""The Gemini adapter (task 6391): a Gemini step changes, a Claude step does not.

``acb_skills.gemini_adapter`` shapes a model step only when a Gemini model
serves it (way C of the Aroh rule, Ishaan, D270). These tests run a real
native agent through ``run_agent_stream`` with the real MAF OpenAI client.
Only the HTTP transport is a script, and the script names the served model in
each answer, as the Router and LiteLLM do.

The fence (R7): ``test_a_claude_run_sends_the_same_bytes`` fails when the
adapter changes one byte of a Claude request.
"""
from __future__ import annotations

import json

import httpx
import pytest

from tests.unit._native_maf_harness import (
    ScriptedModel,
    _a_tenant,  # noqa: F401 - a fixture, used by name
    drive_native,
    text_turn,
    tool_turn,
)

pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_skills import gemini_adapter as ga

_AGENT = ("apis-config", "apps/agents/agent-apis-config")
_HYDROGEN = "gemini-4-hydrogen"
_HAIKU = "claude-haiku-5-5"


class ServedModel(ScriptedModel):
    """A :class:`ScriptedModel` whose answers name *served* as the model."""

    def __init__(self, turns, served: str) -> None:
        super().__init__(turns)
        self.served = served

    def __call__(self, request: httpx.Request) -> httpx.Response:
        reply = super().__call__(request)
        data = reply.content.replace(b'"model": "probe"', json.dumps({"model": self.served})[1:-1].encode())
        return httpx.Response(200, content=data, headers={"content-type": "text/event-stream"})


class ProxyModel(ScriptedModel):
    """A LiteLLM proxy: the body echoes the alias that the request sent, and
    the headers name the alias and the served model (the eval router)."""

    def __init__(self, turns, served: str) -> None:
        super().__init__(turns)
        self.served = served

    def __call__(self, request: httpx.Request) -> httpx.Response:
        reply = super().__call__(request)
        alias = self.bodies[-1]["model"]
        data = reply.content.replace(b'"model": "probe"', json.dumps({"model": alias})[1:-1].encode())
        return httpx.Response(200, content=data, headers={
            "content-type": "text/event-stream",
            "x-litellm-model-group": alias,
            "x-litellm-model-name": self.served,
        })


@pytest.fixture(autouse=True)
def _forget():
    ga.reset()
    yield
    ga.reset()


@pytest.fixture
def _offline_search(monkeypatch):
    import acb_skills.web_tools as web_tools

    async def _fake_serp(query: str, max_results: int) -> list[dict]:
        return [{"title": "Sheets API", "href": "https://example.test/sheets", "body": "x"}]

    monkeypatch.setattr(web_tools, "_serpapi_search", _fake_serp)


def _two_steps(served: str) -> ServedModel:
    return ServedModel(
        [tool_turn("web_search", '{"query": "Google Sheets API"}'), text_turn("noted")],
        served,
    )


def _run(monkeypatch, model: ScriptedModel, *, adapter: bool = True, thread: str = "t",
         think_mode: str | None = None) -> list[dict]:
    from orchestrator import executor

    real = executor._gemini_view
    calls: list[str] = []

    def view(agents, name):
        calls.append(name)
        return real(agents, name) if adapter else agents

    # The patch lasts for this run only, so a plain run never turns the adapter
    # off for a later run of the same test (verifier finding F1).
    with monkeypatch.context() as patch:
        patch.setattr(executor, "_gemini_view", view)
        events, _ = drive_native(*_AGENT, monkeypatch, model, thread_id=f"thread-ga-{thread}",
                                 think_mode=think_mode)
    assert calls, "the run never reached the Gemini view"
    assert not [e for e in events if e.get("type") == "RUN_ERROR"], events
    assert [e.get("type") for e in events][-1] == "RUN_FINISHED"
    assert len(model.bodies) == 2, "the tool result never went back to the model"
    return model.bodies


def _system(body: dict) -> str:
    return "\n".join(str(m.get("content")) for m in body["messages"] if m.get("role") == "system")


# ── The fence: Claude requests do not change ─────────────────────────────────


@pytest.mark.usefixtures("_a_tenant", "_offline_search")
def test_a_claude_run_sends_the_same_bytes(monkeypatch) -> None:
    """Two runs on a Claude tier: the second knows the family before step 1.
    Each body is the same, byte for byte, as a run with no adapter."""
    plain = _run(monkeypatch, _two_steps(_HAIKU), adapter=False, thread="plain")
    first = _run(monkeypatch, _two_steps(_HAIKU), thread="first")
    again = _run(monkeypatch, _two_steps(_HAIKU), thread="again")
    for got in (first, again):
        for a, b in zip(plain, got, strict=True):
            # The thread id is in no body, so the bodies compare whole.
            assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert "reasoning_effort" not in json.dumps(first + again)
    # The adapter ran and learnt the family: the fence is not plain against plain.
    assert ga.served_family(first[0]["model"]) == ga.OTHER
    assert ga.RULES.strip() not in json.dumps(first + again)


@pytest.mark.usefixtures("_a_tenant", "_offline_search")
def test_a_deepseek_or_unnamed_model_is_not_gemini(monkeypatch) -> None:
    for served in ("deepseek/deepseek-v4-flash", ""):
        ga.reset()
        plain = _run(monkeypatch, _two_steps(served or "probe"), adapter=False, thread=f"p{served}")
        got = _run(monkeypatch, _two_steps(served or "probe"), thread=f"g{served}")
        assert json.dumps(plain, sort_keys=True) == json.dumps(got, sort_keys=True)


# ── Gemini: thinking low on a tool step, the rules in the instructions ──────


@pytest.mark.usefixtures("_a_tenant", "_offline_search")
def test_gemini_steps_think_low_and_carry_the_rules(monkeypatch) -> None:
    bodies = _run(monkeypatch, _two_steps(_HYDROGEN), thread="g1")
    # Step 1 of a new process does not know the family yet: unchanged.
    assert "reasoning_effort" not in bodies[0]
    assert ga.RULES.strip() not in _system(bodies[0])
    # Step 2 knows it from the answer of step 1.
    assert bodies[1].get("tools"), "step 2 offers tools"
    assert bodies[1]["reasoning_effort"] == ga.PICK_EFFORT
    assert _system(bodies[1]).count(ga.RULES.strip()) == 1

    # A later run on the same tier knows the family before step 1.
    model = _two_steps(_HYDROGEN)
    bodies = _run(monkeypatch, model, thread="g2")
    for body in bodies:
        assert body["reasoning_effort"] == ga.PICK_EFFORT
        assert _system(body).count(ga.RULES.strip()) == 1


@pytest.mark.usefixtures("_a_tenant", "_offline_search")
def test_gemini_keeps_the_members_thinking_mode(monkeypatch) -> None:
    """The chat "Thinking" mode sets ``reasoning_effort: medium``. The adapter
    never overrides it."""
    ga.learn("x", _HYDROGEN)  # no effect on the agent's own key
    _run(monkeypatch, _two_steps(_HYDROGEN), thread="warm")
    bodies = _run(monkeypatch, _two_steps(_HYDROGEN), thread="think", think_mode="thinking")
    for body in bodies:
        assert body["reasoning_effort"] == "medium"


@pytest.mark.usefixtures("_a_tenant", "_offline_search")
def test_gemini_keeps_the_operators_thinking_off(monkeypatch) -> None:
    """``AI_REASONING_OFF_AGENTS`` turns thinking off for a whole Auto turn
    (``tier_policy.reasoning_off``). The adapter sits inside the tier policy,
    so each step keeps "none", and no turn mixes on and off (review P1)."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "ai_tier_routing", "*")
    monkeypatch.setattr(get_settings(), "ai_reasoning_off_agents", "*")
    for thread in ("off-1", "off-2"):  # the second run knows the family at step 1
        bodies = _run(monkeypatch, _two_steps(_HYDROGEN), thread=thread)
        assert [b.get("reasoning_effort") for b in bodies] == ["none", "none"], thread
    assert ga.served_family(bodies[0]["model"]) == ga.GEMINI
    assert _system(bodies[1]).count(ga.RULES.strip()) == 1


@pytest.mark.usefixtures("_a_tenant", "_offline_search")
def test_a_tier_that_moves_to_claude_is_plain_after_one_step(monkeypatch) -> None:
    _run(monkeypatch, _two_steps(_HYDROGEN), thread="was-gemini")
    bodies = _run(monkeypatch, _two_steps(_HAIKU), thread="now-claude")
    # Step 1 still had the Gemini shape: the family was learnt before the move.
    assert bodies[0].get("reasoning_effort") == ga.PICK_EFFORT
    # Step 2 learnt from the Claude answer, so it is plain again.
    assert "reasoning_effort" not in bodies[1]
    assert ga.RULES.strip() not in _system(bodies[1])


@pytest.mark.usefixtures("_a_tenant", "_offline_search")
def test_a_litellm_proxy_names_gemini_in_its_headers(monkeypatch) -> None:
    """The eval router answers with the alias in the body. The response hook
    of the client seam reads the served model from the headers."""
    model = ProxyModel(
        [tool_turn("web_search", '{"query": "Google Sheets API"}'), text_turn("noted")],
        "gemini/gemini-4-hydrogen",
    )
    bodies = _run(monkeypatch, model, thread="proxy")
    assert "reasoning_effort" not in bodies[0]
    assert bodies[1]["reasoning_effort"] == ga.PICK_EFFORT
    assert ga.served_family(bodies[0]["model"]) == ga.GEMINI


@pytest.mark.usefixtures("_a_tenant", "_offline_search")
def test_a_litellm_proxy_on_claude_sends_the_same_bytes(monkeypatch) -> None:
    def proxy() -> ProxyModel:
        return ProxyModel(
            [tool_turn("web_search", '{"query": "Google Sheets API"}'), text_turn("noted")],
            "anthropic/claude-haiku-5-5",
        )

    plain = _run(monkeypatch, proxy(), adapter=False, thread="pp")
    got = _run(monkeypatch, proxy(), thread="pg")
    assert json.dumps(plain, sort_keys=True) == json.dumps(got, sort_keys=True)
    assert ga.served_family(got[0]["model"]) == ga.OTHER


# ── The pure parts ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(("name", "family"), [
    ("gemini/gemini-4-hydrogen", ga.GEMINI),
    ("gemini-4-hydrogen", ga.GEMINI),
    ("vertex_ai/gemini-3.8-flash", ga.GEMINI),
    ("Gemini-3.5-Flash-Lite", ga.GEMINI),
    ("claude-haiku-5-5", ga.OTHER),
    ("anthropic/claude-sonnet-5-5", ga.OTHER),
    ("deepseek/deepseek-v4-pro", ga.OTHER),
    ("tier-balanced", ga.OTHER),
    ("", ga.OTHER),
    (None, ga.OTHER),
])
def test_family_of(name, family) -> None:
    assert ga.family_of(name) == family


def test_served_family_learns_and_moves() -> None:
    assert ga.served_family("tier-balanced") is None
    ga.learn("tier-balanced", "gemini/gemini-4-hydrogen")
    assert ga.served_family("tier-balanced") == ga.GEMINI
    ga.learn("tier-balanced", "")  # an empty name tells nothing
    assert ga.served_family("tier-balanced") == ga.GEMINI
    ga.learn("tier-balanced", "claude-haiku-5-5")
    assert ga.served_family("tier-balanced") == ga.OTHER
    assert ga.served_family("gemini/gemini-3.8-flash") == ga.GEMINI


def test_an_answer_that_echoes_the_alias_tells_nothing() -> None:
    from acb_llm.served_family import learn_from_headers

    ga.learn("tier-balanced", "tier-balanced")
    assert ga.served_family("tier-balanced") is None
    learn_from_headers({"x-litellm-model-group": "tier-balanced",
                        "x-litellm-model-name": "gemini/gemini-4-hydrogen"})
    assert ga.served_family("tier-balanced") == ga.GEMINI
    ga.learn("tier-balanced", "tier-balanced")  # the body of the same proxy answer
    assert ga.served_family("tier-balanced") == ga.GEMINI
    learn_from_headers({})  # a Router answer has no such header
    learn_from_headers(None)  # never raises
    assert ga.served_family("tier-balanced") == ga.GEMINI


@pytest.mark.parametrize(("options", "picks"), [
    ({"tools": [1]}, True),
    ({"tools": [1], "tool_choice": "auto"}, True),
    ({"tools": [1], "tool_choice": "required"}, True),
    ({"tools": [1], "tool_choice": "none"}, False),
    ({"tools": [1], "tool_choice": {"mode": "none"}}, False),
    ({"tools": []}, False),
    ({}, False),
])
def test_picks_tool(options, picks) -> None:
    assert ga.picks_tool(options) is picks


def test_shape_is_a_new_dict_and_adds_each_part_once() -> None:
    options = {"tools": [1], "instructions": "Be brief."}
    shaped = ga.shape(options)
    assert options == {"tools": [1], "instructions": "Be brief."}
    assert shaped["reasoning_effort"] == ga.PICK_EFFORT
    assert shaped["instructions"] == "Be brief." + ga.RULES
    assert ga.shape(shaped) == shaped


def test_shape_of_the_answer_step_keeps_the_default_thinking() -> None:
    shaped = ga.shape({"tools": [1], "tool_choice": "none", "instructions": "x"})
    assert "reasoning_effort" not in shaped
    assert shaped["instructions"].endswith(ga.RULES)
    assert "reasoning_effort" not in ga.shape({"instructions": "x"})


def test_the_draft_rule_comes_only_with_compose_reply() -> None:
    with_tool = ga.shape({"tools": [{"function": {"name": "compose_reply"}}], "instructions": "x"})
    assert with_tool["instructions"] == "x" + ga.RULES + ga.DRAFT_RULE
    without = ga.shape({"tools": [{"function": {"name": "web_search"}}], "instructions": "x"})
    assert without["instructions"] == "x" + ga.RULES
    assert ga.shape(with_tool) == with_tool


def test_shape_never_overrides_an_effort() -> None:
    assert ga.shape({"tools": [1], "reasoning_effort": "none"})["reasoning_effort"] == "none"
    assert ga.shape({"tools": [1], "reasoning_effort": "high"})["reasoning_effort"] == "high"
