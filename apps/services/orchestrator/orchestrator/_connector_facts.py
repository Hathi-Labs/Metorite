"""What the ``mcp.call`` line may say of a local connector's answer (task 7226).

A program of WS-LNK (TallyPrime, Business Central) answers compact JSON, or
one plain sentence as an MCP tool error (``apps/connectors/tally_bridge``,
``tools/base.py``). Two readers here turn that answer into facts with no
customer text:

* :func:`answer_facts`: the row count, and if the answer is a part.
* :func:`refusal_code`: a code of a closed list for the sentence of a refusal.
  The program keeps its own code in a log on the customer's computer. It sends
  the sentence only, so this side reads the code back from the fixed words.

No value here is a word of the answer. A sentence that no rule knows gives
:data:`OTHER`. ``deploy/gcp/ops_logs.py`` holds the same codes, because it runs
with no import on the box. Fence: ``tests/unit/test_connector_call_facts.py``.
"""
from __future__ import annotations

import json
import re
from typing import Any

#: The code of a sentence that no rule of :data:`_SENTENCES` knows.
OTHER = "other"
#: The most characters of an answer that :func:`answer_facts` parses. An answer
#: of the program is 20,000 bytes at most.
ANSWER_CHARS_MAX = 64_000
#: The most characters of a sentence that :func:`refusal_code` reads.
_SENTENCE_CHARS_MAX = 600

#: ``(code, the fixed words at the start of the sentence)``. The first match wins.
#: A name in quotes can hold any character, so its form is lazy and bounded.
_SENTENCES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (code, re.compile(pattern)) for code, pattern in (
        # tools/base.py: the inputs of every connector kind.
        ("range_too_long", r"The range is \d{1,7} days\. Ask for \d{1,4} days or less"),
        ("range_reversed", r"The end date is before the start date"),
        ("bad_date", r"Write \w{1,40} as YYYY-MM-DD"),
        ("text_too_long", r"Keep (?:each name and filter|the query and the group) to \d"),
        ("no_company_allowed", r"No company is allowed yet"),
        ("company_not_named", r"Name the company\. The allowed companies are"),
        ("company_not_allowed", r"The company '.{0,200}?' is not allowed\."),
        ("too_large", r"The answer is too large"),
        ("rate_limited", r"The bridge takes \d{1,6} calls a minute"),
        ("bad_input", r"Check (?:the inputs of this call|these inputs)"),
        ("bridge_failed", r"The bridge failed on this call"),
        ("bad_limit", r"The limit is -?\d{1,9}\. Ask for 1 to"),
        # bc/tools: Business Central.
        ("needs_bc_17", r"This tool needs Business Central 17 or later"),
        ("company_missing", r"Business Central has no company '"),
        ("bad_input", r"Name the number of the customer or the vendor"),
        ("bad_input", r"The type is order, invoice or credit_memo"),
        # Connector 0.2.0 (task 7227): the document number, the cursor and bc_totals.
        ("bad_input", r"An input (?:is blank|name is wrong)\."),
        ("bad_input", r"Give (?:from_date and to_date, or )?the number of (?:one|the) document"),
        ("bad_input", r"That is \d{1,9} accounts\. Ask for \d{1,4} or fewer"),
        ("bad_input", r"With type gl, give accounts and no party"),
        ("bad_input", r"The accounts input needs type gl"),
        ("not_found", r"Business Central has no [a-z ]{1,40} with the number '"),
        ("many_match", r"More than one [a-z ]{1,40} has the number '"),
        ("bc_down", r"Business Central does not answer at "),
        ("bc_timeout", r"Business Central did not answer in "),
        ("bc_busy", r"Business Central is busy"),
        ("bc_auth", r"Business Central refused the sign-in"),
        ("bc_forbidden", r"The Business Central user of the program has no permission"),
        ("bc_service_off", r"The API or the OData services are off on the Business Central"),
        ("bc_page_missing", r"The page .{0,80}? is not published as a web service"),
        ("bc_not_found", r"Business Central has no such page"),
        ("bc_tls", r"The certificate of the Business Central server is not trusted"),
        ("bc_unreadable", r"Business Central sent an answer that the program cannot read"),
        # tools: TallyPrime.
        ("not_found", r"The company '.{0,200}?' has no ledger named '"),
        ("not_found", r"No voucher matches in this company"),
        ("not_found", r"TallyPrime has no record that matches"),
        ("many_match", r"\d{1,9} vouchers have that type and number"),
        ("tally_down", r"TallyPrime is not running on the office machine"),
        ("timeout", r"TallyPrime did not answer in "),
        ("tally_refused", r"TallyPrime refused the request"),
        ("unreadable", r"TallyPrime sent an answer that the bridge cannot read"),
        ("copy_too_old", r"TallyPrime is not running, and the local copy of '"),
        ("tally_closed", r"TallyPrime is closed\."),
        ("before_books", r"The books of '.{0,200}?' start on \d{4}-"),
        ("bad_input", r"Set side to receivable or payable"),
        ("bad_input", r"Give (?:the guid, or|both) the voucher_type and the number"),
        ("bad_input", r"That is not a Tally voucher GUID"),
        ("bad_input", r"That cursor is not valid"),
    )
)

#: Every code that the line may hold.
REFUSAL_CODES = frozenset({code for code, _ in _SENTENCES} | {OTHER})


def refusal_code(sentence: object) -> str:
    """The code of the plain sentence of a refusal, never a word of it."""
    text = str(sentence or "")[:_SENTENCE_CHARS_MAX].strip()
    for code, pattern in _SENTENCES:
        if pattern.match(text):
            return code
    return OTHER


def _answer_text(result: Any) -> str:
    """The text of an answer: a string, or its one text part. Else empty."""
    if isinstance(result, str):
        return result
    if isinstance(result, list | tuple) and len(result) == 1:
        text = getattr(result[0], "text", None)
        return text if isinstance(text, str) else ""
    return ""


def answer_facts(result: Any) -> dict[str, Any]:
    """``rows`` (a number) and ``more`` (True for a part) of an answer.

    Business Central gives ``count`` and ``more``. Tally gives ``row_count`` and
    ``truncated``. A key that the answer does not have, or has in another type,
    gives no fact. Never raises."""
    text = _answer_text(result)
    if not text or len(text) > ANSWER_CHARS_MAX or not text.lstrip().startswith("{"):
        return {}
    try:
        body = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    facts: dict[str, Any] = {}
    if isinstance(body, dict):
        rows = body.get("row_count", body.get("count"))
        if isinstance(rows, int) and not isinstance(rows, bool) and 0 <= rows < 10**9:
            facts["rows"] = rows
        more = body.get("truncated", body.get("more"))
        if isinstance(more, bool):
            facts["more"] = more
    return facts
