"""The card of a NEW mail in the chat: two routes (§18.10, owner 2026-11-03).

The email assistant's ``send_email`` calls them for a new mail in a chat
that shows a card. The member edits the subject and the text on ONE card,
ticks the people, and presses Send, Save draft or Discard. The card is the
reply card of §18.4 with ``kind: "new"``. No second card mechanism exists.

1. ``POST /email/new-card`` checks the mailbox, each address, the subject
   and the text. It records the lists, the files and the text under a card
   id that it mints, for the member, in tenant Redis. It sends nothing.
2. ``POST /email/new-card/act`` does what the member chose. It takes NO
   recipient, NO file and NO mailbox of its own. The answer must be the one
   that the member's browser posted to ``/agent/respond-input``
   (``reply_card.take_reply_answer``), and the act takes it once. The act
   takes the record once too. The people come from the record, and the
   member's ticks only take people off. The subject and the text are the
   member's, checked again. The files go as the record holds them.

A held chat (H-236) never reaches these routes. Its new mail goes through
``POST /email/held-card`` (§21), which keeps the classes and the unticked
new addresses. Fence: ``tests/unit/test_email_new_mail_card.py``.

§18.11: a chat message that closes the card as REVISED spends its record
through ``POST /email/new-card/revise`` (``redraft.py``). The record keeps the
chat thread and the draft number, and only the gateway links a new card to
the old one (``redraft.link_fields``).

Task 6226 (§18.9.2): the PLAIN card of a new mail ("Send this email?", the
card of ``send_email`` while ``EMAIL_EDIT_CARD_ORGS`` leaves the org out)
records its mail too, through ``POST /email/new-card/plain``, in the SAME
namespace, with ``plain: true``. The live Approve keeps the tool's own send,
and the tool then spends the record (``DELETE /email/new-card/plain/{id}``).
Only a card that parked keeps it. A late ``APPROVE`` of that card sends
exactly the record through :func:`act_new_mail`, the one act
(``late_card.act_parked_card``). Dark behind ``CHAT_LATE_PLAIN_SEND_ORGS``.
"""
from __future__ import annotations

import asyncio
import base64
from collections.abc import Awaitable
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_skills.reply_card import (
    MAX_NEW_MAIL_ANSWER,
    MAX_REPLY_BODY,
    MAX_REPLY_RECIPIENTS,
)
from fastapi import BackgroundTasks, Depends, HTTPException, Query
from gateway.routes.email.automation.held_card import (
    _clean_subject,
    _org_of,
    _owner,
    _people,
    take_record,
    write_record,
)
from gateway.routes.email.automation.identity import resolve_self
from gateway.routes.email.automation.reply_card import ticked_subset
from gateway.routes.email.core import _log, _tenant_session, router
from gateway.routes.email.transport.send import ArtifactAttachment, MetoriteFileRef
from pydantic import BaseModel, ConfigDict, Field

#: The Redis namespace of a new-mail card (``cc:<org>:new-mail-card:<id>``).
#: It is not the namespace of a held card, so neither act takes the other's.
RECORD_NAMESPACE = "new-mail-card"
#: The most files of one card, of each kind.
MAX_CARD_FILES = 20
#: How long the act waits for the record of the answer
#: (``reply_card.TAKE_WAIT_S``). respond-input writes it just after the run
#: takes the answer.
ANSWER_WAIT_S = 3.0

#: The refusals of the act. Each one sends and saves nothing.
NOT_CONFIRMED = "This email was not confirmed on its card, so nothing was sent or saved."
NO_CARD = "The card of this email has expired or was used, so nothing was sent or saved."
NOT_AN_ANSWER = "The card answer is not a new email, so nothing was sent or saved."
PEOPLE_CHANGED = ("The card names a person that is not on this email, or no one in To, so "
                  "nothing was sent or saved. Ask for the email again.")
NO_TEXT = "The email has no text, so nothing was sent or saved."
TEXT_TOO_LONG = "The text is too long for one email, so nothing was sent or saved."


class NewMailCardRequest(BaseModel):
    """The new mail that the tool asks the card for. The server checks it.

    ``extra="forbid"``: any other field is a 422."""

    model_config = ConfigDict(extra="forbid")

    account_id: str = Field(min_length=1, max_length=64)
    to: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    cc: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    bcc: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    subject: str = Field(default="", max_length=1000)
    body: str = Field(default="", max_length=MAX_REPLY_BODY)
    #: Files of the member's own workspace of an agent, by path. The send
    #: resolves them, and a refused one fails the send (H-201 part 3).
    artifacts: list[ArtifactAttachment] = Field(default_factory=list, max_length=MAX_CARD_FILES)
    #: Metorite files that the member can see (H-392). This route resolves
    #: each one as the member, and records its digest.
    metorite_files: list[str] = Field(default_factory=list, max_length=MAX_CARD_FILES)
    #: §18.11: the chat thread that draws the card. The tool sends its run's
    #: own thread, never a value of the model. The record keeps it, so only
    #: that thread can send a snapshot of the card or take its link. There is
    #: no ``revises`` and no ``draft`` field: only the gateway sets those, and
    #: ``extra="forbid"`` refuses a request that names them with a 422.
    card_thread_id: str = Field(default="", max_length=200)
    #: Task 3814: the draft of this chat that a Save draft replaces, as the
    #: tool named it before the card (``card_revise.plan_save``). The act
    #: checks it again against the chat's record, so another id does nothing.
    replaces: str = Field(default="", max_length=64)


class NewMailActRequest(BaseModel):
    """The member's answer to a new-mail card, as the browser posted it.

    ``card_id`` is the id that ``POST /email/new-card`` minted, and the
    card's ``request_id``. ``card_thread_id`` keys the record of the answer.
    No recipient, no text and no file: a 422 refuses each extra field."""

    model_config = ConfigDict(extra="forbid")

    card_id: str = Field(min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")
    card_thread_id: str = Field(min_length=1, max_length=200)
    answer: str = Field(max_length=MAX_NEW_MAIL_ANSWER)


def _size_text(size: Any) -> str:
    try:
        n = int(size)
    except (TypeError, ValueError):
        return ""
    if n < 1024 * 1024:
        return f"{max(1, round(n / 1024))} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def checked_text(body: str) -> str:
    """The member's text as it leaves, or a 422 (§18.10 rule 2).

    THE check of an answered text of a new mail: hidden text is refused
    (``reply_card.reply_body_refusal``), never cleaned in silence. The text
    is then cleaned as the card showed it (``reply_card.clean_reply_body``).
    An empty text and a text over ``MAX_REPLY_BODY`` are refused."""
    from acb_skills.reply_card import clean_reply_body, reply_body_refusal

    refusal = reply_body_refusal(body or "")
    if refusal:
        raise HTTPException(status_code=422, detail=refusal)
    shown = clean_reply_body(body or "")
    if not shown:
        raise HTTPException(status_code=422, detail=NO_TEXT)
    if len(shown) > MAX_REPLY_BODY:
        raise HTTPException(status_code=422, detail=TEXT_TOO_LONG)
    return shown


#: The answer of each route while ``EMAIL_EDIT_CARD_ORGS`` leaves the org out.
EDIT_CARD_OFF = "Not found"


def _off(user: UserContext) -> None:
    """404 unless ``EMAIL_EDIT_CARD_ORGS`` names the session's organization
    (``reply_card.edit_card_on``, the one reader). The org comes from the
    session, never from the request (R5)."""
    from acb_skills.reply_card import edit_card_on

    org = str(getattr(user, "organization_id", None) or "")
    if not org or not edit_card_on(org):
        raise HTTPException(status_code=404, detail=EDIT_CARD_OFF)


def _mailbox_text(me: Any) -> str:
    label, address = str(getattr(me, "label", "") or ""), str(getattr(me, "address", "") or "")
    return f"{label} · {address}" if label and address and label != address else address


@router.post("/new-card")
async def new_mail_card(
    req: NewMailCardRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Check and record the card of one new mail. Nothing is sent.

    The answer is what the card shows: ``card_id``, the sending mailbox, the
    people, the subject, the text and a line for each file. The text is
    cleaned of each hidden character, so the card shows each character that
    a send can carry. An address that the card cannot show, a subject with a
    line break or a hidden character, and a mailbox of another member are
    each refused, and no card shows."""
    from acb_skills.held_card import file_label
    from acb_skills.reply_card import clean_reply_body
    from gateway.routes.email.automation.redraft import (
        form_link,
        kept_unticked,
        link_fields,
        start_unticked,
    )
    from gateway.routes.email.core import _assert_account_owner
    from gateway.routes.email.transport.metorite_files import resolve_metorite_files

    _off(user)
    owner = _owner(user)
    lists = _people(req)
    body = clean_reply_body(req.body)
    if not body:
        raise HTTPException(status_code=422, detail="The email has no text, so nothing was sent.")
    subject = _clean_subject(req.subject)
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, owner, level="send")
        me = await resolve_self(db, req.account_id)
    shared = (await resolve_metorite_files(user, list(req.metorite_files))
              if req.metorite_files else [])
    artifacts = [a.model_dump(exclude_none=True) for a in req.artifacts]
    if any(str(a.get("path", "")).startswith("email-attachment:") for a in artifacts):
        # Task 5785: a pasted mail attachment is for the composer, not for a
        # card an agent builds (the label comes from the caller, not the file).
        raise HTTPException(status_code=422, detail="A mail attachment cannot go on this card.")
    thread = req.card_thread_id.strip()
    # §18.11 rule 7: a person that the member unticked on a card that a chat
    # message revised starts unticked here, even when the tool names that
    # person again (an always-copy colleague). Each card of the member in the
    # thread reads it, and none spends it. It only unticks. The record keeps
    # the names, so the next draft keeps them too. The act still sends only
    # to the ticks of the member's answer. A fault answers 503 here, before
    # the link below, so a retry still takes the link (fix round 4).
    start, unticked = start_unticked(lists, await kept_unticked(user, thread))
    # §18.11 step 6: the gateway, never the tool, links this card to the card
    # of the thread that a chat message revised ("Draft 2"). Only a card to
    # the same people takes the link (fix round 3).
    linked = await link_fields(user, thread, lists["to"], cc=lists["cc"], bcc=lists["bcc"],
                               act="new")
    record = {
        "v": 1, "owner": owner.lower(), "kind": "new-mail", "account_id": req.account_id,
        "to": lists["to"], "cc": lists["cc"], "bcc": lists["bcc"],
        "subject": subject, "body": body, "artifacts": artifacts,
        "metorite": [{"ref": f.ref, "digest": f.digest} for f in shared],
        **({"thread": thread} if thread else {}), **linked,
        **({"unticked": unticked} if unticked else {}),
        **({"replaces": req.replaces.strip()} if req.replaces.strip() else {}),
    }
    # Task 5642: the record lives as long as the card's ask row, so a Send of
    # a parked card still finds it (``card_sent.card_record_ttl_s``).
    from gateway.routes.email.automation.card_sent import card_record_ttl_s

    card_id = await write_record(user, record, namespace=RECORD_NAMESPACE,
                                 ttl_s=card_record_ttl_s())
    # The one label of a file row (``held_card.file_label``): the name in
    # quotes, so a name that a sender chose never reads as a person.
    files = ([file_label(str(a.get("name") or a["path"]), "") for a in artifacts]
             + [file_label(f.name, _size_text(f.size)) for f in shared])
    _log.info("email.new_mail_card_built", people=sum(len(v) for v in lists.values()),
              files=len(files))
    return {"card_id": card_id, "mailbox": _mailbox_text(me), "subject": subject,
            "body": body, "to": lists["to"], "cc": lists["cc"], "bcc": lists["bcc"],
            "files": files, **form_link(linked),
            # The tool copies both to the card's form, and sets neither.
            **({"ticked": start, "unticked": unticked} if unticked else {})}


# ── The plain card of a new mail (task 6226, §18.9.2) ────────────────────────


class PlainMailCardRequest(BaseModel):
    """The exact mail of a plain "Send this email?" card, as the tool sends it
    after a live Approve. ``extra="forbid"``: any other field is a 422.

    The text and the subject are the bytes that the card showed and that the
    live send sends. A Metorite file comes with the digest that the card
    named, and the send checks it again. A workspace file has no digest, so
    a card with one records nothing (review P3, task 6226): the request has
    no field for it."""

    model_config = ConfigDict(extra="forbid")

    account_id: str = Field(min_length=1, max_length=64)
    to: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    cc: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    bcc: list[str] = Field(default_factory=list, max_length=MAX_REPLY_RECIPIENTS)
    subject: str = Field(default="", max_length=200)
    body: str = Field(default="", max_length=MAX_REPLY_BODY)
    metorite_files: list[MetoriteFileRef] = Field(default_factory=list,
                                                   max_length=MAX_CARD_FILES)
    #: The run's own chat thread (``_run_thread``), never a value of the model.
    #: A late press counts only in this thread (``peek_record``).
    card_thread_id: str = Field(min_length=1, max_length=200)


#: The answer of the plain record route while the late Send is off for the
#: org, or ``CHAT_DURABLE_ASKS`` is off.
PLAIN_OFF = "Not found"
#: The 422 of a text or a subject that a send would not carry as the card
#: showed it. The tool then draws the card with no record, as before.
PLAIN_NOT_EXACT = "The card cannot record this email exactly, so it keeps no late Send."


def plain_send_on(user: UserContext) -> bool:
    """True when a late Approve of a plain card may send, for the session's
    org: ``CHAT_LATE_PLAIN_SEND_ORGS`` names it (``reply_card.late_plain_send_on``)
    and ``CHAT_DURABLE_ASKS`` is on. The org comes from the session (R5).
    It needs no ``EMAIL_EDIT_CARD_ORGS``: the plain card is the card of an
    org off that list."""
    from acb_skills.reply_card import late_plain_send_on
    from orchestrator import pending_ask

    org = str(getattr(user, "organization_id", None) or "")
    return bool(org) and late_plain_send_on(org) and pending_ask.durable_asks_enabled()


def plain_body(body: str) -> str:
    """The text of a plain card as it leaves: the exact bytes, or a 422.

    A text with a character that hides data or changes what a reader sees is
    refused (``reply_card.reply_body_refusal``, the check of
    :func:`checked_text`). It is never cleaned: the live send of the plain
    card carries the text as the tool wrote it, so the late send does too."""
    from acb_skills.reply_card import reply_body_refusal

    refusal = reply_body_refusal(body or "")
    if refusal:
        raise HTTPException(status_code=422, detail=refusal)
    if not str(body or "").strip():
        raise HTTPException(status_code=422, detail=NO_TEXT)
    return str(body)


@router.post("/new-card/plain")
async def plain_mail_card(
    req: PlainMailCardRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Record the exact mail of a plain card of a new mail. Nothing is sent.

    The answer is ``{"card_id"}``. The tool passes it to
    ``request_confirmation(request_id=...)``, so the card's ask row and this
    record share one key. The org and the member come from the session (R5,
    R11). The mailbox must be the member's to send from. A bad address, a
    subject that is not sent as it is, and a text with hidden characters are
    each a 422, and the tool then draws the card with no record, as before."""
    from gateway.routes.email.core import _assert_account_owner

    if not plain_send_on(user):
        raise HTTPException(status_code=404, detail=PLAIN_OFF)
    owner = _owner(user)
    lists = _people(req)
    body = plain_body(req.body)
    if _clean_subject(req.subject) != req.subject:
        raise HTTPException(status_code=422, detail=PLAIN_NOT_EXACT)
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, owner, level="send")
    record = {
        "v": 1, "owner": owner.lower(), "kind": "new-mail", "plain": True,
        "account_id": req.account_id,
        "to": lists["to"], "cc": lists["cc"], "bcc": lists["bcc"],
        "subject": req.subject, "body": body, "artifacts": [],
        "metorite": [{"ref": f.ref, "digest": f.digest} for f in req.metorite_files],
        "thread": req.card_thread_id.strip(),
    }
    from gateway.routes.email.automation.card_sent import card_record_ttl_s

    card_id = await write_record(user, record, namespace=RECORD_NAMESPACE,
                                 ttl_s=card_record_ttl_s())
    _log.info("email.plain_mail_card_recorded",
              people=sum(len(v) for v in lists.values()), files=len(req.metorite_files))
    return {"card_id": card_id}


@router.delete("/new-card/plain/{card_id}")
async def spend_plain_mail_card(
    card_id: str,
    card_thread_id: str = Query(min_length=1, max_length=200),
    approved: bool = False,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Spend the record of a plain card that its run answered (task 6226).

    The tool calls it after its card returns: an Approve, a decline, a close.
    So only a card that parked keeps its record, and no later press can send
    a mail that the live Approve sent.

    Review P2: it reads the record first (``peek_plain``), and spends it only
    when the record is a PLAIN record of the session's member in
    *card_thread_id*. The record of another member, and a §18.10 form record,
    stay as they are.

    *approved*: the run took APPROVE. Then the mail key of the record goes
    into the live mark of the card (``card_sent.note_live``) BEFORE the spend,
    so the late act of an older card of the same mail refuses (review P1).
    The record is the mail that the live card shows and sends.

    Review of 8967bc7b, P2: the tool waits for this route before its live
    send. So each Redis step waits :data:`sent_mark.NOTE_TIMEOUT_S` at most,
    and a slow step answers ``spent: False``. The live mark comes before the
    take, so a slow take keeps it. The record can stay, but the ask row no
    longer waits, so no late press can claim the card."""
    from gateway.routes.email.automation import card_sent

    if len(card_id) != 32 or any(c not in "0123456789abcdef" for c in card_id):
        raise HTTPException(status_code=422, detail="Not a card id.")
    done, rec = await _in_time("peek", peek_plain(user, card_id, card_thread_id))
    if not done or rec is None:
        return {"ok": True, "spent": False}
    if approved:
        await card_sent.note_live(user, card_id, mail_digests(
            str(rec.get("subject") or ""),
            [*(rec.get("to") or []), *(rec.get("cc") or [])]))
    done, taken = await _in_time(
        "take", take_record(user, card_id, namespace=RECORD_NAMESPACE, strict=True))
    return {"ok": True, "spent": done and taken is not None}


async def _in_time(step: str, work: Awaitable[Any]) -> tuple[bool, Any]:
    """``(True, value)`` of *work*, or ``(False, None)`` when it takes longer
    than ``sent_mark.NOTE_TIMEOUT_S``. Each other fault raises, as before."""
    from gateway.routes.email.transport.sent_mark import NOTE_TIMEOUT_S

    try:
        return True, await asyncio.wait_for(work, NOTE_TIMEOUT_S)
    except TimeoutError:
        _log.warning("email.plain_card_spend_slow", step=step)
        return False, None


def mail_digests(subject: str, people: list[str]) -> dict[str, Any]:
    """The mail key of a new mail as digests: the subject without case and
    with one space (``late_card._subject_key``), and each person of To and Cc
    without case. Two mails are one mail when the subjects match and they
    share a person (``late_card._mail_key``). A digest holds no address and
    no subject, as a ``card_sent`` mark must (review P1, task 6226)."""
    import hashlib

    def h(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    key = " ".join(str(subject or "").split()).casefold()
    return {"subject": h(key),
            "people": sorted({h(str(p).strip().lower()) for p in people if str(p).strip()})}


def _unique(addresses: list[str]) -> list[str]:
    """Each address once, without case, in its first order."""
    seen: set[str] = set()
    out: list[str] = []
    for a in addresses:
        k = str(a).strip().lower()
        if k and k not in seen:
            seen.add(k)
            out.append(str(a).strip())
    return out


def plain_answer(rec: dict[str, Any]) -> str | None:
    """The new-mail answer of a plain record: Send, to each recorded person,
    with the recorded subject and text. None for a record that is not plain.

    The late act of a plain card (``late_card``) claims the ask row with this
    answer, so ``pending_ask.answered_since`` can see the mail later, and it
    passes this answer to :func:`act_new_mail`. The act takes the people from
    the record, so the answer can only name them."""
    import json

    from acb_skills.reply_card import NEW_MAIL_KIND, REPLY_ANSWER_PREFIX

    if rec.get("kind") != "new-mail" or rec.get("plain") is not True:
        return None
    mail = {"kind": NEW_MAIL_KIND, "action": "send",
            "subject": str(rec.get("subject") or ""), "body": str(rec.get("body") or ""),
            "to": _unique(list(rec.get("to") or [])), "cc": _unique(list(rec.get("cc") or [])),
            "bcc": _unique(list(rec.get("bcc") or []))}
    return REPLY_ANSWER_PREFIX + json.dumps({"reply": mail}, ensure_ascii=False)


async def peek_plain(user: UserContext, card_id: str, thread_id: str) -> dict[str, Any] | None:
    """The plain record of *card_id*, of the session's member, in *thread_id*,
    without spending it. None for no record, another kind, another member or
    another thread. A fault of Redis raises 503 (``held_card.peek_record``)."""
    from gateway.routes.email.automation.held_card import peek_record

    rec = await peek_record(user, card_id, thread_id=thread_id, namespace=RECORD_NAMESPACE)
    if rec is None or rec.get("kind") != "new-mail" or rec.get("plain") is not True:
        return None
    return rec


async def _metorite_attachments(user: UserContext, recorded: list[dict[str, str]]) -> list[Any]:
    """The bytes of each recorded Metorite file, for a saved draft. Each one
    resolves again as the member, and goes only while its digest is the
    digest that the card recorded (``metorite_files.check_digests``)."""
    from gateway.routes.email.transport.metorite_files import (
        check_digests,
        resolve_metorite_files,
    )
    from gateway.routes.email.transport.send import SendAttachment

    if not recorded:
        return []
    expect = {str(m["ref"]): str(m["digest"]) for m in recorded}
    files = await resolve_metorite_files(user, list(expect))
    check_digests(files, expect)
    return [SendAttachment(filename=f.name, mime_type=f.mime,
                           content_b64=base64.b64encode(f.content).decode("ascii"))
            for f in files]


@router.post("/new-card/act")
async def new_mail_card_act(
    req: NewMailActRequest,
    background: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Send the member's new mail, or save it as a new draft, as answered.

    0. Task 5642: a card that already sent answers 409 and sends nothing
       (:func:`refuse_if_sent`).
    1. Take the answer once (``reply_card.take_reply_answer``). A miss, a
       second answer, another member, another thread or another text does
       nothing.
    2. to 5. :func:`act_new_mail`, the one act of the card."""
    from acb_skills.reply_card import take_reply_answer

    _off(user)
    owner = _owner(user).lower()
    org = _org_of(user)
    await refuse_if_sent(user, req.card_id)
    if not await take_reply_answer(org, req.card_id, owner, req.answer, req.card_thread_id,
                                   wait_s=ANSWER_WAIT_S):
        _log.warning("email.new_mail_card_refused", reason="no_answer")
        raise HTTPException(status_code=409, detail=NOT_CONFIRMED)
    return await act_new_mail(req.card_id, req.answer, background, user)


#: Task 5642: the 409 of an act of a card that already sent. The tool puts
#: "Nothing was sent." before it, and that is true of this act.
ALREADY_SENT = "This email already went at {at}, so it was not sent again."


async def refuse_if_sent(user: UserContext, card_id: str) -> None:
    """Answer 409 when the mark of *card_id* says that its mail went
    (task 5642). The guard of exactly once is the take of the record. This
    check gives the true words, so a repeat never reads "expired" for a mail
    that went. A fault of the read answers 503, and nothing is sent."""
    from gateway.routes.email.automation import card_sent

    try:
        mark = await card_sent.read(user, card_id)
    except Exception as exc:  # the class only
        _log.warning("email.new_mail_card_refused", reason="mark_unread",
                     error=type(exc).__name__)
        raise HTTPException(status_code=503, detail=MARK_UNREAD) from None
    if mark and mark.get("state") == card_sent.SENT:
        _log.warning("email.new_mail_card_refused", reason="already_sent")
        raise HTTPException(status_code=409, detail=ALREADY_SENT.format(
            at=card_sent.clock_utc(mark.get("at", "")) or "an earlier time"))


#: The 503 when the sent mark of a card cannot be read. Nothing is sent.
MARK_UNREAD = "The card could not be checked, so nothing was sent or saved. Try again."


async def act_new_mail(
    card_id: str, answer: str, background: BackgroundTasks, user: UserContext,
    *, progress: dict[str, bool] | None = None, plain: bool = False,
) -> dict[str, Any]:
    """The one act of a new-mail card, after the answer is proved.

    The route proves the answer with the record that respond-input wrote.
    The late Send of a parked card (task 5642, ``late_card``) proves it with
    the claim of the card's ask row. Each refusal sends and saves nothing.

    1. Take the card record once. Only the member who asked has one.
    2. Take the people from the record. Each ticked person must be on it
       (``reply_card.ticked_subset``), and a To must be ticked.
    3. Check the answered text and subject again (§18.10 rules 2 and 3).
    4. Send, or save a NEW draft, with exactly that text, the ticked people
       and the recorded files. ``progress["sending"]`` becomes True just
       before the send, so a caller can tell a refusal from a send that may
       have gone. A send writes the ``sent`` mark (``card_sent``).

    *plain* (task 6226): the late Approve of a plain card. Only a record with
    ``plain: true`` takes it, and it takes no other answer: the answer must
    send each recorded person, with the recorded subject and text
    (:func:`plain_answer`). A record with ``plain: true`` takes no form
    answer, so a member's edit never reaches a card that showed no form."""
    from acb_skills.reply_card import parse_new_mail_answer
    from gateway.routes.email.automation import card_sent
    from gateway.routes.email.automation.drafting import replace_fields, save_chat_draft
    from gateway.routes.email.core import _assert_account_owner
    from gateway.routes.email.transport.send import (
        MetoriteFileRef,
        SendEmailRequest,
        send_email,
    )

    # The session's email as it is: `mailbox_predicate` compares `user_id`
    # with case (fix round 1). Only the digest of the answer folds the case.
    member = _owner(user)
    owner = member.lower()
    org = _org_of(user)
    rec = await take_record(user, card_id, namespace=RECORD_NAMESPACE)
    if rec is None or rec.get("kind") != "new-mail" or (rec.get("plain") is True) != plain:
        _log.warning("email.new_mail_card_refused", reason="no_card")
        raise HTTPException(status_code=409, detail=NO_CARD)
    choice = parse_new_mail_answer(answer)
    if choice is None or choice.files is not None:
        # This card's files are fixed lines, with no tick, so its answer
        # names no ``files`` (fix round 1). The files are the record's.
        _log.warning("email.new_mail_card_refused", reason="not_an_answer")
        raise HTTPException(status_code=422, detail=NOT_AN_ANSWER)
    to = ticked_subset(list(rec.get("to") or []), choice.to)
    cc = ticked_subset(list(rec.get("cc") or []), choice.cc)
    bcc = ticked_subset(list(rec.get("bcc") or []), choice.bcc)
    if not to or cc is None or bcc is None:
        _log.warning("email.new_mail_card_refused", reason="people")
        raise HTTPException(status_code=409, detail=PEOPLE_CHANGED)
    # Task 6226 (review P3): a plain card sends the exact text that it showed
    # and that its live send carries. Only the refusal of hidden text applies.
    body = plain_body(choice.body) if plain else checked_text(choice.body)
    subject = _clean_subject(choice.subject)
    account_id = str(rec["account_id"])
    async with _tenant_session() as db:
        # The mailbox is still the member's to send from.
        await _assert_account_owner(db, account_id, member, level="send")
    artifacts = [ArtifactAttachment(**a) for a in rec.get("artifacts") or []]
    metorite = [dict(m) for m in rec.get("metorite") or []]
    edited = subject != rec.get("subject") or body != rec.get("body")
    left_out = (len(rec.get("to") or []) + len(rec.get("cc") or []) + len(rec.get("bcc") or [])
                - len(to) - len(cc) - len(bcc))
    if plain and (edited or left_out or choice.action != "send"):
        # Task 6226: a plain card showed no form, so its late Approve sends
        # the recorded mail whole, or nothing.
        _log.warning("email.new_mail_card_refused", reason="plain_changed")
        raise HTTPException(status_code=409, detail=PEOPLE_CHANGED)
    out: dict[str, Any] = {"ok": True, "to": to, "cc": cc, "subject": subject, "body": body,
                           "edited": edited, "left_out": left_out,
                           "files": len(artifacts) + len(metorite)}
    if bcc:
        out["bcc"] = bcc
    if choice.action == "send":
        if progress is not None:
            progress["sending"] = True
        # Task 3605: the text of the card is Markdown, as the chat wrote it and
        # the member edited it. The send makes the text part and the HTML part.
        res = await send_email(SendEmailRequest(
            account_id=account_id, to=to, cc=cc or None, bcc=bcc or None, subject=subject,
            body_text=body, body_markdown=True, artifacts=artifacts or None,
            metorite_files=[MetoriteFileRef(**m) for m in metorite] or None,
        ), background, user)
        # A person that the mail server refused got nothing (review P1 of §21.15).
        refused = sorted({str(a).lower() for a in (res or {}).get("refused") or []})
        for key in ("to", "cc", "bcc"):
            if key in out:
                out[key] = [a for a in out[key] if a.lower() not in set(refused)]
        _log.info("email.new_mail_card_sent", edited=edited, left_out=left_out,
                  refused=len(refused))
        # Task 5642: the mark of the send, so a second press says when it went.
        at = await card_sent.settle(user, card_id, card_sent.SENT,
                                    provider_id=str((res or {}).get("id") or ""))
        return {**out, "action": "send", "id": (res or {}).get("id"),
                **({"sent_at": at} if at else {}),
                **({"refused": refused} if refused else {})}
    if progress is not None:
        progress["sending"] = True
    # Task 3814: one draft for one email of a chat. The thread is the one that
    # the card's record holds, and the member and the org are the session's.
    saved = await save_chat_draft(dict(
        account_id=account_id, to=to, cc=cc, bcc=bcc, subject=subject, body=body,
        artifacts=artifacts, attachments=await _metorite_attachments(user, metorite),
        from_chat=True, body_markdown=True,
    ), user, thread=str(rec.get("thread") or ""), member=owner, org=org,
        replaces=str(rec.get("replaces") or ""), act="new_mail")
    _log.info("email.new_mail_card_saved", edited=edited, left_out=left_out)
    # Task 3605: a draft holds text only, so the answer says when the
    # Markdown formatting of the text did not go into the draft.
    res = saved.result
    kept = {"formatting": res["formatting"]} if res.get("formatting") else {}
    at = await card_sent.settle(user, card_id, card_sent.SAVED)
    return {**out, "action": "save", "draft_id": str(res.get("id") or ""),
            **({"saved_at": at} if at else {}),
            **replace_fields(saved, rec), **kept}
