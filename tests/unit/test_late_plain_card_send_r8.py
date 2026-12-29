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
   ``pending_ask.approvals_since`` runs under RLS.
7. Reviews of 41961414: any newer approved card of the chat (a draft, the
   held rows card), and the member's sent-mail mark (another chat, a settle
   that failed), each stop the old card.

Redis and the provider are fakes. No test sends a mail. They skip without
``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass::

    eval "$(METORITE_SCRATCH_SLOT=7 bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_late_plain_card_send_r8.py -v -rs
"""
# The fixtures imported by name below are redefined as test arguments (F811).
# ruff: noqa: F811
from __future__ import annotations

import asyncio
import json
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
from tests.unit.test_late_plain_card_send import _age_marks, seam_sends  # noqa: E402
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
    seam_sends(monkeypatch, sends)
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
    drop ``_refuse_live_plain``, or the bare-APPROVE predicate of
    ``_APPROVALS_SINCE_SQL``."""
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


def _card_row(email: dict[str, Any], *, title: str, answer: str | None,
              thread: str | None = None) -> str:
    """A REAL ask row of another card of Alice, after A: answered with
    *answer*, or left ``open`` when *answer* is None (its settle failed)."""
    import uuid

    w = email["w"]
    rid = uuid.uuid4().hex
    assert pending_ask.insert_ask(w.org_a, {
        "request_id": rid, "thread_id": thread or w.t_alice, "actor_email": _ALICE,
        "kind": "confirmation", "question": title,
        "payload": {"request_id": rid, "title": title, "detail": "From Work"},
    })
    if answer is not None:
        assert pending_ask.move_ask(w.org_a, rid, to="answered",
                                    from_states=pending_ask.WAITING, answer=answer)
    return rid


async def _sent_elsewhere(email: dict[str, Any], **over: Any) -> None:
    """The seam of a send route wrote the mark of Alice's mail."""
    from gateway.routes.email.transport import sent_mark

    mail: dict[str, Any] = {"subject": SUBJECT, "to": TO, "cc": CC, "bcc": []}
    mail.update(over)
    assert await sent_mark.note_send(email["w"].org_a, _ALICE, **mail)


async def _refused_with(email: dict[str, Any], rid: str, outcome: str) -> None:
    with pytest.raises(HTTPException) as exc:
        await _press(email, rid)
    assert exc.value.status_code == 409, exc.value.detail
    assert exc.value.detail["outcome"] == outcome
    assert email["sends"].mails == []
    assert _row(email, rid)[0] == "closed"


@pytest.mark.parametrize("title,answer", [
    ("Send this draft?", "APPROVE"),
    ("Send this draft at 09:00 UTC?", "APPROVE"),
    ("Send this mail?", 'APPROVE {"rows": ["r1"]}'),
], ids=["draft_live", "draft_at", "held_rows"])
async def test_any_newer_approved_card_of_the_chat_stops_the_old_card(
    email, title: str, answer: str,
) -> None:
    """Review of 41961414, P1: a draft sent live, a scheduled draft, and the
    held rows card. Each row is real. Mutation: bring back a title list."""
    from gateway.routes.email.automation import late_card

    a = await _parked_plain(email)
    _card_row(email, title=title, answer=answer)
    await _refused_with(email, a, late_card.NEWER_ANSWERED)


@pytest.mark.parametrize("case", ["another_thread", "settle_failed", "draft_live_marked"])
async def test_a_mail_sent_another_way_stops_the_old_card(email, case: str) -> None:
    """Review of 41961414, P2: B in another chat, B whose settle failed (its
    row stays ``open``), and a draft sent live. The sent-mail mark stops A.
    Mutation: drop ``_refuse_sent_mail`` and ``_take_mail``."""
    from gateway.routes.email.automation import late_card

    a = await _parked_plain(email)
    if case == "another_thread":
        _card_row(email, title="Send this email?", answer="APPROVE", thread="another-chat")
    elif case == "settle_failed":
        _card_row(email, title="Send this email?", answer=None)
    await _sent_elsewhere(email)
    await _refused_with(email, a, late_card.NEWER_SENT)


async def test_another_mail_sent_another_way_lets_the_old_card_send(email) -> None:
    a = await _parked_plain(email)
    _card_row(email, title="Send this email?", answer="APPROVE", thread="another-chat")
    await _sent_elsewhere(email, subject="Quarterly numbers", to=["z@contoso.test"], cc=[])
    out = await _press(email, a)
    assert out is not None and out["card"]["action"] == "send"
    assert len(email["sends"].mails) == 1


async def test_a_fault_of_the_sent_mark_read_keeps_the_card(email, monkeypatch) -> None:
    from gateway.routes.email.transport import sent_mark

    a = await _parked_plain(email)

    async def broken(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr(sent_mark, "sent_since", broken)
    with pytest.raises(HTTPException) as exc:
        await _press(email, a)
    assert exc.value.status_code == 503
    assert _row(email, a)[0] == "parked"
    assert email["sends"].mails == []


async def test_the_approvals_read_stays_in_its_thread_and_its_org(email) -> None:
    """Each approved card after A, bare or with a payload, whatever its title.
    Mutation: drop the thread or the org predicate, or the payload arm."""
    w = email["w"]
    a = await _parked_plain(email)
    b = await _live_approved(email)
    held = _card_row(email, title="Send this mail?", answer='APPROVE {"rows": ["r1"]}')
    no = _card_row(email, title="Send this draft?", answer="REJECT")
    since = "2000-01-01T00:00:00+00:00"
    rows = pending_ask.approvals_since(w.org_a, thread_id=w.t_alice, member=_ALICE,
                                       since=since, request_id=a)
    # The module shares one thread, so the rows of earlier tests may stand too.
    ids = [r["request_id"] for r in rows]
    assert b in ids and held in ids and a not in ids and no not in ids
    assert all(set(r) == {"request_id", "answer", "answered_at"} for r in rows)
    assert pending_ask.approvals_since(
        w.org_a, thread_id="another-thread", member=_ALICE, since=since, request_id=a) == []
    assert pending_ask.approvals_since(
        w.org_b, thread_id=w.t_alice, member=_ALICE, since=since, request_id=a) == []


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


async def test_a_mail_sent_late_yesterday_never_locks_out_a_new_card(email) -> None:
    """Review of a2d71d65, P1, on the real rows: card A sends late on Monday.
    On Tuesday card B of the same mail parks and is pressed late. B sends
    once. Mutation: no takeover of an old late claim."""
    a = await _parked_plain(email)
    assert (await _press(email, a))["card"]["action"] == "send"
    _age_marks(email)
    b = await _parked_plain(email, detail="From Work · Plant visit (Tuesday)")
    out = await _press(email, b)
    assert out is not None and out["card"]["action"] == "send"
    assert len(email["sends"].mails) == 2


@pytest.mark.parametrize("how", ["raise", "timeout"])
async def test_a_fault_of_the_twin_read_keeps_the_real_row_parked(
    email, monkeypatch, how: str,
) -> None:
    """Task 5668 on the real table: a fault of the twin read gives a 503 and
    moves no row. The next press runs the real read and sends once. Mutation:
    ask ``twin_ran`` again, and the row closes."""
    rid = await _parked_plain(email)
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

    rid = await _parked_plain(email)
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
