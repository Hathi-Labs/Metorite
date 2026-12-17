"""The switches of small chat messages (task 6399, AROH-GEMINI 12).

``SMALL_MESSAGES_ORGS`` and ``SMALL_MESSAGES_CUT_ORGS`` are comma lists of
organization ids. ``*`` opens every org. Empty opens none. The default of
each is OFF. Each reader reads the settings on each call, so a reload of the
settings (SIGHUP) takes effect with no restart. A fault reads as off.

* :func:`small_messages_on` (``SMALL_MESSAGES_ORGS``): a pack whose tool
  ``find_tools`` added, and whose tool then ran, becomes sticky
  (``tool_packs.note_used``). So the next turn loads it before the first
  model step, and the model needs no new search. Its caller is
  ``acb_skills.tool_packs._found_sticky``.
* :func:`small_messages_cut_on` (BOTH lists): the result of an outside MCP
  tool that is longer than ``SMALL_MESSAGES_RESULT_CHARS`` reaches the model
  as its head, one note line and its last line (``tool_result_spill.trim``).
  The middleware of the spill does the cut, so its rules hold. A
  first-party tool is never cut, because CTX-2 (task 5890) bounds each one.
  Its caller is ``orchestrator._tool_injection._small_messages_cut``.

Each caller passes the bound tenant of the run, never request input (R5).
Aroh turns ``SMALL_MESSAGES_ORGS`` on in ``deploy/gcp/env/app.env.template``.
The cut stays off there until a live MCP eval exists. Fence:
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


def _listed(field: str, organization_id: object) -> bool:
    """True when the comma list of setting *field* holds the org, or ``*``.

    It fails closed: an empty org, an empty list, an org that the list does
    not name and a fault in the settings read each give False."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        orgs = _entries(getattr(get_settings(), field, ""))
    except Exception:  # never act after a fault
        _log.warning("small_messages.flag_read_failed", flag=field)
        return False
    return ALL in orgs or org in orgs


def small_messages_on(organization_id: object) -> bool:
    """True when ``SMALL_MESSAGES_ORGS`` holds the org, or holds ``*``."""
    return _listed("small_messages_orgs", organization_id)


def small_messages_cut_on(organization_id: object) -> bool:
    """True when ``SMALL_MESSAGES_ORGS`` AND ``SMALL_MESSAGES_CUT_ORGS`` each
    hold the org, or ``*``. Only then does the chat cut an MCP result."""
    return (_listed("small_messages_orgs", organization_id)
            and _listed("small_messages_cut_orgs", organization_id))


__all__ = ["ALL", "small_messages_cut_on", "small_messages_on"]
