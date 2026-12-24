"""Task 6029 (rung 0): a file of an IMAP mailbox reads, and it is the right file.

The import gives each file of an IMAP mail an ordinal: 1, 2, 3 over the parts
that say "attachment" in ``walk()``. The fetch read that ordinal as a MIME
section, so it gave another part, still in base64, and the text route refused
each IMAP file because of that. A member lost a price that way.

Each test imports a real mail, built by the ``email`` package, through
``sync_messages``. So the stored name, size and ordinal are the ones that
production stores. Then the DOWNLOAD route or the TEXT route of the gateway
reads the file through the real ``IMAPProvider`` and a fake IMAP server.

* The bytes: :func:`test_each_file_comes_back_byte_for_byte`.
* Never a wrong file: the tests of the guards.
* The cost of a read (``imap_files.py``): one read for the files of a mail, no
  database session across it, two in the process and one for each member.
* R8: :class:`TestOnARealDatabase`, the SQL of ``imap_files.prepare``.

Owning spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.12.
Run: ``uv run pytest tests/unit/test_email_imap_files.py -q -rs``
"""
from __future__ import annotations

import asyncio
import base64
import email.policy
import imaplib
import importlib.util
import threading
import time
import uuid
import zlib
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from email import message_from_bytes
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
import structlog
from acb_common.tenant_redis import TenantRedis
from email_ingestion.providers import imap as imap_mod
from email_ingestion.providers.imap import IMAPProvider
from fastapi import HTTPException
from gateway.routes.email import core
from gateway.routes.email.automation import insights_job
from gateway.routes.email.transport import attachments as m
from gateway.routes.email.transport import imap_files as f
from gateway.routes.email.transport import imap_inline_files as inline_files
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# ``_unbound`` is an autouse fixture: no Redis tenant is bound between tests.
# ``promoted`` and ``app_engine`` are the fixtures of the real database.
from tests.unit.test_email_attachment_text import (  # noqa: F401
    _DB_GATE,
    ORG_A,
    OWNER,
    _assert_non_priv,
    _bound,
    _BytesRedis,
    _Harness,
    _pdf,
    _purge,
    _text,
    _unbound,
    _user,
    app_engine,
    promoted,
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
    """Names outside ASCII (RFC 2231), and a file with no name."""
    msg = _add(_add(_mail(), "Angebot für Düse.pdf", PDF), "Preis ₹ 東京.pdf", PDF_2)
    msg.add_attachment(PDF_2, maintype="application", subtype="pdf")
    return msg


def _attached_mail() -> EmailMessage:
    """A forwarded mail with a PDF of its own, and then a PDF. ``walk()``
    enters the attached mail, so its PDF has ordinal 2 and the other has 3."""
    msg = _mail()
    msg.add_attachment(_inner())
    return _add(msg, "outer.pdf", PDF)


PHOTO = b"\x89PNG photo" + bytes(60_000)


def _inline_files(twin: bool = False) -> EmailMessage:
    """What Apple Mail and a scanner send (task 6040): a PDF with an inline
    disposition before the attachment, a document with a name and no
    disposition, a large picture, a logo, a text part and a signed part. With
    *twin*, an inline file has the name and the size of an attachment."""
    msg = _mail()
    msg.add_alternative("<p>The body.</p>", subtype="html")
    msg.make_mixed()

    def _part(data: bytes, main: str, sub: str, name: str, how: str | None) -> None:
        part = EmailMessage(policy=email.policy.SMTP)
        part.set_content(data, maintype=main, subtype=sub, filename=name)
        del part["Content-Disposition"]
        if how:
            part["Content-Disposition"] = f'{how}; filename="{name}"'
        else:
            part.set_param("name", name)
        msg.attach(part)

    _part(PDF_2, "application", "pdf", "inline.pdf", "inline")
    if twin:
        _part(PDF[::-1], "application", "pdf", "quote.pdf", "inline")
    _add(msg, "quote.pdf", PDF)
    _part(b"PK sheet", "application", "vnd.ms-excel", "scan.xls", None)
    _part(PHOTO, "image", "png", "photo.png", "inline")
    _part(b"\x89PNG logo", "image", "png", "logo.png", "inline")
    _part(b"-----BEGIN", "application", "pgp-signature", "signature.asc", "inline")
    return _add(msg, "last.pdf", PDF[::-1])


def _inner() -> EmailMessage:
    inner = _add(_mail("inner"), "inner.pdf", PDF_2)
    inner.set_boundary("INNER")
    return inner


MAILS: dict[str, tuple[Any, list[tuple[str, bytes]]]] = {
    "nested": (_nested, [("quote.pdf", PDF)]),
    "inline-image": (_inline_image, [("quote.pdf", PDF)]),
    "one-name-twice": (_one_name_twice, [("scan.pdf", PDF), ("scan.pdf", PDF[::-1])]),
    "encodings": (_encodings, [
        ("a.pdf", PDF), ("b.pdf", PDF_2), ("c.csv", b"part;price\r\nnozzle;12\r\n"),
        ("d.csv", CSV), ("e.bin", b"\xff\xfe\x80 not UTF-8 \xc3")]),
    "names": (_names, [("Angebot für Düse.pdf", PDF), ("Preis ₹ 東京.pdf", PDF_2),
                       ("attachment-2", PDF_2)]),
    "attached-mail": (_attached_mail, [
        ("attachment-0", _inner().as_bytes()), ("inner.pdf", PDF_2), ("outer.pdf", PDF)]),
    "inline-files": (_inline_files, [
        ("quote.pdf", PDF), ("last.pdf", PDF[::-1]), ("inline.pdf", PDF_2),
        ("scan.xls", b"PK sheet"), ("photo.png", PHOTO)]),
}


# ── The server and the gateway ──────────────────────────────────────────────


def _arrival(mail: bytes) -> str:
    """The INTERNALDATE of a mail. It goes with the mail into each folder, and
    another mail has another one."""
    at = datetime(2026, 12, 1, tzinfo=UTC) + timedelta(seconds=zlib.crc32(mail) % 900_000)
    return at.strftime("%d-%b-%Y %H:%M:%S +0000")


def _structure(mail: bytes) -> str:
    """The BODYSTRUCTURE of a mail (RFC 3501), as Dovecot writes it."""
    def _params(part: Any, header: str) -> str:
        pairs = [f'"{k}" "x"' for k, _v in (part.get_params(header=header) or [])[1:]]
        return f"({' '.join(pairs)})" if pairs else "NIL"

    def _part(part: Any) -> str:
        main, sub = part.get_content_maintype(), part.get_content_subtype()
        how = part.get_content_disposition()
        dsp = f'("{how}" {_params(part, "Content-Disposition")})' if how else "NIL"
        if main == "multipart":
            inner = "".join(_part(p) for p in part.get_payload())
            return f'({inner} "{sub}" ("boundary" "b") NIL NIL NIL)'
        head = f'("{main}" "{sub}" {_params(part, "Content-Type")} NIL NIL "7bit" 10'
        if (main, sub) == ("message", "rfc822"):
            envelope = '("a date" "say \\"inline\\" (" NIL NIL NIL NIL NIL NIL NIL "<i@t>")'
            head += f" {envelope} {_part(part.get_payload(0))} 9"
        elif main == "text":
            head += " 9"
        return f"{head} NIL {dsp} NIL NIL)"

    return _part(message_from_bytes(mail))


class _Server(FakeImap):
    """``FakeImap`` with ``RFC822.SIZE``, ``INTERNALDATE`` and ``SEARCH HEADER``."""

    def __init__(self, folders: dict[str, list[tuple[bytes, set[str]]]]) -> None:
        super().__init__(folders)
        self.threads: set[str] = set()
        #: The form of an answer: ``other`` names the items in lower case, the
        #: size in a tuple and no UID at all.
        self.shape = "usual"
        #: The arrival of a mail that a test sets.
        self.arrivals: dict[bytes, str] = {}
        #: Called at each fetch of a whole mail.
        self.on_fetch: Any = lambda: None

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
        if "BODYSTRUCTURE" in items:
            return "OK", [f"1 (UID {u} BODYSTRUCTURE {_structure(box[u][0])})".encode()
                          for u in hits] or [None]
        if "BODY.PEEK[]" in items:
            self.on_fetch()
        if "RFC822.SIZE" in items:
            sizes = [(n, u, len(box[u][0])) for n, u in enumerate(hits, 1)]
            if self.shape == "other" and sizes:
                return "OK", [(b"1 (uid", b""), f"rfc822.size  {sizes[0][2]})".encode()]
            return "OK", [f"{n} (UID {u} RFC822.SIZE {size})".encode()
                          for n, u, size in sizes] or [None]
        if self.shape == "other" and "BODY.PEEK[]" in items and hits:
            return "OK", [(b"1 (BODY[]<0> {9}", box[hits[0]][0]), b" flags (x))"]

        def _date(mail: bytes) -> bytes:
            return f'INTERNALDATE "{self.arrivals.get(mail, _arrival(mail))}"'.encode()

        if items == "(UID INTERNALDATE)":
            return "OK", [b"1 (UID %d %s)" % (u, _date(box[u][0])) for u in hits] or [None]
        typ, data = super()._fetch(box, cmd, uid_set, items)
        if "INTERNALDATE" in items:
            data = [(d[0].replace(b"BODY[]", _date(d[1]) + b" BODY[]"), d[1])
                    if isinstance(d, tuple) else d for d in data]
        return typ, data

    def whole_reads(self) -> int:
        return sum("BODY.PEEK[]" in line for line in self.log)


class _Mailbox:
    """Mails that the real import stored, and the gateway in front of them."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *mails: EmailMessage) -> None:
        self.server = _Server({
            "INBOX": [(mail.as_bytes(), set()) for mail in mails], "Archive": [],
            "Spam": [], "Trash": [], "Work": []})
        self.redis, self.text_redis = _BytesRedis(), _BytesRedis()
        self.stored: list[SimpleNamespace] = []
        self.sessions = 0
        #: The sessions that were open at each fetch of a whole mail.
        self.open_at_read: list[int] = []
        self.server.on_fetch = lambda: self.open_at_read.append(self.sessions)
        box = self

        class _Db:
            async def execute(self, statement: Any, params: dict[str, Any]) -> Any:
                if "aid" in params:
                    found = [r for r in box.stored if r.id == params["aid"]]
                elif "mid" in params:
                    found = [r for r in box.stored if r.message_id == params["mid"]]
                else:
                    raise AssertionError(str(statement))
                return SimpleNamespace(fetchone=lambda: found[0] if found else None,
                                       fetchall=lambda: found)

        @asynccontextmanager
        async def _session():
            box.sessions += 1
            try:
                yield _Db()
            finally:
                box.sessions -= 1

        async def _provider(_db: Any, _account: str, _user: str):
            return box.provider(), None, ""

        async def _stored_id(_db: Any, mid: str) -> str | None:
            return next(r.stored_id for r in box.stored if r.message_id == mid)

        monkeypatch.setattr(m, "_tenant_session", _session)
        monkeypatch.setattr(f, "_provider_for_account", _provider)
        monkeypatch.setattr(f, "_stored_message_id_before_trash", _stored_id)
        for module in (m, f):
            monkeypatch.setattr(module, "get_tenant_redis", lambda *, binary=False: (
                TenantRedis(box.redis if binary else box.text_redis)))
        f._REFUSED.clear()

    def provider(self) -> IMAPProvider:
        p = IMAPProvider({})
        p._get_imap = AsyncMock(return_value=self.server)  # type: ignore[method-assign]
        p._connect_imap = AsyncMock(return_value=self.server)  # type: ignore[method-assign]
        p.authenticate = AsyncMock(return_value=True)  # type: ignore[method-assign]
        return p

    async def rows(self, subject: str = "Mail A") -> list[SimpleNamespace]:
        """The rows of one mail, as the import stores them."""
        synced = await self.provider().sync_messages(None)
        self.server.log.clear()
        self.server.threads.clear()
        self.open_at_read.clear()
        [msg] = [x for x in synced.messages if x.subject == subject]
        rows = [SimpleNamespace(
            id=str(uuid.uuid4()), filename=a.filename, mime_type=a.mime_type,
            size_bytes=a.size_bytes, provider_attachment_id=a.provider_attachment_id,
            storage_path=None, provider_message_id=msg.provider_message_id,
            account_id="acct-1", provider="imap", stored_id=msg.internet_message_id,
            received_at=msg.received_at,
            message_id=f"mail-{msg.provider_message_id}") for a in msg.attachments]
        self.stored += rows
        return rows

    async def download(self, row: SimpleNamespace, user: str = OWNER) -> bytes:
        resp = await m.download_attachment(row.id, _user(user))
        return b"".join([chunk async for chunk in resp.body_iterator])

    async def refused(self, row: SimpleNamespace) -> HTTPException:
        with pytest.raises(HTTPException) as err:
            await self.download(row)
        return err.value

    def forget(self) -> None:
        """The time of the kept refusals and of the cache has passed."""
        self.redis.store.clear()
        f._REFUSED.clear()


# ── The bytes ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("shape", ["usual", "other"])
@pytest.mark.parametrize("name", list(MAILS))
async def test_each_file_comes_back_byte_for_byte(monkeypatch, name, shape) -> None:
    make, want = MAILS[name]
    box = _Mailbox(monkeypatch, make())
    rows = await box.rows()
    box.server.shape = shape
    assert [r.filename for r in rows] == [file for file, _data in want]
    for row, (file, data) in zip(rows, want, strict=True):
        box.forget()
        got = await box.download(row)
        if row.mime_type == "message/rfc822":  # the last line end is the boundary's
            got, data = got.rstrip(), data.rstrip()
        assert got == data, file


async def test_the_text_route_reads_the_pdf_of_an_imap_mail(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _add(_mail(), "Preis ₹ 東京.pdf", _pdf(["Price 4,200 EUR"])))
    [row] = await box.rows()
    got = await _text(att=row.id)
    assert got.filename == "Preis ₹ 東京.pdf"
    assert (got.kind, got.text, got.reason) == ("pdf", "[Page 1]\nPrice 4,200 EUR", None)
    assert box.open_at_read == [0]


@pytest.mark.parametrize(("filename", "mime", "kind"), [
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


@pytest.mark.parametrize("encoding", ["", "base64"])
@pytest.mark.parametrize("odd", ["", "Subject: \udcfcber 8 bit\r\n", "X-A: =?x?q?\r\n ?=\r\n"])
async def test_the_chat_reads_the_text_of_an_attached_mail(
    monkeypatch, encoding, odd,
) -> None:
    """Task 6040: an IMAP file of type message/rfc822 had no bytes at all."""
    inner = (f"From: ravi@contoso.test\r\n{odd}Subject: Order 4471\r\n\r\nTen nozzles.\r\n"
             ).encode("utf-8", "surrogateescape")
    cte = b"Content-Transfer-Encoding: base64\r\n" if encoding else b""
    raw = (b"From: sender@contoso.test\r\nSubject: Mail A\r\nMessage-ID: <A@test>\r\n"
           b'MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary="B"\r\n\r\n'
           b"--B\r\nContent-Type: text/plain\r\n\r\nSee below.\r\n"
           b'--B\r\nContent-Type: message/rfc822\r\nContent-Disposition: attachment; '
           b'filename="order.eml"\r\n' + cte + b"\r\n"
           + (base64.encodebytes(inner) if encoding else inner) + b"\r\n--B--\r\n")
    box = _Mailbox(monkeypatch, SimpleNamespace(as_bytes=lambda: raw))
    [row] = await box.rows()
    assert (row.filename, row.mime_type, row.size_bytes) == ("order.eml", "message/rfc822", 0)
    got = await _text(att=row.id)
    assert got.kind == "eml", got
    assert "From: ravi@contoso.test" in got.text and got.text.endswith("Ten nozzles.")


def test_an_attached_mail_keeps_each_header_as_it_came() -> None:
    """A long header with bytes outside ASCII is never parsed and folded again:
    the fold of the standard library takes minutes for one of megabytes."""
    inner = (b"From: ravi@contoso.test\r\nX-Long: \xfc" + b"a, <" * 200_000
             + b"\r\n\tfolded\r\nSubject: s\r\n\r\nFrom the body.\r\n")
    raw = (b'Content-Type: multipart/mixed; boundary="B"\r\n\r\n--B\r\n'
           b"Content-Type: message/rfc822\r\nContent-Disposition: attachment\r\n\r\n"
           + inner + b"\r\n--B--\r\n")
    want = imap_mod.FileWanted("1", "attachment-0", 0)
    [got] = imap_mod._files_of_mail(raw, imap_mod._parse_as_import(raw), [want])
    assert got == inner


def _mails_in_mails(levels: int, body: bytes) -> bytes:
    """Attached mails inside each other, and a file beside them."""
    head = b"".join(
        b"Content-Type: message/rfc822\r\nContent-Disposition: attachment;"
        b' filename="a%d.eml"\r\n\r\n' % n for n in range(levels))
    return (b"From: a@contoso.test\r\nSubject: s\r\nMIME-Version: 1.0\r\n"
            b'Content-Type: multipart/mixed; boundary="B"\r\n\r\n--B\r\n' + head
            + b"Subject: inner\r\n\r\n" + body + b"\r\n--B\r\n"
            b'Content-Type: application/pdf\r\nContent-Disposition: attachment; filename="a.pdf"'
            b"\r\n\r\n%PDF\r\n--B--\r\n")


def _wanted(raw: bytes) -> list[Any]:
    parsed = imap_mod._parse_as_import(raw)
    return [imap_mod.FileWanted(x.place, x.filename, x.size)
            for x in imap_mod._file_parts(parsed)]


def test_mails_inside_each_other_have_one_budget_of_bytes(monkeypatch) -> None:
    """The reviewer's mail: 100 mails of 10 MB inside each other gave 1 GB and
    took 43 s for a read of ANY file. Each level holds almost the whole mail."""
    monkeypatch.setattr(imap_mod, "FILE_MAIL_MAX_BYTES", 3_000_000)
    raw = _mails_in_mails(100, b"x" * 76 + b"\r\n" + (b"y" * 76 + b"\r\n") * 13_000)
    wanted = _wanted(raw)
    found = imap_mod._files_of_mail(raw, imap_mod._parse_as_import(raw), wanted)
    assert len(found) == 101 and found[-1].strip() == b"%PDF"
    mails = [x for x in found[:-1] if isinstance(x, bytes)]
    assert [len(x) // 1_000_000 for x in mails] == [1, 1, 1]
    refused = [x for x in found if not isinstance(x, bytes)]
    assert len(refused) == 97 and {(x.code, x.status) for x in refused} == {("too_deep", 413)}


def test_one_mail_with_many_levels_has_a_budget_too(monkeypatch) -> None:
    """The verifier's mail of 34 MB with 100 levels took 34.6 s for ONE build,
    because the generator copies the mail once for each level."""
    monkeypatch.setattr(imap_mod, "FILE_BUILD_WORK", 30_000_000)
    raw = _mails_in_mails(100, (b"y" * 76 + b"\r\n") * 13_000)
    found = imap_mod._files_of_mail(raw, imap_mod._parse_as_import(raw), _wanted(raw))
    built = [n for n, x in enumerate(found) if isinstance(x, bytes)]
    # The innermost mails have few levels, so one of them reads, and the file.
    assert built[-1] == 100 and len(built) == 2 and 60 < built[0] < 85
    assert {x.code for x in found if not isinstance(x, bytes)} == {"too_deep"}


def test_a_normal_mail_is_far_under_the_budget() -> None:
    raw = _mails_in_mails(3, (b"y" * 76 + b"\r\n") * 60_000)
    parsed = imap_mod._parse_as_import(raw)
    costs = imap_mod._build_costs(parsed)
    top = max(costs[id(f.part)] for f in imap_mod._file_parts(parsed))
    assert 4 * len(raw) < top < 8 * len(raw)
    assert all(isinstance(x, bytes) for x in imap_mod._files_of_mail(raw, parsed, _wanted(raw)))


def test_mails_inside_each_other_have_one_budget_of_time(monkeypatch) -> None:
    raw = _mails_in_mails(4, b"x")
    monkeypatch.setattr(imap_mod, "FILE_BUILD_S", -1.0)
    found = imap_mod._files_of_mail(raw, imap_mod._parse_as_import(raw), _wanted(raw))
    assert found[-1].strip() == b"%PDF"
    # 503 is not kept, so the next open tries again.
    assert {(x.code, x.status) for x in found[:-1]} == {("slow", 503)}


def test_a_base64_mail_never_runs_the_charset_of_the_sender() -> None:
    """Python decodes a body in the charset of its sender, and ``punycode``
    took 152 s at 512 KB."""
    raw = (b'Content-Type: multipart/mixed; boundary="B"\r\n\r\n--B\r\n'
           b"Content-Type: message/rfc822\r\nContent-Disposition: attachment\r\n"
           b"Content-Transfer-Encoding: base64\r\n\r\n"
           b"Content-Type: text/plain; charset=punycode\r\n\r\n\xe9 x-" + b"a" * 524_288
           + b"\r\n--B--\r\n")
    start = time.monotonic()
    [got] = imap_mod._files_of_mail(raw, imap_mod._parse_as_import(raw), _wanted(raw))
    assert got.startswith(b"Content-Type: text/plain; charset=punycode")
    assert imap_mod._decode_body(b"x-" + b"a" * 524_288, "Punycode").startswith("x-aaa")
    assert time.monotonic() - start < 30.0


@pytest.mark.parametrize("name", list(MAILS))
def test_an_inline_file_moves_no_stored_ordinal(name) -> None:
    """The stored id is the dedupe key of migration 660. Mutation caught: an
    inline file that counts as an attachment gives a stored id to another
    file, and each synced mail gets a second row."""
    def _parts(msg: Any) -> Any:
        yield msg
        for sub in msg.get_payload() if msg.is_multipart() else []:
            yield from _parts(sub)

    parsed = imap_mod._parse_as_import(MAILS[name][0]().as_bytes())
    parts = list(_parts(parsed))
    before = [i for i, p in enumerate(parts)
              if "attachment" in str(p.get("Content-Disposition", ""))]
    assert [(f.place, f.index) for f in imap_mod._file_parts(parsed)] == [
        (str(n), i) for n, i in enumerate(before, start=1)]
    inline = imap_mod._inline_files(parsed)
    assert not {f.index for f in inline} & set(before)
    assert [f.place for f in inline] == [f"i{f.index}" for f in inline]
    stored = imap_mod._parse_imap_raw_message(
        MAILS[name][0]().as_bytes().decode("utf-8", "replace"), "1", [], "")
    assert stored is not None
    assert [a.provider_part_id for a in stored.attachments] == [
        *(str(n) for n in range(1, len(before) + 1)), *(f.place for f in inline)]


def test_a_part_with_a_broken_name_is_no_file_and_never_raises(monkeypatch) -> None:
    """A mail that does not parse is lost, so the inline test never raises."""
    def _fails(*_a: Any) -> str:
        raise ValueError("a broken RFC 2231 name")

    monkeypatch.setattr("email.message.Message.get_filename", _fails)
    part = imap_mod._parse_as_import(b"Content-Type: application/pdf\r\n\r\nx")
    assert imap_mod._inline_file(part) is None


async def test_the_mail_stays_unread_and_no_command_blocks_the_loop(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    await box.download(row)
    assert box.server.boxes["INBOX"][1][1] == set(), "the read set a flag"
    assert box.server.whole_reads() == 1
    assert not any("BODY[" in line for line in box.server.log)
    assert not any(line.startswith(("SELECT", "UID STORE")) for line in box.server.log)
    assert threading.main_thread().name not in box.server.threads


async def test_the_old_cached_bytes_are_never_served(monkeypatch) -> None:
    """The old fetch wrote encoded bytes under ``email-att``."""
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    old = f"cc:{ORG_A}:email-att:{row.id}"
    box.redis.store[old] = b"JVBERi0xLjcN"
    assert await box.download(row) == PDF
    assert box.redis.store.pop(old) == b"JVBERi0xLjcN"
    assert list(box.redis.store) == [f"cc:{ORG_A}:email-att-imap:{row.id}"]
    box.server.boxes["INBOX"].clear()
    assert await box.download(row) == PDF, "the second read is not from the cache"


async def test_the_open_of_a_member_keeps_the_file_for_the_full_time(monkeypatch) -> None:
    """Only a background read keeps it for the short ``BACKGROUND_KEEP_S``."""
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    real, times = box.redis.setex, []

    async def _setex(name: str, seconds: int, value: bytes) -> bool:
        times.append(seconds)
        return await real(name, seconds, value)

    monkeypatch.setattr(box.redis, "setex", _setex)
    assert await box.download(row) == PDF
    assert times == [m.ATTACHMENT_CACHE_TTL_SECS]


# ── The guards: never a wrong file ──────────────────────────────────────────


async def test_a_wrong_ordinal_gives_the_one_file_that_matches(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _add(_add(_mail(), "a.pdf", PDF), "b.pdf", PDF_2))
    _a, b = await box.rows()
    for wrong in ("1", "9", "0", "x", None):
        b.provider_attachment_id = wrong
        box.forget()
        assert await box.download(b) == PDF_2, wrong


async def test_a_wrong_ordinal_with_two_files_that_match_is_refused(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _one_name_twice())
    row, second = await box.rows()
    row.provider_attachment_id = "9"
    err = await box.refused(row)
    assert (err.status_code, "does not hold this file" in err.detail) == (404, True)
    assert await box.download(second) == PDF[::-1], "one refusal hid the other file"


@pytest.mark.parametrize("field", ["size_bytes", "filename"])
async def test_a_file_that_does_not_match_its_row_is_refused(monkeypatch, field) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    setattr(row, field, row.size_bytes + 1 if field == "size_bytes" else "other.pdf")
    err = await box.refused(row)
    assert (err.status_code, "does not hold this file" in err.detail) == (404, True)
    assert box.redis.store == {}


async def test_a_row_with_no_stored_size_or_message_id_still_reads(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    row.size_bytes = row.stored_id = None
    assert await box.download(row) == PDF


@pytest.mark.parametrize("header", [
    "Message-ID: <a@b@c>", "Message-ID: <a:b@x>", "MESSAGE-ID:\r\n <folded@test>",
    "message-id:   bare@test  ", "Message-ID: <cut", "Message-ID: <a@b> (a comment)",
    "X-None: 1", "In-Reply-To: <parent@test>", "Message-ID: <user@domain.com@host>",
    "Message-ID: <a@HOST NAME.local>", "Message-ID: <a@x:8080>",
    "Message-ID: <a@LAPTOP(1)>", "Message-ID: <a b@x>", "Message-ID: <@x>",
    "Message-ID: <a@[1.2.3.4]>", "Message-ID: \"q\" <a@x>", "Message-ID: <a..b@x>",
    "Message-ID: <a@x> <b@x>", "Message-ID: =?utf-8?q?=3Ca=40x=3E?=",
    "Message-ID: <\u00fc@x>",
])
async def test_any_shape_of_the_message_id_reads(monkeypatch, header) -> None:
    """The stored id and the id of the mail come from one parse, so no shape
    of the header makes the files of a mail answer 404 for ever."""
    raw = _nested().as_bytes().replace(b"Message-ID: <A@test>", header.encode(), 1)
    assert header.encode() in raw
    box = _Mailbox(monkeypatch)
    box.server.boxes["INBOX"][1] = (raw, set())
    box.server.uidnext["INBOX"] = 2
    [row] = await box.rows()
    assert await box.download(row) == PDF
    # A row from before task 4100 has the id in `thread_id`, and the stored
    # seam reads it. An import puts the In-Reply-To there with no Message-ID.
    box.forget()
    [msg] = (await box.provider().sync_messages(None)).messages
    row.stored_id = msg.thread_id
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
    box.forget()
    err = await box.refused(row)
    assert (err.status_code, "moved or was deleted" in err.detail) == (404, True)


def _crafted() -> tuple[bytes, set[str]]:
    """A mail of a stranger with the Message-ID, the file name and the file
    size of the mail A, and with other bytes."""
    msg = _mail()
    msg.set_content("Another body.")
    return _add(msg, "quote.pdf", PDF[::-1]).as_bytes(), set()


@pytest.mark.parametrize("flag", [None, "\\Junk"])
async def test_a_crafted_mail_in_spam_is_never_read(monkeypatch, flag) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    folder = "Spam"
    if flag:  # a name that says nothing, and the flag of RFC 6154
        folder = "Aussortiert"
        box.server.boxes = {"INBOX": box.server.boxes["INBOX"], folder: {}, "Work": {}}
        box.server.special[folder] = flag
    box.server.boxes[folder][3] = _crafted()
    box.server.boxes["Work"][7] = box.server.boxes["INBOX"].pop(1)
    assert await box.download(row) == PDF

    del box.server.boxes["Work"][7]  # only the crafted mail is left
    for name in ("Trash", "Drafts"):
        box.server.boxes.setdefault(name, {})[5] = _crafted()
    box.forget()
    assert (await box.refused(row)).status_code == 404


def _twin(n: int) -> tuple[bytes, set[str]]:
    """A mail of a stranger like :func:`_crafted`, with the SIZE of the mail A
    too."""
    msg = _mail()
    msg.add_alternative("<p>The body.</p>", subtype="html")
    return _add(msg, "quote.pdf", bytes([n]) + PDF[1:]).as_bytes(), set()


@pytest.mark.parametrize(("folder", "served"), [
    ("Archive", True), (None, False), ("Trash", False), ("INBOX", True),
    ("Papierkorb", True),
], ids=["moved", "deleted", "in-trash", "with-five-twins", "in-a-german-trash"])
async def test_a_twin_of_a_moved_mail_is_never_read(monkeypatch, folder, served) -> None:
    """The twins have the Message-ID, the size, the file name and the file
    size of the mail A. Only their arrival date is not its date, and a sender
    cannot write that one. So the read gives the file of A, or none."""
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    box.server.boxes.setdefault("Papierkorb", {})  # a name with no flag
    mail = box.server.boxes["INBOX"].pop(1)
    for n in range(5):
        box.server.boxes["INBOX"][20 + n] = _twin(n)
        assert len(_twin(n)[0]) == len(mail[0])
    if folder:
        box.server.boxes[folder][10] = mail
    if served:
        assert await box.download(row) == PDF
    else:
        assert (await box.refused(row)).status_code == 404


async def test_a_moved_mail_with_no_stored_date_is_refused(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    row.received_at = None
    box.server.boxes["Archive"][7] = box.server.boxes["INBOX"].pop(1)
    assert (await box.refused(row)).status_code == 404


async def test_two_mails_of_one_second_are_both_refused(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    box.server.boxes["Work"][7] = mail = box.server.boxes["INBOX"].pop(1)
    box.server.boxes["Archive"][3] = twin = _crafted()
    box.server.arrivals[twin[0]] = _arrival(mail[0])
    with structlog.testing.capture_logs() as logs:
        err = await box.refused(row)
    assert err.status_code == 404
    assert box.server.whole_reads() == 0
    assert [x["reason"] for x in logs if x["event"] == "email.imap_file_refused"] == [
        "several_mails"]


async def test_a_refusal_is_kept_and_holds_no_mail(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    box.server.boxes["INBOX"].clear()
    with structlog.testing.capture_logs() as logs:
        assert (await box.refused(row)).status_code == 404
        box.server.log.clear()
        assert (await box.refused(row)).status_code == 404
    assert box.server.log == [], "the next open asked the server again"
    [line] = [x for x in logs if x["event"] == "email.imap_file_refused"]
    assert line["reason"] == "moved_uid_gone"
    assert "quote.pdf" not in str(logs) and "@" not in str(logs)
    # A traceback keeps the frames of the read, and so the whole parsed mail.
    [(_until, kept)] = f._REFUSED.values()
    assert kept.__traceback__ is None and kept.__context__ is None

    now = f.time.monotonic()
    monkeypatch.setattr(f, "_clock", lambda: now + f.REFUSAL_KEEP_S + 60)
    await box.refused(row)
    assert box.server.log, "the refusal never ends"


async def test_a_search_that_does_not_finish_is_503_and_is_not_kept(monkeypatch) -> None:
    """The mail can be there, so no answer says that it is gone. The Insights
    job then reads the file later."""
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    box.server.boxes["Archive"][7] = box.server.boxes["INBOX"].pop(1)
    with monkeypatch.context() as patch, structlog.testing.capture_logs() as logs:
        patch.setattr(imap_mod, "FILE_SEARCH_S", -1.0)
        err = await box.refused(row)
        searches = sum("UID SEARCH HEADER" in line for line in box.server.log)
    assert searches == 1, "the search went on after its time"
    assert (err.status_code, "search took too long" in err.detail) == (503, True)
    assert not insights_job._file_gone(err)
    assert [x["reason"] for x in logs if x["event"] == "email.imap_file_refused"] == [
        "search_failed"]
    assert await box.download(row) == PDF, "the refusal is kept"


async def test_a_mail_over_the_cap_is_413_and_is_never_fetched(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    monkeypatch.setattr(imap_mod, "FILE_MAIL_MAX_BYTES", 1000)
    err = await box.refused(row)
    assert (err.status_code, box.server.whole_reads()) == (413, 0)
    # The Insights job skips such a file. It does not wait for it for days.
    assert insights_job._file_gone(err)


@pytest.mark.parametrize("fault", [
    OSError("the connection is gone"), TimeoutError("read"), imaplib.IMAP4.abort("EOF"),
    imaplib.IMAP4.error("BAD"), RuntimeError("NO"), ("NO", [b"no"]), ("OK", [None]),
], ids=["os", "timeout", "abort", "bad", "runtime", "no", "expunged"])
@pytest.mark.parametrize("step", ["login", "select", "size", "mail"])
async def test_a_fault_of_the_server_is_502_with_words(monkeypatch, step, fault) -> None:
    """Never a 500, on the download and on the text read. The next open asks
    the server again. A NO of EXAMINE and no size are a mail that is gone."""
    gone = step in ("select", "size") and isinstance(fault, tuple)
    if isinstance(fault, tuple) and (step == "login" or (step, fault[0]) == ("select", "OK")):
        pytest.skip("no such answer")
    box = _Mailbox(monkeypatch, _add(_mail(), "notes.txt", b"the price"))
    [row] = await box.rows()

    def _act(real: Any, hit: Any) -> Any:
        def _call(*args: Any, **kw: Any) -> Any:
            if not hit(args):
                return real(*args, **kw)
            if isinstance(fault, tuple):
                return fault
            raise fault
        return _call

    with monkeypatch.context() as patch:
        if step == "login":
            real = box.provider

            def _refused() -> IMAPProvider:
                p = real()
                p._get_imap = AsyncMock(side_effect=fault)  # type: ignore[method-assign]
                return p

            patch.setattr(box, "provider", _refused)
        elif step == "select":
            patch.setattr(box.server, "select", _act(box.server.select, lambda _a: True))
        else:
            item = {"size": "RFC822.SIZE", "mail": "BODY.PEEK[]"}[step]
            patch.setattr(box.server, "uid", _act(
                box.server.uid, lambda a: item in str(a[-1])))
        for read in (box.download(row), _text(att=row.id)):
            with pytest.raises(HTTPException) as err:
                await read
            assert err.value.status_code == (404 if gone else 502)
            assert gone or "mail server did not answer" in err.value.detail
            f._REFUSED.clear()
    assert await box.download(row) == b"the price"


# ── The cost of a read ──────────────────────────────────────────────────────


def _photos(tag: str = "A") -> EmailMessage:
    msg = _mail(tag)
    for n in range(6):
        _add(msg, f"photo-{n}.jpg", bytes([n]) * 4000)
    return msg


async def test_six_pictures_of_one_mail_read_the_mail_once(monkeypatch) -> None:
    """The reading pane asks for each picture of a mail at once. No session
    of the database is open while the mail server answers."""
    box = _Mailbox(monkeypatch, _photos())
    rows = await box.rows()
    got = await asyncio.gather(*(box.download(r) for r in rows))
    assert got == [bytes([n]) * 4000 for n in range(6)]
    assert box.server.whole_reads() == 1
    assert box.open_at_read == [0], "a database session was open across the read"
    assert len(box.redis.store) == 6
    assert f._READS == {}


async def test_the_first_picture_fills_the_cache_for_the_others(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _photos())
    for n, row in enumerate(await box.rows()):
        assert await box.download(row) == bytes([n]) * 4000
    assert box.server.whole_reads() == 1


async def test_a_member_who_leaves_does_not_stop_the_read(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _photos())
    rows = await box.rows()
    go = threading.Event()
    box.server.on_fetch = lambda: go.wait(10)
    first = asyncio.create_task(box.download(rows[0]))
    second = asyncio.create_task(box.download(rows[1]))
    while not box.server.whole_reads():
        await asyncio.sleep(0.01)
    first.cancel()
    go.set()
    assert await second == b"\x01" * 4000
    assert box.server.whole_reads() == 1


@pytest.mark.parametrize(("users", "most"), [
    ((OWNER, OWNER, OWNER), 1), (("a@x.test", "b@x.test", "c@x.test"), 2),
], ids=["one-member", "three-members"])
async def test_two_reads_run_in_the_process_and_one_for_each_member(
    monkeypatch, users, most,
) -> None:
    box = _Mailbox(monkeypatch, *(_photos(tag) for tag in "ABC"))
    rows = [(await box.rows(f"Mail {tag}"))[0] for tag in "ABC"]
    lock, running, seen = threading.Lock(), [0], []

    def _read() -> None:
        with lock:
            running[0] += 1
            seen.append(running[0])
        threading.Event().wait(0.2)
        with lock:
            running[0] -= 1

    box.server.on_fetch = _read
    got = await asyncio.gather(
        *(box.download(r, u) for r, u in zip(rows, users, strict=True)))
    assert got == [b"\x00" * 4000] * 3
    assert (len(seen), max(seen)) == (3, most)


async def test_a_read_that_waits_too_long_is_503_and_the_turn_comes_back(
    monkeypatch,
) -> None:
    box = _Mailbox(monkeypatch, _photos("A"), _photos("B"))
    [a, *_], [b, *_] = await box.rows("Mail A"), await box.rows("Mail B")
    go = threading.Event()
    box.server.on_fetch = lambda: go.wait(10)
    monkeypatch.setattr(f, "WAIT_S", 0.05)
    first = asyncio.create_task(box.download(a))
    while not box.server.whole_reads():
        await asyncio.sleep(0.01)
    err = await box.refused(b)
    assert (err.status_code, "Try this file again" in err.detail) == (503, True)
    go.set()
    assert await first == b"\x00" * 4000
    assert await box.download(b) == b"\x00" * 4000


# ── R8: the SQL on a real database ──────────────────────────────────────────


@_DB_GATE
class TestOnARealDatabase:
    async def test_the_files_and_the_stored_id_of_the_mail(
        self, monkeypatch, promoted, app_engine,  # noqa: F811
    ) -> None:
        """An old row, from before task 4100: its Message-ID is in
        ``thread_id``. The read takes it from the one seam, and the files of
        the mail come under the row level security of the member."""
        _assert_non_priv(app_engine)
        box = _Mailbox(monkeypatch, _photos())
        monkeypatch.undo()  # the real session, SQL and seam
        rows = await box.rows()
        org = promoted.org_a
        member = f"imap-{uuid.uuid4().hex[:8]}@em-t11.test"
        redis = _BytesRedis()
        monkeypatch.setattr(f, "get_tenant_redis", lambda *, binary=False: TenantRedis(redis))
        monkeypatch.setattr(core, "_decrypt_credentials", lambda _blob: ({}, None))
        monkeypatch.setattr(core, "_instantiate_provider", lambda *_a: box.provider())
        asked: list[Any] = []
        real = IMAPProvider.get_checked_mail

        async def _get_files(self: Any, pmid: str, wanted: Any, **kw: Any) -> Any:
            asked.append((pmid, len(wanted), kw["message_id"], kw["received_at"]))
            return await real(self, pmid, wanted, **kw)

        monkeypatch.setattr(IMAPProvider, "get_checked_mail", _get_files)
        with promoted.admin_engine.begin() as c:
            acc = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, 'imap', :u, 'x', "
                "CAST(:o AS uuid)) RETURNING id"), {"u": member, "o": org}).scalar_one())
            mid = str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
                "folder, from_address, to_addresses, subject, body_text, received_at, "
                "organization_id) VALUES (CAST(:a AS uuid), '1', '<A@test>', 'inbox', "
                "'{}'::jsonb, '[]'::jsonb, 's', 'b', :r, CAST(:o AS uuid)) RETURNING id"),
                {"a": acc, "o": org, "r": rows[0].received_at}).scalar_one())
            for r in rows:
                c.execute(text(
                    "INSERT INTO email_attachments (id, message_id, filename, mime_type, "
                    "size_bytes, provider_attachment_id, organization_id) VALUES "
                    "(CAST(:i AS uuid), CAST(:m AS uuid), :n, 'image/jpeg', :s, :p, "
                    "CAST(:o AS uuid))"),
                    {"i": r.id, "m": mid, "n": r.filename, "s": r.size_bytes,
                     "p": r.provider_attachment_id, "o": org})
        dsn = promoted.app_url.render_as_string(hide_password=False)
        try:
            async with tenant_engine_scope(dsn):
                with _bound(org):
                    resp = await m.download_attachment(rows[3].id, _user(member, org))
                    assert b"".join([x async for x in resp.body_iterator]) == b"\x03" * 4000
                    with pytest.raises(HTTPException) as err:
                        await m.download_attachment(rows[3].id, _user("other@x.test", org))
                    assert err.value.status_code == 404
            assert rows[0].received_at is not None
            assert asked == [("1", 6, "<A@test>", rows[0].received_at)]
            assert len(redis.store) == 6
        finally:
            _purge(promoted.admin_engine, [acc])


def _backfill() -> Any:
    path = Path(__file__).parents[2] / "scripts/backfill_imap_inline_files.py"
    spec = importlib.util.spec_from_file_location("backfill_imap_inline_files", path)
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


@pytest.mark.parametrize(("stopped", "fault", "code", "said"), [
    (True, True, 1, "Stopped after 5 faults"), (False, True, 0, "To read the mails"),
    (False, False, 0, "next: --before 2026-12-01T10:00:00.000001+00:00"),
])
def test_the_backfill_exits_1_when_the_faults_stop_it(
    monkeypatch, capsys, stopped, fault, code, said,
) -> None:
    script, at = _backfill(), datetime(2026, 12, 1, 10, tzinfo=UTC)

    async def _run(*_a: Any, **_k: Any) -> dict[str, Any]:
        return {"faults": 5, "next": at + timedelta(microseconds=1), "stopped": stopped,
                "first_fault": at if fault else None}

    monkeypatch.setattr(script, "run", _run)
    assert script.main(["--org", "o", "--account", "a"]) == code
    assert said in capsys.readouterr().out


@_DB_GATE
class TestTheBackfill:
    @pytest.mark.parametrize(("old", "old_handle"), [
        (False, ""), (True, ""), (True, "-old")], ids=["part-id", "no-part-id", "another-handle"])
    async def test_it_adds_each_inline_file_once_and_nothing_else(
        self, monkeypatch, promoted, app_engine, old, old_handle,  # noqa: F811
    ) -> None:
        """``scripts/backfill_imap_inline_files.py``, under the row level
        security of the organization. The mail was stored before task 6040, and
        an *old* row has no part id (before migration 660). Then the row of an
        attachment fits an inline file by its name and size, so the attachment
        must find it first."""
        script = _backfill()
        _assert_non_priv(app_engine)
        other = _add(_mail("B"), "b.pdf", PDF)
        other.get_payload()[-1].replace_header(
            "Content-Disposition", 'inline; filename="b.pdf"')
        box = _Mailbox(monkeypatch, _inline_files(twin=True), other)
        monkeypatch.undo()  # the real session, SQL and seam
        monkeypatch.setattr(inline_files, "STORED_BEFORE", datetime(2100, 1, 1, tzinfo=UTC))
        rows = await box.rows()
        received = rows[0].received_at
        monkeypatch.setattr(core, "_decrypt_credentials", lambda _blob: ({}, None))
        monkeypatch.setattr(core, "_instantiate_provider", lambda *_a: box.provider())
        with promoted.admin_engine.begin() as c:
            acc = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, 'imap', :u, 'x', "
                "CAST(:o AS uuid)) RETURNING id"),
                {"u": f"bf-{uuid.uuid4().hex[:8]}@em-t11.test", "o": promoted.org_a},
            ).scalar_one())
            ids = [str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
                "folder, from_address, to_addresses, subject, body_text, received_at, "
                "organization_id) VALUES (CAST(:a AS uuid), :p, :t, 'inbox', "
                "'{}'::jsonb, '[]'::jsonb, 's', 'b', :r, CAST(:o AS uuid)) RETURNING id"),
                {"a": acc, "p": p, "t": t, "r": received, "o": promoted.org_a},
            ).scalar_one()) for p, t in (("1", "<A@test>"), ("2", "<another@test>"))]
            for r in rows:
                if r.provider_attachment_id.isdigit():
                    c.execute(text(
                        "INSERT INTO email_attachments (message_id, filename, mime_type, "
                        "size_bytes, provider_attachment_id, provider_part_id, organization_id) "
                        "VALUES (CAST(:m AS uuid), :n, :t, :s, :h, :p, CAST(:o AS uuid))"),
                        {"m": ids[0], "n": r.filename, "t": r.mime_type, "s": r.size_bytes,
                         "h": f"{r.provider_attachment_id}{old_handle}",
                         "p": None if old else r.provider_attachment_id,
                         "o": promoted.org_a})

        def _stored() -> dict[str, tuple[str, str | None]]:
            with promoted.admin_engine.begin() as c:
                return {str(r.id): (r.filename, r.provider_part_id) for r in c.execute(text(
                    "SELECT id, filename, provider_part_id FROM email_attachments "
                    "WHERE message_id = ANY(CAST(:m AS uuid[]))"), {"m": ids})}

        async def _run(apply: bool, org: str = promoted.org_a) -> dict[str, Any]:
            return await script.run(
                org, acc, days=400, mails=10, apply=apply,
                before=datetime(2030, 1, 1, tzinfo=UTC))

        before = _stored()
        assert sorted(name for name, _p in before.values()) == ["last.pdf", "quote.pdf"]
        dsn = promoted.app_url.render_as_string(hide_password=False)
        try:
            async with tenant_engine_scope(dsn):
                assert (await _run(True, promoted.org_b))["read"] == 0
                dry = await _run(False)
                assert (dry["read"], dry["files"], dry["other_mail"]) == (2, 4, 1)
                assert _stored() == before
                assert (await _run(True))["files"] == 4
                after = _stored()
                again = await _run(True)
            assert {after[k] for k in before} == {("last.pdf", "2"), ("quote.pdf", "1")}
            new = {k: v for k, v in after.items() if k not in before}
            assert sorted(name for name, _p in new.values()) == [
                "inline.pdf", "photo.png", "quote.pdf", "scan.xls"]
            assert all(str(part).startswith("i") for _n, part in new.values())
            assert (again["read"], again["files"]) == (1, 0), "a mail is done once"
            # Mail that moved is no fault of the server, so it never stops a run.
            with promoted.admin_engine.begin() as c:
                for n in range(script.MAX_FAULTS + 2):
                    c.execute(text(
                        "INSERT INTO email_messages (account_id, provider_message_id, "
                        "thread_id, folder, from_address, to_addresses, subject, body_text, "
                        "received_at, organization_id) VALUES (CAST(:a AS uuid), :p, 't', "
                        "'inbox', '{}'::jsonb, '[]'::jsonb, 's', 'b', :r, CAST(:o AS uuid))"),
                        {"a": acc, "p": str(900 + n), "r": received, "o": promoted.org_a})
            async with tenant_engine_scope(dsn):
                moved = await _run(False)
            assert (moved["moved"], moved["faults"], moved["read"]) == (
                script.MAX_FAULTS + 2, 0, script.MAX_FAULTS + 3)
            # A server that goes down stops the run, and the next run takes
            # the first mail that had a fault again.
            def _down(*_a: Any) -> Any:
                raise OSError("the server is down")

            monkeypatch.setattr(inline_files, "_read_mail", _down)
            async with tenant_engine_scope(dsn):
                down = await _run(False)
            assert down["stopped"] is True and down["faults"] == script.MAX_FAULTS
            assert down["next"] > received and down["next"] - received < timedelta(seconds=1)
            assert box.server.boxes["INBOX"][1][1] == set(), "the read set a flag"
            with promoted.admin_engine.begin() as c:
                flags = [r.has_attachments for r in c.execute(text(
                    "SELECT has_attachments FROM email_messages WHERE id = ANY("
                    "CAST(:m AS uuid[])) ORDER BY provider_message_id"), {"m": ids})]
            assert flags[0] is True and flags[1] is not True
        finally:
            _purge(promoted.admin_engine, [acc])
