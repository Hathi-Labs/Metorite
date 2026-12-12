"""The search provider list of ``web_search`` (WS-WEB WEB-4, ``web_research.md`` §3.3).

``web_tools.web_search`` calls :func:`search` for an org that ``WEB_RESEARCH_ORGS``
holds. For another org it keeps the old chain (SerpAPI, then ddgs) byte for byte.

The rules, in order:

1. **Ready.** A provider is offered only when it is ready. SearXNG needs a
   ``SEARXNG_URL`` that answers ``/healthz``. SerpAPI needs its key. ddgs is
   always offered, as the fallback. The scholarly sources (OpenAlex, arXiv,
   Wikipedia) answer only a call that names ``source="papers"`` or ``"wiki"``.
2. **Health.** A provider that fails is marked for ``HEALTH_TTL_S`` (5 minutes).
   The list skips a marked provider. A later success clears the mark. A ddgs
   refusal is the exception: its mark lasts ``DDGS_REFUSED_TTL_S`` (rule 7).
3. **Order.** For a web call: SearXNG, SerpAPI, then ddgs. The list asks the
   next provider only when the hits so far do not fill the call. A full answer
   of SearXNG never costs a SerpAPI call.
4. **Merge.** When two providers answer one call, the list merges their hits by
   URL. The first provider keeps the hit. The hit lists the others in ``also``.
5. **Stamp.** Each hit names its provider and its date. The date is the one the
   source states. With none, the stamp reads ``retrieved <day>``.
6. **Text.** Hit text comes from outside Metorite. The output holds one line of
   plain text for each field, with no control character, and a cap on each.

7. **ddgs takes turns** (task 4810). DuckDuckGo refuses a burst. So the ddgs
   calls of this process run one at a time, ``DDGS_SPACING_S`` apart. A refusal
   gets one more try after ``DDGS_BACKOFF_S``. A call that waits for its turn
   does not read a mark that starts while it waits: its own call is the test,
   and a success clears the mark. ``ddgs`` 9.16 never raises
   ``RatelimitException``. A refused HTTP status gives the same
   ``DDGSException("No results found.")`` as an empty search. So that text, twice,
   is an empty answer and marks nothing. A ``DDGSException`` that holds an
   engine fault counts as a refusal. A timeout and each other fault keep the
   long mark.
   The ddgs engines fail often on plain queries, so one shared helper
   (:func:`ddgs_text`, used by this list and by the old chain in
   ``web_tools``) runs a second key-less pass when ``backend="auto"`` gives no
   hit. The second pass names ``DDGS_SECOND_BACKEND``. It runs inside the same
   turn and the same try, so the turn and spacing rules above stay true. The
   helper drops an ad redirect from each hit list (Bing ``aclick`` and
   ``ck/a``, DuckDuckGo ``y.js``). It logs ``web_search.empty`` with
   ``provider`` and ``pass`` (``first`` or ``second``), and never the query.

Every provider call has its own timeout. A fault in one provider is a mark and a
log line, never an exception to the caller.
"""
from __future__ import annotations

import asyncio
import contextlib
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import AsyncIterator, Awaitable, Callable
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

import httpx
from acb_common import get_logger

_log = get_logger("acb_skills.web_search_providers")

#: How long the list skips a provider after a fault (spec §3.3).
HEALTH_TTL_S = 300.0
#: The timeout of one provider call, and of one health check.
PROVIDER_TIMEOUT_S = 10.0
HEALTH_TIMEOUT_S = 3.0
#: The most bytes that one provider answer may hold.
MAX_ANSWER_BYTES = 2 * 1024 * 1024
#: The ddgs turn (rule 7). The spacing runs from the end of one call to the
#: start of the next. The backoff comes before the one retry.
DDGS_SPACING_S = 0.5
DDGS_BACKOFF_S = 1.5
#: How long the list skips ddgs after a refusal that the retry did not clear.
DDGS_REFUSED_TTL_S = 45.0
#: The most time that one call waits for its turn, and the time of one try.
DDGS_QUEUE_WAIT_S = 30.0
#: One try holds two passes (the second pass runs when the first is empty).
DDGS_ATTEMPT_S = 2 * PROVIDER_TIMEOUT_S + 2
#: The fixed engine list of the second pass. ddgs reads a comma list.
DDGS_SECOND_BACKEND = "brave,mojeek,duckduckgo"
#: The outer limit of one ddgs call. Each inner limit fires before it.
DDGS_TOTAL_S = DDGS_QUEUE_WAIT_S + 2 * DDGS_ATTEMPT_S + DDGS_BACKOFF_S + DDGS_SPACING_S + 2
_DDGS_POLL_S = 0.05
#: Caps on the text of one hit.
TITLE_CHARS = 200
SNIPPET_CHARS = 1000
URL_CHARS = 500

SOURCE_WEB = "web"
SOURCE_PAPERS = "papers"
SOURCE_WIKI = "wiki"
SOURCES = frozenset({SOURCE_WEB, SOURCE_PAPERS, SOURCE_WIKI})

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f  ]+")
_TAG_RE = re.compile(r"<[^<>]+>")
_SPACE_RE = re.compile(r"\s+")
_DATE_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?")
#: Query parameters that name a visit, never a page. The merge drops them.
_TRACKING = frozenset({"fbclid", "gclid", "mc_cid", "mc_eid", "ref_src"})


@dataclass
class Hit:
    """One search hit, with the provider that gave it and a date."""

    title: str
    url: str
    snippet: str
    provider: str
    date: str = ""
    also: list[str] = field(default_factory=list)


# ── Health marks ─────────────────────────────────────────────────────────────

#: Name to (time of the fault, length of the mark).
_FAILED_AT: dict[str, tuple[float, float]] = {}


def _now() -> float:
    return time.monotonic()


def mark_failed(name: str, ttl: float | None = None) -> None:
    _FAILED_AT[name] = (_now(), HEALTH_TTL_S if ttl is None else ttl)


def mark_ok(name: str) -> None:
    _FAILED_AT.pop(name, None)


def is_marked(name: str) -> bool:
    """True while the mark of the last fault of *name* lasts."""
    mark = _FAILED_AT.get(name)
    if mark is None:
        return False
    at, ttl = mark
    if _now() - at >= ttl:
        _FAILED_AT.pop(name, None)
        return False
    return True


def reset_health() -> None:
    _FAILED_AT.clear()


# ── Text and URL helpers ─────────────────────────────────────────────────────


def clean(value: object, limit: int) -> str:
    """One line of plain text: no tag, no control character, capped."""
    text = _TAG_RE.sub(" ", str(value or ""))
    text = _CONTROL_RE.sub(" ", text)
    text = _SPACE_RE.sub(" ", text).strip()
    return text[:limit]


def _day(value: object) -> str:
    """The leading ``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD`` of *value*, or ``""``."""
    match = _DATE_RE.match(str(value or "").strip())
    return match.group(0) if match else ""


def normal_url(url: str) -> str:
    """The key under which two hits of one page meet.

    Lower-case scheme and host, no fragment, no default port, no tracking
    parameter, no trailing slash. Equal keys merge. An unparsable URL is its
    own key."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:  # a bad port or bracket: the URL is its own key
        return url.strip()
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    scheme = parts.scheme.lower()
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        host = f"{host}:{port}"
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING
    ]
    path = parts.path.rstrip("/")
    return urlunsplit(("https" if scheme in ("http", "https") else scheme, host, path,
                       urlencode(query), ""))


def merge(lists: list[list[Hit]], limit: int) -> list[Hit]:
    """Merge hit lists by URL. The first list keeps a hit. Later providers join ``also``."""
    seen: dict[str, Hit] = {}
    order: list[Hit] = []
    for hits in lists:
        for hit in hits:
            key = normal_url(hit.url)
            if not key:
                continue
            held = seen.get(key)
            if held is None:
                seen[key] = hit
                order.append(hit)
            elif hit.provider != held.provider and hit.provider not in held.also:
                held.also.append(hit.provider)
                if not held.date and hit.date:
                    held.date = hit.date
    return order[:limit]


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def format_hits(query: str, hits: list[Hit]) -> str:
    """The text block that ``web_search`` returns. Each hit names provider and date."""
    lines = [f"Web search results for: {query!r}\n"]
    today = _today()
    for i, hit in enumerate(hits, 1):
        stamp = hit.date or f"retrieved {today}"
        via = hit.provider + (f" (also {', '.join(hit.also)})" if hit.also else "")
        lines.append(f"[{i}] {hit.title or '(no title)'}")
        lines.append(f"    URL: {hit.url}")
        lines.append(f"    Provider: {via} · Date: {stamp}")
        if hit.snippet:
            lines.append(f"    {hit.snippet}")
        lines.append("")
    return "\n".join(lines).strip()


# ── Settings ─────────────────────────────────────────────────────────────────


def searxng_url() -> str:
    """The operator's ``SEARXNG_URL``, with no trailing slash, or ``""``.

    Read on each call. Only the operator writes it (``env_guard``), so it is
    never a value from a member."""
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "searxng_url", "") or "").strip()
    except Exception:
        return ""
    if not raw.lower().startswith(("http://", "https://")):
        return ""
    return raw.rstrip("/")


def _serpapi_key() -> str:
    from acb_skills.integrations import credential

    key = credential("SERPAPI_API_KEY")
    if not key:
        try:
            from acb_common import get_settings

            key = getattr(get_settings(), "serpapi_api_key", "") or ""
        except Exception:
            key = ""
    return key


# ── The providers ────────────────────────────────────────────────────────────


#: Headers that describe the bytes on the wire, never the decoded body.
_WIRE_HEADERS = frozenset({"content-encoding", "content-length", "transfer-encoding"})


async def _get(client: httpx.AsyncClient, url: str, **kw) -> httpx.Response:
    """GET with a size cap. The body is read only up to ``MAX_ANSWER_BYTES``."""
    async with client.stream("GET", url, **kw) as resp:
        resp.raise_for_status()
        body = bytearray()
        async for chunk in resp.aiter_bytes():
            body.extend(chunk)
            if len(body) > MAX_ANSWER_BYTES:
                raise ValueError("answer too large")
        # ``body`` is decoded. With the old ``Content-Encoding``, the new
        # response decodes it a second time and raises ``DecodingError``.
        headers = [(k, v) for k, v in resp.headers.multi_items()
                   if k.lower() not in _WIRE_HEADERS]
        out = httpx.Response(resp.status_code, headers=headers, content=bytes(body),
                             request=resp.request)
    return out


def _client() -> httpx.AsyncClient:
    # No redirect and no proxy from the env: a provider is a fixed endpoint.
    return httpx.AsyncClient(timeout=PROVIDER_TIMEOUT_S, follow_redirects=False,
                             trust_env=False,
                             headers={"User-Agent": "Metorite-web-search/1.0"})


def _hit(provider: str, title: object, url: object, snippet: object, date: object = "") -> Hit | None:
    link = str(url or "").strip()
    if not link.lower().startswith(("http://", "https://")) or len(link) > URL_CHARS:
        return None
    try:
        urlsplit(link).port  # noqa: B018 - a bad port drops the hit
    except ValueError:
        return None
    return Hit(clean(title, TITLE_CHARS), link, clean(snippet, SNIPPET_CHARS), provider, _day(date))


async def _searxng(query: str, n: int) -> list[Hit]:
    base = searxng_url()
    async with _client() as client:
        resp = await _get(client, f"{base}/search",
                          params={"q": query, "format": "json", "safesearch": "1"})
    data = resp.json()
    hits = [_hit("searxng", r.get("title"), r.get("url"), r.get("content"),
                 r.get("publishedDate")) for r in (data.get("results") or [])]
    return [h for h in hits if h][:n]


async def _searxng_health() -> bool:
    base = searxng_url()
    if not base:
        return False
    async with httpx.AsyncClient(timeout=HEALTH_TIMEOUT_S, follow_redirects=False,
                                 trust_env=False) as client:
        resp = await client.get(f"{base}/healthz")
    return resp.status_code == 200


async def _serpapi(query: str, n: int) -> list[Hit]:
    key = _serpapi_key()
    async with _client() as client:
        resp = await _get(client, "https://serpapi.com/search.json",
                          params={"q": query, "num": n, "engine": "google", "api_key": key})
    data = resp.json()
    hits = [_hit("serpapi", r.get("title"), r.get("link"), r.get("snippet"), r.get("date"))
            for r in (data.get("organic_results") or [])]
    return [h for h in hits if h][:n]


class DdgsBusy(Exception):
    """A call got no ddgs turn in ``DDGS_QUEUE_WAIT_S``. It is not a ddgs fault."""


# A thread lock, because an ``asyncio.Lock`` belongs to one event loop. A tool
# can run on another loop, in another thread. A waiter polls, so it never blocks
# its loop or a worker thread, and a cancel ends its wait.
_DDGS_LOCK = threading.Lock()
_ddgs_freed_at = float("-inf")


@contextlib.asynccontextmanager
async def _ddgs_turn() -> AsyncIterator[None]:
    global _ddgs_freed_at
    deadline = time.monotonic() + DDGS_QUEUE_WAIT_S
    while not _DDGS_LOCK.acquire(blocking=False):
        if time.monotonic() >= deadline:
            raise DdgsBusy()
        await asyncio.sleep(_DDGS_POLL_S)
    called = False
    try:
        gap = _ddgs_freed_at + DDGS_SPACING_S - time.monotonic()
        if gap > 0:
            await asyncio.sleep(gap)
        called = True
        yield
    finally:
        if called:
            _ddgs_freed_at = time.monotonic()
        _DDGS_LOCK.release()


def _ddgs_refused(exc: BaseException) -> bool:
    """True for a fault that can be a rate limit (rule 7). ``TimeoutException``
    is a subclass of ``DDGSException``, so the class test is exact."""
    try:
        from ddgs.exceptions import DDGSException, RatelimitException
    except ImportError:
        return False
    return isinstance(exc, RatelimitException) or type(exc) is DDGSException


def _ddgs_empty(exc: BaseException) -> bool:
    """True for the text that ``ddgs`` gives when no engine failed and none
    gave a hit."""
    return _ddgs_refused(exc) and exc.args == ("No results found.",)


#: A hit whose URL is an ad redirect, never a page (host, path prefix).
_AD_REDIRECTS: tuple[tuple[str, str], ...] = (
    ("bing.com", "/aclick"),
    ("bing.com", "/ck/a"),
    ("duckduckgo.com", "/y.js"),
)


def is_ad_redirect(url: str | None) -> bool:
    """True for a Bing click redirect or a DuckDuckGo ad link."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    path = parts.path.lower()
    return any(
        (host == h or host.endswith("." + h)) and path.startswith(prefix)
        for h, prefix in _AD_REDIRECTS
    )


def ddgs_text(ddgs_cls: type, query: str, n: int) -> list[dict]:
    """The one ddgs text search of both chains (rule 7). It runs in a thread.

    Pass one is ``backend="auto"``. When it gives no hit, pass two names
    ``DDGS_SECOND_BACKEND``. Each empty pass logs ``web_search.empty``, with no
    query text. Pass two runs for an empty answer only. Any other fault of pass one is
    raised at once. An empty text that pass two does not clear is raised
    again, so the caller keeps its retry. Ad redirects leave the rows.
    """
    first_exc: Exception | None = None
    rows: list[dict] = []
    try:
        with ddgs_cls() as ddgs:
            rows = [r for r in ddgs.text(query, max_results=n, backend="auto")
                    if not is_ad_redirect(r.get("href"))]
    except Exception as exc:
        first_exc = exc
    if rows:
        return rows
    if first_exc is not None and not _ddgs_empty(first_exc):
        raise first_exc  # a real fault: pass two would only hide it
    _log.info("web_search.empty", provider="ddgs", **{"pass": "first"})
    try:
        with ddgs_cls() as ddgs:
            rows = [r for r in ddgs.text(query, max_results=n, backend=DDGS_SECOND_BACKEND)
                    if not is_ad_redirect(r.get("href"))]
    except Exception:
        rows = []
    if rows:
        return rows
    _log.info("web_search.empty", provider="ddgs", **{"pass": "second"})
    if first_exc is not None:
        raise first_exc
    return []


async def _ddgs(query: str, n: int) -> list[Hit]:
    try:
        from ddgs import DDGS
    except ImportError:
        from duckduckgo_search import DDGS  # legacy name

    def _sync() -> list[dict]:
        return ddgs_text(DDGS, query, n)

    async def _attempt() -> list[dict]:
        # A thread cannot be stopped. After a timeout or a cancel, the turn
        # ends and the old thread can still run for a short time.
        return await asyncio.wait_for(asyncio.to_thread(_sync), DDGS_ATTEMPT_S)

    # The retry keeps the turn, so no other call starts during the backoff.
    async with _ddgs_turn():
        try:
            rows = await _attempt()
        except Exception as exc:
            if not _ddgs_refused(exc):
                raise
            _log.info("web_search.retry", provider="ddgs", fault=type(exc).__name__)
            await asyncio.sleep(DDGS_BACKOFF_S)
            try:
                rows = await _attempt()
            except Exception as again:
                if not _ddgs_empty(again):
                    raise
                rows = []
    hits = [_hit("ddgs", r.get("title"), r.get("href"), r.get("body"), r.get("date"))
            for r in rows]
    return [h for h in hits if h][:n]


async def _openalex(query: str, n: int) -> list[Hit]:
    async with _client() as client:
        resp = await _get(client, "https://api.openalex.org/works",
                          params={"search": query, "per-page": n,
                                  "select": "id,doi,title,publication_date,primary_location"})
    hits: list[Hit] = []
    for r in resp.json().get("results") or []:
        loc = r.get("primary_location") or {}
        url = r.get("doi") or loc.get("landing_page_url") or r.get("id")
        source = (loc.get("source") or {}).get("display_name") or ""
        hit = _hit("openalex", r.get("title"), url, source, r.get("publication_date"))
        if hit:
            hits.append(hit)
    return hits[:n]


_ATOM = "{http://www.w3.org/2005/Atom}"


async def _arxiv(query: str, n: int) -> list[Hit]:
    from xml.etree import ElementTree

    async with _client() as client:
        resp = await _get(client, "https://export.arxiv.org/api/query",
                          params={"search_query": f"all:{query}", "max_results": n})
    text = resp.text
    # The standard parser expands entities. arXiv sends none, so refuse any.
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("arxiv answer holds a DTD")
    root = ElementTree.fromstring(text)
    hits: list[Hit] = []
    for entry in root.iter(f"{_ATOM}entry"):
        hit = _hit("arxiv", entry.findtext(f"{_ATOM}title"), entry.findtext(f"{_ATOM}id"),
                   entry.findtext(f"{_ATOM}summary"), entry.findtext(f"{_ATOM}published"))
        if hit:
            hits.append(hit)
    return hits[:n]


async def _wikipedia(query: str, n: int) -> list[Hit]:
    async with _client() as client:
        resp = await _get(client, "https://en.wikipedia.org/w/api.php",
                          params={"action": "query", "list": "search", "srsearch": query,
                                  "srlimit": n, "format": "json"})
    hits: list[Hit] = []
    for r in (resp.json().get("query") or {}).get("search") or []:
        title = r.get("title") or ""
        hit = _hit("wikipedia", title,
                   f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
                   r.get("snippet"), r.get("timestamp"))
        if hit:
            hits.append(hit)
    return hits[:n]


@dataclass(frozen=True)
class Provider:
    name: str
    source: str
    run: Callable[[str, int], Awaitable[list[Hit]]]
    #: ``None`` means no ready check beyond :attr:`configured`.
    health: Callable[[], Awaitable[bool]] | None
    configured: Callable[[], bool]
    #: The outer limit of one call.
    timeout: float = PROVIDER_TIMEOUT_S + 2


def providers() -> list[Provider]:
    """Every provider, in the order of the list. Built on each call so that a
    test can patch a runner."""
    return [
        Provider("searxng", SOURCE_WEB, _searxng, _searxng_health, lambda: bool(searxng_url())),
        Provider("serpapi", SOURCE_WEB, _serpapi, None, lambda: bool(_serpapi_key())),
        Provider("ddgs", SOURCE_WEB, _ddgs, None, lambda: True, DDGS_TOTAL_S),
        Provider("openalex", SOURCE_PAPERS, _openalex, None, lambda: True),
        Provider("arxiv", SOURCE_PAPERS, _arxiv, None, lambda: True),
        Provider("wikipedia", SOURCE_WIKI, _wikipedia, None, lambda: True),
    ]


async def _ready(p: Provider) -> bool:
    """True when *p* is configured, unmarked and (if it has one) passes its health check."""
    if not p.configured() or is_marked(p.name):
        return False
    if p.health is None:
        return True
    try:
        ok = await asyncio.wait_for(p.health(), HEALTH_TIMEOUT_S + 1)
    except Exception as exc:
        _log.warning("web_search.health", provider=p.name, fault=type(exc).__name__)
        ok = False
    if not ok:
        mark_failed(p.name)
    return ok


async def _ask(p: Provider, query: str, n: int) -> list[Hit] | str:
    """Run one provider. A fault marks it and returns its text for the error line."""
    try:
        hits = await asyncio.wait_for(p.run(query, n), p.timeout)
    except Exception as exc:
        if not isinstance(exc, DdgsBusy):  # a full queue says nothing of ddgs
            short = p.name == "ddgs" and _ddgs_refused(exc)
            mark_failed(p.name, DDGS_REFUSED_TTL_S if short else None)
        _log.warning("web_search.provider_fault", provider=p.name, fault=type(exc).__name__)
        return f"{p.name}: {type(exc).__name__}"
    mark_ok(p.name)
    return hits


async def search(query: str, max_results: int = 5, source: str = SOURCE_WEB) -> str:
    """Search with the providers that are ready. See the module doc."""
    n = max(1, min(10, int(max_results)))
    kind = source if source in SOURCES else SOURCE_WEB
    chosen = [p for p in providers() if p.source == kind]

    if kind == SOURCE_WEB:
        # Ask the ready providers in order. Stop when the merged hits fill the
        # call. A fault or an empty answer passes to the next provider.
        faults: list[str] = []
        lists: list[list[Hit]] = []
        for p in chosen:
            if not await _ready(p):
                continue
            got = await _ask(p, query, n)
            if isinstance(got, str):
                faults.append(got)
                continue
            if got:
                _log.info("web_search.answer", provider=p.name, hits=len(got))
                lists.append(got)
                if len(merge(lists, n)) >= n:
                    break
        hits = merge(lists, n)
        if hits:
            return format_hits(query, hits)
        if faults:
            return "web_search failed: " + "; ".join(faults)
        return f"No results found for: {query!r}"

    # Scholarly and reference sources run together and merge by URL.
    ready = [p for p in chosen if await _ready(p)]
    answers = await asyncio.gather(*[_ask(p, query, n) for p in ready])
    lists = [a for a in answers if isinstance(a, list)]
    faults = [a for a in answers if isinstance(a, str)]
    hits = merge(lists, n)
    if hits:
        return format_hits(query, hits)
    if faults:
        return "web_search failed: " + "; ".join(faults)
    return f"No results found for: {query!r}"
