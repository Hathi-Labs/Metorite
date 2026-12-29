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

Task 6226 (owner answer cc21dfca, 2026-12-12): the PLAIN card of a new mail
too. ``send_email`` records the card's exact mail before the card
(``new_mail_card.plain_mail_card``). A bare ``APPROVE`` on that parked card
turns into the record's own new-mail answer (:func:`_plain_mail_answer`), and
each step below runs as for a new-mail card. The act sends the record whole,
or nothing (``act_new_mail(plain=True)``). A REJECT, and an ``APPROVE`` of a
card with no such record, keep the old path. Dark behind
``CHAT_LATE_PLAIN_SEND_ORGS``: off, a bare ``APPROVE`` reads nothing here.
Two fences stop a late send of a mail that went another way. The member's
sent-mail mark (:func:`_refuse_sent_mail`, then :func:`_take_mail` after the
claim), and each newer approved card of the chat
(:func:`_refuse_live_plain`), unless it provably sent another mail.

Task 5668 slice C (owner answer d18f14c1, 2026-12-27): the forward card and
the draft card too. ``forward_email`` and ``send_draft`` record what the card
sends (``send_card``). A bare ``APPROVE`` on that parked card runs the same
steps, and ``send_card.act_send_card`` calls the send route of the live card.
Dark behind ``CHAT_LATE_FORWARD_DRAFT_SEND_ORGS``, which needs no other flag of
this module. Each of the two flags reads its own records only.

**Exactly once.** The steps run in this order, and each claim is one atomic
statement, never a read and then a write:

1. The read-only checks. The answer is a reply or new-mail answer. No mark of
   an earlier press exists (``card_sent.read``). The ask row of the card
   still waits, in the session's tenant, for the session's member, in the
   request's thread. An ``open`` row needs a dead or idle run, as for a late
   answer (``chat_recovery.card_answer_from_ask``). A held card keeps its own
   act. With no waiting row, the press asks for the mark once more, because
   another press can sit between its claim and its mark (review P2-a).
   A word that mixes scripts refuses, as a held live card does (H-393, review
   P1-b). A newer card that sent the same mail, or an approved twin of the
   card (HRD-22b ``twin_state``), stops it and closes its row (review P1-a).
2. THE claim: ``pending_ask.move_ask`` moves the row from waiting to
   ``answered`` in ONE Postgres statement. Two presses at the same moment
   race on that row lock, and exactly one gets the row back. The loser never
   touches the card record. It reads the mark and says what happened.
3. The ``sending`` mark (``card_sent.claim``), at once after the claim and
   before any other wait. A fault fails closed: nothing is sent, and the
   member reads one sentence.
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
from dataclasses import dataclass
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
#: Review P1-a: a newer card of the same chat already sent a mail to the same
#: people, or a twin of the card was answered. The old card sends nothing.
NEWER_SENT = "newer_sent"
NEWER_ANSWERED = "newer_answered"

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
    # Task 6226 (review of a2d71d65, P3): the words claim only what the
    # evidence shows. A mark or a newer answer records an attempt or a
    # schedule, not a delivered mail.
    NEWER_SENT: ("You already sent or scheduled this mail from another card or from "
                 "Email, so nothing was sent. Check Sent."),
    NEWER_ANSWERED: ("You approved a newer card, so this card closed and nothing was sent. "
                     "Check Sent before you send again."),
}
#: The words when the sending mark cannot be written. Nothing was sent.
NOT_RECORDED = ("This card could not be recorded, so nothing was sent. "
                "Ask the assistant to draft it again.")
#: The words when another card of the same mail holds the late claim (review
#: of 8967bc7b, P3). That card can still fail before its send, so the words
#: claim no send. The browser draws them in its ``not_sent`` line.
TAKE_LOST = ("Another card of this mail took the send first, so this card sent nothing. "
             "Check Sent in a few minutes.")
#: The words when the row of the card has no text to compare with a twin: a
#: cut payload or an empty title (task 5668). No newer card is known, so the
#: words name none. The browser draws them in its ``not_sent`` line.
UNCOMPARED = ("This card is not complete, so it could not be checked and nothing was sent. "
              "Check Sent before you ask the assistant to draft it again.")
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


def _subject_key(subject: str) -> str:
    """A subject as the newer-card check compares it: no case, one space."""
    return " ".join(str(subject or "").split()).casefold()


def _mail_key(kind: str, answer: str) -> tuple[str, str, frozenset[str]] | None:
    """What makes two sends of a chat the SAME mail, or None when *answer* is
    no send of *kind*.

    * A reply: the email it answers (``message_id``). Two replies to two
      emails of the same person are two mails.
    * A new mail: the subject, without case, and the people of To and Cc.
      "Rates" to Kim and "Notes" to Kim are two mails. To Kim, Cc Lee and To
      Lee, Cc Kim share people, so they can be one mail (review of 5b2c1cff19).
    """
    from acb_skills.reply_card import parse_new_mail_answer, parse_reply_answer

    if kind == "new":
        mail = parse_new_mail_answer(answer)
        if mail is None or mail.action != "send":
            return None
        people = frozenset(a.strip().lower() for a in (*mail.to, *mail.cc))
        return ("new", _subject_key(mail.subject), people)
    if kind != "reply":  # a forward or a draft card has no form answer
        return None
    reply = parse_reply_answer(answer)
    if reply is None or reply.action != "send":
        return None
    return ("reply", reply.message_id.strip().lower(), frozenset())


@dataclass(frozen=True)
class _Mail:
    """The mail of a card whose bare ``APPROVE`` sends its record: a plain
    new-mail card (task 6226), a forward card or a draft card (task 5668)."""

    subject: str
    #: Each person: To, Cc and Bcc.
    people: tuple[str, ...]
    #: The mail key (:func:`_mail_key`), as the newer-card check compares it.
    key: tuple[str, str, frozenset[str]]
    #: A newer approved REPLY form is another mail. False for a draft card: a
    #: draft can be the reply that the form answered (rule 20).
    reply_is_other: bool = True
    #: The live mark that the late send writes, or None. The row of a forward
    #: or draft card holds a bare APPROVE, so only the mark says which mail
    #: went. The row of a plain card holds the mail itself.
    live: dict[str, Any] | None = None


def _plain_mail(answer: str) -> _Mail:
    """The mail of a plain record's own answer (task 6226)."""
    from acb_skills.reply_card import parse_new_mail_answer

    mail, key = parse_new_mail_answer(answer), _mail_key("new", answer)
    if mail is None or key is None:  # the record's own answer always parses: a defect
        _log.warning("email.card_late_refused", reason="record_unparsed")
        raise HTTPException(status_code=503, detail=UNCHECKED)
    return _Mail(mail.subject, (*mail.to, *mail.cc, *mail.bcc), key)


def _recorded_mail(rec: dict[str, Any]) -> _Mail:
    """The mail of a forward or a draft record (task 5668)."""
    from gateway.routes.email.automation import send_card

    subject, people = str(rec.get("subject") or ""), send_card.record_people(rec)
    return _Mail(subject, tuple(people),
                 ("new", _subject_key(subject), frozenset(p.strip().lower() for p in people)),
                 reply_is_other=rec.get("kind") == send_card.FORWARD,
                 live=send_card.record_digests(rec))


def _same_mail(mine: tuple[str, str, frozenset[str]],
               other: tuple[str, str, frozenset[str]]) -> bool:
    if mine[0] != other[0] or mine[1] != other[1]:
        return False
    return mine[0] == "reply" or bool(mine[2] & other[2])


def _cut_form_answer(answer: str) -> bool:
    """True for a stored form answer that does not parse: it was cut at the
    limit of the column, so it can hold the same mail. The caller fails closed."""
    from acb_skills.reply_card import looks_like_new_mail_answer, looks_like_reply_answer

    head = str(answer or "")[:40]
    return ('"reply"' in head and not looks_like_new_mail_answer(answer)
            and not looks_like_reply_answer(answer))


async def _refuse_newer(org: str, me: str, row: dict[str, Any], kind: str,
                        answer: str) -> None:
    """A stale parked card never sends a mail that a newer card already sent
    (review P1-a). Two witnesses, before any claim:

    1. ``late_approve.twin_state`` (HRD-22b): a twin of the card (the same
       title, detail and context, so the same people and subject) was approved
       after the card was asked, in any chat. A row with no text to compare
       sends nothing too, with its own words (:data:`UNCOMPARED`), because no
       later press can compare it (task 5668).
    2. ``pending_ask.answered_since``: an approved card of the same chat, after
       this card was asked, sent THE SAME mail (:func:`_mail_key`). A reply to
       another email, or a new mail with another subject or other people, is
       another mail, and it does not stop this card (review of 5b2c1cff19).

    A definitive answer closes the row of this card (:func:`_close_spent`), so
    My Day drops it and a reload draws no Send. A fault is a 503, and the row
    stays parked. The mark of a card is keyed by its own id, so it cannot see
    a newer card."""
    from acb_skills import late_approve
    from orchestrator import pending_ask

    rid = str(row.get("request_id") or "")
    twin = await late_approve.twin_state(org, me, row)
    if twin == late_approve.TWIN_RAN:
        _log.info("email.card_late_refused", reason="twin_ran")
        await _close_spent(org, me, rid)
        raise refusal(NEWER_ANSWERED)
    if twin == late_approve.TWIN_UNCOMPARED:
        _log.info("email.card_late_refused", reason="twin_uncompared")
        await _close_spent(org, me, rid)
        raise refusal(NOT_SENT, UNCOMPARED)
    if twin != late_approve.TWIN_NONE:  # a fault is no answer: the card stays
        _log.warning("email.card_late_refused", reason="twin_unread")
        raise HTTPException(status_code=503, detail=UNCHECKED)
    if kind not in ("new", "reply"):
        # A forward or a draft card: :func:`_refuse_live_plain` reads each
        # newer approved card, so this narrower read adds nothing.
        return
    mine = _mail_key(kind, answer)
    try:
        rows = await asyncio.wait_for(asyncio.to_thread(
            pending_ask.answered_since, org, thread_id=str(row.get("thread_id") or ""),
            member=me, since=str(row.get("asked_at") or ""), request_id=rid), 3.0)
    except Exception as exc:  # the class only: the rows hold the members' answers
        _log.warning("email.card_late_refused", reason="newer_unread",
                     error=type(exc).__name__)
        raise HTTPException(status_code=503, detail=UNCHECKED) from None
    for other in rows:
        said = str(other.get("answer") or "")
        if _cut_form_answer(said):
            _log.info("email.card_late_refused", reason="newer_unparsed")
            await _close_spent(org, me, rid)
            raise refusal(NEWER_ANSWERED)
        theirs = _mail_key(kind, said)
        if mine is not None and theirs is not None and _same_mail(mine, theirs):
            _log.info("email.card_late_refused", reason="newer_sent")
            await _close_spent(org, me, rid)
            raise refusal(NEWER_SENT, at=str(other.get("answered_at") or ""))


def _same_digests(mine: tuple[str, str, frozenset[str]], mark: dict[str, Any]) -> bool:
    """True when the live mark *mark* names the mail *mine*: the same subject
    and a shared person of To and Cc (:func:`_same_mail`, as digests)."""
    from gateway.routes.email.automation.new_mail_card import mail_digests

    have = mail_digests(mine[1], list(mine[2]))
    return (have["subject"] == mark.get("subject")
            and bool(set(have["people"]) & {str(p) for p in mark.get("people") or []}))


def _other_mail(mail: _Mail, said: str, mark: dict[str, Any] | None) -> bool:
    """True only when a newer approved card provably sent ANOTHER mail than
    *mail*: its live mark names another mail, or its form answer parses as
    a reply (a reply answers an email) or as a new mail with another subject
    or no shared person. For a draft card a reply form proves nothing, because
    the draft can be that reply. Everything else may be the same mail."""
    from acb_skills.reply_card import parse_reply_answer

    if mark is not None:
        return not _same_digests(mail.key, mark)
    theirs = _mail_key("new", said)
    if theirs is not None:
        return not _same_mail(mail.key, theirs)
    reply = parse_reply_answer(said) if mail.reply_is_other else None
    return reply is not None and reply.action == "send"


async def _refuse_live_plain(org: str, me: str, row: dict[str, Any], mail: _Mail,
                             user: UserContext) -> None:
    """The second fence of a late act of a recorded card (task 6226, reviews
    of 41961414, and task 5668).

    Each card of the chat that the member approved after this card was asked
    may have sent this mail: a newer plain card ("Send this email?"), a draft
    ("Send this draft?", "Send this draft at ...?"), the held rows card
    ("Send this mail?"), or any other. Its row holds a bare ``APPROVE`` or an
    ``APPROVE <payload>``, and no title list can name each send card. So each
    such row refuses this card, unless its live mark (``card_sent.read_live``)
    or its parsed form answer proves another mail (:func:`_other_mail`).

    The row cannot name the tool that drew its card (the one assistant runs
    each tool), so a newer approved card of another app refuses too: it fails
    closed. The refusal closes the row of this card. A fault is a 503, and
    the row stays parked. The first fence is :func:`_refuse_sent_mail`."""
    from orchestrator import pending_ask

    rid = str(row.get("request_id") or "")
    try:
        rows = await asyncio.wait_for(asyncio.to_thread(
            pending_ask.approvals_since, org, thread_id=str(row.get("thread_id") or ""),
            member=me, since=str(row.get("asked_at") or ""), request_id=rid), 3.0)
        marks = [await card_sent.read_live(user, str(o.get("request_id") or "")) for o in rows]
    except Exception as exc:  # the class only
        _log.warning("email.card_late_refused", reason="live_unread",
                     error=type(exc).__name__)
        raise HTTPException(status_code=503, detail=UNCHECKED) from None
    full = len(rows) >= pending_ask.APPROVALS_MAX
    for other, mark in zip(rows, marks, strict=True):
        if not full and _other_mail(mail, str(other.get("answer") or ""), mark):
            continue
        _log.info("email.card_late_refused", reason="newer_live" if mark else "newer_unknown")
        await _close_spent(org, me, rid)
        raise refusal(NEWER_ANSWERED)


async def _refuse_sent_mail(org: str, me: str, row: dict[str, Any], mail: _Mail) -> None:
    """The first fence of a late act of a recorded card (task 6226, reviews of
    41961414, and task 5668): the member's sent-mail mark (``transport.sent_mark``).

    Each outbound send of the email app writes the mark before its provider
    call: a live card, a draft, a schedule, the held rows card, a forward, in
    any chat. A mark of this subject and of one of this mail's people, at or
    after the time this card was asked, refuses with ``NEWER_SENT`` and closes
    the row. A fault is a 503, and the row stays parked. Read-only."""
    from gateway.routes.email.transport import sent_mark

    rid = str(row.get("request_id") or "")
    try:
        sent = await sent_mark.sent_since(org, me, subject=mail.subject, people=mail.people,
                                          since=str(row.get("asked_at") or ""))
    except Exception as exc:  # the class only
        _log.warning("email.card_late_refused", reason="sent_unread",
                     error=type(exc).__name__)
        raise HTTPException(status_code=503, detail=UNCHECKED) from None
    if sent:
        _log.info("email.card_late_refused", reason="sent_mark")
        await _close_spent(org, me, rid)
        raise refusal(NEWER_SENT)


async def _take_mail(org: str, me: str, row: dict[str, Any], mail: _Mail | None,
                     user: UserContext, request_id: str) -> None:
    """After THE claim and the ``sending`` mark of a recorded card: read the
    sent-mail mark again, then take the one late send of this mail
    (``sent_mark.claim_late``, ``SET NX``). A mark, a lost claim and a fault
    each settle ``not_sent`` and refuse, so the act never runs. The row has
    left the waiting states at the claim, so no fault can leave it parked.
    The act itself sends through a send route, which writes the mark of its
    own send. A form card (*mail* None) does nothing here."""
    from gateway.routes.email.transport import sent_mark

    if mail is None:
        return

    try:
        sent = await sent_mark.sent_since(org, me, subject=mail.subject, people=mail.people,
                                          since=str(row.get("asked_at") or ""))
        took = not sent and await sent_mark.claim_late(
            org, me, subject=mail.subject, people=mail.people, card_id=request_id,
            since=str(row.get("asked_at") or ""))
    except Exception as exc:  # the class only
        _log.warning("email.card_late_refused", reason="take_failed",
                     error=type(exc).__name__)
        await card_sent.settle(user, request_id, card_sent.NOT_SENT)
        raise refusal(NOT_SENT, UNCHECKED) from None
    if not took:
        _log.info("email.card_late_refused", reason="sent_mark" if sent else "take_lost")
        await card_sent.settle(user, request_id, card_sent.NOT_SENT)
        raise refusal(NEWER_SENT) if sent else refusal(NOT_SENT, TAKE_LOST)
    if mail.live is not None:
        await card_sent.note_live(user, request_id, mail.live)


async def _close_spent(org: str, me: str, request_id: str) -> None:
    """Close the row of a card that no press can send: a newer card made it
    spent, or it has no text to compare. My Day then drops
    it, and a reload draws no Send. A fault only logs: the refusal stands,
    and the next press refuses again. Never raises."""
    from orchestrator import pending_ask

    try:
        await asyncio.wait_for(asyncio.to_thread(
            pending_ask.move_ask, org, request_id, to="closed",
            from_states=pending_ask.WAITING), 3.0)
    except Exception as exc:  # the class only
        _log.warning("email.card_late_close_failed", error=type(exc).__name__)
        return
    from gateway.routes.shell import cache as feed_cache

    await feed_cache.bump_member_safe(org, me)


def _refuse_lookalike(kind: str, answer: str) -> None:
    """Review P1-b: the H-393 check of the member's edited text. A live card
    of a held chat refuses a word that mixes scripts (``agents._lookalike_check``).
    A late act has no run that can say whether the chat read outside mail, so
    it refuses such a word for each card: it fails closed. The words are the
    words of the live card."""
    from acb_skills.reply_card import (
        lookalike_refusal,
        parse_new_mail_answer,
        parse_reply_answer,
    )

    if kind == "new":
        mail = parse_new_mail_answer(answer)
        texts = {"subject": mail.subject, "text": mail.body} if mail else {}
    elif kind == "reply":
        reply = parse_reply_answer(answer)
        texts = {"text": reply.body} if reply else {}
    else:
        # A forward or a draft card: the tool records none that shows the
        # look-alike warning (rule 18), and the member edits no text here.
        return
    said = lookalike_refusal({k: v for k, v in texts.items() if v})
    if said:
        _log.info("email.card_late_refused", reason="lookalike")
        raise refusal(NOT_SENT, said.replace("Not sent.", "Nothing was sent or saved.", 1))


def _words_of(exc: HTTPException) -> str:
    """The words of an act's refusal, for the member."""
    detail = exc.detail
    if isinstance(detail, dict):
        detail = detail.get("message")
    text = str(detail or "").strip()
    return text if 0 < len(text) <= 300 else WORDS[NOT_SENT]


def _is_expired(kind: str, exc: HTTPException) -> bool:
    from gateway.routes.email.automation import new_mail_card, reply_card, send_card

    gone = {"new": new_mail_card.NO_CARD, "reply": reply_card.CARD_EXPIRED,
            send_card.FORWARD: send_card.NO_CARD, send_card.DRAFT: send_card.NO_CARD}
    return exc.status_code == 409 and kind in gone and exc.detail == gone[kind]


async def _act(kind: str, card_id: str, answer: str, thread_id: str,
               background: BackgroundTasks, user: UserContext,
               progress: dict[str, bool], *, plain: bool = False) -> dict[str, Any]:
    """The one act of the card, with the record strict. A plain card (task
    6226) takes the act of a new-mail card, with its record's own answer."""
    if kind == "new":
        from gateway.routes.email.automation.new_mail_card import act_new_mail

        return await act_new_mail(card_id, answer, background, user, progress=progress,
                                  plain=plain)
    if kind != "reply":
        from gateway.routes.email.automation.send_card import act_send_card

        # It raises for a kind that it does not know, before any send.
        return await act_send_card(card_id, kind, thread_id, background, user,
                                   progress=progress)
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


async def _checked_row(org: str, me: str, request_id: str, thread_id: str, kind: str,
                       answer: str, user: UserContext, *, mail: _Mail | None = None
                       ) -> dict[str, Any] | None:
    """The waiting row of the card when a late act may claim it, or None for
    the old path. Each check reads, and none claims. A refusal raises."""
    # A mark says that an earlier press acted on this card.
    mark = await _read_mark(user, request_id)
    if mark is not None:
        _log.info("email.card_late_refused", reason="marked", state=mark.get("state", ""))
        raise _from_mark(mark)
    # A held card keeps its own act (``held_card_act``), on the old path.
    if kind == "new" and await _is_held_card(user, request_id):
        return None
    row = await _waiting_row(org, me, request_id, thread_id)
    if row is None:
        # Review P2-a: press A can sit between its claim and its mark. Ask
        # for the mark once, so this press never takes the old path then.
        mark = await _wait_mark(user, request_id)
        if mark is not None:
            raise _from_mark(mark)
        return None
    # The checks of the answer (review P1-b and P1-a).
    _refuse_lookalike(kind, answer)
    await _refuse_newer(org, me, row, kind, answer)
    if mail is not None:
        await _refuse_sent_mail(org, me, row, mail)
        await _refuse_live_plain(org, me, row, mail, user)
    return row


#: The answer of a plain card's Approve (``ask_tools.request_confirmation``).
#: The browser sends exactly this word.
APPROVE = "APPROVE"


def _plain_send_on(user: UserContext) -> bool:
    """``CHAT_LATE_PLAIN_SEND_ORGS`` names the session's org (task 6226). Off,
    a bare APPROVE takes the old path with no read at all."""
    from gateway.routes.email.automation.new_mail_card import plain_send_on

    return plain_send_on(user)


async def _plain_mail_answer(user: UserContext, request_id: str, thread_id: str
                             ) -> str | None:
    """The answer of a late ``APPROVE`` on the plain card of a new mail (task
    6226), or None for the old path.

    The plain card of ``send_email`` records its exact mail under its card id
    (``new_mail_card.plain_mail_card``). Only that record turns a bare
    ``APPROVE`` into a late Send. Read-only, and it spends nothing:

    1. A mark of an earlier press refuses, as for each email card. The record
       of a card that sent is gone, so the mark must come first.
    2. The record must name the session's member and the request's thread
       (``new_mail_card.peek_plain``). Its answer sends each recorded person,
       with the recorded subject and text (``new_mail_card.plain_answer``).

    A bare ``APPROVE`` of each other plain card reaches here too, so a fault
    of Redis takes the old path. That path sends nothing."""
    from gateway.routes.email.automation.new_mail_card import peek_plain, plain_answer

    try:
        mark = await card_sent.read(user, request_id)
        rec = None if mark is not None else await peek_plain(user, request_id, thread_id)
    except Exception as exc:  # the class only
        _log.warning("email.card_late_plain_unread", error=type(exc).__name__)
        return None
    if mark is not None:
        _log.info("email.card_late_refused", reason="marked", state=mark.get("state", ""))
        raise _from_mark(mark)
    return plain_answer(rec) if rec is not None else None


async def _send_card_record(user: UserContext, request_id: str, thread_id: str
                            ) -> dict[str, Any] | None:
    """The forward or draft record of a late ``APPROVE`` (task 5668), or None
    for the old path. It reads as :func:`_plain_mail_answer` does: the mark
    first, then the record of the session's member in the request's thread.
    A fault of either read keeps the old path, because the card can belong to
    another app. That path sends nothing."""
    from gateway.routes.email.automation.send_card import peek_send_card

    try:
        mark = await card_sent.read(user, request_id)
        rec = None if mark is not None else await peek_send_card(user, request_id, thread_id)
    except Exception as exc:  # the class only
        _log.warning("email.card_late_record_unread", error=type(exc).__name__)
        return None
    if mark is not None:
        _log.info("email.card_late_refused", reason="marked", state=mark.get("state", ""))
        raise _from_mark(mark)
    return rec


async def _recorded(user: UserContext, request_id: str, thread_id: str
                    ) -> tuple[str, str, _Mail] | None:
    """``(kind, answer of the claim, mail)`` of a bare ``APPROVE``, or None for
    the old path. Each flag reads its own records only, so with both flags off
    nothing is read."""
    from gateway.routes.email.automation import send_card

    if _plain_send_on(user):
        answer = await _plain_mail_answer(user, request_id, thread_id)
        if answer is not None:
            return "new", answer, _plain_mail(answer)
    if send_card.send_on(user):
        rec = await _send_card_record(user, request_id, thread_id)
        if rec is not None:
            return str(rec["kind"]), APPROVE, _recorded_mail(rec)
    return None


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
    # A bare APPROVE on a card with a record sends the recorded mail: the plain
    # card of a new mail (task 6226), a forward card or a draft card (task
    # 5668). For a new mail, the answer of the claim and of the act is the
    # record's own.
    mail: _Mail | None = None
    if kind is None and answer.strip() == APPROVE:
        found = await _recorded(user, request_id, thread_id)
        if found is not None:
            kind, answer, mail = found
    if kind is None:
        return None
    # 1. The read-only checks. None takes the old path.
    row = await _checked_row(org, me, request_id, thread_id, kind, answer, user, mail=mail)
    if row is None:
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
    # 3. The sending mark, at once after the claim (review P2-a): a press that
    # reads no waiting row then finds it. With no mark, no act: it fails closed.
    try:
        claimed = await card_sent.claim(user, request_id)
    except Exception as exc:  # the class only
        _log.warning("email.card_late_refused", reason="mark_failed",
                     error=type(exc).__name__)
        claimed = False
    from gateway.routes.shell import cache as feed_cache

    # The card no longer waits, so its My Day card leaves (WS-58 MD-3f).
    await feed_cache.bump_member_safe(org, me)
    if not claimed:
        raise refusal(NOT_SENT, NOT_RECORDED)
    # Task 6226: the sent-mail mark again, then the one late send of the mail.
    await _take_mail(org, me, row, mail, user, request_id)
    # 4. The one act of the card, which takes the record once.
    progress = {"sending": False}
    try:
        out = await _act(kind, request_id, answer, thread_id, background, user, progress,
                         plain=kind == "new" and mail is not None)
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
_ACT_KINDS = {"new": "late_card.new_mail", "reply": "late_card.reply",
              "forward": "late_card.forward", "draft": "late_card.draft"}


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
