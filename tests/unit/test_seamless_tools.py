"""STL-1 (task 4679): seamless tools, rung 0. ``one_assistant_context.md`` §11.

With ``SEAMLESS_TOOLS_ORGS`` naming the org, the count of packs never binds,
the tool guard is 128, the room rule acts without ``HELD_CARD_WRITES_ORGS``,
the cap loop of ``choose`` keeps the order G1, the loader offers each allowed
pack, and no note text sends the model to a later message (§11.5.5). With the
flag off, each path counts as before. Each case names, in its docstring, the
mutation that turns it red (R7).

Run: ``uv run pytest tests/unit/test_seamless_tools.py -q``.
"""
from __future__ import annotations

import ast
import re
import types
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp
from gateway import flag_reload as fr

from tests.unit.test_flag_reload import _START, env  # noqa: F401 - env is a fixture

REPO = Path(__file__).resolve().parents[2]
ORG = "0a0a0a0a-0000-4000-8000-0000000000c1"
SESSION = "chat-stl1"
MEMBER = "jane@acme.test"
EVERY = frozenset(sf.pack_slugs())
#: §11.2: one message names mail and tasks.
MAIL_AND_TASKS = "send a mail about my overdue tasks"
#: The words of three packs: ``email``, ``projects`` and ``crm-records``.
THREE = "send a mail about my overdue tasks and update the crm deal"
#: The words of four packs: those three and ``projects-reminders``.
FOUR = "remind me to send a mail about my overdue tasks and update the crm deal"
#: §11.2: the specialist tools of the base, one for each owner.
SPECIALISTS = {"email-assistant": 1, "projects-assistant": 1}
#: The phrases that send the member to a later message (§11.5.5).
ASK_AGAIN = ("next message", "new message", "ask again", "send it again")


def _size(slug: str) -> int:
    return len(sf.SKILL_FAMILIES[slug]["tools"])


@pytest.fixture
def seamless(monkeypatch):
    """Set ``SEAMLESS_TOOLS_ORGS`` and keep ``HELD_CARD_WRITES_ORGS`` off. The
    real reader reads the settings, so the test sets the field."""
    settings = get_settings()
    monkeypatch.setattr(settings, "held_card_writes_orgs", "", raising=False)

    def _set(on: bool) -> None:
        monkeypatch.setattr(settings, "seamless_tools_orgs", ORG if on else "", raising=False)

    _set(False)
    return _set


def _turn(words: str, sticky: tuple[tp.Sticky, ...] = (), turn: int = 9) -> tp.PackTurn:
    return tp.PackTurn(ORG, SESSION, tp._member_part(MEMBER), turn, sticky, words, True)


def _st(slug: str, used: int, place: int = 0) -> tp.Sticky:
    return tp.Sticky(slug=slug, first=(1, place), used=used)


def _run(slugs: tuple[str, ...] = (), **over: Any) -> tp.PackRun:
    values: dict[str, Any] = {
        "org": ORG, "session": SESSION, "member_part": tp._member_part(MEMBER), "turn": 9,
        "stored": True, "slugs": slugs, "first": {s: (9, i) for i, s in enumerate(slugs)},
        "held": dict.fromkeys(slugs, False), "refusals": {},
    }
    values.update(over)
    return tp.PackRun(**values)


# ── 1. G1: the cap loop of choose ───────────────────────────────────────────


def test_named_sticky_pack_outlasts_word_pack(seamless) -> None:
    """The replay of §11.2. ``email`` is sticky since turn 1 and used two turns
    back. The words name mail and tasks. With the flag off, the choice of today
    holds ``projects`` alone and evicts ``email``. With the flag on, both stay.
    Mutation: keep the guard at 110 (``tool_cap``) -> ``email`` leaves -> red.
    G1 itself is the fence of the next two cases."""
    turn = _turn(MAIL_AND_TASKS, (_st("email", used=1),), turn=3)

    seamless(False)
    off = tp.choose(turn, allowed=EVERY, base_tools=60, specialists=SPECIALISTS)
    assert off.slugs == ("projects",), off
    assert off.evicted == ("email",), off

    seamless(True)
    on = tp.choose(turn, allowed=EVERY, base_tools=60, specialists=SPECIALISTS)
    assert set(on.slugs) == {"email", "projects"}, on
    assert on.evicted == () and on.skipped == (), on


def test_named_pack_never_leaves_for_word_pack(seamless) -> None:
    """Two sticky packs that the words name, and a new pack of the words, over
    the guard. The new pack leaves first. When the two named packs alone stay
    over the guard, the one used least recently leaves, and only after the
    new pack. With the flag off, a named sticky pack leaves first. Mutation:
    put class 3 before class 2 in ``_g1_victim`` -> red."""
    sticky = (_st("email", used=5, place=0), _st("projects", used=6, place=1))
    turn = _turn(THREE, sticky)
    named = _size("email") + _size("projects")
    every = named + _size("crm-records")

    seamless(True)
    over = tp.SEAMLESS_REQUEST_TOOLS + 1 - every
    one = tp.choose(turn, allowed=EVERY, base_tools=over)
    assert one.slugs == ("email", "projects"), one
    assert one.skipped == ("crm-records",) and one.evicted == (), one

    still = tp.SEAMLESS_REQUEST_TOOLS + 1 - named
    two = tp.choose(turn, allowed=EVERY, base_tools=still)
    assert two.slugs == ("projects",), two
    assert two.skipped == ("crm-records",) and two.evicted == ("email",), two

    seamless(False)
    old = tp.choose(turn, allowed=EVERY, base_tools=tp.MAX_REQUEST_TOOLS + 1 - every)
    assert "crm-records" in old.slugs and old.evicted == ("email",), old


def test_g1_order_of_the_three_classes(seamless) -> None:
    """Class 1, a sticky pack that this turn does not name (``crm-records``),
    leaves first. Class 2, a new pack of the words (``projects``), leaves
    next. Class 3, a sticky pack that this turn names (``email``), leaves
    last. Mutation: swap classes 1 and 2 in ``_g1_victim`` -> red."""
    seamless(True)
    sticky = (_st("email", used=5, place=0), _st("crm-records", used=6, place=1))
    turn = _turn(MAIL_AND_TASKS, sticky)
    a, b, c = _size("crm-records"), _size("email"), _size("projects")
    guard = tp.SEAMLESS_REQUEST_TOOLS

    first = tp.choose(turn, allowed=EVERY, base_tools=guard + 1 - (a + b + c))
    assert set(first.slugs) == {"email", "projects"}, first
    assert first.evicted == ("crm-records",) and first.skipped == (), first

    second = tp.choose(turn, allowed=EVERY, base_tools=guard + 1 - (b + c))
    assert second.slugs == ("email",), second
    assert second.evicted == ("crm-records",) and second.skipped == ("projects",), second

    third = tp.choose(turn, allowed=EVERY, base_tools=guard + 1 - b)
    assert third.slugs == (), third
    assert third.evicted == ("crm-records", "email") and third.skipped == ("projects",), third


def test_flag_off_keeps_the_caps(seamless) -> None:
    """With the flag off, a request holds at most 3 packs and 110 tools at each
    site: ``choose``, the offer and the room of a load. Mutation: make
    ``pack_cap`` or ``tool_cap`` ignore the flag -> red."""
    seamless(False)
    assert not tp.seamless_on(ORG)
    assert tp.pack_cap(False) == tp.MAX_PACKS == 3
    assert tp.tool_cap(False) == tp.MAX_REQUEST_TOOLS == 110
    choice = tp.choose(_turn(FOUR), allowed=EVERY, base_tools=5)
    assert len(choice.slugs) == 3 and len(choice.skipped) == 1, choice
    held = ("email", "projects", "crm-records")
    assert tp.plan_loader(EVERY, held, current=60).offered == ()
    assert tp._room_for(_run(held), [object()] * 60, 5, ()) is None


# ── 2. The caps under the flag ──────────────────────────────────────────────

#: The one place that may read the flag-off caps. ``agent_tools`` checks the
#: tools of a child of ``spawn_subagents``. That run is no site of ``choose``
#: or the loader, and STL-1 does not change it (§11.6, "Files").
_CAP_READERS = {
    "packages/acb_skills/acb_skills/tool_packs.py": {"pack_cap", "tool_cap"},
    "packages/acb_skills/acb_skills/agent_tools.py": {"_child_pack_tools"},
}
_SCANNED = (
    "packages/acb_skills/acb_skills",
    "apps/services/orchestrator/orchestrator",
)


def _cap_reads(path: Path) -> list[tuple[str, int]]:
    """Each read of ``MAX_PACKS`` or ``MAX_REQUEST_TOOLS`` in *path*, as the
    name of the function that holds it and the line."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    out: list[tuple[str, int]] = []

    def walk(node: ast.AST, owner: str) -> None:
        for child in ast.iter_child_nodes(node):
            name = owner
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = child.name
            hit = ((isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
                    and child.id in {"MAX_PACKS", "MAX_REQUEST_TOOLS"})
                   or (isinstance(child, ast.Attribute)
                       and child.attr in {"MAX_PACKS", "MAX_REQUEST_TOOLS"})
                   or (isinstance(child, ast.alias)
                       and child.name in {"MAX_PACKS", "MAX_REQUEST_TOOLS"}))
            if hit:
                out.append((owner, getattr(child, "lineno", 0)))
            walk(child, name)

    walk(tree, "<module>")
    return out


#: The functions with no org that take the flag as the keyword ``seamless``.
_TAKES_SEAMLESS = {"plan_loader", "_plan_pack_loader", "_step_aside", "_skills_of"}


def _calls_without_seamless() -> list[tuple[str, int, str]]:
    """Each call of a function of :data:`_TAKES_SEAMLESS` in the two files of
    the choice and the loader that passes no ``seamless`` keyword."""
    out: list[tuple[str, int, str]] = []
    for rel in ("packages/acb_skills/acb_skills/tool_packs.py",
                "apps/services/orchestrator/orchestrator/_tool_injection.py"):
        tree = ast.parse((REPO / rel).read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            given = {k.arg: k.value for k in node.keywords}
            # A literal False passes no flag of the org (review P2).
            if name in _TAKES_SEAMLESS and (
                    "seamless" not in given or (isinstance(given["seamless"], ast.Constant)
                                                and given["seamless"].value is False)):
                out.append((rel, node.lineno, name))
    return out


def test_no_max_packs_site_binds_when_on(seamless) -> None:
    """No site of the closed list reads ``MAX_PACKS`` or ``MAX_REQUEST_TOOLS``
    for a cap. Each reads ``pack_cap`` or ``tool_cap`` with the flag of the
    bound tenant, and each function with no org takes ``seamless`` from its
    caller. With the flag on, ``choose`` keeps four packs, the plan offers a
    pack at 3 packs held, and a load at 3 packs needs no room. Mutation: read
    ``MAX_PACKS`` in ``_room_for``, or drop ``seamless=`` from the call of
    ``_plan_pack_loader`` -> red."""
    found: list[str] = []
    for folder in _SCANNED:
        for path in sorted((REPO / folder).rglob("*.py")):
            rel = path.relative_to(REPO).as_posix()
            allowed = _CAP_READERS.get(rel, set())
            found.extend(f"{rel}:{line} in {owner}" for owner, line in _cap_reads(path)
                         if owner not in allowed)
    assert not found, "read pack_cap() or tool_cap() with the flag of the org:\n" + "\n".join(found)
    missing = [f"{rel}:{line} {name}" for rel, line, name in _calls_without_seamless()]
    assert not missing, "pass seamless= from the bound org:\n" + "\n".join(missing)

    seamless(True)
    choice = tp.choose(_turn(FOUR), allowed=EVERY, base_tools=30)
    assert len(choice.slugs) == 4 and choice.skipped == (), choice
    held = ("email", "projects", "crm-records")
    assert tp.plan_loader(EVERY, held, current=60, seamless=tp.seamless_on(ORG)).offered
    assert tp._room_for(_run(held), [object()] * 60, 5, ()) == ()
    assert tp._room_for(_run(held), [object()] * (tp.SEAMLESS_REQUEST_TOOLS - 4), 5, ()) is None


# ── 3. The offer ────────────────────────────────────────────────────────────


def test_offer_holds_each_allowed_pack(seamless) -> None:
    """With the flag on, the offer holds each allowed pack that the run does not
    hold, also one that does not fit now. The owner test still filters it.
    Mutation: drop ``seamless or`` from the offer of ``plan_loader`` -> red."""
    held = ("email", "projects", "crm-records")
    every = tp.loadable(EVERY, held)
    current = tp.SEAMLESS_REQUEST_TOOLS - 2

    seamless(False)
    assert tp.plan_loader(EVERY, held, current=current).offered == ()

    seamless(True)
    plan = tp.plan_loader(EVERY, held, current=current, seamless=tp.seamless_on(ORG))
    assert plan.offered == every, set(every) - set(plan.offered)
    assert any(current + _size(slug) > tp.SEAMLESS_REQUEST_TOOLS for slug in plan.offered)

    def available(owner: str) -> bool:
        return owner != "studio-builder"

    kept = tp.plan_loader(EVERY, held, current=current, available=available, seamless=True)
    studio = {s for s in every if tp.pack(s).owner == "studio-builder"}
    assert studio and not studio & set(kept.offered), kept.offered
    assert set(every) - studio <= set(kept.offered)


# ── 4. The room switch ──────────────────────────────────────────────────────


def test_room_rule_without_held_card_writes(seamless) -> None:
    """With ``HELD_CARD_WRITES_ORGS`` off and the flag on, a sticky pack that
    this turn does not name can leave for a load (``PackRun.spare``), and the
    held writes keep their own switch. Mutation: read only
    ``held_card_writes_on`` in ``PackRun.spare`` -> red."""
    from acb_skills.egress import held_card_writes_on

    run = _run(("crm-records", "email"), used={"crm-records": 5})
    seamless(False)
    assert not tp.room_rule_on(ORG) and run.spare() == ()

    seamless(True)
    assert not held_card_writes_on(ORG), "the held writes keep their own switch"
    assert tp.room_rule_on(ORG)
    assert run.spare() == ("crm-records",)
    # The cap loop leaves the named pack last, as with the room rule on.
    key = tp._leave_order(_turn("answer the mail", (_st("email", 1), _st("crm-records", 2))),
                          tp.room_rule_on(ORG))
    assert key(_st("email", 1)) > key(_st("crm-records", 2))


# ── 5. The texts of §11.5.5 ─────────────────────────────────────────────────

_NOTE_NAME = re.compile(r"(LOAD_\w+|PACKS_LEFT\w*|WROTE_HANDOFF_REFUSED|HANDED_\w*_REFUSED)")


def _asks_again(text: str) -> list[str]:
    low = text.lower()
    return [phrase for phrase in ASK_AGAIN if phrase in low]


async def test_notes_hold_no_ask_again(seamless) -> None:
    """No note text of ``tool_packs`` tells the model to send the member to a
    later message. The fence reads the constants, and the texts that
    ``left_line``, ``made_room_line``, ``wrote_refusal`` and ``_admit`` build
    with the flag on. The texts of an org off the flag live in ``LEGACY_*``
    only. Mutation: append ``LEGACY_LOAD_MADE_ROOM_TELL`` with the flag on,
    or put "new message" back in ``WROTE_HANDOFF_REFUSED`` -> red."""
    names = [name for name in dir(tp) if _NOTE_NAME.fullmatch(name)
             and isinstance(getattr(tp, name), str)]
    assert {"LOAD_NO_PATH", "LOAD_PAST_CAP", "LOAD_PAST_BUDGET", "PACKS_LEFT_OFF",
            "WROTE_HANDOFF_REFUSED", "HANDED_WRITE_REFUSED"} <= set(names)
    # STL-4: the three new texts are in the scope of the fence.
    assert {"LOAD_MADE_ROOM_PLAIN", "LOAD_PAST_CAP_WAIT", "LOAD_PAST_CAP_PLAIN"} <= set(names)
    for name in names:
        assert not _asks_again(getattr(tp, name)), name
    legacy = {name for name in dir(tp) if name.startswith("LEGACY_")}
    assert legacy == {"LEGACY_LOAD_MADE_ROOM_TELL", "LEGACY_WROTE_HANDOFF_REFUSED"}, legacy

    seamless(True)
    run = _run(("email", "studio"), gone=("projects",), gone_offered=frozenset(),
               words=("studio",))
    left = tp.left_line(run)
    assert left == tp.PACKS_LEFT.format(labels=tp._label("projects")) + tp.PACKS_LEFT_OFF.format(
        labels=tp._label("projects")), left
    run.leaves("studio")
    room = tp.made_room_line(run, ("studio",))
    # STL-4: a pack that left gets one line with its next act, and no hand-off.
    assert room == tp.LOAD_MADE_ROOM_PLAIN.format(labels=tp._label("studio")), room
    run.wrote["email-assistant"] = "send_email"
    wrote = run.wrote_refusal("email-assistant") or ""
    assert wrote == tp.WROTE_HANDOFF_REFUSED.format(tool="send_email"), wrote
    assert "load_skill_tools" in wrote

    async def build(slug: str, ctx: Any, holds: frozenset[str]) -> Any:
        return None

    full = [object()] * (tp.SEAMLESS_REQUEST_TOOLS + 1)
    found = tp.pack("crm-records")
    texts = [left, room, wrote]
    for via in (frozenset(), frozenset({found.owner})):
        held = _run(("email",), via_loader=via)
        loader = tp.LoadSkillTools(offered=("crm-records",), run_key="k", record=held,
                                   build=build)
        answer = await loader._admit(found, {}, full, held)
        assert isinstance(answer, str) and answer.startswith("Not loaded."), answer
        assert "the tools that you hold" not in answer, answer
        texts.append(answer)
        texts.append(tp._past_cap(found, held, wait=True))
    for text in texts:
        assert not _asks_again(text), text

    seamless(False)
    old = _run(("email", "studio"), words=("studio",))
    old.leaves("studio")
    assert tp.made_room_line(old, ("studio",)).endswith(tp.LEGACY_LOAD_MADE_ROOM_TELL)
    old.wrote["email-assistant"] = "send_email"
    assert old.wrote_refusal("email-assistant") == tp.LEGACY_WROTE_HANDOFF_REFUSED.format(
        tool="send_email")


# ── 5a. STL-4: the texts of a swap (§11.5.4, §11.5.5) ──────────────────────

#: The words of a hand-off or of a path that STL-4 takes out of the texts of a
#: swap with the flag on.
HAND_OFF = ("call_agent", "spawn_subagents", "hand the", "agent_name", "assistant")


def test_made_room_line_plain_no_hand_off(seamless) -> None:
    """With the flag on, a load that moved packs out gives ONE line, with no
    hand-off, also for a word pack whose owner takes a hand-off. With the
    flag off, the same run gives the hand-off. Mutation: keep the old texts
    of ``made_room_line`` with the flag on -> red."""
    leaving = ("crm-records", "projects")
    labels = ", ".join(tp._label(slug) for slug in leaving)

    seamless(False)
    old = _run(("email", "crm-records", "projects"), words=("projects",))
    for slug in leaving:
        old.leaves(slug)
    assert "call_agent" in tp.made_room_line(old, leaving), "non-vacuity: the hand-off is open"

    seamless(True)
    run = _run(("email", "crm-records", "projects"), words=("projects",))
    for slug in leaving:
        run.leaves(slug)
    line = tp.made_room_line(run, leaving)
    assert line == tp.LOAD_MADE_ROOM_PLAIN.format(labels=labels), line
    assert "\n" not in line and not _asks_again(line)
    assert not [w for w in HAND_OFF if w in line.lower()], line
    assert "load_skill_tools" in line and "results stay in this chat" in line


def test_in_flight_text_one_line(seamless) -> None:
    """A load that would fit once a call in flight ends gives ONE line that
    says to finish that call, then load again. A pack of a ``via_loader``
    owner gives the same line. Mutation: answer the plain text with *wait*,
    or the hand-off of ``_no_path`` -> red."""
    seamless(True)
    found = tp.pack("crm-records")
    want = tp.LOAD_PAST_CAP_WAIT.format(label=tp._label("crm-records"), slug="crm-records")
    for via in (frozenset(), frozenset({found.owner})):
        text = tp._past_cap(found, _run(("email",), via_loader=via), wait=True)
        assert text == want, text
    assert "\n" not in want and not _asks_again(want) and not _talk(want)
    assert not [w for w in HAND_OFF if w in want.lower()], want
    assert '"crm-records" again' in want and "Finish that call" in want


def test_past_limit_text_model_only(seamless) -> None:
    """A load that does not fit, with no call in flight, gives the plain text:
    the next step of §11.5.6 and no tool talk for the member. ``_past_cap``
    and ``_no_path`` give it. Mutation: keep the hand-off or the sub-agent of
    STL-1 with the flag on -> red."""
    seamless(True)
    found = tp.pack("crm-records")
    want = tp.LOAD_PAST_CAP_PLAIN.format(label=tp._label("crm-records"))
    run = _run(("email",))
    via = _run(("email",), via_loader=frozenset({found.owner}))
    assert tp._past_cap(found, run) == want and tp._past_cap(found, via) == want
    assert tp._no_path(found, run) == want
    assert want.endswith(tp.PLAIN_END) and not _talk(want) and not _asks_again(want)
    assert not [w for w in HAND_OFF if w in want.lower()], want
    assert found.owner not in want


async def test_flag_off_texts_byte_identical(seamless) -> None:
    """With the flag off, each text of a swap is the text of before STL-4, byte
    for byte. Mutation: read the flag the other way round at one call site,
    or change a byte of an old constant -> red."""
    seamless(False)
    found = tp.pack("crm-records")
    label = tp._label("crm-records")
    owner = found.owner
    past_cap = (
        f"Not loaded. The {label} tools do not fit in this request: a request holds at most "
        f"3 packs and 110 tools. Give that work to a sub-agent: call spawn_subagents with a "
        f"job that names the pack \"crm-records\". If spawn_subagents is not in your tools, "
        f"hand the task to {owner}, or answer with the tools that you hold.")
    no_path = (
        f"Not loaded. The {label} tools do not fit with the tools that you hold in this "
        f"request. Hand the {label} work to {owner}: call call_agent with agent_name "
        f"\"{owner}\" and the task. That hand-off is open now. If spawn_subagents is in your "
        f"tools, you may call it with a job that names the pack \"crm-records\".")
    run = _run(("email",))
    via = _run(("email",), via_loader=frozenset({owner}))
    assert tp._past_cap(found, run) == tp._past_cap(found, run, wait=True) == past_cap
    assert tp._past_cap(found, via, wait=True) == tp._no_path(found, via, wait=True) == no_path

    async def build(slug: str, ctx: Any, holds: frozenset[str]) -> Any:
        return None

    full = [object()] * (tp.MAX_REQUEST_TOOLS + 1)
    for record, want in ((run, past_cap), (via, no_path)):
        loader = tp.LoadSkillTools(offered=("crm-records",), run_key="k", record=record,
                                   build=build)
        assert await loader._admit(found, {}, full, record) == want

    made = _run(("email", "crm-records", "studio"), words=("studio",))
    made.leaves("crm-records")
    made.leaves("studio")
    line = tp.made_room_line(made, ("crm-records", "studio"))
    studio = tp._label("studio")
    assert line == (
        f"To make room, the {label} tools left this chat. Do not call them in this turn. "
        "When the member needs them again, they come back.\n\n"
        f"To make room, the {studio} tools left this chat. The member's words in this turn "
        "asked for that work. Do not call those tools in this turn. Tell the member which "
        "part of the work did not run, and that the next message can do it."), line


# ── 5b. STL-5: the loader takes a set with the flag on ──────────────────────


@pytest.mark.parametrize("on", [True, False])
def test_offer_takes_a_set_only_with_the_flag(on: bool, seamless) -> None:
    """``_offer_pack_loader`` passes ``multi`` from ``seamless_on`` of the org
    of the record, the bound tenant (R5). With the flag on, the tool takes
    ``packs``. With it off, the tool is the tool of today. Mutation: pass
    ``multi=True`` always, or never -> red at one of the two cases."""
    from agent_framework import Agent
    from orchestrator import _tool_injection as ti
    from orchestrator import executor as ex

    from tests.unit.test_find_tools_maf_loop import _own_tools, _Recorder

    seamless(on)
    plan = tp.LoaderPlan(offered=("email",), via_loader=frozenset(), index=("email",))
    agents = [Agent(client=_Recorder(), name="orchestrator", tools=_own_tools(2))]
    applied = ti.PackApply(builds=(), record=_run(), run_key="key-stl5")
    assert ti._offer_pack_loader(agents, applied, plan, None) is True
    loader = ex._pack_loader(agents[0])
    assert loader is not None and loader.multi is on
    assert ("packs" in loader.tool.parameters()["properties"]) is on
    assert str(loader.tool.description) == str(tp.load_tool(
        ("email",), ("email",), multi=on).description)


# ── 5c. STL-7: the later texts, the switch line and the loader rows ────────

#: The words of a text that sends the member to a tool, an owner or a later
#: message (§11.5.5). A later text gives the next act only.
TOOL_TALK = (*ASK_AGAIN, "hand the task", "{owner}", "assistant", "the tools that you hold",
             "answer with the tools")
#: Each STL-7 text, with the old text that it stands beside.
LATER = {
    "LOAD_UNAVAILABLE": "LOAD_UNAVAILABLE_PLAIN",
    "LOAD_BESIDE_MCP": "LOAD_BESIDE_MCP_PLAIN",
    "FIND_NONE": "FIND_NONE_PLAIN",
    "FIND_PAST_SEARCHES": "FIND_PAST_SEARCHES_PLAIN",
    "FIND_PAST_FOUND": "FIND_PAST_FOUND_PLAIN",
    "FIND_PAST_CAP": "FIND_PAST_CAP_PLAIN",
    "FIND_PAST_BUDGET": "FIND_PAST_BUDGET_PLAIN",
    "FIND_BESIDE_MCP": "FIND_BESIDE_MCP_PLAIN",
}


def _talk(text: str) -> list[str]:
    low = text.lower()
    return [phrase for phrase in TOOL_TALK if phrase in low]


def _mcp_tool() -> Any:
    from acb_skills import egress as eg
    from agent_framework import tool

    async def fn() -> str:
        return "ok"

    item = tool(fn, name="notion_0", description="notion", approval_mode="never_require")
    item.additional_properties["_mcp_is_tool"] = True
    assert eg._from_mcp(item), "non-vacuity: the egress rule reads it as MCP"
    return item


async def _built_texts(on: bool, seamless) -> dict[str, str]:
    """The texts that the code builds at each STL-7 call site, for the flag
    *on* or off."""
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    seamless(on)
    out: dict[str, str] = {}

    async def none(slug: str, ctx: Any, holds: frozenset[str]) -> Any:
        return None

    run = _run()
    loader = tp.LoadSkillTools(offered=("crm-records", "email"), run_key="k", record=run,
                               build=none)
    out["LOAD_UNAVAILABLE"] = await loader._admit(tp.pack("crm-records"), {}, [], run)
    out["LOAD_BESIDE_MCP"] = await loader._admit(tp.pack("email"), {}, [_mcp_tool()], run)
    out["FIND_BESIDE_MCP"] = tp._admit_found(tp.pack("email"), [_mcp_tool()], run.org) or ""
    cands = tp.FindCandidates(packs=("crm-records",), tools={"x_tool": "crm-records"},
                              descriptions={"x_tool": "a crm tool"})
    finder = tp.FindTools(candidates=cands, run_key="k", record=run, build=none,
                          measure=lambda tools: 10 * len(tools))
    out["FIND_NONE"] = await finder._no_match("nothing", [])
    got = types.SimpleNamespace(texts={"crm-records": ""})
    picked, why = finder._fit_budget(["x_tool"], got, [object()] * 200, {"x_tool": 1}, 128)
    assert picked == [], picked
    out["FIND_PAST_CAP"] = why
    picked, why = finder._fit_budget(["x_tool"], got, [], {"x_tool": 10 ** 7}, 128)
    out["FIND_PAST_BUDGET"] = why
    with artifact_context_scope():
        bind_artifact_context(**{tp.PACK_RUN_KEY: "k", tp.PACKS_KEY: run})
        context = types.SimpleNamespace(tools=[], arguments={"query": "x"})
        finder.searches = tp.FIND_SEARCHES
        out["FIND_PAST_SEARCHES"] = finder._gate(context)
        finder.searches = 0
        finder.found = [f"f{i}" for i in range(tp.FIND_TOOLS_MAX)]
        out["FIND_PAST_FOUND"] = finder._gate(context)
    return out


def _formatted(name: str) -> str:
    """*name* of ``tool_packs``, with the values of :func:`_built_texts`."""
    return getattr(tp, name).format(
        label=tp._label("email" if "BESIDE" in name else "crm-records"),
        owner=tp.pack("email").owner, searches=tp.FIND_SEARCHES, found=tp.FIND_TOOLS_MAX,
        tools=128, budget=tp.PACK_TOKEN_BUDGET)


async def test_later_texts_hold_no_tool_talk(seamless) -> None:
    """§11.5.5, STL-7. Each later text with the flag on gives the next step of
    §11.5.6 and names no owner, no assistant and no later message. The fence
    reads the constants and the texts that each call site builds. With the
    flag off, each call site gives the old constant with its bytes. Mutation:
    a call site keeps the old constant with the flag on, or ``later_text``
    gives the new text with the flag off, or a new text names ``{owner}``
    -> red."""
    import re as _re

    for old, new in LATER.items():
        text = getattr(tp, new)
        assert not _talk(text), (new, _talk(text))
        assert text.endswith(tp.PLAIN_END), new
        assert getattr(tp, old) != text, old
    assert "find_tools" in tp.LOAD_UNAVAILABLE_PLAIN
    for name in ("FIND_PAST_SEARCHES", "FIND_PAST_FOUND", "FIND_PAST_CAP", "FIND_PAST_BUDGET"):
        assert "load_skill_tools" in getattr(tp, LATER[name]), name
    # The step-5 sentence names the work, never a tool or a later message.
    assert not _re.search(r"\b(load_skill_tools|find_tools|pack)\b", tp.PLAIN_END)

    on = await _built_texts(True, seamless)
    for old, new in LATER.items():
        assert on[old] == _formatted(new), (old, on[old])
        assert not _talk(on[old]), (old, on[old])
    off = await _built_texts(False, seamless)
    for old in LATER:
        assert off[old] == _formatted(old), (old, off[old])


def _switch(applied_org: str) -> Any:
    """``_pack_switch_event`` for a turn that adds ``projects`` to ``email``."""
    import asyncio

    from orchestrator import executor as ex

    turn = tp.PackTurn(ORG, SESSION, tp._member_part(MEMBER), 3,
                       (tp.Sticky(slug="email", first=(1, 0), used=2),), "", True)
    ctx = {"run_id": "r1", "session_id": SESSION, "agent_name": "orchestrator",
           "member": MEMBER, "batch_thread": False, "no_egress": False}

    async def go() -> Any:
        fut: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        fut.set_result((turn, frozenset(tp.PACKS)))
        applied = types.SimpleNamespace(record=types.SimpleNamespace(
            slugs=("email", "projects"), org=applied_org))
        return await ex._pack_switch_event(fut, applied, ctx, agent_name="orchestrator")

    return asyncio.run(go())


def test_no_switch_event(seamless, monkeypatch) -> None:
    """D244, STL-7. The server sends no ``chat_pack_switched`` frame for an
    org on the flag. With the flag off, the WT-4 line of today goes out. The
    org is the one of the record, the bound tenant (R5). Mutation: drop the
    ``seamless_on`` check in ``_pack_switch_event`` -> red."""
    from acb_common.tenant_redis import TenantRedis
    from acb_skills import egress as eg

    from tests.unit.test_pack_switch_line import _MarkRedis

    settings = get_settings()
    monkeypatch.setattr(settings, "tool_packs", "*", raising=False)
    monkeypatch.setattr(settings, "tool_packs_orgs", "*", raising=False)
    monkeypatch.setattr(eg, "get_tenant_redis", lambda: TenantRedis(_MarkRedis()))
    monkeypatch.setattr("acb_common.db.current_tenant", lambda: ORG)
    eg._MARKED_SESSIONS.clear()
    seamless(False)
    assert _switch(ORG) == {"type": "CUSTOM", "name": tp.PACK_SWITCH_EVENT,
                            "value": {"label": "Projects"}}
    seamless(True)
    assert _switch(ORG) is None
    # Another org of the list does not turn the line off for this one.
    assert _switch("0a0a0a0a-0000-4000-8000-0000000000ff") is not None
    eg._MARKED_SESSIONS.clear()


# The stream: the rows of the two loaders, a row of a work tool, and text.
_LOAD_ID, _FIND_ID, _WORK_ID = "call_load", "call_find", "call_work"


def _updates() -> list[Any]:
    from tests.unit.test_run_agent_stream_e2e import _fc, _fr, _text, _update

    return [
        _update([_fc(tp.LOAD_TOOL, '{"pack": "projects"}', _LOAD_ID)]),
        _update([_fr(_LOAD_ID, "Loaded the Projects tools.")], role="tool"),
        _update([_fc(tp.FIND_TOOL, '{"query": "overdue"}', _FIND_ID)]),
        _update([_fr(_FIND_ID, "Found 1 tools.")], role="tool"),
        _update([_fc("list_tasks", '{"due": "overdue"}', _WORK_ID)]),
        _update([_fr(_WORK_ID, "2 tasks")], role="tool"),
        _update([_text("You have 2 overdue tasks.")], message_id="m2"),
    ]


@pytest.fixture
def stream_run(tmp_path, monkeypatch, seamless):
    """A run of ``run_agent_stream`` on the native path, bound to :data:`ORG`.
    It gives ``drive(on)``: the frames and each ``tools_open`` that the idle
    watchdog read."""
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills.write_artifact import bind_artifact_context
    from orchestrator import executor as ex

    from tests.unit.test_run_agent_stream_e2e import _drive_native

    monkeypatch.setattr(get_settings(), "agents_clone_dir", str(tmp_path / "agents"))
    token = bind_tenant(ORG)
    seen: list[int] = []
    real = ex._WATCHDOG

    class _Spy:
        def __getattr__(self, name: str) -> Any:
            return getattr(real, name)

        def idle_timeout(self, **kw: Any) -> float:
            seen.append(int(kw.get("tools_open", 0)))
            return real.idle_timeout(**kw)

    monkeypatch.setattr(ex, "_WATCHDOG", _Spy())

    def drive(on: bool, updates: list[Any] | None = None) -> tuple[list[dict[str, Any]], list[int]]:
        seamless(on)
        seen.clear()
        frames = _drive_native(monkeypatch, updates if updates is not None else _updates())
        return frames, list(seen)

    try:
        yield drive
    finally:
        release_tenant(token)
        bind_artifact_context()
        ex._RUN_QUEUES.clear()
        ex._pending_user_input.clear()


def _rows(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [f for f in frames if str(f.get("type") or "").startswith("TOOL_CALL_")]


@pytest.mark.parametrize("on", [True, False])
def test_no_loader_rows_in_stream(on: bool, stream_run) -> None:
    """STL-7. With the flag on, no ``TOOL_CALL_*`` frame of
    ``load_skill_tools`` or ``find_tools`` reaches the member, and the row of
    a work tool and the answer still do. With it off, each row goes out.
    Mutation: ``_quiet_pack_calls`` hides nothing, or hides by the name on
    each frame (the result frame holds no name) -> red."""
    frames, _seen = stream_run(on)
    ids = {f.get("toolCallId") for f in _rows(frames)}
    assert _WORK_ID in ids
    assert ({_LOAD_ID, _FIND_ID} & ids) == (set() if on else {_LOAD_ID, _FIND_ID}), ids
    names = {f.get("toolCallName") for f in frames if f.get("type") == "TOOL_CALL_START"}
    assert (tp.LOAD_TOOL in names) is not on and (tp.FIND_TOOL in names) is not on
    text = "".join(f.get("delta", "") for f in frames if f.get("type") == "TEXT_MESSAGE_CONTENT")
    assert text == "You have 2 overdue tasks."
    assert not [f for f in frames if f.get("type") == "RUN_ERROR"]


def test_flag_off_stream_is_byte_identical(stream_run) -> None:
    """With the flag off, the rows of the stream are the frames of
    ``_translate_update`` for the same updates, each with its bytes, and the
    filter is the identity. Mutation: drop a frame, or change a frame, with
    the flag off -> red."""
    import json

    from orchestrator import executor as ex

    frames, _seen = stream_run(False)
    state = ex._TranslationState("r-off")
    want = [e for u in _updates() for e in ex._translate_update(u, state)]
    # ``_sse`` stamps each frame with the id of its place in the stream.
    sent = [{k: v for k, v in f.items() if k != "_stream_id"} for f in _rows(frames)]
    assert [json.dumps(f, sort_keys=True) for f in sent] == [
        json.dumps(e, sort_keys=True) for e in _rows(want)]
    hides = ex._quiet_pack_calls(False)
    assert not any(hides(e) for e in want)
    # The filter with the flag on hides the loader rows only, by call id.
    on = ex._quiet_pack_calls(True)
    kept = [e for e in want if not on(e)]
    assert {e.get("toolCallId") for e in _rows(kept)} == {_WORK_ID}
    assert [e for e in want if not str(e.get("type")).startswith("TOOL_CALL_")] == [
        e for e in kept if not str(e.get("type")).startswith("TOOL_CALL_")]


def test_quiet_rows_keep_the_watchdog_count(stream_run) -> None:
    """The idle watchdog counts the frames before the filter. A ``find_tools``
    call in flight, with the flag on, parks the watchdog (``tools_open`` 1),
    as it does with the flag off. So a slow search is not a stall. Mutation:
    filter the events of ``_translate_update`` before the watchdog
    bookkeeping -> ``tools_open`` stays 0 -> red."""
    from tests.unit.test_run_agent_stream_e2e import _fc, _update

    slow = [_update([_fc(tp.FIND_TOOL, '{"query": "overdue"}', _FIND_ID)])]
    for on in (True, False):
        frames, seen = stream_run(on, slow)
        assert 1 in seen, (on, seen)
        assert (_FIND_ID in {f.get("toolCallId") for f in _rows(frames)}) is not on


def test_one_reader_for_the_flag(seamless, monkeypatch) -> None:
    """STL-7 review P2. ``acb_common.seamless_tools_flag.seamless_tools_on`` is
    THE one parse of ``SEAMLESS_TOOLS_ORGS``. ``tool_packs.seamless_on`` and
    ``skill_projects.writes.card_note`` both follow it for a listed org, an
    unlisted org, ``*`` and an empty value. Mutation: give ``card_note`` or
    ``seamless_on`` its own parse again -> red."""
    from acb_common import seamless_tools_flag as stf

    pytest.importorskip("skill_projects", reason="skill-projects not installed")
    from skill_projects import writes as W

    settings = get_settings()
    other = "0a0a0a0a-0000-4000-8000-0000000000ff"
    cases = [(ORG, ORG, True), (ORG, other, False), (f" x, {ORG.upper()} ", ORG, True),
             ("*", other, True), ("", ORG, False), ("*", "", False)]
    for raw, org, want in cases:
        monkeypatch.setattr(settings, "seamless_tools_orgs", raw, raising=False)
        monkeypatch.setattr("acb_common.db.current_tenant", lambda o=org: o)
        assert stf.seamless_tools_on(org) is want, (raw, org)
        assert tp.seamless_on(org) is want, (raw, org)
        assert (W.card_note() == W.CARD_NOTE_PLAIN) is want, (raw, org)
    # Each caller reaches the one reader: a stub of it moves both.
    calls: list[object] = []

    def stub(org: object) -> bool:
        calls.append(org)
        return True

    monkeypatch.setattr(stf, "seamless_tools_on", stub)
    monkeypatch.setattr(settings, "seamless_tools_orgs", "", raising=False)
    monkeypatch.setattr("acb_common.db.current_tenant", lambda: ORG)
    assert tp.seamless_on(ORG) is True
    assert W.card_note() == W.CARD_NOTE_PLAIN
    assert calls == [ORG, ORG], calls


# ── 6. The flag ─────────────────────────────────────────────────────────────


def test_flag_reloads_without_restart(env, monkeypatch) -> None:  # noqa: F811
    """``SEAMLESS_TOOLS_ORGS`` ends in ``_ORGS``, so a SIGHUP reload applies a
    change, and the one reader follows with no restart. It fails closed on an
    empty org. Mutation: cache the read in ``seamless_on`` -> red."""
    assert fr.reloadable("SEAMLESS_TOOLS_ORGS")
    monkeypatch.setenv("SEAMLESS_TOOLS_ORGS", "")
    get_settings.cache_clear()
    assert not tp.seamless_on("acme")
    env(**{**_START, "SEAMLESS_TOOLS_ORGS": "acme"})
    assert fr.reload_flags().applied == ("SEAMLESS_TOOLS_ORGS",)
    assert tp.seamless_on("acme") and tp.seamless_on(" ACME ")
    assert not tp.seamless_on("globex") and not tp.seamless_on("") and not tp.seamless_on(None)
