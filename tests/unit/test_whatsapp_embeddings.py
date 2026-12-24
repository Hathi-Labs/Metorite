"""Unit tests for WhatsApp semantic search (W10) — the pure embed-text / hash
helpers + the disabled-by-default query gate. The vector SQL (hybrid rank, the
byte-for-byte content_hash match) is exercised against real Postgres in the
migration smoke."""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

from whatsapp_ingestion.wa_embeddings import (
    _content_hash,
    _embed_text,
    _hash_source,
    embed_query,
)


def test_embed_text_combines_body_and_transcript() -> None:
    out = _embed_text("Order status?", "kal AWB bhej dunga")
    assert "Order status?" in out
    assert "kal AWB bhej dunga" in out


def test_embed_text_is_bounded_and_stripped() -> None:
    out = _embed_text("  hi  ", None)
    assert out == "hi"                        # stripped, no dangling transcript
    big = _embed_text("x" * 9000, "y" * 9000)
    assert len(big) <= 4000                   # capped


def test_hash_source_matches_sql_coalesce_form() -> None:
    # MUST mirror: coalesce(body,'') || E'\n\n' || coalesce(transcript,'')
    # raw + unstripped, or the sweep re-embeds forever.
    assert _hash_source("a", "b") == "a\n\nb"
    assert _hash_source(None, None) == "\n\n"
    assert _hash_source("only body", None) == "only body\n\n"


def test_content_hash_is_sha256_hex() -> None:
    src = "a\n\nb"
    assert _content_hash(src) == hashlib.sha256(src.encode("utf-8")).hexdigest()


async def test_embed_query_none_when_disabled() -> None:
    # whatsapp_semantic_search_enabled defaults False → no network, returns None
    # so the search route falls back to pure lexical.
    assert await embed_query("anything") is None


async def test_embed_query_none_on_blank() -> None:
    assert await embed_query("   ") is None


def test_search_route_still_registered() -> None:
    from gateway.routes.whatsapp import router
    paths = {r.path for r in router.routes}
    assert "/whatsapp/search" in paths


class _Rows:
    def __init__(self, rows=(), value=None) -> None:
        self._rows, self._value = list(rows), value

    def fetchall(self):
        return self._rows

    def scalar(self):
        return self._value


async def test_pending_messages_embed_at_the_door_as_the_account_owner(monkeypatch) -> None:
    """KG-2: the sweep asks the one embed door, as the member who owns the
    number (H-152), and it writes only the texts that got a vector."""
    import structlog
    from acb_common import get_settings
    from gateway.kb_index import embed as door
    from whatsapp_ingestion import wa_embeddings

    monkeypatch.setattr(get_settings(), "whatsapp_semantic_search_enabled", True,
                        raising=False)
    seen: dict = {}

    async def fake_embed(texts, **_kw):
        seen["texts"] = texts
        seen["ctx"] = structlog.contextvars.get_contextvars()
        return [[0.5] * 1536, None]

    monkeypatch.setattr(door, "embed", fake_embed)
    rows = [SimpleNamespace(id=f"m{i}", body_text=f"hello {i}", transcript_text=None)
            for i in (1, 2)]
    writes: list[dict] = []

    async def execute(stmt, params=None):
        sql = str(stmt)
        if "INSERT INTO wa_message_embeddings" in sql:
            writes.append(params)
            return _Rows()
        if "SELECT user_id FROM wa_accounts" in sql:
            return _Rows(value="owner@kg2.test")
        return _Rows(rows)

    db = SimpleNamespace(execute=execute, commit=AsyncMock())
    assert await wa_embeddings.embed_pending_messages(db, "acct") == 1
    assert [w["mid"] for w in writes] == ["m1"]
    assert writes[0]["model"] == door.EMBED_MODEL
    assert seen["ctx"]["user"] == "owner@kg2.test"
    assert seen["ctx"]["member_verified"]
