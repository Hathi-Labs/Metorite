"""Task 6760: a WhatsApp broadcast counts each person by what Meta did (real Postgres).

The harm: one session covered the whole loop, and no company was bound to it. Row
security then hid the number, so an approved broadcast sent nothing, and the approver
read "It may have run". With a bound session, a lost database counted each delivered
message as failed, so a person sent the broadcast again.

Each test runs the real handler on the app role. The fake answers at the httpx
transport, so no message goes to Meta.

Mutations that these tests catch (R7): ``_get_db`` in place of ``_tenant_session``, one
session around the loop, a lost row that counts as failed, no second try of the row, no
limit of a try, an unsure send that counts as failed, no window check, "nothing was sent"
while somebody can have the message, and a clean result when nobody got it.
"""

from __future__ import annotations

import asyncio
import types
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from gateway.routes.whatsapp.automation import outbound
from sqlalchemy import text

from tests.unit import test_wa_reauth_r8 as wa
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, app_engine, promoted  # noqa: F401

granted, keys, meta, world = wa.granted, wa.keys, wa.meta, wa.world

pytestmark = _DB_GATE


def _drop(p: Any) -> int:
    """End each connection of the app role, as a restart of the pooler does."""
    with p.admin_engine.connect() as c:
        n = c.execute(text(
            "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity "
            "WHERE usename = :u AND datname = current_database()"),
            {"u": p.app_url.username}).scalar_one()
        c.commit()
    return n


def _chat(n: Any, *, hours: float | None = 2) -> dict[str, str]:
    """One more chat of the number. *hours* is the rest of its window."""
    phone = "91" + uuid.uuid4().int.__str__()[:10]
    until = None if hours is None else datetime.now(UTC) + timedelta(hours=hours)
    with n.p.admin_engine.begin() as c:
        cid = c.execute(text(
            "INSERT INTO wa_chats (account_id, wa_chat_id, kind, service_window_expires_at, "
            "organization_id) VALUES (CAST(:a AS uuid), :w, 'dm', :e, CAST(:o AS uuid)) "
            "RETURNING id"), {"a": n.id, "w": phone, "e": until, "o": n.org}).scalar_one()
    return {"chat_id": str(cid), "wa_chat_id": phone}


def _send(n: Any, targets: list[dict[str, str]], org: str | None = None) -> Any:
    payload = {"account_id": n.id, "text": "Monsoon delay", "targets": targets}
    return wa._bound(n.p, org or n.org, lambda: outbound._wa_broadcast_handler(
        types.SimpleNamespace(payload=payload)))


def _rows(n: Any, target: dict[str, str]) -> int:
    return wa._one(n.p, "SELECT count(*) AS n FROM wa_messages WHERE chat_id = "
                   "CAST(:c AS uuid) AND direction = 'out' AND body_text = 'Monsoon delay' "
                   "AND organization_id = CAST(:o AS uuid)", c=target["chat_id"], o=n.org).n


async def test_a_broadcast_goes_out_and_each_chat_shows_it(world) -> None:
    n = world.number(token=wa._NEW)
    targets = [_chat(n) for _ in range(3)]
    assert await _send(n, targets) == {"sent": 3, "failed": 0, "total": 3}
    assert [_rows(n, t) for t in targets] == [1, 1, 1]


@pytest.mark.parametrize("slow", [False, True])
async def test_a_database_that_drops_in_the_middle_loses_nobody(world, slow) -> None:
    n = world.number(token=wa._NEW)
    targets = [_chat(n) for _ in range(3)]
    dropped: list[int] = []

    async def before() -> None:
        if len(world.meta.requests) == 2:
            dropped.append(_drop(world.p))
            if slow:
                await asyncio.sleep(0.3)

    world.meta.before = before
    assert await _send(n, targets) == {"sent": 3, "failed": 0, "total": 3}
    assert dropped and dropped[0] >= 1, "no connection was open, so this proves nothing"
    assert len(world.meta.requests) == 3
    assert [_rows(n, t) for t in targets] == [1, 1, 1]


async def test_a_connection_that_dies_during_the_write_stores_the_row_all_the_same(world) -> None:
    """The write waits on a lock, and its connection dies there. The pool checks a
    connection before it gives it out, so only the second try stores this row."""
    n = world.number(token=wa._NEW)
    target = _chat(n)
    waits = ("SELECT count(*) FROM pg_stat_activity WHERE usename = :u AND "
             "datname = current_database() AND wait_event_type = 'Lock'")
    with world.p.admin_engine.connect() as lock:
        lock.execute(text("LOCK TABLE wa_messages IN SHARE MODE"))
        going = asyncio.create_task(_send(n, [target]))
        async with asyncio.timeout(20):
            while True:
                with world.p.admin_engine.connect() as c:
                    if c.execute(text(waits), {"u": world.p.app_url.username}).scalar_one():
                        break
                await asyncio.sleep(0.05)
        assert _drop(world.p) >= 1
        lock.rollback()
    assert await going == {"sent": 1, "failed": 0, "total": 1}
    assert _rows(n, target) == 1


async def test_a_row_that_never_stores_still_counts_as_sent(world, monkeypatch) -> None:
    """The table is locked, so each try waits until its limit ends it."""
    monkeypatch.setattr(outbound, "_WRITE_SECS", 0.3)
    n = world.number(token=wa._NEW)
    targets = [_chat(n) for _ in range(2)]
    with world.p.admin_engine.begin() as c:
        c.execute(text("LOCK TABLE wa_messages IN SHARE MODE"))
        async with asyncio.timeout(30):
            out = await _send(n, targets)
    assert out == {"sent": 2, "failed": 0, "total": 2, "not_recorded": 2}
    assert [_rows(n, t) for t in targets] == [0, 0]


async def test_a_send_that_may_have_gone_out_is_unsure_and_not_failed(world) -> None:
    n = world.number(token=wa._NEW)
    targets = [_chat(n) for _ in range(3)]

    async def before() -> None:
        if len(world.meta.requests) == 1:
            raise httpx.ReadTimeout("no answer")
        if len(world.meta.requests) == 2:
            raise httpx.ConnectError("no route")

    world.meta.before = before
    assert await _send(n, targets) == {"sent": 1, "failed": 1, "total": 3, "unsure": 1}


@pytest.mark.parametrize("fault, words, more", [
    (httpx.ConnectError("no route"), outbound.WORDS_NOBODY, {"failed": 2}),
    (httpx.ReadTimeout("no answer"), outbound.WORDS_UNSURE, {"failed": 0, "unsure": 2}),
])
async def test_the_approver_reads_words_when_nobody_surely_got_it(
    world, fault, words, more,
) -> None:
    n = world.number(token=wa._NEW)

    async def before() -> None:
        raise fault

    world.meta.before = before
    assert await _send(n, [_chat(n), _chat(n)]) == {
        "ok": False, "error": words, "sent": 0, "total": 2, **more}


async def test_a_refused_token_after_an_unsure_send_never_says_nothing_was_sent(world) -> None:
    n = world.number(token=wa._NEW)

    async def before() -> None:
        world.meta.refused.add(wa._NEW)
        if len(world.meta.requests) == 1:
            raise httpx.ReadTimeout("no answer")

    world.meta.before = before
    assert await _send(n, [_chat(n) for _ in range(3)]) == {
        "ok": False, "error": outbound.WORDS_UNSURE, "sent": 0, "failed": 2, "total": 3,
        "unsure": 1}
    assert len(world.meta.requests) == 2


async def test_a_closed_window_gets_no_message(world) -> None:
    n = world.number(token=wa._NEW)
    opened, late, never = _chat(n), _chat(n, hours=-1), _chat(n, hours=None)
    assert await _send(n, [late, opened, never]) == {
        "sent": 1, "failed": 2, "total": 3, "window_closed": 2}
    assert len(world.meta.requests) == 1
    out = await _send(n, [late, never])
    assert (out["ok"], out["error"], out["failed"]) == (False, outbound.WORDS_WINDOW_CLOSED, 2)
    assert len(world.meta.requests) == 1


async def test_another_company_never_sends_from_this_number(world) -> None:
    n = world.number(token=wa._NEW)
    out = await _send(n, [_chat(n)], org=world.p.org_b)
    assert (out["ok"], out["sent"], out["failed"]) == (False, 0, 1)
    assert world.meta.requests == []
