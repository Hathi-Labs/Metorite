"""Chat on WhatsApp: a voice note from a member (FILES-5b, WAC-5, task 6804).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §20.3.

A voice note is a question that the member speaks. The gateway turns it into
words, and the words are the message of the run.

* **Before the 200**, ``inbound.py`` records the turn :data:`TURN_TEXT` and
  :func:`media_of`. No byte is fetched.
* **After the 200**, ``bot_run._answer`` calls :func:`hear`. It fetches the note,
  makes a WAV of it, claims the note, pays for ONE call and writes the words in
  the turn.
* The model then answers the words, and :func:`heard_line` goes before its answer.

**One note, one charge.** ``media.heard`` is absent, ``working`` or ``done``. The
claim sets ``working`` before the call. A later try that finds ``working`` never
calls again, because nobody can know if the call was billed.

**Speech confirms nothing.** ``acts.settle`` runs before the words exist, with
``typed=False``. No quick view and no CRM pick reads the words.

**The audio stays nowhere.** The bytes live in memory, two notes at a time
(:data:`_TWO_NOTES`), and no table, no log and no file of the gateway gets them.
``media`` holds no word: the words live in the turn alone.

⚠️ No log line holds a word, a phone or a media id.

Fences: ``tests/unit/test_wac_voice.py`` (database-free) and
``tests/unit/test_wac_voice_r8.py`` (R8, FORCE RLS as a non-privileged role).
"""
from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from acb_common import get_logger
from acb_common.brand import branded
from acb_llm.routed import OUT_OF_CREDITS
from acb_skills import voice_note
from gateway import voice_words
from gateway.db import tenant_session
from gateway.routes.whatsapp_channel import files
from gateway.routes.whatsapp_channel.files import Brought, FileBusy
from sqlalchemy import text

if TYPE_CHECKING:
    from gateway.routes.whatsapp_channel.bot_run import RunRequest

_log = get_logger(__name__)

#: The ``kind`` in ``media``, and the turn before the words come.
KIND = "voice"
TURN_TEXT = "Voice note"
#: The name of the call on the Usage page, and the module that it bills to.
AGENT = "whatsapp.voice"
MODULE = "chat"
#: The notes of one member in one hour. The mic of the web chat counts apart.
NOTES_PER_HOUR = 30
CAP_KIND = "whatsapp_notes"
#: The count, and then the steps between the decode and the call. With the wait,
#: the fetch and the decode they stay under ``bot_run.STALE_S``.
COUNT_LIMIT_S = 5.0
CLAIM_LIMIT_S = 20.0
#: The paid call. The client of the Console limits each network step to 180 s, and
#: not the whole call, so this is the limit of the whole.
CALL_LIMIT_S = 240.0
#: The most characters that the line "Heard:" shows.
HEARD_MAX = 1000

# ── The plain lines (§20.3 "The lines") ─────────────────────────────────────

REPLY_TOO_LONG = "That voice note is too long for me. I can take 10 minutes."
REPLY_NOT_FETCHED = ("I could not get that voice note from WhatsApp. Please send it "
                     "again.")
REPLY_NOT_READ = ("I could not turn that voice note into text. Please send it again, or "
                  "type your question.")
REPLY_NO_WORDS = ("I heard no words in that voice note. Please send it again, or type "
                  "your question.")
REPLY_NO_SPEECH = "I cannot listen to voice notes yet. Type your question here."
REPLY_CAP = (f"You sent {NOTES_PER_HOUR} voice notes in the last hour, and that is the "
             "limit. Type your question here.")

#: What the run of a voice note adds to its scope rule. Advisory (R7): no test can
#: prove what a model does with it.
VOICE_RULE = branded(
    "The member spoke this message in a voice note, and a machine wrote the words. A "
    "name or a number in it can be wrong. Before a change that rests on one, ask the "
    "member if it is right. Metorite shows the member what it heard, so never write "
    "\"Heard:\" yourself.")

_TOO_LONG = Brought(line=REPLY_TOO_LONG)
_NOT_READ = Brought(line=REPLY_NOT_READ, failed="voice_failed")
#: The end of the turn for each state of ``voice_words`` with no words.
_NO_WORDS = {
    "empty": Brought(line=REPLY_NO_WORDS),
    "no_credits": Brought(line=OUT_OF_CREDITS, failed="credits"),
    "no_model": Brought(line=REPLY_NO_SPEECH, failed="no_speech"),
    "failed": _NOT_READ,
}

#: Two notes at a time, over all members, from the wait to the end of the paid
#: call. So the gateway holds two WAVs at most, 18.3 MB each. In-process, like the
#: locks of ``bot_run``.
_TWO_NOTES = asyncio.Semaphore(2)


# ── Before the 200 ──────────────────────────────────────────────────────────


def media_of(msg: Any) -> dict[str, Any]:
    """What ``whatsapp_bot_messages.media`` holds for one voice note. It has no
    name and no caption."""
    return files.handle_of(msg.media, KIND)


# ── The state of a note ─────────────────────────────────────────────────────

#: One claim for one note. It takes the media id and the hash away, so nothing can
#: fetch the note again. The row must run and have its chat.
_CLAIM_SQL = """
UPDATE whatsapp_bot_messages
   SET media = (media - 'id' - 'sha256') || jsonb_build_object('heard', 'working'),
       updated_at = now()
 WHERE id = CAST(:id AS uuid) AND state = 'running' AND chat_session_id IS NOT NULL
   AND media ->> 'kind' = 'voice' AND media ->> 'heard' IS NULL
RETURNING id
"""

#: The words are in the turn, in the same transaction. A second run of it, after a
#: commit that gave no answer, writes the same.
_DONE_SQL = """
UPDATE whatsapp_bot_messages
   SET media = media || jsonb_build_object('heard', 'done'), updated_at = now()
 WHERE id = CAST(:id AS uuid) AND state = 'running' AND chat_session_id IS NOT NULL
   AND media ->> 'kind' = 'voice' AND media ->> 'heard' IN ('working', 'done')
RETURNING id
"""

#: The state of a note in any state of its row, and the text of its turn.
_HEARD_SQL = """
SELECT b.media ->> 'heard' AS heard, m.content
  FROM whatsapp_bot_messages b
  LEFT JOIN chat_message m
    ON m.session_id = b.chat_session_id AND m.id = :mid AND m.role = 'user'
 WHERE b.id = CAST(:id AS uuid) AND b.media ->> 'kind' = 'voice'
"""


async def _claim(req: RunRequest) -> bool:
    async with tenant_session() as db:
        return (await db.execute(
            text(_CLAIM_SQL), {"id": req.message_id})).first() is not None


async def _stop(req: RunRequest) -> Brought:
    """Why the row or the turn did not take a write."""
    from gateway.routes.whatsapp_channel import bot_run

    return Brought(stop=await bot_run.chat_state(req.chat_session_id) or "lost")


class _NotWritten(RuntimeError):
    """The row or the turn is not there any more. It rolls the write back."""


async def _write(req: RunRequest, words: str) -> str:
    """The words in the turn and ``done`` in the row, or neither. Returns the words
    as the turn holds them, so a later try answers the same text."""
    from gateway.routes.chat import write_spoken_words
    from gateway.routes.whatsapp_channel import bot_run

    async with tenant_session() as db:
        row = (await db.execute(text(_DONE_SQL), {"id": req.message_id})).first()
        kept = None if row is None else await write_spoken_words(
            db, req.chat_session_id, bot_run.turn_id(req.wamid), words,
            member=req.member_email)
        if kept is None:
            raise _NotWritten
    return kept


# ── After the 200 ───────────────────────────────────────────────────────────


async def hear(req: RunRequest, media: dict[str, Any], said: str, *,
               forwarded: bool) -> str | Brought:
    """The words of the note of *req*, or what ends the turn. The caller claimed
    the row, and *said* is the text of the turn now.

    A fault before the claim raises, and the row waits with its media id. After the
    claim nothing calls again: a fault gives :data:`REPLY_NOT_READ`.
    """
    from gateway.routes.whatsapp_channel import bot_run

    heard = media.get("heard")
    if heard == "done":
        if forwarded:
            await _mark(req)  # the mark can end before the row does
        return said
    if heard is not None:
        _log.info("whatsapp_channel.voice.not_again", message_id=req.message_id)
        return _NOT_READ
    await bot_run._show_typing(req)
    if not voice_words.wired():
        return _NO_WORDS["no_model"]
    until = asyncio.get_running_loop().time() + files.LOCK_WAIT_S
    try:
        async with asyncio.timeout_at(until):
            await _TWO_NOTES.acquire()
    except TimeoutError:
        raise FileBusy("two other notes are in work") from None
    try:
        wav = await _bring(req, media, until)
        if isinstance(wav, Brought):
            return wav
        async with asyncio.timeout(CLAIM_LIMIT_S):
            language = await _language(req)
            if (state := await bot_run.chat_state(req.chat_session_id)) is not None:
                return Brought(stop=state)
            if forwarded:
                await _mark(req)
            if not await _claim(req):
                return await _stop(req)
        state, words = await _pay(req, wav, language)
        del wav
    finally:
        _TWO_NOTES.release()
    if state != "done":
        return _NO_WORDS[state]
    return await _keep(req, words)


async def _bring(req: RunRequest, media: dict[str, Any], until: float) -> bytes | Brought:
    """The WAV of the note. One file or note at a time comes in, and the bytes of
    the note end with this call."""
    async with files.one_file(until):
        if await _over_the_cap(req):
            return Brought(line=REPLY_CAP)
        note = await files.fetch(req, media, cap=voice_note.MAX_BYTES, too_large=_TOO_LONG,
                                 missing=Brought(line=REPLY_NOT_FETCHED, failed="media_fetch"))
        if isinstance(note, Brought):
            return note
        try:
            wav = await asyncio.to_thread(voice_note.to_wav, note)
        except voice_note.NoteRefused as exc:
            _log.info("whatsapp_channel.voice.refused", message_id=req.message_id,
                      code=exc.code, size=len(note))
            return _TOO_LONG if exc.code == "too_long" else _NOT_READ
        _log.info("whatsapp_channel.voice.decoded", message_id=req.message_id,
                  size=len(note), seconds=round(wav.seconds))
        return wav.data


async def _over_the_cap(req: RunRequest) -> bool:
    """Count this try. A counter that does not answer raises, and the row waits."""
    from gateway.routes.chat_transcribe import count_this_hour

    async with asyncio.timeout(COUNT_LIMIT_S):
        return await count_this_hour(req.organization_id, req.member_email,
                                     kind=CAP_KIND, limit=NOTES_PER_HOUR) is not None


async def _language(req: RunRequest) -> str:
    from gateway.routes.chat_transcribe import voice_language

    return await voice_language(req.organization_id, req.member_email)


async def _mark(req: RunRequest) -> None:
    """Another person spoke, so the chat holds outside words from now on (§20.2
    rule 1). A mark that fails raises, and nothing is paid."""
    if not (await files.mark_chat(req) or await files.mark_chat(req)):
        raise RuntimeError("the chat was not marked")


async def _pay(req: RunRequest, wav: bytes, language: str) -> tuple[str, str]:
    """The ONE paid call. The member and the org are those of the link row."""
    from gateway.routes.whatsapp_channel.inbound import link_code_attempt

    try:
        async with asyncio.timeout(CALL_LIMIT_S):
            state, words = await voice_words.words_of(
                wav, member=req.member_email, agent=AGENT, module=MODULE, language=language)
    except TimeoutError:
        _log.warning("whatsapp_channel.voice.call_late", message_id=req.message_id)
        return "failed", ""
    if state == "done" and link_code_attempt(words) is not None:
        # A live link code reaches neither the thread nor the model.
        state, words = "empty", ""
    _log.info("whatsapp_channel.voice.heard", message_id=req.message_id,
              organization_id=req.organization_id, state=state, chars=len(words))
    return state, words


async def _keep(req: RunRequest, words: str) -> str | Brought:
    """Write *words*. The member can delete the chat or share it during the call,
    and then the words go. A fault gets one more try."""
    from gateway.routes.whatsapp_channel import bot_run

    for attempt in (1, 2):
        try:
            if (state := await bot_run.chat_state(req.chat_session_id)) is not None:
                return Brought(stop=state)
            return await _write(req, words)
        except _NotWritten:
            return await _stop(req)
        except Exception as exc:  # the class only: an error of the database holds the words
            _log.warning("whatsapp_channel.voice.not_kept", message_id=req.message_id,
                         error_type=type(exc).__name__, attempt=attempt)
    return _NOT_READ


# ── The line before the answer ──────────────────────────────────────────────


def heard_line(words: str) -> str:
    """``Heard: "<words>"``, on one line, with :data:`HEARD_MAX` characters. Pure."""
    said = " ".join(words.split())
    if len(said) > HEARD_MAX:
        said = said[:HEARD_MAX].rstrip() + "\u2026"
    return f'Heard: "{said}"'


async def standing(req: RunRequest) -> tuple[str | None, str]:
    """The state of the note of *req*, and :func:`heard_line` when it is ``done``."""
    from gateway.routes.whatsapp_channel import bot_run

    async with tenant_session() as db:
        row = (await db.execute(text(_HEARD_SQL), {
            "id": req.message_id, "mid": bot_run.turn_id(req.wamid)})).first()
    if row is None:
        return None, ""
    return row[0], heard_line(str(row[1])) if row[0] == "done" and row[1] else ""
