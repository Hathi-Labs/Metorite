"""The names that the measure shares about the email assistant (WS-67 OA-5, OA-7h).

OA-5 built the email tool pack here as an EVAL fixture: it changed the
orchestrator that the real factory built. OA-7 shipped the real pack
(``acb_skills.tool_packs``), and OA-7h removed the fixture. The ``pack`` arm
now sets the real flag ``TOOL_PACKS`` and ``TOOL_PACKS_ORGS`` in the eval
process (``run.pack_flag``), and the real run loads the pack.

What stays is the set of names that ``run.py`` and ``checks.py`` share:

* :data:`EA`, the agent that the delegation arm calls and that a hand-off
  for setup work still reaches on the pack arm.
* :data:`DELEGATE_TOOL`, the orchestrator's specialist tool for that agent.
* :func:`email_tool_names`, the tools in the agent's ``own_tool_scope``. The
  checks use it to find the email tool calls of a run.
* :data:`REFUSED`, the answer of the OA-5 fixture to a hand-off. The real
  pack uses the same text (``tool_packs._EMAIL_DELEGATION_REFUSED``), and
  ``tests/unit/test_tool_packs_choice.py`` pins the two equal. So the file
  stays for that fence.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

EA = "email-assistant"
ORCHESTRATOR = "orchestrator"
#: The orchestrator's specialist tool for the email assistant.
DELEGATE_TOOL = "email_assistant"
#: The answer to a hand-off to the email assistant while the run holds both
#: email packs. The measure runs with ``email`` alone, so it sees no such text.
REFUSED = (
    "Not run. In this chat the email tools are yours: call them yourself. "
    "No email agent exists to hand the task to."
)
EA_DIR = Path(__file__).resolve().parents[2] / "apps" / "agents" / "agent-email-assistant"

#: The other two owners of a pack (WS-67 OA-8e). Their agents are the CRM
#: assistant (``crm-records``) and the Projects assistant (four packs).
CRM = "crm-assistant"
PROJECTS = "projects-assistant"
#: Every owner whose packs the work scenarios turn on.
OWNERS = (EA, CRM, PROJECTS)
#: The owner of the ``studio`` pack (TS-5a). It is NOT in :data:`OWNERS`: it has
#: no specialist tool and no ``config.json``, so no hand-off check reads it. Its
#: tool names come from ``SKILL_FAMILIES`` (:func:`studio_tool_names`).
STUDIO = "studio-builder"
#: The specialist tool of each owner in the delegation arm.
DELEGATE_TOOLS = {owner: owner.replace("-", "_") for owner in OWNERS}
_DIRS = {
    EA: EA_DIR,
    CRM: Path(__file__).resolve().parents[2] / "apps" / "agents" / "agent-crm",
    PROJECTS: Path(__file__).resolve().parents[2] / "apps" / "agents" / "agent-projects",
}


def email_config() -> dict[str, Any]:
    return json.loads((EA_DIR / "config.json").read_text(encoding="utf-8"))


def email_tool_names() -> frozenset[str]:
    """The email assistant's own tools, as ``own_tool_scope`` names them."""
    return frozenset(email_config().get("own_tool_scope") or ())


def owner_tool_names(owner: str) -> frozenset[str]:
    """The own tools of *owner*, as its ``config.json`` names them."""
    config = json.loads((_DIRS[owner] / "config.json").read_text(encoding="utf-8"))
    return frozenset(config.get("own_tool_scope") or ())


def studio_tool_names() -> frozenset[str]:
    """The tools of every pack of the Studio builder, read from ``SKILL_FAMILIES``.

    ``owner_tool_names`` reads a ``config.json``, and this owner has none. The
    set holds the 23 tools of ``studio``, the two of ``studio-workflows``, the
    two of ``studio-repair``, the one of ``studio-share``, the six of
    ``studio-apps`` (PAR-9), the six of ``studio-approvals`` (J2b-3a, PAR-9b
    and STU-I8b-2), the one of ``studio-views`` (AF-10b-3), the three of
    ``studio-code`` (G16a, G16c-1) the one of ``studio-look`` (LOOK-4c-1), the one of ``studio-logo`` (STU-LOGO)
    the one of ``studio-history`` (BRAIN-4a) and the one of ``studio-people`` (SHARE-3a-3b)
    and the one of ``studio-writers`` (J7-CHAT), so an unknown tool
    of the family never maps to email."""
    from acb_skills.skill_families import SKILL_FAMILIES

    return frozenset(name for family in SKILL_FAMILIES.values()
                     if str(family.get("owner")) == STUDIO for name in family["tools"])
