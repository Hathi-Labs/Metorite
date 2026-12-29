"""Task 7226: a question about the books takes ``tier-powerful``.

Spec: ``project-docs/specs/ai_tier_routing.md`` §4.3b. The rules (R7):

1. Only a turn that holds an accounting connector AND asks for its figures
   moves. A greeting, a thank-you and a mail question keep the tier.
2. The words decide, with no model and before the first request, so the turn
   keeps one model on both start paths.
3. ``AI_ACCOUNTING_TIER_ORGS`` is off by default, and it fails closed.
4. The log line holds no word of the message.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from acb_common.settings import Settings, get_settings
from acb_skills import tier_policy

pytest.importorskip("agent_framework", reason="agent_framework not installed")

from orchestrator import _maf_mcp, executor

from tests.unit._native_maf_harness import (
    ScriptedModel,
    _a_tenant,  # noqa: F401 - a fixture, used by name
    drive_native,
    text_turn,
)
from tests.unit.test_tier_policy import (
    PA,
    PA_DIR,
    _flags,
    _ok,
    _routed,  # noqa: F401 - a fixture, used by name
    _routes,
    _tap,
    _turn_reply,
    _wire,
)

FLAG = "AI_ACCOUNTING_TIER_ORGS"
ORG = "org-native-maf-probe"
ASK = "What is the G/L total of account 40100 on 15 June?"


@pytest.fixture(autouse=True)
def _no_flag(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _on(monkeypatch, value: str = ORG) -> None:
    monkeypatch.setenv(FLAG, value)
    get_settings.cache_clear()


# ── Rule 1: the words ────────────────────────────────────────────────────────


@pytest.mark.parametrize("message", [
    ASK,
    "gl balance of 40100",
    "sales orders for 28 Dec",
    "How much did we sell? Give the sales total of yesterday",
    "total sales yesterday",
    "show invoice SI-00123",
    "SO/2026/00123 amount",
    "outstanding of the customer Acme",
    "How many purchase orders this month?",
    "trial balance as of 31 March",
    "aaj ka sales kitna hai",
    "What does Business Central say about this vendor?",
    "profit and loss for Q1",
])
def test_a_question_for_the_books_reads_as_one(message: str) -> None:
    assert tier_policy.asks_for_books(message) == "words"


@pytest.mark.parametrize("message", [
    "", None, "hi", "hii", "thanks!", "ok", "Good morning, how are you?",
    "Write a mail to Ravi about the meeting at 5",
    "Summarise my unread mail",
    "What is on my calendar on 15 June?",
    "Take the credit for the launch in your note",
    "Move the task to next week",
    "In order to finish 3 tasks, plan my day",
])
def test_every_other_message_keeps_its_tier(message: str | None) -> None:
    assert tier_policy.asks_for_books(message) == ""


BOOKS = [{"role": "user", "content": ASK}, {"role": "assistant", "content": "It is 10."}]


@pytest.mark.parametrize("message", ["and for 14 June?", "And yesterday?", "what about last month", "same for May"])
def test_a_short_follow_up_of_a_books_question_counts(message: str) -> None:
    assert tier_policy.asks_for_books(message, BOOKS) == "follow_up"
    # The history can hold the message of this turn as its last item.
    assert tier_policy.asks_for_books(
        message, [*BOOKS, {"role": "user", "content": message}]) == "follow_up"


@pytest.mark.parametrize(("message", "history"), [
    ("thanks a lot", BOOKS),
    ("ok good", BOOKS),
    ("and for 14 June?", []),
    ("and for 14 June?", [{"role": "user", "content": "What is on my calendar?"}]),
    ("and for 14 June?", [{"role": "assistant", "content": ASK}]),
    ("and for 14 June?", ["not a dict", {"role": "user", "content": None}]),
])
def test_other_short_messages_do_not_count(message: str, history: list[Any]) -> None:
    assert tier_policy.asks_for_books(message, history) == ""


def test_a_books_turn_never_lowers_a_kind() -> None:
    for kind in tier_policy.KIND_TIERS:
        chosen = tier_policy.choose("tier-balanced", tier_policy.books_kind(kind, "words"))
        assert chosen.tier == "tier-powerful"
        assert tier_policy.books_kind(kind, "") == kind
    assert tier_policy.books_kind("chat", "words") == "analysis"
    assert tier_policy.books_kind("code", "words") == "code"


def test_a_long_message_answers_in_time() -> None:
    import time

    for text in ("a" * 200_000, "p & " * 50_000, "AB-" * 60_000, "sales " * 40_000):
        start = time.monotonic()
        tier_policy.asks_for_books(text, [{"role": "user", "content": text}])
        assert time.monotonic() - start < 2


# ── Rule 3: the flag ─────────────────────────────────────────────────────────


def test_the_flag_ships_off_and_fails_closed(monkeypatch) -> None:
    import acb_common

    assert Settings.model_fields[FLAG.lower()].default == ""
    assert not tier_policy.accounting_tier_on(ORG)
    _on(monkeypatch, " Org-A ,org-b")
    assert tier_policy.accounting_tier_on("ORG-a ") and not tier_policy.accounting_tier_on("org-c")
    _on(monkeypatch, "*")
    assert tier_policy.accounting_tier_on("org-c") and not tier_policy.accounting_tier_on(None)

    def broken() -> Any:
        raise RuntimeError("settings are broken")

    monkeypatch.setattr(acb_common, "get_settings", broken)
    assert not tier_policy.accounting_tier_on("org-c")


def test_only_the_owner_flips_the_flag() -> None:
    from acb_common.env_guard import PLATFORM_ENV_NAMES
    from acb_common.flag_registry import OWNER_ONLY_FLAGS

    assert FLAG in PLATFORM_ENV_NAMES
    assert FLAG.lower() in OWNER_ONLY_FLAGS


# ── The site: a connector and a question ─────────────────────────────────────


def _agent(*kinds: str) -> Any:
    tools = []
    for i, kind in enumerate(kinds):
        tool = type("T", (), {})()
        tool.name = f"s{i}"
        if kind:
            tool.__dict__[_maf_mcp._LINK_KEY] = True
            tool.__dict__[_maf_mcp._CONNECTOR_KIND_KEY] = kind
        tools.append(tool)
    return SimpleNamespace(mcp_tools=tools)


def test_the_site_needs_the_flag_the_connector_and_the_question(monkeypatch) -> None:
    monkeypatch.setattr(executor, "_current_run_org", lambda: ORG)
    ask = {"message": ASK}
    books = _agent("", "business-central")
    assert executor._books_turn(books, ask) == ""  # the flag is off
    _on(monkeypatch)
    assert executor._books_turn(books, ask) == "words"
    assert executor._books_turn(_agent("tally"), ask) == "words"
    assert executor._books_turn(_agent(""), ask) == ""  # a URL server
    assert executor._books_turn(_agent("another"), ask) == ""
    assert executor._books_turn(SimpleNamespace(), ask) == ""
    assert executor._books_turn(books, {"message": "hii"}) == ""
    assert executor._books_turn(books, {"message": "and for 14 June?", "messages": BOOKS}) == "follow_up"
    assert executor._books_turn(books, None) == ""
    # The org comes from the run, never from the payload (R5).
    monkeypatch.setattr(executor, "_current_run_org", lambda: "org-other")
    assert executor._books_turn(books, {**ask, "organization_id": ORG}) == ""


# ── Rule 2: a real run, on the wire ──────────────────────────────────────────


def _run(monkeypatch, message: str, *, flag: bool, parallel: bool) -> tuple[Any, list, list]:
    _flags(monkeypatch, PA)
    monkeypatch.setenv("AI_TURN_KIND_PARALLEL", PA if parallel else "")
    if flag:
        _on(monkeypatch)
    get_settings.cache_clear()
    _wire(monkeypatch, _turn_reply("chat"))
    # The run has no connector program, so the test says which kind is attached.
    real = executor._books_turn
    monkeypatch.setattr(executor, "_books_turn",
                        lambda agent, payload: real(_agent("business-central"), payload))
    model = ScriptedModel([text_turn("done")])
    logs = _tap(monkeypatch)
    events, _ = drive_native(PA, PA_DIR, monkeypatch, model, message=message)
    _ok(events)
    return model, _routes(events), logs


@pytest.mark.usefixtures("_routed", "_a_tenant")
@pytest.mark.parametrize("parallel", [False, True])
class TestARealRun:
    def test_a_books_question_starts_on_powerful_and_stays(self, monkeypatch, parallel) -> None:
        model, routes, logs = _run(monkeypatch, ASK, flag=True, parallel=parallel)
        # One request: the turn did not start a second time on another tier.
        assert [b["model"] for b in model.bodies] == ["tier-powerful"]
        assert [(r["tier"], r["kind"]) for r in routes] == [("tier-powerful", "analysis")]
        lines = [r for r in logs if r.get("event") == "ai_route.books_turn"]
        assert [r["source"] for r in lines] == ["words"]
        assert "40100" not in str(lines)

    def test_a_greeting_and_the_flag_off_keep_the_default(self, monkeypatch, parallel) -> None:
        model, _r, logs = _run(monkeypatch, "hii", flag=True, parallel=parallel)
        assert [b["model"] for b in model.bodies] == ["tier-balanced"]
        assert not [r for r in logs if r.get("event") == "ai_route.books_turn"]

    def test_with_the_flag_off_the_question_keeps_the_default(self, monkeypatch, parallel) -> None:
        model, _r, _l = _run(monkeypatch, ASK, flag=False, parallel=parallel)
        assert [b["model"] for b in model.bodies] == ["tier-balanced"]
