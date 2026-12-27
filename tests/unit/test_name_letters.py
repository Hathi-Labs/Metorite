"""The letters that NFKD does not fold (task 5427).

``name_match.words`` maps dotless i, ø, ł, đ, æ, œ and þ (``name_match.LETTERS``). The
first class fences the map. The others fence its callers: no SQL of the
product maps those letters, so a caller that gives a word to raw SQL must
still find the record that holds the letter. The R8 half is
``test_name_letters_r8.py``.
"""

from __future__ import annotations

import asyncio
import re
import time
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import name_match
from gateway import chat_search
from gateway.retrieval import company, find, names, sources
from gateway.routes.crm import field_sql

DOTLESS = "\u0131"


class TestTheMap:
    @pytest.mark.parametrize("raw, folded", [
        ("Øyvind", ["oyvind"]),
        (f"{DOTLESS}ş{DOTLESS}k", ["isik"]),
        ("I\u015f\u0131k", ["isik"]),
        ("Łukasz Paweł", ["lukasz", "pawel"]),
        ("Đorđe", ["dorde"]),
        ("Kjær ÆSA", ["kjaer", "aesa"]),
        ("Cœur ŒUVRE", ["coeur", "oeuvre"]),
        ("Þór", ["thor"]),
        # A mark on a letter of the map goes first.
        ("Ǿre ǣ", ["ore", "ae"]),
        ("Müller & Söhne", ["muller", "sohne"]),
        ("Neuropeak - Snowflake", ["neuropeak", "snowflake"]),
    ])
    def test_the_words(self, raw: str, folded: list[str]) -> None:
        assert name_match.words(raw) == folded

    def test_a_bare_word_stands_for_each_word(self) -> None:
        text = f"Øyvind Kjær, {DOTLESS}ş{DOTLESS}k Müller 3D"
        assert name_match.bare_words(text) == ("øyvind", "kjær", f"{DOTLESS}s{DOTLESS}k",
                                               "muller", "3d")
        assert len(name_match.bare_words(text)) == len(name_match.words(text))

    def test_the_letters_that_a_search_must_keep(self) -> None:
        for text in ("Øyvind", "PAWEŁ", "Kjær", "Þór", DOTLESS):
            assert name_match.holds_letter(text), text
        for text in ("Müller", "Oyvind", "", None, "Иван"):
            assert not name_match.holds_letter(text), text

    def test_the_two_spellings_score_as_one_name(self) -> None:
        for left, right in (("Lukasz", "Łukasz"), ("Oyvind", "Øyvind"), ("Kjaer", "Kjær"),
                            ("Thor", "Þór"), ("isik", f"{DOTLESS}ş{DOTLESS}k")):
            assert name_match.name_score(left, right) == 1.0
            assert name_match.name_score(right, left) == 1.0

    def test_no_piece_is_a_false_initial(self) -> None:
        # The old words ("s", "k") were initials of any such name.
        assert not name_match.is_near(f"{DOTLESS}ş{DOTLESS}k", "Suresh Kumar")


class TestTheSpelling:
    def _best(self, asked: str, *found: str) -> str | None:
        best = name_match.best_spelling(asked, name_match.near_names(asked, found, 5))
        return best.spelling if best is not None else None

    def test_the_other_letter_is_a_spelling(self) -> None:
        assert self._best("Lukasz", "Łukasz Nowak") == "Łukasz"
        assert self._best("Østergaarden", "Ostergaarden AS") == "Ostergaarden"
        # The newest name spells it as typed. The other spelling still counts.
        assert self._best("Lukasz", "Lukasz A", "Łukasz B") == "Łukasz"

    def test_the_word_itself_is_none(self) -> None:
        assert self._best("Łukasz", "Łukasz Nowak") is None
        assert self._best("łukasz", "ŁUKASZ") is None
        assert self._best("Muller", "Müller") is None
        assert self._best("printer", "Printers") is None

    def test_each_variant_gives_one_name(self) -> None:
        got = name_match.near_names("lukasz", ["Łukasz A", "Lukasz B", "Łukasz C"], 5)
        assert sorted((n.name, n.spelling, n.score) for n in got) == [
            ("Lukasz B", "Lukasz", 1.0), ("Łukasz A", "Łukasz", 1.0)]


class TestTheCompanySearch:
    def test_coverage_counts_both_spellings(self) -> None:
        words = find.content_words("Øyvind printer")
        assert words == ["oyvind", "printer"]
        assert find.coverage(words, "Øyvind: the printer") == 2
        assert find.coverage(words, "Oyvind: the printers") == 2

    def test_a_near_ask_keeps_the_letters(self) -> None:
        """No app folds "ø" in its SQL, so the ask holds the raw words."""
        query = "Lukasz Øyvind printer"
        words = find.content_words(query)
        found = {"crm": name_match.near_lookup(["lukasz"], ["Łukasz Nowak"], 5)}
        ask, = company.near_asks(words, ["lukasz"], found, ["crm", "email"], query)
        assert ask.q == "Łukasz Øyvind printer"
        assert (ask.spelling, ask.rest) == ("Łukasz", "Øyvind printer")

    def test_the_typed_word_is_no_near_spelling_of_itself(self) -> None:
        words = find.content_words("Øyvind printer")
        found = {"crm": name_match.near_lookup(["oyvind"], ["Øyvind Hansen"], 5)}
        assert company.near_asks(words, ["oyvind"], found, ["crm"], "Øyvind printer") == []
        assert find.weighed(["oyvind"], found, "Øyvind printer") == []
        assert find.weighed(["oyvind"], found, "Oyvind printer") == [
            {"word": "Oyvind", "as": "Øyvind", "over_floor": True}]

    def test_a_hit_with_the_other_letter_is_still_a_miss(self) -> None:
        """The raw search of another app never saw «Łukasz», so the later
        passes must run. The hit still counts both words."""
        def found(title: str) -> dict[str, list[Any]]:
            hit = sources.Hit(app="email", kind="mail", id="1", title=title, hint="Mail",
                              href="/x")
            return {"email": [find.stamped(hit, words, "exact")]}

        words = find.content_words("Lukasz printers")
        other, same = found("Łukasz: the printer"), found("Lukasz: the printer")
        assert other["email"][0].covers == 2
        assert find.missed(other, words, "Lukasz printers") is True
        assert find.held(other, words, "Lukasz printers") == {"printers"}
        assert find.missed(same, words, "Lukasz printers") is False
        assert find.held(same, words, "Lukasz printers") == set(words)
        # The query as typed, and the final answer (no query), are no miss.
        assert find.missed(other, words, "Łukasz printers") is False
        assert find.missed(other, words) is False
        # No such letter anywhere: an accent alone starts no pass.
        words = find.content_words("Muller printers")
        assert find.missed(found("Müller's printer"), words, "Muller printers") is False

    async def test_the_words_alone_ask_both_forms(self, monkeypatch) -> None:
        asked: list[str] = []

        async def ask_each(_user: Any, q: str, keys: list[str], _k: int, **_kw: Any):
            asked.append(q)
            hit = sources.Hit(app="crm", kind="contact", id=q, title=f"{q} Hansen",
                              hint="Contact", href="/x")
            return {"crm": [hit]}, (["email"] if q == "Øyvind" else []), 0

        monkeypatch.setattr(company, "_ask_each", ask_each)
        loop_time = asyncio.get_running_loop().time()
        words = ["oyvind", "printer"]
        report, wide = await company._broaden(
            SimpleNamespace(), words, ["crm"], 8, options={}, since=None,
            until=loop_time + 5, tag=words, query="Øyvind printer")
        assert asked == ["Øyvind", "oyvind", "printer"]
        # One entry for the word, with the hits and the gaps of both asks.
        assert report[0] == {"word": "oyvind", "hits": 2, "skipped": ["email"]}
        assert {h.id for h in wide["crm"]} == {"Øyvind", "oyvind", "printer"}

        # A word with no such letter goes once, as before.
        asked.clear()
        await company._broaden(
            SimpleNamespace(), ["muller"], ["crm"], 8, options={}, since=None,
            until=loop_time + 5, tag=["muller"], query="Müller")
        assert asked == ["muller"]

    def test_the_chat_pattern_takes_the_typed_form(self) -> None:
        def holds(typed: str, text: str) -> bool:
            word, = find.content_words(typed)
            raw = find.searchable(find.asked_form(typed, word), word)
            low = text.lower()
            like = re.escape(find.stem_filter(word, raw)).replace("%", ".*")
            matched = re.search(find.whole_word_pattern(word, raw), low) is not None
            # The cheap LIKE never refuses what the pattern takes.
            assert not matched or re.fullmatch(like, low, re.DOTALL), (typed, text)
            return matched

        dotless = f"{DOTLESS}ş{DOTLESS}k"
        assert holds("Øyvind", "the mail of Øyvind") and holds("Øyvind", "the mail of Oyvind")
        assert holds(dotless, f"ask {dotless}!") and holds(dotless, "ask Isik")
        assert holds("Øl", "one øl please") and holds("ørings", "two orings")
        assert not holds("Øyvind", "the Øyvinder") and not holds("Øyvind", "yvind")
        # A word with no such letter keeps its old filter and its old pattern.
        assert find.stem_filter("printer", "printer") == "%printer%"
        assert find.whole_word_pattern("printer", "printer") == find.whole_word_pattern("printer")
        # Member input never raises: a typed form that is no token adds none.
        for bad in ("øy.*", "ø y", "ø\u0307"):
            assert find.whole_word_pattern("oyvind", bad) == find.whole_word_pattern("oyvind")
            assert find.stem_filter("oyvind", bad) == "%oyvind%"

    @pytest.mark.parametrize("typed, lower", [
        # `lower` is what Postgres gives (`test_name_letters_r8.py`).
        (f"\u0130smay{DOTLESS}lova", f"ismay{DOTLESS}lova"),
        (f"\u0130lk{DOTLESS}\u015f{DOTLESS}k", f"ilk{DOTLESS}\u015f{DOTLESS}k"),
        (f"\u0130p\u015f{DOTLESS}ro\u011flu", f"ip\u015f{DOTLESS}ro\u011flu"),
        ("\u0130Ø", "iø"),
    ])
    def test_a_dotted_capital_i_never_raises(self, typed: str, lower: str) -> None:
        """Python lowers it to "i" and a combining dot, which is no token."""
        word, = find.content_words(typed)
        raw = find.searchable(find.asked_form(typed, word), word)
        assert raw == typed
        pattern, like = find.whole_word_pattern(word, raw), find.stem_filter(word, raw)
        for text in (f"mail {lower} now", f"mail {word} now"):
            assert re.search(pattern, text), text
            assert like.strip("%") in text, text

    def test_the_cut_mark_is_in_no_typed_form(self) -> None:
        """«Tørr» of a cut text and the mark never read as "Tørré"."""
        assert not find._TOKEN.fullmatch(chat_search.CUT)
        assert chat_search.CUT not in find.WORD_EDGES
        pattern = find.whole_word_pattern("torre", "Tørré")
        assert re.search(pattern, "the tørré")
        assert not re.search(pattern, "the tørr" + chat_search.CUT)
        assert not re.search(pattern, "the tørré" + chat_search.CUT)

    def test_the_form_with_the_letter_wins(self) -> None:
        for query in ("Oyvind Øyvind", "Øyvind Oyvind"):
            assert find.content_words(query) == ["oyvind"]
            assert find.asked_form(query, "oyvind") == "Øyvind"
        assert find.asked_form("Sharath's SHARATH", "sharath") == "Sharath"

    def test_the_snippet_starts_near_the_typed_form(self) -> None:
        said = "x " * 60 + "Øyvind wrote"
        got = chat_search.snippet_of(said, ["oyvind", "Øyvind"])
        assert got.startswith("…") and "Øyvind wrote" in got


class TestTheNameSearch:
    """``resolve_name``: the raw SQL of an app folds nothing."""

    async def _ask(self, monkeypatch, typed: str, stored: list[str],
                   ) -> tuple[list[str], list[str]]:
        rows = [sources.Named(kind="contact", id=str(i), name=n, href="/x")
                for i, n in enumerate(stored)]

        class Source:
            names_word = False
            near = object()

            async def named_records(self, _user: Any, name: str, _k: int):
                hits = [r for r in rows
                        if all(w.lower() in r.name.lower() for w in name.split())]
                return hits, False

            async def near_names(self, _user: Any, words: list[str], k: int):
                return name_match.near_lookup(words, stored, k)

        monkeypatch.setitem(sources.REGISTRY, "crm", Source())
        until = asyncio.get_running_loop().time() + 5
        got = await names.ask_source(SimpleNamespace(), "crm", typed, until)
        assert got.skipped is None and got.near_skipped is None
        return [r.name for r in got.exact], [r.name for r, _s in got.near]

    async def test_a_plain_name_finds_the_letter_as_near(self, monkeypatch) -> None:
        assert await self._ask(monkeypatch, "Lukasz Nowak", ["Łukasz Nowak"]) == (
            [], ["Łukasz Nowak"])
        assert await self._ask(monkeypatch, "Lukasz", ["Lukasz A", "Łukasz B"]) == (
            ["Lukasz A"], ["Łukasz B"])

    async def test_the_letter_finds_the_plain_name_as_near(self, monkeypatch) -> None:
        assert await self._ask(monkeypatch, "Østergaarden", ["Ostergaarden AS"]) == (
            [], ["Ostergaarden AS"])

    async def test_the_same_letter_is_exact_once(self, monkeypatch) -> None:
        for typed in ("Łukasz", "łukasz"):
            assert await self._ask(monkeypatch, typed, ["Łukasz Nowak"]) == (
                ["Łukasz Nowak"], [])


class TestTheModuleSearch:
    def test_a_name_with_the_letter_stays_near(self) -> None:
        """``q`` is a raw ILIKE, so «Østergaarden» is no exact hit there."""
        for typed, stored in (("Ostergaarden", "Østergaarden AS"), ("Lukasz", "Łukasz Nowak"),
                              ("Łukasz", "Lukasz Nowak")):
            got = field_sql.rank_near([typed], [stored], deadline=time.monotonic() + 5)
            assert got.near == {0: (stored,)}, typed
        for typed, stored in (("Łukasz", "Łukasz Nowak"), ("Muller", "Müller GmbH")):
            assert field_sql.rank_near([typed], [stored]).near == {}, typed


async def test_the_sender_filter_offers_the_other_spelling(monkeypatch) -> None:
    """``/email/messages?near_sender``: the retry runs when raw SQL found no mail."""
    from gateway.routes.email.transport import contacts, messages

    async def rows(*_a: Any, **_kw: Any) -> list[tuple[str, str]]:
        return [("Łukasz Nowak", "ln@acme.test"), ("Piotr", "p@acme.test")]

    monkeypatch.setattr(contacts, "sender_rows", rows)
    monkeypatch.setattr(messages, "_near_wanted", lambda *_a: True)
    user = SimpleNamespace(email="me@acme.test")
    assert await messages._near_from(None, user, "Lukasz", None) == ("Łukasz", ["ln@acme.test"])
    assert await messages._near_from(None, user, "Łukasz", None) is None


def test_a_concern_matches_both_spellings() -> None:
    from gateway.routes.shell import feed_rank

    topics = feed_rank.concern_words(["Łódź"])
    assert topics == {"lodz"}
    assert feed_rank.matches_concern({"title": "Visit Lodz"}, topics)
