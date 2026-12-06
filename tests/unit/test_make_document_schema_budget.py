"""The schema of ``make_document`` stays under a ceiling (R7, task 5431).

Why it exists. The search arm of the tool search (``find_tools``) refuses to add a
found tool when the schemas of the live tools fill ``FIND_SCHEMA_TOKENS`` (30,000
tokens). In CI the request of the Studio cap chat (101 tools) sat a few tokens under
that line. CAPS-4 PR 1 (PR 3940) added 77 tokens to ``make_document`` (766 to 843).
Then ``find_tools`` answered ``reason=room`` at turn 4 of ``stu_cap``, and
``tests/unit/test_one_assistant_measure_search.py`` failed on every push to main.

The fix cut the text back to 742 tokens. This ceiling keeps it there. A reader who
adds a sentence here must cut one of the same size, or raise the ceiling on purpose
and run ``test_one_assistant_measure_search.py`` in the CI shard layout first.

Run::

    uv run python -m pytest tests/unit/test_make_document_schema_budget.py -q -p no:xdist
"""

from __future__ import annotations

import json

from acb_llm.context import count_message_tokens
from acb_skills import documents
from acb_skills.skill_families import tool_json_schema

#: Measured 742 on 2026-12-06 with the tokenizer of ``orchestrator._maf_mcp.schema_tokens``.
#: 766 before PR 3940. A little room is left for the table limits of CAPS-4 PR 2.
MAKE_DOCUMENT_SCHEMA_CEILING = 760


def _tokens() -> int:
    schema = tool_json_schema(documents.make_document)
    return count_message_tokens([{"role": "system", "content": json.dumps(schema)}])


def test_make_document_schema_stays_under_its_ceiling() -> None:
    cost = _tokens()
    assert cost <= MAKE_DOCUMENT_SCHEMA_CEILING, (
        f"make_document costs {cost} tokens (ceiling {MAKE_DOCUMENT_SCHEMA_CEILING}). "
        "The find_tools budget of the Studio cap chat has no room for more: cut text, "
        "do not raise the ceiling without a run of test_one_assistant_measure_search.py."
    )


def test_the_text_that_the_other_tests_pin_is_still_there() -> None:
    """A cut must not drop the words that the model needs. Mutation: drop the
    stored source or its bound, and this test turns red."""
    desc = " ".join(tool_json_schema(documents.make_document)["function"]["description"].split())
    for needed in (
        '{"type": "stored", "ref": "tr_...", "path"}',
        "5,000 rows you hold",
        'If "cut" comes back, say it.',
        "At most 200,000 stored rows, 10,000 CRM rows, 5,000 task rows.",
        "paste no link",
        '"format": "spreadsheet"',
    ):
        assert needed in desc, needed
