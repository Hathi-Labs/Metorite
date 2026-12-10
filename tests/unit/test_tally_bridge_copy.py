"""TLY-4: the local copy of the bridge (``integrations_console.md`` §3.8.13).

Every Tally answer here is SYNTHETIC. A pass here proves the logic on Linux.
It is never a pass on TallyPrime: recording R13 and the office PC test that.
The owner's answers on task 3769: no copy inside Metorite (LNK-Q8), a copy
every 30 minutes and a maximum age of 7 days (LNK-Q9).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import stat
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from defusedxml import ElementTree as SafeET

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from mcp import types as _t  # noqa: E402
from tally_bridge.localcopy import CopyStore, DevFileKeyProvider, MemoryKeyProvider  # noqa: E402
from tally_bridge.localcopy.schedule import one_tick  # noqa: E402
from tally_bridge.localcopy.store import Snapshot  # noqa: E402
from tally_bridge.localcopy.sync import (  # noqa: E402
    ALTER_PAGE,
    EMPTY_PAGES,
    MAX_PAGES,
    copy_window,
    months,
    sync_company,
)
from tally_bridge.reader import TallyDown, envelope, heavy, records  # noqa: E402
from tally_bridge.reader.parse import parse_answer  # noqa: E402
from tally_bridge.reader.values import to_tally_date  # noqa: E402
from tally_bridge.settings import Settings, SettingsError  # noqa: E402
from tally_bridge.tools import build_read_server  # noqa: E402

SYNTHETIC = ROOT / "fixtures" / "synthetic"
CO = "Alpha Co"
ONE = Settings(allowed_companies=(CO,))
TODAY = date(2026, 11, 22)
G1 = "a1b2c3d4-0000-1111-2222-333344445555-00000065"
G2 = "a1b2c3d4-0000-1111-2222-333344445555-00000066"


def _vch(guid: str, on: date, vtype: str, number: str, alter: int, amount: str = "100.00") -> str:
    return (
        f'<VOUCHER VCHTYPE="{vtype}"><GUID>{guid}</GUID><ALTERID>{alter}</ALTERID>'
        f"<DATE>{to_tally_date(on)}</DATE><VOUCHERTYPENAME>{vtype}</VOUCHERTYPENAME>"
        f"<VOUCHERNUMBER>{number}</VOUCHERNUMBER><PARTYLEDGERNAME>Alpha Traders</PARTYLEDGERNAME>"
        f"<ALLLEDGERENTRIES.LIST><LEDGERNAME>Alpha Traders</LEDGERNAME><AMOUNT>-{amount}"
        f"</AMOUNT></ALLLEDGERENTRIES.LIST><ALLLEDGERENTRIES.LIST><LEDGERNAME>Sales</LEDGERNAME>"
        f"<AMOUNT>{amount}</AMOUNT></ALLLEDGERENTRIES.LIST></VOUCHER>"
    )


class Books:
    """A SYNTHETIC TallyPrime: ledgers from the fixture, and vouchers that the
    test adds. It answers BridgeVouchersSince by the FILTER formula only, as a
    real Tally does (run 5: SVFROMDATE and SVTODATE did not bound a voucher
    collection). ``held`` is the voucher count that its CMPINFO reports."""

    def __init__(self) -> None:
        self.up = True
        self.vouchers: dict[str, tuple[date, int, str]] = {}
        self.sent: list = []
        self.held: int | None = None
        # BOOKSFROM of the company (TLY-4b): the start of the copy window.
        self.books_from = date(2025, 4, 1)

    def put(self, guid: str, on: date, vtype: str, number: str, alter: int, amount="100.00"):
        self.vouchers[guid] = (on, alter, _vch(guid, on, vtype, number, alter, amount))

    async def is_up(self) -> bool:
        return self.up

    async def post(self, env: bytes):
        req = SafeET.fromstring(env)
        self.sent.append(req)
        if not self.up:
            raise TallyDown
        name = req.findtext("HEADER/ID")
        assert name != "BridgeLedgersToDate", "R03b hung a real Tally (run 5)"
        if name == "BridgeCompanies":
            return parse_answer(
                f'<ENVELOPE><BODY><DATA><COLLECTION><COMPANY NAME="{CO}"><NAME>{CO}</NAME>'
                f'<BOOKSFROM TYPE="Date">{to_tally_date(self.books_from)}</BOOKSFROM>'
                "</COMPANY></COLLECTION></DATA></BODY></ENVELOPE>".encode()
            )
        if name in ("BridgeLedgerNames", "BridgeOneLedger"):
            return parse_answer((SYNTHETIC / "SYNTHETIC_ledgers.xml").read_bytes())
        assert name == "BridgeVouchersSince", name
        lo, hi, after, upto = _bounds(_formula(req))
        body = "".join(
            x
            for on, alt, x in self.vouchers.values()
            if after < alt and (upto is None or alt <= upto) and lo <= on <= hi
        )
        info = (
            f"<DESC><CMPINFO><VOUCHER>{self.held}</VOUCHER></CMPINFO></DESC>"
            if self.held is not None
            else ""
        )
        return parse_answer(
            f"<ENVELOPE><BODY>{info}<DATA><COLLECTION>{body}</COLLECTION></DATA></BODY>"
            "</ENVELOPE>".encode()
        )


_DATE_PART = re.compile(r'^\$Date >= \$\$Date:"([^"]+)" AND \$Date <= \$\$Date:"([^"]+)"')
_ALTER_PART = re.compile(r"\$AlterID > (\d+)(?: AND \$AlterID <= (\d+))?$")


def _bounds(formula: str) -> tuple[date, date, int, int | None]:
    d = _DATE_PART.match(formula)
    a = _ALTER_PART.search(formula)
    assert d and a, formula
    lo, hi = (datetime.strptime(x, "%d-%b-%Y").date() for x in d.groups())
    return lo, hi, int(a.group(1)), int(a.group(2)) if a.group(2) else None


def _since_requests(books: Books) -> list:
    return [r for r in books.sent if r.findtext("HEADER/ID") == "BridgeVouchersSince"]


def _formula(req) -> str:
    return req.find(".//SYSTEM[@NAME='BridgeVouchersSinceFilter']").text


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    # The copy waits up to COPY_WAIT_S for a closed Tally. A test does not.
    monkeypatch.setattr(heavy, "COPY_WAIT_S", 0.0)


@pytest.fixture
def store(tmp_path):
    return CopyStore(tmp_path / "copy", MemoryKeyProvider())


def _sync(books, store, **kw):
    return asyncio.run(sync_company(books, store, CO, today=TODAY, **kw))


# --- The request -------------------------------------------------------------------


def test_the_since_request_sets_the_period_and_a_checked_alter_id():
    raw = envelope.vouchers_since(41, date(2026, 1, 1), date(2026, 1, 31), company=CO)
    req = SafeET.fromstring(raw)
    sv = req.find("BODY/DESC/STATICVARIABLES")
    # Run 5: SVFROMDATE and SVTODATE alone gave the whole year. They stay for
    # the period, and the range is a FILTER formula on $Date (TLR-11).
    assert sv.findtext("SVFROMDATE") == "20260101"
    assert sv.findtext("SVTODATE") == "20260131"
    assert req.find(".//VARIABLE") is None
    # The formula is fixed text with checked dates and one checked whole number.
    assert _formula(req) == (
        '$Date >= $$Date:"01-Jan-2026" AND $Date <= $$Date:"31-Jan-2026" AND $AlterID > 41'
    )


def test_a_page_of_the_since_request_has_an_upper_alter_id():
    raw = envelope.vouchers_since(
        41, date(2026, 1, 1), date(2026, 1, 31), company=CO, upto_alter_id=2041
    )
    assert _formula(SafeET.fromstring(raw)).endswith("$AlterID > 41 AND $AlterID <= 2041")
    for bad in (41, 40, -1, "2041", True):
        with pytest.raises(ValueError):
            envelope.vouchers_since(
                41, date(2026, 1, 1), date(2026, 1, 31), company=CO, upto_alter_id=bad
            )


@pytest.mark.parametrize("bad", [-1, "5", 1.5, None, True, "1 OR 1"])
def test_the_since_request_refuses_a_bad_alter_id(bad):
    with pytest.raises(ValueError):
        envelope.vouchers_since(bad, date(2026, 1, 1), date(2026, 1, 31), company=CO)


def test_a_voucher_reads_its_alter_id():
    root = parse_answer(
        f"<ENVELOPE><BODY><DATA><COLLECTION>{_vch(G1, TODAY, 'Sales', '1', 77)}"
        f"</COLLECTION></DATA></BODY></ENVELOPE>".encode()
    )
    assert records.vouchers(root)[0].alter_id == 77


# --- The window --------------------------------------------------------------------


def test_the_window_is_this_financial_year_and_the_last():
    assert copy_window(date(2026, 11, 22)) == (date(2025, 4, 1), date(2026, 11, 22))
    assert copy_window(date(2026, 3, 31)) == (date(2024, 4, 1), date(2026, 3, 31))
    assert copy_window(date(2026, 4, 1)) == (date(2025, 4, 1), date(2026, 4, 1))


def test_the_first_copy_asks_one_month_at_a_time():
    cut = months(date(2025, 4, 1), date(2026, 11, 22))
    assert len(cut) == 20
    assert cut[0] == (date(2025, 4, 1), date(2025, 4, 30))
    assert cut[9] == (date(2026, 1, 1), date(2026, 1, 31))
    assert cut[-1] == (date(2026, 11, 1), date(2026, 11, 22))
    assert all((hi - lo).days <= 30 for lo, hi in cut)


# --- The sync ----------------------------------------------------------------------


def test_the_first_copy_then_only_the_changes(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    books.put(G2, date(2025, 6, 9), "Receipt", "7", 12)
    snap = _sync(books, store)
    assert set(snap.vouchers) == {G1, G2} and snap.max_alter_id == 12
    assert len(_since_requests(books)) == 20
    assert {_formula(r).split(" AND ", 2)[2] for r in _since_requests(books)} == {"$AlterID > 0"}
    assert len(snap.ledgers) > 0

    # An edit in TallyPrime raises the AlterID. The next copy asks one page of
    # AlterIDs at a time after 12, never "every voucher above 12" (TLR-11).
    # It stops after EMPTY_PAGES empty pages.
    books.sent.clear()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 13, amount="250.00")
    again = _sync(books, store)
    asked = _since_requests(books)
    assert len(asked) == 1 + EMPTY_PAGES
    assert _formula(asked[0]).endswith(f"$AlterID > 12 AND $AlterID <= {12 + ALTER_PAGE}")
    assert all("$AlterID <= " in _formula(r) for r in asked)
    assert again.max_alter_id == 13
    assert str(again.vouchers[G1].amount.value) == "250.00"
    assert store.load(CO).max_alter_id == 13


def test_a_full_copy_drops_a_voucher_deleted_in_tally(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    books.put(G2, date(2026, 1, 9), "Receipt", "7", 11)
    _sync(books, store)
    del books.vouchers[G2]
    assert G2 in _sync(books, store).vouchers  # the known gap: no AlterID moves
    assert G2 not in _sync(books, store, full=True).vouchers


def test_a_failed_sync_keeps_the_old_copy(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    first = _sync(books, store)
    books.up = False
    with pytest.raises(TallyDown):
        _sync(books, store)
    assert store.load(CO).copied_at == first.copied_at


def test_a_new_financial_year_drops_what_left_the_window(store):
    books = Books()
    books.put(G1, date(2025, 3, 31), "Sales", "1", 5)  # outside the window
    books.put(G2, date(2025, 4, 1), "Sales", "2", 6)
    assert set(_sync(books, store).vouchers) == {G2}


# --- The store ---------------------------------------------------------------------


def test_the_file_is_encrypted_and_names_no_company(tmp_path):
    keyfile = tmp_path / "dev.key"
    store = CopyStore(tmp_path / "copy", DevFileKeyProvider(keyfile))
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    _sync(books, store)
    files = list((tmp_path / "copy").iterdir())
    assert len(files) == 1
    raw = files[0].read_bytes()
    for text in (b"Alpha", b"Sales", b"Traders", G1.encode()):
        assert text not in raw and text not in files[0].name.encode()
    if os.name == "posix":
        assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
        assert stat.S_IMODE(keyfile.stat().st_mode) == 0o600


def test_another_key_reads_no_copy(tmp_path):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    _sync(books, CopyStore(tmp_path / "copy", MemoryKeyProvider()))
    assert CopyStore(tmp_path / "copy", MemoryKeyProvider()).load(CO) is None


def test_keep_only_and_delete_all(store):
    for name in ("A", "B", "C"):
        store.save(Snapshot(company=name, copied_at=datetime.now(UTC)))
    assert store.keep_only(("B",)) == 2
    assert store.load("A") is None and store.load("B") is not None
    assert store.delete_all() == 1
    assert store.load("B") is None


# --- The schedule ------------------------------------------------------------------


def test_a_tick_deletes_a_company_that_left_and_copies_the_rest(store):
    store.save(Snapshot(company="Gone Co", copied_at=datetime.now(UTC)))
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    days: dict = {}
    now = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
    assert asyncio.run(one_tick(books, store, ONE, full_day=days, now=now)) == {CO: "copied"}
    assert store.load("Gone Co") is None and days == {CO: TODAY}
    # The second tick of the day copies only the changes: empty pages of
    # AlterIDs after the highest one held, then it stops.
    books.sent.clear()
    asyncio.run(one_tick(books, store, ONE, full_day=days, now=now + timedelta(minutes=30)))
    assert len(_since_requests(books)) == EMPTY_PAGES


def test_a_tick_with_tally_closed_copies_nothing(store):
    books = Books()
    books.up = False
    assert asyncio.run(one_tick(books, store, ONE, full_day={})) == {CO: "tally_down"}
    assert books.sent == [] and store.load(CO) is None


def test_the_copy_settings_have_limits():
    assert Settings().copy_interval_min == 30 and Settings().copy_max_age_days == 7
    for bad in ({"copy_interval_min": 1}, {"copy_max_age_days": 0}, {"copy_max_age_days": 91}):
        with pytest.raises(SettingsError):
            Settings(**bad).validate()


# --- The reads with TallyPrime closed ----------------------------------------------


def _call(reader, store, tool: str, args: dict | None = None):
    server = build_read_server(reader, ONE, store)
    req = _t.CallToolRequest(
        method="tools/call", params=_t.CallToolRequestParams(name=tool, arguments=args or {})
    )
    return asyncio.run(server._mcp_server.request_handlers[_t.CallToolRequest](req)).root


def _ok(result) -> dict:
    assert result.isError is not True, result.content[0].text
    return json.loads(result.content[0].text)


def _err(result) -> str:
    assert result.isError is True
    return result.content[0].text


@pytest.fixture
def copied(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    books.put(G2, date(2026, 1, 15), "Receipt", "7", 11)
    asyncio.run(sync_company(books, store, CO, today=TODAY))
    books.up = False
    return books, store


def test_find_ledgers_answers_from_the_copy_and_names_its_age(copied):
    books, store = copied
    body = _ok(_call(books, store, "find_ledgers", {"query": "a"}))
    assert body["row_count"] > 0
    assert body["source"]["from"] == "local_copy"
    assert "TallyPrime is closed" in body["source"]["note"]
    assert isinstance(body["source"]["age_minutes"], int)


def test_list_vouchers_and_get_voucher_answer_from_the_copy(copied):
    books, store = copied
    body = _ok(
        _call(
            books,
            store,
            "list_vouchers",
            {"from_date": "2026-01-01", "to_date": "2026-01-31", "voucher_type": "Sales"},
        )
    )
    assert [v["guid"] for v in body["vouchers"]] == [G1]
    assert body["source"]["from"] == "local_copy"
    one = _ok(_call(books, store, "get_voucher", {"guid": G2}))
    assert one["number"] == "7" and one["source"]["from"] == "local_copy"
    by_number = _ok(_call(books, store, "get_voucher", {"voucher_type": "Sales", "number": "101"}))
    assert by_number["guid"] == G1
    assert "No voucher matches" in _err(
        _call(books, store, "get_voucher", {"voucher_type": "Sales", "number": "999"})
    )


def test_with_tally_up_the_reads_never_use_the_copy(copied):
    books, store = copied
    books.up = True
    assert "source" not in _ok(_call(books, store, "find_ledgers", {"query": "a"}))


def test_a_copy_past_the_maximum_age_answers_nothing(copied):
    books, store = copied
    old = store.load(CO)
    old.copied_at = datetime.now(UTC) - timedelta(days=8)
    store.save(old)
    text = _err(_call(books, store, "find_ledgers", {"query": "a"}))
    assert "8.0 days old" in text and "limit of 7 days" in text
    assert "Alpha Traders" not in text


def test_no_copy_keeps_the_plain_tally_down_sentence(store):
    books = Books()
    books.up = False
    with_copy_off = _err(_call(books, None, "find_ledgers", {"query": "a"}))
    no_file = _err(_call(books, store, "find_ledgers", {"query": "a"}))
    assert with_copy_off == no_file


def test_the_reports_that_need_tally_never_read_the_copy(copied):
    books, store = copied
    text = _err(_call(books, store, "trial_balance", {}))
    assert "source" not in text and "local copy" not in text


def test_status_with_tally_closed_names_the_copy_age(copied):
    books, store = copied
    body = _ok(_call(books, store, "status"))
    assert body["tally"] == "down"
    assert body["companies"][0]["name"] == CO
    assert isinstance(body["companies"][0]["copy_age_minutes"], int)


def test_the_note_says_how_far_back_the_copy_goes(copied):
    books, store = copied
    body = _ok(
        _call(books, store, "list_vouchers", {"from_date": "2023-01-01", "to_date": "2023-01-31"})
    )
    assert body["vouchers"] == []
    assert body["source"]["holds_from"] == "2025-04-01"
    assert "from 2025-04-01 only" in body["source"]["note"]


def test_a_decryptable_file_of_the_wrong_shape_reads_as_no_copy(store, tmp_path):
    from tally_bridge.localcopy.store import SUFFIX

    store.save(Snapshot(company=CO, copied_at=datetime.now(UTC)))
    path = next((tmp_path / "copy").glob(f"*{SUFFIX}"))
    bad = b'{"company": "Alpha Co", "copied_at": "2026-11-22T00:00:00+00:00", "max_alter_id": 0, "ledgers": [[1]], "vouchers": []}'
    path.write_bytes(store._fernet().encrypt(bad))
    assert store.load(CO) is None


def test_delete_all_also_removes_a_left_over_temp_file(store, tmp_path):
    store.save(Snapshot(company=CO, copied_at=datetime.now(UTC)))
    (tmp_path / "copy" / ("c" * 32 + ".tmp")).write_bytes(b"x")
    store.delete_all()
    assert list((tmp_path / "copy").iterdir()) == []


# --- TLR-4: an empty answer from a book that holds vouchers --------------------------


def test_a_first_copy_that_reads_nothing_from_a_full_book_warns(store, caplog):
    books = Books()
    books.held = 342  # CMPINFO counts vouchers, as recorded R13 did.
    with caplog.at_level("WARNING", logger="tally_bridge.localcopy.sync"):
        snap = _sync(books, store)
    # A company of an old financial year has vouchers, all before the
    # window, so the copy is saved. The warning names the count.
    assert snap.vouchers == {}
    assert "342" in caplog.text


def test_the_cmpinfo_count_is_never_a_copied_voucher(store):
    books = Books()
    books.held = 342
    books.put(G1, TODAY, "Sales", "1", 5)
    snap = _sync(books, store)
    assert list(snap.vouchers) == [G1]


def test_a_first_copy_of_an_empty_book_is_saved(store):
    books = Books()
    books.held = 0
    snap = _sync(books, store)
    assert snap.vouchers == {}


def test_a_later_copy_with_no_changes_is_fine(store):
    books = Books()
    books.put(G1, TODAY, "Sales", "1", 5)
    books.held = 342
    _sync(books, store)
    snap = _sync(books, store)
    assert list(snap.vouchers) == [G1]


def test_a_closing_that_tally_did_not_give_stays_not_given_in_the_copy():
    from tally_bridge.localcopy.store import from_json, to_json
    from tally_bridge.reader.records import Ledger
    from tally_bridge.reader.values import parse_amount

    zero = parse_amount("")
    snap = Snapshot(
        company=CO,
        copied_at=datetime(2026, 11, 22, tzinfo=UTC),
        max_alter_id=0,
        ledgers=[
            Ledger("A", "G", zero, zero, closing_given=False),
            Ledger("B", "G", zero, parse_amount("-5.00")),
        ],
        vouchers={},
    )
    back = from_json(to_json(snap)).ledgers
    assert [(x.name, x.closing_given) for x in back] == [("A", False), ("B", True)]
    assert back[1].closing.text == "5.00" and back[1].closing.side == "Dr"


def test_with_tally_closed_list_vouchers_asks_tally_once_then_reads_the_copy(copied):
    # TLR-7: each dated tool reads BOOKSFROM first. On Windows a closed port
    # waits for the whole timeout, so a second request to a closed Tally
    # would pass the call deadline before the copy answers.
    books, store = copied
    books.sent.clear()
    body = _ok(
        _call(books, store, "list_vouchers", {"from_date": "2026-01-01", "to_date": "2026-01-31"})
    )
    assert body["source"]["from"] == "local_copy"
    assert [r.findtext("HEADER/ID") for r in books.sent] == ["BridgeCompanies"]


# --- TLR-11: the copy of changes pages by AlterID ------------------------------------


def test_the_copy_of_changes_walks_the_pages_and_never_asks_for_all(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 10)
    _sync(books, store)
    # Two changes, three pages apart, with one empty page between them.
    books.put(G2, date(2026, 2, 3), "Sales", "102", 10 + ALTER_PAGE * 2 + 5)
    books.sent.clear()
    snap = _sync(books, store)
    assert G2 in snap.vouchers and snap.max_alter_id == 10 + ALTER_PAGE * 2 + 5
    asked = [_formula(r) for r in _since_requests(books)]
    assert all("$AlterID <= " in f for f in asked)
    # Pages 1 and 2 are empty, page 3 holds G2, then EMPTY_PAGES empty pages.
    assert len(asked) == 3 + EMPTY_PAGES


def test_one_copy_reads_at_most_max_pages(store):
    books = Books()
    books.put(G1, date(2026, 1, 3), "Sales", "101", 1)
    _sync(books, store)
    for i in range(MAX_PAGES + 5):
        guid = f"a1b2c3d4-0000-1111-2222-333344445555-{i + 1000:08x}"
        books.put(guid, date(2026, 1, 4), "Sales", str(200 + i), 1 + ALTER_PAGE * i + 1)
    books.sent.clear()
    snap = _sync(books, store)
    assert len(_since_requests(books)) == MAX_PAGES
    # The next copy goes on from the highest AlterID that this one read.
    assert snap.max_alter_id == 1 + ALTER_PAGE * (MAX_PAGES - 1) + 1
