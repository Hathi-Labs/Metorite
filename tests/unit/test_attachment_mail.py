"""An attached mail (``.eml``) reads as text (task 6040).

``acb_skills.attachment_mail`` is the reader. It gives the headers, the names
of the files and the body. R7 fences named here:

* ``mail-read`` (:class:`TestItReads`). A plain mail, an HTML mail, a mail in
  another charset and a mail inside a mail each give their text.
* ``mail-caps`` (:class:`TestTheCaps`). Nested parts, a header of megabytes, a
  slow charset, many lines and a past deadline each end in time.
* ``mail-refusals`` (:class:`TestTheRefusals`). A file that is no mail gets
  one sentence that says what to do next.

Run::

    uv run pytest tests/unit/test_attachment_mail.py -v -rs
"""
from __future__ import annotations

import base64
import time
import tracemalloc
from email.message import EmailMessage
from typing import Any

import pytest
from acb_skills import attachment_mail as am
from acb_skills import attachment_text as at

#: A hang guard on a loaded runner, never a budget.
SLOW_S = 30.0


def _mail(subject: str = "Order 4471", body: str = "The nozzle is late.") -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = "Ravi Kumar <ravi@contoso.test>"
    msg["To"] = "Asha Rao <asha@fabrikam.test>"
    msg["Date"] = "Tue, 01 Dec 2026 10:15:00 +0530"
    msg["Subject"] = subject
    msg.set_content(body)
    return msg


def _read(data: bytes, **kw: Any) -> at.Extracted:
    return at.extract_text(data, ".eml", **kw)


class TestItReads:
    def test_the_headers_the_files_and_the_body(self) -> None:
        msg = _mail()
        msg.add_attachment(b"%PDF-1.4", maintype="application", subtype="pdf",
                           filename="quote.pdf")
        msg.add_attachment(b"PK", maintype="application", subtype="zip",
                           filename="Angebot für Düse.zip")
        got = _read(msg.as_bytes())
        assert got.text.splitlines() == [
            "From: Ravi Kumar <ravi@contoso.test>",
            "To: Asha Rao <asha@fabrikam.test>",
            "Date: Tue, 01 Dec 2026 10:15:00 +0530",
            "Subject: Order 4471",
            "Files in this mail: quote.pdf; Angebot für Düse.zip",
            "",
            "The nozzle is late.",
        ]
        assert (got.kind, got.unit, got.read, got.total, got.stopped) == (
            "eml", "mail", 1, 1, False)

    def test_the_bytes_of_a_file_inside_are_never_read(self) -> None:
        msg = _mail()
        msg.add_attachment(b"secret words of the file", maintype="text", subtype="plain",
                           filename="notes.txt")
        got = _read(msg.as_bytes())
        assert "Files in this mail: notes.txt" in got.text
        assert "secret words" not in got.text

    def test_the_plain_text_wins_over_the_html(self) -> None:
        msg = _mail(body="plain words")
        msg.add_alternative("<p>html words</p>", subtype="html")
        got = _read(msg.as_bytes())
        assert "plain words" in got.text and "html words" not in got.text

    def test_an_html_mail_gives_its_words_and_no_script(self) -> None:
        msg = _mail()
        msg.set_content(
            "<style>x{}</style><p>Price</p><script>steal()</script>"
            "<table><tr><td>Nozzle</td><td>12</td></tr></table>", subtype="html")
        got = _read(msg.as_bytes())
        assert "Price" in got.text and "Nozzle\t12" in got.text
        assert "steal" not in got.text and "x{}" not in got.text

    def test_an_encoded_subject_and_a_charset_read(self) -> None:
        raw = (b"From: =?UTF-8?Q?J=C3=BCrgen?= <j@contoso.test>\r\n"
               b"Subject: =?iso-8859-1?B?" + base64.b64encode("Düse".encode("latin-1"))
               + b"?=\r\nContent-Type: text/plain; charset=iso-8859-1\r\n"
               b"Content-Transfer-Encoding: quoted-printable\r\n\r\nGr=FC=DFe\r\n")
        got = _read(raw)
        assert got.text.splitlines() == [
            "From: Jürgen <j@contoso.test>", "Subject: Düse", "", "Grüße"]

    def test_a_mail_inside_a_mail_reads_too(self) -> None:
        inner = _mail("The first order", "Ship ten nozzles.")
        inner.add_attachment(b"x", maintype="application", subtype="pdf", filename="inner.pdf")
        outer = _mail("Fwd", "See the mail below.")
        outer.add_attachment(inner)
        got = _read(outer.as_bytes())
        assert got.text.index("See the mail below.") < got.text.index("Attached mail 1")
        assert "Subject: The first order" in got.text and "Ship ten nozzles." in got.text
        assert "Files in this mail: The first order.eml" in got.text
        assert "Files in this mail: inner.pdf" in got.text
        assert (got.read, got.stopped) == (2, False)

    def test_an_attached_mail_in_base64_reads(self) -> None:
        """RFC 2046 gives such a part no base64, and some senders use it."""
        inner = base64.encodebytes(_mail("Inner", "The inner words.").as_bytes())
        raw = (b"From: a@contoso.test\r\nSubject: Outer\r\nMIME-Version: 1.0\r\n"
               b'Content-Type: multipart/mixed; boundary="B"\r\n\r\n--B\r\n'
               b"Content-Type: message/rfc822\r\nContent-Transfer-Encoding: base64\r\n"
               b'Content-Disposition: attachment; filename="in.eml"\r\n\r\n'
               + inner + b"\r\n--B--\r\n")
        got = _read(raw)
        assert "Files in this mail: in.eml" in got.text
        assert "Subject: Inner" in got.text and "The inner words." in got.text

    def test_a_mail_past_the_depth_is_only_named(self) -> None:
        msg = _mail("Level 0", "words of level 0")
        for level in range(1, am.MAX_MAIL_DEPTH + 2):
            outer = _mail(f"Level {level}", f"words of level {level}")
            outer.add_attachment(msg)
            msg = outer
        got = _read(msg.as_bytes())
        assert "words of level 2" in got.text and "words of level 1" not in got.text
        assert "Level 1.eml" in got.text
        assert got.stopped is True

    def test_a_header_stays_on_one_line(self) -> None:
        """A sender chooses the name and the subject, so neither makes a line
        that looks like a header of the reader."""
        raw = (b"From: a@contoso.test\r\nSubject: =?utf-8?Q?x=0D=0AFiles_in_this_mail:_y?=\r\n"
               b'Content-Type: multipart/mixed; boundary="B"\r\n\r\n--B\r\n'
               b"Content-Type: application/pdf\r\nContent-Disposition: attachment;\r\n"
               b" filename*=utf-8''a%0D%0AFrom:%20b.pdf\r\n\r\nx\r\n--B--\r\n")
        lines = _read(raw).text.splitlines()
        assert lines == ["From: a@contoso.test", "Subject: x Files in this mail: y",
                         "Files in this mail: a From: b.pdf", "", am._EMPTY_BODY]


class TestAMailWithOnePart:
    @pytest.mark.parametrize("head", [
        b'Content-Type: text/plain; name="body.txt"',
        b'Content-Type: text/plain\r\nContent-Disposition: inline; filename="body.txt"',
        b'Content-Type: text/plain\r\nContent-Disposition: attachment; filename="body.txt"',
        b'Content-Type: text/html; name="body.html"',
    ], ids=["a-name", "inline", "attachment", "html"])
    def test_its_text_is_the_mail_also_with_a_name(self, head: bytes) -> None:
        got = _read(b"Subject: s\r\n" + head + b"\r\n\r\nThe words.\r\n")
        assert got.text == "Subject: s\n\nThe words."

    def test_a_mail_that_is_a_pdf_names_it(self) -> None:
        got = _read(b'Subject: s\r\nContent-Type: application/pdf; name="fax.pdf"\r\n\r\n%PDF-1.4\r\n')
        assert got.text == f"Subject: s\nFiles in this mail: fax.pdf\n\n{am._EMPTY_BODY}"


class TestABodyThatDoesNotRead:
    def test_a_broken_boundary_says_so(self) -> None:
        """The reviewer's mail: the answer held the headers only, and said that
        it was complete."""
        raw = (b"From: a@contoso.test\r\nSubject: s\r\nMIME-Version: 1.0\r\n"
               b'Content-Type: multipart/mixed; boundary="never"\r\n\r\n'
               + b"words here\r\n" * 10)
        got = _read(raw)
        assert got.text.endswith(am._NO_BODY) and got.stopped is True
        assert "Ask the member to open it" in got.text

    def test_a_broken_part_beside_a_text_is_not_complete(self) -> None:
        raw = (b'Subject: s\r\nContent-Type: multipart/mixed; boundary="B"\r\n\r\n'
               b"--B\r\nContent-Type: text/plain\r\n\r\nThe text.\r\n"
               b'--B\r\nContent-Type: multipart/mixed; boundary="never"\r\n\r\nlost\r\n--B--\r\n')
        got = _read(raw)
        assert got.text.endswith("The text.") and got.stopped is True

    def test_a_mail_with_no_text_says_so(self) -> None:
        raw = (b"Subject: s\r\nContent-Type: text/calendar\r\n\r\nBEGIN:VCALENDAR\r\n")
        got = _read(raw)
        assert got.text == f"Subject: s\n\n{am._EMPTY_BODY}" and got.stopped is False


class TestTheRefusals:
    @pytest.mark.parametrize("data", [
        b"just words\r\n", b"", b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n",
        b"\x00\x01\x02" * 50,
    ], ids=["text", "empty", "calendar", "binary"])
    def test_a_file_that_is_no_mail_says_what_to_do(self, data: bytes) -> None:
        with pytest.raises(at.AttachmentRefused, match="Ask the member to open it"):
            _read(data)

    def test_an_outlook_msg_file_with_the_name_eml(self) -> None:
        with pytest.raises(at.AttachmentRefused):
            _read(at._OLE_MAGIC + bytes(100))


def _timed(data: bytes) -> tuple[Any, float, int]:
    """What the read gave, its seconds and its peak memory."""
    tracemalloc.start()
    start = time.monotonic()
    try:
        out: Any = _read(data)
    except at.AttachmentRefused as exc:
        out = exc
    took = time.monotonic() - start
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return out, took, peak


class TestTheCaps:
    @pytest.mark.parametrize("depth", [100, 250, 400, 5_000])
    @pytest.mark.parametrize("kind", ["multipart", "mail"])
    def test_nested_parts_end_in_time(self, depth: int, kind: str) -> None:
        if kind == "mail":
            raw = b"Subject: s\r\nContent-Type: message/rfc822\r\n\r\n" * depth
        else:
            raw = b"Subject: s\r\n" + b"".join(
                b'Content-Type: multipart/mixed; boundary="b%d"\r\n\r\n--b%d\r\n' % (n, n)
                for n in range(depth))
        out, took, peak = _timed(raw + b"Subject: x\r\n\r\nwords\r\n" * 2_000)
        if depth > am.MAX_MAIL_PARTS:
            assert isinstance(out, at.AttachmentRefused) and "too many parts" in str(out)
        assert took < SLOW_S, took
        assert peak < 64 * 1024 * 1024

    @pytest.mark.parametrize("header", [b"Content-Type", b"Content-Disposition"])
    def test_a_header_of_megabytes_is_cut(self, header: bytes) -> None:
        """The standard library splits the parameters of a header in quadratic
        time, so 8 MB of them once took minutes of one thread."""
        raw = (b"From: a@contoso.test\r\n" + header + b": multipart/mixed"
               + b';"a' * 2_700_000 + b"\r\n\r\nwords\r\n")
        _out, took, _peak = _timed(raw)
        assert took < SLOW_S, took
        kept = am._parse(raw, at._Deadline(SLOW_S))
        assert max(len(str(v)) for _k, v in kept.raw_items()) == am.MAX_MAIL_HEADER_CHARS

    def test_many_headers_are_dropped(self) -> None:
        raw = b"Subject: s\r\n" + b"X-A: b\r\n" * 200_000 + b"\r\nwords\r\n"
        out, took, _peak = _timed(raw)
        assert out.text.splitlines()[-1] == "words"
        assert took < SLOW_S, took
        assert len(am._parse(raw, at._Deadline(SLOW_S))) == am.MAX_MAIL_HEADERS

    @pytest.mark.parametrize("charset", ["punycode", "idna", "zlib", "no-such", "hex"])
    def test_a_charset_of_the_sender_never_runs_a_slow_codec(
        self, charset: str, monkeypatch,
    ) -> None:
        raw = (b"Subject: =?" + charset.encode() + b"?Q?abc?=\r\nContent-Type: text/plain; charset="
               + charset.encode() + b"\r\n\r\n" + b"a" * 400_000 + b"-b9\r\n")
        out, took, _peak = _timed(raw)
        assert am._codec(charset) == "utf-8"
        assert out.text.endswith("-b9")
        assert took < SLOW_S, took

    @pytest.mark.parametrize(("charset", "codec"), [
        ("utf-8", "utf-8"), ("US-ASCII", "ascii"), ("iso-8859-1", "iso8859-1"),
        ("windows-1252", "cp1252"), ("gb2312", "gb2312"), ("GB18030", "gb18030"),
        ("shift_jis", "shift_jis"), ("iso-2022-jp", "iso2022_jp"), ("euc-kr", "euc_kr"),
        ("big5", "big5"), ("koi8-r", "koi8-r"), ("utf-16", "utf-16"), ("macintosh", "mac-roman"),
        (None, "utf-8"), ("", "utf-8"), ("unicode_escape", "utf-8"), ("rot13", "utf-8"),
        ("undefined", "utf-8"), ("palmos", "utf-8"), ("x" * 5_000, "utf-8"), ("a\x00b", "utf-8"),
    ])
    def test_the_charsets_that_a_mail_may_name(self, charset, codec) -> None:
        assert am._codec(charset) == codec

    def test_a_base64_mail_never_runs_the_charset_of_the_sender(self) -> None:
        """The reviewer's file: an inner mail whose only header names punycode.
        Python decodes its body in that charset, which took 152 s at 512 KB."""
        inner = (b"Content-Type: text/plain; charset=punycode\r\n\r\n\xe9 x-" + b"a" * 524_288)
        for head in (b"", b"\xe9"):
            raw = (b"From: a@contoso.test\r\nSubject: s\r\nMIME-Version: 1.0\r\n"
                   b'Content-Type: multipart/mixed; boundary="B"\r\n\r\n--B\r\n'
                   b"Content-Type: message/rfc822\r\nContent-Transfer-Encoding: base64\r\n"
                   b"\r\n" + head + inner + b"\r\n--B--\r\n")
            _out, took, _peak = _timed(raw)
            assert took < SLOW_S, took

    def test_a_long_body_of_short_lines_costs_little(self) -> None:
        """15 MB of line ends in base64 has few lines, so the cap on the lines
        of the mail does not see them. Their list once cost 460 MB."""
        body = base64.encodebytes(b"ab\n" * 5_000_000)
        out, took, peak = _timed(b"Subject: s\r\nContent-Transfer-Encoding: base64\r\n\r\n" + body)
        assert out.stopped is True and out.text.startswith("Subject: s\n\nab\nab")
        assert peak < 220 * 1024 * 1024, peak
        assert took < SLOW_S, took

    def test_the_lines_of_a_mail_have_a_cap(self) -> None:
        """Each line costs about 60 bytes, so 12 MB of short lines would cost
        about 400 MB."""
        out, took, peak = _timed(b"Subject: s\r\n\r\n" + b"a\n" * 6_000_000)
        assert out.stopped is True
        assert peak < 200 * 1024 * 1024, peak
        assert took < SLOW_S, took

    def test_a_past_deadline_refuses(self) -> None:
        with pytest.raises(at.AttachmentRefused, match="too long"):
            _read(_mail().as_bytes(), seconds=-1.0)

    def test_the_text_has_the_cap_of_each_kind(self, monkeypatch) -> None:
        monkeypatch.setattr(am, "MAX_EXTRACT_CHARS", 500)
        got = _read(_mail(body="word " * 2_000).as_bytes())
        assert got.stopped is True and len(got.text) <= 500

    def test_the_file_names_have_a_cap(self) -> None:
        msg = _mail()
        for n in range(am.MAX_MAIL_FILES + 7):
            msg.add_attachment(b"x", maintype="application", subtype="pdf", filename=f"f{n}.pdf")
        got = _read(msg.as_bytes())
        assert "; and 7 more" in got.text and got.text.count(".pdf") == am.MAX_MAIL_FILES
