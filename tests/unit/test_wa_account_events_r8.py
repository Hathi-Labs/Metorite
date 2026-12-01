"""WS-WB WB-1b — the account events of an org number and the verified connect (R8).

Spec: ``project-docs/specs/whatsapp_bots.md`` §6.3, §9.7 and §14.3 (WB-1b).
Task 4634.

This suite runs the REAL webhook route, the REAL org connect and the REAL
resolver against the phase-4 catalog of ``test_h3_rls_promotion_rehearsal``, as
its NOSUPERUSER NOBYPASSRLS role ``acb_app_h3rls``. Meta is a fake: no test
here calls an outside service.

R7 fences named here:

* ``wa-account-resolver``: the resolver answers only a verified org row. A
  member row and an unverified org row never answer, also with a verified
  time on the member row.
* ``wa-account-event-org``: an account event reaches the org of its verified
  account id, and no other org sees its ledger row or its state.
* ``wa-account-one-org``: an account id that two orgs hold resolves to none,
  and the event writes nothing.
* ``wa-account-order``: an event that comes late changes no newer state, for
  the account state, the quality event and the template status.
* ``wa-account-dark``: with the flag off, an account event writes nothing, and
  the org connect refuses with 403.
* ``wa-org-connect``: the connect saves a verified org row after Meta lists
  the number. A second org gets 409 ``waba_claimed``, also when two connects
  run at once in two real transactions. Without the lock, both would win.
* ``wa-contact-user-id``: a contact with no phone is one row for each user id.
* the migration: the columns, the CHECKs, the UNIQUE and the grants.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=5 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_account_events_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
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
_SECRET = "wb-1b-r8-app-secret"
_FNS = ("public.wa_account_for_phone_number_id(text)",
        "public.wa_org_accounts_for_waba_id(text)")


def _migration() -> Path:
    """The WB-1b migration, found by CONTENT and never by number (R1)."""
    hits = [
        p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
        if "CREATE OR REPLACE FUNCTION public.wa_org_accounts_for_waba_id"
        in p.read_text(encoding="utf-8")
    ]
    assert len(hits) == 1, f"expected one WB-1b migration, found {hits}"
    return hits[0]


@pytest.fixture(scope="module")
def granted(promoted):  # noqa: F811
    """The resolvers go to ``acb_app`` only. The rehearsal role has a
    suite-private name, so it gets the same grant here, as the superuser."""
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


# ── Seeds and reads, as the superuser ───────────────────────────────────────

def _digits(n: int = 15) -> str:
    return str(uuid.uuid4().int)[:n]


def _seed(admin_engine, *, org: str, waba: str, kind: str = "org",
          verified: bool = True, phone: str = "+91 98765 43210",
          user: str | None = None) -> str:
    with admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO wa_accounts (owner_kind, user_id, phone_number, "
            "phone_number_id, waba_id, credentials_encrypted, provider, "
            "sync_status, organization_id, waba_verified_at) VALUES (:k, :u, "
            ":ph, :p, :w, 'enc', 'cloud_api', 'live', CAST(:o AS uuid), "
            "CASE WHEN :v THEN now() END) RETURNING id"),
            {"k": kind, "u": user if kind == "member" else None, "ph": phone,
             "p": _digits(), "w": waba, "o": org, "v": verified}).scalar_one())


def _seed_template(admin_engine, *, org: str, account: str, name: str) -> str:
    with admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO wa_templates (account_id, name, language, body, "
            "meta_status, organization_id) VALUES (CAST(:a AS uuid), :n, 'en_US', "
            "'hi', 'pending', CAST(:o AS uuid)) RETURNING id"),
            {"a": account, "n": name, "o": org}).scalar_one())


def _one(admin_engine, sql: str, **params):
    with admin_engine.connect() as c:
        return c.execute(text(sql), params).first()


def _all(admin_engine, sql: str, **params):
    with admin_engine.connect() as c:
        return c.execute(text(sql), params).all()


def _state(admin_engine, account: str):
    return _one(admin_engine,
                "SELECT account_state, account_state_at, quality_event, "
                "quality_event_at FROM wa_accounts WHERE id = CAST(:a AS uuid)",
                a=account)


def _ledger(admin_engine, org: str, kind: str | None = None):
    sql = ("SELECT account_id::text AS a, kind, state, error_code FROM wa_event "
           "WHERE organization_id = CAST(:o AS uuid)")
    if kind:
        sql += " AND kind = :k"
    return _all(admin_engine, sql + " ORDER BY received_at, event_id", o=org, k=kind)


def _app_rows(app_url, tenant: str | None, sql: str, **params) -> list:
    eng = create_engine(app_url, future=True)
    try:
        with eng.connect() as c, c.begin():
            if tenant is not None:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                          {"o": tenant})
            return c.execute(text(sql), params).all()
    finally:
        eng.dispose()


def _assert_non_priv(app_eng) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role, so RLS is bypassed")


# ── The bodies Meta sends (field names [V] in §17 of the spec) ──────────────

_T0 = 1_790_000_000


def _account_update(waba: str, at: int, event: str = "DISABLED_UPDATE",
                    ban: str | None = "DISABLE", **extra) -> dict:
    value = {"event": event, **extra}
    if ban is not None:
        value["ban_info"] = {"waba_ban_state": ban, "waba_ban_date": "May 1, 2026"}
    return {"id": waba, "time": at,
            "changes": [{"field": "account_update", "value": value}]}


def _quality(waba: str, at: int, event: str, display: str = "919876543210") -> dict:
    return {"id": waba, "time": at, "changes": [{
        "field": "phone_number_quality_update",
        "value": {"display_phone_number": display, "event": event,
                  "current_limit": "TIER_UNLIMITED"}}]}


def _template(waba: str, at: int, event: str, name: str) -> dict:
    return {"id": waba, "time": at, "changes": [{
        "field": "message_template_status_update",
        "value": {"event": event, "message_template_id": 1689556908129832,
                  "message_template_name": name,
                  "message_template_language": "en_US", "reason": "NONE"}}]}


def _body(*entries: dict) -> bytes:
    return json.dumps({"object": "whatsapp_business_account",
                       "entry": list(entries)}).encode("utf-8")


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


# ── wa-account-resolver ─────────────────────────────────────────────────────

def test_the_resolver_answers_only_a_verified_org_row(granted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    p = granted
    waba = _digits()
    # A member row with the same account id, and even a verified time on it.
    _seed(p.admin_engine, org=p.org_b, waba=waba, kind="member",
          user="mallory@wb1b-b.test", verified=True)
    unverified = _seed(p.admin_engine, org=p.org_a, waba=waba, verified=False)
    sql = "SELECT account_id::text AS a, organization_id::text AS o " \
          "FROM public.wa_org_accounts_for_waba_id(:w)"
    assert _app_rows(p.app_url, None, sql, w=waba) == []

    verified = _seed(p.admin_engine, org=p.org_a, waba=waba)
    for tenant in (None, "", p.org_b):
        rows = _app_rows(p.app_url, tenant, sql, w=waba)
        assert [(r.a, r.o) for r in rows] == [(verified, p.org_a)], tenant
    assert unverified != verified
    assert _app_rows(p.app_url, None, sql, w="") == []


# ── wa-account-event-org ────────────────────────────────────────────────────

async def test_an_account_event_reaches_the_org_of_its_verified_account_id(
    granted, app_engine, monkeypatch,  # noqa: F811
):
    p = granted
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    waba_a, waba_b = _digits(), _digits()
    acct_a = _seed(p.admin_engine, org=p.org_a, waba=waba_a)
    acct_b = _seed(p.admin_engine, org=p.org_b, waba=waba_b)
    before_b = len(_ledger(p.admin_engine, p.org_b))

    resp = await _post(p.app_url, _body(_account_update(waba_a, _T0)))

    assert resp.status_code == 200, resp.text
    assert _state(p.admin_engine, acct_a).account_state == "disabled"
    assert _state(p.admin_engine, acct_b).account_state is None
    rows = [r for r in _ledger(p.admin_engine, p.org_a, "account")]
    assert [(r.a, r.state, r.error_code) for r in rows][-1] == (None, "done", None)
    assert len(_ledger(p.admin_engine, p.org_b)) == before_b
    # Org B, bound, sees neither the ledger row nor the state of org A.
    seen = _app_rows(p.app_url, p.org_b,
                     "SELECT count(*) AS n FROM wa_event WHERE kind = 'account' "
                     "AND organization_id = CAST(:o AS uuid)", o=p.org_a)
    assert seen[0].n == 0
    assert _app_rows(p.app_url, p.org_b,
                     "SELECT id FROM wa_accounts WHERE id = CAST(:a AS uuid)",
                     a=acct_a) == []
    # A replay writes no second ledger row.
    again = await _post(p.app_url, _body(_account_update(waba_a, _T0)))
    assert again.status_code == 200
    assert len(_ledger(p.admin_engine, p.org_a, "account")) == len(rows)


async def test_an_event_that_names_a_number_changes_only_that_number(
    granted, monkeypatch,
):
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    one = _seed(p.admin_engine, org=p.org_a, waba=waba, phone="+91 98765 43210")
    two = _seed(p.admin_engine, org=p.org_a, waba=waba, phone="+91 91234 56789")

    resp = await _post(p.app_url, _body(_quality(waba, _T0, "THROUGHPUT_UPGRADE",
                                                 display="919123456789")))

    assert resp.status_code == 200, resp.text
    assert _state(p.admin_engine, two).quality_event == "THROUGHPUT_UPGRADE"
    assert _state(p.admin_engine, one).quality_event is None
    last = _ledger(p.admin_engine, p.org_a, "quality")[-1]
    assert (last.a, last.state) == (two, "done")


async def test_an_unverified_account_id_never_resolves(granted, monkeypatch):
    p = granted
    _flag(monkeypatch, "*")
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba, verified=False)
    member = _seed(p.admin_engine, org=p.org_b, waba=waba, kind="member",
                   user="m@wb1b-b.test")
    before = (len(_ledger(p.admin_engine, p.org_a)), len(_ledger(p.admin_engine, p.org_b)))

    resp = await _post(p.app_url, _body(_account_update(waba, _T0)))

    assert resp.status_code == 200, resp.text
    assert _state(p.admin_engine, acct).account_state is None
    assert _state(p.admin_engine, member).account_state is None
    assert (len(_ledger(p.admin_engine, p.org_a)),
            len(_ledger(p.admin_engine, p.org_b))) == before


# ── wa-account-one-org ──────────────────────────────────────────────────────

async def test_an_account_id_of_two_orgs_resolves_to_none(granted, monkeypatch):
    """Seeded past the connect, as a broken state would be. The webhook drops
    the event and writes nothing in either org."""
    p = granted
    _flag(monkeypatch, "*")
    waba = _digits()
    acct_a = _seed(p.admin_engine, org=p.org_a, waba=waba)
    acct_b = _seed(p.admin_engine, org=p.org_b, waba=waba)
    before = (len(_ledger(p.admin_engine, p.org_a)), len(_ledger(p.admin_engine, p.org_b)))

    resp = await _post(p.app_url, _body(_account_update(waba, _T0)))

    assert resp.status_code == 200, resp.text
    assert _state(p.admin_engine, acct_a).account_state is None
    assert _state(p.admin_engine, acct_b).account_state is None
    assert (len(_ledger(p.admin_engine, p.org_a)),
            len(_ledger(p.admin_engine, p.org_b))) == before


# ── wa-account-order ────────────────────────────────────────────────────────

async def test_a_late_event_changes_no_newer_state(granted, monkeypatch):
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)
    name = f"t_{uuid.uuid4().hex[:8]}"
    tpl = _seed_template(p.admin_engine, org=p.org_a, account=acct, name=name)

    # The newer events first, then the older ones in a second batch.
    newer = _body(_account_update(waba, _T0 + 100, ban="DISABLE"),
                  _quality(waba, _T0 + 100, "THROUGHPUT_UPGRADE"),
                  _template(waba, _T0 + 100, "REJECTED", name))
    older = _body(_account_update(waba, _T0, ban="REINSTATE"),
                  _quality(waba, _T0, "ONBOARDING"),
                  _template(waba, _T0, "APPROVED", name))
    assert (await _post(p.app_url, newer)).status_code == 200
    assert (await _post(p.app_url, older)).status_code == 200

    state = _state(p.admin_engine, acct)
    assert (state.account_state, state.quality_event) == ("disabled", "THROUGHPUT_UPGRADE")
    assert int(state.account_state_at.timestamp()) == _T0 + 100
    tpl_row = _one(p.admin_engine, "SELECT meta_status, meta_status_at FROM wa_templates "
                   "WHERE id = CAST(:t AS uuid)", t=tpl)
    assert tpl_row.meta_status == "rejected"
    assert int(tpl_row.meta_status_at.timestamp()) == _T0 + 100
    late = [r for r in _ledger(p.admin_engine, p.org_a)
            if r.error_code == "stale_or_no_row"]
    assert {r.kind for r in late} >= {"account", "quality", "template"}

    # A newer event still moves each state.
    newest = _body(_account_update(waba, _T0 + 200, ban="REINSTATE"),
                   _template(waba, _T0 + 200, "REINSTATED", name))
    assert (await _post(p.app_url, newest)).status_code == 200
    assert _state(p.admin_engine, acct).account_state == "active"
    assert _one(p.admin_engine, "SELECT meta_status FROM wa_templates "
                "WHERE id = CAST(:t AS uuid)", t=tpl).meta_status == "approved"


async def test_an_unknown_shape_writes_no_state(granted, monkeypatch):
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)
    bad = _body(
        _account_update(waba, _T0, ban="SOMETHING_NEW"),
        _account_update(waba, _T0 + 1, event="ACCOUNT_VIOLATION", ban=None),
        {"id": waba, "changes": [{"field": "account_update",
                                  "value": {"event": "ACCOUNT_DELETED"}}]},
        # F4: a time that str.isdigit takes and int() refuses.
        {"id": waba, "time": "\u00b2", "changes": [{
            "field": "account_update", "value": {"event": "ACCOUNT_DELETED"}}]},
        # F4: a NUL byte in a template name, which Postgres refuses.
        _template(waba, _T0 + 3, "APPROVED", "bad\u0000name"),
    )

    resp = await _post(p.app_url, bad)

    assert resp.status_code == 200, resp.text
    assert _state(p.admin_engine, acct).account_state is None
    codes = sorted(r.error_code for r in _ledger(p.admin_engine, p.org_a, "account")
                   if r.state == "ignored")
    assert {"unknown_shape", "no_state", "no_event_time"} <= set(codes)
    assert codes.count("no_event_time") == 2, codes
    tpl = [r for r in _ledger(p.admin_engine, p.org_a, "template")
           if r.error_code == "unknown_shape"]
    assert tpl, "the NUL template name did not end as an unknown shape"


# ── A partner event names its account in waba_info (F1) ─────────────────────

def _partner(entry_id: str, waba: str, at: int, event: str) -> dict:
    """The shape of Meta's partner examples: entry.id is the partner's
    business id, and waba_info.waba_id is the account (read 2026-12-01)."""
    return {"id": entry_id, "time": at, "changes": [{
        "field": "account_update",
        "value": {"event": event, "waba_info": {
            "waba_id": waba, "owner_business_id": "2329417887457253",
            "partner_app_id": "869361281603019"}}}]}


async def test_a_partner_event_reaches_the_org_of_its_waba_info_account(
    granted, monkeypatch,
):
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)

    raw = _body(_partner("2949482758682047", waba, _T0, "PARTNER_REMOVED"))
    resp = await _post(p.app_url, raw)

    assert resp.status_code == 200, resp.text
    assert _state(p.admin_engine, acct).account_state == "disconnected"
    last = _ledger(p.admin_engine, p.org_a, "account")[-1]
    assert (last.state, last.error_code) == ("done", None)


async def test_a_partner_event_never_reaches_the_org_of_its_entry_id(
    granted, monkeypatch,
):
    """entry.id is a VERIFIED account of one org, and waba_info names the
    account of the other org. The rule: a value with waba_info routes by
    waba_info only. So the org of entry.id gets nothing, both ways round."""
    p = granted
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    waba_a, waba_b = _digits(), _digits()
    acct_a = _seed(p.admin_engine, org=p.org_a, waba=waba_a)
    acct_b = _seed(p.admin_engine, org=p.org_b, waba=waba_b)
    before_b = len(_ledger(p.admin_engine, p.org_b))

    raw = _body(_partner(waba_b, waba_a, _T0, "PARTNER_APP_UNINSTALLED"))
    assert (await _post(p.app_url, raw)).status_code == 200

    assert _state(p.admin_engine, acct_a).account_state == "disconnected"
    assert _state(p.admin_engine, acct_b).account_state is None
    assert len(_ledger(p.admin_engine, p.org_b)) == before_b
    before_a = len(_ledger(p.admin_engine, p.org_a))

    raw = _body(_partner(waba_a, waba_b, _T0 + 10, "PARTNER_APP_UNINSTALLED"))
    assert (await _post(p.app_url, raw)).status_code == 200

    assert _state(p.admin_engine, acct_b).account_state == "disconnected"
    assert int(_state(p.admin_engine, acct_a).account_state_at.timestamp()) == _T0
    assert len(_ledger(p.admin_engine, p.org_a)) == before_a


async def test_a_change_with_a_list_or_object_field_never_fails_the_batch(
    granted, monkeypatch,
):
    """F3: a signed body that mixes a member message with a change whose
    field is a list or an object answers 200, and the message lands."""
    p = granted
    _flag(monkeypatch, "*")
    pnid, wamid = _digits(), f"wamid.{uuid.uuid4().hex[:12]}"
    member = _seed(p.admin_engine, org=p.org_a, waba=_digits(), kind="member",
                   user="mixed@wb1b-a.test")
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_accounts SET phone_number_id = :p "
                       "WHERE id = CAST(:a AS uuid)"), {"p": pnid, "a": member})
    message = {"field": "messages", "value": {
        "metadata": {"display_phone_number": "91", "phone_number_id": pnid},
        "contacts": [{"profile": {"name": "R"}, "wa_id": "919990000001"}],
        "messages": [{"from": "919990000001", "id": wamid, "timestamp": "1790000000",
                      "type": "text", "text": {"body": "hi"}}]}}
    raw = _body({"id": _digits(), "time": _T0, "changes": [
        message,
        {"field": ["account_update"], "value": {"event": "ACCOUNT_DELETED"}},
        {"field": {"x": 1}, "value": {"event": "ACCOUNT_DELETED"}},
    ]})

    resp = await _post(p.app_url, raw)

    assert resp.status_code == 200, resp.text
    assert _one(p.admin_engine, "SELECT 1 AS x FROM wa_messages WHERE wa_message_id = :w",
                w=wamid) is not None


async def test_a_template_language_matches_in_one_form(granted, monkeypatch):
    """F2: Meta sends en-US, a row can hold en_US or en-US. Both match."""
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)
    under = f"u_{uuid.uuid4().hex[:8]}"
    dash = f"d_{uuid.uuid4().hex[:8]}"
    t_under = _seed_template(p.admin_engine, org=p.org_a, account=acct, name=under)
    t_dash = _seed_template(p.admin_engine, org=p.org_a, account=acct, name=dash)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_templates SET language = 'en-US' "
                       "WHERE id = CAST(:t AS uuid)"), {"t": t_dash})

    def _tpl(name: str, language: str) -> dict:
        body = _template(waba, _T0, "APPROVED", name)
        body["changes"][0]["value"]["message_template_language"] = language
        return body

    resp = await _post(p.app_url, _body(_tpl(under, "en-US"), _tpl(dash, "en_US")))

    assert resp.status_code == 200, resp.text
    for tpl in (t_under, t_dash):
        assert _one(p.admin_engine, "SELECT meta_status FROM wa_templates "
                    "WHERE id = CAST(:t AS uuid)", t=tpl).meta_status == "approved"


# ── wa-account-dark ─────────────────────────────────────────────────────────

async def test_with_the_flag_off_an_account_event_writes_nothing(granted):
    p = granted
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)
    before = len(_ledger(p.admin_engine, p.org_a))

    resp = await _post(p.app_url, _body(_account_update(waba, _T0)))

    assert resp.status_code == 200, resp.text
    assert _state(p.admin_engine, acct).account_state is None
    assert len(_ledger(p.admin_engine, p.org_a)) == before


# ── wa-org-connect ──────────────────────────────────────────────────────────

class _Store:
    def encrypt(self, raw: str) -> str:
        return f"enc:{len(raw)}"


@pytest.fixture()
def meta(monkeypatch: pytest.MonkeyPatch) -> dict:
    """A fake Meta. ``numbers[waba]`` is the list of the account. No test of
    this file reaches Meta, and the connect never starts a history sync."""
    from acb_llm import key_store
    from gateway.routes.whatsapp.transport import accounts, connect

    state: dict = {"numbers": {}, "calls": []}

    async def _verify(pnid: str, creds: dict) -> dict:
        state["calls"].append(("verify", pnid))
        return {"id": pnid, "display_phone_number": "+91 98765 00000",
                "verified_name": "Hathi Labs"}

    async def _list(waba: str, token: str, gv: str) -> list:
        state["calls"].append(("list", waba))
        return [{"id": n} for n in state["numbers"].get(waba, [])]

    async def _never(*_a, **_k):
        raise AssertionError("the org connect called a coexistence step")

    monkeypatch.setattr(accounts, "verify_cloud_number", _verify)
    monkeypatch.setattr(connect, "list_waba_phone_numbers", _list)
    monkeypatch.setattr(connect, "start_history_sync", _never)
    monkeypatch.setattr(connect, "request_app_data_sync", _never)
    monkeypatch.setattr(connect, "subscribe_app_to_waba", _never)
    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    return state


def _admin(email: str, org: str, perms: tuple[str, ...] = ("integrations:manage",)):
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(perms)), organization_id=org)


async def _bound_connect(org: str, waba: str, pnid: str):
    """The REAL route function, bound to *org* as the request middleware binds.
    The caller holds the engine scope."""
    from gateway.db import bind_tenant, release_tenant
    from gateway.routes.whatsapp.org_numbers import OrgNumberConnect, connect_org_number

    token = bind_tenant(org)
    try:
        return await connect_org_number(
            OrgNumberConnect(phone_number_id=pnid, waba_id=waba,
                             access_token="test-token"),
            user=_admin(f"admin@{org[:8]}.test", org))
    finally:
        release_tenant(token)


async def _connect(app_url, org: str, waba: str, pnid: str):
    async with tenant_engine_scope(app_url.render_as_string(hide_password=False)):
        return await _bound_connect(org, waba, pnid)


async def test_the_connect_saves_a_verified_org_row_and_a_second_org_gets_409(
    granted, meta, monkeypatch,
):
    p = granted
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    waba, pa, pb = _digits(), _digits(), _digits()
    meta["numbers"][waba] = [pa, pb]

    out = await _connect(p.app_url, p.org_a, waba, pa)

    row = _one(p.admin_engine,
               "SELECT organization_id::text AS o, owner_kind, user_id, is_default, "
               "waba_id, waba_verified_at, history_sync_state "
               "FROM wa_accounts WHERE id = CAST(:a AS uuid)", a=out.account_id)
    assert (row.o, row.owner_kind, row.user_id, row.is_default, row.waba_id) == (
        p.org_a, "org", None, False, waba)
    assert row.waba_verified_at is not None and row.history_sync_state is None
    assert out.waba_verified is True

    with pytest.raises(HTTPException) as err:
        await _connect(p.app_url, p.org_b, waba, pb)
    assert err.value.status_code == 409
    assert err.value.detail["code"] == "waba_claimed"
    assert _all(p.admin_engine, "SELECT id FROM wa_accounts WHERE phone_number_id = :p",
                p=pb) == []
    # The same org may add a second number of its own account.
    pc = _digits()
    meta["numbers"][waba].append(pc)
    second = await _connect(p.app_url, p.org_a, waba, pc)
    assert second.account_id != out.account_id


async def test_the_connect_refuses_a_number_that_meta_does_not_list(
    granted, meta, monkeypatch,
):
    p = granted
    _flag(monkeypatch, p.org_a)
    waba, pnid = _digits(), _digits()
    meta["numbers"][waba] = [_digits()]

    with pytest.raises(HTTPException) as err:
        await _connect(p.app_url, p.org_a, waba, pnid)

    assert err.value.status_code == 400
    assert _all(p.admin_engine, "SELECT id FROM wa_accounts WHERE phone_number_id = :p",
                p=pnid) == []


async def test_with_the_flag_off_the_connect_refuses(granted, meta):
    p = granted
    waba, pnid = _digits(), _digits()
    meta["numbers"][waba] = [pnid]

    with pytest.raises(HTTPException) as err:
        await _connect(p.app_url, p.org_a, waba, pnid)

    assert err.value.status_code == 403
    assert meta["calls"] == [], "the dark connect called Meta"


async def test_the_connect_needs_the_org_connection_right():
    """The route carries ``require_permission('integrations:manage')``. A
    member without the right gets 403 from it, and an admin passes."""
    from gateway.routes.whatsapp.core import router

    route = next(r for r in router.routes
                 if getattr(r, "path", "") == "/whatsapp/org/numbers")
    checks = [d.dependency for d in route.dependencies
              if "require_permission" in getattr(d.dependency, "__qualname__", "")]
    assert len(checks) == 1
    org = str(uuid.uuid4())
    with pytest.raises(HTTPException) as err:
        await checks[0](user=_admin("m@wb1b.test", org, perms=("feature:whatsapp",)))
    assert err.value.status_code == 403
    assert await checks[0](user=_admin("a@wb1b.test", org)) is not None


async def test_the_connect_fails_closed_when_the_resolver_cannot_see(
    granted, meta, monkeypatch,
):
    """F5: with the definer policy gone, the resolver answers no row for every
    account, so the claim read would read "unclaimed". The check after the
    insert sees no new row, answers 503 and rolls the insert back. Org A's
    verified claim then still stands alone."""
    p = granted
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    waba, pa, pb = _digits(), _digits(), _digits()
    meta["numbers"][waba] = [pa, pb]
    await _connect(p.app_url, p.org_a, waba, pa)

    with p.admin_engine.begin() as c:
        c.execute(text("DROP POLICY wa_accounts_definer_read ON public.wa_accounts"))
    try:
        with pytest.raises(HTTPException) as err:
            await _connect(p.app_url, p.org_b, waba, pb)
    finally:
        with p.admin_engine.begin() as c:
            c.execute(text(
                "CREATE POLICY wa_accounts_definer_read ON public.wa_accounts "
                "AS PERMISSIVE FOR SELECT TO acb_definer USING (true)"))
    assert err.value.status_code == 503
    assert err.value.detail["code"] == "resolver_blind"
    assert _all(p.admin_engine, "SELECT id FROM wa_accounts WHERE phone_number_id = :p",
                p=pb) == []
    assert _verified_orgs(p.admin_engine, waba) == 1


async def _race(p, meta, monkeypatch, *, lock: bool):
    """Two orgs connect two numbers of one account at once, in two real
    transactions.

    With the lock: each save holds its transaction open for one second. The
    second connect waits on the lock, so it reads the claims after the first
    commit, whatever the timing.

    Without the lock (the mutation): a barrier holds each connect after its
    claim read and before its save, until both have read. So both read
    "unclaimed" before either commits, whatever the timing (verify R1). The
    check after the save is a no-op in that run only, because it would see
    the other org's row once that row commits, and the race it tests is the
    claim read.
    """
    from gateway.routes.whatsapp import org_numbers
    from gateway.routes.whatsapp.transport import accounts

    real = accounts.persist_account
    barrier = asyncio.Barrier(2)

    async def _slow(*args, **kwargs):
        row = await real(*args, **kwargs)
        await asyncio.sleep(1.0)
        return row

    async def _together(*args, **kwargs):
        await asyncio.wait_for(barrier.wait(), timeout=20)
        return await real(*args, **kwargs)

    async def _no_check(*_a, **_k) -> None:
        return None

    if lock:
        monkeypatch.setattr(accounts, "persist_account", _slow)
    else:
        monkeypatch.setattr(accounts, "persist_account", _together)
        monkeypatch.setattr(org_numbers, "_LOCK_SQL", "SELECT CAST(:key AS text)")
        monkeypatch.setattr(org_numbers, "assert_resolver_sees", _no_check)
    waba, pa, pb = _digits(), _digits(), _digits()
    meta["numbers"][waba] = [pa, pb]

    async def _second() -> object:
        await asyncio.sleep(0.005)
        return await _bound_connect(p.org_b, waba, pb)

    async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
        results = await asyncio.gather(
            _bound_connect(p.org_a, waba, pa), _second(), return_exceptions=True)
    return waba, results


def _verified_orgs(admin_engine, waba: str) -> int:
    return len(_all(admin_engine, "SELECT DISTINCT organization_id FROM wa_accounts "
                    "WHERE waba_id = :w AND waba_verified_at IS NOT NULL", w=waba))


async def test_two_connects_at_once_give_one_org_the_account(
    granted, meta, monkeypatch,
):
    p = granted
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")

    waba, results = await _race(p, meta, monkeypatch, lock=True)

    wins = [r for r in results if not isinstance(r, BaseException)]
    losses = [r for r in results if isinstance(r, HTTPException)]
    assert len(wins) == 1 and len(losses) == 1, results
    assert losses[0].status_code == 409
    assert _verified_orgs(p.admin_engine, waba) == 1


async def test_without_the_lock_two_connects_at_once_would_both_win(
    granted, meta, monkeypatch,
):
    """The mutation: the lock is what makes the test above pass."""
    p = granted
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")

    waba, results = await _race(p, meta, monkeypatch, lock=False)

    assert not any(isinstance(r, BaseException) for r in results), results
    assert _verified_orgs(p.admin_engine, waba) == 2


# ── wa-contact-user-id ──────────────────────────────────────────────────────

async def test_a_contact_with_no_phone_is_one_row_for_each_user_id(
    granted, monkeypatch,
):
    p = granted
    _flag(monkeypatch, p.org_a)
    pnid = _digits()
    with p.admin_engine.begin() as c:
        acct = str(c.execute(text(
            "INSERT INTO wa_accounts (owner_kind, phone_number, phone_number_id, "
            "credentials_encrypted, provider, sync_status, organization_id) "
            "VALUES ('org', '+91', :p, 'enc', 'cloud_api', 'live', "
            "CAST(:o AS uuid)) RETURNING id"), {"p": pnid, "o": p.org_a}).scalar_one())
    bsuid = f"IN.{uuid.uuid4().int % 10**18}"

    def _msg(name: str) -> dict:
        return {"field": "messages", "value": {
            "metadata": {"display_phone_number": "91", "phone_number_id": pnid},
            "contacts": [{"profile": {"name": name}, "user_id": bsuid}],
            "messages": [{"from_user_id": bsuid, "id": f"wamid.{uuid.uuid4().hex}",
                          "timestamp": "1790000000", "type": "text",
                          "text": {"body": "hi"}}]}}

    for name in ("Sheena", "Sheena N"):
        raw = _body({"id": "WABA", "changes": [_msg(name)]})
        assert (await _post(p.app_url, raw)).status_code == 200

    rows = _all(p.admin_engine, "SELECT phone_number, provider_user_id, display_name "
                "FROM wa_contacts WHERE account_id = CAST(:a AS uuid)", a=acct)
    assert [(r.phone_number, r.provider_user_id, r.display_name) for r in rows] == [
        (None, bsuid, "Sheena N")]
    sender = _all(p.admin_engine, "SELECT sender FROM wa_messages "
                  "WHERE account_id = CAST(:a AS uuid)", a=acct)
    assert len(sender) == 2


# ── The migration ───────────────────────────────────────────────────────────

def test_the_contact_checks_hold(granted):
    p = granted
    acct = _seed(p.admin_engine, org=p.org_a, waba=_digits())
    with pytest.raises(IntegrityError), p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO wa_contacts (account_id, phone_number, provider_user_id, "
            "organization_id) VALUES (CAST(:a AS uuid), NULL, NULL, CAST(:o AS uuid))"),
            {"a": acct, "o": p.org_a})
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO wa_contacts (account_id, phone_number, provider_user_id, "
            "organization_id) VALUES (CAST(:a AS uuid), NULL, 'IN.1', CAST(:o AS uuid))"),
            {"a": acct, "o": p.org_a})
    with pytest.raises(IntegrityError), p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO wa_contacts (account_id, phone_number, provider_user_id, "
            "organization_id) VALUES (CAST(:a AS uuid), NULL, 'IN.1', CAST(:o AS uuid))"),
            {"a": acct, "o": p.org_a})
    with pytest.raises(IntegrityError), p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_accounts SET account_state = 'gone' "
                       "WHERE id = CAST(:a AS uuid)"), {"a": acct})


def test_the_resolver_is_narrow(granted):
    with granted.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT pg_get_userbyid(p.proowner) AS owner, p.prosecdef, p.proconfig, "
            "has_function_privilege('public', p.oid, 'EXECUTE') AS pub "
            "FROM pg_proc p WHERE p.oid = "
            "'public.wa_org_accounts_for_waba_id(text)'::regprocedure")).one()
        create = c.execute(text(
            "SELECT has_schema_privilege('acb_definer', 'public', 'CREATE')")).scalar()
    assert (row.owner, row.prosecdef, row.pub) == ("acb_definer", True, False)
    assert row.proconfig == ["search_path=pg_catalog, pg_temp"]
    assert create is False


def test_the_migration_is_expand_only():
    sql = _migration().read_text(encoding="utf-8")
    code = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    assert "SET lock_timeout" in code
    assert "DROP TABLE" not in code and "DROP COLUMN" not in code
    assert "RENAME" not in code and "SET NOT NULL" not in code
    assert "NOT VALID" in code and "VALIDATE CONSTRAINT" in code
    assert "smb_app_data" not in code


# ── A claim lapses (review 2) ───────────────────────────────────────────────

def _now() -> int:
    import time

    return int(time.time())


def _claim(admin_engine, account: str):
    return _one(admin_engine, "SELECT waba_verified_at, account_state FROM wa_accounts "
                "WHERE id = CAST(:a AS uuid)", a=account)


async def test_a_lapse_ends_the_claim_and_another_org_may_verify(
    granted, meta, monkeypatch,
):
    p = granted
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    waba, pa, pb = _digits(), _digits(), _digits()
    meta["numbers"][waba] = [pa, pb]
    first = await _connect(p.app_url, p.org_a, waba, pa)
    assert _claim(p.admin_engine, first.account_id).account_state is None

    raw = _body(_partner("2949482758682047", waba, _now() + 100, "PARTNER_REMOVED"))
    assert (await _post(p.app_url, raw)).status_code == 200

    row = _claim(p.admin_engine, first.account_id)
    assert (row.waba_verified_at, row.account_state) == (None, "disconnected")
    # Org A gets no further event of the account.
    before = len(_ledger(p.admin_engine, p.org_a))
    raw = _body(_account_update(waba, _now() + 200, ban="REINSTATE"))
    assert (await _post(p.app_url, raw)).status_code == 200
    assert len(_ledger(p.admin_engine, p.org_a)) == before
    # Another org verifies the account with another number.
    second = await _connect(p.app_url, p.org_b, waba, pb)
    assert _verified_orgs(p.admin_engine, waba) == 1
    assert _claim(p.admin_engine, second.account_id).waba_verified_at is not None


async def test_the_lapsed_org_verifies_its_own_number_again_and_no_other_org_takes_it(
    granted, meta, monkeypatch,
):
    p = granted
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    waba, pa = _digits(), _digits()
    meta["numbers"][waba] = [pa]
    first = await _connect(p.app_url, p.org_a, waba, pa)
    raw = _body(_account_update(waba, _now() + 100, event="ACCOUNT_DELETED", ban=None))
    assert (await _post(p.app_url, raw)).status_code == 200
    assert _claim(p.admin_engine, first.account_id).waba_verified_at is None

    # Org B cannot take the SAME number: the index of migration 230 holds.
    with pytest.raises(HTTPException) as err:
        await _connect(p.app_url, p.org_b, waba, pa)
    assert err.value.status_code == 409 and err.value.detail == "Number already connected"

    again = await _connect(p.app_url, p.org_a, waba, pa)
    assert again.account_id == first.account_id
    row = _claim(p.admin_engine, first.account_id)
    assert (row.waba_verified_at is not None, row.account_state) == (True, None)


async def test_a_late_lapse_never_undoes_a_newer_connect(granted, meta, monkeypatch):
    p = granted
    _flag(monkeypatch, p.org_a)
    waba, pa = _digits(), _digits()
    meta["numbers"][waba] = [pa]
    out = await _connect(p.app_url, p.org_a, waba, pa)

    raw = _body(_partner("2949482758682047", waba, _now() - 1000, "PARTNER_REMOVED"))
    assert (await _post(p.app_url, raw)).status_code == 200

    row = _claim(p.admin_engine, out.account_id)
    assert (row.waba_verified_at is not None, row.account_state) == (True, None)
    last = _ledger(p.admin_engine, p.org_a, "account")[-1]
    assert last.error_code == "stale_or_no_row"


async def test_a_lapse_older_than_the_claim_keeps_the_claim(granted, monkeypatch):
    """The second half of the order rule: a lapse that is newer than the
    stored state but older than the claim sets the state and keeps the claim."""
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)   # verified now(), no state

    raw = _body(_partner("2949482758682047", waba, _now() - 1000, "PARTNER_REMOVED"))
    assert (await _post(p.app_url, raw)).status_code == 200

    row = _claim(p.admin_engine, acct)
    assert (row.waba_verified_at is not None, row.account_state) == (True, "disconnected")


@pytest.mark.parametrize("ban", ["DISABLE", "SCHEDULE_FOR_DISABLE"])
async def test_a_ban_does_not_lapse(granted, monkeypatch, ban: str):
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)

    raw = _body(_account_update(waba, _now() + 100, ban=ban),
                _account_update(waba, _now() + 200, event="ACCOUNT_RESTRICTION", ban=None),
                _account_update(waba, _now() + 300, event="ACCOUNT_OFFBOARDED", ban=None))
    assert (await _post(p.app_url, raw)).status_code == 200

    row = _claim(p.admin_engine, acct)
    assert row.waba_verified_at is not None and row.account_state == "offboarded"


# ── Dark means dark (review note) ───────────────────────────────────────────

async def test_with_no_org_on_the_flag_an_account_event_reads_nothing(
    granted, monkeypatch,
):
    from gateway.routes.whatsapp.transport import webhook

    async def _never(waba_id: str):
        raise AssertionError("a dark server read the resolver")

    monkeypatch.setattr(webhook, "_resolve_waba", _never)
    resp = await _post(granted.app_url, _body(_account_update(_digits(), _T0)))
    assert resp.status_code == 200, resp.text


async def test_a_resolver_error_never_costs_the_member_messages(granted, monkeypatch):
    """The numbers run first and commit. A resolver error then gives 500, so
    Meta sends the batch again and the account event is not lost."""
    from gateway.routes.whatsapp.transport import webhook

    p = granted
    _flag(monkeypatch, "*")
    pnid, wamid = _digits(), f"wamid.{uuid.uuid4().hex[:12]}"
    member = _seed(p.admin_engine, org=p.org_a, waba=_digits(), kind="member",
                   user="resolver@wb1b-a.test")
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_accounts SET phone_number_id = :p "
                       "WHERE id = CAST(:a AS uuid)"), {"p": pnid, "a": member})

    async def _broken(waba_id: str):
        raise RuntimeError("resolver down")

    monkeypatch.setattr(webhook, "_resolve_waba", _broken)
    message = {"field": "messages", "value": {
        "metadata": {"display_phone_number": "91", "phone_number_id": pnid},
        "contacts": [{"profile": {"name": "R"}, "wa_id": "919990000002"}],
        "messages": [{"from": "919990000002", "id": wamid, "timestamp": "1790000000",
                      "type": "text", "text": {"body": "hi"}}]}}
    raw = _body({"id": _digits(), "time": _T0, "changes": [message]},
                _account_update(_digits(), _T0))

    resp = await _post(p.app_url, raw)

    assert resp.status_code == 500
    assert _one(p.admin_engine, "SELECT 1 AS x FROM wa_messages WHERE wa_message_id = :w",
                w=wamid) is not None


# ── The check after the save, each half (verify R2) ─────────────────────────

async def test_the_check_after_the_save_refuses_a_second_org_that_appears(
    granted, meta, monkeypatch,
):
    """The saved row is seen, and the resolver also names another org (a
    row that committed between the claim read and the check)."""
    from gateway.routes.whatsapp.transport import accounts

    p = granted
    _flag(monkeypatch, p.org_a)
    waba, pa = _digits(), _digits()
    meta["numbers"][waba] = [pa]
    real = accounts.persist_account

    async def _and_another(*args, **kwargs):
        row = await real(*args, **kwargs)
        _seed(p.admin_engine, org=p.org_b, waba=waba)
        return row

    monkeypatch.setattr(accounts, "persist_account", _and_another)
    with pytest.raises(HTTPException) as err:
        await _connect(p.app_url, p.org_a, waba, pa)
    assert err.value.status_code == 503
    assert _all(p.admin_engine, "SELECT id FROM wa_accounts WHERE phone_number_id = :p",
                p=pa) == []


# ── Delta review round (A, B, C, D) ─────────────────────────────────────────

def _events_of(admin_engine, org: str) -> int:
    return len(_ledger(admin_engine, org))


async def test_a_lapse_of_an_org_off_the_flag_still_clears_the_claim(
    granted, monkeypatch,
):
    """A: clearing only narrows access, and a dropped lapse is lost for good.
    The lapse writes no ledger row, and a non-lapse event writes nothing."""
    p = granted
    _flag(monkeypatch, p.org_b)            # org A is off the flag
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)
    before = _events_of(p.admin_engine, p.org_a)

    raw = _body(_account_update(waba, _now() + 100, ban="DISABLE"))
    assert (await _post(p.app_url, raw)).status_code == 200
    row = _claim(p.admin_engine, acct)
    assert (row.waba_verified_at is not None, row.account_state) == (True, None)

    raw = _body(_partner("2949482758682047", waba, _now() + 200, "PARTNER_REMOVED"))
    assert (await _post(p.app_url, raw)).status_code == 200
    row = _claim(p.admin_engine, acct)
    assert (row.waba_verified_at, row.account_state) == (None, "disconnected")
    assert _events_of(p.admin_engine, p.org_a) == before


async def test_with_no_org_on_the_flag_a_lapse_still_clears_the_claim(granted):
    """A: the dark drop keeps a lapse change and drops the rest."""
    p = granted                            # the flag is empty
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)

    raw = _body(_account_update(waba, _now() + 100, ban="DISABLE"),
                _account_update(waba, _now() + 200, event="ACCOUNT_DELETED", ban=None))
    assert (await _post(p.app_url, raw)).status_code == 200

    row = _claim(p.admin_engine, acct)
    assert (row.waba_verified_at, row.account_state) == (None, "deleted")


async def test_a_reconnect_keeps_a_ban_and_its_time(granted, meta, monkeypatch):
    """B and D: a connect resets only a state of none or of a lapse."""
    p = granted
    _flag(monkeypatch, p.org_a)
    waba, pa = _digits(), _digits()
    meta["numbers"][waba] = [pa]
    out = await _connect(p.app_url, p.org_a, waba, pa)
    first = _one(p.admin_engine, "SELECT account_state, account_state_at FROM wa_accounts "
                 "WHERE id = CAST(:a AS uuid)", a=out.account_id)
    assert first.account_state is None and first.account_state_at is not None

    raw = _body(_account_update(waba, _now() + 100, ban="DISABLE"))
    assert (await _post(p.app_url, raw)).status_code == 200
    banned = _one(p.admin_engine, "SELECT account_state, account_state_at FROM wa_accounts "
                  "WHERE id = CAST(:a AS uuid)", a=out.account_id)
    assert banned.account_state == "disabled"

    again = await _connect(p.app_url, p.org_a, waba, pa)
    assert again.account_id == out.account_id
    after = _one(p.admin_engine, "SELECT account_state, account_state_at FROM wa_accounts "
                 "WHERE id = CAST(:a AS uuid)", a=out.account_id)
    assert (after.account_state, after.account_state_at) == (
        "disabled", banned.account_state_at)


async def test_a_lapse_clears_the_claim_after_a_newer_event_of_another_kind(
    granted, monkeypatch,
):
    """C: the claim has its own order. A newer ban came first, and an event
    with the same time came first: the lapse still clears the claim."""
    p = granted
    _flag(monkeypatch, p.org_a)
    for first_at, lapse_at in ((200, 100), (100, 100)):
        waba = _digits()
        acct = _seed(p.admin_engine, org=p.org_a, waba=waba)
        now = _now()
        raw = _body(_account_update(waba, now + first_at, event="ACCOUNT_RESTRICTION",
                                    ban=None),
                    _partner("2949482758682047", waba, now + lapse_at, "PARTNER_REMOVED"))
        assert (await _post(p.app_url, raw)).status_code == 200
        row = _claim(p.admin_engine, acct)
        assert (row.waba_verified_at, row.account_state) == (None, "restricted"), first_at


async def test_a_loss_in_the_second_of_the_connect_lapses(granted, monkeypatch):
    """C: Meta's time is whole seconds, and the claim has microseconds."""
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_accounts SET waba_verified_at = "
                       "date_trunc('second', now()) + interval '0.75 second' "
                       "WHERE id = CAST(:a AS uuid)"), {"a": acct})
    second = int(_claim(p.admin_engine, acct).waba_verified_at.timestamp())

    raw = _body(_partner("2949482758682047", waba, second, "PARTNER_REMOVED"))
    assert (await _post(p.app_url, raw)).status_code == 200

    assert _claim(p.admin_engine, acct).waba_verified_at is None


async def test_an_old_lapse_after_a_reverify_clears_nothing(granted, meta, monkeypatch):
    """C: a lapse clears the first claim. The org verifies again. A replay of
    the old lapse, and an old lapse with another body, keep the new claim.
    The lapse is 50 seconds old, so it is not in the second of the new claim
    (the one exception of §14.3)."""
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_accounts SET waba_verified_at = now() - "
                       "interval '100 seconds' WHERE id = CAST(:a AS uuid)"), {"a": acct})
    pa = _one(p.admin_engine, "SELECT phone_number_id FROM wa_accounts "
              "WHERE id = CAST(:a AS uuid)", a=acct).phone_number_id
    meta["numbers"][waba] = [pa]
    old = _now() - 50
    lapse = _body(_partner("2949482758682047", waba, old, "PARTNER_REMOVED"))
    assert (await _post(p.app_url, lapse)).status_code == 200
    assert _claim(p.admin_engine, acct).waba_verified_at is None

    again = await _connect(p.app_url, p.org_a, waba, pa)
    assert again.account_id == acct
    assert _claim(p.admin_engine, acct).waba_verified_at is not None

    assert (await _post(p.app_url, lapse)).status_code == 200
    raw = _body(_partner("2949482758682047", waba, old, "PARTNER_APP_UNINSTALLED"))
    assert (await _post(p.app_url, raw)).status_code == 200
    row = _claim(p.admin_engine, acct)
    assert (row.waba_verified_at is not None, row.account_state) == (True, None)


@pytest.mark.parametrize("state", [None, "disconnected"])
async def test_a_reverify_starts_the_state_again_at_the_time_of_the_connect(
    granted, meta, monkeypatch, state,
):
    """D: a state of none or of a lapse goes NULL at the time of the connect.
    So an event that is newer than the old state time, and older than the
    connect, changes nothing (WB-1b P3 gap 1)."""
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_accounts SET account_state = :s, account_state_at = "
                       "now() - interval '1000 seconds' WHERE id = CAST(:a AS uuid)"),
                  {"s": state, "a": acct})
    pa = _one(p.admin_engine, "SELECT phone_number_id FROM wa_accounts "
              "WHERE id = CAST(:a AS uuid)", a=acct).phone_number_id
    meta["numbers"][waba] = [pa]

    await _connect(p.app_url, p.org_a, waba, pa)

    row = _state(p.admin_engine, acct)
    assert row.account_state is None
    assert row.account_state_at is not None
    assert row.account_state_at.timestamp() >= _now() - 30, "the reset kept the old time"
    raw = _body(_account_update(waba, _now() - 500, event="ACCOUNT_RESTRICTION", ban=None))
    assert (await _post(p.app_url, raw)).status_code == 200
    assert _state(p.admin_engine, acct).account_state is None


async def test_a_lapse_that_names_one_number_clears_only_its_claim(granted, monkeypatch):
    """The lapse keeps the number filter of its event (WB-1b P3 gap 2)."""
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    one = _seed(p.admin_engine, org=p.org_a, waba=waba, phone="+91 98765 43210")
    two = _seed(p.admin_engine, org=p.org_a, waba=waba, phone="+91 91234 56789")

    raw = _body(_account_update(waba, _now() + 100, event="ACCOUNT_DELETED", ban=None,
                                phone_number="+91 91234 56789"))
    assert (await _post(p.app_url, raw)).status_code == 200

    assert _claim(p.admin_engine, two).waba_verified_at is None
    row = _claim(p.admin_engine, one)
    assert (row.waba_verified_at is not None, row.account_state) == (True, None)


async def test_a_lapse_that_only_clears_the_claim_is_done(granted, monkeypatch):
    """A newer state stays, and the lapse still clears the claim. Its ledger
    row says done, not stale_or_no_row (WB-1b P3 gap 2)."""
    p = granted
    _flag(monkeypatch, p.org_a)
    waba = _digits()
    acct = _seed(p.admin_engine, org=p.org_a, waba=waba)
    now = _now()
    raw = _body(_account_update(waba, now + 200, event="ACCOUNT_RESTRICTION", ban=None))
    assert (await _post(p.app_url, raw)).status_code == 200

    raw = _body(_partner("2949482758682047", waba, now + 100, "PARTNER_REMOVED"))
    assert (await _post(p.app_url, raw)).status_code == 200

    row = _claim(p.admin_engine, acct)
    assert (row.waba_verified_at, row.account_state) == (None, "restricted")
    last = _ledger(p.admin_engine, p.org_a, "account")[-1]
    assert (last.state, last.error_code) == ("done", None)


async def test_a_member_row_of_the_same_org_is_never_verified_again(
    granted, meta, monkeypatch,
):
    """D: the in-place re-verify reads only an org row (owner_kind='org')."""
    p = granted
    _flag(monkeypatch, p.org_a)
    waba, pa = _digits(), _digits()
    meta["numbers"][waba] = [pa]
    member = _seed(p.admin_engine, org=p.org_a, waba=waba, kind="member",
                   user="own@wb1b-a.test", verified=False)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_accounts SET phone_number_id = :p "
                       "WHERE id = CAST(:a AS uuid)"), {"p": pa, "a": member})

    with pytest.raises(HTTPException) as err:
        await _connect(p.app_url, p.org_a, waba, pa)

    assert err.value.status_code == 409
    row = _one(p.admin_engine, "SELECT owner_kind, waba_verified_at FROM wa_accounts "
               "WHERE id = CAST(:a AS uuid)", a=member)
    assert (row.owner_kind, row.waba_verified_at) == ("member", None)
