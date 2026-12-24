"""The answers of Mira in a linked WhatsApp group (FO-71b part 3, task 6751).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b part 3.
Migration 836 (``team_channel_answers``). This module is its ONE writer.

One answer takes three steps, each one in a transaction of its own
(``routes/team_chats/answer.py``): :func:`claim` writes the row, the adapter
asks :func:`ready` and calls the link service, and :func:`finish` writes the end.

Rules that must stay true:

* **The row comes before the call.** So a gateway that stops in between posts
  nothing twice. One message gets one row for ever.
* **Only a tag gets a row.** The message has a row in ``team_channel_tags``, it
  is still there, and a person sent it in the last :data:`FRESH_MIN` minutes.
  The clock is the send time, never the time of the store.
* **The caller gives an id of a message and nothing more.** The group and the id
  of WhatsApp come from the rows of the bound org (R5).
* **The caps count what may be in the group**: ``sending``, ``sent`` and
  ``unsure``. The lock of the device row makes two groups of one org take turns.
* **A pause applies to the next send.** :func:`ready` reads it again.
* No log line holds a text, a name, a phone, a JID or an id of WhatsApp.

Fence: ``tests/unit/test_wa_trial_transport.py`` (R8).
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from acb_common.db import current_tenant
from sqlalchemy import text

from gateway.team_channels.flags import team_chats_reply_allowed
from gateway.team_channels.store import _BOUND_ORG, _channel_uuid, clean_text

#: The longest answer, as ``contract/v2/answer_request.schema.json`` says.
MAX_TEXT = 4096
#: How old a tag can be, by the time that a person sent it.
FRESH_MIN = 15
#: The caps. One group in 60 seconds, and one org in an hour.
GROUP_CAP = 6
ORG_CAP = 60
#: A row that is ``sending`` for longer has no one at work on it. It counts as
#: ``unsure``, and nothing sends it again.
STUCK_S = 120
#: The list of the people is asked for just before the send.
PEOPLE_FRESH_S = 60
#: How long the org keeps a row. No cap reads an older one.
KEEP_DAYS = 30
#: The form of an id that this module makes. The CHECK of migration 836 is the same.
_ANSWER_KEY = re.compile(r"3EB0[0-9A-F]{18}")
#: The states that a claim can end in.
ENDS: tuple[str, ...] = ("sent", "unsure", "refused")


class AnswerRefused(Exception):
    """Nothing is claimed, or nothing goes. ``code`` is a fixed word."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Target:
    """What the adapter gives the link service. The ``repr`` shows no id."""

    group: str = field(repr=False)
    message_key: str = field(repr=False)
    answer_key: str = field(repr=False)


_CHANNEL_SQL = f"""
SELECT answers_paused_at
  FROM team_channels
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:cid AS uuid)
   AND state = 'active'
"""
_LINK_SQL = f"""
SELECT group_jid,
       COALESCE(people_whole AND people_asked_at
                > clock_timestamp() - make_interval(secs => {PEOPLE_FRESH_S}), false) AS known
  FROM team_chat_wa_links
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND unlinked_at IS NULL
"""
_DEVICE_SQL = f"""
SELECT state, answers_paused_at
  FROM team_chat_wa_devices
 WHERE organization_id = {_BOUND_ORG}
"""

#: The tagged message, while it stands. A delete keeps the row as ``deleted``.
_MESSAGE_SQL = f"""
SELECT m.source_key,
       m.sent_at > clock_timestamp() - make_interval(mins => {FRESH_MIN}) AS fresh
  FROM team_channel_tags t
  JOIN team_channel_messages m
    ON m.organization_id = t.organization_id
   AND m.channel_id = t.channel_id
   AND m.id = t.message_id
 WHERE t.organization_id = {_BOUND_ORG}
   AND t.channel_id = CAST(:cid AS uuid)
   AND t.message_id = CAST(:mid AS uuid)
   AND m.source = 'trial'
   AND m.kind IN ('text', 'media', 'voice')
   AND NOT m.from_bot
"""

#: ``busy`` counts the whole org, because the link service posts one answer at a
#: time for one device. Its own refusal would use up the answer of the tag.
_COUNTS_SQL = f"""
SELECT count(*) FILTER (WHERE state = 'sending'
                          AND created_at > clock_timestamp() - make_interval(secs => {STUCK_S}))
           AS busy,
       count(*) FILTER (WHERE channel_id = CAST(:cid AS uuid)
                          AND created_at > clock_timestamp() - interval '60 seconds') AS in_group,
       count(*) AS in_org
  FROM team_channel_answers
 WHERE organization_id = {_BOUND_ORG}
   AND state <> 'refused'
   AND created_at > clock_timestamp() - interval '1 hour'
"""

_CAPPED_SQL = f"""
SELECT channel_id::text AS id, count(*) AS in_org,
       count(*) FILTER (WHERE created_at > clock_timestamp() - interval '60 seconds') AS in_group
  FROM team_channel_answers
 WHERE organization_id = {_BOUND_ORG}
   AND state <> 'refused'
   AND created_at > clock_timestamp() - interval '1 hour'
 GROUP BY channel_id
"""

_INSERT_SQL = f"""
INSERT INTO team_channel_answers
       (organization_id, channel_id, message_id, message_key, answer_key)
VALUES ({_BOUND_ORG}, CAST(:cid AS uuid), CAST(:mid AS uuid), :key, :answer)
ON CONFLICT (organization_id, channel_id, message_key) DO NOTHING
RETURNING id::text
"""

_CLAIM_SQL = f"""
SELECT message_id::text AS message_id, message_key, answer_key
  FROM team_channel_answers
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND id = CAST(:id AS uuid)
   AND state = 'sending'
   AND created_at > clock_timestamp() - make_interval(secs => {STUCK_S})
"""

_FINISH_SQL = f"""
UPDATE team_channel_answers
   SET state = :state, finished_at = clock_timestamp()
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:id AS uuid)
   AND state = 'sending'
"""

_MINE_SQL = f"""
SELECT answer_key
  FROM team_channel_answers
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND answer_key = ANY(CAST(:keys AS text[]))
"""

_OLD_SQL = f"""
DELETE FROM team_channel_answers
 WHERE organization_id = {_BOUND_ORG}
   AND created_at < clock_timestamp() - make_interval(days => {KEEP_DAYS})
"""


async def is_on(db: Any, cid: str) -> bool:
    """True when an admin turned the answers of the group on (task 6753)."""
    # Inside the function: `answer_settings` imports this module.
    from gateway.team_channels.answer_settings import answers_on

    return await answers_on(db, cid)


async def capped(db: Any) -> tuple[bool, set[str]]:
    """If the org is at its cap now, and the groups that are at theirs. The page
    says so, because Mira stays silent there. It counts as :func:`claim` does."""
    rows = (await db.execute(text(_CAPPED_SQL))).all()
    return (sum(r.in_org for r in rows) >= ORG_CAP,
            {r.id for r in rows if r.in_group >= GROUP_CAP})


async def _open(db: Any, cid: str, message_id: Any, *, lock: bool) -> tuple[str, str]:
    """The group JID and the WhatsApp id of the message, while each gate is open.
    With *lock* it takes the locks in the one order: channel, link, device."""
    tail = " FOR UPDATE" if lock else ""
    if not team_chats_reply_allowed(current_tenant()):
        raise AnswerRefused("flag_off")
    channel = (await db.execute(text(_CHANNEL_SQL + tail), {"cid": cid})).first()
    if channel is None:
        raise AnswerRefused("no_channel")
    link = (await db.execute(text(_LINK_SQL + tail), {"cid": cid})).first()
    if link is None:
        raise AnswerRefused("not_linked")
    device = (await db.execute(text(_DEVICE_SQL + tail))).first()
    if device is None or device._mapping["state"] != "connected":
        raise AnswerRefused("not_connected")
    if channel._mapping["answers_paused_at"] or device._mapping["answers_paused_at"]:
        raise AnswerRefused("paused")
    if not await is_on(db, cid):
        raise AnswerRefused("answers_off")
    if not link._mapping["known"]:
        raise AnswerRefused("people_stale")
    mid = _channel_uuid(message_id)
    row = None if mid is None else (
        await db.execute(text(_MESSAGE_SQL), {"cid": cid, "mid": mid})).first()
    if row is None:
        raise AnswerRefused("no_tag")
    if not row._mapping["fresh"]:
        raise AnswerRefused("too_old")
    return link._mapping["group_jid"], row._mapping["source_key"]


async def claim(db: Any, channel_id: Any, message_id: Any) -> str:
    """Take the one answer to the tagged message *message_id*, in the caller's
    transaction. The caller commits it before the send. Gives the id of the
    claim. Raises :class:`AnswerRefused`, and then nothing is written."""
    cid = _channel_uuid(channel_id)
    if cid is None:
        raise AnswerRefused("no_channel")
    _group, key = await _open(db, cid, message_id, lock=True)
    counts = (await db.execute(text(_COUNTS_SQL), {"cid": cid})).one()._mapping
    if counts["busy"]:
        raise AnswerRefused("busy")
    if counts["in_group"] >= GROUP_CAP:
        raise AnswerRefused("group_cap")
    if counts["in_org"] >= ORG_CAP:
        raise AnswerRefused("org_cap")
    made = (await db.execute(text(_INSERT_SQL), {
        "cid": cid, "mid": _channel_uuid(message_id), "key": key,
        "answer": f"3EB0{secrets.token_hex(9).upper()}"})).scalar()
    if made is None:
        raise AnswerRefused("answered")
    return str(made)


async def ready(db: Any, channel_id: Any, claim_id: Any) -> Target:
    """What to send for the claim, when each gate is still open just before the
    send. Raises :class:`AnswerRefused`."""
    cid, aid = _channel_uuid(channel_id), _channel_uuid(claim_id)
    row = None if cid is None or aid is None else (
        await db.execute(text(_CLAIM_SQL), {"cid": cid, "id": aid})).first()
    if row is None:
        raise AnswerRefused("no_claim")
    group, key = await _open(db, cid, row._mapping["message_id"], lock=False)
    return Target(group=group, message_key=key, answer_key=row._mapping["answer_key"])


async def finish(db: Any, claim_id: str, state: str) -> bool:
    """Write the end of a claim. A claim ends once, so ``sent`` stays ``sent``."""
    if state not in ENDS:
        raise ValueError(f"unknown end {state!r}")
    return bool((await db.execute(
        text(_FINISH_SQL), {"id": claim_id, "state": state})).rowcount)


async def mine(db: Any, channel_id: str, keys: Iterable[str]) -> set[str]:
    """The ids of *keys* that Mira chose for an answer in this group. The client
    of a sender chooses the id of a message, so a person can send one of them.

    It compares the form that ``ingest`` stores. An id of another form never
    reaches the database, so an odd one cannot hold the line of a device."""
    form = {key: clean_text(key, 255) for key in keys}
    asked = [stored for stored in form.values() if _ANSWER_KEY.fullmatch(stored)]
    if not asked:
        return set()
    found = set((await db.execute(
        text(_MINE_SQL), {"cid": channel_id, "keys": asked})).scalars().all())
    return {key for key, stored in form.items() if stored in found}


async def delete_old(db: Any) -> int:
    """Delete the rows of the bound org that no cap reads. Returns the count."""
    return int((await db.execute(text(_OLD_SQL))).rowcount or 0)
