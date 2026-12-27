"""No mail of a stranger holds the server (task 6069, R7).

The gateway is one process for every organization. A pattern or a loop that
takes quadratic time on a mail stops all of them. One mail of 20 KB of blank
lines stopped the server 5 s, and one of 200 KB stopped it for minutes.

Three fences:

* :class:`TestTheTime` runs each function that reads the text of a mail, a web
  page or a file against each hostile form of :data:`FORMS`. **A new function
  that reads such a text gets a row in** :data:`READERS`.
* :class:`TestTheSameAnswer` holds each function that task 6069 changed to the
  answer of its old pattern, on thousands of random mails.
* :class:`TestTheLimits` names each input where the answer changed on purpose.
"""

from __future__ import annotations

import ast
import codecs
import email
import encodings
import html
import importlib.util
import pkgutil
import random
import re
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from acb_common import invite, linear_text, setup_markers, studio_knowledge_link
from acb_llm import message_compress
from acb_memory import artifacts
from acb_skills import knowledge_tools, untrusted
from email_ingestion import addresses, body_backfill, mail_policy, sender_auth
from email_ingestion.mail_policy import HEADER_MAX_CHARS
from email_ingestion.persist import TRUNCATION_MARKER
from email_ingestion.providers import base, gmail, imap, outlook
from gateway.kb_index import chunk
from gateway.routes import chat
from gateway.routes.email import quoting, signature
from gateway.routes.email.automation import drafting, engine
from gateway.routes.email.transport import contacts, forward
from ingestion.sources.gmail import normaliser

from tests.unit._linear_time import assert_linear

REPO = Path(__file__).resolve().parents[2]


def _load_narrow_source() -> Any:
    """The module of the email agent, which is in no package."""
    path = REPO / "apps" / "agents" / "agent-email-assistant" / "narrow_source.py"
    spec = importlib.util.spec_from_file_location("task6069_narrow_source", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


narrow_source = _load_narrow_source()


# ── 1. The time ─────────────────────────────────────────────────────────────


def _imap_mail(head: str) -> Callable[[str], object]:
    """The parse of an IMAP mail whose header is *head*, then the form."""
    return lambda s: imap._parse_one_imap_message(
        f"{head}{_one_line(s)}\r\n\r\nx", "1", [], "")


def _one_line(s: str) -> str:
    return " ".join(s.splitlines())


def _with_parts(*heads: str) -> str:
    """A mail with the text "hello", then one part for each header."""
    return ("Subject: x\r\nContent-Type: multipart/mixed; boundary=b\r\n\r\n"
            "--b\r\nContent-Type: text/plain\r\n\r\nhello\r\n"
            + "".join(f"--b\r\n{head}\r\n\r\nx\r\n" for head in heads) + "--b--\r\n")


#: The header of a part that is no text.
_A_FILE = "Content-Type: application/x\r\n"


def _imap_part(head: str) -> Callable[[str], object]:
    """The parse of an IMAP mail with a part whose header is *head*, then the
    form."""
    return lambda s: imap._parse_one_imap_message(
        _with_parts(f"{head}{_one_line(s)}"), "1", [], "")


def _outlook_invite(head: str) -> Callable[[str], object]:
    """The invite of a mail with a part whose header is *head*, then the form."""
    return lambda s: outlook._mail_invite(_with_parts(
        "Content-Type: text/calendar", f"{head}{_one_line(s)}").encode())


def _gmail_part(s: str) -> object:
    return gmail._decode_gmail_part({"headers": [
        {"name": "Content-Type", "value": f"text/plain; {_one_line(s)}"}]}, "YQ")


#: Each function that reads the text of a stranger, with the text as its only
#: argument.
READERS: dict[str, Callable[[str], object]] = {
    # The body of a mail, as text.
    "split_quoted_text": quoting.split_quoted_text,
    "trailing_quote_start": quoting.trailing_quote_start,
    "trailing_quote_start_from": partial(
        quoting.trailing_quote_start, from_block_quotes=True),
    "strip_for_reading": quoting.strip_for_reading,
    "strip_signature": quoting.strip_signature,
    "strip_disclaimer": quoting.strip_disclaimer,
    "signature_block": contacts._signature_block,
    "contact_parts": lambda s: (
        contacts._parse_phones(s[:contacts._SIGNATURE_TAIL_CHARS]),
        contacts._parse_links(s[:contacts._SIGNATURE_TAIL_CHARS]),
        contacts._parse_title_and_org(s[:contacts._SIGNATURE_TAIL_CHARS], "a b")),
    "held_signature": lambda s: signature._held_at("a", s),
    "compress_email_thread": lambda s: message_compress._compress_email_thread(
        s, 1_000, "…"),
    "redact_setup_markers": setup_markers.redact,
    "neutralise": lambda s: untrusted.neutralise(s, "0123456789abcdef"),
    "mail_match_text": chat._normalize_mail,
    # The body of a mail, as HTML.
    "split_quoted_html": quoting.split_quoted_html,
    "html_to_text": signature.html_to_text,
    "stored_html_to_text": body_backfill._html_to_text,
    "looks_html": signature._looks_html,
    "holds_signature": lambda s: signature._holds_signature("<b>Dana</b>", s),
    "mail_match_html": chat._normalize_html,
    "narrow_body": lambda s: narrow_source._body({"body_html": s}),
    "strip_tags": linear_text.strip_tags,
    "unescape": linear_text.unescape,
    "forward_bodies": lambda s: forward.forward_bodies("", None, [], "", s),
    "unsubscribe_link": base.find_unsubscribe_link_in_html,
    "imap_html_body": lambda s: imap._parse_one_imap_message(
        f"Content-Type: text/html\r\n\r\n{s}", "1", [], ""),
}
#: The same for the header of a mail, or a part of it.
HEADER_READERS: dict[str, Callable[[str], object]] = {
    "forward_subject": forward.forward_subject,
    "generalize_subject": engine._generalize_subject,
    "parse_address_list": addresses.parse_address_list,
    "quoted_name": lambda s: addresses.parse_address_list(
        '"' + s.replace('"', "") + '" <a@b.test>'),
    "parse_sender": lambda s: addresses.parse_sender([s]),
    "decode_display_name": addresses.decode_display_name,
    "address_in": lambda s: drafting._address_in("a@b.test", [s]),
    "sender_verdict": lambda s: sender_auth.verdict(s, "a@b.test"),
    "gmail_addresses": normaliser._split_addresses,
    "gmail_name": normaliser._split_name_addr,
    "imap_flags": lambda s: imap._parse_imap_fetch_full(
        [(f"1 (UID 5 {s}".encode(), b"Subject: x\r\n\r\nx")]),
    "reply_to": addresses.reply_addresses,
    "outlook_content_type": _outlook_invite("Content-Type: multipart/mixed; "),
    "outlook_file_name": _outlook_invite("Content-Disposition: attachment; "),
    "gmail_content_type": _gmail_part,
}
READERS |= HEADER_READERS | {
    # A calendar invite.
    "parse_invite": lambda s: invite.parse_invite(
        "BEGIN:VCALENDAR\nMETHOD:REQUEST\nBEGIN:VEVENT\nUID:x\n"
        f"DTSTART:20260101\nDESCRIPTION:{_one_line(s)}\nEND:VEVENT"),
    # A page and a file.
    "file_title_markdown": lambda s: artifacts.title_of("a.md", s.encode(), "document"),
    "file_title_html": lambda s: artifacts.title_of("a.html", s.encode(), "html"),
    "file_text_html": lambda s: artifacts.extract_text("html", s.encode()),
    "page_chunks": lambda s: chunk.chunk_page("Page", s),
    "page_section": lambda s: studio_knowledge_link.extract_section(s, "none"),
    "page_headings": lambda s: knowledge_tools._headings(s.split("\n")),
}

#: The readers of a header that the standard library parses. A limit bounds the
#: work (``mail_policy.HEADER_MAX_CHARS``), so a clock bounds it here.
BOUND_READERS: dict[str, Callable[[str], object]] = {
    "imap_subject": _imap_mail("Subject: "),
    "imap_content_type": _imap_mail("Content-Type: text/plain; "),
    "imap_multipart": _imap_mail("Content-Type: multipart/"),
    "imap_encoding": _imap_mail("Content-Transfer-Encoding: "),
    "imap_message_id": _imap_mail("Message-ID: "),
    "imap_in_reply_to": _imap_mail("In-Reply-To: "),
    "imap_unsubscribe": _imap_mail("List-Unsubscribe: "),
    "imap_file_name": _imap_part("Content-Disposition: attachment; filename="),
    "imap_disposition": _imap_part("Content-Disposition: attachment; "),
    "imap_part_type": _imap_part("Content-Type: multipart/"),
}

#: The pieces that a hostile form repeats. Each one made an old pattern
#: quadratic, or it is a close neighbour of one that did.
HEADER_UNITS = (
    "=?", "=?a?q?", "=?a?q?b?=", '"', "\\", '"\\', "a@b.test,", "a:b@c.test,", ";",
    ":", ",", "a=b;", "a*0=b;", "dkim=pass;", "FLAGS (", "=?punycode?q?a?= ",
    "=?punycode?q?" + "a" * 900 + "?=", "(a)", "a=(a);", "(", "<", "a ", " ",
)
UNITS = (
    # text
    "\n", " ", "\t", " \n", "\r\n", "\xa0", "a", "a\n", "a ", ">\n", "> \n",
    "-", "--\n", "-- ", "_", "__\n", "\u2014\n", "On a wrote:\n", "On a wrote:\n>\n",
    "From: a\n", "From: a\nSent: b\n>\n", "Sent from my ", "regards ", "p ", "1 ",
    "+1 ", "(", "(a", "()", "[", "*", "#", "# a ", "#\n", "| ", "|---", "tel ",
    "https://a ", "<<<SETUP:a", "```\n", "Thanks,\nJo\n1 ",
    # HTML
    "<", "<a", "<a ", "< ", "</", "<>", ">", "<div", "<div ", "<div>", "</div>",
    "<hr", "<hr>", "<div <hr>", "<hr><div ", "<br", "<br ", "<blockquote",
    "class='", "<div class='x' ", "id=", "<div id=appendonsend ", "type=cite ",
    "<title>", "<h1>", "<body>", "&", "&#", "&#9", "&amp;",
)

#: The forms that are not one repeated piece: what comes before the run, the
#: piece of the run, and what comes after it.
SPECIAL = (
    ("# a", " ", "x"),
    ("# a", "#", "x"),
    ("|a\n", " ", "x"),
    ("Thanks,\nJo\np", " ", "\n+91 98765 43210"),
    ("Hi\n--\np", " ", "\n+91 98765 43210"),
    ("Hi <hr>", "<br>", "x"),
    ("<a>", "<", "x"),
    ("Team:", "b@c.test,", ";"),
    ("a@b.test ", "(", ""),
)
#: ``split_quoted_html`` reads the text before a quote, so each needs one.
QUOTE_FORMS = (
    ("", "<", "x<blockquote>"),
    ("", "<hr", "x<blockquote>"),
    ("", "<div <hr>", "x<blockquote>"),
)
HEADER_SPECIAL = (
    ("charset*=punycode''", "a", ""),
    ("filename*=punycode''", "a", ""),
    ("name*=punycode''", "a", ""),
    ("=?punycode?q?", "a", "?="),
)


#: The forms of a group in an address list. A group copies itself for each
#: entry, and the first head hides it in a quote that the library does not see.
GROUP_FORMS = tuple(
    (head, piece, tail)
    for head, tail in (('x@["],g:', '"'), ("g:", ""), ('"g:" <a@b.test>,g:', ";"), ("a:b:", ""))
    for piece in ("@", "a@", "a,", "a)", "a[", "a]", "a>", "<", "a@b.test,", '"a"@', ".@"))


def _form(head: str, piece: str, tail: str, size: int) -> str:
    return head + piece * max(1, (size - len(head) - len(tail)) // len(piece)) + tail


FORMS = (*(("", unit, "x") for unit in UNITS), *SPECIAL)
HEADER_FORMS = (*(("", unit, "") for unit in HEADER_UNITS), *HEADER_SPECIAL)

#: The characters of one form. A cubic function fails on the first size, so it
#: never runs on the second one.
SIZES = (2_000, 32_000)
#: A call under this CPU time is linear enough: the mildest of the old
#: patterns took 240 ms at the second size. Only a slower call meets the ratio
#: of ``assert_linear``, which a busy machine does not move.
FAST_S = 0.06


def assert_reads_in_time(
    read: Callable[[str], object], form: tuple[str, str, str], *,
    sizes: tuple[int, ...] = SIZES, tries: int = 6,
) -> None:
    for size in sizes:
        text = _form(*form, size)
        start = time.process_time()
        read(text)
        if time.process_time() - start > FAST_S:
            assert_linear(lambda k: partial(read, _form(*form, k)), size,
                          attempts=tries, budget_s=5.0)


#: The input of the charset fence.
DECODE_SIZE = 80_000
#: A decode of that size under this CPU time is linear enough. A linear one
#: takes well under 1 ms, and a quadratic one takes seconds (512 KB of
#: ``charset=punycode`` took 152 s). A copy of the text on each byte, the
#: mildest quadratic, takes about 75 ms.
DECODE_FAST_S = 0.01


def assert_decodes_in_time(codec: str | None, piece: bytes, *, size: int = DECODE_SIZE,
                           decode: Callable[[bytes, str | None], object] = linear_text.decode) -> None:
    """Fail when ``decode`` grows faster than linearly on ``piece * k``.

    Most codecs decode 80 KB in under a millisecond, and a ratio of two such
    times is noise (task 6125: 0.27 ms against 0.06 ms, ratio 4.3, bound 2). So
    the fence gates on CPU time, as :func:`assert_reads_in_time` does. A call
    under ``DECODE_FAST_S`` passes. A slower one meets the ratio of
    ``assert_linear``, with its bound of 2 unchanged. The best of three calls
    decides the gate, so one pause of the scheduler cannot send a fast codec to
    the ratio."""
    decode(piece, codec)  # Warm up: a lazy import of the codec is not the work.
    data = piece * size
    best = float("inf")
    for _ in range(3):
        start = time.process_time()
        decode(data, codec)
        best = min(best, time.process_time() - start)
    if best > DECODE_FAST_S:
        assert_linear(lambda k: partial(decode, piece * k, codec), size, attempts=30, budget_s=2.0)


#: Each codec of Python that the charset of a mail can name.
CODECS = sorted({m.name for m in pkgutil.iter_modules(encodings.__path__)} - {"aliases"})
#: A name that is no charset.
NO_CHARSET = ("unknown-8bit", "x-mac-roman", "a\x00b", "\u00e9", "a" * 100_000, "", None)


class TestTheTime:
    @pytest.mark.parametrize("name", list(READERS))
    def test_no_hostile_text_takes_more_than_linear_time(self, name: str) -> None:
        for form in (*FORMS, *(HEADER_FORMS if name in HEADER_READERS else ()),
                     *(QUOTE_FORMS if name == "split_quoted_html" else ())):
            try:
                assert_reads_in_time(READERS[name], form)
            except AssertionError as exc:
                pytest.fail(f"{name} on {form!r}: {exc}")

    @pytest.mark.parametrize("name", list(BOUND_READERS))
    def test_no_hostile_header_takes_long(self, name: str) -> None:
        """Each takes under 0.5 s, and a busy machine gets 2 s. A ``Subject``
        of 1 MB took 23 s."""
        for form in HEADER_FORMS:
            text = _form(*form, 200_000)
            start = time.process_time()
            BOUND_READERS[name](text)
            assert time.process_time() - start < 2, form

    @pytest.mark.parametrize("size", [
        addresses.GROUP_MAX_MARKS - 20, addresses.GROUP_MAX_MARKS * 2 - 20,
        addresses.REPLY_MAX_CHARS, addresses.LIST_MAX_CHARS])
    @pytest.mark.parametrize("name", ["parse_address_list", "reply_to"])
    def test_no_address_list_takes_long(self, name: str, size: int) -> None:
        """Each takes under 0.5 s, and a busy machine gets 2 s. A group of
        99,000 characters took 11 s, and one of 199,000 took 48 s."""
        over = size > addresses.GROUP_MAX_MARKS * 2  # the others are in FORMS
        for form in (*(HEADER_FORMS if over else ()), *GROUP_FORMS):
            text = _form(*form, size)
            start = time.process_time()
            READERS[name](text)
            assert time.process_time() - start < 2, form

    @pytest.mark.parametrize("head", [
        "Content-Type: multipart/{a}", "Content-Type: application/x; x={i}; {a}",
        _A_FILE + "Content-Transfer-Encoding: {i}{a}",
        _A_FILE + "Content-Disposition: attachment; x={i}; {a}",
        _A_FILE + "Content-Disposition: attachment; x={i}; {b}",
        # Under 500 characters, so no limit of one header stops it.
        _A_FILE + "Content-Disposition: attachment; x={i}; {c}\r\n"
        "Content-Transfer-Encoding: {i}{c}\r\nContent-ID: <{i}{c}",
    ], ids=["multipart", "type", "encoding", "comments", "parameters", "short"])
    def test_no_mail_of_many_parts_takes_long(self, head: str) -> None:
        """One such part took 0.6 s, so a mail of 10 MB took half an hour. The
        mail keeps its text."""
        raw = _with_parts(*(
            head.format(i=i, a="(a)" * 960, b=";" * 4_800, c="(\u00e9" * 235)
            for i in range(1_500)))
        start = time.process_time()
        mail = imap._parse_one_imap_message(raw, "1", [], "")
        assert time.process_time() - start < 8  # 1 s, and a busy machine gets 8 s
        assert mail is not None and mail.body_text == "hello"

    @pytest.mark.parametrize(("raw", "parts"), [
        (_with_parts().replace("--b--", "--b\r\n\r\n" * 300_000), 1_000),
        ("".join(f"Content-Type: multipart/mixed; boundary=b{i}\r\n"
                 "Content-Disposition: attachment\r\nContent-Transfer-Encoding: base64\r\n"
                 f"\r\n--b{i}\r\n" for i in range(3_000)), 200),
        ("Subject: x\r\n" + "a:b\r\n" * 200_000 + "\r\nhello", 1),
    ], ids=["many-parts", "deep-parts", "many-headers"])
    def test_no_mail_of_many_pieces_takes_long(self, raw: str, parts: int) -> None:
        start = time.process_time()
        mail = imap._parse_one_imap_message(raw, "1", [], "")
        assert time.process_time() - start < 8
        assert mail is not None
        assert mail.body_text.strip() == ("hello" if "hello" in raw else "")
        read = list(mail_policy.parse_mail(raw).walk())
        assert len(read) == parts
        assert max(len(part) for part in read) <= 1_000  # its headers

    def test_a_parse_that_takes_too_long_keeps_the_text(self, monkeypatch) -> None:
        monkeypatch.setattr(mail_policy, "PARSE_MAX_S", -1)
        raw = _with_parts(*[_A_FILE + "Content-Disposition: attachment; filename=a"] * 2_000)
        for start in range(60):  # the parse stops at another place of a part
            mail = imap._parse_one_imap_message("X" * start + raw, "1", [], "")
            assert mail is not None and mail.body_text == "hello"
            assert 0 < len(mail.attachments) < 500
        mail = imap._parse_one_imap_message("Subject: x\r\n\r\n" + "hello\n" * 9_000, "1", [], "")
        assert mail is not None and 5_000 < len(mail.body_text) < 50_000

    def test_no_charset_takes_more_than_linear_time(self) -> None:
        """512 KB of ``charset=punycode`` took 152 s."""
        for codec in [*CODECS, *NO_CHARSET]:
            for piece in (b"a", b"a-", b"-", b"\xff", b"\x81", b"+", b"\\", b"~{", b"xn--a."):
                try:
                    assert_decodes_in_time(codec, piece)
                except AssertionError as exc:
                    pytest.fail(f"{str(codec)[:40]!r} on {piece!r}: {exc}")

    def test_no_mail_decodes_with_the_charset_that_it_names(self) -> None:
        """Only :func:`acb_common.linear_text.decode` takes the name of a
        charset from a mail. ``bytes.decode`` takes a constant one."""
        found = [
            f"{path.name}:{node.lineno}"
            for path in (REPO / "apps/services/email_ingestion").rglob("*.py")
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("decode", "get_content")
            for arg in [*node.args, *(k.value for k in node.keywords)]
            if not isinstance(arg, ast.Constant)]
        assert not found

    def test_the_charset_fence_fails_on_a_quadratic_decode(self) -> None:
        """The fence itself (R7, task 6125). A quadratic decode must fail on the
        input that a hostile mail sends, and a linear one must pass."""
        def quadratic(data: bytes, charset: str | None) -> object:
            out = b""
            for i in range(len(data)):  # a copy of the whole text on each byte
                out = out + data[i:i + 1]
            return out.decode("latin-1")

        with pytest.raises(AssertionError, match="not linear"):
            assert_decodes_in_time("latin-1", b"a", decode=quadratic)
        for _ in range(100):  # a fast linear decode must never fail the fence
            assert_decodes_in_time("iso8859_1", b"xn--a.")

    def test_many_quotes_in_one_body(self) -> None:
        """The slice of the lines for each "On ... wrote:" shows only on a
        long body."""
        assert_linear(lambda k: partial(
            quoting.trailing_quote_start, "On a wrote:\n>\n" * k + "x"), 32_000)

    def test_the_fence_fails_on_a_quadratic_pattern(self) -> None:
        """The fence itself. It must see the mildest pattern of the task."""
        with pytest.raises(AssertionError):
            assert_reads_in_time(re.compile(r"<[^>]*>").findall, ("", "<", ""),
                                 sizes=(16_000,), tries=1)
        with pytest.raises(AssertionError):  # cubic: it stops at the small size
            assert_reads_in_time(re.compile(r"^# (.+?)\s*#*\s*$").match,
                                 ("# a", " ", "x"), sizes=(600,), tries=1)


# ── 2. The same answer ──────────────────────────────────────────────────────


def _random(pieces: list[str], count: int, longest: int, seed: int = 6069) -> Any:
    rng = random.Random(seed)
    for _ in range(count):
        yield "".join(rng.choices(pieces, k=rng.randint(0, longest)))


def _old_split_quoted_html(raw: str) -> tuple[str, str]:
    boundary = (
        re.compile(r"<div[^>]*\bid=[\"']?appendonsend\b", re.IGNORECASE),
        re.compile(r"<div[^>]*\bid=[\"']?divRplyFwdMsg\b", re.IGNORECASE),
        re.compile(r"<div[^>]*\bclass=[\"'][^\"']*gmail_quote", re.IGNORECASE),
        re.compile(r"<div[^>]*\bclass=[\"'][^\"']*moz-cite-prefix", re.IGNORECASE),
        re.compile(r"<blockquote[^>]*\btype=[\"']?cite", re.IGNORECASE),
        re.compile(r"<blockquote\b", re.IGNORECASE),
    )
    hr_before = re.compile(
        r"<hr\b[^>]*>(?:\s|<br\s*/?>|<div[^>]*>|</div>)*$", re.IGNORECASE)
    if not (raw or "").strip():
        return raw, ""
    cut = -1
    for rx in boundary:
        m = rx.search(raw)
        if m:
            cut = m.start()
            break
    if cut <= 0:
        return raw, ""
    head = raw[:cut]
    hr = hr_before.search(head)
    if hr:
        cut = hr.start()
        head = raw[:cut]
    if not re.sub(r"<[^>]*>", "", head).replace("&nbsp;", " ").strip() \
            and "<img" not in head.lower():
        return raw, ""
    return head, raw[cut:]


def _old_split_quoted_text(text: str) -> tuple[str, str]:
    lines = (text or "").split("\n")
    idx = -1
    for i in range(len(lines)):
        line = lines[i]
        if not any(rx.match(line) for rx in quoting._TEXT_BOUNDARY):
            continue
        if quoting._FROM_LINE.match(line):
            ahead = "\n" + "\n".join(lines[i:i + 5])
            if not quoting._HEADER_AHEAD.search(ahead):
                continue
        idx = i
        break
    if idx < 1:
        return text, ""
    main = "\n".join(lines[:idx]).rstrip()
    if not main.strip():
        return text, ""
    quoted = "\n".join(lines[idx:]).strip()
    return (main, quoted) if quoted else (text, "")


def _old_trailing_quote_start(text: str, *, from_block_quotes: bool = False) -> int:
    lines = text.split("\n")
    run = quoting._trailing_run(lines)
    start = run
    for i in range(run):
        line = lines[i]
        if quoting._QUOTED_LINE.match(line):
            continue
        if any(rx.match(line) for rx in quoting._TO_THE_END):
            start = i
            break
        if quoting._WROTE_LINE.match(line):
            ahead = next((x for x in lines[i + 1:] if x.strip()), "")
            if not quoting._QUOTED_LINE.match(ahead):
                start = i
                break
        if (from_block_quotes or run == len(lines)) and quoting._from_header(lines, i):
            start = i
            break
    if start >= len(lines):
        return len(text)
    return sum(len(x) + 1 for x in lines[:start])


_OLD_POSTSCRIPT = re.compile(r"^\s*p\.?\s*p?\.?\s*s\b", re.IGNORECASE)


def _old_signature_like(tail: list[str]) -> bool:
    return (bool(tail) and len(tail) <= quoting._SIG_MAX_LINES
            and all(len(t.strip()) <= quoting._SIG_LINE_MAX_CHARS for t in tail)
            and not any(quoting._LIST_ITEM.match(t) or _OLD_POSTSCRIPT.match(t)
                        or t.strip().endswith("?") for t in tail)
            and any(quoting._CONTACT_LINE.search(t) for t in tail))


def _old_strip_signature(text: str) -> str:
    lines = (text or "").rstrip().split("\n")
    content = [i for i, line in enumerate(lines) if line.strip()]
    one_dash_line = sum(1 for line in lines if quoting._SIG_DASHES.match(line)) == 1
    for i in content[1:]:
        after = [lines[j] for j in content if j > i]
        if quoting._MOBILE_FOOTER.match(lines[i]) and len(after) <= 2:
            return quoting._keep(text, "\n".join(lines[:i]).rstrip())
        if one_dash_line and quoting._SIG_DASHES.match(lines[i]) and after \
                and len(after) <= quoting._SIG_MAX_LINES \
                and all(len(t.strip()) <= quoting._SIG_LINE_MAX_CHARS for t in after) \
                and not any(quoting._LIST_ITEM.match(t) or _OLD_POSTSCRIPT.match(t)
                            for t in after):
            return quoting._keep(text, "\n".join(lines[:i]).rstrip())
    for i in reversed(content[-quoting._SIG_MAX_LINES - 2:]):
        if i == content[0] or not quoting._SIGN_OFF.match(lines[i]):
            continue
        name = next((j for j in content if j > i), None)
        if name is None or not quoting._name_like(lines[name]):
            return text
        tail = [lines[j] for j in content if j > name]
        if _old_signature_like(tail):
            return quoting._keep(text, "\n".join(lines[:name + 1]).rstrip())
        return text
    return text


def _old_signature_block(body: str) -> str:
    separator = re.compile(r"^\s*(--\s*|__+|—+|-{2,})\s*$", re.MULTILINE)
    banner = re.compile(
        r"^\s*(?:>|On .{0,80}wrote:|-{2,}\s*Original Message|From:\s|Sent from my)",
        re.IGNORECASE | re.MULTILINE)
    if not body:
        return ""
    quote = banner.search(body)
    own = (body[: quote.start()] if quote else body).rstrip()
    if not own:
        return ""
    seps = list(separator.finditer(own))
    if seps:
        block = own[seps[-1].end():]
        if block.strip():
            return block[:contacts._SIGNATURE_TAIL_CHARS]
    return own[-contacts._SIGNATURE_TAIL_CHARS:]


def _old_html_to_text(s: str) -> str:
    s = re.sub(r"(?i)<\s*br\s*/?>", "\n", s or "")
    s = re.sub(r"(?i)</\s*(p|div|tr|li|h[1-6]|table)\s*>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t]+\n", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def _old_sender_auth_clean(results: str) -> str | None:
    text = re.sub(r'"(?:[^"\\]|\\.)*"', " q ", results[:sender_auth.HEADER_MAX])
    if '"' in text:
        return None
    text = re.sub(r"\\.", "", text)
    for _ in range(50):
        cut = sender_auth._COMMENT.sub(" ", text)
        if cut == text:
            break
        text = cut
    return None if "(" in text or ")" in text else text


def _old_redact(text: str) -> str:
    def _one(m: re.Match[str]) -> str:
        return setup_markers.REPLACEMENT.format(
            service=m.group(1) or "?", key=m.group(2) or "?")

    return setup_markers.OPEN_MARKER_RE.sub(_one, setup_markers.MARKER_RE.sub(_one, text))


def _old_generalize_subject(s: str) -> str:
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"(?:#\d+|\b\d+\b)", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _old_title(body: str, kind: str) -> str:
    """The title of ``a.<kind>``, with the old patterns."""
    flags = re.IGNORECASE | re.DOTALL
    if kind == "md":
        m = re.search(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", body, re.MULTILINE)
        found = m.group(1) if m else ""
    else:
        m = (re.search(r"<title[^>]*>(.*?)</title>", body, flags)
             or re.search(r"<h1[^>]*>(.*?)</h1>", body, flags))
        found = re.sub(r"<[^>]+>", "", m.group(1)) if m else ""
    return re.sub(r"\s+", " ", found).strip() or "a"


def _old_angles(value: str) -> str | None:
    m = re.search(r"<([^>]+)>", value)
    return m.group(1) if m else None


#: The pattern of a page heading whose trailing ``#`` was a part of it.
_OLD_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")


def _compress_thread(s: str) -> object:
    return message_compress._compress_email_thread(s, 60, "…")


_OLD_BOUNDARY = re.compile(
    message_compress._EMAIL_BOUNDARY_RE.pattern.replace(r"[^\S\n]*>", r"\s*>"), re.MULTILINE)


def _old_compress_thread(s: str) -> object:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(message_compress, "_EMAIL_BOUNDARY_RE", _OLD_BOUNDARY)
        return _compress_thread(s)


_HTML = ["<div ", "<DIV>", "<div", "<div id=appendonsend>", ' id="divRplyFwdMsg"',
         "<div class='gmail_quote'>", ' class="a gmail_quote b"', " class='a>b gmail_quote'",
         " class='moz-cite-prefix'", "<blockquote", "<blockquotes", " type=cite", " type='cite'",
         "<hr>", "<hr", "<hr ", "<br>", "<br />", "<br", "</div>", ">", "<", "<>", "\n", " ",
         "\t", "text", "&nbsp;", "&amp;", "&#65;", "&#0065;", "&#1114112;", "<img>", "<p>",
         "</p>", "</ li >", "'", '"', "id=appendonsend"]
_TEXT = ["On Mon Ana wrote:\n", " On x wrote:\n", "> q\n", ">", "From: a\n", "Sent: b\n",
         "-----Original Message-----\n", "---- Forwarded message ----\n", "_____\n", "hello\n",
         "hello ", "\n", " \n", "\t", "\r\n", "Thanks,\n", "Best regards\n", "Jo Doe\n",
         "+91 98765 43210\n", "--\n", "-- \n", "--", "---\n", "__\n", "—\n", "-", "\xa0",
         "Sent from my iPhone\n", "P.S. call me\n", "p  s\n", "p. p. s x\n", "- item\n",
         "a | b\n", " | \n", "|\n", "| x", "www.x.test\n", "1. x\n", "what?\n", "Desk 4"]
_HEADER = ['"', "\\", '\\"', "a", " ", "(", ")", "((", ";", "=", "dkim=pass", "header.d=b.test",
           "<", ">", "<>", "a@b.test", ",", "\n", "#12", "12", "Re: ", "x1", "<a@b.test>"]
_MARKDOWN = ["#", "##", "# ", "## ", " ", "  ", "\t", "a", "Title", "\n", "a#", "|", "---",
             ":--", "--:", "| ", "-", "\r\n", "\xa0", "#\n"]
#: The pieces of one line of a page.
_LINE = [p for p in _MARKDOWN if "\n" not in p]
_MARKERS = ["<<<SETUP:", "github", ":", "KEY=v", ">>>", ">", ">>", "\n", " ", "<", "\r\n", "a_1"]

#: ``(the new function, the old one, the pieces, the longest mail in pieces)``.
PAIRS: dict[str, tuple[Callable[[str], object], Callable[[str], object], list[str], int]] = {
    "split_quoted_html": (quoting.split_quoted_html, _old_split_quoted_html, _HTML, 10),
    "split_quoted_text": (quoting.split_quoted_text, _old_split_quoted_text, _TEXT, 10),
    "trailing_quote_start": (
        quoting.trailing_quote_start, _old_trailing_quote_start, _TEXT, 10),
    "trailing_quote_start_from": (
        partial(quoting.trailing_quote_start, from_block_quotes=True),
        partial(_old_trailing_quote_start, from_block_quotes=True), _TEXT, 10),
    "strip_signature": (quoting.strip_signature, _old_strip_signature, _TEXT, 18),
    "signature_like": (
        lambda s: quoting._signature_like([x for x in s.split("\n") if x.strip()]),
        lambda s: _old_signature_like([x for x in s.split("\n") if x.strip()]), _TEXT, 8),
    "postscript": (
        lambda s: bool(quoting._POSTSCRIPT.match(s)),
        lambda s: bool(_OLD_POSTSCRIPT.match(s)), ["p", "P", ".", " ", "s", "\t", "x"], 7),
    "signature_block": (contacts._signature_block, _old_signature_block, _TEXT, 10),
    "html_to_text": (signature.html_to_text, _old_html_to_text, _HTML, 12),
    "looks_html": (
        signature._looks_html,
        lambda s: bool(re.search(r"<[a-zA-Z!/][^>]*>", s)), _HTML, 6),
    "strip_tags": (
        partial(linear_text.strip_tags, by=" "),
        lambda s: re.sub(r"<[^>]+>", " ", s), _HTML, 8),
    "unescape": (linear_text.unescape, html.unescape,
                 ["&#", "0", "65", "999", "99999999", ";", "x41", "&amp", "&", "a"], 8),
    "tag_name": (
        lambda s: (m := chat._TAG_NAME_RE.match(s)) and m.groups(),
        lambda s: (m := re.match(r"<\s*(/)?\s*([a-zA-Z][a-zA-Z0-9]*)", s)) and m.groups(),
        ["<", "/", " ", "\n", "a", "p1", "!", ">"], 7),
    "generalize_subject": (
        engine._generalize_subject, _old_generalize_subject, _HEADER, 12),
    "address_in": (
        lambda s: drafting._address_in("a@b.test", [s]),
        lambda s: ((m.group(1).strip() if (m := re.search(r"<([^>]*)>", s.strip().lower()))
                    else s.strip().lower()) == "a@b.test"), _HEADER, 6),
    "sender_auth": (sender_auth._clean, _old_sender_auth_clean, _HEADER, 12),
    "gmail_angles": (normaliser._in_angles, _old_angles, _HEADER, 8),
    "imap_flags": (
        lambda s: imap._parse_imap_fetch_full(
            [(b"UID 5 " + s.encode(), b"Subject: x\r\n\r\nx")])[0].labels,
        lambda s: m.group(1).split() if (
            m := re.search(r"FLAGS\s+\(([^)]*)\)", "UID 5 " + s)) else [],
        ["FLAGS (", "FLAGS ", "(", ")", "\\Seen", " ", "BODY[]"], 8),
    "title_markdown": (
        # The one difference: TestTheLimits.test_a_heading_of_hash_marks_only.
        lambda s: artifacts.title_of("a.md", s.encode(), "document").strip("# ") or "a",
        lambda s: _old_title(s, "md").strip("# ") or "a", _MARKDOWN, 10),
    "title_html": (
        lambda s: artifacts.title_of("a.html", s.encode(), "html"),
        partial(_old_title, kind="html"),
        [*_HTML, "<title>", "<TITLE", "</title>", "</Title>", "<h1>", "<h1 ", "</h1>"] * 2, 10),
    "redact": (setup_markers.redact, _old_redact, _MARKERS, 12),
    "table_rule": (
        lambda s: bool(chunk._TABLE_SEP.match(s)),
        lambda s: bool(re.match(
            r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$", s)),
        ["|", " ", "---", ":", "-", "\t", "a"], 10),
    "page_heading": (
        lambda s: (m := chunk._HEADING.match(s)) and chunk._heading_text(m.group(2)),
        lambda s: (m := re.match(
            r"^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$", s)) and m.group(2).strip(),
        _LINE, 8),
    "page_section": (
        lambda s: studio_knowledge_link.extract_section(s, "a"),
        lambda s: s if (m := _OLD_HEADING.match(s)) and m.group(2).split() == ["a"] else None,
        [*_LINE, "# a"], 6),
    "page_headings": (
        lambda s: knowledge_tools._headings([s]),
        lambda s: [(0, len(m.group(1)), [knowledge_tools._line(m.group(2))])] if (
            m := _OLD_HEADING.match(s)) else [], _LINE, 8),
    "compress_thread": (_compress_thread, _old_compress_thread, _TEXT, 10),
}


class TestTheSameAnswer:
    @pytest.mark.parametrize("name", list(PAIRS))
    def test_on_3000_random_mails(self, name: str) -> None:
        new, old, pieces, longest = PAIRS[name]
        answers = set()
        for text in _random(pieces, 3_000, longest):
            want = old(text)
            assert new(text) == want, repr(text)
            answers.add(repr(want))
        assert len(answers) > 1, "each mail gave one answer, so the test proves nothing"

    def test_each_real_charset_decodes_as_before(self) -> None:
        rng = random.Random(6069)
        for charset in sorted(linear_text.CHARSETS):
            assert codecs.lookup(charset).name == charset
            for _ in range(40):
                data = rng.randbytes(rng.randint(0, 60))
                assert linear_text.decode(data, charset) == data.decode(charset, "replace")
        for name in ("US-ASCII", "ISO-8859-1", "latin1", "Windows-1252", "UTF8", "GB2312",
                     "ks_c_5601-1987", "Shift-JIS", "iso-2022-jp", "koi8-r", "cp65001"):
            assert codecs.lookup(name).name in linear_text.CHARSETS, name

    def test_the_codecs_that_are_no_charset_of_a_mail(self) -> None:
        """A new codec of Python fails here. Is it a charset of mail?"""
        names = set()
        for codec in CODECS:
            try:
                names.add(codecs.lookup(codec).name)
            except LookupError:  # a codec of Windows only
                continue
        assert names - linear_text.CHARSETS - {"mbcs", "oem"} == {
            "base64", "bz2", "hex", "quopri", "rot-13", "uu", "zlib",  # bytes
            "idna", "punycode", "raw-unicode-escape", "undefined", "unicode-escape",
            "charmap", "palmos",
            "cp037", "cp1006", "cp1026", "cp1140", "cp273", "cp424", "cp500", "cp875",
        }
        for codec in (*NO_CHARSET, "idna", "punycode", "undefined", "base64", "rot13"):
            assert linear_text.decode("Grüße".encode() + b"\xff", codec) == "Grüße\ufffd"

    def test_a_plain_reply(self) -> None:
        raw = "<p>Yes.</p><hr><div></div><div id=appendonsend></div><div>Old</div>"
        assert quoting.split_quoted_html(raw) == (
            "<p>Yes.</p>", "<hr><div></div><div id=appendonsend></div><div>Old</div>")
        assert contacts._signature_block("Hi\n--\n\n  Dana\n\n> old") == "\n  Dana"

    def test_the_title_of_a_markdown_file(self) -> None:
        for body, title in {
            "# Plan": "Plan", "# Plan ##": "Plan", "#  Plan # 2 #  ": "Plan # 2",
            "text\n## Two\r\n": "Two", "#No\n# Yes": "Yes", "": "a", "# C#": "C",
        }.items():
            assert artifacts.title_of("a.md", body.encode(), "document") == title, body


_MIME_FROM = "From: Ravi K <ravi@acme.test>"


class TestTheHeadersOfAForward:
    """``email-insights-vendor-of-a-forward`` (WS-MIQ MIQ-9p, D-EM-80)."""

    A, B = "ravi@acme.test", "bill@brown.test"

    @pytest.mark.parametrize(("body", "want"), [
        # Gmail, Outlook, Apple, a bold header, a reply of each of them.
        ("FYI\n---------- Forwarded message ---------\n" + _MIME_FROM + "\nDate: Mon\n", {A}),
        ("Pl pay\r\n\r\nFrom: Ravi K <Ravi@ACME.test>\r\nSent: Mon\r\nTo: x", {A}),
        ("Begin forwarded message:\n\n> From: Ravi <ravi@acme.test>\n> Subject: x", {A}),
        ("*From:* Ravi <ravi@acme.test>\n*Sent:* Monday", {A}),
        ("From: ravi@acme.test [mailto:ravi@acme.test]\nSent: Mon", {A}),
        ("From: 'Ravi' via Accounts\n<ravi@acme.test>\nSent: Mon", {A}),
        ("From:Ravi<ravi@acme.test>\n\nTo: x\n", {A}),
        ("On Mon, 5 Jan 2026 at 10:00, Ravi <ravi@acme.test> wrote:\n> hi", {A}),
        ("On Mon, 5 Jan 2026 at 10:00, Ravi K <\nravi@acme.test> wrote:\n> hi", {A}),
        ("> On Mon, 5 Jan 2026,\n> at 10:00, Ravi K\n> <ravi@acme.test> wrote:", {A}),
        # Each header counts, also one inside another.
        (_MIME_FROM + "\nSent: a\n\n> From: Bill <bill@brown.test>\n> Date: b", {A, B}),
        ("From: Ravi <ravi@acme.test> on behalf of bill@brown.test\nSent: a", {A, B}),
        # A header with no address hides a writer, so nothing is known.
        ("From: Ravi K\nSent: Mon\nTo: x@own.test", None),
        (_MIME_FROM + "\nSent: a\n\nFrom: Bill Brown\nSent: b", None),
        ("On Mon, Ravi K wrote:\n> hi", None),
        # No header.
        ("From: the team at acme, thank you.\nWe hope to see you.", set()),
        ("As he wrote:\nall is well", set()),
        ("Von: Ravi <ravi@acme.test>\nGesendet: Montag", set()),
        ("Invoice INV-1 of ravi@acme.test for INR 5,000", set()),
        ("", set()),
        # Past the limit, and an address that the limit cuts.
        ("x" * 8_000 + "\n" + _MIME_FROM + "\nSent: a", set()),
        ("Subject: a\n" + "x" * 7_960 + "\nFrom: Ravi K <ravi@acme.test.example>\nSent: a", set()),
    ])
    def test_the_table_of_the_headers(self, body: str, want: set[str] | None) -> None:
        assert quoting.quoted_senders(body) == want

    def test_random_text_never_raises(self) -> None:
        pieces = ["From:", "From: ", "On ", " wrote:", "\n", "\r\n", "> ", "*", "a@b.test", "@", "<",
                  ">", "Sent: x", "To:", " ", "\u00a0", "\x00", "\ud800", "b", "c@d.e.test"]
        answers = {quoting.quoted_senders(t) for t in _random(pieces, 5_000, 14)}
        assert len(answers) > 4 and None in answers

    @pytest.mark.parametrize("piece", [
        "a", "a@", "a.", "@a.", "From: ", "From: \n", "From: a@b.test\nTo: x\n", "On \n", "wrote:\n",
        "On a wrote:\n", "* ", "> ", "\n", " "])
    def test_500000_characters_read_in_time(self, piece: str) -> None:
        body = piece * (500_000 // len(piece))
        start = time.process_time()
        for _ in range(20):
            quoting.quoted_senders(body)
        assert time.process_time() - start < 2  # 0.3 s, and a busy machine gets 2 s


# ── 3. The limits ───────────────────────────────────────────────────────────


#: A file name of 255 letters that a customer in India can give a file.
_LONG_NAME = "\u0915\u094d\u0937\u093f" * 63 + "\u0915.pdf"


def _rfc2231(name: str, letters: int = 60) -> str:
    """``filename*0*=...; filename*1*=...``, as a mail program writes it."""
    encoded = quote(name)
    pieces = [encoded[i:i + letters] for i in range(0, len(encoded), letters)]
    return ";\r\n ".join(
        f"filename*{i}*=" + ("utf-8\'\'" if i == 0 else "") + piece
        for i, piece in enumerate(pieces))


class TestNoHeaderLosesAMail:
    """The sync reads a mail once. A mail that does not parse is lost, and the
    member never knows."""

    def _parsed(self, raw: str) -> Any:
        mail = imap._parse_one_imap_message(raw, "1", [], "")
        assert mail is not None, raw
        return mail

    def test_a_long_file_name_is_whole(self) -> None:
        for head in (_rfc2231(_LONG_NAME), _rfc2231(_LONG_NAME, 24)):
            [file] = self._parsed(_with_parts(
                f"Content-Disposition: attachment;\r\n {head}")).attachments
            assert file.filename == _LONG_NAME
        [file] = self._parsed(_with_parts(
            "Content-Disposition: attachment; " + _rfc2231(_LONG_NAME * 3))).attachments
        assert file.filename.startswith(_LONG_NAME)  # cut, at a whole parameter

    @pytest.mark.parametrize("head", [
        "Content-Disposition: attachment; " + _rfc2231(_LONG_NAME[:20], 24),
        "Content-Type: application/pdf; " + _rfc2231(_LONG_NAME[:20], 24).replace(
            "filename", "name"),
        "Content-Type: text/plain; charset*0*=utf-8\'\'ut; charset*1*=f-8; charset*=x; format=x",
        "Content-Type: multipart/mixed; boundary*=utf-8\'\'c; boundary*0=c; a*1=b",
        "Content-Disposition: attachment\r\nContent-Type: application/x; "
        "name*0*=idna\'\'a; x=" + "a" * 60,
        "Content-Disposition: attachment\r\nContent-Type: application/x; "
        "name**=a; name*0=b; x=" + "a" * 60,
    ], ids=["file-name", "type-name", "charset", "boundary", "codec", "order"])
    @pytest.mark.parametrize("by", ["this code", "the sender"])
    def test_a_cut_at_each_point_keeps_the_mail(self, monkeypatch, head, by) -> None:
        monkeypatch.setattr(mail_policy, "SHORT_HEADER_CHARS", 40)
        for cut in range(41, len(head) + 1):
            raw = _with_parts(head[:cut] if by == "the sender" else head)
            if by == "this code":
                monkeypatch.setattr(mail_policy, "HEADER_MAX_CHARS", cut)
            mail = self._parsed(raw)
            assert mail.body_text in ("hello", "x"), head[:cut]
            assert mail.attachments or not head.startswith("Content-Disposition"), head[:cut]
            outlook._mail_invite(raw.encode())
            gmail._decode_gmail_part({"headers": [
                {"name": "Content-Type", "value": head[:cut].partition(": ")[2]}]}, "YQ")

    @pytest.mark.parametrize("name", [
        "Content-Type", "Content-Disposition", "Content-Transfer-Encoding", "Subject",
        "Message-ID", "In-Reply-To", "List-Unsubscribe", "From", "To", "Reply-To"])
    def test_a_random_header_keeps_the_mail(self, name: str) -> None:
        pieces = ["attachment", "text/plain", "multipart/", "filename", "charset", "name",
                  "boundary", "*", "*0", "*0*", "*1*", "=", ";", "; ", '"', "(", ")", "<", ">",
                  "@", "\'\'", "utf-8\'\'", "idna\'\'", "punycode\'\'", "%E0", "%", "a", " ", "[",
                  "=?idna?q?a?=", "=?x?b?", "\\", ",", ":", "\r\n ", "\u00e9", "\x00", "(" * 300,
                  "a=b;" * 150]
        for value in _random(pieces, 600, 9):
            mail = self._parsed(f"{name}: {value}\r\n\r\nhello")
            assert mail.body_text or mail.body_html or "multipart" in value.lower() or (
                name == "Content-Transfer-Encoding"), value
            self._parsed(_with_parts(f"{name}: {value}"))

    def test_the_log_names_the_header_once(self, caplog) -> None:
        mail = self._parsed(_with_parts(*(
            f"{_A_FILE}Content-Disposition: attachment; a{i}=" + "(" * 4_000 for i in range(3))))
        assert len(mail.attachments) == 3 and mail.body_text == "hello"
        [line] = [r.message for r in caplog.records if "header of a mail" in r.message]
        assert "content-disposition" in line and "(((" not in line

    def test_a_cut_link_is_no_link(self) -> None:
        long = "<https://a.test/" + "x" * mail_policy.HEADER_MAX_CHARS + ">"
        assert self._parsed(f"List-Unsubscribe: {long}\r\n\r\nx").unsubscribe_link is None
        assert self._parsed(
            "List-Unsubscribe: <https://a.test/x>\r\n\r\nx").unsubscribe_link == "https://a.test/x"

    def test_a_normal_mail_parses_as_the_library_parses_it(self) -> None:
        heads = [
            "Content-Type: text/plain; charset=utf-8", "Content-Type: text/html",
            "Content-Type: multipart/alternative; boundary=c\r\n\r\n--c\r\n\r\nin\r\n--c--",
            "Content-Type: message/rfc822\r\n\r\nSubject: in",
            "Content-Transfer-Encoding: base64", "Content-Transfer-Encoding: 8bit",
            'Content-Disposition: attachment; filename="a b.pdf"',
            "Content-Disposition: attachment;\r\n " + _rfc2231(_LONG_NAME),
            'Content-Disposition: attachment; filename="=?utf-8?b?4KSV?= (1).pdf"',
            "Content-Disposition: inline; filename=x.png", "X-Other: 1", "",
        ]
        rng = random.Random(6069)
        for _ in range(40):
            raw = _with_parts(*(
                "\r\n".join(filter(None, rng.sample(heads, 2)))
                for _ in range(rng.randint(0, 4))))
            old = email.message_from_string(raw, policy=email.policy.default)
            new = mail_policy.parse_mail(raw)
            assert new.as_string() == old.as_string()
            for a, b in zip(new.walk(), old.walk(), strict=True):
                assert [(a.get_content_type(), a.get_filename(), a.get_content_charset(),
                         a.get_payload(decode=True), a.items())] == [
                        (b.get_content_type(), b.get_filename(), b.get_content_charset(),
                         b.get_payload(decode=True), b.items())], raw
            data = raw.encode()
            assert mail_policy.parse_mail(data).as_bytes() == email.message_from_bytes(
                data, policy=email.policy.default).as_bytes()


class TestTheLimits:
    """Each input where the answer changed on purpose."""

    def test_a_number_that_python_cannot_read(self) -> None:
        """``html.unescape`` raises ``ValueError`` on it."""
        with pytest.raises(ValueError):
            html.unescape("&#" + "9" * 5_000 + ";")
        assert body_backfill.html_text("a &#" + "9" * 5_000 + "; b") == "a \ufffd b"
        assert linear_text.unescape("&#" + "0" * 5_000 + "65;") == "A"
        assert linear_text.unescape("&#" + "0" * 5_000 + ";") == "\ufffd"

    def test_a_very_long_subject_shows_that_it_is_cut(self) -> None:
        mail = imap._parse_one_imap_message(
            f"Subject: {'a ' * 50_000}\r\n\r\nbody", "1", [], "")
        assert mail is not None
        assert mail.subject.endswith(TRUNCATION_MARKER)
        assert len(mail.subject) <= HEADER_MAX_CHARS + len(TRUNCATION_MARKER)
        mail = imap._parse_one_imap_message(
            f"Subject: {'a' * 900}\r\n\r\nbody", "1", [], "")
        assert mail is not None and mail.subject == "a" * 900

    def test_a_cut_subject_ends_with_no_part_of_an_encoded_word(self) -> None:
        for pad in range(0, 40):
            value = "x" * pad + " =?utf-8?b?4KSV4KWN4KS34KS/?=" * 400
            mail = imap._parse_one_imap_message(f"Subject: {value}\r\n\r\nbody", "1", [], "")
            assert mail is not None and "=?" not in mail.subject
            assert mail.subject.endswith("\u0937\u093f" + TRUNCATION_MARKER)
            for word in ("=?utf-8?q?=", "="):  # the cut is after the mark
                head = "x" * (HEADER_MAX_CHARS - 1 - len(word)) + " " + word
                assert mail_policy._cut("subject", head + "E0?=") == head[:-len(word) - 1]\
                    + TRUNCATION_MARKER
        one = "=?utf-8?q?" + "a" * 9_000
        for value in (one, "Re: " + one):
            mail = imap._parse_one_imap_message(f"Subject: {value}\r\n\r\nbody", "1", [], "")
            assert mail is not None and mail.subject.strip() == (
                value.replace(one, "").strip() + TRUNCATION_MARKER).strip()

    @pytest.mark.parametrize("head", [
        "Content-Type: application/pdf; name=", "Content-Disposition: attachment; filename="])
    def test_a_long_encoded_file_name_is_decoded(self, head: str) -> None:
        name = "\u0915" * 100 + ' "a"; x=1.pdf'
        words = "\r\n ".join(f"=?utf-8?q?{''.join(f'={b:02X}' for b in ch.encode())}?="
                             for ch in name)
        mail = imap._parse_one_imap_message(
            _with_parts(*[f'{head}"{words}"\r\nContent-Disposition: attachment'] * 12)
            if "Type" in head else _with_parts(*[f'{head}"{words}"'] * 12), "1", [], "")
        assert mail is not None
        assert [f.filename for f in mail.attachments] == [name] * 12

    @pytest.mark.parametrize("head", [
        "Content-Type: image/png; name=", "Content-Disposition: attachment; x={i}; filename="])
    @pytest.mark.parametrize("piece", ["=?a?q?x", "=??q?x", "=?", "=?a", "=?a?q?x=?= "])
    def test_a_broken_name_in_each_part_takes_no_long_time(self, head: str, piece: str) -> None:
        """One mail with such a name in 1,000 parts took 25 s."""
        one = head + '"' + piece * (4_800 // len(piece)) + '"'
        raw = _with_parts(*[one.replace("{i}", str(i)) for i in range(998)])
        start = time.process_time()
        assert imap._parse_one_imap_message(raw, "1", [], "") is not None
        assert time.process_time() - start < 8

    @pytest.mark.parametrize("space", ["\u00a0", "\x0b", "\x0c"])
    def test_a_long_empty_subject_keeps_the_mail(self, space: str) -> None:
        for end in ("", "x"):
            raw = f"Subject: {space * 6_000}{end}\r\n\r\nbody"
            mail = imap._parse_one_imap_message(raw, "1", [], "")
            assert mail is not None and mail.body_text.strip() == "body"

    def test_a_very_long_name_stays_as_it_came(self) -> None:
        name = "=?utf-8?q?Ana?= " * 10
        assert addresses.decode_display_name(name) == "Ana" * 10
        long = "=?utf-8?q?Ana?= " * 200  # over addresses.NAME_MAX_CHARS
        assert addresses.decode_display_name(long) == long.strip()

    def test_a_group_over_its_limit_gives_no_address(self, caplog) -> None:
        for count in (100, 1_900):  # :@., are 3 marks for each
            group = "Team: " + "Ana <b@c.test>, " * count + ";"
            assert len(addresses.parse_address_list(group)) == count
        many = "Team:" + "b@c.test," * 5_001 + ";"
        assert addresses.parse_address_list(many) == []
        assert addresses.reply_addresses(many) == []
        [line] = [r.message for r in caplog.records]
        assert "too many entries" in line and "b@c" not in line

    @pytest.mark.parametrize("entry", [
        "b@c.test,", "Ana Rao <b@c.test>, ", '"Rao, Ana" <b@c.test>, ',
        "=?utf-8?q?Ana?= <b@c.test>, ", "b@c.test (Ana Rao), "])
    def test_a_long_list_with_no_group_gives_each_address(self, entry: str) -> None:
        count = addresses.LIST_MAX_CHARS // len(entry)
        assert len(addresses.parse_address_list(entry * count)) == count
        # A colon in a name is no group, and it does not stop a real list.
        named = entry * 1_500 + '"Sales: Asia" <b@c.test>'
        assert len(addresses.parse_address_list(named)) == 1_501

    def test_a_heading_of_hash_marks_only(self) -> None:
        """The old pattern gave the title ``#``."""
        assert artifacts.title_of("notes.md", b"# ###\n", "document") == "notes"
