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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tally_bridge.localcopy import CopyStore, MemoryKeyProvider
from tally_bridge.localcopy import store as store_mod
from tally_bridge.localcopy.sync import sync_company
from tally_bridge.reader import envelope, heavy
from test_tally_bridge_copy import (
    CO,
    G1,
    G2,
    TODAY,
    Books,
    _call,
    _err,
    _ok,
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
