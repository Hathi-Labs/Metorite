"""#1443 item 4, R8: "my follow-up" means the record owner (task 6198).

Spec: ``project-docs/specs/crm_conversational.md`` §6.1 item 4. The reads are
``activities.my_due_activities`` (My Day and the feed kind
``crm_followup_due``) and ``activities.my_overdue_followup_count`` (the CRM
Home), on a REAL Postgres, as the app role that RLS holds.

``crm_activities`` has no assignee column, so the owner of the record that
the row shows is the only owner. A record with no owner keeps the creator.

What this proves:

* The owner who did not create a follow-up sees it, with the flag on.
* The creator who does not own the record does not see it, with the flag on.
* With the flag off, the answer is the creator one, as on main.
* Org B reads nothing of org A, also on a session that bypasses RLS.
* A deal of another member never shows: no follow-up on it is mine, whoever
  made it.
* The overdue count equals the overdue rows of the list.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.permissions import EffectiveAccess
from acb_auth.roles import UserContext, UserRole
from gateway.db import tenant_session
from gateway.routes.crm import seed as crm_seed
from gateway.routes.crm.activities import my_due_activities, my_overdue_followup_count
from sqlalchemy import text

from tests.unit._crm_fakes import crm_switch_on
from tests.unit.test_email_keep_separate import (  # noqa: F401
    _DB_GATE,
    _as_member,
    app_engine,
    promoted,
)
from tests.unit.test_feed_measure_r8 import _as_owner

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWN = f"fo-own-{TAG}@fo.test"
CRE = f"fo-cre-{TAG}@fo.test"
OTHER = f"fo-other-{TAG}@fo.test"
UTC_ZONE = ZoneInfo("UTC")
#: A fixed day, so the run does not depend on the wall clock (test_no_new_clock_flakes).
TODAY = date(2026, 6, 15)
TODAY_START = datetime.combine(TODAY, time.min, tzinfo=UTC)
#: One call 3 days back (overdue), and one at the start of my today (fresh).
OLD = TODAY_START - timedelta(days=3)
FRESH = TODAY_START + timedelta(minutes=1)


def _member(email: str, org: str) -> UserContext:
    return UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=org,
        access=EffectiveAccess(role_granted=frozenset({"feature:crm"})))


@pytest.fixture(autouse=True)
def _switch(monkeypatch):
    crm_switch_on(monkeypatch, "*")


def _flag(monkeypatch, value: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_followup_owner_orgs", value, raising=False)


@pytest.fixture(scope="module")
def seeded(promoted):  # noqa: F811
    p = promoted
    ids: dict[str, str] = {}
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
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

        def deal(org: str, name: str, owner: str | None) -> str:
            return str(c.execute(text(
                "INSERT INTO crm_deals (organization_id, name, owner_email, status_id) "
                "VALUES (CAST(:o AS uuid), :n, :w, (SELECT id FROM crm_deal_statuses "
                "WHERE organization_id = CAST(:o AS uuid) AND is_default LIMIT 1)) "
                "RETURNING id"), {"o": org, "n": name, "w": owner}).scalar_one())

        def lead(org: str, name: str, owner: str | None) -> str:
            return str(c.execute(text(
                "INSERT INTO crm_leads (organization_id, lead_name, owner_email, status_id) "
                "VALUES (CAST(:o AS uuid), :n, :w, (SELECT id FROM crm_lead_statuses "
                "WHERE organization_id = CAST(:o AS uuid) AND is_default)) "
                "RETURNING id"),
                {"o": org, "n": name, "w": owner}).scalar_one())

        def contact(org: str, name: str, owner: str | None) -> str:
            return str(c.execute(text(
                "INSERT INTO crm_contacts (organization_id, first_name, last_name, "
                "owner_email) VALUES (CAST(:o AS uuid), :n, 'X', :w) RETURNING id"),
                {"o": org, "n": name, "w": owner}).scalar_one())

        def act(org: str, by: str, due: datetime, **target: str) -> None:
            c.execute(text(
                "INSERT INTO crm_activities (organization_id, type, subject, due_at, "
                "created_by, deal_id, lead_id, contact_id) VALUES (CAST(:o AS uuid), "
                "'call', 'ring', :due, :by, CAST(:deal AS uuid), CAST(:lead AS uuid), "
                "CAST(:contact AS uuid))"),
                {"o": org, "due": due, "by": by, "deal": target.get("deal"),
                 "lead": target.get("lead"), "contact": target.get("contact")})

        b = p.org_b
        # I own it, CRE made the follow-up. Overdue.
        ids["d_own"] = deal(b, "own-deal", OWN)
        act(b, CRE, OLD, deal=ids["d_own"])
        # CRE owns it and made it. Overdue.
        ids["d_cre"] = deal(b, "cre-deal", CRE)
        act(b, CRE, OLD, deal=ids["d_cre"])
        # A deal of OTHER (private to that member). OWN made one, CRE made one.
        ids["d_other"] = deal(b, "other-deal", OTHER)
        act(b, OWN, OLD, deal=ids["d_other"])
        act(b, CRE, OLD, deal=ids["d_other"])
        # A lead with no owner keeps the creator. Fresh.
        ids["l_free"] = lead(b, "free-lead", None)
        act(b, OWN, FRESH, lead=ids["l_free"])
        # A contact that OWN owns, made by OTHER. Fresh.
        ids["c_own"] = contact(b, "own-contact", OWN)
        act(b, OTHER, FRESH, contact=ids["c_own"])
        # Org A: a deal that OWN owns, with a follow-up of OWN.
        ids["a_deal"] = deal(p.org_a, "a-deal", OWN)
        act(p.org_a, OWN, OLD, deal=ids["a_deal"])
        act(p.org_a, CRE, OLD, deal=ids["a_deal"])
    return ids


async def _read(p, who: str, org: str | None = None):
    org = org or p.org_b
    user = _member(who, org)
    async with _as_member(p, org), tenant_session() as db:
        rows = await my_due_activities(db, user, today=TODAY, tz=UTC_ZONE, limit=50)
        count = await my_overdue_followup_count(db, user, today=TODAY, tz=UTC_ZONE)
    return {r["record_id"] for r in rows}, count, rows


class TestTheOwnerMeaning:
    async def test_the_owner_who_did_not_create_it_sees_it(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "*")
        got, _, _ = await _read(promoted, OWN)
        assert seeded["d_own"] in got
        assert seeded["c_own"] in got

    async def test_the_creator_who_does_not_own_it_does_not(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "*")
        got, _, _ = await _read(promoted, CRE)
        assert seeded["d_own"] not in got
        assert seeded["d_other"] not in got
        assert seeded["d_cre"] in got

    async def test_a_record_with_no_owner_keeps_the_creator(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "*")
        assert seeded["l_free"] in (await _read(promoted, OWN))[0]
        assert seeded["l_free"] not in (await _read(promoted, CRE))[0]

    async def test_the_deal_of_another_member_never_shows(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "*")
        for who in (OWN, CRE):
            assert seeded["d_other"] not in (await _read(promoted, who))[0]
        assert seeded["d_other"] in (await _read(promoted, OTHER))[0]

    async def test_a_list_of_orgs_without_this_one_keeps_the_creator(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, str(uuid.uuid4()))
        got, _, _ = await _read(promoted, CRE)
        assert seeded["d_own"] in got


class TestTheFlagOff:
    async def test_it_is_the_creator_answer_of_main(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "")
        cre, cre_n, _ = await _read(promoted, CRE)
        own, own_n, _ = await _read(promoted, OWN)
        assert cre == {seeded["d_own"], seeded["d_cre"], seeded["d_other"]}
        assert own == {seeded["d_other"], seeded["l_free"]}
        assert (cre_n, own_n) == (3, 1)


class TestTheCount:
    @pytest.mark.parametrize("flag", ["*", ""])
    async def test_the_overdue_count_matches_the_list(
        self, promoted, seeded, monkeypatch, flag,  # noqa: F811
    ):
        _flag(monkeypatch, flag)
        for who in (OWN, CRE, OTHER):
            _, count, rows = await _read(promoted, who)
            assert count == sum(1 for r in rows if not r["fresh"]), who

    async def test_the_counts_with_the_flag_on(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "*")
        assert [(await _read(promoted, w))[1] for w in (OWN, CRE, OTHER)] == [1, 1, 1]


class TestOrgIsolation:
    @pytest.mark.parametrize("flag", ["*", ""])
    async def test_org_b_reads_nothing_of_org_a(
        self, promoted, seeded, monkeypatch, flag,  # noqa: F811
    ):
        _flag(monkeypatch, flag)
        for who in (OWN, CRE):
            assert seeded["a_deal"] not in (await _read(promoted, who))[0]
        assert seeded["a_deal"] in (await _read(promoted, OWN, promoted.org_a))[0]

    async def test_the_org_predicate_holds_without_rls(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "*")
        p = promoted
        async with _as_owner(p, p.org_b), tenant_session() as db:
            orgs = (await db.execute(text(
                "SELECT count(DISTINCT organization_id) FROM crm_activities "
                "WHERE created_by IN (:a, :b)"), {"a": OWN, "b": CRE})).scalar_one()
            rows = await my_due_activities(
                db, _member(OWN, p.org_b), today=TODAY, tz=UTC_ZONE, limit=50)
        assert orgs == 2, "the owner session must see both orgs, or this proves nothing"
        assert seeded["a_deal"] not in {r["record_id"] for r in rows}
