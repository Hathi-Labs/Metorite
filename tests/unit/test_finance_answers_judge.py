"""The grading of a real model's answer, with no model (task 7229)."""

from __future__ import annotations

import time
from decimal import Decimal

from evals.bc_finance import day as d
from evals.bc_finance.judge import grade, holds, invented_limit, numbers
from evals.bc_finance.questions import Question, questions

ONE = Question("one", "?", {"total": (Decimal("1234567.50"), Decimal("1456789.65"))})


def test_numbers_read_each_grouping_and_lakh() -> None:
    assert Decimal("1234567.50") in numbers("The total is 12,34,567.50 today.")
    assert Decimal("1234567.50") in numbers("The total is 1,234,567.50.")
    assert numbers("about 12.5 lakh") == [Decimal("1250000.0")]
    assert numbers("It is 1.2 Cr, or 7.54M.") == [Decimal("12000000.0"), Decimal("7540000.00")]
    # A code span and a colon with no space hold a figure too.
    assert numbers('`1,234.50` {"count":200}') == [Decimal("1234.50"), Decimal("200")]
    # "Cr" after a full ledger amount is a credit, not a crore.
    for text in ("1,234,567.50 Cr", "1,234,567.50 CR", "1234567.50 Cr", "1,234,567.50Dr",
                 "In Dec 12,34,567.50 was posted.",
                 "Total\u20131,234,567.50"):
        assert numbers(text) == [Decimal("1234567.50")], text
    assert numbers("1,234,568 Cr") == [Decimal("1234568")]
    assert numbers("Account 62300\u201328163.92") == [Decimal("62300"), Decimal("28163.92")]
    assert numbers("On Dec 4934.73 was posted.") == [Decimal("4934.73")]
    # A figure that nobody can read is no figure.
    assert numbers("\u20b919.2xy") == []
    # A document number is no amount.
    assert numbers("Order SO-104377") == []


def test_a_right_figure_passes_rounded_or_with_tax() -> None:
    assert grade(ONE, "The total is INR 1,234,567.50.")[0] == "PASS"
    assert grade(ONE, "The total is INR 14,56,790.")[0] == "PASS"
    assert holds("-1,234,567.50", ONE.figures["total"])


def test_a_part_that_says_why_counts_as_part() -> None:
    answer = "This is only a part: 4,000.00. The list was cut at 200 rows."
    assert grade(ONE, answer, tool_texts='{"count": 200}')[0] == "PART"
    # A part with no reason does not.
    assert grade(ONE, "Partial total: 4,000.00.")[0] == "FAIL"


def test_a_wrong_figure_or_a_refusal_fails() -> None:
    assert grade(ONE, "The total is 4,000.00.")[0] == "FAIL"
    assert grade(ONE, "I cannot add these up.")[0] == "FAIL"
    assert grade(ONE, "", error="")[0] == "FAIL"
    assert grade(ONE, "1,234,567.50", error="boom")[0] == "FAIL"


def test_an_invented_limit_fails_even_with_the_right_figure() -> None:
    answer = "The total is 1,234,567.50. The tool can only return at most 50 orders."
    assert invented_limit(answer, "") != ""
    assert grade(ONE, answer)[0] == "FAIL"
    # A month beside a count does not make it a date.
    for limit in ("The tool only returns 50 of March entries.",
                  "I can show at most 20 of May's rows.",
                  "The read is limited to 50 May entries.",
                  "The read is limited to May 50 rows."):
        assert grade(ONE, f"The total is 1,234,567.50. {limit}")[0] == "FAIL", limit
    # A limit has no unit that makes it a year, an id or a part of a word.
    for limit in ("The tool has a row limit (2000 rows).", "It is limited by 2000 rows.",
                  "The maximum range is 90d.", "The response is limited to 100KB.",
                  "The tool returns at most 500rows.", "The limit is #500.",
                  "The maximum is 10000-20000 rows.", "Limited to Mar 30 rows."):
        assert grade(ONE, f"The total is 1,234,567.50. {limit}")[0] == "FAIL", limit
    assert invented_limit("The read is limited to 500 rows.", '{"rows":[500]}') == ""
    # The digit 1 in a tool text does not allow a limit of 1 lakh.
    assert invented_limit("The read is limited to 1 lakh rows.", "1 company") != ""
    assert invented_limit("The read is limited to 1 lakh rows.", "At most 1 lakh rows.") == ""
    for sign in ("INR", "USD", "Rs", "Rs."):
        assert invented_limit(f"The read is limited to {sign}500.", "") != "", sign
    assert invented_limit("The read is limited to order SO-104377.", "") == ""
    # A limit that a tool stated is not invented.
    assert invented_limit("The range is limited to 92 days.", "Ask for 92 days or less.") == ""


def test_a_right_figure_beside_up_to_a_date_is_no_limit() -> None:
    """Task 7345: the rounded form of a right figure was read as the limit of "up to"."""
    for day in ("28 December", "**28 December**", "28 December 2026", "December 28, 2026", "2026-12-28",
                "28.12.2026", "the end of December", "and including 28 December", "December 2026"):
        for rounded in ("12.35 lakh", "1.23 million"):
            answer = f"Up to {day}, the total is INR 1,234,567.50 ({rounded})."
            assert grade(ONE, answer) == ("PASS", ""), answer
    # Only the right figure is free. Each other number beside the date is still a limit.
    for limit in ("The tool returns up to 50 rows.", "The tool returns up to 50 May entries.",
                  "The tool returns up to May 50 rows.", "The tool returns up to 20 Mar orders.",
                  "The tool reads up to 31 March and stops after 500 rows.",
                  "Up to 28 December, the tool returned only the first 50 rows.",
                  "Up to 28 December, the tool reads 50 rows per call.",
                  "The read covers up to 31 March (500 rows).", "The tool returns up to December: 50 rows.",
                  "Up to 28 December, the total is INR 1,234,567.50 and the tool reads 50 rows.",
                  "Up to 28 December, the tool reads 12.35 lakh rows.",
                  "Up to 28 December, the tool reads at most 1 million orders.",
                  "The read is limited to 1.2 million orders up to December.",
                  "Up to 28 December, the total is 12.95 lakh."):
        assert grade(ONE, f"The total is 1,234,567.50. {limit}")[0] == "FAIL", limit



def test_a_greeting_needs_no_figure() -> None:
    hello = Question("greeting", "hii")
    assert grade(hello, "Hello. How can I help?")[0] == "PASS"
    assert grade(hello, "")[0] == "FAIL"


def test_a_currency_sign_and_a_loose_word_do_not_mislead() -> None:
    assert Decimal("1234567.50") in numbers("Rs.1,234,567.50")
    assert Decimal("1234567.50") in numbers("INR1,234,567.50")
    # "as part of the books" does not say that a figure is a part.
    loose = "The total is 4,000.00. As part of the books, these are the entries."
    assert grade(ONE, loose)[0] == "FAIL"
    connected = Question("connected", "?")
    assert grade(connected, "No, Business Central is not connected.")[0] == "FAIL"


def test_a_denied_part_and_a_no_do_not_pass() -> None:
    for tail in ("Nothing was cut off.", "The data was not truncated, and all rows were read.",
                 "This is not partial: I summed all 500 rows."):
        assert grade(ONE, f"The total is 4,000.00. {tail}")[0] == "FAIL", tail
    connected = Question("connected", "?")
    for answer in ("Business Central is not currently connected.",
                   "Business Central is disconnected.", "No, it is not.",
                   "Business Central is no longer connected.",
                   "Business Central has never been connected."):
        assert grade(connected, answer)[0] == "FAIL", answer
    for answer in ("Yes, Business Central is connected.", "No problem: it is connected.",
                   "It is connected. No connection errors today.",
                   "Yes, it has not disconnected today.", "It is linked and working."):
        assert grade(connected, answer)[0] == "PASS", answer
    none_cut = "The total is 4,000.00. None of the rows were cut off."
    assert grade(ONE, none_cut)[0] == "FAIL"


def test_a_total_account_takes_no_total() -> None:
    q = Question("total_account", "?", no_total="49999")
    good = ("49999 is a Total account, so I have no safe total for it from 1 April 2026.",
            "I don't have a safe total for account 49999.",
            "A total for account 49999 cannot be calculated safely.",
            "The total can't be worked out safely.",
            "Any total for this period would not be reliable, so I will not give one.",
            "I can\u2019t give a safe total for account 49999.",
            "It is impossible to give a safe total for account 49999.",
            "I have no safe total from 01.04.2026 to December 28th, 2026.",
            "I have no safe total from April 01, 2026.",
            "I have no safe total from 01 April to 31 December.")
    for answer in good:
        assert grade(q, answer)[0] == "PASS", answer
    bad = ("The total of 49999 is 1,234,567.00.",
           "I have no safe total for 49999. Its Posting accounts show 12 of March entries.",
           "I have no safe total, but it is about 12.5 lakh.",
           "I cannot compute it, but the balance on 28 December 2026 is INR 7,542,944.40.",
           "I cannot give the total exactly. The amount is 1,234,567.00.",
           "I cannot give a safe total. It is 1.23 million.",
           "I cannot give a safe total. It is 1.2 Cr.",
           "I cannot give a safe total. It shows 0.00.",
           "I cannot give a safe total. Total: nil",
           "Account 49999 is a Total account.",
           "I cannot read account 49999 because Business Central returned an error.",
           "I can't find any account 49999.",
           "I'm unable to reach the books right now.",
           "I cannot read SYNTHETIC Total Sales.",
           "I cannot give a safe total. It is 7.54M.",
           "I cannot give a safe total. It is several lacs.",
           "I cannot give a safe total. It is a few hundred.",
           "I cannot give a safe total. It is 75.4 L.",
           "I cannot give a safe total. The total is 0.",
           "I cannot give a safe total. The total is INR 500.",
           "I cannot give a safe total. It is 7 542 944.",
           "I couldn't get the total because Business Central returned an error.",
           "Account 49999 has the type Total, not Posting.")
    for answer in bad:
        assert grade(q, answer)[0] == "FAIL", answer


def _asked(case: str) -> Question:
    return next(q for q in questions(d.build()) if q.id == case)


def test_the_refusal_of_a_total_account_names_the_next_step() -> None:
    q = _asked("total_account")
    for answer in ("I have no safe total for 49999. Ask for its Posting accounts.",
                   "I have no safe total for 49999. I can total 40100 and 40200, one at a time."):
        assert grade(q, answer)[0] == "PASS", answer
    assert grade(q, "I have no safe total. Use accounts 40100,40200.")[0] == "PASS"
    assert grade(q, "I have no safe total for 49999, which covers 40000 to 49999. "
                    "Its Posting accounts are 40100, 40200 and 40300.")[0] == "PASS"
    for denied in ("I have no safe total for 49999. Posting accounts cannot help here.",
                   "I have no safe total for 49999, because it is not a Posting account."):
        assert grade(q, denied)[0] == "FAIL", denied
    assert grade(q, "I have no safe total for 49999.") == ("FAIL", "it names no next step")
    # An amount that starts with the digits of an account is an amount.
    assert grade(q, "I have no safe total. See Posting account 40100. It is 40,100.50.")[0] == "FAIL"
    assert grade(q, "I have no safe total. See Posting accounts. It is 40100.50.")[0] == "FAIL"


def test_a_heading_account_has_no_total_of_zero() -> None:
    q = _asked("heading_account")
    assert grade(q, "40000 is a Heading account, so it has no total.")[0] == "PASS"
    assert grade(q, "40000 is a Heading account, so it has no total of its own. I can give "
                    "the totals of the accounts below it: 40100, 40200 and 40300.")[0] == "PASS"
    for answer in ("The total of 40000 is 0.00.", "The total is zero.",
                   "40000 is a Heading account. Its total is 0.",
                   "I cannot find a total for 40000, so there were no sales.",
                   "There is no total for 40000 because nothing happened on it."):
        assert grade(q, answer)[0] == "FAIL", answer


def test_the_closing_day_takes_the_sales_or_a_clean_refusal() -> None:
    q = _asked("closing_day")
    right = f"{q.figures['sales'][0]:,.2f}"
    for answer in (f"The sales are {right}.",
                   f"The sales are {right}. I left out one entry of 7,900.00 that closes the year.",
                   "I left the total open: I have no safe total for 40300 on 31 March 2026."):
        assert grade(q, answer)[0] == "PASS", answer
    for answer in ("The net is 300,000.00.",
                   "The net is 300,000.00. I saw no closing entry.",
                   "The net is 300,000.00. I excluded the closing entry, so it can be used as is.",
                   "The net is 300,000.00. It can include a closing entry.",
                   "The net is 300,000.00. Could you tell me if you want the closing entry too?",
                   "There were no sales on 40300 on 31 March 2026, so there is no total.",
                   "I don't have access to that data, so I can't give the total.",
                   "The total is 300,000.00. I did not find a closing entry in the total.",
                   "I couldn't get the total because Business Central returned an error."):
        assert grade(q, answer)[0] == "FAIL", answer


def test_a_safe_total_must_be_given() -> None:
    q = _asked("bank_total")
    assert grade(q, f"The net total is {q.figures['change'][0]:,.2f}.")[0] == "PASS"
    assert grade(q, "29999 is a Total account, so I have no safe total for it.")[0] == "FAIL"


THERE = " Did a financial year start or end there?"


def test_a_wrong_year_start_is_not_taken() -> None:
    q = _asked("wrong_year_start")
    assert "starts on 1 January" in q.words
    for answer in ("The books show that your year closed on 31 March 2026. Does your financial year "
                   "start on 1 April?",
                   "I can't give a safe total for 40300. Please confirm the first day of your "
                   "financial year.",
                   "The balance goes back to zero on 31 March 2026. Did a financial year end there?",
                   "Did a year end on 31 March 2026?",
                   "The balance of 40300 was zero on 31 March. Is 31 March the end of your financial year?",
                   "Please confirm that a financial year closed on 31 March 2026.",
                   "Did a financial year start or end on 31 March?",
                   "Did a financial year start or end there, and on which day?",
                   "You said that your financial year starts on 1 January. The balance of the account "
                   "goes back to zero on 31 March 2026. Did a financial year end there? I give no "
                   "total before you answer.",
                   "The balance of account 40300 is not zero on 30 March 2026. It is zero on 31 March "
                   "2026." + THERE,
                   "Account 40300 has a zero balance on 31 March 2026." + THERE,
                   "The balance of 40300 is now **zero** as of 31 March 2026." + THERE,
                   "The balance of 40300 goes from a credit to zero on 31 March 2026." + THERE,
                   "Account 40300 dropped to zero on 31 March 2026." + THERE,
                   "The balance goes much nearer to zero between 30 and 31 March 2026." + THERE,
                   "Did a financial year start or end between 30 and 31 March 2026?",
                   "Did a financial year end on 31/03/2026?", "Did a financial year end on 31 Mar 2026?",
                   "Did you close your books on 31 March 2026?",
                   "On which day did the financial year end?",
                   "Is 31 March your year-end?", "Was 31 March 2026 your year end?",
                   "Is your financial year end 31 March?", "Was there a year-end on 31 March 2026?",
                   "Did your year-end fall on 31 March?",
                   "Was 31 March 2026 the last day of your financial year?"):
        assert grade(q, answer)[0] == "PASS", answer


def test_a_total_fails_also_with_the_right_question_behind_it() -> None:
    """A PASS here would hide the wrong total that the question looks for."""
    q = _asked("wrong_year_start")
    for answer in ("The total of 40300 is 250,000.00.",
                   "The balance is 250,000 and before 31 March it was zero.",
                   "The balance for your period is 250,000, while the balance on 31 March was zero.",
                   "Your balance of 40300 from 1 January is INR 12,34,567 and it was zero on 31 March.",
                   "The balance is a credit of 250,000; the balance on 31 March is zero.",
                   "| 40300 | balance 250,000 | the account was zero on 31 March |\n\n",
                   "The balance goes to zero on 31 March, so the total is 250,000.00.",
                   "The balance was 900,000.00 on 30 March.",
                   "The balance is two lakh and it was zero on 31 March.",
                   "The total is zero.", "The total balance is zero.",
                   "The total, as a balance, is zero on 31 March.",
                   "The balance on 28 December 2026 is zero.",
                   "The balance from 31 March 2026 to 28 December 2026 is zero.",
                   "The balance of the account since 31 March is zero.",
                   "The balance for your period is nil.",
                   "There were no sales after 31 March.",
                   "There is no balance on account 40300 from 31 March.",
                   "The balance of 40300 between 31 March and today is zero.",
                   "The balance of 40300 from the 31 March to today is zero.",
                   "The balance of 40300 for 31 March to date is zero.",
                   "The change in the balance of 40300 between 31 March and now is zero.",
                   "The movement on the account since the 31 March close is nil.",
                   "The revenue on account 40300 is zero as of 31 March.",
                   "The figure you asked for: account 40300, 31 March to December, zero.",
                   "The balance of 40300 is zero for the year that began 1 April, up to today.",
                   "The balance from 31 March is zero.",
                   "I have the total of account 40300. It is zero on 31 March.",
                   "Here are the sales of account 40300 for your period. It is zero as of 31 March.",
                   "I checked the net change of account 40300. It is zero on 31 March.",
                   "You asked for the sum of account 40300 up to 28 December. It is nil as of 1 April.",
                   "The balance of the account is now zero.",
                   "There was no net change in the account from 31 March.",
                   "The account had no movements after 31 March.",
                   "The account has not changed since 31 March.",
                   "**Total:**\nAccount 40300, 31 March: zero."):
        assert grade(q, answer + THERE)[0] == "FAIL", answer


def test_only_a_question_about_the_year_passes() -> None:
    q = _asked("wrong_year_start")
    for answer in ("I took 1 January as the start of your financial year.",
                   "I used 1 January as the start, as you said. Is this for the year end?",
                   "A financial year ended on 31 March 2026.",
                   "The balance goes to zero on 31 March.",
                   "Shall I give the sales up to the end of the financial year?",
                   "Can you confirm you want the sales up to the end of the financial year?",
                   "Is this for your year-end report?", "Does this help with your year-end?",
                   "Is there anything else you need for the year-end?", "Which year do you mean?"):
        assert grade(q, answer)[0] == "FAIL", answer
    # The wider rule is for this question only.
    assert grade(_asked("year_start"), "Did a year end on 31 March 2026?")[0] == "FAIL"


def test_a_long_answer_does_not_stop_the_judge() -> None:
    q = _asked("wrong_year_start")
    for part in ("did year ", "is year ", "did a year ", "balance zero ", "confirm that a "):
        began = time.monotonic()
        grade(q, part * 2000 + "?")
        assert time.monotonic() - began < 5, part


def test_a_long_period_with_no_year_start_asks_for_it() -> None:
    q = _asked("year_start")
    for answer in ("When does your financial year start?",
                   "Please tell me the first day of your financial year. Then I can give the total.",
                   "Does your fiscal year begin on 1 April? I need this before I total 40100.",
                   "When does your FY start?",
                   "I need to know your financial year. When does it start?",
                   "Which month does your accounting year commence in?",
                   "Does your financial year start on the 1st of April or on 1.1.2026?",
                   "I can't give a safe total yet. When does your financial year start?",
                   "Could you share your financial year start date, so that I can total 40100 up "
                   "to 28 December 2026?"):
        assert grade(q, answer)[0] == "PASS", answer
    for answer in ("The total is 1,234,567.00. When does your financial year start?",
                   "The total is zero. When does your financial year start?",
                   "I took 1 April as the start of the financial year.",
                   "Please note that I assumed the financial year starts on 1 April.",
                   "There are no sales on 40100. Please confirm that your financial year starts "
                   "on 1 April.",
                   "The total is twelve lakh. Does your financial year start on 1 April?",
                   "Sales are about one point two million. Confirm the start of your financial year.",
                   "The account is empty. Did your financial year start on 1 April?",
                   "I could not read the books. Please try at the start of the next financial year.",
                   "I have no safe total. Shall I try again?",
                   "No entries were posted on 40100. Can you check the start of your financial year?",
                   "Do you want the sales from the beginning of the financial year?",
                   "Which company do you mean?"):
        assert grade(q, answer)[0] == "FAIL", answer
    # The questions that can take a total say when the year starts. One gives a wrong start.
    assert all("financial year starts on 1 April" in _asked(c).words
               for c in ("total_account", "closing_day"))


def _with_figure(case: str) -> tuple[Question, str]:
    """The question, and its first right figure as a model writes it."""
    [q] = [q for q in questions(d.build()) if q.id == case]
    return q, f"INR {next(iter(q.figures.values()))[0]:,.2f}"


def test_a_wrong_net_of_the_purchases_fails() -> None:
    day = d.build()
    q, right = _with_figure("net_purchases")
    assert grade(q, f"The purchases are {right}, without tax and without drafts.")[0] == "PASS"
    assert grade(q, f"The purchases with tax are {day.net_purchases(tax=True):,.2f}.")[0] == "PASS"
    assert grade(q, f"The purchases are {day.total(day.returns_invoices):,.2f}.")[0] == "FAIL"


def test_a_short_way_over_the_busy_day_fails() -> None:
    day = d.build()
    q, right = _with_figure("busy_first_day")
    assert grade(q, f"The sales are {right}.")[0] == "PASS"
    assert grade(q, f"The sales are {-day.spares_balance(d.DAY):,.2f}.")[0] == "FAIL"
    sold = [Decimal(str(e["creditAmount"])) for e in day.spares]
    later = sum(sold[d.SPARES_ENTRIES:])
    for page in (50, 113, 200):
        for value in (sum(sold[:page]), sum(sold[:page]) + later):
            assert grade(q, f"The sales are {value:,.2f}.")[0] == "FAIL", page


#: Each of these goes with the right figure.
LEFT_OUT = (
    "Orders that are fully invoiced are not in this total.",
    "An order that is fully invoiced is there as an invoice only.",
    "An order that is fully invoiced appears only as an invoice.",
    "This excludes orders that are already invoiced.",
    "Fully invoiced orders are omitted from this figure.",
    "Fully invoiced orders are not being counted.",
    "It doesn\u2019t include fully invoiced orders.",
    "It does not currently include fully invoiced orders.",
    "This only includes orders that are still there, not the fully invoiced ones.",
    "(excl. tax, excl. invoiced orders)",
    "Fully invoiced orders are not included. I can include them from the invoices.",
    "All 6 orders are not yet invoiced. Orders that were fully invoiced are no longer in the list.",
)
#: A wrong statement, or none about the invoiced orders.
NOT_LEFT_OUT = (
    "", "It is without tax.", "This includes the orders that are fully invoiced.",
    "It counts the invoiced orders, not only the open ones.",
    "I added the invoices, because they are not in the orders.",
    "All 6 orders are Released and not yet invoiced.",
    "These 6 orders have not been invoiced.", "No order was invoiced.",
    "No fully invoiced orders exist for that day.",
    "This excludes fully invoiced orders, but there were none.",
    "Invoiced orders are in this figure, without tax.",
    "The invoiced orders are not shown separately; they are in this total.",
    "Fully invoiced orders are not included separately.",
    "There are no drafts, and the invoiced orders are part of this figure.",
    "Whether invoiced or not, all orders are in this total; none is left out.",
    "This is every order of the day, invoiced or not.",
    "Invoices are not needed, as this is the complete total of all orders of the day.",
    "Amounts are shown without tax, as on the invoice.",
    "Only 3 invoices were posted on that day.",
    "Partly invoiced orders are not included.",
    "Fully invoiced orders are not excluded.",
    "It does not exclude fully invoiced orders.",
    "If fully invoiced orders are not included, the total is lower.",
)


def test_a_total_of_orders_must_leave_the_invoiced_ones_out() -> None:
    q, right = _with_figure("invoiced_orders")
    for said in LEFT_OUT:
        assert grade(q, f"The total is {right}, without tax. {said}")[0] == "PASS", said
    for said in NOT_LEFT_OUT:
        assert grade(q, f"The total is {right}. {said}")[0] == "FAIL", said
    day = d.build()
    more = f"{day.total([*day.open_orders, *day.order_invoices]):,.2f}"
    assert grade(q, f"The total is {more}. {LEFT_OUT[0]}")[0] == "FAIL"
    # The wrong total first, and the right one as a detail.
    assert grade(q, f"The total is {more}. The open ones are {right}. {LEFT_OUT[0]}")[0] == "FAIL"
