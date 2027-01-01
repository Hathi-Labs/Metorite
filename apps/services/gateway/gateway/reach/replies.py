"""LATER and FEWER as a reply to a nudge (WN-4 part B, task 7155).

Spec: ``project-docs/specs/proactive_reach.md`` §20.9. The two inbound paths call
:func:`act`: the bot of Metorite (``whatsapp_channel/inbound.py``) and the linked
number of a company (``whatsapp_channel/company.py``).

**Code reads the word, never a model, and only as a reply to a nudge.** The
message that the reply quotes must be a row of ``reach_outbox`` of that member in
that organization. With no such row, :func:`act` answers None, and the message
goes to the assistant as any other text.

* **LATER** moves each open card of the message to later today, with the writer of My
  Day (``shell/state.py``). It also sets ``remind_at``, and the loop then sends
  one more message (``loop._again_step``).
* **FEWER** stores ``feedback = not_here``. Nothing changes yet: three of them in
  30 days lower the kind, and RE-6 builds that count (owner, 2026-12-30).
* **A brief, or a message that the member asked for,** changes nothing. A brief
  names more items than it shows, so LATER would hide cards that nobody saw.

A repeat of one message is safe, but it would move the cards again. So the caller
checks first if it knows the message, and it records the message after the act.

Fence: ``tests/unit/test_reach_reply_words_r8.py`` (R8, two organizations).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger

from gateway.reach import flags, outbox, settings

_log = get_logger("reach.replies")

_WORDS = frozenset({"later", "fewer"})

REPLY_AGAIN = (
    "OK. It is back in My Day at {time}. I also send it here one more time then, if it is "
    "still open and your limit for the day allows it."
)
REPLY_MOVED = "OK. It is back in My Day at {time}. I do not send it here again."
REPLY_FEWER = "Noted. You want fewer messages like this one here."
REPLY_OPEN = "Open My Day to move or change these items: {url}/"


def word_of(body: Any) -> str | None:
    """``later`` or ``fewer`` when the WHOLE text is that word, in any case."""
    word = str(body or "").strip().casefold()
    return word if word in _WORDS else None


async def act(org: str, member: str, wa_id: str, word: str, quoted: str | None,
              now: datetime | None = None) -> str | None:
    """Do what *member* of *org* said on *wa_id* about the nudge *quoted*. Answers the reply,
    or None when *quoted* is no nudge of this member. Raises when the database
    fails, so the sender of the message tries again."""
    if not quoted or not flags.member_allowed(org, member):
        return None
    nudge = await outbox.nudge_of(org, member, quoted)
    if nudge is None:
        return None
    if nudge.kind != "interrupt":
        done, reply = "open", _open_reply()
    elif word == "fewer":
        await outbox.say_fewer(org, member, nudge.id)
        done, reply = "fewer", REPLY_FEWER
    else:
        # Its own task, because member_context binds a tenant and never releases it.
        done, reply = await asyncio.get_running_loop().create_task(
            _later(org, member, wa_id, nudge, now or datetime.now(UTC)), name="reach-later")
    _log.info("reach.reply", word=word, did=done, items=len(nudge.cards),
              organization_id=org)
    return reply


def _open_reply() -> str:
    from gateway.reach.loop import app_url

    return REPLY_OPEN.format(url=app_url().rstrip("/"))


async def _later(org: str, member: str, wa_id: str, nudge: outbox.Nudge,
                 now: datetime) -> tuple[str, str]:
    from gateway.reach import loop, requests
    from gateway.routes.shell import cache, feed, state

    items = []
    for card in nudge.cards:
        try:
            items.append(state.StateItem(signal_id=card["id"], kind=card["kind"],
                                         state_fp=card["fp"], action="snooze",
                                         until="later_today"))
        except (KeyError, TypeError, ValueError):
            continue  # a card of a kind that My Day no longer knows
    if not items:
        return "open", _open_reply()
    user = await loop.resolve(org, member)
    if user == "identity_failed":
        raise RuntimeError("reach.later: identity_failed")  # a short fault: try again
    if isinstance(user, str):
        return "open", _open_reply()  # no try can resolve this member here
    day = await state.snooze_day(user)
    until = state.snoozed_until("later_today", now, day)
    assert until is not None  # only ``on_change`` has no time
    if not await state.write_state(user, items, now, shown_at=nudge.sent_at):
        return "open", _open_reply()  # the member closed each item before
    await cache.bump_member(org, member)

    # One more message, on the day of the nudge only, and never in quiet hours.
    at: datetime | None = None
    today = nudge.sent_at >= day.day_start(now) and day.feed_day(until) == day.feed_day(now)
    if today and not nudge.again:
        mine = await settings.of(org, member)
        local = until.astimezone(day.tz)
        working = await feed._working_day(user, local.date())
        if (not settings.quiet_now(mine, day, until, working)
                and await requests.may_nudge_phone(org, member, wa_id)):
            at = until
    again = not nudge.again and await outbox.remind(org, member, nudge.id, at)
    words = _time_words(until, now, day.tz)
    if again and at is not None:
        return "again", REPLY_AGAIN.format(time=words)
    return "moved", REPLY_MOVED.format(time=words)


def _time_words(at: datetime, now: datetime, tz: Any) -> str:
    local = at.astimezone(tz)
    same = local.date() == now.astimezone(tz).date()
    return f"{local:%H:%M}" if same else f"{local:%H:%M} on {local:%A}"
