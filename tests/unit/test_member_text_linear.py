"""No text of a member holds the server (task 6069, R7).

The gateway is one process for every organization. A pattern that takes
quadratic time on a text of a member stops all of them. Task 6069 repaired the
patterns on mail (``test_mail_text_linear.py``). This file holds the rest:

* the ``#N`` and Markdown readers of a task text
  (``gateway.routes.projects.text_links``), which run on a description or a
  comment of any size;
* the scrub of an error text (``acb_common.tool_refusals.scrub_text``);
* ``_MAIL_ASK`` of the tool packs, which runs on the words of a chat turn.

Measured and left alone: the other patterns of ``tool_packs`` (the words of a
turn hold at most about 3000 characters, and each of those patterns costs under
1 ms on hostile input of that size), ``_CODE_SPAN``, ``_URL``, ``_FENCE``
and the other patterns of ``text_links`` (linear).

Three fences: :class:`TestTheTime`, :class:`TestTheSameAnswer` (the answer of
each repaired pattern equals the answer of its old one on thousands of normal
texts) and :class:`TestTheLimits` (the inputs where the answer changed on
purpose).
"""

from __future__ import annotations

import random
import re
from functools import partial
from typing import Any

import pytest
from acb_common import tool_refusals
from acb_skills import tool_packs
from gateway.routes.projects import text_links

from tests.unit._linear_time import assert_linear

# ── 1. The time ─────────────────────────────────────────────────────────────

#: Each form is a piece, repeated to the size. Each one was quadratic.
HASH_FORMS = ("#1,", "#1-", "#1 ", "#1\n")
BRACKET_FORMS = ("[", "[a", "[a](", "[a](b", "![a", "[a][", "[a]( ")
SCRUB_FORMS = ("a", "a@", "a.", "a:/", "ab-")


def _repeat(piece: str, size: int) -> str:
    return piece * (size // len(piece))


class TestTheTime:
    @pytest.mark.parametrize("piece", HASH_FORMS)
    def test_find_task_refs_is_linear(self, piece: str) -> None:
        assert_linear(
            lambda k: partial(text_links.find_task_refs, _repeat(piece, k)), 24_000)

    @pytest.mark.parametrize("piece", BRACKET_FORMS)
    def test_prose_of_is_linear(self, piece: str) -> None:
        assert_linear(
            lambda k: partial(text_links.prose_of, _repeat(piece, k)), 24_000)

    @pytest.mark.parametrize("piece", BRACKET_FORMS[:2] + HASH_FORMS[:2])
    def test_scan_is_linear(self, piece: str) -> None:
        assert_linear(
            lambda k: partial(text_links.scan, [(_repeat(piece, k), True, None)]), 24_000)

    @pytest.mark.parametrize("piece", SCRUB_FORMS)
    def test_scrub_text_is_linear(self, piece: str) -> None:
        assert_linear(
            lambda k: partial(tool_refusals.scrub_text, _repeat(piece, k), "me@x.io"),
            24_000)

    @pytest.mark.parametrize("piece", ("\n", " \n", "\n\n ", ".\n"))
    def test_mail_ask_is_linear(self, piece: str) -> None:
        assert_linear(
            lambda k: partial(tool_packs._MAIL_ASK.search, _repeat(piece, k)), 24_000)

    def test_the_fence_fails_on_a_quadratic_pattern(self) -> None:
        old = re.compile(r"(?:^|[.?!,;:\n]\s*)(?:reply)\b")
        with pytest.raises(AssertionError):
            assert_linear(lambda k: partial(old.search, "\n" * k), 3_000)


# ── 2. The same answer ──────────────────────────────────────────────────────

_OLD_MD_LINK = re.compile(r"!?\[[^\]\n]*\]\(([^)\s]*)[^)\n]*\)")
_OLD_MD_FULL_REF = re.compile(r"!?\[([^\]\n]*)\]\[([^\]\n]*)\]")
_OLD_MD_SHORT_REF = re.compile(r"!?\[([^\]\n]+)\](?![\[(:])")
_OLD_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://\S+")
_OLD_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_OLD_MAIL_ASK = re.compile(
    r"(?i)(?:^|[.?!,;:\n]\s*|\b(?:and|then|also|please|you|me)\s+)"
    r"(?:reply|respond|answer|forward|send|check|read|search|find|summari[sz]e|open|show|draft|write)"
    r"\b[^.?!\n]{0,40}?\b(?:e-?mails?|mails?|inbox|mailbox)\b"
    r"(?!\s+(?:questions?|fields?|labels?|address|box|column|input|type|hint|required|optional)\b)"
)

#: Pieces of a normal message: words, numbers, links, code, mail asks.
PIECES = [
    "see ", "task ", "#12", " #7.", "#834,", "PR #5", "pr #9 ", "#ff00aa ", "#abc ", "#1st",
    "https://github.com/o/r/pull/3 ", "www.x.io/#4 ", "http://a.b/c ", "(#2)", "\\#3",
    "[a link](https://x.io/p?q=1 \"t\")", "[words](#14)", "![img](u.png)", "[ref][lab]",
    "[lab]", "[lab]: https://x.io\n", "[x][]", "[a [b](c)", "`code #8`", "```\n#9\n```\n",
    "\n", "\n\n", "  ", "- ", "1. ", "> ", "reply to Ravi's email", "send the mail",
    "and draft an email", "Check the inbox", "make a form", "me@x.io", "A.B@C.COM",
    "a@b", "name+tag@sub.example.org", "mailto:me@x.io", "ftp://h/p", "postgresql://u:p@h/db",
    "a://b", "x-y.z+w://q", "/opt/app/x", "C:\\Users\\x", "word ", "word, ", "Hi. ", "Done! ",
    "; ", ": ", "? ", "ok", "Reply", "please send", "then show", "me read", "  \n  ", "\t",
]


def _random(count: int, longest: int, seed: int = 6069) -> Any:
    rng = random.Random(seed)
    for _ in range(count):
        yield "".join(rng.choices(PIECES, k=rng.randint(0, longest)))


def _spaced(count: int, longest: int, seed: int) -> Any:
    rng = random.Random(seed)
    for _ in range(count):
        yield "\x00".join(rng.choices(PIECES, k=rng.randint(0, longest)))


def _with_old_markdown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(text_links, "_MD_LINK", _OLD_MD_LINK)
    monkeypatch.setattr(text_links, "_MD_FULL_REF", _OLD_MD_FULL_REF)
    monkeypatch.setattr(text_links, "_MD_SHORT_REF", _OLD_MD_SHORT_REF)


class TestTheSameAnswer:
    def test_prose_of_on_4000_normal_texts(self, monkeypatch: pytest.MonkeyPatch) -> None:
        texts = list(_random(4000, 40))
        new = [text_links.prose_of(t) for t in texts]
        _with_old_markdown(monkeypatch)
        assert new == [text_links.prose_of(t) for t in texts]

    def test_scan_on_4000_normal_texts(self, monkeypatch: pytest.MonkeyPatch) -> None:
        texts = list(_random(4000, 40, seed=1))
        new = [text_links.scan([(t, True, None), (t, False, None)]) for t in texts]
        _with_old_markdown(monkeypatch)
        assert new == [text_links.scan([(t, True, None), (t, False, None)]) for t in texts]

    def test_find_task_refs_on_4000_normal_texts(self) -> None:
        for t in _random(4000, 40, seed=2):
            assert text_links.find_task_refs(t) == _old_find_task_refs(t), t

    def test_scrub_text_on_4000_normal_texts(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Pieces stand apart: "3https://x" is no normal text, and the new scrub
        # removes its "3" too (see the limits).
        texts = [" ".join(t.split("\x00")) for t in _spaced(4000, 30, seed=3)]
        new = [tool_refusals.scrub_text(t, "me@x.io", limit=10_000) for t in texts]
        monkeypatch.setattr(tool_refusals, "_URL", _OLD_URL)
        monkeypatch.setattr(tool_refusals, "_EMAIL", _OLD_EMAIL)
        old = [tool_refusals.scrub_text(t, "me@x.io", limit=10_000) for t in texts]
        assert new == old

    def test_mail_ask_on_6000_normal_texts(self) -> None:
        for t in _random(6000, 20, seed=4):
            assert bool(tool_packs._MAIL_ASK.search(t)) == bool(_OLD_MAIL_ASK.search(t)), t


def _old_find_task_refs(value: str) -> list[text_links.TaskRefMatch]:
    """``find_task_refs`` before task 6069: each candidate reads its word again."""
    if "#" not in value:
        return []
    out = []
    for m in text_links._CANDIDATE.finditer(value):
        start = m.start()
        run = text_links._HEX_RUN.match(value[start:])
        if (len(run.group(0)) - 1 if run else 0) in (6, 8):
            continue
        a = start
        while a > 0 and not text_links._SPACE_RE.match(value[a - 1]):
            a -= 1
        b = start
        while b < len(value) and not text_links._SPACE_RE.match(value[b]):
            b += 1
        word = value[a:b]
        if "://" in word or re.match(r"\(?www\.", word, re.IGNORECASE):
            continue
        if text_links._is_other_kind(value, start, m.end()):
            continue
        out.append(text_links.TaskRefMatch(start, m.end(), int(m.group(1))))
    return out


# ── 3. The limits ───────────────────────────────────────────────────────────


class TestTheLimits:
    """Where the answer changed on purpose: text that no member writes."""

    def test_a_link_of_normal_length_hides_its_words(self) -> None:
        words = "x" * 250
        assert text_links.prose_of(f"[{words}](https://x.io)") == " https://x.io "

    def test_words_past_the_bound_hide_nothing(self) -> None:
        words = "x" * (text_links._MD_WORDS + 1)
        assert words in text_links.prose_of(f"[{words}](https://x.io)")

    def test_an_address_of_normal_length_goes(self) -> None:
        assert tool_refusals.scrub_text("a.b@c.example.org", "") == "<address removed>"
        assert tool_refusals.scrub_text("ftp://h/p x") == "<link removed> x"

    def test_a_run_that_is_too_long_goes_whole(self) -> None:
        """Main removed each of these, so the scrub keeps no fragment of them."""
        for text in (
            "x" * 80 + "@c.io",                      # a local part over 64
            "me@" + "d" * 300 + ".example.org",       # a domain over 255
            "me@c." + "t" * 70,                       # a TLD over 63
            "k" * 60 + "://h/p",                      # a key glued to a scheme
            "1" + "s" * 40 + "://h/p",                # a scheme that starts with a digit
            "a@b.com-c@d.org",                        # addresses that are glued
            "a@b.com%bob@corp.com+z@w.org",
        ):
            out = tool_refusals.scrub_text(f"see {text} end", "")
            assert out in ("see <address removed> end", "see <link removed> end"), out

    def test_the_scrub_covers_each_span_that_the_old_patterns_removed(self) -> None:
        # Two addresses with no mark between them ("a@b.comc@d.org") are no normal
        # text: the second one starts inside a run, so it stays.
        for text in (" ".join(t.split("\x00")) for t in _spaced(3000, 30, seed=5)):
            for old, new in ((_OLD_URL, tool_refusals._URL), (_OLD_EMAIL, tool_refusals._EMAIL)):
                covered = [m.span() for m in new.finditer(text)]
                for m in old.finditer(text):
                    assert any(a <= m.start() and m.end() <= b for a, b in covered), (
                        text, m.group(0))

    def test_the_blank_run_before_a_mail_ask(self) -> None:
        assert tool_packs._MAIL_ASK.search("ok.  \n  reply to my email")
        assert not tool_packs._MAIL_ASK.search("ok." + " " * 30 + "reply to my email")
