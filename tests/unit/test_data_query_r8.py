"""R8: the dataset query (WS-DATA DATA-2c, task 5410).

Spec: ``project-docs/specs/datasets.md`` §5.3, §6.2, §6.3, §11.2 and §14.
Modules: ``gateway/datasets/query.py`` (the compiler and the run),
``gateway/datasets/store.query_set`` (the one statement), and
``orchestrator/data_tools.py`` (the chat tool).

What this proves against a REAL Postgres (R8), as the NON-privileged role of
the phase-4 rehearsal (no superuser, no BYPASSRLS), with two organizations.
One case for each line of "done when" of §17.2, and the brief of task 5410:

1. the sum of ``balance`` by customer equals the fixture sum, over 1,000
   invoices with balances that are not numbers. ``not_numbers`` counts them,
   and the query does not fail. A list of the top 10 of one branch and a
   date filter over dates that are no real days also match the fixture;
2. a second org gets "not found";
3. another member of the same org gets "not found";
4. a query of over 5 s ends with the fixed text of §14. The statement is
   ``pg_sleep(6)``, put in through the compiler (``query.compile_query`` is
   patched for this case only). The time cap is the real
   ``QUERY_SECONDS`` of 5 s, not a lowered one;
5. in a room run where a member lacks the grant, the read is "not found". The
   folded check is the one that ``executor._integration_authorizer`` builds
   for the room, with the real roles and a real deny of the second member.
   The same member reads the set in a solo run (the positive control);
6. with ``DATASETS_ORGS`` off for the org, the tool refuses with ``off``;
7. the READ ONLY transaction refuses a write: a ``DELETE`` put in through the
   compiler fails with SQLSTATE 25006, and every row stays.

DATA-3b-1 (task 5416, ``datasets.md`` §9) adds two cases of a spawn worker.
The worker step is the real ``_tool_injection._inject_job_api_tools``, and
the query is the real ``data_query`` that it attaches:

11. a worker of a member of org A, given a handle of a set of org B, gets the
    one "not found". The control: the worker of the maker in org B reads the
    totals of the set. Both members have the same email;
12. a worker whose folded check lacks the grant of the connection (the room
    of case 5) gets "not found". The control: the solo check reads the set.

Mutation of DATA-3b-1, red here: the worker gives the tool a check that
always allows, and not the folded one (case 12). Case 11 rests on FORCE RLS
and the org of the run binding.

Without the database the suite SKIPS, and the run reads green. A skip is not
a pass.

Mutations, each red here: drop ``SET TRANSACTION READ ONLY`` from
``store.query_set`` (case 7). Drop the timeout ``set_config`` (case 4, the
statement then sleeps 6 s and answers). Call ``build`` before ``_readable``
(cases 2 and 3 then show a grammar error for a hostile query). Give the tool
the actor's own check in place of the folded one (case 5).
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

_TEMPLATE = "zoho_books"
TAG = uuid.uuid4().hex[:8]
ALICE = f"alice.{TAG}@dq.test"
BOB = f"bob.{TAG}@dq.test"
CUSTOMERS = ("Acme", "Bharat Tools", "Cosmo", "Delta", "Eagle", "Fable", "Gamma", "Helix")
BRANCHES = ("Pune", "Bengaluru", "Delhi")
COLUMNS = [
    {"name": "invoice_number", "type": "text"},
    {"name": "customer_name", "type": "text"},
    {"name": "branch_name", "type": "select"},
    {"name": "balance", "type": "money"},
    {"name": "due_date", "type": "date"},
]
_PLAIN = re.compile(r"-?(0|[1-9][0-9]{0,29})(\.[0-9]{1,30})?")


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_data_query_r8.py" in r8_lists.must_run()


# ── The fixture of 1,000 invoices ───────────────────────────────────────────


def _balance(i: int) -> Any:
    """The balance of invoice *i*. Most are JSON numbers. Some are text
    numbers, and some are not numbers at all."""
    if i % 97 == 0:
        return "n/a"
    if i % 89 == 0:
        return ""
    if i % 83 == 0:
        return "1,250.00"
    if i % 79 == 0:
        return {"amount": 5}
    if i % 61 == 0:
        return True
    if i % 73 == 0:
        return None
    if i % 71 == 0:
        return "250.75"
    return round(((i * 7919) % 100_000) / 100, 2)


def _due(i: int) -> Any:
    if i % 53 == 0:
        return "2026-02-30"
    if i % 47 == 0:
        return "soon"
    return (date(2026, 1, 1) + timedelta(days=i % 365)).isoformat()


def _invoice(i: int) -> dict[str, Any]:
    row: dict[str, Any] = {
        "invoice_number": f"INV-{i:05d}",
        "customer_name": CUSTOMERS[i % len(CUSTOMERS)],
        "branch_name": BRANCHES[i % len(BRANCHES)],
        "due_date": _due(i),
    }
    if i % 67 != 0:  # a few rows have no balance key at all
        row["balance"] = _balance(i)
    return row


INVOICES = [_invoice(i) for i in range(1000)]


def _number(value: Any) -> Decimal | None:
    """The rule of the compiler: a JSON number, or a text of the plain shape."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return Decimal(repr(value))
    if isinstance(value, str) and _PLAIN.fullmatch(value):
        return Decimal(value)
    return None


def _not_number(row: dict[str, Any]) -> bool:
    return "balance" in row and row["balance"] is not None and _number(row["balance"]) is None


def _real_day(value: Any) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
    except ValueError:
        return None


# ── Helpers ─────────────────────────────────────────────────────────────────


class _Caller:
    """The caller of the store: the org and the member of the run binding,
    and a permission check. ``ChatCaller`` has the same three fields."""

    def __init__(self, org: str, email: str, has: Any = None) -> None:
        self.organization_id = org
        self.email = email
        self.has_permission = has or (lambda _perm: True)


def _dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


async def _in(ns: Any, fn: Any, *args: Any, **kw: Any) -> Any:
    async with tenant_engine_scope(_dsn(ns)):
        return await fn(*args, **kw)


async def _in_session(ns: Any, org: str, fn: Any, *args: Any, **kw: Any) -> Any:
    from acb_common.db import tenant_session

    async with tenant_engine_scope(_dsn(ns)), tenant_session(org) as s:
        return await fn(s, *args, **kw)


def _count(ns: Any, sql: str, **params: Any) -> int:
    with ns.admin_engine.connect() as c:
        return int(c.execute(text(sql), params).scalar() or 0)


@pytest.fixture
def db(promoted, monkeypatch):  # noqa: F811 — a fixture
    """``DATASETS_ORGS=*``, and no set and no test connection before or after."""
    from acb_common import get_settings

    from tests.unit import _api_call_fakes as fakes

    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)
    fakes.use_redis(monkeypatch, fakes.FakeRedis())  # the query limiter (task 5508)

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
    from gateway.connections import store as connections
    from gateway.routes.api_connections import OWNING_APP

    return await _in_session(
        ns, org, connections.save_no_secret, org, f"api:{_TEMPLATE}", OWNING_APP,
        provider_meta={"grant": "use"}, connected_by="admin@dq.test")


@contextlib.contextmanager
def _bound(run: Any) -> Any:
    """The artifact context that the executor binds for *run*. DATA-2b: the
    store reads the bound context to ask the mail predicate."""
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    with artifact_context_scope():
        bind_artifact_context(session_id=run.thread_id, agent_name=run.agent_name)
        yield


async def _invoices_set(ns: Any, caller: _Caller, *, state: str = "ready") -> str:
    """A set of the 1,000 invoices of the fixture, made by the one writer."""
    from gateway.datasets import store

    conn = await _connect(ns, str(caller.organization_id))
    run = store.RunRef(agent_name="orchestrator", thread_id=f"t-{uuid.uuid4().hex[:12]}")
    with _bound(run):
        made = await _in(ns, store.create_data_set, caller, run, source_kind="api",
                         connection_id=conn.id, op="list_invoices", args={"status": "unpaid"},
                         columns=COLUMNS)
    got = await _in(ns, store.append_rows, caller, made.handle, INVOICES)
    assert got.written == len(INVOICES)
    await _in(ns, store.finish_set, caller, made.handle, state,
              stopped_by="time" if state == "partial" else None)
    return made.handle


async def _ask(ns: Any, caller: Any, handle: str, query: Any) -> Any:
    from gateway.datasets import query as dq

    return await _in(ns, dq.run_query, caller, handle, query)


# ── 1. The sum of balance by customer equals the fixture sum ────────────────


async def test_1_the_sum_of_balance_by_customer_equals_the_fixture_sum(db) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    out = await _ask(db, alice, handle, {
        "group_by": {"field": "customer_name"},
        "measures": [{"op": "sum", "field": "balance"}, {"op": "count"}]})
    assert out.refusal is None, out.refusal
    body = out.body

    sums: dict[str, Decimal] = defaultdict(Decimal)
    rows: dict[str, int] = defaultdict(int)
    for row in INVOICES:
        rows[row["customer_name"]] += 1
        sums[row["customer_name"]] += _number(row.get("balance")) or Decimal(0)
    not_numbers = sum(1 for row in INVOICES if _not_number(row))
    assert not_numbers >= 30, "the fixture holds values that are not numbers"

    got = {g["key"]: g for g in body["groups"]}
    assert set(got) == set(CUSTOMERS)
    for name in CUSTOMERS:
        assert Decimal(got[name]["sum(balance)"]) == sums[name], name
        assert got[name]["count"] == got[name]["rows"] == rows[name]
    assert Decimal(body["totals"]["sum(balance)"]) == sum(sums.values())
    assert body["matched"] == body["totals"]["count"] == 1000
    assert body["not_numbers"] == {"balance": not_numbers}
    assert body["other"] is None and body["rows_in_set"] == 1000
    # The groups come in the order of the first measure, the largest first.
    order = [Decimal(g["sum(balance)"]) for g in body["groups"]]
    assert order == sorted(order, reverse=True)
    assert (body["state"], body["partial"]) == ("complete", False)


async def test_1_the_top_10_of_one_branch_and_the_average_match_the_fixture(db) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice, state="partial")
    out = await _ask(db, alice, handle, {
        "filter": [{"field": "branch_name", "op": "eq", "value": "Pune"},
                   {"field": "balance", "op": "gt", "value": 0}],
        "sort": {"field": "balance", "dir": "desc"}, "limit": 10})
    assert out.refusal is None, out.refusal
    pune = [(i, r) for i, r in enumerate(INVOICES) if r["branch_name"] == "Pune"
            and (_number(r.get("balance")) or 0) > 0]
    top = sorted(pune, key=lambda p: (-_number(p[1]["balance"]), p[0]))[:10]
    assert [r["invoice_number"] for r in out.body["rows"]] == [r["invoice_number"] for _, r in top]
    assert out.body["matched"] == len(pune) and out.body["more"] is True
    assert (out.body["state"], out.body["partial"], out.body["stopped_by"]) == (
        "partial", True, "time")

    avg = await _ask(db, alice, handle, {"measures": [{"op": "average", "field": "balance"}]})
    numbers = [n for r in INVOICES if (n := _number(r.get("balance"))) is not None]
    want = (sum(numbers) / len(numbers)).quantize(Decimal("0.000001"))
    assert Decimal(avg.body["totals"]["average(balance)"]) == want


async def test_1_an_average_of_numbers_past_28_digits_is_exact_and_does_not_raise(db) -> None:
    from gateway.datasets import store

    alice = _Caller(db.org_a, "alice@dq.test")
    conn = await _connect(db, db.org_a)
    run = store.RunRef(agent_name="orchestrator", thread_id=f"t-{uuid.uuid4().hex[:12]}")
    with _bound(run):
        made = await _in(db, store.create_data_set, alice, run, source_kind="api",
                         connection_id=conn.id, op="list_invoices", args={"status": "unpaid"},
                         columns=COLUMNS)
    big = str(10**29)  # 30 digits, the most of a plain number text, so the mean needs past 28
    rows = [{"invoice_number": f"INV-{i}", "customer_name": "A", "branch_name": "Pune",
             "due_date": "2026-01-01", "balance": big} for i in range(3)]
    await _in(db, store.append_rows, alice, made.handle, rows)
    await _in(db, store.finish_set, alice, made.handle, "ready", stopped_by=None)
    out = await _ask(db, alice, made.handle, {
        "measures": [{"op": "sum", "field": "balance"}, {"op": "average", "field": "balance"}]})
    assert out.refusal is None, out.refusal
    assert out.body["totals"]["sum(balance)"] == str(3 * 10**29)
    assert out.body["totals"]["average(balance)"] == big


async def test_1_a_date_filter_over_days_that_are_not_real_does_not_fail(db) -> None:
    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    out = await _ask(db, alice, handle, {
        "filter": [{"field": "due_date", "op": "lt", "value": "2026-07-01"}],
        "group_by": {"field": "due_date", "bucket": "month"}, "measures": [{"op": "count"}]})
    assert out.refusal is None, out.refusal
    days = [d for r in INVOICES if (d := _real_day(r["due_date"])) and d < date(2026, 7, 1)]
    assert out.body["matched"] == len(days)
    months: dict[str, int] = defaultdict(int)
    for d in days:
        months[d.strftime("%Y-%m")] += 1
    assert {g["key"]: g["count"] for g in out.body["groups"]} == months


# ── 2. and 3. A second org and another member get "not found" ──────────────


async def test_2_a_second_org_gets_not_found(db) -> None:
    from gateway.datasets import store

    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    for query in ({"measures": [{"op": "count"}]}, {"filter": [{"field": "nope", "op": "x"}]}):
        out = await _ask(db, _Caller(db.org_b, "alice@dq.test"), handle, query)
        assert (out.body, out.refusal) == (None, store.NOT_FOUND)


async def test_3_another_member_gets_not_found(db) -> None:
    from gateway.datasets import store

    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    assert (await _ask(db, alice, handle, {})).refusal is None, "the positive control"
    for query in ({"measures": [{"op": "count"}]}, {"filter": [{"field": "nope", "op": "x"}]}):
        out = await _ask(db, _Caller(db.org_a, "bob@dq.test"), handle, query)
        assert (out.body, out.refusal) == (None, store.NOT_FOUND)
    denied = _Caller(db.org_a, "alice@dq.test", has=lambda _p: False)
    assert (await _ask(db, denied, handle, {})).refusal == store.NOT_FOUND


# ── 4. A query of over 5 s ends with the fixed text ────────────────────────


async def test_4_a_query_of_over_5_seconds_ends_with_the_fixed_text(db, monkeypatch) -> None:
    from gateway.datasets import query as dq

    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    assert dq.QUERY_SECONDS == 5
    slow = dq.Compiled(sql="SELECT pg_sleep(6) AS total FROM dset_rows LIMIT 1",
                       params={}, kind="list", limit=1)
    monkeypatch.setattr(dq, "compile_query", lambda _c, _q, **_k: slow)
    started = time.monotonic()
    async with asyncio.timeout(30):  # a hang guard only (clock-flake fence, rule B)
        out = await _ask(db, alice, handle, {})
    took = time.monotonic() - started
    # ``too_slow`` proves the 5 s limit ended the 6 s query. This proves it waited.
    assert out.refusal == "This query took too long. Narrow the filter."
    assert out.code == "too_slow"
    assert took >= 4.5, took


# ── 5. A room member without the grant makes the read "not found" ──────────


@pytest.fixture
def room(db, monkeypatch):
    """Alice and Bob in org A with the real system role ``admin``, because a
    books connection asks for ``integrations:manage`` too (D-API-3). Bob holds
    a deny of the use of the Zoho Books connection. One room holds both."""
    import acb_auth.access as access_mod

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    access_mod.invalidate()
    org = db.org_a
    with db.admin_engine.begin() as c:
        c.execute(text("SELECT provision_org_roles(:o)"), {"o": org})
        rid = str(c.execute(text(
            "SELECT id FROM org_role WHERE organization_id = CAST(:o AS uuid) AND slug = 'admin'"),
            {"o": org}).scalar())
        ids = {}
        for email in (ALICE, BOB):
            ids[email] = str(c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id"),
                {"e": email, "o": org}).scalar())
            c.execute(text(
                "INSERT INTO user_role (user_id, role_id, organization_id) "
                "VALUES (CAST(:u AS uuid), CAST(:r AS uuid), CAST(:o AS uuid))"),
                {"u": ids[email], "r": rid, "o": org})
        c.execute(text(
            "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
            "set_by, organization_id) VALUES (CAST(:u AS uuid), :p, 'deny', 'DATA-2c R8', "
            "'seed@dq.test', CAST(:o AS uuid))"),
            {"u": ids[BOB], "p": f"integrations:use:api-{_TEMPLATE}", "o": org})
        room_id = str(uuid.uuid4())
        c.execute(text(
            "INSERT INTO chat_session (id, user_id, agent_name, organization_id) "
            "VALUES (:s, :u, 'orchestrator', CAST(:o AS uuid))"),
            {"s": room_id, "u": ALICE, "o": org})
        for subject in (ALICE, BOB):
            c.execute(text(
                "INSERT INTO chat_session_participant (session_id, subject, role, "
                "organization_id) VALUES (:s, :u, 'member', CAST(:o AS uuid))"),
                {"s": room_id, "u": subject, "o": org})
    try:
        yield room_id
    finally:
        access_mod.invalidate()
        with db.admin_engine.begin() as c:
            c.execute(text("DELETE FROM chat_session WHERE id = :s"), {"s": room_id})
            c.execute(text("DELETE FROM app_user WHERE email IN (:a, :b)"), {"a": ALICE, "b": BOB})


async def _run_check(ns: Any, thread: str | None) -> Any:
    """The folded check of a run of Alice, as the run builds it: the
    ``has_permission`` of ``executor._integration_authorizer``."""
    import acb_auth.access as access_mod
    from acb_common.db import bind_tenant, release_tenant
    from orchestrator import executor

    access_mod.invalidate()
    async with tenant_engine_scope(_dsn(ns)):
        token = bind_tenant(ns.org_a)
        try:
            authz = await executor._integration_authorizer({"user_email": ALICE}, thread)
        finally:
            release_tenant(token)
    has = getattr(authz, "has_permission", None)
    assert callable(has), "the run carries the folded check"
    return has


async def test_5_a_room_member_without_the_grant_makes_the_read_not_found(db, room) -> None:
    pytest.importorskip("orchestrator")
    from gateway.datasets import store
    from gateway.routes.api_connections import ChatCaller

    maker = _Caller(db.org_a, ALICE)
    handle = await _invoices_set(db, maker)
    query = {"group_by": {"field": "customer_name"}, "measures": [{"op": "sum", "field": "balance"}]}

    solo = ChatCaller(organization_id=db.org_a, email=ALICE,
                      has_permission=await _run_check(db, None))
    ok = await _ask(db, solo, handle, query)
    assert ok.refusal is None and ok.body["matched"] == 1000, "the positive control"

    folded = ChatCaller(organization_id=db.org_a, email=ALICE,
                        has_permission=await _run_check(db, room))
    out = await _ask(db, folded, handle, query)
    assert (out.body, out.refusal) == (None, store.NOT_FOUND)


# ── 6. With the flag off, the tool refuses ─────────────────────────────────


async def test_6_with_the_flag_off_the_tool_refuses(db, monkeypatch) -> None:
    pytest.importorskip("orchestrator")
    from acb_common import get_settings
    from gateway.datasets import store

    from orchestrator import api_tools, data_tools

    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    monkeypatch.setattr(api_tools, "_bound_org", lambda: db.org_a)
    monkeypatch.setattr(api_tools, "_bound_member", lambda: "alice@dq.test")
    (tool,) = data_tools.build_tools(data_tools.Binding(
        org=db.org_a, member="alice@dq.test", has=lambda _p: True))

    on = await _in(db, tool.func, dataset=handle, query={"measures": [{"op": "count"}]})
    assert "TOOL DATA" in on and '"matched": 1000' in on, "the positive control"

    monkeypatch.setattr(get_settings(), "datasets_orgs", db.org_b, raising=False)
    assert await _in(db, tool.func, dataset=handle, query={}) == store.OFF_TEXT


# ── 7. The READ ONLY transaction refuses a write ───────────────────────────


async def test_7_the_read_only_transaction_refuses_a_write(db, monkeypatch) -> None:
    from gateway.datasets import query as dq
    from gateway.datasets import store
    from sqlalchemy.exc import DBAPIError

    alice = _Caller(db.org_a, "alice@dq.test")
    handle = await _invoices_set(db, alice)
    rows = "SELECT count(*) FROM data_set_rows WHERE data_set_id = :h"
    assert _count(db, rows, h=handle) == 1000
    # The store puts ``WITH dset_rows AS (...)`` before the text, so a second
    # CTE that deletes rows joins the one statement.
    write = dq.Compiled(
        sql=", gone AS (DELETE FROM data_set_rows RETURNING 1) SELECT count(*) AS n FROM gone",
        params={}, kind="list", limit=1)

    with pytest.raises(DBAPIError) as err:
        await _in(db, store.query_set, alice, handle, lambda _s: write,
                  timeout_ms=dq.QUERY_SECONDS * 1000)
    orig = err.value.orig
    assert str(getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)) == "25006"
    assert _count(db, rows, h=handle) == 1000

    monkeypatch.setattr(dq, "compile_query", lambda _c, _q, **_k: write)
    out = await _ask(db, alice, handle, {})
    assert (out.refusal, out.code) == (dq.FAILED_TEXT, "failed")
    assert _count(db, rows, h=handle) == 1000


async def test_8_the_61st_query_of_a_member_in_a_minute_is_refused(db, monkeypatch) -> None:
    """Task 5508 (§11.2, §12). A member gets 60 queries a minute. The 61st
    gets the fixed limit text and opens no database session. Another member
    of the same org still reads, so the limit counts each member alone.
    Mutation: no ``_spend`` in ``run_query`` -> the 61st reads -> red. A
    member key from the org only -> Bob is refused -> red."""
    from gateway.connections import mcp_tools
    from gateway.datasets import bounds, store

    # Task 5740: the limiter counts in a fixed window of a minute. On the wall
    # clock, the 60 queries and the 61st can cross a window edge, and then the
    # 61st counts in a new window and reads. Pin the limiter's clock to one
    # instant 1 s into a window, so all 61 count in one window. Each test has its
    # own FakeRedis (the ``db`` fixture), so the fixed window key is new each run.
    monkeypatch.setattr(mcp_tools, "_now", lambda: 1_800_000_001.0)
    assert 1_800_000_000 % mcp_tools.RATE_WINDOW_S == 0

    alice = _Caller(db.org_a, "alice@dq.test")
    bob = _Caller(db.org_a, "bob@dq.test")
    handle = await _invoices_set(db, alice)
    ask = {"measures": [{"op": "count"}]}
    for _ in range(bounds.QUERY_MEMBER_PER_MINUTE):
        out = await _ask(db, alice, handle, ask)
        assert out.refusal is None, out.refusal

    opened: list[str] = []
    real = store.tenant_session

    def _watch(org: str, *a: Any, **k: Any) -> Any:
        opened.append(org)
        return real(org, *a, **k)

    monkeypatch.setattr(store, "tenant_session", _watch)
    over = await _ask(db, alice, handle, ask)
    assert over.code == "rate_limit" and over.body is None
    assert over.refusal is not None and over.refusal.startswith("Too many dataset queries")
    assert opened == [], "a refused query opened a session"

    other = await _ask(db, bob, handle, ask)
    assert other.code == "not_found"  # Bob has no grant to Alice's set, but he got a read
    assert opened, "the query of another member did not reach the store"


# ── 9. The `age` bucket (DATA-2d, task 5411) ────────────────────────────────

_AGE_EDGES = [30, 60, 90]
_AGED_COLUMNS = [*COLUMNS, {"name": "paid_at", "type": "datetime"}]


async def _rows_set(ns: Any, caller: _Caller, rows: list[dict[str, Any]],
                    columns: list[dict[str, Any]]) -> str:
    from gateway.datasets import store

    conn = await _connect(ns, str(caller.organization_id))
    run = store.RunRef(agent_name="orchestrator", thread_id=f"t-{uuid.uuid4().hex[:12]}")
    with _bound(run):
        made = await _in(ns, store.create_data_set, caller, run, source_kind="api",
                         connection_id=conn.id, op="list_invoices", args={}, columns=columns)
    await _in(ns, store.append_rows, caller, made.handle, rows)
    await _in(ns, store.finish_set, caller, made.handle, "ready", stopped_by=None)
    return made.handle


def _age_label(age: int | None) -> str:
    if age is None:
        return "no date"
    if age <= 0:
        return "not due"
    low = 1
    for edge in _AGE_EDGES:
        if age <= edge:
            return f"{low}-{edge}"
        low = edge + 1
    return f"over {_AGE_EDGES[-1]}"


async def test_9_age_groups_the_rows_by_the_edges_in_utc(db) -> None:
    """``datasets.md`` §6.2. An org with no CRM zone reads its days in UTC.
    Ages 0, 1, 30, 31, 90 and 91, a future date, and three rows with no
    date. An age of 90 is in ``61-90``. A future date is ``not due``. A null,
    a missing key and a text that is not a date are ``no date``. Mutations:
    ``<`` in place of ``<=`` at an edge -> 30 and 90 move up -> red. Group
    the null with ``not due`` -> red. Order by the first measure -> red."""
    from datetime import UTC, datetime

    alice = _Caller(db.org_a, "alice@dq.test")
    today = datetime.now(UTC).date()
    ages = [0, 1, 30, 31, 90, 91, -5]
    rows: list[dict[str, Any]] = [
        {"invoice_number": f"A{age}", "balance": 1000 + age,
         "due_date": (today - timedelta(days=age)).isoformat()} for age in ages]
    rows += [{"invoice_number": "N1", "balance": 7, "due_date": None},
             {"invoice_number": "N2", "balance": 8},
             {"invoice_number": "N3", "balance": 9, "due_date": "soon"}]
    handle = await _rows_set(db, alice, rows, COLUMNS)
    out = await _ask(db, alice, handle, {
        "group_by": {"field": "due_date", "bucket": "age", "edges": _AGE_EDGES},
        "measures": [{"op": "sum", "field": "balance"}, {"op": "count"}]})
    assert out.refusal is None, out.refusal
    got = [(g["key"], g["count"], Decimal(g["sum(balance)"])) for g in out.body["groups"]]
    assert got == [
        ("not due", 2, Decimal(1000 + 995)),
        ("1-30", 2, Decimal(1001 + 1030)),
        ("31-60", 1, Decimal(1031)),
        ("61-90", 1, Decimal(1090)),
        ("over 90", 1, Decimal(1091)),
        ("no date", 3, Decimal(24)),
    ]
    assert out.body["group_by"] == "due_date" and out.body["other"] is None
    assert out.body["matched"] == out.body["totals"]["count"] == len(rows)


@pytest.mark.parametrize("zone", ["Pacific/Kiritimati", "Pacific/Pago_Pago", "UTC"])
async def test_9_age_reads_the_days_in_the_org_zone(db, monkeypatch, zone: str) -> None:
    """The zone is the one of ``field_sql.crm_zone``. The query day and the
    day of a datetime are in that zone. A date is its own day. The model of
    each row is Python's ``zoneinfo``, and the rows sit on both sides of the
    date line, so the zone of +14 gives other groups than UTC (checked
    first). Mutation: read the query day in UTC -> the +14 and -11 cases go
    red."""
    from datetime import UTC, datetime
    from datetime import time as clock
    from zoneinfo import ZoneInfo

    from gateway.routes.crm import field_sql

    asked: list[str] = []

    async def _zone(_db: Any, org: Any) -> str:
        asked.append(str(org))
        return zone

    monkeypatch.setattr(field_sql, "crm_zone", _zone)
    alice = _Caller(db.org_a, "alice@dq.test")
    now = datetime.now(UTC)
    day = now.date()
    instants = [datetime.combine(day - timedelta(days=k), clock(h, 30), tzinfo=UTC)
                for k in (-1, 0, 1, 30, 31, 60, 61, 90, 91) for h in (0, 23)]
    rows = [{"invoice_number": f"T{i}", "balance": 1, "paid_at": at.isoformat()}
            for i, at in enumerate(instants)]
    rows.append({"invoice_number": "T-none", "balance": 1, "paid_at": None})

    def _model(name: str) -> dict[str, int]:
        here = ZoneInfo(name)
        today = now.astimezone(here).date()
        counts: dict[str, int] = defaultdict(int)
        for at in instants:
            counts[_age_label((today - at.astimezone(here).date()).days)] += 1
        counts["no date"] += 1
        return dict(counts)

    assert _model("Pacific/Kiritimati") != _model("UTC"), "the rows do not test the zone"
    handle = await _rows_set(db, alice, rows, _AGED_COLUMNS)
    out = await _ask(db, alice, handle, {
        "group_by": {"field": "paid_at", "bucket": "age", "edges": _AGE_EDGES}})
    assert out.refusal is None, out.refusal
    assert asked == [db.org_a], "the store did not read the zone of the org once"
    assert {g["key"]: g["count"] for g in out.body["groups"]} == _model(zone)

    # A date column is its own day: only the query day moves with the zone.
    dated = [{"invoice_number": f"D{k}", "due_date": (day - timedelta(days=k)).isoformat()}
             for k in (0, 30, 31)]
    handle = await _rows_set(db, alice, dated, COLUMNS)
    out = await _ask(db, alice, handle, {
        "group_by": {"field": "due_date", "bucket": "age", "edges": _AGE_EDGES}})
    today = now.astimezone(ZoneInfo(zone)).date()
    want: dict[str, int] = defaultdict(int)
    for k in (0, 30, 31):
        want[_age_label((today - (day - timedelta(days=k))).days)] += 1
    assert {g["key"]: g["count"] for g in out.body["groups"]} == dict(want)


async def test_9_the_real_zone_of_an_org_with_no_crm_is_utc(db) -> None:
    """No patch: ``field_sql.crm_zone`` runs in the READ ONLY session of the
    query, and an org with no CRM mirror reads UTC."""
    from gateway.datasets import store
    from gateway.routes.crm import field_sql

    got = await _in_session(db, db.org_a, field_sql.crm_zone, db.org_a)
    assert got == "UTC"
    zone = await _in_session(db, db.org_a, store._org_zone, db.org_a)
    assert zone == "UTC"


async def test_10_a_small_limit_shows_every_age_group_with_a_filter_and_an_average(db) -> None:
    """Fix round P3. ``limit`` 3 on six age groups folds nothing into
    ``other``: overdue rows and rows with no date stay apart. The filter keeps
    one branch, and the average of each group matches the fixture. Mutation:
    drop the ``max`` of the age limit in ``query.build`` -> ``61-90``,
    ``over 90`` and ``no date`` fold into ``other`` -> red."""
    from datetime import UTC, datetime

    alice = _Caller(db.org_a, "alice@dq.test")
    today = datetime.now(UTC).date()
    rows: list[dict[str, Any]] = []
    for branch in ("Pune", "Delhi"):
        for age, balance in ((-3, 10), (5, 20), (45, 30), (75, 40), (80, 50), (120, 60)):
            rows.append({"invoice_number": f"{branch}{age}", "branch_name": branch,
                         "balance": balance, "due_date": (today - timedelta(days=age)).isoformat()})
        rows.append({"invoice_number": f"{branch}-none", "branch_name": branch, "balance": 70})
    handle = await _rows_set(db, alice, rows, COLUMNS)
    out = await _ask(db, alice, handle, {
        "filter": [{"field": "branch_name", "op": "eq", "value": "Pune"}],
        "group_by": {"field": "due_date", "bucket": "age", "edges": _AGE_EDGES},
        "measures": [{"op": "average", "field": "balance"}, {"op": "count"}], "limit": 3})
    assert out.refusal is None, out.refusal
    got = [(g["key"], g["count"], Decimal(g["average(balance)"])) for g in out.body["groups"]]
    assert got == [("not due", 1, Decimal(10)), ("1-30", 1, Decimal(20)), ("31-60", 1, Decimal(30)),
                   ("61-90", 2, Decimal(45)), ("over 90", 1, Decimal(60)),
                   ("no date", 1, Decimal(70))]
    assert out.body["other"] is None and out.body["matched"] == 7
    assert out.body["query"]["limit"] == 6


# ── 11. and 12. A spawn worker reads as its parent (DATA-3b-1, task 5416) ──


def _run_authz(has: Any) -> Any:
    """A grant check of the shape of ``executor._integration_authorizer``,
    with the folded check *has*."""

    def _authorized(_service: str) -> bool:
        return True

    _authorized.has_permission = has  # type: ignore[attr-defined]
    return _authorized


async def _worker_query(ns: Any, org: str, member: str, has: Any, handle: str) -> Any:
    """The worker step of a job that names ``data_query``, in a run of
    *member* in *org*, then one query of *handle* through the tool that the
    step attached. Returns what the step held and the answer."""
    from types import SimpleNamespace

    from acb_common import bind_run_context, clear_run_context
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills import subagent_contract as sc
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
    from orchestrator._tool_injection import _inject_job_api_tools

    from tests.unit._maf_mcp_fakes import native_agent

    token = bind_tenant(org)
    bind_run_context(user=member, member_verified=True)
    try:
        async with tenant_engine_scope(_dsn(ns)):
            with artifact_context_scope():
                bind_artifact_context(run_id=f"run-w-{uuid.uuid4().hex[:8]}",
                                      agent_name=sc.WORKER_NAME)
                sc.bind_job(sc.Job(number=1, job="Sum the balance.", tools=("data_query",),
                                   tier="fast"))
                agent = native_agent()
                held = await _inject_job_api_tools(
                    [agent], sc.WORKER_NAME, frozenset(), organization_id=org,
                    is_authorized=_run_authz(has), batch_thread=False, no_egress=False)
            tools = {getattr(t, "name", ""): t for t in agent.default_options.get("tools") or []}
            answer = await tools["data_query"].func(dataset=handle, query={
                "group_by": {"field": "customer_name"},
                "measures": [{"op": "sum", "field": "balance"}]})
    finally:
        clear_run_context()
        release_tenant(token)
    return SimpleNamespace(held=held, names=set(tools), answer=str(answer))


@pytest.fixture
def spawn_flags(db, monkeypatch):
    """The API flags, the brief block and ``SUBAGENT_DATA_TOOLS_ORGS`` for
    each org. ``DATASETS_ORGS`` comes from :func:`db`."""
    from acb_common import get_settings

    for name in ("api_connections_orgs", "api_chat_orgs", "connected_systems_orgs",
                 "subagent_data_tools_orgs"):
        monkeypatch.setattr(get_settings(), name, "*", raising=False)
    return db


async def test_11_a_worker_of_org_a_gets_not_found_for_a_set_of_org_b(spawn_flags) -> None:
    pytest.importorskip("orchestrator")
    from gateway.datasets import store

    db = spawn_flags
    member = "alice@dq.test"
    handle = await _invoices_set(db, _Caller(db.org_b, member))
    a = await _worker_query(db, db.org_a, member, lambda _p: True, handle)
    assert a.held == {"data_query"} and "data_fetch" not in a.names
    assert a.answer == store.NOT_FOUND
    # The control: the worker of the maker in org B reads the totals.
    b = await _worker_query(db, db.org_b, member, lambda _p: True, handle)
    assert b.held == {"data_query"}
    assert "TOOL DATA" in b.answer and '"matched": 1000' in b.answer, b.answer


async def test_12_a_worker_whose_folded_check_lacks_the_grant_gets_not_found(
        spawn_flags, room) -> None:
    pytest.importorskip("orchestrator")
    from gateway.datasets import store

    db = spawn_flags
    handle = await _invoices_set(db, _Caller(db.org_a, ALICE))
    solo = await _worker_query(db, db.org_a, ALICE, await _run_check(db, None), handle)
    assert "TOOL DATA" in solo.answer and '"matched": 1000' in solo.answer, "the control"
    folded = await _worker_query(db, db.org_a, ALICE, await _run_check(db, room), handle)
    assert folded.held == {"data_query"}
    assert folded.answer == store.NOT_FOUND
