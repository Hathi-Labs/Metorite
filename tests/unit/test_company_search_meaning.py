"""Task 6027: the meaning half of company search is its own ask.

Spec: ``project-docs/specs/find_engine.md`` §3.1 rung 5 and §3.2, and
``knowledge_base.md`` §20.4. No database and no embedding call: every app and
the embed door are fakes.

The evidence (production, 2026-12-10): the meaning half ran out of time on 23
of 31 searches. One embed took 1.2 s on average. Knowledge waited 0.8 s for it.
Email gave the wait and its vector read what was left of 0.8 s together.

The claims, each written so a wrong build fails it:

* **A slow embed still gives hits by meaning**, inside the time of pass 1.
* **The word hits never wait past the pass, and no source is skipped**, for an
  embed that is too slow, one that fails and a vector read that is too slow.
* **The wait holds no slot.** A second search runs under the wait of the first.
* **Slow vector reads leave slots for the word asks** of other members, and a
  search that finds no free place for its read still answers on time.
* **An org with no mail vector waits for no embed.**
* **The same words embed once** for some minutes, for one org only.
* **The log line proves it**: the outcome, the two times and the budget.
* **The word half of Email takes the mail index** (FS-5b).

Mutations this file catches (R7): the route hands ``hybrid`` to the word asks
again -> ``test_the_word_asks_take_no_vector``; the wait keeps its slot ->
``test_the_wait_for_the_embed_holds_no_slot``; a vector read takes no place of
``MEANING_SESSIONS`` -> ``test_slow_vector_reads_leave_slots_for_the_word_asks``;
the recent store drops the org from its key ->
``test_another_org_embeds_the_same_words_itself``.
"""

from __future__ import annotations

import asyncio
import logging
import time
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.kb_index import query as kb_query
from gateway.retrieval import company, sources, turn_vector

from tests.unit.test_company_search_recency import recency  # noqa: F401
from tests.unit.test_company_search_sources import (  # noqa: F401
    ALL,
    ORG,
    OTHER_ORG,
    apps,
    member,
)

WORDS = "bill for the third month"


def _mail(ident: str) -> dict[str, Any]:
    return {"id": ident, "subject": ident, "from_address": {}, "snippet": "",
            "received_at": None, "highlight": ""}


def _page(ident: str) -> dict[str, Any]:
    return {"page_id": ident, "space_id": "s", "space_name": "Company", "title": ident,
            "heading_path": ident, "text": ident, "score": 0.1, "updated_at": None,
            "href": f"/knowledge/pages/{ident}"}


class _World:
    """The two sources with a meaning half, over a fake embed door.

    ``m-word`` and ``k-word`` match the words. ``m-near`` and ``k-near`` match
    by meaning only, so they show only when the vector came.
    """

    def __init__(self) -> None:
        self.door: list[str] = []
        self.door_delay = 0.0
        self.vector: list[float] | None = [0.5, 0.5]
        self.read_delay = 0.0
        #: The time of the vector read of Knowledge.
        self.page_delay = 0.0
        #: The vector reads of Email that run now.
        self.reading = 0
        self.mail_vectors = True
        self.word_pages = ["k-word"]

    async def embed(self, texts: list[str], **_kw: Any) -> list[list[float] | None]:
        self.door.append(texts[0])
        await asyncio.sleep(self.door_delay)
        return [self.vector]

    async def mails(self, **_kw: Any) -> dict[str, Any]:
        return {"emails": [_mail("m-word")], "total": None}

    async def semantic(self, *, embed: Any, words: str, **_kw: Any) -> list[dict[str, Any]]:
        if not self.mail_vectors:
            return []
        vector = await embed(words)
        if vector is None:
            return []
        self.reading += 1
        try:
            await asyncio.sleep(self.read_delay)
        finally:
            self.reading -= 1
        return [_mail("m-near")]

    async def pages(self, *, q: str, hybrid: bool, user: Any, **_kw: Any) -> dict[str, Any]:
        vector = await kb_query.embed_query(user.organization_id, q) if hybrid else None
        if vector is not None:
            await asyncio.sleep(self.page_delay)
        near = ["k-near"] if vector is not None else []
        return {"query": q, "degraded": vector is None,
                "hits": [_page(i) for i in [*near, *self.word_pages]]}


@pytest.fixture()
def world(apps, recency, monkeypatch) -> _World:  # noqa: F811
    import gateway.routes.email.transport.search as email_search
    import gateway.routes.knowledge.search as kb_search
    from acb_common import get_settings

    recency(True)
    w = _World()
    monkeypatch.setattr(kb_query.embed_door, "embed", w.embed)
    monkeypatch.setattr(email_search, "search_messages", w.mails)
    monkeypatch.setattr(email_search, "semantic_messages", w.semantic)
    monkeypatch.setattr(kb_search, "search_pages", w.pages)
    settings = get_settings()
    monkeypatch.setattr(settings, "knowledge_embed", "*", raising=False)
    monkeypatch.setattr(settings, "knowledge_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "email_semantic_search_enabled", True, raising=False)
    return w


async def _ask(q: str = WORDS, user: Any = None) -> dict[str, Any]:
    return await company.company_search(
        q=q, apps=None, k=5, user=user or member(*ALL), after=None)


def _timed(q: str = WORDS, user: Any = None) -> tuple[dict[str, Any], float]:
    began = time.monotonic()
    answer = asyncio.run(_ask(q, user))
    return answer, time.monotonic() - began


def _ids(answer: dict[str, Any]) -> set[str]:
    return {h["id"] for h in answer["hits"]}


class _Log:
    def __init__(self) -> None:
        self.lines: list[tuple[str, dict[str, Any]]] = []

    def info(self, event: str, **fields: Any) -> None:
        self.lines.append((event, fields))

    def embed(self) -> dict[str, Any]:
        (_event, fields), = [line for line in self.lines if line[0] == "search.company.embed"]
        return fields


# ── The time of the two halves ──────────────────────────────────────────────

class TestASlowEmbed:
    def test_a_slow_embed_still_gives_hits_by_meaning(self, world):
        """The failure of 2026-12-10: 1.5 s is inside what production takes."""
        world.door_delay = 1.5
        answer, took = _timed()
        assert answer["meaning"] == "ran"
        assert {"m-word", "m-near", "k-word", "k-near"} <= _ids(answer)
        assert answer["skipped"] == []
        assert world.door == [WORDS], "every source shares one embed"
        assert took < company.TOTAL_BUDGET_S

    def test_a_very_slow_embed_gives_the_word_hits_on_time(self, world):
        world.door_delay = 10.0
        answer, took = _timed()
        assert answer["meaning"] == "timed_out"
        assert {"m-word", "k-word"} <= _ids(answer)
        assert not {"m-near", "k-near"} & _ids(answer)
        assert answer["skipped"] == []
        assert took < company.TOTAL_BUDGET_S

    def test_a_failed_embed_gives_the_word_hits(self, world):
        world.vector = None
        answer, _took = _timed()
        assert answer["meaning"] == "failed"
        assert {"m-word", "k-word"} <= _ids(answer)
        assert answer["skipped"] == []

    @pytest.mark.parametrize(("knowledge", "flag"), [(False, True), (True, True), (True, False)])
    def test_an_index_scan_with_no_row_is_named(self, world, monkeypatch, knowledge, flag):
        """Task 6027: the INDEX path of Email raises ``VectorScanShort`` when
        its scan finds no row of the scope. With ``MAIL_SEARCH_VECTOR_ORGS``
        on, ``meaning_why`` names Email. With it off, the answer has no such
        key. With Email the one source by meaning, ``meaning`` reads
        ``failed``. With Knowledge, which answered, it reads ``ran``. The
        word hits stay."""
        import gateway.routes.email.transport.search as email_search
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "mail_search_vector_orgs", "*" if flag else "",
                            raising=False)
        if not knowledge:
            monkeypatch.setattr(get_settings(), "knowledge_embed", "", raising=False)

        async def semantic(*, embed: Any, words: str, **_kw: Any) -> list[dict[str, Any]]:
            await embed(words)
            raise email_search.VectorScanShort("the vector index gave no row of the scope")

        monkeypatch.setattr(email_search, "semantic_messages", semantic)
        answer, _took = _timed()
        assert answer["meaning"] == ("ran" if knowledge else "failed")
        if flag:
            assert answer["meaning_why"] == {"email": "failed"}
        else:
            assert "meaning_why" not in answer
        assert "m-word" in _ids(answer) and "m-near" not in _ids(answer)
        assert ("k-near" in _ids(answer)) is knowledge
        assert answer["skipped"] == []

    def test_a_read_past_its_statement_limit_reads_timed_out(self, world, monkeypatch):
        """Task 6027: ``semantic_messages`` raises ``TimeoutError`` for a count
        or a read that Postgres cancelled at its LOCAL limit. With Email the
        one source by meaning, ``meaning`` reads ``timed_out``."""
        import gateway.routes.email.transport.search as email_search
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "mail_search_vector_orgs", "*", raising=False)
        monkeypatch.setattr(get_settings(), "knowledge_embed", "", raising=False)

        async def semantic(*, embed: Any, words: str, **_kw: Any) -> list[dict[str, Any]]:
            await embed(words)
            raise TimeoutError("a vector read passed its statement limit")

        monkeypatch.setattr(email_search, "semantic_messages", semantic)
        answer, _took = _timed()
        assert answer["meaning"] == "timed_out"
        assert answer["meaning_why"] == {"email": "timed_out"}
        assert "m-word" in _ids(answer)

    @pytest.mark.parametrize("flag", [False, True])
    def test_a_zero_with_a_late_mail_read_keeps_the_kr_zero_text(self, world, monkeypatch, flag):
        """Task 6027, review of 2026-12-12: Knowledge answers by meaning with
        no hit, and the read of Email runs out of time, so ``meaning`` reads
        ``ran``. With no mark of FIND-4, the zero text of the search tool is
        the text of KR-ZERO, byte for byte, with the flag off and on
        (``packages/acb_skills/AGENTS.md`` item 5n)."""
        import gateway.routes.email.transport.search as email_search
        import gateway.routes.knowledge.search as kb_search
        from acb_common import get_settings
        from acb_skills import company_search_tools as cst

        monkeypatch.setattr(get_settings(), "mail_search_vector_orgs", "*" if flag else "",
                            raising=False)
        monkeypatch.setattr(company, "TOTAL_BUDGET_S", 1.5)
        world.read_delay = 10.0

        async def no_mail(**_kw: Any) -> dict[str, Any]:
            return {"emails": [], "total": None}

        async def no_pages(*, q: str, hybrid: bool, user: Any, **_kw: Any) -> dict[str, Any]:
            if hybrid:
                await kb_query.embed_query(user.organization_id, q)
            return {"query": q, "degraded": False, "hits": []}

        monkeypatch.setattr(email_search, "search_messages", no_mail)
        monkeypatch.setattr(kb_search, "search_pages", no_pages)
        # A member who holds Email and Knowledge only, so no other app answers.
        answer, _took = _timed(user=member("email", "knowledge"))
        assert answer["hits"] == [] and answer["meaning"] == "ran"
        assert "skipped_why" not in answer
        if flag:
            assert answer["meaning_why"] == {"email": "timed_out"}
        else:
            assert "meaning_why" not in answer
        text = cst.format_answer(answer, dated=True)
        kr_zero = cst.format_answer(
            {key: value for key, value in answer.items() if key != "meaning_why"}, dated=True)
        assert text == kr_zero
        assert cst.MEANING_WORDS["ran"] in text and "The meaning search of" not in text

    def test_reads_that_answer_leave_no_meaning_why(self, world):
        answer, _took = _timed()
        assert answer["meaning"] == "ran"
        assert "meaning_why" not in answer

    def test_vector_reads_that_are_all_late_do_not_say_ran(self, world, monkeypatch):
        monkeypatch.setattr(company, "TOTAL_BUDGET_S", 1.5)
        world.read_delay = world.page_delay = 10.0
        answer, took = _timed()
        assert answer["meaning"] == "timed_out"
        assert {"m-word", "k-word"} <= _ids(answer)
        assert answer["skipped"] == []
        assert took < world.read_delay

    def test_one_late_read_keeps_the_hits_of_the_other(self, world, monkeypatch):
        log = _Log()
        monkeypatch.setattr(company, "_events", log)
        monkeypatch.setattr(company, "TOTAL_BUDGET_S", 1.5)
        world.read_delay = 10.0
        answer, _took = _timed()
        assert answer["meaning"] == "ran"
        assert {"m-word", "k-near"} <= _ids(answer) and "m-near" not in _ids(answer)
        # The line still names the read of Email that ran out of time.
        assert log.embed()["outcome"] == "ran"
        assert log.embed()["read_fault"] == "timed_out"

    @pytest.mark.parametrize(("error", "level"), [
        (None, logging.INFO), (RuntimeError("the database says no"), logging.WARNING)])
    def test_a_failed_read_warns_and_a_late_one_does_not(
            self, world, monkeypatch, caplog, error, level):
        import gateway.routes.email.transport.search as email_search

        async def semantic(*, embed: Any, words: str, **_kw: Any) -> list[dict[str, Any]]:
            await embed(words)
            if error is not None:
                raise error
            await asyncio.sleep(10)
            return []

        monkeypatch.setattr(email_search, "semantic_messages", semantic)
        monkeypatch.setattr(company, "TOTAL_BUDGET_S", 1.5)
        with caplog.at_level(logging.INFO, logger=company.logger.name):
            _timed()
        lines = [r for r in caplog.records if r.message == "search.company vectors skipped"]
        assert [r.levelno for r in lines] == [level]
        assert "the database says no" not in caplog.text

    def test_the_word_asks_take_no_vector(self, world, monkeypatch):
        """The word ask of Knowledge is done before the embed is."""
        seen: list[tuple[bool, bool]] = []
        real = world.pages

        async def pages(**kw: Any) -> dict[str, Any]:
            out = await real(**kw)
            embed = turn_vector._EMBED.get()
            seen.append((kw["hybrid"], embed is not None and embed.result == "ok"))
            return out

        import gateway.routes.knowledge.search as kb_search

        monkeypatch.setattr(kb_search, "search_pages", pages)
        world.door_delay = 1.0
        _timed()
        assert seen == [(False, False), (True, True)]

    def test_the_pass_and_the_answer_keep_the_times_of_before(self):
        assert company.TOTAL_BUDGET_S == 4.0 and company.ANSWER_CAP_S == 6.0
        half = company.TOTAL_BUDGET_S - company.MEANING_RESERVE_S
        # The vector reads keep a second after the latest embed.
        assert half - company.EMBED_BUDGET_S >= 1.0
        # A late meaning half leaves pass 2 its whole time.
        assert half + company.BROADEN_BUDGET_S <= company.ANSWER_CAP_S


class TestTheWaitHoldsNothing:
    def test_the_wait_for_the_embed_holds_no_slot(self, world, monkeypatch):
        """The order, not a clock: with one slot, a second search ends while
        the first one still waits for its embed. Mutation: drop
        ``slot.give_back()`` from ``_ask_meaning_of`` -> the second search
        gets the slot after the first one ends -> red."""
        monkeypatch.setattr(company, "FIND_SESSIONS", 1)
        world.door_delay = 2.0

        async def both() -> bool:
            first = asyncio.create_task(_ask("first words"))
            while not world.door:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.5)
            # This member holds no app with a meaning half.
            await _ask("other words", member("projects", "people"))
            waiting = not first.done()
            await first
            return waiting

        assert asyncio.run(both())

    def test_slow_vector_reads_leave_slots_for_the_word_asks(self, world):
        """The order, not a clock: four searches hold slow vector reads, and the
        words of another member and ``resolve_name`` still answer first."""
        from gateway.retrieval import names

        world.read_delay = world.page_delay = 3.0

        async def name() -> str:
            return "name"

        async def go() -> tuple[Any, ...]:
            loop = asyncio.get_running_loop()
            first = [asyncio.create_task(_ask(f"name {i}")) for i in range(4)]
            while not world.reading:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.5)  # the other reads take each slot they can
            named, got = await asyncio.gather(
                names._timed(name, loop.time() + names.NAMES_BUDGET_S),
                _ask("other words", member("projects", "people", "crm")),
            )
            ended = [t.done() for t in first]
            for task in first:
                task.cancel()
            await asyncio.gather(*first, return_exceptions=True)
            return named, got["skipped"], ended

        assert asyncio.run(go()) == ("name", [], [False] * 4)

    def test_a_search_with_no_place_for_its_read_answers_on_time(self, world, monkeypatch):
        """Each place is taken for good. Mutation: take the slot outside the
        ``wait_for`` of ``_ask_meaning_of`` -> the hang guard fires -> red."""
        log = _Log()
        monkeypatch.setattr(company, "_events", log)
        monkeypatch.setattr(company, "TOTAL_BUDGET_S", 1.0)

        async def go() -> dict[str, Any]:
            for _ in range(company.MEANING_SESSIONS):
                await company._meaning_slots().acquire()
            return await asyncio.wait_for(_ask(), 10)

        answer = asyncio.run(go())
        assert {"m-word", "k-word"} <= _ids(answer)
        assert answer["skipped"] == [] and answer["meaning"] == "timed_out"
        # No read got to the vector, and the line still shows a real time-out.
        fields = log.embed()
        assert fields["waited"] is False and fields["read_fault"] == "timed_out"

    def test_cancelled_and_late_searches_give_each_slot_back(self, world, monkeypatch):
        monkeypatch.setattr(company, "TOTAL_BUDGET_S", 0.8)
        world.door_delay, world.read_delay, world.page_delay = 0.1, 0.15, 0.15

        async def storm() -> tuple[int, int]:
            for turn in range(4):
                tasks = [asyncio.create_task(_ask(f"w {turn} {i}")) for i in range(6)]
                await asyncio.sleep(0.08 * turn)
                for task in tasks[:3]:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            return company._slots()._value, company._meaning_slots()._value

        assert asyncio.run(storm()) == (company.FIND_SESSIONS, company.MEANING_SESSIONS)

    def test_a_cancel_in_the_queue_for_a_slot_gives_the_place_back(self):
        async def go() -> tuple[int, int]:
            places = company._meaning_slots()
            for _ in range(company.FIND_SESSIONS):
                await company._slots().acquire()
            waiter = asyncio.create_task(company._Slot().take())
            await asyncio.sleep(0.01)
            queued = places._value
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
            return queued, places._value

        assert asyncio.run(go()) == (company.MEANING_SESSIONS - 1, company.MEANING_SESSIONS)

    def test_an_org_with_no_mail_vector_waits_for_no_embed(self, world, monkeypatch):
        from acb_common import get_settings

        log = _Log()
        monkeypatch.setattr(company, "_events", log)
        monkeypatch.setattr(get_settings(), "knowledge_embed", "", raising=False)
        world.mail_vectors = False
        world.door_delay = 10.0
        answer, took = _timed()
        assert "m-word" in _ids(answer)
        assert took < company.EMBED_BUDGET_S
        # No source asked for the vector, so nothing was late (BRAIN-10d).
        # Mutation: give `timed_out` without the look at `waited` in `outcome`.
        assert answer["meaning"] == "ran"
        assert log.embed()["waited"] is False and log.embed()["read_fault"] is None

    def test_a_page_found_by_meaning_alone_is_no_gap(self, world, monkeypatch):
        noted: list[int | None] = []
        monkeypatch.setattr(company, "_note_gap", lambda _b, _u, _w, hits: noted.append(hits))
        world.word_pages = []
        answer, _took = _timed()
        assert "k-near" in _ids(answer)
        assert noted == [1]


# ── The same words again ────────────────────────────────────────────────────

class TestTheSameWordsAgain:
    def test_the_same_words_embed_once(self, world):
        async def twice() -> list[str]:
            return [(await _ask())["meaning"] for _ in range(2)]

        assert asyncio.run(twice()) == ["ran", "ran"]
        assert world.door == [WORDS]

    def test_other_words_embed_again(self, world):
        async def two() -> None:
            await _ask("first words")
            await _ask("other words")

        asyncio.run(two())
        assert world.door == ["first words", "other words"]

    def test_another_org_embeds_the_same_words_itself(self, world):
        async def two() -> None:
            await _ask()
            await _ask(user=member(*ALL, org=OTHER_ORG))

        asyncio.run(two())
        assert world.door == [WORDS, WORDS]

    def test_a_caller_with_no_org_keeps_nothing(self, world):
        async def two() -> None:
            for _ in range(2):
                await _ask(user=member(*ALL, org=None))

        asyncio.run(two())
        assert world.door == [WORDS, WORDS]

    def test_a_kept_vector_ends(self, world, monkeypatch):
        monkeypatch.setattr(turn_vector, "RECENT_S", 0.0)

        async def twice() -> None:
            await _ask()
            await _ask()

        asyncio.run(twice())
        assert world.door == [WORDS, WORDS]

    def test_an_ended_entry_leaves_the_memory_at_the_next_search(self, world, monkeypatch):
        """Other words delete it too, so the words of a member do not stay."""
        async def two() -> list[str]:
            monkeypatch.setattr(turn_vector, "RECENT_S", 0.0)
            await _ask("first words")
            monkeypatch.setattr(turn_vector, "RECENT_S", 600.0)
            await _ask("other words")
            return [words for _org, words in turn_vector._RECENT[asyncio.get_running_loop()]]

        assert asyncio.run(two()) == ["other words"]

    def test_a_failure_is_not_kept(self, world):
        async def twice() -> str:
            world.vector = None
            await _ask()
            world.vector = [0.5, 0.5]
            return (await _ask())["meaning"]

        assert asyncio.run(twice()) == "ran"
        assert world.door == [WORDS, WORDS]

    def test_the_store_has_a_bound(self, world, monkeypatch):
        monkeypatch.setattr(turn_vector, "RECENT_MAX", 1)

        async def three() -> None:
            for words in ("first words", "other words", "first words"):
                await _ask(words)

        asyncio.run(three())
        assert world.door == ["first words", "other words", "first words"]

    def test_a_closed_flag_takes_no_kept_vector(self, world, monkeypatch):
        from acb_common import get_settings

        async def two() -> dict[str, Any]:
            await _ask()
            monkeypatch.setattr(get_settings(), "knowledge_embed", "", raising=False)
            monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", False,
                                raising=False)
            return await _ask()

        answer = asyncio.run(two())
        assert answer["meaning"] == "off"
        assert not {"m-near", "k-near"} & _ids(answer)


# ── The log line ────────────────────────────────────────────────────────────

class TestTheLogLine:
    def test_it_names_the_two_times_and_the_budget(self, world, monkeypatch):
        log = _Log()
        monkeypatch.setattr(company, "_events", log)
        world.door_delay, world.read_delay = 0.3, 0.2
        _timed()
        fields = log.embed()
        assert fields["outcome"] == "ran" and fields["cached"] is False
        assert fields["waited"] is True
        assert fields["ms"] >= 250 and fields["read_ms"] >= 150
        assert fields["budget_ms"] == round(company.EMBED_BUDGET_S * 1000)
        assert "bill" not in repr(log.lines)

    def test_with_no_vector_it_names_no_read(self, world, monkeypatch):
        log = _Log()
        monkeypatch.setattr(company, "_events", log)
        world.vector = None
        _timed()
        fields = log.embed()
        assert fields["outcome"] == "failed" and fields["read_ms"] is None

    def test_a_kept_vector_is_named(self, world, monkeypatch):
        log = _Log()

        async def twice() -> None:
            await _ask()
            monkeypatch.setattr(company, "_events", log)
            await _ask()

        asyncio.run(twice())
        fields = log.embed()
        assert fields["cached"] is True and fields["ms"] == 0


# ── The word half of Email takes the index of FS-5b ─────────────────────────

async def test_the_word_half_of_email_takes_the_mail_index(monkeypatch):
    """``search_messages`` as ``_email`` calls it goes through
    ``narrow_to_index``. Mutation: ``hybrid=True`` in the call -> red."""
    from unittest.mock import patch

    from tests.unit import test_email_search_ids_source as ids

    ids._flags(monkeypatch, "*")
    db = ids._Db([])
    user = SimpleNamespace(email="u@example.com", organization_id=ids.ORG)
    with patch.object(ids.search_mod, "_tenant_session", ids.bind_db(db)):
        assert await sources._email(user, "injector blades", 5) == []
    calls = [sql for sql, _ in db.captured if "FROM email_search_ids(" in sql]
    assert len(calls) == 1
    page = [sql for sql, _ in db.captured if "FROM email_messages em" in sql]
    assert page and all("em.id = ANY(CAST(:fts_ids AS uuid[]))" in sql for sql in page)
