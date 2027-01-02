"""A mail with 17 MB of files goes out through each provider (task 7265).

The composer takes 18,000,000 bytes of files (``draftAutosave.ts``). These
fences prove the gateway side of that limit, with the REAL provider classes.

* Gmail and Outlook run on ``httpx.MockTransport``, and SMTP runs on a real
  socket to a small server in this file. No mail leaves this machine.
* The file that arrives has the bytes of the file that went in.
* Outlook takes a large file only on a draft. So a direct send with more than
  ``_INLINE_SEND_MAX_BYTES`` of files makes a draft, adds the files and sends it.
* A refusal for the size answers 413 "This mail is too large to send.", from
  Graph and from SMTP too. Any other refusal keeps its own words.

**Hermetic.** No database.

Run::

    uv run pytest tests/unit/test_email_18mb_mail.py -v -rs
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
import smtplib
import socket
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from email import message_from_bytes
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import email_ingestion.providers.gmail as gmail_mod
import httpx
import pytest
from email_ingestion.providers import imap as imap_mod
from email_ingestion.providers import outlook as outlook_mod
from email_ingestion.providers.base import (
    ProviderAttachmentFailed,
    ProviderDidNotAnswer,
    ProviderMailTooLarge,
    ProviderTooSlow,
    mail_work,
)
from email_ingestion.providers.imap import IMAPProvider
from email_ingestion.providers.outlook import OutlookMailTooLarge
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email.automation import drafting
from gateway.routes.email.transport import attachments as att_mod
from gateway.routes.email.transport import imap_files
from gateway.routes.email.transport import send as send_mod
from gateway.routes.email.transport.send import SendAttachment, SendEmailRequest

from tests.unit._attachment_provider import put_sender

# ``fake`` and ``wire`` are fixtures, so the imports are load-bearing.
from tests.unit.test_gmail_send_and_drafts import (  # noqa: F401
    _ME,
    RAVI,
    _draft_row,
    _Gmail,
    _provider,
    _route_patches,
    _Rows,
    fake,
)
from tests.unit.test_outlook_attachments import (  # noqa: F401
    _file,
    _Graph,
    _wired_provider,
    wire,
)

LOCAL_DRAFT_ID = "00000000-0000-4000-8000-0000000000d1"
DETAIL = "This mail is too large to send."
#: 17,000,000 bytes that are not all the same, so a lost part shows.
BIG = (bytes(range(251)) * 67_730)[:17_000_000]
SIZE_CODE = {"error": {"code": "ErrorMessageSizeExceeded"}}


def _sent_file(mail: bytes) -> bytes:
    [part] = [p for p in message_from_bytes(mail).walk() if p.get_filename()]
    assert part.get_filename() == "quote.pdf"
    return part.get_payload(decode=True)


# ── Gmail ──────────────────────────────────────────────────────────────────


async def test_gmail_sends_a_17_mb_file(fake: _Gmail) -> None:  # noqa: F811
    await _provider().send_message(
        to=[RAVI], subject="Quote", body_text="See the file.",
        attachments=[_file(content=BIG)])

    [upload] = fake.uploads
    assert (upload.method, upload.path) == ("POST", "/messages/send")
    assert _sent_file(upload.mail) == BIG
    assert len(upload.mail) < 25_000_000


async def test_a_gmail_draft_keeps_its_17_mb_file_over_an_autosave(
        fake: _Gmail) -> None:  # noqa: F811
    """The autosave names no file, and the draft still holds it."""
    p = _provider()
    mid = await p.create_draft(to=[RAVI], subject="Quote", body_text="v1",
                               attachments=[_file(content=BIG)])

    await p.update_draft(mid, to=[RAVI], body_text="v2")

    assert _sent_file(fake.uploads[-1].mail) == BIG


async def test_gmail_waits_longer_than_30_s_for_a_mail_with_files(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Each call that moves the files has the long wait, and it stays under
    the 120 s of the Next proxy."""
    waits: dict[tuple[str, str], float] = {}
    real = fake.handle

    async def _spy(request: httpx.Request) -> httpx.Response:
        path = request.url.path.rsplit("/me", 1)[-1]
        if request.url.params.get("format") == "raw":
            path = "raw"
        waits[(request.method, path)] = request.extensions["timeout"]["read"]
        return await real(request)

    # The class itself, because ``fake`` replaced ``httpx.AsyncClient``.
    transport, client = httpx.MockTransport(_spy), httpx._client.AsyncClient

    def _client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _client)
    p = _provider()
    mid = await p.create_draft(to=[RAVI], subject="Quote", body_text="v1",
                               attachments=[_file()])
    mid = await p.update_draft(mid, to=[RAVI], body_text="v2")
    await p.send_draft(mid)

    assert 30 < gmail_mod.GMAIL_FILES_TIMEOUT_S < 120
    moved = {k: v for k, v in waits.items()
             if k[0] in ("POST", "PUT") or k[1] == "raw"}
    assert len(moved) == 4, moved
    assert moved.pop(("POST", "/drafts/send")) == gmail_mod.GMAIL_DRAFT_SEND_TIMEOUT_S
    assert set(moved.values()) == {gmail_mod.GMAIL_FILES_TIMEOUT_S}


def test_the_steps_of_a_send_end_before_the_proxy_gives_up() -> None:
    """Else the member reads a failure, tries again, and the mail goes twice."""
    assert drafting.SIGN_MAX_S + gmail_mod.GMAIL_DRAFT_SEND_TIMEOUT_S <= 100
    assert drafting.SAVE_MAX_S < 120
    assert send_mod.SEND_MAX_S < 120
    assert outlook_mod._PREPARE_SEND_MAX_S + 30 < 120


# ── Outlook ────────────────────────────────────────────────────────────────


class _SendingGraph(_Graph):
    """``_Graph``, which also sends a draft and takes ``/me/sendMail``."""

    send_answer: tuple[int, Any] = (202, None)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path in ("/v1.0/me/messages/draft-1/send", "/v1.0/me/sendMail"):
            self.requests.append(request)
            status, body = self.send_answer
            return httpx.Response(status, json=body)
        return await super().handle(request)

    def order(self) -> list[str]:
        """The Graph writes, in order, with no PUT of the upload host."""
        return [f"{r.method} {r.url.path.removeprefix('/v1.0/me')}"
                for r in self.requests
                if r.url.host != "outlook.office.com" and r.method != "GET"]


@pytest.mark.parametrize("reply", [False, True], ids=["new", "reply"])
async def test_outlook_sends_a_17_mb_file_through_a_draft(
        wire, reply: bool) -> None:  # noqa: F811
    """``/me/sendMail`` refuses a body over about 4 MB, so the file goes
    through an upload session. A reply stays a reply, with its own subject."""
    service = wire(_SendingGraph())

    out = await _wired_provider().send_message(
        to=[RAVI], cc=["c@x.test"], bcc=["b@x.test"], subject="My subject", body_text="See it.",
        reply_to_message_id="m-1" if reply else None,
        attachments=[_file(content=BIG)])

    assert out == "sent"
    assert bytes(service.received) == BIG
    order = service.order()
    assert order[0] == "POST /messages" + ("/m-1/createReply" if reply else "")
    assert order[-1] == "POST /messages/draft-1/send"
    assert not any(o.startswith("DELETE") for o in order)
    written: dict[str, Any] = {}
    for r in service.requests:
        if r.method == "PATCH" or r.url.path == "/v1.0/me/messages":
            written.update(json.loads(r.content))
    assert written["subject"] == "My subject"
    assert written["toRecipients"] == [{"emailAddress": {"address": RAVI}}]
    assert written["ccRecipients"] == [{"emailAddress": {"address": "c@x.test"}}]
    assert written["bccRecipients"] == [{"emailAddress": {"address": "b@x.test"}}]


async def test_outlook_keeps_the_one_request_for_small_files(wire) -> None:  # noqa: F811
    service = wire(_SendingGraph())

    await _wired_provider().send_message(
        to=[RAVI], subject="s", body_text="b", attachments=[_file()])

    assert service.order() == ["POST /sendMail"]


async def test_outlook_counts_the_text_of_a_mail_with_a_file(wire) -> None:  # noqa: F811
    """2.5 MB of files and 1 MB of text pass the 4 MB of one request."""
    service = wire(_SendingGraph())

    await _wired_provider().send_message(
        to=[RAVI], subject="s", body_text="b", body_html="x" * 1_000_000,
        attachments=[_file(content=BIG[:2_500_000])])

    assert service.order()[-1] == "POST /messages/draft-1/send"


@pytest.mark.parametrize(("answer", "error", "deleted"), [
    ((413, {}), OutlookMailTooLarge, True),
    ((400, SIZE_CODE), OutlookMailTooLarge, True),
    ((403, {"error": {"code": "ErrorAccessDenied"}}), httpx.HTTPStatusError, True),
    ((500, {}), httpx.HTTPStatusError, False),
    ((503, {}), ProviderDidNotAnswer, False),
], ids=["413", "size-code", "403", "500", "503"])
async def test_a_refused_outlook_send_leaves_no_draft(
        wire, answer: tuple[int, Any], error: type[Exception],  # noqa: F811
        deleted: bool) -> None:
    """A refusal deletes the draft that the send made. After a 5xx the mail
    may have gone, so the draft stays as the evidence."""
    service = wire(_SendingGraph())
    service.send_answer = answer

    with pytest.raises(error):
        await _wired_provider().send_message(
            to=[RAVI], subject="s", body_text="b", attachments=[_file(content=BIG)])

    assert ("DELETE /messages/draft-1" in service.order()) is deleted


@pytest.mark.parametrize("small", [True, False], ids=["post", "session"])
async def test_a_file_that_graph_refuses_for_its_size_is_too_large(
        wire, monkeypatch: pytest.MonkeyPatch, small: bool) -> None:  # noqa: F811
    """A size refusal of a file reads as the size, and the new draft goes."""
    service = wire(_SendingGraph())
    end = "/attachments" if small else "/createUploadSession"
    real = service.handle

    async def _refuse(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith(end):
            service.requests.append(request)
            return httpx.Response(413, json={})
        return await real(request)

    monkeypatch.setattr(service, "handle", _refuse)
    service = wire(service)

    with pytest.raises(OutlookMailTooLarge):
        await _wired_provider().create_draft(
            to=[RAVI], subject="s", body_text="b",
            attachments=[_file(content=b"x" if small else BIG)])

    assert service.order()[-1] == "DELETE /messages/draft-1"


@pytest.mark.parametrize("step", ["body", "subject"])
async def test_a_reply_that_fails_before_the_send_leaves_no_draft(
        wire, monkeypatch: pytest.MonkeyPatch, step: str) -> None:  # noqa: F811
    service = wire(_SendingGraph())
    real = service.handle

    async def _fail(request: httpx.Request) -> httpx.Response:
        if request.method == "PATCH" and step in json.loads(request.content):
            service.requests.append(request)
            return httpx.Response(500, json={})
        return await real(request)

    monkeypatch.setattr(service, "handle", _fail)
    service = wire(service)

    with pytest.raises(httpx.HTTPStatusError):
        await _wired_provider().send_message(
            to=[RAVI], subject="s", body_text="b", reply_to_message_id="m-1",
            attachments=[_file(content=BIG)])

    order = service.order()
    assert order[-1] == "DELETE /messages/draft-1"
    assert "POST /messages/draft-1/send" not in order


async def test_a_slow_upload_ends_before_the_send(
        wire, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """The time limit stops the upload, removes the draft and sends nothing."""
    service = wire(_SendingGraph())
    real = service.handle

    async def _slow(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT":
            await asyncio.sleep(30)
        return await real(request)

    monkeypatch.setattr(service, "handle", _slow)
    monkeypatch.setattr(outlook_mod, "_PREPARE_SEND_MAX_S", 0.5)
    service = wire(service)

    with pytest.raises(ProviderAttachmentFailed):
        await _wired_provider().send_message(
            to=[RAVI], subject="s", body_text="b", attachments=[_file(content=BIG)])

    order = service.order()
    assert order[-1] == "DELETE /messages/draft-1"
    assert "POST /messages/draft-1/send" not in order


@pytest.mark.parametrize(("status", "code", "size"), [
    (413, "", True),
    (400, "ErrorMessageSizeExceeded", True),
    (400, "ErrorAttachmentSizeLimitExceeded", True),
    (400, "RequestBodyTooLarge", True),
    (400, "ErrorQuotaExceeded", False),
    (403, "ErrorAccessDenied", False),
])
def test_only_a_graph_size_refusal_reads_as_the_size(
        status: int, code: str, size: bool) -> None:
    answer = httpx.Response(status, json={"error": {"code": code}})
    assert outlook_mod._graph_too_large(answer) is size


def test_the_inline_limit_fits_one_request_of_graph() -> None:
    assert outlook_mod._INLINE_SEND_MAX_BYTES * 4 / 3 < 4_000_000


# ── SMTP, on a real socket ─────────────────────────────────────────────────


class _SmtpServer:
    """One SMTP session on 127.0.0.1. It keeps the mail that it takes."""

    def __init__(self, *, size: int = 40_000_000, at_mail: str = "250 ok",
                 at_end: str = "250 ok") -> None:
        self.size, self.at_mail, self.at_end = size, at_mail, at_end
        self.mail = b""
        self._listen = socket.create_server(("127.0.0.1", 0))
        self._listen.settimeout(30)
        self.port = self._listen.getsockname()[1]
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._listen.close()
        self._thread.join(10)

    def _run(self) -> None:
        try:
            conn, _ = self._listen.accept()
        except OSError:
            return
        with conn, conn.makefile("rwb") as io:
            conn.settimeout(30)

            def say(line: str) -> None:
                io.write(line.encode() + b"\r\n")
                io.flush()

            say("220 test")
            while line := io.readline():
                verb = line[:4].upper()
                if verb == b"EHLO":
                    say("250-test")
                    say(f"250 SIZE {self.size}")
                elif verb == b"MAIL":
                    say(self.at_mail)
                elif verb == b"DATA":
                    say("354 go")
                    got = []
                    while (row := io.readline()) not in (b".\r\n", b""):
                        got.append(row[1:] if row.startswith(b"..") else row)
                    self.mail = b"".join(got)
                    say(self.at_end)
                elif verb == b"QUIT":
                    say("221 bye")
                    return
                else:
                    say("250 ok")


@pytest.fixture()
def smtp(monkeypatch: pytest.MonkeyPatch):
    """Start a server, and point the pinned SMTP class at it. TLS and the
    sign-in are off, because the server is this process."""
    servers: list[_SmtpServer] = []

    def _start(**kw: Any) -> tuple[_SmtpServer, IMAPProvider]:
        server = _SmtpServer(**kw)
        servers.append(server)
        monkeypatch.setattr(imap_mod, "pinned_public_address", lambda *_a: "127.0.0.1")
        monkeypatch.setattr(imap_mod, "_PinnedSMTP_SSL", imap_mod._PinnedSMTP)
        monkeypatch.setattr(imap_mod._PinnedSMTP, "login", lambda *_a, **_k: None)
        return server, IMAPProvider({
            "imap_host": "imap.example.com", "imap_username": "me@example.com",
            "imap_password": "pw", "smtp_host": "smtp.example.com",
            "smtp_port": server.port, "smtp_use_starttls": False})

    yield _start
    for server in servers:
        server.close()


async def test_smtp_sends_a_17_mb_file(smtp) -> None:
    server, p = smtp()

    await p.send_message(to=[RAVI], subject="Quote", body_text="See it.",
                         attachments=[_file(content=BIG)])

    assert _sent_file(server.mail) == BIG


def test_a_large_smtp_send_has_a_longer_limit_under_the_proxy() -> None:
    assert imap_mod.SMTP_TOTAL_S < imap_mod.SMTP_LARGE_TOTAL_S < 120
    assert imap_mod.SMTP_LARGE_STEP_S < imap_mod.SMTP_LARGE_TOTAL_S


@pytest.mark.parametrize("large", [True, False], ids=["large", "small"])
async def test_smtp_uses_the_longer_limits_for_large_files_only(
        smtp, monkeypatch: pytest.MonkeyPatch, large: bool) -> None:
    totals: list[float] = []
    steps: list[float | None] = []
    deadline, send = imap_mod._Deadline, imap_mod._PinnedSMTP.send_message

    def _deadline(seconds: float, **kw: Any) -> Any:
        totals.append(seconds)
        return deadline(seconds, **kw)

    def _send(self: Any, *a: Any, **kw: Any) -> Any:
        steps.append(self.sock.gettimeout())
        return send(self, *a, **kw)

    _server, p = smtp()
    monkeypatch.setattr(imap_mod, "_Deadline", _deadline)
    monkeypatch.setattr(imap_mod._PinnedSMTP, "send_message", _send)

    await p.send_message(to=[RAVI], subject="s", body_text="b",
                         attachments=[_file(content=BIG if large else b"x")])

    assert totals == [imap_mod.SMTP_LARGE_TOTAL_S if large else imap_mod.SMTP_TOTAL_S]
    assert steps == [imap_mod.SMTP_LARGE_STEP_S if large else 30]


@pytest.mark.parametrize(("code", "words", "size"), [
    (552, b"Message size exceeds fixed maximum message size", True),
    (552, b"5.3.4 Message size exceeds fixed limit", True),
    (552, b"5.2.3 Your message exceeded the limits", True),
    (554, b"5.3.4 Message too big", True),
    (552, b"5.7.0 This message was blocked", False),
    (552, b"5.2.2 The mailbox is full", False),
    (550, b"5.7.1 Relay denied", False),
    (554, b"Transaction failed", False),
])
def test_only_a_size_refusal_reads_as_the_size(
        code: int, words: bytes, size: bool) -> None:
    assert imap_mod._smtp_size_refusal(smtplib.SMTPDataError(code, words)) is size


@pytest.mark.parametrize("answers", [
    {"at_mail": "552 5.3.4 Message size exceeds fixed limit"},
    {"at_end": "552 5.3.4 Message size exceeds fixed limit"},
], ids=["at-mail", "after-the-data"])
async def test_smtp_raises_the_size_error(smtp, answers: dict[str, str]) -> None:
    _server, p = smtp(**answers)

    with pytest.raises(ProviderMailTooLarge):
        await p.send_message(to=[RAVI], subject="s", body_text="b",
                             attachments=[_file()])


# ── the routes ─────────────────────────────────────────────────────────────


def test_a_pasted_file_has_the_limit_of_the_attach_button() -> None:
    root = Path(__file__).resolve().parents[2]
    source = (root / "workbench/control_plane/src/app/email/lib/draftAutosave.ts"
              ).read_text(encoding="utf-8")
    [limit] = re.findall(r"FILES_MAX_BYTES = ([\d_]+);", source)
    assert int(limit) == att_mod.MAX_REFERENCED_BYTES
    assert "18 MB" in att_mod.REFERENCED_TOO_LARGE


class _Slow:
    """A provider whose draft write takes 30 s."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def update_draft(self, *_a: Any, **_kw: Any) -> str:
        await asyncio.sleep(30)
        return "draft-2"

    async def create_draft(self, **_kw: Any) -> str:
        await asyncio.sleep(30)
        return "draft-2"

    async def send_draft(self, draft_id: str) -> None:
        self.sent.append(draft_id)


async def test_a_signed_draft_that_takes_too_long_is_not_sent(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The route itself has the limit. Nothing goes, and the row stays."""
    db, provider = _Rows(_draft_row("draft-1"), "Asha"), _Slow()
    _route_patches(monkeypatch, db, provider)
    monkeypatch.setattr(drafting, "SIGN_MAX_S", 0.05)

    with pytest.raises(HTTPException) as caught:
        await drafting.send_draft_endpoint(
            drafting.DraftSendRequest(account_id="acc-1", draft_id=LOCAL_DRAFT_ID),
            BackgroundTasks(), user=_ME)

    assert (caught.value.status_code, caught.value.detail) == (
        504, drafting.SIGN_TOO_SLOW_DETAIL)
    assert provider.sent == []
    assert not any(s.lstrip().startswith("DELETE FROM email_messages") for s in db.statements)


@pytest.mark.parametrize("signature", ["Asha", ""], ids=["signed", "unsigned"])
async def test_a_draft_send_does_not_start_after_the_proxy_gave_up(
        monkeypatch: pytest.MonkeyPatch, signature: str) -> None:
    class _Quick(_Slow):
        async def update_draft(self, *_a: Any, **_kw: Any) -> str:
            return "draft-1"

    provider = _Quick()
    _route_patches(monkeypatch, _Rows(_draft_row("draft-1"), signature), provider)
    monkeypatch.setattr(drafting, "SEND_MAX_S", send_mod.SEND_START_MIN_S - 1)

    with pytest.raises(HTTPException) as caught:
        await drafting.send_draft_endpoint(
            drafting.DraftSendRequest(account_id="acc-1", draft_id=LOCAL_DRAFT_ID),
            BackgroundTasks(), user=_ME)

    assert (caught.value.status_code, caught.value.detail) == (
        504, send_mod.SEND_TOO_SLOW)
    assert provider.sent == []


@pytest.mark.parametrize("draft_id", [None, LOCAL_DRAFT_ID], ids=["new", "update"])
async def test_a_draft_save_that_takes_too_long_ends(
        monkeypatch: pytest.MonkeyPatch, draft_id: str | None) -> None:
    """The Next proxy gives up at 120 s, so a save has one limit in all."""
    _route_patches(monkeypatch, _Rows(_draft_row("draft-1"), ""), _Slow())
    monkeypatch.setattr(drafting, "SAVE_MAX_S", 0.05)

    with pytest.raises(HTTPException) as caught:
        await drafting.upsert_draft(
            drafting.DraftUpsertRequest(
                account_id="acc-1", to=[RAVI], body="b", draft_id=draft_id),
            user=_ME)

    assert (caught.value.status_code, caught.value.detail) == (
        504, drafting.SAVE_TOO_SLOW_DETAIL)
    # The picked files are in the page only, and a refresh drops them.
    assert "efresh" not in drafting.SAVE_TOO_SLOW_DETAIL


def _direct_send(monkeypatch: pytest.MonkeyPatch, provider: Any) -> None:
    @asynccontextmanager
    async def _session(*_a: Any, **_kw: Any) -> AsyncIterator[Any]:
        yield _Rows(None, "")

    monkeypatch.setattr(send_mod, "_tenant_session", _session)
    put_sender(monkeypatch, send_mod, provider)


async def test_a_send_does_not_start_after_a_slow_read_of_the_files(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The proxy gave up during the read, so a mail now would go twice."""
    sent: list[Any] = []

    class _Sends:
        async def send_message(self, **kw: Any) -> str:
            sent.append(kw)
            return "m-1"

    async def _slow_files(*_a: Any, **_kw: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(0.2)
        return [_file()]

    _direct_send(monkeypatch, _Sends())
    monkeypatch.setattr(att_mod, "owned_attachment_files", _slow_files)
    monkeypatch.setattr(send_mod, "SEND_MAX_S", send_mod.SEND_START_MIN_S + 0.1)
    req = _send_request().model_copy(update={"artifacts": [
        send_mod.ArtifactAttachment(path="email-attachment:x")]})

    with pytest.raises(HTTPException) as caught:
        await send_mod.send_email(req, BackgroundTasks(), user=_ME)

    assert (caught.value.status_code, caught.value.detail) == (
        504, send_mod.SEND_TOO_SLOW)
    assert sent == []


async def test_the_provider_gets_only_the_time_that_is_left(
        fake: _Gmail, smtp, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """SMTP takes the shorter limit, and Gmail does not start with no time."""
    totals: list[float] = []
    deadline = imap_mod._Deadline

    def _deadline(seconds: float, **kw: Any) -> Any:
        totals.append(seconds)
        return deadline(seconds, **kw)

    monkeypatch.setattr(imap_mod, "_Deadline", _deadline)
    _server, p = smtp()
    p.send_by = time.monotonic() + 20
    await p.send_message(to=[RAVI], subject="s", body_text="b",
                         attachments=[_file(content=BIG)])
    assert 10 <= totals[0] <= 20
    p.send_by = time.monotonic() + 1
    with pytest.raises(ProviderTooSlow):
        await p.send_message(to=[RAVI], subject="s", body_text="b",
                             attachments=[_file()])

    gmail = _provider()
    gmail.send_by = time.monotonic() + 1
    with pytest.raises(ProviderTooSlow):
        await gmail.send_message(to=[RAVI], subject="s", body_text="b",
                                 attachments=[_file()])
    assert fake.uploads == []


async def test_outlook_does_not_send_with_no_time_left(wire) -> None:  # noqa: F811
    service = wire(_SendingGraph())
    p = _wired_provider()
    p.send_by = time.monotonic() + 20

    with pytest.raises(ProviderTooSlow):
        await p.send_message(to=[RAVI], subject="s", body_text="b",
                             attachments=[_file(content=BIG)])

    assert service.order() == []


async def test_a_gmail_send_has_its_limit_in_all(
        fake: _Gmail, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Google can have the mail by then, so the error is "did not answer"."""
    async def _slow(request: httpx.Request) -> httpx.Response:
        if "/upload/" not in request.url.path:
            return await fake.handle(request)
        await asyncio.sleep(30)
        raise AssertionError("the limit did not end the send")

    transport, client = httpx.MockTransport(_slow), httpx._client.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **kw: client(
        *a, **{**kw, "transport": transport}))
    monkeypatch.setattr(gmail_mod, "SEND_MIN_S", 0.0)
    monkeypatch.setattr(gmail_mod, "GMAIL_FILES_TIMEOUT_S", 0.1)

    with pytest.raises(ProviderDidNotAnswer):
        await _provider().send_message(to=[RAVI], subject="s", body_text="b",
                                       attachments=[_file()])


async def test_two_large_mails_at_once_are_built_off_the_loop(
        smtp, monkeypatch: pytest.MonkeyPatch) -> None:
    running, peak, threads = 0, 0, set()
    lock = threading.Lock()

    def _job() -> None:
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.05)
        with lock:
            running -= 1

    await asyncio.gather(*(mail_work(_job) for _ in range(6)))
    assert peak == 2

    part = gmail_mod._attachment_part

    def _part(att: dict[str, Any]) -> Any:
        threads.add(threading.current_thread().name.rsplit("_", 1)[0])
        return part(att)

    monkeypatch.setattr(gmail_mod, "_attachment_part", _part)
    _server, p = smtp()
    await p.send_message(to=[RAVI], subject="s", body_text="b", attachments=[_file()])
    assert threads == {"mail-build"}


async def test_the_send_route_counts_the_picked_files(
        monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []

    async def _files(*_a: Any, held: int = 0, **_kw: Any) -> list[dict[str, Any]]:
        seen.append(held)
        raise HTTPException(status_code=413, detail="stop")

    _direct_send(monkeypatch, _Refuses(AssertionError()))
    monkeypatch.setattr(att_mod, "owned_attachment_files", _files)
    refs = [send_mod.ArtifactAttachment(path="email-attachment:x")]
    with pytest.raises(HTTPException):
        await send_mod.send_email(
            _send_request().model_copy(update={"artifacts": refs}),
            BackgroundTasks(), user=_ME)

    _route_patches(monkeypatch, _Rows(None, ""), _Slow())
    with pytest.raises(HTTPException):
        await drafting.upsert_draft(drafting.DraftUpsertRequest(
            account_id="acc-1", to=[RAVI], body="b", artifacts=refs,
            attachments=[SendAttachment(
                filename="a", mime_type="text/plain",
                content_b64=base64.b64encode(b"abc").decode())]), user=_ME)
    assert seen == [1, 3]


async def test_picked_and_pasted_files_share_one_limit(
        monkeypatch: pytest.MonkeyPatch) -> None:
    @asynccontextmanager
    async def _session(*_a: Any, **_kw: Any) -> AsyncIterator[Any]:
        yield None

    async def _fetch(*_a: Any, **_kw: Any) -> Any:
        return SimpleNamespace(
            content=b"x" * 10,
            row=SimpleNamespace(filename="a.pdf", mime_type="application/pdf"))

    async def _same(got: Any) -> Any:
        return got

    monkeypatch.setattr(att_mod, "_tenant_session", _session)
    monkeypatch.setattr(att_mod, "_fetch_owned_attachment", _fetch)
    monkeypatch.setattr(imap_files, "read_pending", _same)
    limit = att_mod.MAX_REFERENCED_BYTES

    assert len(await att_mod.owned_attachment_files(
        _ME, [LOCAL_DRAFT_ID], held=limit - 10)) == 1
    with pytest.raises(HTTPException) as caught:
        await att_mod.owned_attachment_files(_ME, [LOCAL_DRAFT_ID], held=limit - 9)
    assert (caught.value.status_code, caught.value.detail) == (
        413, att_mod.REFERENCED_TOO_LARGE)


def _send_request() -> SendEmailRequest:
    return SendEmailRequest(
        account_id="acc-1", to=[RAVI], subject="Quote", body_text="See it.",
        attachments=[SendAttachment(
            filename="quote.pdf", mime_type="application/pdf",
            content_b64=base64.b64encode(b"x").decode())])


class _Refuses:
    """A provider whose send raises *error*."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def send_message(self, **_kw: Any) -> str:
        raise self.error

    async def send_draft(self, _draft_id: str) -> None:
        raise self.error


@pytest.mark.parametrize(("error", "status", "detail"), [
    (ProviderMailTooLarge(1, None), 413, DETAIL),
    (OutlookMailTooLarge(1, None), 413, DETAIL),
    (ProviderAttachmentFailed("quote.pdf"), 502,
     "The file quote.pdf could not be attached. The mail was not sent."),
], ids=["smtp", "outlook", "file"])
async def test_the_send_route_gives_a_plain_reason(
        monkeypatch: pytest.MonkeyPatch, error: Exception, status: int,
        detail: str) -> None:
    @asynccontextmanager
    async def _session(*_a: Any, **_kw: Any) -> AsyncIterator[Any]:
        yield _Rows(None, "")

    provider = _Refuses(error)
    monkeypatch.setattr(send_mod, "_tenant_session", _session)
    put_sender(monkeypatch, send_mod, provider)

    with pytest.raises(HTTPException) as caught:
        await send_mod.send_email(_send_request(), BackgroundTasks(), user=_ME)

    assert (caught.value.status_code, caught.value.detail) == (status, detail)


async def test_a_draft_send_that_is_too_large_answers_413_and_keeps_the_draft(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The unsigned draft send. The row stays, so the draft keeps its files."""
    db = _Rows(_draft_row("draft-1"), "")
    _route_patches(monkeypatch, db, _Refuses(OutlookMailTooLarge(0, None)))

    with pytest.raises(HTTPException) as caught:
        await drafting.send_draft_endpoint(
            drafting.DraftSendRequest(account_id="acc-1", draft_id=LOCAL_DRAFT_ID),
            BackgroundTasks(), user=_ME)

    assert (caught.value.status_code, caught.value.detail) == (413, DETAIL)
    assert not any(s.lstrip().startswith("DELETE FROM email_messages") for s in db.statements)
