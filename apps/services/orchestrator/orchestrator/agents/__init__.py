"""Specialist sub-agents: Sales, Delivery, HR, Strategy, Triage, Annealer."""
# Re-export the main orchestrator builder from agents.py so callers that do
# `from orchestrator.agents import build_orchestrator_agent` still work even
# though this package shadows the same-named module file.
import importlib
import importlib.util
from pathlib import Path as _Path

# Load orchestrator/agents.py as a distinct module (bypasses this package).
_agents_file = _Path(__file__).parent.parent / "agents.py"
_spec = importlib.util.spec_from_file_location("orchestrator._agents_module", _agents_file)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

build_orchestrator_agent = _mod.build_orchestrator_agent
build_agents = _mod.build_agents
retrieve_entity_context = _mod.retrieve_entity_context
retrieve_sales_context = _mod.retrieve_sales_context
spawn_copilot_agent = _mod.spawn_copilot_agent
delegate_to_agent = _mod.delegate_to_agent
enrich_instructions_with_memory = _mod.enrich_instructions_with_memory
search_timeline = _mod.search_timeline
# WS-62 CF-3: the orchestrator's page tool (tests/unit/test_show_in_app.py).
show_in_app = _mod.show_in_app
# WS-OB GD-7: the guide tools (tests/unit/test_guide_tools.py).
find_guide = _mod.find_guide
show_guide = _mod.show_guide
# WS-67 OA-7c: the persona text of each pack owner's delegation, so that a
# pack swaps the exact text out (``acb_skills.tool_packs.persona_for``).
PACK_DELEGATION_BULLETS = _mod.PACK_DELEGATION_BULLETS
# RSA-2: the persona and docstring text that names a retired owner
# (``_tool_injection._turn_persona`` and ``_retired_tool_swaps``).
RETIRED_PERSONA_SWAPS = _mod.RETIRED_PERSONA_SWAPS
RETIRED_DELEGATE_SWAPS = _mod.RETIRED_DELEGATE_SWAPS
# WS-FIND FIND-6: the standing rule of the persona (find_engine.md §5.4), for
# its fences (tests/unit/test_find_tools.py, evals/trajectories).
FIND_STANDING_RULE = _mod.FIND_STANDING_RULE
# Private by convention, but it is the ONE gateway-/v1/ client factory — the
# declarative builder (orchestrator.declarative) is a second legitimate consumer
# inside this package, and re-exporting beats duplicating the token-precedence
# and identity-header logic it encapsulates.
_make_openai_client = _mod._make_openai_client

__all__ = [
    "build_agents",
    "build_orchestrator_agent",
    "delegate_to_agent",
    "enrich_instructions_with_memory",
    "find_guide",
    "retrieve_entity_context",
    "retrieve_sales_context",
    "search_timeline",
    "show_guide",
    "show_in_app",
    "spawn_copilot_agent",
]
