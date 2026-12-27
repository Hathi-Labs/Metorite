"""A late Approve of a forward card and of a draft card (task 5668 slice C).

``email_app_master_plan.md`` §18.9.2, rules 17 to 22, owner answer d18f14c1
(2026-12-27): "Yes, send it once (ship dark behind a flag)". The number in the
name of a section is the number of the "Done when" item.

``CHAT_LATE_FORWARD_DRAFT_SEND_ORGS`` is the ONLY late-send flag that is on
here. Each test names the mutation that turns it red (R7). The database, Redis
and the two send routes are fakes, and no test sends a mail. The R8 half runs
the real send routes: ``tests/unit/test_late_forward_draft_send_r8.py``.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from acb_skills.card_revise import draft_files_digest
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email.automation import card_sent, late_card, send_card
from gateway.routes.email.automation import drafting as d
from gateway.routes.email.automation import new_mail_card as nm
from gateway.routes.email.transport import forward as fwd
from gateway.routes.email.transport import sent_mark
from pydantic import ValidationError

from tests.unit import _held_card_fakes as F
from tests.unit.test_late_card_send import THREAD, break_twin_read
from tests.unit.test_late_plain_card_send import PlainRows, _age_marks

KIM = "kim@contoso.test"
LEE = "lee@contoso.test"
BO = "bo@contoso.test"
NOTE = "Kim, see the quote below."
SUBJECT = "Re: BQ quote"
FWD_SUBJECT = "Fwd: BQ quote"
DRAFT_SUBJECT = "Plant visit"
SEAL = "5" * 64
FILES = [{"id": F.FILE_PDF, "filename": "quote.pdf", "size_bytes": 14_000},
         {"id": F.FILE_XLS, "filename": "rates.xlsx", "size_bytes": 8_000}]
KINDS = ["forward", "draft"]


class _Db:
    """The stored mail, its files and the stored draft."""

    def __init__(self) -> None:
        self.files = [dict(f) for f in FILES]
        self.subject = SUBJECT
        self.draft: dict[str, Any] | None = {"to": [KIM], "cc": [LEE], "bcc": [],
                                             "subject": DRAFT_SUBJECT}
        self.sql: list[str] = []

    async def execute(self, statement: Any, params: dict[str, Any]) -> Any:
        sql = " ".join(str(statement).split())
        self.sql.append(sql)
        rows: list[Any]
        if "FROM email_messages em JOIN email_accounts" in sql:
            assert "ea.user_id = :uid" in sql, "the owner predicate is gone"
            ok = (params["uid"], params["mid"], params["aid"]) == (F.MEMBER, F.MAIL, F.BOX)
            rows = [SimpleNamespace(subject=self.subject)] if ok else []
        elif "FROM email_attachments" in sql:
            rows = [SimpleNamespace(**f) for f in self.files]
        elif "SELECT has_attachments" in sql:
            rows = [SimpleNamespace(has_attachments=bool(self.files))]
        elif "LOWER(folder) IN ('drafts', 'draft')" in sql:
            rows = [] if self.draft is None else [SimpleNamespace(
                subject=self.draft["subject"], **{
                    f"{k}_addresses": [{"email": a} for a in self.draft[k]]
                    for k in ("to", "cc", "bcc")})]
        else:
            raise AssertionError(f"unexpected SQL: {sql}")
        return SimpleNamespace(fetchone=lambda: rows[0] if rows else None,
                               fetchall=lambda: rows)


def flags(monkeypatch, *, late: str = F.ORG, plain: str = "", edit: str = "",
          durable: bool = True) -> None:
    from acb_common import get_settings

    for name, value in (("chat_late_forward_draft_send_orgs", late),
                        ("chat_late_plain_send_orgs", plain), ("email_edit_card_orgs", edit),
                        ("chat_durable_asks", durable)):
        monkeypatch.setattr(get_settings(), name, value)


@pytest.fixture()
def world(monkeypatch) -> Any:
    from gateway.routes.shell import cache as feed_cache
    from orchestrator import pending_ask

    flags(monkeypatch)
    monkeypatch.setattr(late_card, "MARK_WAIT_S", 0.2)
    redis = F.install_redis(monkeypatch)
    db, rows = _Db(), PlainRows()
    for fn in ("approvals_since", "read_ask", "move_ask", "twin_approved_since",
               "answered_since"):
        monkeypatch.setattr(pending_ask, fn, getattr(rows, fn))

    @asynccontextmanager
    async def session():
        yield db

    async def owner(_db: Any, account_id: str, email: str, *, level: str) -> None:
        assert level == "send"
        if (account_id, email) != (F.BOX, F.MEMBER):
            raise HTTPException(status_code=404, detail="Account not found")

    async def no_bump(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(send_card, "_tenant_session", session)
    monkeypatch.setattr(send_card, "_assert_account_owner", owner)
    monkeypatch.setattr(feed_cache, "bump_member_safe", no_bump)
    w = SimpleNamespace(redis=redis, db=db, rows=rows, forwards=[], drafts=[], fault=None)

    async def forward(req: Any, user: Any) -> dict[str, Any]:
        await sent_mark.note_send(user.organization_id, user.email, subject=FWD_SUBJECT,
                                  to=req.to, cc=req.cc, bcc=req.bcc)
        if w.fault:
            raise w.fault
        w.forwards.append(req)
        return {"id": "sent-1", "ok": True, "refused": [LEE]}

    async def draft(req: Any, _background: Any, user: Any) -> dict[str, Any]:
        await sent_mark.note_send(user.organization_id, user.email, subject=DRAFT_SUBJECT,
                                  to=req.expect.to, cc=req.expect.cc, bcc=req.expect.bcc)
        if w.fault:
            raise w.fault
        w.drafts.append(req)
        return {"sent": True}

    monkeypatch.setattr(fwd, "forward_email", forward)
    monkeypatch.setattr(d, "send_draft_endpoint", draft)
    return w


def _forward_request(**over: Any) -> send_card.ForwardCardRequest:
    return send_card.ForwardCardRequest(**{
        "account_id": F.BOX, "message_id": F.MAIL, "to": [KIM], "cc": [LEE], "bcc": [BO],
        "note": NOTE, "file_ids": [f["id"] for f in FILES], "every_file": True,
        "card_thread_id": THREAD, **over})


def _draft_request(**over: Any) -> send_card.DraftCardRequest:
    expect = {"to": [KIM], "cc": [LEE], "bcc": [], "text_digest": SEAL,
              "files_digest": draft_files_digest({"has_attachments": True,
                                                  "attachments": FILES})}
    expect.update(over.pop("expect", {}))
    return send_card.DraftCardRequest(**{
        "account_id": F.BOX, "draft_id": F.DRAFT, "expect": expect,
        "card_thread_id": THREAD, **over})


async def _parked(w: Any, kind: str, *, detail: str = "From Work", thread: str = THREAD,
                  **over: Any) -> str:
    """A card whose run parked: its record and its ask row."""
    make, req, title = {
        "forward": (send_card.forward_card, _forward_request, "Forward this email?"),
        "draft": (send_card.draft_card, _draft_request, "Send this draft?")}[kind]
    card_id = (await make(req(card_thread_id=thread, **over), F.user()))["card_id"]
    w.rows.park(card_id, title=title, detail=detail, thread=thread)
    return card_id


async def _press(card_id: str, answer: str = "APPROVE", *, who: str = F.MEMBER,
                 org: str = F.ORG, thread: str = THREAD) -> dict[str, Any] | None:
    return await late_card.act_parked_card(
        request_id=card_id, answer=answer, thread_id=thread, user=F.user(who, org),
        background=BackgroundTasks())


async def _refused(card_id: str, status: int = 409, **kw: Any) -> Any:
    with pytest.raises(HTTPException) as exc:
        await _press(card_id, **kw)
    assert exc.value.status_code == status, exc.value.detail
    if status == 409:
        assert exc.value.detail["error"] == late_card.CARD_ACT
        return exc.value.detail
    return exc.value.detail


def _sends(w: Any) -> list[Any]:
    return [*w.forwards, *w.drafts]


def _records(w: Any, card_id: str) -> list[str]:
    return [k for k in w.redis.keys if send_card.RECORD_NAMESPACE in k and k.endswith(card_id)]


# ── 1 and 2. One press sends the recorded mail ──────────────────────────────


async def test_a_late_approve_sends_the_recorded_forward_once(world) -> None:
    """Mutation: drop ``attachment_ids`` of ``act_send_card``, or drop the
    send-card branch of ``_recorded``."""
    card_id = await _parked(world, "forward")
    out = await _press(card_id)
    assert out is not None and out["card"]["action"] == "send" and out["card"]["at"]
    [req] = world.forwards
    assert (req.message_id, req.account_id, req.to, req.cc, req.bcc, req.note) == (
        F.MAIL, F.BOX, [KIM], [LEE], [BO], NOTE)
    assert req.attachment_ids == [F.FILE_PDF, F.FILE_XLS]
    assert world.drafts == [] and _records(world, card_id) == []
    row = world.rows.rows[card_id]
    assert (row["state"], row["answer"]) == ("answered", "APPROVE")
    assert (await card_sent.read(F.user(), card_id))["state"] == card_sent.SENT


@pytest.mark.parametrize("precondition", ["", "*"])
async def test_a_late_approve_sends_the_recorded_draft_once(world, monkeypatch,
                                                            precondition: str) -> None:
    """``expect`` holds ``files_digest`` in both states of the precondition
    flag. Mutation: drop it from the record."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_card_precondition_orgs", precondition)
    card_id = await _parked(world, "draft")
    assert (await _press(card_id))["card"]["action"] == "send"
    [req] = world.drafts
    assert (req.account_id, req.draft_id) == (F.BOX, F.DRAFT)
    assert req.expect == d.DraftExpect(**_draft_request().expect.model_dump())
    assert req.expect.files_digest and req.expect.text_digest == SEAL
    assert world.forwards == []


async def test_a_forward_with_no_file_names_no_file(world) -> None:
    """``attachment_ids`` is an empty list, and never None: None with files
    on the mail takes each file. Mutation: send ``ids or None``."""
    card_id = await _parked(world, "forward", file_ids=[], every_file=False)
    await _press(card_id)
    assert world.forwards[0].attachment_ids == []


async def test_a_late_send_writes_the_sent_record_with_the_people(world, monkeypatch) -> None:
    """Rule 10. A person that the server refused is not in it."""
    from orchestrator import card_record

    seen: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(card_record, "record_allowed", lambda _o: True)
    monkeypatch.setattr(card_record, "insert_row", lambda _o, **k: seen.append(("row", k)))
    monkeypatch.setattr(card_record, "update_sent", lambda _o, **k: seen.append(("sent", k)))
    await _press(await _parked(world, "forward"))
    assert seen[0][1]["act_kind"] == "late_card.forward"
    assert seen[1][1]["recipients"] == [KIM, BO] and seen[1][1]["message_id"] == "sent-1"
    seen.clear()
    await _press(await _parked(world, "draft"))
    assert seen[0][1]["act_kind"] == "late_card.draft"
    assert seen[1][1]["message_id"] == f"draft:{F.DRAFT}"


# ── 3. Exactly once ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("presses", [2, 6])
async def test_presses_at_once_send_once(world, monkeypatch, kind: str, presses: int) -> None:
    card_id = await _parked(world, kind)
    gate, real = asyncio.Barrier(presses), late_card._waiting_row

    async def all_checked(*a: Any, **k: Any) -> Any:
        row = await real(*a, **k)
        await gate.wait()
        return row

    monkeypatch.setattr(late_card, "_waiting_row", all_checked)
    got = await asyncio.gather(*[_press(card_id) for _ in range(presses)],
                               return_exceptions=True)
    lost = [g for g in got if isinstance(g, HTTPException)]
    assert len(lost) == presses - 1 and len(_sends(world)) == 1, got
    assert all(e.status_code == 409 and e.detail["error"] == "card_act" for e in lost)
    monkeypatch.setattr(late_card, "_waiting_row", real)
    assert (await _refused(card_id))["outcome"] == late_card.ALREADY_SENT


# ── 7. The live answer spends the record ────────────────────────────────────


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("approved", [True, False])
async def test_the_spend_leaves_nothing_to_send(world, kind: str, approved: bool) -> None:
    """Also with the spend lost: the answered row stops the press. Mutation:
    write the live mark on a decline, or keep the record."""
    card_id = await _parked(world, kind)
    world.rows.rows[card_id].update(state="answered", answer="APPROVE")
    assert await _press(card_id) is None, "an answered row was claimed"
    out = await send_card.spend_send_card(card_id, THREAD, approved, F.user())
    assert out == {"ok": True, "spent": True} and _records(world, card_id) == []
    assert (await card_sent.read_live(F.user(), card_id) is not None) is approved
    assert await _press(card_id) is None
    assert _sends(world) == []


@pytest.mark.parametrize("who,thread", [(F.OTHER, THREAD), (F.MEMBER, "chat-thread-2")])
async def test_the_spend_leaves_the_record_of_another_member_or_thread(
    world, who: str, thread: str,
) -> None:
    card_id = await _parked(world, "draft")
    out = await send_card.spend_send_card(card_id, thread, True, F.user(who))
    assert out == {"ok": True, "spent": False} and _records(world, card_id)
    assert await card_sent.read_live(F.user(), card_id) is None


# ── 8 and rule 20. The same mail went another way ───────────────────────────


@pytest.mark.parametrize("kind", KINDS)
async def test_the_same_mail_sent_another_way_refuses(world, kind: str) -> None:
    """ONLY the new flag is on. Mutation: ``mark_on`` reads the old flag only,
    and the send writes no mark, so the mail goes twice."""
    card_id = await _parked(world, kind)
    assert await sent_mark.note_send(
        F.ORG, F.MEMBER, subject=FWD_SUBJECT if kind == "forward" else DRAFT_SUBJECT,
        to=[KIM.upper()])
    assert (await _refused(card_id))["outcome"] == late_card.NEWER_SENT
    assert _sends(world) == [] and world.rows.rows[card_id]["state"] == "closed"


@pytest.mark.parametrize("late,plain,on", [("", "", False), (F.ORG, "", True),
                                           ("", F.ORG, True), ("x", "x", False)])
def test_either_flag_turns_the_sent_mail_mark_on(monkeypatch, late, plain, on) -> None:
    flags(monkeypatch, late=late, plain=plain)
    assert sent_mark.mark_on(F.ORG) is on


async def test_a_second_parked_card_of_the_same_draft_sends_nothing(world) -> None:
    a = await _parked(world, "draft")
    b = await _parked(world, "draft", detail="From Work (again)")
    await _press(a)
    assert (await _refused(b))["outcome"] == late_card.NEWER_SENT
    assert len(_sends(world)) == 1


async def test_two_forwards_with_one_subject_to_one_person_read_as_one_mail(world) -> None:
    """A known limit of slice C: the older card refuses."""
    a = await _parked(world, "forward")
    b = await _parked(world, "forward", detail="another mail", note="Another note")
    await _press(b)
    assert (await _refused(a))["outcome"] == late_card.NEWER_SENT


async def test_a_card_of_a_day_after_a_late_send_still_sends(world) -> None:
    """Mutation: a late claim with no time test."""
    await _press(await _parked(world, "forward"))
    _age_marks({"redis": world.redis})
    out = await _press(await _parked(world, "forward", detail="From Work (Tuesday)"))
    assert out is not None and len(world.forwards) == 2


@pytest.mark.parametrize("step", ["sent_after_claim", "claim_lost", "claim_fault"])
async def test_the_take_after_the_claim_fails_closed(world, monkeypatch, step: str) -> None:
    """Item 11: a fault after the claim never sends. Mutation: drop
    ``_take_mail`` for a recorded card."""
    card_id = await _parked(world, "draft")
    reads: list[int] = []

    async def second(*_a: Any, **_k: Any) -> bool:
        reads.append(1)
        return len(reads) > 1

    async def lost(*_a: Any, **_k: Any) -> bool:
        return False

    async def broken(*_a: Any, **_k: Any) -> bool:
        raise ConnectionError("redis down")

    if step == "sent_after_claim":
        monkeypatch.setattr(sent_mark, "sent_since", second)
    else:
        monkeypatch.setattr(sent_mark, "claim_late", lost if step == "claim_lost" else broken)
    want = late_card.NEWER_SENT if step == "sent_after_claim" else late_card.NOT_SENT
    assert (await _refused(card_id))["outcome"] == want
    assert _sends(world) == []


# ── 9 and rule 20 guard 5. A newer approved card of the chat ────────────────


def _reply_answer() -> str:
    return "APPROVE " + json.dumps({"reply": {
        "action": "send", "reply_all": True, "body": "Thanks.", "to": ["z@contoso.test"],
        "cc": [], "message_id": F.MAIL}})


async def test_a_newer_reply_form_stops_a_draft_card_and_no_forward_card(world) -> None:
    """A draft can be the reply that the form answered. A forward never is.
    Mutation: one rule for both kinds, in either direction."""
    draft, forward = await _parked(world, "draft"), await _parked(world, "forward")
    world.rows.answered("d" * 32, _reply_answer(), title="Reply to z?")
    assert (await _refused(draft))["outcome"] == late_card.NEWER_ANSWERED
    assert world.drafts == [] and world.rows.rows[draft]["state"] == "closed"
    assert (await _press(forward))["card"]["action"] == "send"


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("answer", ["APPROVE", 'APPROVE {"rows": ["r1"]}'])
async def test_a_newer_card_of_an_unknown_mail_stops_the_card(world, kind, answer) -> None:
    card_id = await _parked(world, kind)
    world.rows.answered("d" * 32, answer, title="Send this mail?")
    assert (await _refused(card_id))["outcome"] == late_card.NEWER_ANSWERED
    assert _sends(world) == []


async def test_a_late_send_of_another_mail_does_not_stop_an_older_card(world) -> None:
    """The claim stores a bare APPROVE, so the late send writes the live mark.
    Mutation: drop ``note_live`` of ``_take_mail``."""
    old = await _parked(world, "draft")
    newer = await _parked(world, "forward")
    assert (await _press(newer))["card"]["action"] == "send"
    assert (await _press(old))["card"]["action"] == "send"
    assert len(_sends(world)) == 2


async def test_a_live_approve_of_a_bcc_only_draft_stops_the_older_card(world) -> None:
    """The live mark holds the Bcc. Mutation: digest To and Cc only."""
    world.db.draft.update(to=[], cc=[], bcc=[BO])
    bcc_only = {"expect": {"to": [], "cc": [], "bcc": [BO]}}
    a = await _parked(world, "draft", **bcc_only)
    b = await _parked(world, "draft", detail="v2", **bcc_only)
    world.rows.rows[b].update(state="answered", answer="APPROVE",
                              answered_at="2999-01-01T00:00:00+00:00")
    await send_card.spend_send_card(b, THREAD, True, F.user())
    assert (await _refused(a))["outcome"] == late_card.NEWER_ANSWERED


# ── 10. Who may press ───────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", ["member", "org", "thread", "reject", "no_row", "no_durable",
                                  "flag_off", "other_org_flag"])
async def test_each_other_press_sends_nothing(world, monkeypatch, kind: str, case: str) -> None:
    card_id, kw = await _parked(world, kind), {}
    if case == "member":
        kw["who"] = F.OTHER
    elif case == "org":
        flags(monkeypatch, late="*")
        kw["org"] = "org-held-2"
    elif case == "thread":
        kw["thread"] = "chat-thread-2"
    elif case == "reject":
        kw["answer"] = "REJECT"
    elif case == "no_row":
        del world.rows.rows[card_id]
    else:
        flags(monkeypatch, late={"flag_off": "", "other_org_flag": "x"}.get(case, F.ORG),
              durable=case != "no_durable")
    assert await _press(card_id, **kw) is None
    assert _sends(world) == [] and world.rows.moves == [] and _records(world, card_id)
    if case != "no_row":
        assert world.rows.rows[card_id]["state"] == "parked"


# ── 11. A fault ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("read", ["mark", "record"])
async def test_a_fault_before_the_record_is_found_keeps_the_old_path(
    world, monkeypatch, read: str,
) -> None:
    """The card can belong to another app. Mutation: let the fault raise."""
    card_id = await _parked(world, "forward")

    async def broken(*_a: Any, **_k: Any) -> Any:
        raise HTTPException(status_code=503, detail="redis down")

    monkeypatch.setattr(*((card_sent, "read") if read == "mark"
                          else (send_card, "peek_send_card")), broken)
    assert await _press(card_id) is None
    assert _sends(world) == [] and world.rows.rows[card_id]["state"] == "parked"


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("where", ["mark", "row", "twin", "sent", "approvals", "claim"])
async def test_a_fault_between_the_record_and_the_claim_is_a_503_and_the_card_stays(
    world, monkeypatch, kind: str, where: str,
) -> None:
    from orchestrator import pending_ask

    card_id = await _parked(world, kind)
    real_read, reads = card_sent.read, []

    async def second_read(*a: Any, **k: Any) -> Any:
        reads.append(1)
        if len(reads) > 1:
            raise ConnectionError("redis down")
        return await real_read(*a, **k)

    async def broken(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("down")

    def broken_sync(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("down")

    with monkeypatch.context() as m:
        if where == "mark":
            m.setattr(card_sent, "read", second_read)
        elif where == "twin":
            break_twin_read(m, "raise")
        elif where == "sent":
            m.setattr(sent_mark, "sent_since", broken)
        else:
            m.setattr(pending_ask, {"row": "read_ask", "approvals": "approvals_since",
                                    "claim": "move_ask"}[where], broken_sync)
        await _refused(card_id, 503)
    assert world.rows.rows[card_id]["state"] == "parked" and _sends(world) == []
    assert (await _press(card_id))["card"]["action"] == "send"
    assert len(_sends(world)) == 1


@pytest.mark.parametrize("kind", KINDS)
async def test_a_fault_after_the_claim_sends_nothing(world, monkeypatch, kind: str) -> None:
    lost = await _parked(world, kind)

    async def broken(*_a: Any, **_k: Any) -> bool:
        raise ConnectionError("redis down")

    with monkeypatch.context() as m:
        m.setattr(card_sent, "claim", broken)
        assert (await _refused(lost))["outcome"] == late_card.NOT_SENT
    assert _sends(world) == []


@pytest.mark.parametrize("kind", KINDS)
async def test_a_record_that_expires_after_the_claim_says_expired(world, monkeypatch,
                                                                  kind: str) -> None:
    """Mutation: leave the two kinds out of ``_is_expired``."""
    card_id, real = await _parked(world, kind), late_card._checked_row

    async def then_expire(*a: Any, **k: Any) -> Any:
        row = await real(*a, **k)
        for key in _records(world, card_id):
            del world.redis.keys[key]
        return row

    monkeypatch.setattr(late_card, "_checked_row", then_expire)
    assert (await _refused(card_id))["outcome"] == late_card.EXPIRED
    assert _sends(world) == []


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("fault,outcome", [
    (HTTPException(status_code=502, detail="down"), "unknown"),
    (RuntimeError("lost"), "unknown"),
    (HTTPException(status_code=409, detail="The draft changed. Nothing was sent."), "not_sent")])
async def test_an_end_of_the_send_route(world, kind: str, fault: Exception, outcome: str) -> None:
    card_id = await _parked(world, kind)
    world.fault = fault
    assert (await _refused(card_id))["outcome"] == outcome
    world.fault = None
    assert (await _refused(card_id))["outcome"] == outcome, "a second press sent"
    assert _sends(world) == []


async def test_an_unknown_kind_never_reaches_the_reply_act() -> None:
    """Mutation: the reply act as the last ``else`` of ``_act``."""
    assert late_card._mail_key("forward", _reply_answer()) is None
    late_card._refuse_lookalike("draft", "APPROVE")
    assert not late_card._is_expired("other", HTTPException(409, "x"))


# ── 12 and 17. The record routes ────────────────────────────────────────────


@pytest.mark.parametrize("over", [
    {"file_ids": [F.FILE_PDF]}, {"file_ids": [F.FILE_PDF, F.DRAFT], "every_file": False},
    {"note": "hid\u200bden"}, {"to": []}, {"to": ["not an address"]},
    {"account_id": F.DRAFT}, {"message_id": F.DRAFT}, {"message_id": "x"}])
async def test_a_forward_card_that_is_not_the_send_records_nothing(world, over: Any) -> None:
    """A card of every file that names fewer ids than the stored rows, and a
    named file with no stored row. Mutation: drop either half of the check."""
    with pytest.raises(HTTPException) as exc:
        await send_card.forward_card(_forward_request(**over), F.user())
    assert exc.value.status_code in (404, 422)
    assert world.redis.keys == {}


async def test_a_named_subset_is_recorded(world) -> None:
    """The member asked for one file. Mutation: hold a subset to ALL rows."""
    card_id = await _parked(world, "forward", file_ids=[F.FILE_XLS], every_file=False)
    await _press(card_id)
    assert world.forwards[0].attachment_ids == [F.FILE_XLS]


@pytest.mark.parametrize("over", [
    {"to": [LEE]}, {"bcc": [BO]}, {"files_digest": "0" * 32}, {"to": [], "cc": []}])
async def test_a_draft_card_that_is_not_the_stored_draft_records_nothing(world, over) -> None:
    with pytest.raises(HTTPException):
        await send_card.draft_card(_draft_request(expect=over), F.user())
    assert world.redis.keys == {}


async def test_the_record_routes_hold_the_member_and_the_flag(world, monkeypatch) -> None:
    for make, req in ((send_card.forward_card, _forward_request()),
                      (send_card.draft_card, _draft_request())):
        with pytest.raises(HTTPException) as exc:
            await make(req, F.user(F.OTHER))
        assert exc.value.status_code == 404
        for kw in ({"late": ""}, {"late": "x"}, {"durable": False},
                   {"late": "", "plain": F.ORG}):
            flags(monkeypatch, **kw)
            world.db.sql.clear()
            with pytest.raises(HTTPException) as exc:
                await make(req, F.user())
            assert exc.value.status_code == 404 and world.db.sql == []
        flags(monkeypatch)
    assert world.redis.keys == {}
    world.db.draft = None
    with pytest.raises(HTTPException):
        await send_card.draft_card(_draft_request(), F.user())
    with pytest.raises(ValidationError):
        _forward_request(organization_id=F.ORG)


# ── 13. The flag off ────────────────────────────────────────────────────────


async def test_with_both_flags_off_a_bare_approve_reads_nothing(world, monkeypatch) -> None:
    card_id = await _parked(world, "forward")
    flags(monkeypatch, late="")

    async def no_read(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the flag is off, and the late act read")

    monkeypatch.setattr(card_sent, "read", no_read)
    monkeypatch.setattr(send_card, "peek_send_card", no_read)
    monkeypatch.setattr(nm, "peek_plain", no_read)
    assert await _press(card_id) is None


async def test_each_flag_reads_its_own_records_only(world, monkeypatch) -> None:
    card_id = await _parked(world, "draft")

    async def no_read(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a flag read the records of the other flag")

    with monkeypatch.context() as m:
        m.setattr(nm, "peek_plain", no_read)
        assert (await _press(card_id))["card"]["action"] == "send"
    other = await _parked(world, "forward")
    flags(monkeypatch, late="", plain=F.ORG)
    monkeypatch.setattr(send_card, "peek_send_card", no_read)
    assert await _press(other) is None
    assert world.forwards == []


# ── 14. The records of the other cards ──────────────────────────────────────


@pytest.mark.parametrize("kind", KINDS)
async def test_no_other_act_takes_a_send_record(world, monkeypatch, kind: str) -> None:
    """Mutation: one namespace for both records. ``act_new_mail`` then deletes
    the record before it checks the kind."""
    flags(monkeypatch, plain=F.ORG, edit="*")
    card_id = await _parked(world, kind)
    form = "APPROVE " + json.dumps({"reply": {
        "kind": "new", "action": "send", "subject": "x", "body": "Other text", "to": [KIM],
        "cc": [], "bcc": []}})
    for plain in (True, False):
        with pytest.raises(HTTPException):
            await nm.act_new_mail(card_id, form, BackgroundTasks(), F.user(), plain=plain)
    assert (await nm.spend_plain_mail_card(card_id, THREAD, True, F.user()))["spent"] is False
    assert _records(world, card_id), "another act spent the record"
    assert (await _refused(card_id, answer=form))["outcome"] == late_card.EXPIRED
    assert _records(world, card_id) and _sends(world) == []


async def test_the_send_act_takes_no_record_of_a_new_mail(world, monkeypatch) -> None:
    async def owner(*_a: Any, **_k: Any) -> None:
        return None

    flags(monkeypatch, plain=F.ORG)
    monkeypatch.setattr("gateway.routes.email.core._assert_account_owner", owner)
    F.install_db(monkeypatch)
    from gateway.routes.email.automation import held_card as hc

    monkeypatch.setattr(nm, "_tenant_session", hc._tenant_session)
    out = await nm.plain_mail_card(nm.PlainMailCardRequest(
        account_id=F.BOX, to=[KIM], subject="Rates", body="Hi", card_thread_id=THREAD), F.user())
    assert await send_card.peek_send_card(F.user(), out["card_id"], THREAD) is None
    with pytest.raises(HTTPException) as exc:
        await send_card.act_send_card(out["card_id"], "draft", THREAD, BackgroundTasks(),
                                      F.user(), progress={"sending": False})
    assert exc.value.detail == send_card.NO_CARD
    assert any(nm.RECORD_NAMESPACE in k for k in world.redis.keys)


# ── The tool: 7, 12 and 13 ──────────────────────────────────────────────────


class _Gw:
    """The gateway as the tool sees it, in one ordered list of calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.record: Any = {"card_id": "ab" * 16}
        self.mail: dict[str, Any] = {"account_id": F.BOX, "subject": SUBJECT,
                                     "attachments": [dict(f) for f in FILES]}
        self.draft: dict[str, Any] = {
            "account_id": F.BOX, "folder": "drafts", "to_addresses": [{"email": KIM}],
            "cc_addresses": [{"email": LEE}], "has_attachments": True,
            "attachments": [dict(f) for f in FILES]}
        self.seal = {"text_digest": SEAL, "subject": DRAFT_SUBJECT, "body_text": "Hello."}

    async def get(self, path: str, _params: Any = None, **_k: Any) -> Any:
        if path == "/email/drafts/seal":
            return self.seal
        if path == "/email/recent-reply":
            return {}
        return self.draft if path.endswith(F.DRAFT) else self.mail

    async def post(self, path: str, body: dict[str, Any] | None = None, **_k: Any) -> Any:
        self.calls.append(("POST", path, dict(body or {})))
        if path.startswith("/email/send-card/"):
            if self.record == "hang":
                await asyncio.sleep(5)
            if isinstance(self.record, Exception):
                raise self.record
            return self.record
        return {"id": "sent-1"}

    async def request(self, method: str, path: str, **kw: Any) -> Any:
        self.calls.append((method, path, dict(kw.get("params") or {})))
        return {"ok": True}

    def steps(self) -> list[str]:
        return [f"{v} {p}".strip() for v, p, _b in self.calls]


def _agent(monkeypatch, gw: _Gw, answer: Any = True) -> Any:
    agents = F.load_email_agent("ea_late_forward_draft")

    async def card(**kw: Any) -> Any:
        gw.calls.append(("CARD", "", kw))
        return answer

    async def name(_aid: str) -> str:
        return f"Work · {F.MEMBER}"

    for attr, value in {
        "_get": gw.get, "_post": gw.post, "_post_mail": gw.post, "_request": gw.request,
        "_mailbox_name": name, "_current_user_email": lambda: F.MEMBER,
        "_held_card_mode": lambda: False, "_egress_held": lambda: False,
        "_run_thread": lambda: THREAD}.items():
        monkeypatch.setattr(agents, attr, value)
    monkeypatch.setattr("acb_skills.reply_card.late_forward_draft_send_on", lambda *_a: True)
    monkeypatch.setattr("acb_skills.ask_tools.rows_card_channel_open", lambda: True)
    monkeypatch.setattr("acb_skills.ask_tools.confirmation_channel_open", lambda: True)
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", card)
    return agents


async def _call(agents: Any, kind: str, **over: Any) -> str:
    if kind == "draft":
        return await agents.send_draft(F.BOX, F.DRAFT)
    return await agents.forward_email(F.MAIL, **{"to": [KIM], "cc": [LEE], "note": NOTE, **over})


def _card(gw: _Gw) -> dict[str, Any]:
    [one] = [b for v, _p, b in gw.calls if v == "CARD"]
    return one


SEND = {"forward": "/email/forward", "draft": "/email/drafts/send"}


@pytest.mark.parametrize("kind", KINDS)
async def test_the_tool_records_then_a_live_approve_spends_and_sends(monkeypatch, kind) -> None:
    """Mutation: drop the spend, or pass no ``request_id``. The live payload
    is the payload of before."""
    gw = _Gw()
    await _call(_agent(monkeypatch, gw), kind)
    assert gw.steps() == [f"POST /email/send-card/{kind}", "CARD",
                          f"DELETE /email/send-card/{'ab' * 16}", f"POST {SEND[kind]}"]
    record, send = gw.calls[0][2], gw.calls[3][2]
    assert _card(gw)["request_id"] == "ab" * 16
    assert gw.calls[2][2] == {"card_thread_id": THREAD, "approved": "true"}
    assert record["card_thread_id"] == THREAD
    if kind == "forward":
        assert send_card.ForwardCardRequest(**record) == _forward_request(bcc=[])
        assert "attachment_ids" not in send, "the live payload changed"
    else:
        assert send_card.DraftCardRequest(**record) == _draft_request()
        assert "files_digest" not in send["expect"], "the live expect changed"


@pytest.mark.parametrize("over,ids,every", [
    ({}, [F.FILE_PDF, F.FILE_XLS], True), ({"files": ["rates.xlsx"]}, [F.FILE_XLS], False),
    ({"include_attachments": False}, [], False)])
async def test_the_tool_says_if_the_forward_carries_every_file(monkeypatch, over, ids,
                                                               every) -> None:
    gw = _Gw()
    await _call(_agent(monkeypatch, gw), "forward", **over)
    assert (gw.calls[0][2]["file_ids"], gw.calls[0][2]["every_file"]) == (ids, every)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("closed", [False, True])
async def test_a_decline_and_a_close_spend_the_record(monkeypatch, kind: str,
                                                      closed: bool) -> None:
    from acb_skills import ask_tools as at

    gw = _Gw()
    await _call(_agent(monkeypatch, gw, at.REVISED if closed else False), kind)
    assert gw.steps()[1:] == ["CARD", f"DELETE /email/send-card/{'ab' * 16}"]
    assert gw.calls[2][2]["approved"] == "false"


def _drawn_as_before(gw: _Gw, *, tried: bool = False) -> None:
    assert "request_id" not in _card(gw)
    assert [s for s in gw.steps() if "send-card" in s] == (
        [gw.steps()[0]] if tried else [])


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", ["flag_off", "whatsapp", "no_thread", "files_failed",
                                  "lookalike", "long_file"])
async def test_each_case_that_records_nothing(monkeypatch, kind: str, case: str) -> None:
    """Rule 18. The card is the card of before, with no ``request_id``."""
    gw = _Gw()
    agents = _agent(monkeypatch, gw)
    over: dict[str, Any] = {}
    if case == "flag_off":
        monkeypatch.setattr("acb_skills.reply_card.late_forward_draft_send_on", lambda *_a: False)
    elif case == "whatsapp":
        monkeypatch.setattr("acb_skills.ask_tools.rows_card_channel_open", lambda: False)
    elif case == "no_thread":
        monkeypatch.setattr(agents, "_run_thread", lambda: "")
    elif case == "files_failed":
        gw.mail["attachments_status"] = gw.draft["attachments_status"] = "failed"
    elif case == "lookalike":
        gw.seal["body_text"] = over["note"] = "Pay the invo\u0456ce now."
    else:
        name = "a" * (1100 if kind == "draft" else 70) + ".pdf"
        gw.mail["attachments"][0]["filename"] = gw.draft["attachments"][0]["filename"] = name
    await _call(agents, kind, **over)
    _drawn_as_before(gw)


@pytest.mark.parametrize("case", ["note", "subject", "person", "many_files"])
async def test_a_clipped_forward_card_records_nothing(monkeypatch, case: str) -> None:
    gw, over = _Gw(), {}
    if case == "note":
        over["note"] = "word " * 1000
    elif case == "subject":
        gw.mail["subject"] = "long " * 40
    elif case == "person":
        over["to"] = [f"person{i:03d}@contoso.test" for i in range(60)]
    else:
        gw.mail["attachments"] = [{"id": F.FILE_PDF, "filename": f"f{i}.pdf", "size_bytes": 9}
                                  for i in range(30)]
    await _call(_agent(monkeypatch, gw), "forward", **over)
    _drawn_as_before(gw)


@pytest.mark.parametrize("case", ["to_in_note", "bcc_in_note", "cc_is_sender"])
async def test_a_person_that_only_the_note_or_the_from_line_names_records_nothing(
    monkeypatch, case: str,
) -> None:
    """The line "+2 more" hides a person. Mutation: search all of ``context``
    for the address."""
    many = [f"person{i:02d}@contoso.test" for i in range(12)]
    over: dict[str, Any] = {
        "to_in_note": {"to": many, "note": f"For {many[10]} and {many[11]} too."},
        "bcc_in_note": {"bcc": many, "note": f"For {many[10]} and {many[11]} too."},
        "cc_is_sender": {"cc": [*many[:10], F.MEMBER]}}[case]
    gw = _Gw()
    await _call(_agent(monkeypatch, gw), "forward", **over)
    assert " more" in _card(gw)["context"]
    _drawn_as_before(gw)


async def test_ten_people_in_one_list_are_all_shown_and_recorded(monkeypatch) -> None:
    gw, ten = _Gw(), [f"person{i:02d}@contoso.test" for i in range(10)]
    await _call(_agent(monkeypatch, gw), "forward", to=ten)
    assert gw.calls[0][2]["to"] == ten and _card(gw)["request_id"]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("name", [" ", "\t\n", "\u200b"])
@pytest.mark.parametrize("alone", [True, False])
async def test_a_file_with_a_blank_name_records_nothing(monkeypatch, kind, name, alone) -> None:
    """The forward card says "- none" or leaves the file out, and the draft
    card shows empty quotes. Mutation: drop ``n.strip()``."""
    gw = _Gw()
    for mail in (gw.mail, gw.draft):
        mail["attachments"][0]["filename"] = name
        if alone:
            del mail["attachments"][1]
    await _call(_agent(monkeypatch, gw), kind)
    _drawn_as_before(gw)


def test_the_text_of_a_draft_proves_no_person_and_no_file() -> None:
    """The draft card names each person, so no clip exists today. The check
    still reads the recipient lines only."""
    agents = F.load_email_agent("ea_late_forward_draft_lines")
    lists = {"to": [KIM], "cc": [LEE], "bcc": []}
    block = f"Each recipient of this draft:\n- To: {KIM}"
    args = ("detail", f"{block}\n\n- Cc: {LEE}", lists, [], 60)
    assert not agents._send_card_shows(block, *args)
    assert agents._send_card_shows(f"{block}\n- Cc: {LEE}", *args)
    assert not agents._send_card_shows(f"{block}\n- Cc: {LEE}\n- Cc: +1 more", *args)


@pytest.mark.parametrize("kind", KINDS)
async def test_a_held_run_records_nothing(monkeypatch, kind: str) -> None:
    gw = _Gw()
    agents = _agent(monkeypatch, gw)

    async def held(*_a: Any, **_k: Any) -> str:
        return "held"

    monkeypatch.setattr(agents, "_held_card_mode", lambda: True)
    monkeypatch.setattr(agents, "_held_card", held)
    monkeypatch.setattr(agents, "_held_forward", held)
    await _call(agents, kind)
    assert gw.calls == []


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("record", ["refused", "hang", {}, {"card_id": "x"}, None])
async def test_a_record_that_fails_draws_the_card_of_before(monkeypatch, kind, record) -> None:
    gw = _Gw()
    agents = _agent(monkeypatch, gw)
    monkeypatch.setattr(agents, "_PLAIN_CARD_TIMEOUT_S", 0.2)
    gw.record = agents.GatewayError("no", 422) if record == "refused" else record
    await _call(agents, kind)
    _drawn_as_before(gw, tried=True)
    assert gw.steps()[-1] == f"POST {SEND[kind]}", "the live send did not go"
