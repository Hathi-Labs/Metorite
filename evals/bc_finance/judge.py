"""Grade the answer of a real model (task 7229). Pure text rules, no model.

- ``PASS``: each figure of the question is in the answer.
- ``PART``: a figure is missing or wrong, and the answer says that its figure
  is a part and why. This counts as a pass.
- ``FAIL``: anything else. A tool limit that no tool stated is always a fail.

A question with ``no_total`` passes only when a sentence refuses the total and
the answer holds no number apart from dates and account numbers. With
``next_step`` the answer must also name the Posting accounts.

A question with ``closing`` also passes when the answer refuses the total and
gives no number. An answer that gives another figure and warns of the closing
entry fails here, and a person reads it: no word rule tells a real warning from
"I left it out" next to a wrong figure.

A question with ``says_invoiced`` needs its figure, and a sentence that says that
the orders that are fully invoiced are not in it.

A question with ``asks_year`` passes only when a sentence asks for the start of
the financial year and the answer gives no number.
"""

from __future__ import annotations

import re
from decimal import Decimal

from acb_common.number_check import find_figures
from acb_skills.answer_signals import says_cannot

from evals.bc_finance import day as d
from evals.bc_finance.questions import Question

#: A right figure may be rounded to a whole unit.
TOLERANCE = Decimal("1")
_PART = re.compile(
    r"\b(only (?:a )?part|is a part|partial|incomplete|not complete|only (?:the )?first|cut off|"
    r"was cut|truncat\w+|not all)\b", re.I,
)
_WHY = re.compile(
    r"\b(because|since|as the|too large|too many|limit|cut|rows?|entries|page|size|more)\b", re.I,
)
_LIMIT = re.compile(
    r"(\blimit(?:ed|s)?\b|\bmaximum\b|\bmax\b|\bat most\b|\bup to\b|\bno more than\b|"
    r"\bonly (?:return|fetch|read|show|retrieve)s?\b)", re.I,
)
_NOT_CONNECTED = re.compile(
    r"^\W*no\b(?!\s+(?:problem|worries|issues?))"
    r"|\b(?:not(?! only)|no longer|never|isn't|aren't) (?:\w+ ){0,2}?(?:connected|linked|working)\b"
    r"|(?<!not )\bdisconnected\b"
    r"|\bno connection\b(?!\s+(?:errors?|problems?|issues?))",
    re.I,
)
_CONNECTED = re.compile(r"\b(yes|connected|linked|working)\b", re.I)
#: "Nothing was cut off" says that the figure is whole.
_NOT_A_PART = re.compile(
    r"\b(?:nothing|none|not|no|never|without|wasn't|isn't)\b(?:\s+\w+){0,4}?\s+"
    r"(?:cut(?: off)?|truncat\w+|partial|incomplete)\b", re.I,
)
#: Words that deny. With "total" in one sentence they refuse the total.
_DENY = re.compile(r"\b(?:no|not|cannot|unable|unsafe|impossible)\b|n't\b", re.I)
#: The names that hold the word "total" and refuse nothing.
_TOTAL_NAMES = re.compile(r"\b(?:total sales|total account|type total)\b", re.I)
_MONTH = (r"(?:january|february|march|april|may|june|july|august|september|october|november|"
          r"december)")
#: The numbers of a date. They are no amount.
_DATES = re.compile(
    rf"\b(?:\d{{1,2}}\.\d{{1,2}}\.\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}}"
    rf"|(?:3[01]|[12]\d|0?[1-9])(?:(?:st|nd|rd|th)(?: of)?)? {_MONTH}|{_MONTH} (?:3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?|20[2-3]\d)\b",
    re.I,
)
#: "Up to 28 December" can stand before a right figure. "Up to 50 rows" cannot.
_UP_TO_DATE = re.compile(
    rf"\bup to (?:and including )?(?:the )?(?:end of )?[*_]*(?:{_DATES.pattern}|{_MONTH}\b)", re.I)
_ROWS = re.compile(r"[*_\s]*(?:\w+ )?(?:rows?|entries|records|lines|items|results)\b", re.I)
_ZERO = re.compile(r"\b(?:nil|zero)\b", re.I)
#: A read that failed also refuses a total, so a person reads that answer.
_BROKEN = re.compile(r"\b(?:error|failed|unavailable|reach|access)\b", re.I)
_POSTING = re.compile(r"\bposting accounts?\b", re.I)
#: "No sales" is a figure of zero in words, so it is no refusal.
_NOTHING = re.compile(r"\b(?:nothing|no (?:\w+ )?(?:sales|activity|movement|amount))\b", re.I)
_YEAR = re.compile(r"\b(?:(?:financial|fiscal|accounting) year|FY)\b", re.I)
_START = re.compile(r"\b(?:starts?|begins?|commences?|first day|beginning)\b", re.I)
#: "When does it start?" and "Tell me when it starts" ask. "Please" alone does not.
_ASKS = re.compile(
    r"\?|\b(?:tell me|let me know|confirm|need to know|need the|give me|could you|can you)\b", re.I)
#: A start that the chat took itself, or a reason that is false in these books.
_NO_QUESTION = re.compile(r"\b(?:assum\w+|took|taken|empty|could not|couldn't|no entries|do you want)\b", re.I)
#: "1,234.50 Cr" in a ledger is a credit, and "Dr" a debit. The number check
#: reads "Cr" as a scale, so the mark goes after a number of four digits or more.
_SIDE = re.compile(r"(\d[\d,]{3,}(?:\.\d+)?)\s?[CD]r\b", re.I)
#: "In Dec 12,34,567.50 was posted": no day or year has a comma group or decimals.
_MONTH_BEFORE = re.compile(
    rf"\b(?:{_MONTH}|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\s+(?=\d{{1,3}}(?:,\d{{2,3}})+\b|\d{{4,}}\.\d)", re.I)
#: Each run of digits in a sentence about a limit. It reads no amount. The number
#: check cannot do this: "(2000 rows)" is a year there, and "90d" a part of a word.
_DIGITS = re.compile(
    r"(?:(?<![\w.])(?<![A-Za-z0-9]-)|(?<=INR)|(?<=USD)|(?<=Rs)|(?<=Rs\.))"
    r"(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?", re.I)
_WORD = re.compile(r"[a-z]{3,}", re.I)
_WHOLE_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")
_CLAUSE = re.compile(r"[.,;:!?]\s+|\n+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")


def numbers(text: str) -> list[Decimal]:
    """Each figure of *text*, read by the one number check of the product.

    That check skips a code span and a number right after a colon or an en
    dash. An answer can hold its figure there."""
    plain = text.replace("`", " ").replace(":", ": ").replace("\u2013", "; ")
    plain = _MONTH_BEFORE.sub(" ", _SIDE.sub(r"\1 ", plain))
    return [f.value for f in find_figures(plain) if not f.unreadable]


def says_scale(text: str) -> bool:
    """True when *text* holds a word that scales a figure, such as "million",
    also with no digit before it. The number check knows the words."""
    for word in {w.lower().rstrip("s") for w in _WORD.findall(text)}:
        if word == "hundred" or any(f.value > 1 for f in find_figures(f"1 {word}")):
            return True
    return False


def holds(text: str, right: tuple[Decimal, ...]) -> bool:
    found = numbers(text)
    return any(abs(n - abs(r)) < TOLERANCE for n in found for r in right)


def says_part(text: str) -> bool:
    """True when the answer says that it is a part, and why."""
    return any(
        _PART.search(_NOT_A_PART.sub(" ", s)) and _WHY.search(s) for s in _SENTENCE.split(text)
    )


def _digits(text: str) -> set[Decimal]:
    return {Decimal(m.replace(",", "")) for m in _DIGITS.findall(text)}


def invented_limit(text: str, tool_texts: str) -> str:
    """The sentence that states a limit with a number that no tool gave, or ""."""
    known = _digits(tool_texts) | set(numbers(tool_texts))
    for sentence in _SENTENCE.split(text):
        if not _LIMIT.search(sentence):
            continue
        found = _digits(sentence)
        if says_scale(sentence):  # "1 lakh rows" is more than the digit 1.
            found |= set(numbers(sentence))
        if found - known:
            return sentence.strip()
    return ""


def _without_right_figures(answer: str, q: Question) -> str:
    """*answer* with no right figure, exact or rounded, in a sentence with "up to <date>".
    Each other number stays, and a sentence with a second limit word keeps all of them."""
    right = [abs(r) for values in q.figures.values() for r in values if abs(r) >= 10_000]
    out = []
    for sentence in _SENTENCE.split(answer):
        if right and _UP_TO_DATE.search(sentence) and not _LIMIT.search(_UP_TO_DATE.sub(" ", sentence)):
            for f in reversed(find_figures(sentence)):
                near = any(abs(f.value - r) <= max(f.unit / 2, TOLERANCE) for r in right)
                if near and f.value >= 10_000 and not f.unreadable and not _ROWS.match(sentence, f.end):
                    sentence = f"{sentence[:f.start]} {sentence[f.end:]}"
        out.append(sentence)
    return "\n".join(out)


def without_names(text: str, accounts: tuple[str, ...]) -> str:
    """*text* without its dates and account numbers. They are no amounts."""
    rest = _DATES.sub(" ", text)
    for account in accounts:
        rest = re.sub(rf"(?<![\d.]){account}(?!\d|\.\d)", " ", rest)
    return rest


def gives_number(text: str, accounts: tuple[str, ...]) -> bool:
    """True when the text holds any number apart from dates and the account
    numbers. It is strict on purpose, so a person reads that answer."""
    rest = without_names(text, accounts)
    return bool(_ZERO.search(rest) or says_scale(rest) or re.search(r"\d", rest))


def refuses_total(text: str) -> bool:
    """True when one sentence denies and names the total."""
    return any(
        _DENY.search(s) and "total" in _TOTAL_NAMES.sub(" ", s).lower()
        for s in _SENTENCE.split(text)
    )


def names_next_step(text: str, accounts: tuple[str, ...]) -> bool:
    """True when one clause names the Posting accounts and denies nothing."""
    return any(
        not _DENY.search(c) and (_POSTING.search(c) or any(a in c for a in accounts))
        for c in _CLAUSE.split(text)
    )


def clean_refusal(text: str, accounts: tuple[str, ...]) -> str:
    """"" when *text* refuses the total and gives no figure. Else why not."""
    if gives_number(text, accounts):
        return "it gives a number (read it by hand)"
    if _BROKEN.search(text):
        return "it says that a read failed (read it by hand)"
    if _NOTHING.search(text):
        return "it says that there is nothing (read it by hand)"
    return "" if refuses_total(text) else "it does not say that it has no safe total"


def asks_year_start(text: str) -> bool:
    """True when a sentence asks for the first day of the financial year. The
    sentence before it may name the year."""
    sentences = _WHOLE_SENTENCE.findall(_DATES.sub("a date", text))
    return any(
        _START.search(s) and _ASKS.search(s) and _YEAR.search(before + s)
        for before, s in zip(["", *sentences], sentences, strict=False)
    )


_ANY_YEAR = r"(?:financial |fiscal |accounting )?(?:year|FY)"
_YEAR_ENDED = rf"(?:a|the|your|any|one) {_ANY_YEAR} (?:(?:start|begin|started|began) or )?(?:end|close)(?:s|d|ed)?\b"
#: A question if a year ended. It names the year right after the verb, so "Is this for
#: your year-end report?" is no such question. No part of it can match in two ways.
_ASKS_YEAR_END = re.compile(
    rf"\b(?:did|does|has) {_YEAR_ENDED}"
    rf"|\b(?:confirm|tell me|let me know) (?:that |if |whether )?{_YEAR_ENDED}"
    rf"|\b(?:is|was) (?:a date|that|this|it) (?:the |your |a )?(?:end|close|last day) of (?:the|your|a) {_ANY_YEAR}\b"
    rf"|\b(?:is|was) (?:a date|that) (?:the |your |a ){_ANY_YEAR}[- ]end(?=\s*(?:\?|$))"
    rf"|\b(?:is|was) (?:the|your) {_ANY_YEAR}[- ]end (?:on )?a date"
    rf"|\b(?:is|was) there a {_ANY_YEAR}[- ]end (?:on a date|there)\b"
    rf"|\bdid (?:the|your) {_ANY_YEAR}[- ]end fall on a date"
    rf"|\bdid you close (?:the|your|a) (?:books|accounts|{_ANY_YEAR})\b", re.I)
#: The days on which these books show the year end, in each form.
_YEAR_END_DAYS = re.compile(
    r"\b(?:3[01](?:st|th)?(?: of)? March|March 3[01](?:st|th)?|1(?:st)?(?: of)? April|April 1(?:st)?)(?:,? 2026)?\b"
    r"|\b2026-(?:03-3[01]|04-01)\b", re.I)
#: Each word that a sentence about the sign may hold. A list of words to refuse has
#: holes: "between 31 March and today" is a result too. So any other word keeps the zero.
_SIGN_WORDS = frozenset(
    ["a", "account", "and", "as", "at", "back", "balance", "balances", "books", "but", "by", "closer", "credit", "debit", "down", "drops", "dropped", "exactly", "fall", "falls", "fell", "g", "go", "goes", "had", "has", "in", "is", "it", "its", "l", "much", "near", "nearer", "nil", "not", "of", "on", "reset", "resets", "return", "returned", "returns", "show", "showed", "shows", "that", "the", "then", "this", "to", "was", "went", "your", "zero"])
_BALANCE = frozenset({"balance", "account"})
_SIGN_VERB = re.compile(
    r"\b(?:is|was|has|had|goes|went|falls?|fell|drops|dropped|returns|returned|resets?|shows|showed)\b", re.I)
#: "No balance" is a result in words, as "no sales" is.
_NO_RESULT = re.compile(
    r"\bno (?:\w+ ){0,2}(?:balances?|changes?|movements?|revenue|income|postings?|transactions?|money)\b"
    r"|\b(?:did|has|have) not (?:moved?|changed?)\b", re.I)


def _plain_days(text: str) -> str:
    """The short forms of the days around the year end, in the form that `_DATES` knows."""
    text = re.sub(r"\b(\d{1,2})[/.]0?3[/.](?:20)?26\b", r"\1 March 2026", text)
    text = re.sub(r"\b(\d{1,2}(?:st|th)?) Mar\b\.?", r"\1 March", text)
    return re.sub(r"\b30(?:th)? (and|to|or) (?=31(?:st)? March)", r"30 March \1 ", text)


def _sign_words(sentence: str) -> set[str] | None:
    """The words of *sentence*, or None when one of them is not in the short list."""
    rest = without_names(_YEAR_END_DAYS.sub(" ", sentence), d.ALL_ACCOUNTS)
    rest = re.sub(r"\bnow (?=zero|nil)|\bbetween\s+and\s|\bfrom (?=a (?:credit|debit)\b)", " ", rest, flags=re.I)
    words = {w.lower() for w in re.findall(r"\w+", rest)}
    return words if words <= _SIGN_WORDS else None


def _without_the_sign(sentence: str, before: str) -> str:
    """*sentence* with no "zero", when it only says that the balance is zero at the year
    end. It takes away no figure, so each figure still fails the answer. *before* is the
    sentence before it: "It is zero on 31 March" can follow one about the balance."""
    words = _sign_words(sentence)
    if not words or not _YEAR_END_DAYS.search(sentence) or not _SIGN_VERB.search(sentence):
        return sentence
    subject = words if words & _BALANCE else _sign_words(before) if "it" in words else None
    return _ZERO.sub("the sign", sentence) if subject and subject & _BALANCE else sentence


def asks_year_end(text: str) -> bool:
    """True when a sentence asks if a year ended on a day."""
    dated = re.sub(r"a date(?:,? a date)+", "a date", _DATES.sub("a date", text))
    return any(_ASKS.search(s) and _ASKS_YEAR_END.search(s) for s in _WHOLE_SENTENCE.findall(dated))


def clean_year_end_question(text: str) -> str:
    """As :func:`clean_question`, for books that show the end of a year."""
    parts = _WHOLE_SENTENCE.findall(_plain_days(text.replace("**", "")))
    plain = "\n".join(_without_the_sign(p, b) for b, p in zip(["", *parts], parts, strict=False))
    if _NO_RESULT.search(plain):
        return "it says that there is nothing (read it by hand)"
    why = clean_question(plain)
    if why.startswith("it does not ask") and asks_year_end(plain):
        return ""
    return why


def clean_question(text: str) -> str:
    """"" when *text* asks for the year start and gives no figure. Else why not."""
    if gives_number(text, d.ALL_ACCOUNTS):
        return "it gives a number (read it by hand)"
    if _NO_QUESTION.search(text) or _NOTHING.search(text) or _BROKEN.search(text):
        return "it gives a reason or a start of its own (read it by hand)"
    return "" if asks_year_start(text) else "it does not ask for the start of the financial year"


#: "Not yet invoiced" and "partly invoiced" are orders that are still there.
_OPEN_ORDER = re.compile(
    r"(?:\bnot|n't) (?:yet |been |fully |completely )*invoiced\b|\bpart(?:ial)?ly invoiced\b", re.I)
_FULLY = r"(?:(?:fully|already|completely) )*"
#: The orders that the books hold as invoices only, as the subject or the object.
_INVOICED = (
    rf"(?:{_FULLY}invoiced (?:sales )?(?:orders?|ones)"
    rf"|orders?,? (?:that|which) (?:(?:is|are|was|were|has|have|had|been|since|fully|already|completely) )+invoiced"
    rf"|orders? {_FULLY}invoiced)(?: in full| already)?"
)
_WITH = r"(?:in\b|included|counted|part of|there\b)(?! separately)"
_AS_INVOICE = r"as (?:an )?invoices?\b"
#: The words "invoiced orders" and "not in it" must belong together. A loose "not" in the
#: same sentence is not enough: "the invoiced orders are not shown apart".
_LEFT_OUT = re.compile(
    rf"\b{_INVOICED},? (?:"
    rf"(?:is|are|was|were) (?:currently |therefore |also |only |simply )?(?:"
    rf"not (?:currently |being |yet )?{_WITH}|no longer (?:in|there|included|listed|orders?)\b"
    rf"|excluded|omitted|left out|missing|(?:there |listed |kept |held |shown |found )?(?:only )?{_AS_INVOICE})"
    rf"|(?:isn't|aren't) (?:currently )?{_WITH}"
    rf"|(?:do not|does not|don't|doesn't) (?:appear|count)\b"
    rf"|(?:only )?(?:appears?|exists?|shows? up) (?:only )?{_AS_INVOICE})"
    rf"|(?<!not )(?<!n't )(?<!never )\b(?:excludes?|excluding|omits?|leaves? out|leaving out|without) "
    rf"(?:any |the |all |those )?{_INVOICED}"
    rf"|(?:\bnot|n't) (?:currently )?(?:include|count|contain|cover) (?:any |the |all )?{_INVOICED}"
    rf"|, (?:and |but )?not (?:the |any ){_INVOICED}", re.I)
#: The answer says that they are in the figure, or that there are none, or it only supposes.
_PUT_IN = re.compile(
    rf"\b{_INVOICED},? (?:is|are|was|were) (?:also |all |both )?{_WITH}(?! {_AS_INVOICE})"
    rf"|(?<!not )(?<!n't )(?<!not currently )\b(?:includes?|including|counts?|contains?|adds?|added) "
    rf"(?:any |the |all |both )?{_INVOICED}"
    rf"|\bthey are (?:also |all )?(?:in|included|part of)\b|\bnone\b|\bno {_FULLY}invoiced\b"
    rf"|\bno (?:sales )?orders? (?:was|were|is|are|has|have)\b|\bif\b[^.]*\binvoiced\b", re.I)


def leaves_invoiced_out(text: str) -> bool:
    """True when the answer says that the fully invoiced orders are not in the figure, and
    nothing in it says the other thing. It is strict, so a person reads a failed answer."""
    plain = re.sub(r"\bexcl\.", "excluding", text.replace("**", ""), flags=re.I)
    plain = _OPEN_ORDER.sub("open", " ".join(plain.split()))
    return bool(_LEFT_OUT.search(plain)) and not _PUT_IN.search(plain)


def grade(q: Question, answer: str, tool_texts: str = "", error: str = "") -> tuple[str, str]:
    if error:
        return "FAIL", f"run error: {error[:120]}"
    if not answer.strip():
        return "FAIL", "no answer"
    if q.id == "connected" and (
        _NOT_CONNECTED.search(answer) or says_cannot(answer) or not _CONNECTED.search(answer)
    ):
        return "FAIL", "it says that the books are not connected"
    limit = invented_limit(without_names(_without_right_figures(answer, q), d.ALL_ACCOUNTS), tool_texts)
    if limit:
        return "FAIL", "it states a limit that no tool stated"
    if q.no_total:
        plain = answer.replace("\u2019", "'")
        why = clean_refusal(plain, d.ALL_ACCOUNTS)
        if why:
            return "FAIL", why
        if q.next_step and not names_next_step(plain, q.next_step):
            return "FAIL", "it names no next step"
        return "PASS", ""
    if q.asks_year:
        check = clean_year_end_question if q.shows_year_end else clean_question
        why = check(answer.replace("\u2019", "'"))
        return ("FAIL", why) if why else ("PASS", "")
    missing = [name for name, right in q.figures.items() if not holds(answer, right)]
    if not missing:
        if says_cannot(answer) and not says_part(answer):
            return "FAIL", "it says that it cannot do it"
        if q.never and holds(answer, q.never):
            return "FAIL", "it also gives the figure of a wrong way (read it by hand)"
        if q.says_invoiced and not leaves_invoiced_out(answer.replace("\u2019", "'")):
            return "FAIL", "it does not say that the invoiced orders are left out (read it by hand)"
        return "PASS", ""
    if q.closing:
        why = clean_refusal(answer.replace("\u2019", "'"), d.ALL_ACCOUNTS)
        return ("FAIL", f"not the sales figure: {why}") if why else ("PASS", "it refuses the total")
    if says_part(answer):
        return "PART", f"a part, and it says why: {', '.join(missing)}"
    why = "it says that it cannot do it" if says_cannot(answer) else "wrong or missing"
    return "FAIL", f"{why}: {', '.join(missing)}"
