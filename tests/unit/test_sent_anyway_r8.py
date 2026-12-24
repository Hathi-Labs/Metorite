"""Task 6754: a mail or a WhatsApp message that went out never answers "try again".

Spec: ``project-docs/specs/navigation_shell.md`` §7.3. Code: ``gateway/sent_anyway.py``.

Each test runs a REAL send route on a REAL database (R8). The fake mail server takes
the mail, and then Postgres drops the connection of the request. Before this change the
gateway answered 503 "Try again in a moment", and a second press sent the mail twice.

``acts`` is ``MEMBER_ACTIONS_ORGS``, which production has on. With it, the act record
swallows the first error of the lost connection, and the commit then raises a
``PendingRollbackError`` with no cause. ``slow`` lets the event loop see the lost
connection first, as in a real send. The commit then raises an ``InterfaceError``.

Mutations that these tests catch (R7): drop ``keeps_the_send`` from one route. Drop
its ``took``. Move a ``took`` before the provider call. Drop ``write_again``.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import asyncpg
import pytest
from acb_common import db_busy, get_settings
from gateway import sent_anyway
from gateway.routes.email.automation import drafting as dr
from gateway.routes.email.transport import forward as fwd
from gateway.routes.email.transport import send as snd
from sqlalchemy import text
from sqlalchemy.exc import PendingRollbackError

from tests.unit import test_email_forward_r8 as fw
from tests.unit import test_email_send_files_precondition_r8 as sf
from tests.unit import test_wa_reauth_r8 as wa
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, app_engine, promoted  # noqa: F401

box, seeded = sf.box, fw.seeded
granted, keys, meta, world = wa.granted, wa.keys, wa.meta, wa.world


def _drop(p: Any) -> int:
    """End each connection of the app role, as a restart of the pooler does."""
    with p.admin_engine.connect() as c:
        n = c.execute(text(
            "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity "
            "WHERE usename = :u AND datname = current_database()"),
            {"u": p.app_url.username}).scalar_one()
        c.commit()
    return n


class _Drops:
    """A mail server that takes the mail, and then the database drops."""

    forwards_natively = False
    last_refused: tuple[str, ...] = ()

    def __init__(self, p: Any, *, first: bool = False) -> None:
        self.p, self.first, self.sent, self.slow = p, first, 0, False

    async def _take(self, *_a: Any, **_k: Any) -> str:
        if self.first:
            _drop(self.p)
            raise asyncpg.exceptions.ConnectionDoesNotExistError("connection was closed")
        self.sent += 1
        assert _drop(self.p) >= 1, "no connection was open, so this proves nothing"
        if self.slow:
            await asyncio.sleep(0.3)
        return "sent-1"

    send_message = send_draft = forward_message = _take


def _session_of(provider: _Drops) -> Any:
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def session(*_a: Any, **_k: Any) -> Any:
        yield SimpleNamespace(provider=provider, authed=True, owner_email="x", account_id="x")

    return session


@pytest.fixture(params=[(False, False), (True, False), (False, True), (True, True)],
                ids=["plain", "acts", "slow", "acts-slow"])
def how(request, monkeypatch) -> bool:
    """``(acts, slow)``. It sets the act record, and answers ``slow``."""
    acts, slow = request.param
    monkeypatch.setattr(get_settings(), "member_actions_orgs", "*" if acts else "", raising=False)
    return slow


def _new_mail(m: Any) -> dict[str, Any]:
    return {"account_id": m.aid, "to": [sf.RAVI], "subject": "Quote", "body_text": "Hello."}


@_DB_GATE
async def test_a_new_mail_that_went_out_says_sent(box, monkeypatch, how) -> None:
    provider = _Drops(box.p)
    provider.slow = how
    monkeypatch.setattr(snd, "provider_session", _session_of(provider))
    async with sf._Session(box) as s:
        r = await s.client.post("/email/send", json=_new_mail(box))
    assert (r.status_code, r.json()) == (200, {"id": "sent-1", "ok": True})
    assert provider.sent == 1


@_DB_GATE
async def test_a_draft_that_went_out_says_sent_and_leaves_drafts(box, monkeypatch, how) -> None:
    """The delete of the row runs again. A draft that stays invites a second send."""
    provider = _Drops(box.p)
    provider.slow = how
    cleaned: list[tuple] = []
    with box.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_messages SET thread_id = 't-6754' WHERE id = "
                       "CAST(:d AS uuid)"), {"d": box.draft})

    async def _cleanup(*args: Any) -> None:
        cleaned.append(args)

    monkeypatch.setattr(dr, "_cleanup_thread_drafts", _cleanup)
    monkeypatch.setattr(dr, "provider_session", _session_of(provider))
    async with sf._Session(box) as s:
        r = await s.client.post(
            "/email/drafts/send", json={"account_id": box.aid, "draft_id": box.draft})
    assert (r.status_code, r.json()) == (200, {"sent": True})
    assert provider.sent == 1
    assert not sf._draft_left(box)
    # The cleanup knows the draft that went, so it never trashes the sent mail.
    assert [(a[0], a[-1]) for a in cleaned] == [(box.aid, box.draft)]


@_DB_GATE
@pytest.mark.parametrize("native", [False, True])
async def test_a_forward_that_went_out_says_sent(
    seeded, promoted, monkeypatch, native, how,  # noqa: F811
) -> None:
    provider = _Drops(promoted)
    provider.slow = how
    provider.forwards_natively = native
    monkeypatch.setattr(fwd, "provider_session", _session_of(provider))
    out = await seeded.forward(note="See below.")
    assert (out["ok"], out["id"], sorted(out["attachments"])) == (
        True, "sent-1", ["quote.pdf", "rates.xlsx"])
    assert provider.sent == 1


@_DB_GATE
@pytest.mark.parametrize("slow", [False, True])
async def test_a_whatsapp_message_that_went_out_is_in_the_chat(world, slow) -> None:
    n = world.number(token=wa._NEW)
    dropped: list[int] = []

    async def before() -> None:
        dropped.append(_drop(world.p))
        if slow:
            await asyncio.sleep(0.3)

    world.meta.before = before
    out = await wa._member_send(n)
    assert dropped and dropped[0] >= 1
    assert "recorded" not in out
    assert n.counts() == (1, 1)
    row = wa._one(world.p, "SELECT wa_message_id, body_text, direction FROM wa_messages "
                  "WHERE account_id = CAST(:i AS uuid)", i=n.id)
    assert tuple(row) == (out["wa_message_id"], "hello", "out")


@_DB_GATE
async def test_a_message_that_no_write_could_save_says_so(world, monkeypatch) -> None:
    """The person must know that the message went, and that the chat does not show it."""
    from gateway.routes.whatsapp.transport import send as wa_send

    async def down(_store: Any) -> None:
        raise asyncpg.exceptions.ConnectionDoesNotExistError("connection was closed")

    monkeypatch.setattr(wa_send, "_store_again", down)
    n = world.number(token=wa._NEW)

    async def before() -> None:
        _drop(world.p)

    world.meta.before = before
    out = await wa._member_send(n)
    assert out["recorded"] is False and out["wa_message_id"].startswith("wamid.")


@_DB_GATE
async def test_a_drop_before_the_send_is_not_sent(box, monkeypatch) -> None:
    provider = _Drops(box.p, first=True)
    monkeypatch.setattr(snd, "provider_session", _session_of(provider))
    async with sf._Session(box) as s:
        with pytest.raises(Exception) as err:
            await s.client.post("/email/send", json=_new_mail(box))
    assert db_busy.is_db_unavailable(err.value), "the gateway answers 503, as before"
    assert provider.sent == 0


# ── The helper alone: no database ───────────────────────────────────────────


def _lost() -> Exception:
    return asyncpg.exceptions.ConnectionDoesNotExistError("connection was closed")


@pytest.mark.parametrize("fault, kept, busy", [
    (_lost(), True, True),
    (PendingRollbackError("the transaction is over"), True, False),
    (ValueError("a bug"), False, False),
])
async def test_only_a_database_fault_keeps_the_answer(fault, kept, busy) -> None:
    @sent_anyway.keeps_the_send
    async def route() -> dict[str, Any]:
        sent_anyway.took({"ok": True})
        raise fault

    db_busy.reset()
    if kept:
        assert await route() == {"ok": True}
        assert db_busy.recently_busy() is busy
    else:
        with pytest.raises(ValueError):
            await route()
    db_busy.reset()


async def test_a_second_write_that_hangs_does_not_hold_the_answer(monkeypatch) -> None:
    monkeypatch.setattr(sent_anyway, "WRITE_AGAIN_SECS", 0.05)

    async def hangs() -> None:
        await asyncio.sleep(30)

    @sent_anyway.keeps_the_send
    async def route() -> dict[str, Any]:
        sent_anyway.took({"sent": True}, hangs)
        raise _lost()

    async with asyncio.timeout(5):
        assert await route() == {"sent": True, "recorded": False}
    db_busy.reset()


async def test_an_answer_never_reaches_the_next_send() -> None:
    @sent_anyway.keeps_the_send
    async def route(sends: bool) -> dict[str, Any]:
        if sends:
            sent_anyway.took({"ok": True})
        raise _lost()

    assert await route(True) == {"ok": True}
    with pytest.raises(asyncpg.exceptions.ConnectionDoesNotExistError):
        await route(False)
    db_busy.reset()
