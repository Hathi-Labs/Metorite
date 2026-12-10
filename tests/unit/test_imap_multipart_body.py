"""An IMAP/SMTP mail with HTML goes out as multipart/alternative (task 5536).

Before task 5536 the provider sent ``body_text`` under ``text/html`` and
dropped ``body_html``. So a formatted mail from the chat reached an SMTP
recipient as one HTML part that held plain text, and an IMAP draft did the
same. The fake SMTP server below runs smtplib's own ``send_message`` with no
socket, so the bytes that it records are the bytes that would go out. The
fake IMAP connection records each APPEND. Nothing is sent.
"""
from __future__ import annotations

from email import message_from_bytes
from email.message import Message
from typing import Any
from unittest.mock import AsyncMock, patch

from email_ingestion.providers.imap import IMAPProvider

from tests.unit.test_imap_bcc_envelope import _imap, _send, _server

TEXT = "Hi Kim,\n\n• Rates for May\n• Terms"
HTML = "<p>Hi Kim,</p><ul><li><strong>Rates</strong> for May</li><li>Terms</li></ul>"


def _sent(seen: dict[str, Any]) -> Message:
    """The mail that the fake server took. smtplib hands ``sendmail`` bytes."""
    raw = seen["msg"]
    return message_from_bytes(raw if isinstance(raw, bytes) else raw.encode())


def _parts(msg: Message) -> dict[str, str]:
    """The decoded text of each ``text/*`` part, keyed by its type."""
    return {p.get_content_type(): p.get_payload(decode=True).decode("utf-8")
            for p in msg.walk() if p.get_content_maintype() == "text"}


async def test_a_send_with_html_has_a_text_part_and_an_html_part() -> None:
    """Mutation: send ``MIMEText(body_text, "html")`` again → red."""
    server, seen = _server()
    await _send(server, _imap(), to=["kim@client.test"], body_html=HTML)
    msg = _sent(seen)
    assert msg.get_content_type() == "multipart/alternative"
    kinds = [p.get_content_type() for p in msg.get_payload()]
    assert kinds == ["text/plain", "text/html"]  # RFC 2046: the richest part last
    parts = _parts(msg)
    assert parts["text/html"] == HTML
    assert "<" not in parts["text/plain"]


async def test_a_send_with_no_html_is_one_plain_part() -> None:
    server, seen = _server()
    await _send(server, _imap(), to=["kim@client.test"])
    msg = _sent(seen)
    assert msg.get_content_type() == "text/plain"
    assert _parts(msg) == {"text/plain": "hello"}


async def test_a_reply_with_html_keeps_its_thread_headers_and_both_parts() -> None:
    server, seen = _server()
    await _send(server, _imap(), to=["kim@client.test"], body_html=HTML,
                reply_to_message_id="<orig@client.test>")
    msg = _sent(seen)
    assert msg["In-Reply-To"] == "<orig@client.test>"
    assert msg["References"] == "<orig@client.test>"
    assert set(_parts(msg)) == {"text/plain", "text/html"}


async def test_a_send_with_a_file_nests_the_alternative_in_mixed() -> None:
    server, seen = _server()
    await _send(server, _imap(), to=["kim@client.test"], body_html=HTML,
                attachments=[{"filename": "rates.pdf", "content": b"%PDF-1"}])
    msg = _sent(seen)
    assert msg.get_content_type() == "multipart/mixed"
    first, file_part = msg.get_payload()
    assert first.get_content_type() == "multipart/alternative"
    assert [p.get_content_type() for p in first.get_payload()] == ["text/plain", "text/html"]
    assert file_part.get_filename() == "rates.pdf"


async def test_a_text_with_letters_outside_ascii_is_utf8() -> None:
    server, seen = _server()
    await _send(server, _imap(), to=["kim@client.test"], body_html="<p>Café</p>")
    parts = _parts(_sent(seen))
    assert parts["text/html"] == "<p>Café</p>"


async def test_a_draft_with_html_is_appended_as_multipart_alternative() -> None:
    """Mutation: keep ``MIMEText(body_text, "html")`` in ``create_draft`` → red."""
    appended: list[bytes] = []

    class _Conn:
        def append(self, _folder: str, _flags: str, _stamp: Any, raw: bytes) -> tuple:
            appended.append(raw)
            return "OK", [b""]

    p: IMAPProvider = _imap()
    with patch.object(IMAPProvider, "_get_imap", AsyncMock(return_value=_Conn())):
        await p.create_draft(to=["kim@client.test"], subject="Rates", body_text=TEXT,
                             body_html=HTML, reply_to_message_id="<orig@client.test>")
    [raw] = appended
    msg = message_from_bytes(raw)
    assert msg.get_content_type() == "multipart/alternative"
    assert _parts(msg) == {"text/plain": TEXT, "text/html": HTML}
    assert msg["In-Reply-To"] == "<orig@client.test>"
