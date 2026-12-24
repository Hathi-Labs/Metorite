"""TLY-4b: a ledger balance from the local copy (``integrations_console.md`` §3.8.13).

Every Tally answer here is SYNTHETIC. The copy keeps the opening of each ledger
and works the closing out as the opening plus the copied entries.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from defusedxml import ElementTree as SafeET

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tally_bridge.localcopy import CopyStore, MemoryKeyProvider  # noqa: E402
from tally_bridge.localcopy import store as store_mod  # noqa: E402
from tally_bridge.localcopy.sync import sync_company  # noqa: E402
from tally_bridge.reader import envelope, heavy, records  # noqa: E402
from tally_bridge.reader.parse import parse_answer  # noqa: E402
from test_tally_bridge_copy import (  # noqa: E402
    CO,
    G1,
    G2,
    TODAY,
    Books,
    _bounds,
    _call,
    _err,
    _formula,
    _ok,
    _since_requests,
)


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(heavy, "COPY_WAIT_S", 0.0)


@pytest.fixture
def store(tmp_path):
    return CopyStore(tmp_path / "copy", MemoryKeyProvider())


@pytest.fixture
def copied(store):
    books = Books()
    # Each voucher: Alpha Traders debit 100, Sales credit 100 (see _vch).
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    books.put(G2, date(2026, 1, 15), "Sales", "102", 11, "50.00")
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    books.up = False
    return books, store


def _row(body: dict, name: str) -> dict:
    return next(x for x in body["ledgers"] if x["name"] == name)


def test_closing_from_the_copy_is_opening_plus_movement(copied):
    books, store = copied
    body = _ok(_call(books, store, "find_ledgers", {"query": ""}))
    # Opening Dr 10000.00, then two debits: 100.00 and 50.00.
    assert _row(body, "Alpha Traders")["closing"] == {"amount": "10150.00", "side": "Dr"}
    # No entry in the copy: the closing is the opening.
    assert _row(body, "Cash")["closing"] == {"amount": "500.00", "side": "Dr"}
    assert body["source"]["from"] == "local_copy"


def test_a_ledger_with_no_opening_is_not_given(copied):
    books, store = copied
    body = _ok(_call(books, store, "find_ledgers", {"query": ""}))
    assert _row(body, "Beta & Sons")["closing"] is None


def test_an_old_copy_without_opening_loads_and_gives_no_closing(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    snap = asyncio.run(sync_company(books, store, CO, today=TODAY))
    data = json.loads(store_mod.to_json(snap))
    data["ledgers"] = [x[:4] for x in data["ledgers"]]  # the shape before TLY-4b
    old = store_mod.from_json(json.dumps(data).encode("utf-8"))
    assert all(not x.opening_given for x in old.ledgers)
    store.save(old)
    books.up = False
    body = _ok(_call(books, store, "find_ledgers", {"query": ""}))
    assert all(x["closing"] is None for x in body["ledgers"])


def test_the_opening_survives_a_save_and_a_load(store):
    books = Books()
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    led = {x.name: x for x in store.load(CO).ledgers}
    assert led["Alpha Traders"].opening_given
    assert not led["Beta & Sons"].opening_given


def test_ledger_statement_answers_from_the_copy_with_its_age(copied):
    books, store = copied
    args = {"ledger": "Alpha Traders", "from_date": "2026-01-10", "to_date": "2026-01-31"}
    body = _ok(_call(books, store, "ledger_statement", args))
    assert body["opening"] == {"amount": "10100.00", "side": "Dr"}
    assert body["closing"] == {"amount": "10150.00", "side": "Dr"}
    assert [r["number"] for r in body["rows"]] == ["102"]
    assert body["rows"][0]["amount"] == "50.00" and body["rows"][0]["side"] == "Dr"
    assert body["rows"][0]["ledger"] == "Sales"
    assert body["source"]["from"] == "local_copy"
    assert isinstance(body["source"]["age_minutes"], int)


def test_ledger_statement_of_an_unknown_ledger_is_refused(copied):
    books, store = copied
    args = {"ledger": "Nobody", "from_date": "2026-01-10", "to_date": "2026-01-31"}
    assert "no ledger named" in _err(_call(books, store, "ledger_statement", args))


def test_ledger_statement_past_the_maximum_age_refuses_with_the_reason(copied):
    books, store = copied
    snap = store.load(CO)
    snap.copied_at = datetime.now(UTC) - timedelta(days=30)
    store.save(snap)
    args = {"ledger": "Alpha Traders", "from_date": "2026-01-10", "to_date": "2026-01-31"}
    text = _err(_call(books, store, "ledger_statement", args))
    assert "local copy" in text and "days old" in text and "limit of 7 days" in text


def test_ledger_statement_with_no_copy_says_tally_is_not_running(store):
    books = Books()
    books.up = False
    args = {"ledger": "Alpha Traders", "from_date": "2026-01-10", "to_date": "2026-01-31"}
    assert "not running" in _err(_call(books, store, "ledger_statement", args))


def test_the_copy_ledger_request_has_no_closing_balance_and_no_period():
    req = SafeET.fromstring(envelope.ledger_names(company=CO))
    fetch = req.findtext(".//COLLECTION/FETCH")
    assert "OpeningBalance" in fetch
    assert "ClosingBalance" not in fetch
    sv = req.find("BODY/DESC/STATICVARIABLES")
    assert sv.find("SVFROMDATE") is None and sv.find("SVTODATE") is None


def test_the_sync_sends_the_names_request_with_the_opening_only(store):
    books = Books()
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    sent = [r for r in books.sent if r.findtext(".//COLLECTION/TYPE") == "Ledger"]
    assert sent
    for req in sent:
        assert "ClosingBalance" not in req.findtext(".//COLLECTION/FETCH")
        assert req.find("BODY/DESC/STATICVARIABLES/SVFROMDATE") is None
        assert req.find("BODY/DESC/STATICVARIABLES/SVTODATE") is None


# --- TLY-4b repair round 1: the guards ---------------------------------------------

NOTE_KEY = "balances_note"


def _find(books, store) -> dict:
    return _ok(_call(books, store, "find_ledgers", {"query": ""}))


def test_books_that_start_before_the_copy_window_give_no_balance(store):
    books = Books()
    books.books_from = date(2024, 4, 1)  # the window starts on 2025-04-01
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    books.up = False
    body = _find(books, store)
    assert all(x["closing"] is None for x in body["ledgers"])
    assert "starts on 2025-04-01, after the books start on 2024-04-01" in body[NOTE_KEY]
    args = {"ledger": "Alpha Traders", "from_date": "2026-01-01", "to_date": "2026-01-31"}
    assert "gives no balance" in _err(_call(books, store, "ledger_statement", args))


def test_a_copy_that_does_not_know_booksfrom_gives_no_balance(store):
    books = Books()
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    snap = store.load(CO)
    snap.books_from = None  # a copy made before TLY-4b
    store.save(snap)
    books.up = False
    body = _find(books, store)
    assert all(x["closing"] is None for x in body["ledgers"])
    assert "does not know when the books start" in body[NOTE_KEY]


def test_a_voucher_that_does_not_sum_to_zero_stops_every_balance(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    snap = store.load(CO)
    snap.vouchers[G1].entries.pop()  # drop the Sales row
    store.save(snap)
    books.up = False
    body = _find(books, store)
    assert all(x["closing"] is None for x in body["ledgers"])
    assert "cannot read in full" in body[NOTE_KEY]


def test_a_sub_rupee_rounding_gap_is_allowed(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    snap = store.load(CO)
    snap.vouchers[G1].entries[1] = type(snap.vouchers[G1].entries[1])(
        "Sales", records.parse_amount("100.40")
    )
    store.save(snap)
    books.up = False
    assert NOTE_KEY not in _find(books, store)


ITEM_INVOICE = b"""<ENVELOPE><BODY><DATA><COLLECTION><VOUCHER VCHTYPE="Sales">
<GUID>g-item</GUID><DATE>20260120</DATE><VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
<VOUCHERNUMBER>9</VOUCHERNUMBER><PARTYLEDGERNAME>Alpha Traders</PARTYLEDGERNAME>
<ALLLEDGERENTRIES.LIST><LEDGERNAME>Alpha Traders</LEDGERNAME><AMOUNT>-118.00</AMOUNT>
</ALLLEDGERENTRIES.LIST>
<ALLLEDGERENTRIES.LIST><LEDGERNAME>GST</LEDGERNAME><AMOUNT>18.00</AMOUNT>
</ALLLEDGERENTRIES.LIST>
<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>Bolt</STOCKITEMNAME><AMOUNT>100.00</AMOUNT>
<ACCOUNTINGALLOCATIONS.LIST><LEDGERNAME>Sales</LEDGERNAME><AMOUNT>100.00</AMOUNT>
</ACCOUNTINGALLOCATIONS.LIST></ALLINVENTORYENTRIES.LIST>
</VOUCHER></COLLECTION></DATA></BODY></ENVELOPE>"""


def test_an_item_invoice_reads_its_nested_ledger_rows():
    (v,) = records.vouchers(parse_answer(ITEM_INVOICE))
    assert sorted(e.ledger for e in v.entries) == ["Alpha Traders", "GST", "Sales"]
    assert (
        sum((e.amount.value if e.amount.side == "Cr" else -e.amount.value for e in v.entries), 0)
        == 0
    )


def test_the_copy_request_asks_the_allocations_and_the_two_flags():
    fetch = SafeET.fromstring(
        envelope.vouchers_since(0, date(2026, 1, 1), date(2026, 1, 31), company=CO)
    ).findtext(".//COLLECTION/FETCH")
    for field in ("AllInventoryEntries.AccountingAllocations", "IsCancelled", "IsOptional"):
        assert field in fetch


def test_the_live_voucher_requests_keep_the_proven_fetch():
    """The live reads keep the shape that a real TallyPrime proved (run 5).
    Only the copy request asks the unproven allocations and flags."""
    for request in (
        envelope.vouchers_in_range(date(2026, 1, 1), date(2026, 1, 31), company=CO),
        envelope.voucher("74ccd082-0000-0000-0000-000000000000-0000ad16", company=CO),
        envelope.voucher_by_number("Sales", "1", company=CO),
        envelope.ledger_vouchers("Cash", date(2026, 1, 1), date(2026, 1, 31), company=CO),
    ):
        fetch = SafeET.fromstring(request).findtext(".//COLLECTION/FETCH")
        for field in envelope.COPY_VOUCHER_EXTRA:
            assert field not in fetch


def test_an_item_invoice_gives_the_right_closing_of_the_sales_ledger(store):
    books = Books()
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    snap = store.load(CO)
    (v,) = records.vouchers(parse_answer(ITEM_INVOICE))
    snap.vouchers[v.guid] = v
    # The fixture has no Sales ledger, so add one with an opening of Cr 1000.
    snap.ledgers.append(
        records.Ledger(
            "Sales",
            "Sales Accounts",
            records.parse_amount("1000.00"),
            records.parse_amount(""),
            False,
        )
    )
    store.save(snap)
    books.up = False
    body = _find(books, store)
    row = next(x for x in body["ledgers"] if x["name"] == "Sales")
    assert row["closing"] == {"amount": "1100.00", "side": "Cr"}
    assert NOTE_KEY not in body


def test_a_cancelled_and_an_optional_voucher_are_skipped(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    books.put(G2, date(2026, 1, 15), "Sales", "102", 11, "50.00")
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    snap = store.load(CO)
    # G1 is cancelled, and a third voucher is optional.
    v1 = snap.vouchers[G1]
    snap.vouchers[G1] = type(v1)(
        *[getattr(v1, f) for f in v1.__dataclass_fields__ if f not in ("cancelled", "optional")],
        cancelled=True,
    )
    v2 = snap.vouchers[G2]
    snap.vouchers[G2] = type(v2)(
        *[getattr(v2, f) for f in v2.__dataclass_fields__ if f not in ("cancelled", "optional")],
        optional=True,
    )
    store.save(snap)
    books.up = False
    body = _find(books, store)
    assert next(x for x in body["ledgers"] if x["name"] == "Alpha Traders")["closing"] == {
        "amount": "10000.00",
        "side": "Dr",
    }
    args = {"ledger": "Alpha Traders", "from_date": "2026-01-01", "to_date": "2026-01-31"}
    st = _ok(_call(books, store, "ledger_statement", args))
    assert st["rows"] == [] and st["closing"] == {"amount": "10000.00", "side": "Dr"}


def test_the_cancelled_flags_survive_a_save_and_a_load():
    xml = ITEM_INVOICE.replace(
        b"<GUID>", b"<ISCANCELLED>Yes</ISCANCELLED><ISOPTIONAL>No</ISOPTIONAL><GUID>"
    )
    (v,) = records.vouchers(parse_answer(xml))
    assert v.cancelled and not v.optional
    back = store_mod._voucher_in(store_mod._voucher_out(v))
    assert back.cancelled and not back.optional


def test_a_copy_from_before_tly4b_is_copied_again_in_full(store):
    """A copy from before TLY-4b holds no cancelled or optional flag. A copy of
    changes never reads those vouchers again, so the next run makes a first
    copy: every month from AlterID 0, and no AlterID page."""
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    snap = asyncio.run(sync_company(books, store, CO, today=TODAY))
    data = json.loads(store_mod.to_json(snap))
    for key in ("books_from", "window_start"):
        data.pop(key, None)
    for v in data["vouchers"]:
        v.pop("cancelled", None)
        v.pop("optional", None)
    store.save(store_mod.from_json(json.dumps(data).encode("utf-8")))
    assert store.load(CO).window_start is None
    books.sent.clear()
    again = asyncio.run(sync_company(books, store, CO, today=TODAY))
    bounds = [_bounds(_formula(r)) for r in _since_requests(books)]
    assert bounds and all(after == 0 and upto is None for _, _, after, upto in bounds)
    assert again.window_start is not None


def test_a_copy_since_tly4b_copies_only_the_changes(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    books.sent.clear()
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    bounds = [_bounds(_formula(r)) for r in _since_requests(books)]
    assert bounds and all(upto is not None for _, _, _, upto in bounds)
