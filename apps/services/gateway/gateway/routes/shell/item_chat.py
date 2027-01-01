"""``POST /shell/feed/open-chat``: open the one chat of a My Day item (NDG-3).

Spec: ``project-docs/specs/proactive_reach.md`` §19.1, decision D276. A nudge
is an item, and My Day is its home. The push and the chat are two doors to it.
The first tap makes the chat of the item, and each later tap opens the same
chat. The link is ``my_day_card_state.chat_session_id``, and ``state.py`` is
the only writer of that table.

The route, in order:

1. **An item that is not one thing opens its own place.** A batch card opens
   My Day. A reminder opens its own link, because
   ``calendar_events_reminders.md`` §5.7 owns that chat.
2. **The server reads the item again as the member** (``feed.read_item``), by
   the same providers that show it on My Day. The body names the item and
   nothing else. So an item of another member, another company or a lost grant
   opens nothing.
3. **An item that comes from a chat opens that chat.** No second chat is made.
4. **One transaction** locks the row of the item, makes the chat and writes the
   link. So two taps at the same time make one chat, and a failure leaves no
   chat without its link. A tap on a push can come before any row exists. The
   row is then written as ``seen``. An old row keeps its state.
5. **An archived chat, or a chat over 75 % of its context, does not reopen.** A
   new chat continues it (``chat_session.continued_from``) and carries its
   stored summary, and the link moves. No model runs, so a chat with no stored
   summary gives none. A chat that is held for outside text gives none either.
6. **Code writes the first row.** Each word that came from outside sits in
   «marks» (``reminders.context.data``). The title of an email, a CRM or a
   Studio card can hold the words of a stranger, so that chat is held BEFORE the row is
   written, as a chat that read an email is (``egress.mark_untrusted_answer``).

**A closed item.** The chat gets one line that says who closed it. Only the
app's own Handled read proves a close (``Provider.handled``). A card that is
merely absent proves nothing, because a lost grant looks the same. The line
comes at the next open, for My Tasks and Approvals. With no proof the answer
is 404 and nothing is written.

**Dark.** ``ITEM_CHAT_ORGS`` is empty by default, and the route then answers
404 before it reads the body. The org and the member come from the session,
never from the body (R5).

Fences: ``tests/unit/test_item_chat.py`` (pure) and
``tests/unit/test_item_chat_r8.py`` (the real database, two organizations).
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_settings
from fastapi import Depends, HTTPException
from gateway.reach.item_link import item_key as _digest
from gateway.reach.push_message import MY_DAY_URL
from gateway.reminders.context import data
from gateway.routes.shell import cache, feed, needs, state
from gateway.routes.shell.search import router
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

#: The cards that hold several things, by the start of their id.
BATCH_PREFIXES = ("calendar:", "crm:digest:", "crm:questions:", "crm:waiting:",
                  "machines:idle:", "org:usage:", "questions:")
REMINDER_PREFIX = "reminders:"
CHAT_PREFIX = "chat:"

#: The apps whose cards can hold words of a person outside the company.
OUTSIDE_APPS = frozenset({"crm", "email", "studio"})

#: How far back a close is looked up. A push that is older opens nothing.
CLOSED_WITHIN = timedelta(days=7)
#: The longest title and why line in the first row, in characters.
TITLE_MAX = 200
WHY_MAX = 400

GONE = "This item is closed, or you cannot open it any more."
NOT_FOUND = "This item did not show up now. Open My Day to find it."
TRY_AGAIN = "The item could not open now. Try again."


def item_chat_allowed(organization_id: str | None) -> bool:
    """True when ``ITEM_CHAT_ORGS`` holds the org, or holds ``*``. Default OFF.

    The one reader of the flag. The org comes from the session, never from
    request input (R5). It reads ``get_settings()`` on each call, so a flag
    reload applies a change with no restart."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "item_chat_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


class OpenChatIn(BaseModel):
    """The one field that the client sends."""

    model_config = ConfigDict(extra="forbid")

    signal_id: str = Field(pattern=state.SIGNAL_ID_PATTERN)


# ── The words (pure) ────────────────────────────────────────────────────────


def item_message_id(signal_id: str) -> str:
    """The id of the first row of the chat of an item. ``chat._IS_ITEM_SQL``
    reads its shape, and ``_upsert_messages`` keeps a client off it."""
    return f"item-{_digest(signal_id)}"


def closed_message_id(signal_id: str, at: str | None) -> str:
    """One line for each close, so an item that closes twice says so twice."""
    return f"closed-{_digest(f'{signal_id}|{at or str()}')}"


def first_message(card: dict[str, Any], summary: str = "") -> str:
    """The first row of the chat. Code builds it, from the card alone."""
    lines = [f"This needs you: {data(card.get('title'), TITLE_MAX)}"]
    if card.get("why"):
        lines.append(f"Why: {data(card['why'], WHY_MAX)}")
    if summary:
        lines.append(f"From your earlier chat about it: {data(summary)}")
    lines.append("What do you want to do?")
    return "\n\n".join(lines)


def closed_line(closed: needs.Closed) -> str:
    """Who closed the item, in one line."""
    kind, name = closed.by.get("kind"), closed.by.get("name")
    if kind == "you":
        return "This item is closed. You closed it."
    if kind == "person" and name:
        return f"This item is closed. {data(name, 80)} closed it."
    return "This item is closed. It closed by itself."


def other_place(signal_id: str) -> str | None:
    """The link of an item that has no chat of its own, or None."""
    if signal_id.startswith(BATCH_PREFIXES):
        return MY_DAY_URL  # §19.1: a batch opens My Day
    if signal_id.startswith(REMINDER_PREFIX):
        return needs.reminder_href(signal_id[len(REMINDER_PREFIX):])
    return None


def with_doors(user: UserContext, cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The cards of a feed answer, each with the two marks that the page needs
    to open the chat of an item and to draw the item in it (NDG-4).

    ``open_chat``: the card is in "Needs you", and this route can open it.
    ``chat_row``: the id of the first row of its chat (:func:`first_message`),
    so the open chat finds its own card in the member's own answer. It is a
    hash of the item, so it needs no read. A chat question has no such row.

    A batch card and a reminder get no mark. With ``ITEM_CHAT_ORGS`` off, or
    with no Chat, the cards come back as they are."""
    if not (item_chat_allowed(getattr(user, "organization_id", None))
            and user.has_permission("feature:chat")):
        return cards
    out = []
    for card in cards:
        sid = card["signal_id"]
        if other_place(sid) is not None or not re.search(state.SIGNAL_ID_PATTERN, sid):
            out.append(card)
            continue
        marks: dict[str, Any] = {}
        if card["group"] == "needs_you":
            marks["open_chat"] = True
        if not sid.startswith(CHAT_PREFIX):
            marks["chat_row"] = item_message_id(sid)
        out.append({**card, **marks})
    return out


# ── The linked chat ─────────────────────────────────────────────────────────

_CHAT_SQL = """
SELECT (s.archived_at IS NOT NULL) AS archived,
       {solo} AS solo,
       (SELECT COALESCE(sum(length(m.content)), 0) FROM chat_message m
         WHERE m.session_id = s.id) AS chars
  FROM chat_session s WHERE s.id = :id
"""


@dataclass(frozen=True)
class Linked:
    """The chat that the item points at, as it is now."""

    chat: str
    #: The member may write in it, it is not archived, and it has room.
    usable: bool
    #: The member's own private chat, with nobody else in it.
    solo: bool


def _linked(org: str, member: str, signal_id: str) -> Linked | None:
    from acb_graph import tenant_session
    from gateway.chat_join_shadow import CHARS_PER_TOKEN, CONTEXT_FULL, CONTEXT_TOKENS
    from gateway.rooms import SOLO_ROOM_SQL, resolve_room_access
    from sqlalchemy import text

    with tenant_session(org) as s:
        chat = state.chat_link(s, member, signal_id)
        row = None if chat is None else s.execute(
            text(_CHAT_SQL.format(solo=SOLO_ROOM_SQL)), {"id": chat}).first()
    if chat is None or row is None:
        return None
    room = resolve_room_access(chat, member, organization_id=org)
    if getattr(room, "resolve_failed", False):
        raise RuntimeError("the room of the linked chat could not be read")
    full = int(row.chars) / CHARS_PER_TOKEN / CONTEXT_TOKENS >= CONTEXT_FULL
    return Linked(chat, room.can_send and not row.archived and not full,
                  room.can_send and bool(row.solo))


async def _summary(org: str, member: str, old: Linked) -> str:
    """The stored summary of the old chat, or an empty text. It never raises:
    a chat with no summary still opens.

    The gates are the ones of ``chat_join_shadow``: the flag of the org and
    the switch of the member. A chat that read outside text is held, and it
    gives nothing (``one_assistant_context.md`` §9). A mark that cannot be
    read counts as held."""
    from acb_common.assistant_profile import chat_summary_for
    from acb_skills import egress
    from gateway.assistant_summaries import member_switch_on, read
    from gateway.db import tenant_session

    if not old.solo or not chat_summary_for(org):
        return ""
    try:
        mark = await egress.session_mark_state({"session_id": old.chat}, fail_closed=True)
        if mark != egress.MARK_CLEAR:
            return ""
        async with tenant_session() as db:
            if not await member_switch_on(db, org, member.strip().lower()):
                return ""
            found = await read(db, old.chat)
    except Exception as exc:
        logger.warning("shell.item_chat summary read failed", extra={"error": type(exc).__name__})
        return ""
    return "" if found is None or found.off else found.text


# ── The writes ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Opened:
    chat: str
    created: bool  # this call made the chat
    noticed: bool  # this call wrote the first row of the card's state


def _open(org: str, member: str, item: state.StateItem, now: datetime,
          day: state.Day, old: Linked | None) -> Opened:
    """The chat of the item, made when there is none. ONE transaction: the row
    lock, the chat and the link. *old* is the link as it was read before.

    A link that differs from *old* is the work of another tap that finished in
    between, so this call takes it."""
    from acb_graph import tenant_session
    from gateway.routes.chat import _LINK_SQL, _ensure_session_rows
    from gateway.routes.chat_brief import DEFAULT_AGENT
    from sqlalchemy import text

    with tenant_session(org) as s:
        link, noticed = state.lock_item(s, member, item, now, day)
        if link is not None and (old is None or link != old.chat or old.usable):
            return Opened(link, False, noticed)
        chat = str(uuid.uuid4())
        _ensure_session_rows(s, chat, member, DEFAULT_AGENT)
        if link is not None:
            s.execute(text(_LINK_SQL), {"src": link, "new": chat, "me": member})
        state.set_chat_link(s, member, item.signal_id, chat)
        return Opened(chat, True, noticed)


def _sealed(org: str, chat: str, message_id: str) -> bool:
    """Whether the chat holds the row, filled and sealed."""
    from acb_graph import tenant_session
    from sqlalchemy import text

    with tenant_session(org) as s:
        return s.execute(
            text("SELECT 1 FROM chat_message WHERE session_id = :sid AND id = :id "
                 "AND run_final_at IS NOT NULL"),
            {"sid": chat, "id": message_id},
        ).first() is not None


def _post(org: str, member: str, chat: str, message_id: str, lead: str) -> bool:
    """Write one row of the server, once. True when the chat holds it. A call
    that a crash cut before the row is healed by the next open."""
    from gateway.routes.chat_brief import DEFAULT_AGENT, _post_row

    if _sealed(org, chat, message_id):
        return True
    return _post_row(
        chat, message_id, member=member, agent_name=DEFAULT_AGENT,
        organization_id=org, lead=lead, event=None,
        now_ms=int(datetime.now(UTC).timestamp() * 1000), make_chat=False,
    ) or _sealed(org, chat, message_id)


async def _hold(card: dict[str, Any], chat: str) -> None:
    """Hold the chat of a card with words from outside. It raises when the mark
    did not land, so no such text enters a chat that is not held."""
    from acb_skills import egress

    if card["app"] in OUTSIDE_APPS and not await egress.mark_untrusted_answer(
            {"session_id": chat}):
        raise RuntimeError("the chat could not be held")


async def _own_chat(user: UserContext, chat: str) -> bool:
    """Whether the member may still write in a chat that asked a question. An
    id with no row reads as the caller's own, so it does not count."""
    from gateway.rooms import resolve_room_access

    room = await asyncio.to_thread(resolve_room_access, chat, str(user.email),
                                   organization_id=user.organization_id)
    if room.resolve_failed:
        raise RuntimeError("the room of the chat could not be read")
    return bool(room.can_send) and not room.unknown_session


async def _closed(user: UserContext, signal_id: str, now: datetime) -> needs.Closed | None:
    """The app's own record that the item closed, or None for no proof."""
    provider = needs.REGISTRY.get(signal_id.partition(":")[0])
    if provider is None or provider.handled is None or not provider.held_by(user):
        return None
    try:
        with needs.item_lookup():  # the member can close more than 15 items a week
            rows = await asyncio.wait_for(provider.handled(user, now - CLOSED_WITHIN),
                                          state.STATE_TIMEOUT_S)
    except needs.SourceAbsent:
        return None
    found = [c for c in rows or [] if c.key == signal_id]
    return max(found, key=lambda c: c.at or "", default=None)


# ── The route ───────────────────────────────────────────────────────────────


async def _require_on(user: UserContext = Depends(get_current_user)) -> None:
    """404 before FastAPI checks the body: a dark route says nothing. A signed
    agent has no My Day, and a member with no Chat has no chat to open."""
    if (getattr(user, "agent", None) is not None or not user.email
            or not item_chat_allowed(getattr(user, "organization_id", None))
            or not user.has_permission("feature:chat")):
        raise HTTPException(status_code=404, detail="Not Found")


def _answer(chat: str | None, href: str, *, created: bool = False,
            closed: bool = False) -> dict[str, Any]:
    return {"session_id": chat, "href": href, "created": created, "closed": closed}


async def _open_closed(user: UserContext, org: str, signal_id: str, now: datetime,
                       old: Linked | None) -> dict[str, Any] | None:
    """The answer for an item that no source gives now, or None for no proof
    of a close and for an item with no chat to open."""
    if old is None or not old.usable:
        return None
    done = await _closed(user, signal_id, now)
    if done is None:
        return None
    if old.solo:  # who closed it is the member's own news, never a room's
        await asyncio.to_thread(_post, org, str(user.email), old.chat,
                                closed_message_id(signal_id, done.at), closed_line(done))
    return _answer(old.chat, feed._chat_href(old.chat), closed=True)


@router.post("/feed/open-chat", dependencies=[Depends(_require_on)],
             summary="Open the one chat of a My Day item (NDG-3)")
async def open_item_chat(
    body: OpenChatIn,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """See the module docstring. ``session_id`` is null when the item opens
    another place, and ``href`` always names the place."""
    org, member, signal_id = str(user.organization_id), str(user.email), body.signal_id
    place = other_place(signal_id)
    if place is not None:
        return _answer(None, place)
    try:
        return await _open_item(user, org, member, signal_id)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("shell.item_chat open failed", extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail=TRY_AGAIN) from exc


async def _open_item(user: UserContext, org: str, member: str,
                     signal_id: str) -> dict[str, Any]:
    if signal_id.startswith(CHAT_PREFIX):
        # The item is a question in this chat. It opens after the answer too.
        chat = signal_id[len(CHAT_PREFIX):]
        if not await _own_chat(user, chat):
            raise HTTPException(status_code=404, detail=GONE)
        return _answer(chat, feed._chat_href(chat))
    now = needs._now()
    found = await feed.read_item(user, signal_id, now)
    card = found.card
    old = await asyncio.to_thread(_linked, org, member, signal_id)
    if card is None:
        answer = await _open_closed(user, org, signal_id, now, old)
        if answer is not None:
            return answer
        if found.failed:  # a source did not answer, so the item may be open
            raise HTTPException(status_code=503, detail=TRY_AGAIN)
        raise HTTPException(status_code=404, detail=NOT_FOUND if found.capped else GONE)

    carry = await _summary(org, member, old) if old is not None and not old.usable else ""
    item = state.StateItem(signal_id=signal_id, kind=card["kind"], action="seen",
                           state_fp=state.state_fp(signal_id, card["facts"]))
    day = await state.member_day(user)
    opened = await asyncio.to_thread(_open, org, member, item, now, day, old)
    if opened.noticed:
        await cache.bump_member(user.organization_id, member)
    # A chat that the member shared keeps its rows: no private line goes in.
    # A chat that holds the row already needs no hold again, so a fault of Redis
    # does not close it.
    first = item_message_id(signal_id)
    if ((opened.created or old is None or old.solo)
            and not await asyncio.to_thread(_sealed, org, opened.chat, first)):
        await _hold(card, opened.chat)
        if not await asyncio.to_thread(_post, org, member, opened.chat, first,
                                       first_message(card, carry)):
            raise HTTPException(status_code=503, detail=TRY_AGAIN)
    return _answer(opened.chat, feed._chat_href(opened.chat), created=opened.created)
