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
    # A word pack that left with no hand-off still gets a next act (review P1).
    assert room == tp.LOAD_MADE_ROOM_ASKED.format(
        labels=tp._label("studio")) + tp.LOAD_MADE_ROOM_TELL, room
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
    for text in texts:
        assert not _asks_again(text), text

    seamless(False)
    old = _run(("email", "studio"), words=("studio",))
    old.leaves("studio")
    assert tp.made_room_line(old, ("studio",)).endswith(tp.LEGACY_LOAD_MADE_ROOM_TELL)
    old.wrote["email-assistant"] = "send_email"
    assert old.wrote_refusal("email-assistant") == tp.LEGACY_WROTE_HANDOFF_REFUSED.format(
        tool="send_email")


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
