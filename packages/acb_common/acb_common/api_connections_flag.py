"""The switches of API connections (``api_connections.md`` §2.4 and §4,
API-1, API-4, D-API-8).

``API_CONNECTIONS_ORGS`` is a comma list of organization ids. ``*`` opens
every org. Empty opens none, and that is the default. The reader runs on each
call, so a reload of the settings (SIGHUP) takes effect with no restart.

API-1 declares the switch. The gateway routes (API-3) and the connect flow
(API-2) read it. The template grammar does not need it, because a template
does no I/O. Production holds ``*`` (owner, 2026-12-01).

``API_CHAT_ORGS`` (API-4) has the same grammar. It opens the shared API tools
of the chat. The attach step of the chat needs BOTH switches, because
``API_CONNECTIONS_ORGS=*`` alone cannot keep the chat tools dark. A value
other than empty on a box is an ``enforcement-flip``.

``API_DISCOVERY_ORGS`` (API-8a, §2.14) has the same grammar. It opens the
connect route of an org template, and the loader reads an org row only while
it holds the org. It is empty by default, and its flip is owner-only.

``API_RECONNECT_ORGS`` (FLOW-4, §2.11) has the same grammar. With it, a
reconnect of Zoho Books takes the organization of the row with no pick, and
it keeps the grant of the row. FLOW-5: the chat also gives an admin the link
that opens the connect dialog. FLOW-6: the bell of an admin holds one item for
each connection that needs an act. ``API_CONNECTIONS_ORGS=*`` alone cannot keep
that change dark. It is empty by default, and a flip is ``enforcement-flip``.

``SANDBOX_DOOR_API_ORGS`` (SBX-2d, ``agent_sandbox.md`` §12.2) has the same
grammar. It opens the one API read of the sandbox door,
``POST /connections/api/{name}/read``. The door also needs
``SANDBOX_DOOR_ORGS``, because ``API_CONNECTIONS_ORGS=*`` alone cannot keep
that read dark. It is empty by default, and a flip is ``enforcement-flip``.

The org comes from the session or the run, never from request input (R5). A
fault reads as off.
"""

from __future__ import annotations

import functools


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def _listed(field: str, organization_id: str | None) -> bool:
    """True when the setting *field* holds the org, or holds ``*``. A fault
    reads as off."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), field, "") or "")
    except Exception:
        return False
    listed = _parse_orgs(raw)
    return "*" in listed or org in listed


def api_connections_allowed(organization_id: str | None) -> bool:
    """True when ``API_CONNECTIONS_ORGS`` holds the org, or holds ``*``.
    Default OFF."""
    return _listed("api_connections_orgs", organization_id)


def api_chat_allowed(organization_id: str | None) -> bool:
    """True when ``API_CHAT_ORGS`` holds the org, or holds ``*`` (API-4).
    Default OFF. It reads this one switch only. The attach step of the chat
    asks :func:`api_connections_allowed` too."""
    return _listed("api_chat_orgs", organization_id)


def api_discovery_allowed(organization_id: str | None) -> bool:
    """True when ``API_DISCOVERY_ORGS`` holds the org, or holds ``*``
    (API-8a, §2.14). Default OFF. The connect route of an org template asks
    :func:`api_connections_allowed` too. The loader and ``closed_list`` read
    an org row only while this answers True, so a False is the kill switch."""
    return _listed("api_discovery_orgs", organization_id)


def api_reconnect_allowed(organization_id: str | None) -> bool:
    """True when ``API_RECONNECT_ORGS`` holds the org, or holds ``*``
    (FLOW-4, §2.11). Default OFF. The routes of the connect flow ask
    :func:`api_connections_allowed` first."""
    return _listed("api_reconnect_orgs", organization_id)


def sandbox_door_api_allowed(organization_id: str | None) -> bool:
    """True when ``SANDBOX_DOOR_API_ORGS`` holds the org, or holds ``*``
    (SBX-2d). Default OFF. It reads this one switch only. The door gate of
    ``acb_auth.deps`` reads it for the org of the capability row, after
    ``SANDBOX_DOOR_ORGS`` admitted that org."""
    return _listed("sandbox_door_api_orgs", organization_id)


def sandbox_door_api_on() -> bool:
    """True when ``SANDBOX_DOOR_API_ORGS`` lists any org, or ``*`` (SBX-2d).
    The body cap of the sandbox door reads it before any org is known, so a
    door with the switch empty answers the 404 of the gate for any body. A
    fault reads as off."""
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "sandbox_door_api_orgs", "") or "")
    except Exception:
        return False
    return bool(_parse_orgs(raw))


__all__ = ["api_chat_allowed", "api_connections_allowed", "api_discovery_allowed",
           "api_reconnect_allowed", "sandbox_door_api_allowed", "sandbox_door_api_on"]
