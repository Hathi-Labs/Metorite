"""Chat on WhatsApp — what the bot number does with a webhook batch (WS-47 WAC-2).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §5.2, §5.3, §5.4
("Link redemption, as WAC-2 builds it") and §5.9.

``gateway.routes.whatsapp.transport.webhook.receive_webhook`` splits each
batch by Meta number. The group of the bot number
(:func:`flags.bot_phone_number_id`) comes here, and never reaches the WS-20
inbox path. Every other group stays on that path, unchanged.

What this module does with the bot's group:

* **Fail closed.** With no ``WHATSAPP_APP_SECRET``, the route accepts an
  unsigned body in dev. This path then does nothing, in dev too (§5.9).
* **Dark.** With ``WHATSAPP_ASSISTANT_ENABLED`` off, or no bot token, the
  group is dropped with a log line. No reply, no write.
* **A status update** gets a log line with the status and no text.
* **A link message** ("Link me: <code>") redeems the code (§5.4). The
  organization comes from the code's row, never from the message. The row's
  org must also be on ``WHATSAPP_ASSISTANT_ORGS``.
* **An unknown phone with no code** gets :data:`REPLY_UNKNOWN`, which holds no
  org data, and nothing is written.
* **A linked phone with a text** (WAC-3) is recorded by
  :func:`bot_run.record_inbound` before the 200, and its run starts after
  the 200. The org comes from the phone's CURRENT link. A link message from
  an UNLINKED phone keeps the in-process redelivery record below, because
  that message has no org, so a tenant table cannot hold it.
* **STOP or START as a whole message** of a linked phone (WN-1,
  ``proactive_reach.md`` §20.3) sets the member's no or yes to nudges, in code
  and with no model (:func:`_consent_word`). A longer text, a forward or a tap
  that holds the word is a normal message.
* **A tap on a reply button or a list row** (WAC-10a) is recorded like a
  text, with the tapped title as the text (:func:`tap_text`).
* **A photo or a document** of a linked phone is recorded like a text, for an
  org on ``WHATSAPP_BOT_FILES_ORGS`` (FILES-5a, :func:`_record_file`). Its bytes
  come after the 200 (``files.py``).
* **A voice note** of such an org is recorded too (FILES-5b, ``voice.py``).
* **Any other photo, file or sound** gets :data:`REPLY_UNREAD`, or
  :data:`REPLY_NO_PLAYER` in such an org, once a minute at most. Nothing
  downloads it.
* **A template button, a Flow reply or a reaction** gets no action (WAC-4,
  WAC-11).

The replies are FIXED texts (§5.4 table). Only the success reply holds org
data, and it goes only to the phone that just proved it holds the code. The
route sends them AFTER its 200, as a background task, so a slow Graph call
never makes Meta send the batch again (:func:`send_replies`).

**Two unbound reads, and no others.** :func:`_active_links_for_phone` and
:func:`_code_rows` find the organization, so they cannot run bound. Each
reads only through a SECURITY DEFINER function of migration
``whatsapp_member_link_lookups``, granted to ``acb_app`` alone. Every write runs
in ``tenant_session`` with the org that the code's row names (R5).

Fences: ``tests/unit/test_wac_bot_inbound.py`` (database-free) and
``tests/unit/test_wac_bot_link_r8.py`` (R8, FORCE RLS as a non-privileged role).
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from acb_common.brand import branded
from gateway.db import bind_tenant, get_db, release_tenant, tenant_session
from gateway.reach import consent, replies
from gateway.reach import requests as reach_requests
from gateway.routes.whatsapp_channel import bot_run, files, flags, voice
from gateway.routes.whatsapp_channel.link import CODE_ALPHABET, CODE_LENGTH, code_hash
from sqlalchemy import text

_log = get_logger(__name__)

# ── The fixed replies (§5.4) ────────────────────────────────────────────────

REPLY_UNKNOWN = (
    branded("Hi, this is Metorite. To chat with your workspace, open My Profile in "
    "Metorite and select Chat on WhatsApp.")
)
NO_CURRENT = "no_current_link"
#: The kinds that a phone gets once in :data:`UNREAD_QUIET_S`, also for an album.
_ONE_NOTICE = ("unread", NO_CURRENT)
#: It names no org, because the phone may belong to several.
REPLY_NO_CURRENT = (
    branded("Hi, this is Metorite. This phone has no active workspace now. To chat here, open "
    "My Profile in Metorite and link this phone again.")
)
REPLY_FAILED = (
    branded("That link code did not work. Open My Profile in Metorite and get a new link.")
)
#: H-391: a forwarded message that holds an answer to a reply code. Only the
#: member's own typed reply approves an email act, so a forward does nothing.
REPLY_FORWARDED = (
    "A forwarded message cannot approve a request, so nothing was sent or "
    "changed. Type YES and the code as a new message."
)
#: Task 4733 (WB-45): a forwarded "Link me:" message. Another person wrote it,
#: so its code is not the member's to redeem.
REPLY_FORWARDED_LINK = (
    branded("A forwarded message cannot link this phone. Open My Profile in "
    "Metorite and get your own link.")
)
REPLY_OTHER_PERSON = (
    branded("This phone is already linked to another Metorite account. Unlink it "
    "there first.")
)
#: FILES-5 (task 6748): a linked member sent a photo, a file or a recording that
#: nothing reads, and silence looks like a fault. It holds no org data. An org on
#: ``WHATSAPP_BOT_FILES_ORGS`` gets :data:`REPLY_NO_PLAYER` in its place.
REPLY_UNREAD = (
    branded("I cannot read photos, files or voice notes on WhatsApp yet. Type "
    "your question here, or add the photo or file to a chat in Metorite.")
)
#: FILES-5b: the same, for an org whose photos, files and voice notes Mira reads.
REPLY_NO_PLAYER = (
    "I cannot open a video or an audio file yet. Send a voice note, a photo or a "
    "document, or type your question."
)
#: WN-1: the member said yes. Meta asks that the text names the business and
#: says that the person agrees to its messages.
REPLY_START = (
    branded("Yes, saved. You agree that Metorite sends you messages here about work that "
    "needs you, a few a day at most. Send STOP at any time to end them.")
)
#: WN-1: a START that did not turn the messages on for this phone.
REPLY_START_OFF = (
    branded("The messages are not on for this phone. Send START again, or open My Profile in "
    "Metorite.")
)
#: WN-1: the member said no.
REPLY_STOP = (
    branded("Stopped. Metorite does not start messages to you here now. You can still ask me "
    "questions. Send START to turn the messages on again.")
)
_REPLY_LINKED = (
    "Linked to {org} as {member}. Ask me about your tasks, projects or calendar."
)

#: A sender id as the table's CHECK holds it: digits only.
_WA_ID = re.compile(r"[0-9]{6,20}")

#: "Link me: <code>", in any case and with any spacing. Everything after the
#: colon is the code attempt, so "Link me:" with a bad code is a failed code.
_LINK_ME = re.compile(r"\A\s*link\s*me\s*:(?P<rest>.*)\Z", re.IGNORECASE | re.DOTALL)

#: Crockford decoding: the letters a person can type for a digit.
_CROCKFORD = str.maketrans({"O": "0", "I": "1", "L": "1"})

#: Meta message types that get no action: a template button (WAC-4 and WAC-7
#: own those), a reaction, and Meta's own notices. An ``interactive`` message
#: that is a tap gets out of this set (:func:`tap_text`). Any other
#: interactive reply, a Flow's for one (WAC-11), still gets no action.
_NO_ACTION_TYPES = frozenset({
    "interactive", "button", "reaction", "system", "unsupported", "order",
    "request_welcome",
})

#: Meta message types that hold a file. Nothing reads one with the flag of
#: FILES-5a off. With it on, a voice note is an ``audio`` too, and nothing reads a
#: video or an audio file.
_UNREAD_TYPES = frozenset({"image", "video", "audio", "document"})

#: The longest tap text kept. A real title is at most 24 + 72 characters.
_TAP_MAX = 200


def tap_text(raw: Any) -> str | None:
    """The member's turn for a tap on a reply button or a list row (WAC-10a).

    The text is the title the member tapped, and for a row its description
    in brackets. It is untrusted input exactly like a typed text, and the id
    is never read (§5.11 "The tap is untrusted input"). None for any other
    interactive reply.
    """
    inter = raw.get("interactive") if isinstance(raw, dict) else None
    if not isinstance(inter, dict):
        return None
    kind = inter.get("type")
    reply = inter.get(kind) if kind in ("button_reply", "list_reply") else None
    if not isinstance(reply, dict):
        return None
    title = " ".join(str(reply.get("title") or "").split())
    if not title:
        return None
    desc = " ".join(str(reply.get("description") or "").split())
    text = f"{title} ({desc})" if kind == "list_reply" and desc else title
    return text[:_TAP_MAX]

# ── The per-sender limit (§5.4) ─────────────────────────────────────────────
#
# ⚠️ In-process and SINGLE-PROCESS. The counter lives in this gateway process,
# so a restart resets it, and two workers would each keep their own. The
# gateway runs one process today (`deploy/hostinger/acb-gateway.service`). A
# move to several workers makes this limit advisory, and that move must
# replace it with a shared counter. The idiom is the deque limiter of
# `routes/workflows/hooks.py`.

FAILED_LIMIT = 5
FAILED_WINDOW_S = 15 * 60
_MAX_TRACKED_SENDERS = 10_000

_FAILED: dict[str, deque[float]] = {}


def _failures(wa_id: str, now: float) -> deque[float]:
    bucket = _FAILED.setdefault(wa_id, deque())
    while bucket and now - bucket[0] > FAILED_WINDOW_S:
        bucket.popleft()
    return bucket


def is_limited(wa_id: str) -> bool:
    """True when this sender has used up its failed redemptions."""
    now = time.monotonic()
    limited = len(_failures(wa_id, now)) >= FAILED_LIMIT
    if not _FAILED[wa_id]:
        del _FAILED[wa_id]
    return limited


def record_failure(wa_id: str) -> None:
    """Count one failed redemption for this sender."""
    now = time.monotonic()
    if len(_FAILED) >= _MAX_TRACKED_SENDERS:
        for key in [k for k, b in _FAILED.items()
                    if not b or now - b[-1] > FAILED_WINDOW_S]:
            del _FAILED[key]
    _failures(wa_id, now).append(now)


# ── The redelivery record ───────────────────────────────────────────────────
#
# Meta can deliver one message twice, and a 500 for another group of the same
# batch makes Meta send the whole batch again. This record maps each link
# message already handled, by (sender, wamid), to the reply it got. A repeat
# gets the same reply again: no second lookup, and no second count against
# the per-sender limit. A repeat of a SUCCESSFUL link message gets the success
# reply even when the sender is limited now (§5.4: a redelivery never gets
# the failure reply).
#
# ⚠️ In-process and SINGLE-PROCESS, like the limiter above, and bounded: at
# most `_HANDLED_CAP` entries for `_HANDLED_TTL_S` each. WAC-3's durable
# record (`whatsapp_bot_messages`) holds the other messages of a LINKED phone.
# A link message stays here, because its sender may have no org yet.

_HANDLED_CAP = 2_000
_HANDLED_TTL_S = 30 * 60

_HANDLED: OrderedDict[tuple[str, str], tuple[float, Reply]] = OrderedDict()


def handled_reply(wa_id: str, wamid: str | None) -> Reply | None:
    """The reply that this message got before, or None when it is new."""
    if not wamid:
        return None
    key = (wa_id, wamid)
    hit = _HANDLED.get(key)
    if hit is None:
        return None
    if time.monotonic() - hit[0] > _HANDLED_TTL_S:
        del _HANDLED[key]
        return None
    return hit[1]


def remember_reply(wa_id: str, wamid: str | None, reply: Reply) -> None:
    """Keep the final reply of one link message, for a redelivery."""
    if not wamid:
        return
    now = time.monotonic()
    _HANDLED[(wa_id, wamid)] = (now, reply)
    _HANDLED.move_to_end((wa_id, wamid))
    while _HANDLED:
        oldest_key, (at, _reply) = next(iter(_HANDLED.items()))
        if len(_HANDLED) <= _HANDLED_CAP and now - at <= _HANDLED_TTL_S:
            break
        del _HANDLED[oldest_key]


# ── One "I cannot read that" for each burst (FILES-5) ───────────────────────
#
# An album of ten photos is ten messages, and Meta can deliver each one twice.
# So one phone gets the answer once in this time. The SEND records it, and not
# the webhook: a batch that answered 500 sent nothing, and its redelivery must
# still answer. In-process and SINGLE-PROCESS, like the limiter above.

UNREAD_QUIET_S = 60

_UNREAD_SENT: dict[str, float] = {}


def _unread_due(wa_id: str) -> bool:
    """True when this phone gets the answer now. It records the send."""
    now = time.monotonic()
    for key in [k for k, at in _UNREAD_SENT.items() if now - at > UNREAD_QUIET_S]:
        del _UNREAD_SENT[key]
    if wa_id in _UNREAD_SENT:
        return False
    _UNREAD_SENT[wa_id] = now
    return True


# ── One answer for each STOP or START (WN-1) ────────────────────────────────
#
# Meta can deliver one message twice. The SEND records the answer, as
# `_unread_due` does and for the same reason: a batch that answered 500 sent
# nothing, so its redelivery must still answer. In-process, like the rest.

_CONSENT_SENT: OrderedDict[str, float] = OrderedDict()


def _consent_due(wamid: str) -> bool:
    """True when this STOP or START has no answer yet. It records the send."""
    now = time.monotonic()
    while _CONSENT_SENT:
        oldest, at = next(iter(_CONSENT_SENT.items()))
        if len(_CONSENT_SENT) <= _HANDLED_CAP and now - at <= _HANDLED_TTL_S:
            break
        del _CONSENT_SENT[oldest]
    if wamid in _CONSENT_SENT:
        return False
    _CONSENT_SENT[wamid] = now
    return True


# ── The reply ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Reply:
    """One message for the bot to send. ``kind`` names the case for the log,
    so no log line needs the text."""

    to: str
    text: str
    kind: str
    #: The message that this answers, when it gets one answer only (WN-1).
    wamid: str | None = None


def normalise_code(rest: str) -> str | None:
    """The code as the issue route made it, or None when it cannot be one.

    Upper case, with spaces and hyphens removed, and O, I and L mapped as
    Crockford decoding maps them. This runs BEFORE :func:`link.code_hash`,
    because the hash is of the exact code.
    """
    code = re.sub(r"[\s\-]+", "", rest).upper().translate(_CROCKFORD)
    if len(code) != CODE_LENGTH or any(c not in CODE_ALPHABET for c in code):
        return None
    return code


def link_code_attempt(body: str) -> str | None:
    """The text after "Link me:", or None when the message is not a link message."""
    match = _LINK_ME.match(body or "")
    return match.group("rest") if match else None


# ── The two cross-tenant reads ──────────────────────────────────────────────


async def _active_links_for_phone(wa_id: str) -> list[Any]:
    """Every active link of one phone, across every tenant.

    Tenant DISCOVERY, so the read cannot run bound. It reads only through the
    SECURITY DEFINER ``whatsapp_member_links_for_phone``. No row when the
    function's owner cannot see through RLS, which reads as an unknown phone.
    """
    db = await get_db()
    try:
        return list((await db.execute(
            text("SELECT organization_id::text AS organization_id, "
                 "member_email, is_current "
                 "FROM public.whatsapp_member_links_for_phone(:wa)"),
            {"wa": wa_id},
        )).mappings().all())
    finally:
        await db.close()


async def _code_rows(hashed: str, wa_id: str) -> list[Any]:
    """The row of one link code: pending and live, or active for THIS phone.

    Tenant DISCOVERY: the sender of a code does not say which org issued it.
    It reads only through the SECURITY DEFINER ``whatsapp_member_link_for_code``,
    which never returns a row of another phone.
    """
    db = await get_db()
    try:
        return list((await db.execute(
            text("SELECT id::text AS id, organization_id::text AS organization_id, "
                 "member_email, status, code_expires_at "
                 "FROM public.whatsapp_member_link_for_code(:h, :wa)"),
            {"h": hashed, "wa": wa_id},
        )).mappings().all())
    finally:
        await db.close()


# ── The redemption, inside the code's tenant ────────────────────────────────

#: DB-global, on the phone: it serialises the one-person check and the
#: is_current choice of two redemptions from one phone, in any orgs.
_PHONE_LOCK_SQL = (
    "SELECT pg_advisory_xact_lock(hashtextextended('wac_link_phone:' || :wa, 0))"
)

_LOCK_PENDING_SQL = """
SELECT id FROM whatsapp_member_links
 WHERE id = CAST(:id AS uuid)
   AND status = 'pending'
   AND code_expires_at > now()
   FOR UPDATE
"""

#: The member links this phone in this org again with a new code. The old
#: row gives way, so the partial unique index on (wa_id, org) holds.
_REVOKE_SAME_ORG_SQL = """
UPDATE whatsapp_member_links
   SET status = 'revoked', revoked_at = now(), is_current = false
 WHERE organization_id = CAST(:org AS uuid)
   AND wa_id = :wa
   AND status = 'active'
"""

#: The member links this phone with the bot, and it has a link of the company
#: number in this org (WN-10). The lookups of the bot do not show that one.
_COMPANY_LINKS_SQL = """
SELECT member_email FROM whatsapp_member_links
 WHERE organization_id = CAST(:org AS uuid)
   AND wa_id = :wa AND status = 'active' AND device_jid IS NOT NULL
"""

#: The row as it stands now, after the locked re-check found it not pending.
_ROW_STATE_SQL = """
SELECT status, wa_id FROM whatsapp_member_links WHERE id = CAST(:id AS uuid)
"""

_ACTIVATE_SQL = """
UPDATE whatsapp_member_links
   SET status = 'active', wa_id = :wa, linked_at = now(), is_current = :cur
 WHERE id = CAST(:id AS uuid)
   AND status = 'pending'
"""

_NAMES_SQL = """
SELECT o.display_name AS org_name,
       (SELECT NULLIF(btrim(u.display_name), '')
          FROM app_user u
         WHERE lower(u.email) = lower(:email)
           AND u.organization_id = CAST(:org AS uuid)
         LIMIT 1) AS member_name
  FROM organization o
 WHERE o.id = CAST(:org AS uuid)
"""


async def _activate(db: Any, row: Any, wa_id: str) -> str:
    """Link the phone with the code's row. Returns the outcome.

    ``linked``, ``again`` (a redelivery: the row is already active for this
    phone), ``other_person`` or ``failed`` (the code went stale or was used).
    It writes only for ``linked``.
    """
    await db.execute(text(_PHONE_LOCK_SQL), {"wa": wa_id})
    if row["status"] == "active":
        # The function returns an active row only for this same phone.
        return "again"

    # Before the lock of the code, as in a removal (``people.before_unlink``).
    from gateway.team_channels import people

    await people.take_turn(db)

    held = (await db.execute(
        text(_LOCK_PENDING_SQL), {"id": row["id"]},
    )).mappings().all()
    if not held:
        # A concurrent copy of the same message from the same phone may have
        # linked the row first. That is a redelivery, not a failed code.
        now_row = (await db.execute(
            text(_ROW_STATE_SQL), {"id": row["id"]},
        )).mappings().first()
        if (now_row is not None and now_row["status"] == "active"
                and now_row["wa_id"] == wa_id):
            return "again"
        return "failed"

    member = str(row["member_email"]).strip().lower()
    org = str(row["organization_id"])
    links = (await db.execute(
        text("SELECT organization_id::text AS organization_id, member_email, "
             "is_current FROM public.whatsapp_member_links_for_phone(:wa)"),
        {"wa": wa_id},
    )).mappings().all()
    if any(str(lk["member_email"]).strip().lower() != member for lk in links):
        return "other_person"

    company = (await db.execute(
        text(_COMPANY_LINKS_SQL), {"org": org, "wa": wa_id},
    )).mappings().all()
    if any(str(lk["member_email"]).strip().lower() != member for lk in company):
        return "other_person"

    same_org = [lk for lk in links if lk["organization_id"] == org]
    current_elsewhere = any(
        lk["is_current"] for lk in links if lk["organization_id"] != org
    )
    if same_org or company:
        # The older link goes, with the WhatsApp id that it kept (task 7530).
        await people.before_unlink(db, member)
        await db.execute(text(_REVOKE_SAME_ORG_SQL), {"org": org, "wa": wa_id})
    is_current = not current_elsewhere if same_org else not any(
        lk["is_current"] for lk in links
    )
    await db.execute(
        text(_ACTIVATE_SQL), {"id": row["id"], "wa": wa_id, "cur": is_current},
    )
    return "linked"


async def _success_text(db: Any, org: str, email: str) -> str:
    names = (await db.execute(
        text(_NAMES_SQL), {"org": org, "email": email},
    )).mappings().first()
    org_name = (names["org_name"] if names else None) or "your organization"
    member = (names["member_name"] if names else None) or email.split("@", 1)[0]
    return _REPLY_LINKED.format(org=org_name[:100], member=member[:100])


async def redeem(wa_id: str, rest: str, wamid: str | None = None) -> Reply:
    """Redeem the link code that *wa_id* sent. Returns the one reply.

    A message handled before gets its earlier reply again, BEFORE the limiter
    and with no lookup (the redelivery record above).
    """
    prior = handled_reply(wa_id, wamid)
    if prior is not None:
        _log.info("whatsapp_channel.link.redelivered", phone_hint=wa_id[-4:],
                  kind=prior.kind)
        return prior
    reply = await _redeem_once(wa_id, rest)
    remember_reply(wa_id, wamid, reply)
    return reply


async def _redeem_once(wa_id: str, rest: str) -> Reply:
    hint = wa_id[-4:]
    if is_limited(wa_id):
        _log.info("whatsapp_channel.link.rate_limited", phone_hint=hint)
        return Reply(wa_id, REPLY_FAILED, "failed")

    code = normalise_code(rest)
    rows = await _code_rows(code_hash(code), wa_id) if code else []
    if len(rows) != 1:
        record_failure(wa_id)
        _log.info("whatsapp_channel.link.code_refused", phone_hint=hint,
                  reason="shape" if code is None else "no_row")
        return Reply(wa_id, REPLY_FAILED, "failed")

    row = rows[0]
    org = str(row["organization_id"])
    if not flags.org_allowed(org):
        record_failure(wa_id)
        _log.info("whatsapp_channel.link.org_closed", phone_hint=hint,
                  organization_id=org)
        return Reply(wa_id, REPLY_FAILED, "failed")

    token = bind_tenant(org)
    try:
        async with tenant_session() as db:
            outcome = await _activate(db, row, wa_id)
            text_ = (await _success_text(db, org, str(row["member_email"]))
                     if outcome in ("linked", "again") else None)
    finally:
        release_tenant(token)

    _log.info("whatsapp_channel.link.redeemed", phone_hint=hint,
              organization_id=org, link_id=row["id"], outcome=outcome)
    if outcome == "other_person":
        return Reply(wa_id, REPLY_OTHER_PERSON, "other_person")
    if outcome == "failed" or text_ is None:
        record_failure(wa_id)
        return Reply(wa_id, REPLY_FAILED, "failed")
    return Reply(wa_id, text_, outcome)


# ── STOP and START (WN-1) ───────────────────────────────────────────────────

_CONSENT_WORDS = {"stop": "stop", "start": "start"}


def _consent_word(mtype: str, msg: Any) -> str | None:
    """``stop`` or ``start`` when the WHOLE typed text is that word, in any
    case. None for a longer text, a tap, a caption and a forward: another person
    wrote a forward, so it is not the member's own yes or no."""
    if mtype != "text" or is_forwarded(msg.raw):
        return None
    return _CONSENT_WORDS.get(str(msg.body_text or "").strip().casefold())


async def _active_in(org: str, email: str) -> bool:
    """True when *email* is an active member of *org*, as for a normal text."""
    token = bind_tenant(org)
    try:
        return await bot_run._member_active(org, email)
    finally:
        release_tenant(token)


async def _handle_consent(word: str, links: list[Any], wa_id: str, msg: Any) -> Reply | None:
    """Set the yes or the no of a linked phone, and answer with what is true now.

    A STOP covers each active link of the phone, in every org, and it asks no
    allowlist: a member may always stop. One org that fails does not hold the
    others back. The raise then makes Meta send the message again, and a repeat
    is safe (``consent``). A START covers the CURRENT link of the phone
    only, for a member who is active in that org. A member can hold two current
    phones, and Reach sends to the newest one. So the reply says yes only when
    this phone is that one."""
    wamid = str(msg.wa_message_id or "").strip() or None
    current = bot_run.current_link(links)
    if word == "stop":
        failed: Exception | None = None
        yes = False
        for org in sorted({str(lk["organization_id"]) for lk in links}):
            try:
                yes = (await consent.stop_phone(org, wa_id, msg.sent_at)).yes or yes
            except Exception as exc:
                failed = exc
                _log.warning("whatsapp_channel.stop_failed", organization_id=org,
                             error_class=type(exc).__name__)
        if failed is not None:
            raise failed
        reply = None if yes else Reply(wa_id, REPLY_STOP, "stop", wamid)
    else:
        if current is None:  # the answer of a STOP names START, so say what works
            return Reply(wa_id, REPLY_NO_CURRENT, NO_CURRENT)
        if not flags.org_allowed(str(current["organization_id"])):
            _log.info("whatsapp_channel.start_closed", phone_hint=wa_id[-4:])
            return None
        org, email = str(current["organization_id"]), str(current["member_email"])
        if not await _active_in(org, email.strip().lower()):
            _log.info("whatsapp_channel.start_inactive", phone_hint=wa_id[-4:])
            return None
        await consent.start_phone(org, wa_id, msg.sent_at)
        on = await reach_requests.may_nudge_phone(org, email, wa_id)
        reply = Reply(wa_id, REPLY_START if on else REPLY_START_OFF, "start", wamid)
    if current is not None and wamid and flags.org_allowed(str(current["organization_id"])):
        # The message opens Meta's 24-hour window, and Reach reads the window
        # from this table. No thread turn and no run: ``replied`` is its end.
        org = str(current["organization_id"])
        token = bind_tenant(org)
        try:
            new = await bot_run._insert(
                org=org, email=str(current["member_email"]).strip().lower(), wa_id=wa_id,
                wamid=wamid, direction="in", state="replied", session_id=None)
        finally:
            release_tenant(token)
        if new is None and reply is not None and reply.text == REPLY_START_OFF:
            # Meta sent an old START again, maybe after a STOP. The member most
            # likely has the answer to it, so "not on, send START" would only confuse.
            return None
    return reply


# ── LATER and FEWER (WN-4 part B) ───────────────────────────────────────────

#: No word of code, so the assistant gets the message.
NOT_HANDLED = Reply("", "", "not_handled")


async def _handle_nudge_reply(links: list[Any], wa_id: str, msg: Any,
                              mtype: str) -> Reply | None:
    """Do what a LATER or a FEWER says about the nudge that it quotes, or answer
    :data:`NOT_HANDLED`. The company is the one that sent the nudge, also when it is
    not the current link of the phone. None is a message that got its answer."""
    word = replies.word_of(msg.body_text) if mtype == "text" else None
    quoted = str(msg.quoted_wa_message_id or "").strip()
    wamid = str(msg.wa_message_id or "").strip()
    if word is None or not quoted or not wamid or is_forwarded(msg.raw):
        return NOT_HANDLED
    for link in sorted(links, key=lambda lk: not lk["is_current"]):
        org = str(link["organization_id"])
        email = str(link["member_email"]).strip().lower()
        if not flags.org_allowed(org) or not await _active_in(org, email):
            continue
        token = bind_tenant(org)
        try:
            if await bot_run.is_known(org, wamid):
                # Meta sent the batch again. The answer goes only when the first
                # try did not send it (``_consent_due``), as for a STOP.
                return handled_reply(wa_id, wamid)
            said = await replies.act(org, email, wa_id, word, quoted)
            if said is None:
                continue
            # After the act, so a fault makes Meta send the message again. The row
            # also opens Meta's 24-hour window, which the one more message needs.
            new = await bot_run._insert(
                org=org, email=email, wa_id=wa_id, wamid=wamid, direction="in",
                state="replied", session_id=None, context_wamid=quoted)
        finally:
            release_tenant(token)
        if new is None:
            return handled_reply(wa_id, wamid)
        reply = Reply(wa_id, said, word, wamid)
        remember_reply(wa_id, wamid, reply)
        return reply
    return NOT_HANDLED


# ── One message, and the whole group ────────────────────────────────────────


def is_forwarded(raw: Any) -> bool:
    """True when Meta marks the message forwarded (``context.forwarded`` or
    ``context.frequently_forwarded``). Another person wrote a forwarded
    text, so it grounds no profile write (WS-63 PZ-6a fix round 2).

    The one definition (WB-45, M12). Only the JSON value ``true`` counts, so
    a malformed value reads as not forwarded. The HMAC check of the route
    limits the sender of that value to Meta."""
    context = raw.get("context") if isinstance(raw, dict) else None
    if not isinstance(context, dict):
        return False
    return context.get("forwarded") is True or context.get("frequently_forwarded") is True


async def _before_the_turn(links: list[Any], wa_id: str, msg: Any,
                           mtype: str) -> Reply | None:
    """What a linked phone gets with no turn and no model: the consent words, the
    words about a nudge, and the answer to a phone with no current link."""
    word = _consent_word(mtype, msg)
    if word is not None:
        return await _handle_consent(word, links, wa_id, msg)
    reply = await _handle_nudge_reply(links, wa_id, msg, mtype)
    if reply is NOT_HANDLED and bot_run.current_link(links) is None:
        # The member removed the current link, and a link of another org stays
        # (WN-2). Silence would look like a fault, so the reply says what to do.
        return Reply(wa_id, REPLY_NO_CURRENT, NO_CURRENT)
    return reply


async def _handle_message(msg: Any) -> Reply | bot_run.RunRequest | None:
    if msg.direction != "in" or msg.from_history or msg.is_echo \
            or msg.chat_kind != "dm":
        return None
    wa_id = str(msg.sender_wa_id or "")
    if not _WA_ID.fullmatch(wa_id):
        _log.warning("whatsapp_channel.bot.sender_refused", length=len(wa_id))
        return None
    mtype = str((msg.raw or {}).get("type") or "text")
    # A tap counts only with the WhatsApp profile on (WAC-10a ships dark).
    tap = (tap_text(msg.raw)
           if mtype == "interactive" and flags.native_ui_enabled() else None)
    if mtype in _NO_ACTION_TYPES and tap is None:
        _log.info("whatsapp_channel.bot.no_action", type=mtype[:20])
        return None

    rest = link_code_attempt(msg.body_text) if mtype == "text" else None
    if rest is not None:
        # Task 4733 (WB-45): another person wrote a forward, so its code links
        # nothing. It is not a failed try of this phone, so nothing counts it.
        # ⚠️ Answer HERE. A fall through to the turn below would store a live
        # code in the thread and send it to the model. No per-org flag gates
        # this, because no row names the org of the code yet.
        if is_forwarded(msg.raw):
            _log.info("whatsapp_channel.link.forwarded", phone_hint=wa_id[-4:])
            return Reply(wa_id, REPLY_FORWARDED_LINK, "forwarded")
        return await redeem(wa_id, rest, str(msg.wa_message_id or "") or None)

    links = await _active_links_for_phone(wa_id)
    if not links:
        return Reply(wa_id, REPLY_UNKNOWN, "unknown")
    reply = await _before_the_turn(links, wa_id, msg, mtype)
    if reply is not NOT_HANDLED:
        return reply
    # A linked phone (WAC-3). A text is recorded and runs after the 200, and
    # so is a tap on a button or a list row (WAC-10a), as its title. A photo or
    # a document is recorded too, in an org with files (FILES-5a). Each other
    # file gets one plain answer (FILES-5), also with a caption, because an
    # answer to the caption alone would miss the file. Any other type gets no
    # action.
    if mtype in _UNREAD_TYPES:
        link = bot_run.current_link(links)
        if link is None or not flags.org_allowed(str(link["organization_id"])):
            _log.info("whatsapp_channel.bot.unread_closed", phone_hint=wa_id[-4:])
            return None
        files_on = flags.files_enabled(str(link["organization_id"]))
        if files_on and msg.media is not None:
            if mtype in files.NO_CAPTION:
                return await _record_file(links, wa_id, msg)
            if msg.kind == voice.KIND:
                return await _record_voice(links, wa_id, msg)
        _log.info("whatsapp_channel.bot.unread_type", phone_hint=wa_id[-4:],
                  type=mtype)
        reads = files_on and mtype not in files.NO_CAPTION
        return Reply(wa_id, REPLY_NO_PLAYER if reads else REPLY_UNREAD, "unread")
    body = tap if tap is not None else str(msg.body_text or "").strip()
    wamid = str(msg.wa_message_id or "").strip()
    if (mtype != "text" and tap is None) or not body or not wamid:
        _log.info("whatsapp_channel.bot.linked_no_action",
                  phone_hint=wa_id[-4:], type=mtype[:20])
        return None
    # H-391: a forwarded answer to a reply code approves nothing. It runs no
    # model either: the member hears why, once.
    from acb_skills.whatsapp_acts import parse_code_answer

    answer = parse_code_answer(body) if is_forwarded(msg.raw) else None
    if answer is not None and answer.code:
        _log.info("whatsapp_channel.bot.forwarded_answer", phone_hint=wa_id[-4:])
        return Reply(wa_id, REPLY_FORWARDED, "forwarded")
    # WAC-4: the message that a tap or a swipe reply answers. A Confirm
    # counts only for the card that it names.
    context = str(msg.quoted_wa_message_id or "").strip() or None
    return await bot_run.record_inbound(links, wa_id, wamid, body,
                                        context_wamid=context,
                                        forwarded=is_forwarded(msg.raw))


async def _record_file(links: list[Any], wa_id: str,
                       msg: Any) -> bot_run.RunRequest | None:
    """Record a photo or a document of a linked phone (FILES-5a, §20.2).

    The turn holds the caption, or one word when there is none. A caption with a
    link code counts as none, so no live code reaches the thread or the model.
    """
    wamid = str(msg.wa_message_id or "").strip()
    if not wamid:
        _log.info("whatsapp_channel.bot.linked_no_action", phone_hint=wa_id[-4:],
                  type=str(msg.raw.get("type")))
        return None
    link = bot_run.current_link(links)
    forwarded = is_forwarded(msg.raw)
    caption = str(msg.body_text or "").strip()
    if link_code_attempt(caption) is not None:
        caption = ""
    return await bot_run.record_inbound(
        links, wa_id, wamid, caption or files.NO_CAPTION[str(msg.raw.get("type"))],
        context_wamid=str(msg.quoted_wa_message_id or "").strip() or None,
        forwarded=forwarded,
        media=files.media_of(msg, caption=bool(caption), stranger=forwarded and (
            link is None or flags.forward_guard_on(str(link["organization_id"])))))


async def _record_voice(links: list[Any], wa_id: str,
                        msg: Any) -> bot_run.RunRequest | None:
    """Record a voice note of a linked phone (FILES-5b, §20.3). Its turn holds
    ``voice.TURN_TEXT`` until the words come."""
    wamid = str(msg.wa_message_id or "").strip()
    if not wamid:
        _log.info("whatsapp_channel.bot.linked_no_action", phone_hint=wa_id[-4:],
                  type=voice.KIND)
        return None
    return await bot_run.record_inbound(
        links, wa_id, wamid, voice.TURN_TEXT,
        context_wamid=str(msg.quoted_wa_message_id or "").strip() or None,
        forwarded=is_forwarded(msg.raw), media=voice.media_of(msg))


async def handle_bot_group(
    sub_payload: dict[str, Any], *, signed: bool,
) -> list[Reply | bot_run.RunRequest]:
    """Act on the bot number's part of a webhook batch. Returns the work for
    after the 200: the fixed replies, and the runs of linked messages.

    *signed* is False when the box has no ``WHATSAPP_APP_SECRET``, so the
    route checked no signature. Then nothing happens, in dev too.
    """
    if not signed:
        _log.warning("whatsapp_channel.bot.refused_no_app_secret")
        return []
    if not flags.assistant_enabled():
        _log.info("whatsapp_channel.bot.dark_dropped")
        return []
    if flags.bot_credentials() is None:
        _log.warning("whatsapp_channel.bot.no_token_dropped")
        return []

    from whatsapp_ingestion.providers.webhook import parse_webhook

    result = parse_webhook(sub_payload)
    for st in result.statuses:
        # The status word and nothing else: no text, no phone. WAC-3 stores
        # the bot's own messages, and a delivery state attaches then.
        _log.info("whatsapp_channel.bot.status", status=str(st.status)[:20],
                  failed=bool(st.error))

    replies: list[Reply | bot_run.RunRequest] = []
    failed = 0
    for msg in result.messages:
        # One message that fails must not take the others with it. A run
        # that this batch already recorded must still start: its redelivery
        # finds the row and records nothing new.
        try:
            reply = await _handle_message(msg)
        except Exception as exc:
            failed += 1
            # The class only: a constraint DETAIL can hold a phone number.
            _log.warning("whatsapp_channel.bot.message_failed",
                         error_type=type(exc).__name__)
            continue
        if reply is not None:
            replies.append(reply)
    if failed:
        raise BotGroupFailed(failed, runs_of(replies))
    return replies


class BotGroupFailed(Exception):
    """Some messages of the bot's group failed (WAC-3).

    The route answers 500, so Meta sends the batch again. ``runs`` holds the
    runs that this batch recorded before or after the failure. The route
    starts them anyway, because their redelivery records nothing new.
    """

    def __init__(self, failed: int, runs: list[bot_run.RunRequest]) -> None:
        super().__init__(f"{failed} bot message(s) failed")
        self.failed = failed
        self.runs = runs


def runs_of(items: list[Any]) -> list[bot_run.RunRequest]:
    """The runs among the work for after the 200."""
    return [item for item in items if isinstance(item, bot_run.RunRequest)]


async def send_replies(items: list[Reply | bot_run.RunRequest]) -> None:
    """The work after the route's 200: start each run, then send each reply.

    A run (WAC-3) starts as a task of its own (:func:`bot_run.start`), so
    this returns as soon as the fixed replies are out, and a slow run never
    holds the response or its connection.

    Builds the Cloud API provider from the platform credentials, with no
    ``wa_accounts`` row (D-WAC-1). A failed send logs Meta's error fields
    only, never the exception text, which can carry a URL or a token.
    """
    for item in items:
        if isinstance(item, bot_run.RunRequest):
            bot_run.start(item)
    replies = [item for item in items if isinstance(item, Reply)]
    if not replies:
        return
    creds = flags.bot_credentials()
    if creds is None:
        _log.warning("whatsapp_channel.bot.no_token_at_send", replies=len(replies))
        return

    from gateway.routes.whatsapp.transport.connect import meta_error_fields
    from whatsapp_ingestion.providers.factory import build_provider

    try:
        provider = build_provider("cloud_api", creds)
    except ValueError as exc:
        _log.warning("whatsapp_channel.bot.provider_refused",
                     error_class=type(exc).__name__)
        return
    for reply in replies:
        if reply.kind in _ONE_NOTICE and not _unread_due(reply.to):
            continue
        if reply.wamid and not _consent_due(reply.wamid):
            continue
        try:
            await provider.send_text(reply.to, reply.text)
            _log.info("whatsapp_channel.bot.reply_sent", kind=reply.kind,
                      phone_hint=reply.to[-4:])
        except Exception as exc:
            if reply.kind in _ONE_NOTICE:
                _UNREAD_SENT.pop(reply.to, None)
            if reply.wamid:
                _CONSENT_SENT.pop(reply.wamid, None)
            _log.warning("whatsapp_channel.bot.reply_failed", kind=reply.kind,
                         phone_hint=reply.to[-4:], **meta_error_fields(exc))
