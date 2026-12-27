"""H-201 — the Action Broker queue binds the tenant (R8).

``pending_actions`` has FORCE row level security. Before this fence the broker
opened the unbound ``acb_graph.get_session()``. As the non-privileged role an
unbound read finds no row, so the Approvals queue read empty, and the database
refused every ``enqueue``. As an owner role the same read returned the queue of
every org (leak-audit S2-7).

This suite runs the REAL broker on the H3 rehearsal's phase-4 catalog, as its
NOSUPERUSER NOBYPASSRLS role, with two orgs. It shows:

* org A enqueues a row, the row carries org A, and org A lists it;
* org B lists none of org A's rows;
* a reject or an approve of org A's id under org B changes nothing;
* with no tenant the list is empty, and an enqueue writes nothing;
* a handler that raises, or that a cancel stops, leaves the row ``failed``, and
  two approves of one action run it once (AP-BUG-4, ``waiting_on_me.md`` §8).

Mutations this suite catches (R7):

* ``list_pending`` back to ``get_session()``: org A's own row is not listed;
* ``enqueue`` back to ``get_session()``: org A's enqueue returns ``None``;
* ``_load_proposal`` back to ``get_session()``: org A's approve finds no row;
* ``_mark`` back to ``get_session()``: org A's reject leaves the row pending.

The source fence lives in ``tests/unit/test_action_broker.py``, so it runs
with no database.

Run::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5550/acb_tenant \\
        uv run pytest tests/unit/test_action_broker_tenancy_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


@pytest.fixture
def broker_as_app(promoted, app_engine, monkeypatch):  # noqa: F811
    """The broker's ``acb_graph`` sessions open as the non-privileged role."""
    from acb_graph import db as graph_db

    factory = sessionmaker(bind=app_engine, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
    from action_broker import clear_action_handlers

    clear_action_handlers()
    try:
        yield promoted
    finally:
        clear_action_handlers()


@contextmanager
def _as_tenant(org: str | None) -> Iterator[None]:
    """Bind *org* the way the auth dependency does, or clear the scope."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    token = bind_tenant(org) if org else clear_tenant()
    try:
        yield
    finally:
        release_tenant(token)


def _proposal(target: str = "deal:h201"):
    from action_broker import AuthorityTier, propose

    return propose("agent:h201", "h201.write", target, {"body": "hi"},
                   authority=AuthorityTier.SUGGEST)


def _row(promoted, row_id: str):  # noqa: F811
    """The row as the superuser sees it, past every policy."""
    with promoted.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT status, organization_id::text AS org, reviewed_by, result "
            "FROM pending_actions "
            "WHERE id = CAST(:i AS uuid)"), {"i": row_id}).first()


def _ids(rows) -> set[str]:
    return {str(r["id"]) for r in rows}


def test_an_org_enqueues_and_lists_its_own_row(broker_as_app):
    from action_broker import enqueue, list_pending

    a = broker_as_app.org_a
    p = _proposal()
    with _as_tenant(a):
        row_id = enqueue(p)
        assert row_id == str(p.id)
        assert row_id in _ids(list_pending())
    stored = _row(broker_as_app, row_id)
    assert stored is not None and stored.status == "pending"
    # The column DEFAULT reads the GUC that tenant_session set.
    assert stored.org == a


def test_another_org_lists_none_of_its_rows(broker_as_app):
    from action_broker import enqueue, list_pending

    a, b = broker_as_app.org_a, broker_as_app.org_b
    with _as_tenant(a):
        row_id = enqueue(_proposal())
    assert row_id is not None
    with _as_tenant(b):
        assert row_id not in _ids(list_pending())
        # B's own row is visible to B, and to B only.
        own = enqueue(_proposal("deal:h201-b"))
        assert own in _ids(list_pending())
    with _as_tenant(a):
        assert own not in _ids(list_pending())


def test_the_feeds_read_lists_only_the_bound_orgs_rows(broker_as_app):
    # `read_pending`, the needs feed's bounded read (NS-3 slice C).
    from action_broker import enqueue, read_pending

    a, b = broker_as_app.org_a, broker_as_app.org_b
    with _as_tenant(a):
        mine = enqueue(_proposal("deal:h201-feed-a"))
        assert mine in _ids(read_pending())
    with _as_tenant(b):
        assert mine not in _ids(read_pending())
    with _as_tenant(None):
        assert read_pending() == []


def test_another_org_cannot_reject_or_approve_a_row(broker_as_app):
    from action_broker import approve, enqueue, register_action_handler, reject
    from action_broker.broker import _mark

    a, b = broker_as_app.org_a, broker_as_app.org_b
    called: list = []

    async def _handler(p):
        called.append(p)
        return "written"

    register_action_handler("h201.write", _handler)
    with _as_tenant(a):
        row_id = enqueue(_proposal())
    assert row_id is not None

    with _as_tenant(b):
        rejected = reject(row_id, "carol@b.test")
        assert rejected["ok"] is False
        _mark(row_id, "applied", reviewed_by="carol@b.test")
        res = asyncio.run(approve(row_id, "carol@b.test"))
    assert res["ok"] is False and "no pending action" in res["error"]
    assert not called
    assert _row(broker_as_app, row_id).status == "pending"

    # Org A's own reviewer does reach the row.
    with _as_tenant(a):
        res = asyncio.run(approve(row_id, "alice@a.test"))
    assert res["ok"] is True and res["status"] == "applied"
    assert len(called) == 1
    assert _row(broker_as_app, row_id).status == "applied"


def test_an_org_rejects_its_own_row(broker_as_app):
    from action_broker import enqueue, list_pending, reject

    a = broker_as_app.org_a
    with _as_tenant(a):
        row_id = enqueue(_proposal())
        assert reject(row_id, "alice@a.test")["ok"] is True
        assert row_id not in _ids(list_pending())
        # A second reject finds no pending row, and changes nothing.
        assert reject(row_id, "alice@a.test")["ok"] is False
    assert _row(broker_as_app, row_id).status == "rejected"


def test_no_tenant_lists_nothing_and_enqueues_nothing(broker_as_app):
    from action_broker import approve, enqueue, list_pending, reject

    a = broker_as_app.org_a
    with _as_tenant(a):
        row_id = enqueue(_proposal())
    assert row_id is not None

    p = _proposal("deal:h201-none")
    with _as_tenant(None):
        assert list_pending() == []
        assert enqueue(p) is None
        reject(row_id, "nobody")
        res = asyncio.run(approve(row_id, "nobody"))
    assert res["ok"] is False
    assert _row(broker_as_app, str(p.id)) is None
    assert _row(broker_as_app, row_id).status == "pending"


# ── AP-BUG-4: the row after a raise, a cancel and a race (F1 to F8) ──────────

_STOPPED = (
    "This action stopped with an error. It may have run. "
    "Check the result before you do it again."
)
_LOST = (
    "This action is already decided, or it could not be saved. "
    "This request did nothing. Refresh and look again."
)
_PRIVATE = "zoho said 500 for alice@customer.test"


def _unknown(cause: str) -> dict:
    return {"ok": False, "error": _STOPPED, "outcome": "unknown", "cause": cause}


def _queued(org: str, handler) -> str:
    from action_broker import enqueue, register_action_handler

    register_action_handler("h201.write", handler)
    with _as_tenant(org):
        row_id = enqueue(_proposal("deal:ap-bug-4"))
    assert row_id is not None
    return row_id


def _approve(org: str, row_id: str, person: str) -> dict:
    from action_broker import approve

    with _as_tenant(org):
        return asyncio.run(approve(row_id, person))


@pytest.mark.parametrize("http", [False, True])
def test_a_raise_leaves_the_row_failed_and_refuses_a_second_approve(broker_as_app, http):
    """F1, F2, F3 and F8."""
    from fastapi import HTTPException

    a = broker_as_app.org_a
    called: list = []

    async def _handler(p):
        called.append(p)
        raise HTTPException(409, detail=_PRIVATE) if http else RuntimeError(_PRIVATE)

    row_id = _queued(a, _handler)
    res = _approve(a, row_id, "alice@a.test")
    assert res == {"ok": False, "status": "failed", "action_id": row_id, "error": _STOPPED}
    stored = _row(broker_as_app, row_id)
    assert (stored.status, stored.org, stored.reviewed_by) == ("failed", a, "alice@a.test")
    assert stored.result == _unknown("error")

    again = _approve(a, row_id, "bob@a.test")
    assert again["ok"] is False and "failed" in again["error"]
    assert len(called) == 1
    assert _row(broker_as_app, row_id) == stored


def test_an_approved_row_refuses_a_second_approve(broker_as_app):
    """F8, the row that a killed process left."""
    from action_broker.broker import _mark

    a = broker_as_app.org_a
    called: list = []

    async def _handler(p):
        called.append(p)

    row_id = _queued(a, _handler)
    with _as_tenant(a):
        assert _mark(row_id, "approved", reviewed_by="alice@a.test") == 1
    res = _approve(a, row_id, "bob@a.test")
    assert res["ok"] is False and "approved" in res["error"]
    assert not called
    stored = _row(broker_as_app, row_id)
    assert (stored.status, stored.reviewed_by) == ("approved", "alice@a.test")


def test_two_approves_that_both_read_pending_run_the_handler_once(broker_as_app, monkeypatch):
    """F5. Two threads, each with its own loop, stand for two gateway processes.

    The barrier holds each one after its read, so both have read ``pending``
    before either one claims. A gather in one loop never makes that order.
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from action_broker import broker

    a = broker_as_app.org_a
    called: list = []

    async def _handler(p):
        called.append(p)
        return "written"

    row_id = _queued(a, _handler)
    both_read = threading.Barrier(2, timeout=30)
    read = broker._load_proposal
    seen: list = []

    def _read_then_wait(action_id):
        found = read(action_id)
        seen.append(found[1])
        both_read.wait()
        return found

    monkeypatch.setattr(broker, "_load_proposal", _read_then_wait)
    people = ["alice@a.test", "bob@a.test"]
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(_approve, a, row_id, who) for who in people]
        answers = {who: f.result(timeout=60) for who, f in zip(people, futures, strict=True)}

    assert seen == ["pending", "pending"], "the test did not make the race"
    assert len(called) == 1, "two approves ran one action twice"
    (winner,) = [who for who, res in answers.items() if res["ok"]]
    (loser,) = [who for who in people if who != winner]
    assert answers[loser] == {"ok": False, "action_id": row_id, "error": _LOST}
    stored = _row(broker_as_app, row_id)
    assert (stored.status, stored.reviewed_by) == ("applied", winner)
    assert stored.result == {"ok": True, "result": "written"}


def test_a_cancel_leaves_the_row_failed_and_reaches_the_caller(broker_as_app):
    """F7."""
    from action_broker import approve

    a = broker_as_app.org_a

    async def _run() -> tuple[str, bool]:
        started = asyncio.Event()

        async def _handler(p):
            started.set()
            await asyncio.Event().wait()

        row_id = _queued(a, _handler)
        with _as_tenant(a):
            task = asyncio.create_task(approve(row_id, "alice@a.test"))
        await asyncio.wait_for(started.wait(), 30)
        assert _row(broker_as_app, row_id).status == "approved"
        task.cancel()
        await asyncio.wait({task}, timeout=30)
        return row_id, task.cancelled()

    row_id, cancelled = asyncio.run(_run())
    stored = _row(broker_as_app, row_id)
    assert stored.status == "failed"
    assert stored.result == _unknown("interrupted")
    assert cancelled is True


def test_another_org_cannot_claim_a_row_even_past_the_read(broker_as_app, monkeypatch):
    """The claim is its own wall. Org B holds org A's proposal, read as
    ``pending``, and the claim still changes no row of org A."""
    from action_broker import broker

    a, b = broker_as_app.org_a, broker_as_app.org_b
    called: list = []

    async def _handler(p):
        called.append(p)

    row_id = _queued(a, _handler)
    res = _approve(b, row_id, "carol@b.test")
    assert res["ok"] is False and "no pending action" in res["error"]

    with _as_tenant(a):
        found = broker._load_proposal(row_id)
    assert found[1] == "pending"
    monkeypatch.setattr(broker, "_load_proposal", lambda _id: found)
    res = _approve(b, row_id, "carol@b.test")
    assert res["ok"] is False and res["error"] == _LOST
    assert not called
    stored = _row(broker_as_app, row_id)
    assert (stored.status, stored.reviewed_by, stored.result) == ("pending", None, None)


@pytest.mark.parametrize("value", [object(), float("nan"), "a\x00b"],
                         ids=["no-json", "nan", "nul"])
def test_a_result_that_the_database_cannot_store_still_marks_applied(broker_as_app, value):
    """``json.dumps`` refuses the first. Postgres refuses the other two."""
    a = broker_as_app.org_a

    async def _handler(p):
        return {"value": value}

    row_id = _queued(a, _handler)
    res = _approve(a, row_id, "alice@a.test")
    assert res["ok"] is True and res["status"] == "applied"
    stored = _row(broker_as_app, row_id)
    assert stored.status == "applied"
    assert stored.result == {"ok": True, "result_not_stored": True}


def test_a_refusal_that_the_database_cannot_store_still_marks_failed(broker_as_app):
    """The person reads the words of the handler, and the row is not stuck."""
    a = broker_as_app.org_a

    async def _handler(p):
        return {"ok": False, "error": "no such chat a\x00b"}

    row_id = _queued(a, _handler)
    res = _approve(a, row_id, "alice@a.test")
    assert (res["ok"], res["status"], res["error"]) == (False, "failed", "no such chat a\x00b")
    stored = _row(broker_as_app, row_id)
    assert stored.status == "failed"
    assert stored.result == {"ok": False, "result_not_stored": True}
