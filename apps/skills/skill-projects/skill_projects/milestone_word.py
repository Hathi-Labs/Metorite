"""The word that a member reads for a group of tasks (WS-39 EM-5,
``project_management_app.md`` §13.10.4 and §13.10.7 rule 9).

The store, the wire, the tool names and the arguments keep the word "epic".
A person reads "milestone" where ``PROJECTS_PLAN_VIEW_ORGS`` holds the org of
the run. With the flag off, each text stays as it was.

The server owns the rule. The word of a TYPE comes from the server: a read of
the types sends ``label`` beside ``name`` (``core.type_label``), and
:func:`type_word` only reads it. :func:`milestone_words` is the pinned copy of
``core.epic_words`` for a fixed text of this skill, as
``agent_edge.tools.milestone_words`` is for the edge.

Fence: ``tests/unit/test_milestone_chat.py``.
"""
from __future__ import annotations

import re
from typing import Any

from acb_common.plan_view_flag import plan_view_on

_EPIC_WORD = re.compile(r"\b(?:(an) )?(epic)(s?)\b", re.IGNORECASE)


def milestone_words(sentence: str) -> str:
    """*sentence*, a fixed text of the code that says "epic", in the word of
    the org of this run. The flag off returns it as it is. Never give it a
    text that a person wrote."""
    if not plan_view_on():
        return sentence

    def said(match: re.Match[str]) -> str:
        article, noun, plural = match.groups()
        lead = f"{article[0]} " if article else ""
        return lead + ("Milestone" if noun[0].isupper() else "milestone") + plural

    return _EPIC_WORD.sub(said, sentence)


def type_word(row: dict[str, Any]) -> str:
    """The word of one task type, or the name of any other row.

    Only a row of the types carries ``is_epic``. A field or a view can have a
    ``label`` of its own, and that label is not a name."""
    label = row.get("label") if "is_epic" in row else None
    return str(label or row.get("name") or "")
