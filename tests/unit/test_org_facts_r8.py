"""R8 — the org-facts seam on a real Postgres (WS-53 CRM-Q32-5 item 6).

Spec: ``project-docs/specs/crm_platform.md`` §18.14.4.

As the non-privileged role of the phase-4 rehearsal, with the seed of
``test_crm_questions_r8.py``. Two orgs with different modules and plans:

* each reads only its own facts, through ``GET /org/facts`` and through the
  agent tool ``org_facts``, which reads the route as the member;
* a member that the CRM access rule does not admit reads no CRM fact;
* an org outside ``CRM_QUESTIONS_ORGS`` reads no CRM fact;
* the CRM facts block of a run reads the facts of the member's own org.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import Request
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_questions_r8 import (  # noqa: F401
    _user,
    q_env,
    seed_a,
    seed_b,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# Without the gate the suite ERRORS where no ladder URL is set (deploy.yml).
pytestmark = _DB_GATE


def _app(users: dict[str, Any]) -> Any:
    """The org-facts router, with the member of each ``X-User-Email``."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI
    from gateway.routes.org_facts import router

    async def _caller(request: Request) -> Any:
        user = users[request.headers.get("x-user-email", "")]
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = _caller
    return app


async def facts_of(p: Any, user: Any, query: str = "?app=crm") -> Any:
    import httpx
    from acb_common.db import clear_tenant, release_tenant

    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(p.app_url.render_as_string(hide_password=False)),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=_app({user.email: user})),
                              base_url="http://gw.test") as client,
        ):
            return await client.get(f"/org/facts{query}", headers={"X-User-Email": user.email})
    finally:
        release_tenant(scope)


async def through_the_tool(p: Any, user: Any, monkeypatch: Any, fn: Any) -> Any:
    """Run *fn* (a coroutine factory) with the tool transport pointed at the
    real route, as *user*."""
    import httpx
    from acb_common.db import clear_tenant, release_tenant
    from acb_skills import crm_tools

    app = _app({user.email: user})
    real = httpx.AsyncClient

    def client(*args: Any, **kwargs: Any) -> Any:
        return real(transport=httpx.ASGITransport(app=app), base_url="http://gw.test")

    monkeypatch.setattr(crm_tools.httpx, "AsyncClient", client)
    monkeypatch.setattr(crm_tools, "_current_user_email", lambda: user.email)
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            return await fn()
    finally:
        release_tenant(scope)
        monkeypatch.setattr(crm_tools.httpx, "AsyncClient", real)


def _org_b_member(org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email="b-admin@crm-q32-r8.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:crm", "admin:access:manage"]),
                       organization_id=org)


def plan_b(p: Any) -> None:
    """Org B: an admin says what its one module is for."""
    from tests.unit.test_crm_questions_r8 import plan

    plan(p, p.org_b, [{"kind": "catalogue", "module": "Ledgers", "purpose": "payment_out",
                       "amount": "Spent", "by": {"purpose": "admin", "amount": "admin"}}])


async def test_each_org_reads_only_its_own_facts_through_the_route(q_env, app_engine) -> None:
    p = q_env
    seed_a(p)
    seed_b(p)
    plan_b(p)
    a = await facts_of(p, _user(p.org_a))
    b = await facts_of(p, _org_b_member(p.org_b))
    assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    facts_a = {(f["subject"], f["key"]): f for f in a.json()["facts"]}
    assert facts_a[("term:revenue", "revenue")]["meaning"] == (
        "Revenue means billed: the amount of Invoices.")
    amount = facts_a[("field:Invoices.Net_Value", "amount")]
    assert (amount["set_by"], amount["source"]) == ("admin", "admin")
    assert amount["set_at"] is not None
    assert ("slot:deal", "role") in facts_a
    assert ("field:Commercials.Status", "stage:Won") in facts_a
    body_b = json.dumps(b.json())
    assert "The amount of Expense Ledger is Spent (Spent)." in body_b
    for word in ("Invoices", "Collection", "Commercials", "Net_Value"):
        assert word not in body_b, word
    # No email and no record value reaches a fact.
    assert "@" not in json.dumps(a.json()) and "4242" not in a.text
    narrowed = await facts_of(p, _user(p.org_a), "?app=crm&q=REVENUE")
    assert [f["key"] for f in narrowed.json()["facts"]] == ["revenue"]
    other_app = await facts_of(p, _user(p.org_a), "?app=email")
    assert other_app.json()["facts"] == []


async def test_a_member_with_no_crm_access_and_an_org_off_the_list_read_none(
    q_env, app_engine, monkeypatch,
) -> None:
    from acb_common import get_settings

    p = q_env
    seed_a(p)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET access = 'admins' WHERE organization_id = "
                       "CAST(:o AS uuid)"), {"o": p.org_a})
    member = await facts_of(p, _user(p.org_a, admin=False))
    assert member.status_code == 200 and member.json()["facts"] == []
    admin = await facts_of(p, _user(p.org_a))
    assert admin.json()["facts"]
    monkeypatch.setattr(get_settings(), "crm_questions_orgs", "", raising=False)
    off = await facts_of(p, _user(p.org_a))
    assert off.json()["facts"] == []


async def test_each_org_reads_only_its_own_facts_through_the_tool(
    q_env, app_engine, monkeypatch,
) -> None:
    from acb_skills.org_facts_tools import crm_facts_block_for_run, org_facts

    p = q_env
    seed_a(p)
    seed_b(p)
    plan_b(p)
    a = await through_the_tool(p, _user(p.org_a), monkeypatch, lambda: org_facts("crm"))
    b = await through_the_tool(p, _org_b_member(p.org_b), monkeypatch,
                               lambda: org_facts("crm"))
    assert "Revenue means billed: the amount of Invoices." in a
    assert "Invoices" not in b and "Collection" not in b and "Expense Ledger" in b
    block_a = await through_the_tool(p, _user(p.org_a), monkeypatch, crm_facts_block_for_run)
    block_b = await through_the_tool(p, _org_b_member(p.org_b), monkeypatch,
                                     crm_facts_block_for_run)
    assert block_a.startswith("## CRM facts") and len(block_a.splitlines()) <= 12
    assert "Net Value" in block_a
    assert "Net Value" not in block_b and "Invoices" not in block_b
    assert "The amount of Expense Ledger is Spent (Spent)." in block_b


# ── SEM-7: the semantic kinds of the plan (task 3737) ─────────────────────────

#: Org A's measures, join and verified question. They name only fields,
#: lookups and option keys that ``seed_a`` defines.
SEM_A = [
    {"kind": "measure", "key": "billed", "label": "Billed amount", "module": "Invoices",
     "aggregate": "sum", "fields": ["Net_Value"], "unit": "currency"},
    {"kind": "measure", "key": "won_deals", "label": "Won commercials",
     "module": "Commercials", "aggregate": "count",
     "filters": [{"field": "Status", "options": ["Won"]}], "unit": "count"},
    {"kind": "join", "module": "Invoices", "field": "Buyer", "target": "Buyer_Clients"},
    {"kind": "query", "key": "billed_for_customer",
     "question": "Billed amount for {customer}",
     "params": [{"name": "customer", "kind": "record"}],
     "query": {"module": "Invoices", "measure": "billed",
               "where": [{"field": "Buyer", "op": "eq", "param": "customer"}]},
     "model_version": 1},
]
#: Org B's one measure.
SEM_B = [{"kind": "measure", "key": "spent", "label": "Money spent", "module": "Ledgers",
          "aggregate": "sum", "fields": ["Spent"], "unit": "currency"}]
#: A measure that only a draft of org A holds (D-SEM-11).
SEM_DRAFT = {"kind": "measure", "key": "draft_only", "label": "Draft measure",
             "module": "Invoices", "aggregate": "sum", "fields": ["Billed_Value"],
             "unit": "currency"}


def _add_items(p: Any, org: str, items: list[dict]) -> None:
    """Append *items* to the approved version of *org*, and add a draft that
    holds them and :data:`SEM_DRAFT`."""
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE crm_mapping_plans SET rules = rules || CAST(:i AS jsonb) "
            "WHERE organization_id = CAST(:o AS uuid) AND state = 'approved'"),
            {"o": org, "i": json.dumps(items)})
        c.execute(text(
            "INSERT INTO crm_mapping_plans (organization_id, version, state, rules, "
            "created_by, based_on) SELECT organization_id, 2, 'draft', "
            "rules || CAST(:d AS jsonb), 'r8', 1 FROM crm_mapping_plans "
            "WHERE organization_id = CAST(:o AS uuid) AND state = 'approved'"),
            {"o": org, "d": json.dumps([SEM_DRAFT])})


def _semantic(body: Any) -> dict[str, dict]:
    return {f["subject"]: f for f in body.json()["facts"]
            if f["subject"].split(":")[0] in ("measure", "join", "query")}


async def test_sem7_each_org_reads_only_its_own_approved_semantic_items(
    q_env, app_engine, monkeypatch,
) -> None:
    from acb_common import get_settings

    p = q_env
    seed_a(p)
    seed_b(p)
    plan_b(p)
    _add_items(p, p.org_a, SEM_A)
    _add_items(p, p.org_b, SEM_B)
    member_a = _user(p.org_a, admin=False)
    monkeypatch.setattr(get_settings(), "semantic_model_orgs", "*", raising=False)

    a = await facts_of(p, member_a)
    b = await facts_of(p, _org_b_member(p.org_b))
    assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    got_a, got_b = _semantic(a), _semantic(b)
    assert sorted(got_a) == ["join:Invoices.Buyer", "measure:billed", "measure:won_deals",
                             "query:billed_for_customer"]
    assert all(f["source"] == "admin" and f["set_by"] == "admin" for f in got_a.values())
    assert got_a["measure:won_deals"]["meaning"] == (
        'The measure "Won commercials" is the count of Commercials records, '
        "where Status is Won, in count.")
    assert got_a["query:billed_for_customer"]["meaning"] == (
        'A verified question: "Billed amount for {customer}". Its parameters: customer.')
    assert sorted(got_b) == ["measure:spent"]
    # Never the other org's items, and never a draft item (D-SEM-11).
    assert "spent" not in a.text and "Money spent" not in a.text
    for word in ("billed", "Billed amount", "Buyer", "Won commercials"):
        assert word not in b.text, word
    assert "draft_only" not in a.text and "Draft measure" not in a.text
    assert "draft_only" not in b.text
    # No total and no record value reaches a fact.
    assert "4242" not in a.text and "@" not in json.dumps(a.json())

    # Org A alone on the list: org B reads none of its own.
    monkeypatch.setattr(get_settings(), "semantic_model_orgs", p.org_a, raising=False)
    assert _semantic(await facts_of(p, _org_b_member(p.org_b))) == {}
    assert len(_semantic(await facts_of(p, member_a))) == 4

    # The flag off: no org reads one, and the other facts stay.
    monkeypatch.setattr(get_settings(), "semantic_model_orgs", "", raising=False)
    off = await facts_of(p, member_a)
    assert _semantic(off) == {} and off.json()["facts"]


async def test_sem7_the_tool_reads_the_semantic_items_of_the_member_org(
    q_env, app_engine, monkeypatch,
) -> None:
    from acb_common import get_settings
    from acb_skills.org_facts_tools import org_facts

    p = q_env
    seed_a(p)
    seed_b(p)
    plan_b(p)
    _add_items(p, p.org_a, SEM_A)
    _add_items(p, p.org_b, SEM_B)
    monkeypatch.setattr(get_settings(), "semantic_model_orgs", "*", raising=False)
    a = await through_the_tool(p, _user(p.org_a, admin=False), monkeypatch,
                               lambda: org_facts("crm", "measure"))
    b = await through_the_tool(p, _org_b_member(p.org_b), monkeypatch,
                               lambda: org_facts("crm", "measure"))
    assert '"Billed amount"' in a and "Money spent" not in a and "Draft measure" not in a
    assert '"Money spent"' in b and "Billed amount" not in b


# ── SEM-7 review round 1: the plan writes with the flag on (P2-3) ─────────────


async def _in_plan(p: Any, org: str, fn: Any) -> Any:
    """Run *fn(db)* in a tenant session of *org* with NO bound tenant, as the
    scheduler path runs (``map_after_run``, then ``apply_catalogue``)."""
    from acb_common.db import clear_tenant, current_tenant, release_tenant
    from gateway.db import tenant_session

    scope = clear_tenant()
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            assert current_tenant() is None
            async with tenant_session(org) as db:
                return await fn(db)
    finally:
        release_tenant(scope)


def _committer(org: str, items: list[dict]) -> Any:
    """A commit of the approved version of *org* with *items* added."""
    from gateway.routes.crm import mapping_plans as mpl

    async def run(db: Any) -> Any:
        approved = await mpl.lock_plan(db, "r8")
        fields, others = mpl.split_rules(mpl._rules_of(approved))
        return await mpl.commit(db, org=org, fields=fields, others=[*others, *items],
                                by="r8", based_on=int(approved.version))

    return run


def _approved_rules(p: Any, org: str) -> list[dict]:
    with p.admin_engine.begin() as c:
        return c.execute(text(
            "SELECT rules FROM crm_mapping_plans WHERE organization_id = CAST(:o AS uuid) "
            "AND state = 'approved'"), {"o": org}).scalar()


async def _refused_in_plan(p: Any, org: str, items: list[dict]) -> dict:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        await _in_plan(p, org, _committer(org, items))
    assert exc.value.status_code == 422
    return exc.value.detail


async def test_sem7_commit_checks_each_new_item_against_the_catalogue(
    q_env, app_engine, monkeypatch,
) -> None:
    from acb_common import get_settings

    p = q_env
    seed_a(p)
    seed_b(p)
    plan_b(p)
    monkeypatch.setattr(get_settings(), "semantic_model_orgs", "*", raising=False)
    billed = SEM_A[0]

    # A good measure commits, and the approved version holds it.
    await _in_plan(p, p.org_a, _committer(p.org_a, [billed]))
    assert billed in _approved_rules(p, p.org_a)

    # A measure on a field that the module does not hold.
    gone = {**billed, "key": "gone", "fields": ["No_Such_Field"]}
    detail = await _refused_in_plan(p, p.org_a, [gone])
    assert detail["code"] == "stale_measure" and "(field)" in detail["message"], detail

    # Org A cannot name org B's module. Org B can.
    spent = SEM_B[0]
    detail = await _refused_in_plan(p, p.org_a, [spent])
    assert detail["code"] == "stale_measure" and "(module)" in detail["message"], detail
    await _in_plan(p, p.org_b, _committer(p.org_b, [spent]))
    assert spent in _approved_rules(p, p.org_b)
    assert spent not in _approved_rules(p, p.org_a)

    # The field of the stored measure leaves. An unrelated commit still passes,
    # and the facts no longer serve the measure.
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM crm_field_defs WHERE organization_id = CAST(:o AS uuid) "
                       "AND entity = 'module:Invoices' AND key = 'Net_Value'"),
                  {"o": p.org_a})
    won = SEM_A[1]
    await _in_plan(p, p.org_a, _committer(p.org_a, [won]))
    rules = _approved_rules(p, p.org_a)
    assert billed in rules and won in rules
    served = _semantic(await facts_of(p, _user(p.org_a, admin=False)))
    assert "measure:billed" not in served and "measure:won_deals" in served


async def test_sem7_carry_draft_keeps_a_semantic_item_with_no_bound_tenant(
    q_env, app_engine, monkeypatch,
) -> None:
    from acb_common import get_settings
    from gateway.routes.crm import mapping_plans as mpl

    p = q_env
    seed_a(p)
    monkeypatch.setattr(get_settings(), "semantic_model_orgs", p.org_a, raising=False)
    billed, won = SEM_A[0], SEM_A[1]

    async def run(db: Any) -> Any:
        approved = await mpl.lock_plan(db, "r8")
        fields, others = mpl.split_rules(mpl._rules_of(approved))
        # The admin's open draft holds a measure that waits for approval.
        draft = (await db.execute(text(mpl._INSERT_DRAFT_SQL), {
            "v": await mpl._next_version(db), "by": "admin@crm-q32-r8.test",
            "rules": mpl._dump(fields, [*others, won]), "based_on": int(approved.version),
        })).first()
        # Another write approves a new version, then carries the draft.
        plan = await mpl.commit(db, org=p.org_a, fields=fields, others=[*others, billed],
                                by="r8", based_on=int(approved.version))
        return await mpl.carry_draft(db, draft, plan, org=p.org_a)

    carried = await _in_plan(p, p.org_a, run)
    assert carried is not None
    rules = carried.rules if isinstance(carried.rules, list) else json.loads(carried.rules)
    assert won in rules and billed in rules


async def test_sem7_flag_off_keeps_a_semantic_item_byte_for_byte(
    q_env, app_engine, monkeypatch,
) -> None:
    from acb_common import get_settings

    p = q_env
    seed_a(p)
    monkeypatch.setattr(get_settings(), "semantic_model_orgs", "", raising=False)
    # Off the list no check runs: a shape that the flag would refuse stays.
    odd = {"kind": "measure", "key": "odd", "label": "Billed 5 times", "module": "Gone",
           "aggregate": "sum", "fields": ["X"], "unit": "currency", "note": [1, {"a": 2}]}
    await _in_plan(p, p.org_a, _committer(p.org_a, [odd]))
    assert odd in _approved_rules(p, p.org_a)
    with p.admin_engine.begin() as c:
        raw = c.execute(text(
            "SELECT e FROM crm_mapping_plans, jsonb_array_elements(rules) AS e "
            "WHERE organization_id = CAST(:o AS uuid) AND state = 'approved' "
            "AND e ->> 'key' = 'odd'"), {"o": p.org_a}).scalar()
    assert raw == odd
    assert _semantic(await facts_of(p, _user(p.org_a, admin=False))) == {}


# ── SEM-15a: the connections provider (semantic_model.md §10.11) ────────────


async def test_a_connection_fact_needs_the_grant_and_stays_in_its_org(
    q_env, app_engine, monkeypatch,
) -> None:
    import uuid

    from acb_auth import UserContext, UserRole, build_access
    from acb_common import get_settings
    from acb_common.db import tenant_session
    from acb_skills import org_facts_tools
    from gateway.connections import mcp as mcp_registry
    from gateway.connections import semantic_model as sm

    p = q_env
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*", raising=False)
    name = f"sem15-{uuid.uuid4().hex[:8]}"
    meta = {"url": "https://mcp.example.test/mcp", "transport": "http-sse",
            "agent_scope": ["*"], "label": name}
    with p.admin_engine.begin() as c:
        cid = c.execute(text(
            "INSERT INTO integration_connections "
            "(organization_id, provider, owning_app, provider_meta, status) VALUES "
            "(CAST(:o AS uuid), :p, :a, CAST(:m AS jsonb), 'connected') RETURNING id::text"),
            {"o": p.org_a, "p": mcp_registry.provider_for(name),
             "a": mcp_registry.OWNING_APP, "m": json.dumps(meta)}).scalar_one()
    try:
        body = {"v": 1, "code": {"entities": [{"key": "Sales", "label": "Sales vouchers",
                                               "records": 987654}]},
                "ai": {}, "admin": {}}
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            async with tenant_session(p.org_a) as s:
                version = await sm.save_draft(s, cid, body, "0123456789abcdef" * 4, False)
            async with tenant_session(p.org_a) as s:
                await sm.approve(s, cid, version, "admin")

        def _member(org: str, email: str, *perms: str) -> Any:
            return UserContext(email=email, role=UserRole.EMPLOYEE,
                               access=build_access(list(perms)), organization_id=org)

        grant = f"integrations:use:mcp-{name}"
        granted = _member(p.org_a, "granted@sem15-r8.test", grant)
        got = await facts_of(p, granted, "?app=connections")
        assert got.status_code == 200, got.text
        assert [f["subject"] for f in got.json()["facts"]] == [f"connection:{name}:Sales"]
        assert "Sales vouchers" in got.text and "987654" not in got.text
        for other in (_member(p.org_a, "none@sem15-r8.test"),
                      _member(p.org_b, "b@sem15-r8.test", grant)):
            res = await facts_of(p, other, "?app=connections")
            assert res.status_code == 200 and res.json()["facts"] == [], res.text
        fn = org_facts_tools.org_facts
        shown = await through_the_tool(p, granted, monkeypatch,
                                       lambda: fn(app="connections"))
        assert "Sales vouchers" not in shown
    finally:
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM integration_connections WHERE id = CAST(:c AS uuid)"),
                      {"c": cid})
