"""R8 — which lead first (CRX rung 10c, task 6190). Spec ``crm_complete.md`` 10c.

What this proves against a REAL Postgres, through the real ``/crm`` router, as the
NON-privileged role of the phase-4 rehearsal, with two organizations:

- the facts that SQL reads (a form answer, an open mail thread of the viewer, a next
  step, the source and the age) give the points of a hand count;
- ``?sort=best_first`` puts the best lead first, a lead with no score goes last, and
  the page and the total are the ones of the filters;
- the mail fact is of the VIEWER: a mail in the mailbox of another member counts for
  no one else;
- the points of one org never reach another org, and a member cannot save them;
- with the flag off, ``best_first`` is a 422, a lead row has no ``lead_points``, and
  ``GET /crm/mode`` has no ``lead_points``.
"""

# ruff: noqa: F811
from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_forms_r8 import _call, _principal
from tests.unit.test_crm_funnel_v2_r8 import statements, w  # noqa: F401 — a fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_TAG = "points.test"


def _admin(org: str) -> Any:
    return _principal(f"boss.{org[:8]}@{_TAG}", org, "feature:crm", "admin:access:manage")


def _member(org: str, name: str = "ana") -> Any:
    return _principal(f"{name}@{_TAG}", org, "feature:crm")


def _lead(w: Any, name: str, *, email: str | None = None, source: str = "manual",
          days: float = 400, org: str | None = None) -> str:
    org = org or w.a
    return str(w.one(
        "INSERT INTO crm_leads (organization_id, lead_name, email, source, status_id, created_at) "
        "VALUES (CAST(:o AS uuid), :n, :e, :s, CAST(:st AS uuid), now() - make_interval(secs => :d)) "
        "RETURNING id", o=org, n=name, e=email, s=source,
        st=w.one("SELECT id FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid) ORDER BY position LIMIT 1", o=org), d=days * 86400))


def _step(w: Any, lead: str) -> None:
    w.one("INSERT INTO crm_activities (organization_id, type, subject, due_at, lead_id, created_by) "
          "VALUES (CAST(:o AS uuid), 'task', 'Call back', now() + interval '2 days', "
          "CAST(:l AS uuid), 'x@points.test')", o=w.a, l=lead)


def _answer(w: Any, lead: str) -> None:
    form = w.one(
        "INSERT INTO crm_forms (organization_id, name, owner_rule, thank_you, created_by) "
        "VALUES (CAST(:o AS uuid), 'Quote', "
        "'{\"kind\":\"member\",\"email\":\"a@b.test\"}'::jsonb, "
        "'{\"kind\":\"message\",\"text\":\"T\"}'::jsonb, 'a@b.test') RETURNING id", o=w.a)
    w.one("INSERT INTO crm_form_submissions (organization_id, form_id, outcome, answers, "
          "record_kind, record_id) VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'created', "
          "CAST(:a AS jsonb), 'lead', CAST(:l AS uuid))",
          o=w.a, f=str(form), a=json.dumps({"need": "A quote please"}), l=lead)


def _mail(w: Any, owner: str, sender: str, key: str) -> None:
    account = w.one(
        "INSERT INTO email_accounts (organization_id, user_id, provider, email_address, "
        "credentials_encrypted) VALUES (CAST(:o AS uuid), :u, 'imap', :e, 'x') RETURNING id",
        o=w.a, u=owner, e=owner)
    w.one("INSERT INTO email_messages (organization_id, account_id, provider_message_id, folder, "
          "subject, from_address, to_addresses, received_at) VALUES (CAST(:o AS uuid), "
          "CAST(:a AS uuid), :pm, 'inbox', 'Quote', CAST(:f AS jsonb), '[]'::jsonb, "
          "now() - interval '1 day')",
          o=w.a, a=str(account), pm=key, f=json.dumps({"email": sender, "name": "Pat"}))


@pytest.fixture
async def p(w, monkeypatch):
    """Two Native CRMs with the points on, open to each CRM member."""
    monkeypatch.setattr(get_settings(), "crm_lead_points_orgs", "*", raising=False)
    for org in (w.a, w.b):
        w.one("UPDATE crm_settings SET access = 'everyone' "
              "WHERE organization_id = CAST(:o AS uuid)", o=org)
    yield w
    for org in (w.a, w.b):
        for table in ("email_messages", "email_accounts", "crm_form_submissions", "crm_forms",
                      "crm_activities", "crm_leads"):
            w.one(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)", o=org)
        w.one("DELETE FROM org_settings WHERE key = 'crm_lead_points' "
              "AND organization_id = CAST(:o AS uuid)", o=org)


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_lead_points_r8.py" in r8_lists.must_run()


async def _list(w: Any, user: Any, query: str = "sort=best_first") -> dict[str, Any]:
    res = await _call(w.p, user, "GET", f"/leads?{query}")
    assert res.status_code == 200, res.text
    return res.json()


async def test_the_best_lead_is_first_and_a_lead_with_no_fact_is_last(p) -> None:
    form = _lead(p, "Form", source="form", days=1)
    _answer(p, form)
    mail = _lead(p, "Mail", email="pat@buyer.test", days=40)
    _mail(p, f"ana@{_TAG}", "pat@buyer.test", "m-1")
    step = _lead(p, "Step", days=10)
    _step(p, step)
    young = _lead(p, "Young", days=5)
    _lead(p, "Old", days=400)
    ana = _member(p.a)
    body = await _list(p, ana)
    names = [r["lead_name"] for r in body["rows"]]
    assert names == ["Form", "Mail", "Step", "Young", "Old"]
    assert body["total"] == 5
    points = {r["lead_name"]: r["lead_points"] for r in body["rows"]}
    # The hand count, with the default points.
    assert points["Form"]["total"] == 15 + 15 + 20 == sum(x["points"] for x in points["Form"]["parts"])
    assert points["Mail"]["total"] == 25 and points["Mail"]["reason"] == "Open mail thread"
    assert points["Step"]["total"] == 10 + 5
    assert points["Young"]["total"] == 10
    assert points["Old"] is None
    assert form and mail and young
    # The reverse order puts the least first, and still no score last.
    low = await _list(p, ana, "sort=best_first&dir=asc")
    assert [r["lead_name"] for r in low["rows"]] == ["Young", "Step", "Mail", "Form", "Old"]


async def test_the_page_and_the_total_are_the_ones_of_the_filters(p) -> None:
    for n in range(7):
        _lead(p, f"L{n}", source="form", days=1 + n * 0.01)
    _lead(p, "Gone", source="form", days=1, org=p.b)
    ana = _member(p.a)
    one = await _list(p, ana, "sort=best_first&page_size=3&page=1")
    two = await _list(p, ana, "sort=best_first&page_size=3&page=3")
    assert one["total"] == two["total"] == 7
    assert len(one["rows"]) == 3 and len(two["rows"]) == 1
    seen = {r["id"] for r in one["rows"]} | {r["id"] for r in two["rows"]}
    assert len(seen) == 4
    # The same filters narrow it as they narrow the plain list.
    found = await _list(p, ana, "sort=best_first&q=L3")
    assert [r["lead_name"] for r in found["rows"]] == ["L3"]


async def test_one_lead_gives_one_score_each_time(p) -> None:
    lead = _lead(p, "Same", source="form", days=3)
    ana = _member(p.a)
    first = (await _list(p, ana))["rows"][0]["lead_points"]
    for _ in range(3):
        assert (await _list(p, ana))["rows"][0]["lead_points"] == first
    assert lead


async def test_the_mail_fact_is_of_the_viewer_only(p) -> None:
    _lead(p, "Pat", email="pat@buyer.test", days=400)
    _mail(p, f"bob@{_TAG}", "pat@buyer.test", "m-2")
    ana = await _list(p, _member(p.a, "ana"))
    bob = await _list(p, _member(p.a, "bob"))
    assert ana["rows"][0]["lead_points"] is None
    assert bob["rows"][0]["lead_points"]["total"] == 25


async def test_a_mail_that_is_closed_or_old_counts_for_nothing(p) -> None:
    _lead(p, "Pat", email="pat@buyer.test", days=400)
    _mail(p, f"ana@{_TAG}", "pat@buyer.test", "m-3")
    p.one("UPDATE email_messages SET thread_id = 't1' WHERE organization_id = CAST(:o AS uuid)", o=p.a)
    p.one("INSERT INTO email_thread_status (organization_id, account_id, thread_id, status) "
          "SELECT organization_id, account_id, 't1', 'DONE' FROM email_messages "
          "WHERE thread_id = 't1'")
    got = await _list(p, _member(p.a))
    assert got["rows"][0]["lead_points"] is None
    p.one("DELETE FROM email_thread_status WHERE thread_id = 't1'")
    p.one("UPDATE email_messages SET received_at = now() - interval '30 days' "
          "WHERE organization_id = CAST(:o AS uuid)", o=p.a)
    got = await _list(p, _member(p.a))
    assert got["rows"][0]["lead_points"] is None


async def test_the_admin_points_change_the_order_and_stay_in_their_org(p) -> None:
    step = _lead(p, "Step", days=400)
    _step(p, step)
    form = _lead(p, "Form", source="form", days=400)
    _answer(p, form)
    ana = _member(p.a)
    # Default: a form answer (15) and the source (15) beat a next step (10).
    assert (await _list(p, ana))["rows"][0]["lead_name"] == "Form"
    assert (await _call(p.p, ana, "PUT", "/lead-points", {"points": {"next_step": 50}})).status_code == 403
    res = await _call(p.p, _admin(p.a), "PUT", "/lead-points", {"points": {"next_step": 50}})
    assert res.status_code == 200, res.text
    assert res.json()["points"]["next_step"] == 50
    assert (await _list(p, ana))["rows"][0]["lead_name"] == "Step"
    assert (await _call(p.p, ana, "GET", "/lead-points")).json()["points"]["next_step"] == 50
    # Another org still has the defaults.
    other = await _call(p.p, _member(p.b), "GET", "/lead-points")
    assert other.json()["points"]["next_step"] == 10
    bad = await _call(p.p, _admin(p.a), "PUT", "/lead-points", {"points": {"nope": 3}})
    assert bad.status_code == 422


async def test_a_lead_of_another_org_is_never_ranked(p) -> None:
    _lead(p, "Mine", source="form", days=1)
    _lead(p, "Theirs", source="form", days=1, org=p.b)
    got = await _list(p, _member(p.a))
    assert [r["lead_name"] for r in got["rows"]] == ["Mine"] and got["total"] == 1


async def test_with_the_flag_off_the_list_is_the_one_of_before(p, monkeypatch) -> None:
    _lead(p, "Form", source="form", days=1)
    monkeypatch.setattr(get_settings(), "crm_lead_points_orgs", "", raising=False)
    ana = _member(p.a)
    res = await _call(p.p, ana, "GET", "/leads?sort=best_first")
    assert res.status_code == 422 and "best_first" in res.json()["detail"]
    plain = (await _call(p.p, ana, "GET", "/leads")).json()
    assert all("lead_points" not in row for row in plain["rows"])
    assert (await _call(p.p, ana, "GET", "/lead-points")).status_code == 404
    assert (await _call(p.p, _admin(p.a), "PUT", "/lead-points", {"points": {}})).status_code == 404
    mode = (await _call(p.p, ana, "GET", "/mode")).json()
    assert "lead_points" not in mode


async def test_with_the_flag_on_the_mode_says_so(p) -> None:
    mode = (await _call(p.p, _member(p.a), "GET", "/mode")).json()
    assert mode.get("lead_points") is True
