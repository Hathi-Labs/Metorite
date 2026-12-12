"""A late Approve of the PLAIN card of a new mail sends its mail once (task 6226).

``email_app_master_plan.md`` §18.9.2, owner answer cc21dfca (2026-12-12).
Production: a member asked the chat to mail 8 people, 2 of them in Cc. The org
was off ``EMAIL_EDIT_CARD_ORGS``, so ``send_email`` drew the plain card "Send
this email?". The card parked. Nine minutes later the member pressed Approve.
No late path took a plain card, so the browser sent APPROVE as a message, the
model drew a second card, and no mail went.

Now the plain card records its exact mail (``POST /email/new-card/plain``) under
its card id, and a late ``APPROVE`` sends exactly that record through the ONE
act of a new-mail card (``late_card.act_parked_card`` -> ``act_new_mail``).

What this file fences (R7). Each test names the mutation that turns it red.

1. A late Approve sends once, to each recorded person, with the recorded
   subject, text and files, with ``EMAIL_EDIT_CARD_ORGS`` off.
2. Exactly once: two presses at the same moment, and a second press.
3. An expired record sends nothing and says so. A record that is gone before
   the press keeps the old path, which sends nothing.
4. Another member, another org, another thread, a REJECT: no send.
5. A second card of the same mail, after a late send: refused.
6. A live Approve keeps the tool's own send, spends the record, and a later
   press sends nothing. A record that cannot be written draws the card of
   before. A reply records nothing.
7. The record route binds the org and the member from the session.

The database, Redis and the provider are fakes. No test sends a mail. The R8
half: ``tests/unit/test_late_plain_card_send_r8.py``.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email.automation import card_sent, late_card
from gateway.routes.email.automation import held_card as hc
from gateway.routes.email.automation import new_mail_card as nm
from pydantic import ValidationError

from tests.unit import _held_card_fakes as F
from tests.unit.test_late_card_send import THREAD, Rows

#: Eight people in To and two in Cc, as in the production report. Synthetic.
TO = [f"p{i}@contoso.test" for i in range(1, 9)]
CC = ["cc1@contoso.test", "cc2@contoso.test"]
SUBJECT = "Plant visit on Friday"
TEXT = "Hello all,\n\nThe visit starts at 10:00. **Bring your badge.**\n"
#: Review P3: a hard break (two spaces at a line end) and a fenced block with
#: two blank lines. The cleaning of a form card would change both.
TEXT_EXACT = ("Line one  \nLine two  \n\n```\ncode a\n\n\ncode b\n```\n\nBye  \n")
DIGEST = "a" * 64
SHARED = [{"ref": "knowledge:page-1", "digest": DIGEST}]


class PlainRows(Rows):
    """The ask rows, with the question column and the read of the plain cards
    that the member approved live (``pending_ask.plain_approved_since``)."""

    def park(self, rid: str, **kw: Any) -> None:  # type: ignore[override]
        super().park(rid, **kw)
        self.rows[rid]["question"] = self.rows[rid]["payload"]["title"]

    def plain_approved_since(self, org: str, *, thread_id: str, member: str, since: str,
                             request_id: str, titles: tuple[str, ...]) -> list[dict[str, Any]]:
        return [{"request_id": r["request_id"], "answered_at": r["answered_at"]}
                for r in self.rows.values()
                if r["state"] == "answered" and r["thread_id"] == thread_id
                and r["actor_email"] == member and r["request_id"] != request_id
                and r.get("answered_at", "") > since
                and str(r.get("answer") or "").strip().upper() == "APPROVE"
                and r.get("question") in titles]


@pytest.fixture()
def world(monkeypatch) -> dict[str, Any]:
    """The late act of a plain card: ``CHAT_LATE_PLAIN_SEND_ORGS`` on, and
    ``EMAIL_EDIT_CARD_ORGS`` OFF."""
    from acb_common import get_settings
    from gateway.routes.shell import cache as feed_cache
    from orchestrator import pending_ask

    F.flag_on(monkeypatch)
    monkeypatch.setattr(get_settings(), "email_edit_card_orgs", "")
    monkeypatch.setattr(get_settings(), "chat_late_plain_send_orgs", F.ORG)
    monkeypatch.setattr(get_settings(), "chat_durable_asks", True)
    monkeypatch.setattr(late_card, "MARK_WAIT_S", 0.2)
    redis = F.install_redis(monkeypatch)
    db = F.install_db(monkeypatch)
    sends = F.install_sends(monkeypatch)
    monkeypatch.setattr(nm, "_tenant_session", hc._tenant_session)
    rows = PlainRows()
    monkeypatch.setattr(pending_ask, "plain_approved_since", rows.plain_approved_since)
    monkeypatch.setattr(pending_ask, "read_ask", rows.read_ask)
    monkeypatch.setattr(pending_ask, "move_ask", rows.move_ask)
    monkeypatch.setattr(pending_ask, "twin_approved_since", rows.twin_approved_since)
    monkeypatch.setattr(pending_ask, "answered_since", rows.answered_since)

    async def no_bump(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(feed_cache, "bump_member_safe", no_bump)
    return {"redis": redis, "db": db, "sends": sends, "rows": rows}


def _request(**over: Any) -> nm.PlainMailCardRequest:
    fields: dict[str, Any] = dict(
        account_id=F.BOX, to=TO, cc=CC, subject=SUBJECT, body=TEXT,
        metorite_files=SHARED, card_thread_id=THREAD)
    fields.update(over)
    return nm.PlainMailCardRequest(**fields)


async def _parked_plain(world: dict[str, Any], *, detail: str = "From Work · Plant visit",
                        **over: Any) -> str:
    """A plain card whose run parked: its record and its ask row."""
    out = await nm.plain_mail_card(_request(**over), F.user())
    card_id = out["card_id"]
    world["rows"].park(card_id, title="Send this email?", detail=detail)
    return card_id


async def _press(card_id: str, answer: str = "APPROVE", *, who: str = F.MEMBER,
                 org: str = F.ORG, thread: str = THREAD) -> dict[str, Any] | None:
    return await late_card.act_parked_card(
        request_id=card_id, answer=answer, thread_id=thread,
        user=F.user(who, org), background=BackgroundTasks())


async def _refused(card_id: str) -> dict[str, Any]:
    with pytest.raises(HTTPException) as exc:
        await _press(card_id)
    assert exc.value.status_code == 409, exc.value.detail
    detail = exc.value.detail
    assert isinstance(detail, dict) and detail["error"] == late_card.CARD_ACT
    return detail


def _record_keys(world: dict[str, Any], card_id: str) -> list[str]:
    return [k for k in world["redis"].keys if "new-mail-card" in k and k.endswith(card_id)]


# ── 1. A late Approve sends the recorded mail once ──────────────────────────


async def test_a_late_approve_sends_exactly_the_recorded_mail_once(world) -> None:
    """Mutation: drop the plain branch of ``act_parked_card``, and the press
    takes the old path (None). Mutation: build the answer from anything but
    the record, and the people, the subject or the files differ."""
    card_id = await _parked_plain(world)
    out = await _press(card_id)
    assert out is not None and out["ok"] is True
    assert out["card"]["action"] == "send" and out["card"]["at"]
    [sent] = world["sends"].mails
    assert sent.to == TO and sent.cc == CC and not sent.bcc
    assert sent.subject == SUBJECT and sent.body_text == TEXT, "the text is not exact"
    assert sent.body_markdown is True and not sent.artifacts
    assert [(m.ref, m.digest) for m in sent.metorite_files] == [("knowledge:page-1", DIGEST)]
    row = world["rows"].rows[card_id]
    assert row["state"] == "answered"
    assert row["answer"] == nm.plain_answer({**json.loads(json.dumps(
        {"kind": "new-mail", "plain": True, "subject": SUBJECT, "body": TEXT,
         "to": TO, "cc": CC, "bcc": []}))}), "the claim stores the record's own answer"
    assert _record_keys(world, card_id) == [], "the act did not take the record"
    mark = await card_sent.read(F.user(), card_id)
    assert mark is not None and mark["state"] == card_sent.SENT


async def test_the_late_send_carries_the_text_exactly_as_the_card_showed_it(world) -> None:
    """Review P3: hard breaks and blank lines in a fenced block stay. The
    cleaning of a form card would drop them. Mutation: send ``checked_text``
    of the text from the plain act, or record the cleaned text."""
    card_id = await _parked_plain(world, body=TEXT_EXACT)
    [key] = _record_keys(world, card_id)
    assert json.loads(world["redis"].keys[key])["body"] == TEXT_EXACT
    assert (await _press(card_id))["card"]["action"] == "send"
    [sent] = world["sends"].mails
    assert sent.body_text == TEXT_EXACT


async def test_with_the_flag_off_a_bare_approve_reads_nothing(world, monkeypatch) -> None:
    """``CHAT_LATE_PLAIN_SEND_ORGS`` off: the old path, with no read of a mark
    or a record. Mutation: drop the flag test of ``act_parked_card``."""
    from acb_common import get_settings

    card_id = await _parked_plain(world)
    monkeypatch.setattr(get_settings(), "chat_late_plain_send_orgs", "")

    async def no_read(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the flag is off, and the late act read Redis")

    monkeypatch.setattr(card_sent, "read", no_read)
    monkeypatch.setattr(nm, "peek_plain", no_read)
    assert await _press(card_id) is None
    assert world["sends"].mails == [] and world["rows"].moves == []
    monkeypatch.setattr(get_settings(), "chat_late_plain_send_orgs", "another-org")
    assert await _press(card_id) is None
    assert world["sends"].mails == []


async def test_with_the_flag_off_the_record_route_records_nothing(world, monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_late_plain_send_orgs", "")
    with pytest.raises(HTTPException) as exc:
        await nm.plain_mail_card(_request(), F.user())
    assert exc.value.status_code == 404
    assert world["redis"].keys == {}


async def test_respond_input_sends_the_parked_plain_card_with_no_resend(
    world, monkeypatch,
) -> None:
    """The route reaches the late act BEFORE the old path for a bare APPROVE.
    Mutation: call the act after ``_late_answer_from_row``."""
    import types

    import gateway.routes.agent as routes_agent
    import orchestrator.answer_once as answer_once
    import orchestrator.stream_relay as relay
    from orchestrator import executor

    card_id = await _parked_plain(world)
    room = types.SimpleNamespace(can_send=True)
    monkeypatch.setattr(routes_agent, "_resolve_room", lambda *_a, **_k: room)
    monkeypatch.setattr(executor, "resolve_user_input", lambda *_a, **_k: False)

    async def nowhere(*_a: Any, **_k: Any) -> Any:
        return False

    async def no_mark(*_a: Any, **_k: Any) -> Any:
        return None

    async def old_path(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the old path resent APPROVE as a chat message")

    monkeypatch.setattr(relay, "dispatch_control", nowhere)
    monkeypatch.setattr(answer_once, "answered_by", no_mark)
    monkeypatch.setattr(routes_agent, "_late_answer_from_row", old_path)
    req = routes_agent.UserInputResponseRequest(
        request_id=card_id, answer="APPROVE", was_freeform=False, thread_id=THREAD)
    out = await routes_agent.respond_user_input(req, F.user())
    assert out["ok"] is True and out["card"]["action"] == "send"
    assert len(world["sends"].mails) == 1


# ── 2. Exactly once ─────────────────────────────────────────────────────────


async def test_two_presses_at_the_same_moment_send_once(world, monkeypatch) -> None:
    """Mutation: let ``move_ask`` move a row that left the waiting states."""
    card_id = await _parked_plain(world)
    gate = asyncio.Barrier(2)
    real = late_card._waiting_row

    async def both_checked(*a: Any, **k: Any) -> Any:
        row = await real(*a, **k)
        await gate.wait()
        return row

    monkeypatch.setattr(late_card, "_waiting_row", both_checked)
    got = await asyncio.gather(_press(card_id), _press(card_id), return_exceptions=True)
    wins = [g for g in got if isinstance(g, dict)]
    lost = [g for g in got if isinstance(g, HTTPException)]
    assert len(wins) == 1 and len(lost) == 1, got
    assert lost[0].detail["outcome"] in (late_card.SENDING, late_card.ALREADY_SENT)
    assert len(world["sends"].mails) == 1
    assert world["rows"].moves == [card_id]


async def test_a_second_press_says_already_sent(world) -> None:
    """The record is gone after the send, so the mark must answer first.
    Mutation: drop the mark read of ``_plain_mail_answer``, and the second
    press takes the old path, which resends APPROVE as a message."""
    card_id = await _parked_plain(world)
    first = await _press(card_id)
    detail = await _refused(card_id)
    assert detail["outcome"] == late_card.ALREADY_SENT
    assert detail["at"] == first["card"]["at"]
    assert len(world["sends"].mails) == 1


# ── 3. Expired ──────────────────────────────────────────────────────────────


async def test_a_record_that_expires_before_the_take_says_expired(world, monkeypatch) -> None:
    """The record goes between the checks and the act. Mutation: send when
    ``take_record`` finds nothing."""
    card_id = await _parked_plain(world)
    real = late_card._checked_row

    async def then_expire(*a: Any, **k: Any) -> Any:
        row = await real(*a, **k)
        for k2 in _record_keys(world, card_id):
            del world["redis"].keys[k2]
        return row

    monkeypatch.setattr(late_card, "_checked_row", then_expire)
    detail = await _refused(card_id)
    assert detail["outcome"] == late_card.EXPIRED
    assert world["sends"].mails == []


async def test_a_record_gone_before_the_press_keeps_the_old_path(world) -> None:
    """No record, so the card is not known as a mail card: the old path,
    which sends nothing. Mutation: send a bare APPROVE with no record."""
    card_id = await _parked_plain(world)
    for k in _record_keys(world, card_id):
        del world["redis"].keys[k]
    assert await _press(card_id) is None
    assert world["sends"].mails == [] and world["rows"].moves == []


async def test_a_redis_fault_keeps_the_old_path_for_a_bare_approve(world, monkeypatch) -> None:
    """A bare APPROVE of each plain card reads the record, so a fault must
    not turn every late Approve into a 503. Mutation: let the fault raise."""
    async def broken(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("redis down")

    card_id = await _parked_plain(world)
    monkeypatch.setattr(card_sent, "read", broken)
    assert await _press(card_id) is None
    assert world["sends"].mails == []


# ── 4. Who may press ────────────────────────────────────────────────────────


@pytest.mark.parametrize("case", ["another_member", "another_org", "another_thread",
                                  "reject", "lower_case", "flag_off", "no_row"])
async def test_each_other_press_sends_nothing(world, monkeypatch, case: str) -> None:
    """Mutation: drop the owner or the thread test of ``peek_plain``, or take
    any answer that is not ``APPROVE``."""
    from acb_common import get_settings

    card_id = await _parked_plain(world)
    kw: dict[str, Any] = {}
    if case == "another_member":
        kw["who"] = F.OTHER
    elif case == "another_org":
        kw["org"] = "org-held-2"
    elif case == "another_thread":
        kw["thread"] = "chat-thread-2"
    elif case == "reject":
        kw["answer"] = "REJECT"
    elif case == "lower_case":
        kw["answer"] = "approve please"
    elif case == "flag_off":
        monkeypatch.setattr(get_settings(), "chat_durable_asks", False)
    elif case == "no_row":
        del world["rows"].rows[card_id]
    assert await _press(card_id, **kw) is None
    assert world["sends"].mails == []
    assert world["rows"].moves == []
    assert _record_keys(world, card_id), "a refused press spent the record"


async def test_a_form_answer_never_sends_a_plain_record(world, monkeypatch) -> None:
    """A plain card showed no form, so a crafted form answer for its id sends
    nothing, even with the edit card on. Mutation: drop the ``plain`` test of
    ``act_new_mail``."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "email_edit_card_orgs", "*")
    card_id = await _parked_plain(world)
    mail = {"kind": "new", "action": "send", "subject": SUBJECT, "body": "Other text",
            "to": TO[:1], "cc": [], "bcc": []}
    with pytest.raises(HTTPException) as exc:
        await _press(card_id, "APPROVE " + json.dumps({"reply": mail}))
    assert exc.value.detail["outcome"] == late_card.EXPIRED
    assert world["sends"].mails == []


async def test_a_bare_approve_never_sends_a_form_record(world, monkeypatch) -> None:
    """A new-mail form card is not plain, so a bare APPROVE keeps the old
    path. Mutation: take any new-mail record in ``peek_plain``."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "email_edit_card_orgs", "*")
    monkeypatch.setattr(nm, "resolve_self", hc.resolve_self)
    out = await nm.new_mail_card(nm.NewMailCardRequest(
        account_id=F.BOX, to=[F.KNOWN], subject="Rates", body="Hi", card_thread_id=THREAD),
        F.user())
    world["rows"].park(out["card_id"])
    assert await _press(out["card_id"]) is None
    assert world["sends"].mails == []


# ── 5. A second card of the same mail ───────────────────────────────────────


@pytest.mark.parametrize("same_text", [True, False])
async def test_a_second_card_of_a_mail_sent_late_sends_nothing(world, same_text: bool) -> None:
    """Card A parks. The model draws card B of the same mail, and B parks too.
    A sends late. A press on B is refused: a twin of the same card text
    (``twin_ran``), or the same subject and people (``answered_since``).
    Mutation: store a bare APPROVE in A's row, and B sends again."""
    a = await _parked_plain(world)
    b = await _parked_plain(world, detail="From Work · Plant visit"
                            if same_text else "From Work · Plant visit (v2)",
                            body=TEXT if same_text else TEXT + "\n\nThanks.")
    assert (await _press(a))["card"]["action"] == "send"
    detail = await _refused(b)
    assert detail["outcome"] in (late_card.NEWER_SENT, late_card.NEWER_ANSWERED)
    if not same_text:
        assert detail["outcome"] == late_card.NEWER_SENT
    assert len(world["sends"].mails) == 1
    assert world["rows"].rows[b]["state"] == "closed"


# ── 6. The live Approve ─────────────────────────────────────────────────────


async def test_a_live_approve_leaves_nothing_that_a_late_press_can_send(world) -> None:
    """The live run took APPROVE: its row moved to ``answered`` and the tool
    spent the record. A later press sends nothing, and it sends nothing even
    when the spend failed. Mutation: let ``_waiting_row`` take an answered
    row, or skip the spend."""
    spent = await _parked_plain(world)
    kept = await _parked_plain(world)
    for rid in (spent, kept):
        world["rows"].rows[rid].update(state="answered", answer="APPROVE")
    out = await nm.spend_plain_mail_card(spent, THREAD, True, F.user())
    assert out == {"ok": True, "spent": True}
    assert _record_keys(world, spent) == []
    assert await card_sent.read_live(F.user(), spent) is not None, "no live mark"
    assert await _press(spent) is None
    assert await _press(kept) is None, "an answered row was claimed"
    assert world["sends"].mails == []


@pytest.mark.parametrize("who,thread", [(F.OTHER, THREAD), (F.MEMBER, "chat-thread-2")])
async def test_the_spend_route_leaves_a_record_of_another_member_or_thread(
    world, who: str, thread: str,
) -> None:
    """Review P2: the route reads first, and spends only the member's own
    plain record of the thread. Mutation: ``take_record`` before the check."""
    card_id = await _parked_plain(world)
    out = await nm.spend_plain_mail_card(card_id, thread, True, F.user(who))
    assert out == {"ok": True, "spent": False}
    assert _record_keys(world, card_id), "another member's call spent the record"
    assert await card_sent.read_live(F.user(), card_id) is None
    with pytest.raises(HTTPException) as exc:
        await nm.spend_plain_mail_card("not-an-id", THREAD, False, F.user())
    assert exc.value.status_code == 422


async def test_the_spend_route_leaves_a_form_record(world, monkeypatch) -> None:
    """A §18.10 form record shares the namespace. The plain spend never takes
    it. Mutation: drop the ``plain`` test of ``peek_plain``."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "email_edit_card_orgs", "*")
    monkeypatch.setattr(nm, "resolve_self", hc.resolve_self)
    out = await nm.new_mail_card(nm.NewMailCardRequest(
        account_id=F.BOX, to=[F.KNOWN], subject="Rates", body="Hi", card_thread_id=THREAD),
        F.user())
    spent = await nm.spend_plain_mail_card(out["card_id"], THREAD, True, F.user())
    assert spent == {"ok": True, "spent": False}
    assert _record_keys(world, out["card_id"]), "the plain spend took a form record"


# ── 5b. A newer plain card that the member approved live (review P1) ────────


async def _live_approved(world: dict[str, Any], *, mark: bool = True, **over: Any) -> str:
    """Card B: a plain card that the member approved LIVE. Its row holds a
    bare APPROVE, and the tool spent its record with ``approved``."""
    b = await _parked_plain(world, detail="From Work · Plant visit (v2)", **over)
    world["rows"].rows[b].update(state="answered", answer="APPROVE",
                                 answered_at=late_card_now())
    if mark:
        await nm.spend_plain_mail_card(b, THREAD, True, F.user())
    return b


def late_card_now() -> str:
    from tests.unit.test_late_card_send import _now

    return _now()


async def test_a_press_whose_mark_is_taken_sends_nothing(world, monkeypatch) -> None:
    """Review P3: the ``sending`` mark on the plain path. The claim of the
    mark loses (``SET NX`` finds a mark), so the press sends nothing, though
    it moved the row. Mutation: remove the ``card_sent.claim`` step."""
    card_id = await _parked_plain(world)

    async def lost(*_a: Any, **_k: Any) -> bool:
        return False

    monkeypatch.setattr(card_sent, "claim", lost)
    detail = await _refused(card_id)
    assert detail["outcome"] == late_card.NOT_SENT
    assert world["sends"].mails == []
    assert _record_keys(world, card_id), "a press with no mark took the record"


async def test_a_newer_plain_card_approved_live_stops_the_old_card(world) -> None:
    """The reviewer's and the verifier's order: park A, park B with another
    text, answer B with a bare APPROVE, spend B's record, press A. A sends
    nothing. Mutation: drop ``_refuse_live_plain``, and A sends the mail a
    second time."""
    a = await _parked_plain(world)
    await _live_approved(world, body=TEXT + "\nSee you there.")
    detail = await _refused(a)
    assert detail["outcome"] == late_card.NEWER_ANSWERED
    assert world["sends"].mails == []
    assert world["rows"].rows[a]["state"] == "closed"


async def test_a_newer_plain_card_with_no_live_mark_stops_the_old_card(world) -> None:
    """B was approved live, and its live mark is missing (the spend failed,
    or B was drawn with the flag off). Fail closed. Mutation: skip a row with
    no mark."""
    a = await _parked_plain(world)
    await _live_approved(world, mark=False, subject="Another topic", to=["z@contoso.test"],
                         cc=[])
    detail = await _refused(a)
    assert detail["outcome"] == late_card.NEWER_ANSWERED
    assert world["sends"].mails == []


async def test_a_newer_plain_card_of_another_mail_lets_the_old_card_send(world) -> None:
    """B is another mail: another subject and other people. Its live mark
    says so, and A still sends once. Mutation: refuse on any live row."""
    a = await _parked_plain(world)
    await _live_approved(world, subject="Quarterly numbers", to=["z@contoso.test"], cc=[])
    out = await _press(a)
    assert out is not None and out["card"]["action"] == "send"
    assert len(world["sends"].mails) == 1


async def test_a_newer_reply_card_does_not_stop_the_old_card(world) -> None:
    """A reply card says "Send this reply?", and a reply is another mail."""
    a = await _parked_plain(world)
    rid = "d" * 32
    world["rows"].park(rid, title="Send this reply?", detail="From Work · Re: x")
    world["rows"].rows[rid].update(state="answered", answer="APPROVE",
                                   answered_at=late_card_now())
    assert (await _press(a))["card"]["action"] == "send"


async def test_a_fault_of_the_live_read_keeps_the_card(world, monkeypatch) -> None:
    a = await _parked_plain(world)
    await _live_approved(world)

    async def broken(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr(card_sent, "read_live", broken)
    with pytest.raises(HTTPException) as exc:
        await _press(a)
    assert exc.value.status_code == 503
    assert world["rows"].rows[a]["state"] == "parked"
    assert world["sends"].mails == []


class _Gw:
    """The gateway as the tool sees it, in one ordered list of calls."""

    def __init__(self, record: Any = None) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.record = record if record is not None else {"card_id": "ab" * 16}

    async def post(self, path: str, body: dict[str, Any] | None = None, **_k: Any) -> Any:
        self.calls.append(("POST", path, dict(body or {})))
        if path == "/email/new-card/plain":
            if isinstance(self.record, Exception):
                raise self.record
            return self.record
        if path == "/email/send":
            return {"id": "sent-1"}
        raise AssertionError(f"unexpected POST {path}")

    async def request(self, method: str, path: str, **kw: Any) -> Any:
        assert method == "DELETE", method
        self.calls.append(("DELETE", path, dict(kw.get("params") or {})))
        return {"ok": True}


def _agent(monkeypatch, gw: _Gw, answer: Any = True) -> tuple[Any, list[dict[str, Any]]]:
    agents = F.load_email_agent("ea_late_plain_card")
    cards: list[dict[str, Any]] = []

    async def card(**kw: Any) -> Any:
        cards.append(kw)
        gw.calls.append(("CARD", "", {"request_id": kw.get("request_id")}))
        return answer

    async def name(_aid: str) -> str:
        return f"Work · {F.MEMBER}"

    async def no_note(*_a: Any) -> str:
        return ""

    async def no_rule(_aid: str, to: list[str], cc: list[str], _bcc: Any) -> Any:
        return cc, []

    monkeypatch.setattr(agents, "_post", gw.post)
    monkeypatch.setattr(agents, "_request", gw.request)
    monkeypatch.setattr("acb_skills.reply_card.late_plain_send_on", lambda *_a: True)
    monkeypatch.setattr(agents, "_current_user_email", lambda: F.MEMBER)
    monkeypatch.setattr(agents, "_mailbox_name", name)
    monkeypatch.setattr(agents, "_usual_mailbox_note", no_note)
    monkeypatch.setattr(agents, "_always_copy_cc", no_rule)
    monkeypatch.setattr(agents, "_held_card_mode", lambda: False)
    monkeypatch.setattr(agents, "_egress_held", lambda: False)
    monkeypatch.setattr(agents, "_edit_card_open", lambda: False)
    monkeypatch.setattr(agents, "_run_thread", lambda: THREAD)
    monkeypatch.setattr("acb_skills.ask_tools.reply_card_channel_open", lambda: True)
    monkeypatch.setattr("acb_skills.ask_tools.confirmation_channel_open", lambda: True)
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", card)
    return agents, cards


async def test_the_tool_records_the_card_then_a_live_approve_sends_as_before(
    monkeypatch,
) -> None:
    """The card takes the record's id, the live Approve spends the record
    BEFORE the tool's own send, and the send is the payload of before.
    Mutation: drop the spend, or pass no ``request_id``."""
    gw = _Gw()
    agents, cards = _agent(monkeypatch, gw)
    out = await agents.send_email(F.BOX, body=TEXT, to=TO, cc=CC, subject=SUBJECT)
    assert out.startswith("Sent email to ")
    assert [(v, p) for v, p, _ in gw.calls] == [
        ("POST", "/email/new-card/plain"), ("CARD", ""),
        ("DELETE", f"/email/new-card/plain/{'ab' * 16}"), ("POST", "/email/send")]
    record = gw.calls[0][2]
    send = gw.calls[3][2]
    assert gw.calls[2][2] == {"card_thread_id": THREAD, "approved": "true"}
    assert cards[0]["request_id"] == "ab" * 16
    assert cards[0]["title"] == late_card.PLAIN_SEND_TITLES[0], "the live check reads this title"
    assert record["card_thread_id"] == THREAD
    assert (record["to"], record["cc"], record["subject"], record["body"]) == (
        send["to"], send["cc"], send["subject"], send["body_text"])
    assert "request_id" not in send and "card_id" not in send


@pytest.mark.parametrize("answer", [False, None])
async def test_a_live_decline_spends_the_record_and_sends_nothing(monkeypatch, answer) -> None:
    gw = _Gw()
    agents, _cards = _agent(monkeypatch, gw, answer)
    await agents.send_email(F.BOX, body=TEXT, to=TO, subject=SUBJECT)
    assert [(v, p) for v, p, _ in gw.calls] == [
        ("POST", "/email/new-card/plain"), ("CARD", ""),
        ("DELETE", f"/email/new-card/plain/{'ab' * 16}")]
    assert gw.calls[2][2]["approved"] == "false", "a decline wrote a live mark"


@pytest.mark.parametrize("record", [
    "fault", {"card_id": "not-a-card-id"}, {}])
async def test_a_record_that_fails_draws_the_card_of_before(monkeypatch, record) -> None:
    """Mutation: let a failed record stop the card, or pass a bad id."""
    gw = _Gw()
    agents, cards = _agent(monkeypatch, gw)
    gw.record = agents.GatewayError("Email POST failed (503)", 503) if record == "fault" else record
    out = await agents.send_email(F.BOX, body=TEXT, to=TO, subject=SUBJECT)
    assert out.startswith("Sent email to ")
    assert "request_id" not in cards[0], "a card with no record took an id"
    assert [(v, p) for v, p, _ in gw.calls] == [
        ("POST", "/email/new-card/plain"), ("CARD", ""), ("POST", "/email/send")]


@pytest.mark.parametrize("case", ["no_thread", "no_channel", "flag_off", "workspace_file",
                                  "long_text", "long_subject", "many_people"])
async def test_each_card_that_cannot_send_late_records_nothing(monkeypatch, case: str) -> None:
    """No record, no call and no id: the card of before. A run with no chat
    card or no thread cannot park a card. The flag off changes nothing (review
    P3). A workspace file has no digest (review P3). A card that clips the
    text, the subject or the people did not show the whole mail. Mutation:
    record in each case."""
    gw = _Gw()
    agents, cards = _agent(monkeypatch, gw)
    kw: dict[str, Any] = {"body": TEXT, "to": TO, "subject": SUBJECT}
    if case == "no_thread":
        monkeypatch.setattr(agents, "_run_thread", lambda: "")
    elif case == "no_channel":
        monkeypatch.setattr("acb_skills.ask_tools.reply_card_channel_open", lambda: False)
    elif case == "flag_off":
        monkeypatch.setattr("acb_skills.reply_card.late_plain_send_on", lambda *_a: False)
    elif case == "workspace_file":
        async def fine(_refs: Any) -> None:
            return None

        monkeypatch.setattr(agents, "_unattachable_files", fine)
        kw["attachments"] = ["outputs/agenda.pdf"]
    elif case == "long_text":
        kw["body"] = "word " * 1000
    elif case == "long_subject":
        kw["subject"] = "S" * 150
    elif case == "many_people":
        kw["to"] = [f"person{i}@contoso.test" for i in range(60)]
    await agents.send_email(F.BOX, **kw)
    assert [(v, p) for v, p, _ in gw.calls] == [("CARD", ""), ("POST", "/email/send")]
    assert "request_id" not in cards[0]


async def test_a_reply_records_nothing(monkeypatch) -> None:
    """The plain REPLY card stays out of task 6226: it threads, and checks the
    head of its thread. Mutation: record a reply."""
    gw = _Gw()
    agents, cards = _agent(monkeypatch, gw)

    async def get(path: str, params: Any = None) -> Any:
        return {"account_id": F.BOX, "subject": "Rates", "from_address": F.KNOWN,
                "to_addresses": [F.MEMBER]}

    async def fill(orig: Any, rid: str, to: list[str], cc: list[str], subject: Any,
                   reply_all: bool) -> Any:
        return [F.KNOWN], [], "Re: Rates", []

    monkeypatch.setattr(agents, "_get", get)
    monkeypatch.setattr(agents, "_reply_fill", fill)
    monkeypatch.setattr(agents, "_thread_check_on", lambda: False)
    await agents.send_email(body="Thanks.", reply_to_email_id=F.MAIL)
    assert [(v, p) for v, p, _ in gw.calls] == [("CARD", ""), ("POST", "/email/send")]
    assert "request_id" not in cards[0]


# ── 7. The record route ─────────────────────────────────────────────────────


async def test_the_record_binds_the_session_and_the_ask_row_life(world) -> None:
    """Mutation: take the owner from the body, or write the record with 3700
    seconds."""
    card_id = await _parked_plain(world)
    [key] = _record_keys(world, card_id)
    rec = json.loads(world["redis"].keys[key])
    assert key.startswith(f"cc:{F.ORG}:new-mail-card:"), key
    assert rec["owner"] == F.MEMBER and rec["plain"] is True and rec["kind"] == "new-mail"
    assert rec["thread"] == THREAD and rec["to"] == TO and rec["cc"] == CC
    assert rec["metorite"] == SHARED and rec["artifacts"] == []
    assert rec["body"] == TEXT, "the record cleaned the text"
    assert world["redis"].ttls[key] == card_sent.card_record_ttl_s()


async def test_the_record_refuses_a_mailbox_of_another_member(world, monkeypatch) -> None:
    from gateway.routes.email import core

    async def not_yours(*_a: Any, **_k: Any) -> None:
        raise HTTPException(status_code=404, detail="Account not found")

    monkeypatch.setattr(core, "_assert_account_owner", not_yours)
    with pytest.raises(HTTPException) as exc:
        await nm.plain_mail_card(_request(), F.user())
    assert exc.value.status_code == 404
    assert world["redis"].keys == {}


async def test_the_record_needs_durable_asks_and_no_edit_card(world, monkeypatch) -> None:
    """Off ``CHAT_DURABLE_ASKS`` no card parks, so nothing records. The edit
    card flag is OFF in this world, and the route records."""
    from acb_common import get_settings

    assert (await nm.plain_mail_card(_request(), F.user()))["card_id"]
    monkeypatch.setattr(get_settings(), "chat_durable_asks", False)
    with pytest.raises(HTTPException) as exc:
        await nm.plain_mail_card(_request(), F.user())
    assert exc.value.status_code == 404


@pytest.mark.parametrize("over", [
    {"owner": F.OTHER}, {"organization_id": "org-held-2"}, {"plain": False},
    {"artifacts": [{"path": "outputs/agenda.pdf"}]}])
def test_the_record_takes_no_owner_org_or_kind_from_the_body(over: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _request(**over)


@pytest.mark.parametrize("over,status", [
    ({"to": []}, 422), ({"to": ["not an address"]}, 422),
    ({"subject": "Line\nbreak"}, 422), ({"body": "  "}, 422),
    ({"body": "Hi \u202e there"}, 422),
    ({"subject": " Rates "}, 422)])
async def test_the_record_refuses_what_the_act_would_refuse(world, over, status) -> None:
    with pytest.raises(HTTPException) as exc:
        await nm.plain_mail_card(_request(**over), F.user())
    assert exc.value.status_code == status
    assert world["redis"].keys == {}
