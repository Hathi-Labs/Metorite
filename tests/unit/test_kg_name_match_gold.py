"""SEM-VM part 1 (task 4969): the gold set of KG-V1 and its score.

Spec: ``project-docs/specs/semantic_model.md`` §15.7. Pure: no database and
no model.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from evals.kg_name_match import __main__ as cli
from evals.kg_name_match import score as s

#: The two data files by path, so a change of the data alone picks this suite.
GOLD = Path(__file__).resolve().parents[2] / "evals/kg_name_match/gold.json"
BASELINE = Path(__file__).resolve().parents[2] / "evals/kg_name_match/baseline.json"


def test_the_gold_set_is_sound_and_the_baseline_matches(capsys) -> None:
    assert (s.GOLD, s.BASELINE) == (GOLD, BASELINE)
    assert json.loads(BASELINE.read_text(encoding="utf-8"))["gold_sha256"] == s.digest(GOLD)
    assert s.problems(s.load()) == []
    assert cli.main(["--check"]) == 0, capsys.readouterr().out


def test_a_scorer_can_pass_and_a_set_of_each_kind_exists() -> None:
    sets = s.load()
    with_truth = [x for x in sets if x["truth"]]
    # The gate asks for one pick on 25% of the sets, so the set must allow it.
    assert len(with_truth) / len(sets) > s.MIN_COVERAGE
    assert len(with_truth) < len(sets), "a set with no right pick must exist"
    perfect = s.score(sets, {x["id"]: x["truth"] for x in sets})
    assert (perfect.precision, perfect.wrong, perfect.passes) == (1.0, (), True)


def test_a_pick_on_a_set_with_no_truth_is_wrong() -> None:
    sets = s.load()
    none = next(x for x in sets if x["truth"] is None)
    got = s.score(sets, {none["id"]: none["candidates"][0]["id"]})
    assert (got.picks, got.right, got.wrong, got.passes) == (1, 0, (none["id"],), False)


def test_precision_and_coverage_gate_separately() -> None:
    sets = s.load()
    few = [x for x in sets if x["truth"]][:3]
    got = s.score(sets, {x["id"]: x["truth"] for x in few})
    assert got.precision == 1.0 and not got.passes, "too few picks"
    always_first = s.score(sets, {x["id"]: x["candidates"][0]["id"] for x in sets})
    assert always_first.coverage == 1.0 and not always_first.passes


def test_no_pick_has_no_precision_and_an_unknown_set_raises() -> None:
    sets = s.load()
    assert s.score(sets, {}).precision is None
    with pytest.raises(ValueError):
        s.score(sets, {"s999": None})


@pytest.mark.parametrize("change", [
    lambda x: x.update(truth="nobody"),
    lambda x: x.update(identifier="real.person@gmail.com", kind="address"),
    lambda x: x.update(identifier="+919876543210", kind="phone"),
    lambda x: x["candidates"].pop(),
    lambda x: x["candidates"][0].update(company_domain="gmail.com"),
    lambda x: x["candidates"][0].update(phone="+14155550100"),
    lambda x: x.update(display_name="someone@gmail.com"),
    lambda x: x.update(identifier="x.example.com"),
])
def test_the_check_finds_a_broken_set(change) -> None:
    sets = copy.deepcopy(s.load())
    change(sets[0])
    assert s.problems(sets)


def test_the_check_refuses_a_person_on_a_phone_number() -> None:
    sets = copy.deepcopy(s.load())
    phone = next(x for x in sets if x["kind"] == "phone")
    phone["candidates"][0].update(kind="person", company=None, company_domain=None)
    assert s.problems(sets)


def _words(name: str) -> tuple[str, ...]:
    return tuple(sorted(name.casefold().replace(",", " ").split()))


@pytest.mark.parametrize("fits", [
    lambda shown, name: bool(shown) and _words(shown) == _words(name),
    lambda shown, name: bool(shown) and set(_words(shown)) <= set(_words(name)),
])
def test_a_plain_name_rule_does_not_pass_the_gate(fits) -> None:
    """A set that a plain rule passes would prove nothing about KG-V1."""
    sets = s.load()
    picks = {}
    for x in sets:
        found = [c["id"] for c in x["candidates"] if fits(x["display_name"], c["name"])]
        picks[x["id"]] = found[0] if len(found) == 1 else None
    got = s.score(sets, picks)
    assert not got.passes and got.precision < s.MIN_PRECISION, got
