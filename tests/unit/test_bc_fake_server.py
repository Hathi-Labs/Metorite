"""BC-OP-2: the fake BC server plays the BC rules that the reader tests need.

The fake is a test tool, so these cases check that it answers as §3.8.15.8
says: the two URL forms, the filter, the paging, 401, 405 and 429.
"""

from __future__ import annotations

import base64

import httpx
import pytest

from tests.unit.bc_fake_server import (
    INSTANCE,
    KEY,
    USER,
    FakeBc,
    FilterError,
    apply_filter,
    fixture,
)

FIRST = "1b2c3d4e-0001-4a5b-8c6d-000000000001"
BASIC = {"Authorization": "Basic " + base64.b64encode(f"{USER}:{KEY}".encode()).decode()}


@pytest.fixture
def fake():
    bc = FakeBc()
    bc.start()
    yield bc
    bc.stop()


def _get(bc: FakeBc, path: str, headers: dict[str, str] | None = None) -> httpx.Response:
    with httpx.Client(trust_env=False) as c:
        return c.get(bc.url + path, headers=headers if headers is not None else BASIC)


def test_the_fixtures_are_synthetic_and_hold_the_quote_case():
    rows = fixture("SYNTHETIC_api_customers.json")["value"]
    assert "O'Brien & Co" in {r["displayName"] for r in rows}


def test_the_filter_reads_a_doubled_quote_as_one_quote():
    rows = fixture("SYNTHETIC_api_customers.json")["value"]
    hit = apply_filter("displayName eq 'O''Brien & Co'", rows)
    assert [r["number"] for r in hit] == ["C00010"]


def test_the_filter_takes_functions_and_or():
    rows = fixture("SYNTHETIC_api_customers.json")["value"]
    hit = apply_filter("(contains(displayName,'brien')) or (startswith(number,'C0005'))", rows)
    assert {r["number"] for r in hit} == {"C00010", "C00020", "C00040", "C00050"}


def test_the_filter_refuses_broken_text():
    with pytest.raises(FilterError):
        apply_filter("displayName eq 'O'Brien'", [])


def test_api_companies(fake):
    answer = _get(fake, f"/{INSTANCE}/api/v2.0/companies")
    assert answer.status_code == 200
    assert {c["id"] for c in answer.json()["value"]} >= {FIRST}


def test_a_wrong_key_is_401(fake):
    bad = {"Authorization": "Basic " + base64.b64encode(f"{USER}:nope".encode()).decode()}
    assert _get(fake, f"/{INSTANCE}/api/v2.0/companies", bad).status_code == 401
    assert _get(fake, f"/{INSTANCE}/api/v2.0/companies", {}).status_code == 401


def test_the_api_off_is_405_and_an_old_server_is_404(fake):
    fake.api_off = True
    assert _get(fake, f"/{INSTANCE}/api/v2.0/companies").status_code == 405
    fake.api_off, fake.api = False, False
    assert _get(fake, f"/{INSTANCE}/api/v2.0/companies").status_code == 404
    assert _get(fake, f"/{INSTANCE}/ODataV4/Company").status_code == 200


def test_a_wrong_instance_is_404(fake):
    assert _get(fake, "/OTHER/api/v2.0/companies").status_code == 404


def test_429_with_retry_after(fake):
    fake.forced.append((429, {"Retry-After": "3"}))
    answer = _get(fake, f"/{INSTANCE}/api/v2.0/companies")
    assert answer.status_code == 429 and answer.headers["retry-after"] == "3"
    assert _get(fake, f"/{INSTANCE}/api/v2.0/companies").status_code == 200


def test_paging_gives_a_next_link_on_the_same_server(fake):
    fake.extra_customers = 30
    path = f"/{INSTANCE}/api/v2.0/companies({FIRST})/customers?$top=40"
    with httpx.Client(trust_env=False) as c:
        first = c.get(fake.url + path, headers={**BASIC, "Prefer": "odata.maxpagesize=10"}).json()
        assert len(first["value"]) == 10
        link = first["@odata.nextLink"]
        assert link.startswith(fake.url + f"/{INSTANCE}/")
        second = c.get(link, headers={**BASIC, "Prefer": "odata.maxpagesize=10"}).json()
    assert second["value"][0]["number"] != first["value"][0]["number"]


def test_an_odata_service_that_is_not_published_is_404(fake):
    name = "Company('SYNTHETIC%20Kay''s%20Stores%20%26%20Co')"
    ok = _get(fake, f"/{INSTANCE}/ODataV4/{name}/CustomerLedgerEntries")
    assert ok.status_code == 200 and len(ok.json()["value"]) == 3
    assert _get(fake, f"/{INSTANCE}/ODataV4/{name}/VendorLedgerEntries").status_code == 404


# -- BC-OP-3: the entities of the read tools ------------------------------------


def test_each_api_entity_of_the_tools_answers_rows(fake):
    from tests.unit.bc_fake_server import API_ENTITIES

    for entity in API_ENTITIES:
        answer = _get(fake, f"/{INSTANCE}/api/v2.0/companies({FIRST})/{entity}")
        assert answer.status_code == 200, entity
        assert answer.json()["value"], entity
    # An entity that the fake does not hold is 404, as on BC.
    path = f"/{INSTANCE}/api/v2.0/companies({FIRST})/agedAccountsReceivables"
    assert _get(fake, path).status_code == 404


def test_trial_balances_answer_the_newest_snapshot_on_or_before_the_date(fake):
    base = f"/{INSTANCE}/api/v2.0/companies({FIRST})/trialBalances?$filter="
    for op in ("eq", "le"):
        rows = _get(fake, base + f"dateFilter%20{op}%202026-05-31").json()["value"]
        assert {r["number"] for r in rows} == {"13100", "40100"}, op
        assert {r["dateFilter"] for r in rows} == {"2026-05-31"}
    rows = _get(fake, base + "dateFilter%20le%202026-03-31").json()["value"]
    assert rows == []


def test_the_vendor_ledger_service_answers_when_published(fake):
    name = "Company('SYNTHETIC%20Kay%27%27s%20Stores%20%26%20Co')"
    assert _get(fake, f"/{INSTANCE}/ODataV4/{name}/VendorLedgerEntries").status_code == 404
    fake.services.add("VendorLedgerEntries")
    answer = _get(fake, f"/{INSTANCE}/ODataV4/{name}/VendorLedgerEntries")
    assert answer.status_code == 200 and len(answer.json()["value"]) == 3
