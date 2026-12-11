"""The switch of "start an agent from the chat" (``metorite_forge.md`` §11.5,
FORGE-W4).

``AGENT_CHAT_START_ORGS`` is a comma list of organization ids. ``*`` opens
every org. Empty opens none. The default is OFF. :func:`agent_chat_start_on`
is THE one reader. It reads the settings on each call, so a reload of the
settings (SIGHUP) takes effect with no restart.

Three callers: ``skill_projects.agent_starts`` (each tool),
``acb_skills.tool_packs.hidden_packs`` (the pack of the tools) and
``orchestrator._tool_injection`` (the tools of the Projects agent). Each passes
the bound tenant of the run, never request input (R5). A fault reads as off. A
value other than empty on a box is gate ``enforcement-flip`` (``work_plan.md``
§6). Fences: ``tests/unit/test_start_agent_tool.py``,
``tests/unit/test_agents_pack_off.py`` and ``tests/unit/test_flag_reload.py``.
"""

from __future__ import annotations

from acb_common._log import get_logger

_log = get_logger(__name__)

#: The entry that opens every org.
ALL = "*"


def agent_chat_start_on(organization_id: object) -> bool:
    """True when ``AGENT_CHAT_START_ORGS`` holds the org, or holds ``*``.

    It fails closed: an empty org, an empty list, an org that the list does
    not name and a fault in the settings read each give False."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "agent_chat_start_orgs", "") or "")
    except Exception:  # never open a tool after a fault
        _log.warning("agent_chat_start.flag_read_failed")
        return False
    listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return ALL in listed or org in listed
