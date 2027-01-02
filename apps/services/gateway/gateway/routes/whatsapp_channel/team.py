"""The invite of a team to WhatsApp: who linked a phone, and who got an invite.

Spec: ``project-docs/specs/proactive_reach.md`` §20.7 (WN-6, task 7157). Dark behind
``WHATSAPP_TEAM_INVITE_ORGS`` (``flags.team_invite_on``).

An admin invites. The member links their own phone, and says yes or no to the
messages (``link.py`` and ``gateway.reach.consent``). So an invite holds no phone
number and no code, it gives no access, and it is never a yes.

* :func:`roster` answers with "linked" or "not linked" and the date of the invite. It
  reads no phone, no consent and no setting, so an admin can never see one.
* :func:`invite` marks the members in ONE statement, so two admins at once invite a
  member one time in :data:`AGAIN_DAYS` days.
* :func:`open_invite` is the bell row of ONE member (``routes/shell/needs.py``). It
  sends nothing: no mail, no push and no WhatsApp message.

"Linked" is any active link of the member in the org that can still work. A link with
the number of the company (WN-10) ends with its device, so after a new pairing each
member links again, and an admin can invite them again. Each read and write names the
org beside RLS (R5), and the org is the one of the session.

Fence: ``tests/unit/test_whatsapp_team_r8.py`` (R8).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from gateway.db import tenant_session
from gateway.reach import consent
from gateway.reach import flags as reach_flags
from gateway.routes.whatsapp_channel import link
from gateway.team_channels.flags import team_number_allowed
from sqlalchemy import text

#: One invite of a member in this many days, and the row shows for as long.
AGAIN_DAYS = 7

_LINKED = f"""EXISTS (
    SELECT 1 FROM whatsapp_member_links l
     WHERE l.organization_id = u.organization_id
       AND lower(l.member_email) = lower(u.email)
       AND l.status = 'active'
       AND {consent.usable_sql("l")})"""

_ROSTER_SQL = f"""
SELECT u.email, u.display_name, u.whatsapp_invited_at AS invited_at,
       {_LINKED} AS linked
  FROM app_user u
 WHERE u.organization_id = CAST(:org AS uuid)
   AND u.status = 'active'
 ORDER BY lower(u.email)
"""

#: The target of an invite: active, in the org, not linked, and not invited in the
#: last days. An address with no such member matches no row, and nobody learns why.
_INVITE_SQL = f"""
UPDATE app_user u
   SET whatsapp_invited_at = now(), whatsapp_invited_by = :by
 WHERE u.organization_id = CAST(:org AS uuid)
   AND u.status = 'active'
   AND (:everyone OR lower(u.email) = ANY(:emails))
   AND NOT {_LINKED}
   AND (u.whatsapp_invited_at IS NULL
        OR u.whatsapp_invited_at < now() - interval '{AGAIN_DAYS} days')
RETURNING u.email
"""

#: A purge of the admin takes the address off each invite that they sent. The time of
#: the invite stays, because the limit of days reads it.
_FORGET_INVITER_SQL = """
UPDATE app_user SET whatsapp_invited_by = NULL
 WHERE organization_id = CAST(:org AS uuid) AND lower(whatsapp_invited_by) = :email
"""

#: The invite that still waits on a member. A phone linked after the invite answers it,
#: also when the member removed that phone since: a removal is no new question.
_OPEN_SQL = f"""
SELECT u.whatsapp_invited_at
  FROM app_user u
 WHERE u.organization_id = CAST(:org AS uuid)
   AND lower(u.email) = :email
   AND u.status = 'active'
   AND u.whatsapp_invited_at >= now() - interval '{AGAIN_DAYS} days'
   AND NOT {_LINKED}
   AND NOT EXISTS (
    SELECT 1 FROM whatsapp_member_links l
     WHERE l.organization_id = u.organization_id
       AND lower(l.member_email) = lower(u.email)
       AND l.linked_at >= u.whatsapp_invited_at)
"""


async def forget_inviter(db: Any, org: Any, email: str) -> int:
    """Take *email* off each invite of *org*, for the purge of a member
    (``routes/admin/members.purge_member_rows``). Returns the count."""
    who = (email or "").strip().lower()
    if not who:
        return 0
    result: Any = await db.execute(text(_FORGET_INVITER_SQL), {"org": str(org), "email": who})
    return int(result.rowcount or 0)


async def link_open(org: str | None, db: Any = None) -> bool:
    """True when a member of *org* can link a phone and choose the messages now: a
    number to write to (the one of the company, or the bot) and the page Notifications
    are on. Else an invite would lead to a page that does not work. The ONE test of it,
    and the page of the member reads its number from the same place. A caller that
    holds a session gives it as *db* (``team_number.read``)."""
    return bool(org and reach_flags.settings_allowed(org)
                and await link.number_of(org, db))


async def roster(db: Any, org: str) -> list[dict[str, Any]]:
    """The active members of *org*, in the tenant session *db*."""
    rows = await db.execute(text(_ROSTER_SQL), {"org": org, "team": team_number_allowed(org)})
    return [dict(r) for r in rows.mappings().all()]


async def invite(db: Any, org: str, *, by: str, emails: list[str] | None) -> list[str]:
    """Invite *emails*, or everyone with None. The addresses that got an invite now."""
    rows = await db.execute(text(_INVITE_SQL), {
        "org": org, "team": team_number_allowed(org), "by": by, "everyone": emails is None,
        "emails": [e.lower() for e in emails or []]})
    return sorted(str(r[0]) for r in rows.all())


async def open_invite(org: str, email: str) -> datetime | None:
    """The time of the invite that waits on this member, or None."""
    async with tenant_session(org) as db:
        return (await db.execute(
            text(_OPEN_SQL), {"org": org, "team": team_number_allowed(org),
                              "email": email.strip().lower()})).scalar()
