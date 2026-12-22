"""The body of an unsent draft on an open (task 6224 PR 2).

The cause. Outlook syncs the headers of a mail and no body. The body backfill
(``email_ingestion.body_backfill``) then fills the body of each mail, but it
skips the Drafts folder on purpose. A member edits a draft, the list of Graph
carries no body, and the upsert keeps a stored body that is not empty
(``persist``). So a stored draft body goes stale. On one production mailbox,
165 of 189 drafts held only the 200-character ``snippet``.

The fix is a read, not a backfill. With ``EMAIL_DRAFT_LIVE_BODY_ORGS`` on:

1. The open (``transport/messages.py::get_message``) reads the body of a draft
   from the provider at EACH open, so the answer never carries a stale body.
   It reads the body alone (``get_message_body``), and it keeps the files and
   the ``has_attachments`` flag as they are.
2. An open that fetched HTML and no text makes the text from the HTML, as the
   sync upsert and the backfill already do. Before this, a hot Outlook row
   stored HTML only, and the chat's ``read_email`` showed the snippet.

The flag is off by default. Off, the open behaves as before.
Fence: ``tests/unit/test_email_draft_body.py``.

Task 6416. The open is not the only reader of a draft body. ``GET
/drafts/seal`` showed the stored body on the chat card, and a signed
``POST /drafts/send`` wrote the stored body over the provider draft. So a
draft that the member edited in Outlook went out with its OLD text, and the
edit was lost. With ``EMAIL_DRAFT_STALE_BODY_ORGS`` on, the two routes and
the held card (``held_card.seal_of``) read the body of a draft live
(:func:`read_live_draft`) when they use it, and use it in memory. They write
no row: the open refreshes the stored body. A failed read sends nothing. The
sync stays as it is. Fence:
``tests/unit/test_email_draft_stale_body.py``.
"""

from __future__ import annotations

import re
from typing import Any

from acb_common.linear_text import unescape

#: The folder keys of an unsent draft. ``canonical_folder`` gives ``drafts``,
#: and an old row can hold ``draft``.
DRAFT_FOLDERS = frozenset({"drafts", "draft"})


def is_draft(folder: Any) -> bool:
    """True when *folder* is the Drafts folder."""
    return str(folder or "").strip().lower() in DRAFT_FOLDERS


def draft_live_body_on(org: object = None) -> bool:
    """True when ``EMAIL_DRAFT_LIVE_BODY_ORGS`` holds organization *org*.
    THE reader of the flag.

    The value is a comma list of organization ids, or ``*`` for each one.
    Empty means off, the default. It reads the settings at each call, so a
    SIGHUP applies a change (``docs/flag_reload.md``). *org* defaults to the
    bound tenant, and no request field reaches it (R5). It fails closed: a
    fault, or no tenant under a list of ids, reads as off.
    """
    try:
        from acb_common import get_settings
        from acb_common.assistant_profile import _parse_orgs

        orgs = _parse_orgs(
            str(getattr(get_settings(), "email_draft_live_body_orgs", "") or ""),
            star=True)
        if not orgs or "*" in orgs:
            return bool(orgs)
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        return str(org or "").strip().lower() in orgs
    except Exception:
        return False



def draft_stale_body_on(org: object = None) -> bool:
    """True when ``EMAIL_DRAFT_STALE_BODY_ORGS`` holds organization *org*.
    THE reader of the flag (task 6416).

    The rules of :func:`draft_live_body_on`: a comma list of organization
    ids, or ``*``. Empty means off, the default. A SIGHUP applies a change.
    *org* defaults to the bound tenant, and no request field reaches it (R5).
    It fails closed.
    """
    try:
        from acb_common import get_settings
        from acb_common.assistant_profile import _parse_orgs

        orgs = _parse_orgs(
            str(getattr(get_settings(), "email_draft_stale_body_orgs", "") or ""),
            star=True)
        if not orgs or "*" in orgs:
            return bool(orgs)
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        return str(org or "").strip().lower() in orgs
    except Exception:
        return False


#: The answer of ``/drafts/send`` when the provider did not give the body of
#: the draft (task 6416).
DRAFT_BODY_UNREAD_DETAIL = (
    "The mail provider did not give the text of this draft. Nothing was sent. "
    "Try again in a moment.")


async def read_live_draft(provider: Any, provider_message_id: str) -> Any:
    """The body of a draft as the provider holds it NOW (task 6416).

    THE one read of a stored mail (``read_stored_mail``, the body alone),
    within ``BODY_FETCH_TIMEOUT_S``. A failed or slow read raises. The caller
    checks first that the provider is not IMAP (``reads_check_stored_mail``).
    """
    import asyncio

    from email_ingestion.providers.base import read_stored_mail
    from gateway.routes.email.core import BODY_FETCH_TIMEOUT_S

    return await asyncio.wait_for(
        read_stored_mail(provider, provider_message_id, None, body_only=True),
        BODY_FETCH_TIMEOUT_S)



#: The start of a part of an HTML body that a reader never sees: a comment
#: (the ``<!--[if gte mso 9]>`` blocks of desktop Outlook), and the raw text
#: of ``<style>``, ``<script>``, ``<head>``, ``<title>`` and ``<xml>``. ``\b`` keeps
#: ``<header>`` and ``<headline>`` out.
_UNSEEN_START = re.compile(r"(?i)<!--|<(style|script|head|title|xml)\b")
#: The end of each such part, found in the HTML itself and never in a
#: lowercased copy: ``"İ".lower()`` is two characters long, so an offset of a
#: copy cuts the wrong place (fix round 4). A ``<head>`` with no close ends
#: where ``<body`` starts.
_UNSEEN_END = {
    tag: re.compile(rf"(?i)</{tag}\b" + (r"|<body\b" if tag == "head" else ""))
    for tag in ("style", "script", "head", "title", "xml")
}


def _seen_spans(html: str) -> list[tuple[int, int]]:
    """The ``(start, end)`` of each part of *html* outside the parts that
    :data:`_UNSEEN_START` names, in linear time: each search starts past the last cut, and each end is searched once
    at most for each kind of part. An unclosed comment, style, script or xml
    or title runs to the end of the HTML, as a browser reads it. An unclosed head
    ends at ``<body``, or keeps the text after it when no body tag follows."""
    out: list[tuple[int, int]] = []
    at = 0
    unended: set[str] = set()
    while (m := _UNSEEN_START.search(html, at)) is not None:
        out.append((at, m.start()))
        tag = (m.group(1) or "").lower()
        if not tag:
            end = html.find("-->", m.end())
            at = len(html) if end < 0 else end + 3
            continue
        found = None if tag in unended else _UNSEEN_END[tag].search(html, m.end())
        if found is None:
            unended.add(tag)
            # A head with no end keeps the text after its tag. Each other part
            # runs to the end.
            close = html.find(">", m.end()) if tag == "head" else -1
            at = close + 1 if close >= 0 else len(html)
            continue
        if found.group(0).lower().startswith("<body"):
            at = found.start()
            continue
        close = html.find(">", found.end())
        at = len(html) if close < 0 else close + 1
    out.append((at, len(html)))
    return out


def _drop_unseen_html(html: str) -> str:
    """*html* without the parts that a reader never sees."""
    return "".join(html[a:b] for a, b in _seen_spans(html))


def seen_html(html: str) -> str:
    """*html* with a space for each character that a reader never sees, so an
    offset of the result is an offset of *html* (task 6457)."""
    out: list[str] = []
    at = 0
    for start, end in _seen_spans(html):
        out += [" " * (start - at), html[start:end]]
        at = end
    return "".join([*out, " " * (len(html) - at)])


#: One tag of :func:`seen_html`. Neither class holds ``<``, so the time is
#: linear.
_TAG = re.compile(r"<(/?)([a-zA-Z][^\s<>/]*)([^<>]*)>")
_NO_END_TAG = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"})


def _ink(text: str) -> str:
    """*text* without its white space, to compare a text with an HTML."""
    return "".join(text.split())


def _outermost_gap(seen: str, tags: list[re.Match[str]], first: int) -> int:
    """The place in the gap before the next visible character where the fewest
    elements are open, from tag *first* on. The first such place wins, so it
    is after the end tags of the new text and before the start tags of the
    quote. A picture in the gap is part of the new text. The end of the body
    ends the gap."""
    if first == len(tags):
        return len(seen)
    at = tags[first].start()
    best: int | None = None
    depth = low = 0
    for tag in tags[first:]:
        if _ink(unescape(seen[at:tag.start()])):
            break
        if best is None or depth < low:
            best, low = tag.start(), depth
        closes, name = bool(tag.group(1)), tag.group(2).lower()
        if closes and name in ("body", "html"):
            break
        if name == "img":
            best = None
        elif closes:
            depth -= 1
        elif name not in _NO_END_TAG and not tag.group(3).endswith("/"):
            depth += 1
        at = tag.end()
    else:
        if best is None or depth < low:
            best = len(seen) if not _ink(unescape(seen[at:])) else at
    return at if best is None else best


def live_html_cut(html: str, new_text: str) -> int | None:
    """The offset in *html* right after *new_text*, the start of its live text
    (task 6457). A signed send puts the signature there, so the HTML is cut
    exactly where the text is cut. No mark of a mail client decides it: desktop
    Outlook marks no quote, and an indented paragraph is no quote.

    ``None`` when the HTML does not agree with the text. The caller then sends
    the HTML of the text, as main does."""
    want = _ink(new_text)
    seen = seen_html(html)
    tags = list(_TAG.finditer(seen))
    if not want and not any(tag.group(2).lower() == "img" for tag in tags):
        return None  # a blank draft: there is no HTML to keep
    count = at = 0
    first = len(tags)
    for i, tag in enumerate(tags):
        count += len(_ink(unescape(seen[at:tag.start()])))
        if count >= len(want):
            first = i
            break
        at = tag.end()
    cut = _outermost_gap(seen, tags, first)
    return cut if _ink(live_html_text(html[:cut])) == want else None


#: A ``<pre>`` part, where a source line end is a line the reader sees.
_PRE_START = re.compile(r"(?i)<pre\b")
_PRE_END = re.compile(r"(?i)</pre\b")
#: A line end of the HTML source.
_SOURCE_BREAK = re.compile(r"\r\n|\r|\n")
#: The spaces after a tag that ends a line. A browser shows none of them, and
#: the converter would put them at the start of the next line.
_SPACE_AFTER_BREAK = re.compile(
    r"(?i)(<\s*+br\s*+/?>|</\s*+(?:p|div|tr|li|h[1-6]|table)\s*+>) ++")
#: The open or close tag of a block element. A source line end beside one
#: stays a line end, as on main (fix round 6): the converter breaks on only
#: some of them, so a join would run ``<blockquote>`` text into the next line.
_BLOCK_TAG = re.compile(
    r"(?i)</?(?:blockquote|pre|ul|ol|dl|dt|dd|hr|section|article|header|footer|nav|aside"
    r"|address|figure|center|h[1-6]|table|tr|p|div|li)\b")
#: The mark of a joined source line end. The converter keeps it, and
#: :func:`_unmark_source_lines` makes it one space, or nothing at a line edge.
#: The HTML loses each NUL first, which a browser does not show.
_JOINED = "\x00"


def _join_pieces(pieces: list[str], sep: str, *, drop_empty: bool) -> str:
    """*pieces* joined by *sep*, each without the spaces and tabs beside a
    cut. A split, and never a pattern with a space run on each side of the
    cut: such a pattern retries each space of a long run."""
    return sep.join(p for p in _cut_pieces(pieces) if p or not drop_empty)


def _cut_pieces(pieces: list[str]) -> list[str]:
    """*pieces* without the spaces and tabs beside each cut between them."""
    last = len(pieces) - 1
    return [
        p.rstrip(" \t") if i == 0 else p.lstrip(" \t") if i == last else p.strip(" \t")
        for i, p in enumerate(pieces)
    ]


def _ends_block(piece: str) -> bool:
    """True when *piece* ends with the tag of a block element."""
    at = piece.rfind("<") if piece.endswith(">") else -1
    return at >= 0 and _BLOCK_TAG.match(piece, at) is not None


def _in_tag_after(piece: str, in_tag: bool) -> bool:
    """True when the source is inside a tag at the end of *piece*. *in_tag*
    is the state at its start, and holds when *piece* has no ``<`` or ``>``."""
    opened, closed = piece.rfind("<"), piece.rfind(">")
    return in_tag if opened == closed else opened > closed


def _join_part(part: str, *, after_block: bool, before_block: bool) -> str:
    """*part* with each source line end as a mark of :data:`_JOINED`, or as a
    line end beside the tag of a block element. *after_block* and
    *before_block* say that a ``<pre>`` part touches the part there."""
    pieces = _cut_pieces(_SOURCE_BREAK.split(part))
    last = len(pieces) - 1
    out = [pieces[0]]
    in_tag = False
    for i in range(1, last + 1):
        prev, nxt = pieces[i - 1], pieces[i]
        in_tag = _in_tag_after(prev, in_tag)
        block = (
            _ends_block(prev)
            or (i == 1 and not prev and after_block)
            or _BLOCK_TAG.match(nxt) is not None
            or (i == last and not nxt and before_block)
        )
        # A line end inside a tag (``<br\r\n/>``) is a space of the tag, so
        # the converter still reads the tag, as on main.
        out.append(" " if in_tag else "\n" if block else _JOINED)
        out.append(nxt)
    return _SPACE_AFTER_BREAK.sub(r"\1", "".join(out))


def _join_source_lines(html: str) -> str:
    """*html* with each source line end as a mark of :data:`_JOINED` (fix
    round 5). Desktop Outlook wraps its source near 76 characters, so a
    paragraph holds line ends that no reader sees. Only ``<br>`` and a block
    end then make a line. A line end beside the tag of a block element stays
    (fix round 6). The text of a ``<pre>`` part stays as it is, and an
    unclosed ``<pre>`` runs to the end. Each search starts past the last cut,
    so the time is linear."""
    html = html.replace(_JOINED, "")
    out: list[str] = []
    at = 0
    after_pre = False
    while (m := _PRE_START.search(html, at)) is not None:
        out.append(_join_part(html[at:m.start()], after_block=after_pre, before_block=True))
        end = _PRE_END.search(html, m.end())
        close = -1 if end is None else html.find(">", end.end())
        stop = len(html) if close < 0 else close + 1
        out.append(html[m.start():stop])
        at = stop
        after_pre = True
    out.append(_join_part(html[at:], after_block=after_pre, before_block=False))
    return "".join(out)


def _unmark_source_lines(text: str) -> str:
    """*text* of the converter with each mark of :func:`_join_source_lines`
    as one space inside a line, and as nothing at the start or the end of a
    line, as a browser shows it. A line with no mark (a ``<pre>`` line) stays
    as it is."""
    return "\n".join(
        _join_pieces(line.split(_JOINED), " ", drop_empty=True) if _JOINED in line else line
        for line in text.split("\n"))


def live_draft_text(msg: Any) -> str:
    """The text of a live draft read, as a chat card shows it and a signed
    send signs it (task 6416, fix round 3). THE one maker of it.

    A text body is used as it is. An HTML body (Graph gives HTML by default)
    loses what a reader never sees (:func:`_drop_unseen_html`: the CSS of
    Outlook on the web, the head and the Office XML of desktop Outlook), then
    joins its source lines (:func:`_join_source_lines`), and becomes text
    through the converter of the stored body (``body_backfill._html_to_text``,
    in :func:`live_html_text`). Last, ``reply_card.visible_spacing``
    gives it the form that a chat save of a draft stores: one kind of line
    end, NBSP as a plain space, no space at the end of a line, and one blank
    line for a run. So the card never refuses normal Outlook spacing."""
    from acb_skills.reply_card import visible_spacing

    body = str(getattr(msg, "body_text", "") or "")
    if not body.strip():
        return live_html_text(str(getattr(msg, "body_html", "") or ""))
    return visible_spacing(body)


def live_html_text(html: str) -> str:
    """The text of *html* by the steps of :func:`live_draft_text` (fix round
    6). THE one maker of the text of a live HTML body. The spaced dedupe of
    ``signature.build_signed_bodies`` reads a signature through it too, so the
    two cannot drift apart."""
    from acb_skills.reply_card import visible_spacing
    from email_ingestion.body_backfill import HTML_TEXT_INPUT_CAP, _html_to_text

    html = (html or "")[:HTML_TEXT_INPUT_CAP]
    text = _html_to_text(_join_source_lines(_drop_unseen_html(html)))
    return visible_spacing(_unmark_source_lines(text))
