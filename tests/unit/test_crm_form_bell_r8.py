"""R8 — the form bell: the needs source ``crm_forms`` (CRM-FORMS S8, task 4941).

Spec: ``project-docs/specs/crm_conversational.md`` "S8 build notes" and the
S8 amendment of ``navigation_shell.md`` §7.2. Code:
``gateway/routes/crm/activities.py`` ``my_form_records`` (the one read) and
``gateway/routes/shell/needs.py`` ``_crm_forms`` (the provider). No migration.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real door routes,
the real ``/crm`` router and the real ``GET /shell/needs`` function:

1. A post to a live form gives its task owner one ``form_record`` row that
   opens the lead. Another member of the org gets none.
2. A second post that links to the same person makes a second open task, and
   the record still gives ONE row. Completing one task through the real
   route keeps the row. Completing the last one removes it at the next read.
3. A member of company B sees nothing of company A. A form task in company B
   under the address of the member of company A never reaches company A.
4. A failed submission makes no record and no task. The task owner gets no
   row, and a CRM admin of the org gets one row for the form (UX-1c, task
   5558). A form that is full today gives an admin one row for that day. A
   ``retrying`` row older than 1 hour counts as failed, in the bell and in
   the submissions list, and a newer one does not (UX-1b, task 5557).
5. More open form records than the cap: the count is a floor, and
   ``crm_forms`` is in ``capped``.
6. With the forms flag off, the source reads ``absent`` and gives no row.

The hermetic half is ``TestTheFormBell`` in ``tests/unit/test_shell_needs.py``.
It holds the gates that send no SQL. Without the database every test here
SKIPS, and the run reads green. A skip is not a pass.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import (
    _admin,
    _admin_email,
    _app_dsn,
    _call,
    _exec,
    _q,
    _rep,
    _rep_email,
)
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _form,
    _grant,
    _set_status,
    _submit,
    ns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)


async def _needs(p: Any, user: Any) -> dict[str, Any]:
    """The real ``GET /shell/needs`` function as *user*, with the tenant bound
    from the user, as the auth dependency binds it."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from gateway.routes.shell import needs as shell

    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            bind_tenant(user.organization_id)
            return await shell.shell_needs(limit=shell.DEFAULT_LIMIT, user=user)
    finally:
        release_tenant(scope)


def _rows(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [i for i in answer["items"] if i["kind"] == "form_record"]


def _tasks(p: Any, lead_id: str) -> list[Any]:
    return _q(p, "SELECT id, completed_at FROM crm_activities WHERE lead_id = CAST(:l AS uuid) "
                 "AND type = 'task' ORDER BY created_at, id", l=lead_id)


def _lead(p: Any, org: str, email: str) -> Any:
    return _q(p, "SELECT id, lead_name FROM crm_leads WHERE organization_id = CAST(:o AS uuid) "
                 "AND email = :e", o=org, e=email)[0]


async def _complete(p: Any, org: str, activity_id: str) -> None:
    res = await _call(p, _rep(org), "PATCH", f"/activities/{activity_id}",
                      {"completed_at": "2026-12-05T10:00:00+00:00"})
    assert res.status_code == 200, res.text


def _seed_form_task(p: Any, org: str, *, owner: str, name: str) -> str:
    """One lead with one open form task of *owner*, written as the superuser,
    as ``form_lead.add_activity`` writes it. Returns the lead id."""
    lead = str(uuid.uuid4())
    status = _q(p, "SELECT id FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid) "
                   "AND is_default", o=org)[0].id
    _exec(p, "INSERT INTO crm_leads (id, organization_id, lead_name, first_name, status_id, "
             "source, owner_email) VALUES (CAST(:i AS uuid), CAST(:o AS uuid), :n, :n, "
             "CAST(:s AS uuid), 'form', :w)", i=lead, o=org, n=name, s=str(status), w=owner)
    _exec(p, "INSERT INTO crm_activities (organization_id, type, subject, body, lead_id, "
             "created_by, meta, due_at) VALUES (CAST(:o AS uuid), 'task', :t, 'x', "
             "CAST(:l AS uuid), :w, CAST(:m AS jsonb), now())",
          o=org, t=f"New lead from a form: {name}", l=lead, w=owner,
          m='{"source": "form", "form_id": "f-seed"}')
    return lead


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_form_bell_r8.py" in r8_lists.must_run()


# ── 1 and 2. One row for the owner, and it clears ──────────────────────────


@_DB_GATE
class TestTheFormBell:

    async def test_a_post_gives_its_task_owner_one_row_and_another_member_none(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        res = await _submit(ns, form, {"first_name": "Asha", "email": "asha@shop.test",
                                       "message": "Call me"})
        assert res.status_code == 200, res.text
        lead = _lead(ns, a, "asha@shop.test")

        mine = await _needs(ns, _rep(a))
        assert mine["sources"]["crm_forms"] == "ok"
        rows = _rows(mine)
        assert [r["id"] for r in rows] == [f"crm_forms:lead:{lead.id}"]
        row = rows[0]
        assert row["app"] == "crm"
        assert row["href"] == f"/crm?tab=leads&lead={lead.id}"
        assert row["detail"] == "Asha"
        assert row["title"] and row["act"] is None
        assert mine["totals"]["crm_forms"] == 1 and "crm_forms" not in mine["capped"]

        other = await _needs(ns, _admin(a))
        assert other["sources"]["crm_forms"] == "ok"
        assert _rows(other) == [], "only the task owner gets the row"

    async def test_two_open_tasks_give_one_row_and_the_last_completion_clears_it(
        self, ns,  # noqa: F811
    ) -> None:
        a = ns.org_a
        form = await _form(ns, a)
        assert (await _submit(ns, form, {"first_name": "Ravi", "email": "ravi@shop.test"})
                ).status_code == 200
        assert (await _submit(ns, form, {"first_name": "Ravi", "email": "RAVI@shop.test",
                                         "message": "Second post"})).status_code == 200
        lead = _lead(ns, a, "ravi@shop.test")
        tasks = _tasks(ns, str(lead.id))
        assert len(tasks) == 2, "the link made a second open task"

        assert [r["id"] for r in _rows(await _needs(ns, _rep(a)))] == [
            f"crm_forms:lead:{lead.id}"]

        await _complete(ns, a, str(tasks[0].id))
        assert len(_rows(await _needs(ns, _rep(a)))) == 1, "one task is still open"

        await _complete(ns, a, str(tasks[1].id))
        answer = await _needs(ns, _rep(a))
        assert answer["sources"]["crm_forms"] == "ok"
        assert _rows(answer) == [], "the row leaves at the next read"

    # ── 3. The other organization ───────────────────────────────────────────

    async def test_company_b_sees_nothing_of_company_a(self, ns) -> None:  # noqa: F811
        a, b = ns.org_a, ns.org_b
        form = await _form(ns, a)
        assert (await _submit(ns, form, {"first_name": "Mia", "email": "mia@shop.test"})
                ).status_code == 200
        answer = await _needs(ns, _rep(b))
        assert answer["sources"]["crm_forms"] == "ok"
        assert _rows(answer) == []

    async def test_a_task_of_company_b_under_my_address_never_reaches_company_a(
        self, ns,  # noqa: F811
    ) -> None:
        a, b = ns.org_a, ns.org_b
        seeded_b = _seed_form_task(ns, b, owner=_rep_email(a), name="Beta")
        assert _q(ns, "SELECT count(*) AS n FROM crm_activities WHERE lead_id = CAST(:l AS uuid)",
                  l=seeded_b)[0].n == 1, "non-vacuity: the row of company B is real"
        seeded_a = _seed_form_task(ns, a, owner=_rep_email(a), name="Alpha")
        rows = _rows(await _needs(ns, _rep(a)))
        assert [r["id"] for r in rows] == [f"crm_forms:lead:{seeded_a}"]

    # ── 4. A failed submission ──────────────────────────────────────────────

    async def test_a_failed_submission_gives_the_admin_of_its_org_one_row(self, ns) -> None:  # noqa: F811
        a, b = ns.org_a, ns.org_b
        form = await _form(ns, a)
        _exec(ns, "DELETE FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid)", o=a)
        res = await _submit(ns, form, {"first_name": "Lu", "email": "lu@shop.test"})
        assert res.status_code == 200
        outcomes = [r.outcome for r in _q(
            ns, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
            f=form["id"])]
        assert outcomes == ["failed"]
        answer = await _needs(ns, _rep(a))
        assert answer["sources"]["crm_forms"] == "ok"
        assert _rows(answer) == [], "a member who cannot change the form gets no row"

        (row,) = _rows(await _needs(ns, _admin(a)))
        assert row["id"] == f"crm_forms:failed:{form['id']}"
        assert (row["title"], row["detail"]) == ("A form answer did not reach the CRM",
                                                 "Contact us")
        assert row["href"] == f"/crm?tab=forms&form={form['id']}"
        assert "lu@shop.test" not in str(row) and "Lu" not in str(row), "no visitor text"
        assert _rows(await _needs(ns, _admin(b))) == [], "company B sees nothing of A"

        await _submit(ns, form, {"first_name": "Mo", "email": "mo@shop.test"})
        (row,) = _rows(await _needs(ns, _admin(a)))
        assert row["title"] == "2 form answers did not reach the CRM"

        _exec(ns, "UPDATE crm_form_submissions SET created_at = now() - interval '8 days' "
                  "WHERE form_id = CAST(:f AS uuid)", f=form["id"])
        assert _rows(await _needs(ns, _admin(a))) == [], "the row ages out"

    async def test_a_stuck_retrying_row_reads_as_failed_and_a_new_one_does_not(
            self, ns, monkeypatch) -> None:  # noqa: F811
        """UX-1b: a ``retrying`` row older than 1 hour gives the failed bell row
        and lists as ``failed``. A newer one gives neither."""
        from gateway.routes.crm import public_form

        a = ns.org_a
        monkeypatch.setattr(get_settings(), "job_queue", True, raising=False)
        form = await _form(ns, a)
        _exec(ns, "DELETE FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid)", o=a)
        try:
            res = await _submit(ns, form, {"first_name": "Lu", "email": "lu@shop.test"})
            assert res.status_code == 200
        finally:
            _exec(ns, "DELETE FROM jobs WHERE organization_id = CAST(:o AS uuid)", o=a)

        async def listed() -> list[str]:
            got = await _call(ns, _admin(a), "GET", f"/forms/{form['id']}/submissions")
            assert got.status_code == 200, got.text
            return [i["outcome"] for i in got.json()["items"]]

        assert [r.outcome for r in _q(ns, "SELECT outcome FROM crm_form_submissions "
                                          "WHERE form_id = CAST(:f AS uuid)", f=form["id"])] == [
            "retrying"]
        assert _rows(await _needs(ns, _admin(a))) == [], "a new retrying row is no failure"
        assert await listed() == ["retrying"]

        age = public_form.RETRY_STUCK + timedelta(minutes=1)
        _exec(ns, "UPDATE crm_form_submissions SET created_at = now() - make_interval(secs => :s) "
                  "WHERE form_id = CAST(:f AS uuid)", s=age.total_seconds(), f=form["id"])
        (row,) = _rows(await _needs(ns, _admin(a)))
        assert row["id"] == f"crm_forms:failed:{form['id']}"
        assert await listed() == ["failed"]

    async def test_a_full_form_gives_the_admin_one_row_for_the_day(self, ns) -> None:  # noqa: F811
        a, b = ns.org_a, ns.org_b
        form = await _form(ns, a, daily_cap=2, name="Stall")
        for n in (1, 2):
            res = await _submit(ns, form, {"first_name": f"P{n}", "email": f"p{n}@shop.test"})
            assert res.status_code == 200, res.text
        res = await _submit(ns, form, {"first_name": "P3", "email": "p3@shop.test"})
        assert (res.status_code, res.json()["error"]) == (429, "form_full")

        day = _q(ns, "SELECT (date_trunc('day', now() AT TIME ZONE 'UTC'))::date AS d")[0].d

        def full(answer: dict[str, Any]) -> list[dict[str, Any]]:
            return [r for r in _rows(answer) if r["id"].startswith("crm_forms:full:")]

        (row,) = full(await _needs(ns, _admin(a)))
        assert row["id"] == f"crm_forms:full:{form['id']}:{day}"
        assert (row["title"], row["detail"]) == ("A form is full for today", "Stall")
        assert full(await _needs(ns, _rep(a))) == []
        assert _rows(await _needs(ns, _admin(b))) == []

        # Yesterday's posts do not count for today.
        _exec(ns, "UPDATE crm_form_submissions SET created_at = now() - interval '1 day' "
                  "WHERE form_id = CAST(:f AS uuid)", f=form["id"])
        assert full(await _needs(ns, _admin(a))) == []

    async def test_a_cap_reached_only_yesterday_is_not_full_today(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a, daily_cap=2)
        for n in (1, 2):
            res = await _submit(ns, form, {"first_name": f"Y{n}", "email": f"y{n}@shop.test"})
            assert res.status_code == 200, res.text
        _exec(ns, "UPDATE crm_form_submissions SET created_at = now() - interval '1 day' "
                  "WHERE form_id = CAST(:f AS uuid)", f=form["id"])
        _exec(ns, "UPDATE crm_form_submissions SET outcome = 'failed', record_kind = NULL, "
                  "record_id = NULL WHERE id = (SELECT id FROM crm_form_submissions "
                  "WHERE form_id = CAST(:f AS uuid) ORDER BY created_at, id LIMIT 1)", f=form["id"])
        res = await _submit(ns, form, {"first_name": "T1", "email": "t1@shop.test"})
        assert res.status_code == 200, res.text
        ids = [r["id"] for r in _rows(await _needs(ns, _admin(a)))
               if r["id"].startswith(("crm_forms:failed:", "crm_forms:full:"))]
        assert ids == [f"crm_forms:failed:{form['id']}"]

    async def test_a_form_past_its_close_time_is_never_full(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a, daily_cap=1)
        res = await _submit(ns, form, {"first_name": "C1", "email": "c1@shop.test"})
        assert res.status_code == 200, res.text

        async def full() -> list[str]:
            return [r["id"] for r in _rows(await _needs(ns, _admin(a)))
                    if r["id"].startswith("crm_forms:full:")]

        assert len(await full()) == 1, "non-vacuity: the form is full while it is open"
        _exec(ns, "UPDATE crm_forms SET closes_at = now() - interval '1 minute' "
                  "WHERE id = CAST(:f AS uuid)", f=form["id"])
        assert await full() == []

    async def test_a_failed_notice_read_keeps_the_record_rows(self, ns, monkeypatch) -> None:  # noqa: F811
        from gateway.routes.crm import forms as crm_forms

        a = ns.org_a
        lead = _seed_form_task(ns, a, owner=_admin_email(a), name="Kept")
        monkeypatch.setattr(crm_forms, "_NOTICES_SQL",
                            "SELECT no_such_column FROM crm_forms WHERE organization_id = "
                            "CAST(:org AS uuid) AND :days > 0 LIMIT :limit")
        answer = await _needs(ns, _admin(a))
        assert answer["sources"]["crm_forms"] == "ok"
        assert [r["id"] for r in _rows(answer)] == [f"crm_forms:lead:{lead}"]

    async def test_a_task_of_the_fallback_owner_reaches_the_fallback_owner(self, ns) -> None:  # noqa: F811
        a = ns.org_a
        form = await _form(ns, a)
        _grant(ns, a, _admin_email(a))
        _set_status(ns, a, _rep_email(a), "suspended")
        res = await _submit(ns, form, {"first_name": "Fay", "email": "fay@shop.test"})
        assert res.status_code == 200, res.text
        lead = _lead(ns, a, "fay@shop.test")
        assert [r["id"] for r in _rows(await _needs(ns, _admin(a)))] == [
            f"crm_forms:lead:{lead.id}"]

    # ── 5. The cap ──────────────────────────────────────────────────────────

    async def test_more_records_than_the_cap_make_a_floor(self, ns) -> None:  # noqa: F811
        from gateway.routes.shell import needs as shell

        a = ns.org_a
        for n in range(shell.PER_APP + 2):
            _seed_form_task(ns, a, owner=_rep_email(a), name=f"Lead {n:02d}")
        answer = await _needs(ns, _rep(a))
        assert answer["sources"]["crm_forms"] == "ok"
        assert answer["totals"]["crm_forms"] == shell.PER_APP
        assert "crm_forms" in answer["capped"]
        assert len(_rows(answer)) == shell.PER_APP

    # ── 6. The flag ─────────────────────────────────────────────────────────

    async def test_with_the_forms_flag_off_the_source_is_absent(self, ns, monkeypatch) -> None:  # noqa: F811
        a = ns.org_a
        _seed_form_task(ns, a, owner=_rep_email(a), name="Dark")
        monkeypatch.setattr(get_settings(), "crm_forms_orgs", "", raising=False)
        answer = await _needs(ns, _rep(a))
        assert answer["sources"]["crm_forms"] == "absent"
        assert _rows(answer) == [] and "crm_forms" not in answer["totals"]
