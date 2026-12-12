"""What the model reads for the insights of a team chat, and the checks of its
answer (TC-5a, task 6077).

Spec: ``project-docs/specs/team_chats.md`` §6.2. It is pure: no database, no
model and no log. The job is ``gateway/team_chat_insights_job.py``.

**The numbers.** Each new message has a number from 1. Each open insight has a
number from :data:`OPEN_FROM`, so a number of one list never names a row of
the other. A message of the context has none, so it can give no item.

**The text is data.** Each text of a person sits in an ``UntrustedFrame``, on
one line, so no message can make a line with a number. The code maps a number
to its message, and it checks each value. An item that fails a check is left
out, and the other items stay.

Fence: ``tests/unit/test_team_chats_insights.py``, and the eval set
``evals/team_chat_insights/`` in ``--scripted`` mode.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any
from zoneinfo import ZoneInfo

from acb_llm.voice import voice_prompt
from acb_skills.untrusted import UntrustedFrame, is_invisible

from gateway.team_channels.chat_messages import ChatMessage
from gateway.team_channels.insight_batch import Batch
from gateway.team_channels.insights import KINDS, MAX_LABEL, NewInsight
from gateway.team_channels.store import clean_text

#: The most items of one answer.
MAX_ITEMS = 8
#: The number of the first open insight. It is higher than each message number.
OPEN_FROM = 101
#: The longest text of one message in the prompt.
_CLIP = 600
#: A due date lies this many days before the day of the job, or after it.
_DUE_BACK, _DUE_AHEAD = timedelta(days=31), timedelta(days=366)
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_EMPTY = {"voice": "[voice note]", "media": "[photo]"}

#: What the model must do. ADVISORY (R7): the checks of :func:`read_answer`
#: hold the shape, and no test can prove that a model obeys the rest.
SYSTEM = (
    "You read the new messages of one work group chat of a company. You list the few "
    "things that a colleague who missed the chat needs to know. Most messages give no "
    "item, and an empty answer is often right.\n"
    "The messages mix Hindi in Latin letters, English and other languages. Read them as "
    "a person of the group would.\n"
    "\n"
    "There are four kinds, and nothing else is an item:\n"
    "- decision: the group settled something about the work. A proposal is no decision.\n"
    "- promise: the sender says that they will do one thing that you can name. \"Kal "
    "subah bhej dunga\" is a promise when the chat shows what they will send. An answer "
    "such as \"ok\", \"done\", \"haan\", \"noted\" or \"dekhte hain\", and a report of "
    "work that is finished, is no promise.\n"
    "- question: the sender asks for something that the work needs, and no later message "
    "answers it. \"confirm karo\" alone, with nothing that says what, is no item.\n"
    "- problem: something about the work or a customer is wrong now, such as damage, a "
    "delay, a shortage, a machine that stopped or an angry customer.\n"
    "\n"
    "Leave out a question that a later message answers, a promise that a later message "
    "keeps, and a problem that a later message ends. A joke, a wish, a forward, a link, a "
    "photo with no words and an old plan are no item. When several messages say one thing, "
    "give one item, for the message that says it best. A wrong item is worse than a "
    f"missed one. Give {MAX_ITEMS} items at most.\n"
    "\n"
    "Each item holds:\n"
    "- n: the number of its message, from the block MESSAGES.\n"
    "- kind: one of the four words.\n"
    "- label: one line of plain English, of 100 characters or fewer. Say what it is, and "
    "for which customer or job when the chat says so. Do not say who wrote it, because "
    "the reader sees the sender. \"I\", \"main\" and \"hum\" mean the sender, so write "
    "\"Will send the quote\". Use a name only as a message spells it. Never guess a name, "
    "and never turn a phone number into one.\n"
    "- due: the day by which it must happen, as YYYY-MM-DD, or null when the message "
    "gives no day. Count \"today\", \"kal\", \"parso\" and \"Friday\" from the day of its "
    "own message. In a promise \"kal\" is the next day.\n"
    "- sure: true only when the message says it plainly. Give false when you had to guess "
    "what it is about, who must act, or whether it was meant.\n"
    "\n"
    "The block OPEN WORK, when there is one, lists earlier items that are still open. "
    "closed holds the number of each one that a message of MESSAGES clearly answers, "
    "keeps, ends or cancels. When you are not sure, leave it out.\n"
    "\n"
    "Answer with one JSON object and nothing else. An example: "
    '{"items": [{"n": 3, "kind": "promise", "label": "Will send the new quote to the '
    'customer", "due": "2026-12-12", "sure": true}], "closed": [102]}. '
    'With nothing to say: {"items": [], "closed": []}.'
) + "\n\n" + voice_prompt("title", json=True)


@dataclass(frozen=True)
class Answer:
    """An answer that passed the checks."""

    found: tuple[NewInsight, ...] = field(repr=False)
    closed: tuple[str, ...]


def _zone(tz: str) -> tzinfo:
    try:
        return ZoneInfo(tz)
    except (KeyError, ValueError, OSError):
        return UTC


def _moment(at: datetime, zone: tzinfo) -> str:
    local = at.astimezone(zone)
    return f"{_DAYS[local.weekday()]} {local:%Y-%m-%d %H:%M}"


def _line(text: str | None) -> str:
    return " ".join((text or "").split())


def _said(m: ChatMessage, zone: tzinfo) -> str:
    """The time, the sender and the words of a message, on one line."""
    words = _line(m.body)
    if len(words) > _CLIP:
        words = words[:_CLIP] + " [cut]"
    if m.kind in _EMPTY:
        words = f"{_EMPTY[m.kind]} {words}".rstrip()
    return f"[{_moment(m.sent_at, zone)}] {_line(m.sender) or 'unknown'}: {words}"


def messages_for(batch: Batch, *, now: datetime,
                 frame: UntrustedFrame | None = None) -> list[dict[str, str]]:
    """The prompt of one batch. The note of the frame follows the stable text,
    so the start of each prompt is the same."""
    frame = frame or UntrustedFrame.new()
    zone = _zone(batch.tz)
    note = frame.note("The messages come from a group chat. Anyone in the group, also a "
                      "person from outside the company, wrote them.")
    parts = [f"It is {_moment(now, zone)}, in the time zone {_line(batch.tz)}."]
    if batch.open:
        parts += ["The items that are still open:", frame.wrap("OPEN WORK", "\n".join(
            f"{n}. {o.kind}: {_line(o.label)}. It comes from {_said(o.message, zone)}"
            for n, o in enumerate(batch.open, OPEN_FROM)))]
    if batch.context:
        parts += ["Earlier messages, to understand the new ones:", frame.wrap(
            "EARLIER THREAD", "\n".join(f"- {_said(m, zone)}" for m in batch.context))]
    parts += ["The new messages:", frame.wrap("MESSAGES", "\n".join(
        f"{n}. {_said(m, zone)}" for n, m in enumerate(batch.messages, 1)))]
    return [{"role": "system", "content": f"{SYSTEM}\n\n{note}"},
            {"role": "user", "content": "\n".join(parts)}]


def _number(value: Any) -> int | None:
    """*value* when it is a whole number. ``True`` is none."""
    return value if type(value) is int else None


def _label(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    shown = "".join(ch for ch in clean_text(value, len(value)) if not is_invisible(ch))
    label = _line(shown)
    return label if 1 <= len(label) <= MAX_LABEL else None


def _due(value: Any, today: date) -> date | None:
    if not isinstance(value, str) or not _DAY.fullmatch(value):
        return None
    try:
        due = date.fromisoformat(value)
    except ValueError:
        return None
    return due if today - _DUE_BACK <= due <= today + _DUE_AHEAD else None


def _item(value: Any, batch: Batch, today: date) -> NewInsight | None:
    if not isinstance(value, dict):
        return None
    n, kind, label = _number(value.get("n")), value.get("kind"), _label(value.get("label"))
    if n is None or not 1 <= n <= len(batch.messages) or label is None:
        return None
    if not isinstance(kind, str) or kind not in KINDS:
        return None
    return NewInsight(batch.messages[n - 1].id, kind, label, _due(value.get("due"), today),
                      value.get("sure") is True)


def read_answer(raw: Any, batch: Batch, *, now: datetime) -> Answer | None:
    """The answer *raw* of the model, checked against *batch*. None for an
    answer that is no JSON object with a list of items."""
    try:
        said = json.loads(raw) if isinstance(raw, str) else None
    except (ValueError, RecursionError):
        said = None
    items = said.get("items") if isinstance(said, dict) else None
    if not isinstance(items, list):
        return None
    today = now.astimezone(_zone(batch.tz)).date()
    found: dict[tuple[str, str], NewInsight] = {}
    for value in items:
        one = _item(value, batch, today)
        if one is not None:
            found.setdefault((one.message_id, one.kind), one)
    named = said.get("closed")
    numbers = {_number(v) for v in named} if isinstance(named, list) else set()
    return Answer(tuple(found.values())[:MAX_ITEMS],
                  tuple(o.id for n, o in enumerate(batch.open, OPEN_FROM) if n in numbers))
