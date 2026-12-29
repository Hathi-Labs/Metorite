"""Live transcription — mint a short-lived streaming token for the browser.

Live captions stream over a WebSocket. To keep the gateway out of the audio path
(spec §7 D7: "gateway stays SSE-only; it mints tokens, the WS terminates
elsewhere"), the browser connects to the STT provider directly — but with an
EPHEMERAL, short-lived token minted here from the long-lived API key, never the
real key. The authoritative transcript is still the batch re-pass on stop; live
is a fast draft.

Two providers, chosen automatically:

- **AssemblyAI** (preferred): diarizes on the live stream too, handles Hindi/
  English code-switching, and is the cheaper of the two per hour. Token:
  ``GET /v3/token`` on the streaming host, authed with the raw API key.
- **Deepgram** (fallback): mints a usage-scoped ephemeral key via its
  key-management API — which means the master key needs that scope.

Selection follows the configured STT tier when it names a provider we can stream
(so "everything via AssemblyAI" needs no second setting), otherwise it falls back
to whichever key is present. The response tells the browser which protocol to
speak, so adding a provider later doesn't change the endpoint's shape.

Everything is best-effort and gated: with no usable key this returns 503 and the
recorder silently falls back to chunked-upload → batch — live captions just don't
appear. Spec: note_taker_app.md §5.2 / §6 (live captions).
"""

from __future__ import annotations

import os
import uuid

import httpx
from acb_auth import UserContext, get_current_user
from fastapi import Depends, Header, HTTPException
from gateway.routes.notes.core import (
    _get_db,
    _log,
    _tenant_session,
    load_owned_meeting,
    router,
)
from pydantic import BaseModel
from sqlalchemy import text

_DG_API = "https://api.deepgram.com/v1"
_AAI_STREAM = "https://streaming.assemblyai.com/v3"
_TOKEN_TTL_S = 60  # short — the browser refreshes if a recording runs long


async def _stt_keys() -> tuple[str, str]:
    """``(assemblyai, deepgram)`` keys for one live token.

    D58.2 (task 625). The key store seam decides (``key_store.provider_key``).
    With BYOK off (the default) both are the operator's PLATFORM keys from the
    env, as before task 625. With BYOK on, the stored key of the bound
    organization wins, and the platform key answers when it holds none. The
    browser route binds the member's org (``get_current_user``). The bot route
    binds none, so with BYOK on the store answers the sole organization's key,
    or nothing once a second one exists. Never another organization's key.
    """
    from acb_llm.key_store import caller_provider_key

    return await caller_provider_key("assemblyai"), await caller_provider_key("deepgram")


def _configured_stt_model() -> str:
    """The concrete model behind the ``tier-stt`` alias ('' if unresolvable)."""
    try:
        from acb_llm.context import resolve_underlying_model

        return (resolve_underlying_model("tier-stt") or "").lower()
    except Exception:
        return ""


def choose_provider(model: str, has_aai: bool, has_dg: bool) -> str | None:
    """Which provider should serve live captions (pure, so it's testable).

    Follow the configured STT tier when that provider can stream and is keyed —
    so picking an AssemblyAI model for batch gets you AssemblyAI live too, with
    no second setting. Otherwise use whichever key exists, preferring AssemblyAI
    (cheaper, and it diarizes live). ``None`` → live isn't available.
    """
    if model.startswith("assemblyai/") and has_aai:
        return "assemblyai"
    if model.startswith("deepgram/") and has_dg:
        return "deepgram"
    if has_aai:
        return "assemblyai"
    if has_dg:
        return "deepgram"
    return None


def _live_model(provider: str) -> str:
    """The streaming model id the browser should request."""
    if provider == "assemblyai":
        # AssemblyAI's streaming models are a SEPARATE family from the batch
        # ones — the valid ids are `universal-streaming-english`,
        # `universal-streaming-multilingual` and `u3-rt-pro`. A batch id like
        # "universal-2" is not a streaming model at all, so picking it in
        # Settings -> Models never affected live transcription.
        #
        # Default to u3-rt-pro (Universal-3 Pro Streaming) because it is the
        # model that supports live speaker diarization; the plain
        # english-streaming model does not, and the symptom is a working
        # transcript with every voice merged into one speaker rather than an
        # error. Override per-deployment if the cost tradeoff isn't worth it —
        # live captions still work on the others, just without speakers.
        return os.environ.get("ASSEMBLYAI_LIVE_MODEL", "u3-rt-pro").strip()
    resolved = _configured_stt_model()
    if resolved.startswith("deepgram/"):
        return resolved.split("/", 1)[1]
    # Whisper can't stream, so live always uses a Deepgram model regardless of
    # what the batch tier is set to.
    return "nova-3"


class LiveToken(BaseModel):
    provider: str       # 'assemblyai' | 'deepgram' — which protocol to speak
    token: str          # ephemeral credential (never the master key)
    model: str          # provider model id ('' → provider default)
    expires_in: int     # seconds


async def _mint_assemblyai_token(api_key: str) -> str:
    """Short-lived AssemblyAI streaming token. The API key goes in a raw
    ``authorization`` header (NOT ``Bearer``)."""
    async with httpx.AsyncClient(timeout=8.0) as client:
        r = await client.get(
            f"{_AAI_STREAM}/token",
            params={"expires_in_seconds": _TOKEN_TTL_S},
            headers={"authorization": api_key},
        )
        r.raise_for_status()
        data = r.json()
        token = data.get("token") or data.get("access_token")
        if not token:
            raise RuntimeError("AssemblyAI returned no token")
        return str(token)


async def _mint_ephemeral_key(api_key: str) -> str:
    """Create a ~1-minute usage-scoped Deepgram key from the master key.

    Deepgram keys are project-scoped, so we discover the project first (or use
    DEEPGRAM_PROJECT_ID). Requires the master key to have key-management scope;
    if it doesn't, Deepgram returns 401/403 and we surface a 503.
    """
    headers = {"Authorization": f"Token {api_key}"}
    async with httpx.AsyncClient(timeout=8.0, headers=headers) as client:
        project_id = os.environ.get("DEEPGRAM_PROJECT_ID", "").strip()
        if not project_id:
            r = await client.get(f"{_DG_API}/projects")
            r.raise_for_status()
            projects = r.json().get("projects", [])
            if not projects:
                raise RuntimeError("Deepgram account has no projects")
            project_id = projects[0]["project_id"]

        r = await client.post(
            f"{_DG_API}/projects/{project_id}/keys",
            json={
                "comment": "metorite-notes-live (ephemeral)",
                "scopes": ["usage:write"],
                "time_to_live_in_seconds": _TOKEN_TTL_S,
            },
        )
        r.raise_for_status()
        key = r.json().get("key")
        if not key:
            raise RuntimeError("Deepgram returned no key")
        return str(key)


async def _issue_live_token() -> LiveToken:
    """Mint streaming credentials for whichever provider is configured.

    Shared by the browser recorder and the meeting-bot worker so both get live
    captions from the same key you set in Settings -> Models. The worker can't
    read that key (it runs in its own container), and shipping the master key
    into the container would be both a duplicate source of truth and a wider
    blast radius — so it asks for a short-lived token instead."""
    aai, dg = await _stt_keys()
    provider = choose_provider(_configured_stt_model(), bool(aai), bool(dg))
    if provider is None:
        raise HTTPException(
            status_code=503,
            detail="Live captions need a streaming speech-to-text key — add an "
            "AssemblyAI (recommended) or Deepgram key in Settings → Models. "
            "Recording still works without it.",
        )
    try:
        token = (
            await _mint_assemblyai_token(aai)
            if provider == "assemblyai"
            else await _mint_ephemeral_key(dg)
        )
    except Exception as exc:
        _log.warning(
            "notes.live_token_failed", provider=provider, error=str(exc)[:200]
        )
        hint = (
            "the AssemblyAI key may be invalid"
            if provider == "assemblyai"
            else "the Deepgram key may lack key-management scope"
        )
        raise HTTPException(
            status_code=503,
            detail=f"Could not start live captions ({hint}). Recording continues "
            "without them.",
        ) from exc
    model = _live_model(provider)
    _log.info("notes.live_token_minted", provider=provider, model=model or "default")
    return LiveToken(
        provider=provider, token=token, model=model, expires_in=_TOKEN_TTL_S
    )


_LIVE_COPILOT_SQL = (
    "SELECT copilot_enabled FROM live_session "
    "WHERE meeting_id = CAST(:m AS UUID) AND status = 'live' "
    "ORDER BY started_at DESC LIMIT 1"
)


async def live_wanted(meeting_id: str, db) -> tuple[bool, str]:
    """Should this meeting be streaming right now, and why/why not.

    Streaming ASR is billed per minute for the whole meeting; the archival
    recording produces the same transcript afterwards at batch prices. So with
    nothing reading the stream in real time, it is pure spend. Never raises —
    if we can't tell, allow it, because breaking live captions is worse than an
    unexpected bill on one meeting.

    Both routes pass a tenant-bound session ``db``. The member route binds
    the tenant of the member (task 3966). The bot-token route binds the
    tenant of the meeting, which ``_meeting_org`` resolves (task 4126)."""
    try:
        from gateway.routes.notes.settings import (
            load_for_meeting,
            wants_live_transcription,
        )
        from sqlalchemy import text as _text

        settings = (await load_for_meeting(meeting_id, db))[0]
        row = (
            await db.execute(_text(_LIVE_COPILOT_SQL), {"m": meeting_id})
        ).fetchone()
        copilot_on = bool(row.copilot_enabled) if row is not None else False
        if wants_live_transcription(settings.live_transcription, copilot_on):
            return True, "wanted"
        return False, (
            "the copilot is off for this meeting — recording continues and the "
            "transcript is written when it ends"
            if settings.live_transcription == "auto"
            else "live transcription is switched off in Note Taker settings"
        )
    except Exception as exc:
        _log.warning("notes.live_wanted_failed", error=str(exc)[:200])
        return True, "unknown"


class LiveWanted(BaseModel):
    wanted: bool
    reason: str


#: The tenant of one meeting, through the SECURITY DEFINER resolver of the
#: task 4126 migration. Only ``acb_app`` may run it.
_MEETING_ORG_SQL = (
    "SELECT organization_id FROM public.notes_meeting_org(CAST(:m AS uuid))"
)

#: Who pays for the captions of a bot meeting (task 6836). An old meeting with no
#: owner takes the member who sent the bot, as its recording does.
_BOT_PAYER_SQL = (
    "SELECT COALESCE(NULLIF(btrim(m.owner_email), ''), "
    "(SELECT b.requested_by FROM meeting_bot b WHERE b.meeting_id = m.id "
    "ORDER BY b.created_at DESC LIMIT 1)) "
    "FROM meeting m WHERE m.id = CAST(:m AS uuid)"
)

#: The D-1 answer of task 4126: an id that does not resolve streams.
_UNKNOWN = (True, "unknown")


def _canonical_meeting_id(meeting_id: str) -> str | None:
    """The id in the one form that Postgres reads, or None for a non-UUID."""
    try:
        return str(uuid.UUID(meeting_id))
    except (ValueError, TypeError, AttributeError):
        return None


async def _meeting_org(meeting_id: str) -> str | None:
    """Which tenant owns this meeting (task 4126).

    Tenant DISCOVERY, so the read cannot run bound: the organization is its
    answer. It runs on an unbound session and reads only through the SECURITY
    DEFINER ``notes_meeting_org``, which sees through FORCE RLS and returns the
    ``organization_id`` of the meeting and nothing else.

    Returns ``None`` when no meeting has the id, when the row has no tenant,
    or when the function cannot see through RLS (it then returns no row and
    warns in the Postgres log). The caller passes a canonical UUID."""
    db = await _get_db()
    try:
        rows = (
            await db.execute(text(_MEETING_ORG_SQL), {"m": meeting_id})
        ).fetchall()
    finally:
        await db.close()
    if len(rows) != 1 or rows[0].organization_id is None:
        return None
    return str(rows[0].organization_id)


async def job_meeting_org(meeting_id: str, job: str) -> str | None:
    """The org that a background job of this meeting binds, or None (task 4778).

    A spawned notes job (``run_transcription``, ``generate_notes``, the bot
    poller) calls this at its entry, then ``bind_tenant`` the answer and
    ``release_tenant`` in ``finally``, as ``routes/github/webhook.py`` does.
    The org comes from ``_meeting_org`` and never from request input (R5).

    Fail closed, and never raise. It answers None, and logs, when:

    * the meeting does not resolve (no row, a non-UUID id, a definer that
      cannot see, or the database is down). The job then writes nothing.
    * a tenant is already bound and it is not the meeting's org. A job never
      acts in one tenant on the meeting of another.
    """
    from acb_common.db import current_tenant

    mid = _canonical_meeting_id(str(meeting_id or ""))
    org: str | None = None
    if mid is not None:
        try:
            org = await _meeting_org(mid)
        except Exception as exc:  # the database is down: write nothing
            _log.warning("notes.job_org_lookup_failed", job=job,
                         error=str(exc)[:200])
            org = None
    if org is None:
        _log.warning("notes.job_org_unresolved", job=job,
                     meeting_id=str(meeting_id)[:64])
        return None
    ambient = current_tenant()
    if ambient and str(ambient) != org:
        _log.warning("notes.job_org_mismatch", job=job,
                     meeting_id=str(meeting_id)[:64])
        return None
    return org


@router.get("/meetings/{meeting_id}/live/wanted", response_model=LiveWanted)
async def read_live_wanted(
    meeting_id: str,
    authorization: str | None = Header(default=None),
) -> LiveWanted:
    """Should the meeting-bot worker stream this meeting. One boolean and one
    sentence, behind the bot token (task 4126).

    The route is in ``main.PUBLIC_ROUTES`` and in ``core.router``'s
    ``exempt`` list, as its two siblings are. ``_check_bot_auth`` is the one
    check, and it runs first. The worker has no member, so the route finds
    the tenant of the meeting through ``_meeting_org``, then reads the setting
    of the owner in ``tenant_session(org)``. The org id never leaves the
    gateway: the body is ``{wanted, reason}`` only.

    A non-UUID id, an id that no meeting holds, and a failed read all give
    the D-1 answer ``(True, "unknown")``, never a 500. The worker then keeps
    streaming, because losing captions is worse than one meeting's spend.

    A closed organization gets ``false`` (task 6836), dark behind
    ``STT_LIFECYCLE_ORGS``. The question runs after the session closes, and only
    when the setting wants captions. ``bot_live_token`` does not ask: the worker
    asks here first, and a failed question still streams (§6A.10d).

    **Not member-owner-scoped** (N1, 2026-08-04). The caller is a machine
    with ``MEETING_BOT_TOKEN`` and no member identity. An owner predicate
    would need an owner it does not have."""
    from gateway.routes.notes.live_transcript import _check_bot_auth
    from gateway.routes.notes.stt_gate import (
        WORDS_NO_CAPTIONS,
        closed_for_the_bot,
        lifecycle_gate_on,
    )

    _check_bot_auth(authorization)
    mid = _canonical_meeting_id(meeting_id)
    wanted, reason = _UNKNOWN
    if mid is not None:
        try:
            org = await _meeting_org(mid)
            if org is not None:
                payer = None
                async with _tenant_session(org) as db:
                    wanted, reason = await live_wanted(mid, db)
                    if wanted and lifecycle_gate_on(org):
                        payer = (await db.execute(
                            text(_BOT_PAYER_SQL), {"m": mid})).scalar()
                if payer and await closed_for_the_bot(org, payer):
                    wanted, reason = False, WORDS_NO_CAPTIONS
        except Exception as exc:
            _log.warning("notes.live_wanted_resolve_failed", error=str(exc)[:200])
            wanted, reason = _UNKNOWN
    return LiveWanted(wanted=wanted, reason=reason)


@router.post("/stt/live-token", response_model=LiveToken)
async def live_token(
    meeting_id: str | None = None,
    user: UserContext = Depends(get_current_user),
) -> LiveToken:
    """Streaming credentials for the browser recorder (user-authenticated).

    With a meeting_id, refuses when nothing is listening — the recorder then
    falls back to record-only, which is exactly the same end result minus the
    per-minute bill.

    The meeting_id is caller-supplied and reads per-meeting state, so it is
    owner-scoped: without the check the 409 reason distinguished "that
    meeting's copilot is off" from "that meeting is live", which is a
    presence oracle over a colleague's calendar. The parameter stays optional
    — a token minted with no meeting names nothing to scope."""
    if meeting_id:
        async with _tenant_session() as db:
            await load_owned_meeting(
                db, meeting_id, user.email, columns="m.id"
            )
            wanted, reason = await live_wanted(meeting_id, db)
        if not wanted:
            raise HTTPException(status_code=409, detail=reason)
    # Task 6836: after the owner check, and with no open session.
    from acb_common.db import current_tenant
    from gateway.routes.notes.stt_gate import refuse_closed_captions

    await refuse_closed_captions(current_tenant(), user.email)
    return await _issue_live_token()


@router.post("/stt/bot-live-token", response_model=LiveToken)
async def bot_live_token(
    authorization: str | None = Header(default=None),
) -> LiveToken:
    """The same credentials for the meeting-bot worker (machine-authenticated).

    Separate endpoint rather than a shared one because the callers authenticate
    differently — a browser has a user session, the worker has the shared bot
    token — and a re-fetchable endpoint (rather than a token handed over at
    join time) is what lets a worker reconnect mid-meeting: these tokens live
    about a minute, meetings run hours."""
    from gateway.routes.notes.live_transcript import _check_bot_auth

    _check_bot_auth(authorization)
    return await _issue_live_token()
