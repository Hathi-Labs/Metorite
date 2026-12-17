"""The switch of small chat messages (task 6399, AROH-GEMINI 12).

``SMALL_MESSAGES_ORGS`` is a comma list of organization ids. ``*`` opens every
org. Empty opens none. The default is OFF. :func:`small_messages_on` is THE
one reader. It reads the settings on each call, so a reload of the settings
(SIGHUP) takes effect with no restart.

With it on, the chat of the org sends fewer tokens in each model step:

* A tool result longer than ``SMALL_MESSAGES_RESULT_CHARS`` reaches the model
  as its head, one note line and its last line (``tool_result_spill.trim``).
  The middleware of the spill does the cut, so its rules hold: an open frame
  closes, the number check reads the full text, and the exempt tools stay
  whole. A tool that :func:`keep_whole` marks is never cut.
* A pack whose tool ``find_tools`` added, and whose tool then ran, becomes
  sticky (``tool_packs.note_used``). So the next turn loads it before the
  first model step, and the model needs no new search.

:func:`small_messages_on` has two callers. Each passes the bound tenant of
the run, never request input (R5):
``orchestrator._tool_injection._small_messages_cut`` and
``acb_skills.tool_packs._found_sticky``. A fault reads as off. Aroh turns it
on in ``deploy/gcp/env/app.env.template``. Fence:
``tests/unit/test_aroh_small_messages.py``.

**The whole-answer mark.** CTX-2 (task 5890, owner 2026-12-10) bounds the
answer of some first-party tools so that it reaches the model whole. The tail
of such an answer often holds the next step: a page line, a CUT line or
``"more": true``. Each such tool carries :data:`WHOLE_ANSWER_ATTR`, set by
:func:`keep_whole` at the site that owns its bound. :func:`keeps_whole` is
the one test, and only the cut reads it. The mark changes nothing else.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from acb_common._log import get_logger

_log = get_logger(__name__)

#: The entry that opens every org.
ALL = "*"

#: The attribute of a tool function whose owner keeps its answer whole.
WHOLE_ANSWER_ATTR = "__whole_answer__"


def _entries(raw: object) -> frozenset[str]:
    """The entries of a comma list, each stripped and in lower case."""
    return frozenset(part.strip().lower() for part in str(raw or "").split(",") if part.strip())


def small_messages_on(organization_id: object) -> bool:
    """True when ``SMALL_MESSAGES_ORGS`` holds the org, or holds ``*``.

    It fails closed: an empty org, an empty list, an org that the list does
    not name and a fault in the settings read each give False."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        orgs = _entries(getattr(get_settings(), "small_messages_orgs", ""))
    except Exception:  # never cut a result after a fault
        _log.warning("small_messages.flag_read_failed")
        return False
    return ALL in orgs or org in orgs


def keep_whole[F: Callable[..., Any]](fn: F) -> F:
    """Mark *fn*: its owner bounds its answer, so the cut of
    ``SMALL_MESSAGES_ORGS`` never cuts it. Returns *fn*, so it is a
    decorator too."""
    setattr(fn, WHOLE_ANSWER_ATTR, True)
    return fn


def keeps_whole(function: Any) -> bool:
    """True when *function*, the function of a MAF ``FunctionTool``, or a
    function under them in the ``__wrapped__`` chain carries the mark.
    ``functools.wraps`` keeps ``__wrapped__``, so a guard or a pack wrapper
    above the owner's function keeps the mark in view."""
    seen: set[int] = set()
    todo = [function]
    while todo and len(seen) < 32:
        item = todo.pop()
        if item is None or id(item) in seen:
            continue
        seen.add(id(item))
        if getattr(item, WHOLE_ANSWER_ATTR, False) is True:
            return True
        todo.extend((getattr(item, "func", None), getattr(item, "__wrapped__", None)))
    return False


__all__ = ["ALL", "WHOLE_ANSWER_ATTR", "keep_whole", "keeps_whole", "small_messages_on"]
