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
5. (DATA-3a-ref, task 5560) the meaning ref: a draft model gives no ref, an
   approved one gives ``balance`` its ``{entity, key, version}`` and no label,
   and the flag off gives none. A model of org B, of its own connection or
   planted on the connection of org A, gives no ref to a set of org A.
   (SEM-18b-1, task 6384, ``semantic_model.md`` §10.15) ``profiler.profile``
   of the Zoho Books row saves draft 1 from the template, with no request
   out. A second run ends ``same``. After ``approve``, a fetch of
   ``list_bills`` gives each projected column its ref. A set of org B gets
   none, and the same model marked ``untrusted_origin`` gives none.
6. (SEM-18b-2, task 6385) the model panel of the API row, through the real
   routes of ``routes/integrations.py``. Org B gets 404 for the id of org A,
   and a member with no ``integrations:manage`` gets 403. An admin of org A
   rejects ``total``, presses "Read it again" (the real job brings ``total``
   back in draft 2) and approves draft 2. Then the fetch of ``list_bills``
   gives each column the ref of version 2.

Without the database the suite SKIPS, and the run reads green. A skip is not
a pass.

Mutations, each red here: drop the ``on_rows`` call of ``fetch_for`` (case 1,
0 rows). Drop the ``finish_set`` of ``run_fetch`` (case 1, the set stays
``fetching`` and reads None). Make ``_holds_mail`` of the store and the ask of
``fetch.py`` return False (case 4). Drop the grant check of ``_source_consent``
(case 3, the revoked read).
Case 6: drop the org of the row read of ``profiler_api.api_row_of``, or the
``again`` of the job (red: org B reads the draft, or no draft 2).
Case 5: make ``_READ_SQL`` of ``semantic_model`` take a draft (red). A drop
of only the org filter of ``_READ_SQL`` stays green here, because FORCE RLS
hides the planted row of org B. That mutation turns
``test_semantic_shape_only.py::test_each_read_statement_names_the_bound_org``
red. Both layers guard the read.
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


# ── 5. The meaning ref (DATA-3a-ref, task 5560, §6.1) ───────────────────────

_SHAPE = "0123456789abcdef" * 4
_LABEL = "Amount owed R8-REF-LABEL"


def _model_body() -> dict[str, Any]:
    """The model of a Zoho Books connection: ``balance`` of ``invoices``,
    with a label that must never reach a column."""
    return {"v": 1,
            "code": {"entities": [{"key": "invoices"}],
                     "fields": [{"entity": "invoices", "key": "balance", "type": "money",
                                 "label": _LABEL}]},
            "ai": {}, "admin": {"instructions": [{"text": "Dues means the balance."}]}}


async def _model(ns: Any, org: str, cid: Any, *, approve: bool) -> int:
    """Save a draft of the model of *cid* in *org* through the one writer,
    and approve it when *approve* is set. The version."""
    from acb_common.db import tenant_session
    from gateway.connections import semantic_model as sm

    async with tenant_engine_scope(_dsn(ns)), tenant_session(org) as s:
        version = await sm.save_draft(s, cid, _model_body(), _SHAPE, False)
        if approve:
            await sm.approve(s, cid, version, "admin")
    return version


def _refs(ns: Any, handle: str) -> dict[str, Any]:
    with ns.admin_engine.connect() as c:
        columns = c.execute(text("SELECT columns FROM data_sets WHERE id = :h"),
                            {"h": handle}).scalar_one()
    for column in columns:
        assert set(column) <= {"name", "type", "ref"}, column
    assert _LABEL not in json.dumps(columns)
    return {c["name"]: c["ref"] for c in columns if "ref" in c}


async def test_5_an_approved_model_gives_its_ref_and_a_draft_gives_none(db, monkeypatch) -> None:
    """Done when 1 and 2 against the real table. A draft gives no ref. After
    ``approve``, ``balance`` carries ``{entity, key, version}`` and no other
    model key. The answer keeps ``{name: type}``. With the flag off, the same
    approved model gives no ref. Mutation: ``_READ_SQL`` reads a draft -> the
    first fetch gets a ref -> red."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*", raising=False)
    alice = _Caller(db.org_a, "alice@fetch.test")
    row = await _connect(db, db.org_a)
    version = await _model(db, db.org_a, row.id, approve=False)
    f.use_wire(monkeypatch, f.Wire(answer=_pages()))
    out = await _fetch(db, alice)
    assert out.body is not None, (out.refusal, out.code, out.http)
    assert _refs(db, out.body["dataset"]) == {}

    await _model(db, db.org_a, row.id, approve=True)
    f.use_wire(monkeypatch, f.Wire(answer=_pages()))
    out = await _fetch(db, alice)
    assert out.body is not None
    assert _refs(db, out.body["dataset"]) == {
        "balance": {"entity": "invoices", "key": "balance", "version": version + 1}}
    assert out.body["columns"]["balance"] == "money"
    assert "ref" not in json.dumps(out.body) and _LABEL not in json.dumps(out.body)
    # Done when 6: ``data_query`` reads a set whose columns hold a ref.
    from gateway.datasets import query as dq

    got = await _in(db, dq.run_query, alice, out.body["dataset"], {
        "measures": [{"op": "sum", "field": "balance"}, {"op": "count"}]})
    assert got.refusal is None, got.refusal
    assert Decimal(got.body["totals"]["sum(balance)"]) == sum(
        Decimal(i["balance"]) for i in INVOICES)

    monkeypatch.setattr(get_settings(), "connection_model_orgs", "", raising=False)
    f.use_wire(monkeypatch, f.Wire(answer=_pages()))
    out = await _fetch(db, alice)
    assert out.body is not None and _refs(db, out.body["dataset"]) == {}


async def test_5_a_model_of_org_b_gives_no_ref_to_a_set_of_org_a(db, monkeypatch) -> None:
    """Done when 4. Org B approves a model of its own connection through the
    writer. A row of org B that names the connection of org A is planted as
    the superuser (the foreign key check skips RLS). A set of org A gets no
    ref from either. Org B's own set gets its ref (the positive control)."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*", raising=False)
    row_a = await _connect(db, db.org_a)
    row_b = await _connect(db, db.org_b)
    await _model(db, db.org_b, row_b.id, approve=True)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO connection_semantic_models (organization_id, connection_id, version, "
            "state, body, shape_hash, made_by, approved_role, approved_at, untrusted_origin) "
            "VALUES (CAST(:o AS uuid), CAST(:c AS uuid), 1, 'approved', CAST(:b AS jsonb), "
            ":h, 'admin', 'admin', now(), false)"),
            {"o": db.org_b, "c": str(row_a.id), "b": json.dumps(_model_body()), "h": _SHAPE})

    f.use_wire(monkeypatch, f.Wire(answer=_pages()))
    out = await _fetch(db, _Caller(db.org_a, "alice@fetch.test"))
    assert out.body is not None, (out.refusal, out.code, out.http)
    assert _refs(db, out.body["dataset"]) == {}

    f.use_wire(monkeypatch, f.Wire(answer=_pages()))
    out = await _fetch(db, _Caller(db.org_b, "bob@fetch.test"))
    assert out.body is not None, (out.refusal, out.code, out.http)
    assert _refs(db, out.body["dataset"]) == {
        "balance": {"entity": "invoices", "key": "balance", "version": 1}}


# ── 5b. The draft of an API connection (SEM-18b-1, task 6384, §10.15) ──────


def _bill(i: int) -> dict[str, Any]:
    return {"bill_id": str(9000 + i), "bill_number": f"BILL-{i:04d}",
            "reference_number": f"R-{i}", "vendor_id": str(300 + i % 3),
            "vendor_name": ("Kite", "Lotus", "Mango")[i % 3], "date": "2026-10-01",
            "due_date": "2026-11-01", "status": "overdue", "total": f"{500 + i}.00",
            "balance": f"{100 + i}.50", "currency_code": "INR", "branch_name": "Pune",
            "location_name": None, "bank_account": "SECRET-R8-ACCOUNT"}


def _bill_pages() -> list[Any]:
    from gateway import outbound_guard

    return [outbound_guard.Answer(status_code=200, body=json.dumps(
        {"code": 0, "bills": rows, "page_context": {}}).encode())
        for rows in ([_bill(i) for i in range(5)], [])]


async def _fetch_bills(ns: Any, caller: Any) -> Any:
    from gateway.datasets import fetch as df
    from gateway.datasets import store

    with _bound(f"t-{uuid.uuid4().hex[:12]}"):
        return await _in(ns, df.run_fetch, caller, store.bound_run(), _TEMPLATE, "list_bills",
                         {"status": "overdue"}, walk_seconds=260.0)


async def test_5_the_api_draft_gives_each_column_of_list_bills_its_ref(db, monkeypatch) -> None:
    """Done when 2 to 5 of §10.15.4 against the real table. Mutations:
    ``with_refs`` ignores the mark -> the untrusted fetch gets refs -> red.
    ``profile_api`` normalises a key -> no ref matches -> red."""
    from acb_common import get_settings
    from acb_common.db import tenant_session
    from gateway.connections import profiler
    from gateway.connections import semantic_model as sm
    from gateway.connections.api.zoho_books import ZOHO_BOOKS

    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*", raising=False)
    row_a = await _connect(db, db.org_a)
    row_b = await _connect(db, db.org_b)
    # Done when 5: a wire that fails each call stays unused by the profile.
    wire = f.use_wire(monkeypatch, f.Wire(answer=AssertionError("a request left the box")))
    out = await _in(db, profiler.profile, db.org_a, row_a.id)
    assert (out.outcome, out.version) == (profiler.SAVED, 1), out
    again = await _in(db, profiler.profile, db.org_a, row_a.id)
    assert again.outcome == profiler.SAME and again.shape_hash == out.shape_hash
    # Org A cannot profile the connection of org B (R5): no row is seen.
    other = await _in(db, profiler.profile, db.org_a, row_b.id)
    assert other.outcome == "refused:connection"
    assert wire.sent == []
    with db.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text AS org, version, state, untrusted_origin, "
            "made_by FROM connection_semantic_models WHERE connection_id IN (:a, :b)"),
            {"a": str(row_a.id), "b": str(row_b.id)}).fetchall()
    assert [(r.org, r.version, r.state, r.untrusted_origin, r.made_by) for r in rows] == [
        (db.org_a, 1, "draft", False, "code")]

    async with tenant_engine_scope(_dsn(db)), tenant_session(db.org_a) as s:
        await sm.approve(s, row_a.id, 1, "admin")
    names = ZOHO_BOOKS.op("list_bills").projection.fields
    f.use_wire(monkeypatch, f.Wire(answer=_bill_pages()))
    got = await _fetch_bills(db, _Caller(db.org_a, "alice@fetch.test"))
    assert got.body is not None, (got.refusal, got.code, got.http)
    assert _refs(db, got.body["dataset"]) == {
        name: {"entity": "bills", "key": name, "version": 1} for name in names}
    # The answer keeps ``{name: type}``. ``reference_number`` holds the
    # letters "ref", so the check reads the JSON key.
    assert '"ref":' not in json.dumps(got.body)

    # Org B holds no model, so its set of the same op gets no ref.
    f.use_wire(monkeypatch, f.Wire(answer=_bill_pages()))
    got = await _fetch_bills(db, _Caller(db.org_b, "bob@fetch.test"))
    assert got.body is not None, (got.refusal, got.code, got.http)
    assert _refs(db, got.body["dataset"]) == {}

    # The trust mark (``datasets.md`` §6.1): the same model, untrusted, gives none.
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE connection_semantic_models SET untrusted_origin = true "
                       "WHERE connection_id = :a"), {"a": str(row_a.id)})
    f.use_wire(monkeypatch, f.Wire(answer=_bill_pages()))
    got = await _fetch_bills(db, _Caller(db.org_a, "alice@fetch.test"))
    assert got.body is not None
    assert _refs(db, got.body["dataset"]) == {}


# ── 6. SEM-18b-2: the panel routes of the API row, then the ref ─────────────


async def test_6_the_api_model_panel_approves_and_the_fetch_gives_the_ref(
        db, monkeypatch) -> None:
    """Done when of row SEM-18b-2, against the real table, the real queue and
    the real routes. Mutations: drop the org of ``api_row_of`` (org B reads
    the draft), drop ``again`` in ``profile_api`` (no draft 2), drop the
    approve of the route (no ref)."""
    from datetime import UTC, datetime, timedelta

    from acb_common import get_settings
    from gateway.connections import profile_job, profiler
    from gateway.connections.api.zoho_books import ZOHO_BOOKS
    from gateway.jobs import worker
    from gateway.routes import integrations

    from tests.unit.test_connection_model_panel_r8 import _call, _user

    settings = get_settings()
    monkeypatch.setattr(settings, "connection_model_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "job_queue", True, raising=False)
    monkeypatch.setattr(worker, "_HANDLERS", {})
    monkeypatch.setattr(worker, "seed_hooks", [])
    profile_job.register_jobs()
    audits: list[tuple[str, str]] = []
    monkeypatch.setattr(integrations, "audit_integration",
                        lambda user, org, target, **kw: audits.append((target, kw["action"])))
    row_a = await _connect(db, db.org_a)
    wire = f.use_wire(monkeypatch, f.Wire(answer=AssertionError("a request left the box")))
    assert (await _in(db, profiler.profile, db.org_a, row_a.id)).version == 1
    base = f"/integrations/api/{row_a.id}/model"
    try:
        # Org B and a member: the refusals of the MCP routes, and no change.
        b, member, a = _user(db.org_b), _user(db.org_a, ["feature:integrations"]), _user(db.org_a)
        for method, path in (("GET", ""), ("POST", "/1/approve"), ("POST", "/read-again")):
            res = await _call(db, b, method, base + path)
            assert res.status_code == 404, (path, res.text)
            assert "bills" not in res.text
            assert (await _call(db, member, method, base + path)).status_code == 403
        assert _count(db, "SELECT count(*) FROM jobs WHERE kind = :k", k=profile_job.KIND) == 0

        # Org A: the read, the reject of ``total``, then "Read it again".
        read = (await _call(db, a, "GET", base)).json()
        assert read["state"] == "draft" and read["draft"]["version"] == 1
        [code] = [x for x in read["sections"] if x["section"] == "code"]
        [fields] = [p["items"] for p in code["parts"] if p["key"] == "fields"]
        [total] = [i for i in fields if i["item"] == {"entity": "bills", "key": "total",
                                                      "type": "money"}]
        res = await _call(db, a, "POST", base + "/1/part",
                          {"section": "code", "key": "fields", "item_id": total["id"],
                           "verdict": "reject"})
        assert res.status_code == 200, res.text
        res = await _call(db, a, "POST", base + "/read-again")
        assert res.json() == {"state": "queued"}, res.text
        async with tenant_engine_scope(_dsn(db)):
            await worker.run_one(db.org_a, datetime.now(UTC) + timedelta(seconds=5))
        read = (await _call(db, a, "GET", base)).json()
        assert read["draft"]["version"] == 2, read["state"]
        res = await _call(db, a, "POST", base + "/2/approve")
        assert res.status_code == 200, res.text
        assert wire.sent == []
        assert audits == [("api:zoho_books", "integrations.api_model.part"),
                          ("api:zoho_books", "integrations.api_model.approve")]

        names = ZOHO_BOOKS.op("list_bills").projection.fields
        f.use_wire(monkeypatch, f.Wire(answer=_bill_pages()))
        got = await _fetch_bills(db, _Caller(db.org_a, "alice@fetch.test"))
        assert got.body is not None, (got.refusal, got.code, got.http)
        assert _refs(db, got.body["dataset"]) == {
            name: {"entity": "bills", "key": name, "version": 2} for name in names}
    finally:
        with db.admin_engine.begin() as c:
            c.execute(text("DELETE FROM jobs WHERE kind = :k"), {"k": profile_job.KIND})
