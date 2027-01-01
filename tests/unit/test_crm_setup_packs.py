"""RSA-2a (task 4564): the four dark packs of the CRM set-up.

Spec: ``project-docs/specs/one_assistant_context.md`` §10.7, block RSA-2a. The CRM
assistant held 56 tools that no pack held, so the chat reached them only by a
hand-off. The packs ``crm-setup``, ``crm-mapping``, ``crm-sync`` and ``crm-more`` hold
them. One switch, ``SPECIALISTS_RETIRED_ORGS``, turns the packs on and retires the
assistant. An org without ``crm-records`` gets none of them, so spec 10.8 asks for that
pack before a flip.

Each case names, in its docstring, the mutation that turns it red (R7).
Hermetic: no gateway, no database, no model.
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import egress as eg
from acb_skills import tool_packs as tp

from tests.unit.test_crm_forms_pack import BASE, _choose, _main_chat
from tests.unit.test_tool_packs_choice import (
    CRM,
    MEMBER,
    ORG,
    SESSION,
    _names,
    orchestrator,  # noqa: F401  (a fixture)
    store,  # noqa: F401  (a fixture)
)

REPO = Path(__file__).resolve().parents[2]
PACKS = tp.CRM_SETUP_PACKS
TOOLS = {name for slug in PACKS for name in tp.PACKS[slug].tools}
LIVE = ("email,email-setup,crm-records,projects,projects-plan,projects-structure,"
        "projects-bulk,projects-reminders,studio,studio-repair,studio-code")


def _scope(agent: str, key: str) -> set[str]:
    return set(json.loads((REPO / "apps/agents" / agent / "config.json")
                          .read_text(encoding="utf-8"))[key])


@pytest.fixture
def box(monkeypatch: pytest.MonkeyPatch) -> Any:
    settings = get_settings()
    for name, value in (("tool_packs", LIVE), ("tool_packs_orgs", "*"),
                        ("specialists_retired_orgs", "")):
        monkeypatch.setattr(settings, name, value, raising=False)
    return settings


@pytest.fixture
def on(box, monkeypatch: pytest.MonkeyPatch) -> frozenset[str]:
    """The packs of an org whose chat has no CRM assistant."""
    monkeypatch.setattr(box, "specialists_retired_orgs", ORG)
    return tp.packs_on(ORG)


# ── 1. No tool of the CRM assistant is lost ─────────────────────────────────


def test_each_tool_of_the_crm_assistant_has_a_pack_or_is_in_the_base() -> None:
    """Mutation: add a tool to ``own_tool_scope`` of the CRM assistant with no pack, or
    drop one from a pack -> red."""
    crm = {name for slug in tp.PACKS if tp.pack(slug) and tp.SKILL_FAMILIES[slug]["owner"] == CRM
           for name in tp.PACKS[slug].tools}
    left = _scope("agent-crm", "own_tool_scope") - crm - _scope("agent-orchestrator", "tool_scope")
    assert left == set()
    assert len(TOOLS) == sum(len(tp.PACKS[slug].tools) for slug in PACKS) == 56


def test_the_rules_name_each_tool_of_their_pack_and_no_other() -> None:
    """Mutation: name a tool of another pack in the rules -> red."""
    import re

    for slug in PACKS:
        named = set(re.findall(r"\bcrm_[a-z_]+", tp.PACKS[slug].rules))
        assert named == set(tp.PACKS[slug].tools), slug
        assert tp.PACKS[slug].rules.count(tp._CRM_NO_AGENT_LINE) == 1, slug
        assert len(tp.PACKS[slug].rules) < 2500, slug


@pytest.mark.parametrize("slug", PACKS)
def test_each_pack_fits_beside_the_crm_records(slug: str) -> None:
    """Mutation: put the 56 tools in one pack -> over both caps -> red."""
    assert len(tp.PACKS[slug].tools) <= tp.MAX_PACK_TOOLS
    assert (BASE + len(tp.PACKS["crm-records"].tools) + len(tp.PACKS[slug].tools)
            <= tp.MAX_REQUEST_TOOLS)


# ── 2. One switch turns the packs on ────────────────────────────────────────


def test_the_packs_are_dark_until_the_assistant_retires(box, monkeypatch) -> None:
    """Off the flag, no set of packs, no catalog and no reach changes. Mutation: turn a
    pack on by ``FOLLOWS`` alone, or count it in ``owner_packs`` -> red."""
    off = tp.packs_on(ORG)
    assert not off & set(PACKS) and set(PACKS) <= tp.hidden_packs(ORG)
    assert not set(tp.owner_packs(CRM)) & set(PACKS)
    plan = tp.plan_loader(off, (), current=BASE + 1, removable={CRM: 1})
    assert CRM in plan.via_loader, "the loader still reaches the CRM owner"
    monkeypatch.setattr(box, "tool_packs", "*")
    assert not tp.packs_on(ORG) & set(PACKS), "also under the wildcard"
    monkeypatch.setattr(box, "specialists_retired_orgs", "another-org")
    assert not tp.packs_on(ORG) & set(PACKS)


def test_the_flag_turns_each_pack_on_with_the_crm_records(box, on, monkeypatch) -> None:
    """Mutation: ask a flag of its own -> red. A box with no CRM records pack gets none."""
    assert set(PACKS) <= on and not set(PACKS) & tp.hidden_packs(ORG)
    plan = tp.plan_loader(on, (), current=BASE + 1, removable={CRM: 1})
    assert set(PACKS) <= set(plan.offered)
    monkeypatch.setattr(box, "tool_packs", "projects")
    assert not tp.packs_on(ORG) & set(PACKS)


# ── 3. The words of a turn ──────────────────────────────────────────────────


@pytest.mark.parametrize(("words", "slug"), [
    ("Rename the stage Qualified to Discovery and hide the stage Lost.", "crm-setup"),
    ("add a new lost reason", "crm-setup"), ("add a lead status", "crm-setup"),
    ("Set up our CRM", "crm-setup"), ("what are our business rules?", "crm-setup"),
    ("show me the field map of deals", "crm-mapping"),
    ("approve version 3 of the mapping plan", "crm-mapping"),
    ("which setup questions are open?", "crm-mapping"),
    ("is the Zoho sync healthy?", "crm-sync"), ("sync zoho now", "crm-sync"),
    ("delete the lead Acme", "crm-more"), ("Delete the Acme deal", "crm-more"),
    ("edit the deal stages", "crm-setup"),
    ("add a stage called Demo to the deal pipeline", "crm-setup"),
    ("show my crm views", "crm-more"),
])
def test_a_plain_request_loads_its_pack(words: str, slug: str, on) -> None:
    """Mutation: drop the words or the pattern of the pack -> red."""
    assert slug in _choose(words, on).slugs, words


@pytest.mark.parametrize("words", [
    "how is the pipeline looking?", "remind me to call Rajendra", "what stage is the Acme deal in?",
    "delete the task", "move the deal to Won", "add a custom field to the project",
    "show my saved views of the project", "sync my calendar",
    "who leads the design team?", "what is the best question to ask?",
])
def test_an_ordinary_turn_loads_none(words: str, on) -> None:
    assert not set(_choose(words, on).slugs) & set(PACKS), words


#: The daily work of ``crm-records``. A set-up pack that loads here pushes a pack out.
_DAILY = (
    "change the stage to Won", "Change the stage of the Acme deal to Won",
    "edit the lead status of Acme to Contacted", "add a task to the deal",
    "add a note to the deal", "add a call to the Acme deal", "put a product on the deal",
    "take a look at the notes on the deal", "remove the deal from my list",
    "delete the note on the deal", "delete the deal note", "add a stage to the project",
    "delete the stage Demo from the project board",
    "add a task to contact Ravi about the deal", "add a task to call the contact about the deal",
    "make a call with the contact and move the deal to Won", "remove the stage filter",
    "add a note that the contact likes the deal", "delete the lead magnet",
    "add a meeting with the contact for the Acme deal",
    "add the contact's phone number to the deal",
    "make sure we contact them before the deal closes",
    "add a task to call the main contact of the deal", "who is the main contact of the deal?",
    "call the main contact for the Acme deal",
    "show me the CRM records of Acme", "add a task for the cutover",
    "what is the cutover date of the project?", "what is your best guess for the close date?",
)


@pytest.mark.parametrize("sticky", [("crm-records", "projects"), ("projects", "crm-records"),
                                    ("crm-records", "email"), ()])
@pytest.mark.parametrize("words", _DAILY)
def test_the_daily_deal_work_keeps_its_packs(words: str, sticky: tuple[str, ...], on, box) -> None:
    """Review round 1 (P1). The choice with the four packs equals the choice with none of
    them, at the base of production. Mutation: match "change the stage" or "add ... to the
    deal" -> a set-up pack loads and a sticky pack goes -> red."""
    held = tuple(tp.Sticky(slug, (1, i), 1) for i, slug in enumerate(sticky))

    def pick(allowed: Any) -> Any:
        turn = tp.PackTurn(ORG, SESSION, tp._member_part(MEMBER), 2, held, words, True, "")
        return tp.choose(turn, allowed=allowed, base_tools=BASE,
                         specialists={}, retired=tp.RETIRED_OWNERS)

    assert pick(on).slugs == pick(on - set(PACKS)).slugs


def test_the_set_up_chat_reads_first_so_its_pack_stays() -> None:
    """The first step is a tool call, so the pack is sticky when the member answers the
    first question. Mutation: ask the question first -> red."""
    rules = tp.PACKS["crm-setup"].rules
    assert "1. Call crm_settings first. Then ask" in rules


def test_the_rules_of_the_records_name_only_a_pack_that_the_run_can_load() -> None:
    """Review round 2. In a run that retires CRM, the rules name a set-up pack only while the
    loader offers it. Off the flag, the text is the text of before. Mutation: name the packs
    with no look at the offer -> red."""
    found = tp.PACKS["crm-records"]

    def block(retired: tuple[str, ...], offered: tuple[str, ...], held: tuple[str, ...]) -> str:
        return tp._rules_block(found, False, held_slugs=held, via_loader=(), ctx=None,
                               retired=retired, offered=offered)

    records = ("crm-records",)
    off = block((), PACKS, records)
    assert "No delete." in off and not any(slug in off for slug in PACKS)
    none = block((CRM,), (), records)
    assert "No delete." not in none and "delete no record" in none
    assert not any(slug in none for slug in PACKS)
    one = block((CRM,), PACKS, (*records, "crm-more"))
    assert "crm-setup (" in one and "crm-more (" not in one


@pytest.mark.parametrize("words", ["add a stage", "change the business rules"])
def test_a_studio_turn_never_loads_one_by_words(words: str, on) -> None:
    """In the Studio, a stage is a stage of an app. Mutation: drop ``quiet_on`` -> red."""
    assert not set(_choose(words, on, surface="studio").slugs) & set(PACKS)
    assert "crm-setup" in _choose(words, on).slugs, "non-vacuity"


# ── 4. The writes ───────────────────────────────────────────────────────────


def _built() -> dict[str, Any]:
    from tests.unit._native_maf_harness import load_agent_module

    module = load_agent_module("apps/agents/agent-crm")
    return {fn.__name__: fn for fn in module._TOOLS if fn.__name__ in TOOLS}


def _writes(built: dict[str, Any]) -> set[str]:
    return {name for name, fn in built.items() if not fn.__tool_risk__.get("read_only")}


def test_each_write_asks_on_a_card() -> None:
    """The four packs hold 33 writes, and each one asks before it writes. The suites of each
    tool prove the order. Mutation: add a write with no card to a pack -> red."""
    built = _built()
    assert set(built) == TOOLS
    for name in _writes(built):
        source = inspect.getsource(inspect.unwrap(built[name]))
        assert "request_confirmation" in source or "_confirm" in source, name


def test_a_chat_that_read_mail_keeps_only_the_listed_writes(monkeypatch) -> None:
    """D169. The packs change no list. Mutation: add ``crm_delete_record`` to
    ``HELD_CARD_WRITE_TOOLS`` -> red."""
    monkeypatch.setattr(eg, "held_card_writes_on", lambda *_a, **_k: True)
    built = _built()
    kept = {name for name in _writes(built) if not eg.is_held_off_write(built[name], owner=CRM)}
    assert kept == {
        "crm_edit_status", "crm_edit_lost_reason", "crm_edit_field", "crm_edit_field_section",
        "crm_edit_field_rule", "crm_decide_suggestion", "crm_draft_mapping_plan",
        "crm_restore_mapping_plan", "crm_answer_setup_question", "crm_dismiss_question"}


# ── 5. The main chat ────────────────────────────────────────────────────────


async def test_the_main_chat_holds_the_set_up_tools(
    on, orchestrator, store, monkeypatch,  # noqa: F811
) -> None:
    """The demo of the slice. ``crm_apply_setup`` is out while the set-up chat is off for
    the org (CRM_SETUP_CHAT_ORGS). Mutation: drop the pack -> red."""
    words = "Rename the stage Qualified to Discovery and hide the stage Lost."
    before = set(_names(orchestrator))
    assert not before & TOOLS, "non-vacuity"
    applied = await _main_chat(orchestrator, monkeypatch, on, words)
    assert applied is not None and "crm-setup" in applied.record.slugs
    names = set(_names(orchestrator))
    assert set(tp.PACKS["crm-setup"].tools) - names == {"crm_apply_setup"}
    assert "crm_assistant" not in names
    assert "CRM SET-UP TOOLS." in orchestrator[0].default_options["instructions"]
    assert len(_names(orchestrator)) <= tp.MAX_REQUEST_TOOLS


async def test_a_run_that_keeps_the_assistant_holds_no_set_up_pack(
    on, orchestrator, store, monkeypatch,  # noqa: F811
) -> None:
    """A covered org keeps each specialist (B2a), so the set-up packs stay out. Mutation: leave the packs in ``allow`` -> red."""
    from orchestrator import _tool_injection as ti

    monkeypatch.setattr(ti, "_run_covered", lambda *_a, **_k: True)
    applied = await _main_chat(orchestrator, monkeypatch, on, "hide the stage Lost")
    assert not set(_names(orchestrator)) & TOOLS
    assert applied is not None and applied.record.retired == frozenset()
    assert not set(applied.record.slugs) & set(PACKS)


def test_the_flip_condition_names_each_pack_that_a_retired_owner_needs(monkeypatch) -> None:
    """Spec 10.8 lists the packs that ``TOOL_PACKS`` must name before a flip. With that list
    and the flag, the only packs of the Email, Projects and CRM owners that stay off are the
    dark ones with a flag of their own. Mutation: take ``email-setup`` out of the list -> red."""
    from pathlib import Path

    from acb_common import get_settings

    text = (Path(__file__).parents[2] / "project-docs/specs/one_assistant_context.md").read_text(
        encoding="utf-8")
    line = next(row for row in text.splitlines() if row.startswith("- **The flip.** The flip is OWNER"))
    listed = line.split("RSA-2a landed. `TOOL_PACKS` names ", 1)[1].split(", or is `*`", 1)[0]
    slugs = [part.strip("` ") for part in listed.replace(" and ", ", ").split(",")]
    monkeypatch.setattr(get_settings(), "tool_packs", ",".join(slugs), raising=False)
    monkeypatch.setattr(get_settings(), "tool_packs_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", ORG, raising=False)
    on = tp.packs_on(ORG)
    owners = {"email-assistant", "projects-assistant", CRM}
    off = {slug for slug, pack in tp.PACKS.items() if pack.owner in owners and slug not in on}
    assert off == {tp.AGENTS_PACK, tp.MODULES_PACK, tp.FUNNEL_PACK, tp.FORM_DRAFTS_PACK, tp.PRICES_PACK,
                   tp.QUOTES_PACK}
