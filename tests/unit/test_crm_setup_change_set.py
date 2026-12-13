"""R7 and R8 fence — the CRM setup as one change set (CRM-SET SET-1a, task 6263).

Spec: ``project-docs/specs/crm_conversational.md`` §15.4 and the SET-1a row of
§15.5. The acceptance, each with its test:

1. One plan of 2 pipelines and 11 stages applies after one card
   (``test_the_tool_shows_one_card_and_then_posts_the_plan`` and
   ``test_one_plan_applies_as_one_set``).
2. Every row of the plan has one ``change_set_id``
   (``test_one_plan_applies_as_one_set``).
3. A forced failure at the 10th change leaves no row and no stage
   (``test_a_failure_at_the_tenth_change_leaves_nothing``).
4. The set Undo removes everything, and a second Undo answers 409
   (``test_the_set_undo_removes_all_and_a_second_undo_is_a_409``). It goes
   newest first (``test_the_set_undo_goes_newest_first``), and a refusal in
   the middle undoes nothing (``test_a_refusal_mid_set_undoes_nothing``).
5. Day 8 answers 410 ``expired``, and a later rename of a new stage answers 409
   ``changed_since`` (two tests).
6. Another org gets 404 on the read and on the Undo
   (``test_another_org_gets_404_on_the_read_and_the_undo``).
7. With the flag off, the routes answer 404 and no run offers the tool (three
   tests).

The R8 part runs through the real ``/crm`` router, against a real Postgres, as
the NON-privileged app role (``_DB_GATE``). The migration (783) is found by its
content, never by its number (R1).
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._crm_fakes import crm_switch_on
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATIONS = _ROOT / "infra" / "postgres"
ORG = "00000000-0000-0000-0000-00000000c5e7"

ADMIN = "admin@crm-set.test"

#: The tables that a test of this file writes, children first.
_TABLES = (
    "crm_change_log", "crm_deals", "crm_leads", "crm_pipeline_stages",
    "crm_lead_pipeline_stages", "crm_pipelines", "crm_deal_statuses", "crm_lead_statuses",
    "crm_settings",
)

#: One plan: 2 pipelines and 11 stages. Four deal stages get a win chance that
#: differs from the stage row, so each logs one ``pipeline_stage`` row.
PLAN: dict[str, Any] = {"pipelines": [
    {"name": "AMC sales", "kind": "deal", "stages": [
        {"name": "Site visit", "probability": 20},
        {"name": "Quote sent", "probability": 40},
        {"name": "Negotiation", "probability": 60},
        {"name": "PO expected", "probability": 80},
        {"name": "Order won", "type": "won", "probability": 100},
        {"name": "Order lost", "type": "lost"},
    ]},
    {"name": "Inbound", "kind": "lead", "stages": [
        {"name": "New enquiry"},
        {"name": "Called"},
        {"name": "Qualified"},
        {"name": "Converted", "type": "won"},
        {"name": "Junk", "type": "lost"},
    ]},
]}
#: 11 stage rows, 2 pipeline rows and 4 win chance rows.
PLAN_ROWS = 17


# ── The static part (no database) ───────────────────────────────────────────


def _migration() -> str:
    found = [
        p for p in sorted(_MIGRATIONS.glob("*.sql"))
        if "ADD COLUMN IF NOT EXISTS change_set_id" in p.read_text(encoding="utf-8")
    ]
    assert len(found) == 1, found
    return found[0].read_text(encoding="utf-8")


def test_the_migration_is_expand_only_and_guards_the_set() -> None:
    """R6: one nullable column and a partial index, and the guard of 341 also
    refuses a change of ``change_set_id``. Mutation: drop the guard line -> red."""
    sql = _migration()
    bare = "\n".join(line.split("--", 1)[0] for line in sql.splitlines())
    assert "ALTER TABLE crm_change_log ADD COLUMN IF NOT EXISTS change_set_id UUID;" in bare
    assert re.search(
        r"CREATE INDEX IF NOT EXISTS \w+\s+ON crm_change_log \(organization_id, change_set_id\)"
        r"\s+WHERE change_set_id IS NOT NULL", bare)
    assert "CREATE OR REPLACE FUNCTION crm_change_log_guard_update()" in bare
    assert "OR NEW.change_set_id IS DISTINCT FROM OLD.change_set_id THEN" in bare
    assert "SET lock_timeout" in bare
    # The ALTER line above holds the whole column: no NOT NULL and no DEFAULT.
    assert not re.search(r"\b(DROP|TRUNCATE|RENAME|SET NOT NULL|SET DEFAULT)\b", bare)


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_setup_change_set.py" in r8_lists.must_run()


def test_the_flag_needs_the_two_pipeline_flags(monkeypatch) -> None:
    """``setup_chat_allowed`` needs the stage editor, and so the pipelines, too.
    Mutation: drop ``stage_edit_allowed`` from it -> red."""
    from acb_common import get_settings
    from acb_common.flag_registry import FlagRegistry
    from gateway.routes.crm import flags

    assert FlagRegistry.model_fields["crm_setup_chat_orgs"].default == ""
    settings = get_settings()
    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(settings, "crm_setup_chat_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "crm_pipelines_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "crm_stage_edit_orgs", "", raising=False)
    assert flags.setup_chat_allowed(ORG) is False
    monkeypatch.setattr(settings, "crm_stage_edit_orgs", "*", raising=False)
    assert flags.setup_chat_allowed(ORG) is True
    monkeypatch.setattr(settings, "crm_setup_chat_orgs", "", raising=False)
    assert flags.setup_chat_allowed(ORG) is False


# ── The chat tool (no database) ─────────────────────────────────────────────


def _agent() -> Any:
    from tests.unit._crm_agent_fakes import load_agent_module

    return load_agent_module("crm_set_1a_agent")


_SET = str(uuid.uuid4())


def _preview(call: dict) -> dict[str, Any]:
    """The answer of ``GET /crm/setup/preview``: each stage as asked, and one
    added lost stage of the org in the lead pipeline."""
    import json

    plan = json.loads(call["params"]["plan"])
    out = []
    for p in plan["pipelines"]:
        stages = [{"name": s["name"], "type": s.get("type") or "open", "source": "new",
                   "probability": s.get("probability")} for s in p["stages"]]
        if p.get("kind") == "lead":
            stages.append({"name": "Not interested", "type": "lost", "source": "added"})
        out.append({"name": p["name"], "kind": p.get("kind", "deal"), "stages": stages,
                    "planned": [f"pin-{p['name']}-{i}" for i in range(len(stages))]})
    return {"pipelines": out}


_SET_ROWS = [
    {"id": str(uuid.uuid4()), "summary": "Made the deal pipeline «AMC sales»",
     "at": "2026-12-12T10:00:01+00:00", "undone_by": None},
    {"id": str(uuid.uuid4()), "summary": "Made the lead pipeline «Inbound»",
     "at": "2026-12-12T10:00:02+00:00", "undone_by": None},
]


def _answer(call: dict) -> Any:
    if call["path"] == "/crm/setup/preview":
        return _preview(call)
    if call["path"] == "/crm/change-history":
        return {"rows": _SET_ROWS, "total": len(_SET_ROWS)}
    if call["path"] == "/crm/setup/apply":
        return {"change_set_id": _SET, "pipelines": [
            {"id": str(uuid.uuid4()), "name": "AMC sales", "kind": "deal", "stages": 6},
            {"id": str(uuid.uuid4()), "name": "Inbound", "kind": "lead", "stages": 5},
        ], "stages": 11, "new_stages": 11, "changes": PLAN_ROWS,
            "undo_until": "2026-12-19T10:00:00+00:00"}
    if call["path"].endswith("/undo"):
        return {"change_set_id": _SET, "undone": 6, "skipped": 11}
    return {}


async def test_the_tool_shows_one_card_and_then_posts_the_plan(monkeypatch) -> None:
    """Acceptance 1: ONE card lists each pipeline and each stage, and only then
    the one POST goes. Mutation: post before the card -> red."""
    import acb_skills.ask_tools as ask_tools

    from tests.unit._crm_agent_fakes import approve, fake_gateway, writes

    module = _agent()
    order: list[str] = []
    calls = fake_gateway(module, monkeypatch, lambda call: (
        order.append(call["method"]), _answer(call))[1])
    cards = approve(monkeypatch)
    stub = ask_tools.request_confirmation

    async def _card(**kwargs: Any) -> bool:
        order.append("card")
        return await stub(**kwargs)

    monkeypatch.setattr(ask_tools, "request_confirmation", _card)
    out = await module.crm_apply_setup(pipelines=[
        {"name": p["name"], "kind": p["kind"], "stages": [
            {"name": s["name"], "type": s.get("type"), "win_chance": s.get("probability")}
            for s in p["stages"]]}
        for p in PLAN["pipelines"]])
    assert order == ["GET", "card", "POST"], order
    assert len(cards) == 1
    context = str(cards[0]["context"])
    for pipeline in PLAN["pipelines"]:
        assert pipeline["name"] in context
        for stage in pipeline["stages"]:
            assert stage["name"] in context, stage
    # Review round 1: the card shows a stage that the CRM adds, and that it stays.
    assert "Not interested" in context and "stays after Undo" in context
    assert [(c["method"], c["path"]) for c in writes(calls)] == [("POST", "/crm/setup/apply")]
    sent = calls[-1]["json"]
    assert [len(p["stages"]) for p in sent["pipelines"]] == [6, 5]
    assert sent["pipelines"][0]["stages"][0] == {"name": "Site visit", "probability": 20}
    # The pins of the preview go back with the apply.
    assert sent["pipelines"][1]["planned"] == [f"pin-Inbound-{i}" for i in range(6)]
    assert _SET in out


async def test_a_declined_card_posts_nothing(monkeypatch) -> None:
    from tests.unit._crm_agent_fakes import deny, fake_gateway, writes

    module = _agent()
    calls = fake_gateway(module, monkeypatch, _answer)
    deny(monkeypatch)
    await module.crm_apply_setup(pipelines=PLAN["pipelines"])
    assert writes(calls) == []


async def test_the_undo_of_a_setup_shows_one_card_and_posts_the_set_undo(monkeypatch) -> None:
    from tests.unit._crm_agent_fakes import approve, fake_gateway, writes

    module = _agent()
    calls = fake_gateway(module, monkeypatch, _answer)
    cards = approve(monkeypatch)
    out = await module.crm_apply_setup(undo_change_set=_SET)
    assert len(cards) == 1
    # Review round 1: the card names what the Undo reverses, read before it.
    assert calls[0]["method"] == "GET" and calls[0]["params"]["change_set"] == _SET
    assert "AMC sales" in str(cards[0]["context"]) and "Inbound" in str(cards[0]["context"])
    assert [(c["method"], c["path"]) for c in writes(calls)] == [
        ("POST", f"/crm/change-history/sets/{_SET}/undo")]
    assert "Undid the setup" in out


async def test_a_lead_status_with_a_win_chance_is_refused_before_the_card(monkeypatch) -> None:
    from tests.unit._crm_agent_fakes import approve, fake_gateway

    module = _agent()
    calls = fake_gateway(module, monkeypatch, _answer)
    cards = approve(monkeypatch)
    out = await module.crm_apply_setup(pipelines=[
        {"name": "Inbound", "kind": "lead", "stages": [{"name": "New", "win_chance": 10}]}])
    assert "Nothing was changed" in out
    assert cards == [] and calls == []


# ── Acceptance 7: no run offers the tool for an org off the flag ────────────


def _own_names(ti: Any, agents: list[Any]) -> set[str]:
    return {ti._tool_name(t) for a in agents for _attr, pool in ti._own_tool_pools(a)
            for t in pool}


def _flags(monkeypatch, setup: str) -> None:
    from acb_common import get_settings

    settings = get_settings()
    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(settings, "crm_pipelines_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "crm_stage_edit_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "crm_setup_chat_orgs", setup, raising=False)


@pytest.mark.parametrize(("listed", "kept"), [("", False), ("*", True)])
async def test_the_run_holds_the_tool_only_for_an_org_on_the_flag(
    monkeypatch, listed: str, kept: bool,
) -> None:
    """Mutation: drop the SETUP_WRITES drop -> the tool stays for a dark org -> red."""
    pytest.importorskip("agent_framework")
    import orchestrator._tool_injection as ti

    async def native() -> str:
        return "native"

    _flags(monkeypatch, listed)
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: ORG)
    monkeypatch.setattr("acb_skills.crm_tools.crm_mode", native)
    agents = _agent().build_agents()
    assert "crm_apply_setup" in _own_names(ti, agents), "non-vacuity"
    await ti._drop_mirror_record_writes(agents)
    names = _own_names(ti, agents)
    assert ("crm_apply_setup" in names) is kept
    assert "crm_create_pipeline" in names, "only the setup tool leaves"


@pytest.mark.parametrize(("listed", "kept"), [("", False), ("*", True)])
async def test_a_pack_build_holds_the_tool_only_for_an_org_on_the_flag(
    monkeypatch, listed: str, kept: bool,
) -> None:
    pytest.importorskip("agent_framework")
    import orchestrator._tool_injection as ti

    _flags(monkeypatch, listed)
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: ORG)
    module = _agent()
    tools, dropped = await ti._drop_pack_mirror_writes(
        [module.crm_apply_setup, module.search_crm], [])
    assert ("crm_apply_setup" in [ti._tool_name(t) for t in tools]) is kept
    assert dropped == ([] if kept else ["crm_apply_setup"])


def test_a_run_with_no_org_holds_no_tool(monkeypatch) -> None:
    import orchestrator._tool_injection as ti

    _flags(monkeypatch, "*")
    monkeypatch.setattr(ti, "_run_org_or_none", lambda: None)
    assert ti._crm_setup_chat_open() is False


# ── The database tests (R8) ─────────────────────────────────────────────────


def _principal(email: str, org: str, *perms: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE, access=build_access(list(perms)),
        organization_id=org,
    )


def _admin(org: str) -> Any:
    return _principal(ADMIN, org, "feature:crm", "admin:access:manage")


async def _call(p: Any, user: Any, method: str, path: str, body: dict | None = None) -> Any:
    """One request through the real ``/crm`` router. The tenant comes from the user."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import crm as crm_package

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(crm_package.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        url = p.app_url.render_as_string(hide_password=False)
        async with (
            tenant_engine_scope(url),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://crm.test",
            ) as client,
        ):
            return await client.request(method, path, json=body)
    finally:
        release_tenant(scope)


def _purge(p: Any) -> None:
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            for table in _TABLES:
                if table == "crm_lead_pipeline_stages":
                    c.execute(text(
                        "DELETE FROM crm_lead_pipeline_stages WHERE pipeline_id IN ("
                        "SELECT id FROM crm_pipelines WHERE organization_id = CAST(:o AS uuid))"),
                        {"o": org})
                    continue
                c.execute(text(
                    f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"), {"o": org})


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 — a fixture
    _flags(monkeypatch, "*")
    _purge(promoted)
    for org in (promoted.org_a, promoted.org_b):
        with promoted.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO crm_settings (organization_id, mode, access) "
                "VALUES (CAST(:o AS uuid), 'native', 'admins') ON CONFLICT (organization_id) "
                "DO UPDATE SET mode = EXCLUDED.mode, access = EXCLUDED.access"), {"o": org})
    yield promoted
    _purge(promoted)


def _count(p: Any, sql: str, **kw: Any) -> int:
    with p.admin_engine.begin() as c:
        return int(c.execute(text(sql), kw).scalar() or 0)


def _org_counts(p: Any, org: str) -> dict[str, int]:
    return {
        table: _count(p, f"SELECT count(*) FROM {table} WHERE organization_id = CAST(:o AS uuid)",
                      o=org)
        for table in ("crm_change_log", "crm_pipelines", "crm_deal_statuses",
                      "crm_lead_statuses")
    }


async def _apply(p: Any) -> dict[str, Any]:
    r = await _call(p, _admin(p.org_a), "POST", "/crm/setup/apply", PLAN)
    assert r.status_code == 201, r.text
    return r.json()


@_DB_GATE
async def test_one_plan_applies_as_one_set(ns, app_engine) -> None:  # noqa: F811
    """Acceptance 1 and 2: 2 pipelines and 11 stages, and each row of the plan
    holds the one set id. Mutation: drop the set id from the INSERT -> red."""
    out = await _apply(ns)
    set_id = out["change_set_id"]
    assert [p["stages"] for p in out["pipelines"]] == [6, 5]
    assert out["stages"] == 11 and out["new_stages"] == 11
    assert out["changes"] == PLAN_ROWS
    with ns.admin_engine.begin() as c:
        rows = c.execute(text(
            "SELECT change_set_id, at FROM crm_change_log "
            "WHERE organization_id = CAST(:o AS uuid) ORDER BY at"), {"o": ns.org_a}).fetchall()
    assert len(rows) == PLAN_ROWS
    assert {str(r.change_set_id) for r in rows} == {set_id}
    assert len({r.at for r in rows}) == PLAN_ROWS, "each row keeps its own time and order"
    until = datetime.fromisoformat(out["undo_until"])
    assert until == rows[0].at + timedelta(days=7)
    # The read of the set, through the route, as the app role.
    r = await _call(ns, _admin(ns.org_a), "GET", f"/crm/change-history?change_set={set_id}")
    assert r.status_code == 200, r.text
    assert r.json()["total"] == PLAN_ROWS
    assert {row["change_set_id"] for row in r.json()["rows"]} == {set_id}


@_DB_GATE
async def test_a_failure_at_the_tenth_change_leaves_nothing(ns, monkeypatch, app_engine) -> None:  # noqa: F811
    """Acceptance 3: the 10th change raises, and the apply leaves no row, no
    pipeline and no stage. Mutation: commit each pipeline on its own -> red."""
    from gateway.routes.crm import admin, change_log, pipelines

    seen = {"n": 0}
    real = change_log.log_change

    async def counted(*args: Any, **kwargs: Any) -> str:
        seen["n"] += 1
        if seen["n"] == 10:
            raise RuntimeError("forced failure at the 10th change")
        return await real(*args, **kwargs)

    monkeypatch.setattr(admin, "log_change", counted)
    monkeypatch.setattr(pipelines, "log_change", counted)
    before = _org_counts(ns, ns.org_a)
    with pytest.raises(RuntimeError, match="10th change"):
        await _call(ns, _admin(ns.org_a), "POST", "/crm/setup/apply", PLAN)
    assert seen["n"] == 10
    assert _org_counts(ns, ns.org_a) == before
    assert before["crm_change_log"] == 0 and before["crm_deal_statuses"] == 0


@_DB_GATE
async def test_the_set_undo_removes_all_and_a_second_undo_is_a_409(ns, app_engine) -> None:  # noqa: F811
    """Acceptance 4. Mutation: skip a row of the set -> a stage stays -> red."""
    before = _org_counts(ns, ns.org_a)
    out = await _apply(ns)
    set_id = out["change_set_id"]
    r = await _call(ns, _admin(ns.org_a), "POST", f"/crm/change-history/sets/{set_id}/undo")
    assert r.status_code == 200, r.text
    assert r.json()["undone"] + r.json()["skipped"] == PLAN_ROWS
    after = _org_counts(ns, ns.org_a)
    for table in ("crm_pipelines", "crm_deal_statuses", "crm_lead_statuses"):
        assert after[table] == before[table], table
    assert _count(ns, "SELECT count(*) FROM crm_change_log WHERE change_set_id = CAST(:s AS uuid) "
                      "AND undone_by IS NULL", s=set_id) == 0
    again = await _call(ns, _admin(ns.org_a), "POST", f"/crm/change-history/sets/{set_id}/undo")
    assert again.status_code == 409, again.text
    assert again.json()["detail"]["code"] == "already_undone"


def _wrap_undo(monkeypatch: Any, on_call: Any) -> None:
    """Wrap the Undo function of each area. *on_call* sees each logged row
    before its Undo runs, and may raise."""
    from gateway.routes.crm import change_log

    wrapped = {}
    for area, fn in change_log._UNDO.items():
        async def undo(db: Any, user: Any, logged: Any, _fn: Any = fn) -> Any:
            on_call(logged)
            return await _fn(db, user, logged)
        wrapped[area] = undo
    monkeypatch.setattr(change_log, "_UNDO", wrapped)


@_DB_GATE
async def test_the_set_undo_goes_newest_first(ns, monkeypatch, app_engine) -> None:  # noqa: F811
    """The set Undo calls the Undo of each row in the reverse order of the
    apply. Mutation: order the rows of the set by ``at`` ASC -> red."""
    out = await _apply(ns)
    called: list[str] = []
    _wrap_undo(monkeypatch, lambda logged: called.append(logged.id))
    r = await _call(ns, _admin(ns.org_a), "POST",
                    f"/crm/change-history/sets/{out['change_set_id']}/undo")
    assert r.status_code == 200, r.text
    assert len(called) == r.json()["undone"] >= 2
    with ns.admin_engine.begin() as c:
        at = {str(row.id): row.at for row in c.execute(text(
            "SELECT id, at FROM crm_change_log WHERE change_set_id = CAST(:s AS uuid)"),
            {"s": out["change_set_id"]}).fetchall()}
    times = [at[i] for i in called]
    assert times == sorted(times, reverse=True), "newest first"
    assert len(set(times)) == len(times)


@_DB_GATE
async def test_a_refusal_mid_set_undoes_nothing(ns, monkeypatch, app_engine) -> None:  # noqa: F811
    """All or nothing: the Undo of the 3rd row refuses, and the set keeps every
    pipeline, stage and open row. Mutation: commit each row's Undo -> red."""
    from fastapi import HTTPException

    out = await _apply(ns)
    after_apply = _org_counts(ns, ns.org_a)
    seen = {"n": 0}

    def refuse_third(logged: Any) -> None:
        seen["n"] += 1
        if seen["n"] == 3:
            raise HTTPException(status_code=409, detail={
                "code": "in_use", "message": "forced refusal at the 3rd row"})

    _wrap_undo(monkeypatch, refuse_third)
    r = await _call(ns, _admin(ns.org_a), "POST",
                    f"/crm/change-history/sets/{out['change_set_id']}/undo")
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "in_use"
    assert r.json()["detail"]["change"]["id"]
    assert seen["n"] == 3
    assert _org_counts(ns, ns.org_a) == after_apply
    assert _count(ns, "SELECT count(*) FROM crm_change_log WHERE change_set_id = "
                      "CAST(:s AS uuid) AND undone_by IS NULL",
                  s=out["change_set_id"]) == PLAN_ROWS


# ── Review round 1: the preview, the pins and a pipeline undone alone ──────

#: A second plan, after PLAN: "Quote sent" and the closing stages are in the CRM.
RENEWALS: dict[str, Any] = {"pipelines": [
    {"name": "Renewals", "kind": "deal", "stages": [
        {"name": "Renewal due"}, {"name": "Quote sent"}]},
]}


async def _preview_call(p: Any, plan: dict[str, Any]) -> Any:
    import json
    from urllib.parse import quote

    return await _call(p, _admin(p.org_a), "GET",
                       f"/crm/setup/preview?plan={quote(json.dumps(plan))}")


@_DB_GATE
async def test_the_preview_shows_each_stage_and_writes_nothing(ns, app_engine) -> None:  # noqa: F811
    """The card shows what Apply makes: a reused stage and an added closing
    stage say so. Mutation: commit the dry run -> the counts move -> red."""
    await _apply(ns)
    before = _org_counts(ns, ns.org_a)
    r = await _preview_call(ns, RENEWALS)
    assert r.status_code == 200, r.text
    assert _org_counts(ns, ns.org_a) == before
    (pipeline,) = r.json()["pipelines"]
    sources = {s["name"]: s["source"] for s in pipeline["stages"]}
    assert sources["Renewal due"] == "new"
    assert sources["Quote sent"] == "existing"
    assert len(pipeline["stages"]) > 2, "the CRM adds a won and a lost stage"
    assert set(sources.values()) - {"new"}, sources
    assert len(pipeline["planned"]) == len(pipeline["stages"])
    # The pins of the card make the apply. It makes what the preview showed.
    body = {"pipelines": [{**RENEWALS["pipelines"][0], "planned": pipeline["planned"]}]}
    r = await _call(ns, _admin(ns.org_a), "POST", "/crm/setup/apply", body)
    assert r.status_code == 201, r.text
    assert r.json()["pipelines"][0]["stages"] == len(pipeline["stages"])


@_DB_GATE
async def test_a_plan_that_moved_after_the_card_is_a_409_and_writes_nothing(ns, app_engine) -> None:  # noqa: F811
    """A rename between the card and Apply changes the plan: 409
    ``plan_changed``. Mutation: drop the pin check -> 201 -> red."""
    await _apply(ns)
    r = await _preview_call(ns, RENEWALS)
    assert r.status_code == 200, r.text
    pins = r.json()["pipelines"][0]["planned"]
    stage = _one_id(ns, "SELECT id FROM crm_deal_statuses WHERE organization_id = "
                        "CAST(:o AS uuid) AND name = 'Quote sent'", o=ns.org_a)
    r = await _call(ns, _admin(ns.org_a), "PATCH", f"/crm/statuses/deal/{stage}",
                    {"name": "Proposal sent"})
    assert r.status_code == 200, r.text
    before = _org_counts(ns, ns.org_a)
    body = {"pipelines": [{**RENEWALS["pipelines"][0], "planned": pins}]}
    r = await _call(ns, _admin(ns.org_a), "POST", "/crm/setup/apply", body)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "plan_changed"
    assert _org_counts(ns, ns.org_a) == before


@_DB_GATE
async def test_a_clash_between_two_pipelines_of_one_plan_is_refused_before_the_card(
    ns, app_engine,  # noqa: F811
) -> None:
    """Pipeline A makes "Signed" as won, and B names it open. The preview runs
    the whole apply, so it refuses before any card. Mutation: plan each
    pipeline against the state before the apply only -> 200 -> red."""
    clash = {"pipelines": [
        {"name": "Projects", "stages": [{"name": "Talk"}, {"name": "Signed", "type": "won"}]},
        {"name": "Service", "stages": [{"name": "Signed", "type": "open"}, {"name": "Visit"}]},
    ]}
    before = _org_counts(ns, ns.org_a)
    r = await _preview_call(ns, clash)
    assert r.status_code == 422, r.text
    assert _org_counts(ns, ns.org_a) == before


@_DB_GATE
async def test_a_pipeline_undone_alone_does_not_block_the_set_undo(ns, app_engine) -> None:  # noqa: F811
    """The member undoes one pipeline of the set in Change history. The set
    Undo then skips its win chance rows and undoes the rest. Mutation: drop
    ``_pipeline_undone`` -> 409 ``gone`` -> red."""
    out = await _apply(ns)
    set_id = out["change_set_id"]
    with ns.admin_engine.begin() as c:
        row = str(c.execute(text(
            "SELECT id FROM crm_change_log WHERE change_set_id = CAST(:s AS uuid) "
            "AND area = 'pipeline' ORDER BY at LIMIT 1"), {"s": set_id}).scalar_one())
    r = await _call(ns, _admin(ns.org_a), "POST", f"/crm/change-history/{row}/undo")
    assert r.status_code == 200, r.text
    r = await _call(ns, _admin(ns.org_a), "POST", f"/crm/change-history/sets/{set_id}/undo")
    assert r.status_code == 200, r.text
    assert _count(ns, "SELECT count(*) FROM crm_pipelines WHERE organization_id = "
                      "CAST(:o AS uuid) AND name IN ('AMC sales', 'Inbound')", o=ns.org_a) == 0
    # Review round 2: each row of the set is closed, so a second Undo is a 409.
    assert _count(ns, "SELECT count(*) FROM crm_change_log WHERE change_set_id = "
                      "CAST(:s AS uuid) AND undone_by IS NULL", s=set_id) == 0
    again = await _call(ns, _admin(ns.org_a), "POST",
                        f"/crm/change-history/sets/{set_id}/undo")
    assert again.status_code == 409, again.text
    assert again.json()["detail"]["code"] == "already_undone"


@_DB_GATE
async def test_the_route_takes_the_page_that_the_undo_card_reads(ns, app_engine) -> None:  # noqa: F811
    """Review round 2: the tool read the set with a page of 200, and the route
    takes at most 100, so each Undo from the chat was a 422. This sends the
    query of the tool to the real route. Mutation: a page of 200 -> 422 -> red."""
    module = _agent()
    out = await _apply(ns)
    r = await _call(ns, _admin(ns.org_a), "GET", (
        f"/crm/change-history?change_set={out['change_set_id']}"
        f"&page=1&page_size={module._SETUP_READ_PAGE}"))
    assert r.status_code == 200, r.text
    assert r.json()["total"] == PLAN_ROWS
    assert len(r.json()["rows"]) == PLAN_ROWS


@_DB_GATE
async def test_day_8_answers_410_expired(ns, monkeypatch, app_engine) -> None:  # noqa: F811
    """Acceptance 5a. The test replaces the clock, because the guard of 341
    refuses a change of ``at``. Mutation: drop the time check -> red."""
    from gateway.routes.crm import change_log

    out = await _apply(ns)
    real = change_log.undo_clock
    monkeypatch.setattr(change_log, "undo_clock", lambda: real() + timedelta(days=8))
    r = await _call(ns, _admin(ns.org_a), "POST",
                    f"/crm/change-history/sets/{out['change_set_id']}/undo")
    assert r.status_code == 410, r.text
    assert r.json()["detail"]["code"] == "expired"
    assert _count(ns, "SELECT count(*) FROM crm_pipelines WHERE organization_id = CAST(:o AS uuid)",
                  o=ns.org_a) == 2


@_DB_GATE
async def test_a_later_rename_of_a_new_stage_answers_409_changed_since(ns, app_engine) -> None:  # noqa: F811
    """Acceptance 5b. Without the check, the Undo of the pipeline would delete
    the renamed stage. Mutation: drop the check of newer rows -> red."""
    out = await _apply(ns)
    stage = _one_id(ns, "SELECT id FROM crm_deal_statuses WHERE organization_id = "
                        "CAST(:o AS uuid) AND name = 'Quote sent'", o=ns.org_a)
    r = await _call(ns, _admin(ns.org_a), "PATCH", f"/crm/statuses/deal/{stage}",
                    {"name": "Proposal sent"})
    assert r.status_code == 200, r.text
    r = await _call(ns, _admin(ns.org_a), "POST",
                    f"/crm/change-history/sets/{out['change_set_id']}/undo")
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "changed_since"
    assert _count(ns, "SELECT count(*) FROM crm_deal_statuses WHERE id = CAST(:s AS uuid) "
                      "AND name = 'Proposal sent'", s=stage) == 1
    assert _count(ns, "SELECT count(*) FROM crm_change_log WHERE change_set_id = "
                      "CAST(:s AS uuid) AND undone_by IS NOT NULL",
                  s=out["change_set_id"]) == 0


def _one_id(p: Any, sql: str, **kw: Any) -> str:
    with p.admin_engine.begin() as c:
        return str(c.execute(text(sql), kw).scalar_one())


@_DB_GATE
async def test_another_org_gets_404_on_the_read_and_the_undo(ns, app_engine) -> None:  # noqa: F811
    """Acceptance 6 (R5). Org B names the set of org A, and FORCE RLS hides each
    row. Mutation: read the set with no org binding -> red."""
    out = await _apply(ns)
    set_id = out["change_set_id"]
    other = _admin(ns.org_b)
    r = await _call(ns, other, "GET", f"/crm/change-history?change_set={set_id}")
    assert r.status_code == 404, r.text
    r = await _call(ns, other, "POST", f"/crm/change-history/sets/{set_id}/undo")
    assert r.status_code == 404, r.text
    assert _count(ns, "SELECT count(*) FROM crm_change_log WHERE change_set_id = "
                      "CAST(:s AS uuid) AND undone_by IS NULL", s=set_id) == PLAN_ROWS
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": ns.org_b})
        assert c.execute(text(
            "SELECT count(*) FROM crm_change_log WHERE change_set_id = CAST(:s AS uuid)"),
            {"s": set_id}).scalar() == 0


@_DB_GATE
async def test_with_the_flag_off_each_route_answers_404(ns, monkeypatch, app_engine) -> None:  # noqa: F811
    """Acceptance 7. Mutation: drop the flag dependency of the apply -> red."""
    out = await _apply(ns)
    _flags(monkeypatch, "")
    admin = _admin(ns.org_a)
    r = await _call(ns, admin, "POST", "/crm/setup/apply", PLAN)
    assert r.status_code == 404, r.text
    r = await _call(ns, admin, "POST", f"/crm/change-history/sets/{out['change_set_id']}/undo")
    assert r.status_code == 404, r.text
    r = await _call(ns, admin, "GET", f"/crm/change-history?change_set={out['change_set_id']}")
    assert r.status_code == 404, r.text
    assert _count(ns, "SELECT count(*) FROM crm_pipelines WHERE organization_id = "
                      "CAST(:o AS uuid)", o=ns.org_a) == 2


@_DB_GATE
async def test_the_guard_refuses_a_change_of_the_set_id(ns, app_engine) -> None:  # noqa: F811
    """Migration 783: a row never leaves its set, for each role, the owner too."""
    await _apply(ns)
    for engine in (app_engine, ns.admin_engine):
        with pytest.raises(Exception, match="never changes"), engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": ns.org_a})
            c.execute(text(
                "UPDATE crm_change_log SET change_set_id = gen_random_uuid() "
                "WHERE organization_id = CAST(:o AS uuid)"), {"o": ns.org_a})


@_DB_GATE
async def test_a_plan_with_a_lead_win_chance_is_a_422_and_writes_nothing(ns, app_engine) -> None:  # noqa: F811
    bad = {"pipelines": [{"name": "Inbound", "kind": "lead", "stages": [
        {"name": "New", "probability": 10}, {"name": "Converted", "type": "won"}]}]}
    r = await _call(ns, _admin(ns.org_a), "POST", "/crm/setup/apply", bad)
    assert r.status_code == 422, r.text
    assert _org_counts(ns, ns.org_a)["crm_change_log"] == 0
