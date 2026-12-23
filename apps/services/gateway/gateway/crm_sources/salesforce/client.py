"""The Salesforce read adapter of the mirror (WS-MIR MIR-1a, ``crm_connectors.md`` §4).

:class:`SalesforceSource` satisfies :class:`gateway.crm_sources.base.CrmSource`.
It reads and never writes. The runner of MIR-1b builds it and stores what it
reads. MIR-1c adds :meth:`SalesforceSource.list_ids`, the read of the id walk.

The rules of the adapter:

* **The credential and the refresh come in through the constructor (§4.1).**
  The runner passes the stored token of the API-11 connection and a
  ``refresh`` callable over ``shared_token.fresh_credential``. The adapter
  never calls ``api_egress.refresher`` itself, and ``None`` from ``refresh``
  stops the run with the code ``disconnected``.
* **The host comes from the credential only.** Before each request, the
  ``api_domain`` of ``provider_meta`` must be ``https://`` plus a host that
  passes ``template.suffix_host``. Else :class:`UntrustedHost`, and no
  request goes.
* **One door.** Each request goes through :meth:`SalesforceSource._call`,
  then ``outbound_guard.request_https`` with the verb ``GET``. The guard
  pins the address, keeps port 443, refuses a redirect, and caps the size
  and the time. The adapter builds each URL itself. It never follows
  ``nextRecordsUrl`` or a URL of a row.
* **The budget (§4.5).** ``budget`` is the number of calls this instance may
  send. The call that would pass it raises :class:`BudgetExhausted` before it
  leaves. So does any call after ``Sforce-Limit-Info`` shows less than 20
  percent of the daily limit left.
* **Errors keep a code only.** A Salesforce error keeps its ``errorCode``
  when it matches ``[A-Z_]{1,60}``, and never its ``message``. No error, log
  line or ``repr`` holds a token, a secret, a field name or a record value.
  A filter on the ``httpx`` logger replaces each ``q=`` value with
  ``[redacted]`` (SA10).

Two kinds of failure exist. :class:`SalesforceObjectSkipped` skips one
object, and the run goes on. :class:`SalesforceStop` stops the run, and the
run resumes later from its cursors. A limit code is always a stop, never a
skip (SA9).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog

from gateway import outbound_guard
from gateway.connections.api.salesforce import API_VERSION, SALESFORCE
from gateway.connections.api.template import suffix_host
from gateway.crm_sources.base import (
    IDS_PER_CALL,
    BudgetExhausted,
    SourceCredential,
    SourceCursor,
    SourceError,
    SourceModuleUnavailable,
    SourcePage,
    SourceRecord,
    UntrustedHost,
)
from gateway.crm_sources.salesforce import objects, soql
from gateway.crm_sources.zoho.auth import META_API_DOMAIN, needs_refresh, utcnow

_log = structlog.get_logger("gateway.crm_sources.salesforce")

#: The refresh that the runner passes in (§4.1). It returns the stored or the
#: new credential of the API-11 connection, or ``None`` when the connection
#: is gone.
Refresh = Callable[[], Awaitable[SourceCredential | None]]
Clock = Callable[[], datetime]

_BASE = f"/services/data/{API_VERSION}"

#: The most rows of one page (§4.3).
PAGE_ROWS = 2000
#: The rows of one page of an object whose fields need more than one query.
#: Each further group then reads the ids of the page in one URL.
MULTI_PAGE_ROWS = 200
#: The smallest page. An answer of this many rows that still fills the cap
#: skips the object with ``page_too_large``.
MIN_PAGE_ROWS = 25

#: The caps of one answer. A describe can hold thousands of picklist values,
#: so it takes the ceiling of the guard. A page takes half of it, and a page
#: that fills it asks again with fewer rows.
DESCRIBE_CAP = outbound_guard.MAX_ANSWER_CEILING
QUERY_CAP = outbound_guard.MAX_ANSWER_CEILING // 2
#: Seconds for one describe and for one query. Salesforce ends a query near
#: 120 seconds with ``QUERY_TIMEOUT``.
DESCRIBE_TOTAL_S = 60.0
QUERY_TOTAL_S = outbound_guard.TOTAL_CEILING_S

#: The share of the daily limit that must stay left (§4.5).
LIMIT_LEFT_PERCENT = 20

#: The error codes that stop the run. A limit code is never a skip (SA9).
STOP_CODES: frozenset[str] = frozenset({
    "REQUEST_LIMIT_EXCEEDED",
    "API_DISABLED_FOR_ORG",
    "API_CURRENTLY_DISABLED",
    "INVALID_SESSION_ID",
    "ORG_LOCKED",
    "SERVER_UNAVAILABLE",
})

#: The only part of a Salesforce error that the adapter keeps.
_ERROR_CODE = re.compile(r"[A-Z_]{1,60}")
#: ``Sforce-Limit-Info: api-usage=18/15000``.
_LIMIT_INFO = re.compile(r"api-usage=(\d{1,9})/(\d{1,9})")

#: The fields of a user, all standard on ``User``.
USER_FIELDS: tuple[str, ...] = (
    "Id", "Username", "Name", "Email", "IsActive", "UserType", "LastModifiedDate")
#: The fields of a stage, all standard on ``OpportunityStage``.
STAGE_FIELDS: tuple[str, ...] = (
    "Id", "MasterLabel", "IsActive", "IsClosed", "IsWon", "SortOrder",
    "DefaultProbability", "ForecastCategoryName")

#: The keys of a field definition that ``list_field_defs`` returns.
_FIELD_KEYS: tuple[str, ...] = (
    "name", "label", "type", "length", "precision", "scale", "custom",
    "nillable", "filterable", "sortable", "calculated", "externalId",
    "unique", "nameField", "relationshipName", "referenceTo")
_PICKLIST_KEYS: tuple[str, ...] = ("value", "label", "active", "defaultValue")

#: The longest label that discovery keeps.
_LABEL_CHARS = 200

#: The sample values of the worst case, for the URL-length plan.
_SAMPLE_TIME = datetime(2000, 1, 1, tzinfo=UTC)
_SAMPLE_ID = "0" * 18


# ── No query text in a log line (SA10) ──────────────────────────────────────

#: The ``q`` value of a query URL.
_QUERY_VALUE = re.compile(r"([?&]q=)[^&\s\"']+")


def redact_queries(value: Any) -> Any:
    """*value* with each ``q=`` value replaced, or *value* unchanged.

    httpx passes the URL as an ``httpx.URL``, so any value whose text holds a
    query comes back as redacted text."""
    if isinstance(value, bool | int | float) or value is None:
        return value
    text = value if isinstance(value, str) else str(value)
    if not _QUERY_VALUE.search(text):
        return value
    return _QUERY_VALUE.sub(r"\1[redacted]", text)


class _QueryFilter(logging.Filter):
    """Redact the SOQL of each ``httpx`` request line."""

    #: The mark that keeps a reload of this module from adding a second filter.
    soql_filter = True

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(redact_queries(a) for a in record.args)
        if isinstance(record.msg, str):
            record.msg = redact_queries(record.msg)
        return True


def _install_query_filter() -> None:
    """Add :class:`_QueryFilter` to the ``httpx`` logger, once."""
    target = logging.getLogger("httpx")
    if not any(getattr(f, "soql_filter", False) for f in target.filters):
        target.addFilter(_QueryFilter())


_install_query_filter()


# ── Errors ──────────────────────────────────────────────────────────────────


class SalesforceStop(SourceError):
    """The run must stop. ``code`` says why. The text holds the code only."""

    def __init__(self, code: str) -> None:
        super().__init__(f"The Salesforce read stopped ({code})")
        self.code = code


class SalesforceObjectSkipped(SourceModuleUnavailable):
    """One object is skipped with a short ``code``, and the run goes on (§4.2)."""

    def __init__(self, sobject: str, code: str) -> None:
        super().__init__(f"The Salesforce object {sobject} is skipped ({code})")
        self.sobject = sobject
        self.code = code


class _Cut(Exception):
    """An answer filled its cap, so its body is only a start."""


def _error_code(body: bytes) -> str:
    """The ``errorCode`` of a Salesforce error body, or ``""``.

    Salesforce sends a list of ``{"errorCode", "message"}``. The adapter
    keeps the first code that matches :data:`_ERROR_CODE`, and never the
    message."""
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return ""
    items = data if isinstance(data, list) else [data]
    for item in items:
        code = item.get("errorCode") if isinstance(item, dict) else None
        if isinstance(code, str) and _ERROR_CODE.fullmatch(code):
            return code
    return ""


# ── What a describe gives ───────────────────────────────────────────────────


@dataclass(frozen=True)
class Described:
    """What the adapter keeps of one describe answer.

    ``fields`` holds the names that the mirror selects, ``Id`` and the keyset
    field first. ``keyset`` is ``None`` when the object has none. ``defs``
    holds the field definitions that :meth:`SalesforceSource.list_field_defs`
    returns. ``secret_fields`` counts the fields that the mirror leaves out
    because the name says that they hold a secret (MIR-12a), and
    ``secret_field_names`` names them. A field name is no secret and no
    value, so the status shows it. A name off the shape is counted only."""

    sobject: str
    fields: tuple[str, ...]
    keyset: str | None
    has_is_deleted: bool
    defs: tuple[dict[str, Any], ...]
    secret_fields: int = 0
    secret_field_names: tuple[str, ...] = ()


def _field_def(field: Mapping[str, Any]) -> dict[str, Any]:
    """The kept keys of one field of a describe answer."""
    out: dict[str, Any] = {k: field.get(k) for k in _FIELD_KEYS if k in field}
    refs = field.get("referenceTo")
    out["referenceTo"] = [r for r in refs if objects.is_name(r)] if isinstance(refs, list) else []
    values = field.get("picklistValues")
    if isinstance(values, list) and values:
        out["picklistValues"] = [
            {k: v.get(k) for k in _PICKLIST_KEYS} for v in values if isinstance(v, dict)]
    return out


def _describe(sobject: str, data: object) -> Described:
    """The :class:`Described` of one describe answer."""
    raw = data.get("fields") if isinstance(data, dict) else None
    fields = [f for f in raw if isinstance(f, dict)] if isinstance(raw, list) else []
    by_name = {str(f["name"]): f for f in fields if objects.is_name(f.get("name"))}
    kept = [str(f["name"]) for f in fields if objects.field_kept(f)]
    keyset = objects.keyset_field(by_name)
    if keyset is not None and keyset not in kept:
        keyset = None
    first = ["Id"] if keyset in (None, "Id") else ["Id", str(keyset)]
    ordered = [*first, *(n for n in kept if n not in first)] if "Id" in kept else []
    return Described(
        sobject=sobject,
        fields=tuple(ordered),
        keyset=keyset if ordered else None,
        has_is_deleted="IsDeleted" in by_name,
        defs=tuple(_field_def(f) for f in fields if objects.field_kept(f)),
        secret_fields=sum(1 for f in fields if objects.secret_field(f)),
        secret_field_names=tuple(sorted(
            str(f["name"]) for f in fields
            if objects.secret_field(f) and objects.is_name(f.get("name")))),
    )


def _rows(data: object) -> list[dict[str, Any]]:
    """The rows of a query answer, each with a valid ``Id``, and with no
    ``attributes`` (a row's own URL, which the adapter never follows)."""
    raw = data.get("records") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    rows: list[dict[str, Any]] = []
    dropped = 0
    for item in raw:
        if not isinstance(item, dict) or not soql.is_record_id(item.get("Id")):
            dropped += 1
            continue
        rows.append({k: v for k, v in item.items() if k != "attributes"})
    if dropped:
        _log.warning("crm_sources.salesforce.rows_without_id", count=dropped)
    return rows


def _sort_order(row: Mapping[str, Any]) -> float:
    """The ``SortOrder`` of a stage row. A row with none sorts last."""
    value = row.get("SortOrder")
    if isinstance(value, bool) or not isinstance(value, int | float):
        return float("inf")
    return float(value)


def _label(value: object) -> str:
    """A short, printable copy of a label of the describe."""
    spaced = " ".join(str(value or "").split())
    return "".join(ch for ch in spaced if ch.isprintable())[:_LABEL_CHARS]


# ── The adapter ─────────────────────────────────────────────────────────────


class SalesforceSource:
    """The Salesforce mirror adapter for one org. It reads and never writes.

    ``credential`` is the stored credential of the API-11 connection.
    ``refresh`` gives the fresh one (§4.1). ``budget`` is the most calls this
    instance may send, the calls left of the 24-hour spend (§4.5). ``now`` is
    the clock of the refresh rule. A test passes its own.

    An entity of this adapter is a Salesforce object name, such as
    ``Account`` or ``Invoice__c``, or that name after ``module:``.
    """

    provider = "salesforce"

    def __init__(
        self,
        credential: SourceCredential,
        *,
        refresh: Refresh,
        budget: int,
        now: Clock = utcnow,
    ) -> None:
        if isinstance(budget, bool) or not isinstance(budget, int) or budget < 0:
            raise ValueError("budget must be a whole number, zero or more")
        self._credential = credential
        self._refresh = refresh
        self._budget = budget
        self._now = now
        self._calls = 0
        self._api_used: int | None = None
        self._api_max: int | None = None
        # One request at a time for one org (§4.5).
        self._lock = asyncio.Lock()
        self._described: dict[str, Described] = {}
        # The names that ``discover`` kept, and the code of each it skipped.
        self._kept: frozenset[str] | None = None
        self._skipped: dict[str, str] = {}
        self._page_rows: dict[str, int] = {}
        self._groups: dict[tuple[str, str, tuple[str, ...], tuple[str, ...]], tuple[tuple[str, ...], ...]] = {}
        #: Rows that a further field group did not return. They keep the
        #: fields of the first group only (§4.3), and the status counts them.
        self.rows_partial = 0

    def __repr__(self) -> str:
        return f"SalesforceSource(calls={self._calls}, budget={self._budget})"

    # ── State the caller reads ──────────────────────────────────────────────

    @property
    def credential(self) -> SourceCredential:
        """The current credential. A refresh replaces it."""
        return self._credential

    @property
    def credits_used(self) -> int:
        """The API calls that this instance sent. A retry counts."""
        return self._calls

    @property
    def api_usage(self) -> tuple[int, int] | None:
        """``(used, daily limit)`` of the last ``Sforce-Limit-Info``, or ``None``."""
        if self._api_used is None or self._api_max is None:
            return None
        return self._api_used, self._api_max

    async def credits_remaining(self) -> int | None:
        """The calls left of the daily limit, from the last answer. No call."""
        usage = self.api_usage
        return None if usage is None else max(usage[1] - usage[0], 0)

    # ── 1, 2 and 9. Consent, refresh and revoke ─────────────────────────────

    def consent_url(self, *, scopes: Sequence[str], state: str) -> str:
        """The consent runs in the API-11 connection, never here (§3)."""
        raise SourceError("The Salesforce consent runs in the API connection")

    async def finish_consent(
        self, *, params: Mapping[str, str], scopes: Sequence[str],
    ) -> SourceCredential:
        """The consent runs in the API-11 connection, never here (§3)."""
        raise SourceError("The Salesforce consent runs in the API connection")

    async def refresh(self) -> SourceCredential:
        """The credential from the injected ``refresh``. ``None`` stops the
        run with ``disconnected``. ``NeedsReconnect`` goes to the caller."""
        fresh = await self._refresh()
        if fresh is None:
            raise SalesforceStop("disconnected")
        self._credential = fresh
        return fresh

    async def revoke(self) -> bool:
        """False, and nothing is sent. The token belongs to the API-11
        connection, and only its disconnect revokes it (§3)."""
        return False

    # ── The host and the one door ───────────────────────────────────────────

    def _origin(self, credential: SourceCredential) -> str:
        """``https://`` plus the checked host of *credential*, else
        :class:`UntrustedHost`. The host comes from the credential only."""
        origin = credential.provider_meta.get(META_API_DOMAIN)
        host = origin.removeprefix("https://") if isinstance(origin, str) else ""
        if not host or host == origin or suffix_host(host, SALESFORCE.host_suffix) is None:
            raise UntrustedHost("The Salesforce host is not a host of the API connection")
        return f"https://{host}"

    def _check_budget(self) -> None:
        """Refuse the next call before it leaves (SA7)."""
        if self._calls + 1 > self._budget:
            raise BudgetExhausted(
                "The Salesforce call budget is spent", used=self._calls, budget=self._budget)
        used, most = self._api_used, self._api_max
        if used is not None and most and (most - used) * 100 < most * LIMIT_LEFT_PERCENT:
            raise BudgetExhausted(
                "Salesforce has less than 20 percent of its daily limit left",
                used=self._calls, budget=self._budget)

    def _note_limits(self, headers: httpx.Headers) -> None:
        found = _LIMIT_INFO.search(headers.get("Sforce-Limit-Info", ""))
        if found is not None:
            self._api_used, self._api_max = int(found.group(1)), int(found.group(2))

    async def _usable(self) -> SourceCredential:
        """The credential, refreshed first when it ends within five minutes."""
        if needs_refresh(self._credential, self._now()):
            return await self.refresh()
        return self._credential

    async def _call(
        self,
        make_url: Callable[[str], str],
        *,
        cap: int,
        total_s: float,
        sobject: str | None,
    ) -> Any:
        """One GET, and its JSON. The ONE door of the adapter.

        *make_url* builds the URL from the checked origin. *sobject* names
        the object of the call: a refusal of Salesforce then skips that
        object. With ``None``, a refusal stops the run. A 401 calls
        ``refresh`` once and sends once more. A second 401 stops the run
        with ``session_invalid`` (SA9). An answer that fills *cap* raises
        :class:`_Cut`.
        """
        async with self._lock:
            for attempt in (1, 2):
                self._check_budget()
                credential = await self._usable()
                url = make_url(self._origin(credential))
                if not soql.fits(url):
                    if sobject is None:
                        raise SalesforceStop("url_too_long")
                    raise SalesforceObjectSkipped(sobject, "url_too_long")
                self._calls += 1
                answer = await self._get(url, credential.access_token, cap, total_s, sobject)
                self._note_limits(answer.headers)
                if answer.status_code == 401:
                    if attempt == 1:
                        await self.refresh()
                        continue
                    raise SalesforceStop("session_invalid")
                return self._parse(answer, sobject)
        raise SalesforceStop("session_invalid")  # pragma: no cover - the loop returns or raises

    @staticmethod
    async def _get(
        url: str, token: str, cap: int, total_s: float, sobject: str | None,
    ) -> outbound_guard.Answer:
        """The one request. The token goes in a header only."""
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
        try:
            return await outbound_guard.request_https(
                "GET", url, headers=headers, max_bytes=cap, total_s=total_s)
        except outbound_guard.OutboundRefused as exc:
            if exc.reason == "timeout" and sobject is not None:
                raise SalesforceObjectSkipped(sobject, "timeout") from None
            code = "redirect" if exc.reason.startswith("redirect") else "egress_refused"
            raise SalesforceStop(code) from None
        except httpx.HTTPError:
            raise SalesforceStop("transport_error") from None

    @staticmethod
    def _parse(answer: outbound_guard.Answer, sobject: str | None) -> Any:
        coding = answer.headers.get("content-encoding", "").strip().lower()
        if coding not in ("", "identity"):
            raise SalesforceStop("encoded")
        status = answer.status_code
        if not answer.is_success:
            code = _error_code(answer.body) or f"http_{status}"
            if code in STOP_CODES or status >= 500 or status == 429:
                _log.warning("crm_sources.salesforce.stop", code=code, status=status)
                raise SalesforceStop(code)
            if sobject is None:
                raise SalesforceStop(code)
            _log.info("crm_sources.salesforce.object_skipped", sobject=sobject, code=code)
            raise SalesforceObjectSkipped(sobject, code)
        if answer.cut:
            raise _Cut()
        try:
            return json.loads(answer.body)
        except (ValueError, UnicodeDecodeError, RecursionError):
            if sobject is not None:
                raise SalesforceObjectSkipped(sobject, "bad_answer") from None
            raise SalesforceStop("bad_answer") from None

    # ── Objects ─────────────────────────────────────────────────────────────

    def _object(self, entity: str) -> str:
        """The object name of *entity*, or an error before any request.

        A name off the shape raises ``ValueError``. A denied or excluded name
        raises :class:`SalesforceObjectSkipped`. After :meth:`discover`, a
        name that it did not keep is skipped with its code."""
        sobject = entity.removeprefix("module:") if isinstance(entity, str) else entity
        if not isinstance(sobject, str) or not objects.is_name(sobject):
            raise ValueError("The entity is not a Salesforce object name")
        named = objects.name_skip(sobject)
        if named is not None:
            raise SalesforceObjectSkipped(sobject, named)
        if self._kept is not None and sobject not in self._kept:
            raise SalesforceObjectSkipped(sobject, self._skipped.get(sobject, "not_discovered"))
        return sobject

    async def discover(self) -> dict[str, Any]:
        """The objects that the mirror reads, and each skip with its code.

        ONE call, ``GET /sobjects``. METADATA ONLY. The describe of each
        object comes later, in :meth:`list_field_defs` or the first read, so
        a skipped object costs no call (§4.2)."""
        try:
            data = await self._call(
                lambda origin: f"{origin}{_BASE}/sobjects",
                cap=DESCRIBE_CAP, total_s=DESCRIBE_TOTAL_S, sobject=None)
        except _Cut:
            raise SalesforceStop("answer_too_large") from None
        raw = data.get("sobjects") if isinstance(data, dict) else None
        entries = [e for e in raw if isinstance(e, dict)] if isinstance(raw, list) else []
        kept: list[dict[str, Any]] = []
        skipped: list[dict[str, str]] = []
        bad_names = 0
        for entry in entries:
            code = objects.object_skip(entry)
            name = entry.get("name")
            if code is None:
                kept.append({"name": name, "label": _label(entry.get("label")),
                             "custom": entry.get("custom") is True})
            elif isinstance(name, str) and objects.is_name(name):
                skipped.append({"name": name, "code": code})
            else:
                bad_names += 1
        self._kept = frozenset(str(o["name"]) for o in kept)
        self._skipped = {s["name"]: s["code"] for s in skipped}
        _log.info("crm_sources.salesforce.discovered", objects=len(kept),
                  skipped=len(skipped), bad_names=bad_names)
        return {
            "provider": self.provider,
            "api_version": API_VERSION,
            "objects": kept,
            "skipped": skipped,
            "bad_names": bad_names,
            "api_usage": self.api_usage,
        }

    async def described(self, entity: str) -> Described:
        """The describe of one object, read once for each instance."""
        sobject = self._object(entity)
        found = self._described.get(sobject)
        if found is not None:
            return found
        try:
            data = await self._call(
                lambda origin: f"{origin}{_BASE}/sobjects/{soql.name(sobject)}/describe",
                cap=DESCRIBE_CAP, total_s=DESCRIBE_TOTAL_S, sobject=sobject)
        except _Cut:
            raise SalesforceObjectSkipped(sobject, "describe_too_large") from None
        found = _describe(sobject, data)
        self._described[sobject] = found
        return found

    async def list_field_defs(self, entity: str) -> list[dict[str, Any]]:
        """The definition of each field that the mirror selects (§4.2)."""
        return [dict(d) for d in (await self.described(entity)).defs]

    async def list_pipelines(self, entity: str) -> list[dict[str, Any]]:
        """The stages of ``Opportunity``, from ``OpportunityStage``. ``[]``
        for any other object. The rows come sorted by ``SortOrder``."""
        if self._object(entity) != "Opportunity":
            return []
        text = soql.select(STAGE_FIELDS, "OpportunityStage", limit=PAGE_ROWS)
        data = await self._query("query", text, sobject="OpportunityStage")
        rows = _rows(data)
        rows.sort(key=_sort_order)
        return rows

    async def _query(self, endpoint: str, text: str, *, sobject: str | None) -> Any:
        """One query. A cut answer skips the object (or stops the run)."""
        try:
            return await self._call(
                _query_url(endpoint, text),
                cap=QUERY_CAP, total_s=QUERY_TOTAL_S, sobject=sobject)
        except _Cut:
            if sobject is None:
                raise SalesforceStop("answer_too_large") from None
            raise SalesforceObjectSkipped(sobject, "page_too_large") from None

    # ── The plan of the field groups (§4.3) ─────────────────────────────────

    def _plan(
        self, d: Described, endpoint: str, base_where: tuple[str, ...], fields: tuple[str, ...],
    ) -> tuple[tuple[str, ...], ...]:
        """The field groups of a keyset read. Group 1 holds ``Id``, the
        keyset field and the first fields. Each URL passes the 12,000-byte
        test in its worst case: the longest cursor, and
        :data:`MULTI_PAGE_ROWS` ids in each further group."""
        key = (d.sobject, endpoint, base_where, fields)
        found = self._groups.get(key)
        if found is not None:
            return found
        keyset = str(d.keyset)
        origin = self._origin(self._credential)
        clause = soql.keyset_clause(
            keyset, None if keyset == "Id" else _SAMPLE_TIME, _SAMPLE_ID)
        where = (*base_where, *(c for c in (clause,) if c))

        def first_url(chosen: Sequence[str], rows: int) -> str:
            return soql.query_url(origin, endpoint, soql.select(
                chosen, d.sobject, where=where, order=soql.order_by(keyset), limit=rows),
                version=API_VERSION)

        def more_url(chosen: Sequence[str]) -> str:
            return soql.query_url(origin, endpoint, soql.select(
                chosen, d.sobject, where=(soql.ids_clause([_SAMPLE_ID] * MULTI_PAGE_ROWS),)),
                version=API_VERSION)

        lead = ("Id",) if keyset == "Id" else ("Id", keyset)
        rest = [f for f in fields if f not in lead]
        if soql.fits(first_url([*lead, *rest], PAGE_ROWS)):
            groups: tuple[tuple[str, ...], ...] = ((*lead, *rest),)
        else:
            groups = _pack(lead, rest, lambda c: first_url(c, MULTI_PAGE_ROWS), more_url)
        self._groups[key] = groups
        return groups

    # ── 4 and 5. Changed and deleted records ────────────────────────────────

    async def _read_plan(self, entity: str) -> Described:
        d = await self.described(entity)
        if not d.fields:
            raise SalesforceObjectSkipped(d.sobject, "no_id")
        if d.keyset is None:
            raise SalesforceObjectSkipped(d.sobject, "no_keyset")
        return d

    @staticmethod
    def _read_endpoint(d: Described) -> tuple[str, tuple[str, ...]]:
        """``queryAll`` with ``IsDeleted = false`` for Task and Event, so the
        archived activities come too (§4.3). ``query`` for every other one."""
        if d.sobject in objects.QUERY_ALL_OBJECTS and d.has_is_deleted:
            return "queryAll", ("IsDeleted = false",)
        return "query", ()

    async def list_changed(
        self, entity: str, cursor: SourceCursor | None = None,
    ) -> SourcePage:
        """One page of an object, in keyset order, from *cursor*.

        The cursor holds the keyset time of the last row in ``since`` and
        its id in ``page_token``. It survives a restart, because it holds no
        query locator. ``SourceCursor(since=t)`` with no id reads from ``t``,
        that second included. ``next_cursor`` is ``None`` when the object
        ends."""
        d = await self._read_plan(entity)
        endpoint, base_where = self._read_endpoint(d)
        return await self._keyset_page(d, endpoint, base_where, d.fields, cursor)

    async def list_deleted(
        self, entity: str, cursor: SourceCursor | None = None,
    ) -> SourcePage:
        """One page of the deleted rows of an object: ``queryAll`` with
        ``IsDeleted = true`` and the same keyset (§4.4). An object with no
        ``IsDeleted`` field is skipped with ``no_delete_feed``."""
        d = await self._read_plan(entity)
        if not d.has_is_deleted:
            raise SalesforceObjectSkipped(d.sobject, "no_delete_feed")
        lead = ("Id",) if d.keyset == "Id" else ("Id", str(d.keyset))
        return await self._keyset_page(d, "queryAll", ("IsDeleted = true",), lead, cursor)

    @staticmethod
    def _cursor_parts(d: Described, cursor: SourceCursor | None) -> tuple[datetime | None, str | None]:
        """The time and the last id of a stored cursor, each checked again.
        A cursor off its shape skips the object with ``bad_cursor``."""
        if cursor is None:
            return None, None
        after = cursor.page_token
        if after is not None and not soql.is_record_id(after):
            raise SalesforceObjectSkipped(d.sobject, "bad_cursor")
        if d.keyset == "Id":
            return None, after
        since = cursor.since
        if since is not None and since.tzinfo is None:
            raise SalesforceObjectSkipped(d.sobject, "bad_cursor")
        if since is None and after is not None:
            raise SalesforceObjectSkipped(d.sobject, "bad_cursor")
        return since, after

    async def _keyset_page(
        self,
        d: Described,
        endpoint: str,
        base_where: tuple[str, ...],
        fields: tuple[str, ...],
        cursor: SourceCursor | None,
    ) -> SourcePage:
        keyset = str(d.keyset)
        since, after = self._cursor_parts(d, cursor)
        groups = self._plan(d, endpoint, base_where, fields)
        clause = soql.keyset_clause(keyset, since, after)
        where = (*base_where, *(c for c in (clause,) if c))
        rows_n = self._page_rows.get(
            d.sobject, PAGE_ROWS if len(groups) == 1 else MULTI_PAGE_ROWS)
        while True:
            text = soql.select(
                groups[0], d.sobject, where=where, order=soql.order_by(keyset), limit=rows_n)
            try:
                data = await self._call(
                    _query_url(endpoint, text),
                    cap=QUERY_CAP, total_s=QUERY_TOTAL_S, sobject=d.sobject)
            except _Cut:
                if rows_n <= MIN_PAGE_ROWS:
                    raise SalesforceObjectSkipped(d.sobject, "page_too_large") from None
                rows_n = max(MIN_PAGE_ROWS, rows_n // 2)
                self._page_rows[d.sobject] = rows_n
                continue
            break
        rows = _rows(data)
        if len(groups) > 1 and rows:
            await self._fill(d.sobject, endpoint, groups[1:], rows)
        records = tuple(
            SourceRecord(
                entity=d.sobject,
                ext_id=str(row["Id"]),
                modified_at=None if keyset == "Id" else soql.parse_time(row.get(keyset)),
                fields=row,
            )
            for row in rows
        )
        done = isinstance(data, dict) and data.get("done") is True
        if not rows or (done and len(rows) < rows_n):
            return SourcePage(records=records, next_cursor=None)
        last = rows[-1]
        last_time = None if keyset == "Id" else soql.parse_time(last.get(keyset))
        if keyset != "Id" and last_time is None:
            raise SalesforceObjectSkipped(d.sobject, "bad_keyset_value")
        next_cursor = SourceCursor(since=last_time, page_token=str(last["Id"]))
        if (last_time, str(last["Id"])) == (since, after):
            raise SalesforceObjectSkipped(d.sobject, "no_progress")
        return SourcePage(records=records, next_cursor=next_cursor)

    async def _read_ids(
        self, sobject: str, endpoint: str, group: tuple[str, ...], ids: Sequence[str],
        base_where: tuple[str, ...] = (),
    ) -> tuple[dict[str, dict[str, Any]], set[str]]:
        """The rows of *ids* for one field group, and the ids that did not come.

        The ids go in chunks that pass the URL test. A chunked answer
        (``done`` false) asks again for the ids it left out. It never
        follows ``nextRecordsUrl``. An answer that fills its cap asks again
        with half the ids."""
        found: dict[str, dict[str, Any]] = {}
        missing: set[str] = set()
        queue = list(ids)
        chunk = len(queue)
        while queue:
            part = queue[:chunk]
            text = soql.select(group, sobject, where=(*base_where, soql.ids_clause(part)))
            if not soql.fits(soql.query_url(
                    self._origin(self._credential), endpoint, text, version=API_VERSION)):
                if chunk <= 1:
                    raise SalesforceObjectSkipped(sobject, "url_too_long")
                chunk = max(1, chunk // 2)
                continue
            try:
                data = await self._call(
                    _query_url(endpoint, text),
                    cap=QUERY_CAP, total_s=QUERY_TOTAL_S, sobject=sobject)
            except _Cut:
                if chunk > 1:
                    chunk = max(1, chunk // 2)
                    continue
                missing.update(part)
                queue = queue[len(part):]
                continue
            # Salesforce answers an 18-character Id. A caller can ask with the
            # 15-character form, which is the first 15 characters of it.
            wanted = set(part)
            got = []
            for row in _rows(data):
                rid = str(row["Id"])
                asked = rid if rid in wanted else rid[:15]
                if asked in wanted:
                    found[asked] = row
                    got.append(row)
            left = [i for i in part if i not in found]
            more = isinstance(data, dict) and data.get("done") is False
            queue = queue[len(part):]
            if more and got:
                queue = left + queue
            else:
                missing.update(left)
        return found, missing

    async def _fill(
        self, sobject: str, endpoint: str, groups: Sequence[tuple[str, ...]],
        rows: list[dict[str, Any]],
    ) -> None:
        """Add the fields of each further group to *rows*, by ``Id``."""
        by_id = {str(r["Id"]): r for r in rows}
        partial: set[str] = set()
        for group in groups:
            found, missing = await self._read_ids(sobject, endpoint, group, list(by_id))
            for rid, extra in found.items():
                by_id[rid].update({k: v for k, v in extra.items() if k in group and k != "Id"})
            partial.update(missing)
        if partial:
            self.rows_partial += len(partial)
            _log.warning("crm_sources.salesforce.rows_partial", sobject=sobject, count=len(partial))

    # ── 12. Records by ids ──────────────────────────────────────────────────

    async def list_by_ids(
        self, entity: str, ext_ids: Sequence[str], *, any_state: bool = False,
    ) -> tuple[SourceRecord, ...]:
        """The rows of at most :data:`IDS_PER_CALL` ids. An id that does not
        come back is absent. An id off its shape raises ``ValueError``, and
        nothing is sent. ``any_state`` changes nothing here: a SOQL read hides
        no record for its approval state."""
        if len(ext_ids) > IDS_PER_CALL:
            raise ValueError(f"list_by_ids takes at most {IDS_PER_CALL} ids")
        ids = list(dict.fromkeys(soql.record_id(i) for i in ext_ids))
        # One record asked in both forms comes once, under its long form.
        long_forms = {i[:15] for i in ids if len(i) == 18}
        ids = [i for i in ids if len(i) == 18 or i not in long_forms]
        d = await self._read_plan(entity)
        if not ids:
            return ()
        endpoint, base_where = self._read_endpoint(d)
        origin = self._origin(self._credential)

        def by_ids_url(chosen: Sequence[str]) -> str:
            return soql.query_url(origin, endpoint, soql.select(
                chosen, d.sobject,
                where=(*base_where, soql.ids_clause([_SAMPLE_ID] * IDS_PER_CALL))),
                version=API_VERSION)

        rest = [f for f in d.fields if f != "Id"]
        groups = _pack(("Id",), rest, by_ids_url, by_ids_url)
        found, _ = await self._read_ids(d.sobject, endpoint, groups[0], ids, base_where)
        rows = [found[i] for i in ids if i in found]
        if len(groups) > 1 and rows:
            await self._fill(d.sobject, endpoint, groups[1:], rows)
        keyset = str(d.keyset)
        return tuple(
            SourceRecord(
                entity=d.sobject,
                ext_id=str(row["Id"]),
                modified_at=None if keyset == "Id" else soql.parse_time(row.get(keyset)),
                fields=row,
            )
            for row in rows
        )

    # ── The id walk (MIR-1c, §4.4) ──────────────────────────────────────────

    async def list_ids(
        self, entity: str, cursor: SourceCursor | None = None,
    ) -> SourcePage:
        """One page of the ids of an object, for the id walk of the deletes.

        ``SELECT Id ... ORDER BY Id ASC LIMIT 2000``. Task and Event read
        through ``queryAll`` with ``IsDeleted = false``, as
        :meth:`list_changed` reads them. The cursor holds the last id in
        ``page_token``. A record of the page holds its ``Id`` only.
        ``next_cursor`` is ``None`` when the walk ends."""
        d = await self._read_plan(entity)
        endpoint, base_where = self._read_endpoint(d)
        after = cursor.page_token if cursor is not None else None
        if after is not None and not soql.is_record_id(after):
            raise SalesforceObjectSkipped(d.sobject, "bad_cursor")
        clause = soql.keyset_clause("Id", None, after)
        text = soql.select(
            ("Id",), d.sobject, where=(*base_where, *(c for c in (clause,) if c)),
            order=soql.order_by("Id"), limit=PAGE_ROWS)
        data = await self._query(endpoint, text, sobject=d.sobject)
        rows = _rows(data)
        records = tuple(
            SourceRecord(entity=d.sobject, ext_id=str(r["Id"]), modified_at=None,
                         fields={"Id": str(r["Id"])})
            for r in rows)
        done = isinstance(data, dict) and data.get("done") is True
        if not rows or (done and len(rows) < PAGE_ROWS):
            return SourcePage(records=records, next_cursor=None)
        last = str(rows[-1]["Id"])
        if last == after:
            raise SalesforceObjectSkipped(d.sobject, "no_progress")
        return SourcePage(records=records, next_cursor=SourceCursor(page_token=last))

    # ── 10. Counts ──────────────────────────────────────────────────────────

    async def count_records(self, entity: str) -> int | None:
        """``SELECT COUNT()`` of one object. ``None`` when Salesforce gives no
        number or refuses the count. A stop still stops the run."""
        sobject = self._object(entity)
        endpoint, where = (
            ("queryAll", ("IsDeleted = false",)) if sobject in objects.QUERY_ALL_OBJECTS
            else ("query", ()))
        try:
            data = await self._query(
                endpoint, soql.select(("COUNT()",), sobject, where=where), sobject=sobject)
        except SalesforceObjectSkipped:
            return None
        total = data.get("totalSize") if isinstance(data, dict) else None
        if isinstance(total, bool) or not isinstance(total, int) or total < 0:
            return None
        return total

    # ── 6. Users ────────────────────────────────────────────────────────────

    async def list_users(self) -> list[SourceRecord]:
        """Every user, page by page by ``Id``. Each page is one call, so the
        budget can stop the read. Then no part list is returned."""
        out: list[SourceRecord] = []
        after: str | None = None
        while True:
            clause = soql.keyset_clause("Id", None, after)
            text = soql.select(
                USER_FIELDS, "User", where=tuple(c for c in (clause,) if c),
                order=soql.order_by("Id"), limit=PAGE_ROWS)
            data = await self._query("query", text, sobject=None)
            rows = _rows(data)
            out.extend(
                SourceRecord(entity="User", ext_id=str(r["Id"]),
                             modified_at=soql.parse_time(r.get("LastModifiedDate")), fields=r)
                for r in rows)
            done = isinstance(data, dict) and data.get("done") is True
            if not rows or (done and len(rows) < PAGE_ROWS):
                return out
            last = str(rows[-1]["Id"])
            if last == after:
                raise SalesforceStop("no_progress")
            after = last

    # ── 7 and 11. The deep link and the deal roles ──────────────────────────

    def deep_link(self, entity: str, ext_id: str) -> str:
        """The record on the org's own host. An id off its shape raises
        ``ValueError``."""
        soql.name(entity.removeprefix("module:"))
        return f"{self._origin(self._credential)}/{soql.record_id(ext_id)}"

    async def list_deal_contact_roles(self, deal_ext_id: str) -> list[tuple[str, str | None]]:
        """Not in MIR-1a. The mapping of MIR-3 reads the contact roles."""
        raise SourceError("The Salesforce mirror reads no deal contact roles in MIR-1a")


def _query_url(endpoint: str, text: str) -> Callable[[str], str]:
    """The URL builder of one query, for :meth:`SalesforceSource._call`."""
    def build(origin: str) -> str:
        return soql.query_url(origin, endpoint, text, version=API_VERSION)
    return build


def _pack(
    lead: Sequence[str],
    rest: Sequence[str],
    first_url: Callable[[Sequence[str]], str],
    more_url: Callable[[Sequence[str]], str],
) -> tuple[tuple[str, ...], ...]:
    """Split the fields into groups, each of whose URL passes the test.

    Group 1 starts with *lead* and takes fields in order while
    *first_url* fits. Each further group starts with ``Id`` and takes fields
    while *more_url* fits."""
    groups: list[tuple[str, ...]] = []
    current = list(lead)
    i = 0
    while i < len(rest) and soql.fits(first_url([*current, rest[i]])):
        current.append(rest[i])
        i += 1
    groups.append(tuple(current))
    while i < len(rest):
        current = ["Id"]
        while i < len(rest) and soql.fits(more_url([*current, rest[i]])):
            current.append(rest[i])
            i += 1
        if len(current) == 1:
            raise ValueError("a field name does not fit in a query URL")
        groups.append(tuple(current))
    return tuple(groups)


__all__ = [
    "MULTI_PAGE_ROWS",
    "PAGE_ROWS",
    "STOP_CODES",
    "Described",
    "SalesforceObjectSkipped",
    "SalesforceSource",
    "SalesforceStop",
    "redact_queries",
]
