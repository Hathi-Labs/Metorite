"""The HTTP client of the BC reader (§3.8.15.2 to §3.8.15.4).

The reader sends GET only. Each call opens one ``httpx.AsyncClient`` with
one connection, so the NTLM handshake of ``windows`` stays on one kept
connection, and no call waits on the pool of another call.

- **Timeouts.** 5 s to connect, 15 s to read, 5 s to write, 5 s for the pool.
  One call has a total deadline of ``call_deadline_s`` (25 s).
- **Retries.** Only a connect error, a connect timeout, 429, 502, 503 and
  504. At most 2 tries again. The waits are 0.5 s and 1 s, each times a
  random factor from 0.8 to 1.2. ``Retry-After`` replaces the computed wait.
  The reader tries again only when more than the wait and 6 s stay in the
  deadline.
- **Paging.** ``$top=<cap + 1>`` and ``Prefer: odata.maxpagesize=100``. The
  reader follows ``@odata.nextLink`` for 10 pages at most. ``api_scan``, the
  read of ``bc_totals`` and ``bc_document_lines``, has no ``$top``. It asks for
  500 rows a page and follows 100 pages at most. A link must keep
  the scheme, the host and the port, and point to the resource of page 1.
  The reader compares the paths that httpx sends, decoded once, with ASCII
  letters in lower case. Only the query may change. A link with a raw ``\\``
  in its path, or a link to a page that the read has read already, is refused.
- **The mode detect.** ``api/v2.0/companies`` first. A 404 or a 405 makes the
  reader read ``ODataV4/Company``.

The log keeps the code, the status and the path. It never keeps a header, a
query or a body.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

import httpx

from tally_bridge.bc.reader import query as q
from tally_bridge.bc.reader.auth import BasicSignIn, FixedSignIn, NegotiateSignIn, SignIn
from tally_bridge.bc.reader.errors import (
    BcAuth,
    BcBusy,
    BcDown,
    BcError,
    BcForbidden,
    BcNotFound,
    BcPageMissing,
    BcServiceOff,
    BcTimeout,
    BcTls,
    BcUnreadable,
)
from tally_bridge.bc.reader.tls import context_for, is_tls_error

log = logging.getLogger("tally_bridge.bc.reader")

#: §3.8.15.2 "Timeouts".
TIMEOUT = httpx.Timeout(connect=5.0, read=15.0, write=5.0, pool=5.0)
#: §3.8.15.2 "Retries".
TRIES_AGAIN = 2
WAITS_S = (0.5, 1.0)
JITTER = (0.8, 1.2)
DEADLINE_MARGIN_S = 6.0
RETRY_STATUSES = frozenset({429, 502, 503, 504})
#: §3.8.15.2 "Paging".
PAGE_SIZE = 100
MAX_PAGES = 10
#: The page limit of ``api_scan`` only: 50,000 rows. The larger page keeps the
#: number of round trips small, because the deadline of a call does not grow.
SCAN_PAGE_SIZE = 500
SCAN_MAX_PAGES = 100
#: §3.8.15.4 "The first connect".
COMPANY_SELECT = "id,name,displayName,systemVersion"
#: §3.8.15.6 "The health": one read of ``companies`` with ``$top=1``, with the
#: 5 s limit of the link poll, and the result kept for 30 s. The budget is
#: under ``DEADLINE_MARGIN_S``, so the check never tries again.
HEALTH_BUDGET_S = 5.0
HEALTH_TTL_S = 30.0

MODES = ("api", "odata")


class BcSettings(Protocol):
    """The settings that the reader reads. ``Settings`` and ``LiveSettings`` fit."""

    bc_url: str
    bc_instance: str
    bc_auth: str
    bc_tls: str
    bc_cert_sha256: str
    bc_mode: str
    max_rows: int
    call_deadline_s: float


@dataclass(frozen=True)
class Page:
    """At most ``cap`` rows. ``more`` is true when BC holds more. ``next_row``
    is the first row past the cap, when the reader saw it."""

    rows: list[dict[str, Any]]
    more: bool
    next_row: dict[str, Any] | None = None


@dataclass(frozen=True)
class Scan:
    """The end of an ``api_scan``. ``complete`` is true only when BC sent its
    last page. Else ``cut_by`` is ``pages`` or ``time``."""

    rows_read: int
    complete: bool
    cut_by: str | None = None


@dataclass(frozen=True)
class Detected:
    """The result of the mode detect, or of a read of the companies."""

    mode: str
    version: str | None
    companies: list[dict[str, str]] = field(default_factory=list)
    more: bool = False


def retry_after_s(value: str | None, now: datetime) -> float | None:
    """The wait of a ``Retry-After`` header, in seconds or as an HTTP date."""
    if not value:
        return None
    text = value.strip()
    if text.isdigit():
        return float(int(text))
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - now).total_seconds())


def _status_error(status: int, path: str, service: str | None) -> BcError:
    detail = f"HTTP {status} on {path}"
    if status == 401:
        return BcAuth(detail)
    if status == 403:
        return BcForbidden(detail)
    if status == 404:
        return BcPageMissing(detail, service=service) if service else BcNotFound(detail)
    if status == 405:
        return BcServiceOff(detail)
    if status in RETRY_STATUSES:
        return BcBusy(detail)
    # 400 and any status that §3.8.15.2 does not name: never tried again.
    return BcUnreadable(detail)


class BcClient:
    """Reads one BC server instance. The settings are read on each call."""

    def __init__(
        self,
        settings: BcSettings,
        sign_in: SignIn,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: httpx.Timeout = TIMEOUT,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[float, float], float] = random.uniform,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._settings = settings
        self._sign_in = sign_in
        self._transport = transport
        self._timeout = timeout
        self._sleep = sleep
        self._jitter = jitter
        self._clock = clock
        self._now = now
        #: ``api``, ``odata`` or None before the first connect.
        self.mode: str | None = settings.bc_mode or None
        self.version: str | None = None
        #: The last health check: the clock time and the result (BC-OP-4b).
        self._health: tuple[float, bool] | None = None
        #: The one health probe in flight. Each caller waits on it with its
        #: own limit, so a short caller never cancels it (BC-OP-4b).
        self._health_task: asyncio.Task[bool] | None = None
        #: The server and the instance that ``mode`` and the health belong to.
        self._place = (settings.bc_url, settings.bc_instance)

    def __repr__(self) -> str:
        return f"BcClient(url={self._settings.bc_url!r}, mode={self.mode!r})"

    # -- the public reads -------------------------------------------------

    async def detect(self) -> Detected:
        """The first connect of §3.8.15.4. It sets ``mode`` and ``version``."""
        return await self._within_deadline(self._detect)

    async def companies(self) -> Detected:
        """The companies of the server. In ``api`` mode, a 404 detects again."""
        return await self._within_deadline(self._companies)

    async def api_rows(
        self,
        company_id: str,
        entity: str,
        *,
        filter: str | None = None,
        select: str | None = None,
        orderby: str | None = None,
        cap: int | None = None,
        budget_s: float | None = None,
    ) -> Page:
        """Rows of an API v2.0 entity of one company.

        *budget_s* is a shorter deadline for this read than ``call_deadline_s``.
        A budget of 6 s or less gets no retry, because a retry needs more
        than the wait and ``DEADLINE_MARGIN_S`` left in the deadline."""

        async def work(deadline: float) -> Page:
            path = q.api_path(self._settings.bc_instance, company_id, entity)
            return await self._rows(path, filter, select, orderby, cap, deadline, service=None)

        return await self._within_deadline(work, budget_s)

    async def api_scan(
        self,
        company_id: str,
        entity: str,
        each: Callable[[list[dict[str, Any]]], None],
        *,
        child_of: tuple[str, str] | None = None,
        filter: str | None = None,
        select: str | None = None,
        budget_s: float | None = None,
    ) -> Scan:
        """Read ALL rows of an API v2.0 entity, and give each page to *each*.

        With *child_of* ``(parent entity, parent id)``, it reads the rows of
        *entity* under that one parent. A deadline that passes after the first
        page gives ``complete`` false. Before the first page it is
        ``BcTimeout``. Any other error goes up, so a part never looks whole."""
        pages = rows_read = 0

        async def work(deadline: float) -> bool:
            nonlocal pages, rows_read
            instance = self._settings.bc_instance
            if child_of is None:
                path = q.api_path(instance, company_id, entity)
            else:
                path = q.api_child_path(instance, company_id, *child_of, entity)
            has_next = False
            query = q.query_string(filter=filter, select=select)
            async with aclosing(
                self._pages(path, query, deadline, None, SCAN_MAX_PAGES, SCAN_PAGE_SIZE)
            ) as found:
                async for value, has_next in found:  # noqa: B007
                    each(value)
                    pages += 1
                    rows_read += len(value)
            return has_next

        try:
            cut = await self._within_deadline(work, budget_s)
        except BcTimeout:
            if not pages:
                raise
            return Scan(rows_read, False, "time")
        return Scan(rows_read, not cut, "pages" if cut else None)

    async def odata_rows(
        self,
        company_name: str,
        service: str,
        *,
        filter: str | None = None,
        select: str | None = None,
        orderby: str | None = None,
        cap: int | None = None,
    ) -> Page:
        """Rows of an OData V4 service of one company. A 404 is ``bc_page_missing``."""

        async def work(deadline: float) -> Page:
            path = q.odata_path(self._settings.bc_instance, company_name, service)
            return await self._rows(path, filter, select, orderby, cap, deadline, service=service)

        return await self._within_deadline(work)

    async def is_up(self) -> bool:
        """The state of BC for the link poll, ``/health`` and the tray (§3.8.15.6).

        One read of ``companies`` with ``$top=1`` and a 5 s budget. The
        result is kept for 30 s, so each poll does not load the BC server. A
        wrong key, a refused certificate and any other error read as down.
        The log keeps the code, and the setup Test says why."""
        self._follow_place()
        held = self._health
        if held is not None and self._clock() - held[0] < HEALTH_TTL_S:
            return held[1]
        task = self._health_task
        loop = asyncio.get_running_loop()
        if task is None or task.done() or task.get_loop() is not loop:
            task = loop.create_task(self._health_check(self._place))
            self._health_task = task
        # A caller with a shorter limit, such as the tray, may stop waiting.
        # The probe goes on, and its end writes the cache for the next call.
        return await asyncio.shield(task)

    async def _health_check(self, place: tuple[str, str]) -> bool:
        try:
            await self._within_deadline(self._probe, HEALTH_BUDGET_S)
            up = True
        except BcError as exc:
            log.info("bc health: down, %s", exc.code)
            up = False
        except Exception as exc:  # a health check never raises
            log.warning("bc health: down, %s", type(exc).__name__)
            up = False
        if place == self._place:  # a result for an old server is not kept
            self._health = (self._clock(), up)
        return up

    def _follow_place(self) -> None:
        """Forget the mode, the version and the health when the server or the
        instance of the settings changed. The settings are live, so a save on
        the setup page reaches this client with no restart."""
        place = (self._settings.bc_url, self._settings.bc_instance)
        if place != self._place:
            self._place = place
            self.mode = self._settings.bc_mode or None
            self.version = None
            self._health = None
            self._health_task = None  # the old probe asked the old place

    # -- the deadline -----------------------------------------------------

    async def _within_deadline(
        self, work: Callable[[float], Awaitable[Any]], budget_s: float | None = None
    ) -> Any:
        self._follow_place()
        self._check_place()
        budget = float(self._settings.call_deadline_s)
        if budget_s is not None:
            budget = min(budget, float(budget_s))
        deadline = self._clock() + budget
        try:
            return await asyncio.wait_for(work(deadline), budget)
        except TimeoutError:
            log.warning("bc read: bc_timeout, the deadline of %gs passed", budget)
            raise BcTimeout(f"the deadline of {budget:g}s passed") from None

    def _check_place(self) -> None:
        """No read without a server and an instance. It is ``bc_not_found``, and
        never a bare ValueError."""
        s = self._settings
        if not s.bc_url or not q.INSTANCE.match(s.bc_instance or ""):
            log.warning("bc read: bc_not_found, no server or no server instance is set")
            raise BcNotFound("no server or no server instance is set")

    def _left(self, deadline: float) -> float:
        return deadline - self._clock()

    # -- the mode detect --------------------------------------------------

    async def _detect(self, deadline: float) -> Detected:
        instance = self._settings.bc_instance
        try:
            page = await self._rows(
                q.api_companies_path(instance), None, COMPANY_SELECT, None, None, deadline
            )
        except (BcNotFound, BcServiceOff):
            page = await self._rows(
                q.odata_companies_path(instance), None, None, None, None, deadline
            )
            found = Detected("odata", None, [_odata_company(r) for r in page.rows], page.more)
        else:
            companies = [_api_company(r) for r in page.rows]
            version = next(
                (r.get("systemVersion") for r in page.rows if r.get("systemVersion")), None
            )
            found = Detected("api", str(version) if version else None, companies, page.more)
        self.mode, self.version = found.mode, found.version
        return found

    async def _companies(self, deadline: float) -> Detected:
        instance = self._settings.bc_instance
        if self.mode == "api":
            try:
                page = await self._rows(
                    q.api_companies_path(instance), None, COMPANY_SELECT, None, None, deadline
                )
            except BcNotFound:
                # A changed instance shows at once (§3.8.15.4).
                return await self._detect(deadline)
            return Detected("api", self.version, [_api_company(r) for r in page.rows], page.more)
        if self.mode == "odata":
            page = await self._rows(
                q.odata_companies_path(instance), None, None, None, None, deadline
            )
            return Detected("odata", None, [_odata_company(r) for r in page.rows], page.more)
        return await self._detect(deadline)

    async def _probe(self, deadline: float) -> None:
        """One page of one company, in the mode that the reader knows. With
        no mode yet, a 404 or a 405 of API v2.0 tries OData V4, as the detect
        does."""
        instance = self._settings.bc_instance
        mode = self.mode or self._settings.bc_mode or None
        paths = [q.api_companies_path(instance), q.odata_companies_path(instance)]
        if mode == "odata":
            paths = paths[1:]
        elif mode == "api":
            paths = paths[:1]
        base = self._settings.bc_url.rstrip("/")
        async with self._client() as client:
            for i, path in enumerate(paths):
                try:
                    answer = await self._get(
                        client, base + path + "?" + q.query_string(top=1), deadline, None
                    )
                except (BcNotFound, BcServiceOff):
                    if i == len(paths) - 1:
                        raise
                    continue
                _page(answer, path)
                return

    # -- paging -----------------------------------------------------------

    async def _rows(
        self,
        path: str,
        filter: str | None,
        select: str | None,
        orderby: str | None,
        cap: int | None,
        deadline: float,
        service: str | None = None,
    ) -> Page:
        cap = int(cap or self._settings.max_rows)
        query = q.query_string(filter=filter, select=select, orderby=orderby, top=cap + 1)
        rows: list[dict[str, Any]] = []
        more = False
        async with aclosing(
            self._pages(path, query, deadline, service, MAX_PAGES, PAGE_SIZE)
        ) as found:
            async for value, more in found:  # noqa: B007
                rows.extend(value)
                if len(rows) > cap:
                    return Page(rows[:cap], True, rows[cap])
        return Page(rows, more)

    async def _pages(
        self,
        path: str,
        query: str,
        deadline: float,
        service: str | None,
        max_pages: int,
        page_size: int,
    ) -> AsyncGenerator[tuple[list[dict[str, Any]], bool], None]:
        """The rows of each page, and whether BC named a next page. It ends
        after the last page or after *max_pages*."""
        first = url = self._settings.bc_url.rstrip("/") + path + "?" + query
        # The canonical form of each URL that this read has read already.
        read: set[tuple[bytes, tuple[tuple[str, str], ...]]] = {canonical_url(first)}
        async with self._client(page_size) as client:
            for page_no in range(1, max_pages + 1):
                answer = await self._get(client, url, deadline, service)
                value, next_link = _page(answer, path)
                yield value, bool(next_link)
                if not next_link or page_no == max_pages:
                    return
                url = self._same_place(first, url, next_link, read)
                read.add(canonical_url(url))

    def _same_place(
        self,
        first: str,
        current: str,
        next_link: str,
        read: set[tuple[bytes, tuple[tuple[str, str], ...]]] | None = None,
    ) -> str:
        """The ``nextLink``, only when it points to the resource of page 1.

        An OData or API ``nextLink`` points to the same resource as the
        request that it answers. Only the query changes, such as
        ``$skiptoken``. So the link must keep the scheme, the host and the
        port, have no user part, and have the canonical path of the first
        request of this read. The reader built that path itself, so it is the
        trusted reference. The path comes only from the joined link, never
        from its query. Both sides are the path that httpx sends, so a raw
        ``/../`` in a name cannot move the request after the check.
        """
        start = urlsplit(first)
        # IIS reads a \ in a path as a /, so a raw \ can move the request.
        raw_place = next_link.split("?", 1)[0].split("#", 1)[0]
        try:
            if "\\" in raw_place:
                raise ValueError("a \\ in the path of a nextLink")
            target = urljoin(current, next_link)
            here, there = urlsplit(self._settings.bc_url), urlsplit(target)
            same = (
                there.scheme == here.scheme
                and (there.hostname or "") == (here.hostname or "")
                and _port(there) == _port(here)
                and not there.username
                and not there.password
                # The paths that httpx SENDS, after it removes dot segments.
                and canonical_path(_sent_path(target)) == canonical_path(_sent_path(first))
            )
            # A link to a page that this read has read already loops, up to
            # MAX_PAGES. *read* holds the canonical URL of each page read.
            done = read if read is not None else {canonical_url(current)}
            again = same and canonical_url(target) in done
        except (ValueError, httpx.InvalidURL):
            same, again = False, False
        if not same:
            log.warning("bc read: bc_unreadable, a nextLink to another place on %s", start.path)
            raise BcUnreadable(f"a nextLink to another place on {start.path}")
        if again:
            log.warning("bc read: bc_unreadable, a nextLink to the same page on %s", start.path)
            raise BcUnreadable(f"a nextLink to the same page on {start.path}")
        return target

    # -- one GET, with the retries ----------------------------------------

    def _client(self, page_size: int = PAGE_SIZE) -> httpx.AsyncClient:
        s = self._settings
        host = urlsplit(s.bc_url).hostname or ""
        # One read of the credential for this client: a read that began before
        # a move never signs in with the credential of the new place.
        fixed = getattr(self._sign_in, "fixed", None)
        sign_in = fixed() if callable(fixed) else FixedSignIn(
            self._sign_in.user, self._sign_in.secret
        )
        auth: httpx.Auth
        auth = NegotiateSignIn(sign_in, host) if s.bc_auth == "windows" else BasicSignIn(sign_in)
        https = s.bc_url.lower().startswith("https://")
        return httpx.AsyncClient(
            auth=auth,
            verify=context_for(s.bc_tls, s.bc_cert_sha256) if https else True,
            timeout=self._timeout,
            transport=self._transport,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
            # A proxy setting of the machine must never carry the key elsewhere.
            trust_env=False,
            # A redirect never carries the sign-in to another place.
            follow_redirects=False,
            headers={"Accept": "application/json", "Prefer": f"odata.maxpagesize={page_size}"},
        )

    async def _get(
        self, client: httpx.AsyncClient, url: str, deadline: float, service: str | None
    ) -> httpx.Response:
        path = urlsplit(url).path
        server = urlsplit(self._settings.bc_url).hostname or ""
        last: BcError = BcDown("no try", server=server)
        for attempt in range(TRIES_AGAIN + 1):
            retry_after: float | None = None
            try:
                answer = await client.get(url)
            except httpx.ConnectTimeout:
                last = BcDown(f"connect timeout on {path}", server=server)
            except httpx.ConnectError as exc:
                if is_tls_error(exc):
                    log.warning("bc read: bc_tls on %s", path)
                    raise BcTls(f"the certificate was refused on {path}") from None
                last = BcDown(f"no connect on {path}", server=server)
            except httpx.TimeoutException:
                log.warning("bc read: bc_timeout, a read took too long on %s", path)
                raise BcTimeout(f"a read took too long on {path}") from None
            except httpx.HTTPError as exc:
                log.warning("bc read: bc_down, %s on %s", type(exc).__name__, path)
                raise BcDown(f"{type(exc).__name__} on {path}", server=server) from None
            else:
                if answer.status_code == 200:
                    return answer
                last = _status_error(answer.status_code, path, service)
                if answer.status_code not in RETRY_STATUSES:
                    log.warning("bc read: %s, HTTP %s on %s", last.code, answer.status_code, path)
                    raise last
                retry_after = retry_after_s(answer.headers.get("retry-after"), self._now())
            if attempt == TRIES_AGAIN:
                break
            wait = (
                retry_after if retry_after is not None else WAITS_S[attempt] * self._jitter(*JITTER)
            )
            if self._left(deadline) <= wait + DEADLINE_MARGIN_S:
                break
            log.info("bc read: %s on %s, try again in %.2fs", last.code, path, wait)
            await self._sleep(wait)
        log.warning("bc read: %s on %s", last.code, path)
        raise last


def _sent_path(url: str) -> bytes:
    """The path that httpx sends for this URL, before the ``?``."""
    return httpx.URL(url).raw_path.split(b"?", 1)[0]


def canonical_path(path: str | bytes) -> bytes:
    """The path decoded once, as UTF-8, with ASCII letters made lower case.

    The result is bytes. A raw form and an encoded form of the same name give
    the same bytes. A ``%`` that does not start two hex digits stays as it
    is. Only ASCII case folds, so ``ß`` never equals ``ss`` and the Kelvin
    sign never equals ``K``."""
    text = path.decode("latin-1") if isinstance(path, bytes) else path
    decoded = unquote(text, encoding="utf-8", errors="surrogateescape")
    return decoded.encode("utf-8", "surrogateescape").lower()


def canonical_url(url: str) -> tuple[bytes, tuple[tuple[str, str], ...]]:
    """The canonical path that httpx sends, and the query decoded and sorted.

    The fragment is not part of it, and an empty pair of the query (a ``&``
    at the end) adds nothing. So ``?%24top=201``, ``?$top=201#x`` and
    ``?$top=201&`` are all the same page."""
    query = urlsplit(url).query
    pairs = parse_qsl(query, keep_blank_values=True)
    return canonical_path(_sent_path(url.split("#", 1)[0])), tuple(sorted(pairs))


def _port(parts: Any) -> int:
    return parts.port or (443 if parts.scheme == "https" else 80)


def _page(answer: httpx.Response, path: str) -> tuple[list[dict[str, Any]], str | None]:
    try:
        # A number with a fraction stays a Decimal, so no digit of an amount is lost.
        body = json.loads(answer.content, parse_float=Decimal)
    except ValueError:
        body = None
    value = body.get("value") if isinstance(body, dict) else None
    if not isinstance(value, list) or not all(isinstance(r, dict) for r in value):
        log.warning("bc read: bc_unreadable, an answer with no value list on %s", path)
        raise BcUnreadable(f"an answer with no value list on {path}")
    next_link = body.get("@odata.nextLink")
    if next_link is not None and not isinstance(next_link, str):
        raise BcUnreadable(f"a nextLink that is not text on {path}")
    return value, next_link or None


def _api_company(row: dict[str, Any]) -> dict[str, str]:
    return {
        "id": str(row.get("id") or ""),
        "name": str(row.get("name") or ""),
        "display_name": str(row.get("displayName") or row.get("name") or ""),
    }


def _odata_company(row: dict[str, Any]) -> dict[str, str]:
    return {
        "id": str(row.get("Id") or ""),
        "name": str(row.get("Name") or ""),
        "display_name": str(row.get("Display_Name") or row.get("Name") or ""),
    }
