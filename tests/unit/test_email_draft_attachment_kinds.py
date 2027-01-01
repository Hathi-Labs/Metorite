"""Task 4965: a file of each kind reaches the provider mail whole.

The input is the wire shape that the one front-end mapper sends
(``filename``, ``mime_type``, ``content_b64``). Each test takes it through the
gateway model, the draft resolver and a provider adapter, and reads the mail
that leaves. An IMAP draft holds no file, so the draft save refuses one there,
and the send path carries it. All names are synthetic.
"""
from __future__ import annotations

import base64
from contextlib import asynccontextmanager
from email import message_from_bytes
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from acb_auth.roles import UserContext, UserRole
from email_ingestion.providers.gmail import _build_gmail_mail
from email_ingestion.providers.imap import IMAPProvider
from email_ingestion.providers.outlook import OutlookProvider
from fastapi import HTTPException
from gateway.routes.email.automation import drafting
from gateway.routes.email.transport.send import SendAttachment

from tests.unit._attachment_provider import put_saver

OCTET = "application/octet-stream"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CONTENT = b"\x00\x01\x02 synthetic bytes \xff\r\n"

#: ``(filename, the type of the browser)``. The last two have none.
KINDS = [
    ("quote.pdf", "application/pdf"),
    ("sheet.xlsx", XLSX),
    ("letter.docx", DOCX),
    ("photo.png", "image/png"),
    ("bundle.zip", "application/zip"),
    ("rows.csv", "text/csv"),
    ("unknown-file", ""),
    ("rapport été 見積 2026.pdf", "application/pdf"),
]


def _resolved(filename: str, mime: str) -> list[dict[str, Any]]:
    wire = SendAttachment(filename=filename, mime_type=mime,
                          content_b64=base64.b64encode(CONTENT).decode())
    return drafting._resolve_draft_attachments([wire], None)


def _only_file(raw: bytes) -> tuple[str, str, bytes]:
    files = [p for p in message_from_bytes(raw).walk()
             if p.get_content_disposition() == "attachment"]
    assert len(files) == 1
    part = files[0]
    return part.get_filename(), part.get_content_type(), part.get_payload(decode=True)


@pytest.mark.parametrize("filename,mime", KINDS)
def test_the_gmail_mail_holds_the_file(filename: str, mime: str) -> None:
    raw = _build_gmail_mail(
        to=["a@example.test"], subject="s", body_text="b", body_html=None,
        attachments=_resolved(filename, mime))
    assert _only_file(raw) == (filename, mime or OCTET, CONTENT)


@pytest.mark.parametrize("filename,mime", KINDS)
async def test_the_outlook_draft_gets_the_file(filename: str, mime: str) -> None:
    provider = OutlookProvider({"access_token": "t", "refresh_token": "r"})
    client = AsyncMock()
    ok = SimpleNamespace(status_code=200, headers={}, json=lambda: {"id": "d-1"},
                         raise_for_status=lambda: None)
    client.post.return_value = ok
    client.patch.return_value = ok
    # Task 7315: the draft holds no file yet.
    client.get.return_value = SimpleNamespace(
        status_code=200, headers={}, json=lambda: {"value": []})
    provider._http = client
    await provider.update_draft("d-1", body_text="b",
                                attachments=_resolved(filename, mime))
    [call] = [c for c in client.post.await_args_list if "/attachments" in c.args[0]]
    sent = call.kwargs["json"]
    assert (sent["name"], sent["contentType"]) == (filename, mime or OCTET)
    assert base64.b64decode(sent["contentBytes"]) == CONTENT


@pytest.mark.parametrize("filename,mime", KINDS)
async def test_the_imap_send_holds_the_file(
    monkeypatch, filename: str, mime: str,
) -> None:
    from email_ingestion.providers import imap as imap_mod

    sent: list[bytes] = []

    class _Smtp:
        def __init__(self, *_a: Any, **_kw: Any) -> None: ...
        def starttls(self) -> None: ...
        def login(self, *_a: Any) -> None: ...
        def quit(self) -> None: ...

        def send_message(self, msg: Any, **_kw: Any) -> dict:
            sent.append(msg.as_bytes())
            return {}

    monkeypatch.setattr(imap_mod, "pinned_public_address", lambda *_a: "203.0.113.5")
    monkeypatch.setattr(imap_mod, "_PinnedSMTP", _Smtp)
    provider = IMAPProvider({"smtp_host": "smtp.example.test", "smtp_port": 587,
                             "smtp_username": "m@example.test", "smtp_password": "x"})
    await provider.send_message(to=["a@example.test"], subject="s", body_text="b",
                                attachments=_resolved(filename, mime))
    got_name, got_type, got_bytes = _only_file(sent[0])
    assert (got_name, got_bytes) == (filename, CONTENT)
    # With no type from the browser, the name can still give one.
    assert got_type == (mime or OCTET)


@pytest.mark.parametrize("given", ["", "   ", "pdf", "/", None])
def test_a_type_that_is_no_type_becomes_octet_stream(given: Any) -> None:
    got = SendAttachment(filename="f", mime_type=given, content_b64="")
    assert got.mime_type == OCTET


async def test_an_imap_draft_save_with_a_file_is_refused(monkeypatch) -> None:
    """IMAP ``create_draft`` drops files, so a save that took one would send
    the mail without it."""
    provider = IMAPProvider({})
    provider.create_draft = AsyncMock()  # type: ignore[method-assign]

    async def _noop(*_a: Any, **_kw: Any) -> None:
        return None

    @asynccontextmanager
    async def _session():
        yield None

    @asynccontextmanager
    async def _provider_session(*_a: Any, **_kw: Any):
        yield SimpleNamespace(provider=provider, owner_email="m@example.test")

    monkeypatch.setattr(drafting, "_tenant_session", _session)
    monkeypatch.setattr(drafting, "provider_session", _provider_session)
    put_saver(monkeypatch)
    monkeypatch.setattr(drafting, "_assert_account_owner", _noop)
    monkeypatch.setattr(drafting, "_account_forms", _noop)
    monkeypatch.setattr(drafting, "_signed_draft", lambda _f, body, *_a, **_k: body)
    req = drafting.DraftUpsertRequest(account_id="a-1", attachments=[
        SendAttachment(filename="quote.pdf", content_b64="aGk=")])
    with pytest.raises(HTTPException) as got:
        await drafting.upsert_draft(req, UserContext(
            email="m@example.test", role=UserRole.EMPLOYEE))
    assert got.value.status_code == 422
    assert got.value.detail == drafting.DRAFT_NO_FILES_DETAIL
    provider.create_draft.assert_not_awaited()
