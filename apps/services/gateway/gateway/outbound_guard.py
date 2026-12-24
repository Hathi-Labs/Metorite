"""The gateway's ONE guard for a request to a URL that a member supplied.

WS-17 EM-T13b-2, spec ``project-docs/specs/email_app_master_plan.md``
§10.4.15. Two callers use it: the one-click unsubscribe
(``routes/email/automation/senders.py::_http_unsubscribe``) and the rule action
``CALL_WEBHOOK`` (``routes/email/automation/actions.py``). It is a leaf module
beside ``csv_export.py``, for that file's reason: it belongs to neither caller,
and a security control with two copies misses the next fix.

The rules, in order:

1. **The check.** The URL uses ``http`` or ``https`` and has a host. It has no
   user name, no password and no backslash. The guard resolves the host ONCE.
   It unwraps an IPv4-mapped IPv6 address. It refuses the URL when any address
   is multicast, reserved or not ``is_global``, or is in a range that carries
   an IPv4 address (NAT64, IPv4-compatible, IPv4-translated). It also refuses
   an address that is local to this host (review round 1). So one bad address
   in a list of public ones is enough to refuse.
2. **The pin.** The request goes to the FIRST resolved address, with the
   ``Host`` header of the URL. For ``https`` the ``sni_hostname`` extension
   carries the name, so TLS checks the certificate against the name and not
   the address. A second DNS answer (DNS rebinding) can never reach the socket.
   ``trust_env=False``, so no proxy from the environment sees the request.
3. **No redirect.** ``follow_redirects=False``, and a 3xx raises
   :class:`OutboundRefused`. A redirect target never passed the check.
4. **Caps.** 3 seconds to connect and 10 seconds in total. The total covers
   the lookup and every request of one call (:func:`deadline`). The guard
   streams the answer and keeps at most 64 KiB of it. A lookup that runs past
   the total keeps its worker thread until ``getaddrinfo`` returns, because a
   thread cannot be cancelled. That is a known limit.

A refusal raises :class:`OutboundRefused`, which names the host and a short
reason. It never holds the path or the query of the URL.

WS-8c adds :func:`mcp_client`, the client of an MCP session for a native MAF
agent (``orchestrator/_maf_mcp.py``). It is the third caller, and it keeps
rules 1 to 3. The section above :func:`mcp_client` says what it adds.
WS-STU STU-B1b-2 adds an optional :class:`AnswerBudget` to it. With one, each
answer is counted while it is read, and a cap raises :class:`AnswerTooLarge`.
A run passes none (fence: ``tests/unit/test_studio_mcp_tools.py``).

WS-LNK LNK-3b adds :func:`client_for`, the ONE function that picks the
client of an MCP row. A URL row gets :func:`mcp_client`. A ``link`` row (a
program on the customer's machine) gets the link transport of
``connections/link_transport.py``, which has no URL and no socket of its own.

WS-54 IN-8a adds :func:`request_https`, the mode of each MCP OAuth fetch
(``gateway/connections/mcp_oauth.py``). It is :func:`request` with the two MCP
rules: ``https`` only, on port 443 only.

WS-MIR MIR-1a adds a cap for each call (``crm_connectors.md`` §4.1). The
Salesforce mirror reads a describe answer and a page of records, and 64 KiB
in 10 seconds holds neither. So :func:`request_https` and :func:`send` take
keyword-only ``max_bytes`` and ``total_s``. A value past
:data:`MAX_ANSWER_CEILING` or :data:`TOTAL_CEILING_S` raises ``ValueError``
before a lookup or a socket. With a cap, :func:`send` asks for
``Accept-Encoding: identity``. Only files under ``crm_sources/salesforce/``,
the document fetch ``connections/api_discovery.py`` (API-8a S4a), the egress
seam ``connections/api_egress.py`` and the road route
``maps/openrouteservice.py`` (STU-MAPS MAPS-2) pass a cap. Fence:
``tests/unit/test_outbound_guard_cap.py``.

``_host_is_public`` and ``_is_safe_external_url`` keep the names that they had
in ``senders.py``, which imports them again.

Fence: ``tests/unit/test_email_webhook_guard.py``.
"""

from __future__ import annotations

import asyncio
import socket  # noqa: F401 - tests patch g.socket.socket (same module object)
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
from acb_common import public_address as _pa
from acb_common.url_mask import install_url_mask_filter

# Task 5154: httpx logs each request URL at INFO, and an MCP URL can hold a
# key. Each MCP client comes from this module, so its import puts the mask
# filter on the ``httpx`` logger, also in a process with no configure_logging.
# The filter on each root handler comes from configure_logging, after the
# handler exists.
install_url_mask_filter(root_handlers=False)

#: Seconds to open the connection.
CONNECT_TIMEOUT_S = 3.0
#: Seconds for the whole request, the read of the answer included.
TOTAL_TIMEOUT_S = 10.0
#: The most of an answer that the guard reads.
MAX_ANSWER_BYTES = 64 * 1024
#: The largest ``max_bytes`` that a caller may set (MIR-1a). The cap counts
#: the raw bytes of the wire, and the caller asks for no coding.
MAX_ANSWER_CEILING = 8 * 1024 * 1024
#: The longest ``total_s`` that a caller may set (MIR-1a). A Salesforce query
#: stops near 120 seconds with ``QUERY_TIMEOUT``.
TOTAL_CEILING_S = 150.0

_SCHEMES = ("http", "https")

#: The longest host that a refusal names. A host name can be 253 characters,
#: so the guard cuts it and the reason always stays in the record.
_HOST_IN_MESSAGE = 100


#: The sentence for each reason that a member can repair (task 4625). Each other
#: reason gets :data:`_PUBLIC_ONLY`.
_ADVICE: dict[str, str] = {
    "scheme": "Use an https address.",
    "port": "Use port 443, and take any other port out of the address.",
    "user name": "Take the user name and password out of the address.",
    "unresolvable": "That host name does not resolve. Check the spelling.",
    "timeout": "The address did not answer in time. Try again.",
    "bad url": "Check that the address is a whole https URL.",
    "no host": "The address names no host.",
    "backslash": "Take the backslash out of the address.",
}
_PUBLIC_ONLY = "Use the public https address of the server. Private and local addresses are refused."


def refusal_advice(reason: str) -> str:
    """What to do about a refused URL, in one sentence. It names no address."""
    if reason.startswith("redirect"):
        return "The address redirects. Use the final address."
    return _ADVICE.get(reason, _PUBLIC_ONLY)


class OutboundRefused(Exception):  # the spec names this class
    """The guard refused a URL, or a 3xx answer, or a run past the time cap.

    ``host`` is the host of the URL and ``reason`` is a short phrase. Neither
    holds the path or the query."""

    def __init__(self, host: str, reason: str) -> None:
        self.host = host
        self.reason = reason
        shown = host[:_HOST_IN_MESSAGE]
        super().__init__(" ".join(p for p in (shown, reason) if p))


@dataclass(frozen=True)
class Target:
    """A URL that passed the check, and the address that it is pinned to.

    Only :func:`check_url` makes one."""

    url: httpx.URL
    host: str
    ip: str


@dataclass(frozen=True)
class Answer:
    """The status of an answer, and at most :data:`MAX_ANSWER_BYTES` of it.

    ``headers`` are the headers of the answer (WS-54 IN-8a). The MCP OAuth
    discovery reads ``WWW-Authenticate`` from a 401. The lookup ignores case.

    ``cut`` is True when the answer filled :data:`MAX_ANSWER_BYTES`, or the
    ``max_bytes`` of the call, so ``body`` can be only its start (API-3, ``api_connections.md`` §2.3 step
    8). A caller that parses the body refuses a cut one.
    """

    status_code: int
    body: bytes
    headers: httpx.Headers = field(default_factory=httpx.Headers, compare=False)
    cut: bool = False

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300


_IPV4_CARRIERS = _pa.IPV4_CARRIERS
_NOT_LOCAL_ERRNOS = _pa.NOT_LOCAL_ERRNOS
_NO_FAMILY_ERRNOS = _pa.NO_FAMILY_ERRNOS


def _resolve(host: str, port: int) -> list[str]:
    """Every address of ``host``. The guard calls this ONCE for each check. A
    test replaces it. The code is ``acb_common.public_address.resolve``."""
    return _pa.resolve(host, port)


def _is_local_address(addr: str) -> bool:
    """True when ``addr`` is an address of this host (shared code)."""
    return _pa.is_local_address(addr)


def _address_refusal(addresses: list[str]) -> str | None:
    """A reason to refuse ``addresses``, or None when each one is public. The
    local test goes through this module, so a test can replace it."""
    return _pa.address_refusal(addresses, is_local=_is_local_address)


def _host_is_public(host: str) -> bool:
    """True only when each address of ``host`` is public (the SSRF check)."""
    try:
        addresses = _resolve(host, 443)
    except Exception:  # a host that does not resolve is unsafe
        return False
    return _address_refusal(addresses) is None


async def check_url(url: str) -> Target:
    """Check ``url`` and pin it to its first address, or raise.

    The host resolves ONCE, here. :func:`send` connects to ``Target.ip`` and
    never resolves again."""
    if not isinstance(url, str):
        raise OutboundRefused("", "bad url")
    if "\\" in url:
        raise OutboundRefused("", "backslash")
    try:
        parsed = httpx.URL(url)
    except Exception:  # httpx raises InvalidURL or TypeError
        raise OutboundRefused("", "bad url") from None
    try:
        host = parsed.raw_host.decode("ascii")
    except UnicodeDecodeError:
        raise OutboundRefused("", "bad url") from None
    if parsed.scheme not in _SCHEMES:
        raise OutboundRefused(host, "scheme")
    if not host:
        raise OutboundRefused("", "no host")
    if parsed.userinfo:
        raise OutboundRefused(host, "user name")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        async with asyncio.timeout(TOTAL_TIMEOUT_S):
            addresses = await asyncio.to_thread(_resolve, host, port)
    except TimeoutError:
        raise OutboundRefused(host, "timeout") from None
    except Exception:  # a host that does not resolve is unsafe
        raise OutboundRefused(host, "unresolvable") from None
    reason = _address_refusal(addresses)
    if reason is not None:
        raise OutboundRefused(host, reason)
    return Target(url=parsed, host=host, ip=addresses[0])


def deadline(total_s: float | None = None) -> asyncio.Timeout:
    """ONE time budget of :data:`TOTAL_TIMEOUT_S` for a whole call.

    A caller that checks once and sends twice puts all three under one
    ``async with deadline():``. Each step also keeps its own cap. A caller
    with a ``total_s`` that passed :func:`check_caps` gives it here. The
    default reads :data:`TOTAL_TIMEOUT_S` at each call, so a test can lower
    it."""
    return asyncio.timeout(TOTAL_TIMEOUT_S if total_s is None else total_s)


def check_caps(max_bytes: int | None, total_s: float | None) -> None:
    """Raise ``ValueError`` for a cap that is not in its range (MIR-1a).

    ``max_bytes`` is a whole number from 1 to :data:`MAX_ANSWER_CEILING`.
    ``total_s`` is a finite number above 0 and at most
    :data:`TOTAL_CEILING_S`. ``None`` keeps the default. The guard calls this
    before a lookup or a socket."""
    if max_bytes is not None and (
            isinstance(max_bytes, bool) or not isinstance(max_bytes, int)
            or not 0 < max_bytes <= MAX_ANSWER_CEILING):
        raise ValueError("max_bytes is not in its range")
    if total_s is not None and (
            isinstance(total_s, bool) or not isinstance(total_s, int | float)
            or not 0 < total_s <= TOTAL_CEILING_S):
        # ``nan`` fails both tests of the range, so it raises here too.
        raise ValueError("total_s is not in its range")


def _host_of(url: str) -> str:
    """The host of ``url`` for a refusal, or an empty string."""
    try:
        return httpx.URL(url).raw_host.decode("ascii")
    except Exception:  # any URL that does not parse names no host
        return ""


async def _is_safe_external_url(url: str) -> bool:
    """True when ``url`` passes :func:`check_url`."""
    try:
        await check_url(url)
    except OutboundRefused:
        return False
    return True


async def _read_capped(
        resp: httpx.Response, cap: int = MAX_ANSWER_BYTES) -> tuple[bytes, bool]:
    """At most *cap* bytes of the answer, as it came on the wire, and True
    when the answer filled the cap. The default cap is
    :data:`MAX_ANSWER_BYTES`.

    It reads raw bytes, so a compressed answer cannot grow past the cap. The
    read stops at the cap and never reads past it, so it cannot tell an
    answer of exactly the cap from a longer one. It marks both as cut, and a
    caller that parses the body refuses both (API-3)."""
    buf = bytearray()
    async for chunk in resp.aiter_raw():
        buf += chunk[: cap - len(buf)]
        if len(buf) >= cap:
            return bytes(buf), True
    return bytes(buf), False


async def send(
    target: Target, method: str, *,
    headers: dict[str, str] | None = None,
    content: bytes | None = None,
    json: Any = None,
    max_bytes: int | None = None,
    total_s: float | None = None,
) -> Answer:
    """Send one request to the pinned address of ``target``.

    A 3xx raises :class:`OutboundRefused`, and so does a run past
    :data:`TOTAL_TIMEOUT_S`. A transport fault raises its ``httpx`` error.

    ``max_bytes`` and ``total_s`` (MIR-1a) replace :data:`MAX_ANSWER_BYTES`
    and :data:`TOTAL_TIMEOUT_S` for this request. A value past its ceiling
    raises ``ValueError`` before the socket opens. With ``max_bytes``, the
    request asks for ``Accept-Encoding: identity``, because the cap counts
    raw bytes."""
    check_caps(max_bytes, total_s)
    cap = MAX_ANSWER_BYTES if max_bytes is None else max_bytes
    total = TOTAL_TIMEOUT_S if total_s is None else float(total_s)
    pinned = target.url.copy_with(host=target.ip)
    sent_headers = dict(headers or {})
    sent_headers["Host"] = target.url.netloc.decode("ascii")
    if max_bytes is not None:
        for name in [k for k in sent_headers if k.lower() == "accept-encoding"]:
            del sent_headers[name]
        sent_headers["Accept-Encoding"] = "identity"
    extensions = (
        {"sni_hostname": target.host} if target.url.scheme == "https" else {})
    try:
        async with asyncio.timeout(total):
            async with httpx.AsyncClient(
                follow_redirects=False, trust_env=False,
                timeout=httpx.Timeout(total, connect=CONNECT_TIMEOUT_S),
            ) as client:
                req = client.build_request(
                    method, pinned, headers=sent_headers, content=content,
                    json=json, extensions=extensions)
                resp = await client.send(req, stream=True)
                try:
                    if 300 <= resp.status_code < 400:
                        raise OutboundRefused(
                            target.host, f"redirect {resp.status_code}")
                    body, cut = await _read_capped(resp, cap)
                finally:
                    await resp.aclose()
    except TimeoutError:
        raise OutboundRefused(target.host, "timeout") from None
    return Answer(status_code=resp.status_code, body=body, headers=resp.headers, cut=cut)


async def request(
    method: str, url: str, *,
    headers: dict[str, str] | None = None,
    content: bytes | None = None,
    json: Any = None,
) -> Answer:
    """:func:`check_url`, then :func:`send`, for one request.

    One :func:`deadline` covers the lookup and the request together."""
    try:
        async with deadline():
            target = await check_url(url)
            return await send(
                target, method, headers=headers, content=content, json=json)
    except TimeoutError:
        raise OutboundRefused(_host_of(url), "timeout") from None


# ── The MCP client (WS-8c) ──────────────────────────────────────────────────
#
# Spec: ``project-docs/specs/agent_architecture.md`` §12.2 WS-8c. An MCP
# session streams for the whole run, so :func:`request` and :func:`send`,
# which read 64 KiB in 10 seconds, cannot carry it. :func:`mcp_client` gives a
# client for the session instead. It keeps the same rules: the URL passes
# :func:`check_url` once, and each request goes to the address that the check
# resolved. It adds two rules for MCP: ``https`` on port 443 only, and each
# request goes to the origin of the URL only.
#
# ⚠️ The MCP SDK follows a redirect on the same origin by itself, and it does
# not read ``follow_redirects``. So the transport refuses each 3xx answer, and
# the SDK never sees one.
#
# Fence: ``tests/unit/test_mcp_outbound_pin.py``.

#: The one port that an MCP server may use.
MCP_PORT = 443
#: The time caps of an MCP session. The read cap is long, because the server
#: streams its answers.
MCP_TIMEOUT = httpx.Timeout(30.0, connect=CONNECT_TIMEOUT_S, read=300.0)
#: Seconds for the session DELETE that ends an MCP session. The run waits on
#: it in its ``finally``, so the long read cap above must not apply (review
#: round 2 of PR #869).
MCP_DELETE_TIMEOUT_S = 2.0


async def check_mcp_url(url: str) -> Target:
    """:func:`check_url` for an MCP server, which must use ``https`` on 443.

    The scheme and the port are checked first, so a refused URL causes no
    DNS lookup."""
    if not isinstance(url, str):
        raise OutboundRefused("", "bad url")
    try:
        parsed = httpx.URL(url)
    except Exception:  # httpx raises InvalidURL or TypeError
        raise OutboundRefused("", "bad url") from None
    host = _host_of(url)
    if parsed.scheme != "https":
        raise OutboundRefused(host, "scheme")
    if (parsed.port or MCP_PORT) != MCP_PORT:
        raise OutboundRefused(host, "port")
    return await check_url(url)


async def request_https(
    method: str, url: str, *,
    headers: dict[str, str] | None = None,
    content: bytes | None = None,
    json: Any = None,
    max_bytes: int | None = None,
    total_s: float | None = None,
) -> Answer:
    """:func:`check_mcp_url`, then :func:`send`, for one request (WS-54 IN-8a).

    The mode of each MCP OAuth fetch: discovery, registration, token and
    revoke (``integrations_console.md`` §3.6.5). It keeps every rule of
    :func:`request`, and it adds two: ``https`` only, on port 443 only.
    :func:`request` allows ``http``, and :func:`mcp_client` refuses another
    origin, so neither serves the OAuth flow. One :func:`deadline` covers the
    lookup and the request together.

    ``max_bytes`` and ``total_s`` (MIR-1a) are the caps of :func:`send`. A
    value past its ceiling raises ``ValueError`` before the lookup. They go
    to :func:`send` only when the caller sets them, so a test double of
    :func:`send` with the older signature still serves every other caller.

    Fence: ``tests/unit/test_mcp_oauth_guard.py`` and, for the caps,
    ``tests/unit/test_outbound_guard_cap.py``.
    """
    check_caps(max_bytes, total_s)
    caps: dict[str, Any] = {}
    if max_bytes is not None:
        caps["max_bytes"] = max_bytes
    if total_s is not None:
        caps["total_s"] = total_s
    try:
        async with deadline(None if total_s is None else float(total_s)):
            target = await check_mcp_url(url)
            return await send(
                target, method, headers=headers, content=content, json=json,
                **caps)
    except TimeoutError:
        raise OutboundRefused(_host_of(url), "timeout") from None


def _mcp_inner_transport() -> httpx.AsyncBaseTransport:
    """The transport that opens the socket. A test replaces it."""
    return httpx.AsyncHTTPTransport(retries=0)


class AnswerTooLarge(OutboundRefused):
    """An answer of an MCP session passed a byte cap of its :class:`AnswerBudget`."""


@dataclass
class AnswerBudget:
    """The byte caps of ONE MCP session (WS-STU STU-B1b-2).

    ``per_answer`` caps the bytes of each answer, and ``total`` caps the
    bytes of all the answers of the session. ``tripped`` is set when a cap
    fires, so the caller can stop the session at once. The SDK reads an
    answer with no limit, and it can swallow an exception of its own reader,
    so the event is the signal that the caller waits on."""

    per_answer: int
    total: int
    used: int = 0
    tripped: asyncio.Event = field(default_factory=asyncio.Event)


class _CappedStream(httpx.AsyncByteStream):
    """The byte stream of one answer, counted against an :class:`AnswerBudget`."""

    def __init__(self, inner: Any, budget: AnswerBudget, host: str) -> None:
        self._inner = inner
        self._budget = budget
        self._host = host

    async def __aiter__(self) -> Any:
        seen = 0
        async for chunk in self._inner:
            seen += len(chunk)
            self._budget.used += len(chunk)
            if seen > self._budget.per_answer or self._budget.used > self._budget.total:
                self._budget.tripped.set()
                raise AnswerTooLarge(self._host, "too large")
            yield chunk

    async def aclose(self) -> None:
        close = getattr(self._inner, "aclose", None)
        if close is not None:
            await close()


class _PinnedTransport(httpx.AsyncBaseTransport):
    """Sends each request to the address of ONE :class:`Target`.

    A request to another origin is refused, and so is a 3xx answer. The
    ``Host`` header keeps the name of the URL, and ``sni_hostname`` carries
    the name, so TLS checks the certificate against the name."""

    def __init__(self, target: Target, budget: AnswerBudget | None = None) -> None:
        self._target = target
        self._budget = budget
        self._origin = (target.url.scheme, target.host, target.url.port or MCP_PORT)
        self._inner = _mcp_inner_transport()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        try:
            host = url.raw_host.decode("ascii")
        except UnicodeDecodeError:
            raise OutboundRefused("", "bad url") from None
        if (url.scheme, host, url.port or MCP_PORT) != self._origin:
            raise OutboundRefused(host, "other origin")
        extensions = {**request.extensions, "sni_hostname": self._target.host}
        if request.method == "DELETE":
            cap = MCP_DELETE_TIMEOUT_S
            extensions["timeout"] = {"connect": cap, "read": cap, "write": cap, "pool": cap}
        headers = request.headers
        if self._budget is not None:
            # STU-B1b-2: the cap counts wire bytes, and httpx decodes gzip
            # after the transport. So a budgeted session asks for no coding.
            headers = httpx.Headers(request.headers)
            headers["Accept-Encoding"] = "identity"
        pinned = httpx.Request(
            request.method,
            url.copy_with(host=self._target.ip),
            headers=headers,
            stream=request.stream,
            extensions=extensions,
        )
        response = await self._inner.handle_async_request(pinned)
        if 300 <= response.status_code < 400:
            await response.aclose()
            raise OutboundRefused(self._target.host, f"redirect {response.status_code}")
        if self._budget is None:
            return response
        if self._budget.tripped.is_set():
            await response.aclose()
            raise AnswerTooLarge(self._target.host, "too large")
        coding = response.headers.get("content-encoding", "").strip().lower()
        if coding not in ("", "identity"):
            # A coded answer can inflate far past the cap after the count, so
            # it is refused before one byte of it is read.
            await response.aclose()
            self._budget.tripped.set()
            raise AnswerTooLarge(self._target.host, "encoded")
        return httpx.Response(
            status_code=response.status_code,
            headers=response.headers,
            stream=_CappedStream(response.stream, self._budget, self._target.host),
            extensions=response.extensions,
        )

    async def aclose(self) -> None:
        await self._inner.aclose()


async def mcp_client(url: str, *, budget: AnswerBudget | None = None) -> httpx.AsyncClient:
    """A client for ONE MCP session to ``url``, or :class:`OutboundRefused`.

    The caller owns the client and closes it when the run ends. With a
    *budget* (STU-B1b-2), each request asks for ``Accept-Encoding:
    identity``, an answer with another ``Content-Encoding`` is refused before
    it is read, and each answer is counted. An answer past a cap raises
    :class:`AnswerTooLarge` while it is read. A run passes no budget,
    so its behaviour does not change."""
    target = await check_mcp_url(url)
    return httpx.AsyncClient(
        transport=_PinnedTransport(target, budget),
        follow_redirects=False,
        trust_env=False,
        timeout=MCP_TIMEOUT,
    )


#: The transport of a ``link`` row (``connections/mcp.LINK_TRANSPORT``).
LINK_TRANSPORT = "link"


def is_link_server(server: Any) -> bool:
    """True when *server* is a ``link`` row (§3.8.3). The case and the spaces
    of the stored value do not matter, as in ``connections/mcp._is_link``."""
    return str(getattr(server, "transport", "") or "").strip().lower() == LINK_TRANSPORT


def connector_kind_of(server: Any) -> str:
    """The connector kind of a ``link`` row, from either shape (BC-OP-4a,
    §3.8.15.1). An orchestrator ``McpServer`` carries ``connector_kind``. A
    gateway ``StoredServer`` carries ``connector["kind"]``. Empty when
    neither holds it. ``client_for`` reads it once, and nothing else parses
    it."""
    direct = getattr(server, "connector_kind", None)
    if isinstance(direct, str) and direct.strip():
        return direct.strip().lower()
    facts = getattr(server, "connector", None)
    if isinstance(facts, Mapping):
        return str(facts.get("kind") or "").strip().lower()
    return ""


def url_for(server: Any) -> str:
    """The URL that an MCP client of *server* sends to: the fixed link URL for
    a ``link`` row (D8), else the URL of the row."""
    if is_link_server(server):
        from gateway.connections.link_transport import LINK_URL

        return LINK_URL
    return str(getattr(server, "url", "") or "")


async def client_for(server: Any, *, budget: AnswerBudget | None = None) -> httpx.AsyncClient:
    """THE one function that picks the client of an MCP row (WS-LNK LNK-3b,
    ``integrations_console.md`` §3.8.3, "the one branch").

    A URL row gets :func:`mcp_client`, as before, so :func:`check_mcp_url`
    still runs for EVERY URL row. A ``link`` row gets a client over
    ``connections.link_transport.LinkTransport``, with the org and the
    connection of the row, never a URL of its own. Its org must be on
    ``LINK_CONNECTOR_ORGS``, else :class:`OutboundRefused`, so the link ships
    dark. BC-OP-4a: a row of the kind ``business-central`` also needs
    ``BC_CONNECTOR_ORGS`` (:func:`connector_kind_of`). The chat (``orchestrator/_maf_mcp.py``) and Studio
    (``connections/mcp_tools.py``) call it, and neither builds a client of
    its own. Fences: ``tests/unit/test_connector_link_transport.py`` and
    ``tests/unit/test_connector_link_shape.py``."""
    if is_link_server(server):
        from acb_auth.connector_pairing import connector_kind_allowed, link_connector_allowed

        from gateway.connections.link_transport import LINK_HOST, link_client

        org = str(getattr(server, "organization_id", "") or "")
        conn = str(getattr(server, "connection_id", "") or "")
        if not org or not conn:
            raise OutboundRefused(LINK_HOST, "no connection")
        if not link_connector_allowed(org):
            raise OutboundRefused(LINK_HOST, "flag off")
        if not connector_kind_allowed(connector_kind_of(server), org):
            raise OutboundRefused(LINK_HOST, "flag off")
        return link_client(org, conn, budget=budget)
    url = str(getattr(server, "url", "") or "")
    if budget is None:
        # A run passes no budget. A test double of the older signature
        # ``mcp_client(url)`` still serves it.
        return await mcp_client(url)
    return await mcp_client(url, budget=budget)


__all__ = [
    "CONNECT_TIMEOUT_S",
    "MAX_ANSWER_BYTES",
    "MAX_ANSWER_CEILING",
    "MCP_DELETE_TIMEOUT_S",
    "MCP_PORT",
    "MCP_TIMEOUT",
    "TOTAL_CEILING_S",
    "TOTAL_TIMEOUT_S",
    "Answer",
    "AnswerBudget",
    "AnswerTooLarge",
    "OutboundRefused",
    "Target",
    "check_caps",
    "check_mcp_url",
    "check_url",
    "client_for",
    "connector_kind_of",
    "deadline",
    "is_link_server",
    "mcp_client",
    "request",
    "request_https",
    "send",
    "url_for",
]
