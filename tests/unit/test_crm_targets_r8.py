"""R8 — the targets of the CRM (CRX rung 9c, task 6151).

Spec: ``project-docs/specs/crm_complete.md`` §15 9c. Code: ``routes/crm/targets.py``,
the read of ``reports.closed_in`` and the ``targets`` key of ``home.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal (no superuser, no BYPASSRLS), through the real ``/crm`` router, with two
organizations:

1. Migration 763 runs twice with no change. The table holds FORCE RLS, and one key
   holds one target: a NULL owner and a NULL pipeline are one value each.
2. The won side equals Win/loss for the same dates, on random CRMs: for the company,
   for one pipeline (the rule of ``pipeline_takes_unset``) and for one owner (the
   rule of "By owner"). It equals "Won this month" of the CRM Home too.
3. A deal in another currency shows apart and adds nothing to the percent. A target
   with no win reads 0%. A period with no target sends no line. A deal that closes
   after now is no win yet. A month is the month of the CRM zone, and a day out of
   range is 422.
4. Who reads a line: a member reads the company line and their own, and an admin
   reads each line. The Home and the Owners read take the same rule.
5. Only a CRM admin writes, and a member gets plain words. Organization A reads and
   writes nothing of B, through the routes and with SQL as the app role.
6. Each write is a Change history row with Undo. An Undo after a newer change is
   refused in words, and so is the Undo of a clear when a newer target holds its key.
   With two admins, a write from a stale screen and its Undo are refused. A pipeline
   that holds a target stays.
7. With the flag off, each answer is the one of main, and the Home reads no target.
   The Change history knows no area "target", and its rows have no Undo. A Mirror
   CRM gets 409. The statements of the old code work on the new schema.

Without the database every test here SKIPS, and the run reads green. A skip is not
a pass. The mutations that turn this file red are in the pull request.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import random
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit._tenant_ladder import HARNESS_POLICY
from tests.unit.test_crm_product_r8 import _call, _in_org, _principal, _scalar
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"
PATH = "/crm/targets"
DOMAIN = "targets.test"

#: The last instant of December 2026. The window of a month target is then the
#: whole month, so Win/loss can read the same dates.
NOW = datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=UTC)
DEC = "2026-12-01"
#: Win/loss reads ``now - timedelta(days=WINDOW_DAYS)``. This span makes it start
#: at the first instant of December, so both reads take the same dates.
DEC_SPAN = timedelta(days=31) - timedelta(microseconds=1)

_WIPE = ("crm_targets", "crm_change_log", "crm_status_changes", "crm_deals",
         "crm_pipeline_stages", "crm_pipelines", "crm_deal_statuses", "crm_settings")


def _email(org: str, name: str) -> str:
    return f"{name}.{org[:8]}@{DOMAIN}"


def _admin(org: str) -> Any:
    return _principal(_email(org, "boss"), org, "feature:crm", "admin:access:manage")


def _rep(org: str, name: str = "asha") -> Any:
    return _principal(_email(org, name), org, "feature:crm")


def _freeze(monkeypatch: Any, at: datetime) -> None:
    from gateway.routes.crm import home, reports, targets

    for module in (reports, targets, home):
        monkeypatch.setattr(module, "now", lambda at=at: at)


@pytest.fixture
def ns(promoted, monkeypatch):
    """Two Native orgs with the CRM, the Home and the targets on. Each has the
    stages Qualify, Offer, Won and Lost, the deal pipelines Sales (the default) and
    Service, and three active members: an admin and two reps."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_targets_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "app_home_orgs", "*", raising=False)
    _freeze(monkeypatch, NOW)
    orgs = (promoted.org_a, promoted.org_b)

    def wipe(c: Any) -> None:
        for org in orgs:
            for table in _WIPE:
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = "
                               "CAST(:o AS uuid)"), {"o": org})
        c.execute(text(f"DELETE FROM app_user WHERE email LIKE '%@{DOMAIN}'"))

    with promoted.admin_engine.begin() as c:
        wipe(c)
        for org in orgs:
            o = {"o": org}
            for sql in (
                "INSERT INTO crm_settings (organization_id, mode, access) "
                "VALUES (CAST(:o AS uuid), 'native', 'everyone')",
                "INSERT INTO crm_deal_statuses (organization_id, name, position, type, is_default)"
                " VALUES (CAST(:o AS uuid), 'Qualify', 0, 'open', true), "
                "(CAST(:o AS uuid), 'Offer', 1, 'ongoing', false), "
                "(CAST(:o AS uuid), 'Won', 2, 'won', false), "
                "(CAST(:o AS uuid), 'Lost', 3, 'lost', false)",
                "INSERT INTO crm_pipelines (organization_id, name, is_default, kind) VALUES "
                "(CAST(:o AS uuid), 'Sales', true, 'deal'), "
                "(CAST(:o AS uuid), 'Service', false, 'deal')",
            ):
                c.execute(text(sql), o)
            c.execute(text(
                "INSERT INTO crm_pipeline_stages (organization_id, pipeline_id, status_id, "
                "position) SELECT p.organization_id, p.id, s.id, s.position FROM crm_pipelines p "
                "JOIN crm_deal_statuses s ON s.organization_id = p.organization_id "
                "WHERE p.organization_id = CAST(:o AS uuid)"), o)
            for name in ("boss", "asha", "ravi"):
                c.execute(text(
                    "INSERT INTO app_user (email, display_name, status, organization_id) "
                    "VALUES (:e, :n, 'active', CAST(:o AS uuid))"),
                    {"e": _email(org, name), "n": name.title(), "o": org})
    yield promoted
    with promoted.admin_engine.begin() as c:
        wipe(c)


# ── The helpers ─────────────────────────────────────────────────────────────


def _run(p: Any, sql: str, **args: Any) -> Any:
    with p.admin_engine.begin() as c:
        got = c.execute(text(sql), args)
        return got.fetchall() if got.returns_rows else None


def _id(p: Any, org: str, table: str, name: str) -> str:
    return str(_scalar(p, f"SELECT id FROM {table} WHERE organization_id = CAST(:o AS uuid) "
                          "AND name = :n", o=org, n=name))


def _deal(p: Any, org: str, *, amount: float | None, stage: str = "Won",
          pipeline: str | None = "Sales", owner: str | None = None, currency: str = "INR",
          closed: datetime | None = None) -> str:
    """One deal, as the superuser, with the statement of the old code."""
    return str(_run(p, (
        "INSERT INTO crm_deals (organization_id, name, status_id, pipeline_id, owner_email, "
        "amount, currency, closed_at) VALUES (CAST(:o AS uuid), :n, CAST(:s AS uuid), "
        "CAST(:pl AS uuid), :w, :a, :c, :d) RETURNING id"),
        o=org, n=f"D {uuid.uuid4().hex[:6]}", s=_id(p, org, "crm_deal_statuses", stage),
        pl=_id(p, org, "crm_pipelines", pipeline) if pipeline else None, w=owner, a=amount,
        c=currency, d=closed)[0][0])


async def _ok(p: Any, user: Any, method: str, path: str, body: Any = None,
              status: int = 200) -> Any:
    r = await _call(p, user, method, path, body)
    assert r.status_code == status, (method, path, r.status_code, r.text)
    return r.json() if r.content else None


async def _set(p: Any, org: str, amount: float | None, *, period: str = "month",
               start: str = DEC, owner: str | None = None, pipeline: str | None = None,
               currency: str = "INR", user: Any = None, status: int = 200) -> Any:
    return await _ok(p, user or _admin(org), "PUT", PATH, {
        "period": period, "start": start, "owner_email": owner,
        "pipeline_id": _id(p, org, "crm_pipelines", pipeline) if pipeline else None,
        "currency": currency, "amount": amount,
    }, status)


async def _read(p: Any, user: Any, period: str = "month", start: str = DEC) -> dict[str, Any]:
    return await _ok(p, user, "GET", f"{PATH}?period={period}&start={start}")


def _line(body: dict[str, Any], *, owner: str | None = None, pipeline: str | None = None,
          currency: str = "INR") -> dict[str, Any]:
    found = [ln for ln in body["lines"] if ln["owner_email"] == owner
             and ln["pipeline_name"] == pipeline and ln["currency"] == currency]
    assert len(found) == 1, body["lines"]
    return found[0]


def _won(report: dict[str, Any], currency: str, key: str = "won_amount") -> float:
    """The won amount of one currency in a report of ``reports.py``."""
    if report["currency"] == currency:
        return report[key]
    return next((o[key] for o in report["others"] if o["currency"] == currency), 0.0)


async def _history(p: Any, org: str) -> list[dict[str, Any]]:
    return (await _ok(p, _admin(org), "GET", "/crm/change-history?area=target"))["rows"]


def _one(rows: list[dict[str, Any]], action: str) -> dict[str, Any]:
    """The one row of *action* that undoes no row. Two rows can share an instant,
    so a test never takes a row by its place in the list."""
    found = [r for r in rows if r["action"] == action and not r.get("undoes_id")]
    assert len(found) == 1, rows
    return found[0]


async def _undo(p: Any, org: str, change: str, status: int = 200) -> Any:
    return await _ok(p, _admin(org), "POST", f"/crm/change-history/{change}/undo", {}, status)


# ── 1. The schema ───────────────────────────────────────────────────────────


def _migration() -> Path:
    found = [m for m in sorted(_MIGRATIONS.glob("*.sql"))
             if "CREATE TABLE IF NOT EXISTS crm_targets (" in m.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0]


def _catalog(engine: Any) -> list[Any]:
    with engine.connect() as c:
        p = {"t": "crm_targets", "h": HARNESS_POLICY}
        return [[tuple(r) for r in c.execute(text(sql), p)] for sql in (
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = to_regclass(:t)",
            "SELECT column_name, data_type, is_nullable, column_default FROM "
            "information_schema.columns WHERE table_name = :t ORDER BY column_name",
            "SELECT indexname, indexdef FROM pg_indexes WHERE tablename = :t ORDER BY 1",
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = to_regclass(:t) ORDER BY 1",
            "SELECT policyname, qual, with_check FROM pg_policies "
            "WHERE tablename = :t AND policyname <> :h ORDER BY 1",
        )]


def test_r8_migration_763_runs_twice_and_holds_force_rls(promoted) -> None:
    assert _migration().name.startswith("763_")
    before = _catalog(promoted.admin_engine)
    for _ in range(2):
        with promoted.admin_engine.connect() as c:
            with c.connection.dbapi_connection.cursor() as cur:
                cur.execute(_migration().read_text(encoding="utf-8"))
            c.connection.dbapi_connection.commit()
    assert _catalog(promoted.admin_engine) == before
    rls, _cols, indexes, _cons, ((name, qual, check),) = before
    assert rls == [(True, True)]
    assert name == "crm_targets_tenant_isolation"
    assert "app.tenant_id" in qual and "app.tenant_id" in check
    assert any(n == "crm_targets_one" and "UNIQUE" in d for n, d in indexes)


def test_r8_one_key_holds_one_target_and_null_is_a_value(ns) -> None:
    """Mutation: an index on the bare columns lets a second company target in."""
    org = ns.org_a
    insert = ("INSERT INTO crm_targets (organization_id, period_kind, period_start, owner_email, "
              "pipeline_id, amount, currency, created_by, updated_by) VALUES (CAST(:o AS uuid), "
              "'month', DATE '2026-12-01', :w, CAST(:pl AS uuid), 10, :c, 'x', 'x')")
    sales = _id(ns, org, "crm_pipelines", "Sales")
    for owner, pipeline in ((None, None), (_email(org, "asha"), None), (None, sales)):
        _run(ns, insert, o=org, w=owner, pl=pipeline, c="INR")
        with pytest.raises(Exception, match="crm_targets_one"):
            _run(ns, insert, o=org, w=owner, pl=pipeline, c="INR")
    # Another currency is another key.
    _run(ns, insert, o=org, w=None, pl=None, c="USD")
    for bad in ("amount = 0", "currency = 'inr'", "period_start = DATE '2026-12-02'",
                "owner_email = 'Asha@X.test'"):
        with pytest.raises(Exception, match="crm_targets_"):
            _run(ns, f"UPDATE crm_targets SET {bad} WHERE organization_id = CAST(:o AS uuid)",
                 o=org)
    with pytest.raises(Exception, match="crm_targets_period_start"):
        _run(ns, "INSERT INTO crm_targets (organization_id, period_kind, period_start, amount, "
                 "currency, created_by, updated_by) VALUES (CAST(:o AS uuid), 'quarter', "
                 "DATE '2026-11-01', 10, 'INR', 'x', 'x')", o=org)


# ── 2. The won side equals Win/loss for the same dates ──────────────────────


def _random_crm(p: Any, org: str, rng: random.Random) -> list[dict[str, Any]]:
    """Deals of each stage, pipeline, owner and currency, closed before, in and after
    December, and with no close date. The seed decides each one."""
    made = []
    days = [datetime(2026, 11, 30, 23, 59, 59, 999999, tzinfo=UTC),
            datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 15, 9, 30, tzinfo=UTC),
            datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=UTC),
            datetime(2027, 1, 1, tzinfo=UTC), datetime(2026, 9, 2, tzinfo=UTC), None]
    for _ in range(40):
        deal = {
            "amount": rng.choice([None, 0, 1000, 2500.5, 70000]),
            "stage": rng.choice(["Won", "Won", "Won", "Lost", "Offer"]),
            "pipeline": rng.choice(["Sales", "Service", None]),
            "owner": rng.choice([_email(org, "asha"), _email(org, "ravi"), None,
                                 f" {_email(org, 'asha').upper()} "]),
            "currency": rng.choice(["INR", "", "inr ", "USD"]),
            "closed": rng.choice(days),
        }
        _deal(p, org, **deal)
        made.append(deal)
    return made


def _expected(deals: list[dict[str, Any]], *, owner: str | None = None,
              pipelines: tuple[str | None, ...] = ("Sales", "Service", None)) -> dict[str, float]:
    """The won money of December by currency, from the seed, with no code of the app."""
    out: dict[str, float] = defaultdict(float)
    for d in deals:
        closed = d["closed"]
        if d["stage"] != "Won" or closed is None or not (
                datetime(2026, 12, 1, tzinfo=UTC) <= closed <= NOW):
            continue
        if d["pipeline"] not in pipelines:
            continue
        if owner is not None and (d["owner"] or "").strip().lower() != owner:
            continue
        out[(d["currency"] or "").strip().upper() or "INR"] += float(d["amount"] or 0)
    return dict(out)


@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_r8_the_won_side_equals_win_loss_for_the_same_dates(
        ns, monkeypatch, seed: int) -> None:
    """Mutations: a second rule of "won" (a stage name, `closed_at IS NOT NULL`); a
    window that drops the first or the last instant; no pipeline scope; no owner."""
    from gateway.routes.crm import reports

    org, admin = ns.org_a, _admin(ns.org_a)
    deals = _random_crm(ns, org, random.Random(seed))
    _random_crm(ns, ns.org_b, random.Random(seed + 100))
    monkeypatch.setattr(reports, "timedelta", lambda days: DEC_SPAN)
    asha = _email(org, "asha")
    for currency in ("INR", "USD"):
        await _set(ns, org, 100000, currency=currency)
        await _set(ns, org, 100000, currency=currency, owner=asha)
        await _set(ns, org, 100000, currency=currency, pipeline="Sales")
        await _set(ns, org, 100000, currency=currency, pipeline="Service")
    body = await _read(ns, admin)
    loss = await _ok(ns, admin, "GET", "/crm/reports/win-loss")
    assert loss["since"] == "2026-12-01T00:00:00+00:00"
    sales = await _ok(ns, admin, "GET",
                      f"/crm/reports/win-loss?pipeline_id={_id(ns, org, 'crm_pipelines', 'Sales')}")
    service = await _ok(
        ns, admin, "GET",
        f"/crm/reports/win-loss?pipeline_id={_id(ns, org, 'crm_pipelines', 'Service')}")
    owners = (await _ok(ns, admin, "GET", "/crm/reports/owners"))["owners"]
    by_owner = next((r for r in owners if r["owner_email"] == asha), None)
    for currency in ("INR", "USD"):
        company = _line(body, currency=currency)
        assert company["won_amount"] == pytest.approx(_won(loss, currency))
        assert company["won_amount"] == pytest.approx(_expected(deals).get(currency, 0.0))
        # With two pipelines, a deal with no pipeline is on the board of the
        # default one (`core.pipeline_takes_unset`), as in each report.
        line = _line(body, pipeline="Sales", currency=currency)
        assert line["won_amount"] == pytest.approx(_won(sales, currency))
        assert line["won_amount"] == pytest.approx(
            _expected(deals, pipelines=("Sales", None)).get(currency, 0.0))
        line = _line(body, pipeline="Service", currency=currency)
        assert line["won_amount"] == pytest.approx(_won(service, currency))
        assert line["won_amount"] == pytest.approx(
            _expected(deals, pipelines=("Service",)).get(currency, 0.0))
        line = _line(body, owner=asha, currency=currency)
        assert line["won_amount"] == pytest.approx(_expected(deals, owner=asha).get(currency, 0.0))
        if by_owner is not None:
            assert line["won_amount"] == pytest.approx(_won(by_owner, currency))


async def test_r8_the_target_equals_won_this_month_of_the_home(ns) -> None:
    org, admin = ns.org_a, _admin(ns.org_a)
    for amount, closed in ((1000, datetime(2026, 12, 1, tzinfo=UTC)),
                           (2000, datetime(2026, 12, 31, 23, 0, tzinfo=UTC)),
                           (4000, datetime(2026, 11, 30, 23, 0, tzinfo=UTC))):
        _deal(ns, org, amount=amount, closed=closed)
    _deal(ns, org, amount=999, currency="USD", closed=datetime(2026, 12, 3, tzinfo=UTC))
    await _set(ns, org, 6000)
    home = await _ok(ns, admin, "GET", "/crm/home")
    won = home["numbers"]["won_this_month"]
    line = _line({"lines": home["targets"]["month"]})
    assert won["currency"] == "INR" and line["won_amount"] == won["amount"] == 3000
    assert line["percent"] == 50
    assert line["apart"] == [{"currency": "USD", "amount": 999.0, "deals": 1}]


# ── 3. Currencies, 0% and no target ─────────────────────────────────────────


async def test_r8_another_currency_shows_apart_and_adds_nothing(ns) -> None:
    """Mutations: `_amount` over each currency; `apart` that names the currency of
    the line; a percent of the deals of each currency."""
    org, rep = ns.org_a, _rep(ns.org_a)
    for amount, currency in ((620, "INR"), (5000, "USD"), (300, "usd "), (70, "EUR")):
        _deal(ns, org, amount=amount, currency=currency, closed=datetime(2026, 12, 2, tzinfo=UTC))
    await _set(ns, org, 1000)
    line = _line(await _read(ns, rep))
    assert (line["won_amount"], line["won_deals"], line["percent"]) == (620, 1, 62)
    assert line["apart"] == [{"currency": "EUR", "amount": 70.0, "deals": 1},
                             {"currency": "USD", "amount": 5300.0, "deals": 2}]


async def test_r8_no_win_reads_0_and_no_target_sends_no_line(ns) -> None:
    org, rep = ns.org_a, _rep(ns.org_a)
    _deal(ns, org, amount=500, stage="Lost", closed=datetime(2026, 12, 2, tzinfo=UTC))
    _deal(ns, org, amount=500, stage="Offer", closed=None)
    empty = await _read(ns, rep)
    assert empty["lines"] == [] and empty["can_edit"] is False
    assert (empty["start"], empty["end"], empty["zone"]) == ("2026-12-01", "2026-12-31", "UTC")
    await _set(ns, org, 1000)
    line = _line(await _read(ns, rep))
    assert (line["won_amount"], line["percent"]) == (0, 0)
    # A quarter is a calendar quarter: any day of it names it.
    await _set(ns, org, 9000, period="quarter", start="2026-11-17")
    quarter = await _read(ns, rep, "quarter", "2026-10-05")
    assert (quarter["start"], quarter["end"]) == ("2026-10-01", "2026-12-31")
    assert [ln["amount"] for ln in quarter["lines"]] == [9000]
    assert (await _read(ns, rep, "quarter", "2027-01-01"))["lines"] == []


async def test_r8_a_deal_that_closes_after_now_is_no_win_yet(ns, monkeypatch) -> None:
    """Mutation: a window that ends at the end of the period and not at now."""
    org = ns.org_a
    _freeze(monkeypatch, datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    _deal(ns, org, amount=100, closed=datetime(2026, 12, 10, 11, 0, tzinfo=UTC))
    _deal(ns, org, amount=900, closed=datetime(2026, 12, 20, tzinfo=UTC))
    await _set(ns, org, 1000, start="2026-12-31")
    body = await _read(ns, _rep(org), start="2026-12-15")
    assert (body["today"], _line(body)["won_amount"], _line(body)["percent"]) == (
        "2026-12-10", 100, 10)


# ── 4. Who reads a line ─────────────────────────────────────────────────────


async def test_r8_a_member_reads_the_company_and_their_own_and_an_admin_reads_all(ns) -> None:
    """Mutations: VISIBLE_SQL with no owner term (a member reads none of their own),
    or with TRUE (a member reads a colleague); a Home with no narrowing."""
    org = ns.org_a
    asha, ravi = _email(org, "asha"), _email(org, "ravi")
    await _set(ns, org, 1000)
    await _set(ns, org, 2000, owner=asha)
    await _set(ns, org, 3000, owner=ravi)
    await _set(ns, org, 4000, pipeline="Service")
    await _set(ns, org, 5000, owner=asha, pipeline="Sales")

    def seen(body: dict[str, Any]) -> set[tuple[Any, Any]]:
        return {(ln["owner_email"], ln["pipeline_name"]) for ln in body["lines"]}

    assert seen(await _read(ns, _rep(org, "asha"))) == {
        (None, None), (asha, None), (None, "Service"), (asha, "Sales")}
    assert seen(await _read(ns, _rep(org, "ravi"))) == {(None, None), (ravi, None),
                                                        (None, "Service")}
    assert seen(await _read(ns, _admin(org))) == {
        (None, None), (asha, None), (ravi, None), (None, "Service"), (asha, "Sales")}
    # The Home of each reads the company and their own, for each pipeline.
    for user, want in ((_rep(org, "asha"), {None, asha}), (_admin(org), {None})):
        home = await _ok(ns, user, "GET", "/crm/home")
        assert {ln["owner_email"] for ln in home["targets"]["month"]} == want
        assert all(ln["pipeline_id"] is None for ln in home["targets"]["month"])
        assert home["targets"]["quarter"] == []
    # An address in another case is the same member.
    upper = _principal(asha.upper(), org, "feature:crm")
    assert (await _read(ns, upper))["lines"] == (await _read(ns, _rep(org, "asha")))["lines"]


async def test_r8_a_member_writes_nothing_and_reads_plain_words(ns) -> None:
    org = ns.org_a
    got = await _set(ns, org, 1000, user=_rep(org), status=403)
    assert got["detail"] == {"code": "not_crm_admin",
                             "message": "Only a CRM admin can set a target. Ask a CRM admin."}
    assert int(_scalar(ns, "SELECT count(*) FROM crm_targets")) == 0
    # A member reads no target row in the Change history either.
    await _set(ns, org, 1000)
    rows = (await _ok(ns, _rep(org), "GET", "/crm/change-history?area=target"))["rows"]
    assert rows == []


async def test_r8_the_write_checks_its_values_in_words(ns) -> None:
    org = ns.org_a
    lead = str(_run(ns, "INSERT INTO crm_pipelines (organization_id, name, kind) VALUES "
                        "(CAST(:o AS uuid), 'Web', 'lead') RETURNING id", o=org)[0][0])
    other = _id(ns, ns.org_b, "crm_pipelines", "Sales")
    admin = _admin(org)
    for body, status, code in (
        ({"owner_email": "nobody@x.test"}, 422, "owner"),
        ({"pipeline_id": lead}, 422, None),
        ({"pipeline_id": other}, 404, None),
        ({"currency": "RUPEES"}, 422, "currency"),
        ({"amount": -5}, 422, "amount"),
        ({"expect": -5}, 422, "expect"),
        ({"period": "week"}, 422, None),
    ):
        sent = {"period": "month", "start": DEC, "currency": "INR", "amount": 10, **body}
        got = await _ok(ns, admin, "PUT", PATH, sent, status)
        if code:
            assert got["detail"]["code"] == code and got["detail"]["message"]
    assert int(_scalar(ns, "SELECT count(*) FROM crm_targets")) == 0


# ── 5. Organization A never reads or writes B ───────────────────────────────


async def test_r8_organization_a_never_reads_or_writes_b(ns) -> None:
    """Mutations: a statement with no org term, run as a role that skips RLS; an
    org from the body."""
    a, b = ns.org_a, ns.org_b
    _deal(ns, b, amount=777, closed=datetime(2026, 12, 2, tzinfo=UTC))
    await _set(ns, b, 1000)
    await _set(ns, a, 2000)
    line = _line(await _read(ns, _admin(a)))
    assert (line["amount"], line["won_amount"]) == (2000, 0)
    other = (await _read(ns, _admin(b)))["lines"][0]["id"]
    assert other not in {ln["id"] for ln in (await _read(ns, _admin(a)))["lines"]}
    # An org in the body is a 422 (the body forbids extra keys), never a write in B.
    got = await _ok(ns, _admin(a), "PUT", PATH, {
        "period": "month", "start": DEC, "currency": "INR", "amount": 5,
        "organization_id": b}, 422)
    assert got
    # B's change rows stay B's.
    change = _one(await _history(ns, b), "create")["id"]
    await _undo(ns, a, change, 404)
    assert (await _read(ns, _admin(b)))["lines"][0]["amount"] == 1000

    async def as_app(db: Any) -> tuple[int, str]:
        seen = int((await db.execute(text("SELECT count(*) FROM crm_targets"))).scalar() or 0)
        try:
            async with db.begin_nested():
                await db.execute(text(
                    "INSERT INTO crm_targets (organization_id, period_kind, period_start, "
                    "amount, currency, created_by, updated_by) VALUES (CAST(:b AS uuid), "
                    "'month', DATE '2027-01-01', 1, 'INR', 'x', 'x')"), {"b": b})
        except Exception as exc:  # the refusal of the policy
            return seen, str(exc)
        return seen, "written"

    seen, outcome = await _in_org(ns, a, as_app)
    assert seen == 1 and "row-level security" in outcome, outcome
    assert int(_scalar(ns, "SELECT count(*) FROM crm_targets WHERE organization_id = "
                           "CAST(:b AS uuid)", b=b)) == 1


# ── 6. The Change history and Undo ──────────────────────────────────────────


async def test_r8_each_write_is_a_history_row_and_undo_reverses_it(ns) -> None:
    """Mutations: a write with no `log_change`; an Undo with no `changed_since`; an
    Undo of a clear that brings a new id."""
    org = ns.org_a
    await _set(ns, org, 1000)
    first = _line(await _read(ns, _admin(org)))
    await _set(ns, org, 1500)
    rows = await _history(ns, org)
    assert sorted(r["action"] for r in rows) == ["change", "create"]
    made, change = _one(rows, "create"), _one(rows, "change")
    assert {made["entity_id"], change["entity_id"]} == {first["id"]}
    assert change["before"] == {"amount": "1000.00"} and change["after"] == {"amount": "1500.00"}
    assert change["area_label"] == "Target" and change["can_undo"] is True
    # The Undo of the create, after a newer change: refused in words.
    got = await _undo(ns, org, made["id"], 409)
    assert got["detail"] == {"code": "changed_since", "message": (
        "This changed again after this change. Undo the newer change first.")}
    # The Undo of the change puts 1000 back, with a row of its own.
    await _undo(ns, org, change["id"])
    assert _line(await _read(ns, _admin(org)))["amount"] == 1000
    await _undo(ns, org, change["id"], 409)
    # A clear, and its Undo: the same target comes back with its id.
    await _set(ns, org, None)
    assert (await _read(ns, _admin(org)))["lines"] == []
    cleared = _one(await _history(ns, org), "delete")
    assert cleared["entity_id"] == first["id"] and cleared["before"]["amount"] == "1000.00"
    await _undo(ns, org, cleared["id"])
    assert _line(await _read(ns, _admin(org)))["id"] == first["id"]
    # A same amount writes no row.
    count = len(await _history(ns, org))
    await _set(ns, org, 1000)
    assert len(await _history(ns, org)) == count


async def test_r8_the_undo_of_a_clear_refuses_when_a_newer_target_holds_the_key(ns) -> None:
    """Mutation: no check of the key before the insert, so the unique index answers 500."""
    org = ns.org_a
    await _set(ns, org, 1000, owner=_email(org, "asha"))
    await _set(ns, org, None, owner=_email(org, "asha"))
    cleared = _one(await _history(ns, org), "delete")
    await _set(ns, org, 3000, owner=_email(org, "asha"))
    got = await _undo(ns, org, cleared["id"], 409)
    assert got["detail"]["code"] == "changed_since", (got, await _history(ns, org))
    assert [ln["amount"] for ln in (await _read(ns, _admin(org)))["lines"]] == [3000]


async def test_r8_a_pipeline_with_a_target_stays_and_the_old_delete_still_runs(
        ns, monkeypatch) -> None:
    """S4. The Undo of a pipeline create refuses while a target names the pipeline.
    The CRM reset and the statements of the old code still delete it (R6).
    Mutation: no target check in ``pipelines.delete_pipeline_in``."""
    from gateway.routes.crm.pipelines import TARGETS_HELD_TEXT

    org, admin = ns.org_a, _admin(ns.org_a)
    monkeypatch.setattr(get_settings(), "crm_pipelines_orgs", "*", raising=False)
    await _ok(ns, admin, "POST", "/crm/pipelines", {
        "name": "Field", "copy_from": _id(ns, org, "crm_pipelines", "Sales")}, 201)
    made = _one((await _ok(ns, admin, "GET", "/crm/change-history?area=pipeline"))["rows"],
                "create")["id"]
    await _set(ns, org, 1000, pipeline="Field")
    got = await _undo(ns, org, made, 409)
    assert got["detail"] == {"code": "in_use", "message": TARGETS_HELD_TEXT}
    assert TARGETS_HELD_TEXT == "This pipeline has targets. Clear them first."
    assert [ln["pipeline_name"] for ln in (await _read(ns, admin))["lines"]] == ["Field"]
    # With the target cleared, the same Undo removes the pipeline.
    await _set(ns, org, None, pipeline="Field")
    await _undo(ns, org, made)
    assert _scalar(ns, "SELECT count(*) FROM crm_pipelines WHERE name = 'Field'") == 0

    # The old code deletes a pipeline as before. Its target goes too, and the
    # Undo of the target create says that it is gone.
    target = (await _set(ns, org, 1000, pipeline="Service"))["change_id"]
    service = _id(ns, org, "crm_pipelines", "Service")

    async def old(db: Any) -> None:
        await db.execute(text("DELETE FROM crm_pipeline_stages WHERE pipeline_id = "
                              "CAST(:p AS uuid)"), {"p": service})
        await db.execute(text("DELETE FROM crm_pipelines WHERE id = CAST(:p AS uuid)"),
                         {"p": service})

    await _in_org(ns, org, old)
    assert (await _read(ns, admin))["lines"] == []
    got = await _undo(ns, org, target, 409)
    assert got["detail"]["code"] == "gone"


async def _put(p: Any, user: Any, amount: float | None, status: int = 200, **more: Any) -> Any:
    return await _ok(p, user, "PUT", PATH, {"period": "month", "start": DEC,
                                            "currency": "INR", "amount": amount, **more}, status)


async def _undo_here(p: Any, user: Any, change: str, status: int = 200) -> Any:
    return await _ok(p, user, "POST", f"{PATH}/{change}/undo", {}, status)


async def test_r8_two_admins_a_stale_write_and_a_stale_undo_are_refused(
        ns, monkeypatch) -> None:
    """S1. The screen sends the amount that it read, and its Undo is the one Undo
    of the Change history. Mutations: no ``expect`` check in the PUT; a target
    Undo route that runs a row of another area."""
    from gateway.routes.crm.targets import STALE_TEXT

    org = ns.org_a
    one = _admin(org)
    two = _principal(_email(org, "chief"), org, "feature:crm", "admin:access:manage")
    made = await _put(ns, one, 1000, expect=None)
    assert made["action"] == "create" and made["change_id"]
    first = _line(made)["id"]
    changed = await _put(ns, two, 2000, expect=1000)
    assert changed["action"] == "change" and changed["change_id"] != made["change_id"]
    # The first admin still shows 1000. A write from that screen is refused in
    # words, and it changes nothing.
    got = await _put(ns, one, 3000, 409, expect=1000)
    assert (got["detail"]["code"], got["detail"]["message"]) == ("changed_since", STALE_TEXT)
    got = await _put(ns, one, None, 409, expect=1000)
    assert got["detail"]["code"] == "changed_since"
    assert _line(await _read(ns, one))["amount"] == 2000
    # The Undo of the screen of the first admin, after the newer change: 409.
    got = await _undo_here(ns, one, made["change_id"], 409)
    assert got["detail"]["code"] == "changed_since"
    assert _line(await _read(ns, one))["amount"] == 2000
    # A clear, and its Undo through the screen: the same target, with its id.
    cleared = await _put(ns, two, 0, expect=2000)
    assert cleared["action"] == "delete" and cleared["lines"] == []
    back = await _undo_here(ns, two, cleared["change_id"])
    assert back["change"]["action"] == "create"
    assert _line(await _read(ns, one))["id"] == first
    await _undo_here(ns, two, cleared["change_id"], 409)
    # The redo of the screen sends the amount before the Undo: it writes again.
    redo = await _put(ns, two, None, expect=2000)
    assert redo["action"] == "delete"
    # 0 or a same amount with no target writes nothing, and names no row.
    none = await _put(ns, one, 0, expect=None)
    assert none.get("change_id") is None and none.get("action") is None
    # The route undoes a row of the target area only, for an admin only.
    monkeypatch.setattr(get_settings(), "crm_pipelines_orgs", "*", raising=False)
    await _ok(ns, one, "POST", "/crm/pipelines", {
        "name": "Field", "copy_from": _id(ns, org, "crm_pipelines", "Sales")}, 201)
    other = _one((await _ok(ns, one, "GET", "/crm/change-history?area=pipeline"))["rows"],
                 "create")["id"]
    got = await _undo_here(ns, one, other, 404)
    assert got["detail"]["code"] == "no_change"
    assert _scalar(ns, "SELECT count(*) FROM crm_pipelines WHERE name = 'Field'") == 1
    await _undo_here(ns, _rep(org), str(uuid.uuid4()), 403)
    # An admin of organization B finds no row of A.
    await _undo_here(ns, _admin(ns.org_b), made["change_id"], 404)


async def test_r8_a_retry_after_a_lost_answer_saves_once_and_keeps_its_undo(ns) -> None:
    """Should-fix 1. The answer of a write got lost, and "Try again" sends the
    same PUT with the same ``expect``. It answers 200, writes no second row, and
    names the row of the first write, so the screen keeps its Undo. Mutation:
    the same-amount answer after the stale check, so the retry reads "Nothing
    was saved" for a write that landed."""
    org = ns.org_a
    one = _admin(org)
    two = _principal(_email(org, "chief"), org, "feature:crm", "admin:access:manage")
    await _put(ns, one, 1000, expect=None)
    first = await _put(ns, one, 2000, expect=1000)
    rows = len(await _history(ns, org))
    again = await _put(ns, one, 2000, expect=1000)
    assert (again["change_id"], again["action"]) == (first["change_id"], "change")
    assert len(await _history(ns, org)) == rows
    assert _line(again)["amount"] == 2000
    # The Undo of the screen still reaches the write that landed.
    await _undo_here(ns, one, again["change_id"])
    assert _line(await _read(ns, one))["amount"] == 1000
    # A clear and its retry: one row, and the retry names it.
    cleared = await _put(ns, one, None, expect=1000)
    rows = len(await _history(ns, org))
    retry = await _put(ns, one, 0, expect=1000)
    assert (retry["change_id"], retry["action"]) == (cleared["change_id"], "delete")
    assert retry["lines"] == [] and len(await _history(ns, org)) == rows
    # Another admin put the amount there: 200 and no Undo, never a false 409.
    await _put(ns, two, 4000, expect=None)
    same = await _put(ns, one, 4000, expect=1000)
    assert same.get("change_id") is None and _line(same)["amount"] == 4000
    assert len(await _history(ns, org)) == rows + 1


async def test_r8_a_save_that_is_no_retry_gets_no_undo_of_an_older_write(ns) -> None:
    """The row of a same-amount answer must fit the ``expect`` of THIS request.
    Mutation: ``_landed`` with no check of ``expect``, so a plain save of the
    amount on screen gets the Undo of an older create, and that Undo deletes
    the target."""
    org = ns.org_a
    one = _admin(org)
    two = _principal(_email(org, "chief"), org, "feature:crm", "admin:access:manage")
    asha, ravi = _email(org, "asha"), _email(org, "ravi")
    # A plain save from the form of the amount that the target holds.
    await _put(ns, one, 5000, expect=None)
    rows = len(await _history(ns, org))
    plain = await _put(ns, one, 5000, expect=5000)
    assert plain.get("change_id") is None and plain.get("action") is None
    assert len(await _history(ns, org)) == rows and _line(plain)["amount"] == 5000
    # B moves A's target away and back. A's save then names no row of A's.
    await _put(ns, one, 2000, expect=None, owner_email=asha)
    await _put(ns, two, 3000, expect=2000, owner_email=asha)
    await _put(ns, two, 2000, expect=3000, owner_email=asha)
    rows = len(await _history(ns, org))
    late = await _put(ns, one, 2000, expect=2000, owner_email=asha)
    assert late.get("change_id") is None
    assert len(await _history(ns, org)) == rows
    assert _line(late, owner=asha)["amount"] == 2000
    # A retry in another currency never names the row of the first currency.
    await _put(ns, one, 1000, expect=None, owner_email=ravi)
    await _put(ns, one, 1000, expect=None, owner_email=ravi, currency="USD")
    await _put(ns, one, None, expect=1000, owner_email=ravi)
    usd = await _put(ns, one, None, expect=1000, owner_email=ravi, currency="USD")
    inr_retry = await _put(ns, one, 0, expect=1000, owner_email=ravi)
    assert inr_retry.get("change_id") is None
    usd_retry = await _put(ns, one, 0, expect=1000, owner_email=ravi, currency="USD")
    assert (usd_retry["change_id"], usd_retry["action"]) == (usd["change_id"], "delete")


async def test_r8_the_month_is_the_month_of_the_crm_zone(ns, monkeypatch) -> None:
    """S5. A CRM in Asia/Kolkata starts December at 18:30 UTC on 30 November.
    Mutation: a ``window_of`` that reads the days in UTC."""
    from gateway.routes.crm import targets

    org = ns.org_a

    async def kolkata(*_a: Any, **_k: Any) -> str:
        return "Asia/Kolkata"

    monkeypatch.setattr(targets, "crm_zone", kolkata)
    _freeze(monkeypatch, datetime(2026, 12, 20, 12, 0, tzinfo=UTC))
    # 30 November 23:30 in Kolkata: a win of November.
    _deal(ns, org, amount=1000, closed=datetime(2026, 11, 30, 18, 0, tzinfo=UTC))
    # 1 December 01:30 in Kolkata: a win of December.
    _deal(ns, org, amount=100, closed=datetime(2026, 11, 30, 20, 0, tzinfo=UTC))
    await _set(ns, org, 1000)
    body = await _read(ns, _rep(org))
    assert (body["start"], body["end"], body["zone"]) == ("2026-12-01", "2026-12-31",
                                                          "Asia/Kolkata")
    line = _line(body)
    assert (line["won_amount"], line["won_deals"], line["percent"]) == (100, 1, 10)
    # 5:29 on 1 December in Kolkata is still 30 November in UTC.
    _freeze(monkeypatch, datetime(2026, 11, 30, 23, 59, tzinfo=UTC))
    assert (await _read(ns, _rep(org)))["today"] == "2026-12-01"


async def test_r8_a_day_out_of_range_is_422_and_never_500(ns) -> None:
    """N2. Mutation: no year bound, so the end of 9999-12 overflows into a 500."""
    org = ns.org_a
    for start in ("9999-12-01", "0001-01-01"):
        got = await _ok(ns, _rep(org), "GET", f"{PATH}?period=month&start={start}", status=422)
        assert got["detail"]["code"] == "start"
        got = await _set(ns, org, 1000, start=start, status=422)
        assert got["detail"]["code"] == "start"
    assert len((await _ok(ns, _rep(org), "GET",
                          f"{PATH}?period=quarter&start=9998-12-31"))["lines"]) == 0


# ── 7. The flag, Mirror mode and the old code ───────────────────────────────


async def test_r8_with_the_flag_off_each_answer_is_the_one_of_main(ns, monkeypatch) -> None:
    """Mutations: no flag check on the Home (it reads targets); a mode key that is
    there off the flag."""
    from gateway.routes.crm import targets

    org = ns.org_a
    _deal(ns, org, amount=500, closed=datetime(2026, 12, 2, tzinfo=UTC))
    made = (await _set(ns, org, 1000))["change_id"]
    # A row that an Undo reached already. Off the flag it is 404 too, never 409.
    changed = (await _set(ns, org, 1500))["change_id"]
    await _undo(ns, org, changed)
    admin, rep = _admin(org), _rep(org)
    on_home = await _ok(ns, rep, "GET", "/crm/home")
    assert (await _ok(ns, rep, "GET", "/crm/mode"))["targets"] is True
    monkeypatch.setattr(get_settings(), "crm_targets_orgs", ns.org_b, raising=False)

    async def no_read(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the Home read a target off the flag")

    monkeypatch.setattr(targets, "read_lines", no_read)
    for user in (admin, rep):
        for method, path, body in (("GET", PATH, None), ("PUT", PATH, {"bad": 1})):
            got = await _call(ns, user, method, path, body)
            assert got.status_code == 404, (method, got.text)
        assert "targets" not in await _ok(ns, user, "GET", "/crm/mode")
    off_home = await _ok(ns, rep, "GET", "/crm/home")
    assert "targets" not in off_home
    assert off_home == {k: v for k, v in on_home.items() if k != "targets"}
    # The reports read as on main.
    loss = await _ok(ns, admin, "GET", "/crm/reports/win-loss")
    assert (loss["won"], loss["won_amount"]) == (1, 500)
    # The Change history knows no area "target", as on main, and its rows have no
    # Undo. Mutation: no ``area_on`` check in ``change_log.undo_change``.
    got = await _ok(ns, admin, "GET", "/crm/change-history?area=target", status=422)
    assert "target" not in str(got["detail"]).split("One of:")[1]
    for path in (f"/crm/change-history/{made}/undo", f"{PATH}/{made}/undo",
                 f"/crm/change-history/{changed}/undo"):
        got = await _ok(ns, admin, "POST", path, {}, 404)
    assert got["detail"]["code"] == "no_change", got
    assert _scalar(ns, "SELECT amount FROM crm_targets WHERE organization_id = "
                       "CAST(:o AS uuid)", o=org) == 1000
    rows = (await _ok(ns, admin, "GET", "/crm/change-history"))["rows"]
    assert all(r["can_undo"] is False for r in rows if r["area"] == "target")


async def test_r8_a_mirror_crm_gets_409_and_no_target(ns) -> None:
    """The one Undo refuses a row of a Native CRM that is in Mirror mode now
    (``mode_changed``), through either route."""
    org = ns.org_a
    made = (await _set(ns, org, 1000))["change_id"]
    _run(ns, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = CAST(:o AS uuid)",
         o=org)
    for method, body in (("GET", None), ("PUT", {"period": "month", "start": DEC,
                                                  "currency": "INR", "amount": 5})):
        got = await _ok(ns, _admin(org), method, PATH, body, 409)
        assert got["detail"]["code"] == "mirror_mode_targets"
    for path in (f"/crm/change-history/{made}/undo", f"{PATH}/{made}/undo"):
        got = await _ok(ns, _admin(org), "POST", path, {}, 409)
        assert got["detail"]["code"] == "mode_changed", got
    assert _scalar(ns, "SELECT count(*) FROM crm_targets WHERE organization_id = "
                       "CAST(:o AS uuid)", o=org) == 1
    assert "targets" not in await _ok(ns, _admin(org), "GET", "/crm/mode")
    assert "targets" not in await _ok(ns, _admin(org), "GET", "/crm/home")
