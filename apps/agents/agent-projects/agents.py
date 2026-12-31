"""projects-assistant — the AI chat inside the Projects app (WS-27bm).

Spec: ``project-docs/specs/projects_ai_chat.md``.

A native MAF agent whose every tool is a thin wrapper over the gateway's
``/projects/*`` routes, called **as the acting member**: internal bearer plus
``X-User-Email`` from the per-run ContextVar the executor binds. So the agent
inherits the route's rule and nothing else decides authority. It never opens a
database session and never holds SQL (``agent-crm/agents.py`` proved the
shape, and its header carries the reasoning).

The tool surface lives in ``apps/skills/skill-projects``. This file holds the
agent's identity and nothing that could disagree with the skill:

* ``skill_projects.__all__`` is the tool list. ``config.json: own_tool_scope``
  is held equal to it by ``tests/unit/test_projects_agent.py``.
* ``skill_projects.manifest.MANIFEST`` is the route allowlist, and
  ``tests/unit/test_projects_chat_coverage.py`` holds it against the real
  router.

Slice 1 (this file's first version) ships the reads only. The write tools
arrive in S2 and S3 with their confirmation cards, and D-PM-35 keeps the two
hard deletes off the surface until WS-40 answers who may delete.

Registered as a MAF agent named ``projects-assistant``; ``build_agents()`` is
the Dynamic Agent Loader entry point. ⚠️ The directory is ``agent-projects``,
the agent is ``projects-assistant`` — ``local_path`` in ``_AGENT_REGISTRY`` is
the whole mapping.
"""

from __future__ import annotations

import inspect
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from acb_common import get_settings
from acb_common.brand import branded

_INSTRUCTIONS_FILE = Path(__file__).parent / "instructions.md"
INSTRUCTIONS = (
    branded(_INSTRUCTIONS_FILE.read_text(encoding="utf-8"))
    if _INSTRUCTIONS_FILE.exists()
    else "You are the Projects assistant. Answer questions about projects and "
    "tasks with the provided tools, and cite the task number and title."
)

AGENT_NAME = "projects-assistant"

#: WS-39 EM-5: the lines of ``instructions.md`` that change for an org on
#: ``PROJECTS_PLAN_VIEW_ORGS``, as ``(old, new)``. The rules of a milestone are
#: ``tool_packs.MILESTONE_RULES``, the one copy (``milestone_rules``).
_MILESTONE_SWAPS: tuple[tuple[str, str], ...] = (
    (
        """3. Draft the tasks. Every task has a short `key` (t1, t2), a
   verb-plus-object title, an effort in minutes and a due date. A task that
   lacks one of these is not proposed. The owner is optional.""",
        """3. Draft the tasks. Every task has a short `key` (t1, t2) and a
   verb-plus-object title. For a NEW project, a task also needs an effort in
   minutes and a due date, and a task that lacks one is not proposed. For a
   project that exists, send an effort or a date only when you know it. The
   owner is optional.""",
    ),
    (
        """Do not group tasks under parent tasks. To group
   tasks on the card, give each one the optional `phase` label. A phase
   is a display label and never a task. A plan big enough to need groups
   of its own uses sub-projects.
4. Name three ways the plan fails. Pass them as `risks`.
""",
        """The tasks of one result go in one
   milestone, in a project that exists. Use no other parent task. A separate
   area with its own people or its own steps is a sub-project. Only the plan
   of a NEW project takes the optional `phase` label, which is a display
   label and never a task.
4. For a NEW project, name three ways the plan fails. Pass them as `risks`.
""",
    ),
    (
        """An unassigned row
   shows no fit and no hours, and the member can give it an owner on the
   card.""",
        """An unassigned row
   shows no fit and no hours. On the card of a NEW project, the member can
   give it an owner.""",
    ),
    (
        """One card then
   asks to create the project, every task and every link as one batch.""",
        """For a
   NEW project, one more card asks to create the project, every task and every
   link as one batch. For a project that exists, the one press saves the plan.""",
    ),
    (
        """6. `propose_plan` always makes a NEW project. To add tasks to a project
   that exists, never propose a plan with its name. Instead, call
   `create_tasks` with its `full_id`. A plan named like its parent is
   refused.
""",
        """6. With no `into_project_id`, `propose_plan` makes a NEW project. For a
   project that exists, send its `full_id` as `into_project_id`. Never
   propose a plan with the name of the project. A plan with a milestone takes
   no `phase`. The next section holds the rules of a milestone.
""",
    ),
    (
        "Call `get_plan` with the full_id of the goal, epic or\nproject.",
        "Call `get_plan` with the full_id of the goal, milestone\nor task.",
    ),
)


def _milestones_on() -> bool:
    """The plan flag for the tenant of this run (EM-5). It fails closed."""
    from acb_common.plan_view_flag import plan_view_on

    return plan_view_on()


def _instructions() -> str:
    """:data:`INSTRUCTIONS`, or its text with the milestones for an org on the
    plan flag."""
    if not _milestones_on():
        return INSTRUCTIONS
    from acb_skills.tool_packs import milestone_rules

    out = INSTRUCTIONS
    for old, new in _MILESTONE_SWAPS:
        out = out.replace(old, new)
    return f"{out.rstrip()}\n\n## Milestones\n\n{milestone_rules()}"


def _pack_variant(slug: str) -> str:
    """The variant of the tools of pack *slug* for the tenant of this run. The
    cache of ``orchestrator._tool_injection`` keys on it."""
    return "milestones" if slug == "projects-plan" and _milestones_on() else ""

_TOOLS: list[Any] = []
try:
    import skill_projects

    _TOOLS = [getattr(skill_projects, name) for name in skill_projects.__all__]
except ImportError:
    # skill-projects not installed yet — the agent still boots, tool-less,
    # which the registration test reports rather than a silent half-load.
    pass


def _register_agent_tools() -> dict[str, Any]:
    """Tool map for the gateway's direct quick-action calls (importlib path)."""
    return {fn.__name__: fn for fn in _TOOLS}


# ── WS-46 P2: refusals the model reads (projects_agent_parity.md §7.5, §7.6) ──
#
# Each exported tool joins the agent as a strict MAF tool. Two things change,
# and no tool body changes:
#
# 1. Its function is `skill_projects.refusals.refusals_as_text(fn)`. A
#    GatewayRefusal becomes the tool's text answer. MAF would give the model
#    only "Error: Function failed.", and the model could not fix the call.
# 2. Its input model forbids an extra key. The schema the model reads then
#    says `additionalProperties: false`. MAF validates BEFORE the function
#    runs and answers a failure with "Error: Argument parsing failed.", which
#    names nothing. So `_StrictTool.invoke` checks the keys first and answers
#    an unknown one by name. MAF used to drop it in silence, and the call
#    then succeeded without it.
#
# Fences F4 and F5: tests/unit/test_projects_agent_refusals.py. The name,
# the description, the annotation and the tool list stay the same, so
# COVERED_PROJECTS_TOOLS (F6) and own_tool_scope (F7) do not change.


def _strict_model(model: Any) -> Any:
    """*model*, as a subclass that refuses a key it does not declare."""
    from pydantic import ConfigDict

    return type(
        model.__name__,
        (model,),
        {"model_config": ConfigDict(extra="forbid"), "__module__": model.__module__},
    )


_STRICT_TOOL: Any = None


def _strict_tool_class() -> Any:
    """The FunctionTool subclass for this agent's tools, made once."""
    global _STRICT_TOOL
    if _STRICT_TOOL is not None:
        return _STRICT_TOOL
    from agent_framework import SKIP_PARSING, Content, FunctionTool
    from pydantic import ValidationError
    from skill_projects.refusals import bad_value_text, unknown_argument_text

    class _StrictTool(FunctionTool):
        """A tool that answers an argument it does not declare by name."""

        def unknown_arguments(self, arguments: Any) -> list[str]:
            if not isinstance(arguments, Mapping) or self.input_model is None:
                return []
            declared = set(self.input_model.model_fields)
            return sorted(str(k) for k in arguments if k not in declared)

        def visible_arguments(self) -> list[str]:
            return list((self.parameters() or {}).get("properties", {}))

        def hidden_arguments(self, arguments: Any) -> list[str]:
            """Declared keys the schema hides, such as ``importance: Removed``.

            MAF checks the call against the schema too, and the schema now
            says ``additionalProperties: false``. So MAF would refuse a
            hidden key with "Argument parsing failed." The tool declares it
            for one reason: to answer an old call with the words that
            replace it (``skill_projects.priority``). So the tool answers.
            """
            if not isinstance(arguments, Mapping):
                return []
            shown = set(self.visible_arguments())
            return [str(k) for k in arguments if k not in shown]

        async def invoke(
            self,
            *,
            arguments: Any = None,
            context: Any = None,
            tool_call_id: str | None = None,
            skip_parsing: bool = False,
            **kwargs: Any,
        ) -> Any:
            given = arguments
            if given is None and not kwargs and context is not None:
                given = getattr(context, "arguments", None)
            def answer_with(text: Any) -> Any:
                if skip_parsing or self.result_parser is SKIP_PARSING:
                    return text
                return [Content.from_text(str(text))]

            unknown = self.unknown_arguments(given)
            if unknown:
                return answer_with(
                    unknown_argument_text(self.name, unknown, self.visible_arguments())
                )
            if self.hidden_arguments(given):
                # This branch skips MAF's invoke, so it also answers a value
                # that fails validation, as MAF would not.
                try:
                    values = self.input_model.model_validate(dict(given)).model_dump(
                        exclude_unset=True
                    )
                except ValidationError as exc:
                    bad = [str(e["loc"][0]) for e in exc.errors() if e.get("loc")]
                    return answer_with(bad_value_text(self.name, bad))
                answer = self(**values)
                if inspect.isawaitable(answer):
                    answer = await answer
                return answer_with(answer)
            return await super().invoke(
                arguments=arguments,
                context=context,
                tool_call_id=tool_call_id,
                skip_parsing=skip_parsing,
                **kwargs,
            )

    _STRICT_TOOL = _StrictTool
    return _STRICT_TOOL


def _agent_tool(fn: Any) -> Any:
    """*fn* as this agent registers it: refusals as text, strict arguments."""
    from agent_framework import FunctionTool
    from skill_projects.milestones import for_this_org
    from skill_projects.refusals import refusals_as_text

    # EM-5: the wide propose_plan and get_plan, for an org on the plan flag.
    fn = for_this_org(fn)
    wrapped = refusals_as_text(fn)
    name = fn.__name__
    description = fn.__doc__ or ""
    # MAF's own input model, from the signature, and then its strict subclass.
    # One source, so the schema keeps every field, default and hidden field
    # (`importance: Removed`) that MAF would build.
    base = FunctionTool(name=name, description=description, func=wrapped).input_model
    return _strict_tool_class()(
        name=name,
        description=description,
        func=wrapped,
        input_model=_strict_model(base),
    )


# CAL-1a (task 1675): the day planner tools, for the ``calendar-day`` pack.
# They are the My Tasks functions, so no second write path exists. They are NOT
# in ``_TOOLS``: ``skill_projects.__all__``, ``own_tool_scope`` and the specialist's
# own tool list stay as they were. Only ``_agent_tools()`` builds them, and that
# is the builder of the pack (``acb_skills.tool_packs.owner_tools``). Fence:
# ``tests/unit/test_calendar_day_pack.py``.
_CALENDAR_DAY_NAMES: tuple[str, ...] = (
    "my_tasks_add_day_rule",
    "my_tasks_close_my_day",
    "my_tasks_day_digest",
    "my_tasks_delete_day_rule",
    "my_tasks_edit_day_rule",
    "my_tasks_enrich",
    "my_tasks_get_calendar_settings",
    "my_tasks_list_calendar_connections",
    "my_tasks_list_day_rules",
    "my_tasks_list_events",
    "my_tasks_list_schedule",
    "my_tasks_plan_day",
    "my_tasks_replan_day",
    "my_tasks_rollover",
    "my_tasks_schedule",
    "my_tasks_set_one_thing",
    "my_tasks_start_my_day",
    "my_tasks_suggest_title",
    "my_tasks_unschedule",
    "my_tasks_update_calendar_settings",
)
#: P-1b (task 3922): the two tools of the ``mail-tasks`` pack, built the same way.
#: Fence: ``tests/unit/test_my_tasks_p1b_tools.py``.
_MAIL_TASKS_NAMES: tuple[str, ...] = (
    "my_tasks_capture_from_mail",
    "my_tasks_draft_from_mail",
)
#: CAL-6a (task 1680): the two reads of the ``calendar-day-state`` pack, built the
#: same way. In calendar-day they pushed the core pack out of a turn where it fit
#: on main (owner, 2026-11-28). Fence: ``tests/unit/test_day_state_reads.py``.
_CALENDAR_DAY_STATE_NAMES: tuple[str, ...] = (
    "my_tasks_get_day_state",
    "my_tasks_rollover_log",
)
_CALENDAR_DAY_TOOLS: list[Any] = []
try:
    import skill_my_tasks

    _CALENDAR_DAY_TOOLS = [getattr(skill_my_tasks, name)
                           for name in (*_CALENDAR_DAY_NAMES, *_MAIL_TASKS_NAMES,
                                        *_CALENDAR_DAY_STATE_NAMES)]
except ImportError:
    # skill-my-tasks is not installed: the pack is then empty, not broken.
    pass


def _own_tools() -> list[Any]:
    """The tools of the specialist itself: ``skill_projects.__all__``, strict."""
    return [_agent_tool(fn) for fn in _TOOLS]


def _agent_tools() -> list[Any]:
    """The own tools, then the day planner tools of the ``calendar-day`` pack."""
    return [*_own_tools(), *(_agent_tool(fn) for fn in _CALENDAR_DAY_TOOLS)]


def _llm_provider() -> dict[str, Any]:
    """BYOK provider config pointing at the gateway's ``/v1`` (litellm SDK)."""
    settings = get_settings()
    base_url = (
        os.environ.get("LITELLM_BASE_URL", "")
        or getattr(settings, "litellm_base_url", "")
        or "http://127.0.0.1:8080"
    ).rstrip("/")
    api_key = (
        os.environ.get("LITELLM_MASTER_KEY", "")
        or getattr(settings, "litellm_master_key", "")
        or "sk-local"
    )
    return {"type": "openai", "base_url": f"{base_url}/v1", "api_key": api_key}


def build_agents() -> list[Any]:
    """Construct the Projects assistant as a native MAF agent on the gateway's
    ``/v1``. ``OpenAIChatCompletionClient``, not ``OpenAIChatClient``: the
    latter speaks the Responses API, which ``v1_compat`` does not serve."""
    from agent_framework import Agent
    from agent_framework.openai import OpenAIChatCompletionClient
    from acb_llm.attribution import attributed_openai

    prov = _llm_provider()
    client = OpenAIChatCompletionClient(
        # D-AI-4: the app declares a default tier. Balanced, until the rate
        # card is priced (H-42) and the owner picks otherwise (spec §12.3).
        model=os.environ.get("PROJECTS_AGENT_MODEL", "tier-balanced"),
        # Usage slice 1: `attributed_openai` adds the member, app and run to
        # EVERY request, from the run context. A fixed header cannot, because
        # one client serves everyone who chats with this agent.
        async_client=attributed_openai(
            base_url=prov["base_url"],
            api_key=prov["api_key"],
            default_headers={"X-CC-Agent": AGENT_NAME, "X-CC-Source": "chat"},
        ),
    )
    agent = Agent(
        client=client,
        instructions=_instructions(),
        name=AGENT_NAME,
        description=(
            "Projects assistant — reads the Projects app as the member "
            "who is asking: the tree of spaces and projects, a node's "
            "summary, task lists with the app's own filters, one task in "
            "full with its timeline, the member's own work, who could "
            "take a task, a project's vocabulary, the five analytics "
            "reads (stuck, load, throughput, finished, outlook), the team's "
            "capacity (who holds the work, their hours, skills and "
            "at-risk tasks, for a member with HR read access), who fits "
            "a task best and who could help whom (ranked by skill, spare "
            "hours and availability, for the same member), where the plan "
            "interferes with itself (dependencies out of order, late "
            "blockers, parallel work, and for the same member overcommitment, "
            "absence, leaving and work over a ceiling), a table of "
            "tasks or the server's exact groups over them for a "
            "question no analytics read answers, and the "
            "saved reports, rendered now. Creates and updates tasks and "
            "projects, assigns, comments, links, moves, watches, defers "
            "and completes, saves a report, edits the project's statuses, "
            "types, fields and tags, sets a repeat rule, captures a "
            "private task and files the member's own triage. Every write "
            "shows the member a card first and does nothing if they "
            "decline. Archives, restores and moves a project, archives, "
            "merges and bulk-edits tasks, deletes a status, type, field, "
            "tag, view, report, comment or attachment and reverts a "
            "change, one act per card with the counts on the card. Draws a "
            "timeline, a board, a task table and a report as cards, edits "
            "a task or a project from a form in the chat, plans a project "
            "from a goal as an editable plan, and writes a status report. "
            "Reads the calendar, the intake queue, notifications, watchers, "
            "saved views and who may see a project; captures and triages "
            "intake, saves a view and clears the bell. Opens a task, a "
            "project or an app in the member's page. It never deletes a "
            "project or a task."
        ),
        tools=_own_tools(),
    )
    # WS-43d (maf_coding_engine.md §16.3, D86): the sandbox tools join THIS
    # run only, as a per-run view, and only when the broker covers this
    # agent for the run's own organization. Otherwise this is `agent`.
    return [_for_this_run(agent)]


def _for_this_run(agent: Any) -> Any:
    """*agent*, or a per-run view that carries the sandbox tools.

    ``acb_skills.sandbox_tools.attach_for_run`` decides, from the run's own
    tenant. With an empty ``MAF_CODING_SCOPE`` it returns *agent* itself.
    """
    try:
        from acb_skills.sandbox_tools import attach_for_run
    except ImportError:
        return agent
    return attach_for_run(agent, AGENT_NAME)


__all__ = ["AGENT_NAME", "INSTRUCTIONS", "_register_agent_tools", "build_agents"]
