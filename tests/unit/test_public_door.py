"""STU-O1 (task 1506, CRM-FORMS S1): the one public door, hermetic.

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", "The
door" and done-when 1 to 3, and ``project-docs/specs/ai_studio_rows/O1.md``.

It runs the real routes of ``gateway/routes/public_door.py`` on a small app.
The token lookup, the tenant session and the raw Redis client are fakes. The
counters go through the REAL ``TenantRedis`` wrapper. The R8 half, on a real
database and a real Redis, is ``tests/unit/test_public_door_r8.py``.

What it pins:

* A valid token reaches one org, and the handler runs in that org.
* Every failure is the same flat 404: an unknown token, a forged token, a bad
  shape, a closed row, an org off ``PUBLIC_DOOR_ORGS``, a token of another org,
  a kind with no handler and a handler that fails. The body, the status and
  the headers are the same bytes, and nothing counts in Redis. A post gets
  the JSON body. A page read gets one static HTML page (CRM-FORMS S3).
* An Origin that is not on the list gives 403 ``{"error":"origin"}``.
* A body over 16 KiB gives 413 ``{"error":"too_large"}``, before the lookup.
* The door reads no cookie and sets none, and each answer is ``no-store``.
* The 11th post in a minute from one address gives 429 with ``Retry-After``.
* The table keeps only the SHA-256 of a token.
* CRM-FORMS S13a (B7): the kind ``mail_optout`` skips ``PUBLIC_DOOR_ORGS``,
  so it works while the list is empty or does not hold the org. Every other
  kind keeps the flat 404. A rotate and a close never touch a standing door.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import door_limiter, get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from gateway import public_door
from gateway.routes import public_door as routes

_ROOT = Path(__file__).resolve().parents[2]

ORG_A = str(uuid.uuid4())
ORG_B = str(uuid.uuid4())
KIND = "test_form"
NOW = 1_800_000_030.0  # 30 s into a minute, so a minute window has 30 s left

#: The flat 404 of each action: status, body, content type, cache, cookie.
FLAT_404 = {
    "submit": (404, b'{"error":"not_found"}', "application/json", "no-store", None),
    "view": (404, public_door.NOT_FOUND_PAGE, "text/html; charset=utf-8", "no-store", None),
}


# ── Fakes ───────────────────────────────────────────────────────────────────


class _Pipe:
    def __init__(self, owner: _FakeRedis) -> None:
        self.owner, self.ops = owner, []

    def incr(self, key: str, amount: int = 1) -> _Pipe:
        self.ops.append(("incr", key, amount))
        return self

    def expireat(self, key: str, when: int) -> _Pipe:
        self.ops.append(("expireat", key, when))
        return self

    async def execute(self) -> list[Any]:
        if self.owner.down:
            raise ConnectionError("redis is down")
        out: list[Any] = []
        for op, key, value in self.ops:
            if op == "incr":
                self.owner.data[key] = int(self.owner.data.get(key, 0)) + value
                out.append(self.owner.data[key])
            else:
                self.owner.ends[key] = value
                out.append(True)
        return out


class _FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, int] = {}
        self.ends: dict[str, int] = {}
        self.down = False

    def pipeline(self, transaction: bool = False) -> _Pipe:
        assert transaction, "each count is one MULTI block"
        return _Pipe(self)


class _Handler:
    """A surface handler that records each request."""

    def __init__(self, *, fail: bool = False, cookie: bool = False) -> None:
        self.seen: list[public_door.DoorRequest] = []
        self.fail, self.cookie = fail, cookie

    def _answer(self, req: public_door.DoorRequest) -> JSONResponse:
        self.seen.append(req)
        if self.fail:
            raise RuntimeError("boom")
        resp = JSONResponse({"ok": True, "org": req.door.organization_id,
                             "action": req.action})
        if self.cookie:
            resp.set_cookie("sid", "abc")
            resp.headers.append("Set-Cookie", "other=1")
        return resp

    async def view(self, req: public_door.DoorRequest) -> JSONResponse:
        return self._answer(req)

    async def submit(self, req: public_door.DoorRequest) -> JSONResponse:
        return self._answer(req)


def _row(org: str, *, kind: str = KIND, origins: tuple[str, ...] = (),
         status: str = "live") -> SimpleNamespace:
    return SimpleNamespace(door_id=str(uuid.uuid4()), organization_id=org, kind=kind,
                           ref_id=str(uuid.uuid4()), allowed_origins=list(origins),
                           status=status)


@pytest.fixture
def world(monkeypatch):
    rows: dict[str, SimpleNamespace] = {}
    lookups: list[str] = []
    sessions: list[str] = []
    raw = _FakeRedis()

    async def door_for_token(token_hash: str) -> list[Any]:
        lookups.append(token_hash)
        row = rows.get(token_hash)
        return [row] if row is not None else []

    @asynccontextmanager
    async def tenant_session(org: str):
        sessions.append(org)
        yield SimpleNamespace(org=org)

    monkeypatch.setattr(public_door, "_door_for_token", door_for_token)
    monkeypatch.setattr(public_door, "tenant_session", tenant_session)
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(raw))
    monkeypatch.setattr(door_limiter.time, "time", lambda: NOW)
    monkeypatch.setattr(get_settings(), "public_door_orgs", ORG_A, raising=False)
    handler = _Handler()
    monkeypatch.setitem(public_door._SURFACES, KIND, handler)

    def add(org: str, **kw: Any) -> str:
        token = public_door.mint_token()
        rows[public_door.hash_token(token)] = _row(org, **kw)
        return token

    app = FastAPI()
    app.include_router(routes.router)
    return SimpleNamespace(
        client=TestClient(app, client=("127.0.0.1", 50000)), app=app, rows=rows, lookups=lookups, sessions=sessions,
        raw=raw, handler=handler, add=add)


def _submit(world, token: str, body: bytes = b"{}", **headers: str):
    return world.client.post(f"/f/{token}/submit", content=body, headers=headers)


# ── A valid token reaches one org ───────────────────────────────────────────


def test_a_valid_token_reaches_its_org(world) -> None:
    token = world.add(ORG_A)
    for res, action in ((world.client.get(f"/f/{token}?tag=stall"), "view"),
                        (_submit(world, token, b'{"a":1}'), "submit")):
        assert res.status_code == 200, res.text
        assert res.json() == {"ok": True, "org": ORG_A, "action": action}
    assert world.sessions == [ORG_A, ORG_A]
    view, post = world.handler.seen
    assert view.query == {"tag": "stall"} and view.body == b""
    assert post.body == b'{"a":1}'
    assert post.door.organization_id == ORG_A
    # Only the hash of the token went to the lookup.
    assert world.lookups == [public_door.hash_token(token)] * 2
    assert token not in world.lookups


# ── The flat 404 ────────────────────────────────────────────────────────────


def _failures(world) -> dict[str, str]:
    """A token for each failure kind. Each must give the flat 404."""
    closed = world.add(ORG_A, status="closed")
    other_org = world.add(ORG_B)
    no_handler = world.add(ORG_A, kind="no_such_kind")
    return {
        "unknown": public_door.mint_token(),
        "forged": "A" * 43,
        "short": "abc",
        "long": "x" * 200,
        "bad_chars": "%2E%2E" + "a" * 37,
        "closed": closed,
        "other_org_off_the_flag": other_org,
        "no_handler": no_handler,
    }


@pytest.mark.parametrize("action", ["view", "submit"])
def test_every_failure_is_the_same_flat_404(world, action: str) -> None:
    answers = {}
    for name, token in _failures(world).items():
        res = (world.client.get(f"/f/{token}") if action == "view"
               else _submit(world, token))
        answers[name] = (res.status_code, res.content,
                         res.headers.get("content-type"), res.headers.get("cache-control"),
                         res.headers.get("set-cookie"))
    first = next(iter(answers.values()))
    assert first == FLAT_404[action]
    assert all(a == first for a in answers.values()), answers
    assert world.handler.seen == [], "no failure reaches a handler"
    assert world.sessions == [], "no failure opens a tenant session"
    assert world.raw.data == {}, "no failure counts in Redis"


def test_an_empty_flag_is_the_flat_404_for_every_kind_but_the_optout(world, monkeypatch) -> None:
    """While no org has a door, each failure kind gets the same bytes, and no
    request reaches a handler or counts. CRM-FORMS S13a (B7): the lookup runs
    now, because only the row names its kind, and the kind ``mail_optout``
    must pass."""
    tokens = [world.add(ORG_A), public_door.mint_token(), "abc"]
    for raw in ("", " , "):
        monkeypatch.setattr(get_settings(), "public_door_orgs", raw)
        views = {(r.status_code, r.content, r.headers.get("cache-control"))
                 for r in (world.client.get(f"/f/{t}") for t in tokens)}
        posts = {(r.status_code, r.content, r.headers.get("cache-control"))
                 for r in (_submit(world, t) for t in tokens)}
        assert views == {(404, public_door.NOT_FOUND_PAGE, "no-store")}
        assert posts == {(404, b'{"error":"not_found"}', "no-store")}
    assert world.raw.data == {} and world.handler.seen == []


@pytest.mark.parametrize("flag", ["", " , ", "ORG_B_ONLY"])
def test_the_optout_kind_skips_the_door_flag(world, monkeypatch, flag: str) -> None:
    """CRM-FORMS S13a, B7. A link in a sent mail works when the door is off
    for the org. A form door of the same org in the same state stays the flat
    404. Mutation: drop ``mail_optout`` from ``FLAG_EXEMPT_KINDS``. This test
    fails."""
    optout = _Handler()
    monkeypatch.setitem(public_door._SURFACES, "mail_optout", optout)
    monkeypatch.setattr(get_settings(), "public_door_orgs",
                        ORG_B if flag == "ORG_B_ONLY" else flag)
    link = world.add(ORG_A, kind="mail_optout")
    form = world.add(ORG_A)
    for res, action in ((world.client.get(f"/f/{link}?u=x"), "view"),
                        (_submit(world, link, b"u=x"), "submit")):
        assert res.status_code == 200, res.text
        assert res.json() == {"ok": True, "org": ORG_A, "action": action}
        assert res.headers["cache-control"] == "no-store"
    view, post = optout.seen
    assert view.path == f"/f/{link}" and post.path == f"/f/{link}/submit"
    assert view.query == {"u": "x"}
    assert world.client.get(f"/f/{form}").status_code == 404
    assert _submit(world, form).status_code == 404
    assert world.handler.seen == []


def test_the_optout_kind_keeps_the_limit_and_the_origin_rule(world, monkeypatch) -> None:
    """The exemption skips the flag only. The Origin rule and the rate limit
    still apply."""
    monkeypatch.setitem(public_door._SURFACES, "mail_optout", _Handler())
    monkeypatch.setattr(get_settings(), "public_door_orgs", "")
    link = world.add(ORG_A, kind="mail_optout", origins=("https://shop.example",))
    assert _submit(world, link, Origin="https://evil.example").status_code == 403
    codes = [_submit(world, link).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


def test_the_exempt_and_standing_kinds_are_the_optout_only() -> None:
    """A new exempt kind skips the owner's flag of the door. It joins this
    list in a reviewed PR."""
    assert frozenset({"mail_optout"}) == public_door.FLAG_EXEMPT_KINDS
    assert frozenset({"mail_optout"}) == public_door.STANDING_KINDS
    for sql in (public_door._ROTATE_SQL, public_door._CLOSE_SQL, public_door._ORIGINS_SQL):
        for kind in public_door.STANDING_KINDS:
            assert f"kind <> '{kind}'" in sql


def test_a_bad_shape_still_runs_one_lookup_of_a_hash_no_row_holds(world) -> None:
    world.client.get("/f/abc")
    assert len(world.lookups) == 1
    assert re.fullmatch(r"[0-9a-f]{64}", world.lookups[0])
    assert world.lookups[0] != public_door.hash_token("abc")


def test_the_flag_off_is_the_flat_404_and_on_opens_the_org(world, monkeypatch) -> None:
    token = world.add(ORG_B)
    assert world.client.get(f"/f/{token}").status_code == 404
    monkeypatch.setattr(get_settings(), "public_door_orgs", f"{ORG_A}, {ORG_B}")
    res = world.client.get(f"/f/{token}")
    assert res.status_code == 200 and res.json()["org"] == ORG_B
    monkeypatch.setattr(get_settings(), "public_door_orgs", "")
    assert world.client.get(f"/f/{token}").status_code == 404


def test_a_handler_that_fails_is_the_flat_404(world, monkeypatch) -> None:
    monkeypatch.setitem(public_door._SURFACES, KIND, _Handler(fail=True))
    token = world.add(ORG_A)
    res = _submit(world, token)
    assert (res.status_code, res.content) == (404, b'{"error":"not_found"}')
    page = world.client.get(f"/f/{token}")
    assert (page.status_code, page.content) == (404, public_door.NOT_FOUND_PAGE)


def test_the_404_page_names_nothing_and_runs_nothing(world) -> None:
    """CRM-FORMS S3 "Plain pages": one static page, no org, no form, no
    product name, no script. A frame may show it."""
    res = world.client.get(f"/f/{public_door.mint_token()}")
    assert res.status_code == 404
    assert b"This page is not available" in res.content
    assert b"<script" not in res.content.lower()
    csp = res.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "frame-ancestors" not in csp
    for word in (b"Metorite", b"Aroh", b"form"):
        assert word.lower() not in res.content.lower(), word


def test_the_handler_runs_with_the_org_of_the_row_bound(world, monkeypatch) -> None:
    """S3: the door binds the org of the token row for the handler, so a CRM
    helper that reads ``current_tenant()`` sees it. The bind ends with the
    request."""
    from acb_common.db import current_tenant

    seen: list[str | None] = []

    class _Bound(_Handler):
        def _answer(self, req: public_door.DoorRequest) -> JSONResponse:
            seen.append(current_tenant())
            return JSONResponse({"ok": True})

    monkeypatch.setitem(public_door._SURFACES, KIND, _Bound())
    assert _submit(world, world.add(ORG_A)).status_code == 200
    assert seen == [ORG_A]
    assert current_tenant() is None


_REAL_DOOR_FOR_TOKEN = public_door._door_for_token


def test_a_database_fault_in_the_lookup_is_the_flat_404(world, monkeypatch) -> None:
    """The real unbound read meets a fault. The answer has the bytes of every
    other failure, and the log names the class of the fault only."""
    from sqlalchemy.exc import OperationalError

    secret = "SELECT secret_hash FROM public_doors"
    closed: list[bool] = []

    class _Session:
        async def execute(self, *_a: Any, **_k: Any) -> Any:
            raise OperationalError(secret, {}, Exception("server closed the connection"))

        async def close(self) -> None:
            closed.append(True)

    async def get_db() -> _Session:
        return _Session()

    logged: list[tuple[str, dict[str, Any]]] = []

    class _Log:
        def warning(self, event: str, **kw: Any) -> None:
            logged.append((event, kw))

    monkeypatch.setattr(public_door, "_door_for_token", _REAL_DOOR_FOR_TOKEN)
    monkeypatch.setattr(public_door, "get_db", get_db)
    monkeypatch.setattr(public_door, "_log", _Log())
    token = public_door.mint_token()
    want = world.client.get(f"/f/{public_door.mint_token()}")
    for res, action in ((world.client.get(f"/f/{token}"), "view"), (_submit(world, token), "submit")):
        assert (res.status_code, res.content, res.headers.get("content-type"),
                res.headers.get("cache-control"), res.headers.get("set-cookie")) == FLAT_404[action]
    assert world.client.get(f"/f/{token}").content == want.content
    assert closed and all(closed), "the session closes after the fault"
    faults = [kw for event, kw in logged if event == "public_door.lookup_failed"]
    assert faults and all(kw == {"error_class": "OperationalError"} for kw in faults)
    assert secret not in repr(logged) and token not in repr(logged)
    assert world.handler.seen == [] and world.sessions == [] and world.raw.data == {}


def test_door_allowed_reads_the_list(monkeypatch) -> None:
    for raw, org, want in (("", ORG_A, False), ("*", ORG_A, True),
                           (ORG_A, ORG_A, True), (ORG_A, ORG_B, False),
                           (f" {ORG_A.upper()} ,x", ORG_A, True), ("*", "", False)):
        monkeypatch.setattr(get_settings(), "public_door_orgs", raw, raising=False)
        assert public_door.door_allowed(org) is want, (raw, org)


def test_a_second_handler_of_a_kind_is_refused(world) -> None:
    with pytest.raises(ValueError, match="already has a handler"):
        public_door.register_surface(KIND, _Handler())
    with pytest.raises(ValueError, match="bad door kind"):
        public_door.register_surface("Bad-Kind", _Handler())


# ── The Origin ──────────────────────────────────────────────────────────────


def test_an_origin_off_the_list_is_403(world) -> None:
    token = world.add(ORG_A, origins=("https://shop.example", "https://www.shop.example:8443"))
    res = _submit(world, token, origin="https://evil.example")
    assert (res.status_code, res.json()) == (403, {"error": "origin"})
    assert res.headers["cache-control"] == "no-store"
    assert world.handler.seen == []
    for ok in ("https://shop.example", "https://SHOP.example/", "https://www.shop.example:8443"):
        assert _submit(world, token, origin=ok).status_code == 200, ok
    assert _submit(world, token).status_code == 200, "no Origin header passes"


def test_the_own_host_origin_passes_with_a_list(world) -> None:
    """An iframe post carries the Origin of the forms host, not of the parent."""
    token = world.add(ORG_A, origins=("https://shop.example",))
    for own in ("https://testserver", "http://testserver"):
        assert _submit(world, token, origin=own).status_code == 200, own


def test_the_public_api_origin_passes_with_a_list(world, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "public_api_base_url",
                        "https://api.example.test/", raising=False)
    token = world.add(ORG_A, origins=("https://shop.example",))
    assert _submit(world, token, origin="https://api.example.test").status_code == 200
    assert _submit(world, token, origin="https://other.example.test").status_code == 403


def test_a_parent_origin_on_the_list_passes_and_null_is_403(world) -> None:
    token = world.add(ORG_A, origins=("https://shop.example",))
    assert _submit(world, token, origin="https://shop.example").status_code == 200
    res = _submit(world, token, origin="null")
    assert (res.status_code, res.json()) == (403, {"error": "origin"})
    assert _submit(world, token, origin="https://evil.example").status_code == 403


def test_a_door_with_no_list_takes_any_origin(world) -> None:
    assert _submit(world, world.add(ORG_A), origin="https://any.example").status_code == 200


# ── The size cap ────────────────────────────────────────────────────────────


def test_a_body_over_16_kib_is_413_before_the_lookup(world) -> None:
    token = world.add(ORG_A)
    res = _submit(world, token, b"x" * (public_door.BODY_MAX_BYTES + 1))
    assert (res.status_code, res.json()) == (413, {"error": "too_large"})
    assert res.headers["cache-control"] == "no-store"
    assert world.lookups == [] and world.handler.seen == []
    res = _submit(world, token, b"x" * public_door.BODY_MAX_BYTES)
    assert res.status_code == 200
    assert len(world.handler.seen[0].body) == public_door.BODY_MAX_BYTES


def test_a_large_body_with_a_forged_token_is_413_too(world) -> None:
    res = _submit(world, public_door.mint_token(), b"x" * (20 * 1024))
    assert res.status_code == 413 and world.lookups == []


# ── No cookie ───────────────────────────────────────────────────────────────


def test_the_door_strips_each_set_cookie(world, monkeypatch) -> None:
    monkeypatch.setitem(public_door._SURFACES, KIND, _Handler(cookie=True))
    res = world.client.get(f"/f/{world.add(ORG_A)}")
    assert res.status_code == 200
    assert "set-cookie" not in res.headers
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["x-content-type-options"] == "nosniff"


def test_the_door_reads_no_cookie(world) -> None:
    token = world.add(ORG_A)
    world.client.cookies.set("session", "secret-value")
    res = world.client.get(f"/f/{token}", headers={"Cookie": "a=b"})
    assert res.status_code == 200
    req = world.handler.seen[0]
    fields = set(public_door.DoorRequest.__dataclass_fields__)
    # CRM-FORMS S13a adds ``path``: the URL path, never a header or a cookie.
    # CRM-M10-UX-5 adds two headers that say where a page loads. No cookie.
    assert fields == {"door", "action", "db", "body", "query", "origin", "address", "path",
                      "referer", "fetch_dest"}
    assert req.path == f"/f/{token}"
    assert "secret-value" not in repr(req)


def test_no_door_module_names_a_cookie() -> None:
    """The door and its routes never read ``request.cookies`` or a Cookie
    header, and never call ``set_cookie``."""
    for path in (_ROOT / "apps/services/gateway/gateway/public_door.py",
                 _ROOT / "apps/services/gateway/gateway/routes/public_door.py",
                 _ROOT / "packages/acb_common/acb_common/door_limiter.py"):
        code = path.read_text(encoding="utf-8")
        assert ".cookies" not in code, path
        assert "set_cookie" not in code, path
        assert re.search(r"headers\.get\(\s*[\"']cookie", code, re.I) is None, path


# ── The limit ───────────────────────────────────────────────────────────────


def test_the_11th_post_in_a_minute_from_one_address_is_429(world) -> None:
    token = world.add(ORG_A)
    for i in range(10):
        assert _submit(world, token).status_code == 200, i
    res = _submit(world, token)
    assert (res.status_code, res.json()) == (429, {"error": "rate_limited"})
    assert res.headers["retry-after"] == "30"
    assert res.headers["cache-control"] == "no-store"
    assert len(world.handler.seen) == 10
    # Another address is not refused, and the page reads count apart.
    assert _submit(world, token, **{"X-Real-IP": "203.0.113.9"}).status_code == 200
    assert world.client.get(f"/f/{token}").status_code == 200


def test_the_counters_carry_the_tenant_and_no_plain_address(world) -> None:
    token = world.add(ORG_A)
    _submit(world, token, **{"X-Real-IP": "198.51.100.7"})
    keys = list(world.raw.data)
    assert len(keys) == 2  # the minute and the day window
    for k in keys:
        assert k.startswith(f"cc:{ORG_A}:door-rl:")
        assert "198.51.100.7" not in k
    assert all(world.raw.ends[k] > NOW for k in keys), "each counter has an end"


def test_a_redis_fault_refuses_the_post(world) -> None:
    world.raw.down = True
    res = _submit(world, world.add(ORG_A))
    assert (res.status_code, res.json()) == (503, {"error": "unavailable"})
    assert world.handler.seen == []


async def test_the_limiter_names_the_wait_of_the_latest_full_window() -> None:
    raw = _FakeRedis()
    client = TenantRedis(raw)
    windows = (door_limiter.Window("minute", 60, 2), door_limiter.Window("day", 86_400, 3))
    addr = door_limiter.address_hash("d1", "192.0.2.1")
    got = [await door_limiter.take(ORG_A, "d1", "submit", addr, windows,
                                   client=client, now=NOW) for _ in range(3)]
    assert [v.allowed for v in got] == [True, True, False]
    assert got[2].retry_after == 30
    # The next minute: the minute window is new, the day window is full.
    v = await door_limiter.take(ORG_A, "d1", "submit", addr, windows,
                                client=client, now=NOW + 60)
    assert not v.allowed
    assert v.retry_after == int(86_400 - (NOW + 60) % 86_400)


def test_the_address_hash_is_keyed_by_the_door() -> None:
    a = door_limiter.address_hash("door-1", "192.0.2.1")
    assert re.fullmatch(r"[0-9a-f]{32}", a)
    assert a != door_limiter.address_hash("door-2", "192.0.2.1")
    assert a == door_limiter.address_hash("door-1", " 192.0.2.1 ")


def _req(real: str | None, peer: str | None) -> Any:
    headers = {"x-real-ip": real} if real is not None else {}
    return SimpleNamespace(headers=headers,
                           client=SimpleNamespace(host=peer) if peer else None)


def test_a_loopback_peer_may_name_the_client(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "public_door_trusted_proxies", "", raising=False)
    assert public_door.client_address(_req("203.0.113.5", "127.0.0.1")) == "203.0.113.5"
    assert public_door.client_address(_req("203.0.113.5", "127.8.9.10")) == "203.0.113.5"
    assert public_door.client_address(_req("2001:DB8::1", "::1")) == "2001:db8::1"
    assert public_door.client_address(_req("not-an-ip", "127.0.0.1")) == "127.0.0.1"
    assert public_door.client_address(_req(None, "10.0.0.2")) == "10.0.0.2"
    assert public_door.client_address(_req(None, None)) == "unknown"


def test_a_peer_that_is_not_a_proxy_counts_by_its_own_address(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "public_door_trusted_proxies", "", raising=False)
    assert public_door.client_address(_req("198.51.100.1", "203.0.113.77")) == "203.0.113.77"
    assert public_door.client_address(_req("198.51.100.1", "testclient")) == "testclient"
    monkeypatch.setattr(get_settings(), "public_door_trusted_proxies",
                        "10.0.0.0/8, 192.0.2.9, bad-entry")
    assert public_door.client_address(_req("198.51.100.1", "10.1.2.3")) == "198.51.100.1"
    assert public_door.client_address(_req("198.51.100.1", "192.0.2.9")) == "198.51.100.1"
    assert public_door.client_address(_req("198.51.100.1", "192.0.2.10")) == "192.0.2.10"


def test_the_door_counts_a_far_peer_by_its_peer_address(world) -> None:
    """A peer off loopback and off the proxy list sends X-Real-IP. The
    limiter counts the peer, not the header."""
    token = world.add(ORG_A)
    far = TestClient(world.app, client=("203.0.113.77", 40000))
    res = far.post(f"/f/{token}/submit", content=b"{}", headers={"X-Real-IP": "198.51.100.1"})
    assert res.status_code == 200
    door_id = next(iter(world.rows.values())).door_id
    peer = door_limiter.address_hash(door_id, "203.0.113.77")
    header = door_limiter.address_hash(door_id, "198.51.100.1")
    keys = list(world.raw.data)
    assert keys and all(k.endswith(peer) for k in keys)
    assert not any(k.endswith(header) for k in keys)


def test_an_ipv6_client_counts_by_its_64() -> None:
    norm = door_limiter.normalize_address
    assert norm("2001:db8:1:2:aaaa::1") == "2001:db8:1:2::/64"
    assert norm("2001:DB8:1:2:ffff:ffff:ffff:ffff") == "2001:db8:1:2::/64"
    assert norm("2001:db8:1:3::1") == "2001:db8:1:3::/64"
    a = door_limiter.address_hash("d", "2001:db8:1:2::1")
    assert a == door_limiter.address_hash("d", "2001:db8:1:2:dead:beef:0:9")
    assert a != door_limiter.address_hash("d", "2001:db8:1:3::1")


def test_an_ipv4_mapped_address_counts_as_ipv4() -> None:
    assert door_limiter.normalize_address("::ffff:192.0.2.1") == "192.0.2.1"
    assert (door_limiter.address_hash("d", "::ffff:192.0.2.1")
            == door_limiter.address_hash("d", "192.0.2.1"))
    assert door_limiter.normalize_address("testclient") == "testclient"


# ── The token is stored hashed ──────────────────────────────────────────────


async def test_create_door_keeps_only_the_hash_of_the_token() -> None:
    sent: list[dict[str, Any]] = []

    class _Db:
        async def execute(self, _sql: Any, params: dict[str, Any]) -> Any:
            sent.append(params)
            return SimpleNamespace(scalar_one=lambda: uuid.UUID(int=7))

    ref = str(uuid.uuid4())
    door_id, token = await public_door.create_door(
        _Db(), kind="crm_form", ref_id=ref, allowed_origins=["https://a.example"],
        created_by="Owner@Example.com")
    assert public_door.TOKEN_RE.match(token)
    assert door_id == str(uuid.UUID(int=7))
    [params] = sent
    assert params["hash"] == hashlib.sha256(token.encode()).hexdigest()
    assert token not in repr(params)
    assert params["by"] == "owner@example.com"
    assert "organization" not in " ".join(params), "the org is the bound tenant"
    with pytest.raises(ValueError):
        await public_door.create_door(_Db(), kind="Bad Kind", ref_id=ref)


def test_the_migration_keeps_a_hash_and_forces_rls() -> None:
    [migration] = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
                   if "CREATE TABLE IF NOT EXISTS public_doors" in p.read_text(encoding="utf-8")]
    sql = migration.read_text(encoding="utf-8")
    assert "ALTER TABLE public_doors FORCE  ROW LEVEL SECURITY" in sql
    assert "WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid)" in sql
    assert "CHECK (token_hash ~ '^[0-9a-f]{64}$')" in sql
    assert "ON public_doors (token_hash)" in sql
    assert re.search(r"^\s+token\s", sql, re.M) is None, "no column holds a plain token"
    assert "AND d.status = 'live'" in sql
    assert "REVOKE ALL ON FUNCTION public.public_door_for_token(text) FROM PUBLIC" in sql


def test_the_routes_are_the_three_public_templates() -> None:
    """The page, the post, and the embed script of CRM-FORMS S6 (task 4939)."""
    import gateway.main as main

    from tests.unit._routes import served_routes

    assert {"/f/{token}", "/f/{token}/submit", "/f/embed.js"} == routes.PUBLIC_ROUTES
    assert routes.PUBLIC_ROUTES <= main.PUBLIC_ROUTES
    served = {(m, r.path) for r in served_routes(main.app.routes)
              if getattr(r, "path", "") in routes.PUBLIC_ROUTES for m in r.methods}
    assert served == {("GET", "/f/{token}"), ("POST", "/f/{token}/submit"),
                      ("GET", "/f/embed.js"), ("HEAD", "/f/embed.js")}
    paths = [getattr(r, "path", "") for r in served_routes(main.app.routes)]
    assert paths.index("/f/embed.js") < paths.index("/f/{token}")


# ── CRM-FORMS S13a: a page for a person, and the standing door ──────────────


def _optout_world(world, monkeypatch) -> str:
    from gateway import mail_optout

    monkeypatch.setitem(public_door._SURFACES, "mail_optout", mail_optout.SURFACE)
    monkeypatch.setattr(get_settings(), "public_door_orgs", "")
    token = world.add(ORG_A, kind="mail_optout", origins=("https://shop.example",))
    world.rows[public_door.hash_token(token)].ref_id = ORG_A  # a standing door: ref = org
    return token


def _is_page(res, status: int, text: str) -> None:
    assert res.status_code == status, res.text
    assert res.headers["content-type"].startswith("text/html")
    assert res.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in res.headers["content-security-policy"]
    assert text in res.text and "{" not in res.text and "set-cookie" not in res.headers


def test_the_optout_refusals_are_pages_with_a_next_step(world, monkeypatch) -> None:
    """A person opens the link from a mail. A 403, a 429, a 503 and a fault
    of the handler each show a plain page with the same status, never JSON.
    Mutation: drop ``error_page`` from ``OptoutSurface``. This test fails."""
    from gateway import mail_optout

    token = _optout_world(world, monkeypatch)
    u = "A" * 43
    _is_page(_submit(world, token, origin="https://evil.example"), 403, mail_optout.ERROR_TEXT)
    # The fake tenant session has no execute, so the handler fails (a fault).
    _is_page(world.client.post(f"/f/{token}/submit?u={u}"), 404, mail_optout.ERROR_TEXT)
    for _ in range(9):
        world.client.post(f"/f/{token}/submit?u={u}")
    busy = world.client.post(f"/f/{token}/submit?u={u}")
    _is_page(busy, 429, mail_optout.BUSY_TEXT)
    assert int(busy.headers["retry-after"]) > 0
    world.raw.down = True
    _is_page(world.client.post(f"/f/{token}/submit?u={u}"), 503, mail_optout.ERROR_TEXT)
    _is_page(world.client.get(f"/f/{token}?u={u}"), 503, mail_optout.ERROR_TEXT)


def test_a_kind_with_no_error_page_keeps_its_json_bytes(world, monkeypatch) -> None:
    """The page of the opt-out kind changes no byte of another kind."""
    token = world.add(ORG_A, origins=("https://shop.example",))
    res = _submit(world, token, origin="https://evil.example")
    assert (res.status_code, res.content) == (403, b'{"error":"origin"}')
    monkeypatch.setitem(public_door._SURFACES, KIND, _Handler(fail=True))
    res = _submit(world, world.add(ORG_A))
    assert (res.status_code, res.content) == (404, b'{"error":"not_found"}')
    page = world.client.get(f"/f/{world.add(ORG_A)}")
    assert (page.status_code, page.content) == (404, public_door.NOT_FOUND_PAGE)
    world.raw.down = True
    res = _submit(world, world.add(ORG_A))
    assert (res.status_code, res.content) == (503, b'{"error":"unavailable"}')


@pytest.mark.parametrize("u", [None, "", "abc", "A" * 42, "A" * 44, "A" * 42 + "!"])
def test_a_cut_or_missing_u_shows_the_incomplete_page(world, monkeypatch, u) -> None:
    """P1 of the review: the door never says "done" when it did nothing. A
    bad shape needs no database, so the fake session is never used."""
    from gateway import mail_optout

    token = _optout_world(world, monkeypatch)
    q = "" if u is None else f"?u={u}"
    _is_page(world.client.get(f"/f/{token}{q}"), 200, mail_optout.INCOMPLETE_TEXT)
    post = world.client.post(f"/f/{token}/submit{q}", content=b"x=1")
    _is_page(post, 200, mail_optout.INCOMPLETE_TEXT)
    assert mail_optout.DONE_TEXT not in post.text


async def test_create_door_refuses_a_standing_kind() -> None:
    class _Db:
        async def execute(self, *_a: Any, **_k: Any) -> Any:
            raise AssertionError("no insert for a standing kind")

    with pytest.raises(ValueError, match="standing"):
        await public_door.create_door(_Db(), kind="mail_optout", ref_id=str(uuid.uuid4()))
