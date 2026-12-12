"""``approval.record``: a plain human approval (task 6287, AROH-DEMO S4b).

The handler records the decision and calls nothing outside. These tests run
the real ``action_broker.approve`` and ``reject`` over a fake
``tenant_session``, with a tenant bound, as ``test_action_broker.py`` does.
They need no database.

They show:

* Approve of an ``approval.record`` row ends ``applied``, with no error, and
  the row's result carries the kind, the summary and the decision.
* An unknown kind, a missing kind, ``args`` that is not a dict and an empty
  payload still end ``applied``.
* Approve makes no outbound call: each socket, SMTP and HTTP door raises, and
  none is called. The module imports no network library.
* Decline (``reject``) ends ``rejected`` and runs no handler.
* An auto-apply proposal, which no person decides, records no approval.
* ``register_handlers`` is idempotent, and ``main.py`` calls it.
"""

from __future__ import annotations

import ast
import asyncio
import json
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from action_broker import broker
from action_broker.broker import AuditEvent, approve, clear_action_handlers, reject
from gateway.routes import approval_record
from gateway.routes.approval_record import ACTION, register_handlers

_ROOT = Path(__file__).resolve().parents[2]
_MODULE = _ROOT / "apps/services/gateway/gateway/routes/approval_record.py"
_MAIN = _ROOT / "apps/services/gateway/gateway/main.py"
_ORG = "00000000-0000-0000-0000-0000000000b7"


class _FakeResult:
    def __init__(self, rows, rowcount=0):
        self._rows = rows
        self.rowcount = rowcount

    def mappings(self):
        return self

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None


class _FakeSession:
    """Records each statement, and answers the preset row to a SELECT."""

    def __init__(self):
        self.executed: list[tuple[str, dict | None]] = []
        self.select_rows: list[dict] = []

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.executed.append((sql, params))
        verb = sql.lstrip().upper()
        if verb.startswith("SELECT"):
            return _FakeResult(self.select_rows)
        if verb.startswith("UPDATE"):
            return _FakeResult([], rowcount=1)
        return _FakeResult([])

    def updates(self) -> list[dict]:
        return [p or {} for s, p in self.executed if s.lstrip().upper().startswith("UPDATE")]


@pytest.fixture(autouse=True)
def _clean_handlers():
    clear_action_handlers()
    yield
    clear_action_handlers()


@pytest.fixture
def db(monkeypatch):
    """A fake ``tenant_session`` with a tenant bound, and a captured audit."""
    import acb_graph
    from acb_common.db import bind_tenant, release_tenant
    from acb_graph.db import TenantUnbound

    fake = _FakeSession()
    fake.tenants = []
    fake.audit: list[AuditEvent] = []

    @contextmanager
    def _tenant_session(org=None):
        if not org:
            raise TenantUnbound("no tenant")
        fake.tenants.append(org)
        yield fake

    monkeypatch.setattr(acb_graph, "tenant_session", _tenant_session)
    monkeypatch.setattr(acb_graph, "get_session", lambda: fake)
    monkeypatch.setattr(broker, "record", fake.audit.append)
    token = bind_tenant(_ORG)
    try:
        yield fake
    finally:
        release_tenant(token)


def _row(payload, *, target="po:PO-2026-0412", actor="agent:procurement",
         authority="suggest") -> dict:
    """A pending ``approval.record`` row, as a SELECT reads it."""
    return {
        "id": uuid4(),
        "actor": actor,
        "action": ACTION,
        "target": target,
        "payload": payload,
        "authority": authority,
        "destructive": True,
        "disposition": "needs_approval",
        "status": "pending",
    }


def _approve(db, row) -> dict:
    db.select_rows = [row]
    return asyncio.run(approve(str(row["id"]), "approver@acme.example"))


def _stored_result(db) -> dict:
    applied = [u for u in db.updates() if u.get("status") == "applied"]
    assert len(applied) == 1
    return json.loads(applied[0]["result"])


# ── Approve ──────────────────────────────────────────────────────────────────

def test_approve_ends_applied_with_the_decision_recorded(db):
    register_handlers()
    row = _row({"kind": "purchase_order", "summary": "PO-2026-0412: 40 spindles",
                "args": {"vendor": "Acme Tools", "amount": 182000}})
    res = _approve(db, row)

    assert res["ok"] is True
    assert res["status"] == "applied"
    assert "error" not in res
    assert [u["status"] for u in db.updates()] == ["approved", "applied"]
    assert db.updates()[0]["reviewed_by"] == "approver@acme.example"
    stored = _stored_result(db)
    record = stored["result"]
    assert stored["ok"] is True
    assert record["recorded"] is True
    assert record["decision"] == "approved"
    assert record["kind"] == "purchase_order"
    assert record["summary"] == "PO-2026-0412: 40 spindles"
    assert record["target"] == "po:PO-2026-0412"
    assert record["proposed_by"] == "agent:procurement"
    assert record["args"] == {"vendor": "Acme Tools", "amount": 182000}
    assert res["result"] == record
    # Every read and write went through the bound tenant (R5).
    assert db.tenants and set(db.tenants) == {_ORG}


def test_approve_writes_the_normal_audit_event_with_the_approver(db):
    register_handlers()
    _approve(db, _row({"kind": "leave", "summary": "Two days off"}, target="leave:asha"))
    actions = [e.action for e in db.audit]
    assert f"execute:{ACTION}" in actions
    event = next(e for e in db.audit if e.action == f"execute:{ACTION}")
    assert event.payload.get("member") == "approver@acme.example"
    assert event.organization_id == _ORG
    assert not any(a.startswith("execute_refused") for a in actions)


def test_a_note_in_the_payload_is_recorded(db):
    register_handlers()
    _approve(db, _row({"kind": "discount", "summary": "12% off", "note": "Year-end deal"},
                      target="deal:DL-2047"))
    assert _stored_result(db)["result"]["note"] == "Year-end deal"


@pytest.mark.parametrize(
    ("payload", "kind"),
    [
        ({"kind": "a_kind_nobody_knows", "summary": "x", "args": {}}, "a_kind_nobody_knows"),
        ({"summary": "no kind"}, None),
        ({"kind": "overtime", "args": "not a dict"}, "overtime"),
        ({"kind": "capex", "args": ["a", "list"]}, "capex"),
        ({}, None),
        (None, None),
        ({"kind": 7, "summary": 12}, "7"),
    ],
)
def test_an_odd_payload_still_ends_applied(db, payload, kind):
    register_handlers()
    res = _approve(db, _row(payload))
    assert res["ok"] is True and res["status"] == "applied"
    assert not any(u.get("status") == "failed" for u in db.updates())
    record = _stored_result(db)["result"]
    assert record["kind"] == kind
    assert isinstance(record["args"], dict)


def test_the_recorded_fields_are_bounded(db):
    register_handlers()
    big = {"kind": "k" * 500, "summary": "s" * 5000, "note": "n" * 5000,
           "args": {"blob": "b" * 10_000}}
    res = _approve(db, _row(big, target="t" * 900, actor="a" * 900))
    assert res["status"] == "applied"
    record = _stored_result(db)["result"]
    assert len(record["kind"]) == approval_record.KIND_MAX
    assert len(record["summary"]) == approval_record.SUMMARY_MAX
    assert len(record["note"]) == approval_record.NOTE_MAX
    assert len(record["target"]) == approval_record.TARGET_MAX
    assert len(record["proposed_by"]) == approval_record.ACTOR_MAX
    assert record["args"] == {} and record["args_truncated"] is True


# ── No person, no record ─────────────────────────────────────────────────────

def test_auto_apply_through_submit_records_no_approval(db):
    """``submit`` with an auto-apply disposition runs ``execute`` with no
    person. The handler refuses, so nothing reads as approved."""
    from action_broker.broker import AuthorityTier, propose, submit

    register_handlers()
    for authority, destructive in ((AuthorityTier.SUGGEST_APPLY, False),
                                   (AuthorityTier.AUTONOMOUS, True)):
        proposal = propose("agent:procurement", ACTION, "po:PO-2026-0412",
                           {"kind": "purchase_order", "summary": "x"},
                           authority, destructive=destructive)
        res = asyncio.run(submit(proposal))
        assert res["ok"] is False and res["status"] == "failed", res
        assert "suggest" in res["error"]


def test_a_row_with_the_authority_autonomous_fails_on_approve(db):
    register_handlers()
    res = _approve(db, _row({"kind": "leave", "summary": "x"}, authority="autonomous"))
    assert res["ok"] is False and res["status"] == "failed"
    assert [u["status"] for u in db.updates()] == ["approved", "failed"]


def test_a_row_marked_auto_apply_with_the_authority_suggest_still_applies(db):
    """The check reads the authority, not the ``disposition`` column."""
    register_handlers()
    row = _row({"kind": "leave", "summary": "x"})
    row["disposition"] = "auto_apply"
    row["destructive"] = False
    res = _approve(db, row)
    assert res["ok"] is True and res["status"] == "applied"


# ── No outbound call ─────────────────────────────────────────────────────────

def test_approve_makes_no_outbound_call(db, monkeypatch):
    import smtplib
    import socket

    import httpx

    calls: list[str] = []

    def _door(name):
        def _refuse(*_a, **_k):
            calls.append(name)
            raise AssertionError(f"approval.record reached {name}")
        return _refuse

    monkeypatch.setattr(socket.socket, "connect", _door("socket.connect"))
    monkeypatch.setattr(socket.socket, "connect_ex", _door("socket.connect_ex"))
    monkeypatch.setattr(socket, "create_connection", _door("socket.create_connection"))
    monkeypatch.setattr(smtplib, "SMTP", _door("smtplib.SMTP"))
    monkeypatch.setattr(smtplib, "SMTP_SSL", _door("smtplib.SMTP_SSL"))
    monkeypatch.setattr(httpx.AsyncClient, "send", _door("httpx.AsyncClient.send"))
    monkeypatch.setattr(httpx.Client, "send", _door("httpx.Client.send"))
    monkeypatch.setattr(asyncio.BaseEventLoop, "create_connection",
                        _door("asyncio.create_connection"))

    register_handlers()
    res = _approve(db, _row({"kind": "credit_limit", "summary": "Raise to 5 lakh",
                             "args": {"customer": "Acme"}}, target="deal:DL-2047"))
    assert res["ok"] is True and res["status"] == "applied"
    assert calls == []


#: The modules that can reach a network, a mail server or another app.
_FORBIDDEN_IMPORTS = (
    "httpx", "requests", "aiohttp", "smtplib", "aiosmtplib", "socket", "urllib",
    "http", "asyncio", "subprocess", "sqlalchemy", "acb_graph", "acb_common.db",
)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_the_module_imports_nothing_that_reaches_outside():
    names = _imports(_MODULE)
    for name in names:
        root = name.split(".")[0]
        assert root not in _FORBIDDEN_IMPORTS and name not in _FORBIDDEN_IMPORTS, name
        assert not name.startswith("gateway."), name
    # The allow-list: the standard library it uses and the broker registry.
    assert names <= {"__future__", "json", "typing", "action_broker.broker"}, names


# ── Decline ──────────────────────────────────────────────────────────────────

def test_decline_ends_rejected_and_runs_no_handler(db, monkeypatch):
    seen: list = []

    async def _spy(proposal):
        seen.append(proposal)
        return {"ok": True}

    monkeypatch.setattr(approval_record, "_record_handler", _spy)
    register_handlers()
    assert broker._HANDLERS[ACTION] is _spy

    res = reject(str(uuid4()), "approver@acme.example")
    assert res["ok"] is True and res["status"] == "rejected"
    assert seen == []
    updates = db.updates()
    assert [u["status"] for u in updates] == ["rejected"]
    assert updates[0]["reviewed_by"] == "approver@acme.example"
    assert updates[0]["only_from"] == "pending"
    assert "action_rejected" in [e.action for e in db.audit]


# ── Registration and wiring ──────────────────────────────────────────────────

def test_register_handlers_is_idempotent():
    assert ACTION == "approval.record"
    assert ACTION not in broker._HANDLERS
    register_handlers()
    register_handlers()
    assert broker._HANDLERS[ACTION] is approval_record._record_handler


def test_main_wires_the_registration():
    source = _MAIN.read_text(encoding="utf-8")
    assert "from gateway.routes.approval_record import register_handlers" in source
    assert "_register_approval_record()" in source
