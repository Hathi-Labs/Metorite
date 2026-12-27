"""The ranking of the guess, with no database (WS-64 PF-2, task 6577).

Spec: ``project-docs/specs/one_projects_app.md`` §9f.5, items 1 and 4.
Code: ``gateway/routes/projects/guess.py``. The SQL and the visibility are in
``test_projects_guess_r8.py``.

Mutations (R7): set ``STRONG_LEAD`` to 0 and the two "lead" tests go red. Drop
the ``whole`` test of a short word in ``name_scores`` and the short word tests
go red. Put ``_WORD.findall`` back in ``similar.telling_words`` or in
``name_scores`` and the vowel sign tests go red. Drop either early return of
``flags.plain_flow_allowed``, or its ``*``, and the flag test goes red.
"""

# ruff: noqa: RUF001 - the texts in other scripts are on purpose
from __future__ import annotations

import time
from collections.abc import Callable
from types import SimpleNamespace

import pytest

pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import flags, guess
from gateway.routes.projects.similar import SharedTask, telling_words


def _homes(*names: str) -> list[SimpleNamespace]:
    return [SimpleNamespace(id=f"p{i}", name=name, finished=False) for i, name in enumerate(names)]


def _rank(text: str, homes: list, tasks: tuple = ()) -> dict:
    return guess.answer_of(guess.standings(
        homes, guess.name_scores(text, homes), guess.like_scores(telling_words(text), tasks)))


def _ms(act: Callable[[], object]) -> float:
    started = time.perf_counter()
    act()
    return (time.perf_counter() - started) * 1000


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


# ── Text that is not Latin ───────────────────────────────────────────────────


@pytest.mark.parametrize(("name", "text"), [
    ("काम", "कल का मौसम"),                    # "the weather of tomorrow"
    ("बिक्री", "ग्राहक को बिल भेजो"),          # "send the bill to the customer"
    ("คน", "คืน นี้"),                         # Thai, a vowel sign above
    ("சென்னை", "சென் னை"),
])
def test_a_vowel_sign_never_breaks_a_word(name: str, text: str) -> None:
    assert guess.name_scores(text, _homes(name)) == {}


@pytest.mark.parametrize(("name", "text", "words"), [
    ("काम", "नमस्ते क्या काम है", ["काम"]),
    ("पानी टंकी मरम्मत", "कल पानी टंकी मरम्मत करो", ["पानी", "टंकी", "मरम्मत"]),
    ("Ремонт насоса", "РЕМОНТ НАСОСА срочно", ["РЕМОНТ", "НАСОСА"]),
    ("Café re\u0301novation", "cafe\u0301 x Café re\u0301novation", ["Café", "re\u0301novation"]),
    ("نمی\u200cدانم کار", "نمی\u200cدانم کار", ["نمی\u200cدانم", "کار"]),
])
def test_a_name_in_another_script_is_strong(name: str, text: str, words: list[str]) -> None:
    out = _rank(text, _homes(name, "Plant upkeep"))
    assert out["strength"] == "strong" and out["why"] == {"kind": "name", "words": words}


def test_the_words_of_the_like_tasks_hold_their_vowel_signs() -> None:
    assert telling_words("ग्राहक को बिल भेजो") == ["ग्राहक", "बिल", "भेजो"]
    # The Latin words are the words of before.
    text = "Re: the taskXid 50%off, O'Brien's e-mail_list and naïve 2024 plan plan"
    assert telling_words(text) == [
        "taskXid", "off", "Brien", "mail", "list", "naïve", "2024", "plan"]


@pytest.mark.parametrize(("name", "text"), [
    ("京都", "東京都の件"),       # Tokyo holds the letters of Kyoto
    ("パン", "パンダの写真"),
])
def test_a_name_inside_a_longer_run_of_letters_finds_nothing(name: str, text: str) -> None:
    """A script with no spaces: a plain test of the letters is wrong here, so
    the guess misses "ポンプ修理をお願いします" too (§9f.5 item 1)."""
    assert guess.name_scores(text, _homes(name)) == {}
    assert guess.name_scores("ポンプ修理をお願いします", _homes("ポンプ修理")) == {}
    assert _rank("ポンプ修理 明日", _homes("ポンプ修理"))["strength"] == "strong"


# ── Very short words ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(("name", "text"), [
    ("C D", "vitamin C or D"), ("C D", "vitamin C, D and E"), ("C D", "D or C"),
    ("Phase 2", "phase out 2 lamps"), ("Plan B", "B wrote the plan"),
    ("C", "vitamin C tablets"), ("क", "क ख"),
])
def test_scattered_short_words_are_never_strong(name: str, text: str) -> None:
    assert _rank(text, _homes(name, "Plant upkeep"))["strength"] != "strong"


@pytest.mark.parametrize(("name", "text"), [
    ("Phase 2", "wire phase 2 tomorrow"), ("Phase 2", "the phase-2 wiring"),
    ("Plan B", "draw the plan B sheet"),
    ("Bank of India", "call the bank of India"),
])
def test_a_whole_name_as_a_phrase_stays_strong(name: str, text: str) -> None:
    assert _rank(text, _homes(name, "Plant upkeep"))["strength"] == "strong"


@pytest.mark.parametrize(("name", "text"), [
    ("PM", "call Ravi at 5 PM"), ("IT", "reset the IT laptop"), ("C D", "buy C D sleeves"),
    ("R&D", "ask R&D for a sample"), ("KG", "order 20 KG of resin"),
])
def test_a_name_of_short_words_only_is_weak_by_itself(name: str, text: str) -> None:
    """One Enter files a strong guess (PF-3), and "5 PM" is a time. Mutation:
    set ``SHORT_NAME`` to 1 -> red."""
    out = _rank(text, _homes(name, "Plant upkeep"))
    assert out["strength"] == "weak" and out["project"]["name"] == name


@pytest.mark.parametrize("line", ["Lunch at 5 PM", "call at 5 PM"])
def test_a_clock_time_and_one_shared_word_stay_weak(line: str) -> None:
    """Mutation: set ``SHORT_NAME`` to 0.5 -> red, because 0.5 and 0.5 join to
    ``STRONG_SCORE``. Two shared words of three do make it strong."""
    homes = _homes("PM", "Sales")
    assert _rank(line, homes, (SharedTask("p0", (0,)),))["strength"] == "weak"
    both = _rank("vendor review agenda at 5 PM", homes, (SharedTask("p0", (0, 1)),))
    assert (both["strength"], both["project"]["id"]) == ("strong", "p0")


def test_a_finished_project_is_weak_and_never_lifts_the_second() -> None:
    """Mutation: drop ``finished`` from ``is_strong`` -> red."""
    homes = _homes("Website redesign", "Website copy")
    assert _rank("website redesign", homes)["strength"] == "strong"
    homes[0].finished = True
    out = _rank("website redesign", homes)
    assert out["strength"] == "weak" and out["project"]["id"] == "p0"


def test_the_name_signal_is_fast_for_a_long_text_and_many_projects() -> None:
    """The names are read in the event loop, so a slow match stops each other
    request. The first version compared each place of the text with each name,
    and it took 200 ms here. The limit is wide, for a busy machine."""
    homes = _homes(*(f"C D {i} पानी टंकी मरम्मत" for i in range(200)))
    text = ("C D C website पानी 5 " * 40)[:guess.TEXT_CHARS]
    guess.name_scores(text, homes)
    best = min(_ms(lambda: guess.name_scores(text, homes)) for _ in range(5))
    assert best < 100, f"{best:.0f} ms"


# ── The flag ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("listed", "org", "allowed"), [
    ("*", "a1", True), (" * ", "a1", True), ("b2, *", "a1", True),
    ("A1,b2", "a1", True), ("b2", "a1", False), ("", "a1", False),
    ("*", None, False), ("*", "", False), ("a1", None, False),
])
def test_the_flag_takes_a_list_or_a_star_and_never_no_organization(
    listed: str, org: str | None, allowed: bool, monkeypatch,
) -> None:
    monkeypatch.setattr(get_settings(), "plain_flow_orgs", listed, raising=False)
    assert flags.plain_flow_allowed(org) is allowed


# ── The host of the eval ─────────────────────────────────────────────────────

_PG = "postgresql://u:p@localhost/x"


@pytest.mark.parametrize("url", [
    "postgresql+psycopg://u:p@db.example.test/x",
    f"{_PG}?host=prod.example.test", f"{_PG}?HOST=prod.example.test",
    f"{_PG}?host=localhost&host=prod.example.test", f"{_PG}?hostaddr=203.0.113.9",
    f"{_PG}?service=prod", f"{_PG}?servicefile=x", f"{_PG}?dsn=postgresql%3A//prod.example.test/x",
    "postgresql://u:p@localhost,prod.example.test/x", "postgresql:///x", "postgresql:///x?host=localhost",
    "not a url",
])
def test_the_eval_refuses_a_database_that_is_not_on_this_machine(url: str, monkeypatch, capsys) -> None:
    from scripts import eval_project_guess as ev

    monkeypatch.setattr(ev, "run", lambda *a, **k: pytest.fail("the eval ran"))
    # The engine reads the environment first, so a safe setting proves nothing.
    monkeypatch.setattr(get_settings(), "database_url", _PG, raising=False)
    monkeypatch.setenv("DATABASE_URL", url)
    assert ev.main([]) == 2
    assert "example" not in capsys.readouterr().out


@pytest.mark.parametrize("url", [
    _PG, "postgresql+psycopg://u:p@127.0.0.1:5574/x?sslmode=disable", "postgresql://u:p@[::1]/x"])
def test_the_eval_takes_a_database_on_this_machine(url: str, monkeypatch) -> None:
    from scripts import eval_project_guess as ev

    monkeypatch.setenv("DATABASE_URL", url)
    assert ev._on_this_machine()
