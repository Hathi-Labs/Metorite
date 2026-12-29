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

from tests.unit._maf_mcp_fakes import RegistrySpy, local_mcp_server, row
from tests.unit._native_maf_harness import (
    ScriptedModel,
    _a_tenant,  # noqa: F401 - a fixture, used by name
    drive_native,
    text_turn,
)
from tests.unit.test_mcp_server_instructions import _plain_client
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
    "How much did we sell yesterday?", "How many units have we sold?", "sales yesterday",
    "balance of 40100", "total of 40100 on 15 June", "bank balance today",
    "What is the balance of Acme as on 31 March?", "what was our profit in June?",
    "net profit this year", "top 10 debtors", "who owes us the most money?",
    "stock at 31 March", "sales at 28 Dec", "What is the balance at 31 March?",
    "receivables/payables as of today", "invoices/bills of Acme", "ledger/voucher list.",
    "profit/loss for June", "income/expense this year", "customer 10000", "account 40100 in June",
    "sales by customer", "March sales", "sales this financial year", "sales for the past month",
    "overdue customers", "how much does Acme owe", "aaj ki sales", "is mahine ka sales",
    "Acme se kitna paisa aana hai", "Acme ka udhaar kitna hai", "how much did we spend last month", "What did we earn in June?",
    "Who are our biggest customers?", "did customer 10000 pay?",
    "which customers paid today", "items purchased in June", "bought from Acme in May",
    "paid to Acme in June", "total for last month", "total yesterday", "balance today",
    "sales from April to June", "sales between April and June",
    "total sales yesterday, mail it to me", "how much sales did we do yesterday? email me the number",
    "expenses for travel and holidays this month", "sales to people in Pune last month",
    "payments that need attention this week", "how much did we pay Acme last month",
    "list the orders", "who has not paid us", "what are our costs this month",
    "sales this calendar year",
    "G/L total for account 6110", "g/l 40100", "what is the total of customer 10000",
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
    "Move WS-39 to done", "Summarise the COVID-19 policy", "Tally the votes",
    "schedule the outstanding tasks", "did the customer reply?", "did you check my account",
    "udhar jao", "list customers I should call", "list the parties to the contract",
    "I owe you one", "Order 100 chairs",
    "Draft a mail to the customer about the meeting on 15 June",
    "Remind me to call the vendor at 5 pm", "Order lunch for 5 people",
    "Fix the bug in src/app/page-22", "Read https://example.com/2026/06/15/sales-orders-12",
    "How many tasks total this week?", "total tasks due this week", "my leave balance this year",
    "I bought 2 chairs", "How many open issues are in WS-39?",
    "How many people come to the party?", "Write a mail to Bill about 3 things",
    "Bill is free on 28 Dec", "I paid attention today", "Give me 3 non-profit ideas",
    "party mein kitne log aayenge", "order kitne baje aayega",
    "Give me the total", "It may rain on the balance",
])
def test_every_other_message_keeps_its_tier(message: str | None) -> None:
    assert tier_policy.asks_for_books(message) == ""


BOOKS = [{"role": "user", "content": ASK}, {"role": "assistant", "content": "It is 10."}]


@pytest.mark.parametrize("message", ["and for 14 June?", "And yesterday?", "what about last month", "same for May", "yes",
                                     "read the rest", "are you sure?", "break it down by day",
                                     "show more", "next page", "continue", "details please",
                                     "month wise", "aur kal ka?", "in total?",
                                     "excluding tax", "now for purchase", "which one is highest?"])
def test_a_short_follow_up_of_a_books_question_counts(message: str) -> None:
    assert tier_policy.asks_for_books(message, BOOKS) == "follow_up"
    # The history can hold the message of this turn as its last item.
    assert tier_policy.asks_for_books(
        message, [*BOOKS, {"role": "user", "content": message}]) == "follow_up"


@pytest.mark.parametrize(("message", "history"), [
    ("thanks a lot", BOOKS),
    ("ok good", BOOKS),
    ("call me at 5", BOOKS), ("and send it to Ravi", BOOKS), ("Acme Ltd", BOOKS),
    ("who is on leave today?", BOOKS), ("what is the weather today", BOOKS),
    ("Book a room for 3 people", BOOKS), ("which is the capital of France?", BOOKS),
    ("which one of my colleagues is free?", BOOKS), ("kal milte hain", BOOKS),
    ("details of the trip to Goa", BOOKS),
    ("and for 14 June?", []),
    ("and for 14 June?", [{"role": "user", "content": "What is on my calendar?"}]),
    ("and for 14 June?", [{"role": "assistant", "content": ASK}]),
    ("and for 14 June?", ["not a dict", {"role": "user", "content": None}]),
])
def test_other_short_messages_do_not_count(message: str, history: list[Any]) -> None:
    assert tier_policy.asks_for_books(message, history) == ""


def _talk(*turns: str) -> list[dict[str, str]]:
    """Member and assistant messages in turn, the member first."""
    return [{"role": "assistant" if i % 2 else "user", "content": t} for i, t in enumerate(turns)]


def test_a_chain_of_follow_ups_keeps_the_tier() -> None:
    talk = _talk(ASK, "It is 10.", "and for 14 June?", "It is 9.", "and for 13 June?", "It is 8.")
    assert tier_policy.asks_for_books("and for 12 June?", talk) == "follow_up"
    # Another subject between them ends the chain.
    left = _talk(ASK, "It is 10.", "What is on my calendar?", "Two meetings.")
    assert tier_policy.asks_for_books("and for 14 June?", left) == ""
    # The look back has a bound.
    far = _talk(ASK, "10.", *["and for 14 June?", "9."] * tier_policy.BOOKS_LOOK_BACK)
    assert tier_policy.asks_for_books("and for 12 June?", far) == ""


def test_a_short_reply_to_a_question_of_the_assistant_counts() -> None:
    asked = _talk("Show the outstanding", "Which customer do you mean?")
    assert tier_policy.asks_for_books("Acme Ltd", asked) == "follow_up"
    assert tier_policy.asks_for_books("thanks", asked) == ""
    chain = [*asked, *_talk("Acme Ltd", "It is 10.")]
    assert tier_policy.asks_for_books("and last month?", chain) == "follow_up"


def test_a_books_turn_never_lowers_a_kind() -> None:
    for kind in tier_policy.KIND_TIERS:
        chosen = tier_policy.choose(default="tier-balanced", effort="auto",
                                    kind=tier_policy.books_kind(kind, "words"))
        assert chosen.tier == "tier-powerful"
        assert tier_policy.books_kind(kind, "") == kind
    assert tier_policy.books_kind("chat", "words") == "analysis"
    assert tier_policy.books_kind("code", "words") == "code"


def test_a_long_message_answers_in_time() -> None:
    import time

    for text in ("a" * 200_000, "p & " * 50_000, "AB-" * 60_000, "sales " * 40_000,
                 "a-" * 100_000, "A-" * 100_000, "a/" * 100_000, "1 " * 100_000):
        start = time.monotonic()
        tier_policy.asks_for_books(text)
        # One long word with a digit goes on, so the rule looks back over each message.
        word = "1" + text.replace(" ", "-")
        tier_policy.asks_for_books(word, _talk(*[word] * 60))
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


@pytest.mark.parametrize(("message", "kind"), [(ASK, "analysis"), ("hii", "chat")])
def test_the_parallel_start_begins_on_the_kind_of_the_answer(monkeypatch, message, kind) -> None:
    """Both builders ask the one helper. Else the turn starts on one tier, and the answer
    starts it again on the other."""
    _flags(monkeypatch, PA)
    _on(monkeypatch)
    monkeypatch.setattr(executor, "_current_run_org", lambda: ORG)
    monkeypatch.setattr(executor, "_agent_default_tier", lambda *a, **k: "tier-balanced")
    policy = executor._provisional_tier_policy(
        PA, _agent("business-central"), run_id="r", thread_id=None, think_mode="auto",
        event_payload={"message": message}, config={}, agent_md_model="")
    assert policy.kind == kind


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
def test_the_tier_step_sees_the_server_that_the_run_attached(monkeypatch, parallel) -> None:
    """The order of the run: the tier question comes AFTER the MCP attach. The agent
    is real. Only the kind is set, for a server that a real attach put on it.
    ``test_a_real_link_attach_keeps_the_kind`` proves the kind of a ``link`` row."""
    with local_mcp_server() as srv:
        _flags(monkeypatch, PA)
        monkeypatch.setenv("AI_TURN_KIND_PARALLEL", PA if parallel else "")
        monkeypatch.setenv("MAF_MCP_ORGS", ORG)
        _on(monkeypatch)
        RegistrySpy([row("books", org=ORG, url=srv.url)]).install(monkeypatch)
        _plain_client(monkeypatch)
        _wire(monkeypatch, _turn_reply("chat"))
        monkeypatch.setattr(_maf_mcp, "server_connector_kind", lambda t: "business-central")
        model = ScriptedModel([text_turn("done")])
        events, _ = drive_native(PA, PA_DIR, monkeypatch, model, message=ASK)
    _ok(events)
    assert [b["model"] for b in model.bodies] == ["tier-powerful"]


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
