"""SEM-VM part 2 (task 4969): the questions for a copied source.

Spec: ``project-docs/specs/semantic_model.md`` §15.7 (SEM-V6, KG-V2). Pure.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from evals.search_company import copied as c
from evals.search_company import run

ROOT = Path(__file__).resolve().parents[2]
#: The two data files by path, so a change of the data alone picks this suite.
DATA = ROOT / "evals/search_company/fixtures/copied.json"
BASELINE = ROOT / "evals/search_company/fixtures/copied_baseline.json"


def test_the_set_is_whole_and_check_runs_it(capsys) -> None:
    assert (c.COPIED, c.BASELINE) == (DATA, BASELINE)
    assert c.check() == []
    assert run.check() == run.EXIT_PASS
    assert "copied set whole: 30 questions" in capsys.readouterr().out


def test_the_baseline_is_zero_and_belongs_to_the_set() -> None:
    recorded = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert recorded["set_sha256"] == c.digest(DATA)
    assert recorded["score"] == c.score(c.load(), {}).__dict__
    assert recorded["score"]["hits"] == 0 and recorded["score"]["names"] == 10


def test_the_score_cuts_at_five_and_counts_the_names() -> None:
    data = c.load()
    right = {q["id"]: [q["gold"][0]] for q in data["questions"]}
    full = c.score(data, right)
    assert (full.recall_at_5, full.names_resolved, full.passes_kg_v2) == (1.0, 10, True)
    sixth = {i: ["a", "b", "c", "d", "e", *keys] for i, keys in right.items()}
    assert c.score(data, sixth).hits == 0
    names = [q for q in data["questions"] if q["kind"] == "legal_name"]
    some = c.score(data, {q["id"]: q["gold"] for q in names})
    assert (some.hits, some.names_resolved, some.name_recall_at_5) == (10, 10, 0.5)
    assert not some.passes_kg_v2


def test_a_first_word_match_shows_at_rank_one() -> None:
    """Two customers share a first word. recall@5 holds both, so a match on one
    word passes it. The rank-1 measure shows the miss."""
    data = c.load()
    names = {r["key"]: r["fields"]["name"] for r in data["records"]
             if r["fields"]["record"] == "customer"}
    answers = {}
    for q in data["questions"]:
        if q["kind"] in c.NAME_KINDS:
            word = names[q["gold"][0]].split()[0]
            answers[q["id"]] = [k for k, n in names.items() if n.split()[0] == word]
    got = c.score(data, answers)
    assert got.name_recall_at_5 == 1.0 and got.name_recall_at_1 < 1.0


def test_an_answer_for_an_unknown_question_raises() -> None:
    with pytest.raises(ValueError):
        c.score(c.load(), {"b99": []})


@pytest.mark.parametrize("change", [
    lambda d: d["questions"].pop(),
    lambda d: d["questions"][0].update(gold=["cust-nobody"]),
    lambda d: d["questions"][0].update(text="another text"),
    lambda d: d["questions"][0].update(gold=["inv-ninefold"]),
    lambda d: d["records"][1]["fields"].update(customer="cust-nobody"),
    lambda d: d["records"][0].update(source="crm"),
    lambda d: d["records"][1]["fields"].update(item=d["records"][3]["fields"]["item"]),
    lambda d: d["records"][0]["fields"].update(name=d["records"][2]["fields"]["name"]),
    lambda d: d["questions"][10].update(gold=["cust-ninefold"]),
])
def test_the_check_finds_a_broken_set(change) -> None:
    data = copy.deepcopy(c.load())
    change(data)
    assert c.problems(data)
