"""The step details of an app with rules hold no record value (WS-STU, task 6984).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-1.md``, point 13. Fence:
``tests/unit/test_studio_ruled_answers.py``.

A tool result has two readers. The model reads all of it. The member, and each person who
reads a shared chat, can open the step and read its first 2,000 characters. The rules of an
app bind the words of the model, and not that text. So a score could stand in a step after
the model kept it out of its answer.

:func:`step_text` is the text of the second reader. It changes three shapes, and only when the
result carries the rules of an app, or comes from such a result:

* **An answer of the record tools.** ``studio_tools._with_rules`` puts the keys that hold no
  value first, then ``app_rules``, then each other key. So the text ends after the rules. It
  names no key that holds a value, so a new key cannot slip past it.
* **An answer of the company search.** ``company_search_tools`` ends the line of each hit of
  such an app with :func:`mark`. The title and the passage of that hit go.
* **A text that comes from a stored result** (:func:`from_ruled`): a page of
  ``read_tool_result``, or the output of ``compute_run``. The tool puts :data:`DERIVED` before
  the values. The page goes, and so does the output of the code.

Every other text comes back unchanged. The model never reads this text.
"""

from __future__ import annotations

import json
import re

#: The label of the block of the rules (``untrusted.UntrustedFrame``).
# The tools write this label as a literal, because the label scan of
# test_fold_keeps_frames_whole.py cannot read an imported name.
RULES_LABEL = "STUDIO APP RULES"
#: What stands in place of the values.
HIDDEN_VALUES = "This app has rules for the chat, so this step does not show the values."
#: What a tool puts before values that it took from a stored result with rules. The model reads
#: it too, so it says that the rules still bind.
DERIVED = ("[This comes from records of a Studio app with rules for the chat. "
           "The app_rules of that app still bind these values.]")

#: The first line of the block, with its token. The label alone is only text of somebody.
_OPEN = re.compile(rf"<<<{RULES_LABEL} [0-9a-f]{{16}}>>>")
_BLOCK = re.compile(
    rf"<<<{RULES_LABEL} ([0-9a-f]{{16}})>>>.*?<<<END {RULES_LABEL} \1>>>", re.DOTALL)
#: The head of a good answer of the record tools, as JSON or as the text of a dict.
_ANSWER = re.compile(r"\{\s*([\"'])ok\1\s*:\s*(?:true|True)\b")
#: The head of the answer of ``compute_run``. A run that failed has output too.
_RUN = re.compile(r"\{\s*([\"'])ok\1\s*:\s*(?:true|True|false|False)\s*,\s*\1exit_code\1")
_MARK_END = re.compile(r" \[app rules \d{1,3}\]$")


def mark(number: int) -> str:
    """The end of the title line of a hit. It names the block of the rules that binds it."""
    return f" [app rules {number}]"


def _hit_without_values(first: str, second: str) -> tuple[str, str]:
    """The two lines of one marked hit with no title and no passage. The title stands between
    guillemets, and ``company_search_tools._line`` keeps each guillemet out of it."""
    close = first.find("»")
    first = f"- «…»{first[close + 1:]}" if close > 0 else "- «…»"
    return first, second.split('  "', 1)[0]


def from_ruled(text: str) -> bool:
    """True when *text*, a stored result, holds the rules of an app, or comes from one that does."""
    return _OPEN.search(text) is not None or DERIVED in text


def _derived_step(text: str) -> str:
    """The step of a page or of a code run. A run keeps its exit code, its files and the fixed
    sentence that says that the memory limit stopped it, because the run card reads that one."""
    from acb_skills.compute_run import STOPPED

    try:
        run = json.loads(text) if text.startswith("{") else None
    except ValueError:
        run = None
    if isinstance(run, dict):
        stopped = STOPPED if STOPPED in str(run.get("stderr")) else ""
        return json.dumps({**run, "stdout": HIDDEN_VALUES, "stderr": stopped}, ensure_ascii=False)
    return text[:text.index(DERIVED)] + HIDDEN_VALUES


def step_text(text: str) -> str:
    """*text*, a tool result, as the details of its step show it."""
    if text.startswith(DERIVED) or (DERIVED in text and _RUN.match(text)):
        return _derived_step(text)
    start = _OPEN.search(text)
    if start is None:
        return text
    head = _ANSWER.match(text)
    if head is not None:
        block = _BLOCK.search(text)
        if block is None:  # a cut took the end of the rules, so no value can follow safely
            return text[:start.start()] + HIDDEN_VALUES
        q = head.group(1)
        return f"{text[:block.end()]}{q}, {q}values{q}: {q}{HIDDEN_VALUES}{q}}}"
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if not line.startswith("- «"):
            continue
        after = lines[i + 1] if i + 1 < len(lines) else ""
        # The preview of a stored answer can end inside a hit, before its mark. So a hit with no
        # whole second line hides its title too.
        if _MARK_END.search(line) or not after.startswith("  full_id: "):
            line, after = _hit_without_values(line, after)
            lines[i] = line
            if i + 1 < len(lines):
                lines[i + 1] = after
    return "\n".join(lines)
