"""The map reaches the chat when a question needs it (STU-MAPS MAPS-1b-i, task 6256).

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-1b D5, done-when 7 and 8.
The owner asked on 2026-12-13 that the AI reaches for the map when a question needs
it, and picks the map that fits the question.

What this holds, with no model (deterministic, blocking):

1. The words of a place question load the pack ``maps``
   (``tool_packs.matched_layer``). The words of a question with no place do not,
   and neither do the near misses of the CRM: "map the columns", "company map",
   "roadmap", "the state of the deal" and "route this ticket".
2. The rules of the pack hold at most 80 words, and they pin the four cases: a
   place question gets the map, a question with no place gets none, figures by
   region get the outline map, and points get the street map. Each tool that the
   rules name is a tool of the pack.

Mutations this file catches (R7): a bare "map" or "state" in the words (the near
misses turn red), a word list with no "by state" (the region case turns red), a
rule over 80 words, and a rule that drops a case.
"""

from __future__ import annotations

import re

import pytest
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp

#: Questions about places. Each one must load the pack.
PLACE = (
    "show our customers on a map",
    "sales by state",
    "where are our customer sites?",
    "plot the leads in Karnataka on the map",
    "which cities do our deals come from",
    "revenue by country for this year",
    "a map of our dealers in Maharashtra",
    "map our customers",
    "plot our dealers in the south",
    "leads state-wise please",
    "sales by district in Kerala",
    "show the leads district wise",
    "what is at 12.9716, 77.5946?",
    "where are our warehouses?",
    "show the branch locations of Kaveri Foods",
    # MAPS-2 slice B (task 6297): the road words of a route.
    "how far is it by road to our Pune office",
    "what is the road distance to the plant?",
    "what is the drive time from the depot to the site",
    # Task 6440: a map of India, of its states or of its districts. Each one returned None
    # before, and the model drew the border of India by hand in a file.
    "today's field staff by circle on an India map",
    "show field ops on India map",
    "map of India with our circles",
    "India map of staff by state",
    "draw india map",
    "an Indian map of our ten circles",
    "show a state map of the staff",
    "the district map of Kerala",
    "a karnataka map of our depots",
    "map of tamil nadu with the field teams",
    "map of the states with staff counts",
    "show the bharat map of our circles",
    "a map of bharat with staff counts",
)

#: Questions with no place. None may load the pack.
NO_PLACE = (
    "summarise my unread email",
    "what is the state of the Acme deal?",
    "map the CSV columns to the CRM fields",
    "open the company map",
    "route this ticket to Arun",
    "what is on our roadmap for January",
    "create a task to call Kaveri Foods tomorrow",
    "how many leads did we get this week",
    "draft a reply to Priya about the invoice",
    "show me the funnel by stage",
    "the totals were 12.50, 30.00 and 45.00",
    "where is the file located",
    "tasks by state",
    "plot the sales trend for this quarter",
    "draw a heat map of the funnel",
    "where are our invoices for March?",
    "show the field map of the import",
    "pin them to the top of the chat",
    # A bare route word loads no map: "route this ticket" and the route of a bus are no road question.
    "show the route from Pune to Mumbai",
    "which route does the bus take",
    "the rate by weight and road class in the price list",
    "how far is our Chennai warehouse from the Bengaluru plant",
    # Task 6440: a state or India with no map word loads no map.
    "staff by state in India",
    "the state of our India business",
    "map up the fields",
    "our Indiana office",
)


@pytest.mark.parametrize("words", PLACE)
def test_a_place_question_loads_the_pack(words: str) -> None:
    assert tp.matched_layer(tp.MAPS_PACK, words) is not None, words


@pytest.mark.parametrize("words", NO_PLACE)
def test_a_question_with_no_place_does_not_load_it(words: str) -> None:
    assert tp.matched_layer(tp.MAPS_PACK, words) is None, words


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9_']+", text)


def test_the_rules_hold_at_most_80_words() -> None:
    rules = tp.PACKS[tp.MAPS_PACK].rules
    assert tp.MAPS_RULES_MAX_WORDS == 80
    assert 0 < len(_words(rules)) <= tp.MAPS_RULES_MAX_WORDS, len(_words(rules))


def test_the_rules_pin_the_four_cases() -> None:
    lines = [line.strip("- ").strip() for line in tp.PACKS[tp.MAPS_PACK].rules.splitlines()]
    plain = [line.lower() for line in lines]

    def has(*parts: str) -> bool:
        return any(all(p in line for p in parts) for line in plain)

    assert has("question about places", "gets a map"), "a place question gets the map"
    assert has("no place", "no map"), "a question with no place gets no map"
    assert has("figures by region", "outline", "regions"), "figures by region: the outline map"
    assert has("points", "street"), "points: the street map"
    assert has("never make up a coordinate")


def test_the_rules_name_only_the_tool_of_the_pack() -> None:
    rules = tp.PACKS[tp.MAPS_PACK].rules
    named = {w for w in _words(rules) if "_" in w}
    assert named == {"show_map", "map_route"} <= set(sf.SKILL_FAMILIES[tp.MAPS_PACK]["tools"])


def test_the_when_line_names_a_map() -> None:
    when = tp.PACKS[tp.MAPS_PACK].when
    assert "map" in when and "region" in when


#: The words of a route. The ``when`` line goes into every catalog call of an org on ``MAPS_ORGS``, also
#: where ``MAPS_ROUTE_ORGS`` is off, so it offers no route (MAPS-1b-i fix round 2).
ROUTE_WORDS = ("route", "directions", "distance", "how far")


def test_the_when_line_of_the_pack_offers_no_route() -> None:
    """Mutation: "a route" in the ``when`` line → red."""
    text = tp.PACKS[tp.MAPS_PACK].when.lower()
    assert not [w for w in ROUTE_WORDS if w in text], text


def test_the_rules_name_the_route_tool_as_one_the_model_may_not_hold() -> None:
    """MAPS-2 slice B (task 6297, D9). The rules say "if you hold it", because the tool is dropped for an
    org off ``MAPS_ROUTE_ORGS``. Mutation: drop the line, or its "if you hold it" → red."""
    rules = tp.PACKS[tp.MAPS_PACK].rules
    line = next(x for x in rules.splitlines() if "map_route" in x)
    assert "if you hold it" in line and "road distance" in line.lower() and "data" in line


def test_the_studio_words_load_no_chat_map() -> None:
    """In the Studio a map word asks for a map of a screen (1b-iii)."""
    turn = tp.PackTurn("org-1", "chat-1", "m", 1, (), "add a map of customers", True, surface="studio")
    assert tp._asked_now(turn, tp.MAPS_PACK) is None


# ── The always-on map rule (task 6440) ──────────────────────────────────────

#: The rule that reaches each call of an org on MAPS_ORGS: the ``when`` line of the pack.
RULE = "Never draw a border in a file."


def test_the_when_line_is_the_always_on_rule() -> None:
    """Mutation: drop India or the border rule from the ``when`` line -> red."""
    when = tp.PACKS[tp.MAPS_PACK].when
    assert "India, its states and districts" in when and RULE in when


def test_the_load_tool_carries_the_rule_where_the_pack_is_offered(monkeypatch) -> None:
    """The catalog of load_skill_tools holds the rule for an org on MAPS_ORGS, and holds
    no word of it for an org off the flag. Mutation: drop the line from the catalog -> red."""
    from acb_common import get_settings

    org = "0f0f0f0f-0000-4000-8000-0000000000b3"
    s = get_settings()
    for name, value in (("tool_packs", "*"), ("tool_packs_orgs", "*"), ("maps_orgs", org)):
        monkeypatch.setattr(s, name, value, raising=False)
    on = str(getattr(tp.load_tool(tp.loadable(tp.packs_on(org))), "description", ""))
    assert RULE in on
    monkeypatch.setattr(s, "maps_orgs", "", raising=False)
    off = str(getattr(tp.load_tool(tp.loadable(tp.packs_on(org))), "description", ""))
    assert RULE not in off and "India" not in off


def test_the_state_names_come_from_the_regions() -> None:
    """The names next to "map" are the states of ``map_regions``, and no short code."""
    from acb_skills.map_regions import STATES

    assert "karnataka" in tp._MAP_STATE_NAMES and "tamil nadu" in tp._MAP_STATE_NAMES
    assert len(tp._MAP_STATE_NAMES) >= len(STATES)
    assert not {"up", "j and k", "dnhdd"} & set(tp._MAP_STATE_NAMES)
