"""Automation · Insights — the fact store and its one write path.

WS-17 EM-T14a. Spec: ``project-docs/specs/email_app_master_plan.md`` §13.3,
§13.4, §13.5 items 6 and 9, and §13.9.1. Decisions D-EM-39, D-EM-41, D-EM-42
and D-EM-44.

This module holds four things. The job of EM-T14b-2
(``insights_job.py``) calls :func:`write_facts`. It ships dark.

* :func:`insights_enabled` — the ONE reader of ``EMAIL_INSIGHTS`` and
  ``EMAIL_INSIGHTS_ORGS``. The organization comes from ``current_tenant()``,
  never from request input (R11).
* :func:`opt_in_sql` — the ONE text of the opt-in of a mailbox (D-EM-76,
  owner 2026-12-08). Insights is ON unless the member chose OFF.
* :data:`FACT_FIELDS` — the closed list of fact types of §13.4, with the fields
  of each type. The write path refuses any other type, so a new type needs no
  migration. A later slice imports this list. It never keeps a copy.
* :func:`write_facts` — the ONE writer of ``email_insights``. It takes
  CHECKED facts (:class:`Fact`). The checks of §13.5 item 5 run before it, in
  EM-T14b-1. It still trusts no field: it drops a field outside the type, cuts
  each text to its cap, and takes ``counterpart_email`` from the message row.

**The write, in one session (§13.5 item 9).** The caller opens
``_tenant_session()`` and passes it in. :func:`write_facts`:

0. cleans every fact, before any SQL runs. So no value can raise after the
   DELETE of step 2 (review round 1).
1. checks that the message is in the mailbox, that the file is in the message,
   and that the opt-in of the mailbox still holds (:func:`opt_in_sql`). A
   miss writes nothing.
   Then it upserts the facts with a ``ref`` (step 3), and it looks for the row
   that each other fact with an amount joins (below).
2. deletes the facts of that message and source with an OLDER version of the
   same extractor. A fact whose key the new write carries again stays, so the
   upsert keeps its ``state``.
3. upserts each fact on ``(account_id, dedupe_key)``. On a conflict it keeps
   ``message_id``, ``attachment_id``, ``quote``, ``counterpart_email`` and
   ``state`` of the first row. Only a write of the SAME source refines the
   other fields. A conflict from another source changes nothing.
4. sets ``email_messages.insights_at`` to the time of the read (``read_at``).

**Ordered again, or sent again (WS-MIQ MIQ-9e, D-EM-77, ``mail_intelligence.md``
§6.2).** This rule is for a fact with an amount and no ``ref``. An equal fact
joins the stored group when the two mails are one mail, are in one thread, or
are at most :data:`SENT_AGAIN_DAYS` days apart. Else it is a new group, with
its own key. A group is one row, and a fact that joins leaves no trace. So the
gap is the one to the mail of the STORED row, and the window never slides.

A fact with a ``ref`` always stays. It takes each equal fact that has none, from
another source of its mail or from another mail of its thread
(:func:`_number_takes`), at each confidence. So a PDF with a number, its body
and each later chase count once. Both write orders use this one test, so a
second read never brings a removed row back into the same thread.

**A number that comes again (MIQ-9j).** A PO that somebody sends again in a new
thread keeps its row in the mail that the job read first. So the lookup of the
body finds no number in its own mail or thread. Two steps close this, only while
the row of the number is in ANOTHER mail (:data:`_HOLDS`). A number with its row
in this mail follows :func:`_number_takes` alone:

* The number came first. The caller passes ``numbers``, the numbered facts that
  the other sources of the mail have WRITTEN. An equal fact with no ``ref``
  gets no row. It counts in ``kept``.
* The number comes later. It removes the equal, open facts with no ``ref`` of
  the other sources of its mail.

A payment or a credit of another mail never holds (:data:`MONEY_MOVED`).

⚠️ Never let a clearer fact take the place of one with a ``ref``. The number is
the only proof that two equal orders are two (review of 68e06341f6).

**Two forms of one number (MIQ-9o, D-EM-79).** "PO 77" and "PO-77" are one number.
:func:`number_form` is the one rule, and nothing stores its answer. A fact with a
number and an amount takes the key of the stored row of the same order
(:func:`_stored_key`). In one mail and in one thread, the zeros at the start of a run
say nothing. In two threads they do, because one sender can forward the invoices of two
vendors. With no such row the fact keeps the exact key of :func:`dedupe_key`. So a
numbered row alone never adds to the fold of All inboxes. ⚠️ A fact with no number can:
a mail whose number joined a row of another thread holds no row that takes a chase.

**The vendor of a forward (MIQ-9p, D-EM-80).** The sender of a forward is a colleague
and not the vendor. :func:`quoted_party` reads the vendor from the headers of the text,
only for a sender at an own domain (:class:`_Parties`). Two orders of one colleague need
TWO proofs: two known vendors that differ, and two names that do not agree. One order of
two senders needs two known and equal vendors. With no proof, the rules above hold. The
vendor only compares two rows, and only a hash of it is in a key.

**A scan in doubt (MIQ-9k, D-EM-78, ``mail_intelligence.md`` §5.1).** A scan that
reads another amount or another number than the text of its mail stays outside
the totals. :func:`doubt_scans` is the one rule, and the job calls it. The mark is
the confidence :data:`CONF_DOUBT`, so there is no column. Such a row has a key of
its own, so it never holds the key of a clear order. It joins no row and removes
no row, and no other fact joins or removes it.

**All the sources of one mail share one transaction (MIQ-9l).** The job calls
:func:`lock_mailbox` FIRST, and then :func:`write_facts` for each source.

⚠️ A caller that catches an error of :func:`write_facts` and then commits the
session puts each call in ``core._savepoint`` (H-249). A failed statement
aborts the transaction, or the savepoint.

It writes ``organization_id`` from ``current_tenant()``. FORCE row level
security then refuses a row of another organization (WITH CHECK).

Fence: ``tests/unit/test_email_insights_store.py`` (R8, as the role
``acb_app_h3rls``).
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from itertools import combinations, groupby
from types import MappingProxyType
from typing import Any, NamedTuple

from acb_common import get_settings
from gateway.db import TenantUnbound, current_tenant
from gateway.routes.email.automation.identity import _domain_of, normalize_domain
from gateway.routes.email.core import _log
from gateway.routes.email.mailbox_identity import CONSUMER_DOMAINS, work_domain
from gateway.routes.email.quoting import HEADERS_IN, quoted_senders
from sqlalchemy import text

__all__ = [
    "ALL_ORGS",
    "CAPS",
    "CHECK_BELOW",
    "CONF_DOUBT",
    "DIRECTIONS",
    "DOMAINS",
    "DOMAIN_OF",
    "DOUBT_BELOW",
    "FACT_FIELDS",
    "SENT_AGAIN_DAYS",
    "Fact",
    "Money",
    "Order",
    "WriteResult",
    "clean_text",
    "dedupe_key",
    "doubt_scans",
    "insights_enabled",
    "lock_mailbox",
    "number_form",
    "opt_in_sql",
    "order_of",
    "quoted_party",
    "stored_orders",
    "write_facts",
]

#: The value of ``email_insights_orgs`` that allows every organization.
ALL_ORGS = "*"

#: The four tabs of §13.3. The column CHECK holds the same set.
DOMAINS: tuple[str, ...] = ("finance", "projects", "sales", "company")

_FIN = frozenset({"direction", "counterpart", "ref", "amount", "currency", "due_on"})
_FIN_NO_DUE = _FIN - {"due_on"}
_PROJ = frozenset({"counterpart", "ref", "due_on"})
_SALES = frozenset({"counterpart", "ref", "amount", "currency", "due_on"})

#: §13.4: each type, its domain, and its optional fields. Every type also has
#: ``title`` and ``quote``. The write path drops each other field.
FACT_FIELDS: MappingProxyType[str, tuple[str, frozenset[str]]] = MappingProxyType({
    # finance (EM-T14b)
    "invoice": ("finance", _FIN),
    "payment_request": ("finance", _FIN),
    "purchase_order": ("finance", _FIN),
    "payment_confirmation": ("finance", _FIN_NO_DUE),
    "credit_note": ("finance", _FIN_NO_DUE),
    # projects (EM-T14e)
    "deadline": ("projects", _PROJ),
    "request": ("projects", _PROJ),
    "blocker": ("projects", _PROJ),
    "delivery": ("projects", _PROJ),
    # sales (EM-T14f)
    "lead": ("sales", _SALES),
    "quote": ("sales", _SALES),
    "order": ("sales", _SALES),
    "deal_signal": ("sales", _SALES),
    # company (EM-T14g)
    "hiring": ("company", _PROJ),
    "vendor": ("company", _PROJ),
    "legal": ("company", _PROJ),
})

#: The domain of each type. A type names one domain, so a fact carries no
#: domain of its own and the two cannot disagree.
DOMAIN_OF: MappingProxyType[str, str] = MappingProxyType(
    {t: d for t, (d, _f) in FACT_FIELDS.items()})

#: The cap of each text field, in characters (§13.3).
CAPS: MappingProxyType[str, int] = MappingProxyType({
    "title": 120, "counterpart": 120, "ref": 64, "quote": 200,
})

#: The most days between the mail of a stored fact and an equal fact with no
#: ``ref`` that still count as sent again (D-EM-77). Exactly this gap is one
#: fact. ``query_insights`` says the number in its answer.
SENT_AGAIN_DAYS = 21

#: The confidence of a scan in doubt (MIQ-9k). The levels of the extractor are
#: 0.9, 0.6 and 0.3, so no other fact has it. ⚠️ The column is REAL, so a stored
#: 0.1 is not equal to 0.1. Compare with :data:`DOUBT_BELOW`.
CONF_DOUBT = 0.1
DOUBT_BELOW = 0.2
#: A fact under this bar says "check this" (§13.5 item 7).
CHECK_BELOW = 0.5

#: The two values of ``direction``.
DIRECTIONS = frozenset({"payable", "receivable"})
# ⚠️ Both patterns go through ``fullmatch``, never ``match``. A Python ``$``
# also matches before a final newline, so ``match`` let ``"INR\n"`` reach the
# ``char(3)`` column and raise after the DELETE (review round 1 re-check).
_CURRENCY = re.compile(r"[A-Z]{3}")
#: ``<extractor>-<n>``, for example ``fin-1``. The number orders the versions.
_VERSION = re.compile(r"([a-z]+)-([0-9]{1,6})")
#: Code rounds a confidence to this many places. A REAL column raises
#: "underflow" for a value such as ``1e-50``.
_CONFIDENCE_PLACES = 2
#: An amount fits ``numeric(18,2)`` below this bound.
_AMOUNT_BOUND = Decimal("1e16")
_CENT = Decimal("0.01")
#: The cap of the sender address in the key and in ``counterpart_email``.
#: RFC 5321 allows 254 characters. A longer From line is cut, never refused.
_SENDER_CAP = 320


@dataclass(frozen=True)
class Fact:
    """One CHECKED fact. EM-T14b-1 builds it from the answer of a model,
    after the checks of §13.5 item 5. Code parsed ``amount``, ``currency``
    and ``due_on`` from ``quote``, and code set ``confidence`` (D-EM-41)."""

    fact_type: str
    title: str
    quote: str
    confidence: float
    direction: str | None = None
    counterpart: str | None = None
    ref: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    due_on: date | None = None
    #: Only :func:`doubt_scans` sets it. The row then gets :data:`CONF_DOUBT`, but
    #: not when the order has a clear row from another mail (:func:`_doubt_keys`).
    doubt: bool = False


#: The type, the amount and the currency of a fact with an amount. Two facts of
#: ONE mail are equal when these are equal, because they have one sender. The
#: values are the ones of :func:`_clean`.
Money = tuple[str, Decimal, str | None]


@dataclass(frozen=True)
class WriteResult:
    """What one :func:`write_facts` call did. ``written`` counts the rows that
    it inserted or refined. ``kept`` counts the facts with no row of their own:
    a row of ANOTHER source holds them, and it stays as it was. ``refused``
    names the check that stopped the write, and is None when the write ran.

    ``numbers`` names the facts with a number and an amount that a row of
    another mail holds now. ⚠️ Give them to the next write of the mail only AFTER
    the savepoint of this one ended well. A failed write is no proof of what the
    mail holds, so the equal fact of the text stays. The total can then be too
    high. It is not too low, because the row of the other mail stays too."""

    written: int = 0
    deleted: int = 0
    dropped: int = 0
    refused: str | None = None
    kept: int = 0
    numbers: frozenset[Money] = frozenset()


def _parse_orgs(raw: str) -> frozenset[str]:
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def insights_enabled() -> bool:
    """True when the flag is on and the bound organization is on the list.

    No tenant bound is false, also with ``*``: every Insights job binds the
    tenant of the mailbox, so a call without one is not a mailbox job. An
    empty list allows no organization.
    """
    settings = get_settings()
    if not getattr(settings, "email_insights", False):
        return False
    org = current_tenant()
    if not org:
        return False
    orgs = _parse_orgs(getattr(settings, "email_insights_orgs", "") or "")
    return ALL_ORGS in orgs or str(org) in orgs


def opt_in_sql(alias: str = "s") -> str:
    """The SQL test that Insights is ON for the mailbox of the settings row
    ``alias`` (D-EM-76, owner 2026-12-08, amends D-EM-39 and D-EM-44).

    Insights is ON by default. Only a member who chose OFF on purpose keeps
    it off: a row with a stamp in ``insights_chosen_at`` AND
    ``insights_enabled = false``. A missing row, which a LEFT JOIN reads as
    NULLs, is ON. A row with no stamp is ON, because a save of another field
    writes ``insights_enabled = false`` from the column default (migration
    657). Each reader of the opt-in uses this text, so no two readers can
    disagree. Fence: ``tests/unit/test_email_insights_job.py``.
    """
    if not alias.isidentifier():
        raise ValueError("opt_in_sql takes a plain table alias")
    return (f"({alias}.insights_chosen_at IS NULL "
            f"OR {alias}.insights_enabled IS NOT FALSE)")


#: The categories that ``clean_text`` removes: control, format, a lone
#: surrogate, private use and unassigned. A lone surrogate cannot encode to
#: UTF-8, so it would raise in the driver or in the hash (review round 1).
_DROP_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})


def clean_text(value: Any, cap: int) -> str | None:
    """``value`` with each control, format, surrogate, private-use and
    unassigned character removed, the space at each end removed, and cut to
    ``cap`` characters. None or empty is None. A cut keeps a prefix, so a
    quote that is in its source stays in it. The result always encodes to
    UTF-8."""
    if not isinstance(value, str):
        return None
    kept = "".join(
        ch for ch in value
        if ch in "\n\t" or unicodedata.category(ch) not in _DROP_CATEGORIES)
    kept = kept.strip()[:cap].strip()
    return kept or None


def _clean_amount(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        return None
    try:
        amount = Decimal(value).quantize(_CENT)
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or abs(amount) >= _AMOUNT_BOUND:
        return None
    return amount


def _clean_due(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None


def _clean(fact: Fact) -> dict[str, Any] | None:
    """The row of one fact, or None when the write path refuses it."""
    spec = FACT_FIELDS.get(getattr(fact, "fact_type", None) or "")
    if spec is None:
        return None
    domain, fields = spec
    title = clean_text(fact.title, CAPS["title"])
    quote = clean_text(fact.quote, CAPS["quote"])
    conf = fact.confidence
    if (title is None or quote is None or isinstance(conf, bool)
            or not isinstance(conf, (int, float)) or not 0 <= conf <= 1):
        return None
    row: dict[str, Any] = {
        "domain": domain, "fact_type": fact.fact_type, "title": title,
        "quote": quote,
        "confidence": round(float(conf), _CONFIDENCE_PLACES),
        "direction": None, "counterpart": None, "ref": None,
        "amount": None, "currency": None, "due_on": None,
    }
    if "direction" in fields and fact.direction in DIRECTIONS:
        row["direction"] = fact.direction
    if "counterpart" in fields:
        row["counterpart"] = clean_text(fact.counterpart, CAPS["counterpart"])
    if "ref" in fields:
        row["ref"] = clean_text(fact.ref, CAPS["ref"])
    if "amount" in fields:
        row["amount"] = _clean_amount(fact.amount)
    if ("currency" in fields and isinstance(fact.currency, str)
            and _CURRENCY.fullmatch(fact.currency)):
        row["currency"] = fact.currency
    if "due_on" in fields:
        row["due_on"] = _clean_due(fact.due_on)
    return row


def dedupe_key(row: dict[str, Any], *, message_id: str,
               counterpart_email: str | None) -> str:
    """§13.5 item 6, in lower case: ``type|ref|amount|currency|sender``.

    * With a ``ref``, the sender part is the DOMAIN of the sender address.
      One vendor that bills from ``billing@`` and ``ar@`` with one invoice
      number stays one card.
    * With no ``ref`` and an amount, the sender part is the FULL address. Two
      people at one free mail domain who each send an invoice of the same
      amount stay two cards (orchestrator decision, 2026-10-07).
      This is the BASE key. :func:`write_facts` takes the key of the group
      that the fact joins, or adds :func:`_group_suffix` (MIQ-9e).
    * With no ``ref`` and no amount, the key is ``type|message id|quote
      hash``, so a reply that quotes an invoice again gives no second card.

    The sender comes from the message row, never from a model."""
    if row["ref"] is None and row["amount"] is None:
        folded = " ".join(row["quote"].split()).lower()
        digest = hashlib.sha256(folded.encode("utf-8")).hexdigest()[:16]
        return f"{row['fact_type']}|{message_id}|{digest}".lower()
    amount = f"{row['amount']:.2f}" if row["amount"] is not None else ""
    sender = (counterpart_email or "").strip().lower()
    who = _domain_of(sender) if row["ref"] is not None else sender
    return "|".join((
        row["fact_type"], row["ref"] or "", amount, row["currency"] or "", who,
    )).lower()


# ── Two forms of one number (MIQ-9o, D-EM-79) ───────────────────────────────


#: The label words that say nothing, for each type.
_ANY_LABEL = ("no", "nr", "num", "number", "ref")
_INVOICE_LABEL = ("inv", "invno", "invoice", "tax invoice", "bill")
#: The label words of ONE type. INV-77 on a purchase order is another series, so a
#: label goes only from its own type. EM-T14f decides the sales types.
_LABELS: MappingProxyType[str, tuple[str, ...]] = MappingProxyType({
    "purchase_order": ("po", "p o", "pono", "purchase order", "order"),
    "invoice": _INVOICE_LABEL,
    "payment_request": _INVOICE_LABEL,
    "payment_confirmation": _INVOICE_LABEL,
    "credit_note": ("cn", "credit note", "credit memo"),
})
#: The longest form. One character can become 18 with NFKC.
_FORM_CAP = 128


def _run_kind(ch: str) -> str:
    """'0' for a decimal digit, 'a' for a letter, a mark or a number sign such as
    a circled one, and '' for a border."""
    if ch.isdecimal():
        return "0"
    return "a" if unicodedata.category(ch)[0] in "LMN" else ""


def number_form(fact_type: str, ref: str, *, zeros: bool = False) -> str:
    """The form of a number, only to compare it with another one of the same type
    (the table of ``mail_intelligence.md`` §6.2). Nothing stores it or shows it.
    ``zeros`` keeps the zeros at the start of a run, for two mails of two threads.

    ⚠️ Two equal forms are no proof of one order. The caller also needs an equal
    amount, currency and sender. ⚠️ The runs join with a SPACE. With no border,
    PO/2026/7 and PO/20267 are one number, and a real order is lost."""
    # NFKC writes a raised 2 as a plain one, so PO-77 with a footnote is PO-772.
    apart = "".join(f" {c} " if unicodedata.category(c) == "No" else c for c in ref)
    plain = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", apart).casefold())
    runs = []
    for kind, group in groupby(plain, _run_kind):
        run = "".join(group)
        if kind == "0":
            run = "".join(str(unicodedata.decimal(c)) for c in run)
            run = run if zeros else run.lstrip("0") or "0"
        if kind:
            runs.append(run)
    if not any(run.isdecimal() for run in runs):  # A word is no number. It stays.
        return ref.lower()[:_FORM_CAP].strip()
    labels = [label.split() for label in (*_ANY_LABEL, *_LABELS.get(fact_type, ()))]
    # A digit is always behind a label, because no label holds one.
    while cut := next((len(w) for w in labels if runs[:len(w)] == w), 0):
        runs = runs[cut:]
    return " ".join(runs)[:_FORM_CAP].strip()


# ── The vendor of a forward (MIQ-9p, D-EM-80) ───────────────────────────────


#: The words of a company name that say nothing about which company it is.
_LEGAL_WORDS = frozenset({
    "pvt", "private", "ltd", "limited", "llp", "llc", "inc", "incorporated", "corp",
    "corporation", "co", "company", "gmbh", "the", "m", "s"})


def _name_words(name: str | None) -> frozenset[str]:
    """The words of a company name with no legal word. Empty is a missing name."""
    plain = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", name or "").casefold())
    return frozenset("".join(
        c if unicodedata.category(c)[0] in "LMN" else " " for c in plain).split()) - _LEGAL_WORDS


def _names_differ(a: str | None, b: str | None) -> bool:
    """Proof that two facts name two companies. A missing name proves nothing.

    ⚠️ Two names agree when ALL the words of one are in the other. "Acme" is "Acme Pvt
    Ltd", and "Tata" is "Tata Steel". One common word is not enough: "Sharma Traders" is
    not "Sharma Steel"."""
    x, y = _name_words(a), _name_words(b)
    return bool(x and y) and not (x <= y or y <= x)


def _party(address: str | None) -> str | None:
    """The company of an address: its domain, or the address at a free-mail host."""
    address = (address or "").strip().lower()
    host = _domain_of(address)
    return (address if host in CONSUMER_DOMAINS else host) or None


def quoted_party(text: str | None, own: frozenset[str], mailbox: str | None = None) -> str | None:
    """The ONE outside party that wrote a mail that *text* quotes, or None: not known.

    ⚠️ Only for a mail of a colleague, and only to compare two rows. Any person can write
    a header. Never store the answer, log it, show it or link with it."""
    parties = {_party(a) for a in quoted_senders(text or "") or ()
               if _domain_of(a) not in own and a != mailbox}
    return parties.pop() if len(parties) == 1 else None


# ── A scan in doubt (MIQ-9k, D-EM-78) ───────────────────────────────────────


class Order(NamedTuple):
    """One fact with an amount, as :func:`doubt_scans` compares it. ``source`` is
    the id of the file, or None for the body. ``scan``: OCR read it."""

    source: str | None
    scan: bool
    fact_type: str
    ref: str | None
    amount: Decimal
    currency: str | None


def order_of(source: str | None, fact: Fact, *, scan: bool = False) -> Order | None:
    """*fact* with the values that the table gets, or None: no row, or no amount."""
    row = _clean(fact)
    if row is None or row["amount"] is None:
        return None
    return Order(source, scan, row["fact_type"], row["ref"], row["amount"], row["currency"])


#: The fewest letters and digits of a number after its prefix. PO-7 and PO-8 are
#: two orders of a new customer more often than one wrong read. So a wrong read of
#: such a short number counts two times.
_MIN_NUMBER = 2


def _core(number: str) -> int:
    """The count of the letters and digits after the prefix: 2 for ``po-77``."""
    return sum(ch.isalnum() for ch in re.sub(r"^[^0-9]*", "", number))


def _one_apart(a: str, b: str) -> bool:
    """The two texts have one length, and exactly one place differs."""
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b, strict=True)) == 1


def _number(order: Order) -> str:
    """The form of the number (:func:`number_form`). '' is no number."""
    return number_form(order.fact_type, order.ref) if order.ref else ""


def _comparable(a: Order, b: Order) -> bool:
    return (a.fact_type, a.currency) == (b.fact_type, b.currency)


def _agree(a: Order, b: Order) -> bool:
    """One order: the amounts are equal, and the numbers are not two."""
    x, y = _number(a), _number(b)
    return _comparable(a, b) and a.amount == b.amount and (not x or not y or x == y)


def _one_number(a: Order, b: Order) -> bool:
    """The two have the same number, so they are one document, whatever the amounts.
    ⚠️ Not for money that moved, because one invoice can have two payments."""
    return (_comparable(a, b) and bool(_number(a)) and _number(a) == _number(b)
            and a.fact_type not in MONEY_MOVED)


def _misread(scan: Order, partner: Order) -> bool:
    """*scan* looks like a wrong read of *partner*: only one of the two values
    differs. When the amount AND the number differ, they are two orders.

    The number as the mail wrote it counts too, not only its form. The forms of
    PO-077 and PO-177 have two lengths."""
    x, y = _number(scan), _number(partner)
    if not _comparable(scan, partner):
        return False
    if scan.amount == partner.amount:
        a, b = (scan.ref or "").lower(), (partner.ref or "").lower()
        return (min(_core(a), _core(b)) >= _MIN_NUMBER
                and (_one_apart(a, b) or _one_apart(x, y)))
    if x and y and x != y:
        return False
    return (_one_apart(f"{scan.amount:.2f}", f"{partner.amount:.2f}")
            and (scan.amount < 0) == (partner.amount < 0))


def _has_its_document(text: Order, scan: Order, known: list[Order]) -> bool:
    """Another source of the mail is the document of *text*, so *scan* is another
    order. It repeats *text*, or it gives the number of *text* with a wrong amount.
    The second one helps a scan with a number of its own only. With none, *scan* can
    be one more copy of that wrong read."""
    return any(o.source != text.source and (
        _agree(o, text) or (bool(scan.ref) and _one_number(o, text))) for o in known)


def doubt_scans(
    texts: Iterable[Order], scans: list[tuple[str | None, list[Fact]]],
) -> list[tuple[str | None, list[Fact]]]:
    """*scans* with ``doubt`` set on each fact that looks like a wrong read of the
    text of its OWN mail (the table of ``mail_intelligence.md`` §5.1).

    *texts* are the facts of the body and of the files with real words that have
    a row, or that joined one. A stored fact of a scan can be in it too
    (``Order.scan``). It is no partner. It only shows that a text fact has its
    document already.

    A scan that equals a fact of the text is not in doubt. A scan with the number of
    a fact of the text and another amount always is. The same is true when the text has
    no number, and ANOTHER file agrees with it and gives that number (MIQ-9o). For each
    other scan, a text fact with its document already proves nothing
    (:func:`_has_its_document`)."""
    texts = list(texts)
    read = [(source, fact, order_of(source, fact, scan=True))
            for source, facts in scans for fact in facts]
    known = [*texts, *(o for _s, _f, o in read if o is not None)]
    words = [t for t in texts if not t.scan]
    # ⚠️ Only a file that agrees with the text gives its number. Two scans alone say
    # nothing about each other.
    proven = [o for o in known if any(_agree(o, t) for t in words)]

    def doubt(order: Order | None) -> bool:
        if order is None or any(_agree(order, t) for t in words):
            return False
        if any(o.source != order.source and _one_number(order, o) for o in proven):
            return True
        return any(_misread(order, t) and not _has_its_document(t, order, known) for t in words)

    marked: dict[str | None, list[Fact]] = {source: [] for source, _facts in scans}
    for source, fact, order in read:
        marked[source].append(replace(fact, doubt=doubt(order)))
    return list(marked.items())


def _group_suffix(internet_message_id: str | None, received_at: datetime | None,
                  message_id: str) -> str:
    """The end of the key of a NEW group (MIQ-9e), from the mail that opens it.

    ⚠️ Never the id of our row while the mail has a Message-ID. Two mailboxes
    that hold one mail must make ONE key, because the fold of All inboxes reads
    the key. An id of the row counts the money twice."""
    own = "".join((internet_message_id or "").split())
    if own:
        return hashlib.sha256(own.encode("utf-8", "replace")).hexdigest()[:16]
    if received_at is not None:
        return received_at.astimezone(UTC).date().isoformat()
    return message_id


def _uuid_or_none(value: Any) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        return None


_MESSAGE_SQL = text(
    "SELECT lower(m.from_address->>'email') AS sender, "
    "m.internet_message_id, m.received_at "
    "FROM email_messages m "
    "WHERE m.id = CAST(:mid AS uuid) AND m.account_id = CAST(:aid AS uuid)")

# The first part of the text of some mails (MIQ-9p). ⚠️ Only of THIS mailbox.
_TEXTS_SQL = text(
    f"SELECT m.id, left(m.body_text, {HEADERS_IN}) AS body FROM email_messages m "
    "WHERE m.account_id = CAST(:aid AS uuid) AND m.id = ANY(CAST(:mids AS uuid[]))")

_FILE_SQL = text(
    "SELECT 1 FROM email_attachments "
    "WHERE id = CAST(:att AS uuid) AND message_id = CAST(:mid AS uuid)")

# D-EM-76: no settings row reads ON, so the read always gives one row.
_OPT_IN_SQL = text(
    f"SELECT {opt_in_sql('s')} AS insights_enabled, s.org_domains, "
    "(SELECT lower(m.email_address) FROM email_accounts m WHERE m.id = a.aid) AS mailbox "
    "FROM (SELECT CAST(:aid AS uuid) AS aid) a "
    "LEFT JOIN email_assistant_settings s ON s.account_id = a.aid")

# One writer of a mailbox at a time, from the lookup to the commit (MIQ-9e).
# Else two mails of one group each see no group, and each one makes a row.
_MAILBOX_LOCK_SQL = text(
    "SELECT pg_advisory_xact_lock(hashtextextended("
    "'email_insights:' || CAST(:aid AS text), 0))")

#: True for a row with a LOWER version of this extractor. The CASE keeps the
#: cast away from a version that does not match: Postgres gives no order to
#: the parts of an AND.
_OLDER = (
    "(split_part({t}.extractor_version, '-', 1) = :family "
    "AND CASE WHEN {t}.extractor_version ~ '^[a-z]+-[0-9]{{1,6}}$' "
    "THEN split_part({t}.extractor_version, '-', 2)::int < :num ELSE false END)")


#: True for a row that is not a scan in doubt (MIQ-9k). No lookup and no delete of
#: another fact may touch such a row.
_CLEAR = f"{{t}}.confidence >= {DOUBT_BELOW}"


def _same_sender(a: str, b: str) -> str:
    """The sender rule between a fact with a ``ref`` and one with none: the
    same address, or the same domain, as in the key of a fact with a ``ref``.
    At a free mail host only the address counts: two people there are two. An
    address with no host proves no company."""
    host = "substring({} from '@([^@]*)$')"
    x, y = host.format(a), host.format(b)
    return (f"({a} IS NOT DISTINCT FROM {b} OR COALESCE({x} = {y} AND {x} <> '' "
            f"AND NOT ({x} = ANY(CAST(:free AS text[]))), false))")


def _number_takes(mail: str, source: str, sender: str, thread: str) -> str:
    """True when the row ``g``, of the mail ``gm``, has a ``ref`` and takes an
    equal fact with none. The arguments are the SQL of that other fact.

    * Of the same mail: only another source. One source that gives both gives
      two facts. A ``g`` of an older version does not count, because its own
      source can still take it away.
    * Of another mail: only the same real thread, and :func:`_same_sender`. An
      empty thread id is no thread."""
    return (
        f"(g.ref IS NOT NULL AND CASE WHEN g.message_id = {mail} "
        f"THEN g.attachment_id IS DISTINCT FROM {source} "
        f"AND NOT {_OLDER.format(t='g')} "
        f"ELSE NULLIF(gm.thread_id, '') = NULLIF({thread}, '') "
        f"AND {_same_sender('g.counterpart_email', sender)} END)")


# The stored row that a fact with no ``ref`` joins (MIQ-9e, D-EM-77). The
# lowest rank wins:
#   0  its own row that the member marked. A new version must not drop a mark.
#   1  a row with a ref that takes it (_number_takes)
#   2  this thread, and this mail is in it with a gap of 0
#   3  at most ``:window`` seconds apart
#   4  one of the two mails has no date
# No rank is no match, so the fact starts a group. ``gm`` is the mail of the
# STORED row. A fact that joined before left no mail to compare with.
_GROUP = (
    "SELECT g.dedupe_key, k.rank{more} FROM email_insights g "
    "JOIN email_messages gm ON gm.id = g.message_id "
    "JOIN email_messages own ON own.id = CAST(:mid AS uuid) "
    "CROSS JOIN LATERAL (SELECT "
    "abs(EXTRACT(EPOCH FROM (gm.received_at - own.received_at))) AS gap) d "
    "CROSS JOIN LATERAL (SELECT CASE "
    "WHEN {takes} "
    "THEN 1 "
    "WHEN g.ref IS NOT NULL OR "
    "g.counterpart_email IS DISTINCT FROM CAST(:sender AS text) THEN NULL "
    "WHEN g.message_id = own.id AND g.state <> 'open' "
    "AND g.attachment_id IS NOT DISTINCT FROM CAST(:att AS uuid) THEN 0 "
    "WHEN COALESCE(NULLIF(gm.thread_id, ''), gm.id::text) "
    "   = COALESCE(NULLIF(own.thread_id, ''), own.id::text) THEN 2 "
    "WHEN d.gap <= :window THEN 3 "
    "WHEN d.gap IS NULL THEN 4 END AS rank) k "
    "WHERE g.account_id = CAST(:aid AS uuid) AND g.fact_type = :fact_type "
    "AND {clear} "
    "AND g.amount = CAST(:amount AS numeric) "
    "AND g.currency IS NOT DISTINCT FROM CAST(:currency AS char(3)) "
    "AND k.rank IS NOT NULL "
    "ORDER BY k.rank, d.gap NULLS LAST, g.created_at, g.id LIMIT {most}")


def _group_sql(more: str, most: int) -> Any:
    return text(_GROUP.format(
        more=more, most=most, clear=_CLEAR.format(t="g"),
        takes=_number_takes("own.id", "CAST(:att AS uuid)", "CAST(:sender AS text)",
                            "own.thread_id")))


#: The most rows whose text one fact reads (MIQ-9p), so the lock of the mailbox stays short.
#: When all of these rows are of other vendors, a fact with no number starts a group.
MAX_TEXTS = 20
_GROUP_SQL = _group_sql("", 1)
#: The same rows for a mail of a colleague, with what :func:`_Parties.apart` compares.
_GROUPS_SQL = _group_sql(
    ", g.message_id, g.counterpart, g.counterpart_email", MAX_TEXTS)

# The other write order: the facts with no ``ref`` came first. The STORED row
# of the key takes their place, also when this write kept it. So this removes
# only a fact that would join that row again. A row that the member marked
# stays.
_TAKEN = (
    "email_messages pm, email_insights g, email_messages gm "
    "WHERE g.account_id = CAST(:aid AS uuid) AND g.dedupe_key = :key "
    "AND gm.id = g.message_id AND pm.id = p.message_id "
    "AND p.account_id = g.account_id AND p.ref IS NULL AND p.state = 'open' "
    f"AND {_CLEAR.format(t='p')} AND {_CLEAR.format(t='g')} "
    "AND p.fact_type = g.fact_type AND p.amount = g.amount "
    "AND p.currency IS NOT DISTINCT FROM g.currency "
    f"AND {_number_takes('p.message_id', 'p.attachment_id', 'p.counterpart_email', 'pm.thread_id')}")
_DROP_UNNUMBERED_SQL = text(f"DELETE FROM email_insights p USING {_TAKEN}")
# For the row of a colleague that was there already (MIQ-9p): only the rows of THIS mail.
# ⚠️ That row took each plain fact of its thread when it came, and each later one joined it.
# So a plain fact of another mail that is still there is proven to be of another vendor.
# This mail can have no header or no name, and then it cannot see that proof again.
_DROP_HERE_SQL = text(
    f"DELETE FROM email_insights p USING {_TAKEN} AND p.message_id = CAST(:mid AS uuid)")
# For a NEW number of a colleague: the rows, for :meth:`_Parties.taken`, and the delete.
_TAKEN_SQL = text(
    "SELECT p.id, p.message_id, p.counterpart, p.counterpart_email "
    f"FROM email_insights p, {_TAKEN} "
    "ORDER BY p.message_id = CAST(:mid AS uuid) DESC, p.created_at, p.id")
_DROP_ROWS_SQL = text(
    "DELETE FROM email_insights WHERE account_id = CAST(:aid AS uuid) "
    "AND id = ANY(CAST(:ids AS uuid[])) AND state = 'open'")

#: The types that tell of money that moved. The number of such a mail can be the
#: number of the INVOICE and not its own, so three equal parts of INV-9 are one
#: key. Each mail is its own payment or refund, and the text of each later part
#: is its only trace. Every other type names one document or one debt.
#:
#: ⚠️ The job writes no sales type today. The slice of the sales types (EM-T14f)
#: must decide again for ``lead`` and ``deal_signal``.
MONEY_MOVED: tuple[str, ...] = ("payment_confirmation", "credit_note")

#: True when the stored row ``g`` of a number of this mail holds the order from
#: another mail (MIQ-9j). Then no other source of this mail needs a row for it.
#: Three rows do not:
#:
#: * A row of THIS mail. :func:`_number_takes` knows its source and its version.
#:   So one source that gives an order with and without a number keeps both, also
#:   when another source repeats the number.
#: * A row of ANOTHER person at a free mail host. The key of a number holds the
#:   domain only, so PO-1 of two customers there is one key.
#: * A type of :data:`MONEY_MOVED` of ANOTHER mail.
_HOLDS = ("(g.message_id <> CAST(:mid AS uuid) "
          f"AND {_same_sender('g.counterpart_email', 'CAST(:sender AS text)')} "
          f"AND g.fact_type <> ALL(CAST(ARRAY[{', '.join(map(repr, MONEY_MOVED))}] AS text[])))")

_HELD_SQL = text(
    "SELECT g.dedupe_key FROM email_insights g "
    "WHERE g.account_id = CAST(:aid AS uuid) "
    f"AND g.dedupe_key = ANY(CAST(:keys AS text[])) AND {_HOLDS}")

#: Each ASCII character but 1 to 9. ``translate`` removes it. Two equal forms have the
#: same digits 1 to 9 in the same order. NUL is in no text of Postgres.
_NO_DIGIT = "".join(map(chr, range(1, 128))).translate(str.maketrans("", "", "123456789"))

# The stored rows that can hold the number of a fact in ANOTHER spelling, and the one
# with its exact key (MIQ-9o). Python compares the forms. ``same`` is the sender rule
# of _HOLDS: PO-1 of two people at a free mail host is one exact key and two orders.
#
# ⚠️ Money that moved: another spelling in another mail can be a second equal part, so
# it joins inside ONE mail only.
#
# ``near``: the row is of this mail or of its real thread. An empty thread id is no
# thread. Both mails must be of this mailbox. For a row that is not near, the zeros at
# the start of a run count: INV-001 and INV-1 can be two vendors that one colleague
# forwards.
#
# The best row is first: a row of the sender, a row of this source, one that is not
# dismissed, one with a mark, the oldest. ⚠️ A row of this source goes before an older
# one, because _DELETE_OLDER_SQL removes the row that a new version does not name. A
# dismissed row goes last, because it is in no total.
#
# ``wide`` (MIQ-9p): a row of ANOTHER sender that can have the party of this mail, because
# its sender is a colleague or is that party. Python then needs the proof of
# :meth:`_Parties.together`. Never money that moved. With no known party, no row is wide.
#
# ``translate`` keeps the rows that Python reads few, also with 10,000 orders of one
# amount. LIKE goes first only because it is much faster. A number with a character
# outside ASCII always goes to Python.
_FORMS_SQL = text(
    "SELECT g.dedupe_key, g.ref, g.message_id, g.counterpart, g.counterpart_email, "
    "g.direction, k.same, k.here, w.wide, "
    "k.here OR COALESCE((SELECT NULLIF(gm.thread_id, '') = NULLIF(own.thread_id, '') "
    "FROM email_messages gm, email_messages own WHERE gm.id = g.message_id "
    "AND own.id = CAST(:mid AS uuid) AND gm.account_id = g.account_id "
    "AND own.account_id = g.account_id), false) AS near FROM email_insights g "
    "CROSS JOIN LATERAL (SELECT "
    f"{_same_sender('g.counterpart_email', 'CAST(:sender AS text)')} AS same, "
    "g.message_id = CAST(:mid AS uuid) AS here, "
    "substring(g.counterpart_email from '@([^@]*)$') AS host) k "
    "CROSS JOIN LATERAL (SELECT COALESCE(NOT k.same AND NOT k.here "
    f"AND g.fact_type <> ALL(CAST(ARRAY[{', '.join(map(repr, MONEY_MOVED))}] AS text[])) "
    "AND CAST(:party AS text) IS NOT NULL AND (k.host = ANY(CAST(:own AS text[])) "
    "OR CAST(:party AS text) IN (k.host, g.counterpart_email)), false) AS wide) w "
    "WHERE g.account_id = CAST(:aid AS uuid) AND g.ref IS NOT NULL "
    "AND g.amount = CAST(:amount AS numeric) AND g.fact_type = :fact_type "
    "AND g.currency IS NOT DISTINCT FROM CAST(:currency AS char(3)) "
    f"AND {_CLEAR.format(t='g')} "
    "AND (octet_length(g.ref) <> char_length(g.ref) OR (g.ref LIKE :in_order "
    "AND translate(g.ref, CAST(:no_digit AS text), '') = CAST(:digits AS text))) "
    "AND (g.dedupe_key = :key OR w.wide OR (k.same AND (k.here "
    f"OR g.fact_type <> ALL(CAST(ARRAY[{', '.join(map(repr, MONEY_MOVED))}] AS text[]))))) "
    "ORDER BY k.same DESC, "
    "(k.here AND g.attachment_id IS NOT DISTINCT FROM CAST(:att AS uuid)) DESC, "
    "g.state = 'dismissed', g.state = 'open', g.created_at, g.id")

# The facts of one mail with an amount, for :func:`doubt_scans`.
_ORDERS_SQL = text(
    "SELECT g.attachment_id, g.fact_type, g.ref, g.amount, g.currency, "
    f"NOT ({_CLEAR.format(t='g')}) AS doubt "
    "FROM email_insights g "
    "WHERE g.account_id = CAST(:aid AS uuid) "
    "AND g.message_id = CAST(:mid AS uuid) "
    "AND g.amount IS NOT NULL")

# The number of THIS write takes the equal facts with none of the other sources
# of its mail (MIQ-9j). Its own row is in another mail. A row that the member
# marked stays. The ``dedupe_key`` of the number is not read here, so
# the caller asks _HELD_SQL first.
_DROP_IN_MAIL_SQL = text(
    "DELETE FROM email_insights p "
    "WHERE p.account_id = CAST(:aid AS uuid) "
    "AND p.message_id = CAST(:mid AS uuid) "
    "AND p.attachment_id IS DISTINCT FROM CAST(:att AS uuid) "
    f"AND p.ref IS NULL AND p.state = 'open' AND {_CLEAR.format(t='p')} "
    "AND p.fact_type = :fact_type AND p.amount = CAST(:amount AS numeric) "
    "AND p.currency IS NOT DISTINCT FROM CAST(:currency AS char(3))")

# Same extractor, LOWER number, same message and source, and a key that this
# write does not carry again.
_DELETE_OLDER_SQL = text(
    "DELETE FROM email_insights g "
    "WHERE g.account_id = CAST(:aid AS uuid) "
    "AND g.message_id = CAST(:mid AS uuid) "
    "AND g.attachment_id IS NOT DISTINCT FROM CAST(:att AS uuid) "
    f"AND {_OLDER.format(t='g')} "
    "AND NOT (g.dedupe_key = ANY(CAST(:keys AS text[])))")

# On a conflict the first row keeps its source (message_id, attachment_id),
# its quote, its counterpart_email and the member's state. The WHERE of the
# conflict arm limits a refine to the SAME source (review round 1, P1): a fact
# of another message, or of another file, with the same key changes nothing.
# Without it, any sender who knows a key could rewrite the due date or the
# direction of a fact whose quote does not hold them (§13.5, D-EM-41).
# RETURNING counts only the rows that this write inserted or refined.
_UPSERT_SQL = text(
    "INSERT INTO email_insights (organization_id, account_id, message_id, "
    "attachment_id, domain, fact_type, direction, title, counterpart, "
    "counterpart_email, ref, amount, currency, due_on, quote, confidence, "
    "extractor_version, dedupe_key) "
    "VALUES (CAST(:org AS uuid), CAST(:aid AS uuid), CAST(:mid AS uuid), "
    "CAST(:att AS uuid), :domain, :fact_type, :direction, :title, "
    ":counterpart, :counterpart_email, :ref, :amount, :currency, :due_on, "
    ":quote, :confidence, :version, :dedupe_key) "
    "ON CONFLICT (account_id, dedupe_key) DO UPDATE SET "
    "domain = EXCLUDED.domain, fact_type = EXCLUDED.fact_type, "
    "direction = EXCLUDED.direction, title = EXCLUDED.title, "
    "counterpart = EXCLUDED.counterpart, ref = EXCLUDED.ref, "
    "amount = EXCLUDED.amount, currency = EXCLUDED.currency, "
    "due_on = EXCLUDED.due_on, confidence = EXCLUDED.confidence, "
    "extractor_version = EXCLUDED.extractor_version, updated_at = now() "
    "WHERE email_insights.message_id = EXCLUDED.message_id "
    "AND email_insights.attachment_id IS NOT DISTINCT FROM "
    "EXCLUDED.attachment_id "
    "RETURNING 1")

# ``insights_at`` is the time at which the batch READ the mail, and it never moves
# back (MIQ-9i). A file row that lands after that read is newer than the mark, so
# a later batch finds it. GREATEST ignores a NULL.
_MARK_READ_SQL = text(
    "UPDATE email_messages SET insights_at = "
    "GREATEST(insights_at, COALESCE(CAST(:read_at AS timestamptz), now())) "
    "WHERE id = CAST(:mid AS uuid) AND account_id = CAST(:aid AS uuid)")


async def lock_mailbox(db: Any, account_id: str) -> None:
    """Take the one writer lock of the mailbox, up to the end of the transaction.

    ⚠️ Call it BEFORE each other lock of the transaction (MIQ-9l). A write takes
    the row of its mail and the keys of its facts, also with no amount. A second
    writer that holds this lock can wait for one of them. The two then stop each
    other."""
    await db.execute(_MAILBOX_LOCK_SQL, {"aid": _uuid_or_none(account_id)})


def _refuse(reason: str, **ids: Any) -> WriteResult:
    _log.warning("email.insights.write_refused", reason=reason, **ids)
    return WriteResult(refused=reason)


def _money(row: dict[str, Any]) -> Money:
    return row["fact_type"], row["amount"], row["currency"]


class _Parties:
    """The parties behind the mails of one write (MIQ-9p, D-EM-80).

    ``forwarded``: the sender of this mail is a colleague, so it is not the vendor. With
    False, :meth:`apart` is always empty, and only :meth:`together` reads a text: the one
    of a colleague's mail whose row is ``wide``."""

    def __init__(self, db: Any, joins: dict[str, Any], box: Any) -> None:
        self._db, self._aid, self._mid = db, joins["aid"], joins["mid"]
        self._mailbox = box.mailbox
        extra = {normalize_domain(d) for d in box.org_domains or () if isinstance(d, str)}
        self.own = frozenset({*extra, work_domain(box.mailbox) or ""} - CONSUMER_DOMAINS - {""})
        self._quoted: dict[str, str | None] = {}
        self.forwarded = self._ours(joins["sender"])
        #: The keys of the rows of another sender that :meth:`together` proved.
        self.across: set[str] = set()
        #: The keys that a row of a colleague, or for a colleague, held before this write.
        #: Another source of this mail counts too: it took the plain facts already. One
        #: write has one fact for each order (:func:`_one_spelling`), never its own row.
        self.held_before: set[str] = set()
        self.party = None if self.forwarded else _party(joins["sender"])

    def _ours(self, sender: str | None) -> bool:
        return _domain_of(sender or "") in self.own

    async def load(self) -> None:
        """Read the vendor of this mail."""
        if self.forwarded:
            await self._read([self._mid])
            self.party = self._quoted[self._mid]

    async def _read(self, mids: Iterable[str]) -> None:
        """⚠️ A row above :data:`MAX_TEXTS`, or a mail that is not in this mailbox, has no
        known vendor. It then proves nothing."""
        want = [m for m in dict.fromkeys(mids) if m not in self._quoted][:MAX_TEXTS]
        if want:
            found = {str(r.id): r.body for r in (await self._db.execute(
                _TEXTS_SQL, {"aid": self._aid, "mids": want})).fetchall()}
            self._quoted |= {m: quoted_party(found.get(m), self.own, self._mailbox) for m in want}

    async def of_rows(self, rows: list[Any]) -> dict[Any, str | None]:
        """The party of each stored row, by the key of the row."""
        await self._read(str(r.message_id) for r in rows if self._ours(r.counterpart_email))
        return {r: self._quoted.get(str(r.message_id)) if self._ours(r.counterpart_email)
                else _party(r.counterpart_email) for r in rows}

    async def apart(self, row: dict[str, Any], rows: list[Any]) -> list[Any]:
        """The rows of *rows* that are proven to be orders of ANOTHER vendor than *row*.

        ⚠️ TWO proofs: both vendors are known and differ, and the two names differ. One
        invoice can have two headers, and it can have two names. Never of this mail."""
        if not self.forwarded or self.party is None:
            return []
        named = [r for r in rows if str(r.message_id) != self._mid
                 and _names_differ(row["counterpart"], r.counterpart)]
        theirs = await self.of_rows(named)
        return [r for r in named if theirs[r] not in (None, self.party)]

    async def taken(self, row: dict[str, Any], rows: list[Any]) -> list[Any]:
        """The plain rows of *rows* that the NEW number *row* takes.

        ⚠️ A delete with no proof loses an order with no trace, and a double shows. So a row
        above :data:`MAX_TEXTS` stays. When two of the rows are proven to be of two vendors,
        the number is not both, and it takes only the rows of its own known vendor."""
        rows = rows[:MAX_TEXTS]
        apart = await self.apart(row, rows)
        rows = [r for r in rows if r not in apart]
        if not any(_names_differ(a.counterpart, b.counterpart) for a, b in combinations(rows, 2)):
            return rows
        theirs = await self.of_rows(rows)
        if any(None not in (theirs[a], theirs[b]) and theirs[a] != theirs[b]
               and _names_differ(a.counterpart, b.counterpart) for a, b in combinations(rows, 2)):
            return [r for r in rows if str(r.message_id) == self._mid
                    or (self.party is not None and theirs[r] == self.party)]
        return rows

    async def together(self, row: dict[str, Any], rows: list[Any]) -> list[Any]:
        """*rows* with no ``wide`` row that is not proven to be the order of *row* (task
        6571). The rows of the known vendor of a colleague go first.

        ⚠️ A wrong join removes a real order with no trace, and a wrong double shows. So
        the two vendors must be known and equal, two different names stay two, and so do
        two directions: our PO-77 to a company is not the PO-77 of that company."""
        maybe = [r for r in rows if not r.wide or (
            r.direction == row["direction"] and not _names_differ(row["counterpart"], r.counterpart))]
        if self.party is None or not (self.forwarded or any(r.wide for r in maybe)):
            return maybe
        theirs = await self.of_rows(maybe)
        found = [r for r in maybe if not r.wide or theirs[r] == self.party]
        if self.forwarded:  # The sort is stable, so a row of this source stays first.
            found.sort(key=lambda r: theirs[r] != self.party)
        return found

    def free_key(self, key: str, apart: list[Any]) -> str:
        """*key*, or with its vendor when a row of ANOTHER vendor holds it.

        ⚠️ Only on that proven collision. A second mailbox can hold the key of before.
        ⚠️ A hash, because the party can be the address of a person. It needs no id of a
        row, so a new version and a second mailbox make the same key. It is never
        ``doubt``."""
        if all(r.dedupe_key != key for r in apart):
            return key
        return f"{key}|{hashlib.sha256((self.party or '').encode()).hexdigest()[:16]}"


async def _take_unnumbered(
    db: Any, numbered: list[dict[str, Any]], joins: dict[str, Any], parties: _Parties,
) -> tuple[int, frozenset[Money]]:
    """Remove each stored fact with no ``ref`` that a fact in *numbered*
    takes. The count of the removed rows, and the numbers that a row of another
    mail holds."""
    paid = [row for row in numbered if row["amount"] is not None]
    if not paid:
        return 0, frozenset()
    held = {r.dedupe_key for r in (await db.execute(_HELD_SQL, {
        **joins, "keys": [row["dedupe_key"] for row in paid]})).fetchall()}
    # _HOLDS asks for one sender. A vendor and a colleague have two (MIQ-9p).
    held |= parties.across
    gone = 0
    for row in paid:
        ids, drop = {**joins, "key": row["dedupe_key"]}, _DROP_UNNUMBERED_SQL
        if row["dedupe_key"] in parties.held_before:
            drop = _DROP_HERE_SQL
        elif parties.forwarded:
            taken = await parties.taken(row, (await db.execute(_TAKEN_SQL, ids)).fetchall())
            ids["ids"], drop = [str(r.id) for r in taken], _DROP_ROWS_SQL
        if drop is not _DROP_ROWS_SQL or ids["ids"]:
            gone += (await db.execute(drop, ids)).rowcount or 0
        if row["dedupe_key"] in held:
            gone += (await db.execute(_DROP_IN_MAIL_SQL, {
                **joins, **{k: row[k] for k in ("fact_type", "amount", "currency")},
            })).rowcount or 0
    return gone, frozenset(_money(row) for row in paid if row["dedupe_key"] in held)


async def _joined_key(
    db: Any, row: dict[str, Any], joins: dict[str, Any], msg: Any,
    numbers: Collection[Money], parties: _Parties,
) -> str | None:
    """The key of the stored row that *row* joins, or the key of a new group.
    None: a number of another source of the mail holds the order (MIQ-9j), so
    *row* gets no row. A marked row of this source goes first (rank 0)."""
    groups = (await db.execute(_GROUPS_SQL if parties.forwarded else _GROUP_SQL, {
        **{k: row[k] for k in ("fact_type", "amount", "currency")}, **joins,
        "window": SENT_AGAIN_DAYS * 86400})).fetchall()
    apart = await parties.apart(row, groups)
    group = next((g for g in groups if g not in apart), None)
    if group is not None and group.rank == 0:
        return str(group.dedupe_key)
    if _money(row) in numbers:
        return None
    if group is not None:
        return str(group.dedupe_key)
    # With no Message-ID, two mails of one day have one key.
    return parties.free_key(str(row["dedupe_key"]) + "|" + _group_suffix(
        msg.internet_message_id, msg.received_at, joins["mid"]), apart)


async def _rows_of_number(
    db: Any, row: dict[str, Any], joins: dict[str, Any], parties: _Parties,
) -> tuple[list[Any], list[Any]]:
    """The stored rows that hold the order of *row*, a fact with a number and an
    amount. The best one is first (:data:`_FORMS_SQL`). Then the rows of the same number
    that are proven to be of another vendor (MIQ-9p)."""
    form = number_form(row["fact_type"], row["ref"])
    digits = re.sub(r"[^1-9]", "", form)
    found = (await db.execute(_FORMS_SQL, {
        **{k: row[k] for k in ("fact_type", "amount", "currency")}, **joins,
        "own": sorted(parties.own), "party": parties.party,
        "key": row["dedupe_key"], "no_digit": _NO_DIGIT,
        "digits": digits, "in_order": "%" + "".join(f"{d}%" for d in digits)})).fetchall()
    far = number_form(row["fact_type"], row["ref"], zeros=True)
    found = [r for r in found if (
        number_form(row["fact_type"], r.ref) == form if r.near
        else number_form(row["fact_type"], r.ref, zeros=True) == far)]
    apart = await parties.apart(row, found)
    return await parties.together(row, [r for r in found if r not in apart]), apart


def _one_spelling(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The numbered facts of ONE source: one fact for one order (MIQ-9o), also when a
    summary and a table give the same number two times (MIQ-9p).

    ⚠️ Both spellings meet one key, and the upsert of one source replaces the fields of
    the row. "77" with no due date then takes the due date of "INV-77" away. The fact
    with a due date stays, or the overdue answer loses the order. Then the one with more
    fields stays, and else the first. A second fact would also find the row of the first
    one, as a row that was there before this write (``held_before``). No field moves to it,
    because its quote does not hold that field (D-EM-41)."""
    best: dict[tuple[Money, str], dict[str, Any]] = {}
    for row in rows:
        if row["amount"] is not None:
            order = _money(row), number_form(row["fact_type"], row["ref"])
            if order not in best or _filled(row) > _filled(best[order]):
                best[order] = row
    return [r for r in rows if r["amount"] is None or any(r is b for b in best.values())]


def _filled(row: dict[str, Any]) -> tuple[bool, int]:
    """A due date goes before any count of fields. See :func:`_one_spelling`."""
    return row["due_on"] is not None, sum(
        row[k] is not None for k in ("direction", "counterpart"))


async def _stored_key(
    db: Any, row: dict[str, Any], joins: dict[str, Any], parties: _Parties,
) -> str:
    """The key of the stored row that holds the order of *row*, or its own exact key.

    Only when a row of ANOTHER vendor holds the exact key, the key also names the vendor
    (:meth:`_Parties.free_key`).

    ⚠️ A new row never gets the FORM as its key. A second mailbox can hold the exact
    key of before, and the fold of All inboxes then counts one order two times. A
    numbered row alone never adds to the fold."""
    found, apart = await _rows_of_number(db, row, joins, parties)
    if found:
        key = str(found[0].dedupe_key)
        if found[0].wide:
            parties.across.add(key)
        if found[0].wide or parties.forwarded:
            parties.held_before.add(key)
        return key
    return parties.free_key(str(row["dedupe_key"]), apart)


async def stored_orders(db: Any, account_id: str, message_id: str) -> list[Order]:
    """The stored facts of one mail with an amount, in each ``state``. The job reads
    them for a LATE scan, because it does not read the body again. ``scan`` is True for
    a scan in doubt only, and the caller knows the other scans."""
    rows = (await db.execute(_ORDERS_SQL, {
        "aid": _uuid_or_none(account_id), "mid": _uuid_or_none(message_id)})).fetchall()
    return [Order(str(r.attachment_id) if r.attachment_id else None, r.doubt,
                  r.fact_type, r.ref, r.amount, r.currency) for r in rows]


async def _doubt_keys(
    db: Any, doubtful: list[dict[str, Any]], joins: dict[str, Any], msg: Any,
    parties: _Parties,
) -> list[dict[str, Any]]:
    """The rows of *doubtful* that stay in doubt, each with a key of its own.

    A scan whose number and amount have a clear row from another mail of the sender is
    not in doubt. It reads what is in the total already, so it is a normal repeat with
    the confidence of the extractor. That row stays as it is. It can be a scan too, so
    it does not prove the figure.

    ⚠️ The key ends with ``|doubt``, so it is never the key of a clear order. With no
    number it also names the mail (:func:`_group_suffix`), so the scan of each month
    has its own row."""
    out = [row for row in doubtful if row["ref"] is None or not any(
        (r.same or r.wide) and not r.here for r in (await _rows_of_number(db, row, joins, parties))[0])]
    for row in out:
        row["confidence"] = CONF_DOUBT
        row["dedupe_key"] += "|doubt"
        if row["ref"] is None:
            row["dedupe_key"] += "|" + _group_suffix(
                msg.internet_message_id, msg.received_at, joins["mid"])
    return out


async def write_facts(
    db: Any,
    account_id: str,
    message_id: str,
    attachment_id: str | None,
    version: str,
    facts: list[Fact],
    *,
    numbers: Collection[Money] = (),
    read_at: datetime | None = None,
) -> WriteResult:
    """Write the checked ``facts`` of one source of one message.

    ``attachment_id`` None means the body. ``version`` is the extractor
    version, for example ``fin-1``. ``db`` is a session of
    ``_tenant_session()``. The caller commits it.

    ``numbers`` is the union of ``WriteResult.numbers`` of the OTHER sources of
    this message whose writes did not fail (MIQ-9j). Never put a number of
    this source in it: one source that gives an order with and without a number
    gives two.

    ``read_at`` is the start of the session that read the mail (MIQ-9i). None is
    the time of this transaction.

    A message that is not in the mailbox, a file that is not in the message,
    or a mailbox whose member chose OFF writes nothing, and ``refused`` names
    the check. A fact that the write path refuses counts in ``dropped``.

    Raises:
        TenantUnbound: no tenant is bound to this context.
        ValueError: ``version`` is not ``<extractor>-<n>``.
    """
    org = current_tenant()
    if not org:
        raise TenantUnbound("write_facts needs the tenant of the mailbox")
    match = _VERSION.fullmatch(version or "")
    if not match:
        raise ValueError(f"extractor version {version!r} is not <name>-<n>")
    family, num = match.group(1), int(match.group(2))

    aid, mid = _uuid_or_none(account_id), _uuid_or_none(message_id)
    att = _uuid_or_none(attachment_id) if attachment_id is not None else None
    if aid is None or mid is None or (attachment_id is not None and att is None):
        return _refuse("bad_id")
    ids = {"account_id": aid, "message_id": mid, "attachment_id": att}

    # 0. Clean every fact BEFORE any SQL runs (review round 1, P2). After
    #    ``_clean`` each value fits its column: each text encodes and has no
    #    NUL, ``currency`` is exactly three letters, ``amount`` fits
    #    ``numeric(18,2)``, ``confidence`` is rounded to two places (no REAL
    #    underflow), and ``version`` matched above with ``fullmatch``. So no
    #    value can raise after the DELETE below has run in the caller's
    #    session (H-249). Fence: ``TestTheValuesFitTheirColumns``.
    cleaned = [(fact, _clean(fact)) for fact in facts]
    rows = [row for _fact, row in cleaned if row is not None]
    doubtful = [row for fact, row in cleaned
                if row is not None and fact.doubt and row["amount"] is not None]
    dropped = len(facts) - len(rows)

    # 1. The checks. RLS binds the organization; these bind the mailbox.
    msg = (await db.execute(_MESSAGE_SQL, {"mid": mid, "aid": aid})).fetchone()
    if msg is None:
        return _refuse("message_not_in_mailbox", **ids)
    if att is not None and (await db.execute(
            _FILE_SQL, {"att": att, "mid": mid})).fetchone() is None:
        return _refuse("file_not_in_message", **ids)
    box = (await db.execute(_OPT_IN_SQL, {"aid": aid})).fetchone()
    if box is None or not box.insights_enabled:
        return _refuse("not_opted_in", **ids)

    # The sender comes from the message row. The cap keeps the key of the
    # UNIQUE index far below the size that a btree entry allows.
    counterpart_email = clean_text(msg.sender, _SENDER_CAP)
    for row in rows:
        row["dedupe_key"] = dedupe_key(
            row, message_id=mid, counterpart_email=counterpart_email)
    joins = {"aid": aid, "mid": mid, "att": att, "family": family, "num": num,
             "sender": counterpart_email, "free": sorted(CONSUMER_DOMAINS)}
    parties = _Parties(db, joins, box)

    async def upsert(some: list[dict[str, Any]]) -> int:
        """One statement for each fact, so two facts with one key in one call
        meet the conflict arm and the first one stays. A conflict with a row
        of another source writes nothing, and counts in ``kept``."""
        hits = 0
        for row in some:
            hits += (await db.execute(_UPSERT_SQL, {
                **row, "org": str(org), "aid": aid, "mid": mid, "att": att,
                "counterpart_email": counterpart_email, "version": version,
            })).fetchone() is not None
        return hits

    if any(r["amount"] is not None for r in rows):
        # The job holds it already (MIQ-9l). This serves each other caller.
        await lock_mailbox(db, aid)
        await parties.load()
    # Ordered again, or sent again (MIQ-9e). The facts with a number go first,
    # because each of them can take a stored fact with none. A scan in doubt joins
    # nothing and takes nothing, so it is in neither list (MIQ-9k).
    doubtful = await _doubt_keys(db, doubtful, joins, msg, parties)
    clear = [r for r in rows if not any(r is d for d in doubtful)]
    numbered = _one_spelling([r for r in clear if r["ref"] is not None])
    plain = [r for r in clear if r["ref"] is None]
    # One lookup and one write for each (MIQ-9o).
    # ⚠️ Under the lock, or two writers with two forms both see no row.
    written = 0
    for row in numbered:
        if row["amount"] is not None:
            row["dedupe_key"] = await _stored_key(db, row, joins, parties)
        written += await upsert([row])
    deleted, held = await _take_unnumbered(db, numbered, joins, parties)
    # ⚠️ The lookup runs BEFORE the DELETE. A new version then finds its own
    # row, and the mark of the member stays.
    for row in plain:
        if row["amount"] is not None:
            row["dedupe_key"] = await _joined_key(db, row, joins, msg, numbers, parties)
    plain = [r for r in plain if r["dedupe_key"] is not None]

    # 2. The older facts of this message and source.
    deleted += (await db.execute(_DELETE_OLDER_SQL, {
        **joins, "keys": [r["dedupe_key"] for r in (*numbered, *plain, *doubtful)],
    })).rowcount or 0

    # 3. The facts with no number, and the scans in doubt (MIQ-9k).
    written += await upsert([*plain, *doubtful])
    kept = len(rows) - written

    # 4. The job read this message.
    await db.execute(_MARK_READ_SQL, {"mid": mid, "aid": aid, "read_at": read_at})

    # No log line here. The caller writes it after the commit (MIQ-9l).
    return WriteResult(written=written, deleted=deleted, dropped=dropped,
                       kept=kept, numbers=held)
