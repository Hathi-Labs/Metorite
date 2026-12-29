"""The preparation of a vendor call, with an index (task 7072).

The output is the same as that of the libraries. Two steps change:

1. **The OpenAI client** does not read a chat against its type hints. The walk renames
   aliased fields and encodes files and dates. The body of a chat came from JSON and its
   types have no alias, so the walk returns what it got.
2. **The Gemini conversion** finds a tool call by its id or its content.

⚠️ These names are private to the libraries. :func:`apply` fails open: when a library
moves one, the call goes on as before, with one warning in the log. The fence
then turns red: ``tests/unit/test_litellm_fast.py``.
"""

from __future__ import annotations

import functools
import hashlib
import inspect
import logging
import threading
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from typing import Any

_log = logging.getLogger(__name__)
_lock = threading.Lock()
_done: dict[str, bool] = {}

#: How many items the signature step reads at one time.
_AT_ONE_TIME = 500


class _Index:
    """What one conversion has seen. It keeps each object, so no `id()` comes twice."""

    def __init__(self) -> None:
        self.turns: dict[int, tuple[Any, dict[str, Any]]] = {}
        self.parts: dict[int, tuple[list[Any], dict[str, list[Any]], list[int]]] = {}


_index: ContextVar[_Index | None] = ContextVar("litellm_fast_index", default=None)


def _key(value: Any) -> str:
    """The same text for each two JSON values that are equal in Python, and for no others.

    So ``1``, ``1.0`` and ``True`` give one text. Each kind of value starts with its own
    letter. An object that JSON does not have raises TypeError.
    """
    if isinstance(value, str):
        return "s" + value
    said = hashlib.blake2b(digest_size=16)
    rest = [value]
    while rest:
        item = rest.pop()
        if isinstance(item, str):
            text = f"s{len(item)}:{item}"
        elif item is None:
            text = "n;"
        elif isinstance(item, int | float):
            whole = isinstance(item, int) or item.is_integer()
            text = f"i{int(item):x};" if whole else f"f{item!r};"
        elif isinstance(item, dict):
            text = f"d{len(item)};"
            for name in sorted(item):
                rest += (item[name], name)
        elif isinstance(item, list | tuple):
            text = f"l{len(item)};"
            rest.extend(item)
        else:
            raise TypeError(type(item).__name__)
        said.update(text.encode("utf-8", "surrogatepass"))
    return said.hexdigest()


def _reads(function: Callable[..., Any], *names: str) -> Callable[..., Any]:
    """*function*, when it takes these parameters only. A new one needs a new look."""
    if tuple(inspect.signature(function).parameters) != names:
        raise AttributeError(f"{function.__name__} has other parameters")
    return function


def without_walk(original: Callable[..., Any]) -> Callable[..., Any]:
    """*original* for each body but a chat. A chat goes out as it is."""
    from openai._utils import is_given

    @functools.wraps(original)
    async def transform(data: Any, expected_type: Any) -> Any:
        if isinstance(data, Mapping) and "messages" in data:
            return {key: value for key, value in data.items() if is_given(value)}
        return await original(data, expected_type)

    return transform


def with_index(convert: Callable[..., Any]) -> Callable[..., Any]:
    """The conversion of one chat, with a new index."""

    @functools.wraps(convert)
    def converted(*args: Any, **kwargs: Any) -> Any:
        token = _index.set(_Index())
        try:
            return convert(*args, **kwargs)
        finally:
            _index.reset(token)  # It holds the messages, so it must not stay.

    return converted


def result_by_index(result: Callable[..., Any]) -> Callable[..., Any]:
    """The conversion of one tool result. It sees only the call with its own id."""

    @functools.wraps(result)
    def one(message: Any, last_message_with_tool_calls: Any, *args: Any, **kwargs: Any) -> Any:
        turn = last_message_with_tool_calls
        index = _index.get()
        if index is not None and turn:
            try:
                kept = index.turns.get(id(turn))
                if kept is None:
                    # The last call with an id wins, as in litellm.
                    kept = index.turns[id(turn)] = (
                        turn, {_key(c["id"]): c for c in turn["tool_calls"] if c.get("id")})
                call = kept[1].get(_key(message.get("tool_call_id")))
                turn = {"tool_calls": [call] if call else []}  # It reads nothing else.
            except Exception:  # An odd shape: litellm decides, as before.
                turn = last_message_with_tool_calls
        return result(message, turn, *args, **kwargs)

    return one


def exists_by_index(exists: Callable[..., bool]) -> Callable[..., bool]:
    """Is the tool call in the turn already? It compares only parts with an equal call."""

    @functools.wraps(exists)
    def one(parts: Any, part: Any, excluded_keys: Any = ()) -> bool:
        index = _index.get()
        near = parts
        if index is not None and "function_call" in part and "function_call" not in excluded_keys:
            try:
                kept = index.parts.setdefault(id(parts), (parts, {}, [0]))
                _, by_call, read = kept
                for earlier in parts[read[0]:]:  # litellm only adds to the end.
                    # litellm reads the second name only when the first is not there.
                    name = "function_call" if "function_call" in earlier else "functionCall"
                    if name in earlier:
                        by_call.setdefault(_key(earlier[name]), []).append(earlier)
                    read[0] += 1
                near = by_call.get(_key(part["function_call"]), [])
            except Exception:  # An odd shape: litellm decides, as before.
                near = parts
        return exists(near, part, excluded_keys=list(excluded_keys))

    return one


def signatures_in_steps(collect: Callable[..., frozenset[str]]) -> Callable[..., frozenset[str]]:
    """The signatures of a turn, from short parts of its two lists."""

    def parts(items: Any) -> list[Any]:
        if not isinstance(items, list):
            return [items]
        return [items[at:at + _AT_ONE_TIME] for at in range(0, len(items), _AT_ONE_TIME)]

    @functools.wraps(collect)
    def steps(assistant_msg: Any) -> frozenset[str]:
        fields = assistant_msg.get("provider_specific_fields")
        used = fields.get("server_side_tool_invocations") if isinstance(fields, dict) else None
        rest = {**assistant_msg, "tool_calls": None, "provider_specific_fields": None}
        return frozenset().union(
            collect(rest),
            *(collect({"tool_calls": some}) for some in parts(assistant_msg.get("tool_calls"))),
            *(collect({"provider_specific_fields": {"server_side_tool_invocations": some}})
              for some in parts(used)))

    return steps


def _openai() -> None:
    from openai.resources.chat.completions import completions

    completions.async_maybe_transform = without_walk(  # type: ignore[attr-defined]
        _reads(completions.async_maybe_transform, "data", "expected_type"))


def _gemini() -> None:
    from litellm.llms.gemini.chat import transformation as studio
    from litellm.llms.vertex_ai.context_caching import transformation as caching
    from litellm.llms.vertex_ai.gemini import transformation as t
    from litellm.llms.vertex_ai.gemini import vertex_and_google_ai_studio_gemini as config

    # First make each one: a name that is gone must leave all of them as they were.
    result = result_by_index(_reads(
        t.convert_to_gemini_tool_call_result,
        "message", "last_message_with_tool_calls", "forward_function_call_id"))
    exists = exists_by_index(_reads(
        t.check_if_part_exists_in_parts, "parts", "part", "excluded_keys"))
    signatures = signatures_in_steps(_reads(
        t._collect_tool_call_thought_signatures, "assistant_msg"))
    whole = with_index(t._gemini_convert_messages_with_history)
    # ⚠️ Each of these holds its own name for it, and the chat path uses `config`.
    users = (config, studio, caching, t)
    if not all(hasattr(module, "_gemini_convert_messages_with_history") for module in users):
        raise AttributeError("_gemini_convert_messages_with_history")
    for module in users:
        module._gemini_convert_messages_with_history = whole
    t.convert_to_gemini_tool_call_result = result
    t.check_if_part_exists_in_parts = exists
    t._collect_tool_call_thought_signatures = signatures


def apply() -> dict[str, bool]:
    """Change both steps, once for each process. The router calls it often."""
    if len(_done) < 2:
        with _lock:
            for name, change in (("openai", _openai), ("gemini", _gemini)):
                if name in _done:
                    continue
                try:
                    change()
                    _done[name] = True
                except Exception:  # Slow is better than no call at all.
                    _log.warning("litellm_fast: %s was not changed", name, exc_info=True)
                    _done[name] = False
    return dict(_done)
