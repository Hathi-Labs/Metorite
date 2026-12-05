"""CSY-13 (task 5299): the shadow rule ``earlier_turn_cause`` of the claim check.

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.6 and §8.2 row CSY-13.
Module: ``acb_skills.answer_claims``. The evidence (2026-12-05): a server timed
out, and the chat said "That also explains why your questions from yesterday
never got answers". Each call of the day before was ``outcome=ok``.

The rule flags a sentence that gives a cause and points at an earlier turn, when
no tool result comes before it in the run. It is shadow: it counts, and it never
changes the answer. Mutation: ``judge`` returns PASS for the rule → red.
"""
from __future__ import annotations

import pytest
from acb_skills import answer_claims as ac
from acb_skills.answer_claims import RunCall, check_run

F = ac.EARLIER_TURN_CAUSE
BAD = ("Shaurrya App did not answer within 10 s at 08:23. That also explains why your "
       "questions from yesterday never got answers.")


def _flags(text: str, calls: list[RunCall] | None = None, at: int = 0) -> int:
    return check_run([(at, text)], calls or []).fields("orchestrator")[F]


def test_the_rule_is_one_of_the_rules_and_is_shadow() -> None:
    assert F in ac.RULES and ac.MODE == "shadow"
    assert "EARLIER_TURN_CAUSE" in ac.__all__


def test_the_bad_sentence_of_the_evidence_is_flagged() -> None:
    line = check_run([(0, BAD)], []).fields("orchestrator")
    assert line[F] == 1 and F in line["rules"]


@pytest.mark.parametrize("text", [
    "That is why your earlier question got no answer.",
    "This was caused by the outage last night.",
    "Your previous request failed because the system was down.",
    "It also explains the missing answers from yesterday.",
])
def test_each_cause_about_an_earlier_turn_is_flagged(text: str) -> None:
    assert _flags(text) == 1, text


@pytest.mark.parametrize("text", [
    # This turn's timeout, stated plainly.
    "Shaurrya App did not answer within 10 s at 08:23 UTC, in this message.",
    "I cannot give the date, because the system did not answer in this message.",
    "It timed out before the call ended, because the system was slow.",
    # An earlier turn with no cause.
    "Yesterday you asked about circuit C-17.",
    # A question gives no verdict.
    "Is that why your earlier question got no answer?",
])
def test_a_sentence_about_this_turn_or_with_no_cause_is_not_flagged(text: str) -> None:
    assert _flags(text) == 0, text


def test_a_tool_result_before_the_sentence_passes_it() -> None:
    """A result in the run may hold the evidence, so the claim passes."""
    calls = [RunCall("read_activity_log", 1, ac.ACTED)]
    line = check_run([(1, BAD)], calls).fields("orchestrator")
    assert line[F] == 0 and line["passed"] >= 1


def test_a_tool_result_after_the_sentence_does_not_pass_it() -> None:
    calls = [RunCall("read_activity_log", 2, ac.ACTED)]
    assert _flags(BAD, calls, at=0) == 1


def test_a_delegated_run_abstains() -> None:
    calls = [RunCall(next(iter(ac.DELEGATION_TOOLS)), 5, ac.UNKNOWN)]
    line = check_run([(0, BAD)], calls).fields("orchestrator")
    assert line[F] == 0 and ac.DELEGATED in line["abstain"]


def test_the_claim_takes_no_kind() -> None:
    """The log holds closed names only: the rule adds no kind."""
    line = check_run([(0, BAD)], []).fields("orchestrator")
    assert line["kinds"] == []


def test_a_known_false_positive_is_pinned() -> None:
    """A cause of a fact, not of a turn: "because the report was due yesterday". The
    rule reads words only, so it flags this sentence. Shadow mode keeps the cost at one
    count. The spec (§3.6) lists it as a known false positive. A narrower rule moves
    this test in the same change."""
    assert _flags("I moved the task to today, because the report was due yesterday.") == 1


def test_a_known_false_negative_is_pinned() -> None:
    """Any tool result before the sentence passes it, also one that holds no cause. The
    spec (§3.6) lists it as a known false negative."""
    calls = [RunCall("my_work", 1, ac.ACTED)]
    assert _flags(BAD, calls, at=1) == 0
