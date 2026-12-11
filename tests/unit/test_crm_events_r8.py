"""R8 — the CRM events of a lead and a deal (CRX rung 4b, task 6060).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4b. H2, CRM events". Code:
``gateway/core_events.py``, ``gateway/routes/crm/record_events.py`` and the
five write paths. The hermetic half is ``test_crm_events.py``.

What this proves against a REAL Postgres, as the role with no BYPASSRLS,
through the real ``/crm`` router and the real form door, with two orgs. The
flag ``CORE_EVENTS_ORGS`` lists org A and not org B. The journey-log flag is
OFF in every case. A recording sink on the one bus notes the topic, the
payload and the tenant that was bound when the event went out.

1. Each path emits ONCE, after the commit, with org A bound: a new lead, a new
   deal, a conversion, a lead form and a deal form.
2. A move emits ``stage_changed``. A move into Won or Lost emits ``won`` or
   ``lost`` after it. A save with no new stage emits nothing. A deal that is
   reopened and won again emits again.
3. A write that rolls back emits nothing, and its row is gone.
4. Org B, off the flag, emits nothing. A Mirror org emits nothing.
5. The payload holds ids only.

The cross-org half (a workflow of org B never hears an event of org A) is in
``test_workflows_triggers_r8.py``. Without the database every test here
SKIPS, and the run reads green. A skip is not a pass.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings  # noqa: E402
from acb_common.db import current_tenant  # noqa: E402
from gateway import core_events  # noqa: E402
from ingestion import event_hooks  # noqa: E402

from tests.unit import _r8_lists as r8_lists  # noqa: E402
from tests.unit.test_crm_forms_r8 import _call, _exec, _q, _rep, _set_mode  # noqa: E402
from tests.unit.test_crm_journey_log_r8 import (  # noqa: E402,F401 — fixtures and helpers
    ADA,
    _deal,
    _lead,
    _lead_pipe,
    _move,
    _ok,
)
from tests.unit.test_crm_public_form_deal import ASHA as DEAL_ASHA  # noqa: E402
from tests.unit.test_crm_public_form_deal import _form as _deal_form  # noqa: E402
from tests.unit.test_crm_public_form_deal import deal_ns  # noqa: E402,F401 — a fixture
from tests.unit.test_crm_public_form_r8 import _form, _submit, ns  # noqa: E402,F401 — fixtures
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402,F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)


@pytest.fixture
def ev(deal_ns, monkeypatch):  # noqa: F811 — a fixture
    """The deal suite of two orgs. ``CORE_EVENTS_ORGS`` lists org A. The
    journey-log flag is off. A sink on the bus records ``(topic, payload,
    tenant)``. A lost stage and a lost reason are in org A."""
    p = deal_ns
    monkeypatch.setattr(get_settings(), "core_events_orgs", p.org_a, raising=False)
    monkeypatch.setattr(get_settings(), "crm_journey_log_orgs", "", raising=False)
    monkeypatch.setattr(core_events, "get_settings", lambda: get_settings())
    got: list[tuple[str, dict[str, Any], str | None]] = []

    async def _sink(source: str, event_type: str, payload: dict[str, Any]) -> None:
        assert source == "crm"
        got.append((event_type, payload, current_tenant()))

    event_hooks.clear_event_sinks()
    event_hooks.register_event_sink(_sink)
    p.events = got
    ids = p.deal[p.org_a]
    ids["lost"] = str(_exec(p, "INSERT INTO crm_deal_statuses (organization_id, name, position, "
                               "type, probability) VALUES (CAST(:o AS uuid), 'Lost ev', 3, 'lost', 0) "
                               "RETURNING id", o=p.org_a).scalar())
    _exec(p, "INSERT INTO crm_pipeline_stages (organization_id, pipeline_id, status_id, position) "
             "VALUES (CAST(:o AS uuid), CAST(:pl AS uuid), CAST(:s AS uuid), 3)",
          o=p.org_a, pl=ids["sales"], s=ids["lost"])
    p.reason = str(_exec(p, "INSERT INTO crm_lost_reasons (organization_id, label, position) "
                            "VALUES (CAST(:o AS uuid), 'Price ev', 0) RETURNING id",
                         o=p.org_a).scalar())
    yield p
    event_hooks.clear_event_sinks()
    _exec(p, "DELETE FROM crm_lost_reasons WHERE organization_id = CAST(:o AS uuid)", o=p.org_a)


def _topics(p: Any) -> list[str]:
    return [t for t, _, _ in p.events]


def _forget(p: Any) -> None:
    p.events.clear()


def _check_payload(p: Any, org: str, topic: str, payload: dict[str, Any], tenant: Any) -> None:
    assert tenant == org, "the bound tenant when the event went out"
    assert payload["organization_id"] == org
    keys = {"record_id", "pipeline_id", "actor_kind", "organization_id"}
    keys |= {"stage_id"} if topic.endswith("created") else {"from_stage_id", "to_stage_id"}
    assert set(payload) == keys
    assert not {"name", "email", "amount", "lead_name", "phone"} & set(payload)


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_events_r8.py" in r8_lists.must_run()


# ── 1. Each path emits once ─────────────────────────────────────────────────


@_DB_GATE
class TestEachPathEmitsOnce:

    async def test_a_new_lead_and_a_new_deal(self, ev) -> None:
        p, a = ev, ev.org_a
        lead = await _lead(p, a)
        ((topic, payload, tenant),) = p.events
        assert topic == "crm.lead.created" and payload["record_id"] == lead["id"]
        assert payload["actor_kind"] == "member" and payload["pipeline_id"] is None
        _check_payload(p, a, topic, payload, tenant)
        _forget(p)
        deal = await _deal(p, a)
        ((topic, payload, tenant),) = p.events
        assert topic == "crm.deal.created" and payload["record_id"] == deal["id"]
        assert payload["pipeline_id"] == p.deal[a]["sales"]
        assert payload["stage_id"] == deal["status_id"]
        _check_payload(p, a, topic, payload, tenant)

    async def test_a_conversion_emits_the_deal_and_no_lead_event(self, ev) -> None:
        p, a = ev, ev.org_a
        lead = await _lead(p, a)
        _forget(p)
        made = await _ok(p, _rep(a), "POST", f"/leads/{lead['id']}/convert", {})
        ((topic, payload, tenant),) = p.events
        assert topic == "crm.deal.created" and payload["record_id"] == made["deal"]["id"]
        _check_payload(p, a, topic, payload, tenant)

    async def test_a_lead_form_emits_the_lead_and_then_the_form(self, ev) -> None:
        p, a = ev, ev.org_a
        pipe = _lead_pipe(p, a)
        form = await _form(p, a, lead_pipeline_id=pipe)
        assert (await _submit(p, form, dict(ADA))).status_code == 200
        assert _topics(p) == ["crm.lead.created", "crm.form.submitted"]
        (topic, payload, tenant), _ = p.events
        lead = _q(p, "SELECT * FROM crm_leads WHERE organization_id = CAST(:o AS uuid)", o=a)[0]
        assert payload["record_id"] == str(lead.id) and payload["actor_kind"] == "form"
        assert payload["pipeline_id"] == pipe and payload["stage_id"] == str(lead.status_id)
        _check_payload(p, a, topic, payload, tenant)

    async def test_a_deal_form_emits_the_deal_and_then_the_form(self, ev) -> None:
        p, a = ev, ev.org_a
        form = await _deal_form(p, a)
        assert (await _submit(p, form, dict(DEAL_ASHA))).status_code == 200
        assert _topics(p) == ["crm.deal.created", "crm.form.submitted"]
        (topic, payload, tenant), _ = p.events
        deal = _q(p, "SELECT * FROM crm_deals WHERE organization_id = CAST(:o AS uuid)", o=a)[0]
        assert payload["record_id"] == str(deal.id) and payload["actor_kind"] == "form"
        assert payload["stage_id"] == p.deal[a]["qual"]
        _check_payload(p, a, topic, payload, tenant)

    async def test_a_form_post_that_links_a_lead_makes_no_new_lead_event(self, ev) -> None:
        p, a = ev, ev.org_a
        form = await _form(p, a)
        assert (await _submit(p, form, dict(ADA))).status_code == 200
        _forget(p)
        assert (await _submit(p, form, {**ADA, "message": "again, other words"})).status_code == 200
        assert "crm.lead.created" not in _topics(p), "a linked lead is no new lead"


# ── 2. The moves ────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheMoves:

    async def test_a_move_a_won_move_a_plain_save_and_a_won_again(self, ev) -> None:
        p, a = ev, ev.org_a
        deal = await _deal(p, a)
        ids = p.deal[a]
        _forget(p)
        await _move(p, a, deal["id"], "qual")
        ((topic, payload, tenant),) = p.events
        assert topic == "crm.deal.stage_changed"
        assert (payload["from_stage_id"], payload["to_stage_id"]) == (ids["new"], ids["qual"])
        assert payload["pipeline_id"] == ids["sales"]
        _check_payload(p, a, topic, payload, tenant)
        _forget(p)
        await _ok(p, _rep(a), "PATCH", f"/deals/{deal['id']}", {"next_step": "call"})
        await _ok(p, _rep(a), "PATCH", f"/deals/{deal['id']}", {"status_id": ids["qual"]})
        assert p.events == [], "a save that changes no stage emits nothing"
        await _move(p, a, deal["id"], "won")
        assert _topics(p) == ["crm.deal.stage_changed", "crm.deal.won"]
        _forget(p)
        await _move(p, a, deal["id"], "new")
        assert _topics(p) == ["crm.deal.stage_changed"], "reopened"
        _forget(p)
        await _move(p, a, deal["id"], "won")
        assert _topics(p) == ["crm.deal.stage_changed", "crm.deal.won"], "won again"

    async def test_a_move_into_a_lost_stage_emits_lost(self, ev) -> None:
        p, a = ev, ev.org_a
        deal = await _deal(p, a)
        _forget(p)
        await _ok(p, _rep(a), "PATCH", f"/deals/{deal['id']}",
                  {"status_id": p.deal[a]["lost"], "lost_reason_id": p.reason})
        assert _topics(p) == ["crm.deal.stage_changed", "crm.deal.lost"]

    async def test_a_lead_move_emits_nothing(self, ev) -> None:
        p, a = ev, ev.org_a
        lead = await _lead(p, a)
        _forget(p)
        stage = _q(p, "SELECT id FROM crm_lead_statuses WHERE organization_id = CAST(:o AS uuid) "
                      "AND id <> CAST(:s AS uuid) AND type NOT IN ('lost', 'won') LIMIT 1", o=a, s=lead["status_id"])[0].id
        await _ok(p, _rep(a), "PATCH", f"/leads/{lead['id']}", {"status_id": str(stage)})
        assert p.events == []

    async def test_a_move_that_changes_the_pipeline_names_the_new_pipeline(self, ev) -> None:
        p, a = ev, ev.org_a
        deal = await _deal(p, a)
        _forget(p)
        ids = p.deal[a]
        await _ok(p, _rep(a), "PATCH", f"/deals/{deal['id']}",
                  {"pipeline_id": ids["events"], "status_id": ids["intro"]})
        ((topic, payload, _),) = p.events
        assert topic == "crm.deal.stage_changed" and payload["pipeline_id"] == ids["events"]


# ── 3. A rollback emits nothing ─────────────────────────────────────────────


@_DB_GATE
class TestARollbackEmitsNothing:

    async def test_a_create_that_rolls_back(self, ev, monkeypatch) -> None:
        from gateway.routes.crm import records

        p, a = ev, ev.org_a

        def _boom(*_: Any, **__: Any) -> Any:
            raise RuntimeError("after the note, before the commit")

        monkeypatch.setattr(records, "row_to_dict", _boom)
        before = _q(p, "SELECT count(*) AS n FROM crm_deals WHERE organization_id = "
                       "CAST(:o AS uuid)", o=a)[0].n
        with pytest.raises(RuntimeError):
            await records.create_record(records.DEALS, records.DealIn(name="Gone"),
                                        _rep(a))
        assert p.events == []
        assert _q(p, "SELECT count(*) AS n FROM crm_deals WHERE organization_id = "
                     "CAST(:o AS uuid)", o=a)[0].n == before

    async def test_a_move_that_rolls_back(self, ev, monkeypatch) -> None:
        from gateway.routes.crm import records

        p, a = ev, ev.org_a
        deal = await _deal(p, a)
        _forget(p)

        async def _boom(*_: Any, **__: Any) -> Any:
            raise RuntimeError("after the note, before the commit")

        monkeypatch.setattr(records, "update_row", _boom)
        with pytest.raises(RuntimeError):
            await records.patch_record(records.DEALS, deal["id"],
                                       records.DealIn(status_id=p.deal[a]["won"]), _rep(a))
        assert p.events == []
        row = _q(p, "SELECT status_id FROM crm_deals WHERE id = CAST(:d AS uuid)", d=deal["id"])[0]
        assert str(row.status_id) == deal["status_id"], "the move rolled back"


# ── 4. Org B and a Mirror org ───────────────────────────────────────────────


@_DB_GATE
class TestOtherOrgs:

    async def test_an_org_off_the_flag_emits_nothing(self, ev) -> None:
        p, b = ev, ev.org_b
        deal = await _deal(p, b)
        await _lead(p, b)
        await _move(p, b, deal["id"], "won")
        assert p.events == []

    async def test_a_mirror_org_emits_nothing(self, ev) -> None:
        p, a = ev, ev.org_a
        lead = await _lead(p, a)
        _forget(p)
        _set_mode(p, a, "mirror")
        res = await _call(p, _rep(a), "POST", "/leads", dict(ADA))
        assert res.status_code == 409 and p.events == []
        # The thank-you of a form of a Mirror org reads Mirror, and sends none.
        assert lead["id"]
        await core_events._emit_form_record("lead", lead["id"])
        assert p.events == []
