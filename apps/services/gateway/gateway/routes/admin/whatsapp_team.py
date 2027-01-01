"""``/admin/whatsapp-team``: an admin invites the team to link WhatsApp.

Spec: ``project-docs/specs/proactive_reach.md`` §20.7 (WN-6, task 7157). Dark behind
``WHATSAPP_TEAM_INVITE_ORGS``: with the org off the list, each route answers 404.

**Who.** ``admin:members:invite`` on the read too. The page shows the read to an admin
only, and a manager can hold ``admin:members:read``.

**What an admin sees.** The name, the address, linked or not, and the date of the
invite. No phone, no yes or no, no setting and no message.

**What an invite is.** One bell row for the member, for 7 days. It sends nothing. The
body names addresses and no phone, and any other key is a 422. An address that is not
an active member of the org matches nobody, and the answer does not say why.

The SQL is in ``gateway.routes.whatsapp_channel.team``. Fence:
``tests/unit/test_whatsapp_team_r8.py``.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, require_permission
from fastapi import Depends, HTTPException
from gateway.routes.admin._common import (
    _iso,
    _log,
    _tenant_session,
    get_org_id,
    require_admin_user,
    router,
    write_admin_change,
)
from gateway.routes.whatsapp_channel import flags, team
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, model_validator

#: The most addresses of one invite. Everyone has no limit.
MAX_EMAILS = 200
LINK_CLOSED = (
    "Members cannot link WhatsApp in your organization yet, so nobody was invited. "
    "The page Notifications must be on, and so must the WhatsApp chat or the switch "
    "\"Send to the team\" of your company number."
)


class TeamMember(BaseModel):
    """One row of the page. ⚠️ Add no phone, no consent and no setting here."""

    email: str
    display_name: str
    linked: bool
    invited_at: str | None


class WhatsAppTeam(BaseModel):
    #: False while a member cannot link, so an invite would lead nowhere.
    open: bool
    #: One invite of a member in this many days.
    again_days: int
    members: list[TeamMember]


class Invite(BaseModel):
    """Everyone, or some members. ``extra="forbid"`` refuses a phone or an org."""

    model_config = ConfigDict(extra="forbid")

    everyone: StrictBool = False
    emails: list[StrictStr] | None = Field(default=None, min_length=1, max_length=MAX_EMAILS)

    @model_validator(mode="after")
    def _one(self) -> Invite:
        if self.everyone == (self.emails is not None):
            raise ValueError("Send everyone: true, or a list of emails.")
        return self


class Invited(BaseModel):
    #: The members who got an invite now. The others linked, or have one already.
    invited: list[str]
    team: WhatsAppTeam


async def _open_org(db: Any, admin: UserContext) -> str:
    """The org of the admin, or a 404 with the flag off."""
    org = await get_org_id(db, admin)
    if not flags.team_invite_on(org):
        raise HTTPException(status_code=404, detail="Not Found")
    return org


async def _team(db: Any, org: str) -> WhatsAppTeam:
    return WhatsAppTeam(
        open=await team.link_open(org, db), again_days=team.AGAIN_DAYS,
        members=[TeamMember(email=r["email"], display_name=r["display_name"] or "",
                            linked=bool(r["linked"]), invited_at=_iso(r["invited_at"]) or None)
                 for r in await team.roster(db, org)])


@router.get("/whatsapp-team", summary="Who in the organization linked WhatsApp",
            dependencies=[require_permission("admin:members:invite")])
async def read_whatsapp_team(admin: UserContext = Depends(require_admin_user)) -> WhatsAppTeam:
    async with _tenant_session() as db:
        return await _team(db, await _open_org(db, admin))


@router.post("/whatsapp-team/invites", summary="Invite members to link WhatsApp",
             dependencies=[require_permission("admin:members:invite")])
async def invite_whatsapp_team(
    req: Invite, admin: UserContext = Depends(require_admin_user),
) -> Invited:
    async with _tenant_session() as db:
        org = await _open_org(db, admin)
        if not await team.link_open(org, db):
            raise HTTPException(status_code=409, detail=LINK_CLOSED)
        invited = await team.invite(
            db, org, by=(admin.email or "").lower(),
            emails=None if req.everyone else [e.strip() for e in req.emails or []])
        for email in invited:
            await write_admin_change(db, admin.email, "member.whatsapp_invited", f"user:{email}")
        after = await _team(db, org)
    if invited:  # after the commit, so My Day shows the card on its next read
        from gateway.routes.shell import cache

        await cache.bump_org_safe(org)
    _log.info("whatsapp_team.invited", org=org, members=len(invited))
    return Invited(invited=invited, team=after)
