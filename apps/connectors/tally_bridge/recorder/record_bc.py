#!/usr/bin/env python3
"""Records the answers of Business Central on-premises (BC-OP-5, §3.8.15.8).

A person runs it once, on a machine that reaches a BC server: a BC container,
or a BC test server. It runs the BC read tools of this program and keeps each
request that they send, so a recording holds exactly what the product reads.
It sends GET only.

It writes **scrubbed** files only (``bc_scrub.py``). No raw answer, key or
header goes to disk. When the scrub check fails, it writes nothing.

The console shows real values, such as the balances that the person compares
with the BC screen. Do not paste the console into a task or a chat.

The run steps are in ``fixtures/bc/recorded/README.md``.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import getpass
import json
import logging
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bc_scrub  # noqa: E402
from mcp import types  # noqa: E402
from tally_bridge.bc.credentials import BcCredential  # noqa: E402
from tally_bridge.bc.reader import BcClient  # noqa: E402
from tally_bridge.bc.reader.client import RETRY_STATUSES  # noqa: E402
from tally_bridge.bc.reader.tls import context_for  # noqa: E402
from tally_bridge.bc.tools import build_bc_server  # noqa: E402
from tally_bridge.bc.tools import server as bc_server  # noqa: E402
from tally_bridge.settings import Settings, SettingsError, normal_pin  # noqa: E402
from tally_bridge.tools.base import CALL_CODE  # noqa: E402

RECORDED = HERE.parent / "fixtures" / "bc" / "recorded"
PREFIX = "RECORDED_SCRUBBED_"
SECRET_ENV = "BC_RECORD_SECRET"
_LABEL = re.compile(r"[a-z0-9-]{1,20}")
_COMPANIES_PATH = re.compile(r"/(api/v2\.0/companies|ODataV4/Company)$", re.I)
_ODATA_NAME = re.compile(r"/ODataV4/Company\('(.*)'\)/", re.I | re.S)
_API_ID = re.compile(r"/companies\(([0-9a-fA-F-]{36})\)/", re.I)

#: The fields that the two ledger tools need from pages 25 and 29.
LEDGER_FIELDS = tuple(bc_server._LEDGER_SELECT.split(","))
LEDGER_PARTY = {bc_server.CUSTOMER_LEDGER: "Customer_No", bc_server.VENDOR_LEDGER: "Vendor_No"}


class RecordError(Exception):
    """The run stops, and it writes nothing."""


@dataclass
class Exchange:
    """One request that BC answered, as it was on the wire. In memory only."""

    target: str  # the raw path and query that went out
    status: int
    content: bytes
    variant: str = ""
    call: int = 0  # the index of the tool call that sent it


class Capture(httpx.AsyncBaseTransport):
    """Sends each request through a real transport and keeps the answer.

    The reader opens one client for each call and closes it, so this builds a
    new inner transport after each close. *page_size* replaces the page size
    that the reader asks for, so a small company still gives a ``nextLink``.
    The list of companies keeps the page size of the reader."""

    def __init__(
        self, inner: Callable[[], httpx.AsyncBaseTransport], page_size: int | None = None
    ) -> None:
        self._make = inner
        self._inner: httpx.AsyncBaseTransport | None = None
        self.page_size = page_size
        self.variant = ""
        self.call = 0
        self.kept: list[Exchange] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.method != "GET":
            raise RecordError("The recorder sends GET only.")
        target = request.url.raw_path.decode("latin-1")
        if self.page_size and not _COMPANIES_PATH.search(target.split("?", 1)[0]):
            request.headers["Prefer"] = f"odata.maxpagesize={self.page_size}"
        if self._inner is None:
            self._inner = self._make()
        raw = await self._inner.handle_async_request(request)
        try:
            content = await raw.aread()
        finally:
            await raw.aclose()
        # A 401 with a Negotiate challenge is one step of the sign-in, not an answer.
        challenge = raw.headers.get("www-authenticate", "")
        if not (raw.status_code == 401 and challenge.lower().startswith(("negotiate", "ntlm"))):
            self.kept.append(Exchange(target, raw.status_code, content, self.variant, self.call))
        headers = [
            (k, v)
            for k, v in raw.headers.multi_items()
            if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")
        ]
        return httpx.Response(raw.status_code, headers=headers, content=content)

    async def aclose(self) -> None:
        if self._inner is not None:
            inner, self._inner = self._inner, None
            await inner.aclose()


@dataclass(frozen=True)
class Options:
    url: str
    instance: str
    user: str
    secret: str
    companies: tuple[str, ...]
    from_date: str
    to_date: str
    auth: str = "basic"
    tls: str = "verify"
    pin: str = ""
    customer: str = ""
    vendor: str = ""
    account: str = ""
    label: str = "basic"
    page_size: int = 2


def settings_of(o: Options) -> Settings:
    """The settings of the program, so each rule of the URL and TLS holds here."""
    return Settings(
        kind="business-central",
        bc_enabled=True,
        bc_url=o.url.rstrip("/"),
        bc_instance=o.instance,
        bc_auth=o.auth,
        bc_tls=o.tls,
        bc_cert_sha256=normal_pin(o.pin) if o.pin else "",
        allowed_companies=o.companies,
        calls_per_minute=600,
        log_dir="",
    ).validate()


def _transport(settings: Settings) -> Callable[[], httpx.AsyncBaseTransport]:
    def make() -> httpx.AsyncBaseTransport:
        https = settings.bc_url.lower().startswith("https://")
        return httpx.AsyncHTTPTransport(
            verify=context_for(settings.bc_tls, settings.bc_cert_sha256) if https else True,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
            trust_env=False,
        )

    return make


async def _call(server: Any, tool: str, args: dict[str, Any]) -> tuple[str, dict[str, Any] | str]:
    request = types.CallToolRequest(
        method="tools/call", params=types.CallToolRequestParams(name=tool, arguments=args)
    )
    CALL_CODE.set("error")
    result = (await server._mcp_server.request_handlers[types.CallToolRequest](request)).root
    text = result.content[0].text
    if result.isError:
        return CALL_CODE.get(), text
    return "ok", json.loads(text)


@dataclass
class Run:
    """What one run learned. ``answers`` hold real values and stay in memory."""

    calls: list[dict[str, Any]]
    answers: dict[str, Any]
    mode: str = ""
    version: str = ""


async def _tools(o: Options, server: Any, capture: Capture, say: Callable[[str], None]) -> Run:
    run = Run(calls=[], answers={})

    async def one(tool: str, args: dict[str, Any], key: str = "") -> dict[str, Any] | None:
        capture.call = len(run.calls)
        code, answer = await _call(server, tool, args)
        rows = answer.get("count") if isinstance(answer, dict) else None
        company = args.get("company", "")
        say(f"  {tool:22} {company[:30]:30} {code}" + (f", {rows} rows" if code == "ok" else ""))
        if code != "ok":
            say(f"      {answer}")
        run.calls.append(
            {
                "tool": tool,
                "args": dict(args),
                "code": code,
                "count": rows,
                "variant": capture.variant,
            }
        )
        if key and isinstance(answer, dict):
            run.answers[key] = answer
        return answer if isinstance(answer, dict) else None

    first = await one("bc_companies", {})
    if first is None:
        raise RecordError("The list of companies failed, so nothing is recorded.")
    run.mode, run.version = str(first.get("mode") or ""), str(first.get("bc_version") or "")
    missing = [r["name"] for r in first["rows"] if not r["open"]]
    if missing:
        raise RecordError(f"Business Central has no company {missing}. Check --company.")

    dates = {"from_date": o.from_date, "to_date": o.to_date}
    for n, company in enumerate(o.companies):
        at = {"company": company}
        customers = await one("bc_customers", {**at, "limit": 3})
        customer = o.customer or _first_number(customers)
        vendors = await one("bc_vendors", {**at, "limit": 3}) if n == 0 else None
        vendor = o.vendor or _first_number(vendors)
        if customer:
            await one("bc_customer_ledger", {**at, "customer": customer, **dates})
        else:
            # The ledger of the OData page is the path with the company name in it.
            say("      no customer number: give --customer to record the ledger of this company")
        if n:
            continue
        items = await one("bc_items", {**at, "limit": 3})
        # A query sends two filters. Business Central must accept each one.
        for tool, found in (("bc_customers", customers), ("bc_vendors", vendors), ("bc_items", items)):
            number = _first_number(found)
            if number:
                await one(tool, {**at, "query": number, "limit": 3})
        await _entries(one, capture, at, dates)
        if vendor:
            await one("bc_vendor_ledger", {**at, "vendor": vendor, **dates})
        for kind in ("order", "invoice", "credit_memo"):
            for tool, side in (("bc_sales_documents", "sales"), ("bc_vendor_documents", "purchase")):
                await _documents(one, tool, side, kind, at, dates)
        await _totals(one, capture, at, o, customer)
        balance = {**at, "date": o.to_date}
        if o.account:
            balance["account"] = o.account
        await one("bc_balance_at_date", balance, key="le")
        # The same read with ``eq``, to compare with the BC screen (§3.8.15.5).
        held = bc_server.BALANCE_DATE_OPERATOR
        bc_server.BALANCE_DATE_OPERATOR, capture.variant = "eq", "eq"
        try:
            await one("bc_balance_at_date", balance, key="eq")
        finally:
            bc_server.BALANCE_DATE_OPERATOR, capture.variant = held, ""
    return run


async def _documents(
    one: Any, tool: str, side: str, kind: str, at: dict[str, Any], dates: dict[str, str]
) -> None:
    """A list, then one document by its number, the cursor, and the lines.
    They prove ``$orderby``, ``gt`` on a number and the path of the lines."""
    number = _first_number(await one(tool, {**at, "type": kind, **dates}))
    if number:
        await one(tool, {**at, "type": kind, "number": number})
        await one(tool, {**at, "type": kind, **dates, "after": number})
        await one("bc_document_lines", {**at, "type": f"{side}_{kind}", "number": number})


async def _entries(
    one: Any, capture: Capture, at: dict[str, Any], dates: dict[str, str]
) -> None:
    """The G/L entries: a range, a list of accounts, one document, the cursor
    and the totals of the accounts."""
    rows = (await one("bc_gl_entries", {**at, **dates}) or {}).get("rows", [])
    accounts = list(dict.fromkeys(r["account"] for r in rows if r["account"]))[:2]
    if not accounts:
        return
    await one("bc_gl_entries", {**at, **dates, "accounts": accounts})
    if rows[0]["document_no"]:
        await one("bc_gl_entries", {**at, "document_no": rows[0]["document_no"]})
    if isinstance(rows[0]["entry"], int):
        await one("bc_gl_entries", {**at, **dates, "after": rows[0]["entry"]})
    # One day only: a total reads every row, and each page is one file.
    day = {"from_date": rows[0]["date"], "to_date": rows[0]["date"]}
    held, capture.page_size = capture.page_size, None
    try:
        await one("bc_totals", {**at, "type": "gl", **day, "accounts": accounts})
    finally:
        capture.page_size = held


async def _totals(
    one: Any, capture: Capture, at: dict[str, Any], o: Options, customer: str
) -> None:
    """The totals of the last day of the range, with the page size of the
    program: a scan with 2 rows a page writes too many files."""
    held, capture.page_size = capture.page_size, None
    day = {"from_date": o.to_date, "to_date": o.to_date}
    try:
        for kind in ("sales_order", "sales_invoice", "purchase_invoice"):
            await one("bc_totals", {**at, "type": kind, **day})
        if customer:
            await one("bc_totals", {**at, "type": "sales_invoice", **day, "party": customer})
    finally:
        capture.page_size = held


def _first_number(answer: dict[str, Any] | None) -> str:
    for row in (answer or {}).get("rows", []):
        if row.get("number"):
            return str(row["number"])
    return ""


# -- $metadata ------------------------------------------------------------------


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def read_metadata(content: bytes) -> dict[str, list[str]]:
    """Each entity set of a ``$metadata`` document, with its property names."""
    root = ET.fromstring(content)
    types_: dict[str, list[str]] = {}
    for node in root.iter():
        if _local(node.tag) == "EntityType":
            types_[node.get("Name", "")] = [
                p.get("Name", "") for p in node if _local(p.tag) == "Property"
            ]
    return {
        node.get("Name", ""): types_.get(node.get("EntityType", "").rsplit(".", 1)[-1], [])
        for node in root.iter()
        if _local(node.tag) == "EntitySet"
    }


async def _metadata(client: BcClient, path: str) -> tuple[str, dict[str, list[str]]]:
    url = client._settings.bc_url.rstrip("/") + path
    # The client of the reader, so the sign-in and the TLS choice are the same.
    async with client._client() as http:
        try:
            answer = await http.get(url, headers={"Accept": "application/xml"})
        except httpx.HTTPError as exc:
            return type(exc).__name__, {}
    if answer.status_code != 200:
        return f"HTTP {answer.status_code}", {}
    try:
        return "ok", read_metadata(answer.content)
    except ET.ParseError:
        return "not XML", {}


async def metadata_facts(client: BcClient, instance: str) -> dict[str, Any]:
    """The facts of §3.8.15.8 that come from ``$metadata``. No XML is kept.

    The API v2.0 sets are those of Microsoft, so their names stay. The OData V4
    document names each web service of the customer, so only the two ledger
    services and their known fields stay."""
    api_status, api = await _metadata(client, f"/{instance}/api/v2.0/$metadata")
    odata_status, odata = await _metadata(client, f"/{instance}/ODataV4/$metadata")
    names = sorted(n for n in api if re.fullmatch(r"[A-Za-z]{1,60}", n))
    services = {}
    for service, party in LEDGER_PARTY.items():
        fields = set(odata.get(service, []))
        wanted = [*LEDGER_FIELDS, party]
        services[service] = {
            "published": service in odata,
            "fields_found": [f for f in wanted if f in fields],
            "fields_missing": [f for f in wanted if f not in fields],
        }
    return {
        "api": api_status,
        "api_entity_sets": names,
        "api_sets_with_currencyCode": sorted(n for n in names if "currencyCode" in api[n]),
        "odata": odata_status,
        "odata_services": services,
    }


# -- the facts of a nextLink ----------------------------------------------------


def link_facts(link: str, settings: Settings) -> dict[str, Any]:
    """What a real ``nextLink`` looks like. Only yes and no, never the link."""
    here = urlsplit(settings.bc_url)
    place = link.split("?", 1)[0]
    there = urlsplit(place)
    root = re.search(r"/(api/v2\.0|ODataV4)/", place, re.I)
    head = urlsplit(place[: root.start()]).path.split("/") if root else []
    instance = head[-1] if head else ""
    wanted = settings.bc_instance
    m = re.search(r"Company(?:\(|%28)(?:'|%27)(.*)(?:'|%27)(?:\)|%29)", place, re.I | re.S)
    segment = m.group(1) if m else ""
    try:
        unquote(segment, errors="strict")
        bad_utf8 = False
    except UnicodeDecodeError:
        bad_utf8 = True
    return {
        "absolute": bool(there.netloc),
        "has_api_or_odata_root": bool(root),
        "scheme_same": not there.scheme or there.scheme == here.scheme,
        "host_same": not there.netloc or there.hostname == here.hostname,
        "port_same": not there.netloc or bc_scrub.port_of(there) == bc_scrub.port_of(here),
        "instance": "same"
        if instance == wanted
        else "case differs"
        if instance.casefold() == wanted.casefold()
        else "differs",
        "company_segment": bool(m),
        "raw_space": " " in segment,
        "raw_non_ascii": not segment.isascii(),
        "raw_slash": "/" in segment,
        "raw_backslash": "\\" in place,
        "escapes_not_utf8": bad_utf8,
    }


# -- from the run to the files --------------------------------------------------


def _json(content: bytes) -> Any:
    try:
        return json.loads(content, parse_float=Decimal)
    except ValueError:
        return None


#: The text inputs of a call that hold a value of the customer, with the field
#: of BC that holds the same value. So an input and its rows get one token.
_ARG_FIELDS = {
    "customer": "customer",
    "vendor": "vendor",
    "party": "party",
    "account": "accountNumber",
    "number": "number",
    "after": "number",
    "document_no": "documentNumber",
}


def _scrubbed_calls(run: Run, scrub: bc_scrub.Scrubber) -> list[dict[str, Any]]:
    calls = []
    for call in run.calls:
        args = dict(call["args"])
        if "company" in args:
            args["company"] = scrub.company(args["company"])
        for key, value in args.items():
            # Each text is a token, unless its input is known as plain. So a
            # new input of a tool never goes into the file as it is.
            if isinstance(value, str) and key != "company" and key not in bc_scrub.PLAIN_ARGS:
                args[key] = scrub.token(_ARG_FIELDS.get(key, key), value)
        if "accounts" in args:
            args["accounts"] = [scrub.token("accountNumber", a) for a in args["accounts"]]
        if isinstance(args.get("after"), int):
            args["after"] = 0  # an entry number is a number of the customer
        calls.append({k: call[k] for k in ("tool", "code", "count", "variant")} | {"args": args})
    return calls


#: The fields of a company row, in API v2.0 and in OData V4.
_COMPANY_FIELDS = frozenset(
    {"id", "name", "displayName", "systemVersion", "Id", "Name", "Display_Name"}
)


def _only_asked(body: Any, target: str, companies: bool) -> None:
    """Drop each field that the read did not ask for. A custom field of the
    customer can hold their name in its key."""
    if not isinstance(body, dict) or not isinstance(body.get("value"), list):
        return
    select = parse_qs(target.partition("?")[2]).get("$select")
    wanted = _COMPANY_FIELDS if companies else set(select[0].split(",")) if select else None
    if wanted is None:
        return
    body["value"] = [
        {k: v for k, v in row.items() if k in wanted or k.startswith("@")}
        for row in body["value"]
        if isinstance(row, dict)
    ]


def build(
    o: Options, settings: Settings, run: Run, kept: list[Exchange], metadata: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """The scrubbed documents by file name, and the facts document."""
    scrub = bc_scrub.Scrubber(
        url=settings.bc_url, instance=settings.bc_instance, services=tuple(LEDGER_PARTY)
    )
    names = [scrub.company(c) for c in o.companies]  # first, so the numbers are fixed
    ids: dict[str, str] = {}
    for x in kept:
        body = _json(x.content)
        if _COMPANIES_PATH.search(x.target.split("?", 1)[0]) and isinstance(body, dict):
            for row in body.get("value") or []:
                found = str(row.get("name") or row.get("Name") or "")
                ids[str(row.get("id") or row.get("Id") or "").lower()] = found

    documents: dict[str, dict[str, Any]] = {}
    links: list[dict[str, Any]] = []
    currency: dict[str, Any] = {}
    seen: set[str] = set()
    answered = {(x.target, x.variant) for x in kept if x.status not in RETRY_STATUSES}
    for x in kept:
        if x.status in RETRY_STATUSES and (x.target, x.variant) in answered:
            continue  # the reader tried again, and got an answer
        path = x.target.split("?", 1)[0]
        companies = bool(_COMPANIES_PATH.search(path))
        by_name = _ODATA_NAME.search(path)
        by_id = _API_ID.search(path)
        company = None
        if by_name:
            company = unquote(by_name.group(1)).replace("''", "'")
        elif by_id:
            company = ids.get(by_id.group(1).lower())
        body = _json(x.content)
        if companies and isinstance(body, dict) and isinstance(body.get("value"), list):
            # A company that the person did not name is not recorded at all.
            body["value"] = [
                r for r in body["value"] if (r.get("name") or r.get("Name")) in o.companies
            ]
        _only_asked(body, x.target, companies)
        if path.lower().endswith("/companyinformation") and isinstance(body, dict):
            rows = body.get("value") or []
            if rows:
                currency = {
                    "has_currencyCode": "currencyCode" in rows[0],
                    "blank": not str(rows[0].get("currencyCode") or "").strip(),
                }
        request = scrub.link(x.target, company=company)
        document = {
            "recorder": 1,
            "label": o.label,
            "auth": o.auth,
            "variant": x.variant,
            "call": x.call,
            "companies": companies,
            "request": request,
            "status": x.status,
            "body": scrub.body(body, company_row=companies, company=company),
        }
        if isinstance(body, dict) and isinstance(body.get("@odata.nextLink"), str):
            fact = link_facts(body["@odata.nextLink"], settings)
            fact["after"] = request.split("?", 1)[0]
            links.append(fact)
        # The detect and ``bc_companies`` send the same read. Keep one copy. Two
        # calls, or the two reads of a query, can read one entity with two filters.
        # The scrub hides the filters, so the request as it was sent tells them apart.
        same = json.dumps([x.target, x.variant, x.status, None if companies else x.call])
        if same in seen:
            continue
        seen.add(same)
        slug = re.sub(r"[^A-Za-z0-9]+", "_", path.rsplit("/", 1)[-1]).strip("_")[:30] or "root"
        name = f"{PREFIX}{o.label}_{len(documents) + 1:03d}_{slug}.json"
        documents[name] = document

    version = run.version
    if not bc_scrub.VERSION.fullmatch(version):
        # Its form only: a for a letter, 0 for a digit.
        version = re.sub(r"[^\W\d_]", "a", re.sub(r"\d", "0", version))[:60]
    facts = {
        "recorder": 1,
        "label": o.label,
        "auth": o.auth,
        "tls": o.tls,
        "mode": run.mode,
        "systemVersion": version,
        "page_size": o.page_size,
        "companies": names,
        "calls": _scrubbed_calls(run, scrub),
        "next_links": links,
        "companyInformation": currency,
        "metadata": metadata,
        "balance_operator_matches": "not checked",
    }
    return documents, facts


def secret_texts(o: Options) -> tuple[str, ...]:
    return (o.secret, base64.b64encode(f"{o.user}:{o.secret}".encode()).decode())


def forbidden_texts(o: Options) -> tuple[str, ...]:
    """The user, the host and the company names."""
    host = urlsplit(o.url).hostname or ""
    texts = [t for t in (o.user, o.user.rsplit("\\", 1)[-1], *o.companies) if len(t) >= 4]
    if host not in ("127.0.0.1", "localhost", "::1"):
        texts.append(host)
    return tuple(t for t in texts if t)


def problems(
    o: Options, documents: dict[str, dict[str, Any]], facts: dict[str, Any]
) -> list[str]:
    forbidden, keys = forbidden_texts(o), secret_texts(o)
    out = []
    for name, document in [*documents.items(), (f"{PREFIX}{o.label}_facts.json", facts)]:
        out += [f"{name}: {p}" for p in bc_scrub.check(document, forbidden, keys)]
    return out


def existing(out: Path, label: str) -> list[Path]:
    pattern = re.compile(re.escape(f"{PREFIX}{label}_") + r"(\d{3}_\w+|facts)\.json")
    return sorted(p for p in out.glob(f"{PREFIX}*.json") if pattern.fullmatch(p.name))


def write(out: Path, label: str, documents: dict[str, Any], facts: dict[str, Any]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for old in existing(out, label):
        old.unlink()
    for name, document in [*documents.items(), (f"{PREFIX}{label}_facts.json", facts)]:
        text = json.dumps(document, indent=1, ensure_ascii=False) + "\n"
        (out / name).write_text(text, encoding="utf-8", newline="\n")


def _check_dates(o: Options, days: int) -> None:
    """A wrong date gives a refusal of each ledger tool, and an empty recording."""
    try:
        first, last = date.fromisoformat(o.from_date), date.fromisoformat(o.to_date)
    except ValueError:
        raise RecordError("Write --from and --to as YYYY-MM-DD.") from None
    if not 0 <= (last - first).days < days:
        raise RecordError(f"--from to --to is {days} days at most, and --from comes first.")


async def record(
    o: Options, *, say: Callable[[str], None] = print
) -> tuple[dict[str, dict[str, Any]], dict[str, Any], Run]:
    """Run the tools against BC and give back the scrubbed documents. It
    writes nothing and it asks nothing."""
    if not _LABEL.fullmatch(o.label):
        raise RecordError("--label is 1 to 20 lower-case letters, digits and -.")
    if not o.companies:
        raise RecordError("Name one company or more with --company.")
    settings = settings_of(o)
    _check_dates(o, settings.max_range_days)
    capture = Capture(_transport(settings), o.page_size or None)
    client = BcClient(settings, BcCredential(o.user, o.secret), transport=capture)
    run = await _tools(o, build_bc_server(client, settings), capture, say)
    if run.mode == "api" and any(c["code"] == "refused" for c in run.calls):
        raise RecordError("A tool refused an input (see above). Correct it and run again.")
    kept = list(capture.kept)
    say("  reading $metadata")
    metadata = await metadata_facts(client, settings.bc_instance)
    documents, facts = build(o, settings, run, kept, metadata)
    return documents, facts, run


def _show_balances(run: Run, say: Callable[[str], None]) -> None:
    say("\nBalances for the date. These are REAL values. Do not paste them anywhere.")
    for operator in ("le", "eq"):
        rows = run.answers.get(operator, {}).get("rows", [])
        say(f"  with {operator}: {len(rows)} rows")
        for row in rows[:10]:
            say(
                f"    {row.get('account')}  {row.get('name')}  "
                f"debit {row.get('balance_debit')}  credit {row.get('balance_credit')}"
            )


def _summary(facts: dict[str, Any], say: Callable[[str], None]) -> None:
    links = facts["next_links"]
    say(f"\nMode: {facts['mode']}. Version: {facts['systemVersion'] or 'not read'}.")
    say(f"nextLink seen {len(links)} times.")
    if not any(link["company_segment"] for link in links):
        say("NOT YET SEEN: a nextLink with a company name in its path.")
        say("  Give --customer a customer with 3 or more ledger entries in the date range.")
    rows: dict[str, int] = {}
    for call in facts["calls"]:
        if call["code"] == "ok":
            rows[call["tool"]] = rows.get(call["tool"], 0) + (call["count"] or 0)
    for tool in sorted(t for t, n in rows.items() if not n):
        say(f"NO ROWS from {tool}. Choose other inputs or dates, and run again.")
    refused = [c for c in facts["calls"] if c["code"] == "bc_unreadable"]
    if refused:
        say(f"THE READER REFUSED {len(refused)} answers. Keep the files. They show a bug.")


def _args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Record scrubbed answers of Business Central.")
    p.add_argument("--url", required=True, help="such as https://bc01.office.lan:7048")
    p.add_argument("--instance", required=True, help="the server instance, such as BC230")
    p.add_argument("--auth", choices=("basic", "windows"), default="basic")
    p.add_argument("--tls", choices=("verify", "pin", "plain"), default="verify")
    p.add_argument("--cert-sha256", default="", help="the pin, for --tls pin")
    p.add_argument("--user", required=True, help="the BC user, or DOMAIN\\user")
    p.add_argument(
        "--company", action="append", required=True,
        help="a company name. Repeat it. The first one gets every tool.",
    )
    p.add_argument("--from", dest="from_date", required=True, help="YYYY-MM-DD")
    p.add_argument("--to", dest="to_date", required=True, help="YYYY-MM-DD, 92 days at most")
    p.add_argument("--customer", default="", help="a customer number with ledger entries")
    p.add_argument("--vendor", default="", help="a vendor number with ledger entries")
    p.add_argument("--account", default="", help="a G/L account number for the balance")
    p.add_argument("--label", default="", help="the name of this run. Default: the sign-in mode")
    p.add_argument("--page-size", type=int, default=2, help="small, so BC sends a nextLink")
    p.add_argument("--balance-matches", choices=("le", "eq", "both", "neither"), default="")
    p.add_argument("--out", default=str(RECORDED))
    p.add_argument("--replace", action="store_true", help="replace the files of this label")
    return p.parse_args(argv)


def main(argv: list[str] | None = None, *, say: Callable[[str], None] = print) -> int:
    args = _args(argv)
    for stream in (sys.stdout, sys.stderr):
        # A Windows console cannot print every company name.
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace")
    # The key never comes as an argument: an argument stays in the shell history.
    secret = os.environ.get(SECRET_ENV) or getpass.getpass("Web service access key or password: ")
    o = Options(
        url=args.url, instance=args.instance, user=args.user, secret=secret,
        companies=tuple(args.company), from_date=args.from_date, to_date=args.to_date,
        auth=args.auth, tls=args.tls, pin=args.cert_sha256, customer=args.customer,
        vendor=args.vendor, account=args.account, label=args.label or args.auth,
        page_size=args.page_size,
    )
    out = Path(args.out)
    if _LABEL.fullmatch(o.label) and existing(out, o.label) and not args.replace:
        say(f"Files of the label '{o.label}' are in {out}. Use --replace or a new --label.")
        return 2
    # The request log of httpx holds filters with real numbers. Keep it off.
    logging.disable(logging.INFO)
    try:
        documents, facts, run = asyncio.run(record(o, say=say))
    except (RecordError, SettingsError) as exc:
        say(str(exc))
        return 1
    finally:
        logging.disable(logging.NOTSET)
    answer = args.balance_matches
    if run.answers:
        _show_balances(run, say)
        if not answer and sys.stdin.isatty():
            typed = input("Which one matches the BC screen? le, eq, both, neither or Enter: ")
            answer = typed.strip().lower()
    if answer in ("le", "eq", "both", "neither"):
        facts["balance_operator_matches"] = answer
    found = problems(o, documents, facts)
    if found:
        say("\nThe scrub check FAILED. Nothing is written. Send these lines, not the answers:")
        for line in found[:40]:
            say(f"  {line}")
        return 2
    write(out, o.label, documents, facts)
    _summary(facts, say)
    say(f"\nWrote {len(documents) + 1} files to {out}. Read each one before you commit it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
