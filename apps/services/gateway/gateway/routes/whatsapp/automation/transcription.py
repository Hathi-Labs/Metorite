"""Automation · voice-note transcription — voice notes join the brain (W4.3).

Dealers live on WhatsApp voice notes; today they land as a bare ``[voice]`` with
empty ``body_text``, invisible to triage, intent, commitments, and search. This
downloads the audio (via the account's Cloud API provider), transcribes it
through the platform STT tier (``acb_stt`` → LiteLLM), writes the text onto
``wa_messages.transcript_text``, and — crucially — RESETS the classifier
watermarks so the transcript flows through the SAME deterministic brain as text:
a spoken "will send the AWB tomorrow" becomes a real waiting-on commitment.

Doctrines carried from the rest of the vertical:
* STT is a network call, so this runs on demand / on a schedule, NOT in the hot
  webhook path.
* sentinel-on-failure: a download or STT error marks the media 'failed' and
  returns None — never a fabricated transcript.
* idempotent + watermarked: ``wa_media.transcription_status`` gates the batch so
  a note is transcribed once; a redelivered webhook re-inserts 'pending' only if
  the row is new (``ON CONFLICT DO NOTHING``).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException
from gateway.routes.whatsapp import reauth
from gateway.routes.whatsapp.core import (
    _provider_for_account,
    _tenant_session,
    router,
)
from pydantic import BaseModel
from sqlalchemy import text
from whatsapp_ingestion.persist import is_transcribable
from whatsapp_ingestion.providers.base import MediaFetchError

_log = get_logger("gateway.whatsapp.transcription")

# Bound one scheduled pass — STT cost + latency guard, mirroring the group
# summarizer's per-pass cap.
_MAX_PER_PASS = 25
_MAX_AUDIO_BYTES = 16 * 1024 * 1024      # Meta caps voice at 16 MB; skip beyond.


def _filename_for(mime: str | None) -> str:
    """A filename with an extension the STT provider can sniff from the mime."""
    ext = "ogg"
    if mime and "/" in mime:
        ext = mime.split("/", 1)[1].split(";", 1)[0].strip() or "ogg"
        # WhatsApp voice is audio/ogg; codecs suffixes ('ogg; codecs=opus') are
        # stripped above. Normalize a couple of common aliases.
        ext = {"mpeg": "mp3", "x-wav": "wav", "wave": "wav"}.get(ext, ext)
    return f"voice.{ext}"


async def transcribe_message(
    db: Any, account_id: str, message_id: str, provider: Any,
    *, paid: list[str] | None = None,
) -> str | None:
    """Transcribe one voice/audio message and fold the text into the brain.

    Returns the transcript, or None when the message isn't transcribable, has no
    downloadable media, produced an empty transcript, or STT/download failed
    (sentinel — never fabricated). Writes ``transcript_text`` and resets the
    intent/commitment watermarks so the next classifier pass re-reads the note.
    Does NOT commit — the caller owns the transaction. It adds the message id to
    *paid* just before the speech-to-text call, so a caller that sees a fault
    knows if the note cost money.

    It raises in one case (WS-20 WA-C4a): Meta refuses the stored token of the
    number. The note then stays ``pending``, because nothing is wrong with it.
    The caller gives the error to ``reauth.note_refusal`` after its session
    closed.
    """
    row = (await db.execute(
        text("""SELECT m.kind, md.id AS media_id, md.wa_media_id, md.mime_type
                FROM wa_messages m
                JOIN wa_media md ON md.message_id = m.id
                WHERE m.id = :mid AND m.account_id = :aid
                ORDER BY md.created_at ASC
                LIMIT 1"""),
        {"mid": message_id, "aid": account_id},
    )).fetchone()
    if row is None or not row.wa_media_id:
        return None

    if not is_transcribable(row.kind, row.mime_type):
        await db.execute(
            text("UPDATE wa_media SET transcription_status = 'skipped' "
                 "WHERE id = :id"),
            {"id": str(row.media_id)},
        )
        return None

    try:
        content, mime = await provider.download_media(row.wa_media_id)
        if not content or len(content) > _MAX_AUDIO_BYTES:
            raise ValueError(f"audio unusable ({len(content or b'')} bytes)")
        from acb_stt import AudioInput, SttOptions, resolve_stt_provider
        stt = await resolve_stt_provider()
        if paid is not None:
            paid.append(message_id)
        result = await stt.transcribe(
            AudioInput(
                data=content,
                filename=_filename_for(mime or row.mime_type),
                mime=mime or row.mime_type or "audio/ogg",
            ),
            # Diarization is meaningless for a one-speaker voice note.
            SttOptions(diarize=False),
        )
        transcript = (result.text or "").strip()
    except Exception as exc:
        # Only the download reads Graph. An STT error is never a refusal.
        if isinstance(exc, MediaFetchError) and reauth.is_refusal(exc, provider):
            raise
        _log.warning("whatsapp.transcribe.failed",
                     message_id=message_id, error=str(exc)[:200])
        await db.execute(
            text("UPDATE wa_media SET transcription_status = 'failed' "
                 "WHERE id = :id"),
            {"id": str(row.media_id)},
        )
        return None

    # A successful-but-empty result is 'done' (nothing to add), not a failure.
    await db.execute(
        text("UPDATE wa_media SET transcription_status = 'done' WHERE id = :id"),
        {"id": str(row.media_id)},
    )
    if not transcript:
        return None

    # Fold the transcript into the message AND reset the classifier watermarks so
    # intent + commitment extraction re-run over it (they read an effective-text
    # that falls back to transcript_text).
    await db.execute(
        text("""UPDATE wa_messages
                SET transcript_text = :t,
                    rules_processed_at = NULL,
                    commitment_checked_at = NULL,
                    intent = NULL,
                    updated_at = now()
                WHERE id = :mid"""),
        {"t": transcript, "mid": message_id},
    )
    return transcript


async def _reclassify(db: Any, account_id: str) -> None:
    """Re-run the deterministic classifiers so fresh transcripts join triage."""
    from gateway.routes.whatsapp.automation.commitments import apply_commitments
    from gateway.routes.whatsapp.automation.intent import apply_intents
    await apply_intents(db, account_id)
    await apply_commitments(db, account_id)


async def _mark_note_failed(message_id: str) -> None:
    """Take one note out of the pending set, in its own session. Best effort: with
    the database down, the note stays pending and the next cycle tries it."""
    try:
        async with _tenant_session() as db:
            await db.execute(
                text("UPDATE wa_media SET transcription_status = 'failed' "
                     "WHERE message_id = :mid AND transcription_status = 'pending'"),
                {"mid": message_id},
            )
    except Exception as exc:
        _log.warning("whatsapp.transcribe.mark_failed",
                     message_id=message_id, error_type=type(exc).__name__)


async def transcribe_pending(account_id: str) -> int:
    """Transcribe up to ``_MAX_PER_PASS`` pending voice notes for an account,
    then re-run the classifiers once. A schedule/digest trigger, NOT the hot
    webhook path. Returns how many produced a transcript.

    The caller binds the org (``scheduler.run_enrichment_cycle``). Each note has
    its own session, so a fault in one note keeps the transcripts before it, and
    the notes after it still run (task 566 S3).

    🔴 Task 6836 slice 1b: before EACH note, the loop asks the Console if the
    organization of the owner may spend. Only a clear yes goes on. In each other
    case the pass stops before the download, and the notes stay ``pending`` for a
    later cycle. One question for the whole pass would let up to 25 notes spend
    after the organization closed.
    """
    from acb_common import job_member_scope
    from acb_stt import SttAccess, stt_access

    refused: MediaFetchError | None = None
    async with _tenant_session() as db:
        rows = (await db.execute(
            text("""SELECT m.id
                    FROM wa_media md
                    JOIN wa_messages m ON m.id = md.message_id
                    WHERE m.account_id = :aid
                      AND md.transcription_status = 'pending'
                    ORDER BY m.sent_at DESC NULLS LAST
                    LIMIT :lim"""),
            {"aid": account_id, "lim": _MAX_PER_PASS},
        )).fetchall()
        if not rows:
            return 0
        try:
            provider, _store, _acc = await _provider_for_account(db, account_id)
        except reauth.NumberNeedsReauth:
            # WS-20 WA-C4a: the notes wait, pending, for a new token.
            return 0
        # The payer comes from our own table, so the scope may bind them as proven.
        owner = (await db.execute(
            text("SELECT user_id FROM wa_accounts WHERE id = :aid"),
            {"aid": account_id},
        )).scalar()
    n = 0
    paid: list[str] = []
    for r in rows:
        note = str(r.id)
        # No session is open while the Console answers.
        with job_member_scope(owner, app="whatsapp", agent="whatsapp.automation"):
            access = await stt_access()
        if access is not SttAccess.OPEN:
            _log.info("whatsapp.transcribe_pending.held",
                      account_id=account_id, access=access.value)
            break
        try:
            async with _tenant_session() as db:
                done = await transcribe_message(
                    db, account_id, note, provider, paid=paid)
        except MediaFetchError as exc:
            refused = exc
            break
        except Exception as exc:
            # After the paid call, the note leaves the pending set, or each cycle
            # pays for it again. Before it, nothing is lost, so the note waits.
            _log.warning("whatsapp.transcribe.note_failed", message_id=note,
                         error_type=type(exc).__name__, paid=note in paid)
            if note in paid:
                await _mark_note_failed(note)
            continue
        if done:
            n += 1
    if n:
        async with _tenant_session() as db:
            await _reclassify(db, account_id)
    _log.info("whatsapp.transcribe_pending.done",
              account_id=account_id, transcribed=n, scanned=len(rows))
    if refused is not None:
        await reauth.note_refusal(refused, provider)
    return n


# ── route ─────────────────────────────────────────────────────────────────────

class TranscriptModel(BaseModel):
    message_id: str
    transcript_text: str


async def _assert_message_owned(db: Any, message_id: str, user_email: str) -> str:
    row = (await db.execute(
        text("""SELECT m.account_id FROM wa_messages m
                JOIN wa_accounts a ON a.id = m.account_id
                WHERE m.id = :mid AND a.user_id = :uid"""),
        {"mid": message_id, "uid": user_email},
    )).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Message not found")
    return str(row.account_id)


@router.post("/messages/{message_id}/transcribe", response_model=TranscriptModel)
async def transcribe_voice_note(
    message_id: str, user: UserContext = Depends(get_current_user),
):
    """Transcribe one voice note on demand and fold it into triage."""
    await _refuse_a_closed_org(message_id, user)
    used: list[Any] = []
    try:
        return await _transcribe_in_session(message_id, user, used)
    except MediaFetchError as exc:
        # WS-20 WA-C4a: Meta refused the stored token. The session rolled
        # back, so the note stays pending and the mark has its own commit.
        outcome = await reauth.note_refusal(exc, used[0] if used else None)
    if outcome == reauth.STALE:  # a new token came: the next try can work
        raise HTTPException(status_code=422, detail=_NO_TRANSCRIPT)
    raise HTTPException(status_code=409, detail=reauth.WORDS_CALL)


#: The 403 of an organization that the Console closed for AI, and the 503 of a
#: check that gave no answer. In both cases nothing was downloaded or paid.
WORDS_ORG_CLOSED = (
    "Your organization is suspended or closed, so the voice note was not transcribed. "
    "Ask an owner or an admin of your organization to contact support."
)
WORDS_NOT_CHECKED = (
    "The voice note was not transcribed. Try again in a few minutes. "
    "If this continues, ask an admin of your organization to contact support."
)


async def _refuse_a_closed_org(message_id: str, user: UserContext) -> None:
    """Task 6836: ask the Console before the download and the paid call.

    The owner check comes first, so the answer for a note of another member stays
    404. The member is the owner of the number in our own table, so the scope may
    bind them as proven. No session is open while the Console answers."""
    from acb_common import job_member_scope
    from acb_stt import SttAccess, stt_access

    owner = user.email or "anonymous"
    async with _tenant_session() as db:
        await _assert_message_owned(db, message_id, owner)
    with job_member_scope(owner, app="whatsapp", agent="whatsapp.automation"):
        access = await stt_access()
    if access is SttAccess.CLOSED:
        raise HTTPException(status_code=403, detail=WORDS_ORG_CLOSED)
    if access is not SttAccess.OPEN:
        raise HTTPException(status_code=503, detail=WORDS_NOT_CHECKED)


#: The 422 of a note that gave no text.
_NO_TRANSCRIPT = "No transcript — not a voice note, or transcription failed"


async def _transcribe_in_session(
    message_id: str, user: UserContext, used: list[Any],
) -> TranscriptModel:
    """The transcription in the one session of the request. It puts the
    driver in *used*, for the mark of a refused token."""
    async with _tenant_session() as db:
        account_id = await _assert_message_owned(
            db, message_id, user.email or "anonymous")
        provider, _store, _acc = await _provider_for_account(db, account_id)
        used.append(provider)
        transcript = await transcribe_message(db, account_id, message_id, provider)
        if transcript is None:
            # The 422 rolls back the sentinel 'failed'/'skipped' stamp too;
            # the scheduled pass re-attempts, exactly as the old
            # commit-only-on-success shape behaved.
            raise HTTPException(
                status_code=422, detail=_NO_TRANSCRIPT)
        await _reclassify(db, account_id)
        return TranscriptModel(message_id=message_id, transcript_text=transcript)
