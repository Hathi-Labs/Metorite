"""Task 6029 (rung 0): a file of an IMAP mailbox reads, and it is the right file.

The import gives each file of an IMAP mail an ordinal: 1, 2, 3 over the parts
that say "attachment" in ``walk()``. The fetch read that ordinal as a MIME
section, so it gave another part, still in base64, and the text route refused
each IMAP file because of that. A member lost a price that way.

Each test imports a real mail, built by the ``email`` package, through
``sync_messages``. So the stored name, size and ordinal are the ones that
production stores. Then the DOWNLOAD route or the TEXT route of the gateway
reads the file through the real ``IMAPProvider`` and a fake IMAP server.

⚠️ Nothing here imports a new name, so each test also runs on the code before
task 6029, and it fails there on the bytes.

Owning spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.12.
Run: ``uv run pytest tests/unit/test_email_imap_files.py -q``
"""
from __future__ import annotations

import email.policy
import re
import threading
from contextlib import asynccontextmanager
from email.message import EmailMessage
from types import SimpleNamespace
from typing import Any

import pytest
from email_ingestion.providers import imap as imap_mod
from email_ingestion.providers.imap import IMAPProvider
from fastapi import HTTPException
from gateway.routes.email.transport import attachments as m

# ``_unbound`` is an autouse fixture: no Redis tenant is bound between tests.
from tests.unit.test_email_attachment_text import (  # noqa: F401
    ATT_ID,
    ORG_A,
    _Harness,
    _pdf,
    _text,
    _unbound,
    _user,
)
from tests.unit.test_email_imap_trash import FakeImap

PDF = b"%PDF-1.7\r\n" + bytes(range(256)) * 12 + b"\n%%EOF"
PDF_2 = b"%PDF-1.4 second" + bytes(reversed(range(256))) * 12
CSV = "Teil;Preis\r\nDüse;12,50 €\r\n".encode()


# ── The mails ───────────────────────────────────────────────────────────────


def _mail(tag: str = "A") -> EmailMessage:
    msg = EmailMessage(policy=email.policy.SMTP)
    msg["From"], msg["To"] = "sender@contoso.test", "owner@em-t11.test"
    msg["Subject"], msg["Message-ID"] = f"Mail {tag}", f"<{tag}@test>"
    msg.set_content("The body of the mail.")
    return msg


def _add(msg: EmailMessage, name: str, data: bytes, **kw: Any) -> EmailMessage:
    msg.add_attachment(data, maintype="application", subtype="pdf", filename=name, **kw)
    return msg


def _nested() -> EmailMessage:
    """multipart/mixed, with multipart/alternative as its first part."""
    msg = _mail()
    msg.add_alternative("<p>The body.</p>", subtype="html")
    return _add(msg, "quote.pdf", PDF)


def _inline_image() -> EmailMessage:
    """A picture of the signature comes before the PDF. It is no file."""
    msg = _mail()
    msg.add_alternative('<img src="cid:logo">', subtype="html")
    html = msg.get_payload()[1]
    html.add_related(b"\x89PNG logo", maintype="image", subtype="png", cid="<logo>",
                     filename="logo.png", disposition="inline")
    return _add(msg, "quote.pdf", PDF)


def _one_name_twice() -> EmailMessage:
    """Two files with one name AND one size. Only the ordinal tells them apart."""
    return _add(_add(_mail(), "scan.pdf", PDF), "scan.pdf", PDF[::-1])


def _encodings() -> EmailMessage:
    """base64, quoted-printable, 7bit, and raw 8-bit bytes. The import decodes
    the mail as UTF-8, so the stored size of an 8-bit file is not its size."""
    msg = _mail()
    _add(msg, "a.pdf", PDF)
    _add(msg, "b.pdf", PDF_2, cte="quoted-printable")
    _add(msg, "c.csv", b"part;price\r\nnozzle;12\r\n", cte="7bit")
    _add(msg, "d.csv", CSV, cte="8bit")
    _add(msg, "e.bin", b"\xff\xfe\x80 not UTF-8 \xc3", cte="8bit")
    return msg


def _names() -> EmailMessage:
    """A name outside ASCII (RFC 2231), and a file with no name."""
    msg = _add(_mail(), "Angebot für Düse.pdf", PDF)
    msg.add_attachment(PDF_2, maintype="application", subtype="pdf")
    return msg


def _attached_mail() -> EmailMessage:
    """A forwarded mail with a PDF of its own, and then a PDF. ``walk()``
    enters the attached mail, so its PDF has ordinal 2 and the other has 3."""
    msg = _mail()
    msg.add_attachment(_add(_mail("inner"), "inner.pdf", PDF_2))
    return _add(msg, "outer.pdf", PDF)


MAILS: dict[str, tuple[Any, list[tuple[str, bytes]]]] = {
    "nested": (_nested, [("quote.pdf", PDF)]),
    "inline-image": (_inline_image, [("quote.pdf", PDF)]),
    "one-name-twice": (_one_name_twice, [("scan.pdf", PDF), ("scan.pdf", PDF[::-1])]),
    "encodings": (_encodings, [
        ("a.pdf", PDF), ("b.pdf", PDF_2), ("c.csv", b"part;price\r\nnozzle;12\r\n"),
        ("d.csv", CSV), ("e.bin", b"\xff\xfe\x80 not UTF-8 \xc3")]),
    "names": (_names, [("Angebot für Düse.pdf", PDF), ("attachment-1", PDF_2)]),
    "attached-mail": (_attached_mail, [
        ("attachment-0", b""), ("inner.pdf", PDF_2), ("outer.pdf", PDF)]),
}


# ── The server and the gateway ──────────────────────────────────────────────


class _Server(FakeImap):
    """``FakeImap`` with ``RFC822.SIZE``, ``SEARCH HEADER`` and ``BODY[n]``."""

    def __init__(self, folders: dict[str, list[tuple[bytes, set[str]]]]) -> None:
        super().__init__(folders)
        self.threads: set[str] = set()

    def uid(self, command: str, *args: Any):
        self.threads.add(threading.current_thread().name)
        return super().uid(command, *args)

    def _search(self, box: dict, _cmd: str, *args: Any):
        if "HEADER" not in args:
            return super()._search(box, _cmd, *args)
        want = str(args[-1]).strip('"').encode()
        hits = [str(u) for u, (body, _f) in sorted(box.items())
                if want in body.split(b"\r\n\r\n", 1)[0]]
        return "OK", [" ".join(hits).encode()]

    def _fetch(self, box: dict, cmd: str, uid_set: Any, items: str):
        hits = [u for u in self._uids(uid_set) if u in box]
        if "RFC822.SIZE" in items:
            return "OK", [f"{n} (UID {u} RFC822.SIZE {len(box[u][0])})".encode()
                          for n, u in enumerate(hits, 1)] or [None]
        section = re.search(r"BODY\[(\d+)\]", items)
        if section and hits:  # one MIME section, still encoded, as a server gives it
            parts = email.message_from_bytes(box[hits[0]][0]).get_payload()
            part = parts[int(section.group(1)) - 1].as_bytes().split(b"\n\n", 1)[1]
            return "OK", [(f"1 (UID {hits[0]} {items}".encode(), part), b")"]
        return super()._fetch(box, cmd, uid_set, items)

    def reads(self) -> list[str]:
        """The FETCH commands that read the mail or a part of it."""
        return [line for line in self.log
                if line.startswith("UID FETCH") and "BODY" in line]


class _Mailbox:
    """A mail that the real import stored, and the gateway in front of it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *mails: EmailMessage) -> None:
        self.server = _Server({
            "INBOX": [(mail.as_bytes(), set()) for mail in mails], "Archive": []})
        self.provider = IMAPProvider({})
        self.provider._imap = self.server  # type: ignore[assignment]
        self.h = _Harness(monkeypatch, filename="x", payload=b"", provider="imap")

        @asynccontextmanager
        async def _session(*_a: Any, **_k: Any):
            yield SimpleNamespace(provider=self.provider)

        monkeypatch.setattr(m, "provider_session", _session)

    async def rows(self, subject: str = "Mail A") -> list[SimpleNamespace]:
        """The rows of one mail, as the import stores them."""
        synced = await IMAPProvider.sync_messages(self.provider, None)
        self.server.log.clear()
        self.server.threads.clear()
        [msg] = [x for x in synced.messages if x.subject == subject]
        return [SimpleNamespace(
            id=ATT_ID, filename=a.filename, mime_type=a.mime_type,
            size_bytes=a.size_bytes, provider_attachment_id=a.provider_attachment_id,
            storage_path=None, provider_message_id=msg.provider_message_id,
            internet_message_id=msg.internet_message_id, account_id="acct-1",
            provider="imap") for a in msg.attachments]

    async def download(self, row: SimpleNamespace) -> bytes:
        self.h.row = row
        resp = await m.download_attachment(ATT_ID, _user())
        return b"".join([chunk async for chunk in resp.body_iterator])

    async def refused(self, row: SimpleNamespace) -> HTTPException:
        with pytest.raises(HTTPException) as err:
            await self.download(row)
        assert self.h.redis.store == {}, "a refusal is in the cache"
        return err.value


# ── The bytes ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", list(MAILS))
async def test_each_file_comes_back_byte_for_byte(monkeypatch, name) -> None:
    make, want = MAILS[name]
    box = _Mailbox(monkeypatch, make())
    rows = await box.rows()
    assert [r.filename for r in rows] == [file for file, _data in want]
    for row, (file, data) in zip(rows, want, strict=True):
        box.h.redis.store.clear()
        assert await box.download(row) == data, file


async def test_the_text_route_reads_the_pdf_of_an_imap_mail(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _add(_mail(), "Preis – 東京.pdf", _pdf(["Price 4,200 EUR"])))
    [box.h.row] = await box.rows()
    got = await _text()
    assert got.filename == "Preis – 東京.pdf"
    assert (got.kind, got.text, got.reason) == ("pdf", "[Page 1]\nPrice 4,200 EUR", None)


@pytest.mark.parametrize(("filename", "mime", "kind"), [
    ("Fwd quote.eml", "message/rfc822", "unsupported"),
    ("tool.exe", "application/octet-stream", "unsupported"),
    ("photo.heic", "image/heic", "no_text"),
])
async def test_the_other_rules_still_bind_an_imap_file(
    monkeypatch, filename, mime, kind,
) -> None:
    h = _Harness(monkeypatch, filename=filename, payload=b"x", mime=mime, provider="imap")
    got = await _text()
    assert (got.kind, got.text) == (kind, "")
    assert h.provider_calls == 0


async def test_the_mail_stays_unread_and_no_command_blocks_the_loop(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    await box.download(row)
    assert box.server.boxes["INBOX"][1][1] == set(), "the read set a flag"
    assert box.server.reads() and all("BODY.PEEK[" in c for c in box.server.reads())
    assert not any(line.startswith(("SELECT", "UID STORE")) for line in box.server.log)
    assert threading.main_thread().name not in box.server.threads


# ── The guards: never a wrong file ──────────────────────────────────────────


async def test_a_wrong_ordinal_gives_the_one_file_that_matches(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _add(_add(_mail(), "a.pdf", PDF), "b.pdf", PDF_2))
    _a, b = await box.rows()
    for wrong in ("1", "9", "0", "x", None):
        b.provider_attachment_id = wrong
        box.h.redis.store.clear()
        assert await box.download(b) == PDF_2, wrong


async def test_a_wrong_ordinal_with_two_files_that_match_is_refused(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _one_name_twice())
    row, _second = await box.rows()
    row.provider_attachment_id = "9"
    err = await box.refused(row)
    assert err.status_code == 404
    assert "does not hold this file" in err.detail


@pytest.mark.parametrize("field", ["size_bytes", "filename"])
async def test_a_file_that_does_not_match_its_row_is_refused(monkeypatch, field) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    setattr(row, field, row.size_bytes + 1 if field == "size_bytes" else "other.pdf")
    err = await box.refused(row)
    assert (err.status_code, "does not hold this file" in err.detail) == (404, True)


async def test_a_row_with_no_stored_size_or_message_id_still_reads(monkeypatch) -> None:
    """A row from before task 4100 holds no Message-ID."""
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    row.size_bytes = row.internet_message_id = None
    assert await box.download(row) == PDF


async def test_a_moved_mail_is_found_by_its_message_id(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    box.server.boxes["Archive"][7] = box.server.boxes["INBOX"].pop(1)
    assert await box.download(row) == PDF


async def test_a_uid_that_names_another_mail_gives_no_other_file(monkeypatch) -> None:
    """The server built INBOX again. UID 1 now names mail B, which has a file
    with the name and the size of the file of A, and other bytes."""
    a, b = _add(_mail("A"), "quote.pdf", PDF), _add(_mail("B"), "quote.pdf", PDF[::-1])
    box = _Mailbox(monkeypatch, a, b)
    [row] = await box.rows()
    box.server.rebuild([b.as_bytes(), a.as_bytes()])
    assert await box.download(row) == PDF

    del box.server.boxes["INBOX"][2]  # and now A is gone
    box.h.redis.store.clear()
    err = await box.refused(row)
    assert err.status_code == 404
    assert "moved or was deleted" in err.detail


async def test_a_mail_over_the_cap_is_413_and_is_never_fetched(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    monkeypatch.setattr(imap_mod, "FILE_MAIL_MAX_BYTES", 1000)
    err = await box.refused(row)
    assert err.status_code == 413
    assert not any("BODY.PEEK[]" in line for line in box.server.log)


async def test_the_old_cached_bytes_are_never_served(monkeypatch) -> None:
    """The old fetch wrote encoded bytes under ``email-att``."""
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    old = f"cc:{ORG_A}:email-att:{ATT_ID}"
    box.h.redis.store[old] = b"JVBERi0xLjcN"
    assert await box.download(row) == PDF
    assert box.h.redis.store.pop(old) == b"JVBERi0xLjcN"
    assert list(box.h.redis.store) == [f"cc:{ORG_A}:email-att-imap:{ATT_ID}"]
    box.server.boxes["INBOX"].clear()
    assert await box.download(row) == PDF, "the second read is not from the cache"
