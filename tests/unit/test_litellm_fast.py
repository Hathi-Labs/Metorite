"""Task 7072: the preparation of a vendor call, with an index.

The fence for ``customer_console.litellm_fast``. The failure modes:

  1. **A library moves a name**, and its own step is back with no error.
  2. **The fast step sends other bytes** than the library does.
  3. **The index reads a part again** for each other part.
"""
from __future__ import annotations

import asyncio
import copy
import json
import random
import sys
import time
from typing import Any

import httpx
import pytest

pytest.importorskip("litellm")
from customer_console import litellm_fast, router
from litellm.llms.vertex_ai.gemini import transformation
from openai import AsyncOpenAI
from openai.resources.chat.completions import completions
from openai.types.chat.completion_create_params import CompletionCreateParamsNonStreaming


def _call(i: int, **more: Any) -> dict[str, Any]:
    return {"id": f"c{i}", "type": "function",
            "function": {"name": f"f{i}", "arguments": '{"a": 1}'}, **more}


def _result(i: int, content: Any = "r") -> dict[str, Any]:
    return {"role": "tool", "tool_call_id": f"c{i}", "content": content}


#: Each kind of message and field that a caller of the Console sends.
CHAT: list[dict[str, Any]] = [
    {"role": "system", "content": [
        {"type": "text", "text": "s", "cache_control": {"type": "ephemeral"}}]},
    {"role": "user", "name": "me", "content": [
        {"type": "text", "text": "नमस्ते"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo=",
                                            "detail": "low"}}]},
    {"role": "assistant", "content": None, "reasoning_content": "why",
     "tool_calls": [_call(1), _call(2, extra_content={"google": {"thought_signature": "x"}})]},
    _result(2), _result(1, [{"type": "text", "text": "a"}]),
    {"role": "assistant", "content": "ok", "refusal": None},
    {"role": "user", "content": "go"},
]
EXTRA: dict[str, Any] = {
    "tools": [{"type": "function", "function": {
        "name": "f1", "strict": True, "parameters": {"type": "object", "properties": {
            "a": {"type": "integer"}}}}}],
    "tool_choice": {"type": "function", "function": {"name": "f1"}},
    "response_format": {"type": "json_schema", "json_schema": {"name": "x", "schema": {}}},
    "temperature": 0.2, "stop": ["a"], "metadata": {"k": "v"}, "stream_options": None,
}


def _slow(function: Any) -> Any:
    return getattr(function, "__wrapped__", function)


def test_both_names_are_still_there_and_changed():
    assert litellm_fast.apply() == {"openai": True, "gemini": True}
    for owner, name in (
        (completions, "async_maybe_transform"),
        (transformation, "convert_to_gemini_tool_call_result"),
        (transformation, "check_if_part_exists_in_parts"),
        (transformation, "_collect_tool_call_thought_signatures"),
        (transformation, "_gemini_convert_messages_with_history"),
    ):
        assert hasattr(getattr(owner, name), "__wrapped__"), name


def test_a_second_call_wraps_nothing_twice():
    litellm_fast.apply()
    before = completions.async_maybe_transform
    litellm_fast.apply()
    assert completions.async_maybe_transform is before
    assert not hasattr(before.__wrapped__, "__wrapped__")


def test_the_router_applies_it(monkeypatch):
    seen = []
    monkeypatch.setattr(litellm_fast, "apply", lambda: seen.append(1))
    monkeypatch.setattr("litellm.acompletion", lambda **k: asyncio.sleep(0, "ok"))
    assert asyncio.run(router._litellm_call(model="openai/x", messages=[])) == "ok"
    assert seen == [1]


def test_a_library_that_moved_leaves_the_call_as_it_was(monkeypatch, caplog):
    monkeypatch.setattr(litellm_fast, "_done", {})
    monkeypatch.setattr(litellm_fast, "_openai", lambda: 1 / 0)
    monkeypatch.setattr(litellm_fast, "_gemini", lambda: None)
    assert litellm_fast.apply() == {"openai": False, "gemini": True}
    assert "openai was not changed" in caplog.text


def _sent(transform: Any, monkeypatch, **kwargs: Any) -> bytes:
    """The bytes that the OpenAI client puts on the wire."""
    monkeypatch.setattr(completions, "async_maybe_transform", transform)
    sent: list[bytes] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request.content)
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 1,
                                         "model": "m", "choices": []})

    async def go() -> None:
        http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
        async with AsyncOpenAI(api_key="k", base_url="http://v", http_client=http) as client:
            await client.chat.completions.create(model="m", **copy.deepcopy(kwargs))

    asyncio.run(go())
    return sent[0]


@pytest.mark.parametrize("extra", [{}, EXTRA, {"extra_body": {"thinking": {"type": "off"}}}])
def test_the_vendor_gets_the_same_bytes(monkeypatch, extra):
    litellm_fast.apply()
    fast = completions.async_maybe_transform
    assert _sent(fast, monkeypatch, messages=CHAT, **extra) == _sent(
        _slow(fast), monkeypatch, messages=CHAT, **extra)


ODD: list[Any] = [
    CHAT,
    # The same id twice in one turn: the last one wins.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": None, "tool_calls": [_call(1), {**_call(2), "id": "c1"}]},
     _result(1)],
    # A result with no call of its own, and with a name of its own.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": None, "tool_calls": [_call(1)]},
     {**_result(9), "name": "own"}],
    # The same id in two turns.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": None, "tool_calls": [_call(1)]}, _result(1),
     {"role": "assistant", "content": None, "tool_calls": [{**_call(5), "id": "c1"}]},
     _result(1)],
    # An id that is a list.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": None, "tool_calls": [{**_call(1), "id": ["c"]}, _call(2)]},
     _result(2)],
    # Ids that are equal in Python only: 1, 1.0 and True.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": None, "tool_calls": [
         {**_call(1), "id": 1}, {**_call(2), "id": ["c"]}]},
     {**_result(1), "tool_call_id": 1.0}, {**_result(1), "tool_call_id": ["c"]}],
    # The same call twice, also in two messages in a row, and equal in Python only.
    [{"role": "user", "content": "a"},
     *({"role": "assistant", "content": "t", "tool_calls": [
         {"id": f"x{i}", "type": "function", "function": {"name": "f", "arguments": a}}
         for i, a in enumerate(('{"a": 1, "b": [2]}', '{"b": [2], "a": 1.0}', '{"a": 2}',
                                '{"a": true, "b": [2]}', '{"a": 1, "b": [2, 0.5]}', '{"a": "1"}'))]}
       for _ in range(2))],
    # Thinking blocks that hold a call: each spelling, and more keys than the new part.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": "t", "thinking_blocks": [
         {"type": "thinking", "signature": "s", "thinking": json.dumps(
             {"functionCall": {"name": "f1", "args": {"a": 1}}, "x": 1})},
         {"type": "thinking", "signature": "s", "thinking": json.dumps(
             {"function_call": 5, "functionCall": {"name": "f2", "args": {"a": 1}}})}],
      "tool_calls": [_call(1), _call(2), _call(3)]}],
    # Both names in one block: litellm compares the first name only.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": "t", "thinking_blocks": [
         {"type": "thinking", "signature": "s", "thinking": json.dumps(
             {"function_call": {"name": "f1", "args": {"a": 1}}, "functionCall": 5})}],
      "tool_calls": [_call(1)]}],
    # Two equal calls that differ in the signature only.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": "t", "tool_calls": [
         {**_call(1), "id": f"c{i}", "provider_specific_fields": {"thought_signature": f"s{i}"}}
         for i in range(2)]}],
    # The older form: one `function_call`, and a result with the role `function`.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": None,
      "function_call": {"name": "f1", "arguments": '{"a": 1}'}},
     {"role": "function", "name": "f1", "content": "r"}],
    # Many calls with a signature, one of them on the text too.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": "t",
      "provider_specific_fields": {"thought_signatures": ["sig1200"]},
      "tool_calls": [_call(i, provider_specific_fields={"thought_signature": f"sig{i}"})
                     for i in range(1201)]}],
    # No match and no name: litellm raises.
    [{"role": "user", "content": "a"},
     {"role": "assistant", "content": None, "tool_calls": [_call(1)]}, _result(9)],
]


def _converted(convert: Any, messages: Any, model: str) -> Any:
    try:
        return convert(messages=copy.deepcopy(messages), model=model)
    except Exception as exc:
        return type(exc)


STEPS = ("convert_to_gemini_tool_call_result", "check_if_part_exists_in_parts",
         "_collect_tool_call_thought_signatures")


@pytest.mark.parametrize("model", ["gemini-2.5-flash", "gemini-3.1-pro-preview"])
@pytest.mark.parametrize("messages", ODD)
def test_gemini_gets_the_same_contents(monkeypatch, messages, model):
    litellm_fast.apply()
    fast = transformation._gemini_convert_messages_with_history
    mine = _converted(fast, messages, model)
    for name in STEPS:
        monkeypatch.setattr(transformation, name, _slow(getattr(transformation, name)))
    theirs = _converted(_slow(fast), messages, model)
    assert mine == theirs
    assert litellm_fast._index.get() is None


@pytest.mark.parametrize("a, b", [
    (1, 1.0), (1, True), (0, -0.0), ({"a": 1, "b": 2}, {"b": 2.0, "a": 1}), ([1], (1,)),
    (10**5000, 10**5000)], ids=lambda v: type(v).__name__)
def test_equal_values_have_one_key(a, b):
    assert litellm_fast._key(a) == litellm_fast._key(b)


def test_other_values_have_other_keys():
    values = [1, "1", 1.5, None, [], {}, "", [1, [2]], [[1], 2], [1, 2], {"a": "b"},
              ["a", "b"], ["ab"], {"a": None}, "n;", ["n;"], [None], "\ud800"]
    assert len({litellm_fast._key(v) for v in values}) == len(values)


@pytest.mark.parametrize("a, b", [
    ([{"k": 1}, "a", 209], [1, "k", {"a": 209}]), (209, {"a": None}), ([0xd1], [{}, None]),
    ([], 0), (["1:a"], ["1", "a"]), (0.5, "0.5"), (float("inf"), "inf")])
def test_two_kinds_of_value_never_share_a_key(a, b):
    assert litellm_fast._key(a) != litellm_fast._key(b)


def test_values_have_one_key_only_when_they_are_equal():
    """Small random values, so equal and near-equal pairs come often."""
    pick = random.Random(7072)

    def value(depth: int) -> Any:
        kind = pick.randrange(7 if depth else 5)
        if kind == 5:
            return [value(depth - 1) for _ in range(pick.randrange(4))]
        if kind == 6:
            return {pick.choice("abk"): value(depth - 1) for _ in range(pick.randrange(3))}
        return (pick.choice([0, 1, 13, 209, 0xd2, 0xf1]), pick.choice([0.5, 1.0, -1.0]),
                pick.choice(["", "a", "k", "1;", "d1;"]), None, pick.choice([True, False]))[kind]

    seen: dict[str, Any] = {}
    for _ in range(20_000):
        new = value(3)
        assert seen.setdefault(litellm_fast._key(new), new) == new
    groups = list(seen.values())[:400]
    assert not any(a == b for i, a in enumerate(groups) for b in groups[:i])


def test_a_deep_value_has_a_key():
    deep: Any = 1
    for _ in range(50_000):
        deep = [deep]
    assert litellm_fast._key(deep)


def _many_calls(n: int) -> list[dict[str, Any]]:
    return [{"role": "user", "content": "a"},
            {"role": "assistant", "content": None, "tool_calls": [_call(i) for i in range(n)]},
            *(_result(i) for i in range(n))]


@pytest.mark.parametrize("one_message", [True, False, "blocks"])
def test_the_index_reads_each_part_once(one_message):
    """It counts the lines of litellm, and not the time, so a busy machine cannot turn
    it red."""
    litellm_fast.apply()

    def lines(n: int) -> int:
        messages = _many_calls(n)
        if one_message == "blocks":  # Parts with both spellings.
            both = json.dumps({"function_call": 1, "functionCall": {"name": "f", "args": {}}})
            messages[1]["thinking_blocks"] = [
                {"type": "thinking", "signature": "s", "thinking": both}] * n
            for c in messages[1]["tool_calls"]:
                c["function"] = {"name": "f", "arguments": "{}"}
        if not one_message:  # One call in each of many messages: litellm joins them.
            messages[1:2] = [{"role": "assistant", "content": None, "tool_calls": [c]}
                             for c in messages[1]["tool_calls"]]
            messages = messages[:1 + n]
        count = 0

        def seen(frame: Any, event: str, arg: Any) -> Any:
            nonlocal count
            count += event == "line"
            return seen

        before = sys.gettrace()
        sys.settrace(seen)
        try:
            transformation._gemini_convert_messages_with_history(
                messages=messages, model="gemini-2.5-flash")
        finally:
            sys.settrace(before)
        return count

    lines(10)  # The first call fills the caches of litellm.
    assert lines(400) < 2.5 * lines(200)


def test_the_signatures_are_read_in_short_steps():
    litellm_fast.apply()
    real = _slow(transformation._collect_tool_call_thought_signatures)
    seen: list[int] = []

    def collect(message: Any) -> frozenset[str]:
        fields = message.get("provider_specific_fields") or {}
        seen.append(len(message.get("tool_calls") or fields.get("server_side_tool_invocations") or []))
        return real(message)

    message = {
        "tool_calls": [_call(i, provider_specific_fields={"thought_signature": f"a{i}"})
                       for i in range(1201)],
        "provider_specific_fields": {"server_side_tool_invocations": [
            {"thought_signature": f"b{i}", "response_thought_signature": f"c{i}"}
            for i in range(1100)]}}
    got = litellm_fast.signatures_in_steps(collect)(message)
    assert got == real(message)
    assert len(got) == 1201 + 2200
    assert max(seen) == 500


@pytest.mark.parametrize("message", [
    {}, {"tool_calls": None}, {"tool_calls": []}, {"tool_calls": "x"},
    {"function_call": {"name": "f", "provider_specific_fields": {"thought_signature": "z"}}},
    {"provider_specific_fields": "x"}, {"provider_specific_fields": {}},
    {"provider_specific_fields": {"server_side_tool_invocations": "x"}},
    {"provider_specific_fields": {"server_side_tool_invocations": [1, {}, {"thought_signature": 1}]}},
])
def test_the_signatures_of_an_odd_turn_are_those_of_litellm(message):
    litellm_fast.apply()
    fast = transformation._collect_tool_call_thought_signatures
    assert fast(message) == _slow(fast)(message)


@pytest.mark.parametrize("name", STEPS)
def test_other_parameters_change_nothing_of_gemini(monkeypatch, name):
    def newer(*args: Any, mode: str = "", **kwargs: Any) -> None: ...

    before = {step: getattr(transformation, step) for step in STEPS}
    monkeypatch.setattr(transformation, name, newer)
    with pytest.raises(AttributeError, match="other parameters"):
        litellm_fast._gemini()
    for step in STEPS:
        assert getattr(transformation, step) is (newer if step == name else before[step])


def test_other_parameters_change_nothing_of_openai(monkeypatch):
    from openai.resources.chat.completions import completions

    async def newer(data: Any, expected_type: Any, mode: str = "") -> None: ...

    monkeypatch.setattr(completions, "async_maybe_transform", newer)
    with pytest.raises(AttributeError, match="other parameters"):
        litellm_fast._openai()
    assert completions.async_maybe_transform is newer


def test_a_module_with_no_conversion_changes_nothing_of_gemini(monkeypatch):
    from litellm.llms.vertex_ai.context_caching import transformation as caching

    before = transformation.convert_to_gemini_tool_call_result
    monkeypatch.delattr(caching, "_gemini_convert_messages_with_history")
    with pytest.raises(AttributeError):
        litellm_fast._gemini()
    assert transformation.convert_to_gemini_tool_call_result is before


def test_a_missing_name_changes_nothing_of_gemini(monkeypatch):
    names = ("convert_to_gemini_tool_call_result", "check_if_part_exists_in_parts",
             "_collect_tool_call_thought_signatures", "_gemini_convert_messages_with_history")
    for gone in names:
        with monkeypatch.context() as patch:
            patch.delattr(transformation, gone)
            before = {n: getattr(transformation, n, None) for n in names}
            with pytest.raises(AttributeError):
                litellm_fast._gemini()
            assert {n: getattr(transformation, n, None) for n in names} == before


@pytest.mark.parametrize("model", ["gemini/gemini-2.5-flash", "vertex_ai/gemini-2.5-flash"])
def test_a_true_gemini_call_uses_the_index(monkeypatch, model):
    """litellm holds the conversion under a name of its own in each module."""
    litellm_fast.apply()
    inside: list[bool] = []
    real = transformation.convert_to_gemini_tool_call_result

    def spy(*args: Any, **kwargs: Any) -> Any:
        inside.append(litellm_fast._index.get() is not None)
        return real(*args, **kwargs)

    monkeypatch.setattr(transformation, "convert_to_gemini_tool_call_result", spy)
    from litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini import (
        VertexGeminiConfig,
    )
    from litellm.types.utils import LlmProviders
    from litellm.utils import ProviderConfigManager

    provider, name = model.split("/")
    config = ProviderConfigManager.get_provider_chat_config(name, LlmProviders(provider))
    assert isinstance(config, VertexGeminiConfig)
    config._transform_messages(messages=_many_calls(3), model=name)
    assert inside == [True] * 3


def test_no_module_of_litellm_keeps_the_slow_conversion():
    litellm_fast.apply()
    slow = _slow(transformation._gemini_convert_messages_with_history)
    kept = [name for name, module in list(sys.modules.items())
            if name.startswith("litellm") and
            vars(module).get("_gemini_convert_messages_with_history") is slow]
    assert kept == []


def test_a_chat_goes_out_as_it_is_in_time():
    """The limit is wide for a busy machine."""
    litellm_fast.apply()
    messages = [{"role": "user", "content": "hi"}] * 20_000
    start = time.process_time()
    out = asyncio.run(completions.async_maybe_transform({"messages": messages}, CompletionCreateParamsNonStreaming))
    assert time.process_time() - start < 0.5
    assert json.dumps(out) == json.dumps({"messages": messages})
