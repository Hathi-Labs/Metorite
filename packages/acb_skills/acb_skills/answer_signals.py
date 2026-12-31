"""Signals that a finished answer failed the member (task 7229).

``says_cannot(text)`` is True when the answer says that the AI itself cannot do
the job. It looks for a first-person refusal only. So a sentence about the
data ("there is no order with that number") or about the member ("you cannot
delete a posted invoice") does not count.

It returns a bool and nothing else. Its one reader is the Business Central
eval (``evals/bc_finance``), on answers about invented data. No product code
reads a member's chat with it.
Fence: ``tests/unit/test_answer_signals.py``.
"""

from __future__ import annotations

import re

_SUBJECT = r"(?:\bi|\bwe|\bthe (?:ai|assistant))(?:['\u2019]m)?"
_CANNOT = (
    r"(?:can(?:['\u2019]?t|not)|couldn['\u2019]?t|could not|am unable|am not able|"
    r"was unable|was not able|wasn['\u2019]?t able|unable|not able|"
    r"do(?:n['\u2019]?t| not) (?:currently )?have (?:a |the |any )?(?:way|tool|access|ability|means)|"
    r"have no (?:way|tool|access|ability|means))"
)
_PATTERNS = (
    re.compile(_SUBJECT + r"\s+(?:\w+ly\s+)?" + _CANNOT, re.I),
    re.compile(r"\b(?:it(?: is|['\u2019]s) not|it isn['\u2019]?t) possible for me\b", re.I),
    re.compile(r"\bbeyond (?:my|what I can)\b", re.I),
)
#: A quoted or code span is not the voice of the answer.
_QUOTED = re.compile(r"```.*?```|`[^`]*`|\"[^\"]*\"|“[^”]*”", re.S)


def says_cannot(text: str | None) -> bool:
    """True when *text* says that the AI cannot do it."""
    if not text:
        return False
    plain = _QUOTED.sub(" ", text)
    return any(p.search(plain) for p in _PATTERNS)
