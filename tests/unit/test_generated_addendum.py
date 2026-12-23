"""WS-23 S3 — generated addendum + prepared (OFF) fail-closed default profile.

Three claims, per specs/skills_registry.md §4 S3:

1. **The addendum is generated from the section registries.** The prose in
   ``acb_skills.addendum`` is ordered, family-tagged data; every section's
   gate tools must belong to its declared family (drift gate — a family's
   prose can never describe another family's tools), and the wrapper both
   runtimes call (``_build_injected_tools_addendum``) plus the catalog's
   cost-measurement seam are the SAME code path.
2. **A scoped agent's addendum contains no disabled-family section** —
   asserted END TO END through ``_inject_agent_tools`` on a Copilot-shaped
   agent: the system message that lands in the run context is checked, not
   just the builder.
3. **The fail-closed default profile is prepared, not flipped.**
   ``DEFAULT_PROFILE`` is sane data; ``SKILLS_FAIL_CLOSED`` ships OFF (today's
   ``None`` fail-open sentinel — rule 3); when ON, unscoped agents resolve to
   core ∪ DEFAULT_PROFILE instead of everything, scoped agents unchanged.
   The flip itself is OWNER-GATED (work_plan.md §6) and never exercised
   outside tests.

Same conventions as ``test_skill_toggle_enforcement.py``: import the SUT
modules directly, no live DB, loaders monkeypatched on the module.
"""
from __future__ import annotations

import sys
import types
from typing import Any

import orchestrator._tool_injection as ti
import orchestrator.executor  # noqa: F401 (before any patch, tests/_kept_fakes.py)
import pytest
from acb_skills import addendum as ad
from acb_skills import skill_families as sf

from tests.unit._decide_flag import (
    decide_tool_on,  # noqa: F401 — module-scoped autouse, the flag ON
)

MEMORY_TOOLS = set(sf.SKILL_FAMILIES["memory"]["tools"])

#: D85 and D129: every agent but the root dev agent loses the shell tools,
#: a personal one too. These tests pin the S3 rules over the WHOLE floor, so
#: the fixture below gives the fake agent its shell tools back, as a sandbox
#: cover does (D130). A cover keeps the host ``install_dependency`` from a
#: tenant run (task 4619), so the fixture gives that back too. The block itself
#: is ``test_shared_agent_shell_tools.py``.
_PERSONAL = {"sharing": {"instancing": "personal"}}
_REAL_WITHHELD_SHELL_TOOLS = ti._withheld_shell_tools
_REAL_HOST_INSTALL_WITHHELD = ti._host_install_withheld


@pytest.fixture(autouse=True)
def _whole_floor(monkeypatch):
    """The fake agent holds the whole floor. Every other name keeps D85."""
    def _withheld(agent_name, agent_config):
        if agent_name == "fake-copilot":
            return frozenset()
        return _REAL_WITHHELD_SHELL_TOOLS(agent_name, agent_config)

    monkeypatch.setattr(ti, "_withheld_shell_tools", _withheld)

    def _install(agent_name, agent_config):
        if agent_name == "fake-copilot":
            return frozenset()
        return _REAL_HOST_INSTALL_WITHHELD(agent_name, agent_config)

    monkeypatch.setattr(ti, "_host_install_withheld", _install)


# ── 1. The section registries source from SKILL_FAMILIES (drift gate) ──────

def test_section_gate_tools_belong_to_their_declared_family() -> None:
    for registry_name, registry in (
        ("FULL_SECTIONS", ad.FULL_SECTIONS),
        ("COMPACT_SECTIONS", ad.COMPACT_SECTIONS),
        ("MANDATORY_LINES", ad.MANDATORY_LINES),
    ):
        for entry in registry:
            assert entry.family in sf.SKILL_FAMILIES, (
                f"{registry_name}: unknown family {entry.family!r}"
            )
            fam_tools = set(sf.SKILL_FAMILIES[entry.family]["tools"])
            for tool in entry.gate:
                assert tool in fam_tools, (
                    f"{registry_name}: section tagged {entry.family!r} is "
                    f"gated on {tool!r}, which that family does not own — "
                    f"prose and registry have drifted"
                )


def test_every_narrowable_family_with_prose_keeps_it() -> None:
    """memory / history / coding each own addendum prose in both variants;
    'workflows' deliberately has NONE (the trio has never been described in
    the addendum — S3 preserved content verbatim; adding prose is a separate
    content decision flagged in the spec)."""
    owned_full = {s.family for s in ad.FULL_SECTIONS}
    owned_compact = {s.family for s in ad.COMPACT_SECTIONS}
    for fam in ("memory", "history", "coding"):
        assert fam in owned_full, f"{fam} lost its full-addendum section"
        assert fam in owned_compact, f"{fam} lost its compact section"
    assert "workflows" not in owned_full | owned_compact, (
        "a workflows section appeared — deliberate content change; update "
        "the spec's decision note and this pin together"
    )


def test_wrapper_delegates_to_the_renderer() -> None:
    """Injection's cached wrapper == the renderer, byte for byte — one text
    source (the S1 catalog wires the same wrapper, so measured cost = real
    cost by construction)."""
    ti._build_injected_tools_addendum.cache_clear()
    for is_sub in (False, True):
        for scope in (None, frozenset(ti._CORE_STANDARD_TOOL_NAMES)):
            assert ti._build_injected_tools_addendum(
                is_sub_agent=is_sub, effective_scope=scope,
            ) == ad.render_injected_tools_addendum(
                is_sub_agent=is_sub, effective_scope=scope,
                registry_block=ti._build_registry_block(),
            )


def test_catalog_measurement_uses_the_injection_wrapper() -> None:
    """The gateway seam the catalog measures with IS the injection builder."""
    from gateway.routes import integrations_skills as gis
    ti._build_injected_tools_addendum.cache_clear()
    scope = frozenset(ti._CORE_STANDARD_TOOL_NAMES)
    assert gis._addendum_for_scope(scope) == ti._build_injected_tools_addendum(
        effective_scope=scope
    )


# ── 2. No disabled-family section, end to end through injection ────────────

class _FakeCopilotAgent:
    """Matches the GitHubCopilotAgent shape: ``_tools`` list + a
    ``_default_options`` dict whose system_message receives the addendum."""

    def __init__(self) -> None:
        self.name = "fake-copilot"
        self._tools: list[Any] = []
        self._default_options: dict[str, Any] = {}


_REAL_IMAGE_WITHHELD = ti._image_withheld


@pytest.fixture()
def _injection_env(monkeypatch):
    # WS-VOX VOX-3: analyze_image is per org. These runs pin the surface of a
    # lit org (the dark case is in test_attachment_analyze_image.py).
    monkeypatch.setattr(ti, "_image_withheld", lambda: frozenset())
    monkeypatch.setenv("AGENT_PERMISSION_MODE", "approve_all")
    monkeypatch.delenv("SKILLS_FAIL_CLOSED", raising=False)
    fake_apps = types.ModuleType("orchestrator.app_tools")
    fake_apps.load_app_action_tools = lambda name: []  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "orchestrator.app_tools", fake_apps)
    fake_wf = types.ModuleType("orchestrator.workflow_tools")
    fake_wf.load_workflow_tools = lambda name: []  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "orchestrator.workflow_tools", fake_wf)


def _addendum_of(agent: _FakeCopilotAgent) -> str:
    msg = agent._default_options.get("system_message")
    assert isinstance(msg, dict), "addendum never reached the system message"
    return msg.get("content") or ""


def test_disabled_family_section_absent_from_run_system_message(
    monkeypatch, _injection_env
) -> None:
    """The S3 acceptance, end to end: disable 'memory' and the addendum that
    lands in the agent's system message (what the run context stores) has no
    memory section AND no memory tool among the injected set."""
    monkeypatch.setattr(
        ti, "_load_disabled_skill_families",
        lambda name: frozenset({"memory"}),
    )
    agent = _FakeCopilotAgent()
    ti._inject_agent_tools([agent], tool_scope=None, agent_name="fake-copilot",
                           agent_config=_PERSONAL)
    text = _addendum_of(agent)
    assert "### Memory & knowledge graph" not in text
    assert "recall_org" not in text and "save_agent_memory" not in text
    injected = {
        getattr(getattr(t, "func", t), "__name__", "") for t in agent._tools
    }
    assert not (injected & MEMORY_TOOLS)
    # Core-floor prose survives whatever is disabled (rule 2).
    for present in ("### Web access", "### Workspace & file writing",
                    "### Inter-agent delegation"):
        assert present in text


def test_enabled_families_keep_their_sections_end_to_end(
    monkeypatch, _injection_env
) -> None:
    monkeypatch.setattr(
        ti, "_load_disabled_skill_families", lambda name: frozenset()
    )
    agent = _FakeCopilotAgent()
    ti._inject_agent_tools([agent], tool_scope=None, agent_name="fake-copilot",
                           agent_config=_PERSONAL)
    text = _addendum_of(agent)
    for section in ("### Memory & knowledge graph", "### Conversation history",
                    "### GitHub code search", "### Runtime dependencies"):
        assert section in text


# ── 3. DEFAULT_PROFILE data sanity + the OFF/ON switch ─────────────────────

def test_default_profile_families_all_exist() -> None:
    assert set(sf.DEFAULT_PROFILE) <= set(sf.SKILL_FAMILIES)
    assert "core" in sf.DEFAULT_PROFILE
    assert "memory" in sf.DEFAULT_PROFILE  # the evidence-based general family
    # The specialised families stay out — per-agent scope/toggle only.
    assert "history" not in sf.DEFAULT_PROFILE
    assert "coding" not in sf.DEFAULT_PROFILE


def test_default_profile_tools_is_the_union_of_its_families() -> None:
    expected: set[str] = set()
    for slug in sf.DEFAULT_PROFILE:
        expected |= set(sf.SKILL_FAMILIES[slug]["tools"])
    assert sf.default_profile_tools() == frozenset(expected)
    assert MEMORY_TOOLS <= sf.default_profile_tools()


def test_fail_closed_ships_off(monkeypatch) -> None:
    """No env var ⇒ OFF ⇒ today's fail-open None sentinel (rule 3 — proven
    alongside the S2 byte-identical regression, which runs in this state)."""
    monkeypatch.delenv("SKILLS_FAIL_CLOSED", raising=False)
    assert ti._skills_fail_closed() is False
    assert ti._resolve_injected_scope(None) is None
    monkeypatch.setenv("SKILLS_FAIL_CLOSED", "0")
    assert ti._skills_fail_closed() is False
    monkeypatch.setenv("SKILLS_FAIL_CLOSED", "false")
    assert ti._skills_fail_closed() is False


def test_fail_closed_on_resolves_unscoped_to_default_profile(monkeypatch) -> None:
    monkeypatch.setenv("SKILLS_FAIL_CLOSED", "1")
    resolved = ti._resolve_injected_scope(None)
    assert resolved == (
        set(ti._CORE_STANDARD_TOOL_NAMES) | set(sf.default_profile_tools())
    )
    assert "remember" in resolved                # memory rides the profile
    assert "query_history" not in resolved       # history is specialised
    assert "install_dependency" not in resolved  # coding extras specialised
    assert "github_search" not in resolved
    assert ti._CORE_STANDARD_TOOL_NAMES <= resolved


def test_fail_closed_never_touches_scoped_agents(monkeypatch) -> None:
    scope = ["query_history", "install_dependency"]
    monkeypatch.delenv("SKILLS_FAIL_CLOSED", raising=False)
    off = ti._resolve_injected_scope(scope)
    monkeypatch.setenv("SKILLS_FAIL_CLOSED", "1")
    on = ti._resolve_injected_scope(scope)
    assert off == on, "a declared tool_scope must resolve identically in both positions"


def test_fail_closed_still_intersects_admin_disables(monkeypatch) -> None:
    monkeypatch.setenv("SKILLS_FAIL_CLOSED", "1")
    resolved = ti._resolve_injected_scope(
        None, disabled_families=frozenset({"memory"})
    )
    assert resolved is not None
    assert not (resolved & MEMORY_TOOLS)
    assert ti._CORE_STANDARD_TOOL_NAMES <= resolved


# ── 4. WS-43u: the per-run sandbox section (maf_coding_engine.md §16.3) ────
#
# Mutations this block catches (R7), each run red once by hand on 2026-10-04:
# the gate of the section emptied or widened to ``web_search``,
# ``render_run_sections`` reading an empty set as "every tool", the section
# moved into FULL_SECTIONS, the HR gate, ``/workspace/.run/`` or
# ``/workspace/outputs/`` dropped from the text, and a "no data leaves the
# platform" claim put in it.

def test_the_sandbox_section_renders_only_with_run_command() -> None:
    from acb_skills.tool_annotations import SANDBOX_TOOL_NAMES

    text = ad.render_run_sections({"run_command", "file_access_write"})
    assert text.startswith(ad.SANDBOX_CODE_HEADING)
    assert text.count(ad.SANDBOX_CODE_HEADING) == 1
    for held in (set(), {"file_access_write", "task_dataset"}, {"web_search"},
                 set(ti._CORE_STANDARD_TOOL_NAMES)):
        assert ad.render_run_sections(held) == "", held
    # Every per-run gate is a sandbox tool, which the injection never adds.
    for section in ad.RUN_SECTIONS:
        assert section.gate and set(section.gate) <= SANDBOX_TOOL_NAMES


def test_no_injected_addendum_names_the_sandbox_section() -> None:
    """An unscoped agent (``None``) renders every injected section, so the
    sandbox prose must live outside those registries. No full or compact
    addendum, for any scope, names it, and no injected section is gated on a
    sandbox tool."""
    from acb_skills.tool_annotations import SANDBOX_TOOL_NAMES

    for registry in (ad.FULL_SECTIONS, ad.COMPACT_SECTIONS, ad.MANDATORY_LINES):
        for entry in registry:
            assert not set(entry.gate) & SANDBOX_TOOL_NAMES, entry
    for is_sub in (False, True):
        for scope in (None, frozenset(ti._CORE_STANDARD_TOOL_NAMES),
                      frozenset({"run_command"})):
            text = ad.render_injected_tools_addendum(
                is_sub_agent=is_sub, effective_scope=scope, registry_block="R",
                risk_block="",
            )
            assert ad.SANDBOX_CODE_HEADING not in text, (is_sub, scope)


def test_the_sandbox_section_names_the_rules_of_16_3() -> None:
    """The six rules of the brief: code when needed, data through the
    viewer-scoped tools into ``.run/``, the HR gate, the result in the
    thread's own outputs, no network, and private skills. And no claim that
    no data leaves the platform: the owner kept delegation on 2026-10-03, and
    an agent that the run calls runs outside the sandbox."""
    import re

    text = ad.render_run_sections({"run_command"})
    for phrase in (
        "a custom chart, a calculation that the analytics tools do not give, "
        "and a file conversion",
        "already answers the question, use that tool and write no code",
        "`task_dataset` and the other reads give only what this member can see",
        "`/workspace/.run/rows.json`",
        "Never write member data to `agent-data/`, `inputs/` or a `skills/` folder.",
        "Never route around the HR gate.",
        "not from `created_at` and `completed_at`",
        "**Put the result in `/workspace/outputs/`.**",
        "shows in the chat as an artifact card",
        "Make only the result that the member asked for",
        "**The sandbox has no network.** Do not install a package, and do not "
        "fetch a URL from a script.",
        "`agent-data/skills/<name>/`",
        "A skill is private to the member who made it",
    ):
        assert phrase in text, phrase
    assert not re.search(
        r"leaves?\s+the\s+platform|off\s+the\s+platform|no\s+data", text, re.IGNORECASE,
    )


def test_the_sandbox_section_owns_the_document_files() -> None:
    """Rule 8: a covered run may make a PDF, .docx, .pptx or .xlsx in the
    sandbox, and claims a file only when it is in outputs. The section names
    the rule "A PDF" of the Projects instructions as the rule it comes before.
    WS43-F25 checks that each named library is in the image."""
    text = ad.render_run_sections({"run_command"})
    for phrase in (
        'These rules come before the rules "No file and no code over the rows" and "A PDF"',
        "**You may make a document file.**",
        "a PDF, a `.docx`, a `.pptx` or a `.xlsx`",
        "Save it in `/workspace/outputs/`, and a card shows it in the chat.",
        "Say that you made the file only when the command succeeded",
    ):
        assert phrase in text, phrase
    for library in ("reportlab", "python-docx", "python-pptx", "openpyxl"):
        assert library in ad.SANDBOX_LIBRARIES, library


@pytest.mark.parametrize(("flag", "held"), [
    ("", False),
    ("0f9e8d7c-aaaa-4aaa-8aaa-000000000000", False),
    ("6b1f0c1e-3c55-4a07-9c3e-0a1b2c3d4e5f", True),
    ("*", True),
])
def test_analyze_image_is_injected_only_for_an_org_on_the_flag(
    monkeypatch, _injection_env, flag, held,
) -> None:
    """WS-VOX VOX-3 fix round: the real injection, per org, tool and addendum."""
    from acb_common import get_settings
    from acb_common.db import bind_tenant, release_tenant

    org = "6b1f0c1e-3c55-4a07-9c3e-0a1b2c3d4e5f"
    monkeypatch.setattr(ti, "_image_withheld", _REAL_IMAGE_WITHHELD)
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: org)
    monkeypatch.setattr(get_settings(), "image_analysis_orgs", flag, raising=False)
    monkeypatch.setattr(
        ti, "_load_disabled_skill_families", lambda name: frozenset())
    agent = _FakeCopilotAgent()
    ti._build_injected_tools_addendum.cache_clear()
    token = bind_tenant(org)
    try:
        ti._inject_agent_tools([agent], tool_scope=None, agent_name="fake-copilot",
                               agent_config=_PERSONAL)
        text = _addendum_of(agent)
    finally:
        release_tenant(token)
        ti._build_injected_tools_addendum.cache_clear()
    injected = {getattr(getattr(t, "func", t), "__name__", "") for t in agent._tools}
    assert ("analyze_image" in injected) is held
    assert ("### Images in the chat" in text) is held


def _flag_orgs(monkeypatch, lit: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "image_analysis_orgs", lit, raising=False)


def test_the_addendum_cache_keys_on_the_org_flag_without_a_clear(monkeypatch, _injection_env) -> None:
    """WS-VOX VOX-3 fix round 3: ONE clear, then lit, dark, lit again. Each run
    gets the section state of its own org, whatever the cache holds."""
    from acb_common.db import bind_tenant, release_tenant

    lit_org = "6b1f0c1e-3c55-4a07-9c3e-0a1b2c3d4e5f"
    dark_org = "0f9e8d7c-6b5a-4f3e-8d2c-1b0a9f8e7d6c"
    _flag_orgs(monkeypatch, lit_org)
    head = "### Images in the chat"

    def _render(org: str) -> bool:
        token = bind_tenant(org)
        try:
            monkeypatch.setattr(ti, "_run_org_or_none", lambda: org)
            monkeypatch.setattr(ti, "_image_withheld", _REAL_IMAGE_WITHHELD)
            monkeypatch.setattr(
                ti, "_load_disabled_skill_families", lambda name: frozenset())
            agent = _FakeCopilotAgent()
            ti._inject_agent_tools([agent], tool_scope=None, agent_name="fake-copilot",
                                   agent_config=_PERSONAL)
            return head in _addendum_of(agent)
        finally:
            release_tenant(token)

    ti._build_injected_tools_addendum.cache_clear()
    try:
        assert _render(lit_org) is True
        assert _render(dark_org) is False
        assert _render(lit_org) is True
        assert _render(dark_org) is False
    finally:
        ti._build_injected_tools_addendum.cache_clear()


def test_the_gateway_preview_caller_keys_on_its_tenant(monkeypatch) -> None:
    """The catalog preview passes the flag of its own tenant, so a lit org's
    text never sits under the dark key (and the reverse)."""
    import gateway.routes.integrations_skills as gis
    from acb_common.db import bind_tenant, release_tenant

    lit_org = "6b1f0c1e-3c55-4a07-9c3e-0a1b2c3d4e5f"
    dark_org = "0f9e8d7c-6b5a-4f3e-8d2c-1b0a9f8e7d6c"
    _flag_orgs(monkeypatch, lit_org)
    head = "### Images in the chat"

    def _preview(org: str) -> bool:
        token = bind_tenant(org)
        try:
            return head in gis._addendum_for_scope(None)
        finally:
            release_tenant(token)

    ti._build_injected_tools_addendum.cache_clear()
    try:
        assert _preview(lit_org) is True
        assert _preview(dark_org) is False
        assert _preview(lit_org) is True
    finally:
        ti._build_injected_tools_addendum.cache_clear()


def test_fail_closed_on_injection_narrows_unscoped_agent(
    monkeypatch, _injection_env
) -> None:
    monkeypatch.setenv("SKILLS_FAIL_CLOSED", "1")
    monkeypatch.setattr(
        ti, "_load_disabled_skill_families", lambda name: frozenset()
    )
    agent = _FakeCopilotAgent()
    ti._inject_agent_tools([agent], tool_scope=None, agent_name="fake-copilot",
                           agent_config=_PERSONAL)
    injected = {
        getattr(getattr(t, "func", t), "__name__", "") for t in agent._tools
    }
    assert ti._CORE_STANDARD_TOOL_NAMES <= injected
    assert MEMORY_TOOLS <= injected
    for specialised in ("query_history", "install_dependency",
                        "github_search", "github_repo_search"):
        assert specialised not in injected
    # And the generated addendum matches the narrowed surface.
    text = _addendum_of(agent)
    assert "### Memory & knowledge graph" in text
    assert "### Conversation history" not in text
    assert "### GitHub code search" not in text
    assert "### Runtime dependencies" not in text
