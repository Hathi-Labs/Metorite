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
* **A match is of a person, and not of an address.** It holds the phone and the
  LID. WhatsApp shows one person with both in one group, and with the LID alone
  in another. So each write here acts on every address of that person.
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
    ``verified``, ``unclear``, ``is_member``, ``not_active`` or ``not_member``."""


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
           (array_agg(msg.sender_label ORDER BY msg.sent_at DESC))[1] AS label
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
       {MATCHED_SQL} <> '' AS matched,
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
SELECT p.channel_id::text AS channel_id, p.address_kind, p.address, p.wa_lid,
       {VERIFIED_SQL} IS NOT NULL AS verified,
       {MEMBER_SQL} AS member,
       {GUEST_SQL} AS guest
  FROM team_channel_participants p
  JOIN team_channels c
    ON c.organization_id = p.organization_id
   AND c.id = p.channel_id
   AND c.state = 'active'
 WHERE p.id = CAST(:pid AS uuid)
   AND p.organization_id = {_BOUND_ORG}
   AND p.left_at IS NULL
   AND p.address_kind IN ('wa_id', 'wa_user_id')
   AND EXISTS (SELECT 1 FROM team_chat_wa_links w
                WHERE w.organization_id = c.organization_id
                  AND w.channel_id = c.id
                  AND w.unlinked_at IS NULL)
"""

#: FOR SHARE: a match and a change of the member's status take turns.
_ACTIVE_SQL = f"""
SELECT id::text FROM app_user
 WHERE organization_id = {_BOUND_ORG}
   AND lower(email) = :email
   AND status = 'active'
   FOR SHARE
"""

#: Every address of one person in the live groups of the org. A LID is of one
#: account, so each phone beside it is a phone of that person.
_ALIASES_SQL = f"""
SELECT DISTINCT p.address_kind, p.address, p.wa_lid
  FROM team_channel_participants p
  JOIN team_channels c
    ON c.organization_id = p.organization_id
   AND c.id = p.channel_id
   AND c.state = 'active'
 WHERE p.organization_id = {_BOUND_ORG}
   AND p.left_at IS NULL
   AND ((p.address_kind = 'wa_id' AND p.address = CAST(:phone AS text))
        OR (p.address_kind = 'wa_user_id' AND p.address = CAST(:lid AS text))
        OR p.wa_lid = CAST(:lid AS text))
"""

_MATCH_SQL = f"""
INSERT INTO team_chat_member_matches (organization_id, phone, lid, user_id, set_by)
VALUES ({_BOUND_ORG}, :phone, :lid, CAST(:uid AS uuid), CAST(:by AS uuid))
"""

_UNMATCH_SQL = f"""
DELETE FROM team_chat_member_matches
 WHERE organization_id = {_BOUND_ORG}
   AND (phone = ANY(CAST(:phones AS text[])) OR lid = ANY(CAST(:lids AS text[])))
RETURNING id
"""

#: One match at a time in one org, so two admins never race for one person.
_TURN_SQL = f"SELECT pg_advisory_xact_lock(hashtextextended('fo77:' || {_BOUND_ORG}::text, 0))"

#: A match of a phone alone learns the LID that WhatsApp shows beside it. From
#: then on, a number that moves to another person ends the match.
_LEARN_SQL = f"""
UPDATE team_chat_member_matches m
   SET lid = p.wa_lid
  FROM team_channel_participants p
 WHERE m.organization_id = {_BOUND_ORG}
   AND p.organization_id = m.organization_id
   AND p.channel_id = CAST(:cid AS uuid)
   AND p.left_at IS NULL
   AND p.address_kind = 'wa_id'
   AND p.address = m.phone
   AND p.wa_lid IS NOT NULL
   AND m.lid IS NULL
   AND NOT EXISTS (SELECT 1 FROM team_chat_member_matches o
                    WHERE o.organization_id = m.organization_id
                      AND o.lid = p.wa_lid)
RETURNING m.lid
"""

#: The guest marks of the people who are members now, in each group of the org.
#: A list can show who a person is after an admin approved them.
_KNOWN_GUESTS_SQL = f"""
UPDATE team_channel_participants t
   SET guest_at = NULL, guest_by = NULL
  FROM team_channel_participants p
  JOIN team_channels c
    ON c.organization_id = p.organization_id
   AND c.id = p.channel_id
 WHERE t.id = p.id
   AND t.organization_id = {_BOUND_ORG}
   AND p.organization_id = {_BOUND_ORG}
   AND p.guest_at IS NOT NULL
   AND p.left_at IS NULL
   AND {MEMBER_SQL} IS NOT NULL
"""

_FORGET_SQL: tuple[str, ...] = (
    f"UPDATE team_chat_member_matches SET set_by = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND set_by = CAST(:uid AS uuid)",
    f"UPDATE team_channel_participants SET guest_by = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND guest_by = CAST(:uid AS uuid)",
)


People = list[tuple[str | None, str | None]]


async def ask(db: Any, channel_id: Any) -> tuple[str, Any] | None:
    """The group to ask for, and the time of the ask. None when the flag leaves
    the org out, or when the channel has no open link in the bound org."""
    if not team_chats_reply_allowed(current_tenant()):
        return None
    return await wa_link.people_ask(db, channel_id)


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
    # The channel comes first, as each writer of the group takes it.
    await store.lock_channel(db, cid)
    fresh = await wa_link.people_heard(db, cid, asked_at, whole=people is not None)
    changed = fresh and people is not None and await store.set_people(db, cid, people)
    if fresh and people is not None:
        learnt = (await db.execute(text(_LEARN_SQL), {"cid": cid})).scalars().all()
        if learnt:
            await store.end_guest(db, phones=(), lids=learnt)
        await db.execute(text(_KNOWN_GUESTS_SQL))
    _log.info("team_chats.people", channel_id=cid, known=people is not None,
              fresh=fresh, changed=bool(changed), people=len(people or ()))
    return bool(fresh) and people is not None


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


async def _addresses(db: Any, person: Any) -> tuple[str | None, str | None, set[str], set[str]]:
    """The phone and the LID of the person, and every phone and LID that the
    live groups of the org show for them. The phone is None when WhatsApp shows
    none, or shows two. A phone that WhatsApp shows with two LIDs is of two
    persons, one after the other, so nobody can say who is here."""
    known = person["address_kind"] == "wa_id"
    phone = person["address"] if known else None
    lid = person["wa_lid"] if known else person["address"]
    phones, lids = {phone} - {None}, {lid} - {None}
    for row in (await db.execute(text(_ALIASES_SQL), {"phone": phone, "lid": lid})).all():
        m = row._mapping
        if m["address_kind"] == "wa_id":
            phones.add(m["address"])
        else:
            lids.add(m["address"])
        if m["wa_lid"]:
            lids.add(m["wa_lid"])
    if phone is None and len(phones) == 1:
        phone = next(iter(phones))
    if lid is None and len(lids) == 1:
        # The match keeps it, so the next owner of the number gets no match.
        lid = next(iter(lids))
    return phone, lid, phones, lids


async def match(db: Any, admin_email: str, person_id: Any, member_email: str) -> str:
    """Match the person to the active member, for each group of the org. Gives
    the id of the member. It replaces each older match of the person, and it
    refuses a phone that a member verified."""
    by = await _active(db, admin_email, "not_member")
    await db.execute(text(_TURN_SQL))
    person = await _person(db, person_id)
    if person["verified"]:
        raise PeopleError("verified", "a member verified this phone")
    uid = await _active(db, member_email, "not_active")
    phone, lid, phones, lids = await _addresses(db, person)
    if lid is None and lids:
        raise PeopleError("unclear", "the phone has two accounts")
    # The channels come before the rows, as in each writer of a group.
    channels = await store.lock_channels_of(db, phones=phones, lids=lids)
    await db.execute(text(_UNMATCH_SQL), {"phones": list(phones), "lids": list(lids)})
    await db.execute(text(_MATCH_SQL), {"phone": phone, "lid": lid, "uid": uid, "by": by})
    await store.end_guest(db, phones=phones, lids=lids)
    await store.bump_channels(db, channels)
    return uid


async def unmatch(db: Any, person_id: Any) -> bool:
    """Take the match of an admin away, in each group of the org."""
    await db.execute(text(_TURN_SQL))
    _phone, _lid, phones, lids = await _addresses(db, await _person(db, person_id))
    channels = await store.lock_channels_of(db, phones=phones, lids=lids)
    gone = (await db.execute(text(_UNMATCH_SQL), {
        "phones": list(phones), "lids": list(lids)})).all()
    if gone:
        await store.bump_channels(db, channels)
    return bool(gone)


async def set_guest(db: Any, admin_email: str, person_id: Any, *, guest: bool) -> bool:
    """Approve the person as a guest of this ONE group, or end that. Refuses a
    person who is a member already."""
    by = await _active(db, admin_email, "not_member")
    await db.execute(text(_TURN_SQL))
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
