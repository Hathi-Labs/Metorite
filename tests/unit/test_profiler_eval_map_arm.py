"""The map arm of the profiler eval (SEM-20e, task 5390). Hermetic.

Spec: ``project-docs/specs/semantic_model.md`` §10.13 and the SEM-20e row of
§15.8. A scripted caller takes the place of the model. No test makes a network
call or a model call.

**The mutations (R7).**

* ``checks.map_scores`` counts a wrong type as right:
  ``test_the_case_scores_a_wrong_type_as_wrong`` and the ``--check`` run fail.
* The scripted caller gives a wrong type for each entity:
  ``test_a_wrong_scripted_caller_scores_wrong_and_is_over_the_bar`` fails.
* ``map_arm._body`` puts the words in the off arm:
  ``test_the_off_arm_sends_no_closed_words_and_the_on_arm_does`` fails.
"""

from __future__ import annotations

import json
import sys

from evals.semantic.profiler import checks, map_arm, run
from evals.semantic.profiler.map_servers import FAKE_TYPES, MAP_SERVERS


def test_the_case_scores_a_wrong_type_as_wrong() -> None:
    assert checks.map_arm_scores_a_wrong_type_as_wrong() == []


def test_a_unmapped_entity_is_neither_right_nor_wrong() -> None:
    scores = checks.map_scores([("invoice", "unmapped"), ("invoice", "invoice")])
    assert (scores["right"], scores["wrong"], scores["unmapped"]) == (1, 0, 1)
    assert scores["wrong_of_mapped"] == 0.0


def test_the_fixtures_are_whole() -> None:
    assert checks.map_fixture_problems(MAP_SERVERS, FAKE_TYPES) == []


def test_a_known_type_outside_the_list_fails_the_check() -> None:
    assert checks.map_fixture_problems(MAP_SERVERS, {"invoice": "A bill."}) != []


def test_a_baseline_over_the_bar_fails_and_a_clean_one_passes() -> None:
    good = {"label": "live", "arms": {a: {"wrong_of_mapped": 0.05} for a in checks.MAP_ARMS}}
    bad = {"label": "live", "arms": {"map_model_off": {"wrong_of_mapped": 0.06},
                                     "map_model_on": {"wrong_of_mapped": 0.0}}}
    assert checks.map_baseline_problems(good) == []
    assert checks.map_baseline_problems(None) == []
    assert len(checks.map_baseline_problems(bad)) == 1
    assert checks.map_baseline_problems({"arms": good["arms"]}) != []


def test_a_perfect_scripted_caller_scores_no_wrong_type_in_each_arm() -> None:
    for arm, result in map_arm.run_both().items():
        scores = result.scores()
        assert arm in checks.MAP_ARMS
        assert scores["wrong"] == 0 and scores["right"] > 0 and scores["unmapped"] > 0
        assert not checks.map_over_bar(scores)
        assert set(result.reasons) == {"done"}


def test_a_wrong_scripted_caller_scores_wrong_and_is_over_the_bar() -> None:
    result = map_arm.run_arm("map_model_off", lambda _e: "person")
    scores = result.scores()
    assert scores["wrong"] > 0 and checks.map_over_bar(scores)


def test_a_made_up_type_id_is_not_a_right_answer() -> None:
    result = map_arm.run_arm("map_model_on", lambda _e: "spaceship")
    scores = result.scores()
    assert scores["right"] == 0 and scores["wrong"] == 0
    assert set(result.reasons) == {"refused"} or scores["unmapped"] == scores["entities"]


def test_the_requests_hold_names_and_closed_words_only() -> None:
    allowed = {e.key for s in MAP_SERVERS for e in s.entities}
    allowed |= {k for s in MAP_SERVERS for e in s.entities for k, _t in e.fields}
    for arm, result in map_arm.run_both().items():
        assert result.sent
        for line in result.sent:
            data = json.loads(line)
            for ent in data["state"]["entities"].values():
                assert ent["key"] in allowed
                for fld in ent["fields"].values():
                    assert set(fld) <= {"key", "type", "meaning", "unit", "tax"}
                    assert fld["key"] in allowed
            assert data["state"]["joins"] == []
        assert arm in checks.MAP_ARMS


def test_the_off_arm_sends_no_closed_words_and_the_on_arm_does() -> None:
    both = map_arm.run_both()
    off = " ".join(both["map_model_off"].sent)
    on = " ".join(both["map_model_on"].sent)
    assert '"meaning"' not in off and '"unit"' not in off
    assert '"meaning": "amount"' in on and '"unit": "currency"' in on


def test_the_report_is_labelled_and_holds_both_arms() -> None:
    data = map_arm.report(map_arm.run_both(), "scripted")
    assert data["label"] == "scripted" and set(data["arms"]) == set(checks.MAP_ARMS)
    assert checks.map_baseline_problems(data) == []


def test_check_imports_no_gateway_code_and_runs_no_model(capsys) -> None:
    """``--check`` reads the cases and the stored baseline only."""
    import subprocess

    code = (
        "import sys\n"
        "from evals.semantic.profiler import run\n"
        "rc = run.main(['--check'])\n"
        "bad = [m for m in sys.modules if m.split('.')[0] in ('gateway', 'acb_llm')]\n"
        "print('RC', rc, 'GATEWAY', bad)\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         timeout=120, check=False).stdout
    assert "RC 0 GATEWAY []" in out, out[-400:]
    assert run.map_problems() == []
