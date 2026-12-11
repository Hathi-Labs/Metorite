"""Fakes of the API-3 call suites (task 3789). No real network, no real token.

* :class:`FakeRedis` is the redis-py surface of the limiter and the daily
  budget, behind the real ``TenantRedis``. ``down`` makes each call raise.
* :class:`Wire` replaces ``outbound_guard.send`` and ``outbound_guard._resolve``.
  So ``request_https`` and ``check_mcp_url`` run for real, and no socket opens.
* :func:`mock_wire` keeps the REAL ``send`` and gives httpx a mock transport,
  for the redirect and the cut answer.

The tokens are sentinels. Each suite asserts that no answer, error text or
log line holds one.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from gateway import outbound_guard
from gateway.connections.api import connect
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.crm_sources.base import SourceCredential
from gateway.crm_sources.zoho import auth

S_ACCESS = "SENTINEL-API3-ACCESS-7f3a9c41"
S_REFRESH = "SENTINEL-API3-REFRESH-2b8e06d7"
S_ACCESS_B = "SENTINEL-API3-ACCESS-B-91c0e2"
S_REFRESH_B = "SENTINEL-API3-REFRESH-B-5d4f13"
SENTINELS = (S_ACCESS, S_REFRESH, S_ACCESS_B, S_REFRESH_B)

ORG_A = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a01"
ORG_B = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a02"
ADMIN = "admin@api3.test"
MEMBER = "member@api3.test"
BOOKS_ORG = "60001"
BOOKS_ORG_B = "60002"
API_HOST = "https://www.zohoapis.in"
PUBLIC_IP = "93.184.216.34"

ADMIN_PERMS = ["integrations:use:*", "integrations:manage"]
MEMBER_PERMS = ["integrations:use:*"]

REAL_CLIENT = httpx.AsyncClient
REAL_SEND = outbound_guard.send


def user(email: str = ADMIN, org: str | None = ORG_A, perms: list[str] | None = None) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(perms if perms is not None else ADMIN_PERMS),
        organization_id=org,
    )


def credential(access: str = S_ACCESS, refresh: str = S_REFRESH, *,
               books_org: str = BOOKS_ORG, api_domain: str = API_HOST,
               template: Any = ZOHO_BOOKS) -> SourceCredential:
    """A sentinel credential with the ``provider_meta`` of API-2."""
    meta = connect.provider_meta(template, {
        auth.META_LOCATION: "in", auth.META_API_DOMAIN: api_domain,
        auth.META_ACCOUNTS_SERVER: "https://accounts.zoho.in",
    }, organization_id=books_org)
    meta[auth.META_API_DOMAIN] = api_domain  # a test may name a bad host
    return SourceCredential(
        access_token=access, refresh_token=refresh,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        scopes=connect.ZOHO_BOOKS_SCOPES, provider_meta=meta,
    )


# ── Redis ────────────────────────────────────────────────────────────────────


class _Pipe:
    def __init__(self, owner: FakeRedis, transaction: bool) -> None:
        self.owner, self.transaction, self.ops = owner, transaction, []

    def incr(self, key: str, amount: int = 1) -> _Pipe:
        self.ops.append(("incr", key, amount))
        return self

    def expireat(self, key: str, when: int) -> _Pipe:
        self.ops.append(("expireat", key, when))
        return self

    async def execute(self) -> list[Any]:
        self.owner._check()
        self.owner.multi.append((self.transaction, [op[0] for op in self.ops]))
        out: list[Any] = []
        for op, key, value in self.ops:
            if op == "incr":
                self.owner.data[key] = int(self.owner.data.get(key, 0)) + value
                out.append(self.owner.data[key])
            else:
                self.owner.ends[key] = value
                out.append(True)
        return out


@dataclass
class FakeRedis:
    """The calls of ``mcp_tools._spend`` and of the daily budget."""

    data: dict[str, Any] = field(default_factory=dict)
    ttls: dict[str, int] = field(default_factory=dict)
    ends: dict[str, int] = field(default_factory=dict)
    multi: list[tuple[bool, list[str]]] = field(default_factory=list)
    down: bool = False

    def _check(self) -> None:
        if self.down:
            raise ConnectionError("redis is down")

    async def set(self, key: str, value: Any, nx: bool = False, ex: int | None = None) -> bool:
        self._check()
        if nx and key in self.data:
            return False
        self.data[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def incr(self, key: str, amount: int = 1) -> int:
        self._check()
        self.data[key] = int(self.data.get(key, 0)) + amount
        return int(self.data[key])

    async def decrby(self, key: str, amount: int = 1) -> int:
        self._check()
        self.data[key] = int(self.data.get(key, 0)) - amount
        return int(self.data[key])

    async def ttl(self, key: str) -> int:
        self._check()
        return self.ttls.get(key, -1)

    async def expire(self, key: str, seconds: int) -> bool:
        self._check()
        self.ttls[key] = seconds
        return True

    async def get(self, key: str) -> Any:
        self._check()
        return self.data.get(key)

    async def setex(self, key: str, seconds: int, value: Any) -> bool:
        self._check()
        self.data[key], self.ttls[key] = value, seconds
        return True

    def pipeline(self, transaction: bool = False) -> _Pipe:
        return _Pipe(self, transaction)


def use_redis(monkeypatch: Any, raw: FakeRedis) -> None:
    """The fake behind the limiter and the budget, through ``TenantRedis``."""
    from acb_common.tenant_redis import TenantRedis
    from gateway.connections import mcp_tools
    from gateway.routes import api_connections as routes

    monkeypatch.setattr(routes, "_redis", lambda: TenantRedis(raw))
    monkeypatch.setattr(mcp_tools, "_redis", lambda: TenantRedis(raw))


# ── The wire ─────────────────────────────────────────────────────────────────


def books_page(count: int, *, amount: Any = 10, currency: str = "INR",
               extra: dict[str, Any] | None = None) -> bytes:
    invoices = [{"invoice_id": str(1000 + i), "total": amount, "currency_code": currency}
                for i in range(count)]
    return json.dumps({"code": 0, "message": "success", "invoices": invoices,
                       **(extra or {})}).encode()


@dataclass
class Sent:
    host: str
    ip: str
    method: str
    url: str
    headers: dict[str, str]


@dataclass
class Wire:
    """``outbound_guard.send``: it records each request and answers with
    ``answer`` (an Answer, a list of them, a callable, or an exception)."""

    answer: Any = None
    sent: list[Sent] = field(default_factory=list)
    #: The ``max_bytes`` of each request, or None (API-10c-P).
    caps: list[int | None] = field(default_factory=list)

    async def send(self, target: outbound_guard.Target, method: str, *,
                   headers: dict[str, str] | None = None, content: Any = None,
                   json: Any = None, max_bytes: int | None = None) -> outbound_guard.Answer:
        self.sent.append(Sent(host=target.host, ip=target.ip, method=method,
                              url=str(target.url), headers=dict(headers or {})))
        self.caps.append(max_bytes)
        answer = self.answer
        if callable(answer):
            answer = answer(self.sent[-1])
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        if answer is None:
            return outbound_guard.Answer(status_code=200, body=books_page(1))
        return answer


def use_wire(monkeypatch: Any, wire: Wire) -> Wire:
    monkeypatch.setattr(outbound_guard, "_resolve", lambda host, port: [PUBLIC_IP])
    monkeypatch.setattr(outbound_guard, "send", wire.send)
    return wire


class _Chunks(httpx.AsyncByteStream):
    """A body that arrives in chunks of 16 KiB, as from a socket."""

    def __init__(self, body: bytes) -> None:
        self.body = body

    async def __aiter__(self) -> Any:
        for at in range(0, len(self.body), 16 * 1024):
            yield self.body[at:at + 16 * 1024]


def streamed(body: bytes, status: int = 200) -> httpx.Response:
    """An answer that the real ``send`` streams, as from a socket."""
    return httpx.Response(status, stream=_Chunks(body))


def mock_wire(monkeypatch: Any, handler: Callable[[httpx.Request], httpx.Response]) -> list[httpx.Request]:
    """The REAL ``send``, over a mock transport. Each request is recorded."""
    seen: list[httpx.Request] = []

    def _record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    transport = httpx.MockTransport(_record)

    def _client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs.setdefault("transport", transport)
        return REAL_CLIENT(*args, **kwargs)

    monkeypatch.setattr(outbound_guard, "_resolve", lambda host, port: [PUBLIC_IP])
    monkeypatch.setattr(outbound_guard, "send", REAL_SEND)
    monkeypatch.setattr(httpx, "AsyncClient", _client)
    return seen


# ── The hermetic store ───────────────────────────────────────────────────────


@dataclass
class Rows:
    """The ``api:<id>`` row of each org, for the hermetic suites."""

    rows: dict[tuple[str, str], tuple[str, SourceCredential, str]] = field(default_factory=dict)
    reads: list[tuple[str, str]] = field(default_factory=list)
    many: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)

    def put(self, org: str, cred: SourceCredential, *, provider: str = "api:zoho_books",
            status: str = "connected") -> None:
        self.rows[(org, provider)] = ("0b0e8c1e-0000-4000-8000-0000000a3a3" + org[-1], cred, status)

    @asynccontextmanager
    async def session(self, org: str) -> Any:
        yield object()

    async def get(self, db: Any, org: str, provider: str, owning_app: str, **kw: Any) -> Any:
        from gateway.connections import store

        self.reads.append((org, provider))
        found = self.rows.get((org, provider))
        if found is None:
            return None
        row_id, cred, status = found
        return store.Connection(
            id=row_id, organization_id=org, provider=provider, owning_app=owning_app,
            scope_kind="org", member_email=None, status=status,
            provider_meta=dict(cred.provider_meta), scopes=tuple(cred.scopes),
            connected_by=ADMIN, last_sync_at=None, last_error=None,
            created_at=None, updated_at=None,
        )

    async def get_many(self, db: Any, org: str, providers: list[str], owning_app: str) -> Any:
        """``store.get_many``: one read, the rows that exist, by provider."""
        self.many.append((org, tuple(providers)))
        kept = len(self.reads)
        out = {}
        for provider in providers:
            row = await self.get(db, org, provider, owning_app)
            if row is not None:
                out[provider] = row
        del self.reads[kept:]  # one batched read is not one read for each name
        return out

    async def fresh(self, org: str, *, provider: str, accept: Any = None, **kw: Any) -> Any:
        found = self.rows.get((org, provider))
        # A disconnect drops the blob, so no credential comes back (API-8a).
        return found[1] if found and found[2] != "disconnected" else None

    async def save_credential(self, db: Any, org: str, provider: str, owning_app: str,
                              credential: SourceCredential, **kw: Any) -> Any:
        """``store.save_credential``: the row is ``connected`` with the blob."""
        self.put(org, credential, provider=provider)
        return await self.get(db, org, provider, owning_app)

    async def disconnect(self, db: Any, org: str, row_id: str) -> Any:
        """``store.disconnect``: the blob goes, and the row reads ``disconnected``."""
        for (o, provider), (rid, cred, _status) in list(self.rows.items()):
            if o == org and rid == row_id:
                self.rows[(o, provider)] = (rid, cred, "disconnected")
                return await self.get(db, org, provider, "integrations")
        return None


def use_rows(monkeypatch: Any, rows: Rows) -> Rows:
    from gateway.connections import shared_token, store
    from gateway.routes import api_connections as routes

    monkeypatch.setattr(routes, "tenant_session", rows.session)
    monkeypatch.setattr(store, "get", rows.get)
    monkeypatch.setattr(store, "get_many", rows.get_many)
    monkeypatch.setattr(shared_token, "fresh_credential", rows.fresh)
    return rows


def flag(monkeypatch: Any, value: str = "*") -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "api_connections_orgs", value, raising=False)


def hermetic(monkeypatch: Any, *, wire: Wire | None = None) -> tuple[Rows, Wire, FakeRedis]:
    """The flag on, one row for org A, a fake wire and a fake Redis."""
    flag(monkeypatch)
    rows = use_rows(monkeypatch, Rows())
    rows.put(ORG_A, credential())
    raw = FakeRedis()
    use_redis(monkeypatch, raw)
    no_waits(monkeypatch)
    return rows, use_wire(monkeypatch, wire or Wire()), raw


def no_waits(monkeypatch: Any) -> list[float]:
    """The wait before the second try of a read (task 6024) takes no time, and
    the clock of the seam still moves by it. Returns each wait."""
    from gateway.connections import api_egress

    waits: list[float] = []

    async def _sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(api_egress, "_sleep", _sleep, raising=False)
    monkeypatch.setattr(api_egress, "_stagger", lambda: 0.0, raising=False)
    monkeypatch.setattr(api_egress, "_monotonic", lambda: 1000.0 + sum(waits), raising=False)
    return waits


async def call(who: Any, method: str, path: str, *, body: Any = None,
               content: bytes | None = None,
               params: dict[str, str] | None = None,
               headers: dict[str, str] | None = None) -> httpx.Response:
    """One request through the real router, as *who*. The tenant comes from
    the user, never from the request."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import api_connections as routes

    async def _caller() -> Any:
        if who is not None and who.organization_id:
            bind_tenant(who.organization_id)
        return who

    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with REAL_CLIENT(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway.test",
        ) as client:
            return await client.request(method, path, json=body, content=content, params=params,
                                        headers=headers)
    finally:
        release_tenant(scope)


def read(op: str = "list_invoices", **kw: Any) -> dict[str, Any]:
    total = kw.pop("total", False)
    summary = kw.pop("summary", None)
    return {"op": op, "args": kw, **({"total": True} if total else {}),
            **({"summary": summary} if summary is not None else {})}


def use_template(monkeypatch: Any, template: Any) -> None:
    """Serve *template* as ``zoho_books``."""
    from gateway.connections import api as api_templates

    monkeypatch.setattr(api_templates, "template",
                        lambda name: template if name == "zoho_books" else None)


def with_op(template: Any, op: Any) -> Any:
    """*template* with one more op."""
    return replace(template, operations=(*template.operations, op))


# ── An org template (API-8a S3a, task 4738) ──────────────────────────────────

S_KEY = "SENTINEL-API8A-KEY-4e1d77c2"
ORG_HOST = "https://jsonplaceholder.typicode.com"


def org_template(kind: str = "none", *, header: str = "", scheme: str = "",
                 host: str = ORG_HOST, **changes: Any) -> Any:
    """A template of one org that passes ``validate_org``: the shape that the
    S3b loader builds from a stored body (§2.14)."""
    from gateway.connections.api.template import Limits, SignIn, Template, preset_operation

    if kind == "key_header" and not header:
        header, scheme = "Authorization", "Bearer"
    base = Template(
        id="jsonplaceholder", label="JSONPlaceholder",
        summary="Fake posts and users for a demo of a public API.",
        hosts=(("main", host),), sign_in=SignIn(kind=kind, header=header, scheme=scheme),
        context=(),
        operations=(
            preset_operation("list_posts", "/posts", "List the posts.", {},
                             {"user_id": "number", "limit": "page_size"}),
            preset_operation("get_post", "/posts/{post_id}", "Read one post.",
                             {"post_id": "id"}, {}),
        ),
        limits=Limits(per_minute=60),
    )
    return replace(base, **changes)


def org_credential(key: str = "", *, sealed_host: str = ORG_HOST,
                   expired: bool = True) -> SourceCredential:
    """The sealed blob of an org row: the key (or none) and the host. It is
    out of date by its clock, so a check that asks for a refresh would."""
    when = datetime.now(UTC) + (timedelta(hours=-1) if expired else timedelta(hours=1))
    return SourceCredential(access_token=key, refresh_token="", expires_at=when,
                            provider_meta={auth.META_API_DOMAIN: sealed_host})


# ── The store of org templates (API-8a S3b, task 4833) ───────────────────────

ORG_HOST_BARE = "jsonplaceholder.typicode.com"
CONNECT_PERMS = ["feature:integrations", "integrations:manage", "integrations:use:*"]
ORG_CONNECT = "/integrations/api/org/connect"
_ABSENT = object()


def discovery_flag(monkeypatch: Any, value: str = "*") -> None:
    """``API_DISCOVERY_ORGS``: the kill switch of the org templates."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "api_discovery_orgs", value, raising=False)


def org_draft(kind: str = "none", *, header: str | None = None, scheme: str | None = None,
              host: str = ORG_HOST_BARE, **over: Any) -> dict[str, Any]:
    """The draft of :func:`org_template`, in the wire shape of §2.14."""
    sign_in: dict[str, Any] = {"kind": kind}
    if kind == "key_header" and header is None:
        header, scheme = "Authorization", "Bearer" if scheme is None else scheme
    if header is not None:
        sign_in["header"] = header
    if scheme is not None:
        sign_in["scheme"] = scheme
    draft = {
        "service_id": "JSONPlaceholder", "label": "JSONPlaceholder",
        "summary": "Fake posts and users for a demo of a public API.", "host": host,
        "sign_in": sign_in, "source": "ai",
        "operations": [
            {"name": "list_posts", "path": "/posts", "title": "List the posts.",
             "path_keys": {}, "query_keys": {"user_id": "number", "limit": "page_size"}},
            {"name": "get_post", "path": "/posts/{post_id}", "title": "Read one post.",
             "path_keys": {"post_id": "id"}, "query_keys": {}},
        ],
    }
    draft.update(over)
    return draft


def connect_body(draft: dict[str, Any] | None = None, *, approved: Any = ("list_posts", "get_post"),
                 test_op: Any = "list_posts", confirmed_host: Any = _ABSENT,
                 key: Any = _ABSENT) -> dict[str, Any]:
    """The body of ``POST /integrations/api/org/connect``."""
    draft = draft if draft is not None else org_draft()
    body = {"draft": draft, "approved": list(approved) if isinstance(approved, tuple) else approved,
            "test_op": test_op,
            "confirmed_host": draft.get("host") if confirmed_host is _ABSENT else confirmed_host}
    if key is not _ABSENT:
        body["key"] = key
    return body


@dataclass
class OrgTemplates:
    """The ``api_org_templates`` rows of each org, for the hermetic suites.
    The R8 suite runs the real SQL."""

    rows: dict[tuple[str, str], Any] = field(default_factory=dict)
    reads: list[tuple[str, str]] = field(default_factory=list)
    deleted: list[tuple[str, str]] = field(default_factory=list)
    many: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)

    def put(self, org: str, template_id: str, body: Any, *, host: str = ORG_HOST_BARE,
            version: int = 1, ops_hash: str | None = None, body_hash: str | None = None) -> None:
        """A row as the connect route writes it. *ops_hash* and *body_hash*
        default to the hashes of the body."""
        from gateway.connections import api_org_templates as aot

        if ops_hash is None:
            ops_hash = connect.ops_hash(aot.template_from_body(template_id, version, host, body))
        self.rows[(org, template_id)] = aot.Stored(
            template_id=template_id, version=version, body=json.loads(json.dumps(body)),
            ops_hash=ops_hash,
            body_hash=body_hash if body_hash is not None else aot.body_hash(template_id, host, body),
            host=host)

    async def read(self, db: Any, org: str, template_id: str) -> Any:
        self.reads.append((org, template_id))
        return self.rows.get((org, template_id))

    async def read_many(self, db: Any, org: str, ids: list[str]) -> dict[str, Any]:
        self.many.append((org, tuple(ids)))
        return {t: self.rows[(org, t)] for t in ids if (org, t) in self.rows}

    async def read_ids(self, db: Any, org: str) -> list[str]:
        self.reads.append((org, "*"))
        return sorted(t for (o, t) in self.rows if o == org)

    async def has_room(self, db: Any, org: str, template_id: str) -> bool:
        from gateway.connections import api_org_templates as aot

        held = [t for (o, t) in self.rows if o == org]
        return template_id in held or len(held) < aot.MAX_ORG_TEMPLATES

    async def save(self, db: Any, org: str, plan: Any, *, approved_by: str) -> int:
        from gateway.connections import api_org_templates as aot

        old = self.rows.get((org, plan.template.id))
        version = old.version + 1 if old is not None else 1
        self.rows[(org, plan.template.id)] = aot.Stored(
            template_id=plan.template.id, version=version,
            body=json.loads(json.dumps(plan.body)), ops_hash=plan.ops_hash,
            body_hash=plan.body_hash, host=plan.host)
        return version

    async def delete(self, db: Any, org: str, template_id: str) -> None:
        self.deleted.append((org, template_id))
        self.rows.pop((org, template_id), None)


def use_org_templates(monkeypatch: Any, templates: OrgTemplates) -> OrgTemplates:
    from gateway.connections import api_org_templates as aot

    monkeypatch.setattr(aot, "_read", templates.read)
    monkeypatch.setattr(aot, "_read_ids", templates.read_ids)
    monkeypatch.setattr(aot, "_read_many", templates.read_many)
    for name in ("has_room", "save", "delete"):
        monkeypatch.setattr(aot, name, getattr(templates, name))
    return templates


class _LockDb:
    """The session of the connect route: it records each statement."""

    def __init__(self, seen: list[str]) -> None:
        self.seen = seen

    async def execute(self, statement: Any, params: Any = None) -> Any:
        key = params.get("key") if isinstance(params, dict) else None
        self.seen.append(f"{statement} key={key}" if key else str(statement))
        return None


@dataclass
class OrgWorld:
    rows: Rows
    templates: OrgTemplates
    wire: Wire
    redis: FakeRedis
    statements: list[str]


def org_world(monkeypatch: Any, *, wire: Wire | None = None) -> OrgWorld:
    """Both flags on, no row, the store of org templates, a fake wire and a
    fake Redis. The connect route and the call routes share the fakes."""
    from gateway.connections import store
    from gateway.routes import integrations_api_connect as connect_routes

    flag(monkeypatch)
    discovery_flag(monkeypatch)
    rows = use_rows(monkeypatch, Rows())
    monkeypatch.setattr(store, "save_credential", rows.save_credential)
    monkeypatch.setattr(store, "disconnect", rows.disconnect)
    templates = use_org_templates(monkeypatch, OrgTemplates())
    raw = FakeRedis()
    use_redis(monkeypatch, raw)
    statements: list[str] = []

    @asynccontextmanager
    async def _session(org: str) -> Any:
        yield _LockDb(statements)

    monkeypatch.setattr(connect_routes, "tenant_session", _session)
    monkeypatch.setattr(connect_routes, "audit_integration_api", lambda *a, **k: None)
    return OrgWorld(rows=rows, templates=templates, wire=use_wire(monkeypatch, wire or Wire()),
                    redis=raw, statements=statements)


async def call_connect(who: Any, body: Any = None, *, content: bytes | None = None) -> httpx.Response:
    """One request to the connect route of an org template, as *who*."""
    return await _post_api_connect(ORG_CONNECT, who, body, content=content)


ORG_DRAFT = "/integrations/api/org/draft"


async def call_draft(who: Any, body: Any = None, *, content: bytes | None = None) -> httpx.Response:
    """One request to the draft route of an org template (API-8a S4a), as *who*."""
    return await _post_api_connect(ORG_DRAFT, who, body, content=content)


async def _post_api_connect(path: str, who: Any, body: Any = None, *,
                            content: bytes | None = None) -> httpx.Response:
    """One POST through the real router of ``integrations_api_connect``, as
    *who*. The tenant comes from the user, never from the request."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import integrations_api_connect as connect_routes

    async def _caller() -> Any:
        if who is not None and who.organization_id:
            bind_tenant(who.organization_id)
        return who

    app = FastAPI()
    app.include_router(connect_routes.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with REAL_CLIENT(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway.test",
        ) as client:
            if content is not None:
                return await client.post(path, content=content,
                                         headers={"Content-Type": "application/json"})
            return await client.post(path, json=body)
    finally:
        release_tenant(scope)
