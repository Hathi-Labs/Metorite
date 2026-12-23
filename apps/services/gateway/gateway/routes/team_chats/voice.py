"""The words of a voice note of a linked WhatsApp group (TC-8b, task 6464).

Spec: ``project-docs/specs/team_chats.md`` §7.11. The door
(``wa_door.py``) calls the two functions here. The module is not in ``team_channels``,
because :func:`take` opens its own sessions, and that package opens none (R5).

* :func:`asked` names the notes of one ingest whose audio the gateway wants.
* :func:`take` turns the audio of ONE note into text and stores it.

**The order of** :func:`take`. No session of the database is open while the note
is decoded or read.

1. A session: the device, the open link, a note that nobody tried, a payer.
2. The cap of the day, :data:`NOTES_A_DAY` for each org. It comes before the
   decode, so a flood of bad notes takes no place from the other orgs.
3. The decode, in a confined child (``acb_skills.voice_note``).
4. A session: the claim. The flag, the device, the link and the payer are asked
   again.
5. The ONE paid call, billed to the payer (D-TCH-14). There is no retry.
6. A session: the flag, the device and the link once more, then the words.

A note that never reached the claim keeps no state, and a later ask may take
it. After the claim each outcome is final, also a crash: ``working`` stays.
When the org left the flag or the group left its link during the call, the
words are dropped, and the note ends as ``failed``.

**No log line holds a word, an id of a message, a group or a device.** Each
line holds a fixed code and counts.

Fence: ``tests/unit/test_team_chats_voice_r8.py``.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
from collections.abc import Iterable
from typing import Any

from acb_common import get_logger
from acb_skills import voice_note
from gateway.db import tenant_session
from gateway.jobs import daily_cap
from gateway.team_channels import ingest, payer, wa_link
from gateway.team_channels.flags import team_chats_voice_allowed

_log = get_logger("gateway.team_chats.voice")

SOURCE = "trial"
#: The voice notes of one org in one UTC day (§7.11 item 10).
NOTES_A_DAY = 100
CAP = "team_chats.voice"
#: The name of the call on the Usage page (D-TCH-14).
AGENT = "team_chats.voice"
MODULE = "chat"


def _wired() -> bool:
    from acb_auth.console_resolve import router_is_wired

    return router_is_wired()


async def asked(db: Any, org: str, channel_id: str,
                notes: Iterable[tuple[str, str, str | None]]) -> list[str]:
    """The ids of *notes* whose audio the gateway wants, in their order. Empty
    off the flag, with no speech service and with no payer.

    A note is its id, the id of its sender and the phone of its sender. The
    client of a sender chooses the id of a message. So a second person can send
    a note with the id of an older one, and the older row stays. The gateway
    asks only when the row is of the same sender, by the rule of an edit
    (``ingest._EDIT_SQL``). Else the words of one person stand under the name
    of another one. The answer holds ids only. So an id that two persons of one
    batch use is asked for by neither.
    """
    notes = list(notes)
    if not notes or not team_chats_voice_allowed(org) or not _wired():
        return []
    rows = await ingest.voice_wanted(db, channel_id, SOURCE, [key for key, _, _ in notes])
    for key, sender_id, phone in notes:
        row = rows.get(key, (None, None))
        if not ((sender_id and row[0] == sender_id) or (phone and row[1] == phone)):
            rows.pop(key, None)
    if not rows or await payer.payer_of(db, channel_id) is None:
        return []
    try:
        if await daily_cap.used(CAP, org, daily_cap.utc_date()) >= NOTES_A_DAY:
            return []
    except Exception as exc:  # no count, no audio: `take` would refuse it too
        _log.warning("team_chats.voice_cap_unavailable", error=type(exc).__name__)
        return []
    return list(dict.fromkeys(key for key, _, _ in notes if key in rows))


async def _channel(db: Any, org: str, body: dict[str, Any]) -> str | None:
    """The linked channel of the note, while the flag and the device hold."""
    if not team_chats_voice_allowed(org) or not await wa_link.device_is(db, body["device"]):
        return None
    return await wa_link.linked_channel(db, body["group_id"])


async def _transcribe(member: str, wav: bytes) -> tuple[str, str]:
    """The end state of the note and its words. Each fault is ``failed``."""
    from acb_auth.console_resolve import transcribe_on_console
    from acb_common import job_member_scope

    try:
        with job_member_scope(member, app=MODULE, agent=AGENT):
            status, answer = await transcribe_on_console(
                wav, filename="note.wav", content_type="audio/wav", member=member,
                member_proven=True, agent=AGENT, module_slug=MODULE)
    except Exception as exc:  # the type only: a text of the error can hold a word
        _log.warning("team_chats.voice_call_failed", error=type(exc).__name__)
        return "failed", ""
    if status == 402:
        return "no_credits", ""
    text = answer.get("text") if status == 200 else None
    if not isinstance(text, str):
        _log.warning("team_chats.voice_call_refused", status=status)
        return "failed", ""
    words = ingest.clean_text(text, ingest.MAX_BODY).strip()
    return ("done", words) if words else ("empty", "")


async def _decoded(body: dict[str, Any]) -> voice_note.Wav:
    """The audio of *body* as WAV. The body gives its audio away here, so the
    memory holds the note once."""
    raw = body.pop("audio")
    try:
        note = await asyncio.to_thread(base64.b64decode, raw, validate=True)
    except (binascii.Error, ValueError):
        raise voice_note.NoteRefused("bad") from None
    del raw
    return await asyncio.to_thread(voice_note.to_wav, note)


async def take(org: str, body: dict[str, Any]) -> tuple[str, dict[str, int]]:
    """Take one body of the door. Gives a fixed code and counts for its log
    line. A fault of the database goes to the caller."""
    key = body["id"]
    async with tenant_session(org) as db:
        cid = await _channel(db, org, body)
        if cid is None:
            return "not_linked", {}
        if not await ingest.voice_wanted(db, cid, SOURCE, [key]):
            return "not_wanted", {}
        member = await payer.payer_of(db, cid)
        if member is None:
            return "no_payer", {}
        if "too_long" in body:
            await ingest.move_voice(db, cid, SOURCE, key, was=None, to="too_long")
            return "too_long", {}
    if not _wired():
        return "no_speech_service", {}

    try:
        if not await daily_cap.reserve(CAP, org, daily_cap.utc_date(), NOTES_A_DAY):
            return "daily_cap", {}
    except Exception as exc:  # no count, no decode and no paid call
        _log.warning("team_chats.voice_cap_unavailable", error=type(exc).__name__)
        return "cap_unavailable", {}

    try:
        wav = await _decoded(body)
    except voice_note.NoteUnavailable:
        return "no_decoder", {}
    except voice_note.NoteRefused as exc:
        refused = "too_long" if exc.code == "too_long" else "failed"
        async with tenant_session(org) as db:
            if await _channel(db, org, body) == cid:
                await ingest.move_voice(db, cid, SOURCE, key, was=None, to=refused)
        return f"note_{refused}", {}

    async with tenant_session(org) as db:
        if await _channel(db, org, body) != cid:
            return "not_claimed", {}
        # The member may have left during the decode. No such member, no call.
        member = await payer.payer_of(db, cid)
        if member is None:
            return "no_payer", {}
        if not await ingest.move_voice(db, cid, SOURCE, key, was=None, to="working"):
            return "not_claimed", {}
    state, words = await _transcribe(member, wav.data)
    async with tenant_session(org) as db:
        if await _channel(db, org, body) != cid:
            state, words = "failed", ""
        stored = await ingest.move_voice(
            db, cid, SOURCE, key, was="working", to=state, words=words)
    return (f"voice_{state}" if stored else "voice_gone",
            {"seconds": round(wav.seconds), "chars": len(words) if stored else 0})
