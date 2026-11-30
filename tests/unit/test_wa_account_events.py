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
