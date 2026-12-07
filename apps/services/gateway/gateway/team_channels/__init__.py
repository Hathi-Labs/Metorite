"""Team channels: the record and the audience check (WS-47 CH-TEAM-1a, task 2442).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-1 and
``project-docs/specs/front_office_apps.md`` §2.7 rule 7. Migration 647
(``team_channels`` and ``team_channel_participants``).

A team channel is one record of one org: a WhatsApp group, an email list of
members, a Slack channel or a Teams channel. ``store`` is the ONE writer of
the two tables. ``audience`` maps each participant to a member at read time,
and it copies no link.

Each function runs in the caller's session. The caller opens it with
``acb_common.db.tenant_session``, so this package opens no connection (R5).
It makes no provider call. CH-TEAM-1b adds the run rules.

FO-43b (task 5512, migration 649) adds three modules. ``policy`` is the ONE
writer of ``team_channel_policies``, with the checks of a save.
``group_read.bound_group_read`` is the ONE read of a bound group.
``flags.team_channels_allowed`` is the one reader of ``TEAM_CHANNELS_ORGS``.
The admin routes are in ``routes/admin/team_channel_policy.py``. This file
does not import the three modules, so an import of the package stays light.

Fences: ``tests/unit/test_team_channel_audience.py`` and
``tests/unit/test_team_channel_policy_r8.py`` (R8 and hermetic).
"""

from gateway.team_channels.audience import ChannelAudience, Outsider, channel_audience
from gateway.team_channels.store import (
    ADDRESS_KINDS,
    CHANNEL_KINDS,
    ParticipantChange,
    TeamChannel,
    TeamChannelError,
    add_participant,
    normalise_address,
    remove_participant,
    resolve_channel,
)

__all__ = [
    "ADDRESS_KINDS",
    "CHANNEL_KINDS",
    "ChannelAudience",
    "Outsider",
    "ParticipantChange",
    "TeamChannel",
    "TeamChannelError",
    "add_participant",
    "channel_audience",
    "normalise_address",
    "remove_participant",
    "resolve_channel",
]
