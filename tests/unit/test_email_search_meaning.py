"""MIQ-5a (task 5690): the gates of email search by meaning, with no database.

Spec: ``project-docs/specs/mail_intelligence.md`` §5.4. The R8 half is
``test_email_search_meaning_r8.py``.

* The reader of ``EMAIL_SEARCH_MEANING_ORGS`` fails closed, and the route
  also needs ``EMAIL_SEMANTIC_SEARCH_ENABLED``.
* With the flag off, the vector half runs no statement and makes no embed.
* A query with a leading ``-`` wants no hit by meaning. A quote and ``or`` do.
* ``query_inbox(everywhere=true)`` sends ``hybrid`` only with words, the
  flag on for the bound tenant, and ``EMAIL_SEMANTIC_SEARCH_ENABLED`` on: the
  one check of the route. A related row says so, and the page hint counts
  the keyword rows only.
* NARROW keeps every keyword hit at its cut of 200. A related row takes a
  free place only, keeps its mark in the snippet, and ``total`` counts the
  keyword hits.
"""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_common import get_settings
from acb_common.email_search_meaning_flag import email_search_meaning_on
from gateway.routes.email.transport import search

ORG = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def flag(monkeypatch):
    def set_(orgs: str, semantic: bool = True) -> None:
        monkeypatch.setattr(get_settings(), "email_search_meaning_orgs", orgs, raising=False)
        monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", semantic,
                            raising=False)
    return set_


def test_the_reader_fails_closed(flag) -> None:
    flag("")
    assert not email_search_meaning_on(ORG)
    flag("*")
    assert email_search_meaning_on(ORG) and not email_search_meaning_on(None)
    assert not email_search_meaning_on("")
    flag(f" {ORG.upper()} , other")
    assert email_search_meaning_on(ORG) and not email_search_meaning_on("other-org")


def test_the_route_also_needs_semantic_search(flag) -> None:
    flag("*", semantic=False)
    assert not search.meaning_allowed(ORG)
    flag("*", semantic=True)
    assert search.meaning_allowed(ORG)
    flag("", semantic=True)
    assert not search.meaning_allowed(ORG)


def test_the_default_of_the_flag_is_empty() -> None:
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["email_search_meaning_orgs"].default == ""


class _NoDb:
    async def execute(self, *_a, **_k):  # pragma: no cover - a call fails the test
        raise AssertionError("the vector half ran a statement")


def test_with_the_flag_off_the_vector_half_runs_nothing(monkeypatch) -> None:
    async def no_embed(*_a, **_k):  # pragma: no cover - a call fails the test
        raise AssertionError("the vector half called the embed")

    monkeypatch.setattr(search, "_meaning_vector", no_embed)
    answer = {"emails": [], "total": 0, "hybrid": False}

    async def run() -> None:
        scope = await search._near_scope(_NoDb(), None, ["true"], {}, wanted=False)
        assert scope is None
        await search._add_meaning(answer, user=None, words="w", match_q="x", scope=scope,
                                  light=True, k=10)

    asyncio.run(run())
    assert answer == {"emails": [], "total": 0, "hybrid": False}


@pytest.mark.parametrize(("q", "wanted"), [
    ("invoice -acme", False), ("-acme invoice", False), ('invoice -"acme corp"', False),
    ("invoice\t-acme", False), ("  -acme", False), ('"blade edges" -acme', False),
    ('"blade edges"-acme', False),
    ("invoice acme", True), ("follow-up mail", True), ('"blade edges"', True),
    ("invoice or receipt", True), ("   ", False),
])
def test_an_excluded_word_wants_no_hit_by_meaning(flag, q: str, wanted: bool) -> None:
    """A mail that holds the excluded word fails the keyword match, so the
    vector half would return it as related. Mutation: drop ``_excludes``."""
    flag("*")
    user = SimpleNamespace(organization_id=ORG)
    assert search._meaning_wanted(True, q, user) is wanted


# ── query_inbox ─────────────────────────────────────────────────────────────

_AGENT = (Path(__file__).resolve().parents[2] / "apps" / "agents"
          / "agent-email-assistant" / "agents.py")


def _agents():
    spec = importlib.util.spec_from_file_location("ea_search_meaning", _AGENT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


agents = _agents()


def _email(i: int, related: bool | None = None) -> dict:
    row = {"id": f"id{i}", "account_id": "acct", "subject": f"s{i}",
           "received_at": "2026-12-01T10:00:00+00:00", "from_address": {"email": "a@b.io"},
           "is_read": True, "snippet": f"snippet {i}"}
    if related is not None:
        row["related"] = related
    return row


def _ask(monkeypatch, answer: dict, **kw) -> tuple[str, dict]:
    sent: dict = {}

    async def fake_get(path, params=None):
        sent.update(params or {})
        return answer

    async def labels():
        return {"acct": "me"}

    monkeypatch.setattr(agents, "_get", fake_get)
    monkeypatch.setattr(agents, "_account_labels", labels)
    return asyncio.run(agents.query_inbox(**kw)), sent


def test_query_inbox_sends_hybrid_only_with_words_and_the_flag(monkeypatch, flag) -> None:
    from acb_common.db import bind_tenant, release_tenant

    answer = {"emails": [_email(1)], "total": 1}
    token = bind_tenant(ORG)
    try:
        flag("")
        _, sent = _ask(monkeypatch, answer, query="blades", everywhere=True)
        assert "hybrid" not in sent
        flag(ORG, semantic=False)
        # The route would add nothing, so the chat sends no hybrid and keeps
        # the FS-2 windows and the FS-5b index.
        _, sent = _ask(monkeypatch, answer, query="blades", everywhere=True)
        assert "hybrid" not in sent
        flag(ORG)
        _, sent = _ask(monkeypatch, answer, query="blades", everywhere=True)
        assert sent["hybrid"] == "true"
        _, sent = _ask(monkeypatch, answer, query="   ", everywhere=True)
        assert "hybrid" not in sent
        _, sent = _ask(monkeypatch, answer, everywhere=True)
        assert "hybrid" not in sent
    finally:
        release_tenant(token)


def test_a_related_row_says_so_and_the_page_hint_counts_keyword_rows(monkeypatch) -> None:
    # `total` counts the 40 keyword hits. The related row counts apart.
    answer = {"emails": [_email(1, False), _email(2, True), _email(3, False)], "total": 40,
              "related_count": 1}
    out, _ = _ask(monkeypatch, answer, query="blades", everywhere=True, limit=2)
    lines = [line for line in out.splitlines() if line.startswith("• id=")]
    assert agents._RELATED_MARK in lines[1]
    assert agents._RELATED_MARK not in lines[0] + lines[2]
    assert "Found 40 emails" in out and "showing 3, 1 of them near in meaning only" in out
    # 40 keyword hits, 2 on this page: the next page starts at 2.
    assert "offset=2" in out


@pytest.mark.parametrize("keyword_rows", [0, 1])
def test_the_broadened_lines_need_a_keyword_row(monkeypatch, keyword_rows: int) -> None:
    """A page of related rows only never says that its rows hold ANY word."""
    emails = [_email(1, True), _email(2, True)] + [_email(3, False)] * keyword_rows
    answer = {"emails": emails, "total": keyword_rows, "related_count": 2, "broadened": True}
    out, _ = _ask(monkeypatch, answer, query="red blue", everywhere=True, limit=10)
    assert "2 of them near in meaning only" in out
    assert ("ANY of the words" in out) is bool(keyword_rows)
    assert (agents._SEARCH_BROADENED_ONE_PAGE in out) is bool(keyword_rows)
    assert "does not match all the words" in out


def test_the_meaning_ready_check_needs_both_flags(flag) -> None:
    from acb_common.email_search_meaning_flag import email_search_meaning_ready

    flag(ORG, semantic=False)
    assert not email_search_meaning_ready(ORG)
    flag("", semantic=True)
    assert not email_search_meaning_ready(ORG)
    flag(ORG, semantic=True)
    assert email_search_meaning_ready(ORG) and not email_search_meaning_ready(None)


# ── NARROW ──────────────────────────────────────────────────────────────────

def _narrow():
    spec = importlib.util.spec_from_file_location("ea_narrow_meaning", _AGENT.with_name(
        "narrow_source.py"))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


narrow = _narrow()


def _row(i: int, related: bool = False) -> dict:
    row = {"id": f"id{i}", "subject": f"s{i}", "snippet": f"snippet {i}",
           "received_at": "2026-12-01T10:00:00+00:00", "from_address": {"email": "a@b.io"}}
    if related:
        row["related"] = True
    return row


def test_narrow_keeps_every_keyword_hit_at_the_cut() -> None:
    """200 keyword hits, and 10 related rows that the fusion put near the top.
    The cut keeps the 200 keyword hits, and no related row displaces one."""
    cap = narrow.MAX_CANDIDATES
    rows = [_row(i) for i in range(cap)]
    fused = rows[:5] + [_row(1000 + j, related=True) for j in range(10)] + rows[5:]
    kept = narrow.cut_rows(fused)
    assert len(kept) == cap
    assert [r["id"] for r in kept] == [r["id"] for r in rows]
    # With free places, the related rows stay, in the order of the route.
    few = [*rows[:3], _row(1000, related=True), *rows[3:5]]
    assert [r["id"] for r in narrow.cut_rows(few)] == [r["id"] for r in few]


def test_narrow_marks_a_related_candidate_and_counts_keyword_hits_only() -> None:
    rows = [_row(1), _row(2, related=True), _row(3)]

    async def get(_path, _params=None):
        return {"emails": rows, "total": 2, "related_count": 1}

    got = asyncio.run(narrow.EmailNarrowSource(get).candidates("blades", {}))
    assert got.total == 2
    snippets = [c.snippet for c in got.candidates]
    assert snippets[1].startswith(narrow.RELATED_MARK)
    assert not snippets[0].startswith(narrow.RELATED_MARK)
    assert not snippets[2].startswith(narrow.RELATED_MARK)
