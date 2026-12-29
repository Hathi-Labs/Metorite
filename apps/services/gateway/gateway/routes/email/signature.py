"""Outbound HTML-signature assembly.

The account signature is stored as HTML (authored in the workbench's hybrid
rich-text / HTML editor). The signature lives IN the draft body: every
draft-write path appends the plain-text rendering to the body via
:func:`append_signature_text`, so a draft synced upstream (Gmail / Outlook)
already shows the signature — it used to be added only at send time, so
upstream drafts looked unsigned. Send remains the safety net: it appends the
signature if a (legacy / hand-made) draft still lacks it, and upgrades an
in-body plain signature to the rendered HTML block with a plain-text fallback,
so mail goes out ``multipart/alternative`` and renders in every client. Kept in
ONE place so every path produces the signature identically.

The AI drafter itself still returns the reply body only — the signature is
appended once, deterministically, by the draft/send paths here, never by the
model (which would double or mangle it).

The signature goes directly under the NEW text, ABOVE any quoted trailing
thread. The composer sends one ``body_text`` containing both (new text + "\\n\\n"
+ quote), so appending to the end of it put the signature underneath the whole
quoted conversation on every signed reply — see :mod:`.quoting` for the split.
"""
from __future__ import annotations

import html as _html
import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from typing import Any

from acb_common import get_logger
from acb_common.linear_text import unescape
from acb_skills.reply_card import visible_spacing as _visible_spacing
from email_ingestion.body_backfill import html_text
from gateway.routes.email.quoting import (
    split_quoted_html,
    split_quoted_text,
    trailing_quote_start,
)
from sqlalchemy import text

_log = get_logger("gateway.email.signature")

# A value that contains an HTML tag is treated as HTML; otherwise it's plain
# text the user typed and we escape + linebreak it.
_LOOKS_HTML_RE = re.compile(r"<[a-zA-Z!/][^>]*>")


def _looks_html(s: str) -> bool:
    # No ``<`` after the last ``>`` opens a tag, and the pattern would look for
    # the end of each one (task 6069).
    s = s or ""
    return bool(_LOOKS_HTML_RE.search(s, 0, s.rfind(">") + 1))


def _text_to_html(s: str) -> str:
    """Escape plain text and turn newlines into <br> for an HTML part."""
    return _html.escape(s or "").replace("\n", "<br>")


def html_to_text(s: str) -> str:
    """A crude but serviceable plain-text rendering of HTML: block/break tags
    become newlines, remaining tags are stripped, entities are unescaped."""
    return html_text(s)


def signature_html(signature: str) -> str:
    """The signature as an HTML fragment (HTML kept as-is; plain text escaped)."""
    sig = (signature or "").strip()
    if not sig:
        return ""
    return sig if _looks_html(sig) else _text_to_html(sig)


def signature_text(signature: str) -> str:
    """The signature as plain text (tags stripped when it's HTML)."""
    sig = (signature or "").strip()
    if not sig:
        return ""
    return html_to_text(sig) if _looks_html(sig) else sig


def append_signature_text(
    signature: str, body_text: str, *, above_quote: bool = False, spaced: bool = False,
) -> str:
    """The plain-text half of :func:`build_signed_bodies`: the body with the
    signature's text inserted under the new text, above any quoted thread.

    Idempotent — a body already carrying the signature text is returned
    unchanged — so every draft-write path can call it unconditionally and a
    reopened/re-saved draft never accumulates copies. ``above_quote`` is the
    keyword of :func:`build_signed_bodies`, and so is ``spaced``."""
    return build_signed_bodies(
        signature, body_text, None, above_quote=above_quote, spaced=spaced)[0]


#: White space inside a line. The composer has the same list
#: (``signature.ts``), because ``\s`` differs between the two languages.
_LINE_SPACE = " \t\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000"
_NEXT_WORD = re.compile(f"[{_LINE_SPACE}]++([^{_LINE_SPACE}\\r\\n]++)")
#: A word of a contact line: an address, a link, a domain or a label.
_CONTACT_WORD = re.compile(r"[@:/]|[^\W_]\.[^\W_]")
#: What makes the word before it a label: ":", "+" or a phone number of six
#: digits or more, as in "m +91 98...", "mobile : 98..." and "t 020 7946 0000".
#: Before the number can stand up to three openers: "(", "|", "-" and the en
#: and em dashes, as in "m (+91) 98..." and "m | 98...". A "+" after an opener
#: needs the number too, so "replied - +2 more" is a sentence.
_AFTER_LABEL = re.compile(
    f"[{_LINE_SPACE}]++(?:[+:]|(?:[(|\u2013\u2014-][{_LINE_SPACE}]*+){{0,3}}+"
    f"\\+?+[0-9](?:[{_LINE_SPACE}.()-]*+[0-9]){{5}})")


def _goes_on(text_: str, end: int) -> bool:
    """True when white space and then a word with a SMALL first letter (Unicode
    ``Ll``) follow place *end* on its line, so the words before *end* are part
    of a sentence. "Ravi Kumar Acme Ltd" can be a contact line, so a capital
    does not count, and no letter of a script with no case. A contact word does
    not count either: "ravi@example.com", "contoso.com", "tel:". Nor does a
    label with a phone number directly after it: "m 98450 12345", "m - 98450
    12345". A second
    signature is worse than a missing one."""
    after = _NEXT_WORD.match(text_, end)
    if after is None:
        return False
    word = after.group(1)
    return (unicodedata.category(word[0]) == "Ll" and not _CONTACT_WORD.search(word)
            and not _AFTER_LABEL.match(text_, after.end()))


def _first_held(sig_text: str, body: str, *, in_sentence: bool = False) -> int:
    """The index of the first match of ``sig_text`` that counts, or ``-1``.
    THE one rule of a match (task 6608).

    A signature can be only a name, so "Ravi Kumar will call you" holds its
    text and is not signed. A match of a form of ONE line does not count when
    the sentence goes on after it (:func:`_goes_on`). Each other match counts,
    with a line end, punctuation, a digit, a bracket, a capital or a contact
    word after it, or words before it. "Thanks, Ravi Kumar" and "Ravi Kumar (mobile)" are signed. A
    form of two or more lines counts everywhere.

    ``in_sentence`` True counts each match. Only the seals pass it: a digest
    that a card holds is one of that rule (``drafting.held_form``).

    The composer has the one copy of this rule (``firstHeld`` in
    ``signature.ts``), and ``signatureCases.json`` runs both."""
    at = body.find(sig_text) if sig_text else -1
    if in_sentence or "\n" in sig_text:
        return at
    while at >= 0 and _goes_on(body, at + len(sig_text)):
        at = body.find(sig_text, at + 1)
    return at


def strip_signature_text(
    signature: str, body_text: str, *, spaced: bool = False, in_sentence: bool = False,
    folded: bool = False,
) -> str:
    """Remove the signature's plain-text block from a body (the first match
    that counts, :func:`_first_held`), collapsing the blank run it leaves
    behind. Returns the body unchanged when there's no signature or it isn't
    present. ``in_sentence`` is the keyword of :func:`_first_held`.

    ``folded`` True is for a compare of two copies of one draft. It reads a
    form of one line, and the body, with each run of white space as one space,
    before the strip. Outlook can wrap a live text straight after the name.
    The name in a sentence then ends a line in one copy only, and the strip
    would take another match out of each copy.

    Used where the signature must NOT take part: the compose-assist AI sees the
    owner's words only (a signature-only body is an EMPTY draft, not text to
    improve), and edit-learning diffs what the user wrote, not the boilerplate
    both sides carry. ``spaced`` is the keyword of :func:`build_signed_bodies`.

    An :class:`EarlierForm` goes out at its own place, the end of the new text
    (SG-3d), and not at its first match."""
    sig_text = signature_text(signature)
    body = body_text or ""
    place = _earlier_place(signature, body, spaced=spaced) if isinstance(
        signature, EarlierForm) else None
    if place:
        return re.sub(r"\n{3,}", "\n\n", body[:place[0]] + body[sum(place):]).strip()
    if spaced and sig_text:
        sig_text = _spaced_form(signature, body, sig_text)
    if folded and sig_text and "\n" not in sig_text:
        sig_text, body = _squash(sig_text), _squash(body)
    idx = _first_held(sig_text, body, in_sentence=in_sentence)
    if idx < 0:
        return body
    out = body[:idx] + body[idx + len(sig_text):]
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def _squash(s: str) -> str:
    """Text with each run of white space as one space, for a compare."""
    return " ".join((s or "").split())


#: A tag that starts a new line for a reader, or a table cell. ``html_text``
#: ends a line at the CLOSE of a block only, and never at a cell.
_LINE_TAG = re.compile(
    r"(?i)<(?=/?+(?:address|article|aside|blockquote|center|dd|div|dl|dt|footer|form"
    r"|h[1-6]|header|hr|li|main|nav|ol|p|pre|section|table|tbody|td|tfoot|th|thead|tr|ul)"
    r"[\s/>])")


def _holds_signature(signature: str, html: str) -> bool:
    """True when ``html`` already holds the signature, as HTML or as text.

    The text compare ignores white space, because Gmail can write the HTML
    of a draft again with other spaces or tags. When each match is a name of
    one line inside a sentence, the HTML holds no signature, by the rule of
    :func:`_first_held`. For that rule only, the start of a block and a table
    cell end the line (:data:`_LINE_TAG`)."""
    sig_text = signature_text(signature)
    if signature_html(signature) not in html and not (
            sig_text and _squash(sig_text) in _squash(html_to_text(html))):
        return False
    if not sig_text or "\n" in sig_text:
        return True
    lines = html_to_text(_LINE_TAG.sub("\n<", html))
    ends = [m.end() for m in re.finditer(
        r"\s++".join(map(re.escape, sig_text.split())), lines)]
    return not ends or not all(_goes_on(lines, end) for end in ends)


def html_holds_a_form(forms: SignatureForms, body_html: str) -> bool:
    """True when the new part of ``body_html`` holds a form of the signature
    (task 6457). Gmail writes the text part of a draft again, with ``*`` for
    bold and ``<...>`` for a link, so no form matches the TEXT. The HTML still
    holds the form, by the test of :func:`sign_html`."""
    main_html, _ = split_quoted_html(body_html or "")
    return any(_holds_signature(form, main_html)
               for form in dict.fromkeys((forms.full, forms.short, forms.stored))
               if signature_html(form)) or any(
        _ends_html(form, main_html) for form in forms.earlier)


def _ends_html(form: str, main_html: str) -> bool:
    """:func:`_earlier_place` for HTML: the words of an earlier form end the
    new text, with any white space between them.

    A tag that starts a line is ``\\v`` here. It ends a line for the words and
    for a mail header, and it is no blank line above the form."""
    seen = html_to_text(_LINE_TAG.sub("\v<", main_html))
    lines = seen.replace("\v", "\n")
    at = _words_at_the_end(form, lines[:_earlier_end(lines)].rstrip())
    return at >= 0 and _is_certain(seen[:at], lines[:at])


#: What Exchange never writes when it turns a text body into HTML. Its result
#: has a ``<font size>`` and a ``font-size`` only. The last line is the styles
#: of Outlook: a person wrote or changed the draft there.
_FORMATTED = re.compile(
    r"(?i)<(?:img|table|ul|ol|b|strong|i|em|u|s|strike|h[1-6]|blockquote)\b(?=[\s>/])"
    r"|<[a-z][^<>]*\b(?:color|face|bgcolor|background|font-weight|font-style|font-family"
    r"|text-decoration)\s*[=:]"
    r"|<[a-z][^<>]*\bclass\s*=\s*[\"']?(?:Mso|WordSection|elementToProof)")
_LINK_START = re.compile(r"(?i)<a\s([^<>]*)>")
_HREF = re.compile(r"(?i)\bhref\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"']+))")
_LINK_END = re.compile(r"(?i)([^<]*)</a\b")
_IMG_SRC = re.compile(r"(?i)<img\b[^<>]*?\bsrc\s*=\s*[\"']?([^\"'\s>]+)")


def _is_formatted(seen: str) -> bool:
    """True when the HTML holds more than a text body: a format, a picture, a
    table, or a link whose text is not its address. A server can make a link
    of a bare address by itself, so such a link does not count."""
    if _FORMATTED.search(seen):
        return True
    for link in _LINK_START.finditer(seen):
        if (href := _HREF.search(link.group(1))) is None:
            continue
        shown = _LINK_END.match(seen, link.end())
        if shown is None or _address(shown.group(1)) != _address(
                next(filter(None, href.groups()), "")):
            return True
    return False


def _address(value: str) -> str:
    """An address of a link, or its text, with no scheme, to compare them."""
    return re.sub(r"^(?:https?://|mailto:)", "", unescape(value).strip().lower()).rstrip("/")


def sign_live_html(
    signature: str, signed: tuple[str, str | None], live_html: str, *,
    unsigned: str, above_quote: bool,
) -> tuple[str, str | None]:
    """The text and the HTML of a signed send of an Outlook draft, from the
    HTML that Outlook holds now (task 6457). ``signed`` is the pair that
    :func:`build_signed_bodies` made from ``unsigned``, the text of the draft.
    On main that pair went out, so the links and the formatting were lost.

    The TEXT decides, and the HTML follows it, so the two parts agree:

    * HTML with no formatting goes as the pair. Metorite saves a draft as a
      text, with a plain signature, and the pair carries the rich one.
    * When the text holds the signature, the HTML goes as it is.
    * Else the signature goes into the HTML where the pair has it: right
      after the new text (``draft_body.live_html_cut``).
    * When the HTML does not agree with the text, the pair goes, as on main."""
    from gateway.routes.email.draft_body import live_html_cut, seen_html

    seen = seen_html(live_html or "")
    if not _is_formatted(seen):
        return signed
    # A signature with no words adds none to the text, so the text cannot tell.
    if signature_text(signature) and signed[0] == unsigned:
        return unsigned, live_html
    split = _split_at_trailing_quote if above_quote else split_quoted_text
    cut = live_html_cut(live_html, split(unsigned)[0])
    if cut is None:
        return signed
    sig_html = signature_html(signature)
    pictures = _IMG_SRC.findall(sig_html)
    if not signature_text(signature) and pictures and all(
            src in seen[:cut] for src in pictures):
        return unsigned, live_html
    return signed[0], f"{live_html[:cut]}<br><br>{sig_html}{live_html[cut:]}"


def sign_html(signature: str, body_html: str) -> str:
    """The HTML of a draft with the signature HTML under the new text.

    WS-17 EM-G3a-f7 (D-G3a-f7-7). The signed send of a Gmail-web draft keeps
    the HTML of the draft. :func:`build_signed_bodies` cannot sign it,
    because it returns the HTML unchanged when the TEXT holds the signature,
    and the upsert always puts the signature in the text.

    The signature goes above the quote (:func:`split_quoted_html`), where
    :func:`build_signed_bodies` puts it. When the new part already holds the
    signature, nothing changes. Only the new part counts, because a quote of
    an earlier mail of the member holds the signature too. With no signature
    or no HTML, the HTML comes back unchanged."""
    sig_html = signature_html(signature)
    if not sig_html or not (body_html or "").strip():
        return body_html
    main_html, quoted_html = split_quoted_html(body_html)
    if _holds_signature(signature, main_html):
        return body_html
    return f"{main_html}<br><br>{sig_html}{quoted_html}"


def _spaced_form(
    signature: str, body_text: str, sig_text: str, *,
    above_quote: bool = False, quoted_thread: bool = True, in_sentence: bool = False,
) -> str:
    """The form of the signature that a live draft read holds (task 6416,
    fix round 6): the first form that *body_text* holds. The bytes of main
    come first, so a body that holds them signs as on main. Then the form of
    an HTML read (``draft_body.live_html_text``, the ONE maker of a live
    HTML text), then the form of a text read.

    Last, the lines of *body_text* that hold the words of the signature with
    other white space between them (:func:`_reflowed_forms`, task 6457).

    With ``above_quote``, a form counts only where :func:`held_above_quote`
    counts it. So a form inside the quote never hides another form that the
    new text holds (task 6469)."""
    from gateway.routes.email.draft_body import live_html_text

    def _held(form: str) -> bool:
        if above_quote:
            return held_above_quote(form, body_text, quoted_thread=quoted_thread,
                                    in_sentence=in_sentence)
        return _first_held(form, body_text, in_sentence=in_sentence) >= 0

    for form in (sig_text, live_html_text(signature_html(signature)),
                 _visible_spacing(sig_text)):
        if _held(form):
            return form
    # Only in the new text, also without ``above_quote``. This search is not
    # one of main, so it must not copy the limits of main: a signature in the
    # quote of an earlier mail leaves a new reply with none.
    forms = _reflowed_forms(sig_text, body_text)
    if not forms:
        return sig_text
    end = _new_text_end(body_text) if quoted_thread else len(body_text)
    return next((form for form in forms if _first_held(
        form, body_text, in_sentence=in_sentence) < end), sig_text)


#: A line that can be one of a mail header, in any language: ``Von: Ravi``.
_HEADER_LINE = re.compile(r"\s*\*?[^\W\d_][^:\uff1a\n]{0,30}(?::(?:\*?\s|\*?$)|\uff1a)")
#: The first line of the header that a mail client puts above a quote, by its
#: word for "From". A list of labelled lines of the member (bank details, a
#: meeting, a signature with ``Phone:``) starts with another word.
_FROM_WORD = re.compile(
    r"(?i)\s*\*?(?:from|von|de|da|van|fr\u00e5n|fra|od|l\u00e4hett\u00e4j\u00e4|felad\u00f3"
    r"|kimden|g\u00f6nderen|\u043e\u0442|\u53d1\u4ef6\u4eba|\u5bc4\u4ef6\u8005|\u5dee\u51fa\u4eba"
    r"|\ubcf4\ub0b8 \uc0ac\ub78c)\s*[:\uff1a]")
#: The least such lines in a row that make a header (from, date, to, subject).
_HEADER_LINES = 4


def _new_text_end(body: str) -> int:
    """Where the new text of *body* ends, for the reflowed search (task 6457).

    The first of two places: the trailing quote, and the first header block.
    :func:`~gateway.routes.email.quoting.trailing_quote_start` knows the
    English headers only. A block is four header lines in a row, blank lines
    aside, and the first one has the word of a mail client for "From". In a
    language that the list does not hold, a signature in the quote counts as
    held."""
    end = trailing_quote_start(body, from_block_quotes=True)
    at = start = run = 0
    for line in body[:end].split("\n"):
        if line.strip():
            if _HEADER_LINE.match(line) if run else _FROM_WORD.match(line):
                start = start if run else at
                run += 1
                if run == _HEADER_LINES:
                    return start
            else:
                run = 0
        at += len(line) + 1
    return end


#: The most forms that :func:`_reflowed_forms` gives. A body holds one form
#: in its new text and one in each quoted mail.
_REFLOWED_MAX = 16


def _reflowed_forms(sig_text: str, body_text: str) -> list[str]:
    """The parts of *body_text* that hold the words of *sig_text* in their
    order, with any white space between them (task 6457). Outlook can put a
    source line end between the blocks of a signature, and the live text then
    has a blank line there.

    A part is whole lines, so the words inside a sentence never count. The
    pattern has possessive white space between literal words, so a search
    never backtracks into it."""
    words = sig_text.split()
    if len(words) < 2:
        return []
    pattern = re.compile(
        r"(?m)^[^\S\n]*+(" + r"\s++".join(map(re.escape, words)) + r")(?=[^\S\n]*+$)")
    found: dict[str, None] = {}
    for m in pattern.finditer(body_text):
        found[m.group(1)] = None
        if len(found) >= _REFLOWED_MAX:
            break
    return list(found)


def build_signed_bodies(
    signature: str, body_text: str, body_html: str | None = None, *,
    quoted_thread: bool = True, above_quote: bool = False, spaced: bool = False,
) -> tuple[str, str | None]:
    """Append the signature to a message in both representations.

    The signature is inserted directly under the NEW text and ABOVE any quoted
    trailing thread, which is where every mail client puts it. A reply arrives
    here as ONE ``body_text`` holding both parts, so a plain append pushed the
    signature below the entire quoted conversation.

    Returns ``(body_text, body_html)``:
      * ``body_text`` — new text + plain-text signature + the quote (deduped:
        the whole insert is skipped if the signature text is already present,
        e.g. an older draft that still carries it, :func:`_first_held`).
      * ``body_html`` — the caller's HTML (or the plain body rendered to HTML)
        with the signature HTML block in the same position.

    With no signature set, returns the inputs unchanged — ``body_html`` stays
    ``None`` so a plain-text-only send is preserved exactly as before.

    ``quoted_thread`` False (task 3605): the body holds no quoted thread, so
    the signature goes at the end of both parts. A Markdown send of the chat
    passes it: the model writes the new text only, and the provider adds the
    thread. A Markdown quote (``> ``) then stays above the signature.

    ``above_quote`` (WS-17 SG-5a, §23.3.6 decision 2): the dedupe and the
    swap below count the signature text only when its first match starts
    above the quote (:func:`held_above_quote`). The insert then cuts the text
    at that same quote. A send passes ``SignatureForms.rendered``. False keeps
    the search and the split of main, so a ``custom`` signature keeps its
    bytes (decision 3).

    ``spaced`` (task 6416, fix rounds 5 and 6): the body is a live draft
    read (``draft_body.live_draft_text``). The dedupe and the swap then look
    for the signature in each form that such a read gives: the signature HTML
    through ``draft_body.live_html_text`` (an HTML body), or the signature
    text through ``reply_card.visible_spacing`` (a text body). So a draft
    that holds the signature gets no second one. An appended signature keeps its own bytes. False keeps the
    search of main. Only a send under ``EMAIL_DRAFT_STALE_BODY_ORGS`` passes
    True.
    """
    sig = (signature or "").strip()
    if not sig:
        return body_text, body_html

    sig_text = signature_text(sig)
    sig_html = signature_html(sig)
    body_text = body_text or ""
    # SG-3d: the place of an earlier form is the end of the new text. An
    # earlier mail above it, or a quote, can hold the same words.
    place = _earlier_place(signature, body_text, quoted_thread=quoted_thread,
                           spaced=spaced) if isinstance(signature, EarlierForm) else None
    # The form of the signature text that the dedupe and the swap look for.
    held_text = _spaced_form(
        sig, body_text, sig_text, above_quote=above_quote,
        quoted_thread=quoted_thread) if spaced else sig_text
    if place:
        held_text = body_text[place[0]:sum(place)]

    # Already signed (drafts now carry the signature in-body): leave the text
    # alone AND never add a second block. When the HTML part must be derived,
    # swap the in-body PLAIN signature for the rendered HTML block in place, so
    # a signed draft still goes out with the rich signature (links, formatting)
    # rather than its escaped plain-text rendering.
    if place:
        idx = place[0]
    elif above_quote:
        idx = _held_at(held_text, body_text, quoted_thread=quoted_thread)
    else:
        idx = _first_held(held_text, body_text)
    if idx >= 0:
        if body_html and body_html.strip():
            return body_text, body_html
        # ``idx`` is the match that counts, so the block never goes inside a
        # sentence.
        pre = body_text[:idx].rstrip("\n")
        post = body_text[idx + len(held_text):].strip("\n")
        out_html = f"{_text_to_html(pre)}<br><br>{sig_html}" if pre else sig_html
        if post:
            out_html += f"<br><br>{_text_to_html(post)}"
        return body_text, out_html

    if not quoted_thread:
        main_text, quoted_text = body_text, ""
    elif above_quote:
        # SG-5a: the form goes above the quote that the dedupe reads.
        main_text, quoted_text = _split_at_trailing_quote(body_text)
    else:
        main_text, quoted_text = split_quoted_text(body_text)
    out_text = (
        f"{main_text.rstrip()}\n\n{sig_text}" if main_text.strip() else sig_text
    )
    if quoted_text:
        out_text = f"{out_text}\n\n{quoted_text}"

    if body_html and body_html.strip():
        main_html, quoted_html = (split_quoted_html(body_html) if quoted_thread
                                  else (body_html, ""))
        out_html = f"{main_html}<br><br>{sig_html}{quoted_html}"
    else:
        # Derived from the plain body — render the two halves separately so the
        # signature keeps its place above the quote here too.
        out_html = f"{_text_to_html(main_text)}<br><br>{sig_html}"
        if quoted_text:
            out_html += f"<br><br>{_text_to_html(quoted_text)}"
    return out_text, out_html


# ── The stored signature, and the clean on save (WS-17 SG-1, D-EM-70) ───────

#: The read of the stored free HTML of one mailbox. The resolver below is the
#: one reader of this column (D-EM-66). No code outside this module selects
#: ``signature`` from ``email_assistant_settings``. Fence:
#: ``tests/unit/test_email_signature_resolver.py`` (a source scan).
STORED_SIGNATURE_SQL = (
    "SELECT signature FROM email_assistant_settings WHERE account_id = :aid")


async def stored_signature(db: Any, account_id: str) -> str:
    """The signature that ``email_assistant_settings`` holds now, or ``""``.

    The caller has checked the mailbox and opened ``_tenant_session``. The
    readers of the send path ask :func:`resolve_signature`, which calls this
    for a ``custom`` mailbox."""
    row = (await db.execute(text(STORED_SIGNATURE_SQL), {"aid": account_id})).fetchone()
    return (getattr(row, "signature", None) or "") if row else ""


# ── The resolver (WS-17 SG-2, D-EM-64, D-EM-66, D-EM-71) ────────────────────

#: The kinds of mail that ask for a signature (D-EM-66).
SIGNATURE_KINDS: tuple[str, ...] = ("new", "reply", "forward")
#: The modes of a mailbox signature (D-EM-64). A mailbox with no row is
#: ``custom``.
SIGNATURE_MODES: tuple[str, ...] = ("custom", "template", "company")
#: What a reply or a forward carries (D-EM-71). ``short`` is the compact
#: layout of the same fields.
REPLY_MODES: tuple[str, ...] = ("full", "short", "none")

#: The row of one mailbox in ``email_signature_settings``. RLS of the bound
#: tenant holds the org. The resolver reads it only while the flag holds the
#: org, so with the flag off the send runs the one query of main.
SETTINGS_SQL = (
    "SELECT mode, layout, fields, reply_mode, earlier_renders FROM email_signature_settings "
    "WHERE account_id = :aid")


def templates_on(org: object = None) -> bool:
    """True when ``EMAIL_SIGNATURE_TEMPLATES_ORGS`` holds organization *org*.
    THE reader of the flag (§23.5).

    The value is a comma list of organization ids, or ``*`` for each one.
    Empty means off, the default. Then the resolver gives the ``custom``
    bytes, as main does, and the preview route answers 404. It reads the
    settings at each call, so a SIGHUP applies a change (``docs/flag_reload.md``).
    *org* defaults to the bound tenant, and no request field reaches it (R5).
    It fails closed: a fault, or no tenant under a list of ids, reads as off.
    """
    return _flag_holds("email_signature_templates_orgs", org)


def earlier_custom_on(org: object = None) -> bool:
    """True when the list of earlier signatures also holds PASTED ones (SG-3e).
    THE reader of ``EMAIL_SIGNATURE_EARLIER_CUSTOM_ORGS``, in the form of
    :func:`templates_on`.

    It counts only where :func:`templates_on` is true, because the resolver
    reads no row without that flag. Off, nothing stores or reads an ``{html}``
    entry."""
    return templates_on(org) and _flag_holds("email_signature_earlier_custom_orgs", org)


def _flag_holds(name: str, org: object) -> bool:
    """True when the org list of the setting *name* holds *org*."""
    try:
        from acb_common import get_settings
        from acb_common.assistant_profile import _parse_orgs

        orgs = _parse_orgs(str(getattr(get_settings(), name, "") or ""), star=True)
        if not orgs or "*" in orgs:
            return bool(orgs)
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        return str(org or "").strip().lower() in orgs
    except Exception:
        return False


def _check_kind(kind: str) -> None:
    if kind not in SIGNATURE_KINDS:
        raise ValueError(f"Unknown signature kind: {str(kind)[:20]!r}")


def _in_body(
    signature: str, body_text: str | None, *, spaced: bool = False,
    in_sentence: bool = False,
) -> bool:
    """True when the body holds the text of the signature, by the test of
    :func:`build_signed_bodies`. That test decides whether a send adds one.
    ``spaced`` is the keyword of :func:`build_signed_bodies`, and
    ``in_sentence`` the one of :func:`_first_held`."""
    sig_text = signature_text(signature)
    if spaced:
        sig_text = _spaced_form(signature, body_text or "", sig_text,
                                in_sentence=in_sentence)
    return _first_held(sig_text, body_text or "", in_sentence=in_sentence) >= 0


def held_above_quote(
    sig_text: str, body: str | None, *, quoted_thread: bool = True,
    in_sentence: bool = False,
) -> bool:
    """True when ``body`` holds ``sig_text`` outside the quote (WS-17 SG-5a,
    §23.3.6 decision 2). :func:`_held_at` gives the match that counts.

    THE one quote rule of a held form: ``SignatureForms.for_body`` and the
    dedupe, the swap and the insert of :func:`build_signed_bodies` use it."""
    return _held_at(sig_text, body, quoted_thread=quoted_thread, in_sentence=in_sentence) >= 0


def _held_at(
    sig_text: str, body: str | None, *, quoted_thread: bool = True,
    in_sentence: bool = False,
) -> int:
    """The index of the match of ``sig_text`` that counts as held, or ``-1``.

    * A name of one line inside a sentence is no match (:func:`_first_held`).
    * The first match counts when it starts above the quote, or at its first
      character. The quote is the trailing quote block of
      :func:`~gateway.routes.email.quoting.trailing_quote_start`, so a quote
      mark that the member put above the form does not hide it (review round
      2). A line of five underscores starts a quote, and a signature can hold
      such a line (done-when c). A signature that starts with that line
      starts at the quote, so it counts too.
    * Review round 3. A body with no new text is a quote from line 0 to the
      end. A writer that signs as main does puts the form at the END of such
      a body. So the last match counts when it starts a line and only white
      space follows it. Else the next save or send adds a second form.
    * Any other match is in the quote, part of an earlier mail. It never
      counts.

    With ``quoted_thread`` False the body holds no quote, as in
    :func:`build_signed_bodies`."""
    body = body or ""
    idx = _first_held(sig_text, body, in_sentence=in_sentence)
    if idx < 0 or not quoted_thread:
        return idx
    start = trailing_quote_start(body)
    if idx <= start:
        return idx
    last = body.rfind(sig_text)
    if (not body[:start].strip() and body[last - 1] == "\n"
            and not body[last + len(sig_text):].strip()):
        return last
    return -1


def _split_at_trailing_quote(body: str) -> tuple[str, str]:
    """``(new_text, quote)`` of ``body``, cut where the trailing quote block
    starts. With no quote, or no new text above it, the body stays whole, as
    in :func:`split_quoted_text`. Here a From and Sent block always starts
    the quote, so a form goes under the new text, where main signs. The held
    rule still reads a From and Sent block above a ``>`` block as new text
    (review round 3)."""
    cut = trailing_quote_start(body, from_block_quotes=True)
    main, quoted = body[:cut].rstrip(), body[cut:].strip()
    return (main, quoted) if main.strip() and quoted else (body, "")


class EarlierForm(str):
    """A form from before an edit that :meth:`SignatureForms.for_body` found in
    a text (WS-17 SG-3d). :func:`build_signed_bodies` and
    :func:`strip_signature_text` then take the match of
    :func:`_earlier_place`, and not the first one."""

    __slots__ = ()


#: The zero of each script whose digits count, in the order of Unicode. The
#: composer has the same list (``quoting.ts``), because ``\d`` differs.
_ZEROS = ("0\u0660\u06f0\u0966\u09e6\u0a66\u0ae6\u0b66\u0be6\u0c66\u0ce6\u0d66\u0e50\u0ed0\u0f20"
          "\u1040\u17e0\uff10")
#: Each such digit as ``0`` to ``9``. The marks of direction and of no width go.
_PLAIN = {ord(zero) + n: str(n) for zero in _ZEROS for n in range(10)} | dict.fromkeys(
    [*range(0x200B, 0x2010), *range(0x202A, 0x202F), *range(0x2066, 0x206A)])
#: A colon that can end a label: not the one of ``10:30`` or ``https://``.
_LABEL_COLON = re.compile(r"(?:^|[^0-9])[:\uff1a](?!//)|[:\uff1a](?![/0-9])")
_ENDS_WITH_COLON = re.compile(r"[:\uff1a][\s*]*$")
_DIGIT_OR_AT = re.compile(r"[0-9@]")
_MAIL_ADDRESS = re.compile(r"[^\s@]@[^\s@]")
#: A group of digits: ``12/1 10:30`` holds four.
_DIGIT_GROUP = re.compile(r"[0-9]+")
#: The marks of a divider: ``-----Mensaje original-----``, or a line of dashes.
_DASHES = frozenset("-_=\u2013\u2014")
_BLANK_LINE_ABOVE = re.compile(r"\n[^\S\n]*\n[^\S\n]*\Z")
#: What Python and JavaScript do not both read as white space.
_ODD_SPACE = re.compile("[\ufeff\x85\x1c-\x1f]")


def _plain_lines(body: str) -> list[str]:
    """The lines of ``body`` for the tests below (:data:`_PLAIN`)."""
    return body.translate(_PLAIN).split("\n")


def _attribution(lines: list[str], i: int) -> int:
    """The first line of an attribution that ends at line ``i``, or ``-1``:
    ``Le 3 mars 2026, Lee a \u00e9crit :``. The line ends with a colon, and it
    holds a digit or an ``@``. A mail client can wrap it, so these can stand in
    one of the two lines above. A blank line ends the search."""
    first = -1
    if _ENDS_WITH_COLON.search(lines[i]):
        for at in range(i, max(i - 3, -1), -1):
            if not lines[at].strip():
                break
            if _DIGIT_OR_AT.search(lines[at]):
                first = at
    return first


def _is_divider(line: str) -> bool:
    """True when two marks start the line and two marks end it. ``--`` alone
    is the mark above a signature, and no divider. ``*`` also makes a list and
    a bold word, so it counts only at both ends. ``* * *`` is one too."""
    line = "".join(line.split())
    ends = line[:2] + line[-2:]
    return len(line) > 2 and (_DASHES.issuperset(ends) or ends == "****")


def _can_hold_a_quote(above: str) -> bool:
    """True when ``above`` can hold the header of a quote. No list of words can
    hold each language, so each of these is a sign:

    * two lines in a row with a label, blank lines aside
    * three numbers close together: in three lines in a row, blank lines aside
    * an attribution, a divider, or a mail address.

    A missed header drops the signature of now, so a doubt counts as a quote.
    The cost is a second signature, as before SG-3d, for a draft that holds
    a sign. The known limit is a header with no sign."""
    lines = _plain_lines(above)
    labels, numbers = 0, []
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        labels = labels + 1 if _LABEL_COLON.search(line) else 0
        numbers = [*numbers[-2:], len(_DIGIT_GROUP.findall(line))]
        if (labels == 2 or sum(numbers) >= 3 or _is_divider(line)
                or _attribution(lines, i) >= 0 or _MAIL_ADDRESS.search(line)):
            return True
    return False


def _is_certain(shown: str, above: str) -> bool:
    """True when the words above an earlier form leave no doubt: a blank line,
    or nothing, stands directly above the form, and no line has a sign
    of a quote header. Each writer puts that blank line. ``shown`` is ``above``
    with the blank lines that a reader sees (:func:`_ends_html`)."""
    return (not shown.strip() or _BLANK_LINE_ABOVE.search(shown) is not None) and (
        not _can_hold_a_quote(above))


def _earlier_end(body: str) -> int:
    """:func:`_new_text_end`, for an earlier form. An attribution that
    :func:`_attribution` knows, directly above the last ``>`` block, is a part
    of that quote."""
    end = _new_text_end(body)
    if body[end:end + 1] != ">":
        return end
    lines = _plain_lines(body[:end])
    i = len(lines) - 1
    while i >= 0 and not lines[i].strip():
        i -= 1
    start = _attribution(lines, i) if i >= 0 else -1
    return end if start < 0 else sum(
        len(line) + 1 for line in body.split("\n", start)[:start])


def _words_at_the_end(form: str, new: str) -> int:
    """The place where the words of ``form`` end ``new``, from the start of a
    line and with any white space between them, or ``-1``."""
    words = signature_text(form).split()
    match = words and re.search(
        r"(?m)^[^\S\n]*+(" + r"\s++".join(map(re.escape, words)) + r")\Z", new)
    return match.start(1) if match else -1


def _earlier_place(
    form: str, body_text: str | None, *, quoted_thread: bool = True, spaced: bool = False,
) -> tuple[int, int] | None:
    """The place and the length of an EARLIER form that ends the new text, or
    None (WS-17 SG-3d). THE one rule of an earlier form, and stricter than
    :func:`_held_at`.

    The signature of the mailbox is another one now. So a wrong match here
    drops it, and the mail goes out with none. In doubt the form does not
    count, and the mail gets the signature of now, as before SG-3d:

    * It ends the new text (:func:`_earlier_end`), on lines of its own.
    * No doubt stands above it (:func:`_is_certain`).
    * The text holds no character of :data:`_ODD_SPACE`. The composer would
      read its lines in another way.

    The keywords are the ones of :func:`build_signed_bodies`. The composer has
    the one copy of this rule (``earlierAt`` in ``signature.ts``)."""
    body = body_text or ""
    if _ODD_SPACE.search(body):
        return None
    new = body[:_earlier_end(body) if quoted_thread else len(body)].rstrip()
    sig_text = signature_text(form)
    if sig_text and new.endswith(sig_text):
        at = len(new) - len(sig_text)
    else:
        at = _words_at_the_end(form, new) if spaced else -1
    return (at, len(new) - at) if at >= 0 and _is_certain(new[:at], new[:at]) else None


@dataclass(frozen=True)
class SignatureForms:
    """The signature of one mailbox, in each form that a reader asks for.

    ``stored`` is the free HTML of ``email_assistant_settings.signature``, the
    model of today's editor. ``full`` is the signature of new mail. ``short``
    is the compact form of a layout signature, or ``""`` when the mode has no
    fields. ``reply_mode`` says what a reply and a forward carry.

    ``rendered`` is True when the renderer drew ``full`` and ``short``: a
    ``template`` row, and a ``company`` row after SG-4. Then a form counts as
    held only above the quote (§23.3.6 decisions 2 and 3). Each other mailbox
    keeps the search of main, which reads the whole body, so its bytes do not
    change (rule 7).

    ``earlier`` holds the forms from before the last edits (SG-3d), the
    longest text first. None of them has the text of a form of now. A draft
    from before an edit holds one, and :func:`_earlier_place` finds it."""

    stored: str
    full: str
    short: str = ""
    reply_mode: str = "full"
    rendered: bool = False
    earlier: tuple[str, ...] = ()

    def of(self, kind: str) -> str:
        """The signature of a mail of ``kind`` (D-EM-66, D-EM-71)."""
        _check_kind(kind)
        if kind == "new" or self.reply_mode == "full":
            return self.full
        if self.reply_mode == "none":
            return ""
        return self.short or self.full

    def held(self) -> tuple[str, ...]:
        """Each form that a text of this mailbox can hold, in ANY
        ``reply_mode``. A mailbox with no layout has the stored form only.
        :meth:`for_body` searches these, and the settings answer names their
        texts (``signature_texts_held``). So the composer knows a compact
        draft after the mode changed, as the send does."""
        return tuple(dict.fromkeys(f for f in (self.full, self.short, self.stored) if f))

    def for_body(
        self, kind: str, body_text: str | None, *, quoted_thread: bool = True,
        spaced: bool = False, in_sentence: bool = False,
    ) -> str:
        """The signature that a send of ``kind`` adds to ``body_text``.

        A mail carries one signature (§23.3.3, §23.9). A draft path writes the
        ``new`` form into the body until SG-5 passes the kind of the draft. So
        when the body holds the ``new`` form and not the form of ``kind``, the
        send keeps the ``new`` form. ``build_signed_bodies`` then finds it in
        the text and adds no second one.

        The same holds for the ``stored`` form. A draft written while the
        mailbox was ``custom`` holds the stored signature. When the mode
        changes to ``template`` before the send, the send keeps the stored
        form (§23.9). With the flag off, the three forms are the same bytes,
        so the send gives the signature of main.

        SG-5a (§23.3.6 decisions 2 and 3). A ``rendered`` form counts only
        when :func:`held_above_quote` holds, and the search checks the short
        form too, so a compact body sent as ``new`` keeps its one form. The
        caller passes ``rendered`` to ``build_signed_bodies`` as
        ``above_quote``, so the send signs where it found the form. Each
        other mailbox keeps the search of main. ``quoted_thread`` is the
        keyword of ``build_signed_bodies``.

        ``spaced`` (task 6469) is its keyword too: the body is a live draft
        read, whose spacing differs from the bytes of a form. The search then
        reads each form as the dedupe of ``build_signed_bodies`` does
        (:func:`_spaced_form`). Else a live body that holds the compact form
        gets the full one as a second signature. False keeps the search of
        main.

        ``in_sentence`` is the keyword of :func:`_first_held`. Only a seal
        passes True (``drafting.held_form``).

        SG-5b part 2. The words of the compact form can be the first part of
        the full one (a name and an address). A text that holds the full form
        then holds both, and it keeps the full one, or the HTML swap changes
        only a part of it.

        SG-3d. A text from before an edit of the signature keeps the form that
        it ends with, so the mail carries what the member saw. A form of now
        wins, but not when it is only a part of that earlier form. The answer
        is then an :class:`EarlierForm`."""
        held = self._held_now(kind, body_text, quoted_thread=quoted_thread,
                              spaced=spaced, in_sentence=in_sentence)
        for form in self.earlier:
            if (not held or signature_text(held) in signature_text(form)) and _earlier_place(
                    form, body_text, quoted_thread=quoted_thread, spaced=spaced):
                return EarlierForm(form)
        return held or self.of(kind)

    def _held_now(
        self, kind: str, body_text: str | None, *, quoted_thread: bool, spaced: bool,
        in_sentence: bool,
    ) -> str:
        """The form of now that ``body_text`` holds, or ``""``. The rules are
        the ones of :meth:`for_body`."""
        signature = self.of(kind)
        if not self.rendered:
            if _in_body(signature, body_text, spaced=spaced, in_sentence=in_sentence):
                return signature
            for held in (self.full, self.stored):
                if held != signature and _in_body(
                        held, body_text, spaced=spaced, in_sentence=in_sentence):
                    return held
            return ""
        order = (signature, *self.held())
        if signature_text(signature) in signature_text(self.full):
            order = (self.full, *order)
        for held in dict.fromkeys(order):
            held_text = signature_text(held)
            if spaced:
                held_text = _spaced_form(held, body_text or "", held_text,
                                         above_quote=True, quoted_thread=quoted_thread,
                                         in_sentence=in_sentence)
            if held_above_quote(held_text, body_text, quoted_thread=quoted_thread,
                                in_sentence=in_sentence):
                return held
        return ""


def _fields_of(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return dict(value) if isinstance(value, dict) else {}


def _drawn(layout: Any, fields: Any) -> tuple[str, str] | None:
    """The full and the compact HTML of one layout, or None when it does not
    render or has no field to show. THE one render of a stored row."""
    # Imported here, because signature_render imports this module.
    from gateway.routes.email import signature_render

    fields = _fields_of(fields)
    try:
        full = signature_render.render(layout, fields)[0]
        short = signature_render.render(signature_render.SHORT_LAYOUT, fields)[0]
    except signature_render.UnknownLayout:
        return None
    return (full, short) if full else None


#: The most entries of ``earlier_renders``. The CHECK of the column has it too.
EARLIER_MAX = 3
#: The most bytes of ``earlier_renders`` as text, from the same CHECK.
EARLIER_BYTES = 51200


def _pasted_html(value: Any) -> str:
    """A pasted signature through the clean of a save (D-EM-70), or ``""``. A
    signature from before SG-1 was never cleaned, and a stored entry gets no
    more trust. Plain text stays, because the send escapes it."""
    if not isinstance(value, str) or not _looks_html(value):
        return value if isinstance(value, str) else ""
    try:
        return clean_signature_html(value)
    except Exception:
        _log.warning("email.signature_earlier_not_readable")
        return ""


#: A contact fact in the visible text of a signature: six digits or more in one
#: line, an ``@``, or an address that starts with ``www.`` or ``http``. A bare
#: ``contoso.com`` is none, because ``v.kumar`` and ``Dr.med`` look the same.
_CONTACT_FACT = re.compile(
    r"(?:[0-9](?:[^\S\n]|[-+.()/\u2010-\u2013])*){6}|@|(?<![^\W_])(?i:www\.|https?://)[^\W_]")


def _pasted_text(signature: str) -> str:
    """The text of an old PASTED signature that can count, or ``""`` (SG-3e).

    It needs two lines or more, and a contact fact in the text. A member and
    the AI also type "Best regards," above a name, and a match there drops the
    signature of now. An image, or an address that only a link holds, is no
    fact, because the typed lines look the same without it."""
    seen = signature_text(signature)
    return seen if "\n" in seen and _CONTACT_FACT.search(seen.translate(_PLAIN)) else ""


def _entries_of(value: Any, *, pasted: bool = False) -> list[dict[str, Any]]:
    """The entries of ``earlier_renders``, newest first: ``{layout, fields}``,
    and ``{html}`` with ``pasted`` (:func:`earlier_custom_on`)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    if not isinstance(value, list):
        return []
    return [{"html": _pasted_html(e["html"])} if pasted and "html" in e
            else {"layout": e.get("layout"), "fields": _fields_of(e.get("fields"))}
            for e in value if isinstance(e, dict)][:EARLIER_MAX]


def _with_earlier(forms: SignatureForms, value: Any) -> SignatureForms:
    """``forms`` with the earlier forms of a row (SG-3d), the longest text
    first. A form with the text of a form of now is not earlier: the text
    finds the form of now.

    A form of ONE line is here only when the renderer put its separator between
    two values, as in the compact "Ravi Kumar · Lead". Any other line can
    be a name, and a member also ends a text with a name: "Thanks,", and "Ravi
    Kumar" under it. :func:`_pasted_text` holds the rule of a pasted one.
    The settings answer names the texts of this list, so the composer
    follows."""
    from gateway.routes.email.signature_render import SHORT_LAYOUT, joins_values

    known = {signature_text(f) for f in forms.held()} | {""}
    found: dict[str, str] = {}
    for entry in _entries_of(value, pasted=earlier_custom_on()):
        if "html" in entry:
            if (seen := _pasted_text(entry["html"])) not in known:
                found.setdefault(seen, entry["html"])
            continue
        drawn = _drawn(entry["layout"], entry["fields"]) or ()
        for form, layout in zip(drawn, (entry["layout"], SHORT_LAYOUT), strict=False):
            if (seen := signature_text(form)) not in known and (
                    "\n" in seen or joins_values(layout, entry["fields"])):
                found.setdefault(seen, form)
    return replace(forms, earlier=tuple(
        found[t] for t in sorted(found, key=len, reverse=True)))


async def signature_forms(
    db: Any, account_id: str, *, stored: str | None = None,
) -> SignatureForms:
    """Each form of the signature of one mailbox (D-EM-64, D-EM-66).

    The caller has checked the mailbox and holds a session of the bound
    tenant. ``stored`` is the value that the caller just wrote, so the PUT
    answer reads nothing again.

    * With the flag off, or no row, or the mode ``custom``, each form is the
      stored bytes, unchanged (rule 7). With the flag off, the one query is
      :data:`STORED_SIGNATURE_SQL`, as on main.
    * ``template`` renders the member's layout and fields with
      ``signature_render.render``. A row that does not render, or that has
      no field to show, gives the stored bytes, so a send never fails or
      loses its signature on a bad row.
    * ``company`` is SG-4. It needs the ``email_signature_brand`` key of
      ``org_settings``, and ``load_org_setting`` is sync, so SG-4 reads it
      with ``asyncio.to_thread`` under ``contextvars.copy_context().run``.
      Until then a ``company`` row gives the stored bytes.
    """
    if stored is None:
        stored = await stored_signature(db, account_id)
    custom = SignatureForms(stored=stored, full=stored)
    if not templates_on():
        return custom
    row = (await db.execute(text(SETTINGS_SQL), {"aid": account_id})).fetchone()
    if row is None:
        return custom
    reply_mode = getattr(row, "reply_mode", None)
    reply_mode = reply_mode if reply_mode in REPLY_MODES else "full"
    earlier = getattr(row, "earlier_renders", None)
    forms = replace(custom, reply_mode=reply_mode)
    if getattr(row, "mode", None) == "template":
        drawn = _drawn(getattr(row, "layout", None), getattr(row, "fields", None))
        if drawn is None:
            # The mailbox keeps its stored signature.
            _log.warning("email.signature_row_does_not_render")
        else:
            # SG-5a: only a rendered form takes the quote rule (§23.3.6
            # decision 3). SG-4 sets it for a ``company`` row too.
            forms = replace(forms, full=drawn[0], short=drawn[1], rendered=True)
    return _with_earlier(forms, earlier) if earlier else forms


async def resolve_signature(db: Any, account_id: str, kind: str) -> str:
    """The signature of a mail of ``kind`` from one mailbox (D-EM-66).

    ``kind`` is ``new``, ``reply`` or ``forward``. Each reader of §23.3.3
    calls this or :func:`signature_forms`. With the flag off or no row, it
    gives the stored bytes unchanged. The caller has checked the mailbox and
    holds a session of the bound tenant.

    A send does not call this. It calls :func:`signature_forms`, takes the
    form from :meth:`SignatureForms.for_body`, and passes
    ``SignatureForms.rendered`` to :func:`build_signed_bodies` (SG-5a)."""
    _check_kind(kind)
    return (await signature_forms(db, account_id)).of(kind)


# ── The row of one mailbox: the read and the one write (WS-17 SG-3a) ────────

#: The write of a layout save (§23.3.10). :data:`SAVE_EARLIER_SQL` and
#: :data:`CLEAR_PASTED_SQL` write the list alone. The column default
#: gives ``organization_id`` from the bound tenant, and the policy WITH CHECK
#: refuses any other org, so no request field reaches the tenant (R5). The
#: caller has proved manage access to the mailbox in the same session.
SAVE_SETTINGS_SQL = (
    "INSERT INTO email_signature_settings "
    "(account_id, mode, layout, fields, reply_mode, earlier_renders) "
    "VALUES (CAST(:aid AS uuid), :mode, :layout, CAST(:fields AS jsonb), :reply_mode, "
    "CAST(:earlier AS jsonb)) "
    "ON CONFLICT (account_id) DO UPDATE SET "
    "mode = EXCLUDED.mode, layout = EXCLUDED.layout, fields = EXCLUDED.fields, "
    "reply_mode = EXCLUDED.reply_mode, earlier_renders = EXCLUDED.earlier_renders, "
    "updated_at = now() "
    "RETURNING mode, layout, fields, reply_mode")

#: The row lock of a save (SG-3d). It changes no value, and it gives the row
#: that the save replaces. A mailbox with no row gets the default one, so two
#: first saves wait for each other too. A plain ``FOR UPDATE`` locks nothing
#: when there is no row.
LOCK_SETTINGS_SQL = (
    "INSERT INTO email_signature_settings (account_id) VALUES (CAST(:aid AS uuid)) "
    "ON CONFLICT (account_id) DO UPDATE SET account_id = EXCLUDED.account_id "
    "RETURNING mode, layout, fields, earlier_renders")


def _entry_texts(entry: Mapping[str, Any]) -> tuple[str, ...] | None:
    """The texts of one entry, or None when it can find no draft: a layout that
    does not render, or a pasted signature that never counts
    (:func:`_pasted_text`)."""
    if "html" in entry:
        seen = _pasted_text(entry["html"])
        return (seen,) if seen else None
    drawn = _drawn(entry["layout"], entry["fields"])
    return drawn and tuple(signature_text(f) for f in drawn)


def _distinct(
    entries: list[dict[str, Any]], new: tuple[str, ...] | None,
) -> list[dict[str, Any]]:
    """``entries`` with no two of one text, and none with the text of ``new``."""
    seen: set[tuple[str, ...] | None] = {None, new}
    kept = []
    for entry in entries:
        if (of_entry := _entry_texts(entry)) not in seen:
            seen.add(of_entry)
            kept.append(entry)
    return kept[:EARLIER_MAX]


def _next_earlier(
    before: Any, *, mode: str, layout: str | None, fields: Mapping[str, Any],
    pasted: str | None = None,
) -> list[dict[str, Any]]:
    """The ``earlier_renders`` after a save, newest first (SG-3d). ``before``
    is the row that the save replaces.

    The old signature goes in when it was live and its TEXT goes away: an
    edit, another layout, or a change to ``custom``. A new logo or colour
    keeps the text, so the text still finds the current form. No two entries
    have one text, and none has the text of the new signature.

    ``pasted`` (SG-3e) is the pasted signature that a move to a layout
    replaces, or ``""``. None is the flag off, and then no ``{html}`` entry
    stays."""
    entries = _entries_of(getattr(before, "earlier_renders", None), pasted=pasted is not None)
    if getattr(before, "mode", None) == "template":
        entries.insert(0, {"layout": before.layout, "fields": _fields_of(before.fields)})
    if pasted:
        entries.insert(0, {"html": _pasted_html(pasted)})
    return _distinct(entries, _entry_texts({"layout": layout, "fields": fields})
                     if mode == "template" else None)


#: The bytes of each entry, as the CHECK of the column counts them. Postgres
#: writes a number or a character in its own way, so Python cannot count them.
_ENTRY_BYTES_SQL = (
    "SELECT octet_length(e.value::text) AS n FROM jsonb_array_elements("
    "CAST(:earlier AS jsonb)) WITH ORDINALITY AS e(value, at) ORDER BY e.at")


async def _fitting(db: Any, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``entries`` without the ones that the CHECK of the column would refuse,
    so a save never fails because of the list (SG-3e). An entry that does not
    fit alone goes out. Then the oldest go out until the list fits. Three
    layout entries always fit."""
    if not any("html" in entry for entry in entries):
        return entries
    rows = (await db.execute(text(_ENTRY_BYTES_SQL), {
        "earlier": json.dumps(entries, allow_nan=False)})).fetchall()
    # Each entry has ", " or a bracket beside it.
    sized = [(entry, int(row.n) + 2) for entry, row in zip(entries, rows, strict=True)]
    kept = [pair for pair in sized if pair[1] <= EARLIER_BYTES]
    while sum(n for _, n in kept) > EARLIER_BYTES:
        kept.pop()
    if len(kept) < len(sized):
        _log.warning("email.signature_earlier_too_large", dropped=len(sized) - len(kept))
    return [entry for entry, _ in kept]


#: The read of the pasted signature that a save replaces (SG-3e). It locks the
#: row, so a second save waits, and then it reads what the first one wrote.
LOCK_STORED_SQL = STORED_SIGNATURE_SQL + " FOR UPDATE"

#: The write of the list alone. It names no other column of the row.
SAVE_EARLIER_SQL = (
    "UPDATE email_signature_settings SET earlier_renders = CAST(:earlier AS jsonb) "
    "WHERE account_id = CAST(:aid AS uuid)")

#: Takes each ``{html}`` entry out of the list. The layout entries stay, and no
#: row is made.
CLEAR_PASTED_SQL = (
    "UPDATE email_signature_settings SET earlier_renders = ("
    "SELECT jsonb_agg(e.value ORDER BY e.at) FROM jsonb_array_elements(earlier_renders) "
    "WITH ORDINALITY AS e(value, at) WHERE e.value -> 'html' IS NULL) "
    "WHERE account_id = CAST(:aid AS uuid) "
    "AND jsonb_path_exists(earlier_renders, '$[*].html')")


async def keep_pasted(db: Any, account_id: str, new: str | None) -> None:
    """Put the pasted signature that a save replaces into ``earlier_renders``
    (SG-3e). THE one seam of each writer of ``email_assistant_settings.signature``.

    ``PUT /email/assistant/settings`` calls it before its upsert, in the same
    transaction, after its check of the mailbox. ``new`` is the signature that
    the upsert stores.

    * With the flag off, it runs no SQL.
    * A member who clears the signature wants it gone. With no text and no
      image in ``new``, each ``{html}`` entry goes out, and nothing goes in.
    * In a ``template`` mailbox no mail carried the pasted signature, so
      nothing goes in. :func:`save_settings` kept the one that was live, at
      the move to the layout.
    * It keeps the old signature only when its TEXT goes away. A new link or
      image keeps the text, so the text still finds the signature of now.
    * The lock of the stored row comes first, and then the lock of
      :func:`save_settings`. A clear takes both too, so a move to a layout at
      the same time never stores the signature that the clear takes away.
      A mailbox with no row in
      ``email_signature_settings`` gets the default one, which reads as no row
      does. A clear of a stored signature makes that row too. Any other save
      with nothing to keep makes no row.
    * It runs in a savepoint. A fault leaves the list as it was, and the save
      goes on. A clear that fails has its own log event, because the entries
      stay. The next empty save takes them out."""
    if not earlier_custom_on():
        return
    clear = False
    try:
        shown = _pasted_html(new)
        now = (signature_text(shown),)
        clear = not now[0] and "<img" not in shown
        async with db.begin_nested():
            row = (await db.execute(text(LOCK_STORED_SQL), {"aid": account_id})).fetchone()
            old = {"html": _pasted_html(getattr(row, "signature", None))}
            if clear:
                if signature_text(old["html"]) or "<img" in old["html"]:
                    await db.execute(text(LOCK_SETTINGS_SQL), {"aid": account_id})
                await db.execute(text(CLEAR_PASTED_SQL), {"aid": account_id})
                return
            if (_entry_texts(old) or now) == now:
                return
            before = (await db.execute(text(LOCK_SETTINGS_SQL), {"aid": account_id})).fetchone()
            if getattr(before, "mode", None) == "template":
                return
            entries = _entries_of(getattr(before, "earlier_renders", None), pasted=True)
            earlier = await _fitting(db, _distinct([old, *entries], now))
            await db.execute(text(SAVE_EARLIER_SQL), {
                "aid": account_id,
                "earlier": json.dumps(earlier, allow_nan=False) if earlier else None})
    except Exception as exc:
        if clear:
            from acb_common.db import current_tenant

            _log.warning("email.signature_clear_failed", account_id=str(account_id),
                         org=current_tenant(), error=type(exc).__name__)
            return
        _log.warning("email.signature_earlier_not_kept", error=type(exc).__name__)


#: The write of :func:`replace_stored`. It names the signature that the caller
#: read, so a save that ran in between is never lost.
REPLACE_STORED_SQL = (
    "UPDATE email_assistant_settings SET signature = :new, updated_at = now() "
    "WHERE account_id = CAST(:aid AS uuid) AND signature = :old RETURNING account_id")


async def replace_stored(db: Any, account_id: str, *, old: str, new: str) -> bool:
    """Put ``new`` in the place of the pasted signature ``old`` (SG-3c).

    ``POST /email/signature/fix-images`` is the one caller. It has checked the
    flag and the mailbox. False means that the store holds another signature
    now. Nothing changed then, and the caller leaves the transaction."""
    await keep_pasted(db, account_id, new)
    row = (await db.execute(text(REPLACE_STORED_SQL), {
        "aid": account_id, "old": old, "new": new})).fetchone()
    return row is not None


def no_row_settings() -> dict[str, Any]:
    """What a mailbox with no row reads as: ``custom``, no layout, no fields
    and ``full`` (D-EM-64, D-EM-71, rule 7)."""
    return {"mode": "custom", "layout": None, "fields": {}, "reply_mode": "full"}


def _settings_of(row: Any) -> dict[str, Any]:
    return {
        "mode": getattr(row, "mode", None) or "custom",
        "layout": getattr(row, "layout", None),
        "fields": _fields_of(getattr(row, "fields", None)),
        "reply_mode": getattr(row, "reply_mode", None) or "full",
    }


async def stored_settings(db: Any, account_id: str) -> dict[str, Any]:
    """The mode, the layout, the fields and ``reply_mode`` of one mailbox.

    ``GET /email/signature/settings`` calls it. The caller has checked the
    flag and the mailbox, and holds a session of the bound tenant. RLS of that
    tenant holds the org, so a row of another org reads as no row."""
    row = (await db.execute(text(SETTINGS_SQL), {"aid": account_id})).fetchone()
    return no_row_settings() if row is None else _settings_of(row)


async def save_settings(
    db: Any, account_id: str, *, mode: str, layout: str | None,
    fields: Mapping[str, Any], reply_mode: str,
) -> dict[str, Any]:
    """Store the signature row of one mailbox, and answer the saved row.

    ``PUT /email/signature/settings`` (``signature_settings.py``) is the one
    caller. It has checked the flag, the body and the mailbox. A value that a
    CHECK of migration 393 refuses raises the driver's error, and the route
    maps it to a 4xx. The signature that this save replaces goes into
    ``earlier_renders`` in the same transaction, under the lock of the row. On
    a move from ``custom`` to a layout that is the pasted one (SG-3e). A fault
    of that part leaves the list with the layout entries only, which always
    fit, and the save goes on."""
    before = (await db.execute(text(LOCK_SETTINGS_SQL), {"aid": account_id})).fetchone()
    earlier = _next_earlier(before, mode=mode, layout=layout, fields=fields)
    if earlier_custom_on():
        leaves = getattr(before, "mode", None) == "custom" and mode != "custom"
        try:
            async with db.begin_nested():
                pasted = await stored_signature(db, account_id) if leaves else ""
                earlier = await _fitting(db, _next_earlier(
                    before, mode=mode, layout=layout, fields=fields, pasted=pasted))
        except Exception as exc:
            _log.warning("email.signature_earlier_not_kept", error=type(exc).__name__)
    row = (await db.execute(text(SAVE_SETTINGS_SQL), {
        "aid": account_id, "mode": mode, "layout": layout,
        "fields": json.dumps(dict(fields), allow_nan=False), "reply_mode": reply_mode,
        "earlier": json.dumps(earlier, allow_nan=False) if earlier else None,
    })).fetchone()
    return _settings_of(row)


def looks_html(signature: str) -> bool:
    """True when the signature is HTML. Plain text is escaped at the send
    (:func:`signature_html`), so only HTML needs the clean."""
    return _looks_html(signature)


#: The tags that a signature keeps. The editor's list in
#: ``SignatureEditor.tsx`` (``SIG_ALLOWED_TAGS``) is the same list.
_SIG_TAGS = frozenset({
    "a", "b", "strong", "i", "em", "u", "s", "strike", "span", "div", "p", "br",
    "hr", "img", "ul", "ol", "li",
    "table", "tbody", "thead", "tr", "td", "th", "colgroup", "col",
    "h1", "h2", "h3", "h4", "font", "small",
})
#: The attributes that a signature keeps, on any kept tag. The editor's list
#: (``SIG_ALLOWED_ATTR``) is the same list. Each one has a value rule below.
_SIG_ATTRS = frozenset({
    "href", "target", "rel", "src", "alt", "width", "height", "style",
    "color", "align", "border", "cellpadding", "cellspacing", "class",
    "colspan", "rowspan",
})
_VOID = frozenset({"br", "hr", "img", "col"})
#: A tag whose CONTENT goes too: it holds code, a document or a form. Each one
#: has a close tag. A void tag (``embed``, ``frame``, ``input``) is not here,
#: because no close would end the skip. It is not a kept tag, so it goes.
_DROP_WITH_CONTENT = frozenset({
    "script", "style", "template", "iframe", "object", "noscript",
    "svg", "math", "textarea", "select", "option", "title", "head", "xmp",
    "noembed", "noframes", "frameset", "applet", "audio", "video",
    "canvas", "form", "button",
})
_NUMBER = re.compile(r"\d{1,4}%?")
_COLOR = re.compile(r"#[0-9a-fA-F]{3,8}|[a-zA-Z]{1,20}")
_ALIGN = frozenset({"left", "center", "right", "justify", "top", "middle", "bottom"})
_CLASS = re.compile(r"[A-Za-z0-9 _-]{1,200}")
_REL_WORDS = frozenset({"noopener", "noreferrer", "nofollow"})
_CSS_PROPERTY = re.compile(r"-?[a-z][a-z0-9-]{0,40}")
#: A CSS value with one of these can load a resource or run code.
_CSS_REFUSED = ("url(", "src(", "expression", "javascript:", "vbscript:", "@import",
                "behavior", "-moz-binding", "\\", "/*", "<", ">", "image(",
                "image-set(", "element(")
#: The C0 controls and DEL. A kept URL holds none of them.
_URL_CONTROLS = re.compile(r"[\x00-\x1f\x7f]")
#: What a browser trims at each end of a URL: the C0 controls and space.
_URL_TRIM = "".join(chr(c) for c in range(0x21))
_DATA_IMAGE = re.compile(r"data:image/[a-z0-9.+-]+;base64,", re.IGNORECASE)
#: The removed addresses that a save reports, and the length of each one.
_REMOVED_MAX = 20
_REMOVED_CHARS = 120


def _clean_url(value: str) -> str | None:
    """The URL kept as a browser reads it, or ``None`` to drop it.

    Only https, ``mailto:`` and ``tel:`` stay (D-EM-70). The editor's
    ``ALLOWED_URI_REGEXP`` has the same three. A browser removes each tab and
    newline inside a URL, and trims the C0 controls and space at each end, so
    ``java&#9;script:`` reads as ``javascript:``. The check runs on that form,
    and a URL with another control is dropped."""
    url = re.sub(r"[\t\n\r]", "", value).strip(_URL_TRIM)
    if _URL_CONTROLS.search(url):
        return None
    lower = url.lower()
    if lower.startswith("https://") and len(url) > len("https://"):
        return url
    if lower.startswith(("mailto:", "tel:")):
        return url
    return None


def _clean_style(value: str) -> str | None:
    """The declarations of a ``style`` that load nothing, or ``None``."""
    kept: list[str] = []
    for part in value.split(";"):
        name, sep, val = part.partition(":")
        name, val = name.strip().lower(), val.strip()
        if not sep or not val or not _CSS_PROPERTY.fullmatch(name):
            continue
        compact = re.sub(r"\s+", "", val).lower()
        if any(bad in compact for bad in _CSS_REFUSED) or _URL_CONTROLS.search(val):
            continue
        kept.append(f"{name}: {val}")
    return "; ".join(kept) or None


def _clean_attr(name: str, value: str) -> str | None:
    """The kept value of one attribute, or ``None`` to drop it."""
    if name in ("href", "src"):
        return _clean_url(value)
    if name == "style":
        return _clean_style(value)
    if name in ("width", "height", "border", "cellpadding", "cellspacing",
                "colspan", "rowspan"):
        value = value.strip()
        return value if _NUMBER.fullmatch(value) else None
    if name == "color":
        value = value.strip()
        return value if _COLOR.fullmatch(value) else None
    if name == "align":
        value = value.strip().lower()
        return value if value in _ALIGN else None
    if name == "target":
        return "_blank" if value.strip().lower() == "_blank" else None
    if name == "rel":
        words = [w for w in value.lower().split() if w in _REL_WORDS]
        return " ".join(dict.fromkeys(words)) or None
    if name == "class":
        value = value.strip()
        return value if _CLASS.fullmatch(value) else None
    if name == "alt":
        return value[:500]
    return None


class _SignatureCleaner(HTMLParser):
    """Write a signature again through the allowlist (D-EM-70).

    The precedent is ``pdf_render._Sanitizer``. It keeps the output well
    formed: a close for a tag that is not open is dropped, and each tag still
    open at the end is closed. A ``data:image`` source that ``hosted`` maps
    takes its hosted https URL. Any other source that the URL rule refuses
    drops its ``<img>``, because an image with no source shows nothing. A
    link with a refused ``href`` keeps its text."""

    def __init__(self, hosted: Mapping[str, str]) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._skip = 0
        self._open: list[str] = []
        self._hosted = hosted
        #: Each link or image address that the URL rule refused, in order
        #: (fix round 1, P2): the save tells the member what went.
        self.removed: list[dict[str, str]] = []

    def _attrs(self, tag: str, attrs: list[tuple[str, str | None]]) -> list[str] | None:
        """The kept attributes, or ``None`` when the tag itself goes."""
        kept: list[str] = []
        has_src = False
        seen: set[str] = set()
        for name, value in attrs:
            if name not in _SIG_ATTRS or value is None or name in seen:
                continue
            seen.add(name)
            given = value
            if name == "src" and _DATA_IMAGE.match(value.strip()):
                value = self._hosted.get(value.strip(), "")
            clean = _clean_attr(name, value)
            if clean is None:
                if name in ("href", "src") and given.strip():
                    self._note_removed("image" if name == "src" else "link", given)
                continue
            has_src = has_src or name == "src"
            kept.append(f' {name}="{_html.escape(clean, quote=True)}"')
        if tag == "img" and not has_src:
            return None
        return kept

    def _note_removed(self, kind: str, value: str) -> None:
        """Note one refused address, at most :data:`_REMOVED_MAX` of them,
        each cut to :data:`_REMOVED_CHARS` characters."""
        shown = _URL_CONTROLS.sub("", value.strip())
        if len(shown) > _REMOVED_CHARS:
            shown = shown[: _REMOVED_CHARS - 1] + "…"
        item = {"kind": kind, "value": shown}
        if item not in self.removed and len(self.removed) < _REMOVED_MAX:
            self.removed.append(item)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROP_WITH_CONTENT:
            self._skip += 1
            return
        if self._skip or tag not in _SIG_TAGS:
            return
        kept = self._attrs(tag, attrs)
        if kept is None:
            return
        self.out.append(f"<{tag}{''.join(kept)}>")
        if tag not in _VOID:
            self._open.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROP_WITH_CONTENT or self._skip or tag not in _SIG_TAGS:
            return
        kept = self._attrs(tag, attrs)
        if kept is None:
            return
        self.out.append(f"<{tag}{''.join(kept)}>")
        if tag not in _VOID:
            self.out.append(f"</{tag}>")

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROP_WITH_CONTENT:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip or tag not in _SIG_TAGS or tag in _VOID:
            return
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i] == tag:
                while len(self._open) > i:
                    self.out.append(f"</{self._open.pop()}>")
                return

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.out.append(_html.escape(data, quote=False))

    def finish(self) -> str:
        self.close()
        while self._open:
            self.out.append(f"</{self._open.pop()}>")
        return "".join(self.out)


class _DataImageFinder(HTMLParser):
    """Each ``data:image`` source of an ``<img>``, in order, once."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "img":
            return
        for name, value in attrs:
            if name == "src" and value and _DATA_IMAGE.match(value.strip()):
                src = value.strip()
                if src not in self.found:
                    self.found.append(src)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def data_image_sources(signature: str) -> list[str]:
    """Each ``data:image/...;base64,`` source in the signature HTML, once.

    The save hosts each one (D-EM-70) before :func:`clean_signature_html`."""
    finder = _DataImageFinder()
    finder.feed(signature or "")
    finder.close()
    return finder.found


def clean_signature_report(
    signature: str, *, hosted: Mapping[str, str] | None = None,
) -> tuple[str, list[dict[str, str]]]:
    """:func:`clean_signature_html`, and each address that it removed.

    Each item is ``{"kind": "link" | "image", "value": <the address>}``. The
    settings save answers them as ``signature_removed``, so the dialog can say
    "We removed 2 items that do not use https" (fix round 1, P2)."""
    cleaner = _SignatureCleaner(hosted or {})
    cleaner.feed(signature or "")
    return cleaner.finish(), cleaner.removed


def clean_signature_html(
    signature: str, *, hosted: Mapping[str, str] | None = None,
) -> str:
    """The signature HTML through the server allowlist (D-EM-70).

    It keeps the tags and the attributes of ``SignatureEditor.tsx``. Each
    ``href`` and ``src`` must be https, ``mailto:`` or ``tel:``. Script, each
    ``on*`` attribute, a ``style`` that loads a resource, a comment, and a
    ``javascript:``, ``http:`` or ``data:`` URL go. ``hosted`` maps a
    ``data:image`` source to its hosted URL. A second run gives the same text.
    """
    return clean_signature_report(signature, hosted=hosted)[0]
