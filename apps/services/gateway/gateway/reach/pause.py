"""The pause of Reach (NDG-6, task 7008).

Spec: ``project-docs/specs/proactive_reach.md`` §19.4. Decisions D177.5 and D276.

A member pauses the nudges for 30 minutes, 1 hour, 2 hours or until 09:00
tomorrow in the member's own zone. The server computes the end and caps it
(:data:`MAX_PAUSE`), so no pause lasts forever. The key is ``reach_prefs.paused_until``
(``reach/prefs.py``).

**What a pause holds.** Each push that Reach decides to send: an interrupt and
the two morning summaries on web push, and the brief and the interrupts on
WhatsApp.

**What still comes.** The member's own reminders (``push_message.KINDS``), the
"Notify me" push of an email rule (``mail_push.is_mail``) and each "Tell me on
WhatsApp" request. The member asked for those (:func:`holds`).

**Web push.** The claim of a push row reads the pause (``push_channel``). A
paused row stays ``planned`` with the reason ``paused``, and its ``not_before``
is the end of the pause. So no send step takes it, and it takes no place in a
batch. The claim and :func:`store_pause` take one lock of the member, so a resume
never misses a row.

**The batch.** The first paused row that comes due calls :func:`end_batch`. It
reads each held row again, closes them all with the reason ``batched``, and plans
ONE row of the kind ``interrupt`` with a key that starts ``pause:``. The push
says how many things need the member, and it opens My Day (D276). An item that
closed during the pause does not count. A held morning summary is no item, and
alone it gives a push with no count. A batch with nothing left sends nothing, and
so does one that comes due more than the TTL of an interrupt after the pause.
The batch takes the interrupt cap and quiet hours, as each interrupt does. So
the pause adds no second budget.

**WhatsApp.** The pass plans and logs nothing for a held card
(``loop.member_pass``). So the first pass after the pause sends them in one
message, inside the cap. The rules of the 24-hour window still bind: while it is
closed, a message without a template waits until the member writes. The brief can
use its template only in the first 3 hours of the day, so a pause that ends later
leaves that brief waiting too.

**The gate.** ``REACH_PAUSE_ORGS`` (:func:`allowed`), default empty. With it off,
no read runs, and a stored pause holds nothing. Rows that a pause held before
the flip keep its end, and they go as one batch then.

The org is the bound tenant and the member comes from the session or the row,
never from request input (R5). Fence: ``tests/unit/test_reach_pause_r8.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from acb_common import get_logger
from acb_common.db import current_tenant, tenant_session

from gateway.reach import flags, outbox, prefs, push_message

_log = get_logger("reach.pause")

KEY = "paused_until"
#: The longest pause. The server holds it, also for a stored value. From
#: :data:`NIGHT_ENDS_HOUR` to 09:00 the next day is 28 hours, and 29 in the night
#: when the clocks go back. With less, "until 09:00 tomorrow" ends before 09:00.
MAX_PAUSE = timedelta(hours=29)
#: The hour of "until tomorrow", in the zone of the member.
MORNING_HOUR = 9
#: Before this hour, "tomorrow" is the morning that comes next. At 00:30 the
#: morning after that is more than a day away.
NIGHT_ENDS_HOUR = 5
TOMORROW = "tomorrow"
SPANS: dict[str, timedelta] = {
    "30m": timedelta(minutes=30), "1h": timedelta(hours=1), "2h": timedelta(hours=2),
}
#: The lengths that a member may choose, in the order of the menu.
LENGTHS: tuple[str, ...] = (*SPANS, TOMORROW)
#: The key prefix of the push that ends a pause.
KEY_PREFIX = "pause:"


def allowed(organization_id: str | None) -> bool:
    """True when ``REACH_PAUSE_ORGS`` holds the org, or holds ``*``."""
    return flags.pause_allowed(organization_id)


def end_of(length: str, now: datetime, zone: ZoneInfo) -> datetime:
    """The end of a pause of *length* that starts *now*, in UTC. An unknown
    length raises KeyError."""
    if length != TOMORROW:
        return (now + SPANS[length]).astimezone(UTC)
    local = now.astimezone(zone)
    days = 0 if local.hour < NIGHT_ENDS_HOUR else 1
    end = datetime.combine(local.date() + timedelta(days=days), datetime.min.time(),
                           tzinfo=zone).replace(hour=MORNING_HOUR)
    return min(end.astimezone(UTC), (now + MAX_PAUSE).astimezone(UTC))


def active_until(stored: Mapping[str, Any], now: datetime) -> datetime | None:
    """The end of the pause that runs at *now*, or None. A value that is no
    time with an offset reads as no pause. One past the cap ends at the cap."""
    raw = stored.get(KEY)
    if not isinstance(raw, str):
        return None
    try:
        end = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if end.tzinfo is None or end <= now:
        return None
    return min(end, now + MAX_PAUSE).astimezone(UTC)


async def paused_until(db: Any, member: str, now: datetime) -> datetime | None:
    """The end of the pause of *member* in the bound tenant, or None. With the
    flag off it reads nothing. A read error raises."""
    if not allowed(current_tenant()):
        return None
    return active_until(await prefs.read(db, member), now)


async def paused(org: str, member: str, now: datetime) -> bool:
    """True while a pause of *member* runs, for the WhatsApp pass."""
    if not allowed(org):
        return False
    async with tenant_session(org) as db:
        return active_until(await prefs.read(db, member), now) is not None


def holds(kind: str, key: str) -> bool:
    """True when a pause holds the push row of *kind* and *key*. The member
    asked for a reminder, for a "Notify me" push and for the alert before each
    block, so those go."""
    from gateway.reach.card_push import is_ask
    from gateway.reach.mail_push import is_mail

    if is_mail(key) or is_ask(key):
        return False
    return kind == push_message.INTERRUPT or kind in push_message.SUMMARIES


async def store_pause(org: str, member: str, length: str | None, now: datetime) -> datetime | None:
    """Start a pause of *length*, or end it when *length* is None. Answers the
    end, or None. *org* and *member* come from the session.

    The held rows move with it: a longer pause holds them longer, and a
    resume makes them due now. So the next send step sends the batch."""
    async with tenant_session(org) as db:
        await outbox.lock_member(db, member)
        end = None
        if length is not None:
            from gateway.reminders.loop import member_day

            end = end_of(length, now, (await member_day(db, member)).tz)
        await prefs.write(db, member, {KEY: end.isoformat() if end else None})
        await outbox.move_held(db, member, end)
    _log.info("reach.pause.set", length=length or "resume")
    return end


async def read_pause(org: str, member: str, now: datetime) -> tuple[datetime | None, ZoneInfo]:
    """The end of the pause that runs, and the zone of the member."""
    from gateway.reminders.loop import member_day

    async with tenant_session(org) as db:
        end = active_until(await prefs.read(db, member), now)
        return end, (await member_day(db, member)).tz


# ── The batch ───────────────────────────────────────────────────────────────


def is_batch(key: str) -> bool:
    """True for the outbox key of the push that ends a pause."""
    return key.startswith(KEY_PREFIX)


def _items(row: outbox.PushRow, cards: dict[str, Any] | None = None) -> int:
    """How many things *row* stands for. A summary is none. A batch that a second
    pause held is the count in its key."""
    if is_batch(row.key):
        return _count(row.key) or 0
    if row.kind != push_message.INTERRUPT:
        return 0
    # A card row that an earlier claim joined holds several items (NDG-5), and some
    # of them can be closed now.
    ids = set(row.signal_ids)
    if cards is not None:
        ids &= {str(c["signal_id"]) for c in cards.values()}
    return max(1, len(ids))


def _count(key: str) -> int | None:
    """The count in ``pause:<count>:<id>``, or None for a key that is not one."""
    parts = key.split(":")
    return int(parts[1]) if len(parts) == 3 and parts[1].isdigit() else None


async def _waits(db: Any, row: outbox.PushRow, now: datetime,
                 cards: dict[str, Any] | None = None) -> bool:
    """True when the item of *row* still waits for the member. A read that fails
    runs in a savepoint, so it stops only itself: an interrupt then counts, and a
    summary does not."""
    from gateway.reach import push_channel

    try:
        async with db.begin_nested():
            return (await push_channel.read_item(db, row, now, cards)).skip is None
    except Exception as exc:
        _log.warning("reach.pause.read_failed", kind=row.kind, error=type(exc).__name__)
        return row.kind == push_message.INTERRUPT


async def end_batch(org: str, outbox_id: str, now: datetime,
                    cards: dict[str, Any] | None = None) -> str | None:
    """Turn the held rows of the member of *outbox_id* into ONE planned push.
    Answers its id, or None when there is nothing to send. *cards* is the feed of
    the member now, for the card rows (``card_push.look``).

    One transaction under the lock of the member. A second worker then finds
    no held row. One item whose read fails never stops the others
    (:func:`_waits`)."""
    async with tenant_session(org) as db:
        member = await outbox.held_member(db, outbox_id)
        if member is None:
            return None
        await outbox.lock_member(db, member)
        end = await paused_until(db, member, now)
        if end is not None:  # a new pause began after the row came due
            await outbox.move_held(db, member, end)
            return None
        rows = await outbox.held_pushes(db, member)
        if cards:
            from gateway.reach.card_push import unmailed

            cards = await unmailed(db, member, cards)
        ttl = push_message.ttl_of(push_message.INTERRUPT)
        live = [r for r in rows if r.age_s <= ttl and await _waits(db, r, now, cards)]
        await outbox.close_held(db, [r.id for r in rows])
        if not live:
            return None
        items = sum(_items(r, cards) for r in live)
        from gateway.reminders.loop import member_day

        day = await member_day(db, member)
        planned = await outbox.plan_push(
            db, member, kind=push_message.INTERRUPT,
            signal_ids=[s for r in live for s in r.signal_ids],
            key=f"{KEY_PREFIX}{items}:{rows[0].id}", body=push_message.INTERRUPT,
            local_date=day.feed_day(now))
    _log.info("reach.pause.batch", held=len(rows), live=len(live))
    return planned


async def read_facts(db: Any, row: outbox.PushRow) -> Any:
    """The claim read of the batch push. The caller checked the age, the
    pause, quiet hours and the cap. The key holds the count."""
    from gateway.reach.push_channel import Facts, reader_of

    items = _count(row.key)
    if items is None:
        return Facts("bad_key")
    org_name, _hide = await reader_of(db, row.member)
    return Facts(None, message=push_message.build_batch(
        items=items, org_name=org_name, org_id=current_tenant()))
