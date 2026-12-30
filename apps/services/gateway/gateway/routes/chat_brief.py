"""``POST /chat/sessions/{session_id}/brief`` — the day's brief as the first
turn of a fresh chat (WS-62 CF-5, ``chat_first_surface.md`` §4.6, D-CF-6).

A phone that opens a fresh chat with ``NEXT_PUBLIC_CHAT_FIRST`` on asks for
the brief once. This route answers in one of two ways:

* **200** ``{posted, message_id, preview}`` — it wrote ONE assistant row into
  the session. Its content is the brief's lead line, and its one
  ``generative_ui`` event is a ``reportCard`` whose ``pills`` are the brief's
  lines. A tap on a pill sends that line as the member's turn.
* **204** — nothing to post. The session already holds a message, the member
  already got today's brief in another chat, the day has no brief, or the
  feed could not be read in full. The chat opens empty, with the starter
  pills (§4.6).

**One composition** (D-CF-6, accepted 2026-10-22). The brief is
``reach.plan.brief_parts`` over ``reach.loop.snapshot``: the same feed read
and the same lines that the WhatsApp brief sends (``proactive_reach.md``
§9.1). Nothing here writes a line of its own, and no model runs.

**The stored run first** (WS-BRIEF BR-2c-1, ``core_brief.md`` §5 item 2).
With ``BRIEF_IN_APP`` on for the org (``brief.flags.in_app``), the route
reads the member's stored brief through the read of ``GET /brief/today``
(``brief_today.read_today``). A ``ready`` or ``delivered`` run gives the
lead, and its claims give the pills, in position order
(:func:`stored_parts`). The route then reads no feed. The gather wrote each
claim's text with ``plan.line``, so the pills are the lines of
``plan.brief_parts`` of the same cards. The pills stay text: a link chip
needs a tool event, and a stored row has none.

The stamp and the row id of a stored post are the run's ``local_date``,
and the route refuses (204) when that date is stamped. So one run makes one
post, on any number of fresh chats, before or after the day start. A run
dated before the feed day is not today's brief, and the route composes
from the feed instead. With no such run, or when the stored read fails
(``chat_brief.stored_failed``), the route composes from the feed as before.
With the switch off, the route reads no store, and its answer is byte for
byte the answer before BR-2c-1. The chat writes nothing to the run: the run
itself sets ``delivered`` (``brief.run``).

**Only the server creates an agent row** (D-PM-39, ``projects_ai_chat.md``
§20). The row goes in through the one minter, ``routes/agent.py``
``_mint_run_row``, which also makes the session row when the browser's own
upsert has not landed yet. The route then fills the minted row through the
one message seam, ``_upsert_messages``, as the member who asked. The S13
``WHERE`` admits that write: the mint stamped the member as the row's run
member, and no fold sealed it. ``test_rooms.py`` keeps the mint keyword in
``routes/agent.py`` alone, and this module names it nowhere.

**Once a day, for every device.** The stamp is one key,
``chat_brief_posted_on``, in ``user_settings.my_day_prefs``, written through
``routes/shell/prefs.py`` ``_write`` (MD-2d's one-key merge). It holds the
member's local date (``Day.feed_day``), so a chat opened at 23:50 and one at
00:10 are two days. A stored post stamps the run's ``local_date`` instead. A layout save never touches it (migration 259). A
complete read with no brief stamps the day too, and an incomplete read
leaves ``chat_brief_retry_after``, so the next fresh chats of the day read
no feed (review of #1216).

**The row is sealed.** After the fill, ``run_final_at`` is set, as the fold
sets it for a run's reply. So no client write, not even the member's own
browser save, changes the brief's words (S13).

**Scope** (R5e). The tenant is the bound organization, and the member is the
session's. The session must be one the member can send in
(``rooms.resolve_room_access``). Another member's session answers 404, as
``GET .../messages`` would read empty. A room shared with a second person
answers 204: the brief is one member's morning, not a room's.

Fences: ``tests/unit/test_chat_brief_turn.py`` (pure) and
``tests/unit/test_chat_brief_turn_r8.py`` (the real database).
"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user, require_feature_router
from acb_common import get_logger
from acb_common.brand import branded
from fastapi import APIRouter, Depends, HTTPException, Response, status
from gateway import chat_deleted
from gateway.brief import flags as brief_flags
from gateway.brief import gather as brief_gather
from gateway.brief import store as brief_store
from gateway.reach import loop, plan
from gateway.rooms import resolve_room_access

_log = get_logger("gateway.chat_brief")

router = APIRouter(
    prefix="/chat", tags=["chat"],
    dependencies=[require_feature_router("chat")],
)

#: The key of the once-a-day mark in ``user_settings.my_day_prefs``.
BRIEF_STAMP_KEY = "chat_brief_posted_on"
#: The key of the retry mark an incomplete read leaves: an ISO instant.
#: Until it passes, the route answers 204 without a feed read.
BRIEF_RETRY_KEY = "chat_brief_retry_after"
#: How long an incomplete read rests before the next fresh chat tries again.
BRIEF_RETRY_AFTER = timedelta(minutes=10)
#: The agent a brief row names when the session names none.
DEFAULT_AGENT = "orchestrator"
#: The template the card draws with.
BRIEF_TEMPLATE = "reportCard"


def _now() -> datetime:
    """The route's one clock. The R8 suite pins it, so the brief's "waiting
    40 min" and the stamp's date come out the same on every run."""
    return datetime.now(UTC)


def brief_message_id(day: date) -> str:
    """The row id of the day's brief in a session: one for each day, so a
    second post into the same session is a conflict the mint ignores."""
    return f"brief-{day.isoformat()}"


def brief_card(parts: plan.BriefParts) -> dict[str, Any]:
    """The ``generative_ui`` value: a ``reportCard`` with the lines as pills.

    The shape is the catalog's (``genUITemplates.tsx`` ``TEMPLATE_CATALOG``,
    mirrored in ``write_artifact.py``): ``title``, ``pills`` and ``note``.
    """
    data: dict[str, Any] = {"title": parts.title, "pills": list(parts.lines)}
    if parts.rest > 0:
        data["note"] = f"+{parts.rest} more on My Day"
    return {"type": "template", "props": {"name": BRIEF_TEMPLATE, "data": data}}


def brief_event(parts: plan.BriefParts) -> dict[str, Any]:
    """The custom event of the row, as ``chat_fold`` stores one. A cutoff of
    0 and no segments draw the text first and the card under it."""
    return {"name": "generative_ui", "value": brief_card(parts), "segmentCutoff": 0}


# ── The stored run (BR-2c-1) ─────────────────────────────────────────────────

#: The states of a stored run that the first turn shows.
STORED_STATES: frozenset[str] = frozenset({"ready", "delivered"})
#: The shape of the template lead, ``plan.brief_lead``: "<title>. <n>
#: thing(s) need(s) you.". A lead in another shape (a model lead of
#: BR-2a-2) keeps the date title and no "more" note.
_TEMPLATE_LEAD = re.compile(r"^(?P<title>.+)\. (?P<n>\d+) things? needs? you\.$")


def stored_parts(run: brief_store.Run,
                 claims: list[brief_store.Claim]) -> tuple[str, plan.BriefParts] | None:
    """The lead and the parts of a stored run, or None when the run has
    no lead or no claim. Pure.

    The lines are the claims' text in position order. A count of the
    ``numbers`` section (BR-4c) is not a line, so it makes no pill. The title
    and the count come from the template lead, so ``rest`` counts the brief items
    that the claims do not show, as ``plan.brief_parts`` counts them.
    Since BR-4f the lead counts the line claims, so ``rest`` is 0 for a new run.
    The branch reads only runs stored before BR-4f.
    """
    lead = (run.lead or "").strip()
    lines = [c.text for c in sorted(brief_gather.line_claims(claims),
                                    key=lambda c: c.position)]
    if not lead or not lines:
        return None
    match = _TEMPLATE_LEAD.match(lead)
    if match is not None:
        title = match["title"]
        rest = max(0, int(match["n"]) - len(lines))
    else:
        title = f"Your day, {plan._date_words(run.local_date)}"
        rest = 0
    return lead, plan.BriefParts(title, lines, rest)


async def _stored_brief(org: str, user: UserContext, email: str, now: datetime,
                       today: date) -> tuple[date, str, plan.BriefParts] | None:
    """The member's stored brief, in the bound tenant: the run's date, the
    lead and the parts. None when no run is served
    (``brief_today.read_today``), or when the run is dated before *today*,
    the feed day. The store scopes each read to the member and the bound
    org."""
    from gateway.routes.brief_today import read_today

    found = await read_today(org, user, email, "brief", now)
    if found is None:
        return None
    run, claims = found
    if run.local_date < today:
        return None
    got = stored_parts(run, claims)
    if got is None:
        return None
    lead, parts = got
    return run.local_date, lead, parts


async def _stored_or_none(org: str, user: UserContext, email: str, now: datetime,
                          today: date) -> tuple[date, str, plan.BriefParts] | None:
    """:func:`_stored_brief`, and None when it fails. A failed read logs
    ``chat_brief.stored_failed`` with the error class only, and the route
    composes from the feed. It never answers 500."""
    try:
        return await _stored_brief(org, user, email, now, today)
    except Exception as exc:
        _log.warning("chat_brief.stored_failed", error=type(exc).__name__)
        return None


# ── The reads ────────────────────────────────────────────────────────────────


def _message_count(session_id: str, organization_id: str) -> int:
    """How many rows the session holds, in the bound tenant. A minted row with
    no content counts: a run started, so the chat is not fresh."""
    from acb_graph import tenant_session
    from sqlalchemy import text

    with tenant_session(organization_id) as s:
        return int(s.execute(
            text("SELECT count(*) FROM chat_message WHERE session_id = :sid"),
            {"sid": session_id},
        ).scalar() or 0)


async def _local_today(org: str, user: UserContext, now: datetime) -> date:
    """The member's local date, by their day start (``Day.feed_day``)."""
    from gateway import my_day_loop

    day = await my_day_loop._read_day(org, user)
    return day.feed_day(now)


async def _marks(uid: str) -> dict[str, str]:
    """The member's brief marks in ``my_day_prefs``: the day stamp and the
    retry mark, each a string when set."""
    from gateway.db import tenant_session as _tenant_session
    from gateway.routes.shell import prefs

    async with _tenant_session() as db:
        row = await prefs._read(db, uid)
    raw = row[0] if row is not None else None
    if not isinstance(raw, dict):
        return {}
    return {k: v for k in (BRIEF_STAMP_KEY, BRIEF_RETRY_KEY)
            if isinstance(v := raw.get(k), str)}


def brief_done_today(marks: dict[str, str], today: date, now: datetime) -> bool:
    """Whether the route answers 204 at once: the day is stamped, or an
    incomplete read set a retry mark that has not passed (review of #1216).
    Pure, so ``test_chat_brief_turn.py`` holds it."""
    if marks.get(BRIEF_STAMP_KEY) == today.isoformat():
        return True
    retry = marks.get(BRIEF_RETRY_KEY)
    if not retry:
        return False
    try:
        until = datetime.fromisoformat(retry)
    except ValueError:
        return False
    if until.tzinfo is None:
        until = until.replace(tzinfo=UTC)
    return now < until


async def _mark(uid: str, key: str, value: str) -> None:
    from gateway.db import tenant_session as _tenant_session
    from gateway.routes.shell import prefs

    async with _tenant_session() as db:
        await prefs._write(db, uid, key, value)


# ── The write ────────────────────────────────────────────────────────────────


def _post_row(
    session_id: str, message_id: str, *, member: str, agent_name: str,
    organization_id: str, lead: str, event: dict[str, Any] | None, now_ms: int,
    make_chat: bool = True,
) -> bool:
    """Mint the agent row, fill it, and set the session's preview. True when
    the row holds the brief after the write."""
    from acb_graph import tenant_session
    from gateway.routes.agent import _mint_run_row
    from gateway.routes.chat import MessageRecord, _upsert_messages
    from sqlalchemy import text

    # The one minter (S14). It makes the session row too, when the browser's
    # own upsert has not landed, and it never raises.
    _mint_run_row(
        session_id, message_id, member=member, agent_name=agent_name,
        organization_id=organization_id, make_chat=make_chat,
    )
    declined = _upsert_messages(
        session_id,
        [MessageRecord(
            id=message_id, role="assistant", content=lead, timestamp=now_ms,
            custom_events=[event] if event else [], author_email=agent_name, author_kind="agent",
        )],
        actor_email=member, agent_name=agent_name,
        # HRD-17e-1: the server fill. It takes the plain upsert in every
        # mode, so a client text in the minted row never outlives the lead.
        server_write=True,
        organization_id=organization_id,
    )
    if message_id in declined:
        return False
    with tenant_session(organization_id) as s:
        # Seal the row (review of #1216). The fold seals a run's reply with
        # ``run_final_at``, and no fold runs here. Sealed, the S13 ``WHERE``
        # of ``_upsert_messages`` refuses every client write to it, so the
        # member's own browser save cannot put other words in the brief.
        s.execute(
            text(
                "UPDATE chat_message SET run_final_at = now() "
                "WHERE session_id = :sid AND id = :id AND run_final_at IS NULL"
            ),
            {"sid": session_id, "id": message_id},
        )
        s.execute(
            text(
                "UPDATE chat_session SET last_preview = :p, "
                "message_count = GREATEST(message_count, 1), updated_at = now() "
                "WHERE id = :id"
            ),
            {"p": lead, "id": session_id},
        )
    return True


# ── The route ────────────────────────────────────────────────────────────────


def _nothing(response: Response) -> Response:
    response.status_code = status.HTTP_204_NO_CONTENT
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/sessions/{session_id}/brief",
    summary="Post the day's brief as the first assistant turn of a fresh chat (CF-5)",
)
async def post_brief(
    session_id: str,
    response: Response,
    user: UserContext = Depends(get_current_user),
) -> Any:
    """See the module docstring. 200 with the row's id, or 204 and no row."""
    org = str(getattr(user, "organization_id", None) or "")
    # As the session stores it (``routes/chat.py`` passes ``user.email`` to
    # every room check and write). The message seam lowercases the run
    # member itself, and ``prefs`` keys on this same address.
    email = (user.email or "").strip()
    if not org or not email:
        raise HTTPException(status_code=404, detail="Session not found")

    room = await asyncio.to_thread(
        resolve_room_access, session_id, email, organization_id=org,
    )
    if not room.can_read:
        # The same answer as a session that does not exist for this caller.
        raise HTTPException(status_code=404, detail="Session not found")
    if not room.can_send:
        raise HTTPException(status_code=room.refusal_status, detail=room.denied("post the brief"))
    await chat_deleted.refuse_if_deleted(room, session_id, org)  # task 6075
    if room.is_shared:
        return _nothing(response)

    if await asyncio.to_thread(_message_count, session_id, org) > 0:
        return _nothing(response)

    now = _now()
    today = await _local_today(org, user, now)
    # Two devices that pass this read at the same moment can each post a
    # brief into their own chat. That is accepted: the stamp is a day mark,
    # not a lock, and the second brief is the same text in a second chat.
    marks = await _marks(email)

    # BR-2c-1: the stored run first, only with the switch on. Off, the
    # route reads no store, so its answer is the answer before BR-2c-1.
    stored = (await _stored_or_none(org, user, email, now, today)
              if brief_flags.in_app(org) else None)
    if stored is not None:
        # The stamp and the row id are the run's date, so one run makes one
        # post. The feed day moves with the day start, and the run's date
        # does not.
        day, lead, parts = stored
        if marks.get(BRIEF_STAMP_KEY) == day.isoformat():
            return _nothing(response)
    else:
        if brief_done_today(marks, today, now):
            return _nothing(response)
        snap = await loop.snapshot(org, user, now)
        if not snap.complete:
            # Not the day's answer yet. A retry mark keeps the next fresh chats
            # from reading the whole feed again for a while (review of #1216).
            _log.info("chat_brief.read_incomplete", session_id=session_id[:12])
            await _mark(email, BRIEF_RETRY_KEY, (now + BRIEF_RETRY_AFTER).isoformat())
            return _nothing(response)
        composed = plan.brief_parts(snap.cards, snap.local_date, now=snap.now)
        if composed is None:
            # A complete read with nothing to say is the day's answer: stamp it,
            # so no later fresh chat reads the feed again today.
            await _mark(email, BRIEF_STAMP_KEY, snap.local_date.isoformat())
            return _nothing(response)
        parts = composed
        lead = plan.brief_lead(parts)
        day = snap.local_date

    message_id = brief_message_id(day)
    agent = (room.agent_name or "").strip() or DEFAULT_AGENT
    posted = await asyncio.to_thread(
        _post_row, session_id, message_id, member=email, agent_name=agent,
        organization_id=org, lead=lead, event=brief_event(parts),
        now_ms=int(now.timestamp() * 1000),
        make_chat=room.unknown_session,
    )
    if not posted:
        raise HTTPException(status_code=503, detail="The brief could not be posted. Try again.")
    await _mark(email, BRIEF_STAMP_KEY, day.isoformat())
    return {"posted": True, "message_id": message_id, "preview": lead}


# ── BUD-1: the hello (D177, `onboarding.md` §13) ─────────────────────────────

#: The row id of the hello. The stamp is the dedupe, not this id: each tab
#: mints its own session, so a fixed id would not stop a second tab.
HELLO_MESSAGE_ID = "buddy-hello"
#: The template the hello draws its chips with (``genUITemplates.tsx``).
HELLO_TEMPLATE = "buddyHello"
#: The chat's name. The hello is the first thing a new member sees there.
HELLO_TITLE = "Welcome"
#: The words of the hello: ONE constant. ``{opener}`` is the greeting for the
#: member's time of day, with the first name when there is one: "Good morning,
#: Vijay." or "Good morning." (PZ-39). It names no model and no inner service.
HELLO_COPY = (
    branded("{opener} Welcome to Metorite. It can look like a lot at first, and "
    "that's okay. You don't have to learn it all today. I'm here whenever "
    "you need me. Ask me anything, and I'll show you where it is.")
)
#: The chips, as ids the client maps to an action (``buddyHello`` in
#: ``genUITemplates.tsx``). The ids are the contract with the client.
HELLO_CHIPS: tuple[dict[str, str], ...] = (
    {"id": "tour", "label": "Show me around"},
    {"id": "ask", "label": "What can you do here?"},
    {"id": "look", "label": "I'll look around"},
)
_NAME_SQL = (
    "SELECT NULLIF(btrim(display_name), '') FROM app_user "
    "WHERE organization_id = CAST(:org AS uuid) AND lower(email) = lower(:m) "
    "LIMIT 1"
)


def hello_text(
    display_name: str | None, zone: str | None = None, now: datetime | None = None,
) -> str:
    """The hello for a member: the greeting for the hour of *zone*, then the
    first word of the display name when there is one. Pure, so a unit test
    holds it. The greeting comes from ``acb_common.today.greeting_for``, the
    one table (PZ-39)."""
    from acb_common.today import greeting_for
    from gateway.reach.plan import first_name

    word = greeting_for(zone, now)
    # One first-name rule for the product. No name gives a greeting alone.
    name = first_name(display_name, "") if str(display_name or "").split() else ""
    return HELLO_COPY.format(opener=f"{word}, {name}." if name else f"{word}.")


def hello_event() -> dict[str, Any]:
    """The custom event of the hello row. A cutoff of 0 draws the text first
    and the chips under it (``reminder_event`` is the model)."""
    return {
        "name": "generative_ui",
        "value": {
            "type": "template",
            "props": {"name": HELLO_TEMPLATE, "data": {"chips": list(HELLO_CHIPS)}},
        },
        "segmentCutoff": 0,
    }


def _display_name(org: str, email: str) -> str | None:
    from acb_graph import tenant_session
    from sqlalchemy import text

    with tenant_session(org) as s:
        row = s.execute(text(_NAME_SQL), {"org": org, "m": email}).first()
    return None if row is None or row[0] is None else str(row[0])


_ZONES_SQL = (
    "SELECT (SELECT timezone FROM user_settings "
    "WHERE organization_id = CAST(:org AS uuid) AND lower(user_id) = lower(:m) "
    "ORDER BY updated_at DESC LIMIT 1), "
    "(SELECT NULLIF(btrim(timezone), '') FROM people "
    "WHERE organization_id = CAST(:org AS uuid) AND lower(email) = lower(:m) LIMIT 1)"
)


def _member_zone(org: str, email: str) -> str:
    """The member's zone for the hello: ``user_settings.timezone``, then
    ``people.timezone``, through ``resolve_zone``. Read from the member's own
    rows in the bound tenant, never from the request (R5). A failed read gives
    the defaults of ``resolve_zone()`` and never fails the hello."""
    from acb_common.today import resolve_zone

    try:
        from acb_graph import tenant_session
        from sqlalchemy import text

        with tenant_session(org) as s:
            row = s.execute(text(_ZONES_SQL), {"org": org, "m": email}).first()
        return resolve_zone(*(str(v or "") for v in (row or ())))
    except Exception as exc:
        _log.warning("chat_brief.hello_zone_failed", error=type(exc).__name__)
        return resolve_zone()


def _set_title(org: str, session_id: str, title: str) -> None:
    from acb_graph import tenant_session
    from sqlalchemy import text

    with tenant_session(org) as s:
        s.execute(
            text("UPDATE chat_session SET title = :t WHERE id = :id"),
            {"t": title, "id": session_id},
        )


async def _claim_hello(email: str) -> bool:
    """Claim ``buddy_hello_at`` first-write-wins, in ONE statement
    (``me._claim_first_mark``). True when this call took the mark. The
    database decides, never a compare of times: two tabs in the same
    millisecond carry the same time (task 3537). The loser posts nothing."""
    from gateway.routes.admin import me

    async with me._tenant_session() as db:
        won = await me._claim_first_mark(db, email, "buddy_hello_at")
    return won


async def _release_hello(email: str) -> None:
    """Give the claim back when the post failed, so the next visit tries
    again. Best effort: a failure here only loses the hello."""
    from gateway.routes.admin import me

    try:
        async with me._tenant_session() as db:
            await me._write_shell(db, email, {"buddy_hello_at": None}, "stamp")
    except Exception as exc:
        _log.warning("chat_brief.hello_release_failed", error=str(exc)[:160])


@router.post(
    "/sessions/{session_id}/buddy-hello",
    summary="Post the first-visit hello as the first assistant turn (BUD-1)",
)
async def post_buddy_hello(
    session_id: str,
    response: Response,
    user: UserContext = Depends(get_current_user),
) -> Any:
    """200 with the row's id and text, 204 for no row (the stamp is taken, or
    the room is shared), 404 while ``GUIDE_ORGS`` is off or for a session the
    member cannot reach. The tenant and the member come from the session."""
    from acb_common.guide_flags import guide_allowed

    org = str(getattr(user, "organization_id", None) or "")
    email = (user.email or "").strip()
    if not org or not email or not guide_allowed(org):
        raise HTTPException(status_code=404, detail="Not Found")

    room = await asyncio.to_thread(
        resolve_room_access, session_id, email, organization_id=org,
    )
    if not room.can_read:
        raise HTTPException(status_code=404, detail="Session not found")
    if not room.can_send:
        raise HTTPException(status_code=room.refusal_status, detail=room.denied("say hello"))
    await chat_deleted.refuse_if_deleted(room, session_id, org)  # task 6075
    if room.is_shared:
        return _nothing(response)

    # The stamp first, atomically: the loser gets 204 and no row.
    try:
        won = await _claim_hello(email)
    except Exception as exc:
        _log.warning("chat_brief.hello_claim_failed", error=str(exc)[:160])
        raise HTTPException(status_code=503, detail="The hello could not be posted. Try again.") from exc
    if not won:
        return _nothing(response)

    name = await asyncio.to_thread(_display_name, org, email)
    zone = await asyncio.to_thread(_member_zone, org, email)
    lead = hello_text(name, zone, _now())
    agent = (room.agent_name or "").strip() or DEFAULT_AGENT
    posted = False
    try:
        posted = await asyncio.to_thread(
            _post_row, session_id, HELLO_MESSAGE_ID, member=email, agent_name=agent,
            organization_id=org, lead=lead, event=hello_event(),
            now_ms=int(_now().timestamp() * 1000),
            make_chat=room.unknown_session,
        )
    except Exception as exc:
        _log.warning("chat_brief.hello_post_failed", error=str(exc)[:160])
    if not posted:
        await _release_hello(email)
        raise HTTPException(status_code=503, detail="The hello could not be posted. Try again.")
    # The row exists, so the stamp stays whatever the title does: a missing
    # title is cheap, a second hello is not. A crash between the claim and the
    # post leaves a stamp with no row, and that stays accepted: a lost hello
    # is cheaper than a double one.
    try:
        await asyncio.to_thread(_set_title, org, session_id, HELLO_TITLE)
    except Exception as exc:
        _log.warning("chat_brief.hello_title_failed", error=str(exc)[:160])
    return {"posted": True, "message_id": HELLO_MESSAGE_ID, "preview": lead, "title": HELLO_TITLE}
