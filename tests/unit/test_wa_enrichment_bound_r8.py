"""Task 566 S3: the WhatsApp enrichment loop works per organization (R8).

``scheduler.run_enrichment_cycle`` has no request, so nothing binds a tenant for
it. Each pass opened an unbound session. Under FORCE RLS, as the app role, that
session reads no row, so the loop did nothing for any customer. Now the loop
binds each org in turn, and each pass opens ``tenant_session``.

The suite runs the REAL cycle on the phase-4 promoted two-org catalog, as the
non-privileged app role. The model, the speech-to-text, the media download and
the embedder are fakes. Each fake records the bound tenant of its call.

Fences (R7): ``wa-enrich-own-org``, ``wa-enrich-keeps-done-work``,
``wa-enrich-owner-pays``, ``wa-enrich-pays-once``, ``wa-enrich-closed-org``
(task 6836 slice 1b, ``customer_console.md`` §6A.10d). Mutations that turn it red: the
unbound session back in a read, the ``bind_tenant`` of the cycle removed, one
session around a whole pass, a batch that stops at the first fault, the owner check removed, the wait after a paid call
with no summary removed, ``last_message_at`` back in the staleness rule, the
question to the Console removed, and one question for the whole pass.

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


def _join(p: Any, email: str, org: str, status: str = "active") -> None:
    """A member of *org*, in the rows that ``my_day_loop.departed`` reads."""
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', :s, CAST(:o AS uuid)) ON CONFLICT DO NOTHING"),
            {"e": email, "s": status, "o": org})
        c.execute(text("UPDATE app_user SET status = :s WHERE email = :e AND "
                       "organization_id = CAST(:o AS uuid)"), {"e": email, "s": status, "o": org})
        uid = c.execute(text(
            "INSERT INTO user_identity (email, display_name) VALUES (:e, :e) ON CONFLICT "
            "(lower(email)) DO UPDATE SET updated_at = now() RETURNING id::text"),
            {"e": email}).scalar()
        c.execute(text(
            "INSERT INTO org_membership (organization_id, user_id, status, joined_at) VALUES "
            "(CAST(:o AS uuid), CAST(:u AS uuid), :s, now()) ON CONFLICT (organization_id, "
            "user_id) DO UPDATE SET status = EXCLUDED.status"), {"o": org, "u": uid, "s": status})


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

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setattr(groups, "_NO_SUMMARY_UNTIL", {})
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
        owner = f"m-{uuid.uuid4().hex[:8]}@{org[:8]}.test"
        _join(p, owner, org)
        account = _seed_member(p.admin_engine, org=org, pnid=_pnid(), user=owner)
        chat = _seed_group_chat(p.admin_engine, org=org, account_id=account)
        _message(p, org, account, chat)
        acc[org] = SimpleNamespace(
            id=account, chat=chat, owner=owner, voice=_message(p, org, account, chat, kind="voice", body=""))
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
    assert out == {"accounts": 2, "summarized": 0, "transcribed": 0, "embedded": 0}
    assert world.calls == []


async def test_a_fault_in_one_group_stops_no_other_group(world, monkeypatch) -> None:
    """Each group commits on its own, and the batch goes on after a fault."""
    acc = world.acc[world.p.org_a]
    for _ in range(2):
        chat = _seed_group_chat(world.p.admin_engine, org=world.p.org_a, account_id=acc.id)
        _message(world.p, world.p.org_a, acc.id, chat)
    real, seen = groups.summarize_group, []

    async def _fails_on_the_second(db: Any, account: str, chat: str) -> Any:
        if account == acc.id:
            seen.append(chat)
            if len(seen) == 2:
                raise RuntimeError("the statement failed")
        return await real(db, account, chat)

    monkeypatch.setattr(groups, "summarize_group", _fails_on_the_second)
    out = await _cycle(world)
    kept = {r.c for r in _rows(world.p, "SELECT chat_id::text AS c FROM wa_group_summaries "
                               "WHERE account_id = CAST(:a AS uuid)", a=acc.id)}
    assert len(seen) == 3 and kept == {seen[0], seen[2]}
    assert out["summarized"] == 3 and out["transcribed"] == 2


async def test_a_note_that_fails_after_its_paid_call_is_paid_once(world, monkeypatch) -> None:
    """The newest note always fails. The older note still runs, and no later
    cycle pays for the bad one again."""
    acc = world.acc[world.p.org_a]
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_messages SET sent_at = now() - interval '1 hour' "
                       "WHERE id = CAST(:m AS uuid)"), {"m": acc.voice})
    bad = _message(world.p, world.p.org_a, acc.id, acc.chat, kind="voice", body="")
    real, tries = transcription.transcribe_message, []

    async def _bad_note(db: Any, account: str, message: str, provider: Any, **kw: Any) -> Any:
        out = await real(db, account, message, provider, **kw)
        if message == bad:
            tries.append(message)
            raise RuntimeError("the statement failed")
        return out

    monkeypatch.setattr(transcription, "transcribe_message", _bad_note)
    for _ in range(3):
        await _cycle(world)
    state = {r.m: r.s for r in _rows(
        world.p, "SELECT md.message_id::text AS m, md.transcription_status AS s FROM wa_media "
        "md JOIN wa_messages m ON m.id = md.message_id WHERE m.account_id = CAST(:a AS uuid)",
        a=acc.id)}
    assert state == {bad: "failed", acc.voice: "done"}
    assert tries == [bad]


async def test_a_fault_before_the_paid_call_leaves_the_note_pending(world, monkeypatch) -> None:
    """Nothing was paid, so the next cycle tries the note again."""
    acc = world.acc[world.p.org_a]
    real, faults = transcription.transcribe_message, []

    async def _once(db: Any, account: str, message: str, provider: Any, **kw: Any) -> Any:
        if message == acc.voice and not faults:
            faults.append(message)
            raise TimeoutError("no connection in time")
        return await real(db, account, message, provider, **kw)

    monkeypatch.setattr(transcription, "transcribe_message", _once)

    def _state() -> str:
        return _rows(world.p, "SELECT transcription_status AS s FROM wa_media WHERE "
                     "message_id = CAST(:m AS uuid)", m=acc.voice)[0].s

    assert (await _cycle(world))["transcribed"] == 1
    assert _state() == "pending" and ("stt", world.p.org_a) not in world.calls
    assert (await _cycle(world))["transcribed"] == 1
    assert _state() == "done"


async def test_a_new_inbound_text_makes_a_group_due(world) -> None:
    await _cycle(world)
    acc = world.acc[world.p.org_a]
    _message(world.p, world.p.org_a, acc.id, acc.chat, body="Can you confirm the date?")
    out = await _cycle(world)
    assert out["summarized"] == 1


@pytest.mark.parametrize("left", ["suspended", "moved"])
async def test_an_owner_who_left_the_org_gets_no_work_and_no_bill(world, left) -> None:
    """🔴 The Console bills the org of the member. So the account of a person who
    left org A must not spend, or org B pays for the chats of org A."""
    acc = world.acc[world.p.org_a]
    _join(world.p, acc.owner, world.p.org_a, "suspended")
    if left == "moved":
        _join(world.p, acc.owner, world.p.org_b)
    out = await _cycle(world)
    assert out["accounts"] == 1
    assert {t for _k, t in world.calls} == {world.p.org_b}
    assert _rows(world.p, "SELECT 1 FROM wa_group_summaries WHERE account_id = "
                 "CAST(:a AS uuid)", a=acc.id) == []


async def test_a_paid_call_with_no_summary_is_not_paid_again_each_cycle(
    world, monkeypatch,
) -> None:
    paid: list[str] = []

    async def _no_json(**_kw: Any) -> Any:
        paid.append(str(current_tenant()))
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content="{ cut"))]), "m"

    monkeypatch.setattr("acb_llm.context.acompletion_with_fallback", _no_json)
    for _ in range(3):
        assert (await _cycle(world))["summarized"] == 0
    assert sorted(paid) == sorted(world.acc)
    groups._NO_SUMMARY_UNTIL.update(dict.fromkeys(groups._NO_SUMMARY_UNTIL, 0.0))
    await _cycle(world)
    assert len(paid) == 4, "after the wait, the group gets one more try"


async def test_a_sent_message_does_not_make_a_group_stale(world) -> None:
    await _cycle(world)
    world.calls.clear()
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_chats SET last_message_at = now() + interval '1 hour'"))
    assert (await _cycle(world))["summarized"] == 0
    assert world.calls == []


# ── wa-enrich-closed-org (task 6836 slice 1b) ────────────────────────────────

_OPEN = (200, {"use_ai": True})
_SHUT = (403, {"detail": "organization is suspended"})


@pytest.fixture
def console(world, monkeypatch):
    """A box with a Console. ``answers`` holds the next answers for each owner, and
    the last one stays. ``asked`` holds each question and the paid calls before it.
    ``held`` holds the database sessions of the pass that were open at each question."""
    from contextlib import asynccontextmanager

    from acb_auth import console_resolve

    c = SimpleNamespace(answers={a.owner: [_OPEN] for a in world.acc.values()}, asked=[],
                        held=[], open=0, sessions=0)
    real = transcription._tenant_session

    @asynccontextmanager
    async def _counted() -> Any:
        async with real() as db:
            c.open += 1
            c.sessions += 1
            try:
                yield db
            finally:
                c.open -= 1

    monkeypatch.setattr(transcription, "_tenant_session", _counted)

    async def _allowed(**kw: Any) -> Any:
        c.asked.append((kw["member"], kw["member_proven"], kw["agent"], kw["module_slug"],
                        sum(k in ("media", "stt") for k, _t in world.calls)))
        c.held.append(c.open)
        queue = c.answers[kw["member"]]
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(console_resolve, "router_is_wired", lambda: True)
    monkeypatch.setattr(console_resolve, "ai_allowed_on_console", _allowed)
    return c


def _note_state(world: Any, message: str) -> str:
    return _rows(world.p, "SELECT transcription_status AS s FROM wa_media WHERE "
                 "message_id = CAST(:m AS uuid)", m=message)[0].s


def _spent(world: Any, org: str) -> list[str]:
    return [k for k, t in world.calls if t == org and k in ("media", "stt")]


@pytest.mark.parametrize("answer", [
    _SHUT, (403, {"detail": "organization is deleted"}),
    (403, {"detail": "no organization for this member"}), (409, {}), (500, {}),
    (200, {}), TimeoutError("no answer"),
], ids=["suspended", "deleted", "other-403", "409", "500", "no-yes", "timeout"])
async def test_only_a_clear_yes_spends_on_a_voice_note(world, console, answer) -> None:
    """🔴 Org A is closed, or its state is unknown. It downloads and pays nothing,
    its note waits, and org B in the same cycle gets its transcript."""
    a, b = world.p.org_a, world.p.org_b
    console.answers[world.acc[a].owner] = [answer]
    assert (await _cycle(world))["transcribed"] == 1
    assert _spent(world, a) == [] and _spent(world, b) == ["media", "stt"]
    assert _note_state(world, world.acc[a].voice) == "pending"
    assert _note_state(world, world.acc[b].voice) == "done"
    # The organization is open again, so a later cycle takes the note.
    console.answers[world.acc[a].owner] = [_OPEN]
    assert (await _cycle(world))["transcribed"] == 1
    assert _note_state(world, world.acc[a].voice) == "done"


async def test_the_question_names_the_owner_of_the_number_before_any_download(
    world, console,
) -> None:
    await _cycle(world)
    assert {q[:4] for q in console.asked} == {
        (a.owner, True, "whatsapp.automation", "whatsapp") for a in world.acc.values()}
    # The first org paid for one download and one transcript before the second question.
    assert [q[4] for q in console.asked] == [0, 2]
    # A slow Console must not hold a connection of the pool.
    assert console.sessions > 0 and console.held == [0, 0]


async def test_an_organization_that_closes_in_the_middle_stops_at_the_next_note(
    world, console,
) -> None:
    acc = world.acc[world.p.org_a]
    for _ in range(2):
        _message(world.p, world.p.org_a, acc.id, acc.chat, kind="voice", body="")
    console.answers[acc.owner] = [_OPEN, _SHUT]
    assert (await _cycle(world))["transcribed"] == 2, "one note of each organization"
    assert _spent(world, world.p.org_a) == ["media", "stt"]
    states = sorted(r.s for r in _rows(
        world.p, "SELECT md.transcription_status AS s FROM wa_media md JOIN wa_messages m "
        "ON m.id = md.message_id WHERE m.account_id = CAST(:a AS uuid)", a=acc.id))
    assert states == ["done", "pending", "pending"]
    assert len([q for q in console.asked if q[0] == acc.owner]) == 2


async def test_a_cycle_with_no_waiting_note_asks_nothing(world, console) -> None:
    await _cycle(world)
    console.asked.clear()
    await _cycle(world)
    assert console.asked == []
