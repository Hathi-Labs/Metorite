"""Fence: the kit page `patterns/topologies` and the prompt `choose_topology` (task 4138).

The rule is section 6e of the orchestration playbook spec. The eight names are
the values of the `topology` record of `agent_coordination.md` section 3.12.11.

Mutations (R7):

* T1. Remove one name from the page: `test_the_page_names_each_topology`.
* T2. Drop the page from the prompt topics: `test_the_prompt_carries_the_page`.
* T3. Remove the pointer in `one-agent-first`: `test_one_agent_first_points_to_the_page`.
"""
from __future__ import annotations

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
