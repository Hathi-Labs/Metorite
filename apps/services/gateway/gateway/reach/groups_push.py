"""The morning push of the WhatsApp groups, with counts only (TC-9d, task 6328).

Spec: ``project-docs/specs/team_chats.md`` §7.13.5, D-TCH-13. The member gets
ONE push in the morning: "Your groups yesterday", "84 messages in 5 groups, 3
open points". A tap opens the Daily brief on the tab Yesterday.

It has no plan step and no send step of its own. The plan step is
``due_push.plan_morning``, with the day start, the working day, the TTL and the
quiet mark of the summary of due tasks. The send step is
``push_channel.send_planned``, and its claim calls :func:`read_facts`.

**The counts only** (D-TCH-13). This module gets integers from
``team_channels.day_counts``. It never reads a message, a label, a name or a
group title, so it can put none in the push, in the outbox or in a log line.
D-TCH-10 keeps the insights out of this package, and that still holds.

**The gate.** ``push_channel.push_on()`` and
``team_channels.flags.team_chats_day_push_allowed`` (``TEAM_CHATS_DAY_PUSH_ORGS``,
default empty, and ``TEAM_CHATS_ORGS`` less ``TEAM_CHATS_OFF_ORGS``). The claim
asks the flag again, and it reads the reader list and the counts again.

Fences: ``tests/unit/test_team_chats_day_push_r8.py`` (a real Postgres, FORCE
RLS, two orgs, a frozen clock) and ``tests/unit/test_team_chats_structure.py``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from acb_common import get_logger
from acb_common.db import current_tenant

from gateway.reach import due_push, outbox, push_channel, push_message, settings
from gateway.team_channels import day_counts
from gateway.team_channels.flags import team_chats_day_push_allowed

_log = get_logger("reach.groups_push")

KIND = push_message.GROUPS_SUMMARY


async def _yesterday(db: Any, member: str, day: Any, today: date) -> day_counts.Counts | None:
    """The counts of the day before *today*, in the zone of the member. None
    when the member reads no group."""
    return await day_counts.read(
        db, member, day.at(today - timedelta(days=1), 0), day.at(today, 0))


async def _found(db: Any, slot: due_push.Slot, _now: datetime) -> bool:
    from gateway.reminders.loop import member_day

    try:
        counts = await _yesterday(
            db, slot.member, await member_day(db, slot.member), slot.local_date)
    except day_counts.TooSlow:
        # No push today. A retry would hold the loop again on each tick.
        _log.warning("reach.groups.too_slow")
        return False
    return counts is not None and counts.messages > 0


GROUPS = due_push.Morning(
    kind=KIND, word="groups", feature="feature:chat", found=_found,
    allowed=lambda org: team_chats_day_push_allowed(org), members=day_counts.readers)


async def plan_org(org: str, now: datetime,
                   stopping: Callable[[], bool] | None = None) -> Counter[str]:
    """Plan the push of each reader of *org* whose day just started. No network
    call, and it never raises."""
    return await due_push.plan_morning(GROUPS, org, now, stopping)


async def read_facts(db: Any, row: outbox.PushRow, now: datetime,
                     mine: settings.Settings = settings.DEFAULT) -> push_channel.Facts:
    """What the claim of ``push_channel._send_one`` reads for one row, on the
    claim's own session. The caller checked the age of the row and quiet hours."""
    from gateway.reminders.loop import member_day

    org = current_tenant()
    if not team_chats_day_push_allowed(org):
        return push_channel.Facts("flag_off")  # the switch stops a planned row too
    if row.local_date is None:
        return push_channel.Facts("bad_key")
    day = await member_day(db, row.member)
    if push_channel.too_late(KIND, settings.morning_start(mine, day, row.local_date), now):
        return push_channel.Facts("expired")
    try:
        counts = await _yesterday(db, row.member, day, row.local_date)
    except day_counts.TooSlow:
        return push_channel.Facts("too_slow")
    if counts is None:
        return push_channel.Facts("gone")  # no longer a reader of a group
    if not counts.messages:
        return push_channel.Facts("nothing_due")
    org_name, _hide = await push_channel.reader_of(db, row.member)
    return push_channel.Facts(None, message=push_message.build_groups(
        messages=counts.messages, groups=counts.groups, open_points=counts.open_points,
        org_name=org_name, org_id=str(org)))
