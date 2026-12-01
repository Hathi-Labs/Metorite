"""STL-2 (task 4682): load by budget, not by count. ``one_assistant_context.md``
§11.5.2 and D244 item 8.

With ``SEAMLESS_TOOLS_ORGS`` naming the org, the held packs (schema and rules,
:data:`tool_packs.PACK_TOKENS`) and the found tools share ONE budget of 32,000
tokens, and the request still holds at most 128 tools. ``room_ok`` is the one
rule, and each of the six room sites calls it. The base tools and the MCP
tools never count. With the flag off, each site counts as before, and
``find_tools`` keeps ``FIND_SCHEMA_TOKENS``. Each case names, in its
docstring, the mutation that turns it red (R7).

Run: ``uv run pytest tests/unit/test_pack_tokens.py -q``.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp

REPO = Path(__file__).resolve().parents[2]
ORG = "0a0a0a0a-0000-4000-8000-0000000000c2"
SESSION = "chat-stl2"
EVERY = frozenset(sf.pack_slugs())
ALLOW = frozenset(tp.loadable(EVERY))
#: Six packs of owners that the step-aside does not touch: 29,736 tokens and
#: 101 tools on the table of 2026-12-01. No pack of the Projects owner with
#: 11 tools or more fits beside them.
HELD = ("email", "email-setup", "studio-more", "crm-records", "studio", "studio-apps")
#: The pack that takes :data:`HELD` past the budget, with 9 tools only.
OVER = "studio-workflows"


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "pack_tokens_script", REPO / "scripts" / "pack_tokens.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _size(slug: str) -> int:
    return len(sf.SKILL_FAMILIES[slug]["tools"])


def _sizes(slugs: Any) -> int:
    return sum(_size(s) for s in slugs)


@pytest.fixture
def seamless(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "held_card_writes_orgs", "", raising=False)

    def _set(on: bool) -> None:
        monkeypatch.setattr(settings, "seamless_tools_orgs", ORG if on else "", raising=False)

    _set(False)
    return _set


def _run(slugs: tuple[str, ...] = (), **over: Any) -> tp.PackRun:
    values: dict[str, Any] = {
        "org": ORG, "session": SESSION, "member_part": tp._member_part("jane@acme.test"),
        "turn": 9, "stored": True, "slugs": slugs,
        "first": {s: (9, i) for i, s in enumerate(slugs)},
        "held": dict.fromkeys(slugs, False), "refusals": {},
    }
    values.update(over)
    return tp.PackRun(**values)


def _turn(words: str = "", sticky: tuple[tp.Sticky, ...] = (), skills: tuple[Any, ...] = ()
          ) -> tp.PackTurn:
    return tp.PackTurn(ORG, SESSION, tp._member_part("jane@acme.test"), 9, sticky, words,
                       True, skills=skills)


class _Item:
    """A live tool with a known price for the stub measure."""

    def __init__(self, name: str, tokens: int = 1) -> None:
        self.__name__ = name
        self.name = name
        self.tokens = tokens


def _measure(items: Any) -> int:
    return sum(getattr(item, "tokens", 1) for item in items)


def _finder(record: tp.PackRun, measure: Any = _measure) -> tp.FindTools:
    candidates = tp.FindCandidates(
        packs=("settings",), tools={"probe": "settings"},
        descriptions={"probe": "Change the colour theme of the workspace settings."})

    async def build(*_a: Any, **_k: Any) -> None:
        return None

    return tp.FindTools(candidates=candidates, run_key="key-stl2", record=record,
                        build=build, measure=measure)


def _gathered(tokens: int) -> tp._Gathered:
    return tp._Gathered(made={"probe": _Item("probe", tokens)}, held={"settings": True},
                        texts={"settings": ""})


def _missing_rows() -> list[str]:
    return [slug for slug in tp.PACKS if tp.is_pack(slug)
            and (slug not in tp.PACK_TOKENS or tp.PACK_TOKENS[slug] <= 0)]


# ── 1. The table ────────────────────────────────────────────────────────────


def test_table_matches_the_registry() -> None:
    """The script measures each pack again in this process: the built tool
    functions by ``schema_tokens`` and the rules block. The table in
    ``tool_packs.py`` and the golden must equal it. Mutation: change one
    row, or one tool or rules text of a pack -> red."""
    script = _script()
    table = script.measure()
    hint = f"PACK_TOKENS is stale. Run: {script.WRITE_HINT}"
    assert table == tp.PACK_TOKENS, hint
    assert script.stale(table) == [], hint
    assert set(table) == {s for s in tp.PACKS if tp.is_pack(s)}, hint


def test_every_pack_has_a_row(monkeypatch) -> None:
    """Each pack has a row above 0, and the table holds no slug that is no
    pack. A pack with no row fails this test. Mutation: delete a row of
    ``PACK_TOKENS`` -> red."""
    assert _missing_rows() == []
    assert set(tp.PACK_TOKENS) <= set(tp.PACKS)
    monkeypatch.setitem(sf.SKILL_FAMILIES, "zz-new", {
        "label": "ZZ", "summary": "z", "description": "z", "owner": "x-agent",
        "tools": ("zz_t0",)})
    monkeypatch.setitem(tp.PACKS, "zz-new", tp.Pack(slug="zz-new", rules="ZZ"))
    assert _missing_rows() == ["zz-new"]


# ── 2. The budget at each site ──────────────────────────────────────────────


def _case_choose(seamless: Any) -> None:
    sticky = tuple(tp.Sticky(slug=s, first=(1, i), used=8)
                   for i, s in enumerate((*HELD, OVER)))
    choice = tp.choose(_turn(sticky=sticky), allowed=EVERY, base_tools=5)
    assert choice.evicted, choice
    assert tp.pack_tokens(choice.slugs) <= tp.PACK_TOKEN_BUDGET, choice


def _case_step_aside(seamless: Any) -> None:
    order = ["studio-share", "email", "email-setup", "studio-more", "projects", "projects-plan"]
    layers = {"studio-share": "sticky", **dict.fromkeys(order[1:4], "words"),
              "projects": "words", "projects-plan": "words"}
    sticky = {"studio-share": tp.Sticky(slug="studio-share", first=(1, 0), used=2)}
    trial = order[1:]
    assert tp.pack_tokens(trial) > tp.PACK_TOKEN_BUDGET
    assert _sizes(order) <= tp.SEAMLESS_REQUEST_TOOLS
    out = tp._step_aside(
        order, layers, sticky, allow=ALLOW, total=_sizes, stays={},
        key=lambda e: (e.used, e.first), spare={"email": 31, "email-setup": 28},
        seamless=True)
    assert out == [], out


def _case_skills_of(seamless: Any) -> None:
    skill = SimpleNamespace(slug="skill-a", tools=())
    fit, _skipped, brought, refused = tp._skills_of(
        _turn(skills=(skill,)), order=list(HELD), allow=ALLOW, total=_sizes,
        skill_packs={"skill-a": (OVER,)}, seamless=True)
    assert brought == () and [r[1] for r in refused] == ["pack_cap"], (fit, refused)


def _case_plan_loader(seamless: Any) -> None:
    current = _sizes(HELD) + 5
    assert current + _size("projects-reports") <= tp.SEAMLESS_REQUEST_TOOLS
    plan = tp.plan_loader(ALLOW, HELD, current=current, seamless=True)
    assert "projects-assistant" not in plan.via_loader, plan


def _case_room_for(seamless: Any) -> None:
    live = [_Item(f"t{i}") for i in range(_sizes(HELD))]
    assert tp._room_for(_run(HELD), live, _size(OVER), (), slug=OVER) is None


def _case_find_fit(seamless: Any) -> None:
    finder = _finder(_run(HELD))
    live = [_Item(f"t{i}") for i in range(50)]
    picked, why = finder._fit(["probe"], _gathered(3_000), live)
    assert picked == [] and str(tp.PACK_TOKEN_BUDGET) in why, why


_SITES = {
    "choose": _case_choose,
    "step_aside": _case_step_aside,
    "skills_of": _case_skills_of,
    "plan_loader": _case_plan_loader,
    "room_for": _case_room_for,
    "find_fit": _case_find_fit,
}


@pytest.mark.parametrize("site", sorted(_SITES))
def test_budget_binds_each_room_site(site: str, seamless) -> None:
    """At 128 tools or fewer and over 32,000 tokens, no site finds room. The
    six sites are ``choose`` (``_over``), ``_step_aside``, ``_skills_of``,
    ``plan_loader`` (``_fits``), ``_room_for`` and ``FindTools._fit``.
    Mutation: give any one site its count of today with the flag on -> its
    case goes red."""
    assert tp.pack_tokens([*HELD, OVER]) > tp.PACK_TOKEN_BUDGET
    assert _sizes([*HELD, OVER]) + 5 <= tp.SEAMLESS_REQUEST_TOOLS
    seamless(True)
    _SITES[site](seamless)


def test_count_guard_128_still_binds(seamless) -> None:
    """Under the budget, the request still holds at most 128 tools. Mutation:
    drop the count test of ``room_ok`` -> red."""
    small = ("studio-share", "studio-views")
    assert tp.room_ok(small, seamless=True, tools=tp.SEAMLESS_REQUEST_TOOLS)
    assert not tp.room_ok(small, seamless=True, tools=tp.SEAMLESS_REQUEST_TOOLS + 1)
    seamless(True)
    live = [_Item(f"t{i}") for i in range(tp.SEAMLESS_REQUEST_TOOLS - 2)]
    assert tp._room_for(_run(small), live, 2, (), slug="calendar-connections") == ()
    assert tp._room_for(_run(small), live, 3, (), slug="calendar-connections") is None
    finder = _finder(_run(small))
    picked, why = finder._fit(["probe"], _gathered(10), [*live, _Item("x"), _Item("y")])
    assert picked == [] and str(tp.SEAMLESS_REQUEST_TOOLS) in why, why


def test_base_and_mcp_not_counted(seamless) -> None:
    """The base tools and the MCP tools never count in the budget. A live list
    of 100 tools that cost 200,000 tokens leaves the budget of the packs as it
    was, and ``find_tools`` never prices the live list with the flag on.
    Mutation: price the live list in ``_fit_budget``, or count the base in
    ``room_ok`` -> red."""
    seamless(True)
    base = [_Item(f"b{i}", 2_000) for i in range(99)]
    mcp = _Item("mcp_tool", 2_000)
    mcp.additional_properties = {"_mcp_is_tool": True}
    live = [*base, mcp]
    assert tp._room_for(_run(("email",)), live, _size("projects"), (), slug="projects") == ()
    priced: list[list[str]] = []

    def measure(items: Any) -> int:
        priced.append([item.name for item in items])
        return _measure(items)

    picked, why = _finder(_run(("email",)), measure)._fit(["probe"], _gathered(3_000), live)
    assert picked == ["probe"] and why == "", why
    assert priced == [["probe"]], priced


def test_found_tools_share_the_budget(seamless) -> None:
    """The found tools of a run count in the budget of a load and of a later
    search. Mutation: leave ``PackRun.found_tokens`` out of ``_token_room`` or
    of ``_fit_budget`` -> red. Mutation: ``_find`` records no batch -> red."""
    seamless(True)
    live = [_Item(f"t{i}") for i in range(40)]
    run = _run(("email",))
    assert tp._room_for(run, live, _size("projects"), (), slug="projects") == ()
    run.found_cost.append(tp.PACK_TOKEN_BUDGET - tp.PACK_TOKENS["email"] - 100)
    assert tp._room_for(run, live, _size("projects"), (), slug="projects") is None
    assert _finder(run)._fit(["probe"], _gathered(50), live)[0] == ["probe"]
    assert _finder(run)._fit(["probe"], _gathered(150), live)[0] == []
    assert tp.room_ok(("email",), 1_000, 2_000, seamless=True, tools=10)
    assert not tp.room_ok(("email",), tp.PACK_TOKEN_BUDGET, 0, seamless=True, tools=10)


@pytest.mark.parametrize("on", [True, False])
async def test_a_search_records_its_tokens(on: bool, seamless, monkeypatch) -> None:
    """A search that adds tools records their tokens and the tokens of the
    first rules block on the run, with the flag on only. Mutation: drop the
    record in ``FindTools._find`` -> red."""
    seamless(on)
    run = _run()
    probe = _Item("probe", 700)
    probe.description = "a probe tool"

    async def build(*_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(tools=(probe,), held=False)

    finder = _finder(run)
    finder._build = build
    # The rank is not under test here: a one-tool index scores no word.
    monkeypatch.setattr(finder, "rank", lambda *_a: ["probe"])
    monkeypatch.setattr(tp, "_run_context", lambda: {
        tp.PACK_RUN_KEY: "key-stl2", tp.PACKS_KEY: run})
    live: list[Any] = [_Item("base_tool")]
    context = SimpleNamespace(function=finder.tool, arguments={"query": "change colour theme"},
                              tools=live, add_tools=live.extend)
    answer = await finder._find(context)
    assert answer.startswith("Found 1 tools."), answer
    rules = tp._text_tokens(tp._rules_block(tp.PACKS["settings"], False, (), frozenset(), {}))
    assert run.found_tokens == ((700 + rules) if on else 0), run.found_cost


def test_flag_off_uses_the_old_counts_and_find_budget(seamless) -> None:
    """With the flag off, the sites count tools as today: a set over 32,000
    tokens fits a load at 110 tools, and ``find_tools`` keeps
    ``FIND_SCHEMA_TOKENS`` (30,000) with the base counted. Mutation: call
    ``room_ok`` with the flag of the org at a site, or drop the base term of
    the old ``_fit`` -> red."""
    seamless(False)
    assert tp.FIND_SCHEMA_TOKENS == 30_000
    assert tp.room_ok(("a", "b", "c"), 10**6, seamless=False, tools=tp.MAX_REQUEST_TOOLS)
    assert not tp.room_ok(("a", "b", "c", "d"), seamless=False, tools=1)
    held = HELD[:3]
    live = [_Item(f"t{i}") for i in range(_sizes(held))]
    run = _run(held, found_cost=[10**6])
    assert tp._room_for(run, live, 0, ()) is None  # three packs: the cap of today
    two = _run(held[:2], found_cost=[10**6])
    assert tp._room_for(two, live, _size(OVER), (), slug=OVER) == ()
    base = [_Item(f"b{i}", 1_000) for i in range(28)]
    picked, why = _finder(_run())._fit(["probe"], _gathered(3_000), base)
    assert picked == [] and str(tp.FIND_SCHEMA_TOKENS) in why, why
    picked, why = _finder(_run(HELD))._fit(["probe"], _gathered(3_000), base[:2])
    assert picked == ["probe"] and why == "", why
