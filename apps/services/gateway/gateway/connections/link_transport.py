"""The link transport of a local connector: the gateway side (WS-LNK LNK-3b).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.3 ("the one
branch"), §3.8.5 (decisions D3, D5 to D8 of the LNK-3 audit) and §3.8.7.

A ``link`` row has no URL. The program on the customer's machine polls the
door on the agent edge (``agent_edge/connector_link.py``), and this transport
sends each HTTP request of the MCP client down that link. The MCP client keeps
speaking Streamable HTTP, so ``MCPStreamableHTTPTool`` and the Studio client
work as they work for a URL server. Only the transport differs.

**One request, step by step.**

1. The client sends to the fixed URL :data:`LINK_URL`. Any other origin is
   refused with ``OutboundRefused``, as ``outbound_guard._PinnedTransport``
   refuses one (D8).
2. A GET (the server stream) and a DELETE (the session end) get 405 from this
   transport itself, and nothing goes down the link. The program serves its
   MCP layer stateless, with JSON answers (§3.8.3).
3. A POST goes to ``acb_auth.connector_link.enqueue``: the pending marker
   ``lnk:p:<connection>:<id>`` (TTL 30 s), then the item on the stream
   ``lnk:q:<connection>`` (``maxlen`` near 64, TTL 60 s). Only the headers of
   the allow list go, and a body over 1 MiB or a body that is not UTF-8 text
   is refused before Redis.
4. The transport reads the reply key with ``getdel`` every 100 to 200 ms
   (:data:`REPLY_STEP_S`, a random step) on the main pool of the tenant
   wrapper. With no reply
   in :data:`connector_link.DEADLINE_S`, it raises ``httpx.ReadTimeout``.
5. A reply from 300 to 399 is refused (D8). A reply body over 1 MiB raises
   ``AnswerTooLarge`` (D7). With an ``AnswerBudget`` (Studio), each reply
   counts against it, as the pinned transport counts an answer.

**The tenant (R5).** The org and the connection come from the registry row,
through ``StoredServer`` and ``McpServer``. ``outbound_guard.client_for`` is
the ONE builder of this transport. No request input names either, and every
key goes through ``acb_common.tenant_redis`` (no direct client, no key root).

**No secret and no body in a log.** A line names a connection id and a short
reason only.
"""
from __future__ import annotations

import asyncio
import random
import time
import weakref
from typing import Any

import httpx
from acb_auth import connector_link as link
from acb_common import get_logger, tenant_redis

from gateway.outbound_guard import MCP_TIMEOUT, AnswerBudget, AnswerTooLarge, OutboundRefused

_log = get_logger("connections.link_transport")

#: The one URL of a link client (D8). ``.invalid`` never resolves (RFC 6761),
#: so a URL client that got it by mistake would fail its DNS lookup.
LINK_URL = "https://link.invalid/mcp"
#: The host of :data:`LINK_URL`, for the refusals and the logs.
LINK_HOST = "link.invalid"
_ORIGIN = ("https", LINK_HOST, 443)
#: The transport reads the reply key once in each step of a random length
#: from half of this to all of it (D6: 100 to 200 ms). The random length keeps
#: calls that start together from reading together, because the main pool of
#: the tenant wrapper has a ceiling and refuses one more at once (the LNK-3b
#: measurement, §3.8.5).
REPLY_STEP_S = 0.2
#: The most Redis acts of the link that one gateway process runs at once. The
#: main pool of the tenant wrapper has a ceiling
#: (``tenant_redis.POOL_MAX_CONNECTIONS``) and refuses one more at once, and
#: the rest of the gateway shares it. So the link takes a part of it, and a
#: call waits for a slot in place of a refusal. An act takes well under a
#: millisecond, so 8 slots serve thousands of acts each second (the LNK-3b
#: measurement, §3.8.5).
LINK_REDIS_SLOTS = 8
_SLOTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary())


def redis_slots() -> asyncio.Semaphore:
    """The slots of the running event loop. One loop serves the gateway, and
    each test loop gets its own. Each Redis act of the link takes one: the
    enqueue and each reply read here, and the health read and the delete of
    the keys in ``connections/mcp.py``. No holder takes a second slot, so
    the slots cannot deadlock."""
    loop = asyncio.get_running_loop()
    sem = _SLOTS.get(loop)
    if sem is None:
        sem = _SLOTS[loop] = asyncio.Semaphore(LINK_REDIS_SLOTS)
    return sem


#: After a Redis fault, the enqueue tries once more after a pause of a random
#: length up to this. A full main pool refuses at once, and one pause clears
#: most of those refusals. A real outage fails twice.
ENQUEUE_RETRY_S = 0.08
#: The methods that this transport answers with 405 itself (D8). Each method
#: that is not POST gets the same answer.
LOCAL_405 = frozenset({"GET", "DELETE"})


def _refused(reason: str) -> OutboundRefused:
    return OutboundRefused(LINK_HOST, reason)


class LinkTransport(httpx.AsyncBaseTransport):
    """Sends each POST of ONE MCP session down the link of ONE connection.

    *organization_id* and *connection_id* come from the registry row. A
    *budget* counts each reply, as for a URL server (STU-B1b-2)."""

    def __init__(self, organization_id: str, connection_id: str,
                 budget: AnswerBudget | None = None) -> None:
        if not str(organization_id or "").strip() or not str(connection_id or "").strip():
            raise _refused("no connection")
        self._org = str(organization_id)
        self._conn = str(connection_id)
        self._budget = budget

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        try:
            host = url.raw_host.decode("ascii")
        except UnicodeDecodeError:
            raise _refused("bad url") from None
        if (url.scheme, host, url.port or 443) != _ORIGIN:
            raise OutboundRefused(host, "other origin")
        if request.method != "POST":
            return httpx.Response(405, headers={"allow": "POST"}, request=request)
        if self._budget is not None and self._budget.tripped.is_set():
            raise AnswerTooLarge(LINK_HOST, "too large")
        raw = await request.aread()
        try:
            body = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise _refused("not text") from None
        try:
            request_id = await self._enqueue(dict(request.headers), body)
        except link.BodyTooLarge:
            raise _refused("request too large") from None
        except link.BodyNotText:
            raise _refused("not text") from None
        except (ValueError, tenant_redis.TenantNotBound, tenant_redis.TenantMismatch):
            raise _refused("bad request") from None
        except Exception as exc:  # the class only: a message can echo a value
            _log.warning("connector_link.enqueue_failed", connection=self._conn,
                         error=type(exc).__name__)
            raise httpx.ConnectError("the link is not available", request=request) from None
        reply = await self._wait(request, request_id)
        return self._response(request, reply)

    async def _enqueue(self, headers: dict[str, str], body: str) -> str:
        """``connector_link.enqueue``, and once more only after a fault that
        came BEFORE the ``xadd`` (:class:`connector_link.NotQueued`). Then no
        item went to the queue. The retry makes a new request id, and the
        marker of the first try ends at its TTL. So no reply reaches the wrong
        call, and this transport never sends one call twice. A fault of the
        ``xadd`` itself is not tried again, because Redis may hold the item.
        The call then fails with ``httpx.ConnectError``. The program can still
        run that item, or an item whose reply came after the deadline, while
        the caller sees a failure. A model that calls the tool again then
        makes a second run."""
        for last in (False, True):
            try:
                async with redis_slots():
                    return await link.enqueue(self._org, self._conn, method="POST",
                                              headers=headers, body=body,
                                              deadline_s=link.DEADLINE_S)
            except link.NotQueued:
                if last:
                    raise
                await asyncio.sleep(random.uniform(0.0, ENQUEUE_RETRY_S))
        raise AssertionError("unreachable")  # pragma: no cover

    async def _wait(self, request: httpx.Request, request_id: str) -> link.Reply:
        """The reply to *request_id*, or ``httpx.ReadTimeout`` after the
        deadline of the item. A Redis fault is an empty read, logged once."""
        end = time.monotonic() + float(link.DEADLINE_S)
        failed = False
        while True:
            try:
                async with redis_slots():
                    reply = await link.take_reply(self._org, self._conn, request_id)
            except Exception as exc:  # a read fault is an empty step
                if not failed:
                    _log.warning("connector_link.reply_read_failed", connection=self._conn,
                                 error=type(exc).__name__)
                failed = True
                reply = None
            if reply is not None:
                return reply
            left = end - time.monotonic()
            if left <= 0:
                _log.info("connector_link.call_timeout", connection=self._conn)
                raise httpx.ReadTimeout("the program did not answer in time", request=request)
            await asyncio.sleep(min(REPLY_STEP_S * random.uniform(0.5, 1.0), left))

    def _response(self, request: httpx.Request, reply: link.Reply) -> httpx.Response:
        if 300 <= reply.status < 400:
            raise _refused(f"redirect {reply.status}")
        try:
            content = reply.body.encode("utf-8")
        except UnicodeEncodeError:
            raise _refused("not text") from None
        if len(content) > link.MAX_BODY_BYTES:
            if self._budget is not None:
                self._budget.tripped.set()
            raise AnswerTooLarge(LINK_HOST, "too large")
        if self._budget is not None:
            self._budget.used += len(content)
            if len(content) > self._budget.per_answer or self._budget.used > self._budget.total:
                self._budget.tripped.set()
                raise AnswerTooLarge(LINK_HOST, "too large")
        return httpx.Response(reply.status, headers=link.clean_headers(reply.headers),
                              content=content, request=request)

    async def aclose(self) -> None:
        return None


def link_client(organization_id: str, connection_id: str, *,
                budget: AnswerBudget | None = None) -> httpx.AsyncClient:
    """A client for ONE MCP session over the link of one connection. The
    caller owns it and closes it. ``outbound_guard.client_for`` is the one
    caller, after the flag check."""
    return httpx.AsyncClient(
        transport=LinkTransport(organization_id, connection_id, budget),
        follow_redirects=False,
        trust_env=False,
        timeout=MCP_TIMEOUT,
    )


def describe(client: Any) -> tuple[str, str] | None:
    """``(org, connection)`` of a link client, or ``None``. Tests read it."""
    transport = getattr(client, "_transport", None)
    if isinstance(transport, LinkTransport):
        return transport._org, transport._conn
    return None


__all__ = ["ENQUEUE_RETRY_S", "LINK_HOST", "LINK_REDIS_SLOTS", "LINK_URL", "LOCAL_405",
           "REPLY_STEP_S", "LinkTransport",
           "describe", "link_client", "redis_slots"]
