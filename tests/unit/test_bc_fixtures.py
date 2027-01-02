"""BC-OP-5: the recorder, its scrub and its replay (§3.8.15.8).

The recorder runs here against the fake BC server only, and its files go to a
temporary folder. No file of these tests is a recording of a real Business
Central, and none may reach ``fixtures/bc/recorded/``.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

REPO = Path(__file__).resolve().parents[2]
BRIDGE = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(BRIDGE / "recorder"))
sys.path.insert(0, str(BRIDGE))

import bc_scrub  # noqa: E402
import record_bc  # noqa: E402
from tally_bridge.bc.tools import server as bc_server  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402

from tests.unit.bc_fake_server import (  # noqa: E402
    DOMAIN,
    INSTANCE,
    KEY,
    USER,
    WIN_PASSWORD,
    WIN_USER,
    FakeBc,
)
from tests.unit.bc_replay_server import RECORDED, labels, load, replay  # noqa: E402
from tests.unit.test_bc_reader_auth import LINUX_ACCEPTOR  # noqa: E402
from tests.unit.test_bc_recorded import (  # noqa: E402
    assert_each_tool_answers_its_shape,
    assert_the_recording_holds_rows,
)

TRADING = "SYNTHETIC Trading Ltd"
ODD = (
    "SYNTHETIC Kay's Stores & Co",
    "Müller (DE)",
    "Sales / Service GmbH",
    "A; B Ltd",
    "100% Foods",
)
#: Texts of the SYNTHETIC fixtures. None may reach a recorded file.
SECRET_TEXTS = (
    "SYNTHETIC", "Müller", "Foods", "Service", "Kay", "O'Brien", "C00010", KEY, USER,
    "127.0.0.1",
)


@pytest.fixture
def fake():
    bc = FakeBc()
    bc.services.add("VendorLedgerEntries")
    bc.start()
    yield bc
    bc.stop()


def _argv(fake: FakeBc, out: Path, *extra: str, user: str = USER, companies=(TRADING, *ODD)):
    argv = [
        "--url", fake.url, "--instance", INSTANCE, "--tls", "plain", "--user", user,
        "--from", "2026-04-01", "--to", "2026-06-30", "--customer", "C00010",
        "--vendor", "V00010", "--out", str(out), "--balance-matches", "le",
    ]
    for company in companies:
        argv += ["--company", company]
    return argv + list(extra)


def _run(fake, out, monkeypatch, *extra, secret=KEY, **kw) -> tuple[int, str]:
    monkeypatch.setenv(record_bc.SECRET_ENV, secret)
    said: list[str] = []
    code = record_bc.main(_argv(fake, out, *extra, **kw), say=said.append)
    return code, "\n".join(said)


def _text(out: Path) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(out.glob("*.json")))


# -- one run, end to end ---------------------------------------------------------


@pytest.mark.parametrize("raw_next_link", [False, True])
async def test_the_recorder_writes_scrubbed_files_and_the_replay_serves_them(
    fake, tmp_path, monkeypatch, raw_next_link
):
    fake.raw_next_link = raw_next_link
    # The API list of the fake holds fewer companies than its OData list.
    fake._companies = [
        {"id": c["Id"], "name": c["Name"], "displayName": c["Display_Name"]}
        for c in fake._odata_companies
    ]
    # Three entries of one customer in each company, so each ledger pages.
    rows = fake._ledger["by_company"][ODD[0]][:1] * 3
    for name in (TRADING, *ODD):
        fake._ledger["by_company"][name] = [
            {**r, "Entry_No": n, "Customer_No": "C00010", "Posting_Date": "2026-04-02"}
            for n, r in enumerate(rows, 1)
        ]
    monkeypatch.setenv(record_bc.SECRET_ENV, KEY)
    args = record_bc._args(_argv(fake, tmp_path))
    o = record_bc.Options(
        url=args.url, instance=args.instance, user=args.user, secret=KEY, tls="plain",
        companies=tuple(args.company), from_date=args.from_date, to_date=args.to_date,
        customer="C00010", vendor="V00010",
    )
    documents, facts, _ = await record_bc.record(o, say=lambda line: None)
    assert record_bc.problems(o, documents, facts) == []
    record_bc.write(tmp_path, o.label, documents, facts)

    assert {p.name[: len(record_bc.PREFIX)] for p in tmp_path.iterdir()} == {record_bc.PREFIX}
    text = _text(tmp_path)
    for secret in SECRET_TEXTS:
        assert secret not in text, secret
    assert {r.method for r in fake.seen} == {"GET"}

    assert facts["mode"] == "api"
    assert len(facts["companies"]) == 6
    assert all(bc_scrub.is_skeleton(name) for name in facts["companies"])
    segments = [x for x in facts["next_links"] if x["company_segment"]]
    assert segments, "no nextLink with a company name"
    assert any(x["raw_non_ascii"] for x in segments) is raw_next_link
    assert all(x["host_same"] and x["instance"] == "same" for x in facts["next_links"])
    assert {c["code"] for c in facts["calls"]} <= {"ok"}

    results = await assert_each_tool_answers_its_shape(tmp_path, o.label)
    tools = {call["tool"] for call, _, _ in results}
    assert tools == {"bc_companies", *record_bc_tools()}
    ledgers = [a for c, _, a in results if c["tool"] == "bc_customer_ledger"]
    assert len(ledgers) == 6 and all(a["rows"] for a in ledgers[1:])


def record_bc_tools() -> set[str]:
    from tests.unit.test_bc_tools import CALLS

    return set(CALLS)


def test_the_command_records_both_balance_operators_and_keeps_the_answer(
    fake, tmp_path, monkeypatch
):
    code, said = _run(fake, tmp_path, monkeypatch, companies=(TRADING,))
    assert code == 0, said
    facts, documents = load(tmp_path, "basic")
    assert facts["balance_operator_matches"] == "le"
    filters = [d["variant"] for d in documents if "trialBalances" in d["request"]]
    assert "" in filters and "eq" in filters
    asked = [unquote(r.raw_query) for r in fake.seen if "trialBalances" in r.path]
    assert any("dateFilter le " in q for q in asked)
    assert any("dateFilter eq " in q for q in asked)
    assert bc_server.BALANCE_DATE_OPERATOR == "le"
    assert "REAL values" in said and KEY not in said


async def test_no_input_of_a_call_reaches_the_file(fake, monkeypatch, tmp_path):
    """BC-FIX R1: a document number, an account and a cursor are values of the
    customer. The facts file holds only tokens for them."""
    monkeypatch.setenv(record_bc.SECRET_ENV, KEY)
    args = record_bc._args(_argv(fake, tmp_path, companies=(TRADING,)))
    o = record_bc.Options(
        url=args.url, instance=args.instance, user=args.user, secret=KEY, tls="plain",
        companies=(TRADING,), from_date=args.from_date, to_date=args.to_date,
        customer="C00010", vendor="V00010",
    )
    _, facts, _ = await record_bc.record(o, say=lambda line: None)
    held = [c["args"] for c in facts["calls"]]
    for key in ("number", "document_no", "after", "accounts", "customer", "vendor", "party"):
        assert any(key in a for a in held), key
    text = json.dumps(held)
    for value in ("SO-0", "SI-1", "13100", "40100", "C00010", "V00010"):
        assert value not in text, value
    assert {a["after"] for a in held if isinstance(a.get("after"), int)} == {0}
    assert bc_scrub._check_calls(facts) == []


@pytest.mark.parametrize("args", [
    {"number": "SO-0001"}, {"after": 7}, {"after": "SO-0001"}, {"accounts": ["13100"]},
    {"document_no": "SI-1001"}, {"company": TRADING}, {"type": "SO-0001"}, {"new_input": "x"},
])
def test_the_scrub_check_stops_a_raw_input(args):
    (found,) = bc_scrub._check_calls({"calls": [{"args": args}]})
    assert next(iter(args)) in found and str(next(iter(args.values()))) not in found


def test_a_second_run_of_a_label_needs_replace(fake, tmp_path, monkeypatch):
    assert _run(fake, tmp_path, monkeypatch, companies=(TRADING,))[0] == 0
    before = _text(tmp_path)
    code, said = _run(fake, tmp_path, monkeypatch, companies=(TRADING,))
    assert code == 2 and "--replace" in said
    assert _text(tmp_path) == before
    assert _run(fake, tmp_path, monkeypatch, "--replace", companies=(TRADING,))[0] == 0
    assert labels(tmp_path) == ["basic"]


def test_a_wrong_key_writes_nothing(fake, tmp_path, monkeypatch):
    code, said = _run(fake, tmp_path / "out", monkeypatch, secret="SYNTHETIC-wrong")
    assert code == 1, said
    assert not (tmp_path / "out").exists()


def test_a_company_that_bc_does_not_have_writes_nothing(fake, tmp_path, monkeypatch):
    code, said = _run(fake, tmp_path / "out", monkeypatch, companies=("No Such Co",))
    assert code == 1 and "No Such Co" in said
    assert not (tmp_path / "out").exists()


def test_a_failed_scrub_check_writes_nothing(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(
        bc_scrub.Scrubber, "token", lambda self, key, value: "accounts@acme.example"
    )
    code, said = _run(fake, tmp_path / "out", monkeypatch, companies=(TRADING,))
    assert code == 2 and "scrub check FAILED" in said
    assert "accounts@" not in said
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("option", ["--key", "--password", "--secret"])
def test_the_key_is_not_an_argument(fake, tmp_path, option):
    with pytest.raises(SystemExit):
        record_bc._args(_argv(fake, tmp_path, option, "x"))


@LINUX_ACCEPTOR
async def test_a_windows_sign_in_records_and_replays(tmp_path, monkeypatch):
    bc = FakeBc(auth="windows")
    bc.start()
    try:
        monkeypatch.setenv(record_bc.SECRET_ENV, WIN_PASSWORD)
        o = record_bc.Options(
            url=bc.url, instance=INSTANCE, user=f"{DOMAIN}\\{WIN_USER}", secret=WIN_PASSWORD,
            companies=(TRADING,), from_date="2026-04-01", to_date="2026-06-30", auth="windows",
            tls="plain", customer="C00010", label="windows",
        )
        documents, facts, _ = await record_bc.record(o, say=lambda line: None)
    finally:
        bc.stop()
    assert record_bc.problems(o, documents, facts) == []
    assert not any(d["status"] == 401 for d in documents.values())
    record_bc.write(tmp_path, o.label, documents, facts)
    assert WIN_PASSWORD not in _text(tmp_path)
    await assert_each_tool_answers_its_shape(tmp_path, "windows")


@pytest.mark.parametrize("knob,status", [("api_off", 405), ("api", 404)])
async def test_a_server_with_no_api_records_its_status_and_replays(tmp_path, knob, status):
    bc = FakeBc(api_off=True) if knob == "api_off" else FakeBc(api=False)
    bc.services.add("VendorLedgerEntries")
    bc.start()
    try:
        o = record_bc.Options(
            url=bc.url, instance=INSTANCE, user=USER, secret=KEY, companies=(ODD[0],),
            from_date="2026-04-01", to_date="2026-06-30", tls="plain", customer="C00010",
            vendor="V00010", label="api-off",
        )
        documents, facts, _ = await record_bc.record(o, say=lambda line: None)
    finally:
        bc.stop()
    assert facts["mode"] == "odata"
    assert status in {d["status"] for d in documents.values()}
    assert record_bc.problems(o, documents, facts) == []
    record_bc.write(tmp_path, o.label, documents, facts)
    results = await assert_each_tool_answers_its_shape(tmp_path, "api-off")
    codes = {call["tool"]: code for call, code, _ in results}
    assert codes["bc_customer_ledger"] == "ok" and codes["bc_customers"] == "refused"


async def test_a_recording_keeps_both_reads_of_a_query(fake, tmp_path):
    """Task 7240: the scrub gives the two filters of a query one form. The recording must
    keep both answers, so a row that only its name finds is in the replay too."""
    first, second = fake._customers["value"][:2]
    first["number"], second["displayName"] = "C00010", "SYNTHETIC Shop C00010"
    assert _run_sync(fake, tmp_path) == 0
    results = await assert_each_tool_answers_its_shape(tmp_path, "basic")
    asked = {c["tool"]: a["count"] for c, _, a in results if "query" in c["args"]}
    assert set(asked) == {"bc_customers", "bc_vendors", "bc_items"}
    assert asked["bc_customers"] == 2


async def test_a_replay_refuses_a_link_to_another_host(fake, tmp_path, monkeypatch):
    """``PublicODataBaseUrl``: the recorded link stays foreign, so the replay
    shows the same refusal that the customer would see."""
    assert _run_sync(fake, tmp_path) == 0
    changed = 0
    for path in tmp_path.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        if bc_scrub.HOST in text and "generalLedgerEntries" in text:
            path.write_text(text.replace(bc_scrub.HOST, bc_scrub.OTHER_HOST), encoding="utf-8")
            changed += 1
    assert changed
    codes = {call["tool"]: code for call, code, _ in await replay(tmp_path, "basic")}
    assert codes["bc_gl_entries"] == "bc_unreadable"
    with pytest.raises(AssertionError):
        await assert_each_tool_answers_its_shape(tmp_path, "basic")


def _run_sync(fake: FakeBc, out: Path) -> int:
    """One run in a thread, because ``main`` starts its own event loop."""
    import os
    from concurrent.futures import ThreadPoolExecutor

    old = os.environ.get(record_bc.SECRET_ENV)
    os.environ[record_bc.SECRET_ENV] = KEY
    try:
        with ThreadPoolExecutor(1) as pool:
            argv = _argv(fake, out, companies=(TRADING,))
            return pool.submit(record_bc.main, argv, say=lambda line: None).result(timeout=120)
    finally:
        if old is None:
            os.environ.pop(record_bc.SECRET_ENV, None)
        else:
            os.environ[record_bc.SECRET_ENV] = old


# -- the scrub -------------------------------------------------------------------


def _scrubber() -> bc_scrub.Scrubber:
    return bc_scrub.Scrubber(
        url="https://bc01.office.lan:7048", instance="BC230",
        services=("CustomerLedgerEntries",),
    )


#: A made-up person. SYNTHETIC.
PERSON = {
    "id": "6f1e2d3c-1111-4a5b-8c6d-0a1b2c3d4e5f",
    "number": "C-REAL-77",
    "displayName": "Ravi Kumar Traders",
    "addressLine1": "14 Park Street",
    "city": "Kolkata",
    "postalCode": "700016",
    "phoneNumber": "+91 98300 12345",
    "email": "ravi.kumar@ravitraders.example",
    "taxRegistrationNumber": "19ABCDE1234F1Z5",
    "balanceDue": 184233.5,
    "creditLimit": 0,
    "lastEntry": 41822,
    "balanceAtDateDebit": "12,34,567.89",
    "balanceAtDateCredit": "",
    "status": "Open",
    "currencyCode": "INR",
    "invoiceDate": "2026-05-02",
    "blocked": " ",
    "nested": {"contact": "Meera Das", "mobile": 9830012345},
}


def test_the_scrub_keeps_no_address_phone_or_mail():
    row = _scrubber().row(PERSON)
    text = json.dumps(row, ensure_ascii=False)
    for private in (
        "Ravi", "Park Street", "Kolkata", "700016", "98300", "ravitraders", "ABCDE1234",
        "Meera", "9830012345", "184233", "41822", "12,34,567", "C-REAL", "6f1e2d3c",
    ):
        assert private not in text, private
    assert row["status"] == "Open" and row["currencyCode"] == "INR"
    assert row["invoiceDate"] == "2026-05-02" and row["blocked"] == " "
    assert row["creditLimit"] == 0 and row["balanceAtDateCredit"] == ""
    assert re.fullmatch(r"[1-9]\d,\d\d,\d{3}\.\d\d", row["balanceAtDateDebit"])
    assert bc_scrub.check({"body": {"value": [row]}}) == []


def test_an_equal_value_stays_equal_and_two_runs_differ():
    scrub = _scrubber()
    assert scrub.row(PERSON) == scrub.row(PERSON)
    long = "12,34,56,78,901.23"
    assert scrub.amount_text(long) == scrub.amount_text(long) != _scrubber().amount_text(long)
    assert scrub.amount_text("0.00") == "0.00"


@pytest.mark.parametrize(
    "row",
    [
        {"addressLine1": "14 Park Street"},
        {"phoneNumber": "+91 98300 12345"},
        {"email": "a@b.in"},
        {"displayName": "Ravi Kumar Traders"},
        {"mobile": 9830012345},
        {"status": "see https://bc01.office.lan/x"},
    ],
)
def test_the_check_fails_on_a_value_that_was_not_scrubbed(row):
    assert bc_scrub.check({"body": {"value": [row]}})


def test_the_check_fails_on_a_forbidden_text_and_a_real_company_name():
    assert bc_scrub.check({"x": "the key is HUNTER22"}, ("hunter22",))
    real = {"companies": True, "body": {"value": [{"name": "Acme Pharma"}]}}
    assert bc_scrub.check(real)


@pytest.mark.parametrize(
    "name,segment",
    [
        ("Müller (DE)", "M%C3%BCller%20%28DE%29"),
        ("Müller (DE)", "Müller (DE)"),
        ("Sales / Service GmbH", "Sales%20%2F%20Service%20GmbH"),
        ("Sales / Service GmbH", "Sales / Service GmbH"),
        ("Q4 %FF Sales", "Q4%20%FF%20Sales"),
        ("Q4 %FF Sales", "Q4%20%25FF%20Sales"),
        ("Kay's Stores", "Kay%27%27s%20Stores"),
    ],
)
def test_the_scrubbed_next_link_keeps_the_form_of_the_company_segment(name, segment):
    scrub = _scrubber()
    link = (
        f"https://bc01.office.lan:7048/BC230/ODataV4/Company('{segment}')"
        "/CustomerLedgerEntries?$skiptoken='C-REAL-77'"
    )
    out = scrub.link(link, company=name)
    assert out.startswith(f"{bc_scrub.HOST}/BC230/ODataV4/Company('c1")
    assert out.endswith("')/CustomerLedgerEntries?$skiptoken=T1")
    got = out.split("Company('", 1)[1].split("')/", 1)[0]
    for part in ("Müller", "Sales", "Kay", "C-REAL"):
        assert part not in out
    for mark in ("%20", "%28", "%29", "%2F", "%27%27", "%FF", "%25", " / ", " (", "/"):
        assert (mark in got) is (mark in segment), mark
    assert ("%C3%BC" in got) is ("%C3%BC" in segment)
    # The path of the reader for the scrubbed name matches the link as the real
    # path matched the real link.
    fine = "%FF%20" not in segment
    wanted = scrub.company(name).replace("'", "''")
    assert (unquote(got) == wanted) is fine


@pytest.mark.parametrize(
    "link,start",
    [
        ("https://bc01.office.lan:7048/bc230/api/v2.0/companies", f"{bc_scrub.HOST}/bc230/"),
        ("https://bc01.office.lan:7048/Live/api/v2.0/companies", f"{bc_scrub.HOST}/OTHER/"),
        ("https://erp.acme.example/BC230/api/v2.0/companies", f"{bc_scrub.OTHER_HOST}/BC230/"),
        ("http://bc01.office.lan:7048/BC230/api/v2.0/companies", f"{bc_scrub.OTHER_HOST}/BC230/"),
        (
            "https://bc01.office.lan:7048/gw/BC230/api/v2.0/companies",
            f"{bc_scrub.HOST}/extra/BC230/",
        ),
    ],
)
def test_the_scrubbed_next_link_keeps_the_host_and_the_case_of_the_instance(link, start):
    assert _scrubber().link(link).startswith(start)


def test_the_link_facts_name_what_a_real_link_does():
    settings = Settings(
        bc_url="https://10.0.0.5:7048", bc_instance="BC230", bc_tls="verify"
    ).validate()
    facts = record_bc.link_facts(
        "https://bc01:7048/bc230/ODataV4/Company('Müller / Q %FF')/X?$skiptoken=1", settings
    )
    assert facts["host_same"] is False and facts["port_same"] is True
    assert facts["instance"] == "case differs"
    assert facts["raw_space"] and facts["raw_non_ascii"] and facts["raw_slash"]
    assert facts["escapes_not_utf8"] is True


# -- $metadata -------------------------------------------------------------------

_EDMX = """<?xml version="1.0" encoding="utf-8"?>
<edmx:Edmx xmlns:edmx="http://docs.oasis-open.org/odata/ns/edmx" Version="4.0">
 <edmx:DataServices>
  <Schema xmlns="http://docs.oasis-open.org/odata/ns/edm" Namespace="NAV">
   <EntityType Name="{type}"><Property Name="{field}" Type="Edm.String"/></EntityType>
   <EntityContainer Name="NAV">
    <EntitySet Name="{name}" EntityType="NAV.{type}"/>
   </EntityContainer>
  </Schema>
 </edmx:DataServices>
</edmx:Edmx>"""


async def test_the_metadata_keeps_no_web_service_of_the_customer(monkeypatch):
    documents = {
        "api": _EDMX.format(type="companyInformation", field="currencyCode",
                            name="companyInformation"),
        "odata": _EDMX.format(type="X", field="Customer_No", name="CustomerLedgerEntries")
        .replace(
            "<EntityContainer Name=\"NAV\">",
            "<EntityContainer Name=\"NAV\">"
            "<EntitySet Name=\"Acme_Payroll\" EntityType=\"NAV.X\"/>",
        ),
    }

    async def fetch(client, path):
        which = "api" if "/api/v2.0/" in path else "odata"
        return "ok", record_bc.read_metadata(documents[which].encode())

    monkeypatch.setattr(record_bc, "_metadata", fetch)
    facts = await record_bc.metadata_facts(None, "BC230")
    assert "Acme" not in json.dumps(facts)
    assert facts["api_sets_with_currencyCode"] == ["companyInformation"]
    ledger = facts["odata_services"]["CustomerLedgerEntries"]
    assert ledger["published"] and ledger["fields_found"] == ["Customer_No"]
    assert "Posting_Date" in ledger["fields_missing"]
    assert facts["odata_services"]["VendorLedgerEntries"]["published"] is False


# -- the files in the repository -------------------------------------------------


@pytest.mark.parametrize(
    "link",
    [
        "/BC230/ODataV4/Company('Acme')/CustomerLedgerEntries",
        "/BC230/ODataV4/Company%28Name%3D%27Acme%27%29",
        "/Acme/api/v2.0/companies",
        "/BC230/api/v2.0/companies?$filter=number%20eq%20%27C1%27",
        "/BC230/api/v2.0/companies?$skiptoken=Acme",
    ],
)
def test_the_check_fails_on_a_link_with_a_real_part(link):
    assert bc_scrub.check({"request": link})


def test_a_link_of_a_form_that_the_scrub_does_not_know_keeps_no_text():
    link = "https://bc01.office.lan:7048/BC230/ODataV4/Company%28Name%3D%27Acme%27%29"
    out = _scrubber().link(link)
    assert "Acme" not in out and out.endswith("/ODataV4/SCRUBBED")
    assert bc_scrub.check({"request": out}) == []


@pytest.mark.parametrize(
    "link",
    [
        "https://erp.acme.example/odata/Company('Acme Pharma')/CustomerLedgerEntries?$skiptoken='1'",
        "https://erp.acme.example",
        "Company('Acme Pharma')/CustomerLedgerEntries?$skiptoken=1&Acme_Pharma=2",
        "/gateway/acme?$skiptoken=1",
    ],
)
def test_a_link_that_a_public_base_url_rewrote_still_writes(link):
    out = _scrubber().link(link, company="Acme Pharma")
    assert "acme" not in out.lower()
    assert bc_scrub.check({"request": "/BC230/api/v2.0/companies", "body": {"@odata.nextLink": out}}) == []


@pytest.mark.parametrize(
    "url,user,company",
    [
        ("http://bc:7048", USER, TRADING),
        ("http://bc230:7048", USER, TRADING),
        ("http://basic:7048", "sales", "Sales"),
    ],
)
def test_a_short_host_user_or_company_name_does_not_stop_the_write(url, user, company):
    o = record_bc.Options(
        url=url, instance=INSTANCE, user=user, secret=KEY, companies=(company,),
        from_date="2026-04-01", to_date="2026-06-30", tls="plain",
    )
    document = {
        "auth": "basic",
        "request": "/BC230/api/v2.0/companies(00000000-0000-4000-9000-000000000001)/salesOrders",
        "body": {"@odata.nextLink": f"{bc_scrub.HOST}/BC230/api/v2.0/companies", "value": []},
    }
    assert record_bc.problems(o, {"x.json": document}, {"calls": [{"tool": "bc_sales_documents"}]}) == []
    leaked = {"x.json": {"note": f"at {url.split('//')[1].split(':')[0]} as {user}"}}
    assert record_bc.problems(o, leaked, {})


@pytest.mark.parametrize(
    "first,last",
    [("01-04-2026", "2026-06-30"), ("2026-01-01", "2026-06-30"), ("2026-06-30", "2026-04-01")],
)
async def test_a_wrong_date_stops_the_run_before_any_read(fake, first, last):
    o = record_bc.Options(
        url=fake.url, instance=INSTANCE, user=USER, secret=KEY, companies=(TRADING,),
        from_date=first, to_date=last, tls="plain",
    )
    with pytest.raises(record_bc.RecordError):
        await record_bc.record(o, say=lambda line: None)
    assert not fake.seen


async def test_an_empty_recording_fails_the_recorded_suite(fake, tmp_path):
    o = record_bc.Options(
        url=fake.url, instance=INSTANCE, user=USER, secret=KEY, companies=(TRADING,),
        from_date="2026-04-01", to_date="2026-06-30", tls="plain", customer="NO-SUCH",
    )
    documents, facts, _ = await record_bc.record(o, say=lambda line: None)
    record_bc.write(tmp_path, o.label, documents, facts)
    results = await assert_each_tool_answers_its_shape(tmp_path, o.label)
    with pytest.raises(AssertionError, match="bc_customer_ledger"):
        assert_the_recording_holds_rows(results)


async def test_a_busy_answer_that_a_retry_replaced_is_not_recorded(fake, tmp_path):
    fake.forced.append((503, {"Retry-After": "0"}))
    o = record_bc.Options(
        url=fake.url, instance=INSTANCE, user=USER, secret=KEY, companies=(TRADING,),
        from_date="2026-04-01", to_date="2026-06-30", tls="plain",
    )
    documents, facts, _ = await record_bc.record(o, say=lambda line: None)
    assert 503 not in {d["status"] for d in documents.values()}
    record_bc.write(tmp_path, o.label, documents, facts)
    await assert_each_tool_answers_its_shape(tmp_path, o.label)


@pytest.mark.parametrize(
    "value", ["\u221272 893,84", "CHF 1,234.00", "1,234.00 Kr.", "12 345,00-"]
)
def test_an_amount_form_stays(value):
    out = _scrubber().row({"balanceAtDateDebit": value})["balanceAtDateDebit"]
    assert re.sub(r"\d", "0", out) == re.sub(r"\d", "0", value).replace("Kr.", "aa.")
    assert out != value
    assert bc_scrub.check({"body": {"value": [{"balanceAtDateDebit": out}]}}) == []


def test_a_link_that_is_encoded_twice_keeps_no_letter():
    link = "/BC230/ODataV4/Company('Acme%2527s%2541%2563%256D%2565%25D0%259F')/CustomerLedgerEntries"
    out = _scrubber().link(link, company="x")
    for hex_of_a_letter in ("2563", "256D", "2565", "25D0", "259F"):
        assert hex_of_a_letter not in out
    assert "%2527" in out


def test_an_error_that_is_text_keeps_no_text():
    body = _scrubber().body({"error": "Acme is closed"}, company_row=False, company=None)
    assert body == {"error": {"code": "SCRUBBED"}}


def test_a_field_that_the_read_did_not_ask_for_is_dropped():
    body = {"value": [{"number": "1", "Acme_Pharma_Rate": 2, "@odata.etag": "x"}]}
    record_bc._only_asked(body, "/x?$select=number", False)
    assert body["value"] == [{"number": "1", "@odata.etag": "x"}]


def test_each_committed_recording_passes_the_scrub_check():
    """A file that a person adds or edits by hand must pass the same check."""
    if not RECORDED.is_dir():
        pytest.fail("fixtures/bc/recorded/ is missing")
    bad = []
    for path in sorted(RECORDED.iterdir()):
        if path.name == "README.md":
            continue
        if not re.fullmatch(r"RECORDED_SCRUBBED_[a-z0-9-]+_(\d{3}_\w+|facts)\.json", path.name):
            bad.append(f"{path.name}: not a name that the recorder writes")
            continue
        document = json.loads(path.read_text(encoding="utf-8"))
        bad += [f"{path.name}: {p}" for p in bc_scrub.check(document)]
    assert not bad, bad
