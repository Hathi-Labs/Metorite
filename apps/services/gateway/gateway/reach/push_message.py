"""The web push message of a reminder (WS-66 RE-9a).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §5.6 "Settled
2026-10-30 (RE-9)", decision 4.

``build`` is a pure function. It reads no database and no flag, and it sends
nothing. RE-9b calls it from the send step. The result is the one
``push.sender.PushMessage``, and the service worker
(``public/sw.js``) reads its ``title``, ``body``, ``url``, ``tag`` and
``renotify``, and the ``reminder_id`` and ``kind`` that RX-4 adds. So the org name
goes in ``body``. The worker shows the Done and "In 1 hour" buttons for a
``reminder_due`` or ``reminder_check`` push, and the buttons call the reminder
routes.

**A replacement alerts.** One reminder has one tag, and the summary has one tag
for all days, so a new push takes the place of an older one on the device. By
the Notifications standard, that replacement makes no sound unless the push
sets ``renotify``. So each push of this module sets it. Without it, a check-back
that replaces a fired reminder arrives silent.

* **Shown:** the title is the reminder title and its time in the zone of the
  row. The body is the org name.
* **Hidden** (``hide_push_details`` on, for a shared device): the title is
  ``HIDDEN_TITLE`` and the body is the org name. No title or time text is in
  the payload. The url, ``reminder_id`` and ``kind`` still hold the reminder
  id, which is a UUID, and the card kind. Neither says anything.

**The morning summary** (RX-5, ``calendar_events_reminders.md`` §5.11).
:func:`build_due` makes the push of ``reach/due_push.py``. It is no reminder,
so it has no reminder id and stays out of :data:`KINDS`. The title gives the
counts and the body gives the first title. With the details hidden, the body
is the org name: a count says nothing about a task.

**The morning push of the groups** (TC-9d, ``team_chats.md`` §7.13.5).
:func:`build_groups` makes the push of ``reach/groups_push.py``. It takes numbers
and the org only. So it holds no text, no name and no group, and a hidden push
is the same push.

**An interrupt** (PUSH-ASK, task 4960, ``calendar_events_reminders.md``
§10.5). :func:`build_interrupt` makes the push of one bell row of an interrupt
kind: an agent question, a decision, an assignment or a mention. The title is
the task title. The body is a fixed phrase of the bell kind and the org name.
No comment text, no question text and no actor name is in the payload. With
the details hidden, the title is :data:`HIDDEN_INTERRUPT_TITLE`. A tap opens
the task (:func:`task_url`). It is no reminder, so it has no reminder id and
stays out of :data:`KINDS`.

Fence: ``tests/unit/test_reach_push_message.py`` and
``tests/unit/test_interrupt_push.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from acb_common.brand import branded

from gateway.push.sender import PushMessage, Urgency

#: The title when the member hides the details on the lock screen.
HIDDEN_TITLE = branded("Metorite: a reminder")

#: The longest reminder title in a push title. A long title would fill the
#: lock screen, and the device cuts it anyway.
TITLE_CLIP = 80

#: The urgency and the time to live (seconds) of each kind. The push service
#: holds an undelivered message for the TTL. A due reminder is time-bound, so
#: it expires in one hour. A check-back lives longer, and the unconfirmed
#: notice is the least urgent.
_KINDS: dict[str, tuple[Urgency, int]] = {
    "reminder_due": ("high", 3600),
    "reminder_check": ("normal", 4 * 3600),
    "reminder_unconfirmed": ("low", 12 * 3600),
}

#: The kinds this builder knows. ``tests/unit/test_reach_push_message.py``
#: pins it to ``REMINDER_KINDS`` of the needs path (``routes/shell/needs.py``).
KINDS = frozenset(_KINDS)

#: The kind of the morning summary of due tasks (RX-5).
DUE_SUMMARY = "due_summary"
#: Seconds that a summary stays useful. It holds the morning, and a day start
#: missed by more than this plans nothing (``push_channel.too_late``).
DUE_TTL_S = 4 * 3600
#: A new summary replaces yesterday's on the device, so summaries do not stack.
DUE_TAG = "due-summary"
#: The kind of the morning push of the team chats (TC-9d).
GROUPS_SUMMARY = "groups_summary"
#: The two morning pushes. Each one waits for the reminders of its tick.
SUMMARIES = frozenset({DUE_SUMMARY, GROUPS_SUMMARY})
#: My Day is the home of the app.
MY_DAY_URL = "/"


#: The outbox kind of an interrupt push (PUSH-ASK). The CHECK of migration
#: 266 already allows it, and the WhatsApp reads name ``channel =
#: 'whatsapp'``, so a push row of this kind never counts in their budget.
INTERRUPT = "interrupt"
#: Seconds that an interrupt push stays useful. A question that waits longer
#: is in the bell and in Needs you.
INTERRUPT_TTL_S = 4 * 3600
#: The title when the member hides the details on the lock screen.
HIDDEN_INTERRUPT_TITLE = branded("Metorite: something needs you")
#: The fixed phrase of each bell kind that sends an interrupt push. It names
#: what happened and never quotes the task, the comment or the actor.
INTERRUPT_WORDS: dict[str, str] = {
    "agent_question": "An agent asked you a question",
    "decision": "A decision waits on you",
    "assigned": "You were assigned this task",
    "mention": "You were mentioned on this task",
}


#: The title of a mail push when the member hides the details (task 6997).
HIDDEN_MAIL_TITLE = branded("Metorite: an email you asked about")


def ttl_of(kind: str) -> int:
    """The time to live of *kind*, in seconds. The send step of RE-9b skips a
    planned row older than this (``reach/push_channel.py``), so a late retry
    never sends a push that the push service would already drop."""
    if kind in SUMMARIES:
        return DUE_TTL_S
    if kind == INTERRUPT:
        return INTERRUPT_TTL_S
    if kind not in _KINDS:
        raise KeyError(kind)
    return _KINDS[kind][1]


def task_url(task_id: str, org_id: str | None) -> str:
    """The tap target of an interrupt: the task, as the bell opens it. ``org=``
    names its organization, because the tap can land while another account of
    the browser is active (MT-1k, "Org-aware links"). With no *org_id*, the
    link has no ``org``."""
    url = f"/projects?task={quote(str(task_id), safe='')}"
    return f"{url}&org={quote(str(org_id), safe='')}" if org_id else url


def reminder_url(reminder_id: str) -> str:
    """The tap target: a path on this app (``PushMessage.payload`` checks it)."""
    return f"/chat?reminder={quote(str(reminder_id), safe='')}"


def _zone(name: Any) -> ZoneInfo | None:
    try:
        return ZoneInfo(str(name)) if name else None
    except Exception:  # an unknown zone falls back to UTC
        return None


def _local(fire_at: Any, tz: Any) -> datetime | None:
    if isinstance(fire_at, str):
        try:
            fire_at = datetime.fromisoformat(fire_at)
        except ValueError:
            return None
    if not isinstance(fire_at, datetime):
        return None
    if fire_at.tzinfo is None:
        fire_at = fire_at.replace(tzinfo=UTC)
    return fire_at.astimezone(_zone(tz) or UTC)


def _clock(at: datetime) -> str:
    """``9:30 AM``: no leading zero, and no strftime flag that differs by OS."""
    hour = at.hour % 12 or 12
    return f"{hour}:{at.minute:02d} {'AM' if at.hour < 12 else 'PM'}"


def build(kind: str, reminder: Mapping[str, Any], org_name: str,
          hide_details: bool) -> PushMessage:
    """The push of one reminder.

    ``reminder`` holds ``id``, ``title``, ``fire_at`` and ``tz``. ``org_name``
    names the org, so a device with several accounts shows whose reminder it is.
    """
    if kind not in _KINDS:
        raise KeyError(kind)
    urgency, ttl = _KINDS[kind]
    rid = str(reminder["id"])
    org = (org_name or "").strip() or branded("Metorite")
    if hide_details:
        title = HIDDEN_TITLE
    else:
        text = " ".join(str(reminder.get("title") or "").split()) or "Reminder"
        if len(text) > TITLE_CLIP:
            text = text[: TITLE_CLIP - 1].rstrip() + "…"
        at = _local(reminder.get("fire_at"), reminder.get("tz"))
        title = f"{text} at {_clock(at)}" if at is not None else text
    return PushMessage(title=title, body=org, url=reminder_url(rid), tag=rid,
                       urgency=urgency, ttl=ttl, reminder_id=rid, kind=kind, renotify=True)


def due_title(due_today: int, overdue: int, *, capped: bool = False) -> str:
    """``3 due today, 1 overdue``. A count of 0 stays out. A read that stopped
    at its cap saw a floor and does not know the split, so it says so."""
    if capped:
        return f"{due_today + overdue}+ due or overdue"
    parts = [f"{n} {words}" for n, words in ((due_today, "due today"), (overdue, "overdue"))
             if n > 0]
    return ", ".join(parts)


def build_due(*, due_today: int, overdue: int, first_title: str, org_name: str,
              hide_details: bool, capped: bool = False) -> PushMessage:
    """The morning summary: the counts, then the first title and ``and 2
    more``. A tap opens My Day. With the details hidden, the body is the org
    name and no task title is in the payload."""
    if hide_details:
        body = (org_name or "").strip() or branded("Metorite")
    else:
        body = " ".join(str(first_title or "").split()) or "A task"
        if len(body) > TITLE_CLIP:
            body = body[: TITLE_CLIP - 1].rstrip() + "…"
        more = due_today + overdue - 1
        if more > 0:
            body = f"{body} and {more}{'+' if capped else ''} more"
    return PushMessage(title=due_title(due_today, overdue, capped=capped), body=body,
                       url=MY_DAY_URL, tag=DUE_TAG, urgency="normal", ttl=DUE_TTL_S,
                       renotify=True)


def _counted(n: int, one: str) -> str:
    return f"{n:,} {one}" if n == 1 else f"{n:,} {one}s"


def build_groups(*, messages: int, groups: int, open_points: int, org_name: str,
                 org_id: str) -> PushMessage:
    """The morning push of the team chats: counts and the name of the member's
    own org. A tap opens the Daily brief on the tab Yesterday, in that org. The
    tag names the org, so the push of one org never replaces that of another."""
    counts = f"{_counted(messages, 'message')} in {_counted(groups, 'group')}"
    if open_points > 0:
        counts = f"{counts}, {_counted(open_points, 'open point')}"
    org = (org_name or "").strip() or branded("Metorite")
    return PushMessage(
        title="Your groups yesterday", body=f"{counts} · {org}",
        url=f"/team-chats?brief=yesterday&org={quote(str(org_id), safe='')}",
        tag=f"groups-summary-{org_id}", urgency="normal", ttl=DUE_TTL_S, renotify=True)


def build_interrupt(bell_kind: str, *, notification_id: str, task_id: str,
                    task_title: str, org_name: str, hide_details: bool,
                    org_id: str | None) -> PushMessage:
    """The push of one interrupt bell row (PUSH-ASK). The title is the task
    title, and the body is the phrase of *bell_kind* and the org name. The tag
    is the bell row, so two questions stay two notifications. With the details
    hidden, no task text is in the payload."""
    if bell_kind not in INTERRUPT_WORDS:
        raise KeyError(bell_kind)
    org = (org_name or "").strip() or branded("Metorite")
    if hide_details:
        title, body = HIDDEN_INTERRUPT_TITLE, org
    else:
        title = " ".join(str(task_title or "").split()) or "A task"
        if len(title) > TITLE_CLIP:
            title = title[: TITLE_CLIP - 1].rstrip() + "…"
        body = f"{INTERRUPT_WORDS[bell_kind]} · {org}"
    return PushMessage(title=title, body=body, url=task_url(task_id, org_id),
                       tag=f"interrupt-{notification_id}", urgency="high",
                       ttl=INTERRUPT_TTL_S, renotify=True)


def build_batch(*, items: int, org_name: str, org_id: str | None) -> PushMessage:
    """The one push after a pause (NDG-6, ``proactive_reach.md`` §19.4). It
    holds a count and the org, so a hidden push is the same push. A tap opens My
    Day of that org, and not a chat (D276)."""
    org = (org_name or "").strip() or branded("Metorite")
    url = f"{MY_DAY_URL}?org={quote(str(org_id), safe='')}" if org_id else MY_DAY_URL
    if items <= 0:  # only a morning summary waited
        title = "Your day is ready"
    else:
        title = "1 thing needs you" if items == 1 else f"{items:,} things need you"
    return PushMessage(title=title, body=f"While you paused · {org}", url=url,
                       tag=f"pause-batch-{org_id or ''}", urgency="normal",
                       ttl=INTERRUPT_TTL_S, renotify=True)


#: What the member can do with one card, by its kind (NDG-5). No act goes out from
#: the push itself: a tap opens the item, and the member decides there.
CARD_WORDS: dict[str, str] = {
    "needs_reply": "Open it to reply",
    "approval": "Ready for your decision",
    "decision": "Ready for your decision",
    "agent_asks": "The chat waits for your answer",
    "agent_questions": "An agent waits for your answer",
    "block_soon": "Open it to prepare",
}
CARD_DEFAULT_WORDS = "Open it to see more"
DRAFT_WORDS = "A draft is ready to check"
#: A push about a block that starts soon is no use after the start.
BLOCK_TTL_S = 15 * 60


def build_cards(cards: list[dict[str, Any]], *, now: datetime, org_name: str,
                hide_details: bool, org_id: str | None, tag: str) -> PushMessage:
    """The push of the interrupt cards of one member (NDG-5, §19.1). *cards* must
    not be empty. One card says what happened and what is ready, and a tap opens
    that item (``item_link.py``). Several give a count and the first one, and a tap
    opens My Day. With the details hidden, no word of a card is in the payload."""
    from gateway.reach.classes import reach_kind
    from gateway.reach.item_link import item_url
    from gateway.reach.plan import line

    org = (org_name or "").strip() or branded("Metorite")
    first, kind = cards[0], reach_kind(cards[0])
    ttl = INTERRUPT_TTL_S
    what = _line(line(first, now, kind=kind), "Something needs you")
    if len(cards) == 1:
        url = item_url("", str(org_id or ""), str(first["signal_id"]))
        ready = DRAFT_WORDS if (first.get("facts") or {}).get("draft") else CARD_WORDS.get(
            kind, CARD_DEFAULT_WORDS)
        title, body = what, f"{ready} · {org}"
        if kind == "block_soon":
            ttl = BLOCK_TTL_S
    else:
        url = f"{MY_DAY_URL}?org={quote(str(org_id), safe='')}" if org_id else MY_DAY_URL
        title = f"{len(cards):,} things need you"
        body = f"{what} and {len(cards) - 1:,} more · {org}"
    if hide_details:
        body = org
        if len(cards) == 1:
            title = HIDDEN_INTERRUPT_TITLE
    return PushMessage(title=title, body=body, url=url, tag=f"card-{tag}", urgency="high",
                       ttl=ttl, renotify=True)


def _line(value: Any, fallback: str) -> str:
    text = " ".join(str(value or "").split()) or fallback
    return text if len(text) <= TITLE_CLIP else text[: TITLE_CLIP - 1].rstrip() + "…"


def build_mail(*, message_id: str, url: str, sender: Any, subject: Any, org_name: str,
               hide_details: bool, org_id: str | None) -> PushMessage:
    """The push of an email rule (task 6997). The title is the sender, and the
    body is the subject and the org name. A tap opens the mail. One mail has
    one tag, so two rules on one mail show one notification. With the details
    hidden, no sender and no subject is in the payload."""
    org = (org_name or "").strip() or branded("Metorite")
    if hide_details:
        title, body = HIDDEN_MAIL_TITLE, org
    else:
        title = _line(sender, "New email")
        body = f"{_line(subject, '(no subject)')} · {org}"
    target = f"{url}&org={quote(str(org_id), safe='')}" if org_id else url
    return PushMessage(title=title, body=body, url=target, tag=f"mail-{message_id}",
                       urgency="high", ttl=INTERRUPT_TTL_S, renotify=True)
