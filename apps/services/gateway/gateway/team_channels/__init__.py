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
It makes no provider call.

FO-43b (task 5512, migration 649) adds three modules. ``policy`` is the ONE
writer of ``team_channel_policies``, with the checks of a save.
``group_read.bound_group_read`` is the ONE read of a bound group.
``flags.team_channels_allowed`` is the one reader of ``TEAM_CHANNELS_ORGS``.
The admin routes are in ``routes/admin/team_channel_policy.py``. This file
does not import the three modules, so an import of the package stays light.

CH-TEAM-1b (task 5124) adds four modules, and this file imports none of
them. ``read_scope.channel_read_scope`` is the ONE read rule of a channel
run. ``run_tools`` holds ``CHANNEL_RUN_TOOLS``, the filter of each row and
the run. ``send_check`` reads each typed reference again before a send.
``adapters`` is the registry, with no real adapter.

FO-43c (task 5513) adds ``handoff``, the hand-off of rule 3b, and
``run_tools.open_tag_run``, the tag rule of rule 7. This file imports
neither.

FO-43c-2a (task 6099, migration 725) adds ``acts``, the ONE writer of
``team_channel_acts``. ``acts.park_act`` parks a write that a tag asks for
as a My Day decision of the asker. ``run_tools.CHANNEL_WRITE_TOOLS`` is the
gated list of the write tools. This file imports neither.

TC-5a (task 6077) adds three modules, and this file imports none of them.
``insights`` is the one writer of ``team_channel_insights`` and the read of a
member. ``insight_batch`` is the read of the job, and ``insight_prompt`` holds
the prompt and the checks of the answer.

CH-TEAM-3a (task 6434) adds ``digest``, the body of a team digest. It reads
only inside a ``ChannelReadScope``, and this file does not import it.

Fences: ``tests/unit/test_team_channel_audience.py``,
``tests/unit/test_team_channel_policy_r8.py`` and
``tests/unit/test_team_channel_read_scope_r8.py`` (R8 and hermetic).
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
