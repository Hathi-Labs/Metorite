"""A Send on a parked email card sends on the first press, once (task 5642).

``email_app_master_plan.md`` §18.9.2. Production: a member pressed Send on a
new-mail card after its run parked. ``respond-input`` answered the 409
``run_restarted``, the browser sent the answer as a chat message, and the next
run drew a NEW card. The first press sent nothing, and the old card read
"Approved".

What this file fences (R7). Each test names the mutation that turns it red.

1. The first press acts on the OLD card, through respond-input, with no
   resend and no new card. ``test_respond_input_*``, ``test_a_send_*``.
2. Exactly once: a second press and two presses at the same moment send
   once. The claim is the row move, and the loser never takes the record.
   ``test_*_once``, ``test_a_second_press_*``. The R8 half proves the claim
   on a real Postgres: ``test_late_card_send_r8.py``.
3. Fail closed: a gone record, a refusal, a mark that cannot be written and a
   row that cannot be read each send nothing. A fault after the send started
   says "unknown", never "nothing was sent". ``test_*_fails_closed``,
   ``test_a_fault_after_*``.
4. The words: each refusal is a 409 ``card_act`` that the browser never sends
   again. ``test_each_refusal_*``.
5. The log line of a send names the card id and the provider id only.
6. The record lives as long as the ask row. ``test_the_records_live_*``.
7. ``/email/new-card/act`` refuses a card that already sent (b), and
   ``/email/drafts/send`` takes one lock for each draft (d).

The database, Redis and the provider are fakes. No test sends a mail.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import threading
import types
from typing import Any

import pytest
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email.automation import card_sent, draft_claim, drafting, late_card
from gateway.routes.email.automation import held_card as hc
from gateway.routes.email.automation import new_mail_card as nm
from gateway.routes.email.automation import reply_card as rc

from tests.unit import _held_card_fakes as F

THREAD = "chat-thread-1"
TEXT = "Hi Kim,\n\nThe rates are attached."


def _answer(*, action: str = "send", to: tuple[str, ...] = (F.KNOWN,),
            cc: tuple[str, ...] = (F.COLLEAGUE,)) -> str:
    mail = {"kind": "new", "action": action, "subject": "Rates", "body": TEXT,
            "to": list(to), "cc": list(cc), "bcc": []}
    return "APPROVE " + json.dumps({"reply": mail})


def _reply_answer(message_id: str = F.MAIL) -> str:
    reply = {"action": "send", "reply_all": True, "body": "Thanks, Kim.",
             "to": [F.KNOWN], "cc": [], "message_id": message_id}
    return "APPROVE " + json.dumps({"reply": reply})


def _now() -> str:
    """A time of a row, as the store gives it: ISO, UTC, to the microsecond."""
    import time
    from datetime import UTC, datetime

    time.sleep(0.001)  # each row of a test gets its own time
    return datetime.now(UTC).isoformat()


class Rows:
    """The ask rows of ``chat_pending_ask``, with the one move of the real
    store: a move from a waiting state is atomic, so two moves win once."""

    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}
        self.lock = threading.Lock()
        self.moves: list[str] = []

    def park(self, rid: str, *, actor: str = F.MEMBER, thread: str = THREAD,
             state: str = "parked", kind: str = "confirmation",
             title: str = "Email to kim@contoso.test", detail: str = "From Work · Rates") -> None:
        self.rows[rid] = {"request_id": rid, "thread_id": thread, "actor_email": actor,
                          "kind": kind, "state": state, "asked_at": _now(),
                          "payload": {"request_id": rid, "title": title, "detail": detail}}

    def answered(self, rid: str, answer: str, **park: Any) -> None:
        """A newer card of the chat, answered live after the parked one."""
        self.park(rid, **park)
        self.rows[rid].update(state="answered", answer=answer, answered_at=_now())

    def twin_approved_since(self, org: str, member: str, row: dict[str, Any]) -> bool:
        """The SQL of ``pending_ask.twin_approved_since``, over these rows."""
        payload = row.get("payload") or {}
        if not payload.get("title") or not row.get("asked_at"):
            return True
        return any(
            r["request_id"] != row["request_id"] and r["state"] == "answered"
            and r["actor_email"] == member and str(r.get("answer") or "").startswith("APPROVE")
            and r.get("answered_at", "") > row["asked_at"]
            and r["payload"].get("title") == payload.get("title")
            and r["payload"].get("detail") == payload.get("detail")
            for r in self.rows.values())

    def answered_since(self, org: str, *, thread_id: str, member: str, since: str,
                       request_id: str) -> list[dict[str, Any]]:
        """The SQL of ``pending_ask.answered_since``, over these rows."""
        return [{"request_id": r["request_id"], "answer": r["answer"],
                 "answered_at": r["answered_at"]}
                for r in self.rows.values()
                if r["state"] == "answered" and r["thread_id"] == thread_id
                and r["actor_email"] == member and r["request_id"] != request_id
                and r.get("answered_at", "") > since
                and str(r.get("answer") or "").startswith("APPROVE ")]

    def read_ask(self, org: str, rid: str) -> dict[str, Any] | None:
        row = self.rows.get(rid)
        return dict(row) if row and row["state"] in ("open", "parked") else None

    def move_ask(self, org: str, rid: str, *, to: str, from_states: tuple[str, ...],
                 answer: str | None = None) -> dict[str, Any] | None:
        with self.lock:
            row = self.rows.get(rid)
            if row is None or row["state"] not in from_states:
                return None
            row["state"] = to
            row["answer"] = answer
            row["answered_at"] = _now()
            self.moves.append(rid)
            return dict(row)


@pytest.fixture()
def world(monkeypatch) -> dict[str, Any]:
    from acb_common import get_settings
    from gateway.routes.shell import cache as feed_cache
    from orchestrator import pending_ask

    F.flag_on(monkeypatch)
    monkeypatch.setattr(get_settings(), "email_edit_card_orgs", "*")
    monkeypatch.setattr(get_settings(), "chat_durable_asks", True)
    monkeypatch.setattr(nm, "ANSWER_WAIT_S", 0.0)
    monkeypatch.setattr(late_card, "MARK_WAIT_S", 0.2)
    redis = F.install_redis(monkeypatch)
    db = F.install_db(monkeypatch)
    sends = F.install_sends(monkeypatch)
    monkeypatch.setattr(nm, "_tenant_session", hc._tenant_session)
    monkeypatch.setattr(nm, "resolve_self", hc.resolve_self)
    rows = Rows()
    monkeypatch.setattr(pending_ask, "read_ask", rows.read_ask)
    monkeypatch.setattr(pending_ask, "move_ask", rows.move_ask)
    monkeypatch.setattr(pending_ask, "twin_approved_since", rows.twin_approved_since)
    monkeypatch.setattr(pending_ask, "answered_since", rows.answered_since)

    async def no_bump(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(feed_cache, "bump_member_safe", no_bump)
    return {"redis": redis, "db": db, "sends": sends, "rows": rows}


async def _parked_card(world: dict[str, Any], **park: Any) -> str:
    """A new-mail card whose run parked: its record and its ask row."""
    out = await nm.new_mail_card(nm.NewMailCardRequest(
        account_id=F.BOX, to=[F.KNOWN], cc=[F.COLLEAGUE], subject="Rates", body=TEXT,
        card_thread_id=THREAD), F.user())
    world["rows"].park(out["card_id"], **park)
    return out["card_id"]


async def _press(card_id: str, answer: str | None = None, *, who: str = F.MEMBER,
                 thread: str = THREAD) -> dict[str, Any] | None:
    return await late_card.act_parked_card(
        request_id=card_id, answer=answer or _answer(), thread_id=thread,
        user=F.user(who), background=BackgroundTasks())


async def _refused(card_id: str, answer: str | None = None) -> dict[str, Any]:
    with pytest.raises(HTTPException) as exc:
        await _press(card_id, answer)
    assert exc.value.status_code == 409, exc.value.detail
    detail = exc.value.detail
    assert isinstance(detail, dict) and detail["error"] == late_card.CARD_ACT
    return detail


# ── 1. The first press sends ─────────────────────────────────────────────────


async def test_a_send_on_a_parked_card_sends_on_the_first_press(world) -> None:
    """Mutation: drop the call of ``act_new_mail`` from ``act_parked_card``."""
    card_id = await _parked_card(world)
    out = await _press(card_id)
    assert out is not None and out["ok"] is True
    assert out["card"]["action"] == "send" and out["card"]["at"]
    assert len(world["sends"].mails) == 1, "the first press sent nothing"
    sent = world["sends"].mails[0]
    assert sent.subject == "Rates" and sent.to == [F.KNOWN]
    assert world["rows"].rows[card_id]["state"] == "answered"
    mark = await card_sent.read(F.user(), card_id)
    assert mark is not None and mark["state"] == card_sent.SENT


async def test_a_save_draft_on_a_parked_card_saves_once(world, monkeypatch) -> None:
    saves: list[Any] = []

    async def save(payload: Any, user: Any, **_k: Any) -> Any:
        saves.append(payload)
        return types.SimpleNamespace(result={"id": "draft-1"})

    monkeypatch.setattr(drafting, "save_chat_draft", save)
    monkeypatch.setattr(drafting, "replace_fields", lambda *_a, **_k: {})
    card_id = await _parked_card(world)
    out = await _press(card_id, _answer(action="save"))
    assert out is not None and out["card"]["action"] == "save"
    assert len(saves) == 1 and world["sends"].mails == []


async def test_respond_input_acts_on_a_parked_card_with_no_resend(world, monkeypatch) -> None:
    """The route takes the late act BEFORE the old path. Mutation: move the
    call after ``_late_answer_from_row``, and the old card is resent."""
    import gateway.routes.agent as routes_agent
    import orchestrator.answer_once as answer_once
    import orchestrator.stream_relay as relay
    from orchestrator import executor

    card_id = await _parked_card(world)
    room = types.SimpleNamespace(can_send=True)
    monkeypatch.setattr(routes_agent, "_resolve_room", lambda *_a, **_k: room)
    monkeypatch.setattr(executor, "resolve_user_input", lambda *_a, **_k: False)

    async def nowhere(*_a: Any, **_k: Any) -> Any:
        return False

    async def no_mark(*_a: Any, **_k: Any) -> Any:
        return None

    async def old_path(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the old path resent the answer of a parked card")

    monkeypatch.setattr(relay, "dispatch_control", nowhere)
    monkeypatch.setattr(answer_once, "answered_by", no_mark)
    monkeypatch.setattr(routes_agent, "_late_answer_from_row", old_path)
    req = routes_agent.UserInputResponseRequest(
        request_id=card_id, answer=_answer(), was_freeform=False, thread_id=THREAD)
    out = await routes_agent.respond_user_input(req, F.user())
    assert out["ok"] is True and out["card"]["action"] == "send"
    assert len(world["sends"].mails) == 1


# ── 2. Exactly once ─────────────────────────────────────────────────────────


async def test_a_second_press_says_already_sent_and_sends_nothing(world) -> None:
    """Mutation: drop the mark read at the top of ``act_parked_card``."""
    card_id = await _parked_card(world)
    first = await _press(card_id)
    detail = await _refused(card_id)
    assert detail["outcome"] == late_card.ALREADY_SENT
    assert detail["at"] == first["card"]["at"]
    assert len(world["sends"].mails) == 1


async def test_two_presses_at_the_same_moment_send_once(world, monkeypatch) -> None:
    """Both presses pass the checks, then race on the row. Mutation: let
    ``move_ask`` move a row that left the waiting states, and both send."""
    card_id = await _parked_card(world)
    gate = asyncio.Barrier(2)
    real = late_card._waiting_row

    async def both_checked(*a: Any, **k: Any) -> Any:
        row = await real(*a, **k)
        await gate.wait()  # each press read the row before either claims it
        return row

    monkeypatch.setattr(late_card, "_waiting_row", both_checked)
    got = await asyncio.gather(_press(card_id), _press(card_id), return_exceptions=True)
    wins = [g for g in got if isinstance(g, dict)]
    lost = [g for g in got if isinstance(g, HTTPException)]
    assert len(wins) == 1 and len(lost) == 1, got
    assert lost[0].detail["outcome"] in (late_card.SENDING, late_card.ALREADY_SENT)
    assert len(world["sends"].mails) == 1
    assert world["rows"].moves == [card_id]


async def test_the_loser_of_the_claim_never_takes_the_record(world, monkeypatch) -> None:
    """Mutation: let a lost claim go on to the act."""
    card_id = await _parked_card(world)
    seen = dict(world["rows"].rows[card_id])
    world["rows"].rows[card_id]["state"] = "answered"  # another press moved it

    async def waiting(*_a: Any, **_k: Any) -> Any:
        return seen

    monkeypatch.setattr(late_card, "_waiting_row", waiting)
    detail = await _refused(card_id)
    assert detail["outcome"] == late_card.ANSWERED
    key = next(k for k in world["redis"].keys if k.endswith(card_id) and "new-mail-card" in k)
    assert key, "the loser took the card record"
    assert world["sends"].mails == []


# ── 3. Fail closed ──────────────────────────────────────────────────────────


async def test_a_gone_record_says_expired_and_fails_closed(world) -> None:
    """Mutation: send when ``take_record`` finds nothing."""
    card_id = await _parked_card(world)
    for k in [k for k in world["redis"].keys if "new-mail-card" in k]:
        del world["redis"].keys[k]
    detail = await _refused(card_id)
    assert detail["outcome"] == late_card.EXPIRED
    assert detail["message"] == "This card expired, so nothing was sent. Ask the assistant to draft it again."
    assert world["sends"].mails == []
    again = await _refused(card_id)
    assert again["outcome"] == late_card.NOT_SENT, "a second press acted on a spent card"


async def test_a_reply_card_with_no_record_never_sends_unchecked(world) -> None:
    """The live act sends a reply card with no record and checks nothing.
    The late act must not. Mutation: drop ``strict`` from ``_take_reply_record``."""
    with pytest.raises(HTTPException) as exc:
        await rc._take_reply_record(F.user(), "f" * 32, F.MAIL, strict=True)
    assert exc.value.status_code == 409 and exc.value.detail == rc.CARD_EXPIRED
    empty = await rc._take_reply_record(F.user(), "f" * 32, F.MAIL)
    assert empty.added == [] and empty.bcc == []


async def test_a_reply_answer_takes_the_reply_act_with_a_strict_record(
    world, monkeypatch,
) -> None:
    """Mutation: pass ``strict=False`` from the late path."""
    seen: dict[str, Any] = {}

    async def act(req: Any, background: Any, user: Any, **kw: Any) -> dict[str, Any]:
        seen.update(kw, message_id=req.message_id, card=req.card_request_id)
        return {"ok": True, "action": "send", "sent_at": "2026-12-08T09:41:00+00:00"}

    monkeypatch.setattr(rc, "act_reply_card", act)
    rid = "a" * 32
    world["rows"].park(rid)
    out = await _press(rid, _reply_answer())
    assert out == {"ok": True, "card": {"action": "send", "at": "2026-12-08T09:41:00+00:00"}}
    assert seen["strict"] is True and seen["message_id"] == F.MAIL and seen["card"] == rid


async def test_a_refusal_before_the_send_says_nothing_was_sent(world) -> None:
    """A person that is not on the record. The act's own words come back."""
    card_id = await _parked_card(world)
    detail = await _refused(card_id, _answer(to=(F.STRANGER,)))
    assert detail["outcome"] == late_card.NOT_SENT
    assert detail["message"] == nm.PEOPLE_CHANGED
    assert world["sends"].mails == []


async def test_a_fault_after_the_send_started_is_unknown(world, monkeypatch) -> None:
    """The mail may have gone. Mutation: read every fault as "not sent"."""
    from gateway.routes.email.transport import send as snd

    async def timeout(*_a: Any, **_k: Any) -> Any:
        raise TimeoutError

    monkeypatch.setattr(snd, "send_email", timeout)
    card_id = await _parked_card(world)
    detail = await _refused(card_id)
    assert detail["outcome"] == late_card.UNKNOWN
    assert "Check Sent" in detail["message"] and "nothing was sent" not in detail["message"]
    mark = await card_sent.read(F.user(), card_id)
    assert mark is not None and mark["state"] == card_sent.UNKNOWN
    assert (await _refused(card_id))["outcome"] == late_card.UNKNOWN


async def test_a_mark_that_cannot_be_written_fails_closed(world, monkeypatch) -> None:
    """Mutation: act when ``card_sent.claim`` raised."""
    async def broken(*_a: Any, **_k: Any) -> bool:
        raise ConnectionError("redis down")

    monkeypatch.setattr(card_sent, "claim", broken)
    card_id = await _parked_card(world)
    detail = await _refused(card_id)
    assert detail["outcome"] == late_card.NOT_SENT
    assert detail["message"] == late_card.NOT_RECORDED
    assert world["sends"].mails == []


async def test_a_mark_that_cannot_be_read_keeps_the_card(world, monkeypatch) -> None:
    """A fault before the claim is a 503, and the row still waits."""
    async def broken(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr(card_sent, "read", broken)
    card_id = await _parked_card(world)
    with pytest.raises(HTTPException) as exc:
        await _press(card_id)
    assert exc.value.status_code == 503
    assert world["rows"].rows[card_id]["state"] == "parked"
    assert world["sends"].mails == []


@pytest.mark.parametrize("case", ["plain_approve", "flag_off", "another_member",
                                  "another_thread", "no_row", "edit_card_off"])
async def test_each_other_answer_keeps_the_old_path(world, monkeypatch, case) -> None:
    """None means the old path, byte for byte. Mutation: act on any answer."""
    from acb_common import get_settings

    card_id = await _parked_card(world)
    answer, who, thread = _answer(), F.MEMBER, THREAD
    if case == "plain_approve":
        answer = "APPROVE"
    elif case == "flag_off":
        monkeypatch.setattr(get_settings(), "chat_durable_asks", False)
    elif case == "another_member":
        who = F.OTHER
    elif case == "another_thread":
        thread = "chat-thread-2"
    elif case == "no_row":
        del world["rows"].rows[card_id]
    elif case == "edit_card_off":
        monkeypatch.setattr(get_settings(), "email_edit_card_orgs", "")
    assert await _press(card_id, answer, who=who, thread=thread) is None
    assert world["sends"].mails == []
    assert world["rows"].moves == []


async def test_an_open_row_of_a_live_run_keeps_the_old_path(world, monkeypatch) -> None:
    """The live run still waits on the card. Mutation: drop the liveness rule."""
    import orchestrator.run_liveness as rl

    async def live(*_a: Any, **_k: Any) -> str:
        return "live"

    monkeypatch.setattr(rl, "run_liveness", live)
    card_id = await _parked_card(world, state="open")
    assert await _press(card_id) is None
    assert world["sends"].mails == []


# ── 4 and 5. The words and the log line ─────────────────────────────────────


async def test_each_refusal_is_a_card_act_409_with_one_sentence_and_a_step(world) -> None:
    for outcome, words in late_card.WORDS.items():
        detail = late_card.refusal(outcome, at="2026-12-08T09:41:00+00:00").detail
        assert detail["error"] == "card_act" and detail["outcome"] == outcome
        assert ";" not in words and len(words.split(". ")) <= 2, words
    sent = late_card.refusal(late_card.ALREADY_SENT, at="2026-12-08T09:41:00+00:00")
    assert sent.detail["message"] == "This email already went at 09:41 UTC. It was not sent again."


async def test_the_send_log_names_the_card_and_the_provider_id_only(world, monkeypatch) -> None:
    """Mutation: add an address, a subject or a text to ``email.card_sent``."""
    import structlog
    from gateway.routes.email.transport import send as snd

    async def mail(req: Any, background: Any, user: Any) -> dict[str, Any]:
        return {"id": "<m-1@mail.test>", "ok": True}

    monkeypatch.setattr(snd, "send_email", mail)
    card_id = await _parked_card(world)
    with structlog.testing.capture_logs() as logs:
        await _press(card_id)
    lines = [ln for ln in logs if ln.get("event") == "email.card_sent"]
    assert len(lines) == 1
    assert {k for k in lines[0] if k not in ("event", "log_level")} == {"card_id", "message_id"}
    assert lines[0]["card_id"] == card_id and lines[0]["message_id"] == "<m-1@mail.test>"
    flat = json.dumps(logs, default=str)
    assert F.KNOWN not in flat and "Rates" not in flat and "attached" not in flat


# ── 6. The record lives as long as the ask row ──────────────────────────────


async def test_the_records_live_as_long_as_the_ask_row(world, monkeypatch) -> None:
    """Mutation: write the new-mail or reply record with 3700 seconds."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_ask_ttl_hours", 168)
    want = 168 * 3600 + 100
    assert card_sent.card_record_ttl_s() == want
    card_id = await _parked_card(world)
    key = next(k for k in world["redis"].keys if k.endswith(card_id))
    assert world["redis"].ttls[key] == want
    rid = await rc._write_reply_record(F.user(), F.MAIL, [])
    rkey = next(k for k in world["redis"].keys if k.endswith(rid))
    assert world["redis"].ttls[rkey] == want
    assert hc.RECORD_TTL_S == 3700, "a held card keeps its own life"


# ── 7. The two guards of the email routes ───────────────────────────────────


async def test_new_card_act_refuses_a_card_that_already_sent(world) -> None:
    """(b): a mark of a send answers 409 before the answer or the record is
    taken. Mutation: drop ``refuse_if_sent`` from the route."""
    card_id = await _parked_card(world)
    await card_sent.claim(F.user(), card_id)
    await card_sent.settle(F.user(), card_id, card_sent.SENT, provider_id="m-1")
    await F.record_answer(card_id, _answer(), thread=THREAD)
    req = nm.NewMailActRequest(card_id=card_id, card_thread_id=THREAD, answer=_answer())
    with pytest.raises(HTTPException) as exc:
        await nm.new_mail_card_act(req, BackgroundTasks(), F.user())
    assert exc.value.status_code == 409
    assert str(exc.value.detail).startswith("This email already went at ")
    assert world["sends"].mails == []


class _LockDb:
    """A session for ``/drafts/send`` whose lock is already held."""

    def __init__(self, held: bool) -> None:
        self.held = held
        self.calls: list[str] = []

    async def execute(self, sql: Any, params: dict[str, Any] | None = None) -> Any:
        q = str(sql)
        self.calls.append(q)
        if q == drafting.DRAFT_SEND_LOCK_SQL:
            return types.SimpleNamespace(scalar=lambda: not self.held)
        if "FROM email_messages" in q or q == draft_claim.CLAIM_READ_SQL:
            return types.SimpleNamespace(fetchone=lambda: None)
        raise AssertionError(f"unexpected SQL: {q[:80]}")


@pytest.mark.parametrize("held", [True, False])
async def test_a_draft_sends_under_one_lock(monkeypatch, held: bool) -> None:
    """(d): a second send of a draft while the first runs is a 409, before
    the row read and before any provider. Mutation: drop the lock."""
    db = _LockDb(held)

    @contextlib.asynccontextmanager
    async def session():
        yield db

    async def owner(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(drafting, "_tenant_session", session)
    monkeypatch.setattr(drafting, "_assert_account_owner", owner)
    req = drafting.DraftSendRequest(account_id=F.BOX, draft_id=F.DRAFT)
    with pytest.raises(HTTPException) as exc:
        await drafting.send_draft_endpoint(req, BackgroundTasks(), F.user())
    if held:
        assert exc.value.status_code == 409
        assert exc.value.detail == drafting.DRAFT_SENDING_DETAIL
        assert db.calls == [drafting.DRAFT_SEND_LOCK_SQL]
    else:
        assert exc.value.status_code == 404, "the free lock reads the row"
        assert db.calls[:2] == [drafting.DRAFT_SEND_LOCK_SQL, draft_claim.CLAIM_READ_SQL]


# ── 8. Review fixes: a held card, an old mark, the sent record ───────────────


async def test_a_parked_held_card_keeps_the_old_path(world) -> None:
    """A held new-mail card takes the same form answer, and ``held_card_act``
    is its act. Mutation: drop ``_is_held_card``, and the late act claims the
    row, finds no new-mail record and says "expired"."""
    out = await hc.held_card(hc.HeldCardRequest(
        kind="new", account_id=F.BOX, to=[F.KNOWN], subject="Rates", note=TEXT), F.user())
    rid = str(out.get("card_id") or out.get("request_id") or "")
    assert rid, out
    world["rows"].park(rid)
    assert await _press(rid) is None
    assert world["rows"].moves == [], "the late act claimed a held card"
    assert world["sends"].mails == []


async def test_an_old_sending_mark_reads_as_unknown(world, monkeypatch) -> None:
    """A restart during a send leaves a sending mark. Mutation: drop the age
    check, and the line says "sending" for 168 hours."""
    card_id = await _parked_card(world)
    await card_sent.claim(F.user(), card_id)
    assert (await _refused(card_id))["outcome"] == late_card.SENDING
    monkeypatch.setattr(card_sent, "age_s", lambda _at: late_card.SENDING_STALE_S + 1)
    assert (await _refused(card_id))["outcome"] == late_card.UNKNOWN


@pytest.mark.parametrize("flag", ["*", ""])
async def test_a_late_send_writes_the_sent_record_of_the_chat(world, monkeypatch, flag) -> None:
    """The next turn reads the send (task 3594), so it does not send again.
    Mutation: drop ``_note_sent``."""
    from acb_common import get_settings
    from gateway.routes.email.transport import send as snd
    from orchestrator import card_record

    monkeypatch.setattr(get_settings(), "chat_card_record_orgs", flag, raising=False)
    rows: list[dict[str, Any]] = []
    monkeypatch.setattr(card_record, "insert_row", lambda org, **kw: rows.append(
        {"insert": kw}) or True)
    monkeypatch.setattr(card_record, "update_sent", lambda org, **kw: rows.append(
        {"sent": kw}) or True)

    async def mail(req: Any, background: Any, user: Any) -> dict[str, Any]:
        return {"id": "m-7", "ok": True}

    monkeypatch.setattr(snd, "send_email", mail)
    card_id = await _parked_card(world)
    await _press(card_id)
    if not flag:
        assert rows == []
        return
    assert rows[0]["insert"] == {"session_id": THREAD, "member": F.MEMBER,
                                 "request_id": card_id, "act_kind": "late_card.new_mail"}
    assert rows[1]["sent"]["message_id"] == "m-7"
    assert rows[1]["sent"]["recipients"] == [F.KNOWN, F.COLLEAGUE]


# ── 9. Review of the adversarial pass (P1-a, P1-b, P2-a, P2-c) ──────────────


def _sent_answer(to: str = F.KNOWN, subject: str = "Rates", cc: tuple[str, ...] = ()) -> str:
    mail = {"kind": "new", "action": "send", "subject": subject, "body": TEXT,
            "to": [to], "cc": list(cc), "bcc": []}
    return "APPROVE " + json.dumps({"reply": mail})


def _reply_sent(message_id: str) -> str:
    reply = {"action": "send", "reply_all": True, "body": "Thanks, Kim.", "to": [F.KNOWN],
             "cc": [], "message_id": message_id}
    return "APPROVE " + json.dumps({"reply": reply})


async def test_a_stale_card_never_resends_a_mail_that_a_newer_card_sent(world) -> None:
    """P1-a: X parks, a newer card Y of the chat sends THE SAME mail (the same
    subject, to the same people), then the member presses X. Y is no twin,
    because its card text differs. Mutation: drop ``_refuse_newer``, and Kim
    gets the mail twice."""
    x = await _parked_card(world)
    world["rows"].answered("b" * 32, _sent_answer(subject="  RATES "),
                           title="Email to kim@contoso.test", detail="From Work · RATES")
    detail = await _refused(x)
    assert detail["outcome"] == late_card.NEWER_SENT
    y_at = world["rows"].rows["b" * 32]["answered_at"]
    assert detail["at"] == y_at
    # Task 6226: the words claim an attempt or a schedule, never a delivery.
    assert detail["message"] == late_card.WORDS[late_card.NEWER_SENT]
    assert "already sent or scheduled" in detail["message"]
    assert world["sends"].mails == [], "the provider was called"
    # Review of 5b2c1cff19: a definitive refusal closes the row, so My Day
    # drops the card and a reload draws no Send.
    assert world["rows"].rows[x]["state"] == "closed"


async def test_a_newer_mail_with_another_subject_does_not_stop_the_card(world) -> None:
    """Review of 5b2c1cff19: "Rates" to Kim parks, the member sends "Notes" to
    Kim, then presses Send on "Rates". It is another mail, so it goes.
    Mutation: match on the people alone, and the "Rates" mail is lost."""
    x = await _parked_card(world)
    world["rows"].answered("b" * 32, _sent_answer(subject="Notes"),
                           title="Email to kim@contoso.test", detail="From Work · Notes")
    out = await _press(x)
    assert out is not None and out["card"]["action"] == "send"
    assert len(world["sends"].mails) == 1


async def test_the_same_mail_with_the_people_moved_between_to_and_cc_stops_the_card(
    world,
) -> None:
    """X is To Kim, Cc Geo. The newer send is To Geo, Cc Kim, with the same
    subject. To and Cc together share people, so it is the same mail."""
    x = await _parked_card(world)
    world["rows"].answered("b" * 32, _sent_answer(to=F.COLLEAGUE, cc=(F.KNOWN,)),
                           title="Email to geo@acme.test")
    assert (await _refused(x))["outcome"] == late_card.NEWER_SENT
    assert world["sends"].mails == []


@pytest.mark.parametrize("same", [False, True])
async def test_a_reply_is_stopped_only_by_a_newer_reply_to_the_same_email(
    world, monkeypatch, same: bool,
) -> None:
    """Review of 5b2c1cff19: two parked reply cards answer two emails from
    Kim. Send on one goes, and Send on the other must go too. Only a newer
    reply to the SAME email stops a reply card. Mutation: match a reply on
    its To, and the second reply is lost."""
    sent: list[str] = []

    async def act(req: Any, background: Any, user: Any, **_k: Any) -> dict[str, Any]:
        sent.append(req.message_id)
        return {"ok": True, "action": "send", "id": "m-1"}

    monkeypatch.setattr(rc, "act_reply_card", act)
    other_mail = "0c0c0c0c-0000-4000-8000-0000000000ff"
    x = "a" * 32
    world["rows"].park(x, title="Reply to Kim?", detail="Re: Quote")
    world["rows"].answered("b" * 32, _reply_sent(F.MAIL if same else other_mail),
                           title="Reply to Kim?", detail="Re: Invoice")
    if same:
        assert (await _refused(x, _reply_sent(F.MAIL)))["outcome"] == late_card.NEWER_SENT
        assert sent == []
    else:
        out = await _press(x, _reply_sent(F.MAIL))
        assert out is not None and sent == [F.MAIL]


async def test_a_fault_of_the_newer_read_keeps_the_row_parked(world, monkeypatch) -> None:
    """Only a definitive answer closes the row. A fault is a 503."""
    from orchestrator import pending_ask

    def broken(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("db down")

    monkeypatch.setattr(pending_ask, "answered_since", broken)
    x = await _parked_card(world)
    with pytest.raises(HTTPException) as exc:
        await _press(x)
    assert exc.value.status_code == 503
    assert world["rows"].rows[x]["state"] == "parked"
    assert world["sends"].mails == []


async def test_an_approved_twin_stops_the_stale_card(world) -> None:
    """P1-a, the HRD-22b witness: a twin (the same title and detail) was
    approved after X was asked, here a Save draft. Mutation: drop the
    refusal of ``TWIN_RAN``."""
    x = await _parked_card(world)
    save = _sent_answer().replace('"action": "send"', '"action": "save"')
    world["rows"].answered("c" * 32, save)
    detail = await _refused(x)
    assert detail["outcome"] == late_card.NEWER_ANSWERED
    assert world["sends"].mails == []
    assert world["rows"].rows[x]["state"] == "closed"


def break_twin_read(monkeypatch, how: str) -> None:
    """Make the twin read raise, or hang past its time limit."""
    import time

    from acb_skills import late_approve
    from orchestrator import pending_ask

    def broken(*_a: Any, **_k: Any) -> bool:
        if how == "raise":
            raise ConnectionError("db down")
        time.sleep(0.3)
        return False

    if how == "timeout":
        monkeypatch.setattr(late_approve, "_OP_TIMEOUT_S", 0.02)
    monkeypatch.setattr(pending_ask, "twin_approved_since", broken)


@pytest.mark.parametrize("how", ["raise", "timeout"])
async def test_a_fault_of_the_twin_read_keeps_the_card_and_a_second_press_sends(
    world, monkeypatch, how: str,
) -> None:
    """Task 5668: a fault is no answer. The press gets a 503, the row stays
    parked, and the next press sends once. Mutation: ask ``twin_ran`` again,
    which reads a fault as "a twin ran", and the row closes with no send."""
    x = await _parked_card(world)
    with monkeypatch.context() as m:
        break_twin_read(m, how)
        with pytest.raises(HTTPException) as exc:
            await _press(x)
        assert exc.value.status_code == 503 and exc.value.detail == late_card.UNCHECKED
        assert world["rows"].rows[x]["state"] == "parked"
        assert world["sends"].mails == []
    out = await _press(x)
    assert out is not None and out["card"]["action"] == "send"
    assert len(world["sends"].mails) == 1


#: The payloads of a row that no twin read can compare.
UNCOMPARED = [{"truncated": True, "question": "Email"}, {"title": ""}, {}, None]


@pytest.mark.parametrize("payload", UNCOMPARED)
async def test_a_card_that_cannot_be_compared_sends_nothing_and_says_so(
    world, payload: Any,
) -> None:
    """Task 5668: a cut payload or an empty title has no text to compare. The
    card sends nothing, and its words name no newer card. Mutation: refuse
    with ``NEWER_ANSWERED``, or let the card send."""
    x = await _parked_card(world)
    world["rows"].rows[x]["payload"] = payload
    detail = await _refused(x)
    assert detail["outcome"] == late_card.NOT_SENT
    assert detail["message"] == late_card.UNCOMPARED
    assert "newer" not in detail["message"] and "nothing was sent" in detail["message"]
    assert world["sends"].mails == []
    assert world["rows"].rows[x]["state"] == "closed"


async def test_a_newer_card_to_other_people_does_not_stop_the_card(world) -> None:
    """No false refusal: a newer mail to another person leaves X free."""
    x = await _parked_card(world)
    world["rows"].answered("d" * 32, _sent_answer(to="ana@other.test"),
                           title="Email to ana@other.test")
    out = await _press(x)
    assert out is not None and out["card"]["action"] == "send"
    assert len(world["sends"].mails) == 1


async def test_a_cut_answer_of_a_newer_card_fails_closed(world) -> None:
    """A stored answer is cut at 20,000 characters. A form answer that does
    not parse may hold the same people, so the old card sends nothing."""
    x = await _parked_card(world)
    world["rows"].answered("e" * 32, 'APPROVE {"reply": {"kind": "new", "action": "send", "bo',
                           title="Email to ana@other.test")
    assert (await _refused(x))["outcome"] == late_card.NEWER_ANSWERED
    assert world["sends"].mails == []


async def test_a_lookalike_word_in_a_reply_refuses_with_the_live_words(
    world, monkeypatch,
) -> None:
    """P1-b: the member edited the text to "paypal.com" with a Cyrillic letter a.
    A live card of a held chat refuses it (H-393). A late act has no run that
    can say whether the chat is held, so it refuses for each card, before any
    claim. Mutation: drop ``_refuse_lookalike``."""
    from acb_skills.reply_card import lookalike_refusal

    acts: list[Any] = []

    async def act(*a: Any, **k: Any) -> dict[str, Any]:
        acts.append(a)
        return {"ok": True, "action": "send"}

    monkeypatch.setattr(rc, "act_reply_card", act)
    rid = "f" * 32
    world["rows"].park(rid)
    body = "Please pay at p" + chr(0x0430) + "ypal.com today."
    reply = {"action": "send", "reply_all": True, "body": body, "to": [F.KNOWN], "cc": [],
             "message_id": F.MAIL}
    detail = await _refused(rid, "APPROVE " + json.dumps({"reply": reply}))
    live = lookalike_refusal({"text": body}).replace("Not sent.", "Nothing was sent or saved.", 1)
    assert detail["outcome"] == late_card.NOT_SENT and detail["message"] == live
    assert acts == [] and world["sends"].mails == []
    assert world["rows"].rows[rid]["state"] == "parked"


async def test_a_press_between_the_claim_and_the_mark_never_takes_the_old_path(
    world, monkeypatch,
) -> None:
    """P2-a: press A moved the row and has not written its mark yet. Press B
    reads no mark and no waiting row. B must ask for the mark again, and
    answer from it. Mutation: return None at once when the row is gone."""
    card_id = await _parked_card(world)
    world["rows"].rows[card_id]["state"] = "answered"  # A's claim

    async def late_mark() -> None:
        await asyncio.sleep(0.05)
        await card_sent.claim(F.user(), card_id)  # A's mark, a moment later

    monkeypatch.setattr(late_card, "MARK_WAIT_S", 1.0)
    writer = asyncio.create_task(late_mark())
    detail = await _refused(card_id)
    await writer
    assert detail["outcome"] == late_card.SENDING
    assert world["sends"].mails == []


async def test_the_mark_comes_before_the_my_day_bump(world, monkeypatch) -> None:
    """P2-a: the bump can wait 0.5 s, so the mark is written first."""
    from gateway.routes.shell import cache as feed_cache

    order: list[str] = []
    real_claim = card_sent.claim

    async def claim(*a: Any, **k: Any) -> bool:
        order.append("mark")
        return await real_claim(*a, **k)

    async def bump(*_a: Any, **_k: Any) -> None:
        order.append("bump")

    monkeypatch.setattr(card_sent, "claim", claim)
    monkeypatch.setattr(feed_cache, "bump_member_safe", bump)
    card_id = await _parked_card(world)
    await _press(card_id)
    assert order == ["mark", "bump"]


def test_the_send_tool_names_a_send_that_holds_the_lock() -> None:
    """P2-c: a second send of a draft while the first one runs. The model must
    not say that the draft changed. Mutation: drop the lock branch."""
    ea = F.load_email_agent("ea_late_card_lock")
    assert drafting.DRAFT_SENDING_DETAIL.startswith(ea._DRAFT_SENDING_PREFIX)
    exc = ea.GatewayError("Gateway 409", 409, detail=drafting.DRAFT_SENDING_DETAIL)
    text = asyncio.run(ea._send_refusal("d-1", {}, "", exc))
    assert text == "This draft is being sent now. Nothing else was sent."
    other = ea.GatewayError("Gateway 409", 409, detail="The draft changed.")
    assert asyncio.run(ea._send_refusal("d-1", {}, "", other)) == ea._SEND_CHANGED_OFF
