"""Task 6857: the chat makes a project, its subprojects and its tasks.

On 2026-12-25 a member asked for a project with 11 sub-projects and 53 action
points, and the chat said that it cannot create a project. ``create_project``
was only in ``projects-plan``. The words loaded ``projects``, the model read the
tree, and a pack that ran and that the words name leaves only for a pack that
the words name too (STL-4, order 5). So the load of ``projects-plan`` refused at
the 128 tools of a request.

``create_project`` is a tool of the core pack now, and a count of action
points names ``projects-bulk``. No case here calls a model. Each case names,
in its docstring, the mutation that turns it red (R7).

Run: ``uv run pytest tests/unit/test_projects_plan_request.py -q``.
"""
from __future__ import annotations

import time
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
    (PARTS, {CORE: "words"}),
    (NEW, {CORE: "words"}),
    (YES, {}),
])
def test_the_words_of_the_plan_request_name_their_packs(
    words: str, want: dict[str, str],
) -> None:
    """The layer is "words" for the bulk pack too, so a load can move it out
    (``PackRun.spare``, order 2). Mutation: put a "project" phrase back in the
    plan words, or drop the count pattern -> red."""
    assert _layers(words) == want


@pytest.mark.parametrize("words", [
    "Create 53 action points", "add these 12 action items", "Load all the action points",
    "make twelve to-dos from this list", "Please set up 5 new tasks for Priya",
    "all 53 action points as tasks", "turn the list into 8 tasks",
])
def test_a_count_of_new_tasks_names_the_bulk_pack(words: str) -> None:
    """Mutation: drop a verb or a noun of ``_TASK_COUNT`` -> red."""
    assert tp.matched_layer(BULK, words) == "words", words


@pytest.mark.parametrize("words", [
    "Show my 5 tasks", "What are the 3 action items of the meeting?",
    "Create a task with 3 action points", "Create 1 task", "Add 5 slides to the deck",
    "Add the 3 action items to the email", "Send Ravi the 4 action items",
    "add these six tasks to the next cycle", "Create a report. I closed 9 tasks", "Add a note on the 2 deals",
])
def test_a_count_that_makes_no_tasks_names_no_bulk_pack(words: str) -> None:
    """Mutation: drop the verb, the count or the lookaheads -> red."""
    assert tp.matched_layer(BULK, words) is None, words


def test_the_count_pattern_is_linear() -> None:
    """Mutation: an unbounded gap in the pattern -> a long paste stalls -> red."""
    began = time.perf_counter()
    for text in ("create " * 20000, "add 5 new " * 10000, "all the " * 20000,
                 "create project with " * 5000):
        assert tp.matched_layer(BULK, text) is None
    assert time.perf_counter() - began < 5


# ── 2. The first request holds the tool ─────────────────────────────────────


@pytest.mark.parametrize("surface", ["", "projects"])
@pytest.mark.parametrize("words", [FIRST, SECOND])
def test_the_first_request_holds_create_project_and_the_bulk_tools(
    words: str, surface: str,
) -> None:
    """The reproduction. A base of 80 tools is the base of production with a
    connected MCP server. 80 + 24 + 23 = 127 of 128. Mutation: move
    ``create_project`` back to ``projects-plan`` -> red."""
    choice = tp.choose(_turn(words, surface), allowed=EVERY, base_tools=80)
    assert choice.slugs == (CORE, BULK) and choice.skipped == (), choice
    assert {"create_project", "create_tasks"} <= _tools(choice.slugs)
    assert 80 + len(_tools(choice.slugs)) <= tp.SEAMLESS_REQUEST_TOOLS


async def test_the_bulk_pack_loads_after_a_read_of_the_tree(store) -> None:
    """The model read the tree and made the project, so ``projects`` ran. The
    words name no bulk work. ``projects-bulk`` still joins it at a base of 80,
    through the real loader. Mutation: 26 tools in the core pack -> the load
    refuses -> red."""
    turn = _turn(PARTS)
    choice = tp.choose(turn, allowed=EVERY, base_tools=80)
    assert choice.slugs == (CORE,) and "create_project" in _tools(choice.slugs), choice
    run = _run(turn, choice)
    _ran(run, CORE)
    live = await _pack_live((CORE,), 80)
    loader = _set_loader(run, (BULK,))
    with _in_run(loader):
        answer = await _call_with(loader, {"packs": [BULK]}, live)
    assert answer.startswith("Loaded the Projects bulk"), answer
    assert run.holds() == (CORE, BULK) and len(live) <= tp.SEAMLESS_REQUEST_TOOLS


async def test_past_the_room_the_two_packs_still_swap(store) -> None:
    """At a base of 90 the two packs do not fit together, and the bulk pack
    takes the place of the core pack (``replaces_core``). The words brought it
    in, so a load of the core pack moves it out, and once the project exists a
    load brings it back. Mutation: give the count pattern the layer
    "reference" -> the bulk pack never leaves -> red."""
    turn = _turn(FIRST)
    choice = tp.choose(turn, allowed=EVERY, base_tools=90)
    assert choice.slugs == (BULK,) and choice.skipped == (CORE,), choice
    run = _run(turn, choice)
    live = await _pack_live((BULK,), 90)
    loader = _set_loader(run, (CORE,))
    with _in_run(loader):
        assert (await _call_with(loader, {"packs": [CORE]}, live)).startswith("Loaded the Projects")
        assert run.holds() == (CORE,)
        _ran(run, CORE)
        assert (await _call_with(loader, {"packs": [BULK]}, live)).startswith("Loaded the Projects")
    assert run.holds() == (BULK,) and len(live) <= tp.SEAMLESS_REQUEST_TOOLS


# ── 3. The two follow-up turns ──────────────────────────────────────────────


async def test_the_follow_up_turns_keep_the_tool(store) -> None:
    """The model read the tree in turn 1, so the core pack is sticky. "yes,
    create it" loads nothing by its words, and the pack stays. Mutation: move
    ``create_project`` back to ``projects-plan`` -> red."""
    with _tenant():
        turn = await tp.begin_turn(ORG, SESSION, MEMBER, FIRST)
        run = _run(turn, tp.choose(turn, allowed=EVERY, base_tools=80))
        _ran(run, CORE)
        assert await tp.note_used(CORE, {tp.PACKS_KEY: run})
        for words, layer in ((PARTS, "sticky"), (YES, "sticky")):
            turn = await tp.begin_turn(ORG, SESSION, MEMBER, words)
            choice = tp.choose(turn, allowed=EVERY, base_tools=80)
            assert choice.layers.get(CORE) == layer, (words, choice)
            assert "create_project" in _tools(choice.slugs), (words, choice)


# ── 4. The rules ────────────────────────────────────────────────────────────


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_the_core_rules_say_how_to_make_a_plan_with_many_parts() -> None:
    """Mutation: drop a sentence, or leave the create line in the plan rules
    -> red."""
    rules = _flat(tp.rules_for(CORE))
    assert ("create_project makes a space, a folder, a project or a subproject (kind, "
            "parent). Its card names the parent.") in rules
    assert ("For a plan with many parts, make the project first and wait for its receipt. "
            "Then make all subprojects in one step. Then load projects-bulk and make the "
            "tasks, one call for each subproject, with owner and due date.") in rules
    plan = _flat(tp.rules_for(PLAN))
    assert "create_project" not in plan
    assert "update_project and edit_project change a project." in plan


def test_the_core_rules_never_refuse_the_work_of_an_offered_pack() -> None:
    """The chat said "I cannot create a project" while a pack held the tool.
    Mutation: drop the sentence -> red."""
    assert ("Never say that you cannot do work that an offered pack holds. "
            "Load it first.") in _flat(tp.rules_for(CORE))
