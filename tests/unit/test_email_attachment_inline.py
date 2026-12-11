"""Inline images must not be ingested as attachments.

Inline ``cid:`` body images (signature logos, pasted screenshots) carry a
filename like a real file, so a naive "any part with a filename" rule turns a
one-line signature email into "3 attachments" and floods the reading pane.
Gmail and Outlook both used to do that; these tests pin the fix. (The inbound
SMTP path already filters on ``Content-Disposition: attachment``.)

Task 6040: an inline part that is no picture, such as the PDF that Apple Mail
sends inline, IS a file. ``base.inline_document`` is the one rule of the three
providers. The IMAP cases are in ``test_email_imap_files.py``.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from email_ingestion.providers.base import inline_document
from email_ingestion.providers.gmail import _collect_gmail_attachments
from email_ingestion.providers.outlook import (
    OutlookProvider,
    _outlook_attachments,
)

# ── Gmail ────────────────────────────────────────────────────────────────

def _gmail_part(filename, att_id, *, disposition=None, content_id=None, mime="image/png"):
    headers = []
    if disposition is not None:
        headers.append({"name": "Content-Disposition", "value": disposition})
    if content_id is not None:
        headers.append({"name": "Content-ID", "value": content_id})
    return {
        "filename": filename,
        "mimeType": mime,
        "headers": headers,
        "body": {"attachmentId": att_id, "size": 1234},
    }


def test_gmail_skips_inline_keeps_real_attachment() -> None:
    payload = {
        "parts": [
            _gmail_part("report.pdf", "att-real", disposition="attachment", mime="application/pdf"),
            _gmail_part("logo.png", "att-logo", disposition="inline", content_id="<logo>"),
        ]
    }
    atts = _collect_gmail_attachments(payload, "m1")
    assert [a.filename for a in atts] == ["report.pdf"]
    assert atts[0].provider_attachment_id == "att-real"
    assert atts[0].id == "m1_att-real"


def test_gmail_skips_part_with_content_id_and_no_disposition() -> None:
    # No explicit disposition but a Content-ID → referenced from the body.
    payload = {"parts": [_gmail_part("sig.gif", "att-sig", content_id="<sig>")]}
    assert _collect_gmail_attachments(payload, "m2") == []


def test_gmail_walks_nested_multiparts() -> None:
    # multipart/mixed → [ multipart/related → [text, inline img], real.pdf ]
    payload = {
        "parts": [
            {
                "mimeType": "multipart/related",
                "parts": [
                    {"mimeType": "text/html", "body": {"data": ""}},
                    _gmail_part("inline.png", "att-inline", disposition="inline", content_id="<x>"),
                ],
            },
            _gmail_part("deck.pdf", "att-deck", disposition="attachment", mime="application/pdf"),
        ]
    }
    atts = _collect_gmail_attachments(payload, "m3")
    assert [a.filename for a in atts] == ["deck.pdf"]


def test_gmail_requires_attachment_id() -> None:
    # A filename with no downloadable attachmentId isn't a real attachment.
    part = _gmail_part("ghost.png", "", disposition="attachment")
    assert _collect_gmail_attachments({"parts": [part]}, "m4") == []


# ── Outlook ──────────────────────────────────────────────────────────────

def _graph_att(att_id, name, *, is_inline=False):
    return {
        "id": att_id,
        "name": name,
        "contentType": "image/png",
        "size": 999,
        "isInline": is_inline,
    }


def test_outlook_skips_inline_keeps_real_attachment() -> None:
    raw = {
        "attachments": [
            _graph_att("a-logo", "logo.png", is_inline=True),
            _graph_att("a-file", "invoice.pdf"),
        ]
    }
    atts = _outlook_attachments(raw)
    assert [a.filename for a in atts] == ["invoice.pdf"]
    assert atts[0].provider_attachment_id == "a-file"


def _outlook_provider() -> OutlookProvider:
    return OutlookProvider({
        "access_token": "x", "refresh_token": "y",
        "client_id": "c", "client_secret": "s",
    })


def test_outlook_inline_only_message_has_no_attachments_flag() -> None:
    # Detail fetch (attachments expanded) of an inline-only signature email:
    # Graph's hasAttachments is True, but after filtering there are none, so the
    # paperclip must not promise files that aren't there.
    raw = {
        "id": "g1",
        "hasAttachments": True,
        "attachments": [_graph_att("a-logo", "logo.png", is_inline=True)],
        "body": {"contentType": "html", "content": "<p>hi</p>"},
    }
    msg = _outlook_provider()._parse_graph_message(raw)
    assert msg.attachments == []
    assert msg.has_attachments is False


def test_outlook_list_fetch_trusts_graph_flag() -> None:
    # List fetch doesn't $expand attachments, so fall back to Graph's flag.
    raw = {"id": "g2", "hasAttachments": True, "body": {"contentType": "html", "content": ""}}
    msg = _outlook_provider()._parse_graph_message(raw)
    assert msg.attachments == []
    assert msg.has_attachments is True


# ── An inline document is a file (task 6040) ─────────────────────────────


@pytest.mark.parametrize(("name", "mime", "want"), [
    ("quote.pdf", "application/pdf", True),
    ("quote.pdf", "application/pdf; name=x", True),
    ("sheet.xlsx", "application/octet-stream", True),
    ("plan.dwg", "", True),
    ("plan.dwg", "image/vnd.dwg", True),
    ("scan.tif", "image/tiff", True),
    ("data.csv", "text/csv", True),
    ("fwd.eml", "message/rfc822", True),
    ("", "application/pdf", False),
    (None, None, False),
    ("logo.png", "image/png", False),
    ("logo.png", "application/octet-stream", False),
    ("logo.png", None, False),
    ("invite.ICS", "application/octet-stream", False),
    ("smime.p7s", "", False),
    ("no suffix", "application/octet-stream", True),
    ("body.txt", "text/plain", False),
    ("body.html", "text/html", False),
    ("invite.ics", "text/calendar", False),
    ("signature.asc", "application/pgp-signature", False),
    ("smime.p7s", "application/pkcs7-signature", False),
    ("report", "message/delivery-status", False),
    ("x", "multipart/mixed", False),
    # What Word, Outlook and a signature put in a mail.
    ("oledata.mso", "application/octet-stream", False),
    ("editdata.mso", "application/x-mso", False),
    ("image001.wmz", "application/x-ms-wmz", False),
    ("image002.emz", "application/octet-stream", False),
    ("themedata.thmx", "application/vnd.ms-officetheme", False),
    ("colorschememapping.xml", "text/xml", False),
    ("filelist.xml", "application/xml", False),
    ("winmail.dat", "application/ms-tnef", False),
    ("WINMAIL.DAT", "application/octet-stream", False),
    ("Asha Rao.vcf", "text/x-vcard", False),
    ("card.vcf", "application/octet-stream", False),
    ("smime.p7m", "application/pkcs7-mime", False),
    ("report.pdf", "application/applefile", False),
    ("data.xml", "application/xml", True),
    ("part.dat", "application/octet-stream", True),
])
def test_the_one_rule_of_an_inline_document(name, mime, want) -> None:
    assert inline_document(name, mime) is want


def test_gmail_lists_an_inline_pdf_and_no_inline_picture() -> None:
    payload = {"parts": [{**part, "partId": f"{n}"} for n, part in enumerate([
        _gmail_part("apple.pdf", "att-pdf", disposition="inline", mime="application/pdf"),
        _gmail_part("cid.pdf", "att-cid", content_id="<x>", mime="application/pdf"),
        _gmail_part("logo.png", "att-logo", disposition="inline", content_id="<logo>"),
    ], start=1)]}
    files = _collect_gmail_attachments(payload, "m1")
    assert [(a.filename, a.inline) for a in files] == [("apple.pdf", True), ("cid.pdf", True)]


def test_gmail_gives_the_one_part_of_a_mail_no_inline_mark() -> None:
    """A scanner sends a mail that IS the file. Gmail gives its one part no id,
    so only its name and size find its row again (``persist``)."""
    payload = {**_gmail_part("fax.pdf", "h", disposition="inline", mime="application/pdf"),
               "partId": ""}
    [file] = _collect_gmail_attachments(payload, "m1")
    assert (file.provider_part_id, file.inline) == (None, False)


def test_outlook_lists_an_inline_pdf_and_gives_an_attached_mail_its_type() -> None:
    pdf = {**_graph_att("a-pdf", "apple.pdf", is_inline=True), "contentType": "application/pdf"}
    item = {"id": "a-item", "name": "Order 4471", "contentType": None, "size": 9,
            "@odata.type": "#microsoft.graph.itemAttachment"}
    atts = _outlook_attachments({"attachments": [
        pdf, item, _graph_att("a-logo", "logo.png", is_inline=True)]})
    assert [(a.filename, a.mime_type, a.inline) for a in atts] == [
        ("apple.pdf", "application/pdf", True), ("Order 4471", "message/rfc822", False)]


@pytest.mark.parametrize(("answer", "want", "paths"), [
    ({"@odata.type": "#microsoft.graph.itemAttachment"}, b"Subject: s\r\n\r\nx",
     ["/me/messages/m1/attachments/a1", "/me/messages/m1/attachments/a1/$value"]),
    ({"@odata.type": "#microsoft.graph.fileAttachment", "contentBytes": "eA=="}, b"x",
     ["/me/messages/m1/attachments/a1"]),
    ({"@odata.type": "#microsoft.graph.referenceAttachment", "contentBytes": None}, b"",
     ["/me/messages/m1/attachments/a1"]),
], ids=["attached-mail", "file", "cloud-link"])
async def test_outlook_reads_the_bytes_of_an_attached_mail(answer, want, paths) -> None:
    asked: list[str] = []

    async def _get(path: str) -> Any:
        asked.append(path)
        return SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: answer,
            content=b"Subject: s\r\n\r\nx")

    p = _outlook_provider()
    p._get_client = AsyncMock(return_value=SimpleNamespace(get=_get))  # type: ignore[method-assign]
    assert await p.get_attachment("m1", "a1") == want
    assert asked == paths
