"""WS-WB WB-1b — the hermetic half of the account events (task 4634).

Spec: ``project-docs/specs/whatsapp_bots.md`` §9.7 and §14.3. The R8 half,
against a real database, is ``tests/unit/test_wa_account_events_r8.py``.

What it holds, with no database:

* The plan of each account change: the field names that §17 marks [V], the
  event time, and no state from an unknown shape.
* ``split_by_account`` takes only an account field with no number id, under
  a digit account id, and keeps ``entry.time``.
* The parser repair: two senders with no phone never share a contact name,
  and a sender with a phone works as before.
* The retention repair: the sweep of one org repeats its batch, with a cap,
  and ``stop_sweep`` waits for the loop to end.
* The console refuses to disconnect an org number with its own code.
* ``persist_account`` keeps the shape of an org row and a member row.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from gateway.routes.whatsapp import org_events
from gateway.routes.whatsapp.org_events import AccountChange, plan_account_change

_WABA = "102290129340398"
_T = 1751247548


def _change(field: str, value, time=_T) -> AccountChange:
    return AccountChange(field=field, value=value, time=time)


# ── The plan of each change ─────────────────────────────────────────────────

def test_the_meta_examples_plan_a_state() -> None:
    """The examples of Meta's three reference pages, read 2026-11-30."""
    tpl = plan_account_change(_WABA, _change("message_template_status_update", {
        "event": "APPROVED", "message_template_id": 1689556908129832,
        "message_template_name": "order_confirmation",
        "message_template_language": "en-US", "reason": "NONE",
        "message_template_category": "UTILITY"}))
    assert (tpl.kind, tpl.error_code, tpl.params["state"]) == ("template", None, "approved")
    assert tpl.params["at"] == datetime.fromtimestamp(_T, tz=UTC)

    quality = plan_account_change(_WABA, _change("phone_number_quality_update", {
        "display_phone_number": "15550783881", "event": "THROUGHPUT_UPGRADE",
        "current_limit": "TIER_UNLIMITED"}))
    assert (quality.kind, quality.params["word"], quality.display_digits) == (
        "quality", "THROUGHPUT_UPGRADE", "15550783881")

    deleted = plan_account_change(_WABA, _change("account_update",
                                                 {"event": "ACCOUNT_DELETED"}))
    assert (deleted.kind, deleted.params["state"], deleted.display_digits) == (
        "account", "deleted", None)


@pytest.mark.parametrize(("ban", "state"), [
    ("DISABLE", "disabled"), ("REINSTATE", "active"),
    ("SCHEDULE_FOR_DISABLE", "scheduled_for_disable")])
def test_a_ban_state_sets_the_account_state(ban: str, state: str) -> None:
    plan = plan_account_change(_WABA, _change("account_update", {
        "event": "DISABLED_UPDATE",
        "ban_info": {"waba_ban_state": ban, "waba_ban_date": "April 17, 2025"}}))
    assert plan.params["state"] == state and plan.error_code is None


@pytest.mark.parametrize(("field", "value", "time", "code"), [
    ("account_update", {"event": "DISABLED_UPDATE"}, _T, "unknown_shape"),
    ("account_update", {"event": "DISABLED_UPDATE",
                        "ban_info": {"waba_ban_state": "NEW_STATE"}}, _T, "unknown_shape"),
    ("account_update", {"event": "ACCOUNT_VIOLATION"}, _T, "no_state"),
    ("account_update", {"event": "lower case"}, _T, "unknown_shape"),
    ("account_update", {"event": "ACCOUNT_DELETED"}, None, "no_event_time"),
    ("account_update", {"event": "ACCOUNT_DELETED"}, "soon", "no_event_time"),
    ("account_update", {"event": "ACCOUNT_DELETED"}, True, "no_event_time"),
    ("account_update", {"event": "ACCOUNT_DELETED"}, 12, "no_event_time"),
    ("account_update", "not a dict", _T, "unknown_shape"),
    ("account_update", {"event": "PARTNER_REMOVED",
                        "waba_info": {"waba_id": "999"}}, _T, "other_account"),
    ("message_template_status_update", {"event": "LOCKED",
                                        "message_template_name": "a",
                                        "message_template_language": "en"},
     _T, "no_state"),
    ("message_template_status_update", {"event": "APPROVED"}, _T, "unknown_shape"),
    ("some_new_field", {"event": "X"}, _T, "unknown_field"),
])
def test_an_unknown_shape_plans_no_state(field, value, time, code) -> None:
    plan = plan_account_change(_WABA, _change(field, value, time))
    assert (plan.sql, plan.error_code) == (None, code)


def test_a_partner_event_of_this_account_applies() -> None:
    plan = plan_account_change(_WABA, _change("account_update", {
        "event": "PARTNER_REMOVED", "waba_info": {"waba_id": _WABA}}))
    assert plan.params["state"] == "disconnected"


def test_the_event_id_is_stable_and_carries_the_account() -> None:
    a = _change("account_update", {"event": "ACCOUNT_DELETED", "x": [1, 2]})
    b = _change("account_update", {"x": [1, 2], "event": "ACCOUNT_DELETED"})
    c = _change("account_update", {"event": "ACCOUNT_DELETED", "x": [1, 2]}, _T + 1)
    assert org_events.account_event_id(_WABA, a) == org_events.account_event_id(_WABA, b)
    assert org_events.account_event_id(_WABA, a) != org_events.account_event_id(_WABA, c)
    assert org_events.account_event_id(_WABA, a).startswith(f"{_WABA}:account_update:")


def test_event_time_takes_seconds_only() -> None:
    assert org_events.event_time(str(_T)) == datetime.fromtimestamp(_T, tz=UTC)
    assert org_events.event_time(_T * 1000) is None
    assert org_events.event_time(-5) is None


# ── The split of the webhook ────────────────────────────────────────────────

def test_split_by_account_takes_account_fields_only() -> None:
    from gateway.routes.whatsapp.transport.webhook import split_by_account, split_by_number

    payload = {"object": "whatsapp_business_account", "entry": [
        {"id": _WABA, "time": _T, "changes": [
            {"field": "account_update", "value": {"event": "ACCOUNT_DELETED"}},
            {"field": "messages", "value": {
                "metadata": {"phone_number_id": "111"}, "messages": []}},
            {"field": "user_preferences", "value": {}},
        ]},
        {"id": "not-digits", "time": _T, "changes": [
            {"field": "account_update", "value": {"event": "ACCOUNT_DELETED"}}]},
        {"id": 1234, "changes": [
            {"field": "phone_number_quality_update", "value": {"event": "ONBOARDING"}}]},
    ]}
    out = split_by_account(payload)
    assert list(out) == [_WABA, "1234"]
    assert out[_WABA] == [AccountChange("account_update", {"event": "ACCOUNT_DELETED"}, _T)]
    assert out["1234"][0].time is None
    groups, unrouted = split_by_number(payload)
    assert list(groups) == ["111"] and unrouted == 4


@pytest.mark.parametrize("payload", [None, [], {"entry": "x"}, {"entry": [None, 1]},
                                     {"entry": [{"id": True, "changes": [None]}]}])
def test_split_by_account_is_total(payload) -> None:
    from gateway.routes.whatsapp.transport.webhook import split_by_account

    assert split_by_account(payload) == {}


# ── The parser repair ───────────────────────────────────────────────────────

def _messages_body(contacts: list, messages: list) -> dict:
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [
        {"field": "messages", "value": {
            "metadata": {"phone_number_id": "111"},
            "contacts": contacts, "messages": messages}}]}]}


def test_two_senders_with_no_phone_never_share_a_name() -> None:
    from whatsapp_ingestion.providers.webhook import parse_webhook

    body = _messages_body(
        [{"profile": {"name": "Asha"}, "user_id": "IN.1"},
         {"profile": {"name": "Ravi"}, "user_id": "IN.2"}],
        [{"from_user_id": "IN.1", "id": "w1", "timestamp": "1", "type": "text",
          "text": {"body": "a"}},
         {"from_user_id": "IN.2", "id": "w2", "timestamp": "1", "type": "text",
          "text": {"body": "b"}},
         {"id": "w3", "timestamp": "1", "type": "text", "text": {"body": "c"}}])
    result = parse_webhook(body)
    names = {m.wa_message_id: m.sender_name for m in result.messages}
    assert names == {"w1": "Asha", "w2": "Ravi", "w3": ""}
    assert [c.provider_user_id for c in result.contacts] == ["IN.1", "IN.2"]


def test_a_sender_with_a_phone_works_as_before() -> None:
    from whatsapp_ingestion.providers.webhook import parse_webhook

    body = _messages_body(
        [{"profile": {"name": "Asha"}, "wa_id": "919990000001", "user_id": "IN.1"},
         {"profile": {"name": "Ravi"}, "user_id": "IN.2"}],
        [{"from": "919990000001", "id": "w1", "timestamp": "1", "type": "text",
          "text": {"body": "a"}}])
    result = parse_webhook(body)
    msg = result.messages[0]
    assert (msg.sender_wa_id, msg.sender_name, msg.wa_chat_id) == (
        "919990000001", "Asha", "919990000001")
    assert result.contacts[0].phone_number == "919990000001"


# ── The contact with no phone ───────────────────────────────────────────────

class _Db:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def execute(self, sql, params=None):
        self.calls.append((str(sql), dict(params or {})))
        return self


async def test_only_a_contact_with_no_phone_takes_the_user_id_upsert() -> None:
    from whatsapp_ingestion.providers.base import WhatsAppContact

    db = _Db()
    written = await org_events.upsert_user_id_contacts(db, "acct", [
        WhatsAppContact(wa_id="919990000001", phone_number="919990000001",
                        name="A", provider_user_id="IN.1"),
        WhatsAppContact(wa_id="", name="B", provider_user_id="IN.2"),
        WhatsAppContact(wa_id="", name="C"),
        WhatsAppContact(wa_id="", name="D", provider_user_id="x" * 200),
    ])
    assert written == 1
    assert [p["user_id"] for _, p in db.calls] == ["IN.2"]
    assert "ON CONFLICT (account_id, provider_user_id)" in db.calls[0][0]


# ── The retention repair ────────────────────────────────────────────────────

async def test_the_sweep_of_one_org_repeats_until_a_short_batch(monkeypatch) -> None:
    counts = [org_events.PRUNE_BATCH, org_events.PRUNE_BATCH, 7, 99]
    seen: list[str] = []

    async def _prune(org: str) -> int:
        seen.append(org)
        return counts.pop(0)

    monkeypatch.setattr(org_events, "prune_org", _prune)
    assert await org_events.prune_org_fully("o") == 2 * org_events.PRUNE_BATCH + 7
    assert seen == ["o", "o", "o"]


async def test_the_sweep_of_one_org_stops_at_the_cap(monkeypatch) -> None:
    calls = 0

    async def _prune(org: str) -> int:
        nonlocal calls
        calls += 1
        return org_events.PRUNE_BATCH

    monkeypatch.setattr(org_events, "prune_org", _prune)
    await org_events.prune_org_fully("o")
    assert calls == org_events.PRUNE_MAX_BATCHES


async def test_stop_sweep_waits_for_the_loop_to_end(monkeypatch) -> None:
    ended = asyncio.Event()

    async def _loop() -> None:
        try:
            await asyncio.sleep(3600)
        finally:
            ended.set()

    monkeypatch.setattr(org_events, "_sweep_loop", _loop)
    await org_events.start_sweep()
    await asyncio.sleep(0)
    await org_events.stop_sweep()
    assert ended.is_set()
    assert org_events._sweep_task is None


# ── The console refusal ─────────────────────────────────────────────────────

async def test_the_console_refuses_an_org_number_with_its_own_code(monkeypatch) -> None:
    from acb_auth import UserContext, UserRole, build_access
    from gateway.routes import integrations_connections as ic

    async def _row(org, sql, key):
        assert "owner_kind" in sql
        return (None, "org")

    monkeypatch.setattr(ic, "_member_row", _row)
    user = UserContext(email="a@wb1b.test", role=UserRole.EMPLOYEE,
                       access=build_access(["integrations:manage"]),
                       organization_id=str(uuid.uuid4()))
    with pytest.raises(HTTPException) as err:
        await ic.disconnect_connection(f"whatsapp:{uuid.uuid4()}", user=user)
    assert err.value.status_code == 409
    assert err.value.detail["code"] == "org_number"
    assert err.value.detail["message"]

    async def _member(org, sql, key):
        return ("a@wb1b.test", "member")

    monkeypatch.setattr(ic, "_member_row", _member)
    with pytest.raises(HTTPException) as err:
        await ic.disconnect_connection(f"whatsapp:{uuid.uuid4()}", user=user)
    assert err.value.detail["code"] == "member_connection"


# ── persist_account keeps the shape of a row ────────────────────────────────

@pytest.mark.parametrize(("user_id", "kind", "verified"), [
    ("a@b.test", "org", True), (None, "member", False), ("a@b.test", "member", True),
    (None, "bot", False)])
async def test_persist_account_refuses_a_wrong_shape(monkeypatch, user_id, kind,
                                                     verified) -> None:
    from acb_llm import key_store
    from gateway.routes.whatsapp.transport.accounts import persist_account

    class _Store:
        def encrypt(self, raw: str) -> str:
            return "enc"

    monkeypatch.setattr(key_store, "get_key_store", lambda: _Store())
    with pytest.raises(ValueError):
        await persist_account(
            _Db(), user_id=user_id, phone_number="+91", phone_number_id="1",
            waba_id="2", display_name="", credentials={"access_token": "t"},
            webhook_verify_token=None, verified_profile={"id": "1"},
            owner_kind=kind, waba_verified=verified)


def test_the_flag_reader_stays_one() -> None:
    """``org_numbers`` reads the flag through ``org_events.bots_enabled``."""
    from pathlib import Path

    src = (Path(org_events.__file__).parent / "org_numbers.py").read_text(encoding="utf-8")
    assert "org_events.bots_enabled(" in src
    assert "whatsapp_bots_orgs" not in src
    assert json.dumps(org_events.ACCOUNT_FIELDS)  # the field list is plain data


# ── Verify round 1 (F1 to F7) ───────────────────────────────────────────────

_PARTNER = "2949482758682047"


def test_a_partner_event_routes_by_waba_info_and_never_by_entry_id() -> None:
    """F1: Meta's partner examples (read 2026-12-01) put the partner's business
    id in entry.id and the account in waba_info.waba_id."""
    from gateway.routes.whatsapp.transport.webhook import split_by_account

    removed = {"event": "PARTNER_REMOVED",
               "waba_info": {"waba_id": "980198427658004",
                             "owner_business_id": "2329417887457253"}}
    numeric = {"event": "PARTNER_APP_UNINSTALLED",
               "waba_info": {"waba_id": 184943124712545}}
    broken = {"event": "PARTNER_REMOVED", "waba_info": {"waba_id": "x1"}}
    no_info = {"event": "PARTNER_REMOVED", "waba_info": None}
    payload = {"entry": [{"id": _PARTNER, "time": _T, "changes": [
        {"field": "account_update", "value": v}
        for v in (removed, numeric, broken, no_info)]}]}
    out = split_by_account(payload)
    assert sorted(out) == ["184943124712545", "980198427658004"]
    assert _PARTNER not in out
    plan = plan_account_change("980198427658004", out["980198427658004"][0])
    assert (plan.params["state"], plan.error_code) == ("disconnected", None)
    # A caller that routed by entry.id applies nothing.
    assert plan_account_change(_PARTNER, out["980198427658004"][0]).error_code == \
        "other_account"


def test_a_list_or_object_field_never_raises() -> None:
    """F3: a field that is not hashable goes to no group."""
    from gateway.routes.whatsapp.transport.webhook import split_by_account, split_by_number

    payload = {"entry": [{"id": _WABA, "time": _T, "changes": [
        {"field": ["account_update"], "value": {"event": "ACCOUNT_DELETED"}},
        {"field": {"a": 1}, "value": {"event": "ACCOUNT_DELETED"}},
        {"field": "messages", "value": {"metadata": {"phone_number_id": "1"}}},
        {"field": "account_update", "value": {"event": "ACCOUNT_DELETED"}},
    ]}]}
    assert list(split_by_account(payload)) == [_WABA]
    assert len(split_by_account(payload)[_WABA]) == 1
    groups, _ = split_by_number(payload)
    assert list(groups) == ["1"]


@pytest.mark.parametrize("raw", ["²", "١٢", " 12a", "", "1" * 30])
def test_a_time_with_no_ascii_digits_is_no_time(raw: str) -> None:
    """F4: "²" passes str.isdigit and fails int()."""
    assert org_events.event_time(raw) is None
    plan = plan_account_change(_WABA, _change("account_update",
                                              {"event": "ACCOUNT_DELETED"}, raw))
    assert plan.error_code == "no_event_time"


@pytest.mark.parametrize("name", ["a\x00b", "a\nb", "", "x" * 600, 12])
def test_a_template_name_that_postgres_refuses_is_an_unknown_shape(name) -> None:
    plan = plan_account_change(_WABA, _change("message_template_status_update", {
        "event": "APPROVED", "message_template_name": name,
        "message_template_language": "en-US"}))
    assert (plan.sql, plan.error_code) == (None, "unknown_shape")
    plan = plan_account_change(_WABA, _change("message_template_status_update", {
        "event": "APPROVED", "message_template_name": "ok",
        "message_template_language": "en\x00US"}))
    assert plan.error_code == "unknown_shape"


def test_a_template_language_has_one_form() -> None:
    """F2: the SQL compares lower(replace(language, '-', '_')) with this."""
    assert {org_events.language_key(v) for v in ("en-US", "en_US", "EN_us ")} == {"en_us"}
    plan = plan_account_change(_WABA, _change("message_template_status_update", {
        "event": "APPROVED", "message_template_name": "a",
        "message_template_language": "en-US"}))
    assert plan.params["language"] == "en_us"
    assert "lower(replace(btrim(t.language), '-', '_')) = :language" in plan.sql


def test_unarchived_sets_no_status() -> None:
    """F6: Meta does not say which status comes back, so none is set."""
    plan = plan_account_change(_WABA, _change("message_template_status_update", {
        "event": "UNARCHIVED", "message_template_name": "a",
        "message_template_language": "en"}))
    assert plan.error_code == "no_state"


# ── F7: the paging of the number list ───────────────────────────────────────

#: The real client class, held before any test patches it, so a second
#: patch in one test never wraps the first.
import httpx as _httpx  # noqa: E402

_REAL_CLIENT = _httpx.AsyncClient


def _graph(monkeypatch, pages: dict[str, dict]) -> list[str]:
    """A REAL httpx client over a mock transport. ``pages`` maps a path and
    query to a body. Returns each URL that the client asked for, with the
    Authorization header seen."""
    import httpx
    from gateway.routes.whatsapp.transport import connect

    seen: list[str] = []
    real = _REAL_CLIENT

    def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.url.host}{request.url.raw_path.decode()}"
                    f"|{request.headers.get('authorization', '')}")
        key = request.url.raw_path.decode()
        body = pages.get(key)
        return httpx.Response(200 if body is not None else 404, json=body or {})

    def _client(*a, **kw):
        kw["transport"] = httpx.MockTransport(_handler)
        return real(*a, **kw)

    monkeypatch.setattr(connect.httpx, "AsyncClient", _client)
    return seen


async def test_the_number_list_follows_next_on_the_graph_host(monkeypatch) -> None:
    from gateway.routes.whatsapp.transport import connect

    first = "/v21.0/77/phone_numbers?fields=id"
    second = "/v21.0/77/phone_numbers?fields=id&after=C1"
    seen = _graph(monkeypatch, {
        first: {"data": [{"id": "1"}],
                "paging": {"next": f"https://graph.facebook.com{second}"}},
        second: {"data": [{"id": "2"}], "paging": {}},
    })
    rows = await connect._read_phone_numbers("77", "tok", "v21.0", "id")
    assert [r["id"] for r in rows] == ["1", "2"]
    assert len(seen) == 2 and all(s.endswith("|Bearer tok") for s in seen)


@pytest.mark.parametrize("nxt", [
    "https://evil.example/v21.0/77/phone_numbers?after=C1",
    "http://graph.facebook.com/v21.0/77/phone_numbers?after=C1",
    "https://graph.facebook.com.evil.example/x",
    "https://graph.facebook.com:8443/x",
    "https://user@graph.facebook.com/x",
])
async def test_the_token_never_goes_to_another_host(monkeypatch, nxt: str) -> None:
    from gateway.routes.whatsapp.transport import connect

    seen = _graph(monkeypatch, {"/v21.0/77/phone_numbers?fields=id": {
        "data": [{"id": "1"}], "paging": {"next": nxt}}})
    rows = await connect._read_phone_numbers("77", "tok", "v21.0", "id")
    assert [r["id"] for r in rows] == ["1"]
    assert len(seen) == 1


async def test_the_number_list_stops_at_its_page_cap(monkeypatch) -> None:
    from gateway.routes.whatsapp.transport import connect

    loop = "/v21.0/77/phone_numbers?fields=id"
    seen = _graph(monkeypatch, {loop: {
        "data": [{"id": "1"}], "paging": {"next": f"https://graph.facebook.com{loop}"}}})
    rows = await connect._read_phone_numbers("77", "tok", "v21.0", "id")
    assert len(seen) == connect.MAX_NUMBER_PAGES == len(rows)


# ── Review round (token in a URL, lapse, surrogate, guard halves) ───────────

async def test_a_next_link_loses_its_token_before_the_request(monkeypatch, caplog) -> None:
    """Review 1: Graph copies access_token into paging.next, and httpx logs
    each request URL at INFO. No request URL and no log record holds it."""
    import logging

    from gateway.routes.whatsapp.transport import connect

    secret = "EAAGsecretTOKEN123"
    first = "/v21.0/77/phone_numbers?fields=id"
    second = "/v21.0/77/phone_numbers?fields=id&after=C1"
    nxt = (f"https://graph.facebook.com/v21.0/77/phone_numbers?access_token={secret}"
           f"&fields=id&after=C1&appsecret_proof=abc")
    seen = _graph(monkeypatch, {
        first: {"data": [{"id": "1"}], "paging": {"next": nxt}},
        second: {"data": [{"id": "2"}]},
    })
    with caplog.at_level(logging.DEBUG):
        rows = await connect._read_phone_numbers("77", secret, "v21.0", "id")
    assert [r["id"] for r in rows] == ["1", "2"]
    urls = [s.split("|", 1)[0] for s in seen]
    assert urls == [f"graph.facebook.com{first}", f"graph.facebook.com{second}"]
    assert not any(secret in u or "appsecret_proof" in u for u in urls)
    assert not any(secret in r.getMessage() for r in caplog.records)


def test_without_secret_query_keeps_the_other_keys() -> None:
    from gateway.routes.whatsapp.transport.connect import without_secret_query

    url = ("https://graph.facebook.com/v21.0/77/phone_numbers?limit=25&"
           "ACCESS_TOKEN=x&after=QVFI%3D&code=c&client_secret=s")
    assert without_secret_query(url) == (
        "https://graph.facebook.com/v21.0/77/phone_numbers?limit=25&after=QVFI%3D")


async def test_a_number_past_the_page_cap_says_the_list_was_too_long(monkeypatch) -> None:
    from gateway.routes.whatsapp import org_numbers
    from gateway.routes.whatsapp.transport import connect

    async def _list(waba, token, gv):
        out = connect.NumberList([{"id": "1"}])
        out.truncated = True
        return out

    monkeypatch.setattr(connect, "list_waba_phone_numbers", _list)
    with pytest.raises(HTTPException) as err:
        await org_numbers._meta_lists_number("77", "2", "tok")
    assert err.value.detail == org_numbers.LIST_TOO_LONG

    async def _whole(waba, token, gv):
        return connect.NumberList([{"id": "1"}])

    monkeypatch.setattr(connect, "list_waba_phone_numbers", _whole)
    with pytest.raises(HTTPException) as err:
        await org_numbers._meta_lists_number("77", "2", "tok")
    assert "does not list" in err.value.detail


async def test_the_cap_marks_the_list_truncated(monkeypatch) -> None:
    from gateway.routes.whatsapp.transport import connect

    loop = "/v21.0/77/phone_numbers?fields=id"
    _graph(monkeypatch, {loop: {"data": [{"id": "1"}],
                                "paging": {"next": f"https://graph.facebook.com{loop}"}}})
    rows = await connect._read_phone_numbers("77", "tok", "v21.0", "id")
    assert rows.truncated is True
    _graph(monkeypatch, {loop: {"data": [{"id": "1"}]}})
    assert (await connect._read_phone_numbers("77", "tok", "v21.0", "id")).truncated is False


@pytest.mark.parametrize(("event", "ban", "lapse"), [
    ("PARTNER_REMOVED", None, True), ("PARTNER_APP_UNINSTALLED", None, True),
    ("ACCOUNT_DELETED", None, True), ("ACCOUNT_OFFBOARDED", None, False),
    ("ACCOUNT_RESTRICTION", None, False), ("ACCOUNT_RECONNECTED", None, False),
    ("DISABLED_UPDATE", "DISABLE", False),
    ("DISABLED_UPDATE", "SCHEDULE_FOR_DISABLE", False)])
def test_only_a_lost_account_lapses_the_claim(event, ban, lapse) -> None:
    value = {"event": event}
    if ban:
        value["ban_info"] = {"waba_ban_state": ban}
    plan = plan_account_change(_WABA, _change("account_update", value))
    assert plan.lapse is lapse
    assert "waba_verified_at = NULL" not in plan.sql
    assert "date_trunc('second', a.waba_verified_at) <= :at" in org_events._LAPSE_SQL


@pytest.mark.parametrize("bad", ["a\ud800b", "\udfff"])
def test_a_lone_surrogate_is_an_unknown_shape(bad: str) -> None:
    """Verify R3: no UTF-8 encoder takes it, so Postgres would give a 500."""
    for key in ("message_template_name", "message_template_language"):
        value = {"event": "APPROVED", "message_template_name": "ok",
                 "message_template_language": "en"}
        value[key] = bad
        plan = plan_account_change(_WABA, _change("message_template_status_update", value))
        assert (plan.sql, plan.error_code) == (None, "unknown_shape")


class _Seen:
    def __init__(self, account_id: str, organization_id: str) -> None:
        self.account_id, self.organization_id = account_id, organization_id


def test_the_check_after_the_save_needs_both_halves() -> None:
    """Verify R2: the saved row must be seen, and no other org."""
    from gateway.routes.whatsapp.org_numbers import resolver_sees

    assert resolver_sees("r1", "A", [_Seen("r1", "A"), _Seen("r0", "A")]) is True
    assert resolver_sees("r1", "A", []) is False                      # blind
    assert resolver_sees("r1", "A", [_Seen("r0", "A")]) is False      # row not seen
    assert resolver_sees("r1", "A", [_Seen("r1", "A"), _Seen("r2", "B")]) is False


def test_a_dark_server_reads_the_flag_once_for_any_org(monkeypatch) -> None:
    from acb_common import get_settings

    for raw, want in (("", False), (" , ", False), ("*", True), ("x", True)):
        monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", raw, raising=False)
        assert org_events.bots_on_for_any_org() is want


# ── Delta review round D ────────────────────────────────────────────────────

def test_without_secret_query_drops_the_fragment() -> None:
    from gateway.routes.whatsapp.transport.connect import without_secret_query

    assert without_secret_query(
        "https://graph.facebook.com/v21.0/77/phone_numbers?after=C1#access_token=x"
    ) == "https://graph.facebook.com/v21.0/77/phone_numbers?after=C1"


async def test_a_next_link_off_the_graph_host_marks_the_list_truncated(monkeypatch) -> None:
    from gateway.routes.whatsapp.transport import connect

    _graph(monkeypatch, {"/v21.0/77/phone_numbers?fields=id": {
        "data": [{"id": "1"}], "paging": {"next": "https://evil.example/x?after=C1"}}})
    rows = await connect._read_phone_numbers("77", "tok", "v21.0", "id")
    assert rows.truncated is True and [r["id"] for r in rows] == ["1"]


@pytest.mark.parametrize(("event", "lapse"), [
    ("PARTNER_REMOVED", True), ("ACCOUNT_DELETED", True),
    ("ACCOUNT_RESTRICTION", False), ("ACCOUNT_OFFBOARDED", False)])
def test_is_lapse_change(event: str, lapse: bool) -> None:
    assert org_events.is_lapse_change(_WABA, _change("account_update",
                                                     {"event": event})) is lapse
