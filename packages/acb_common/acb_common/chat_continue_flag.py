"""The switch of "continue a held chat in a fresh chat" (``one_assistant_context.md`` §9).

``CHAT_CONTINUE_ORGS`` is a comma list of organization ids. ``*`` opens every
org. Empty opens none. The default is OFF. The reader runs on each call, so a
reload of the settings (SIGHUP) takes effect with no restart.

It lives in ``acb_common`` so one rule serves two services. The gateway route
``POST /chat/sessions/{id}/continue`` answers 404 while it reads off. The tool
layer (``acb_skills.egress``) sends the offer event of the pill only while it
reads on, so a chat of an org that is off draws no new element.

``CHAT_MOVE_ORGS`` (``chat_organization.md`` §7.4, CO-19a) has the same
grammar. It opens the move mode of the same route: the member moves a typed
message to a new chat, and the route carries nothing. ``move_allowed`` is its
one reader. ``CHAT_MOVE_OFFER_ORGS`` (CO-19b) turns on the offer line of a
new request, and ``move_offer_allowed`` is its one reader.

The org comes from the session or the run, never from request input (R5).
``NEW_CHAT_ITEMS_ORGS`` (``proactive_reach.md`` §19.2, NDG-1) shows the open
items of My Day in the empty state of a new chat, and
``new_chat_items_allowed`` is its one reader.

``MY_DAY_CHAT_ORGS`` (``chat_run_continuity.md`` §8, WAIT-1a) opens the chat
source of My Day for each listed org, and ``my_day_chat_allowed`` is its one
reader.

A fault reads as off.
"""

from __future__ import annotations

import functools


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def _listed(organization_id: str | None, field: str) -> bool:
    """True when the comma list in the setting *field* holds the org, or ``*``."""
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


def continue_allowed(organization_id: str | None) -> bool:
    """True when ``CHAT_CONTINUE_ORGS`` holds the org, or holds ``*``. Default OFF."""
    return _listed(organization_id, "chat_continue_orgs")


def move_allowed(organization_id: str | None) -> bool:
    """True when ``CHAT_MOVE_ORGS`` holds the org, or holds ``*``. Default OFF."""
    return _listed(organization_id, "chat_move_orgs")


def move_offer_allowed(organization_id: str | None) -> bool:
    """True when ``CHAT_MOVE_OFFER_ORGS`` holds the org, or holds ``*``. Default OFF.

    CO-19b (§7.4): the offer line of a new request. It reads its own list
    only. The caller also asks :func:`move_allowed`, because the line uses the
    move.
    """
    return _listed(organization_id, "chat_move_offer_orgs")


def new_chat_items_allowed(organization_id: str | None) -> bool:
    """True when ``NEW_CHAT_ITEMS_ORGS`` holds the org, or holds ``*``. Default OFF.

    NDG-1 (``proactive_reach.md`` §19.2): the empty state of a new chat lists
    the open items of the "Needs you" group of My Day. NDG-2: the ``chat``
    source of My Day also gives a question that got too old to answer.
    """
    return _listed(organization_id, "new_chat_items_orgs")


def my_day_chat_allowed(organization_id: str | None) -> bool:
    """True when ``MY_DAY_CHAT_ORGS`` holds the org, or holds ``*``. Default OFF.

    WAIT-1a (``chat_run_continuity.md`` §8): a chat question that waits on the
    member shows as a card of My Day. ``CHAT_DURABLE_ASKS`` must be on too, and
    ``MY_DAY_PROVIDERS`` must list ``chat``. Reach reads the same feed, so a
    member with Reach on can also get a WhatsApp message for the question.
    """
    return _listed(organization_id, "my_day_chat_orgs")
