"""SEM-VM part 1 (task 4969): the gold set of KG-V1 and its score.

Spec: ``project-docs/specs/semantic_model.md`` §15.7. Pure: no database and
no model.
"""

from __future__ import annotations

import copy

import pytest

from evals.kg_name_match import __main__ as cli
from evals.kg_name_match import score as s


def test_the_gold_set_is_sound_and_the_baseline_matches(capsys) -> None:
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
])
def test_the_check_finds_a_broken_set(change) -> None:
    sets = copy.deepcopy(s.load())
    change(sets[0])
    assert s.problems(sets)
