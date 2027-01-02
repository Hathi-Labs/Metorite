"""WS-20 WA-C4a — a number whose token Meta refuses, on a real database (R8).

Spec: ``project-docs/specs/whatsapp_message_manager.md`` §12.4.2. Task 664.

This suite runs the REAL routes, the REAL sweep and the REAL send function
against the phase-4 catalog of ``test_h3_rls_promotion_rehearsal``, as its
NOSUPERUSER NOBYPASSRLS role ``acb_app_h3rls``. It skips nothing when a
database is set. The fake Meta sits at the httpx transport, so the REAL driver
and the REAL classifier run. No test here reaches Meta or a real person.

The key store is the REAL one with a test key. Each encrypt gives a new
ciphertext, and the race guard depends on that. A store that returns plain
text could not prove it.

R7 fences named here:

* ``wa-reauth-mark``: the mark commits while the send rolls back, on that row
  only, and the next call sends nothing to Meta.
* ``wa-reauth-tenant``: a 190 of org A changes no row of org B, and a session
  of org B cannot mark a row of org A.
* ``wa-reauth-race``: a late failure of an old token marks nothing, also with
  the two UPDATEs at the same time on two connections.
* ``wa-reauth-member``: a member connects again in place. The row id, the
  chats and the messages stay. Another member cannot take the row.
* ``wa-reauth-company``: an admin connects again in place. A ban stays.
* ``wa-reauth-media``, ``wa-reauth-voice``, ``wa-reauth-broadcast`` and
  ``wa-reauth-history``: each path stops, and it ends nothing.
* ``wa-reauth-dark``: with the flag empty, each path acts as before.
* ``wa-reauth-logs``: no line, answer or column holds a token, a ciphertext or
  the text of Meta.
* ``wa-reauth-bell`` (WA-C4b): one row for the owner of a member number, one
  for each holder of ``integrations:manage`` of a company number, and none for
  another member, an admin of a member number, another org or an org off the flag.
* ``wa-reauth-screens`` (WA-C4b): the Numbers list and the Connections row say
  that the number needs a new sign-in, and a retired number wins.
* ``wa-reauth-422``: a body that a token route refuses never comes back, over
  HTTP and through the real router.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_reauth_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import base64
import json
import traceback
import types
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.whatsapp", reason="gateway not installed")

import httpx
import structlog
from acb_common import get_settings
from fastapi import HTTPException
from sqlalchemy import text
from whatsapp_ingestion.providers.factory import RETIRED_PROVIDERS

from tests.unit import test_wa_handover_r8 as handover
from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` and ``app_engine`` are fixtures used by name, so the import is
# load-bearing even though ruff reads it as unused.
from tests.unit.test_action_broker_execute_tenant_r8 import broker_on_promoted  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_wa_media_fetch import _Clock, _Store

pytestmark = _DB_GATE

_OLD, _NEW, _BAD = "EAAG-wac4-OLD-token", "EAAG-wac4-NEW-token", "EAAG-wac4-BAD-token"
#: The text that Meta sends with an error. It must never leave the driver.
_META_TEXT = "Error validating access token: METATEXT session has expired"
_MEMBER, _OTHER = "meena@wac4-r8.test", "mallory@wac4-r8.test"
_FNS = ("public.wa_account_for_phone_number_id(text)",
        "public.wa_org_accounts_for_waba_id(text)")
_MEDIA_HOST = "lookaside.fbsbx.com"
_PNG = b"\x89PNG\r\n\x1a\n" + b"wac4" * 40


# ── The fake Meta ───────────────────────────────────────────────────────────


def _refusal(subcode: int | None = 463, code: int = 190, status: int = 400) -> httpx.Response:
    error: dict[str, Any] = {"message": _META_TEXT, "type": "OAuthException", "code": code}
    if subcode is not None:
        error["error_subcode"] = subcode
    return httpx.Response(status, json={"error": error})


class _Meta:
    """Graph and the media host at the httpx transport."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.refused = {_OLD, _BAD}
        self.refusal: Any = _refusal
        self.lists: dict[str, list[str]] = {}
        self.before: Any = None
        self.exchange = _NEW

    def paths(self) -> list[str]:
        return [f"{r.method} {r.url.host}{r.url.path}" for r in self.requests]

    async def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host == _MEDIA_HOST:
            return httpx.Response(200, content=_PNG)
        assert request.url.host == "graph.facebook.com", f"unknown host {request.url.host}"
        if self.before is not None:
            await self.before()
        parts = request.url.path.strip("/").split("/")[1:]
        if parts == ["oauth", "access_token"]:
            return httpx.Response(200, json={"access_token": self.exchange})
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if token in self.refused:
            answer = self.refusal()
            if isinstance(answer, Exception):
                raise answer
            return answer
        if parts[-1] == "messages":
            return httpx.Response(200, json={"messages": [{"id": f"wamid.{uuid.uuid4().hex}"}]})
        if parts[-1] == "phone_numbers":
            return httpx.Response(200, json={"data": [
                {"id": n} for n in self.lists.get(parts[0], [])]})
        if parts[-1] == "smb_app_data":
            return httpx.Response(200, json={"request_id": "r1"})
        if parts[-1] == "subscribed_apps":
            return httpx.Response(200, json={"success": True})
        if "fields" in request.url.params:
            return httpx.Response(200, json={
                "id": parts[0], "display_phone_number": "+91 98765 00000",
                "verified_name": "Hathi Labs"})
        return httpx.Response(200, json={
            "url": f"https://{_MEDIA_HOST}/m?mid=7", "mime_type": "image/png"})


@pytest.fixture()
def meta(monkeypatch: pytest.MonkeyPatch) -> _Meta:
    fake = _Meta()
    real = httpx.AsyncClient

    def _client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        if kwargs.get("transport") is None:
            kwargs["transport"] = httpx.MockTransport(fake.handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _client)
    return fake


@pytest.fixture()
def keys(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The REAL Fernet store with a key of this test."""
    from acb_llm import key_store

    monkeypatch.setattr(get_settings(), "acb_master_key", "wac4-r8-master", raising=False)
    store = key_store.ProviderKeyStore()
    encrypt = store.encrypt

    def _seen(value: str) -> str:
        cipher = encrypt(value)
        _CIPHERS.append(cipher)
        return cipher

    monkeypatch.setattr(store, "encrypt", _seen)
    monkeypatch.setattr(f"{__name__}._CIPHERS", [])
    monkeypatch.setattr(key_store, "get_key_store", lambda: store)
    return store


# ── The world ───────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def granted(promoted):  # noqa: F811
    with promoted.admin_engine.begin() as c:
        for fn in _FNS:
            c.execute(text(f"GRANT EXECUTE ON FUNCTION {fn} TO {_APP_ROLE}"))
    return promoted


def _reauth(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "whatsapp_reauth_orgs", value, raising=False)


def _digits(n: int = 15) -> str:
    return "7" + str(uuid.uuid4().int)[: n - 1]


def _exec(p: Any, sql: str, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _one(p: Any, sql: str, **params: Any) -> Any:
    with p.admin_engine.connect() as c:
        return c.execute(text(sql), params).first()


class Number:
    """One stored number with one chat, seeded as the superuser."""

    def __init__(self, p: Any, keys: Any, org: str, *, kind: str = "member",
                 user: str = _MEMBER, token: str = _OLD, state: str = "live",
                 history: str | None = None) -> None:
        self.p, self.org, self.keys = p, org, keys
        self.pnid, self.waba = _digits(), _digits()
        self.cipher = self.encrypt(token)
        with p.admin_engine.begin() as c:
            self.id = str(c.execute(text(
                "INSERT INTO wa_accounts (owner_kind, user_id, phone_number, phone_number_id, "
                "waba_id, display_name, credentials_encrypted, provider, sync_status, "
                "organization_id, waba_verified_at, history_sync_state, updated_at) VALUES "
                "(:k, :u, '+91 98765 43210', :p, :w, 'Front desk', :c, 'cloud_api', :s, "
                "CAST(:o AS uuid), CASE WHEN :k = 'org' THEN now() END, :h, "
                "now() - interval '1 day') RETURNING id"),
                {"k": kind, "u": user if kind == "member" else None, "p": self.pnid,
                 "w": self.waba, "c": self.cipher, "s": state, "o": org,
                 "h": history}).scalar_one())
            self.phone = "91" + _digits(10)
            self.chat = str(c.execute(text(
                "INSERT INTO wa_chats (account_id, wa_chat_id, kind, service_window_expires_at, "
                "organization_id) VALUES (CAST(:a AS uuid), :w, 'dm', :e, CAST(:o AS uuid)) "
                "RETURNING id"),
                {"a": self.id, "w": self.phone, "o": org,
                 "e": datetime.now(UTC) + timedelta(hours=2)}).scalar_one())

    def encrypt(self, token: str) -> str:
        return self.keys.encrypt(json.dumps(
            {"access_token": token, "phone_number_id": self.pnid, "waba_id": self.waba}))

    def message(self, *, kind: str = "text", media: str | None = None) -> tuple[str, str | None]:
        """One inbound message, with a media row when *media* names its mime."""
        with self.p.admin_engine.begin() as c:
            mid = str(c.execute(text(
                "INSERT INTO wa_messages (account_id, chat_id, wa_message_id, direction, sender, "
                "kind, body_text, sent_at, organization_id) VALUES (CAST(:a AS uuid), "
                "CAST(:c AS uuid), :w, 'in', '{}'::jsonb, :k, '', now(), CAST(:o AS uuid)) "
                "RETURNING id"),
                {"a": self.id, "c": self.chat, "w": f"wamid.{uuid.uuid4().hex}", "k": kind,
                 "o": self.org}).scalar_one())
            if media is None:
                return mid, None
            return mid, str(c.execute(text(
                "INSERT INTO wa_media (message_id, wa_media_id, mime_type, transcription_status, "
                "created_at, organization_id) VALUES (CAST(:m AS uuid), :w, :t, 'pending', "
                "now() - interval '1 minute', CAST(:o AS uuid)) RETURNING id"),
                {"m": mid, "w": _digits(), "t": media, "o": self.org}).scalar_one())

    def row(self) -> Any:
        return _one(self.p, "SELECT id::text AS id, sync_status, sync_error, account_state, "
                    "credentials_encrypted AS cipher, waba_id, display_name, updated_at, "
                    "history_sync_state, history_sync_error, row_to_json(wa_accounts)::text "
                    "AS whole FROM wa_accounts WHERE id = CAST(:i AS uuid)", i=self.id)

    def state(self) -> tuple[str, str | None]:
        r = self.row()
        return r.sync_status, r.sync_error

    def counts(self) -> tuple[int, int]:
        return tuple(_one(self.p, "SELECT (SELECT count(*) FROM wa_chats WHERE account_id = "
                          "CAST(:i AS uuid)), (SELECT count(*) FROM wa_messages WHERE account_id "
                          "= CAST(:i AS uuid))", i=self.id))

    def mark(self) -> None:
        _exec(self.p, "UPDATE wa_accounts SET sync_status = 'reauth_needed', "
              "sync_error = 'token_refused' WHERE id = CAST(:i AS uuid)", i=self.id)


MARKED = ("reauth_needed", "token_refused")


@pytest.fixture()
def world(granted, monkeypatch, meta, keys):
    """Both flags on for the two orgs. ``w.number()`` seeds one number."""
    p = granted
    both = f"{p.org_a},{p.org_b}"
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", both, raising=False)
    monkeypatch.delenv("WHATSAPP_HISTORY_SYNC", raising=False)
    monkeypatch.delenv("WHATSAPP_GRAPH_VERSION", raising=False)
    _reauth(monkeypatch, both)
    _exec(p, "UPDATE wa_media SET fetch_state = 'failed', fetch_error = 'test_settled' "
          "WHERE fetch_state IS NULL AND storage_path IS NULL")
    # The bell shows a few rows only, so a mark of an earlier case would hide one.
    _exec(p, "UPDATE wa_accounts SET sync_status = 'live', sync_error = NULL "
          "WHERE sync_status = 'reauth_needed' "
          "AND organization_id IN (CAST(:a AS uuid), CAST(:b AS uuid))", a=p.org_a, b=p.org_b)

    def number(org: str | None = None, **kwargs: Any) -> Number:
        return Number(p, keys, org or p.org_a, **kwargs)

    return types.SimpleNamespace(p=p, meta=meta, keys=keys, number=number, org=p.org_a)


def _user(email: str, org: str, *perms: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, access=build_access(list(perms)),
                       organization_id=org)


async def _bound(p: Any, org: str, call: Any) -> Any:
    """*call* on the app role's engine, bound to *org* as the request is."""
    from gateway.db import bind_tenant, release_tenant

    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(org)
        try:
            return await asyncio.wait_for(call(), timeout=60)
        finally:
            release_tenant(token)


async def _member_send(n: Number, email: str = _MEMBER) -> Any:
    from gateway.routes.whatsapp.transport.send import SendRequest, send_message

    return await _bound(n.p, n.org, lambda: send_message(
        n.chat, SendRequest(text="hello"), user=_user(email, n.org)))


async def _company_send(n: Number) -> Any:
    from gateway.routes.whatsapp.org_send import send_from_org_number

    return await _bound(n.p, n.org, lambda: send_from_org_number(chat_id=n.chat, text="hello"))


async def _refused(awaitable: Any) -> HTTPException:
    with pytest.raises(HTTPException) as err:
        await awaitable
    return err.value


#: Each ciphertext that the key store gave in this test, by a seed or a route.
_CIPHERS: list[str] = []


def _clean(*texts: Any) -> None:
    """wa-reauth-logs: no secret and no text of Meta. The first 24 characters
    of a ciphertext count as the ciphertext."""
    blob = json.dumps([str(t) for t in texts])
    assert _CIPHERS, "the scan knows no stored value"
    for word in (_OLD, _NEW, _BAD, "METATEXT", "Error validating",
                 *{c[:24] for c in _CIPHERS}):
        assert word not in blob, f"{word[:12]} leaked"


def test_the_scan_finds_a_stored_ciphertext(keys):
    cipher = keys.encrypt("{}")
    with pytest.raises(AssertionError):
        _clean("fine", f"DETAIL: Failing row contains ({cipher[:60]}")
    _clean("fine")


def test_the_suite_runs_as_a_role_with_no_bypass(granted, app_engine):  # noqa: F811
    with app_engine.connect() as c:
        role = c.execute(text("SELECT current_user AS u, rolsuper, rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).first()
    assert (role.u, role.rolsuper, role.rolbypassrls) == (_APP_ROLE, False, False)


# ── wa-reauth-mark (case 1: A1, A3, A4, A13) ────────────────────────────────


@pytest.mark.parametrize("subcode", [463, 460, None])
async def test_the_mark_commits_while_the_member_send_rolls_back(world, subcode):
    from gateway.routes.whatsapp import reauth

    n, neighbour = world.number(), world.number()
    world.meta.refusal = lambda: _refusal(subcode)
    before = n.row()

    with structlog.testing.capture_logs() as events:
        err = await _refused(_member_send(n))

    assert (err.status_code, err.detail) == (409, reauth.WORDS_SEND)
    after = n.row()
    assert (after.sync_status, after.sync_error) == MARKED
    assert after.updated_at > before.updated_at
    assert after.cipher == before.cipher and n.counts() == (1, 0)
    assert neighbour.state() == ("live", None)
    lines = [e for e in events if e["event"] == "whatsapp.reauth.refused"]
    assert [{k: v for k, v in line.items() if k not in ("event", "log_level")}
            for line in lines] == [{
                "account_id": n.id, "meta_code": 190, "meta_subcode": subcode,
                "outcome": "marked"}]
    _clean(events, err.detail, after.sync_error)

    # The next send stops before Meta, and it moves nothing.
    calls = len(world.meta.requests)
    again = await _refused(_member_send(n))
    assert (again.status_code, again.detail) == (409, reauth.WORDS_SEND)
    assert len(world.meta.requests) == calls == 1
    assert n.row().updated_at == after.updated_at


@pytest.mark.parametrize("answer", [
    lambda: _refusal(None, code=10), lambda: _refusal(None, code=200),
    lambda: _refusal(None, code=4), lambda: _refusal(None, code=80007),
    lambda: _refusal(None, code=100), lambda: _refusal(None, code=131047),
    lambda: httpx.Response(401, text="no json"), lambda: httpx.Response(429, text="slow"),
    lambda: _refusal(463, status=500), lambda: httpx.ReadTimeout("slow"),
])
async def test_each_other_failure_marks_nothing_and_raises_as_before(world, answer):
    n = world.number()
    world.meta.refusal = answer
    with pytest.raises(httpx.HTTPError):
        await _member_send(n)
    assert n.state() == ("live", None)


async def test_a_second_mark_does_not_move_the_time(world):
    from gateway.routes.whatsapp import reauth

    n = world.number()
    ref = _ref(n)

    async def _twice() -> list[str]:
        first = await reauth.note_refusal(_exc190(), ref)
        n.first = n.row().updated_at
        return [first, await reauth.note_refusal(_exc190(), ref)]

    assert await _bound(world.p, world.org, _twice) == ["marked", "marked"]
    assert n.row().updated_at == n.first


# ── wa-reauth-tenant (case 2) ───────────────────────────────────────────────


def _ref(n: Number, *, org: str | None = None, cipher: str | None = None) -> Any:
    from whatsapp_ingestion.providers.base import AccountRef

    return AccountRef(account_id=n.id, organization_id=org or n.org,
                      ciphertext=cipher or n.cipher)


def _exc190() -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://graph.facebook.com/v21.0/1/messages")
    return httpx.HTTPStatusError("refused", request=request, response=_refusal())


async def test_a_refusal_of_org_a_touches_no_row_of_org_b(world):
    from gateway.routes.whatsapp import reauth

    a, b = world.number(), world.number(world.p.org_b)
    await _refused(_member_send(a))
    assert a.state() == MARKED and b.state() == ("live", None)

    # A session of org B holds the id and even the ciphertext of a row of org
    # A. RLS hides the row, so the mark matches nothing.
    c = world.number()
    out = await _bound(world.p, world.p.org_b, lambda: reauth.note_refusal(
        _exc190(), _ref(c, org=world.p.org_b)))
    assert out == "stale" and c.state() == ("live", None)


@pytest.mark.parametrize("ambient", [None, "org_b"])
async def test_the_mark_goes_to_the_org_of_the_row(world, ambient):
    """The sweep binds no request tenant. The mark never reads that one."""
    from gateway.routes.whatsapp import reauth

    n = world.number()
    if ambient:
        out = await _bound(world.p, world.p.org_b,
                           lambda: reauth.note_refusal(_exc190(), _ref(n)))
    else:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            out = await reauth.note_refusal(_exc190(), _ref(n))
    assert out == "marked" and n.state() == MARKED


@pytest.fixture()
def mark_down(world, monkeypatch):
    """The database refuses each write of a mark."""
    from gateway.routes.whatsapp import reauth

    def _down(*_args: Any) -> Any:
        raise RuntimeError("the pool is full")

    monkeypatch.setattr(reauth, "tenant_session", _down)
    return world


@pytest.fixture()
def open_at_mark(world, monkeypatch):
    """The open transactions of the app role at each mark. A caller that marks
    before its own session closes holds two connections."""
    from gateway.routes.whatsapp import reauth

    seen: list[int] = []
    real = reauth.tenant_session

    def _spy(org: str) -> Any:
        seen.append(_one(world.p, "SELECT count(*) AS n FROM pg_stat_activity WHERE "
                         "datname = current_database() AND usename = :r "
                         "AND state LIKE 'idle in transaction%'", r=_APP_ROLE).n)
        return real(org)

    monkeypatch.setattr(reauth, "tenant_session", _spy)
    return seen


# ── wa-reauth-race (case 3: A8) ─────────────────────────────────────────────


def _save_new_token(n: Number, token: str = _NEW) -> str:
    cipher = n.encrypt(token)
    _exec(n.p, "UPDATE wa_accounts SET credentials_encrypted = :c, sync_status = 'live', "
          "sync_error = NULL WHERE id = CAST(:i AS uuid)", c=cipher, i=n.id)
    return cipher


async def test_a_late_failure_of_an_old_token_marks_nothing(world):
    from gateway.routes.whatsapp import reauth

    n = world.number()
    saved: dict[str, str] = {}

    async def _swap() -> None:
        saved.setdefault("cipher", _save_new_token(n))

    world.meta.before = _swap
    err = await _refused(_member_send(n))

    assert (err.status_code, err.detail) == (409, reauth.WORDS_SEND_STALE)
    assert n.state() == ("live", None) and n.row().cipher == saved["cipher"]


async def test_the_same_token_saved_again_is_a_new_token(world):
    """The guard compares the ciphertext. The same text encrypts to a new one."""
    n = world.number()

    async def _swap() -> None:
        _save_new_token(n, _OLD)

    world.meta.before = _swap
    await _refused(_member_send(n))
    assert n.state() == ("live", None)


async def _until_a_row_waits(p: Any, task: asyncio.Task) -> None:
    for _ in range(400):
        with p.admin_engine.connect() as c:
            waits = c.execute(text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND wait_event_type = 'Lock' AND query LIKE 'UPDATE wa_accounts%'")).scalar_one()
        if waits:
            return
        assert not task.done(), "the UPDATE did not wait on the row lock"
        await asyncio.sleep(0.05)
    raise AssertionError("no UPDATE waited on the row lock")


async def test_the_mark_that_waits_on_a_new_token_marks_nothing(world):
    """The two UPDATEs at the same time. The save holds the row, the mark
    waits on it in Postgres, and the mark then matches no row."""
    from gateway.db import tenant_session
    from gateway.routes.whatsapp import reauth

    n = world.number()

    async def _go() -> str:
        async with tenant_session(n.org) as db:
            await db.execute(text(
                "UPDATE wa_accounts SET credentials_encrypted = :c WHERE id = CAST(:i AS uuid)"),
                {"c": n.encrypt(_NEW), "i": n.id})
            task = asyncio.create_task(reauth.note_refusal(_exc190(), _ref(n)))
            await _until_a_row_waits(n.p, task)
        return await task

    assert await _bound(world.p, world.org, _go) == "stale"
    assert n.state() == ("live", None)


async def test_a_new_token_that_waits_on_the_mark_clears_it(world):
    """The other order: the mark holds the row, and the company connect waits."""
    from gateway.db import tenant_session
    from gateway.routes.whatsapp import reauth

    n = world.number(kind="org")
    world.meta.lists[n.waba] = [n.pnid]

    async def _go() -> None:
        async with tenant_session(n.org) as db:
            await db.execute(text(reauth._MARK_SQL), {"id": n.id, "used": n.cipher})
            task = asyncio.create_task(_reconnect_call(n, _NEW))
            await _until_a_row_waits(n.p, task)
        await task

    await _bound(world.p, world.org, _go)
    assert n.state() == ("importing", None) and n.row().cipher != n.cipher


# ── wa-reauth-member (case 4: A9, A11, A12) ─────────────────────────────────


async def _connect_member(n: Number, *, route: str, email: str = _MEMBER,
                          token: str = _NEW, waba: str | None = None,
                          onboarding: str = "cloud") -> Any:
    from gateway.routes.whatsapp.transport.accounts import CreateAccountRequest, create_account
    from gateway.routes.whatsapp.transport.connect import EmbeddedSignupRequest, embedded_signup

    user = _user(email, n.org)
    if route == "manual":
        req = CreateAccountRequest(phone_number="+91 1", phone_number_id=n.pnid, waba_id=waba,
                                   display_name="Another name",
                                   credentials={"access_token": token})
        return await _bound(n.p, n.org, lambda: create_account(req, user=user))
    return await _bound(n.p, n.org, lambda: embedded_signup(EmbeddedSignupRequest(
        code="c", waba_id=n.waba, phone_number_id=n.pnid, onboarding=onboarding), user=user))


@pytest.fixture()
def embedded(world, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_ID", "1")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "wac4-app-secret")
    monkeypatch.setenv("WHATSAPP_HISTORY_SYNC", "1")
    return world


@pytest.mark.parametrize("marked", [True, False])
async def test_a_save_that_postgres_refuses_shows_no_ciphertext(world, marked):
    """A13. A NUL in the account id reaches the UPDATE of a marked number, and
    the INSERT of a new one. The answer has fixed words, and nothing moves."""
    n = world.number()
    n.mark()
    before = n.state()
    if not marked:
        n.pnid = _digits()
    with structlog.testing.capture_logs() as logs:
        err = await _refused(_connect_member(n, route="manual", waba="1\u0000"))
    assert (err.status_code, err.detail) == (
        500, "The number was not saved. Check the ids, then try again.")
    assert n.state() == before
    assert [x["event"] for x in logs if x["log_level"] == "error"] == [
        "whatsapp.account.save_failed"]
    _clean(err.detail, "".join(traceback.format_exception(err)), logs)


async def test_a_retired_number_that_is_marked_says_that_it_is_retired(world):
    """FO-70d wins over WA-C4a. A new token cannot bring a retired number back."""
    n = world.number()
    n.mark()
    _exec(world.p, "UPDATE wa_accounts SET provider = 'whatsmeow' WHERE id = CAST(:i AS uuid)",
          i=n.id)
    err = await _refused(_member_send(n))
    assert err.detail == RETIRED_PROVIDERS["whatsmeow"]
    assert not world.meta.requests


@pytest.mark.parametrize("flag_on", [True, False])
@pytest.mark.parametrize("route", ["manual", "embedded"])
async def test_a_member_connects_a_marked_number_again_in_place(
    embedded, monkeypatch, route, flag_on,
):
    """The chats stay, and no history sync starts. It works with the flag off
    too, so a flip back leaves no number stuck."""
    w = embedded
    n = w.number(history="complete")
    n.message()
    n.mark()
    w.meta.lists[n.waba] = [n.pnid]
    if not flag_on:
        _reauth(monkeypatch, "")
    before, counts = n.row(), n.counts()

    out = await _connect_member(n, route=route, onboarding="coexistence")

    after = n.row()
    assert (getattr(out, "id", None) or out.account_id) == n.id
    assert (after.sync_status, after.sync_error) == ("live", None)
    assert n.counts() == counts == (1, 1)
    assert (after.waba_id, after.display_name) == (n.waba, "Front desk")
    assert after.history_sync_state == "complete"
    assert after.cipher != before.cipher and after.updated_at > before.updated_at
    blob = json.loads(w.keys.decrypt(after.cipher))
    assert (blob["access_token"], blob["phone_number_id"], blob["waba_id"]) == (
        _NEW, n.pnid, n.waba)
    assert not [x for x in w.meta.paths() if "smb_app_data" in x]
    # Both answers say it, so the page never says that older chats are gone.
    assert out.reconnected is True
    if route == "embedded":
        assert out.history_sync is None
    # The number sends again.
    assert (await _member_send(n))["send_regime"] == "session"


@pytest.mark.parametrize("route", ["manual", "embedded"])
async def test_a_first_connect_is_no_reconnect(embedded, route):
    w = embedded
    n = w.number()
    _exec(w.p, "DELETE FROM wa_accounts WHERE id = CAST(:i AS uuid)", i=n.id)
    w.meta.lists[n.waba] = [n.pnid]
    out = await _connect_member(n, route=route, waba=n.waba)
    assert out.reconnected is False
    assert (getattr(out, "id", None) or out.account_id) != n.id


@pytest.mark.parametrize("route", ["manual", "embedded"])
async def test_a_number_that_is_not_marked_still_answers_409(embedded, route):
    n = embedded.number()
    embedded.meta.lists[n.waba] = [n.pnid]
    err = await _refused(_connect_member(n, route=route))
    assert (err.status_code, err.detail) == (409, "Number already connected")
    assert n.state() == ("live", None) and n.row().cipher == n.cipher


async def test_another_member_of_the_org_cannot_take_a_marked_number(world):
    """RLS does not separate two members of one org. The ``user_id`` match does."""
    n = world.number()
    n.mark()
    err = await _refused(_connect_member(n, route="manual", email=_OTHER))
    assert (err.status_code, err.detail) == (409, "Number already connected")
    assert n.state() == MARKED and n.row().cipher == n.cipher


@pytest.mark.parametrize("marked", [True, False])
@pytest.mark.parametrize("route", ["manual", "embedded", "verify", "company"])
async def test_the_check_of_a_new_token_never_marks_a_row(embedded, route, marked):
    """A11. The new token gets a 190. The words are fixed, and no row moves."""
    from gateway.routes.whatsapp import reauth
    from gateway.routes.whatsapp.transport.connect import VerifyRequest, verify_account

    w = embedded
    n = w.number(kind="org" if route == "company" else "member")
    if marked:
        n.mark()
    before = n.row()
    w.meta.exchange = _BAD
    with structlog.testing.capture_logs() as events:
        if route == "verify":
            out = await _bound(n.p, n.org, lambda: verify_account(
                VerifyRequest(phone_number_id=n.pnid, access_token=_BAD),
                user=_user(_MEMBER, n.org)))
            detail = out.error
        elif route == "company":
            detail = (await _refused(_reconnect(n, _BAD))).detail
        else:
            err = await _refused(_connect_member(n, route=route, token=_BAD))
            assert err.status_code == 400
            detail = err.detail
    assert detail == reauth.WORDS_NEW_TOKEN
    assert n.row().whole == before.whole
    _clean(events, detail)


async def test_with_the_flag_off_a_refused_new_token_answers_as_before(world, monkeypatch):
    _reauth(monkeypatch, "")
    err = await _refused(_connect_member(world.number(), route="manual", token=_BAD))
    assert (err.status_code, err.detail) == (400, f"{_META_TEXT} (Meta code 190)")


# ── wa-reauth-422 (A13) ─────────────────────────────────────────────────────


@pytest.mark.parametrize("body", [
    {"access_token": [_NEW]}, {"token": _NEW}, {"access_token": {"value": {"deep": _NEW}}},
    [_NEW], _NEW, {_NEW: "1"}, {"credentials": _NEW, "code": [_NEW]},
], ids=["list", "wrong-key", "nested", "list-body", "text-body", "as-key", "other-fields"])
@pytest.mark.parametrize("path", [
    "org/numbers/{id}/reconnect", "org/numbers", "accounts", "accounts/verify",
    "connect/embedded"])
async def test_a_body_that_a_token_route_refuses_never_comes_back(world, path, body):
    """Over HTTP, through the real router. FastAPI puts the refused input in
    its 422, and ``NoEchoRoute`` takes it out."""
    from acb_auth import get_current_user
    from fastapi import FastAPI
    from gateway.routes.whatsapp import router

    n = world.number(kind="org")
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: _user(
        "admin@wac4-r8.test", n.org, "integrations:manage", "feature:whatsapp")

    async def _post() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://gateway.test") as client:
            return await client.post(f"/whatsapp/{path.format(id=n.id)}", json=body)

    resp = await _bound(world.p, n.org, _post)
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] and all(
        set(e) == {"type", "loc", "msg"} for e in resp.json()["detail"])
    _clean(resp.text)
    assert world.meta.requests == [] and n.row().cipher == n.cipher


# ── wa-reauth-company (case 5: A10) ─────────────────────────────────────────


async def _reconnect_call(n: Number, token: str, *, org: str | None = None,
                          account: str | None = None) -> Any:
    from gateway.routes.whatsapp.org_numbers import OrgNumberReconnect, reconnect_org_number

    return await reconnect_org_number(
        account or n.id, OrgNumberReconnect(access_token=token),
        user=_user("admin@wac4-r8.test", org or n.org, "integrations:manage"))


async def _reconnect(n: Number, token: str, *, org: str | None = None,
                     account: str | None = None) -> Any:
    return await _bound(n.p, org or n.org,
                        lambda: _reconnect_call(n, token, org=org, account=account))


@pytest.mark.parametrize("flag_on", [True, False])
async def test_an_admin_connects_a_marked_company_number_again(world, monkeypatch, flag_on):
    n = world.number(kind="org")
    n.message()
    n.mark()
    _exec(world.p, "UPDATE wa_accounts SET account_state = 'disabled', account_state_at = now() "
          "WHERE id = CAST(:i AS uuid)", i=n.id)
    world.meta.lists[n.waba] = [n.pnid]
    if not flag_on:
        _reauth(monkeypatch, "")

    out = await _reconnect(n, _NEW)

    row = n.row()
    assert (out.account_id, out.waba_verified) == (n.id, True)
    assert (row.sync_status, row.sync_error, row.account_state) == ("importing", None, "disabled")
    assert n.counts() == (1, 1)
    assert json.loads(world.keys.decrypt(row.cipher))["access_token"] == _NEW
    assert _one(world.p, "SELECT organization_id::text AS o FROM "
                "public.wa_org_accounts_for_waba_id(:w)", w=n.waba).o == n.org
    _clean(out.model_dump_json())


async def test_the_first_connect_route_also_clears_the_mark(world):
    from gateway.routes.whatsapp.org_numbers import OrgNumberConnect, connect_org_number

    n = world.number(kind="org")
    n.mark()
    world.meta.lists[n.waba] = [n.pnid]
    out = await _bound(world.p, world.org, lambda: connect_org_number(
        OrgNumberConnect(phone_number_id=n.pnid, waba_id=n.waba, access_token=_NEW),
        user=_user("admin@wac4-r8.test", n.org, "integrations:manage")))
    assert out.account_id == n.id and n.state() == ("importing", None)


async def test_a_company_connect_keeps_a_state_that_is_no_mark(world):
    n = world.number(kind="org", state="live")
    world.meta.lists[n.waba] = [n.pnid]
    await _reconnect(n, _NEW)
    assert n.state() == ("live", None)


async def test_the_company_route_needs_the_right_the_flag_and_the_org(world, monkeypatch):
    from gateway.routes.whatsapp.core import router
    from gateway.routes.whatsapp.org_numbers import OrgNumberReconnect

    path = "/whatsapp/org/numbers/{account_id}/reconnect"
    route = next(r for r in router.routes if getattr(r, "path", "") == path)
    checks = [d.dependency for d in route.dependencies
              if "require_permission" in getattr(d.dependency, "__qualname__", "")]
    assert len(checks) == 1, "the route lost its right"
    denied = await _refused(checks[0](user=_user("m@wac4-r8.test", world.org, "feature:whatsapp")))
    assert denied.status_code == 403
    assert await checks[0](user=_user("a@wac4-r8.test", world.org, "integrations:manage"))
    # The body takes the token and no id. Another key is not read.
    assert set(OrgNumberReconnect.model_fields) == {"access_token"}
    assert OrgNumberReconnect.model_validate(
        {"access_token": "t", "waba_id": "1"}).model_dump() == {"access_token": "t"}

    n, member = world.number(kind="org"), world.number()
    for kwargs in ({"org": world.p.org_b}, {"account": str(uuid.uuid4())},
                   {"account": "not-a-uuid"}, {"account": member.id}):
        err = await _refused(_reconnect(n, _NEW, **kwargs))
        assert (err.status_code, err.detail) == (404, "Account not found"), kwargs
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", "", raising=False)
    assert (await _refused(_reconnect(n, _NEW))).status_code == 403
    assert world.meta.requests == [], "a refusal called Meta"
    assert n.row().cipher == n.cipher and member.row().cipher == member.cipher


async def test_a_refused_new_company_token_gives_fixed_words_with_the_flag_off(
    world, monkeypatch,
):
    from gateway.routes.whatsapp import reauth

    _reauth(monkeypatch, "")
    n = world.number(kind="org")
    n.mark()
    err = await _refused(_reconnect(n, _BAD))
    assert (err.status_code, err.detail) == (400, reauth.WORDS_NEW_TOKEN)
    assert n.state() == MARKED


async def test_a_company_row_that_went_away_gets_no_new_row(world):
    n = world.number(kind="org")
    n.mark()
    world.meta.lists[n.waba] = [n.pnid]

    async def _gone() -> None:
        _exec(world.p, "DELETE FROM wa_accounts WHERE id = CAST(:i AS uuid)", i=n.id)

    world.meta.before = _gone
    err = await _refused(_reconnect(n, _NEW))
    assert (err.status_code, err.detail) == (404, "Account not found")
    assert _one(world.p, "SELECT count(*) AS n FROM wa_accounts WHERE phone_number_id = :num",
                num=n.pnid).n == 0


# ── wa-reauth-media (case 6: A6) ────────────────────────────────────────────


async def _sweep(p: Any, org: str, store: Any) -> dict:
    from gateway.routes.whatsapp import org_media

    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        return await asyncio.wait_for(
            org_media.fetch_org(org, store=store, clock=_Clock(0.0)), timeout=60)


def _media(p: Any, media: str | None) -> Any:
    return tuple(_one(p, "SELECT fetch_state, fetch_error, fetch_tries FROM wa_media "
                      "WHERE id = CAST(:i AS uuid)", i=media))


async def test_the_sweep_holds_the_rows_and_fetches_them_after_a_new_token(world):
    store = _Store(types.SimpleNamespace(open=0))
    n = world.number(kind="org")
    healthy = world.number(kind="org", token=_NEW)
    rows = [n.message(kind="image", media="image/png")[1] for _ in range(3)]
    other = healthy.message(kind="image", media="image/png")[1]

    first = await _sweep(world.p, n.org, store)

    assert first == {"rows": 4, "held": 3, "stored": 1}
    assert [_media(world.p, r) for r in rows] == [(None, None, 0)] * 3
    assert _media(world.p, other)[0] == "stored" and n.state() == MARKED
    refused = [r for r in world.meta.requests if _OLD in r.headers["Authorization"]]
    assert len(refused) == 1, "the pass called Meta again for a refused number"

    calls = len(world.meta.requests)
    assert await _sweep(world.p, n.org, store) == {"rows": 0}
    assert len(world.meta.requests) == calls

    world.meta.lists[n.waba] = [n.pnid]
    await _reconnect(n, _NEW)
    assert await _sweep(world.p, n.org, store) == {"rows": 3, "stored": 3}
    assert [_media(world.p, r)[0] for r in rows] == ["stored"] * 3


async def test_a_number_marked_between_the_read_and_the_driver_adds_no_try(world):
    """The gate of the driver read answers, not the SQL of the sweep."""
    from gateway.routes.whatsapp import org_media

    n = world.number(kind="org")
    media = n.message(kind="image", media="image/png")[1]

    async def _go() -> str:
        rows = await org_media.open_rows(n.org)
        n.mark()
        return await org_media.fetch_row(
            n.org, rows[0], store=_Store(types.SimpleNamespace(open=0)), clock=_Clock(0.0),
            driver_for_=org_media.driver_for)

    assert await _bound(world.p, n.org, _go) == "held"
    assert _media(world.p, media) == (None, None, 0) and world.meta.requests == []


async def test_a_late_refusal_in_the_sweep_adds_no_try(world):
    """The token changed during the call. The next pass fetches the row."""
    n = world.number(kind="org")
    media = n.message(kind="image", media="image/png")[1]

    async def _swap() -> None:
        _save_new_token(n)

    world.meta.before = _swap
    store = _Store(types.SimpleNamespace(open=0))
    assert await _sweep(world.p, n.org, store) == {"rows": 1, "held": 1}
    assert _media(world.p, media) == (None, None, 0) and n.state() == ("live", None)
    world.meta.before = None
    assert await _sweep(world.p, n.org, store) == {"rows": 1, "stored": 1}


async def test_a_mark_that_fails_in_the_sweep_adds_no_try(mark_down):
    n = mark_down.number(kind="org")
    media = n.message(kind="image", media="image/png")[1]
    out = await _sweep(mark_down.p, n.org, _Store(types.SimpleNamespace(open=0)))
    assert out == {"rows": 1, "held": 1}
    assert _media(mark_down.p, media) == (None, None, 0) and n.state() == ("live", None)


async def test_with_the_flag_off_the_sweep_reads_a_marked_number(world, monkeypatch):
    _reauth(monkeypatch, "")
    n = world.number(kind="org", token=_NEW)
    media = n.message(kind="image", media="image/png")[1]
    n.mark()
    out = await _sweep(world.p, n.org, _Store(types.SimpleNamespace(open=0)))
    assert out == {"rows": 1, "stored": 1} and _media(world.p, media)[0] == "stored"


# ── The company send and the hand-over row (case 7: A3, A5) ─────────────────


async def test_a_company_send_answers_number_reauth_and_calls_no_driver_again(world):
    n = world.number(kind="org")
    with structlog.testing.capture_logs() as events:
        first = await _company_send(n)
    assert (first.sent, first.reason, first.recorded) == (False, "number_reauth", False)
    assert n.state() == MARKED and len(world.meta.requests) == 1
    second = await _company_send(n)
    assert (second.sent, second.reason) == (False, "number_reauth")
    assert len(world.meta.requests) == 1 and n.counts() == (1, 0)
    _clean(events)
    # The check of the number answers before the window and the driver.
    _exec(world.p, "UPDATE wa_chats SET service_window_expires_at = NULL "
          "WHERE id = CAST(:c AS uuid)", c=n.chat)
    assert (await _company_send(n)).reason == "number_reauth"


async def test_a_company_send_with_an_old_token_keeps_the_new_one(world):
    n = world.number(kind="org")

    async def _swap() -> None:
        _save_new_token(n)

    world.meta.before = _swap
    result = await _company_send(n)
    assert (result.sent, result.reason) == (False, "send_refused")
    assert n.state() == ("live", None) and len(world.meta.requests) == 1


async def test_a_send_whose_mark_fails_still_says_connect_again(mark_down):
    from gateway.routes.whatsapp import reauth

    company, member = mark_down.number(kind="org"), mark_down.number()
    assert (await _company_send(company)).reason == "number_reauth"
    err = await _refused(_member_send(member))
    assert (err.status_code, err.detail) == (409, reauth.WORDS_SEND)
    assert company.state() == member.state() == ("live", None)


async def test_a_hand_over_row_ends_failed_with_number_reauth(world):
    p = world.p
    handover._settle(p)
    h = handover.W(p, p.org_a)
    h.setting()
    cipher = world.keys.encrypt(json.dumps({"access_token": _OLD, "phone_number_id": h.pnid}))
    _exec(p, "UPDATE wa_accounts SET credentials_encrypted = :c WHERE id = CAST(:i AS uuid)",
          c=cipher, i=h.account)
    try:
        chat, _ = h.chat()
        row, _ = h.message(chat)
        await handover._consume(p, p.org_a)
        assert handover._ledger(p, row) == ("failed", "number_reauth")
        assert len(world.meta.requests) == 1
        # A second contact meets the check, not the driver. The task stays.
        chat2, _ = h.chat()
        row2, _ = h.message(chat2)
        await handover._consume(p, p.org_a)
        assert handover._ledger(p, row2) == ("failed", "number_reauth")
        await handover._consume(p, p.org_a)
        assert len(world.meta.requests) == 1, "something was sent again"
        assert len(handover._tasks(p, chat)) == len(handover._tasks(p, chat2)) == 1
    finally:
        _exec(p, "DELETE FROM org_settings WHERE key = :k", k=handover._KEY)


# ── wa-reauth-voice (A3, A7) ────────────────────────────────────────────────


def _voice(p: Any, media: str | None) -> str:
    return _one(p, "SELECT transcription_status AS s FROM wa_media WHERE id = CAST(:i AS uuid)",
                i=media).s


async def _voice_route(n: Number, message: str) -> Any:
    from gateway.routes.whatsapp.automation.transcription import transcribe_voice_note

    return await _bound(n.p, n.org, lambda: transcribe_voice_note(
        message, user=_user(_MEMBER, n.org)))


async def test_a_voice_note_by_request_stays_pending(world):
    from gateway.routes.whatsapp import reauth

    n = world.number()
    message, media = n.message(kind="voice", media="audio/ogg")
    for _ in range(2):
        err = await _refused(_voice_route(n, message))
        assert (err.status_code, err.detail) == (409, reauth.WORDS_CALL)
        assert _voice(world.p, media) == "pending" and n.state() == MARKED
        assert len(world.meta.requests) == 1


async def test_a_late_refusal_of_a_voice_note_asks_for_a_new_try(world):
    n = world.number()
    message, media = n.message(kind="voice", media="audio/ogg")

    async def _swap() -> None:
        _save_new_token(n)

    world.meta.before = _swap
    assert (await _refused(_voice_route(n, message))).status_code == 422
    assert _voice(world.p, media) == "pending" and n.state() == ("live", None)


async def test_a_voice_note_of_a_team_channel_stays_pending(world):
    from gateway.routes.whatsapp_channel.readback import InboxVoiceTranscriber

    n = world.number(kind="org")
    _exec(world.p, "UPDATE wa_chats SET kind = 'group' WHERE id = CAST(:c AS uuid)", c=n.chat)
    message, media = n.message(kind="voice", media="audio/ogg")
    scope = types.SimpleNamespace(organization_id=n.org, chat_id=n.chat)
    msg = types.SimpleNamespace(message_id=message, account_id=n.id)
    for _ in range(2):
        with structlog.testing.capture_logs() as events:
            assert await _bound(world.p, n.org, lambda: InboxVoiceTranscriber().transcribe(
                scope, msg)) is None
        assert _voice(world.p, media) == "pending" and n.state() == MARKED
        assert len(world.meta.requests) == 1
        _clean(events)


# ── wa-reauth-broadcast (A3) ────────────────────────────────────────────────


def _broadcast(n: Number, targets: int = 3) -> Any:
    from gateway.routes.whatsapp.automation.outbound import _wa_broadcast_handler

    payload = {"account_id": n.id, "text": "Monsoon delay",
               "targets": [{"wa_chat_id": n.phone, "chat_id": n.chat}] * targets}
    return _bound(n.p, n.org, lambda: _wa_broadcast_handler(
        types.SimpleNamespace(payload=payload)))


async def test_a_broadcast_stops_at_the_first_refusal(world, open_at_mark):
    n = world.number()
    from gateway.routes.whatsapp import reauth

    refused = {"ok": False, "error": reauth.WORDS_SEND, "sent": 0, "failed": 3, "total": 3}
    with structlog.testing.capture_logs() as events:
        assert await _broadcast(n) == refused
    assert n.state() == MARKED and len(world.meta.requests) == 1
    assert open_at_mark == [0], "the mark opened a second connection"
    assert await _broadcast(n) == refused and len(world.meta.requests) == 1
    _clean(events, refused)


async def test_a_broadcast_with_an_old_token_asks_for_a_new_one(world):
    from gateway.routes.whatsapp import reauth

    n = world.number()

    async def _swap() -> None:
        _save_new_token(n)

    world.meta.before = _swap
    out = await _broadcast(n)
    assert (out["ok"], out["error"]) == (False, reauth.WORDS_SEND_STALE)
    assert n.state() == ("live", None)


@pytest.mark.parametrize("marked", [True, False])
async def test_the_approval_row_of_a_refused_broadcast_ends_failed(
    world, broker_on_promoted, marked,  # noqa: F811
):
    """The REAL broker and the REAL queue. ``approve`` writes ``approved``
    first, and ``execute`` has no ``try``: a raise of the handler would leave
    the row ``approved`` for ever."""
    from acb_audit import log as audit
    from action_broker import broker
    from gateway.routes.whatsapp import reauth
    from gateway.routes.whatsapp.automation.outbound import (
        WA_BROADCAST,
        register_whatsapp_handlers,
    )

    n = world.number()
    if marked:
        n.mark()
    register_whatsapp_handlers()
    target = f"account:{n.id}"

    async def _go() -> tuple[str, dict]:
        proposal = broker.propose(
            f"user:{_MEMBER}", WA_BROADCAST, target,
            {"account_id": n.id, "text": "Monsoon delay",
             "targets": [{"wa_chat_id": n.phone, "chat_id": n.chat}] * 2},
            authority=broker.AuthorityTier.SUGGEST)
        action = broker.enqueue(proposal)
        assert action
        try:
            return action, await broker.approve(action, "boss@wac4-r8.test")
        finally:
            await audit.drain()

    try:
        failure: Exception | None = None
        try:
            _, out = await _bound(world.p, n.org, _go)
        except HTTPException as exc:
            failure = exc
        row = _one(world.p, "SELECT status, result::text AS result FROM pending_actions "
                   "WHERE target = :t", t=target)
        assert (row.status, failure) == ("failed", None)
        assert (out["ok"], out["status"], out["error"]) == (False, "failed", reauth.WORDS_SEND)
        assert json.loads(row.result)["result"]["failed"] == 2
        assert n.state() == MARKED and len(world.meta.requests) == (0 if marked else 1)
        audits = _one(world.p, "SELECT string_agg(a::text, ' ') AS found FROM audit_event a "
                      "WHERE target = :t", t=target).found
        assert audits
        _clean(out, row.result, audits)
    finally:
        _exec(world.p, "DELETE FROM audit_event WHERE target = :t", t=target)
        _exec(world.p, "DELETE FROM pending_actions WHERE target = :t", t=target)


async def test_a_broadcast_keeps_what_it_sent_before_the_refusal(world):
    n = world.number(token=_NEW)
    seen = {"n": 0}

    async def _second_fails() -> None:
        seen["n"] += 1
        if seen["n"] == 2:
            world.meta.refused.add(_NEW)

    world.meta.before = _second_fails
    assert await _broadcast(n) == {"sent": 1, "failed": 2, "total": 3}
    assert n.counts() == (1, 1) and n.state() == MARKED and len(world.meta.requests) == 2


# ── wa-reauth-history (A3, A13) ─────────────────────────────────────────────


async def _history(n: Number) -> Any:
    from gateway.routes.whatsapp.transport.connect import retry_history_sync

    return await _bound(n.p, n.org, lambda: retry_history_sync(n.id, user=_user(_MEMBER, n.org)))


async def test_a_history_retry_stores_fixed_words_and_then_stops(world, monkeypatch):
    from gateway.routes.whatsapp import reauth

    monkeypatch.setenv("WHATSAPP_HISTORY_SYNC", "1")
    n = world.number(history="failed")
    with structlog.testing.capture_logs() as events:
        out = await _history(n)
    assert (out.history_sync, out.history_sync_error) == ("failed", reauth.WORDS_CALL)
    row = n.row()
    assert (row.sync_status, row.sync_error) == MARKED
    assert (row.history_sync_state, row.history_sync_error) == ("failed", reauth.WORDS_CALL)
    assert len(world.meta.requests) == 1
    err = await _refused(_history(n))
    assert (err.status_code, err.detail) == (409, reauth.WORDS_CALL)
    assert len(world.meta.requests) == 1
    _clean(events, out.model_dump_json(), row.history_sync_error)


@pytest.mark.parametrize("route", ["manual", "embedded"])
async def test_a_new_token_ends_the_fixed_words_of_the_history(embedded, route):
    from gateway.routes.whatsapp import reauth

    w = embedded
    n, other, connect = (w.number(history="failed") for _ in range(3))
    assert (await _history(n)).history_sync_error == reauth.WORDS_CALL
    for row, words in ((other, "Meta said no (Meta code 131000)"),
                       (connect, reauth.WORDS_NEW_TOKEN)):
        _exec(w.p, "UPDATE wa_accounts SET history_sync_error = :e WHERE id = "
              "CAST(:i AS uuid)", e=words, i=row.id)
        row.mark()
    for row, left in ((n, None), (other, "Meta said no (Meta code 131000)"), (connect, None)):
        w.meta.lists[row.waba] = [row.pnid]
        await _connect_member(row, route=route)
        after = row.row()
        assert (after.sync_status, after.history_sync_state, after.history_sync_error) == (
            "live", "failed", left)


async def test_a_late_refusal_of_a_history_retry_stores_no_text(world, monkeypatch):
    monkeypatch.setenv("WHATSAPP_HISTORY_SYNC", "1")
    n = world.number(history="failed")

    async def _swap() -> None:
        _save_new_token(n)

    world.meta.before = _swap
    out = await _history(n)
    assert (out.history_sync, out.history_sync_error) == ("failed", None)
    assert n.row().history_sync_error is None and n.state() == ("live", None)


# ── wa-reauth-dark (case 9: A12) ────────────────────────────────────────────


@pytest.mark.parametrize("flag", ["", "another-org"])
async def test_with_the_flag_off_nothing_is_marked_or_held(
    world, monkeypatch, flag,
):
    _reauth(monkeypatch, flag and world.p.org_b)
    monkeypatch.setenv("WHATSAPP_HISTORY_SYNC", "1")
    from gateway.routes.whatsapp.automation.outbound import WORDS_NOBODY

    meta = world.meta
    n = world.number(history="failed")
    with pytest.raises(httpx.HTTPStatusError):  # the 500 of today
        await _member_send(n)
    out = await _broadcast(n)  # no words of a refused token, and 3 calls
    assert (out["ok"], out["sent"], out["failed"]) == (False, 0, 3)
    assert out["error"] == WORDS_NOBODY
    assert len(meta.requests) == 4, "each target calls Meta, as before"
    assert (await _history(n)).history_sync_error == f"{_META_TEXT} (Meta code 190)"
    message, note = n.message(kind="voice", media="audio/ogg")
    assert (await _refused(_voice_route(n, message))).status_code == 422
    assert _voice(world.p, note) == "pending"

    org = world.number(kind="org")
    assert (await _company_send(org)).reason == "send_refused"
    media = org.message(kind="image", media="image/png")[1]
    store = _Store(types.SimpleNamespace(open=0))
    assert await _sweep(world.p, org.org, store) == {"rows": 1, "fault": 1}
    assert _media(world.p, media) == (None, "http_error", 1)
    assert n.state() == org.state() == ("live", None)

    # A row that was marked before the flag went off sends as before.
    for marked in (world.number(token=_NEW), world.number(kind="org", token=_NEW)):
        marked.mark()
        calls = len(meta.requests)
        send = _member_send if marked.row().whole.count(_MEMBER) else _company_send
        await send(marked)
        assert len(meta.requests) == calls + 1 and marked.counts() == (1, 1)


# ── wa-reauth-bell and wa-reauth-screens (WA-C4b, task 6693) ────────────────

_MANAGE = "integrations:manage"


async def _bell(p: Any, org: str, email: str, *perms: str) -> tuple[dict[str, str], str]:
    """The bell rows of the source for one person, by the REAL provider run.
    Each person holds the app, so a gate never hides a wrong read."""
    from gateway.routes.shell import needs

    user = _user(email, org, "feature:whatsapp", *perms)
    run = await _bound(p, org, lambda: needs.run_providers(
        user, [needs.REGISTRY["whatsapp_numbers"]], budget_s=20.0, timeout_s=20.0,
        event="shell.needs"))
    answer = needs.needs_answer(run, needs.DEFAULT_LIMIT)
    return ({i["id"]: i for i in answer["items"]}, answer["sources"]["whatsapp_numbers"])


def _bell_id(n: Number) -> str:
    return f"whatsapp:reauth:{n.id}"


async def test_the_owner_of_a_member_number_sees_one_row_and_no_other_person(world):
    n, healthy = world.number(), world.number()
    n.mark()

    first, state = await _bell(world.p, world.org, _MEMBER)
    again, _ = await _bell(world.p, world.org, _MEMBER)

    assert state == "ok" and _bell_id(healthy) not in first
    assert first[_bell_id(n)] == again[_bell_id(n)], "a second read changed the row"
    row = first[_bell_id(n)]
    assert (row["title"], row["href"], row["kind"], row["app"], row["act"]) == (
        "Reconnect your WhatsApp number", "/whatsapp/numbers",
        "connection_attention", "integrations", None)
    assert row["detail"] == "Front desk: WhatsApp no longer accepts the sign-in."
    assert row["at"] == n.row().updated_at.isoformat()
    for email, perms in ((_OTHER, ()), ("admin@wac4-r8.test", (_MANAGE,)),
                         ("owner@wac4-r8.test", ("*",))):
        seen, state = await _bell(world.p, world.org, email, *perms)
        assert state == "ok" and _bell_id(n) not in seen, f"{email} sees a member's number"


async def test_a_company_number_goes_to_each_holder_of_the_right_and_to_no_other(world):
    n = world.number(kind="org")
    n.mark()
    for email in ("admin@wac4-r8.test", "second@wac4-r8.test"):
        seen, _ = await _bell(world.p, world.org, email, _MANAGE)
        row = seen[_bell_id(n)]
        assert (row["title"], row["href"]) == (
            "Reconnect the company WhatsApp number", "/integrations?view=connections")
    seen, state = await _bell(world.p, world.org, _MEMBER)
    assert state == "ok" and _bell_id(n) not in seen


async def test_another_org_never_sees_the_row(world):
    """The same addresses in org B, with each right there."""
    member, company = world.number(), world.number(kind="org")
    member.mark()
    company.mark()
    for email in (_MEMBER, "admin@wac4-r8.test"):
        seen, state = await _bell(world.p, world.p.org_b, email, _MANAGE)
        assert state == "ok" and not {_bell_id(member), _bell_id(company)} & set(seen)


@pytest.mark.parametrize("kind", ["member", "org"])
async def test_a_new_token_removes_the_row(world, kind):
    n = world.number(kind=kind)
    # The real mark, by a real refused send.
    if kind == "member":
        await _refused(_member_send(n))
    else:
        await _company_send(n)
    assert n.state() == MARKED
    who, perms = (_MEMBER, ()) if kind == "member" else ("admin@wac4-r8.test", (_MANAGE,))
    assert _bell_id(n) in (await _bell(world.p, world.org, who, *perms))[0]

    if kind == "member":
        from gateway.routes.whatsapp.transport.accounts import (
            CreateAccountRequest,
            create_account,
        )

        await _bound(world.p, world.org, lambda: create_account(
            CreateAccountRequest(phone_number="+91", phone_number_id=n.pnid, waba_id=n.waba,
                                 credentials={"access_token": _NEW}),
            user=_user(_MEMBER, world.org)))
    else:
        world.meta.lists[n.waba] = [n.pnid]
        await _reconnect(n, _NEW)
    seen, state = await _bell(world.p, world.org, who, *perms)
    assert state == "ok" and _bell_id(n) not in seen


async def test_a_retired_number_that_is_marked_gives_no_row(world):
    n = world.number()
    _exec(world.p, "UPDATE wa_accounts SET provider = 'whatsmeow' WHERE id = CAST(:i AS uuid)",
          i=n.id)
    n.mark()
    assert _bell_id(n) not in (await _bell(world.p, world.org, _MEMBER))[0]


async def test_with_the_flag_off_the_bell_reads_absent_and_opens_no_session(world, monkeypatch):
    from gateway.routes.whatsapp import reauth

    n = world.number()
    n.mark()
    _reauth(monkeypatch, world.p.org_b)
    opened: list[str] = []
    monkeypatch.setattr(reauth, "tenant_session", lambda org: opened.append(org))
    assert await _bell(world.p, world.org, _MEMBER, _MANAGE) == ({}, "absent")
    assert opened == []


async def _screens(n: Number, email: str) -> tuple[Any, Any]:
    """The number in ``GET /whatsapp/accounts`` and in the Connections list."""
    from gateway.db import tenant_session
    from gateway.routes import integrations_connections as ic
    from gateway.routes.whatsapp.transport.accounts import list_accounts

    user = _user(email, n.org, "*")

    async def _read() -> tuple[Any, Any]:
        accounts = {a.id: a for a in await list_accounts(user=user)}
        async with tenant_session(n.org) as db:
            rows = {str(r.id): r for r in (await db.execute(text(ic._WHATSAPP_SQL))).fetchall()}
        return accounts.get(n.id), ic._whatsapp_row(rows[n.id], user)

    return await _bound(n.p, n.org, _read)


@pytest.mark.parametrize("flag_on", [True, False])
async def test_the_screens_say_connect_again_with_the_flag_on_and_off(world, monkeypatch, flag_on):
    if not flag_on:
        _reauth(monkeypatch, "")
    marked, healthy, company = world.number(), world.number(), world.number(kind="org")
    marked.mark()
    company.mark()
    account, row = await _screens(marked, _MEMBER)
    assert account.needs_reconnect is True
    assert (row.status, row.last_error) == ("needs_reconnect", "auth_failed")
    account, row = await _screens(healthy, _MEMBER)
    assert account.needs_reconnect is False and (row.status, row.last_error) == ("connected", None)
    account, row = await _screens(company, _MEMBER)
    assert account is None and (row.status, row.scope) == ("needs_reconnect", "org")


async def test_a_retired_number_wins_over_a_mark_on_both_screens(world):
    n = world.number()
    _exec(world.p, "UPDATE wa_accounts SET provider = 'whatsmeow' WHERE id = CAST(:i AS uuid)",
          i=n.id)
    n.mark()
    account, row = await _screens(n, _MEMBER)
    assert (account.needs_reconnect, account.sync_status) == (False, "disconnected")
    assert (row.status, row.last_error) == ("error", "number_retired")


# ── A sign-in that does not decrypt (task 7466) ─────────────────────────────


@pytest.mark.parametrize("call", ["send", "history"])
async def test_a_sign_in_that_does_not_decrypt_answers_in_plain_words(world, monkeypatch, call):
    """A changed key gave a bare 500. Mutation: drop the ``try`` of
    ``core.read_sign_in``, and this is red."""
    from cryptography.fernet import Fernet
    from gateway.routes.whatsapp import reauth

    if call == "history":
        monkeypatch.setenv("WHATSAPP_HISTORY_SYNC", "1")
    n = world.number()
    other = base64.urlsafe_b64encode(Fernet(Fernet.generate_key()).encrypt(b"{}")).decode()
    _exec(world.p, "UPDATE wa_accounts SET history_sync_state = 'failed', created_at = now(), "
          "credentials_encrypted = :c WHERE id = CAST(:i AS uuid)", i=n.id, c=other)
    before = n.row()
    with structlog.testing.capture_logs() as events:
        err = await _refused(_member_send(n) if call == "send" else _history(n))

    assert (err.status_code, err.detail) == (503, reauth.WORDS_UNREADABLE)
    # No call to Meta, no message, and the number is not marked: the key is our fault.
    assert world.meta.requests == [] and n.counts() == (1, 0)
    assert n.row() == before
    (line,) = [e for e in events if e["event"] == "whatsapp.sign_in_unreadable"]
    assert line["error_class"] == "InvalidToken" and line["account_id"] == n.id
    _clean(events, err.detail)


async def test_a_history_retry_with_no_token_never_asks_for_a_disconnect(world, monkeypatch):
    """A Disconnect deletes the chats. The old words asked for it."""
    from gateway.routes.whatsapp import reauth

    monkeypatch.setenv("WHATSAPP_HISTORY_SYNC", "1")
    n = world.number()
    _exec(world.p, "UPDATE wa_accounts SET history_sync_state = 'failed', created_at = now(), "
          "credentials_encrypted = :c WHERE id = CAST(:i AS uuid)", i=n.id, c=n.encrypt(""))
    err = await _refused(_history(n))
    assert (err.status_code, err.detail) == (503, reauth.WORDS_UNREADABLE)
    assert world.meta.requests == []
