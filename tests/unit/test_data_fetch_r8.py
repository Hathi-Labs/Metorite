"""R8: the fetch of an API op into a dataset (WS-DATA DATA-2b, task 5409).

Spec: ``project-docs/specs/datasets.md`` §4.1, §4.4, §5.3, §11.2 and §14.
Modules: ``gateway/routes/api_connections.fetch_for`` (the one walk),
``gateway/datasets/fetch.run_fetch`` (the set) and the one writer
``gateway/datasets/store.py``.

What this proves against a REAL Postgres (R8), as the NON-privileged role of
the phase-4 rehearsal (no superuser, no BYPASSRLS), with two organizations.
The connection row, its grant, the set and its rows are real. Only the wire,
the credential and the Redis of the limiter are fakes
(``tests/unit/_api_call_fakes.py``), so no socket opens:

1. a fixture of 1,000 invoices over 5 pages lands 1,000 rows in
   ``data_set_rows``, the set reads ``ready``, and ``data_query`` sums
   ``balance`` by customer to the fixture sum (the chain of the rung 2 demo);
2. a bound gives ``partial`` with its name: the time bound stops the walk,
   and the row of ``data_sets`` says ``partial`` and ``time_limit``;
3. a revoked grant gives "not found": a member with no grant fetches
   nothing, and a set of a member whose grant went reads None. A member of
   org B reads none of the set of org A;
4. a run that holds mail gets the refusal: no set, no row, no request.

Without the database the suite SKIPS, and the run reads green. A skip is not
a pass.

Mutations, each red here: drop the ``on_rows`` call of ``fetch_for`` (case 1,
0 rows). Drop the ``finish_set`` of ``run_fetch`` (case 1, the set stays
``fetching`` and reads None). Make ``_holds_mail`` of the store and the ask of
``fetch.py`` return False (case 4). Drop the grant check of ``_source_consent``
(case 3, the revoked read).
"""

from __future__ import annotations

import contextlib
import json
import uuid
from collections import defaultdict
from decimal import Decimal
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import _api_call_fakes as f
from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

_TEMPLATE = "zoho_books"
_OP = "list_invoices"
_SIZE = 200
CUSTOMERS = ("Acme", "Bharat Tools", "Cosmo", "Delta", "Eagle")


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_data_fetch_r8.py" in r8_lists.must_run()


def _invoice(i: int) -> dict[str, Any]:
    return {"invoice_id": str(7000 + i), "invoice_number": f"INV-{i:05d}",
            "customer_id": str(100 + i % 5), "customer_name": CUSTOMERS[i % 5],
            "date": "2026-09-01", "due_date": f"2026-{1 + i % 9:02d}-15",
            "status": "overdue", "total": f"{200 + i}.00", "balance": f"{i % 97}.75",
            "currency_code": "INR", "branch_name": "Pune" if i % 3 else "Mumbai",
            "location_name": None, "salesperson_name": "Asha",
            "bank_account": "SECRET-R8-ACCOUNT", "documents": [{"id": 1}]}


INVOICES = [_invoice(i) for i in range(1000)]


def _pages() -> list[Any]:
    from gateway import outbound_guard

    pages = [INVOICES[i:i + _SIZE] for i in range(0, len(INVOICES), _SIZE)] + [[]]
    return [outbound_guard.Answer(status_code=200, body=json.dumps(
        {"code": 0, "invoices": rows, "page_context": {}}).encode()) for rows in pages]


class _Caller:
    """The caller: the org and the member of the run binding, and the folded
    permission check. ``ChatCaller`` has the same three fields."""

    def __init__(self, org: str, email: str, *, granted: bool = True) -> None:
        self.organization_id = org
        self.email = email
        self.granted = granted

    def has_permission(self, _perm: str) -> bool:
        return self.granted


class _MarkRedis(f.FakeRedis):
    """The Redis of the session mark of ``acb_skills.egress``."""

    async def exists(self, key: str) -> int:
        self._check()
        return int(key in self.data)


def _dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


async def _in(ns: Any, fn: Any, *args: Any, **kw: Any) -> Any:
    async with tenant_engine_scope(_dsn(ns)):
        return await fn(*args, **kw)


def _count(ns: Any, sql: str, **params: Any) -> int:
    with ns.admin_engine.connect() as c:
        return int(c.execute(text(sql), params).scalar() or 0)


@contextlib.contextmanager
def _bound(session: str) -> Any:
    """The artifact context that the executor binds for a chat run."""
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    with artifact_context_scope():
        bind_artifact_context(session_id=session, agent_name="orchestrator",
                              run_id=f"r-{uuid.uuid4().hex[:8]}")
        yield


@pytest.fixture
def db(promoted, monkeypatch):  # noqa: F811 — a fixture
    """``DATASETS_ORGS=*``, the fakes of the wire, the credential and Redis,
    and no set and no test connection before or after."""
    from acb_common import get_settings
    from acb_common.tenant_redis import TenantRedis
    from acb_skills import egress
    from gateway.connections import shared_token

    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)
    f.use_redis(monkeypatch, f.FakeRedis())
    marks = _MarkRedis()
    monkeypatch.setattr(egress, "get_tenant_redis", lambda: TenantRedis(marks))

    async def _fresh(org: str, *, provider: str, **_kw: Any) -> Any:
        return f.credential()

    monkeypatch.setattr(shared_token, "fresh_credential", _fresh)

    def _clean() -> None:
        with promoted.admin_engine.begin() as c:
            c.execute(text("DELETE FROM data_sets"))
            c.execute(text("DELETE FROM integration_connections WHERE provider = :p"),
                      {"p": f"api:{_TEMPLATE}"})

    _clean()
    try:
        yield promoted
    finally:
        _clean()


async def _connect(ns: Any, org: str) -> Any:
    """Connect Zoho Books in *org* through the real writer, with the public
    facts of the connect flow and the approved ops."""
    from acb_common.db import tenant_session
    from gateway.connections import store as connections
    from gateway.connections.api import connect
    from gateway.routes.api_connections import OWNING_APP

    meta = {**dict(f.credential().provider_meta), "grant": "use"}
    async with tenant_engine_scope(_dsn(ns)), tenant_session(org) as s:
        return await connections.save_no_secret(
            s, org, f"api:{_TEMPLATE}", OWNING_APP, provider_meta=meta,
            connected_by="admin@fetch.test", scopes=connect.ZOHO_BOOKS_SCOPES)


async def _fetch(ns: Any, caller: Any, *, session: str | None = None) -> Any:
    from gateway.datasets import fetch as df
    from gateway.datasets import store

    with _bound(session or f"t-{uuid.uuid4().hex[:12]}"):
        return await _in(ns, df.run_fetch, caller, store.bound_run(), _TEMPLATE, _OP,
                         {"status": "overdue"}, walk_seconds=260.0)


def _rows_of(ns: Any, handle: str) -> int:
    return _count(ns, "SELECT count(*) FROM data_set_rows WHERE data_set_id = :h", h=handle)


# ── 1. 1,000 invoices over 5 pages land 1,000 rows ──────────────────────────


async def test_1_a_fixture_of_1000_invoices_over_5_pages_lands_1000_rows(db, monkeypatch) -> None:
    from gateway.datasets import query as dq

    alice = _Caller(db.org_a, "alice@fetch.test")
    await _connect(db, db.org_a)
    wire = f.use_wire(monkeypatch, f.Wire(answer=_pages()))
    out = await _fetch(db, alice)
    assert out.body is not None, (out.refusal, out.code, out.http)
    handle = out.body["dataset"]
    assert _rows_of(db, handle) == 1000 and out.body["rows"] == 1000
    assert len(wire.sent) == 6 and all(cap == 4 * 1024 * 1024 for cap in wire.caps)
    with db.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT state, stopped_by, row_count, op, connection_id IS NOT NULL AS linked "
            "FROM data_sets WHERE id = :h"), {"h": handle}).first()
        secret = c.execute(text(
            "SELECT count(*) FROM data_set_rows WHERE data_set_id = :h "
            "AND (row ? 'bank_account' OR row ? 'documents')"), {"h": handle}).scalar()
    assert (row.state, row.stopped_by, row.row_count, row.op, row.linked) == (
        "ready", None, 1000, _OP, True)
    assert secret == 0

    got = await _in(db, dq.run_query, alice, handle, {
        "group_by": {"field": "customer_name"},
        "measures": [{"op": "sum", "field": "balance"}, {"op": "count"}]})
    assert got.refusal is None, got.refusal
    sums: dict[str, Decimal] = defaultdict(Decimal)
    for inv in INVOICES:
        sums[inv["customer_name"]] += Decimal(inv["balance"])
    groups = {g["key"]: Decimal(g["sum(balance)"]) for g in got.body["groups"]}
    assert groups == dict(sums)
    assert got.body["matched"] == 1000


# ── 2. A bound gives partial with its name ──────────────────────────────────


async def test_2_the_time_bound_gives_partial_with_its_name(db, monkeypatch) -> None:
    from gateway.routes import api_connections as routes

    alice = _Caller(db.org_a, "alice@fetch.test")
    await _connect(db, db.org_a)
    f.use_wire(monkeypatch, f.Wire(answer=_pages()))
    clock = [0.0]

    def _tick() -> float:
        clock[0] += 50.0
        return clock[0]

    monkeypatch.setattr(routes, "_monotonic", _tick)
    out = await _fetch(db, alice)
    assert out.body is not None
    handle = out.body["dataset"]
    assert (out.body["state"], out.body["stopped_by"]) == ("partial", "time_limit")
    with db.admin_engine.connect() as c:
        row = c.execute(text("SELECT state, stopped_by, row_count FROM data_sets WHERE id = :h"),
                        {"h": handle}).first()
    assert (row.state, row.stopped_by, row.row_count) == ("partial", "time_limit", 600)
    assert _rows_of(db, handle) == 600


# ── 3. A revoked grant gives "not found" ────────────────────────────────────


async def test_3_a_revoked_grant_gives_not_found(db, monkeypatch) -> None:
    from gateway.datasets import store

    await _connect(db, db.org_a)
    wire = f.use_wire(monkeypatch, f.Wire(answer=_pages()))
    # A member with no grant fetches nothing, and nothing goes out.
    mallory = _Caller(db.org_a, "mallory@fetch.test", granted=False)
    out = await _fetch(db, mallory)
    assert out.body is None and out.http is not None and out.http.status_code == 404
    assert wire.sent == []
    assert _count(db, "SELECT count(*) FROM data_sets") == 0

    # A set of a member whose grant went reads "not found" at once.
    alice = _Caller(db.org_a, "alice@fetch.test")
    out = await _fetch(db, alice)
    assert out.body is not None
    handle = out.body["dataset"]
    alice.granted = False
    assert await _in(db, store.read_set, alice, handle) is None
    assert await _in(db, store.read_rows, alice, handle) is None
    alice.granted = True
    assert await _in(db, store.read_set, alice, handle) is not None, "the positive control"
    # A member of org B with the grant reads none of the set of org A.
    bob = _Caller(db.org_b, "alice@fetch.test")
    assert await _in(db, store.read_set, bob, handle) is None


# ── 4. A run that holds mail gets the refusal ───────────────────────────────


async def test_4_a_run_that_holds_mail_gets_the_refusal(db, monkeypatch) -> None:
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills import egress
    from gateway.datasets import store

    alice = _Caller(db.org_a, "alice@fetch.test")
    await _connect(db, db.org_a)
    wire = f.use_wire(monkeypatch, f.Wire(answer=_pages()))
    marked = f"t-mail-{uuid.uuid4().hex[:10]}"
    token = bind_tenant(db.org_a)
    try:
        with _bound(marked):
            assert await egress.mark_untrusted_answer() is True
    finally:
        release_tenant(token)
    out = await _fetch(db, alice, session=marked)
    assert (out.refusal, out.code) == (store.MAIL_REFUSED, "mail")
    assert wire.sent == []
    assert _count(db, "SELECT count(*) FROM data_sets") == 0
    # A clear session of the same member fetches (the positive control).
    out = await _fetch(db, alice)
    assert out.body is not None and out.body["rows"] == 1000
