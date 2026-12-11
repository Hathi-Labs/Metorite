"""R8 — our staff take one public form off the forms host (task 5900).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10 "WF-4 build notes",
"The takedown". Code: ``gateway/routes/operator.py`` and ``forms.take_down`` of
``gateway/routes/crm/forms.py``. No migration.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal, through the real operator door, the real public door and the
real bell read, with two orgs:

1. The link of the form, its frame and a post get the flat 404 of the host, so
   no word of the bad page stays up. Another form of the same org, and each form
   of the next org, stays up.
2. Nothing opens the form again: no publish, no new link.
3. The Change history says who and why, the CRM admins of THAT org read it in
   their bell, and a member who is no admin does not.
4. The org comes from the path. A form of another org is a 404.
5. A repeat changes nothing.

Without the database every test here SKIPS, and the run reads green.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from gateway.routes.crm import forms as crm_forms

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import _admin, _call, _code, _exec, _q, _rep
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — a fixture
    _app_dsn,
    _door,
    _form,
    _submit,
    ns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

WHY = "It copies the sign-in page of a bank"
#: The person at the operator console. The company must never read it.
STAFF = "op.person@hathilabs.test"


@pytest.fixture
def staff(ns, monkeypatch):  # noqa: F811 — a fixture
    monkeypatch.setenv("GATEWAY_OPERATOR_TOKEN", "op-token")
    yield ns
    _exec(ns, "DELETE FROM crm_change_log WHERE actor_email = 'operator'")


async def _op(p: Any, path: str, body: Any) -> Any:
    """One call of the operator door, as the operator console sends it."""
    import httpx
    from acb_common.db import clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes.operator import router

    app = FastAPI()
    app.include_router(router)
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://gw.test",
                                         headers={"X-Operator-Token": "op-token"}) as client:
                if body is None:
                    return await client.get(f"/internal/operator{path}")
                return await client.post(f"/internal/operator{path}", json=body)
    finally:
        release_tenant(scope)


def _slug(p: Any, org: str) -> str:
    return str(_q(p, "SELECT slug FROM organization WHERE id = CAST(:o AS uuid)", o=org)[0].slug)


async def _close(p: Any, org: str, form: dict[str, Any], why: str = WHY) -> Any:
    return await _op(p, f"/organizations/{_slug(p, org)}/forms/{form['id']}/close",
                     {"reason": why, "staff": STAFF})


async def _notices(p: Any, user: Any) -> list[dict[str, Any]]:
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm import forms

    bound = bind_tenant(user.organization_id)
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            return await forms.my_taken_down(user, limit=10)
    finally:
        release_tenant(bound)


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_operator_form_takedown_r8.py" in r8_lists.must_run()


@_DB_GATE
class TestTheTakedown:

    async def test_a_link_names_its_company(self, staff) -> None:
        form = await _form(staff, staff.org_a, name="Launch")
        res = await _op(staff, "/forms/find", {"link": f"https://forms.metorite.com/f/{form['token']}?tag=x"})
        assert res.status_code == 200, res.text
        got = res.json()
        assert (got["slug"], got["form_id"], got["form"], got["status"]) == (
            _slug(staff, staff.org_a), form["id"], "Launch", "live")
        assert form["token"] not in res.text
        assert (await _op(staff, "/forms/find", {"link": "B" * 43})).status_code == 404

    async def test_no_word_of_the_page_stays_up(self, staff) -> None:
        """The closed page of a form shows its headline, so the door goes too.
        Mutation: close the form only -> the headline is there -> red."""
        bad = await _form(staff, staff.org_a, name="Bad", design={"headline": "Call your bank now"})
        good = await _form(staff, staff.org_a, name="Good")
        theirs = await _form(staff, staff.org_b, name="Theirs")
        assert "Call your bank now" in (await _door(staff, "GET", f"/f/{bad['token']}")).text
        res = await _close(staff, staff.org_a, bad)
        assert (res.status_code, res.json()["already_closed"]) == (200, False), res.text
        for query in ("", "?embed=1"):
            page = await _door(staff, "GET", f"/f/{bad['token']}{query}")
            assert page.status_code == 404 and "Call your bank now" not in page.text
            assert "This page is not available" in page.text
        post = await _submit(staff, bad, {"first_name": "Asha", "email": "asha@shop.test"})
        assert post.status_code == 404
        assert (await _op(staff, "/forms/find", {"link": bad["token"]})).status_code == 404
        for form in (good, theirs):
            assert (await _door(staff, "GET", f"/f/{form['token']}")).status_code == 200

    async def test_nothing_opens_it_again(self, staff) -> None:
        form = await _form(staff, staff.org_a)
        await _close(staff, staff.org_a, form)
        admin, path = _admin(staff.org_a), f"/forms/{form['id']}"
        got = (await _call(staff, admin, "GET", path)).json()
        assert (got["status"], got["token"]) == ("closed", None)
        for act in ("publish", "pause", "rotate-token"):
            res = await _call(staff, admin, "POST", f"{path}/{act}")
            assert res.status_code == 409, (act, res.text)
        assert (await _door(staff, "GET", f"/f/{form['token']}")).status_code == 404
        assert (await _call(staff, admin, "DELETE", path)).status_code == 204

    async def test_the_company_reads_who_and_why(self, staff, monkeypatch) -> None:
        form = await _form(staff, staff.org_a, name="Launch")
        await _close(staff, staff.org_a, form)
        [row] = _q(staff, "SELECT CAST(organization_id AS text) AS org, actor_email, via, summary, "
                          "before, after, reversible FROM crm_change_log WHERE entity_id = :f "
                          "AND actor_email = 'operator'", f=form["id"])
        assert (row.org, row.via, row.reversible) == (str(staff.org_a), "system", False)
        assert "Metorite closed the form" in row.summary and WHY in row.summary
        assert row.before == {"status": "live"}
        # For us, the row names the person.
        assert row.after == {"status": "closed", "taken_down": WHY, "staff": STAFF}
        assert STAFF not in row.summary
        [notice] = await _notices(staff, _admin(staff.org_a))
        assert (notice["form_id"], notice["name"], notice["reason"]) == (form["id"], "Launch", WHY)
        assert await _notices(staff, _rep(staff.org_a)) == []
        assert await _notices(staff, _admin(staff.org_b)) == []
        # The company reads "Metorite", and never the person.
        admin = _admin(staff.org_a)
        res = await _call(staff, admin, "GET", f"/change-history?area=form&entity={form['id']}")
        assert res.status_code == 200 and STAFF not in res.text and "hathilabs" not in res.text
        [seen] = [r for r in res.json()["rows"] if r["via"] == "system"]
        assert (seen["actor_email"], seen["actor_name"], seen["approved_by"]) == ("Metorite",) * 3
        assert seen["after"] == {"status": "closed", "taken_down": WHY}
        for other in (f"/forms/{form['id']}", "/forms"):
            assert STAFF not in (await _call(staff, admin, "GET", other)).text
        # A form that the member deletes later still says why.
        await _call(staff, _admin(staff.org_a), "DELETE", f"/forms/{form['id']}")
        assert [n["reason"] for n in await _notices(staff, _admin(staff.org_a))] == [WHY]
        # A row of the history never changes, so the window moves and not the row.
        monkeypatch.setattr(crm_forms, "TAKEN_NOTICE_DAYS", 0)
        assert await _notices(staff, _admin(staff.org_a)) == []

    async def test_the_bell_shows_it_in_each_state_of_the_company(self, staff, monkeypatch) -> None:
        """Also with the forms flag off, where the source has nothing else."""
        from acb_common import get_settings
        from acb_common.db import bind_tenant, release_tenant
        from gateway.routes.shell import needs

        form = await _form(staff, staff.org_a, name="Launch")
        await _close(staff, staff.org_a, form)

        async def bell(user: Any) -> Any:
            bound = bind_tenant(user.organization_id)
            try:
                async with tenant_engine_scope(_app_dsn(staff)):
                    return await needs._crm_forms(user)
            finally:
                release_tenant(bound)

        for flag in ("*", "", str(staff.org_b)):
            monkeypatch.setattr(get_settings(), "crm_forms_orgs", flag, raising=False)
            got = await bell(_admin(staff.org_a))
            [item] = [i for i in got.rows if i["id"].startswith("crm_forms:taken:")]
            assert item["title"] == "Metorite closed a web form"
            assert item["detail"] == f"Launch: {WHY}" and form["id"] in item["href"]
        monkeypatch.setattr(get_settings(), "crm_forms_orgs", "", raising=False)
        for other in (_rep(staff.org_a), _admin(staff.org_b)):
            with pytest.raises(needs.SourceAbsent):
                await bell(other)

    async def test_the_state_before_and_after(self, staff) -> None:
        form = await _form(staff, staff.org_a, name="Launch")
        path = f"/organizations/{_slug(staff, staff.org_a)}/forms/{form['id']}"
        res = await _op(staff, path, None)
        assert (res.status_code, res.json()["up"], res.json()["form"]) == (200, True, "Launch")
        await _close(staff, staff.org_a, form)
        res = await _op(staff, path, None)
        assert (res.json()["up"], res.json()["status"]) == (False, "closed")
        theirs = f"/organizations/{_slug(staff, staff.org_b)}/forms/{form['id']}"
        assert (await _op(staff, theirs, None)).status_code == 404

    async def test_the_org_is_the_one_of_the_path(self, staff) -> None:
        """Mutation: read the form with no tenant -> a form of org A goes down
        under the name of org B -> red."""
        form = await _form(staff, staff.org_a)
        assert (await _close(staff, staff.org_b, form)).status_code == 404
        assert (await _door(staff, "GET", f"/f/{form['token']}")).status_code == 200

    async def test_a_repeat_changes_nothing(self, staff) -> None:
        form = await _form(staff, staff.org_a)
        await _close(staff, staff.org_a, form)
        read = ("SELECT version, updated_at FROM crm_forms WHERE id = CAST(:f AS uuid)")
        before = _q(staff, read, f=form["id"])
        res = await _close(staff, staff.org_a, form, "another reason")
        assert (res.status_code, res.json()["already_closed"]) == (200, True)
        assert _q(staff, read, f=form["id"]) == before
        assert len(_q(staff, "SELECT 1 FROM crm_change_log WHERE actor_email = 'operator'")) == 1

    async def test_a_form_that_the_company_closed_goes_down_too(self, staff) -> None:
        """Its page still shows the headline, until the door goes."""
        form = await _form(staff, staff.org_a, design={"headline": "Call your bank now"})
        admin = _admin(staff.org_a)
        assert (await _call(staff, admin, "POST", f"/forms/{form['id']}/close")).status_code == 200
        assert "Call your bank now" in (await _door(staff, "GET", f"/f/{form['token']}")).text
        res = await _close(staff, staff.org_a, form)
        assert (res.status_code, res.json()["already_closed"]) == (200, False)
        assert (await _door(staff, "GET", f"/f/{form['token']}")).status_code == 404
        assert _code(await _call(staff, admin, "POST", f"/forms/{form['id']}/publish")) == "form_closed"
