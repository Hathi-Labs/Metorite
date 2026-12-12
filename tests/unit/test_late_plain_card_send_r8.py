"""Task 6226 on a real Postgres: a parked PLAIN mail card sends once (R8).

``email_app_master_plan.md`` §18.9.2, owner answer cc21dfca (2026-12-12). The
plain card of a new mail records its exact mail, and a late ``APPROVE`` sends
that record through the one act of a new-mail card. The guard of exactly once
is the claim of the card's ask row: ``pending_ask.move_ask``, ONE statement.
These tests run the real statements against the H3 phase-4 catalog, as the
NOBYPASSRLS role ``acb_app_h3rls``, with ``EMAIL_EDIT_CARD_ORGS`` OFF.

What it holds (R7). Each test names the mutation that turns it red.

1. N bare ``APPROVE`` presses at the same moment, on the real row: one send,
   one move, and the row holds the record's own answer. Mutation: a
   read-then-write claim.
2. The route: Alice's ``APPROVE`` on her parked plain card answers 200 ``card``
   on the first press, and never ``run_restarted``. A second press answers
   409 ``already_sent``.
3. Carol, of org B, cannot claim Alice's card: RLS hides the row.
4. A second plain card of the same mail, parked, sends nothing after the
   first card sent late: the real ``answered_since`` and ``twin_approved_since``.
5. A live Approve moved the row to ``answered``: a later press sends nothing,
   even with the record still in Redis.
6. Review P1: a NEWER plain card that the member approved LIVE, with a changed
   text, stops the old card. A newer card of another mail does not. The real
   ``pending_ask.plain_approved_since`` runs under RLS.

Redis and the provider are fakes. No test sends a mail. They skip without
``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass::

    eval "$(METORITE_SCRATCH_SLOT=7 bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_late_plain_card_send_r8.py -v -rs
"""
# The fixtures imported by name below are redefined as test arguments (F811).
# ruff: noqa: F811
from __future__ import annotations

import asyncio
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
from tests.unit.test_pending_ask_store import (  # noqa: E402, F401
    _ALICE,
    _CAROL,
    _client,
    as_app,
    world,
)

pytestmark = _DB_GATE

TO = [f"p{i}@contoso.test" for i in range(1, 9)]
CC = ["cc1@contoso.test", "cc2@contoso.test"]
SUBJECT = "Plant visit on Friday"
TEXT = "Hello all,\n\nThe visit starts at 10:00."


@pytest.fixture
def email(as_app, monkeypatch) -> dict[str, Any]:
    """The email fakes (Redis, the provider), with the edit card OFF. The ask
    rows are REAL, under RLS."""
    from acb_common import get_settings
    from gateway.routes.email import core
    from gateway.routes.email.automation import held_card as hc
    from gateway.routes.email.automation import late_card
    from gateway.routes.email.automation import new_mail_card as nm
    from gateway.routes.shell import cache as feed_cache

    F.flag_on(monkeypatch)
    monkeypatch.setattr(get_settings(), "email_edit_card_orgs", "")
    monkeypatch.setattr(get_settings(), "chat_late_plain_send_orgs", "*")
    monkeypatch.setattr(get_settings(), "chat_durable_asks", True)
    monkeypatch.setattr(late_card, "MARK_WAIT_S", 1.0)
    redis = F.install_redis(monkeypatch)
    F.install_db(monkeypatch)
    sends = F.install_sends(monkeypatch)
    monkeypatch.setattr(nm, "_tenant_session", hc._tenant_session)

    async def any_owner(*_a: Any, **_k: Any) -> None:
        return None

    async def no_bump(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(core, "_assert_account_owner", any_owner)
    monkeypatch.setattr(feed_cache, "bump_member_safe", no_bump)
    return {"w": as_app, "redis": redis, "sends": sends}


async def _parked_plain(email: dict[str, Any], *, detail: str = "From Work · Plant visit",
                        body: str = TEXT, subject: str = SUBJECT,
                        to: list[str] | None = None) -> str:
    """A plain card of Alice: its record in Redis, and its REAL ask row,
    parked, in Alice's chat of org A. The row is what the card's event
    writes: the title, the detail and the context of the card."""
    from gateway.routes.email.automation import new_mail_card as nm

    w = email["w"]
    out = await nm.plain_mail_card(nm.PlainMailCardRequest(
        account_id=F.BOX, to=to or TO, cc=CC if to is None else [], subject=subject,
        body=body, card_thread_id=w.t_alice), F.user(_ALICE, w.org_a))
    rid = out["card_id"]
    assert pending_ask.insert_ask(w.org_a, {
        "request_id": rid, "thread_id": w.t_alice, "actor_email": _ALICE,
        "kind": "confirmation", "question": "Send this email?",
        "payload": {"request_id": rid, "title": "Send this email?", "detail": detail,
                    "context": body},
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


def _press(email: dict[str, Any], rid: str, *, who: str = _ALICE, org: str | None = None):
    from gateway.routes.email.automation import late_card

    w = email["w"]
    return late_card.act_parked_card(
        request_id=rid, answer="APPROVE", thread_id=w.t_alice,
        user=F.user(who, org or w.org_a), background=BackgroundTasks())


def _recorded_answer() -> str:
    from gateway.routes.email.automation import new_mail_card as nm

    return nm.plain_answer({"kind": "new-mail", "plain": True, "subject": SUBJECT,
                            "body": TEXT, "to": TO, "cc": CC, "bcc": []}) or ""


@pytest.mark.parametrize("presses", [2, 6])
async def test_presses_at_the_same_moment_move_the_real_row_once_and_send_once(
    email, monkeypatch, presses: int,
) -> None:
    from gateway.routes.email.automation import late_card

    rid = await _parked_plain(email)
    gate = asyncio.Barrier(presses)
    real = late_card._waiting_row

    async def all_checked(*a: Any, **k: Any) -> Any:
        row = await real(*a, **k)
        await gate.wait()  # each press read the waiting row before any claim
        return row

    monkeypatch.setattr(late_card, "_waiting_row", all_checked)
    got = await asyncio.gather(*[_press(email, rid) for _ in range(presses)],
                               return_exceptions=True)
    wins = [g for g in got if isinstance(g, dict)]
    lost = [g for g in got if isinstance(g, HTTPException)]
    assert len(wins) == 1 and len(lost) == presses - 1, got
    assert all(e.status_code == 409 and e.detail["error"] == "card_act" for e in lost)
    [sent] = email["sends"].mails
    assert sent.to == TO and sent.cc == CC and sent.subject == SUBJECT
    assert tuple(_row(email, rid)) == ("answered", _recorded_answer())


def test_the_route_sends_on_the_first_press_and_once(email, liveness, no_persist) -> None:
    w = email["w"]
    rid = asyncio.run(_parked_plain(email))
    body = {"request_id": rid, "answer": "APPROVE", "thread_id": w.t_alice}
    first = _client(_ALICE, w.org_a).post("/agent/respond-input", json=body)
    assert first.status_code == 200, first.text
    card = first.json()["card"]
    assert card["action"] == "send" and card["at"]
    assert "run_restarted" not in first.text
    second = _client(_ALICE, w.org_a).post("/agent/respond-input", json=body)
    assert second.status_code == 409, second.text
    detail = second.json()["detail"]
    assert detail["error"] == "card_act" and detail["outcome"] == "already_sent"
    assert len(email["sends"].mails) == 1
    assert tuple(_row(email, rid)) == ("answered", _recorded_answer())


async def test_another_org_cannot_claim_the_card(email) -> None:
    w = email["w"]
    rid = await _parked_plain(email)
    assert await _press(email, rid, who=_CAROL, org=w.org_b) is None
    assert tuple(_row(email, rid)) == ("parked", None)
    assert email["sends"].mails == []


@pytest.mark.parametrize("same_text", [True, False])
async def test_a_second_card_of_a_mail_sent_late_sends_nothing(email, same_text: bool) -> None:
    """A parks, B of the same mail parks after it, A sends late, then B is
    pressed. Mutation: drop the record's answer from A's claim (a bare
    APPROVE), and ``answered_since`` cannot see A for a B with other text."""
    from gateway.routes.email.automation import late_card

    a = await _parked_plain(email)
    b = await _parked_plain(email, detail="From Work · Plant visit" if same_text
                            else "From Work · Plant visit (v2)",
                            body=TEXT if same_text else TEXT + "\n\nThanks.")
    assert (await _press(email, a))["card"]["action"] == "send"
    with pytest.raises(HTTPException) as exc:
        await _press(email, b)
    assert exc.value.status_code == 409
    want = (late_card.NEWER_ANSWERED if same_text else late_card.NEWER_SENT)
    assert exc.value.detail["outcome"] == want
    assert len(email["sends"].mails) == 1
    assert _row(email, b)[0] == "closed"


async def test_a_live_approve_leaves_nothing_to_send(email) -> None:
    """The live run took APPROVE, and ``settle`` moved the row to
    ``answered``. The record is still in Redis (the spend failed). A later
    press claims nothing and sends nothing. Mutation: let ``read_ask`` return
    an answered row."""
    w = email["w"]
    rid = await _parked_plain(email)
    assert pending_ask.move_ask(w.org_a, rid, to="answered", from_states=pending_ask.WAITING,
                                answer="APPROVE")
    assert any(k.endswith(rid) for k in email["redis"].keys), "the record must stay"
    assert await _press(email, rid) is None
    assert email["sends"].mails == []
    assert tuple(_row(email, rid)) == ("answered", "APPROVE")


async def _live_approved(email: dict[str, Any], *, approved: bool = True, **over: Any) -> str:
    """Card B, approved LIVE: the real row moves to ``answered`` with a bare
    APPROVE, as ``pending_ask.settle`` moves it. Then the tool spends B's
    record. *approved* False spends it with no live mark, as the spend of
    f1c2de29 did."""
    from gateway.routes.email.automation import new_mail_card as nm

    w = email["w"]
    b = await _parked_plain(email, detail="From Work · Plant visit (v2)", **over)
    assert pending_ask.move_ask(w.org_a, b, to="answered", from_states=pending_ask.WAITING,
                                answer="APPROVE")
    out = await nm.spend_plain_mail_card(b, w.t_alice, approved, F.user(_ALICE, w.org_a))
    assert out == {"ok": True, "spent": True}
    return b


@pytest.mark.parametrize("live_mark", [True, False])
async def test_a_newer_plain_card_approved_live_stops_the_old_card(email, live_mark) -> None:
    """The order that the verifier ran on f1c2de29 (one send there): park A,
    park B with another text, answer B with a bare APPROVE, spend B's record,
    press A. A sends nothing, with a live mark of B and with none. Mutation:
    drop ``_refuse_live_plain``, or the ``question`` or the bare-APPROVE
    predicate of ``_PLAIN_APPROVED_SINCE_SQL``."""
    from gateway.routes.email.automation import late_card

    a = await _parked_plain(email)
    await _live_approved(email, approved=live_mark, body=TEXT + "\n\nSee you there.")
    with pytest.raises(HTTPException) as exc:
        await _press(email, a)
    assert exc.value.status_code == 409
    assert exc.value.detail["outcome"] == late_card.NEWER_ANSWERED
    assert email["sends"].mails == []
    assert _row(email, a)[0] == "closed"


async def test_a_newer_plain_card_of_another_mail_lets_the_old_card_send(email) -> None:
    a = await _parked_plain(email)
    await _live_approved(email, subject="Quarterly numbers", to=["z@contoso.test"])
    out = await _press(email, a)
    assert out is not None and out["card"]["action"] == "send"
    assert len(email["sends"].mails) == 1


async def test_the_live_read_stays_in_its_thread_and_its_org(email) -> None:
    """Mutation: drop the thread or the org predicate."""
    w = email["w"]
    a = await _parked_plain(email)
    b = await _live_approved(email)
    since = "2000-01-01T00:00:00+00:00"
    titles = ("Send this email?",)
    rows = pending_ask.plain_approved_since(w.org_a, thread_id=w.t_alice, member=_ALICE,
                                            since=since, request_id=a, titles=titles)
    # The module shares one thread, so the rows of earlier tests may stand too.
    assert b in [r["request_id"] for r in rows] and a not in [r["request_id"] for r in rows]
    assert pending_ask.plain_approved_since(
        w.org_a, thread_id="another-thread", member=_ALICE, since=since, request_id=a,
        titles=titles) == []
    assert pending_ask.plain_approved_since(
        w.org_b, thread_id=w.t_alice, member=_ALICE, since=since, request_id=a,
        titles=titles) == []
    assert pending_ask.plain_approved_since(
        w.org_a, thread_id=w.t_alice, member=_ALICE, since=since, request_id=a,
        titles=("Send this reply?",)) == []


async def test_with_the_flag_off_the_card_takes_the_old_path(email, monkeypatch) -> None:
    from acb_common import get_settings

    rid = await _parked_plain(email)
    monkeypatch.setattr(get_settings(), "chat_late_plain_send_orgs", "")
    assert await _press(email, rid) is None
    assert tuple(_row(email, rid)) == ("parked", None)
    assert email["sends"].mails == []


async def test_a_press_that_loses_the_mark_race_sends_nothing(email, monkeypatch) -> None:
    """Review P3: the ``sending`` mark (``card_sent.claim``) on the plain
    path. Press A moves the row and stops before its mark. Press B reads no
    waiting row and waits for the mark. A writes it and sends once, and B
    sends nothing. In the style of ``test_late_card_send_r8.py``."""
    from gateway.routes.email.automation import card_sent, late_card

    rid = await _parked_plain(email)
    a_claimed, go, b_waits = asyncio.Event(), asyncio.Event(), asyncio.Event()
    real_claim, real_wait = card_sent.claim, late_card._wait_mark

    async def claim(*a: Any, **k: Any) -> bool:
        a_claimed.set()
        await go.wait()
        return await real_claim(*a, **k)

    async def wait_mark(*a: Any, **k: Any) -> Any:
        b_waits.set()
        return await real_wait(*a, **k)

    monkeypatch.setattr(card_sent, "claim", claim)
    monkeypatch.setattr(late_card, "_wait_mark", wait_mark)
    a = asyncio.create_task(_press(email, rid))
    await asyncio.wait_for(a_claimed.wait(), 30)
    assert _row(email, rid)[0] == "answered"
    b = asyncio.create_task(_press(email, rid))
    await asyncio.wait_for(b_waits.wait(), 30)
    go.set()
    got = await asyncio.gather(a, b, return_exceptions=True)
    assert isinstance(got[0], dict) and got[0]["card"]["action"] == "send", got
    assert isinstance(got[1], HTTPException), got
    assert got[1].detail["outcome"] in (late_card.SENDING, late_card.ALREADY_SENT)
    assert len(email["sends"].mails) == 1


async def test_a_press_whose_mark_is_taken_sends_nothing(email, monkeypatch) -> None:
    """The claim of the mark loses (``SET NX`` finds a mark), so the press
    sends nothing, though it moved the row. Mutation: remove the
    ``card_sent.claim`` step, and this press sends."""
    from gateway.routes.email.automation import card_sent, late_card

    rid = await _parked_plain(email)

    async def lost(*_a: Any, **_k: Any) -> bool:
        return False

    monkeypatch.setattr(card_sent, "claim", lost)
    with pytest.raises(HTTPException) as exc:
        await _press(email, rid)
    assert exc.value.detail["outcome"] == late_card.NOT_SENT
    assert email["sends"].mails == []
