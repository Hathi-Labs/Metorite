"""Task 566 S3: the WhatsApp enrichment loop works per organization (R8).

``scheduler.run_enrichment_cycle`` has no request, so nothing binds a tenant for
it. Each pass opened an unbound session. Under FORCE RLS, as the app role, that
session reads no row, so the loop did nothing for any customer. Now the loop
binds each org in turn, and each pass opens ``tenant_session``.

The suite runs the REAL cycle on the phase-4 promoted two-org catalog, as the
non-privileged app role. The model, the speech-to-text, the media download and
the embedder are fakes. Each fake records the bound tenant of its call.

Fences (R7): ``wa-enrich-own-org``, ``wa-enrich-keeps-done-work``. Mutations that
turn it red: the unbound session back in any of the four reads, the
``bind_tenant`` of the cycle removed, and one session around the whole pass.

Without the database every test here SKIPS. A skip is not a pass.
"""
from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import current_tenant
from gateway.routes.whatsapp import scheduler
from gateway.routes.whatsapp.automation import groups, transcription
from sqlalchemy import text
from whatsapp_ingestion import wa_embeddings

from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` is a fixture, used by name.
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, promoted  # noqa: F401
from tests.unit.test_wa_event_pipeline_r8 import _pnid, _seed_group_chat, _seed_member

pytestmark = _DB_GATE


def _message(p: Any, org: str, account: str, chat: str, *, kind: str = "text",
             body: str = "The price is 40 a piece.") -> str:
    with p.admin_engine.begin() as c:
        mid = str(c.execute(text(
            "INSERT INTO wa_messages (account_id, chat_id, wa_message_id, direction, sender, "
            "kind, body_text, sent_at, organization_id) VALUES (CAST(:a AS uuid), "
            "CAST(:c AS uuid), :w, 'in', '{\"name\": \"Asha\"}'::jsonb, :k, :b, now(), "
            "CAST(:o AS uuid)) RETURNING id"),
            {"a": account, "c": chat, "w": f"wamid.{uuid.uuid4().hex}", "k": kind,
             "b": body, "o": org}).scalar_one())
        if kind == "voice":
            c.execute(text(
                "INSERT INTO wa_media (message_id, wa_media_id, mime_type, "
                "transcription_status, organization_id) VALUES (CAST(:m AS uuid), :w, "
                "'audio/ogg', 'pending', CAST(:o AS uuid))"),
                {"m": mid, "w": uuid.uuid4().hex, "o": org})
    return mid


def _rows(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return c.execute(text(sql), params).all()


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    p = promoted
    calls: list[tuple[str, str | None]] = []

    async def _llm(**kw: Any) -> Any:
        calls.append(("llm", current_tenant()))
        body = json.dumps({"summary": f"Talk in {current_tenant()}", "sentiment": "neutral",
                           "mentions_you": False, "key_points": []})
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=body))]), "m"

    class _Provider:
        async def download_media(self, _media_id: str) -> tuple[bytes, str]:
            calls.append(("media", current_tenant()))
            return b"ogg", "audio/ogg"

    async def _provider(_db: Any, _account: str) -> Any:
        return _Provider(), None, None

    class _Stt:
        async def transcribe(self, *_a: Any) -> Any:
            calls.append(("stt", current_tenant()))
            return SimpleNamespace(text=f"voice of {current_tenant()}")

    async def _stt() -> Any:
        return _Stt()

    async def _embed(texts: list[str]) -> list[list[float]]:
        calls.append(("embed", current_tenant()))
        return [[0.1] * 1536 for _ in texts]

    monkeypatch.setattr("acb_llm.context.acompletion_with_fallback", _llm)
    monkeypatch.setattr(transcription, "_provider_for_account", _provider)
    monkeypatch.setattr("acb_stt.resolve_stt_provider", _stt)
    monkeypatch.setattr(wa_embeddings, "_embed_batch", _embed)
    monkeypatch.setattr(get_settings(), "whatsapp_semantic_search_enabled", True, raising=False)
    # One account in each org, with a group and a voice note.
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM wa_accounts"))
    acc = {}
    for org in (p.org_a, p.org_b):
        account = _seed_member(p.admin_engine, org=org, pnid=_pnid(), user=f"m@{org[:8]}.test")
        chat = _seed_group_chat(p.admin_engine, org=org, account_id=account)
        _message(p, org, account, chat)
        acc[org] = SimpleNamespace(
            id=account, chat=chat, voice=_message(p, org, account, chat, kind="voice", body=""))
    return SimpleNamespace(p=p, acc=acc, calls=calls)


async def _cycle(world: Any) -> dict[str, int]:
    url = world.p.app_url.render_as_string(hide_password=False)
    async with tenant_engine_scope(url):
        return await scheduler.run_enrichment_cycle()


async def test_each_org_gets_its_own_work_in_its_own_tenant(world) -> None:
    out = await _cycle(world)
    assert out == {"accounts": 2, "summarized": 2, "transcribed": 2, "embedded": 4}
    for org, acc in world.acc.items():
        [summary] = _rows(world.p, "SELECT summary, organization_id::text AS org FROM "
                          "wa_group_summaries WHERE account_id = CAST(:a AS uuid)", a=acc.id)
        assert (summary.summary, summary.org) == (f"Talk in {org}", org)
        [note] = _rows(world.p, "SELECT m.transcript_text AS words, md.transcription_status AS state "
                       "FROM wa_messages m JOIN wa_media md ON md.message_id = m.id "
                       "WHERE m.id = CAST(:m AS uuid)", m=acc.voice)
        assert (note.words, note.state) == (f"voice of {org}", "done")
        embedded = _rows(world.p, "SELECT DISTINCT organization_id::text AS org FROM "
                         "wa_message_embeddings WHERE account_id = CAST(:a AS uuid)", a=acc.id)
        assert [r.org for r in embedded] == [org]
    # Each outside call ran with a tenant, and each org got the same calls.
    by_org = {org: sorted(k for k, t in world.calls if t == org) for org in world.acc}
    assert by_org[world.p.org_a] == by_org[world.p.org_b] == ["embed", "llm", "media", "stt"]
    assert len(world.calls) == 8
    assert current_tenant() is None


async def test_a_second_cycle_has_nothing_left_to_do(world) -> None:
    await _cycle(world)
    world.calls.clear()
    out = await _cycle(world)
    assert (out["accounts"], out["transcribed"], out["embedded"]) == (2, 0, 0)
    assert ("stt", world.p.org_a) not in world.calls


async def test_a_fault_in_one_group_keeps_the_summaries_before_it(world, monkeypatch) -> None:
    """Each group commits on its own. One session around the pass would lose both."""
    acc = world.acc[world.p.org_a]
    second = _seed_group_chat(world.p.admin_engine, org=world.p.org_a, account_id=acc.id)
    _message(world.p, world.p.org_a, acc.id, second)
    real, done = groups.summarize_group, []

    async def _fails_on_the_second(db: Any, account: str, chat: str) -> Any:
        if account == acc.id and done:
            raise RuntimeError("the database went away")
        done.append(chat) if account == acc.id else None
        return await real(db, account, chat)

    monkeypatch.setattr(groups, "summarize_group", _fails_on_the_second)
    out = await _cycle(world)
    kept = _rows(world.p, "SELECT chat_id::text AS c FROM wa_group_summaries "
                 "WHERE account_id = CAST(:a AS uuid)", a=acc.id)
    assert [r.c for r in kept] == done
    # The other org and the other passes go on.
    assert out["summarized"] == 1 and out["transcribed"] == 2
