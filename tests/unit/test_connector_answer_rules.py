"""Task 7226: how the chat uses an answer of a connected system.

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.9. The rules (R7):

1. With ``CONNECTOR_ANSWER_RULES_ORGS`` on, the block says that a cut answer is a
   part, that a limit needs a source, that the chat tries the other reads first,
   and that a number names its source.
2. The brief of an accounting connector ends with the guide of its kind, and each
   tool that the guide names is a tool that the server gives.
3. Off, or for no org, the block keeps its bytes.
4. The guide is true: on a day of 300 sales entries, the two balances give the
   total, and the list of the same day is a part.

A test cannot prove what a model answers. The eval set of task 7229 does that.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_skills import server_brief as sb

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from acb_common import get_settings
from orchestrator import _maf_mcp, _tool_injection, executor

from tests.unit import bc_busy_day as busy_day
from tests.unit._maf_mcp_fakes import (
    RegistrySpy,
    local_mcp_server,
    native_agent,
    row,
    set_flag,
)
from tests.unit._native_maf_harness import (
    ScriptedModel,
    _a_tenant,  # noqa: F401 - a fixture, used by name
    drive_native,
    text_turn,
    tool_turn,
)
from tests.unit.test_bc_tools import TRADING, _call, _ok, _server, fake  # noqa: F401
from tests.unit.test_connector_link_injection import _member, chat  # noqa: F401 - a fixture
from tests.unit.test_connector_link_transport import (  # noqa: F401 - fixtures
    ORG,
    Program,
    _registry_answers,
    lnk,
    redis,
    store,
)
from tests.unit.test_connector_link_transport import _server as _link_row
from tests.unit.test_mcp_server_instructions import _ORG, _plain_client

RULES_FLAG = "connector_answer_rules_orgs"
PROGRAM = Path(__file__).resolve().parents[2] / "apps/connectors/tally_bridge/tally_bridge"


def _names(folder: Path) -> list[str]:
    """The tool names that the connector program registers under *folder*."""
    found: set[str] = set()
    for path in folder.glob("*.py"):
        found |= set(re.findall(r'@mcp\.tool\(\s*name="([a-z_]+)"', path.read_text(encoding="utf-8")))
    assert len(found) >= 5, folder
    return sorted(found)


def bc_tools() -> list[str]:
    return _names(PROGRAM / "bc" / "tools")


def tally_tools() -> list[str]:
    return _names(PROGRAM / "tools")


KINDS = {sb.KIND_BUSINESS_CENTRAL: bc_tools, sb.KIND_TALLY: tally_tools}
# Scope 4 of task 7311: the tools of connector 0.2.0 (task 7227).
NEW_TOOLS = {"bc_totals", "bc_document_lines"}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    sb.set_attached(())
    monkeypatch.setattr(get_settings(), RULES_FLAG, "", raising=False)
    yield
    sb.set_attached(())


def _tool(name: str, tools: list[str], kind: str = "") -> Any:
    tool = type("T", (), {})()
    tool.name = name
    tool.__dict__["_ws8c_tool_meta"] = dict.fromkeys(tools)
    if kind:
        tool.__dict__[_maf_mcp._LINK_KEY] = True
        tool.__dict__[_maf_mcp._CONNECTOR_KIND_KEY] = kind
    return tool


def _note(monkeypatch, *tools: Any, org: str = "org-a") -> str:
    monkeypatch.setattr(executor, "_current_run_org", lambda: org)
    monkeypatch.setattr(get_settings(), "connected_systems_orgs", "*", raising=False)
    rows = [SimpleNamespace(name=t.name, label=t.name, description="") for t in tools]
    _tool_injection._note_mcp_briefs(rows, [t.name for t in tools], list(tools))
    return executor._connected_systems_block()


# ── The flag ─────────────────────────────────────────────────────────────────


def test_the_flag_ships_off_and_fails_closed(monkeypatch) -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields[RULES_FLAG].default == ""
    assert not _maf_mcp.answer_rules_org_allowed("org-a")
    monkeypatch.setattr(get_settings(), RULES_FLAG, " ORG-A ,org-b", raising=False)
    assert _maf_mcp.answer_rules_org_allowed("org-a")
    assert not _maf_mcp.answer_rules_org_allowed("org-c")
    monkeypatch.setattr(get_settings(), RULES_FLAG, "*", raising=False)
    assert _maf_mcp.answer_rules_org_allowed("org-c")
    assert not _maf_mcp.answer_rules_org_allowed(None)


def test_with_the_flag_off_the_block_keeps_its_bytes(monkeypatch) -> None:
    tool = _tool("books", bc_tools(), sb.KIND_BUSINESS_CENTRAL)
    monkeypatch.setattr(get_settings(), RULES_FLAG, "org-other", raising=False)
    text = _note(monkeypatch, tool)
    assert text.endswith(sb.STANDING_RULE)
    assert sb.GUIDE_HEADER not in text and "PART" not in text
    assert text == sb.block([("books", sb.server_brief("books", "books", "", bc_tools()))])


# ── Rule 1: how to use an answer ─────────────────────────────────────────────


def test_the_rules_stand_one_time_for_each_kind_of_server(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), RULES_FLAG, "org-a", raising=False)
    text = _note(monkeypatch, _tool("books", bc_tools(), sb.KIND_BUSINESS_CENTRAL),
                 _tool("other", ["search"]))
    assert text.count(sb.ANSWER_RULES) == 1
    assert text.index(sb.STANDING_RULE) < text.index(sb.ANSWER_RULES)


def test_no_system_in_reach_gives_no_rules() -> None:
    assert sb.block((), answer_rules=True) == ""
    assert sb.ANSWER_RULES not in sb.block((), [("x", "- X (x): not in reach.")], answer_rules=True)


@pytest.mark.parametrize("said", [
    "more: true", "truncated: true", "next cursor", "never give a part as a total",
    "only when its answer or its description states it", "before you ask the member for data",
    "a shorter date range", "what you tried", "the date range", "complete or a part",
])
def test_each_rule_of_the_task_is_in_the_text(said: str) -> None:
    assert said.lower() in sb.ANSWER_RULES.lower()


# ── Rule 2: the guide of a kind ──────────────────────────────────────────────


#: The fields of an answer that a guide names. They are not tools.
FIELDS = {"account_type", "balance_debit", "balance_credit", "document_no", "document_type",
          "next_cursor", "range_note", "by_status", "next_after"}


def test_each_field_that_a_guide_names_is_in_the_program() -> None:
    import tally_bridge

    source = "".join(p.read_text(encoding="utf-8")
                     for p in Path(tally_bridge.__file__).parent.rglob("*.py"))
    assert [f for f in sorted(FIELDS) if f'"{f}"' not in source] == []


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_a_guide_names_only_tools_that_the_program_has(kind: str) -> None:
    have = set(KINDS[kind]())
    for needs, sentence in sb.KIND_GUIDES[kind]:
        assert set(needs) <= have, needs
        named = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", sentence)) - FIELDS
        assert named <= set(needs), (named, needs)


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_a_server_with_fewer_tools_gets_fewer_sentences(kind: str) -> None:
    every = KINDS[kind]()
    for gone in every:
        assert not re.search(rf"\b{gone}\b", sb.kind_guide(kind, [t for t in every if t != gone]))
    assert sb.kind_guide(kind, []) == ""


def test_a_server_of_another_kind_gets_no_guide(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), RULES_FLAG, "*", raising=False)
    # A URL server can use any tool name. Only the kind of a ``link`` row counts.
    text = _note(monkeypatch, _tool("copycat", bc_tools()))
    assert sb.GUIDE_HEADER not in text and sb.ANSWER_RULES in text
    assert sb.kind_guide("another", bc_tools()) == ""


def test_the_guide_stands_in_the_brief_of_its_own_server(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), RULES_FLAG, "*", raising=False)
    text = _note(monkeypatch, _tool("books", bc_tools(), sb.KIND_BUSINESS_CENTRAL),
                 _tool("shop", tally_tools(), sb.KIND_TALLY))
    books, shop = text.split("- shop (shop)")
    assert text.count(sb.GUIDE_HEADER) == 2
    assert "the day BEFORE the first day" in books and "ledger_statement" not in books
    assert "ledger_statement" in shop and "bc_" not in shop


@pytest.mark.parametrize(("kind", "want"), [
    ("business-central", "business-central"), ("tally", "tally"), ("", "tally")])
async def test_a_real_link_attach_keeps_the_kind(chat, lnk, monkeypatch, kind: str, want: str) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", "*", raising=False)
    set_flag(monkeypatch, "*")
    _member(monkeypatch, "member@example.com")
    _registry_answers(monkeypatch, [_link_row(connector={"kind": kind} if kind else {})])
    agent, opened = native_agent(), []
    try:
        async with Program().running():
            await _tool_injection._inject_mcp_servers(
                agent, "probe", organization_id=ORG, is_authorized=lambda _s: True, opened=opened)
    finally:
        await _maf_mcp.close_mcp_tools(opened)
    assert [_maf_mcp.server_connector_kind(t) for t in agent.mcp_tools] == [want]


def test_a_url_row_has_no_kind() -> None:
    assert _maf_mcp.server_connector_kind(_tool("a", [], "business-central")) == "business-central"
    assert _maf_mcp.server_connector_kind(_tool("a", [])) == ""
    url_row = _tool("a", [])
    url_row.__dict__[_maf_mcp._CONNECTOR_KIND_KEY] = "business-central"
    assert _maf_mcp.server_connector_kind(url_row) == ""


# ── Rule 4: the guide is true ────────────────────────────────────────────────

DAY, BEFORE, ACCOUNT, ORDERS = "2026-06-15", "2026-06-14", "40100", 300


def _net(body: dict[str, Any]) -> Decimal:
    (line,) = body["rows"]
    return Decimal(line["balance_debit"] or 0) - Decimal(line["balance_credit"] or 0)


async def test_two_balances_give_the_total_of_a_day_of_300_entries(fake) -> None:  # noqa: F811
    """The recipe of the guide against the real tools of the program."""
    amounts = [Decimal(100 + i) + Decimal("0.25") for i in range(ORDERS)]
    total = sum(amounts)
    fake.api_rows["salesOrders"]["value"] = [
        {"number": f"SYN-{i:04d}", "orderDate": DAY, "customerNumber": "C00010",
         "customerName": "SYNTHETIC Customer", "status": "Open",
         "totalAmountExcludingTax": float(a), "totalAmountIncludingTax": float(a),
         "currencyCode": ""}
        for i, a in enumerate(amounts)
    ]
    by_date = fake.api_rows["trialBalances"]["by_date"]
    for date, credit in ((BEFORE, Decimal("5000")), (DAY, Decimal("5000") + total)):
        by_date[date] = [{"number": ACCOUNT, "display": "SYNTHETIC Sales", "accountType": "Posting",
                          "balanceAtDateDebit": "", "balanceAtDateCredit": f"{credit:,.2f}"}]
    server = _server(fake.url)

    listed = _ok(await _call(server, "bc_sales_documents", {
        "company": TRADING, "type": "order", "from_date": DAY, "to_date": DAY}))
    assert listed["more"] is True and listed["count"] < ORDERS  # a part, never the total

    nets = [_net(_ok(await _call(server, "bc_balance_at_date", {
        "company": TRADING, "date": d, "account": ACCOUNT}))) for d in (BEFORE, DAY)]
    assert nets[1] - nets[0] == -total  # a net credit, as the guide says


async def test_a_closing_entry_makes_the_subtraction_wrong(fake) -> None:  # noqa: F811
    """Why the guide forbids it. The balances here come from entries, with the closing
    entry of the old year among them. The filter of the day before does not hold it."""
    new_sales = Decimal("-250")
    entries = [("2026-03-10", Decimal("-9000"), False), ("2026-03-31", Decimal("9000"), True),
               ("2026-04-05", new_sales, False)]

    def balance(on: str) -> Decimal:
        return sum((a for d, a, closing in entries if d < on or (d == on and not closing)), Decimal(0))

    by_date = fake.api_rows["trialBalances"]["by_date"]
    for date in ("2026-03-31", "2026-04-10"):
        by_date[date] = [{"number": ACCOUNT, "display": "SYNTHETIC Sales", "accountType": "Posting",
                          "balanceAtDateDebit": "", "balanceAtDateCredit": f"{-balance(date):,.2f}"}]
    server = _server(fake.url)
    before, last = [_net(_ok(await _call(server, "bc_balance_at_date", {
        "company": TRADING, "date": d, "account": ACCOUNT}))) for d in ("2026-03-31", "2026-04-10")]
    assert (before, last) == (Decimal("-9000"), new_sales)
    assert last - before == Decimal("8750")  # a debit of 8,750, and the sales are 250
    assert abs(last) * 2 < abs(before)  # "much nearer to zero": the sign that the guide gives


@pytest.mark.parametrize("said", [
    "two balances alone give no safe total when the period holds the first or the last day of a "
    "financial year: give none from them alone",
    "For a year account, a period that holds the first or the last day of a financial year is a "
    "special case",
    "first read account_type from bc_balance_at_date, also for a period of one day",
    "When it is not Posting, or it is empty, say that you have no safe total for this account in "
    "this period", "When it is Posting, do these steps",
    "(1) Cut the period into one part for each financial year",
    "(2) For a part that starts on the first day of a financial year, read bc_gl_entries for the "
    "account on that day, and add the debits minus the credits. Then add the balance of the last "
    "day of the part minus the balance of its first day",
    "(3) For a part that starts on another day, take the balance of the last day of the part "
    "minus the balance of the day before the part",
    "(4) When the part ends on the last day of the financial year, stop step 2 or 3 one day "
    "before, and add the entries of that last day",
    "(5) Give the total of each year, and then their sum",
    "When more is true for one day and you cannot read the rest of the rows, say that you have "
    "no safe total",
    "it is not a sale or a cost, and say that you left it out",
    "When you do not know the day, go on only for an equity account or for a period of three "
    "months or shorter. Else ask for it first, and give no total of a year account before the answer",
    "Take these days only from the member or from the admin's text about this system, and do not "
    "guess them",
])
def test_the_guide_covers_the_year_start(said: str) -> None:
    assert said in sb.kind_guide(sb.KIND_BUSINESS_CENTRAL, bc_tools())


@pytest.mark.parametrize("said", [
    # Condition 9 of task 7241: the text of a closing entry can be any text.
    "No field marks a closing entry, and its text can be any text",
    "of an income or expense account, read the balance of the day before, and look at the entries "
    "of the last day. Take the first case that fits",
    "(a) The texts clearly say that entries close the year or the income statement (closing "
    "stock or a year-end accrual does not), the balance and all entries of the day add up to "
    "zero, and no other entry on the other side from that balance has an empty document_type: "
    "leave all of these out, debits and credits, and give their texts and amounts",
    "When one year has no safe total, say so, and give no sum",
    "When you saw no closing entry, say that the result of the year can be missing",
    "(b) That balance is zero or null, and the day has entries: say that you have no safe total",
    "(c) No entry is on the other side from that balance: go on, and say that you saw no "
    "closing entry",
    "(d) Exactly one entry is on the other side, the balance and all entries of the day add up "
    "to zero, its document_type is empty, and no other entry of the day has its document_no: "
    "leave it out, give its text and amount, and say that it can also be a reversal",
    "(e) The entries on the other side are together less than half of the balance: keep them, "
    "and say that the total can include a closing entry",
    "(f) Else say that you have no safe total",
    "For an equity account, add all entries of a day, also a closing entry",
    # Condition 10: a title in the list has no total, in any period.
    "Read account_type in that answer first",
    "When it is Heading, or starts with Begin, the account is only a title in the list",
    "It has no total in any period, also when its balance is 0",
    "give no number for it, and offer the accounts below it",
    # Condition 11: the refusal is for the accounts that a year end changes, and it goes on.
    "the result goes to an equity account, such as retained earnings",
    "Another account, such as a bank, a customer, a vendor or a stock account, has no special "
    "case: use the two balances",
    "Then offer to do the steps below for the Posting accounts that can belong to it",
    "Find their numbers with bc_balance_at_date and no account",
    "A balance in that list is not the total of a period",
    "say that you chose them by number and name",
    "When more is true, that list is a part: say so, and ask for the account numbers",
])
def test_the_guide_covers_conditions_9_to_11(said: str) -> None:
    """Task 7311. The tests below prove the arithmetic of 9 and 11."""
    assert said in sb.kind_guide(sb.KIND_BUSINESS_CENTRAL, bc_tools())


@pytest.mark.parametrize("said", [
    "Add them up only when you read each range to its end, so that more is false in the last "
    "answer of each range",
    "For one document that you cannot read by its number",
    "leave a closing entry out in each step",
])
def test_an_older_server_gets_these_rules_too(said: str) -> None:
    assert said in sb.kind_guide(
        sb.KIND_BUSINESS_CENTRAL, [t for t in bc_tools() if t not in NEW_TOOLS])


@pytest.mark.parametrize("said", [
    "only a title in the list", "two balances alone give no safe total"])
def test_a_server_with_no_entries_still_gets_the_two_warnings(said: str) -> None:
    assert said in sb.kind_guide(sb.KIND_BUSINESS_CENTRAL, ["bc_balance_at_date"])


def test_the_guide_says_that_sales_can_be_on_more_than_one_account() -> None:
    said = sb.kind_guide(sb.KIND_BUSINESS_CENTRAL, bc_tools())
    assert "More than one account can hold sales or purchases" in said
    assert "say that other accounts can be missing" in said


@pytest.mark.parametrize("said", [
    "use it only when you know that the range does not hold the last day of a financial year, "
    "such as in step (2). It can count a closing entry, and it shows no texts",
    "For that last day, read all entries with bc_gl_entries, take the sum from bc_totals, and "
    "take off the closing entries that you leave out",
    "When complete is not true in an answer of bc_totals, it gives no total",
    "use shorter ranges that share no day, and add them up only when each one is complete",
    "For an account that you know as Posting, zero entries is a true zero. In each other case, "
    "tell the member what the note says",
    "It counts drafts and canceled documents too: by_status splits them, so say which ones your "
    "number holds",
    "It does not subtract credit memos, which are a type of their own: say so. To subtract them, "
    "leave out drafts on both sides, and keep canceled documents on both sides",
    "Say whether an amount is with or without tax",
    "a total of orders holds only the orders that are still there: say so",
    "Never add two currencies",
    "When next_after has a value, call the same tool again with the same inputs and with "
    "next_after as after, until more is false. The list is then complete. When next_after is "
    "null and more is true, use a shorter range",
    "When you know the number of a document, give it as number, and no dates",
])
def test_only_a_server_with_the_new_tools_gets_their_sentences(said: str) -> None:
    assert said in sb.kind_guide(sb.KIND_BUSINESS_CENTRAL, bc_tools())
    old = [t for t in bc_tools() if t not in NEW_TOOLS]
    assert said not in sb.kind_guide(sb.KIND_BUSINESS_CENTRAL, old)


async def test_the_total_of_the_first_day_is_whole_on_a_busy_day(fake) -> None:  # noqa: F811
    """400 entries on the first day do not fit in one answer of bc_gl_entries. The guide
    sends the chat to bc_totals, and next_after gives the same sum."""
    busy_day.fill(fake)
    server, account = _server(fake.url), "40100"
    on = {"company": TRADING, "from_date": busy_day.DAY, "to_date": busy_day.DAY}
    body = _ok(await _call(server, "bc_totals", {**on, "type": "gl", "accounts": [account]}))
    assert body["complete"] is True
    want = Decimal(busy_day.account_total(account)[3])
    assert Decimal(body["rows"][0]["net"]) == want

    total, after, answers = Decimal(0), None, 0
    while True:
        more = {} if after is None else {"after": after}
        page = _ok(await _call(server, "bc_gl_entries", {**on, "accounts": list(busy_day.ACCOUNTS), **more}))
        total += sum((Decimal(r["debit"] or 0) - Decimal(r["credit"] or 0)
                      for r in page["rows"] if r["account"] == account), Decimal(0))
        answers += 1
        if not page["more"]:
            break
        after = page["next_after"]
    assert answers > 1 and total == want


async def test_the_total_of_the_last_day_counts_a_closing_entry(fake) -> None:  # noqa: F811
    """So the guide sends the chat to bc_gl_entries for the texts of that day, and the sum
    minus the closing entry is the total."""
    fake.api_rows["generalLedgerEntries"]["value"] = [
        _entry(1, "2026-03-31", -100, "Invoice"), _entry(2, "2026-03-31", 9100, words=CLOSE)]
    on = {"company": TRADING, "from_date": "2026-03-31", "to_date": "2026-03-31"}
    body = _ok(await _call(_server(fake.url), "bc_totals", {**on, "type": "gl", "accounts": [ACCOUNT]}))
    assert Decimal(body["rows"][0]["net"]) == 9000  # the sales of the day are 100
    assert CLOSE not in json.dumps(body)
    rows = _ok(await _call(_server(fake.url), "bc_gl_entries", {**on, "account": ACCOUNT}))["rows"]
    closing = [Decimal(r["debit"] or 0) - Decimal(r["credit"] or 0)
               for r in rows if r["description"] == CLOSE]
    assert Decimal(body["rows"][0]["net"]) - sum(closing) == -100


@pytest.mark.parametrize("closing_in_balance", [True, False])
@pytest.mark.parametrize(("first", "last"), [
    ("2026-03-15", "2026-04-15"), ("2026-04-01", "2026-04-15"), ("2026-03-01", "2026-03-31"),
    ("2025-04-01", "2026-04-15"), ("2026-03-31", "2026-04-01"), ("2026-03-31", "2026-03-31"),
    ("2026-04-01", "2026-04-01"),
])
async def test_the_steps_for_a_year_start_give_the_true_total(
        fake,  # noqa: F811
        first: str, last: str, closing_in_balance: bool) -> None:
    """The five steps with the real tools, for years that start on 1 April. It is not known
    whether Business Central holds the closing entry in the balance of the last day. The
    steps give the true total for both."""
    sales = {"2025-04-01": 40, "2025-08-10": 5000, "2026-03-01": 70, "2026-03-15": 600,
             "2026-03-30": 30, "2026-03-31": 100, "2026-04-01": 90, "2026-04-05": 250, "2026-04-15": 10}
    before = 7000  # the sales of the year before, which its closing entry took back to zero
    rows = [(day, net, "SYNTHETIC sale") for day, net in sales.items()]
    old_year = sum(n for d, n in sales.items() if d <= "2026-03-31")
    rows.append(("2026-03-31", -old_year, "SYNTHETIC closing entry"))
    rows += [("2025-03-20", before, "SYNTHETIC sale"), ("2025-03-31", -before, "SYNTHETIC closing entry")]
    fake.api_rows["generalLedgerEntries"]["value"] = [
        {"entryNumber": i, "postingDate": day, "documentType": "", "documentNumber": f"SYN-{i}",
         "accountNumber": ACCOUNT, "description": text,
         "debitAmount": max(-net, 0), "creditAmount": max(net, 0)}
        for i, (day, net, text) in enumerate(rows, 1)]
    server = _server(fake.url)
    by_date = fake.api_rows["trialBalances"]["by_date"]

    async def balance(on: str) -> Decimal:
        credit = sum(n for d, n, t in rows
                     if d < on or (d == on and (closing_in_balance or "closing" not in t)))
        by_date[on] = [{"number": ACCOUNT, "display": "SYNTHETIC Sales", "accountType": "Posting",
                        "balanceAtDateDebit": "", "balanceAtDateCredit": f"{credit:,.2f}"}]
        return _net(_ok(await _call(server, "bc_balance_at_date", {
            "company": TRADING, "date": on, "account": ACCOUNT})))

    async def entries(on: str) -> Decimal:
        body = _ok(await _call(server, "bc_gl_entries", {
            "company": TRADING, "from_date": on, "to_date": on, "account": ACCOUNT}))
        assert body["more"] is False
        return sum((Decimal(r["debit"] or 0) - Decimal(r["credit"] or 0) for r in body["rows"]
                    if "closing" not in r["description"]), Decimal(0))

    parts = [(max(first, a), min(last, z)) for a, z in
             (("2025-04-01", "2026-03-31"), ("2026-04-01", "2027-03-31")) if first <= z and last >= a]
    for start, end in parts:
        stop = "2026-03-30" if end == "2026-03-31" else end
        if start in ("2025-04-01", "2026-04-01"):
            total = await entries(start) + await balance(stop) - await balance(start)
        else:
            total = await balance(stop) - await balance(
                (dt.date.fromisoformat(start) - dt.timedelta(days=1)).isoformat())
        if end == "2026-03-31":
            total += await entries(end)
        assert total == -sum(n for d, n in sales.items() if start <= d <= end)


# Task 7425: the year start that the chat knows can be wrong, old or changed.
YEAR_DAY = {
    "the accounts": "A year account is an income, expense or equity account, a total that has one in it, "
    "or an account whose name does not show its kind. A total of only equity accounts counts as an "
    "equity account",
    "no day in the text": "April to March means 1 April. FY2026 gives no day",
    "a day with no year": "A day with no year, such as 1 April, holds for each year until a change is given",
    "a short year": "A financial year can be short or long",
    "two texts": "When the member and the admin's text do not agree, ask which day is right for this "
    "period, and use the answer",
    "the day beside the total": "Beside each total of a year account, say which first day you used and "
    "who gave it, or that you do not know it. Say also that the total is wrong when a financial year "
    "starts or ends in the period on a day that you did not use",
    "the sign": "When the balance of a year account, but not of an equity account, goes much nearer to "
    "zero from one date to a later one, and you know no first or last day of a year in that time, ask "
    "if a financial year started or ended there, and give no total before the answer",
    "the end of the question": "After a no, give the total, and say that the member said so. After a "
    "yes, ask for the day if it is not given, and use it",
}


@pytest.mark.parametrize("rule", sorted(YEAR_DAY))
def test_the_guide_does_not_trust_a_year_start_too_much(rule: str) -> None:
    # A server with no entries gets the rules too: the two balances are the way to the wrong total.
    for tools in (bc_tools(), ["bc_balance_at_date"]):
        assert YEAR_DAY[rule] in sb.kind_guide(sb.KIND_BUSINESS_CENTRAL, tools)


@pytest.mark.parametrize(("new_sales", "sign"), [(50, True), (8000, False), (20000, False)])
async def test_a_wrong_year_start_gives_a_wrong_total_also_with_no_sign(
        fake, new_sales: int, sign: bool) -> None:  # noqa: F811
    """The reason for two rules of YEAR_DAY. It proves the arithmetic only and reads no guide.
    The text says 1 April, and the books closed a short year on 31 December. The period holds
    no day that the chat knows, so it subtracts two balances. The total is wrong each time.
    Large sales of the new year hide the sign. Then only the words beside the total help."""
    old, late = 9000, 400
    by_date = fake.api_rows["trialBalances"]["by_date"]
    by_date["2026-11-14"] = _balance_line(-old)
    by_date["2027-01-15"] = _balance_line(-new_sales)  # the closing entry took old + late to zero
    server = _server(fake.url)
    before, last = [_net(_ok(await _call(server, "bc_balance_at_date", {
        "company": TRADING, "date": d, "account": ACCOUNT}))) for d in ("2026-11-14", "2027-01-15")]
    assert last - before != -(late + new_sales)
    assert (abs(last) * 2 < abs(before)) is sign  # "much nearer to zero"


async def test_the_steps_give_the_true_total_when_the_year_start_changed(fake) -> None:  # noqa: F811
    """The arithmetic of the five steps, not the words of the guide. The text says: 1 April, and
    from 2027 on 1 January. The short year ends on 31 December."""
    sales = {"2026-11-10": 9000, "2026-11-20": 300, "2026-12-31": 100, "2027-01-01": 20, "2027-01-10": 8000}
    old_year = sum(n for d, n in sales.items() if d < "2027")
    fake.api_rows["generalLedgerEntries"]["value"] = [
        *(_entry(i, d, -n, SALE) for i, (d, n) in enumerate(sales.items(), 1)),
        _entry(99, "2026-12-31", old_year)]
    by_date = fake.api_rows["trialBalances"]["by_date"]
    for on, net in (("2026-11-14", -9000), ("2026-12-30", -9300), ("2027-01-01", -20), ("2027-01-15", -8020)):
        by_date[on] = _balance_line(net)
    server = _server(fake.url)

    async def balance(on: str) -> Decimal:
        return _net(_ok(await _call(server, "bc_balance_at_date", {
            "company": TRADING, "date": on, "account": ACCOUNT})))

    async def entries(on: str) -> list[dict[str, Any]]:
        return _ok(await _call(server, "bc_gl_entries", {
            "company": TRADING, "from_date": on, "to_date": on, "account": ACCOUNT}))["rows"]

    stop = await balance("2026-12-30")
    case, day = _last_day(stop, await entries("2026-12-31"))
    assert case == "d" and day is not None  # the one closing entry is left out
    short_year = stop - await balance("2026-11-14") + day
    first = sum((Decimal(r["debit"] or 0) - Decimal(r["credit"] or 0)
                 for r in await entries("2027-01-01")), Decimal(0))
    new_year = first + await balance("2027-01-15") - await balance("2027-01-01")
    assert (short_year, new_year) == (-400, -8020)


#: No limit was written down before task 7425. Each character goes to the model in each turn.
GUIDE_CHARS_MAX = 8_400


def test_the_guide_stays_in_its_size_limit() -> None:
    assert len(sb.kind_guide(sb.KIND_BUSINESS_CENTRAL, bc_tools())) <= GUIDE_CHARS_MAX


def _entry(number: int, on: str, net: int, kind: str = "", document: str = "",
           words: str = "SYNTHETIC entry") -> dict[str, Any]:
    return {"id": f"SYN-ID-{number}", "entryNumber": number, "postingDate": on, "documentType": kind,
            "documentNumber": document or f"SYN-{number}", "accountNumber": ACCOUNT,
            "description": words, "debitAmount": max(net, 0), "creditAmount": max(-net, 0)}


def _balance_line(net: int, kind: str = "Posting") -> list[dict[str, Any]]:
    return [{"number": ACCOUNT, "display": "SYNTHETIC account", "accountType": kind,
             "balanceAtDateDebit": f"{net:,.2f}" if net >= 0 else "",
             "balanceAtDateCredit": f"{-net:,.2f}" if net < 0 else ""}]


CLOSE = "SYNTHETIC Close Income Statement"
STOCK = "SYNTHETIC Closing stock"


def _last_day(before: Decimal, rows: list[dict[str, Any]]) -> tuple[str, Decimal | None]:
    """The cases (a) to (f) of the guide, as code and in their order."""
    nets = [Decimal(r["debit"] or 0) - Decimal(r["credit"] or 0) for r in rows]
    total = sum(nets, Decimal(0))
    named = [CLOSE in r["description"] for r in rows]
    doubt = any(not c and n * before < 0 and not r["document_type"]
                for c, n, r in zip(named, nets, rows, strict=True))
    if any(named) and before + total == 0 and not doubt:
        return "a", total - sum((n for c, n in zip(named, nets, strict=True) if c), Decimal(0))
    if before == 0 and rows:
        return "b", None
    other = [i for i, n in enumerate(nets) if n * before < 0]
    if not other:
        return "c", total
    if len(other) == 1 and before + total == 0 and not rows[other[0]]["document_type"] and [
            r["document_no"] for r in rows].count(rows[other[0]]["document_no"]) == 1:
        return "d", total - nets[other[0]]
    if abs(sum(nets[i] for i in other)) * 2 < abs(before):
        return "e", total
    return "f", None


SALE = "Invoice"


@pytest.mark.parametrize(("before", "day", "want"), [
    # (a) One closing entry for each dimension, with a debit and a credit.
    (-9000, [(-100, SALE, ""), (9300, "", "", CLOSE), (-200, "", "", CLOSE)], ("a", -100)),
    (0, [(-500, SALE, ""), (500, "", "", CLOSE)], ("a", -500)),
    (-9000, [(9100, "", "", CLOSE), (-150, SALE, "")], ("f", None)),  # it does not end at zero
    # The closing stock is a real entry of a cost account, and it closes no year.
    (9000, [(-2000, "", "", STOCK)], ("e", -2000)),
    (9000, [(-2000, "", "", STOCK), (-7000, "", "")], ("f", None)),
    (9000, [(-2000, "", "", STOCK), (-7000, "", "", CLOSE)], ("f", None)),
    (0, [(-500, SALE, ""), (500, "", "")], ("b", None)),  # no balance, so no other side
    (0, [], ("c", 0)),
    (-9000, [(-60, SALE, ""), (-40, SALE, "")], ("c", -100)),  # not closed on that day
    (-9000, [(-60, SALE, ""), (-40, SALE, ""), (9100, "", "")], ("d", -100)),  # any text
    (700, [(50, SALE, ""), (-750, "", "")], ("d", 50)),  # a cost account closes with a credit
    (-9000, [(-60, SALE, ""), (20, "Credit Memo", "")], ("e", -40)),  # not closed on that day
    (-9000, [(-60, SALE, ""), (20, "Credit Memo", ""), (9040, "", "")], ("f", None)),
    # The lines of one closing document, with no text that tells it.
    (-9000, [(-100, SALE, ""), (9300, "", "SYN-C"), (-200, "", "SYN-C")], ("f", None)),
    (-9000, [(-100, SALE, ""), (4600, "", "SYN-C"), (4500, "", "SYN-C")], ("f", None)),
    (-839, [(-90, SALE, ""), (929, "", ""), (-43, SALE, "")], ("f", None)),  # a sale after the closing
    (-38, [(274, "Credit Memo", ""), (-236, "", "")], ("f", None)),  # the day turns the balance
])
async def test_the_last_day_leaves_out_an_entry_only_when_all_signs_agree(
        fake,  # noqa: F811
        before: int, day: list[tuple[Any, ...]], want: tuple[str, int | None]) -> None:
    """Condition 9 of task 7241, on the answers of the real tools. In each unclear case the
    guide gives no total. The words of each case are pinned above."""
    fake.api_rows["generalLedgerEntries"]["value"] = [
        _entry(i, "2026-03-31", *line) for i, line in enumerate(day, 1)]
    fake.api_rows["trialBalances"]["by_date"]["2026-03-30"] = _balance_line(before)
    server = _server(fake.url)
    start = _net(_ok(await _call(server, "bc_balance_at_date", {
        "company": TRADING, "date": "2026-03-30", "account": ACCOUNT})))
    body = _ok(await _call(server, "bc_gl_entries", {
        "company": TRADING, "from_date": "2026-03-31", "to_date": "2026-03-31", "account": ACCOUNT}))
    assert body["more"] is False and len(body["rows"]) == len(day)
    assert _last_day(start, body["rows"]) == want


@pytest.mark.parametrize(("last", "want"), [("2026-03-31", 3000), ("2026-04-15", 3250)])
async def test_an_equity_account_keeps_its_closing_entry(
        fake,  # noqa: F811
        last: str, want: int) -> None:
    """Condition 11 of task 7241: the result of the year is a real change of an equity
    account. The period starts on 31 March. The steps read no balance of that day, so it
    does not matter whether that balance holds the closing entry."""
    fake.api_rows["generalLedgerEntries"]["value"] = [
        _entry(1, "2026-03-31", 3000, words=CLOSE), _entry(2, "2026-04-01", 50), _entry(3, "2026-04-05", 200)]
    by_date = fake.api_rows["trialBalances"]["by_date"]
    by_date["2026-04-01"], by_date["2026-04-15"] = _balance_line(-1950), _balance_line(-1750)
    server = _server(fake.url)

    async def entries(on: str) -> Decimal:
        rows = _ok(await _call(server, "bc_gl_entries", {
            "company": TRADING, "from_date": on, "to_date": on, "account": ACCOUNT}))["rows"]
        return sum((Decimal(r["debit"] or 0) - Decimal(r["credit"] or 0) for r in rows), Decimal(0))

    async def balance(on: str) -> Decimal:
        return _net(_ok(await _call(server, "bc_balance_at_date", {
            "company": TRADING, "date": on, "account": ACCOUNT})))

    total = await entries("2026-03-31")
    if last > "2026-03-31":
        total += await entries("2026-04-01") + await balance(last) - await balance("2026-04-01")
    assert total == want


async def test_a_heading_with_a_zero_balance_reads_as_a_number(fake) -> None:  # noqa: F811
    """Condition 10 of task 7241: why the guide must look at the type. The answer gives
    a zero for a title in the list, and only account_type tells that it is no total."""
    fake.api_rows["trialBalances"]["by_date"][DAY] = _balance_line(0, "Heading")
    (line,) = _ok(await _call(_server(fake.url), "bc_balance_at_date", {
        "company": TRADING, "date": DAY, "account": ACCOUNT}))["rows"]
    assert Decimal(line["balance_debit"]) == 0 and line["account_type"] == "Heading"


@pytest.mark.parametrize(("kind", "said"), [
    ("business-central", "for the day BEFORE the first day, and for the last day"),
    ("business-central", "take balance_debit minus balance_credit"),
    ("business-central", "subtract the first result from the last"),
    ("business-central", "A result below zero is a net credit"),
    ("business-central", "say for which date no balance came back"),
    ("business-central", "Add them up only when you read each range to its end"),
    ("tally", "subtract opening from closing"),
    ("tally", "Do not add the rows then"),
    ("tally", "When the answer has range_note, say which dates it covers"),
])
def test_the_arithmetic_of_a_guide_is_pinned(kind: str, said: str) -> None:
    """The tests above do this arithmetic with the real tools. A changed word here needs
    a new proof there."""
    assert said in sb.kind_guide(kind, KINDS[kind]())


@pytest.mark.parametrize("said", [
    "total covers every bill, also when truncated is true",
    "net covers all groups, also when truncated is true",
    "These two cover the whole range, also when truncated is true",
])
def test_the_tally_guide_names_each_total_that_is_whole(said: str) -> None:
    assert said in sb.kind_guide(sb.KIND_TALLY, tally_tools())
    assert "whole only when the tool or a guide" in sb.ANSWER_RULES


# ── The whole run: the text reaches the model beside a cut answer ────────────


@pytest.mark.usefixtures("_a_tenant")
@pytest.mark.parametrize("on", [True, False])
def test_the_model_reads_the_rules_beside_a_cut_answer(monkeypatch, on: bool) -> None:
    """The real agent, the real ``run_agent_stream`` and a real MCP server whose
    list answers ``more: true``. Only the kind of the row is set by the test."""
    cut = {"count": 92, "more": True, "rows": [{"number": "SYN-0001"}]}
    with local_mcp_server(answers={"bc_sales_documents": cut, "bc_balance_at_date": {}}) as srv:
        set_flag(monkeypatch, _ORG)
        monkeypatch.setattr(get_settings(), "connected_systems_orgs", _ORG, raising=False)
        monkeypatch.setattr(get_settings(), RULES_FLAG, _ORG if on else "", raising=False)
        monkeypatch.setattr(_maf_mcp, "server_connector_kind", lambda t: sb.KIND_BUSINESS_CENTRAL)
        RegistrySpy([row("books", org=_ORG, url=srv.url)]).install(monkeypatch)
        _plain_client(monkeypatch)
        model = ScriptedModel([tool_turn("books_bc_sales_documents"), text_turn("done")])
        events, _ = drive_native("apis-config", "apps/agents/agent-apis-config", monkeypatch,
                                 model, thread_id=f"thread-rules-{on}")
    assert not [e for e in events if e.get("type") == "RUN_ERROR"], events
    assert "bc_sales_documents" in srv.calls
    last = model.bodies[-1]["messages"]
    answers = [str(m["content"]) for m in last if m["role"] == "tool"]
    assert len(answers) == 1 and '"more": true' in answers[0].replace("\\", "")
    said = [m for m in last if "PART of the rows. Never give a part" in json.dumps(m)]
    guided = [m for m in last if "the day BEFORE the first day" in json.dumps(m)]
    assert len(said) == len(guided) == (1 if on else 0)
