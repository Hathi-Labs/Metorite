"""STU-O1 (task 1506, CRM-FORMS S1): the one public door, R8.

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", "The
door" and done-when 1 to 3, and ``project-docs/specs/ai_studio_rows/O1.md``.

Runs against a REAL Postgres, through the phase-4-promoted catalog of
``test_h3_rls_promotion_rehearsal.py``, as the non-privileged app role (no
superuser, no BYPASSRLS). It pins:

* A valid token reaches one org: the SECURITY DEFINER lookup of migration 607
  finds the row across tenants, the door binds that org, and the handler sees
  its own row under FORCE RLS.
* A forged token, a closed row and the token of org A while only org B is on
  ``PUBLIC_DOOR_ORGS`` give the flat 404 and write nothing (no row, no count).
* A token of org A never reaches org B: the handler of a door of A runs bound
  to A only, and org B cannot read the row of A.
* The table refuses a row stamped with another org (WITH CHECK).
* The 11th post in one minute from one address is refused, when two limiter
  clients on one real Redis (two gateway processes) share the count.
* The count with no organization (WS-55 EA-7a) is one count for two clients, in
  the reserved scope of the limiter. A refused request takes no room, each key
  has an end, and 500 requests at once hold at most four connections.
* The count of ``/mcp`` (WS-MCP EA-7b): a live token leaves each window, and a
  refused token stays.

Redis: ``DOOR_R8_REDIS_URL`` names a real Redis 7. The class that needs it
skips with a clear reason when the variable is unset. The Postgres classes
never skip while ``TENANT_LADDER_DATABASE_URL`` is set::

    docker run -d --rm --name door-r8-redis -p 127.0.0.1:16412:6379 redis:7-alpine
    DOOR_R8_REDIS_URL=redis://127.0.0.1:16412/0 \\
    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5444/acb_tenant \\
        uv run pytest tests/unit/test_public_door_r8.py -v -rs

The migration is found by CONTENT, never by number (R1).
"""

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from acb_common import door_limiter, get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from gateway import public_door
from gateway.routes import public_door as routes
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._door_clock import hold_door_clock
from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` and ``app_engine`` are used by name for fixture injection, so
# the import is load-bearing even though it reads as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_FN = "public.public_door_for_token(text)"
KIND = "r8_form"

REDIS_URL_ENV = "DOOR_R8_REDIS_URL"
REDIS_URL = os.environ.get(REDIS_URL_ENV, "").strip()
_REAL_REDIS = pytest.mark.skipif(
    not REDIS_URL,
    reason=f"{REDIS_URL_ENV} unset: this class needs a real Redis 7. The Postgres "
           "classes of this file still run.",
)


# ── Fixtures ────────────────────────────────────────────────────────────────


class _Handler:
    """Reads its own door row in the bound session, and records the org."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, str, int]] = []

    async def _answer(self, req: public_door.DoorRequest) -> JSONResponse:
        bound = (await req.db.execute(text(
            "SELECT current_setting('app.tenant_id', true)"))).scalar_one()
        own = (await req.db.execute(text(
            "SELECT count(*) FROM public_doors WHERE id = CAST(:i AS uuid)"),
            {"i": req.door.id})).scalar_one()
        self.seen.append((req.door.organization_id, bound, int(own)))
        resp = JSONResponse({"ok": True, "org": req.door.organization_id})
        resp.set_cookie("sid", "never-sent")
        return resp

    async def view(self, req: public_door.DoorRequest) -> JSONResponse:
        return await self._answer(req)

    async def submit(self, req: public_door.DoorRequest) -> JSONResponse:
        return await self._answer(req)


class _NullRedis:
    """A Redis for the Postgres classes. It counts in memory, like one
    process. The class with a real Redis replaces it."""

    def __init__(self) -> None:
        self.data: dict[str, int] = {}

    def pipeline(self, transaction: bool = False) -> Any:
        owner = self

        class _P:
            def __init__(self) -> None:
                self.ops: list[tuple[str, str]] = []

            def incr(self, k: str, amount: int = 1) -> Any:
                self.ops.append(("incr", k))
                return self

            def expireat(self, k: str, when: int) -> Any:
                self.ops.append(("end", k))
                return self

            async def execute(self) -> list[Any]:
                out: list[Any] = []
                for op, k in self.ops:
                    if op == "incr":
                        owner.data[k] = owner.data.get(k, 0) + 1
                        out.append(owner.data[k])
                    else:
                        out.append(True)
                return out

        return _P()


def _app_dsn(promoted) -> str:  # noqa: F811
    return promoted.app_url.render_as_string(hide_password=False)


@pytest.fixture(scope="module")
def doors(promoted):  # noqa: F811
    """The lookup goes to ``acb_app`` only, and the rehearsal role has a
    suite-private name, so it gets the same grant here, as the superuser."""
    with promoted.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))
    return promoted


@pytest.fixture
def world(doors, monkeypatch):
    handler = _Handler()
    monkeypatch.setitem(public_door._SURFACES, KIND, handler)
    monkeypatch.setattr(get_settings(), "public_door_orgs",
                        f"{doors.org_a},{doors.org_b}", raising=False)
    raw = _NullRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(raw))
    app = FastAPI()
    app.include_router(routes.router)
    return SimpleNamespace(p=doors, handler=handler, raw=raw, app=app)


async def _open(promoted, org: str, *, origins: tuple[str, ...] = ()) -> tuple[str, str]:  # noqa: F811
    """A door of *org*, made by the real writer as the app role."""
    from gateway.db import tenant_session

    async with tenant_session(org) as db:
        return await public_door.create_door(
            db, kind=KIND, ref_id=str(uuid.uuid4()), allowed_origins=origins,
            created_by="Admin@Door.test")


def _client(app: FastAPI, address: str = "198.51.100.20") -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://forms.test",
        headers={"X-Real-IP": address})


def _rows(admin_engine) -> int:
    with admin_engine.connect() as c:
        return int(c.execute(text("SELECT count(*) FROM public_doors")).scalar_one())


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is disarmed."""
    assert "tests/unit/test_public_door_r8.py" in r8_lists.must_run()


def test_the_migration_is_found_by_content() -> None:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "CREATE TABLE IF NOT EXISTS public_doors" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits


# ── The table under FORCE RLS ───────────────────────────────────────────────


@_DB_GATE
class TestTheTable:

    async def test_the_token_is_stored_as_its_hash_only(self, world) -> None:
        p = world.p
        async with tenant_engine_scope(_app_dsn(p)):
            door_id, token = await _open(p, p.org_a)
        with p.admin_engine.connect() as c:
            row = c.execute(text(
                "SELECT organization_id::text, token_hash, created_by, status "
                "FROM public_doors WHERE id = CAST(:i AS uuid)"), {"i": door_id}).one()
        assert row.organization_id == p.org_a
        assert row.token_hash == public_door.hash_token(token)
        assert token not in row.token_hash
        assert (row.created_by, row.status) == ("admin@door.test", "live")

    def test_org_b_cannot_read_a_door_of_org_a(self, world, app_engine) -> None:  # noqa: F811
        p = world.p
        token = public_door.mint_token()
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_a})
            c.execute(text(
                "INSERT INTO public_doors (organization_id, kind, ref_id, token_hash) "
                "VALUES (CAST(:o AS uuid), :k, CAST(:r AS uuid), :h)"),
                {"o": p.org_a, "k": KIND, "r": str(uuid.uuid4()),
                 "h": public_door.hash_token(token)})
        query = text("SELECT count(*) FROM public_doors WHERE token_hash = :h")
        for org, want in ((p.org_b, 0), (p.org_a, 1)):
            with app_engine.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
                assert c.execute(query, {"h": public_door.hash_token(token)}).scalar_one() == want

    def test_a_row_stamped_with_another_org_is_refused(self, world, app_engine) -> None:  # noqa: F811
        p = world.p
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_b})
            with pytest.raises(DBAPIError):
                c.execute(text(
                    "INSERT INTO public_doors (organization_id, kind, ref_id, token_hash) "
                    "VALUES (CAST(:o AS uuid), :k, CAST(:r AS uuid), :h)"),
                    {"o": p.org_a, "k": KIND, "r": str(uuid.uuid4()),
                     "h": public_door.hash_token(public_door.mint_token())})

    def test_the_lookup_reads_across_tenants_as_the_app_role(self, world, app_engine) -> None:  # noqa: F811
        p = world.p
        token = public_door.mint_token()
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_b})
            c.execute(text(
                "INSERT INTO public_doors (organization_id, kind, ref_id, token_hash, "
                "allowed_origins) VALUES (CAST(:o AS uuid), :k, CAST(:r AS uuid), :h, "
                "ARRAY['https://b.example'])"),
                {"o": p.org_b, "k": KIND, "r": str(uuid.uuid4()),
                 "h": public_door.hash_token(token)})
        sql = text(f"SELECT organization_id::text, kind, allowed_origins, status "
                   f"FROM {_FN.removesuffix('(text)')}(:h)")
        for bind in (None, p.org_a):
            with app_engine.begin() as c:
                if bind:
                    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": bind})
                rows = c.execute(sql, {"h": public_door.hash_token(token)}).all()
            assert [tuple(r) for r in rows] == [(p.org_b, KIND, ["https://b.example"], "live")]
            with app_engine.begin() as c:
                for bad in ("", "abc", public_door.hash_token(public_door.mint_token()),
                            public_door.hash_token(token).upper()):
                    assert c.execute(sql, {"h": bad}).all() == [], bad

    def test_the_lookup_gives_no_row_for_a_closed_door(self, world, app_engine) -> None:  # noqa: F811
        """The function itself keeps a closed door out, as the app role,
        bound or not. The door code is not the only guard."""
        p = world.p
        token = public_door.mint_token()
        h = public_door.hash_token(token)
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_a})
            c.execute(text(
                "INSERT INTO public_doors (organization_id, kind, ref_id, token_hash, "
                "status, closed_at) VALUES (CAST(:o AS uuid), :k, CAST(:r AS uuid), :h, "
                "'closed', now())"),
                {"o": p.org_a, "k": KIND, "r": str(uuid.uuid4()), "h": h})
        sql = text(f"SELECT door_id FROM {_FN.removesuffix('(text)')}(:h)")
        for bind in (None, p.org_a, p.org_b):
            with app_engine.begin() as c:
                if bind:
                    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": bind})
                assert c.execute(sql, {"h": h}).all() == [], bind
        # The row is there: only the status keeps it out of the lookup.
        with p.admin_engine.connect() as c:
            assert c.execute(text("SELECT count(*) FROM public_doors WHERE token_hash = :h"),
                             {"h": h}).scalar_one() == 1


# ── The door, end to end ────────────────────────────────────────────────────


@_DB_GATE
class TestTheDoor:

    async def test_a_valid_token_reaches_one_org(self, world) -> None:
        p = world.p
        async with tenant_engine_scope(_app_dsn(p)):
            _, token = await _open(p, p.org_a)
            async with _client(world.app) as http:
                res = await http.post(f"/f/{token}/submit", content=b"{}")
                view = await http.get(f"/f/{token}")
        assert res.status_code == 200, res.text
        assert res.json() == {"ok": True, "org": p.org_a}
        assert view.status_code == 200
        for r in (res, view):
            assert "set-cookie" not in r.headers
            assert r.headers["cache-control"] == "no-store"
        # The handler ran bound to org A, and saw its own row under FORCE RLS.
        assert world.handler.seen == [(p.org_a, p.org_a, 1)] * 2

    async def test_a_forged_token_is_404_and_writes_nothing(self, world) -> None:
        p = world.p
        before = _rows(p.admin_engine)
        async with tenant_engine_scope(_app_dsn(p)), _client(world.app) as http:
            answers = [await http.post(f"/f/{t}/submit", content=b"{}")
                       for t in (public_door.mint_token(), "A" * 43, "short")]
        for r in answers:
            assert (r.status_code, r.content) == (404, b'{"error":"not_found"}')
        assert _rows(p.admin_engine) == before
        assert world.raw.data == {}, "a forged token counts nothing"
        assert world.handler.seen == []

    async def test_a_token_of_org_a_never_reaches_org_b(self, world, monkeypatch) -> None:
        """Only org B is on the flag. The door of A gives the flat 404, and
        the handler never runs bound to B with a door of A."""
        p = world.p
        monkeypatch.setattr(get_settings(), "public_door_orgs", p.org_b)
        async with tenant_engine_scope(_app_dsn(p)):
            _, token_a = await _open(p, p.org_a)
            _, token_b = await _open(p, p.org_b)
            async with _client(world.app) as http:
                res_a = await http.post(f"/f/{token_a}/submit", content=b"{}")
                res_b = await http.post(f"/f/{token_b}/submit", content=b"{}")
        assert (res_a.status_code, res_a.content) == (404, b'{"error":"not_found"}')
        assert res_b.status_code == 200 and res_b.json()["org"] == p.org_b
        assert world.handler.seen == [(p.org_b, p.org_b, 1)]
        assert not any(k.startswith(f"cc:{p.org_a}:") for k in world.raw.data)

    async def test_a_closed_door_is_404_at_once(self, world) -> None:
        p = world.p
        async with tenant_engine_scope(_app_dsn(p)):
            door_id, token = await _open(p, p.org_a)
            async with _client(world.app) as http:
                assert (await http.get(f"/f/{token}")).status_code == 200
                with p.admin_engine.begin() as c:
                    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                              {"o": p.org_a})
                    c.execute(text(
                        "UPDATE public_doors SET status = 'closed', closed_at = now() "
                        "WHERE id = CAST(:i AS uuid)"), {"i": door_id})
                res = await http.get(f"/f/{token}")
                post = await http.post(f"/f/{token}/submit", content=b"{}")
        # CRM-FORMS S3: a page read gets the static 404 page, a post the JSON.
        assert (res.status_code, res.content) == (404, public_door.NOT_FOUND_PAGE)
        assert (post.status_code, post.content) == (404, b'{"error":"not_found"}')

    async def test_an_origin_off_the_list_is_403(self, world) -> None:
        p = world.p
        async with tenant_engine_scope(_app_dsn(p)):
            _, token = await _open(p, p.org_a, origins=("https://shop.example",))
            async with _client(world.app) as http:
                bad = await http.post(f"/f/{token}/submit", content=b"{}",
                                      headers={"Origin": "https://evil.example"})
                good = await http.post(f"/f/{token}/submit", content=b"{}",
                                       headers={"Origin": "https://shop.example"})
        assert (bad.status_code, bad.json()) == (403, {"error": "origin"})
        assert good.status_code == 200


# ── Two processes, one count ────────────────────────────────────────────────


@_DB_GATE
@_REAL_REDIS
class TestTwoProcessesShareTheCount:

    async def test_the_11th_post_in_a_minute_is_refused_across_two_clients(
        self, world, monkeypatch,
    ) -> None:
        import redis.asyncio as aioredis

        p = world.p
        # Two clients with two pools: the counters of two gateway processes.
        one = aioredis.from_url(REDIS_URL, decode_responses=True)
        two = aioredis.from_url(REDIS_URL, decode_responses=True)
        clients = [TenantRedis(one), TenantRedis(two)]
        turn = {"n": 0}

        def next_client(**_: Any) -> TenantRedis:
            turn["n"] += 1
            return clients[turn["n"] % 2]

        monkeypatch.setattr(tenant_redis, "get_tenant_redis", next_client)
        hold_door_clock(monkeypatch)
        address = f"203.0.113.{uuid.uuid4().int % 200 + 1}"
        try:
            async with tenant_engine_scope(_app_dsn(p)):
                _, token = await _open(p, p.org_a)
                async with _client(world.app, address) as http:
                    codes = [(await http.post(f"/f/{token}/submit", content=b"{}")).status_code
                             for _ in range(11)]
                    last = await http.post(f"/f/{token}/submit", content=b"{}")
                async with _client(world.app, "203.0.113.250") as http:
                    other = await http.post(f"/f/{token}/submit", content=b"{}")
            assert turn["n"] >= 12, "both clients counted"
            assert codes[:10] == [200] * 10
            assert codes[10] == 429, codes
            assert last.status_code == 429 and last.json() == {"error": "rate_limited"}
            assert 1 <= int(last.headers["retry-after"]) <= 60
            assert other.status_code == 200, "another address keeps its own count"
            # The counters carry the tenant, and each has an end.
            with tenant_redis.organization_scope(p.org_a):
                keys = [k async for k in clients[0].scan_iter(
                    tenant_redis.match(door_limiter.NAMESPACE))]
                assert keys and all(k.startswith(f"cc:{p.org_a}:door-rl:") for k in keys)
                for k in keys:
                    assert address not in k
                    # The held clock is up to one minute ahead of Redis.
                    assert 0 < await one.ttl(k) <= 86_400 + 5 + 60
        finally:
            for c in (one, two):
                await c.aclose()

    async def test_two_limiter_clients_share_one_count(self) -> None:
        import redis.asyncio as aioredis

        one = aioredis.from_url(REDIS_URL, decode_responses=True)
        two = aioredis.from_url(REDIS_URL, decode_responses=True)
        org, door = str(uuid.uuid4()), str(uuid.uuid4())
        addr = door_limiter.address_hash(door, "192.0.2.44")
        windows = (door_limiter.Window("minute", 60, 10),)
        # 10 s into the next minute. A fixed time goes red when the calendar
        # passes it: Redis then drops each key at once (task 7291).
        at = (time.time() // 60 + 1) * 60 + 10
        try:
            # The first client takes all 10 posts. The second client has
            # counted nothing in its own process, so only the shared Redis
            # count can refuse its first post.
            first = [await door_limiter.take(
                org, door, "submit", addr, windows, client=TenantRedis(one),
                now=at) for _ in range(10)]
            assert [v.allowed for v in first] == [True] * 10
            second = await door_limiter.take(
                org, door, "submit", addr, windows, client=TenantRedis(two),
                now=at)
            assert second.allowed is False and second.retry_after == 50
            # The count is in Redis, and the second client reads it there.
            with tenant_redis.organization_scope(org):
                keys = [k async for k in TenantRedis(two).scan_iter(
                    tenant_redis.match(door_limiter.NAMESPACE))]
            assert len(keys) == 1, keys
            assert keys[0].startswith(f"cc:{org}:door-rl:")
            assert await two.get(keys[0]) == "11"
            assert await two.ttl(keys[0]) > 0, "the count has an end"
        finally:
            with tenant_redis.organization_scope(org):
                keys = [k async for k in TenantRedis(one).scan_iter(
                    tenant_redis.match(door_limiter.NAMESPACE))]
            if keys:
                await one.delete(*keys)
            for c in (one, two):
                await c.aclose()


@_REAL_REDIS
class TestTheCountWithNoOrganization:
    """WS-55 EA-7a: the limit on the OAuth routes of the edge, on a real Redis."""

    async def test_two_clients_share_one_count(self) -> None:
        import redis.asyncio as aioredis

        one = aioredis.from_url(REDIS_URL, decode_responses=True)
        two = aioredis.from_url(REDIS_URL, decode_responses=True)
        clients = [TenantRedis(one), TenantRedis(two)]
        # A door of its own, so no other run on this Redis shares the count.
        door = f"t-{uuid.uuid4()}"
        at = (time.time() // 60 + 1) * 60 + 10  # 10 s into the next minute
        parts = (
            door_limiter.Count("token", "source-hash", (
                door_limiter.Window("minute", 60, 4), door_limiter.Window("hour", 3_600, 100))),
            door_limiter.Count("token-site", "site-hash", (door_limiter.Window("minute", 60, 9),)),
        )
        try:
            got = []
            for n in range(8):
                client, other = clients[n % 2], clients[(n + 1) % 2]
                verdicts = await door_limiter.take_public(door, parts, client=client, now=at)
                if not all(v.allowed for v in verdicts):
                    await door_limiter.give_back_public(door, parts, client=other, at=at)
                got.append(verdicts)
            assert [v[0].allowed for v in got] == [True] * 4 + [False] * 4
            assert {v[0].retry_after for v in got[4:]} == {50}
            assert all(v[1].allowed for v in got), "the other part has room"
            keys = await _public_keys(clients[0], door)
            root = f"cc:{door_limiter.PUBLIC_SCOPE}:door-rl:{door}:"
            assert len(keys) == 3 and all(k.startswith(root) for k in keys)
            # The refused requests took no room in any window.
            assert [await two.get(k) for k in keys] == ["4"] * 3
            assert all([await one.ttl(k) > 0 for k in keys]), "each count has an end"
        finally:
            await _drop(one, clients[0], door)
            for c in (one, two):
                await c.aclose()

    async def test_500_requests_at_once_ask_redis_a_few_times(self, monkeypatch) -> None:
        """The pool holds four connections and refuses a fifth one, so the
        count never needs more."""
        import asyncio

        import redis.asyncio as aioredis
        from agent_edge import oauth_limit

        raw = aioredis.from_url(REDIS_URL, decode_responses=True, max_connections=4)
        client = TenantRedis(raw)
        door = f"t-{uuid.uuid4()}"
        asked = {"n": 0}

        def get_client(**_: Any) -> TenantRedis:
            asked["n"] += 1
            return client

        monkeypatch.setattr(tenant_redis, "get_tenant_redis", get_client)
        monkeypatch.setattr(get_settings(), "agent_oauth_limit_enabled", True)
        monkeypatch.setattr(oauth_limit, "DOOR_ID", door)
        monkeypatch.setattr(oauth_limit, "SOURCE_WINDOWS", (door_limiter.Window("minute", 60, 10),))
        monkeypatch.setattr(oauth_limit, "COUNT_TIMEOUT_S", 60.0)
        monkeypatch.setattr(oauth_limit, "_refused", {})
        monkeypatch.setattr(oauth_limit, "_last_line", {})
        monkeypatch.setattr(oauth_limit, "_slots", asyncio.Semaphore(oauth_limit.REDIS_AT_ONCE))
        give_backs: set[Any] = set()
        monkeypatch.setattr(oauth_limit, "_give_backs", give_backs)
        hold_door_clock(monkeypatch)

        async def ask() -> int:
            request: Any = SimpleNamespace(client=SimpleNamespace(host="2001:db8:9:9::1"))
            got = await oauth_limit.refusal(request, oauth_limit.TOKEN)
            if got is None:
                return 200
            assert 1 <= int(got.headers["retry-after"]) <= 60
            return got.status_code

        try:
            codes = await asyncio.gather(*(ask() for _ in range(500)))
            assert (codes.count(200), codes.count(429)) == (10, 490)
            assert oauth_limit._last_line == {}, "no count had a fault"
            while give_backs:
                await asyncio.gather(*give_backs)
            # Two for each request that passed, and two for each of the at most
            # four requests that ran when the window was full.
            assert asked["n"] <= 2 * 10 + 2 * 4
            before = asked["n"]
            assert await ask() == 429
            assert asked["n"] == before, "the memo answers a refused source"
            keys = await _public_keys(client, door)
            assert len(keys) == 3, "the /64, the /48 and all sources"
            assert [await raw.get(k) for k in keys] == ["10"] * 3
            assert not any("2001:db8" in k for k in keys)
        finally:
            await _drop(raw, client, door)
            await raw.aclose()

    @pytest.mark.parametrize("name", ["mcp", "machine", "link"])
    async def test_a_live_token_leaves_no_count_at_the_edge(self, monkeypatch, name) -> None:
        """WS-MCP EA-7b to EA-7d: a live token leaves each window of a real Redis, a
        refused one stays, and the count has an end."""
        import asyncio

        import redis.asyncio as aioredis
        from agent_edge import door_count, oauth_limit

        raw = aioredis.from_url(REDIS_URL, decode_responses=True)
        client = TenantRedis(raw)
        door = f"t-{uuid.uuid4()}"
        monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: client)
        monkeypatch.setattr(get_settings(), "agent_door_limit_enabled", True)
        monkeypatch.setattr(door_count, "DOOR_ID", door)
        monkeypatch.setattr(door_count, "SOURCE_WINDOWS", (
            door_limiter.Window("minute", 60, 3), door_limiter.Window("hour", 3_600, 100)))
        monkeypatch.setattr(door_count, "COUNT_TIMEOUT_S", 60.0)
        monkeypatch.setattr(door_count, "GIVE_BACK_TIMEOUT_S", 60.0)
        monkeypatch.setattr(door_count, "_live", {})
        monkeypatch.setattr(door_count, "_give_backs", set())
        # The doors of EA-7c and EA-7d have a minute and no hour.
        own = None if name == "mcp" else (door_limiter.Window("minute", 60, 3),)
        monkeypatch.setattr(door_count, f"_{name}", door_count._Door(
            name, asyncio.Semaphore(4), source=own,
            live={} if name == "link" else None))
        size = 3 if name == "mcp" else 2  # its windows, and the one of all sources
        enter = getattr(door_count, f"enter_{name}")
        monkeypatch.setattr(oauth_limit, "_last_line", {})
        hold_door_clock(monkeypatch)
        request: Any = SimpleNamespace(client=SimpleNamespace(host="203.0.113.77"))

        async def settle() -> None:
            while door_count._give_backs:
                await asyncio.gather(*door_count._give_backs)
                await asyncio.sleep(0)

        try:
            for n in range(6):  # twice the limit, and each token is a new one
                entry = await enter(request, f"live-{n}")
                assert entry.wait == 0
                entry.passed()
                await settle()
            keys = await _public_keys(client, door)
            assert len(keys) == size
            assert [await raw.get(k) for k in keys] == ["0"] * size
            waits = []
            for n in range(4):
                entry = await enter(request, f"bad-{n}")
                waits.append(entry.wait)
                if not entry.wait:
                    entry.failed(status=401, outage=False)
            await settle()
            assert waits == [0, 0, 0, 60]
            assert [await raw.get(k) for k in keys] == ["3"] * size
            assert all([await raw.ttl(k) > 0 for k in keys]), "each count has an end"
            assert (await enter(request, "live-0")).wait == 0
            assert oauth_limit._last_line == {}, "no count had a fault"
        finally:
            await _drop(raw, client, door)
            await raw.aclose()


async def _public_keys(client: TenantRedis, door: str) -> list[str]:
    with tenant_redis.organization_scope(door_limiter.PUBLIC_SCOPE):
        return [k async for k in client.scan_iter(
            tenant_redis.match(door_limiter.NAMESPACE, door))]


async def _drop(raw: Any, client: TenantRedis, door: str) -> None:
    """Delete the keys of the door of one test, and no other key."""
    keys = await _public_keys(client, door)
    if keys:
        await raw.delete(*keys)
