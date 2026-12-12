"""R8 — where a lead and a deal came from (CRX rung 2a, task 6055).

Spec: ``project-docs/specs/crm_complete.md`` §5, "2a. First and latest touch on
the lead". Code: ``gateway/routes/crm/touch.py`` and its callers
``form_lead.py``, ``form_deal.py``, ``pipeline.py`` and ``records.py``. The
migration is found by CONTENT.

What this proves against a REAL Postgres, as the role with no BYPASSRLS,
through the real ``/crm`` router and the real form door, with two orgs. The
flag is on for org A, and off for org B:

1. A form post of a new person makes a lead with both touches, and with the
   tag as its lead source. A source that the visitor gave stays.
2. The first touch is write-once. A later post of the same person moves
   ``latest_touch`` and no other column of the lead. The same answers again
   within 10 minutes write nothing. A late retry never moves it back.
3. A form that makes a deal writes its touch on the deal, and it changes no lead.
4. A conversion copies the source and the first touch, with and without a form.
5. The read of one record says it in plain words. No list does.
6. A utm value, a page and a referrer are bound in length, and stay data.
7. The delete of a lead clears the copy on its deal.
8. With the flag off, each write and each read is that of before.
9. An old gateway, which names none of the columns, still inserts and updates.
10. The migration rewrites no row, and a second run changes nothing.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import _app_dsn, _call, _exec, _q, _rep, _rep_email
from tests.unit.test_crm_public_form_deal import ASHA as DEAL_ASHA
from tests.unit.test_crm_public_form_deal import _form as _deal_form
from tests.unit.test_crm_public_form_deal import deal_ns  # noqa: F401 — a fixture
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _fields,
    _form,
    _submit,
    ns,
)
from tests.unit.test_crm_public_form_retry_r8 import (  # noqa: F401 — fixtures
    _break,
    _failed_post,
    _mend,
    _pin_t0,
    _run,
    rq,
)
from tests.unit.test_crm_touch import NEW_COLUMNS, migration
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

ADA = {"first_name": "Ada", "email": "ada@touch.test", "phone": "+91 90000 11111"}
ADS = {"page_url": "https://shop.test/printers/pro?utm_source=google-ads&gclid=x#top",
       "referrer": "https://www.google.com/search?q=ada@touch.test",
       "utm": {"utm_source": "google-ads", "utm_campaign": "spring"}}
NEWS = {"page_url": "https://shop.test/news", "referrer": "", "utm": {"utm_source": "newsletter"}}


def _flag(monkeypatch: pytest.MonkeyPatch, orgs: str) -> None:
    monkeypatch.setattr(get_settings(), "crm_touch_orgs", orgs, raising=False)


@pytest.fixture
def tn(deal_ns, monkeypatch):  # noqa: F811 — a fixture
    """The form suite of two orgs. The touch is on for org A and off for org B."""
    for org in (deal_ns.org_a, deal_ns.org_b):
        _exec(deal_ns, "INSERT INTO crm_lead_statuses (organization_id, name, type, position, "
                       "is_default) VALUES (CAST(:o AS uuid), 'Qualified', 'won', 3, false) "
                       "ON CONFLICT DO NOTHING", o=org)
    _flag(monkeypatch, str(deal_ns.org_a))
    yield deal_ns
    for org in (deal_ns.org_a, deal_ns.org_b):
        for table in ("crm_status_changes", "crm_change_log"):
            _exec(deal_ns, f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)", o=org)


# ── Helpers ─────────────────────────────────────────────────────────────────


def _rows(p: Any, table: str, org: str) -> list[Any]:
    return _q(p, f"SELECT * FROM {table} WHERE organization_id = CAST(:o AS uuid) "
                 "ORDER BY created_at, id", o=org)


def _one(p: Any, table: str, org: str) -> Any:
    (row,) = _rows(p, table, org)
    return row


async def _ok(p: Any, org: str, method: str, path: str, body: Any = None, code: int = 200) -> Any:
    res = await _call(p, _rep(org), method, path, body)
    assert res.status_code == code, res.text
    return res.json()


async def _post(p: Any, form: dict[str, Any], fields: dict[str, Any], context: Any = None,
                **over: Any) -> None:
    res = await _submit(p, form, dict(fields), context=ADS if context is None else context, **over)
    assert res.status_code == 200, res.text


def _outcomes(p: Any, form: dict[str, Any]) -> list[str]:
    return [r.outcome for r in _q(
        p, "SELECT outcome FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid) "
           "ORDER BY created_at, id", f=form["id"])]


def _bare(touch: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in touch.items() if k != "at"}


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_touch_r8.py" in r8_lists.must_run()


# ── 1 and 2. The lead ───────────────────────────────────────────────────────


@_DB_GATE
class TestTheLead:

    async def test_a_post_writes_both_touches_and_the_source(self, tn) -> None:
        p, a = tn, tn.org_a
        form = await _form(p, a)
        start = datetime.now(UTC) - timedelta(seconds=5)
        await _post(p, form, ADA)
        lead = _one(p, "crm_leads", a)
        assert lead.first_touch == lead.latest_touch
        assert _bare(lead.first_touch) == {
            "form_id": form["id"], "tag": "stall",
            "utm": {"utm_source": "google-ads", "utm_campaign": "spring"},
            "page": "https://shop.test/printers/pro",
            "referrer": "https://www.google.com/search"}
        assert start < datetime.fromisoformat(lead.first_touch["at"]) <= datetime.now(UTC)
        assert (lead.lead_source, lead.source) == ("stall", "form")
        got = await _ok(p, a, "GET", f"/leads/{lead.id}")
        assert got["touch"] == {
            "came_from": "Contact us form, stall, google-ads, campaign spring, /printers/pro",
            "came_at": lead.first_touch["at"]}

    async def test_a_source_that_the_visitor_gave_stays(self, tn) -> None:
        """Mutation: fill the source always -> red."""
        p, a = tn, tn.org_a
        form = await _form(p, a, fields=_fields(
            {"key": "how", "label": "How", "type": "text",
             "maps_to": {"target_id": "lead", "field_key": "lead_source"}}))
        await _post(p, form, {**ADA, "how": "A friend"})
        lead = _one(p, "crm_leads", a)
        assert (lead.lead_source, lead.first_touch["tag"]) == ("A friend", "stall")

    async def test_a_post_with_no_tag_and_no_context_fills_no_source(self, tn) -> None:
        p, a = tn, tn.org_a
        form = await _form(p, a)
        await _post(p, form, ADA, {}, tag="not-a-tag-of-the-form")
        lead = _one(p, "crm_leads", a)
        assert lead.lead_source is None
        assert _bare(lead.first_touch) == {"form_id": form["id"]}

    async def test_a_later_post_moves_the_latest_touch_and_nothing_else(self, tn) -> None:
        """Mutation: write `first_touch` in `move_latest`, or drop the call -> red."""
        p, a = tn, tn.org_a
        form = await _form(p, a, source_tags=["stall", "fair"])
        await _post(p, form, ADA)
        before = _one(p, "crm_leads", a)
        await _post(p, form, {**ADA, "message": "One more thing"}, NEWS, tag="fair")
        after = _one(p, "crm_leads", a)
        assert _outcomes(p, form) == ["created", "linked"]
        assert after.first_touch == before.first_touch
        assert _bare(after.latest_touch) == {
            "form_id": form["id"], "tag": "fair", "utm": {"utm_source": "newsletter"},
            "page": "https://shop.test/news"}
        moved = {k for k in before._mapping if before._mapping[k] != after._mapping[k]}
        assert moved == {"latest_touch", "last_activity_at"}
        got = await _ok(p, a, "GET", f"/leads/{after.id}")
        assert got["touch"]["came_from"].startswith("Contact us form, stall, google-ads")
        assert got["touch"]["latest"] == "Contact us form, fair, newsletter, /news"
        assert got["touch"]["latest_at"] == after.latest_touch["at"]

    async def test_the_same_answers_again_are_one_submission(self, tn) -> None:
        p, a = tn, tn.org_a
        form = await _form(p, a)
        await _post(p, form, ADA)
        before = _one(p, "crm_leads", a)
        await _post(p, form, ADA, NEWS)
        assert _outcomes(p, form) == ["created", "duplicate"]
        assert _one(p, "crm_leads", a) == before

    async def test_a_lead_that_no_form_made_keeps_an_empty_first_touch(self, tn) -> None:
        """No one knows how it came, so the card does not say it."""
        p, a = tn, tn.org_a
        made = await _ok(p, a, "POST", "/leads", {**ADA, "lead_source": "Fair"}, 201)
        await _post(p, await _form(p, a), {**ADA, "message": "Hello"})
        lead = _one(p, "crm_leads", a)
        assert (str(lead.id), lead.first_touch, lead.lead_source) == (made["id"], None, "Fair")
        got = (await _ok(p, a, "GET", f"/leads/{lead.id}"))["touch"]
        assert sorted(got) == ["latest", "latest_at"]

    async def test_a_contact_that_matches_takes_no_touch(self, tn) -> None:
        p, a = tn, tn.org_a
        await _ok(p, a, "POST", "/contacts", ADA, 201)
        form = await _form(p, a)
        await _post(p, form, ADA)
        assert (_outcomes(p, form), _rows(p, "crm_leads", a)) == (["linked"], [])

    async def test_a_move_that_fails_makes_no_second_lead(self, tn, monkeypatch) -> None:
        """Mutation: take the `try` out of `move_latest` -> a minimal lead, red."""
        from gateway.routes.crm import touch
        from sqlalchemy import text

        async def broken(db: Any, *_a: Any, **_k: Any) -> None:
            await db.execute(text("SELECT 1 / 0"))

        p, a = tn, tn.org_a
        form = await _form(p, a)
        await _post(p, form, ADA)
        monkeypatch.setattr(touch, "update_row", broken)
        await _post(p, form, {**ADA, "message": "Again"}, NEWS)
        assert _outcomes(p, form) == ["created", "linked"]
        lead = _one(p, "crm_leads", a)
        assert lead.latest_touch == lead.first_touch

    async def test_a_minimal_lead_keeps_its_touch(self, tn, monkeypatch) -> None:
        from gateway.routes.crm import form_lead
        from sqlalchemy import text

        real, calls = form_lead._first_task, []

        async def broken(ctx: Any, *args: Any, **kw: Any) -> None:
            calls.append(1)
            if len(calls) == 1:
                await ctx.db.execute(text("SELECT 1 / 0"))
            await real(ctx, *args, **kw)

        monkeypatch.setattr(form_lead, "_first_task", broken)
        p, a = tn, tn.org_a
        form = await _form(p, a)
        await _post(p, form, ADA)
        lead = _one(p, "crm_leads", a)
        assert _outcomes(p, form) == ["needs_fix"]
        assert (lead.first_touch["tag"], lead.lead_source) == ("stall", "stall")

    async def test_a_retry_keeps_the_context_and_the_time_of_its_post(self, tn, rq) -> None:  # noqa: F811
        p, a = tn, tn.org_a
        form = await _form(p, a)
        _break(p, a)
        await _failed_post(p, form, dict(ADA), context=ADS)
        _mend(p, a)
        _exec(p, "UPDATE crm_form_submissions SET created_at = now() - interval '5 minutes' "
                 "WHERE form_id = CAST(:f AS uuid)", f=form["id"])
        await _run(p, a, 1)
        lead = _one(p, "crm_leads", a)
        (sub,) = _q(p, "SELECT created_at FROM crm_form_submissions WHERE "
                       "form_id = CAST(:f AS uuid)", f=form["id"])
        assert lead.first_touch["utm"]["utm_source"] == "google-ads"
        assert lead.first_touch["page"] == "https://shop.test/printers/pro"
        assert datetime.fromisoformat(lead.first_touch["at"]) == sub.created_at

    async def test_an_older_touch_never_replaces_a_newer_one(self, tn) -> None:
        """A retry can run after a later post. Mutation: drop the time test -> red."""
        from gateway.routes.crm import touch

        p, a = tn, tn.org_a
        await _post(p, await _form(p, a), ADA)
        lead = _one(p, "crm_leads", a)
        at = datetime.fromisoformat(lead.latest_touch["at"])
        token = bind_tenant(a)
        try:
            for shift, tag in ((-60, "old"), (60, "new")):
                async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
                    await touch.move_latest(db, str(lead.id), {
                        "tag": tag, "at": (at + timedelta(seconds=shift)).isoformat()})
                held = _one(p, "crm_leads", a).latest_touch["tag"]
                assert held == ("stall" if tag == "old" else "new")
        finally:
            release_tenant(token)

    async def test_the_member_cannot_write_a_touch(self, tn) -> None:
        p, a = tn, tn.org_a
        form = await _form(p, a)
        await _post(p, form, ADA)
        before = _one(p, "crm_leads", a)
        bad = {"first_touch": {"tag": "x"}, "latest_touch": None, "touch": {"came_from": "x"}}
        await _ok(p, a, "PATCH", f"/leads/{before.id}", {**bad, "industry": "Tools"})
        made = await _ok(p, a, "POST", "/leads", {"first_name": "Bo", **bad}, 201)
        for lead in _rows(p, "crm_leads", a):
            assert lead.first_touch == (None if str(lead.id) == made["id"] else before.first_touch)


# ── 3 and 4. The deal ───────────────────────────────────────────────────────


@_DB_GATE
class TestTheDeal:

    async def test_a_deal_form_keeps_its_touch_and_changes_no_lead(self, tn) -> None:
        p, a = tn, tn.org_a
        await _ok(p, a, "POST", "/leads", {"first_name": "Asha", "email": DEAL_ASHA["email"]}, 201)
        form = await _deal_form(p, a)
        await _post(p, form, DEAL_ASHA)
        deal = _one(p, "crm_deals", a)
        assert (deal.lead_source, deal.source, deal.lead_id) == ("stall", "form", None)
        assert deal.first_touch["page"] == "https://shop.test/printers/pro"
        assert _one(p, "crm_leads", a).latest_touch is None
        got = await _ok(p, a, "GET", f"/deals/{deal.id}")
        assert got["touch"]["came_from"] == (
            "Request a demo form, stall, google-ads, campaign spring, /printers/pro")

    async def test_a_conversion_copies_the_source_and_the_first_touch(self, tn) -> None:
        """Mutation: copy the latest touch, or drop one key -> red."""
        p, a = tn, tn.org_a
        form = await _form(p, a, source_tags=["stall", "fair"])
        await _post(p, form, ADA)
        await _post(p, form, {**ADA, "message": "More"}, NEWS, tag="fair")
        lead = _one(p, "crm_leads", a)
        made = await _ok(p, a, "POST", f"/leads/{lead.id}/convert", {})
        deal = _one(p, "crm_deals", a)
        assert (deal.first_touch, deal.lead_source) == (lead.first_touch, "stall")
        assert "touch" not in made["deal"]
        told = [(await _ok(p, a, "GET", path))["touch"]["came_from"]
                for path in (f"/deals/{deal.id}", f"/leads/{lead.id}")]
        assert told[0] == told[1] and told[0].startswith("Contact us form, stall")

    async def test_a_lead_with_a_source_only_gives_the_deal_that_source(self, tn) -> None:
        p, a = tn, tn.org_a
        lead = await _ok(p, a, "POST", "/leads", {**ADA, "lead_source": "Trade fair"}, 201)
        await _ok(p, a, "POST", f"/leads/{lead['id']}/convert", {})
        deal = _one(p, "crm_deals", a)
        assert (deal.lead_source, deal.first_touch) == ("Trade fair", None)
        got = await _ok(p, a, "GET", f"/deals/{deal.id}")
        assert got["touch"] == {"came_from": "Trade fair", "came_at": None}
        assert "touch" not in await _ok(p, a, "GET", f"/leads/{lead['id']}")

    async def test_a_lead_with_neither_gives_neither(self, tn) -> None:
        p, a = tn, tn.org_a
        lead = await _ok(p, a, "POST", "/leads", ADA, 201)
        await _ok(p, a, "POST", f"/leads/{lead['id']}/convert", {})
        deal = _one(p, "crm_deals", a)
        assert (deal.lead_source, deal.first_touch) == (None, None)
        assert "touch" not in await _ok(p, a, "GET", f"/deals/{deal.id}")

    async def test_the_delete_of_the_lead_clears_the_copy_of_its_deals_only(self, tn) -> None:
        """The delete of a person (DPDP). Mutation: drop `clear_copies` -> red."""
        p, a = tn, tn.org_a
        form = await _form(p, a)
        await _post(p, form, ADA)
        await _post(p, form, {"first_name": "Bo", "email": "bo@touch.test"})
        leads = {r.first_name: str(r.id) for r in _rows(p, "crm_leads", a)}
        ids = {n: (await _ok(p, a, "POST", f"/leads/{i}/convert", {}))["deal"]["id"]
               for n, i in leads.items()}
        await _ok(p, a, "DELETE", f"/leads/{leads['Ada']}")
        deals = {str(r.id): r for r in _rows(p, "crm_deals", a)}
        assert deals[ids["Ada"]].first_touch is None
        assert deals[ids["Ada"]].lead_source == "stall"
        assert deals[ids["Bo"]].first_touch["tag"] == "stall"


    async def test_a_delete_that_zoho_makes_clears_the_copy_too(self, tn) -> None:
        """Mutation: drop `clear_copies` from `apply_zoho_deletes` -> red."""
        from gateway.routes.crm import sync_zoho

        p, a = tn, tn.org_a
        form = await _form(p, a)
        await _post(p, form, ADA)
        await _post(p, form, {"first_name": "Bo", "email": "bo@touch.test"})
        leads = {r.first_name: str(r.id) for r in _rows(p, "crm_leads", a)}
        ids = {n: (await _ok(p, a, "POST", f"/leads/{i}/convert", {}))["deal"]["id"]
               for n, i in leads.items()}
        _exec(p, "UPDATE crm_leads SET zoho_id = 'z-ada' WHERE id = CAST(:l AS uuid)",
              l=leads["Ada"])

        class Zoho:
            async def list_deleted(self, module: str, **_: Any) -> list[dict[str, str]]:
                return [{"id": "z-ada"}] if module == "Leads" else []

        report = sync_zoho.SyncCycleReport(started_at="now")
        token = bind_tenant(a)
        try:
            async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
                await sync_zoho.apply_zoho_deletes(db, Zoho(), report, {})
        finally:
            release_tenant(token)
        assert (report.errors, report.zoho_deletes.applied) == ([], {"Leads": 1})
        assert [r.first_name for r in _rows(p, "crm_leads", a)] == ["Bo"]
        deals = {str(r.id): r for r in _rows(p, "crm_deals", a)}
        assert deals[ids["Ada"]].first_touch is None
        assert deals[ids["Bo"]].first_touch["tag"] == "stall"

    async def test_a_delete_that_zoho_makes_forgets_the_tags_last(self, tn, monkeypatch) -> None:
        """Mutation: `tags.forget` before the delete of the record."""
        from gateway.routes.crm import sync_zoho, tags
        from sqlalchemy import text

        p, a = tn, tn.org_a
        await _post(p, await _form(p, a), ADA)
        _exec(p, "UPDATE crm_leads SET zoho_id = 'z-ada'")
        gone: list[int] = []
        real = tags.forget

        async def forget(db: Any, slug: str, ids: Any, **more: Any) -> None:
            gone.append((await db.execute(text("SELECT count(*) FROM crm_leads"))).scalar())
            await real(db, slug, ids, **more)

        class Zoho:
            async def list_deleted(self, module: str, **_: Any) -> list[dict[str, str]]:
                return [{"id": "z-ada"}] if module == "Leads" else []

        monkeypatch.setattr(tags, "forget", forget)
        token = bind_tenant(a)
        try:
            async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
                await sync_zoho.apply_zoho_deletes(
                    db, Zoho(), sync_zoho.SyncCycleReport(started_at="now"), {})
        finally:
            release_tenant(token)
        assert gone == [0]


# ── 5 and 6. The read, and outside text ─────────────────────────────────────


@_DB_GATE
class TestTheRead:

    async def test_no_list_and_no_board_says_a_touch(self, tn) -> None:
        p, a = tn, tn.org_a
        await _post(p, await _form(p, a), ADA)
        await _post(p, await _deal_form(p, a), DEAL_ASHA)
        for path in ("/leads", "/deals", "/pipeline", "/export/leads.csv", "/export/deals.csv"):
            res = await _call(p, _rep(a), "GET", path)
            assert res.status_code == 200, (path, res.text)
            for word in ('"touch"', "first_touch", "latest_touch", "google-ads"):
                assert word not in res.text, (path, word)

    async def test_outside_text_is_bound_and_is_never_a_link(self, tn) -> None:
        p, a = tn, tn.org_a
        evil = "[Pay](javascript:alert(1)) <img src=x> https://evil.test/x www.evil.test ‮"
        await _post(p, await _form(p, a), ADA, {
            "page_url": "https://shop.test/" + "p" * 3000, "referrer": "https://r.test/" + "r" * 3000,
            "utm": {"utm_source": evil, "utm_campaign": "c" * 900, "utm_evil": "x"}})
        lead = _one(p, "crm_leads", a)
        for touch in (lead.first_touch, lead.latest_touch):
            assert len(json.dumps(touch)) < 4000 and "utm_evil" not in touch["utm"]
            assert all(len(v) <= 200 for v in touch["utm"].values())
            assert all(len(touch.get(k, "")) <= 500 for k in ("page", "referrer"))
        said = (await _ok(p, a, "GET", f"/leads/{lead.id}"))["touch"]["came_from"]
        for mark in ("[", "(", "<", "://", "javascript:", "www.", "‮", "\n"):
            assert mark not in said, mark
        assert len(said) < 500

    async def test_a_form_name_of_another_org_is_never_read(self, tn) -> None:
        p, a, b = tn, tn.org_a, tn.org_b
        theirs = await _form(p, b, name="Secret launch")
        await _post(p, await _form(p, a), ADA)
        lead = _one(p, "crm_leads", a)
        _exec(p, "UPDATE crm_leads SET first_touch = jsonb_set(first_touch, '{form_id}', "
                 "to_jsonb(CAST(:f AS text))) WHERE id = CAST(:l AS uuid)",
              f=theirs["id"], l=str(lead.id))
        said = (await _ok(p, a, "GET", f"/leads/{lead.id}"))["touch"]["came_from"]
        assert said.startswith("A web form, stall")
        res = await _call(p, _rep(b), "GET", f"/leads/{lead.id}")
        assert res.status_code == 404


# ── 8. Off is off ───────────────────────────────────────────────────────────


async def _export_head(p: Any, org: str, name: str) -> list[str]:
    from gateway.routes.crm import export

    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            data = b"".join([part async for part in export.zip_stream(org)])
    finally:
        release_tenant(token)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = {n.split(".")[0]: n for n in archive.namelist()}
        return next(csv.reader(io.StringIO(archive.read(files[name]).decode("utf-8-sig"))))


@_DB_GATE
class TestOff:

    async def test_off_no_write_and_no_read_holds_a_touch(self, tn) -> None:
        """Mutation: drop the flag check of any function of `touch.py` -> red."""
        p, b = tn, tn.org_b
        form = await _form(p, b)
        await _post(p, form, ADA)
        await _post(p, form, {**ADA, "message": "Again"}, NEWS)
        await _post(p, await _deal_form(p, b), DEAL_ASHA)
        lead = _one(p, "crm_leads", b)
        assert (lead.first_touch, lead.latest_touch, lead.lead_source) == (None, None, None)
        _exec(p, "UPDATE crm_leads SET lead_source = 'Fair' WHERE id = CAST(:l AS uuid)",
              l=str(lead.id))
        await _ok(p, b, "POST", f"/leads/{lead.id}/convert", {})
        assert [(d.lead_source, d.first_touch) for d in _rows(p, "crm_deals", b)] == [
            (None, None)] * 2

    async def test_off_hides_a_touch_that_is_stored(self, tn, monkeypatch) -> None:
        p, a = tn, tn.org_a
        await _post(p, await _form(p, a), ADA)
        lead = _one(p, "crm_leads", a)
        made = await _ok(p, a, "POST", f"/leads/{lead.id}/convert", {})
        deal = made["deal"]["id"]
        heads = [await _export_head(p, a, n) for n in ("leads", "deals")]
        assert {"first_touch", "latest_touch"} <= set(heads[0])
        assert {"first_touch", "lead_source"} <= set(heads[1])
        _flag(monkeypatch, "")
        for path in (f"/leads/{lead.id}", f"/deals/{deal}"):
            assert "touch" not in await _ok(p, a, "GET", path)
        off = [await _export_head(p, a, n) for n in ("leads", "deals")]
        assert off == [[c for c in h if c not in NEW_COLUMNS[t]]
                       for h, t in zip(heads, ("crm_leads", "crm_deals"), strict=True)]
        assert "lead_source" in off[0], "an old column of a lead"
        # The delete still clears the copy: off must not keep personal data.
        await _ok(p, a, "DELETE", f"/leads/{lead.id}")
        assert _one(p, "crm_deals", a).first_touch is None


# ── 9 and 10. The old gateway, and the migration ────────────────────────────


def _shape(p: Any) -> dict[str, Any]:
    return {t: {
        "file": _q(p, f"SELECT pg_relation_filenode('{t}') AS n")[0].n,
        "columns": [tuple(r) for r in _q(
            p, "SELECT column_name, data_type, is_nullable, column_default FROM "
               f"information_schema.columns WHERE table_name = '{t}' ORDER BY column_name")],
        "rls": [tuple(r) for r in _q(
            p, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
               f"WHERE oid = '{t}'::regclass")],
    } for t in NEW_COLUMNS}


def _apply(p: Any) -> None:
    with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.exec_driver_sql(migration().read_text(encoding="utf-8"))
        c.exec_driver_sql("RESET lock_timeout")


@_DB_GATE
class TestTheMigration:

    async def test_code_that_names_no_new_column_still_writes(self, tn) -> None:
        p, a = tn, tn.org_a
        for sql in (
            "INSERT INTO crm_leads (organization_id, lead_name, status_id, owner_email) VALUES "
            "(CAST(:o AS uuid), 'Old', (SELECT id FROM crm_lead_statuses WHERE organization_id = "
            "CAST(:o AS uuid) AND name = 'New'), :e)",
            "INSERT INTO crm_deals (organization_id, name, status_id, owner_email) VALUES "
            "(CAST(:o AS uuid), 'Old', CAST(:s AS uuid), :e)",
        ):
            _exec(p, sql, o=a, e=_rep_email(a), **({"s": p.deal[a]["qual"]} if ":s" in sql else {}))
        for table, columns in NEW_COLUMNS.items():
            _exec(p, f"UPDATE {table} SET owner_email = 'x@y.test' WHERE organization_id = "
                     "CAST(:o AS uuid)", o=a)
            row = _one(p, table, a)
            assert row.owner_email == "x@y.test"
            assert [getattr(row, c) for c in columns] == [None] * len(columns)

    async def test_it_rewrites_no_row_and_a_second_run_changes_nothing(self, tn) -> None:
        p, a = tn, tn.org_a
        await _post(p, await _form(p, a), ADA)
        for table, columns in NEW_COLUMNS.items():
            _exec(p, f"ALTER TABLE {table} " + ", ".join(f"DROP COLUMN {c}" for c in columns))
        bare = _shape(p)
        _apply(p)
        first = _shape(p)
        for table, columns in NEW_COLUMNS.items():
            assert first[table]["file"] == bare[table]["file"], "a rewrite gives a new file"
            assert first[table]["rls"] == bare[table]["rls"] == [(True, True)]
            added = [c for c in first[table]["columns"] if c not in bare[table]["columns"]]
            assert sorted(c[0] for c in added) == sorted(columns)
            for name, kind, null, default in added:
                assert (kind, null, default) == (
                    "text" if name == "lead_source" else "jsonb", "YES", None)
        _apply(p)
        assert _shape(p) == first
        lead = _one(p, "crm_leads", a)
        assert (lead.first_touch, lead.latest_touch) == (None, None), "no backfill"
