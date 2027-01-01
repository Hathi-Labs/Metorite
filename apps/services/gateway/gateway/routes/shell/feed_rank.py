"""The order of the My Day feed (``my_day_feed.md`` §7, WS-58 MD-1a).

The order is a score. Code owns time, and ``decide`` owns judgment::

    score = base(kind) + urgency + weight + affinity - fatigue

* ``base(kind)`` is the one table below. The five needs kinds start above
  every other kind, and among them the order is the needs feed's own
  (``needs.KIND_ORDER``). The fold of §4.5 reads it too: when one entity
  gives several kinds, the kind with the highest base is the card's kind.
* ``urgency`` grows as ``urgent_at`` comes near: +40 inside 2 hours, +60 when
  it passed. An overdue task adds 2 for each day late, to 20 at most. A
  model never does date arithmetic.
* ``weight`` is the OLD PATH until MD-6a: the task's D78 level, from the one
  server matrix (``acb_common.priority``), as a level from 0 to 4, times 6.
  A signal with no task level weighs 0. A card with ``promise_due`` on it
  adds 10 (MD-3d, §5.9 item 8).
* ``affinity`` is the member's own term for the main kind of the card (MD-9,
  LOOP-4a, ``proactive_loop.md`` §7.2 P1): ``trunc((acted - not_useful) /
  shown * 20)``, held between -20 and +20, and 0 for a kind shown fewer than
  5 times in 30 days. :func:`affinity` is the formula. The counts come from
  the one count read (``feed_decide._habits``), so only the state join adds
  the term (``state.join``), beside fatigue, and only for an org in
  ``MY_DAY_LEARN_ORGS``. With the org off, the term is 0. The join holds the
  term of a needs card at 0 or more (P3), because :func:`order` cuts each app
  by score before the group.
* ``fatigue`` is -8 for each visit of the day with no act, to -24 at most
  (MD-2a). Only the state knows the visits, so the state join subtracts it
  (``state.join``), after the fold and before the order.

The group comes from the old-path table of §4.3 until ``my_day.triage``
lands (MD-6a). A card takes the most urgent group of its main kind and of
every kind folded into it (``most_urgent``). Two of the four rules of §7 apply in MD-1a:

1. **The group comes first.** Inside a group, a card the member has not
   seen comes first (``state`` is ``new``, ``my_day_feed.md`` §6.8 item 6).
   Then the score orders the cards.
3. **Today's caps stay.** 15 cards for each app at most, and an approval
   takes only the room that the member's own work leaves (``YIELDING_KINDS``).

Rule 2 (a ``drop`` answer never hides a needs card) has no subject until
MD-6a, and rule 4 (the order holds while the member reads) is the client's
(MD-1b). Fence: ``tests/unit/test_feed_rank.py``.

**A concern moves a card up** (PZ-57, ``personalization.md`` §20.1 item 3).
:func:`by_concern` runs after :func:`order`, so the cut is already made and
the set of cards stays the same. Inside its group and its seen band, a card
whose title or why line holds a word of one of the member's concerns comes
first. The rest keep their order. Code matches the words, and no model runs.
The concerns come from ``assistant_profile.member_concerns``, the one reader.
With no concern, the list is the list of :func:`order`. Fence:
``tests/unit/test_concern_reads_no_access.py``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any

from acb_common.name_match import same_word, words
from acb_common.priority import CELL_META
from gateway.routes.shell.needs import (
    ASKING_NOTIFICATIONS,
    PER_APP,
    YIELDING_KINDS,
    _instant,
)

#: The groups, in the order the feed shows them (§4.3). MD-1 fills the first
#: four. MD-2a fills ``later`` (the state join), and MD-2c fills ``handled``.
GROUPS: tuple[str, ...] = ("now", "needs_you", "ready", "fyi", "later", "handled")

#: base(kind). ⚠️ The fixed seed of ``test_feed_rank.py`` holds this table: a
#: change here changes the order, and the seed must change with it.
BASE: dict[str, int] = {
    # The needs kinds, in the needs feed's own order (KIND_ORDER).
    # AO-2: the AI vendor alert of the operator org's admins. It gives no feed
    # signal, so no card holds it today. The row keeps the needs order of
    # KIND_ORDER, where it sits before `overdue`.
    "provider_alert": 66,
    "overdue": 63,
    # STU-E9c-1: a Studio record whose timer ends soon. It sits between
    # `overdue` and `approval`, as in KIND_ORDER. It gives no feed signal, so
    # no card holds it today.
    "timer_soon": 61,
    "approval": 59,
    # WS-STU I8b-1b: a member asks an admin to connect a provider. It sits
    # between `approval` and `due_today`, as in KIND_ORDER. It gives no feed
    # signal, so no card holds it today.
    "connection_ask": 57,
    # WS-STU I10a-2b: an org connection that an app needs broke. It sits
    # between `connection_ask` and `due_today`, as in KIND_ORDER. It gives no
    # feed signal, so no card holds it today.
    "connection_broken": 56,
    # LCJ-5: a connection of the org that needs an admin. It sits right after
    # `connection_broken` in KIND_ORDER, and it ties at 56, so the stable sort
    # keeps that order. The cards are the member's own mailbox and calendar
    # (OB-16a). The row of the org gives no feed signal.
    "connection_attention": 56,
    # CSY-12: an MCP server that stopped answering the chat. It sits after
    # `connection_attention` and before `due_today`, as in KIND_ORDER. It gives
    # no feed signal, so no card holds it today. It ties at 56 too, and the
    # stable sort keeps the order of KIND_ORDER.
    "server_down": 56,
    "due_today": 55,
    "notification": 51,
    # CRM-FORMS S8: a record that holds an open form task of the member. It
    # sits between `notification` and `needs_reply`, as in KIND_ORDER. It
    # gives no feed signal, so no card holds it today.
    "form_record": 49,
    # WN-6: an invite to link WhatsApp. It sits between `form_record` and
    # `needs_reply`, as in KIND_ORDER.
    "whatsapp_invite": 48,
    "needs_reply": 47,
    # WS-66 RM-2b (calendar_events_reminders.md §5.6 RM-2b item 4): the
    # reminder kinds are needs kinds. They sit below the five others and
    # above `agent_asks` (43), so the five bases rose by 3 to make room.
    "reminder_due": 46,
    "reminder_check": 45,
    "reminder_unconfirmed": 44,
    # The Calendar kinds of MD-1 (§5.1) and the MD-3 kinds (§5.9 item 2),
    # each below every needs kind. MD-3c adds the rows of all eleven MD-3
    # kinds at once, so MD-3d to MD-3f add only their providers. This table
    # is also the vocabulary of kinds that the prefs accept (``prefs.py``).
    "agent_asks": 43,
    # WS-ALN ALN-2b: a question that waits on the member by name. It ties
    # with `agent_asks`, which also waits on an answer.
    "decision": 43,
    # WS-55 EA-18c: the agent questions that wait on the member (the "For me"
    # list of Projects). It ties with `decision`, which also waits on an answer.
    "agent_questions": 43,
    # IDLE-6d (agent_coordination.md §3.12.21): the idle work of the machines.
    # It waits on a person but asks for no answer now, so it sits below
    # `agent_questions` and ties with `promise_due`.
    "idle_work": 42,
    # BRAIN-11 (ai_studio_rows/BRAIN-11.md): a Studio record that is late and
    # waits on the member. It ties with a promise that the member made.
    "record_late": 42,
    # WN-5 PR 2 (email_app_master_plan.md §28.9): a mail that I must know
    # about. Below `needs_reply` (47), so that kind leads the card of the same
    # thread. Below each kind that waits on an answer, and it ties with a promise.
    "email_notify": 42,
    "promise_due": 42,
    "crm_followup_due": 41,
    # NDG-2 (proactive_reach.md §19.2): a question that got too old to answer.
    # No run waits on it, so it sits below the live questions (43).
    "agent_ask_expired": 41,
    "block_overlap": 40,
    "absent_on_due": 39,
    "unblocked": 38,
    "waiting_quiet": 37,
    "block_soon": 36,
    "no_answer": 35,
    "deal_close_passed": 34,
    "deal_quiet": 33,
    # CRM-M7 item 3: the one row "N deals wait too long", for Needs you. It sits
    # above the single cards it sums, so the cap of 15 never cuts the row.
    "deals_waiting": 34,
    "day_overbooked": 32,
    "stale_next": 30,
    "no_plan_yet": 28,
    "colleague_out": 26,
    # PW-1 (proactive_agent.md §13.6): the one offer "Draft follow-ups for
    # me". A suggestion, so it sits below every MD-3 kind and above the
    # digest.
    "followup_offer": 25,
    # WS-53 CRM-Q28 item 14: the weekly CRM digest is ready. A thing to
    # know, so it sits below every MD-3 kind.
    "digest_ready": 24,
    # ORG-USAGE-4a (launch_surface.md §12.8): the totals of last week for an
    # admin, on a Monday. A thing to know, between the CRM digest and the
    # open questions of the CRM.
    "usage_week": 23,
    # WS-53 CRM-Q32-4: the CRM holds a new question about the data of the
    # org, for a CRM admin. One card a day at most, below `digest_ready`.
    "crm_open_questions": 22,
    # WS-61 KB-9a: a question that two members asked and Knowledge could
    # not answer, for a manager of Knowledge. A thing to know, below every
    # other kind.
    "kb_gap": 20,
    # WS-61 KB-9b: a page of the member is past its review date, and a page
    # that another author published in the last day. Things to know. The
    # review sits above the gap, and the new page sits below it.
    "doc_needs_review": 21,
    "doc_shared_with_me": 19,
    # WS-61 KB-9b slice 2: a source that the member connected stopped syncing.
    # Above every kind of Knowledge and the stale task (30), below the
    # overbooked day (32).
    "source_sync_failed": 31,
}

#: The urgency terms (§7).
SOON = timedelta(hours=2)
URGENT_SOON = 40
URGENT_PASSED = 60
LATE_PER_DAY = 2
LATE_MAX = 20

#: The fatigue terms (§7): -8 for each visit with no act, to -24 at most.
FATIGUE_PER_VISIT = 8
FATIGUE_MAX = 24

#: The affinity terms (§7, ``proactive_loop.md`` §7.2 P1): the share of acts
#: less "Not useful", times 20, from -20 to +20. A kind shown fewer than 5
#: times gets 0, because the prior is 0 until LOOP-7 (§7.4 there).
AFFINITY_SCALE = 20
AFFINITY_MAX = 20
AFFINITY_MIN_SHOWN = 5

#: The weight of one level (§7: "the level from 0 to 4, times 6").
WEIGHT_STEP = 6
#: The old path adds this for a promise on the card (§7, §5.9 item 8, MD-3d).
PROMISE_WEIGHT = 10
#: The old path adds this for a Needs Reply thread with the approval mark
#: (APR-3, ``email_app_master_plan.md`` §26.4 item 4). It sits beside the
#: promise term, outside ``feed_decide.old_level``, so a judged weight keeps
#: it. 47 + 6 = 53: above a notification (51), below a task due today (55).
APPROVAL_WEIGHT = 6
#: The old path adds this for a mail that I must know about NOW (WN-5,
#: ``email_app_master_plan.md`` §28.9). 42 + 8 = 50: above a plain
#: ``needs_reply`` (47), so 15 old threads never cut it from the ``PER_APP``
#: places of the email app. The base stays 42, so ``needs_reply`` still leads
#: the card of the same thread. A ``brief`` answer adds nothing.
NOTICE_WEIGHT = 8
#: The D78 level of each cell, mapped onto 0 to 4 by its rank:
#: ``round((7 - rank) * 4 / 6)``. Rank 1 (Critical) is 4, and rank 7 (Low
#: Priority) is 0. Written out so the table reads at a glance.
LEVEL_BY_CELL: dict[str, int] = {
    "critical": 4,
    "urgent": 3,
    "high-leverage": 3,
    "important": 2,
    "quick-leverage": 1,
    "speculative-bet": 1,
    "low-priority": 0,
}



def base(kind: str) -> int:
    """The fixed number of a kind. An unknown kind raises, so a provider
    that adds a kind must add its row here in the same change."""
    return BASE[kind]


def urgency(kind: str, facts: dict[str, Any], urgent_at: Any, now: datetime) -> int:
    """+40 inside 2 hours of ``urgent_at``, +60 once it passed, plus 2 for
    each day an overdue task is late, to 20 at most."""
    points = 0
    at = _instant(urgent_at)
    if at is not None:
        if at <= now:
            points = URGENT_PASSED
        elif at - now <= SOON:
            points = URGENT_SOON
    if kind == "overdue":
        late = facts.get("days_late")
        if isinstance(late, int) and not isinstance(late, bool) and late > 0:
            points += min(LATE_MAX, LATE_PER_DAY * late)
    return points


def weight(facts: dict[str, Any], kinds: Iterable[str] = ()) -> int:
    """The old path of ``my_day.weight``: the task's D78 level, times 6, and
    10 more when ``promise_due`` is one of ``kinds``, the main kind of the
    card or a folded one (§7, §5.9 item 8, MD-3d).

    ``kinds`` is empty by default, so a caller that asks only for the level
    (``feed_decide.old_level``) gets the level. A card with no promise gets
    the weight it had before MD-3d.

    APR-3: 6 more (:data:`APPROVAL_WEIGHT`) when ``needs_reply`` is one of
    ``kinds`` and the fact ``approval_ask`` is True. Only a read with the
    flag on gives that fact, so with the flag off each weight stays.

    WN-5: 8 more (:data:`NOTICE_WEIGHT`) when ``email_notify`` is one of
    ``kinds`` and the fact ``notify`` is ``now``. An approval mark and a
    notice speak of one mail, so the larger of the two counts, never both."""
    kinds = tuple(kinds)
    cell = facts.get("priority")
    level = LEVEL_BY_CELL[cell] * WEIGHT_STEP if cell in CELL_META else 0
    marked = "needs_reply" in kinds and facts.get("approval_ask") is True
    notice = "email_notify" in kinds and facts.get("notify") == "now"
    return (level + (PROMISE_WEIGHT if "promise_due" in kinds else 0)
            + max(APPROVAL_WEIGHT if marked else 0, NOTICE_WEIGHT if notice else 0))


def _count(counts: Mapping[str, Any], name: str) -> int:
    value = counts.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, value)


def affinity(counts: Mapping[str, Any] | None) -> int:
    """The member's affinity for one kind, from its counts over 30 days
    (``{"shown", "acted", "not_useful"}``, the shape of
    ``feed_decide._habits``). P1 of ``proactive_loop.md`` §7.2:

    ``trunc((acted - not_useful) / shown * 20)``, held between -20 and +20.
    A kind shown fewer than 5 times gives 0, and so do no counts. Integer
    arithmetic, so 5 shown, 0 acted and 3 "Not useful" give exactly -12.
    """
    if not counts:
        return 0
    shown = _count(counts, "shown")
    if shown < AFFINITY_MIN_SHOWN:
        return 0
    net = (_count(counts, "acted") - _count(counts, "not_useful")) * AFFINITY_SCALE
    value = abs(net) // shown  # the truncation toward 0
    return max(-AFFINITY_MAX, min(AFFINITY_MAX, -value if net < 0 else value))


def fatigue(visits: int) -> int:
    """8 for each visit of the day with no act, to 24 at most (§7)."""
    return min(FATIGUE_MAX, FATIGUE_PER_VISIT * max(0, int(visits)))


def score(kind: str, facts: dict[str, Any], urgent_at: Any, now: datetime,
          kinds: Iterable[str] = ()) -> int:
    """The score with no state: base + urgency + weight. The state join adds
    the member's ``affinity`` and subtracts ``fatigue`` (``state.join``),
    because only the state knows the member. ``kinds`` are every kind on the
    card, for the promise term of ``weight``."""
    return base(kind) + urgency(kind, facts, urgent_at, now) + weight(facts, kinds)


def _is_day(value: Any, today: date) -> bool:
    return str(value or "") == today.isoformat()


def _due_within_soon(facts: dict[str, Any], now: datetime) -> bool:
    """The due time is 0 to 2 hours away: not passed, and not later."""
    due = _instant(facts.get("due_at"))
    return due is not None and timedelta(0) <= due - now <= SOON


def group(kind: str, facts: dict[str, Any], now: datetime, today: date) -> str:
    """The old-path group of a kind (§4.3, and §5.9 item 3 for MD-3).
    ``today`` is the member's own date. An unknown kind raises, as ``base``
    does."""
    if kind in ("overdue", "due_today", "approval", "needs_reply", "no_plan_yet",
                "waiting_quiet", "source_sync_failed", "absent_on_due", "no_answer",
                "deal_close_passed", "agent_asks", "decision", "agent_questions",
                "provider_alert", "connection_ask", "idle_work", "timer_soon",
                "connection_broken", "form_record", "connection_attention",
                "server_down", "record_late", "agent_ask_expired", "whatsapp_invite"):
        # NDG-2: a question that got too old still needs the member: ask again.
        # A due date is a day, so no hour moves a due task into Now (RX-5).
        # AO-2: an AI vendor alert waits on an admin of the operator org.
        # WS-STU I8b-1b: a connection ask waits on an admin of the org.
        # IDLE-6d: the idle work of the machines waits on a person.
        # STU-E9c-1: a timer that ends soon waits on the member it names.
        # WS-STU I10a-2b: a broken connection waits on its owner and the app owners.
        # CSY-12: an MCP server that stopped answering waits on its admin.
        # CRM-FORMS S8: a form task waits on the owner of the post.
        # LCJ-5: a connection that needs an admin waits on an admin of the org.
        # OB-16a: the member's own mailbox or calendar waits on the member.
        # BRAIN-11: a late Studio record waits on the member that it names.
        # WN-6: an invite to link WhatsApp waits on the invited member.
        return "needs_you"
    if kind in ("unblocked", "followup_offer"):
        # PW-1: the offer is work that Mira can prepare, so it is ready.
        return "ready"
    if kind in ("stale_next", "deal_quiet", "colleague_out", "digest_ready", "kb_gap",
                "doc_needs_review", "doc_shared_with_me", "usage_week"):
        # ORG-USAGE-4a: the weekly totals are a thing to know for an admin.
        return "fyi"
    if kind == "deals_waiting":
        return "needs_you"  # CRM-M7 item 3: the member sets the next steps.
    if kind == "crm_open_questions":
        # CRM-Q32-4: needs you while a question about money is open.
        return "needs_you" if facts.get("money") is True else "fyi"
    if kind == "email_notify":
        # WN-5: `now` is "within the hour", and `brief` is "today".
        return "now" if facts.get("notify") == "now" else "needs_you"
    if kind in ("promise_due", "crm_followup_due"):
        return "now" if _due_within_soon(facts, now) else "needs_you"
    if kind == "notification":
        return "needs_you" if facts.get("notification") in ASKING_NOTIFICATIONS else "fyi"
    if kind in ("block_soon", "reminder_due"):
        return "now"
    if kind in ("reminder_check", "reminder_unconfirmed"):
        # WS-66 RM-2: each one asks the member for an answer.
        return "needs_you"
    if kind == "block_overlap":
        return "now" if _is_day(facts.get("overlap_day"), today) else "needs_you"
    if kind == "day_overbooked":
        return "needs_you" if _is_day(facts.get("day"), today) else "fyi"
    raise KeyError(kind)


def most_urgent(groups: list[str]) -> str:
    """The most urgent of some groups, in the order now > needs_you > ready >
    fyi (§4.5). A card takes the most urgent group of all its kinds, so a
    folded block that starts soon keeps the card in Now."""
    return min(groups, key=GROUPS.index)


def _sort_key(card: dict[str, Any]) -> tuple[int, int, int, float, str]:
    # Rule 1: the group first. Then a new card before a seen one (§6.8 item
    # 6, §6.5 step 1). A card with no state yet reads as new. Then the higher
    # score, then the older time (a card with no time goes last), then the
    # id, so a tie has one order on every load.
    at = _instant(card.get("at"))
    unseen = 0 if card.get("state", "new") == "new" else 1
    return (GROUPS.index(card["group"]), unseen, -int(card["score"]),
            at.timestamp() if at is not None else float("inf"), str(card["signal_id"]))


def order(cards: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """The feed's order and cut (§7 rules 1 and 3).

    Each app gives ``PER_APP`` cards at most, its best first. An approval
    takes only the room the member's own cards leave inside ``limit``, the
    rule of ``needs._fit``.
    """
    per_app: dict[str, int] = {}
    kept: list[dict[str, Any]] = []
    for card in sorted(cards, key=lambda c: (-int(c["score"]), _sort_key(c))):
        seen = per_app.get(card["app"], 0)
        if seen >= PER_APP:
            continue
        per_app[card["app"]] = seen + 1
        kept.append(card)
    own = sorted((c for c in kept if c["kind"] not in YIELDING_KINDS), key=_sort_key)[:limit]
    rest = sorted((c for c in kept if c["kind"] in YIELDING_KINDS),
                  key=_sort_key)[:max(0, limit - len(own))]
    return sorted(own + rest, key=_sort_key)



#: A word of a concern counts for a match only with this many letters or
#: more (PZ-57). A shorter word ("of", "the", "due") matches too many cards.
CONCERN_MIN_LETTERS = 4
#: Common words of four letters or more that name no topic. A concern such
#: as "watch the invoices from Acme" matches on "invoices" and "acme" only.
CONCERN_STOP_WORDS = frozenset({
    "about", "after", "again", "also", "always", "been", "before", "being", "does",
    "from", "have", "into", "just", "keep", "like", "make", "more", "much", "need",
    "only", "over", "some", "such", "than", "that", "their", "them", "then", "there",
    "these", "they", "this", "those", "very", "want", "watch", "what", "when", "where",
    "which", "while", "will", "with", "worry", "would", "your",
})


def concern_words(concerns: Iterable[str]) -> frozenset[str]:
    """The words of *concerns* that may match a card (PZ-57): each word of
    ``name_match.words`` with :data:`CONCERN_MIN_LETTERS` letters or more,
    and not in :data:`CONCERN_STOP_WORDS`."""
    out: set[str] = set()
    for concern in concerns:
        out.update(w for w in words(concern)
                   if sum(ch.isalpha() for ch in w) >= CONCERN_MIN_LETTERS
                   and w not in CONCERN_STOP_WORDS)
    return frozenset(out)


def matches_concern(card: Mapping[str, Any], topics: frozenset[str]) -> bool:
    """True when a word of the card's title or why line is one of *topics*,
    or its plural (``name_match.same_word``). A plain code match."""
    if not topics:
        return False
    found = words(card.get("title")) + words(card.get("why"))
    return any(same_word(topic, word) for topic in topics for word in found)


def by_concern(cards: list[dict[str, Any]], concerns: Iterable[str]) -> list[dict[str, Any]]:
    """The cards of :func:`order`, with each card that matches a concern
    first inside its group and its seen band (PZ-57).

    The same cards in, the same cards out: no card is added or removed, and
    no card changes. The sort is stable, so the order of :func:`order` holds
    among the matched cards and among the rest. With no concern word, the
    answer is *cards* itself, so the bytes of the feed do not change."""
    topics = concern_words(concerns)
    if not topics:
        return cards

    def _key(card: dict[str, Any]) -> tuple[int, int, int]:
        unseen = 0 if card.get("state", "new") == "new" else 1
        return (GROUPS.index(card["group"]), unseen,
                0 if matches_concern(card, topics) else 1)

    return sorted(cards, key=_key)
