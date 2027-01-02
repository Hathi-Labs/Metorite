"""The assistant on the linked number of a company (WN-10 part 2, D286).

Spec: ``project-docs/specs/team_chats.md`` §7.12.8. The link service gives one
direct message at a time to its door in the gateway (``wa_door.wa_direct``), and
:func:`take` does the work. It reads and writes no message of a group.

**What the door knows is sure.** The org is the org of the signed header. The
device must be the device of that org now, with "Send to the team" on. Each read
and each write runs in that org, so a code of another org links nobody.

**Who the sender is.** A link holds the device, the address of the member there
(``sender_id``, a LID) and the phone. A text counts as the member's only when all
three are the ones of an active link, and the member is active.

**One id acts once.** WhatsApp can give a message again. ``whatsapp_bot_messages``
holds each id, with the org, the device and the sender in it, so nobody can use up
the id of another person. STOP and START work by the time of the message
(``reach.consent``), so an old one that comes late changes nothing.

**The answer to the service** is ``linked`` or ``none``. ``none`` takes the person
off its list. A reply to the member goes later, beside the request.

The bot's own helpers do the rest (``inbound`` and ``bot_run``). This module holds
only what differs.

Fences: ``tests/unit/test_wa_direct.py`` and ``tests/unit/test_wa_direct_r8.py``.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Coroutine
from datetime import datetime
from typing import Any

from acb_common import get_logger
from acb_common.brand import branded
from gateway.db import bind_tenant, release_tenant, tenant_session
from gateway.reach import consent, replies
from gateway.reach import requests as reach_requests
from gateway.routes.whatsapp_channel import bot_run, inbound
from gateway.routes.whatsapp_channel.link import code_hash
from sqlalchemy import text

_log = get_logger(__name__)

LINKED = "linked"
NONE = "none"

REPLY_LINKED_MORE = branded(
    " Send START to get messages here about work that needs you. Send STOP at any "
    "time to end them.")

_LINKS_SQL = """
SELECT l.organization_id::text AS organization_id, l.member_email, l.is_current,
       l.sender_id
  FROM whatsapp_member_links l
  JOIN app_user u ON u.organization_id = l.organization_id
                 AND lower(u.email) = lower(l.member_email)
                 AND u.status = 'active'
 WHERE l.organization_id = CAST(:org AS uuid)
   AND l.device_jid = :device AND l.wa_id = :wa
   AND l.status = 'active'
"""

_PENDING_SQL = """
SELECT l.id::text AS id, l.member_email
  FROM whatsapp_member_links l
  JOIN app_user u ON u.organization_id = l.organization_id
                 AND lower(u.email) = lower(l.member_email)
                 AND u.status = 'active'
 WHERE l.organization_id = CAST(:org AS uuid)
   AND l.code_hash = :h AND l.status = 'pending' AND l.code_expires_at > now()
   FOR UPDATE OF l
"""

_PHONE_SQL = """
SELECT member_email FROM whatsapp_member_links
 WHERE organization_id = CAST(:org AS uuid) AND wa_id = :wa AND status = 'active'
"""

#: The members whose links :data:`_REVOKE_SQL` ends. The address can have a link
#: with an older number, and that link can be of another member.
_GOING_SQL = """
SELECT DISTINCT lower(member_email) FROM whatsapp_member_links
 WHERE organization_id = CAST(:org AS uuid) AND status = 'active'
   AND (wa_id = :wa OR (device_jid = :device AND sender_id = :sid))
 ORDER BY 1
"""

#: The phone or the address of the member had another link in this org.
_REVOKE_SQL = """
UPDATE whatsapp_member_links
   SET status = 'revoked', revoked_at = now(), is_current = false
 WHERE organization_id = CAST(:org AS uuid) AND status = 'active'
   AND (wa_id = :wa OR (device_jid = :device AND sender_id = :sid))
"""

#: The link holds from now, and not from the time of its message. The messages can
#: come in another order, and a STOP that came first has no link to bind. So a START
#: from before this moment never counts, and the member sends it again.
_ACTIVATE_SQL = """
UPDATE whatsapp_member_links
   SET status = 'active', wa_id = :wa, device_jid = :device, sender_id = :sid,
       linked_at = now(), is_current = true
 WHERE id = CAST(:id AS uuid) AND status = 'pending'
"""

_KNOWN_SQL = bot_run._KNOWN_SQL


async def links_of(org: str, device: str, wa_id: str) -> list[Any]:
    """The active link of *wa_id* through *device*, for an active member of
    *org*, in the shape of ``inbound._active_links_for_phone``."""
    async with tenant_session(org) as db:
        return list((await db.execute(text(_LINKS_SQL), {
            "org": org, "device": device, "wa": wa_id})).mappings().all())


def message_key(org: str, device: str, sender_id: str, message_id: str) -> str:
    """The ``wamid`` of one direct message. A person chooses the id of a message,
    so the org, the device and the sender are in it."""
    raw = "\x1f".join((org, device, sender_id, message_id))
    return "wadm-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ── The work beside the request ─────────────────────────────────────────────

_LATER: set[asyncio.Task[Any]] = set()


def _later(work: Coroutine[Any, Any, Any]) -> None:
    task = asyncio.get_running_loop().create_task(work)
    _LATER.add(task)
    task.add_done_callback(_LATER.discard)


async def _reply(org: str, email: str, wa_id: str, device: str, key: str, kind: str,
                 body: str) -> None:
    """One fixed text. It goes through the same send as each answer."""
    await bot_run._send_bound(
        bot_run.RunRequest("", org, email, wa_id, key, "", device), body, kind=kind)


# ── The door ────────────────────────────────────────────────────────────────

async def take(org: str, body: dict[str, Any], at: datetime) -> tuple[str, str]:
    """Act on one direct message. Returns ``linked`` or ``none``, and a fixed code
    for the log. Raises when the database fails, so the service tries again. *at*
    is the time of WhatsApp. The caller checked the device."""
    token = bind_tenant(org)
    try:
        if body["kind"] == "link":
            return await _link(org, body)
        return await _text(org, body, at)
    finally:
        release_tenant(token)


async def _link(org: str, body: dict[str, Any]) -> tuple[str, str]:
    from gateway.team_channels import people

    device, sender, wa_id = body["device"], body["sender_id"], body["phone"]
    key = message_key(org, device, sender, body["id"])
    mine = [lk for lk in await links_of(org, device, wa_id) if lk["sender_id"] == sender]
    kept = LINKED if mine else NONE
    if not inbound._WA_ID.fullmatch(wa_id) or body["forwarded"]:
        return kept, "link_shape"
    async with tenant_session() as db:
        if (await db.execute(text(_KNOWN_SQL), {"org": org, "wamid": key})).first():
            return kept, "link_again"
        code = inbound.normalise_code(inbound.link_code_attempt(body["text"]) or "")
        if code is None or inbound.is_limited(wa_id):
            return kept, "link_refused"
        await db.execute(text(inbound._PHONE_LOCK_SQL), {"wa": wa_id})
        # Before the lock of the code, as in a removal (``people.before_unlink``).
        await people.take_turn(db)
        row = (await db.execute(text(_PENDING_SQL), {
            "org": org, "h": code_hash(code)})).mappings().first()
        if row is None:
            inbound.record_failure(wa_id)
            return kept, "link_no_code"
        email = str(row["member_email"]).strip().lower()
        others = (await db.execute(text(_PHONE_SQL), {"org": org, "wa": wa_id})).all()
        if any(str(o[0]).strip().lower() != email for o in others):
            return kept, "link_other_person"
        params = {"org": org, "wa": wa_id, "device": device, "sid": sender}
        for going in (await db.execute(text(_GOING_SQL), params)).scalars().all():
            await people.before_unlink(db, going)
        await db.execute(text(_REVOKE_SQL), params)
        await db.execute(text(_ACTIVATE_SQL), {"id": row["id"], **{
            k: v for k, v in params.items() if k != "org"}})
        said = await inbound._success_text(db, org, email)
        await db.execute(text(bot_run._INSERT_SQL), {
            "org": org, "email": email, "wa": wa_id, "wamid": key, "direction": "in",
            "state": "replied", "sid": None, "code": None, "ctx": None, "device": device,
            "media": None})
    _later(_reply(org, email, wa_id, device, key, "linked", said + REPLY_LINKED_MORE))
    return LINKED, "linked"


async def _text(org: str, body: dict[str, Any], at: datetime) -> tuple[str, str]:
    device, sender, wa_id = body["device"], body["sender_id"], body["phone"]
    links = [lk for lk in await links_of(org, device, wa_id) if lk["sender_id"] == sender]
    link = bot_run.current_link(links)
    if link is None:
        return NONE, "not_linked"
    email = str(link["member_email"]).strip().lower()
    key = message_key(org, device, sender, body["id"])
    words = str(body["text"]).strip()
    said = inbound._CONSENT_WORDS.get(words.casefold())
    if said is not None and not body["forwarded"]:
        # The change comes first, and a repeat of it is safe. The row says
        # whether this id got its answer.
        if said == "stop":
            yes = (await consent.stop_phone(org, wa_id, at)).yes
            reply = None if yes else inbound.REPLY_STOP
        else:
            await consent.start_phone(org, wa_id, at)
            on = await reach_requests.may_nudge_phone(org, email, wa_id)
            reply = inbound.REPLY_START if on else inbound.REPLY_START_OFF
        new = await bot_run._insert(
            org=org, email=email, wa_id=wa_id, wamid=key, direction="in",
            state="replied", session_id=None, device_jid=device)
        if new is not None and reply is not None:
            _later(_reply(org, email, wa_id, device, key, said, reply))
        return LINKED, said
    async with tenant_session() as db:
        if (await db.execute(text(_KNOWN_SQL), {"org": org, "wamid": key})).first():
            return LINKED, "text_again"
    word = None if body["forwarded"] else replies.word_of(words)
    if word is not None:
        # LATER or FEWER about a nudge of this number (WN-4 part B). The act comes
        # first, so a fault makes the service send the message again.
        quoted = body.get("reply_to_id") or None
        answer = await replies.act(org, email, wa_id, word, quoted)
        if answer is not None:
            new = await bot_run._insert(
                org=org, email=email, wa_id=wa_id, wamid=key, direction="in",
                state="replied", session_id=None, context_wamid=quoted, device_jid=device)
            if new is not None:
                _later(_reply(org, email, wa_id, device, key, word, answer))
            return LINKED, word
    req = await bot_run.record_inbound(links, wa_id, key, words, body.get("reply_to_id") or None,
                                       device_jid=device,
                                       forwarded=bool(body["forwarded"]))
    if req is not None:
        bot_run.start(req)
    return LINKED, "text"

