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
import email.policy
import imaplib
import re
import threading
import uuid
from contextlib import asynccontextmanager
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
    msg.add_attachment(_add(_mail("inner"), "inner.pdf", PDF_2))
    return _add(msg, "outer.pdf", PDF)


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
        ("attachment-0", b""), ("inner.pdf", PDF_2), ("outer.pdf", PDF)]),
}


# ── The server and the gateway ──────────────────────────────────────────────


class _Server(FakeImap):
    """``FakeImap`` with ``RFC822.SIZE`` and ``SEARCH HEADER``."""

    def __init__(self, folders: dict[str, list[tuple[bytes, set[str]]]]) -> None:
        super().__init__(folders)
        self.threads: set[str] = set()
        #: The form of an answer: ``other`` names the items in lower case, the
        #: size in a tuple and no UID at all.
        self.shape = "usual"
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
        return super()._fetch(box, cmd, uid_set, items)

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
        if data:
            assert await box.download(row) == data, file
        else:  # an attached mail has no bytes of its own
            assert (await box.refused(row)).status_code == 422


async def test_the_text_route_reads_the_pdf_of_an_imap_mail(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _add(_mail(), "Preis ₹ 東京.pdf", _pdf(["Price 4,200 EUR"])))
    [row] = await box.rows()
    got = await _text(att=row.id)
    assert got.filename == "Preis ₹ 東京.pdf"
    assert (got.kind, got.text, got.reason) == ("pdf", "[Page 1]\nPrice 4,200 EUR", None)
    assert box.open_at_read == [0]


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


async def test_two_mails_with_one_message_id_are_both_refused(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    box.server.boxes["Work"][7] = box.server.boxes["INBOX"].pop(1)
    box.server.boxes["Archive"][3] = _crafted()
    with structlog.testing.capture_logs() as logs:
        err = await box.refused(row)
    assert err.status_code == 404
    assert box.server.whole_reads() == 0
    assert [x["reason"] for x in logs if x["event"] == "email.imap_file_refused"] == [
        "several_mails"]


async def test_a_slow_search_ends_and_its_refusal_is_kept(monkeypatch) -> None:
    box = _Mailbox(monkeypatch, _nested())
    [row] = await box.rows()
    box.server.boxes["INBOX"].clear()
    monkeypatch.setattr(imap_mod, "FILE_SEARCH_S", -1.0)
    with structlog.testing.capture_logs() as logs:
        assert (await box.refused(row)).status_code == 404
        searches = sum("UID SEARCH HEADER" in line for line in box.server.log)
        assert searches == 1, "the search went on after its time"
        box.server.log.clear()
        assert (await box.refused(row)).status_code == 404
    assert box.server.log == [], "the next open asked the server again"
    [line] = [x for x in logs if x["event"] == "email.imap_file_refused"]
    assert line["reason"] == "search_failed"
    assert "quote.pdf" not in str(logs) and "@" not in str(logs)

    now = f.time.monotonic()
    monkeypatch.setattr(f, "_clock", lambda: now + f.REFUSAL_KEEP_S + 60)
    await box.refused(row)
    assert box.server.log, "the refusal never ends"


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


def test_each_caller_of_the_owned_fetch_reads_what_is_due() -> None:
    """A file of an IMAP mailbox comes back ``pending``. A module that forgets
    ``read_pending`` reads it as a file with no bytes."""
    root = Path(m.__file__).parents[1]
    sources = {p.name: p.read_text(encoding="utf-8") for p in root.rglob("*.py")}
    callers = {name for name, src in sources.items() if re.search(
        r"await (_fetch_owned_attachment|fetch_attachment_for_account)\(", src)}
    # forward.py refuses the files of an IMAP mailbox before its fetch (422).
    assert callers == {"attachments.py", "draft_files.py", "forward.py",
                       "held_card.py", "insights_job.py"}
    assert "_IMAP_FILES" in sources["forward.py"]
    for name in callers - {"forward.py"}:
        assert "read_pending(" in sources[name], name
    # One owned fetch, one read: each call of the routes and of the send.
    assert sources["attachments.py"].count("read_pending(") == 4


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
        real = IMAPProvider.get_files

        async def _get_files(self: Any, pmid: str, wanted: Any, *, message_id: Any) -> Any:
            asked.append((pmid, len(wanted), message_id))
            return await real(self, pmid, wanted, message_id=message_id)

        monkeypatch.setattr(IMAPProvider, "get_files", _get_files)
        with promoted.admin_engine.begin() as c:
            acc = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, 'imap', :u, 'x', "
                "CAST(:o AS uuid)) RETURNING id"), {"u": member, "o": org}).scalar_one())
            mid = str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
                "folder, from_address, to_addresses, subject, body_text, organization_id) "
                "VALUES (CAST(:a AS uuid), '1', '<A@test>', 'inbox', '{}'::jsonb, "
                "'[]'::jsonb, 's', 'b', CAST(:o AS uuid)) RETURNING id"),
                {"a": acc, "o": org}).scalar_one())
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
            assert asked == [("1", 6, "<A@test>")]
            assert len(redis.store) == 6
        finally:
            _purge(promoted.admin_engine, [acc])
