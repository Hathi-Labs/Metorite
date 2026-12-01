"""INT-FIX-1 — the custom API store binds the caller's tenant (R5, R8).

Spec: ``project-docs/specs/integrations_console.md`` IN-D13. Metorite task
4623. Migration 563 (found by content, never by number).

``custom_api_definitions`` has FORCE RLS. The routes of ``/integrations/custom``
and the two readers (the layer-C configure check and the status view) used to
run through the key store connection with no bound tenant. So no save worked,
and the unique key on ``service_id`` alone crossed every org. Now each
statement runs in ``tenant_session()`` through ``integrations._custom_api_sql``,
and the key is ``(organization_id, service_id)``.

The fences run against a real Postgres with two organizations, as the
non-privileged ``acb_app_h3rls`` role:

* A save by org A works, and org B sees none of it (list, status, keys).
* Both orgs can save one ``service_id``, and each keeps its own row.
* A save by org B of org A's id never changes org A's row.
* A delete by org B of org A's id leaves org A's row.
* A delete removes the sealed keys of that API, in the caller's org only
  (bug 3766, S1d).
* A second API of one org cannot declare the key of the first (bug 3766, S1e).
  Another org can declare it.
* A database fault reaches the browser as one fixed message, never the text.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_integrations_custom_api_r8.py -v -rs
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole
from acb_common.db import bind_tenant, clear_tenant, release_tenant
from fastapi import HTTPException
from gateway.routes import integrations
from sqlalchemy import text

# ``promoted`` is a fixture, used by name. The import is load-bearing.
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

USER = UserContext(email="admin@example.test", role=UserRole.EXECUTIVE)
_LADDER = Path(__file__).resolve().parents[2] / "infra" / "postgres"


@pytest.fixture
async def custom_on_promoted(promoted, monkeypatch):  # noqa: F811
    """The async seam points at the two-org catalog as the NON-privileged role.

    The key store connection points there too, so the old path (``_db_query``
    with no bound tenant) meets the same catalog and the fences prove it
    wrong. Each custom API row of the two orgs is deleted after the test.
    """
    import acb_llm.key_store as key_store
    from acb_common import get_settings

    p = promoted
    app_dsn = p.app_url.render_as_string(hide_password=False)
    monkeypatch.setattr(get_settings(), "database_url", app_dsn, raising=False)
    monkeypatch.setattr(
        get_settings(), "acb_master_key", "intfix-r8-master-key-for-the-blob", raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    clear_tenant()
    try:
        async with tenant_engine_scope(app_dsn):
            yield p
    finally:
        clear_tenant()
        with p.admin_engine.begin() as c:
            c.execute(text(
                "DELETE FROM custom_api_definitions WHERE organization_id IN "
                "(CAST(:a AS uuid), CAST(:b AS uuid))"), {"a": p.org_a, "b": p.org_b})
            c.execute(text(
                "DELETE FROM provider_keys WHERE organization_id IN "
                "(CAST(:a AS uuid), CAST(:b AS uuid))"), {"a": p.org_a, "b": p.org_b})


async def _as(org: str | None, call):
    token = bind_tenant(org) if org else clear_tenant()
    try:
        return await call()
    finally:
        release_tenant(token)


def _defn(service_id: str, label: str, key: str = "CUSTOM_TOKEN") -> integrations.CustomApiDef:
    return integrations.CustomApiDef(
        service_id=service_id, label=label,
        env_vars=[{"key": key, "label": key, "sensitive": True}],
    )


def _rows(admin_engine, service_id: str) -> dict[str, str]:
    """``{organization_id: label}`` of one service id, read as the admin (no RLS)."""
    with admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text, label FROM custom_api_definitions "
            "WHERE service_id = :s"), {"s": service_id}).fetchall()
    return {r[0]: r[1] for r in rows}


def _sid() -> str:
    return f"intfix-{uuid.uuid4().hex[:8]}"


async def test_a_save_works_and_the_other_org_sees_none_of_it(custom_on_promoted) -> None:
    p = custom_on_promoted
    sid = _sid()
    out = await _as(p.org_a, lambda: integrations.create_custom_api(
        _defn(sid, "Org A tool", key="INTFIX_A_TOKEN"), user=USER))
    assert out == {"ok": True, "service_id": sid}
    # The org of the row comes from the session, never from the request.
    assert _rows(p.admin_engine, sid) == {p.org_a: "Org A tool"}

    mine = await _as(p.org_a, lambda: integrations.list_custom_apis(user=USER))
    assert [r["service_id"] for r in mine] == [sid]
    assert mine[0]["env_vars"][0]["key"] == "INTFIX_A_TOKEN"

    theirs = await _as(p.org_b, lambda: integrations.list_custom_apis(user=USER))
    assert theirs == [], f"org A's custom API leaked into org B's list: {theirs}"
    keys_b = await _as(p.org_b, integrations._custom_key_services)
    assert "INTFIX_A_TOKEN" not in keys_b, keys_b
    keys_a = await _as(p.org_a, integrations._custom_key_services)
    assert keys_a.get("INTFIX_A_TOKEN") == sid


async def test_both_orgs_can_save_one_service_id(custom_on_promoted) -> None:
    p = custom_on_promoted
    sid = _sid()
    await _as(p.org_a, lambda: integrations.create_custom_api(_defn(sid, "A"), user=USER))
    await _as(p.org_b, lambda: integrations.create_custom_api(_defn(sid, "B"), user=USER))
    assert _rows(p.admin_engine, sid) == {p.org_a: "A", p.org_b: "B"}

    # A second save in one org updates its own row and makes no second row.
    await _as(p.org_b, lambda: integrations.create_custom_api(_defn(sid, "B2"), user=USER))
    assert _rows(p.admin_engine, sid) == {p.org_a: "A", p.org_b: "B2"}
    listed = await _as(p.org_b, lambda: integrations.list_custom_apis(user=USER))
    assert [(r["service_id"], r["label"]) for r in listed] == [(sid, "B2")]


async def test_a_save_by_org_b_never_names_org_a_row(custom_on_promoted) -> None:
    p = custom_on_promoted
    sid = _sid()
    await _as(p.org_a, lambda: integrations.create_custom_api(
        _defn(sid, "A original", key="A_ONLY_KEY"), user=USER))
    await _as(p.org_b, lambda: integrations.create_custom_api(
        _defn(sid, "B overwrite", key="B_ONLY_KEY"), user=USER))
    with p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT label, env_vars FROM custom_api_definitions "
            "WHERE service_id = :s AND organization_id = CAST(:o AS uuid)"),
            {"s": sid, "o": p.org_a}).one()
    assert row[0] == "A original"
    assert [v["key"] for v in row[1]] == ["A_ONLY_KEY"]


async def test_a_delete_by_org_b_leaves_org_a_row(custom_on_promoted) -> None:
    p = custom_on_promoted
    sid = _sid()
    await _as(p.org_a, lambda: integrations.create_custom_api(_defn(sid, "A"), user=USER))
    await _as(p.org_b, lambda: integrations.delete_custom_api(sid, user=USER))
    assert _rows(p.admin_engine, sid) == {p.org_a: "A"}, "org B deleted org A's row"

    # Not vacuous: org A deletes its own row through the same route.
    await _as(p.org_a, lambda: integrations.delete_custom_api(sid, user=USER))
    assert _rows(p.admin_engine, sid) == {}


def _key_rows(admin_engine) -> set[tuple[str, str]]:
    """``(organization_id, provider)`` of each custom key row, read as the admin."""
    with admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text, provider FROM provider_keys "
            "WHERE provider LIKE 'custom:%'")).fetchall()
    return {(r[0], r[1]) for r in rows}


async def _save_key(org: str, key: str) -> None:
    await _as(org, lambda: integrations.configure_integrations(
        integrations.ConfigureRequest(
            vars=[integrations.IntegrationVar(key=key, value="sentinel-value")]),
        user=USER))


async def test_a_delete_removes_the_keys_of_the_caller_org_only(custom_on_promoted) -> None:
    p = custom_on_promoted
    sid = _sid()
    other = f"{sid}-two"  # a longer id that starts with the same text
    for org in (p.org_a, p.org_b):
        await _as(org, lambda: integrations.create_custom_api(
            _defn(sid, "T", key="INTFIX_ONE_TOKEN"), user=USER))
        await _save_key(org, "INTFIX_ONE_TOKEN")
    await _as(p.org_a, lambda: integrations.create_custom_api(
        _defn(other, "Two", key="INTFIX_TWO_TOKEN"), user=USER))
    await _save_key(p.org_a, "INTFIX_TWO_TOKEN")

    mine = (p.org_a, f"custom:{sid}:intfix_one_token")
    theirs = (p.org_b, f"custom:{sid}:intfix_one_token")
    sibling = (p.org_a, f"custom:{other}:intfix_two_token")
    assert _key_rows(p.admin_engine) >= {mine, theirs, sibling}

    await _as(p.org_a, lambda: integrations.delete_custom_api(sid, user=USER))
    left = _key_rows(p.admin_engine)
    assert mine not in left, "the delete left the sealed key of the API"
    assert theirs in left, "org A's delete removed a key of org B"
    assert sibling in left, "the delete removed a key of another API"

    # A later definition with the same id starts with no key.
    await _as(p.org_a, lambda: integrations.create_custom_api(
        _defn(sid, "Again", key="INTFIX_ONE_TOKEN"), user=USER))
    status = await _as(p.org_a, lambda: integrations.integration_status(agent=None, user=USER))
    row = next(r for r in status if r["service"] == sid)
    assert row["configured"] is False
    assert row["db_keys"] == []


async def test_a_delete_with_no_tenant_removes_no_key(custom_on_promoted) -> None:
    p = custom_on_promoted
    sid = _sid()
    await _as(p.org_a, lambda: integrations.create_custom_api(
        _defn(sid, "A", key="INTFIX_KEEP_TOKEN"), user=USER))
    await _save_key(p.org_a, "INTFIX_KEEP_TOKEN")
    before = _key_rows(p.admin_engine)
    with pytest.raises(HTTPException) as caught:
        await _as(None, lambda: integrations.delete_custom_api(sid, user=USER))
    assert caught.value.detail == integrations.CUSTOM_API_STORE_ERROR
    assert _key_rows(p.admin_engine) == before
    assert (p.org_a, f"custom:{sid}:intfix_keep_token") in before


async def test_a_second_api_cannot_declare_the_key_of_the_first(custom_on_promoted) -> None:
    p = custom_on_promoted
    first, second = _sid(), _sid()
    await _as(p.org_a, lambda: integrations.create_custom_api(
        _defn(first, "One", key="INTFIX_TEAM_TOKEN"), user=USER))
    with pytest.raises(HTTPException) as caught:
        await _as(p.org_a, lambda: integrations.create_custom_api(
            _defn(second, "Two", key="INTFIX_TEAM_TOKEN"), user=USER))
    assert caught.value.status_code == 409
    assert _rows(p.admin_engine, second) == {}
    # The same definition saves again, and org B does not see org A's key.
    await _as(p.org_a, lambda: integrations.create_custom_api(
        _defn(first, "One again", key="INTFIX_TEAM_TOKEN"), user=USER))
    await _as(p.org_b, lambda: integrations.create_custom_api(
        _defn(second, "B two", key="INTFIX_TEAM_TOKEN"), user=USER))
    assert _rows(p.admin_engine, first) == {p.org_a: "One again"}
    assert _rows(p.admin_engine, second) == {p.org_b: "B two"}


async def test_a_database_fault_never_reaches_the_browser(
    custom_on_promoted, monkeypatch,
) -> None:
    p = custom_on_promoted
    secret = "relation-detail-sentinel-7f3a"

    async def _broken(*_a, **_k):
        raise RuntimeError(f"connection to db failed: {secret}")

    monkeypatch.setattr(integrations, "_custom_api_sql", _broken)
    calls = (
        lambda: integrations.list_custom_apis(user=USER),
        lambda: integrations.create_custom_api(_defn(_sid(), "A"), user=USER),
        lambda: integrations.delete_custom_api(_sid(), user=USER),
    )
    for call in calls:
        with pytest.raises(HTTPException) as caught:
            await _as(p.org_a, call)
        assert caught.value.status_code == 500
        assert caught.value.detail == integrations.CUSTOM_API_STORE_ERROR
        assert secret not in json.dumps(caught.value.detail)
        assert caught.value.__cause__ is None


async def test_no_bound_tenant_gets_the_fixed_message(custom_on_promoted) -> None:
    p = custom_on_promoted
    sid = _sid()
    with pytest.raises(HTTPException) as caught:
        await _as(None, lambda: integrations.create_custom_api(_defn(sid, "X"), user=USER))
    assert caught.value.detail == integrations.CUSTOM_API_STORE_ERROR
    assert _rows(p.admin_engine, sid) == {}


def test_the_migration_drops_the_tenant_blind_key(custom_on_promoted) -> None:
    """Found by content (R1). The promoted catalog holds the per-org key only."""
    p = custom_on_promoted
    files = [f for f in _LADDER.glob("[0-9]*.sql")
             if "uq_custom_api_definitions_org_service" in f.read_text(encoding="utf-8")]
    assert len(files) == 1, files
    src = files[0].read_text(encoding="utf-8")
    assert "DROP CONSTRAINT IF EXISTS custom_api_definitions_service_id_key" in src
    with p.admin_engine.connect() as c:
        names = {r[0] for r in c.execute(text(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'custom_api_definitions'::regclass"))}
        index = c.execute(text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE indexname = 'uq_custom_api_definitions_org_service'")).scalar_one()
    assert "custom_api_definitions_service_id_key" not in names
    assert "UNIQUE INDEX" in index and "(organization_id, service_id)" in index
