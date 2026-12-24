"""The flag of the wait share in the program strip (WS-MCP AMR-16, task 4299,
``software_factory.md`` §5.1).

``WAIT_SHARE_ORGS`` adds the key ``wait_share`` to the summary read and to the
tree read of the Agents map (``detail=summary`` and ``detail=tree``). Off, the
key is not in the answer, so nothing changes for anyone. It opens no data of
its own: the read still needs ``AGENTS_VIEW_ORGS``, ``AGENT_MAP_ORGS`` and
``AGENT_LENSES_ORGS``, and it counts only the runs of the ONE ``seen`` text.
"""

from __future__ import annotations

from acb_common import get_settings


def wait_share_allowed(organization_id: str | None) -> bool:
    """True when ``WAIT_SHARE_ORGS`` holds the org, or holds ``*``. Default OFF.

    The one reader of the flag. The org comes from the session, never from
    request input (R5). It reads ``get_settings()`` on each call, so a flag
    reload applies a change with no restart (``docs/flag_reload.md``).
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "wait_share_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed
