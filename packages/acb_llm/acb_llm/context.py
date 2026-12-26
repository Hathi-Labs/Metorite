"""Context-window management + automatic model fallback (ADR-008 follow-up).

Most email-assistant inbox work runs on a cheap "assistant" tier model (e.g.
DeepSeek chat). Two failure modes have to be handled before a request reaches
the provider:

1. **Context overflow.** A prompt (long thread + knowledge base + every rule
   instruction) can exceed the assistant model's input window, so the provider
   rejects the call. We resolve the *underlying* model behind a tier alias, look
   up its real context window, and truncate/compress the input to fit *before*
   the call.

2. **The cheap model can't do the job.** Even within budget, a small model may
   mis-classify or hard-fail. The caller supplies a more powerful *fallback*
   model; on a context-length error (or any hard failure) we retry once on the
   fallback, re-fitting the input to that model's (usually larger) window.

This keeps the common path cheap while still getting an answer out of the hard
emails. The fitting + fallback logic lives here so every in-gateway LLM call
(rule classification, drafting, …) can share one implementation.
"""
from __future__ import annotations

import asyncio
import contextlib
import sys
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from acb_common import get_logger

from acb_llm.message_compress import compress_message_content
from acb_llm.message_hygiene import strip_placeholder_lines
from acb_llm.model_limits import get_limits

# Stats from the most recent assemble_run_context() call in THIS async
# context (audit CX6). Eviction was entirely silent to the user — quality
# just degraded as oldest turns dropped. The executor reads this right after
# composing a run's input and surfaces a progress line when turns were
# dropped, without changing the assembler's return contract.
last_fit_stats: ContextVar[dict[str, Any] | None] = ContextVar(
    "acb_llm_last_fit_stats", default=None,
)

_log = get_logger("acb_llm.context")


def _infer_app_source(max_depth: int = 12) -> str | None:
    """Infer the originating app from the call stack, for activity attribution.

    Walks up the stack for the first frame whose module lives under
    ``gateway.routes.<app>`` and returns ``<app>`` (e.g. ``email``, ``tasks``).
    This is what makes every app observable WITHOUT touching its call sites —
    a new app under ``routes/<name>/`` is attributed automatically. Returns
    ``None`` when no such frame is found (e.g. an agent run, whose ``source``
    already rides the run context). Never raises.
    """
    marker = ".routes."
    try:
        frame = sys._getframe(2)  # skip this fn + acompletion_with_fallback
    except Exception:  # noqa: BLE001
        return None
    depth = 0
    while frame is not None and depth < max_depth:
        mod = frame.f_globals.get("__name__", "")
        idx = mod.find(marker)
        if idx != -1:
            rest = mod[idx + len(marker):]
            app = rest.split(".", 1)[0].strip()
            if app:
                return app
        frame = frame.f_back
        depth += 1
    return None

#: The one turn bound of the chat path (task 5883). The token budget binds
#: first in any real chat, so this is only a hard stop for a pathological
#: thread. It was 50 here (the assembler) and 400 in the executor's string
#: path, so a long thread lost its old turns to a count while the window
#: still had room. The executor reads it.
#:
#: 1000 and not more: the assembler counts the tokens on the event loop, and
#: that count costs about one second for each 450,000 tokens.
MAX_HISTORY_TURNS = 1000

# Model limits (context window, max output) resolve through ONE place:
# acb_llm.model_limits.get_limits — imported at the top of this module, and the
# home of the fallback window table and the default window that used to sit
# here. Import them from there, not from this module.

# Substrings litellm / providers use when the prompt is too long for the model.
_CONTEXT_OVERFLOW_MARKERS = (
    "context length", "context_length", "context window", "maximum context",
    "context_length_exceeded", "too many tokens", "reduce the length",
    "input is too long", "prompt is too long", "string too long",
    "please reduce", "exceeds the maximum",
)

# Chars per token for the heuristic estimator (English prose ≈ 4).
_CHARS_PER_TOKEN = 4
# Trimmed-message marker so a truncated prompt reads as deliberately shortened.
_TRUNCATION_MARKER = "\n\n[… content truncated to fit the model context window …]\n\n"


def resolve_underlying_model(model: str) -> str:
    """Resolve a gateway tier alias (``tier-fast`` / ``-balanced`` / ``-powerful``)
    to the concrete litellm model string it currently routes to; pass an explicit
    ``provider/model`` (or any unknown value) through unchanged.

    Reads ``acb_llm.client._TIER_MODEL`` at call time so runtime tier changes
    (Settings UI) take effect immediately."""
    m = (model or "").strip()
    if not m:
        return m
    try:
        from acb_llm.client import _TIER_ALIAS_MAP, _TIER_MODEL
        tier_id = _TIER_ALIAS_MAP.get(m)
        if tier_id:
            return _TIER_MODEL.get(tier_id, m)
    except Exception:
        pass
    return m


def context_window_for(model: str) -> int:
    """Best-effort *input*-token budget for ``model`` (a tier alias or a
    concrete litellm model id).

    With routing on, a tier's window is the Router's: the least window over
    the live chain that serves the tier (task 5883,
    ``acb_llm.model_limits._router_limits``). Without it, or before the first
    read:

    For tier aliases (``tier-fast`` / ``tier-balanced`` / ``tier-powerful``)
    the backing model is resolved dynamically via ``resolve_underlying_model``,
    which reads ``acb_llm.client._TIER_MODEL``.  ``_TIER_MODEL`` is populated
    from ``infra/litellm/config.yaml`` + ``tier_overrides.yaml`` at import time
    and updated immediately by :func:`acb_llm.client.set_tier_model` whenever
    the Settings UI changes a tier assignment.  No hardcoded context-window
    values for tier aliases — the budget always tracks the currently-configured
    model.

    Thin wrapper over :func:`acb_llm.model_limits.get_limits`, which owns the
    resolution order and the sources. Kept as the input-side entry point
    because callers and tests import it from here; use ``get_limits`` directly
    when you also need ``max_output`` or the provenance of a number.

    Always returns a positive integer.
    """
    return get_limits(model).context_window


def count_message_tokens(messages: list[dict[str, Any]], model: str = "") -> int:
    """Estimate the prompt token count of a chat ``messages`` list. Uses
    litellm's tokenizer for the resolved model when available, else a chars/4
    heuristic plus a small per-message envelope allowance."""
    resolved = resolve_underlying_model(model) if model else ""
    if resolved:
        try:
            from litellm import token_counter
            n = token_counter(model=resolved, messages=messages)
            if n:
                return int(n)
        except Exception:
            pass
    total = 0
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            total += len(content)
    # +~8 tokens/message for role + delimiters (OpenAI chat-format overhead).
    return max(1, total // _CHARS_PER_TOKEN) + 8 * max(1, len(messages))


def fit_messages_to_context(
    messages: list[dict[str, Any]],
    model: str,
    *,
    max_output_tokens: int = 1024,
    safety_margin: int = 512,
) -> tuple[list[dict[str, Any]], bool]:
    """Shrink ``messages`` so they fit ``model``'s input window, reserving room
    for the completion (``max_output_tokens``) and a small ``safety_margin``.

    Returns ``(messages, truncated)``. When already within budget the original
    list is returned untouched. Otherwise the longest string ``content`` is
    repeatedly trimmed (keeping a head + tail around a marker) until the prompt
    fits. System/developer messages are protected: they are only trimmed when
    no other message has trimmable content left (a degraded persona beats a
    provider 4xx, but only as the last resort — audit CX5).

    This is also the last stop before ``acompletion`` for ``acb_llm.client``,
    so it applies the shared message hygiene (task 1787): no empty text block,
    and no litellm placeholder line in a stored turn. It does NOT set the
    empty content of a tool-call turn. That value depends on the vendor, and
    the gateway and the Router own it. A list that is already clean comes back
    as the same object."""
    from acb_llm.message_hygiene import clean_model_messages

    _cleaned = clean_model_messages(messages, set_tool_call_content=False)
    if _cleaned != messages:
        messages = _cleaned
    budget = context_window_for(model) - max_output_tokens - safety_margin
    if budget < 1024:
        # Pathologically small window (or huge max_tokens): the requested
        # completion cannot coexist with a usable prompt, so budget against a
        # floor-sized completion instead. The old ``window * 3 // 4`` rescue
        # produced an unsatisfiable request by construction (prompt at 3/4
        # window + the untouched max_tokens > window — audit CX3). The /v1
        # choke point clamps the actual max_tokens to the room left after the
        # prompt (gateway ``_fit_context_window``), keeping this consistent.
        budget = max(1024, context_window_for(model) - 1024 - safety_margin)

    if count_message_tokens(messages, model) <= budget:
        return messages, False

    out: list[dict[str, Any]] = [dict(m) for m in messages]
    truncated = False
    # Bounded passes; each pass removes ~30% of the longest message, so the
    # prompt converges on the budget quickly without an unbounded loop.
    for _ in range(24):
        if count_message_tokens(out, model) <= budget:
            break
        # Prefer trimming non-system content (the big user payload / tool
        # results), keeping the persona/instructions intact (audit CX5).
        idx, longest = -1, 0
        for i, msg in enumerate(out):
            if msg.get("role") in ("system", "developer"):
                continue
            content = msg.get("content")
            if isinstance(content, str) and len(content) > longest:
                idx, longest = i, len(content)
        if idx < 0 or longest <= len(_TRUNCATION_MARKER) + 200:
            # No trimmable non-system content left — last resort: allow the
            # system block itself rather than ship an over-budget prompt.
            idx, longest = -1, 0
            for i, msg in enumerate(out):
                content = msg.get("content")
                if isinstance(content, str) and len(content) > longest:
                    idx, longest = i, len(content)
            if idx < 0 or longest <= len(_TRUNCATION_MARKER) + 200:
                break  # nothing meaningful left to trim
        content = out[idx]["content"]
        body_len = len(content) - (len(_TRUNCATION_MARKER) if _TRUNCATION_MARKER in content else 0)
        keep = max(200, int(body_len * 0.7))
        # Structure-aware: preserve an email thread's newest message / JSON
        # shape instead of slicing mid-structure; falls back to the prior
        # head+tail char-slice on anything unrecognized (never regresses).
        out[idx]["content"] = compress_message_content(
            content, keep, marker=_TRUNCATION_MARKER,
        )
        truncated = True

    if truncated:
        _log.info(
            "acb_llm.context_fitted",
            model=model,
            budget=budget,
            final_tokens=count_message_tokens(out, model),
        )
    return out, truncated


def is_context_overflow_error(exc: BaseException) -> bool:
    """True when ``exc`` looks like a provider rejecting an over-long prompt."""
    s = str(exc).lower()
    return any(mark in s for mark in _CONTEXT_OVERFLOW_MARKERS)


async def acompletion_with_fallback(
    *,
    model: str,
    fallback_model: str = "",
    messages: list[dict[str, Any]],
    max_tokens: int = 1024,
    temperature: float = 0.2,
    source: str | None = None,
    feature: str | None = None,
    job: str | None = None,
    **extra: Any,
) -> tuple[Any, str]:
    """Run a chat completion on ``model``, fitting the input to its context
    window first; on a context-overflow error (or any hard failure) retry once
    on ``fallback_model`` with the input re-fit to that model's window.

    The fallback is skipped when it is empty or resolves to the same underlying
    model as the primary. Returns ``(response, used_model)`` where
    ``used_model`` is the concrete litellm id that produced the answer. Raises
    the last error if every attempt fails.

    ``source`` overrides the stack-inferred attribution (see
    ``_infer_app_source``) for activity/cost tagging. Needed by callers whose
    real identity isn't recoverable from the calling module's dotted path —
    e.g. Custom Apps: every app's AI call runs through the SAME
    ``gateway.routes.apps.runtime`` module regardless of which app slug made
    it, so stack inspection can only ever resolve the shared package name
    (``"apps"``), never the individual app. Passing ``source=f"app:{slug}"``
    explicitly is the only way to get per-app cost attribution.

    ``feature`` names this call for the usage report, as ``email.draft``
    (AI-call attribution, 2026-10-10). It is a code constant of the shape
    ``<app>.<feature>``, and it binds the run context's ``agent`` for this
    call alone, through ``acb_common.automation_agent_scope``. A chat agent
    the task already holds keeps its own name. It never reaches litellm or
    the Router payload.

    ``job`` names the kind of work: ``structured``, ``writing`` or
    ``judgement`` (task 1128). :mod:`acb_llm.jobs` turns it into the
    request settings, and its docstring holds the table. A ``thinking`` or
    ``reasoning_effort`` that the caller sends itself wins. Two guards run
    for every call, with a job or not: JSON mode gets the word "json"
    (:func:`acb_llm.jobs.ensure_json_word`), and an empty answer logs
    ``acb_llm.empty_answer`` (:func:`acb_llm.jobs.note_empty_answer`).
    """
    _source = source if source is not None else _infer_app_source()
    if not feature:
        return await _complete_with_fallback(
            model=model, fallback_model=fallback_model, messages=messages,
            max_tokens=max_tokens, temperature=temperature, source=_source,
            job=job, extra=extra,
        )
    from acb_common._log import automation_agent_scope

    with automation_agent_scope(feature):
        return await _complete_with_fallback(
            model=model, fallback_model=fallback_model, messages=messages,
            max_tokens=max_tokens, temperature=temperature, source=_source,
            job=job, extra=extra,
        )


async def _complete_with_fallback(
    *,
    model: str,
    fallback_model: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    temperature: float,
    source: str | None,
    extra: dict[str, Any],
    job: str | None = None,
) -> tuple[Any, str]:
    """The body of :func:`acompletion_with_fallback`, with ``source`` resolved."""
    import litellm as _litellm
    from litellm import acompletion

    from acb_llm.client import (
        _emit_usage,
        _ensure_keys_loaded,
        call_credentials,
        ensure_model_registered,
    )
    from acb_llm.jobs import (
        apply_job,
        ensure_json_word,
        note_empty_answer,
        params_for_model,
    )

    _source = source
    # Task 1128: the job sets thinking and the cap floor, before the fit,
    # because the fit reserves the cap. Both arms then send the same request.
    max_tokens, extra = apply_job(job, max_tokens=max_tokens, extra=extra)
    messages = ensure_json_word(messages, extra.get("response_format"))

    # ── H-171: our own Router bills this, or nobody does ────────────────
    #
    # 🔴 **The product's own AI was never metered.** This function called
    # litellm directly, so the apps runtime, the email automation, the
    # assistants and the agents spent our vendor account and billed nobody.
    # `ROUTER_SERVING_ENABLED` did not change that, because the Router was not
    # on this path — only `/v1/chat/completions` was.
    #
    # ⚠️ **The tier goes through untouched and the caller's `fallback_model`
    # is IGNORED here.** Callers already pass `tier-fast` and friends, and the
    # Console has a ranked `tier_binding` chain an operator maintains. Running
    # this function's two-attempt loop as well would be a second opinion about
    # failover, decided by whichever call site was edited last.
    #
    # ⚠️ **D57.7 — a routed call that fails, FAILS.** Nothing below this
    # block runs when routing is on. Falling back to local litellm would
    # restore the unbilled path exactly when the Console is refusing to be
    # paid, which is the one moment it must not.
    from acb_llm.routed import completion_on_router, refuse_direct_arm, routing_is_on

    if routing_is_on():
        fitted_for_router, _ = fit_messages_to_context(
            messages, model, max_output_tokens=max_tokens,
        )
        # The Console drops a thinking parameter that a chain step's model
        # does not take (`customer_console/reasoning.py`), and the Router arm
        # logs an empty answer.
        return await completion_on_router(
            tier=model,
            messages=fitted_for_router,
            max_tokens=max_tokens,
            temperature=temperature,
            source=_source,
            extra=extra,
            job=job,
        )

    # Task 3554: the direct arm runs on a dev box only. Elsewhere this raises
    # `ConsoleRouterUnavailable`, before a key loads or litellm runs.
    refuse_direct_arm("acompletion_with_fallback")
    _litellm.drop_params = True
    _litellm.suppress_debug_info = True
    await _ensure_keys_loaded()

    attempts: list[tuple[str, bool]] = [(model, False)]
    fb = (fallback_model or "").strip()
    if fb and resolve_underlying_model(fb) != resolve_underlying_model(model):
        attempts.append((fb, True))

    last_exc: BaseException | None = None
    for attempt_model, is_fallback in attempts:
        resolved = resolve_underlying_model(attempt_model)
        ensure_model_registered(resolved)
        fitted, was_truncated = fit_messages_to_context(
            messages, attempt_model, max_output_tokens=max_tokens,
        )
        call_extra = params_for_model(extra, resolved)
        # D58.2: each attempt's model may name another provider, so each one
        # takes its key for THAT provider: the platform key with BYOK off, the
        # bound organization's stored key with BYOK on.
        creds = await call_credentials(resolved, call_extra)
        try:
            resp = await acompletion(
                model=resolved, messages=fitted,
                temperature=temperature, max_tokens=max_tokens,
                # A thinking parameter only for a model that takes it.
                **call_extra, **creds,
            )
            if is_fallback:
                _log.info("acb_llm.fallback_succeeded",
                          model=resolved, truncated=was_truncated)
            note_empty_answer(resp, model=resolved, job=job, max_tokens=max_tokens)
            # Usage + cost + live activation. This is the completion path email
            # and the task manager use (client.complete covers agent runs), so
            # emitting here is what makes those apps observable. Best-effort.
            try:
                _emit_usage(resolved, "", resp, source=_source)
            except Exception:  # noqa: BLE001
                pass
            return resp, resolved
        except Exception as exc:
            last_exc = exc
            _log.warning(
                "acb_llm.completion_failed",
                model=resolved,
                is_fallback=is_fallback,
                overflow=is_context_overflow_error(exc),
                will_fallback=(not is_fallback and len(attempts) > 1),
                error=str(exc)[:200],
            )
            continue

    raise last_exc or RuntimeError("LLM completion failed (no attempts made)")


# ── The three bounds of a model stream (WS-17 EM-T17 PR-A) ─────────────────
# `email_app_master_plan.md` §17.3.7. Before them a stream had no timeout: a
# provider that sent no chunk, or stopped half-way, held the email composer
# open with no end (§17.1.3, cause S1). With routing off, this path calls
# litellm directly, so no Router bound covers it (H-287). With routing on, it
# streams through the Router (task 3542, `_routed_text`), and the same three
# bounds hold there.
#
# A test makes a bound short by setting the constant. `_stream_text` reads
# each one at call time for that reason. Fence: tests/unit/test_llm_stream_bounds.py.

#: No chunk at all, counted from the call. Reason `model_slow`.
STREAM_FIRST_CHUNK_S = 45.0
#: A gap between two chunks. ANY chunk resets it, a `reasoning_content` chunk
#: too, because a reasoning model thinks before it writes. Reason `model_stalled`.
STREAM_IDLE_S = 30.0
#: The whole stream, counted from the call. Reason `model_timeout`.
STREAM_TOTAL_S = 150.0


class StreamTimeout(TimeoutError):
    """A model stream passed one of its three bounds.

    ``reason`` is the code that the email route sends to the composer, and
    ``bound`` names the bound. Both are code constants, never model text.
    """

    reason = "model_timeout"
    bound = "total"

    def __init__(self, bound_s: float, *, model: str = "") -> None:
        super().__init__(f"model stream passed its {self.bound} bound of {bound_s}s")
        self.bound_s = bound_s
        self.model = model


class StreamFirstChunkTimeout(StreamTimeout):
    """No chunk arrived inside ``STREAM_FIRST_CHUNK_S``."""

    reason = "model_slow"
    bound = "first_chunk"


class StreamIdleTimeout(StreamTimeout):
    """No chunk arrived inside ``STREAM_IDLE_S`` after the one before."""

    reason = "model_stalled"
    bound = "idle"


class StreamTotalTimeout(StreamTimeout):
    """The stream ran past ``STREAM_TOTAL_S``."""

    reason = "model_timeout"
    bound = "total"


async def acompletion_stream_text(
    *,
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int = 1024,
    temperature: float = 0.2,
    on_delta: Any = None,
    feature: str | None = None,
    first_chunk_s: float | None = None,
    idle_s: float | None = None,
    total_s: float | None = None,
    job: str | None = None,
    source: str | None = None,
    **extra: Any,
) -> tuple[str, str]:
    """Streaming counterpart of :func:`acompletion_with_fallback` for callers
    that want the TEXT (not the response object) plus live deltas.

    Fits the input to ``model``'s window, streams the completion, and awaits
    ``on_delta(kind, text)`` for every chunk — ``kind`` is ``"reasoning"``
    (reasoning-tier models thinking out loud, e.g. deepseek-reasoner's
    ``reasoning_content``) or ``"content"`` (answer text). Returns
    ``(full_content, used_model)``.

    No model-fallback chain here: a streaming caller has usually already
    surfaced partial output, so silently restarting on another model would
    duplicate it. On failure the error propagates and the caller decides.
    The email drafters make no second model call. An interactive draft raises
    with copy for the member (task 3541). The rule path returns its NO_DRAFT
    sentinel. ``_llm_compose_assist`` raises for a Router refusal, an outage
    or a stream timeout, and keeps the owner's own text for any other failure.

    Usage is emitted post-stream via ``litellm.stream_chunk_builder`` so
    streamed calls stay visible in observability like non-streamed ones.
    With routing on, the call streams from our Router instead (task 3542,
    :func:`_routed_text`), and the Console meters it.

    ``feature`` names the call, as :func:`acompletion_with_fallback` takes it.
    ``source`` names the app and beats the one that the call stack gives, as
    there too.

    ``job`` names the kind of work (:mod:`acb_llm.jobs`, task 1128), as on
    :func:`acompletion_with_fallback`. It sets thinking and the cap floor,
    adds the word "json" to a JSON-mode request, and drops a thinking
    parameter that the model does not take. A stream that ends with no text
    logs ``acb_llm.empty_answer``, and the caller keeps its own rule for it.

    ``first_chunk_s``, ``idle_s`` and ``total_s`` bound the stream. ``None``
    takes the module constant. A stream past a bound raises a
    :class:`StreamTimeout` subclass, and the caller decides what to do.
    """
    _source = source or _infer_app_source()
    bounds = {"first_chunk_s": first_chunk_s, "idle_s": idle_s, "total_s": total_s}
    if not feature:
        return await _stream_text(
            model=model, messages=messages, max_tokens=max_tokens,
            temperature=temperature, on_delta=on_delta, source=_source,
            extra=extra, job=job, **bounds,
        )
    from acb_common._log import automation_agent_scope

    with automation_agent_scope(feature):
        return await _stream_text(
            model=model, messages=messages, max_tokens=max_tokens,
            temperature=temperature, on_delta=on_delta, source=_source,
            extra=extra, job=job, **bounds,
        )


def _stream_timed_out(
    cls: type[StreamTimeout], bound_s: float, *, model: str, chunks: int,
    started: float,
) -> StreamTimeout:
    """Log the bound that a stream passed, and build its typed timeout.

    The line holds the bound, the model and counts. It holds no prompt and no
    model text, because both are tenant text.
    """
    elapsed_ms = int((asyncio.get_running_loop().time() - started) * 1000)
    _log.warning(
        "acb_llm.stream_timeout", bound=cls.bound, bound_s=bound_s,
        reason=cls.reason, model=model, chunks=chunks, elapsed_ms=elapsed_ms,
    )
    return cls(bound_s, model=model)


async def _close_stream(response: Any) -> None:
    """Close a stream that passed a bound. Best-effort, and bounded too."""
    close = getattr(response, "aclose", None)
    if close is None:
        return
    # The timeout is the answer, so a close that fails changes nothing.
    with contextlib.suppress(Exception):
        await asyncio.wait_for(close(), timeout=1.0)


async def _routed_text(
    *,
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    temperature: float,
    on_delta: Any,
    source: str | None,
    extra: dict[str, Any],
    first_chunk_s: float | None,
    idle_s: float | None,
    total_s: float | None,
    job: str | None,
) -> tuple[str, str]:
    """The streaming arm when routing is on: it STREAMS from our Router.

    Task 3542. :func:`acb_llm.routed.stream_on_router` reads the Router's
    frames (CP-4b), and each delta goes to ``on_delta`` as it comes: the
    reasoning first, then the content, as :func:`_stream_text` sends them.
    The three bounds are the ones of :func:`_stream_text`, read at call time
    from the same constants. ANY data frame resets the idle bound, the role
    frame and the usage frame too. A keepalive comment is not a frame, so it
    does not.

    The Console meters the stream (``acb_llm.routed``, the note above
    :data:`~acb_llm.routed.MAX_STREAM_FRAME_BYTES`). So this arm emits no
    usage, as :func:`_complete_with_fallback` emits none on its routed arm.

    ⚠️ D57.7: a routed call that fails, FAILS. ``RoutedRefusal`` and
    ``ConsoleRouterUnavailable`` propagate, and nothing falls back to litellm.
    The ``finally`` closes the Router stream on every exit: a bound, an error,
    and a cancel from the caller (the member closed the composer).
    """
    from acb_llm.jobs import note_empty_answer
    from acb_llm.routed import stream_on_router

    fitted, _ = fit_messages_to_context(messages, model, max_output_tokens=max_tokens)
    first_s = STREAM_FIRST_CHUNK_S if first_chunk_s is None else first_chunk_s
    gap_s = STREAM_IDLE_S if idle_s is None else idle_s
    whole_s = STREAM_TOTAL_S if total_s is None else total_s
    loop = asyncio.get_running_loop()
    started = loop.time()
    total_deadline = started + whole_s
    frames = stream_on_router(
        tier=model, messages=fitted, max_tokens=max_tokens,
        temperature=temperature, source=source, extra=extra, job=job,
    )
    content_parts: list[str] = []
    count = 0
    used = ""
    finish: str | None = None
    usage: dict[str, Any] | None = None
    # The bound of the next wait: the first frame, then the gap after each one.
    # The open of the stream is part of the first wait, as on the direct arm.
    phase_deadline, phase_cls, phase_s = started + first_s, StreamFirstChunkTimeout, first_s
    try:
        while True:
            deadline = min(phase_deadline, total_deadline)
            try:
                frame = await asyncio.wait_for(
                    frames.__anext__(), timeout=max(0.0, deadline - loop.time()))
            except StopAsyncIteration:
                break
            except TimeoutError:
                if total_deadline <= phase_deadline:
                    raise _stream_timed_out(
                        StreamTotalTimeout, whole_s, model=model, chunks=count,
                        started=started) from None
                raise _stream_timed_out(
                    phase_cls, phase_s, model=model, chunks=count,
                    started=started) from None
            phase_deadline = loop.time() + gap_s
            phase_cls, phase_s = StreamIdleTimeout, gap_s
            count += 1
            used = frame.model or used
            finish = frame.finish_reason or finish
            usage = frame.usage or usage
            # Progress is best-effort, as on the direct arm. A cancel is not an
            # Exception, so it still ends the call.
            if frame.reasoning and on_delta is not None:
                with contextlib.suppress(Exception):
                    await on_delta("reasoning", frame.reasoning)
            if frame.content:
                content_parts.append(frame.content)
                if on_delta is not None:
                    with contextlib.suppress(Exception):
                        await on_delta("content", frame.content)
    finally:
        # Every exit. At the end of the stream it is already closed, and this
        # does nothing. After a cancel in `on_delta` it closes the Router
        # stream, which the stream generator does in its own `finally`.
        await _close_stream(frames)
    used = used or model
    text = "".join(content_parts)
    if not text.strip():
        # A blank stream is a failure that the caller reads as "no draft".
        # Log it, as the direct arm does. The line holds no text.
        note_empty_answer(
            {"model": used, "usage": usage,
             "choices": [{"message": {"content": text}, "finish_reason": finish}]},
            model=used, job=job, max_tokens=max_tokens)
    return text, used


async def _stream_text(
    *,
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    temperature: float,
    on_delta: Any,
    source: str | None,
    extra: dict[str, Any],
    first_chunk_s: float | None = None,
    idle_s: float | None = None,
    total_s: float | None = None,
    job: str | None = None,
) -> tuple[str, str]:
    """The body of :func:`acompletion_stream_text`, with ``source`` resolved.

    Three bounds end a stream that hangs (§17.3.7). ``first_chunk_s`` counts
    from the call to the first chunk, and the open of the stream is part of
    it. ``idle_s`` counts from each chunk to the next. ``total_s`` counts from
    the call to the end. ``None`` takes the module constant at call time.
    """
    import litellm as _litellm
    from litellm import acompletion

    from acb_llm.client import (
        _emit_usage,
        _ensure_keys_loaded,
        call_credentials,
        ensure_model_registered,
    )
    from acb_llm.jobs import (
        apply_job,
        ensure_json_word,
        is_empty_answer,
        note_empty_answer,
        params_for_model,
    )

    _source = source
    # Task 1128: the job sets thinking and the cap floor, before the fit.
    max_tokens, extra = apply_job(job, max_tokens=max_tokens, extra=extra)
    messages = ensure_json_word(messages, extra.get("response_format"))

    # ── Task 3541: the streaming arm goes through our Router too ─────────
    #
    # 🔴 Production, 2026-11-16 07:20 UTC: the email reply draft, one of the
    # two callers that stream (with compose assist), called DeepSeek directly
    # with the gateway's own key. That
    # account had no balance, so each draft failed. The Router, which serves
    # every other call and bills it (H-171), had moved off DeepSeek, so chat
    # still worked. This arm was one of the bypasses of task 2449.
    #
    # ⚠️ The same switch as :func:`_complete_with_fallback`. With routing off,
    # the stream below runs on a dev box only (task 3554).
    from acb_llm.routed import refuse_direct_arm, routing_is_on

    if routing_is_on():
        return await _routed_text(
            model=model, messages=messages, max_tokens=max_tokens,
            temperature=temperature, on_delta=on_delta, source=_source,
            extra=extra, first_chunk_s=first_chunk_s, idle_s=idle_s,
            total_s=total_s, job=job,
        )

    refuse_direct_arm("acompletion_stream_text")
    _litellm.drop_params = True
    _litellm.suppress_debug_info = True
    await _ensure_keys_loaded()

    resolved = resolve_underlying_model(model)
    ensure_model_registered(resolved)
    extra = params_for_model(extra, resolved)
    fitted, _was_truncated = fit_messages_to_context(
        messages, model, max_output_tokens=max_tokens,
    )
    first_s = STREAM_FIRST_CHUNK_S if first_chunk_s is None else first_chunk_s
    gap_s = STREAM_IDLE_S if idle_s is None else idle_s
    whole_s = STREAM_TOTAL_S if total_s is None else total_s
    # D58.2: the key per call (the platform key with BYOK off, the bound
    # organization's stored key with BYOK on). Resolved before the clock
    # starts, so a slow store read does not eat the first-chunk bound.
    creds = await call_credentials(resolved, extra)
    loop = asyncio.get_running_loop()
    started = loop.time()
    total_deadline = started + whole_s
    # The open of the stream counts against the first-chunk bound: a provider
    # that never sends its headers is a model that never sends a chunk.
    open_deadline = min(started + first_s, total_deadline)
    try:
        response = await asyncio.wait_for(
            acompletion(
                model=resolved, messages=fitted,
                temperature=temperature, max_tokens=max_tokens,
                stream=True, **extra, **creds,
            ),
            timeout=max(0.0, open_deadline - loop.time()),
        )
    except TimeoutError:
        cls = StreamTotalTimeout if total_deadline <= started + first_s \
            else StreamFirstChunkTimeout
        raise _stream_timed_out(
            cls, whole_s if cls is StreamTotalTimeout else first_s,
            model=resolved, chunks=0, started=started) from None
    content_parts: list[str] = []
    chunks: list[Any] = []
    stream = response.__aiter__()
    # The bound of the next wait: the first chunk, then the gap after each one.
    phase_deadline, phase_cls, phase_s = started + first_s, StreamFirstChunkTimeout, first_s
    while True:
        deadline = min(phase_deadline, total_deadline)
        try:
            chunk = await asyncio.wait_for(
                stream.__anext__(), timeout=max(0.0, deadline - loop.time()))
        except StopAsyncIteration:
            break
        except TimeoutError:
            await _close_stream(response)
            if total_deadline <= phase_deadline:
                raise _stream_timed_out(
                    StreamTotalTimeout, whole_s, model=resolved,
                    chunks=len(chunks), started=started) from None
            raise _stream_timed_out(
                phase_cls, phase_s, model=resolved, chunks=len(chunks),
                started=started) from None
        # ANY chunk is a sign of life: a reasoning chunk, a role chunk, or a
        # chunk with no choices. Each one resets the gap.
        phase_deadline = loop.time() + gap_s
        phase_cls, phase_s = StreamIdleTimeout, gap_s
        chunks.append(chunk)
        try:
            delta = chunk.choices[0].delta
        except (AttributeError, IndexError):
            continue
        reasoning = getattr(delta, "reasoning_content", None)
        if reasoning and on_delta is not None:
            try:
                await on_delta("reasoning", str(reasoning))
            except Exception:  # noqa: BLE001 — progress is best-effort
                pass
        text_piece = getattr(delta, "content", None)
        if text_piece:
            content_parts.append(str(text_piece))
            if on_delta is not None:
                try:
                    await on_delta("content", str(text_piece))
                except Exception:  # noqa: BLE001
                    pass
    # Rebuild a response object from the chunks so usage/cost accounting fires
    # for streamed calls too. Best-effort — never fail the draft over it.
    rebuilt = None
    try:
        rebuilt = _litellm.stream_chunk_builder(chunks, messages=fitted)
        if rebuilt is not None:
            _emit_usage(resolved, "", rebuilt, source=_source)
    except Exception:  # noqa: BLE001
        pass
    text = "".join(content_parts)
    if not text.strip():
        # A blank stream is a failure that the caller reads as "no draft".
        # Log it, as the non-streaming arm does.
        note_empty_answer(
            rebuilt if rebuilt is not None and is_empty_answer(rebuilt)
            else {"model": resolved},
            model=resolved, job=job, max_tokens=max_tokens)
    return text, resolved


# ── Server-side run-context assembler (C2) ──────────────────────────────────
# The single INPUT-side context builder. Before this, each orchestrator path
# re-sliced the client-sent history with its own COUNT cap (12/16/20/50 msgs)
# and char-truncation, none token-aware, and non-chat callers (API/webhook) got
# no history at all because nothing rebuilt it server-side. This routes them all
# through one token-budgeted assembler. See specs/context_assembly_c2.md.


def _dedupe_current_turn(
    history: list[dict[str, Any]], current_message: str,
) -> list[dict[str, Any]]:
    """Drop a trailing history entry equal to the current user turn.

    Server-side equivalent of route.ts's ``withoutCurrentTurn`` — so the model
    never sees the prompt twice, regardless of whether the caller already
    excluded it. Only strips a *trailing* user turn (the just-sent one).
    """
    if not history or not current_message.strip():
        return history
    last = history[-1]
    if (
        str(last.get("role")) == "user"
        and str(last.get("content") or "").strip() == current_message.strip()
    ):
        return history[:-1]
    return history


def assemble_run_context(
    *,
    system_context: str = "",
    history: list[dict[str, Any]] | None = None,
    current_message: str = "",
    model: str = "",
    max_output_tokens: int = 1024,
    history_loader: Callable[[], list[dict[str, Any]]] | None = None,
    max_turns: int = MAX_HISTORY_TURNS,
    reserve_tokens: int = 0,
) -> list[dict[str, Any]]:
    """Assemble a token-budgeted OpenAI-format ``messages`` list for a run.

    One server-side assembler for every chat / agent-run path, replacing the
    six divergent client-history slicers in the executor (C2). Steps:

    1. **Source of history.** Use ``history`` when it has content. When empty
       AND ``history_loader`` is supplied (the server holds a ``thread_id``),
       rebuild it from the store via the loader — this is what gives non-chat
       callers (API/webhook/external) the SAME history as the browser client,
       which previously got none.
    2. **Dedupe the current turn** (server-side ``withoutCurrentTurn``).
    3. **Assemble** ``[system?] + history[-max_turns:] + current`` in OpenAI
       shape; only ``user``/``assistant``/``system`` roles with content survive.
    4. **Token-budget fit** via :func:`fit_messages_to_context` — token-aware
       fitting REPLACES the old blind count caps (``max_turns`` remains only as
       a cheap upper bound applied before the token pass).

    ``reserve_tokens`` is input room that the caller sends outside these
    messages: the agent's instructions and its tool schemas. The fit takes it
    off the budget, so the request still fits when those are added.
    Fence: tests/unit/test_context_assembly.py.

    Pure function: DB access is injected via ``history_loader`` so ``acb_llm``
    keeps no dependency on the gateway. Never raises for empty inputs — returns
    at least the current user turn (and system, if any).
    """
    reserve_tokens = max(0, int(reserve_tokens or 0))
    src = list(history or [])
    if not src and history_loader is not None:
        try:
            loaded = history_loader() or []
            if isinstance(loaded, list):
                src = loaded
        except Exception as exc:
            _log.warning("acb_llm.history_loader_failed", error=str(exc))

    src = _dedupe_current_turn(src, current_message)

    messages: list[dict[str, Any]] = []
    if system_context.strip():
        messages.append({"role": "system", "content": system_context.strip()})

    hist_turns: list[dict[str, Any]] = []
    for m in src[-max_turns:]:
        role = str(m.get("role") or "user")
        content = str(m.get("content") or "")
        if role == "assistant":
            # A stored turn may hold litellm's placeholder line. Drop it, so
            # the model does not copy it (task 1787).
            content = strip_placeholder_lines(content)
        content = content.strip()
        if content and role in ("user", "assistant", "system"):
            hist_turns.append({"role": role, "content": content})

    current_turn = (
        {"role": "user", "content": current_message.strip()}
        if current_message.strip() else None
    )

    # Reset per-call so a caller can never read a PREVIOUS run's pressure
    # stats from this async context (both exits below overwrite as needed).
    last_fit_stats.set({"dropped_turns": 0, "char_truncated": False})

    if not model:
        # No window to fit to — return the full assembly (count cap only).
        out = messages + hist_turns
        if current_turn:
            out.append(current_turn)
        return out

    # Token-budget windowing. Two-stage, because fit_messages_to_context only
    # TRIMS the single longest message per pass — great for the email shape
    # (one huge body) but it can't converge on a many-medium-turn chat
    # transcript. So first DROP whole oldest history turns until the assembly
    # fits, THEN let fit_messages_to_context handle any remaining oversized
    # single message (e.g. one giant pasted block). System context + the
    # current turn are never dropped — only historical turns.
    budget = context_window_for(model) - max_output_tokens - 512 - reserve_tokens
    budget = max(1024, budget)
    tail = [current_turn] if current_turn else []

    def _fits(first: int) -> bool:
        return count_message_tokens(messages + hist_turns[first:] + tail, model) <= budget

    # Task 5883: the first turn to keep, by a binary search. The count of a
    # suffix never grows as the suffix gets shorter, so this keeps exactly
    # the turns that the old one-by-one drop kept. It costs a few counts and
    # not one count for each dropped turn, which matters at 1000 turns.
    dropped = 0
    if hist_turns and not _fits(0):
        lo, hi = 1, len(hist_turns)
        while lo < hi:
            mid = (lo + hi) // 2
            if _fits(mid):
                hi = mid
            else:
                lo = mid + 1
        dropped = lo
        hist_turns = hist_turns[lo:]

    assembled = messages + hist_turns + ([current_turn] if current_turn else [])
    fitted, truncated = fit_messages_to_context(
        assembled, model, max_output_tokens=max_output_tokens + reserve_tokens,
    )
    last_fit_stats.set({"dropped_turns": dropped, "char_truncated": truncated})
    if truncated or dropped:
        _log.info(
            "acb_llm.run_context_fitted",
            model=model,
            turns=len(assembled),
            dropped_turns=dropped,
            char_truncated=truncated,
            from_loader=(not history and history_loader is not None),
        )
    return fitted
