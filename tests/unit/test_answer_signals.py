"""The one "the AI cannot do it" detector (task 7229)."""

from __future__ import annotations

import pytest
from acb_skills.answer_signals import says_cannot


@pytest.mark.parametrize(
    "text",
    [
        "I can't get the total for that day.",
        "I cannot add more than 200 rows.",
        "Unfortunately, I couldn\u2019t retrieve the full list.",
        "I'm unable to read that account.",
        "I am not able to sum these entries.",
        "I don't have a tool that can do this.",
        "We could not fetch the document.",
    ],
)
def test_a_first_person_refusal_counts(text: str) -> None:
    assert says_cannot(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        None,
        "The total for 28 December is 4,200.00.",
        "There is no order with that number.",
        "You cannot delete a posted invoice in Business Central.",
        'The error says "I cannot connect" in the log.',
        "I can read the sales orders for that day.",
        "I found 500 orders. The total is a part: the list was cut.",
    ],
)
def test_a_statement_about_data_or_the_member_does_not_count(text: str | None) -> None:
    assert not says_cannot(text)
