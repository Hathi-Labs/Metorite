"""WS-WB WB-1c — the one send function of an org number, on a real database (R8).

Spec: ``project-docs/specs/whatsapp_bots.md`` §14.3 (WB-1c). Task 4635.

This suite runs the REAL send function, the REAL webhook route and the REAL
org connect against the phase-4 catalog of ``test_h3_rls_promotion_rehearsal``,
as its NOSUPERUSER NOBYPASSRLS role ``acb_app_h3rls``. It skips nothing when a
database is set. Meta is a fake: ``WhatsAppCloudProvider._post_message`` is the
one network point of a send, and each test replaces it. No test here reaches
Meta.

R7 fences named here:

* ``wa-send-refusals-r8``: each refusal, on real rows, calls no driver and
  writes no row. A ban survives a reconnect and still refuses.
* ``wa-send-pass-r8``: a pass writes one outbound row in the org of the chat,
  with no link card.
* ``wa-send-tenant``: org B cannot send on a chat of org A.
* ``wa-out-early-status``: a status that comes before the commit applies
  exactly once, in both orders, on two real connections. Two mutations prove
  that the lock and the pickup each carry the result.
* ``wa-send-read-failed-r8``: a bad tenant and a full pool give
  ``read_failed``, and nothing raises.
* ``wa-send-lock-wait``: a send waits behind a webhook batch of 15000
  statuses that holds the outbound lock, and it still records. The hold
  stays under half of ``WRITE_LOCK_TIMEOUT``. With a wait shorter than the
  hold, the result is ``record_failed`` (the mutation).

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=5 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_send_function_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

import httpx
import structlog
from acb_common import get_settings
from fastapi import FastAPI
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` and ``app_engine`` are fixtures used by name, so the import is
# load-bearing even though ruff reads it as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_SECRET = "wb-1c-r8-app-secret"
_TOKEN = "EAAG-wb1c-r8-token"
_TEXT = "Your order ships today, Meena."
_FNS = ("public.wa_account_for_phone_number_id(text)",
        "public.wa_org_accounts_for_waba_id(text)")


@pytest.fixture(scope="module")
def granted(promoted):  # noqa: F811
    with promoted.admin_engine.begin() as c:
        for fn in _FNS:
            c.execute(text(f"GRANT EXECUTE ON FUNCTION {fn} TO {_APP_ROLE}"))
    return promoted


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_APP_SECRET", _SECRET)
    monkeypatch.setattr(get_settings(), "acb_env", "prod", raising=False)
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", "", raising=False)


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", value, raising=False)


class _Store:
    """The credentials of a seed are plain JSON, so the store passes them."""

    def encrypt(self, raw: str) -> str:
        return raw

    def decrypt(self, raw: str) -> str:
        return raw


@pytest.fixture()
def meta(monkeypatch: pytest.MonkeyPatch) -> dict:
    """A fake Meta at the one network point of a send. ``before`` runs after
    Meta "accepts" and before the send returns its id."""
    from acb_llm import key_store
    from whatsapp_ingestion.providers.cloud_api import WhatsAppCloudProvider

    state: dict = {"payloads": [], "before": None, "wamids": []}

    async def _post(self, payload):
        state["payloads"].append(payload)
        wamid = f"wamid.{uuid.uuid4().hex}"
        state["wamids"].append(wamid)
        if state["before"] is not None:
            await state["before"](self.phone_number_id, wamid)
        return wamid

    monkeypatch.setattr(WhatsAppCloudProvider, "_post_message", _post)
    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    return state


# ── Seeds and reads, as the superuser ───────────────────────────────────────

def _digits(n: int = 15) -> str:
    return str(uuid.uuid4().int)[:n]


def _seed_number(admin_engine, *, org: str, kind: str = "org", state: str | None = None,
                 verified: bool = True, provider: str = "cloud_api",
                 waba: str | None = None) -> tuple[str, str]:
    pnid = _digits()
    creds = json.dumps({"access_token": _TOKEN, "phone_number_id": pnid})
    with admin_engine.begin() as c:
        acct = str(c.execute(text(
            "INSERT INTO wa_accounts (owner_kind, user_id, phone_number, "
            "phone_number_id, waba_id, credentials_encrypted, provider, sync_status, "
            "organization_id, waba_verified_at, account_state, account_state_at) "
            "VALUES (:k, :u, '+91 98765 43210', :p, :w, :cr, :pv, 'live', "
            "CAST(:o AS uuid), CASE WHEN :v THEN now() END, CAST(:s AS text), "
            "CASE WHEN CAST(:s AS text) IS NOT NULL THEN now() END) RETURNING id"),
            {"k": kind, "u": "m@wb1c.test" if kind == "member" else None, "p": pnid,
             "w": waba or _digits(), "cr": creds, "pv": provider, "o": org,
             "v": verified, "s": state}).scalar_one())
    return acct, pnid


def _seed_chat(admin_engine, *, org: str, account: str, kind: str = "dm",
               window_open: bool | None = True) -> tuple[str, str]:
    phone = "91" + _digits(10)
    expires = None if window_open is None else (
        datetime.now(UTC) + (timedelta(hours=2) if window_open else -timedelta(minutes=1)))
    with admin_engine.begin() as c:
        chat = str(c.execute(text(
            "INSERT INTO wa_chats (account_id, wa_chat_id, kind, "
            "service_window_expires_at, organization_id) VALUES (CAST(:a AS uuid), "
            ":w, :k, :e, CAST(:o AS uuid)) RETURNING id"),
            {"a": account, "w": phone, "k": kind, "e": expires, "o": org}).scalar_one())
    return chat, phone


def _seed_template(admin_engine, *, org: str, account: str, name: str,
                   status: str = "approved", language: str = "en_US") -> None:
    with admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO wa_templates (account_id, name, language, body, meta_status, "
            "organization_id) VALUES (CAST(:a AS uuid), :n, :l, 'hi', :s, "
            "CAST(:o AS uuid))"),
            {"a": account, "n": name, "l": language, "s": status, "o": org})


def _all(admin_engine, sql: str, **params):
    with admin_engine.connect() as c:
        return c.execute(text(sql), params).all()


def _out_rows(admin_engine, account: str):
    return _all(admin_engine,
                "SELECT organization_id::text AS o, wa_message_id, direction, body_text, "
                "send_regime, template_name, delivery_status FROM wa_messages "
                "WHERE account_id = CAST(:a AS uuid)", a=account)


def _status_rows(admin_engine, event_id: str):
    return _all(admin_engine,
                "SELECT state, error_code FROM wa_event WHERE event_id = :e", e=event_id)


def _assert_non_priv(app_eng) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role, so RLS is bypassed")


# ── The calls, as the app role ──────────────────────────────────────────────

async def _send_bound(org: str, chat: str, **kwargs):
    """The REAL function, as server code calls it: the tenant bound from the
    caller's own record, and no open transaction. The caller holds the engine
    scope."""
    from gateway.db import bind_tenant, release_tenant
    from gateway.routes.whatsapp.org_send import send_from_org_number

    token = bind_tenant(org)
    try:
        return await send_from_org_number(chat_id=chat, **kwargs)
    finally:
        release_tenant(token)


async def _send(app_url, org: str, chat: str, **kwargs):
    async with tenant_engine_scope(app_url.render_as_string(hide_password=False)):
        return await _send_bound(org, chat, **kwargs)


def _sign(raw: bytes) -> str:
    return "sha256=" + hmac.new(_SECRET.encode(), raw, hashlib.sha256).hexdigest()


def _status_body(pnid: str, wamid: str, status: str = "delivered") -> bytes:
    return json.dumps({"object": "whatsapp_business_account", "entry": [{
        "id": "1", "changes": [{"field": "messages", "value": {
            "metadata": {"display_phone_number": "919876543210",
                         "phone_number_id": pnid},
            "statuses": [{"id": wamid, "status": status,
                          "timestamp": "1790000100",
                          "recipient_id": "919990000001"}]}}]}]}).encode("utf-8")


async def _post_bound(raw: bytes) -> httpx.Response:
    """The REAL webhook route. The caller holds the engine scope."""
    from gateway.routes.whatsapp.transport.webhook import receive_webhook

    app = FastAPI()
    app.post("/whatsapp/webhook")(receive_webhook)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport,
                                 base_url="http://gateway.test") as client:
        return await client.post(
            "/whatsapp/webhook", content=raw,
            headers={"Content-Type": "application/json",
                     "X-Hub-Signature-256": _sign(raw)})


# ── wa-send-refusals-r8 ─────────────────────────────────────────────────────

@pytest.mark.parametrize(("seed", "chat_kw", "send_kw", "reason"), [
    ({}, {"window_open": None}, {}, "window_closed"),
    ({}, {"window_open": False}, {}, "window_closed"),
    ({"state": "disabled"}, {}, {}, "number_dead"),
    ({"state": "deleted"}, {}, {}, "number_dead"),
    ({"state": "offboarded"}, {}, {}, "number_dead"),
    ({"state": "disconnected"}, {}, {}, "number_dead"),
    ({"state": "restricted"}, {}, {}, "number_restricted"),
    ({"state": "active", "verified": False}, {}, {}, "number_unclaimed"),
    ({"kind": "member"}, {}, {}, "not_org_number"),
    ({}, {"kind": "group"}, {}, "no_groups_capability"),
    ({}, {"window_open": None}, {"template": "missing"}, "template_not_approved"),
    ({}, {"window_open": None}, {"template": "pending"}, "template_not_approved"),
])
async def test_each_refusal_calls_no_driver_and_writes_no_row(
    granted, app_engine, meta, monkeypatch, seed, chat_kw, send_kw, reason,  # noqa: F811
):
    from gateway.routes.whatsapp.org_send import OrgTemplate

    _assert_non_priv(app_engine)
    p = granted
    _flag(monkeypatch, p.org_a)
    acct, _pnid = _seed_number(p.admin_engine, org=p.org_a, **seed)
    chat, _phone = _seed_chat(p.admin_engine, org=p.org_a, account=acct, **chat_kw)
    kwargs: dict = {"text": _TEXT}
    if send_kw.get("template"):
        name = f"t_{uuid.uuid4().hex[:8]}"
        if send_kw["template"] == "pending":
            _seed_template(p.admin_engine, org=p.org_a, account=acct, name=name,
                           status="pending")
        kwargs = {"template": OrgTemplate(name=name, language="en_US")}

    result = await _send(p.app_url, p.org_a, chat, **kwargs)

    assert (result.sent, result.reason) == (False, reason)
    assert meta["payloads"] == [], "a refusal called Meta"
    assert _out_rows(p.admin_engine, acct) == []


async def test_an_org_off_the_flag_refuses_dark(granted, meta, monkeypatch):
    p = granted
    _flag(monkeypatch, p.org_b)  # on for another org only
    acct, _ = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)

    result = await _send(p.app_url, p.org_a, chat, text=_TEXT)

    assert result.reason == "dark"
    assert meta["payloads"] == [] and _out_rows(p.admin_engine, acct) == []


async def test_a_ban_survives_a_reconnect_and_still_refuses(granted, meta, monkeypatch):
    """The REAL webhook sets the ban, and the REAL org connect verifies the
    number again. The claim is back, and the ban still refuses."""
    from acb_auth import UserContext, UserRole, build_access
    from gateway.db import bind_tenant, release_tenant
    from gateway.routes.whatsapp.org_numbers import OrgNumberConnect, connect_org_number
    from gateway.routes.whatsapp.transport import accounts, connect

    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct, pnid = _seed_number(p.admin_engine, org=p.org_a, waba=waba)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)

    async def _verify(pn: str, creds: dict) -> dict:
        return {"id": pn, "display_phone_number": "+91 98765 43210",
                "verified_name": "Hathi Labs"}

    async def _list(w: str, token: str, gv: str) -> list:
        return [{"id": pnid}]

    async def _never(*_a, **_k):
        raise AssertionError("the org connect called a coexistence step")

    monkeypatch.setattr(accounts, "verify_cloud_number", _verify)
    monkeypatch.setattr(connect, "list_waba_phone_numbers", _list)
    monkeypatch.setattr(connect, "start_history_sync", _never)
    monkeypatch.setattr(connect, "request_app_data_sync", _never)
    monkeypatch.setattr(connect, "subscribe_app_to_waba", _never)
    ban = json.dumps({"object": "whatsapp_business_account", "entry": [{
        "id": waba, "time": int(time.time()), "changes": [{
            "field": "account_update", "value": {
                "event": "DISABLED_UPDATE",
                "ban_info": {"waba_ban_state": "DISABLE"}}}]}]}).encode("utf-8")
    admin = UserContext(email="admin@wb1c.test", role=UserRole.EMPLOYEE,
                        access=build_access(["integrations:manage"]),
                        organization_id=p.org_a)

    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        assert (await _post_bound(ban)).status_code == 200
        token = bind_tenant(p.org_a)
        try:
            out = await connect_org_number(
                OrgNumberConnect(phone_number_id=pnid, waba_id=waba,
                                 access_token=_TOKEN), user=admin)
        finally:
            release_tenant(token)
        result = await _send_bound(p.org_a, chat, text=_TEXT)

    row = _all(p.admin_engine, "SELECT account_state, waba_verified_at FROM wa_accounts "
               "WHERE id = CAST(:a AS uuid)", a=acct)[0]
    assert out.account_id == acct
    assert row.account_state == "disabled" and row.waba_verified_at is not None
    assert result.reason == "number_dead"
    assert meta["payloads"] == []


# ── wa-send-pass-r8 ─────────────────────────────────────────────────────────

async def test_a_text_writes_one_outbound_row_with_no_link_card(granted, meta, monkeypatch):
    p = granted
    _flag(monkeypatch, p.org_a)
    acct, _ = _seed_number(p.admin_engine, org=p.org_a, state="active")
    chat, phone = _seed_chat(p.admin_engine, org=p.org_a, account=acct)

    with structlog.testing.capture_logs() as events:
        result = await _send(p.app_url, p.org_a, chat, text=_TEXT)

    assert result.sent and result.recorded and result.send_regime == "session"
    [payload] = meta["payloads"]
    assert payload["to"] == phone and payload["text"] == {
        "preview_url": False, "body": _TEXT}
    [row] = _out_rows(p.admin_engine, acct)
    assert (row.o, row.wa_message_id, row.direction, row.body_text, row.send_regime,
            row.template_name) == (p.org_a, result.wa_message_id, "out", _TEXT,
                                   "session", None)
    shown = repr(events)
    for secret in (_TEXT, phone, _TOKEN, result.wa_message_id):
        assert secret not in shown


async def test_an_approved_template_sends_outside_the_window(granted, meta, monkeypatch):
    from gateway.routes.whatsapp.org_send import OrgTemplate

    p = granted
    _flag(monkeypatch, p.org_a)
    acct, _ = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct, window_open=None)
    _seed_template(p.admin_engine, org=p.org_a, account=acct, name="order_update")

    result = await _send(p.app_url, p.org_a, chat,
                         template=OrgTemplate(name="order_update", language="en-US"))

    assert result.sent and result.send_regime == "template", result
    [payload] = meta["payloads"]
    assert payload["template"] == {"name": "order_update", "language": {"code": "en_US"}}
    [row] = _out_rows(p.admin_engine, acct)
    assert (row.send_regime, row.template_name) == ("template", "order_update")


# ── wa-send-tenant ──────────────────────────────────────────────────────────

async def test_org_b_cannot_send_on_a_chat_of_org_a(granted, meta, monkeypatch):
    p = granted
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    acct, _ = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)

    result = await _send(p.app_url, p.org_b, chat, text=_TEXT)

    assert result.reason == "not_found"
    assert meta["payloads"] == [] and _out_rows(p.admin_engine, acct) == []


# ── wa-out-early-status ─────────────────────────────────────────────────────

async def _waiting_advisory(admin_engine) -> int:
    with admin_engine.connect() as c:
        return c.execute(text(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
            "AND NOT granted AND database = (SELECT oid FROM pg_database "
            "WHERE datname = current_database())")).scalar_one()


async def _race(p, meta, monkeypatch, *, order: str):
    """One send and one status of its message, on two real connections.

    ``first``: the status reaches the webhook after Meta accepts and before
    the send writes its row. The webhook commits first.

    ``second``: the send has taken the lock and written its row, and has not
    committed. The status then reaches the webhook. With the lock the
    webhook waits, and the test sees it wait in ``pg_locks``. Without the
    lock (the mutation) the webhook ends first. Either way the send commits
    after that, whatever the timing.
    """
    from gateway.routes.whatsapp import org_events

    _flag(monkeypatch, p.org_a)
    acct, pnid = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)
    hooks: dict = {}

    if order == "first":
        async def _status_first(phone_number_id: str, wamid: str) -> None:
            resp = await _post_bound(_status_body(phone_number_id, wamid))
            assert resp.status_code == 200, resp.text
        meta["before"] = _status_first
    else:
        real = org_events.apply_early_statuses

        async def _then_status(db, **kwargs):
            applied = await real(db, **kwargs)
            task = asyncio.create_task(
                _post_bound(_status_body(kwargs["phone_number_id"], kwargs["wamid"])))
            hooks["task"] = task
            deadline = time.monotonic() + 20
            while not task.done() and time.monotonic() < deadline:
                if await _waiting_advisory(p.admin_engine):
                    hooks["waited"] = True
                    break
                await asyncio.sleep(0.05)
            return applied

        monkeypatch.setattr(org_events, "apply_early_statuses", _then_status)

    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        result = await _send_bound(p.org_a, chat, text=_TEXT)
        if "task" in hooks:
            resp = await asyncio.wait_for(hooks["task"], timeout=30)
            assert resp.status_code == 200, resp.text
    assert result.sent and result.recorded, result
    event_id = org_events.status_event_id(pnid, result.wa_message_id, "delivered")
    return acct, event_id, hooks


@pytest.mark.parametrize("order", ["first", "second"])
async def test_an_early_status_applies_exactly_once(granted, meta, monkeypatch, order):
    p = granted

    acct, event_id, hooks = await _race(p, meta, monkeypatch, order=order)

    [row] = _out_rows(p.admin_engine, acct)
    assert row.delivery_status == "delivered"
    assert [tuple(r) for r in _status_rows(p.admin_engine, event_id)] == [("done", None)]
    if order == "second":
        assert hooks.get("waited"), "the webhook did not wait on the outbound lock"


async def test_without_the_pickup_a_first_status_is_lost(granted, meta, monkeypatch):
    """The mutation of ``first``: the send applies no early status."""
    from gateway.routes.whatsapp import org_events

    async def _none(db, **kwargs) -> int:
        return 0

    monkeypatch.setattr(org_events, "apply_early_statuses", _none)
    acct, event_id, _ = await _race(granted, meta, monkeypatch, order="first")

    [row] = _out_rows(granted.admin_engine, acct)
    assert row.delivery_status is None
    assert [tuple(r) for r in _status_rows(granted.admin_engine, event_id)] == [
        ("received", "no_message")]


async def test_without_the_lock_a_second_status_is_lost(granted, meta, monkeypatch):
    """The mutation of ``second``: no lock, so the webhook reads before the
    commit of the send, and the send read the ledger before the webhook."""
    from gateway.routes.whatsapp import org_events

    monkeypatch.setattr(org_events, "_LOCK_SQL", "SELECT CAST(:key AS text)")
    acct, event_id, hooks = await _race(granted, meta, monkeypatch, order="second")

    assert not hooks.get("waited")
    [row] = _out_rows(granted.admin_engine, acct)
    assert row.delivery_status is None
    assert [tuple(r) for r in _status_rows(granted.admin_engine, event_id)] == [
        ("received", "no_message")]


async def test_a_status_of_a_recorded_message_applies_at_once(granted, meta, monkeypatch):
    """After the commit, a status finds the row and ends ``done``."""
    from gateway.routes.whatsapp import org_events

    p = granted
    _flag(monkeypatch, p.org_a)
    acct, pnid = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)
    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        result = await _send_bound(p.org_a, chat, text=_TEXT)
        for status in ("read", "delivered"):
            resp = await _post_bound(_status_body(pnid, result.wa_message_id, status))
            assert resp.status_code == 200

    [row] = _out_rows(p.admin_engine, acct)
    assert row.delivery_status == "read", "a late delivered moved the status back"
    for status in ("read", "delivered"):
        event_id = org_events.status_event_id(pnid, result.wa_message_id, status)
        assert [tuple(r) for r in _status_rows(p.admin_engine, event_id)] == [
            ("done", None)]




# ── wa-send-other-transaction: the write and another holder of the chat ────

async def test_another_transaction_that_updated_the_chat_does_not_stop_the_record(
    granted, meta, monkeypatch,
):
    """A plain UPDATE of the chat in another open transaction holds no lock
    that the INSERT needs, and the touch of the chat skips it."""
    p = granted
    _flag(monkeypatch, p.org_a)
    acct, _ = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)
    with p.admin_engine.connect() as other, other.begin():
        other.execute(text("UPDATE wa_chats SET name = 'held' "
                           "WHERE id = CAST(:c AS uuid)"), {"c": chat})
        result = await asyncio.wait_for(_send(p.app_url, p.org_a, chat, text=_TEXT),
                                        timeout=20)

    assert result.sent and result.recorded, result
    assert len(_out_rows(p.admin_engine, acct)) == 1


async def test_a_for_update_lock_of_another_transaction_gives_record_failed_not_a_hang(
    granted, meta, monkeypatch,
):
    """FOR UPDATE on the chat blocks the foreign key check of the INSERT. The
    lock timeout ends the wait: Meta has the message, no row records it, and
    nothing sends again."""
    from gateway.routes.whatsapp import org_send

    p = granted
    _flag(monkeypatch, p.org_a)
    monkeypatch.setattr(org_send, "WRITE_LOCK_TIMEOUT", "300ms")
    acct, _ = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)
    with p.admin_engine.connect() as other, other.begin():
        other.execute(text("SELECT id FROM wa_chats WHERE id = CAST(:c AS uuid) "
                           "FOR UPDATE"), {"c": chat})
        result = await asyncio.wait_for(_send(p.app_url, p.org_a, chat, text=_TEXT),
                                        timeout=20)

    assert (result.sent, result.recorded, result.reason) == (True, False, "record_failed")
    assert len(meta["payloads"]) == 1
    assert _out_rows(p.admin_engine, acct) == []


# ── wa-send-pool (F2): no connection is held while Meta answers ─────────────

async def test_more_sends_at_once_than_the_pool_all_record(granted, meta, monkeypatch):
    """Eight sends at once on a pool of two connections. Meta takes 0.3
    seconds for each. A send that held a connection across the call, or
    needed a second one while it held the first, would exhaust the pool."""
    p = granted
    _flag(monkeypatch, p.org_a)
    s = get_settings()
    monkeypatch.setattr(s, "db_pool_size", 2, raising=False)
    monkeypatch.setattr(s, "db_max_overflow", 0, raising=False)
    monkeypatch.setattr(s, "db_pool_timeout", 10, raising=False)

    async def _slow_meta(_pnid: str, _wamid: str) -> None:
        await asyncio.sleep(0.3)

    meta["before"] = _slow_meta
    acct, _ = _seed_number(p.admin_engine, org=p.org_a)
    chats = [_seed_chat(p.admin_engine, org=p.org_a, account=acct)[0] for _ in range(8)]

    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        from acb_common.db import get_engine

        assert get_engine().pool.size() == 2
        results = await asyncio.wait_for(asyncio.gather(
            *(_send_bound(p.org_a, c, text=_TEXT) for c in chats)), timeout=60)

    assert [(r.sent, r.recorded, r.reason) for r in results] == [(True, True, None)] * 8
    assert len(_out_rows(p.admin_engine, acct)) == 8


# ── wa-send-cancel (F4) ─────────────────────────────────────────────────────

async def test_a_cancel_during_the_write_still_records(granted, meta, monkeypatch):
    from gateway.routes.whatsapp import org_events, org_send

    p = granted
    _flag(monkeypatch, p.org_a)
    acct, _ = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)
    real = org_events.apply_early_statuses
    started = asyncio.Event()

    async def _slow(db, **kwargs):
        started.set()
        await asyncio.sleep(0.5)
        return await real(db, **kwargs)

    monkeypatch.setattr(org_events, "apply_early_statuses", _slow)
    with structlog.testing.capture_logs() as events:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            call = asyncio.ensure_future(_send_bound(p.org_a, chat, text=_TEXT))
            await asyncio.wait_for(started.wait(), timeout=20)
            call.cancel()
            with pytest.raises(asyncio.CancelledError):
                await call
            await asyncio.wait_for(
                asyncio.gather(*list(org_send._PENDING_WRITES)), timeout=20)

    names = [e.get("event") for e in events]
    assert "whatsapp.org_send.cancelled_after_send" in names
    assert "whatsapp.org_send.sent" in names
    [row] = _out_rows(p.admin_engine, acct)
    assert row.wa_message_id == meta["wamids"][0]
    assert len(meta["payloads"]) == 1


# ── wa-out-one-lock (F7): a very large batch ────────────────────────────────

async def test_a_very_large_status_batch_takes_one_lock(granted, monkeypatch):
    """15000 statuses in one batch. One lock for each status would pass the
    shared lock table of the cluster (64 for each connection by default), and
    the batch would fail on each resend. One lock for each account holds."""
    p = granted
    _flag(monkeypatch, p.org_a)
    acct, pnid = _seed_number(p.admin_engine, org=p.org_a)
    statuses = [{"id": f"wamid.big{i}", "status": "unknown_word",
                 "timestamp": "1790000100", "recipient_id": "919990000001"}
                for i in range(15000)]
    raw = json.dumps({"object": "whatsapp_business_account", "entry": [{
        "id": "1", "changes": [{"field": "messages", "value": {
            "metadata": {"display_phone_number": "919876543210",
                         "phone_number_id": pnid},
            "statuses": statuses}}]}]}).encode("utf-8")

    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        resp = await _post_bound(raw)

    assert resp.status_code == 200, resp.text[:200]
    n = _all(p.admin_engine, "SELECT count(*) AS n FROM wa_event "
             "WHERE account_id = CAST(:a AS uuid)", a=acct)[0].n
    assert n == 15000


# ── wa-out-early-order (F8): the order of one batch ─────────────────────────

def _two_status_body(pnid: str, wamid: str, words: tuple[str, str]) -> bytes:
    return json.dumps({"object": "whatsapp_business_account", "entry": [{
        "id": "1", "changes": [{"field": "messages", "value": {
            "metadata": {"display_phone_number": "919876543210",
                         "phone_number_id": pnid},
            "statuses": [{"id": wamid, "status": w, "timestamp": "1790000100",
                          "recipient_id": "919990000001"} for w in words]}}]}]}
                      ).encode("utf-8")


def _fold(words: tuple[str, ...]) -> str | None:
    from whatsapp_ingestion.persist import status_moves_forward

    current = None
    for w in words:
        if status_moves_forward(current, w):
            current = w
    return current


@pytest.mark.parametrize("words", [("delivered", "failed"), ("failed", "delivered"),
                                   ("read", "sent"), ("sent", "read")])
async def test_an_early_batch_ends_as_the_live_path_ends(granted, meta, monkeypatch, words):
    """The same batch, before the row (early) and after it (live), ends in
    the same status: the fold of ``status_moves_forward`` in payload order."""
    p = granted
    _flag(monkeypatch, p.org_a)
    ends = []
    for early in (True, False):
        acct, _pnid = _seed_number(p.admin_engine, org=p.org_a)
        chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)

        async def _before(phone_number_id: str, wamid: str, _early: bool = early) -> None:
            if _early:
                resp = await _post_bound(_two_status_body(phone_number_id, wamid, words))
                assert resp.status_code == 200

        meta["before"] = _before
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            result = await _send_bound(p.org_a, chat, text=_TEXT)
            if not early:
                resp = await _post_bound(_two_status_body(
                    _pnid, result.wa_message_id, words))
                assert resp.status_code == 200
        [row] = _out_rows(p.admin_engine, acct)
        ends.append(row.delivery_status)
    assert ends == [_fold(words)] * 2, ends


# ── wa-send-read-failed-r8: a database fault in the read ────────────────────

async def test_a_bad_tenant_gives_read_failed_and_no_raise(granted, meta, monkeypatch):
    """The bound tenant is not a UUID. The policy cast fails in Postgres."""
    p = granted
    _flag(monkeypatch, p.org_a)
    acct, _ = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)

    result = await _send(p.app_url, "not-a-tenant", chat, text=_TEXT)

    assert (result.sent, result.reason) == (False, "read_failed")
    assert meta["payloads"] == [] and _out_rows(p.admin_engine, acct) == []


async def test_a_full_pool_gives_read_failed_and_no_raise(granted, meta, monkeypatch):
    """A pool of one connection, which another holder keeps. The read waits
    one second for a connection, and then it gives a code."""
    from acb_common.db import get_session_factory

    p = granted
    _flag(monkeypatch, p.org_a)
    s = get_settings()
    monkeypatch.setattr(s, "db_pool_size", 1, raising=False)
    monkeypatch.setattr(s, "db_max_overflow", 0, raising=False)
    monkeypatch.setattr(s, "db_pool_timeout", 1, raising=False)
    acct, _ = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)

    url = p.app_url.render_as_string(hide_password=False)
    async with tenant_engine_scope(url), get_session_factory()() as holder:
        await holder.execute(text("SELECT 1"))  # it holds the one connection
        result = await asyncio.wait_for(_send_bound(p.org_a, chat, text=_TEXT),
                                        timeout=20)

    assert (result.sent, result.reason) == (False, "read_failed")
    assert meta["payloads"] == [] and _out_rows(p.admin_engine, acct) == []


# ── wa-send-lock-wait: a send behind a very large batch ─────────────────────

async def _granted_advisory(admin_engine) -> int:
    with admin_engine.connect() as c:
        return c.execute(text(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
            "AND granted AND database = (SELECT oid FROM pg_database "
            "WHERE datname = current_database())")).scalar_one()


async def _send_behind_a_large_batch(p, meta, monkeypatch):
    """Meta accepts the send. Before the send writes, a webhook batch of
    15000 statuses of the same account takes the outbound lock. The send
    then waits on that lock. Returns the result and the seconds of the hold."""
    _flag(monkeypatch, p.org_a)
    acct, pnid = _seed_number(p.admin_engine, org=p.org_a)
    chat, _ = _seed_chat(p.admin_engine, org=p.org_a, account=acct)
    statuses = [{"id": f"wamid.wait{i}", "status": "unknown_word",
                 "timestamp": "1790000100", "recipient_id": "919990000001"}
                for i in range(15000)]
    raw = json.dumps({"object": "whatsapp_business_account", "entry": [{
        "id": "1", "changes": [{"field": "messages", "value": {
            "metadata": {"display_phone_number": "919876543210",
                         "phone_number_id": pnid},
            "statuses": statuses}}]}]}).encode("utf-8")
    hooks: dict = {}

    async def _batch_takes_the_lock(_pnid: str, _wamid: str) -> None:
        hooks["started"] = time.monotonic()
        hooks["task"] = asyncio.create_task(_post_bound(raw))
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not hooks["task"].done():
            if await _granted_advisory(p.admin_engine):
                hooks["locked"] = time.monotonic()
                return
            await asyncio.sleep(0.02)

    meta["before"] = _batch_takes_the_lock
    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        result = await asyncio.wait_for(_send_bound(p.org_a, chat, text=_TEXT),
                                        timeout=120)
        resp = await asyncio.wait_for(hooks["task"], timeout=120)
        hooks["ended"] = time.monotonic()
    assert resp.status_code == 200, resp.text[:200]
    assert "locked" in hooks, "the batch never held the lock before the send wrote"
    return acct, result, hooks["ended"] - hooks["locked"]


def _seconds(value: str) -> float:
    return float(value[:-2]) / 1000 if value.endswith("ms") else float(value[:-1])


async def test_a_send_behind_a_large_batch_still_records(granted, meta, monkeypatch):
    from gateway.routes.whatsapp import org_send

    acct, result, hold = await _send_behind_a_large_batch(granted, meta, monkeypatch)

    assert (result.sent, result.recorded, result.reason) == (True, True, None), result
    assert len(_out_rows(granted.admin_engine, acct)) == 1
    # The margin: the hold of the batch stays under half of the wait.
    assert hold < _seconds(org_send.WRITE_LOCK_TIMEOUT) / 2, hold


async def test_a_wait_shorter_than_the_hold_gives_record_failed(granted, meta, monkeypatch):
    """The mutation of the test above: the send really waits on the batch."""
    from gateway.routes.whatsapp import org_send

    monkeypatch.setattr(org_send, "WRITE_LOCK_TIMEOUT", "200ms")
    acct, result, _hold = await _send_behind_a_large_batch(granted, meta, monkeypatch)

    assert (result.sent, result.recorded, result.reason) == (True, False, "record_failed")
    assert _out_rows(granted.admin_engine, acct) == []
