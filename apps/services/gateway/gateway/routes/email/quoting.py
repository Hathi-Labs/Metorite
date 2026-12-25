"""Quoted / trailing-mail detection — the Python counterpart of the frontend's
``email/lib/quoting.ts``.

A reply carries the whole earlier conversation quoted underneath the new text.
Two server-side jobs need to know where that boundary is:

* **Signing** — the account signature belongs directly under the *new* text, not
  at the very bottom of the message. Appending it to the end put it below the
  quoted thread on every signed reply.
* **Drafting** — the AI drafter is told never to quote the thread back; this is
  the belt-and-braces strip for when it does anyway.

The markers mirror ``TEXT_BOUNDARY`` / ``findQuoteBoundary`` in quoting.ts, so
the client and the server agree on where a quote starts. Both splitters are
conservative: anything they can't confidently split is returned whole, because
losing the user's own words is far worse than a misplaced signature.
"""
from __future__ import annotations

import re

from acb_common.linear_text import sub_closed

_QUOTED_LINE = re.compile(r"^>")
_WROTE_LINE = re.compile(r"^\s*On\b.+\bwrote:\s*$", re.IGNORECASE)
#: The header lines that quote each line under them, to the end of the body
#: (:func:`trailing_quote_start`).
_TO_THE_END: tuple[re.Pattern[str], ...] = (
    re.compile(r"^-{2,}\s*Original Message\s*-{2,}", re.IGNORECASE),
    re.compile(r"^-{2,}\s*Forwarded message\s*-{2,}", re.IGNORECASE),
    re.compile(r"^_{5,}\s*$"),
)
# Plain-text markers that begin a quoted block (quoting.ts TEXT_BOUNDARY).
_TEXT_BOUNDARY: tuple[re.Pattern[str], ...] = (
    _QUOTED_LINE,
    _WROTE_LINE,
    *_TO_THE_END,
    re.compile(r"^From:\s.+\S", re.IGNORECASE),
)
_FROM_LINE = re.compile(r"^From:\s", re.IGNORECASE)
_HEADER_AHEAD = re.compile(r"\n(Sent|Date|To|Subject):", re.IGNORECASE)


def _can_mark(line: str) -> bool:
    """False for a blank line, and for a line whose first character starts no
    pattern above. A body of 500,000 short lines then reads in time."""
    return line.strip() != "" and (line[0] in ">-_FfOo" or line[0].isspace())


def split_quoted_text(text: str) -> tuple[str, str]:
    """Split a plain-text body into ``(new_text, quoted_trailing)``.

    ``quoted_trailing`` is "" when there is no quote, when the quote would start
    at line 0 (a forward that is *only* a quote), or when nothing meaningful is
    left above it — in those cases ``new_text`` is the input verbatim.
    """
    lines = (text or "").split("\n")
    idx = -1
    # Scanned from line 0, unlike quoting.ts (which starts at 1). If the FIRST
    # line is already inside a quote the whole body is one — the ``idx < 1``
    # guard below then returns it whole, instead of cutting between two quoted
    # lines and signing in the middle of somebody else's email.
    for i in range(len(lines)):
        line = lines[i]
        if not _can_mark(line) or not any(rx.match(line) for rx in _TEXT_BOUNDARY):
            continue
        # "From:" alone is a weak signal — only a quote boundary when it heads a
        # header block (a nearby Sent/Date/To/Subject line follows). Otherwise a
        # sentence like "From: the team" would truncate the message.
        if _FROM_LINE.match(line):
            ahead = "\n" + "\n".join(lines[i:i + 5])
            if not _HEADER_AHEAD.search(ahead):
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


# ── The trailing quote block (WS-17 SG-5a, §23.3.6 decision 2) ──────────────


def _from_header(lines: list[str], i: int) -> bool:
    """True when line ``i`` is a "From:" line that heads a header block, by
    the test of :func:`split_quoted_text`."""
    return bool(_FROM_LINE.match(lines[i])) and bool(
        _HEADER_AHEAD.search("\n" + "\n".join(lines[i:i + 5])))


def _next_text(lines: list[str], i: int) -> str:
    """The first line with text under line ``i``, or ``""``. A slice of
    ``lines`` here copied the rest of the body for each "On ... wrote:"."""
    for j in range(i + 1, len(lines)):
        if lines[j].strip():
            return lines[j]
    return ""


def _trailing_run(lines: list[str]) -> int:
    """The first line of the ``>`` block at the end of ``lines``, with the
    "On ... wrote:" line above it, or ``len(lines)`` when the text does not
    end in a ``>`` line."""
    run = len(lines)
    while run > 0 and (not lines[run - 1].strip() or _QUOTED_LINE.match(lines[run - 1])):
        run -= 1
    while run < len(lines) and not lines[run].strip():
        run += 1
    if run == len(lines):
        return run
    above = run - 1
    while above >= 0 and not lines[above].strip():
        above -= 1
    return above if above >= 0 and _WROTE_LINE.match(lines[above]) else run


def trailing_quote_start(text: str, *, from_block_quotes: bool = False) -> int:
    """The index of the first character of the trailing quote block of
    ``text``, or ``len(text)`` when the text ends in new text.

    The quote rule of a rendered signature reads this (``signature.py``,
    SG-5a). The split above cuts at the FIRST mark. So a quote mark that the
    member put above the form made the form read as quoted (review round 2,
    P1). Here:

    * A ``>`` block quotes only its own lines, so the answer under it is new
      text. The trailing ``>`` block takes the "On ... wrote:" line above it.
    * A Forwarded line, an Original Message line, a line of underscores and a
      bare "On ... wrote:" quote each line under them, to the end. So a
      pasted forward above the form is part of the quote (the known limit).
    * A From and Sent block quotes to the end only when no ``>`` block trails
      the text. Above a trailing ``>`` block it is new text.

    Unlike the split, a quote at line 0 is a quote (review round 2, P3).

    ``from_block_quotes`` True makes a From and Sent block quote to the end
    always. The insert of a form passes it, so a form goes above an Outlook
    quote that holds a ``>`` block (review round 3)."""
    text = text or ""
    lines = text.split("\n")
    run = _trailing_run(lines)
    start = run
    for i in range(run):
        line = lines[i]
        if not _can_mark(line) or _QUOTED_LINE.match(line):
            continue
        if any(rx.match(line) for rx in _TO_THE_END):
            start = i
            break
        if _WROTE_LINE.match(line) and not _QUOTED_LINE.match(_next_text(lines, i)):
            start = i
            break
        if (from_block_quotes or run == len(lines)) and _from_header(lines, i):
            start = i
            break
    if start >= len(lines):
        return len(text)
    return sum(len(x) + 1 for x in lines[:start])


# ── Who wrote the quoted mails (WS-MIQ MIQ-9p, D-EM-80) ──────────────────────

#: How much of a body :func:`quoted_senders` reads, in characters.
HEADERS_IN = 8000
_SENDER_LINE = re.compile(r"From\s?:", re.IGNORECASE)
_HEADER_LINE = re.compile(r"(?:Sent|Date|To|Subject|Cc)\s?:", re.IGNORECASE)
_SAYS_WROTE = re.compile(r"\bwrote:$", re.IGNORECASE)
_SAYS_ON = re.compile(r"On\b", re.IGNORECASE)
#: Each run has a bound, so a long line with no "@" reads in linear time.
_ADDRESS = re.compile(
    r"[^\s<>()\[\]{}:;,\"'|@]{1,64}@([\w-]{1,63}(?:\.[\w-]{1,63}){1,8})")


def quoted_senders(text: str) -> frozenset[str] | None:
    """The address of the writer of each mail that ``text`` quotes or forwards, in
    lower case. Empty: no header. None: a header names a writer and gives no address,
    so the list is not complete.

    Two shapes: a "From:" line with another header line in the next 4 lines, and a line
    that ends with "wrote:", which a client can break into three. ">", "*" and spaces
    can stand before each one, and a second forward is only one more header.

    ⚠️ Any sender can write such a header. Never use the answer as an identity."""
    # A cut address is never read: its line has no other header line under it.
    head = (text or "")[:HEADERS_IN]
    raw = head.split("\n")
    found: set[str] = set()
    for i, low in enumerate(head.lower().split("\n")):
        if "from" not in low and "wrote" not in low:
            continue  # Most lines, so one mail reads in much less than 1 ms.
        first = max(i - 2, 0)
        lines = [x.replace("*", "").strip("> \t\r\u00a0") for x in raw[first:i + 5]]
        at = i - first
        line = lines[at]
        if _SENDER_LINE.match(line):
            if not any(_HEADER_LINE.match(x) for x in lines[at + 1:]):
                continue
            under = "" if _HEADER_LINE.match(lines[at + 1]) else lines[at + 1]
            said = line if _ADDRESS.search(line) else under
        elif _SAYS_WROTE.search(line):
            start = next((j for j in range(at, -1, -1) if _SAYS_ON.match(lines[j])), at)
            said = " ".join(lines[start:at + 1])
            if start == at and not _SAYS_ON.match(line) and not _ADDRESS.search(line):
                continue  # "As he wrote:" is prose.
        else:
            continue
        addresses = {m.group(0).lower() for m in _ADDRESS.finditer(said)}
        if not addresses:
            return None
        found |= addresses
    return frozenset(found)


# HTML containers that begin a quoted block, most reliable first (quoting.ts
# findQuoteBoundary), as (the start of the tag, a mark inside the tag). Regex
# rather than a DOM parse: the gateway has no HTML parser dependency, and an
# unrecognised body simply falls through unsplit.
#
# 🔴 In linear time (task 6069). One pattern for the tag and its mark, as in
# ``<div[^>]*\bid=...``, tried each ``<div`` to the end of the mail. The body
# of a reply holds the mail of a stranger, so any sender could hold the process.
_DIV = re.compile(r"<div", re.IGNORECASE)
_BLOCKQUOTE = re.compile(r"<blockquote", re.IGNORECASE)
_BARE_BLOCKQUOTE = re.compile(r"<blockquote\b", re.IGNORECASE)
_HTML_BOUNDARY: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...] = (
    (_DIV, re.compile(r"\bid=[\"']?appendonsend\b", re.IGNORECASE)),      # Outlook web
    (_DIV, re.compile(r"\bid=[\"']?divRplyFwdMsg\b", re.IGNORECASE)),     # Outlook desktop
    (_DIV, re.compile(r"\bclass=[\"'][^\"']*gmail_quote", re.IGNORECASE)),
    (_DIV, re.compile(r"\bclass=[\"'][^\"']*moz-cite-prefix", re.IGNORECASE)),
    (_BLOCKQUOTE, re.compile(r"\btype=[\"']?cite", re.IGNORECASE)),
)
# Outlook draws a divider above the quote header; pull it into the quote so the
# signature doesn't land between the rule and the thread it belongs to.
_HR = re.compile(r"<hr\b", re.IGNORECASE)
_HR_FILLER = re.compile(r"(?:\s|<br\s*/?>|<div[^>]*>|</div>)*+", re.IGNORECASE)
_ANY_TAG = re.compile(r"<[^>]*>")


def _tag_with(raw: str, tag: re.Pattern[str], mark: re.Pattern[str]) -> int:
    """Where the first *tag* starts that has a *mark* before its ``>``, or -1."""
    done = 0
    for m in mark.finditer(raw):
        # The tag of this mark starts after the last ``>`` before it. No mark
        # before ``done`` had a tag, so the search never reads a part twice.
        start = max(done, raw.rfind(">", done, m.start()) + 1)
        if found := tag.search(raw, start, m.start()):
            return found.start()
        done = m.start()
    return -1


def _html_boundary(raw: str) -> int:
    """Where the quoted block of an HTML body starts, or -1."""
    for tag, mark in _HTML_BOUNDARY:
        if (at := _tag_with(raw, tag, mark)) >= 0:
            return at
    found = _BARE_BLOCKQUOTE.search(raw)
    return found.start() if found else -1


def _rule_at_end(head: str) -> int:
    """Where the first ``<hr>`` starts with no text between it and the end of
    *head*, or -1."""
    pos = 0
    while (hr := _HR.search(head, pos)) is not None:
        close = head.find(">", hr.end())
        if close < 0:
            break
        # Each ``<hr`` before the end of the filler has the same end of it.
        filler = _HR_FILLER.match(head, close + 1)
        pos = filler.end() if filler else close + 1
        if pos == len(head):
            return hr.start()
    return -1


def split_quoted_html(raw: str) -> tuple[str, str]:
    """Split an HTML body into ``(new_html, quoted_html)``.

    Same contract as :func:`split_quoted_text`: returns ``("", …)`` never — on
    anything it cannot split it returns ``(raw, "")``. A boundary at position 0
    is ignored (the body would be nothing but a quote).
    """
    if not (raw or "").strip():
        return raw, ""
    cut = _html_boundary(raw)
    if cut <= 0:
        return raw, ""
    head = raw[:cut]
    hr = _rule_at_end(head)
    if hr >= 0:
        cut = hr
        head = raw[:cut]
    # Nothing but markup above the quote → don't split (an empty "new" part would
    # put the signature at the top of a bare forward).
    if not sub_closed(_ANY_TAG, "", head, ">").replace("&nbsp;", " ").strip() \
            and "<img" not in head.lower():
        return raw, ""
    return head, raw[cut:]


# ── The text the email agent reads (WS-17, 2026-10-09) ───────────────────────
#
# 🔴 **Why.** The email agent's ``read_email`` gave the model the first 4,000
# characters of a body, with the quoted thread, the signature and the legal
# footer in it. The model reads each quoted message again on each read, and a
# chat turn sends the earlier tool results again. :func:`strip_for_reading`
# keeps the new text only. ``read_email(full=True)`` still reads the whole body.
#
# ⚠️ **Conservative, as the splitters above.** Each step keeps the input when
# its cut would leave nothing, and a signature cut needs a contact line, so a
# short reply that ends "Thanks, Priya" keeps every word.

#: The title of a legal footer, at the start of a paragraph.
_DISCLAIMER_TITLE = re.compile(
    r"^\s*[*_\[(]*\s*(?:"
    r"(?:legal\s+)?disclaimer\b|confidentiality\b"
    r"|confidential\s+(?:notice|note|statement)\b"
    r"|privileged\s+(?:and|&)\s+confidential\b|important\s+notice\b"
    r"|notice\s+of\s+confidentiality\b"
    r"|please\s+consider\s+the\s+environment\b"
    r")",
    re.IGNORECASE,
)
#: The first words of a legal footer with no title. Such a paragraph must
#: also be long (:data:`_DISCLAIMER_MIN_CHARS`), so a short "This message is
#: confidential, so do not forward it." in a reply stays.
_DISCLAIMER_SENTENCE = re.compile(
    r"^\s*[*_\[(]*\s*(?:"
    r"this\s+(?:e-?mail|message|communication|transmission)\b"
    r"|the\s+(?:information|content)s?\s+(?:contained\s+)?in\s+this\s+"
    r"(?:e-?mail|message|communication)"
    r"|if\s+you\s+(?:are\s+not|have\s+received\s+this)"
    r")",
    re.IGNORECASE,
)
_DISCLAIMER_MIN_CHARS = 120
#: A footer paragraph names one of these. "This email is to confirm our
#: meeting" names none, so it stays.
_DISCLAIMER_WORDS = re.compile(
    r"confidential|privileged|intended\s+(?:solely|only|recipient)|unauthori[sz]ed"
    r"|prohibited|disclos|virus|liabilit|legally|delete\s+(?:it|this)"
    r"|before\s+printing|notify\s+the\s+sender",
    re.IGNORECASE,
)
#: A footer that a mail client adds. Named clients only: "Sent via DHL on
#: Monday" is a sentence, and it stays.
_MOBILE_FOOTER = re.compile(
    r"^\s*(?:sent\s+from\s+my\s+(?:iphone|ipad|android|samsung|galaxy|pixel"
    r"|blackberry|huawei|mobile|smartphone|phone)\b.{0,30}"
    r"|sent\s+from\s+(?:outlook|mail|yahoo\s+mail|gmail|proton\s*mail)"
    r"(?:\s+for\s+\S+(?:\s+\S+)?)?"
    r"|get\s+outlook\s+for\s+(?:ios|android))\s*$",
    re.IGNORECASE,
)
#: The signature line of RFC 3676: two dashes and an optional space. A
#: cut at it also needs a short block under it (:func:`strip_signature`).
_SIG_DASHES = re.compile(r"^--\s?$")
#: A closing line, alone on its line.
_SIGN_OFF = re.compile(
    r"^\s*(?:(?:best|kind|warm|warmest|many|with)\s+)?"
    r"(?:regards|wishes|thanks|thank\s+you|cheers|best|sincerely|warmly|rgds|br"
    r"|yours(?:\s+(?:truly|sincerely|faithfully))?)[\s,.!]*$",
    re.IGNORECASE,
)
#: A line that only a signature holds: a phone number, a web address, a mail
#: address, or a "|" between fields.
_CONTACT_LINE = re.compile(
    r"(?:\+?\d[\d\s().-]{6,}\d)|https?://|\bwww\.|[\w.+-]+@[\w-]+\.[\w.]+|\s\|\s",
    re.IGNORECASE,
)
#: A signature block after a closing line holds at most this many lines.
_SIG_MAX_LINES = 12


def _keep(before: str, after: str) -> str:
    """``after`` when it still holds text, else ``before``."""
    return after if after.strip() else before


#: A footer paragraph names at least this many DIFFERENT legal words
#: (:data:`_DISCLAIMER_WORDS`). An offer letter that says "the terms are
#: confidential" names one, so it stays (review round 1).
_DISCLAIMER_MIN_WORDS = 2
#: "Please consider the environment before printing" is a footer of its own.
_ENVIRONMENT_LINE = re.compile(
    r"^\s*[*_\[(]*\s*please\s+consider\s+the\s+environment\b", re.IGNORECASE)
#: A title that stands alone on its line, above the legal text.
_TITLE_ALONE_MAX_CHARS = 40


def _paragraph_spans(lines: list[str]) -> list[tuple[int, str]]:
    """``(first line, text)`` of each paragraph, in order."""
    spans: list[tuple[int, str]] = []
    start: int | None = None
    for i, line in enumerate([*lines, ""]):
        if line.strip() and start is None:
            start = i
        elif not line.strip() and start is not None:
            spans.append((start, " ".join(x.strip() for x in lines[start:i])))
            start = None
    return spans


def _is_footer(text: str) -> bool:
    """True when one paragraph reads as a legal footer."""
    if _ENVIRONMENT_LINE.match(text):
        return True
    if not (_DISCLAIMER_TITLE.match(text) or _DISCLAIMER_SENTENCE.match(text)):
        return False
    words = {m.group(0).lower()[:6] for m in _DISCLAIMER_WORDS.finditer(text)}
    return len(text) >= _DISCLAIMER_MIN_CHARS and len(words) >= _DISCLAIMER_MIN_WORDS


def strip_disclaimer(text: str) -> str:
    """Cut the legal footer at the END of a body.

    Only a trailing run of footer paragraphs goes (:func:`_is_footer`). So no
    paragraph that is not a footer is ever cut, wherever it stands. A short
    title on its own line ("DISCLAIMER:") goes with the footer under it. The
    first paragraph is never a footer, so the cut always keeps the new text.

    🔴 **Review round 1.** The first version cut from the first paragraph that
    looked like a footer to the END of the body. "Dear Ravi, This email
    confirms your offer ... The terms are confidential. Please sign ..."
    came back as "Dear Ravi,". Those bodies are in ``UNCHANGED`` of
    ``test_email_ai_cost.py``.
    """
    lines = (text or "").split("\n")
    spans = _paragraph_spans(lines)
    cut: int | None = None
    for start, para in reversed(spans[1:]):
        if _is_footer(para):
            cut = start
            continue
        if cut is not None and len(para) <= _TITLE_ALONE_MAX_CHARS \
                and _DISCLAIMER_TITLE.match(para):
            cut = start
            continue
        break
    if cut is None:
        return text
    return _keep(text, "\n".join(lines[:cut]).rstrip())


#: A list item: "1. ...", "2) ...", "- ...", "* ...".
_LIST_ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s")
#: A postscript, which is content and not a signature. ``\s*+`` never gives
#: white space back. Three runs of ``\s*`` beside each other took a line of
#: ``p`` and 100 KB of spaces minutes (task 6069).
_POSTSCRIPT = re.compile(r"^\s*+p\.?\s*+p?\.?\s*+s\b", re.IGNORECASE)
#: The longest line that a signature block holds.
_SIG_LINE_MAX_CHARS = 100
#: The longest name line under a closing line.
_NAME_MAX_CHARS = 40


def _name_like(line: str) -> bool:
    """A line that can be the name under a closing line: short, a few words,
    and not a sentence, a list item or a heading of a list."""
    s = line.strip()
    return (0 < len(s) <= _NAME_MAX_CHARS and len(s.split()) <= 5
            and not s.endswith((":", "?")) and ". " not in s
            and not _LIST_ITEM.match(s) and not _POSTSCRIPT.match(s))


def _signature_like(tail: list[str]) -> bool:
    """A block that only a signature holds: at most :data:`_SIG_MAX_LINES`
    short lines, at least one contact line, and no list item, postscript or
    question among them."""
    def has_contact(line: str) -> bool:
        # A long run of white space at an end says what one space says.
        left = " " if line[:1].isspace() else ""
        right = " " if line[-1:].isspace() else ""
        return _CONTACT_LINE.search(f"{left}{line.strip()}{right}") is not None

    return (bool(tail) and len(tail) <= _SIG_MAX_LINES
            and all(len(t.strip()) <= _SIG_LINE_MAX_CHARS for t in tail)
            and not any(_LIST_ITEM.match(t) or _POSTSCRIPT.match(t)
                        or t.strip().endswith("?") for t in tail)
            and any(has_contact(t) for t in tail))


def strip_signature(text: str) -> str:
    """Cut the signature block at the end of a body.

    Three shapes, each cut only below the first line:

    - a mail client footer ("Sent from my iPhone") with at most two lines
      under it;
    - the RFC 3676 line ``-- `` with a short block under it
      (:data:`_SIG_MAX_LINES` lines of at most :data:`_SIG_LINE_MAX_CHARS`);
    - after a closing line ("Best regards,") and a name under it
      (:func:`_name_like`), a block that only a signature holds
      (:func:`_signature_like`). The closing line and the name stay, so the
      reader still sees who wrote it.

    🔴 **Review round 1.** A "P.S." with a phone number, a list of issues
    under "Thanks", and a "--" row of a plain-text table were cut. Each is
    in ``UNCHANGED`` of ``test_email_ai_cost.py``.
    """
    lines = (text or "").rstrip().split("\n")
    content = [i for i, line in enumerate(lines) if line.strip()]
    # A body with two "--" lines uses them as rows of a table, not as the
    # one signature line.
    one_dash_line = sum(1 for line in lines if _SIG_DASHES.match(line)) == 1
    # Each shape below has at most _SIG_MAX_LINES lines under it. A list of the
    # lines under EACH line of a long mail took quadratic time (task 6069).
    for k in range(max(1, len(content) - _SIG_MAX_LINES - 1), len(content)):
        i, after = content[k], [lines[j] for j in content[k + 1:]]
        if _MOBILE_FOOTER.match(lines[i]) and len(after) <= 2:
            return _keep(text, "\n".join(lines[:i]).rstrip())
        if one_dash_line and _SIG_DASHES.match(lines[i]) and after \
                and len(after) <= _SIG_MAX_LINES \
                and all(len(t.strip()) <= _SIG_LINE_MAX_CHARS for t in after) \
                and not any(_LIST_ITEM.match(t) or _POSTSCRIPT.match(t)
                            for t in after):
            return _keep(text, "\n".join(lines[:i]).rstrip())
    for i in reversed(content[-_SIG_MAX_LINES - 2:]):
        if i == content[0] or not _SIGN_OFF.match(lines[i]):
            continue
        name = next((j for j in content if j > i), None)
        if name is None or not _name_like(lines[name]):
            return text
        tail = [lines[j] for j in content if j > name]
        if _signature_like(tail):
            return _keep(text, "\n".join(lines[:name + 1]).rstrip())
        return text
    return text


#: The head of a forwarded message. Its body is content that the reader
#: needs, and no other tool holds it (review round 1).
_FORWARD_HEAD = re.compile(
    r"^\s*(?:-{2,}\s*Forwarded message|Begin forwarded message:)", re.IGNORECASE)


def strip_for_reading(text: str) -> str:
    """The new text of a plain-text body, for a model to read.

    The quoted thread goes first (:func:`split_quoted_text`), then the legal
    footer, then the signature. Each step keeps its input when its cut leaves
    nothing. The one seam for this: the email agent's default ``read_email``
    reaches it through ``GET /email/messages/{id}?trim=true``.

    A forward comes back WHOLE. A forwarded message comes from another
    thread, so ``read_thread`` does not hold it, and the reader asked about
    it.
    """
    main, quoted = split_quoted_text(text or "")
    if quoted and _FORWARD_HEAD.match(quoted):
        return text
    main = strip_disclaimer(main)
    return strip_signature(main)
