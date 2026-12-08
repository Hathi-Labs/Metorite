"""BC-OP-2: the BC reader against the fake BC server (§3.8.15.2 and §3.8.15.4).

Each rule of the reader contract has a case here: the two URL forms, the
``$filter`` quoting, the paging, the timeouts and the deadline, the retries,
the error codes and the mode detect. The sign-in modes and TLS are in
``test_bc_reader_auth.py``.
"""

from __future__ import annotations

import socket
import sys
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "connectors" / "tally_bridge"))

from tally_bridge.bc.credentials import BcCredential  # noqa: E402
from tally_bridge.bc.reader import client as bc_client  # noqa: E402
from tally_bridge.bc.reader import query as q  # noqa: E402
from tally_bridge.bc.reader.errors import (  # noqa: E402
    CODES,
    BcAuth,
    BcBusy,
    BcDown,
    BcError,
    BcForbidden,
    BcNotFound,
    BcPageMissing,
    BcServiceOff,
    BcTimeout,
    BcUnreadable,
)
from tally_bridge.settings import Settings  # noqa: E402

from tests.unit.bc_fake_server import INSTANCE, KEY, USER, FakeBc  # noqa: E402

FIRST = "1b2c3d4e-0001-4a5b-8c6d-000000000001"
QUOTED = "SYNTHETIC Kay's Stores & Co"
MULLER = "Müller (DE)"
NOW = datetime(2026, 12, 8, 6, 0, tzinfo=UTC)


@pytest.fixture
def fake():
    bc = FakeBc()
    bc.start()
    yield bc
    bc.stop()


class Waits:
    """A fake sleep: it keeps each wait and does not wait."""

    def __init__(self) -> None:
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


def _settings(url: str, **kw) -> Settings:
    base = dict(bc_url=url, bc_instance=INSTANCE, bc_tls="plain", bc_auth="basic")
    base.update(kw)
    return Settings(**base).validate()  # type: ignore[arg-type]


def _client(url: str, waits: Waits | None = None, factor: float = 1.0, **kw):
    timeout = kw.pop("timeout", bc_client.TIMEOUT)
    return bc_client.BcClient(
        _settings(url, **kw),
        BcCredential(USER, KEY),
        sleep=waits or Waits(),
        jitter=lambda lo, hi: factor,
        now=lambda: NOW,
        timeout=timeout,
    )


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# -- the URL forms and the filter ---------------------------------------------


def test_the_api_url_takes_a_guid_only():
    assert q.api_path("BC230", FIRST.upper(), "customers") == (
        f"/BC230/api/v2.0/companies({FIRST})/customers"
    )
    for bad in ("x) or 1 eq 1", "../companies", ""):
        with pytest.raises(q.BadQuery):
            q.api_path("BC230", bad, "customers")
    with pytest.raises(q.BadQuery):
        q.api_path("BC230", FIRST, "customers/../x")
    with pytest.raises(q.BadQuery):
        q.api_path("BC2/30", FIRST, "customers")


def test_the_odata_url_doubles_a_quote_and_encodes_the_name():
    path = q.odata_path("BC230", QUOTED, "CustomerLedgerEntries")
    assert path == (
        "/BC230/ODataV4/Company('SYNTHETIC%20Kay%27%27s%20Stores%20%26%20Co')/CustomerLedgerEntries"
    )
    with pytest.raises(q.BadQuery):
        q.odata_path("BC230", QUOTED, "Customer Ledger")


def test_a_filter_literal_doubles_each_quote():
    assert q.eq("displayName", "O'Brien & Co") == "displayName eq 'O''Brien & Co'"
    assert q.literal("''") == "''''''"
    assert q.eq("Open", True) == "Open eq true"
    with pytest.raises(q.BadQuery):
        q.eq("displayName eq 'x' or number", "y")


def test_the_query_value_is_url_encoded_whole():
    text = q.query_string(filter=q.eq("displayName", "O'Brien & Co"), top=3)
    assert text == "$filter=displayName%20eq%20%27O%27%27Brien%20%26%20Co%27&$top=3"


async def test_o_brien_reaches_the_fake_quoted_and_encoded_and_finds_the_row(fake):
    reader = _client(fake.url)
    page = await reader.api_rows(FIRST, "customers", filter=q.eq("displayName", "O'Brien & Co"))
    assert [r["number"] for r in page.rows] == ["C00010"]
    seen = fake.seen[-1]
    assert "O%27%27Brien%20%26%20Co" in seen.raw_query
    assert seen.query["$filter"] == "displayName eq 'O''Brien & Co'"
    # The & did not start a second query key.
    assert set(seen.query) == {"$filter", "$top"}


async def test_an_odata_read_with_a_quote_and_an_amp_in_the_company(fake):
    reader = _client(fake.url)
    page = await reader.odata_rows(
        QUOTED,
        "CustomerLedgerEntries",
        filter=q.all_of([q.eq("Customer_No", "C00010"), q.eq("Open", True)]),
    )
    assert [r["Entry_No"] for r in page.rows] == [101]
    assert "Company('SYNTHETIC%20Kay%27%27s%20Stores%20%26%20Co')" in fake.seen[-1].raw_path


# -- paging --------------------------------------------------------------------


async def test_paging_asks_for_cap_plus_one_and_stops_there(fake):
    fake.extra_customers = 300
    page = await _client(fake.url).api_rows(FIRST, "customers")
    assert len(page.rows) == 200 and page.more is True
    assert fake.seen[0].query["$top"] == "201"
    assert all(s.headers["prefer"] == "odata.maxpagesize=100" for s in fake.seen)
    assert len(fake.seen) == 3  # 100 + 100 + 1 rows


async def test_exactly_cap_rows_is_not_more(fake):
    fake.extra_customers = 195  # 5 fixture rows + 195 = 200
    page = await _client(fake.url).api_rows(FIRST, "customers")
    assert len(page.rows) == 200 and page.more is False


async def test_paging_stops_after_ten_pages(fake):
    fake.extra_customers = 300
    fake.max_page = 5
    page = await _client(fake.url).api_rows(FIRST, "customers")
    assert len(fake.seen) == 10
    assert len(page.rows) == 50 and page.more is True


@pytest.mark.parametrize(
    "link",
    [
        "http://127.0.0.2:{port}/BC230/api/v2.0/companies",  # another host
        "http://127.0.0.1:1/BC230/api/v2.0/companies",  # another port
        "https://127.0.0.1:{port}/BC230/api/v2.0/companies",  # another scheme
        "http://127.0.0.1:{port}/OTHER/api/v2.0/companies",  # another instance
        "http://user@127.0.0.1:{port}/BC230/api/v2.0/companies",  # a user part
        "http://127.0.0.1:{port}/BC230/../OTHER/api/v2.0/companies",  # a dot segment
        "http://127.0.0.1:{port}/BC230/%2e%2e/OTHER/api/v2.0/companies",  # encoded
        "http://127.0.0.1:{port}/BC230/%2E%2E/OTHER/api/v2.0/companies",  # upper case
        "http://127.0.0.1:{port}/BC230/%252e%252e/OTHER/api/v2.0/companies",  # twice
        "http://127.0.0.1:{port}/BC230/x%2F..%2F..%2FOTHER/api/v2.0/companies",
        "/BC230/../OTHER/api/v2.0/companies",  # a relative link
        "http://127.0.0.1:{port}/BC2300/api/v2.0/companies",  # a longer instance
        "http://127.0.0.1:{port}/BC230/..;/OTHER/api/v2.0/companies",  # a path parameter
        "http://127.0.0.1:{port}/BC230/%25252e%25252e/OTHER/api/v2.0/companies",  # 3 times
        "http://127.0.0.1:{port}/BC230/%c0%ae%c0%ae/OTHER/api/v2.0/companies",  # overlong
        "http://127.0.0.1:{port}/BC230/%EF%BC%8E%EF%BC%8E/OTHER/api/v2.0/companies",  # fullwidth
        "http://127.0.0.1:{port}/BC230/\uff0e\uff0e/OTHER/api/v2.0/companies",  # raw fullwidth
        "http://127.0.0.1:{port}/BC230/..%3b/OTHER/api/v2.0/companies",  # an encoded ;
        "http://127.0.0.1:{port}/BC230/%2e%2e%00/OTHER/api/v2.0/companies",  # a NUL
        "http://127.0.0.1:{port}/BC230/..%20/OTHER/api/v2.0/companies",  # a trailing space
        "http://127.0.0.1:{port}/BC230/api./v2.0/companies",  # a trailing dot
    ],
)
async def test_a_next_link_to_another_place_is_refused(fake, link):
    fake.extra_customers = 300
    fake.next_link_to = link.format(port=fake.url.rsplit(":", 1)[1])
    with pytest.raises(BcUnreadable):
        await _client(fake.url).api_rows(FIRST, "customers")
    assert len(fake.seen) == 1  # the reader never followed it
    assert not any("OTHER" in s.path or "OTHER" in s.raw_path for s in fake.seen)
    assert not any(s.path.startswith("/BC2300") for s in fake.seen)


async def test_an_odata_read_pages_on_the_encoded_company_path(fake):
    """The company path holds %20, %27 and %26. Each later page reaches the
    same encoded path, and every row comes back. With one decode round only,
    the check would refuse the encoded segment, and this case fails."""
    fake.max_page = 1
    page = await _client(fake.url).odata_rows(QUOTED, "CustomerLedgerEntries")
    assert [r["Entry_No"] for r in page.rows] == [101, 102, 103] and page.more is False
    assert len(fake.seen) == 3
    want = (
        "/BC230/ODataV4/Company('SYNTHETIC%20Kay%27%27s%20Stores%20%26%20Co')/CustomerLedgerEntries"
    )
    assert [s.raw_path for s in fake.seen] == [want] * 3
    assert [s.query.get("$skiptoken") for s in fake.seen] == [None, "1", "2"]


@pytest.mark.parametrize("company", [QUOTED, MULLER])
async def test_a_raw_next_link_with_a_space_or_a_non_ascii_character_still_pages(fake, company):
    """A BC server can send the nextLink with a raw space, a raw quote or a
    raw character outside ASCII, such as Company('Müller (DE)'). The reader
    encodes it and pages on."""
    fake.max_page = 1
    fake.raw_next_link = True
    page = await _client(fake.url).odata_rows(company, "CustomerLedgerEntries")
    assert len(page.rows) == 3 and page.more is False
    want = (
        f"/BC230/ODataV4/Company('{company.replace(chr(39), chr(39) * 2)}')/CustomerLedgerEntries"
    )
    assert [s.path for s in fake.seen] == [want] * 3


async def test_the_raw_link_guard_alone_refuses_a_resolved_dot_link(fake):
    """urljoin resolves the dots of a relative link, so the joined target is
    clean and on the instance. Only the guard on the raw link refuses it: a BC
    server never sends a dot segment, so such a link is not a BC answer."""
    link = "/BC230/api/../api/v2.0/companies"
    target = urljoin(fake.url + "/BC230/api/v2.0/companies", link)
    assert bc_client._clean_path(urlsplit(target).path)
    assert urlsplit(target).path.split("/")[1] == INSTANCE
    fake.extra_customers = 300
    fake.next_link_to = link
    with pytest.raises(BcUnreadable):
        await _client(fake.url).api_rows(FIRST, "customers")
    assert len(fake.seen) == 1


async def test_the_instance_segment_ignores_case(fake):
    fake.extra_customers = 300
    fake.next_link_to = fake.url + "/bc230/api/v2.0/companies"
    page = await _client(fake.url).api_rows(FIRST, "customers", cap=150)
    # The reader followed it, and the fake (as BC) ignores the case too.
    assert [s.path for s in fake.seen][1] == "/bc230/api/v2.0/companies"
    assert len(page.rows) == 102


async def test_a_next_link_on_the_same_instance_is_followed(fake):
    fake.extra_customers = 300
    fake.next_link_to = "/BC230/api/v2.0/companies"  # relative, the same place
    page = await _client(fake.url).api_rows(FIRST, "customers", cap=150)
    assert len(fake.seen) == 2 and fake.seen[1].path == "/BC230/api/v2.0/companies"
    assert page.rows


async def test_no_read_without_a_server_instance():
    reader = bc_client.BcClient(Settings(), BcCredential(USER, KEY), sleep=Waits())
    with pytest.raises(BcNotFound):
        await reader.api_rows(FIRST, "customers")
    with pytest.raises(BcNotFound):
        await reader.detect()


async def test_a_bad_value_is_a_bc_error_never_a_bare_value_error(fake):
    with pytest.raises(BcError):
        await _client(fake.url).api_rows("not-a-guid", "customers")


# -- timeouts and the deadline ---------------------------------------------------


def test_the_timeouts_are_the_spec_values():
    t = bc_client.TIMEOUT
    assert (t.connect, t.read, t.write, t.pool) == (5.0, 15.0, 5.0, 5.0)
    assert Settings().call_deadline_s == 25.0


async def test_the_total_deadline_gives_bc_timeout(fake):
    fake.delay_s = 2.0
    with pytest.raises(BcTimeout) as exc:
        await _client(fake.url, call_deadline_s=0.5, tally_timeout_s=0.5).api_rows(
            FIRST, "customers"
        )
    assert exc.value.code == "bc_timeout"


async def test_a_read_timeout_is_not_tried_again(fake):
    fake.delay_s = 1.0
    waits = Waits()
    short = httpx.Timeout(5.0, read=0.2)
    with pytest.raises(BcTimeout):
        await _client(fake.url, waits, timeout=short).api_rows(FIRST, "customers")
    assert len(fake.seen) == 1 and waits.waits == []


# -- retries ---------------------------------------------------------------------


async def test_a_connect_error_is_tried_twice_more_then_bc_down():
    waits = Waits()
    url = f"http://127.0.0.1:{_free_port()}"
    with pytest.raises(BcDown) as exc:
        await _client(url, waits, factor=1.2).api_rows(FIRST, "customers")
    assert exc.value.code == "bc_down" and exc.value.server == "127.0.0.1"
    assert waits.waits == pytest.approx([0.6, 1.2])


async def test_a_connect_timeout_is_tried_again(monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectTimeout("slow")
        return httpx.Response(200, json={"value": []})

    waits = Waits()
    reader = bc_client.BcClient(
        _settings("http://127.0.0.1:7048"),
        BcCredential(USER, KEY),
        transport=httpx.MockTransport(handler),
        sleep=waits,
        jitter=lambda lo, hi: 1.0,
    )
    page = await reader.api_rows(FIRST, "customers")
    assert page.rows == [] and len(calls) == 2 and waits.waits == [0.5]


async def test_the_jitter_is_a_factor_from_0_8_to_1_2(fake):
    asked = []

    def jitter(lo: float, hi: float) -> float:
        asked.append((lo, hi))
        return 0.8

    fake.forced.extend([(502, {}), (504, {}), (503, {})])
    waits = Waits()
    reader = bc_client.BcClient(
        _settings(fake.url), BcCredential(USER, KEY), sleep=waits, jitter=jitter
    )
    with pytest.raises(BcBusy) as exc:
        await reader.api_rows(FIRST, "customers")
    assert exc.value.code == "bc_busy"
    assert asked == [(0.8, 1.2), (0.8, 1.2)]
    assert waits.waits == pytest.approx([0.4, 0.8])
    assert len(fake.seen) == 3  # 3 requests in all


async def test_429_obeys_retry_after_in_seconds(fake):
    fake.forced.append((429, {"Retry-After": "2"}))
    waits = Waits()
    page = await _client(fake.url, waits).api_rows(FIRST, "customers")
    assert len(page.rows) == 5 and waits.waits == [2.0]


async def test_503_obeys_retry_after_as_an_http_date(fake):
    when = format_datetime(NOW + timedelta(seconds=3), usegmt=True)
    fake.forced.append((503, {"Retry-After": when}))
    waits = Waits()
    await _client(fake.url, waits).api_rows(FIRST, "customers")
    assert waits.waits == [3.0]


async def test_no_try_again_when_the_wait_and_6_s_do_not_fit(fake):
    fake.forced.append((429, {"Retry-After": "20"}))  # 20 + 6 > 25
    waits = Waits()
    with pytest.raises(BcBusy):
        await _client(fake.url, waits).api_rows(FIRST, "customers")
    assert waits.waits == [] and len(fake.seen) == 1


@pytest.mark.parametrize(
    "status,error",
    [
        (400, BcUnreadable),
        (401, BcAuth),
        (403, BcForbidden),
        (404, BcNotFound),
        (405, BcServiceOff),
        (500, BcUnreadable),
        (302, BcUnreadable),
    ],
)
async def test_these_statuses_are_never_tried_again(fake, status, error):
    fake.forced.append((status, {"Location": "http://127.0.0.1:1/"}))
    waits = Waits()
    with pytest.raises(error):
        await _client(fake.url, waits).api_rows(FIRST, "customers")
    assert waits.waits == [] and len(fake.seen) == 1


def test_retry_after_parse():
    assert bc_client.retry_after_s("5", NOW) == 5.0
    assert bc_client.retry_after_s(format_datetime(NOW - timedelta(seconds=9)), NOW) == 0.0
    assert bc_client.retry_after_s("soon", NOW) is None
    assert bc_client.retry_after_s(None, NOW) is None


# -- the errors ------------------------------------------------------------------


def test_each_code_of_the_table_has_an_error():
    assert set(CODES) == {
        "bc_down",
        "bc_timeout",
        "bc_busy",
        "bc_auth",
        "bc_forbidden",
        "bc_service_off",
        "bc_not_found",
        "bc_page_missing",
        "bc_tls",
        "bc_unreadable",
    }


async def test_a_404_on_an_odata_service_is_bc_page_missing(fake):
    with pytest.raises(BcPageMissing) as exc:
        await _client(fake.url).odata_rows(QUOTED, "VendorLedgerEntries")
    assert exc.value.code == "bc_page_missing" and exc.value.service == "VendorLedgerEntries"


async def test_a_404_on_an_api_path_is_bc_not_found(fake):
    with pytest.raises(BcNotFound):
        await _client(fake.url).api_rows(FIRST, "trialBalances")


async def test_an_answer_that_does_not_parse_is_bc_unreadable(fake):
    fake.bad_body = True
    with pytest.raises(BcUnreadable):
        await _client(fake.url).api_rows(FIRST, "customers")


# -- the mode detect (§3.8.15.4) ---------------------------------------------------


async def test_detect_api_mode_and_the_version(fake):
    reader = _client(fake.url)
    found = await reader.detect()
    assert found.mode == "api" and reader.mode == "api"
    assert found.version == "23.0.12034.0"
    assert {c["name"] for c in found.companies} == {"SYNTHETIC Trading Ltd", QUOTED}
    assert fake.seen[0].path == f"/{INSTANCE}/api/v2.0/companies"
    assert fake.seen[0].query["$select"] == "id,name,displayName,systemVersion"


@pytest.mark.parametrize("knob", ["api", "api_off"])
async def test_detect_falls_back_to_odata_on_404_or_405(fake, knob):
    setattr(fake, knob, knob == "api_off")
    reader = _client(fake.url)
    found = await reader.detect()
    assert found.mode == "odata" and found.version is None
    assert {c["name"] for c in found.companies} == {"SYNTHETIC Trading Ltd", QUOTED, MULLER}
    assert [s.path for s in fake.seen] == [
        f"/{INSTANCE}/api/v2.0/companies",
        f"/{INSTANCE}/ODataV4/Company",
    ]


async def test_detect_with_both_off_is_an_error_of_the_table(fake):
    fake.api_off = fake.odata_off = True
    with pytest.raises(BcServiceOff):
        await _client(fake.url).detect()


async def test_detect_on_a_wrong_instance_is_bc_not_found(fake):
    fake.instance = "OTHER"
    with pytest.raises(BcNotFound):
        await _client(fake.url).detect()


async def test_a_404_on_companies_in_api_mode_detects_again(fake):
    reader = _client(fake.url, bc_mode="api")
    assert reader.mode == "api"
    fake.api = False  # the admin points the program at an older instance
    found = await reader.companies()
    assert found.mode == "odata" and reader.mode == "odata"


async def test_companies_in_odata_mode_reads_odata_only(fake):
    reader = _client(fake.url, bc_mode="odata")
    found = await reader.companies()
    assert found.mode == "odata"
    assert [s.path for s in fake.seen] == [f"/{INSTANCE}/ODataV4/Company"]
