"""The switch of seamless tools in the chat (``one_assistant_context.md`` §11,
STL-1 and STL-7, D244).

``SEAMLESS_TOOLS_ORGS`` is a comma list of organization ids. ``*`` opens every
org. Empty opens none. The default is OFF. :func:`seamless_tools_on` is THE
one reader. It reads the settings on each call, so a reload of the settings
(SIGHUP) takes effect with no restart.

Two callers: ``acb_skills.tool_packs.seamless_on`` (the packs, the loader
texts and the stream of the orchestrator) and
``skill_projects.writes.card_note`` (the first line of the Projects card).
The caller passes the bound tenant of the run, never request input (R5).
A fault reads as off. A value other than empty on a box is OWNER-ONLY
(``work_plan.md`` §6 D4). Fence: ``tests/unit/test_seamless_tools.py``.
"""

from __future__ import annotations

from acb_common._log import get_logger

_log = get_logger(__name__)

#: The entry that opens every org.
ALL = "*"


def _entries(raw: object) -> frozenset[str]:
    """The entries of a comma list, each stripped and in lower case."""
    return frozenset(part.strip().lower() for part in str(raw or "").split(",") if part.strip())


def seamless_tools_on(organization_id: object) -> bool:
    """True when ``SEAMLESS_TOOLS_ORGS`` holds the org, or holds ``*``.

    It fails closed: an empty org, an empty list, an org that the list does
    not name and a fault in the settings read each give False."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    orgs = _orgs()
    return ALL in orgs or org in orgs


def seamless_tools_any() -> bool:
    """True when ``SEAMLESS_TOOLS_ORGS`` names any org (STL-2b). Only the warm-up
    of the pack costs reads it (``tool_packs.warm_pack_costs_when_on``). It
    grants no org anything: each turn asks :func:`seamless_tools_on` for its
    own bound tenant. A fault reads as off."""
    return bool(_orgs())


def _orgs() -> frozenset[str]:
    """The entries of ``SEAMLESS_TOOLS_ORGS``: the one read of the setting.
    Empty after a fault."""
    try:
        from acb_common import get_settings

        return _entries(getattr(get_settings(), "seamless_tools_orgs", ""))
    except Exception:  # never widen the tools after a fault
        _log.warning("seamless_tools.flag_read_failed")
        return frozenset()
