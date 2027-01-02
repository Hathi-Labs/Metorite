"""The people of a linked WhatsApp group (FO-77, task 5110, FO-71b part 2).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b.

Three steps ask the link service who is in one group, and keep the list in
``team_channel_participants``: :func:`ask`, :func:`heard` and :func:`keep`.
``routes/team_chats/people_refresh.py`` runs them in order, because this package
opens no session (R5). An admin then matches a person to a member
(:func:`match`), or approves a guest of that one group (:func:`set_guest`).

Rules that must stay true:

* **Dark.** While ``TEAM_CHATS_REPLY_ORGS`` leaves the org out, the gateway
  asks for no list and stores no person.
* **Unknown means silence.** A list that did not come, or that is not whole,
  marks the people as unknown. The channel is then paused (``audience``).
* **The verified link wins.** An admin cannot match a phone that a member
  verified, because a tag run acts as the mapped member.
* **A name is never a match.** The name here is a label for the admin only.
* **A match is of the WhatsApp id (the LID), and never of the phone.** The LID is
  of one account for ever, and a number can move to another person. So a person
  whose LID WhatsApp hides gets no match. They can verify the phone, or an admin
  approves them as a guest.
* **A match holds for each group of the org. A guest holds for one group.** A
  match ends the guest mark of that person.
* No log line and no audit row holds a phone, a name or an id of WhatsApp.

This module is the one writer of ``team_chat_member_matches``. ``store.py``
writes the participants, and ``wa_link.py`` writes the link.

Fence: ``tests/unit/test_team_channel_unmatched_r8.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from acb_common import get_logger
from acb_common.db import current_tenant
from sqlalchemy import text

from gateway.team_channels import store, wa_control, wa_link
from gateway.team_channels.audience import GUEST_SQL, MATCHED_SQL, MEMBER_SQL, VERIFIED_SQL
from gateway.team_channels.flags import team_chats_reply_allowed
from gateway.team_channels.store import _BOUND_ORG, TeamChannelError, _channel_uuid

_log = get_logger("gateway.team_channels.people")


class PeopleError(TeamChannelError):
    """A write that this module refuses. ``code`` is ``no_person``,
    ``verified``, ``no_id``, ``is_member``, ``not_active`` or ``not_member``."""


@dataclass(frozen=True)
class Person:
    """One person of one linked group, as an admin sees them. ``how`` is
    ``verified``, ``matched`` or None. ``label`` is the last name that WhatsApp
    gave with a message in this group. It is untrusted text."""

    id: str
    phone: str | None
    label: str | None
    member: str | None
    how: str | None
    guest: bool


@dataclass(frozen=True)
class GroupPeople:
    chat_id: str
    title: str
    known: bool
    asked_at: datetime | None
    people: tuple[Person, ...]


#: ``named`` is the last name of each sender of the linked groups, one row for
#: each pair of addresses. It reads the messages once, and not once per person.
_LIST_SQL = f"""
WITH linked AS (
    SELECT c.id, c.organization_id, c.title, w.people_whole, w.people_asked_at
      FROM team_chat_wa_links w
      JOIN team_channels c
        ON c.organization_id = w.organization_id
       AND c.id = w.channel_id
       AND c.state = 'active'
     WHERE w.organization_id = {_BOUND_ORG}
       AND w.unlinked_at IS NULL
), named AS (
    SELECT msg.channel_id, msg.sender_address, msg.sender_id, max(msg.sent_at) AS at,
           (array_agg(msg.sender_label ORDER BY msg.sent_at DESC NULLS LAST))[1] AS label
      FROM team_channel_messages msg
      JOIN linked ON linked.id = msg.channel_id
     WHERE msg.organization_id = {_BOUND_ORG}
       AND msg.sender_label IS NOT NULL
     GROUP BY msg.channel_id, msg.sender_address, msg.sender_id
)
SELECT c.id::text AS chat_id, c.title, c.people_whole, c.people_asked_at,
       p.id::text AS id, p.address_kind, p.address,
       {GUEST_SQL} AS guest,
       {MEMBER_SQL} AS member,
       {VERIFIED_SQL} IS NOT NULL AS verified,
       {MATCHED_SQL} IS NOT NULL AS matched,
       (SELECT n.label
          FROM named n
         WHERE n.channel_id = c.id
           AND ((p.address_kind = 'wa_id' AND n.sender_address = p.address)
                OR n.sender_id IN (p.address, p.wa_lid))
         ORDER BY n.at DESC
         LIMIT 1) AS label
  FROM linked c
  LEFT JOIN team_channel_participants p
         ON p.organization_id = c.organization_id
        AND p.channel_id = c.id
        AND p.left_at IS NULL
 ORDER BY lower(c.title), c.id, label NULLS LAST, p.address
"""

#: One live person of a group with an open link, in the bound org.
_PERSON_SQL = f"""
SELECT p.channel_id::text AS channel_id,
       CASE p.address_kind WHEN 'wa_id' THEN p.wa_lid ELSE p.address END AS lid,
       {VERIFIED_SQL} IS NOT NULL AS verified,
       {MEMBER_SQL} AS member,
       {GUEST_SQL} AS guest
  FROM team_channel_participants p
  JOIN team_channels c
    ON c.organization_id = p.organization_id
   AND c.id = p.channel_id
   AND c.state = 'active'
  JOIN team_chat_wa_links w
    ON w.organization_id = c.organization_id
   AND w.channel_id = c.id
   AND w.unlinked_at IS NULL
 WHERE p.id = CAST(:pid AS uuid)
   AND p.organization_id = {_BOUND_ORG}
   AND p.left_at IS NULL
   AND p.address_kind IN ('wa_id', 'wa_user_id')
"""

#: FOR SHARE: a match and a change of the member's status take turns.
_ACTIVE_SQL = f"""
SELECT id::text FROM app_user
 WHERE organization_id = {_BOUND_ORG}
   AND lower(email) = :email
   AND status = 'active'
   FOR SHARE
"""

_MATCH_SQL = f"""
INSERT INTO team_chat_member_matches (organization_id, lid, user_id, set_by)
VALUES ({_BOUND_ORG}, :lid, CAST(:uid AS uuid), CAST(:by AS uuid))
"""

_UNMATCH_SQL = f"""
DELETE FROM team_chat_member_matches
 WHERE organization_id = {_BOUND_ORG}
   AND lid = :lid
RETURNING id
"""

#: One change of who a person is at a time in one org: a match, a guest or a new
#: list. Each of them can touch more than one group, so the turn comes before
#: the lock of a channel. Then no two of them wait for each other.
_TURN_SQL = f"SELECT pg_advisory_xact_lock(hashtextextended('fo77:' || {_BOUND_ORG}::text, 0))"

#: A guest mark that says nothing now, in each group. The proof can be the row of a
#: person in the group that goes. No version rises, because nobody read the mark.
_END_OLD_MARKS_SQL = f"""
UPDATE team_channel_participants g
   SET guest_at = NULL, guest_by = NULL
  FROM team_channel_participants p
  JOIN team_channels c
    ON c.organization_id = p.organization_id
   AND c.id = p.channel_id
 WHERE g.organization_id = {_BOUND_ORG}
   AND p.organization_id = {_BOUND_ORG}
   AND g.id = p.id
   AND p.guest_at IS NOT NULL
   AND NOT {GUEST_SQL}
"""

#: The guests who are members now, in each group of the org. A list can show
#: who a person is after an admin approved them.
_KNOWN_GUESTS_SQL = f"""
SELECT p.id::text
  FROM team_channel_participants p
  JOIN team_channels c
    ON c.organization_id = p.organization_id
   AND c.id = p.channel_id
   AND c.state = 'active'
 WHERE p.organization_id = {_BOUND_ORG}
   AND p.guest_at IS NOT NULL
   AND p.left_at IS NULL
   AND {MEMBER_SQL} IS NOT NULL
"""

#: The WhatsApp ids that a verified link of one member proves, and that an admin
#: matched to ANOTHER member. The link won so far. A link with its own id proves
#: that id only, because the number can have moved to another person.
_OUTVOTED_SQL = f"""
SELECT DISTINCT m.lid
  FROM team_chat_member_matches m
  JOIN app_user u
    ON u.id = m.user_id
   AND u.organization_id = m.organization_id
  JOIN whatsapp_member_links l
    ON l.organization_id = m.organization_id
   AND l.status = 'active'
   AND lower(l.member_email) = :email
 WHERE m.organization_id = {_BOUND_ORG}
   AND lower(u.email) <> :email
   AND (l.wa_lid = m.lid OR (l.wa_lid IS NULL AND EXISTS (
        SELECT 1 FROM team_channel_participants s
         WHERE s.organization_id = l.organization_id
           AND s.address_kind = 'wa_id'
           AND s.address = l.wa_id
           AND s.left_at IS NULL
           AND s.wa_lid = m.lid)))
 ORDER BY m.lid
"""

#: The same for the phones that ONE group shows, because that group can be the only
#: proof of who a person is where WhatsApp hides the phone. With a new list in
#: ``:phones`` and ``:lids`` it gives the persons whom the list no longer shows with
#: the same phone. Such a person can also be an earlier owner of the number, and then
#: the match was right. Nobody can tell, so the match ends and an admin looks again.
_GROUP_OUTVOTED_SQL = f"""
SELECT DISTINCT m.lid
  FROM team_channel_participants s
  JOIN whatsapp_member_links l
    ON l.organization_id = s.organization_id
   AND l.status = 'active'
   AND l.wa_id = s.address
   AND (l.wa_lid IS NULL OR l.wa_lid = s.wa_lid)
  JOIN team_chat_member_matches m
    ON m.organization_id = s.organization_id
   AND m.lid = s.wa_lid
  JOIN app_user u
    ON u.id = m.user_id
   AND u.organization_id = m.organization_id
 WHERE s.organization_id = {_BOUND_ORG}
   AND s.channel_id = CAST(:cid AS uuid)
   AND s.address_kind = 'wa_id'
   AND s.left_at IS NULL
   AND lower(u.email) <> lower(l.member_email)
   AND (CAST(:phones AS text[]) IS NULL
        OR NOT EXISTS (
            SELECT 1 FROM unnest(CAST(:phones AS text[]), CAST(:lids AS text[])) n(phone, lid)
             WHERE n.phone = s.address AND n.lid = s.wa_lid))
 ORDER BY m.lid
"""

_FORGET_SQL: tuple[str, ...] = (
    f"UPDATE team_chat_member_matches SET set_by = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND set_by = CAST(:uid AS uuid)",
    f"UPDATE team_channel_participants SET guest_by = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND guest_by = CAST(:uid AS uuid)",
)


People = list[tuple[str | None, str | None]]


#: The first WhatsApp id of a phone after a member verified it. It never changes in
#: that row: a phone that shows another id later moved to another person. An ask with
#: a time ahead of the clock can be from before the code, so it proves nothing.
_KEEP_ACCOUNT_SQL = f"""
UPDATE whatsapp_member_links l
   SET wa_lid = p.wa_lid
  FROM team_channel_participants p
 WHERE l.organization_id = {_BOUND_ORG}
   AND l.status = 'active'
   AND l.wa_lid IS NULL
   AND :at BETWEEN COALESCE(l.linked_at, l.created_at) AND clock_timestamp()
   AND p.organization_id = l.organization_id
   AND p.channel_id = CAST(:cid AS uuid)
   AND p.address_kind = 'wa_id'
   AND p.address = l.wa_id
   AND p.source = 'list'
   AND p.left_at IS NULL
   AND p.wa_lid IS NOT NULL
"""


async def ask(db: Any, channel_id: Any) -> tuple[str, Any] | None:
    """The group to ask for, and the time of the ask. None when the flag leaves
    the org out, or when the channel has no open link in the bound org."""
    if not team_chats_reply_allowed(current_tenant()):
        return None
    return await wa_link.people_ask(db, channel_id)


async def failed(db: Any, channel_id: Any, asked_at: Any) -> None:
    """Say that the people are not known, after :func:`keep` raised. The answer of
    a later ask stays. It takes no turn, because a turn can be why it raised."""
    await wa_link.people_heard(db, str(_channel_uuid(channel_id)), asked_at, whole=False)


async def heard(group: str) -> People | None:
    """The people that the service names, or None when they are not known. Call
    it with no session open."""
    try:
        answer = await wa_control.people(group)
    except wa_control.ControlError:
        return None  # the client wrote the line of the log
    if answer.status != 200 or answer.body["whole"] is not True:
        return None
    try:
        return store.whole_people(
            (p.get("phone"), p.get("lid")) for p in answer.body["people"])
    except TeamChannelError:
        return None  # an address that the store refuses, or one person twice


async def keep(db: Any, channel_id: Any, asked_at: Any, people: People | None) -> bool:
    """Keep the answer of :func:`heard` to the ask of *asked_at*, in the
    caller's transaction. True when this answer counts and the people are known.
    An answer that a later ask overtook changes nothing. A caller takes a raise
    as "not known"."""
    cid = str(_channel_uuid(channel_id))
    # The turn comes before the channel, as in a match.
    await db.execute(text(_TURN_SQL))
    await store.lock_channel(db, cid)
    fresh = await wa_link.people_heard(db, cid, asked_at, whole=people is not None)
    if fresh and people is not None:
        # The people who leave can be the proof of who they are in another group.
        shown = [(phone, lid) for phone, lid in people if phone]
        await _end_outvoted(db, _GROUP_OUTVOTED_SQL, {
            "cid": cid, "phones": [p for p, _ in shown], "lids": [lid for _, lid in shown]})
    changed = fresh and people is not None and await store.set_people(db, cid, people)
    if fresh and people is not None:
        await db.execute(text(_KEEP_ACCOUNT_SQL), {"cid": cid, "at": asked_at})
        known = (await db.execute(text(_KNOWN_GUESTS_SQL))).scalars().all()
        if known:
            await store.end_guests(db, known)
    _log.info("team_chats.people", channel_id=cid, known=people is not None,
              fresh=fresh, changed=bool(changed), people=len(people or ()))
    return bool(fresh) and people is not None


async def take_turn(db: Any) -> None:
    """Take the turn of the org, for a caller that locks a link code before it
    knows whose links go. :func:`before_unlink` takes it again, and that is free."""
    await db.execute(text(_TURN_SQL))


async def before_remove(db: Any) -> None:
    """End each old guest mark, before the people of a group are deleted. Else a
    mark that a verified link ended comes back with the proof gone. The caller
    holds no lock of a channel yet."""
    await db.execute(text(_TURN_SQL))
    await db.execute(text(_END_OLD_MARKS_SQL))


async def before_unlink(db: Any, email: str) -> None:
    """End each match and each guest mark that the verified links of this member
    outvote, before a link goes (tasks 7246, 7415 and 7530). Else that person
    counts as the member of an old wrong match, and a tag run opens with the
    access of that member. The group then pauses until an admin looks again.

    The caller writes no ``app_user`` row of the member, and locks no link of the
    org, before this call. A match and a removal take the turn first."""
    await before_remove(db)
    await _end_outvoted(db, _OUTVOTED_SQL, {"email": (email or "").strip().lower()})


async def before_group_goes(db: Any, channel_id: str) -> None:
    """The same for a group, before its link ends or its people go (task 7555).
    The caller holds no lock of a channel yet."""
    await before_remove(db)
    await _end_outvoted(db, _GROUP_OUTVOTED_SQL, {
        "cid": channel_id, "phones": None, "lids": None})


async def _end_outvoted(db: Any, found: str, params: dict[str, Any]) -> None:
    """End each match that *found* gives. Each group with the person pauses."""
    rows = (await db.execute(text(found), params)).all()
    for lid in [str(row[0]) for row in rows]:
        channels = await store.lock_channels_of(db, lid)
        await db.execute(text(_UNMATCH_SQL), {"lid": lid})
        await store.bump_channels(db, channels)


async def groups(db: Any) -> list[GroupPeople]:
    """Each linked group of the bound org, with its people."""
    out: dict[str, tuple[Any, list[Person]]] = {}
    for row in (await db.execute(text(_LIST_SQL))).all():
        m = row._mapping
        _head, people = out.setdefault(m["chat_id"], (m, []))
        if m["id"] is None:
            continue
        people.append(Person(
            id=m["id"], label=m["label"], member=m["member"], guest=bool(m["guest"]),
            phone=m["address"] if m["address_kind"] == "wa_id" else None,
            how="verified" if m["verified"] else "matched" if m["matched"] else None))
    return [GroupPeople(chat_id=cid, title=head["title"], known=bool(head["people_whole"]),
                        asked_at=head["people_asked_at"], people=tuple(people))
            for cid, (head, people) in out.items()]


async def _person(db: Any, person_id: Any) -> Any:
    pid = _channel_uuid(person_id)
    row = (await db.execute(text(_PERSON_SQL), {"pid": pid})).first() if pid else None
    if row is None:
        raise PeopleError("no_person", "no linked group of the org holds that person")
    return row._mapping


async def _active(db: Any, email: str, code: str) -> str:
    who = (email or "").strip().lower()
    row = None
    if who and who.isprintable():
        row = (await db.execute(text(_ACTIVE_SQL), {"email": who})).first()
    if row is None:
        raise PeopleError(code, "not an active member of the org")
    return str(row[0])


async def match(db: Any, admin_email: str, person_id: Any, member_email: str) -> str:
    """Match the person to the active member, for each group of the org. Gives
    the id of the member. It replaces an older match of the person. It
    refuses a phone that a member verified, and a person with no LID."""
    # The turn comes before the row of a member, as in a removal.
    await db.execute(text(_TURN_SQL))
    by = await _active(db, admin_email, "not_member")
    person = await _person(db, person_id)
    if person["verified"]:
        raise PeopleError("verified", "a member verified this phone")
    uid = await _active(db, member_email, "not_active")
    lid = person["lid"]
    if lid is None:
        raise PeopleError("no_id", "WhatsApp shows no id for the person")
    # The channels come before the rows, as in each writer of a group.
    channels = await store.lock_channels_of(db, lid)
    await db.execute(text(_UNMATCH_SQL), {"lid": lid})
    await db.execute(text(_MATCH_SQL), {"lid": lid, "uid": uid, "by": by})
    await store.end_guest(db, lid)
    await store.bump_channels(db, channels)
    return uid


async def unmatch(db: Any, person_id: Any) -> bool:
    """Take the match of an admin away, in each group of the org."""
    await db.execute(text(_TURN_SQL))
    lid = (await _person(db, person_id))["lid"]
    if lid is None:
        return False
    channels = await store.lock_channels_of(db, lid)
    gone = (await db.execute(text(_UNMATCH_SQL), {"lid": lid})).all()
    if gone:
        await store.bump_channels(db, channels)
    return bool(gone)


async def set_guest(db: Any, admin_email: str, person_id: Any, *, guest: bool) -> bool:
    """Approve the person as a guest of this ONE group, or end that. Refuses a
    person who is a member already."""
    await db.execute(text(_TURN_SQL))
    by = await _active(db, admin_email, "not_member")
    person = await _person(db, person_id)
    if guest and person["member"]:
        raise PeopleError("is_member", "the person is a member")
    done = await store.set_guest(db, person["channel_id"], str(_channel_uuid(person_id)),
                                 guest=guest, by=by, again=guest and not person["guest"])
    return bool(done)


async def forget_member(db: Any, user_id: Any) -> int:
    """Take the member off each match and each guest mark that they set, for the
    purge of a member. The matches TO the member go in the purge itself."""
    uid = _channel_uuid(user_id)
    if uid is None:
        return 0
    return sum([int((await db.execute(text(sql), {"uid": uid})).rowcount or 0)
                for sql in _FORGET_SQL])
