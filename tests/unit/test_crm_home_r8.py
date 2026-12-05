"""AH-4, R8: ``GET /crm/home`` on a REAL Postgres (task 5135).

Spec: ``project-docs/specs/navigation_shell.md`` §4.6.9a, the AH-4 row and
rules 1 to 10. The route is ``gateway/routes/crm/home.py``.

**Two organizations.** ME is a member of org B. ME also owns deals, leads
and follow-ups in org A, under the same address, with large amounts. So a
read that loses its org term shows org A's rows in org B.

What this proves, through the real ``/crm`` router as the app role that RLS
holds (``acb_app_h3rls``):

* The flag: with ``APP_HOME_ORGS`` off, or on for the other org only, the
  read answers 404 ``app_home_off``. The router gate runs first, so a member
  without CRM access gets 403.
* Rule 1 and 2: the open total equals ``GET /crm/reports/pipeline``, in two
  currencies, and no figure adds two currencies.
* The link table: each list count equals its tile. Closing this month, won
  this month, each pipeline tile (the deal list and the board), Leads,
  Contacts and Companies.
* Rule 7 and 8: no row of org A counts. A converted lead never counts.
  Another member's rows never appear in Needs me.
* Rule 6: in Mirror mode the read marks the hidden parts, and shows no zero
  for them.
* On the owner role, which RLS does not hold, each NEW statement still reads
  org B only. The owner session must see both orgs, or it proves nothing.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import calendar
import contextlib
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ME = f"home-me-{TAG}@ah4.test"
#: A member in New York, a zone behind UTC.
NYC = f"home-ny-{TAG}@ah4.test"
COLL = f"home-coll-{TAG}@ah4.test"

#: The one instant of the suite, and ``home._now`` reads it. The ``_instant``
#: fixture pins it at run time, never at import: CI runs a file up to 30
#: minutes after import (#951). A fixed date cannot work, because the SQL of
#: the read also uses ``now()``.
NOW: datetime
#: The member zone and the CRM zone of a Native CRM are both UTC here.
TODAY: date
MONTH_START: date
MONTH_END: date
MONTH_START_AT: datetime


@pytest.fixture(scope="module", autouse=True)
def _instant() -> None:
    global NOW, TODAY, MONTH_START, MONTH_END, MONTH_START_AT
    NOW = datetime.now(UTC).replace(microsecond=0)
    TODAY = NOW.date()
    MONTH_START = TODAY.replace(day=1)
    MONTH_END = TODAY.replace(day=calendar.monthrange(TODAY.year, TODAY.month)[1])
    MONTH_START_AT = datetime.combine(MONTH_START, time.min, tzinfo=UTC)


_TABLES = (
    "crm_status_changes", "crm_deal_contacts", "crm_activities", "crm_deals",
    "crm_leads", "crm_contacts", "crm_companies", "crm_pipeline_stages",
    "crm_pipelines", "crm_settings", "crm_deal_statuses", "crm_lead_statuses",
    "user_settings", "crm_mapping_plans", "crm_source_profiles",
)


def _principal(email: str, org: str, *perms: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(perms)), organization_id=org)


def _me(org: str) -> Any:
    return _principal(ME, org, "feature:crm")


@contextlib.asynccontextmanager
async def _as(p: Any, org: str, *, owner: bool = False):
    """Bind *org* and point the shared engine at the app role, or at the
    superuser that RLS does not hold (``owner``)."""
    from acb_common.db import bind_tenant, release_tenant

    url = (p.admin_engine.url if owner else p.app_url).render_as_string(hide_password=False)
    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(url):
            yield
    finally:
        release_tenant(token)


async def _call(p: Any, user: Any, path: str, params: dict | None = None) -> Any:
    """One GET through the real ``/crm`` router as *user*. The tenant comes
    from the user, as ``_with_resolved_access`` binds it."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(p.app_url.render_as_string(hide_password=False)),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                              base_url="http://crm.test") as client,
        ):
            return await client.get(path, params=params)
    finally:
        release_tenant(scope)


@pytest.fixture(autouse=True)
def _switches(monkeypatch):
    """The CRM switch on, the Home flag on for each org, the clock frozen."""
    from acb_common import get_settings
    from gateway.routes.crm import home

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "app_home_orgs", "*", raising=False)
    monkeypatch.setattr(home, "_now", lambda: NOW)


def _task_day(day: date) -> datetime:
    """A task's due_at, as the CRM stores it: a DATE at 00:00 UTC."""
    return datetime.combine(day, time.min, tzinfo=UTC)


def _seed_org(c: Any, org: str) -> None:
    """The settings, the stages and ME's zone of one org."""
    from gateway.routes.crm import seed as crm_seed

    c.execute(text(
        "INSERT INTO crm_settings (organization_id, mode, access) VALUES "
        "(CAST(:o AS uuid), 'native', 'everyone')"), {"o": org})
    for name, color, position, kind, is_default, probability in crm_seed.DEAL_STATUSES:
        c.execute(text(crm_seed._DEAL_SQL), {
            "organization_id": org, "name": name, "color": color,
            "position": position, "type": kind, "is_default": is_default,
            "probability": probability})
    for name, color, position, kind, is_default in crm_seed.LEAD_STATUSES:
        c.execute(text(crm_seed._LEAD_SQL), {
            "organization_id": org, "name": name, "color": color,
            "position": position, "type": kind, "is_default": is_default})
    c.execute(text(
        "UPDATE crm_deal_statuses SET max_dwell_days = 10 "
        "WHERE organization_id = CAST(:o AS uuid) AND name = 'Proposal'"), {"o": org})
    c.execute(text(
        "INSERT INTO user_settings (user_id, timezone, organization_id) VALUES "
        "(:e, 'UTC', CAST(:o AS uuid))"), {"e": ME, "o": org})


@pytest.fixture(scope="module")
def seeded(promoted, _instant):  # noqa: F811
    """The rows, seeded as the superuser."""
    from gateway.routes.crm import seed as crm_seed

    p = promoted
    ids: dict[str, Any] = {}
    with p.admin_engine.begin() as c:
        def one(sql: str, **binds: Any) -> str:
            return str(c.execute(text(sql), binds).scalar_one())

        for org in (p.org_a, p.org_b):
            _seed_org(c, org)

        def stage(org: str, name: str) -> str:
            return one("SELECT id FROM crm_deal_statuses WHERE organization_id = "
                       "CAST(:o AS uuid) AND name = :n", o=org, n=name)

        def pipeline(org: str, name: str, *, default: bool, position: int) -> str:
            pid = one("INSERT INTO crm_pipelines (organization_id, name, kind, is_default, "
                      "position) VALUES (CAST(:o AS uuid), :n, 'deal', :d, :p) RETURNING id",
                      o=org, n=name, d=default, p=position)
            for pos, row in enumerate(crm_seed.DEAL_STATUSES):
                c.execute(text(
                    "INSERT INTO crm_pipeline_stages (organization_id, pipeline_id, status_id, "
                    "position) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), CAST(:s AS uuid), "
                    ":pos)"), {"o": org, "p": pid, "s": stage(org, row[0]), "pos": pos})
            return pid

        def deal(org: str, name: str, stage_name: str, *, pipe: str | None, amount: float,
                 currency: str = "INR", owner: str = ME, close: date | None = None,
                 closed_at: datetime | None = None, in_stage_days: float = 0) -> str:
            return one(
                "INSERT INTO crm_deals (organization_id, name, status_id, pipeline_id, "
                "amount, currency, owner_email, expected_close_date, closed_at, "
                "status_changed_at) VALUES (CAST(:o AS uuid), :n, CAST(:s AS uuid), "
                "CAST(:p AS uuid), :a, :cur, :w, :c, :ca, :at) RETURNING id",
                o=org, n=name, s=stage(org, stage_name), p=pipe, a=amount, cur=currency,
                w=owner, c=close, ca=closed_at, at=NOW - timedelta(days=in_stage_days))

        def lead(org: str, name: str, *, owner: str, age_days: float,
                 converted: str | None = None) -> str:
            return one(
                "INSERT INTO crm_leads (organization_id, lead_name, status_id, owner_email, "
                "created_at, converted_deal_id) VALUES (CAST(:o AS uuid), :n, (SELECT id "
                "FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid) AND "
                "is_default), :w, :at, CAST(:cv AS uuid)) RETURNING id",
                o=org, n=name, w=owner, at=NOW - timedelta(days=age_days), cv=converted)

        def contact(org: str, first: str) -> str:
            return one("INSERT INTO crm_contacts (organization_id, first_name) VALUES "
                       "(CAST(:o AS uuid), :f) RETURNING id", o=org, f=first)

        def company(org: str, name: str) -> str:
            return one("INSERT INTO crm_companies (organization_id, name) VALUES "
                       "(CAST(:o AS uuid), :n) RETURNING id", o=org, n=name)

        def task(org: str, *, due: datetime, by: str, contact_id: str) -> None:
            c.execute(text(
                "INSERT INTO crm_activities (organization_id, type, subject, due_at, "
                "created_by, contact_id) VALUES (CAST(:o AS uuid), 'task', 'follow up', "
                ":due, :by, CAST(:c AS uuid))"),
                {"o": org, "due": due, "by": by, "c": contact_id})

        def move(org: str, deal_id: str, frm: str | None, to: str, ago: timedelta) -> None:
            c.execute(text(
                "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
                "from_status, to_status, changed_by, changed_at) VALUES (CAST(:o AS uuid), "
                "'deal', CAST(:d AS uuid), :f, :t, :by, :at)"),
                {"o": org, "d": deal_id, "f": frm, "t": to, "by": ME, "at": NOW - ago})

        b = p.org_b
        ids["sales"] = pipeline(b, "Sales", default=True, position=0)
        ids["partners"] = pipeline(b, "Partners", default=False, position=1)
        ids["open_inr"] = deal(b, "Pump order", "Proposal", pipe=ids["sales"], amount=1000,
                               close=MONTH_END)
        ids["open_usd"] = deal(b, "Export order", "Negotiation", pipe=ids["partners"],
                               amount=200, currency="USD", owner=COLL,
                               close=MONTH_END + timedelta(days=1))
        # A deal with no pipeline belongs on the default board (CRM-M4).
        ids["unset"] = deal(b, "No pipeline", "Qualification", pipe=None, amount=50)
        ids["won"] = deal(b, "Won now", "Closed Won", pipe=ids["sales"], amount=700,
                          closed_at=NOW - timedelta(seconds=1))
        ids["won_old"] = deal(b, "Won last month", "Closed Won", pipe=ids["sales"],
                              amount=300, closed_at=MONTH_START_AT - timedelta(days=2))
        ids["won_nodate"] = deal(b, "Won no date", "Closed Won", pipe=ids["sales"], amount=5)
        ids["lost"] = deal(b, "Lost deal", "Closed Lost", pipe=ids["sales"], amount=80,
                           close=MONTH_END)
        ids["quiet"] = deal(b, "Quiet deal", "Proposal", pipe=ids["sales"], amount=10,
                            currency="USD", in_stage_days=12)
        ids["passed"] = deal(b, "Late deal", "Needs Analysis", pipe=ids["sales"], amount=100,
                             close=TODAY - timedelta(days=40))
        ids["coll_quiet"] = deal(b, "Their quiet deal", "Proposal", pipe=ids["partners"],
                                 amount=1, owner=COLL, in_stage_days=30)
        ids["coll_passed"] = deal(b, "Their late deal", "Needs Analysis",
                                  pipe=ids["partners"], amount=1, owner=COLL,
                                  close=TODAY - timedelta(days=40))
        ids["lead_new"] = lead(b, "New lead", owner=ME, age_days=1)
        ids["lead_old"] = lead(b, "Old lead", owner=ME, age_days=10)
        ids["lead_coll"] = lead(b, "Their lead", owner=COLL, age_days=1)
        ids["lead_conv"] = lead(b, "Converted lead", owner=ME, age_days=1,
                                converted=ids["won"])
        ids["c_overdue"] = contact(b, "Overdue")
        ids["c_today"] = contact(b, "Today")
        ids["c_coll"] = contact(b, "Coll")
        ids["company"] = company(b, "Globex")
        task(b, due=_task_day(TODAY - timedelta(days=1)), by=ME, contact_id=ids["c_overdue"])
        task(b, due=_task_day(TODAY), by=ME, contact_id=ids["c_today"])
        task(b, due=_task_day(TODAY - timedelta(days=3)), by=COLL, contact_id=ids["c_coll"])
        move(b, ids["won"], "Negotiation", "Closed Won", timedelta(hours=1))
        move(b, ids["open_inr"], "Qualification", "Proposal", timedelta(hours=2))
        move(b, ids["lost"], "Proposal", "Closed Lost", timedelta(hours=3))
        move(b, ids["passed"], "Qualification", "Needs Analysis", timedelta(days=10))

        # ── org A: the same address, big amounts, a row of each kind ───────
        a = p.org_a
        a_pipe = pipeline(a, "Org A sales", default=True, position=0)
        pipeline(a, "Org A partners", default=False, position=1)
        ids["a_open"] = deal(a, "Org A open", "Proposal", pipe=a_pipe, amount=99999,
                             close=MONTH_END, in_stage_days=40)
        ids["a_usd"] = deal(a, "Org A usd", "Negotiation", pipe=None, amount=99999,
                            currency="USD", close=TODAY - timedelta(days=40))
        ids["a_won"] = deal(a, "Org A won", "Closed Won", pipe=a_pipe, amount=99999,
                            closed_at=NOW - timedelta(seconds=5))
        deal(a, "Org A won no date", "Closed Won", pipe=a_pipe, amount=1)
        ids["a_lead"] = lead(a, "Org A lead", owner=ME, age_days=1)
        ids["a_contact"] = contact(a, "Org A")
        company(a, "Org A co")
        task(a, due=_task_day(TODAY - timedelta(days=1)), by=ME, contact_id=ids["a_contact"])
        task(a, due=_task_day(TODAY), by=ME, contact_id=ids["a_contact"])
        move(a, ids["a_won"], "Negotiation", "Closed Won", timedelta(minutes=30))

        # ── NYC: a task of today sorts before a call of yesterday ─────────
        c.execute(text(
            "INSERT INTO user_settings (user_id, timezone, organization_id) VALUES "
            "(:e, 'America/New_York', CAST(:o AS uuid))"), {"e": NYC, "o": b})
        ny_today = NOW.astimezone(ZoneInfo("America/New_York")).date()
        ids["c_ny"] = contact(b, "New York")
        task(b, due=_task_day(ny_today), by=NYC, contact_id=ids["c_ny"])
        c.execute(text(
            "INSERT INTO crm_activities (organization_id, type, subject, due_at, "
            "created_by, contact_id) VALUES (CAST(:o AS uuid), 'call', 'late call', "
            ":due, :by, CAST(:c AS uuid))"),
            {"o": b, "by": NYC, "c": ids["c_ny"],
             "due": datetime.combine(ny_today, time.min,
                                     tzinfo=ZoneInfo("America/New_York"))
             - timedelta(hours=1)})
    yield ids
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            for table in _TABLES:
                if table == "crm_source_profiles":
                    c.execute(text("DELETE FROM crm_source_profiles WHERE organization_id "
                                   "= CAST(:o AS uuid)"), {"o": org})
                    c.execute(text("DELETE FROM integration_connections WHERE "
                                   "organization_id = CAST(:o AS uuid) AND provider = "
                                   "'zoho' AND owning_app = 'crm'"), {"o": org})
                    continue
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": org})


def _set(p: Any, org: str, column: str, value: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(f"UPDATE crm_settings SET {column} = :v "
                       "WHERE organization_id = CAST(:o AS uuid)"), {"v": value, "o": org})


async def _home(p: Any, org: str) -> dict:
    resp = await _call(p, _me(org), "/crm/home")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _org_a_ids(s: dict[str, Any]) -> set[str]:
    return {v for k, v in s.items() if k.startswith("a_")}


def _all_ids(body: dict) -> set[str]:
    """Each record id that the answer names, in Needs me and Recent."""
    found: set[str] = set()
    for rows in body["needs_me"].values():
        if isinstance(rows, list):
            found |= {r["record_id"] for r in rows}
    found |= {i["record_id"] for i in body["recent"]["items"]}
    return found


class TestTheGate:
    async def test_the_flag_off_answers_404(self, promoted, seeded, monkeypatch):  # noqa: F811
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "app_home_orgs", "", raising=False)
        resp = await _call(promoted, _me(promoted.org_b), "/crm/home")
        assert resp.status_code == 404
        assert resp.json()["detail"]["code"] == "app_home_off"

    async def test_the_flag_for_the_other_org_answers_404(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "app_home_orgs", promoted.org_a, raising=False)
        resp = await _call(promoted, _me(promoted.org_b), "/crm/home")
        assert resp.status_code == 404
        assert (await _call(promoted, _me(promoted.org_a), "/crm/home")).status_code == 200

    async def test_a_member_without_crm_access_gets_403(self, promoted, seeded):  # noqa: F811
        p = promoted
        _set(p, p.org_b, "access", "admins")
        try:
            plain = await _call(p, _me(p.org_b), "/crm/home")
        finally:
            _set(p, p.org_b, "access", "everyone")
        assert plain.status_code == 403
        no_feature = await _call(p, _principal(ME, p.org_b), "/crm/home")
        assert no_feature.status_code == 403


class TestTheNumbers:
    async def test_the_open_total_equals_the_pipeline_report_in_two_currencies(
        self, promoted, seeded,  # noqa: F811
    ):
        body = await _home(promoted, promoted.org_b)
        report = (await _call(promoted, _me(promoted.org_b), "/crm/reports/pipeline")).json()
        opened = body["numbers"]["open"]
        assert {k: opened[k] for k in ("count", "currency", "amount", "weighted", "others")} \
            == {k: report[k] for k in ("count", "currency", "amount", "weighted", "others")}
        assert opened["currency"] == "INR"
        assert [o["currency"] for o in opened["others"]] == ["USD"]
        # Org B only: INR 1000 + 50 + 100 + 1 + 1, USD 200 + 10.
        assert opened["amount"] == 1152.0
        assert opened["others"][0]["amount"] == 210.0
        assert body["header"]["open_deals"] == opened["count"] == 7

    async def test_closing_and_won_this_month(self, promoted, seeded):  # noqa: F811
        body = await _home(promoted, promoted.org_b)
        n = body["numbers"]
        assert body["month_start"] == MONTH_START.isoformat()
        assert body["today"] == TODAY.isoformat()
        # AH-5: the Won link sends `closed_to` = today in the CRM zone.
        assert body["crm_today"] == TODAY.isoformat()
        closing = n["closing_this_month"]
        # Pump order closes at the month end. The lost deal is closed.
        assert (closing["count"], closing["currency"], closing["amount"], closing["others"]) \
            == (1, "INR", 1000.0, [])
        won = n["won_this_month"]
        assert (won["count"], won["amount"], won["closed_without_date"]) == (1, 700.0, 1)
        assert n["my_overdue_followups"] == 1

    async def test_each_list_count_equals_its_tile(self, promoted, seeded):  # noqa: F811
        p = promoted
        me = _me(p.org_b)
        body = await _home(p, p.org_b)
        n, places = body["numbers"], body["places"]

        async def total(path: str, **params: Any) -> int:
            resp = await _call(p, me, path, params)
            assert resp.status_code == 200, resp.text
            return int(resp.json()["total"])

        assert await total("/crm/deals", state="open", close_from=MONTH_START.isoformat(),
                           close_to=MONTH_END.isoformat()) == n["closing_this_month"]["count"]
        # The range of the Won link of the page: `month_start` to `crm_today`.
        assert await total("/crm/deals", state="won", closed_from=body["month_start"],
                           closed_to=body["crm_today"]) == n["won_this_month"]["count"]
        assert await total("/crm/leads") == places["leads"] == 3
        assert await total("/crm/contacts") == places["contacts"] == 4
        assert await total("/crm/organizations") == places["companies"] == 1
        assert places["pipelines_total"] == 2
        tiles = {t["id"]: t for t in places["pipelines"]}
        assert set(tiles) == {seeded["sales"], seeded["partners"]}
        for pid, tile in tiles.items():
            assert tile["scoped"] is True
            assert await total("/crm/deals", pipeline_id=pid, state="open") \
                == tile["open_count"]
            board = (await _call(p, me, "/crm/pipeline", {"pipeline_id": pid})).json()
            assert {lane["status"]["id"]: lane["count"] for lane in board["lanes"]} \
                == {s["status_id"]: s["count"] for s in tile["stages"]}
            assert "weighted" not in tile
        # Sales holds the deal with no pipeline: INR 1000 + 50 + 100, USD 10.
        sales = tiles[seeded["sales"]]
        assert (sales["open_count"], sales["currency"], sales["amount"]) == (4, "INR", 1150.0)
        assert sales["others"] == [{"currency": "USD", "amount": 10.0}]
        assert tiles[seeded["partners"]]["open_count"] == 3

    async def test_the_state_filter_refuses_a_bad_value(self, promoted, seeded):  # noqa: F811
        me = _me(promoted.org_b)
        assert (await _call(promoted, me, "/crm/deals", {"state": "maybe"})).status_code == 422
        assert (await _call(promoted, me, "/crm/leads", {"state": "open"})).status_code == 422
        assert (await _call(promoted, me, "/crm/leads",
                            {"closed_from": TODAY.isoformat()})).status_code == 422


class TestNeedsMeAndRecent:
    async def test_needs_me_holds_my_rows_only(self, promoted, seeded):  # noqa: F811
        s = seeded
        body = await _home(promoted, promoted.org_b)
        needs = body["needs_me"]
        assert [r["record_id"] for r in needs["overdue_deals"]] == [s["quiet"]]
        assert [r["record_id"] for r in needs["close_passed_deals"]] == [s["passed"]]
        assert [r["record_id"] for r in needs["due_today"]] == [s["c_today"]]
        assert [r["record_id"] for r in needs["new_leads"]] == [s["lead_new"]]
        assert needs["more"] == {"overdue_deals": False, "close_passed_deals": False,
                                 "due_today": False, "new_leads": False}
        theirs = {s["coll_quiet"], s["coll_passed"], s["lead_coll"], s["c_coll"],
                  s["lead_conv"]}
        mine = {r["record_id"] for rows in needs.values() if isinstance(rows, list)
                for r in rows}
        assert not mine & theirs

    async def test_recent_holds_the_moves_and_the_new_leads(self, promoted, seeded):  # noqa: F811
        s = seeded
        body = await _home(promoted, promoted.org_b)
        got = [(i["kind"], i["record_id"]) for i in body["recent"]["items"]]
        assert sorted(got) == sorted([
            ("won", s["won"]), ("stage_move", s["open_inr"]), ("lost", s["lost"]),
            ("lead", s["lead_new"]), ("lead", s["lead_coll"]),
        ])
        move = next(i for i in body["recent"]["items"] if i["record_id"] == s["open_inr"])
        assert (move["from"], move["to"], move["name"]) == ("Qualification", "Proposal",
                                                            "Pump order")
        assert body["recent"]["more"] is False
        assert len(body["recent"]["items"]) <= 6

    async def test_no_row_of_the_other_org_counts(self, promoted, seeded):  # noqa: F811
        body = await _home(promoted, promoted.org_b)
        assert not _all_ids(body) & _org_a_ids(seeded)
        assert body["mode"] == "native" and body["hidden"] == []


class TestMirrorMode:
    async def test_mirror_mode_marks_the_hidden_parts(self, promoted, seeded):  # noqa: F811
        p = promoted
        _set(p, p.org_b, "mode", "mirror")
        try:
            body = await _home(p, p.org_b)
        finally:
            _set(p, p.org_b, "mode", "native")
        assert body["mode"] == "mirror"
        assert body["hidden"] == ["numbers.won_this_month", "needs_me.overdue_deals",
                                  "recent.stage_moves", "recent.won_lost"]
        assert body["numbers"]["won_this_month"] is None
        assert body["needs_me"]["overdue_deals"] is None
        assert {i["kind"] for i in body["recent"]["items"]} == {"lead"}
        # The other tiles stay.
        assert body["numbers"]["closing_this_month"]["count"] == 1
        assert body["places"]["leads"] == 3


class TestTheOwnerRole:
    """Defence in depth: on a role that RLS does not hold, the org term of
    each NEW statement alone keeps org A out."""

    async def _new_reads(self, user: Any, org: str, seeded_sales: str) -> dict[str, Any]:
        from gateway.db import tenant_session
        from gateway.routes.crm import activities, home

        async with tenant_session() as db:
            since = NOW - timedelta(days=home.WINDOW_DAYS)
            # The lane totals of one tile, by the new statement alone. The
            # reused board reads keep the RLS scope of the session (rule 7).
            from gateway.routes.crm.core import pipeline_scope_sql

            lanes = sorted(
                (str(r.status_id), r.currency, int(r.count), float(r.amount))
                for r in (await db.execute(text(home._LANE_MONEY_SQL.format(
                    scope=" AND " + pipeline_scope_sql(True))),
                    {"org": org, "pipeline_id": seeded_sales})).fetchall())
            places_counts = {
                k: int((await db.execute(text(sql), {"org": org})).scalar() or 0)
                for k, sql in home._COUNT_SQL.items()
            }
            closing = await home._list_money(
                db, user, org, state="open", close_from=MONTH_START.isoformat(),
                close_to=MONTH_END.isoformat())
            won = await home._list_money(
                db, user, org, state="won", closed_from=MONTH_START.isoformat(),
                closed_to=TODAY.isoformat())
            no_date = int((await db.execute(text(home._WON_NO_DATE_SQL),
                                            {"org": org})).scalar() or 0)
            followups = await activities.my_overdue_followup_count(
                db, user, today=TODAY, tz=ZoneInfo("UTC"))
            needs = await home._needs_me(db, user, org, today=TODAY, tz=ZoneInfo("UTC"),
                                         mirror=False, since=since, member=ME)
            recent = await home._recent(db, org, since=since, mirror=False)
            pipelines = len((await db.execute(text(home._PIPELINES_SQL),
                                              {"org": org})).fetchall())
        return {
            "lanes": lanes,
            "counts": places_counts, "closing": closing.model_dump(),
            "won": won.model_dump(), "no_date": no_date, "followups": followups,
            "needs": needs.model_dump(), "recent": recent.model_dump(),
            "pipelines": pipelines,
        }

    async def test_each_new_statement_names_the_org(self, promoted, seeded):  # noqa: F811
        p = promoted
        user = _me(p.org_b)
        async with _as(p, p.org_b):
            held = await self._new_reads(user, p.org_b, seeded["sales"])
        async with _as(p, p.org_b, owner=True):
            from gateway.db import tenant_session

            async with tenant_session() as db:
                seen = int((await db.execute(text(
                    "SELECT count(DISTINCT organization_id) FROM crm_deals "
                    "WHERE lower(owner_email) = :m"), {"m": ME})).scalar_one())
            free = await self._new_reads(user, p.org_b, seeded["sales"])
        assert seen == 2, "the owner session must see both orgs, or this proves nothing"
        assert free == held
        assert held["counts"] == {"leads": 3, "contacts": 4, "companies": 1}
        assert (held["won"]["count"], held["no_date"], held["followups"]) == (1, 1, 1)
        assert held["pipelines"] == 2
        # Sales with the deal of no pipeline: 8 deals in its lanes.
        assert sum(n for _, _, n, _ in held["lanes"]) == 8


class TestTheExport:
    async def test_the_export_rows_equal_the_list(self, promoted, seeded):  # noqa: F811
        """P1 of the review: the export takes `state` and `closed_*`, so the
        file of a Home link holds the rows of the list."""
        p = promoted
        me = _me(p.org_b)
        for params in (
            {"state": "open", "close_from": MONTH_START.isoformat(),
             "close_to": MONTH_END.isoformat()},
            {"state": "won", "closed_from": MONTH_START.isoformat(),
             "closed_to": TODAY.isoformat()},
            {"state": "open", "pipeline_id": seeded["sales"]},
        ):
            listed = await _call(p, me, "/crm/deals", {**params, "page_size": 100})
            exported = await _call(p, me, "/crm/export/deals.csv", params)
            assert exported.status_code == 200, exported.text
            rows = [line for line in exported.text.splitlines() if line.strip()][1:]
            assert len(rows) == listed.json()["total"], params
            names = {r["name"] for r in listed.json()["rows"]}
            assert all(any(name in row for name in names) for row in rows)


class TestMirrorRefusals:
    async def test_a_closed_range_in_mirror_mode_is_a_422(self, promoted, seeded):  # noqa: F811
        p = promoted
        _set(p, p.org_b, "mode", "mirror")
        try:
            resp = await _call(p, _me(p.org_b), "/crm/deals",
                               {"closed_from": MONTH_START.isoformat()})
        finally:
            _set(p, p.org_b, "mode", "native")
        assert resp.status_code == 422
        assert resp.json()["detail"]["code"] == "closed_range_mirror"


#: The module that plays each slot in :func:`_overlay`.
_PLAYS = {"deal": "Commercials", "lead": "Prospects", "contact": "Persons",
          "company": "Firms"}


def _module(name: str) -> dict[str, Any]:
    return {"api_name": name, "tab": name, "label": name, "singular_label": name,
            "custom": False, "generated_type": "default", "api_supported": True,
            "visible": True, "mirrored": True, "generic": True,
            "scope": f"ZohoCRM.modules.{name.lower()}.READ", "display_field": "Name"}


def _overlay(p: Any, org: str, slots: tuple[str, ...] = ("deal",)) -> None:
    """Org *org* mirrors a module for each of *slots*, and an approved role
    says that the module plays the slot (CRM-Q20-3)."""
    import json
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = 'mirror' "
                       "WHERE organization_id = CAST(:o AS uuid)"), {"o": org})
        conn = c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app) "
            "VALUES (CAST(:o AS uuid), 'zoho', 'crm') RETURNING id"), {"o": org}).scalar()
        c.execute(text(
            "INSERT INTO crm_source_profiles (organization_id, connection_id, version, "
            "profile, profile_hash) VALUES (CAST(:o AS uuid), :c, 1, CAST(:p AS jsonb), :h)"),
            {"o": org, "c": conn,
             "p": json.dumps({"modules": [_module(_PLAYS[slot]) for slot in slots]}),
             "h": uuid.uuid4().hex})
        c.execute(text(
            "INSERT INTO crm_mapping_plans (organization_id, version, state, rules, "
            "created_by, approved_by, approved_at) VALUES (CAST(:o AS uuid), 1, "
            "'approved', CAST(:r AS jsonb), 'r8', 'r8', now())"),
            {"o": org, "r": json.dumps([
                {"kind": "role", "slot": slot, "module": _PLAYS[slot], "profile_version": 1}
                for slot in slots])})


def _no_overlay(p: Any, org: str) -> None:
    with p.admin_engine.begin() as c:
        for sql in ("DELETE FROM crm_mapping_plans WHERE organization_id = CAST(:o AS uuid)",
                    "DELETE FROM crm_source_profiles WHERE organization_id = CAST(:o AS uuid)",
                    "DELETE FROM integration_connections WHERE organization_id = "
                    "CAST(:o AS uuid) AND provider = 'zoho' AND owning_app = 'crm'",
                    "UPDATE crm_settings SET mode = 'native' "
                    "WHERE organization_id = CAST(:o AS uuid)"):
            c.execute(text(sql), {"o": org})


class TestAnOverlaidDealSlot:
    async def test_the_deal_parts_are_hidden_and_never_zero(self, promoted, seeded):  # noqa: F811
        p = promoted
        _overlay(p, p.org_b)
        try:
            body = await _home(p, p.org_b)
            refused = [await _call(p, _me(p.org_b), "/crm/aggregate",
                                   {"entity": "deals", "group_by": "owner", name: value})
                       for name, value in (("state", "open"),
                                           ("closed_from", MONTH_START.isoformat()),
                                           ("closed_to", TODAY.isoformat()))]
        finally:
            _no_overlay(p, p.org_b)
        assert body["overlays"] == {"deal": "Commercials"}
        for key in ("header.open_deals", "header.pipelines", "numbers.open",
                    "numbers.closing_this_month", "places.pipelines",
                    "places.pipelines_total", "needs_me.close_passed_deals"):
            assert key in body["hidden"], key
        assert body["header"]["open_deals"] is None
        assert body["numbers"]["open"] is None
        assert body["numbers"]["closing_this_month"] is None
        assert body["places"]["pipelines"] is None
        assert body["places"]["pipelines_total"] is None
        assert body["header"]["pipelines"] is None
        assert body["needs_me"]["close_passed_deals"] is None
        # The lead slot is not overlaid, so its count stays.
        assert body["places"]["leads"] == 3
        # Each filter is refused by the overlay, before the mirror range rule.
        for resp in refused:
            assert resp.status_code == 422, resp.text
            assert resp.json()["detail"]["code"] == "overlay_filter", resp.text

    async def test_each_overlaid_count_is_null_and_hidden(self, promoted, seeded):  # noqa: F811
        p = promoted
        _overlay(p, p.org_b, ("deal", "lead", "contact", "company"))
        try:
            body = await _home(p, p.org_b)
        finally:
            _no_overlay(p, p.org_b)
        assert body["overlays"] == _PLAYS
        places = body["places"]
        assert (places["leads"], places["contacts"], places["companies"]) == (None, None, None)
        assert body["needs_me"]["new_leads"] is None
        assert {i["kind"] for i in body["recent"]["items"]} == set()
        for key in ("places.leads", "places.contacts", "places.companies",
                    "needs_me.new_leads", "recent.leads"):
            assert key in body["hidden"], key
        # The follow-ups are activities, so they stay.
        assert body["numbers"]["my_overdue_followups"] == 1


class TestAZoneBehindUtc:
    async def test_the_overdue_count_equals_what_my_day_shows(self, promoted, seeded):  # noqa: F811
        """P3 of the review: in New York a task of today sorts before a call
        of yesterday, so My Day shows the record as due today. The count
        follows My Day."""
        from gateway.db import tenant_session
        from gateway.routes.crm import activities

        p = promoted
        ny = ZoneInfo("America/New_York")
        today = NOW.astimezone(ny).date()
        user = _principal(NYC, p.org_b, "feature:crm")
        async with _as(p, p.org_b), tenant_session() as db:
            rows = await activities.my_due_activities(db, user, today=today, tz=ny, limit=50)
            count = await activities.my_overdue_followup_count(db, user, today=today, tz=ny)
        assert [r["record_id"] for r in rows] == [seeded["c_ny"]]
        assert count == sum(1 for r in rows if not r["fresh"])
