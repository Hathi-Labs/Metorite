"""MIQ-5a (task 5690): the gates of email search by meaning, with no database.

Spec: ``project-docs/specs/mail_intelligence.md`` §5.4. The R8 half is
``test_email_search_meaning_r8.py``.

* The reader of ``EMAIL_SEARCH_MEANING_ORGS`` fails closed, and the route
  also needs ``EMAIL_SEMANTIC_SEARCH_ENABLED``.
* With the flag off, the vector half runs no statement and makes no embed.
* ``query_inbox(everywhere=true)`` sends ``hybrid`` only with words and the
  flag on for the bound tenant. A related row says so, and the page hint
  counts the keyword rows only.
"""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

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
    answer = {"emails": [_email(1, False), _email(2, True), _email(3, False)], "total": 41}
    out, _ = _ask(monkeypatch, answer, query="blades", everywhere=True, limit=2)
    lines = [line for line in out.splitlines() if line.startswith("• id=")]
    assert agents._RELATED_MARK in lines[1]
    assert agents._RELATED_MARK not in lines[0] + lines[2]
    # 40 keyword hits, 2 on this page: the next page starts at 2.
    assert "offset=2" in out
