"""R8 — the journey log of the CRM (CRX rung 4a, task 6058).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4a. H1, the journey log".
Code: ``gateway/routes/crm/pipeline.py`` (``record_entry`` and ``_move_ids``),
its four callers, and the readers ``reports.py``, ``aggregate.py``,
``home.py`` and ``activities.py``. The migration is found by CONTENT.

What this proves against a REAL Postgres, as the role with no BYPASSRLS,
through the real ``/crm`` router, the real form door and the real job worker,
with two orgs:

1. Each create path makes exactly one ``entered`` row: a new lead, a new deal,
   a conversion, a lead form, a deal form and the mail step. A form post that
   is sent again, a post that the worker finishes and a minimal write still
   make one. A refused write and a member's test make none. An entry that
   fails keeps its record.
2. A move carries both stage ids, the pipeline and the kind.
3. A move of a deal that has no ``entered`` row still works.
4. A rename of a stage keeps the history under one id.
5. An INSERT with the OLD column list works, as the old gateway sends it.
6. The Recent list and the record timeline show no ``entered`` row.
7. With the flag OFF, each write makes the row of before.
8. A Mirror org, the import and the sync make no ``entered`` row.
9. The report numbers are the same with and without the ``entered`` rows, and
   each reader gives what its statement of before gives.
10. The migration rewrites no row, and a second run changes nothing.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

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
    _set_mode,
)
from tests.unit.test_crm_journey_log import NEW_COLUMNS, migration
from tests.unit.test_crm_public_form_deal import ASHA as DEAL_ASHA
from tests.unit.test_crm_public_form_deal import _form as _deal_form
from tests.unit.test_crm_public_form_deal import deal_ns  # noqa: F401 — a fixture
from tests.unit.test_crm_public_form_r8 import (  # noqa: F401 — fixtures
    _form,
    _set_status,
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
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

ADA = {"first_name": "Ada", "email": "ada@journey.test", "phone": "+91 90000 11111"}


def _flag(monkeypatch: pytest.MonkeyPatch, orgs: str) -> None:
    monkeypatch.setattr(get_settings(), "crm_journey_log_orgs", orgs, raising=False)


@pytest.fixture
def jl(deal_ns, monkeypatch):  # noqa: F811 — a fixture
    """The form suite of two orgs, with a won lead stage in each. The journey
    log is on for org A and off for org B."""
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


def _log(p: Any, org: str, event: str | None = None) -> list[Any]:
    """The rows of the log of *org*, oldest first."""
    rows = _q(p, "SELECT * FROM crm_status_changes WHERE organization_id = CAST(:o AS uuid) "
                 "ORDER BY changed_at, id", o=org)
    return [r for r in rows if event is None or r.event == event]


def _entries(p: Any, record_id: Any) -> list[Any]:
    return _q(p, "SELECT * FROM crm_status_changes WHERE entity_id = CAST(:r AS uuid) "
                 "AND event = 'entered'", r=str(record_id))


def _moves(p: Any, record_id: Any) -> list[Any]:
    return _q(p, "SELECT * FROM crm_status_changes WHERE entity_id = CAST(:r AS uuid) "
                 "AND event = 'move' ORDER BY changed_at, id", r=str(record_id))


def _record(p: Any, table: str, record_id: Any) -> Any:
    return _q(p, f"SELECT * FROM {table} WHERE id = CAST(:r AS uuid)", r=str(record_id))[0]


def _one(p: Any, table: str, org: str) -> Any:
    (row,) = _q(p, f"SELECT * FROM {table} WHERE organization_id = CAST(:o AS uuid)", o=org)
    return row


def _lead_stage(p: Any, org: str, name: str) -> str:
    return str(_q(p, "SELECT id FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid) "
                     "AND name = :n", o=org, n=name)[0].id)


def _lead_pipe(p: Any, org: str) -> str:
    """A lead pipeline of *org* whose one stage is "Working"."""
    pipe = str(_exec(p, "INSERT INTO crm_pipelines (organization_id, name, kind, position) "
                        "VALUES (CAST(:o AS uuid), 'Web', 'lead', 9) RETURNING id", o=org).scalar())
    _exec(p, "INSERT INTO crm_lead_pipeline_stages (organization_id, pipeline_id, status_id, "
             "position) VALUES (CAST(:o AS uuid), CAST(:pl AS uuid), CAST(:s AS uuid), 0)",
          o=org, pl=pipe, s=_lead_stage(p, org, "Working"))
    return pipe


async def _ok(p: Any, user: Any, method: str, path: str, body: Any = None, code: int = 200) -> Any:
    res = await _call(p, user, method, path, body)
    assert res.status_code == code, res.text
    return res.json()


async def _lead(p: Any, org: str, **over: Any) -> dict[str, Any]:
    return await _ok(p, _rep(org), "POST", "/leads", {**ADA, **over}, 201)


async def _deal(p: Any, org: str, **over: Any) -> dict[str, Any]:
    return await _ok(p, _rep(org), "POST", "/deals", {"name": "Pump", **over}, 201)


async def _move(p: Any, org: str, deal_id: str, stage: str, **over: Any) -> dict[str, Any]:
    return await _ok(p, _rep(org), "PATCH", f"/deals/{deal_id}",
                     {"status_id": p.deal[org][stage], **over})


def _checks(row: Any, record: Any, *, kind: str, stage: Any, by: str,
            pipeline: str | None) -> None:
    """Every column of one ``entered`` row."""
    assert (row.entity_type, row.event, row.origin) == (kind, "entered", "live")
    assert str(row.organization_id) == str(record.organization_id)
    assert (row.from_status, row.from_status_id, row.dwell_seconds) == (None, None, None)
    assert (row.to_status, str(row.to_status_id), row.to_kind) == (
        stage.name, str(stage.id), stage.type)
    assert str(row.to_status_id) == str(record.status_id)
    assert (str(row.pipeline_id) if row.pipeline_id else None) == pipeline
    assert row.changed_at == record.created_at
    assert row.changed_by == by


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_journey_log_r8.py" in r8_lists.must_run()


# ── 1. One entry for each create path ───────────────────────────────────────


@_DB_GATE
class TestTheEntry:

    async def test_a_new_lead_and_a_new_deal_each_write_one(self, jl) -> None:
        p, a = jl, jl.org_a
        lead, deal = await _lead(p, a), await _deal(p, a)
        assert len(_log(p, a)) == 2
        (row,) = _entries(p, lead["id"])
        record = _record(p, "crm_leads", lead["id"])
        _checks(row, record, kind="lead", pipeline=None, by=_rep_email(a),
                stage=_record(p, "crm_lead_statuses", record.status_id))
        assert row.to_status == "New"
        (row,) = _entries(p, deal["id"])
        record = _record(p, "crm_deals", deal["id"])
        _checks(row, record, kind="deal", pipeline=p.deal[a]["sales"], by=_rep_email(a),
                stage=_record(p, "crm_deal_statuses", record.status_id))

    async def test_a_deal_that_starts_in_a_chosen_stage_says_so(self, jl) -> None:
        p, a = jl, jl.org_a
        ids = p.deal[a]
        deal = await _deal(p, a, pipeline_id=ids["events"], status_id=ids["intro"])
        won = await _deal(p, a, status_id=ids["won"], pipeline_id=ids["sales"])
        (row,) = _entries(p, deal["id"])
        assert (str(row.pipeline_id), str(row.to_status_id), row.to_kind) == (
            ids["events"], ids["intro"], "open")
        (row,) = _entries(p, won["id"])
        assert (str(row.to_status_id), row.to_kind) == (ids["won"], "won")

    async def test_a_conversion_writes_the_entry_of_the_deal_and_the_move_of_the_lead(
        self, jl,
    ) -> None:
        p, a = jl, jl.org_a
        lead = await _lead(p, a)
        made = await _ok(p, _rep(a), "POST", f"/leads/{lead['id']}/convert", {})
        (row,) = _entries(p, made["deal"]["id"])
        record = _record(p, "crm_deals", made["deal"]["id"])
        _checks(row, record, kind="deal", pipeline=p.deal[a]["sales"], by=_rep_email(a),
                stage=_record(p, "crm_deal_statuses", record.status_id))
        (move,) = _moves(p, lead["id"])
        assert (str(move.from_status_id), str(move.to_status_id), move.to_kind, move.origin) == (
            _lead_stage(p, a, "New"), _lead_stage(p, a, "Qualified"), "won", "live")
        assert move.pipeline_id is None, "the default list of the leads"
        # A second convert is refused, and writes nothing.
        before = len(_log(p, a))
        res = await _call(p, _rep(a), "POST", f"/leads/{lead['id']}/convert", {})
        assert res.status_code == 409 and len(_log(p, a)) == before == 3

    async def test_a_lead_form_writes_one_in_the_pipeline_of_the_form(self, jl) -> None:
        p, a = jl, jl.org_a
        pipe = _lead_pipe(p, a)
        form = await _form(p, a, lead_pipeline_id=pipe)
        assert (await _submit(p, form, dict(ADA))).status_code == 200
        record = _one(p, "crm_leads", a)
        (row,) = _log(p, a)
        _checks(row, record, kind="lead", pipeline=pipe, by="system:form",
                stage=_record(p, "crm_lead_statuses", record.status_id))
        assert row.to_status == "Working"

    async def test_a_deal_form_writes_one_in_the_stage_of_the_form(self, jl) -> None:
        p, a = jl, jl.org_a
        form = await _deal_form(p, a)
        assert (await _submit(p, form, dict(DEAL_ASHA))).status_code == 200
        record = _one(p, "crm_deals", a)
        (row,) = _log(p, a)
        _checks(row, record, kind="deal", pipeline=p.deal[a]["sales"], by="system:form",
                stage=_record(p, "crm_deal_statuses", record.status_id))
        assert str(row.to_status_id) == p.deal[a]["qual"]

    async def test_the_mail_step_writes_one(self, jl) -> None:
        """The auto-lead step opens its own session and binds its own org."""
        from gateway.routes.crm import auto_lead

        p, a = jl, jl.org_a
        async with tenant_engine_scope(_app_dsn(p)):
            made = await auto_lead._create_lead(
                a, SimpleNamespace(user_id=_rep_email(a)), "new@buyer.test", "New Buyer")
        (row,) = _log(p, a)
        assert (str(row.entity_id), row.event, row.changed_by) == (
            made["id"], "entered", _rep_email(a))

    # ── Once, and once only ──

    async def test_a_form_post_that_comes_again_still_makes_one(self, jl) -> None:
        """The retry of a page load, the same answers again, and a new note
        of a known person: one lead, one entry."""
        p, a = jl, jl.org_a
        form = await _form(p, a)
        key = "journey-Page-Load-Key_0001"
        for fields, over in ((ADA, {"idem": key}), (ADA, {"idem": key}), (ADA, {}),
                             ({**ADA, "message": "One more thing"}, {})):
            assert (await _submit(p, form, dict(fields), **over)).status_code == 200
        lead = _one(p, "crm_leads", a)
        (row,) = _log(p, a)
        assert str(row.entity_id) == str(lead.id)

    async def test_a_second_deal_post_of_one_person_makes_one_for_its_own_deal(self, jl) -> None:
        p, a = jl, jl.org_a
        form = await _deal_form(p, a)
        for answer in ("Call me", "Call me", "A second order"):
            await _submit(p, form, {**DEAL_ASHA, "message": answer})
        deals = {str(r.id) for r in _q(
            p, "SELECT id FROM crm_deals WHERE organization_id = CAST(:o AS uuid)", o=a)}
        assert len(deals) == 2, "the same answers again make no deal"
        assert sorted(str(r.entity_id) for r in _log(p, a)) == sorted(deals)

    async def test_a_post_that_the_worker_finishes_makes_one(self, jl, rq) -> None:  # noqa: F811
        p, a = jl, jl.org_a
        form = await _form(p, a)
        _break(p, a)
        await _failed_post(p, form, dict(ADA))
        assert _log(p, a) == []
        _mend(p, a)
        await _run(p, a, 1)
        lead = _one(p, "crm_leads", a)
        (row,) = _log(p, a)
        assert (str(row.entity_id), row.event) == (str(lead.id), "entered")
        await _run(p, a, 2)
        assert len(_log(p, a)) == 1

    async def test_a_minimal_lead_makes_one(self, jl, monkeypatch) -> None:
        """The full write failed after its entry row went in, so the savepoint
        took both away. The minimal lead has an entry of its own."""
        from gateway.routes.crm import form_lead

        p, a = jl, jl.org_a
        real, calls = form_lead._first_task, []

        async def broken(ctx: Any, *args: Any, **kw: Any) -> None:
            calls.append(1)
            if len(calls) == 1:
                await ctx.db.execute(text("SELECT 1 / 0"))
            await real(ctx, *args, **kw)

        monkeypatch.setattr(form_lead, "_first_task", broken)
        form = await _form(p, a)
        assert (await _submit(p, form, dict(ADA))).status_code == 200
        assert len(calls) == 2
        lead = _one(p, "crm_leads", a)
        (row,) = _log(p, a)
        assert str(row.entity_id) == str(lead.id)

    async def test_a_form_with_no_owner_left_still_makes_one(self, jl) -> None:
        p, a = jl, jl.org_a
        form = await _form(p, a)
        for email in (_rep_email(a), _admin_email(a)):
            _set_status(p, a, email, "suspended")
        assert (await _submit(p, form, dict(ADA))).status_code == 200
        lead = _one(p, "crm_leads", a)
        assert lead.owner_email is None
        (row,) = _log(p, a)
        assert row.changed_by == "system:form"
        outcome = _q(p, "SELECT outcome FROM crm_form_submissions "
                        "WHERE form_id = CAST(:f AS uuid)", f=form["id"])[0].outcome
        assert outcome == "created", "the journey never turns a good post into needs_fix"

    async def test_the_database_holds_one_entry_for_each_record(self, jl) -> None:
        """Mutation: drop the unique index, or the ON CONFLICT -> red."""
        from gateway.routes.crm import pipeline
        from gateway.routes.crm.core import LEADS

        p, a = jl, jl.org_a
        lead = await _lead(p, a)
        record = _record(p, "crm_leads", lead["id"])
        token = bind_tenant(a)
        try:
            async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
                assert not await pipeline.record_entry(
                    db, LEADS, record, actor="again", origin="live")
        finally:
            release_tenant(token)
        (row,) = _entries(p, lead["id"])
        assert row.changed_by == _rep_email(a), "the first entry stays"
        with pytest.raises(IntegrityError, match="crm_status_changes_one_entry"):
            _exec(p, "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
                     "to_status, changed_by, event) VALUES (CAST(:o AS uuid), 'lead', "
                     "CAST(:l AS uuid), 'New', 'x', 'entered')", o=a, l=lead["id"])

    # ── Not at all ──

    async def test_a_refused_write_and_a_test_of_a_form_make_none(self, jl) -> None:
        p, a = jl, jl.org_a
        assert (await _call(p, _rep(a), "POST", "/deals", {"name": " "})).status_code == 422
        form = await _form(p, a)
        told = await _ok(p, _admin(a), "POST", f"/forms/{form['id']}/test", {"fields": dict(ADA)})
        assert told["outcome"] == "created"
        assert _log(p, a) == []

    async def test_an_entry_that_fails_keeps_the_record(self, jl, monkeypatch) -> None:
        """Each create path, with an entry INSERT that Postgres refuses. The
        savepoint of the entry takes the error, so the rest of the write lands.
        Mutation: take the savepoint out -> each path loses its record."""
        from gateway.routes.crm import pipeline

        p, a = jl, jl.org_a
        real = pipeline._ENTRY_SQL
        form, deal_form = await _form(p, a), await _deal_form(p, a)
        monkeypatch.setattr(pipeline, "_ENTRY_SQL", "INSERT INTO crm_no_such_table VALUES (1)")
        lead, deal = await _lead(p, a), await _deal(p, a)
        made = await _ok(p, _rep(a), "POST", f"/leads/{lead['id']}/convert", {})
        ben = {"first_name": "Ben", "email": "ben@journey.test", "message": "Call me"}
        assert (await _submit(p, form, ben)).status_code == 200
        assert (await _submit(p, deal_form, dict(DEAL_ASHA))).status_code == 200
        assert _log(p, a, "entered") == []
        assert len(_log(p, a, "move")) == 1, "the won move of the converted lead"
        assert _record(p, "crm_leads", lead["id"]) and _record(p, "crm_deals", deal["id"])
        assert _record(p, "crm_deals", made["deal"]["id"])
        # The full write of each form, and not the minimal one.
        subs = _q(p, "SELECT outcome, record_kind, record_id FROM crm_form_submissions "
                     "WHERE organization_id = CAST(:o AS uuid) ORDER BY created_at, id", o=a)
        assert [(s.outcome, s.record_kind) for s in subs] == [("created", "lead"), ("created", "deal")]
        posted = _record(p, "crm_leads", subs[0].record_id)
        assert (posted.first_name, posted.email, posted.description) == (
            "Ben", "ben@journey.test", None)
        assert _q(p, "SELECT id FROM crm_activities WHERE lead_id = CAST(:l AS uuid) "
                     "AND type = 'task'", l=str(posted.id)), "its first task"
        # H1b adds the missing entry later.
        from gateway.routes.crm.core import LEADS

        monkeypatch.setattr(pipeline, "_ENTRY_SQL", real)
        token = bind_tenant(a)
        try:
            async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
                assert await pipeline.record_entry(
                    db, LEADS, posted, actor="system:backfill", origin="backfill_current")
        finally:
            release_tenant(token)
        (row,) = _entries(p, posted.id)
        assert row.changed_at == posted.created_at

    async def test_the_import_and_the_sync_make_none(self, jl) -> None:
        """The two doors of a source, as the app role, with the flag on."""
        from gateway.routes.crm import core

        p, a = jl, jl.org_a
        status, stage = _lead_stage(p, a, "New"), p.deal[a]["new"]
        async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
            await core.upsert_by_zoho_id(db, "crm_leads", {
                "zoho_id": "z1", "lead_name": "Zoho lead", "status_id": status, "source": "import"})
            await core.upsert_from_source(db, "crm_deals", {
                "ext_source": "zoho", "ext_id": "z2", "name": "Zoho deal", "status_id": stage})
        for table in ("crm_leads", "crm_deals"):
            assert _one(p, table, a)
        assert _log(p, a) == []

    async def test_a_mirror_org_makes_none(self, jl) -> None:
        """Zoho owns its records. The create is refused, and the helper refuses
        too when a caller asks it all the same."""
        from gateway.routes.crm import pipeline
        from gateway.routes.crm.core import LEADS

        p, a = jl, jl.org_a
        record = SimpleNamespace(
            id=str(uuid.uuid4()), status_id=_lead_stage(p, a, "New"), pipeline_id=None,
            created_at=datetime.now(UTC))

        async def ask() -> bool:
            token = bind_tenant(a)
            try:
                async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
                    return await pipeline.record_entry(
                        db, LEADS, record, actor="a", origin="live")
            finally:
                release_tenant(token)

        _set_mode(p, a, "mirror")
        res = await _call(p, _rep(a), "POST", "/leads", dict(ADA))
        assert res.status_code == 409 and res.json()["detail"]["code"] == "mirror_mode_create"
        assert not await ask() and _log(p, a) == []
        _set_mode(p, a, "native")
        assert await ask() and len(_log(p, a)) == 1, "the control: the mode is the reason"

    async def test_the_flag_is_for_the_orgs_it_names(self, jl, monkeypatch) -> None:
        p, a, b = jl, jl.org_a, jl.org_b
        await _lead(p, b)
        assert _log(p, b) == []
        _flag(monkeypatch, "*")
        mine, theirs = await _deal(p, a), await _deal(p, b)
        assert [str(r.entity_id) for r in _log(p, b)] == [theirs["id"]]
        assert [str(r.entity_id) for r in _log(p, a)] == [mine["id"]]
        async with tenant_engine_scope(_app_dsn(p)), tenant_session(b) as db:
            seen = (await db.execute(text("SELECT entity_id FROM crm_status_changes"))).fetchall()
        assert [str(r.entity_id) for r in seen] == [theirs["id"]], "RLS keeps org A's row away"


# ── 2 to 4. The move ────────────────────────────────────────────────────────


@_DB_GATE
class TestTheMove:

    async def test_a_move_carries_both_ids_the_pipeline_and_the_kind(self, jl) -> None:
        p, a = jl, jl.org_a
        ids = p.deal[a]
        deal = await _deal(p, a, pipeline_id=ids["sales"], status_id=ids["new"])
        await _move(p, a, deal["id"], "qual")
        await _move(p, a, deal["id"], "won")
        told = [(str(r.from_status_id), str(r.to_status_id), str(r.pipeline_id), r.to_kind, r.origin)
                for r in _moves(p, deal["id"])]
        assert told == [(ids["new"], ids["qual"], ids["sales"], "ongoing", "live"),
                        (ids["qual"], ids["won"], ids["sales"], "won", "live")]
        assert len(_entries(p, deal["id"])) == 1

    async def test_a_move_to_another_pipeline_names_the_one_it_goes_to(self, jl) -> None:
        p, a = jl, jl.org_a
        ids = p.deal[a]
        deal = await _deal(p, a, pipeline_id=ids["sales"], status_id=ids["new"])
        await _move(p, a, deal["id"], "intro", pipeline_id=ids["events"])
        (row,) = _moves(p, deal["id"])
        assert (str(row.pipeline_id), str(row.to_status_id)) == (ids["events"], ids["intro"])

    async def test_a_lead_of_a_lead_pipeline_moves_in_it(self, jl) -> None:
        p, a = jl, jl.org_a
        pipe = _lead_pipe(p, a)
        form = await _form(p, a, lead_pipeline_id=pipe)
        await _submit(p, form, dict(ADA))
        lead = _one(p, "crm_leads", a)
        await _ok(p, _rep(a), "PATCH", f"/leads/{lead.id}", {"status_id": _lead_stage(p, a, "New")})
        (row,) = _moves(p, lead.id)
        assert (str(row.pipeline_id), str(row.from_status_id), row.to_kind) == (
            pipe, _lead_stage(p, a, "Working"), "open")

    async def test_a_deal_with_no_entry_row_still_moves(self, jl) -> None:
        """Each record that exists at the flip has none, until H1b."""
        p, a = jl, jl.org_a
        ids = p.deal[a]
        deal = str(_exec(p, "INSERT INTO crm_deals (organization_id, name, status_id, pipeline_id, "
                            "status_changed_at) VALUES (CAST(:o AS uuid), 'Old', CAST(:s AS uuid), "
                            "CAST(:pl AS uuid), now() - interval '3 days') RETURNING id",
                         o=a, s=ids["new"], pl=ids["sales"]).scalar())
        await _move(p, a, deal, "qual")
        (row,) = _moves(p, deal)
        assert (str(row.from_status_id), str(row.to_status_id)) == (ids["new"], ids["qual"])
        assert row.dwell_seconds // 86400 == 3
        assert _entries(p, deal) == []

    async def test_a_rename_keeps_the_history_under_one_id(self, jl) -> None:
        p, a = jl, jl.org_a
        ids = p.deal[a]
        deal = await _deal(p, a, pipeline_id=ids["sales"], status_id=ids["new"])
        await _move(p, a, deal["id"], "qual")
        await _ok(p, _admin(a), "PATCH", f"/statuses/deal/{ids['new']}", {"name": "Fresh"})
        await _move(p, a, deal["id"], "new")
        rows = [r for r in _log(p, a) if str(r.to_status_id) == ids["new"]]
        assert [r.event for r in rows] == ["entered", "move"]
        names = [r.to_status for r in rows]
        assert names[0] != names[1] and names[1] == "Fresh", "the name of its own day, each"


# ── 7. Off is off, and 5. the old column list ───────────────────────────────


@_DB_GATE
class TestOff:

    async def test_every_path_writes_the_rows_of_before(self, jl, monkeypatch) -> None:
        p, a = jl, jl.org_a
        _flag(monkeypatch, "")
        lead, deal = await _lead(p, a), await _deal(p, a)
        await _ok(p, _rep(a), "POST", f"/leads/{lead['id']}/convert", {})
        await _move(p, a, deal["id"], "qual")
        form, deal_form = await _form(p, a), await _deal_form(p, a)
        await _submit(p, form, {"first_name": "Ben", "email": "ben@journey.test"})
        await _submit(p, deal_form, dict(DEAL_ASHA))
        rows = _log(p, a)
        assert sorted(str(r.entity_id) for r in rows) == sorted([lead["id"], deal["id"]]), (
            "two moves, and no row of a create")
        for row in rows:
            assert row.event == "move"
            assert [getattr(row, c) for c in NEW_COLUMNS if c != "event"] == [None] * 5

    async def test_an_insert_with_the_old_column_list_works(self, jl) -> None:
        """The old gateway, between the migration and the restart: the seven
        columns, through the one write helper, as the app role."""
        from gateway.routes.crm import core

        p, a = jl, jl.org_a
        deal = await _deal(p, a)
        async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
            row = await core.insert_row(db, "crm_status_changes", {
                "entity_type": "deal", "entity_id": deal["id"], "from_status": "A",
                "to_status": "B", "changed_by": "old@gateway.test",
                "changed_at": datetime.now(UTC), "dwell_seconds": 60})
        assert (row.event, row.pipeline_id, row.to_kind, row.origin) == ("move", None, None, None)
        assert str(row.organization_id) == str(a)
        assert [r.from_status for r in _moves(p, deal["id"])] == ["A"]


# ── 6 and 9. The readers ────────────────────────────────────────────────────


async def _numbers(p: Any, org: str) -> dict[str, Any]:
    """Every answer that reads the stage log, and the reports beside them."""
    user = _rep(org)
    told = {path: await _ok(p, user, "GET", path) for path in (
        "/reports/funnel", "/reports/pipeline", "/reports/win-loss", "/reports/owners",
        "/aggregate/stage-dwell", "/home")}
    told["/reports/win-loss"].pop("since")  # the clock of the call
    return told


async def _busy(p: Any, org: str) -> list[str]:
    """Deals that came in and moved, a rename in the middle, and a lead.
    Three deal ids, then the lead id."""
    ids = p.deal[org]
    deals = [await _deal(p, org, name=n, pipeline_id=ids["sales"], status_id=ids["new"])
             for n in ("One", "Two", "Three")]
    await _move(p, org, deals[0]["id"], "qual")
    await _ok(p, _admin(org), "PATCH", f"/statuses/deal/{ids['new']}", {"name": "Fresh"})
    await _move(p, org, deals[0]["id"], "won")
    await _move(p, org, deals[1]["id"], "qual")
    await _move(p, org, deals[1]["id"], "new")
    lead = await _lead(p, org)
    await _ok(p, _rep(org), "PATCH", f"/leads/{lead['id']}",
              {"status_id": _lead_stage(p, org, "Working")})
    _exec(p, "UPDATE crm_status_changes SET dwell_seconds = 86400 "
             "WHERE organization_id = CAST(:o AS uuid) AND event = 'move'", o=org)
    return [d["id"] for d in deals] + [lead["id"]]


@_DB_GATE
class TestTheReaders:

    @pytest.fixture(autouse=True)
    def _home(self, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "app_home_orgs", "*", raising=False)

    async def test_the_recent_list_and_the_timeline_show_no_entry_row(self, jl) -> None:
        p, a = jl, jl.org_a
        deal, lead = await _deal(p, a), await _lead(p, a)
        assert len(_log(p, a, "entered")) == 2
        home = await _ok(p, _rep(a), "GET", "/home")
        assert [i["kind"] for i in home["recent"]["items"]] == ["lead"], "the new lead, and no move"
        for path in (f"/deals/{deal['id']}", f"/leads/{lead['id']}"):
            for query in ("", "?limit=50&offset=0"):
                told = await _ok(p, _rep(a), "GET", f"{path}/timeline{query}")
                assert [e for e in told["entries"] if e["kind"] == "status_change"] == [], path
        await _move(p, a, deal["id"], "won")
        home = await _ok(p, _rep(a), "GET", "/home")
        assert sorted(i["kind"] for i in home["recent"]["items"]) == ["lead", "won"]
        told = await _ok(p, _rep(a), "GET", f"/deals/{deal['id']}/timeline")
        (change,) = [e["status_change"] for e in told["entries"] if e["kind"] == "status_change"]
        assert change["from_status"] and change["to_status"]

    async def test_the_numbers_are_the_same_with_and_without_the_entry_rows(self, jl) -> None:
        p, a = jl, jl.org_a
        records = await _busy(p, a)
        assert len(_log(p, a, "entered")) == len(records) == 4
        with_rows = await _numbers(p, a)
        lines = [await _ok(p, _rep(a), "GET", f"/deals/{d}/timeline") for d in records[:3]]
        assert with_rows["/reports/funnel"]["transitions"] == 4
        assert any(s["entered"] for s in with_rows["/reports/funnel"]["stages"])
        _exec(p, "DELETE FROM crm_status_changes WHERE organization_id = CAST(:o AS uuid) "
                 "AND event = 'entered'", o=a)
        assert await _numbers(p, a) == with_rows
        assert [await _ok(p, _rep(a), "GET", f"/deals/{d}/timeline")
                for d in records[:3]] == lines

    async def test_a_new_stage_with_the_old_name_of_another_changes_no_number(self, jl) -> None:
        """Three deals enter "New" and never move. "New" becomes "Fresh", and
        a later stage takes the name "New". No deal went to that stage.
        Mutation: let the funnel read the entry rows -> red."""
        p, a = jl, jl.org_a
        ids = p.deal[a]
        old = _record(p, "crm_deal_statuses", ids["new"]).name
        for name in ("One", "Two", "Three"):
            await _deal(p, a, name=name, pipeline_id=ids["sales"], status_id=ids["new"])
        assert [r.to_status for r in _log(p, a, "entered")] == [old] * 3
        await _ok(p, _admin(a), "PATCH", f"/statuses/deal/{ids['new']}", {"name": "Fresh"})
        _exec(p, "INSERT INTO crm_deal_statuses (organization_id, name, position, type, probability) "
                 "VALUES (CAST(:o AS uuid), :n, 9, 'open', 10)", o=a, n=old)
        funnel = await _ok(p, _rep(a), "GET", "/reports/funnel")
        told = {s["status"]["name"]: (s["entered"], s["advanced"]) for s in funnel["stages"]}
        assert (told["Fresh"], told[old]) == ((3, 0), (0, 0))
        assert (funnel["transitions"], funnel["unmatched"]) == (0, [])
        _exec(p, "DELETE FROM crm_status_changes WHERE organization_id = CAST(:o AS uuid)", o=a)
        assert await _ok(p, _rep(a), "GET", "/reports/funnel") == funnel

    async def test_each_reader_gives_what_its_statement_of_before_gives(
        self, jl, monkeypatch,
    ) -> None:
        """With no ``entered`` row, the new predicate changes no row. Each
        statement of before is the one of now with the predicate taken out."""
        from gateway.routes.crm import aggregate, home

        p, a = jl, jl.org_a
        _flag(monkeypatch, "")
        records = await _busy(p, a)
        assert {r.event for r in _log(p, a)} == {"move"}
        binds = {"org": a, "since": datetime.now(UTC) - timedelta(days=7), "limit": 50}
        for now_sql, drop, params in (
                (home._RECENT_MOVES_SQL, "AND sc.event = 'move' ", binds),
                (aggregate._DWELL_SQL, "AND event = 'move' ", {})):
            then_sql = now_sql.replace(drop, "")
            assert then_sql != now_sql, drop
            async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
                then = (await db.execute(text(then_sql), params)).fetchall()
                now = (await db.execute(text(now_sql), params)).fetchall()
            assert now and sorted(map(str, now)) == sorted(map(str, then))
        for record_id in records[:3]:
            told = await _ok(p, _rep(a), "GET", f"/deals/{record_id}/timeline")
            assert sorted(e["status_change"]["id"] for e in told["entries"]
                          if e["kind"] == "status_change") == sorted(
                str(r.id) for r in _q(p, "SELECT id FROM crm_status_changes WHERE "
                                         "entity_id = CAST(:r AS uuid)", r=record_id))

    @pytest.mark.parametrize(("origin", "days"), [("live", 90), ("backfill_current", 0)])
    async def test_the_first_dwell_of_a_lead_counts_from_its_live_entry(self, jl, origin, days) -> None:
        """The live entry row of a lead starts its first dwell. The row of H1b
        does not: it holds a date of another system. So the dwell of a lead
        with that row is the dwell of before."""
        from gateway.routes.crm import pipeline
        from gateway.routes.crm.core import LEADS

        p, a = jl, jl.org_a
        lead = str(_exec(p, "INSERT INTO crm_leads (organization_id, lead_name, status_id) VALUES "
                            "(CAST(:o AS uuid), 'Old', CAST(:s AS uuid)) RETURNING id",
                         o=a, s=_lead_stage(p, a, "New")).scalar())
        record = _record(p, "crm_leads", lead)
        token = bind_tenant(a)
        try:
            async with tenant_engine_scope(_app_dsn(p)), tenant_session(a) as db:
                assert await pipeline.record_entry(
                    db, LEADS, record, actor="system:backfill", origin=origin,
                    at=record.created_at - timedelta(days=90))
        finally:
            release_tenant(token)
        await _ok(p, _rep(a), "PATCH", f"/leads/{lead}",
                  {"status_id": _lead_stage(p, a, "Working")})
        (move,) = _moves(p, lead)
        assert move.dwell_seconds // 86400 == days


# ── 10. The migration ───────────────────────────────────────────────────────


def _shape(p: Any) -> dict[str, Any]:
    """The columns, the checks and the indexes of the log, with their ids."""
    return {
        "file": _q(p, "SELECT pg_relation_filenode('crm_status_changes') AS n")[0].n,
        "columns": [tuple(r) for r in _q(
            p, "SELECT column_name, data_type, is_nullable, column_default "
               "FROM information_schema.columns WHERE table_name = 'crm_status_changes' "
               "ORDER BY column_name")],
        "checks": [tuple(r) for r in _q(
            p, "SELECT oid, conname, convalidated, pg_get_constraintdef(oid) FROM pg_constraint "
               "WHERE conrelid = 'crm_status_changes'::regclass ORDER BY conname")],
        "indexes": [tuple(r) for r in _q(
            p, "SELECT i.indexrelid, pg_get_indexdef(i.indexrelid), i.indisvalid FROM pg_index i "
               "WHERE i.indrelid = 'crm_status_changes'::regclass ORDER BY 2")],
        "rls": [tuple(r) for r in _q(
            p, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
               "WHERE oid = 'crm_status_changes'::regclass")],
    }


def _apply(p: Any) -> None:
    """The file, as the runner sends it: one text, outside a transaction."""
    with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.exec_driver_sql(migration().read_text(encoding="utf-8"))
        c.exec_driver_sql("RESET lock_timeout")


@_DB_GATE
class TestTheMigration:

    async def test_it_rewrites_no_row_and_a_second_run_changes_nothing(self, jl) -> None:
        p, a = jl, jl.org_a
        drops = ", ".join(f"DROP COLUMN {c}" for c in NEW_COLUMNS)
        _exec(p, f"ALTER TABLE crm_status_changes {drops}")
        bare = _shape(p)
        assert not any("event" in str(c) for c in (*bare["checks"], *bare["indexes"]))
        for n in range(3):
            _exec(p, "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
                     "from_status, to_status, changed_by, dwell_seconds) VALUES "
                     "(CAST(:o AS uuid), 'deal', gen_random_uuid(), 'A', 'B', 'x', :n)", o=a, n=n)
        _apply(p)
        first = _shape(p)
        assert first["file"] == bare["file"], "a rewrite gives the table a new file"
        assert first["rls"] == bare["rls"] == [(True, True)]
        rows = _log(p, a)
        assert [(r.event, r.from_status, r.to_status) for r in rows] == [("move", "A", "B")] * 3
        assert all(getattr(r, c) is None for r in rows for c in NEW_COLUMNS if c != "event")
        columns = {c[0]: c for c in first["columns"]}
        assert columns["event"] == ("event", "text", "NO", "'move'::text")
        for name, kind in (("pipeline_id", "uuid"), ("from_status_id", "uuid"),
                           ("to_status_id", "uuid"), ("to_kind", "text"), ("origin", "text")):
            assert columns[name] == (name, kind, "YES", None)
        assert [c[2] for c in first["checks"] if c[1] == "crm_status_changes_event"] == [True]
        assert len(first["indexes"]) == len(bare["indexes"]) + 2
        assert all(valid for _oid, _def, valid in first["indexes"])
        _apply(p)
        assert _shape(p) == first, "the same columns, checks and indexes, by id"

    async def test_the_check_takes_the_two_events_only(self, jl) -> None:
        for event in ("moved", "", "ENTERED"):
            with pytest.raises(IntegrityError, match="crm_status_changes_event"):
                _exec(jl, "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
                          "to_status, changed_by, event) VALUES (CAST(:o AS uuid), 'deal', "
                          "gen_random_uuid(), 'B', 'x', :e)", o=jl.org_a, e=event)
