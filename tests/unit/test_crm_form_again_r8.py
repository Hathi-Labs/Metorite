"""R8 — a CRM admin runs a failed form answer again (CRM-FORMS UX-1b2, task 5568).

Spec: ``project-docs/specs/crm_conversational.md`` "UX-1b2". Code:
``gateway/routes/crm/form_again.py`` and ``public_form.retry_one``.

What this proves against a REAL Postgres, as the role with no BYPASSRLS, through
the real routes and the real worker:

1. With ``JOB_QUEUE`` off, a failed answer runs again and makes one lead. The
   list shows the new outcome. The event goes out once, after the commit.
2. A rep gets 403, a dark org 404, a Mirror org 409, another org 404, another
   form 404 and a deleted form 404. Not one of them writes.
3. Two presses at one time make one lead: the second gets 409. A press on an
   answer that a job still tries is 409. A job that comes late writes nothing.
4. An answer of three days runs again and queues no thank-you mail. A new one
   queues one mail.
5. A write that fails again leaves ``failed``, and nothing else.
6. ``failed=1`` gives the failed answers only, and ``can_retry`` follows the
   member and the flag.
7. The bell row of a failed answer names its group and opens the Results tab,
   with the flag on only.

Without the database every test here SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_form_bell_r8 import _needs, _rows
from tests.unit.test_crm_forms_r8 import _admin, _call, _exec, _rep, _set_mode
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _form,
    events,
    ns,
)
from tests.unit.test_crm_public_form_retry_r8 import (  # noqa: F401 — fixtures
    _break,
    _failed_post,
    _jobs,
    _mend,
    _n,
    _pin_t0,
    _run,
    _subs,
    rq,
)
from tests.unit.test_crm_thank_you_queue import _mail_form, mail  # noqa: F401 — a fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


@pytest.fixture
def again(ns, monkeypatch):  # noqa: F811 — a fixture
    """The form suite with ``CRM_FORM_RETRY_ORGS`` on and ``JOB_QUEUE`` OFF."""
    monkeypatch.setattr(get_settings(), "job_queue", False, raising=False)
    monkeypatch.setattr(get_settings(), "crm_form_retry_orgs", "*", raising=False)
    return ns


def _path(form: dict[str, Any], sub: Any) -> str:
    return f"/forms/{form['id']}/submissions/{sub.id}/retry"


async def _failed(p: Any, org: str, form: dict[str, Any] | None = None) -> tuple[dict[str, Any], Any]:
    """One answer that failed, on a CRM that works again."""
    form = form or await _form(p, org)
    _break(p, org)
    await _failed_post(p, form)
    _mend(p, org)
    return form, _subs(p, form["id"])[-1]


def _age(p: Any, sub: Any, hours: int) -> None:
    _exec(p, "UPDATE crm_form_submissions SET created_at = now() - make_interval(hours => :h) "
             "WHERE id = CAST(:s AS uuid)", s=str(sub.id), h=hours)


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_form_again_r8.py" in r8_lists.must_run()


class TestTheTry:

    async def test_with_the_queue_off_it_makes_one_lead_and_one_event(self, again, events) -> None:  # noqa: F811
        a = again.org_a
        form, sub = await _failed(again, a)
        assert (sub.outcome, _jobs(again, a), _n(again, "crm_leads", a)) == ("failed", [], 0)
        events.clear()
        res = await _call(again, _admin(a), "POST", _path(form, sub))
        assert res.status_code == 200, res.text
        body = res.json()
        assert (body["id"], body["outcome"], body["record"]["kind"]) == (str(sub.id), "created", "lead")
        (now,) = _subs(again, form["id"])
        assert (now.outcome, str(now.record_id)) == ("created", body["record"]["id"])
        assert _n(again, "crm_leads", a) == 1 and _n(again, "crm_activities", a) == 1
        assert _jobs(again, a) == [], "no job"
        assert [(e[2]["outcome"], e[2]["record_id"], e[3]) for e in events] == [
            ("created", body["record"]["id"], a)]
        assert events[0][4] == (1, ["created"]), "after the commit"
        # A second press finds an answer that worked.
        res = await _call(again, _admin(a), "POST", _path(form, sub))
        assert (res.status_code, res.json()["detail"]["code"]) == (409, "not_failed")
        assert _n(again, "crm_leads", a) == 1 and len(events) == 1

    async def test_two_presses_at_one_time_make_one_lead(self, again) -> None:
        a = again.org_a
        form, sub = await _failed(again, a)
        got = await _both(again, a, _path(form, sub))
        assert sorted(got) == [200, 409]
        assert _n(again, "crm_leads", a) == 1 and _n(again, "crm_activities", a) == 1

    async def test_a_write_that_fails_again_stays_failed(self, again) -> None:
        a = again.org_a
        form = await _form(again, a)
        _break(again, a)
        await _failed_post(again, form)
        (sub,) = _subs(again, form["id"])
        res = await _call(again, _admin(a), "POST", _path(form, sub))
        assert (res.status_code, res.json()) == (
            200, {"id": str(sub.id), "outcome": "failed", "record": None})
        assert [s.outcome for s in _subs(again, form["id"])] == ["failed"]
        assert _n(again, "crm_leads", a) == 0
        _mend(again, a)
        res = await _call(again, _admin(a), "POST", _path(form, sub))
        assert res.json()["outcome"] == "created"

    async def test_an_old_answer_runs_with_no_mail_and_no_event(self, again, mail, events) -> None:  # noqa: F811
        a = again.org_a
        form, sub = await _failed(again, a, await _mail_form(mail, a))
        _age(again, sub, 72)
        events.clear()
        res = await _call(again, _admin(a), "POST", _path(form, sub))
        assert res.json()["outcome"] == "created", "no age limit for a person"
        assert _n(again, "crm_form_mails", a) == 0 and events == []

    async def test_a_new_answer_queues_one_mail(self, again, mail) -> None:  # noqa: F811
        a = again.org_a
        form, sub = await _failed(again, a, await _mail_form(mail, a))
        _age(again, sub, 23)
        res = await _call(again, _admin(a), "POST", _path(form, sub))
        assert res.json()["outcome"] == "created"
        assert _n(again, "crm_form_mails", a) == 1

    async def test_a_press_moves_no_count_and_a_paused_form_still_takes_it(self, again) -> None:
        a = again.org_a
        form, sub = await _failed(again, a)
        _exec(again, "UPDATE crm_forms SET status = 'paused' WHERE id = CAST(:f AS uuid)", f=form["id"])
        res = await _call(again, _admin(a), "POST", _path(form, sub))
        assert res.json()["outcome"] == "created"
        assert len(_subs(again, form["id"])) == 1


async def _both(p: Any, org: str, path: str) -> list[int]:
    """Two requests at one time, on one engine."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app
    from tests.unit._tenant_ladder import tenant_engine_scope
    from tests.unit.test_crm_forms_r8 import _app_dsn

    user = _admin(org)

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://crm.test") as client:
                out = await asyncio.gather(*(client.post(f"/crm{path}") for _ in range(2)))
                return [r.status_code for r in out]
    finally:
        release_tenant(scope)


class TestTheJob:

    async def test_an_answer_that_a_job_tries_is_refused(self, rq, monkeypatch) -> None:  # noqa: F811
        a = rq.org_a
        monkeypatch.setattr(get_settings(), "crm_form_retry_orgs", "*", raising=False)
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)
        (sub,) = _subs(rq, form["id"])
        assert sub.outcome == "retrying"
        res = await _call(rq, _admin(a), "POST", _path(form, sub))
        assert (res.status_code, res.json()["detail"]["code"]) == (409, "not_failed")
        assert _n(rq, "crm_leads", a) == 0
        assert await _run(rq, a, 1) == "done"
        assert _n(rq, "crm_leads", a) == 1

    async def test_a_stuck_answer_runs_and_the_late_job_writes_nothing(self, rq, monkeypatch) -> None:  # noqa: F811
        a = rq.org_a
        monkeypatch.setattr(get_settings(), "crm_form_retry_orgs", "*", raising=False)
        form = await _form(rq, a)
        _break(rq, a)
        await _failed_post(rq, form)
        _mend(rq, a)
        (sub,) = _subs(rq, form["id"])
        _age(rq, sub, 2)
        res = await _call(rq, _admin(a), "POST", _path(form, sub))
        assert res.json()["outcome"] == "created"
        assert await _run(rq, a, 1) == "done"
        assert _n(rq, "crm_leads", a) == 1
        assert [s.outcome for s in _subs(rq, form["id"])] == ["created"]


class TestTheGates:

    async def test_who_may_not(self, again, monkeypatch) -> None:
        a, b = again.org_a, again.org_b
        form, sub = await _failed(again, a)
        other = await _form(again, a, name="Other")
        path = _path(form, sub)
        res = await _call(again, _rep(a), "POST", path)
        assert (res.status_code, res.json()["detail"]["code"]) == (403, "not_crm_admin")
        assert (await _call(again, _admin(b), "POST", path)).status_code == 404, "another org"
        b_form = await _form(again, b)
        assert (await _call(again, _admin(b), "POST", _path(b_form, sub))).status_code == 404, \
            "the form of B with the answer of A"
        assert (await _call(again, _admin(a), "POST", _path(other, sub))).status_code == 404
        bad = f"/forms/{form['id']}/submissions/nope/retry"
        assert (await _call(again, _admin(a), "POST", bad)).status_code == 404
        _set_mode(again, a, "mirror")
        res = await _call(again, _admin(a), "POST", path)
        assert (res.status_code, res.json()["detail"]["code"]) == (409, "mirror_mode_create")
        _set_mode(again, a, "native")
        monkeypatch.setattr(get_settings(), "crm_form_retry_orgs", b, raising=False)
        assert (await _call(again, _admin(a), "POST", path)).status_code == 404, "a dark org"
        monkeypatch.setattr(get_settings(), "crm_form_retry_orgs", "*", raising=False)
        _exec(again, "UPDATE crm_forms SET deleted_at = now(), status = 'closed' "
                     "WHERE id = CAST(:f AS uuid)", f=form["id"])
        assert (await _call(again, _admin(a), "POST", path)).status_code == 404, "a deleted form"
        assert [s.outcome for s in _subs(again, form["id"])] == ["failed"]
        assert _n(again, "crm_leads", a) == 0 and _n(again, "crm_leads", b) == 0

    async def test_the_list_gives_the_failed_answers_and_who_may(self, again, monkeypatch) -> None:
        from tests.unit.test_crm_public_form_r8 import _submit

        a = again.org_a
        form, sub = await _failed(again, a)
        ok = await _submit(again, form, {"first_name": "Ok", "email": "ok@again.test"})
        assert ok.status_code == 200
        path = f"/forms/{form['id']}/submissions?detail=1"
        every = (await _call(again, _admin(a), "GET", path)).json()
        assert len(every["items"]) == 2 and every["can_retry"] is True
        only = (await _call(again, _rep(a), "GET", path + "&failed=1")).json()
        assert [i["id"] for i in only["items"]] == [str(sub.id)]
        assert only["can_retry"] is False and only["counts"]["total"] == 2
        # A young `retrying` row is no failed answer. A stuck one is.
        _exec(again, "UPDATE crm_form_submissions SET outcome = 'retrying' "
                     "WHERE id = CAST(:s AS uuid)", s=str(sub.id))
        assert (await _call(again, _admin(a), "GET", path + "&failed=1")).json()["items"] == []
        _age(again, sub, 2)
        assert len((await _call(again, _admin(a), "GET", path + "&failed=1")).json()["items"]) == 1
        monkeypatch.setattr(get_settings(), "crm_form_retry_orgs", "", raising=False)
        dark = (await _call(again, _admin(a), "GET", path + "&failed=1")).json()
        assert "can_retry" not in dark and len(dark["items"]) == 2, "failed=1 is ignored"


class TestTheBell:

    async def test_the_row_names_its_group_and_opens_the_failed_answers(self, again, monkeypatch) -> None:
        a = again.org_a
        form, _sub = await _failed(again, a)
        _exec(again, "UPDATE crm_forms SET daily_cap = 1 WHERE id = CAST(:f AS uuid)", f=form["id"])
        rows = {r["id"].split(":")[1]: r for r in _rows(await _needs(again, _admin(a)))}
        assert set(rows) == {"failed", "full"}
        assert rows["failed"]["group"] == "form_failed"
        assert rows["failed"]["href"] == (
            f"/crm?tab=forms&form={form['id']}&ftab=results&answers=failed")
        assert rows["full"]["group"] == "form_full"
        assert rows["full"]["href"] == f"/crm?tab=forms&form={form['id']}"
        monkeypatch.setattr(get_settings(), "crm_form_retry_orgs", "", raising=False)
        dark = {r["id"].split(":")[1]: r for r in _rows(await _needs(again, _admin(a)))}
        assert all("group" not in r for r in dark.values())
        assert dark["failed"]["href"] == f"/crm?tab=forms&form={form['id']}"
