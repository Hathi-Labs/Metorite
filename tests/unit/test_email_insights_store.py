"""WS-17 EM-T14a — the Insights fact table, the migration and the write path.

Spec: ``project-docs/specs/email_app_master_plan.md`` §13.3, §13.5 items 6 and
9, and §13.9.1. Decisions D-EM-39, D-EM-41, D-EM-42 and D-EM-44.

R7 fences named here:

* ``email-insights-tenant`` (R8): org A writes a fact, and org B reads 0 rows.
  An insert with no tenant bound fails. The table OWNER, bound to org B, also
  reads 0 rows on the catalog that the migration alone leaves, so FORCE is a
  property of the migration and not only of ``generated/04_policies.sql``.
* ``email-insights-dedupe`` (R8): two writes with one dedupe key keep one row.
  The row keeps ``message_id``, ``quote``, ``counterpart_email`` and ``state``
  of the first write.
* ``email-insights-sent-again`` (R8, MIQ-9e): two equal facts with no number
  are one fact in one mail, in one thread, or at most 21 days apart. Else they
  are two. A body and a file of one mail count once.
* ``email-insights-number-again`` (R8, MIQ-9j): a number that keeps its row in
  another mail still takes the equal text of its own mail.
* ``email-insights-number-forms`` (R8, MIQ-9o): "PO 77" and "PO-77" are one order,
  with an equal type, amount, currency, mailbox and sender. A form alone never joins.
* ``email-insights-mailbox-check`` (R8): a write that names a message of
  another mailbox, or a file of another message, writes nothing. A mailbox
  that is not opted in writes nothing.
* ``email-insights-flag``: ``insights_enabled()`` is false with the flag off,
  with an empty organization list, with no tenant, and for an organization
  that the list does not name. It is the ONE reader of the two settings.
* ``email-insights-version`` (R8): a write with a newer extractor version
  deletes the older facts of that message and source, and nothing else.
* ``email-insights-cascade`` (R8): a delete of the message deletes its facts.
  A delete of the mailbox deletes its facts.
* ``email-insights-opt-in`` (R8): the column is NOT NULL with a default of
  false, and ``insights_chosen_at`` (migration 682) is nullable. D-EM-76
  (owner 2026-12-08): a mailbox with no settings row reads ``insights_enabled``
  true through the real GET handler, and only a stamped choice turns it OFF.

**R8.** The real SQL against the phase-4-promoted two-org catalog of
``test_h3_rls_promotion_rehearsal``, as the role ``acb_app_h3rls``
(NOSUPERUSER, NOBYPASSRLS). The admin engine seeds and reads the rows.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_insights_store.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import unicodedata
import uuid
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import TenantUnbound, bind_tenant, release_tenant
from gateway.db import tenant_session
from gateway.routes.email.automation import assistant as assistant_mod
from gateway.routes.email.automation import insights_store as store
from gateway.routes.email.automation.insights_store import Fact
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.r8_roles import member_of

# ``promoted`` and ``app_engine`` are fixtures, used by name, so the import is
# load-bearing even though it reads as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_LADDER = _ROOT / "infra" / "postgres"
_NUMBERED = re.compile(r"^\d+_.*\.sql$")
_MIGRATION_MARK = "CREATE TABLE IF NOT EXISTS email_insights"


def _migration() -> Path:
    """The one numbered migration that creates the table, found by content."""
    hits = [p for p in sorted(_LADDER.iterdir())
            if _NUMBERED.match(p.name)
            and _MIGRATION_MARK in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, f"want one migration that creates the table: {hits}"
    return hits[0]


def _body(path: Path) -> str:
    """The SQL of ``path`` with its comment lines removed."""
    return "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                     if not line.lstrip().startswith("--"))


def _invoice(*, ref: str | None = "INV-1", amount: Decimal | None = Decimal("100"),
             quote: str = "Invoice INV-1 for INR 100", **over: Any) -> Fact:
    fields: dict[str, Any] = {
        "fact_type": "invoice", "title": f"Invoice {ref}", "quote": quote,
        "confidence": 0.9, "direction": "payable", "counterpart": "Acme",
        "ref": ref, "amount": amount, "currency": "INR",
        "due_on": date(2026, 11, 1),
    }
    fields.update(over)
    return Fact(**fields)


# ── hermetic: the vendor of a forward (WS-MIQ MIQ-9p, tasks 6793 and 6571) ───


def _from(address: str, name: str = "N") -> str:
    """The text of a mail that forwards a mail of *address*."""
    return f"FYI\n\nFrom: {name} <{address}>\nSent: Monday\nTo: asha@own.test\n\nInvoice"


class TestTheVendorOfAForward:
    """``email-insights-vendor-of-a-forward`` (D-EM-80)."""

    @pytest.mark.parametrize(("one", "two", "differ"), [
        ("Acme", "Acme Pvt Ltd", False), ("ACME PVT. LTD.", "M/s Acme", False),
        ("Acme Corporation", "Acme Incorporated", False), ("Corporation", "Acme", False),
        ("A.B. Traders", "AB Traders", True), ("L&T", "Larsen & Toubro", True),
        ("Tata", "Tata Steel", False), ("Tata Steel Limited", "Tata Motors Ltd", True),
        ("Sharma Traders", "Sharma Steel", True), ("Acme", "Brown", True),
        ("Apex Logistics", "Mr Sharma", True), ("Acme", None, False), (None, None, False),
        ("Pvt Ltd", "Acme", False), ("", "Acme", False), ("The Company", "Acme", False),
        ("\uff21cme", "acme", False), ("Stra\u00dfe GmbH", "STRASSE", False),
        ("\u0936\u0930\u094d\u092e\u093e", "\u0936\u0930\u094d\u092e\u093e Steel", False),
        ("\u0936\u0930\u094d\u092e\u093e", "\u0935\u0930\u094d\u092e\u093e", True)])
    def test_the_table_of_the_names(self, one, two, differ):
        assert store._names_differ(one, two) is store._names_differ(two, one) is differ

    @pytest.mark.parametrize(("body", "want"), [
        (_from("a@acme.test"), "acme.test"), (_from("asha@own.test"), None),
        (_from("a@acme.test") + "\n" + _from("b@ACME.test"), "acme.test"),
        (_from("a@acme.test") + "\n" + _from("ravi@own.test"), "acme.test"),
        (_from("a@acme.test") + "\n" + _from("b@brown.test"), None),
        (_from("a@acme.test") + "\nFrom: Bill Brown\nSent: x", None),
        (_from("Ravi@Gmail.com"), "ravi@gmail.com"),
        (_from("ravi@gmail.com") + "\n" + _from("priya@gmail.com"), None),
        # The member has a free-mail mailbox too, and its address is no vendor.
        (_from("a@acme.test") + "\n" + _from("me@gmail.com"), "acme.test"),
        ("Invoice of a@acme.test", None), ("", None), (None, None)])
    def test_the_one_outside_party(self, body, want):
        assert store.quoted_party(body, frozenset({"own.test"}), "me@gmail.com") == want


# ── hermetic: a scan in doubt (WS-MIQ MIQ-9k, task 6595) ─────────────────────

_PO, _PAID, _ASK = "purchase_order", "payment_confirmation", "payment_request"


def _said(ref: str | None, amount: str | None, kind: str = _PO, cur: str | None = "INR") -> Fact:
    return _invoice(ref=ref, amount=amount and Decimal(amount), fact_type=kind, currency=cur)


def _doubts(texts: dict[str | None, list[Fact]], scans: dict[str, list[Fact]],
            stored: dict[str, list[Fact]] | None = None) -> list[bool]:
    """The mark of each scan fact. *stored* are rows of older scans."""
    known = [o for src, facts in texts.items() for f in facts if (o := store.order_of(src, f))]
    known += [store.order_of(src, f, scan=True) for src, facts in (stored or {}).items()
              for f in facts]
    out = store.doubt_scans(known, list(scans.items()))
    assert [src for src, _facts in out] == list(scans)
    return [f.doubt for _src, facts in out for f in facts]


class TestTheDoubt:
    """``email-insights-scan-in-doubt``: the table of ``mail_intelligence.md`` §5.1.
    One case for each row, and its edges."""

    @pytest.mark.parametrize(("body", "scan", "want"), [
        # The scan agrees with the text.
        ((None, "5000"), (None, "5000"), False),
        (("PO-77", "5000"), ("po-77", "5000"), False),
        ((None, "5000"), ("PO-77", "5000"), False),
        (("PO-77", "5000"), (None, "5000"), False),
        # Only the amount differs, by one digit.
        ((None, "5000"), (None, "6000"), True),
        (("PO-77", "5000"), ("PO-77", "6000"), True),
        (("PO-77", "5000"), (None, "6000"), True),
        ((None, "5000"), ("PO-77", "6000"), True),
        ((None, "5000.10"), (None, "5000.70"), True),
        ((None, "5000", _PAID), (None, "6000", _PAID), True),
        (("INV-9", "5000", _PAID), ("INV-9", "6000", _PAID), True),
        # Two digits, or a lost digit, and no equal number.
        ((None, "5000"), (None, "6100"), False),
        ((None, "5000"), (None, "500"), False),
        ((None, "5000"), ("PO-77", "50000"), False),
        ((None, "15.00"), (None, "-5.00"), False),
        # One number with another amount of any size, but not for money that moved.
        (("PO-77", "5000"), ("PO-77", "50000"), True),
        (("PO-77", "5000"), ("PO-77", "50.00"), True),
        (("INV-9", "2000", _ASK), ("INV-9", "35000", _ASK), True),
        (("INV-9", "2000", _PAID), ("INV-9", "35000", _PAID), False),
        (("INV-9", "2000", "credit_note"), ("INV-9", "35000", "credit_note"), False),
        # Only the number differs, by one character, and it has four or more.
        (("PO-77", "5000"), ("PO-71", "5000"), True),
        (("INV-204", "5000", _PAID), ("INV-205", "5000", _PAID), True),
        (("PO-77", "5000"), ("PO-81", "5000"), False),
        (("PO-77", "5000"), ("PO-7", "5000"), False),
        # The prefix does not count: PO-7 has one digit, and PO-77 has two.
        (("PO-7", "5000"), ("PO-8", "5000"), False),
        (("P-10", "5000"), ("P-11", "5000"), True),
        (("INV/2026/0041", "5000"), ("INV/2026/0047", "5000"), True),
        # The amount and the number both differ: two orders.
        (("PO-77", "5000"), ("PO-71", "6000"), False),
        # Two forms of one number (MIQ-9o).
        (("PO 77", "5000"), ("PO-77", "6000"), True),
        (("PO 77", "5000"), ("77", "50000"), True),
        (("PO 77", "5000"), ("PO-77", "5000"), False),
        (("77", "5000"), ("PO-0077", "5000"), False),
        (("INV 9", "2000", _PAID), ("INV-9", "35000", _PAID), False),
        # One character on the number as it is, or on its form.
        (("PO-077", "5000"), ("PO-177", "5000"), True),
        (("PO 77", "5000"), ("71", "5000"), True),
        (("PO 7", "5000"), ("8", "5000"), False),
        # Another type or another currency, and a fact with no amount.
        ((None, "5000"), (None, "6000", "invoice"), False),
        ((None, "5000"), (None, "6000", _PO, "USD"), False),
        ((None, "5000", _PO, None), (None, "6000", _PO, None), True),
        (("PO-77", None), ("PO-77", "6000"), False),
        (("PO-77", "5000"), ("PO-77", None), False),
    ])
    def test_the_table_of_the_doubt(self, body, scan, want):
        for source in (None, "words"):  # The body, or a file with real words.
            assert _doubts({source: [_said(*body)]}, {"s": [_said(*scan)]}) == [want]

    def test_two_real_orders_are_no_doubt(self):
        five, six = _said(None, "5000"), _said(None, "6000")
        # The text gives both. Then the scan agrees with one of them.
        assert _doubts({None: [five, six]}, {"s": [six]}) == [False]
        # The order of the text has its document: a file with words, or a scan.
        assert _doubts({None: [five], "w": [five]}, {"s": [six]}) == [False]
        assert _doubts({None: [five], "w": [_said("PO-77", "5000")]}, {"s": [six]}) == [False]
        assert _doubts({None: [five], "w": [five]}, {"s": [_said("PO-77", "6000")]}) == [False]
        seven = _said("PO-77", "5000")
        assert _doubts({None: [seven], "w": [seven]}, {"s": [_said("PO-71", "5000")]}) == [False]
        assert _doubts({None: [five]}, {"s": [five], "t": [six]}) == [False, False]
        assert _doubts({None: [five]}, {"s": [six, five]}) == [False, False]
        # A file for another order is no document of this one.
        assert _doubts({None: [five], "w": [_said(None, "90")]}, {"s": [six]}) == [True]
        # One source that gives an order two times has no second document.
        assert _doubts({None: [five, five]}, {"s": [six]}) == [True]

    def test_the_same_number_is_always_a_doubt(self):
        """Review of 13c6261c00, P1. One number with two amounts is one document, also
        when another source repeats the fact of the text."""
        five, seven, bad = _said(None, "5000"), _said("PO-77", "5000"), _said("PO-77", "6000")
        assert _doubts({None: [five], "w": [seven]}, {"s": [bad]}) == [True]
        assert _doubts({None: [seven], "w": [seven]}, {"s": [bad]}) == [True]
        assert _doubts({None: [seven]}, {"s": [seven], "t": [bad]}) == [False, True]
        assert _doubts({None: [seven], "w": [five]}, {"s": [_said("PO-77", "50")]}) == [True]
        # A payment of one invoice, beside the advice of another one.
        paid = _said("INV-9", "5000", _PAID)
        assert _doubts({None: [paid], "w": [paid]}, {"s": [_said("INV-9", "6000", _PAID)]}) \
            == [False]

    def test_a_wrong_amount_is_the_document_of_its_number(self):
        """The body and a bad scan give INV-1001. So the scan of INV-1002 is a second
        order. A scan with no number can be one more copy of the bad one."""
        body = _said("INV-1001", "5000")
        bad, second = _said("INV-1001", "6000"), _said("INV-1002", "5000")
        assert _doubts({None: [body]}, {"s": [bad], "t": [second]}) == [True, False]
        assert _doubts({None: [body]}, {"s": [second], "t": [bad]}) == [False, True]
        assert _doubts({None: [body]}, {"t": [second]}, stored={"s": [bad]}) == [False]
        assert _doubts({None: [body]}, {"s": [bad], "t": [_said(None, "6000")]}) == [True, True]
        assert _doubts({None: [body]}, {"t": [second]}) == [True]

    def test_a_scan_with_the_number_of_a_good_scan(self):
        """MIQ-9o. The text gives no number. One scan agrees with it and gives PO-77, so
        PO-77 with another amount is one more copy of that document."""
        five, good, bad = _said(None, "5000"), _said("PO-77", "5000"), _said("PO 77", "6000")
        assert _doubts({None: [five]}, {"s": [good], "t": [bad]}) == [False, True]
        assert _doubts({None: [five]}, {"t": [bad], "s": [good]}) == [True, False]
        assert _doubts({None: [five]}, {"s": [good], "t": [_said("77", "50")]}) == [False, True]
        assert _doubts({None: [five]}, {"t": [bad]}, stored={"s": [good]}) == [True]
        # One file that gives the number with two amounts says both on purpose.
        assert _doubts({None: [five]}, {"s": [good, bad]}) == [False, False]
        # Another number, another type, and two payments of one invoice.
        assert _doubts({None: [five]}, {"s": [good], "t": [_said("PO-78", "6000")]}) \
            == [False, False]
        assert _doubts({None: [five]}, {"s": [good], "t": [_said("77", "6000", "invoice")]}) \
            == [False, False]
        for kind in (_PAID, "credit_note"):
            assert _doubts({None: [_said(None, "5000", kind)]}, {
                "s": [_said("INV-9", "5000", kind)], "t": [_said("INV 9", "6000", kind)]}) \
                == [False, False]
        # A good scan that does not agree with the text, and no text at all.
        assert _doubts({None: [_said(None, "90")]}, {"s": [good], "t": [bad]}) == [False, False]
        assert _doubts({}, {"s": [good], "t": [bad]}) == [False, False]
        assert _doubts({}, {"t": [bad]}, stored={"s": [good]}) == [False]
        # The text gives both amounts.
        assert _doubts({None: [five, _said(None, "6000")]}, {"s": [good], "t": [bad]}) \
            == [False, False]

    def test_a_scan_with_no_partner_is_as_today(self):
        five, six = _said(None, "5000"), _said(None, "6000")
        assert _doubts({}, {"s": [six]}) == [False]
        # Two scans say nothing about each other.
        assert _doubts({}, {"s": [five], "t": [six]}) == [False, False]
        # A stored scan is no partner, and it is a document of the order.
        assert _doubts({}, {"t": [six]}, stored={"s": [five]}) == [False]
        assert _doubts({None: [five]}, {"t": [six]}, stored={"s": [five]}) == [False]

    def test_the_fact_keeps_its_values(self):
        """The mark is the only change, and a bad fact goes on as it is. The writer
        gives the level, because it knows the rows of the other mails."""
        scan, bad = _said("PO-77", "6000"), _invoice(title=" ")
        ((src, facts),) = store.doubt_scans(
            [store.order_of(None, _said("PO-77", "5000"))], [("s", [scan, bad])])
        assert src == "s" and facts[1] == bad
        assert facts[0] == replace(scan, doubt=True) and scan.doubt is False
        assert store._clean(facts[0]) == store._clean(scan)

    def test_the_mark_has_its_own_level(self):
        from gateway.routes.email.automation import insights_extract as extract
        levels = (extract.CONF_CUT, extract.CONF_PART, extract.CONF_FULL)
        assert store.CONF_DOUBT < store.DOUBT_BELOW < min(levels) < store.CHECK_BELOW


# ── hermetic: two forms of one number (WS-MIQ MIQ-9o, task 6790) ─────────────


class TestTheForm:
    """``email-insights-number-forms``: the table of ``mail_intelligence.md`` §6.2."""

    @pytest.mark.parametrize(("ref", "want"), [
        # A label and a separator say nothing.
        *((ref, "77") for ref in (
            "PO-77", "PO77", "PO 77", "po/77", "P.O. 77", "PO No. 77", "PO#77", "PONo77", "PO - 77",
            "Purchase Order No: 77", "Order Ref. 77", "#77", "77", "№ 77", "PO№77", "0077",
            "PO-0077", "PO\n77", "PO_77", "(77)")),
        # The digits of other scripts.
        *((ref, "77") for ref in ("\u0667\u0667", "\u096d\u096d", "\uff17\uff17", "\uff30\uff2f\uff0d\uff17\uff17")),
        # A label of another type is another series.
        ("INV-77", "inv 77"), ("SO-77", "so 77"), ("WO-77", "wo 77"),
        # A border stays, and a zero at the start of a run goes.
        ("PO/2026/7", "2026 7"), ("PO/2026-7", "2026 7"), ("PO/2026/07", "2026 7"),
        ("PO/20267", "20267"), ("PO-7-70", "7 70"), ("PO-77-0", "77 0"), ("PO-0", "0"),
        ("PO-000", "0"), ("PO-770", "770"),
        ("2026/27/001", "2026 27 1"), ("2026-27/1", "2026 27 1"), ("26-27/001", "26 27 1"),
        ("202627001", "202627001"),
        # A suffix, a revision and a date can be a second order.
        ("PO-77A", "77 a"), ("PO-77-A", "77 a"), ("PO-77/1", "77 1"), ("PO-77 Rev 1", "77 rev 1"),
        ("PO-77 dt 12.12.2026", "77 dt 12 12 2026"), ("SRT/PO/77", "srt po 77"),
        # No guess about a letter that looks the same.
        ("\u0420\u041e-77", "\u0440\u043e 77"),
        # A raised digit is a footnote or a part. It never makes PO-772.
        ("PO-77²", "77 2"), ("PO-77❶", "77 ❶"), ("PO-77❷", "77 ❷"), ("PO-7½", "7 1 2"),
        # A word is no number, so the text stays.
        ("#", "#"), ("PO", "po"), ("No.", "no."), ("T.B.D", "t.b.d"), ("T B D", "t b d"),
        ("Verbal order", "verbal order"),
    ])
    def test_the_table_of_the_forms(self, ref, want):
        assert store.number_form(_PO, ref) == want

    @pytest.mark.parametrize(("kind", "ref", "want"), [
        *((kind, ref, "9") for kind in ("invoice", _ASK, _PAID) for ref in (
            "INV-9", "INV 9", "INV009", "Invoice No. 9", "Tax Invoice #9", "Bill 9", "InvNo9")),
        *(("credit_note", ref, "9") for ref in ("CN-9", "Credit Note 9", "Credit Memo No 9")),
        ("invoice", "PO-9", "po 9"), ("invoice", "CN-9", "cn 9"), ("credit_note", "INV-9", "inv 9"),
        # The sales types lose the neutral words only (EM-T14f decides).
        ("quote", "Q-9", "q 9"), ("quote", "No. 9", "9"), ("order", "PO-9", "po 9"),
    ])
    def test_a_label_goes_from_its_own_type(self, kind, ref, want):
        assert store.number_form(kind, ref) == want

    def test_each_type_with_a_label_is_a_type(self):
        assert set(store._LABELS) <= set(store.FACT_FIELDS)

    def test_the_form_is_stable_for_random_text(self):
        rng = random.Random(6790)
        near = "PO po No INV #-/. 0077 ٧७７²½❶Ⅳ〇一№ﷺİßK\n\t"
        for n in range(20_000):
            pool = near if n % 2 else None
            ref = "".join(rng.choice(pool) if pool else chr(rng.randrange(0x30000))
                          for _ in range(rng.randint(1, 64)))
            kind = rng.choice(sorted(store.FACT_FIELDS))
            form = store.number_form(kind, ref)
            assert len(form) <= 128, ascii(ref)
            assert store.number_form(kind, form) == form, ascii(ref)
            kept = store.number_form(kind, ref, zeros=True)
            assert len(kept) <= 128 and store.number_form(kind, kept, zeros=True) == kept
            # The filter of the SQL keeps each ASCII number with an equal form.
            clean = store.clean_text(ref, 64)
            if clean and clean.isascii():
                digits = clean.translate(dict.fromkeys(map(ord, store._NO_DIGIT)))
                assert digits == re.sub("[^1-9]", "", store.number_form(kind, clean)), ascii(ref)

    @pytest.mark.parametrize(("ref", "want"), [
        ("PO-77", "77"), ("PO 77", "77"), ("0077", "0077"), ("PO-0077", "0077"), ("PO-077", "077"),
        ("PO/2026/07", "2026 07"), ("A00B1", "a 00 b 1"), ("A0B1", "a 0 b 1"),
        ("\u0660\u0667", "07"), ("PO-000", "000"), ("T.B.D", "t.b.d")])
    def test_the_form_with_its_zeros(self, ref, want):
        """For two mails of two threads."""
        assert store.number_form(_PO, ref, zeros=True) == want

    def test_one_character_can_be_long(self):
        assert unicodedata.normalize("NFKC", "ﷺ" * 64) and len(
            store.number_form(_PO, "1" + "ﷺ" * 63)) <= 128


# ── hermetic ─────────────────────────────────────────────────────────────────


class TestTheMigrationText:
    def test_it_forces_rls_with_a_check(self):
        body = " ".join(_body(_migration()).split())
        assert "ALTER TABLE email_insights ENABLE ROW LEVEL SECURITY" in body
        assert "ALTER TABLE email_insights FORCE ROW LEVEL SECURITY" in body
        assert "WITH CHECK (organization_id =" in body
        assert "current_setting(''app.tenant_id'', true)" in body

    def test_the_cascading_file_key_has_an_index(self):
        """Review round 1, P2: a referential action bypasses RLS, so with no
        index each delete of an attachment scans every organization."""
        body = " ".join(_body(_migration()).split())
        assert ("CREATE INDEX IF NOT EXISTS idx_email_insights_attachment ON "
                "email_insights (attachment_id) WHERE attachment_id IS NOT NULL"
                ) in body

    def test_it_is_expand_only(self):
        body = _body(_migration()).upper()
        # R6: no rename, no drop of a table or a column, and no rewrite of a
        # row. The DROP POLICY IF EXISTS of the RLS block is not a drop of data.
        for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "UPDATE EMAIL",
                     "DELETE FROM"):
            assert word not in body, word

    def test_the_new_columns_are_nullable_or_have_a_constant_default(self):
        body = " ".join(_body(_migration()).split())
        assert "ADD COLUMN IF NOT EXISTS insights_at TIMESTAMPTZ;" in body
        assert ("ADD COLUMN IF NOT EXISTS insights_tries SMALLINT NOT NULL "
                "DEFAULT 0") in body
        assert ("ADD COLUMN IF NOT EXISTS insights_enabled BOOLEAN NOT NULL "
                "DEFAULT false") in body


class TestTheFlag:
    """``email-insights-flag``."""

    ORG = "11111111-1111-1111-1111-111111111111"

    def _enabled(self, monkeypatch, *, on: bool, orgs: str, org: str | None) -> bool:
        settings = get_settings()
        monkeypatch.setattr(settings, "email_insights", on, raising=False)
        monkeypatch.setattr(settings, "email_insights_orgs", orgs, raising=False)
        token = bind_tenant(org) if org else None
        try:
            return store.insights_enabled()
        finally:
            release_tenant(token)

    def test_the_defaults_are_off(self):
        fresh = type(get_settings())()
        assert fresh.email_insights is False
        assert fresh.email_insights_orgs == ""

    @pytest.mark.parametrize(("on", "orgs", "org", "expected"), [
        (False, "*", ORG, False),                 # the flag is off
        (True, "", ORG, False),                   # an empty list
        (True, " , ", ORG, False),                # only commas
        (True, "22222222-2222-2222-2222-222222222222", ORG, False),  # not named
        (True, "*", None, False),                 # no tenant, also with *
        (True, f" {ORG} ", ORG, True),            # named
        (True, f"x,{ORG}", ORG, True),            # named in a list
        (True, "*", ORG, True),                   # every organization
    ], ids=["off", "empty", "commas", "other-org", "no-tenant", "named",
            "in-list", "star"])
    def test_the_answer(self, monkeypatch, on, orgs, org, expected):
        assert self._enabled(monkeypatch, on=on, orgs=orgs, org=org) is expected

    def test_insights_enabled_is_the_one_reader(self):
        """No other module under ``apps/`` or ``packages/`` names the two
        settings, so a second reader cannot drift from this one."""
        allowed = {
            _ROOT / "packages/acb_common/acb_common/settings.py",
            _ROOT / "packages/acb_common/acb_common/flag_registry.py",
            _ROOT / "apps/services/gateway/gateway/routes/email/automation/"
                    "insights_store.py",
        }
        # A read of either setting: the attribute, its env name, or a
        # getattr by name. The table name, in SQL text or in a list of
        # tables such as the member purge map, matches none of these.
        reads = re.compile(
            r"email_insights_orgs|[\"']EMAIL_INSIGHTS(_ORGS)?[\"']"
            r"|\.email_insights\b|getattr\([^)]*[\"']email_insights[\"']")
        readers = set()
        for root in (_ROOT / "apps", _ROOT / "packages"):
            for path in root.rglob("*.py"):
                if ".venv" in path.parts or "node_modules" in path.parts:
                    continue
                if reads.search(path.read_text(encoding="utf-8", errors="replace")):
                    readers.add(path)
        assert readers <= allowed, sorted(str(p) for p in readers - allowed)


class TestTheWritePathTrustsNoField:
    """The write path refuses an unknown type, drops a field outside the
    type, and cuts each text to its cap (§13.3, §13.4)."""

    def test_an_unknown_type_is_refused(self):
        assert store._clean(_invoice(fact_type="bonus")) is None

    def test_every_type_names_a_known_domain(self):
        assert set(store.DOMAIN_OF.values()) == set(store.DOMAINS)

    def test_a_field_outside_the_type_is_dropped(self):
        fact = Fact(fact_type="deadline", title="Ship it", quote="by 1 Nov 2026",
                    confidence=0.9, direction="payable", amount=Decimal("5"),
                    currency="INR", due_on=date(2026, 11, 1))
        row = store._clean(fact)
        assert row is not None and row["domain"] == "projects"
        assert (row["direction"], row["amount"], row["currency"]) == (None, None, None)
        assert row["due_on"] == date(2026, 11, 1)

    def test_a_confirmation_has_no_due_date(self):
        row = store._clean(_invoice(fact_type="payment_confirmation"))
        assert row is not None and row["due_on"] is None

    @pytest.mark.parametrize("over", [
        {"confidence": 1.5}, {"confidence": -0.1}, {"confidence": True},
        {"confidence": "0.9"}, {"title": "  "}, {"quote": ""}, {"quote": None},
    ], ids=["conf-high", "conf-low", "conf-bool", "conf-str", "no-title",
            "no-quote", "none-quote"])
    def test_a_fact_with_a_bad_required_field_is_refused(self, over):
        assert store._clean(_invoice(**over)) is None

    @pytest.mark.parametrize(("over", "field"), [
        ({"amount": 100.5}, "amount"),          # a float is a model number
        ({"amount": True}, "amount"),
        ({"amount": Decimal("1e17")}, "amount"),
        ({"amount": Decimal("NaN")}, "amount"),
        ({"currency": "inr"}, "currency"),
        ({"currency": "RUPEES"}, "currency"),
        ({"direction": "owed"}, "direction"),
        ({"due_on": "2026-11-01"}, "due_on"),
    ], ids=["float", "bool", "too-big", "nan", "lower", "long", "direction",
            "date-str"])
    def test_a_bad_optional_field_is_dropped(self, over, field):
        row = store._clean(_invoice(**over))
        assert row is not None and row[field] is None

    def test_each_text_is_cut_and_cleaned(self):
        row = store._clean(_invoice(
            title="T" * 300, counterpart="C" * 300, ref="R" * 100,
            quote="Q​\x07" + "q" * 300))
        assert row is not None
        assert len(row["title"]) == 120 and len(row["counterpart"]) == 120
        assert len(row["ref"]) == 64 and len(row["quote"]) == 200
        assert row["quote"].startswith("Qq")
        assert row["amount"] == Decimal("100.00")

    @pytest.mark.parametrize(("raw", "want"), [
        ("Invoice \ud800", "Invoice"),            # a lone high surrogate (Cs)
        ("\udfffInvoice", "Invoice"),             # a lone low surrogate (Cs)
        ("Invoice", "Invoice"),             # private use (Co)
        ("Inv͸oice", "Invoice"),             # unassigned (Cn)
        ("Inv\x00oice", "Invoice"),               # NUL, which Postgres refuses
        ("\ud800", None),                         # nothing is left
    ], ids=["high", "low", "private", "unassigned", "nul", "empty"])
    def test_clean_text_keeps_only_text_that_encodes(self, raw, want):
        """Review round 1, P2: a lone surrogate raised in the driver or in the
        hash, after the DELETE had run."""
        got = store.clean_text(raw, 200)
        assert got == want
        if got is not None:
            got.encode("utf-8")

    def test_every_text_field_of_a_clean_row_encodes(self):
        row = store._clean(_invoice(
            title="T\ud800", counterpart="C\udc00", ref="R\ud83d", quote="Q\udfff"))
        assert row is not None
        for field in ("title", "counterpart", "ref", "quote"):
            row[field].encode("utf-8")
        store.dedupe_key(row, message_id="m", counterpart_email="a@b.test")


class TestTheDedupeKey:
    def test_the_key_names_type_ref_amount_currency_and_sender_domain(self):
        row = store._clean(_invoice(ref="INV-9", amount=Decimal("1250.5")))
        assert store.dedupe_key(
            row, message_id="m-1", counterpart_email="Billing@Acme.TEST",
        ) == "invoice|inv-9|1250.50|inr|acme.test"

    def test_no_ref_uses_the_full_sender_address(self):
        """Review round 1, P2 (orchestrator decision, 2026-10-07). Two people
        at one free mail domain stay two keys. With a ref, one vendor that
        bills from two addresses stays one key."""
        row = store._clean(_invoice(ref=None, amount=Decimal("5000")))
        ravi = store.dedupe_key(row, message_id="m", counterpart_email="Ravi@Gmail.com")
        priya = store.dedupe_key(row, message_id="m", counterpart_email="priya@gmail.com")
        assert ravi == "invoice||5000.00|inr|ravi@gmail.com"
        assert priya == "invoice||5000.00|inr|priya@gmail.com"
        with_ref = store._clean(_invoice(ref="INV-1"))
        assert store.dedupe_key(
            with_ref, message_id="m", counterpart_email="billing@vendor.test",
        ) == store.dedupe_key(
            with_ref, message_id="n", counterpart_email="ar@vendor.test")

    def test_no_ref_and_no_amount_uses_the_message_and_the_quote(self):
        row = store._clean(_invoice(ref=None, amount=None, quote="Pay  us\nsoon"))
        key = store.dedupe_key(row, message_id="M-1", counterpart_email=None)
        same = store.dedupe_key(
            store._clean(_invoice(ref=None, amount=None, quote="pay us soon")),
            message_id="M-1", counterpart_email=None)
        assert key.startswith("invoice|m-1|") and key == same


class TestTheValuesFitTheirColumns:
    """Review round 1 re-check (P3-a). Each value that ``_clean`` and the
    version check pass fits its column, so nothing raises after the DELETE."""

    @pytest.mark.parametrize("currency", ["INR\n", "INR ", "\nINR", "IN", "INRR"])
    def test_a_currency_that_is_not_exactly_three_letters_is_dropped(self, currency):
        row = store._clean(_invoice(currency=currency))
        assert row is not None and row["currency"] is None

    @pytest.mark.parametrize("version", ["fin-2\n", "fin-2 ", "\nfin-2"])
    async def test_a_version_with_a_newline_raises(self, version):
        token = bind_tenant(str(uuid.uuid4()))
        try:
            with pytest.raises(ValueError):
                await store.write_facts(None, "a", "m", None, version, [])
        finally:
            release_tenant(token)

    @pytest.mark.parametrize(("conf", "want"), [
        (1e-50, 0.0), (0.004, 0.0), (0.006, 0.01), (0.899999, 0.9), (1, 1.0),
    ])
    def test_a_confidence_is_rounded_to_two_places(self, conf, want):
        row = store._clean(_invoice(confidence=conf))
        assert row is not None and row["confidence"] == want


class TestTheGuardsBeforeTheDatabase:
    async def test_no_tenant_raises_before_any_sql(self):
        with pytest.raises(TenantUnbound):
            await store.write_facts(None, "a", "m", None, "fin-1", [])

    async def test_every_fact_is_cleaned_before_any_sql(self, monkeypatch):
        """Review round 1, P2: no value may raise after the DELETE. So the
        clean runs first, and a failure there leaves the session untouched."""
        calls: list[str] = []

        class _Db:
            async def execute(self, sql, params=None):
                calls.append(str(sql))
                raise AssertionError("SQL ran before the facts were cleaned")

        def _boom(fact):
            raise RuntimeError("clean failed")

        monkeypatch.setattr(store, "_clean", _boom)
        token = bind_tenant(str(uuid.uuid4()))
        try:
            with pytest.raises(RuntimeError, match="clean failed"):
                await store.write_facts(
                    _Db(), str(uuid.uuid4()), str(uuid.uuid4()), None, "fin-1",
                    [_invoice()])
        finally:
            release_tenant(token)
        assert calls == []

    @pytest.mark.parametrize("version", ["fin", "FIN-1", "fin-x", "fin-1234567", ""])
    async def test_a_bad_version_raises(self, version):
        token = bind_tenant(str(uuid.uuid4()))
        try:
            with pytest.raises(ValueError):
                await store.write_facts(None, "a", "m", None, version, [])
        finally:
            release_tenant(token)


# ── R8 helpers ───────────────────────────────────────────────────────────────


def _assert_non_priv(engine) -> None:
    with engine.connect() as c:
        row = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).one()
    assert (row.rolsuper, row.rolbypassrls) == (False, False)


def _account(admin, *, org: str, owner: str) -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, organization_id) "
            "VALUES (:u, 'microsoft', :m, 'x', CAST(:o AS uuid)) RETURNING id"),
            {"u": owner, "m": owner, "o": org}).scalar_one())


def _message(admin, *, org: str, account_id: str,
             sender: str | None = "billing@acme.test") -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "folder, from_address, to_addresses, subject, body_text, "
            "received_at, organization_id) VALUES (CAST(:a AS uuid), :p, "
            "'inbox', CAST(:frm AS jsonb), '[]'::jsonb, 's', 'b', :r, "
            "CAST(:o AS uuid)) RETURNING id"),
            {"a": account_id, "p": f"pm-{uuid.uuid4().hex[:10]}",
             "frm": json.dumps({"name": "N", "email": sender}),
             "r": datetime.now(UTC) - timedelta(minutes=5),
             "o": org}).scalar_one())


def _attachment(admin, *, org: str, message_id: str) -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_attachments (message_id, filename, "
            "organization_id) VALUES (CAST(:m AS uuid), 'inv.pdf', "
            "CAST(:o AS uuid)) RETURNING id"),
            {"m": message_id, "o": org}).scalar_one())


def _opt_in(admin, *, org: str, account_id: str, on: bool = True) -> None:
    with admin.begin() as c:
        c.execute(text(
            # D-EM-76: a stored choice carries its stamp (migration 682).
            "INSERT INTO email_assistant_settings (account_id, insights_enabled, "
            "insights_chosen_at, organization_id) "
            "VALUES (CAST(:a AS uuid), :on, now(), CAST(:o AS uuid))"),
            {"a": account_id, "on": on, "o": org})


def _facts(admin, *, account_id: str) -> list:
    with admin.connect() as c:
        return list(c.execute(text(
            "SELECT * FROM email_insights WHERE account_id = CAST(:a AS uuid) "
            "ORDER BY created_at, id"), {"a": account_id}).mappings())


def _insights_at(admin, message_id: str):
    with admin.connect() as c:
        return c.execute(text(
            "SELECT insights_at FROM email_messages WHERE id = CAST(:m AS uuid)"),
            {"m": message_id}).scalar_one()


def _raw_insert(engine, *, org: str, account_id: str, message_id: str,
                key: str) -> None:
    """One fact, by SQL, with NO tenant bound on the connection."""
    with engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_insights (organization_id, account_id, "
            "message_id, domain, fact_type, title, quote, confidence, "
            "extractor_version, dedupe_key) VALUES (CAST(:o AS uuid), "
            "CAST(:a AS uuid), CAST(:m AS uuid), 'finance', 'invoice', 't', "
            "'q', 0.9, 'fin-1', :k)"),
            {"o": org, "a": account_id, "m": message_id, "k": key})


def _purge(admin, owner_pattern: str) -> None:
    with admin.begin() as c:
        c.execute(text("DELETE FROM email_accounts WHERE user_id LIKE :u"),
                  {"u": owner_pattern})


def _count_as(url, org: str | None, account_id: str) -> int:
    """How many facts of ``account_id`` the role of ``url`` sees, bound to
    ``org`` or unbound when ``org`` is None."""
    eng = create_engine(url, future=True)
    try:
        with eng.connect() as c, c.begin():
            if org is not None:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                          {"o": org})
            return c.execute(text(
                "SELECT count(*) FROM email_insights "
                "WHERE account_id = CAST(:a AS uuid)"),
                {"a": account_id}).scalar_one()
    finally:
        eng.dispose()


@asynccontextmanager
async def _as_member(p, org: str):
    """Bind ``org`` and point the shared engine at the app role."""
    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            yield
    finally:
        release_tenant(token)


async def _write(p, org: str, account_id: str, message_id: str,
                 attachment_id: str | None, version: str,
                 facts: list[Fact]) -> store.WriteResult:
    async with _as_member(p, org), tenant_session() as db:
        return await store.write_facts(
            db, account_id, message_id, attachment_id, version, facts)


def _mailbox(p, org: str, tag: str, *, opted_in: bool = True) -> SimpleNamespace:
    owner = f"member-{uuid.uuid4().hex[:8]}-{tag}@t14a.test"
    aid = _account(p.admin_engine, org=org, owner=owner)
    if opted_in:
        _opt_in(p.admin_engine, org=org, account_id=aid)
    return SimpleNamespace(owner=owner, aid=aid)


# ── R8 ───────────────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheTenantBoundary:
    """``email-insights-tenant``."""

    async def test_org_a_writes_and_org_b_reads_nothing(
        self, promoted, app_engine,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_a, tag)
        mid = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        try:
            res = await _write(p, p.org_a, box.aid, mid, None, "fin-1", [_invoice()])
            assert (res.written, res.refused) == (1, None)
            (row,) = _facts(p.admin_engine, account_id=box.aid)
            assert str(row["organization_id"]) == p.org_a
            assert row["counterpart_email"] == "billing@acme.test"
            assert row["state"] == "open" and row["domain"] == "finance"
            assert _insights_at(p.admin_engine, mid) is not None
            assert _count_as(p.app_url, p.org_a, box.aid) == 1
            assert _count_as(p.app_url, p.org_b, box.aid) == 0
            assert _count_as(p.app_url, None, box.aid) == 0
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    async def test_org_b_cannot_write_into_a_mailbox_of_org_a(
        self, promoted, app_engine,  # noqa: F811
    ):
        """Bound to org B, the message check sees no row of org A."""
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_a, tag)
        mid = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        try:
            res = await _write(p, p.org_b, box.aid, mid, None, "fin-1", [_invoice()])
            assert res.refused == "message_not_in_mailbox"
            assert _facts(p.admin_engine, account_id=box.aid) == []
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    def test_an_insert_with_no_tenant_bound_fails(
        self, promoted, app_engine,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_a, tag)
        mid = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        try:
            with pytest.raises(DBAPIError, match="row-level security"):
                _raw_insert(app_engine, org=p.org_a, account_id=box.aid,
                            message_id=mid, key="k")
            assert _facts(p.admin_engine, account_id=box.aid) == []
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    def test_the_migration_alone_binds_the_table_owner(
        self, promoted, app_engine,  # noqa: F811
    ):
        """FORCE is what binds the OWNER of a table. The promoted catalog gets
        FORCE from ``generated/04_policies.sql`` too, so this test takes it
        away, runs the migration again, and makes the app role the owner. A
        migration without FORCE then lets the owner, bound to org B, read the
        fact of org A, and lets it insert with no tenant bound."""
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_a, tag)
        mid = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        body = "\n".join(
            line for line in _migration().read_text(encoding="utf-8").splitlines()
            if line.strip().upper() not in ("BEGIN;", "COMMIT;"))
        role = p.app_url.username
        _raw_insert(p.admin_engine, org=p.org_a, account_id=box.aid,
                    message_id=mid, key="k")
        with member_of(p.admin_engine, role):
            try:
                with p.admin_engine.begin() as c:
                    c.execute(text(
                        "ALTER TABLE email_insights NO FORCE ROW LEVEL SECURITY"))
                    with c.connection.dbapi_connection.cursor() as cur:
                        cur.execute(body)
                    c.execute(text(f"ALTER TABLE email_insights OWNER TO {role}"))
                assert _count_as(p.app_url, p.org_b, box.aid) == 0
                assert _count_as(p.app_url, p.org_a, box.aid) == 1
                with p.admin_engine.connect() as c:
                    forced = c.execute(text(
                        "SELECT relforcerowsecurity FROM pg_class "
                        "WHERE oid = 'email_insights'::regclass")).scalar_one()
                assert forced is True
                with pytest.raises(DBAPIError, match="row-level security"):
                    _raw_insert(app_engine, org=p.org_a, account_id=box.aid,
                                message_id=mid, key="k2")
            finally:
                # A move of the owner moves the privileges of the old owner too, so
                # the app role loses its grant when the table moves back.
                with p.admin_engine.begin() as c:
                    c.execute(text("ALTER TABLE email_insights OWNER TO CURRENT_USER"))
                    c.execute(text(
                        "ALTER TABLE email_insights FORCE ROW LEVEL SECURITY"))
                    c.execute(text(
                        "GRANT SELECT, INSERT, UPDATE, DELETE ON email_insights "
                        f"TO {role}"))
            _purge(p.admin_engine, f"%-{tag}@t14a.test")


@_DB_GATE
class TestTheDedupe:
    """``email-insights-dedupe``."""

    async def test_two_writes_with_one_key_keep_the_first_row(
        self, promoted, app_engine,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_b, tag)
        first = _message(p.admin_engine, org=p.org_b, account_id=box.aid,
                         sender="Billing@Acme.test")
        again = _message(p.admin_engine, org=p.org_b, account_id=box.aid,
                         sender="ar@acme.test")
        try:
            await _write(p, p.org_b, box.aid, first, None, "fin-1",
                         [_invoice(quote="Invoice INV-1 for INR 100")])
            with p.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE email_insights SET state = 'done' "
                    "WHERE account_id = CAST(:a AS uuid)"), {"a": box.aid})
            (before,) = _facts(p.admin_engine, account_id=box.aid)
            # Another message with the same key sends another due date and
            # direction (review round 1, P1). Two facts in one call, too.
            res = await _write(p, p.org_b, box.aid, again, None, "fin-1", [
                _invoice(quote="Re: INV-1 is INR 100", confidence=0.6,
                         title="Invoice INV-1 again", direction="receivable",
                         due_on=date(2027, 1, 1), counterpart="Mallory"),
                _invoice(quote="the same key twice in one call", confidence=0.3,
                         title="Pay now", due_on=date(2027, 2, 2)),
            ])
            assert (res.written, res.kept) == (0, 2)
            (row,) = _facts(p.admin_engine, account_id=box.aid)
            # NO field of the first row changed: the source, the quote, the
            # mark of the member, and each field that the quote holds.
            assert dict(row) == dict(before)
            assert str(row["message_id"]) == first
            assert row["quote"] == "Invoice INV-1 for INR 100"
            assert row["counterpart_email"] == "billing@acme.test"
            assert row["state"] == "done"
            assert row["direction"] == "payable"
            assert row["due_on"] == date(2026, 11, 1)
            assert row["dedupe_key"] == "invoice|inv-1|100.00|inr|acme.test"
            # The job still read the other message.
            assert _insights_at(p.admin_engine, again) is not None
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    async def test_the_same_source_refines_its_own_fact(
        self, promoted, app_engine,  # noqa: F811
    ):
        """A new extraction of the SAME message and file refines the fields.
        The quote, the source and the mark of the member stay."""
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_b, tag)
        mail = _message(p.admin_engine, org=p.org_b, account_id=box.aid)
        try:
            await _write(p, p.org_b, box.aid, mail, None, "fin-1",
                         [_invoice(quote="Invoice INV-1 for INR 100")])
            with p.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE email_insights SET state = 'done' "
                    "WHERE account_id = CAST(:a AS uuid)"), {"a": box.aid})
            res = await _write(p, p.org_b, box.aid, mail, None, "fin-2", [
                _invoice(quote="INV-1, INR 100, due 1 Dec 2026", confidence=0.6,
                         title="Invoice INV-1 refined", due_on=date(2026, 12, 1))])
            assert (res.written, res.kept) == (1, 0)
            (row,) = _facts(p.admin_engine, account_id=box.aid)
            assert row["title"] == "Invoice INV-1 refined"
            assert row["due_on"] == date(2026, 12, 1)
            assert row["confidence"] == pytest.approx(0.6)
            assert row["extractor_version"] == "fin-2"
            assert row["quote"] == "Invoice INV-1 for INR 100"
            assert (str(row["message_id"]), row["state"]) == (mail, "done")
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    async def test_two_freemail_senders_with_no_ref_stay_two_cards(
        self, promoted, app_engine,  # noqa: F811
    ):
        """Review round 1, P2: with no ``ref`` the key holds the FULL sender."""
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_b, tag)
        ravi = _message(p.admin_engine, org=p.org_b, account_id=box.aid,
                        sender="ravi@gmail.com")
        priya = _message(p.admin_engine, org=p.org_b, account_id=box.aid,
                         sender="priya@gmail.com")
        try:
            for mid in (ravi, priya):
                res = await _write(p, p.org_b, box.aid, mid, None, "fin-1", [
                    _invoice(ref=None, amount=Decimal("5000"),
                             quote="Invoice for INR 5000")])
                assert res.written == 1
            keys = sorted(r["dedupe_key"]
                          for r in _facts(p.admin_engine, account_id=box.aid))
            assert [k.rpartition("|")[0] for k in keys] == [
                "invoice||5000.00|inr|priya@gmail.com",
                "invoice||5000.00|inr|ravi@gmail.com"]
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    async def test_one_vendor_with_two_addresses_and_one_ref_is_one_card(
        self, promoted, app_engine,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_b, tag)
        billing = _message(p.admin_engine, org=p.org_b, account_id=box.aid,
                           sender="billing@vendor.test")
        ar = _message(p.admin_engine, org=p.org_b, account_id=box.aid,
                      sender="ar@vendor.test")
        try:
            for mid in (billing, ar):
                await _write(p, p.org_b, box.aid, mid, None, "fin-1", [
                    _invoice(ref="INV-77", quote="Invoice INV-77 for INR 100")])
            (row,) = _facts(p.admin_engine, account_id=box.aid)
            assert row["dedupe_key"] == "invoice|inv-77|100.00|inr|vendor.test"
            assert str(row["message_id"]) == billing
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    async def test_values_that_raised_in_the_database_now_write(
        self, promoted, app_engine,  # noqa: F811
    ):
        """Review round 1 re-check (P3-a): ``"INR\\n"`` raised "value too long
        for type character(3)", and ``1e-50`` raised "underflow" on the REAL
        column, both after the DELETE."""
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_b, tag)
        mail = _message(p.admin_engine, org=p.org_b, account_id=box.aid)
        try:
            res = await _write(p, p.org_b, box.aid, mail, None, "fin-1", [
                _invoice(currency="INR\n", confidence=1e-50)])
            assert res.written == 1
            (row,) = _facts(p.admin_engine, account_id=box.aid)
            assert (row["currency"], row["confidence"]) == (None, 0.0)
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    async def test_a_lone_surrogate_from_a_model_writes_clean_text(
        self, promoted, app_engine,  # noqa: F811
    ):
        """Review round 1, P2: a lone surrogate never reaches the driver."""
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_b, tag)
        mail = _message(p.admin_engine, org=p.org_b, account_id=box.aid)
        try:
            res = await _write(p, p.org_b, box.aid, mail, None, "fin-1", [
                _invoice(title="Invoice \ud800", counterpart="Acme\udfff",
                         ref="INV-\ud83d1", quote="Invoice \ud800INV-1")])
            assert res.written == 1
            (row,) = _facts(p.admin_engine, account_id=box.aid)
            assert (row["title"], row["counterpart"], row["ref"], row["quote"]) \
                == ("Invoice", "Acme", "INV-1", "Invoice INV-1")
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")


@_DB_GATE
class TestSentAgainOrOrderedAgain:
    """``email-insights-sent-again`` (WS-MIQ MIQ-9e, D-EM-77)."""

    DAY0 = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
    BASE = "purchase_order||5000.00|inr|buyer@acme.test"

    @pytest.fixture
    def b(self, promoted, app_engine):  # noqa: F811
        """One mailbox of org B, with short calls on it."""
        _assert_non_priv(app_engine)
        p, tag = promoted, uuid.uuid4().hex[:8]
        home = _mailbox(p, p.org_b, tag)

        def mail(day: float | None, *, thread: str | None = None, imid: str | None = "new",
                 box: Any = home, org: str = p.org_b, after: timedelta = timedelta(),
                 sender: str | None = "Buyer@Acme.test", body: str = "b") -> str:
            mid = _message(p.admin_engine, org=org, account_id=box.aid, sender=sender)
            at = None if day is None else self.DAY0 + timedelta(days=day) + after
            with p.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE email_messages SET received_at = :at, thread_id = :t, "
                    "body_text = :b, internet_message_id = :i WHERE id = CAST(:m AS uuid)"),
                    {"at": at, "t": thread, "m": mid, "b": body,
                     "i": f"<{uuid.uuid4().hex}@acme.test>" if imid == "new" else imid})
            return mid

        async def write(mid: str, *facts: Fact, att: str | None = None,
                        version: str = "fin-1", box: Any = home,
                        org: str = p.org_b) -> store.WriteResult:
            return await _write(p, org, box.aid, mid, att, version,
                                list(facts) or [self.order()])

        def pdf(mid: str) -> str:
            return _attachment(p.admin_engine, org=p.org_b, message_id=mid)

        def rows(box: Any = home) -> list:
            return _facts(p.admin_engine, account_id=box.aid)

        def mark(mid: str, state: str) -> None:
            with p.admin_engine.begin() as c:
                assert c.execute(text(
                    "UPDATE email_insights SET state = :s "
                    "WHERE message_id = CAST(:m AS uuid)"), {"s": state, "m": mid}).rowcount

        yield SimpleNamespace(p=p, tag=tag, home=home, mail=mail, write=write, pdf=pdf,
                              rows=rows, mark=mark)
        _purge(p.admin_engine, f"%-{tag}@t14a.test")

    @staticmethod
    def order(ref: str | None = None, **over: Any) -> Fact:
        return _invoice(**{
            "fact_type": "purchase_order", "ref": ref, "amount": Decimal("5000"),
            "title": "Order", "quote": f"PO {ref or ''} for INR 5,000", **over})

    @pytest.mark.parametrize("days", [(0, 30), (30, 0)], ids=["by-date", "newest-first"])
    async def test_an_equal_order_after_the_window_is_a_second_fact(self, b, days):
        for day in days:
            res = await b.write(b.mail(day))
            assert (res.written, res.kept) == (1, 0)
        keys = [r["dedupe_key"] for r in b.rows()]
        assert len(set(keys)) == 2
        assert all(re.fullmatch(re.escape(self.BASE) + r"\|[0-9a-f]{16}", k) for k in keys)

    async def test_a_reminder_or_a_reply_counts_once(self, b):
        first = b.mail(0, thread="t-1")
        await b.write(first)
        (before,) = b.rows()
        for again in (b.mail(10), b.mail(60, thread="t-1")):
            res = await b.write(again, self.order(quote="Reminder: INR 5,000"))
            assert (res.written, res.kept) == (0, 1)
        (row,) = b.rows()
        assert dict(row) == dict(before) and str(row["message_id"]) == first

    async def test_a_mail_with_no_thread_is_its_own_thread(self, b):
        """An empty thread id is no thread, so it joins no other mail."""
        for thread in ("", None):
            for day in (0, 100):
                await b.write(b.mail(day, thread=thread), self.order(
                    amount=Decimal(7 if thread is None else 8)))
        assert len(b.rows()) == 4

    @pytest.mark.parametrize("sign", [1, -1], ids=["later", "earlier"])
    async def test_the_edge_of_the_window(self, b, sign):
        await b.write(b.mail(0))
        res = await b.write(b.mail(sign * store.SENT_AGAIN_DAYS))
        assert (store.SENT_AGAIN_DAYS, res.kept, len(b.rows())) == (21, 1, 1)
        res = await b.write(b.mail(sign * 21, after=timedelta(seconds=sign)))
        assert (res.written, len(b.rows())) == (1, 2)

    @pytest.mark.parametrize(("days", "want"), [
        ((0, 15, 30), 2), ((0, 30, 15), 2), ((30, 0, 15), 2), ((30, 15, 0), 2),
        ((15, 0, 30), 1), ((15, 30, 0), 1),
        # Two months, one order each 15 days. By date, and as one full run of
        # the job reads it: the newest day first, then the oldest first.
        ((0, 15, 30, 45, 60), 3), ((60, 0, 15, 30, 45), 3),
        # A weekly order is one fact in four weeks, in both orders.
        (tuple(range(0, 57, 7)), 3), ((56, *range(0, 50, 7)), 3),
    ], ids=lambda v: "-".join(map(str, v)) if isinstance(v, tuple) else str(v))
    async def test_the_window_does_not_slide(self, b, days, want):
        """The table of ``mail_intelligence.md`` §6.2. The gap is the one to
        the mail of the STORED row, because a fact that joined left no trace."""
        for day in days:
            await b.write(b.mail(day))
        assert len(b.rows()) == want

    async def test_the_thread_goes_before_the_nearest_day(self, b):
        """Two groups match. The state shows which one took the fact."""
        a, c = b.mail(0, thread="t-1"), b.mail(30)
        for mid in (a, c):
            await b.write(mid)
        # Day 29 is one day from ``c``, and it replies in the thread of ``a``.
        reply = b.mail(29, thread="t-1")
        async with _as_member(b.p, b.p.org_b), tenant_session() as db:
            got = (await db.execute(store._GROUP_SQL, {
                "aid": b.home.aid, "mid": reply, "att": None, "family": "fin", "num": 1,
                "fact_type": "purchase_order", "amount": Decimal("5000.00"),
                "currency": "INR", "sender": "buyer@acme.test", "free": [],
                "window": 21 * 86400})).scalar_one()
        assert got == next(r["dedupe_key"] for r in b.rows() if str(r["message_id"]) == a)

    @pytest.mark.parametrize("version", ["fin-1", "fin-2"])
    async def test_a_second_read_makes_no_second_copy(self, b, version):
        mails = [b.mail(0), b.mail(30)]
        for mid, state in zip(mails, ("done", "dismissed"), strict=True):
            await b.write(mid)
            b.mark(mid, state)
        before = b.rows()
        for mid in mails:
            res = await b.write(mid, self.order(title="Again"), version=version)
            assert (res.written, res.kept, res.deleted) == (1, 0, 0)
        after = b.rows()
        for field in ("id", "dedupe_key", "state", "message_id"):
            assert [r[field] for r in after] == [r[field] for r in before]
        assert {r["extractor_version"] for r in after} == {version}

    async def test_a_second_read_of_a_mail_with_no_date_finds_its_row(self, b):
        """A re-thread (task 5648) put two groups in one thread. So only "the
        same mail" finds the right one."""
        undated, dated = b.mail(None, imid=None, thread="t-1"), b.mail(0, thread="t-1")
        await b.write(undated)
        with b.p.admin_engine.begin() as c:
            # A group that opened first, in another thread.
            c.execute(text(
                "INSERT INTO email_insights (organization_id, account_id, message_id, "
                "domain, fact_type, title, counterpart_email, amount, currency, quote, "
                "confidence, extractor_version, dedupe_key, created_at) VALUES "
                "(CAST(:o AS uuid), CAST(:a AS uuid), CAST(:m AS uuid), 'finance', "
                "'purchase_order', 't', 'buyer@acme.test', 5000, 'INR', 'q', 0.9, "
                "'fin-1', 'older', now() - interval '1 day')"),
                {"o": b.p.org_b, "a": b.home.aid, "m": dated})
        b.mark(undated, "done")
        res = await b.write(undated, version="fin-2")
        assert (res.written, res.kept, res.deleted) == (1, 0, 0)
        states = {str(r["message_id"]): r["state"] for r in b.rows()}
        assert states == {undated: "done", dated: "open"}

    @pytest.mark.parametrize("imid", [True, False], ids=["message-id", "no-message-id"])
    async def test_two_mailboxes_make_the_same_keys(self, b, imid):
        """The fold of All inboxes reads the key. The write order differs."""
        other = _mailbox(b.p, b.p.org_b, b.tag)
        ids = ["<one@acme.test>", "<two@acme.test>"] if imid else [None, None]
        for box, order in ((b.home, (0, 1)), (other, (1, 0))):
            for n in order:
                await b.write(b.mail(n * 30, imid=ids[n], box=box), box=box)
        home, away = ({r["dedupe_key"] for r in b.rows(x)} for x in (b.home, other))
        assert home == away and len(home) == 2
        if not imid:
            assert home == {f"{self.BASE}|2026-01-05", f"{self.BASE}|2026-02-04"}

    async def test_an_old_key_takes_its_reminder(self, b):
        first = b.mail(0)
        await b.write(first)
        with b.p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_insights SET dedupe_key = :k "
                           "WHERE message_id = CAST(:m AS uuid)"),
                      {"k": self.BASE, "m": first})
        assert (await b.write(b.mail(10))).kept == 1
        assert [r["dedupe_key"] for r in b.rows()] == [self.BASE]
        assert (await b.write(first, version="fin-2")).written == 1
        assert (await b.write(b.mail(30))).written == 1
        assert [r["dedupe_key"] == self.BASE for r in b.rows()] == [True, False]

    @pytest.mark.parametrize("file_first", [True, False], ids=["file-first", "body-first"])
    async def test_a_body_with_no_number_joins_the_file_of_its_mail(self, b, file_first):
        """F1. The money counted twice: once for the body, once for the PDF."""
        mid = b.mail(0)
        att = b.pdf(mid)
        steps = [(self.order("PO-77"), att), (self.order(), None)]
        for version in ("fin-1", "fin-2"):  # A second read changes nothing.
            for fact, source in (steps if file_first else steps[::-1]):
                assert (await b.write(mid, fact, att=source, version=version)).refused is None
            (row,) = b.rows()
            assert (row["ref"], str(row["attachment_id"])) == ("PO-77", att)
            assert row["dedupe_key"] == "purchase_order|po-77|5000.00|inr|acme.test"
            b.mark(mid, "done")
        assert row["state"] == "done"

    @pytest.mark.parametrize("due_in", ["number", "plain"])
    @pytest.mark.parametrize("number_first", [True, False], ids=["number-first", "plain-first"])
    async def test_the_row_that_stays_is_the_whole_numbered_fact(
        self, b, number_first, due_in,
    ):
        """No field of the fact with no number moves over, in either order. Its
        due date is not in the quote of the row (D-EM-41). Each count says so."""
        mid = b.mail(0)
        due = date(2026, 3, 1)
        number = self.order("PO-77", confidence=0.3, direction="receivable", title="PDF",
                            due_on=due if due_in == "number" else None)
        plain = self.order(confidence=0.9, direction="payable", title="Body",
                           due_on=due if due_in == "plain" else None)
        steps = [(number, b.pdf(mid)), (plain, None)]
        res = [await b.write(mid, fact, att=att)
               for fact, att in (steps if number_first else steps[::-1])]
        assert [(r.written, r.kept, r.deleted) for r in res] == [
            (1, 0, 0), (0, 1, 0) if number_first else (1, 0, 1)]
        (row,) = b.rows()
        got = {k: row[k] for k in ("ref", "title", "quote", "direction", "due_on")}
        assert got == {"ref": "PO-77", "title": "PDF", "quote": number.quote,
                       "direction": "receivable", "due_on": number.due_on}
        assert row["confidence"] == pytest.approx(0.3)

    @pytest.mark.parametrize("version", ["fin-1", "fin-2"])
    @pytest.mark.parametrize("again", [1, -1], ids=["same-order", "other-order"])
    @pytest.mark.parametrize("number_first", [True, False], ids=["number-first", "plain-first"])
    @pytest.mark.parametrize("source", ["pdf", "body"])
    async def test_a_number_takes_the_plain_fact_of_its_thread(
        self, b, source, number_first, again, version,
    ):
        """The normal chase: PO-77 is in the PDF, and a reply 60 days later
        repeats the amount alone. The other order is "we order for INR 5,000",
        and then the PO. A body and a body join too. A second read of each mail
        makes no row and brings none back."""
        days = (0, 60) if number_first else (60, 0)
        number, plain = (b.mail(d, thread="t-1") for d in days)
        att = b.pdf(number) if source == "pdf" else None
        steps = [(number, self.order("PO-77", title="PO"), att), (plain, self.order(), None)]
        steps = steps if number_first else steps[::-1]
        for mid, fact, src in steps:
            await b.write(mid, fact, att=src)
        (row,) = b.rows()
        assert (row["ref"], row["title"], str(row["message_id"])) == ("PO-77", "PO", number)
        assert row["dedupe_key"] == "purchase_order|po-77|5000.00|inr|acme.test"
        for mid, fact, src in steps[::again]:
            await b.write(mid, fact, att=src, version=version)
            assert [r["id"] for r in b.rows()] == [row["id"]]

    @pytest.mark.parametrize("number_first", [True, False])
    @pytest.mark.parametrize(("one", "two"), [
        ("t-1", "t-2"), ("t-1", None), (None, None), ("", ""),
    ], ids=["other", "one-empty", "null", "empty"])
    async def test_a_number_takes_nothing_from_another_thread(self, b, one, two, number_first):
        """Two rows, also one day apart. An empty thread id is no thread."""
        steps = [(b.mail(0, thread=one), self.order("PO-77")),
                 (b.mail(1, thread=two), self.order())]
        for mid, fact in (steps if number_first else steps[::-1]):
            await b.write(mid, fact)
        assert sorted(r["ref"] or "" for r in b.rows()) == ["", "PO-77"]

    @pytest.mark.parametrize("number_first", [True, False])
    @pytest.mark.parametrize(("number_from", "plain_from", "want"), [
        ("buyer@acme.test", "boss@acme.test", 1),
        ("buyer@acme.test", "me@ours.test", 2),
        ("ravi@gmail.com", "ravi@gmail.com", 1),
        ("ravi@gmail.com", "priya@gmail.com", 2),
        # An address with no host, or no address, proves no company.
        ("buyer@acme.test", "billing", 2), ("billing", "buyer@acme.test", 2),
        ("buyer@acme.test", None, 2), (None, "buyer@acme.test", 2),
        ("billing", "accounts", 2), ("billing", "billing", 1),
        ("billing@", "accounts@", 2),
    ], ids=["colleague", "other-side", "freemail-same", "freemail-other", "plain-no-host",
            "number-no-host", "plain-none", "number-none", "two-no-host", "same-no-host",
            "two-empty-hosts"])
    async def test_which_senders_a_number_takes(
        self, b, number_from, plain_from, want, number_first,
    ):
        steps = [(b.mail(0, thread="t-1", sender=number_from), self.order("PO-77")),
                 (b.mail(1, thread="t-1", sender=plain_from), self.order())]
        for mid, fact in (steps if number_first else steps[::-1]):
            await b.write(mid, fact)
        assert len(b.rows()) == want

    @pytest.mark.parametrize(("one", "two"), [
        ("buyer@acme.test", "billing"), ("buyer@acme.test", None), (None, "billing"),
        ("billing", "accounts"),
    ])
    def test_the_sender_rule_is_never_null(self, b, one, two):
        """A NULL is not false under a NOT, so a caller would take the wrong arm."""
        rule = store._same_sender("CAST(:one AS text)", "CAST(:two AS text)")
        with b.p.admin_engine.connect() as c:
            got = c.execute(text(f"SELECT {rule}"), {"one": one, "two": two, "free": []})
            assert got.scalar_one() is False

    @pytest.mark.parametrize("order", [(0, 1, 2), (2, 0, 1), (0, 2, 1), (1, 2, 0)])
    async def test_two_numbers_of_one_thread_stay_two(self, b, order):
        """PO-77, PO-78 and a reminder with no number: no third row."""
        mails = [(b.mail(n, thread="t-1"), self.order(ref))
                 for n, ref in enumerate(("PO-77", "PO-78", None))]
        for _read in (1, 2):
            for n in order:
                await b.write(*mails[n])
            assert sorted(r["ref"] or "" for r in b.rows()) == ["PO-77", "PO-78"]

    @pytest.mark.parametrize("order", list(permutations(range(3))),
                             ids=lambda o: "".join(map(str, o)))
    async def test_two_scans_and_a_clear_fact_are_two_orders(self, b, order):
        """Review of 68e06341f6. Two scans that OCR read badly (0.3), and a
        clear mail with no number (0.9). A number always stays."""
        mails = [(b.mail(n, thread="t-1"), self.order(ref, confidence=conf))
                 for n, (ref, conf) in enumerate((("PO-77", 0.3), ("PO-78", 0.3), (None, 0.9)))]
        for version in ("fin-1", "fin-1", "fin-2"):
            for n in order:
                await b.write(*mails[n], version=version)
            assert sorted(r["ref"] or "" for r in b.rows()) == ["PO-77", "PO-78"]

    @pytest.mark.parametrize("body_first", [False, True], ids=["files-body", "body-scans"])
    async def test_two_mails_with_a_body_and_a_scan_are_two_orders(self, b, body_first):
        """The monthly PO in one thread. The files go before the body today,
        and PR 4841 puts a scan after the body."""
        steps = []
        for n, ref in enumerate(("PO-101", "PO-102")):
            mid = b.mail(30 * n, thread="t-1")
            pair = [(mid, self.order(ref, confidence=0.3), b.pdf(mid)), (mid, self.order(), None)]
            steps += pair[::-1] if body_first else pair
        for version in ("fin-1", "fin-1", "fin-2"):
            for mid, fact, att in steps:
                await b.write(mid, fact, att=att, version=version)
            assert sorted(r["ref"] or "" for r in b.rows()) == ["PO-101", "PO-102"]

    @pytest.mark.parametrize("state", ["done", "dismissed"])
    async def test_a_number_of_the_thread_drops_no_mark(self, b, state):
        """The marked fact stays, and no new version drops it."""
        plain, number = b.mail(0, thread="t-1"), b.mail(5, thread="t-1")
        await b.write(plain)
        b.mark(plain, state)
        assert (await b.write(number, self.order("PO-77"))).deleted == 0
        await b.write(plain, version="fin-2")
        assert {r["ref"]: r["state"] for r in b.rows()} == {None: state, "PO-77": "open"}

    async def test_a_mail_that_gives_both_keeps_both_after_an_older_fact(self, b):
        """The facts with a number go first. Else the plain one takes the key of
        the December mail, whose row the number then removes. A second mailbox
        makes another key, and All inboxes counts the order twice."""
        old, both = b.mail(0, thread="t-1"), b.mail(5, thread="t-1")
        await b.write(old)
        (december,) = b.rows()
        for _read in (1, 2):
            await b.write(both, self.order(), self.order("PO-77"))
            assert december["dedupe_key"] not in [r["dedupe_key"] for r in b.rows()]
            assert [str(r["message_id"]) for r in b.rows()] == [both, both]
        assert (await b.write(old)).kept == 1

    async def test_the_number_takes_only_an_equal_open_fact(self, b):
        """Another amount, currency or type stays. A mark of the member too."""
        mid = b.mail(0)
        att = b.pdf(mid)
        await b.write(mid, self.order(amount=Decimal(1)), self.order(currency="USD"),
                      self.order(fact_type="invoice"), att=att)
        assert (await b.write(mid, self.order("PO-77"))).deleted == 0
        assert len(b.rows()) == 4
        await b.write(mid, self.order(amount=Decimal(9)), att=att)
        b.mark(mid, "done")
        await b.write(mid, self.order("PO-9", amount=Decimal(9)))
        assert len(b.rows()) == 6

    async def test_a_new_read_that_loses_the_number_keeps_the_order(self, b):
        """The file joins the number of the body only while that row is of this
        version. Else ``fin-2`` drops the row of the body, and the money goes."""
        mid = b.mail(0)
        att = b.pdf(mid)
        await b.write(mid, self.order("PO-77"))
        await b.write(mid, att=att, version="fin-2")
        await b.write(mid, self.order(amount=Decimal(1)), version="fin-2")
        assert sorted(int(r["amount"]) for r in b.rows()) == [1, 5000]

    @pytest.mark.parametrize("numbered_first", [True, False])
    async def test_one_source_with_and_without_a_number_stays_two(self, b, numbered_first):
        mid = b.mail(0)
        facts = [self.order("PO-77"), self.order()]
        ids = []
        for _read in (1, 2):
            await b.write(mid, *(facts if numbered_first else facts[::-1]))
            ids.append({r["id"] for r in b.rows()})
        assert ids[0] == ids[1]
        rows = {r["ref"]: r["dedupe_key"] for r in b.rows()}
        assert set(rows) == {"PO-77", None}
        # The key of a fact with a number is the one of before.
        assert rows["PO-77"] == "purchase_order|po-77|5000.00|inr|acme.test"

    @pytest.mark.parametrize("days", [(0, None), (None, 0), (None, None)])
    async def test_a_mail_with_no_date_counts_once(self, b, days):
        for day in days:
            await b.write(b.mail(day))
        assert len(b.rows()) == 1

    async def test_only_an_equal_fact_joins(self, b):
        await b.write(b.mail(0))
        for over in ({"amount": Decimal("5000.01")}, {"currency": "USD"},
                     {"currency": None}, {"fact_type": "invoice"}):
            assert (await b.write(b.mail(1), self.order(**over))).written == 1
        assert (await b.write(b.mail(2), self.order(currency=None))).kept == 1

    async def test_another_mailbox_or_organization_never_matches(self, b):
        """Their order of day 15 is in the window of both of mine."""
        colleague = _mailbox(b.p, b.p.org_b, b.tag)
        stranger = _mailbox(b.p, b.p.org_a, b.tag)
        await b.write(b.mail(15, box=colleague), box=colleague)
        await b.write(b.mail(15, box=stranger, org=b.p.org_a), box=stranger, org=b.p.org_a)
        for day in (0, 30):
            assert (await b.write(b.mail(day))).written == 1
        theirs = {r["dedupe_key"] for x in (colleague, stranger) for r in b.rows(x)}
        mine = {r["dedupe_key"] for r in b.rows()}
        assert (len(mine), len(theirs), mine & theirs) == (2, 2, set())

    async def test_a_number_takes_nothing_from_another_mailbox(self, b):
        """Two pooled mailboxes hold one thread. The number is in mine only."""
        colleague = _mailbox(b.p, b.p.org_b, b.tag)
        await b.write(b.mail(0, thread="t-1", box=colleague), box=colleague)
        (theirs,) = b.rows(colleague)
        res = await b.write(b.mail(1, thread="t-1"), self.order("PO-77"))
        assert (res.written, res.deleted) == (1, 0)
        assert [r["id"] for r in b.rows(colleague)] == [theirs["id"]]
        assert [r["ref"] for r in b.rows()] == ["PO-77"]

    async def test_two_writers_of_one_mailbox_make_one_group(self, b):
        """The second writer waits for the commit of the first, and it then
        sees the group. With no lock it makes a second row at once."""
        first, second = b.mail(0), b.mail(10)
        async with _as_member(b.p, b.p.org_b):
            async def late() -> store.WriteResult:
                async with tenant_session() as db:
                    return await store.write_facts(
                        db, b.home.aid, second, None, "fin-1", [self.order()])

            async with tenant_session() as db:
                await store.write_facts(
                    db, b.home.aid, first, None, "fin-1", [self.order()])
                task = asyncio.create_task(late())
                done, _ = await asyncio.wait({task}, timeout=2)
                waited = not done
            res = await asyncio.wait_for(task, 20)
        assert (waited, res.kept, len(b.rows())) == (True, 1, 1)

    @pytest.mark.parametrize("number_first", [True, False], ids=["number-first", "plain-first"])
    async def test_a_number_and_a_plain_fact_at_one_time_make_one_row(self, b, number_first):
        """Both writers take the lock. The first transaction stays open while
        the second one runs, so a writer with no lock cannot see its row."""
        steps = [(b.mail(0, thread="t-1"), self.order("PO-77")),
                 (b.mail(1, thread="t-1"), self.order())]
        first, second = steps if number_first else steps[::-1]

        async def put(db: Any, step: tuple[str, Fact]) -> store.WriteResult:
            return await store.write_facts(db, b.home.aid, step[0], None, "fin-1", [step[1]])

        async def late() -> store.WriteResult:
            async with tenant_session() as db:
                return await put(db, second)

        async with _as_member(b.p, b.p.org_b):
            async with tenant_session() as db:
                await put(db, first)
                task = asyncio.create_task(late())
                done, _ = await asyncio.wait({task}, timeout=2)
            await asyncio.wait_for(task, 20)
        assert (not done, [r["ref"] for r in b.rows()]) == (True, ["PO-77"])

    # ── a number that comes again (MIQ-9j, task 6631) ─────────────────────────

    @pytest.fixture
    async def again(self, b):
        """PO-77 has its row in the FIRST mail. The second mail comes 5 days
        later in a new thread, and it holds PO-77 again. ``read`` reads it as
        the job does."""
        first = b.mail(0, thread="t-1")
        await b.write(first, self.order("PO-77"))
        b.first, b.second = first, b.mail(5, thread="t-2")

        async def read(*steps: tuple[str | None, list[Fact]], version: str = "fin-1",
                       mid: str = b.second) -> list[store.WriteResult]:
            numbers: set[store.Money] = set()
            out = []
            for att, facts in steps:
                async with _as_member(b.p, b.p.org_b), tenant_session() as db:
                    res = await store.write_facts(db, b.home.aid, mid, att, version, facts,
                                                  numbers=numbers)
                assert res.refused is None
                numbers |= res.numbers
                out.append(res)
            return out
        b.read = read
        b.shape = lambda: sorted((r["ref"] or "", int(r["amount"]),
                                  "first" if str(r["message_id"]) == b.first else "second")
                                 for r in b.rows())
        return b

    @pytest.mark.parametrize("number_first", [True, False], ids=["number-first", "body-first"])
    async def test_a_number_sent_again_takes_the_body_of_its_mail(self, again, number_first):
        steps = [(again.pdf(again.second), [self.order("PO-77")]), (None, [self.order()])]
        steps = steps if number_first else steps[::-1]
        for version in ("fin-1", "fin-1", "fin-2"):
            res = await again.read(*steps, version=version)
            assert again.shape() == [("PO-77", 5000, "first")]
            if number_first:
                assert [(r.written, r.kept, r.deleted) for r in res] == [(0, 1, 0)] * 2
            else:
                assert [(r.written, r.kept, r.deleted) for r in res] == [(1, 0, 0), (0, 1, 1)]

    async def test_a_number_in_the_body_takes_the_file_with_none(self, again):
        await again.read((again.pdf(again.second), [self.order()]), (None, [self.order("PO-77")]))
        assert again.shape() == [("PO-77", 5000, "first")]

    async def test_a_late_file_takes_the_stored_body(self, again):
        """Another run of the job, so it knows nothing of the body. Task 6695
        writes a late file alone."""
        await again.read((None, [self.order()]))
        assert len(again.rows()) == 2
        (late,) = await again.read((again.pdf(again.second), [self.order("PO-77")]))
        assert (late.written, late.kept, late.deleted) == (0, 1, 1)
        assert again.shape() == [("PO-77", 5000, "first")]

    @pytest.mark.parametrize("late", [False, True], ids=["one-run", "two-runs"])
    @pytest.mark.parametrize(("file_first", "want"), [
        (True, ["", "INV-7"]), (False, ["INV-7"])], ids=["file-first", "body-first"])
    @pytest.mark.parametrize("kind", ["payment_confirmation", "credit_note", "purchase_order"])
    async def test_a_number_that_the_body_repeats_leaves_the_file_with_both(
        self, again, kind, file_first, want, late,
    ):
        """Verify of c5ca6d9cea. One file gives INV-7 and an equal fact with no
        number, so they are two. The body repeats INV-7, and its row names the
        file. With the body first, the row names the body, and it takes the
        fact of the file (MIQ-9e). Each count is the one of before MIQ-9j."""
        number, plain = (self.order(ref, fact_type=kind, amount=Decimal(700))
                         for ref in ("INV-7", None))
        mids = [again.second, again.mail(100, thread="t-9")]
        steps = {mid: [(again.pdf(mid), [number, plain]), (None, [number])] for mid in mids}

        async def read(mid: str, version: str) -> None:
            mine = steps[mid] if file_first else steps[mid][::-1]
            for run in ([mine[:1], mine[1:]] if late else [mine]):
                await again.read(*run, mid=mid, version=version)

        def got() -> list[str]:
            return sorted(r["ref"] or "" for r in again.rows() if r["fact_type"] == kind
                          and r["amount"] == 700)
        for version in ("fin-1", "fin-1", "fin-2"):
            await read(mids[0], version)
            assert got() == want
        # The same mail again in a new thread. An order adds nothing. Money that
        # moved again adds the fact of the file. So does a file that comes in a
        # later run: it does not know the number that the body gave (MIQ-9i).
        adds = kind != "purchase_order" or (late and not file_first)
        for _read in (1, 2):
            await read(mids[1], "fin-2")
            assert got() == (sorted(["", *want]) if adds else want)

    @pytest.mark.parametrize("shape", ["advice-first", "text-first", "late-file"])
    @pytest.mark.parametrize(("kind", "want"), [
        ("payment_confirmation", [("", 1), ("", 2), ("INV-9", 0)]),
        ("credit_note", [("", 1), ("", 2), ("INV-9", 0)]),
        ("payment_request", [("INV-9", 0)]),
        ("invoice", [("INV-9", 0)]),
    ])
    async def test_equal_parts_of_one_invoice_are_payments(self, again, shape, kind, want):
        """Review of e820761509. The number of a payment, or of a refund, names
        the invoice, so part 2 and part 3 keep their text. In one mail the
        advice takes the text, as before. A request for the same debt, and an
        invoice that comes again, count once."""
        advice, text_ = (self.order(ref, fact_type=kind, amount=Decimal(50000))
                         for ref in ("INV-9", None))
        mails = [again.mail(100 + 30 * n, thread=f"p-{n}") for n in range(3)]
        files = [again.pdf(mid) for mid in mails]
        for version in ("fin-1", "fin-1", "fin-2"):
            for mid, file in zip(mails, files, strict=True):
                steps = [(file, [advice]), (None, [text_])]
                if shape == "late-file":  # Each source in its own run of the job.
                    await again.read(steps[1], mid=mid, version=version)
                    await again.read(steps[0], mid=mid, version=version)
                else:
                    await again.read(*(steps if shape == "advice-first" else steps[::-1]),
                                     mid=mid, version=version)
            got = sorted((r["ref"] or "", mails.index(str(r["message_id"])))
                         for r in again.rows() if r["fact_type"] == kind)
            assert got == want

    async def test_one_source_that_gives_both_keeps_both(self, again):
        """An order with no number beside PO-77, in one file. With PO-77 in the
        body too, the text of the file is the text of PO-77."""
        both, file = [self.order("PO-77"), self.order()], again.pdf(again.second)
        for _read in (1, 2):
            await again.read((file, both))
            assert again.shape() == [("", 5000, "second"), ("PO-77", 5000, "first")]
        for _read in (1, 2):
            await again.read((file, both), (None, [self.order("PO-77")]))
            assert again.shape() == [("PO-77", 5000, "first")]
        await again.read((None, [self.order("PO-77")]), (file, both))
        assert again.shape() == [("PO-77", 5000, "first")]

    @pytest.mark.parametrize("number_first", [True, False], ids=["number-first", "body-first"])
    @pytest.mark.parametrize("over", [
        {"amount": Decimal("5000.01")}, {"currency": "USD"}, {"currency": None},
        {"fact_type": "invoice"},
    ], ids=["amount", "currency", "no-currency", "type"])
    async def test_a_body_with_another_amount_is_a_second_order(self, again, over, number_first):
        steps = [(again.pdf(again.second), [self.order("PO-77")]), (None, [self.order(**over)])]
        await again.read(*(steps if number_first else steps[::-1]))
        assert [r["ref"] for r in again.rows()] == ["PO-77", None]

    async def test_a_number_that_comes_again_takes_no_other_mail(self, again):
        """An order with no number in a third thread, and one of a colleague's
        mailbox. Each stays."""
        other = _mailbox(again.p, again.p.org_b, again.tag)
        await again.write(again.mail(4, thread="t-3"))
        await again.write(again.mail(5, thread="t-2", box=other), box=other)
        await again.read((again.pdf(again.second), [self.order("PO-77")]), (None, [self.order()]))
        assert sorted(r["ref"] or "" for r in again.rows()) == ["", "PO-77"]
        assert len(again.rows(other)) == 1

    @pytest.mark.parametrize("state", ["done", "dismissed"])
    async def test_a_number_that_comes_again_drops_no_mark(self, again, state):
        """In both write orders. A new version keeps the mark too."""
        await again.read((None, [self.order()]))
        again.mark(again.second, state)
        file = again.pdf(again.second)
        for version in ("fin-1", "fin-2"):
            for steps in ([(file, [self.order("PO-77")]), (None, [self.order()])],
                          [(None, [self.order()]), (file, [self.order("PO-77")])]):
                await again.read(*steps, version=version)
                assert {r["ref"]: r["state"] for r in again.rows()} == {
                    "PO-77": "open", None: state}

    @pytest.mark.parametrize("number_first", [True, False], ids=["number-first", "body-first"])
    @pytest.mark.parametrize(("sender", "want"), [("ravi@gmail.com", 1), ("priya@gmail.com", 2)])
    async def test_two_people_at_a_free_host_with_one_number(self, b, sender, want, number_first):
        """The key of a number holds the domain only. So the PO-1 of Priya has
        no row, and her text is the only trace of her order."""
        await b.write(b.mail(0, sender="ravi@gmail.com"), self.order("PO-1"))
        mid = b.mail(5, sender=sender)
        steps = [(b.pdf(mid), self.order("PO-1")), (None, self.order())]
        numbers: frozenset[store.Money] = frozenset()
        for att, fact in (steps if number_first else steps[::-1]):
            async with _as_member(b.p, b.p.org_b), tenant_session() as db:
                numbers |= (await store.write_facts(db, b.home.aid, mid, att, "fin-1", [fact],
                                                    numbers=numbers)).numbers
        assert len(b.rows()) == want

    @pytest.mark.parametrize("body_first", [True, False], ids=["body-first", "file-first"])
    async def test_a_number_that_the_new_version_loses_takes_nothing(self, again, body_first):
        """PO-88 has its row on file one, of ``fin-1``. File two gives it to
        ``fin-2`` first, and then file one loses it. The body keeps the order."""
        one, two = again.pdf(again.second), again.pdf(again.second)
        order = {"amount": Decimal(88)}
        await again.read((one, [self.order("PO-88", **order)]))
        steps = [(two, [self.order("PO-88", **order)]), (None, [self.order(**order)])]
        await again.read(*(steps[::-1] if body_first else steps), (one, []), version="fin-2")
        assert again.shape() == [("", 88, "second"), ("PO-77", 5000, "first")]

    async def test_a_write_names_only_the_numbers_that_hold(self, again):
        """No number of a write that was refused, of a fact with no amount, or
        of a fact with no number."""
        (res,) = await again.read((None, [
            self.order("PO-77"), self.order("PO-9", amount=None), self.order(amount=Decimal(3))]))
        assert res.numbers == {("purchase_order", Decimal("5000.00"), "INR")}
        other = _mailbox(again.p, again.p.org_b, again.tag, opted_in=False)
        _opt_in(again.p.admin_engine, org=again.p.org_b, account_id=other.aid, on=False)
        res = await again.write(again.mail(0, box=other), self.order("PO-77"), box=other)
        assert (res.refused, res.numbers) == ("not_opted_in", frozenset())

    # ── a scan in doubt (MIQ-9k, task 6595) ───────────────────────────────────

    def doubt(self, ref: str | None = None, amount: int = 6000) -> Fact:
        return replace(self.order(ref, amount=Decimal(amount)), confidence=0.3, doubt=True)

    @staticmethod
    def _shape(b) -> list[tuple[str, int, bool]]:
        return sorted((r["ref"] or "", int(r["amount"]), r["confidence"] < 0.2) for r in b.rows())

    @pytest.mark.parametrize("ref", [None, "PO-77"])
    async def test_a_doubt_holds_no_key(self, b, ref):
        """A later clear order of INR 6,000 gets its row, and it counts."""
        mail = b.mail(0, thread="t")
        res = await b.write(mail, self.doubt(ref), att=b.pdf(mail))
        assert (res.written, res.kept, res.numbers) == (1, 0, frozenset())
        (row,) = b.rows()
        assert row["dedupe_key"].startswith(f"purchase_order|{(ref or '').lower()}|6000.00|inr|")
        assert "|doubt" in row["dedupe_key"]
        # In the same thread, and as a repeat of the clear one.
        for n in (1, 2):
            res = await b.write(b.mail(n, thread="t"), self.order(ref, amount=Decimal(6000)))
            assert (res.written, res.kept) == (int(n == 1), int(n == 2))
        assert self._shape(b) == [(ref or "", 6000, False), (ref or "", 6000, True)]

    async def test_a_doubt_is_no_reminder_and_takes_none(self, b):
        """An equal clear fact of the thread, with and without a number. The scan
        in doubt joins neither, and a number does not remove it."""
        clear = b.mail(0, thread="t")
        await b.write(clear, self.order(amount=Decimal(6000)))
        mail = b.mail(1, thread="t")
        await b.write(mail, self.doubt(), att=b.pdf(mail))
        assert self._shape(b) == [("", 6000, False), ("", 6000, True)]
        await b.write(b.mail(2, thread="t"), self.order("PO-88", amount=Decimal(6000)))
        assert self._shape(b) == [("", 6000, True), ("PO-88", 6000, False)]
        # Also when the number has its row in another mail (MIQ-9j).
        await b.write(mail, self.order("PO-88", amount=Decimal(6000)))
        assert self._shape(b) == [("", 6000, True), ("PO-88", 6000, False)]

    @pytest.mark.parametrize("state", ["open", "done", "dismissed"])
    async def test_a_doubt_removes_no_row(self, b, state):
        """Not in its own mail, and not in its thread. No mark changes."""
        mail = b.mail(0, thread="t")
        await b.write(mail, self.order(amount=Decimal(6000)), self.order())
        b.mark(mail, state)
        before = [dict(r) for r in b.rows()]
        for mid in (mail, b.mail(1, thread="t")):
            res = await b.write(mid, self.doubt("PO-77"), att=b.pdf(mid))
            assert (res.deleted, res.numbers) == (0, frozenset())
        assert [dict(r) for r in b.rows() if not r["ref"]] == before
        assert len(b.rows()) == 3

    async def test_the_same_scan_again_is_one_row(self, b):
        """With a number: one row in each mail that brings it. With none: one row
        for each mail, and a second read of a mail makes no new one."""
        mails = [b.mail(0), b.mail(40)]
        for _read in range(2):
            for mid in mails:
                await b.write(mid, self.doubt("PO-77"), self.doubt(amount=700))
        assert self._shape(b) == [("", 700, True), ("", 700, True), ("PO-77", 6000, True)]

    async def test_a_mark_on_a_doubt_stays(self, b):
        mail = b.mail(0)
        await b.write(mail, self.doubt())
        b.mark(mail, "dismissed")
        for version in ("fin-1", "fin-2"):
            await b.write(mail, self.doubt(), version=version)
            assert [r["state"] for r in b.rows()] == ["dismissed"]

    async def test_a_number_that_another_mail_proves_is_no_doubt(self, b):
        """PO-77 for 6,000 has a clear row from another mail, so the scan reads the
        right figure. It is a repeat. A row of its own mail proves nothing."""
        await b.write(b.mail(0), self.order("PO-77", amount=Decimal(6000)))
        res = await b.write(b.mail(40), self.doubt("po-77"), self.doubt("PO-9"))
        assert (res.written, res.kept) == (1, 1)
        assert self._shape(b) == [("PO-77", 6000, False), ("PO-9", 6000, True)]
        assert await b.write(b.mail(41), self.doubt("PO-9")) == store.WriteResult(kept=1)

    async def test_a_proven_scan_keeps_its_own_level(self, b, monkeypatch):
        """The sync deletes the first mail between the two statements. The scan then
        gets the clear key, so it must be a clear row and never one of 0.1."""
        first, second = b.mail(0), b.mail(40)
        await b.write(first, self.order("PO-77", amount=Decimal(6000)))
        real = store._doubt_keys

        async def _then_a_delete(*args: Any) -> Any:
            out = await real(*args)
            with b.p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_messages WHERE id = CAST(:m AS uuid)"),
                          {"m": first})
            return out
        monkeypatch.setattr(store, "_doubt_keys", _then_a_delete)
        assert (await b.write(second, self.doubt("PO-77"))).written == 1
        (row,) = b.rows()
        assert row["confidence"] == pytest.approx(0.3) and "doubt" not in row["dedupe_key"]

    @pytest.mark.parametrize(("sender", "doubt"), [
        ("zed@gmail.com", True), ("amy@gmail.com", False)], ids=["other", "same"])
    async def test_two_customers_at_a_free_host_with_one_number(self, b, sender, doubt):
        """PO-1 of one person is no repeat of PO-1 of another one."""
        await b.write(b.mail(0, sender="amy@gmail.com"), self.order("PO-1", amount=Decimal(6000)))
        await b.write(b.mail(40, sender=sender), self.doubt("PO-1"))
        assert self._shape(b) == [("PO-1", 6000, False), *([("PO-1", 6000, True)] if doubt else [])]

    async def test_two_mailboxes_make_one_key_of_a_doubt(self, b):
        """The fold of All inboxes reads the key."""
        other = _mailbox(b.p, b.p.org_b, b.tag)
        for box in (b.home, other):
            await b.write(b.mail(0, imid="<one@acme.test>", box=box),
                          self.doubt(), self.doubt("PO-77"), box=box)
        assert {r["dedupe_key"] for r in b.rows()} == {r["dedupe_key"] for r in b.rows(other)}

    async def test_the_stored_orders_of_a_mail(self, b):
        """In each state, and no other mail and no other mailbox. A row in doubt says
        that it is a scan."""
        mail = b.mail(0)
        pdf = b.pdf(mail)
        await b.write(mail, self.order(), self.doubt(), self.order("PO-5", amount=None))
        b.mark(mail, "done")
        await b.write(mail, self.order("PO-77", amount=Decimal(70)), att=pdf)
        await b.write(b.mail(40), self.order("PO-9"))
        other = _mailbox(b.p, b.p.org_b, b.tag)
        async with _as_member(b.p, b.p.org_b), tenant_session() as db:
            got = await store.stored_orders(db, b.home.aid, mail)
            assert await store.stored_orders(db, other.aid, mail) == []
        assert sorted(got, key=str) == sorted([
            store.Order(None, False, _PO, None, Decimal("5000.00"), "INR"),
            store.Order(None, True, _PO, None, Decimal("6000.00"), "INR"),
            store.Order(pdf, False, _PO, "PO-77", Decimal("70.00"), "INR")], key=str)

    # ── two forms of one number (MIQ-9o, task 6790) ───────────────────────────

    @staticmethod
    def _keys(rows: list[Any]) -> list[str]:
        return sorted(r["dedupe_key"].split("|")[1] for r in rows)

    @pytest.mark.parametrize("sources", ["body-first", "file-first", "one-source"])
    @pytest.mark.parametrize("two", [("PO 77", "PO-77"), ("77", "PO-77"), ("P.O. No. 77", "0077"),
                                     ("PO\u00a077", "PO-77")])
    async def test_two_forms_of_one_number_are_one_order(self, b, two, sources):
        mid = b.mail(0)
        steps = [(None, [self.order(two[0])]), (b.pdf(mid), [self.order(two[1])])]
        if sources == "one-source":
            steps = [(None, [self.order(ref) for ref in two])]
        for _read in (1, 2):
            for att, facts in steps if sources != "file-first" else steps[::-1]:
                await b.write(mid, *facts, att=att)
            assert len(b.rows()) == 1

    @pytest.mark.parametrize("rich_first", [True, False], ids=["rich-first", "poor-first"])
    @pytest.mark.parametrize("refs", [("INV-77", "77"), ("77", "INV-0077")])
    async def test_two_forms_in_one_source_keep_the_due_date(self, b, refs, rich_first):
        """One body gives "INV-77" with its due date and its direction, and "77" with
        none. The upsert of one source replaces each field, so the poor fact gets no
        write. The payable then stays in each due window."""
        mid, due = b.mail(0), date(2027, 1, 5)
        rich = self.order(refs[0], fact_type="invoice", due_on=due, quote="INV-77 due 5 Jan")
        poor = self.order(refs[1], fact_type="invoice", due_on=None, direction=None,
                          counterpart=None, confidence=0.6)
        for version in ("fin-1", "fin-1", "fin-2"):
            res = await b.write(mid, *((rich, poor) if rich_first else (poor, rich)),
                                self.order("INV-9", fact_type="invoice", amount=None),
                                version=version)
            assert (res.written, res.kept) == (2, 1)
            (row,) = [r for r in b.rows() if r["ref"] != "INV-9"]
            assert (row["ref"], row["due_on"], row["direction"], row["quote"]) \
                == (refs[0], due, "payable", "INV-77 due 5 Jan")
            assert row["confidence"] == pytest.approx(0.9)

    @pytest.mark.parametrize(("one", "two", "stays"), [
        ("due", "direction counterpart", 0), ("direction counterpart", "due", 1),
        ("due", "direction", 0), ("direction", "due", 1),
        ("due", "due direction", 1), ("due direction", "due counterpart", 0),
        ("direction", "direction counterpart", 1), ("direction", "counterpart", 0)])
    async def test_a_due_date_goes_before_more_fields(self, b, one, two, stays):
        """The kept fact is one whole fact with its own quote. No field moves to it."""
        whole = {"due": date(2027, 1, 5), "direction": "payable", "counterpart": "Acme"}
        want = [{"ref": ref, "quote": f"{ref} for INR 5,000", "due_on": None, "direction": None,
                 "counterpart": None} | {
                     "due_on" if k == "due" else k: whole[k] for k in has.split()}
                for ref, has in (("INV-77", one), ("77", two))]
        res = await b.write(b.mail(0), *(self.order(fact_type="invoice", **w) for w in want))
        (row,) = b.rows()
        assert {k: row[k] for k in want[stays]} == want[stays]
        assert (res.written, res.kept) == (1, 1)

    async def test_equal_forms_in_one_source_keep_the_first(self, b):
        def bill(ref: str, **over: Any) -> Fact:
            return self.order(ref, fact_type="invoice", **over)
        await b.write(b.mail(0), bill("INV-77", title="one"), bill("77", title="two"),
                      bill("INV-77", amount=Decimal(6)))
        assert sorted((r["amount"], r["ref"], r["title"]) for r in b.rows()) == [
            (6, "INV-77", "Order"), (5000, "INV-77", "one")]

    @pytest.mark.parametrize(("one", "two", "far"), [
        ("PO 77", "PO-77", 1), ("PO-77", "77", 1),
        ("0077", "77", 2), ("PO-001", "1", 2), ("A00B1", "A0B1", 2), ("PO/2026/07", "PO/2026/7", 2),
    ])
    @pytest.mark.parametrize("where", ["one-mail", "one-thread", "two-threads", "empty", "none"])
    async def test_the_zeros_count_in_two_threads(self, b, one, two, far, where):
        """Review of c84f6301c3, P1. A colleague forwards PO-001 of vendor A, and another
        one forwards 1 of vendor B, for one amount. The sender has one domain."""
        threads = {"one-mail": ("t", "t"), "one-thread": ("t", "t"), "two-threads": ("t", "u"),
                   "empty": ("", ""), "none": (None, None)}[where]
        first = b.mail(0, thread=threads[0], sender="asha@own.test")
        second = first if where == "one-mail" else b.mail(
            30, thread=threads[1], sender="ravi@own.test")
        want, file = 1 if where in ("one-mail", "one-thread") else far, b.pdf(second)
        for _read in (1, 2):
            await b.write(first, self.order(one))
            await b.write(second, self.order(two), att=file)
            if want == 2:  # The text of the second mail is the text of its number.
                await b.write(second, self.order())
            assert len([r for r in b.rows() if r["ref"]]) == want
        assert all(r["ref"] for r in b.rows())

    async def test_a_thread_of_another_mailbox_is_not_near(self, b):
        """The row is of this mailbox, but its mail moved. Then no thread proves it."""
        other = _mailbox(b.p, b.p.org_b, b.tag)
        first = b.mail(0, thread="t")
        await b.write(first, self.order("0077"))
        with b.p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET account_id = CAST(:a AS uuid) "
                           "WHERE id = CAST(:m AS uuid)"), {"a": other.aid, "m": first})
        await b.write(b.mail(1, thread="t"), self.order("77"))
        assert [r["ref"] for r in b.rows()] == ["0077", "77"]

    @pytest.mark.parametrize(("thread", "doubt"), [("t", False), ("u", True)])
    async def test_the_zeros_of_another_thread_prove_no_scan(self, b, thread, doubt):
        await b.write(b.mail(0, thread="t"), self.order("0077", amount=Decimal(6000)))
        await b.write(b.mail(1, thread=thread), self.doubt("77"))
        assert [r["confidence"] < 0.2 for r in b.rows()] == [False, *([True] if doubt else [])]

    async def test_two_colleagues_chase_a_number_that_joined_another_thread(self, b):
        """A limit of §6.2, too high. The mail of the thread left no trace of its number,
        so the thread has no row that takes the chases."""
        await b.write(b.mail(0, thread="t-1"), self.order("PO 77"))
        await b.write(b.mail(1, thread="t-2"), self.order("PO-77"))
        for who in ("asha@acme.test", "ravi@acme.test"):
            await b.write(b.mail(2, thread="t-2", sender=who), self.order())
        assert [r["ref"] for r in b.rows()] == ["PO 77", None, None]

    @pytest.mark.parametrize("number_first", [True, False], ids=["number-first", "body-first"])
    async def test_another_form_in_a_later_mail_joins_and_holds(self, again, number_first):
        """The first mail gives PO-77. The later one has "PO 77" in a PDF, and its text
        gives the amount alone."""
        before = [dict(r) for r in again.rows()]
        steps = [(again.pdf(again.second), [self.order("PO 77")]), (None, [self.order()])]
        for version in ("fin-1", "fin-2"):
            res = await again.read(*(steps if number_first else steps[::-1]), version=version)
            assert [dict(r) for r in again.rows()] == before
            assert res[0 if number_first else 1].numbers == {(_PO, Decimal("5000.00"), "INR")}

    @pytest.mark.parametrize("over", [
        {"amount": Decimal("5000.01")}, {"currency": "USD"}, {"currency": None},
        {"fact_type": "quote"}, {"ref": "PO-78"}, {"ref": "PO 77 A"}, {"sender": "a@other.test"},
        {"sender": None}, {"box": "other"},
    ], ids=lambda over: next(iter(over)))
    async def test_a_form_alone_never_joins(self, b, over):
        over, other = dict(over), _mailbox(b.p, b.p.org_b, b.tag)
        box = other if over.pop("box", None) else b.home
        sender = over.pop("sender", "Buyer@Acme.test")
        await b.write(b.mail(0), self.order("No. 77"))
        res = await b.write(b.mail(1, box=box, sender=sender),
                            self.order(**{"ref": "77", **over}), box=box)
        assert (res.written, res.kept, len([*b.rows(), *b.rows(other)])) == (1, 0, 2)

    async def test_two_people_at_a_free_host_with_two_forms(self, b):
        """The exact key of the second person can be the row of the first one. So the
        row of the sender goes before the exact key."""
        ravi, priya = "ravi@gmail.com", "priya@gmail.com"
        await b.write(b.mail(0, sender=ravi), self.order("PO 1"))
        mid = b.mail(1, sender=priya)
        await b.write(mid, self.order("PO-1"))
        rows = [dict(r) for r in b.rows()]
        assert [r["counterpart_email"] for r in rows] == [ravi, priya]
        mail = b.mail(2, sender=priya)  # "PO 1" is the exact key of Ravi.
        res = await b.write(mail, self.order(), self.order("PO 1"))
        assert (res.written, res.kept) == (1, 1)
        # Her row holds the number, so a file with the amount alone gets no row.
        assert res.numbers == {(_PO, Decimal("5000.00"), "INR")}
        assert [dict(r) for r in b.rows()][:2] == rows

    @pytest.mark.parametrize("kind", ["payment_confirmation", "credit_note"])
    async def test_two_forms_of_an_invoice_are_two_payments(self, b, kind):
        """In one mail they are one. The number can be the one of the invoice, so two
        mails can be two equal parts."""
        first, second = b.mail(0), b.mail(40)
        one, two = (("CN 9", "CN-9") if kind == "credit_note" else ("INV 9", "INV-9"))
        for _read in (1, 2):
            await b.write(first, self.order(one, fact_type=kind))
            await b.write(first, self.order(two, fact_type=kind), att=b.pdf(first))
            assert self._keys(b.rows()) == [one.lower()]
        for _read in (1, 2):
            await b.write(second, self.order(two, fact_type=kind))
            await b.write(second, self.order(one[-1], fact_type=kind), att=b.pdf(second))
            assert [str(r["message_id"]) for r in b.rows()] == [first, second]
        # The same spelling in a third mail counts once, as before.
        assert (await b.write(b.mail(80), self.order(two, fact_type=kind))).kept == 1

    @pytest.mark.parametrize("state", ["open", "done"])
    async def test_an_old_key_takes_another_form(self, b, state):
        """The row of before keeps each field, and a new row has the key of before."""
        first = b.mail(0)
        await b.write(first, self.order("PO 0077"))
        b.mark(first, state)
        (row,) = b.rows()
        assert row["dedupe_key"] == "purchase_order|po 0077|5000.00|inr|acme.test"
        for n, ref in enumerate(("PO-0077", "0077", "p.o. 0077"), 1):
            await b.write(b.mail(n), self.order(ref))
        assert [dict(r) for r in b.rows()] == [dict(row)]
        await b.write(b.mail(9), self.order("PO-0088"))
        assert b.rows()[1]["dedupe_key"] == "purchase_order|po-0088|5000.00|inr|acme.test"

    @pytest.mark.parametrize("state", ["open", "done", "dismissed"])
    async def test_a_second_read_with_another_form_keeps_the_mark(self, b, state):
        """A double of before the release: the first mail has its row, and the second
        one too. A new read of the second mail keeps its own row and its mark, so it
        removes no order."""
        first, second = b.mail(0), b.mail(1)
        await b.write(first, self.order("PO 77"))
        await b.write(second, self.order("PO-99"))
        with b.p.admin_engine.begin() as c:  # The writer of before made this row.
            c.execute(text(
                "UPDATE email_insights SET ref = 'PO-77', state = :s, "
                "dedupe_key = replace(dedupe_key, 'po-99', 'po-77') "
                "WHERE message_id = CAST(:m AS uuid)"), {"s": state, "m": second})
        ids = [(r["id"], r["state"]) for r in b.rows()]
        for version, ref in (("fin-1", "77"), ("fin-2", "P.O. 77"), ("fin-2", "PO-77")):
            assert (await b.write(second, self.order(ref), version=version)).written == 1
            assert [(r["id"], r["state"]) for r in b.rows()] == ids

    async def test_a_done_row_goes_before_an_older_open_one(self, b):
        """One body gave "PO 1" and "PO-1" before the release, and the member marked the
        newer row as done. A new version joins that row, so the mark stays."""
        mid = b.mail(0)
        await b.write(mid, self.order("PO 1"))
        await b.write(mid, self.order("PO-9"))
        with b.p.admin_engine.begin() as c:  # The writer of before made this row.
            done = c.execute(text(
                "UPDATE email_insights SET ref = 'PO-1', state = 'done', "
                "created_at = created_at + interval '1 day', "
                "dedupe_key = replace(dedupe_key, 'po-9', 'po-1') "
                "WHERE account_id = CAST(:a AS uuid) AND ref = 'PO-9' RETURNING id"),
                {"a": b.home.aid}).scalar_one()
        assert sorted(r["state"] for r in b.rows()) == ["done", "open"]
        await b.write(mid, self.order("PO 1"), self.order("PO-1"), version="fin-2")
        assert [(r["id"], r["state"]) for r in b.rows()] == [(done, "done")]

    async def test_an_open_order_goes_before_a_dismissed_one(self, b):
        """The member dismissed one row of a double. A later version of the mail with
        the open row never removes it for the dismissed one, and a new mail adds none."""
        first, second = b.mail(0), b.mail(1)
        await b.write(first, self.order("PO 77"))
        await b.write(second, self.order("PO-99"))
        with b.p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE email_insights SET ref = 'PO-77', "
                "dedupe_key = replace(dedupe_key, 'po-99', 'po-77') "
                "WHERE message_id = CAST(:m AS uuid)"), {"m": second})
        b.mark(first, "dismissed")
        async with _as_member(b.p, b.p.org_b), tenant_session() as db:
            row = {**store._clean(self.order("77")), "dedupe_key": "x"}
            joins = {"aid": b.home.aid, "mid": b.mail(3), "att": None,
                     "sender": "buyer@acme.test", "free": ["gmail.com"]}
            who = store._Parties(db, joins, SimpleNamespace(mailbox="me@own.test", org_domains=[]))
            assert "|po-77|" in await store._stored_key(db, row, joins, who)
        for mid in (second, b.mail(2)):
            await b.write(mid, self.order("77"), version="fin-2")
            assert [r["state"] for r in b.rows()] == ["dismissed", "open"]

    async def test_two_writers_with_two_forms_make_one_row(self, b):
        waited = await self._overlap(b, (b.mail(0), None, self.order("PO 77")),
                                     (b.mail(1), None, self.order("PO-77")))
        assert (waited, len(b.rows())) == (True, 1)

    @pytest.mark.parametrize(("sender", "kind", "proven"), [
        ("Other@Acme.test", _PO, True), ("a@other.test", _PO, False),
        ("Buyer@Acme.test", _PAID, False)], ids=["same-company", "other-company", "payment"])
    async def test_another_form_proves_a_scan(self, b, sender, kind, proven):
        await b.write(b.mail(0), self.order("No. 77", amount=Decimal(6000), fact_type=kind))
        res = await b.write(b.mail(40, sender=sender), replace(self.doubt("77"), fact_type=kind))
        assert (res.written, res.kept) == ((0, 1) if proven else (1, 0))
        assert [r["confidence"] < 0.2 for r in b.rows()] == ([False] if proven else [False, True])
        # A row of its own mail proves nothing.
        mail = b.mail(80)
        await b.write(mail, self.order("PO 88", amount=Decimal(88), fact_type=kind))
        res = await b.write(mail, replace(self.doubt("88", 88), fact_type=kind), att=b.pdf(mail))
        assert res.written == 1 and b.rows()[-1]["confidence"] < 0.2

    # ── the vendor of a forward (MIQ-9p, tasks 6793 and 6571) ─────────────────

    @pytest.fixture
    def f(self, b):
        """Vendor A and vendor B. ``fwd`` is a mail of a colleague that forwards one of
        them. The mailbox has the domain of the colleagues."""
        own = f"-{b.tag}@t14a.test"
        b.asha, b.ravi = f"asha{own}", f"ravi{own}"
        b.firms = {"a": ("Billing@Acme.test", "Acme Pvt Ltd"),
                   "b": ("ar@brown.test", "Brown Steel"),
                   "ga": ("ravi@gmail.com", "Ravi Works"), "gb": ("priya@gmail.com", "Priya Works")}

        def fwd(firm: str, day: float = 0, **over: Any) -> str:
            return b.mail(day, **{"sender": b.asha, "thread": f"t-{uuid.uuid4().hex}",
                                  "body": _from(b.firms[firm][0]), **over})

        def bill(firm: str, ref: str | None = "INV-1", **over: Any) -> Fact:
            return self.order(ref, **{"fact_type": "invoice", "counterpart": b.firms[firm][1],
                                      **over})
        b.fwd, b.bill = fwd, bill
        b.shape = lambda: sorted((r["counterpart"] or "", r["ref"] or "") for r in b.rows())
        b.key = f"invoice|inv-1|5000.00|inr|{own.rpartition('@')[2]}"
        return b

    BOTH = (("Acme Pvt Ltd", "INV-1"), ("Brown Steel", "INV-1"))

    @pytest.mark.parametrize("order", ["ab", "ba"])
    @pytest.mark.parametrize("source", ["pdf", "body"])
    @pytest.mark.parametrize("who", ["one-colleague", "two-colleagues"])
    @pytest.mark.parametrize("firms", [("a", "b"), ("ga", "gb")], ids=["companies", "gmail"])
    async def test_two_vendors_behind_a_colleague_are_two_orders(self, f, order, source, who, firms):
        first, second = firms if order == "ab" else firms[::-1]
        mails = [f.fwd(first), f.fwd(second, 1, sender=f.asha if who == "one-colleague" else f.ravi)]
        files = {mid: f.pdf(mid) for mid in mails} if source == "pdf" else {}
        for _read in (1, 2):
            for mid, firm in zip(mails, (first, second), strict=True):
                await f.write(mid, f.bill(firm), att=files.get(mid))
            assert len(f.rows()) == 2
            assert f.rows()[0]["dedupe_key"] == f.key
        end = f.rows()[1]["dedupe_key"].removeprefix(f.key + "|")
        assert re.fullmatch("[0-9a-f]{16}", end)  # No address and no domain.

    @pytest.mark.parametrize(("one", "two"), [("INV-1", "1"), ("1", "Invoice 1")])
    async def test_two_vendors_with_two_forms(self, f, one, two):
        first, second = f.fwd("a"), f.fwd("b", 1)
        for _read in (1, 2):
            await f.write(first, f.bill("a", one))
            await f.write(second, f.bill("b", two))
            assert [r["ref"] for r in f.rows()] == [one, two]
        # The exact key of the second one was free, so it has no new form.
        assert [r["dedupe_key"].count("|") for r in f.rows()] == [4, 4]

    async def test_two_vendors_give_two_credits(self, f):
        """Two proofs split each type, also when each mail is its own payment."""
        for firm in ("a", "b"):
            await f.write(f.fwd(firm), f.bill(firm, fact_type="credit_note"))
        assert f.shape() == [*self.BOTH]

    @pytest.mark.parametrize("number_first", [True, False], ids=["number-first", "body-first"])
    async def test_the_text_of_the_second_vendor_joins_its_own_number(self, f, number_first):
        await f.write(f.fwd("a"), f.bill("a"))
        mid = f.fwd("b", 1)
        steps = [(f.pdf(mid), [f.bill("b")]), (None, [f.bill("b", None)])]
        for version in ("fin-1", "fin-1", "fin-2"):
            numbers: set[store.Money] = set()
            for att, facts in steps if number_first else steps[::-1]:
                async with _as_member(f.p, f.p.org_b), tenant_session() as db:
                    res = await store.write_facts(db, f.home.aid, mid, att, version, facts,
                                                  numbers=numbers)
                numbers |= res.numbers
            assert f.shape() == [*self.BOTH]

    @pytest.mark.parametrize(("name", "header"), [
        ("Acme", "a"), ("Acme Pvt Ltd", "a"), ("ACME", "b"), (None, "b")])
    async def test_two_colleagues_forward_one_invoice(self, f, name, header):
        first, second = f.fwd("a"), f.fwd(header, 1, sender=f.ravi)
        for _read in (1, 2):
            await f.write(first, f.bill("a"))
            await f.write(second, f.bill("a", counterpart=name))
            assert f.shape() == [self.BOTH[0]]

    @pytest.mark.parametrize(("over", "name"), [
        ({"body": "Please pay."}, "Brown Steel"),
        ({"body": _from("ar@brown.test") + _from("x@third.test")}, "Brown Steel"),
        ({"body": _from("ar@brown.test") + "\nFrom: Third Man\nSent: x"}, "Brown Steel"),
        ({"body": "From: Bill Brown\nSent: Monday"}, "Brown Steel"),
        ({"body": _from("billing@acme.test")}, "Brown Steel"),
        ({}, None), ({}, "Pvt Ltd"), ({}, "Acme")])
    @pytest.mark.parametrize("ref", ["INV-1", None])
    @pytest.mark.parametrize("swap", [False, True])
    async def test_one_signal_never_splits(self, f, over, name, ref, swap):
        steps = [(f.fwd("a"), f.bill("a", ref)),
                 (f.fwd("b", 1, **over), f.bill("b", ref, counterpart=name))]
        for mid, fact in steps[::-1] if swap else steps:
            await f.write(mid, fact)
        assert len(f.rows()) == 1

    @pytest.mark.parametrize("order", ["ab", "ba"])
    @pytest.mark.parametrize("thread", [None, "t"], ids=["two-threads", "one-thread"])
    async def test_two_vendors_with_no_number_behind_one_colleague(self, f, order, thread):
        over = {"thread": thread} if thread else {}
        mails = {firm: f.fwd(firm, n, **over) for n, firm in enumerate(order)}
        again = {firm: f.fwd(firm, 3, **over) for firm in order}
        for version in ("fin-1", "fin-2"):
            for of in (mails, again):  # The second mail of each vendor joins its own row.
                for firm in order:
                    await f.write(of[firm], f.bill(firm, None), version=version)
            assert f.shape() == [("Acme Pvt Ltd", ""), ("Brown Steel", "")]
            assert {str(r["message_id"]) for r in f.rows()} == set(mails.values())

    async def test_two_vendors_of_one_day_with_no_message_id(self, f):
        """The key of a new group is then the day, so the second vendor names itself."""
        mails = [(f.fwd(firm, n / 10, imid=None), f.bill(firm, None))
                 for n, firm in enumerate("abab")]
        for version in ("fin-1", "fin-2"):
            for mid, fact in mails:
                await f.write(mid, fact, version=version)
            assert f.shape() == [("Acme Pvt Ltd", ""), ("Brown Steel", "")]
        one, two = (r["dedupe_key"] for r in f.rows())
        assert one.endswith("|2026-01-05") and re.fullmatch(
            re.escape(one) + r"\|[0-9a-f]{16}", two)

    @pytest.mark.parametrize("number_first", [True, False], ids=["number-first", "plain-first"])
    async def test_a_number_takes_no_plain_fact_of_another_vendor(self, f, number_first):
        """One thread. The number of vendor B takes the plain fact of B only."""
        plain = [(f.fwd("a", thread="t"), f.bill("a", None)),
                 (f.fwd("b", 40, thread="t"), f.bill("b", None))]
        number = [(f.fwd("b", 1, thread="t"), f.bill("b"))]
        for mid, fact in number + plain if number_first else plain + number:
            await f.write(mid, fact)
        assert f.shape() == [("Acme Pvt Ltd", ""), ("Brown Steel", "INV-1")]

    @pytest.mark.parametrize("route", [
        "the-vendor-itself", "a-colleague-with-no-header", "a-colleague-in-another-thread",
        "both-vendors-in-the-headers", "a-second-read-with-no-name"])
    async def test_a_number_that_comes_again_takes_no_other_vendor(self, f, route):
        """INV-1 of Acme and a plain bill of Brown, in one thread. The number comes again,
        and nothing proves that THIS mail is not of Brown. The row of the number took each
        plain fact that it can take when it came, so it takes none now."""
        acme = f.fwd("a", thread="t")
        await f.write(acme, f.bill("a"))
        await f.write(f.fwd("b", 1, thread="t"), f.bill("b", None))
        before = [(r["id"], r["dedupe_key"]) for r in f.rows()]
        assert f.shape() == [("Acme Pvt Ltd", "INV-1"), ("Brown Steel", "")]
        both = _from("ar@brown.test") + "\n" + _from("billing@acme.test")
        mid, bill = {
            "the-vendor-itself": lambda: (
                f.mail(2, sender="billing@acme.test", thread="u"), f.bill("a")),
            "a-colleague-with-no-header": lambda: (
                f.fwd("a", 2, body="Any news?", thread="t"), f.bill("a", counterpart=None)),
            "a-colleague-in-another-thread": lambda: (
                f.fwd("a", 2, body="Any news?", sender=f.ravi), f.bill("a")),
            "both-vendors-in-the-headers": lambda: (
                f.fwd("a", 2, body=both, thread="t"), f.bill("a")),
            "a-second-read-with-no-name": lambda: (acme, f.bill("a", counterpart=None)),
        }[route]()
        for version in ("fin-1", "fin-1", "fin-2"):  # The second read has no name to compare.
            await f.write(mid, bill, version=version)
            assert [(r["id"], r["dedupe_key"]) for r in f.rows()] == before

    @pytest.mark.parametrize("held", [False, True], ids=["exact-key", "key-with-the-vendor"])
    @pytest.mark.parametrize("header", [True, False])
    @pytest.mark.parametrize("again", [
        "the-same", "no-name", "another-spelling", "text-then-pdf", "pdf-then-text"])
    async def test_a_number_two_times_in_one_mail_takes_the_plain_fact(self, f, again, header, held):
        """The summary and the table both give INV-1. The first fact makes the row, so the
        second one finds it, and that row was NOT there before. With two sources, the first
        write took the plain bill already, so the second one has none to take."""
        if held:  # INV-1 of another vendor has the exact key, in another thread.
            await f.write(f.fwd("b"), f.bill("b"))
        body = {} if header or held else {"body": "Please pay."}
        await f.write(f.fwd("a", 1, thread="t", **body), f.bill("a", None))
        mid, one = f.fwd("a", 2, thread="t", **body), f.bill("a")
        two = {"no-name": f.bill("a", counterpart=None),
               "another-spelling": f.bill("a", "INV 1")}.get(again, one)
        steps = {"text-then-pdf": [(None, [one]), (f.pdf(mid), [two])],
                 "pdf-then-text": [(f.pdf(mid), [one]), (None, [two])],
                 }.get(again, [(None, [one, two])])
        for version in ("fin-1", "fin-1", "fin-2"):
            for att, facts in steps:
                await f.write(mid, *facts, att=att, version=version)
            assert f.shape() == [*self.BOTH][:1 + held]

    @pytest.mark.parametrize("names", [("Acme Pvt Ltd", None), (None, "Acme Pvt Ltd")])
    async def test_a_number_two_times_uses_the_proof_of_each_fact(self, f, names):
        """One of the two facts gives no name. It is no reason to take the bill of Brown."""
        await f.write(f.fwd("b", thread="t"), f.bill("b", None))
        await f.write(f.fwd("a", 1, thread="t"), *(f.bill("a", counterpart=n) for n in names))
        assert sorted(r["ref"] or "" for r in f.rows()) == ["", "INV-1"]

    async def test_a_new_number_takes_not_the_one_plain_fact_of_another_vendor(self, f):
        """No second plain fact is there, so only the proof against the number keeps it."""
        await f.write(f.fwd("b", thread="t"), f.bill("b", None))
        mid = f.fwd("a", 1, thread="t")
        for _read in (1, 2):
            await f.write(mid, f.bill("a"))
            assert f.shape() == [("Acme Pvt Ltd", "INV-1"), ("Brown Steel", "")]

    async def test_a_number_with_no_vendor_takes_no_two_vendors(self, f):
        """Two plain bills are proven to be of two vendors, so one number is not both. The
        mail of the number does not say which one it is. The double shows."""
        for firm in "ab":
            await f.write(f.fwd(firm, thread="t"), f.bill(firm, None))
        mid = f.fwd("a", 1, body="Any news?", thread="t")
        for _read in (1, 2):
            await f.write(mid, f.bill("a", counterpart=None))
            assert [r["ref"] for r in f.rows()] == [None, None, "INV-1"]

    async def test_a_number_with_no_name_takes_the_plain_fact_of_its_vendor(self, f):
        for firm in "ab":
            await f.write(f.fwd(firm, thread="t"), f.bill(firm, None))
        await f.write(f.fwd("a", 1, thread="t"), f.bill("a", counterpart=None))
        assert f.shape() == [("", "INV-1"), ("Brown Steel", "")]

    @pytest.mark.parametrize("own", [True, False])
    async def test_a_number_takes_no_row_whose_text_it_did_not_read(self, f, monkeypatch, own):
        """Above the limit of the texts, nothing proves the vendor of a row. It stays. The
        row of the mail itself goes first, so the limit does not keep that one."""
        for n, name in enumerate(("Brown Steel", "Cole Works")):
            await f.write(f.fwd("b", n, body=_from(f"ar@v{n}.test"), thread="t"),
                          f.bill("b", None, counterpart=name))
        mid = f.fwd("a", 9, thread="t")
        if own:
            await f.write(mid, f.bill("a", None))
        assert [r["ref"] for r in f.rows()] == [None] * (2 + own)
        monkeypatch.setattr(store, "MAX_TEXTS", 1)
        await f.write(mid, f.bill("a"), att=f.pdf(mid))
        assert f.shape() == [("Acme Pvt Ltd", "INV-1"), ("Brown Steel", ""), ("Cole Works", "")]

    @pytest.mark.parametrize("state", ["open", "done", "dismissed"])
    async def test_the_second_vendor_keeps_its_key(self, f, state):
        first, second = f.fwd("a"), f.fwd("b", 1)
        await f.write(first, f.bill("a"))
        await f.write(second, f.bill("b"))
        f.mark(second, state)
        before = [(r["id"], r["dedupe_key"], r["state"]) for r in f.rows()]
        for version in ("fin-1", "fin-2"):
            for mid, name in ((second, "Brown Steel"), (second, None), (f.fwd("b", 5), "Brown")):
                await f.write(mid, f.bill("b", counterpart=name), version=version)
                assert [(r["id"], r["dedupe_key"], r["state"]) for r in f.rows()] == before

    @pytest.mark.parametrize("sender", ["asha@partner.test", "asha@gmail.com"])
    @pytest.mark.parametrize("ref", ["INV-1", None])
    async def test_only_an_own_domain_forwards(self, f, sender, ref):
        """The limit of task 6571: a forward by a person of another company. With the
        domain in ``org_domains``, the person is a colleague."""
        for n, firm in enumerate("ab"):
            await f.write(f.fwd(firm, n, sender=sender), f.bill(firm, ref))
        assert len(f.rows()) == 1
        with f.p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_assistant_settings SET org_domains = :d "
                           "WHERE account_id = CAST(:a AS uuid)"),
                      {"d": ["https://no", "@Partner.TEST ", "gmail.com"], "a": f.home.aid})
        await f.write(f.fwd("b", 2, sender=sender), f.bill("b", ref))
        assert len(f.rows()) == (2 if "partner" in sender else 1)

    async def test_a_mailbox_at_a_free_host_has_no_colleague(self, f):
        with f.p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_accounts SET email_address = :e "
                           "WHERE id = CAST(:a AS uuid)"),
                      {"e": f"me-{f.tag}@gmail.com", "a": f.home.aid})
        for n, firm in enumerate("ab"):
            await f.write(f.fwd(firm, n), f.bill(firm))
            await f.write(f.fwd(firm, n, sender=f"me-{f.tag}@gmail.com"), f.bill(firm))
        assert len(f.rows()) == 2  # One for each sender, as before.

    async def test_the_vendor_is_in_no_column_and_no_log(self, f, capsys, caplog):
        await f.write(f.fwd("ga"), f.bill("ga"))
        await f.write(f.fwd("gb", 1), f.bill("gb"))
        rows = f.rows()
        assert [r["counterpart_email"] for r in rows] == [f.asha] * 2
        said = capsys.readouterr()
        for seen in (repr([dict(r) for r in rows]), said.out, said.err, caplog.text):
            assert "priya@" not in seen and "ravi@gmail" not in seen

    async def _read(self, f, mid: str, *steps: tuple[str | None, Fact], version="fin-1") -> None:
        """The writes of one mail, as the job does them."""
        numbers: set[store.Money] = set()
        for att, fact in steps:
            async with _as_member(f.p, f.p.org_b), tenant_session() as db:
                res = await store.write_facts(db, f.home.aid, mid, att, version, [fact],
                                              numbers=numbers)
            numbers |= res.numbers

    @pytest.mark.parametrize("firm", ["a", "ga"], ids=["company", "gmail"])
    @pytest.mark.parametrize("direct_first", [True, False], ids=["vendor-first", "forward-first"])
    @pytest.mark.parametrize("body_first", [True, False], ids=["body-first", "file-first"])
    @pytest.mark.parametrize("name", ["same", "short", None])
    async def test_a_forward_of_a_direct_invoice_counts_once(self, f, firm, direct_first,
                                                             body_first, name):
        """Task 6571. The two mails have the number in a PDF and the amount alone in the
        text. The two threads differ, and so do the two forms of the number."""
        company = f.firms[firm][1]
        name = {"same": company, "short": company.split()[0]}.get(name)
        direct = f.mail(0, sender=f.firms[firm][0], thread="t-direct")
        mails = [(direct, f.pdf(direct), f.bill(firm)), (fw := f.fwd(firm, 1), f.pdf(fw), f.bill(
            firm, "INV 1", counterpart=name))]
        for version in ("fin-1", "fin-1", "fin-2"):
            for mid, att, fact in mails if direct_first else mails[::-1]:
                steps = [(att, fact), (None, replace(fact, ref=None))]
                await self._read(f, mid, *(steps[::-1] if body_first else steps), version=version)
            (row,) = f.rows()
            assert str(row["message_id"]) == mails[0 if direct_first else 1][0]
            assert row["counterpart_email"] == (
                f.firms[firm][0].lower() if direct_first else f.asha)

    @pytest.mark.parametrize("direct_first", [True, False], ids=["vendor-first", "forward-first"])
    @pytest.mark.parametrize("over", [
        {"body": "Please pay."}, {"body": _from("ar@brown.test")},
        {"body": _from("billing@acme.test") + _from("ar@brown.test")},
        {"body": _from("billing@acme.test") + "\nFrom: Bill Brown\nSent: x"},
        {"counterpart": "Brown Steel"}, {"direction": "receivable"}, {"direction": None},
        {"amount": Decimal(6000)}, {"currency": "USD"}, {"ref": "INV-2"}, {"ref": "INV-01"},
        {"fact_type": "purchase_order"}, {"sender": "x@partner.test"}],
        ids=lambda over: "-".join(over) + str(len(str(over))))
    async def test_no_join_with_a_proof_missing(self, f, direct_first, over):
        """A wrong join removes a real order with no trace, so each doubt is a double."""
        mail = {k: v for k, v in over.items() if k in ("body", "sender")}
        fact = {k: v for k, v in over.items() if k not in mail}
        steps = [(f.mail(0, sender="billing@acme.test"), f.bill("a")),
                 (f.fwd("a", 1, **mail), f.bill("a", **fact))]
        for _read in (1, 2):
            for mid, one in steps if direct_first else steps[::-1]:
                await f.write(mid, one)
            assert len(f.rows()) == 2

    async def test_our_order_and_the_order_of_the_vendor(self, f):
        """A colleague sends OUR PO-77 to a vendor, and the reply chain has both sides.
        The headers name the vendor, for a payable and for a receivable. The answer of the
        vendor joins our order. Its own PO-77 to us is another order."""
        chain = _from(f.ravi) + "\n" + _from("sales@acme.test") + "\n" + _from(f.asha)
        ours = self.order("PO-77", counterpart="Acme", direction="payable")
        theirs = replace(ours, direction="receivable")
        await f.write(f.fwd("a", body=chain), ours)
        await f.write(f.mail(1, sender="sales@acme.test"), ours)
        assert [r["direction"] for r in f.rows()] == ["payable"]
        await f.write(f.mail(2, sender="sales@acme.test"), theirs)
        await f.write(f.fwd("a", 3, body=chain), theirs)
        assert [r["direction"] for r in f.rows()] == ["payable", "receivable"]

    async def test_a_new_bill_above_an_old_mail(self, f):
        """A colleague quotes an old mail of vendor A and attaches a new bill of vendor B.
        The headers name A only. The name of the bill keeps the order."""
        await f.write(f.mail(0, sender="billing@acme.test"), f.bill("a"))
        mid = f.fwd("a", 1)
        await f.write(mid, f.bill("b"), att=f.pdf(mid))
        assert f.shape() == [*self.BOTH]

    @pytest.mark.parametrize("direct_first", [True, False])
    @pytest.mark.parametrize("kind", ["payment_confirmation", "credit_note"])
    async def test_money_that_moved_never_joins_two_senders(self, f, kind, direct_first):
        steps = [(f.mail(0, sender="billing@acme.test"), f.bill("a", fact_type=kind)),
                 (f.fwd("a", 1), f.bill("a", fact_type=kind))]
        for _read in (1, 2):
            for mid, fact in steps if direct_first else steps[::-1]:
                await f.write(mid, fact)
            assert len(f.rows()) == 2

    async def test_the_second_vendor_joins_its_direct_invoice(self, f):
        """Tasks 6793 and 6571 at one time: A and B behind one colleague, and each of them
        sends its own invoice too."""
        for n, firm in enumerate("abab"):
            await f.write(f.fwd(firm, n), f.bill(firm))
            await f.write(f.mail(n, sender=f.firms[firm][0]), f.bill(firm))
            assert f.shape() == [*self.BOTH][:n + 1]

    async def test_the_known_vendor_goes_first(self, f):
        """The text of vendor B gives the number and no name, so nothing proves that it is
        not vendor A. The row of B still goes before the older row of A. Else the number
        of A takes the second order of B."""
        await f.write(f.fwd("a"), f.bill("a"))
        mid = f.fwd("b", 1)
        await self._read(f, mid, (f.pdf(mid), f.bill("b")))
        await f.write(mid, f.bill("b", None), att=f.pdf(mid))
        await f.write(mid, f.bill("b", counterpart=None))
        assert [r["ref"] for r in f.rows() if str(r["message_id"]) == mid] == ["INV-1"]
        joins = {"aid": f.home.aid, "mid": mid, "att": None, "sender": f.asha,
                 "free": ["gmail.com"]}
        async with _as_member(f.p, f.p.org_b), tenant_session() as db:
            box = SimpleNamespace(mailbox=f.asha, org_domains=[])
            who = store._Parties(db, joins, box)
            await who.load()
            row = {**store._clean(f.bill("b", counterpart=None)), "dedupe_key": f.key}
            key = await store._stored_key(db, row, joins, who)
        assert key == f.rows()[1]["dedupe_key"] != f.key

    @pytest.mark.parametrize("sender", ["billing@acme.test", "stranger@acme.test"])
    async def test_a_direct_invoice_proves_a_scan_of_a_forward(self, f, sender):
        await f.write(f.mail(0, sender=sender), f.bill("a", amount=Decimal(6000)))
        res = await f.write(f.fwd("a", 1), replace(
            self.doubt("INV-1"), fact_type="invoice", counterpart="Acme"))
        assert (res.written, res.kept, len(f.rows())) == (0, 1, 1)

    async def test_a_mail_of_an_outside_sender_costs_no_more_statements(self, f):
        """The same statements as before. A text is read only when a colleague has a row
        of the same order."""
        from sqlalchemy import event
        mid, seen = f.mail(0, sender="billing@acme.test"), []

        async def count(*facts: Fact) -> list[str]:
            seen.clear()
            async with _as_member(f.p, f.p.org_b), tenant_session() as db:
                engine = db.get_bind()
                engine = getattr(engine, "engine", engine)
                event.listen(engine, "before_cursor_execute", hook)
                try:
                    await store.write_facts(db, f.home.aid, mid, None, "fin-1", list(facts))
                finally:
                    event.remove(engine, "before_cursor_execute", hook)
            return list(seen)

        def hook(_c, _cur, sql, *_a):
            seen.append(sql)
        # message, opt-in, lock, forms, upsert, held, drop, group, delete, upsert, mark
        usual = await count(f.bill("a"), f.bill("a", None, amount=Decimal(7)))
        assert len(usual) == 11 and not any("body_text" in q for q in usual)
        await f.write(f.fwd("a", 1), f.bill("a", "INV-5"))
        with_a_colleague = await count(f.bill("a", "INV-5"))
        assert sum("body_text" in q for q in with_a_colleague) == 1

    async def test_the_text_of_another_mailbox_is_never_read(self, f):
        """The row is of this mailbox, but its mail moved. Its vendor is not known."""
        other = _mailbox(f.p, f.p.org_b, f.tag)
        first = f.fwd("a")
        await f.write(first, f.bill("a"))
        with f.p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET account_id = CAST(:a AS uuid) "
                           "WHERE id = CAST(:m AS uuid)"), {"a": other.aid, "m": first})
        await f.write(f.fwd("b", 1), f.bill("b"))
        assert f.shape() == [self.BOTH[0]]

    async def _overlap(self, b, first, second) -> bool:
        """Run *second* while the transaction of *first* is open. True when
        *second* waited."""
        async def put(db: Any, step: Any) -> None:
            mid, att, fact = step
            await store.write_facts(db, b.home.aid, mid, att, "fin-1", [fact])

        async def late() -> None:
            async with tenant_session() as db:
                await put(db, second)

        async with _as_member(b.p, b.p.org_b):
            async with tenant_session() as db:
                await put(db, first)
                task = asyncio.create_task(late())
                done, _ = await asyncio.wait({task}, timeout=2)
            await asyncio.wait_for(task, 20)
        return not done

    async def test_a_late_file_waits_for_the_body_of_its_mail(self, again):
        """The new statement cannot see a body that is not committed. The lock
        of the mailbox makes it wait."""
        file = again.pdf(again.second)
        waited = await self._overlap(again, (again.second, None, self.order()),
                                     (again.second, file, self.order("PO-77")))
        assert (waited, again.shape()) == (True, [("PO-77", 5000, "first")])

    async def test_another_mail_never_joins_a_body_that_goes_now(self, again):
        """With no lock, the third mail joins the body that the file removes.
        It then gets the key of that body, and a second mailbox another one."""
        await again.read((None, [self.order()]))
        (gone,) = [r["dedupe_key"] for r in again.rows() if r["ref"] is None]
        file, third = again.pdf(again.second), again.mail(7, thread="t-3")
        waited = await self._overlap(again, (again.second, file, self.order("PO-77")),
                                     (third, None, self.order()))
        (row,) = [r for r in again.rows() if r["ref"] is None]
        assert waited and str(row["message_id"]) == third and row["dedupe_key"] != gone


@_DB_GATE
class TestTheMailboxCheck:
    """``email-insights-mailbox-check``."""

    async def test_a_message_of_another_mailbox_writes_nothing(
        self, promoted, app_engine,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        mine = _mailbox(p, p.org_a, tag)
        theirs = _mailbox(p, p.org_a, tag)
        their_mail = _message(p.admin_engine, org=p.org_a, account_id=theirs.aid)
        try:
            res = await _write(p, p.org_a, mine.aid, their_mail, None, "fin-1",
                               [_invoice()])
            assert res == store.WriteResult(refused="message_not_in_mailbox")
            assert _facts(p.admin_engine, account_id=mine.aid) == []
            assert _facts(p.admin_engine, account_id=theirs.aid) == []
            assert _insights_at(p.admin_engine, their_mail) is None
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    async def test_a_file_of_another_message_writes_nothing(
        self, promoted, app_engine,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_a, tag)
        mail = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        other = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        file_of_other = _attachment(p.admin_engine, org=p.org_a, message_id=other)
        try:
            res = await _write(p, p.org_a, box.aid, mail, file_of_other, "fin-1",
                               [_invoice()])
            assert res == store.WriteResult(refused="file_not_in_message")
            assert _facts(p.admin_engine, account_id=box.aid) == []
            assert _insights_at(p.admin_engine, mail) is None
            # Its own file writes.
            own = _attachment(p.admin_engine, org=p.org_a, message_id=mail)
            res = await _write(p, p.org_a, box.aid, mail, own, "fin-1", [_invoice()])
            assert res.written == 1
            (row,) = _facts(p.admin_engine, account_id=box.aid)
            assert str(row["attachment_id"]) == own
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    async def test_a_mailbox_whose_member_chose_off_writes_nothing(
        self, promoted, app_engine,  # noqa: F811
    ):
        """D-EM-76 (owner 2026-12-08): no settings row, and a row with no
        stamp, read ON. Only a stamped false (the member's choice) is OFF."""
        p, tag = promoted, uuid.uuid4().hex[:8]
        no_row = _mailbox(p, p.org_a, tag, opted_in=False)
        unstamped = _mailbox(p, p.org_a, tag, opted_in=False)
        off = _mailbox(p, p.org_a, tag, opted_in=False)
        with p.admin_engine.begin() as c:
            # A save of another field writes false with no stamp.
            c.execute(text(
                "INSERT INTO email_assistant_settings (account_id, "
                "insights_enabled, organization_id) "
                "VALUES (CAST(:a AS uuid), false, CAST(:o AS uuid))"),
                {"a": unstamped.aid, "o": p.org_a})
        _opt_in(p.admin_engine, org=p.org_a, account_id=off.aid, on=False)
        try:
            for box in (no_row, unstamped):
                mail = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
                res = await _write(p, p.org_a, box.aid, mail, None, "fin-1",
                                   [_invoice()])
                assert res.refused is None and res.written == 1
            mail = _message(p.admin_engine, org=p.org_a, account_id=off.aid)
            res = await _write(p, p.org_a, off.aid, mail, None, "fin-1",
                               [_invoice()])
            assert res.refused == "not_opted_in"
            assert _facts(p.admin_engine, account_id=off.aid) == []
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")


@_DB_GATE
class TestTheVersion:
    """``email-insights-version``."""

    async def test_a_newer_version_deletes_the_older_facts_of_its_source(
        self, promoted, app_engine,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_a, tag)
        mail = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        pdf = _attachment(p.admin_engine, org=p.org_a, message_id=mail)
        try:
            await _write(p, p.org_a, box.aid, mail, None, "fin-1", [
                _invoice(ref="INV-1"), _invoice(ref="INV-2")])
            await _write(p, p.org_a, box.aid, mail, pdf, "fin-1", [
                _invoice(ref="INV-3")])
            await _write(p, p.org_a, box.aid, mail, None, "prj-1", [
                Fact(fact_type="deadline", title="Ship", quote="by 1 Nov 2026",
                     confidence=0.9, ref="PO-7")])
            with p.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE email_insights SET state = 'dismissed' "
                    "WHERE account_id = CAST(:a AS uuid) AND ref = 'INV-1'"),
                    {"a": box.aid})

            res = await _write(p, p.org_a, box.aid, mail, None, "fin-2", [
                _invoice(ref="INV-1")])
            assert (res.written, res.deleted) == (1, 1)
            rows = {r["ref"]: r for r in _facts(p.admin_engine, account_id=box.aid)}
            # INV-2 was an older fact of the body. INV-1 came again, so it
            # stays with the mark of the member and the new version.
            assert set(rows) == {"INV-1", "INV-3", "PO-7"}
            assert rows["INV-1"]["state"] == "dismissed"
            assert rows["INV-1"]["extractor_version"] == "fin-2"
            # The file is another source, and prj is another extractor.
            assert rows["INV-3"]["extractor_version"] == "fin-1"
            assert rows["PO-7"]["extractor_version"] == "prj-1"

            # An OLDER version deletes nothing of a newer one.
            res = await _write(p, p.org_a, box.aid, mail, None, "fin-1", [])
            assert res.deleted == 0
            assert len(_facts(p.admin_engine, account_id=box.aid)) == 3
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")


@_DB_GATE
class TestTheCascade:
    """``email-insights-cascade``."""

    async def test_a_delete_of_the_message_deletes_its_facts(
        self, promoted, app_engine,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_a, tag)
        gone = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        kept = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        try:
            await _write(p, p.org_a, box.aid, gone, None, "fin-1",
                         [_invoice(ref="INV-1")])
            await _write(p, p.org_a, box.aid, kept, None, "fin-1",
                         [_invoice(ref="INV-2")])
            async with _as_member(p, p.org_a), tenant_session() as db:
                await db.execute(text(
                    "DELETE FROM email_messages WHERE id = CAST(:m AS uuid)"),
                    {"m": gone})
            assert [r["ref"] for r in _facts(p.admin_engine, account_id=box.aid)] \
                == ["INV-2"]
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    async def test_a_delete_of_the_mailbox_deletes_its_facts(
        self, promoted, app_engine,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_a, tag)
        mail = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        try:
            await _write(p, p.org_a, box.aid, mail, None, "fin-1", [_invoice()])
            assert len(_facts(p.admin_engine, account_id=box.aid)) == 1
            async with _as_member(p, p.org_a), tenant_session() as db:
                await db.execute(text(
                    "DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                    {"a": box.aid})
            assert _facts(p.admin_engine, account_id=box.aid) == []
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")

    async def test_a_delete_of_a_file_deletes_its_facts_through_an_index(
        self, promoted, app_engine,  # noqa: F811
    ):
        """Review round 1, P2: the cascade on ``attachment_id`` has an index."""
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_a, tag)
        mail = _message(p.admin_engine, org=p.org_a, account_id=box.aid)
        pdf = _attachment(p.admin_engine, org=p.org_a, message_id=mail)
        try:
            await _write(p, p.org_a, box.aid, mail, pdf, "fin-1",
                         [_invoice(ref="INV-1")])
            await _write(p, p.org_a, box.aid, mail, None, "fin-1",
                         [_invoice(ref="INV-2")])
            async with _as_member(p, p.org_a), tenant_session() as db:
                await db.execute(text(
                    "DELETE FROM email_attachments WHERE id = CAST(:f AS uuid)"),
                    {"f": pdf})
            assert [r["ref"] for r in _facts(p.admin_engine, account_id=box.aid)] \
                == ["INV-2"]
            with p.admin_engine.connect() as c:
                index = c.execute(text(
                    "SELECT indexdef FROM pg_indexes "
                    "WHERE indexname = 'idx_email_insights_attachment'")).scalar_one()
            assert "(attachment_id) WHERE (attachment_id IS NOT NULL)" in index
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")


@_DB_GATE
class TestTheOptIn:
    """``email-insights-opt-in``."""

    def test_the_columns(self, promoted):  # noqa: F811
        with promoted.admin_engine.connect() as c:
            cols = {r.key: r for r in c.execute(text(
                "SELECT table_name || '.' || column_name AS key, is_nullable, "
                "column_default, data_type FROM information_schema.columns "
                "WHERE (table_name, column_name) IN "
                "(('email_assistant_settings', 'insights_enabled'), "
                " ('email_messages', 'insights_at'), "
                " ('email_messages', 'insights_tries'))"))}
            index = c.execute(text(
                "SELECT indexdef FROM pg_indexes "
                "WHERE indexname = 'idx_email_messages_insights_pending'")).scalar_one()
        opt_in = cols["email_assistant_settings.insights_enabled"]
        assert (opt_in.is_nullable, opt_in.column_default) == ("NO", "false")
        assert cols["email_messages.insights_at"].is_nullable == "YES"
        tries = cols["email_messages.insights_tries"]
        assert (tries.is_nullable, tries.column_default) == ("NO", "0")
        assert "WHERE (insights_at IS NULL)" in index

    async def test_a_missing_settings_row_reads_on(
        self, promoted, app_engine,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _mailbox(p, p.org_b, tag, opted_in=False)
        user = SimpleNamespace(email=box.owner)
        try:
            async with _as_member(p, p.org_b):
                body = await assistant_mod.get_assistant_settings(
                    account_id=box.aid, user=user)
                # D-EM-76: ON by default.
                assert body["insights_enabled"] is True
                # A body with no marker changes no choice.
                req = assistant_mod.AssistantSettingsModel.model_validate(
                    {**body, "insights_enabled": False})
                put = await assistant_mod.put_assistant_settings(req=req, user=user)
                assert put["insights_enabled"] is True
                # The member's own act, with the marker, turns it OFF.
                req = assistant_mod.AssistantSettingsModel.model_validate(
                    {**body, "insights_enabled": False, "insights_choice": True})
                put = await assistant_mod.put_assistant_settings(req=req, user=user)
                assert put["insights_enabled"] is False
                again = await assistant_mod.get_assistant_settings(
                    account_id=box.aid, user=user)
                assert again["insights_enabled"] is False
                # A later save of another field keeps the choice.
                req = assistant_mod.AssistantSettingsModel.model_validate(again)
                await assistant_mod.put_assistant_settings(req=req, user=user)
                kept = await assistant_mod.get_assistant_settings(
                    account_id=box.aid, user=user)
                assert kept["insights_enabled"] is False
        finally:
            _purge(p.admin_engine, f"%-{tag}@t14a.test")
