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

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp
from acb_skills import unknown_tool as ut
from agent_framework import Content, Message
from orchestrator import _tool_injection as ti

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


@pytest.mark.parametrize("words", [
    "create the project status report", "add the project update for this week",
    "add the project to the weekly report", "set up the project statuses",
    "add the project tag to these tasks", "create the project milestones",
    "what new projects did we win?",
])
def test_the_project_as_a_part_of_a_name_names_no_new_project(words: str) -> None:
    """F2 of the review. Mutation: put a bare "create the project" back in the
    bulk words -> red."""
    assert tp.matched_layer(BULK, words) is None and tp.matched_layer(PLAN, words) is None


@pytest.mark.parametrize("words", [
    "create the project status report", "add the project update for this week",
    "add the project to the weekly report",
])
def test_a_project_report_on_the_email_page_keeps_the_mail_pack(words: str) -> None:
    """F2 of the review: the bulk pack pushed ``email`` out. Mutation: as above."""
    choice = tp.choose(_turn(words, "email"), allowed=EVERY, base_tools=80)
    assert "email" in choice.slugs, choice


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


#: F1 of the review: the words name the core, the planning and the bulk pack.
THREE = (
    "Create the GTM project plan with 11 sub-projects and 53 tasks",
    "Set up a project plan with tasks",
    "create a new project with tasks and set a project deadline",
)


@pytest.mark.parametrize("surface", ["", "projects"])
@pytest.mark.parametrize("words", THREE)
@pytest.mark.parametrize(("base", "want"), [(80, (CORE, BULK)), (85, (BULK,)), (90, (BULK,))])
def test_a_request_that_names_three_packs_holds_create_project(
    words: str, surface: str, base: int, want: tuple[str, ...],
) -> None:
    """The cap loop moved the bulk pack out, then the planning pack, and left the
    core pack alone. Mutation: drop ``_bring_back`` -> red."""
    choice = tp.choose(_turn(words, surface), allowed=EVERY, base_tools=base)
    assert {CORE, PLAN, BULK} <= {s for s in EVERY if tp.matched_layer(s, words)}
    assert choice.slugs == want, choice
    assert set(choice.layers) == set(want) and choice.evicted == ()
    assert set(choice.skipped) == {CORE, PLAN, BULK} - set(want), choice


@pytest.mark.parametrize("base", [80, 85, 90])
def test_an_answer_to_an_agent_never_loads_the_planning_pack_alone(base: int) -> None:
    """The words name the planning and the authority pack, and only the authority
    pack holds ``answer_agent_question``. Mutation: put the pack that the cap loop
    moved out last first -> the planning pack alone at 90 -> red."""
    words = "give my answer to the agent on the extruder task: use the staging box"
    choice = tp.choose(_turn(words), allowed=EVERY, base_tools=base)
    assert "projects-authority" in choice.slugs, choice


@pytest.mark.parametrize("base", [85, 90])
def test_one_named_specific_pack_is_no_case_of_the_bring_back(base: int) -> None:
    """On the Email page the words "archive this task" name one specific pack, so
    the choice is the one of before. Mutation: drop the count of two -> red."""
    choice = tp.choose(_turn("archive this task", "email"), allowed=EVERY, base_tools=base)
    assert choice.slugs == (CORE,), choice


def test_a_sticky_pack_that_the_words_name_comes_back_too() -> None:
    """A sticky pack that comes back leaves ``evicted``, else its state would
    drop. Mutation: leave it in ``evicted`` -> red."""
    order, skipped, evicted = [CORE], [], [PLAN, BULK]
    turn = _turn(THREE[0], sticky=(tp.Sticky(BULK, (1, 0), 1),), turn=2)
    tp._bring_back(turn, order, [PLAN, BULK], {BULK: turn.sticky[0]}, skipped, evicted,
                   lambda slugs: len(slugs) > 2)
    assert order == [CORE, BULK] and evicted == [PLAN] and skipped == []


# ── 2b. The loader goes from one Projects pack to its sibling (F3) ──────────


def _held(words: str, base: int, slug: str) -> tp.PackRun:
    choice = tp.choose(_turn(words), allowed=EVERY, base_tools=base)
    assert choice.slugs == (slug,), choice
    return _run(_turn(words), choice)


SIBLINGS = [
    ("Create a new project called Aroh GTM with a target date of 30 January", BULK),
    ("Create a new project called Aroh GTM and block task two on task one", BULK),
    ("Make a new project for the website and link the repository acme/web", BULK),
    ("show my tasks in the Website project", CORE),
]


@pytest.mark.parametrize("base", [80, 85, 90])
@pytest.mark.parametrize(("words", "held"), SIBLINGS)
async def test_a_sibling_pack_loads_after_a_tool_of_the_held_pack_ran(
    words: str, held: str, base: int, store,
) -> None:
    """The root cause: a Projects pack that ran never left for its sibling, so
    the planning pack refused. Mutation: drop order 6 of ``spare`` -> red."""
    turn = _turn(words)
    choice = tp.choose(turn, allowed=EVERY, base_tools=base)
    assert held in choice.slugs and PLAN not in choice.slugs, choice
    run = _run(turn, choice)
    for slug in choice.slugs:
        _ran(run, slug)
    live = await _pack_live(choice.slugs, base)
    loader = _set_loader(run, (PLAN,))
    with _in_run(loader):
        answer = await _call_with(loader, {"packs": [PLAN]}, live)
    assert answer.startswith("Loaded the Projects planning tools"), answer
    assert PLAN in run.holds() and len(live) <= tp.SEAMLESS_REQUEST_TOOLS


async def test_a_tool_in_flight_or_an_open_card_blocks_the_move(store, monkeypatch) -> None:
    """The real ``_pack_call`` waits on its card, so the call is in flight. The
    load says to finish it. After the answer the same load moves the pack out.
    Two guards hold: ``spare`` and ``can_leave``. Mutation: drop the test of
    ``flight`` in either one -> red."""
    words = SIBLINGS[0][0]
    run = _held(words, 80, BULK)
    live = await _pack_live((BULK,), 80)
    loader = _set_loader(run, (PLAN,))
    answered = asyncio.Event()

    async def waits_on_a_card() -> str:
        await answered.wait()
        return "made"

    monkeypatch.setattr(ti, "_gate_injected_tool", lambda fn: fn)
    call = ti._pack_call(waits_on_a_card, "projects-assistant", False, loader.run_key, BULK)
    with _in_run(loader):
        task = asyncio.create_task(call())
        for _ in range(5):
            await asyncio.sleep(0)
        assert run.flight == {BULK: 1}, run.flight
        assert run.spare(PLAN) == () and run.waiting(PLAN) == (BULK,)
        assert not run.can_leave(BULK)
        answer = await _call_with(loader, {"packs": [PLAN]}, live)
        assert answer == tp.LOAD_PAST_CAP_WAIT.format(
            label=tp._label(PLAN), slug=PLAN), answer
        assert run.holds() == (BULK,)
        answered.set()
        assert await task == "made"
        answer = await _call_with(loader, {"packs": [PLAN]}, live)
    assert answer.startswith("Loaded the Projects planning tools"), answer
    assert run.holds() == (PLAN,)


async def test_a_pack_that_the_same_step_loaded_never_leaves(store) -> None:
    """Two load calls of one step. The second never moves out the pack of the
    first. A load of a later step may. Mutation: drop the test of ``arrived``
    -> the second load wins -> red."""
    run = _held("show my tasks in the Website project", 90, CORE)
    _ran(run, CORE)
    live = await _pack_live((CORE,), 90)
    loader = _set_loader(run, (PLAN, BULK))
    with _in_run(loader):
        one, two = await asyncio.gather(
            _call_with(loader, {"packs": [PLAN]}, live),
            _call_with(loader, {"packs": [BULK]}, live))
        assert one.startswith("Loaded the Projects planning tools"), one
        assert two == tp.LOAD_PAST_CAP_STEP.format(label=tp._label(BULK), slug=BULK), two
        assert run.holds() == (PLAN,)
        assert run.arrived == []
        later = await _call_with(loader, {"packs": [BULK]}, live)
    assert later.startswith("Loaded the Projects bulk") and run.holds() == (BULK,), later


def _step(live: list[Any], results: list[tuple[str, str]]) -> Any:
    """One model request over the live list, with the MAF text of each unknown
    call of the step before. *results* is ``(call id, tool)``."""
    return SimpleNamespace(options={"tools": live}, messages=[
        Message("tool", [Content.from_function_result(
            call_id=key, result=f'Error: Requested function "{name}" not found.')])
        for key, name in results])


async def _request(answer: ut.UnknownToolAnswer, step: Any) -> list[str]:
    async def call_next() -> None:
        return None

    await answer.process(step, call_next)
    return [str(m.contents[0].result) for m in step.messages]


@pytest.mark.parametrize(("base", "want"), [(80, (CORE, BULK)), (90, (BULK,))])
async def test_two_unknown_tools_of_one_step_keep_the_first_pack(
    base: int, want: tuple[str, ...], store,
) -> None:
    """P1 of the diff review. Each answer is true after the step. Mutation: read
    the number of the last load at each autoload -> the planning pack moves the
    bulk pack out, and the answer still says that it is loaded -> red."""
    run = _held("show my tasks in the Website project", base, CORE)
    _ran(run, CORE)
    live = await _pack_live((CORE,), base)
    loader = _set_loader(run, (PLAN, BULK))
    answer = ut.UnknownToolAnswer(loader)
    with _in_run(loader):
        await _request(answer, _step(live, []))
        made, repeat = await _request(
            answer, _step(live, [("c1", "create_project"), ("c2", "set_recurrence")]))
        assert run.holds() == want, run.holds()
        assert "«projects-bulk» pack is loaded now" in made, made
        assert repeat.endswith(tp.LOAD_PAST_CAP_STEP.format(
            label=tp._label(PLAN), slug=PLAN)), repeat
        names = {t.name for t in live if hasattr(t, "name")}
        assert "create_project" in names and "set_recurrence" not in names
        # The next step may load it: the answer tells the model so.
        _ran(run, BULK)
        later = await _call_with(loader, {"packs": [PLAN]}, live)
    assert later.startswith("Loaded the Projects planning tools"), later


@pytest.mark.parametrize("base", [80, 90])
async def test_an_autoload_keeps_the_pack_that_a_call_of_the_step_loaded(
    base: int, store,
) -> None:
    """The mixed step: a real ``load_skill_tools`` call and an unknown pack tool.
    The autoload runs after the calls, so only it can move the other pack out.
    Mutation: drop the number that the request before kept -> red."""
    run = _held("show my tasks in the Website project", base, CORE)
    _ran(run, CORE)
    live = await _pack_live((CORE,), base)
    loader = _set_loader(run, (PLAN, BULK))
    answer = ut.UnknownToolAnswer(loader)
    with _in_run(loader):
        await _request(answer, _step(live, []))
        loaded = await _call_with(loader, {"packs": [PLAN]}, live)
        assert loaded.startswith("Loaded the Projects planning tools"), loaded
        [made] = await _request(answer, _step(live, [("c1", "create_project")]))
        assert PLAN in run.holds() and BULK not in run.holds(), run.holds()
        assert made.endswith(tp.LOAD_PAST_CAP_STEP.format(
            label=tp._label(BULK), slug=BULK)), made


async def test_a_set_that_does_not_fit_says_to_load_the_rest_later(store) -> None:
    """One call with two packs at 90: the second does not fit beside the first.
    Mutation: take the packs of the set out of ``mates`` -> the plain end -> red."""
    run = _held("show my tasks in the Website project", 90, CORE)
    _ran(run, CORE)
    live = await _pack_live((CORE,), 90)
    loader = _set_loader(run, (PLAN, BULK))
    with _in_run(loader):
        answer = await _call_with(loader, {"packs": [BULK, PLAN]}, live)
    assert run.holds() == (BULK,)
    assert tp.LOAD_PAST_CAP_STEP.format(label=tp._label(PLAN), slug=PLAN) in answer, answer


async def test_a_load_call_after_an_autoload_leaves_the_new_pack(store) -> None:
    """The reverse. A call of the next step comes after the answer that says that
    the bulk pack is loaded. At 78 the core pack ran and makes the room alone, so
    the new pack stays. Mutation: drop the sort of an unused load -> red."""
    run = _held("show my tasks in the Website project", 90, CORE)
    _ran(run, CORE)
    live = await _pack_live((CORE,), 78)
    loader = _set_loader(run, (PLAN, BULK))
    answer = ut.UnknownToolAnswer(loader)
    with _in_run(loader):
        await _request(answer, _step(live, []))
        await _request(answer, _step(live, [("c1", "create_project")]))
        assert run.holds() == (CORE, BULK)
        await _call_with(loader, {"packs": [PLAN]}, live)
    assert set(run.holds()) == {BULK, PLAN}


async def test_a_loaded_pack_with_no_call_yet_leaves_last(store) -> None:
    """P2 of the diff review: base 78, the core pack ran, the bulk pack came in by
    a load and has no call. The core pack leaves (127 tools). Mutation: sort a
    pack with no call first -> the bulk pack leaves -> red."""
    turn = _turn(FIRST)
    run = _run(turn, tp.Choice((CORE,), {CORE: "words"}, {CORE: (1, 0)}))
    _ran(run, CORE)
    live = await _pack_live((CORE,), 78)
    loader = _set_loader(run, (PLAN, BULK))
    with _in_run(loader):
        await _call_with(loader, {"packs": [BULK]}, live)
        assert run.holds() == (CORE, BULK)
        await _call_with(loader, {"packs": [PLAN]}, live)
    assert set(run.holds()) == {BULK, PLAN} and len(live) == 127


def test_the_bulk_rules_hold_the_safety_lines() -> None:
    """P2 of the diff review. The bulk pack can be alone at a high base.
    Mutation: drop one line -> red."""
    rules = _flat(tp.rules_for(BULK))
    assert "Never invent a task, a person, a number or a date." in rules
    assert "Say that a change happened only after the receipt says so." in rules
    assert "with the owner and due date that the member gave." in rules


async def test_two_siblings_do_not_swap_without_end(store) -> None:
    """``SWAP_LIMIT`` holds for the family too: each pack leaves twice at most.
    Mutation: drop its test for order 6 -> red."""
    run = _held("show my tasks in the Website project", 90, CORE)
    live = await _pack_live((CORE,), 90)
    loader = _set_loader(run, (PLAN,))
    with _in_run(loader):
        for held, incoming in ((CORE, PLAN), (PLAN, CORE)) * tp.SWAP_LIMIT:
            _ran(run, held)
            assert (await _call_with(loader, {"packs": [incoming]}, live)).startswith("Loaded")
        _ran(run, CORE)
        last = await _call_with(loader, {"packs": [PLAN]}, live)
    assert last == tp.LOAD_PAST_CAP_PLAIN.format(label=tp._label(PLAN)), last
    assert run.holds() == (CORE,)


async def test_the_core_pack_leaves_only_when_that_makes_the_room(store) -> None:
    """The core and the bulk pack ran, the core pack first. The core pack leaves
    when that makes the room. When only the larger bulk pack makes it, the core
    pack stays. Mutation: move both out -> red."""
    turn = _turn(FIRST)
    run = _run(turn, tp.choose(turn, allowed=EVERY, base_tools=76))
    _ran(run, CORE)
    _ran(run, BULK)
    live = await _pack_live((CORE, BULK), 76)
    # 76 + 23 + 26 = 125: one of the two leaves, the one that ran longest ago.
    assert tp._room_for(run, live, 26, run.spare(PLAN), slug=PLAN) == (CORE,)
    # A larger pack: the core pack would not make the room, the bulk pack would.
    small = [t for t in live if tp._pack_of(t) != CORE or t is live[76]]
    assert tp._room_for(run, small, 40, (CORE, BULK), slug=PLAN) == (BULK,)


def test_another_family_never_leaves_by_the_family_rule() -> None:
    """``email`` ran and the words name it, so it stays for a Projects pack.
    Mutation: give order 6 to every pack -> red."""
    turn = _turn("read the email from Ravi and show my tasks")
    run = _run(turn, tp.Choice(("email", CORE), {"email": "words", CORE: "words"}, {}))
    _ran(run, "email")
    _ran(run, CORE)
    assert run.spare(PLAN) == (CORE,)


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
            "each subproject, with the owner and due date that the member gave.") in rules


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
    assert "Never say that you cannot do work of an offered pack. Load it first." in rules
    assert "projects-bulk holds many tasks at once, new projects, subprojects," in rules
    assert "projects-plan holds analytics, capacity, plans, links, settings, GitHub link." in rules
