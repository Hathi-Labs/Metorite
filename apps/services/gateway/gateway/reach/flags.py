"""The switches of Reach (WS-59 RE-1a, ``proactive_reach.md``).

This module is the ONE reader of the ``REACH_*`` settings, and of
``DUE_PUSH_ORGS``.

* ``REACH_ENABLED`` — the switch of the loop and the routes, default OFF.
* ``REACH_ORGS`` — the organization ids that may reach, or ``*`` for each org
  (WN-1). Empty allows none. ``REACH_MEMBERS`` still names each person.
* ``REACH_MEMBERS`` — the demo allowlist of member emails. Empty allows
  nobody, and there is no ``*``.
* ``REACH_LINK_ORGS`` — the organization ids whose messages link each item
  (WN-4, §9.4), or ``*`` for each org. Empty keeps the text without them.
* ``REACH_DAILY_CAP`` — the most interrupts for one member in one local day.
* ``REACH_BRIEF_TEMPLATE`` — an approved Meta template for a brief outside
  the 24-hour window. Empty sends no template.
* ``REACH_NEEDS_YOU_TEMPLATE`` — an approved Meta template for an interrupt
  outside the window (RE-2a). Empty holds the interrupt until the window
  opens.
* ``REACH_TEMPLATE_LANGUAGE`` — the language code of both templates.
* ``DUE_PUSH_ORGS`` — the organization ids that get the morning summary of
  due tasks (RX-5, ``calendar_events_reminders.md`` §5.11), or ``*`` for each
  org. Empty allows none. No ``REACH_*`` switch gates it, because the summary
  goes by web push and never on WhatsApp.

* ``REACH_PAUSE_ORGS`` — the organization ids whose members can pause Reach
  (NDG-6, ``proactive_reach.md`` §19.4), or ``*`` for each org. Empty allows
  none. No other ``REACH_*`` switch gates it, because a pause also holds a web
  push.
* ``REACH_CARD_PUSH_ORGS`` — the organization ids whose interrupt cards send a
  web push (NDG-5, ``proactive_reach.md`` §19.1), or ``*`` for each org. Empty
  allows none. No other ``REACH_*`` switch gates it, because it sends nothing on
  WhatsApp.
* ``REACH_SETTINGS_ORGS`` — the organization ids whose members can change how
  Reach reaches them (WN-2, §20.4), or ``*`` for each org. Empty allows none.
  A stored setting binds without it.

The organization and the member always come from a session or from the loop's
own list, never from request input (R5, R11).
"""

from __future__ import annotations

import functools

from acb_common import get_settings


@functools.lru_cache(maxsize=16)
def _parse(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def due_push_orgs() -> frozenset[str]:
    """The organization ids in ``DUE_PUSH_ORGS``. ``*`` stays in the set, and
    :func:`due_push_allowed` reads it as every org."""
    return _parse(str(getattr(get_settings(), "due_push_orgs", "") or ""))


def due_push_allowed(organization_id: str | None) -> bool:
    """True when ``DUE_PUSH_ORGS`` holds the org, or holds ``*``. Default OFF,
    and no org answers False. The org comes from the loop, never from input."""
    if not organization_id:
        return False
    listed = due_push_orgs()
    return "*" in listed or str(organization_id).strip().lower() in listed


def pause_allowed(organization_id: str | None) -> bool:
    """True when ``REACH_PAUSE_ORGS`` holds the org, or holds ``*``. Default OFF,
    and no org answers False. The org comes from the session or the loop."""
    if not organization_id:
        return False
    listed = _parse(str(getattr(get_settings(), "reach_pause_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def card_push_orgs() -> frozenset[str]:
    """The organization ids in ``REACH_CARD_PUSH_ORGS``. ``*`` stays in the set."""
    return _parse(str(getattr(get_settings(), "reach_card_push_orgs", "") or ""))


def card_push_allowed(organization_id: str | None) -> bool:
    """True when ``REACH_CARD_PUSH_ORGS`` holds the org, or holds ``*``. Default
    OFF, and no org answers False. The org comes from the session or the loop."""
    if not organization_id:
        return False
    listed = card_push_orgs()
    return "*" in listed or str(organization_id).strip().lower() in listed


def settings_allowed(organization_id: str | None) -> bool:
    """True when ``REACH_SETTINGS_ORGS`` holds the org, or holds ``*``. Default
    OFF, and no org answers False. It gates the change of a setting and the "seen"
    rule. A stored setting binds without it (``reach/settings.py``)."""
    if not organization_id:
        return False
    listed = _parse(str(getattr(get_settings(), "reach_settings_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def enabled() -> bool:
    """True when ``REACH_ENABLED`` is on. Default OFF."""
    return get_settings().reach_enabled is True


def orgs() -> frozenset[str]:
    """The organization ids that ``REACH_ORGS`` names. :func:`each_org` reads the ``*``."""
    return frozenset(o for o in _parse(str(get_settings().reach_orgs or "")) if o != "*")


def each_org() -> bool:
    """True when ``REACH_ORGS`` holds ``*``. The loop then reaches each listed
    member in the member's own org, and it needs no list of orgs."""
    return "*" in _parse(str(get_settings().reach_orgs or ""))


def members() -> frozenset[str]:
    """The member emails of the demo allowlist, in lower case."""
    return frozenset(m for m in _parse(str(get_settings().reach_members or "")) if m != "*")


def org_allowed(organization_id: str | None) -> bool:
    """True when the switch is on AND the list holds the organization or ``*``."""
    if not enabled() or not organization_id:
        return False
    return each_org() or str(organization_id).strip().lower() in orgs()


def member_allowed(organization_id: str | None, email: str | None) -> bool:
    """True when the org may reach AND the member is on the allowlist."""
    if not org_allowed(organization_id) or not email:
        return False
    return email.strip().lower() in members()


def links_allowed(organization_id: str | None) -> bool:
    """True when ``REACH_LINK_ORGS`` holds the org, or holds ``*``. Default OFF
    (WN-4). It changes the text of a message only. ``REACH_ORGS`` still decides
    who gets one."""
    if not organization_id:
        return False
    listed = _parse(str(getattr(get_settings(), "reach_link_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def link_org(organization_id: str) -> str:
    """The org that ``plan`` writes in the link of each item, or an empty
    string, which keeps the message without those links."""
    return organization_id if links_allowed(organization_id) else ""


def daily_cap() -> int:
    """The interrupt cap of one member and one local day. Never below 0."""
    try:
        return max(0, int(get_settings().reach_daily_cap))
    except (TypeError, ValueError):
        return 0


def brief_template() -> str | None:
    """The approved template name for a brief, or None."""
    value = str(get_settings().reach_brief_template or "").strip()
    return value or None


def needs_you_template() -> str | None:
    """The approved template name for an interrupt, or None (RE-2a)."""
    value = str(get_settings().reach_needs_you_template or "").strip()
    return value or None


def template_language() -> str:
    """The language code of the templates. Default ``en``."""
    return str(get_settings().reach_template_language or "").strip() or "en"
