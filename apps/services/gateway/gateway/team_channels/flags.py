"""The switches of team channels (FO-43b, task 5512) and of team chats (TC-2a).

``TEAM_CHANNELS_ORGS`` is a comma list of organization ids. ``*`` opens every
org. Empty opens none, and that is the default. :func:`team_channels_allowed`
is the one reader. It reads the value on each call, so a reload of the
settings (SIGHUP, ``docs/flag_reload.md``) applies with no restart.

The flag gates the routes of ``routes/admin/team_channel_policy.py``. It
also gates the run path of each channel that is not a linked WhatsApp group
(:func:`channel_open`): ``run_tools.open_channel_run`` opens no run, and
``adapters.send_to_channel`` and the email adapter (``email_adapter.py``)
send nothing, while the flag does not hold the org. The gate of a group
write (``routes/admin/_common.assert_group_rule_gate``) reads a stored
policy whatever the flag says. A flip on a box is gate
``enforcement-flip``, after the owner approves it (D-CHT-6).

``TEAM_CHATS_ORGS`` (task 6036, ``project-docs/specs/team_chats.md`` §7) is a
second list of the same form. :func:`team_chats_allowed` is its one reader.
It opens the history of a group, and the flip is the owner's only
(``work_plan.md`` §6 D4).

``TEAM_CHATS_OFF_ORGS`` (TC-L8, task 6174) turns Team chats off for one company
while ``TEAM_CHATS_ORGS`` is ``*``. It wins over that list, also for Connect
WhatsApp, and :func:`team_chats_allowed` is its one reader too.

``TEAM_CHATS_CONNECT_ORGS`` (D272, TC-WA-1, ``team_chats.md`` §7.12.1) is a
third list of the same form. :func:`team_chats_connect_allowed` is its one
reader, and it also needs ``TEAM_CHATS_ORGS``. It gates Connect WhatsApp, its
routes and the door of the link service. The flip is the owner's only.

``TEAM_CHATS_VOICE_ORGS`` (TC-8b, task 6464, ``team_chats.md`` §7.11) is a
fourth list of the same form. :func:`team_chats_voice_allowed` is its one
reader, and it also needs the two lists above. It lets the gateway send the
voice notes of a linked group to the speech service. The flip is the owner's
only.

``TEAM_CHATS_FILES_ORGS`` (FILES-1a, task 6748, ``team_chats.md`` §7.15) is a
list of the same form. :func:`team_chats_files_allowed` is its one reader, and
it also needs the lists of Connect WhatsApp. It lets the gateway keep the
photos and the files of a linked group. The flip is the owner's only.

``TEAM_CHATS_DAY_PUSH_ORGS`` (TC-9d, D-TCH-13, §7.13.5) is one more list of the
same form. :func:`team_chats_day_push_allowed` is its one reader, and it also
needs ``TEAM_CHATS_ORGS``. It gates the morning push of the groups, which
reaches the phone of a person. The flip is the owner's only.

``TEAM_CHATS_REPLY_ORGS`` (FO-71b, task 6168, ``whatsapp_assistant_channel.md``
§19.3) lets Mira answer in a linked WhatsApp group when a person of the company
tags her. :func:`team_chats_reply_allowed` is its one reader, and it also needs
the lists of Connect WhatsApp. It needs no ``TEAM_CHANNELS_ORGS``. The flip is
the owner's only, because an answer reaches real people.

``WHATSAPP_TEAM_NUMBER_ORGS`` (WN-10, D286, ``team_chats.md`` §7.12.8) lets the
linked number of a company also write to its own team, and hear a linked member.
:func:`team_number_allowed` is its one reader, and it also needs the lists of
Connect WhatsApp. An admin must turn the number on too. The flip is the owner's
only.
"""

from __future__ import annotations


def _listed(setting: str, organization_id: str | None, *, on_fault: bool = False) -> bool:
    """True when the comma list *setting* holds the org, or holds ``*``.

    The org comes from the session, never from the request (R5). A fault
    gives *on_fault*, which must be the value that closes the feature.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), setting, "") or "")
    except Exception:
        return on_fault
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def team_channels_allowed(organization_id: str | None) -> bool:
    """True when ``TEAM_CHANNELS_ORGS`` opens the org."""
    return _listed("team_channels_orgs", organization_id)


def team_chats_allowed(organization_id: str | None) -> bool:
    """True when ``TEAM_CHATS_ORGS`` opens the org and ``TEAM_CHATS_OFF_ORGS``
    does not close it."""
    return _listed("team_chats_orgs", organization_id) and not _listed(
        "team_chats_off_orgs", organization_id, on_fault=True)


def team_chats_connect_allowed(organization_id: str | None) -> bool:
    """True when ``TEAM_CHATS_CONNECT_ORGS`` AND ``TEAM_CHATS_ORGS`` open the
    org. The door of the link service and the routes of Connect WhatsApp ask
    it (``team_chats.md`` §7.12.1)."""
    return _listed("team_chats_connect_orgs", organization_id) and team_chats_allowed(
        organization_id)


def team_chats_voice_allowed(organization_id: str | None) -> bool:
    """True when ``TEAM_CHATS_VOICE_ORGS`` opens the org, and Connect WhatsApp
    is open for it too (``team_chats.md`` §7.11 item 10)."""
    return _listed("team_chats_voice_orgs", organization_id) and team_chats_connect_allowed(
        organization_id)


def team_chats_files_allowed(organization_id: str | None) -> bool:
    """True when ``TEAM_CHATS_FILES_ORGS`` opens the org, and Connect WhatsApp
    is open for it too (``team_chats.md`` §7.15)."""
    return _listed("team_chats_files_orgs", organization_id) and team_chats_connect_allowed(
        organization_id)


def team_chats_reply_allowed(organization_id: str | None) -> bool:
    """True when ``TEAM_CHATS_REPLY_ORGS`` opens the org, and Connect WhatsApp
    is open for it too. Off, no tag of a group is stored (FO-71b)."""
    return _listed("team_chats_reply_orgs", organization_id) and team_chats_connect_allowed(
        organization_id)


def reply_flag_set() -> bool:
    """True when ``TEAM_CHATS_REPLY_ORGS`` names any org, so the loop has work."""
    try:
        from acb_common import get_settings

        return bool(str(getattr(get_settings(), "team_chats_reply_orgs", "") or "").strip())
    except Exception:  # no setting, no work
        return False


def team_number_allowed(organization_id: str | None) -> bool:
    """True when ``WHATSAPP_TEAM_NUMBER_ORGS`` opens the org, and Connect WhatsApp
    is open for it too (WN-10)."""
    return _listed("whatsapp_team_number_orgs", organization_id) and team_chats_connect_allowed(
        organization_id)


def team_number_orgs() -> frozenset[str]:
    """The org ids that the list names, for the sweep of the waiting messages.
    ``*`` names none."""
    from acb_common import get_settings

    raw = str(getattr(get_settings(), "whatsapp_team_number_orgs", "") or "")
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip()) - {"*"}


def channel_open(organization_id: str | None, linked: bool) -> bool:
    """True when the org may run and send in this channel. A linked WhatsApp group
    asks ``TEAM_CHATS_REPLY_ORGS``, and each other channel asks
    ``TEAM_CHANNELS_ORGS`` (FO-71b)."""
    return (team_chats_reply_allowed if linked else team_channels_allowed)(organization_id)


def acts_allowed(organization_id: str | None) -> bool:
    """True when some channel of the org may be open. A park asks ``channel_open``
    for its own channel too, and the settle does so in its SQL (FO-76)."""
    return channel_open(organization_id, True) or channel_open(organization_id, False)


def team_chats_day_push_allowed(organization_id: str | None) -> bool:
    """True when ``TEAM_CHATS_DAY_PUSH_ORGS`` AND ``TEAM_CHATS_ORGS`` open the
    org. The plan and the claim of the morning push ask it."""
    return _listed("team_chats_day_push_orgs", organization_id) and team_chats_allowed(
        organization_id)
