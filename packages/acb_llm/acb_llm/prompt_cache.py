"""Provider-aware prompt-cache transform (specs/llm_caching_memory.md, Phase 2/3).

Metorite talks to providers through the **litellm SDK directly** — there is
no LiteLLM proxy process, so the plan's "proxy pre-call hook" doesn't apply.
Instead this module is the single request-transform that BOTH completion paths
call right before ``acompletion()``:

  * ``acb_llm.client.complete`` / ``complete_with_tools`` — orchestrator-internal
    calls (triage, extraction, mutation analysis).
  * ``gateway.routes.v1_compat._handle_chat_completions`` — the OpenAI-compatible
    choke point every agent runtime (native MAF ``OpenAIChatCompletionClient``,
    GitHub-Copilot SDK) POSTs through.

Because litellm accepts ``cache_control`` on OpenAI-format message content blocks
and on tool definitions and translates them to Anthropic's cache_control
(verified against litellm 1.86.0, and again against 1.103.0 on 2026-09-28:
``AnthropicConfig`` keeps ``cache_control`` on the system block and on the
mapped tool), the transform operates purely on the
OpenAI-shaped request and lets litellm do the provider translation.

Provider behaviour:
  * **Anthropic / Claude** — explicit ``cache_control: {"type": "ephemeral"}`` on
    the stable system block (split at the ``CACHE_BREAK`` sentinel), on the
    last tool schema, and on the last message of a request with tools (task
    4962), so a step of a tool loop reads the steps before it from the cache.
    A call with no tools has no later step, and a cache write costs 1.25 times
    the input price, so it gets no such mark. Order Anthropic caches in is
    tools → system → messages, so a stable ``tools`` array is the highest-value
    block for function-tool agents. ``customer_console/prompt_cache.py`` holds
    the same rule for a call that the Router serves, and says why the mark on
    the last message may move. ``test_customer_console_prompt_cache.py`` pins
    the two copies equal.
  * **OpenAI** — caching is automatic for prompts ≥ 1024 tokens; we only add
    ``prompt_cache_key`` so same-agent requests route to the same server pool.
    The sentinel is stripped (never reaches the model).
  * **Everything else** (DeepSeek — our current default tier, Groq, Gemini,
    Mistral, OpenRouter, …) — provider handles context caching automatically or
    not at all; we just strip the sentinel so it never leaks into the prompt.

The sentinel is invisible to the model in every case: it is either consumed
(Anthropic: becomes the block boundary) or stripped (everyone else).
"""
from __future__ import annotations

import re
from typing import Any

# Marks the stable-prefix / dynamic-suffix boundary inside a system prompt.
# Inserted by the executor at the point where memory context is appended
# (specs Phase 3.1). Written as an HTML comment so that, in the unlikely event
# it is ever NOT consumed, it reads as an inert comment rather than instructions.
CACHE_BREAK = "<!-- CACHE BREAK -->"

_EPHEMERAL: dict[str, str] = {"type": "ephemeral"}

# The content blocks of a user message that litellm sends with their mark.
_USER_BLOCKS = frozenset({"text", "image_url", "document", "file"})

# A regex that also swallows surrounding blank lines the executor adds around
# the sentinel, so stripping it leaves clean text (no dangling "\n\n\n").
_SENTINEL_RE = re.compile(r"\n*" + re.escape(CACHE_BREAK) + r"\n*")


def is_anthropic_model(model: str) -> bool:
    """True if *model* routes to Anthropic (explicit cache_control applies).

    Matches the direct ``anthropic/…`` prefix, bare ``claude-…`` names, and the
    Copilot-proxied ``…/claude-…`` entries — but NOT ``openrouter/anthropic/…``
    (OpenRouter proxies Anthropic but does not honour our cache_control blocks;
    treat it as automatic-only to avoid sending blocks that get dropped).
    """
    m = model.lower()
    if m.startswith("openrouter/"):
        return False
    return m.startswith("anthropic/") or "claude" in m


def is_openai_model(model: str) -> bool:
    """True if *model* routes to OpenAI proper (automatic caching + routing key).

    ``openai/…`` and bare ``gpt-…``/``o1``/``o3`` names. Copilot entries proxy
    OpenAI through ``api.githubcopilot.com`` and are handled as ``copilot/…`` by
    the caller's model string, so they are excluded here.
    """
    m = model.lower()
    if m.startswith("openrouter/") or m.startswith("copilot/"):
        return False
    return (
        m.startswith("openai/")
        or m.startswith("gpt-")
        or re.match(r"^o[0-9]", m) is not None
    )


def strip_sentinel(text: str) -> str:
    """Remove the cache-break sentinel (and its padding) from *text*."""
    if CACHE_BREAK not in text:
        return text
    return _SENTINEL_RE.sub("\n\n", text).strip()


def _split_on_sentinel(text: str) -> tuple[str, str]:
    """Split *text* into (stable, dynamic) at the first sentinel.

    Returns ``(text, "")`` when the sentinel is absent — the whole thing is
    treated as the stable prefix (safe: the whole system prompt is cacheable).
    """
    if CACHE_BREAK not in text:
        return text, ""
    stable, dynamic = text.split(CACHE_BREAK, 1)
    return stable.rstrip(), dynamic.lstrip()


def _mark_system_message_anthropic(msg: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a system *msg* split into cached-stable + dynamic blocks.

    The content becomes a list of Anthropic-style text blocks; litellm carries
    the ``cache_control`` on the stable block through to the Anthropic API. If
    there is no dynamic remainder the whole system prompt is one cached block.
    """
    content = msg.get("content")
    # Only handle plain-string system content — if a caller already sent block
    # lists we leave them untouched (they own their own cache_control).
    if not isinstance(content, str) or not content.strip():
        return msg

    stable, dynamic = _split_on_sentinel(content)
    blocks: list[dict[str, Any]] = [
        {"type": "text", "text": stable, "cache_control": dict(_EPHEMERAL)}
    ]
    if dynamic:
        blocks.append({"type": "text", "text": dynamic})

    out = dict(msg)
    out["content"] = blocks
    return out


def _mark_last_tool_anthropic(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a shallow copy of *tools* with cache_control on the LAST tool.

    Marking the final tool caches the entire ``tools`` prefix (Anthropic caches
    up to and including the marked block). We copy only the last entry so the
    caller's list isn't mutated in place.
    """
    if not tools:
        return tools
    out = list(tools)
    last = dict(out[-1])
    # Prefer marking inside ``function`` (OpenAI tool shape) so litellm's
    # anthropic transform picks it up; fall back to top-level for bare tools.
    if isinstance(last.get("function"), dict):
        fn = dict(last["function"])
        fn["cache_control"] = dict(_EPHEMERAL)
        last["function"] = fn
    else:
        last["cache_control"] = dict(_EPHEMERAL)
    out[-1] = last
    return out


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


def apply_prompt_caching(
    *,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    cache_key: str | None = None,
    extra: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]] | None, dict[str, Any]]:
    """Transform an OpenAI-shaped request for provider prompt caching.

    Args:
        model: resolved model string (e.g. ``anthropic/claude-sonnet-4-5``,
            ``deepseek/deepseek-chat``, ``openai/gpt-4o``).
        messages: OpenAI-format message list (mutated copy returned; input
            is not modified).
        tools: OpenAI-format tool list, or None.
        cache_key: optional routing key (agent name) → OpenAI ``prompt_cache_key``.
        extra: the kwargs dict passed to ``acompletion``; ``prompt_cache_key`` is
            added here for OpenAI. A fresh dict is returned (input not mutated).

    Returns:
        ``(messages, tools, extra)`` ready to hand to ``acompletion``. The
        sentinel is always removed from the outgoing system prompt.
    """
    out_extra = dict(extra or {})

    anthropic = is_anthropic_model(model)
    openai = is_openai_model(model)

    # ── System message ────────────────────────────────────────────────
    new_messages: list[dict[str, Any]] = []
    marked_system = False
    for m in messages:
        if (
            anthropic
            and not marked_system
            and m.get("role") == "system"
            and isinstance(m.get("content"), str)
            and CACHE_BREAK in m["content"]
        ):
            # Only the FIRST system block carries the stable prefix; split it.
            new_messages.append(_mark_system_message_anthropic(m))
            marked_system = True
        elif (
            anthropic
            and not marked_system
            and m.get("role") == "system"
            and isinstance(m.get("content"), str)
            and m["content"].strip()
        ):
            # No sentinel but Anthropic — cache the whole (stable) system prompt.
            new_messages.append(_mark_system_message_anthropic(m))
            marked_system = True
        elif isinstance(m.get("content"), str) and CACHE_BREAK in m["content"]:
            # Non-Anthropic (or already-marked): strip the sentinel so it never
            # reaches the model.
            m2 = dict(m)
            m2["content"] = strip_sentinel(m["content"])
            new_messages.append(m2)
        else:
            new_messages.append(m)

    # ── Last message (task 4962) ──────────────────────────────────────
    # Only with tools: a call with no tools has no later step to read the mark.
    # Not in a request whose caller put its own marks in it: Anthropic refuses
    # more than four, and the caller chose where they go.
    if anthropic and isinstance(tools, list) and tools and not _carries_marks(messages, tools):
        new_messages = _mark_last_message(new_messages)

    # ── Tools ─────────────────────────────────────────────────────────
    new_tools = tools
    if anthropic and tools:
        new_tools = _mark_last_tool_anthropic(tools)

    # ── OpenAI routing key ────────────────────────────────────────────
    if openai and cache_key and "prompt_cache_key" not in out_extra:
        out_extra["prompt_cache_key"] = cache_key

    return new_messages, new_tools, out_extra
