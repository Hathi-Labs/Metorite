"""The Zoho CRM read adapter for one connection (WS-53 CRM-Z1).

This is a copy of the read half of the ingestion Zoho client, and not an
import of it. That module reads global credentials, so ``crm_sources`` must not
depend on it. The old copy retires at CRM-Z11. What changed in the copy:

* **The credential and the client config come in through the constructor.**
  The base URL of every call is ``credential.api_domain``, checked against the
  allowlist in ``auth.py`` before each request.
* **One page for each call.** :meth:`ZohoSource.list_changed` and
  :meth:`ZohoSource.list_deleted` return a :class:`SourcePage` and a next
  cursor, so the sync engine can stop at a budget and resume.
* **One door for every API call.** :meth:`ZohoSource._get` counts the credits,
  refuses a call past the budget, and backs off on a rate limit.

The adapter reads and never writes. Its only POST is the OAuth token call in
``auth.py``.
"""

from __future__ import annotations

import asyncio
import math
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any

import httpx
import structlog

from gateway.crm_sources.base import (
    IDS_PER_CALL,
    BudgetExhausted,
    NeedsReconnect,
    OAuthClientConfig,
    RateLimited,
    SourceCredential,
    SourceCursor,
    SourceError,
    SourceModuleUnavailable,
    SourcePage,
    SourceRecord,
    SourceScopeError,
    UntrustedHost,
    is_plain_id,
)
from gateway.crm_sources.zoho import auth, links

_log = structlog.get_logger("gateway.crm_sources.zoho")

Sleep = Callable[[float], Awaitable[None]]

#: The record reads stay on the version the ingestion client used.
RECORDS_API_VERSION = "v2"

#: Zoho's largest page.
PER_PAGE = 200

#: The most records that Zoho serves to an offset read with no
#: ``page_token`` (CRM-Q24). A tie at one second that is wider than this
#: raises :class:`ZohoTieTooWide`, because a read past it ends early.
OFFSET_LIMIT = 2_000

#: Five tries in all, so four waits: 1, 2, 4 and 8 seconds.
MAX_TRIES = 5
MAX_BACKOFF_SECONDS = 60.0

_API_TIMEOUT = 60.0

#: Canonical entity -> Zoho module API name. The Meetings module is ``Events``
#: in the API. Field mapping is CRM-Z3 and CRM-Z4, not this table.
ZOHO_MODULES: Mapping[str, str] = MappingProxyType(
    {
        "lead": "Leads",
        "deal": "Deals",
        "contact": "Contacts",
        "company": "Accounts",
        "note": "Notes",
        "call": "Calls",
        "meeting": "Events",
        "task": "Tasks",
    }
)

#: Extra query parameters of the changed-records read, by entity (CRM-Q5).
#: Zoho hides a converted lead from the Leads list unless the call asks for
#: ``converted=both`` (v2 Get Records). Without it the mirror silently loses
#: every lead that became a contact and a deal.
_EXTRA_PARAMS: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {"lead": MappingProxyType({"converted": "both"})}
)

#: The extra parameter of a read by ids that asks whether a record still
#: exists (task 4254). Zoho's v2 "Get Records" page says that ``approved``
#: defaults to ``true``, "get only approved records". So the changed list hides
#: a record that an edit sent back into approval, and only ``both`` returns it.
_ANY_STATE_PARAMS: Mapping[str, Any] = MappingProxyType({"approved": "both"})

_RATE_LIMIT_CODE = "TOO_MANY_REQUESTS"

#: Zoho sends this header only after half of the daily credits are spent
#: (``crm_platform.md`` §5.2 item 6).
_CREDITS_HEADER = "X-API-CREDITS-REMAINING"

#: A deleted-records call costs 2 credits (§5.2 item 5). Every other call costs 1.
DELETED_CALL_COST = 2


def _with_modified_since(
    headers: dict[str, str],
    since: datetime | None,
) -> dict[str, str]:
    """Add Zoho's ``If-Modified-Since`` header, in the RFC 1123 form it wants.

    One helper because the record modules and the deleted-records endpoint
    both take the same cursor: a second copy of this formatting is a second
    place for the incremental read to quietly stop being incremental.
    """
    if since is None:
        return headers
    if since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    # Always UTC, e.g. "Tue, 01 Jan 2026 00:00:00 +0000". A Zoho time keeps
    # the offset of its tenant (+0530 on IN), and the live check covered +0000.
    since = since.astimezone(UTC)
    return {
        **headers,
        "If-Modified-Since": since.strftime("%a, %d %b %Y %H:%M:%S %z"),
    }


# ── Pipeline metadata (WS-26f f1) ───────────────────────────────────────────

#: The settings reads are a deliberate divergence from the ``v2`` path every
#: record reader here uses: ``settings/pipeline`` does not exist on v2. The
#: version is named ONCE, so a tenant that refuses it produces one reported
#: outcome (:class:`ZohoApiVersionError`) rather than a silent retry ladder
#: down the version list.
SETTINGS_API_VERSION = "v8"

#: The OAuth scopes these two reads need. The tenant's refresh token was minted
#: without them (``crm_app.md`` §7.1), so "no scope" is the EXPECTED first
#: outcome — and re-minting the token is the owner's act, which is why the
#: caller has to be able to print the exact string an owner must add.
LAYOUTS_SCOPE = "ZohoCRM.settings.layouts.READ"
PIPELINE_SCOPE = "ZohoCRM.settings.pipeline.READ"

#: The scope of the field definitions read.
FIELDS_SCOPE = "ZohoCRM.settings.fields.READ"

#: The scopes of the discovery reads (CRM-Q1). ``GET org`` and ``GET
#: settings/modules`` need one each.
ORG_SCOPE = "ZohoCRM.org.READ"
MODULES_SCOPE = "ZohoCRM.settings.modules.READ"

#: The modules that :meth:`ZohoSource.record_exists` may read (CRM-X0).
PROBE_MODULES = frozenset({"Deals", "Leads", "Contacts", "Accounts"})

#: The ``provider_meta`` key that holds the org domain name (``GET org``).
META_DOMAIN_NAME = "domain_name"

#: The modules whose layouts and fields discovery reads. These are the modules
#: the mirror models, so the profile says what the customer has changed in
#: them. Notes, Calls and Events keep a fixed shape.
DISCOVERED_MODULES: tuple[str, ...] = ("Leads", "Contacts", "Accounts", "Deals")

#: Zoho's own error codes. A scope refusal and a version refusal arrive as the
#: same 401/404 shape as any other failure, and telling them apart is the whole
#: of done-when 3 — "the token cannot see this" and "this tenant has no such
#: endpoint" are different sentences to an owner.
_SCOPE_ERROR_CODES = frozenset({"OAUTH_SCOPE_MISMATCH"})
_VERSION_ERROR_CODES = frozenset({"INVALID_URL_PATTERN", "INVALID_MODULE"})
#: A record read that Zoho refuses for the whole module (CRM-Q15). Measured on
#: a live tenant on 2026-10-15: a module the customer turned off answers the v2
#: record read with HTTP 400 ``INVALID_MODULE``. Its v8 count and field reads
#: answer ``NO_PERMISSION``. A v2 record read answers ``NO_PERMISSION`` when the
#: profile of the user who connected cannot see the module. The record reads
#: use a fixed API name, so neither code can mean a typo of ours.
_MODULE_REFUSAL_CODES = frozenset({"INVALID_MODULE", "NO_PERMISSION"})


class ZohoScopeError(SourceScopeError):
    """The refresh token was not minted with the scope this read needs."""

    def __init__(self, scope: str, detail: str = "") -> None:
        super().__init__(f"Zoho refused the read: the token lacks {scope}")
        self.scope = scope
        self.detail = detail


class ZohoModuleUnavailable(SourceModuleUnavailable):
    """The account refuses the module: it is off, or hidden from this user."""

    def __init__(self, module: str, code: str) -> None:
        super().__init__(f"Zoho refused the module {module} ({code})")
        self.module = module
        self.code = code


class ZohoApiVersionError(SourceError):
    """The tenant does not serve this endpoint on the version we ask for."""

    def __init__(self, version: str, path: str, detail: str = "") -> None:
        super().__init__(f"Zoho refused /crm/{version}/{path}")
        self.version = version
        self.path = path
        self.detail = detail


class ZohoTieTooWide(SourceError):
    """More than :data:`OFFSET_LIMIT` records share one ``Modified_Time``
    second, and Zoho sent no ``next_page_token`` (CRM-Q24).

    The keyset cannot pass such a tie, so the read pages by offset inside it.
    Zoho serves no offset past :data:`OFFSET_LIMIT`, so the next page would
    end the read as if it were whole. This error stops the read first. The
    engine counts it as ``failed`` on the entity, and keeps the cursor.
    """

    code = "tie_too_wide"

    def __init__(self, read: int) -> None:
        super().__init__(
            f"More than {OFFSET_LIMIT} Zoho records share one second, "
            f"and Zoho sent no page token ({read} read)"
        )
        self.read = read


#: A failure that must stop a discovery. Any other :class:`SourceError` costs
#: one section of the profile, and the rest goes on.
_DISCOVERY_FATAL = (NeedsReconnect, BudgetExhausted, RateLimited, UntrustedHost)


def _dict_rows(value: object) -> list[dict[str, Any]]:
    """The dict items of a JSON list, or an empty list for anything else."""
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _is_scope_refusal(response: httpx.Response) -> bool:
    """A 401 or 403 that names a missing scope, and not a dead token."""
    body = _error_body(response)
    if str(body.get("code") or "") in _SCOPE_ERROR_CODES:
        return True
    message = str(body.get("message") or "")
    return response.status_code in (401, 403) and "scope" in message.lower()


def _error_body(response: httpx.Response) -> dict[str, Any]:
    """Zoho's JSON error envelope, or an empty one for a non-JSON body."""
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


# ── Small pure helpers ──────────────────────────────────────────────────────


def _is_rate_limited(response: httpx.Response) -> bool:
    """HTTP 429, or the body code ``TOO_MANY_REQUESTS`` at any status."""
    if response.status_code == 429:
        return True
    return _error_body(response).get("code") == _RATE_LIMIT_CODE


#: A gateway error or an overloaded server. Zoho answers these when it is
#: busy, so they take the backoff of a rate limit.
_RETRY_STATUSES = frozenset({502, 503, 504})


def _backoff_seconds(response: httpx.Response | None, attempt: int) -> float:
    """``Retry-After`` when it is a finite number, else 1, 2, 4, 8. Never past 60.

    A ``nan`` must not reach the sleep, because ``asyncio.sleep(nan)`` never
    returns. So a value that is not finite, or below zero, takes the step.
    """
    step = float(2 ** (attempt - 1))
    header = response.headers.get("Retry-After", "") if response is not None else ""
    try:
        wait = float(header)
    except ValueError:
        wait = step
    if not math.isfinite(wait) or wait < 0:
        wait = step
    return min(wait, MAX_BACKOFF_SECONDS)


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


#: A generic module entity is ``module:<ApiName>`` (CRM-Q6a). The API name
#: goes into a URL path, so it must be a plain identifier.
_GENERIC_PREFIX = "module:"
_GENERIC_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,99}$")


def _module(entity: str) -> str:
    """The Zoho module API name of a canonical entity or a generic module."""
    if entity.startswith(_GENERIC_PREFIX):
        name = entity[len(_GENERIC_PREFIX):]
        if not _GENERIC_NAME.match(name):
            raise ValueError(f"{name!r} is not a Zoho module API name")
        return name
    try:
        return ZOHO_MODULES[entity]
    except KeyError:
        raise ValueError(f"Zoho has no module for the entity {entity!r}") from None


def _read_scope(entity: str) -> str:
    """The published read scope of an entity's module, for a scope refusal.

    The one rule is ``mapping.module_read_scope`` (``Sales_Orders`` gives
    ``salesorders``). A generic module that is not a standard module is a
    custom module, and takes ``ZohoCRM.modules.custom.READ``.
    """
    from gateway.crm_sources.zoho.mapping import GENERIC_STANDARD_MODULES, module_read_scope

    module = _module(entity)
    custom = entity.startswith(_GENERIC_PREFIX) and module not in GENERIC_STANDARD_MODULES
    return module_read_scope(module, custom=custom)


def _page_params(cursor: SourceCursor, extra: Mapping[str, Any]) -> dict[str, Any]:
    """``page`` and ``per_page``, or ``page_token`` and ``per_page`` with no page."""
    params: dict[str, Any] = {**extra, "per_page": PER_PAGE}
    if cursor.page_token:
        params["page_token"] = cursor.page_token
    else:
        params["page"] = cursor.page
    return params


#: The time keys of ``SourceRecord.modified_at``, in order. The old Fracktal
#: tenant sent no ``Modified_Time`` on some modules (``crm_app.md``), so
#: ``Created_Time`` stands in ON THE RECORD, for a reader. It never keys the
#: cursor: see :data:`KEYSET_FIELD`.
_CHANGED_TIME_KEYS = ("Modified_Time", "Created_Time")

#: The ONE field the keyset reads. Zoho sorts on it and applies
#: ``If-Modified-Since`` to it, so no other field may stand in. A lead created
#: in 2024 and edited last week sorts by the edit, and a cursor keyed on its
#: ``Created_Time`` would drop it as "older than since".
KEYSET_FIELD = "Modified_Time"
_DELETED_TIME_KEYS = ("deleted_time",)

#: A keyset resume asks from this much before ``since``. ``If-Modified-Since``
#: has a resolution of one second, and Zoho does not say whether its filter
#: is strict. One second back makes the rows AT ``since`` come back in both
#: cases, and the adapter drops the rows it has already returned.
_KEYSET_OVERLAP = timedelta(seconds=1)


def _more(body: Mapping[str, Any], count: int) -> tuple[bool, str | None]:
    """Whether another page exists, and Zoho's ``next_page_token`` when it sent one."""
    info = body.get("info") or {}
    if not isinstance(info, dict) or not info.get("more_records") or count == 0:
        return False, None
    token = info.get("next_page_token")
    return True, str(token) if token else None


def _offset_next(cursor: SourceCursor, body: Mapping[str, Any], count: int) -> SourceCursor | None:
    """The next page of the same query, by number or by token."""
    more, token = _more(body, count)
    if not more:
        return None
    return replace(cursor, page=cursor.page + 1, page_token=token)


def _keyset_next(
    cursor: SourceCursor,
    records: tuple[SourceRecord, ...],
    body: Mapping[str, Any],
    count: int,
) -> SourceCursor | None:
    """The next cursor of a keyset read. ``records`` is the page before the skip.

    The next read starts at the latest time on this page, at page 1, and
    carries the ids at that time. One case cannot advance: a page whose
    rows all sit at or before ``since`` on a resume, which is a tie at one
    second wider than a page. Then the cursor pages by offset inside the
    same query, and adds the new ids to ``seen_ids``.

    Zoho serves no offset past :data:`OFFSET_LIMIT` without a page token. So
    when the next page of a tie would start past that limit and Zoho sent no
    token, it raises :class:`ZohoTieTooWide` (CRM-Q24).
    """
    more, token = _more(body, count)
    if not more:
        return None
    keys = [_key_time(r) for r in records]
    if not keys or any(k is None for k in keys):
        # A row with no ``Modified_Time``: the server's order is hidden, so
        # no key is safe. Page by offset.
        return _offset_next(cursor, body, count)
    last = max(k for k in keys if k is not None)
    at_last = tuple(r.ext_id for r, k in zip(records, keys, strict=True) if k == last)
    resuming = cursor.since is not None and bool(cursor.seen_ids)
    if resuming and cursor.since is not None and last <= cursor.since:
        if token is None and cursor.page * PER_PAGE >= OFFSET_LIMIT:
            raise ZohoTieTooWide(cursor.page * PER_PAGE)
        seen = tuple(dict.fromkeys(cursor.seen_ids + at_last))
        return replace(cursor, page=cursor.page + 1, page_token=token, seen_ids=seen)
    return SourceCursor(since=last, page=1, page_token=None, seen_ids=at_last)


def _request_since(cursor: SourceCursor) -> datetime | None:
    """The ``If-Modified-Since`` to send. A keyset resume reads ``since`` again."""
    if cursor.since is not None and cursor.seen_ids:
        return cursor.since - _KEYSET_OVERLAP
    return cursor.since


def _key_time(record: SourceRecord) -> datetime | None:
    """The keyset time of a record: its ``Modified_Time``, and nothing else."""
    return _parse_time(record.fields.get(KEYSET_FIELD))


def _unseen(cursor: SourceCursor, records: tuple[SourceRecord, ...]) -> tuple[SourceRecord, ...]:
    """Drop what a keyset resume returned before: rows older than ``since``,
    and the ``seen_ids`` at ``since``, both by ``Modified_Time``. A row with
    no ``Modified_Time`` is kept, because no other time says where it sorts."""
    since = cursor.since
    if since is None or not cursor.seen_ids:
        return records
    seen = set(cursor.seen_ids)
    kept: list[SourceRecord] = []
    for r in records:
        key = _key_time(r)
        if key is None or key > since or (key == since and r.ext_id not in seen):
            kept.append(r)
    return tuple(kept)


def _row_time(row: Mapping[str, Any], time_keys: tuple[str, ...]) -> datetime | None:
    for key in time_keys:
        parsed = _parse_time(row.get(key))
        if parsed is not None:
            return parsed
    return None


def _records(entity: str, rows: object, time_keys: tuple[str, ...]) -> tuple[SourceRecord, ...]:
    if not isinstance(rows, list):
        return ()
    out: list[SourceRecord] = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        out.append(
            SourceRecord(
                entity=entity,
                ext_id=str(row["id"]),
                modified_at=_row_time(row, time_keys),
                fields=row,
            )
        )
    skipped = len(rows) - len(out)
    if skipped:
        _log.warning("crm_sources.zoho.rows_without_id", entity=entity, count=skipped)
    return tuple(out)


# ── The adapter ─────────────────────────────────────────────────────────────


class ZohoSource:
    """The Zoho CRM adapter. It satisfies :class:`gateway.crm_sources.base.CrmSource`.

    ``transport`` lets a test put an ``httpx.MockTransport`` under every call.
    ``sleep`` is the wait of the backoff. ``credit_budget`` is the most API
    calls this instance may send. ``None`` means no limit.
    """

    provider = "zoho"

    def __init__(
        self,
        client_config: OAuthClientConfig,
        credential: SourceCredential | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Sleep = asyncio.sleep,
        credit_budget: int | None = None,
        clock: auth.Clock = auth.utcnow,
    ) -> None:
        if credit_budget is not None and credit_budget < 0:
            raise ValueError("credit_budget must be zero or more")
        self._config = client_config
        self._credential = credential
        self._transport = transport
        self._sleep = sleep
        self._clock = clock
        self.credit_budget = credit_budget
        self._credits_used = 0
        # The last ``X-API-CREDITS-REMAINING``. ``None`` until Zoho sends one.
        self._credits_left: int | None = None
        # Single flight: one refresh at a time on this instance. A call that
        # waited re-checks the expiry, so N calls at expiry send ONE token
        # request. ``_dead`` keeps a NeedsReconnect, so the waiters do not each
        # ask again about a dead token.
        self._refresh_lock = asyncio.Lock()
        self._dead: NeedsReconnect | None = None

    # ── State the caller reads ──────────────────────────────────────────────

    @property
    def credential(self) -> SourceCredential | None:
        """The current credential. A refresh replaces it, and the caller stores it."""
        return self._credential

    @property
    def credits_used(self) -> int:
        """API calls sent by this instance. A token call adds nothing."""
        return self._credits_used

    # ── 1. Consent ──────────────────────────────────────────────────────────

    def consent_url(self, *, scopes: Sequence[str], state: str) -> str:
        return auth.consent_url(self._config, scopes=scopes, state=state)

    async def finish_consent(
        self,
        *,
        params: Mapping[str, str],
        scopes: Sequence[str],
        read_granted_scopes: bool = False,
    ) -> SourceCredential:
        """Finish the consent from the query of Zoho's redirect.

        Zoho sends ``code``, ``accounts-server`` and ``location``, or ``error``
        when the admin refused. The caller has checked ``state`` already.
        *read_granted_scopes* (FLOW-1) goes to ``auth.exchange_code``. Only
        the API connect turns it on, so the CRM keeps its asked scopes.
        """
        if params.get("error"):
            refused = auth.safe_code(params.get("error"))
            raise SourceError(f"Zoho consent was refused ({refused})")
        code = params.get("code") or ""
        accounts_server = params.get("accounts-server") or ""
        if not code or not accounts_server:
            raise SourceError("The Zoho redirect has no code or no accounts-server")
        self._credential = await auth.exchange_code(
            self._config,
            code=code,
            accounts_server=accounts_server,
            scopes=scopes,
            location=params.get("location") or None,
            transport=self._transport,
            clock=self._clock,
            read_granted_scopes=read_granted_scopes,
        )
        self._dead = None
        return self._credential

    # ── 2. Refresh ──────────────────────────────────────────────────────────

    async def refresh(self) -> SourceCredential:
        """Refresh now, inside the single-flight lock."""
        async with self._refresh_lock:
            return await self._refresh_locked()

    async def _refresh_locked(self) -> SourceCredential:
        if self._dead is not None:
            raise NeedsReconnect(str(self._dead))
        try:
            self._credential = await auth.refresh(
                self._config,
                self._connected(),
                transport=self._transport,
                clock=self._clock,
            )
        except NeedsReconnect as exc:
            self._dead = exc
            raise
        return self._credential

    # ── 9. Revoke ───────────────────────────────────────────────────────────

    async def revoke(self) -> bool:
        """Revoke the refresh token at Zoho. True when Zoho confirms."""
        return await auth.revoke(self._config, self._connected(), transport=self._transport)

    async def _fresh_credential(self) -> SourceCredential:
        """The credential, refreshed first when it expires within five minutes."""
        credential = self._connected()
        if self._dead is None and not auth.needs_refresh(credential, self._clock()):
            return credential
        async with self._refresh_lock:
            credential = self._connected()
            if self._dead is not None or auth.needs_refresh(credential, self._clock()):
                credential = await self._refresh_locked()
        return credential

    def _connected(self) -> SourceCredential:
        if self._credential is None:
            raise SourceError("This Zoho source has no credential. Connect first")
        return self._credential

    # ── The one door for an API call ────────────────────────────────────────

    async def _get(
        self,
        path: str,
        *,
        params: Mapping[str, Any],
        since: datetime | None = None,
        cost: int = 1,
    ) -> httpx.Response:
        """One GET to ``api_domain``, with credits, the budget and the backoff.

        ``cost`` is the credits of one request. A retry costs it again.
        """
        credential = self._connected()
        self._check_budget(cost)
        auth.check_api_domain(auth.meta(credential, auth.META_API_DOMAIN))
        credential = await self._fresh_credential()
        base = auth.check_api_domain(auth.meta(credential, auth.META_API_DOMAIN))
        headers = _with_modified_since(
            {"Authorization": f"Zoho-oauthtoken {credential.access_token}"},
            since,
        )
        reason = ""
        for attempt in range(1, MAX_TRIES + 1):
            # Each request that leaves costs a credit, a retry included.
            self._spend_credit(cost)
            r, reason = await self._send_once(f"{base}{path}", path, headers, params)
            if r is not None:
                self._note_credits_left(r)
            if r is not None and not reason:
                return r
            if attempt == MAX_TRIES:
                break
            wait = _backoff_seconds(r, attempt)
            _log.warning(
                "crm_sources.zoho.backoff",
                path=path,
                reason=reason,
                attempt=attempt,
                wait=wait,
            )
            await self._sleep(wait)
        if reason == "rate limit":
            raise RateLimited(
                f"Zoho still refused {path} after {MAX_TRIES} tries (rate limit)",
                tries=MAX_TRIES,
            )
        raise SourceError(f"Zoho did not answer {path} after {MAX_TRIES} tries ({reason})")

    async def _send_once(
        self,
        url: str,
        path: str,
        headers: Mapping[str, str],
        params: Mapping[str, Any],
    ) -> tuple[httpx.Response | None, str]:
        """One GET. The reason is empty for an answer the caller can use.

        A timeout, a 502, 503 or 504, and a rate limit give a reason, and the
        caller backs off. Any other transport error raises
        :class:`SourceError` at once. Its message names the error type, and
        never the request, because the request carries the token.
        """
        try:
            async with httpx.AsyncClient(
                timeout=_API_TIMEOUT,
                transport=self._transport,
            ) as http:
                r = await http.get(url, headers=dict(headers), params=dict(params))
        except httpx.TimeoutException:
            return None, "timeout"
        except httpx.TransportError as exc:
            raise SourceError(
                f"The request to Zoho for {path} failed ({type(exc).__name__})"
            ) from exc
        if _is_rate_limited(r):
            return r, "rate limit"
        if r.status_code in _RETRY_STATUSES:
            return r, f"HTTP {r.status_code}"
        return r, ""

    def _note_credits_left(self, r: httpx.Response) -> None:
        """Keep ``X-API-CREDITS-REMAINING`` when it is a whole number."""
        raw = r.headers.get(_CREDITS_HEADER, "").strip()
        if raw.isdigit():
            self._credits_left = int(raw)

    def _check_budget(self, cost: int = 1) -> None:
        """Refuse the next call before it leaves when it would pass the budget."""
        budget = self.credit_budget
        if budget is not None and self._credits_used + cost > budget:
            raise BudgetExhausted(
                f"The Zoho credit budget of {budget} is spent",
                used=self._credits_used,
                budget=budget,
            )

    def _spend_credit(self, cost: int = 1) -> None:
        self._check_budget(cost)
        self._credits_used += cost

    @staticmethod
    def _raise_for_status(r: httpx.Response, path: str) -> None:
        if r.is_success:
            return
        code = auth.safe_code(_error_body(r).get("code"))
        detail = f" ({code})" if code else ""
        raise SourceError(f"Zoho answered HTTP {r.status_code} on {path}{detail}")

    async def _page(
        self,
        entity: str,
        path: str,
        cursor: SourceCursor | None,
        extra: Mapping[str, Any],
        *,
        keyset: bool,
        cost: int = 1,
    ) -> SourcePage:
        cursor = cursor or SourceCursor()
        since = _request_since(cursor) if keyset else cursor.since
        r = await self._get(
            path, params=_page_params(cursor, extra), since=since, cost=cost,
        )
        # 204 = nothing there; 304 = nothing changed since the cursor.
        if r.status_code in (204, 304):
            return SourcePage(records=(), next_cursor=None)
        if _is_scope_refusal(r):
            raise ZohoScopeError(
                _read_scope(entity), str(_error_body(r).get("message") or "")[:200],
            )
        code = str(_error_body(r).get("code") or "")
        if r.status_code != 401 and not r.is_success and code in _MODULE_REFUSAL_CODES:
            raise ZohoModuleUnavailable(_module(entity), code)
        self._raise_for_status(r, path)
        body = _error_body(r)
        rows = body.get("data") or []
        count = len(rows) if isinstance(rows, list) else 0
        if not keyset:
            records = _records(entity, rows, _DELETED_TIME_KEYS)
            return SourcePage(records=records, next_cursor=_offset_next(cursor, body, count))
        records = _records(entity, rows, _CHANGED_TIME_KEYS)
        return SourcePage(
            records=_unseen(cursor, records),
            next_cursor=_keyset_next(cursor, records, body, count),
        )

    # ── 4 and 5. Changed and deleted records ────────────────────────────────

    async def list_changed(
        self,
        entity: str,
        cursor: SourceCursor | None = None,
    ) -> SourcePage:
        """One page of the records changed since ``cursor.since``. A KEYSET read.

        The rows come sorted by ``Modified_Time`` ascending. The next cursor
        does not say "page 2". It says "from the latest ``Modified_Time`` on
        this page, page 1", and it carries the ids at that exact time
        (``seen_ids``). The caller may stop at its budget and resume hours
        later with that cursor.

        Why not an offset. With "page 2", an edit to a row that was already
        read moves it to the end and shifts every later row up one place. The
        row at the page edge is then skipped for good, and the watermark of
        the engine moves past it. A keyset does not move when the rows before
        it change.

        Ties. Many rows can share one second. The resume asks from one second
        before ``since`` and drops the rows older than ``since`` and the
        ``seen_ids`` at ``since``, so it returns each row once. When a whole
        page sits at one second, the keyset cannot pass it. Then the cursor
        pages by offset inside that second (with ``page_token`` when Zoho
        sends one), and an edit inside such a tie can still shift it. That is
        the one window left, and it needs more than 200 rows with one
        ``Modified_Time``.

        The keyset reads ``Modified_Time`` only, because Zoho sorts and
        filters on it. A tenant can hide that field (the old Fracktal tenant
        sends only ``Created_Time`` on Leads, Accounts, Contacts and Notes,
        and no time on Deals). Then the read pages by offset, and
        ``Created_Time`` fills ``SourceRecord.modified_at`` for a reader and
        never keys the cursor. With no ``Modified_Time``, a resumed read can
        still skip a row when an edit shifts the offsets, which is the gap of
        plain offset paging. The engine slice (CRM-Z5) owns a reconcile for
        such a tenant. An edited row comes back on a later page, so the caller
        dedupes by ``ext_id``.
        """
        module = _module(entity)
        return await self._page(
            entity,
            f"/crm/{RECORDS_API_VERSION}/{module}",
            cursor,
            {"sort_by": "Modified_Time", "sort_order": "asc", **_EXTRA_PARAMS.get(entity, {})},
            keyset=True,
        )

    async def list_deleted(
        self,
        entity: str,
        cursor: SourceCursor | None = None,
        *,
        kind: str = "all",
    ) -> SourcePage:
        """One page of the records Zoho DELETED — ``GET /crm/v2/{module}/deleted``.

        A record removed in Zoho simply stops appearing in the changed list, so
        an incremental pull can never see it: the only honest way to propagate
        a Zoho delete is to ask for the tombstones. ``kind`` is Zoho's ``type``
        filter — ``all`` (default), ``recycle`` (still restorable) or
        ``permanent``. ``cursor.since`` is sent as ``If-Modified-Since``.

        This read pages by offset. The endpoint takes no sort, so it has no
        key to page on. A new delete can repeat a row, and the caller dedupes
        it. A restore from the recycle bin REMOVES a tombstone, and that
        shifts the offsets, so a read resumed after a pause can skip a
        tombstone. The adapter cannot close that gap alone. The engine slice
        (CRM-Z5) owns it, with a re-read from the cursor or a reconcile.
        """
        module = _module(entity)
        return await self._page(
            entity,
            f"/crm/{RECORDS_API_VERSION}/{module}/deleted",
            cursor,
            {"type": kind},
            keyset=False,
            cost=DELETED_CALL_COST,
        )

    # ── 6. Users ────────────────────────────────────────────────────────────

    async def list_users(self) -> list[SourceRecord]:
        """Every user, page by page (``per_page=200``) until ``more_records`` ends.

        Each page is one call, so the credit budget can stop the read. Then
        :class:`BudgetExhausted` is raised and no part list is returned.
        """
        path = f"/crm/{RECORDS_API_VERSION}/users"
        out: list[SourceRecord] = []
        page = 1
        while True:
            r = await self._get(
                path,
                params={"type": "AllUsers", "page": page, "per_page": PER_PAGE},
            )
            if r.status_code in (204, 304):
                break
            self._raise_for_status(r, path)
            body = _error_body(r)
            rows = body.get("users")
            out.extend(_records("user", rows, _CHANGED_TIME_KEYS))
            info = body.get("info") or {}
            if not isinstance(info, dict) or not info.get("more_records") or not rows:
                break
            page += 1
        return out

    # ── 3. Field definitions and pipelines ──────────────────────────────────

    async def _settings_json(
        self,
        path: str,
        params: dict[str, Any],
        *,
        scope: str,
    ) -> dict[str, Any]:
        """One settings GET, with the two refusals it can produce named."""
        r = await self._get(f"/crm/{SETTINGS_API_VERSION}/{path}", params=params)
        if r.status_code in (204, 304):
            return {}
        body = _error_body(r)
        code = str(body.get("code") or "")
        message = str(body.get("message") or "")[:200]
        if code in _SCOPE_ERROR_CODES or (
            r.status_code in (401, 403) and "scope" in message.lower()
        ):
            raise ZohoScopeError(scope, message)
        if code in _VERSION_ERROR_CODES or r.status_code == 404:
            raise ZohoApiVersionError(SETTINGS_API_VERSION, path, message)
        self._raise_for_status(r, path)
        return body

    async def list_field_defs(self, entity: str) -> list[dict[str, Any]]:
        """The field definitions of one module — ``GET settings/fields?module=…``."""
        body = await self._settings_json(
            "settings/fields",
            {"module": _module(entity)},
            scope=FIELDS_SCOPE,
        )
        fields = body.get("fields")
        return list(fields) if isinstance(fields, list) else []

    async def list_deal_layouts(self) -> list[dict[str, Any]]:
        """The Deals module's layouts — ``GET settings/layouts?module=Deals``.

        Two things come out of one read: the ``layout_id`` the pipeline call
        needs, and the Stage field's ``pick_list_values``, which is where a
        per-stage ``probability`` lives when the tenant exposes one at all.
        """
        body = await self._settings_json(
            "settings/layouts",
            {"module": "Deals"},
            scope=LAYOUTS_SCOPE,
        )
        layouts = body.get("layouts")
        return list(layouts) if isinstance(layouts, list) else []

    async def list_deal_pipelines(self, layout_id: str) -> list[dict[str, Any]]:
        """The pipelines configured on one Deals layout, with their stages.

        ⚠️ The response key is read tolerantly (``pipeline`` is what the API
        documents, ``pipelines`` is what some versions return) because getting
        it wrong reads as "this tenant has no pipelines" — indistinguishable
        from the honest empty answer, and the caller writes nothing on either.
        Tolerance here is not a retry ladder: it is one response, parsed twice.
        """
        body = await self._settings_json(
            "settings/pipeline",
            {"layout_id": layout_id},
            scope=PIPELINE_SCOPE,
        )
        for key in ("pipeline", "pipelines"):
            found = body.get(key)
            if isinstance(found, list):
                return list(found)
        return []

    async def list_pipelines(self, entity: str) -> list[dict[str, Any]]:
        """The pipelines of an entity. In Zoho only deals have pipelines.

        It reads the Deals layouts, then the pipelines of each layout. Each
        pipeline row gains ``layout_id`` so the caller knows where it came from.
        """
        if entity != "deal":
            return []
        out: list[dict[str, Any]] = []
        for layout in await self.list_deal_layouts():
            layout_id = str(layout.get("id") or "") if isinstance(layout, dict) else ""
            if not layout_id:
                continue
            for pipeline in await self.list_deal_pipelines(layout_id):
                if isinstance(pipeline, dict):
                    out.append({**pipeline, "layout_id": layout_id})
        return out

    # ── 10. The record count ────────────────────────────────────────────────

    async def count_records(self, entity: str) -> int | None:
        """The number of records of one module, for the progress estimate.

        ``GET /crm/v8/{module}/actions/count``. One credit. ``None`` when
        Zoho gives no number, so the caller shows no estimate and reads on.
        """
        module = _module(entity)
        path = f"/crm/{SETTINGS_API_VERSION}/{module}/actions/count"
        r = await self._get(path, params={})
        if r.status_code in (204, 304):
            return 0
        self._raise_for_status(r, path)
        count = _error_body(r).get("count")
        return count if isinstance(count, int) and count >= 0 else None

    # ── 11. Deal contact roles (CRM-Q5) ─────────────────────────────────────

    async def list_deal_contact_roles(self, deal_ext_id: str) -> list[tuple[str, str | None]]:
        """The contacts on one deal: ``GET /crm/v2/Deals/{id}/Contact_Roles``.

        One credit. Each row is a contact, with its role in ``Contact_Role``,
        a plain name or an object that holds ``name``. A row with no id is
        dropped. An empty answer (204) is an empty list.
        """
        if not deal_ext_id.isalnum():
            raise SourceError("The deal id is not a plain id")
        path = f"/crm/{RECORDS_API_VERSION}/Deals/{deal_ext_id}/Contact_Roles"
        r = await self._get(path, params={})
        if r.status_code in (204, 304):
            return []
        if _is_scope_refusal(r):
            raise ZohoScopeError("ZohoCRM.modules.deals.READ")
        self._raise_for_status(r, path)
        out: list[tuple[str, str | None]] = []
        for row in _dict_rows(_error_body(r).get("data")):
            contact = str(row.get("id") or "").strip()
            if not contact:
                continue
            role = row.get("Contact_Role")
            if isinstance(role, dict):
                role = role.get("name")
            out.append((contact, str(role).strip() or None if role else None))
        return out

    # ── 11b. Stage history (CRX 1b, task 5884) ──────────────────────────────

    async def list_stage_history(self, deal_ext_id: str) -> list[dict[str, Any]]:
        """The stages one deal was in: ``GET /crm/v2/Deals/{id}/Stage_History``.

        The raw rows, in the order of Zoho. One credit a page. An empty answer
        (204) is an empty list. ⚠️ No live account has confirmed the shape of
        a row yet. The caller reads ``Stage`` and the time of it, and checks
        them (``routes/crm/zoho_history.py``).
        """
        if not is_plain_id(deal_ext_id):
            raise SourceError("The deal id is not a plain id")
        path = f"/crm/{RECORDS_API_VERSION}/Deals/{deal_ext_id}/Stage_History"
        out: list[dict[str, Any]] = []
        page = 1
        while True:
            r = await self._get(path, params={"page": page, "per_page": PER_PAGE})
            if r.status_code in (204, 304):
                return out
            if _is_scope_refusal(r):
                raise ZohoScopeError("ZohoCRM.modules.deals.READ")
            self._raise_for_status(r, path)
            body = _error_body(r)
            rows = _dict_rows(body.get("data"))
            out += rows
            if not _more(body, len(rows))[0]:
                return out
            page += 1

    # ── 12. Records by id (CRM-Q23b) ────────────────────────────────────────

    async def list_by_ids(
        self, entity: str, ext_ids: Sequence[str], *, any_state: bool = False,
    ) -> tuple[SourceRecord, ...]:
        """The records of these ids: ``GET /crm/v2/{module}?ids=a,b,c``.

        One credit for each call, through :meth:`_get`. A probe on a live
        tenant on 2026-10-16 returned exactly the three records it asked for.
        Zoho's documents cap one call at :data:`IDS_PER_CALL` ids, and this
        method refuses more. An id Zoho does not return is absent from the
        answer, and so is any record that the call did not ask for. A 204 is
        an empty answer. The refusals are the ones of :meth:`list_changed`.
        With ``any_state``, a row that was not asked for and a 304 are errors.

        ``any_state`` (task 4254) also asks for the records that Zoho hides
        from a plain read: the unapproved ones, and the converted leads. The
        caller deletes what the answer lacks, so a 200 with no ``data`` list
        is an error there, and never an empty answer. So is an answer that
        lacks a record and says ``more_records`` (task 6467).
        """
        ids = [str(i) for i in ext_ids]
        if not ids:
            return ()
        if len(ids) > IDS_PER_CALL:
            raise ValueError(f"A read by ids takes at most {IDS_PER_CALL} ids")
        if not all(is_plain_id(i) for i in ids):
            raise SourceError("An id is not a plain id")
        module = _module(entity)
        path = f"/crm/{RECORDS_API_VERSION}/{module}"
        params: dict[str, Any] = {"ids": ",".join(ids)}
        if any_state:
            params |= {**_EXTRA_PARAMS.get(entity, {}), **_ANY_STATE_PARAMS}
        r = await self._get(path, params=params)
        # A 304 answers a conditional read, and this read is none. In any
        # state the caller deletes what the answer lacks, so a 304 is an error.
        if r.status_code == 204 or (r.status_code == 304 and not any_state):
            return ()
        if r.status_code == 304:
            raise SourceError(f"Zoho answered {path} with 304 to a read with no condition")
        if _is_scope_refusal(r):
            raise ZohoScopeError(
                _read_scope(entity), str(_error_body(r).get("message") or "")[:200],
            )
        code = str(_error_body(r).get("code") or "")
        if r.status_code != 401 and not r.is_success and code in _MODULE_REFUSAL_CODES:
            raise ZohoModuleUnavailable(module, code)
        self._raise_for_status(r, path)
        wanted = set(ids)
        rows = _error_body(r).get("data")
        if any_state and not isinstance(rows, list):
            raise SourceError(f"Zoho answered {path} with no list of records")
        records = _records(entity, rows, _CHANGED_TIME_KEYS)
        if any_state and len(records) != len(rows):
            raise SourceError(f"Zoho answered {path} with a row that has no id")
        # Task 6467: an answer that says it is cut proves no record gone.
        info = _error_body(r).get("info")
        if (
            any_state and len(records) < len(wanted)
            and isinstance(info, dict) and info.get("more_records")
        ):
            raise SourceError(f"Zoho answered {path} with a part of the records")
        # A row that nobody asked for says that Zoho did not apply ``ids``. Such
        # an answer proves no record gone.
        if any_state and any(rec.ext_id not in wanted for rec in records):
            raise SourceError(f"Zoho answered {path} with a record that was not asked for")
        return tuple(rec for rec in records if rec.ext_id in wanted)

    # ── 3b. Discovery (CRM-Q1) ──────────────────────────────────────────────

    async def read_org(self) -> dict[str, Any] | None:
        """``GET org``: the raw row of the account, or ``None``. One credit.

        Discovery reads it, and the consent callback reads it to compare the
        account with the one the CRM records came from (CRM-X0).
        """
        body = await self._settings_json("org", {}, scope=ORG_SCOPE)
        rows = body.get("org")
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            return rows[0]
        return None

    async def record_exists(self, module: str, ext_id: str) -> bool:
        """``GET {module}/{id}``: does this account hold the record? One credit.

        The consent callback reads one mirrored record with the new token, to
        tell the same Zoho account from another one (CRM-X0 review P1-2).
        True only for a 200 whose ``data`` names the same id. A 204 or a 404
        is False. A version refusal (``INVALID_URL_PATTERN``,
        ``INVALID_MODULE``) says nothing about the account, so it raises, as
        any other answer does, and the caller fails closed.
        """
        if module not in PROBE_MODULES or not str(ext_id).isdigit():
            raise SourceError("A record read needs a known module and a numeric id")
        path = f"/crm/{RECORDS_API_VERSION}/{module}/{ext_id}"
        r = await self._get(path, params={})
        if r.status_code == 204:
            return False
        code = str(_error_body(r).get("code") or "")
        if code in _VERSION_ERROR_CODES:
            raise ZohoApiVersionError(RECORDS_API_VERSION, path, code)
        if r.status_code == 404:
            return False
        if _is_scope_refusal(r):
            raise ZohoScopeError(
                f"ZohoCRM.modules.{module.lower()}.READ",
                str(_error_body(r).get("message") or "")[:200],
            )
        self._raise_for_status(r, path)
        rows = _error_body(r).get("data")
        return isinstance(rows, list) and any(
            isinstance(row, dict) and str(row.get("id")) == str(ext_id) for row in rows
        )

    async def discover(self) -> dict[str, Any]:  # noqa: C901 - one linear read of five sections
        """Read the shape of the customer's Zoho. METADATA ONLY, never a record.

        Each read goes through :meth:`_get`, so each one is counted. They are
        ``GET org`` (1), ``GET settings/modules`` (1), ``GET settings/layouts``
        and ``GET settings/fields`` for each of :data:`DISCOVERED_MODULES` (8),
        and ``GET settings/pipeline`` for each Deals layout. About 11 credits.

        The answer is raw: ``org`` (a dict or ``None``), ``modules``,
        ``layouts`` and ``fields`` (each keyed by module), ``pipelines`` (each
        row gains ``layout_id``), and ``failed``, the sections that could not be
        read. A section that fails for a reason that is not fatal is listed in
        ``failed`` and the rest goes on. A dead token, a spent budget, a
        throttle or an untrusted host stops the whole read, because the next
        call would fail the same way.
        """
        out: dict[str, Any] = {
            "org": None, "modules": [], "layouts": {}, "fields": {},
            "pipelines": [], "failed": [],
        }
        deal_layouts: list[dict[str, Any]] = []

        async def section(name: str, read: Callable[[], Awaitable[None]]) -> None:
            try:
                await read()
            except _DISCOVERY_FATAL:
                raise
            except SourceError as exc:
                _log.warning(
                    "crm_sources.zoho.discovery_section_failed",
                    section=name, error=type(exc).__name__,
                )
                if name not in out["failed"]:
                    out["failed"].append(name)

        async def read_org() -> None:
            out["org"] = await self.read_org()

        async def read_modules() -> None:
            body = await self._settings_json("settings/modules", {}, scope=MODULES_SCOPE)
            out["modules"] = _dict_rows(body.get("modules"))

        def reader(kind: str, module: str) -> Callable[[], Awaitable[None]]:
            scope = LAYOUTS_SCOPE if kind == "layouts" else FIELDS_SCOPE

            async def read() -> None:
                body = await self._settings_json(
                    f"settings/{kind}", {"module": module}, scope=scope,
                )
                found = _dict_rows(body.get(kind))
                out[kind][module] = found
                if kind == "layouts" and module == "Deals":
                    deal_layouts.extend(found)

            return read

        async def read_pipelines() -> None:
            for layout in deal_layouts:
                layout_id = str(layout.get("id") or "")
                if not layout_id:
                    continue
                for pipeline in await self.list_deal_pipelines(layout_id):
                    if isinstance(pipeline, dict):
                        out["pipelines"].append({**pipeline, "layout_id": layout_id})

        await section("org", read_org)
        await section("modules", read_modules)
        for module in DISCOVERED_MODULES:
            await section("layouts", reader("layouts", module))
            await section("fields", reader("fields", module))
        if "Deals" in out["layouts"]:
            await section("pipelines", read_pipelines)
        else:
            # No Deals layout was read, so "no pipelines" would be a guess.
            out["failed"].append("pipelines")
        return out

    # ── 7 and 8. The deep link and the credits ──────────────────────────────

    def deep_link(self, entity: str, ext_id: str) -> str:
        """The link to one record, from the credential's ``domain_name``.

        The sync stores ``domain_name`` in ``provider_meta`` after it reads
        ``GET org``. With none stored, or an entity with no tab, this raises
        :class:`SourceError`. The record wire builds its link with
        :func:`gateway.crm_sources.zoho.links.deep_link`, which returns ``None``
        in that case.
        """
        meta = self._connected().provider_meta
        url = links.deep_link(
            meta.get(auth.META_ACCOUNTS_SERVER),
            meta.get(META_DOMAIN_NAME),
            entity,
            ext_id,
        )
        if url is None:
            raise SourceError("No deep link for this record: the org domain is not known yet")
        return url

    async def credits_remaining(self) -> int | None:
        """The credits Zoho has left, from the last ``X-API-CREDITS-REMAINING``.

        Zoho sends the header only after half of the daily credits are
        spent, so ``None`` means "not reported: more than half is left"
        (§5.2 item 6).
        """
        return self._credits_left


__all__ = [
    "DELETED_CALL_COST",
    "DISCOVERED_MODULES",
    "FIELDS_SCOPE",
    "LAYOUTS_SCOPE",
    "MAX_TRIES",
    "META_DOMAIN_NAME",
    "MODULES_SCOPE",
    "OFFSET_LIMIT",
    "ORG_SCOPE",
    "PER_PAGE",
    "PIPELINE_SCOPE",
    "RECORDS_API_VERSION",
    "SETTINGS_API_VERSION",
    "ZOHO_MODULES",
    "ZohoApiVersionError",
    "ZohoModuleUnavailable",
    "ZohoScopeError",
    "ZohoSource",
    "ZohoTieTooWide",
]
