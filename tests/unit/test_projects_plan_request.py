"""Task 6857: the chat makes a project, its subprojects and its tasks.

On 2026-12-25 a member asked for a project with 11 sub-projects and 53 action
points, and the chat said that it cannot create a project. ``create_project``
was only in ``projects-plan``. The words loaded ``projects``, the model read the
tree, and a pack that ran and that the words name leaves only for a pack that
the words name too (STL-4, order 5). So the load of ``projects-plan`` refused at
the 128 tools of a request.

``create_project`` is in ``projects-bulk`` now, beside ``create_tasks``, and the
words "new project" and "sub-projects" name that pack. So one pack makes the
project, its subprojects and its tasks. No case here calls a model. Each case
names, in its docstring, the mutation that turns it red (R7).

Run: ``uv run pytest tests/unit/test_projects_plan_request.py -q``.
"""
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp

from tests.unit._egress_mark_store import install_memory_mark_store
from tests.unit.test_load_skill_tools import (
    MEMBER,
    ORG,
    SESSION,
    _call_with,
    _in_run,
    _pack_live,
    _set_loader,
    _tenant,
)

EVERY = frozenset(sf.pack_slugs())
CORE, PLAN, BULK = "projects", "projects-plan", "projects-bulk"
FIRST = ("Create the Aroh & TATV GTM Operational Plan project with 11 milestone sub-projects "
         "and 53 action points")
SECOND = ("Add this GTM operational plan to Projects with milestones M01 to M11 as sub-projects "
          "and all 53 action points as tasks")
PARTS = "create the project and the sub-projects"
YES = "yes, create it"
NEW = "Create a new project called Aroh GTM"


@pytest.fixture
def store(monkeypatch) -> Any:
    """A fresh in-memory tenant Redis for the sticky packs."""
    return install_memory_mark_store(monkeypatch)


@pytest.fixture(autouse=True)
def _seamless(monkeypatch) -> None:
    """``SEAMLESS_TOOLS_ORGS`` names ORG, as production does."""
    monkeypatch.setattr(get_settings(), "seamless_tools_orgs", ORG, raising=False)
    assert tp.seamless_on(ORG), "non-vacuity: the flag is on"


def _turn(words: str, surface: str = "", sticky: tuple[tp.Sticky, ...] = (),
          turn: int = 1) -> tp.PackTurn:
    return tp.PackTurn(ORG, SESSION, tp._member_part(MEMBER), turn, sticky, words, True,
                       surface=surface)


def _tools(slugs: Any) -> set[str]:
    return {name for slug in slugs for name in sf.SKILL_FAMILIES[slug]["tools"]}


def _layers(words: str) -> dict[str, str]:
    return {s: hit for s in EVERY if (hit := tp.matched_layer(s, words)) is not None}


def _run(turn: tp.PackTurn, choice: tp.Choice) -> tp.PackRun:
    return tp.PackRun.of(turn, choice, [(slug, False) for slug in choice.slugs])


def _ran(run: tp.PackRun, slug: str) -> None:
    """One call of a tool of *slug* starts and returns."""
    tp.pack_tool_runs(slug, {tp.PACKS_KEY: run})
    tp.pack_tool_done(slug, {tp.PACKS_KEY: run})


# ── 1. The words ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("words", "want"), [
    (FIRST, {CORE: "words", BULK: "words"}),
    (SECOND, {CORE: "words", BULK: "words"}),
    (PARTS, {BULK: "words"}),
    (NEW, {BULK: "words"}),
    (YES, {}),
])
def test_the_words_of_the_plan_request_name_their_packs(
    words: str, want: dict[str, str],
) -> None:
    """Mutation: put a "project" phrase back in the plan words, or drop
    "sub-projects" from the bulk words -> red."""
    assert _layers(words) == want


def test_the_repository_words_name_the_planning_pack() -> None:
    """``set_project_github_repo`` is a setting of a project, so it is in
    ``projects-plan``. Mutation: leave its words in the bulk pack -> red."""
    assert "set_project_github_repo" in _tools([PLAN])
    assert _layers("Link the GitHub repo acme/widgets") == {PLAN: "words"}


# ── 2. The first request holds the tools ────────────────────────────────────


@pytest.mark.parametrize("surface", ["", "projects"])
@pytest.mark.parametrize("words", [FIRST, SECOND])
def test_the_first_request_holds_each_tool_of_the_plan(words: str, surface: str) -> None:
    """The reproduction. A base of 80 tools is the base of production with a
    connected MCP server. 80 + 23 + 23 = 126 of 128. Mutation: move
    ``create_project`` back to ``projects-plan`` -> red."""
    choice = tp.choose(_turn(words, surface), allowed=EVERY, base_tools=80)
    assert choice.slugs == (CORE, BULK) and choice.skipped == (), choice
    assert {"create_project", "create_tasks", "projects_tree"} <= _tools(choice.slugs)
    assert 80 + len(_tools(choice.slugs)) == 126 <= tp.SEAMLESS_REQUEST_TOOLS


async def test_past_the_room_the_two_packs_swap(store) -> None:
    """At a base of 90 the two packs do not fit together. The bulk pack takes
    the first request (``replaces_core``). A tool of the held pack ran, and the
    words name both packs, so each load moves the other pack out (STL-4, order
    5). Mutation: drop the sub-project words from the bulk pack -> red."""
    turn = _turn(FIRST)
    choice = tp.choose(turn, allowed=EVERY, base_tools=90)
    assert choice.slugs == (BULK,) and choice.skipped == (CORE,), choice
    run = _run(turn, choice)
    live = await _pack_live((BULK,), 90)
    loader = _set_loader(run, (CORE,))
    with _in_run(loader):
        for held, incoming in ((BULK, CORE), (CORE, BULK)):
            _ran(run, held)
            answer = await _call_with(loader, {"packs": [incoming]}, live)
            assert answer.startswith("Loaded the Projects"), answer
            assert run.holds() == (incoming,) and len(live) <= tp.SEAMLESS_REQUEST_TOOLS


# ── 3. The follow-up turns ──────────────────────────────────────────────────


async def _next_turn(words: str, used: str) -> tuple[tp.PackTurn, tp.Choice]:
    """Turn 1 sends FIRST, and a tool of *used* ran. This is turn 2, *words*."""
    turn = await tp.begin_turn(ORG, SESSION, MEMBER, FIRST)
    run = _run(turn, tp.choose(turn, allowed=EVERY, base_tools=80))
    _ran(run, used)
    assert await tp.note_used(used, {tp.PACKS_KEY: run})
    turn = await tp.begin_turn(ORG, SESSION, MEMBER, words)
    return turn, tp.choose(turn, allowed=EVERY, base_tools=80)


async def test_yes_create_it_keeps_the_sticky_bulk_pack(store) -> None:
    """"yes, create it" names no pack, and the sticky pack holds the tool.
    Mutation: move ``create_project`` back to ``projects-plan`` -> red."""
    with _tenant():
        _next, choice = await _next_turn(YES, BULK)
    assert choice.layers == {BULK: "sticky"}, choice
    assert "create_project" in _tools(choice.slugs)


async def test_with_only_the_core_pack_sticky_the_loader_brings_the_bulk_pack(store) -> None:
    """The member's chat: the model only read the tree, so only ``projects`` is
    sticky. It reads again, then loads the bulk pack at a base of 80 through
    the real loader. Mutation: move ``create_project`` back to
    ``projects-plan`` (26 tools: 129) -> red."""
    with _tenant():
        turn, choice = await _next_turn(YES, CORE)
    assert choice.layers == {CORE: "sticky"}, choice
    run = _run(turn, choice)
    _ran(run, CORE)
    live = await _pack_live((CORE,), 80)
    loader = _set_loader(run, (BULK,))
    with _in_run(loader):
        answer = await _call_with(loader, {"packs": [BULK]}, live)
    assert answer.startswith("Loaded the Projects bulk"), answer
    assert run.holds() == (CORE, BULK) and len(live) == 126
    assert "create_project" in _tools(run.holds())


# ── 4. The rules ────────────────────────────────────────────────────────────


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_the_bulk_rules_say_how_to_make_a_plan_with_many_parts() -> None:
    """Mutation: drop a sentence -> red."""
    rules = _flat(tp.rules_for(BULK))
    assert ("create_project makes a space, a folder, a project or a subproject. "
            "Its card names the parent.") in rules
    assert ("For a plan with many parts, make the project first and wait for its receipt. "
            "Then make all subprojects in one step. Then make one create_tasks call for "
            "each subproject, with owner and due date.") in rules


def test_the_plan_rules_hold_the_repository_and_no_new_project() -> None:
    """Mutation: leave the create line in the plan rules, or the repository
    line in the bulk rules -> red."""
    plan, bulk = _flat(tp.rules_for(PLAN)), _flat(tp.rules_for(BULK))
    assert "create_project" not in plan and "set_project_github_repo" not in bulk
    assert "set_project_github_repo links a project to one GitHub repository" in plan


def test_the_core_rules_send_a_new_project_to_the_bulk_pack() -> None:
    """The chat said "I cannot create a project" while a pack held the tool.
    Mutation: drop a sentence -> red."""
    rules = _flat(tp.rules_for(CORE))
    assert ("Never say that you cannot do work that an offered pack holds. "
            "Load it first.") in rules
    assert "projects-bulk holds many tasks at once, new projects and subprojects," in rules
