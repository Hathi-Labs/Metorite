"""Task 5642 on a real Postgres: a parked email card sends once (R8).

``email_app_master_plan.md`` §18.9.2. The guard of exactly once is the claim
of the card's ask row: ``pending_ask.move_ask`` moves the row from waiting to
``answered`` in ONE statement. These tests run that statement against the
H3 phase-4 catalog, as the NOBYPASSRLS role ``acb_app_h3rls``, with each
``acb_graph`` session on its own backend. Presses that race reach the row
lock at the same time, and exactly one of them gets the row back.

What it holds (R7). Each test names the mutation that turns it red.

1. N presses at the same moment, on the real row: one send, one move, and
   each other press gets a 409 ``card_act``. Mutation: a read-then-write claim
   (read the row, then move it with no state predicate).
2. The route: Alice's Send on her parked card answers 200 ``card`` on the
   first press, and never ``run_restarted``. A second press answers 409
   ``already_sent``. The row holds her answer once.
3. Carol, of org B, cannot claim Alice's card: RLS hides the row, and the
   row does not move.
4. ``/email/drafts/send`` takes one advisory lock for each draft, in the
   transaction of the app role. A second transaction cannot take it until the
   first ends.

Redis and the provider are fakes, and the provider fake counts each call.
No test sends a mail. They skip without ``TENANT_LADDER_DATABASE_URL``, and a
skip is not a pass::

    eval "$(METORITE_SCRATCH_SLOT=7 bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_late_card_send_r8.py -v -rs
"""
# The fixtures imported by name below are redefined as test arguments (F811).
# ruff: noqa: F811
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest

pending_ask = pytest.importorskip("orchestrator.pending_ask")
pytest.importorskip("sqlalchemy")

from fastapi import BackgroundTasks, HTTPException  # noqa: E402
from sqlalchemy import text  # noqa: E402

# Fixtures, resolved by name. The imports are load-bearing.
from tests.unit import _held_card_fakes as F  # noqa: E402
from tests.unit.test_chat_deploy_recovery import (  # noqa: E402, F401
    fake_redis,
    liveness,
    no_persist,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402, F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_late_card_send import break_twin_read  # noqa: E402
from tests.unit.test_pending_ask_store import (  # noqa: E402, F401
    _ALICE,
    _CAROL,
    _client,
    as_app,
    world,
)

pytestmark = _DB_GATE

TEXT = "Hi Kim,\n\nThe rates are attached."


def _answer() -> str:
    mail = {"kind": "new", "action": "send", "subject": "Rates", "body": TEXT,
            "to": [F.KNOWN], "cc": [F.COLLEAGUE], "bcc": []}
    return "APPROVE " + json.dumps({"reply": mail})


@pytest.fixture
def email(as_app, monkeypatch) -> dict[str, Any]:
    """The email fakes (Redis, the mail session, the provider), and the
    flags of the late act. The ask rows are REAL, under RLS."""
    from acb_common import get_settings
    from gateway.routes.email import core
    from gateway.routes.email.automation import held_card as hc
    from gateway.routes.email.automation import late_card
    from gateway.routes.email.automation import new_mail_card as nm
    from gateway.routes.shell import cache as feed_cache

    F.flag_on(monkeypatch)
    monkeypatch.setattr(get_settings(), "email_edit_card_orgs", "*")
    monkeypatch.setattr(get_settings(), "chat_durable_asks", True)
    monkeypatch.setattr(late_card, "MARK_WAIT_S", 1.0)
    redis = F.install_redis(monkeypatch)
    F.install_db(monkeypatch)
    sends = F.install_sends(monkeypatch)
    monkeypatch.setattr(nm, "_tenant_session", hc._tenant_session)
    monkeypatch.setattr(nm, "resolve_self", hc.resolve_self)

    async def any_owner(*_a: Any, **_k: Any) -> None:
        return None

    async def no_bump(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(core, "_assert_account_owner", any_owner)
    monkeypatch.setattr(feed_cache, "bump_member_safe", no_bump)
    return {"w": as_app, "redis": redis, "sends": sends}


async def _parked_card(email: dict[str, Any], who: str = _ALICE) -> str:
    """A new-mail card of *who*, its record in Redis and its REAL ask row,
    parked, in Alice's chat of org A."""
    from gateway.routes.email.automation import new_mail_card as nm

    w = email["w"]
    out = await nm.new_mail_card(nm.NewMailCardRequest(
        account_id=F.BOX, to=[F.KNOWN], cc=[F.COLLEAGUE], subject="Rates", body=TEXT,
        card_thread_id=w.t_alice), F.user(who, w.org_a))
    rid = out["card_id"]
    assert pending_ask.insert_ask(w.org_a, {
        "request_id": rid, "thread_id": w.t_alice, "actor_email": who,
        "kind": "confirmation", "question": "New email to Kim",
        "payload": {"request_id": rid, "title": "New email to Kim"},
    })
    assert pending_ask.move_ask(w.org_a, rid, to="parked", from_states=("open",))
    return rid


def _row(email: dict[str, Any], rid: str) -> Any:
    w = email["w"]
    with w.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT state, answer FROM chat_pending_ask "
            "WHERE organization_id = CAST(:o AS uuid) AND request_id = :r"),
            {"o": w.org_a, "r": rid}).first()


def _press(email: dict[str, Any], rid: str) -> Any:
    from gateway.routes.email.automation import late_card

    w = email["w"]
    return late_card.act_parked_card(
        request_id=rid, answer=_answer(), thread_id=w.t_alice,
        user=F.user(_ALICE, w.org_a), background=BackgroundTasks())


@pytest.mark.parametrize("presses", [2, 6])
async def test_presses_at_the_same_moment_move_the_real_row_once_and_send_once(
    email, monkeypatch, presses: int,
) -> None:
    from gateway.routes.email.automation import late_card

    rid = await _parked_card(email)
    gate = asyncio.Barrier(presses)
    real = late_card._waiting_row

    async def all_checked(*a: Any, **k: Any) -> Any:
        row = await real(*a, **k)
        await gate.wait()  # each press read the waiting row before any claim
        return row

    monkeypatch.setattr(late_card, "_waiting_row", all_checked)
    user = F.user(_ALICE, email["w"].org_a)
    got = await asyncio.gather(*[
        late_card.act_parked_card(request_id=rid, answer=_answer(),
                                  thread_id=email["w"].t_alice, user=user,
                                  background=BackgroundTasks())
        for _ in range(presses)], return_exceptions=True)
    wins = [g for g in got if isinstance(g, dict)]
    lost = [g for g in got if isinstance(g, HTTPException)]
    assert len(wins) == 1 and len(lost) == presses - 1, got
    assert all(e.status_code == 409 and e.detail["error"] == "card_act" for e in lost)
    assert len(email["sends"].mails) == 1, "the provider was called more than once"
    assert tuple(_row(email, rid)) == ("answered", _answer())


def test_the_route_sends_on_the_first_press_and_once(
    email, liveness, no_persist, monkeypatch,
) -> None:
    from acb_common import get_settings

    # The sent record of the chat (task 3594) runs on the real table too.
    monkeypatch.setattr(get_settings(), "chat_card_record_orgs", "*", raising=False)
    w = email["w"]
    rid = asyncio.run(_parked_card(email))
    body = {"request_id": rid, "answer": _answer(), "thread_id": w.t_alice}
    first = _client(_ALICE, w.org_a).post("/agent/respond-input", json=body)
    assert first.status_code == 200, first.text
    card = first.json()["card"]
    assert card["action"] == "send" and card["at"]
    assert "run_restarted" not in first.text
    second = _client(_ALICE, w.org_a).post("/agent/respond-input", json=body)
    assert second.status_code == 409, second.text
    detail = second.json()["detail"]
    assert detail["error"] == "card_act" and detail["outcome"] == "already_sent"
    assert detail["at"] == card["at"]
    assert len(email["sends"].mails) == 1
    assert tuple(_row(email, rid)) == ("answered", _answer())
    with w.admin_engine.connect() as c:
        sent = c.execute(text(
            "SELECT member_email, act_kind, message_id, recipients FROM chat_card_record "
            "WHERE session_id = :s AND request_id = :r"), {"s": w.t_alice, "r": rid}).first()
    assert sent is not None, "the late send wrote no sent record"
    assert (sent[0], sent[1], sent[2]) == (_ALICE, "late_card.new_mail", "new-1")
    assert list(sent[3]) == [F.KNOWN, F.COLLEAGUE]


async def test_another_org_cannot_claim_the_card(email) -> None:
    from gateway.routes.email.automation import late_card

    w = email["w"]
    rid = await _parked_card(email)
    out = await late_card.act_parked_card(
        request_id=rid, answer=_answer(), thread_id=w.t_alice,
        user=F.user(_CAROL, w.org_b), background=BackgroundTasks())
    assert out is None, "org B reached org A's card"
    assert tuple(_row(email, rid)) == ("parked", None)
    assert email["sends"].mails == []


def test_the_draft_send_lock_admits_one_transaction(as_app, app_engine) -> None:
    from gateway.routes.email.automation.drafting import DRAFT_SEND_LOCK_SQL

    draft = str(uuid.uuid4())
    one = app_engine.connect()
    two = app_engine.connect()
    try:
        t1 = one.begin()
        one.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": as_app.org_a})
        assert one.execute(text(DRAFT_SEND_LOCK_SQL), {"id": draft}).scalar() is True
        t2 = two.begin()
        two.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": as_app.org_a})
        assert two.execute(text(DRAFT_SEND_LOCK_SQL), {"id": draft}).scalar() is False
        other = str(uuid.uuid4())
        assert two.execute(text(DRAFT_SEND_LOCK_SQL), {"id": other}).scalar() is True
        t2.rollback()
        t1.commit()  # the end of the first send's transaction frees the draft
        with two.begin():
            assert two.execute(text(DRAFT_SEND_LOCK_SQL), {"id": draft}).scalar() is True
    finally:
        one.close()
        two.close()


async def test_a_stale_card_never_resends_what_a_newer_card_sent(email) -> None:
    """Review P1-a on the real table: X parks, a newer card Y of the same chat
    sends the same mail to Kim (its row moves to ``answered`` with the send
    answer), then the member presses X. ``pending_ask.answered_since`` runs as
    the app role, X sends nothing, and its row closes. Mutation: drop the
    thread or the time predicate."""
    from gateway.routes.email.automation import late_card

    w = email["w"]
    x = await _parked_card(email)
    y = uuid.uuid4().hex
    assert pending_ask.insert_ask(w.org_a, {
        "request_id": y, "thread_id": w.t_alice, "actor_email": _ALICE,
        "kind": "confirmation", "question": "Email to kim, version 2",
        "payload": {"request_id": y, "title": "Email to kim, version 2"},
    })
    sent = _answer()  # the same mail: the same subject, to the same people
    assert pending_ask.move_ask(w.org_a, y, to="answered", from_states=pending_ask.WAITING,
                                answer=sent)
    with pytest.raises(HTTPException) as exc:
        await late_card.act_parked_card(
            request_id=x, answer=_answer(), thread_id=w.t_alice,
            user=F.user(_ALICE, w.org_a), background=BackgroundTasks())
    assert exc.value.status_code == 409
    assert exc.value.detail["outcome"] == late_card.NEWER_SENT
    assert email["sends"].mails == []
    assert _row(email, x)[0] == "closed", "a definitive refusal leaves the row waiting"
    # Another chat's newer send does not reach X: the read is of THIS thread.
    rows = pending_ask.answered_since(w.org_a, thread_id="another-thread", member=_ALICE,
                                      since="2000-01-01T00:00:00+00:00", request_id=x)
    assert rows == []
    # And org B reads none of org A's answers under RLS.
    assert pending_ask.answered_since(w.org_b, thread_id=w.t_alice, member=_ALICE,
                                      since="2000-01-01T00:00:00+00:00", request_id=x) == []


async def test_a_press_between_the_claim_and_the_mark_reads_the_mark(
    email, monkeypatch,
) -> None:
    """Review P2-a, in this order on the real row: press A moves the row and
    stops before its mark. Press B reads no mark and no waiting row, and asks
    for the mark. A then writes it. B answers from the mark and sends nothing.
    Mutation: let B return None (the old path) when it finds no waiting row."""
    from gateway.routes.email.automation import card_sent, late_card

    w = email["w"]
    rid = await _parked_card(email)
    a_claimed, go, b_waits = asyncio.Event(), asyncio.Event(), asyncio.Event()
    real_claim, real_wait = card_sent.claim, late_card._wait_mark

    async def claim(*a: Any, **k: Any) -> bool:
        a_claimed.set()  # the row moved: A sits between its claim and its mark
        await go.wait()
        return await real_claim(*a, **k)

    async def wait_mark(*a: Any, **k: Any) -> Any:
        b_waits.set()
        return await real_wait(*a, **k)

    monkeypatch.setattr(card_sent, "claim", claim)
    monkeypatch.setattr(late_card, "_wait_mark", wait_mark)
    user = F.user(_ALICE, w.org_a)

    def press() -> Any:
        return late_card.act_parked_card(request_id=rid, answer=_answer(), thread_id=w.t_alice,
                                          user=user, background=BackgroundTasks())

    a = asyncio.create_task(press())
    await asyncio.wait_for(a_claimed.wait(), 30)
    assert _row(email, rid)[0] == "answered"
    b = asyncio.create_task(press())
    await asyncio.wait_for(b_waits.wait(), 30)
    go.set()
    got = await asyncio.gather(a, b, return_exceptions=True)
    assert isinstance(got[0], dict) and got[0]["card"]["action"] == "send", got
    assert isinstance(got[1], HTTPException), got
    assert got[1].detail["outcome"] in (late_card.SENDING, late_card.ALREADY_SENT)
    assert len(email["sends"].mails) == 1


@pytest.mark.parametrize("how", ["raise", "timeout"])
async def test_a_fault_of_the_twin_read_keeps_the_real_row_parked(
    email, monkeypatch, how: str,
) -> None:
    """Task 5668 on the real table: a fault of the twin read gives a 503 and
    moves no row. The next press runs the real read and sends once. Mutation:
    ask ``twin_ran`` again, and the row closes."""
    rid = await _parked_card(email)
    with monkeypatch.context() as m:
        break_twin_read(m, how)
        with pytest.raises(HTTPException) as exc:
            await _press(email, rid)
        assert exc.value.status_code == 503
    assert tuple(_row(email, rid)) == ("parked", None)
    assert email["sends"].mails == []
    assert (await _press(email, rid))["card"]["action"] == "send"
    assert len(email["sends"].mails) == 1
    assert _row(email, rid)[0] == "answered"


@pytest.mark.parametrize("payload", [{"truncated": True}, {"title": ""}])
async def test_a_real_row_that_cannot_be_compared_sends_nothing(email, payload: Any) -> None:
    """Task 5668: a cut payload or an empty title. The card sends nothing, its
    words name no newer card, and its row closes."""
    from gateway.routes.email.automation import late_card

    rid = await _parked_card(email)
    with email["w"].admin_engine.begin() as c:
        c.execute(text(
            "UPDATE chat_pending_ask SET payload = CAST(:p AS jsonb) "
            "WHERE organization_id = CAST(:o AS uuid) AND request_id = :r"),
            {"p": json.dumps(payload), "o": email["w"].org_a, "r": rid})
    with pytest.raises(HTTPException) as exc:
        await _press(email, rid)
    assert exc.value.status_code == 409
    assert exc.value.detail["outcome"] == late_card.NOT_SENT
    assert exc.value.detail["message"] == late_card.UNCOMPARED
    assert email["sends"].mails == []
    assert _row(email, rid)[0] == "closed"


async def test_a_real_twin_still_closes_the_card(email) -> None:
    """Task 5668: a twin that the member approved after the
    card was asked still refuses with ``NEWER_ANSWERED`` and closes the row."""
    from gateway.routes.email.automation import late_card

    w = email["w"]
    rid = await _parked_card(email)
    twin = uuid.uuid4().hex
    assert pending_ask.insert_ask(w.org_a, {
        "request_id": twin, "thread_id": w.t_alice, "actor_email": _ALICE,
        "kind": "confirmation", "question": "New email to Kim",
        "payload": {"request_id": twin, "title": "New email to Kim"},
    })
    assert pending_ask.move_ask(w.org_a, twin, to="answered",
                                from_states=pending_ask.WAITING, answer="APPROVE")
    with pytest.raises(HTTPException) as exc:
        await _press(email, rid)
    assert exc.value.status_code == 409
    assert exc.value.detail["outcome"] == late_card.NEWER_ANSWERED
    assert email["sends"].mails == []
    assert _row(email, rid)[0] == "closed"
