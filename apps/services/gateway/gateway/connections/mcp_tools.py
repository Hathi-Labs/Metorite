"""The ``tools/list`` read of the MCP servers of one org (WS-STU STU-B1b-2).

Spec: ``project-docs/specs/ai_studio.md`` §3.2 source 3 and §14 B1b-2. The
gateway owns this client. It never imports ``orchestrator/_maf_mcp.py``,
because a service never imports another service.

**Two paths, and only one of them calls a server.**

* :func:`refresh` is the member action of ``POST /studio/mcp/{server}/refresh``.
  It calls :func:`list_tools` for ONE server of the caller's org and writes
  the cleaned list to the cache. A minimum interval of
  :data:`REFRESH_INTERVAL_S` holds for each org and server.
* :func:`catalog_tools` is the read of ``GET /studio/actions``. It reads the
  cache and the server list of the org (``mcp.enabled_meta``), and it NEVER
  calls a server. It serves the last good list of each server, and
  ``stale: true`` says that a list is older than :data:`FRESH_S` or missing.
  STU-I11a-f1: it takes the member's ``has_permission`` (``may_use``, no
  default). It drops each server that the member may not use, or whose
  ``agent_scope`` holds no ``*``, before it reads the cache. Such a server
  gives no row and no ``stale``.

**The one network path** is :func:`_sdk_list`. It takes the client of
``outbound_guard.client_for``: ``mcp_client`` for a URL row (the SSRF guard,
the address pin, one origin, no redirect), and the link transport for a
``link`` row (LNK-3b, ``integrations_console.md`` §3.8.3). The headers come from ``mcp.servers_for_org``, which decrypts
the stored blob and refreshes an OAuth token inside its own seam. This
module stores no credential and writes no credential. It gives the headers
to the pinned client as an argument, and never logs them or returns them.

**The caps.** ONE deadline, :data:`READ_TIMEOUT_S`, covers the connect and
every page together. The registry read caps its own OAuth refresh.
:data:`MAX_PAGES` pages at most. An ``outbound_guard.AnswerBudget`` caps the
bytes of each answer (:data:`MAX_ANSWER_BYTES`) and of the whole read
(:data:`MAX_READ_BYTES`), while the answer is read. A cap that fires ends
the read at once with the code ``too_large``. The read stops at
:data:`MAX_LISTED` raw items. The cache keeps :data:`MAX_TOOLS` tools at
most, and ``truncated`` says that the server listed more.

**Each tool is data** (:func:`clean_tools`). A name that the ``uses``
grammar refuses is left out, so a name with a dot or with more than 64
characters gives no row (fail closed, trap 4). A title, a description and
each string of a schema go through ``acb_skills.hidden_text.strip_hidden``,
so a lone surrogate or a hidden character never reaches the cache or a row
(trap 1). B1b-6 S2: the cache keeps the title, the full clean description
and the canonical input and output schemas, each under the approve cap of
``mcp_actions``. A text over the cap is cut and flagged, and a schema over
the cap is a marker, so the hash and the approval refuse it. Annotations of the SDK
come as an object, and this seam makes a mapping of them (trap 3). A
duplicate name takes the stricter class through
``gateway.studio.mcp_actions.unique_tools`` (trap 2).

**The cache** is ``acb_common.tenant_redis``, namespace :data:`NAMESPACE`,
under ``organization_scope(org)``. The key builder takes the org from that
scope, so a key of org A cannot be built or read for org B (R5). One key
holds the last good list of one server, with ``fetched_at`` in the value
and a TTL of :data:`LIST_TTL_S`. So the catalog and each caller of
``catalog_rows`` keep the rows between two refreshes. One hash (``index``)
names the servers that hold a list. A catalog read first reads the server
list (one session), and a member who may use no server reads no cache key.

**A failed read.** A refresh notes its start time when it takes its slot. A
failed read drops the stored list unless that list is NEWER than the start.
So a late failure keeps the list of a newer refresh, and it drops an older
list also when the slot has expired.

**The server identity.** Each cached list holds a hash of the URL ref, the
``connected_by`` and the ``created_at`` of the server (``_identity``, I11a).
``enabled_meta`` gives the three with no secret and no blob. The catalog serves a list
only when its hash equals the hash of the server of NOW, so a new server
with an old name never gets the tools of the old one. INT-SEC-1 release 2
(F1): the URL ref is ``StoredServer.url_ref``, which both reads take from
the meta, so a mask-only row gives one identity on both sides.

**The live read of a preview (STU-I11a).** :func:`call_read_tool` is the
one path of the action door that calls a tool, for a class A ``mcp:`` action
in a preview only. It never takes the class from the catalog. It reads the
list through :func:`fresh_tool_list`, the ONE helper that holds both checks:
younger than :data:`FRESH_S`, and the identity of the server of now. Else it
reads a live ``tools/list`` first. It computes the class from THAT list,
calls the gate seam ``mcp_needs_confirmation``, and refuses unless both say
class A. Then ONE ``tools/call`` (:func:`_sdk_call`) goes through the same
pinned client and budget as the list. The answer keeps :data:`MAX_ROWS`
items of each array, each text goes through ``strip_hidden``, and a cut
sets ``truncated``. An answer with ``isError`` is an error, never data. The
answer cache is ``tenant_redis``, namespace :data:`LIVE_NAMESPACE`, TTL
:data:`ANSWER_TTL_S`. Its key holds the org (the scope), a hash of the
member, the server, the tool and a hash of the input with the server
identity. Its value holds the cut, cleaned answer only.

The live read first needs the grant ``integrations:use:mcp-<server>`` of the
session member, as the agent run does, and a server whose ``agent_scope``
holds ``*``. Each read that calls the network passes a rate limit
(:data:`MEMBER_CALLS_PER_WINDOW`, :data:`ORG_CALLS_PER_WINDOW`) and one of
:data:`LIVE_PER_ORG` slots. A cache hit passes no limit.

**A changed tool (STU-B1b-3).** An admin approves the text of a tool with
:func:`approve_tool`. The approval holds the hash of the CURRENT cached item
(``mcp_actions.tool_text_hash_v2``, B1b-6 S2) and needs a list that is fresh and of the
identity of now. :func:`catalog_tools` reads the approvals of the org in ONE
query, and a tool with no approval or another hash is ``changed: true`` and
class B. :func:`call_read_tool` reads them before any network step, and it
refuses a changed tool with :data:`LIVE_TOOL_CHANGED`. So a new tool, and a
tool whose text a server changed, never reads live until an admin approves
it. A failed read of the approvals makes each tool changed (fail closed).

**The failure log (TOF-2d, C7).** A failed list, a failed call and an
``isError`` answer each write one record through
``failure_log.record_tool_failure`` (:func:`_record_failure`), with the code
of the map of ``tool_failure_log.md`` §4.3. The reason codes and the answers
stay as they are. Fence: ``tests/unit/test_failure_capture_sites.py``.

**A read with no member (WS-SEM SEM-13a).** :func:`org_read_run` is the one
entry of the profiler of ``connections/profiler.py``. It keeps each check of
:func:`call_read_tool` that names no member, and it counts each network step
in the org window only (:func:`_spend_org`). :func:`live_tool_schemas` is the
one live list that also gives the RAW input schemas. It shares the one raw
read of :func:`_list_stored`. The cache keeps the canonical schemas only
(B1b-6 S2). Fence: ``tests/unit/test_connection_profiler.py``.

Fences: ``tests/unit/test_studio_mcp_tools.py``,
``tests/unit/test_studio_mcp_tools_r8.py`` (R8),
``tests/unit/test_studio_live_preview.py``,
``tests/unit/test_studio_live_preview_r8.py`` (R8),
``tests/unit/test_studio_mcp_approvals.py`` and
``tests/unit/test_studio_mcp_approvals_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import logging
import math
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from itertools import islice
from typing import Any, NamedTuple

from acb_common import get_logger
from acb_common.studio_manifest import MCP_TOOL_NAME, parse_uses
from acb_skills.hidden_text import strip_hidden
from acb_skills.permission_policy import MCP_HINT_NAMES, mcp_needs_confirmation

from gateway.connections import mcp as mcp_registry
from gateway.studio import mcp_actions, mcp_approvals

_log = get_logger("connections.mcp_tools")

#: True inside a console Test, where the SDK must log nothing.
_QUIET_SDK: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "mcp_quiet_sdk", default=False)


class _QuietSdk(logging.Filter):
    """Drop each SDK record while :data:`_QUIET_SDK` is set. The SDK writes the
    answer of a server into some records, and a server can echo a header."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not _QUIET_SDK.get()


#: The loggers that the MCP SDK writes an answer to. ``""`` is the root logger,
#: which ``mcp.shared.session`` calls directly.
_SDK_LOGGERS = ("mcp.client.streamable_http", "client", "mcp.shared.session", "")
for _name in _SDK_LOGGERS:
    logging.getLogger(_name).addFilter(_QuietSdk())

#: The namespace of each cache key: ``cc:<org>:studio-mcp:...``.
NAMESPACE = "studio-mcp"
#: The age in seconds past which a cached list is stale. A stale list is
#: still served.
FRESH_S = 300
#: The seconds that the last good list of one server lives in the cache.
LIST_TTL_S = 7 * 24 * 3600
#: The fewest seconds between two refreshes of one server of one org.
REFRESH_INTERVAL_S = 30
#: The seconds for the whole read of one server.
READ_TIMEOUT_S = 20.0
#: The seconds for the console Test (task 4625). Its BFF relay waits longer.
HANDSHAKE_TIMEOUT_S = 10.0
#: The seconds that a Test past its deadline waits for its client to close.
HANDSHAKE_CLOSE_S = 2.0
#: The most ``tools/list`` pages that one read follows.
MAX_PAGES = 5
#: The most tools that the cache keeps for one server.
MAX_TOOLS = 200
#: The most raw items that one read keeps. The read stops paging there.
MAX_LISTED = 1000
#: The most bytes of one answer of the server.
MAX_ANSWER_BYTES = 1024 * 1024
#: The most bytes of all the answers of one read.
MAX_READ_BYTES = 4 * 1024 * 1024
#: The longest description that a catalog row shows. B1b-6 S2: the cache
#: keeps more, up to ``mcp_actions.APPROVE_DESCRIPTION_MAX``.
DESCRIPTION_CHARS = mcp_actions.DESCRIPTION_CHARS
#: The version of the shape of a cached value. A value of another version
#: reads as cold. B1b-6 S2 made it 4: a value of 3 holds no schema and a cut
#: description, so it must never be hashed as a tool with no schema. The
#: catalog reads it as stale, and the approval asks for a refresh.
CACHE_VERSION = 4

_TOOL_NAME = re.compile(MCP_TOOL_NAME)

#: The reason codes of a failed read. A reason never holds the text of an
#: exception, because that text can hold a URL or a header.
REASON_TIMEOUT = "timeout"
REASON_REFUSED = "refused"
REASON_UNREACHABLE = "unreachable"
REASON_TOO_LARGE = "too_large"


def _now() -> float:
    """The wall clock in seconds. A test replaces it."""
    return time.time()


def _server_key(server: Any) -> bool:
    """True for a server key that the registry takes. ``fullmatch``, so a
    trailing new line is refused too."""
    return isinstance(server, str) and mcp_registry.NAME_RE.fullmatch(server) is not None


class ServerNotFound(LookupError):
    """The org holds no connected server of that name."""


class ListFailed(Exception):
    """The server gave no list. ``reason`` is one of the ``REASON_*`` codes."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class RefreshTooSoon(Exception):
    """A refresh of the same server ran less than the interval ago."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(str(retry_after))
        self.retry_after = retry_after


#: The type of the function that reads the raw items of one server. A test
#: gives a fake one. The production function is :func:`_sdk_list`.
Lister = Callable[[Any], Awaitable[Sequence[Any]]]


@dataclass(frozen=True)
class ToolList:
    """The cleaned list of one server."""

    tools: list[dict[str, Any]]
    truncated: bool
    #: The hash of the server that gave the list (``_identity``).
    identity: str = ""


def _url_part(server: Any) -> str:
    """What stands for the URL in :func:`_identity`: ``url_ref``, or ``url``
    on an object that no registry read made (a test double)."""
    ref = getattr(server, "url_ref", None)
    if ref is None:
        ref = getattr(server, "url", "")
    return str(ref or "")


def _identity(server: Any) -> str:
    """The hash of the connection identity of one server: its URL ref, its
    ``connected_by`` and its ``created_at``.

    None of the three is a secret, and ``enabled_meta`` gives them with no
    blob opened. A new server with an old name gets another hash: another
    url, and also the same url that another admin or a new row connected
    (STU-I11a, the rule of the B1b-2 review).

    INT-SEC-1 release 2 (F1). The two sides of each check are a metadata read
    (``enabled_meta``) and a run read (``servers_for_org``). The run read
    gives the sealed URL, and on a mask-only row the meta gives only the
    mask, so a hash of ``url`` would never match. So the URL part is
    ``StoredServer.url_ref``, which ``mcp._server`` takes from the META on
    both reads. On a mask-only row it is ``provider_meta.url_ref``: a random
    id that each writer of the URL sets anew when the URL changes, and keeps
    when it stays. It is no hash of the URL, and it opens no blob. On a row
    of before it is ``provider_meta.url``, so the hash of an old row is the
    hash of before and its cached list does not miss at the deploy. A row
    that a mask-only writer saves gets a new hash, so its cached list misses
    once, and the next refresh fills it."""
    created = getattr(server, "created_at", None)
    parts = [_url_part(server), str(getattr(server, "connected_by", "") or ""),
             created.isoformat() if hasattr(created, "isoformat") else str(created or "")]
    text = json.dumps(parts, ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()[:32]


def _answer_identity(server: Any) -> str:
    """:func:`_identity` and the ``updated_at`` of the row, for the key of a
    live answer only.

    A re-save by the same admin with a new header or a new token keeps
    :func:`_identity`, so the answer of the old token must not serve. Each
    write of the row sets ``updated_at``. The time is not a secret, and
    ``enabled_meta`` gives it with no blob opened. It is NOT in
    :func:`_identity`: a token refresh and a status write set it too, so the
    catalog would drop the rows of an OAuth server at each refresh."""
    updated = getattr(server, "updated_at", None)
    stamp = updated.isoformat() if hasattr(updated, "isoformat") else str(updated or "")
    text = json.dumps([_identity(server), stamp], ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()[:32]


def _scope_open(meta: Any) -> bool:
    """True when the ``agent_scope`` of the server holds ``*``. A preview and a
    refresh are no agent, so a server of ``[]`` or of named agents fails
    closed."""
    return "*" in tuple(getattr(meta, "agent_scope", None) or ())


#: The public names of the two checks, for a reader outside this module
#: (``connections/facts.py``). One rule, never a copy.
scope_open = _scope_open


@dataclass(frozen=True)
class Refreshed:
    """What a refresh gives the route. It holds no url and no header."""

    server: str
    ok: bool
    tools: int = 0
    truncated: bool = False
    reason: str | None = None
    #: B1b-3 review: ``{tool, text_hash, changed}`` of each tool of the new
    #: list. It holds no description, so an admin compares the hash with the
    #: catalog row that they read.
    items: tuple[dict[str, Any], ...] = ()


# ── The cleaning of one list ────────────────────────────────────────────────


def _field(item: Any, name: str) -> Any:
    if isinstance(item, Mapping):
        return item.get(name)
    return getattr(item, name, None)


def _annotations(raw: Any) -> dict[str, bool] | None:
    """The hints of one tool as a plain mapping, or None.

    An SDK client gives a ``ToolAnnotations`` object, and a JSON client gives
    a mapping. Both become a dict of the real booleans of
    ``MCP_HINT_NAMES``, so ``mcp_actions.tool_hints`` reads the same hints
    as the gate does (trap 3)."""
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        found = {n: raw.get(n) for n in MCP_HINT_NAMES}
    else:
        found = {n: getattr(raw, n, None) for n in MCP_HINT_NAMES}
    hints = {n: v for n, v in found.items() if isinstance(v, bool)}
    return hints or None


def clean_tools(items: Iterable[Any]) -> ToolList:
    """The cleaned list of one server: one mapping for each tool.

    Each mapping holds ``name``, ``title``, ``description``, ``annotations``,
    ``inputSchema`` and ``outputSchema``, and nothing else but the two flags
    of B1b-6 S2. The title and the description are
    ``mcp_actions.approve_text``: clean and whole up to the approve cap. A
    text over the cap is cut there, and ``title_too_large`` or
    ``description_too_large`` is True. Each schema is
    ``mcp_actions.canonical_schema``, so a schema over the cap is a marker.
    A hidden character in a raw text or schema adds ``hidden_text``
    (``mcp_actions.cache_fields``).
    A name that the ``uses`` grammar refuses is left out.
    Two items of one name give one, with the stricter class. The list keeps
    :data:`MAX_TOOLS` items at most. It reads :data:`MAX_LISTED` raw items
    at most, and more than that sets ``truncated``."""
    raw = list(islice(items, MAX_LISTED + 1))
    cut = len(raw) > MAX_LISTED
    cleaned: list[dict[str, Any]] = []
    for item in raw[:MAX_LISTED]:
        name = _field(item, "name")
        if not isinstance(name, str) or not _TOOL_NAME.fullmatch(name):
            continue
        fields = mcp_actions.cache_fields(
            title=_field(item, "title"), description=_field(item, "description"),
            input_schema=_field(item, "inputSchema"),
            output_schema=_field(item, "outputSchema"))
        cleaned.append({"name": name, "annotations": _annotations(_field(item, "annotations")),
                        **fields})
    unique = [dict(t) for t in mcp_actions.unique_tools(cleaned)]
    return ToolList(tools=unique[:MAX_TOOLS], truncated=cut or len(unique) > MAX_TOOLS)


# ── The read of one server ──────────────────────────────────────────────────


async def _pages(client: Any, url: str,
                 on_initialized: Callable[[], None] | None = None,
                 terminate_on_close: bool = True) -> list[Any]:
    """The ``tools/list`` pages of one session, at most :data:`MAX_PAGES`
    pages and :data:`MAX_LISTED` + 1 items. *on_initialized* runs when the
    server answered ``initialize``, for :func:`handshake`."""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with streamable_http_client(
            url, http_client=client, terminate_on_close=terminate_on_close) as streams:
        read, write = streams[0], streams[1]
        async with ClientSession(read, write) as session:
            await session.initialize()
            if on_initialized is not None:
                on_initialized()
            items: list[Any] = []
            cursor: str | None = None
            for _ in range(MAX_PAGES):
                page = await session.list_tools(cursor)
                room = MAX_LISTED + 1 - len(items)
                items.extend(islice(getattr(page, "tools", None) or [], room))
                cursor = getattr(page, "nextCursor", None)
                if not cursor or len(items) > MAX_LISTED:
                    break
            return items


async def _sdk_list(
    server: Any, work: Callable[[Any, str], Awaitable[Any]] = _pages,
) -> Sequence[Any]:
    """The raw ``tools/list`` items of ONE server, through the pinned client
    (:func:`_pinned`). :func:`handshake` gives its own *work*."""
    return await _pinned(server, work, total=MAX_READ_BYTES)


async def _pinned(server: Any, work_of: Callable[[Any, str], Awaitable[Any]], *,
                  total: int) -> Any:
    """Run *work_of* on ONE session of the pinned client of *server*.

    The one place here that builds a client, so :func:`_sdk_list` and
    :func:`_sdk_call` are the only functions that send a request.
    ``outbound_guard`` refuses an address that is not public, another origin
    and each redirect. The budget caps the bytes while they are read. The
    SDK can swallow the error of its own reader, so the read also waits on
    ``budget.tripped`` and stops the session at once when a cap fires."""
    from gateway import outbound_guard

    budget = outbound_guard.AnswerBudget(per_answer=MAX_ANSWER_BYTES, total=total)
    # LNK-3b: the one branch. A URL row gets the pinned URL client, and a
    # ``link`` row the link transport with the fixed link URL (§3.8.3).
    url = outbound_guard.url_for(server)
    client = await outbound_guard.client_for(server, budget=budget)
    try:
        # The pinned transport sends to the one origin of the URL only, so
        # the headers of the server can never reach another host.
        client.headers.update(dict(server.headers))
        # Set AFTER the stored headers, so a stored header cannot ask for a
        # coded answer. The transport sets it on each request too.
        client.headers["Accept-Encoding"] = "identity"
        work = asyncio.ensure_future(work_of(client, url))
        trip = asyncio.ensure_future(budget.tripped.wait())
        try:
            await asyncio.wait({work, trip}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (work, trip):
                task.cancel()
            # ``gather`` keeps the faults of the two tasks, and a cancel of
            # this read itself still reaches the caller.
            await asyncio.gather(work, trip, return_exceptions=True)
        if budget.tripped.is_set():
            raise outbound_guard.AnswerTooLarge(_host(url), "too large")
        return work.result()
    finally:
        await client.aclose()


def _host(url: str) -> str:
    from urllib.parse import urlsplit

    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def _causes(exc: BaseException) -> list[BaseException]:
    """*exc*, each exception of its groups and each cause and context, once."""
    seen: list[BaseException] = []
    stack = [exc]
    while stack and len(seen) < 64:
        cur = stack.pop()
        if cur is None or any(cur is s for s in seen):
            continue
        seen.append(cur)
        if isinstance(cur, BaseExceptionGroup):
            stack.extend(cur.exceptions)
        stack.extend((cur.__cause__, cur.__context__))
    return seen


def _reason(exc: BaseException) -> str:
    """The reason code of a failed read. An exception inside the task group
    of the SDK comes back in a group or as a cause, so each one is read."""
    from gateway import outbound_guard

    found = _causes(exc)
    if any(isinstance(e, outbound_guard.AnswerTooLarge) for e in found):
        return REASON_TOO_LARGE
    if any(isinstance(e, outbound_guard.OutboundRefused) for e in found):
        return REASON_REFUSED
    if any(isinstance(e, TimeoutError) for e in found):
        return REASON_TIMEOUT
    return REASON_UNREACHABLE


def _record_failure(failure: BaseException, name: str) -> None:
    """The capture site C7 of the failure log (TOF-2d,
    ``tool_failure_log.md`` §4.2 and §4.3). Never raises.

    The code comes from the map of §4.3 (``failure_log.mcp_error_code``).
    *name* is the server, or the server and the tool: tenant text, so the
    writer keeps it in the tenant column only. The writer reads the tenant
    of the request, never the *org* argument (R5). Its mark of the request
    stops the door site D2, so the 502 that the route then answers writes
    no second record. ``cache_unavailable`` is our Redis, so no site here
    records it."""
    try:
        from acb_common import failure_log

        failure_log.record_tool_failure(
            failure, source="mcp_call", error_code=failure_log.mcp_error_code(failure),
            tool=name, kind="mcp", surface="studio")
    except Exception as exc:  # the class only: the answer stays
        _log.debug("studio.mcp_tools.capture_failed", kind=type(exc).__name__)


async def list_tools(org: str, server: str, *, lister: Lister | None = None) -> ToolList:
    """One ``tools/list`` read of the server *server* of *org*, cleaned.

    *org* comes from the session of the caller, never from request input
    (R5). The server must be a connected server of that org, else
    :class:`ServerNotFound`. A failure or a timeout raises
    :class:`ListFailed` with a reason code."""
    if not _server_key(server):
        raise ServerNotFound(server)
    # The registry seam caps its own OAuth refresh (``mcp.REFRESH_BUDGET_S``),
    # so the timeout below does not cancel a refresh under its row lock.
    return await _list_stored(await _stored(org, server), lister)


async def _stored(org: str, server: str) -> Any:
    """The connected server *server* of *org*, with its headers, through the
    one run reader ``servers_for_org``, or :class:`ServerNotFound`."""
    found = await mcp_registry.servers_for_org(org, oauth_wanted=lambda s: s.name == server)
    stored = next((s for s in found if s.name == server), None)
    if stored is None:
        raise ServerNotFound(server)
    return stored


async def _list_stored(stored: Any, lister: Lister | None) -> ToolList:
    """One ``tools/list`` read of the server *stored*, cleaned, under the one
    deadline. A failure raises :class:`ListFailed` with a reason code."""
    server = str(stored.name)
    try:
        async with asyncio.timeout(READ_TIMEOUT_S):
            raw = await (lister or _sdk_list)(stored)
    except Exception as exc:
        reason = _reason(exc)
        _log.warning("studio.mcp_tools.failed", name=server, reason=reason,
                     kind=type(exc).__name__)
        _record_failure(exc, server)  # TOF-2d, C7
        raise ListFailed(reason) from None
    return replace(clean_tools(raw), identity=_identity(stored))


# ── The console Test (task 4625) ────────────────────────────────────────────

async def handshake(server: Any) -> int:
    """One MCP ``initialize`` and ``tools/list`` of *server*, through
    :func:`_sdk_list`, under a hard deadline. The count of its tools.

    The console Test calls it, with the stored headers of the server. A plain
    GET said "answered" for any web page. A failure raises, and
    ``mcp_probe.failure_code`` names it. It writes no cache and no failure
    record.

    **The deadline is hard** (review of task 4625). It ends the session with no
    ``DELETE``, it closes the client, and it waits at most
    :data:`HANDSHAKE_CLOSE_S` for the close. A server that drips bytes cannot
    hold the request.

    **The SDK logs nothing here.** The SDK writes the answer of a server into
    its log lines, and a server can echo the stored header.

    The SDK waits for ever for an answer that is not an MCP answer. So a wait
    that ends after an HTTP answer and before ``initialize`` is
    :class:`NotMcp`, and not a timeout."""
    seen: dict[str, Any] = {"answered": False, "initialized": False, "client": None}

    async def _answered(response: Any) -> None:
        if response.is_success:
            seen["answered"] = True
        elif response.status_code == 400:
            # ``mcp_probe`` looks for ``invalid_token`` in this body (task
            # 4721). The SDK streams, so read it now. The budget caps it.
            await response.aread()

    async def _work(client: Any, url: str) -> list[Any]:
        seen["client"] = client
        client.event_hooks = {"response": [_answered]}
        return await _pages(client, url, lambda: seen.update(initialized=True),
                            terminate_on_close=False)

    quiet = _QUIET_SDK.set(True)
    try:
        task = asyncio.ensure_future(_sdk_list(server, _work))
    finally:
        _QUIET_SDK.reset(quiet)
    try:
        done, _ = await asyncio.wait({task}, timeout=HANDSHAKE_TIMEOUT_S)
        if not done:
            raise TimeoutError
        items = task.result()
    except Exception as exc:
        if seen["answered"] and not seen["initialized"]:
            raise NotMcp() from exc
        raise
    finally:
        if not task.done():
            await _abandon(task, seen["client"])
    return len(clean_tools(items).tools)


async def _abandon(task: asyncio.Future[Any], client: Any) -> None:
    """Stop a handshake that passed its deadline: cancel it, close its client,
    and wait at most :data:`HANDSHAKE_CLOSE_S` for both."""
    task.cancel()
    closing = [task]
    if client is not None:
        closing.append(asyncio.ensure_future(client.aclose()))
    await asyncio.wait(closing, timeout=HANDSHAKE_CLOSE_S)
    for left in closing:
        # A fault of a task that nobody awaits is read here, and dropped.
        left.add_done_callback(lambda done: done.cancelled() or done.exception())


class NotMcp(Exception):
    """An address that answered HTTP, but not ``initialize``. The code of it is
    in ``connections/mcp_probe.py``."""


def causes(exc: BaseException) -> list[BaseException]:
    """:func:`_causes`, for ``connections/mcp_probe.py``."""
    return _causes(exc)


# ── The cache ───────────────────────────────────────────────────────────────


def _redis() -> Any:
    from acb_common import tenant_redis

    return tenant_redis.get_tenant_redis()


def _scope(org: str) -> Any:
    from acb_common import tenant_redis

    return tenant_redis.organization_scope(org)


def _key(*parts: str) -> Any:
    from acb_common import tenant_redis

    return tenant_redis.key(NAMESPACE, *parts)


def _decode(raw: Any) -> tuple[list[dict[str, Any]], float, str] | None:
    """The tools, ``fetched_at`` and identity of one cached value, or None for
    a value that is not ours."""
    if not isinstance(raw, str | bytes):
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(value, dict) or value.get("v") != CACHE_VERSION:
        return None
    tools = value.get("tools")
    fetched = value.get("fetched_at")
    identity = value.get("identity")
    if (not isinstance(tools, list) or isinstance(fetched, bool)
            or not isinstance(fetched, int | float) or not isinstance(identity, str)):
        return None
    return [t for t in tools if isinstance(t, dict)], float(fetched), identity


async def _store(org: str, server: str, listed: ToolList) -> None:
    value = json.dumps({
        "v": CACHE_VERSION,
        "tools": listed.tools,
        "truncated": listed.truncated,
        "fetched_at": _now(),
        "identity": listed.identity,
    })
    client = _redis()
    with _scope(org):
        await client.setex(_key("tools", server), LIST_TTL_S, value)
        index = _key("index")
        await client.hset(index, server, "1")
        await client.expire(index, LIST_TTL_S)


async def _forget(org: str, server: str, started: float) -> bool:
    """Drop the list of ONE server after a failed read that began at *started*.

    A list that is NEWER than *started* comes from a newer refresh, so it
    stays. Each other list goes, also when the slot of this refresh has
    expired. The lists of the other servers always stay."""
    client = _redis()
    with _scope(org):
        key = _key("tools", server)
        decoded = _decode(await client.get(key))
        if decoded is not None and decoded[1] > started:
            return False
        await client.delete(key)
        await client.hdel(_key("index"), server)
    return True


async def _claim_refresh(org: str, server: str) -> float:
    """Take the refresh slot of one server and give the start time, or raise
    :class:`RefreshTooSoon`."""
    client = _redis()
    with _scope(org):
        slot = _key("refresh", server)
        if await client.set(slot, "1", nx=True, ex=REFRESH_INTERVAL_S):
            return _now()
        left = int(await client.ttl(slot))
    raise RefreshTooSoon(left if left > 0 else REFRESH_INTERVAL_S)


class RefreshRefused(Exception):
    """The member may not refresh this server, or the org holds no such
    connected server. One class for each case, so the answer does not say
    which (I11a review). ``reason`` is a ``LIVE_*`` code, for the log only."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


async def refresh(org: str, server: str, *, may_use: Callable[[str], bool],
                  lister: Lister | None = None) -> Refreshed:
    """Read ONE server of *org* and fill its cache (the member action).

    A bad key is :class:`ServerNotFound`. Then, before any slot and any read
    of a credential, the same two checks as the live read (I11a review):
    the member's access allows ``integrations:use:mcp-<server>`` (*may_use*,
    the ``has_permission`` of the session), and the connected server of
    *org* has ``*`` in its ``agent_scope``. A miss of either, and a server
    that the org does not hold, raise :class:`RefreshRefused`. A failed read
    drops the list of that server only, unless the stored list is newer than
    the start of this refresh. ``RefreshTooSoon`` reaches the caller. A
    Redis fault reaches the caller too."""
    if not _server_key(server):
        raise ServerNotFound(server)
    if not _may_use(may_use, server):
        raise RefreshRefused(LIVE_NO_GRANT)
    # LNK-4b part b: "fresh". The refresh calls the server, so a stale link
    # row is no connected server here: RefreshRefused, as for no such server.
    meta = next((s for s in await mcp_registry.enabled_meta(org, link_filter="fresh")
                 if s.name == server and s.enabled is True), None)
    if meta is None:
        raise RefreshRefused(LIVE_NO_SERVER)
    if not _scope_open(meta):
        raise RefreshRefused(LIVE_NO_SCOPE)
    started = await _claim_refresh(org, server)
    try:
        listed = await list_tools(org, server, lister=lister)
    except ListFailed as failed:
        await _forget(org, server, started)
        return Refreshed(server=server, ok=False, reason=failed.reason)
    await _store(org, server, listed)
    approved = await _approvals_or_none(org)
    items = tuple({"tool": t["name"], "text_hash": mcp_actions.tool_text_hash_v2(t),
                   "changed": mcp_actions.tool_changed(approved, server, t)}
                  for t in listed.tools)
    return Refreshed(server=server, ok=True, tools=len(listed.tools),
                     truncated=listed.truncated, items=items)


# ── The approval of the text of one tool (STU-B1b-3) ────────────────────────

#: The fewest seconds between two approvals of one tool of one org.
APPROVE_INTERVAL_S = 5


class ToolNotListed(LookupError):
    """The fresh list of the server holds no tool of that name."""


class TextChanged(Exception):
    """The text of the tool in the fresh list is not the text that the admin
    read: its hash is not ``expected_hash``. Nothing is written."""


class ToolTooLarge(Exception):
    """B1b-6 S2: the title, the description or a schema of the tool is over
    the approve cap of ``mcp_actions`` (``tool_too_large``). Nothing is
    written."""


class ToolHiddenText(Exception):
    """B1b-6 S2 review P1: the title, the description or a schema of the tool
    holds a hidden character (``tool_hidden_text``). Nothing is written."""


class ListNotFresh(Exception):
    """The server has no cached list that is fresh and of the identity of
    now. The admin refreshes the server first."""


@dataclass(frozen=True)
class Approved:
    """What an approval gives the route. It holds no text of the tool."""

    server: str
    tool: str
    cls: str
    text_hash: str


async def _claim_approval(org: str, server: str, tool: str) -> None:
    """Take the approval slot of one tool, or raise :class:`RefreshTooSoon`."""
    client = _redis()
    with _scope(org):
        slot = _key("approve", server, tool)
        if await client.set(slot, "1", nx=True, ex=APPROVE_INTERVAL_S):
            return
        left = int(await client.ttl(slot))
    raise RefreshTooSoon(left if left > 0 else APPROVE_INTERVAL_S)


async def _save_approval(org: str, server: str, tool: str, text_hash: str,
                         member: str) -> None:
    """Write ONE approval of *org* under ``tenant_session(org)``."""
    from gateway.db import tenant_session

    async with tenant_session(org) as db:
        await mcp_approvals.upsert(db, server=server, tool=tool, text_hash=text_hash,
                                   member=member)


async def approve_tool(org: str, server: str, tool: str, *, member: str,
                       expected_hash: str) -> Approved:
    """Approve the CURRENT text of ONE tool of a server of *org* (B1b-3).

    *org* and *member* come from the session, never from request input
    (R5). The route checks the right of the member first. The order:

    1. A bad server key or tool name is :class:`ServerNotFound`.
    2. The server is a connected server of *org* (``enabled_meta``), else
       :class:`ServerNotFound`. So a server of another org writes nothing.
    3. The cached list of the server is younger than :data:`FRESH_S` and of
       the ``_identity`` of the server of now, else :class:`ListNotFresh`.
       The approval never reads a server itself.
    4. The tool is in that list (``unique_tools``), else :class:`ToolNotListed`.
    4b. B1b-6 S2: the tool is not over the approve cap
       (``mcp_actions.tool_too_large``), else :class:`ToolTooLarge`. It
       holds no hidden character (``mcp_actions.tool_hidden_text``), else
       :class:`ToolHiddenText`.
    4a. Compare and approve (B1b-3 review): the hash of THAT item equals
       *expected_hash*, the ``text_hash`` of the row that the admin read.
       Else :class:`TextChanged`, and nothing is written. So a server that
       changes a tool between the read and the click never gets the new
       text approved.
    5. One slot of :data:`APPROVE_INTERVAL_S` holds for each tool, else
       :class:`RefreshTooSoon`.
    6. The hash of THAT item (``mcp_actions.tool_text_hash_v2``) is written
       for the member, with hash version 2. A Redis or database fault
       reaches the caller."""
    if not _server_key(server) or not isinstance(tool, str) or not _TOOL_NAME.fullmatch(tool):
        raise ServerNotFound(server)
    # LNK-4b part b: "flag" (the flag only), not "fresh" (the flag and the
    # 60 s health). The approval makes no call through the link, so an admin
    # can approve a tool while the machine is off. The owner confirmed the
    # "flag" choice on 5 Dec 2026 (task 5190).
    meta = next((s for s in await mcp_registry.enabled_meta(org, link_filter="flag")
                 if s.name == server and s.enabled is True), None)
    if meta is None:
        raise ServerNotFound(server)
    client = _redis()
    with _scope(org):
        decoded = _decode(await client.get(_key("tools", server)))
    if decoded is None:
        raise ListNotFresh(server)
    tools, fetched, identity = decoded
    if identity != _identity(meta) or not 0 <= _now() - fetched <= FRESH_S:
        raise ListNotFresh(server)
    item = next((t for t in mcp_actions.unique_tools(tools) if t.get("name") == tool), None)
    if item is None:
        raise ToolNotListed(tool)
    if mcp_actions.tool_too_large(item):
        raise ToolTooLarge(tool)
    if mcp_actions.tool_hidden_text(item):
        raise ToolHiddenText(tool)
    text_hash = mcp_actions.tool_text_hash_v2(item)
    if not isinstance(expected_hash, str) or text_hash != expected_hash:
        raise TextChanged(tool)
    await _claim_approval(org, server, tool)
    await _save_approval(org, server, tool, text_hash, member)
    cls = mcp_actions.mcp_tool_class(mcp_actions.tool_hints(item.get("annotations")),
                                     always_confirm=meta.always_confirm)
    return Approved(server=server, tool=tool, cls=cls, text_hash=text_hash)


async def _approvals(org: str) -> dict[tuple[str, str], str]:
    """The approved hashes of the tools of *org* (B1b-3), in ONE query under
    ``tenant_session(org)``. *org* comes from the session, never from request
    input. A fault reaches the caller, and each caller fails closed."""
    from gateway.db import tenant_session

    async with tenant_session(org) as db:
        return await mcp_approvals.approved_hashes(db)


async def _approvals_or_none(org: str) -> dict[tuple[str, str], str] | None:
    """:func:`_approvals`, or None when the read fails. None makes each tool
    changed."""
    try:
        return await _approvals(org)
    except Exception as exc:
        _log.warning("studio.mcp_tools.approvals_unavailable", kind=type(exc).__name__)
        return None


async def catalog_tools(org: str, *, may_use: Callable[[str], bool] | None,
                        states: list[dict[str, Any]] | None = None,
                        link_filter: mcp_registry.LinkFilter = "fresh",
                        ) -> tuple[list[dict[str, Any]], bool]:
    """The ``mcp`` rows of the catalog of *org* for ONE member, and ``stale``.

    STU-I11a-f1: *may_use* is the ``has_permission`` of the member, and it has
    no default. A *may_use* that is not callable gives no row, no ``stale``
    and no read (fail closed). The servers come first, from
    ``mcp.enabled_meta``. Each server that :func:`visible_server` refuses (no
    grant ``integrations:use:mcp-<server>``, or an ``agent_scope`` with no
    ``*``) is dropped BEFORE the cache and the approvals are read. It gives no
    row and no ``stale``. With no server left, the answer is ``([], False)``.

    It reads the cache, and NEVER a server. It serves the last good list of
    each server that is left, at any age up to :data:`LIST_TTL_S`, when the
    hash of the list equals the hash of the server of now. ``stale`` is true
    when the index is empty, when such a server has no list or a list of
    another identity, or when a list is older than :data:`FRESH_S`. A Redis
    or database fault gives no row and ``stale: true``, because the catalog
    must still answer.

    B1b-3: the approvals of the org come in ONE query, after the cache read.
    A tool with no approval or another hash is ``changed: true`` and class
    class B. A failed read of the approvals makes each tool changed.

    B1b-5: a caller that gives *states* gets one :func:`_server_states` item
    for each of the same servers, from the same two reads. So a server with
    no list is named. It stays empty on a fault.

    LNK-4b part b: *link_filter* goes to ``enabled_meta``. The Studio catalog
    takes ``"fresh"`` (the default). The catalog check of a skill takes
    ``"flag"`` (``routes/studio/skills._catalog_ids``)."""
    if not callable(may_use):
        return [], False
    try:
        servers = [s for s in await mcp_registry.enabled_meta(org, link_filter=link_filter)
                   if visible_server(may_use, s)]
        if not servers:
            return [], False
        client = _redis()
        with _scope(org):
            cached = await client.hgetall(_key("index"))
        if not cached:
            if states is not None:
                states.extend(_server_states(servers, {}))
            return [], True
        with _scope(org):
            values = await client.mget([_key("tools", s.name) for s in servers])
    except Exception as exc:
        _log.warning("studio.mcp_tools.cache_unavailable", kind=type(exc).__name__)
        return [], True
    tools: dict[str, list[dict[str, Any]]] = {}
    now = _now()
    served = _lists_of_now(servers, values)
    if states is not None:
        states.extend(_server_states(servers, served))
    stale = len(served) < len(servers)
    for name, (listed, fetched) in served.items():
        tools[name] = listed
        if now - fetched > FRESH_S:
            stale = True
    approved = await _approvals_or_none(org) if tools else {}
    return mcp_actions.mcp_rows(servers, tools, approved=approved), stale


def _server_states(servers: Sequence[Any],
                   served: Mapping[str, tuple[list[dict[str, Any]], float]],
                   ) -> list[dict[str, Any]]:
    """STU-B1b-5. ``{server, listed, fetched_at, stale}`` for each server of
    *servers*, with no tool data. *served* is :func:`_lists_of_now`."""
    now = _now()
    out: list[dict[str, Any]] = []
    for name in sorted(str(s.name) for s in servers if _server_key(s.name)):
        fetched = served[name][1] if name in served else None
        out.append({"server": name, "listed": fetched is not None, "fetched_at": fetched,
                    "stale": fetched is None or now - fetched > FRESH_S})
    return out


def _lists_of_now(servers: Sequence[Any], values: Sequence[Any],
                  ) -> dict[str, tuple[list[dict[str, Any]], float]]:
    """The cached list and ``fetched_at`` of each server of *servers*, when
    the list is of the ``_identity`` of the server of now. *values* are the
    raw cache values, in the order of *servers*. THE one rule of
    :func:`catalog_tools` and :func:`skill_tools`."""
    out: dict[str, tuple[list[dict[str, Any]], float]] = {}
    for server, raw in zip(servers, values, strict=True):
        decoded = _decode(raw)
        if decoded is None or decoded[2] != _identity(server):
            continue
        out[server.name] = (decoded[0], decoded[1])
    return out


async def skill_tools(org: str, servers: Sequence[Any]) -> dict[str, list[dict[str, Any]]]:
    """TOF-5a-1. The cached tools of each server of *servers*, for a skill.

    *org* is the bound tenant of the run, and *servers* are rows of
    ``mcp.enabled_meta(org)`` that the run's lookahead passed. It reads the
    cache only, and NEVER a server. A list of another identity gives no
    entry, as in :func:`catalog_tools`. A list of any age up to
    :data:`LIST_TTL_S` serves, because the approval hash covers its text. A
    Redis fault reaches the caller, and the caller fails closed."""
    if not servers:
        return {}
    client = _redis()
    with _scope(org):
        values = await client.mget([_key("tools", s.name) for s in servers])
    return {name: listed for name, (listed, _f) in _lists_of_now(servers, values).items()}


def visible_server(may_use: Callable[[str], bool], meta: Any) -> bool:
    """True when the member may see the server *meta* in the catalog
    (STU-I11a-f1). These are the two checks of :func:`refresh` and
    :func:`call_read_tool`: the grant (:func:`_may_use`) and the scope
    (:func:`_scope_open`)."""
    return _may_use(may_use, str(getattr(meta, "name", ""))) and _scope_open(meta)


def grant_refused(uses: str, may_use: Callable[[str], bool] | None) -> bool:
    """True when *uses* is an ``mcp:<server>.<tool>`` id and the member may not
    use that server (STU-I11a-f1). It reads nothing: the grant needs only the
    server name. So the answer does not depend on whether the server exists.
    A publish and a skill save use it to give a plain sentence."""
    ref = parse_uses(uses)
    if ref is None or ref.source != "mcp" or not ref.server:
        return False
    return not _may_use(may_use, ref.server)


# ── The live read of one class A tool (STU-I11a) ────────────────────────────

#: The namespace of each key of a live answer: ``cc:<org>:studio-live:...``.
LIVE_NAMESPACE = "studio-live"
#: The seconds that one live answer lives in the cache.
ANSWER_TTL_S = 60
#: The most bytes of all the answers of one ``tools/call`` session.
MAX_CALL_BYTES = MAX_ANSWER_BYTES
#: The most items that a live answer keeps of each array: its rows.
MAX_ROWS = 50
#: The most characters of each text of a live answer.
TEXT_CHARS = 4000
#: The most characters of all the texts of one live answer.
MAX_RESULT_CHARS = 200_000
#: The most values of one live answer.
MAX_NODES = 10_000
#: The deepest nesting that a live answer keeps.
MAX_DEPTH = 8
#: The most keys that a live answer keeps of each object.
MAX_KEYS = 100
#: The version of the shape of a cached live answer.
ANSWER_VERSION = 1

#: The reason of a ``tools/call`` answer with ``isError``. It is an error,
#: never data.
REASON_TOOL_ERROR = "tool_error"
#: The reason of a cache that does not answer. The live read fails closed.
REASON_CACHE = "cache_unavailable"

#: The reasons of :class:`LiveRefused`. Each one sends nothing more.
LIVE_NO_SERVER = "server_not_found"
LIVE_NO_TOOL = "tool_unknown"
LIVE_NOT_A = "not_class_a"
LIVE_NEEDS_CARD = "needs_card"
LIVE_CHANGED = "server_changed"
LIVE_BAD_INPUT = "bad_input"
LIVE_NO_GRANT = "grant_denied"
LIVE_NO_SCOPE = "scope_denied"
#: B1b-3: the tool has no approval, or its text differs from the approved one.
LIVE_TOOL_CHANGED = "tool_changed"

#: The most live reads that make a network call, for one member in one
#: window of :data:`RATE_WINDOW_S`, and for one org. A cache hit is free.
MEMBER_CALLS_PER_WINDOW = 10
ORG_CALLS_PER_WINDOW = 60
RATE_WINDOW_S = 60
#: The most live reads of one org that hold the network at one time, in this
#: process. The gateway runs one uvicorn worker (``invoke.WRITERS_PER_ORG``
#: has the same reason), so a count in the process is the count of the box,
#: and a crash cannot leave a count behind as a Redis counter can.
LIVE_PER_ORG = 3

_LIVE_IN_FLIGHT: dict[str, int] = {}


def mcp_service(name: str) -> str:
    """The service of an MCP server in ``integrations:use:<service>``.

    The same rule as ``orchestrator._maf_mcp.mcp_service``, which the agent
    run checks. A service never imports another service, so the parity test
    ``test_studio_live_preview.py::test_the_service_name_is_the_rule_of_the_run``
    holds the two equal."""
    return f"mcp-{name}"


class LiveLimited(Exception):
    """The live read is over a limit, and it sends nothing. ``retry_after`` is
    the seconds to wait."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(str(retry_after))
        self.retry_after = retry_after


class LiveRefused(Exception):
    """The live read does not call the tool. ``reason`` is a ``LIVE_*`` code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class LiveRead:
    """One live answer of a class A tool. It holds no url and no header."""

    server: str
    result: dict[str, Any]
    truncated: bool
    fetched_at: float
    cached: bool = False


#: The type of the function that sends one ``tools/call``. A test gives a
#: fake one. The production function is :func:`_sdk_call`.
Caller = Callable[[Any, str, dict[str, Any]], Awaitable[Any]]


async def _call_once(client: Any, url: str, tool: str, args: dict[str, Any]) -> Any:
    """ONE ``tools/call`` on one session. It uses ``send_request`` and not
    ``call_tool``, because ``call_tool`` reads ``tools/list`` again to check
    an output schema. So the session sends ``initialize`` and one call."""
    from mcp import ClientSession, types
    from mcp.client.streamable_http import streamable_http_client

    request = types.ClientRequest(types.CallToolRequest(
        params=types.CallToolRequestParams(name=tool, arguments=args)))
    async with (streamable_http_client(url, http_client=client) as streams,
                ClientSession(streams[0], streams[1]) as session):
        await session.initialize()
        return await session.send_request(request, types.CallToolResult)


async def _sdk_call(server: Any, tool: str, args: dict[str, Any]) -> Any:
    """The raw ``tools/call`` answer of ONE tool of ONE server, through the
    pinned client with a budget (:func:`_pinned`)."""
    async def _work(client: Any, url: str) -> Any:
        return await _call_once(client, url, tool, args)

    return await _pinned(server, _work, total=MAX_CALL_BYTES)


class _Shaper:
    """The cut and the clean of one live answer. Each text goes through
    ``strip_hidden``, before and after its cut. Each array keeps
    :data:`MAX_ROWS` items. Each cut sets ``truncated``."""

    def __init__(self) -> None:
        self.truncated = False
        self.chars = 0
        self.nodes = 0

    def text(self, raw: str, cap: int = TEXT_CHARS) -> str:
        clean = strip_hidden(raw)
        room = min(cap, max(0, MAX_RESULT_CHARS - self.chars))
        if len(clean) > room:
            self.truncated = True
            clean = strip_hidden(clean[:room])
        self.chars += len(clean)
        return clean

    def value(self, raw: Any, depth: int = 0) -> Any:
        self.nodes += 1
        if self.nodes > MAX_NODES or depth > MAX_DEPTH:
            self.truncated = True
            return None
        if raw is None or isinstance(raw, bool):
            return raw
        if isinstance(raw, int):
            return raw
        if isinstance(raw, float):
            return raw if math.isfinite(raw) else None
        if isinstance(raw, str):
            return self.text(raw)
        if isinstance(raw, list | tuple):
            if len(raw) > MAX_ROWS:
                self.truncated = True
            return [self.value(v, depth + 1) for v in raw[:MAX_ROWS]]
        if isinstance(raw, Mapping):
            if len(raw) > MAX_KEYS:
                self.truncated = True
            out: dict[str, Any] = {}
            for k, v in islice(raw.items(), MAX_KEYS):
                whole = strip_hidden(str(k))
                key = strip_hidden(whole[:200])
                if len(whole) > 200:
                    self.truncated = True
                if self.chars + len(key) > MAX_RESULT_CHARS:
                    # No room is left, so the pair goes, and its key is never cut.
                    self.truncated = True
                    break
                if key in out:
                    # Two keys that clean to one text: the first stays.
                    self.truncated = True
                    continue
                self.chars += len(key)
                out[key] = self.value(v, depth + 1)
            return out
        self.truncated = True
        return None

    def item(self, raw: Any) -> dict[str, Any]:
        kind = _field(raw, "type")
        kind = kind if isinstance(kind, str) else ""
        if kind != "text":
            # An image, an audio clip or a resource: its kind only, no data.
            return {"type": self.text(kind, 32)}
        text = _field(raw, "text")
        text = text if isinstance(text, str) else ""
        if text.lstrip()[:1] in ("[", "{"):
            try:
                return {"type": "json", "data": self.value(json.loads(text))}
            except (ValueError, RecursionError):
                pass
        return {"type": "text", "text": self.text(text)}


def shape_result(raw: Any) -> tuple[dict[str, Any], bool]:
    """The capped, cleaned answer of one ``tools/call``, and ``truncated``.

    An answer with ``isError`` raises :class:`ListFailed` with
    :data:`REASON_TOOL_ERROR`, so an error of the tool never reads as data.
    The answer holds ``content`` (each item as text, as JSON data, or as its
    kind only) and ``structured``, and nothing else of the server."""
    if _field(raw, "isError") is True:
        raise ListFailed(REASON_TOOL_ERROR)
    shaper = _Shaper()
    content = _field(raw, "content")
    items: list[dict[str, Any]] = []
    if isinstance(content, list | tuple):
        if len(content) > MAX_ROWS:
            shaper.truncated = True
        items = [shaper.item(c) for c in content[:MAX_ROWS]]
    structured = _field(raw, "structuredContent")
    shaped = shaper.value(structured) if isinstance(structured, Mapping) else None
    return {"content": items, "structured": shaped}, shaper.truncated


def _live_key(*parts: str, namespace: str = LIVE_NAMESPACE) -> Any:
    from acb_common import tenant_redis

    return tenant_redis.key(namespace, *parts)


def _member_part(member: str) -> str:
    """The member as a key part: a hash, so no address sits in a key name."""
    return hashlib.sha256(member.strip().lower().encode("utf-8", "surrogatepass")).hexdigest()[:32]


def _input_part(identity: str, args: dict[str, Any]) -> str:
    """The hash of the input and of the server identity. So a new server with
    an old name never gets the answer of the old one."""
    try:
        text = json.dumps([identity, args], sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError):
        raise LiveRefused(LIVE_BAD_INPUT) from None
    return hashlib.sha256(text.encode("ascii")).hexdigest()


async def fresh_tool_list(org: str, meta: Any, load: Callable[[], Awaitable[Any]], *,
                          lister: Lister | None = None) -> ToolList:
    """THE one read of a tool list that a live call may trust (I11a).

    It holds both checks of the rule of the B1b-2 review. A cached list
    serves only when it is younger than :data:`FRESH_S` AND its identity
    equals ``_identity`` of the server *meta* of now. Else it reads a live
    ``tools/list`` of the server that *load* gives, and stores it as a
    refresh does. That server must have the identity of *meta*, else
    :class:`LiveRefused`. A cache that does not answer raises
    :class:`ListFailed` with :data:`REASON_CACHE` (fail closed)."""
    want = _identity(meta)
    try:
        client = _redis()
        with _scope(org):
            decoded = _decode(await client.get(_key("tools", meta.name)))
    except Exception as exc:
        _log.warning("studio.mcp_tools.cache_unavailable", kind=type(exc).__name__)
        raise ListFailed(REASON_CACHE) from None
    if decoded is not None:
        tools, fetched, identity = decoded
        if identity == want and 0 <= _now() - fetched <= FRESH_S:
            return ToolList(tools=tools, truncated=False, identity=identity)
    stored = await load()
    if _identity(stored) != want:
        raise LiveRefused(LIVE_CHANGED)
    listed = await _list_stored(stored, lister)
    try:
        await _store(org, meta.name, listed)
    except Exception as exc:
        # The list is live, so the call may still trust it.
        _log.warning("studio.mcp_tools.cache_unavailable", kind=type(exc).__name__)
    return listed


async def live_tool_schemas(org: str, meta: Any, load: Callable[[], Awaitable[Any]], *,
                            lister: Lister | None = None
                            ) -> tuple[ToolList, dict[str, Any]]:
    """A live ``tools/list`` of the server *meta*, and the raw ``inputSchema``
    of each tool (WS-SEM SEM-13a, ``semantic_model.md`` §10.5 "The schema
    source").

    The cache holds the canonical schema only (B1b-6 S2), and the profiler
    reads the raw one, so this read is always live. It calls *load*
    and refuses a server of another identity with :data:`LIVE_CHANGED`, as
    :func:`fresh_tool_list` does. It shares the ONE raw read of
    :func:`_list_stored`: the closure ``_keep_raw`` calls
    ``(lister or _sdk_list)(stored)`` once and keeps the raw items. So no
    second client exists.

    It gives the cleaned :class:`ToolList` and a map from a tool name to its
    raw ``inputSchema``. Only a name of the cleaned list gets a schema. A
    name that occurs two times in the raw list gets none, so the profiler
    never calls that tool. The cleaned list goes to the cache with
    :func:`_store`, as :func:`fresh_tool_list` does."""
    stored = await load()
    if _identity(stored) != _identity(meta):
        raise LiveRefused(LIVE_CHANGED)
    raw: list[Any] = []

    async def _keep_raw(server: Any) -> Sequence[Any]:
        items = list(await (lister or _sdk_list)(server))
        raw.extend(items)
        return items

    listed = await _list_stored(stored, _keep_raw)
    names = [_field(item, "name") for item in raw[:MAX_LISTED]]
    seen: dict[Any, int] = {}
    for name in names:
        if isinstance(name, str):
            seen[name] = seen.get(name, 0) + 1
    kept = {t["name"] for t in listed.tools}
    schemas = {name: _field(item, "inputSchema")
               for name, item in zip(names, raw[:MAX_LISTED], strict=True)
               if isinstance(name, str) and name in kept and seen[name] == 1}
    try:
        await _store(org, meta.name, listed)
    except Exception as exc:
        # The list is live, so the run may still trust it.
        _log.warning("studio.mcp_tools.cache_unavailable", kind=type(exc).__name__)
    return listed, schemas


def _class_a_item(listed: ToolList, meta: Any, tool: str,
                  approved: Mapping[tuple[str, str], str] | None) -> None:
    """Refuse unless *tool* is class A in the list *listed* of the server
    *meta*, its text is the approved text, its hints show a read, and its
    server is not set to always confirm.

    The class is the one class rule (``mcp_actions.mcp_tool_class``) on the
    list, never the label of the catalog. A duplicate name takes the
    stricter item (``unique_tools``). B1b-3: the item of THAT list must hash
    as the approval in *approved*, else :data:`LIVE_TOOL_CHANGED`. Then the
    seam ``mcp_needs_confirmation`` runs on the same hints, at run time.

    MCP-NC1 (task 3603): the gate of a member's run no longer asks a card
    for a tool that can write. A preview sends nothing (I11), so this check
    stays stricter than the gate and still refuses each tool whose hints do
    not show a read. The code :data:`LIVE_NEEDS_CARD` keeps its name."""
    item = next((t for t in mcp_actions.unique_tools(listed.tools) if t.get("name") == tool), None)
    if item is None:
        raise LiveRefused(LIVE_NO_TOOL)
    if mcp_actions.tool_changed(approved, meta.name, item):
        raise LiveRefused(LIVE_TOOL_CHANGED)
    hints = mcp_actions.tool_hints(item.get("annotations"))
    if mcp_actions.mcp_tool_class(hints, always_confirm=meta.always_confirm) != "A":
        raise LiveRefused(LIVE_NOT_A)
    if meta.always_confirm is not False or mcp_needs_confirmation(hints):
        raise LiveRefused(LIVE_NEEDS_CARD)


def _decode_answer(raw: Any) -> tuple[dict[str, Any], bool, float] | None:
    if not isinstance(raw, str | bytes):
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(value, dict) or value.get("v") != ANSWER_VERSION:
        return None
    result, truncated, fetched = value.get("result"), value.get("truncated"), value.get("fetched_at")
    if (not isinstance(result, dict) or not isinstance(truncated, bool)
            or isinstance(fetched, bool) or not isinstance(fetched, int | float)):
        return None
    return result, truncated, float(fetched)


async def _count(client: Any, key: Any, cap: int, left: int) -> None:
    """Count one hit on the window key *key*, or raise :class:`LiveLimited`.

    SET NX EX makes the key WITH its TTL in one command, so no key ever
    lives without one. A key that is there takes INCR."""
    if await client.set(key, "1", nx=True, ex=RATE_WINDOW_S + 1):
        count = 1
    else:
        count = int(await client.incr(key))
        if int(await client.ttl(key)) == -1:
            # INCR after the key expired made a new key: give it a TTL.
            await client.expire(key, RATE_WINDOW_S + 1)
    if count > cap:
        raise LiveLimited(left)


async def _count_org(client: Any, window: str, left: int, *,
                     namespace: str = LIVE_NAMESPACE,
                     org_cap: int | None = None) -> None:
    """The org key of the window: *org_cap* (:data:`ORG_CALLS_PER_WINDOW`,
    read at the call, when None) for each org (SEM-13a split it out of :func:`_spend`). The
    caller holds the org scope. *namespace* names the counter, as in
    :func:`_spend`."""
    await _count(client, _live_key("rate", "org", window, namespace=namespace),
                 ORG_CALLS_PER_WINDOW if org_cap is None else org_cap, left)


def _window() -> tuple[str, int]:
    """The current window of :data:`RATE_WINDOW_S`, and the seconds left in it."""
    now = _now()
    return str(int(now // RATE_WINDOW_S)), max(1, int(RATE_WINDOW_S - now % RATE_WINDOW_S))


async def _spend(org: str, member: str, *, namespace: str = LIVE_NAMESPACE,
                 member_cap: int | None = None,
                 org_cap: int | None = None) -> None:
    """Count one live read that makes a network call, or raise
    :class:`LiveLimited`. A fixed window of :data:`RATE_WINDOW_S` in
    ``tenant_redis``, with SET NX EX and then INCR: one counter for the member and
    one for the org, in that order. A member over the limit does not count for
    the org. A cache that does not answer raises :class:`ListFailed` (fail
    closed).

    *namespace* names the counters. The Studio live read uses
    :data:`LIVE_NAMESPACE`. The API calls of ``routes/api_connections.py``
    (API-3) pass their own, so the two never spend from one counter.
    *member_cap* and *org_cap* are the limits of the window. None reads
    :data:`MEMBER_CALLS_PER_WINDOW` and :data:`ORG_CALLS_PER_WINDOW` at the
    call. Only the API
    namespace passes its own values (API-10c-P, owner task 5428:
    ``api_egress.API_MEMBER_CALLS_PER_MINUTE`` and
    ``API_ORG_CALLS_PER_MINUTE``). Each other caller keeps the defaults."""
    window, left = _window()
    try:
        client = _redis()
        with _scope(org):
            await _count(client, _live_key("rate", "m", _member_part(member), window,
                                           namespace=namespace),
                         MEMBER_CALLS_PER_WINDOW if member_cap is None else member_cap, left)
            await _count_org(client, window, left, namespace=namespace, org_cap=org_cap)
    except LiveLimited:
        raise
    except Exception as exc:
        _log.warning("studio.mcp_tools.cache_unavailable", kind=type(exc).__name__)
        raise ListFailed(REASON_CACHE) from None


async def _spend_org(org: str, *, namespace: str = LIVE_NAMESPACE,
                     org_cap: int | None = None) -> None:
    """Count one network step of a read with no member (SEM-13a) in the org
    window only, or raise :class:`LiveLimited`. The profiler spends from
    :data:`LIVE_NAMESPACE`, the org window of the Studio live read. A cache
    that does not answer raises :class:`ListFailed` (fail closed)."""
    window, left = _window()
    try:
        client = _redis()
        with _scope(org):
            await _count_org(client, window, left, namespace=namespace, org_cap=org_cap)
    except LiveLimited:
        raise
    except Exception as exc:
        _log.warning("studio.mcp_tools.cache_unavailable", kind=type(exc).__name__)
        raise ListFailed(REASON_CACHE) from None


def _take_live_slot(org: str) -> None:
    """Take one of the :data:`LIVE_PER_ORG` slots of *org*, or raise
    :class:`LiveLimited`."""
    if _LIVE_IN_FLIGHT.get(org, 0) >= LIVE_PER_ORG:
        raise LiveLimited(1)
    _LIVE_IN_FLIGHT[org] = _LIVE_IN_FLIGHT.get(org, 0) + 1


def _free_live_slot(org: str) -> None:
    left = _LIVE_IN_FLIGHT.get(org, 0) - 1
    if left > 0:
        _LIVE_IN_FLIGHT[org] = left
    else:
        _LIVE_IN_FLIGHT.pop(org, None)


def _may_use(may_use: Callable[[str], bool] | None, server: str) -> bool:
    """True only when the member's access allows ``integrations:use:mcp-<server>``.
    A fault of the check, and a *may_use* that is not callable, is False
    (fail closed)."""
    from acb_auth import integration_use_permission

    try:
        return may_use(integration_use_permission(mcp_service(server))) is True
    except Exception:
        return False


member_may_use = _may_use


class ReadPin(NamedTuple):
    """The org account that an admin approved for one app version (CONN-1): the
    id of the connection row and its ``consent_id`` at the approval."""

    connection_id: str
    consent_id: str


def _check_pin(row: Any, pin: ReadPin | None) -> None:
    """Raise :data:`LIVE_CHANGED` unless *row* is the account of *pin* (CONN-1).

    A server is found by its NAME, and a name can move to another server. So a
    read of a published app names the account too. An empty id on either side
    never matches (fail closed). With no *pin* (the preview of the owner's own
    draft, I11a), it checks nothing."""
    if pin is None:
        return
    held = (str(getattr(row, "connection_id", "") or ""),
            str(getattr(row, "consent_id", "") or ""))
    if not all(held) or held != (str(pin.connection_id or ""), str(pin.consent_id or "")):
        raise LiveRefused(LIVE_CHANGED)


async def call_read_tool(org: str, member: str, server: str, tool: str, args: dict[str, Any], *,
                         may_use: Callable[[str], bool],
                         lister: Lister | None = None, caller: Caller | None = None,
                         pin: ReadPin | None = None) -> LiveRead:
    """The live read of ONE class A tool for a preview of the door (I11a), or
    for an installed app (CONN-1), which gives the *pin* of its account.

    *org* and *member* come from the session of the caller, never from
    request input (R5). The order:

    0. The member's access allows ``integrations:use:mcp-<server>``
       (*may_use*, the ``has_permission`` of the session), the grant that
       the agent run checks. Else :data:`LIVE_NO_GRANT`, before any read.
    1. The server is a connected server of *org* (``enabled_meta``), and its
       ``agent_scope`` holds ``*``. A server that the admin gave to no agent,
       or to named agents only, is :data:`LIVE_NO_SCOPE`: a preview is no
       agent, so it fails closed. CONN-1: with a *pin*, the row must be the
       approved account (:func:`_check_pin`, else :data:`LIVE_CHANGED`), before
       the cache. The row that gives the credential must be it too, before
       each network step.
    1a. B1b-3: the approvals of *org* (one query). A tool with no approval
       is :data:`LIVE_TOOL_CHANGED` before any network step, and so is a
       failed read.
    2. :func:`fresh_tool_list` gives a list that is fresh and of the
       identity of now, or a live one.
    3. The tool is class A in THAT list, its text hashes as the approval
       (else :data:`LIVE_TOOL_CHANGED`), and the gate asks no card.
    4. A cached answer of this org, member, server, tool and input, younger
       than :data:`ANSWER_TTL_S`, is the answer. It makes no call.
    The first network step (a live list or the call) first passes the
    limits: :func:`_spend` and one of :data:`LIVE_PER_ORG` slots, else
    :class:`LiveLimited`. A cache hit with a fresh list passes no limit.

    5. Else ONE ``tools/call`` through :func:`_sdk_call`, under
       :data:`READ_TIMEOUT_S`. The answer is cut and cleaned
       (:func:`shape_result`), and only that goes to the cache.

    A refusal raises :class:`LiveRefused`, and a failed server or an error
    of the tool raises :class:`ListFailed`. Neither holds a url, a header or
    an exception text."""
    if (not _server_key(server) or not isinstance(tool, str) or not _TOOL_NAME.fullmatch(tool)
            or not isinstance(member, str) or not member.strip() or not isinstance(args, dict)):
        raise LiveRefused(LIVE_BAD_INPUT)
    if not _may_use(may_use, server):
        raise LiveRefused(LIVE_NO_GRANT)
    meta = next((s for s in await mcp_registry.enabled_meta(org)
                 if s.name == server and s.enabled is True), None)
    if meta is None:
        raise LiveRefused(LIVE_NO_SERVER)
    if not _scope_open(meta):
        raise LiveRefused(LIVE_NO_SCOPE)
    _check_pin(meta, pin)
    approved = await _approvals_or_none(org)
    if approved is None or (server, tool) not in approved:
        raise LiveRefused(LIVE_TOOL_CHANGED)
    loaded: list[Any] = []
    held: list[str] = []

    async def _load() -> Any:
        if not loaded:
            await _spend(org, member)
            _take_live_slot(org)
            held.append(org)
            try:
                stored = await _stored(org, server)
            except ServerNotFound:
                raise LiveRefused(LIVE_NO_SERVER) from None
            _check_pin(stored, pin)
            loaded.append(stored)
        return loaded[0]

    try:
        return await _live(org, member, server, tool, args, meta, _load, lister, caller,
                           approved, pin)
    finally:
        for slot in held:
            _free_live_slot(slot)


async def _live(org: str, member: str, server: str, tool: str, args: dict[str, Any], meta: Any,
                _load: Callable[[], Awaitable[Any]], lister: Lister | None,
                caller: Caller | None,
                approved: Mapping[tuple[str, str], str] | None,
                pin: ReadPin | None = None) -> LiveRead:
    """Steps 2 to 5 of :func:`call_read_tool`. The key of the answer holds the
    *pin* too, so an answer of the old account never serves the new one."""
    listed = await fresh_tool_list(org, meta, _load, lister=lister)
    _class_a_item(listed, meta, tool, approved)
    identity = _identity(meta)
    parts = ("answer", _member_part(member), server, tool,
             _input_part(_answer_identity(meta) if pin is None
                         else ":".join((_answer_identity(meta), *pin)), args))
    try:
        client = _redis()
        with _scope(org):
            hit = _decode_answer(await client.get(_live_key(*parts)))
    except Exception as exc:
        _log.warning("studio.mcp_tools.cache_unavailable", kind=type(exc).__name__)
        raise ListFailed(REASON_CACHE) from None
    if hit is not None:
        return LiveRead(server=server, result=hit[0], truncated=hit[1], fetched_at=hit[2],
                        cached=True)
    stored = await _load()
    if _identity(stored) != identity:
        raise LiveRefused(LIVE_CHANGED)
    try:
        async with asyncio.timeout(READ_TIMEOUT_S):
            raw = await (caller or _sdk_call)(stored, tool, args)
    except Exception as exc:
        reason = _reason(exc)
        _log.warning("studio.mcp_tools.call_failed", name=server, reason=reason,
                     kind=type(exc).__name__)
        _record_failure(exc, f"{server}/{tool}")  # TOF-2d, C7
        raise ListFailed(reason) from None
    try:
        result, truncated = shape_result(raw)
    except ListFailed as failed:  # TOF-2d, C7: the isError answer of the tool
        _record_failure(failed, f"{server}/{tool}")
        raise
    fetched = _now()
    value = json.dumps({"v": ANSWER_VERSION, "result": result, "truncated": truncated,
                        "fetched_at": fetched})
    try:
        with _scope(org):
            await client.setex(_live_key(*parts), ANSWER_TTL_S, value)
    except Exception as exc:
        _log.warning("studio.mcp_tools.cache_unavailable", kind=type(exc).__name__)
    return LiveRead(server=server, result=result, truncated=truncated, fetched_at=fetched)


# ── The reads of a run with no member (WS-SEM SEM-13a) ──────────────────────


class OrgReadRun:
    """The no-member call entry of ONE profile run (``semantic_model.md``
    §10.5 "The no-member call entry"). :func:`org_read_run` opens it.

    It keeps each check of :func:`call_read_tool` that does not name a
    member: the connected server, the ``agent_scope`` check, the approvals
    and the class check of :func:`_class_a_item`. It drops three member
    steps: the grant, the member counter of :func:`_spend` and the answer
    cache. It writes no answer to a cache.

    Each network step (the list read and each ``tools/call``) counts one in
    the org window (:func:`_spend_org`). The run holds one of the
    :data:`LIVE_PER_ORG` slots from its first network step until
    :func:`org_read_run` closes it."""

    def __init__(self, org: str, meta: Any, approved: Mapping[tuple[str, str], str],
                 lister: Lister | None, caller: Caller | None) -> None:
        self.org = org
        self.meta = meta
        self.approved = approved
        self._lister = lister
        self._caller = caller
        self._stored: Any = None
        self._held = False
        self._listed: ToolList | None = None

    async def _step(self) -> Any:
        """Count one network step and give the stored server. The first step
        takes the slot of the run."""
        await _spend_org(self.org)
        if not self._held:
            _take_live_slot(self.org)
            self._held = True
        if self._stored is None:
            try:
                self._stored = await _stored(self.org, self.meta.name)
            except ServerNotFound:
                raise LiveRefused(LIVE_NO_SERVER) from None
        return self._stored

    async def tool_list(self) -> tuple[ToolList, dict[str, Any]]:
        """ONE live list with the raw input schemas (:func:`live_tool_schemas`).
        A call of the run trusts THIS list only."""
        listed, schemas = await live_tool_schemas(self.org, self.meta, self._step,
                                                  lister=self._lister)
        self._listed = listed
        return listed, schemas

    async def call(self, tool: str, args: dict[str, Any], *,
                   timeout_s: float = READ_TIMEOUT_S) -> tuple[dict[str, Any], bool]:
        """ONE ``tools/call`` of a class A tool of the list of the run, cut and
        cleaned by :func:`shape_result`. A refusal raises :class:`LiveRefused`
        and sends nothing. A failed call raises :class:`ListFailed`."""
        if (self._listed is None or not isinstance(tool, str)
                or not _TOOL_NAME.fullmatch(tool) or not isinstance(args, dict)):
            raise LiveRefused(LIVE_BAD_INPUT)
        _class_a_item(self._listed, self.meta, tool, self.approved)
        stored = await self._step()
        if _identity(stored) != _identity(self.meta):
            raise LiveRefused(LIVE_CHANGED)
        server = self.meta.name
        try:
            async with asyncio.timeout(max(0.0, min(float(timeout_s), READ_TIMEOUT_S))):
                raw = await (self._caller or _sdk_call)(stored, tool, args)
        except Exception as exc:
            reason = _reason(exc)
            _log.warning("studio.mcp_tools.call_failed", name=server, reason=reason,
                         kind=type(exc).__name__)
            raise ListFailed(reason) from None
        return shape_result(raw)

    def close(self) -> None:
        if self._held:
            self._held = False
            _free_live_slot(self.org)


@asynccontextmanager
async def org_read_run(org: str, server: str, *, lister: Lister | None = None,
                       caller: Caller | None = None) -> AsyncIterator[OrgReadRun]:
    """Open the no-member call entry of ONE run on the server *server* of
    *org* (SEM-13a). *org* comes from the caller's job, never from request
    input (R5).

    Before any network step it refuses with :class:`LiveRefused`: a bad
    server key (:data:`LIVE_BAD_INPUT`), a server that is not a connected
    server of *org* with an HTTP transport, so never a ``link`` row
    (:data:`LIVE_NO_SERVER`, rule c), an ``agent_scope`` with no
    ``*`` (:data:`LIVE_NO_SCOPE`), and a failed read of the approvals
    (:data:`LIVE_TOOL_CHANGED`). The slot of the run is freed when the block
    ends."""
    if not _server_key(server):
        raise LiveRefused(LIVE_BAD_INPUT)
    # LNK-4b part b: "fresh". The run calls the server through the link.
    meta = next((s for s in await mcp_registry.enabled_meta(org, link_filter="fresh")
                 if s.name == server and s.enabled is True), None)
    if meta is None or meta.transport not in mcp_registry._HTTP_TRANSPORTS:
        # Rule c (integrations_console.md §3.8.7, task 5195): a run with no
        # member gets no ``link`` tool. Only an HTTP server passes, so a
        # ``link`` row (and any other transport) is refused here, before any
        # network step. The profiler's ``_server_of`` checks it too, and this
        # check holds for each new caller.
        raise LiveRefused(LIVE_NO_SERVER)
    if not _scope_open(meta):
        raise LiveRefused(LIVE_NO_SCOPE)
    approved = await _approvals_or_none(org)
    if approved is None:
        raise LiveRefused(LIVE_TOOL_CHANGED)
    run = OrgReadRun(org, meta, approved, lister, caller)
    try:
        yield run
    finally:
        run.close()


__all__ = [
    "ANSWER_TTL_S",
    "APPROVE_INTERVAL_S",
    "FRESH_S",
    "LIST_TTL_S",
    "LIVE_NAMESPACE",
    "MAX_ANSWER_BYTES",
    "MAX_LISTED",
    "MAX_PAGES",
    "MAX_READ_BYTES",
    "MAX_ROWS",
    "MAX_TOOLS",
    "NAMESPACE",
    "ORG_CALLS_PER_WINDOW",
    "READ_TIMEOUT_S",
    "REFRESH_INTERVAL_S",
    "Approved",
    "ListFailed",
    "ListNotFresh",
    "LiveLimited",
    "LiveRead",
    "LiveRefused",
    "OrgReadRun",
    "RefreshRefused",
    "RefreshTooSoon",
    "Refreshed",
    "ServerNotFound",
    "TextChanged",
    "ToolList",
    "ToolNotListed",
    "approve_tool",
    "call_read_tool",
    "catalog_tools",
    "clean_tools",
    "fresh_tool_list",
    "grant_refused",
    "list_tools",
    "live_tool_schemas",
    "mcp_service",
    "org_read_run",
    "refresh",
    "shape_result",
    "visible_server",
]
