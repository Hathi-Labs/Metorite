"""Fence: the kit page `patterns/topologies` and the prompt `choose_topology` (task 4138).

The rule is section 6e of the orchestration playbook spec. The eight names are
the values of the `topology` record of `agent_coordination.md` section 3.12.11.

Mutations (R7):

* T1. Remove one name from the page: `test_the_page_names_each_topology`.
* T2. Drop the page from the prompt topics: `test_the_prompt_carries_the_page`.
* T3. Remove the pointer in `one-agent-first`: `test_one_agent_first_points_to_the_page`.
"""
from __future__ import annotations

import re

import pytest
from acb_playbook import loader
from agent_edge import playbook_prompts

NAMES = ("pipeline", "router", "fan_out", "orchestrator_workers",
         "creator_critic", "hierarchical", "swarm", "debate")


def _body(slug: str) -> str:
    topic = loader.load_topic(slug)
    assert topic is not None, slug
    return topic.body


@pytest.mark.parametrize("name", NAMES)
def test_the_page_names_each_topology(name):
    assert f"`{name}`" in _body("patterns/topologies")


def test_the_page_keeps_the_default_and_the_pick_rule():
    body = _body("patterns/topologies").lower()
    assert "start with one agent" in body
    assert "## the pick rule" in body


def test_one_agent_first_points_to_the_page():
    assert "patterns/topologies" in _body("patterns/one-agent-first")


def test_the_prompt_carries_the_page():
    prompt = playbook_prompts.PROMPTS["choose_topology"]
    assert "patterns/topologies" in prompt.topics
    text = playbook_prompts.text(prompt, None)
    assert "Playbook: Pattern: topologies" in text
    assert "one agent" in " ".join(prompt.steps).lower()


def test_the_spec_names_each_topology():
    from pathlib import Path
    spec = Path(__file__).resolve().parents[2] / "project-docs/specs/orchestration_playbook.md"
    text = spec.read_text(encoding="utf-8")
    section = text.split("## 6e.", 1)[1].split("## 7.", 1)[0]
    for name in NAMES:
        assert f"`{name}`" in section


# ── FLEET-18 (task 5102): the recipes of each topology for each harness ──────
#
# Mutations (R7):
#
# * T4. Remove one harness line of one topology: `test_each_cell_holds_a_recipe`.
# * T5. Drop the code default: `test_the_recipes_keep_the_defaults`.
# * T6. A step names a tool that the edge does not hold:
#   `test_the_recipes_name_only_tools_and_fields_of_the_edge`.
# * T7. A Codex or Antigravity line claims a native sub-agent:
#   `test_a_harness_with_no_source_uses_the_session_form`.

HARNESSES = ("Claude Code", "Codex", "Antigravity")


def _recipes() -> dict[str, str]:
    body = _body("fleet/recipes")
    part = body.split("\n## The recipes", 1)[1].split("\n## ", 1)[0]
    out: dict[str, str] = {}
    for chunk in part.split("\n### ")[1:]:
        head, _, rest = chunk.partition("\n")
        out[head.strip().strip("`")] = rest
    return out


def test_the_recipes_have_one_section_for_each_topology():
    assert sorted(_recipes()) == sorted(NAMES)


@pytest.mark.parametrize("harness", HARNESSES)
@pytest.mark.parametrize("name", NAMES)
def test_each_cell_holds_a_recipe(name, harness):
    lines = [line for line in _recipes()[name].splitlines()
             if line.startswith(f"- **{harness}:** ")]
    assert len(lines) == 1, (name, harness)
    assert len(lines[0].split(":** ", 1)[1].split()) >= 6, (name, harness)


@pytest.mark.parametrize("name", NAMES)
def test_each_recipe_names_its_members_and_its_check(name):
    section = _recipes()[name]
    assert "**Members.**" in section and "**Check.**" in section


def test_the_recipes_keep_the_defaults():
    body = _body("fleet/recipes")
    assert "Start with one agent." in body
    assert "For code, the default team is `creator_critic`, also named maker-checker." in body
    assert "This is the default team for code." in _recipes()["creator_critic"]
    assert "The agent that verifies is never the agent that built." in body


def test_the_shared_steps_name_the_report_and_the_independent_verifier():
    body = _body("fleet/recipes")
    for needed in ("sends `role` with `claim_task`", "sends `topology`, with `set_run_plan`",
                   "The coordinator calls `report_subagent`", "A sub-agent never posts.",
                   "The verifier did not build the change.", "fresh context",
                   "reads the change from the files", "It does not edit the change."):
        assert needed in body, needed


def test_a_verifier_session_does_not_claim_the_task_of_the_builder():
    """The claim does not always refuse a second session (one connection, one
    name), so the page tells the verifier never to claim, and gives two ways."""
    from agent_edge import tools
    assert "Only one AI session may hold a task." in tools.CLAIM_TASK.description
    body = _body("fleet/recipes")
    assert "Do not count on that refusal." in body
    assert "a verifier never claims the task of the builder" in body
    assert "A sub-agent under the run of the builder." in body
    assert "A session with its own check task." in body
    assert "parent_task_id" in tools.CREATE_TASK.input_schema["properties"]


def test_each_harness_row_has_a_source_and_a_date():
    body = _body("fleet/recipes")
    for harness in HARNESSES:
        row = next(line for line in body.splitlines() if line.startswith(f"| {harness} |"))
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert cells[2].startswith(("Yes.", "Not checked")), harness
        assert "https://" in cells[3] and re.search(r"checked \d{4}-\d{2}-\d{2}", cells[3]), harness


@pytest.mark.parametrize("harness", ("Codex", "Antigravity"))
def test_a_harness_with_no_source_uses_the_session_form(harness):
    for name, section in _recipes().items():
        line = next(x for x in section.splitlines() if x.startswith(f"- **{harness}:** "))
        assert "Use the session form" in line, (name, harness)


def test_the_recipes_name_only_tools_and_fields_of_the_edge():
    from agent_edge import tools
    fields: set[str] = set(tools.RUN_TOPOLOGIES)
    for tool in tools.TOOLS.values():
        fields |= set(tool.input_schema.get("properties", {}))
    named = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", _body("fleet/recipes")))
    assert not (named - set(tools.TOOLS) - fields), named - set(tools.TOOLS) - fields
    for role in tools.RUN_ROLES:
        assert f"`{role}`" in _body("fleet/recipes")


def test_the_recipes_name_no_script_of_one_repository():
    body = _body("fleet/recipes")
    for banned in (".sh", "lane keeper", "worktree.sh", "tmux", "hub "):
        assert banned not in body, banned
