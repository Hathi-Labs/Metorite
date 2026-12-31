"""The life of a card on the server: ``POST /shell/feed/state`` and the state
join of ``GET /shell/feed`` (WS-58 MD-2a).

Spec: ``project-docs/specs/my_day_feed.md`` §6 (as §6.8 runs it), §7 and
§13.1. The table is ``my_day_card_state`` (migration
``258_my_day_card_state.sql``). This module is its only writer.

**The member comes from the session, never from the body** (R5e, R11). The
body names no member and no organization, and its model refuses an unknown
key with 422. Each statement names the bound tenant beside RLS, so an owner
role that bypasses RLS still reads one tenant.

**The state fingerprint** (§6.8 item 1) hashes the entity and its own facts
(``STATE_FACTS``): the due time, the notification ids, the waiting time and
the last message id of a thread. It leaves out the kind, the folded kinds and
the block facts. So a dismissed task stays dismissed when a block folds in,
and when it turns overdue. A new due date brings it back.

**The rules run at read time** (§6.8 item 2). ``RULES`` holds the eight rules
of §6.3 in their order, and the first one that matches decides. ``visits``
counts the visits of one local day, and ``visits_day`` holds that day. The
member's day starts at ``day_start_hour``, so ``feed_day`` is the local date
of the most recent day start.

**The lift instant of rule 4** is ``urgent_at`` less 2 hours
(``feed_rank.SOON``), the instant that the urgency term starts (§7). The
example of §6.3 rule 4 fixes it: a task due at 15:00 comes back at 13:00. A
card the member never saw is lifted only when that instant is at or after the
start of the member's current day (§6.5 step 3, §6.8 item 6), so last week's
overdue task stays in Needs you. A card the member saw is lifted only when the
instant came after the last sighting, so a card seen while it was already
urgent does not move.

**The state never touches the needs view** (§6.8 item 9). The feed computes
``needs`` before the join, so a dismissed or snoozed needs-kind card still
counts in the bell.

**The feed learns from the member** (MD-9, LOOP-4a, ``proactive_loop.md``
§7.2), only for an org in ``MY_DAY_LEARN_ORGS`` (:func:`learn_allowed`). The
join then reads two things, in :func:`learned`:

* **The kind mutes** of ``user_settings.my_day_prefs`` (§6.6). A muted kind
  leaves the answer before the order (§6.8 item 7). A mute keys on the main
  kind of the card (P4). A needs card never leaves: a muted needs card goes
  to Later, and its own Dismiss, Snooze and "Not useful" still hide it (P3).
* **The affinity of each kind** (§7), from the one count read
  (``feed_decide._habits``) and the formula (``feed_rank.affinity``). The
  join adds it beside fatigue. The affinity of a needs card never goes below
  0 in the score, so the per-app cut of ``feed_rank.order`` cannot drop it
  (P3). The day value stays in Redis under
  ``key("my_day", "affinity", <member>, <feed day>)`` for 26 hours, so the
  first read of the member's day computes it (P6).

With the org off, the join reads nothing more and the answer keeps its bytes
(P5). A failed prefs read or count read gives no mute and no affinity, and a
Redis fault gives the affinity 0, as a failed state read keeps the feed. A
learned fault sets ``Applied.cacheable`` False and never ``Applied.ok``. The
member comes from the session, and the org from the bound session (R5).

**What the join hands on** (LOOP-4b). For a listed org, ``Applied`` also
holds ``taught``, what the join learned, and ``acted``, the cards whose row is
``acted``. ``feed.feed_answer`` reads both for the sentences of "Why am I
seeing this" (``feed_why.explain``). The join itself adds no card key for it.

**Who reads the learned join.** ``feed.feed_cards`` is the one compute, so
the reach loop, the briefs and the chat brief read the same join as My Day
(``reach.loop.snapshot``). A muted kind leaves them too. A muted needs card in
Later is no interrupt and is in no brief. The read cache keys on the flag
(``cache.features_hash``).

**The lowered set** (LOOP-5, ``proactive_loop.md`` §7.3 L1, L6 and L7). The
same count read gives ``Learned.lowered``: each kind with ``LOWER_AFTER`` or
more "Not useful" in 30 days. It stays beside the day value, under
``key("my_day", "lowered", <member>, <feed day>)`` with the same life. A read
that finds the affinity and no set computes both again. A fault gives the
empty set. ``Applied.lowered`` carries it to ``reach.loop.Snapshot``, and
``reach.plan.interrupt_candidates`` lowers the class of each kind of the set
by one step. The join reads none of it, so the feed answer keeps its bytes.

**The member's concerns** (PZ-57, ``personalization.md`` §20.1 item 3).
:func:`concerns` reads the member's own concerns through
``assistant_profile.member_concerns``, the one reader, in a session of the
seam. ``feed.feed_answer`` starts it beside the providers, and
``feed_rank.by_concern`` moves a matched card up after the cut. With
``ASSISTANT_PROFILE_CONCERNS_ORGS`` off for the org, :func:`concerns_on` is
False, and no read starts. Fence: ``tests/unit/test_concern_reads_no_access.py``.

Fences: ``tests/unit/test_my_day_state.py`` (each rule, their order, the
POST contract, the learned join) and ``tests/unit/test_my_day_state_r8.py``
(a real Postgres, FORCE RLS, two organizations).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from acb_auth import UserContext, get_current_user
from acb_common.settings import get_settings
from fastapi import Depends, HTTPException
from gateway.db import tenant_session as _tenant_session
from gateway.routes.shell import cache, feed_rank, needs
from gateway.routes.shell.finding_contract import DEFAULT_LOWER_AFTER
from gateway.routes.shell.needs import _instant
from gateway.routes.shell.search import router
from pydantic import BaseModel, ConfigDict, Field, model_validator

logger = logging.getLogger(__name__)

#: The POST contract (§6.8).
MAX_ITEMS = 50
SIGNAL_ID_PATTERN = r"^[a-z_]+:[^\s]{1,200}$"
STATE_FP_PATTERN = r"^[0-9a-f]{8,64}$"
KIND_PATTERN = r"^[a-z_]{1,40}$"
Action = Literal["seen", "snooze", "dismiss", "not_useful", "acted", "restore"]
Until = Literal["later_today", "tomorrow", "next_week", "on_change"]

#: Two sightings within this time are one visit (§6.2).
VISIT_GAP = timedelta(minutes=30)
#: Rule 8: a seen card with this many visits in one day and no act folds.
FOLD_VISITS = 3
#: Rule 5: a needs-reply thread older than this returns each day.
STALE_REPLY = timedelta(hours=48)
#: "Later today" is this long, or the day end, whichever comes first (§6.4).
LATER_TODAY = timedelta(hours=3)
#: The column defaults of ``user_settings`` (``77_gtd_calendar_prefs.sql``),
#: for a member with no Calendar pane (§6.8 item 8).
DEFAULT_DAY_START = 7
DEFAULT_DAY_END = 22

#: The facts the state fingerprint hashes (§6.8 item 1). ⚠️ No block fact
#: and no countdown: a block that folds in, or a day more late, must not
#: bring a dismissed card back.
# ``review_at`` (KB-9b): a page past its review date again, after a verify, is a new card.
# ``failed_since`` (KB-9b slice 2): a source that fails again, in a new episode, is a new card.
STATE_FACTS = ("due_at", "note_ids", "waiting_since", "message_id", "review_at",
               "failed_since")

#: The columns of one state row, in the order of the table.
COLUMNS = ("kind", "state", "dismiss_reason", "fingerprint", "visits", "visits_day",
           "first_seen_at", "last_seen_at", "acted_at", "not_useful_at", "snoozed_until",
           "snooze_on_change")

#: Seconds the state join may take. It runs after the providers, so a slow
#: pool must not cost the feed, or the needs view the bell reads with it.
STATE_TIMEOUT_S = 1.5

#: Seconds the learned read may take (LOOP-4a): the prefs row, the Redis day
#: value and, once a day, the counts. Past it, nothing is learned this read.
LEARN_TIMEOUT_S = 0.5
#: The life of the day value of the affinity, in seconds (P6: 26 hours).
AFFINITY_TTL_S = 26 * 3600
#: The count of "Not useful" in 30 days that lowers the reach class of a kind
#: for one member (LOOP-5, ``proactive_loop.md`` §7.3 L1). It is the default
#: ``lower_after`` of the finding contract (§6.2), so the two never differ.
LOWER_AFTER = DEFAULT_LOWER_AFTER


def state_fp(signal_id: str, facts: dict[str, Any]) -> str:
    """The state fingerprint of one card (§6.8 item 1)."""
    own = {name: facts.get(name) for name in STATE_FACTS if facts.get(name) is not None}
    blob = json.dumps({"entity": signal_id, "facts": own}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:8]


# ── The member's day ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Day:
    """The member's zone and day hours, read once for each request."""

    tz: ZoneInfo
    start_hour: int = DEFAULT_DAY_START
    end_hour: int = DEFAULT_DAY_END
    #: ISO weekdays. Only the POST reads them, for a snooze.
    working_days: frozenset[int] = field(default_factory=lambda: frozenset({1, 2, 3, 4, 5}))

    def feed_day(self, now: datetime) -> date:
        """The local date of the most recent day start. ``visits_day`` holds
        it, and rules 5 to 7 run when it moves on."""
        return (now.astimezone(self.tz) - timedelta(hours=self.start_hour)).date()

    def at(self, day: date, hour: int) -> datetime:
        return datetime.combine(day, time.min, tzinfo=self.tz) + timedelta(hours=hour)

    def day_start(self, now: datetime) -> datetime:
        """The instant the member's current day started."""
        return self.at(self.feed_day(now), self.start_hour)

    def next_working_day(self, after: date) -> date:
        for step in range(1, 15):
            candidate = after + timedelta(days=step)
            if candidate.isoweekday() in self.working_days:
                return candidate
        return after + timedelta(days=1)  # a schedule with no working day


def zone_of(name: Any) -> ZoneInfo:
    """The zone of a stored name. The one reader of a member's zone name in
    the shell: ``feed.py`` and ``needs.py`` call it too. No name, a bad name
    and a name that no zone has each read as UTC."""
    try:
        return ZoneInfo(str(name or "UTC"))
    except (ValueError, OSError, ZoneInfoNotFoundError):
        # ZoneInfoNotFoundError is a KeyError: a stored name that no longer
        # exists must cost the member their zone, not their feed.
        return ZoneInfo("UTC")


#: The old private name. ``test_my_day_loop.py`` still reads it.
_zone = zone_of


def _hour(value: Any, default: int, high: int) -> int:
    try:
        return min(high, max(0, int(value)))
    except (TypeError, ValueError):
        return default


def snoozed_until(until: str, now: datetime, day: Day) -> datetime | None:
    """The end of a snooze (§6.8, the POST contract). The server computes it
    in the member's zone. It never takes a time from the client.

    "Today" is the member's day, which starts at ``day_start_hour``
    (``Day.feed_day``). At 00:30 the member's Monday still runs, so
    "Tomorrow" is Tuesday's start, and "Later today" is past the Monday day
    end, so it is the next day start too."""
    today = day.feed_day(now)
    if until == "on_change":
        return None
    if until == "later_today":
        end = day.at(today, day.end_hour)
        if now >= end:
            return day.at(day.next_working_day(today), day.start_hour)
        return min(now + LATER_TODAY, end)
    if until == "tomorrow":
        return day.at(day.next_working_day(today), day.start_hour)
    if until == "next_week":
        monday = today + timedelta(days=8 - today.isoweekday())
        for step in range(14):
            candidate = monday + timedelta(days=step)
            if candidate.isoweekday() in day.working_days:
                return day.at(candidate, day.start_hour)
        return day.at(monday, day.start_hour)
    raise ValueError(until)


# ── The rules of §6.3, as §6.8 runs them ────────────────────────────────────


@dataclass(frozen=True)
class Context:
    now: datetime
    day: Day
    #: ``my_day.resurface`` (MD-6a). In MD-2 it has no answer (§6.8 item 3).
    resurface: Callable[[dict[str, Any]], bool | None] = lambda _card: None

    @property
    def today(self) -> date:
        return self.day.feed_day(self.now)


@dataclass(frozen=True)
class Outcome:
    """What the rules decided for one card. ``rule`` is the rule that
    matched, or None for the fallback."""

    rule: int | None
    visible: bool
    state: str = "new"
    group: str | None = None  # None keeps the card's own group
    visits: int = 0
    updated: bool = False
    still_open: bool = False


def held(row: dict[str, Any], fp: str, now: datetime) -> bool:
    """Whether rule 1 or rule 2 hides this card now."""
    same = row.get("fingerprint") == fp
    if row.get("state") == "snoozed":
        if row.get("snooze_on_change"):
            return same
        until = _instant(row.get("snoozed_until"))
        return until is not None and now < until
    return row.get("state") == "dismissed" and same


def _changed(row: dict[str, Any] | None, fp: str) -> bool:
    return row is not None and row.get("fingerprint") != fp


def _visits_today(row: dict[str, Any], ctx: Context) -> int:
    return int(row.get("visits") or 0) if row.get("visits_day") == ctx.today else 0


def _effective(row: dict[str, Any] | None) -> str:
    """The state that rules 4 to 8 read, once rules 1 to 3 did not match. A
    snooze that ended brings the card back as new."""
    if row is None or row.get("state") == "snoozed":
        return "new"
    return "later" if row.get("state") == "later" else "seen"


def _rule_1_snooze_holds(card, row, fp, ctx):
    if row is not None and row.get("state") == "snoozed" and held(row, fp, ctx.now):
        return Outcome(1, False)
    return None


def _rule_2_dismiss_holds(card, row, fp, ctx):
    if row is not None and row.get("state") == "dismissed" and held(row, fp, ctx.now):
        return Outcome(2, False)
    return None


def _last_event(card: dict[str, Any]) -> datetime | None:
    """The time of the newest event on the card that the server knows: the
    newest unread note, or the last message of a thread.

    ⚠️ ``facts["at"]`` of a notification is the REASON note, the newest
    asking one, and a later comment can be newer. So the newest note reads
    ``last_note_at``. A card without it falls back to the reason's time, and
    then to the card's ``at``."""
    facts = card.get("facts") or {}
    note = None
    if facts.get("note_ids"):
        note = (_instant(facts.get("last_note_at")) or _instant(facts.get("at"))
                or _instant(card.get("at")))
    times = [t for t in (note, _instant(facts.get("waiting_since"))) if t is not None]
    return max(times) if times else None


def own_act_changed(card: dict[str, Any], row: dict[str, Any] | None, fp: str) -> bool:
    """Whether the member's own act changed the fingerprint. Mark read takes
    ids out of ``note_ids``, so the card the member just acted on would come
    back as Updated. An ``acted`` row whose act came at or after the newest
    event on the card takes the new fingerprint as seen."""
    if not _changed(row, fp) or row.get("state") != "acted":
        return False
    acted = _instant(row.get("acted_at"))
    if acted is None:
        return False
    event = _last_event(card)
    return event is None or event <= acted


def _rule_3_changed_returns_new(card, row, fp, ctx):
    if _changed(row, fp) and not own_act_changed(card, row, fp):
        return Outcome(3, True, "new", visits=0, updated=True)
    return None


def _rule_4_urgency_lifts(card, row, fp, ctx):
    urgent = _instant(card.get("urgent_at"))
    if urgent is None:
        return None
    lift = urgent - feed_rank.SOON
    if lift > ctx.now:
        return None
    seen = _instant(row.get("last_seen_at")) if row else None
    state = _effective(row)
    if seen is None:
        # A card the member never saw lifts only when its edge came in the
        # member's current day. An older crossing keeps its old-path group,
        # so last week's overdue task stays in Needs you.
        if state == "new" and lift >= ctx.day.day_start(ctx.now):
            return Outcome(4, True, "new", group="now", visits=0)
        return None
    if state != "new" and seen < lift:
        return Outcome(4, True, "seen", group="now", visits=_visits_today(row, ctx),
                       still_open=True)
    if state == "new" and seen < lift:
        # A snooze that ended: the member saw the card before its edge.
        return Outcome(4, True, "new", group="now", visits=0)
    return None


def _returns_daily(card: dict[str, Any], ctx: Context) -> bool:
    kinds = {card.get("kind"), *(card.get("folded") or [])}
    if "overdue" in kinds:
        return True
    if "needs_reply" in kinds:
        since = _instant((card.get("facts") or {}).get("waiting_since"))
        return since is not None and ctx.now - since > STALE_REPLY
    return False


def _rule_5_fixed_daily_return(card, row, fp, ctx):
    if _effective(row) != "later" or not _returns_daily(card, ctx):
        return None
    visits = _visits_today(row, ctx)
    if visits >= FOLD_VISITS:
        return None
    return Outcome(5, True, "seen", visits=visits)


def _rule_6_judged_return(card, row, fp, ctx):
    if _effective(row) != "later":
        return None
    if ctx.resurface(card) is True:
        return Outcome(6, True, "seen", visits=0)
    return Outcome(6, True, "later", group="later", visits=_visits_today(row, ctx))


def _rule_7_seen_starts_fresh(card, row, fp, ctx):
    if _effective(row) == "seen" and row.get("visits_day") != ctx.today:
        return Outcome(7, True, "seen", visits=0)
    return None


def _rule_8_three_visits_fold(card, row, fp, ctx):
    if (row is not None and row.get("state") == "seen"
            and int(row.get("visits") or 0) >= FOLD_VISITS):
        return Outcome(8, True, "later", group="later", visits=int(row["visits"]))
    return None


#: The eight rules of §6.3, in their order. The first that matches decides.
RULES = (
    _rule_1_snooze_holds,
    _rule_2_dismiss_holds,
    _rule_3_changed_returns_new,
    _rule_4_urgency_lifts,
    _rule_5_fixed_daily_return,
    _rule_6_judged_return,
    _rule_7_seen_starts_fresh,
    _rule_8_three_visits_fold,
)


def decide(card: dict[str, Any], row: dict[str, Any] | None, ctx: Context) -> Outcome:
    """The outcome of the first rule that matches, or the fallback."""
    fp = card["state_fp"]
    for rule in RULES:
        outcome = rule(card, row, fp, ctx)
        if outcome is not None:
            return outcome
    state = _effective(row)
    if state == "new":
        return Outcome(None, True, "new", visits=0)
    return Outcome(None, True, "seen", visits=int(row.get("visits") or 0) if row else 0)


def expired(card: dict[str, Any], now: datetime) -> bool:
    at = _instant(card.get("expires_at"))
    return at is not None and at <= now


@dataclass(frozen=True)
class Learned:
    """What the feed learned of one member for one read (LOOP-4a).

    ``mutes`` are the kinds the member muted (§6.6). ``affinity`` holds the
    term of each kind that is not 0 (§7). ``ok`` is False when a read of the
    learned path failed. Then ``Applied.cacheable`` is False, so the read
    cache keeps nothing. ``Applied.ok`` stays the state read's own bit, so a
    learned fault never makes the snapshot of reach or a brief incomplete.
    """

    mutes: frozenset[str] = frozenset()
    affinity: Mapping[str, int] = field(default_factory=dict)
    ok: bool = True
    #: The kinds that Reach lowers one class for this member (LOOP-5,
    #: ``proactive_loop.md`` §7.3 L1 and L6): :data:`LOWER_AFTER` or more
    #: "Not useful" in 30 days. A fault gives the empty set (L7). The join
    #: reads none of it, so no card and no answer changes.
    lowered: frozenset[str] = frozenset()


def join(cards: list[dict[str, Any]], rows: dict[str, dict[str, Any]],
         ctx: Context, taught: Learned | None = None) -> list[dict[str, Any]]:
    """The state join (§6.8 item 7): after the fold, before the order. A
    snoozed, dismissed or expired card leaves here, so it takes no slot. Each
    card that stays gains ``state``, ``updated``, ``still_open``, ``visits``
    and ``state_fp`` (§14.1a), and loses its fatigue (§7).

    With ``taught`` (LOOP-4a, :func:`learned`), a card of a muted main kind
    leaves here too, before the order (P4). A needs card never leaves for a
    mute. It goes to Later, unless its own Dismiss, Snooze or "Not useful"
    hides it (P3). Each card that stays gains the affinity of its main kind.
    The affinity of a needs card never goes below 0 in the score, so the
    per-app cut of ``feed_rank.order`` cannot drop it under a kind of lower
    base (P3). With no ``taught``, the join is the join of before, to the
    byte (P5)."""
    is_needs: Callable[[Mapping[str, Any]], bool] | None = None
    mutes: frozenset[str] = frozenset()
    affinity: Mapping[str, int] = {}
    if taught is not None:
        # feed_decide imports feed, and feed imports this module.
        from gateway.routes.shell import feed_decide

        is_needs = feed_decide.is_needs_card
        mutes, affinity = taught.mutes, taught.affinity
    out: list[dict[str, Any]] = []
    for card in cards:
        card = {**card, "state_fp": state_fp(card["signal_id"], card.get("facts") or {})}
        if expired(card, ctx.now):
            continue
        muted = card.get("kind") in mutes
        needs_card = muted and is_needs is not None and is_needs(card)
        if muted and not needs_card:
            continue  # §6.8 item 7: a muted kind takes no slot
        row = rows.get(card["signal_id"])
        outcome = decide(card, row, ctx)
        if not outcome.visible:
            continue
        acted = row is not None and row.get("state") == "acted"
        term = int(affinity.get(str(card.get("kind")), 0))
        if term < 0 and is_needs is not None and is_needs(card):
            term = 0  # P3: a needs card never sinks under the per-app cut
        card.update({
            "state": outcome.state,
            "updated": outcome.updated,
            "still_open": outcome.still_open,
            "visits": outcome.visits,
            "score": int(card["score"]) - (0 if acted else feed_rank.fatigue(outcome.visits))
            + term,
        })
        if outcome.group is not None:
            card["group"] = outcome.group
        if needs_card:
            card["group"] = "later"  # P3: a muted needs card goes to Later, at worst
        out.append(card)
    return out


# ── The POST: what a member's act writes ────────────────────────────────────


class StateItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    signal_id: str = Field(pattern=SIGNAL_ID_PATTERN)
    state_fp: str = Field(pattern=STATE_FP_PATTERN)
    kind: str = Field(pattern=KIND_PATTERN)
    action: Action
    until: Until | None = None

    @model_validator(mode="after")
    def _until_only_on_snooze(self) -> StateItem:
        if self.action == "snooze" and self.until is None:
            raise ValueError("a snooze names its until")
        if self.action != "snooze" and self.until is not None:
            raise ValueError("only a snooze carries until")
        if self.kind not in feed_rank.BASE:
            raise ValueError(f"unknown kind: {self.kind}")
        return self


class StateBody(BaseModel):
    """The body of ``POST /shell/feed/state``, and nothing else (§6.8)."""

    model_config = ConfigDict(extra="forbid")

    items: list[StateItem] = Field(max_length=MAX_ITEMS)


_BLANK: dict[str, Any] = {
    "state": None, "dismiss_reason": None, "fingerprint": None, "visits": 0,
    "visits_day": None, "first_seen_at": None, "last_seen_at": None, "acted_at": None,
    "not_useful_at": None, "snoozed_until": None, "snooze_on_change": False,
}


def next_row(old: dict[str, Any] | None, item: StateItem, now: datetime,
             day: Day) -> dict[str, Any] | None:
    """The row that one item writes, or None for no write.

    A ``seen`` of a card that rule 1 or rule 2 still hides writes nothing. The
    visit rule is the server's: two sightings within 30 minutes are one
    visit. The sighting that gives a card its third visit of the day writes
    ``later`` (§6.8 item 5), and ``later`` stays until the card changes.

    ``restore`` is the Undo of a menu act (MD-2b). It clears a snooze or a
    dismiss, and leaves the row ``seen``. It counts no visit. The Undo of
    "Not useful" also takes back ``not_useful_at``, so a "Not useful" that
    the member took back never counts against the kind (§6.6). A row that is
    not snoozed or dismissed, or no row, gets no write.
    """
    fp = item.state_fp
    if item.action == "restore":
        if old is None or old.get("state") not in ("snoozed", "dismissed"):
            return None
        row = {**_BLANK, **old, "kind": item.kind, "fingerprint": fp}
        if old.get("dismiss_reason") == "not_useful":
            row["not_useful_at"] = None
        row.update(state="seen", dismiss_reason=None, snoozed_until=None,
                   snooze_on_change=False)
        return row
    row = {**_BLANK, **(old or {}), "kind": item.kind, "fingerprint": fp}
    changed = _changed(old, fp)
    if item.action == "seen":
        if old is not None and not changed and held(old, fp, now):
            return None
        today = day.feed_day(now)
        # An `acted` row whose fingerprint moved is the member's own act (Mark
        # read), so the sighting counts on, as the read showed it (rule 3).
        own_act = changed and old.get("state") == "acted"
        fresh = old is None or (changed and not own_act) or old.get("state") in (
            "snoozed", "dismissed")
        last = _instant(old.get("last_seen_at")) if old else None
        if fresh or old.get("visits_day") != today:
            visits = 1
        elif last is None or now - last >= VISIT_GAP:
            visits = int(old.get("visits") or 0) + 1
        else:
            visits = int(old.get("visits") or 0)
        state = "later" if not fresh and old.get("state") == "later" else "seen"
        if state == "seen" and visits >= FOLD_VISITS:
            state = "later"
        row.update(state=state, visits=visits, visits_day=today, last_seen_at=now,
                   first_seen_at=row["first_seen_at"] or now, dismiss_reason=None,
                   snoozed_until=None, snooze_on_change=False)
        return row
    if item.action == "snooze":
        row.update(state="snoozed", dismiss_reason=None,
                   snoozed_until=snoozed_until(str(item.until), now, day),
                   snooze_on_change=item.until == "on_change")
        return row
    if item.action in ("dismiss", "not_useful"):
        row.update(state="dismissed", dismiss_reason=item.action,
                   snoozed_until=None, snooze_on_change=False)
        if item.action == "not_useful":
            # The history of §6.6: a later sighting clears `dismiss_reason`,
            # and this column stays.
            row["not_useful_at"] = now
        return row
    # `acted` is a record, never a hide (§6.8 item 4).
    row.update(state="acted", acted_at=now, dismiss_reason=None,
               snoozed_until=None, snooze_on_change=False)
    return row


# ── The database ────────────────────────────────────────────────────────────

#: The bound tenant, the one form of ``routes/tasks/settings.py``. It sits
#: beside RLS, not instead of it.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_READ_SQL = (
    f"SELECT signal_id, {', '.join(COLUMNS)}, updated_at FROM my_day_card_state "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :member "
    "AND signal_id IN :ids"
)
_UPSERT_SQL = (
    f"INSERT INTO my_day_card_state (organization_id, member_email, signal_id, "
    f"{', '.join(COLUMNS)}, updated_at) "
    f"VALUES ({_BOUND_ORG}, :member, :signal_id, "
    f"{', '.join(':' + c for c in COLUMNS)}, now()) "
    "ON CONFLICT (organization_id, member_email, signal_id) DO UPDATE SET "
    f"{', '.join(f'{c} = EXCLUDED.{c}' for c in COLUMNS)}, updated_at = now()"
)
#: The first row of a card, claimed before the read. ``FOR UPDATE`` locks no
#: row that does not exist yet, so two writes of a new card would each read
#: nothing, and the later upsert would erase the earlier one. A claimed row
#: makes the second write wait for the first, and then read it.
_CLAIM_SQL = (
    "INSERT INTO my_day_card_state (organization_id, member_email, signal_id, kind, state) "
    "VALUES {values} "
    "ON CONFLICT (organization_id, member_email, signal_id) DO NOTHING "
    "RETURNING signal_id"
)
#: The daily sweep of the ``my_day`` loop (MD-5b, §8.4 items 14 and 23). It
#: deletes a row older than :data:`SWEEP_AFTER_DAYS` days only when the row
#: hides nothing: ``seen``, ``later``, or a time snooze that ended. It keeps
#: ``dismissed``, ``acted`` and a snooze until a change, because a deleted one
#: brings its card back as new (§6.3 rule 2, §6.4).
SWEEP_AFTER_DAYS = 30
_SWEEP_SQL = (
    f"DELETE FROM my_day_card_state WHERE organization_id = {_BOUND_ORG} "
    f"AND updated_at < now() - interval '{SWEEP_AFTER_DAYS} days' "
    "AND (state IN ('seen', 'later') "
    "OR (state = 'snoozed' AND snooze_on_change = false AND snoozed_until < now())) "
    # NDG-3 (proactive_reach.md §19.1): the link to the chat of the item lives
    # on the row. The foreign key clears it when the chat goes.
    "AND chat_session_id IS NULL"
)


async def sweep_old_rows(db: Any) -> int:
    """Run the sweep in *db*, a session bound to one organization. Answers
    the count of rows it deleted. The ``my_day`` loop is the one caller."""
    from sqlalchemy import text

    result = await db.execute(text(_SWEEP_SQL))
    return int(result.rowcount or 0)


async def _read_rows(db: Any, member: str, ids: list[str], *,
                     lock: bool = False) -> dict[str, dict[str, Any]]:
    from sqlalchemy import bindparam, text

    if not ids:
        return {}
    # One order for every lock, so two tabs of one member never deadlock.
    sql = text(_READ_SQL + " ORDER BY signal_id" + (" FOR UPDATE" if lock else "")).bindparams(
        bindparam("ids", expanding=True))
    result = await db.execute(sql, {"member": member, "ids": sorted(set(ids))})
    return {str(r.signal_id): dict(r._mapping) for r in result}


async def _claim_rows(db: Any, member: str, items: list[StateItem]) -> set[str]:
    """Insert a placeholder row for each card that has none, in signal-id
    order, and answer the ids this transaction created. The caller writes
    each of them in the same transaction, so no reader sees a placeholder."""
    from sqlalchemy import text

    kinds: dict[str, str] = {}
    for item in items:
        kinds.setdefault(item.signal_id, item.kind)
    if not kinds:
        return set()
    params: dict[str, Any] = {"member": member}
    values = []
    for n, sid in enumerate(sorted(kinds)):
        params[f"s{n}"], params[f"k{n}"] = sid, kinds[sid]
        values.append(f"({_BOUND_ORG}, :member, :s{n}, :k{n}, 'seen')")
    result = await db.execute(text(_CLAIM_SQL.format(values=", ".join(values))), params)
    return {str(r[0]) for r in result}


# ── The link from an item to its chat (NDG-3, proactive_reach.md §19.1) ─────
#
# ``chat_session_id`` is not in :data:`COLUMNS`: no state write names it, so an
# act on the card never clears the link. These functions take the SYNC session
# of ``acb_graph``, because the open route makes the chat and writes the link
# in one transaction, and the chat code is sync.

_LINK_SQL = (
    "SELECT chat_session_id FROM my_day_card_state "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :member "
    "AND signal_id = :signal_id"
)
#: Only the link. An open never changes the state of an old row, and it leaves
#: ``updated_at``, the time of the last act of the member.
_SET_LINK_SQL = (
    "UPDATE my_day_card_state SET chat_session_id = :chat "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :member "
    "AND signal_id = :signal_id"
)


async def member_day(user: UserContext) -> Day:
    """The zone and the day hours of the member, on a session of its own."""
    if user.has_permission("feature:tasks"):
        return await _hours(user, None)
    async with _tenant_session() as db:
        return await _hours(user, db)


def chat_link(s: Any, member: str, signal_id: str) -> str | None:
    """The chat of the item, or None. *s* is a bound sync session."""
    from sqlalchemy import text

    row = s.execute(text(_LINK_SQL), {"member": member, "signal_id": signal_id}).first()
    return None if row is None else row[0]


def lock_item(s: Any, member: str, item: StateItem, now: datetime,
              day: Day) -> tuple[str | None, bool]:
    """Lock the row of one item, and make it as ``seen`` when there is none.

    Answers its chat link, and whether this call made the row. The claim comes
    first, so of two opens of a new item the second waits for the first and
    then reads its link. An old row keeps its state."""
    from sqlalchemy import text

    params = {"member": member, "s0": item.signal_id, "k0": item.kind}
    values = f"({_BOUND_ORG}, :member, :s0, :k0, 'seen')"
    made = s.execute(text(_CLAIM_SQL.format(values=values)), params).first() is not None
    if made:
        new = next_row(None, item, now, day)
        assert new is not None  # a first sighting always writes
        s.execute(text(_UPSERT_SQL), {"member": member, "signal_id": item.signal_id,
                                      **{c: new[c] for c in COLUMNS}})
        return None, True
    row = s.execute(text(_LINK_SQL + " FOR UPDATE"),
                    {"member": member, "signal_id": item.signal_id}).first()
    return (None if row is None else row[0]), False


def set_chat_link(s: Any, member: str, signal_id: str, chat: str) -> None:
    """Point the item at *chat*, in the transaction that :func:`lock_item`
    opened. *chat* is an id that the server made in that transaction."""
    from sqlalchemy import text

    s.execute(text(_SET_LINK_SQL), {"member": member, "signal_id": signal_id, "chat": chat})


def settings_day(settings: Any) -> Day:
    """The ``Day`` of a member's settings row (``UserSettingsModel``): the
    zone, and the day hours kept inside 0 to 23 and 0 to 24. The one rule of
    :func:`_hours`, which the reminder loop also reads (WS-66 RM-2)."""
    return Day(zone_of(getattr(settings, "timezone", None)),
               _hour(getattr(settings, "day_start_hour", None), DEFAULT_DAY_START, 23),
               _hour(getattr(settings, "day_end_hour", None), DEFAULT_DAY_END, 24))


async def _hours(user: UserContext, db: Any | None) -> Day:
    """The zone and the day hours (§6.8 item 8). A member who holds
    ``feature:tasks`` reads them from ``get_user_settings``. Any other member
    reads the zone from the lens, with the column defaults."""
    if user.has_permission("feature:tasks"):
        from gateway.routes.tasks.settings import get_user_settings

        return settings_day(await get_user_settings(user=user))
    from gateway.routes.projects.personal import stored_zone

    zone = await stored_zone(db, user.email) if db is not None else None
    return Day(zone_of(zone))


async def _working_days(db: Any, user: UserContext) -> frozenset[int]:
    """The member's working days (``work_schedule.effective_schedule``): the
    directory row's schedule, or the org's policy for a member with none."""
    from gateway.routes.people.core import find_self_row
    from gateway.work_schedule import effective_schedule, load_policy, person_schedule

    policy = await load_policy(db)
    try:
        row = await find_self_row(db, user)
    except Exception as exc:
        logger.warning("shell.feed.state working days unknown",
                       extra={"error": type(exc).__name__})
        row = None
    schedule = person_schedule(policy, row) if row is not None else effective_schedule(
        policy, None)
    return frozenset(int(d) for d in schedule.get("days") or ()) or frozenset({1, 2, 3, 4, 5})


@dataclass(frozen=True)
class Applied:
    """What the state join gives the feed (WS-58 MD-5a, ``my_day_feed.md``
    §8.4 items 2 and 21).

    ``cards`` are the cards that stay. ``snooze_edge`` is the earliest
    ``snoozed_until`` of a time snooze that hides a card now: the instant
    that card comes back. ``day`` is the member's day as the join read it.
    ``ok`` is False when the read failed, so the read cache does not keep an
    answer in which every card reads as new. The snapshot of reach and of
    the briefs reads ``ok`` too (``reach.loop.snapshot``).

    ``cacheable`` is False when the read cache must not keep the answer for
    another reason: a fault of the learned path (LOOP-4a). It never changes
    ``ok``, so a learned fault never makes a snapshot incomplete. The read
    cache stores an answer only when both are True (``feed.feed_answer``).

    ``taught`` is what the join learned, and None with the org off
    ``MY_DAY_LEARN_ORGS`` or after a failed state read. ``acted`` holds the
    signal ids whose state row is ``acted``. The sentences of "Why am I seeing
    this" read both (LOOP-4b, ``feed_why.explain``).

    ``lowered`` is ``Learned.lowered``, and empty with the org off or after a
    fault. ``reach.loop.Snapshot.lowered`` carries it to the interrupt gate
    (LOOP-5, ``proactive_loop.md`` §7.3 L6).

    ``held`` holds the signal ids of the cards that the member's own snooze or
    dismiss hides now (WAIT-1a, :func:`held_ids`). ``feed.feed_answer`` sends
    the chat ones as ``hidden_chats``.
    """

    cards: list[dict[str, Any]]
    snooze_edge: datetime | None = None
    day: Day | None = None
    ok: bool = True
    cacheable: bool = True
    taught: Learned | None = None
    acted: frozenset[str] = frozenset()
    lowered: frozenset[str] = frozenset()
    held: frozenset[str] = frozenset()


def held_ids(cards: list[dict[str, Any]], rows: dict[str, dict[str, Any]],
             now: datetime) -> frozenset[str]:
    """The cards that the member hid, and that did not change since (WAIT-1a).
    It asks :func:`held`, the test of rules 1 and 2. A time snooze hides the
    card until its end, also after a change. So the set asks for the same
    fingerprint too: a new question in a chat takes its id out of the set, and
    the page then shows the question on the run's row. An expired card waits
    on nobody, so it is not in the set."""
    hidden = set()
    for c in cards:
        sid = c["signal_id"]
        row = rows.get(sid)
        if row is None or expired(c, now):
            continue
        fp = state_fp(sid, c.get("facts") or {})
        if row.get("fingerprint") == fp and held(row, fp, now):
            hidden.add(sid)
    return frozenset(hidden)


def snooze_edge(rows: dict[str, dict[str, Any]], now: datetime) -> datetime | None:
    """The earliest end of a time snooze still in force (§8.4 item 21). Rule 1
    hides each such card until that end. A snooze until a change has no
    time, so it has no edge."""
    ends = [until for until in (_instant(r.get("snoozed_until")) for r in rows.values()
                                if r.get("state") == "snoozed" and not r.get("snooze_on_change"))
            if until is not None and until > now]
    return min(ends) if ends else None


# ── What the feed learns (MD-9, LOOP-4a, ``proactive_loop.md`` §7.2) ─────────


def learn_allowed(organization_id: str | None) -> bool:
    """True when ``MY_DAY_LEARN_ORGS`` holds the org, or holds ``*``. Default
    OFF.

    The one reader of the flag. The org comes from the session, never from
    request input (R5). It reads ``get_settings()`` on each call, so a flag
    reload applies a change with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "my_day_learn_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def affinities(counts: Mapping[str, Mapping[str, Any]]) -> dict[str, int]:
    """The affinity of each kind (``feed_rank.affinity``), from the counts of
    ``feed_decide._habits``. A kind whose term is 0 is left out."""
    out: dict[str, int] = {}
    for kind, one in counts.items():
        value = feed_rank.affinity(one)
        if value:
            out[str(kind)] = value
    return out


def lowered_kinds(counts: Mapping[str, Mapping[str, Any]]) -> frozenset[str]:
    """The kinds that Reach lowers one class for the member (LOOP-5,
    ``proactive_loop.md`` §7.3 L1): each kind with a ``not_useful`` count of
    :data:`LOWER_AFTER` or more in ``feed_decide._habits``. No floor of shown
    cards applies, because each "Not useful" is an act of the member."""
    out: set[str] = set()
    for kind, one in counts.items():
        value = one.get("not_useful", 0)
        if isinstance(value, int) and not isinstance(value, bool) and value >= LOWER_AFTER:
            out.add(str(kind))
    return frozenset(out)


def lowered_key(member: str, feed_day: date) -> Any:
    """``key("my_day", "lowered", <member>, <feed day>)`` (L6). The caller
    binds the org with ``organization_scope``."""
    from acb_common.tenant_redis import key

    return key(cache.NAMESPACE, "lowered", member, feed_day.isoformat())


def _stored_lowered(raw: Any) -> frozenset[str] | None:
    """A stored set, or None when it is not one."""
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(value, list) or not all(isinstance(k, str) for k in value):
        return None
    return frozenset(value)


async def _day_lowered(org: str, member: str, feed_day: date) -> tuple[frozenset[str] | None, bool]:
    """The stored set of the day, and whether Redis answered. A miss is
    ``(None, True)``. A Redis fault is ``(None, False)`` (L6, L7)."""
    from acb_common.tenant_redis import get_tenant_redis, organization_scope

    try:
        with organization_scope(org):
            raw = await get_tenant_redis().get(lowered_key(member, feed_day))
    except Exception as exc:
        logger.warning("shell.feed lowered read failed", extra={"error": type(exc).__name__})
        return None, False
    return (_stored_lowered(raw) if raw else None), True


async def _keep_day_lowered(org: str, member: str, feed_day: date,
                            value: frozenset[str]) -> bool:
    """Store the set of the day with the life of the affinity. False on a
    Redis fault."""
    from acb_common.tenant_redis import get_tenant_redis, organization_scope

    try:
        with organization_scope(org):
            await get_tenant_redis().set(lowered_key(member, feed_day),
                                         json.dumps(sorted(value)), ex=AFFINITY_TTL_S)
    except Exception as exc:
        logger.warning("shell.feed lowered store failed", extra={"error": type(exc).__name__})
        return False
    return True


def affinity_key(member: str, feed_day: date) -> Any:
    """``key("my_day", "affinity", <member>, <feed day>)`` (P6). The caller
    binds the org with ``organization_scope``."""
    from acb_common.tenant_redis import key

    return key(cache.NAMESPACE, "affinity", member, feed_day.isoformat())


def _stored_affinity(raw: Any) -> dict[str, int] | None:
    """A stored day value, or None when it is not one. Each term is held
    inside -20 to +20 again, so a bad value can never move a card far."""
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(value, dict):
        return None
    top = feed_rank.AFFINITY_MAX
    return {str(k): max(-top, min(top, v)) for k, v in value.items()
            if isinstance(v, int) and not isinstance(v, bool) and v}


async def _day_affinity(org: str, member: str, feed_day: date) -> tuple[dict[str, int] | None, bool]:
    """The stored day value, and whether Redis answered. A miss is
    ``(None, True)``. A Redis fault is ``(None, False)`` (P6)."""
    from acb_common.tenant_redis import get_tenant_redis, organization_scope

    try:
        with organization_scope(org):
            raw = await get_tenant_redis().get(affinity_key(member, feed_day))
    except Exception as exc:
        logger.warning("shell.feed affinity read failed", extra={"error": type(exc).__name__})
        return None, False
    return (_stored_affinity(raw) if raw else None), True


async def _keep_day_affinity(org: str, member: str, feed_day: date,
                             value: Mapping[str, int]) -> bool:
    """Store the day value for 26 hours. False on a Redis fault."""
    from acb_common.tenant_redis import get_tenant_redis, organization_scope

    try:
        with organization_scope(org):
            await get_tenant_redis().set(affinity_key(member, feed_day),
                                         json.dumps(dict(value), sort_keys=True),
                                         ex=AFFINITY_TTL_S)
    except Exception as exc:
        logger.warning("shell.feed affinity store failed", extra={"error": type(exc).__name__})
        return False
    return True


async def _learn_read(member: str, *, counts: bool) -> tuple[list[str], dict[str, Any] | None]:
    """The member's stored mutes, and the counts of each kind when *counts*
    is True. One session of the seam, in the bound tenant. The prefs read is
    the one of ``prefs.py``, and the count read is ``feed_decide._habits``,
    the one read of the counts. A failure raises to :func:`learned`."""
    # prefs and feed_decide each import feed, and feed imports this module.
    from gateway.routes.shell import feed_decide, prefs

    async with _tenant_session() as db:
        row = await prefs._read(db, member)
        found = await feed_decide._habits(db, member) if counts else None
    stored = prefs.stored_prefs(row[0] if row is not None else None)
    return list(stored.get("mutes") or ()), found


async def _learn(user: UserContext, now: datetime, day: Day) -> Learned:
    from gateway.routes.shell.feed_decide import member_of

    member = member_of(user)
    org = str(user.organization_id or "")
    feed_day = day.feed_day(now)
    stored, redis_ok = await _day_affinity(org, member, feed_day)
    # L6: the lowered set lives beside the day value. A read that finds the
    # affinity and no set computes both again.
    kept, kept_ok = await _day_lowered(org, member, feed_day) if redis_ok else (None, False)
    fresh = redis_ok and kept_ok and (stored is None or kept is None)
    mutes, counts = await _learn_read(member, counts=fresh)
    if not fresh:
        # A hit of both, or a Redis fault. P6: a fault gives the affinity 0,
        # and L7: a fault gives the empty set.
        value: dict[str, int] = stored if stored is not None else {}
        return Learned(frozenset(mutes), value, ok=redis_ok and kept_ok,
                       lowered=kept if kept is not None else frozenset())
    # The first read of the member's day computes the day value and the set.
    value = affinities(counts or {})
    low = lowered_kinds(counts or {})
    ok = await _keep_day_affinity(org, member, feed_day, value)
    ok = await _keep_day_lowered(org, member, feed_day, low) and ok
    if not ok:
        value, low = {}, frozenset()
    return Learned(frozenset(mutes), value, ok=ok, lowered=low)


async def learned(user: UserContext, now: datetime, day: Day) -> Learned | None:
    """What the feed learned of the member, or None when the member's org is
    off ``MY_DAY_LEARN_ORGS``. With None, the read makes no other read and
    the join keeps its bytes (P5).

    Fail open, as the state read does (P5). A failed or slow prefs read or
    count read gives no mute and no affinity. A Redis fault gives the
    affinity 0 and keeps the mutes (P6). Each sets ``ok`` False here, and
    the state join then sets ``Applied.cacheable`` False. So the read cache
    keeps nothing, and the next read tries again. ``Applied.ok`` stays True.
    """
    if not learn_allowed(getattr(user, "organization_id", None)):
        return None
    try:
        return await asyncio.wait_for(_learn(user, now, day), LEARN_TIMEOUT_S)
    except Exception as exc:  # a timeout too: the same fallback
        logger.warning("shell.feed learn read failed", extra={"error": type(exc).__name__})
        return Learned(ok=False)


#: Seconds the concern read of My Day may take (PZ-57). The read runs beside
#: the providers (``feed.feed_answer``), so it adds nothing to the worst case.
CONCERN_TIMEOUT_S = 1.0


def concerns_on(user: UserContext) -> bool:
    """True when the concerns of the profile are on for the session's org
    (``assistant_profile.concerns_for``). It reads settings only, so the
    feed starts no read and opens no session with the flag off."""
    from acb_common.assistant_profile import concerns_for

    return concerns_for(getattr(user, "organization_id", None))


async def concern_read(user: UserContext) -> tuple[list[str], bool]:
    """:func:`concerns`, and True when the read worked (PZ-57 review P2).

    A failed or slow read gives ``([], False)``, so ``feed.feed_answer``
    serves its answer and does not store it. Then one short fault never keeps
    the order without the concerns in the My Day cache."""
    from acb_common.assistant_profile import member_concerns

    async def _read() -> list[str]:
        async with _tenant_session() as db:
            return await member_concerns(db, user.organization_id, user.email)

    try:
        return await asyncio.wait_for(_read(), CONCERN_TIMEOUT_S), True
    except Exception as exc:  # a timeout too: the same fallback
        logger.warning("shell.feed concern read failed", extra={"error": type(exc).__name__})
        return [], False


async def concerns(user: UserContext) -> list[str]:
    """The session member's own concerns, for the order of My Day (PZ-57,
    ``personalization.md`` §20.1 item 3).

    The read is ``assistant_profile.member_concerns``, the one reader, in a
    session of the seam. The org and the member come from the session's
    ``UserContext``, never from request input (R5). It fails open to no
    concern: a failed or slow read keeps the order of ``feed_rank.order``.
    ``feed_rank.by_concern`` uses the texts, and no text leaves the gateway.
    """
    found, _ok = await concern_read(user)
    return found


async def apply_state(user: UserContext, cards: list[dict[str, Any]],
                      now: datetime) -> Applied:
    """The state join of ``GET /shell/feed``. The read writes nothing.

    A failed read keeps the feed: every card reads as new, and the failure
    goes to the log. A blank My Day would cost more than a dismissed card
    that shows again for one poll. ``Applied.ok`` says so, and the read
    cache then keeps nothing, so it stays one poll.

    For an org in ``MY_DAY_LEARN_ORGS``, the join also takes what the feed
    learned (:func:`learned`). A failed state read learns nothing. A failed
    learned read sets ``cacheable`` False and leaves ``ok`` True, because the
    state read itself succeeded.
    """
    member = user.email or ""
    ids = [c["signal_id"] for c in cards]

    async def _read() -> tuple[Day, dict[str, dict[str, Any]]]:
        tasks_hours = user.has_permission("feature:tasks")
        day = await _hours(user, None) if tasks_hours else None
        async with _tenant_session() as db:
            if day is None:
                day = await _hours(user, db)
            return day, await _read_rows(db, member, ids)

    try:
        day, rows = await asyncio.wait_for(_read(), STATE_TIMEOUT_S)
    except Exception as exc:  # a timeout too: the same fallback
        logger.warning("shell.feed state read failed", extra={"error": type(exc).__name__})
        return Applied(join(cards, {}, Context(now, Day(ZoneInfo("UTC")))), ok=False)
    taught = await learned(user, now, day)
    acted = frozenset(sid for sid, row in rows.items() if row.get("state") == "acted")
    hides = held_ids(cards, rows, now)
    if taught is None:  # the org is off MY_DAY_LEARN_ORGS: the join of before
        return Applied(join(cards, rows, Context(now, day)), snooze_edge(rows, now), day,
                       acted=acted, held=hides)
    return Applied(join(cards, rows, Context(now, day), taught), snooze_edge(rows, now), day,
                   cacheable=taught.ok, taught=taught, acted=acted, lowered=taught.lowered,
                   held=hides)


async def snooze_day(user: UserContext) -> Day:
    """The member's day with the working days, as a snooze of :func:`write_state`
    reads it. ``reach/replies.py`` names the time of a LATER with it."""
    day = await _hours(user, None) if user.has_permission("feature:tasks") else None
    async with _tenant_session() as db:
        if day is None:
            day = await _hours(user, db)
        return Day(day.tz, day.start_hour, day.end_hour, await _working_days(db, user))


def _closed_past(old: dict[str, Any] | None, new: dict[str, Any], now: datetime,
                 since: datetime) -> bool:
    """True when the member already closed this card for longer than *new* does.

    A dismiss, or a snooze until a change, closes the card that the message shows.
    The card can change after the message, and the member then closes the newer one.
    So a row of after *since* counts with each fingerprint. A row of before counts
    with its own fingerprint only, because a changed card opened again."""
    if old is None or old.get("state") not in ("dismissed", "snoozed"):
        return False
    if old["state"] == "dismissed" or old.get("snooze_on_change"):
        at = _instant(old.get("updated_at"))
        return held(old, str(new["fingerprint"]), now) or (at is not None and at >= since)
    until, wanted = _instant(old.get("snoozed_until")), _instant(new["snoozed_until"])
    return until is not None and wanted is not None and until > wanted


async def write_state(user: UserContext, items: list[StateItem], now: datetime, *,
                      shown_at: datetime | None = None) -> int:
    """Write each item for the session's member, in one transaction. *shown_at* is
    when a WhatsApp message showed the cards. It leaves each card that the member
    closed (:func:`_closed_past`), because the message still shows it (WN-4 part B)."""
    from sqlalchemy import text

    member = user.email or ""
    tasks_hours = user.has_permission("feature:tasks")
    day = await _hours(user, None) if tasks_hours else None
    written = 0
    async with _tenant_session() as db:
        if day is None:
            day = await _hours(user, db)
        if any(i.action == "snooze" for i in items):
            day = Day(day.tz, day.start_hour, day.end_hour, await _working_days(db, user))
        # Claim, then lock, then write: the order that loses no first write.
        # ⚠️ A `restore` claims nothing. It writes no new row, so a claimed
        # placeholder would stay behind and read as an Updated card.
        claimed = await _claim_rows(db, member, [i for i in items if i.action != "restore"])
        rows = await _read_rows(db, member, [i.signal_id for i in items], lock=True)
        for sid in claimed:
            rows.pop(sid, None)  # a placeholder is no history
        final: dict[str, dict[str, Any]] = {}
        for item in items:
            new = next_row(rows.get(item.signal_id), item, now, day)
            if new is None or (shown_at is not None and _closed_past(
                    rows.get(item.signal_id), new, now, shown_at)):
                continue
            rows[item.signal_id] = final[item.signal_id] = new
            written += 1
        if final:
            await db.execute(text(_UPSERT_SQL), [
                {"member": member, "signal_id": sid, **{c: new[c] for c in COLUMNS}}
                for sid, new in sorted(final.items())])
    return written


@router.post("/feed/state")
async def post_feed_state(
    body: StateBody,
    user: UserContext = Depends(get_current_user),
) -> dict[str, int]:
    """Record what the member did with some cards (§6.8, the POST contract).
    The member is the session's. The body names no member and no org."""
    if not user.email:
        raise HTTPException(status_code=401, detail="Authentication required")
    if not body.items:
        return {"written": 0}
    try:
        written = await write_state(user, body.items, needs._now())
    except Exception as exc:
        logger.warning("shell.feed state write failed", extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail="unavailable") from exc
    if written:
        # After the commit, so the next read misses and sees the write
        # (MD-5a, §8.4 item 1). The session's org and member, never the body.
        await cache.bump_member(user.organization_id, user.email)
    return {"written": written}
