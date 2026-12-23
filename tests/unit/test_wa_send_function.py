"""WS-WB WB-1c — the one send function of an org number (hermetic cases).

Spec: ``project-docs/specs/whatsapp_bots.md`` §5 and §14.3 (WB-1c). Task 4635.

R7 fences named here:

* ``wa-send-refusals``: each refusal code. Each refusal calls no driver and
  opens no write. A bad input, or a chat id in another form, reads nothing.
* ``wa-send-driver-failure``: a driver failure gives the code of the one
  classification, and nothing sends again. Meta accepted and the write
  failed gives ``record_failed`` with one driver call.
* ``wa-send-cancel``: a cancel during the write does not stop the write, and
  a line logs it.
* ``wa-send-sessions``: the read session closes before the Meta call, and the
  write opens after it. No session is open while Meta answers.
* ``wa-driver-capabilities``: each driver class names its own set. No driver
  names ``groups`` or ``coexistence``.
* ``wa-send-no-preview``: the bot text goes with ``preview_url`` false.
* ``wa-send-logs``: no log line holds the text, the phone, the ``wamid`` or
  the token.
* ``wa-send-callers``: only the modules of ``_ALLOWED_CALLERS`` import
  ``org_send``, by an absolute or a relative import, or by a string. A reach
  by an attribute, ``getattr`` or a subscript counts too.
* ``wa-out-one-lock``: the webhook and the send take one lock for each
  account.
* ``wa-send-read-failed``: a database fault in the read (the database is
  down, the pool is full, a bad tenant) gives ``read_failed``. Nothing
  raises, and no driver is called.
* ``wa-send-drain``: a write that outlived a cancel completes at shutdown.
  A drain that times out logs ``record_failed``. A write whose cancel never
  ends still lets the drain return, and it lets the loop close.
* ``wa-out-early-order``: the early statuses apply in the order that they
  came, also when the database gives them in another order.
* ``wa-send-drain-call``: ``main.py`` awaits ``drain_pending_writes`` after
  the ``yield`` of ``lifespan`` and before ``drain_audit``. An AST check, so
  a call in a comment or a string does not pass. WB-5b: it also awaits the
  stop of the hand-over consumer (``stop_wa_handover_consumer``) BEFORE
  ``drain_pending_writes``, so a reply write that the stop cancelled is in
  the drain.
* ``wa-send-no-session``: no call of ``send_from_org_number`` sits lexically
  inside a session block, a loop over a session, or a function that takes a
  session. The check is lexical. The comment above the scan names the gaps
  that stay advisory: a caller up the stack, a wrapper, a manual ``begin()``,
  a passed reference and a session parameter with another name.

No test here reaches Meta. The R8 suite is ``test_wa_send_function_r8.py``.
"""
from __future__ import annotations

import ast
import asyncio
import contextlib
import threading
import uuid
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import structlog
from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.whatsapp import core, org_events, org_send

_ROOT = Path(__file__).resolve().parents[2]
_ORG = str(uuid.uuid4())
_ACCOUNT = str(uuid.uuid4())
_CHAT = str(uuid.uuid4())
_PHONE = "919876543210"
_PNID = "1234567890"
_TOKEN = "EAAG-secret-token-wb1c"
_TEXT = "Your order 42 ships today, Ravi."
_WAMID = "wamid.HBgMOTE5ODc2NTQzMjEwFQIAERgS"


# ── The fakes ───────────────────────────────────────────────────────────────


class _Result:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _DB:
    """One fake session. It answers the reads and records the writes."""

    def __init__(self, world, kind: str):
        self.world, self.kind = world, kind

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self.world["sql"].append((self.kind, sql, dict(params or {})))
        if self.kind == "read":
            if self.world.get("read_execute_fault") is not None:
                raise self.world["read_execute_fault"]
            if "FROM wa_chats c" in sql:
                chat = self.world["chat"]
                return _Result([chat] if chat is not None else [])
            if "FROM wa_templates" in sql:
                lang = self.world.get("template_language")
                return _Result([SimpleNamespace(language=lang)] if lang else [])
            raise AssertionError(f"unexpected read: {sql[:60]}")
        if self.world.get("write_delay"):
            await asyncio.sleep(self.world["write_delay"])
        return _Result([])


class _Provider:
    def __init__(self, world):
        self.world = world

    async def send_text(self, to, body, **kwargs):
        self.world["sends"].append(("text", to, body, kwargs))
        self.world["open_at_send"] = list(self.world["open"])
        if self.world.get("fail"):
            raise self.world["fail"]
        return _WAMID

    async def send_template(self, to, name, language, **kwargs):
        self.world["sends"].append(("template", to, name, language, kwargs))
        if self.world.get("fail"):
            raise self.world["fail"]
        return _WAMID


def _chat(**over):
    base = dict(
        id=_CHAT, account_id=_ACCOUNT, wa_chat_id=_PHONE, chat_kind="dm",
        service_window_expires_at=datetime.now(UTC) + timedelta(hours=3),
        organization_id=_ORG, owner_kind="org", account_state=None,
        waba_verified_at=datetime.now(UTC), phone_number_id=_PNID,
        provider="cloud_api")
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture()
def world(monkeypatch: pytest.MonkeyPatch) -> dict:
    state: dict = {"sends": [], "sql": [], "reads": 0, "writes": [], "drivers": 0,
                   "open": [], "chat": _chat()}
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", _ORG, raising=False)
    monkeypatch.setattr(org_send, "current_tenant", lambda: _ORG)

    async def _provider_for_account(db, account_id):
        state["drivers"] += 1
        if state.get("no_driver"):
            raise HTTPException(status_code=404, detail="WhatsApp account not found")
        return _Provider(state), object(), SimpleNamespace()

    @contextlib.asynccontextmanager
    async def _session(org=None):
        kind = "read" if org is None else "write"
        if kind == "read":
            state["reads"] += 1
            if state.get("read_open_fault") is not None:
                raise state["read_open_fault"]
        else:
            state["writes"].append(org)
            if state.get("write_fails"):
                raise RuntimeError("connection lost")
        state["open"].append(kind)
        try:
            yield _DB(state, kind)
        finally:
            state["open"].remove(kind)

    monkeypatch.setattr(core, "_provider_for_account", _provider_for_account)
    monkeypatch.setattr(org_send, "tenant_session", _session)
    return state


async def _send(world, chat=None, *, template_language=None, **kwargs):
    if chat is not None:
        world["chat"] = chat
    world["template_language"] = template_language
    if "text" not in kwargs and "template" not in kwargs:
        kwargs["text"] = _TEXT
    kwargs.setdefault("chat_id", _CHAT)
    return await org_send.send_from_org_number(**kwargs)


def _nothing_happened(world, *, read: bool = True) -> None:
    assert world["sends"] == [], "a refusal called the driver"
    assert world["writes"] == [], "a refusal wrote"
    if not read:
        assert world["reads"] == 0 and world["drivers"] == 0, "a bad input read"


# ── wa-send-refusals ────────────────────────────────────────────────────────

_TEMPLATE = org_send.OrgTemplate(name="order_update", language="en-US")


@pytest.mark.parametrize(("over", "kwargs", "reason"), [
    ({"service_window_expires_at": None}, {}, "window_closed"),
    ({"service_window_expires_at": datetime.now(UTC) - timedelta(seconds=1)}, {},
     "window_closed"),
    ({"account_state": "disabled"}, {}, "number_dead"),
    ({"account_state": "deleted"}, {}, "number_dead"),
    ({"account_state": "offboarded"}, {}, "number_dead"),
    ({"account_state": "disconnected"}, {}, "number_dead"),
    ({"account_state": "some_new_word"}, {}, "number_dead"),
    ({"account_state": "restricted"}, {}, "number_restricted"),
    ({"account_state": "active", "waba_verified_at": None}, {}, "number_unclaimed"),
    ({"account_state": None, "waba_verified_at": None}, {}, "number_unclaimed"),
    ({"owner_kind": "member"}, {}, "not_org_number"),
    ({"organization_id": str(uuid.uuid4())}, {}, "dark"),
    ({"chat_kind": "group"}, {}, "no_groups_capability"),
    ({"provider": "whatsmeow"}, {}, "driver_unsupported"),
    ({}, {"template": _TEMPLATE}, "template_not_approved"),
    ({"account_state": "disabled"}, {"template": _TEMPLATE}, "number_dead"),
    ({"service_window_expires_at": None, "chat_kind": "group"},
     {"template": _TEMPLATE}, "no_groups_capability"),
])
async def test_each_refusal_calls_no_driver_and_writes_no_row(world, over, kwargs, reason):
    result = await _send(world, _chat(**over), **kwargs)
    assert (result.sent, result.reason, result.recorded) == (False, reason, False)
    assert world["drivers"] == 0, "a refusal built the driver"
    _nothing_happened(world)


async def test_a_number_that_meta_refused_calls_no_driver(world, monkeypatch):
    """WS-20 WA-C4a. The check runs after the dead rule and the claim, and it
    is dark behind ``WHATSAPP_REAUTH_ORGS``."""
    marked = {"sync_status": "reauth_needed"}
    assert org_send.number_refusal(_chat(**marked)) is None
    monkeypatch.setattr(get_settings(), "whatsapp_reauth_orgs", _ORG, raising=False)
    result = await _send(world, _chat(**marked))
    assert (result.sent, result.reason) == (False, "number_reauth")
    assert world["drivers"] == 0
    _nothing_happened(world)
    for over, reason in (({"account_state": "disabled"}, "number_dead"),
                         ({"account_state": "restricted"}, "number_restricted"),
                         ({"waba_verified_at": None}, "number_unclaimed"),
                         ({"sync_status": None}, None), ({"sync_status": "importing"}, None)):
        assert org_send.number_refusal(_chat(**{**marked, **over})) == reason


async def test_a_mark_between_the_read_and_the_driver_answers_number_reauth(
    world, monkeypatch,
):
    from gateway.routes.whatsapp.reauth import NumberNeedsReauth

    async def _marked(db, account_id):
        raise NumberNeedsReauth()

    monkeypatch.setattr(core, "_provider_for_account", _marked)
    result = await _send(world)
    assert (result.sent, result.reason) == (False, "number_reauth")
    _nothing_happened(world)


async def test_the_dead_rule_runs_before_the_window(world):
    result = await _send(world, _chat(account_state="disabled",
                                      service_window_expires_at=None))
    assert result.reason == "number_dead"


_NUL, _SURROGATE = "a\x00b", "a\ud800b"


@pytest.mark.parametrize("kwargs", [
    {"text": None},
    {"text": "   "},
    {"text": "x" * (org_send.MAX_TEXT + 1)},
    {"text": "hi", "template": _TEMPLATE},
    {"text": None, "template": org_send.OrgTemplate(name="", language="en")},
    {"text": None, "template": org_send.OrgTemplate(name="a", language="")},
    {"text": "hi", "reply_to": ""},
    # F5: a NUL or a lone surrogate in each value.
    {"text": _NUL},
    {"text": _SURROGATE},
    {"text": "hi", "reply_to": "wamid.\x00"},
    {"text": "hi", "reply_to": _SURROGATE},
    {"text": "hi", "reply_to": "wamid.\n1"},
    {"text": None, "template": org_send.OrgTemplate(name=_NUL, language="en")},
    {"text": None, "template": org_send.OrgTemplate(name=_SURROGATE, language="en")},
    {"text": None, "template": org_send.OrgTemplate(name="a", language=_NUL)},
    {"text": None, "template": org_send.OrgTemplate(name="a", language=_SURROGATE)},
])
async def test_a_bad_request_reads_nothing(world, kwargs):
    result = await org_send.send_from_org_number(chat_id=_CHAT, **kwargs)
    assert result.reason == "bad_request"
    _nothing_happened(world, read=False)


async def test_a_text_may_hold_a_new_line(world):
    result = await _send(world, text="Line one\nLine two")
    assert result.sent and result.recorded


@pytest.mark.parametrize("chat_id", [
    "1; DROP", "", None, 42,
    # F6: forms that `uuid.UUID` takes and Postgres may refuse.
    f"urn:uuid:{_CHAT}", "{" + _CHAT + "}", _CHAT.replace("-", ""),
    f" {_CHAT}", f"{_CHAT}\x00", _CHAT[:-1] + "\ud800",
], ids=[
    # CIV-4e-2: fixed ids. _CHAT is a uuid4 made at import, and each xdist
    # worker must collect the same ids. Fence: test_collection_ids_are_stable.py.
    "sql", "empty", "none", "int", "urn", "braces", "no-dashes",
    "leading-space", "trailing-nul", "lone-surrogate",
])
async def test_a_chat_id_not_in_its_one_form_reads_nothing(world, chat_id):
    result = await org_send.send_from_org_number(chat_id=chat_id, text="hi")
    assert result.reason == "not_found"
    _nothing_happened(world, read=False)


async def test_with_no_bound_tenant_it_reads_nothing(world, monkeypatch):
    monkeypatch.setattr(org_send, "current_tenant", lambda: None)
    result = await _send(world)
    assert result.reason == "no_tenant"
    _nothing_happened(world, read=False)


async def test_a_chat_that_rls_hides_is_not_found(world):
    world["chat"] = None
    result = await org_send.send_from_org_number(chat_id=_CHAT, text="hi")
    assert result.reason == "not_found"
    _nothing_happened(world)


@pytest.mark.parametrize("state", [None, "active", "scheduled_for_disable"])
async def test_a_live_state_sends(world, state):
    result = await _send(world, _chat(account_state=state))
    assert result.sent and result.recorded and result.reason is None


# ── The pass and wa-send-sessions ───────────────────────────────────────────


async def test_a_text_sends_once_with_no_preview_and_writes_one_row(world):
    result = await _send(world, reply_to="wamid.in.1")

    assert result == org_send.OrgSendResult(
        sent=True, reason=None, wa_message_id=_WAMID, send_regime="session",
        recorded=True)
    [(kind, to, body, kwargs)] = world["sends"]
    assert (kind, to, body) == ("text", _PHONE, _TEXT)
    assert kwargs == {"reply_to_wa_message_id": "wamid.in.1", "preview_url": False}
    assert world["open_at_send"] == [], "a session was open while Meta answered"
    assert world["reads"] == 1 and world["writes"] == [_ORG]
    writes = [(s, p) for k, s, p in world["sql"] if k == "write"]
    inserts = [p for s, p in writes if "INSERT INTO wa_messages" in s]
    assert len(inserts) == 1
    assert (inserts[0]["regime"], inserts[0]["template"], inserts[0]["wamid"]) == (
        "session", None, _WAMID)
    order = [s for s, _ in writes]
    timeout = next(i for i, s in enumerate(order) if "lock_timeout" in s)
    lock = next(i for i, s in enumerate(order) if "pg_advisory_xact_lock" in s)
    row = next(i for i, s in enumerate(order) if "INSERT INTO wa_messages" in s)
    early = next(i for i, s in enumerate(order) if "FROM wa_event" in s)
    assert timeout < lock < row < early
    [lock_params] = [p for s, p in writes if "pg_advisory_xact_lock" in s]
    assert lock_params == {"key": f"wa_out:{_ACCOUNT}"}


async def test_an_approved_template_sends_in_its_stored_language(world):
    result = await _send(world, _chat(service_window_expires_at=None),
                         template=_TEMPLATE, template_language="en_US")

    assert result.sent and result.send_regime == "template"
    [(_kind, _to, name, language, _kw)] = world["sends"]
    assert (name, language) == ("order_update", "en_US")
    [(sql, params)] = [(s, p) for k, s, p in world["sql"] if "FROM wa_templates" in s]
    assert params["language"] == "en_us", "en-US and en_US are one form"
    assert "meta_status = 'approved'" in sql


# ── wa-send-driver-failure ──────────────────────────────────────────────────

_REQ = httpx.Request("POST", "https://graph.facebook.com/v21.0/1/messages")


@pytest.mark.parametrize(("exc", "reason"), [
    (httpx.ConnectError("no route", request=_REQ), "send_retry"),
    (httpx.HTTPStatusError("429", request=_REQ,
                           response=httpx.Response(429, request=_REQ)), "send_retry"),
    (httpx.HTTPStatusError("400", request=_REQ,
                           response=httpx.Response(400, request=_REQ)), "send_refused"),
    (httpx.HTTPStatusError("500", request=_REQ,
                           response=httpx.Response(500, request=_REQ)), "send_unsure"),
    (httpx.ReadTimeout("slow", request=_REQ), "send_unsure"),
    (RuntimeError(f"unexpected send response shape: {{'to': '{_PHONE}'}}"),
     "send_unsure"),
])
async def test_a_driver_failure_gives_its_code_and_writes_nothing(world, exc, reason):
    world["fail"] = exc
    with structlog.testing.capture_logs() as events:
        result = await _send(world)
    assert (result.sent, result.reason) == (False, reason)
    assert len(world["sends"]) == 1, "the function sent again"
    assert world["writes"] == []
    assert _PHONE not in repr(events)


def test_reach_and_the_org_send_share_one_classification():
    """F1: one implementation. Reach re-uses it, and the fence of
    ``test_reach_requests.py`` stays as it is."""
    from gateway.reach import whatsapp as reach_whatsapp
    from whatsapp_ingestion.providers import failure

    assert reach_whatsapp.send_failure is failure.send_failure
    src = (_ROOT / "apps/services/gateway/gateway/routes/whatsapp/org_send.py"
           ).read_text(encoding="utf-8")
    assert "gateway.reach" not in src


async def test_a_missing_account_gives_driver_unavailable_and_no_http_error(world):
    world["no_driver"] = True
    result = await _send(world)
    assert result.reason == "driver_unavailable"
    assert world["sends"] == [] and world["writes"] == []


async def test_meta_accepted_and_the_write_failed_never_sends_again(world):
    world["write_fails"] = True
    result = await _send(world)
    assert result == org_send.OrgSendResult(
        sent=True, reason="record_failed", wa_message_id=_WAMID,
        send_regime="session", recorded=False)
    assert len(world["sends"]) == 1


async def test_an_answer_with_no_id_is_unsure_and_writes_nothing(world, monkeypatch):
    async def _blank(self, to, body, **kwargs):
        world["sends"].append(("text", to, body, kwargs))
        return ""

    monkeypatch.setattr(_Provider, "send_text", _blank)
    result = await _send(world)
    assert result.reason == "send_unsure" and world["writes"] == []


# ── wa-send-cancel ──────────────────────────────────────────────────────────


async def test_a_cancel_during_the_write_does_not_stop_the_write(world):
    world["write_delay"] = 0.05
    with structlog.testing.capture_logs() as events:
        call = asyncio.ensure_future(_send(world))
        while not world["writes"]:
            await asyncio.sleep(0.005)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        await asyncio.gather(*list(org_send._PENDING_WRITES))
    names = [e.get("event") for e in events]
    assert "whatsapp.org_send.cancelled_after_send" in names
    assert "whatsapp.org_send.sent" in names, "the write did not go on"
    inserts = [p for k, s, p in world["sql"] if "INSERT INTO wa_messages" in s]
    assert len(inserts) == 1 and len(world["sends"]) == 1


async def test_a_cancel_during_the_meta_call_logs_unsure(world, monkeypatch):
    async def _slow(self, to, body, **kwargs):
        world["sends"].append(("text", to, body, kwargs))
        await asyncio.sleep(10)

    monkeypatch.setattr(_Provider, "send_text", _slow)
    with structlog.testing.capture_logs() as events:
        call = asyncio.ensure_future(_send(world))
        while not world["sends"]:
            await asyncio.sleep(0.005)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
    [line] = [e for e in events if e.get("event") == "whatsapp.org_send.cancelled"]
    assert line["reason"] == "send_unsure"
    assert world["writes"] == []


# ── wa-send-read-failed ─────────────────────────────────────────────────────


def _db_faults():
    import sqlalchemy.exc as sa_exc

    orig = Exception("invalid input syntax for type uuid")
    return [
        ("read_open_fault", OSError("[Errno 111] Connect call failed")),     # DB down
        ("read_open_fault", sa_exc.TimeoutError("QueuePool limit reached")), # pool full
        ("read_execute_fault", sa_exc.DataError("SELECT", {}, orig)),        # bad tenant
        ("read_execute_fault", sa_exc.OperationalError("SELECT", {}, orig)), # link lost
    ]


@pytest.mark.parametrize(("where", "exc"), _db_faults())
async def test_a_database_fault_in_the_read_gives_read_failed(world, where, exc):
    world[where] = exc
    with structlog.testing.capture_logs() as events:
        result = await _send(world)
    assert (result.sent, result.reason, result.recorded) == (False, "read_failed", False)
    assert world["drivers"] == 0 and world["sends"] == [] and world["writes"] == []
    [line] = [e for e in events if e.get("event") == "whatsapp.org_send.read_failed"]
    assert line["error_class"] == type(exc).__name__
    assert _TEXT not in repr(events) and _PHONE not in repr(events)


# ── wa-send-drain ───────────────────────────────────────────────────────────


async def _cancel_during_the_write(world) -> None:
    call = asyncio.ensure_future(_send(world))
    while not world["writes"]:
        await asyncio.sleep(0.005)
    call.cancel()
    with pytest.raises(asyncio.CancelledError):
        await call


async def test_a_write_pending_at_shutdown_completes_in_the_drain(world):
    world["write_delay"] = 0.1
    with structlog.testing.capture_logs() as events:
        await _cancel_during_the_write(world)
        assert org_send._PENDING_WRITES, "no write was pending"
        late = await org_send.drain_pending_writes(timeout=5)
    assert late == 0 and not org_send._PENDING_WRITES
    names = [e.get("event") for e in events]
    assert "whatsapp.org_send.sent" in names
    assert "whatsapp.org_send.record_failed" not in names
    inserts = [p for k, s, p in world["sql"] if "INSERT INTO wa_messages" in s]
    assert len(inserts) == 1 and len(world["sends"]) == 1


async def test_a_drain_that_times_out_logs_record_failed(world):
    world["write_delay"] = 5
    with structlog.testing.capture_logs() as events:
        await _cancel_during_the_write(world)
        late = await org_send.drain_pending_writes(timeout=0.05)
    assert late == 1 and not org_send._PENDING_WRITES
    names = [e.get("event") for e in events]
    assert "whatsapp.org_send.sent" not in names
    [line] = [e for e in events if e.get("event") == "whatsapp.org_send.record_failed"]
    assert (line["reason"], line["account_id"], line["chat_id"]) == (
        "drain_timeout", _ACCOUNT, _CHAT)
    for secret in (_TEXT, _PHONE, _WAMID):
        assert secret not in repr(events)


async def test_a_drain_with_nothing_pending_returns_at_once():
    assert await org_send.drain_pending_writes(timeout=0) == 0


def _stuck_write(world, monkeypatch):
    """A write that waits for ever, and whose cancel waits for ever too: the
    rollback of a session on a stalled database link. A second cancel ends
    it, as the final cancel of ``asyncio.run`` does."""

    async def _record(**_kwargs):
        world["writes"].append("stuck")
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.Event().wait()

    monkeypatch.setattr(org_send, "_record", _record)


async def test_a_write_whose_cancel_never_ends_still_lets_the_drain_return(
    world, monkeypatch,
):
    """F1. The drain waits a bounded grace for the cancel, then it logs
    ``record_failed`` and returns. The hang guard is the ``wait_for``.
    Mutation: await ``gather(*late)`` with no bound, and the guard fires."""
    _stuck_write(world, monkeypatch)
    with structlog.testing.capture_logs() as events:
        await _cancel_during_the_write(world)
        [stuck] = list(org_send._PENDING_WRITES)
        late = await asyncio.wait_for(
            org_send.drain_pending_writes(timeout=0.01, grace=0.01), timeout=10)
    assert late == 1
    assert not stuck.done(), "the cancel of this write never ends by itself"
    names = [e.get("event") for e in events]
    assert "whatsapp.org_send.sent" not in names
    [line] = [e for e in events if e.get("event") == "whatsapp.org_send.record_failed"]
    assert (line["reason"], line["error_class"], line["account_id"], line["chat_id"]) == (
        "drain_timeout", "cancel_not_done", _ACCOUNT, _CHAT)
    # The task left behind: a second cancel ends it.
    stuck.cancel()
    await asyncio.wait([stuck], timeout=10)
    assert stuck.cancelled() and not org_send._PENDING_WRITES


def test_a_write_left_behind_does_not_hold_the_loop_shutdown(world, monkeypatch):
    """F1. ``asyncio.run`` cancels each task that is left at its end. So a
    write whose first cancel did not end lets the loop close. The thread join
    is the hang guard."""
    _stuck_write(world, monkeypatch)
    out: dict = {}

    async def _shutdown() -> None:
        call = asyncio.ensure_future(_send(world))
        while not world["writes"]:
            await asyncio.sleep(0.005)
        call.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await call
        out["late"] = await org_send.drain_pending_writes(timeout=0.01, grace=0.01)
        out["left"] = [t for t in org_send._PENDING_WRITES if not t.done()]

    runner = threading.Thread(target=asyncio.run, args=(_shutdown(),), daemon=True)
    runner.start()
    runner.join(timeout=20)
    assert not runner.is_alive(), "the loop did not close"
    assert out["late"] == 1 and len(out["left"]) == 1
    assert out["left"][0].cancelled() and not org_send._PENDING_WRITES


# ── wa-send-drain-call: main.py awaits the drain before the audit drain ─────


def _own_nodes(fn: ast.AST):
    """Each node of *fn*, but not the nodes of a function inside it. A
    nested function runs only when something calls it."""
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def _shutdown_awaits(source: str) -> list[str]:
    """The name of each awaited call after the ``yield`` of ``lifespan``, in
    the order of the source. A comment is not code, so it is not here."""
    tree = ast.parse(source)
    [fn] = [n for n in ast.walk(tree)
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "lifespan"]
    yields = [n.lineno for n in _own_nodes(fn) if isinstance(n, ast.Yield)]
    assert yields, "lifespan has no yield"
    awaits = [(n.lineno, n.col_offset, _call_name(n.value.func))
              for n in _own_nodes(fn)
              if isinstance(n, ast.Await) and isinstance(n.value, ast.Call)
              and n.lineno > min(yields)]
    return [name for _l, _c, name in sorted(awaits)]


def _drains_in_order(source: str) -> bool:
    names = _shutdown_awaits(source)
    return ("drain_pending_writes" in names and "drain_audit" in names
            and names.index("drain_pending_writes") < names.index("drain_audit"))


_LIFESPAN = """
async def lifespan(app):
    await start()
    yield
{body}
"""


@pytest.mark.parametrize(("body", "ok"), [
    ("    await drain_pending_writes()\n    await drain_audit()", True),
    ("    try:\n        await drain_pending_writes()\n    except Exception:\n"
     "        pass\n    await drain_audit()", True),
    # A comment is not a call.
    ("    # await drain_pending_writes()\n    await drain_audit()", False),
    # The wrong order.
    ("    await drain_audit()\n    await drain_pending_writes()", False),
    # A call with no await only makes a coroutine.
    ("    drain_pending_writes()\n    await drain_audit()", False),
    # A nested function that nothing calls.
    ("    async def later():\n        await drain_pending_writes()\n"
     "    await drain_audit()", False),
    # A string is not a call.
    ("    'await drain_pending_writes()'\n    await drain_audit()", False),
])
def test_the_drain_scan_sees_each_form(body, ok):
    assert _drains_in_order(_LIFESPAN.format(body=body)) is ok


def test_the_gateway_drains_the_writes_at_shutdown_before_the_audit_drain():
    """F2. An AST check, so a commented call fails. ``main.py`` awaits
    ``drain_pending_writes`` after the ``yield`` and before ``drain_audit``."""
    src = (_ROOT / "apps/services/gateway/gateway/main.py").read_text(encoding="utf-8")
    assert _drains_in_order(src), _shutdown_awaits(src)


_CONSUMER_STOP = "stop_wa_handover_consumer"


def _consumer_stops_before_the_drain(source: str) -> bool:
    names = _shutdown_awaits(source)
    return (_CONSUMER_STOP in names and "drain_pending_writes" in names
            and names.index(_CONSUMER_STOP) < names.index("drain_pending_writes"))


@pytest.mark.parametrize(("body", "ok"), [
    (f"    await {_CONSUMER_STOP}()\n    await drain_pending_writes()", True),
    (f"    try:\n        await {_CONSUMER_STOP}()\n    except Exception:\n"
     "        pass\n    await drain_pending_writes()", True),
    # The wrong order: a write that the stop cancels would miss the drain.
    (f"    await drain_pending_writes()\n    await {_CONSUMER_STOP}()", False),
    # A comment is not a call, and a call with no await is no stop.
    (f"    # await {_CONSUMER_STOP}()\n    await drain_pending_writes()", False),
    (f"    {_CONSUMER_STOP}()\n    await drain_pending_writes()", False),
])
def test_the_consumer_stop_scan_sees_each_form(body, ok):
    assert _consumer_stops_before_the_drain(_LIFESPAN.format(body=body)) is ok


def test_the_gateway_stops_the_handover_consumer_before_the_drain():
    """WB-5b (§14.3). ``main.py`` awaits the bounded stop of the hand-over
    consumer before ``drain_pending_writes``. So a reply write that outlived
    the cancel of the consumer completes in the drain."""
    src = (_ROOT / "apps/services/gateway/gateway/main.py").read_text(encoding="utf-8")
    assert _consumer_stops_before_the_drain(src), _shutdown_awaits(src)


# ── wa-out-early-order ──────────────────────────────────────────────────────


async def test_the_early_statuses_apply_in_the_order_they_came(monkeypatch):
    """The database gives the rows in reverse heap order. The sort puts them
    back in the order of ``received_at``, and a tie goes by the rank."""
    from whatsapp_ingestion import persist

    t0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
    rows = [  # the reverse of the order they came
        SimpleNamespace(id="r4", event_id=org_events.status_event_id(_PNID, _WAMID, "read"),
                        received_at=t0 + timedelta(seconds=2)),
        SimpleNamespace(id="r3", event_id=org_events.status_event_id(_PNID, _WAMID, "failed"),
                        received_at=t0 + timedelta(seconds=1)),
        SimpleNamespace(id="r2",
                        event_id=org_events.status_event_id(_PNID, _WAMID, "delivered"),
                        received_at=t0),
        SimpleNamespace(id="r1", event_id=org_events.status_event_id(_PNID, _WAMID, "sent"),
                        received_at=t0),
    ]
    applied: list[str] = []
    done: list[str] = []

    async def _apply(db, account_id, status):
        applied.append(status.status)

    class _EarlyDB:
        async def execute(self, stmt, params=None):
            sql = str(stmt)
            if "FOR UPDATE" in sql:
                return _Result(rows)
            done.append(params["id"])
            return _Result([])

    monkeypatch.setattr(persist, "apply_status", _apply)
    n = await org_events.apply_early_statuses(
        _EarlyDB(), account_id=_ACCOUNT, phone_number_id=_PNID, wamid=_WAMID)
    assert n == 4
    # t0 holds a tie: `sent` ranks below `delivered`.
    assert applied == ["sent", "delivered", "failed", "read"]
    assert done == ["r1", "r2", "r3", "r4"]


# ── wa-send-logs ────────────────────────────────────────────────────────────


async def test_no_log_line_holds_the_text_the_phone_the_wamid_or_the_token(world):
    with structlog.testing.capture_logs() as events:
        await _send(world, _chat())                                   # a pass
        await _send(world, _chat(service_window_expires_at=None))     # a refusal
        world["write_fails"] = True
        await _send(world, _chat())                                   # record_failed
        world["write_fails"] = False
        world["fail"] = RuntimeError(f"{_PHONE} {_TOKEN} {_TEXT}")
        await _send(world, _chat())                                   # a driver error
    names = {e.get("event") for e in events}
    assert {"whatsapp.org_send.sent", "whatsapp.org_send.refused",
            "whatsapp.org_send.record_failed", "whatsapp.org_send.failed"} <= names
    shown = repr(events)
    for secret in (_TEXT, _PHONE, _WAMID, _TOKEN, "Ravi"):
        assert secret not in shown, secret


# ── wa-driver-capabilities ──────────────────────────────────────────────────


def test_each_driver_names_its_own_capability_set():
    from whatsapp_ingestion.providers import factory
    from whatsapp_ingestion.providers.base import BaseWhatsAppProvider
    from whatsapp_ingestion.providers.bridge import BridgeProvider
    from whatsapp_ingestion.providers.cloud_api import WhatsAppCloudProvider

    assert BaseWhatsAppProvider.capabilities == frozenset()
    assert WhatsAppCloudProvider.capabilities == frozenset({"templates", "interactive"})
    assert BridgeProvider.capabilities == frozenset()
    for name, cls in factory._PROVIDERS.items():
        assert "capabilities" in vars(cls), f"{name} does not name its own set"
        assert isinstance(cls.capabilities, frozenset)
        assert not cls.capabilities & {"groups", "coexistence"}, name
        assert factory.capabilities_of(name) == cls.capabilities
    assert factory.capabilities_of("nope") == frozenset()
    assert factory.capabilities_of(None) == frozenset()


# ── wa-send-no-preview ──────────────────────────────────────────────────────


async def test_the_cloud_text_carries_the_preview_flag(monkeypatch):
    from whatsapp_ingestion.providers.cloud_api import WhatsAppCloudProvider

    sent: list[dict] = []

    async def _post(self, payload):  # the one network point of a send
        sent.append(payload)
        return "wamid.x"

    monkeypatch.setattr(WhatsAppCloudProvider, "_post_message", _post)
    p = WhatsAppCloudProvider({"access_token": "t", "phone_number_id": "1"})
    await p.send_text("91", "hi", preview_url=False)
    await p.send_text("91", "hi")
    assert [s["text"]["preview_url"] for s in sent] == [False, True]


# ── wa-out-one-lock ─────────────────────────────────────────────────────────


async def test_one_lock_for_each_account():
    calls: list[tuple[str, dict]] = []

    class _LockDB:
        async def execute(self, stmt, params=None):
            calls.append((str(stmt), dict(params or {})))
            return _Result([])

    await org_events.lock_outbound(_LockDB(), _ACCOUNT.upper())
    assert calls == [(org_events._LOCK_SQL, {"key": f"wa_out:{_ACCOUNT}"})]


def test_the_early_ids_are_the_exact_ids_of_the_webhook():
    words = org_events.status_words()
    assert words == {"pending", "sent", "delivered", "read", "played", "failed"}
    assert org_events.status_event_id(_PNID, _WAMID, "read") == f"{_PNID}:{_WAMID}:read"
    ranks = [org_events.status_rank(w) for w in
             ("pending", "sent", "failed", "delivered", "read", "played")]
    assert ranks == sorted(ranks) and len(set(ranks)) == 6


# ── wa-send-callers ─────────────────────────────────────────────────────────

#: The modules that may import `org_send`. WB-5 and O9 add theirs (§14.3).
#: WB-5b: the hand-over consumer sends the one fixed reply, and its suites
#: read the send. Its sender `_send_reply` takes no session (the scan below).
_ALLOWED_CALLERS = frozenset({
    "tests/unit/test_wa_send_function.py",
    "tests/unit/test_wa_send_function_r8.py",
    "apps/services/gateway/gateway/routes/whatsapp/org_handover.py",
    "tests/unit/test_wa_handover.py",
    "tests/unit/test_wa_handover_r8.py",
    "tests/unit/test_wa_reauth_r8.py",
})
#: The modules that may take only some names of `org_send`, never the send.
#: The gateway shutdown drains the pending writes, and sends nothing. The
#: drain test reads the two bounds of the drain.
_NAMES_ONLY = {
    "apps/services/gateway/gateway/main.py": frozenset({"drain_pending_writes"}),
    # The restart gap counts the bound of the drain.
    "tests/unit/test_gateway_drain.py": frozenset({"DRAIN_TIMEOUT_S", "DRAIN_GRACE_S"}),
}
_SCAN = ("apps", "packages", "scripts", "tests", "evals", "skills")
_IMPORTERS = frozenset({"import_module", "__import__", "import_string",
                        "spec_from_file_location", "find_spec", "resolve_name"})
_WHOLE = "*"


def _call_name(func: ast.AST) -> str:
    """The name of what a call calls: ``f``, ``m.f``, or ``getattr(m, 'f')``."""
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    if (isinstance(func, ast.Call) and _call_name(func.func) == "getattr"
            and len(func.args) >= 2 and isinstance(func.args[1], ast.Constant)
            and isinstance(func.args[1].value, str)):
        return func.args[1].value
    return ""


def _importer_names(tree: ast.AST) -> set[str]:
    """Each name in *tree* that holds an importer: the names of
    ``_IMPORTERS``, and each alias of one. ``from importlib import
    import_module as im``, ``im = importlib.import_module`` and
    ``im = getattr(importlib, "import_module")`` each add ``im``. It repeats
    until no alias is new, so an alias of an alias counts."""
    names = set(_IMPORTERS)
    while True:
        before = len(names)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for a in node.names:
                    if a.name in names and a.asname:
                        names.add(a.asname)
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
                value = node.value
                if value is None:
                    continue
                # A name, an attribute, or a `getattr(m, "f")` call.
                if _call_name(value) not in names:
                    continue
                targets = (node.targets if isinstance(node, ast.Assign)
                           else [node.target])
                names.update(t.id for t in targets if isinstance(t, ast.Name))
        if len(names) == before:
            return names


_SEND_NAME = "send_from_org_number"


def _reach(name: str) -> set[str]:
    """What a reach of *name* takes: the send itself, or the whole module."""
    return {_SEND_NAME} if name == _SEND_NAME else {_WHOLE}


def _org_send_imports(tree: ast.AST) -> set[str]:
    """The names that *tree* takes from ``org_send``, or ``{"*"}`` for the
    whole module. Empty when it imports nothing of it. Each form counts (F3):
    ``import``, ``from ... import``, a relative import, and a call that
    imports by a string, by its own name or an alias
    (``importlib.import_module``, ``__import__``, ``pkgutil.resolve_name``).

    Each reach by an attribute counts too (F5): ``wa.org_send``,
    ``x.send_from_org_number``, ``getattr(wa, "org_send")`` and
    ``vars(wa)["org_send"]``. So an import of the package
    (``import gateway.routes.whatsapp as wa``, ``import_module`` of the
    package) followed by ``wa.org_send.send_from_org_number()`` counts.

    What stays unseen: a name built at run time (``"org_" + "send"``, an
    f-string or a name from config), ``exec`` and ``eval``, and a re-export.
    A re-export is a module that takes the send under the allow list and
    gives it on under another name, so a module outside the list can use it
    with no word of ``org_send`` in its source. The allow list holds test
    files only, so each such module needs a review of the list."""
    importers = _importer_names(tree)
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("org_send", _SEND_NAME):
            found |= _reach(node.attr)
        elif (isinstance(node, ast.Call) and _call_name(node.func) == "getattr"
              and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)
              and node.args[1].value in ("org_send", _SEND_NAME)):
            found |= _reach(node.args[1].value)
        elif (isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant)
              and isinstance(node.slice.value, str)
              and ("org_send" in node.slice.value or node.slice.value == _SEND_NAME)):
            # `vars(wa)["org_send"]`, `sys.modules["...org_send"]`.
            found |= _reach(node.slice.value)
        if isinstance(node, ast.Import):
            if any(a.name == "org_send" or a.name.endswith(".org_send")
                   for a in node.names):
                found.add(_WHOLE)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "org_send" or mod.endswith(".org_send"):
                found.update(a.name for a in node.names)
            if any(a.name == "org_send" for a in node.names):
                found.add(_WHOLE)
        elif (isinstance(node, ast.Call) and _call_name(node.func) in importers
              and any(isinstance(a, ast.Constant) and isinstance(a.value, str)
                      and "org_send" in a.value for a in ast.walk(node))):
            found.add(_WHOLE)
    return found


def _imports_org_send(tree: ast.AST) -> bool:
    return bool(_org_send_imports(tree))


@pytest.mark.parametrize(("source", "imports"), [
    ("from gateway.routes.whatsapp.org_send import send_from_org_number", True),
    ("from gateway.routes.whatsapp import org_send", True),
    ("import gateway.routes.whatsapp.org_send", True),
    ("import gateway.routes.whatsapp.org_send as s", True),
    ("from .org_send import send_from_org_number", True),
    ("from ..org_send import send_from_org_number", True),
    ("from ..whatsapp.org_send import send_from_org_number", True),
    ("from . import org_send", True),
    ("from .. import org_send as s", True),
    ("import importlib\nm = importlib.import_module('gateway.routes.whatsapp.org_send')",
     True),
    ("from importlib import import_module\nm = import_module('.org_send', 'gateway')",
     True),
    ("m = __import__('gateway.routes.whatsapp.org_send')", True),
    # An alias of an importer, and pkgutil.resolve_name.
    ("from importlib import import_module as im\nm = im('gateway.routes.whatsapp.org_send')",
     True),
    ("import importlib\nim = importlib.import_module\n"
     "m = im('gateway.routes.whatsapp.org_send')", True),
    ("import importlib\nim = importlib.import_module\nload = im\n"
     "m = load('gateway.routes.whatsapp.org_send')", True),
    ("import importlib\nim = getattr(importlib, 'import_module')\n"
     "m = im('gateway.routes.whatsapp.org_send')", True),
    ("import importlib\nm = getattr(importlib, 'import_module')("
     "'gateway.routes.whatsapp.org_send')", True),
    ("import importlib as il\nm = il.import_module('gateway.routes.whatsapp.org_send')",
     True),
    ("import pkgutil\nf = pkgutil.resolve_name("
     "'gateway.routes.whatsapp.org_send:send_from_org_number')", True),
    ("from pkgutil import resolve_name as r\n"
     "f = r('gateway.routes.whatsapp.org_send:send_from_org_number')", True),
    # F5: a reach by an attribute, after an import of the package.
    ("import gateway.routes.whatsapp as wa\n"
     "wa.org_send.send_from_org_number(chat_id=c)", True),
    ("import gateway.routes.whatsapp\n"
     "gateway.routes.whatsapp.org_send.send_from_org_number(chat_id=c)", True),
    ("import gateway.routes.whatsapp as wa\ns = getattr(wa, 'org_send')", True),
    ("import importlib\nwa = importlib.import_module('gateway.routes.whatsapp')\n"
     "f = wa.org_send.send_from_org_number", True),
    ("import importlib\nwa = importlib.import_module('gateway.routes.whatsapp')\n"
     "f = getattr(getattr(wa, 'org_send'), 'send_from_org_number')", True),
    ("import gateway.routes.whatsapp as wa\nm = vars(wa)['org_send']", True),
    ("import sys\nm = sys.modules['gateway.routes.whatsapp.org_send']", True),
    ("f = some_module.send_from_org_number", True),
    ("x = 'org_send is a name in a string'", False),
    ("from gateway.routes.whatsapp import org_events", False),
    ("import importlib\nm = importlib.import_module('gateway.routes.whatsapp.core')",
     False),
    ("import importlib\nim = importlib.import_module\nm = im('gateway.routes.whatsapp.core')",
     False),
    ("def im(x):\n    return x\nm = im('org_send')", False),
])
def test_the_caller_scan_sees_each_form(source, imports):
    assert _imports_org_send(ast.parse(source)) is imports


def test_a_names_only_import_shows_its_names():
    tree = ast.parse("from gateway.routes.whatsapp.org_send import drain_pending_writes")
    assert _org_send_imports(tree) == {"drain_pending_writes"}
    tree = ast.parse("from gateway.routes.whatsapp import org_send")
    assert _org_send_imports(tree) == {_WHOLE}
    tree = ast.parse("import gateway.routes.whatsapp as wa\n"
                     "f = wa.org_send.send_from_org_number")
    assert _org_send_imports(tree) == {_WHOLE, _SEND_NAME}
    tree = ast.parse("f = getattr(m, 'send_from_org_number')")
    assert _org_send_imports(tree) == {_SEND_NAME}


def _scan_sources():
    for top in _SCAN:
        for path in (_ROOT / top).rglob("*.py"):
            if "node_modules" in path.parts or ".venv" in path.parts:
                continue
            try:
                source = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            yield path.relative_to(_ROOT).as_posix(), source


def _parse(source: str) -> ast.AST | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            return ast.parse(source)
    except SyntaxError:
        return None


def test_only_the_allowed_callers_import_the_send_function():
    found: set[str] = set()
    for rel, source in _scan_sources():
        if "org_send" not in source and _SEND_NAME not in source:
            continue  # no name, no import: skip the parse
        tree = _parse(source)
        if tree is None:
            continue
        names = _org_send_imports(tree)
        if not names:
            continue
        if rel in _NAMES_ONLY:
            assert names <= _NAMES_ONLY[rel], (rel, sorted(names))
            continue
        found.add(rel)
    assert found <= _ALLOWED_CALLERS, sorted(found - _ALLOWED_CALLERS)
    assert "tests/unit/test_wa_send_function.py" in found, "the scan finds nothing"


# ── wa-send-no-session ──────────────────────────────────────────────────────
#
# The caller calls the send with no open transaction of its own (§14.3 WB-1c).
# The seam keeps no record of an open session in the context, so no runtime
# check is sound. This lexical check is the fence that exists.
#
# It sees a `with` block whose expression names a session, a factory session
# that binds a session name (`async with factory() as db`), a loop over a
# session (`async for d in get_db()`), a parameter with a session name or a
# session type, and an alias of the send. These gaps stay ADVISORY (§14.3):
# a session parameter with another name and no type, a manual `begin()` with
# no `with`, a reference to the send that is passed on (a callback or
# `functools.partial`), a wrapper function that a session holder calls, and
# a holder further up the stack.

_SEND = "send_from_org_number"
_SESSION_WORDS = ("session", "begin", "connect", "transaction", "get_db")
_SESSION_PARAMS = frozenset({"db", "session", "conn", "connection", "tx"})
#: A parameter with one of these words in its type takes a session, by any
#: name (``s: AsyncSession``, ``c: AsyncConnection``).
_SESSION_TYPES = ("session", "connection")


def _holds_session(expr: ast.AST) -> bool:
    text_ = ast.unparse(expr).lower()
    return any(w in text_ for w in _SESSION_WORDS)


def _item_holds_session(item: ast.withitem) -> bool:
    """A ``with`` item holds a session by its expression, or by the name that
    it binds: ``async with factory() as db`` holds one."""
    if _holds_session(item.context_expr):
        return True
    target = item.optional_vars
    return isinstance(target, ast.Name) and target.id in _SESSION_PARAMS


def _takes_session(args: ast.arguments) -> bool:
    params = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    if any(a.arg in _SESSION_PARAMS for a in params):
        return True
    if any(a.annotation is not None
           and any(w in ast.unparse(a.annotation).lower() for w in _SESSION_TYPES)
           for a in params):
        return True
    defaults = [*args.defaults, *[d for d in args.kw_defaults if d is not None]]
    return any("get_db" in ast.unparse(d) for d in defaults)


def _send_names(tree: ast.AST) -> set[str]:
    """The send and each alias of it: ``from ... import send as s``, and a
    name that holds it (``f = org_send.send_from_org_number``), also an alias
    of an alias."""
    names = {_SEND}
    while True:
        before = len(names)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                names.update(a.asname for a in node.names if a.name == _SEND and a.asname)
            elif (isinstance(node, ast.Assign)
                  and isinstance(node.value, (ast.Name, ast.Attribute))
                  and _call_name(node.value) in names):
                names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        if len(names) == before:
            return names


def _sends_inside_a_session(tree: ast.AST) -> list[int]:
    """The line of each call of the send that sits lexically inside a
    ``with`` block that holds a session, in the body of a loop over a session
    (``async for db in get_db()``), or inside a function that takes a
    session. A nested function inside such a block counts too."""
    sends = _send_names(tree)
    hits: list[int] = []

    def visit(node: ast.AST, inside: bool) -> None:
        if isinstance(node, (ast.With, ast.AsyncWith)):
            holds = any(_item_holds_session(i) for i in node.items)
            for item in node.items:
                visit(item.context_expr, inside)
            for child in node.body:
                visit(child, inside or holds)
            return
        if isinstance(node, (ast.For, ast.AsyncFor)):
            holds = _holds_session(node.iter)
            visit(node.iter, inside)
            for child in node.body:
                visit(child, inside or holds)
            for child in node.orelse:
                visit(child, inside)
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            inside = inside or _takes_session(node.args)
        if (isinstance(node, ast.Call) and _call_name(node.func) in sends and inside):
            hits.append(node.lineno)
        for child in ast.iter_child_nodes(node):
            visit(child, inside)

    visit(tree, False)
    return hits


@pytest.mark.parametrize(("source", "hit"), [
    ("async def f():\n    async with tenant_session() as db:\n"
     "        await send_from_org_number(chat_id=c, text=t)\n", True),
    ("async def f():\n    async with get_session_factory()() as s, s.begin():\n"
     "        await org_send.send_from_org_number(chat_id=c, text=t)\n", True),
    ("async def f(db=Depends(get_db)):\n"
     "    await send_from_org_number(chat_id=c, text=t)\n", True),
    ("async def f(db):\n    await send_from_org_number(chat_id=c, text=t)\n", True),
    ("from x.org_send import send_from_org_number as s\n"
     "async def f():\n    async with tenant_session() as db:\n"
     "        await s(chat_id=c, text=t)\n", True),
    ("async def f():\n    async with tenant_session() as db:\n"
     "        async def g():\n            await send_from_org_number(chat_id=c)\n"
     "        await g()\n", True),
    # F6: a factory session, a loop over get_db, a typed parameter, an alias.
    ("async def f():\n    async with factory() as db:\n"
     "        await send_from_org_number(chat_id=c)\n", True),
    ("async def f():\n    async for d in get_db():\n"
     "        await send_from_org_number(chat_id=c)\n", True),
    ("async def f(s: AsyncSession):\n    await send_from_org_number(chat_id=c)\n", True),
    ("async def f(c: 'AsyncConnection'):\n    await send_from_org_number(chat_id=c)\n",
     True),
    ("send = org_send.send_from_org_number\nasync def f():\n"
     "    async with tenant_session() as db:\n        await send(chat_id=c)\n", True),
    # The right shape: read and close, then send.
    ("async def f():\n    async with tenant_session() as db:\n"
     "        chat = await pick(db)\n"
     "    await send_from_org_number(chat_id=chat, text=t)\n", False),
    ("async def f():\n    with capture_logs():\n"
     "        await send_from_org_number(chat_id=c, text=t)\n", False),
    ("async def f(items):\n    for item in items:\n"
     "        await send_from_org_number(chat_id=item)\n", False),
    ("async def f():\n    async with lock as held:\n"
     "        await send_from_org_number(chat_id=c)\n", False),
])
def test_the_session_scan_sees_each_form(source, hit):
    assert bool(_sends_inside_a_session(ast.parse(source))) is hit


def test_no_caller_sends_inside_a_session():
    found: dict[str, list[int]] = {}
    for rel, source in _scan_sources():
        if _SEND not in source:
            continue
        tree = _parse(source)
        if tree is None:
            continue
        lines = _sends_inside_a_session(tree)
        if lines:
            found[rel] = lines
    assert found == {}, found


def test_the_send_function_has_no_route():
    tree = ast.parse((_ROOT / "apps/services/gateway/gateway/routes/whatsapp/"
                      "org_send.py").read_text(encoding="utf-8"))
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any((m or "").startswith("fastapi") for m in imported)
    decorated = [d for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)
                 for d in n.decorator_list]
    assert decorated == [], "the send function has no route"
    raised = [n for n in ast.walk(tree) if isinstance(n, ast.Raise)]
    assert all(r.exc is None for r in raised), "it raises only a re-raise of a cancel"
