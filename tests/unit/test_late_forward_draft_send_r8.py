"""Task 5668 slice C on a real Postgres: a parked forward card and a parked
draft card send once, through the REAL send routes (R8).

``email_app_master_plan.md`` §18.9.2, rules 17 to 22, owner answer d18f14c1
(2026-12-27). The hermetic half is ``test_late_forward_draft_send.py``.

The real tool runs through the real ``/email`` router and draws its card. The
card parks: its REAL ask row waits. Then a late ``APPROVE`` runs the real
checks, the real claim, and ``forward_email`` or ``send_draft_endpoint``, as a
role that cannot bypass RLS. ONLY ``CHAT_LATE_FORWARD_DRAFT_SEND_ORGS`` is on,
and ``CHAT_CARD_PRECONDITION_ORGS`` is off. Redis and the provider are fakes,
and no test sends a mail. They skip without ``TENANT_LADDER_DATABASE_URL``, and
a skip is not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_late_forward_draft_send_r8.py -v -rs

Each test names the mutation that turns it red (R7).
"""
# The fixtures imported by name below are redefined as test arguments (F811).
# ruff: noqa: F811
from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pending_ask = pytest.importorskip("orchestrator.pending_ask")
pytest.importorskip("sqlalchemy")

from acb_common import get_settings  # noqa: E402
from acb_common.db import bind_tenant, release_tenant  # noqa: E402
from fastapi import BackgroundTasks, HTTPException  # noqa: E402
from gateway.routes.email.automation import drafting as dr  # noqa: E402
from gateway.routes.email.automation import late_card, send_card  # noqa: E402
from gateway.routes.email.transport import forward as fwd  # noqa: E402
from sqlalchemy import text  # noqa: E402

# Fixtures, resolved by name. The imports are load-bearing.
from tests.unit import _held_card_fakes as F  # noqa: E402
from tests.unit._attachment_provider import put_provider, put_saver, put_sender  # noqa: E402
from tests.unit.test_chat_deploy_recovery import (  # noqa: E402, F401
    fake_redis,
    liveness,
    no_persist,
)
from tests.unit.test_email_scheduler_tenancy import _purge  # noqa: E402
from tests.unit.test_email_send_files_precondition_r8 import (  # noqa: E402
    KIM,
    RAVI,
    SEED_SUBJECT,
    SEED_TEXT,
    _FakeProvider,
    _file,
    _Session,
    _tool,
    agents,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402, F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_pending_ask_store import (  # noqa: E402, F401
    _ALICE,
    _CAROL,
    _client,
    as_app,
    world,
)

pytestmark = _DB_GATE

GEO = "geo@hrd10d2.test"
NOTE = "Geo, see the quote below."
KINDS = ["forward", "draft"]


class _Parked(BaseException):
    """The run of the card stopped: the card parked."""


@pytest.fixture
def box(as_app, monkeypatch) -> Any:
    """Alice's mailbox in org A: one mail with two files, and one draft with
    one file. Every send lands in ``mails`` (a forward) or ``sent`` (a draft)."""
    from gateway.routes.shell import cache as feed_cache

    p, owner = as_app, _ALICE
    monkeypatch.setattr(get_settings(), "chat_late_plain_send_orgs", "")
    monkeypatch.setattr(get_settings(), "chat_late_forward_draft_send_orgs", p.org_a)
    monkeypatch.setattr(get_settings(), "chat_durable_asks", True)
    monkeypatch.setattr(late_card, "MARK_WAIT_S", 1.0)
    F.install_redis(monkeypatch)

    async def no_bump(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(feed_cache, "bump_member_safe", no_bump)
    with p.admin_engine.begin() as c:
        aid = str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, sync_enabled, sync_interval_secs, sync_status, "
            "organization_id) VALUES (:u, 'microsoft', :m, 'x', true, 300, 'idle', "
            "CAST(:o AS uuid)) RETURNING id"),
            {"u": owner, "m": f"late-{uuid.uuid4().hex[:8]}@late-fwd.test",
             "o": p.org_a}).scalar_one())

        def mail(folder: str, subject: str, body: str, to: list[str], cc: list[str]) -> str:
            return str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, folder, "
                "subject, body_text, body_html, from_address, to_addresses, cc_addresses, "
                "bcc_addresses, has_attachments, is_read, received_at, organization_id) VALUES "
                "(CAST(:a AS uuid), :pm, :f, :s, :b, :h, "
                "'{\"name\": \"Ravi\", \"email\": \"ravi@hrd10d2.test\"}'::jsonb, "
                "CAST(:to AS jsonb), CAST(:cc AS jsonb), '[]'::jsonb, true, true, now(), "
                "CAST(:o AS uuid)) RETURNING id::text"),
                {"a": aid, "pm": f"pm-{uuid.uuid4().hex[:8]}", "f": folder, "s": subject,
                 "b": body, "h": f"<p>{body}</p>" if folder == "inbox" else None,
                 "to": json.dumps([{"email": a} for a in to]),
                 "cc": json.dumps([{"email": a} for a in cc]), "o": p.org_a}).scalar_one())

        original = mail("inbox", "Re: BQ quote", "The BQ quote.", [owner], [])
        draft = mail("drafts", SEED_SUBJECT, SEED_TEXT, [RAVI], [KIM])
        for m, name, size in ((original, "quote.pdf", 14), (original, "rates.xlsx", 8),
                              (draft, "quote.pdf", 12_345)):
            _file(c, m, p.org_a, name, size)

    b = SimpleNamespace(p=p, owner=owner, aid=aid, draft=draft, mail=original, sent=[],
                        mails=[], native=[], thread=p.t_alice, text=SEED_TEXT, fault=None)

    class Draft(_FakeProvider):
        async def get_message_body(self, _pmid: str) -> Any:
            return SimpleNamespace(body_text=b.text, body_html="")

        async def send_draft(self, pmid: str) -> None:
            if b.fault:
                raise b.fault
            await super().send_draft(pmid)

    class Sender:
        forwards_natively = False

        async def send_message(self, **kw: Any) -> str:
            if b.fault:
                raise b.fault
            b.mails.append(kw)
            return "sent-1"

        async def forward_message(self, pmid: str, to: list[str], **kw: Any) -> str:
            b.native.append({"pmid": pmid, "to": to, **kw})
            return "sent-2"

    class Files:
        async def get_attachment(self, _msg: str, _att: str) -> bytes:
            return b"bytes"

    @asynccontextmanager
    async def provider_session(*_a: Any, **_kw: Any) -> Any:
        yield SimpleNamespace(provider=Draft(b.sent), owner_email=owner, account_id=aid,
                              authed=True)

    b.sender = Sender()
    monkeypatch.setattr(dr, "provider_session", provider_session)
    put_saver(monkeypatch)
    put_sender(monkeypatch, fwd, b.sender)
    put_provider(monkeypatch, Files())
    try:
        yield b
    finally:
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_messages WHERE account_id = CAST(:a AS uuid)"),
                      {"a": aid})
            c.execute(text("DELETE FROM chat_pending_ask WHERE thread_id = :t"),
                      {"t": p.t_alice})
        _purge(p.admin_engine, [aid])


@asynccontextmanager
async def _run(b: Any, monkeypatch: Any) -> Any:
    """The real router and the real tenant engine, with org A bound."""
    async with _Session(b) as s:
        b.calls = []
        _tool(b, s, monkeypatch, b.calls, flag=False)
        monkeypatch.setattr(agents, "_run_thread", lambda: b.thread)
        monkeypatch.setattr("acb_skills.ask_tools.rows_card_channel_open", lambda: True)
        token = bind_tenant(b.p.org_a)
        try:
            yield b
        finally:
            release_tenant(token)


async def _park(b: Any, monkeypatch: Any, kind: str, **over: Any) -> str:
    """The real tool draws its card, and the card parks. The card id."""
    drawn: list[dict[str, Any]] = []

    async def card(**kw: Any) -> bool:
        drawn.append(kw)
        raise _Parked

    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", card)
    with pytest.raises(_Parked):
        if kind == "draft":
            await agents.send_draft(b.aid, b.draft)
        else:
            await agents.forward_email(b.mail, **{"to": [GEO], "note": NOTE, **over})
    [kw] = drawn
    rid = kw["request_id"]
    assert pending_ask.insert_ask(b.p.org_a, {
        "request_id": rid, "thread_id": b.thread, "actor_email": _ALICE,
        "kind": "confirmation", "question": kw["title"],
        "payload": {"request_id": rid, "title": kw["title"], "detail": kw["detail"],
                    "context": kw["context"]}})
    assert pending_ask.move_ask(b.p.org_a, rid, to="parked", from_states=("open",))
    return rid


async def _press(b: Any, rid: str, *, who: str = _ALICE, org: str | None = None,
                 thread: str | None = None) -> Any:
    return await late_card.act_parked_card(
        request_id=rid, answer="APPROVE", thread_id=thread or b.thread,
        user=F.user(who, org or b.p.org_a), background=BackgroundTasks())


async def _refused(b: Any, rid: str, outcome: str) -> dict[str, Any]:
    with pytest.raises(HTTPException) as exc:
        await _press(b, rid)
    assert exc.value.status_code == 409, exc.value.detail
    assert exc.value.detail["error"] == "card_act"
    assert exc.value.detail["outcome"] == outcome, exc.value.detail
    return exc.value.detail


def _state(b: Any, rid: str) -> str:
    with b.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT state FROM chat_pending_ask WHERE organization_id = CAST(:o AS uuid) "
            "AND request_id = :r"), {"o": b.p.org_a, "r": rid}).scalar_one()


def _sql(b: Any, statement: str, **params: Any) -> None:
    with b.p.admin_engine.begin() as c:
        c.execute(text(statement), {"d": b.draft, "m": b.mail, **params})


def _add_file(b: Any, message: str) -> None:
    with b.p.admin_engine.begin() as c:
        _file(c, message, b.p.org_a, "terms.pdf", 3_000)


def _nothing_went(b: Any) -> None:
    assert (b.sent, b.mails, b.native) == ([], [], [])


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("presses", [2, 6])
async def test_presses_at_once_send_the_recorded_mail_once(
    box, monkeypatch, kind: str, presses: int,
) -> None:
    """Items 1 to 3. Mutation: a read-then-write claim."""
    b, real = box, late_card._waiting_row
    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, kind)
        gate = asyncio.Barrier(presses)

        async def all_checked(*a: Any, **k: Any) -> Any:
            row = await real(*a, **k)
            await gate.wait()
            return row

        monkeypatch.setattr(late_card, "_waiting_row", all_checked)
        got = await asyncio.gather(*[_press(b, rid) for _ in range(presses)],
                                   return_exceptions=True)
        wins = [g for g in got if isinstance(g, dict)]
        lost = [g for g in got if isinstance(g, HTTPException)]
        assert len(wins) == 1 and len(lost) == presses - 1, got
        assert wins[0]["card"]["action"] == "send"
        assert all(e.status_code == 409 and e.detail["error"] == "card_act" for e in lost)
        monkeypatch.setattr(late_card, "_waiting_row", real)
        await _refused(b, rid, late_card.ALREADY_SENT)
    assert _state(b, rid) == "answered"
    if kind == "draft":
        assert len(b.sent) == 1 and b.mails == []
        return
    [mail] = b.mails
    assert (mail["to"], mail["subject"]) == ([GEO], "Fwd: BQ quote")
    assert NOTE in mail["body_text"] and "The BQ quote." in mail["body_text"]
    assert sorted(a["filename"] for a in mail["attachments"]) == ["quote.pdf", "rates.xlsx"]


@pytest.mark.parametrize("kind", KINDS)
def test_the_answer_route_sends_with_no_new_run(box, liveness, no_persist, monkeypatch,
                                                kind: str) -> None:
    """The first press answers 200 with the card, and never ``run_restarted``."""
    b = box

    async def go() -> tuple[Any, Any]:
        async with _run(b, monkeypatch):
            rid = await _park(b, monkeypatch, kind)
            import httpx

            app = _client(_ALICE, b.p.org_a).app
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://late.test") as c:
                body = {"request_id": rid, "answer": "APPROVE", "thread_id": b.thread}
                return (await c.post("/agent/respond-input", json=body),
                        await c.post("/agent/respond-input", json=body))

    first, second = asyncio.run(go())
    assert first.status_code == 200, first.text
    assert first.json()["card"]["action"] == "send" and "run_restarted" not in first.text
    assert second.json()["detail"]["outcome"] == "already_sent"
    assert len(b.sent) + len(b.mails) == 1


@pytest.mark.parametrize("change", ["people", "bcc", "subject", "text", "live_text",
                                    "file_added", "file_gone"])
async def test_a_draft_that_changed_sends_nothing(box, monkeypatch, change: str) -> None:
    """Item 4, with ``CHAT_CARD_PRECONDITION_ORGS`` off. Mutation: drop
    ``expect`` or its ``files_digest`` from the late act."""
    b = box
    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, "draft")
        where = " WHERE id = CAST(:d AS uuid)"
        if change in ("people", "bcc"):
            column = "to_addresses" if change == "people" else "bcc_addresses"
            _sql(b, f"UPDATE email_messages SET {column} = "
                    "'[{\"email\": \"eve@hrd10d2.test\"}]'::jsonb" + where)
        elif change == "subject":
            _sql(b, "UPDATE email_messages SET subject = 'Quote, by hand'" + where)
        elif change == "text":
            _sql(b, "UPDATE email_messages SET body_text = 'Other words.'" + where)
        elif change == "live_text":
            b.text = "Other words at the provider."
        elif change == "file_added":
            _add_file(b, b.draft)
        else:
            _sql(b, "DELETE FROM email_attachments WHERE message_id = CAST(:d AS uuid)")
        await _refused(b, rid, late_card.NOT_SENT)
        await _refused(b, rid, late_card.NOT_SENT)
    _nothing_went(b)


async def test_a_draft_that_left_drafts_sends_nothing(box, monkeypatch) -> None:
    """Item 5. The member deleted it, and no sent-mail mark exists."""
    b = box
    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, "draft")
        _sql(b, "DELETE FROM email_messages WHERE id = CAST(:d AS uuid)")
        await _refused(b, rid, late_card.NOT_SENT)
    _nothing_went(b)


@pytest.mark.parametrize("gone", ["mail", "file"])
async def test_a_forward_whose_mail_or_file_is_gone_sends_nothing(box, monkeypatch,
                                                                  gone: str) -> None:
    """Item 6. Mutation: send with no ``attachment_ids``."""
    b = box
    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, "forward")
        _sql(b, "DELETE FROM email_messages WHERE id = CAST(:m AS uuid)" if gone == "mail" else
             "DELETE FROM email_attachments WHERE message_id = CAST(:m AS uuid) "
             "AND filename = 'rates.xlsx'")
        await _refused(b, rid, late_card.NOT_SENT)
    _nothing_went(b)


@pytest.mark.parametrize("native", [False, True])
async def test_a_file_that_arrived_after_the_card_never_goes(box, monkeypatch,
                                                             native: bool) -> None:
    """Item 6. On Outlook the forward is then a subset, so nothing goes."""
    b = box
    b.sender.forwards_natively = native
    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, "forward")
        _add_file(b, b.mail)
        if native:
            detail = await _refused(b, rid, late_card.NOT_SENT)
            assert "Outlook" in detail["message"]
        else:
            assert (await _press(b, rid))["card"]["action"] == "send"
    if native:
        _nothing_went(b)
    else:
        assert "terms.pdf" not in [a["filename"] for a in b.mails[0]["attachments"]]


async def test_an_outlook_forward_with_every_file_goes_at_the_server(box, monkeypatch) -> None:
    b = box
    b.sender.forwards_natively = True
    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, "forward")
        assert (await _press(b, rid))["card"]["action"] == "send"
    assert len(b.native) == 1 and b.mails == []


@pytest.mark.parametrize("kind", KINDS)
async def test_the_same_mail_sent_live_another_way_refuses(box, monkeypatch, kind: str) -> None:
    """Item 8. The REAL route of the live send writes the mark, with only the
    new flag on. Mutation: ``mark_on`` reads the old flag only."""
    b, user = box, F.user(_ALICE, box.p.org_a)
    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, kind)
        if kind == "draft":
            await dr.send_draft_endpoint(
                dr.DraftSendRequest(account_id=b.aid, draft_id=b.draft), BackgroundTasks(), user)
        else:
            await fwd.forward_email(fwd.ForwardEmailRequest(message_id=b.mail, to=[GEO]), user)
        await _refused(b, rid, late_card.NEWER_SENT)
    assert _state(b, rid) == "closed" and len(b.sent) + len(b.mails) == 1


@pytest.mark.parametrize("kind", KINDS)
async def test_a_newer_reply_form_stops_a_draft_card_only(box, monkeypatch, kind: str) -> None:
    """Item 9, with the real ``approvals_since``."""
    b, reply = box, uuid.uuid4().hex
    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, kind)
        assert pending_ask.insert_ask(b.p.org_a, {
            "request_id": reply, "thread_id": b.thread, "actor_email": _ALICE,
            "kind": "confirmation", "question": "Reply?",
            "payload": {"request_id": reply, "title": "Reply?", "detail": "x"}})
        assert pending_ask.move_ask(
            b.p.org_a, reply, to="answered", from_states=pending_ask.WAITING,
            answer="APPROVE " + json.dumps({"reply": {
                "action": "send", "reply_all": True, "body": "Thanks.", "to": [RAVI],
                "cc": [], "message_id": b.mail}}))
        if kind == "draft":
            await _refused(b, rid, late_card.NEWER_ANSWERED)
            _nothing_went(b)
        else:
            assert (await _press(b, rid))["card"]["action"] == "send"


@pytest.mark.parametrize("kind", KINDS)
async def test_another_member_org_or_thread_sends_nothing(box, monkeypatch, kind: str) -> None:
    """Item 10. RLS hides the row and the record from org B."""
    b = box
    monkeypatch.setattr(get_settings(), "chat_late_forward_draft_send_orgs", "*")
    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, kind)
        assert await _press(b, rid, who=_CAROL, org=b.p.org_b) is None
        assert await _press(b, rid, who=_CAROL) is None
        assert await _press(b, rid, thread="another-chat") is None
    assert _state(b, rid) == "parked"
    _nothing_went(b)


async def test_the_record_routes_read_no_mail_of_another_member(box, monkeypatch) -> None:
    """Mutation: drop ``mailbox_predicate`` or ``_assert_account_owner``."""
    b, carol = box, F.user(_CAROL, box.p.org_a)
    async with _run(b, monkeypatch):
        with pytest.raises(HTTPException) as exc:
            await send_card.forward_card(send_card.ForwardCardRequest(
                account_id=b.aid, message_id=b.mail, to=[GEO], every_file=False,
                card_thread_id=b.thread), carol)
        assert exc.value.status_code == 404
        with pytest.raises(HTTPException) as exc:
            await send_card.draft_card(send_card.DraftCardRequest(
                account_id=b.aid, draft_id=b.draft, card_thread_id=b.thread,
                expect={"to": [RAVI], "cc": [KIM], "text_digest": "a", "files_digest": "b"}),
                carol)
        assert exc.value.status_code in (403, 404)


@pytest.mark.parametrize("kind", KINDS)
async def test_a_fault_at_the_provider_reads_unknown_and_never_sends_again(
    box, monkeypatch, kind: str,
) -> None:
    """Item 11. Mutation: set ``progress`` after the send."""
    b = box
    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, kind)
        b.fault = RuntimeError("the connection dropped")
        await _refused(b, rid, late_card.UNKNOWN)
        b.fault = None
        await _refused(b, rid, late_card.UNKNOWN)
    _nothing_went(b)


@pytest.mark.parametrize("kind", KINDS)
async def test_a_fault_before_the_claim_keeps_the_real_row(box, monkeypatch, kind: str) -> None:
    b = box

    def broken(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("database down")

    async with _run(b, monkeypatch):
        rid = await _park(b, monkeypatch, kind)
        with monkeypatch.context() as m:
            m.setattr(pending_ask, "approvals_since", broken)
            with pytest.raises(HTTPException) as exc:
                await _press(b, rid)
        assert exc.value.status_code == 503 and _state(b, rid) == "parked"
        _nothing_went(b)
        assert (await _press(b, rid))["card"]["action"] == "send"


@pytest.mark.parametrize("case", ["read_lists_no_file", "flag_off"])
async def test_a_card_that_lists_fewer_files_than_the_rows_takes_no_id(
    box, monkeypatch, case: str,
) -> None:
    """Item 12 and 13. The read of a mail whose ``has_attachments`` is false
    lists no file, and the live forward sends both rows. So the card shows
    less than the send, and the gateway records nothing. With the flag
    off, the tool makes no record call. Mutation: drop the ``every_file``
    check."""
    b, drawn = box, []

    async def card(**kw: Any) -> bool:
        drawn.append(kw)
        return False

    if case == "flag_off":
        monkeypatch.setattr(get_settings(), "chat_late_forward_draft_send_orgs", b.p.org_b)
    else:
        _sql(b, "UPDATE email_messages SET has_attachments = false "
                "WHERE id = CAST(:m AS uuid)")
    async with _run(b, monkeypatch):
        monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", card)
        await agents.forward_email(b.mail, to=[GEO])
        if case == "flag_off":
            await agents.send_draft(b.aid, b.draft)
    assert drawn and all("request_id" not in kw for kw in drawn)
    records = [c for c in b.calls if "send-card" in c["path"]]
    assert len(records) == (0 if case == "flag_off" else 1)
