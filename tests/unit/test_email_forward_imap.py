"""Task 6029, the second half: a forward from an IMAP mailbox.

A forward goes to an OUTSIDE person, so each test sends through the real route,
the real ``IMAPProvider``, a fake IMAP server and a fake SMTP server. It then
reads the mail that the SMTP server got.

* Never another mail: the UID of a stored mail can name another one, and
  ``get_message_body`` read the body by that UID alone.
* One read of the mail for its body and its files, with no database session
  open, and an answer before the chat gives up.
* "Did not send" only when nothing was sent.
* Another member, another mailbox, a file of another mail.

Owning spec: ``project-docs/specs/email_app_master_plan.md`` §15.
Run: ``uv run pytest tests/unit/test_email_forward_imap.py -q -rs``
"""
from __future__ import annotations

import asyncio
import email.policy
import io
import smtplib
import ssl
import threading
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from email.generator import BytesGenerator
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common.tenant_redis import TenantRedis
from email_ingestion.providers import imap as imap_mod
from email_ingestion.providers.imap import IMAPProvider
from fastapi import HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import held_card
from gateway.routes.email.transport import attachments as att
from gateway.routes.email.transport import forward as fwd
from gateway.routes.email.transport import imap_files as files_mod
from gateway.routes.email.transport import messages, send
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_imap_files import (  # noqa: F401
    _DB_GATE,
    OWNER,
    PDF,
    PDF_2,
    _add,
    _assert_non_priv,
    _attached_mail,
    _bound,
    _BytesRedis,
    _encodings,
    _inline_files,
    _mail,
    _Mailbox,
    _nested,
    _photos,
    _purge,
    _unbound,
    _user,
    app_engine,
    promoted,
)

MAIL = "0f8fad5b-d9cb-469f-a165-70867728950e"
BOX = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
OTHER_BOX = "8d0f7780-8536-41ef-955c-f18fd2f91bf8"
TO = "buyer@outside.test"


class _Smtp:
    """The part of ``smtplib.SMTP_SSL`` that a send uses. It builds the bytes
    as ``smtplib`` does, so a header that breaks fails here too."""

    def __init__(self, *_a: Any, **_k: Any) -> None:
        if _Smtp.at == "connect":
            raise _Smtp.fault

    def login(self, *_a: Any) -> None:
        if _Smtp.at == "login":
            raise _Smtp.fault

    def send_message(self, msg: Any, to_addrs: list[str]) -> dict[str, Any]:
        if _Smtp.at == "mail":
            raise _Smtp.fault
        raw = io.BytesIO()
        BytesGenerator(raw).flatten(msg, linesep="\r\n")
        _Smtp.got.append((list(to_addrs), email.message_from_bytes(
            raw.getvalue(), policy=email.policy.default)))
        return {}

    def quit(self) -> None:
        if _Smtp.at == "quit":
            raise _Smtp.fault

    got: list[tuple[list[str], Any]]
    at: str
    fault: Exception


class _Forward:
    """A stored IMAP mail, and the forward route in front of it."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, *mails: Any, text_body: str = "Stored text.",
        html_body: str | None = None,
    ) -> None:
        self.box = box = _Mailbox(monkeypatch, *mails)
        self.mp = monkeypatch
        self.text_body, self.html_body = text_body, html_body
        _Smtp.got, _Smtp.at, _Smtp.fault = [], "", Exception()
        self.sent = _Smtp.got
        self.files: list[SimpleNamespace] = []
        h = self

        class _Db:
            async def execute(self, statement: Any, params: dict[str, Any]) -> Any:
                sql = " ".join(str(statement).split())
                if "signature" in sql or "email_assistant_settings" in sql:
                    found: list[Any] = []
                elif "uid" in params:  # the owner read of the route
                    mine = (params["uid"], params["mid"]) == (OWNER, MAIL)
                    found = [h.row] if mine else []
                elif "aid" in params:  # the owner read of one file
                    assert "p.user_id = :user_id" in sql
                    found = [r for r in box.stored if r.id == params["aid"]
                             and params["user_id"] == OWNER]
                else:
                    found = [r for r in box.stored if r.message_id == params["mid"]]
                return SimpleNamespace(fetchone=lambda: found[0] if found else None,
                                       fetchall=lambda: found)

        @asynccontextmanager
        async def _session():
            box.sessions += 1
            try:
                yield _Db()
            finally:
                box.sessions -= 1

        async def _sender(_db: Any, account_id: str, _owner: str) -> Any:
            assert account_id == BOX
            p = box.provider()
            p.credentials = {"smtp_host": "smtp.contoso.test", "smtp_port": 465,
                             "smtp_username": OWNER, "smtp_password": "x"}
            return p, None, OWNER

        async def _stored_id(_db: Any, _mid: str) -> str | None:
            return h.stored_id

        async def _no_cache(_org: Any, _row: str) -> tuple[bool, None]:
            return False, None

        for module in (fwd, att):
            monkeypatch.setattr(module, "_tenant_session", _session)
        monkeypatch.setattr(fwd, "_provider_for_account", _sender)
        monkeypatch.setattr(files_mod, "_stored_message_id_before_trash", _stored_id)
        monkeypatch.setattr(messages, "_cached_html", _no_cache)
        monkeypatch.setattr(imap_mod, "pinned_public_address", lambda *_a: "203.0.113.9")
        monkeypatch.setattr(imap_mod, "_PinnedSMTP_SSL", _Smtp)

    async def store(self, subject: str = "Mail A") -> list[SimpleNamespace]:
        """The import of the mail. Its files, in order."""
        synced = await self.box.provider().sync_messages(None)
        [msg] = [x for x in synced.messages if x.subject == subject]
        self.files = await self.box.rows(subject) if msg.attachments else []
        for n, row in enumerate(self.files):
            row.message_id, row.account_id = MAIL, BOX
            row.id = str(uuid.UUID(int=n + 1))
        self.stored_id = msg.internet_message_id
        self.row = SimpleNamespace(
            id=MAIL, account_id=BOX, provider_message_id=msg.provider_message_id,
            subject=msg.subject, from_address={"name": "S", "email": "s@contoso.test"},
            to_addresses=[], cc_addresses=[], received_at=msg.received_at,
            body_text=self.text_body, body_html=self.html_body,
            snippet="SALARY in a snippet that a past sync kept", provider="imap",
            internet_message_id=msg.internet_message_id)
        self.box.server.log.clear()
        self.box.open_at_read.clear()
        return self.files

    async def send(self, user: str = OWNER, **body: Any) -> dict[str, Any]:
        req = fwd.ForwardEmailRequest(**{"message_id": MAIL, "to": [TO], **body})
        return await fwd.forward_email(req, user=_user(user))

    async def refused(self, **kw: Any) -> HTTPException:
        with pytest.raises(HTTPException) as err:
            await self.send(**kw)
        assert self.sent == [], "the mail went out"
        return err.value

    def mail(self) -> Any:
        """The one mail that the SMTP server got."""
        [(to, msg)] = self.sent
        assert to == [TO]
        return msg


def _every(msg: Any) -> Iterator[Any]:
    """The mail and each part in it."""
    yield msg
    for part in msg.iter_parts() if msg.is_multipart() else ():
        yield from _every(part)


def _parts(msg: Any) -> list[tuple[str | None, bytes]]:
    return [(p.get_filename(), p.get_payload(decode=True)) for p in _every(msg)
            if p.get_content_disposition() == "attachment"]


def _words(msg: Any) -> str:
    """Every word of the mail that a person can read."""
    return "\n".join(str(p.get_content()) for p in _every(msg)
                     if p.get_content_maintype() == "text")


# ── The files ───────────────────────────────────────────────────────────────


async def test_a_pasted_picture_and_an_inline_file_go_with_the_forward(monkeypatch) -> None:
    """Task 6040: each is a file of the mail now, so a forward carries it."""
    h = _Forward(monkeypatch, _inline_files())
    files = await h.store()
    out = await h.send(note="See it.")
    names = ["quote.pdf", "last.pdf", "inline.pdf", "scan.xls", "photo.png"]
    assert [f.filename for f in files] == names == out["attachments"]
    assert [name for name, _data in _parts(h.mail())] == names
    assert "The body." in _words(h.mail())


async def test_an_attached_mail_goes_with_the_forward_as_one_mail(monkeypatch) -> None:
    """It had no bytes before task 6040, and the forward was refused."""
    h = _Forward(monkeypatch, _attached_mail())
    await h.store()
    await h.send()
    kinds = [(p.get_content_type(), p.get_filename()) for p in h.mail().iter_attachments()]
    assert kinds == [("message/rfc822", "attachment-0"), ("application/pdf", "inner.pdf"),
                     ("application/pdf", "outer.pdf")]


async def test_the_files_and_the_body_come_from_one_read(monkeypatch) -> None:
    """No session of the database is open while the mail server answers."""
    h = _Forward(monkeypatch, _nested())
    await h.store()
    out = await h.send(note="See the quote.")
    assert _parts(h.mail()) == [("quote.pdf", PDF)]
    assert "<p>The body.</p>" in _words(h.mail()) and "See the quote." in _words(h.mail())
    assert (out["ok"], out["attachments"], out["bytes"]) == (True, ["quote.pdf"], len(PDF))
    assert h.box.server.whole_reads() == 1
    assert h.box.open_at_read == [0]


async def test_each_file_goes_out_byte_for_byte(monkeypatch) -> None:
    h = _Forward(monkeypatch, _encodings())
    want = [(f.filename, data) for f, data in zip(await h.store(), [
        PDF, PDF_2, b"part;price\r\nnozzle;12\r\n", "Teil;Preis\r\nDüse;12,50 €\r\n".encode(),
        b"\xff\xfe\x80 not UTF-8 \xc3"], strict=True)]
    await h.send()
    assert _parts(h.mail()) == want
    assert h.box.server.whole_reads() == 1


async def test_only_the_named_files_go(monkeypatch) -> None:
    h = _Forward(monkeypatch, _photos(), html_body="<p>x</p>")
    files = await h.store()
    await h.send(attachment_ids=[files[2].id])
    assert _parts(h.mail()) == [("photo-2.jpg", b"\x02" * 4000)]


@pytest.mark.parametrize("mixed", ["text_body", "html_body"])
async def test_a_forward_takes_no_body_of_a_row_that_a_past_sync_mixed(
    monkeypatch, mixed,
) -> None:
    """A sync before task 6029 left the text or the HTML of one mail in the row
    of another. The words come from the server, so neither goes out."""
    h = _Forward(monkeypatch, _nested(), **{
        "text_body": "Stored.", "html_body": "<p>Stored.</p>",
        mixed: "SALARY of another mail"})
    await h.store()
    await h.send(include_attachments=False)
    assert "SALARY" not in _words(h.mail()) and "<p>The body.</p>" in _words(h.mail())
    assert _parts(h.mail()) == [] and h.box.server.whole_reads() == 1


async def test_a_mail_with_html_only_gets_a_text_of_its_own(monkeypatch) -> None:
    a = _mail("A")
    a.set_content("<p>Lunch at one?</p>", subtype="html")
    h = _Forward(monkeypatch, a, text_body="SALARY of another mail")
    await h.store()
    await h.send()
    assert "SALARY" not in _words(h.mail())
    [plain] = [p for p in _every(h.mail()) if p.get_content_type() == "text/plain"]
    assert "Lunch at one?" in plain.get_content()


async def test_a_reply_with_no_id_never_sends_the_mail_it_answers(monkeypatch) -> None:
    """Its stored id is the one of its PARENT, and its UID names the parent
    after the server built the folder again."""
    a = _mail("A")
    del a["Message-ID"]
    a["In-Reply-To"] = "<B@test>"
    h = _Forward(monkeypatch, a, _secret(), text_body="Stored text of A.")
    await h.store()
    h.stored_id = "<B@test>"  # what the seam reads, from thread_id
    inbox = h.box.server.boxes["INBOX"]
    h.box.server.rebuild([inbox[2][0], inbox[1][0]])
    await h.send(include_attachments=False)
    assert "SALARY" not in _words(h.mail()) and "Stored text of A." in _words(h.mail())


@pytest.mark.parametrize("name", [
    "a\r\nBcc: spy@evil.test", "a\nX-Evil: 1\n\nbody.pdf", "Quote: final.pdf", 'a "b".pdf',
    "हिन्दी\r\nX-Evil: 1.pdf", "Preis ₹.pdf", "\r\n",
])
async def test_a_name_of_a_stranger_breaks_no_header(monkeypatch, name) -> None:
    h = _Forward(monkeypatch, _add(_mail(), "a.pdf", PDF))
    [row] = await h.store()
    files_mod._REFUSED.clear()
    # The stored name is what the row holds, and the part has it too.
    monkeypatch.setattr(imap_mod, "_file_parts", _renamed(imap_mod._file_parts, name))
    row.filename, h.row.subject = name, "Offer\r\nX-Evil: 1"
    await h.send()
    msg = h.mail()
    [part] = [p for p in _every(msg) if p.get_content_disposition() == "attachment"]
    assert part.get_payload(decode=True) == PDF
    assert set(part.keys()) == {"Content-Type", "MIME-Version", "Content-Transfer-Encoding",
                                "Content-Disposition"}
    assert "Bcc" not in msg and "X-Evil" not in msg
    shown = " ".join(str(part.get_filename()).split())
    assert shown == (" ".join(name.split()) or "attachment")


def _renamed(real: Any, name: str) -> Any:
    return lambda parsed: [p._replace(filename=name) for p in real(parsed)]


# ── Never another mail ──────────────────────────────────────────────────────


def _secret() -> Any:
    """Another mail of the member. A forward of A must never carry a word of it."""
    msg = _mail("B")
    msg.set_content("SALARY LIST of B, private")
    msg.add_alternative("<p>SALARY LIST of B, private</p>", subtype="html")
    return _add(msg, "quote.pdf", PDF[::-1])


@pytest.mark.parametrize("files", [True, False], ids=["with-files", "no-files"])
@pytest.mark.parametrize("stored", ["Stored text of A.", ""], ids=["text", "no-text"])
async def test_a_forward_never_carries_another_mail(monkeypatch, files, stored) -> None:
    """The server built INBOX again, so the UID of A names B. A is at another
    UID now. Before task 6029 the forward of A took the body of B."""
    h = _Forward(monkeypatch, _nested(), _secret(), text_body=stored)
    await h.store()
    a, b = (box[0] for box in h.box.server.boxes["INBOX"].values())
    h.box.server.rebuild([b, a])
    await h.send(include_attachments=files)
    assert "SALARY" not in _words(h.mail())
    assert "<p>The body.</p>" in _words(h.mail())
    assert _parts(h.mail()) == ([("quote.pdf", PDF)] if files else [])


@pytest.mark.parametrize("cached", [False, True], ids=["no-cache", "poisoned-cache"])
async def test_a_mail_that_is_gone_sends_the_stored_text_or_nothing(
    monkeypatch, cached,
) -> None:
    """The HTML cache of the pane reads by the UID too, so it can hold B."""
    h = _Forward(monkeypatch, _nested(), _secret())
    await h.store()
    if cached:
        async def _cache(_org: Any, _row: str) -> tuple[bool, str]:
            return True, "<p>SALARY LIST of B, private</p>"
        monkeypatch.setattr(messages, "_cached_html", _cache)
    inbox = h.box.server.boxes["INBOX"]
    inbox[1] = inbox.pop(2)  # B has the UID of A, and A is gone

    err = await h.refused()
    assert err.status_code == 422
    assert err.detail.startswith(fwd.FILES_UNREAD) and "moved or was deleted" in err.detail

    await h.send(include_attachments=False)  # the offer of the pane
    assert "SALARY" not in _words(h.mail()) and "Stored text." in _words(h.mail())
    assert _parts(h.mail()) == []


@pytest.mark.parametrize("why", ["old-sent-row", "odd-message-id"])
async def test_with_no_message_id_no_body_of_the_server_goes_out(monkeypatch, why) -> None:
    """The UID alone names the mail then. An old Sent or Drafts row holds a
    bare UID and no Message-ID, and Python cuts the id ``<abc:def@x>`` so that
    no key is left. Review of PR 4341, P1-1."""
    a = _mail("A")
    if why == "odd-message-id":
        a.replace_header("Message-ID", "<abc:def@x>")
    h = _Forward(monkeypatch, a, _secret(), text_body="Stored text of A.")
    await h.store()
    inbox = h.box.server.boxes["INBOX"]
    if why == "old-sent-row":
        h.stored_id, h.row.provider_message_id = None, "2"  # the INBOX UID of B
        h.row.internet_message_id = None
    else:
        h.box.server.rebuild([inbox[2][0], inbox[1][0]])
    assert imap_mod._message_id_key(h.stored_id) == "", "this id has a key, so it proves nothing"
    await h.send(include_attachments=False)
    assert h.box.server.whole_reads() == (0 if why == "old-sent-row" else 1)
    assert "SALARY" not in _words(h.mail()) and "Stored text of A." in _words(h.mail())


async def test_a_refused_person_is_in_the_answer(monkeypatch) -> None:
    """One of three. The chat and its sent record then name the two that got
    it. Review of PR 4341, P2-3."""
    h = _Forward(monkeypatch, _nested(), html_body="<p>x</p>")
    await h.store()
    people = [TO, "gone@x.test", "c@x.test"]
    monkeypatch.setattr(_Smtp, "send_message", lambda _s, _msg, to_addrs: {
        to_addrs[1]: (550, b"no")})
    out = await h.send(to=people, include_attachments=False)
    assert out["refused"] == ["gone@x.test"]
    act = await held_card._act_forward(
        {"message_id": MAIL, "account_id": BOX}, {"to": people, "cc": [], "bcc": []}, [], _user())
    assert (act["to"], act["refused"]) == ([TO, "c@x.test"], ["gone@x.test"])


@pytest.mark.parametrize("mime", ["application/pdf\r\nX-Evil: 1", "application/p df", "pdf", ""])
async def test_a_type_of_a_stranger_breaks_no_header(monkeypatch, mime) -> None:
    h = _Forward(monkeypatch, _nested(), html_body="<p>x</p>")
    [row] = await h.store()
    row.mime_type = mime
    await h.send()
    [part] = [p for p in _every(h.mail()) if p.get_content_disposition() == "attachment"]
    assert part.get_payload(decode=True) == PDF and "X-Evil" not in part
    assert part.get_content_type() == "application/pdf"  # from the name of the file


async def test_an_approved_card_whose_mail_moved_sends_the_right_file(monkeypatch) -> None:
    """The member moved the mail between the card and the approve."""
    h = _Forward(monkeypatch, _nested())
    files = await h.store()
    h.box.server.boxes["Archive"][7] = h.box.server.boxes["INBOX"].pop(1)
    rec = {"message_id": MAIL, "account_id": BOX, "note": "For you."}
    ticked = {"to": [TO], "cc": [], "bcc": []}
    out = await held_card._act_forward(rec, ticked, [files[0].id], _user())
    assert (out["ok"], out["files"], _parts(h.mail())) == (True, 1, [("quote.pdf", PDF)])

    h.sent.clear()
    h.box.redis.store.clear()
    h.box.server.boxes["Archive"].clear()  # and now it is gone
    with pytest.raises(HTTPException) as err:
        await held_card._act_forward(rec, ticked, [files[0].id], _user())
    assert (err.value.status_code, h.sent) == (422, [])
    assert "nothing was sent" in err.value.detail


# ── The server ──────────────────────────────────────────────────────────────


async def test_a_slow_mail_server_answers_in_time_and_the_next_try_is_fast(monkeypatch) -> None:
    """The chat waits 60 s for the whole forward. The read goes on and fills
    the cache, so the next try has the files."""
    assert fwd.IMAP_READ_S + 5 < 60
    h = _Forward(monkeypatch, _nested(), html_body="<p>x</p>")
    await h.store()
    go = threading.Event()
    h.box.server.on_fetch = lambda: go.wait(10)
    monkeypatch.setattr(fwd, "IMAP_READ_S", 0.05)
    err = await h.refused()
    assert (err.status_code, err.detail.startswith(fwd.FILES_UNREAD)) == (503, True)
    go.set()
    while files_mod._READS:
        await asyncio.sleep(0.01)
    monkeypatch.setattr(fwd, "IMAP_READ_S", 10.0)
    await h.send()
    assert _parts(h.mail()) == [("quote.pdf", PDF)]
    assert h.box.server.whole_reads() == 2  # the second one is for the body


async def test_a_slow_body_never_stops_a_forward_without_files(monkeypatch) -> None:
    h = _Forward(monkeypatch, _nested())
    await h.store()
    go = threading.Event()
    h.box.server.on_fetch = lambda: go.wait(10)
    monkeypatch.setattr(fwd, "IMAP_READ_S", 0.05)
    await h.send(include_attachments=False)
    go.set()
    assert "Stored text." in _words(h.mail())
    while files_mod._READS:
        await asyncio.sleep(0.01)


@pytest.mark.parametrize("fault", [
    OSError("gone"), TimeoutError(), RuntimeError("NO"), imap_mod.imaplib.IMAP4.abort("EOF"),
], ids=["os", "timeout", "runtime", "abort"])
async def test_a_fault_of_the_mail_server_sends_nothing_and_says_so(monkeypatch, fault) -> None:
    h = _Forward(monkeypatch, _nested())
    await h.store()

    def _broken(*_a: Any, **_k: Any) -> Any:
        raise fault

    monkeypatch.setattr(h.box.server, "select", _broken)
    err = await h.refused()
    # 503: the chat shows the words of a 503, and of no other 5xx.
    assert (err.status_code, err.detail.startswith(fwd.FILES_UNREAD)) == (503, True)


async def test_the_files_over_25_mb_are_refused_before_the_read(monkeypatch) -> None:
    h = _Forward(monkeypatch, _nested())
    [row] = await h.store()
    row.size_bytes = fwd.MAX_FORWARD_BYTES + 1
    assert (await h.refused()).status_code == 413
    assert h.box.server.log == []


async def test_a_mail_over_the_cap_of_the_read_says_that_nothing_was_sent(monkeypatch) -> None:
    """The 413 of the read had no word about the send (task 6040)."""
    h = _Forward(monkeypatch, _nested())
    await h.store()
    monkeypatch.setattr(imap_mod, "FILE_MAIL_MAX_BYTES", 10)
    err = await h.refused()
    assert err.status_code == 413
    assert err.detail.startswith(fwd.FILES_UNREAD) and "nothing was sent" in err.detail


async def test_a_forward_does_not_start_after_the_proxy_gave_up(monkeypatch) -> None:
    """Task 7265. Else the member forwards it again, and both mails go."""
    h = _Forward(monkeypatch, _nested())
    await h.store()
    monkeypatch.setattr(send, "SEND_MAX_S", send.SEND_START_MIN_S - 1)
    err = await h.refused()
    assert (err.status_code, err.detail, h.sent) == (504, send.SEND_TOO_SLOW, [])


NO = send.MAIL_SERVER_REFUSED_PREFIX
UNSURE = send.SEND_UNCONFIRMED


@pytest.mark.parametrize(("at", "fault", "words"), [
    ("connect", OSError("no route"), NO),
    ("connect", ssl.SSLCertVerificationError("bad certificate"), NO),
    ("login", smtplib.SMTPAuthenticationError(535, b"no"), NO),
    ("login", TimeoutError("slow"), NO),
    ("mail", smtplib.SMTPDataError(554, b"refused"), NO),
    ("mail", smtplib.SMTPRecipientsRefused({TO: (550, b"no")}), NO),
    ("mail", smtplib.SMTPNotSupportedError("SMTPUTF8"), NO),
    ("mail", smtplib.SMTPServerDisconnected("closed"), UNSURE),
    # After the data, a line that is no refusal: the server has the mail.
    ("mail", smtplib.SMTPDataError(251, b"ok"), UNSURE),
    ("mail", smtplib.SMTPDataError(-1, b"garbage"), UNSURE),
    ("mail", smtplib.SMTPResponseException(500, "Line too long."), UNSURE),
    ("mail", TimeoutError("slow"), UNSURE),
    ("mail", ConnectionResetError(), UNSURE),
])
async def test_did_not_send_only_when_nothing_was_sent(monkeypatch, at, fault, words) -> None:
    """After a dropped line the mail may have gone. A member who reads "did
    not send" sends it twice."""
    h = _Forward(monkeypatch, _nested(), html_body="<p>x</p>")
    await h.store()
    _Smtp.at, _Smtp.fault = at, fault
    err = await h.refused(include_attachments=False)
    assert err.status_code == 502
    assert err.detail.startswith(words)


@pytest.mark.parametrize("why", ["no-id", "down", "slow"])
async def test_a_mail_with_html_only_and_no_proof_sends_nothing(monkeypatch, why) -> None:
    """The stored HTML can be of another mail, and there is no stored text. An
    empty forward went out, and the answer said that it was right."""
    h = _Forward(monkeypatch, _nested(), text_body=" ", html_body="<p>Stored.</p>")
    await h.store()
    go = threading.Event()
    if why == "no-id":
        h.row.internet_message_id = None
    elif why == "down":
        monkeypatch.setattr(h.box.server, "select", lambda *_a, **_k: 1 / 0)
    else:
        h.box.server.on_fetch = lambda: go.wait(10)
        monkeypatch.setattr(fwd, "IMAP_READ_S", 0.05)
    err = await h.refused(include_attachments=False)
    go.set()
    assert (err.status_code, err.detail) == (503, fwd.BODY_UNREAD)
    while files_mod._READS:
        await asyncio.sleep(0.01)


async def test_a_mail_with_no_words_at_all_still_goes(monkeypatch) -> None:
    """The server proved it, so it is a mail with a file and no words."""
    a = _add(_mail("A"), "scan.pdf", PDF)
    a.get_payload()[0].set_content("")
    h = _Forward(monkeypatch, a, text_body="", html_body="<p>SALARY of another mail</p>")
    await h.store()
    await h.send()
    assert _parts(h.mail()) == [("scan.pdf", PDF)] and "SALARY" not in _words(h.mail())


@pytest.mark.parametrize("fault", [
    smtplib.SMTPServerDisconnected("closed"), TimeoutError(), OSError("reset"),
], ids=["closed", "slow", "reset"])
async def test_a_fault_of_the_goodbye_is_a_sent_mail(monkeypatch, fault) -> None:
    h = _Forward(monkeypatch, _nested())
    await h.store()
    _Smtp.at, _Smtp.fault = "quit", fault
    assert (await h.send())["ok"] is True
    assert _parts(h.mail()) == [("quote.pdf", PDF)]


# ── Ownership ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ask", [
    {"user": "mallory@outside.test"},
    {"account_id": OTHER_BOX},
    {"attachment_ids": [str(uuid.UUID(int=99))]},
], ids=["another-member", "another-mailbox", "a-file-of-another-mail"])
async def test_what_is_not_the_members_own_is_404_and_asks_no_server(monkeypatch, ask) -> None:
    h = _Forward(monkeypatch, _nested())
    await h.store()
    other = SimpleNamespace(**{**vars(h.files[0]), "id": str(uuid.UUID(int=99)),
                               "message_id": str(uuid.uuid4())})
    h.box.stored.append(other)
    assert (await h.refused(**ask)).status_code == 404
    assert h.box.server.log == []


# ── R8 ──────────────────────────────────────────────────────────────────────


@_DB_GATE
class TestOnARealDatabase:
    async def test_the_forward_of_an_imap_mail(
        self, monkeypatch, promoted, app_engine,  # noqa: F811
    ) -> None:
        """The two sessions, the SQL of the read and row level security. The
        row has no HTML, so the body comes from the server too."""
        _assert_non_priv(app_engine)
        box = _Mailbox(monkeypatch, _nested())
        monkeypatch.undo()
        rows = await box.rows()
        _Smtp.got, _Smtp.at = [], ""
        redis = _BytesRedis()
        org, member = promoted.org_a, f"fwd-{uuid.uuid4().hex[:8]}@em-fwd.test"

        def _provider(*_a: Any) -> IMAPProvider:
            p = box.provider()
            p.credentials = {"smtp_host": "smtp.contoso.test", "smtp_port": 465,
                             "smtp_username": member, "smtp_password": "x"}
            return p

        monkeypatch.setattr(files_mod, "get_tenant_redis",
                            lambda *, binary=False: TenantRedis(redis))
        monkeypatch.setattr(core, "_decrypt_credentials", lambda _blob: ({}, None))
        monkeypatch.setattr(core, "_instantiate_provider", _provider)
        monkeypatch.setattr(imap_mod, "pinned_public_address", lambda *_a: "203.0.113.9")
        monkeypatch.setattr(imap_mod, "_PinnedSMTP_SSL", _Smtp)
        with promoted.admin_engine.begin() as c:
            acc = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, 'imap', :u, 'x', "
                "CAST(:o AS uuid)) RETURNING id"), {"u": member, "o": org}).scalar_one())
            mid = str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, "
                "internet_message_id, folder, from_address, to_addresses, subject, "
                "body_text, received_at, organization_id) VALUES (CAST(:a AS uuid), '1', "
                "'<A@test>', 'inbox', '{}'::jsonb, '[]'::jsonb, 'Offer', 'Stored.', :r, "
                "CAST(:o AS uuid)) RETURNING id"),
                {"a": acc, "o": org, "r": rows[0].received_at}).scalar_one())
            for r in rows:
                c.execute(text(
                    "INSERT INTO email_attachments (id, message_id, filename, mime_type, "
                    "size_bytes, provider_attachment_id, organization_id) VALUES "
                    "(CAST(:i AS uuid), CAST(:m AS uuid), :n, 'application/pdf', :s, :p, "
                    "CAST(:o AS uuid))"),
                    {"i": r.id, "m": mid, "n": r.filename, "s": r.size_bytes,
                     "p": r.provider_attachment_id, "o": org})
        dsn = promoted.app_url.render_as_string(hide_password=False)
        req = fwd.ForwardEmailRequest(message_id=mid, to=[TO])
        try:
            async with tenant_engine_scope(dsn):
                with _bound(org):
                    with pytest.raises(HTTPException) as err:
                        await fwd.forward_email(req, user=_user("other@x.test", org))
                    assert (err.value.status_code, _Smtp.got) == (404, [])
                    out = await fwd.forward_email(req, user=_user(member, org))
                with _bound(promoted.org_b):
                    with pytest.raises(HTTPException) as err:
                        await fwd.forward_email(req, user=_user(member, promoted.org_b))
                    assert err.value.status_code == 404
            assert out["attachments"] == ["quote.pdf"]
            [(_to, msg)] = _Smtp.got
            assert _parts(msg) == [("quote.pdf", PDF)]
            assert "<p>The body.</p>" in _words(msg)
            assert box.server.whole_reads() == 1
        finally:
            _purge(promoted.admin_engine, [acc])
