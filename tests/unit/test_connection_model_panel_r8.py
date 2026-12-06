"""R8: the model panel of an MCP server on a real database (WS-SEM SEM-16a, task 3746).

Spec: ``project-docs/specs/semantic_model.md`` §10.14. Code: the four panel
routes in ``routes/integrations.py``. The checks with no database are in
``test_connection_model_panel.py``.

Against a REAL Postgres with the whole ladder, as the NON-privileged role of
the phase-4 rehearsal (no superuser, no BYPASSRLS), with two orgs. The
registry, the writer ``connections/semantic_model.py``, the ``jobs`` table
and the tenant session are real. Each request goes through the real router,
and the tenant comes from the user, never from the request.

1. With the flag off each route answers ``off`` or 404, and no row changes.
2. A member without ``integrations:manage`` gets 403 on each route.
3. Org B cannot read or write the model of org A by the server name or by
   the version, and its own write changes only its own rows.
4. A reject removes exactly one item. Item content in the body is 422.
5. The reject of a ``code`` entity drops the figures of its fields, so the
   real ``shape_only`` of the writer passes (§10.9).
6. Approve sets the draft to approved, archives the old row and records the
   role of the session. A version that is not a draft is 409.
7. "Read it again" queues one job with the key ``profile:<id>:admin``. A
   second press adds no job.
8. The read holds no key of ``FIGURE_KEYS`` and no ``records``.

**Mutations (R7), each red here.** Take the connection from the body, or
drop the org of the registry read: case 3. Drop the figure strip: case 5.
Pass a fixed role to ``approve``: case 6. Drop the dedupe key of the door:
case 7.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import copy
import json
import uuid
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
    seed_registry,
)

pytestmark = _DB_GATE

PERMS = ["feature:integrations", "integrations:manage", "admin:members:read"]
_HASH = "0123456789abcdef" * 4
TWIN = "Revenue is billed, not draft."


def _dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _user(org: str, perms: list[str] | None = None, role: str = "executive") -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=f"admin-{org[:4]}@sem16.test", role=UserRole(role),
                       access=build_access(PERMS if perms is None else perms),
                       organization_id=org)


def _body() -> dict[str, Any]:
    return {
        "v": 1,
        "code": {
            "entities": [
                {"key": "Sales", "label": "Sales vouchers", "sample": 20},
                {"key": "Items", "label": "Items", "sample": 12, "records": 12},
            ],
            "fields": [
                {"entity": "Sales", "key": "status", "label": "Status", "type": "text",
                 "fill": 0.5, "distinct": 6},
                {"entity": "Items", "key": "name", "label": "Name", "type": "text",
                 "fill": 0.9, "distinct": 10},
            ],
        },
        "ai": {},
        "admin": {"instructions": [{"text": TWIN}, {"text": TWIN}]},
    }


@pytest.fixture
async def ns(registry_on_promoted, monkeypatch):  # noqa: F811 - a fixture
    """The flag and the queue on, the job kind registered, one server in each
    org. Teardown removes the jobs of the kind. The registry fixture removes
    the rows, and the cascade takes the model versions."""
    from acb_common import get_settings
    from gateway.connections import profile_job
    from gateway.jobs import worker

    p = registry_on_promoted
    settings = get_settings()
    monkeypatch.setattr(settings, "connection_model_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "job_queue", True, raising=False)
    monkeypatch.setattr(worker, "_HANDLERS", {})
    monkeypatch.setattr(worker, "seed_hooks", [])
    profile_job.register_jobs()
    monkeypatch.setattr("gateway.routes.integrations.audit_integration",
                        lambda *a, **kw: None)
    tag = uuid.uuid4().hex[:6]
    p.name_a, p.name_b = f"sem16-a-{tag}", f"sem16-b-{tag}"
    await seed_registry(p.org_a, p.name_a)
    await seed_registry(p.org_b, p.name_b)
    p.cid_a = await _cid(p, p.org_a, p.name_a)
    p.cid_b = await _cid(p, p.org_b, p.name_b)
    try:
        yield p
    finally:
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM jobs WHERE kind = :k"), {"k": profile_job.KIND})


async def _cid(p: Any, org: str, name: str) -> str:
    from gateway.connections import mcp as mcp_registry

    async with tenant_engine_scope(_dsn(p)):
        (server,) = [s for s in await mcp_registry.list_servers(org) if s.name == name]
    return str(server.connection_id)


async def _write(p: Any, org: str, fn: str, *args: Any) -> Any:
    from acb_common.db import tenant_session
    from gateway.connections import semantic_model as sm

    async with tenant_engine_scope(_dsn(p)), tenant_session(org) as db:
        return await getattr(sm, fn)(db, *args)


async def _draft(p: Any, org: str, cid: str, body: dict[str, Any] | None = None) -> int:
    return await _write(p, org, "save_draft", cid, body or _body(), _HASH, False)


async def _call(p: Any, user: Any, method: str, path: str, body: Any = None) -> Any:
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import integrations

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(integrations.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_dsn(p)), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://sem16.test") as client:
            return await client.request(method, path, json=body)
    finally:
        release_tenant(scope)


def _rows(p: Any, cid: str) -> list[dict[str, Any]]:
    with p.admin_engine.connect() as c:
        return [dict(r) for r in c.execute(text(
            "SELECT organization_id::text AS org, version, state, approved_role, body, "
            "updated_at FROM connection_semantic_models "
            "WHERE connection_id = CAST(:c AS uuid) ORDER BY version"), {"c": cid}).mappings()]


def _jobs(p: Any, org: str) -> list[dict[str, Any]]:
    from gateway.connections import profile_job

    with p.admin_engine.connect() as c:
        return [dict(r) for r in c.execute(text(
            "SELECT dedupe_key, payload FROM jobs WHERE kind = :k "
            "AND organization_id = CAST(:o AS uuid)"),
            {"k": profile_job.KIND, "o": org}).mappings()]


def _item_id(item: dict[str, Any]) -> str:
    from gateway.routes import integrations

    return integrations.model_item_id(item)


def _verdict(section: str, key: str, item: dict[str, Any], verdict: str) -> dict[str, Any]:
    return {"section": section, "key": key, "item_id": _item_id(item), "verdict": verdict}


def _base(name: str) -> str:
    return f"/integrations/mcp/{name}/model"


# ── 1. The flag ─────────────────────────────────────────────────────────────


async def test_1_with_the_flag_off_each_route_answers_off_or_404_and_no_row_changes(
        ns, monkeypatch) -> None:
    from acb_common import get_settings

    await _draft(ns, ns.org_a, ns.cid_a)
    before = _rows(ns, ns.cid_a)
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "", raising=False)
    a = _user(ns.org_a)
    res = await _call(ns, a, "GET", _base(ns.name_a))
    assert res.status_code == 200 and res.json()["state"] == "off"
    reject = _verdict("admin", "instructions", {"text": TWIN}, "reject")
    for path, body in (("/1/part", reject), ("/1/approve", None), ("/read-again", None)):
        res = await _call(ns, a, "POST", _base(ns.name_a) + path, body)
        assert res.status_code == 404, (path, res.text)
    assert _rows(ns, ns.cid_a) == before and _jobs(ns, ns.org_a) == []


# ── 2. The permission ───────────────────────────────────────────────────────


async def test_2_a_member_without_manage_gets_403_on_each_route(ns) -> None:
    await _draft(ns, ns.org_a, ns.cid_a)
    before = _rows(ns, ns.cid_a)
    member = _user(ns.org_a, ["feature:integrations"])
    reject = _verdict("admin", "instructions", {"text": TWIN}, "reject")
    for method, path, body in (("GET", "", None), ("POST", "/1/part", reject),
                               ("POST", "/1/approve", None), ("POST", "/read-again", None)):
        res = await _call(ns, member, method, _base(ns.name_a) + path, body)
        assert res.status_code == 403, (path, res.text)
    assert _rows(ns, ns.cid_a) == before and _jobs(ns, ns.org_a) == []


# ── 3. Two orgs ─────────────────────────────────────────────────────────────


async def test_3_org_b_cannot_read_or_write_the_model_of_org_a(ns) -> None:
    await _draft(ns, ns.org_a, ns.cid_a)
    before = _rows(ns, ns.cid_a)
    b = _user(ns.org_b)
    reject = _verdict("admin", "instructions", {"text": TWIN}, "reject")
    for method, path, body in (("GET", "", None), ("POST", "/1/part", reject),
                               ("POST", "/1/approve", None), ("POST", "/read-again", None)):
        res = await _call(ns, b, method, _base(ns.name_a) + path, body)
        assert res.status_code == 404, (path, res.text)
        assert "Revenue" not in res.text
    assert _rows(ns, ns.cid_a) == before and _jobs(ns, ns.org_a) == []

    # Not vacuous: org B holds version 1 of its own server too. Its reject and
    # approve by the same version change only its own rows.
    await _draft(ns, ns.org_b, ns.cid_b)
    res = await _call(ns, b, "POST", _base(ns.name_b) + "/1/part", reject)
    assert res.status_code == 200, res.text
    res = await _call(ns, b, "POST", _base(ns.name_b) + "/1/approve")
    assert res.status_code == 200, res.text
    [row_b] = _rows(ns, ns.cid_b)
    assert row_b["org"] == ns.org_b and row_b["state"] == "approved"
    assert row_b["body"]["admin"]["instructions"] == [{"text": TWIN}]
    assert _rows(ns, ns.cid_a) == before
    # Org A reads its own draft, and nothing of org B.
    out = (await _call(ns, _user(ns.org_a), "GET", _base(ns.name_a))).json()
    assert out["state"] == "draft" and out["approved"] is None


# ── 4. Ids only, exactly one item ───────────────────────────────────────────


async def test_4_a_reject_removes_exactly_one_item_and_content_is_422(ns) -> None:
    await _draft(ns, ns.org_a, ns.cid_a)
    a = _user(ns.org_a)
    bad = {**_verdict("admin", "instructions", {"text": TWIN}, "accept"),
           "item": {"text": "Revenue is cash."}}
    assert (await _call(ns, a, "POST", _base(ns.name_a) + "/1/part", bad)).status_code == 422
    lacks = _verdict("admin", "instructions", {"text": "Revenue is cash."}, "accept")
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/1/part", lacks)
    assert res.status_code == 422 and res.json()["detail"] == "item"
    assert _rows(ns, ns.cid_a)[0]["body"]["admin"]["instructions"] == [{"text": TWIN}] * 2
    reject = _verdict("admin", "instructions", {"text": TWIN}, "reject")
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/1/part", reject)
    assert res.status_code == 200, res.text
    assert _rows(ns, ns.cid_a)[0]["body"]["admin"]["instructions"] == [{"text": TWIN}]


# ── 5. The code entity and its figures ──────────────────────────────────────


async def test_5_the_reject_of_a_code_entity_drops_the_figures_and_shape_only_passes(ns) -> None:
    from gateway.crm_sync.catalogue import FIGURE_KEYS, shape_only

    await _draft(ns, ns.org_a, ns.cid_a)
    a = _user(ns.org_a)
    sales = _body()["code"]["entities"][0]
    # The accept keeps the item and its sample.
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/1/part",
                      _verdict("code", "entities", sales, "accept"))
    assert res.status_code == 200, res.text
    assert _rows(ns, ns.cid_a)[0]["body"]["code"]["entities"][0]["sample"] == 20
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/1/part",
                      _verdict("code", "entities", sales, "reject"))
    assert res.status_code == 200, res.text
    body = _rows(ns, ns.cid_a)[0]["body"]
    assert [e["key"] for e in body["code"]["entities"]] == ["Items"]
    status, name = body["code"]["fields"]
    assert not FIGURE_KEYS & set(status) and name["distinct"] == 10
    assert shape_only(body) is None


# ── 6. Approve ──────────────────────────────────────────────────────────────


async def test_6_approve_archives_the_old_row_and_records_the_session_role(ns) -> None:
    await _draft(ns, ns.org_a, ns.cid_a)
    await _write(ns, ns.org_a, "approve", ns.cid_a, 1, "executive")
    body = copy.deepcopy(_body())
    body["admin"]["instructions"] = [{"text": "Count only paid vouchers."}]
    await _draft(ns, ns.org_a, ns.cid_a, body)
    employee = _user(ns.org_a, role="employee")
    res = await _call(ns, employee, "POST", _base(ns.name_a) + "/2/approve",
                      {"role": "owner"})
    assert res.status_code == 200, res.text
    old, new = _rows(ns, ns.cid_a)
    assert (old["state"], new["state"], new["approved_role"]) == (
        "archived", "approved", "employee")
    res = await _call(ns, employee, "POST", _base(ns.name_a) + "/2/approve")
    assert res.status_code == 409 and res.json()["detail"] == "not_draft"
    assert (await _call(ns, employee, "POST", _base(ns.name_a) + "/9/approve")).status_code == 404


# ── 7. Read it again ────────────────────────────────────────────────────────


async def test_7_read_again_queues_one_admin_job_and_a_second_press_adds_none(ns) -> None:
    a = _user(ns.org_a)
    first = await _call(ns, a, "POST", _base(ns.name_a) + "/read-again",
                        {"connection_id": ns.cid_b})
    second = await _call(ns, a, "POST", _base(ns.name_a) + "/read-again")
    assert (first.status_code, first.json()) == (200, {"state": "queued"})
    assert (second.status_code, second.json()) == (200, {"state": "live"})
    [job] = _jobs(ns, ns.org_a)
    payload = job["payload"] if isinstance(job["payload"], dict) else json.loads(job["payload"])
    assert job["dedupe_key"] == f"profile:{ns.cid_a}:admin"
    assert payload == {"connection_id": ns.cid_a, "reason": "admin", "try": 1}
    assert _jobs(ns, ns.org_b) == []


# ── 8. No figure in the read ────────────────────────────────────────────────


async def test_8_the_read_holds_no_figure_and_no_records(ns) -> None:
    from gateway.crm_sync.catalogue import FIGURE_KEYS

    await _draft(ns, ns.org_a, ns.cid_a)
    res = await _call(ns, _user(ns.org_a), "GET", _base(ns.name_a))
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["state"] == "draft" and out["draft"]["version"] == 1
    assert out["sections"] and {i["change"] for s in out["sections"] for p in s["parts"]
                                for i in p["items"]} == {"new"}
    for key in (*FIGURE_KEYS, "records"):
        assert f'"{key}"' not in res.text, key


# ── 9. Read it again restores a rejected code item (SEM-16a fix round) ──────


async def test_9_read_again_after_a_reject_brings_the_code_entity_back(ns, monkeypatch) -> None:
    """The admin rejects the entity ``Sales``, then presses "Read it again".
    The job runs the real write step of the profiler on the real database,
    with the source still showing ``Sales`` under the same hash. The new
    draft holds ``Sales`` again. Only the network part of the profiler is a
    fake. Mutation: drop ``restore`` in ``profiler._write``, and the run ends
    ``same`` with no new row. Fix round 2: the ``ai`` words of ``Sales`` come
    back too, with no model request. Mutation: drop ``restore`` in
    ``profiler._reuse``, and the new draft has no ``ai`` item."""
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from gateway.connections import profiler, profiler_decide
    from gateway.crm_sync.catalogue import ai_description
    from gateway.jobs import worker

    entity = {"key": "Sales", "purpose": "invoice"}
    field = {"entity": "Sales", "key": "status", "meaning": "status"}
    seeded = {**_body(), "ai": {
        "entities": [{**entity, "text": ai_description("entities", entity)}],
        "fields": [{**field, "text": ai_description("fields", field)}]}}
    await _draft(ns, ns.org_a, ns.cid_a, seeded)
    asked: list[Any] = []

    async def no_decide(*a: Any, **kw: Any) -> Any:
        asked.append(a)
        raise AssertionError("a restore asks the model nothing")

    monkeypatch.setattr(profiler_decide, "decide", no_decide)
    a = _user(ns.org_a)
    sales = _body()["code"]["entities"][0]
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/1/part",
                      _verdict("code", "entities", sales, "reject"))
    assert res.status_code == 200, res.text
    assert "Sales" not in [e["key"] for e in _rows(ns, ns.cid_a)[0]["body"]["code"]["entities"]]
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/read-again")
    assert res.json() == {"state": "queued"}

    seen: list[bool] = []

    async def profile(org: str, cid: Any, *, again: bool = False, **kw: Any) -> Any:
        # The source still shows each code item, with the same shape hash.
        seen.append(again)
        fresh = {**_body(), "admin": {}}
        return await profiler._write(org, cid, fresh, _HASH,
                                     SimpleNamespace(calls=1, left_out=0), again=again)

    monkeypatch.setattr(profiler, "profile", profile)
    async with tenant_engine_scope(_dsn(ns)):
        await worker.run_one(ns.org_a, datetime.now(UTC) + timedelta(seconds=5))
    assert seen == [True]
    rows = _rows(ns, ns.cid_a)
    assert [r["version"] for r in rows] == [1, 2]
    assert "Sales" in [e["key"] for e in rows[1]["body"]["code"]["entities"]]
    assert rows[1]["state"] == "draft"
    ai = rows[1]["body"]["ai"]
    assert [(e["key"], e["purpose"]) for e in ai["entities"]] == [("Sales", "invoice")]
    assert [(f["entity"], f["key"], f["meaning"]) for f in ai["fields"]] == [
        ("Sales", "status", "status")]
    assert asked == []


async def test_10_approve_of_a_draft_that_is_not_the_highest_is_409_stale(ns) -> None:
    """Fix round, P1: two drafts wait. Approve of the lower one gets 409
    ``stale`` and writes nothing. The highest one approves. Mutation: drop the
    check of the highest version in ``semantic_model.approve``, and the
    lower draft becomes approved."""
    await _draft(ns, ns.org_a, ns.cid_a)
    await _draft(ns, ns.org_a, ns.cid_a)
    before = _rows(ns, ns.cid_a)
    a = _user(ns.org_a)
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/1/approve")
    assert res.status_code == 409 and res.json()["detail"] == "stale"
    assert _rows(ns, ns.cid_a) == before
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/2/approve")
    assert res.status_code == 200, res.text
    assert [r["state"] for r in _rows(ns, ns.cid_a)] == ["draft", "approved"]


async def test_11_a_real_sem19_join_through_accept_reject_and_restore(ns, monkeypatch) -> None:
    """Merge round with SEM-19: the draft holds the two code joins that
    ``profiler._Shape`` writes for the pinned fixture of §10.12.6. On the
    real database: "Yes, they link" adds an admin join with ``target_field``.
    The reject of ``payments`` drops the join that names it. Then "Read it
    again" restores ``payments`` and brings back no join that left.
    Mutation: drop the join step of the reject, and the reject gets 422."""
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from gateway.connections import profiler
    from gateway.crm_sync.catalogue import shape_only
    from gateway.jobs import worker

    from tests.unit.test_connection_join_confirm import _fixture, _shape

    source = _shape(**_fixture()).body()
    await _draft(ns, ns.org_a, ns.cid_a, source)
    a = _user(ns.org_a)
    read = (await _call(ns, a, "GET", _base(ns.name_a))).json()
    assert "matched" not in json.dumps(read) and "checked" not in json.dumps(read)
    [q] = read["questions"]
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/1/part",
                      {"section": "code", "key": "joins", "item_id": q["id"], "verdict": "accept"})
    assert res.status_code == 200, res.text
    [code] = [s for s in read["sections"] if s["section"] == "code"]
    [ents] = [p["items"] for p in code["parts"] if p["key"] == "entities"]
    [pay] = [i for i in ents if i["item"]["key"] == "payments"]
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/1/part",
                      {"section": "code", "key": "entities", "item_id": pay["id"],
                       "verdict": "reject"})
    assert res.status_code == 200, res.text
    [row] = _rows(ns, ns.cid_a)
    assert shape_only(row["body"]) is None
    assert [j["module"] for j in row["body"]["code"]["joins"]] == ["invoices"]
    assert row["body"]["admin"]["joins"][0]["target_field"] == "id"

    async def profile(org: str, cid: Any, *, again: bool = False, **kw: Any) -> Any:
        return await profiler._write(org, cid, copy.deepcopy(source), _HASH,
                                     SimpleNamespace(calls=1, left_out=0), again=again)

    monkeypatch.setattr(profiler, "profile", profile)
    res = await _call(ns, a, "POST", _base(ns.name_a) + "/read-again")
    assert res.json() == {"state": "queued"}
    async with tenant_engine_scope(_dsn(ns)):
        await worker.run_one(ns.org_a, datetime.now(UTC) + timedelta(seconds=5))
    rows = _rows(ns, ns.cid_a)
    assert [r["version"] for r in rows] == [1, 2]
    new = rows[1]["body"]
    assert shape_only(new) is None
    assert "payments" in [e["key"] for e in new["code"]["entities"]]
    assert [j["module"] for j in new["code"]["joins"]] == ["invoices"]
    assert new["admin"] == {}
