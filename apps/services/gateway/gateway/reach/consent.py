"""The yes and the no of a member to WhatsApp nudges (WN-1, task 7152).

Spec: ``project-docs/specs/proactive_reach.md`` §20.3. Migration
``whatsapp_member_links_stopped_at``. This module is the ONE reader and the
ONE writer of ``opted_in_at`` and ``stopped_at`` of ``whatsapp_member_links``.

**The rule** (:func:`yes_sql`). A link holds a yes when ``opted_in_at`` is set
and ``stopped_at`` is null or EARLIER. A tie is a no, and so is a null.

**Two times that only move forward.** A yes moves ``opted_in_at``, a no moves
``stopped_at``, and nothing clears either one. Meta can deliver a message twice
or late, so a repeat of an old START can never undo a later STOP.

**The time of a WhatsApp message is Meta's**, in whole seconds. A STOP counts
:data:`STOP_GRACE_S` later than that, and never later than now, so a STOP wins
against a yes of the same moment and against a small clock difference. A START
with no time, or older than the link, changes nothing.

**A yes belongs to one link**: one phone, one member, one organization. A new
link starts with no yes. A STOP of a phone reaches each active link of it, in
every organization. Each write runs in ``tenant_session(org)`` (R5).

**The end of a link never undoes a no** (WN-12, :func:`binding_yes_sql`). Reach can
go back to an older link of the member when the number of the company is gone. A no
that the member said on the gone link, after the yes of the older one, still holds.

Fences: ``tests/unit/test_reach_consent.py`` (database-free) and
``tests/unit/test_reach_consent_r8.py`` (R8, two orgs).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from acb_common import get_logger
from acb_common.db import tenant_session
from sqlalchemy import text

_log = get_logger("reach.consent")

#: A STOP counts this much later than Meta's whole second.
STOP_GRACE_S = 2


def yes_sql(alias: str = "") -> str:
    """The SQL test of a yes. *alias* is the table alias, a constant of the caller."""
    p = f"{alias}." if alias else ""
    return (f"({p}opted_in_at IS NOT NULL AND ({p}stopped_at IS NULL "
            f"OR {p}stopped_at < {p}opted_in_at))")


def usable_sql(alias: str) -> str:
    """The SQL test of a link whose number is still there (WN-12). *alias* is the
    table alias, a constant of the caller, and ``:team`` is the flag of the number of
    the company. A link with the bot of Metorite passes: the flags of the bot are not
    read here. A link with the number of the company passes only when the flag holds
    the org, and the company still has that device. After a ban, a logout, a Disconnect
    or a new pairing, each member links again. A short loss of the line
    (``disconnected``) ends no link.

    The ONE rule for the link that Reach picks, for the link that a yes goes to and
    for "linked" on the page of the admin."""
    return (f"({alias}.device_jid IS NULL OR (CAST(:team AS boolean) AND EXISTS ("
            "SELECT 1 FROM team_chat_wa_devices d "
            f"WHERE d.organization_id = {alias}.organization_id "
            f"AND d.device_jid = {alias}.device_jid "
            "AND d.state NOT IN ('logged_out', 'banned'))))")


def _gone_links_sql(alias: str) -> str:
    """The other links of the member of *alias* on a phone whose company number is gone.

    The no belongs to the phone. So each link of that phone counts that does not work
    now: the one with the gone number, one that the member removed or linked again, and
    the link with the bot that the company link ended. A link that still works is not
    one of them: a STOP to the bot never stops a link with the number of the company,
    and the reverse (``team_chats.md`` §7.12.8). A phone that never had a gone number
    is not read either, so a member who uses only the bot sees no change."""
    return ("FROM whatsapp_member_links gone "
            f"WHERE gone.organization_id = {alias}.organization_id "
            f"AND lower(gone.member_email) = lower({alias}.member_email) "
            f"AND gone.id <> {alias}.id "
            f"AND (gone.status = 'revoked' OR (gone.status = 'active' "
            f"AND NOT {usable_sql('gone')})) "
            "AND EXISTS (SELECT 1 FROM whatsapp_member_links ended "
            "WHERE ended.organization_id = gone.organization_id "
            "AND lower(ended.member_email) = lower(gone.member_email) "
            "AND ended.wa_id = gone.wa_id AND ended.device_jid IS NOT NULL "
            f"AND NOT {usable_sql('ended')})")


def binding_yes_sql(alias: str) -> str:
    """The SQL test of a yes that Reach may act on: :func:`yes_sql`, and no later no
    on another phone whose company number is gone. It needs ``:team``, as :func:`usable_sql` does."""
    return (f"({yes_sql(alias)} AND NOT EXISTS (SELECT 1 {_gone_links_sql(alias)} "
            f"AND gone.stopped_at >= {alias}.opted_in_at))")


#: The link that Reach sends to. ``reach/whatsapp.py`` ``_LINK_SQL`` picks it the
#: same way, and here the phone is given.
_CONSENTED_SQL = (
    f"SELECT {binding_yes_sql('l')} FROM whatsapp_member_links l "
    "WHERE l.organization_id = CAST(:org AS uuid) "
    "AND lower(l.member_email) = lower(:m) AND l.wa_id = :wa "
    "AND l.status = 'active' AND l.is_current"
)

_STOPPED_SQL = (
    f"SELECT GREATEST(l.stopped_at, (SELECT max(gone.stopped_at) {_gone_links_sql('l')})) "
    "FROM whatsapp_member_links l "
    "WHERE l.organization_id = CAST(:org AS uuid) "
    "AND lower(l.member_email) = lower(:m) AND l.wa_id = :wa "
    "AND l.status = 'active' AND l.is_current"
)

#: The members whose LAST no falls on a day. A link in any state counts, because
#: the no was said. A person with two links is one member on one day, so the
#: inner query takes the last no of the person before the days are cut.
_NO_DAYS_SQL = (
    "SELECT CAST(last_no AT TIME ZONE :tz AS date) AS day, count(*) AS members FROM ("
    "SELECT max(stopped_at) AS last_no FROM whatsapp_member_links "
    "WHERE organization_id = CAST(:org AS uuid) AND stopped_at IS NOT NULL "
    "GROUP BY lower(member_email)) AS said "
    "WHERE last_no >= CAST(:lo AS timestamptz) AND last_no < CAST(:hi AS timestamptz) "
    "GROUP BY 1"
)

_STOP_PHONE_SQL = (
    "UPDATE whatsapp_member_links SET stopped_at = GREATEST(stopped_at, "
    f"LEAST(CAST(:at AS timestamptz) + interval '{STOP_GRACE_S} seconds', now())) "
    "WHERE organization_id = CAST(:org AS uuid) AND wa_id = :wa "
    "AND status = 'active' "
    f"RETURNING id::text AS id, member_email, {yes_sql()} AS yes"
)

_START_PHONE_SQL = (
    "UPDATE whatsapp_member_links SET opted_in_at = GREATEST(opted_in_at, "
    "LEAST(CAST(:at AS timestamptz), now())) "
    "WHERE organization_id = CAST(:org AS uuid) AND wa_id = :wa "
    "AND status = 'active' AND is_current "
    "AND date_trunc('second', COALESCE(linked_at, created_at)) "
    "<= CAST(:at AS timestamptz) "
    f"RETURNING id::text AS id, member_email, {yes_sql()} AS yes"
)

#: The app route. The clock is the database's on both sides. The link is the one that
#: Reach sends to (``whatsapp._LINK_SQL``), by the same :func:`usable_sql`. So a yes
#: never goes to the phone of a link that ended.
_MEMBER_YES_SQL = (
    "UPDATE whatsapp_member_links SET opted_in_at = GREATEST(opted_in_at, now()) "
    "WHERE id = (SELECT l.id FROM whatsapp_member_links l "
    "WHERE l.organization_id = CAST(:org AS uuid) "
    "AND lower(l.member_email) = lower(:m) AND l.status = 'active' AND l.is_current "
    f"AND l.wa_id IS NOT NULL AND {usable_sql('l')} "
    "ORDER BY l.linked_at DESC NULLS LAST LIMIT 1) "
    f"RETURNING id::text AS id, member_email, {yes_sql()} AS yes"
)

_MEMBER_NO_SQL = (
    "UPDATE whatsapp_member_links SET stopped_at = GREATEST(stopped_at, now()) "
    "WHERE organization_id = CAST(:org AS uuid) "
    "AND lower(member_email) = lower(:m) AND status = 'active' "
    f"RETURNING id::text AS id, member_email, {yes_sql()} AS yes"
)


@dataclass(frozen=True)
class Changed:
    """What one act did in one organization. ``links`` is how many links it
    touched, and ``yes`` is True when one of them holds a yes now."""

    links: int
    yes: bool


def _team(org: str) -> bool:
    """The flag of the number of the company, for ``:team``."""
    from gateway.team_channels.flags import team_number_allowed

    return team_number_allowed(org)


async def consented(org: str, member: str, wa_id: str) -> bool:
    """True when *member* said yes to nudges on this linked phone. Raises when
    the read fails, so a caller never reads a fault as a yes."""
    async with tenant_session(org) as db:
        row = (await db.execute(text(_CONSENTED_SQL), {
            "org": org, "m": member, "wa": wa_id, "team": _team(org)})).first()
    return row is not None and row[0] is True


async def stopped_at(org: str, member: str, wa_id: str) -> datetime | None:
    """When *member* last said no on this linked phone, or on a link whose number is
    gone. None when there is no such no. The loop closes
    each request from before that time. Raises when the read fails."""
    async with tenant_session(org) as db:
        row = (await db.execute(text(_STOPPED_SQL), {
            "org": org, "m": member, "wa": wa_id, "team": _team(org)})).first()
    return row[0] if row is not None else None


async def no_days(org: str, lo: datetime, hi: datetime, tz: str) -> dict[date, int]:
    """How many members of *org* said no on each day of *tz*, from *lo* to before
    *hi*. Counts only (D273). Only the last no of a member counts, so a member
    who says no again moves to the later day. No yes is needed before it."""
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_NO_DAYS_SQL),
                                 {"org": org, "lo": lo, "hi": hi, "tz": tz})).all()
    return {row[0]: int(row[1]) for row in rows}


async def _change(sql: str, org: str, params: dict[str, object], *, said: str,
                  via: str) -> Changed:
    async with tenant_session(org) as db:
        rows = (await db.execute(text(sql), {"org": org, **params})).mappings().all()
    for row in rows:
        _audit(org=org, email=str(row["member_email"]), link_id=row["id"], said=said,
               via=via)
    yes = any(row["yes"] is True for row in rows)
    _log.info("reach.consent.changed", said=said, via=via, links=len(rows), yes=yes,
              organization_id=org)
    return Changed(len(rows), yes)


async def stop_phone(org: str, wa_id: str, at: datetime | None) -> Changed:
    """A STOP from *wa_id*: a no for its active links in *org*. *at* is Meta's
    time, and None reads as now."""
    return await _change(_STOP_PHONE_SQL, org, {"wa": wa_id, "at": at}, said="no",
                         via="whatsapp")


async def start_phone(org: str, wa_id: str, at: datetime | None) -> Changed:
    """A START from *wa_id*: a yes for its CURRENT link, which is in *org*. With
    no time, or with a time before the link, it changes nothing."""
    if at is None:
        return Changed(0, False)
    return await _change(_START_PHONE_SQL, org, {"wa": wa_id, "at": at}, said="yes",
                         via="whatsapp")


async def member_says(org: str, member: str, yes: bool) -> Changed:
    """The app route: the yes or the no of the signed-in member, for their own
    links in *org*. A yes goes to the link that Reach sends to. A no goes to
    each active link."""
    from gateway.team_channels.flags import team_number_allowed

    if yes:
        return await _change(_MEMBER_YES_SQL, org, {
            "m": member, "team": team_number_allowed(org)}, said="yes", via="app")
    return await _change(_MEMBER_NO_SQL, org, {"m": member}, said="no", via="app")


def _audit(*, org: str, email: str, link_id: str, said: str, via: str) -> None:
    """Append the act to the audit log, best-effort. Ids only, never the phone."""
    try:
        from acb_audit import AuditEvent, record

        record(AuditEvent(
            actor=f"user:{email}",
            action=f"whatsapp_link.nudges_{said}",
            target=f"whatsapp_member_link:{link_id}",
            payload={"via": via},
            organization_id=org,
        ))
    except Exception as exc:
        _log.warning("reach.consent.audit_failed", error_class=type(exc).__name__)
