"""Action Broker core — authority policy + fail-closed executor (audit BO-1).

The broker is the one component allowed to write back to source systems
(AGENTS.md non-negotiable #4). These lock the authority-tier disposition policy
and the fail-closed executor. No handlers are registered by default, so the
broker cannot perform any real write — it is inert until wired in.
"""
from __future__ import annotations

import asyncio
from typing import Any

import pytest
from action_broker import (
    ActionProposal,
    AuthorityTier,
    Disposition,
    approve,
    clear_action_handlers,
    decide_disposition,
    enqueue,
    execute,
    list_pending,
    propose,
    register_action_handler,
    reject,
    submit,
)


@pytest.fixture(autouse=True)
def _clean_handlers():
    clear_action_handlers()
    yield
    clear_action_handlers()


# ── Fake DB — makes this whole file hermetic (no live Postgres) ───────────────
# The broker's persistence + acb_audit.record() both go through
# ``acb_graph.get_session``. Patching it to an in-memory fake keeps every test
# DB-free (also fixes the Windows "unit run hangs on a real connect" foot-gun).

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
    """Records executed statements; returns preset rows for SELECTs."""

    def __init__(self, select_rows=None):
        self.executed: list[tuple[str, dict | None]] = []
        self.select_rows = select_rows if select_rows is not None else []
        #: What an UPDATE reports it changed. 0 models "no such pending row".
        self.update_rowcount = 1
        #: A test sets this to fail or to refuse one UPDATE, by its parameters.
        #: It may raise, or return the row count.
        self.on_update = None

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.executed.append((sql, params))
        if sql.lstrip().upper().startswith("SELECT"):
            return _FakeResult(self.select_rows)
        if sql.lstrip().upper().startswith("UPDATE"):
            if self.on_update is not None:
                return _FakeResult([], rowcount=self.on_update(params))
            return _FakeResult([], rowcount=self.update_rowcount)
        return _FakeResult([])

    def add(self, *_a, **_k):  # acb_audit.record() calls sess.add(AuditRow)
        pass

    def commit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def statements(self, verb: str) -> list[dict | None]:
        return [p for s, p in self.executed if s.lstrip().upper().startswith(verb)]


_ORG = "00000000-0000-0000-0000-0000000000a1"


@pytest.fixture(autouse=True)
def _fake_db(monkeypatch):
    """Route the broker's ``tenant_session`` and the audit's ``get_session``
    to one fake session, with a tenant bound (H-201). The fake seam refuses
    no tenant, as the real one does, and records each tenant it binds."""
    from contextlib import contextmanager

    import acb_graph
    from acb_common.db import bind_tenant, release_tenant
    from acb_graph.db import TenantUnbound

    fake = _FakeSession()
    fake.tenants = []

    @contextmanager
    def _tenant_session(org=None):
        if not org:
            raise TenantUnbound("no tenant")
        fake.tenants.append(org)
        yield fake

    monkeypatch.setattr(acb_graph, "get_session", lambda: fake)
    monkeypatch.setattr(acb_graph, "tenant_session", _tenant_session)
    token = bind_tenant(_ORG)
    try:
        yield fake
    finally:
        release_tenant(token)


# ── Authority-tier policy ────────────────────────────────────────────────────

def test_read_authority_rejects_all_writes():
    assert decide_disposition(AuthorityTier.READ, destructive=False) is Disposition.REJECTED
    assert decide_disposition(AuthorityTier.READ, destructive=True) is Disposition.REJECTED


def test_autonomous_auto_applies():
    assert decide_disposition(AuthorityTier.AUTONOMOUS, destructive=True) is Disposition.AUTO_APPLY


def test_suggest_always_needs_approval():
    assert decide_disposition(AuthorityTier.SUGGEST, destructive=False) is Disposition.NEEDS_APPROVAL


def test_suggest_apply_fails_closed_on_destructive():
    # Reversible → auto; destructive/outward → human (fail closed).
    assert decide_disposition(AuthorityTier.SUGGEST_APPLY, destructive=False) is Disposition.AUTO_APPLY
    assert decide_disposition(AuthorityTier.SUGGEST_APPLY, destructive=True) is Disposition.NEEDS_APPROVAL


def test_propose_defaults_to_destructive_and_computes_disposition():
    # Un-annotated action defaults destructive=True → SUGGEST_APPLY needs a human.
    p = propose("agent:sales", "zoho.email", "deal:1", {"body": "hi"})
    assert p.destructive is True
    assert p.disposition is Disposition.NEEDS_APPROVAL
    # An action explicitly marked reversible auto-applies under SUGGEST_APPLY.
    p2 = propose("agent:sales", "clickup.status_read_cache", "task:1", {}, destructive=False)
    assert p2.disposition is Disposition.AUTO_APPLY


# ── Fail-closed executor ─────────────────────────────────────────────────────

def _mk(action: str, disposition: Disposition) -> ActionProposal:
    from uuid import uuid4
    return ActionProposal(
        id=uuid4(), actor="agent:x", action=action, target="t:1",
        payload={}, authority=AuthorityTier.SUGGEST_APPLY, disposition=disposition,
    )


def test_execute_refuses_action_with_no_handler():
    res = asyncio.run(execute(_mk("clickup.comment", Disposition.AUTO_APPLY)))
    assert res["ok"] is False
    assert "no handler" in res["error"]


def test_execute_never_runs_a_rejected_proposal():
    called = []
    register_action_handler("clickup.comment", lambda p: called.append(p))
    res = asyncio.run(execute(_mk("clickup.comment", Disposition.REJECTED)))
    assert res["ok"] is False
    assert not called  # rejected → handler never invoked


def test_execute_runs_registered_handler():
    seen: list[ActionProposal] = []

    async def _handler(p: ActionProposal):
        seen.append(p)
        return "written"

    register_action_handler("clickup.comment", _handler)
    res = asyncio.run(execute(_mk("clickup.comment", Disposition.AUTO_APPLY)))
    assert res["ok"] is True
    assert res["result"] == "written"
    assert len(seen) == 1


def test_execute_reports_a_refusal_of_the_handler_as_a_failure():
    """H-328 part (b): the handler of ``workflow.resume_run`` answers
    ``{"ok": False, "error": ...}`` for a run that it will not resume. That is a
    refusal. ``execute`` used to wrap every answer as ``ok: True``, so the
    approver saw a success when nothing ran."""

    async def _handler(p: ActionProposal):
        return {"ok": False, "error": "This run stopped at its gate."}

    register_action_handler("clickup.comment", _handler)
    res = asyncio.run(execute(_mk("clickup.comment", Disposition.AUTO_APPLY)))
    assert res["ok"] is False
    assert res["error"] == "This run stopped at its gate."
    assert res["result"] == {"ok": False, "error": "This run stopped at its gate."}


def test_execute_keeps_a_handler_answer_without_ok_false_as_a_success():
    """Only an explicit ``ok: False`` is a refusal. The other handlers return
    a result with no ``ok`` key, or ``ok: True``, and both stay a success."""

    async def _handler(p: ActionProposal):
        return {"sent": 0, "failed": 0, "total": 0}

    register_action_handler("clickup.comment", _handler)
    res = asyncio.run(execute(_mk("clickup.comment", Disposition.AUTO_APPLY)))
    assert res == {"ok": True, "result": {"sent": 0, "failed": 0, "total": 0}}

    async def _handler_ok(p: ActionProposal):
        return {"ok": True, "pushed": 1}

    register_action_handler("clickup.comment", _handler_ok)
    res = asyncio.run(execute(_mk("clickup.comment", Disposition.AUTO_APPLY)))
    assert res["ok"] is True and res["result"] == {"ok": True, "pushed": 1}


# ── Approval queue: enqueue / submit routing / approve / reject ───────────────

def _pending_row(action: str = "clickup.comment") -> dict:
    """A row shaped like a SELECT from pending_actions (JSONB payload → dict)."""
    from uuid import uuid4
    return {
        "id": uuid4(),
        "actor": "agent:sales",
        "action": action,
        "target": "task:1",
        "payload": {"body": "hi"},
        "authority": "suggest+apply",
        "destructive": True,
        "disposition": "needs_approval",
        "status": "pending",
    }


def test_enqueue_persists_and_returns_proposal_id(_fake_db):
    p = propose("agent:sales", "clickup.comment", "task:1", {"body": "hi"})
    row_id = enqueue(p)
    assert row_id == str(p.id)
    inserts = _fake_db.statements("INSERT")
    assert any(params and params.get("action") == "clickup.comment" for params in inserts)


def test_submit_auto_apply_executes_now():
    seen: list = []

    async def _h(p):
        seen.append(p)
        return "written"

    register_action_handler("clickup.comment", _h)
    p = propose("agent:x", "clickup.comment", "task:1", {}, authority=AuthorityTier.AUTONOMOUS)
    res = asyncio.run(submit(p))
    assert res["status"] == "applied" and res["ok"] is True
    assert len(seen) == 1  # handler actually ran


def test_submit_needs_approval_enqueues_without_executing(_fake_db):
    called: list = []
    register_action_handler("clickup.comment", lambda p: called.append(p))
    # suggest+apply + destructive → NEEDS_APPROVAL
    p = propose("agent:sales", "clickup.comment", "task:1", {"body": "hi"})
    assert p.disposition is Disposition.NEEDS_APPROVAL
    res = asyncio.run(submit(p))
    assert res["status"] == "pending"
    assert res["action_id"] == str(p.id)
    assert not called                       # nothing executed
    assert _fake_db.statements("INSERT")     # it was queued instead


def test_submit_rejected_is_refused():
    called: list = []
    register_action_handler("clickup.comment", lambda p: called.append(p))
    p = propose("agent:ro", "clickup.comment", "task:1", {}, authority=AuthorityTier.READ)
    res = asyncio.run(submit(p))
    assert res["status"] == "rejected" and res["ok"] is False
    assert not called


def test_approve_missing_action_fails_closed():
    # fake_db has no rows → _load_proposal returns (None, None)
    res = asyncio.run(approve("00000000-0000-0000-0000-000000000000", "user:vijay"))
    assert res["ok"] is False
    assert "no pending action" in res["error"]


def test_approve_runs_handler_and_marks_applied(_fake_db):
    row = _pending_row()
    _fake_db.select_rows = [row]
    seen: list = []

    async def _h(p):
        seen.append(p)
        return "ok"

    register_action_handler("clickup.comment", _h)
    res = asyncio.run(approve(str(row["id"]), "user:vijay"))
    assert res["ok"] is True and res["status"] == "applied"
    assert len(seen) == 1
    # last status write transitions the row to 'applied'
    updates = _fake_db.statements("UPDATE")
    assert any(p and p.get("status") == "applied" for p in updates)


def test_approve_shows_the_approver_a_refusal_of_the_handler(_fake_db):
    """H-328 part (b), the approval door. A paused run that the resume refuses
    ran nothing. The approver must read that, and the row must not say
    ``applied``."""
    row = _pending_row()
    _fake_db.select_rows = [row]

    async def _h(p):
        return {"ok": False, "error": "This run stopped at its gate."}

    register_action_handler("clickup.comment", _h)
    res = asyncio.run(approve(str(row["id"]), "user:vijay"))
    assert res["ok"] is False and res["status"] == "failed"
    assert res["error"] == "This run stopped at its gate."
    updates = _fake_db.statements("UPDATE")
    assert any(p and p.get("status") == "failed" for p in updates)
    assert not any(p and p.get("status") == "applied" for p in updates)


def test_approve_non_pending_is_refused(_fake_db):
    row = _pending_row()
    row["status"] = "applied"          # already handled
    _fake_db.select_rows = [row]
    called: list = []
    register_action_handler("clickup.comment", lambda p: called.append(p))
    res = asyncio.run(approve(str(row["id"]), "user:vijay"))
    assert res["ok"] is False
    assert not called


def test_reject_marks_rejected_and_never_executes(_fake_db):
    called: list = []
    register_action_handler("clickup.comment", lambda p: called.append(p))
    res = reject("11111111-1111-1111-1111-111111111111", "user:vijay")
    assert res["status"] == "rejected"
    assert not called
    updates = _fake_db.statements("UPDATE")
    assert any(p and p.get("status") == "rejected" for p in updates)


def test_reject_changes_only_a_row_that_is_still_pending(_fake_db):
    reject("11111111-1111-1111-1111-111111111111", "user:vijay")
    sql, params = next((s, p) for s, p in _fake_db.executed if s.lstrip().upper().startswith("UPDATE"))
    assert "AND status = :only_from" in sql
    assert params["only_from"] == "pending"


def test_reject_of_no_pending_row_says_so(_fake_db):
    # Another tenant's id, a missing id or an action already decided: the
    # UPDATE changes nothing, and the answer must not claim it did.
    _fake_db.update_rowcount = 0
    res = reject("11111111-1111-1111-1111-111111111111", "user:vijay")
    assert res["ok"] is False and "no pending action" in res["error"]


def test_list_pending_returns_rows(_fake_db):
    _fake_db.select_rows = [_pending_row(), _pending_row("zoho.email")]
    rows = list_pending()
    assert len(rows) == 2
    assert {r["action"] for r in rows} == {"clickup.comment", "zoho.email"}


def test_read_pending_is_bounded_and_the_longest_wait_first(_fake_db):
    # The needs feed's read (NS-3 slice C). One query, oldest first, capped.
    from action_broker import read_pending

    _fake_db.select_rows = [_pending_row()]
    assert len(read_pending(9000)) == 1
    sql, params = next((s, p) for s, p in _fake_db.executed if "pending_actions" in s)
    assert "ORDER BY created_at ASC, id LIMIT :limit" in " ".join(sql.split())
    assert params == {"limit": 500}
    assert _fake_db.tenants == [_ORG]


def test_read_pending_raises_where_list_pending_answers_empty(_fake_db, monkeypatch):
    # The feed must tell "empty" from "broken". list_pending hides the error.
    from action_broker import read_pending

    def _boom(*_a, **_k):
        raise RuntimeError("db down")

    monkeypatch.setattr(_fake_db, "execute", _boom)
    assert list_pending() == []
    with pytest.raises(RuntimeError):
        read_pending()


def test_read_pending_with_no_tenant_reads_nothing(_fake_db):
    from acb_common.db import clear_tenant, release_tenant
    from action_broker import read_pending

    token = clear_tenant()
    try:
        assert read_pending() == []
    finally:
        release_tenant(token)
    assert _fake_db.tenants == []


# ── H-201: the queue binds the tenant of the context, and only that one ──────

def test_every_queue_call_binds_the_context_tenant(_fake_db):
    _fake_db.select_rows = [_pending_row()]
    list_pending()
    enqueue(propose("agent:sales", "clickup.comment", "task:1", {}))
    reject("11111111-1111-1111-1111-111111111111", "user:vijay")
    asyncio.run(approve(str(_fake_db.select_rows[0]["id"]), "user:vijay"))
    assert _fake_db.tenants and set(_fake_db.tenants) == {_ORG}


def test_no_tenant_reads_empty_and_writes_nothing(_fake_db):
    from acb_common.db import clear_tenant, release_tenant

    _fake_db.select_rows = [_pending_row()]
    called: list = []
    register_action_handler("clickup.comment", lambda p: called.append(p))
    token = clear_tenant()
    try:
        assert list_pending() == []
        assert enqueue(propose("agent:sales", "clickup.comment", "task:1", {})) is None
        res = asyncio.run(approve(str(_fake_db.select_rows[0]["id"]), "user:vijay"))
        assert res["ok"] is False and not called
        reject("11111111-1111-1111-1111-111111111111", "user:vijay")
    finally:
        release_tenant(token)
    assert _fake_db.tenants == []
    assert not _fake_db.statements("INSERT") and not _fake_db.statements("UPDATE")


def test_the_queue_opens_no_unbound_session() -> None:
    """The source fence. It reads the code, so it runs with no database."""
    import inspect

    from action_broker import broker

    for fn in (broker.enqueue, broker.list_pending, broker.read_pending,
               broker.read_decided, broker._load_proposal, broker._mark):
        src = inspect.getsource(fn)
        assert "get_session" not in src, fn.__name__
        assert "tenant_session(" in src, fn.__name__
    # The tenant comes from the bound context, never from an argument.
    for fn in (broker.enqueue, broker.list_pending, broker.read_pending,
               broker.read_decided, broker.approve, broker.reject):
        assert "organization_id" not in inspect.signature(fn).parameters, fn.__name__


# ── AP-BUG-4: a handler that raises, and two approves of one action ──────────
# ``waiting_on_me.md`` §8 holds F1 to F9. The real-database half is
# ``test_action_broker_tenancy_r8.py``. Mutations that these tests catch (R7):
# drop ``except Exception``. Drop ``only_from="pending"``. Ignore the return of
# the claim. Drop the cancel branch. Do not raise the cancel again. Put
# ``str(exc)`` in the result. Write ``pending`` in place of ``failed``. Move the
# try into ``execute``. Drop ``only_from="approved"`` on a final mark.

_STOPPED = (
    "This action stopped with an error. It may have run. "
    "Check the result before you do it again."
)
_LOST = (
    "This action is already decided, or it could not be saved. "
    "This request did nothing. Refresh and look again."
)
_PRIVATE = "zoho said 500 for alice@customer.test"


class _Log:
    """The broker's log, recorded. Each entry holds all that the call passed."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, dict]] = []

    def _add(self, event, *args, **kw):
        assert not args
        self.lines.append((event, kw))

    # No ``exception`` method: it adds the traceback, so a call to it fails.
    debug = info = warning = error = _add

    def of(self, event: str) -> list[dict]:
        return [kw for name, kw in self.lines if name == event]


@pytest.fixture
def broker_log(monkeypatch) -> _Log:
    from action_broker import broker

    log = _Log()
    monkeypatch.setattr(broker, "_log", log)
    return log


def _marks(fake) -> list[tuple[str, str | None, dict | None]]:
    """Each status write: the new status, the status it needs, the result."""
    import json

    return [
        (p["status"], p["only_from"], json.loads(p["result"]) if p["result"] else None)
        for p in fake.statements("UPDATE")
    ]


def _queue_one(fake, handler) -> str:
    row = _pending_row()
    fake.select_rows = [row]
    register_action_handler(row["action"], handler)
    return str(row["id"])


def _runtime_error() -> Exception:
    return RuntimeError(_PRIVATE)


def _http_exception() -> Exception:
    from fastapi import HTTPException

    return HTTPException(status_code=409, detail=_PRIVATE)


@pytest.mark.parametrize("make, name", [
    (_runtime_error, "RuntimeError"), (_http_exception, "HTTPException"),
])
def test_a_raise_marks_the_row_failed_with_fixed_words(_fake_db, broker_log, make, name):
    """F1, F2 and F3."""
    async def _h(p):
        raise make()

    action_id = _queue_one(_fake_db, _h)
    res = asyncio.run(approve(action_id, "user:vijay"))
    assert res == {"ok": False, "status": "failed", "action_id": action_id, "error": _STOPPED}
    assert _marks(_fake_db) == [
        ("approved", "pending", None),
        ("failed", "approved",
         {"ok": False, "error": _STOPPED, "outcome": "unknown", "cause": "error"}),
    ]
    # The line holds the class and the code site, and nothing holds the text.
    ((event, line),) = broker_log.lines
    assert event == "action_broker.handler_failed" and ":" in line.pop("code_site")
    assert line == {"action": "clickup.comment", "action_id": action_id, "error_type": name}
    assert _PRIVATE not in repr((res, _fake_db.executed, broker_log.lines))


def test_a_refusal_of_the_handler_keeps_its_own_error(_fake_db, broker_log):
    """F4."""
    async def _h(p):
        return {"ok": False, "error": "This run stopped at its gate."}

    res = asyncio.run(approve(_queue_one(_fake_db, _h), "user:vijay"))
    assert res["status"] == "failed" and res["error"] == "This run stopped at its gate."
    claim, final = _marks(_fake_db)
    assert claim == ("approved", "pending", None)
    assert final[:2] == ("failed", "approved")
    assert final[2]["error"] == "This run stopped at its gate."
    assert "outcome" not in final[2]
    assert broker_log.lines == []


def test_a_lost_claim_runs_nothing_and_writes_nothing_more(_fake_db):
    """F5, the loser: the read said ``pending``, and the claim changed no row."""
    called: list = []

    async def _h(p):
        called.append(p)

    action_id = _queue_one(_fake_db, _h)
    _fake_db.on_update = lambda params: 0
    res = asyncio.run(approve(action_id, "user:vijay"))
    assert not called
    assert res == {"ok": False, "action_id": action_id, "error": _LOST}
    assert _marks(_fake_db) == [("approved", "pending", None)]


def test_a_claim_that_the_database_refuses_runs_nothing(_fake_db):
    """F6."""
    called: list = []

    async def _h(p):
        called.append(p)

    def _down(params):
        raise RuntimeError("db down")

    action_id = _queue_one(_fake_db, _h)
    _fake_db.on_update = _down
    res = asyncio.run(approve(action_id, "user:vijay"))
    assert not called
    assert res["ok"] is False and res["error"] == _LOST
    assert len(_marks(_fake_db)) == 1


def test_a_cancel_marks_the_row_failed_and_reaches_the_caller(_fake_db, broker_log):
    """F7."""
    async def _run() -> bool:
        started = asyncio.Event()

        async def _h(p):
            started.set()
            await asyncio.Event().wait()

        action_id = _queue_one(_fake_db, _h)
        task = asyncio.create_task(approve(action_id, "user:vijay"))
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
        await asyncio.wait({task}, timeout=5)
        return task.cancelled()

    assert asyncio.run(_run()) is True
    assert _marks(_fake_db)[1:] == [
        ("failed", "approved",
         {"ok": False, "error": _STOPPED, "outcome": "unknown", "cause": "interrupted"}),
    ]
    (line,) = broker_log.of("action_broker.handler_failed")
    assert line["error_type"] == "CancelledError"


@pytest.mark.parametrize("stop", [KeyboardInterrupt, SystemExit])
def test_a_stop_of_the_process_is_not_caught(_fake_db, stop):
    async def _h(p):
        raise stop

    coro = approve(_queue_one(_fake_db, _h), "user:vijay")
    with pytest.raises(stop):
        coro.send(None)
    assert [m[0] for m in _marks(_fake_db)] == ["approved"]


@pytest.mark.parametrize("status", ["failed", "approved"])
def test_a_decided_row_refuses_a_second_approve(_fake_db, status):
    """F8."""
    called: list = []

    async def _h(p):
        called.append(p)

    action_id = _queue_one(_fake_db, _h)
    _fake_db.select_rows[0]["status"] = status
    res = asyncio.run(approve(action_id, "user:vijay"))
    assert res["ok"] is False and status in res["error"]
    assert not called and _marks(_fake_db) == []


@pytest.mark.parametrize("run", [execute, submit])
def test_a_raise_still_passes_through_execute_and_submit(run):
    """F9. ``apps/tools.py`` and ``apps/actions.py`` read the raise."""
    async def _h(p):
        raise RuntimeError(_PRIVATE)

    register_action_handler("clickup.comment", _h)
    p = propose("agent:x", "clickup.comment", "task:1", {}, authority=AuthorityTier.AUTONOMOUS)
    with pytest.raises(RuntimeError, match="zoho said 500"):
        asyncio.run(run(p))


async def _raises(p):
    raise RuntimeError(_PRIVATE)


async def _refuses(p):
    return {"ok": False, "error": "no"}


async def _works(p):
    return "written"


@pytest.mark.parametrize("handler, ok, status, error", [
    (_works, True, "applied", None),
    (_refuses, False, "failed", "no"),
    (_raises, False, "failed", _STOPPED),
])
def test_a_final_mark_that_changes_no_row_is_logged(
    _fake_db, broker_log, handler, ok, status, error,
):
    """The answer to the person does not change, and the log names the action."""
    action_id = _queue_one(_fake_db, handler)
    _fake_db.on_update = lambda params: int(params["status"] == "approved")
    res = asyncio.run(approve(action_id, "user:vijay"))
    assert (res["ok"], res["status"], res.get("error")) == (ok, status, error)
    assert {m[1] for m in _marks(_fake_db)[1:]} == {"approved"}
    assert broker_log.of("action_broker.settle_failed") == [
        {"action": "clickup.comment", "action_id": action_id, "status": status},
    ]


def test_a_result_that_json_cannot_encode_still_marks_applied(_fake_db, broker_log):
    """The action ran, so ``applied`` is the truth. Only its result is lost."""
    value = {"at": object()}

    async def _h(p):
        return value

    action_id = _queue_one(_fake_db, _h)
    res = asyncio.run(approve(action_id, "user:vijay"))
    assert res["ok"] is True and res["status"] == "applied" and res["result"] is value
    assert _marks(_fake_db) == [
        ("approved", "pending", None),
        ("applied", "approved", {"ok": True, "result_not_stored": True}),
    ]
    assert broker_log.of("action_broker.result_not_stored") == [
        {"action": "clickup.comment", "action_id": action_id, "status": "applied"}]
    assert {x["error_type"] for x in broker_log.of("action_broker.mark_failed")} == {"TypeError"}


@pytest.fixture
def recorded(monkeypatch) -> list[tuple[Any, dict]]:
    from action_broker import broker

    rows: list[tuple[Any, dict]] = []
    monkeypatch.setattr(broker, "record_tool_failure", lambda exc, **kw: rows.append((exc, kw)))
    return rows


def test_a_raise_writes_one_failure_record(_fake_db, broker_log, recorded):
    """Site D3 of ``tool_failure_log.md`` §4.2. The route answers 200, so the
    gateway door cannot see the error."""
    boom = _runtime_error()

    async def _h(p):
        raise boom

    asyncio.run(approve(_queue_one(_fake_db, _h), "user:vijay"))
    assert recorded == [(boom, {"source": "door_5xx", "error_code": "unhandled_500",
                                "tool": "clickup.comment", "surface": "app"})]


def test_a_cancel_and_a_busy_database_write_no_failure_record(
    _fake_db, broker_log, recorded, monkeypatch,
):
    """The door skips a busy database, and a cancel is no error of the code."""
    from action_broker import broker

    async def _cancelled(p):
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(approve(_queue_one(_fake_db, _cancelled), "user:vijay"))

    async def _busy(p):
        raise RuntimeError("busy")

    monkeypatch.setattr(broker.db_busy, "is_db_unavailable", lambda exc: True)
    res = asyncio.run(approve(_queue_one(_fake_db, _busy), "user:vijay"))
    assert res["error"] == _STOPPED and recorded == []

    # A connection that closed on the way can hide an act that ran.
    monkeypatch.setattr(broker.db_busy, "is_connection_closed", lambda exc: True)
    asyncio.run(approve(_queue_one(_fake_db, _busy), "user:vijay"))
    assert len(recorded) == 1


def test_a_short_fault_of_the_final_mark_keeps_the_result(_fake_db, broker_log, monkeypatch):
    """The first final write fails and the second one lands, with the value."""
    from action_broker import broker

    real, tries = broker._mark, []

    def _mark(action_id, status, **kw):
        tries.append(status)
        return 0 if tries.count("applied") == 1 and status == "applied" else real(
            action_id, status, **kw)

    async def _h(p):
        return {"sent": 3}

    action_id = _queue_one(_fake_db, _h)
    monkeypatch.setattr(broker, "_mark", _mark)
    assert asyncio.run(approve(action_id, "user:vijay"))["status"] == "applied"
    assert tries == ["approved", "applied", "applied"]
    assert _marks(_fake_db)[-1] == ("applied", "approved", {"ok": True, "result": {"sent": 3}})
    assert not broker_log.of("action_broker.settle_failed")


def test_a_lost_claim_leaves_a_line(_fake_db, broker_log, monkeypatch):
    from action_broker import broker

    async def _h(p):
        raise AssertionError("it must not run")

    action_id = _queue_one(_fake_db, _h)
    monkeypatch.setattr(broker, "_mark", lambda *a, **k: 0)
    assert asyncio.run(approve(action_id, "user:vijay"))["error"] == _LOST
    assert broker_log.of("action_broker.claim_lost") == [
        {"action": "clickup.comment", "action_id": action_id}]
