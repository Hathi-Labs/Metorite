"""The WhatsApp channel of Reach — the ONLY module of Reach that sends
(WS-59 RE-1a, ``proactive_reach.md`` §8.1).

One message goes out like this:

1. **The gates.** The assistant channel is on, and its allowlist holds the
   org (``whatsapp_channel.flags``). The bot has credentials.
2. **The link.** The member's ACTIVE and CURRENT link in this org, read in
   ``tenant_session(org)``. No link: skip ``no_link``.
3. **The window.** Meta allows free text for 24 hours after the member's
   last message. The latest inbound ``whatsapp_bot_messages`` row of the
   linked phone, within 23.5 hours, opens it. Open: ``send_text``. Closed:
   the message goes as the approved template the caller names, with its body
   parameters. With no template it skips ``window_closed``. The loop decides
   which template, and when it holds a message instead (RE-2a).
4. **The yes** (WN-1, §20.3). A nudge goes only to a link that holds a yes and
   no later stop. The read runs right before the send, also when the loop gave
   the link, so a STOP of a second ago holds. Only an act of the member of
   this moment (``own_act``) goes without a yes. No yes: skip ``no_consent``.
5. **The record.** A sent message becomes an ``out`` row of
   ``whatsapp_bot_messages`` and an assistant turn in the member's WhatsApp
   thread, with the id ``reach-<outbox id>``. So a reply to it has context.

**The number of the company** (WN-10, ``team_chats.md`` §7.12.8). A link through
the linked number of the company goes out through that number only
(:func:`_deliver_company`), with no window and no template.

The bot's own helpers do the record (``bot_run``). This module imports them
and copies none. A failed send logs Meta's error fields only, never the
exception text.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from acb_common.db import bind_tenant, release_tenant, tenant_session
from sqlalchemy import text

# The one retry classification lives in the provider package (WS-WB WB-1c).
from whatsapp_ingestion.providers.failure import send_failure

from gateway.reach import consent, flags

_log = get_logger("reach.whatsapp")

#: Meta's window is 24 hours. Reach keeps 30 minutes of margin.
WINDOW_HOURS = 23.5

#: A link of the number of the company (WN-10) counts only while the flag of that
#: number holds the org and the company has that device (``consent.usable_sql``).
#: Else the link is as if it was not there, and nothing goes through the bot for it.
#: An older link of the member with the bot then counts, with its own phone and yes.
_LINK_SQL = (
    "SELECT l.wa_id, l.device_jid FROM whatsapp_member_links l "
    "WHERE l.organization_id = CAST(:org AS uuid) "
    "AND lower(l.member_email) = lower(:m) "
    "AND l.status = 'active' AND l.is_current AND l.wa_id IS NOT NULL "
    f"AND {consent.usable_sql('l')} "
    "ORDER BY l.linked_at DESC NULLS LAST LIMIT 1"
)

#: The member holds a link with a number of the company, in any state of its device.
_COMPANY_LINK_SQL = (
    "SELECT EXISTS (SELECT 1 FROM whatsapp_member_links "
    "WHERE organization_id = CAST(:org AS uuid) AND lower(member_email) = lower(:m) "
    "AND status = 'active' AND is_current AND device_jid IS NOT NULL)"
)

#: The member's display name in this org, for the greeting of a template.
#: The WhatsApp link reply reads the same column (``inbound._NAMES_SQL``).
_NAME_SQL = (
    "SELECT NULLIF(btrim(display_name), '') FROM app_user "
    "WHERE organization_id = CAST(:org AS uuid) AND lower(email) = lower(:m) "
    "LIMIT 1"
)

_WINDOW_SQL = (
    "SELECT EXISTS (SELECT 1 FROM whatsapp_bot_messages "
    "WHERE organization_id = CAST(:org AS uuid) AND wa_id = :wa "
    "AND direction = 'in' "
    "AND received_at > now() - make_interval(mins => CAST(:mins AS int)))"
)


@dataclass(frozen=True)
class Delivery:
    """What one send did. ``state`` is ``sent``, ``skipped`` or ``failed``."""

    state: str
    regime: str | None = None
    reason: str | None = None
    provider_message_id: str | None = None


async def _linked(org: str, member: str) -> tuple[str, str | None] | None:
    """The linked phone, and the device of the company that it linked with. The
    device is None for a link with the bot of Metorite."""
    from gateway.team_channels.flags import team_number_allowed

    async with tenant_session(org) as db:
        row = (await db.execute(text(_LINK_SQL), {
            "org": org, "m": member, "team": team_number_allowed(org)})).first()
    return None if row is None else (str(row[0]), row[1])


async def linked_phone(org: str, member: str) -> str | None:
    """The member's linked phone in *org*, or None."""
    found = await _linked(org, member)
    return None if found is None else found[0]


async def window_open(org: str, wa_id: str) -> bool:
    """True when the linked phone wrote to the bot in the last 23.5 hours."""
    async with tenant_session(org) as db:
        return bool((await db.execute(text(_WINDOW_SQL), {
            "org": org, "wa": wa_id, "mins": int(WINDOW_HOURS * 60)})).scalar())


async def reach_state(org: str, member: str) -> tuple[str | None, bool]:
    """The member's linked phone or None, and True when its window is open."""
    found = await _linked(org, member)
    if found is None:
        return None, False
    # Meta's window binds the bot only (WN-10).
    return found[0], found[1] is not None or await window_open(org, found[0])


async def number_waits(org: str, member: str) -> bool | None:
    """True when the member linked with the number of the company, and that number
    cannot send now (WN-10). A request then waits, also when that number is gone and
    the member has no other link: it goes after a new link, or it expires (WN-12).
    None when Reach uses no link with a number of the company. A failed read is True."""
    from gateway.reach import team_number
    from gateway.team_channels.flags import team_number_allowed

    if not team_number_allowed(org):
        return None
    try:
        found = await _linked(org, member)
        if found is None:
            async with tenant_session(org) as db:
                held = (await db.execute(text(_COMPANY_LINK_SQL),
                                         {"org": org, "m": member})).scalar()
            return True if held is True else None
        if found[1] is None:
            return None
        number = await team_number.read(org)
    except Exception as exc:
        _log.warning("reach.whatsapp.read_failed", error_class=type(exc).__name__)
        return True
    return not (number.ready and number.device_jid == found[1])


async def display_name(org: str, member: str) -> str | None:
    """The member's display name in *org*, or None. Never raises."""
    try:
        async with tenant_session(org) as db:
            value = (await db.execute(text(_NAME_SQL), {"org": org, "m": member})).scalar()
    except Exception as exc:
        _log.warning("reach.whatsapp.name_failed", error_class=type(exc).__name__)
        return None
    return str(value) if value else None


def body_components(params: list[str] | None) -> list[dict[str, Any]] | None:
    """The ``components`` of a template send: one body with text parameters."""
    if not params:
        return None
    return [{"type": "body",
             "parameters": [{"type": "text", "text": p} for p in params]}]


def template_marker(template: str, params: list[str] | None) -> str:
    """What the thread records for a template send. The first parameter is
    the greeting name, so the marker keeps only the rest."""
    said = " / ".join(params[1:]) if params else ""
    return (f"(Sent the WhatsApp template {template}: {said}.)" if said
            else f"(Sent the WhatsApp template {template}.)")


def channel_ready(org: str) -> bool:
    """The assistant channel is on for *org* and the bot can send, or the number
    of the company may write to its team (WN-10)."""
    from gateway.routes.whatsapp_channel import flags as wa_flags
    from gateway.team_channels.flags import team_number_allowed

    return team_number_allowed(org) or (wa_flags.org_allowed(org) and wa_flags.bot_credentials() is not None)


async def deliver(org: str, member: str, *, kind: str, body: str, outbox_id: str,
                  template: str | None = None, template_params: list[str] | None = None,
                  reach: tuple[str | None, bool] | None = None,
                  record: str | None = None, own_act: bool = False) -> Delivery:
    """Send *body* to *member* on WhatsApp. Never raises.

    *own_act* is True only for a message that the member asked for now, such
    as "Send my brief now". Every other message is a nudge, and it needs the
    member's yes (WN-1). The default is the strict one.

    *reach* is the ``(wa_id, window_open)`` the loop already read, so the
    loop's choice and the send agree. None reads them here. *record* is
    what the thread records for a free-text send, when it is not *body*:
    the loop quotes text that a rule or a workflow wrote (RE-5, P2-4)."""
    from gateway.routes.whatsapp_channel import flags as wa_flags
    from gateway.team_channels.flags import team_number_allowed

    # Read the link again here, also with the flag off. The loop can hold a phone
    # that linked with the company, and the flag can go off before this send. That
    # phone never wrote to the bot, so the bot must not write to it.
    if not team_number_allowed(org) and not wa_flags.org_allowed(org):
        return Delivery("skipped", reason="channel_off")
    done = await _by_company(org, member, None if reach is None else reach[0], kind=kind,
                             body=body, outbox_id=outbox_id, record=record, own_act=own_act)
    if isinstance(done, Delivery):
        return done
    if not wa_flags.org_allowed(org):
        return Delivery("skipped", reason="channel_off")
    creds = wa_flags.bot_credentials()
    if creds is None:
        return Delivery("skipped", reason="no_credentials")
    if reach is None:
        try:
            # The window of the link of that one read. A second read of the link
            # could give a phone that linked with the company in between.
            reach = done, await window_open(org, done)
        except Exception as exc:
            _log.warning("reach.whatsapp.read_failed", error_class=type(exc).__name__)
            return Delivery("failed", reason="read_failed")
    wa_id, is_open = reach
    if wa_id is None:
        return Delivery("skipped", reason="no_link")
    if not is_open and not template:
        return Delivery("skipped", reason="window_closed")
    if not own_act:
        try:
            yes = await consent.consented(org, member, wa_id)
        except Exception as exc:
            _log.warning("reach.whatsapp.consent_failed", error_class=type(exc).__name__)
            return Delivery("failed", reason="read_failed")
        if not yes:
            return Delivery("skipped", reason="no_consent")

    from whatsapp_ingestion.providers.factory import build_provider

    from gateway.routes.whatsapp.transport.connect import meta_error_fields

    try:
        provider = build_provider("cloud_api", creds)
        if is_open:
            regime = "free_text"
            out_id = await provider.send_text(wa_id, body)
        else:
            regime = "template"
            out_id = await provider.send_template(
                wa_id, str(template), flags.template_language(),
                components=body_components(template_params))
    except Exception as exc:
        reason = send_failure(exc)
        _log.warning("reach.whatsapp.send_failed", kind=kind, phone_hint=wa_id[-4:],
                     reason=reason, **meta_error_fields(exc))
        return Delivery("failed", reason=reason)
    out = str(out_id)[:200] if out_id else None
    # A template carries none of the body, so the thread records what the
    # member saw, not the body (review of RE-1a, P3).
    seen = (record or body) if regime == "free_text" \
        else template_marker(str(template), template_params)
    await _record(org, member, wa_id, out, seen, outbox_id)
    _log.info("reach.whatsapp.sent", kind=kind, regime=regime, phone_hint=wa_id[-4:])
    return Delivery("sent", regime=regime, provider_message_id=out)


async def _by_company(org: str, member: str, planned: str | None, **kw: Any) -> Delivery | str:
    """The delivery through the number of the company, or the phone when the link
    of the member is a link with the bot. *planned* is the phone that the loop read."""
    try:
        found = await _linked(org, member)
    except Exception as exc:
        _log.warning("reach.whatsapp.read_failed", error_class=type(exc).__name__)
        return Delivery("failed", reason="read_failed")
    if found is not None and found[1] is not None:
        return await _deliver_company(org, member, found[0], found[1], **kw)
    if found is None:
        waits = await number_waits(org, member)
        return Delivery("skipped", reason="number_not_ready" if waits else "no_link")
    if planned is not None and planned != found[0]:
        # The link changed after the loop read it. No other number takes over this
        # send, and a request stays open for the next pass.
        return Delivery("skipped", reason="link_changed")
    return found[0]


async def _deliver_company(org: str, member: str, wa_id: str, device: str, *, kind: str,
                           body: str, outbox_id: str, record: str | None,
                           own_act: bool) -> Delivery:
    """:func:`deliver` through the linked number of the company (WN-10).

    ``team_number.send`` reads the member, the link, the yes and the health of the
    number right before the send. With no healthy number the item stays in the app
    channels, and this send never goes through the bot."""
    from gateway.reach import team_number

    if not own_act:
        try:
            if not await consent.consented(org, member, wa_id):
                return Delivery("skipped", reason="no_consent")
        except Exception as exc:
            _log.warning("reach.whatsapp.consent_failed", error_class=type(exc).__name__)
            return Delivery("failed", reason="read_failed")
    out = team_number.send_id("reach", org, outbox_id)
    code = await team_number.send(org, member, wa_id, kind="nudge", message_id=out, body=body,
                                  needs_yes=not own_act)
    if code == team_number.SENT:
        await _record(org, member, wa_id, out, record or body, outbox_id, device=device)
        _log.info("reach.whatsapp.sent", kind=kind, regime="company", phone_hint=wa_id[-4:])
        return Delivery("sent", regime="free_text", provider_message_id=out)
    reason = {team_number.UNSURE: "send_unsure", "busy": "send_retry",
              "too_soon": "send_retry"}.get(code, code)
    _log.info("reach.whatsapp.not_sent", kind=kind, reason=reason)
    # An unsure send may have arrived, so a reply to it must find its row (WN-4). Its
    # regime says that the whole text may have gone, so no full brief follows (WN-10b).
    unsure = reason == "send_unsure"
    return Delivery("failed" if reason in ("send_unsure", "send_retry", "read_failed")
                    else "skipped", reason=reason,
                    regime="free_text" if unsure else None,
                    provider_message_id=out if unsure else None)


async def _record(org: str, member: str, wa_id: str, out_id: str | None, body: str,
                  outbox_id: str, device: str | None = None) -> None:
    """The ``out`` row and the assistant turn. The send already happened, so a
    failure here only logs."""
    from gateway.chat_fold import persist_channel_reply
    from gateway.routes.whatsapp_channel import bot_run

    email = member.strip().lower()
    mid = f"reach-{outbox_id}"
    token = bind_tenant(org)
    try:
        async with bot_run._thread_lock(org, email):
            found = await bot_run._find_thread(email)
            sid = found or bot_run.new_thread_id(org, email, mid)
            agent, others, has_turn = await bot_run._session_state(sid, mid)
            if not has_turn:
                await bot_run._write_session(org, email, sid, agent=agent or bot_run.AGENT,
                                             preview=bot_run._preview(body), count=others + 1,
                                             make=found is None)
                await persist_channel_reply(sid, mid, body, user_id=email,
                                            agent_name=bot_run.AGENT,
                                            timestamp_ms=bot_run._now_ms(),
                                            organization_id=org)
            if out_id:
                await bot_run._insert(org=org, email=email, wa_id=wa_id, wamid=out_id,
                                      direction="out", state="replied", session_id=sid,
                                      device_jid=device)
    except Exception as exc:
        _log.warning("reach.whatsapp.record_failed", error_class=type(exc).__name__)
    finally:
        release_tenant(token)
