"""agent-worker -- the internal sub-agent of the spawn tool (WS-67 OA-9).

Spec: ``project-docs/specs/one_assistant_context.md`` §4.5 (OA-9a and OA-9b)
and §6. The main assistant starts a worker for ONE job. A worker only reads.

It is **internal**. It sits in ``gateway.routes.agent._INTERNAL_AGENTS`` and
in no list that a picker or a specialist tool reads. It refuses to run with no
job, and the refusal happens at run time, never at build time: the folder
fences build every agent of this directory with no job
(``subagent_contract.worker_refusal``).

The tools of a worker are the tools of its job (``config.json`` has only the
safe default scope). The executor injects them, and three layers hold the
child to them (§6.5): the parser refuses a bad job, the injection gives the
worker only the job and removes the floor, and **the allow-list pair of
``subagent_contract.child_pin`` is the control that counts**. It takes every
tool that is not in the job out of each model request and refuses a call to
one, so its body never runs. That covers the three floor tools that no opt-out
removes (``ask_questions``, ``emit_generative_ui`` and ``read_attachment``).

OA-9c: a job may also carry pack tools (``Job.pack_tools``). The spawn builds
them on the parent frame with the one guarded builder, read tools only, and
mints a run key for this child. They are the worker's own tools, and the pair
names them too (``subagent_contract.child_allowed``).

A child makes at most ``Job.rounds`` model calls: ``max_iterations`` of one
less, then the one final call that MAF makes with the tools off. The tool loop
has the budget ``Job.loop_budget_s``. A spawn job takes
``subagent_contract.MAX_CHILD_ROUNDS`` (15) and ``CHILD_LOOP_BUDGET_S`` (870 s).
The spawn tool enforces the wall clock ``subagent_contract.JOB_TIMEOUT_S``, and
the loop budget is shorter, so the final call runs before that clock. The
headless AUTO round binds 4 calls and 90 s (``headless_turn.run_worker``),
because its turn has a clock of 120 s. With no job bound, the agent takes the
spawn values.

Exports:
    build_agents() -> list[Agent]
    build_agent()  -> Agent
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from acb_common import get_settings
from acb_common.brand import branded

_INSTRUCTIONS_FILE = Path(__file__).parent / "instructions.md"
INSTRUCTIONS = branded(_INSTRUCTIONS_FILE.read_text(encoding="utf-8")) if _INSTRUCTIONS_FILE.exists() else (
    branded("You are a Metorite sub-agent. Do the one job you are given, only read, and "
    'end with one JSON object {"items": [{"value": ..., "kind": "quoted" | '
    '"inferred", "source": ...}]}.')
)

#: The name the registry, the run allowlist and the usage ledger know.
AGENT_NAME = "worker"

#: The build-time model. The executor replaces it with the tier of the job
#: (``_apply_model_for_maf_agent``), and a ``fast`` job sends this one.
MODEL = "tier-fast"


def _llm_provider() -> dict[str, Any]:
    """BYOK provider config pointing at the gateway's /v1.

    ⚠️ No member header here, on purpose (H-181): one agent serves every
    person. :func:`acb_llm.attribution.attributed_openai` stamps the member,
    the app and the run on EACH request, from the run context.
    """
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


def _fixed_headers() -> dict[str, str]:
    """The fixed headers of the worker's client.

    AUTO-8b-2c (``proactive_agent.md`` §4.4): while
    ``acb_common.run_attribution_scope`` is bound (a headless turn), the
    client sends no fixed ``X-CC-Agent``. The request hook then stamps the
    agent that the executor bound, ``auto.headless``, because a fixed header
    always wins over the stamp. The executor builds the worker for each run,
    on the frame of that run, so the scope of one run never reaches another.
    """
    from acb_common import run_attribution

    headers = {"X-CC-Source": "chat"}
    if run_attribution() is None:
        headers["X-CC-Agent"] = AGENT_NAME
    return headers


def build_agent() -> Any:
    """Construct the worker as a NATIVE MAF agent for the job on this frame.

    With no job bound, the allow-list is empty, so the agent holds no tool at
    all. It never raises: the refusal is ``worker_refusal``, asked at run time.
    """
    from acb_llm.attribution import attributed_openai
    from acb_skills import subagent_contract as sc
    from agent_framework import Agent
    from agent_framework.openai import OpenAIChatCompletionClient

    job = sc.bound_job()
    # OA-9c: the pack tools of the job are the worker's own tools. The spawn
    # built them on the parent frame, read tools only, with this child's key.
    pack_tools = list(job.pack_tools) if job is not None else []
    allowed = sc.child_allowed(job)
    # CAPS-2: the round cap and the loop budget of THIS job. The headless
    # round binds smaller ones than a spawn job.
    rounds = job.rounds if job is not None else sc.MAX_CHILD_ROUNDS
    loop_budget_s = job.loop_budget_s if job is not None else sc.CHILD_LOOP_BUDGET_S

    prov = _llm_provider()
    client = OpenAIChatCompletionClient(
        model=MODEL,
        async_client=attributed_openai(
            base_url=prov["base_url"],
            api_key=prov["api_key"],
            default_headers=_fixed_headers(),
        ),
        # rounds - 1 tool rounds, then MAF's one final call with the tools
        # off: rounds calls in all.
        function_invocation_configuration={
            "max_iterations": rounds - 1,
            "max_duration_seconds": loop_budget_s,
        },
    )
    return Agent(
        client=client,
        instructions=(job.instructions if job is not None else None) or INSTRUCTIONS,
        name=AGENT_NAME,
        description="Internal sub-agent: runs one read-only job and ends with items.",
        tools=pack_tools,
        middleware=sc.child_pin(allowed),
    )


def build_agents() -> list[Any]:
    """Dynamic Agent Loader entry point."""
    return [build_agent()]
