"""The edge's only client of the gateway (WS-55 EA-3b-1, spec §10.1).

Spec ``project-docs/specs/external_agent_access.md`` §5.1, §9.5, §9.6 and
§10.1.

**What a request carries.** The four headers of
``acb_auth.agent_signing.signed_headers`` and nothing else that this module
sets. A write (EA-6a) also carries the fifth signed header,
``X-Agent-Nonce``, a ``Content-Type`` of JSON, and ``If-Match`` when the
tool sends a version. A door write that spends the member's approval also
carries the signed ``X-Agent-Approval`` (MCP-P1b-2, :func:`send_call`). A
write of a bulk call also carries the signed ``X-Agent-Batch`` (MCP-G28a). No
``Authorization`` header, no member header, and no header copied from the
client request. The gateway reads the member from the
connection row (branch 0 of ``get_current_user``). ``trust_env`` is off, so no
proxy setting and no ``.netrc`` entry can add a credential either.

**What a request may reach.** A ``GET`` whose route template is in
``agent_oauth.MCP_ROUTES``, or a write whose pair is in
``agent_oauth.MCP_WRITE_ROUTES``. MCP-P1a adds the door pairs of the app
manifests (``agent_oauth.door_route``, AD-4): :func:`send_call` sends the
call that ``app_manifests.build_call`` made, and nothing else. The client
checks the pair before it sends, and branch 0 checks it again.

**Where it goes.** ``agent_edge_gateway_url``, the loopback address of the
gateway (default ``http://127.0.0.1:8080``). A test points that URL at the
gateway app through ``httpx.ASGITransport`` with :func:`use_transport`
(EA3-20).

**Time (EA3-17).** Each request has :data:`REQUEST_TIMEOUT_S`. The tool call
limit lives in ``tools``. One read is longer (EA-12b, spec §12.1): the long
poll of ``get_agent_run`` passes ``timeout_s``, its ``wait_s`` plus 10
seconds.

**A binary read (IMG-3, ``projects_ai_chat.md`` §30.4).** :func:`get` with
``max_bytes`` reads the body as bytes, and parses no JSON. It streams the
body and stops once it holds ``max_bytes + 1`` bytes, so the edge never
buffers more than the cap and one chunk. :attr:`Answer.content` then holds
at most ``max_bytes + 1`` bytes. More than ``max_bytes`` means "too long".
It reads the body of a 2xx answer only.

**The one file write (CIV-14b, ``external_agent_access.md`` §12.9).**
:func:`write_file` sends one file to the upload route of a task as a
``multipart/form-data`` body with one part, ``file``. It is the only write
that carries no JSON. The signature covers the bytes of the whole form, and
the gateway keeps a copy of them for branch 0
(``routes/projects/agent_upload_body.py``). It takes only
:data:`FILE_WRITE_ROUTE`, a type of ``file_probe.AGENT_FILE_MIMES`` and a file
name in the shape of ``agent_oauth.ATTACHMENT_FILENAME_PATTERN``, so no quote
and no line break reaches a part header. ``upload_task_image`` sends an image,
and the upload door of FORGE-W6 sends any file of that list.

This module maps no answer. It returns the status and the parsed body, and
``agent_edge.tools`` maps each one to a tool result (§9.6, EA3-16).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
import secrets
from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode

import httpx
from acb_auth import agent_oauth, agent_signing
from acb_auth.agent_tokens import TokenLookup
from acb_common import app_manifests, get_logger, get_settings
from acb_common.file_probe import AGENT_FILE_MIMES

_log = get_logger("agent_edge.gateway_client")

#: The limit of each gateway request, in seconds (EA3-17).
REQUEST_TIMEOUT_S = 10.0

#: CIV-14b. The one route that :func:`write_file` sends, and its form field.
FILE_WRITE_ROUTE = "/projects/tasks/{task_id}/attachments"
FILE_FIELD = "file"

#: The method of every read.
_GET = "GET"

#: A path parameter is an id. Anything else is refused before the send.
_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

#: An ``If-Match`` value: the characters of an ISO-8601 timestamp, and no
#: other. The gateway parses it strictly. This only keeps a header value plain.
#: The ask of a door write refuses the same shapes (``IF_MATCH_PATTERN``).
_VERSION = re.compile(app_manifests.IF_MATCH_PATTERN)

#: The transport of the next requests. ``None`` is the network. A test sets
#: the gateway app here (:func:`use_transport`).
_TRANSPORT: list[httpx.AsyncBaseTransport | None] = [None]


class GatewayUnreachable(Exception):
    """No answer came in time, or the connection failed."""


class GatewayNotSent(GatewayUnreachable):
    """The connection failed before any byte of the request went out
    (``httpx.ConnectError`` or ``httpx.ConnectTimeout``). So the gateway
    cannot have acted on it (EA-6d, the idempotency slot of ``create_task``)."""


class RouteRefused(ValueError):
    """The pair is not in ``MCP_ROUTES``, or a path parameter is not an id."""


@dataclass(frozen=True)
class Answer:
    """The gateway's status code and its parsed JSON body (``None`` if none).

    IMG-3: a binary read (:func:`get` with ``max_bytes``) parses no JSON. Its
    ``body`` is ``None``, ``content`` holds the bytes (at most the cap and one
    byte), and ``content_type`` holds the header. A tool never decides a type
    from that header."""

    status: int
    body: Any
    content: bytes = b""
    content_type: str | None = None
    #: MCP-G10. The whole seconds of the ``Retry-After`` header, when the
    #: gateway sent a valid one. At least 1 and at most 3600.
    retry_after: int | None = None


@contextlib.contextmanager
def use_transport(transport: httpx.AsyncBaseTransport | None) -> Iterator[None]:
    """Send the requests of this block through *transport*. For tests."""
    prior = _TRANSPORT[0]
    _TRANSPORT[0] = transport
    try:
        yield
    finally:
        _TRANSPORT[0] = prior


def _path(template: str, path_params: Mapping[str, str], method: str = _GET) -> str:
    """The concrete path of an allowed pair, or raise :class:`RouteRefused`.

    The pair is in ``MCP_ROUTES``, with a write in ``MCP_WRITE_ROUTES``, or it
    is a door pair of the manifests (MCP-P1a, AD-4). Each path parameter is
    an id, or it matches the pattern that ``agent_oauth.path_shapes`` gives
    for that pair.
    """
    pair = (method, template)
    door = agent_oauth.door_route(pair)
    if pair not in agent_oauth.MCP_ROUTES and door is None:
        raise RouteRefused(f"{method} {template} is not in MCP_ROUTES")
    if (method != _GET and door is None
            and pair not in agent_oauth.MCP_WRITE_ROUTES):
        raise RouteRefused(f"{method} {template} is not in MCP_WRITE_ROUTES")
    shapes = agent_oauth.path_shapes(method, template)
    path = template
    for name, value in path_params.items():
        shape = shapes.get(name)
        if not isinstance(value, str) or not (
                re.fullmatch(shape, value) if shape is not None else _ID.fullmatch(value)):
            raise RouteRefused(f"{name} is not an id")
        path = path.replace("{" + name + "}", value)
    if "{" in path:
        raise RouteRefused("a path parameter is missing")
    return path


def actor_via(caller: TokenLookup) -> str:
    """The client stamp of the connection, ``mcp:<host>:<slug>`` (EA-13a).

    It comes from the connection's own client id, as branch 0 stamps it. The
    signed ``X-Actor-Via`` header sends it, and ``my_work`` filters the runs
    of this client by it (EA-15b). One function, so the two cannot differ.
    """
    return agent_oauth.actor_via_for(
        caller.client_origin, client_id=caller.connection_client_id,
        # EA-19b: a box connection stamps `mcp:box:<slug>-<8 hex>`.
        credential=caller.credential, connection_id=caller.connection_id,
        client_name=caller.client_name)


def signed_request_headers(
    key: str, caller: TokenLookup, path: str, query: Sequence[tuple[str, str]],
    *, method: str = _GET, body: bytes = b"", session: str | None = None,
    approval: str | None = None, batch: str | None = None,
) -> dict[str, str]:
    """The signed headers of one gateway request: four for a read, and five
    for a write, whose fifth is a fresh ``X-Agent-Nonce`` (EA3-28).

    SW-7: *session* is the MCP session key that ``mcp.py`` read from a
    verified ``Mcp-Session-Id``. It goes out as the signed
    ``X-Agent-Session``, and ``None`` sends no such header.

    MCP-P1b-2: *approval* is the id of the request that the member approved.
    It goes out as the signed ``X-Agent-Approval`` on a door write only, and
    ``None`` sends no such header.

    MCP-G28a (D209): *batch* is the batch key of one bulk call
    (:func:`new_batch_key`). It goes out as the signed ``X-Agent-Batch`` on
    a write, and ``None`` sends no such header."""
    return agent_signing.signed_headers(
        key,
        organization_id=caller.organization_id,
        connection_id=caller.connection_id,
        actor_via=actor_via(caller),
        method=method,
        path=path,
        query=list(query),
        body=body,
        session=session,
        approval=approval,
        batch=batch,
    )


def new_batch_key() -> str:
    """A fresh batch key for one call of a bulk tool (MCP-G28a, D209). Each
    write of the call sends it, so branch 0 counts the call once. The agent
    never sees it, and the edge never takes it from a tool input."""
    return agent_signing.new_batch_key()


async def get(
    key: str,
    caller: TokenLookup,
    template: str,
    *,
    path_params: Mapping[str, str] | None = None,
    query: Sequence[tuple[str, str]] = (),
    timeout_s: float | None = None,
    session: str | None = None,
    max_bytes: int | None = None,
) -> Answer:
    """One signed ``GET`` to the gateway, or raise :class:`GatewayUnreachable`.

    *key* is ``agent_signing.signing_key()``, which the transport checked.
    *query* holds each key once. The signed string sorts the pairs, and the
    gateway refuses a repeated key. *timeout_s* is the limit of this request,
    and ``None`` is :data:`REQUEST_TIMEOUT_S`. Only the long poll of
    ``get_agent_run`` sets it (EA-12b).

    IMG-3: *max_bytes* asks for the binary read of the module text. ``None``
    is the JSON read.
    """
    if max_bytes is not None and max_bytes < 0:
        raise ValueError("max_bytes is not a size")
    path = _path(template, path_params or {})
    pairs = [(str(k), str(v)) for k, v in query]
    try:
        headers = signed_request_headers(key, caller, path, pairs, session=session)
        url = _url(path, pairs)
    except Exception as exc:  # nothing here may become a 500
        # A value the signed string or the URL cannot carry, such as a lone
        # surrogate. The tool input check refuses the known cases first. The
        # log names the error type only, never an argument value (fix round 1).
        _log.warning("agent_edge.gateway_request_unbuildable", route=template,
                     error=type(exc).__name__)
        raise GatewayUnreachable(template) from None
    return await _send(_GET, url, headers, b"", template, timeout_s, max_bytes)


@contextlib.asynccontextmanager
async def stream(
    key: str,
    caller: TokenLookup,
    template: str,
    *,
    path_params: Mapping[str, str],
) -> AsyncIterator[httpx.Response]:
    """One signed ``GET`` whose body the caller reads in chunks (STU-MCP S3a-2),
    or raise :class:`GatewayUnreachable` or :class:`RouteRefused`.

    The request leaves and its headers arrive before the block starts. The
    connection closes when the block ends. :data:`REQUEST_TIMEOUT_S` limits the
    headers and each read. The caller limits the whole transfer."""
    path = _path(template, path_params)
    headers = signed_request_headers(key, caller, path, [])
    headers["Accept-Encoding"] = "identity"  # the raw bytes are the file
    async with httpx.AsyncClient(transport=_TRANSPORT[0], timeout=REQUEST_TIMEOUT_S,
                                 follow_redirects=False, trust_env=False) as client:
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT_S):
                response = await client.send(
                    client.build_request(_GET, _url(path, []), headers=headers), stream=True)
        except (httpx.HTTPError, TimeoutError) as exc:
            _log.warning("agent_edge.gateway_unreachable", route=template,
                         error=type(exc).__name__)
            raise GatewayUnreachable(template) from None
        try:
            yield response
        finally:
            await response.aclose()


#: STU-CAP-2 slice B1. A JSON body with more text than this is large: its JSON
#: and its SHA-256 run in a thread, and so does the read of such an answer. A
#: small one stays on the event loop, as before.
LARGE_BODY_CHARS = 256 * 1024


def encode_json(json_body: Mapping[str, Any]) -> bytes:
    """The bytes that :func:`write` sends for *json_body*: compact JSON."""
    return json.dumps(dict(json_body), ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _is_large(json_body: Mapping[str, Any]) -> bool:
    """True when the texts of *json_body*, and those of each map in it, hold
    more than :data:`LARGE_BODY_CHARS` characters. ``files`` of a Studio push is
    such a map."""
    held = 0
    for value in json_body.values():
        texts = value.values() if isinstance(value, Mapping) else (value,)
        held += sum(len(text) for text in texts if isinstance(text, str))
    return held > LARGE_BODY_CHARS


async def write(
    key: str,
    caller: TokenLookup,
    method: str,
    template: str,
    *,
    json_body: Mapping[str, Any],
    path_params: Mapping[str, str] | None = None,
    query: Sequence[tuple[str, str]] = (),
    if_match: str | None = None,
    session: str | None = None,
    batch: str | None = None,
    timeout_s: float | None = None,
) -> Answer:
    """One signed write to the gateway (EA-6a), or raise
    :class:`GatewayUnreachable`.

    The pair must be in ``MCP_WRITE_ROUTES``. The body is the compact JSON
    of *json_body*, and the signature covers its bytes and a fresh nonce
    (EA3-28). *if_match* goes out as ``If-Match`` when it is set, and only
    in the shape of a timestamp. Nothing else of the client request goes out.
    MCP-G28a: *batch* is the signed batch key of a bulk call, or ``None``.
    *timeout_s* is the limit of this request, and ``None`` is
    :data:`REQUEST_TIMEOUT_S`. A large body is built in a thread
    (:data:`LARGE_BODY_CHARS`).
    """
    path = _path(template, path_params or {}, method)
    pairs = [(str(k), str(v)) for k, v in query]
    if if_match is not None and not _VERSION.fullmatch(if_match):
        raise RouteRefused("the version is not a timestamp")

    def build() -> tuple[bytes, dict[str, str]]:
        body = encode_json(json_body)
        return body, signed_request_headers(key, caller, path, pairs, method=method, body=body,
                                            session=session, batch=batch)

    try:
        body, headers = (await asyncio.to_thread(build) if _is_large(json_body) else build())
        headers["Content-Type"] = "application/json"
        if if_match is not None:
            headers["If-Match"] = if_match
        url = _url(path, pairs)
    except Exception as exc:  # nothing here may become a 500
        _log.warning("agent_edge.gateway_request_unbuildable", route=template,
                     error=type(exc).__name__)
        raise GatewayUnreachable(template) from None
    return await _send(method, url, headers, body, template, timeout_s)


def _form(filename: str, content: bytes, content_type: str) -> tuple[bytes, str]:
    """``(body, Content-Type)`` of a form with the one part :data:`FILE_FIELD`.
    The boundary is 32 random hex characters, so the bytes of an image hold
    it by chance with no real chance at all."""
    boundary = secrets.token_hex(16)
    head = (f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{FILE_FIELD}"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n").encode("ascii")
    tail = f"\r\n--{boundary}--\r\n".encode("ascii")
    return head + content + tail, f"multipart/form-data; boundary={boundary}"


async def write_file(
    key: str,
    caller: TokenLookup,
    *,
    path_params: Mapping[str, str],
    filename: str,
    content: bytes,
    content_type: str,
    session: str | None = None,
    timeout_s: float | None = None,
) -> Answer:
    """One signed multipart POST of one file (CIV-14b, FORGE-W6), or raise
    :class:`GatewayUnreachable` or :class:`RouteRefused`.

    The pair is ``POST`` :data:`FILE_WRITE_ROUTE`, which is in
    ``MCP_WRITE_ROUTES``. *content_type* is the type that the tool read from
    the first bytes, never from the file name alone, and it is on the closed
    list ``file_probe.AGENT_FILE_MIMES``. The signature covers the bytes of
    the whole form and a fresh nonce (EA3-28). *timeout_s* is the limit of
    this request, and ``None`` is :data:`REQUEST_TIMEOUT_S`.
    """
    path = _path(FILE_WRITE_ROUTE, path_params, "POST")
    if content_type not in AGENT_FILE_MIMES:
        raise RouteRefused("the type is not a type that an agent may attach")
    if not re.fullmatch(agent_oauth.ATTACHMENT_FILENAME_PATTERN, filename):
        raise RouteRefused("the file name has another shape")
    try:
        body, form_type = _form(filename, content, content_type)
        headers = signed_request_headers(key, caller, path, [], method="POST", body=body,
                                         session=session)
        headers["Content-Type"] = form_type
        url = _url(path, [])
    except Exception as exc:  # nothing here may become a 500
        _log.warning("agent_edge.gateway_request_unbuildable", route=FILE_WRITE_ROUTE,
                     error=type(exc).__name__)
        raise GatewayUnreachable(FILE_WRITE_ROUTE) from None
    return await _send("POST", url, headers, body, FILE_WRITE_ROUTE, timeout_s)


async def send_call(
    key: str,
    caller: TokenLookup,
    call: app_manifests.Call,
    *,
    session: str | None = None,
    approval: str | None = None,
) -> Answer:
    """One signed door call (MCP-P1a, spec §19.3), or raise
    :class:`GatewayUnreachable` or :class:`RouteRefused`.

    *call* is the answer of ``app_manifests.build_call``, the one builder,
    or the stored call of an approved request, and this function sends its
    bytes as they are. The pair must be a door pair
    (``agent_oauth.door_route``). The path is built again from the
    template, so a call whose path does not match its template never goes
    out. A write carries a fresh nonce, a JSON ``Content-Type`` and
    ``If-Match`` when the call has a version.

    MCP-P1b-2 (AD-6): *approval* is the request id that the call spends. It
    goes out as the signed ``X-Agent-Approval``, on a write only.
    """
    pair = (call.method, call.template)
    if agent_oauth.door_route(pair) is None:
        raise RouteRefused(f"{call.method} {call.template} is not a door pair")
    names = app_manifests.path_params(call.template)
    values = _values_of(call.template, call.path, names)
    if values is None or _path(call.template, values, call.method) != call.path:
        raise RouteRefused("the path does not match the template")
    if call.if_match is not None and not _VERSION.fullmatch(call.if_match):
        raise RouteRefused("the version is not a timestamp")
    write = call.method != _GET
    if not write and call.body:
        raise RouteRefused("a read sends no body")
    if approval is not None and (not write or not agent_signing.approval_is_well_formed(approval)):
        raise RouteRefused("an approval goes with a door write only")
    try:
        headers = signed_request_headers(
            key, caller, call.path, list(call.query), method=call.method,
            body=call.body, session=session, approval=approval)
        if write:
            headers["Content-Type"] = "application/json"
        if call.if_match is not None:
            headers["If-Match"] = call.if_match
        url = _url(call.path, list(call.query))
    except Exception as exc:  # nothing here may become a 500
        _log.warning("agent_edge.gateway_request_unbuildable", route=call.template,
                     error=type(exc).__name__)
        raise GatewayUnreachable(call.template) from None
    return await _send(call.method, url, headers, call.body, call.template)


def _values_of(template: str, path: str, names: Sequence[str]) -> dict[str, str] | None:
    """The value of each path parameter of *path* under *template*, or
    ``None`` when the path has another shape. A value holds no ``/``."""
    pattern = re.escape(template)
    for name in names:
        if not name.isidentifier():
            return None
        pattern = pattern.replace(re.escape("{" + name + "}"), f"(?P<{name}>[^/]+)")
    found = re.fullmatch(pattern, path)
    if found is None:
        return None
    return {name: found.group(name) for name in names}


def _url(path: str, pairs: Sequence[tuple[str, str]]) -> str:
    """The URL of a request. The signed string holds the plain *path*, and
    the gateway checks it against the decoded path of the ASGI scope. So the
    URL carries the path percent-encoded (IMG-3: a space in a file name). An
    id, a template word and ``/`` stay as they are."""
    base = str(get_settings().agent_edge_gateway_url).rstrip("/")
    return base + quote(path, safe="/") + (f"?{urlencode(pairs)}" if pairs else "")


async def _capped_bytes(response: httpx.Response, max_bytes: int) -> bytes:
    """At most ``max_bytes + 1`` bytes of the body of *response* (IMG-3). The
    read stops at that length, so a longer body is never held whole."""
    held = bytearray()
    async for chunk in response.aiter_bytes():
        held += chunk
        if len(held) > max_bytes:
            del held[max_bytes + 1:]
            break
    return bytes(held)


def _retry_after(raw: str | None) -> int | None:
    """The seconds of a ``Retry-After`` header (MCP-G10), or ``None`` for no
    header or a value that is not whole seconds. A date form is not used."""
    if raw is None or not raw.strip().isdigit():
        return None
    return min(max(int(raw.strip()), 1), 3600)


async def _send(method: str, url: str, headers: Mapping[str, str], body: bytes,
                template: str, timeout_s: float | None = None,
                max_bytes: int | None = None) -> Answer:
    # Read at call time, so a test that patches the module constant holds.
    limit = REQUEST_TIMEOUT_S if timeout_s is None else timeout_s
    try:
        # Two limits, on purpose. httpx enforces its timeout on a socket only,
        # and an in-process transport has none, so the asyncio limit is the
        # one that always holds.
        async with asyncio.timeout(limit), httpx.AsyncClient(
            transport=_TRANSPORT[0],
            timeout=limit,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            if method == _GET and max_bytes is not None:
                # IMG-3: the binary read. The stream closes when the block
                # ends, so the rest of a long body is never read.
                async with client.stream(_GET, url, headers=dict(headers)) as streamed:
                    content = (await _capped_bytes(streamed, max_bytes)
                               if 200 <= streamed.status_code < 300 else b"")
                return Answer(status=streamed.status_code, body=None, content=content,
                              content_type=streamed.headers.get("content-type"))
            if method == _GET:
                response = await client.get(url, headers=dict(headers))
            else:
                response = await client.request(method, url, headers=dict(headers),
                                                content=body)
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        # No connection, so no byte of the request went out.
        _log.warning("agent_edge.gateway_unreachable", route=template,
                     error=type(exc).__name__)
        raise GatewayNotSent(template) from None
    except Exception as exc:  # a timeout, a transport error, or any other
        _log.warning("agent_edge.gateway_unreachable", route=template,
                     error=type(exc).__name__)
        raise GatewayUnreachable(template) from None
    try:
        if len(response.content) > LARGE_BODY_CHARS:
            parsed = await asyncio.to_thread(response.json)
        else:
            parsed = response.json() if response.content else None
    except ValueError:
        parsed = None
    return Answer(status=response.status_code, body=parsed,
                  retry_after=_retry_after(response.headers.get("retry-after")))


__all__ = [
    "FILE_FIELD",
    "FILE_WRITE_ROUTE",
    "LARGE_BODY_CHARS",
    "REQUEST_TIMEOUT_S",
    "Answer",
    "GatewayNotSent",
    "GatewayUnreachable",
    "RouteRefused",
    "actor_via",
    "encode_json",
    "get",
    "new_batch_key",
    "send_call",
    "signed_request_headers",
    "use_transport",
    "write",
    "write_file",
]
