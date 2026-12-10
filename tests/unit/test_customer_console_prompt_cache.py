"""The Router marks each chat step for its vendor's prompt cache. Task 2875.

Measured 2026-11-15 in ``usage_event``: since the chat moved to Anthropic on 2026-11-04, 0 of 1,766
Claude requests reported a cached token, and the orchestrator's prompt averages 47,000 tokens. The
gateway marks a request for the cache in ``acb_llm.prompt_cache`` only on the path that calls litellm
itself. A call that the Router serves leaves before that point, and only the Router knows the model of
the step that runs. ``customer_console.prompt_cache`` is the Router's copy of the rule.

R7 fences named here:
  * ``parity``: the copy and ``acb_llm.apply_prompt_caching`` give the same messages and tools on a
    table of requests, for every vendor. A change to one without the other turns this red.
  * ``off-is-identity``: with the switch set to an off value, the same dict comes back and the
    sentinel stays.
  * ``on-by-default``: with the key unset or blank, an Anthropic step is marked (task 4961).
  * ``marks``: an Anthropic step gets the mark on the stable system block and the last tool, and the
    memory block after the break has none.
  * ``last-message``: with tools, it also gets one on the last message that can hold it (task 4962),
    so a step of a tool loop reads the steps before it. It is never more than three marks, and no
    content changes.
  * ``no-tools``: with no tools, the last message gets no mark. Nothing reads that write again.
  * ``byte-stable``: two steps of one turn send the same tools, the same system text, and messages of
    which the first step is a prefix. Only then does the second step read the cache of the first.
  * ``strips``: any other step loses the sentinel and gets no mark.
  * ``never-raises-never-mutates``: junk comes back as it came, and the input is never changed.
  * ``wired-once-per-step``: the chat route calls it once, inside ``_kwargs_for``.
  * ``no-acb-import``: the module names no ``acb_*`` package (the tenant boundary).

Mutation 1: drop the mark on the last tool. ``marks`` and ``parity`` turn red.
Mutation 2: mark a non-Anthropic step. ``strips`` and ``parity`` turn red.
Mutation 3: ignore the switch. ``off-is-identity`` turns red.
Mutation 3b: make an unset key mean off again. ``on-by-default`` turns red.
Mutation 4: remove the call from ``_kwargs_for``. ``wired-once-per-step`` turns red.
Mutation 5: mark a tool result as a block list. ``byte-stable`` turns red.
Mutation 6: put the mark of a tool call on its message. ``last-message`` turns red.
Mutation 7: mark an empty tool result. ``last-message`` turns red.
Mutation 8: mark the last message of a request with no tools. ``no-tools`` turns red.
The door test for a mixed chain is ``test_customer_console_router.py::TestPromptCachePerStep`` (R8).
"""
from __future__ import annotations

import copy
import itertools
import json
import pathlib
import re
from typing import Any
from unittest.mock import patch

import pytest

pytest.importorskip("acb_llm")

from acb_llm import prompt_cache as gateway_side
from customer_console import prompt_cache as router_side
from customer_console.prompt_cache import CACHE_BREAK, prompt_cache_for_step

from tests.unit._native_maf_harness import _a_tenant  # noqa: F401 - a fixture, used by name

ROOT = pathlib.Path(__file__).resolve().parents[2]
CLAUDE = "anthropic/claude-haiku-5-5"
STABLE = "You are Mira. Stable persona and rules."
DYNAMIC = "Member memory: prefers short answers."
SYSTEM = f"{STABLE}\n\n{CACHE_BREAK}\n\n{DYNAMIC}"
TOOL_A = {"type": "function", "function": {"name": "find_priority", "parameters": {"type": "object"}}}
TOOL_B = {"type": "function", "function": {"name": "read_thread", "parameters": {"type": "object"}}}
BARE_TOOL = {"name": "bare", "description": "no function wrapper"}

MODELS = [
    CLAUDE,
    "anthropic/claude-sonnet-5-5",
    "claude-haiku-4-5",
    "openrouter/anthropic/claude-sonnet-4-5",
    "deepseek/deepseek-chat",
    "openai/gpt-4o-mini",
    "gemini/gemini-3.1-flash-lite",
]

MESSAGE_SETS = {
    "sentinel": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "hi"}],
    "no_sentinel": [{"role": "system", "content": STABLE}, {"role": "user", "content": "hi"}],
    "no_system": [{"role": "user", "content": "hi"}],
    "blank_system": [{"role": "system", "content": "  "}, {"role": "user", "content": "hi"}],
    "block_system": [
        {"role": "system", "content": [{"type": "text", "text": STABLE}]},
        {"role": "user", "content": "hi"},
    ],
    "two_system": [
        {"role": "system", "content": SYSTEM},
        {"role": "system", "content": f"later {CACHE_BREAK} note"},
        {"role": "user", "content": "hi"},
    ],
    "sentinel_in_user": [{"role": "system", "content": STABLE}, {"role": "user", "content": f"a {CACHE_BREAK} b"}],
    "tool_turn": [
        {"role": "system", "content": SYSTEM},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1", "type": "function", "function": {"name": "f", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "1", "content": "ok"},
    ],
    # Task 4962: one set for each kind of last message.
    "user_list": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": [
        {"type": "text", "text": "look"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}]}],
    "calls_last": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "hi"},
                   {"role": "assistant", "content": "one moment", "tool_calls": [
                       {"id": "1", "type": "function", "function": {"name": "f", "arguments": "{}"}}]}],
    "answer_last": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "hi"},
                    {"role": "assistant", "content": "hello"}],
    "empty_result": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "hi"},
                     {"role": "assistant", "content": None, "tool_calls": [
                         {"id": "1", "type": "function", "function": {"name": "f", "arguments": "{}"}}]},
                     {"role": "tool", "tool_call_id": "1", "content": ""}],
    "system_last": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "hi"},
                    {"role": "system", "content": "a late note"}],
}

TOOL_SETS = {"none": None, "empty": [], "one": [TOOL_A], "two": [TOOL_A, TOOL_B], "bare": [BARE_TOOL]}


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_PROMPT_CACHE", "1")
    router_side._LOGGED.clear()
    yield
    router_side._LOGGED.clear()


def _body(messages, tools=None):
    body = {"messages": copy.deepcopy(messages), "temperature": 0.2, "max_tokens": 64}
    if tools is not None:
        body["tools"] = copy.deepcopy(tools)
    return body


def test_the_sentinel_is_the_one_of_the_gateway():
    assert CACHE_BREAK == gateway_side.CACHE_BREAK


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("mset", sorted(set(MESSAGE_SETS) - {"sentinel_in_user"}))
@pytest.mark.parametrize("tset", sorted(TOOL_SETS))
def test_parity_with_the_gateway_rule(model, mset, tset):
    """The copy and the original give the same messages and tools.

    ``sentinel_in_user`` is left out on purpose: the gateway strips the sentinel from a message of any
    role, the Router only from a system message (see ``test_a_user_turn_keeps_a_quoted_sentinel``).
    """
    messages, tools = MESSAGE_SETS[mset], TOOL_SETS[tset]
    want_messages, want_tools, _ = gateway_side.apply_prompt_caching(
        model=model, messages=copy.deepcopy(messages),
        tools=copy.deepcopy(tools), cache_key=None, extra={},
    )
    got = prompt_cache_for_step(_body(messages, tools), model)
    assert got["messages"] == want_messages
    assert got.get("tools") == want_tools


@pytest.mark.parametrize("off", ["0", "false", "no", "off", "OFF", " False "])
def test_off_is_identity(monkeypatch, off):
    monkeypatch.setenv("CUSTOMER_CONSOLE_PROMPT_CACHE", off)
    body = _body(MESSAGE_SETS["sentinel"], [TOOL_A])
    assert prompt_cache_for_step(body, CLAUDE) is body
    assert CACHE_BREAK in body["messages"][0]["content"]


@pytest.mark.parametrize("value", [None, "", "  ", "1", "true", "yes", "on"])
def test_on_by_default(monkeypatch, value):
    """Task 4961: the owner, 2026-12-02, "It should be on by default for everything". A box with
    no line, a blank line or an on value marks an Anthropic step. Only an off value stops it."""
    if value is None:
        monkeypatch.delenv("CUSTOMER_CONSOLE_PROMPT_CACHE", raising=False)
    else:
        monkeypatch.setenv("CUSTOMER_CONSOLE_PROMPT_CACHE", value)
    out = prompt_cache_for_step(_body(MESSAGE_SETS["sentinel"], [TOOL_A]), CLAUDE)
    assert out["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert out["tools"][-1]["function"]["cache_control"] == {"type": "ephemeral"}


def test_an_anthropic_step_is_marked_on_the_stable_block_and_the_last_tool():
    body = _body(MESSAGE_SETS["sentinel"], [TOOL_A, TOOL_B])
    out = prompt_cache_for_step(body, CLAUDE)
    system = out["messages"][0]["content"]
    assert system == [
        {"type": "text", "text": STABLE, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": DYNAMIC},
    ]
    assert "cache_control" not in system[1]
    assert CACHE_BREAK not in str(out)
    assert "cache_control" not in out["tools"][0]["function"]
    assert out["tools"][-1]["function"]["cache_control"] == {"type": "ephemeral"}
    # The rest of the request is untouched.
    assert out["temperature"] == 0.2 and out["max_tokens"] == 64
    # The text of the last message is the same. It holds the third mark (task 4962).
    assert out["messages"][1] == {"role": "user", "content": "hi", "cache_control": {"type": "ephemeral"}}


def test_a_system_prompt_with_no_break_is_cached_whole():
    out = prompt_cache_for_step(_body(MESSAGE_SETS["no_sentinel"]), CLAUDE)
    assert out["messages"][0]["content"] == [
        {"type": "text", "text": STABLE, "cache_control": {"type": "ephemeral"}},
    ]


@pytest.mark.parametrize("model", [m for m in MODELS if not router_side.is_anthropic_model(m)])
def test_any_other_step_loses_the_sentinel_and_gets_no_mark(model):
    out = prompt_cache_for_step(_body(MESSAGE_SETS["sentinel"], [TOOL_A]), model)
    assert CACHE_BREAK not in str(out)
    assert "cache_control" not in str(out)
    assert out["messages"][0]["content"].startswith(STABLE)
    assert DYNAMIC in out["messages"][0]["content"]


NL = chr(10)


def test_a_blank_stable_part_gets_no_mark_because_anthropic_refuses_an_empty_block():
    """Review of PR 2420 (P2). A system text that starts with the sentinel has an empty stable part."""
    for text in (CACHE_BREAK + NL + NL + DYNAMIC, CACHE_BREAK, "  " + NL + CACHE_BREAK + NL + DYNAMIC):
        body = _body([{"role": "system", "content": text}, {"role": "user", "content": "hi"}], [TOOL_A])
        out = prompt_cache_for_step(body, CLAUDE)
        system = out["messages"][0]["content"]
        assert isinstance(system, str)  # no block list, so no empty text block
        assert CACHE_BREAK not in system
        assert system == DYNAMIC or system == ""
        assert '"text": ""' not in str(out) and "'text': ''" not in str(out)
        # The tools still cache: their prefix does not depend on the system text.
        assert out["tools"][-1]["function"]["cache_control"] == {"type": "ephemeral"}


def test_a_second_sentinel_in_the_dynamic_part_never_reaches_the_vendor():
    text = STABLE + NL + CACHE_BREAK + NL + "memA" + NL + CACHE_BREAK + NL + "memB"
    out = prompt_cache_for_step(_body([{"role": "system", "content": text}]), CLAUDE)
    assert CACHE_BREAK not in str(out)
    blocks = out["messages"][0]["content"]
    assert blocks[0]["text"] == STABLE and blocks[0]["cache_control"] == {"type": "ephemeral"}
    assert "memA" in blocks[1]["text"] and "memB" in blocks[1]["text"]


@pytest.mark.parametrize("model", [CLAUDE, "deepseek/deepseek-chat"])
def test_a_user_turn_keeps_a_quoted_sentinel(model):
    """Review of PR 2420 (P3). Only a system message carries the executor's sentinel."""
    quoted = "see " + CACHE_BREAK + " in the file"
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": quoted},
                {"role": "tool", "tool_call_id": "1", "content": quoted}]
    out = prompt_cache_for_step(_body(messages), model)
    assert out["messages"][1]["content"] == quoted
    assert out["messages"][2]["content"] == quoted


def test_a_request_that_already_carries_a_mark_gets_none_from_the_router():
    """Review of PR 2420 (P3). The caller owns its marks, and Anthropic refuses more than four."""
    own = [{"type": "text", "text": "caller block", "cache_control": {"type": "ephemeral"}}]
    with_block = _body([{"role": "system", "content": SYSTEM}, {"role": "user", "content": own}], [TOOL_A])
    out = prompt_cache_for_step(with_block, CLAUDE)
    assert "cache_control" not in str(out["tools"])
    assert CACHE_BREAK not in str(out)
    marks = str(out).count("cache_control")
    assert marks == 1  # only the caller's own
    marked_tool = {**TOOL_A, "function": {**TOOL_A["function"], "cache_control": {"type": "ephemeral"}}}
    with_tool = _body([{"role": "system", "content": SYSTEM}, {"role": "user", "content": "hi"}], [marked_tool])
    out2 = prompt_cache_for_step(with_tool, CLAUDE)
    assert str(out2).count("cache_control") == 1
    assert isinstance(out2["messages"][0]["content"], str) and CACHE_BREAK not in out2["messages"][0]["content"]


def test_an_empty_cache_control_field_is_not_a_mark():
    """Delta verification of PR 2420 (P3): a `None` field must not switch the cache off."""
    empty_tool = {**TOOL_A, "function": {**TOOL_A["function"], "cache_control": None}}
    out = prompt_cache_for_step(_body(MESSAGE_SETS["sentinel"], [empty_tool, TOOL_B]), CLAUDE)
    assert out["tools"][-1]["function"]["cache_control"] == {"type": "ephemeral"}
    blocks = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": [{"type": "text", "text": "hi", "cache_control": None}]}]
    out2 = prompt_cache_for_step(_body(blocks, [TOOL_A]), CLAUDE)
    assert out2["tools"][-1]["function"]["cache_control"] == {"type": "ephemeral"}
    assert out2["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}


def test_openrouter_claude_is_not_an_anthropic_step():
    assert not router_side.is_anthropic_model("openrouter/anthropic/claude-sonnet-4-5")
    assert router_side.is_anthropic_model("anthropic/claude-haiku-5-5")
    assert router_side.is_anthropic_model("claude-haiku-4-5")


def test_nothing_to_change_gives_the_same_dict():
    body = _body(MESSAGE_SETS["no_system"])
    assert prompt_cache_for_step(body, CLAUDE) is body
    block = _body(MESSAGE_SETS["block_system"])
    assert prompt_cache_for_step(block, CLAUDE) is block
    own = _body([{"role": "user", "content": "hi", "cache_control": {"type": "ephemeral"}}], [TOOL_A])
    assert prompt_cache_for_step(own, CLAUDE) is own
    plain = _body(MESSAGE_SETS["no_sentinel"])
    assert prompt_cache_for_step(plain, "deepseek/deepseek-chat") is plain


def test_it_never_changes_its_input():
    body = _body(MESSAGE_SETS["sentinel"], [TOOL_A, TOOL_B])
    before = copy.deepcopy(body)
    out = prompt_cache_for_step(body, CLAUDE)
    assert body == before
    assert out is not body


@pytest.mark.parametrize("junk", [
    {}, {"messages": None}, {"messages": "x"}, {"messages": [None, 3, "x"]},
    {"messages": [{"role": "system", "content": None}]},
    {"messages": [{"role": "system"}], "tools": "x"},
    {"messages": [{"role": "system", "content": "a"}], "tools": [None]},
    {"messages": [{"role": "system", "content": "a"}], "tools": [3, "x"]},
    # Task 4962: a last message that no one can read.
    {"messages": [{"role": "assistant", "tool_calls": "x"}]},
    {"messages": [{"role": "assistant", "tool_calls": [None]}]},
    {"messages": [{"role": "assistant", "tool_calls": [{"type": "function", "id": None}]}]},
    {"messages": [{"role": "user", "content": [None, 3, {"type": "text"}, {"type": "text", "text": None}]}]},
    {"messages": [{"role": ["user"], "content": "x"}]},
    {"messages": [{"role": "tool", "content": {"a": 1}}]},
])
def test_junk_comes_back_as_it_came(junk):
    before = copy.deepcopy(junk)
    out = prompt_cache_for_step(junk, CLAUDE)
    assert junk == before
    assert isinstance(out, dict)


def test_a_bad_model_comes_back_as_it_came():
    body = _body(MESSAGE_SETS["sentinel"])
    assert prompt_cache_for_step(body, None) is body  # type: ignore[arg-type]


def test_the_log_names_the_model_and_never_the_text(caplog):
    with caplog.at_level("INFO", logger="customer_console.prompt_cache"):
        prompt_cache_for_step(_body(MESSAGE_SETS["sentinel"], [TOOL_A]), CLAUDE)
        prompt_cache_for_step(_body(MESSAGE_SETS["sentinel"], [TOOL_A]), CLAUDE)
    lines = [r for r in caplog.records if r.getMessage() == "router.prompt_cache"]
    assert len(lines) == 1
    assert lines[0].pc_model == CLAUDE and lines[0].pc_outcome == "marked"
    assert STABLE not in caplog.text and DYNAMIC not in caplog.text


def test_litellm_carries_the_marks_to_the_anthropic_payload():
    """Fails LOUD if a litellm upgrade stops carrying ``cache_control`` to the vendor body.

    Measured 2026-11-15 on the pinned litellm: the system block keeps its mark, the dynamic block
    has none, and the last tool keeps its mark. The Router runs litellm with no ``drop_params``.
    """
    pytest.importorskip("litellm")
    from litellm.llms.anthropic.chat.transformation import AnthropicConfig

    tool = {"type": "function", "function": {"description": "d", "parameters": {"type": "object", "properties": {}}}}
    tools = [{**tool, "function": {**tool["function"], "name": "a"}}, {**tool, "function": {**tool["function"], "name": "b"}}]
    out = prompt_cache_for_step(_body(MESSAGE_SETS["sentinel"], tools), CLAUDE)
    cfg = AnthropicConfig()
    optional = cfg.map_openai_params({"tools": out["tools"]}, {}, "claude-haiku-5-5", False)
    sent = cfg.transform_request("claude-haiku-5-5", out["messages"], optional, {}, {})
    assert sent["system"] == [
        {"type": "text", "text": STABLE, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": DYNAMIC},
    ]
    assert [t.get("cache_control") for t in sent["tools"]] == [None, {"type": "ephemeral"}]


# -- Task 4962: the mark on the last message ----------------------------------------------------

EPH = {"type": "ephemeral"}
CALL_1 = {"id": "c1", "type": "function", "function": {"name": "find_priority", "arguments": "{}"}}
CALL_2 = {"id": "c2", "type": "function", "function": {"name": "read_thread", "arguments": "{\"id\": 7}"}}
CALL_3 = {"id": "c3", "type": "function", "function": {"name": "read_thread", "arguments": "{\"id\": 8}"}}
IMAGE = {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}}
HEAD = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "hi"}]
#: One turn of three steps. The second step has two parallel calls, and the third a text with a call.
STEP_1 = HEAD
STEP_2 = [*STEP_1, {"role": "assistant", "content": None, "tool_calls": [CALL_1, CALL_2]},
          {"role": "tool", "tool_call_id": "c1", "content": "three tasks"},
          {"role": "tool", "tool_call_id": "c2", "content": "the thread\n\nwith  spaces "}]
STEP_3 = [*STEP_2, {"role": "assistant", "content": "One more look.", "tool_calls": [CALL_3]},
          {"role": "tool", "tool_call_id": "c3", "content": "the second thread"}]


def _unmarked(value: Any) -> Any:
    """*value* with every ``cache_control`` taken out."""
    if isinstance(value, dict):
        return {k: _unmarked(v) for k, v in value.items() if k != "cache_control"}
    if isinstance(value, list):
        return [_unmarked(v) for v in value]
    return value


def _marks(value: Any) -> int:
    """How many real marks *value* holds."""
    if isinstance(value, dict):
        own = 1 if value.get("cache_control") else 0
        return own + sum(_marks(v) for k, v in value.items() if k != "cache_control")
    if isinstance(value, list):
        return sum(_marks(v) for v in value)
    return 0


def _wire(body: dict[str, Any]) -> dict[str, Any]:
    """The JSON body that the REAL litellm posts to Anthropic for *body*. Nothing leaves the machine."""
    pytest.importorskip("litellm")
    import httpx
    import litellm
    from litellm.llms.custom_httpx.http_handler import HTTPHandler

    client, sent = HTTPHandler(), []

    def _post(*_a: Any, **kw: Any) -> httpx.Response:
        sent.append(kw["json"] if kw.get("json") is not None else json.loads(kw["data"]))
        return httpx.Response(200, request=httpx.Request("POST", "http://vendor.test"), json={
            "id": "m", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
            "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 1, "output_tokens": 1}})

    with patch.object(client, "post", side_effect=_post):
        litellm.completion(model=CLAUDE, api_key="k", client=client, max_tokens=64,
                           messages=copy.deepcopy(body["messages"]), tools=copy.deepcopy(body.get("tools")))
    assert len(sent) == 1
    return sent[0]


def _marked_blocks(wire: dict[str, Any]) -> list[tuple[int, int, str]]:
    """(message, block, type) of each marked block of the messages on the wire."""
    return [(i, j, block["type"]) for i, m in enumerate(wire["messages"])
            for j, block in enumerate(m["content"]) if block.get("cache_control")]


#: Each kind of last message, and the type of the block that must hold the mark on the wire.
LAST = {
    "user_text": (STEP_1, "text"),
    "user_list": ([HEAD[0], {"role": "user", "content": [{"type": "text", "text": "look"}, IMAGE]}], "image"),
    "user_list_ends_in_text": (
        [HEAD[0], {"role": "user", "content": [IMAGE, {"type": "text", "text": "look"}]}], "text"),
    "tool": (STEP_2, "tool_result"),
    "tool_after_text_and_call": (STEP_3, "tool_result"),
    "tool_list": ([*STEP_2[:-1], {"role": "tool", "tool_call_id": "c2", "content": [{"type": "text", "text": "a"}]}],
                  "tool_result"),
    "assistant_calls": ([*HEAD, {"role": "assistant", "content": None, "tool_calls": [CALL_1, CALL_2]}], "tool_use"),
    "assistant_text_and_calls": ([*HEAD, {"role": "assistant", "content": "one moment", "tool_calls": [CALL_1]}],
                                 "tool_use"),
    "assistant_text": ([*HEAD, {"role": "assistant", "content": "hello"}], "text"),
    "system_after_user": ([*HEAD, {"role": "system", "content": "a late note"}], "text"),
    "steer_after_tool": ([*STEP_2, {"role": "user", "content": "only the first one"}], "text"),
}


@pytest.mark.parametrize("kind", sorted(LAST))
def test_the_last_message_is_marked_on_the_wire(kind):
    """The mark reaches Anthropic on the last block of the last message, through the real litellm."""
    messages, block_type = LAST[kind]
    wire = _wire(prompt_cache_for_step(_body(messages, [TOOL_A, TOOL_B]), CLAUDE))
    last = len(wire["messages"]) - 1
    assert _marked_blocks(wire) == [(last, len(wire["messages"][last]["content"]) - 1, block_type)]
    # tools + system + last message. Anthropic refuses more than four.
    assert (_marks(wire["tools"]), _marks(wire["system"]), _marks(wire["messages"])) == (1, 1, 1)


@pytest.mark.parametrize("blank", ["", "  ", None, [], [{"type": "text", "text": ""}]], ids=repr)
def test_an_empty_last_message_gives_the_mark_to_the_one_before(blank):
    """MAF sends ``""`` for an empty tool result. Anthropic refuses a mark on an empty block."""
    tool = {"role": "tool", "tool_call_id": "c1", "content": blank}
    out = prompt_cache_for_step(
        _body([*HEAD, {"role": "assistant", "content": None, "tool_calls": [CALL_1]}, tool], [TOOL_A]), CLAUDE)
    assert out["messages"][-1] == tool
    assert out["messages"][-2]["tool_calls"] == [{**CALL_1, "cache_control": EPH}]
    out = prompt_cache_for_step(_body([*STEP_2[:-1], {**tool, "tool_call_id": "c2"}], [TOOL_A]), CLAUDE)
    assert out["messages"][-1]["content"] == blank and "cache_control" not in out["messages"][-1]
    assert out["messages"][-2] == {**STEP_2[-2], "cache_control": EPH}


@pytest.mark.parametrize("call", [
    {"id": "srvtoolu_1", "type": "function", "function": {"name": "web_search", "arguments": "{}"}},
    {"id": "c9", "type": "custom", "custom": {"name": "f", "input": "x"}},
], ids=["server-tool", "custom-tool"])
def test_a_call_that_litellm_drops_the_mark_of_gets_none(call):
    out = prompt_cache_for_step(
        _body([*HEAD, {"role": "assistant", "content": None, "tool_calls": [call]}], [TOOL_A]), CLAUDE)
    assert out["messages"][-1]["tool_calls"] == [call]
    assert out["messages"][-2] == {"role": "user", "content": "hi", "cache_control": EPH}


@pytest.mark.parametrize("mset", sorted(MESSAGE_SETS))
@pytest.mark.parametrize("tset", sorted(TOOL_SETS))
def test_never_more_than_three_marks_and_the_content_stays(mset, tset):
    """A mark adds one key. No text, no call and no shape of any message but the system one changes."""
    body = _body(MESSAGE_SETS[mset], TOOL_SETS[tset])
    out = prompt_cache_for_step(body, CLAUDE)
    assert _marks(out) <= 3
    # Each of these sets holds a message that can carry the mark, and only tools ask for it.
    assert _marks([m for m in out["messages"] if m["role"] != "system"]) == (1 if body.get("tools") else 0)
    assert len(out["messages"]) == len(body["messages"])
    for was, now in zip(body["messages"], out["messages"], strict=True):
        if was["role"] != "system":
            assert json.dumps(_unmarked(now)) == json.dumps(was)
    assert json.dumps(_unmarked(out.get("tools"))) == json.dumps(body.get("tools"))


@pytest.mark.parametrize("tools", [None, []], ids=["none", "empty"])
@pytest.mark.parametrize("kind", sorted(LAST))
def test_a_request_with_no_tools_gets_no_mark_on_the_last_message(kind, tools):
    """A one-step call (a sort, a decision, a summary, a draft) has no later step. A cache write costs
    1.25 times the input price, so a mark there costs money and saves none. The system mark stays."""
    messages = LAST[kind][0]
    out = prompt_cache_for_step(_body(messages, tools), CLAUDE)
    sides = [out["messages"], gateway_side.apply_prompt_caching(
        model=CLAUDE, messages=copy.deepcopy(messages), tools=copy.deepcopy(tools))[0]]
    for got in sides:
        assert got[1:] == messages[1:]
        assert got[0]["content"][0] == {"type": "text", "text": STABLE, "cache_control": EPH}
        assert _marks(got) == 1
    # The same request with a tool does get it, so the rule above is the tools and not the message.
    assert _marks(prompt_cache_for_step(_body(messages, [TOOL_A]), CLAUDE)["messages"][1:]) == 1


@pytest.mark.parametrize("model", [m for m in MODELS if not router_side.is_anthropic_model(m)])
@pytest.mark.parametrize("kind", sorted(LAST))
def test_another_vendor_gets_no_mark_on_the_last_message(model, kind):
    assert _marks(prompt_cache_for_step(_body(LAST[kind][0], [TOOL_A]), model)) == 0


@pytest.mark.parametrize("kind", sorted(LAST))
def test_the_off_switch_leaves_the_last_message(monkeypatch, kind):
    monkeypatch.setenv("CUSTOMER_CONSOLE_PROMPT_CACHE", "0")
    body = _body(LAST[kind][0], [TOOL_A])
    before = copy.deepcopy(body)
    assert prompt_cache_for_step(body, CLAUDE) is body and body == before


@pytest.mark.parametrize("own", [
    {"role": "user", "content": "x", "cache_control": EPH},
    {"role": "tool", "tool_call_id": "c1", "content": "x", "cache_control": EPH},
    {"role": "assistant", "content": None, "tool_calls": [{**CALL_1, "cache_control": EPH}]},
    {"role": "user", "content": [{"type": "text", "text": "x", "cache_control": EPH}]},
], ids=["user", "tool", "call", "block"])
def test_a_caller_that_marks_a_message_owns_its_marks(own):
    """litellm sends each of these marks, so the Router must count each one, or a request passes four."""
    out = prompt_cache_for_step(_body([*HEAD, own, {"role": "user", "content": "last"}], [TOOL_A]), CLAUDE)
    assert out["messages"][2] == own and _marks(out) == 1
    messages, tools, _ = gateway_side.apply_prompt_caching(
        model=CLAUDE, messages=[*HEAD, own, {"role": "user", "content": "last"}], tools=[copy.deepcopy(TOOL_A)])
    assert messages[-1] == {"role": "user", "content": "last"} and _marks([messages, tools]) <= 4


@pytest.mark.parametrize("step", [STEP_1, STEP_2, STEP_3], ids=["one", "two", "three"])
def test_the_third_mark_never_changes_its_input(step):
    body = _body(step, [TOOL_A, TOOL_B])
    before = copy.deepcopy(body)
    prompt_cache_for_step(body, CLAUDE)
    gateway_side.apply_prompt_caching(model=CLAUDE, messages=body["messages"], tools=body["tools"])
    assert body == before


def test_each_step_of_a_turn_is_a_prefix_of_the_next_on_the_wire():
    """THE reason that the third mark works. The step before wrote the prefix that ends at its last
    message. The next step reads it only when the tools, the system text and those messages have the
    same bytes. The mark itself is not part of the prefix, so it may move."""
    wires = [_wire(prompt_cache_for_step(_body(step, [TOOL_A, TOOL_B]), CLAUDE)) for step in (STEP_1, STEP_2, STEP_3)]
    for before, after in itertools.pairwise(wires):
        assert json.dumps(before["tools"]) == json.dumps(after["tools"])
        assert json.dumps(before["system"]) == json.dumps(after["system"])
        head = after["messages"][:len(before["messages"])]
        assert len(after["messages"]) > len(head)
        assert json.dumps(_unmarked(head)) == json.dumps(_unmarked(before["messages"]))
        # The mark moved on: the old block has none, and the new last block has the one.
        assert _marks(head) == 0 and _marks(after["messages"]) == 1


@pytest.mark.usefixtures("_a_tenant")
def test_a_real_turn_sends_a_byte_stable_tool_array(monkeypatch):
    """Two steps of one REAL turn: the executor, the agent framework, the gateway's outbound builder
    and the Router's request model. The tool array has the same bytes on each step, so nothing on that
    road puts a request id or another key order in it. A pack that loads between two steps still
    changes it, and that is its own cost (``one_assistant_context.md`` §4.2)."""
    pytest.importorskip("agent_framework", reason="agent_framework not installed")
    v1_compat = pytest.importorskip("gateway.routes.v1_compat")
    from customer_console.main import _FORWARDABLE, CompletionRequest
    from customer_console.reasoning import messages_for_step

    from tests.unit._native_maf_harness import ScriptedModel, drive_native, text_turn, tool_turn

    model = ScriptedModel([tool_turn("no_such_tool", "{}", "c1"), tool_turn("no_such_tool", "{}", "c2"),
                           text_turn("done")])
    drive_native("projects-assistant", "apps/agents/agent-projects", monkeypatch, model)
    assert len(model.bodies) == 3, [len(b["messages"]) for b in model.bodies]
    assert len(model.bodies[0]["tools"]) > 10  # a real array, not a stub

    def _router_step(body: dict[str, Any]) -> dict[str, Any]:
        req = CompletionRequest.model_validate(v1_compat._router_outbound(body))
        kwargs = {k: v for k, v in req.model_dump(exclude_none=True).items() if k in _FORWARDABLE}
        kwargs["messages"] = messages_for_step(kwargs["messages"], CLAUDE)
        return prompt_cache_for_step(kwargs, CLAUDE)

    steps = [_router_step(body) for body in model.bodies]
    for before, after in itertools.pairwise(steps):
        assert json.dumps(before["tools"]) == json.dumps(after["tools"])
        assert before["messages"][0] == after["messages"][0]  # the system prompt and its mark
        head = after["messages"][:len(before["messages"])]
        assert json.dumps(_unmarked(head)) == json.dumps(_unmarked(before["messages"]))
        assert len(after["messages"]) > len(before["messages"])
        assert _marks(after) == 3 and _marks(after["messages"][-1]) == 1


def test_litellm_reports_cached_tokens_inside_the_prompt_count():
    """The billing code reads cached tokens as a SUBSET of the prompt count (`credits.py`).

    For Anthropic, litellm adds the cache reads to ``prompt_tokens`` and also reports them as
    ``cache_read_input_tokens``, so ``cached <= prompt`` holds and no ``UsagePartitionError`` comes
    from turning the cache on. A cache WRITE counts as plain prompt tokens.
    """
    pytest.importorskip("litellm")
    from litellm.llms.anthropic.chat.transformation import AnthropicConfig

    cfg = AnthropicConfig()
    read = cfg.calculate_usage(
        usage_object={"input_tokens": 200, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 47000, "output_tokens": 50},
        reasoning_content=None,
    )
    assert read.prompt_tokens == 47200 and read.cache_read_input_tokens == 47000
    assert read.cache_read_input_tokens <= read.prompt_tokens
    write = cfg.calculate_usage(
        usage_object={"input_tokens": 30, "cache_creation_input_tokens": 46000, "cache_read_input_tokens": 0, "output_tokens": 50},
        reasoning_content=None,
    )
    assert write.prompt_tokens == 46030 and write.cache_read_input_tokens == 0


def test_litellm_reports_streamed_cache_reads_inside_the_prompt_count():
    """The stream is most of the chat. litellm folds the reads of `message_start` into the prompt count.

    Review of PR 2420 (P3): only the buffered shape was pinned. This runs litellm's own Anthropic
    stream parser on a `message_start` that reads 47,000 cached tokens and a `message_delta` that adds
    the output, and sends the usage through the Router's extractor, as the stream relay does.
    """
    pytest.importorskip("litellm")
    from customer_console.router import usage_from_response
    from litellm.llms.anthropic.chat.handler import ModelResponseIterator

    it = ModelResponseIterator(streaming_response=None, sync_stream=True, json_mode=False)
    start = {"type": "message_start", "message": {
        "id": "m", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "content": [],
        "stop_reason": None,
        "usage": {"input_tokens": 200, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 47000, "output_tokens": 1},
    }}
    delta = {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 50}}
    first, last = it.chunk_parser(start), it.chunk_parser(delta)
    seen = [c.usage for c in (first, last) if getattr(c, "usage", None) is not None]
    assert seen, "litellm gave no usage on the stream chunks"
    best = max(seen, key=lambda u: (u.completion_tokens or 0, u.prompt_tokens or 0))
    got = usage_from_response({"usage": best})
    assert got.prompt_tokens == 47200 and got.cached_tokens == 47000
    assert got.cached_tokens <= got.prompt_tokens


def test_wired_once_per_step():
    main = (ROOT / "apps/services/customer_console/customer_console/main.py").read_text(encoding="utf-8")
    assert main.count("prompt_cache_for_step(") == 1
    start = main.index("def _kwargs_for(step: ResolvedTier) -> dict[str, Any]:")
    body = main[start:main.index("def _byok_served", start)]
    assert "prompt_cache_for_step(passthrough, step.model)" in body
    # After the content repair of the step, and before the params that a model refuses.
    assert body.index("messages_for_step(") < body.index("prompt_cache_for_step(") < body.index("reasoning_params_for(")


def test_the_module_names_no_acb_package():
    src = (ROOT / "apps/services/customer_console/customer_console/prompt_cache.py").read_text(encoding="utf-8")
    code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith(("#", '"', "*")))
    assert not re.search(r"^\s*(from|import)\s+acb_", code, re.M)
