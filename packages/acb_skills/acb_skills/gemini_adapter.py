"""The Gemini adapter: the request shape of a model step when Gemini serves it.

Task 6391 (AROH-GEMINI items 8 and 9, parent task 6388). Way C of the Aroh
rule (Ishaan, D270, 17 Dec 2026): this code changes a request ONLY when the
served model is a Gemini model. A Claude request, and a request of any other
family, leaves this middleware as it came in, byte for byte.

## Why

The task 6364 eval (103 questions, 3 rounds) measured Gemini Hydrogen on
Aroh:

* One Hydrogen step takes about 4 s, and about 2 s at thinking "low".
* In 15% of the Gemini calls, the model asked for one more tool when it
  already had the data. Hydrogen had 15 runaways.
* A customer saw a draft as a code block (17 Dec).

## What changes, for a Gemini step only

1. **Thinking "low" on a step that can pick a tool.** A step that offers
   tools, with a ``tool_choice`` that is not ``"none"``, gets
   ``reasoning_effort: "low"``. litellm sends it to Gemini as
   ``thinkingConfig``.
2. **The default thinking on the answer step.** A step that offers no tool,
   or that sets ``tool_choice: "none"`` (the MAF last round, the closing call
   of task 6369), keeps the default thinking. This middleware adds nothing.
3. **Two prompt rules**, added to the end of the instructions
   (:data:`RULES`). The instructions are the same on each step of a run, so
   the prompt prefix that the vendor caches does not change between steps.

A request that already carries ``reasoning_effort`` keeps it. The chat
"Thinking" and "Max" modes, and the thinking-off of ``AI_REASONING_OFF_AGENTS``,
set it, and this middleware never overrides a choice of the member or of the
operator. The thinking-off comes from ``TierPolicyMiddleware``, so
``executor._with_tier_policy`` puts this middleware INSIDE the tier policy:
the policy writes first.

⚠️ **Bind no mixed Gemini and Claude chain to one tier while this adapter is
on.** The adapter shapes a step before the Router picks the model of the
chain. When Gemini fails and the chain falls back to Claude, that Claude step
gets ``reasoning_effort: "low"``, which turns Claude's thinking on. The Aroh
chains are all Gemini (hydrogen, then 3.8 Flash), and the Metorite chains hold
no Gemini.

## How it knows the served model

The agent sends a tier alias (``tier-balanced``), and the Router picks the
model. ``acb_llm.served_family`` keeps the family that served each tier, for
the life of the process. It learns from two places:

* the answer body of each step (``ChatResponse.model``). The Customer Console
  Router calls the vendor model itself, so its answer names the model. This
  middleware reads it after each step;
* the headers of a LiteLLM proxy (the eval router), which name the alias and
  the model. The response hook of ``acb_llm.attribution`` reads them.

The next step of the run, and each later run on that tier, then knows the
family before it sends.

* The first step on a tier in a new process does not know the family. It
  goes out unchanged, as a Claude step does.
* A name that is not Gemini (Claude, DeepSeek) stores ``"other"``. So when the
  operator moves a tier from Gemini to Claude, at most one step goes out with
  the Gemini shape, and each later step is unchanged. Metorite serves no
  Gemini chat tier, so a Metorite process never learns ``"gemini"`` and never
  changes a request.
* A model name that the agent sends directly (``gemini/gemini-4-hydrogen``)
  needs no answer first.

Fence: ``tests/unit/test_gemini_adapter.py``. It sends a Claude step through
the real OpenAI chat client of MAF, with and without this middleware, and
compares the request bodies byte for byte.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from acb_common import get_logger
from acb_llm.served_family import (
    GEMINI,
    OTHER,
    family_of,
    learn,
    reset,
    served_family,
)

try:  # the middleware base classes; a missing MAF must not break an import
    from agent_framework import ChatMiddleware, ContextProvider
except ImportError:  # pragma: no cover - MAF is a dependency of the orchestrator
    ChatMiddleware = object  # type: ignore[assignment,misc]
    ContextProvider = object  # type: ignore[assignment,misc]

__all__ = [
    "DRAFT_RULE",
    "DRAFT_TOOL",
    "GEMINI",
    "OTHER",
    "PICK_EFFORT",
    "RULES",
    "SOURCE_ID",
    "GeminiAdapter",
    "GeminiAdapterProvider",
    "family_of",
    "learn",
    "picks_tool",
    "reset",
    "served_family",
    "shape",
]

_log = get_logger(__name__)

SOURCE_ID = "metorite-gemini-adapter"

#: The ``reasoning_effort`` of a step that can pick a tool. litellm maps it
#: to ``thinkingLevel: low`` for Gemini 3 and later, and to a small thinking
#: budget for an older Gemini.
PICK_EFFORT = "low"

#: The prompt rules of a Gemini run (task 6391 item 9). Simplified Technical
#: English, as every product text.
RULES = (
    "\n\n## How to finish a turn\n"
    "- When the tool results already hold the data for the answer, answer now. "
    "Do not call another tool.\n"
    "- Do not run the same search or the same tool call again with the same input. "
    "Use the result that you have.\n"
    "- Write prose, messages, email and drafts as plain text. "
    "Never put them in a code block. Use a code block only for code."
)

#: The tool that holds a reply draft (task 6389, comment 729034c0).
DRAFT_TOOL = "compose_reply"

#: The rule for a step that offers :data:`DRAFT_TOOL`. A step without it
#: does not get the rule, so no agent is told to call a tool it does not hold.
DRAFT_RULE = (
    "\n- When you write a reply to an email, put the reply text in the draft "
    "argument of compose_reply. Its card lets the member edit, send or save it "
    "to Drafts. Do not show the reply only in your answer."
)


def picks_tool(options: dict[str, Any]) -> bool:
    """True when a step with *options* can call a tool.

    It offers at least one tool, and its ``tool_choice`` is not ``"none"``.
    """
    if not options.get("tools"):
        return False
    choice = options.get("tool_choice")
    if isinstance(choice, dict):
        choice = choice.get("mode")
    return choice != "none"


def shape(options: dict[str, Any]) -> dict[str, Any]:
    """The options of a Gemini step: a NEW dict, *options* stays as it is.

    It adds :data:`PICK_EFFORT` to a step that can pick a tool, unless the
    step carries a ``reasoning_effort`` already. It adds :data:`RULES` to
    string instructions once.
    """
    shaped = dict(options)
    if picks_tool(shaped) and shaped.get("reasoning_effort") is None:
        shaped["reasoning_effort"] = PICK_EFFORT
    instructions = shaped.get("instructions")
    if isinstance(instructions, str) and instructions and RULES not in instructions:
        rules = RULES + (DRAFT_RULE if _offers(shaped, DRAFT_TOOL) else "")
        shaped["instructions"] = instructions + rules
    return shaped


def _offers(options: dict[str, Any], name: str) -> bool:
    """True when the step offers the tool *name*."""
    from acb_skills.tool_guard import tool_name

    return any(tool_name(t) == name for t in options.get("tools") or [])


def _key(context: Any) -> str:
    """The model key of a step: the model of the options, else the client's."""
    options = context.options if isinstance(context.options, dict) else {}
    model = options.get("model")
    if not model:
        client = getattr(context, "client", None) or getattr(context, "chat_client", None)
        model = getattr(client, "model", None) or getattr(client, "model_id", None)
    return str(model or "")


class GeminiAdapter(ChatMiddleware):  # type: ignore[misc,valid-type]
    """Shapes each model step of ONE run when Gemini serves it.

    A step that Gemini does not serve passes on with the SAME options object,
    so its request does not change. Any fault leaves the step as it came.
    """

    def __init__(self, agent: str = "") -> None:
        self._agent = agent
        self._steps = 0

    async def process(self, context: Any, call_next: Callable[[], Any]) -> None:
        key = ""
        try:
            key = _key(context)
            options = context.options
            if isinstance(options, dict) and served_family(key) == GEMINI:
                shaped = shape(options)
                self._steps += 1
                _log.info(
                    "gemini_adapter.step", agent=self._agent, step=self._steps,
                    picks_tool=picks_tool(options),
                    effort=shaped.get("reasoning_effort"),
                    rules=shaped.get("instructions") != options.get("instructions"),
                )
                context.options = shaped
            if getattr(context, "stream", False) and key:
                context.stream_transform_hooks.append(_learner(key))
        except Exception as exc:  # the adapter never costs a step
            _log.warning("gemini_adapter.skipped", error=type(exc).__name__)
        await call_next()
        if key and not getattr(context, "stream", False):
            learn(key, getattr(context.result, "model", None))


def _learner(key: str) -> Callable[[Any], Any]:
    """A stream hook that learns the served family from the first update
    that names a model. It returns each update unchanged."""
    done = False

    def hook(update: Any) -> Any:
        nonlocal done
        if not done:
            served = getattr(update, "model", None)
            if served:
                done = True
                learn(key, served)
        return update

    return hook


class GeminiAdapterProvider(ContextProvider):  # type: ignore[misc,valid-type]
    """Adds :class:`GeminiAdapter` to ONE run of a native MAF agent.

    The executor attaches it to the run's own view of the agent
    (``agent_with_providers``), never to a shared agent object.
    """

    def __init__(self, agent: str = "") -> None:
        super().__init__(SOURCE_ID)
        self._agent = agent

    async def before_run(
        self, *, agent: Any, session: Any, context: Any, state: dict[str, Any],
    ) -> None:
        context.extend_middleware(SOURCE_ID, [GeminiAdapter(self._agent)])
