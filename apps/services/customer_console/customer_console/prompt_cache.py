"""Prompt-cache marks for each step of a chat chain (task 2875).

**Why the Router does this.** Anthropic caches a prompt only where the request marks it with
``cache_control``. The gateway marks it in ``acb_llm.prompt_cache.apply_prompt_caching``, but only on
the path that calls litellm itself. A call that the Router serves leaves the gateway BEFORE that
point (``v1_compat._handle_chat_completions`` forwards it from ``_router_should_serve``), and the
gateway cannot name the model, because the Router reads its own ``tier_binding`` chain and may fail
over from one vendor to another. So no Anthropic request that went through the Router ever carried a
mark. Measured on 2026-11-15 in ``usage_event``: 0 of 1,766 Claude requests since 2026-11-04 reported a
cached token, and the orchestrator's prompt averages 47,000 tokens. Only the Router knows the step
that really runs, so the marks go here, once per step, like ``reasoning.messages_for_step``.

**What it does, per step, when the flag is on.** For an Anthropic model it puts ``cache_control`` on
the stable part of the first system message (split at the ``CACHE_BREAK`` sentinel that the executor
writes between the persona and the member's memory block) and on the last tool, so the whole tool
array is cached. When the request carries tools, it also puts one on the LAST message (task 4962), so
a step of a tool loop reads the steps before it from the cache. That is three marks, and Anthropic
refuses more than four. For every other model it takes the sentinel out of the system messages, so the
text never reaches the model. It leaves alone: a system message that holds block lists, the text of a
message of any other role (a user turn that quotes the sentinel keeps it), and a request that ALREADY
carries a ``cache_control`` (the caller owns its marks). A system text whose stable part is blank gets
no mark, because Anthropic refuses an empty text block. Nothing marks a request with no system text
and no tools.

**Why a request with no tools gets no mark on its last message.** A cache write costs 1.25 times the
input price. A call with no tools has one step (a sort, a decision, a summary, a draft), so nothing
reads that write again.

**The mark on the last message moves, and that is the pattern that Anthropic asks for.** A mark
writes one cache entry: the prefix that ends at its block. On the next step the mark sits further
down, and Anthropic walks back from it to the entry that the step before wrote. It checks at most 20
positions, and a run of ``tool_use`` blocks or of ``tool_result`` blocks counts as one, so a step with
many parallel calls still hits. A ``cache_control`` is not part of the prefix, so the old block reads
the same without it. That holds only while each earlier message keeps its bytes, so a mark never
changes the shape of a text (see :func:`_mark_message`). A change of the tool array between two steps
loses the whole entry. Source: platform.claude.com, "Prompt caching", read on 2026-12-10.

**The switch.** ``CUSTOMER_CONSOLE_PROMPT_CACHE``, default ON (task 4961, the owner on 2026-12-02:
"It should be on by default for everything"). It is read from the process environment at each call,
so a change takes effect when the unit restarts with the new env. Only an explicit off value
(``0``, ``false``, ``no`` or ``off``) turns it off. Then this module returns its input untouched,
and the Router behaves as it did before task 2875. An unset key, a blank value or any other text
leaves it on, so a box with no line caches. Production proved it on 2026-12-02: a second Sonnet
call read 32,324 of 32,837 prompt tokens from the cache. Cached tokens bill at the cached price of
``tier_rate_card`` (``deploy/hostinger/customer_console.env.example`` says so too).

⚠️ This package imports no ``acb_*`` package (the Console is the other side of the tenant boundary),
so this is a COPY of the rule in ``acb_llm/prompt_cache.py``, as ``reasoning.py`` copies the null
content rule. ``tests/unit/test_customer_console_prompt_cache.py`` runs both on the same requests and
fails when they differ. Fence (R7): that file.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any

_log = logging.getLogger("customer_console.prompt_cache")

#: The seam between the stable prefix and the dynamic suffix of the system prompt.
#: The same text as ``acb_llm.prompt_cache.CACHE_BREAK``. A test pins them equal.
CACHE_BREAK = "<!-- CACHE BREAK -->"

_EPHEMERAL: dict[str, str] = {"type": "ephemeral"}
#: The content blocks of a user message that litellm sends with their mark (task 4962).
_USER_BLOCKS = frozenset({"text", "image_url", "document", "file"})
_SENTINEL_RE = re.compile(r"\n*" + re.escape(CACHE_BREAK) + r"\n*")
#: The values that turn the marks OFF. Every other value, and no value, leaves them on (task 4961).
_OFF = frozenset({"0", "false", "no", "off"})

#: One log line for each (model, outcome) in a process. Never the message text.
_LOGGED: set[tuple[str, str]] = set()
_LOGGED_MAX = 64


def prompt_cache_on() -> bool:
    """True unless ``CUSTOMER_CONSOLE_PROMPT_CACHE`` holds an off value. Read at each call."""
    return os.environ.get("CUSTOMER_CONSOLE_PROMPT_CACHE", "").strip().lower() not in _OFF


def is_anthropic_model(model: str) -> bool:
    """True if *model* is served by Anthropic, where an explicit ``cache_control`` applies.

    ``anthropic/...`` and any ``claude`` name, but not ``openrouter/...``: OpenRouter proxies Claude
    and does not honour our marks.
    """
    m = model.lower()
    if m.startswith("openrouter/"):
        return False
    return m.startswith("anthropic/") or "claude" in m


def _strip_sentinel(text: str) -> str:
    """*text* with the sentinel and its padding taken out."""
    if CACHE_BREAK not in text:
        return text
    return _SENTINEL_RE.sub("\n\n", text).strip()


def _mark_system(msg: dict[str, Any]) -> dict[str, Any] | None:
    """A copy of a system *msg* as a stable block with the mark, then the dynamic block.

    None when the stable part is blank: Anthropic refuses an empty text block, so there is nothing to
    mark and the caller strips the sentinel instead. A second sentinel in the dynamic part is taken
    out too, so none reaches the vendor.
    """
    content = msg["content"]
    if CACHE_BREAK in content:
        stable, dynamic = content.split(CACHE_BREAK, 1)
        stable, dynamic = stable.rstrip(), _strip_sentinel(dynamic.lstrip())
    else:
        stable, dynamic = content, ""
    if not stable.strip():
        return None
    blocks: list[dict[str, Any]] = [{"type": "text", "text": stable, "cache_control": dict(_EPHEMERAL)}]
    if dynamic:
        blocks.append({"type": "text", "text": dynamic})
    return {**msg, "content": blocks}


def _carries_marks(messages: list[Any], tools: Any) -> bool:
    """True when the caller already put a real ``cache_control`` anywhere in the request.

    An empty or ``None`` field is not a mark, so it does not switch the cache off. Task 4962: a mark
    on the message itself and on one of its tool calls counts too, because litellm sends both.
    """
    for m in messages:
        if not isinstance(m, dict):
            continue
        if m.get("cache_control"):
            return True
        for part in (m.get("content"), m.get("tool_calls")):
            if isinstance(part, list) and any(isinstance(b, dict) and b.get("cache_control") for b in part):
                return True
    if isinstance(tools, list):
        for tool in tools:
            if isinstance(tool, dict) and (
                tool.get("cache_control")
                or (isinstance(tool.get("function"), dict) and tool["function"].get("cache_control"))
            ):
                return True
    return False


def _mark_last_tool(tools: list[Any]) -> list[Any]:
    """A copy of *tools* with the mark on the last one, which caches the whole array."""
    last = tools[-1]
    if not isinstance(last, dict):
        return tools
    marked = dict(last)
    if isinstance(marked.get("function"), dict):
        marked["function"] = {**marked["function"], "cache_control": dict(_EPHEMERAL)}
    else:
        marked["cache_control"] = dict(_EPHEMERAL)
    return [*tools[:-1], marked]


def _markable(block: Any, kinds: frozenset[str]) -> bool:
    """True for a content block that can hold a mark. Anthropic refuses one on an empty text block."""
    if not isinstance(block, dict) or block.get("type") not in kinds:
        return False
    if block["type"] != "text":
        return True
    text = block.get("text")
    return isinstance(text, str) and bool(text.strip())


def _mark_message(msg: Any) -> dict[str, Any] | None:
    """A copy of *msg* with the mark on its last block, or None when it can hold none (task 4962).

    Where litellm 1.103.0 reads a mark (``litellm_core_utils/prompt_templates/factory.py``), and why
    each kind has its own place:

    * ``tool`` (and ``function``): the key on the MESSAGE, which goes on the ``tool_result`` block
      (``convert_to_anthropic_tool_result``). Never a block list: the next step sends the same result
      as plain text, and then the prefix may differ and the read misses.
    * ``user`` and ``assistant`` text: the key on the MESSAGE (``anthropic_messages_pt``), so the
      content stays the same string. A message-level key on a LIST is dropped, so a list gets the
      mark on its last block that can hold one.
    * ``assistant`` with tool calls: the key on the last TOOL CALL (``convert_to_anthropic_tool_invoke``).
      A message-level key there lands on the text BEFORE the calls, or nowhere when the content is None.

    None for a system message, because litellm moves it out of the messages, and for blank text. MAF
    sends ``""`` for an empty tool result, and a refusal by the vendor would end the member's turn.
    """
    if not isinstance(msg, dict):
        return None
    role, content, calls = msg.get("role"), msg.get("content"), msg.get("tool_calls")
    if role == "assistant" and calls:
        last = calls[-1] if isinstance(calls, list) else None
        # litellm sends no block for a call of another type, and no mark on a server tool call.
        if not isinstance(last, dict) or last.get("type") != "function":
            return None
        if not isinstance(last.get("id"), str) or last["id"].startswith("srvtoolu_"):
            return None
        return {**msg, "tool_calls": [*calls[:-1], {**last, "cache_control": dict(_EPHEMERAL)}]}
    if role not in ("user", "assistant", "tool", "function"):
        return None
    if isinstance(content, str):
        return {**msg, "cache_control": dict(_EPHEMERAL)} if content.strip() else None
    if not isinstance(content, list):
        return None
    kinds = frozenset({"text"}) if role == "assistant" else _USER_BLOCKS
    for i in range(len(content) - 1, -1, -1):
        if not _markable(content[i], kinds):
            continue
        if role in ("tool", "function"):
            return {**msg, "cache_control": dict(_EPHEMERAL)}
        marked = {**content[i], "cache_control": dict(_EPHEMERAL)}
        return {**msg, "content": [*content[:i], marked, *content[i + 1:]]}
    return None


def _mark_last_message(messages: list[Any]) -> list[Any]:
    """A copy of *messages* with the mark on the last one, or on the nearest earlier one that can hold it."""
    for i in range(len(messages) - 1, -1, -1):
        marked = _mark_message(messages[i])
        if marked is not None:
            return [*messages[:i], marked, *messages[i + 1:]]
    return messages


def _note(model: str, outcome: str) -> None:
    key = (model, outcome)
    if key in _LOGGED or len(_LOGGED) >= _LOGGED_MAX:
        return
    _LOGGED.add(key)
    _log.info("router.prompt_cache", extra={"pc_model": model, "pc_outcome": outcome})


def prompt_cache_for_step(kwargs: dict[str, Any], model: str) -> dict[str, Any]:
    """*kwargs* of a chat step, marked for the prompt cache of the step's *model*.

    Returns *kwargs* itself when the flag is off, and when nothing changes. Never raises: a request
    that this cannot read goes out as it came. The input is not changed.
    """
    if not prompt_cache_on():
        return kwargs
    try:
        return _apply(kwargs, model)
    except Exception:  # noqa: BLE001 - a cache mark must never fail a member's turn
        _log.warning("router.prompt_cache_failed", extra={"pc_model": model}, exc_info=True)
        return kwargs


def _apply(kwargs: dict[str, Any], model: str) -> dict[str, Any]:
    messages = kwargs.get("messages")
    if not isinstance(model, str) or not isinstance(messages, list):
        return kwargs
    tools = kwargs.get("tools")
    # A caller that marks its own request owns its marks. Anthropic refuses more than four.
    anthropic = is_anthropic_model(model) and not _carries_marks(messages, tools)
    out_messages: list[Any] = []
    marked = False
    changed = False
    for m in messages:
        text = m.get("content") if isinstance(m, dict) else None
        if not isinstance(m, dict) or not isinstance(text, str):
            out_messages.append(m)
            continue
        is_system = m.get("role") == "system"
        if anthropic and not marked and is_system and text.strip():
            as_marked = _mark_system(m)
            if as_marked is not None:
                out_messages.append(as_marked)
                marked = changed = True
                continue
        if is_system and CACHE_BREAK in text:
            out_messages.append({**m, "content": _strip_sentinel(text)})
            changed = True
        else:
            out_messages.append(m)
    # Task 4962: only a request with tools has a later step that reads this mark.
    if anthropic and isinstance(tools, list) and tools:
        with_tail = _mark_last_message(out_messages)
        if with_tail is not out_messages:
            out_messages = with_tail
            changed = True
    out = dict(kwargs)
    if changed:
        out["messages"] = out_messages
    if anthropic and isinstance(tools, list) and tools:
        marked_tools = _mark_last_tool(tools)
        if marked_tools is not tools:
            out["tools"] = marked_tools
            changed = True
    if not changed:
        return kwargs
    _note(model, "marked" if anthropic else "stripped")
    return out
