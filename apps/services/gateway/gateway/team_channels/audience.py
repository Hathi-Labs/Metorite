"""The audience of a team channel (CH-TEAM-1a, task 2442).

``channel_audience`` maps each live participant of one channel to a member of
the channel's org, at read time. It copies no link and stores nothing.

The mapping (``whatsapp_assistant_channel.md`` §19.3 CH-TEAM-1):

* ``wa_id``: an ``active`` row of ``whatsapp_member_links`` in the channel's
  org names the member. A revoked or pending link maps to no one. A link that
  is active only in another org maps to no one.
* ``email``: the address of a member of the channel's org.
* ``wa_user_id``, ``slack_user`` and ``teams_user``: no one, for now.
* The member must be ``active`` in ``app_user`` of the channel's org, as the
  WhatsApp bot checks (``routes/whatsapp_channel/bot_run.py``). A suspended,
  invited or removed member is an outsider.

A participant who maps to no member is an OUTSIDER. One outsider pauses the
channel, and then the allowed set is empty (``front_office_apps.md`` §2.7
rule 7). An archived channel is paused too. The pause is computed here and
never stored.

The channel row and its participants come from ONE statement, so the
``participants_version`` that the result carries matches the list it holds.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

from gateway.team_channels.store import _BOUND_ORG, _channel_uuid

#: Why a channel is paused.
PAUSE_ARCHIVED = "archived"
PAUSE_OUTSIDER = "outsider"


@dataclass(frozen=True)
class Outsider:
    """A live participant who maps to no active member of the channel's org."""

    address_kind: str
    address: str


@dataclass(frozen=True)
class ChannelAudience:
    """Who is in one channel, as members and outsiders.

    ``members`` holds the mapped member emails, sorted and unique. ``allowed``
    is the set that a post may serve: empty while the channel is paused.
    """

    channel_id: str
    organization_id: str
    kind: str
    state: str
    members: tuple[str, ...]
    outsiders: tuple[Outsider, ...]
    paused: bool
    reason: str | None
    participants_version: int
    #: Each live participant that maps to a member, as
    #: ``(address_kind, address, member_email)``. The tag rule reads it
    #: (FO-43c, ``run_tools.open_tag_run``), so the package keeps ONE map.
    mapped: tuple[tuple[str, str, str], ...] = ()

    @property
    def allowed(self) -> tuple[str, ...]:
        return () if self.paused else self.members

    def member_of(self, address_kind: str, address: str) -> str | None:
        """The member that the live participant *address* maps to, or None.

        *address* is in its stored form (``store.normalise_address``). An
        address that is not a live participant of the channel maps to no one.
        """
        for kind, stored, member in self.mapped:
            if kind == address_kind and stored == address:
                return member
        return None


_AUDIENCE_SQL = f"""
SELECT c.id::text AS id,
       c.organization_id::text AS organization_id,
       c.kind,
       c.state,
       c.participants_version,
       p.address_kind,
       p.address,
       (SELECT lower(u.email)
          FROM app_user u
         WHERE u.organization_id = c.organization_id
           AND u.status = 'active'
           AND lower(u.email) = CASE p.address_kind
                 WHEN 'email' THEN p.address
                 WHEN 'wa_id' THEN (
                     SELECT lower(l.member_email)
                       FROM whatsapp_member_links l
                      WHERE l.organization_id = c.organization_id
                        AND l.status = 'active'
                        AND l.wa_id = p.address
                      LIMIT 1)
               END
         LIMIT 1) AS member_email
  FROM team_channels c
  LEFT JOIN team_channel_participants p
         ON p.organization_id = c.organization_id
        AND p.channel_id = c.id
        AND p.left_at IS NULL
 WHERE c.id = CAST(:cid AS uuid)
   AND c.organization_id = {_BOUND_ORG}
 ORDER BY p.address_kind, p.address
"""


async def channel_audience(db: Any, channel_id: Any) -> ChannelAudience | None:
    """The audience of *channel_id* in the bound org, or None.

    A channel of another org, an unknown id and a bad id all give None.
    """
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    rows = (await db.execute(text(_AUDIENCE_SQL), {"cid": cid})).all()
    if not rows:
        return None
    head = rows[0]._mapping
    members: set[str] = set()
    mapped: list[tuple[str, str, str]] = []
    outsiders: list[Outsider] = []
    for row in rows:
        m = row._mapping
        if m["address_kind"] is None:
            continue  # the channel has no live participant
        if m["member_email"]:
            members.add(m["member_email"])
            mapped.append((m["address_kind"], m["address"], m["member_email"]))
        else:
            outsiders.append(Outsider(m["address_kind"], m["address"]))
    if head["state"] != "active":
        reason: str | None = PAUSE_ARCHIVED
    elif outsiders:
        reason = PAUSE_OUTSIDER
    else:
        reason = None
    return ChannelAudience(
        channel_id=head["id"],
        organization_id=head["organization_id"],
        kind=head["kind"],
        state=head["state"],
        members=tuple(sorted(members)),
        outsiders=tuple(outsiders),
        paused=reason is not None,
        reason=reason,
        participants_version=int(head["participants_version"]),
        mapped=tuple(mapped),
    )
