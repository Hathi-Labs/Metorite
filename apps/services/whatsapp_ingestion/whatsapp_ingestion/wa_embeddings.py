"""WhatsApp semantic search (W10) — embed messages for hybrid vector ranking.

Mirrors ``email_ingestion.email_embeddings``: a BOUNDED batch of not-yet-embedded
messages is embedded through the one embed door (``gateway.kb_index.embed``,
KG-2, so no vendor call happens here) and stored
in ``wa_message_embeddings`` (migration 111). The ``/whatsapp/search`` hybrid path
then blends cosine similarity with the full-text rank.

The embedded text is the message BODY + its voice-note TRANSCRIPT, so a spoken
message is findable by meaning. Gated by ``whatsapp_semantic_search_enabled``:
when off this is a no-op and search stays pure lexical. ``content_hash`` skips
re-embedding a message whose text hasn't changed since last time.

⚠️ Nothing calls ``embed_pending_messages`` since task 6787 deleted the background
job (2026-12-30). So a search finds words only, until a job of its own fills the table.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from sqlalchemy import text

logger = logging.getLogger(__name__)

# Messages embedded per sweep tick — bounded so the embedding calls never
# dominate a cycle; the backlog drains over successive ticks.
DEFAULT_BATCH = 32

# WhatsApp messages are short; a hard char cap keeps each request small + cheap.
_MAX_EMBED_CHARS = 4000


def _embed_text(body: str | None, transcript: str | None) -> str:
    """The text we embed for a message: body + voice-note transcript. Capped +
    stripped. Kept in one place so it can't drift from the content_hash source."""
    return (f"{(body or '').strip()}\n\n{(transcript or '').strip()}"
            ).strip()[:_MAX_EMBED_CHARS]


def _hash_source(body: str | None, transcript: str | None) -> str:
    """The EXACT text whose sha256 is stored as content_hash.

    MUST be byte-identical to the SQL candidate predicate in
    ``embed_pending_messages`` — the SQL coalesces the RAW, UNstripped columns:

        coalesce(body_text, '') || E'\\n\\n' || coalesce(transcript_text, '')

    so we mirror that here (uncapped, unstripped). Stripping here would make most
    messages hash differently on the two sides and thrash forever. The embedded
    text (``_embed_text``) is a separate capped+stripped string; only the *hash
    source* must agree with SQL.
    """
    return f"{body or ''}\n\n{transcript or ''}"


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8", "replace")).hexdigest()


async def _embed_batch(texts: list[str]) -> list[list[float] | None] | None:
    """Embed a batch through the one embed door (``gateway.kb_index.embed``,
    KG-2). Returns one vector or ``None`` per input, or None when no text got a
    vector (the caller skips this tick, and never fails the sweep)."""
    try:
        from gateway.kb_index.embed import embed

        vectors = await embed(texts)
    except Exception as exc:
        logger.warning("wa_embed.batch_failed err=%s", type(exc).__name__)
        return None
    if len(vectors) != len(texts) or not any(v is not None for v in vectors):
        logger.warning("wa_embed.batch_failed err=no_vector")
        return None
    return vectors


async def embed_query(query: str) -> list[float] | None:
    """Embed a single search query, for the hybrid path. Returns the vector, or
    None when semantic search is off or the embed fails (caller falls back to
    pure lexical)."""
    from acb_common.settings import get_settings
    settings = get_settings()
    if not settings.whatsapp_semantic_search_enabled or not query.strip():
        return None
    vecs = await _embed_batch([query.strip()[:_MAX_EMBED_CHARS]])
    return vecs[0] if vecs else None


async def embed_pending_messages(
    db: Any, account_id: str, *, batch: int = DEFAULT_BATCH,
) -> int:
    """Embed up to ``batch`` of the account's messages that have no embedding yet
    (or whose text changed since last embed). Returns how many were embedded.
    No-op + returns 0 when semantic search is disabled. Commits its own writes so
    progress survives a later failure."""
    from acb_common.settings import get_settings
    settings = get_settings()
    if not settings.whatsapp_semantic_search_enabled:
        return 0

    # Candidates: messages with body OR transcript text, but no current embedding
    # (or a stale content_hash because the text changed — e.g. a voice note was
    # transcribed after it first landed).
    rows = (await db.execute(text(
        r"""SELECT m.id, m.body_text, m.transcript_text
              FROM wa_messages m
              LEFT JOIN wa_message_embeddings e ON e.message_id = m.id
             WHERE m.account_id = :aid
               AND (coalesce(m.body_text,'') <> ''
                    OR coalesce(m.transcript_text,'') <> '')
               AND (e.message_id IS NULL
                    OR e.content_hash <> encode(
                         sha256(convert_to(
                             coalesce(m.body_text,'') || E'\n\n'
                             || coalesce(m.transcript_text,''), 'UTF8')), 'hex'))
             ORDER BY m.sent_at DESC NULLS LAST
             LIMIT :lim"""),
        {"aid": account_id, "lim": batch},
    )).fetchall()
    if not rows:
        return 0

    hashes = [_content_hash(_hash_source(r.body_text, r.transcript_text))
              for r in rows]
    texts = [_embed_text(r.body_text, r.transcript_text) for r in rows]
    # H-152: a background job binds the member who owns the account, or the
    # Router refuses the call. ``app="whatsapp"`` makes the usage rows
    # separable. The read rides the session of the caller.
    from acb_common import job_member_scope
    from gateway.kb_index.embed import EMBED_MODEL

    owner = (await db.execute(
        text("SELECT user_id FROM wa_accounts WHERE id = :aid"),
        {"aid": account_id},
    )).scalar()
    with job_member_scope(str(owner) if owner else None, app="whatsapp",
                          agent="whatsapp.automation"):
        vectors = await _embed_batch(texts)
    if vectors is None:
        return 0

    embedded = 0
    # lengths are guaranteed equal above (hashes from rows, vectors len-checked).
    for r, vec, h in zip(rows, vectors, hashes, strict=True):
        if vec is None:
            continue  # this text got no vector; the next tick tries it again
        vec_literal = "[" + ",".join(f"{x:.7f}" for x in vec) + "]"
        await db.execute(text(
            """INSERT INTO wa_message_embeddings
                   (message_id, account_id, embedding, model, content_hash)
               VALUES (:mid, :aid, CAST(:emb AS vector), :model, :hash)
               ON CONFLICT (message_id) DO UPDATE
                   SET embedding = EXCLUDED.embedding,
                       model = EXCLUDED.model,
                       content_hash = EXCLUDED.content_hash,
                       updated_at = now()"""),
            {"mid": str(r.id), "aid": account_id, "emb": vec_literal,
             "model": EMBED_MODEL, "hash": h},
        )
        embedded += 1

    if embedded:
        await db.commit()
        logger.info("wa_embed.done account=%s embedded=%d", account_id, embedded)
    return embedded
