"""The step details of an app with rules hold no record value (WS-STU, task 6984).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-1.md``, point 12. Fence:
``tests/unit/test_studio_ruled_answers.py``.

A tool result has two readers. The model reads all of it. The member, and each person who
reads a shared chat, can open the step and read its first 2,000 characters. The rules of an
app bind the words of the model, and not that text. So a score could stand in a step after
the model kept it out of its answer.

:func:`step_text` is the text of the second reader. It changes two shapes, and only when the
result carries the rules of an app:

* **An answer of the record tools.** ``studio_tools._with_rules`` puts the keys that hold no
  value first, then ``app_rules``, then each other key. So the text ends after the rules. It
  names no key that holds a value, so a new key cannot slip past it.
* **An answer of the company search.** ``company_search_tools`` ends the line of each hit of
  such an app with :func:`mark`. The title and the passage of that hit go.

Every other text comes back unchanged. The model never reads this text.
"""

from __future__ import annotations

import re

#: The label of the block of the rules (``untrusted.UntrustedFrame``).
RULES_LABEL = "STUDIO APP RULES"
#: What stands in place of the values.
HIDDEN_VALUES = "This app has rules for the chat, so this step does not show the values."

_OPEN = f"<<<{RULES_LABEL} "
_BLOCK = re.compile(
    rf"<<<{RULES_LABEL} ([0-9a-f]{{16}})>>>.*?<<<END {RULES_LABEL} \1>>>", re.DOTALL)
#: The head of a good answer of the record tools, as JSON or as the text of a dict.
_ANSWER = re.compile(r"\{\s*([\"'])ok\1\s*:\s*(?:true|True)\b")
_MARK_END = re.compile(r" \[app rules \d{1,3}\]$")


def mark(number: int) -> str:
    """The end of the title line of a hit. It names the block of the rules that binds it."""
    return f" [app rules {number}]"


def _hit_without_values(first: str, second: str) -> tuple[str, str]:
    """The two lines of one marked hit with no title and no passage. The title stands between
    guillemets, and ``company_search_tools._line`` keeps each guillemet out of it."""
    close = first.find("»")
    if first.startswith("- «") and close > 0:
        first = f"- «…»{first[close + 1:]}"
    return first, second.split('  "', 1)[0]


def step_text(text: str) -> str:
    """*text*, a tool result, as the details of its step show it."""
    if _OPEN not in text:
        return text
    head = _ANSWER.match(text)
    if head is not None:
        block = _BLOCK.search(text)
        if block is None:  # a cut took the end of the rules, so no value can follow safely
            return text[:text.index(_OPEN)] + HIDDEN_VALUES
        q = head.group(1)
        return f"{text[:block.end()]}{q}, {q}values{q}: {q}{HIDDEN_VALUES}{q}}}"
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if _MARK_END.search(line):
            after = lines[i + 1] if i + 1 < len(lines) else ""
            line, after = _hit_without_values(line, after)
            lines[i] = line
            if i + 1 < len(lines):
                lines[i + 1] = after
    return "\n".join(lines)
