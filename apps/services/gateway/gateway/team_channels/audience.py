"""The audience of a team channel (CH-TEAM-1a, task 2442).

``channel_audience`` maps each live participant of one channel to a member of
the channel's org, at read time. It copies no link and writes nothing.

The mapping (``whatsapp_assistant_channel.md`` §19.3 CH-TEAM-1):

* ``wa_id``: an ``active`` row of ``whatsapp_member_links`` in the channel's
  org names the member. A revoked or pending link maps to no one. A link that
  is active only in another org maps to no one.
* ``email``: the address of a member of the channel's org.
* ``wa_id`` with no such link, and ``wa_user_id``: the member that an admin
  matched to that person (``team_chat_member_matches``, FO-77). A link that the
  member verified always wins, because a tag run acts as the mapped member. That
  holds also in a group where WhatsApp hides the phone (``VERIFIED_SQL``).
* ``slack_user`` and ``teams_user``: no one, for now.
* The member must be ``active`` in ``app_user`` of the channel's org, as the
  WhatsApp bot checks (``routes/whatsapp_channel/bot_run.py``). A suspended,
  invited or removed member is an outsider.

A participant who maps to no member is an OUTSIDER. One outsider pauses the
channel, and then the allowed set is empty (``front_office_apps.md`` §2.7
rule 7). An archived channel is paused too. The pause is computed here and
never stored.

A GUEST is a participant with no member whom an admin approved for this one
channel (D241.13). A guest does not pause the channel, and opens no run. While
a guest is there, the read of a run holds no record (``read_scope``).

The people of a WhatsApp group from Team chats are known only while its open
link holds a whole list (``people.refresh``). Else the channel is paused.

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
#: The gateway holds no whole list of the people of a linked group.
PAUSE_PEOPLE_UNKNOWN = "people_unknown"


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
    #: Each live participant who maps to no member and whom an admin approved.
    guests: tuple[Outsider, ...] = ()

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


#: The member who verified the phone of the participant ``p`` of the channel
#: ``c``, as an email. NULL when nobody did.
#:
#: WhatsApp can hide the phone in one group and show it in another. So a person
#: with no phone here takes the phone of a live row with the same LID in another
#: group of the org that has an open link. That row counts only when WhatsApp gave
#: it AFTER the member verified, because a number can move to another person. An empty text means
#: "verified, and not clear by whom". It maps to no one, and no match replaces it.
VERIFIED_SQL = """(SELECT CASE
                 WHEN count(DISTINCT lower(l.member_email)) = 0 THEN NULL
                 WHEN count(DISTINCT lower(l.member_email)) = 1
                      AND bool_or(p.address_kind = 'wa_id' OR (sw.people_whole
                          AND sw.people_asked_at >= COALESCE(l.linked_at, l.created_at)))
                 THEN min(lower(l.member_email))
                 ELSE '' END
          FROM whatsapp_member_links l
          LEFT JOIN team_channel_participants s
                 ON p.address_kind = 'wa_user_id'
                AND s.organization_id = l.organization_id
                AND s.address_kind = 'wa_id'
                AND s.address = l.wa_id
                AND s.wa_lid = p.address
                AND s.left_at IS NULL
          LEFT JOIN team_chat_wa_links sw
                 ON sw.organization_id = s.organization_id
                AND sw.channel_id = s.channel_id
                AND sw.unlinked_at IS NULL
         WHERE l.organization_id = c.organization_id
           AND l.status = 'active'
           AND ((p.address_kind = 'wa_id' AND l.wa_id = p.address)
                OR sw.id IS NOT NULL))"""

#: The match of an admin for ``p``. A match holds the phone and the LID of one
#: person. The LID is of one account, so a LID that fits is enough. A phone that
#: fits counts only while no linked group shows another LID beside it: a number
#: that moved to another person does that. Two matches that
#: name two members give an empty text, which maps to no one.
MATCHED_SQL = """(SELECT CASE
                 WHEN count(DISTINCT m.user_id) = 0 THEN NULL
                 WHEN count(DISTINCT m.user_id) = 1 THEN min(lower(mu.email))
                 ELSE '' END
          FROM team_chat_member_matches m
          JOIN app_user mu
            ON mu.id = m.user_id
           AND mu.organization_id = m.organization_id
         WHERE m.organization_id = c.organization_id
           AND CASE p.address_kind
                 WHEN 'wa_id' THEN
                      (m.phone = p.address
                       AND (m.lid IS NULL OR m.lid = p.wa_lid
                            OR (p.wa_lid IS NULL AND NOT EXISTS (
                                SELECT 1 FROM team_channel_participants o
                                  JOIN team_chat_wa_links ow
                                    ON ow.organization_id = o.organization_id
                                   AND ow.channel_id = o.channel_id
                                   AND ow.unlinked_at IS NULL
                                 WHERE o.organization_id = m.organization_id
                                   AND o.address_kind = 'wa_id'
                                   AND o.address = m.phone
                                   AND o.left_at IS NULL
                                   AND o.wa_lid <> m.lid))))
                      OR m.lid = p.wa_lid
                 WHEN 'wa_user_id' THEN m.lid = p.address
                 ELSE FALSE
               END)"""

#: True for a guest of this group. A mark that is older than a verified link of
#: the person says nothing: the admin did not know then who it was. A revoked
#: link counts here too, and so does a row that left. So no old mark comes back
#: when the member goes, and the group pauses until an admin looks again.
GUEST_SQL = """(p.guest_at IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM whatsapp_member_links l
         WHERE l.organization_id = c.organization_id
           AND l.wa_id IS NOT NULL
           AND COALESCE(l.linked_at, l.created_at) >= p.guest_at
           AND ((p.address_kind = 'wa_id' AND l.wa_id = p.address)
                OR EXISTS (SELECT 1 FROM team_channel_participants s
                            WHERE s.organization_id = l.organization_id
                              AND s.address_kind = 'wa_id'
                              AND s.address = l.wa_id
                              AND s.wa_lid IN (p.address, p.wa_lid)))))"""

#: The active member that ``p`` maps to. A verified link of a member who is not
#: active maps to no one, and no match replaces it.
MEMBER_SQL = f"""(SELECT lower(u.email)
          FROM app_user u
         WHERE u.organization_id = c.organization_id
           AND u.status = 'active'
           AND lower(u.email) = CASE
                 WHEN p.address_kind = 'email' THEN p.address
                 WHEN p.address_kind IN ('wa_id', 'wa_user_id')
                 THEN COALESCE({VERIFIED_SQL}, {MATCHED_SQL})
               END
         LIMIT 1)"""

#: True for a channel whose people nobody has to ask for, and for a group of
#: Team chats whose open link holds a whole list.
_PEOPLE_KNOWN_SQL = """(c.kind <> 'whatsapp_group'
        OR c.provider_id IS NULL
        OR NOT (starts_with(c.provider_id, 'wal:') OR starts_with(c.provider_id, 'import:'))
        OR EXISTS (SELECT 1 FROM team_chat_wa_links w
                    WHERE w.organization_id = c.organization_id
                      AND w.channel_id = c.id
                      AND w.unlinked_at IS NULL
                      AND w.people_whole))"""

_AUDIENCE_SQL = f"""
SELECT c.id::text AS id,
       c.organization_id::text AS organization_id,
       c.kind,
       c.state,
       c.participants_version,
       p.address_kind,
       p.address,
       p.wa_lid,
       {GUEST_SQL} AS guest,
       {_PEOPLE_KNOWN_SQL} AS people_known,
       {MEMBER_SQL} AS member_email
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
    guests: list[Outsider] = []
    for row in rows:
        m = row._mapping
        if m["address_kind"] is None:
            continue  # the channel has no live participant
        if m["member_email"]:
            members.add(m["member_email"])
            mapped.append((m["address_kind"], m["address"], m["member_email"]))
            if m["wa_lid"] and m["address_kind"] == "wa_id":
                # A tag can name the person by the LID alone.
                mapped.append(("wa_user_id", m["wa_lid"], m["member_email"]))
        elif m["guest"]:
            guests.append(Outsider(m["address_kind"], m["address"]))
        else:
            outsiders.append(Outsider(m["address_kind"], m["address"]))
    if head["state"] != "active":
        reason: str | None = PAUSE_ARCHIVED
    elif not head["people_known"]:
        reason = PAUSE_PEOPLE_UNKNOWN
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
        guests=tuple(guests),
    )
