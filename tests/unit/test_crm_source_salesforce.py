"""The Salesforce mirror adapter (WS-MIR MIR-1a, SA1 to SA5 and SA7 to SA10,
and MIR-12a, MS3 and MS4).

Spec: ``project-docs/specs/crm_connectors.md`` §4.1 to §4.5 and §7.1.

The org is a double: :class:`Org` answers the global describe, the describe
of each object, ``query`` and ``queryAll``. It reads each SOQL text with a
small parser of the forms that the adapter may send, so a query of another
form, a field that the object does not have, or a time with ``+0000`` gets
``400 MALFORMED_QUERY`` or ``INVALID_FIELD``, as a real org answers.

Every request passes the REAL ``outbound_guard.request_https`` over an
``httpx.MockTransport``. Only the DNS lookup is replaced. No test reaches a
network or holds a live credential.

| Row | Tests |
|---|---|
| SA1 | ``test_a_host_off_the_rule_sends_no_request``, ``test_a_redirect_is_refused_and_not_followed``, ``test_the_guard_refuses_http_and_another_port``, ``test_a_refresh_to_another_host_sends_nothing_more``, ``test_each_request_is_pinned_and_plain`` |
| SA2 | ``test_discovery_keeps_and_skips_each_object_with_a_code``, ``test_a_refused_object_is_skipped_and_the_run_goes_on``, ``test_a_skipped_object_costs_no_call``, ``test_a_cut_describe_skips_the_object``, ``test_an_object_with_no_keyset_is_skipped``, ``test_the_mirror_selects_no_file_body_compound_or_secret_field`` |
| SA3 | ``test_a_keyset_read_of_three_pages_returns_each_record_once``, ``test_a_read_resumes_from_a_stored_cursor``, ``test_a_chunked_answer_is_read_by_keyset``, ``test_task_and_event_read_archived_rows``, ``test_list_deleted_reads_the_recycle_bin``, ``test_a_wide_object_reads_in_field_groups``, ``test_a_page_that_fills_the_cap_asks_for_fewer_rows`` |
| SA4 | ``test_a_name_off_the_shape_never_reaches_a_query``, ``test_each_builder_refuses_a_value_off_its_shape``, ``test_an_entity_off_the_shape_sends_nothing``, ``test_a_cursor_off_its_shape_sends_no_query``, ``test_an_id_off_its_shape_sends_nothing``, ``test_each_time_literal_is_utc_with_z`` |
| SA5 | ``test_no_error_log_or_repr_holds_a_secret_or_a_value`` |
| SA7 | ``test_the_call_past_the_budget_is_not_sent``, ``test_less_than_20_percent_left_stops_before_the_next_call``, ``test_a_retry_counts_against_the_budget`` |
| SA8 | ``test_every_guard_call_of_the_adapter_is_a_get``, ``test_a_planted_post_is_found``, ``test_no_url_of_an_answer_is_followed`` |
| SA9 | ``test_a_401_refreshes_once_and_retries_once``, ``test_a_second_401_stops_with_session_invalid``, ``test_no_credential_stops_with_disconnected``, ``test_a_limit_code_stops_the_run_and_is_never_a_skip`` |
| SA10 | ``test_the_httpx_filter_redacts_each_query``, ``test_a_read_logs_no_field_name_and_no_id``, ``test_an_error_keeps_its_code_and_never_its_message`` |
| MS3 | ``test_a_custom_setting_custom_metadata_and_code_objects_are_skipped`` (MIR-12a) |
| MS4 | ``test_a_field_with_a_secret_name_is_never_selected_and_is_counted`` (MIR-12a) |

MIR-1c (§7.5) adds ``list_ids`` and the delete and the purge of the double:

| Row | Tests |
|---|---|
| SC6 | ``test_list_ids_walks_by_id_in_pages_of_2000``, ``test_list_ids_reads_task_through_query_all_with_is_deleted_false``, ``test_list_ids_refuses_a_cursor_off_its_shape``, ``test_list_ids_counts_each_call_against_the_budget`` |
| SC7 | ``test_the_double_deletes_to_the_feed_and_purges_from_everything`` |
"""

from __future__ import annotations

import ast
import json
import logging
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
import structlog
from gateway import outbound_guard as g
from gateway.crm_sources.base import (
    BudgetExhausted,
    NeedsReconnect,
    SourceCredential,
    SourceCursor,
    SourceError,
    SourceModuleUnavailable,
    UntrustedHost,
)
from gateway.crm_sources.salesforce import client as sf
from gateway.crm_sources.salesforce import objects as sf_objects
from gateway.crm_sources.salesforce import soql
from gateway.crm_sources.salesforce.client import (
    SalesforceObjectSkipped,
    SalesforceSource,
    SalesforceStop,
)

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "apps" / "services" / "gateway" / "gateway" / "crm_sources" / "salesforce"

HOST = "acme-dev-ed.develop.my.salesforce.com"
ORIGIN = f"https://{HOST}"
PUBLIC_IP = "93.184.216.34"
BASE = "/services/data/v62.0"
REAL_CLIENT = httpx.AsyncClient

SENTINEL_TOKEN = "00Dxx0000001gPF!AQ4AQSentinelAccessToken7731zz"
SENTINEL_SECRET = "SentinelClientSecret7731zz"
SENTINEL_VALUE = "SentinelRecordValue7731"
SENTINEL_FIELD = "Sentinel_Field_9931__c"
SENTINEL_ID = "001Sentinel0000AAA"

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
T1 = "2026-01-01T10:00:00.000+0000"
T2 = "2026-01-01T11:00:00.000+0000"
T3 = "2026-01-01T12:00:00.000+0000"


# ── The org double ──────────────────────────────────────────────────────────


def fdef(name: str, ftype: str = "string", *, filterable: bool = True,
         sortable: bool = True, **extra: Any) -> dict[str, Any]:
    return {"name": name, "type": ftype, "label": name, "filterable": filterable,
            "sortable": sortable, "nillable": True, "custom": name.endswith("__c"), **extra}


def std_fields(*, is_deleted: bool = True, keyset: str = "SystemModstamp") -> list[dict[str, Any]]:
    out = [fdef("Id", "id"), fdef("Name")]
    for t in ("SystemModstamp", "LastModifiedDate", "CreatedDate"):
        if t == keyset or keyset == "all":
            out.append(fdef(t, "datetime"))
    if is_deleted:
        out.append(fdef("IsDeleted", "boolean"))
    return out


def gentry(name: str, **over: Any) -> dict[str, Any]:
    base = {"name": name, "label": name, "queryable": True, "retrieveable": True,
            "deprecatedAndHidden": False, "custom": name.endswith("__c"),
            "customSetting": False,
            "urls": {"sobject": f"{BASE}/sobjects/{name}"}}
    base.update(over)
    return base


@dataclass
class SObject:
    fields: list[dict[str, Any]]
    rows: list[dict[str, Any]] = field(default_factory=list)

    def names(self) -> set[str]:
        return {str(f["name"]) for f in self.fields}


_SELECT = re.compile(
    r"SELECT (?P<fields>.+?) FROM (?P<obj>[A-Za-z][A-Za-z0-9_]*)"
    r"(?: WHERE (?P<where>.+?))?(?: ORDER BY (?P<order>.+?))?(?: LIMIT (?P<limit>\d+))?")
_TIME = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
_KEYSET = re.compile(rf"\((\w+) > ({_TIME}) OR \(\1 = \2 AND Id > '([A-Za-z0-9]{{15,18}})'\)\)")
_GE = re.compile(rf"(\w+) >= ({_TIME})")
_ID_GT = re.compile(r"Id > '([A-Za-z0-9]{15,18})'")
_ID_IN = re.compile(r"Id IN \(((?:'[A-Za-z0-9]{15,18}',?)+)\)")
_DELETED = re.compile(r"IsDeleted = (true|false)")


class _Chunks(httpx.AsyncByteStream):
    """A body that arrives in chunks of 16 KiB, as from a socket."""

    def __init__(self, body: bytes) -> None:
        self.body = body

    async def __aiter__(self) -> Any:
        for at in range(0, len(self.body), 16 * 1024):
            yield self.body[at:at + 16 * 1024]


def _split_and(where: str) -> list[str]:
    """Split on `` AND `` outside parentheses."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(where):
        ch = where[i]
        depth += ch == "("
        depth -= ch == ")"
        if depth == 0 and where.startswith(" AND ", i):
            parts.append(where[start:i])
            i += 5
            start = i
            continue
        i += 1
    parts.append(where[start:])
    return parts


def _t(value: str) -> datetime:
    parsed = soql.parse_time(value)
    assert parsed is not None, value
    return parsed


def _error(status: int, code: str, message: str = "") -> httpx.Response:
    return httpx.Response(status, json=[{"errorCode": code, "message": message or code}])


class Org:
    """A Salesforce org that answers the four reads of the adapter."""

    def __init__(self) -> None:
        self.objects: dict[str, SObject] = {}
        self.extra_global: list[dict[str, Any]] = []
        self.requests: list[httpx.Request] = []
        self.lookups: list[str] = []
        self.limit_info = "api-usage=10/15000"
        #: A hook that answers before the org: a list of responses or a callable.
        self.before: list[httpx.Response] = []
        self.hook: Callable[[httpx.Request], httpx.Response | None] | None = None
        #: The most rows of one answer. More rows give ``done: false``.
        self.batch: int | None = None
        #: Ids that an ``Id IN`` query does not return (a further group).
        self.hide_in_ids: set[str] = set()

    def add(self, name: str, fields: list[dict[str, Any]], rows: list[dict[str, Any]] = ()) -> SObject:  # type: ignore[assignment]
        obj = SObject(fields=list(fields), rows=[dict(r) for r in rows])
        self.objects[name] = obj
        return obj

    # The handler of the mock transport.
    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert request.url.host == PUBLIC_IP
        assert request.headers["host"] == HOST
        response = self._answer(request)
        headers = httpx.Headers(response.headers)
        headers["Sforce-Limit-Info"] = self.limit_info
        # A response built with a body is read already, and the guard reads
        # raw bytes. So the body goes again as a stream, as from a socket.
        return httpx.Response(response.status_code, headers=headers,
                              stream=_Chunks(response.content))

    def _answer(self, request: httpx.Request) -> httpx.Response:
        if self.before:
            return self.before.pop(0)
        if self.hook is not None:
            hooked = self.hook(request)
            if hooked is not None:
                return hooked
        if request.method != "GET":
            return _error(405, "METHOD_NOT_ALLOWED")
        path = request.url.path
        if path == f"{BASE}/sobjects":
            entries = [gentry(n) for n in self.objects] + self.extra_global
            return httpx.Response(200, json={"encoding": "UTF-8", "maxBatchSize": 200,
                                             "sobjects": entries})
        found = re.fullmatch(rf"{BASE}/sobjects/(\w+)/describe", path)
        if found:
            obj = self.objects.get(found.group(1))
            if obj is None:
                return _error(404, "NOT_FOUND")
            return httpx.Response(200, json={"name": found.group(1), "fields": obj.fields})
        if path in (f"{BASE}/query", f"{BASE}/queryAll"):
            return self._query(request.url.params.get("q", ""), path.endswith("queryAll"))
        return _error(404, "NOT_FOUND")

    def _query(self, text: str, all_rows: bool) -> httpx.Response:
        m = _SELECT.fullmatch(text)
        if m is None:
            return _error(400, "MALFORMED_QUERY")
        obj = self.objects.get(m.group("obj"))
        if obj is None:
            return _error(400, "INVALID_TYPE")
        names = obj.names()
        chosen = m.group("fields").split(",")
        count = chosen == ["COUNT()"]
        if not count and any(f not in names for f in chosen):
            return _error(400, "INVALID_FIELD")
        rows = [r for r in obj.rows if all_rows or not (r.get("IsDeleted") or r.get("_archived"))]
        for clause in _split_and(m.group("where")) if m.group("where") else []:
            keep = self._clause(clause, names)
            if keep is None:
                return _error(400, "MALFORMED_QUERY")
            rows = [r for r in rows if keep(r)]
        order = m.group("order")
        if order is not None:
            keys = [o.removesuffix(" ASC") for o in order.split(",")]
            if any(k not in names for k in keys):
                return _error(400, "INVALID_FIELD")
            rows.sort(key=lambda r: tuple(
                _t(r[k]) if k != "Id" else r["Id"] for k in keys))
        if m.group("limit"):
            rows = rows[: int(m.group("limit"))]
        if count:
            return httpx.Response(200, json={"totalSize": len(rows), "done": True, "records": []})
        done = True
        if self.batch is not None and len(rows) > self.batch:
            rows, done = rows[: self.batch], False
        records = [
            {"attributes": {"type": m.group("obj"),
                            "url": f"{BASE}/sobjects/{m.group('obj')}/{r['Id']}"},
             **{f: r.get(f) for f in chosen}}
            for r in rows]
        body: dict[str, Any] = {"totalSize": len(records), "done": done, "records": records}
        if not done:
            body["nextRecordsUrl"] = f"{BASE}/query/01gNEXT-{len(records)}"
        return httpx.Response(200, json=body)

    def _clause(self, clause: str, names: set[str]) -> Callable[[dict[str, Any]], bool] | None:
        if found := _DELETED.fullmatch(clause):
            if "IsDeleted" not in names:
                return None
            want = found.group(1) == "true"
            return lambda r: bool(r.get("IsDeleted")) == want
        if found := _KEYSET.fullmatch(clause):
            key, at, after = found.group(1), _t(found.group(2)), found.group(3)
            return lambda r: _t(r[key]) > at or (_t(r[key]) == at and r["Id"] > after)
        if found := _GE.fullmatch(clause):
            key, at = found.group(1), _t(found.group(2))
            return lambda r: _t(r[key]) >= at
        if found := _ID_GT.fullmatch(clause):
            after = found.group(1)
            return lambda r: r["Id"] > after
        if found := _ID_IN.fullmatch(clause):
            ids = {i.strip("'") for i in found.group(1).split(",")}
            hidden = self.hide_in_ids
            # Salesforce matches the 15-character form of an id too.
            return lambda r: (r["Id"] in ids or r["Id"][:15] in ids) and r["Id"] not in hidden
        return None

    # MIR-1c: a delete and a purge.
    def _find(self, ext_id: str) -> tuple[SObject, dict[str, Any]]:
        for obj in self.objects.values():
            for row in obj.rows:
                if row["Id"] == ext_id:
                    return obj, row
        raise KeyError(ext_id)

    def delete(self, ext_id: str) -> None:
        """A soft delete: the row goes to the recycle bin. ``IsDeleted``
        becomes true, and ``SystemModstamp`` moves one second past the
        newest stamp of its object, as Salesforce stamps a delete."""
        obj, row = self._find(ext_id)
        stamps = [_t(r["SystemModstamp"]) for r in obj.rows if r.get("SystemModstamp")]
        if stamps:
            at = max(stamps) + timedelta(seconds=1)
            row["SystemModstamp"] = at.strftime("%Y-%m-%dT%H:%M:%S.000+0000")
        row["IsDeleted"] = True

    def purge(self, ext_id: str) -> None:
        """A hard delete: the row goes, and no feed lists it."""
        obj, row = self._find(ext_id)
        obj.rows.remove(row)

    # What the tests read.
    def queries(self) -> list[str]:
        return [r.url.params.get("q", "") for r in self.requests if "q" in r.url.params]

    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]


@pytest.fixture
def org(monkeypatch: pytest.MonkeyPatch) -> Org:
    o = Org()

    def _resolve(host: str, port: int) -> list[str]:
        o.lookups.append(host)
        return [PUBLIC_IP]

    def _client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(o.handle)
        return REAL_CLIENT(*args, **kwargs)

    monkeypatch.setattr(g, "_resolve", _resolve)
    monkeypatch.setattr(g, "_is_local_address", lambda _a: False)
    monkeypatch.setattr(httpx, "AsyncClient", _client)
    return o


def cred(api_domain: object = ORIGIN, *, token: str = SENTINEL_TOKEN,
         expires: datetime = NOW + timedelta(hours=1)) -> SourceCredential:
    meta: dict[str, Any] = {"client_id": "3MVG9client"}
    if api_domain is not None:
        meta["api_domain"] = api_domain
    return SourceCredential(access_token=token, refresh_token="", expires_at=expires,
                            provider_meta=meta, client_secret=SENTINEL_SECRET)


@dataclass
class Refresher:
    """The injected ``refresh``. It returns ``give`` and counts each call."""

    give: SourceCredential | None = None
    calls: int = 0

    async def __call__(self) -> SourceCredential | None:
        self.calls += 1
        return self.give


def source(*, credential: SourceCredential | None = None, budget: int = 1000,
           refresh: Refresher | None = None) -> SalesforceSource:
    return SalesforceSource(
        credential or cred(), refresh=refresh or Refresher(give=cred(token="00Dfresh" + "x" * 20)),
        budget=budget, now=lambda: NOW)


def rows_at(prefix: str, times: list[str], **extra: Any) -> list[dict[str, Any]]:
    return [{"Id": f"{prefix}{i:015d}", "Name": f"row {i}", "SystemModstamp": t,
             "IsDeleted": False, **extra} for i, t in enumerate(times)]


async def read_all(src: SalesforceSource, entity: str, *, deleted: bool = False,
                   cursor: SourceCursor | None = None, pages: int = 50) -> tuple[list[str], int]:
    ids: list[str] = []
    n = 0
    while n < pages:
        page = await (src.list_deleted if deleted else src.list_changed)(entity, cursor)
        n += 1
        ids.extend(r.ext_id for r in page.records)
        if page.next_cursor is None:
            return ids, n
        cursor = page.next_cursor
    raise AssertionError("the read did not end")


# ── SA1: the host and the egress ────────────────────────────────────────────

BAD_HOSTS = [
    "https://evil.example.com",
    "https://acme.my.salesforce.com.evil.test",
    "http://acme.my.salesforce.com",
    "https://acme.my.salesforce.com:8443",
    "https://ACME.my.salesforce.com",
    "https://acme.my.salesforce.com/",
    "https://user@acme.my.salesforce.com",
    "https://10.0.0.1",
    "acme.my.salesforce.com",
    "",
    None,
]


@pytest.mark.parametrize("api_domain", BAD_HOSTS, ids=repr)
async def test_a_host_off_the_rule_sends_no_request(org: Org, api_domain: object) -> None:
    src = source(credential=cred(api_domain))
    for call in (src.discover(), src.list_changed("Account"), src.count_records("Account")):
        with pytest.raises(UntrustedHost):
            await call
    assert org.requests == [] and org.lookups == []


async def test_a_redirect_is_refused_and_not_followed(org: Org) -> None:
    org.before = [httpx.Response(302, headers={"Location": "https://evil.example.com/x"})]
    with pytest.raises(SalesforceStop) as caught:
        await source().discover()
    assert caught.value.code == "redirect"
    assert org.paths() == [f"{BASE}/sobjects"]


async def test_the_guard_refuses_http_and_another_port(org: Org) -> None:
    """The adapter cannot build either URL (the host rule refuses both). The
    guard that it calls refuses them as well, before a lookup."""
    for url, reason in ((f"http://{HOST}{BASE}/sobjects", "scheme"),
                        (f"https://{HOST}:8443{BASE}/sobjects", "port")):
        with pytest.raises(g.OutboundRefused) as caught:
            await g.request_https("GET", url, max_bytes=1024)
        assert caught.value.reason == reason
    assert org.requests == [] and org.lookups == []


async def test_a_refresh_to_another_host_sends_nothing_more(org: Org) -> None:
    org.before = [_error(401, "INVALID_SESSION_ID")]
    refresh = Refresher(give=cred("https://evil.example.com"))
    with pytest.raises(UntrustedHost):
        await source(refresh=refresh).discover()
    assert len(org.requests) == 1 and refresh.calls == 1


async def test_each_request_is_pinned_and_plain(org: Org) -> None:
    org.add("Account", std_fields(), rows_at("001", [T1]))
    src = source()
    await src.discover()
    await read_all(src, "Account")
    assert org.requests
    for request in org.requests:
        assert request.method == "GET"
        assert request.url.scheme == "https" and request.url.port in (None, 443)
        assert request.headers["accept-encoding"] == "identity"
        assert request.headers["authorization"] == f"Bearer {SENTINEL_TOKEN}"
        assert SENTINEL_TOKEN not in str(request.url)
    assert set(org.lookups) == {HOST}


# ── SA2: which objects ──────────────────────────────────────────────────────


def _discovery_org(org: Org) -> None:
    org.add("Account", std_fields(), rows_at("001", [T1, T2]))
    org.add("Refused__c", std_fields(), rows_at("a01", [T1]))
    org.extra_global = [
        gentry("AuthSession"),
        gentry("LoginHistory"),
        gentry("AccountHistory"),
        gentry("AccountShare"),
        gentry("Ext__x"),
        gentry("Big__b"),
        gentry("Hidden", deprecatedAndHidden=True),
        gentry("NotQueried", queryable=False),
        gentry("NoRetrieve", retrieveable=False),
        gentry("ContentDocumentLink"),
        gentry("Article__kav"),
        gentry("Bad Name"),
        gentry("Evil') FROM User"),
    ]


async def test_discovery_keeps_and_skips_each_object_with_a_code(org: Org) -> None:
    _discovery_org(org)
    shape = await source().discover()
    assert [o["name"] for o in shape["objects"]] == ["Account", "Refused__c"]
    assert {s["name"]: s["code"] for s in shape["skipped"]} == {
        "AuthSession": "denied",
        "LoginHistory": "denied",
        "AccountHistory": "excluded_suffix",
        "AccountShare": "excluded_suffix",
        "Ext__x": "excluded_suffix",
        "Big__b": "excluded_suffix",
        "Hidden": "deprecated",
        "NotQueried": "not_queryable",
        "NoRetrieve": "not_retrieveable",
        "ContentDocumentLink": "needs_filter",
        "Article__kav": "needs_filter",
    }
    assert shape["bad_names"] == 2
    assert all(s["code"] for s in shape["skipped"])
    assert org.paths() == [f"{BASE}/sobjects"], "one call, no describe"


async def test_a_refused_object_is_skipped_and_the_run_goes_on(org: Org) -> None:
    _discovery_org(org)
    deny_describe = {"on": False}

    def refuse(request: httpx.Request) -> httpx.Response | None:
        q = request.url.params.get("q", "")
        if "FROM Refused__c" in q:
            return _error(400, "INVALID_TYPE_FOR_OPERATION", "entity type does not support query")
        if request.url.path.endswith("/Account/describe") and deny_describe["on"]:
            return _error(403, "INSUFFICIENT_ACCESS")
        return None

    org.hook = refuse
    src = source()
    await src.discover()
    with pytest.raises(SalesforceObjectSkipped) as caught:
        await src.list_changed("Refused__c")
    assert caught.value.code == "INVALID_TYPE_FOR_OPERATION"
    assert caught.value.sobject == "Refused__c"
    assert isinstance(caught.value, SourceModuleUnavailable)
    ids, _ = await read_all(src, "Account")
    assert len(ids) == 2, "the run goes on after a skip"
    deny_describe["on"] = True
    other = source()
    with pytest.raises(SalesforceObjectSkipped) as denied:
        await other.list_field_defs("Account")
    assert denied.value.code == "INSUFFICIENT_ACCESS"


async def test_a_skipped_object_costs_no_call(org: Org) -> None:
    _discovery_org(org)
    src = source()
    await src.discover()
    before = len(org.requests)
    for name, code in (("AuthSession", "denied"), ("ContentDocumentLink", "needs_filter"),
                       ("AccountHistory", "excluded_suffix"), ("NotQueried", "not_queryable"),
                       ("Missing__c", "not_discovered")):
        with pytest.raises(SalesforceObjectSkipped) as caught:
            await src.list_changed(name)
        assert caught.value.code == code
    # Without a discovery, the deny list and the suffix rule still hold.
    fresh = source()
    for name in ("SetupAuditTrail", "OauthToken", "Foo__Share", "Lead__ChangeEvent"):
        with pytest.raises(SalesforceObjectSkipped):
            await fresh.list_changed(name)
    assert len(org.requests) == before


async def test_a_cut_describe_skips_the_object(org: Org, monkeypatch: pytest.MonkeyPatch) -> None:
    fields = std_fields() + [fdef(f"F{i}__c", picklistValues=[{"value": "v" * 50}] * 20)
                             for i in range(40)]
    org.add("Account", fields, rows_at("001", [T1]))
    org.add("Lead", std_fields(), rows_at("00Q", [T1]))
    monkeypatch.setattr(sf, "DESCRIBE_CAP", 16 * 1024)
    src = source()
    with pytest.raises(SalesforceObjectSkipped) as caught:
        await src.list_changed("Account")
    assert caught.value.code == "describe_too_large"
    ids, _ = await read_all(src, "Lead")
    assert len(ids) == 1


async def test_an_object_with_no_keyset_is_skipped(org: Org) -> None:
    org.add("Odd__c", [fdef("Id", "id", sortable=False), fdef("Name"),
                       fdef("SystemModstamp", "datetime", sortable=False)])
    org.add("IdOnly__c", [fdef("Id", "id"), fdef("Name"),
                          fdef("CreatedDate", "datetime", filterable=False)],
            [{"Id": f"a02{i:015d}", "Name": "n"} for i in range(3)])
    src = source()
    with pytest.raises(SalesforceObjectSkipped) as caught:
        await src.list_changed("Odd__c")
    assert caught.value.code == "no_keyset"
    ids, _ = await read_all(src, "IdOnly__c")
    assert len(ids) == 3
    assert all("ORDER BY Id ASC" in q for q in org.queries())


async def test_an_object_with_no_is_deleted_has_no_delete_feed(org: Org) -> None:
    org.add("User", std_fields(is_deleted=False), rows_at("005", [T1]))
    src = source()
    with pytest.raises(SalesforceObjectSkipped) as caught:
        await src.list_deleted("User")
    assert caught.value.code == "no_delete_feed"
    assert org.queries() == [], "only the describe went"


async def test_the_mirror_selects_no_file_body_compound_or_secret_field(org: Org) -> None:
    org.add("Account", [*std_fields(), fdef("Body", "base64"), fdef("BillingAddress", "address"), fdef("BillingStreet", "textarea"), fdef("Geo__c", "location"), fdef("Geo__Latitude__s", "double"), fdef("Pin__c", "encryptedstring"), fdef("Gone__c", deprecatedAndHidden=True)], rows_at("001", [T1]))
    src = source()
    await read_all(src, "Account")
    selected = _SELECT.fullmatch(org.queries()[0]).group("fields").split(",")  # type: ignore[union-attr]
    assert "BillingStreet" in selected and "Geo__Latitude__s" in selected
    for gone in ("Body", "BillingAddress", "Geo__c", "Pin__c", "Gone__c"):
        assert gone not in selected
    defs = {d["name"] for d in await src.list_field_defs("Account")}
    assert "Body" not in defs and "BillingStreet" in defs


# ── MS3 and MS4 (MIR-12a): settings, metadata, code and secret fields ───────


async def test_a_custom_setting_custom_metadata_and_code_objects_are_skipped(org: Org) -> None:
    """MS3: each kind that often holds a credential is skipped with its code,
    and costs no call after the discovery."""
    org.add("Account", std_fields(), rows_at("001", [T1]))
    org.extra_global = [
        gentry("Keys__c", customSetting=True),
        gentry("Plain__c", customSetting=False),
        gentry("Odd__c", customSetting="yes"),
        gentry("Zero__c", customSetting=0),
        {k: v for k, v in gentry("Unsaid__c").items() if k != "customSetting"},
        gentry("Api_Config__mdt"),
        *(gentry(name) for name in sorted(sf_objects.CODE_OBJECTS)),
    ]
    src = source()
    shape = await src.discover()
    assert [o["name"] for o in shape["objects"]] == ["Account", "Plain__c"]
    assert {s["name"]: s["code"] for s in shape["skipped"]} == {
        "Keys__c": "custom_setting",
        "Odd__c": "custom_setting",
        "Zero__c": "custom_setting",
        "Unsaid__c": "custom_setting",
        "Api_Config__mdt": "custom_metadata",
        "ApexClass": "code_object",
        "ApexComponent": "code_object",
        "ApexPage": "code_object",
        "ApexTrigger": "code_object",
        "AuraDefinition": "code_object",
        "LightningComponentResource": "code_object",
    }
    before = len(org.requests)
    for name, code in (("Keys__c", "custom_setting"), ("Api_Config__mdt", "custom_metadata"),
                       ("ApexClass", "code_object")):
        with pytest.raises(SalesforceObjectSkipped) as caught:
            await src.list_changed(name)
        assert caught.value.code == code
    # Without a discovery, the two name rules still hold.
    fresh = source()
    for name, code in (("Other__mdt", "custom_metadata"), ("ApexTrigger", "code_object"),
                       ("LightningComponentResource", "code_object")):
        for call in (fresh.list_changed(name), fresh.list_field_defs(name)):
            with pytest.raises(SalesforceObjectSkipped) as caught:
                await call
            assert caught.value.code == code
    assert len(org.requests) == before, "a skipped object costs no call"


#: MS4: each name that the secret rule must drop (review rounds 1 and 2). A
#: plural part loses its ``s``. Each list of ``objects.py`` has a row here.
SECRET_NAMES = (
    "Api_Key__c", "APIKEY__c", "ApiKey__c", "ApiKeys__c", "Api_Keys__c", "API_KEYS__c",
    "Private_Key__c", "privatekey__c", "PrivateKeys__c", "Private_Keys__c",
    "Auth_Key__c", "AccessKey__c", "Client_Key__c", "Consumer_Key__c", "Signing_Key__c",
    "Encryption_Key__c", "Session_Key__c", "Shared_Key__c", "SSH_Key__c", "HMAC_Key__c",
    "SessionID__c", "Session_Id__c", "Auth_Code__c",
    "Password__c", "passwd", "Passcode__c", "Passkey__c", "Pwd__c", "Pw__c", "Pass__c",
    "OTP__c", "Otp_Code__c", "Jwt__c", "BearerHeader__c", "Credential__c", "Credentials__c",
    "Secret__c", "Secrets__c", "Client_Secret__c", "ClientSecret__c", "CLIENTSECRET__c",
    "Token__c", "Tokens__c", "Access_Token__c", "AccessToken__c", "Refresh_Token__c",
    "Pin__c", "Pins__c", "Salt__c",
    # Review round 3: a token beside an auth word, or a joined auth token.
    "Bearer_Token__c", "Auth_Token__c", "Api_Token__c", "API_TOKEN__c", "Id_Token__c",
    "IdToken__c", "Session_Token__c", "SessionToken__c", "OAuth_Token__c", "Personal_Token__c",
    "Security_Token__c", "SecurityToken__c", "CSRF_Token__c", "Jwt_Token__c",
    "Verification_Token__c", "Reset_Token__c", "Login_Token__c", "Secret_Token__c",
    "Private_Token__c", "Client_Token__c", "GitHub_Token__c", "Github_Token__c",
    "Slack_Token__c", "Webhook_Token__c", "WebHook_Token__c", "Service_Token__c",
    "App_Token__c", "Device_Token__c", "SSO_Token__c", "Access_Tokens__c",
    "refreshtoken__c", "BEARERTOKEN__c", "authtoken__c", "APITOKEN__c", "csrftoken__c",
    "idtoken__c", "oauthtoken__c", "secrettoken__c", "sessiontoken__c",
)

#: MS4: each name that a CRM must keep, near a secret word. An Indian postal
#: PIN, a booking deposit ("token amount"), a company secretary, a refresh
#: date and a pass rate are data, not secrets. Review round 3: in an Indian
#: real estate CRM a "token" is the booking deposit, so each token field that
#: names no auth word stays. ``Tokenless_Note__c`` holds no token, so it
#: stays too: round 2 dropped it, and that was wrong.
NOT_SECRET_NAMES = (
    "PinCode__c", "Pin_Code__c", "Postal_PIN__c", "Shipping_Pin__c", "Billing_Pin__c",
    "Booking_Token__c", "Token_Date__c", "Token_Received__c", "Token_Paid__c",
    "Token_Status__c", "Token_Cheque_No__c", "Token_Amt__c", "Token_Number__c",
    "Tokenized__c", "Tokenless_Note__c",
    "Token_Amount__c", "TokenRing__c", "Company_Secretary__c", "Secretary__c",
    "Last_Refresh_Date__c", "Refreshments__c", "Saltwater__c", "Pass_Rate__c",
    "Shipping_Street__c", "Opinion__c", "Spinner__c", "Compass__c", "Passenger__c",
    "Client_Id__c", "Key_Account__c", "OwnerId",
)


@pytest.mark.parametrize("name", SECRET_NAMES)
def test_each_secret_name_drops(name: str) -> None:
    assert sf_objects.secret_field({"name": name}) is True, sf_objects.name_parts(name)


@pytest.mark.parametrize("name", NOT_SECRET_NAMES)
def test_each_crm_name_near_a_secret_word_stays(name: str) -> None:
    assert sf_objects.secret_field({"name": name}) is False, sf_objects.name_parts(name)


def test_a_name_that_is_not_text_counts_as_a_secret() -> None:
    assert sf_objects.secret_field({"name": None}) is True
    assert sf_objects.secret_field({}) is True


async def test_a_field_with_a_secret_name_is_never_selected_and_is_counted(org: Org) -> None:
    """MS4: a field whose name says that it holds a secret is never in a
    query and never in a field definition. The describe counts it and names
    it."""
    org.add("Account", [*std_fields(), fdef("Industry"),
                        *(fdef(name) for name in SECRET_NAMES),
                        *(fdef(name) for name in NOT_SECRET_NAMES)],
            rows_at("001", [T1, T2], Password__c=SENTINEL_VALUE))
    src = source()
    ids, _ = await read_all(src, "Account")
    assert len(ids) == 2
    for query in org.queries():
        chosen = _SELECT.fullmatch(query)
        assert chosen is not None
        assert not set(chosen.group("fields").split(",")) & set(SECRET_NAMES), query
    selected = _SELECT.fullmatch(org.queries()[0]).group("fields").split(",")  # type: ignore[union-attr]
    assert "Industry" in selected and set(NOT_SECRET_NAMES) <= set(selected)
    defs = {d["name"] for d in await src.list_field_defs("Account")}
    assert "Industry" in defs and not defs & set(SECRET_NAMES)
    assert set(NOT_SECRET_NAMES) <= defs
    described = await src.described("Account")
    assert described.secret_fields == len(SECRET_NAMES)
    assert described.secret_field_names == tuple(sorted(SECRET_NAMES))
    # Review round 3: "Tokenless_Note__c" holds no token, so it is selected.
    assert "Tokenless_Note__c" in described.fields


# ── SA3: the keyset read ────────────────────────────────────────────────────


async def test_a_keyset_read_of_three_pages_returns_each_record_once(
        org: Org, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sf, "PAGE_ROWS", 2)
    # Rows 1 and 2 share T2 across the first page edge. Rows 3 and 4 share
    # T3 across the second.
    org.add("Account", std_fields(), rows_at("001", [T1, T2, T2, T3, T3]))
    ids, pages = await read_all(source(), "Account")
    assert pages == 3
    assert ids == [r["Id"] for r in org.objects["Account"].rows]
    assert len(set(ids)) == 5


async def test_a_read_resumes_from_a_stored_cursor(org: Org, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sf, "PAGE_ROWS", 2)
    org.add("Account", std_fields(), rows_at("001", [T1, T2, T2, T2, T3]))
    first = await source().list_changed("Account")
    assert first.next_cursor is not None
    # The runner stores the cursor as text and a later process reads it.
    stored = {"since": first.next_cursor.since.isoformat(),  # type: ignore[union-attr]
              "page_token": first.next_cursor.page_token}
    cursor = SourceCursor(since=datetime.fromisoformat(stored["since"]),
                          page_token=stored["page_token"])
    rest, _ = await read_all(source(), "Account", cursor=cursor)
    got = [r.ext_id for r in first.records] + rest
    assert got == [r["Id"] for r in org.objects["Account"].rows]


async def test_a_watermark_cursor_reads_from_that_second(org: Org) -> None:
    org.add("Account", std_fields(), rows_at("001", [T1, T2, T3]))
    ids, _ = await read_all(source(), "Account", cursor=SourceCursor(since=_t(T2)))
    assert ids == [r["Id"] for r in org.objects["Account"].rows[1:]]
    assert "SystemModstamp >= 2026-01-01T11:00:00Z" in org.queries()[0]


async def test_a_chunked_answer_is_read_by_keyset(org: Org) -> None:
    """``done: false`` with ``nextRecordsUrl``: the adapter reads on by its
    own keyset, and never asks for the URL of the answer."""
    org.batch = 2
    org.add("Account", std_fields(), rows_at("001", [T1, T1, T2, T2, T3]))
    ids, _ = await read_all(source(), "Account")
    assert ids == [r["Id"] for r in org.objects["Account"].rows]
    assert all("01gNEXT" not in p for p in org.paths())


async def test_task_and_event_read_archived_rows(org: Org) -> None:
    for name, prefix in (("Task", "00T"), ("Event", "00U")):
        rows = rows_at(prefix, [T1, T2, T3])
        rows[1]["_archived"] = True
        rows[2]["IsDeleted"] = True
        org.add(name, std_fields(), rows)
        src = source()
        ids, _ = await read_all(src, name)
        assert ids == [rows[0]["Id"], rows[1]["Id"]], "the archived row comes, the deleted one does not"
        assert org.requests[-1].url.path == f"{BASE}/queryAll"
        assert "IsDeleted = false" in org.queries()[-1]
        assert await src.count_records(name) == 2


async def test_list_deleted_reads_the_recycle_bin(org: Org) -> None:
    rows = rows_at("001", [T1, T2, T3])
    rows[1]["IsDeleted"] = True
    org.add("Account", std_fields(), rows)
    src = source()
    ids, _ = await read_all(src, "Account", deleted=True)
    assert ids == [rows[1]["Id"]]
    assert org.requests[-1].url.path == f"{BASE}/queryAll"
    changed, _ = await read_all(src, "Account")
    assert rows[1]["Id"] not in changed


async def test_a_wide_object_reads_in_field_groups(org: Org) -> None:
    wide = [fdef(f"Custom_Field_With_A_Long_Name_{i:03d}__c") for i in range(600)]
    rows = rows_at("001", [T1, T2, T2, T3])
    for r in rows:
        r.update({f["name"]: f"v{r['Id'][-2:]}" for f in wide})
    org.add("Account", std_fields() + wide, rows)
    org.hide_in_ids = {rows[2]["Id"]}
    src = source()
    ids, _ = await read_all(src, "Account")
    assert ids == [r["Id"] for r in rows]
    full = [r for r in org.requests if "q" in r.url.params]
    assert len(full) > 2, "more than one group"
    for request in full:
        url = ORIGIN + request.url.raw_path.decode("ascii")
        assert len(url.encode("ascii")) <= soql.MAX_URL_BYTES
    # Each kept row holds every field. The row that a further group did not
    # return keeps the first group only, and the count says so.
    src2 = source()
    page = await src2.list_changed("Account")
    by_id = {r.ext_id: r.fields for r in page.records}
    assert all(f["name"] in by_id[rows[0]["Id"]] for f in wide)
    assert src2.rows_partial == 1
    assert by_id[rows[0]["Id"]]["Custom_Field_With_A_Long_Name_599__c"] == f"v{rows[0]['Id'][-2:]}"


async def test_a_page_that_fills_the_cap_asks_for_fewer_rows(
        org: Org, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sf, "QUERY_CAP", 6 * 1024)
    monkeypatch.setattr(sf, "MIN_PAGE_ROWS", 2)
    org.add("Account", [*std_fields(), fdef("Note__c", "textarea")],
            [dict(r, Note__c="n" * 400) for r in rows_at("001", [T1] * 30)])
    ids, _ = await read_all(source(), "Account", pages=200)
    assert len(ids) == 30 and len(set(ids)) == 30
    limits = [int(re.search(r"LIMIT (\d+)", q).group(1)) for q in org.queries() if "LIMIT" in q]  # type: ignore[union-attr]
    assert limits[0] == 2000 and min(limits) < 2000


async def test_a_page_that_still_fills_the_cap_is_skipped(
        org: Org, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sf, "QUERY_CAP", 1024)
    org.add("Account", [*std_fields(), fdef("Note__c", "textarea")],
            [dict(r, Note__c="n" * 2000) for r in rows_at("001", [T1] * 30)])
    with pytest.raises(SalesforceObjectSkipped) as caught:
        await read_all(source(), "Account")
    assert caught.value.code == "page_too_large"


# ── SA4: no name or literal off its shape reaches a query ───────────────────

OFF_SHAPE = [
    "Bad Field", "x');DELETE", "Name__c FROM User", "a" * 81, "9Lead", "_x",
    "Name,Id", "Name--", "Ïd", "Name\nFROM",
]


async def test_a_name_off_the_shape_never_reaches_a_query(org: Org) -> None:
    obj = org.add("Account", std_fields() + [fdef(n) for n in OFF_SHAPE] + [fdef(SENTINEL_FIELD)],
                  rows_at("001", [T1]))
    del obj  # the double accepts each name, so only the adapter can refuse it
    src = source()
    await read_all(src, "Account")
    await src.list_by_ids("Account", ["001000000000000000"])
    await src.count_records("Account")
    queries = org.queries()
    assert queries
    for q in queries:
        for bad in OFF_SHAPE:
            assert bad not in _SELECT.fullmatch(q).group("fields").split(","), (bad, q)  # type: ignore[union-attr]
    assert any(SENTINEL_FIELD in q for q in queries), "a good name is selected"
    defs = {d["name"] for d in await src.list_field_defs("Account")}
    assert defs.isdisjoint(OFF_SHAPE)


@pytest.mark.parametrize("entity", ["Account WHERE", "Account--", "", "a" * 81, "Acc'ount",
                                    "module:Bad Name", "Account\n"])
async def test_an_entity_off_the_shape_sends_nothing(org: Org, entity: str) -> None:
    src = source()
    for call in (src.list_changed(entity), src.list_deleted(entity), src.count_records(entity),
                 src.list_by_ids(entity, ["001000000000000000"]), src.list_field_defs(entity)):
        with pytest.raises(ValueError):
            await call
    assert org.requests == []


@pytest.mark.parametrize("cursor", [
    SourceCursor(since=_t(T1), page_token="001' OR Id != '"),
    SourceCursor(since=_t(T1), page_token="001x"),
    SourceCursor(since=datetime(2026, 1, 1), page_token="001000000000000000"),
    SourceCursor(since=None, page_token="001000000000000000"),
], ids=["quote", "short", "naive", "id-with-no-time"])
async def test_a_cursor_off_its_shape_sends_no_query(org: Org, cursor: SourceCursor) -> None:
    org.add("Account", std_fields(), rows_at("001", [T1]))
    with pytest.raises(SalesforceObjectSkipped) as caught:
        await source().list_changed("Account", cursor)
    assert caught.value.code == "bad_cursor"
    assert org.queries() == []


@pytest.mark.parametrize("bad", [
    "001' OR Name != '", "001", "001000000000000000000", "00 1",
    # A quote inside a text of the right length.
    "001000000000'OR", "001000000000000'OR",
])
async def test_an_id_off_its_shape_sends_nothing(org: Org, bad: str) -> None:
    org.add("Account", std_fields(), rows_at("001", [T1]))
    src = source()
    with pytest.raises(ValueError):
        await src.list_by_ids("Account", ["001000000000000000", bad])
    with pytest.raises(ValueError):
        src.deep_link("Account", bad)
    assert org.requests == []


def test_a_record_id_is_15_or_18_characters() -> None:
    """Salesforce has no id of 16 or 17 characters, and refuses one."""
    from gateway.crm_sources.salesforce import soql

    assert soql.is_record_id("0" * 15) and soql.is_record_id("0" * 18)
    assert not soql.is_record_id("0" * 16) and not soql.is_record_id("0" * 17)


async def test_list_by_ids_reads_at_most_100_ids(org: Org) -> None:
    rows = rows_at("001", [T1] * 5)
    org.add("Account", std_fields(), rows)
    src = source()
    with pytest.raises(ValueError):
        await src.list_by_ids("Account", [f"001{i:015d}" for i in range(101)])
    got = await src.list_by_ids("Account", [rows[3]["Id"], rows[1]["Id"], "001999999999999999"])
    assert [r.ext_id for r in got] == [rows[3]["Id"], rows[1]["Id"]]


async def test_list_by_ids_finds_a_row_by_its_15_character_id(org: Org) -> None:
    rows = rows_at("001", [T1] * 3)
    org.add("Account", std_fields(), rows)
    full = rows[2]["Id"]
    assert len(full) == 18
    got = await source().list_by_ids("Account", [full[:15], full])
    assert [r.ext_id for r in got] == [full]
    # The short form alone: no dedupe runs, so the read maps it to the row.
    alone = await source().list_by_ids("Account", [full[:15]])
    assert [r.ext_id for r in alone] == [full]


@pytest.mark.parametrize("bad", OFF_SHAPE)
def test_each_builder_refuses_a_value_off_its_shape(bad: str) -> None:
    """The second check: a caller that forgot the first gets no query text."""
    with pytest.raises(ValueError):
        soql.select(["Id", bad], "Account")
    with pytest.raises(ValueError):
        soql.select(["Id"], bad)
    with pytest.raises(ValueError):
        soql.keyset_clause(bad, _t(T1), "001000000000000000")
    with pytest.raises(ValueError):
        soql.order_by(bad)
    with pytest.raises(ValueError):
        soql.ids_clause(["001000000000000000", bad])
    with pytest.raises(ValueError):
        soql.keyset_clause("SystemModstamp", _t(T1), bad)


async def test_each_time_literal_is_utc_with_z(org: Org, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sf, "PAGE_ROWS", 1)
    org.add("Account", std_fields(), rows_at("001", [T1, "2026-01-01T16:30:00.000+0530", T3]))
    await read_all(source(), "Account")
    times = [t for q in org.queries() for t in re.findall(r"\d{4}-\d{2}-\d{2}T[0-9:.+\-Z]+", q)]
    assert times, "the keyset sent a time"
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", t) for t in times), times
    assert "2026-01-01T11:00:00Z" in times, "the +0530 time went as UTC"
    with pytest.raises(ValueError):
        soql.time_literal(datetime(2026, 1, 1))


# ── SA5: no secret and no value in an error, a log line or a repr ───────────


def _texts(exc: BaseException) -> list[str]:
    out: list[str] = []
    seen: BaseException | None = exc
    while seen is not None:
        out += [str(seen), repr(seen), *map(str, seen.args)]
        seen = seen.__cause__ or seen.__context__
    return out


async def test_no_error_log_or_repr_holds_a_secret_or_a_value(
        org: Org, caplog: pytest.LogCaptureFixture) -> None:
    org.add("Account", [*std_fields(), fdef(SENTINEL_FIELD)],
            [{"Id": SENTINEL_ID, "Name": SENTINEL_VALUE, "SystemModstamp": T1,
              SENTINEL_FIELD: SENTINEL_VALUE, "IsDeleted": False}])
    org.add("Broken__c", std_fields(), rows_at("a01", [T1]))
    texts: list[str] = []
    secret_message = f"{SENTINEL_TOKEN} {SENTINEL_SECRET} {SENTINEL_VALUE}"
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.INFO, logger="httpx")
    with structlog.testing.capture_logs() as logs:
        src = source()
        texts.append(repr(src))
        await src.discover()
        await read_all(src, "Account")
        org.hook = lambda r: (_error(400, "INVALID_FIELD", secret_message)
                              if "Broken__c" in r.url.params.get("q", "") else None)
        with pytest.raises(SourceError) as skipped:
            await src.list_changed("Broken__c")
        texts += _texts(skipped.value)
        org.hook = None
        answers: list[Callable[[], list[httpx.Response]]] = [
            lambda: [_error(403, "REQUEST_LIMIT_EXCEEDED", secret_message)],
            lambda: [httpx.Response(500, text=secret_message)],
            lambda: [httpx.Response(200, text=secret_message)],
            lambda: [_error(401, "INVALID_SESSION_ID", secret_message)] * 2,
        ]
        for make in answers:
            org.before = make()
            with pytest.raises(SalesforceStop) as caught:
                await source(refresh=Refresher(give=cred())).discover()
            texts += _texts(caught.value)
            assert org.before == []
        texts += [repr(src), repr(src.credential)]
    texts += [str(e) for e in logs]
    texts += [r.getMessage() for r in caplog.records]
    blob = "\n".join(texts)
    for sentinel in (SENTINEL_TOKEN, SENTINEL_SECRET, SENTINEL_VALUE):
        assert sentinel not in blob, sentinel


# ── SA7: the budget ─────────────────────────────────────────────────────────


async def test_the_call_past_the_budget_is_not_sent(org: Org) -> None:
    org.add("Account", std_fields(), rows_at("001", [T1]))
    src = source(budget=2)
    await src.discover()
    await src.list_field_defs("Account")
    with pytest.raises(BudgetExhausted) as caught:
        await src.list_changed("Account")
    assert (caught.value.used, caught.value.budget) == (2, 2)
    assert len(org.requests) == 2 and src.credits_used == 2
    with pytest.raises(BudgetExhausted):
        await source(budget=0).discover()
    assert len(org.requests) == 2


async def test_less_than_20_percent_left_stops_before_the_next_call(org: Org) -> None:
    org.add("Account", std_fields(), rows_at("001", [T1]))
    org.limit_info = "api-usage=12000/15000"  # 20 percent left: the read goes on
    src = source()
    await src.discover()
    assert await src.credits_remaining() == 3000
    org.limit_info = "api-usage=12001/15000"  # less than 20 percent left
    await src.list_field_defs("Account")
    sent = len(org.requests)
    with pytest.raises(BudgetExhausted):
        await src.list_changed("Account")
    assert len(org.requests) == sent
    assert src.api_usage == (12001, 15000)


async def test_a_retry_counts_against_the_budget(org: Org) -> None:
    org.before = [_error(401, "INVALID_SESSION_ID")]
    with pytest.raises(BudgetExhausted):
        await source(budget=1).discover()
    assert len(org.requests) == 1


# ── SA8: GET only, and no URL of an answer ──────────────────────────────────

#: Each guard function that sends, and each client of httpx.
_SENDERS = frozenset({"request", "send", "mcp_client", "AsyncClient", "Client", "stream"})


def get_scan(root: Path) -> list[str]:
    """Each finding under *root*: a guard call that is not ``request_https``
    with the literal ``"GET"``, or a call of another sender."""
    findings: list[str] = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            callee = func.attr if isinstance(func, ast.Attribute) else (
                func.id if isinstance(func, ast.Name) else "")
            if callee == "request_https":
                verb = node.args[0] if node.args else None
                if not (isinstance(verb, ast.Constant) and verb.value == "GET"):
                    findings.append(f"{rel}:{node.lineno}: request_https with no literal GET")
            elif callee in _SENDERS or callee in ("post", "put", "patch", "delete"):
                findings.append(f"{rel}:{node.lineno}: calls {callee}(")
    return findings


def test_every_guard_call_of_the_adapter_is_a_get() -> None:
    assert get_scan(PACKAGE) == []
    calls = [n for p in PACKAGE.rglob("*.py")
             for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "request_https"]
    assert len(calls) == 1, "one door"


@pytest.mark.parametrize("snippet", [
    "async def f(u):\n    return await outbound_guard.request_https('POST', u)\n",
    "async def f(u, m):\n    return await outbound_guard.request_https(m, u)\n",
    "async def f(t):\n    return await outbound_guard.send(t, 'GET')\n",
    "def f():\n    return httpx.AsyncClient()\n",
    "async def f(c, u):\n    return await c.post(u)\n",
])
def test_a_planted_post_is_found(tmp_path: Path, snippet: str) -> None:
    copy = tmp_path / "salesforce"
    shutil.copytree(PACKAGE, copy, ignore=shutil.ignore_patterns("__pycache__"))
    target = copy / "client.py"
    target.write_text(target.read_text(encoding="utf-8") + "\n\n" + snippet, encoding="utf-8")
    assert get_scan(copy), snippet


async def test_no_url_of_an_answer_is_followed(org: Org) -> None:
    org.batch = 1
    org.add("Account", std_fields(), rows_at("001", [T1, T2]))
    src = source()
    await src.discover()
    await read_all(src, "Account")
    allowed = {f"{BASE}/sobjects", f"{BASE}/sobjects/Account/describe",
               f"{BASE}/query", f"{BASE}/queryAll"}
    assert set(org.paths()) <= allowed, org.paths()


# ── SA9: 401, the refresh and the limit codes ───────────────────────────────


async def test_a_401_refreshes_once_and_retries_once(org: Org) -> None:
    org.add("Account", std_fields())
    org.before = [_error(401, "INVALID_SESSION_ID")]
    refresh = Refresher(give=cred(token="00Dnew" + "y" * 30))
    src = source(refresh=refresh)
    await src.discover()
    assert refresh.calls == 1 and len(org.requests) == 2
    assert org.requests[1].headers["authorization"] == "Bearer 00Dnew" + "y" * 30
    assert src.credential.access_token == "00Dnew" + "y" * 30


async def test_a_second_401_stops_with_session_invalid(org: Org) -> None:
    org.before = [_error(401, "INVALID_SESSION_ID"), _error(401, "INVALID_SESSION_ID")]
    refresh = Refresher(give=cred())
    with pytest.raises(SalesforceStop) as caught:
        await source(refresh=refresh).discover()
    assert caught.value.code == "session_invalid"
    assert refresh.calls == 1 and len(org.requests) == 2
    assert not isinstance(caught.value, SourceModuleUnavailable)


async def test_no_credential_stops_with_disconnected(org: Org) -> None:
    org.before = [_error(401, "INVALID_SESSION_ID")]
    with pytest.raises(SalesforceStop) as caught:
        await source(refresh=Refresher(give=None)).discover()
    assert caught.value.code == "disconnected"
    assert len(org.requests) == 1


async def test_a_token_near_its_end_is_refreshed_before_the_request(org: Org) -> None:
    org.add("Account", std_fields())
    refresh = Refresher(give=cred(token="00Dlate" + "z" * 30))
    src = SalesforceSource(cred(expires=NOW + timedelta(minutes=2)), refresh=refresh,
                           budget=10, now=lambda: NOW)
    await src.discover()
    assert refresh.calls == 1
    assert org.requests[0].headers["authorization"] == "Bearer 00Dlate" + "z" * 30


async def test_a_dead_connection_goes_to_the_caller(org: Org) -> None:
    async def dead() -> SourceCredential | None:
        raise NeedsReconnect("needs an admin")

    org.before = [_error(401, "INVALID_SESSION_ID")]
    src = SalesforceSource(cred(), refresh=dead, budget=10, now=lambda: NOW)
    with pytest.raises(NeedsReconnect):
        await src.discover()


@pytest.mark.parametrize("code", ["REQUEST_LIMIT_EXCEEDED", "API_DISABLED_FOR_ORG"])
async def test_a_limit_code_stops_the_run_and_is_never_a_skip(org: Org, code: str) -> None:
    org.add("Account", std_fields(), rows_at("001", [T1]))
    src = source()
    await src.list_field_defs("Account")
    for call in (lambda: src.list_changed("Account"), lambda: src.count_records("Account"),
                 lambda: src.list_by_ids("Account", ["001000000000000000"]),
                 lambda: src.list_deleted("Account"), src.discover):
        org.before = [_error(403, code)]
        with pytest.raises(SalesforceStop) as caught:
            await call()
        assert caught.value.code == code
        assert not isinstance(caught.value, SourceModuleUnavailable)


async def test_a_server_error_stops_the_run(org: Org) -> None:
    org.add("Account", std_fields(), rows_at("001", [T1]))
    org.before = [httpx.Response(503, text="busy")]
    with pytest.raises(SalesforceStop) as caught:
        await source().list_changed("Account")
    assert caught.value.code == "http_503"


# ── SA10: no query in a log line, and a code only ───────────────────────────


def test_the_httpx_filter_redacts_each_query(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="httpx")
    text = f"SELECT Id,{SENTINEL_FIELD} FROM Account WHERE Id > '{SENTINEL_ID}'"
    url = httpx.URL(f"https://{PUBLIC_IP}{BASE}/query?q={quote(text, safe='')}")
    logging.getLogger("httpx").info('HTTP Request: %s %s "%s %d %s"',
                                    "GET", url, "HTTP/1.1", 200, "OK")
    logging.getLogger("httpx").info(f"HTTP Request: GET {url}")
    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 2
    for m in messages:
        # When acb_common.url_mask has put its filter on the httpx logger too,
        # it runs after this filter and masks "[redacted]" again as "***".
        # Either mask hides the query, so this checks that no query text is
        # left (task 5380).
        assert "q=[redacted]" in m or "q=***" in m, m
        assert "SELECT" not in m and "FROM" not in m
        assert SENTINEL_FIELD not in m and SENTINEL_ID not in m
    assert sf.redact_queries("https://h/x?a=1&q=SELECT&b=2") == "https://h/x?a=1&q=[redacted]&b=2"
    assert sf.redact_queries("seq=5") == "seq=5"


async def test_a_read_logs_no_field_name_and_no_id(
        org: Org, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.INFO, logger="httpx")
    org.batch = 1
    org.add("Account", [*std_fields(), fdef(SENTINEL_FIELD)],
            [{"Id": SENTINEL_ID, "Name": "n", "SystemModstamp": T1, "IsDeleted": False},
             {"Id": "001000000000000002", "Name": "n", "SystemModstamp": T2, "IsDeleted": False}])
    with structlog.testing.capture_logs() as logs:
        src = source()
        await src.discover()
        await read_all(src, "Account", cursor=SourceCursor(since=_t(T1), page_token=None))
        await src.list_by_ids("Account", [SENTINEL_ID])
    httpx_lines = [r.getMessage() for r in caplog.records if r.name == "httpx"]
    assert httpx_lines, "httpx logged each request"
    blob = "\n".join([*(r.getMessage() for r in caplog.records), *map(str, logs)])
    assert SENTINEL_FIELD not in blob and SENTINEL_ID not in blob


async def test_an_error_keeps_its_code_and_never_its_message(org: Org) -> None:
    org.add("Account", std_fields(), rows_at("001", [T1]))
    src = source()
    await src.list_field_defs("Account")
    for body, code in (
            ([{"errorCode": "INVALID_FIELD", "message": SENTINEL_VALUE}], "INVALID_FIELD"),
            ([{"errorCode": "bad code!", "message": SENTINEL_VALUE}], "http_400"),
            ([{"errorCode": "X" * 61, "message": SENTINEL_VALUE}], "http_400"),
            ({"error": "invalid", "error_description": SENTINEL_VALUE}, "http_400")):
        org.before = [httpx.Response(400, content=json.dumps(body).encode())]
        with pytest.raises(SalesforceObjectSkipped) as caught:
            await src.list_changed("Account")
        assert caught.value.code == code
        assert all(SENTINEL_VALUE not in t for t in _texts(caught.value))


# ── The rest of the protocol ────────────────────────────────────────────────


async def test_revoke_and_consent_send_nothing(org: Org) -> None:
    src = source()
    assert await src.revoke() is False
    with pytest.raises(SourceError):
        src.consent_url(scopes=["api"], state="s")
    with pytest.raises(SourceError):
        await src.finish_consent(params={"code": "c"}, scopes=["api"])
    with pytest.raises(SourceError):
        await src.list_deal_contact_roles("006000000000000000")
    assert org.requests == []


async def test_count_users_stages_and_the_deep_link(org: Org, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sf, "PAGE_ROWS", 2)
    org.add("Account", std_fields(), rows_at("001", [T1, T2, T3]))
    org.add("User", [fdef(n) for n in sf.USER_FIELDS],
            [{"Id": f"005{i:015d}", "Username": f"u{i}@a.test", "LastModifiedDate": T1}
             for i in range(5)])
    org.add("Opportunity", std_fields())
    org.add("OpportunityStage", [fdef(n) for n in sf.STAGE_FIELDS],
            [{"Id": "01J000000000000002", "MasterLabel": "Won", "SortOrder": 9},
             {"Id": "01J000000000000001", "MasterLabel": "New", "SortOrder": 1}])
    src = source()
    assert await src.count_records("Account") == 3
    users = await src.list_users()
    assert [u.ext_id for u in users] == [f"005{i:015d}" for i in range(5)]
    stages = await src.list_pipelines("Opportunity")
    assert [s["MasterLabel"] for s in stages] == ["New", "Won"]
    assert await src.list_pipelines("Account") == []
    assert src.deep_link("Account", "001000000000000001") == f"{ORIGIN}/001000000000000001"


def test_the_adapter_has_each_operation_of_the_protocol() -> None:
    from gateway.crm_sources.base import CrmSource

    wanted = {n for n in dir(CrmSource) if not n.startswith("_")}
    assert wanted <= set(dir(SalesforceSource)), wanted - set(dir(SalesforceSource))
    assert SalesforceSource.provider == "salesforce"


def test_a_budget_off_its_type_is_refused() -> None:
    for bad in (-1, True, 1.5):
        with pytest.raises(ValueError):
            SalesforceSource(cred(), refresh=Refresher(), budget=bad)  # type: ignore[arg-type]


# ── MIR-1c: the id walk and the double's delete and purge (SC6, SC7) ────────


async def walk_ids(src: SalesforceSource, entity: str, *, pages: int = 50) -> tuple[list[str], int]:
    ids: list[str] = []
    cursor: SourceCursor | None = None
    for n in range(1, pages + 1):
        page = await src.list_ids(entity, cursor)
        ids.extend(r.ext_id for r in page.records)
        if page.next_cursor is None:
            return ids, n
        cursor = page.next_cursor
    raise AssertionError("the walk did not end")


async def test_list_ids_walks_by_id_in_pages_of_2000(org: Org, monkeypatch: pytest.MonkeyPatch) -> None:
    """SC6: ``SELECT Id ... ORDER BY Id``, a page of ``PAGE_ROWS``, each id once.

    Red when ``list_ids`` selects another field, drops the order, or sends a
    page past the limit."""
    org.add("Account", std_fields(), rows_at("001", [T3, T1, T2, T1, T2]))
    src = source()
    ids, pages = await walk_ids(src, "Account")
    assert ids == sorted(r["Id"] for r in org.objects["Account"].rows)
    assert pages == 1
    (q,) = [x for x in org.queries() if "SELECT Id FROM" in x]
    assert q == "SELECT Id FROM Account ORDER BY Id ASC LIMIT 2000"
    assert org.requests[-1].url.path == f"{BASE}/query"

    monkeypatch.setattr(sf, "PAGE_ROWS", 2)
    org.requests.clear()
    ids, pages = await walk_ids(source(), "Account")
    assert ids == sorted(r["Id"] for r in org.objects["Account"].rows) and pages == 3
    walk = [x for x in org.queries() if "SELECT Id FROM" in x]
    assert walk[1].endswith(f"WHERE Id > '{ids[1]}' ORDER BY Id ASC LIMIT 2")


async def test_list_ids_reads_task_through_query_all_with_is_deleted_false(org: Org) -> None:
    """SC6: an archived Task is walked, a deleted one is not.

    Red when ``list_ids`` reads Task through ``query`` (an archived row is
    missed, so the walk deletes it) or drops ``IsDeleted = false``."""
    rows = rows_at("00T", [T1, T2, T3])
    rows[1]["_archived"] = True
    rows[2]["IsDeleted"] = True
    org.add("Task", std_fields(), rows)
    ids, _ = await walk_ids(source(), "Task")
    assert ids == [rows[0]["Id"], rows[1]["Id"]]
    assert org.requests[-1].url.path == f"{BASE}/queryAll"
    assert "IsDeleted = false" in org.queries()[-1]


async def test_list_ids_refuses_a_cursor_off_its_shape(org: Org) -> None:
    """SC6 and SA4: a stored walk cursor off the id shape sends no query.

    Red when ``list_ids`` drops its ``is_record_id`` check."""
    org.add("Account", std_fields(), rows_at("001", [T1]))
    src = source()
    with pytest.raises(SalesforceObjectSkipped) as caught:
        await src.list_ids("Account", SourceCursor(page_token="x' OR Name != '"))
    assert caught.value.code == "bad_cursor"
    assert org.queries() == []


async def test_list_ids_counts_each_call_against_the_budget(org: Org) -> None:
    """SC6: a walk call counts in the budget, and a spent budget pauses it.

    Red when ``list_ids`` sends a request past ``_check_budget``."""
    org.add("Account", std_fields(), rows_at("001", [T1]))
    src = source(budget=1)
    await src.described("Account")
    with pytest.raises(BudgetExhausted):
        await src.list_ids("Account")
    assert src.credits_used == 1 and org.queries() == []


async def test_the_double_deletes_to_the_feed_and_purges_from_everything(org: Org) -> None:
    """SC7: ``Org.delete`` puts a row in the delete feed with a newer
    stamp. ``Org.purge`` takes it out of every read.

    Red when the double's delete leaves the stamp, so a keyset feed from the
    last cursor would never list it."""
    rows = rows_at("001", [T1, T2, T3])
    org.add("Account", std_fields(), rows)
    src = source()
    org.delete(rows[0]["Id"])
    changed, _ = await read_all(src, "Account")
    deleted, _ = await read_all(src, "Account", deleted=True,
                                cursor=SourceCursor(since=_t(T3), page_token=rows[2]["Id"]))
    assert changed == [rows[1]["Id"], rows[2]["Id"]]
    assert deleted == [rows[0]["Id"]]
    org.purge(rows[1]["Id"])
    walked, _ = await walk_ids(src, "Account")
    assert walked == [rows[2]["Id"]]
    gone, _ = await read_all(src, "Account", deleted=True)
    assert gone == [rows[0]["Id"]]
