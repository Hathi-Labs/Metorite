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
  ``org_send``, by an absolute or a relative import, or by a string.
* ``wa-out-one-lock``: the webhook and the send take one lock for each
  account.

No test here reaches Meta. The R8 suite is ``test_wa_send_function_r8.py``.
"""
from __future__ import annotations

import ast
import asyncio
import contextlib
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
_ALLOWED_CALLERS = frozenset({
    "tests/unit/test_wa_send_function.py",
    "tests/unit/test_wa_send_function_r8.py",
})
_SCAN = ("apps", "packages", "scripts", "tests", "evals", "skills")
_IMPORTERS = frozenset({"import_module", "__import__", "import_string",
                        "spec_from_file_location", "find_spec"})


def _imports_org_send(tree: ast.AST) -> bool:
    """True when *tree* imports ``org_send`` in any form (F3): ``import``,
    ``from ... import``, a relative import, or a call that imports by a
    string (``importlib.import_module``, ``__import__``)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(a.name == "org_send" or a.name.endswith(".org_send")
                   for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "org_send" or mod.endswith(".org_send"):
                return True
            if any(a.name == "org_send" for a in node.names):
                return True
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name in _IMPORTERS and any(
                    isinstance(a, ast.Constant) and isinstance(a.value, str)
                    and "org_send" in a.value for a in ast.walk(node)):
                return True
    return False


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
    ("x = 'org_send is a name in a string'", False),
    ("from gateway.routes.whatsapp import org_events", False),
    ("import importlib\nm = importlib.import_module('gateway.routes.whatsapp.core')",
     False),
])
def test_the_caller_scan_sees_each_form(source, imports):
    assert _imports_org_send(ast.parse(source)) is imports


def test_only_the_allowed_callers_import_the_send_function():
    found: set[str] = set()
    for top in _SCAN:
        for path in (_ROOT / top).rglob("*.py"):
            if "node_modules" in path.parts or ".venv" in path.parts:
                continue
            try:
                source = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if "org_send" not in source:  # no name, no import: skip the parse
                continue
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", SyntaxWarning)
                    tree = ast.parse(source)
            except SyntaxError:
                continue
            if _imports_org_send(tree):
                found.add(path.relative_to(_ROOT).as_posix())
    assert found <= _ALLOWED_CALLERS, sorted(found - _ALLOWED_CALLERS)
    assert "tests/unit/test_wa_send_function.py" in found, "the scan finds nothing"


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
