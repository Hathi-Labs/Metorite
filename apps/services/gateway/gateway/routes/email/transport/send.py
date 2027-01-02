"""Transport · send — outbound send (and the learn-from-sent hook into the
automation layer via a deferred import)."""

from __future__ import annotations

import asyncio
import smtplib
import ssl
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common import member_actions
from email_ingestion.providers.base import ProviderTooSlow
from fastapi import BackgroundTasks, Depends, HTTPException
from gateway.routes.email import act_features
from gateway.routes.email.core import (
    SIGN_IN_REFUSED,
    _log,
    _provider_for_account,
    _tenant_session,
    router,
    signed_in_provider,
)
from gateway.routes.email.mailbox_access import mailbox_predicate
from gateway.routes.email.transport import sent_mark
from gateway.sent_anyway import WRITE_AGAIN_SECS, keeps_the_send, took
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text

#: The words of a send that the member's own mail server (IMAP/SMTP) did not
#: take. The provider's own text names the host and the reason, never the
#: password, so it shows as it is (review of the IMAP connect branch, P3).
MAIL_SERVER_REFUSED_PREFIX = "The mail server did not send this mail. "

#: The words of a send whose end is not known (task 6029). The mail server can
#: take a mail and then answer late or drop the connection, so these words
#: never say that nothing was sent. `lib/forward.ts` reads them.
SEND_UNCONFIRMED = (
    "We could not confirm that it was sent. Look in Sent before you send it again."
)


#: The most seconds of one send, from the request to the answer (task 7265).
#: The Next proxy gives up at 120 s, and the member then reads a failure. A
#: mail that goes after that goes twice, because the member sends it again.
SEND_MAX_S = 112.0
#: A send does not start at the provider with less time than this.
SEND_START_MIN_S = 15.0
SEND_TOO_SLOW = (
    "This took too long, so the mail was not sent. Try again.")


@contextmanager
def _sent_in_time(provider: Any, send_by: float) -> Iterator[None]:
    """Give the provider the end of its time, or answer 504 with nothing sent."""
    provider.send_by = send_by
    try:
        if send_by - time.monotonic() < SEND_START_MIN_S:
            raise ProviderTooSlow
        yield
    except ProviderTooSlow:
        raise HTTPException(status_code=504, detail=SEND_TOO_SLOW) from None


def smtp_said_no(exc: BaseException) -> bool:
    """True when *exc* proves that the mail server did not take the mail.

    `SMTPNotSupportedError` comes before the mail leaves this machine. A code
    that is no refusal, or text of smtplib itself (a line too long), can come
    after the server took the mail."""
    return isinstance(
        exc, (smtplib.SMTPRecipientsRefused, smtplib.SMTPNotSupportedError),
    ) or (isinstance(exc, smtplib.SMTPResponseException)
          and 400 <= exc.smtp_code < 600 and not isinstance(exc.smtp_error, str))


@contextmanager
def _mail_server_refused(provider: object) -> Iterator[None]:
    """Answer 502 with words when an IMAP mailbox's SMTP send fails.

    Before this, a refused address, a bad certificate or the 60 s deadline
    reached the member as a bare 500. Only the IMAP provider is mapped: the
    Gmail and Microsoft errors keep their own paths.

    Task 6029: "did not send" only when the server said no, or when the send
    never started. After any other fault the mail may have gone, and a member
    who reads "did not send" sends it twice."""
    try:
        yield
    except (OSError, ssl.SSLError, smtplib.SMTPException) as exc:
        if type(provider).__name__ != "IMAPProvider":
            raise
        if not smtp_said_no(exc) and getattr(provider, "mail_started", True) is not False:
            _log.warning("email.send_unconfirmed", error=type(exc).__name__)
            raise HTTPException(status_code=502, detail=SEND_UNCONFIRMED) from None
        reason = str(exc).strip() or type(exc).__name__
        raise HTTPException(
            status_code=502, detail=MAIL_SERVER_REFUSED_PREFIX + reason[:300]) from None

class SendAttachment(BaseModel):
    filename: str
    mime_type: str = "application/octet-stream"
    content_b64: str  # base64-encoded file content

    @field_validator("mime_type", mode="before")
    @classmethod
    def _a_type_with_two_parts(cls, value: object) -> str:
        """A browser gives no type for a file that it does not know. Such a
        value, and one with no ``/``, is ``application/octet-stream``."""
        main, _, sub = str(value or "").strip().partition("/")
        return f"{main}/{sub}" if main and sub else "application/octet-stream"


class ArtifactAttachment(BaseModel):
    """Attach a file from the sender's own agent workspace by path.

    Lets the email-assistant attach files it produced, and lets the compose UI
    attach the files the member uploaded. Resolved server-side. H-201 part 2:
    the sender's own ``personal`` workspace is a source
    (``workspace._member_agent_workspace``). A shared agent's clone holds the
    run output of every tenant, so it is never a source. Task 3598: a file of
    a chat folder of a shared agent never goes by this model. It goes only as
    an ``artifact:<agent>:<path>`` Metorite file, which pins a digest
    (``metorite_files``). The model carries no tenant field."""
    path: str  # workspace-relative path (e.g. "outputs/quote.pdf")
    name: str | None = None  # display filename (defaults to the file's name)
    agent: str | None = None  # source agent workspace (defaults to email-assistant)


class SendEmailRequest(BaseModel):
    account_id: str
    to: list[str]
    subject: str
    body_text: str
    body_html: str | None = None
    # Task 3605: True when ``body_text`` is Markdown, as the email assistant
    # writes it. The send then makes the text part and the HTML part with
    # ``markdown_mail.mail_bodies``. A request with ``body_html`` too gets 422.
    body_markdown: bool = False
    cc: list[str] | None = None
    bcc: list[str] | None = None
    reply_to_message_id: str | None = None
    # SG-5c (``email_app_master_plan.md`` §23.3.6 decision 6): what the mail is,
    # for its signature. With None, a send with ``reply_to_message_id`` is a
    # reply and any other one is new. The composer names a forward.
    kind: Literal["new", "reply", "forward"] | None = None
    attachments: list[SendAttachment] | None = None
    # Workspace artifacts to attach (resolved to bytes server-side).
    artifacts: list[ArtifactAttachment] | None = None
    # H-392: Metorite files that the member can see, each with the digest
    # that its card showed (``metorite_files.resolve_metorite_files``).
    metorite_files: list[MetoriteFileRef] | None = None
    # HRD-10d-3 (task 3824): the local id of the newest message of the thread
    # that the card of this reply saw (``thread_head``). Only a chat tool
    # with ``CHAT_CARD_PRECONDITION_ORGS`` on names it. With it, a newer
    # message in the thread is a 409 before any provider call
    # (:func:`refuse_changed_thread`). With no value the send is as before.
    expect_thread: str | None = Field(default=None, min_length=1, max_length=64)


class MetoriteFileRef(BaseModel):
    """One Metorite file of a send: its reference and the SHA-256 of the bytes
    that the card named. A file that changed since then sends nothing."""

    ref: str = Field(max_length=600)
    digest: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


SendEmailRequest.model_rebuild()


def _artifact_refused(agent: str, rel: str) -> HTTPException:
    """The 422 of a workspace file that a send does not take, after a warning."""
    from acb_common import get_logger

    get_logger("gateway.email.send").warning(
        "email.artifact_ref_refused", agent=agent[:80], path=rel[:200])
    return HTTPException(
        status_code=422,
        detail=(
            f"The attachment '{rel[:200]}' is not a file in your own "
            "workspace, so nothing was sent."
        ),
    )


def _resolve_artifact(
    ref: ArtifactAttachment, user_email: str | None, *,
    organization_id: str | None, chat_files: bool,
) -> tuple[Path, tuple[Path, str] | None]:
    """The path of one ref, and ``(tenant dir, path)`` when the file is in a
    chat folder. The body of :func:`resolve_artifact_path`."""
    from gateway.routes.workspace import (
        _chat_thread_file,
        _is_blocked_path,
        _member_agent_workspace,
        _safe_resolve,
    )

    agent = (ref.agent or "email-assistant").strip() or "email-assistant"
    rel = (ref.path or "").strip()
    ws = _member_agent_workspace(agent, user_email) if rel else None
    full = None
    if ws is not None and not _is_blocked_path(rel):
        try:
            full = _safe_resolve(ws, rel)
        except HTTPException:
            full = None
    if full is not None and full.is_file():
        return full, None
    # Task 3598: the member's own workspace has no such file. With
    # *chat_files* on, a chat folder of the shared agent that the ref names is
    # the next source, and only for a chat that the member may write to.
    chat = (_chat_thread_file(ref.agent, rel, user_email, organization_id)
            if chat_files and rel else None)
    if chat is None:
        raise _artifact_refused(agent, rel)
    return chat[0] / chat[1], chat


def _read_chat_file(ref: ArtifactAttachment, chat: tuple[Path, str]) -> bytes:
    """The bytes of a chat file, opened with ``acb_skills.safe_open``.

    A container can write a chat folder, so a link at any depth, or a file
    that went away after the check, fails the send with the 422 of
    :func:`_artifact_refused`. A file over the cap of a held send
    (``held_card.MAX_FILES_BYTES``) answers 422. The read takes at most one
    byte over the cap, so a file that grows after the size check is refused
    too, and memory never holds more than the cap and one byte."""
    import os

    from acb_skills import safe_open
    from gateway.routes.email.automation.held_card import MAX_FILES_BYTES

    agent = (ref.agent or "email-assistant").strip() or "email-assistant"
    rel = (ref.path or "").strip()
    too_large = HTTPException(status_code=422, detail=(
        f"The attachment '{rel[:200]}' is larger than "
        f"{MAX_FILES_BYTES // (1024 * 1024)} MB, so nothing was sent."))
    try:
        fh = safe_open.open_read(*chat)
        if fh is None:
            raise _artifact_refused(agent, rel)
        with fh:
            if os.fstat(fh.fileno()).st_size > MAX_FILES_BYTES:
                raise too_large
            got = fh.read(MAX_FILES_BYTES + 1)
    except (safe_open.UnsafePath, OSError):
        raise _artifact_refused(agent, rel) from None
    if len(got) > MAX_FILES_BYTES:
        raise too_large
    return got


def resolve_artifact_path(
    ref: ArtifactAttachment, user_email: str | None, *,
    organization_id: str | None = None, chat_files: bool = False,
) -> Path:
    """THE resolver of one workspace file of a send: its path, or a 422.

    The file must be in the sending member's OWN workspace of its source
    agent (default ``email-assistant``). H-201 part 2
    (``projects_ai_chat.md`` §21.14): that source is only
    ``workspace._member_agent_workspace``, so a shared agent's clone is never
    read. The path goes through ``_safe_resolve``, and ``_is_blocked_path``
    refuses ``.env``, ``.git/`` and every other secret name.

    Task 3598: with *chat_files* on, a file of a chat folder of a shared
    agent's tenant dir is the next source (``workspace._chat_thread_file``).
    The member must be able to write to that chat. *organization_id* is the
    sender's tenant, from the server-side identity, never from the request.
    ``None`` refuses each chat file. A failed room lookup answers 503, and
    the check reads the database, so an async caller runs this in a thread.

    Only ``metorite_files._artifact`` turns *chat_files* on, for an
    ``artifact:<agent>:<path>`` ref of a chat that is not held. Only that
    ref pins a digest of the bytes that the card showed (H-392). A room
    member or a container of the chat can change a chat file after the card.
    So the bare path and the ``<agent>:<path>`` form keep *chat_files* off,
    and each refuses a chat file, as before task 3598.

    H-201 part 3 (§21.15, the P1 of the part 2 review): a refused ref FAILS
    the send with 422, and a warning names it. The old rule skipped it, so
    the mail went out without the file that the member asked for.

    Task 2491: :func:`load_artifact_attachments` (the send) and
    :func:`refused_artifacts` (the check before a card) both call this rule,
    so the check and the send keep one rule. Fences:
    ``tests/unit/test_email_files_before_card.py``,
    ``tests/unit/test_email_attach_shared_agent.py``."""
    return _resolve_artifact(
        ref, user_email, organization_id=organization_id, chat_files=chat_files)[0]


def refused_artifacts(
    refs: list[ArtifactAttachment], user_email: str | None,
) -> list[str]:
    """The path of each ref that a send refuses, as the ref gives it.

    Task 2491. A check before a card: it runs :func:`resolve_artifact_path`,
    the rule of the send, on each ref. It reads no bytes and sends nothing.
    A card that names a file that the send refuses costs the member an
    approval for a mail that cannot go. A chat file is refused here (task
    3598): it goes only as an ``artifact:`` ref, which pins a digest."""
    refused: list[str] = []
    for ref in refs:
        try:
            resolve_artifact_path(ref, user_email)
        except HTTPException as exc:
            if exc.status_code != 422:
                raise
            refused.append(ref.path)
    return refused


def load_artifact_attachments(
    refs: list[ArtifactAttachment] | None,
    user_email: str | None = None, *,
    organization_id: str | None = None, chat_files: bool = False,
) -> list[dict]:
    """Resolve workspace-artifact references to ``[{filename, content,
    mime_type}]`` for a provider. Each ref resolves through
    :func:`resolve_artifact_path`, and a refused ref fails the whole send
    with 422 (H-201 part 3). This fails closed.

    Task 3598: *chat_files* is on only for an ``artifact:`` ref
    (``metorite_files._artifact``). A chat file is read with
    :func:`_read_chat_file`."""
    if not refs:
        return []
    import mimetypes

    out: list[dict] = []
    for ref in refs:
        full, chat = _resolve_artifact(
            ref, user_email, organization_id=organization_id, chat_files=chat_files)
        content = full.read_bytes() if chat is None else _read_chat_file(ref, chat)
        mime, _ = mimetypes.guess_type(full.name)
        out.append({
            "filename": ref.name or full.name,
            "content": content,
            "mime_type": mime or "application/octet-stream",
        })
    return out


@router.post("/send")
@keeps_the_send
async def send_email(
    req: SendEmailRequest,
    background: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """Send a new email from a connected account.

    A reply names the mail it answers in ``reply_to_message_id``, as its
    provider id or as its local id. That mail must be in the sending mailbox
    of the member, or the route answers 404 before any provider call, the
    sign-in of the provider too (EM-T8a, D-EM-19, MB-6). A local id becomes
    the provider id here, so a chat reply threads (MB-5).
    """
    send_by = time.monotonic() + SEND_MAX_S
    owner = user.email or "anonymous"
    # Task 6226: the sent-mail mark, first, before any read, the provider
    # sign-in and the provider call, so the window of a late press is short.
    # Off unless CHAT_LATE_PLAIN_SEND_ORGS or CHAT_LATE_FORWARD_DRAFT_SEND_ORGS
    # names the org. It never fails the send, and it never refuses or changes it.
    await sent_mark.note_send(
        str(getattr(user, "organization_id", None) or ""), owner,
        subject=req.subject, to=req.to, cc=req.cc, bcc=req.bcc)
    # Task 3605: a Markdown body becomes the two parts here, before any read.
    body_text, body_html = _bodies_of(req)
    from gateway.routes.email.signature import (
        build_signed_bodies,
        signature_forms,
    )

    # EM-T4a-4 slice 3 (task 599). This block reads each fact that the send
    # needs, and it closes before the first provider call. Another member's
    # mailbox is 404 here.
    async with _tenant_session() as db:
        reply_pmid, reply_thread_id = await _reply_target(
            db, req.account_id, req.reply_to_message_id, owner)
        if req.expect_thread is not None and req.reply_to_message_id:
            # HRD-10d-3: the thread is read again from the stored rows, and
            # never from the request, before the provider signs in.
            await refuse_changed_thread(
                db, owner, req.account_id, reply_thread_id, reply_pmid,
                req.expect_thread)
        provider, store, _address = await _provider_for_account(
            db, req.account_id, owner)
        forms = await signature_forms(db, req.account_id)

    # NO session is open from here to the end of the send. A refused sign-in is
    # 401, and a rotated token goes into a new session at the end of the block.
    async with signed_in_provider(
        provider, store, req.account_id, refused=SIGN_IN_REFUSED,
    ):
        attachments: list[dict] | None = None
        if req.attachments:
            import base64 as _b64
            try:
                attachments = [
                    {
                        "filename": a.filename,
                        "mime_type": a.mime_type,
                        "content": _b64.b64decode(a.content_b64),
                    }
                    for a in req.attachments
                ]
            except Exception as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid attachment encoding: {exc}",
                ) from exc

        # Resolve any workspace-artifact attachments (agent-created files)
        # to bytes and merge them in alongside base64 attachments.
        # Task 5785: an `email-attachment:<id>` entry is a pasted reference to
        # an attachment of the member's own mail. It reads through the owned
        # fetch of the download route, and never as a workspace path.
        from gateway.routes.email.transport.attachments import (
            owned_attachment_files,
            split_email_attachment_refs,
        )

        mail_ids, workspace_refs = split_email_attachment_refs(req.artifacts)
        artifact_atts = load_artifact_attachments(workspace_refs, user.email)
        if artifact_atts:
            attachments = (attachments or []) + artifact_atts
        if mail_ids:
            attachments = (attachments or []) + await owned_attachment_files(
                user, mail_ids,
                held=sum(len(a["content"]) for a in attachments or [])
                - sum(len(a.get("content") or b"") for a in artifact_atts or []))
        # H-392: each Metorite file resolves again as the member, and it
        # goes only while its bytes are the bytes that the card named.
        if req.metorite_files:
            from gateway.routes.email.transport.metorite_files import (
                check_digests,
                resolve_metorite_files,
            )

            files = await resolve_metorite_files(
                user, [m.ref for m in req.metorite_files])
            check_digests(files, {m.ref: m.digest for m in req.metorite_files})
            attachments = (attachments or []) + [
                {"filename": f.name, "content": f.content, "mime_type": f.mime}
                for f in files]

        # Append the account's HTML signature once, here at the single send
        # choke point (with a plain-text fallback), so every reply / new
        # message carries it. The drafter no longer bakes it into the body.
        # WS-17 SG-2 (D-EM-66): the resolver gives it, with the kind of
        # this mail. A body that holds the form a draft path wrote keeps
        # that form, so the mail carries one signature. SG-5a: a rendered
        # form counts only above the quote, in ``for_body`` and in the
        # dedupe and the swap of ``build_signed_bodies``.
        # Task 3605: a Markdown body holds no quoted thread, so the
        # signature goes at the end of both parts.
        quoted_thread = not req.body_markdown
        signature = forms.for_body(
            req.kind or ("reply" if req.reply_to_message_id else "new"), body_text,
            quoted_thread=quoted_thread)
        send_text, send_html = build_signed_bodies(
            signature, body_text, body_html,
            quoted_thread=quoted_thread, above_quote=forms.rendered)

        # ``_reply_target`` resolved the conversation id of the message
        # being replied to, so the provider threads the reply. Gmail needs
        # the *thread* id (passing a message id as threadId fails to
        # thread — the "separate email" bug), while Outlook still replies
        # via the message id. Both go to the provider, which uses whichever
        # it needs.
        # A mail that Gmail cannot take answers 413 (EM-G3c-1 item 7).
        # ``drafting`` imports this module, so the mapper comes in here.
        # Outlook sends large files through a draft, so a file can fail there
        # (task 7265).
        from gateway.routes.email.automation.drafting import (
            _file_not_attached,
            _mail_too_large,
        )
        with (_mail_too_large(), _file_not_attached(),
              _mail_server_refused(provider), _sent_in_time(provider, send_by)):
            msg_id = await provider.send_message(
                to=req.to,
                subject=req.subject,
                body_text=send_text,
                body_html=send_html,
                cc=req.cc,
                bcc=req.bcc,
                reply_to_message_id=reply_pmid,
                attachments=attachments,
                thread_id=reply_thread_id,
            )
        # §21.15 review P1: the recipients that the mail server refused. Only
        # the SMTP path can tell. A caller reports a person as sent only when
        # the server did not refuse that person.
        refused = sorted(getattr(provider, "last_refused", None) or ())
        answer = {"id": msg_id, "ok": True, **({"refused": refused} if refused else {})}
        took(answer)  # task 6754: from here the mail has gone

        # If this was a reply, learn from how the user edited the AI's draft.
        if req.reply_to_message_id and body_text and reply_thread_id:
            try:
                from gateway.routes.email.automation import (
                    _cleanup_thread_drafts,
                    _learn_from_sent,
                    _mark_thread_replied,
                )
                # Trash the AI draft left in the thread (EM-G11c2, G7).
                # FIRST: `_learn_from_sent` deletes the `email_ai_drafts`
                # row that tells a Metorite draft from the member's own.
                background.add_task(
                    _cleanup_thread_drafts, req.account_id, reply_thread_id)
                background.add_task(
                    _learn_from_sent, req.account_id, reply_thread_id,
                    body_text)
                # Move the thread out of "Reply" → Awaiting Reply /
                # Done. Pass the just-sent reply so the AI judges the
                # thread WITH it (the send isn't mirrored locally yet).
                background.add_task(
                    _mark_thread_replied, req.account_id, reply_thread_id,
                    body_text, req.subject)
            except Exception:
                pass

    # WS-PZ MM-1: one row in the act record, with the recipients and no text.
    # A refused recipient is no target (§21.15 review P1).
    await record_sent_act(
        user, act="reply" if req.reply_to_message_id else "send",
        item_id=str(msg_id or "sent"), mailbox_id=req.account_id,
        features={"is_reply": bool(req.reply_to_message_id),
                  "new_thread": not req.reply_to_message_id,
                  **act_features.of_address(req.to[0] if req.to else None)},
        targets=member_actions.sent_to(
            [*req.to, *(req.cc or []), *(req.bcc or [])], refused))
    return answer


async def record_sent_act(user: UserContext, *, act: str, **fields: Any) -> None:
    """One row in the act record for a mail that has gone, in a NEW session.

    The mail is out, so nothing here may change the answer (EM-T4a-4 slice 3).
    A refused connect raises a plain ``OSError`` or ``TimeoutError``, which
    :func:`keeps_the_send` does not keep. So this catches each error, and the
    log names the class only. The write has a limit, because the member waits.
    Dark behind MEMBER_ACTIONS_ORGS: with it off, no session opens."""
    try:
        if not member_actions.enabled_for(member_actions.org_of(user)):
            return
        async with asyncio.timeout(WRITE_AGAIN_SECS), _tenant_session() as db:
            await member_actions.record_act(
                db, org=member_actions.org_of(user), member=user.email or "",
                app="email", act=act, via="app", item_kind="email", **fields)
    except Exception as exc:  # the class only: the text can hold a value
        _log.warning("email.sent_act_not_recorded", act=act, error=type(exc).__name__)


class PlainSendNotStarted(Exception):
    """The send call of :func:`send_plain_as_owner` (or of
    :func:`send_plain_to_many_as_owner`) never started.

    The mailbox did not load, or it did not sign in. No mail went, so the
    caller may try again later. ``code`` is a short code for the row."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class PlainSendPartlyRefused(Exception):
    """The mail server took the send of :func:`send_plain_to_many_as_owner`,
    but it refused some addresses.

    The mail went to each other address, so the caller never tries the send
    again (B8). ``refused`` holds the refused addresses, sorted, and
    ``provider_id`` holds the provider id of the sent mail."""

    def __init__(self, refused: list[str], provider_id: str) -> None:
        self.refused = refused
        self.provider_id = provider_id
        super().__init__(f"{len(refused)} refused")


def _not_started_code(exc: BaseException) -> str:
    if isinstance(exc, HTTPException) and exc.status_code == 404:
        return "mailbox_not_found"
    return "sign_in_failed"


def _bound_org() -> str:
    """The bound tenant of a job send, for its sent-mail mark (task 6226).
    "" when none is bound: then no mark is written."""
    try:
        from acb_common.db import current_tenant

        return str(current_tenant() or "")
    except Exception:
        return ""


async def send_plain_as_owner(
    owner: str, account_id: str, to: str, subject: str, body_text: str,
) -> str:
    """Send one plain-text mail from the private mailbox of *owner*.

    CRM-FORMS S13c (task 5350, ``crm_conversational.md`` N4). The thank-you
    job of ``routes/crm/form_mail_job.py`` is the one caller. It is narrow on
    purpose: one address, no Cc, no attachment, no signature and no HTML.
    ``send_email`` adds a signature and an HTML part, so the job does not use it.

    It loads the mailbox with *owner*, never with no user (B1). So the owner
    predicate of the mailbox seam runs, and the mailbox of another member
    answers 404. The load has a short session of the bound tenant, and NO
    session is open while the provider signs in and sends (EM-T4a-4 slice 4a).

    A failure before the send call raises :class:`PlainSendNotStarted`. A
    raise after the send call starts goes up as it is, because the mail may
    have gone, and the caller never tries it again (B8). A token store that
    fails or hangs after the send changes no answer. Returns the provider id
    of the sent mail."""
    if not str(owner or "").strip():
        raise ValueError("a plain send needs the mailbox owner")
    from gateway.routes.email.automation.drafting import _mail_too_large

    await sent_mark.note_send(_bound_org(), owner, subject=subject, to=[to])
    started = False
    try:
        async with _tenant_session() as db:
            provider, store, _address = await _provider_for_account(
                db, account_id, owner)
        async with signed_in_provider(
            provider, store, account_id, refused=SIGN_IN_REFUSED,
        ):
            started = True
            with _mail_too_large(), _mail_server_refused(provider):
                return await provider.send_message(
                    to=[to], subject=subject, body_text=body_text, body_html=None)
    except Exception as exc:
        if started:
            raise
        raise PlainSendNotStarted(_not_started_code(exc)) from exc


@dataclass(frozen=True)
class PlainMailbox:
    """A mailbox that :func:`load_plain_mailbox` loaded for its owner. It is
    not signed in. The credentials stay out of its repr."""

    owner: str
    account_id: str
    provider: Any = field(repr=False)
    store: Any = field(repr=False)


async def load_plain_mailbox(db: Any, owner: str, account_id: str) -> PlainMailbox:
    """Load the mailbox of :func:`send_plain_to_many_as_owner`, on the session
    *db* of the checks (EM-T4a-4 slice 4d).

    It loads with *owner*, never with no user (B1). A load that fails raises
    :class:`PlainSendNotStarted`."""
    if not str(owner or "").strip():
        raise ValueError("a plain send needs the mailbox owner")
    try:
        provider, store, _address = await _provider_for_account(db, account_id, owner)
    except Exception as exc:
        raise PlainSendNotStarted(_not_started_code(exc)) from exc
    return PlainMailbox(owner, account_id, provider, store)


async def send_plain_to_many_as_owner(
    mailbox: PlainMailbox, to: list[str], subject: str, body_text: str,
) -> str:
    """Send one plain-text mail to each address of *to*, from *mailbox*.

    CH-TEAM-2a (task 6007, ``whatsapp_assistant_channel.md`` §19.3). The email
    adapter of a team channel (``team_channels/email_adapter.py``) is the one
    caller. It keeps each rule of :func:`send_plain_as_owner`: all addresses
    go in ``to``, with no Cc, no Bcc, no attachment, no signature and no HTML.

    The caller loaded *mailbox* with :func:`load_plain_mailbox`, and it closed
    that session. NO session is open while the provider signs in and sends
    (EM-T4a-4 slice 4d). A failure before the send call raises
    :class:`PlainSendNotStarted`. A raise after the send call starts goes up
    as it is, and no code tries the send again (B8). A token store that fails
    or hangs after the send changes no answer.

    When the mail server refuses some addresses (``provider.last_refused``,
    as :func:`send_email` reads it), it raises :class:`PlainSendPartlyRefused`
    after the token store. Else it returns the provider id of the sent
    mail."""
    provider = mailbox.provider
    addresses = [str(a).strip() for a in to if str(a or "").strip()]
    if not addresses:
        raise ValueError("a plain send needs one address or more")
    from gateway.routes.email.automation.drafting import _mail_too_large

    await sent_mark.note_send(_bound_org(), mailbox.owner, subject=subject, to=addresses)
    started = False
    try:
        async with signed_in_provider(
            provider, mailbox.store, mailbox.account_id, refused=SIGN_IN_REFUSED,
        ):
            started = True
            with _mail_too_large(), _mail_server_refused(provider):
                msg_id = await provider.send_message(
                    to=addresses, subject=subject, body_text=body_text, body_html=None)
            refused = sorted(getattr(provider, "last_refused", None) or ())
    except Exception as exc:
        if started:
            raise
        raise PlainSendNotStarted(_not_started_code(exc)) from exc
    if refused:
        raise PlainSendPartlyRefused(refused, str(msg_id or ""))
    return msg_id


#: The 404 of a reply whose mail is not in the sending mailbox (EM-T8a).
REPLY_NOT_IN_MAILBOX = (
    "The mail this reply answers is not in the sending mailbox. "
    "Reply from the mailbox that received it."
)


#: The 422 of a send that names a Markdown body and an HTML body (task 3605).
MARKDOWN_AND_HTML = "Send a Markdown body or an HTML body, not both."


def _bodies_of(req: SendEmailRequest) -> tuple[str, str | None]:
    """The text part and the HTML part of a send, before the signature.

    Task 3605: with ``body_markdown`` the one converter
    (``markdown_mail.mail_bodies``) makes both parts from ``body_text``. A
    body with no real structure keeps its text and gets no HTML, so it sends
    as before. ``build_signed_bodies`` then adds the signature once to each
    part. Without the flag, the request's own parts go as they are.

    A fault of the converter, an import fault too, sends the text alone, as
    before task 3605. A card act has spent its answer and its record when it
    calls this, so a 500 here would lose the member's mail."""
    if not req.body_markdown:
        return req.body_text, req.body_html
    if req.body_html is not None:
        raise HTTPException(status_code=422, detail=MARKDOWN_AND_HTML)
    try:
        from gateway.routes.email.markdown_mail import mail_bodies

        return mail_bodies(req.body_text)
    except Exception as exc:  # the mail goes as text, never a 500
        from acb_common import get_logger

        get_logger("gateway.email.send").warning(
            "email.markdown_failed", error=type(exc).__name__)
        return req.body_text, None


def _as_uuid(value: str) -> str | None:
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None


def reply_row_match(
    reply_to: str, alias: str = "",
) -> tuple[str, dict[str, str]]:
    """The WHERE arm and the params that find the mail a reply answers.

    ``reply_to`` is the local row id or the provider id of the mail. ``id``
    is a uuid and ``provider_message_id`` is text, so each one gets its own
    typed parameter. One parameter for both made Postgres raise ``operator
    does not exist: text = uuid`` (live defect, 2026-10-11,
    ``email_app_master_plan.md`` §17.11). A value that is not a UUID can only
    be a provider id. ``drafting.upsert_draft`` uses it too. Fence:
    ``tests/unit/test_email_reply_draft_save.py``."""
    col = f"{alias}." if alias else ""
    local_id = _as_uuid(reply_to)
    if local_id is None:
        return f"{col}provider_message_id = :rid", {"rid": reply_to}
    return (f"({col}id = CAST(:lid AS uuid) OR "
            f"{col}provider_message_id = :rid)",
            {"lid": local_id, "rid": reply_to})


async def _reply_target(
    db, account_id: str, reply_to: str | None, owner: str,
) -> tuple[str | None, str | None]:
    """The provider id and the thread id of the mail a send answers.

    ``reply_to`` is the provider id or the local id of a mail IN THE SENDING
    MAILBOX, and that mailbox must belong to ``owner``. Anything else answers
    404, so a reply never asks the provider to answer a mail of another
    mailbox (EM-T8a, D-EM-19, MB-6). The route calls this BEFORE the provider
    session, so a refused reply makes no provider call at all. A new message
    has no ``reply_to`` and gets ``(None, None)``.

    Each arm of the match uses an index: the primary key for a local id, and
    the unique ``(account_id, provider_message_id)`` for a provider id. A
    cast ``id::text`` would read every row of the mailbox.
    """
    if not reply_to:
        return None, None
    aid = _as_uuid(account_id)
    if aid is None:
        raise HTTPException(status_code=404, detail="Account not found")
    match, params = reply_row_match(reply_to, "em")
    params.update(aid=aid, uid=owner)
    row = (await db.execute(text(
        "SELECT em.provider_message_id, em.thread_id FROM email_messages em "
        "JOIN email_accounts ea ON ea.id = em.account_id "
        "WHERE em.account_id = CAST(:aid AS uuid) AND "
        + mailbox_predicate("ea", uid="uid", level="send") + " "
        f"AND {match} "
        "ORDER BY (em.provider_message_id = :rid) DESC LIMIT 1"
    ), params)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=REPLY_NOT_IN_MAILBOX)
    return row.provider_message_id, row.thread_id


# ── HRD-10d-3: a newer message in the thread of a reply (task 3824) ─────────
#
# ``chat_failure_modes.md`` §6 row HRD-10d-3. A reply card shows the thread as
# it was. Another message can come into the thread while the card waits: the
# other person answered, or the member replied from another device. The send
# then refuses, because the reply can be out of date.

#: The newest message of one thread of one mailbox that is not a draft. The
#: owner predicate is the one mailbox seam, and FORCE RLS keeps another
#: organization out. A draft never counts, so the card's own draft and a
#: draft that the member saves do not move it. The order is total, so the
#: card and the send pick the same row from the same rows.
THREAD_HEAD_SQL = (
    "SELECT em.id::text AS id, em.provider_message_id, em.received_at, em.from_address"
    " FROM email_messages em JOIN email_accounts ea ON ea.id = em.account_id"
    " WHERE em.account_id = CAST(:aid AS uuid) AND em.thread_id = :tid"
    " AND LOWER(COALESCE(em.folder, '')) NOT IN ('drafts', 'draft')"
    " AND {owner}"
    " ORDER BY em.received_at DESC NULLS LAST, em.id DESC LIMIT 1")

#: The words of the 409 of a reply whose thread has a newer message.
THREAD_CHANGED_WORDS = (
    "A newer message came into this conversation after the card showed, so "
    "nothing was sent.")


async def thread_head(db, owner: str, account_id: str, thread_id: str | None):
    """The row of :data:`THREAD_HEAD_SQL`, or None. THE one read of the head
    of a thread: the card takes its marker from it, and the send compares
    against it. A mail with no thread has no head."""
    if not thread_id or _as_uuid(account_id) is None:
        return None
    sql = THREAD_HEAD_SQL.format(owner=mailbox_predicate("ea", uid="uid", level="read"))
    return (await db.execute(text(sql), {
        "aid": _as_uuid(account_id), "tid": thread_id, "uid": owner})).fetchone()


def _sender_of(row) -> str:
    """The address of the From of a stored row, or ""."""
    import json

    frm = getattr(row, "from_address", None)
    if isinstance(frm, str):
        try:
            frm = json.loads(frm or "{}")
        except ValueError:
            frm = {}
    return str((frm or {}).get("email") or "") if isinstance(frm, dict) else ""


async def refuse_changed_thread(
    db, owner: str, account_id: str, thread_id: str | None,
    answered_pmid: str | None, expect: str,
) -> None:
    """Answer 409 ``thread_changed`` when the thread of a reply has a message
    that is newer than *expect*, the head that its card saw.

    The head is read again from the stored rows (:func:`thread_head`). It
    passes when it is *expect*, when it is the mail that the reply answers,
    and when the thread has no head. Any other head is a message that came
    after the card, so nothing is sent. *expect* is only compared, and no
    row is read by it, so a marker of another thread or another mailbox is
    refused too. ``detail.newer`` names the From and the time of that
    message, and the tool fences each value."""
    from acb_skills.reply_card import THREAD_CHANGED

    head = await thread_head(db, owner, account_id, thread_id)
    if head is None or head.id == _as_uuid(expect) or (
            answered_pmid and head.provider_message_id == answered_pmid):
        return
    when = head.received_at.isoformat() if getattr(
        head.received_at, "isoformat", None) else str(head.received_at or "")
    from acb_common import get_logger

    get_logger("gateway.email.send").warning(
        "email.send_refused", reason=THREAD_CHANGED)
    raise HTTPException(status_code=409, detail={
        "reason": THREAD_CHANGED, "message": THREAD_CHANGED_WORDS,
        "newer": {"from": _sender_of(head), "received_at": when}})


class ImportArtifactRequest(BaseModel):
    source_agent: str
    source_path: str
    name: str | None = None


@router.post("/artifacts/import")
async def import_artifact(
    req: ImportArtifactRequest,
    user: UserContext = Depends(get_current_user),
):
    """Copy a file from the caller's own workspace of another agent into the
    email-assistant workspace (``agent-data/``) so it can be attached to
    emails and browsed / downloaded in the email artifact picker. Returns the
    new email-assistant-relative path.

    H-201 part 2 (``projects_ai_chat.md`` §21.14). Both ends resolve only
    through ``workspace._member_agent_workspace``, so a shared agent's clone
    is never a source. The path goes through ``_safe_resolve``, and
    ``_is_blocked_path`` refuses every secret name. A refusal is 404."""
    import shutil
    from pathlib import Path

    from gateway.routes.workspace import (
        _is_blocked_path,
        _member_agent_workspace,
        _safe_resolve,
    )

    src_ws = _member_agent_workspace(req.source_agent, user.email)
    dst_ws = _member_agent_workspace("email-assistant", user.email)
    if not src_ws or not dst_ws:
        raise HTTPException(status_code=404, detail="Workspace not found")

    rel = (req.source_path or "").strip()
    if not rel or _is_blocked_path(rel):
        raise HTTPException(status_code=404, detail="Source artifact not found")
    try:
        src = _safe_resolve(src_ws, rel)
    except HTTPException:
        raise HTTPException(status_code=404, detail="Source artifact not found") from None
    if not src.is_file():
        raise HTTPException(status_code=404, detail="Source artifact not found")

    dest_dir = (dst_ws / "agent-data").resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    # Sanitise to a bare filename (no directory traversal in the chosen name).
    fname = Path(req.name or src.name).name or src.name
    dest = dest_dir / fname
    # Avoid clobbering an existing file — suffix " (1)", " (2)", …
    if dest.exists():
        stem, suffix = dest.stem, dest.suffix
        i = 1
        while (dest_dir / f"{stem} ({i}){suffix}").exists():
            i += 1
        dest = dest_dir / f"{stem} ({i}){suffix}"
    shutil.copy2(src, dest)

    rel = str(dest.relative_to(dst_ws.resolve())).replace("\\", "/")
    return {"path": rel, "name": dest.name}
