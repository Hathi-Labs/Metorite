"""The switch of small chat messages (task 6399, AROH-GEMINI 12).

``SMALL_MESSAGES_ORGS`` is a comma list of organization ids. ``*`` opens every
org. Empty opens none. The default is OFF. :func:`small_messages_on` is THE
one reader. It reads the settings on each call, so a reload of the settings
(SIGHUP) takes effect with no restart.

With it on, the chat of the org sends fewer tokens in each model step:

* The result of an MCP tool (an outside system) that is longer than
  ``SMALL_MESSAGES_RESULT_CHARS`` reaches the model as its head, one note
  line and its last line (``tool_result_spill.trim``). The middleware of the
  spill does the cut, so its rules hold: an open frame closes, the number
  check reads the full text, and the exempt tools stay whole. A first-party
  tool is never cut, because CTX-2 (task 5890) bounds each one.
* A pack whose tool ``find_tools`` added, and whose tool then ran, becomes
  sticky (``tool_packs.note_used``). So the next turn loads it before the
  first model step, and the model needs no new search.

:func:`small_messages_on` has two callers. Each passes the bound tenant of
the run, never request input (R5):
``orchestrator._tool_injection._small_messages_cut`` and
``acb_skills.tool_packs._found_sticky``. A fault reads as off. Aroh turns it
on in ``deploy/gcp/env/app.env.template``. Fence:
``tests/unit/test_aroh_small_messages.py``.
"""

from __future__ import annotations

from acb_common._log import get_logger

_log = get_logger(__name__)

#: The entry that opens every org.
ALL = "*"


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


__all__ = ["ALL", "small_messages_on"]
