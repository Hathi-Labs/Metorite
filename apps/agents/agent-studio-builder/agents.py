"""Studio Builder - the owner of the ``studio`` tool pack (STU-G1).

Spec: ``project-docs/specs/ai_studio.md`` section 6.2.

This agent is **not a second assistant** (D99, D125). The member talks to
Mira only. The pack machinery (``acb_skills.tool_packs.owner_tools``) reads
:func:`_agent_tools` from this module, and the main assistant holds those
tools in a Studio turn. The tools are in ``acb_skills.studio_tools`` and this
module keeps no copy. They call the Studio routes over HTTP as the member,
and take no org or member argument. The builder tools keep no draft. The
package tools (STU-G1c) save a draft and publish it. The workflow tool
(STB-6a) lists or reads the workflows of the organization and writes nothing.
The two workflow writes (STB-6b) publish, roll back, pause and turn on a
workflow. They form the second pack of this owner, ``studio-workflows``.
PAR-8a adds seven tools to that pack: the runs, the check and the parts of a
workflow, a run, the make, rename, copy and delete of a workflow, a change of
the draft by the workflow helper, and the code modules.
The share of a skill with the organization (WS-STU J2d) is one tool, in the
third small pack of this owner, ``studio-share``. The repair of a skill and
its undo (WS-TOF TOF-3a F12c) are two tools, in the pack ``studio-repair``.
The acts of the Custom Apps of the App Workshop (PAR-9) are six tools of
``acb_skills.custom_app_tools``, in the pack ``studio-apps``.
The four approval tools for the organization (WS-STU J2b-3a) ask for, list,
approve and reject the approval of an app version. They are in the pack
``studio-approvals``. The install tool (PAR-9b, task 4816) joins that pack. It
installs an app for the organization or a group, after one card. The ask of an
admin to connect (STU-I8b-2, task 3298) joins it too.
The view tool (WS-STU AF-10b-3) lists, saves, changes, shares and deletes the
saved views of an app. It is the one tool of the pack ``studio-views``.
The two code tools (WS-STU G16a, task 4787) read and change the TS and TSX
files of the draft of an app. They are the pack ``studio-code``, and only a
member with the code right gets them.
The look tool (WS-STU LOOK-4c-1, task 5074) checks the look of the first page
of the draft of an app. It is the one tool of the pack ``studio-look``.
The version tool (WS-STU BRAIN-4a, task 6662) lists the saved versions of the
draft of an app and restores one after one card. The backups tool (STU-MCP S5,
task 6734) lists, restores and deletes the data backups of an app. They are the
two tools of the pack ``studio-history``.
The people tool (WS-STU SHARE-3a-3b, task 6701) lists who can use an app, and
shares or unshares it with people after one card. It also gives or takes a role in
the app (SHARE-1c-3b). It is the one tool of the pack ``studio-people``.
The writer tool (WS-STU J7-CHAT, task 5031) says who can write code, changes that
list and pauses code, for an admin, after one card. It is the one tool of the
pack ``studio-writers``.

It never runs as an agent. The name "studio-builder" is in no agent list: not
the registry, the picker, a specialist tool or the registry block. Only the
pack loader reads its folder, from ``gateway.routes.agent._PACK_OWNER_AGENTS``.
A hand-off to it, and a run of it, is refused in every run
(``tool_packs.pack_only_refusal``). ``build_agents()`` stays because the
folder fences build each agent folder (``tests/unit/test_agent_voice.py``).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from acb_common import get_settings
from acb_common.brand import branded
from acb_skills.custom_app_tools import CUSTOM_APP_TOOLS
from acb_skills.studio_tools import (
    STUDIO_APPROVAL_TOOLS,
    STUDIO_ART_TOOLS,
    STUDIO_CODE_TOOLS,
    STUDIO_HISTORY_TOOLS,
    STUDIO_LOGO_TOOLS,
    STUDIO_LOOK_TOOLS,
    STUDIO_PACKAGE_TOOLS,
    STUDIO_PEOPLE_TOOLS,
    STUDIO_RECORD_TOOLS,
    STUDIO_REPAIR_TOOLS,
    STUDIO_SHARE_TOOLS,
    STUDIO_SKILL_TOOLS,
    STUDIO_TOOLS,
    STUDIO_VIEW_TOOLS,
    STUDIO_WORKFLOW_ACT_TOOLS,
    STUDIO_WORKFLOW_LEVEL_TOOLS,
    STUDIO_WORKFLOW_TOOLS,
    STUDIO_WORKFLOW_WRITE_TOOLS,
    studio_workflow_run,
)
from acb_skills.studio_writer_tools import STUDIO_WRITER_TOOLS

_INSTRUCTIONS_FILE = Path(__file__).parent / "instructions.md"
INSTRUCTIONS = (
    branded(_INSTRUCTIONS_FILE.read_text(encoding="utf-8"))
    if _INSTRUCTIONS_FILE.exists()
    else "You hold the AI Studio builder tools. You are not a second assistant."
)

_TOOLS = [*STUDIO_TOOLS, *STUDIO_SKILL_TOOLS, *STUDIO_PACKAGE_TOOLS, *STUDIO_RECORD_TOOLS,
          *STUDIO_WORKFLOW_TOOLS, *STUDIO_WORKFLOW_WRITE_TOOLS, *STUDIO_WORKFLOW_ACT_TOOLS,
          *STUDIO_WORKFLOW_LEVEL_TOOLS,
          *STUDIO_SHARE_TOOLS,
          *STUDIO_REPAIR_TOOLS, *CUSTOM_APP_TOOLS, *STUDIO_APPROVAL_TOOLS, *STUDIO_VIEW_TOOLS,
          *STUDIO_CODE_TOOLS, *STUDIO_LOOK_TOOLS, *STUDIO_LOGO_TOOLS, *STUDIO_ART_TOOLS,
          *STUDIO_HISTORY_TOOLS, *STUDIO_PEOPLE_TOOLS, *STUDIO_WRITER_TOOLS]


def _register_agent_tools() -> dict[str, Any]:
    """Tool map for the gateway's direct calls (importlib path)."""
    return {fn.__name__: fn for fn in _TOOLS}


def _agent_tools() -> list[Any]:
    """Each tool as the agent registers it. The pack reads this list.

    Task 6794: the run of a workflow refuses an argument that it does not declare,
    so a wrong name for ``safe`` never starts a real run."""
    from acb_skills.pack_tool_guard import strict_tool

    return [strict_tool(fn) if fn is studio_workflow_run else fn for fn in _TOOLS]


def _llm_provider() -> dict[str, Any]:
    """BYOK provider config pointing at the gateway's /v1."""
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
    """Construct the Studio Builder as a native MAF agent (as ``agent-crm`` does)."""
    from acb_llm.attribution import attributed_openai
    from agent_framework import Agent
    from agent_framework.openai import OpenAIChatCompletionClient

    prov = _llm_provider()
    client = OpenAIChatCompletionClient(
        model=os.environ.get("STUDIO_AGENT_MODEL", "tier-balanced"),
        async_client=attributed_openai(
            base_url=prov["base_url"],
            api_key=prov["api_key"],
            default_headers={"X-CC-Agent": "studio-builder", "X-CC-Source": "chat"},
        ),
    )
    return [
        Agent(
            client=client,
            instructions=INSTRUCTIONS,
            name="studio-builder",
            description=(
                "Owns the studio tool pack: draft, patch, validate and outline an "
                "AI Studio app manifest, list the actions an app may use, save, "
                "publish and delete the app, save, publish, pause and list the skills of a member, "
                "and read the records of a package. Three write tools add, change and "
                "delete a record, and each asks the member first. One read tool lists "
                "the workflows of the organization or reads one. Two write tools "
                "publish, roll back, pause and turn on a workflow. Four approval tools "
                "ask for, list, approve and reject the approval of an app version "
                "for the organization. One install tool installs an app for the organization "
                "or a group. One ask tool asks an admin to connect what an app needs, or "
                "withdraws that ask. One view tool lists, saves, changes, shares and "
                "deletes the saved views of an app. Two code tools read and change the "
                "code files of the draft of an app. One look tool checks the look of the "
                "first page of the draft of an app."
            ),
            tools=_agent_tools(),
        )
    ]


__all__ = ["INSTRUCTIONS", "_agent_tools", "_register_agent_tools", "build_agents"]
