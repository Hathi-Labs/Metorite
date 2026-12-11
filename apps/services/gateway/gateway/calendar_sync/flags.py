"""The flags of the calendar sync (WS-CAL CE-10, CE-11).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8 and §9.

``CALENDAR_SYNC_READ`` and ``CALENDAR_SYNC_WRITE`` hold org ids with a comma
between them, or ``*``. Empty means OFF. ``CALENDAR_SYNC_MEMBERS`` narrows both
to listed member addresses, for the test phase while the OAuth apps are in
Testing. An empty member list adds no limit.

This is the ONE reader of the three settings. The loop, the engine and the
routes ask here. A flag-off org opens no session and sends no request.
"""

from __future__ import annotations

import functools

from acb_common import get_settings

ALL_ORGS = "*"


@functools.lru_cache(maxsize=32)
def _parse(raw: str) -> frozenset[str]:
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def _named(raw: object, org: str | None) -> bool:
    if not org:
        return False  # no organization is false, also with `*`
    names = _parse(str(raw or ""))
    return ALL_ORGS in names or str(org).strip().lower() in names


def _member_ok(member: str | None) -> bool:
    members = _parse(str(get_settings().calendar_sync_members or ""))
    if not members:
        return True
    return (member or "").strip().lower() in members


def read_named() -> bool:
    """True when ``CALENDAR_SYNC_READ`` names any org. The loop starts on it."""
    return bool(_parse(str(get_settings().calendar_sync_read or "")))


def read_allowed(org: str | None, member: str | None = None) -> bool:
    """True when the read sync may run for the org, and for the member if given."""
    return _named(get_settings().calendar_sync_read, org) and (
        member is None or _member_ok(member))


def write_allowed(org: str | None, member: str | None = None) -> bool:
    """True when the write-out may run (CE-11, CE-13). Read must be on too."""
    return (read_allowed(org, member)
            and _named(get_settings().calendar_sync_write, org)
            and (member is None or _member_ok(member)))


def rsvp_allowed(org: str | None, member: str | None = None) -> bool:
    """True when ``CALENDAR_RSVP_ORGS`` names the org (CE-19) and the read sync
    runs for the member. Off, no answer button shows and no reply is sent: a
    reply reaches a real person. It does not need ``CALENDAR_SYNC_WRITE``."""
    return (_named(get_settings().calendar_rsvp_orgs, org)
            and read_allowed(org, member))


def send_invites_allowed(org: str | None, member: str | None = None) -> bool:
    """True when ``CALENDAR_SEND_INVITES_ORGS`` names the org (MEET-1, §8.5)
    and the read sync runs for the member, because only the read flag gives a
    connection. Off, no guest, account or call is taken, no invite goes, and
    the Google connect asks no new scope: an invite reaches a real person. It
    does not need ``CALENDAR_SYNC_WRITE``, which writes task blocks."""
    return (_named(get_settings().calendar_send_invites_orgs, org)
            and read_allowed(org, member))


def multi_account_allowed(org: str | None, member: str | None = None) -> bool:
    """True when ``CALENDAR_MULTI_ACCOUNT_ORGS`` names the org (CE-10i-2,
    D267) and the read sync runs for the member. Off, a consent for a second
    account of a provider replaces the first one, as before. A flip off keeps
    every account that is connected: the loop and the disconnect go by id."""
    return (_named(get_settings().calendar_multi_account_orgs, org)
            and read_allowed(org, member))


def invites_allowed(org: str | None) -> bool:
    """True when ``CALENDAR_INVITES_ORGS`` names the org (CE-16, CE-17).

    Off, no mailed invite is read or shown, and no UID match runs. It does not
    depend on the sync flags: an invite needs no synced calendar."""
    return _named(get_settings().calendar_invites_orgs, org)


def mail_rsvp_allowed(org: str | None, member: str | None = None) -> bool:
    """True when a mailed invite may be answered by mail (CE-19b). It needs
    ``CALENDAR_RSVP_ORGS`` and ``CALENDAR_INVITES_ORGS``, and no synced
    calendar. Off, no reply is sent: a reply reaches a real person."""
    return (_named(get_settings().calendar_rsvp_orgs, org)
            and invites_allowed(org)
            and (member is None or _member_ok(member)))
