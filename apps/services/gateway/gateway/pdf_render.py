"""The gateway's ONE document-to-PDF seam (WS-27bm S8, spec
``projects_ai_chat.md`` §14).

The callers, one renderer:

* ``routes/workspace.py`` — ``GET /agent/workspace/{sid}/file?path=x.md&format=pdf``
  turns a Markdown or HTML file the agent wrote into a PDF download.
* ``routes/documents.py`` — ``POST /documents/pdf`` turns the HTML that
  ``lib/reportEmail.ts`` formats from a saved report's render into a PDF.
* ``routes/whatsapp_channel/bot_run.py`` — a deck or a report that the
  WhatsApp bot sends as a file (WS-47 WAC-12). Its source kind is
  ``document``: a JSON layout that ``acb_skills.documents.prepare`` checked,
  with text, and visuals that our own renderers drew. See the section
  "Documents" below.
* ``routes/crm/quotes.py`` — ``POST /crm/quotes/{id}/pdf``, a quote marked DRAFT
  (CRX 10g-3). It is the format ``quote`` of the kind ``document``. See the
  section "The quote" below.

It lives here, beside ``csv_export.py``, for that file's reason: it belongs to
neither caller, and a security control with two copies is one that does not
get the next fix.

⚠️ **The control is the sanitizer, and it is an ALLOWLIST.** The HTML comes
from a member (a report name, a task title) or from a model (a file it wrote),
so it is untrusted. ``sanitize_html`` re-serialises the input through
``html.parser`` and keeps only the text tags a document needs. Every tag that
can name a resource (``img``, ``link``, ``style``, ``svg``, ``iframe``,
``object``, ``embed``, ``video``, ``audio``, ``source``, ``base``, ``meta``)
is dropped, and so is every attribute except ``href``, ``colspan`` and
``rowspan``. So no ``src``, no ``style`` and no ``url()`` reach the renderer.
The renderer also gets no archive, so it has no place to load a resource from.
Together they make the endpoint useless for SSRF. The fence is
``tests/unit/test_pdf_render.py``, which serves an image on a local port and
proves that the render never asks for it.

⚠️ **It never lays out in the gateway process.** ``render_pdf`` runs the
layout in a child process with a 13 s wall-clock limit. MuPDF is C code:
deep nesting overflowed its native stack and killed the whole gateway, and
one long word held the GIL for minutes (fix round 1). The sanitizer also
refuses nesting past ``MAX_DEPTH``, a word past ``MAX_WORD_CHARS``, and a
run of one repeated character or of break spaces past the same length
(``check_repeated_runs``) before layout. Fence:
``tests/unit/test_pdf_render.py``.

⚠️ **It computes nothing.** It lays out what it is given. The numbers in a
report PDF are the render route's, formatted once by ``reportEmail.ts``.
"""
from __future__ import annotations

import base64
import html as _html
import io
import json
import os
import re
import subprocess
import sys
import unicodedata
import weakref
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote

from acb_common.brand import branded
from acb_common.child_env import child_env

#: The largest source a caller may convert, in bytes. A report is a few KB and a
#: written document rarely passes 100 KB. The cap bounds the layout work a
#: single request can ask for.
MAX_SOURCE_BYTES = 1_000_000

#: The most pages one render may produce. A source that cannot be placed (one
#: very wide element) makes the layout loop ask for a page forever. The cap
#: turns that into a refusal.
MAX_PAGES = 300

#: The file extensions the workspace route may convert, and how to read each.
SOURCE_KINDS: dict[str, str] = {
    ".md": "markdown",
    ".markdown": "markdown",
    ".mdx": "markdown",
    ".html": "html",
    ".htm": "html",
}

#: Tags kept, with their content. Everything else is dropped as a tag, and its
#: text is kept unless the tag is in ``_DROP_WITH_CONTENT``.
_ALLOWED_TAGS = frozenset({
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr", "div", "span",
    "ul", "ol", "li", "dl", "dt", "dd",
    "strong", "b", "em", "i", "u", "s", "del", "sup", "sub", "small",
    "code", "pre", "blockquote",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption",
    "a",
})

#: Tags whose TEXT is dropped too. A ``<style>`` body is CSS that can name a
#: URL, and a ``<script>`` body is not document text.
_DROP_WITH_CONTENT = frozenset({
    "script", "style", "head", "title", "svg", "math", "template", "noscript",
    "iframe", "object", "embed", "video", "audio", "canvas", "select",
    "textarea", "button",
})

_VOID_TAGS = frozenset({"br", "hr"})

_ALLOWED_ATTRS: dict[str, frozenset[str]] = {
    "a": frozenset({"href"}),
    "td": frozenset({"colspan", "rowspan"}),
    "th": frozenset({"colspan", "rowspan"}),
}

#: A link is kept only when it names a web page or a mail address. A PDF
#: reader opens a link only on a click, so a link fetches nothing at render
#: time. ``javascript:``, ``file:`` and ``data:`` are dropped all the same.
_SAFE_HREF = re.compile(r"^(https?://|mailto:|#)", re.IGNORECASE)

#: The layout of every PDF. No colour: a PDF prints, and the theme does not
#: travel into a file.
_CSS = """
body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.4; }
h1 { font-size: 18pt; margin: 0 0 8pt 0; }
h2 { font-size: 14pt; margin: 12pt 0 6pt 0; }
h3 { font-size: 12pt; margin: 10pt 0 4pt 0; }
h4, h5, h6 { font-size: 11pt; margin: 8pt 0 4pt 0; }
p { margin: 0 0 6pt 0; }
ul, ol { margin: 0 0 6pt 0; }
code, pre { font-family: monospace; font-size: 9.5pt; }
pre { margin: 0 0 6pt 0; }
blockquote { margin: 0 0 6pt 12pt; }
table { border-collapse: collapse; width: 100%; margin: 0 0 8pt 0; }
th, td { border: 0.5pt solid black; padding: 2pt 4pt; text-align: left; }
"""

#: A4 with a 54 pt (0.75 in) margin on each side.
_MARGIN = 54


#: The deepest element nesting a document may have. MuPDF lays out nested
#: boxes by recursion on its native stack, and about 50,000 nested ``<div>``
#: overflow it and kill the process (fix round 1, P0). A real document nests
#: a list in a table in a quote, which is well under ten.
MAX_DEPTH = 64

#: The longest run of text with no whitespace. MuPDF's line breaker is
#: quadratic in the length of one unbroken word: 200,000 characters took 16 s
#: and 900,000 took more than 120 s (fix round 1, P1). A URL or a hash is a few
#: hundred characters.
MAX_WORD_CHARS = 2000

#: The wall-clock limit on one layout, in seconds. The layout runs in a child
#: process (:func:`render_pdf`), and the parent kills it at this limit.
#:
#: It is the structural backstop behind the word check: a character the
#: check misses costs this many seconds of one slot, never more (fix round
#: 5). Measured on pymupdf 1.28.0, the slowest LEGITIMATE render was a
#: 286-page Markdown table report (6,000 rows, 608 KB): 4.35 s. A 210-page
#: Markdown document with lists and code took 0.52 s, and a 129-page HTML
#: report 0.14 s. 3 x 4.35 s is 13 s. A table past the 300-page cap takes 6 to
#: 9 s to refuse, which also fits.
RENDER_TIMEOUT_S = 13.0

#: The most layouts that run at the same time. Each one is a process.
#: Never more than the CPUs: the production box has two, and a layout is
#: CPU-bound, so a fifth render only makes four slower (fix round 4).
def concurrent_render_slots(cpu_count: int | None = None) -> int:
    """``min(4, CPUs)``, at least 1. ``cpu_count`` defaults to the host's."""
    cpus = os.cpu_count() if cpu_count is None else cpu_count
    return max(1, min(4, cpus or 1))


MAX_CONCURRENT_RENDERS = concurrent_render_slots()

#: Tags a new tag of the same family closes, as a browser does: ``<li>`` after
#: an open ``<li>`` is a sibling, not a child. Without this, hand-written HTML
#: with unclosed list items would count as deep nesting.
_IMPLIED_CLOSE: dict[str, frozenset[str]] = {
    "p": frozenset({"p"}),
    "li": frozenset({"li"}),
    "dt": frozenset({"dt", "dd"}),
    "dd": frozenset({"dt", "dd"}),
    "tr": frozenset({"tr", "td", "th"}),
    "td": frozenset({"td", "th"}),
    "th": frozenset({"td", "th"}),
}

#: An implied close never reaches past one of these.
_CLOSE_SCOPE = frozenset({
    "ul", "ol", "dl", "table", "thead", "tbody", "tfoot", "blockquote", "div",
})

#: Inline tags do not break a word. Every other tag does.
_INLINE_TAG = re.compile(
    r"</?(?:a|b|strong|em|i|u|s|del|sup|sub|small|code|span)\b[^>]*>"
)
_ANY_TAG = re.compile(r"<[^>]*>")
#: What MuPDF's line breaker breaks at, measured on pymupdf 1.28.0: a run of
#: one character, repeated, took under 0.2 s for 120,000 characters where
#: MuPDF breaks and 2 to 10 s where it does not.
#:
#: ⚠️ **The default is "does NOT break"** (fix round 5). A character counts
#: as a break ONLY IF it is ASSIGNED (``unicodedata.category`` is not ``Cn``)
#: AND it is in the measured set below. Everything else counts toward a word
#: run: unassigned code points, private use, surrogates, noncharacters, and
#: any character nobody measured. Rounds 3 and 4 listed wide ranges and
#: removed exceptions, and each review found more exceptions inside the
#: ranges: U+00A0, Thai, CJK punctuation, small kana, then U+3000 in a run and
#: the unassigned U+3040, U+3097, U+3098 and U+D7A4-U+D7AF. A missed character
#: now costs at most RENDER_TIMEOUT_S, and the fence is
#: ``tests/unit/test_pdf_render.py``, which measures nothing but fails if a
#: character known not to break enters the set.
_BREAK_SPACE_CODEPOINTS = (
    0x20, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x2D, 0xAD,
    *range(0x2000, 0x200C),
    0x2028, 0x2029, 0x202F, 0x205F, 0x2060, 0xFEFF,
)
#: Kana and full-width Latin: every code point measured one by one (round 4).
_CJK_BREAK_RANGES = ((0x3040, 0x30FF), (0xFF10, 0xFF5A))
#: Ideographs, Hangul and the Supplementary Ideographic Plane: measured by
#: sample, one code point every 0x200 to 0x400.
_SAMPLED_BREAK_RANGES = (
    (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xAC00, 0xD7AF), (0x20000, 0x2FFFF),
)
_CJK_NO_BREAK = frozenset({
    # Small kana, iteration and sound marks, the prolonged sound mark, and
    # the middle dot: measured one by one, fix round 4.
    0x3041, 0x3043, 0x3045, 0x3047, 0x3049, 0x3063, 0x3083, 0x3085, 0x3087,
    0x308E, 0x3095, 0x3096, 0x3099, 0x309A, 0x309B, 0x309C, 0x309D, 0x309E,
    0x30A0, 0x30A1, 0x30A3, 0x30A5, 0x30A7, 0x30A9, 0x30C3, 0x30E3, 0x30E5,
    0x30E7, 0x30EE, 0x30F5, 0x30F6, 0x30FB, 0x30FC, 0x30FD, 0x30FE,
    # Full-width : ; ? [ ]
    0xFF1A, 0xFF1B, 0xFF1F, 0xFF3B, 0xFF3D,
})


def break_codepoints() -> list[int]:
    """Every code point the word check treats as a break, sorted."""
    candidates = list(_BREAK_SPACE_CODEPOINTS)
    for lo, hi in (*_CJK_BREAK_RANGES, *_SAMPLED_BREAK_RANGES):
        candidates.extend(range(lo, hi + 1))
    return sorted({
        cp
        for cp in candidates
        if cp not in _CJK_NO_BREAK and unicodedata.category(chr(cp)) != "Cn"
    })


def _class_ranges(codepoints: list[int]) -> str:
    """Sorted code points as a regex class body: one escaped span per run."""
    out: list[str] = []
    run_start = prev = None
    for cp in codepoints:
        if prev is not None and cp == prev + 1:
            prev = cp
            continue
        if run_start is not None:
            out.append(f"\\U{run_start:08x}-\\U{prev:08x}")
        run_start = prev = cp
    if run_start is not None:
        out.append(f"\\U{run_start:08x}-\\U{prev:08x}")
    return "".join(out)


_BREAKS = _class_ranges(break_codepoints())
_LONG_WORD = re.compile("[^" + _BREAKS + "]{" + str(MAX_WORD_CHARS + 1) + ",}")

#: A run of break characters is slow too (follow-up to fix round 5). MuPDF
#: breaks at each one, and still lays out a long run of them as the square
#: of its length. Measured on pymupdf 1.28.0, 300,000 characters: ``-`` took
#: 38.8 s, U+2003 56.8 s, U+202F 81.9 s, U+2060 and U+FEFF about 37 s, and
#: 300,000 tabs in a ``<pre>`` 22.3 s. An ALTERNATING pair of spaces
#: (U+2003 U+2002) was just as slow, so one repeated character is not the
#: whole rule. Two checks cover it.
#:
#: 1. :data:`_REPEATED` refuses more than :data:`MAX_WORD_CHARS` copies of
#:    one character, whatever its class.
#: 2. :data:`_SPACE_RUN` refuses more than :data:`MAX_WORD_CHARS` characters
#:    from :data:`_BREAK_SPACE_CODEPOINTS` in any mix. A line feed and a
#:    carriage return are left out: in a ``<pre>`` they end the line, and
#:    300,000 of them stop at the page cap in under 1 s.
#:
#: Outside a ``<pre>``, HTML collapses a run of ASCII whitespace to one
#: space, and MuPDF does too: 300,000 spaces, tabs, line feeds or carriage
#: returns in a ``<p>`` took 0.01 s. So the checks collapse that run first,
#: and only a ``<pre>`` keeps it.
#:
#: Three more rules came from the second review of this follow-up.
#:
#: 3. **A combining mark or a format character does not end a run.**
#:    U+2003 U+0301 repeated (300,000 characters) took more than 45 s,
#:    U+2003 U+200E 29.9 s and U+2003 U+2066 31.1 s (120,000 characters),
#:    because each one split the run for both patterns. So the checks strip
#:    every ``Mn``, ``Me`` and ``Cf`` character first (:func:`_strip_marks`).
#:    The ``Cf`` characters that ARE break spaces (U+00AD, U+200B, U+2060,
#:    U+FEFF) stay, so a run of them is still refused.
#: 4. **MuPDF does NOT collapse a form feed**, though HTML calls it
#:    whitespace. 300,000 of them in a ``<p>`` took more than 45 s. So
#:    :data:`_HTML_SPACE` leaves ``\f`` out, and it counts toward a run.
#: 5. **MuPDF does not wrap a line inside ``<pre>``.** ``\ta`` repeated took
#:    29.5 s, and 1 MB of 20,000-character lines 38.3 s. Refusing a long line
#:    also refused a normal one-line JSON dump, so a long line is WRAPPED
#:    instead: :func:`wrap_pre_lines` runs after the checks and breaks every
#:    ``<pre>`` line at :data:`PRE_WRAP_COLUMNS`.
_REPEATED = re.compile(r"(.)\1{" + str(MAX_WORD_CHARS) + ",}", re.DOTALL)
_SPACE_RUN = re.compile(
    "["
    + _class_ranges(sorted(set(_BREAK_SPACE_CODEPOINTS) - {0x0A, 0x0D}))
    + "]{"
    + str(MAX_WORD_CHARS + 1)
    + ",}"
)
#: The whitespace that a browser AND MuPDF collapse outside ``<pre>``. Not
#: ``\f``: see rule 4 above.
_HTML_SPACE = re.compile(r"[ \t\n\r]+")
_TAG_SPLIT = re.compile(r"(<[^>]*>)")
_MARK_CATEGORIES = frozenset({"Mn", "Me", "Cf"})
_KEPT_FORMAT_CHARS = frozenset(_BREAK_SPACE_CODEPOINTS)

#: The widest ``<pre>`` line, in columns. Measured with :data:`_CSS` on A4:
#: Nimbus Mono at 9.5 pt is 5.7 pt a column, the text starts at x = 64.5,
#: and 83 columns end inside the right margin. 80 leaves room for a ``<pre>``
#: in a list item. A longer line was clipped at the page edge before, and
#: it now wraps. A tab moves to the next multiple of 8.
PRE_WRAP_COLUMNS = 80


def _strip_marks(text: str) -> str:
    """``text`` without its marks and format characters (rule 3).

    It strips ``Mn``, ``Me`` and ``Cf``, but keeps a ``Cf`` character that is
    also a break space. It reads the category of each DISTINCT character,
    not of each character, so a 1 MB part costs one ``set`` and one regex
    pass.
    """
    marks = [
        c for c in set(text)
        if unicodedata.category(c) in _MARK_CATEGORIES
        and ord(c) not in _KEPT_FORMAT_CHARS
    ]
    if not marks:
        return text
    return re.sub("[" + _class_ranges(sorted(map(ord, marks))) + "]", "", text)


def _wrap_line(line: str, col: int) -> tuple[str, int]:
    """One ``<pre>`` line with no line end, wrapped from column ``col``."""
    if "\t" not in line:
        if col + len(line) <= PRE_WRAP_COLUMNS:
            return line, col + len(line)
        first = PRE_WRAP_COLUMNS - col
        pieces = [line[:first]]
        pieces.extend(
            line[i:i + PRE_WRAP_COLUMNS]
            for i in range(first, len(line), PRE_WRAP_COLUMNS)
        )
        return "\n".join(pieces), len(pieces[-1])
    out: list[str] = []
    for ch in line:
        width_after = (col // 8 + 1) * 8 if ch == "\t" else col + 1
        if width_after > PRE_WRAP_COLUMNS and col > 0:
            out.append("\n")
            col = 0
            width_after = 8 if ch == "\t" else 1
        out.append(ch)
        col = width_after
    return "".join(out), col


def wrap_pre_lines(clean: str) -> str:
    """Break every ``<pre>`` line of SANITIZED HTML at
    :data:`PRE_WRAP_COLUMNS` (rule 5).

    MuPDF does not wrap inside ``<pre>``, and it lays out a long line as the
    square of its length. So the renderer wraps it first. An inline tag
    keeps the column, and any other tag, a line feed or a carriage return
    starts it again. It runs after :func:`check_word_lengths`, so the run
    checks read the text as written.
    """
    out: list[str] = []
    pre = 0
    col = 0
    for part in _TAG_SPLIT.split(clean):
        if not part:
            continue
        if part.startswith("<"):
            if part == "<pre>":
                pre += 1
            elif part == "</pre>":
                pre = max(0, pre - 1)
            if not _INLINE_TAG.fullmatch(part):
                col = 0
            out.append(part)
            continue
        if not pre:
            out.append(part)
            continue
        text = _html.unescape(part)
        lines = _PRE_LINE_END.split(text)
        ends = _PRE_LINE_END.findall(text)
        wrapped: list[str] = []
        for i, line in enumerate(lines):
            if i:
                wrapped.append(ends[i - 1])
                col = 0
            line_out, col = _wrap_line(line, col)
            wrapped.append(line_out)
        out.append(_html.escape("".join(wrapped), quote=False))
    return "".join(out)


_PRE_LINE_END = re.compile(r"\r\n|\r|\n")


#: A word of more than 40 characters gets break points (task 7357). MuPDF
#: breaks a line at a space only, so a long web address ran off the page or
#: made a whole block shrink. ``*`` is out of the class, so a ``**bold**``
#: mark is never cut in two.
_LONG_RUN = re.compile(r"[^\s*]{41,}")
_PIECE = 20
#: U+200A for the Geist face, U+200B for the built-in one. MuPDF breaks at both.
_HAIR, _ZERO = "\u200a", "\u200b"


def _breakable(text: str, mark: str) -> str:
    """*text* with a break point every :data:`_PIECE` characters of a long word."""
    return _LONG_RUN.sub(
        lambda m: mark.join(m[0][i:i + _PIECE] for i in range(0, len(m[0]), _PIECE)), text)


def _break_long_words(clean: str) -> str:
    """:func:`_breakable` over the text of SANITIZED HTML. ``<pre>`` is left
    out, because :func:`wrap_pre_lines` wraps it."""
    out: list[str] = []
    pre = 0
    for part in _TAG_SPLIT.split(clean):
        if part.startswith("<"):
            pre += (part == "<pre>") - (part == "</pre>" and pre > 0)
        elif not pre and _LONG_RUN.search(part):
            part = _html.escape(_breakable(_html.unescape(part), _ZERO), quote=False)
        out.append(part)
    return "".join(out)


class PdfRenderError(ValueError):
    """The source cannot become a PDF. ``status`` is the HTTP answer.

    413 means too large, 422 means the content cannot be laid out, and 503
    means the renderer did not answer in time. The message is for a person.
    """

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


class _Sanitizer(HTMLParser):
    """Re-serialise HTML through an allowlist. See the module docstring.

    It also keeps the output well formed. It tracks the open elements, closes
    the ones a new sibling implies, and closes what is still open at the end.
    So :data:`MAX_DEPTH` measures the nesting that MuPDF will see.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._skip = 0  # depth inside a _DROP_WITH_CONTENT tag
        self._open: list[str] = []

    def _close_to(self, index: int) -> None:
        while len(self._open) > index:
            self.out.append(f"</{self._open.pop()}>")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROP_WITH_CONTENT:
            self._skip += 1
            return
        if self._skip or tag not in _ALLOWED_TAGS:
            return
        if tag in _VOID_TAGS:
            self.out.append(f"<{tag}>")
            return
        family = _IMPLIED_CLOSE.get(tag)
        if family:
            for i in range(len(self._open) - 1, -1, -1):
                if self._open[i] in _CLOSE_SCOPE:
                    break
                if self._open[i] in family:
                    self._close_to(i)
                    break
        if len(self._open) >= MAX_DEPTH:
            raise PdfRenderError(
                f"The document nests elements more than {MAX_DEPTH} deep."
            )
        kept: list[str] = []
        allowed = _ALLOWED_ATTRS.get(tag, frozenset())
        for name, value in attrs:
            if name not in allowed or value is None:
                continue
            if name == "href" and not _SAFE_HREF.match(value.strip()):
                continue
            if name in ("colspan", "rowspan") and not value.isdigit():
                continue
            kept.append(f' {name}="{_html.escape(value, quote=True)}"')
        self._open.append(tag)
        self.out.append(f"<{tag}{''.join(kept)}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _VOID_TAGS and not self._skip:
            self.out.append(f"<{tag}>")

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROP_WITH_CONTENT:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip or tag not in _ALLOWED_TAGS or tag in _VOID_TAGS:
            return
        # A close for an element that is not open is dropped. A close for one
        # that is open closes everything opened inside it too.
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i] == tag:
                self._close_to(i)
                return

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.out.append(_html.escape(data, quote=False))

    def finish(self) -> str:
        self.close()
        self._close_to(0)
        return "".join(self.out)


def sanitize_html(source: str) -> str:
    """Keep the text tags of a document and drop everything that can load.

    Raises :class:`PdfRenderError` (422) past :data:`MAX_DEPTH`.
    """
    parser = _Sanitizer()
    parser.feed(source)
    return parser.finish()


def check_word_lengths(clean: str) -> None:
    """Refuse a run longer than :data:`MAX_WORD_CHARS` that MuPDF cannot break.

    It reads the SANITIZED HTML, which is what MuPDF lays out. An inline tag
    joins the text on both sides into one word, and any other tag breaks it.
    """
    joined = _INLINE_TAG.sub("", clean)
    text = _ANY_TAG.sub(" ", joined)
    if _LONG_WORD.search(_html.unescape(text)):
        raise PdfRenderError(
            f"The document has a run of more than {MAX_WORD_CHARS} characters "
            "with no space, which cannot be laid out on a page."
        )
    check_repeated_runs(joined)


def check_repeated_runs(joined: str) -> None:
    """Refuse a long run of one character, or of break spaces in any mix.

    ``joined`` is the sanitized HTML with its inline tags removed. Every other
    tag ends a run. See :data:`_REPEATED` for the measurements.
    """
    pre = 0
    for part in _TAG_SPLIT.split(joined):
        if part.startswith("<"):
            # The sanitizer writes `<pre>` and `</pre>` with no attributes.
            if part == "<pre>":
                pre += 1
            elif part == "</pre>":
                pre = max(0, pre - 1)
            continue
        # Unescaping and collapsing only make a part shorter. A part this
        # short cannot hold a run past the limit, so skip the work.
        if len(part) <= MAX_WORD_CHARS:
            continue
        text = _html.unescape(part)
        if not pre:
            text = _HTML_SPACE.sub(" ", text)
        text = _strip_marks(text)
        if _REPEATED.search(text) or _SPACE_RUN.search(text):
            raise PdfRenderError(
                "The document repeats one character, or a space, more than "
                f"{MAX_WORD_CHARS} times in a row, which cannot be laid out "
                "on a page."
            )


def markdown_to_html(source: str) -> str:
    """CommonMark plus tables and strikethrough, with raw HTML OFF.

    ``html: False`` makes a ``<script>`` in the Markdown print as text. The
    output still passes through :func:`sanitize_html` in :func:`html_to_pdf`,
    because a Markdown image becomes an ``<img>`` and must be dropped too.
    The depth and word bounds therefore bind Markdown as well.
    """
    from markdown_it import MarkdownIt

    md = MarkdownIt("commonmark", {"html": False, "linkify": False})
    md.enable(["table", "strikethrough"])
    return md.render(source)


def _check_size(source: str, limit: int = MAX_SOURCE_BYTES) -> None:
    if len(source.encode("utf-8")) > limit:
        raise PdfRenderError(
            f"The document is larger than {limit} bytes, the most "
            "a PDF render accepts.",
            status=413,
        )


def html_to_pdf(source: str) -> bytes:
    """Lay out untrusted HTML as an A4 PDF and return the file's bytes.

    Pure: no network, no file system, no clock. ⚠️ **In process, it is the
    worker's function, never a route's.** A route calls :func:`render_pdf`,
    which runs this in a child process with a timeout.
    """
    _check_size(source)
    return _layout(source)


def _layout(source: str) -> bytes:
    """Sanitize, check the bounds, then lay out. The size check is the caller's."""
    clean = sanitize_html(source)
    check_word_lengths(clean)
    clean = _break_long_words(wrap_pre_lines(clean))
    # `pymupdf`, never `fitz`: from 1.28.2 the `fitz` shim prints a deprecation
    # notice to STDOUT on import, and the child sends the PDF on stdout.
    import pymupdf  # a gateway dependency since the résumé parser

    try:
        # ⚠️ No `archive`: the renderer has nowhere to load an image, a font
        # or a stylesheet from, whatever the sanitizer misses.
        story = pymupdf.Story(html=f"<body>{clean}</body>", user_css=_CSS)
        buf = io.BytesIO()
        writer = pymupdf.DocumentWriter(buf)
        mediabox = pymupdf.paper_rect("a4")
        where = pymupdf.Rect(
            _MARGIN, _MARGIN, mediabox.width - _MARGIN, mediabox.height - _MARGIN
        )
        pages = 0
        more = True
        while more:
            pages += 1
            if pages > MAX_PAGES:
                writer.close()
                raise PdfRenderError(
                    f"The document runs past {MAX_PAGES} pages.", status=413
                )
            device = writer.begin_page(mediabox)
            more, _ = story.place(where)
            story.draw(device)
            writer.end_page()
        writer.close()
        return buf.getvalue()
    except PdfRenderError:
        raise
    except Exception as exc:
        # MuPDF raises its own classes (FzErrorSyntax and others). Each one
        # is a document the renderer could not read, never a server fault.
        raise PdfRenderError(
            "The document could not be laid out as a PDF."
        ) from exc


def markdown_to_pdf(source: str) -> bytes:
    """A Markdown source as a PDF, through the one HTML path."""
    _check_size(source)
    # The cap reads the Markdown the caller sent. Its HTML is longer (a table
    # grows several times over), and a second check on it would refuse a file
    # the cap admits.
    return _layout(markdown_to_html(source))


def source_to_pdf(kind: str, source: str) -> bytes:
    """Dispatch on a :data:`SOURCE_KINDS` value."""
    if kind == "markdown":
        return markdown_to_pdf(source)
    if kind == "html":
        return html_to_pdf(source)
    if kind == "document":
        return document_to_pdf(source)
    raise PdfRenderError(f"A {kind} file cannot become a PDF.", status=415)


# ── Documents: a deck or a report (WS-47 WAC-12) ─────────────────────────────
#
# The source is a JSON LAYOUT, never markup from a model. `acb_skills.documents`
# checked every value and drew every visual with our own renderers. This code
# escapes each text value before it builds HTML, so a model's "<b>" or
# "<script>" is printed as text. A visual is our own SVG (placed as vector)
# or our own chart engine's PNG. The SVG check below refuses one that names a
# resource, in case a renderer ever does. The archive holds the Geist font
# folder only, so the layout can load a font and nothing else.

#: The largest document layout. Its charts travel as PNG, so it is larger
#: than a text source. The fields of each slide have their own limits.
MAX_DOCUMENT_BYTES = 16_000_000
#: The largest PDF that a document may become. WhatsApp takes 100 MB.
MAX_DOCUMENT_PDF_BYTES = 10_000_000
#: The most pages a report may run to.
MAX_DOCUMENT_PAGES = 60
#: A deck slide, 16:9, in points: the size of a widescreen PowerPoint slide.
DECK_SIZE = (960.0, 540.0)
#: A content slide's text up to this length, with no bullets, is a lead line
#: over a full-width visual. Longer text sits beside the visual.
LEAD_MAX = 160

#: Geist with no GSUB table, so it makes no ligature: with one, MuPDF wrote a
#: wrong character for "tt", "ff" and "fi", and "settings" searched as
#: "seǪings" (review round 1). ``fonts/README.md`` says how they were made.
_GEIST = Path(__file__).resolve().parent / "fonts"
_GEIST_FACES = (("Geist-Regular.ttf", "normal"), ("Geist-SemiBold.ttf", "bold"))
_SVG_RESOURCE = re.compile(
    r"<\s*(image|script|foreignobject|use)\b|href|url\s*\(|<!(doctype|entity)|@import",
    re.IGNORECASE)
#: The text between two tags. The check reads tags and attributes only, so a
#: table cell that says "Product URL (draft)" is no resource (review round 1).
_SVG_TEXT = re.compile(r">[^<]*<")
_BOLD = re.compile(r"\*\*(.+?)\*\*")


def _palette() -> dict[str, str]:
    """The light values of ``globals.css``, as ``whatsapp_render`` holds them."""
    from acb_skills import whatsapp_render as look

    return {"fg": look.FOREGROUND, "muted": look.MUTED, "border": look.BORDER,
            "stripe": look.STRIPE, "primary": look.PRIMARY, "bg": look.BACKGROUND}


def _fonts() -> tuple[Any, str]:
    """``(archive, css)`` for Geist, or ``(None, css)`` for the built-in face."""
    import pymupdf

    if all((_GEIST / name).is_file() for name, _ in _GEIST_FACES):
        faces = "".join(
            f"@font-face {{font-family: G; font-weight: {weight}; src: url({name});}}"
            for name, weight in _GEIST_FACES)
        return pymupdf.Archive(str(_GEIST)), faces + " * {font-family: G;}"
    return None, " * {font-family: sans-serif;}"


def _rgb(hex_colour: str) -> tuple[float, float, float]:
    value = hex_colour.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def _inline(text: str) -> str:
    """One escaped text value as HTML: ``**bold**`` and line breaks only."""
    escaped = _html.escape(_breakable(str(text or ""), _HAIR), quote=True)
    # A break point of 1 px leaves no visible gap in a web address.
    escaped = escaped.replace(_HAIR, f'<span style="font-size:1px">{_HAIR}</span>')
    return _BOLD.sub(r"<b>\1</b>", escaped).replace("\n", "<br>")


def _paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", str(text or "")) if p.strip()]


def _body_html(text: str, bullets: list[str]) -> str:
    parts = [f"<p>{_inline(p)}</p>" for p in _paragraphs(text)]
    if bullets:
        parts.append("<ul>" + "".join(f"<li>{_inline(b)}</li>" for b in bullets) + "</ul>")
    return "".join(parts)


class _Writer:
    """One document: pages, the font archive and the look."""

    def __init__(self) -> None:
        import pymupdf

        self.pymupdf = pymupdf
        self.doc = pymupdf.open()
        self.archive, self.faces = _fonts()
        self.c = _palette()
        #: The cell lines and the extra pages that the tables wrote so far, and
        #: the most extra pages they may add (:func:`_table_page_budget`).
        self.table_lines = 0
        self.table_pages = 0
        self.table_page_budget = MAX_DOCUMENT_PAGES

    def html(self, page: Any, rect: Any, body: str, css: str, *,
             shrink: float = 1.0, where: str | None = None) -> float:
        """Place *body* in *rect*. Returns the spare height, or -1 when it does
        not fit (then nothing is drawn).

        With *where*, a body that does not fit even at *shrink* is a refusal
        that names the slide, never a slide with its text left out (review
        round 1: the tool said "ok" and the member's bullets were gone)."""
        spare, _scale = page.insert_htmlbox(
            rect, body, css=self.faces + css, archive=self.archive, scale_low=shrink)
        if spare < 0 and where is not None:
            raise PdfRenderError(
                f"{where} has more text than one slide holds. Split it into two "
                "slides, or shorten the text and the bullets.", status=422)
        return float(spare)

    def visual(self, page: Any, rect: Any, visual: dict[str, Any]) -> None:
        pymupdf = self.pymupdf
        if visual.get("svg"):
            svg = str(visual["svg"])
            if _SVG_RESOURCE.search(_SVG_TEXT.sub("><", svg)):
                raise PdfRenderError("A visual names a resource, so it was not drawn.")
            src = pymupdf.open(stream=svg.encode("utf-8"), filetype="svg")
            try:
                vector = pymupdf.open("pdf", src.convert_to_pdf())
            finally:
                src.close()
            page.show_pdf_page(rect, vector, 0, keep_proportion=True)
            vector.close()
            return
        png = base64.b64decode(str(visual.get("png") or ""), validate=True)
        if not png.startswith(b"\x89PNG"):
            raise PdfRenderError(branded("A visual is not an image that Metorite drew."))
        page.insert_image(rect, stream=png, keep_proportion=True)

    def visual_size(self, visual: dict[str, Any]) -> tuple[float, float]:
        pymupdf = self.pymupdf
        if visual.get("svg"):
            src = pymupdf.open(stream=str(visual["svg"]).encode("utf-8"), filetype="svg")
            try:
                r = src[0].rect
                return float(r.width), float(r.height)
            finally:
                src.close()
        pix = pymupdf.Pixmap(base64.b64decode(str(visual.get("png") or ""), validate=True))
        return float(pix.width), float(pix.height)

    def footers(self, title: str, size: tuple[float, float], margin: float) -> None:
        pymupdf, c = self.pymupdf, self.c
        total = self.doc.page_count
        width, height = size
        css = f"p {{font-size: {9 if width < 700 else 11}pt; color: {c['muted']}; margin: 0;}}"
        for n, page in enumerate(self.doc, start=1):
            y = height - margin * 0.62
            page.draw_line((margin, y - 6), (width - margin, y - 6),
                           color=_rgb(c["border"]), width=0.6)
            self.html(page, pymupdf.Rect(margin, y, width * 0.7, y + 20),
                      f"<p>{_inline(title)}</p>", css, shrink=0.6)
            self.html(page, pymupdf.Rect(width - margin - 90, y, width - margin, y + 20),
                      f'<p style="text-align: right">{n} / {total}</p>', css, shrink=0.6)

    def finish(self) -> bytes:
        self.doc.subset_fonts()
        out = self.doc.tobytes(garbage=3, deflate=True)
        self.doc.close()
        if len(out) > MAX_DOCUMENT_PDF_BYTES:
            raise PdfRenderError("The document is too large to send. Use fewer charts.",
                                 status=413)
        return out


def _deck(w: _Writer, layout: dict[str, Any]) -> None:
    pymupdf, c = w.pymupdf, w.c
    width, height = DECK_SIZE
    m = 48.0
    for number, slide in enumerate(layout["slides"], start=1):
        where = f"Slide {number}"
        page = w.doc.new_page(width=width, height=height)
        kind = slide.get("type", "content")
        title, subtitle = slide.get("title", ""), slide.get("subtitle", "")
        if kind in ("cover", "closing"):
            page.draw_rect(pymupdf.Rect(0, 0, 14, height), color=None,
                           fill=_rgb(c["primary"]))
            head = pymupdf.Rect(72, 130 if kind == "cover" else 110, width - 72, 330)
            spare = w.html(page, head,
                   f"<h1>{_inline(title)}</h1>"
                   + (f"<p class='sub'>{_inline(subtitle)}</p>" if subtitle else ""),
                   f"h1 {{font-size: 50pt; font-weight: bold; color: {c['fg']}; margin: 0 0 12pt 0;}}"
                   f" .sub {{font-size: 22pt; color: {c['muted']}; margin: 0;}}", shrink=0.5, where=where)
            body = _body_html(slide.get("text", ""), slide.get("bullets", []))
            if body:
                below = head.y1 - max(spare, 0) + 22
                w.html(page, pymupdf.Rect(72, below, width - 72, 430), body,
                       f"p, li {{font-size: 20pt; color: {c['fg']}; margin: 0 0 6pt 0;}}",
                       shrink=0.5, where=where)
            if kind == "cover":
                line = " · ".join(v for v in (
                    f"Prepared for {layout['for']}" if layout.get("for") else "",
                    layout.get("date", "")) if v)
                w.html(page, pymupdf.Rect(72, 440, width - 72, 470),
                       f"<p>{_inline(line)}</p>",
                       f"p {{font-size: 15pt; color: {c['muted']}; margin: 0;}}", shrink=0.6, where=where)
            continue
        if kind == "section":
            page.draw_rect(page.rect, color=None, fill=_rgb(c["stripe"]))
            page.draw_rect(pymupdf.Rect(72, 236, 132, 240), color=None, fill=_rgb(c["primary"]))
            w.html(page, pymupdf.Rect(72, 250, width - 72, 400),
                   f"<h1>{_inline(title)}</h1>"
                   + (f"<p>{_inline(subtitle)}</p>" if subtitle else ""),
                   f"h1 {{font-size: 46pt; font-weight: bold; color: {c['fg']}; margin: 0 0 10pt 0;}}"
                   f" p {{font-size: 22pt; color: {c['muted']}; margin: 0;}}", shrink=0.5, where=where)
            continue
        if kind == "quote":
            w.html(page, pymupdf.Rect(110, 120, width - 110, 380),
                   f"<p class='q'>“{_inline(slide.get('quote', ''))}”</p>"
                   + (f"<p class='by'>{_inline(slide.get('by', ''))}</p>" if slide.get("by") else ""),
                   f".q {{font-size: 34pt; color: {c['fg']}; margin: 0 0 14pt 0;}}"
                   f" .by {{font-size: 18pt; color: {c['muted']}; margin: 0;}}", shrink=0.5, where=where)
            continue
        # A content slide: the title, then the text and the visual.
        w.html(page, pymupdf.Rect(m, 30, width - m, 86),
               f"<h2>{_inline(title)}</h2>",
               f"h2 {{font-size: 34pt; font-weight: bold; color: {c['fg']}; margin: 0;}}",
               shrink=0.55, where=where)
        top = 90.0
        if subtitle:
            w.html(page, pymupdf.Rect(m, 88, width - m, 114), f"<p>{_inline(subtitle)}</p>",
                   f"p {{font-size: 17pt; color: {c['muted']}; margin: 0;}}", shrink=0.6, where=where)
            top = 118.0
        page.draw_rect(pymupdf.Rect(m, top + 2, m + 56, top + 6), color=None,
                       fill=_rgb(c["primary"]))
        text, bullets = slide.get("text", ""), slide.get("bullets", [])
        body = _body_html(text, bullets)
        bottom = height - 50
        visual = slide.get("visual")
        css = (f"p {{font-size: 21pt; line-height: 1.3; color: {c['fg']}; margin: 0 0 10pt 0;}}"
               f" li {{font-size: 21pt; line-height: 1.3; color: {c['fg']}; margin: 0 0 8pt 0;}}")
        if slide.get("table") is not None:
            start = top + 6
            if body:
                spare = w.html(page, pymupdf.Rect(m, top + 18, width - m, bottom), body,
                               css.replace("21pt", "17pt"), shrink=0.45, where=where)
                start = bottom - max(spare, 0)
            _slide_table(w, page, start, bottom, title, slide["table"], m)
        elif visual and body and not bullets and len(text) <= LEAD_MAX:
            # A short lead line over a full-width visual.
            spare = w.html(page, pymupdf.Rect(m, top + 18, width - m, top + 80), body,
                           css, shrink=0.6, where=where)
            lead_end = top + 80 - max(spare, 0)
            w.visual(page, pymupdf.Rect(m, lead_end + 6, width - m, bottom), visual)
        elif visual and body:
            w.html(page, pymupdf.Rect(m, top + 22, 372, bottom), body,
                   css.replace("21pt", "19pt"), shrink=0.45, where=where)
            w.visual(page, pymupdf.Rect(392, top + 16, width - m, bottom), visual)
        elif visual:
            w.visual(page, pymupdf.Rect(m, top + 16, width - m, bottom), visual)
        elif body:
            w.html(page, pymupdf.Rect(m, top + 24, width - m, bottom), body,
                   css.replace("21pt", "25pt"), shrink=0.45, where=where)


def _slide_table(w: _Writer, page: Any, y: float, bottom: float, title: str,
                 raw: Any, margin: float) -> None:
    """The table of a slide. Rows past the slide go on to more slides, each
    with the title and the header again."""
    table = _table_clean(raw)

    def continued(cv: Any) -> None:
        spare = w.html(cv.page, w.pymupdf.Rect(margin, 30, DECK_SIZE[0] - margin, 100),
                       f"<h2>{_inline(title)} (continued)</h2>",
                       f"h2 {{font-size: 22pt; font-weight: bold; color: {w.c['fg']}; margin: 0;}}",
                       shrink=0.55, where="A table slide")
        cv.y = 100 - spare

    cv = _RecordCanvas(w, page=page, y=y, bottom=bottom, noun="The deck", paper=DECK_SIZE,
                       margin=margin, size=13.0, on_page=continued)
    _draw_table(cv, w.c, table)


def _report(w: _Writer, layout: dict[str, Any]) -> None:
    pymupdf, c = w.pymupdf, w.c
    paper = pymupdf.paper_rect("a4")
    width, height = paper.width, paper.height
    m = 54.0
    bottom = height - m - 18
    page = w.doc.new_page(width=width, height=height)
    head = (f"<h1>{_inline(layout['title'])}</h1>"
            + (f"<p class='sub'>{_inline(layout['subtitle'])}</p>" if layout.get("subtitle") else "")
            + "<p class='meta'>" + _inline(" · ".join(v for v in (
                f"Prepared for {layout['for']}" if layout.get("for") else "",
                layout.get("date", "")) if v)) + "</p>")
    head_css = (f"h1 {{font-size: 24pt; font-weight: bold; color: {c['fg']}; margin: 0 0 6pt 0;}}"
                f" .sub {{font-size: 13pt; color: {c['muted']}; margin: 0 0 4pt 0;}}"
                f" .meta {{font-size: 9.5pt; color: {c['muted']}; margin: 0;}}")
    rect = pymupdf.Rect(m, m, width - m, bottom)
    spare = w.html(page, rect, head, head_css, shrink=0.6, where="The title of the report")
    y = rect.y1 - max(spare, 0) + 8
    page.draw_rect(pymupdf.Rect(m, y, m + 56, y + 3), color=None, fill=_rgb(c["primary"]))
    y += 18
    text_css = (f"p {{font-size: 10.5pt; line-height: 1.45; color: {c['fg']}; margin: 0;}}"
                f" li {{font-size: 10.5pt; line-height: 1.45; color: {c['fg']}; margin: 0;}}"
                f" h2 {{font-size: 15pt; font-weight: bold; color: {c['fg']}; margin: 0;}}"
                " ul {margin: 0; padding: 0 0 0 14pt;}")

    def place(body: str, gap: float, keep: float = 0.0) -> None:
        nonlocal page, y
        if bottom - y < keep:
            page, y = w.doc.new_page(width=width, height=height), m
        for _ in range(2):
            spare = w.html(page, pymupdf.Rect(m, y, width - m, bottom), body, text_css)
            if spare >= 0:
                y = bottom - spare + gap
                return
            if y == m:
                break
            page, y = w.doc.new_page(width=width, height=height), m
        # Taller than a page: it is shrunk to fit one page.
        spare = w.html(page, pymupdf.Rect(m, y, width - m, bottom), body, text_css, shrink=0.3,
                       where="A section of the report")
        y = bottom - max(spare, 0) + gap

    for section in layout["sections"]:
        if w.doc.page_count > MAX_DOCUMENT_PAGES:
            raise PdfRenderError(f"The report runs past {MAX_DOCUMENT_PAGES} pages.", status=413)
        if section.get("heading"):
            # A heading never ends a page: it keeps room for its first lines.
            place(f"<h2>{_inline(section['heading'])}</h2>", 6, keep=150)
        for para in _paragraphs(section.get("text", "")):
            place(f"<p>{_inline(para)}</p>", 7)
        for bullet in section.get("bullets", []):
            place(f"<ul><li>{_inline(bullet)}</li></ul>", 2)
        if section.get("table") is not None:
            # DATA-2g: the rows of a dataset, in the paged text writer.
            page, y = _report_table(w, page, y, bottom, section["table"])
        visual = section.get("visual")
        if visual:
            vw, vh = w.visual_size(visual)
            box_w = width - 2 * m
            # A tall card may take a whole page, so its text stays readable.
            box_h = min(box_w * vh / vw if vw else 300, bottom - m - 4)
            if y + box_h > bottom:
                page, y = w.doc.new_page(width=width, height=height), m
            w.visual(page, pymupdf.Rect(m, y + 4, width - m, y + 4 + box_h), visual)
            y += box_h + 16
        y += 8


# ── The record: a fixed layout for one business record (STU-D13a) ────────────
#
# A title, an optional logo, label/value pairs and a lines table. There is no
# template language. EVERY label and value is written as literal text with a
# text writer, so no markup, no `**x**` and no `{{x}}` is read. The logo is
# PNG or JPEG bytes checked by magic number, and nothing is ever fetched.
# The logo sits on page 1 only. The table header repeats on each page.
# This code logs nothing.

#: The most label/value pairs, table columns and table rows of one record.
MAX_RECORD_FIELDS = 60
MAX_RECORD_COLUMNS = 12
MAX_RECORD_ROWS = 500
#: A cell or a value is cut at this many characters. A label is cut at 200.
#: The PDF says so in one plain line (:data:`CUT_TEXT`).
MAX_RECORD_CELL_CHARS = 2000
MAX_RECORD_LABEL_CHARS = 200
CUT_TEXT = "Some very long texts are cut in this PDF."
#: The logo: bytes and pixels per side.
MAX_RECORD_LOGO_BYTES = 128 * 1024
MAX_RECORD_LOGO_SIDE = 2048
_RECORD_KEYS = frozenset({"format", "title", "fields", "columns", "rows", "logo"})
_RECORD_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def record_source(record: dict[str, Any], *, layout: str = "record") -> str:
    """The JSON source of a record, for ``render_pdf("document", ...)``.

    *record* is ``{title, fields: [{label, value}], columns: [str],
    rows: [[str]], logo: bytes | None}``. The logo bytes travel as base64.
    This function only builds the JSON. :func:`document_to_pdf` checks it.
    """
    out = {k: v for k, v in record.items() if k != "logo"}
    out["format"] = layout
    logo = record.get("logo")
    if isinstance(logo, (bytes, bytearray)):
        out["logo"] = base64.b64encode(bytes(logo)).decode("ascii")
    elif logo is not None:
        raise PdfRenderError("The logo must be image bytes or empty.")
    return json.dumps(out, ensure_ascii=False)


def _record_text(value: Any, what: str, limit: int) -> str:
    """One label or value as literal text: hidden characters stripped, cut."""
    from acb_skills.hidden_text import strip_hidden

    if not isinstance(value, str):
        raise PdfRenderError(f"{what} must be text.")
    text = strip_hidden(value).replace("\r\n", "\n").replace("\r", "\n")
    text = _RECORD_CONTROL.sub("", text.replace("\t", " "))
    return text[:limit]


def _record_logo(raw: Any, what: str = "logo") -> bytes | None:
    """The bytes of the image *what* when they are a PNG or a JPEG that decodes, else a refusal."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise PdfRenderError(f"The {what} must be base64 text or empty.")
    if len(raw) > MAX_RECORD_LOGO_BYTES * 4 // 3 + 8:
        raise PdfRenderError(f"The {what} is larger than 128 KiB.", status=413)
    try:
        data = base64.b64decode(raw, validate=True)
    except ValueError as exc:
        raise PdfRenderError(f"The {what} is not valid base64.") from exc
    if len(data) > MAX_RECORD_LOGO_BYTES:
        raise PdfRenderError(f"The {what} is larger than 128 KiB.", status=413)
    from acb_common.image_probe import UnsupportedImage, probe_image

    try:
        info = probe_image(data)
    except UnsupportedImage as exc:
        raise PdfRenderError(f"The {what} must be a PNG or a JPEG image.") from exc
    if info.mime not in ("image/png", "image/jpeg") or (
            info.mime == "image/jpeg" and not data.startswith(b"\xff\xd8\xff")):
        raise PdfRenderError(f"The {what} must be a PNG or a JPEG image.")
    if not (0 < info.width <= MAX_RECORD_LOGO_SIDE and 0 < info.height <= MAX_RECORD_LOGO_SIDE):
        raise PdfRenderError(
            f"The {what} is larger than {MAX_RECORD_LOGO_SIDE} pixels on a side.")
    # MuPDF reads a cut file in silence, so the end of the file is checked.
    if not data.rstrip(b"\x00").endswith(
            b"IEND\xaeB`\x82" if info.mime == "image/png" else b"\xff\xd9"):
        raise PdfRenderError(f"The {what} image is damaged.")
    import pymupdf

    try:
        pix = pymupdf.Pixmap(data)
        ok = pix.width > 0 and pix.height > 0
    except Exception as exc:
        raise PdfRenderError(f"The {what} image is damaged.") from exc
    if not ok:
        raise PdfRenderError(f"The {what} image is damaged.")
    return data


def _record_clean(layout: dict[str, Any]) -> dict[str, Any]:
    """Check the shape and the caps of a record, and return clean text."""
    unknown = sorted(str(k) for k in layout if k not in _RECORD_KEYS)
    if unknown:
        raise PdfRenderError("The record has a key that is not allowed: " + ", ".join(unknown) + ".")
    fields, columns, rows = layout.get("fields", []), layout.get("columns", []), layout.get("rows", [])
    if not isinstance(fields, list) or not isinstance(columns, list) or not isinstance(rows, list):
        raise PdfRenderError("The fields, the columns and the rows must be lists.")
    if len(fields) > MAX_RECORD_FIELDS:
        raise PdfRenderError(f"A record has at most {MAX_RECORD_FIELDS} fields.", status=413)
    if len(columns) > MAX_RECORD_COLUMNS:
        raise PdfRenderError(f"A table has at most {MAX_RECORD_COLUMNS} columns.", status=413)
    if len(rows) > MAX_RECORD_ROWS:
        raise PdfRenderError(f"A table has at most {MAX_RECORD_ROWS} rows.", status=413)
    if rows and not columns:
        raise PdfRenderError("A table with rows needs columns.")
    cut = False

    def text(value: Any, what: str, limit: int) -> str:
        nonlocal cut
        whole = _record_text(value, what, limit + 1)
        # ``record_document`` cuts to the cap with a final "…" before this.
        cut = cut or len(whole) > limit or (len(whole) == limit and whole.endswith("\u2026"))
        return whole[:limit]

    pairs = []
    for item in fields:
        if not isinstance(item, dict) or set(item) != {"label", "value"}:
            raise PdfRenderError("Each field must be an object with a label and a value.")
        pairs.append((text(item["label"], "A label", MAX_RECORD_LABEL_CHARS),
                      text(item["value"], "A value", MAX_RECORD_CELL_CHARS)))
    heads = [text(c, "A column", MAX_RECORD_LABEL_CHARS) for c in columns]
    body = []
    for row in rows:
        if not isinstance(row, list) or len(row) != len(heads):
            raise PdfRenderError("Each row must be a list with one cell for each column.")
        body.append([text(c, "A cell", MAX_RECORD_CELL_CHARS) for c in row])
    title = text(layout.get("title"), "The title", MAX_RECORD_LABEL_CHARS)
    return {"title": title, "fields": pairs, "columns": heads, "rows": body, "cut": cut,
            "logo": _record_logo(layout.get("logo"))}


class _RecordCanvas:
    """A4 pages, a cursor and literal text. The text writer reads no markup.

    A record starts on a new page. A table of a report (DATA-2g) starts on
    the *page* of the report at *y*, and keeps the *bottom* of the report."""

    SIZE, LEAD, MARGIN = 9.0, 12.0, 54.0
    #: The most pages of one document of this canvas.
    PAGES = MAX_DOCUMENT_PAGES

    def __init__(self, w: _Writer, *, page: Any = None, y: float | None = None,
                 bottom: float | None = None, noun: str = "The record",
                 paper: tuple[float, float] | None = None, margin: float | None = None,
                 size: float | None = None, on_page: Any = None) -> None:
        self.w, self.m = w, w.pymupdf
        a4 = self.m.paper_rect("a4")
        self.width, self.height = paper or (a4.width, a4.height)
        if margin is not None:
            self.MARGIN = margin
        if size is not None:
            self.SIZE, self.LEAD = size, round(size * 4 / 3)
        #: Called with the canvas after each new page (a slide draws its title).
        self.on_page = on_page
        self.bottom = self.height - self.MARGIN if bottom is None else bottom
        self.noun = noun
        regular, bold = (_GEIST / _GEIST_FACES[0][0], _GEIST / _GEIST_FACES[1][0])
        if regular.is_file() and bold.is_file():
            self.fonts = {False: self.m.Font(fontfile=str(regular)),
                          True: self.m.Font(fontfile=str(bold))}
        else:
            self.fonts = {False: self.m.Font("helv"), True: self.m.Font("hebo")}
        #: The width of each character at size 1, so a big table measures each
        #: character once and not once for each use (task 7357).
        self.advances: dict[bool, dict[str, float]] = {False: {}, True: {}}
        self.writers: dict[tuple[bool, str], Any] = {}
        self.page: Any = None
        self.y = 0.0
        if page is None:
            self.new_page()
        else:
            self.page, self.y = page, float(y if y is not None else self.MARGIN)

    def flush(self) -> None:
        for (_bold, colour), tw in self.writers.items():
            tw.write_text(self.page, color=_rgb(colour))
        self.writers = {}

    def new_page(self) -> None:
        if self.page is not None:
            self.flush()
        if self.w.doc.page_count >= self.PAGES:
            raise PdfRenderError(f"{self.noun} runs past {self.PAGES} pages.", status=413)
        self.page = self.w.doc.new_page(width=self.width, height=self.height)
        self.w.table_pages += 1
        self.y = self.MARGIN
        if self.on_page is not None:
            self.on_page(self)

    def full(self) -> bool:
        """True when the document has room for no more table pages."""
        return self.w.table_pages >= self.w.table_page_budget

    def spent(self) -> bool:
        """True when the tables of this document wrote all the lines that one
        render has time for (:data:`MAX_TABLE_LINES`)."""
        return self.w.table_lines >= MAX_TABLE_LINES

    def text(self, x: float, y: float, text: str, colour: str, *, bold: bool = False,
             size: float | None = None) -> None:
        tw = self.writers.setdefault((bold, colour), self.m.TextWriter(self.page.rect))
        tw.append((x, y), text, font=self.fonts[bold], fontsize=size or self.SIZE)

    def length(self, text: str, *, bold: bool = False, size: float | None = None) -> float:
        """The width of *text* in points. The sum of the advances, as
        ``Font.text_length`` gives it."""
        known, font = self.advances[bold], self.fonts[bold]
        total = 0.0
        for ch in text:
            advance = known.get(ch)
            if advance is None:
                advance = known[ch] = font.text_length(ch, fontsize=1)
            total += advance
        return total * (size or self.SIZE)

    def wrap(self, text: str, width: float, *, bold: bool = False,
             size: float | None = None) -> list[str]:
        """The lines of *text* in *width* points. A long word breaks by letter."""
        size = size or self.SIZE
        space = self.length(" ", bold=bold, size=size)
        lines: list[str] = []
        for para in text.split("\n"):
            line, used = "", 0.0
            for word in para.split(" "):
                wide = self.length(word, bold=bold, size=size)
                trial = used + space + wide if line else wide
                if trial <= width:
                    line, used = f"{line} {word}" if line else word, trial
                    continue
                if line:
                    lines.append(line)
                while wide > width and len(word) > 1:
                    cut, fill = 1, self.length(word[0], bold=bold, size=size)
                    while cut < len(word):
                        fill += self.length(word[cut], bold=bold, size=size)
                        if fill > width:
                            break
                        cut += 1
                    lines.append(word[:cut])
                    word = word[cut:]
                    wide = self.length(word, bold=bold, size=size)
                line, used = word, wide
            lines.append(line)
        return lines


def _record_fields(cv: _RecordCanvas, c: dict[str, str], pairs: list[tuple[str, str]]) -> None:
    m, inner = cv.MARGIN, cv.width - 2 * cv.MARGIN
    label_w = inner * 0.3
    for label, value in pairs:
        left = cv.wrap(label, label_w - 8)
        right = cv.wrap(value, inner - label_w)
        for i in range(max(len(left), len(right))):
            if cv.y + cv.LEAD > cv.bottom:
                cv.new_page()
            cv.y += cv.LEAD
            if i < len(left):
                cv.text(m, cv.y, left[i], c["muted"])
            if i < len(right):
                cv.text(m + label_w, cv.y, right[i], c["fg"])
        cv.y += 3


class _Grid:
    """The columns of one table on a canvas: widths, header and rows.

    *fit* is a table of a report or a deck: its widths follow the content, a
    number sits right, a row stays on one page, and many columns take a smaller
    type. A record PDF keeps equal columns, so it needs no more pages than
    before and its page cap holds for the same record."""

    def __init__(self, cv: _RecordCanvas, c: dict[str, str], columns: list[str],
                 rows: list[list[str]], *, fit: bool = False) -> None:
        from acb_skills.whatsapp_render import _is_numberish

        if fit and len(columns) > 8:
            cv.SIZE, cv.LEAD = min(cv.SIZE, 7.5), min(cv.LEAD, 10.0)
        self.cv, self.c, self.fit = cv, c, fit
        #: The space between a cell text and the next column.
        self.pad = 8 if fit else 6
        self.numeric = [fit and bool(rows) and all(not r[j] or _is_numberish(r[j]) for r in rows)
                        for j in range(len(columns))]
        avail = cv.width - 2 * cv.MARGIN
        self.widths = (_column_widths(cv, columns, rows, self.numeric, avail) if fit
                       else [avail / len(columns)] * len(columns))
        self.lefts = [cv.MARGIN + sum(self.widths[:j]) for j in range(len(columns))]
        self.heads = self.cells(columns, bold=True)
        self.head_h = cv.LEAD * max(len(h) for h in self.heads) + 6
        #: A very tall header is drawn once, as a first row that may split.
        self.repeat = self.head_h <= (cv.bottom - cv.MARGIN) / 3

    def cells(self, row: list[str], *, bold: bool = False) -> list[list[str]]:
        return [self.cv.wrap(cell, max(self.widths[k] - self.pad, 4.0), bold=bold)
                for k, cell in enumerate(row)]

    def line(self, cells: list[list[str]], i: int, *, bold: bool = False) -> None:
        cv = self.cv
        cv.y += cv.LEAD
        for k, cell in enumerate(cells):
            if i < len(cell):
                x = self.lefts[k]
                if self.numeric[k]:
                    x += max(self.widths[k] - self.pad - cv.length(cell[i], bold=bold), 0.0)
                cv.text(x, cv.y, cell[i], self.c["fg"], bold=bold)

    def rule(self, colour: str, thick: float) -> None:
        cv = self.cv
        cv.page.draw_line((cv.MARGIN, cv.y), (cv.width - cv.MARGIN, cv.y),
                          color=_rgb(colour), width=thick)

    def header(self) -> None:
        cv = self.cv
        tall = max(len(h) for h in self.heads)
        if self.repeat and cv.y + self.head_h + cv.LEAD > cv.bottom:
            cv.new_page()
        for i in range(tall):
            if cv.y + cv.LEAD > cv.bottom:
                cv.new_page()
            self.line(self.heads, i, bold=True)
        cv.y += 4
        self.rule(self.c["border"], 0.8)
        cv.y += 2

    def turn(self) -> None:
        self.cv.new_page()
        if self.repeat:
            self.header()

    def row(self, row: list[str], *, limit: bool) -> bool:
        """Draw one row. False when *limit* stops the table before it ends."""
        cv = self.cv
        cells = self.cells(row)
        lines = max(len(x) for x in cells)
        if limit and cv.spent():
            return False
        room = cv.bottom - cv.MARGIN - (self.head_h if self.repeat else 0) - cv.LEAD
        # On the last page a table may use, a row is drawn whole or not at
        # all, and two lines stay free for the line that says so.
        if limit and cv.full() and cv.y + cv.LEAD * (lines + 2) > cv.bottom:
            return False
        if self.fit and cv.y + cv.LEAD * lines > cv.bottom and cv.LEAD * lines <= room:
            self.turn()
        for i in range(lines):
            if cv.y + cv.LEAD > cv.bottom:
                if limit and cv.full():
                    return False
                self.turn()
            self.line(cells, i)
        cv.w.table_lines += sum(len(x) for x in cells)
        cv.y += 3
        self.rule(self.c["stripe"], 0.4)
        cv.y += 2
        return True


def _column_widths(cv: _RecordCanvas, columns: list[str], rows: list[list[str]],
                   numeric: list[bool], avail: float) -> list[float]:
    """Widths that follow the content: a short column stays narrow, and the
    text columns take the rest. The one rule of the table image."""
    from acb_skills.whatsapp_render import column_widths

    def length(text: str, bold: bool) -> float:
        # A text wider than the page only needs to read as "wide".
        return max(cv.length(line[:200], bold=bold) for line in text.split("\n"))

    need = [max([length(head, True)] + [length(r[j], False) for r in rows]) + 8
            for j, head in enumerate(columns)]
    return column_widths(need, numeric, avail)


def _record_table(cv: _RecordCanvas, c: dict[str, str], columns: list[str],
                  rows: list[list[str]], *, limit: bool = False) -> int:
    """Draw a table from the cursor of *cv*, with every word of every cell.
    A long text wraps and its row grows. A row that fits one page stays whole,
    and the header repeats on each page. Returns the count of rows drawn:
    with *limit*, the table stops before the size limit of the document."""
    # A report or a deck table has a limit. A record PDF has none.
    grid = _Grid(cv, c, columns, rows, fit=limit)
    cv.y += 12
    if limit and (cv.spent() or (cv.full() and cv.y + grid.head_h + cv.LEAD > cv.bottom)):
        return 0
    grid.header()
    for number, row in enumerate(rows):
        if not grid.row(row, limit=limit):
            return number
    return len(rows)


#: The keys of a table part of a report section or a slide.
_TABLE_KEYS = frozenset({"title", "subtitle", "columns", "rows", "notes", "typed"})
#: The most lines under a table: "N of M rows", "Partial", "No row" and a caption.
_MAX_TABLE_NOTES = 4
#: The most cell lines that the tables of one document write. A line costs
#: about 0.25 ms, and a render has :data:`RENDER_TIMEOUT_S`. Past it a table
#: stops and says so, where a timeout would give the member no PDF at all.
MAX_TABLE_LINES = 24_000
#: A note or a caption of a table.
_MAX_NOTE_CHARS = 1200
#: The line under a table that the page cap of the document stopped.
ROWS_LEFT_TEXT = ("This PDF shows the first {shown:,} of {total:,} rows of this table. A PDF "
                  "has a size limit.")


def _table_clean(raw: Any) -> dict[str, Any]:
    """Check a table part as :func:`_record_clean` checks a record: the shape,
    the caps, and each text through :func:`_record_text`.

    A table of a dataset keeps the caps of ``datasets/bounds.py`` (DATA-2g,
    ``datasets.md`` §7a). A table that the model typed (``typed``) keeps the
    caps of ``documents.py``, which drew it."""
    from acb_skills.documents import TABLE_MAX_COLUMNS, TABLE_MAX_ROWS

    from gateway.datasets.bounds import MAX_TABLE_COLUMNS, MAX_TABLE_ROWS

    if not isinstance(raw, dict) or set(raw) - _TABLE_KEYS:
        raise PdfRenderError("A table of the report has a key that is not allowed.")
    columns, rows, notes = raw.get("columns"), raw.get("rows", []), raw.get("notes", [])
    if not isinstance(columns, list) or not isinstance(rows, list) or not isinstance(notes, list):
        raise PdfRenderError("The columns, the rows and the notes of a table must be lists.")
    most_columns, most_rows = ((TABLE_MAX_COLUMNS, TABLE_MAX_ROWS) if raw.get("typed")
                               else (MAX_TABLE_COLUMNS, MAX_TABLE_ROWS))
    if not 1 <= len(columns) <= most_columns:
        raise PdfRenderError(f"A table has 1 to {most_columns} columns.", status=413)
    if len(rows) > most_rows:
        raise PdfRenderError(f"A table has at most {most_rows} rows.", status=413)
    if len(notes) > _MAX_TABLE_NOTES:
        raise PdfRenderError("A table has too many notes.", status=413)
    cut = False

    def text(value: Any, what: str, limit: int) -> str:
        nonlocal cut
        whole = _record_text(value, what, limit + 1)
        cut = cut or len(whole) > limit
        return whole[:limit]

    heads = [text(c, "A column", MAX_RECORD_CELL_CHARS) for c in columns]
    body = []
    for row in rows:
        if not isinstance(row, list) or len(row) != len(heads):
            raise PdfRenderError("Each row must be a list with one cell for each column.")
        body.append([text(c, "A cell", MAX_RECORD_CELL_CHARS) for c in row])
    out = {"title": text(raw.get("title") or "", "The title of a table", MAX_RECORD_LABEL_CHARS),
           "subtitle": text(raw.get("subtitle") or "", "The subtitle of a table",
                            MAX_RECORD_LABEL_CHARS),
           "columns": heads, "rows": body,
           "notes": [text(n, "A note", _MAX_NOTE_CHARS) for n in notes]}
    if cut:
        out["notes"].append(CUT_TEXT)
    return out


def _table_text(cv: _RecordCanvas, text: str, colour: str, *, bold: bool = False,
                size: float | None = None) -> None:
    """Lines of text across the width of a table, on as many pages as they need."""
    size = size or cv.SIZE
    for line in cv.wrap(text, cv.width - 2 * cv.MARGIN, bold=bold, size=size) if text else []:
        if cv.y + size + 3 > cv.bottom:
            cv.new_page()
        cv.y += size + 3
        cv.text(cv.MARGIN, cv.y, line, colour, bold=bold, size=size)


def _draw_table(cv: _RecordCanvas, c: dict[str, str], t: dict[str, Any]) -> None:
    """The title, the subtitle, the rows and the notes of a checked table."""
    _table_text(cv, t["title"], c["fg"], bold=True, size=cv.SIZE + 2)
    _table_text(cv, t["subtitle"], c["muted"])
    shown = _record_table(cv, c, t["columns"], t["rows"], limit=True)
    if shown < len(t["rows"]):
        _table_text(cv, ROWS_LEFT_TEXT.format(shown=shown, total=len(t["rows"])), c["muted"])
    for note in t["notes"]:
        _table_text(cv, note, c["muted"])
    cv.flush()


def _report_table(w: _Writer, page: Any, y: float, bottom: float,
                  raw: Any) -> tuple[Any, float]:
    """Draw one table part of a report from *y* on *page*, with the record
    writer, and return the page and the cursor after it. The header repeats
    on each page."""
    t = _table_clean(raw)
    cv = _RecordCanvas(w, page=page, y=y, bottom=bottom, noun="The report", size=9.5)
    _draw_table(cv, w.c, t)
    return cv.page, cv.y + 14


def _record_to_pdf(layout: dict[str, Any]) -> bytes:
    rec = _record_clean(layout)
    w = _Writer()
    try:
        cv = _RecordCanvas(w)
        c, m = w.c, cv.MARGIN
        if rec["logo"]:
            pix = w.pymupdf.Pixmap(rec["logo"])
            scale = min(160.0 / pix.width, 48.0 / pix.height)
            box = w.pymupdf.Rect(m, cv.y, m + pix.width * scale, cv.y + pix.height * scale)
            cv.page.insert_image(box, stream=rec["logo"], keep_proportion=True)
            cv.y = box.y1 + 14
        for line in cv.wrap(rec["title"], cv.width - 2 * m, bold=True, size=20):
            cv.y += 24
            cv.text(m, cv.y, line, c["fg"], bold=True, size=20)
        cv.y += 14
        _record_fields(cv, c, rec["fields"])
        if rec["columns"]:
            _record_table(cv, c, rec["columns"], rec["rows"])
        if rec["cut"]:
            _table_text(cv, CUT_TEXT, c["muted"])
        cv.flush()
        return w.finish()
    except PdfRenderError:
        raise
    except Exception as exc:
        raise PdfRenderError("The record could not be laid out as a PDF.") from exc


# ── The quote: a fixed A4 layout for one draft quote (CRX 10g-3, task 7296) ──
#
# Spec: ``crm_complete.md`` §16 10g. The caller is ``routes/crm/quotes.py``, and
# ``routes/crm/quote_document.py`` makes the source. ⚠️ Each text comes ready to
# print: this code adds no number, rounds nothing and formats nothing.
#
# Two ways to draw a text. The text writer draws each text that Geist holds, as
# in a record. It joins no letters, so a text with another character (Devanagari,
# Tamil, Arabic) goes through the HTML engine of MuPDF, which shapes it. That text
# is escaped, and the only archive is the font folder. So no markup, link or
# image of a member gets into the file.
#
# A text flows over pages. Nothing is cut, so a quote past MAX_QUOTE_PAGES is a
# refusal. The DRAFT mark is on each page, and the head of the table is on each
# page that has a line of the quote.

#: The most lines and the most pages of one quote.
MAX_QUOTE_LINES = 100
MAX_QUOTE_PAGES = 300
#: The subtotal, the total, and two taxes for each of ten GST rates.
MAX_QUOTE_TOTALS = 22
#: The columns of the table, in their order. Each number is on the right.
QUOTE_COLUMNS = ("no", "picture", "name", "hsn_sac", "qty", "unit", "price", "discount", "amount")
#: The columns that a quote can leave out. Its heads say which columns it has.
_QUOTE_OPTIONAL = frozenset({"picture", "hsn_sac", "unit", "discount"})
_QUOTE_RIGHT = frozenset({"qty", "price", "discount", "amount"})
#: The widest column of a code or a unit, in points. A longer one wraps.
_QUOTE_CODE_WIDTH = 62.0
#: The least width of the product name. With wide numbers, the numbers get smaller.
_QUOTE_NAME_WIDTH = 150.0
#: The room of the picture of a product, in points (OI-6b-5b). It makes a row as high as
#: three lines of a name, so beside it a name needs less width.
_QUOTE_PICTURE = 40.0
_QUOTE_NAME_BESIDE = 100.0
#: The most bytes of one picture on the page. A PNG of two colours can be a JPEG of four
#: times its size, and 100 pictures stay under :data:`MAX_DOCUMENT_PDF_BYTES`.
_QUOTE_PICTURE_BYTES = 64 * 1024
_QUOTE_SIZES = (8.5, 8.0, 7.5, 7.0, 6.5, 6.0)
#: The longest text of a quote. The longest one of a product name has 2,000.
_QUOTE_CHARS = 4000
_QUOTE_KEYS = frozenset({"format", "look", "title", "running", "logo", "pictures", "seller", "facts",
                         "parties", "heads", "lines", "totals", "blocks"})
#: The keys that a quote can leave out. ``options`` is the second table (CRX 10j-1).
_QUOTE_MAY = frozenset({"logo", "pictures", "options"})


@dataclass(frozen=True)
class _QuoteLook:
    """The sizes of one layout (OI-6b-2). Each layout draws the same words in the same order
    with the same code. ⚠️ Add no second drawing function for a layout."""

    #: The size of each text, and of each width that holds a text, against Standard.
    text: float = 1.0
    #: The room between two parts and around a row of the table, against Standard.
    gap: float = 1.0
    title: float = 20.0
    #: The most room of the logo, in points.
    logo: tuple[float, float] = (200.0, 52.0)


#: The layouts that an admin picks (``document_details.LAYOUTS``).
QUOTE_LOOKS = {
    "standard": _QuoteLook(),
    "compact": _QuoteLook(text=0.88, gap=0.4, title=16.0, logo=(150.0, 36.0)),
    "spacious": _QuoteLook(text=1.12, gap=1.8, title=27.0, logo=(260.0, 84.0)),
}
#: The large DRAFT mark. It is paler than each line, so the text over it reads well.
_DRAFT_COLOUR = "#ebeff4"
#: The room for a letter that stands over or under its line, in points.
_SHAPED_PAD = 4.0


def quote_source(quote: dict[str, Any]) -> str:
    """The JSON source of a quote, for ``render_pdf("document", ...)``. It only
    builds the JSON. :func:`document_to_pdf` checks it."""
    pictures = {key: base64.b64encode(data).decode("ascii")
                for key, data in (quote.get("pictures") or {}).items()}
    return record_source({**quote, "pictures": pictures}, layout="quote")


def _quote_pictures(raw: Any, lines: list[dict[str, str]]) -> dict[str, bytes]:
    """The pictures of the products, by the key that a line names. Each one is a PNG or a
    JPEG that decodes, as the logo. A picture that no line names is a refusal, and so is a
    line with a key of no picture. ⚠️ A PNG here has clear parts. MuPDF would write its
    pixels again with little packing, so it becomes a JPEG on white."""
    if not isinstance(raw, dict) or len(raw) > MAX_QUOTE_LINES:
        raise PdfRenderError("The pictures of the quote are no list, or there are too many.")
    if {x["picture"] for x in lines if x.get("picture")} != set(raw):
        raise PdfRenderError("A line of the quote names no picture.")
    import pymupdf

    out: dict[str, bytes] = {}
    for key, one in raw.items():
        data = _record_logo(one, "picture of a product")
        if data is None:
            raise PdfRenderError("A picture of the quote is empty.")
        if not data.startswith(b"\xff\xd8\xff"):
            pix = pymupdf.Pixmap(data)
            if pix.alpha:
                # ``Pixmap(pix, 0)`` drops the clear parts and keeps what hides under them,
                # so the page is drawn on white and read back.
                sheet = pymupdf.open()
                page = sheet.new_page(width=pix.width, height=pix.height)
                page.insert_image(page.rect, pixmap=pix)
                pix = page.get_pixmap(alpha=False)
                sheet.close()
            for quality in (88, 70, 50, 30, 10):
                data = pix.tobytes("jpeg", jpg_quality=quality)
                if len(data) <= _QUOTE_PICTURE_BYTES:
                    break
        out[key] = data
    return out


def _quote_words(raw: Any, keys: tuple[str, ...], what: str) -> dict[str, str]:
    """One object of a quote with exactly *keys*, each as clean text."""
    if not isinstance(raw, dict) or set(raw) != set(keys):
        raise PdfRenderError(f"{what} of the quote does not have its keys.")
    return {k: _record_text(raw[k], what, _QUOTE_CHARS) for k in keys}


def _quote_list(raw: Any, keys: tuple[str, ...], what: str, most: int) -> list[dict[str, str]]:
    if not isinstance(raw, list) or len(raw) > most:
        raise PdfRenderError(f"{what} of the quote is no list, or it is too long.")
    return [_quote_words(x, keys, what) for x in raw]


def _quote_keys(heads: Any) -> tuple[str, ...]:
    """The columns of this quote, in the order of :data:`QUOTE_COLUMNS`."""
    have = set(heads) if isinstance(heads, dict) else set()
    return tuple(k for k in QUOTE_COLUMNS if k in have or k not in _QUOTE_OPTIONAL)


def _quote_clean(layout: dict[str, Any]) -> dict[str, Any]:
    """Check the shape and the caps of a quote, and return clean text."""
    if set(layout) - _QUOTE_MAY != _QUOTE_KEYS - _QUOTE_MAY:
        raise PdfRenderError("The quote does not have its keys.")
    if not isinstance(layout["look"], str) or layout["look"] not in QUOTE_LOOKS:
        raise PdfRenderError("The quote names no layout.")
    raw, more = layout["lines"], layout.get("options")
    if more is not None and (not isinstance(more, dict) or set(more) != {"title", "note", "lines"}):
        raise PdfRenderError("The optional lines of the quote do not have their keys.")
    extra = more["lines"] if more else []
    if (not isinstance(raw, list) or not isinstance(extra, list)
            or len(raw) + len(extra) > MAX_QUOTE_LINES):
        raise PdfRenderError(f"A quote has at most {MAX_QUOTE_LINES} lines.", status=413)
    columns = _quote_keys(layout["heads"])
    lines: list[dict[str, str]] = []
    options: list[dict[str, str]] = []
    for into, one in [*((lines, x) for x in raw), *((options, x) for x in extra)]:
        kind = one.get("kind") if isinstance(one, dict) else None
        if kind not in ("item", "section", "note"):
            raise PdfRenderError("A line of the quote has no kind.")
        into.append(_quote_words(
            one, ("kind", *columns) if kind == "item" else ("kind", "text"), "A line"))
    return {
        "look": layout["look"],
        "title": _record_text(layout["title"], "The title", MAX_RECORD_LABEL_CHARS),
        "running": _record_text(layout["running"], "The title", MAX_RECORD_LABEL_CHARS),
        "seller": _quote_words(layout["seller"], ("name", "text"), "The seller"),
        "facts": _quote_list(layout["facts"], ("label", "value"), "A fact", 8),
        "parties": _quote_list(layout["parties"], ("title", "name", "text"), "A party", 2),
        "heads": _quote_words(layout["heads"], columns, "The head"),
        "lines": lines,
        "totals": _quote_list(layout["totals"], ("label", "value", "strong"), "A total",
                              MAX_QUOTE_TOTALS),
        "blocks": _quote_list(layout["blocks"], ("title", "text"), "A block", 8),
        "logo": _record_logo(layout.get("logo")),
        "pictures": _quote_pictures(layout.get("pictures", {}), lines + options),
        "options": options,
        "options_title": _record_text(more["title"] if more else "", "The title",
                                      MAX_RECORD_LABEL_CHARS),
        "options_note": _record_text(more["note"] if more else "", "The title", _QUOTE_CHARS),
    }


@dataclass(frozen=True)
class _Words:
    """One text of a quote: its place across the page, and its look."""

    x: float
    width: float
    text: str
    colour: str
    size: float = 8.5
    bold: bool = False
    right: bool = False

    @property
    def lead(self) -> float:
        return round(self.size * 1.38, 1)


@dataclass(frozen=True)
class _Picture:
    """The picture of a line, in the row of its texts. An empty key draws nothing."""

    x: float
    side: float
    key: str

    @property
    def lead(self) -> float:
        return self.side if self.key else 0.0


#: A part of a text that one page holds: its height, and what draws it at *y*.
_Piece = tuple[float, Callable[[float], None]]


class _QuoteCanvas(_RecordCanvas):
    """The pages of a quote. :meth:`row` puts texts side by side, and each one goes
    on to the next page when it does not fit."""

    SIZE, LEAD, MARGIN = 8.5, 11.7, 42.0
    PAGES = MAX_QUOTE_PAGES
    #: The room of the page number at the foot.
    FOOT = 58.0

    def __init__(self, w: _Writer, running: str, look: _QuoteLook,
                 pictures: dict[str, bytes] | None = None) -> None:
        self.running, self.look = running, look
        self.pictures = pictures or {}
        #: The place of each picture in the file. A second line of a product uses it again.
        self.drawn: dict[str, int] = {}
        #: What draws the head of the table, while the table runs.
        self.head: Callable[[], None] | None = None
        #: Where the first row of a new page starts.
        self.top = self.MARGIN
        super().__init__(w, bottom=w.pymupdf.paper_rect("a4").height - self.FOOT,
                         noun="The quote")
        self.inner = self.width - 2 * self.MARGIN

    def new_page(self) -> None:
        super().new_page()
        self._draft()
        if self.w.doc.page_count > 1:
            self.text(self.MARGIN, self.MARGIN - 14, self.running, self.w.c["muted"], size=8)
            self.y = self.MARGIN + 6
        if self.head is not None:
            self.head()
        self.top = self.y

    def _draft(self) -> None:
        """The DRAFT mark: large and pale under the text, and small at the top."""
        m, font, size = self.m, self.fonts[True], 132.0
        middle = m.Point(self.width / 2, self.height / 2)
        tw = m.TextWriter(self.page.rect)
        tw.append((middle.x - font.text_length("DRAFT", fontsize=size) / 2,
                   middle.y + size * 0.36), "DRAFT", font=font, fontsize=size)
        tw.write_text(self.page, color=_rgb(_DRAFT_COLOUR), morph=(middle, m.Matrix(52)))
        wide = font.text_length("DRAFT", fontsize=9)
        x1 = self.width - self.MARGIN
        box = m.Rect(x1 - wide - 12, 16, x1, 31)
        self.page.draw_rect(box, color=_rgb(self.w.c["fg"]), width=0.8)
        self.text(box.x0 + 6, box.y1 - 4.2, "DRAFT", self.w.c["fg"], bold=True, size=9)

    def words(self, x: float, width: float, text: str, colour: str, size: float = 8.5,
              **more: bool) -> _Words:
        """A text in the size of the layout. *size* is the one of Standard."""
        return _Words(x, width, text, colour, size=size * self.look.text, **more)

    def skip(self, height: float) -> None:
        """An empty room in the size of the layout."""
        self.y += height * self.look.gap

    def room(self, height: float) -> float:
        """The room that a head or a section keeps under it. A larger layout needs more."""
        return height * max(1.0, self.look.gap)

    def ensure(self, height: float) -> None:
        if self.y + height > self.bottom and self.y > self.top:
            self.new_page()

    def plain(self, text: str, bold: bool) -> bool:
        """The text writer can draw *text*: Geist has each letter, and no mark joins."""
        font = self.fonts[bold]
        return all(unicodedata.category(c)[0] != "M" and font.has_glyph(ord(c))
                   for c in set(text) - {"\n", " "})

    def wrap(self, text: str, width: float, *, bold: bool = False,
             size: float | None = None) -> list[str]:
        """As the wrap of a record, in one pass. That one measures the rest of a long
        word again at each line, and a text of a quote can be one word."""
        room = width / (size or self.SIZE)
        lines: list[str] = []
        for para in text.split("\n"):
            line, used = "", 0.0
            for n, word in enumerate(para.split(" ")):
                part = f" {word}" if n and line else word
                long = self.length(part, bold=bold, size=1)
                if used + long <= room:
                    line, used = line + part, used + long
                    continue
                if line:
                    lines.append(line)
                line, used = "", 0.0
                for c in word:
                    step = self.length(c, bold=bold, size=1)
                    if line and used + step > room:
                        lines.append(line)
                        line, used = "", 0.0
                    line, used = line + c, used + step
            lines.append(line)
        return lines

    def _picture(self, t: _Picture) -> list[_Piece]:
        """The picture in the room of its column, whole and in its own shape."""
        if not t.key:
            return []
        data = self.pictures[t.key]
        pix = self.m.Pixmap(data)
        scale = t.side / max(pix.width, pix.height)
        wide, high = pix.width * scale, pix.height * scale

        def draw(y: float) -> None:
            x = t.x + (t.side - wide) / 2
            box = self.m.Rect(x, y, x + wide, y + high)
            old = self.drawn.get(t.key)
            if old is None:
                self.drawn[t.key] = self.page.insert_image(box, stream=data)
            else:
                self.page.insert_image(box, xref=old)

        return [(high, draw)]

    def pieces(self, t: _Words | _Picture, first: float, rest: float) -> list[_Piece]:
        """*t* cut in parts: the first one is at most *first* high, each other *rest*."""
        if isinstance(t, _Picture):
            return self._picture(t)
        if not t.text:
            return []
        if self.plain(t.text, t.bold):
            return self._written(t, first, rest)
        return self._shaped(t, first, rest)

    def _written(self, t: _Words, first: float, rest: float) -> list[_Piece]:
        lines = self.wrap(t.text, t.width, bold=t.bold, size=t.size)
        out: list[_Piece] = []
        at, room = 0, first
        while at < len(lines):
            part = lines[at:at + int((room + 0.01) // t.lead)]
            at, room = at + len(part), rest

            def draw(y: float, part: list[str] = part) -> None:
                for n, line in enumerate(part):
                    x = t.x
                    if t.right:
                        x += t.width - self.fonts[t.bold].text_length(line, fontsize=t.size)
                    self.text(x, y + n * t.lead + t.lead * 0.77, line, t.colour,
                              bold=t.bold, size=t.size)

            out.append((len(part) * t.lead, draw))
        return out

    def _shaped(self, t: _Words, first: float, rest: float) -> list[_Piece]:
        """One story over several boxes. MuPDF joins the letters and breaks a long word."""
        m, pad = self.m, _SHAPED_PAD
        css = (f"{self.w.faces} body {{margin: 0;}} p {{margin: 0; font-size: {t.size}pt; "
               f"line-height: {t.lead}pt; color: {t.colour}; overflow-wrap: break-word; "
               f"font-weight: {'bold' if t.bold else 'normal'}; "
               f"text-align: {'right' if t.right else 'left'};}}")
        # MuPDF reads a character reference twice, so `&lt;` of a member would print as `<`.
        # A second escape of each `&` keeps the text as it was written.
        words = _html.escape(t.text.replace("&", "&amp;"), quote=True).replace("\n", "<br>")
        story = m.Story(html=f"<p>{words}</p>", user_css=css, archive=self.w.archive)
        buf = io.BytesIO()
        writer = m.DocumentWriter(buf)
        heights: list[float] = []
        more = 1
        while more:
            if len(heights) > self.PAGES:
                raise PdfRenderError(f"{self.noun} runs past {self.PAGES} pages.", status=413)
            room = rest if heights else first
            device = writer.begin_page(m.Rect(0, 0, t.width + 2 * pad, room + 2 * pad))
            more, filled = story.place(m.Rect(pad, pad, pad + t.width, pad + room))
            story.draw(device)
            writer.end_page()
            heights.append(max(0.0, float(filled[3]) - pad))
        writer.close()
        sheet = m.open("pdf", buf.getvalue())

        def draws(n: int, room: float) -> Callable[[float], None]:
            return lambda y: self.page.show_pdf_page(
                m.Rect(t.x - pad, y - pad, t.x + t.width + pad, y + room + pad), sheet, n)

        return [(h, draws(n, rest if n else first)) for n, h in enumerate(heights)]

    def whole(self, t: _Words) -> float:
        """The height of *t* when :meth:`row` keeps it on one page, else 0."""
        rest = self.bottom - self.top
        high = sum(h for h, _ in self.pieces(t, rest, rest))
        return high if high < rest / 2 else 0.0

    def row(self, *texts: _Words | _Picture) -> None:
        """The *texts* side by side, from the cursor. A low row stays on one page."""
        self.ensure(max(t.lead for t in texts))
        rest = self.bottom - self.top
        cells = [self.pieces(t, self.bottom - self.y, rest) for t in texts]
        high = max((sum(h for h, _ in c) for c in cells), default=0.0)
        if max(map(len, cells), default=0) > 1 and self.y > self.top and high < rest / 2:
            self.new_page()
            rest = self.bottom - self.top
            cells = [self.pieces(t, rest, rest) for t in texts]
        for n in range(max(map(len, cells), default=0)):
            if n:
                self.new_page()
            here = [c[n] for c in cells if n < len(c)]
            for _, draw in here:
                draw(self.y)
            self.y += max(h for h, _ in here)

    def rule(self, colour: str, width: float) -> None:
        self.page.draw_line((self.MARGIN, self.y), (self.width - self.MARGIN, self.y),
                            color=_rgb(colour), width=width)


def _quote_columns(cv: _QuoteCanvas, q: dict[str, Any]) -> tuple[float, dict[str, tuple[float, float]]]:
    """The size of the text of the table, and the place and the width of each column. Each
    number gets the room of the longest one, so none wraps and none meets the next. The
    pictures go when the names have too little room beside them in each size."""
    keys = [k for k in q["heads"] if k != "picture"]
    size, places = _quote_places(cv, q, keys, _QUOTE_NAME_WIDTH)
    if places["name"][1] < _QUOTE_NAME_WIDTH / 2:
        raise PdfRenderError("The numbers of the quote are too wide for a page.")
    if "picture" in q["heads"]:
        small, beside = _quote_places(cv, q, list(q["heads"]), _QUOTE_NAME_BESIDE)
        if beside["name"][1] >= _QUOTE_NAME_BESIDE:
            return small, beside
    return size, places


def _quote_places(cv: _QuoteCanvas, q: dict[str, Any], keys: list[str],
                  least: float) -> tuple[float, dict[str, tuple[float, float]]]:
    """The columns *keys* in the largest size that gives the name *least* points."""
    items = [x for x in (*q["lines"], *q["options"]) if x["kind"] == "item"]
    largest = _QUOTE_SIZES[0] * cv.look.text
    for size in (largest, *(s for s in _QUOTE_SIZES if s < largest)):
        wide: dict[str, float] = {}
        for key in keys:
            if key == "name":
                continue
            if key == "picture":
                wide[key] = _QUOTE_PICTURE
                continue
            wide[key] = max([cv.fonts[True].text_length(q["heads"][key], fontsize=size),
                             *(cv.fonts[False].text_length(x[key], fontsize=size)
                               for x in items)]) + 1
            if key in ("hsn_sac", "unit"):
                wide[key] = min(wide[key], _QUOTE_CODE_WIDTH)
        gaps = 9.0 * (len(keys) - 1)
        wide["name"] = cv.inner - gaps - sum(wide.values())
        if wide["name"] >= least:
            break
    x, places = cv.MARGIN, {}
    for key in keys:
        places[key] = (x, wide[key])
        x += wide[key] + 9.0
    return size, places


def _quote_table(cv: _QuoteCanvas, q: dict[str, Any], lines: list[dict[str, str]]) -> None:
    """The table of *lines*. The two tables of a quote have the same columns, because
    :func:`_quote_columns` reads the lines of both."""
    c, (size, places) = cv.w.c, _quote_columns(cv, q)

    def cells(row: dict[str, str], *, bold: bool = False) -> list[_Words | _Picture]:
        name = 8.5 * cv.look.text
        return [_Picture(*places[k], row[k]) if k == "picture" and not bold else
                _Words(*places[k], row[k], c["fg"], size=size if k != "name" or bold else name,
                       bold=bold, right=k in _QUOTE_RIGHT) for k in places]

    def head() -> None:
        # Drawn by hand: a head never asks for a new page.
        texts = cells(q["heads"], bold=True)
        high = 0.0
        for t in texts:
            for part, draw in cv.pieces(t, 60, 60)[:1]:
                draw(cv.y)
                high = max(high, part)
        cv.y += high + 3
        cv.rule(c["fg"], 0.8)
        cv.skip(5)

    cv.skip(10)
    name_x = places["name"][0]
    wide = cv.width - cv.MARGIN - name_x

    def section(text: str) -> tuple[Any, float]:
        t = cv.words(name_x, wide, text, c["fg"], size=9, bold=True)
        return t, sum(h for h, _ in cv.pieces(t, 700, 700))

    # A section that stands first stays with the head and its product, also when it is long.
    picture = _QUOTE_PICTURE if "picture" in places else 0.0
    opening = lines[0] if lines else {"kind": ""}
    cv.ensure(cv.room(70) + (section(opening["text"])[1] if opening["kind"] == "section" else 0.0))
    head()
    cv.head = head
    for line in lines:
        if line["kind"] == "section":
            # A section never ends a page: it keeps the room of its first line.
            t, high = section(line["text"])
            # A row with a picture needs the height of the picture.
            cv.ensure(high + max(cv.room(40), picture + 4 + 5 * cv.look.gap))
            # Two sections in a row keep a white line between them.
            above = min(3.0, 5 * cv.look.gap - 1)
            cv.page.draw_rect(cv.m.Rect(cv.MARGIN, cv.y - above, cv.width - cv.MARGIN, cv.y + high + 3),
                              color=None, fill=_rgb(c["stripe"]))
            cv.row(t)
            cv.y += 3
            cv.skip(5)
            continue
        if line["kind"] == "note":
            cv.row(cv.words(name_x, wide, line["text"], c["muted"]))
        else:
            cv.row(*cells(line))
        cv.skip(3)
        cv.rule(c["border"], 0.4)
        cv.skip(5)
    cv.head = None


def _quote_head(cv: _QuoteCanvas, q: dict[str, Any]) -> None:
    """The logo, the seller, the dates and the two addresses."""
    m, c, k = cv.MARGIN, cv.w.c, cv.look.text
    right = cv.width - m
    top = cv.y
    if q["logo"]:
        pix = cv.m.Pixmap(q["logo"])
        scale = min(cv.look.logo[0] / pix.width, cv.look.logo[1] / pix.height)
        box = cv.m.Rect(m, top, m + pix.width * scale, top + pix.height * scale)
        cv.page.insert_image(box, stream=q["logo"], keep_proportion=True)
        cv.y = box.y1 + 10 * cv.look.gap
    left = cv.y
    # The title sits beside the logo, over the dates.
    cv.y = top
    cv.row(_Words(right - 220, 220, q["title"], c["fg"], size=cv.look.title, bold=True, right=True))
    below = cv.y + 6
    cv.y = left
    wide = cv.inner - 200 * k  # The dates stand beside it, and the title ends 40 points further in.
    cv.row(cv.words(m, wide - 40, q["seller"]["name"], c["fg"], size=12, bold=True))
    cv.y = max(cv.y + 2, below)
    labels, values = ("\n".join(f[key] for f in q["facts"]) for key in ("label", "value"))
    # A wide number of a quote gets more room. A break in it reads as another number, and
    # it moves the facts after it away from their labels.
    room = max([92 * k, *(cv.fonts[False].text_length(word, fontsize=8.5 * k) + 1
                          for word in values.split())])
    more = room - 92 * k
    cv.row(cv.words(m, wide - more, q["seller"]["text"], c["fg"]),
           cv.words(right - 180 * k - more, 84 * k, labels, c["muted"]),
           cv.words(right - room, room, values, c["fg"], right=True))
    cv.skip(12)
    if not q["parties"]:
        return
    cv.rule(c["border"], 0.6)
    cv.skip(8)
    half = (cv.inner - 24) / 2
    places = [m + n * (half + 24) for n in range(len(q["parties"]))]
    for key, look in (("title", {"colour": c["muted"], "size": 8}),
                      ("name", {"colour": c["fg"], "size": 9.5, "bold": True}),
                      ("text", {"colour": c["fg"]})):
        texts = [cv.words(x, half, p[key], **look)
                 for x, p in zip(places, q["parties"], strict=True)]
        if any(t.text for t in texts):
            cv.row(*texts)
            cv.skip(2)
    cv.skip(4)


def _quote_options(cv: _QuoteCanvas, q: dict[str, Any]) -> None:
    """The optional lines after the totals, in a table of their own. The title and the note
    stay with the head of the table, its first section and up to four lines of its first name.
    A note of a section can take that room."""
    if not q.get("options"):
        return
    m, c = cv.MARGIN, cv.w.c
    title = cv.words(m, cv.inner, q["options_title"], c["fg"], size=11, bold=True)
    note = cv.words(m, cv.inner, q["options_note"], c["muted"])
    first, name = q["options"][0], _quote_columns(cv, q)[1]["name"][0]
    over = cv.whole(cv.words(name, cv.width - m - name, first["text"], c["fg"], size=9, bold=True)
                    ) if first["kind"] == "section" else 0.0
    cv.skip(14)
    cv.ensure(cv.room(70) + 12 * cv.look.gap + cv.whole(title) + cv.whole(note) + over
              + (_QUOTE_PICTURE if q["pictures"] else 0.0))
    cv.row(title)
    cv.skip(2)
    cv.row(note)
    _quote_table(cv, q, q["options"])


def _quote_foot(cv: _QuoteCanvas, q: dict[str, Any]) -> None:
    """The totals, the optional lines, then the terms and the bank."""
    m, c, k = cv.MARGIN, cv.w.c, cv.look.text
    x = cv.width - m - 260 * k
    cv.skip(4)
    cv.ensure((12 * k + 6 * cv.look.gap) * len(q["totals"]))
    for total in q["totals"]:
        strong = bool(total["strong"])
        look: dict[str, Any] = {"colour": c["fg"] if strong else c["muted"],
                                "size": 10.5 if strong else 8.5, "bold": strong}
        if total["value"]:
            cv.row(cv.words(x, 120 * k, total["label"], **look),
                   cv.words(x + 124 * k, 136 * k, total["value"], right=True, **look))
        else:
            cv.row(cv.words(x, 260 * k, total["label"], right=True, **look))
        cv.skip(4)
    _quote_options(cv, q)
    for block in q["blocks"]:
        cv.skip(10)
        title = cv.words(m, cv.inner, block["title"], c["fg"], size=9, bold=True)
        text = cv.words(m, cv.inner, block["text"], c["fg"])
        # ``row`` moves a text that is lower than half a page to the next page whole. So
        # the title goes with it. A longer text breaks, and two of its lines stay here.
        # MuPDF breaks a shaped text in a box of its own height, so the room has a little more.
        high = cv.whole(text)
        cv.ensure(max(48.0, title.lead + 2 * cv.look.gap + high + 1) if high else 48.0)
        cv.row(title)
        cv.skip(2)
        cv.row(text)


def _quote_to_pdf(layout: dict[str, Any]) -> bytes:
    q = _quote_clean(layout)
    w = _Writer()
    try:
        cv = _QuoteCanvas(w, q["running"], QUOTE_LOOKS[q["look"]], q["pictures"])
        _quote_head(cv, q)
        _quote_table(cv, q, q["lines"])
        _quote_foot(cv, q)
        cv.flush()
        total = w.doc.page_count
        page: Any
        for n, page in enumerate(w.doc, start=1):  # type: ignore[arg-type]
            cv.page, cv.y = page, cv.height - 40
            cv.rule(w.c["border"], 0.5)
            said = f"Page {n} of {total}"
            x = cv.width - cv.MARGIN - cv.fonts[False].text_length(said, fontsize=8)
            cv.text(cv.MARGIN, cv.y + 13, q["running"], w.c["muted"], size=8)
            cv.text(x, cv.y + 13, said, w.c["muted"], size=8)
            cv.flush()
        return w.finish()
    except PdfRenderError:
        raise
    except Exception as exc:
        raise PdfRenderError("The quote could not be laid out as a PDF.") from exc


def _table_page_budget(layout: dict[str, Any]) -> int:
    """The pages that the tables of a deck or a report may add, so that the
    whole document keeps to :data:`MAX_DOCUMENT_PAGES`.

    The rest of the document is counted, not guessed: a slide is one page, and
    a report is laid out once with no table. Each table keeps two pages back,
    for its last line and for the break it moves."""
    key = "slides" if layout["format"] == "deck" else "sections"
    parts = [p for p in layout[key] if isinstance(p, dict)]
    tables = sum(1 for p in parts if p.get("table") is not None)
    if not tables:
        return 0
    if key == "slides":
        base = len(parts)
    else:
        draft = _Writer()
        try:
            _report(draft, {**layout, "sections": [
                {k: v for k, v in p.items() if k != "table"} for p in parts]})
            base = draft.doc.page_count
        finally:
            draft.doc.close()
    return max(MAX_DOCUMENT_PAGES - base - 2 * tables, 0)


def document_to_pdf(source: str) -> bytes:
    """A checked document layout as a PDF: a 16:9 deck, an A4 report, an A4
    record (:func:`record_source`) or an A4 quote (:func:`quote_source`).

    Pure, like :func:`html_to_pdf`: no network, and no file but the font
    folder. ⚠️ **It runs in the worker only.** A caller uses
    :func:`render_pdf` with the kind ``document``.
    """
    _check_size(source, MAX_DOCUMENT_BYTES)
    try:
        layout = json.loads(source)
    except ValueError as exc:
        raise PdfRenderError("The document layout is not JSON.", status=422) from exc
    if isinstance(layout, dict) and layout.get("format") == "record":
        return _record_to_pdf(layout)
    if isinstance(layout, dict) and layout.get("format") == "quote":
        return _quote_to_pdf(layout)
    if not isinstance(layout, dict) or layout.get("format") not in ("deck", "report") \
            or not isinstance(layout.get(
                "slides" if layout.get("format") == "deck" else "sections"), list):
        raise PdfRenderError("The document layout has no deck or report.", status=422)
    w = _Writer()
    try:
        w.table_page_budget = _table_page_budget(layout)
        if layout["format"] == "deck":
            _deck(w, layout)
            w.footers(str(layout.get("title") or ""), DECK_SIZE, 48.0)
        else:
            _report(w, layout)
            paper = w.pymupdf.paper_rect("a4")
            w.footers(str(layout.get("title") or ""), (paper.width, paper.height), 54.0)
        return w.finish()
    except PdfRenderError:
        raise
    except Exception as exc:
        raise PdfRenderError("The document could not be laid out as a PDF.") from exc


# ── Out of process ───────────────────────────────────────────────────────────
#
# ⚠️ MuPDF is C. A crash in it is a crash of the process that called it, and
# a slow layout holds the GIL. So a route never lays out in the gateway
# process: `render_pdf` starts this module as a child, hands it the source on
# stdin, and reads the PDF from stdout. The parent kills a child that runs past
# RENDER_TIMEOUT_S. A child that dies is a refusal, not an outage.

_EXIT_REFUSED = 2

#: How long a render waits for a free slot before it answers 503. The wait is
#: an ``await``: it holds no thread, so a flood of renders cannot starve the
#: default executor that the gateway's other 52 ``to_thread`` sites share
#: (fix round 3, P1: 36 queued renders once delayed an unrelated
#: ``to_thread`` by 38 s).
SLOT_WAIT_S = 2.0


# One semaphore per event loop. An asyncio primitive binds to the first loop
# that waits on it, and the tests run many loops.
_slots: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()


def _slot_semaphore() -> Any:
    import asyncio

    loop = asyncio.get_running_loop()
    sem = _slots.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(MAX_CONCURRENT_RENDERS)
        _slots[loop] = sem
    return sem


def _worker_argv(kind: str) -> list[str]:
    """The child's command line. A test replaces it to simulate a crash."""
    return [sys.executable, "-m", "gateway.pdf_render", kind]


def _child_env() -> dict[str, str]:
    """The child's env: only ``acb_common.child_env``'s allowlist (WS-49 BH-1).

    The gateway's environment holds database URLs, provider keys and the
    internal bearer, and a child that parses untrusted HTML must not hold
    them (fix round 3, hardening). The allowlist keeps ``PYTHONPATH`` and
    ``VIRTUAL_ENV``, which ``python -m gateway.pdf_render`` needs. The child
    writes bytes to stdout, so no encoding setting is needed.
    """
    return child_env()


def _outcome(returncode: int | None, stdout: bytes, stderr: bytes) -> bytes:
    if returncode == 0 and stdout.startswith(b"%PDF"):
        return stdout
    if returncode == _EXIT_REFUSED:
        status, _, message = stderr.decode("utf-8", "replace").partition("|")
        if status.isdigit():
            message = message.strip()
            # AROH-3c: the child has no BRAND in its environment, so the
            # parent names the product in the one line that holds the word.
            if message.startswith("A visual is not an image"):
                message = branded("A visual is not an image that Metorite drew.")
            raise PdfRenderError(message, status=int(status))
    raise PdfRenderError("The document could not be laid out as a PDF.")


def _timed_out(timeout: float) -> PdfRenderError:
    return PdfRenderError(
        f"The PDF took longer than {int(timeout)} seconds to lay out. "
        "Try a shorter document.",
        status=503,
    )


def _run_child_blocking(kind: str, source: str, timeout: float) -> bytes:
    """The fallback for an event loop that cannot spawn a subprocess (the
    Windows selector loop). It runs in a thread, but only once a slot is held,
    so at most MAX_CONCURRENT_RENDERS threads ever wait here."""
    try:
        done = subprocess.run(  # our own module, no shell
            _worker_argv(kind),
            input=source.encode("utf-8"),
            capture_output=True,
            timeout=timeout,
            check=False,
            env=_child_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise _timed_out(timeout) from exc
    except OSError as exc:
        raise PdfRenderError("The PDF renderer could not start. Try again.", status=503) from exc
    return _outcome(done.returncode, done.stdout, done.stderr)


async def _run_child(kind: str, source: str, timeout: float) -> bytes:
    """Lay out in a child process with no pool thread waiting on it.

    The child is killed and reaped on a timeout, and also when the caller is
    cancelled (a client that went away), so no layout outlives its request.
    """
    import asyncio

    try:
        proc = await asyncio.create_subprocess_exec(
            *_worker_argv(kind),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_child_env(),
        )
    except NotImplementedError:
        return await asyncio.to_thread(_run_child_blocking, kind, source, timeout)
    except OSError as exc:
        raise PdfRenderError("The PDF renderer could not start. Try again.", status=503) from exc
    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(source.encode("utf-8")), timeout
        )
    except TimeoutError as exc:
        raise _timed_out(timeout) from exc
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    return _outcome(proc.returncode, stdout, stderr)


#: The members with a render in flight in this process. One each (fix round
#: 4): one member must not hold every slot and turn the renderer away for
#: every other tenant. Keyed by the AUTHENTICATED email the route passes,
#: never by anything in the request.
_members_rendering: set[str] = set()

#: The organizations with a render in flight, each mapped to the event its
#: render sets when it ends. One each (fix round 5): with two slots on the
#: box, one tenant with two seats could otherwise hold both. Keyed by the
#: tenant the authenticated request bound (``current_tenant()`` at the
#: route), never by request input. A request with no bound tenant shares one
#: key, ``"unbound"``: that fails toward fairness, not toward a second slot.
_orgs_rendering: dict[str, Any] = {}

#: How long a second member of one organization waits for that
#: organization's render to end, then 429 (follow-up to fix round 5). Two
#: colleagues who download at the same moment must both get a file. A
#: 286-page report takes 5 to 6 s on the 2-CPU box, so 8 s covers it. The
#: wait is an ``await`` on an event and holds no thread.
ORG_WAIT_S = 8.0


def _org_busy() -> PdfRenderError:
    return PdfRenderError(
        "A PDF is already being made for your organization. Try again in a moment.",
        status=429,
    )


async def _take_org_turn(tenant: str) -> None:
    """Wait up to :data:`ORG_WAIT_S` for ``tenant`` to have no render, then
    claim it. The check and the claim run with no ``await`` between them, so
    two waiters cannot both claim.

    It is NOT a queue. The order in which waiters wake is best effort, and a
    request that arrives just as a render ends can claim before a waiter
    wakes. Over HTTP that stays fair, because the member cap gives each
    member one render at a time. So a member's next render is a new request,
    one round trip later, and a waiting colleague wakes first."""
    import asyncio

    loop = asyncio.get_running_loop()
    deadline = loop.time() + ORG_WAIT_S
    while tenant in _orgs_rendering:
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise _org_busy()
        try:
            await asyncio.wait_for(_orgs_rendering[tenant].wait(), remaining)
        except TimeoutError as exc:
            raise _org_busy() from exc
    _orgs_rendering[tenant] = asyncio.Event()


def _end_org_turn(tenant: str) -> None:
    done = _orgs_rendering.pop(tenant, None)
    if done is not None:
        done.set()


#: What a held turn of :func:`render_turn` gives: a layout in the child process.
Render = Callable[[str, str], Awaitable[bytes]]


@asynccontextmanager
async def render_turn(*, member: str, org: str | None) -> AsyncIterator[Render]:
    """Hold the one render of *member*, the one render of *org* and a slot of the
    renderer, and give the function that lays out.

    ⚠️ A caller that holds a database session while it renders takes the turn FIRST
    (``routes/crm/quotes.py``). Each wait of the turn then holds no connection, so a
    burst of downloads cannot empty the pool. The refusals are of :func:`render_pdf`.
    """
    import asyncio

    who = (member or "").strip().lower()
    tenant = str(org) if org else "unbound"
    if who in _members_rendering:
        raise PdfRenderError(
            "A PDF is already being made for you. Wait for it, then try again.",
            status=429,
        )
    _members_rendering.add(who)
    try:
        await _take_org_turn(tenant)
    except BaseException:
        _members_rendering.discard(who)
        raise
    try:
        sem = _slot_semaphore()
        try:
            await asyncio.wait_for(sem.acquire(), SLOT_WAIT_S)
        except TimeoutError as exc:
            raise PdfRenderError(
                "The PDF renderer is busy. Try again in a moment.", status=503
            ) from exc

        async def lay_out(kind: str, source: str) -> bytes:
            _check_render(kind, source)
            return await _run_child(kind, source, RENDER_TIMEOUT_S)

        try:
            yield lay_out
        finally:
            sem.release()
    finally:
        _members_rendering.discard(who)
        _end_org_turn(tenant)


def _check_render(kind: str, source: str) -> None:
    if kind not in ("markdown", "html", "document"):
        raise PdfRenderError(f"A {kind} file cannot become a PDF.", status=415)
    _check_size(source, MAX_DOCUMENT_BYTES if kind == "document" else MAX_SOURCE_BYTES)


async def render_pdf(
    kind: str, source: str, *, member: str, org: str | None
) -> bytes:
    """The one way a route makes a PDF: in a child process, with a timeout.

    ``member`` is the caller's authenticated email and ``org`` the tenant the
    request bound. A second render for the same member while one runs is
    refused at once with 429. A second render for the same organization
    waits up to :data:`ORG_WAIT_S` for the first to end, then gets 429. The
    size check runs first, so an oversize body never starts a child. Each
    wait is an ``await`` with a bound, so a busy renderer answers 503 and
    holds no thread. Every failure is a :class:`PdfRenderError` with an HTTP
    status.
    """
    _check_render(kind, source)
    async with render_turn(member=member, org=org) as lay_out:
        return await lay_out(kind, source)


def _worker_main(kind: str) -> int:
    source = sys.stdin.buffer.read().decode("utf-8", "replace")
    try:
        pdf = source_to_pdf(kind, source)
    except PdfRenderError as exc:
        sys.stderr.write(f"{exc.status}|{exc}")
        return _EXIT_REFUSED
    sys.stdout.buffer.write(pdf)
    sys.stdout.buffer.flush()
    return 0


_UNSAFE_NAME = re.compile(r'[\x00-\x1f\x7f"\\/]')


def pdf_filename(name: str) -> str:
    """``report.md`` → ``report.pdf``. Quotes, slashes and control bytes go."""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    stem = _UNSAFE_NAME.sub("_", stem).strip() or "document"
    return f"{stem[:120]}.pdf"


def attachment_disposition(filename: str, *, inline: bool = False) -> str:
    """A ``Content-Disposition`` value that survives any name. With *inline* the
    browser may show the file, else it downloads.

    The plain ``filename`` carries an ASCII copy for old clients. ``filename*``
    carries the real name, UTF-8 and percent-encoded (RFC 6266), so a report
    named in Hindi keeps its name.
    """
    ascii_name = filename.encode("ascii", "replace").decode("ascii").replace("?", "_")
    ascii_name = _UNSAFE_NAME.sub("_", ascii_name)
    how = "inline" if inline else "attachment"
    return f"{how}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


__all__ = [
    "DECK_SIZE",
    "MAX_DEPTH",
    "MAX_DOCUMENT_BYTES",
    "MAX_DOCUMENT_PAGES",
    "MAX_DOCUMENT_PDF_BYTES",
    "MAX_PAGES",
    "MAX_QUOTE_LINES",
    "MAX_QUOTE_PAGES",
    "MAX_SOURCE_BYTES",
    "MAX_WORD_CHARS",
    "ORG_WAIT_S",
    "PRE_WRAP_COLUMNS",
    "QUOTE_COLUMNS",
    "RENDER_TIMEOUT_S",
    "SOURCE_KINDS",
    "PdfRenderError",
    "attachment_disposition",
    "check_repeated_runs",
    "check_word_lengths",
    "document_to_pdf",
    "html_to_pdf",
    "markdown_to_html",
    "markdown_to_pdf",
    "pdf_filename",
    "quote_source",
    "record_source",
    "render_pdf",
    "render_turn",
    "sanitize_html",
    "source_to_pdf",
    "wrap_pre_lines",
]


if __name__ == "__main__":
    raise SystemExit(_worker_main(sys.argv[1] if len(sys.argv) > 1 else ""))
