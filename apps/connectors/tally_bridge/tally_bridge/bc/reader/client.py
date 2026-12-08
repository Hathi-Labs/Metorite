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
  reader follows ``@odata.nextLink`` to the same scheme, host, port and
  instance only, for 10 pages at most.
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
import re
import time
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx

from tally_bridge.bc.reader import query as q
from tally_bridge.bc.reader.auth import BasicSignIn, NegotiateSignIn, SignIn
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
#: §3.8.15.4 "The first connect".
COMPANY_SELECT = "id,name,displayName,systemVersion"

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
    """At most ``cap`` rows. ``more`` is true when BC holds more."""

    rows: list[dict[str, Any]]
    more: bool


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
    ) -> Page:
        """Rows of an API v2.0 entity of one company."""

        async def work(deadline: float) -> Page:
            path = q.api_path(self._settings.bc_instance, company_id, entity)
            return await self._rows(path, filter, select, orderby, cap, deadline, service=None)

        return await self._within_deadline(work)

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

    # -- the deadline -----------------------------------------------------

    async def _within_deadline(self, work: Callable[[float], Awaitable[Any]]) -> Any:
        self._check_place()
        budget = float(self._settings.call_deadline_s)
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
        base = self._settings.bc_url.rstrip("/")
        url = (
            base
            + path
            + "?"
            + q.query_string(filter=filter, select=select, orderby=orderby, top=cap + 1)
        )
        rows: list[dict[str, Any]] = []
        more = False
        async with self._client() as client:
            for page_no in range(1, MAX_PAGES + 1):
                answer = await self._get(client, url, deadline, service)
                value, next_link = _page(answer, path)
                rows.extend(value)
                if len(rows) > cap:
                    more = True
                    break
                if not next_link:
                    break
                if page_no == MAX_PAGES:
                    more = True
                    break
                url = self._same_place(url, next_link, path)
        return Page(rows[:cap], more)

    def _same_place(self, current: str, next_link: str, path: str) -> str:
        """The ``nextLink``, only when it stays on this server and instance."""
        target = urljoin(current, next_link)
        here, there = urlsplit(self._settings.bc_url), urlsplit(target)
        try:
            same = (
                there.scheme == here.scheme
                and (there.hostname or "") == (here.hostname or "")
                and _port(there) == _port(here)
                and not there.username
                and not there.password
                # The raw link too: urljoin resolves the dots of a relative
                # link, and a BC server never sends a dot segment.
                and _clean_path(urlsplit(next_link).path)
                and _clean_path(there.path)
                # The first segment is the instance, the whole segment. A BC
                # instance path ignores case.
                and there.path.split("/")[1].casefold() == self._settings.bc_instance.casefold()
            )
        except (ValueError, IndexError):
            same = False
        if not same:
            log.warning("bc read: bc_unreadable, a nextLink to another place on %s", path)
            raise BcUnreadable(f"a nextLink to another place on {path}")
        return target

    # -- one GET, with the retries ----------------------------------------

    def _client(self) -> httpx.AsyncClient:
        s = self._settings
        host = urlsplit(s.bc_url).hostname or ""
        auth: httpx.Auth
        if s.bc_auth == "windows":
            auth = NegotiateSignIn(self._sign_in, host)
        else:
            auth = BasicSignIn(self._sign_in)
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
            headers={"Accept": "application/json", "Prefer": f"odata.maxpagesize={PAGE_SIZE}"},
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


#: The characters of one path segment of OData, after the reader encodes a
#: raw character: RFC 3986 ``pchar`` without ``;``, so a path parameter such
#: as ``..;`` cannot hide a dot segment.
_SEGMENT = re.compile(r"^(?:[A-Za-z0-9\-._~!$&'()*+,=:@]|%[0-9A-Fa-f]{2})*$")
#: What ``quote`` leaves as it is. A raw space or a raw character outside
#: ASCII is encoded, so a BC server that sends one in a nextLink still pages.
_SAFE = "-._~!$&'()*+,=:@%"
#: Dots that a server can fold to ``.`` after NFKC, such as the fullwidth dot.
_DOTS = str.maketrans({"\uff0e": ".", "\u3002": ".", "\uff61": ".", "\u2024": "."})
_DECODE_ROUNDS = 4


def _decoded(segment: str) -> str | None:
    """The segment, decoded until it does not change.

    None when the first round is not UTF-8 (an overlong form such as
    ``%c0%ae`` is not), or when the segment does not settle in a few rounds.
    A UTF-8 error in a later round means that the text is settled: the
    ``%`` there is a character of the name."""
    for n in range(_DECODE_ROUNDS):
        try:
            once = unquote(segment, errors="strict")
        except UnicodeDecodeError:
            return None if n == 0 else segment
        if once == segment:
            return segment
        segment = once
    return None


def _bad_text(text: str) -> bool:
    """A ``;``, a control character (NUL too), or a trailing space or dot."""
    return (
        ";" in text
        or any(unicodedata.category(ch) == "Cc" for ch in text)
        or text.endswith((" ", "."))
    )


def _clean_path(path: str) -> bool:
    """True only for a path whose segments are OData path characters, and
    whose decoded segments hold no ``.`` or ``..`` part.

    A raw ``;`` is refused. Any other raw character is encoded first. The
    check then decodes each segment, folds the dot forms of NFKC and the
    fullwidth dots, and splits it again on ``/`` and ``\\``. Such a path
    can leave the instance after the server decodes it."""
    for raw in path.split("/"):
        if ";" in raw:
            return False
        segment = quote(raw, safe=_SAFE)
        if not _SEGMENT.match(segment):
            return False
        decoded = _decoded(segment)
        if decoded is None:
            return False
        folded = unicodedata.normalize("NFKC", decoded).translate(_DOTS)
        for part in folded.replace("\\", "/").split("/"):
            if part in (".", "..") or _bad_text(part):
                return False
        if _bad_text(decoded):
            return False
    return True


def _port(parts: Any) -> int:
    return parts.port or (443 if parts.scheme == "https" else 80)


def _page(answer: httpx.Response, path: str) -> tuple[list[dict[str, Any]], str | None]:
    try:
        body = json.loads(answer.content)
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
