"""A Send on a parked email card acts on THAT card, once (task 5642, Rung 0).

``email_app_master_plan.md`` §18.9.2. A reply card or a new-mail card waits
600 seconds, then its run parks and ends (``pending_ask.park``). Before this
module, a Send on the parked card found no run. ``respond-input`` answered the
409 ``run_restarted``, the browser sent the answer as a chat message, and the
new run drew a NEW card. The first press sent nothing, and the old card read
"Approved".

Now ``POST /agent/respond-input`` calls :func:`act_parked_card` for a reply
answer or a new-mail answer that no run took. It acts on the OLD card, with no
model, through the one act of the card (``new_mail_card.act_new_mail``,
``reply_card.act_reply_card``). There is no second send path.

**Exactly once.** The steps run in this order, and each claim is one atomic
statement, never a read and then a write:

1. The read-only checks. The answer is a reply or new-mail answer. No mark of
   an earlier press exists (``card_sent.read``). The ask row of the card
   still waits, in the session's tenant, for the session's member, in the
   request's thread. An ``open`` row needs a dead or idle run, as for a late
   answer (``chat_recovery.card_answer_from_ask``).
2. THE claim: ``pending_ask.move_ask`` moves the row from waiting to
   ``answered`` in ONE Postgres statement. Two presses at the same moment
   race on that row lock, and exactly one gets the row back. The loser never
   touches the card record. It reads the mark and says what happened.
3. The ``sending`` mark (``card_sent.claim``). A fault fails closed: nothing
   is sent, and the member reads one sentence.
4. The act takes the card record with ``GETDEL``, the second guard, and only
   then calls the provider. A record that is gone answers "This card
   expired", and nothing is sent.

**What the member reads.** A 200 ``{"ok": true, "card": {"action", "at"}}``
gives "Sent 14:05" on the card. Each refusal is a 409 with ``detail.error``
``card_act`` and an ``outcome``, so the browser never sends the answer again
as a message. A failure after the send started is ``unknown``, never "nothing
was sent", because the mail may have gone.

The org and the member come from the session, and the thread is the request's,
which ``respond_user_input`` checked against the room (R5, R11). Fences:
``tests/unit/test_late_card_send.py`` and ``tests/unit/test_late_card_send_r8.py``.
"""
from __future__ import annotations

import asyncio
from typing import Any

from acb_auth import UserContext
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email.automation import card_sent
from gateway.routes.email.core import _log

#: The ``detail.error`` of each refusal of a late card act.
CARD_ACT = "card_act"

#: The outcomes of a late card act. The browser draws one line for each.
SENT = "sent"
SAVED = "saved"
ALREADY_SENT = "already_sent"
ALREADY_SAVED = "already_saved"
SENDING = "sending"
NOT_SENT = "not_sent"
EXPIRED = "expired"
UNKNOWN = "unknown"
ANSWERED = "answered"

#: The words of each refusal. Each claims only what is true, and names one
#: next step. The browser shows its own words with the member's own clock.
WORDS = {
    ALREADY_SENT: "This email already went at {at}. It was not sent again.",
    ALREADY_SAVED: "This draft was already saved at {at}. Nothing was sent.",
    SENDING: "This card is sending now. Check Sent in a moment.",
    NOT_SENT: "This card was used, and nothing was sent. Ask the assistant to draft it again.",
    EXPIRED: "This card expired, so nothing was sent. Ask the assistant to draft it again.",
    UNKNOWN: "The mail server did not confirm the send. Check Sent before you draft it again.",
    ANSWERED: "Someone already answered this card. Check Sent before you ask again.",
}
#: The words when the sending mark cannot be written. Nothing was sent.
NOT_RECORDED = ("This card could not be recorded, so nothing was sent. "
                "Ask the assistant to draft it again.")
#: The 503 when the card cannot be checked before any claim. The card stays.
UNCHECKED = "The card could not be checked, so nothing was sent. Try again."

#: How long a loser of the claim waits for the mark of the winner.
MARK_WAIT_S = 2.0
_MARK_STEP_S = 0.1

#: The state of a mark, and the outcome that a second press reads from it.
_FROM_MARK = {
    card_sent.SENT: ALREADY_SENT,
    card_sent.SAVED: ALREADY_SAVED,
    card_sent.SENDING: SENDING,
    card_sent.NOT_SENT: NOT_SENT,
    card_sent.UNKNOWN: UNKNOWN,
}


def refusal(outcome: str, message: str = "", at: str = "") -> HTTPException:
    """The 409 of a late card act. ``detail.error`` is :data:`CARD_ACT`."""
    detail: dict[str, str] = {
        "error": CARD_ACT, "outcome": outcome,
        "message": message or WORDS.get(outcome, "").format(
            at=card_sent.clock_utc(at) or "an earlier time"),
    }
    if at:
        detail["at"] = at
    return HTTPException(status_code=409, detail=detail)


#: A ``sending`` mark older than this reads as ``unknown``: the process that
#: sent it stopped before it wrote the end (a restart during the send).
SENDING_STALE_S = 300


def _from_mark(mark: dict[str, str]) -> HTTPException:
    outcome = _FROM_MARK.get(mark.get("state", ""), NOT_SENT)
    if outcome == SENDING and card_sent.age_s(mark.get("at", "")) > SENDING_STALE_S:
        outcome = UNKNOWN
    return refusal(outcome, at=mark.get("at", ""))


def card_kind(answer: str, org: str) -> str | None:
    """``reply`` or ``new`` for an answer of an email card form, else None.

    A new-mail answer counts only while ``EMAIL_EDIT_CARD_ORGS`` names the
    org, as its act does. Any other answer keeps the old path."""
    from acb_skills.reply_card import (
        edit_card_on,
        looks_like_new_mail_answer,
        looks_like_reply_answer,
    )

    if looks_like_reply_answer(answer):
        return "reply"
    if looks_like_new_mail_answer(answer) and edit_card_on(org):
        return "new"
    return None


async def _read_mark(user: UserContext, card_id: str) -> dict[str, str] | None:
    try:
        return await card_sent.read(user, card_id)
    except Exception as exc:  # the class only
        _log.warning("email.card_late_refused", reason="mark_unread",
                     error=type(exc).__name__)
        raise HTTPException(status_code=503, detail=UNCHECKED) from None


async def _wait_mark(user: UserContext, card_id: str) -> dict[str, str] | None:
    """The mark of the winner of the claim. The winner writes it at once, so
    the loser asks again for :data:`MARK_WAIT_S` at most."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + MARK_WAIT_S
    while True:
        try:
            mark = await card_sent.read(user, card_id)
        except Exception:  # the loser sends nothing in each case
            return None
        if mark is not None or loop.time() >= deadline:
            return mark
        await asyncio.sleep(_MARK_STEP_S)


async def _is_held_card(user: UserContext, card_id: str) -> bool:
    """True when *card_id* is a card of a held chat (§21, ``held-card``).

    A held new-mail card takes the same form answer as a plain one, and its
    act is ``held_card_act``, with every rule of §21. The late act does not
    take it, so the old path keeps it. A fault answers 503, before the claim."""
    from acb_common.tenant_redis import organization_scope
    from gateway.routes.email.automation import held_card as hc

    try:
        with organization_scope(str(getattr(user, "organization_id", None) or "")):
            raw = await hc._tenant_redis().get(hc._record_key(card_id))
    except Exception as exc:  # the class only
        _log.warning("email.card_late_refused", reason="held_unread",
                     error=type(exc).__name__)
        raise HTTPException(status_code=503, detail=UNCHECKED) from None
    return bool(raw)


async def _waiting_row(org: str, me: str, card_id: str, thread_id: str
                       ) -> dict[str, Any] | None:
    """The ask row of the card when a late act may claim it, else None."""
    from orchestrator import pending_ask

    try:
        row = await asyncio.to_thread(pending_ask.read_ask, org, card_id)
    except Exception as exc:  # the class only: the row holds the member's answer
        _log.warning("email.card_late_refused", reason="row_unread",
                     error=type(exc).__name__)
        raise HTTPException(status_code=503, detail=UNCHECKED) from None
    if row is None or (str(row.get("actor_email") or "") != me
                       or str(row.get("thread_id") or "") != thread_id
                       or str(row.get("kind") or "") != "confirmation"):
        return None
    if str(row.get("state") or "") == "open":
        # The rule of a late answer: an open row of a LIVE run still has a run
        # that waits, so the answer must reach it. A dead run closes first.
        from orchestrator.run_liveness import run_liveness

        liveness = await run_liveness(thread_id, organization_id=org)
        if liveness == "dead":
            from gateway.chat_recovery import recover_dead_run

            await recover_dead_run(thread_id, why="card_act_late", organization_id=org)
        elif liveness != "idle":
            return None
    return row


def _words_of(exc: HTTPException) -> str:
    """The words of an act's refusal, for the member."""
    detail = exc.detail
    if isinstance(detail, dict):
        detail = detail.get("message")
    text = str(detail or "").strip()
    return text if 0 < len(text) <= 300 else WORDS[NOT_SENT]


def _is_expired(kind: str, exc: HTTPException) -> bool:
    from gateway.routes.email.automation.new_mail_card import NO_CARD
    from gateway.routes.email.automation.reply_card import CARD_EXPIRED

    return exc.status_code == 409 and exc.detail == (NO_CARD if kind == "new" else CARD_EXPIRED)


async def _act(kind: str, card_id: str, answer: str, thread_id: str,
               background: BackgroundTasks, user: UserContext,
               progress: dict[str, bool]) -> dict[str, Any]:
    """The one act of the card, with the record strict."""
    if kind == "new":
        from gateway.routes.email.automation.new_mail_card import act_new_mail

        return await act_new_mail(card_id, answer, background, user, progress=progress)
    from acb_skills.reply_card import parse_reply_answer
    from gateway.routes.email.automation.reply_card import (
        ReplyCardActRequest,
        act_reply_card,
    )

    choice = parse_reply_answer(answer)
    if choice is None:  # card_kind parsed it, so this is a defect
        raise HTTPException(status_code=422, detail="The card answer is not a reply.")
    req = ReplyCardActRequest(message_id=choice.message_id, card_request_id=card_id,
                              card_thread_id=thread_id, answer=answer)
    return await act_reply_card(req, background, user, strict=True, progress=progress)


async def act_parked_card(
    *, request_id: str, answer: str, thread_id: str | None, user: UserContext,
    background: BackgroundTasks,
) -> dict[str, Any] | None:
    """Act on the parked email card *request_id* once, or return None.

    None means "take the old path", byte for byte: ``CHAT_DURABLE_ASKS`` is
    off, the answer is no email card answer, or the card has no waiting row
    of this member in this thread. Each other end is a 200 or a 409 of
    :func:`refusal`. A fault before the claim is a 503, and the card stays."""
    from orchestrator import pending_ask

    if not pending_ask.durable_asks_enabled():
        return None
    org = str(getattr(user, "organization_id", None) or "").strip()
    me = str(getattr(user, "email", None) or "").strip().lower()
    if not org or not me or not thread_id or not request_id:
        return None
    kind = card_kind(answer, org)
    if kind is None:
        return None
    # 1. A mark says that an earlier press acted on this card.
    mark = await _read_mark(user, request_id)
    if mark is not None:
        _log.info("email.card_late_refused", reason="marked", state=mark.get("state", ""))
        raise _from_mark(mark)
    # A held card keeps its own act (``held_card_act``), on the old path.
    if kind == "new" and await _is_held_card(user, request_id):
        return None
    if await _waiting_row(org, me, request_id, thread_id) is None:
        return None
    # 2. THE claim: one statement moves the row once.
    try:
        moved = await asyncio.to_thread(
            pending_ask.move_ask, org, request_id,
            to="answered", from_states=pending_ask.WAITING, answer=answer,
        )
    except Exception as exc:  # the class only: the statement carries the answer
        _log.warning("email.card_late_refused", reason="claim_failed",
                     error=type(exc).__name__)
        raise HTTPException(status_code=503, detail=UNCHECKED) from None
    if moved is None:
        # Another press took the card first. This one sends nothing.
        mark = await _wait_mark(user, request_id)
        _log.info("email.card_late_refused", reason="claim_lost",
                  state=(mark or {}).get("state", ""))
        raise _from_mark(mark) if mark else refusal(ANSWERED)
    from gateway.routes.shell import cache as feed_cache

    # The card no longer waits, so its My Day card leaves (WS-58 MD-3f).
    await feed_cache.bump_member_safe(org, me)
    # 3. The sending mark. With no mark, no act: it fails closed.
    try:
        claimed = await card_sent.claim(user, request_id)
    except Exception as exc:  # the class only
        _log.warning("email.card_late_refused", reason="mark_failed",
                     error=type(exc).__name__)
        claimed = False
    if not claimed:
        raise refusal(NOT_SENT, NOT_RECORDED)
    # 4. The one act of the card, which takes the record once.
    progress = {"sending": False}
    try:
        out = await _act(kind, request_id, answer, thread_id, background, user, progress)
    except HTTPException as exc:
        if progress["sending"] and exc.status_code >= 500:
            await card_sent.settle(user, request_id, card_sent.UNKNOWN)
            _log.warning("email.card_late_refused", reason="unknown", status=exc.status_code)
            raise refusal(UNKNOWN) from None
        await card_sent.settle(user, request_id, card_sent.NOT_SENT)
        expired = _is_expired(kind, exc)
        _log.warning("email.card_late_refused", reason="expired" if expired else "act_refused",
                     status=exc.status_code)
        raise (refusal(EXPIRED) if expired else refusal(NOT_SENT, _words_of(exc))) from None
    except Exception as exc:
        state = card_sent.UNKNOWN if progress["sending"] else card_sent.NOT_SENT
        await card_sent.settle(user, request_id, state)
        _log.warning("email.card_late_refused", reason=state, error=type(exc).__name__)
        raise refusal(UNKNOWN if progress["sending"] else NOT_SENT) from None
    action = "save" if out.get("action") == "save" else "send"
    at = str(out.get("sent_at") or out.get("saved_at") or card_sent.now_iso())
    _log.info("email.card_acted_late", card_id=request_id, action=action)
    if action == "send":
        await _note_sent(org, me, thread_id, request_id, kind, out)
    return {"ok": True, "card": {"action": action, "at": at}}


#: The act kind of the sent record of a late card act (``card_record``).
_ACT_KINDS = {"new": "late_card.new_mail", "reply": "late_card.reply"}


async def _note_sent(org: str, me: str, thread_id: str, card_id: str, kind: str,
                     out: dict[str, Any]) -> None:
    """The sent record of the chat (task 3594, ``card_record``), after the mail
    went. A send tool writes it in a live run. A late act has no run, so it
    writes the row of the card and its send here, with the session's org and
    member and the row's thread. The next turn of the chat then reads "the
    system sent an email to ...", and does not send the same mail again. It
    holds the provider id and the approved addresses, and no text. Dark behind
    ``CHAT_CARD_RECORD_ORGS``, as the record is. It never raises."""
    try:
        from orchestrator import card_record

        if not card_record.record_allowed(org):
            return
        refused = {str(a).lower() for a in out.get("refused") or []}
        people = [str(a) for k in ("to", "cc", "bcc") for a in (out.get(k) or [])
                  if str(a).lower() not in refused]
        await asyncio.wait_for(asyncio.to_thread(
            card_record.insert_row, org, session_id=thread_id, member=me,
            request_id=card_id, act_kind=_ACT_KINDS[kind]), 3.0)
        await asyncio.wait_for(asyncio.to_thread(
            card_record.update_sent, org, session_id=thread_id, member=me,
            request_id=card_id, message_id=str(out.get("id") or ""),
            recipients=people), 3.0)
    except Exception as exc:  # the record never costs the send its answer
        _log.warning("email.card_late_record_failed", error=type(exc).__name__)
