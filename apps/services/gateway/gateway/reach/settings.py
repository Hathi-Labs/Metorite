"""The settings of one member for Reach (WS-59 WN-2, task 7153).

Spec: ``project-docs/specs/proactive_reach.md`` §20.4 and §14. The store is
``user_settings.reach_prefs``, and ``reach/prefs.py`` is its one reader and
writer. This module gives the keys their meaning. The pause is one more key of
the same column, and ``reach/pause.py`` owns it.

========== ================================== ==============================
Key        Value                              Null reads as
========== ================================== ==============================
channels   ``{group: whatsapp|app|both|none}`` each channel by its own rules
cap        0 to 6 interrupts a day (D103.3)   ``REACH_DAILY_CAP``
quiet      ``{"from": "HH:MM", "to": ...}``   outside the member's day hours
brief      false ends the morning summary     on
brief_at   ``"HH:MM"``                        the start of the member's day
hide       true hides the details             off
========== ================================== ==============================

**A null changes nothing.** So a company with no stored setting works as before,
and ``REACH_SETTINGS_ORGS`` gates the WRITE, the read of the pane and the "seen"
rule. A stored setting binds after a flip back too. A rollback must never put a
subject line on a phone whose owner hid it.

**WhatsApp stays off without a yes** (WN-1). ``channels`` never gives consent. It
only takes a channel away.

**The morning brief** follows its own switch. A group on "app" stays in it, and a
group on "none" leaves it (WN-11). So a member who moves a group to the app keeps
the same brief.

**The app** means a web push. My Day and the bell always show the item, so "none"
loses nothing.

**What the settings do not bind.** The reminders that the member set, and a
message that the member asks for now ("Tell me on WhatsApp"). Such a message keeps
its text with the details hidden, because the member chose its words. Quiet hours
and the limit do not bind it either, as before (§11.3).

**The limit counts each channel alone**, as the caps did before. With 0, no
interrupt goes, and the urgent allowance of a rule ends too.

**A read that fails raises.** The caller sends nothing then, and the next tick
tries again. Fence: ``tests/unit/test_reach_settings_r8.py`` and
``tests/unit/test_reach_settings.py``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from acb_common.db import tenant_session

from gateway.reach import classes, outbox, prefs

#: The most interrupts a day that a member may choose (D103.3).
MAX_CAP = 6

#: The seven groups of kinds that a member sees, and the kinds of each. Every
#: kind of ``classes.REACH_CLASS`` that may reach has exactly one group, except
#: the kinds of :data:`UNGROUPED`. Fence: ``test_reach_settings.py``.
GROUPS: dict[str, tuple[str, ...]] = {
    "email": ("needs_reply", "no_answer", "promise_due", "email_notify"),
    "tasks": ("notification", "overdue", "due_today", "unblocked", "waiting_quiet",
              "stale_next", "absent_on_due", "colleague_out", "timer_soon"),
    "calendar": ("block_soon", "block_overlap", "day_overbooked", "no_plan_yet"),
    "approvals": ("approval", "decision"),
    "agents": ("agent_asks", "agent_questions", "idle_work"),
    "crm": ("crm_followup_due", "deal_quiet", "deals_waiting", "lead_replied",
            "deal_stage_changed", "deal_close_passed", "form_record",
            "crm_open_questions"),
    "knowledge": ("kb_gap", "doc_needs_review", "doc_shared_with_me",
                  "source_sync_failed"),
    # An admin or an owner gets these. None interrupts, and the brief names them.
    "connections": ("connection_ask", "connection_broken", "server_down",
                    "provider_alert"),
}
#: The kinds that the member asked for one by one, so no group turns them off.
UNGROUPED = frozenset({"notify_me", *classes.NOT_ON_WHATSAPP})
GROUP_OF: dict[str, str] = {k: g for g, kinds in GROUPS.items() for k in kinds}

CHANNELS = ("whatsapp", "app", "both", "none")
KEYS = ("channels", "cap", "quiet", "brief", "brief_at", "hide")

_CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def clock(value: Any) -> time | None:
    """The time of ``"HH:MM"``, or None for any other value."""
    if not isinstance(value, str) or not _CLOCK.fullmatch(value):
        return None
    return time.fromisoformat(value)


@dataclass(frozen=True)
class Settings:
    """What one member chose. The default object is a member with no choice."""

    #: The groups with no WhatsApp, and the groups with no web push.
    no_whatsapp: frozenset[str] = frozenset()
    no_app: frozenset[str] = frozenset()
    #: The groups that the member turned off on both channels.
    silent: frozenset[str] = frozenset()
    cap: int | None = None
    quiet: tuple[time, time] | None = None
    brief: bool = True
    brief_at: time | None = None
    hide: bool = False

    def whatsapp(self, card: Mapping[str, Any]) -> bool:
        """True when the member lets *card* go on WhatsApp. A message speaks of
        the main kind or of the kind that reaches furthest, so both must be on."""
        kinds = {str(card.get("kind") or ""), classes.reach_kind(dict(card))}
        return not any(GROUP_OF.get(k) in self.no_whatsapp for k in kinds)

    def brief_card(self, card: Mapping[str, Any]) -> bool:
        """True when *card* may stand in the WhatsApp brief. The brief has a switch
        of its own, so a group that goes to the app only stays in it (WN-11). A
        group that is off on both channels does not."""
        kinds = {str(card.get("kind") or ""), classes.reach_kind(dict(card))}
        return not any(GROUP_OF.get(k) in self.silent for k in kinds)

    def app(self, kind: str) -> bool:
        """True when the member lets *kind* go as a web push."""
        return GROUP_OF.get(kind) not in self.no_app

    def daily_cap(self, default: int) -> int:
        return default if self.cap is None else self.cap

    def in_quiet(self, day: Any, now: datetime) -> bool | None:
        """True or False by the member's own quiet hours, or None when the member
        set none. The end is not quiet, and the hours may cross midnight."""
        if self.quiet is None:
            return None
        start, end = self.quiet
        at = now.astimezone(day.tz).time()
        return start <= at < end if start < end else at >= start or at < end

    def quiet_ends(self, day: Any, now: datetime) -> datetime | None:
        """The next end of the member's own quiet hours, or None."""
        if self.quiet is None:
            return None
        today = now.astimezone(day.tz).date()
        end = datetime.combine(today, self.quiet[1], tzinfo=day.tz)
        return end if end > now else datetime.combine(
            today + timedelta(days=1), self.quiet[1], tzinfo=day.tz)


DEFAULT = Settings()


def parse(raw: Mapping[str, Any]) -> Settings:
    """The settings of a stored object. A value of a wrong shape reads as null,
    so one bad key never costs the member the others."""
    found = raw.get("channels")
    channels = found if isinstance(found, dict) else {}
    chosen = {g: c for g, c in channels.items() if g in GROUPS and c in CHANNELS}
    cap = raw.get("cap")
    if isinstance(cap, bool) or not isinstance(cap, int) or not 0 <= cap <= MAX_CAP:
        cap = None
    quiet = raw.get("quiet")
    span = None
    if isinstance(quiet, dict):
        start, end = clock(quiet.get("from")), clock(quiet.get("to"))
        if start is not None and end is not None and start != end:
            span = (start, end)
    return Settings(
        no_whatsapp=frozenset(g for g, c in chosen.items() if c in ("app", "none")),
        no_app=frozenset(g for g, c in chosen.items() if c in ("whatsapp", "none")),
        silent=frozenset(g for g, c in chosen.items() if c == "none"),
        cap=cap, quiet=span, brief=raw.get("brief") is not False,
        brief_at=clock(raw.get("brief_at")), hide=raw.get("hide") is True)


async def read(db: Any, member: str) -> Settings:
    """The settings of *member* on *db*, a session of the bound tenant."""
    return parse(await prefs.read(db, member))


async def of(org: str, member: str) -> Settings:
    """The settings of *member* in *org*."""
    async with tenant_session(org) as db:
        return await read(db, member)


async def stored(org: str, member: str) -> dict[str, Any]:
    """The stored keys of this module, as the routes show them."""
    async with tenant_session(org) as db:
        raw = await prefs.read(db, member)
    return {k: raw[k] for k in KEYS if k in raw}


async def change(org: str, uid: str, patch: Mapping[str, Any]) -> None:
    """Store *patch* for *uid*, the spelling of the session. The route checked
    each value. A None clears its key. ``channels`` merges one group at a time,
    so two clients never clear a group of each other."""
    keys = {k: v for k, v in patch.items() if k in KEYS}
    if not keys:
        return
    async with tenant_session(org) as db:
        await outbox.lock_member(db, uid)
        if isinstance(keys.get("channels"), Mapping):
            old = (await prefs.read(db, uid)).get("channels")
            both = {**(old if isinstance(old, dict) else {}), **keys["channels"]}
            keys["channels"] = {g: c for g, c in both.items() if c is not None} or None
        await prefs.write(db, uid, keys)


def app_ready(org: str, member: str) -> bool:
    """True when the app can take over the WhatsApp interrupts of *member* (WN-11):
    the messages go today, and each card has a web push. Without the second, a move
    to the app is silence, so the pane makes no offer."""
    from gateway.reach import card_push, flags

    return flags.member_allowed(org, member) and card_push.allowed(org)


# ── What the loop asks ──────────────────────────────────────────────────────


def quiet_now(mine: Settings, day: Any, now: datetime, working_day: bool) -> bool:
    """Quiet hours of the WhatsApp channel. A day off stays quiet. On a working
    day the member's own hours replace the hours outside the day. With own hours,
    *working_day* is of the calendar date: before the start of the day, the date of
    the feed is still yesterday (``loop._quiet_day``)."""
    from gateway.reach.plan import in_quiet_hours

    own = mine.in_quiet(day, now)
    if own is None or not working_day:
        return in_quiet_hours(day, now, working_day)
    return own


#: The kinds whose reason to reach is the time now, not a new item. A look at the
#: card this morning says nothing about the block that starts in 10 minutes.
_ON_TIME = frozenset({"block_soon"})


def already_seen(card: Mapping[str, Any]) -> bool:
    """True when the member saw this card in My Day, so no WhatsApp interrupt goes
    (§20.4). ``seen`` is the state that ``shell/state.py`` stores for a card on the
    screen, and a new reason for the card starts a new state. A request and an
    urgent card still go, and so does a block that starts soon."""
    if card.get("state") != "seen":
        return False
    kind = classes.reach_kind(dict(card))
    return kind not in _ON_TIME and classes.reach_class(dict(card)) != "urgent"


def split(cards: Iterable[dict[str, Any]], mine: Settings, *,
          seen_rule: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The interrupts that may go on WhatsApp, and the ones that may not."""
    go: list[dict[str, Any]] = []
    stay: list[dict[str, Any]] = []
    for card in cards:
        ok = mine.whatsapp(card) and not (seen_rule and already_seen(card))
        (go if ok else stay).append(card)
    return go, stay


def morning_start(mine: Settings, day: Any, on: date) -> datetime:
    """When the morning of the date *on* starts: at the member's own brief time, or
    at the start of the day. Own quiet hours that cover the start of the day move
    it to their end. The brief, its template hours and both morning pushes use it."""
    if mine.brief_at is not None:
        return datetime.combine(on, mine.brief_at, tzinfo=day.tz)
    start = day.at(on, day.start_hour)
    moved = mine.quiet_ends(day, start) if mine.in_quiet(day, start) else None
    return moved or start


def morning_date(mine: Settings, day: Any, now: datetime) -> date:
    """The date of the last morning that started, for an own time. It is the date
    on the calendar, because an own time may come before the start of the day.
    Without an own time it is the date of the feed."""
    if mine.brief_at is None:
        return day.feed_day(now)
    today = now.astimezone(day.tz).date()
    return today if morning_start(mine, day, today) <= now else today - timedelta(days=1)


def brief_day(mine: Settings, day: Any, now: datetime) -> date:
    """The local date of a brief that the member asks for by hand."""
    return day.feed_day(now) if mine.brief_at is None else now.astimezone(day.tz).date()


def brief_span(mine: Settings, day: Any, now: datetime,
               first_hours: int) -> tuple[date, datetime, datetime] | None:
    """The date of the brief, and when it may go. None when the day itself decides.

    It goes from the morning start until the day end, and for *first_hours* at least.
    So a time late in the evening keeps its hours after midnight, and quiet hours
    over the whole working day give the brief when they end, never no brief."""
    on = morning_date(mine, day, now)
    start = morning_start(mine, day, on)
    if mine.brief_at is None and start == day.at(on, day.start_hour):
        return None
    end_hour = day.end_hour if day.end_hour > day.start_hour else day.end_hour + 24
    return on, start, max(day.at(on, end_hour), start + timedelta(hours=first_hours))
