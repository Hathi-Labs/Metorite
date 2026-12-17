"""The step limit and the spend limit of one chat answer (task 6367, Aroh).

Live eval, task 6364: one chat turn made about 13 sub-runs and 73 model
calls, for USD 1.50 in 180 s. No rule bound the model calls or the USD of one
answer across the root run and its sub-runs. This module holds the two
limits. ``_tool_injection._apply_answer_limits`` attaches them.

Rules that bind:

1. **One count for each CHAT answer, and none for any other run.**
   :class:`AnswerCount` lives in the turn of the budget stop
   (``acb_llm.budget_stop.turn_slot``, task 6368). Only the entry of a
   top-level chat answer makes it (:func:`open_answer_count`), and only
   when a limit flag is on for its org: ``run_agent_stream`` (the web chat)
   and a top-level ``run_agent`` with mode "chat" (the WhatsApp chat of
   ``whatsapp_channel.bot_run``, a member's own answer too). Each nested
   run joins the turn of its parent, so the root run, each specialist tool,
   each ``delegate_to_agent`` (its batch path too), ``call_agent``,
   ``call_agents_parallel`` and spawn child of one answer add to ONE count.
   :func:`answer_count` only looks the count up. So a workflow node, a
   batch run of ``/agents/<name>/run`` and a background run
   (``call_agent_background`` is detached) count nothing, and their
   requests go out as before. The count dies with the turn, so it never
   crosses turns, members or orgs.
2. **The step limit.** :class:`AnswerLimitChat` counts each model request.
   When the count has reached ``CHAT_STEP_LIMIT`` (default 20), the next
   request goes out with ``tool_choice`` "none", in a COPY of the options.
   The tools stay in the request, because Anthropic refuses a request whose
   history holds tool calls but has no tools. So requests 1 to 20 go out as
   before, and request 21 asks for the closing answer.
3. **The spend limit.** After each model response, the middleware adds its
   USD. It reads a ``cost`` that the response gives. Else it prices the
   usage tokens with litellm (``cost_per_token``), by the served model of the
   response, else by the model of the run (a tier alias goes through
   ``acb_llm.context.resolve_underlying_model``). The cached input tokens
   (``cache_read_input_token_count``) are priced at the cache-read rate, and
   the cache writes at the cache-write rate. ``input_token_count`` holds
   them too, as the OpenAI usage gives it, so no token is priced twice. With
   no price, or no usage,
   it adds 0 and logs ``chat.spend_unpriced`` once a turn (fail open). For a
   streamed response it reads the usage of the final response, through a
   result hook of the stream. A stream that the client never finishes, and a
   stream with no usage, add 0. At ``CHAT_SPEND_LIMIT_USD`` (default 0.50) or
   above, the next request goes out with ``tool_choice`` "none".
4. **The backup.** :class:`AnswerLimitTools` answers a tool call that still
   comes after a limit (a request past the step limit was sent, or the spend
   reached its limit). The tool does not run, and the model reads
   :data:`STEP_STOP_TEXT` or :data:`SPEND_STOP_TEXT`. **The edge:** on the
   step limit, the tool calls of request 20 still run, and request 21 goes
   out with no tools. On the spend limit, the USD is added when the response
   arrives, so the tool calls of the response that crosses the limit are
   refused.
5. **Logs.** ``chat.step_limit_reached`` and ``chat.spend_limit_reached``,
   once a turn each, with the agent, the count or the USD and the limit. No
   text and no argument goes into a log.
6. **Dark.** ``CHAT_STEP_LIMIT_ORGS`` and ``CHAT_SPEND_LIMIT_ORGS`` (a comma
   list of organization ids, or ``*``) open them. Empty is the default, and
   then the apply attaches nothing. The org is the bound tenant of the run,
   never request input (R5).

Fence: ``tests/unit/test_chat_runaway.py``.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from acb_common import get_logger
from agent_framework import ChatMiddleware, ContextProvider, FunctionMiddleware

_log = get_logger("orchestrator.answer_limits")

SOURCE_ID = "metorite-answer-limits"

#: The key of the count in the turn of the budget stop.
_SLOT = "answer_limits"

DEFAULT_STEP_LIMIT = 20
DEFAULT_SPEND_LIMIT_USD = 0.50

#: The answer of a tool call after the step limit.
STEP_STOP_TEXT = (
    "Stop. The step limit of this answer is reached. Do not call a tool. "
    "Answer the member now with what you have."
)
#: The answer of a tool call after the spend limit.
SPEND_STOP_TEXT = (
    "Stop. The spend limit of this answer is reached. Do not call a tool. "
    "Answer the member now with what you have."
)


def _orgs_on(field_name: str, org: object) -> bool:
    """True when the org list *field_name* names *org*. It fails closed."""
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), field_name, "") or "")
    except Exception:
        return False
    entries = {part.strip().lower() for part in raw.split(",") if part.strip()}
    if not entries:
        return False
    if "*" in entries:
        return True
    if org is None:
        try:
            from acb_common.db import current_tenant

            org = current_tenant()
        except Exception:
            return False
    return str(org or "").strip().lower() in entries


def step_limit_on(org: object = None) -> bool:
    """True when ``CHAT_STEP_LIMIT_ORGS`` names *org*. THE reader.

    *org* defaults to the bound tenant of the run. A reload applies a change.
    """
    return _orgs_on("chat_step_limit_orgs", org)


def spend_limit_on(org: object = None) -> bool:
    """True when ``CHAT_SPEND_LIMIT_ORGS`` names *org*. THE reader."""
    return _orgs_on("chat_spend_limit_orgs", org)


def step_limit() -> int:
    """``CHAT_STEP_LIMIT``. A value that is not a whole number above 0 gives 20."""
    try:
        from acb_common import get_settings

        value = int(getattr(get_settings(), "chat_step_limit", DEFAULT_STEP_LIMIT))
    except Exception:
        return DEFAULT_STEP_LIMIT
    return value if value > 0 else DEFAULT_STEP_LIMIT


def spend_limit_usd() -> float:
    """``CHAT_SPEND_LIMIT_USD``. A value that is not a number above 0 gives 0.50."""
    try:
        from acb_common import get_settings

        value = float(getattr(get_settings(), "chat_spend_limit_usd", DEFAULT_SPEND_LIMIT_USD))
    except Exception:
        return DEFAULT_SPEND_LIMIT_USD
    return value if math.isfinite(value) and value > 0 else DEFAULT_SPEND_LIMIT_USD


@dataclass
class AnswerCount:
    """The model requests and the USD of ONE answer, in all its runs."""

    steps: int = 0
    usd: float = 0.0
    #: The log lines that this turn already wrote, so each goes once.
    logged: set[str] = field(default_factory=set)

    def log_once(self, event: str, **fields: Any) -> None:
        if event in self.logged:
            return
        self.logged.add(event)
        _log.info(event, **fields)


def open_answer_count(org: object = None) -> AnswerCount | None:
    """Open the count of ONE chat answer in the live turn, and give it back.

    Only the entry of a top-level chat answer calls it
    (``executor._open_answer_count``). With both limit flags off for *org*
    it opens nothing and gives None. It fails open."""
    if not (step_limit_on(org) or spend_limit_on(org)):
        return None
    try:
        from acb_llm.budget_stop import turn_slot

        return turn_slot(_SLOT, AnswerCount)
    except Exception:
        return None


def answer_count() -> AnswerCount | None:
    """The count of the chat answer of this context, or None.

    It only looks the count up and never makes one. So a run outside a chat
    answer (a workflow, a batch run, a background run) gets None."""
    try:
        from acb_llm.budget_stop import turn_slot

        return turn_slot(_SLOT)
    except Exception:
        return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) and out >= 0 else None


def _price(
    model: str, prompt: int, completion: int, cached: int = 0, written: int = 0,
) -> float | None:
    """The USD of the tokens on *model* by litellm's price map, or None.

    *prompt* holds all the input tokens, the cached ones too, as the OpenAI
    usage gives them. litellm prices the *cached* part at the cache-read
    rate and the *written* part at the cache-write rate, and the rest at the
    input rate. So no token is priced twice."""
    if not model:
        return None
    try:
        from acb_llm.client import _DYNAMIC_STUB_PRICED_MODELS, token_cost_usd
        from acb_llm.context import resolve_underlying_model

        resolved = resolve_underlying_model(model)
        if resolved in _DYNAMIC_STUB_PRICED_MODELS:
            return None
        # D90 clause 3: the price map is read through acb_llm, never by an
        # import of the vendor SDK here (test_no_direct_ai_vendor_calls.py).
        cost = _number(token_cost_usd(
            resolved, prompt, completion, cached=cached, written=written,
        ))
    except Exception:
        return None
    return cost


#: USD per token (input, output, cache read) of the Aroh served models that
#: the price map BUNDLED with litellm does not hold (task 6367 reopen). litellm
#: fetches its map online at import, and falls back to the bundled copy when
#: the box cannot reach it. Then these models had no price, and the spend
#: limit never bound. The rates are the online map's of 2026-12-17
#: (`vertex_ai/` and `gemini/` alike). A price that the map gives always wins.
#: Fence: tests/unit/test_chat_spend_stream.py.
_FALLBACK_RATES: dict[str, tuple[float, float, float]] = {
    "gemini-4-hydrogen": (1.5e-06, 7.5e-06, 7.5e-08),
    "gemini-4-argon": (4e-06, 2e-05, 2e-07),
}


def _fallback_price(model: str, prompt: int, completion: int, cached: int = 0) -> float | None:
    """The USD of the tokens by :data:`_FALLBACK_RATES`, or None."""
    rates = _FALLBACK_RATES.get(str(model or "").rsplit("/", 1)[-1].strip().lower())
    if rates is None:
        return None
    rate_in, rate_out, rate_cached = rates
    cached = max(0, min(cached, prompt))
    return (prompt - cached) * rate_in + cached * rate_cached + completion * rate_out


def _run_model() -> str:
    """The resolved model or tier of the run on this frame, or ''."""
    try:
        from orchestrator.executor import _active_run_model

        return str(_active_run_model.get(None) or "")
    except Exception:
        return ""


# A bare served name, its family, and the litellm prefix of its price.
_BARE_FAMILIES: tuple[tuple[str, str], ...] = (
    ("gemini-", "vertex_ai"),
    ("deepseek-", "deepseek"),
)


def _resolved(model: str) -> str:
    """The underlying model of a tier alias, or *model*. Never raises."""
    try:
        from acb_llm.context import resolve_underlying_model

        return str(resolve_underlying_model(model) or model)
    except Exception:
        return model


def usd_of(response: Any, run_model: str = "") -> float | None:
    """The USD of one model response, or None when it has no price."""
    usage = getattr(response, "usage_details", None)
    usage = usage if isinstance(usage, Mapping) else {}
    extra = getattr(response, "additional_properties", None)
    extra = extra if isinstance(extra, Mapping) else {}
    spent = any(isinstance(usage.get(k), int) and usage.get(k) > 0
                for k in ("input_token_count", "output_token_count"))
    for raw in (usage.get("cost"), extra.get("cost")):
        cost = _number(raw)
        # A proxy that reports cost 0.0 for spent tokens did not price them.
        if cost is not None and (cost > 0 or not spent):
            return cost
    prompt = usage.get("input_token_count")
    completion = usage.get("output_token_count")
    if not isinstance(prompt, int) and not isinstance(completion, int):
        return None
    prompt = prompt if isinstance(prompt, int) else 0
    completion = completion if isinstance(completion, int) else 0
    cached = usage.get("cache_read_input_token_count")
    cached = min(cached, prompt) if isinstance(cached, int) and cached > 0 else 0
    written = usage.get("cache_creation_input_token_count")
    written = written if isinstance(written, int) and written > 0 else 0
    served = str(getattr(response, "model", "") or "")
    # Task 6367 reopen: a LiteLLM proxy names only the tier alias in the
    # body ("tier-balanced"), and the alias resolves through THIS box's tier
    # map, which is not the router's binding. The proxy headers name the
    # model that served it, and acb_llm.served_family keeps that name. It is
    # the LAST name per alias in this process. That is exact while each proxy
    # group holds one deployment (every eval router config today). A group of
    # two vendors can misprice two overlapping streams. The Aroh Console
    # sends no such header: its body names the served model, so this path
    # stays idle there.
    learned = _learned_model(served or run_model)
    if learned:
        served = learned
    # Task 6367 review: litellm gives the served name with no provider
    # prefix ("gemini-4-hydrogen", "deepseek-chat"), and its price map often
    # holds only the prefixed name. So a bare name also tries the prefix of
    # its family. The run model is a tier alias. It prices the answer only
    # when the reply names no model, or when the alias resolves to the same
    # model as the reply. A tier of another vendor never prices the reply.
    # An unpriced reply gives None, and the caller logs chat.spend_unpriced.
    names = [served] if served else [run_model]
    if served and "/" not in served:
        for family, prefix in _BARE_FAMILIES:
            if served.startswith(family):
                names.append(f"{prefix}/{served}")
        if run_model and _resolved(run_model).endswith(f"/{served}"):
            names.append(run_model)
    for model in names:
        cost = _price(model, prompt, completion, cached, written)
        # A zero price for tokens that were spent is no price (review P2):
        # litellm gives 0.0 for an id it does not know under a known prefix.
        if cost is not None and (cost > 0 or not (prompt or completion)):
            return cost
    # Only when the map priced no name: the fixed rates of the Aroh models
    # (review: the map must win, so this comes after every name).
    for model in (*names, _resolved(run_model) if run_model else ""):
        cost = _fallback_price(model, prompt, completion, cached)
        if cost is not None:
            return cost
    return None


def _learned_model(key: str) -> str | None:
    """The model that served *key* by the proxy headers, or None."""
    if not key:
        return None
    try:
        from acb_llm.served_family import served_model

        return served_model(key)
    except Exception:
        return None


class _Limits:
    """Which limits bind ONE run, and whether the count has reached one."""

    def __init__(self, agent_name: str, *, steps: bool, spend: bool) -> None:
        self.agent = agent_name
        self.steps = steps
        self.spend = spend

    def reached(self, count: AnswerCount, *, past: bool = False) -> str | None:
        """``"step"``, ``"spend"`` or None. With *past*, the step limit
        binds only after a request past it went out (the backup)."""
        if self.steps:
            limit = step_limit()
            if count.steps > limit or (not past and count.steps >= limit):
                return "step"
        if self.spend and count.usd >= spend_limit_usd():
            return "spend"
        return None

    def log(self, count: AnswerCount, reason: str) -> None:
        if reason == "step":
            count.log_once("chat.step_limit_reached", agent=self.agent,
                           count=count.steps, limit=step_limit())
        else:
            count.log_once("chat.spend_limit_reached", agent=self.agent,
                           usd=round(count.usd, 4), limit=round(spend_limit_usd(), 4))


class AnswerLimitChat(ChatMiddleware):
    """Counts each model request, adds its USD, and closes the tools at a limit."""

    def __init__(self, limits: _Limits) -> None:
        self.limits = limits

    async def process(self, context: Any, call_next: Any) -> None:
        count = answer_count()
        if count is not None:
            self._before(count, context)
        # The one call_next of this class: it never sends a second request
        # (test_skill_dry_run.py, the bound of F4.md).
        await call_next()
        if count is not None and self.limits.spend and not getattr(context, "stream", False):
            self._add(count, getattr(context, "result", None))

    def _before(self, count: AnswerCount, context: Any) -> None:
        """Count this request, and close the tools of it at a limit."""
        reason = self.limits.reached(count)
        if reason is not None:
            options = context.options
            base = dict(options) if isinstance(options, Mapping) else {}
            context.options = {**base, "tool_choice": "none"}
            self.limits.log(count, reason)
        count.steps += 1
        if self.limits.spend and getattr(context, "stream", False):
            context.stream_result_hooks.append(self._stream_hook(count))

    def _add(self, count: AnswerCount, response: Any) -> None:
        try:
            usd = usd_of(response, _run_model())
        except Exception:
            usd = None
        if usd is None:
            count.log_once("chat.spend_unpriced", agent=self.limits.agent)
            return
        count.usd += usd

    def _stream_hook(self, count: AnswerCount) -> Any:
        model = _run_model()

        def _hook(response: Any) -> Any:
            try:
                usd = usd_of(response, model)
            except Exception:
                usd = None
            if usd is None:
                count.log_once("chat.spend_unpriced", agent=self.limits.agent)
            else:
                count.usd += usd
            return response

        return _hook


class AnswerLimitTools(FunctionMiddleware):
    """Answers a tool call after a limit, and the tool does not run."""

    def __init__(self, limits: _Limits) -> None:
        self.limits = limits

    async def process(self, context: Any, call_next: Any) -> None:
        count = answer_count()
        reason = None if count is None else self.limits.reached(count, past=True)
        if reason is None:
            await call_next()
            return
        context.result = STEP_STOP_TEXT if reason == "step" else SPEND_STOP_TEXT
        self.limits.log(count, reason)  # type: ignore[arg-type]


class AnswerLimitProvider(ContextProvider):
    """Adds the two middlewares to ONE run of a native MAF agent.

    ``_tool_injection._apply_answer_limits`` attaches it. It adds no tool and
    no instruction. The count is the turn's, not the provider's.
    """

    def __init__(self, agent_name: str, *, steps: bool, spend: bool) -> None:
        super().__init__(SOURCE_ID)
        self.limits = _Limits(agent_name, steps=steps, spend=spend)

    async def before_run(
        self, *, agent: Any, session: Any, context: Any, state: dict[str, Any],
    ) -> None:
        context.extend_middleware(
            SOURCE_ID, [AnswerLimitChat(self.limits), AnswerLimitTools(self.limits)],
        )


__all__ = [
    "SPEND_STOP_TEXT",
    "STEP_STOP_TEXT",
    "AnswerCount",
    "AnswerLimitChat",
    "AnswerLimitProvider",
    "AnswerLimitTools",
    "answer_count",
    "open_answer_count",
    "spend_limit_on",
    "spend_limit_usd",
    "step_limit",
    "step_limit_on",
    "usd_of",
]
