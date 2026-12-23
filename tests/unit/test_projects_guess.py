"""The ranking of the guess, with no database (WS-64 PF-2, task 6577).

Spec: ``project-docs/specs/one_projects_app.md`` §9f.5, items 1 and 4.
Code: ``gateway/routes/projects/guess.py``. The SQL and the visibility are in
``test_projects_guess_r8.py``.

Mutations (R7): set ``STRONG_LEAD`` to 0 and the two "lead" tests go red. Drop
the ``len(w) >= MIN_WORD`` test in ``name_scores`` and the short name test goes
red.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from gateway.routes.projects import guess
from gateway.routes.projects.similar import SharedTask, telling_words


def _homes(*names: str) -> list[SimpleNamespace]:
    return [SimpleNamespace(id=f"p{i}", name=name) for i, name in enumerate(names)]


def _rank(text: str, homes: list, tasks: tuple = ()) -> dict:
    return guess.answer_of(guess.standings(
        homes, guess.name_scores(text, homes), guess.like_scores(telling_words(text), tasks)))


def test_a_whole_name_in_the_text_is_strong_and_says_why() -> None:
    homes = _homes("Website redesign", "Plant upkeep")
    out = _rank("check the REDESIGN of the website, please", homes)
    assert out == {
        "strength": "strong", "project": {"id": "p0", "name": "Website redesign"},
        "why": {"kind": "name", "words": ["website", "REDESIGN"]}, "others": [],
    }


def test_a_part_of_a_name_is_weak() -> None:
    out = _rank("fix the website footer", _homes("Website redesign", "Plant upkeep"))
    assert out["strength"] == "weak" and out["project"]["id"] == "p0"


def test_two_equal_names_have_no_lead_so_neither_is_strong() -> None:
    out = _rank("website redesign copy", _homes("Website redesign", "Website redesign", "Ops"))
    assert out["strength"] == "weak"
    assert [out["project"]["id"], out["others"][0]["id"]] == ["p0", "p1"]


def test_a_word_that_many_names_hold_weighs_less() -> None:
    homes = _homes("Launch Pune", "Launch Delhi", "Launch Goa")
    scores = guess.name_scores("launch the Goa stall", homes)
    assert scores["p2"].value == 1.0
    assert scores["p0"].value < 0.25


@pytest.mark.parametrize(("text", "hit"), [
    ("ask about it today", False), ("reset the IT laptop", True),
])
def test_a_short_name_counts_only_as_it_is_spelled(text: str, hit: bool) -> None:
    assert bool(guess.name_scores(text, _homes("IT"))) is hit


@pytest.mark.parametrize(("name", "text"), [
    ("Email", "email Ravi the plan"),      # a filler word only
    ("Email 2", "email 2 vendors"),        # a filler word and a number
    ("Phase 2", "buy 2 lamps"),            # a number is no part of a name
])
def test_a_filler_word_or_a_number_finds_no_project(name: str, text: str) -> None:
    assert guess.name_scores(text, _homes(name)) == {}


def test_like_tasks_in_one_project_are_strong_and_split_ones_are_weak() -> None:
    homes = _homes("Alpha", "Beta")
    text = "replace pump gasket"
    one = _rank(text, homes, (SharedTask("p0", (0, 1, 2)), SharedTask("p0", (1, 2))))
    assert one["strength"] == "strong"
    assert one["why"] == {"kind": "similar", "words": ["replace", "pump", "gasket"]}
    split = _rank(text, homes, (SharedTask("p0", (0, 1, 2)), SharedTask("p1", (0, 1, 2))))
    assert split["strength"] == "weak" and len(split["others"]) == 1


def test_one_shared_task_word_is_never_strong() -> None:
    out = _rank("invoice", _homes("Alpha"), (SharedTask("p0", (0,)),) * 5)
    assert out["strength"] == "weak"


def test_two_signals_that_agree_count_for_more_than_one() -> None:
    homes = _homes("Website redesign", "Beta")
    text = "website footer broken"
    tasks = (SharedTask("p0", (0, 1)),)
    assert _rank(text, homes)["strength"] == "weak"
    assert _rank(text, _homes("Alpha", "Beta"), tasks)["strength"] == "weak"
    assert _rank(text, homes, tasks)["strength"] == "strong"


def test_an_answer_holds_at_most_two_others_and_none_is_empty() -> None:
    homes = _homes(*(f"Launch {city}" for city in ("Pune", "Goa", "Delhi", "Agra")))
    many = _rank("launch pune goa delhi agra", homes)
    assert len(many["others"]) == guess.MAX_OTHERS
    assert _rank("buy milk", homes) == {
        "strength": "none", "project": None, "why": None, "others": []}
    assert _rank("", []) == _rank("...", homes)
