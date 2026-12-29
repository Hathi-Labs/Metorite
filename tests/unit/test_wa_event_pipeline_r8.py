"""WS-WB WB-1a — the org numbers of the webhook and the event ledger (R8).

Spec: ``project-docs/specs/whatsapp_bots.md`` §6.2, §6.3, §6.4, §8 and §14.3
(WB-1, narrowed to WB-1a). Task 2652.

This suite runs the REAL route, the REAL persist path and the REAL post-sync
hooks against the phase-4 catalog of ``test_h3_rls_promotion_rehearsal``, as
its NOSUPERUSER NOBYPASSRLS role ``acb_app_h3rls``. ``tenant_engine_scope``
points the gateway engine at that role. The shape is the one of
``test_whatsapp_webhook_under_rls.py``.

R7 fences named here:

* ``wa-org-number-ledger``: an org-number message writes one ``wa_event`` row
  and one message. A replay adds no row. One ``wamid`` on two numbers makes
  two events, and each org sees only its own.
* ``wa-org-number-dark``: with ``WHATSAPP_BOTS_ORGS`` off for the org, an
  org-number batch writes no row and answers 200.
* ``wa-org-number-no-hook``: an org number runs no post-sync hook.
* ``wa-org-number-one-transaction``: a failed message write leaves no ledger
  row, so the resend writes both.
* ``wa-org-number-replay``: a known event id never reaches the message write.
* ``wa-org-number-readers``: the enrichment sweep, the group job and the
  graph forms skip an org account. The connection list shows it at org
  scope. No member route lists it. A member connect cannot claim it.
* ``wa-org-number-status-echo``: a status moves forward only, and a staff
  echo writes no message row.
* ``wa-event-retention``: the sweep deletes a row older than 14 days in
  each org, also when the flag value is ``*``.
* the migration: the owner CHECK, FORCE RLS on ``wa_event``, the generated
  policy phase, and the member cascade list.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=5 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_event_pipeline_r8.py -v -rs
"""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_common import get_settings
from fastapi import FastAPI, HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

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

_ROOT = Path(__file__).resolve().parents[2]
_SECRET = "wb-1a-r8-app-secret"
_FN = "public.wa_account_for_phone_number_id(text)"


def _migration() -> Path:
    """The WB-1a migration, found by CONTENT and never by number (R1)."""
    hits = [
        p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
        if "CREATE TABLE IF NOT EXISTS wa_event" in p.read_text(encoding="utf-8")
    ]
    assert len(hits) == 1, f"expected one WB-1a migration, found {hits}"
    return hits[0]


@pytest.fixture(scope="module")
def granted(promoted):  # noqa: F811
    """The resolver goes to ``acb_app`` only. The rehearsal role has a
    suite-private name, so it gets the same grant here, as the superuser."""
    with promoted.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))
    return promoted


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_APP_SECRET", _SECRET)
    monkeypatch.setattr(get_settings(), "acb_env", "prod", raising=False)
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", "", raising=False)


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", value, raising=False)


@pytest.fixture()
def real_hooks(monkeypatch: pytest.MonkeyPatch) -> None:
    """The two production hooks on the webhook path, and no other."""
    from gateway.routes.whatsapp.automation.intent import process_new_messages
    from gateway.routes.whatsapp.automation.replyzero import classify_chats
    from whatsapp_ingestion.post_sync import hooks

    monkeypatch.setattr(hooks, "on_new_messages", process_new_messages)
    monkeypatch.setattr(hooks, "classify_chats", classify_chats)


@pytest.fixture()
def hook_calls(monkeypatch: pytest.MonkeyPatch, real_hooks) -> list[str]:
    """Each account that the webhook runs the post-sync hooks for."""
    from gateway.routes.whatsapp.transport import webhook

    calls: list[str] = []
    real = webhook.fire_post_sync_hooks

    async def _spy(account_id: str, counts: dict[str, int]) -> None:
        calls.append(account_id)
        await real(account_id, counts)

    monkeypatch.setattr(webhook, "fire_post_sync_hooks", _spy)
    return calls


# ── Seeds and reads, as the superuser ───────────────────────────────────────

def _pnid() -> str:
    return f"pn-{uuid.uuid4().hex[:10]}"


def _wamid() -> str:
    return f"wamid.{uuid.uuid4().hex[:12]}"


def _seed_member(admin_engine, *, org: str, pnid: str, user: str,
                 provider: str = "cloud_api") -> str:
    with admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO wa_accounts (user_id, phone_number, phone_number_id, "
            "credentials_encrypted, provider, sync_status, organization_id) "
            "VALUES (:u, '+910000000000', :p, 'enc', :pr, 'live', "
            "CAST(:o AS uuid)) RETURNING id"),
            {"u": user, "p": pnid, "pr": provider, "o": org}).scalar_one())


def _seed_org_number(admin_engine, *, org: str, pnid: str) -> str:
    with admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO wa_accounts (owner_kind, user_id, phone_number, "
            "phone_number_id, credentials_encrypted, provider, sync_status, "
            "organization_id) VALUES ('org', NULL, '+910000000001', :p, 'enc', "
            "'cloud_api', 'live', CAST(:o AS uuid)) RETURNING id"),
            {"p": pnid, "o": org}).scalar_one())


def _admin_all(admin_engine, sql: str, **params):
    with admin_engine.connect() as c:
        return c.execute(text(sql), params).all()


def _admin_one(admin_engine, sql: str, **params):
    with admin_engine.connect() as c:
        return c.execute(text(sql), params).first()


def _events(admin_engine, account_id: str):
    return _admin_all(
        admin_engine,
        "SELECT organization_id::text AS o, event_id, kind, state, error_code "
        "FROM wa_event WHERE account_id = CAST(:a AS uuid) ORDER BY received_at, "
        "event_id", a=account_id)


def _count(admin_engine, table: str, account_id: str) -> int:
    return _admin_one(
        admin_engine,
        f"SELECT count(*) AS n FROM {table} WHERE account_id = CAST(:a AS uuid)",
        a=account_id).n


def _count_as(app_url, org: str | None, table: str, account_id: str) -> int:
    """The rows the app role sees, bound to ``org`` or unbound."""
    eng = create_engine(app_url, future=True)
    try:
        with eng.connect() as c, c.begin():
            if org is not None:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                          {"o": org})
            return c.execute(text(
                f"SELECT count(*) FROM {table} WHERE account_id = CAST(:a AS uuid)"),
                {"a": account_id}).scalar_one()
    finally:
        eng.dispose()


def _rows_as(app_url, tenant: str, sql: str, **params) -> list:
    eng = create_engine(app_url, future=True)
    try:
        with eng.connect() as c, c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": tenant})
            return c.execute(text(sql), params).all()
    finally:
        eng.dispose()


def _assert_non_priv(app_eng) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role, so RLS is bypassed"
    )


# ── The bodies Meta sends ───────────────────────────────────────────────────

def _meta(pnid: str) -> dict:
    return {"display_phone_number": "910000000001", "phone_number_id": pnid}


def _message_change(pnid: str, wamid: str, body: str = "hello",
                    sender: str | None = "919990000001", **extra) -> dict:
    msg = {"id": wamid, "timestamp": "1790000000", "type": "text",
           "text": {"body": body}, **extra}
    contacts = []
    if sender is not None:
        msg["from"] = sender
        contacts = [{"profile": {"name": "Rajesh"}, "wa_id": sender}]
    return {"field": "messages", "value": {
        "metadata": _meta(pnid), "contacts": contacts, "messages": [msg]}}


def _status_change(pnid: str, wamid: str, status: str) -> dict:
    return {"field": "messages", "value": {
        "metadata": _meta(pnid),
        "statuses": [{"id": wamid, "status": status, "timestamp": "1790000100",
                      "recipient_id": "919990000001"}]}}


def _echo_change(pnid: str, wamid: str) -> dict:
    return {"field": "smb_message_echoes", "value": {
        "metadata": _meta(pnid),
        "message_echoes": [{"from": "910000000001", "to": "919990000001",
                            "id": wamid, "timestamp": "1790000200",
                            "type": "text", "text": {"body": "staff reply"}}]}}


def _history_change(pnid: str, wamid: str) -> dict:
    return {"field": "history", "value": {
        "metadata": _meta(pnid),
        "history": [{"metadata": {"phase": 0, "chunk_order": 1, "progress": 100},
                     "threads": [{"id": "919990000001", "messages": [
                         {"from": "919990000001", "id": wamid,
                          "timestamp": "1780000000", "type": "text",
                          "text": {"body": "old"},
                          "history_context": {"status": "READ"}}]}]}]}}


def _state_sync_change(pnid: str) -> dict:
    return {"field": "smb_app_state_sync", "value": {
        "metadata": _meta(pnid),
        "state_sync": [{"type": "contact", "action": "add",
                        "contact": {"full_name": "Priya", "phone_number": "919990000777"},
                        "metadata": {"timestamp": "1790000000"}}]}}


def _batch(*entries: list[dict]) -> bytes:
    return json.dumps({
        "object": "whatsapp_business_account",
        "entry": [{"id": f"WABA-{i}", "changes": changes}
                  for i, changes in enumerate(entries)],
    }).encode("utf-8")


def _sign(raw: bytes) -> str:
    return "sha256=" + hmac.new(_SECRET.encode(), raw, hashlib.sha256).hexdigest()


async def _post(app_url, raw: bytes) -> httpx.Response:
    """The REAL route, as Meta reaches it, on the app role's engine."""
    from gateway.routes.whatsapp.transport.webhook import receive_webhook

    app = FastAPI()
    app.post("/whatsapp/webhook")(receive_webhook)
    async with tenant_engine_scope(app_url.render_as_string(hide_password=False)):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport,
                                     base_url="http://gateway.test") as client:
            return await client.post(
                "/whatsapp/webhook", content=raw,
                headers={"Content-Type": "application/json",
                         "X-Hub-Signature-256": _sign(raw)})


# ── The mechanism ───────────────────────────────────────────────────────────

def test_an_unbound_read_of_wa_event_sees_no_row(granted, app_engine):  # noqa: F811
    """If this fails, the isolation fences below prove nothing."""
    _assert_non_priv(app_engine)
    acct = _seed_org_number(granted.admin_engine, org=granted.org_a, pnid=_pnid())
    with granted.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO wa_event (organization_id, account_id, event_id, kind) "
            "VALUES (CAST(:o AS uuid), CAST(:a AS uuid), :e, 'message')"),
            {"o": granted.org_a, "a": acct, "e": f"x:{uuid.uuid4().hex}"})
    assert _count_as(granted.app_url, None, "wa_event", acct) == 0
    assert _count_as(granted.app_url, granted.org_a, "wa_event", acct) == 1
    assert _count_as(granted.app_url, granted.org_b, "wa_event", acct) == 0


# ── wa-org-number-ledger ────────────────────────────────────────────────────

async def test_an_org_message_writes_one_event_and_one_message_and_a_replay_adds_none(
    granted, app_engine, hook_calls, monkeypatch,  # noqa: F811
):
    _assert_non_priv(app_engine)
    p = granted
    _flag(monkeypatch, p.org_a)
    pnid, wamid = _pnid(), _wamid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)
    raw = _batch([_message_change(pnid, wamid, "payment pending for invoice 4417")])

    for _ in range(2):
        resp = await _post(p.app_url, raw)
        assert resp.status_code == 200, resp.text

    events = _events(p.admin_engine, acct)
    assert [(e.o, e.event_id, e.kind, e.state) for e in events] == [
        (p.org_a, f"{pnid}:{wamid}", "message", "received")]
    msg = _admin_one(p.admin_engine,
                     "SELECT organization_id::text AS o, intent, direction "
                     "FROM wa_messages WHERE wa_message_id = :w", w=wamid)
    assert msg is not None and (msg.o, msg.direction) == (p.org_a, "in")
    assert _count(p.admin_engine, "wa_messages", acct) == 1
    # wa-org-number-no-hook: no intent, no reply state.
    assert msg.intent is None, "the on_new_messages hook ran for an org number"
    assert _count(p.admin_engine, "wa_chat_status", acct) == 0
    assert acct not in hook_calls


async def test_a_failed_message_write_leaves_no_ledger_row_and_the_resend_writes_all(
    granted, app_engine, monkeypatch,  # noqa: F811
):
    """wa-org-number-one-transaction: the ledger and the messages commit together.

    A ledger row that outlives a failed message write loses the message for
    ever, because the resend reads as a repeat. Postgres refuses a NUL byte in
    a text column, so the second message fails after both ledger inserts.
    """
    p = granted
    _flag(monkeypatch, p.org_a)
    pnid, first, second = _pnid(), _wamid(), _wamid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)

    def _two(body: str) -> bytes:
        return _batch([_message_change(pnid, first, "one"),
                       _message_change(pnid, second, body)])

    resp = await _post(p.app_url, _two("bad \x00 byte"))

    assert resp.status_code == 500, resp.text
    assert _events(p.admin_engine, acct) == []
    assert _count(p.admin_engine, "wa_messages", acct) == 0

    resp = await _post(p.app_url, _two("two"))

    assert resp.status_code == 200, resp.text
    assert len(_events(p.admin_engine, acct)) == 2
    assert _count(p.admin_engine, "wa_messages", acct) == 2


async def test_a_replay_with_a_changed_body_writes_no_message(
    granted, app_engine, monkeypatch,  # noqa: F811
):
    """wa-org-number-replay: a known event id never reaches the message write."""
    p = granted
    _flag(monkeypatch, p.org_a)
    pnid, wamid = _pnid(), _wamid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)

    for body in ("the first body", "a changed body"):
        resp = await _post(p.app_url, _batch([_message_change(pnid, wamid, body)]))
        assert resp.status_code == 200, resp.text

    rows = _admin_all(
        p.admin_engine,
        "SELECT body_text FROM wa_messages WHERE account_id = CAST(:a AS uuid)",
        a=acct)
    assert [r.body_text for r in rows] == ["the first body"]
    assert len(_events(p.admin_engine, acct)) == 1


async def test_one_wamid_on_two_numbers_makes_two_events_and_each_org_sees_its_own(
    granted, app_engine, real_hooks, monkeypatch,  # noqa: F811
):
    p = granted
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    pa, pb, wamid = _pnid(), _pnid(), _wamid()
    acct_a = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pa)
    acct_b = _seed_org_number(p.admin_engine, org=p.org_b, pnid=pb)
    raw = _batch([_message_change(pa, wamid)], [_message_change(pb, wamid)])

    resp = await _post(p.app_url, raw)

    assert resp.status_code == 200, resp.text
    assert [e.event_id for e in _events(p.admin_engine, acct_a)] == [f"{pa}:{wamid}"]
    assert [e.event_id for e in _events(p.admin_engine, acct_b)] == [f"{pb}:{wamid}"]
    for table in ("wa_event", "wa_messages", "wa_chats"):
        assert _count_as(p.app_url, p.org_a, table, acct_a) == 1, table
        assert _count_as(p.app_url, p.org_b, table, acct_b) == 1, table
        assert _count_as(p.app_url, p.org_a, table, acct_b) == 0, table
        assert _count_as(p.app_url, p.org_b, table, acct_a) == 0, table


async def test_a_ledger_row_of_another_org_is_not_overwritten(
    granted, app_engine, real_hooks, monkeypatch,  # noqa: F811
):
    """T5: the key is global. A row of org B with the same event id meets
    ``ON CONFLICT DO NOTHING``. Org A gets 200, and org B's row stays."""
    p = granted
    _flag(monkeypatch, "*")
    pnid, wamid = _pnid(), _wamid()
    acct_a = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)
    acct_b = _seed_org_number(p.admin_engine, org=p.org_b, pnid=_pnid())
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO wa_event (organization_id, account_id, event_id, kind, state) "
            "VALUES (CAST(:o AS uuid), CAST(:a AS uuid), :e, 'message', 'done')"),
            {"o": p.org_b, "a": acct_b, "e": f"{pnid}:{wamid}"})

    resp = await _post(p.app_url, _batch([_message_change(pnid, wamid)]))

    assert resp.status_code == 200, resp.text
    assert _events(p.admin_engine, acct_a) == []
    row = _events(p.admin_engine, acct_b)
    assert [(r.o, r.state) for r in row] == [(p.org_b, "done")]


# ── wa-org-number-dark ──────────────────────────────────────────────────────

async def test_with_the_flag_off_an_org_batch_writes_nothing_and_answers_200(
    granted, app_engine, hook_calls, monkeypatch,  # noqa: F811
):
    p = granted
    _flag(monkeypatch, p.org_b)  # on for another org only
    pnid, wamid = _pnid(), _wamid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)
    raw = _batch([_message_change(pnid, wamid)],
                 [_status_change(pnid, wamid, "read")],
                 [_echo_change(pnid, _wamid())])

    resp = await _post(p.app_url, raw)

    assert resp.status_code == 200, resp.text
    for table in ("wa_event", "wa_messages", "wa_chats", "wa_contacts",
                  "wa_chat_status"):
        assert _count(p.admin_engine, table, acct) == 0, table
    assert acct not in hook_calls


def test_the_flag_reader():
    from gateway.routes.whatsapp import org_events

    s = get_settings()
    org = str(uuid.uuid4())
    s.whatsapp_bots_orgs = ""
    assert not org_events.bots_enabled(org)
    s.whatsapp_bots_orgs = f" {org.upper()} , other"
    assert org_events.bots_enabled(org)
    assert not org_events.bots_enabled(str(uuid.uuid4()))
    assert not org_events.bots_enabled(None)
    s.whatsapp_bots_orgs = "*"
    assert org_events.bots_enabled(org)


# ── wa-org-number-status-echo ───────────────────────────────────────────────

async def test_a_status_moves_forward_only_and_a_repeat_adds_no_row(
    granted, app_engine, real_hooks, monkeypatch,  # noqa: F811
):
    p = granted
    _flag(monkeypatch, p.org_a)
    pnid, wamid = _pnid(), _wamid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)
    assert (await _post(p.app_url, _batch([_message_change(pnid, wamid)]))).status_code == 200

    for status in ("read", "delivered", "read", "bogus"):
        resp = await _post(p.app_url, _batch([_status_change(pnid, wamid, status)]))
        assert resp.status_code == 200, resp.text

    msg = _admin_one(p.admin_engine,
                     "SELECT delivery_status FROM wa_messages WHERE wa_message_id = :w",
                     w=wamid)
    assert msg.delivery_status == "read", "a late delivered moved the status back"
    rows = {(e.event_id, e.kind, e.state, e.error_code)
            for e in _events(p.admin_engine, acct)}
    assert rows == {
        (f"{pnid}:{wamid}", "message", "received", None),
        (f"{pnid}:{wamid}:read", "status", "done", None),
        (f"{pnid}:{wamid}:delivered", "status", "done", None),
        (f"{pnid}:{wamid}:bogus", "status", "ignored", "unknown_status"),
    }


async def test_a_staff_echo_writes_a_ledger_row_and_no_message_row(
    granted, app_engine, real_hooks, monkeypatch,  # noqa: F811
):
    p = granted
    _flag(monkeypatch, p.org_a)
    pnid, wamid = _pnid(), _wamid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)

    for _ in range(2):
        resp = await _post(p.app_url, _batch([_echo_change(pnid, wamid)]))
        assert resp.status_code == 200, resp.text

    assert [(e.event_id, e.kind, e.state) for e in _events(p.admin_engine, acct)] == [
        (f"{pnid}:{wamid}", "echo", "done")]
    assert _count(p.admin_engine, "wa_messages", acct) == 0
    assert _count(p.admin_engine, "wa_chats", acct) == 0


async def test_history_and_address_book_changes_of_an_org_number_write_nothing(
    granted, app_engine, real_hooks, monkeypatch,  # noqa: F811
):
    """D-b: the kind list has no history kind. FO-37 owns coexistence."""
    p = granted
    _flag(monkeypatch, p.org_a)
    pnid = _pnid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)

    resp = await _post(p.app_url, _batch([_history_change(pnid, _wamid()),
                                          _state_sync_change(pnid)]))

    assert resp.status_code == 200, resp.text
    for table in ("wa_event", "wa_messages", "wa_chats", "wa_contacts"):
        assert _count(p.admin_engine, table, acct) == 0, table
    state = _admin_one(p.admin_engine,
                       "SELECT history_sync_state, history_import_progress "
                       "FROM wa_accounts WHERE id = CAST(:a AS uuid)", a=acct)
    assert state.history_import_progress is None


# ── D-d: a sender with a user id and no phone number ────────────────────────

async def test_a_sender_with_no_phone_keys_one_chat_and_writes_no_contact(
    granted, app_engine, real_hooks, monkeypatch,  # noqa: F811
):
    p = granted
    _flag(monkeypatch, p.org_a)
    pnid = _pnid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)
    bsuid = f"IN.{uuid.uuid4().int % 10**18}"
    w1, w2, w_none, w_phone = _wamid(), _wamid(), _wamid(), _wamid()

    raw = _batch(
        [_message_change(pnid, w1, sender=None, from_user_id=bsuid)],
        [_message_change(pnid, w_none, sender=None)],
        [_message_change(pnid, w_phone)],
    )
    assert (await _post(p.app_url, raw)).status_code == 200
    raw2 = _batch([_message_change(pnid, w2, sender=None, from_user_id=bsuid)])
    assert (await _post(p.app_url, raw2)).status_code == 200

    chats = _admin_all(p.admin_engine,
                       "SELECT wa_chat_id FROM wa_chats WHERE account_id = "
                       "CAST(:a AS uuid) ORDER BY wa_chat_id", a=acct)
    assert sorted(c.wa_chat_id for c in chats) == sorted([bsuid, "919990000001"])
    msgs = {r.wa_message_id for r in _admin_all(
        p.admin_engine, "SELECT wa_message_id FROM wa_messages "
        "WHERE account_id = CAST(:a AS uuid)", a=acct)}
    assert msgs == {w1, w2, w_phone}, "a no-phone message failed the batch"
    contacts = _admin_all(p.admin_engine,
                          "SELECT phone_number FROM wa_contacts WHERE account_id = "
                          "CAST(:a AS uuid)", a=acct)
    assert [c.phone_number for c in contacts] == ["919990000001"]
    ignored = [e for e in _events(p.admin_engine, acct) if e.state == "ignored"]
    assert [(e.event_id, e.error_code) for e in ignored] == [
        (f"{pnid}:{w_none}", "no_sender")]


# ── A member number and the bot number work as before ───────────────────────

async def test_a_member_number_works_as_before_with_the_flag_on(
    granted, app_engine, hook_calls, monkeypatch,  # noqa: F811
):
    p = granted
    _flag(monkeypatch, "*")
    pnid, wamid = _pnid(), _wamid()
    acct = _seed_member(p.admin_engine, org=p.org_a, pnid=pnid,
                        user="alice@wb1a-a.test")

    resp = await _post(p.app_url, _batch(
        [_message_change(pnid, wamid, "payment pending for invoice 4417")],
        [_echo_change(pnid, _wamid())]))

    assert resp.status_code == 200, resp.text
    msg = _admin_one(p.admin_engine, "SELECT intent FROM wa_messages "
                     "WHERE wa_message_id = :w", w=wamid)
    assert msg is not None and msg.intent == "payment"
    assert _count(p.admin_engine, "wa_chat_status", acct) == 1
    assert _count(p.admin_engine, "wa_event", acct) == 0
    # The member path still stores an echo (WA-C3), as before.
    assert _count(p.admin_engine, "wa_messages", acct) == 2
    assert hook_calls == [acct]


async def test_the_bot_number_never_reaches_the_org_branch(
    granted, app_engine, monkeypatch,  # noqa: F811
):
    from gateway.routes.whatsapp.transport import webhook

    p = granted
    _flag(monkeypatch, "*")
    pnid = _pnid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)
    seen: list[str] = []

    async def _bot(sub_payload, *, signed):
        seen.append("bot")
        return []

    monkeypatch.setattr(webhook, "_bot_phone_number_id", lambda: pnid)
    monkeypatch.setattr(webhook, "_bot_group", _bot)

    resp = await _post(p.app_url, _batch([_message_change(pnid, _wamid())]))

    assert resp.status_code == 200, resp.text
    assert seen == ["bot"]
    assert _count(p.admin_engine, "wa_event", acct) == 0


# ── wa-org-number-readers ───────────────────────────────────────────────────

def _seed_group_chat(admin_engine, *, org: str, account_id: str) -> str:
    with admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO wa_chats (account_id, wa_chat_id, kind, name, "
            "last_message_at, organization_id) VALUES (CAST(:a AS uuid), :w, "
            "'group', 'g', now(), CAST(:o AS uuid)) RETURNING id"),
            {"a": account_id, "w": f"g-{uuid.uuid4().hex[:8]}", "o": org}).scalar_one())


def test_the_enrichment_sweep_skips_an_org_number(granted):
    """T11: the SQL of the sweep, bound to the org, where both rows are visible.
    ``test_wa_enrichment_bound_r8.py`` runs the whole sweep."""
    from gateway.routes.whatsapp.scheduler import LIVE_ACCOUNTS_SQL

    p = granted
    member = _seed_member(p.admin_engine, org=p.org_a, pnid=_pnid(),
                          user="alice@wb1a-a.test")
    org_number = _seed_org_number(p.admin_engine, org=p.org_a, pnid=_pnid())
    ids = {str(r.id) for r in _rows_as(p.app_url, p.org_a, LIVE_ACCOUNTS_SQL)}
    assert member in ids
    assert org_number not in ids


def test_the_enrichment_sweep_skips_a_retired_personal_number(granted):
    """FO-70d: an old whatsmeow row stays 'live', and no driver can serve it."""
    from gateway.routes.whatsapp.scheduler import LIVE_ACCOUNTS_SQL

    p = granted
    cloud = _seed_member(p.admin_engine, org=p.org_a, pnid=_pnid(), user="carol@wb1a-a.test")
    old = _seed_member(p.admin_engine, org=p.org_a, pnid=f"bridge-{uuid.uuid4()}",
                       user="carol@wb1a-a.test", provider="whatsmeow")
    ids = {str(r.id) for r in _rows_as(p.app_url, p.org_a, LIVE_ACCOUNTS_SQL)}
    assert cloud in ids and old not in ids


def test_the_group_job_skips_an_org_number(granted):
    from gateway.routes.whatsapp.automation.groups import STALE_GROUPS_SQL

    p = granted
    member = _seed_member(p.admin_engine, org=p.org_a, pnid=_pnid(),
                          user="alice@wb1a-a.test")
    org_number = _seed_org_number(p.admin_engine, org=p.org_a, pnid=_pnid())
    member_chat = _seed_group_chat(p.admin_engine, org=p.org_a, account_id=member)
    org_chat = _seed_group_chat(p.admin_engine, org=p.org_a, account_id=org_number)
    for acct, chat in ((member, member_chat), (org_number, org_chat)):
        with p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO wa_messages (account_id, chat_id, wa_message_id, direction, "
                "kind, body_text, sent_at, organization_id) VALUES (CAST(:a AS uuid), "
                "CAST(:c AS uuid), :w, 'in', 'text', 'hello', now(), CAST(:o AS uuid))"),
                {"a": acct, "c": chat, "w": _wamid(), "o": p.org_a})
    for acct, want in ((member, [member_chat]), (org_number, [])):
        got = [str(r.id) for r in _rows_as(p.app_url, p.org_a, STALE_GROUPS_SQL,
                                           aid=acct, lim=10, skip=[])]
        assert got == want, acct


async def test_the_graph_forms_skip_the_messages_of_an_org_number(
    granted, app_engine, real_hooks, monkeypatch,  # noqa: F811
):
    from gateway.kb_entities import graph

    p = granted
    _flag(monkeypatch, p.org_a)
    org_pn, mem_pn, w_org, w_mem = _pnid(), _pnid(), _wamid(), _wamid()
    _seed_org_number(p.admin_engine, org=p.org_a, pnid=org_pn)
    _seed_member(p.admin_engine, org=p.org_a, pnid=mem_pn, user="alice@wb1a-a.test")
    raw = _batch([_message_change(org_pn, w_org)], [_message_change(mem_pn, w_mem)])
    assert (await _post(p.app_url, raw)).status_code == 200
    ids = {r.wa_message_id: r.id for r in _admin_all(
        p.admin_engine, "SELECT wa_message_id, id::text AS id FROM wa_messages "
        "WHERE wa_message_id IN (:a, :b)", a=w_org, b=w_mem)}

    phones = {r.s for r in _rows_as(p.app_url, p.org_a, graph._WHATSAPP_PHONES,
                                    org=p.org_a)}
    assert ids[w_mem] in phones
    assert ids[w_org] not in phones, "a graph form reads an org number's message"
    origin = next(f for f in graph.STRUCTURAL_FORMS
                  if (f.relation, f.source_kind, f.target_kind)
                  == ("origin", "task", "whatsapp"))
    assert graph._MEMBER_NUMBER_MESSAGE in origin.select
    _rows_as(p.app_url, p.org_a, origin.select, org=p.org_a)  # it runs
    # T7: the org's calling code still reads every number of the org.
    numbers = {r[0] for r in _rows_as(p.app_url, p.org_a, graph._ORG_NUMBERS_SQL,
                                      org=p.org_a)}
    assert "+910000000001" in numbers


def test_the_connection_list_shows_an_org_number_at_org_scope(granted):
    from acb_auth import UserContext
    from acb_auth.roles import UserRole
    from gateway.routes import integrations_connections as ic

    p = granted
    member = _seed_member(p.admin_engine, org=p.org_b, pnid=_pnid(),
                          user="carol@wb1a-b.test")
    org_number = _seed_org_number(p.admin_engine, org=p.org_b, pnid=_pnid())
    user = UserContext(email="carol@wb1a-b.test", role=UserRole.EMPLOYEE,
                       organization_id=p.org_b)
    rows = {r.id: ic._whatsapp_row(r, user)
            for r in (_rows_as(p.app_url, p.org_b, ic._WHATSAPP_SQL))}
    org_row = rows[uuid.UUID(org_number)]
    assert (org_row.scope, org_row.owner, org_row.setup_href) == ("org", None, None)
    mem_row = rows[uuid.UUID(member)]
    assert (mem_row.scope, mem_row.owner) == ("member", "carol@wb1a-b.test")
    assert mem_row.setup_href is not None


async def test_no_member_route_lists_an_org_number(
    granted, app_engine, real_hooks, monkeypatch,  # noqa: F811
):
    """§6.2: the member routes filter by the session member. A member of the
    same org, and a caller with no email, see no org row."""
    from acb_auth import UserContext
    from acb_auth.roles import UserRole
    from gateway.db import bind_tenant, release_tenant
    from gateway.routes.whatsapp.transport.accounts import list_accounts
    from gateway.routes.whatsapp.transport.chats import list_chats
    from gateway.routes.whatsapp.transport.messages import open_messages

    p = granted
    _flag(monkeypatch, p.org_a)
    pnid, wamid = _pnid(), _wamid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)
    assert (await _post(p.app_url, _batch([_message_change(pnid, wamid)]))).status_code == 200
    msg_id = _admin_one(p.admin_engine, "SELECT id::text AS id FROM wa_messages "
                        "WHERE wa_message_id = :w", w=wamid).id

    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(p.org_a)
        try:
            for email in ("alice@wb1a-a.test", None):
                user = UserContext(email=email, role=UserRole.EMPLOYEE,
                                   organization_id=p.org_a)
                accounts = await list_accounts(user=user)
                assert acct not in {a.id for a in accounts}
                chats = await list_chats(account_id=None, stream=None,
                                         category=None, label=None, limit=200,
                                         user=user)
                assert acct not in {c.account_id for c in chats}
                assert await open_messages(user, [msg_id]) == []
        finally:
            release_tenant(token)


class _Store:
    def encrypt(self, raw: str) -> str:
        return f"enc:{len(raw)}"


async def test_a_member_connect_cannot_claim_an_org_number(
    granted, app_engine, monkeypatch,  # noqa: F811
):
    from acb_common.db import tenant_session
    from acb_llm import key_store
    from gateway.routes.whatsapp.transport.accounts import persist_account

    p = granted
    pnid = _pnid()
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=pnid)
    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())

    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        with pytest.raises(HTTPException) as err:
            async with tenant_session(p.org_a) as db:
                await persist_account(
                    db, user_id="alice@wb1a-a.test", phone_number="+910000000001",
                    phone_number_id=pnid, waba_id=None, display_name="A",
                    credentials={"access_token": "t"}, webhook_verify_token=None,
                    verified_profile={"id": pnid})
    assert err.value.status_code == 409
    rows = _admin_all(p.admin_engine,
                      "SELECT id::text AS id, owner_kind, user_id FROM wa_accounts "
                      "WHERE phone_number_id = :p", p=pnid)
    assert [(r.id, r.owner_kind, r.user_id) for r in rows] == [(acct, "org", None)]


def test_a_member_purge_never_reaches_an_org_number(granted):
    """The purge deletes ``wa_accounts`` by ``lower(user_id)``. An org row has
    none, so its predicate never matches it.

    WB-1b repair: the email is a real member's, and that member's own row
    matches. So the org row stays out for one reason only, its NULL
    ``user_id``, and not because the email matches no row at all."""
    from gateway.routes.admin.members import _CREDENTIAL_CASCADES, _PURGE_DELETES

    assert "wa_event" in _CREDENTIAL_CASCADES["wa_accounts"]
    row = next(r for r in _PURGE_DELETES if r.table == "wa_accounts")
    p = granted
    email = f"purge-{uuid.uuid4().hex[:6]}@wb1a-a.test"
    member = _seed_member(p.admin_engine, org=p.org_a, pnid=_pnid(), user=email)
    acct = _seed_org_number(p.admin_engine, org=p.org_a, pnid=_pnid())
    hit = _rows_as(p.app_url, p.org_a,
                   f"SELECT id::text AS id FROM wa_accounts WHERE {row.where} "
                   "AND id IN (CAST(:a AS uuid), CAST(:m AS uuid))",
                   email=email, a=acct, m=member)
    assert [r.id for r in hit] == [member]


# ── wa-event-retention ──────────────────────────────────────────────────────

async def test_the_sweep_deletes_old_rows_in_each_org_also_for_a_star_flag(
    granted, monkeypatch,
):
    from gateway.routes.whatsapp import org_events

    p = granted
    _flag(monkeypatch, "*")
    acct_a = _seed_org_number(p.admin_engine, org=p.org_a, pnid=_pnid())
    acct_b = _seed_org_number(p.admin_engine, org=p.org_b, pnid=_pnid())
    with p.admin_engine.begin() as c:
        for org, acct in ((p.org_a, acct_a), (p.org_b, acct_b)):
            for age in (15, 13):
                c.execute(text(
                    "INSERT INTO wa_event (organization_id, account_id, event_id, "
                    "kind, received_at) VALUES (CAST(:o AS uuid), CAST(:a AS uuid), "
                    ":e, 'message', now() - make_interval(days => :d))"),
                    {"o": org, "a": acct, "e": f"r:{uuid.uuid4().hex}", "d": age})

    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        deleted = await org_events.sweep_once()

    assert deleted >= 2
    for acct in (acct_a, acct_b):
        ages = [r.d for r in _admin_all(
            p.admin_engine, "SELECT extract(day FROM now() - received_at)::int AS d "
            "FROM wa_event WHERE account_id = CAST(:a AS uuid)", a=acct)]
        assert ages == [13], acct


# ── The migration and the generated phase ───────────────────────────────────

def test_the_owner_check_holds_the_shape_of_a_row(granted):
    p = granted
    bad = (
        ("org", "'x@y.test'", "cloud_api"),     # an org row with a member
        ("member", "NULL", "cloud_api"),         # a member row with no member
        ("org", "NULL", "whatsmeow"),            # an org row off the Cloud API
        ("bot", "'x@y.test'", "cloud_api"),     # an unknown kind
    )
    for kind, user, provider in bad:
        with pytest.raises(IntegrityError), p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO wa_accounts (owner_kind, user_id, phone_number, "
                "phone_number_id, credentials_encrypted, provider, organization_id) "
                f"VALUES (:k, {user}, '+91', :p, 'enc', :pr, CAST(:o AS uuid))"),
                {"k": kind, "p": _pnid(), "pr": provider, "o": p.org_a})


def test_wa_event_has_force_rls_and_one_policy(granted):
    with granted.admin_engine.connect() as c:
        rel = c.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'public.wa_event'::regclass")).one()
        policies = c.execute(text(
            "SELECT policyname, qual IS NOT NULL AS u, with_check IS NOT NULL AS w "
            "FROM pg_policies WHERE policyname <> 'r8_owner_parity' AND tablename = 'wa_event'")).all()
    assert tuple(rel) == (True, True)
    assert [(r.policyname, r.u, r.w) for r in policies] == [
        ("wa_event_tenant_isolation", True, True)]


def test_wa_event_is_tenant_scoped_in_the_generator_and_the_policy_phase():
    import importlib.util
    import sys

    path = _ROOT / "scripts" / "gen_tenant_migration.py"
    spec = importlib.util.spec_from_file_location("gen_tenant_migration", path)
    gen = importlib.util.module_from_spec(spec)
    sys.modules["gen_tenant_migration"] = gen
    spec.loader.exec_module(gen)
    assert "wa_event" in gen.discover_tables()
    assert "wa_event" not in gen.EXEMPT
    policies = (_ROOT / "infra" / "postgres" / "generated" / "04_policies.sql").read_text(
        encoding="utf-8")
    assert "ALTER TABLE wa_event FORCE  ROW LEVEL SECURITY" in policies


def test_the_migration_is_expand_only():
    sql = _migration().read_text(encoding="utf-8")
    assert "SET lock_timeout" in sql
    assert "DROP TABLE" not in sql and "DROP COLUMN" not in sql
    assert "RENAME" not in sql
    assert "NOT VALID" in sql and "VALIDATE CONSTRAINT" in sql
