"""The record of a forward card and of a draft card (task 5668 slice C).

``email_app_master_plan.md`` §18.9.2, rules 17 to 22, owner answer d18f14c1
(2026-12-27). ``forward_email`` and ``send_draft`` draw a plain confirmation
card. A late ``APPROVE`` of a parked one had no record, so no mail went on that
press. Now the tool records what the card will send, before the card:

* ``POST /email/send-card/forward``: the mail, the people, the note and the ids
  of the files that the card lists.
* ``POST /email/send-card/draft``: the draft, and the ``expect`` of its send
  (the people, the text seal and the digest of the files).

The card takes the minted id as its ``request_id``. A late ``APPROVE`` then
sends exactly that record, once (``late_card.act_parked_card`` ->
:func:`act_send_card`), through the send route of the live card
(``forward.forward_email``, ``drafting.send_draft_endpoint``). There is no
second send path.

The records live in their OWN Redis namespace. ``act_new_mail`` takes a record
with ``GETDEL`` before it checks the kind, so one namespace for both would let
a form answer destroy a record of this module.

Each record route checks the card against the stored rows, and it refuses a
card that is not what the live send would send. The tool then draws the card
of before. The org and the member come from the session (R5, R11).

Dark behind ``CHAT_LATE_FORWARD_DRAFT_SEND_ORGS`` (empty, off), and it needs
``CHAT_DURABLE_ASKS``. Fences: ``tests/unit/test_late_forward_draft_send.py``
and ``tests/unit/test_late_forward_draft_send_r8.py``.
"""
from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from acb_skills.reply_card import MAX_REPLY_BODY, MAX_REPLY_RECIPIENTS
from fastapi import BackgroundTasks, Depends, HTTPException, Query
from gateway.routes.email.automation.held_card import (
    _clean_subject,
    _owner,
    _people,
    peek_record,
    take_record,
    write_record,
)
from gateway.routes.email.core import _assert_account_owner, _log, _tenant_session, router
from gateway.routes.email.mailbox_access import mailbox_predicate
from gateway.routes.email.transport.attachments import _canonical_uuid
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

#: The Redis namespace of the two records (``cc:<org>:late-send-card:<id>``).
RECORD_NAMESPACE = "late-send-card"
#: The kinds of a record. ``late_card`` uses the same words.
FORWARD = "forward"
DRAFT = "draft"
KINDS = frozenset({FORWARD, DRAFT})
#: The most files of one record. The card names 20 at most.
MAX_CARD_FILES = 20

#: The answer of a record route while the late Send is off for the org.
CARD_OFF = "Not found"
#: The 422 of a card that does not show what the live send would send.
NOT_EXACT = "The card cannot record this send exactly, so it keeps no late Send."
#: The 409 of an act with no record. ``late_card`` reads it as expired.
NO_CARD = "The card of this email has expired or was used, so nothing was sent."


class ForwardCardRequest(BaseModel):
    """What the card "Forward this email?" will send. ``extra="forbid"``."""

    model_config = ConfigDict(extra="forbid")

    account_id: str = Field(min_length=1, max_length=64)
    message_id: str = Field(min_length=1, max_length=64)
    to: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    cc: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    bcc: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    note: str = Field(default="", max_length=MAX_REPLY_BODY)
    #: The id of each file that the card lists.
    file_ids: list[str] = Field(default_factory=list, max_length=MAX_CARD_FILES)
    #: The forward carries each file of the mail. *file_ids* must then be the
    #: ids of ALL stored rows. False: the member named files, or took none.
    every_file: bool
    #: The run's own chat thread, never a value of the model.
    card_thread_id: str = Field(min_length=1, max_length=200)


class CardDraftExpect(BaseModel):
    """The ``expect`` of a draft card. Each digest is required here."""

    model_config = ConfigDict(extra="forbid")

    to: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    cc: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    bcc: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    text_digest: str = Field(min_length=1, max_length=64)
    files_digest: str = Field(min_length=1, max_length=64)


class DraftCardRequest(BaseModel):
    """What the card "Send this draft?" will send. ``extra="forbid"``."""

    model_config = ConfigDict(extra="forbid")

    account_id: str = Field(min_length=1, max_length=64)
    draft_id: str = Field(min_length=1, max_length=64)
    expect: CardDraftExpect
    card_thread_id: str = Field(min_length=1, max_length=200)


def send_on(user: UserContext) -> bool:
    """True when a late Approve of these cards may send, for the session's
    org: ``CHAT_LATE_FORWARD_DRAFT_SEND_ORGS`` names it and
    ``CHAT_DURABLE_ASKS`` is on. It needs no other flag."""
    from acb_skills.reply_card import late_forward_draft_send_on
    from orchestrator import pending_ask

    org = str(getattr(user, "organization_id", None) or "")
    return bool(org) and late_forward_draft_send_on(org) and pending_ask.durable_asks_enabled()


def _checked_note(note: str) -> str:
    """The note as the live forward sends it, or a 422 for a character that
    the member cannot see on the card. It is never cleaned."""
    from acb_skills.reply_card import has_hidden_text, reply_body_refusal

    if reply_body_refusal(note or "") or has_hidden_text(note or ""):
        raise HTTPException(status_code=422, detail=NOT_EXACT)
    return str(note or "")


async def _record(user: UserContext, kind: str, thread: str, fields: dict[str, Any]) -> str:
    from gateway.routes.email.automation.card_sent import card_record_ttl_s

    card_id = await write_record(
        user, {"v": 1, "owner": _owner(user).lower(), "kind": kind, "thread": thread.strip(),
               **fields},
        namespace=RECORD_NAMESPACE, ttl_s=card_record_ttl_s())
    _log.info("email.send_card_recorded", kind=kind)
    return card_id


@router.post("/send-card/forward")
async def forward_card(
    req: ForwardCardRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Record the forward that the card shows. Nothing is sent.

    The mail must be in the named mailbox, and that mailbox must be the
    member's to send from. The files are ids of the stored rows. A forward of
    every file must name ALL rows: the live send takes them all, so a card
    that lists less does not show the mail."""
    from gateway.routes.email.transport.forward import forward_subject

    if not send_on(user):
        raise HTTPException(status_code=404, detail=CARD_OFF)
    lists = _people(req)  # type: ignore[arg-type]
    note = _checked_note(req.note)
    mid, box = _canonical_uuid(req.message_id), _canonical_uuid(req.account_id)
    if mid is None or box is None:
        raise HTTPException(status_code=404, detail="Email not found")
    async with _tenant_session() as db:
        row = (await db.execute(text(
            "SELECT em.subject FROM email_messages em "
            "JOIN email_accounts ea ON ea.id = em.account_id "
            "WHERE em.id = CAST(:mid AS uuid) AND em.account_id = CAST(:aid AS uuid) AND "
            + mailbox_predicate("ea", uid="uid", level="send")
        ), {"mid": mid, "aid": box, "uid": _owner(user)})).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Email not found")
        stored = {str(r.id) for r in (await db.execute(text(
            "SELECT id FROM email_attachments WHERE message_id = CAST(:mid AS uuid)"
        ), {"mid": mid})).fetchall()}
    files = list(dict.fromkeys(_canonical_uuid(f) or f for f in req.file_ids))
    if not set(files) <= stored or (req.every_file and set(files) != stored):
        raise HTTPException(status_code=422, detail=NOT_EXACT)
    card_id = await _record(user, FORWARD, req.card_thread_id, {
        "account_id": box, "message_id": mid, "to": lists["to"], "cc": lists["cc"],
        "bcc": lists["bcc"], "note": note, "attachment_ids": files,
        "subject": _clean_subject(forward_subject(row.subject))})
    return {"card_id": card_id}


@router.post("/send-card/draft")
async def draft_card(
    req: DraftCardRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Record the draft send that the card shows. Nothing is sent.

    The stored draft must hold the people and the files of the card now. The
    send checks them again, with the text seal, before its provider call."""
    from gateway.routes.email.automation import drafting as d

    if not send_on(user):
        raise HTTPException(status_code=404, detail=CARD_OFF)
    did, box = _canonical_uuid(req.draft_id), _canonical_uuid(req.account_id)
    if did is None or box is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    expect = d.DraftExpect(**req.expect.model_dump())
    async with _tenant_session() as db:
        await _assert_account_owner(db, box, _owner(user), level="send")
        row = (await db.execute(text(
            "SELECT subject, to_addresses, cc_addresses, bcc_addresses FROM email_messages "
            "WHERE id = CAST(:id AS uuid) AND account_id = CAST(:aid AS uuid) "
            "AND LOWER(folder) IN ('drafts', 'draft')"
        ), {"id": did, "aid": box})).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Draft not found")
        if not (expect.to or expect.cc or expect.bcc) or not d._draft_matches(row, expect):
            raise HTTPException(status_code=422, detail=NOT_EXACT)
        await d.check_draft_files(db, did, expect)
    card_id = await _record(user, DRAFT, req.card_thread_id, {
        "account_id": box, "draft_id": did, "to": expect.to, "cc": expect.cc,
        "bcc": expect.bcc, "subject": str(row.subject or ""), "expect": expect.model_dump()})
    return {"card_id": card_id}


async def peek_send_card(user: UserContext, card_id: str, thread_id: str
                         ) -> dict[str, Any] | None:
    """The record of *card_id*, of the session's member, in *thread_id*,
    without spending it. A fault of Redis raises 503."""
    rec = await peek_record(user, card_id, thread_id=thread_id, namespace=RECORD_NAMESPACE)
    return rec if rec is not None and rec.get("kind") in KINDS else None


def record_people(rec: dict[str, Any]) -> list[str]:
    """Each person of a record: To, Cc and Bcc."""
    return [str(a) for k in ("to", "cc", "bcc") for a in rec.get(k) or []]


def record_digests(rec: dict[str, Any]) -> dict[str, Any]:
    """The mail key of a record, as digests, for its live mark
    (``new_mail_card.mail_digests``). It holds the Bcc too, because a draft
    can have a Bcc only."""
    from gateway.routes.email.automation.new_mail_card import mail_digests

    return mail_digests(str(rec.get("subject") or ""), record_people(rec))


@router.delete("/send-card/{card_id}")
async def spend_send_card(
    card_id: str,
    card_thread_id: str = Query(min_length=1, max_length=200),
    approved: bool = False,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Spend the record of a card that its run answered (rule 22).

    The tool calls it after its card returns: an Approve, a decline, a close.
    It acts as ``new_mail_card.spend_plain_mail_card`` does: it reads first,
    and it spends only a record of the session's member in *card_thread_id*.
    On an Approve it first writes the live mark. Each Redis step has a time
    limit, because the live send waits for this route."""
    from gateway.routes.email.automation import card_sent
    from gateway.routes.email.automation.new_mail_card import _in_time

    if len(card_id) != 32 or any(c not in "0123456789abcdef" for c in card_id):
        raise HTTPException(status_code=422, detail="Not a card id.")
    done, rec = await _in_time("peek", peek_send_card(user, card_id, card_thread_id))
    if not done or rec is None:
        return {"ok": True, "spent": False}
    if approved:
        await card_sent.note_live(user, card_id, record_digests(rec))
    done, taken = await _in_time(
        "take", take_record(user, card_id, namespace=RECORD_NAMESPACE, strict=True))
    return {"ok": True, "spent": done and taken is not None}


async def act_send_card(
    card_id: str, kind: str, thread_id: str, background: BackgroundTasks, user: UserContext,
    *, progress: dict[str, bool],
) -> dict[str, Any]:
    """The late send of a recorded card, after THE claim of its ask row.

    It takes the record once (``GETDEL``), then calls the send route of the
    live card with exactly the record. The route runs its own checks before
    its provider call. ``progress["sending"]`` becomes True just before the
    route, so a fault there reads as a send that may have gone."""
    from gateway.routes.email.automation import card_sent

    rec = await take_record(user, card_id, namespace=RECORD_NAMESPACE)
    if rec is None or rec.get("kind") != kind or rec.get("thread") != str(thread_id).strip():
        _log.warning("email.send_card_refused", reason="no_card")
        raise HTTPException(status_code=409, detail=NO_CARD)
    out: dict[str, Any] = {"action": "send", "to": list(rec["to"]), "cc": list(rec["cc"]),
                           "bcc": list(rec["bcc"])}
    progress["sending"] = True
    if kind == FORWARD:
        from gateway.routes.email.transport.forward import ForwardEmailRequest, forward_email

        # The ids go also for a forward of every file: a file that arrived
        # after the card is then not on the forward (rule 17).
        res = await forward_email(ForwardEmailRequest(
            message_id=rec["message_id"], account_id=rec["account_id"], to=rec["to"],
            cc=rec["cc"] or None, bcc=rec["bcc"] or None, note=rec["note"] or None,
            attachment_ids=rec["attachment_ids"],
            include_attachments=bool(rec["attachment_ids"])), user)
        out["id"] = str((res or {}).get("id") or "")
        out["refused"] = [str(a) for a in (res or {}).get("refused") or []]
    elif kind == DRAFT:
        from gateway.routes.email.automation import drafting as d

        await d.send_draft_endpoint(d.DraftSendRequest(
            account_id=rec["account_id"], draft_id=rec["draft_id"],
            expect=d.DraftExpect(**rec["expect"])), background, user)
        # The route answers no provider id, so the record names the draft.
        out["id"] = f"draft:{rec['draft_id']}"
    else:
        progress["sending"] = False
        raise ValueError(f"no late send for the kind {kind!r}")
    at = await card_sent.settle(user, card_id, card_sent.SENT, provider_id=out["id"])
    return {**out, **({"sent_at": at} if at else {})}
