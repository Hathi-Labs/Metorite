"""The one public door (STU-O1, task 1506, CRM-FORMS slice S1).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", "The
door", ``project-docs/specs/ai_studio_rows/O1.md`` and
``project-docs/specs/building_blocks.md`` (the public door row). No app builds
its own public seam: a CRM form, a report page (SF-15) and a Studio surface
each register a surface handler here.

**The order of one request** (each step is a test in
``tests/unit/test_public_door.py``):

1. **The size cap.** A post body is read as a stream and stops at
   :data:`BODY_MAX_BYTES` (16 KiB): 413 ``{"error":"too_large"}``.
2. **The token.** The shape is checked, and the SHA-256 of the token goes to
   the SECURITY DEFINER ``public_door_for_token`` (migration 607) on an
   unbound session. That is the ONE tenant-discovery read
   (``test_db_engine_seam.H2_TENANT_DISCOVERY_SITES``). A bad shape still
   runs one lookup, of a hash that no row holds, so its time is near the
   time of a forged token. No live row: the flat 404.
3. **The flag.** :func:`door_allowed` reads ``PUBLIC_DOOR_ORGS`` for the org
   of the row. Off: the flat 404. A kind in :data:`FLAG_EXEMPT_KINDS`
   (``mail_optout``) skips this step (CRM-FORMS S13a, B7). An opt-out link
   in a sent mail must work when the forms and the door are off for the
   org. So the lookup of step 2 runs while ``PUBLIC_DOOR_ORGS`` is empty
   too. With the list empty, each anonymous request of a good token shape
   now costs one indexed database query, and B7 accepts that cost. The
   limiter does not guard it, because the limiter counts only after the
   lookup finds a live row.
4. **The surface.** No handler for the kind of the row: the flat 404.
5. **The Origin.** See "The Origin rule" below. A refusal is 403
   ``{"error":"origin"}``.
6. **The limit.** ``acb_common.door_limiter`` counts the request for the door
   and the hashed client address, in the org of the row. Over: 429
   ``{"error":"rate_limited"}`` with ``Retry-After``. A Redis fault: 503
   ``{"error":"unavailable"}`` (it fails closed).
7. **The handler.** It runs in ``tenant_session(org)`` and gets a
   :class:`DoorRequest`. The org of the row is bound for the time of the
   handler (``bind_tenant``), so ``current_tenant()`` names it. Any error in
   it: the flat 404, and a log line.

**A page for a person.** A handler may have the method ``error_page(status,
code, headers)``. Then the refusals of steps 5 to 7 (403, 429, 503 and the
404 of a handler fault) give that page, with the same status and the same
``Retry-After``. ``mail_optout`` has one, because a person opens its link
from a mail and must not see raw JSON (CRM-FORMS S13a). A kind with no
``error_page`` keeps the JSON bytes and the flat 404 below.

**The flat 404.** Every failure of steps 2 to 4 and 7 gives the same status
and the same bytes: an unknown token, a forged token, a closed row, an org
off the flag, a kind with no handler and a bad shape. A post gets the JSON
body ``{"error":"not_found"}``. A page read gets one static HTML page,
:data:`NOT_FOUND_PAGE` ("This page is not available"), that names no org and
no form (CRM-M10 "S3 build notes", "Plain pages"). A handler that refuses a
request calls :func:`not_found` with its action, so it gives the same bytes.
An origin refusal, a rate limit and a server fault keep their JSON answers.
A token of org A never reaches org B, because the org comes only from the
token row. The browser never names the org (R5, contract R11).

**The Origin rule.** A post from the hosted page or from its iframe carries
the Origin of the host that serves the door, not the Origin of the parent
page. So :func:`own_origins` always passes: the origin of
``PUBLIC_API_BASE_URL`` when it is set, and the host of this request (the
``Host`` that the proxy passed on) with ``https`` or the scheme of the
request. ``allowed_origins`` decides only for OTHER origins: an empty list
takes any origin, and a list takes only its own entries. The string
``null`` (a sandboxed frame) is refused when the list is not empty. A
request with no ``Origin`` passes: a browser sends no ``Origin`` on a
same-origin page read, and a client that is not a browser can send any
header, so the check guards browsers only. The same list is the
``frame-ancestors`` of the page in S3.

**Notes for a handler (S3 and later).** A handler must return a response.
An ``HTTPException`` that a handler raises becomes the flat 404, as any other
error does, and the transaction rolls back. A handler that refuses returns
``not_found(req.action)``. ``GET /f/embed.js`` (S6) must register before ``GET /f/{token}``,
or the token route takes the path.

**The writes of a door row.** Only this module runs SQL on ``public_doors``.
:func:`create_door` opens a row, :func:`rotate_door` writes a new token hash,
:func:`close_door` closes it and :func:`set_door_origins` writes its origins
(CRM-FORMS S2, task 4936). :func:`standing_door` opens or reads the one door
of a kind in :data:`STANDING_KINDS` (CRM-FORMS S13a). Each takes the caller's
``tenant_session``, so RLS keeps it in the bound org, and the caller commits.

**A standing door** (``mail_optout``). One row for each org, with ``ref_id``
the org id. A rotate and a close never touch it, because a sent mail holds
its token. The row keeps the plain token in ``public_token`` (migration 633),
because every mail prints it again. The token of a standing door is not a
secret. The value ``u`` of each link is the secret
(``gateway/mail_suppression.py``).

**No cookie.** The door never reads a cookie: a handler gets no cookie and
the three headers of :class:`DoorRequest` only. :func:`finish` strips every ``Set-Cookie`` from a door answer,
and sets ``Cache-Control: no-store``.

**The client address.** The proxy (Caddy) sets ``X-Real-IP`` to the socket
peer that it saw, and writes over any value that the client sent
(``deploy/*/caddy/Caddyfile*``, ``header_up X-Real-IP {remote_host}``). The
gateway does NOT always listen on loopback: the Hostinger unit runs uvicorn
on ``0.0.0.0:8080`` (``deploy/hostinger/acb-gateway.service``). So
:func:`client_address` reads ``X-Real-IP`` only when the socket peer is a
loopback address (127.0.0.0/8 or ::1) or is in
``PUBLIC_DOOR_TRUSTED_PROXIES`` (a comma list of addresses or networks,
empty by default). For any other peer, the peer address counts. A header
value that is not an IP address reads as absent. ``acb_common.door_limiter``
counts an IPv6 address by its /64 and an IPv4-mapped address as IPv4.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import secrets
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

from acb_common import door_limiter, get_logger, get_settings
from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import text
from starlette.responses import Response

from gateway.db import bind_tenant, get_db, release_tenant, tenant_session

_log = get_logger("gateway.public_door")

#: The largest post body (spec: 413 over 16 KiB).
BODY_MAX_BYTES = 16 * 1024

#: A token is 256 random bits, as 43 URL-safe characters
#: (``secrets.token_urlsafe(32)``).
TOKEN_RE = re.compile(r"\A[A-Za-z0-9_-]{43}\Z")

#: The two actions of a door: a page read and a post.
VIEW = "view"
SUBMIT = "submit"

#: The answer of every failure of a post that must not say why.
NOT_FOUND_BODY: dict[str, str] = {"error": "not_found"}

#: The answer of every failure of a page read that must not say why. Static
#: bytes: no org, no form, no product name. A frame may show it, so it sets
#: no ``frame-ancestors``.
NOT_FOUND_PAGE: bytes = (
    b'<!doctype html><html lang="en"><head><meta charset="utf-8">'
    b'<meta name="viewport" content="width=device-width, initial-scale=1">'
    b'<meta name="robots" content="noindex">'
    b"<title>Not available</title></head>"
    b"<body><p>This page is not available</p></body></html>"
)

#: The CSP of :data:`NOT_FOUND_PAGE`: the page loads nothing and runs nothing.
NOT_FOUND_PAGE_CSP = "default-src 'none'; base-uri 'none'; form-action 'none'"

#: Headers on every door answer.
DOOR_HEADERS: dict[str, str] = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}

#: The hash that a bad token shape looks up. No row can hold it, because no
#: token of :data:`TOKEN_RE` hashes to it, so the lookup finds nothing.
_NO_ROW_HASH = hashlib.sha256(b"public-door:no-row").hexdigest()

_LOOKUP_SQL = (
    "SELECT door_id, organization_id, kind, ref_id, allowed_origins, status "
    "FROM public.public_door_for_token(:h)"
)

_INSERT_SQL = (
    "INSERT INTO public_doors (kind, ref_id, token_hash, allowed_origins, created_by) "
    "VALUES (:kind, CAST(:ref AS uuid), :hash, CAST(:origins AS text[]), :by) "
    "RETURNING id"
)

_KIND_RE = re.compile(r"\A[a-z][a-z0-9_]{0,39}\Z")

#: The kinds that skip the flag of step 3 (CRM-FORMS S13a, B7). An opt-out
#: link must work while the forms and the door are off for the org.
FLAG_EXEMPT_KINDS: frozenset[str] = frozenset({"mail_optout"})

#: The kinds with one standing door for each org. A rotate and a close never
#: touch such a door. The SQL of :data:`_ROTATE_SQL` and :data:`_CLOSE_SQL`
#: names the same kind, and a test checks that the two agree.
STANDING_KINDS: frozenset[str] = frozenset({"mail_optout"})


# ── The token ───────────────────────────────────────────────────────────────


def mint_token() -> str:
    """A new door token: 256 random bits, 43 URL-safe characters."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """The SHA-256 of a token, as 64 lower-case hex characters. Only this goes
    to the database."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def create_door(
    db: Any,
    *,
    kind: str,
    ref_id: str,
    allowed_origins: Sequence[str] = (),
    created_by: str | None = None,
) -> tuple[str, str]:
    """Open a door for one surface, and return ``(door_id, token)``.

    *db* is the caller's ``tenant_session(org)``. The org of the row is the
    bound tenant (the column default), never an argument. The row keeps only
    the hash of the token. The caller shows the token once, and the caller
    commits."""
    if not _KIND_RE.match(kind):
        raise ValueError("bad door kind")
    if kind in STANDING_KINDS:
        raise ValueError("a standing door opens through standing_door")
    token = mint_token()
    door_id = (await db.execute(text(_INSERT_SQL), {
        "kind": kind,
        "ref": str(uuid.UUID(str(ref_id))),
        "hash": hash_token(token),
        "origins": list(allowed_origins),
        "by": created_by.lower() if created_by else None,
    })).scalar_one()
    return str(door_id), token


_ROTATE_SQL = (
    "UPDATE public_doors SET token_hash = :hash, rotated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND status = 'live' AND kind <> 'mail_optout' RETURNING id"
)

_OPEN_SQL = "SELECT 1 FROM public_doors WHERE id = CAST(:id AS uuid) AND status = 'live'"
_CLOSE_SQL = (
    "UPDATE public_doors SET status = 'closed', closed_at = COALESCE(closed_at, now()) "
    "WHERE id = CAST(:id AS uuid) AND kind <> 'mail_optout' RETURNING id"
)

_ORIGINS_SQL = (
    "UPDATE public_doors SET allowed_origins = CAST(:origins AS text[]) "
    "WHERE id = CAST(:id AS uuid) AND kind <> 'mail_optout' RETURNING id"
)


class DoorMissing(LookupError):
    """The door row is not in the bound org, a rotate found it closed, or the
    row is a standing door."""


_STANDING_INSERT_SQL = (
    "INSERT INTO public_doors (kind, ref_id, token_hash, public_token) "
    "VALUES (:kind, CAST(:ref AS uuid), :hash, :token) "
    "ON CONFLICT (organization_id, kind, ref_id) DO NOTHING RETURNING id"
)

_STANDING_READ_SQL = (
    "SELECT id, public_token FROM public_doors "
    "WHERE kind = :kind AND ref_id = CAST(:ref AS uuid) AND status = 'live'"
)


async def standing_door(db: Any, *, kind: str, ref_id: str) -> tuple[str, str]:
    """The one door of a kind in :data:`STANDING_KINDS` for *ref_id*, as
    ``(door_id, token)``. The first call opens it, and each later call reads
    the same row. Two calls at once give one row (the unique key of the kind
    and the record).

    *db* is the caller's ``tenant_session(org)``, and the caller commits.
    Raises :class:`DoorMissing` when the row is closed or holds no token."""
    if kind not in STANDING_KINDS:
        raise ValueError("not a standing door kind")
    ref = str(uuid.UUID(str(ref_id)))
    token = mint_token()
    row = (await db.execute(text(_STANDING_INSERT_SQL), {
        "kind": kind, "ref": ref, "hash": hash_token(token), "token": token,
    })).first()
    if row is not None:
        return str(row.id), token
    found = (await db.execute(text(_STANDING_READ_SQL), {"kind": kind, "ref": ref})).first()
    if found is None or not found.public_token:
        raise DoorMissing("no live standing door")
    return str(found.id), str(found.public_token)


async def rotate_door(db: Any, door_id: str) -> str:
    """Write a new token hash on a live door, and return the new token.

    The old token gives no row in the lookup at once, so it gets the flat
    404 (CRM-M10 S2 build notes). *db* is the caller's ``tenant_session``.
    RLS keeps the UPDATE in the bound org. The caller commits. A closed row,
    or a row of another org, raises :class:`DoorMissing`."""
    token = mint_token()
    row = (await db.execute(text(_ROTATE_SQL), {
        "id": str(uuid.UUID(str(door_id))), "hash": hash_token(token),
    })).first()
    if row is None:
        raise DoorMissing("no live door")
    return token


async def close_door(db: Any, door_id: str) -> None:
    """Close a door. The lookup returns no row for its token after this. A
    second close keeps the first ``closed_at``. Raises :class:`DoorMissing`
    when the bound org has no such row."""
    row = (await db.execute(text(_CLOSE_SQL), {"id": str(uuid.UUID(str(door_id)))})).first()
    if row is None:
        raise DoorMissing("no door")


async def door_open(db: Any, door_id: str) -> bool:
    """True while a door of the bound org is live. It changes nothing."""
    row = (await db.execute(text(_OPEN_SQL), {"id": str(uuid.UUID(str(door_id)))})).first()
    return row is not None


async def set_door_origins(db: Any, door_id: str, allowed_origins: Sequence[str]) -> None:
    """Write the allowed origins of a door. The caller writes the same list
    on its own record in the same transaction. Raises :class:`DoorMissing`
    when the bound org has no such row."""
    row = (await db.execute(text(_ORIGINS_SQL), {
        "id": str(uuid.UUID(str(door_id))), "origins": list(allowed_origins),
    })).first()
    if row is None:
        raise DoorMissing("no door")


# ── The door row ────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Door:
    """The live row of a token. The org comes only from here."""

    id: str
    organization_id: str
    kind: str
    ref_id: str
    allowed_origins: tuple[str, ...]


async def _door_for_token(token_hash: str) -> list[Any]:
    """The rows of ``public_door_for_token``. Tenant DISCOVERY.

    The org is the answer, so the read cannot run bound. It runs on an unbound
    session and reads ONLY through the SECURITY DEFINER lookup of migration
    607, which sees through FORCE RLS. Only ``acb_app`` may run it.
    Registered in ``test_db_engine_seam.H2_TENANT_DISCOVERY_SITES``."""
    db = await get_db()
    try:
        return list((await db.execute(text(_LOOKUP_SQL), {"h": token_hash})).fetchall())
    finally:
        await db.close()


async def resolve(token: str) -> Door | None:
    """The live door of *token*, or ``None``. A bad shape runs one lookup of
    a hash that no row holds, so it takes about the time of a forged token.

    A database fault gives ``None``, so the caller sends the flat 404 with the
    same bytes. The log names the class of the fault only, never its text,
    because the text can hold the SQL or the hash."""
    good = isinstance(token, str) and bool(TOKEN_RE.match(token))
    try:
        rows = await _door_for_token(hash_token(token) if good else _NO_ROW_HASH)
    except Exception as exc:  # every fault is the flat 404
        _log.warning("public_door.lookup_failed", error_class=type(exc).__name__)
        return None
    if not good or len(rows) != 1:
        return None
    row = rows[0]
    if row.status != "live" or row.organization_id is None:
        return None
    return Door(
        id=str(row.door_id),
        organization_id=str(row.organization_id),
        kind=str(row.kind),
        ref_id=str(row.ref_id),
        allowed_origins=tuple(row.allowed_origins or ()),
    )


# ── The flag ────────────────────────────────────────────────────────────────


def _parse_orgs(raw: str) -> frozenset[str]:
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def door_allowed(organization_id: str | None) -> bool:
    """True when ``PUBLIC_DOOR_ORGS`` holds the org, or holds ``*``.

    The one reader of the flag. Default OFF. It reads the settings on each
    call, so a SIGHUP reload applies a flip (``docs/flag_reload.md``). The org
    is the org of the token row, never request input. A fault reads as off."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        listed = _parse_orgs(str(getattr(get_settings(), "public_door_orgs", "") or ""))
    except Exception:
        return False
    return "*" in listed or org in listed


# ── The surfaces ────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class DoorRequest:
    """What a surface handler gets. It holds no cookie, and the three headers
    below only.

    ``db`` is the ``tenant_session`` of the org of the door. ``body`` is the
    raw post body (at most 16 KiB), empty for a page read. ``query`` is the
    query string. ``origin`` is the ``Origin`` header, already checked.
    ``address`` is the hashed client address. ``path`` is the URL path of
    the request (``/f/<token>``, plus ``/submit`` for a post), so a page with
    no script can post to its own door (CRM-FORMS S13a). ``referer`` and
    ``fetch_dest`` are the ``Referer`` and the ``Sec-Fetch-Dest`` headers,
    NOT checked: a client can send any value. A form reads them to show a
    member which website loads it, and for nothing else (CRM-M10-UX-5)."""

    door: Door
    action: str
    db: Any
    body: bytes
    query: Mapping[str, str]
    origin: str | None
    address: str
    path: str = ""
    referer: str | None = None
    fetch_dest: str | None = None


class SurfaceHandler(Protocol):
    """One kind of public surface (``crm_form`` in S3)."""

    async def view(self, req: DoorRequest) -> Response: ...

    async def submit(self, req: DoorRequest) -> Response: ...

    # Optional: ``def error_page(self, status: int, code: str,
    # headers: dict[str, str] | None) -> Response``. See "A page for a
    # person" in the module docstring.


_SURFACES: dict[str, SurfaceHandler] = {}


def register_surface(kind: str, handler: SurfaceHandler) -> None:
    """Register the handler of one kind. A second handler of a kind raises."""
    if not _KIND_RE.match(kind):
        raise ValueError(f"bad door kind {kind!r}")
    if kind in _SURFACES:
        raise ValueError(f"door kind {kind!r} already has a handler")
    _SURFACES[kind] = handler


def surface_for(kind: str) -> SurfaceHandler | None:
    """The handler of *kind*, or ``None``."""
    return _SURFACES.get(kind)


# ── The answers ─────────────────────────────────────────────────────────────


def finish(resp: Response) -> Response:
    """Every door answer passes here: no ``Set-Cookie``, and ``no-store``.
    It keeps the ``background`` of the answer, so a task of a handler runs
    after :func:`serve` commits and releases the tenant (CRM-FORMS S3b)."""
    while "set-cookie" in resp.headers:
        del resp.headers["set-cookie"]
    for name, value in DOOR_HEADERS.items():
        resp.headers[name] = value
    return resp


def not_found(action: str = SUBMIT) -> Response:
    """The flat 404. The same status and bytes for every failure of one
    action: the JSON body for a post, the static page for a page read."""
    if action == VIEW:
        return finish(HTMLResponse(NOT_FOUND_PAGE, status_code=404,
                                   headers={"Content-Security-Policy": NOT_FOUND_PAGE_CSP}))
    return finish(JSONResponse(NOT_FOUND_BODY, status_code=404))


def _error(status: int, code: str, headers: Mapping[str, str] | None = None) -> Response:
    return finish(JSONResponse({"error": code}, status_code=status, headers=dict(headers or {})))


# ── The guards ──────────────────────────────────────────────────────────────


class _TooLarge(Exception):
    pass


async def read_capped(request: Request) -> bytes:
    """The raw body, refused past :data:`BODY_MAX_BYTES`."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > BODY_MAX_BYTES:
        raise _TooLarge
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > BODY_MAX_BYTES:
            raise _TooLarge
        chunks.append(chunk)
    return b"".join(chunks)


def _norm_origin(value: str) -> str:
    return value.strip().rstrip("/").lower()


def own_origins(request: Request) -> frozenset[str]:
    """The origins of the host that serves the door. A post of the hosted page
    or of its iframe carries one of them. The ``Host`` header is the one that
    the proxy passed on; the client sets no other input here."""
    out: set[str] = set()
    base = str(getattr(get_settings(), "public_api_base_url", "") or "").strip()
    if base:
        parts = urlsplit(base)
        if parts.scheme and parts.netloc:
            out.add(f"{parts.scheme}://{parts.netloc}".lower())
    host = request.headers.get("host", "").strip().lower()
    if host:
        out.add(f"https://{host}")
        out.add(f"{request.url.scheme}://{host}".lower())
    return frozenset(out)


def origin_ok(origin: str | None, allowed: Sequence[str],
              own: frozenset[str] = frozenset()) -> bool:
    """The Origin rule of the module docstring."""
    if origin is None:
        return True
    norm = _norm_origin(origin)
    if norm in own:
        return True
    if not allowed:
        return True
    if norm == "null":
        return False
    return norm in {_norm_origin(a) for a in allowed}


def _parse_networks(raw: str) -> tuple[Any, ...]:
    nets = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            nets.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            _log.warning("public_door.bad_trusted_proxy")
    return tuple(nets)


def _trusted_peer(peer: str) -> bool:
    """True when *peer* may set ``X-Real-IP``: a loopback address, or an
    address in ``PUBLIC_DOOR_TRUSTED_PROXIES``."""
    try:
        ip = ipaddress.ip_address(peer)
    except ValueError:
        return False
    if ip.is_loopback:
        return True
    raw = str(getattr(get_settings(), "public_door_trusted_proxies", "") or "")
    return any(ip in net for net in _parse_networks(raw) if ip.version == net.version)


def client_address(request: Request) -> str:
    """The client address. See "The client address" in the module docstring."""
    peer = request.client.host if request.client else ""
    if peer and _trusted_peer(peer):
        real = request.headers.get("x-real-ip", "").strip()
        if real:
            try:
                return str(ipaddress.ip_address(real))
            except ValueError:
                pass
    return peer or "unknown"


# ── One request ─────────────────────────────────────────────────────────────


async def serve(request: Request, token: str, action: str) -> Response:
    """Run one door request through steps 1 to 7 of the module docstring."""
    body = b""
    if action == SUBMIT:
        try:
            body = await read_capped(request)
        except _TooLarge:
            return _error(413, "too_large")

    door = await resolve(token)
    if door is None:
        return not_found(action)
    if door.kind not in FLAG_EXEMPT_KINDS and not door_allowed(door.organization_id):
        return not_found(action)
    handler = surface_for(door.kind)
    if handler is None:
        return not_found(action)

    page = getattr(handler, "error_page", None)

    def refuse(status: int, code: str, headers: Mapping[str, str] | None = None) -> Response:
        if page is None:
            return not_found(action) if status == 404 else _error(status, code, headers)
        return finish(page(status, code, dict(headers or {})))

    origin = request.headers.get("origin")
    if not origin_ok(origin, door.allowed_origins, own_origins(request)):
        return refuse(403, "origin")

    addr = door_limiter.address_hash(door.id, client_address(request))
    windows = door_limiter.SUBMIT_WINDOWS if action == SUBMIT else door_limiter.VIEW_WINDOWS
    try:
        verdict = await door_limiter.take(door.organization_id, door.id, action, addr, windows)
    except door_limiter.LimiterUnavailable as exc:
        _log.warning("public_door.limiter_unavailable", error=str(exc), kind=door.kind)
        return refuse(503, "unavailable")
    if not verdict.allowed:
        return refuse(429, "rate_limited", {"Retry-After": str(verdict.retry_after)})

    bound = bind_tenant(door.organization_id)
    try:
        async with tenant_session(door.organization_id) as db:
            req = DoorRequest(
                door=door, action=action, db=db, body=body,
                query=dict(request.query_params), origin=origin, address=addr,
                path=request.url.path, referer=request.headers.get("referer"),
                fetch_dest=request.headers.get("sec-fetch-dest"))
            if action == SUBMIT:
                resp = await handler.submit(req)
            else:
                resp = await handler.view(req)
    except Exception as exc:
        _log.warning("public_door.handler_failed", kind=door.kind, action=action,
                     error=type(exc).__name__)
        return refuse(404, "not_found")
    finally:
        release_tenant(bound)
    return finish(resp)


__all__ = [
    "BODY_MAX_BYTES",
    "DOOR_HEADERS",
    "FLAG_EXEMPT_KINDS",
    "NOT_FOUND_BODY",
    "NOT_FOUND_PAGE",
    "NOT_FOUND_PAGE_CSP",
    "STANDING_KINDS",
    "SUBMIT",
    "TOKEN_RE",
    "VIEW",
    "Door",
    "DoorMissing",
    "DoorRequest",
    "SurfaceHandler",
    "client_address",
    "close_door",
    "create_door",
    "door_allowed",
    "door_open",
    "finish",
    "hash_token",
    "mint_token",
    "not_found",
    "origin_ok",
    "own_origins",
    "read_capped",
    "register_surface",
    "resolve",
    "rotate_door",
    "serve",
    "set_door_origins",
    "standing_door",
    "surface_for",
]
