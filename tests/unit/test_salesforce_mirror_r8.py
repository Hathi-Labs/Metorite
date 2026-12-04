"""R8: the Salesforce mirror against a real Postgres (WS-MIR MIR-1b, SB1 to SB9,
and MIR-12a, MS1, MS2 and the status count of MS4).

Spec: ``project-docs/specs/crm_connectors.md`` §4.5 to §4.8, §7.2, §7.3 and §7.5.

Every test runs the real runner, the real store SQL and the real routes, as
the NON-privileged role of the phase-4 rehearsal (no superuser, no
BYPASSRLS), under FORCE ROW LEVEL SECURITY. The Salesforce org is the double
of MIR-1a (``test_crm_source_salesforce.Org``). Every request passes the REAL
``outbound_guard.request_https`` over an ``httpx.MockTransport``. Only the DNS
lookup is replaced. No test reaches a network or holds a live credential.

| Row | Tests |
|---|---|
| SB1 | ``test_a_full_run_writes_each_object_and_its_fields_with_counts`` |
| SB2 | ``test_a_second_run_writes_nothing_new``, ``test_a_stopped_run_resumes_with_no_gap_and_no_repeat``, ``test_a_cursor_of_another_keyset_reads_the_object_again`` |
| SB3 | ``test_org_b_reads_starts_and_deletes_nothing_of_org_a`` |
| SB4 | ``test_a_second_start_answers_409``, ``test_a_stale_heartbeat_is_taken_over_and_the_old_run_writes_nothing``, ``test_a_third_run_in_one_process_answers_429`` |
| SB5 | ``test_the_budget_stops_the_run_before_the_call_that_passes_it``, ``test_a_spent_budget_sends_no_request`` |
| SB6 | ``test_either_flag_off_is_404_on_each_route``, ``test_a_member_with_no_manage_is_refused`` |
| SB7 | ``test_each_crm_path_answers_as_it_did_without_salesforce_rows`` (one run for each item of the closed list), ``test_a_shared_module_name_is_skipped_and_its_rows_stay_apart``, ``test_a_zoho_module_named_after_the_copy_shows_no_salesforce_row``, ``test_a_salesforce_record_is_404_under_a_zoho_module_of_its_name``, ``test_the_cutover_field_step_keeps_each_salesforce_field``, ``test_a_patch_of_a_zoho_record_takes_no_salesforce_field``, ``test_the_fill_step_of_a_zoho_module_named_after_the_copy_counts_no_salesforce_row``, ``test_the_near_names_of_a_zoho_module_named_after_the_copy_hold_no_salesforce_name`` |
| SB8 | ``test_the_delete_removes_only_the_salesforce_rows_of_the_org``, ``test_the_delete_answers_409_while_a_run_is_active`` |
| SB9 | ``test_the_start_over_deletes_the_copy_and_answers_409_during_a_run``, ``test_a_run_that_starts_during_the_start_over_gets_409``, ``test_the_setup_check_counts_no_salesforce_row``, ``test_a_setup_change_keeps_each_salesforce_row_and_cursor_also_during_a_run``, ``test_the_cutover_list_reads_zoho_modules_only`` |

§4.1 adds ``test_a_plain_host_that_differs_from_the_sealed_one_sends_nothing``.

| MIR-12a | Tests |
|---|---|
| MS1 | ``test_each_run_writes_the_sealed_host_as_source_host`` |
| MS2 | ``test_a_run_against_another_host_stops_and_writes_nothing``, ``test_the_start_over_clears_the_source_and_a_new_run_starts``, ``test_a_copy_with_no_source_host_counts_as_changed``, ``test_a_refresh_to_another_host_during_a_run_writes_nothing_more``, ``test_a_host_change_at_a_describe_writes_no_cursor_and_sends_no_more`` |
| MS4 | ``test_the_status_counts_each_secret_field`` |
| MR5 (MIR-4) | ``test_a_token_with_no_org_id_stops_with_its_own_code_and_keeps_the_copy``, ``test_an_unreadable_blob_stops_with_the_reconnect_step_and_keeps_the_copy``, ``test_each_run_writes_the_sealed_org_id_beside_the_host``, ``test_a_run_against_another_org_on_the_same_host_stops``, ``test_a_copy_with_no_org_id_stops_with_the_cause_of_its_host``, ``test_a_refresh_to_another_org_during_a_run_writes_nothing_more``, ``test_a_credential_with_no_org_id_asks_one_new_token`` |
| Review C | ``test_the_second_layer_stops_the_run_without_the_guarded_refresh`` |
| Review D | ``test_the_retired_keys_of_a_view_leave_out_salesforce_fields``, ``test_the_field_probe_of_other_modules_leaves_out_salesforce_fields``, ``test_the_stage_options_leave_out_salesforce_fields`` |

MIR-1c (§7.5, SC1 to SC9) adds the schedule, the delete feed and the id walk:

| Row | Tests |
|---|---|
| SC1 | ``test_main_starts_and_stops_the_loop_beside_the_zoho_loop``, ``test_an_empty_flag_makes_no_db_call_and_no_http_call`` |
| SC2 | ``test_only_star_lists_the_orgs_through_the_organization_table``, ``test_an_org_is_due_only_when_each_condition_holds``, ``test_the_interval_is_spaced_by_the_spend_between_15_min_and_6_h`` |
| SC3 | ``test_two_ticks_at_the_same_moment_make_one_run`` |
| SC4 | ``test_a_changed_row_reaches_the_mirror_at_the_next_tick_and_no_other_row_is_written`` |
| SC5 | ``test_a_soft_delete_leaves_the_mirror_at_the_next_tick`` |
| SC6 | ``test_a_walk_resumes_from_its_state_and_a_spent_budget_pauses_it``, and the ``list_ids`` tests of ``test_crm_source_salesforce.py`` |
| SC7 | ``test_a_purge_leaves_after_two_complete_walks``, ``test_each_guard_of_the_walk_refuses_its_case`` |
| SC8 | ``test_with_only_org_a_in_the_flag_org_b_gets_no_call_and_no_write`` |
| SC9 | ``test_a_source_host_change_stops_the_run_before_a_delete`` (MIR-12a, MS2) |

Each MIR-1c test names in its docstring the mutation that turns it red.

MIR-2b (the include list, SD1 to SD8) adds:

| Row | Tests |
|---|---|
| SD1 | ``test_either_flag_off_is_404_on_each_route``, ``test_a_member_with_no_manage_is_refused`` (the PUT is in ``_ROUTES``), ``test_the_include_route_writes_the_list_and_the_state_shows_it`` |
| SD2 | ``test_each_bad_include_is_refused_and_writes_nothing``, ``test_with_no_discovered_list_the_include_route_answers_409`` |
| SD3 | ``test_the_include_route_writes_the_list_and_the_state_shows_it`` |
| SD4, SD8 | ``test_a_tick_reads_only_the_included_objects_and_keeps_the_others`` |
| SD5 | ``test_a_tick_reads_only_the_included_objects_and_keeps_the_others``, ``test_an_object_put_back_needs_two_new_walks_before_a_row_goes`` |
| SD6 | ``test_the_delete_and_the_start_over_remove_the_list_and_a_setup_change_keeps_it`` |
| SD7 | ``test_org_b_cannot_change_or_see_the_list_of_org_a``, ``test_a_spoofed_org_in_the_request_reaches_no_list_of_another_org`` |

Each MIR-2b test names in its docstring the mutation that turns it red.

Each security row fails without its code. The mutation that breaks it:

- SB3: drop ``organization_id`` from ``_COUNTS_SQL`` and run with the RLS off,
  or bind the run to the org of the request.
- SB4: let :func:`salesforce_mirror._owned` skip the ``run_id`` check.
- SB5: pass a fixed budget into the adapter.
- SB6: drop ``require_salesforce_mirror`` from the router.
- SB7 to SB9: drop the ``salesforce`` filter of any of the seven paths, or of
  ``modules._HELD_SQL`` and ``_COUNTS_SQL``.
- §4.1: drop the plain-against-sealed check of ``_source_for``.
- MS1: drop ``source_host`` from ``_Run.summary`` or from the cursor state of
  ``_read_object`` or ``_skip``.
- MS2: let ``_source_changed`` return False, or drop the ``copy`` case, or
  pass the bare ``refresh`` to the adapter in place of ``_same_host``.
- MS4: drop ``secret_fields`` from the cursor state of ``_read_object``.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import csv
import io
import json
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.integrations_salesforce_mirror", reason="gateway not installed")

from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_reset_r8 import ALL as CRM_TABLES
from tests.unit.test_crm_source_salesforce import (
    BASE,
    HOST,
    ORIGIN,
    PUBLIC_IP,
    T1,
    T2,
    T3,
    Org,
    fdef,
    gentry,
    std_fields,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

ADMIN = "admin@sf-mirror-r8.test"
TOKEN = "00DSFR8000000001!AQ4AQSentinelMirrorToken7731zz"
SECRET = "SentinelMirrorClientSecret7731zz"
USER_A = "005A00000000001AAA"
USER_OUT = "005A00000000002AAA"
T4 = "2026-01-01T13:00:00.000+0000"
T5 = "2026-01-01T14:00:00.000+0000"
#: The Salesforce org ids of the token answer (MIR-4, MR5).
SF_ORG = "00D5g000004AAAA"
SF_ORG_OTHER = "00D5g000004BBBB"

REAL_CLIENT = httpx.AsyncClient

#: What the tests clean after each run: every CRM table and the connections.
_TABLES = (*CRM_TABLES, "integration_connections")


# ── The org double and the switches ─────────────────────────────────────────


def _account_rows(n: int, *, owner: str = USER_A, times: list[str] | None = None) -> list[dict[str, Any]]:
    stamps = times or [T1, T2, T3, T4, T5][:n]
    return [{"Id": f"001A{i:014d}", "Name": f"Account {i}", "SystemModstamp": stamps[i],
             "CreatedDate": T1, "LastModifiedDate": stamps[i], "OwnerId": owner,
             "IsDeleted": False} for i in range(n)]


def _seed_double(o: Org, *, accounts: int = 3) -> None:
    """Account, Contact and User, a denied object and an object the org
    refuses."""
    o.add("Account", [*std_fields(), fdef("Name", nameField=True), fdef("CreatedDate", "datetime"),
                      fdef("LastModifiedDate", "datetime"), fdef("OwnerId", "reference"),
                      fdef("Industry", "picklist", picklistValues=[
                          {"value": "Tech", "label": "Technology", "active": True}])],
          _account_rows(accounts))
    o.objects["Account"].fields = [f for f in o.objects["Account"].fields
                                   if not (f["name"] == "Name" and "nameField" not in f)]
    o.add("Contact", [*std_fields(), fdef("Email", "email")],
          [{"Id": f"003A{i:014d}", "Name": f"Contact {i}", "SystemModstamp": t,
            "Email": f"c{i}@example.test", "IsDeleted": False} for i, t in enumerate([T1, T2])])
    o.add("User", [fdef("Id", "id"), fdef("Username"), fdef("Name"), fdef("Email", "email"),
                   fdef("IsActive", "boolean"), fdef("UserType"),
                   fdef("LastModifiedDate", "datetime"), fdef("SystemModstamp", "datetime")],
          [{"Id": USER_A, "Username": "u1", "Name": "Owner", "Email": "", "IsActive": True,
            "UserType": "Standard", "LastModifiedDate": T1, "SystemModstamp": T1},
           {"Id": USER_OUT, "Username": "u2", "Name": "Out", "Email": "out@else.test",
            "IsActive": True, "UserType": "Standard", "LastModifiedDate": T1,
            "SystemModstamp": T1}])
    o.extra_global = [gentry("LoginHistory"), gentry("Hidden__c")]


@pytest.fixture
def sf(promoted, monkeypatch):
    """The switches on, a key for the blob, the org double, cleaned after."""
    import acb_audit
    import acb_llm.key_store as key_store
    from acb_common import get_settings
    from gateway import outbound_guard
    from gateway.crm_sync import salesforce_mirror

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    settings = get_settings()
    for name, value in {
        "api_connections_orgs": "*",
        "salesforce_mirror_orgs": "*",
        "acb_master_key": "sf-mirror-r8-master-key-for-the-blob",
        "crm_module_find_orgs": "*",
        "crm_catalogue_orgs": "*",
    }.items():
        monkeypatch.setattr(settings, name, value, raising=False)
    monkeypatch.setattr(key_store, "_store", None)

    o = Org()
    _seed_double(o)

    def _resolve(host: str, port: int) -> list[str]:
        o.lookups.append(host)
        return [PUBLIC_IP]

    def _client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        # Only the guard's client goes to the double. A test's own ASGI client
        # keeps its transport.
        if "transport" not in kwargs:
            kwargs["transport"] = httpx.MockTransport(o.handle)
        return REAL_CLIENT(*args, **kwargs)

    monkeypatch.setattr(outbound_guard, "_resolve", _resolve)
    monkeypatch.setattr(outbound_guard, "_is_local_address", lambda _a: False)
    monkeypatch.setattr(httpx, "AsyncClient", _client)
    audits: list[Any] = []
    monkeypatch.setattr(acb_audit, "record", audits.append)
    salesforce_mirror._runs.clear()
    promoted.sf = o
    promoted.audits = audits
    yield promoted
    salesforce_mirror._runs.clear()
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            for table in _TABLES:
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                          {"o": org})


# ── Helpers ─────────────────────────────────────────────────────────────────


def _dsn(p: Any) -> str:
    return p.app_url.render_as_string(hide_password=False)


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role, so RLS is bypassed")


def _user(org: str, *perms: str, email: str = ADMIN) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, access=build_access(list(perms)),
                       organization_id=org)


def _admin(org: str) -> Any:
    return _user(org, "feature:crm", "admin:access:manage", "feature:integrations",
                 "integrations:manage")


_APP: Any = None


def _app() -> Any:
    global _APP
    if _APP is None:
        from fastapi import FastAPI
        from gateway.routes import crm as crm_package
        from gateway.routes import integrations_salesforce_mirror as sf_routes

        app = FastAPI()
        app.include_router(crm_package.router)
        app.include_router(sf_routes.router)
        _APP = app
    return _APP


async def _call(p: Any, user: Any, method: str, path: str, body: Any = None,
                headers: dict[str, str] | None = None) -> httpx.Response:
    """One request through the real routers, as *user*, then each run that it
    started, inside the same engine scope. The tenant comes from the user."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from gateway.crm_sync import salesforce_mirror

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = _app()
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_dsn(p)):
            async with REAL_CLIENT(transport=httpx.ASGITransport(app=app),
                                   base_url="http://gateway.test") as client:
                res = await client.request(method, path, json=body, headers=headers)
            tasks = [t for t in salesforce_mirror._runs.values() if t is not None]
            if tasks:
                await asyncio.gather(*tasks)
            return res
    finally:
        release_tenant(scope)


async def _connect(p: Any, org: str, *, plain_domain: str | None = None,
                   origin: str = ORIGIN, org_id: str = SF_ORG) -> None:
    """An API-11 row of *org*, sealed as the connect route seals it, with the
    Salesforce org id of the token answer (MR5). A second call is a
    reconnect, to *origin* and *org_id*."""
    from acb_common.db import tenant_session
    from gateway.connections import store
    from gateway.connections.api import connect
    from gateway.connections.api.salesforce import SALESFORCE
    from gateway.crm_sources.base import SourceCredential

    meta = {**connect.client_meta(SALESFORCE, origin, "3MVG9mirrorclient"),
            connect.META_SOURCE_ORG_ID: org_id}
    credential = SourceCredential(
        access_token=TOKEN, refresh_token="", provider_meta=meta, client_secret=SECRET,
        expires_at=datetime.now(UTC) + timedelta(days=1))
    async with tenant_engine_scope(_dsn(p)), tenant_session(org) as db:
        await store.save_credential(db, org, "api:salesforce", "integrations", credential,
                                    connected_by=ADMIN, scopes=())
    if plain_domain is not None:
        with p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE integration_connections SET provider_meta = provider_meta || "
                "jsonb_build_object('api_domain', CAST(:d AS text)) "
                "WHERE organization_id = CAST(:o AS uuid) AND provider = 'api:salesforce'"),
                {"o": org, "d": plain_domain})


async def _run(p: Any, org: str) -> str:
    """One run of the mirror of *org*, to its end. Returns its status."""
    from gateway.crm_sync import salesforce_mirror

    async with tenant_engine_scope(_dsn(p)):
        run_id = await salesforce_mirror.start(org)
        task = salesforce_mirror._runs[run_id]
        assert task is not None
        return await task


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return c.execute(text(sql), params).all()


def _sf_counts(p: Any, org: str) -> dict[str, int]:
    return {r.module: int(r.n) for r in _q(
        p, "SELECT module, count(*) AS n FROM crm_module_records WHERE organization_id = "
           "CAST(:o AS uuid) AND ext_source = 'salesforce' GROUP BY module", o=org)}


def _cursor(p: Any, org: str, key: str) -> dict[str, Any] | None:
    rows = _q(p, "SELECT cursor_state FROM crm_sync_cursors WHERE organization_id = "
                 "CAST(:o AS uuid) AND module = :k", o=org, k=key)
    if not rows:
        return None
    state = rows[0].cursor_state
    return json.loads(state) if isinstance(state, str) else dict(state or {})


def _set_cursor(p: Any, org: str, key: str, state: dict[str, Any]) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_sync_cursors (organization_id, module, last_run_at, last_status, "
            "cursor_state) VALUES (CAST(:o AS uuid), :k, now(), 'ok', CAST(:s AS jsonb)) "
            "ON CONFLICT (organization_id, module) DO UPDATE SET cursor_state = "
            "EXCLUDED.cursor_state"), {"o": org, "k": key, "s": json.dumps(state)})


def _hold_lock(p: Any, org: str, *, minutes_ago: float = 0.0) -> str:
    """A live run of *org* (or a stale one), written as the claim writes it."""
    run_id = str(uuid.uuid4())
    beat = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    _set_cursor(p, org, "salesforce:lock", {"run_id": run_id, "heartbeat": beat.isoformat()})
    return run_id


def _queries_of(o: Org, sobject: str) -> list[str]:
    """The reads of changes of *sobject*. MIR-1c leaves out the count, the
    delete feed and the id walk."""
    return [q for q in o.queries() if f" FROM {sobject}" in q and "COUNT()" not in q
            and "IsDeleted = true" not in q and not q.startswith("SELECT Id FROM")]


# ── SB1 ─────────────────────────────────────────────────────────────────────


async def test_a_full_run_writes_each_object_and_its_fields_with_counts(sf, app_engine) -> None:
    _assert_non_priv(app_engine)
    # The Salesforce user USER_A has the email of a member of org A.
    sf.sf.objects["User"].rows[0]["Email"] = sf.owner_email.upper()
    await _connect(sf, sf.org_a)
    res = await _call(sf, _admin(sf.org_a), "POST", "/integrations/api/salesforce/mirror/sync")
    assert res.status_code == 202, res.text

    assert _sf_counts(sf, sf.org_a) == {"SF_Account": 3, "SF_Contact": 2, "SF_User": 2}
    rows = _q(sf, "SELECT ext_id, name, owner_email, ext_url, ext_modified_at, fields "
                  "FROM crm_module_records WHERE organization_id = CAST(:o AS uuid) "
                  "AND module = 'SF_Account' ORDER BY ext_id", o=sf.org_a)
    assert [r.name for r in rows] == ["Account 0", "Account 1", "Account 2"]
    assert {r.owner_email for r in rows} == {sf.owner_email}
    assert rows[0].ext_url == f"{ORIGIN}/{rows[0].ext_id}"
    assert rows[0].fields["Industry"] is None and "attributes" not in rows[0].fields
    defs = _q(sf, "SELECT key, type, source, options FROM crm_field_defs WHERE organization_id "
                  "= CAST(:o AS uuid) AND entity = 'module:SF_Account' ORDER BY key", o=sf.org_a)
    assert {d.source for d in defs} == {"salesforce"}
    assert {d.key for d in defs} >= {"Id", "Name", "Industry", "OwnerId", "SystemModstamp"}
    industry = next(d for d in defs if d.key == "Industry")
    assert industry.type == "picklist" and industry.options == [{"label": "Technology", "value": "Tech"}]
    # No row of crm_sync_runs: the Zoho cutover reads the newest row there.
    assert _q(sf, "SELECT 1 FROM crm_sync_runs WHERE organization_id = CAST(:o AS uuid)",
              o=sf.org_a) == []

    state = await _call(sf, _admin(sf.org_a), "GET", "/integrations/api/salesforce/mirror")
    assert state.status_code == 200, state.text
    body = state.json()
    assert body["active"] is False
    assert body["run"]["status"] == "ok" and body["run"]["code"] is None
    read = [o for o in body["objects"] if not o["skipped"]]
    assert {o["name"]: o["count"] for o in read} == {"Account": 3, "Contact": 2, "User": 2}
    assert all(o["done"] for o in read)
    assert {o["name"]: o["skipped"] for o in body["objects"] if o["skipped"]} == {
        "Hidden__c": "NOT_FOUND"}
    skipped = {s["name"]: s["code"] for s in body["skipped"]}
    assert skipped == {"LoginHistory": "denied", "Hidden__c": "NOT_FOUND"}
    assert body["budget"]["spent_24h"] == body["run"]["calls"] > 0
    # The state names no record value and no token.
    for sentinel in ("Account 0", TOKEN, SECRET, "c0@example.test"):
        assert sentinel not in state.text
    assert [a.action for a in sf.audits] == ["integration.salesforce_mirror.sync"]


async def test_a_plain_host_that_differs_from_the_sealed_one_sends_nothing(sf, app_engine) -> None:
    """§4.1 (E2): the run refuses a row whose plain host is not the sealed one."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a, plain_domain="https://other.my.salesforce.com")
    assert await _run(sf, sf.org_a) == "failed"
    assert sf.sf.requests == [] and sf.sf.lookups == []
    assert _cursor(sf, sf.org_a, "salesforce:run")["code"] == "untrusted_host"
    assert _sf_counts(sf, sf.org_a) == {}


# ── MS1, MS2 and MS4 (MIR-12a): the copy names its source ───────────────────

#: Another My Domain host, of another Salesforce org.
OTHER_HOST = "beta-dev-ed.develop.my.salesforce.com"
OTHER_ORIGIN = f"https://{OTHER_HOST}"


def _object_cursors(p: Any, org: str) -> dict[str, dict[str, Any]]:
    rows = _q(p, "SELECT module, cursor_state FROM crm_sync_cursors WHERE organization_id = "
                 "CAST(:o AS uuid) AND module LIKE 'salesforce:obj:%' ORDER BY module", o=org)
    return {r.module: (json.loads(r.cursor_state) if isinstance(r.cursor_state, str)
                       else dict(r.cursor_state or {})) for r in rows}


def _copy_snapshot(p: Any, org: str) -> Any:
    """Every record, field and object cursor of the copy, with its stamps."""
    records = _q(p, "SELECT module, ext_id, updated_at, fields FROM crm_module_records WHERE "
                    "organization_id = CAST(:o AS uuid) ORDER BY module, ext_id", o=org)
    fields = _q(p, "SELECT entity, key, updated_at FROM crm_field_defs WHERE organization_id = "
                   "CAST(:o AS uuid) ORDER BY entity, key", o=org)
    cursors = _q(p, "SELECT module, cursor_state, last_run_at FROM crm_sync_cursors WHERE "
                    "organization_id = CAST(:o AS uuid) AND module LIKE 'salesforce:obj:%' "
                    "ORDER BY module", o=org)
    return [tuple(r) for r in records], [tuple(r) for r in fields], [
        (r.module, json.dumps(r.cursor_state, sort_keys=True, default=str), r.last_run_at)
        for r in cursors]


def _answer_on_the_other_host(o: Org) -> None:
    """The double answers on :data:`OTHER_HOST` too, as the other org."""
    real = o.handle

    def _handle(request: httpx.Request) -> httpx.Response:
        if request.headers.get("host") == OTHER_HOST:
            request.headers["host"] = HOST
        return real(request)

    o.handle = _handle  # type: ignore[method-assign]


async def test_each_run_writes_the_sealed_host_as_source_host(sf, app_engine) -> None:
    """MS1: the run summary and each object cursor, read or skipped, name the
    sealed host. A request body names no host: the route takes none."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    res = await _call(sf, _admin(sf.org_a), "POST", "/integrations/api/salesforce/mirror/sync",
                      {"source_host": OTHER_ORIGIN, "api_domain": OTHER_ORIGIN})
    assert res.status_code == 202, res.text
    assert _cursor(sf, sf.org_a, "salesforce:run")["source_host"] == ORIGIN
    cursors = _object_cursors(sf, sf.org_a)
    # Account, Contact and User are read. Hidden__c is skipped with a cursor.
    assert set(cursors) == {"salesforce:obj:Account", "salesforce:obj:Contact",
                            "salesforce:obj:User", "salesforce:obj:Hidden__c"}
    assert {k: c["source_host"] for k, c in cursors.items()} == dict.fromkeys(cursors, ORIGIN)
    # The state shows no host.
    state = await _call(sf, _admin(sf.org_a), "GET", "/integrations/api/salesforce/mirror")
    assert HOST not in state.text and state.json()["run"]["next_step"] is None


async def test_the_status_counts_each_secret_field(sf, app_engine) -> None:
    """MS4: a field with a secret name is not in the copy, and the state
    counts it for its object."""
    _assert_non_priv(app_engine)
    sf.sf.objects["Account"].fields += [fdef("Api_Key__c"), fdef("Client_Secret__c")]
    for row in sf.sf.objects["Account"].rows:
        row["Api_Key__c"] = "SentinelApiKeyValue7731"
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    assert _q(sf, "SELECT count(*) AS n FROM crm_module_records WHERE organization_id = "
                  "CAST(:o AS uuid) AND fields::text LIKE '%Sentinel%'", o=sf.org_a)[0].n == 0
    assert _q(sf, "SELECT count(*) AS n FROM crm_field_defs WHERE organization_id = "
                  "CAST(:o AS uuid) AND key IN ('Api_Key__c', 'Client_Secret__c')",
              o=sf.org_a)[0].n == 0
    state = (await _call(sf, _admin(sf.org_a), "GET", "/integrations/api/salesforce/mirror")).json()
    counted = {o["name"]: o["secret_fields"] for o in state["objects"]}
    assert counted["Account"] == 2 and counted["Contact"] == 0
    # The status names each field that it left out (review round 2).
    named = {o["name"]: o["secret_field_names"] for o in state["objects"]}
    assert named["Account"] == ["Api_Key__c", "Client_Secret__c"] and named["Contact"] == []


async def test_a_run_against_another_host_stops_and_writes_nothing(sf, app_engine) -> None:
    """MS2: a reconnect to another Salesforce org stops the next run with
    ``source_changed``. It writes no record, no field and no object cursor,
    and it sends no read. The state names the code and the next step. The
    stop holds until the delete of the copy, and then a new run starts."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    before = _copy_snapshot(sf, sf.org_a)
    await _connect(sf, sf.org_a, origin=OTHER_ORIGIN)
    _answer_on_the_other_host(sf.sf)
    sf.sf.requests.clear()

    for _ in range(2):  # the stop holds
        assert await _run(sf, sf.org_a) == "stopped"
        last = _cursor(sf, sf.org_a, "salesforce:run")
        assert last["code"] == "source_changed" and last["source_host"] == ORIGIN
        assert last["written"] == 0 and last["calls"] == 0
        assert sf.sf.requests == [], "no read of the other org"
        assert _copy_snapshot(sf, sf.org_a) == before
        assert _cursor(sf, sf.org_a, "salesforce:lock")["run_id"] is None

    state = await _call(sf, _admin(sf.org_a), "GET", "/integrations/api/salesforce/mirror")
    run = state.json()["run"]
    assert run["status"] == "stopped" and run["code"] == "source_changed"
    assert "Delete the copy, then sync again" in run["next_step"]
    assert HOST not in state.text and OTHER_HOST not in state.text

    deleted = await _call(sf, _admin(sf.org_a), "DELETE", "/integrations/api/salesforce/mirror")
    assert deleted.status_code == 200, deleted.text
    assert await _run(sf, sf.org_a) == "ok"
    assert _cursor(sf, sf.org_a, "salesforce:run")["source_host"] == OTHER_ORIGIN
    assert {c["source_host"] for c in _object_cursors(sf, sf.org_a).values()} == {OTHER_ORIGIN}
    assert _sf_counts(sf, sf.org_a)["SF_Account"] == 3
    assert set(sf.sf.lookups) == {HOST, OTHER_HOST}


async def test_the_start_over_clears_the_source_and_a_new_run_starts(sf, app_engine) -> None:
    """MS2: the CRM start over clears the stored source too."""
    _assert_non_priv(app_engine)
    _seed_zoho(sf, sf.org_a, mode="mirror")
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    await _connect(sf, sf.org_a, origin=OTHER_ORIGIN)
    _answer_on_the_other_host(sf.sf)
    assert await _run(sf, sf.org_a) == "stopped"
    assert _cursor(sf, sf.org_a, "salesforce:run")["code"] == "source_changed"

    done = await _call(sf, _admin(sf.org_a), "POST", "/crm/reset",
                       {"confirm": "DELETE", "then": "none"})
    assert done.status_code == 200, done.text
    assert _cursor(sf, sf.org_a, "salesforce:run") is None
    assert await _run(sf, sf.org_a) == "ok"
    assert _cursor(sf, sf.org_a, "salesforce:run")["source_host"] == OTHER_ORIGIN


async def test_each_run_writes_the_sealed_org_id_beside_the_host(sf, app_engine) -> None:
    """MR5 (MIR-4): the run summary and each object cursor name the sealed
    Salesforce org id. Mutation: drop ``source_org_id`` from ``_Run.summary``
    or from the cursor state of ``_read_object`` or ``_skip``."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    assert _cursor(sf, sf.org_a, "salesforce:run")["source_org_id"] == SF_ORG
    cursors = _object_cursors(sf, sf.org_a)
    assert "salesforce:obj:Hidden__c" in cursors
    assert {c["source_org_id"] for c in cursors.values()} == {SF_ORG}
    state = await _call(sf, _admin(sf.org_a), "GET", "/integrations/api/salesforce/mirror")
    assert SF_ORG not in state.text


async def test_a_run_against_another_org_on_the_same_host_stops(sf, app_engine) -> None:
    """MR5 (MIR-4): a sandbox refresh keeps the host and makes a new org. The
    next run stops with ``source_changed``, sends no read and writes
    nothing. Mutation: let ``_source_changed`` compare the host only."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    before = _copy_snapshot(sf, sf.org_a)
    await _connect(sf, sf.org_a, org_id=SF_ORG_OTHER)
    sf.sf.requests.clear()
    assert await _run(sf, sf.org_a) == "stopped"
    last = _cursor(sf, sf.org_a, "salesforce:run")
    assert last["code"] == "source_changed" and last["source_org_id"] == SF_ORG
    assert sf.sf.requests == [] and _copy_snapshot(sf, sf.org_a) == before


@pytest.mark.parametrize("host", ["same", "other"])
async def test_a_copy_with_no_org_id_stops_with_the_cause_of_its_host(
        sf, app_engine, host) -> None:
    """MR5, round 3: a copy of MIR-1b or MIR-12a names a host and no org id.
    On the same host the run stops with ``copy_org_unknown``. It does NOT
    adopt the org id of the credential, because a sandbox refresh keeps the
    host and makes a new org. On another host it stops with
    ``source_changed``. Each writes nothing. Mutations: let a missing stored
    org id pass, or give one code for both hosts."""
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    with sf.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE crm_sync_cursors SET cursor_state = cursor_state - 'source_org_id' "
            "WHERE organization_id = CAST(:o AS uuid) AND module LIKE 'salesforce:%'"),
            {"o": sf.org_a})
    if host == "other":
        await _connect(sf, sf.org_a, origin=OTHER_ORIGIN)
        _answer_on_the_other_host(sf.sf)
    before = _copy_snapshot(sf, sf.org_a)
    sf.sf.requests.clear()
    assert await _run(sf, sf.org_a) == "stopped"
    code = salesforce_mirror.COPY_ORG_UNKNOWN if host == "same" else "source_changed"
    last = _cursor(sf, sf.org_a, "salesforce:run")
    assert last["code"] == code
    assert last.get("source_org_id") is None, "no org id is adopted"
    assert sf.sf.requests == [] and _copy_snapshot(sf, sf.org_a) == before
    cursors = _object_cursors(sf, sf.org_a)
    assert all("source_org_id" not in c for c in cursors.values())
    state = await _call(sf, _admin(sf.org_a), "GET", "/integrations/api/salesforce/mirror")
    assert state.json()["run"]["next_step"] == salesforce_mirror.NEXT_STEPS[code]


async def test_a_refresh_to_another_org_during_a_run_writes_nothing_more(
        sf, app_engine, monkeypatch) -> None:
    """MR5 (MIR-4): a refresh during the run that brings the same host and
    another org id stops the run in the refresh, before the next request.
    Mutation: let ``_same_host`` compare the host only, and drop the org
    from ``_check_source``."""
    import dataclasses

    from gateway.connections.api import connect
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    real = salesforce_mirror._refresh_for

    def _refresh_for(org: str, row_id: str) -> Any:
        inner = real(org, row_id)
        calls = {"n": 0}

        async def _refresh() -> Any:
            calls["n"] += 1
            found = await inner()
            if calls["n"] == 1 or found is None:
                return found
            meta = {**found.provider_meta, connect.META_SOURCE_ORG_ID: SF_ORG_OTHER}
            return dataclasses.replace(found, provider_meta=meta)
        return _refresh

    monkeypatch.setattr(salesforce_mirror, "_refresh_for", _refresh_for)

    def _expire_at_contact(request: httpx.Request) -> httpx.Response | None:
        if request.url.path.endswith("/Contact/describe"):
            return httpx.Response(401, json=[{"errorCode": "INVALID_SESSION_ID", "message": "x"}])
        return None

    sf.sf.hook = _expire_at_contact
    assert await _run(sf, sf.org_a) == "stopped"
    last = _cursor(sf, sf.org_a, "salesforce:run")
    assert last["code"] == "source_changed" and last["source_org_id"] == SF_ORG
    assert set(_object_cursors(sf, sf.org_a)) == {"salesforce:obj:Account"}
    assert sf.sf.requests[-1].url.path.endswith("/Contact/describe"), "no request after the 401"


async def test_a_credential_with_no_org_id_asks_one_new_token(sf, app_engine, monkeypatch) -> None:
    """MR5 (MIR-4): a token from before MIR-4 holds no org id. The run asks
    for one new token, which seals it, and then reads. Mutation: drop the
    org id case of ``_needs_refresh``."""
    import dataclasses

    from gateway.connections import api_egress
    from gateway.connections.api import connect

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    asked: list[str] = []

    def _refresher(_template: Any) -> Any:
        async def _new(credential: Any) -> Any:
            asked.append("token")
            meta = {**credential.provider_meta, connect.META_SOURCE_ORG_ID: SF_ORG}
            return dataclasses.replace(credential, provider_meta=meta)
        return _new

    # The blob still holds the org id of the connect helper. Seal one with none.
    from acb_common.db import tenant_session
    from gateway.connections import store

    async with tenant_engine_scope(_dsn(sf)), tenant_session(sf.org_a) as db:
        row = await store.get(db, sf.org_a, "api:salesforce", "integrations")
        old = await store.load_credential_locked(db, sf.org_a, row.id)
        meta = {k: v for k, v in old.provider_meta.items() if k != connect.META_SOURCE_ORG_ID}
        await store.update_tokens(db, sf.org_a, row.id, dataclasses.replace(old, provider_meta=meta))
    monkeypatch.setattr(api_egress, "refresher", _refresher)
    assert await _run(sf, sf.org_a) == "ok"
    assert asked == ["token"]
    assert _cursor(sf, sf.org_a, "salesforce:run")["source_org_id"] == SF_ORG


async def test_a_token_with_no_org_id_stops_with_its_own_code_and_keeps_the_copy(
        sf, app_engine, monkeypatch) -> None:
    """MR5, round 2 F2: a token answer with no ``id`` URL names no org. The
    run stops with ``org_id_unknown``, and its next step says to sync once
    more and not to delete the copy. Nothing is written. Mutation: let the
    runner raise ``SourceChanged()`` with the default code."""
    import dataclasses

    from acb_common.db import tenant_session
    from gateway.connections import api_egress, store
    from gateway.connections.api import connect
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    before = _copy_snapshot(sf, sf.org_a)

    def _no_id(credential: Any) -> Any:
        meta = {k: v for k, v in credential.provider_meta.items()
                if k != connect.META_SOURCE_ORG_ID}
        return dataclasses.replace(credential, provider_meta=meta)

    def _refresher(_template: Any) -> Any:
        async def _new(credential: Any) -> Any:
            return _no_id(credential)
        return _new

    async with tenant_engine_scope(_dsn(sf)), tenant_session(sf.org_a) as db:
        row = await store.get(db, sf.org_a, "api:salesforce", "integrations")
        old = await store.load_credential_locked(db, sf.org_a, row.id)
        await store.update_tokens(db, sf.org_a, row.id, _no_id(old))
    monkeypatch.setattr(api_egress, "refresher", _refresher)
    sf.sf.requests.clear()
    assert await _run(sf, sf.org_a) == "stopped"
    last = _cursor(sf, sf.org_a, "salesforce:run")
    assert last["code"] == salesforce_mirror.ORG_ID_UNKNOWN
    assert sf.sf.requests == [] and _copy_snapshot(sf, sf.org_a) == before
    state = await _call(sf, _admin(sf.org_a), "GET", "/integrations/api/salesforce/mirror")
    step = state.json()["run"]["next_step"]
    assert step == salesforce_mirror.NEXT_STEPS[salesforce_mirror.ORG_ID_UNKNOWN]
    assert "If this stays after a sync" in step and "Do not delete the copy" in step


async def test_an_unreadable_blob_stops_with_the_reconnect_step_and_keeps_the_copy(
        sf, app_engine) -> None:
    """MR5, round 2 F2: a sealed blob that does not open (a changed master
    key) stops the run with ``needs_reconnect``. Its next step says to
    connect again and not to delete the copy. Nothing is written."""
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    before = _copy_snapshot(sf, sf.org_a)
    with sf.admin_engine.begin() as c:
        c.execute(text("UPDATE integration_connections SET credentials_encrypted = 'not-a-blob' "
                       "WHERE organization_id = CAST(:o AS uuid)"), {"o": sf.org_a})
    sf.sf.requests.clear()
    assert await _run(sf, sf.org_a) == "stopped"
    assert _cursor(sf, sf.org_a, "salesforce:run")["code"] == "needs_reconnect"
    assert sf.sf.requests == [] and _copy_snapshot(sf, sf.org_a) == before
    state = await _call(sf, _admin(sf.org_a), "GET", "/integrations/api/salesforce/mirror")
    step = state.json()["run"]["next_step"]
    assert step == salesforce_mirror.NEXT_STEPS[salesforce_mirror.CREDENTIAL_UNREADABLE]
    assert "connects Salesforce again" in step and "Do not delete the copy" in step


@pytest.mark.parametrize("shape", ["cursors_with_no_host", "records_with_no_cursor"])
async def test_a_copy_with_no_source_host_counts_as_changed(sf, app_engine, shape) -> None:
    """MS2: a copy of MIR-1b names no host, so a run cannot prove that the
    connection reads the same org. It stops, and writes nothing."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    with sf.admin_engine.begin() as c:
        if shape == "cursors_with_no_host":
            c.execute(text(
                "UPDATE crm_sync_cursors SET cursor_state = cursor_state - 'source_host' "
                "WHERE organization_id = CAST(:o AS uuid) AND module LIKE 'salesforce:%'"),
                {"o": sf.org_a})
        else:
            c.execute(text(
                "DELETE FROM crm_sync_cursors WHERE organization_id = CAST(:o AS uuid) "
                "AND module LIKE 'salesforce:%' AND module <> 'salesforce:budget'"),
                {"o": sf.org_a})
    before = _copy_snapshot(sf, sf.org_a)
    sf.sf.requests.clear()
    assert await _run(sf, sf.org_a) == "stopped"
    assert _cursor(sf, sf.org_a, "salesforce:run")["code"] == "source_changed"
    assert sf.sf.requests == []
    assert _copy_snapshot(sf, sf.org_a) == before


async def test_a_refresh_to_another_host_during_a_run_writes_nothing_more(
        sf, app_engine, monkeypatch) -> None:
    """MS2: a refresh during a run that brings the host of another org stops
    the run before the next write. The page of the other org is not written."""
    from gateway.crm_sources.salesforce import client as sf_client

    _assert_non_priv(app_engine)
    sf.sf.objects["Account"].rows = _account_rows(5)
    monkeypatch.setattr(sf_client, "PAGE_ROWS", 2)
    await _connect(sf, sf.org_a)
    _answer_on_the_other_host(sf.sf)
    _refresh_to_the_other_host(monkeypatch)
    pages = {"n": 0}

    def _expire_on_page_two(request: httpx.Request) -> httpx.Response | None:
        q = request.url.params.get("q", "")
        if " FROM Account" in q and "COUNT()" not in q:
            pages["n"] += 1
            if pages["n"] == 2:
                return httpx.Response(401, json=[{"errorCode": "INVALID_SESSION_ID",
                                                  "message": "x"}])
        return None

    sf.sf.hook = _expire_on_page_two
    assert await _run(sf, sf.org_a) == "stopped"
    assert _cursor(sf, sf.org_a, "salesforce:run")["code"] == "source_changed"
    ids = [r.ext_id for r in _q(sf, "SELECT ext_id FROM crm_module_records WHERE "
                                    "organization_id = CAST(:o AS uuid) ORDER BY ext_id",
                                o=sf.org_a)]
    assert ids == ["001A00000000000000", "001A00000000000001"], "only the first page"
    account = _cursor(sf, sf.org_a, "salesforce:obj:Account")
    assert account["after"] == "001A00000000000001" and account["source_host"] == ORIGIN
    # The guarded refresh raises before the retry, so no request goes to the
    # other org at all (review F1).
    assert OTHER_HOST not in sf.sf.lookups
    assert sf.sf.requests[-1].url.params.get("q", "").count(" FROM Account") == 1


def _refresh_to_the_other_host(monkeypatch: Any) -> None:
    """Each refresh after the first gives the credential of the other org."""
    import dataclasses

    from gateway.crm_sync import salesforce_mirror

    real = salesforce_mirror._refresh_for

    def _refresh_for(org: str, row_id: str) -> Any:
        inner = real(org, row_id)
        calls = {"n": 0}

        async def _refresh() -> Any:
            calls["n"] += 1
            found = await inner()
            if calls["n"] == 1 or found is None:
                return found
            meta = {**found.provider_meta, "api_domain": OTHER_ORIGIN}
            return dataclasses.replace(found, provider_meta=meta)
        return _refresh

    monkeypatch.setattr(salesforce_mirror, "_refresh_for", _refresh_for)


async def test_a_host_change_at_a_describe_writes_no_cursor_and_sends_no_more(
        sf, app_engine, monkeypatch) -> None:
    """MS2, review F1: the probe of the verifier. Account reads on host A.
    The Contact describe gets a 401, and the refresh brings host B, which
    answers 404. No cursor, record, field or summary entry of B is written,
    and no request goes after the 401."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    _refresh_to_the_other_host(monkeypatch)
    o = sf.sf
    real = o.handle

    def _handle(request: httpx.Request) -> httpx.Response:
        if request.headers.get("host") == OTHER_HOST:
            o.before = [httpx.Response(404, json=[{"errorCode": "NOT_FOUND", "message": "x"}])]
            request.headers["host"] = HOST
        return real(request)

    o.handle = _handle  # type: ignore[method-assign]

    def _expire_at_contact(request: httpx.Request) -> httpx.Response | None:
        if request.url.path.endswith("/Contact/describe"):
            return httpx.Response(401, json=[{"errorCode": "INVALID_SESSION_ID", "message": "x"}])
        return None

    o.hook = _expire_at_contact
    assert await _run(sf, sf.org_a) == "stopped"
    last = _cursor(sf, sf.org_a, "salesforce:run")
    assert last["code"] == "source_changed" and last["source_host"] == ORIGIN
    assert "Contact" not in last["skipped"]
    assert set(_object_cursors(sf, sf.org_a)) == {"salesforce:obj:Account"}
    assert _sf_counts(sf, sf.org_a) == {"SF_Account": 3}
    assert _q(sf, "SELECT count(*) AS n FROM crm_field_defs WHERE organization_id = "
                  "CAST(:o AS uuid) AND entity <> 'module:SF_Account'", o=sf.org_a)[0].n == 0
    assert o.requests[-1].url.path.endswith("/Contact/describe"), "no request after the 401"
    assert OTHER_HOST not in o.lookups


@pytest.mark.parametrize("where", ["discover", "describe", "page"])
async def test_the_second_layer_stops_the_run_without_the_guarded_refresh(
        sf, app_engine, monkeypatch, where) -> None:
    """MS2, review C: with ``_same_host`` out of the way, ``_check_source``
    alone stops the run. The answer of host B arrives, and nothing of it is
    written. In the ``discover`` case the summary keeps no object name of B
    (review round 3). Mutations: remove the calls of ``_check_source``, or
    run the check after ``run.skipped.update``."""
    from gateway.crm_sources.salesforce import client as sf_client
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    monkeypatch.setattr(salesforce_mirror, "_same_host", lambda refresh, host, **_k: refresh)
    await _connect(sf, sf.org_a)
    _refresh_to_the_other_host(monkeypatch)
    o = sf.sf
    if where == "discover":
        _answer_on_the_other_host(o)
        calls = {"n": 0}

        def _expire(request: httpx.Request) -> httpx.Response | None:
            if request.url.path.endswith("/sobjects"):
                calls["n"] += 1
                if calls["n"] == 1:
                    return httpx.Response(401, json=[{"errorCode": "INVALID_SESSION_ID",
                                                      "message": "x"}])
            return None
    elif where == "page":
        o.objects["Account"].rows = _account_rows(5)
        monkeypatch.setattr(sf_client, "PAGE_ROWS", 2)
        _answer_on_the_other_host(o)
        pages = {"n": 0}

        def _expire(request: httpx.Request) -> httpx.Response | None:
            q = request.url.params.get("q", "")
            if " FROM Account" in q and "COUNT()" not in q:
                pages["n"] += 1
                if pages["n"] == 2:
                    return httpx.Response(401, json=[{"errorCode": "INVALID_SESSION_ID",
                                                      "message": "x"}])
            return None
    else:
        real = o.handle

        def _handle(request: httpx.Request) -> httpx.Response:
            if request.headers.get("host") == OTHER_HOST:
                o.before = [httpx.Response(404, json=[{"errorCode": "NOT_FOUND",
                                                       "message": "x"}])]
                request.headers["host"] = HOST
            return real(request)

        o.handle = _handle  # type: ignore[method-assign]

        def _expire(request: httpx.Request) -> httpx.Response | None:
            if request.url.path.endswith("/Contact/describe"):
                return httpx.Response(401, json=[{"errorCode": "INVALID_SESSION_ID",
                                                  "message": "x"}])
            return None

    o.hook = _expire
    assert await _run(sf, sf.org_a) == "stopped"
    last = _cursor(sf, sf.org_a, "salesforce:run")
    assert last["code"] == "source_changed" and last["source_host"] == ORIGIN
    assert OTHER_HOST in o.lookups, "the second layer, not the guarded refresh, stopped it"
    if where == "discover":
        # Host B answered the object list (LoginHistory is denied there), and
        # the summary keeps no name of it.
        assert last["skipped"] == {} and last["objects"] == 0
        assert _object_cursors(sf, sf.org_a) == {} and _sf_counts(sf, sf.org_a) == {}
        return
    assert set(_object_cursors(sf, sf.org_a)) == {"salesforce:obj:Account"}
    assert "Contact" not in last["skipped"]
    if where == "page":
        assert _sf_counts(sf, sf.org_a) == {"SF_Account": 2}, "only page 1 of host A"
    else:
        assert _sf_counts(sf, sf.org_a) == {"SF_Account": 3}


# ── Review D: the three reads of module fields that MIR-12a filters ─────────

_SOURCES = {"none": None, "zoho": "zoho", "metorite": "metorite", "sf": "salesforce"}


def _seed_fields(p: Any, org: str, *, entity_of: Any, key_of: Any,
                 retired: bool = False) -> None:
    """One field row for each source of :data:`_SOURCES`, NULL included."""
    with p.admin_engine.begin() as c:
        for name, source in _SOURCES.items():
            c.execute(text(
                "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source, "
                "options, retired_at) VALUES (CAST(:o AS uuid), :e, :k, :k, 'picklist', :s, "
                "CAST(:opt AS jsonb), CASE WHEN :r THEN now() END)"),
                {"o": org, "e": entity_of(name), "k": key_of(name), "s": source, "r": retired,
                 "opt": json.dumps([{"label": name, "value": name}])})


async def test_the_retired_keys_of_a_view_leave_out_salesforce_fields(sf, app_engine) -> None:
    """``views._retired_keys``: a NULL, Zoho or Metorite field counts, and a
    Salesforce field of the same module does not. Mutation: drop its clause."""
    from gateway.routes.crm import views

    _assert_non_priv(app_engine)
    _seed_fields(sf, sf.org_a, entity_of=lambda _n: "module:SF_Account",
                 key_of=lambda n: f"K_{n}", retired=True)

    async def fn(db: Any) -> Any:
        return await views._retired_keys(db, "module:SF_Account")
    assert await _db(sf, sf.org_a, fn) == frozenset({"K_none", "K_zoho", "K_metorite"})


async def test_the_field_probe_of_other_modules_leaves_out_salesforce_fields(
        sf, app_engine) -> None:
    """``field_sql._ELSEWHERE_SQL``: the modules that hold the asked key.
    Mutation: drop its clause."""
    from gateway.routes.crm import field_sql

    _assert_non_priv(app_engine)
    _seed_fields(sf, sf.org_a, entity_of=lambda n: f"module:M_{n}", key_of=lambda _n: "Probe")

    async def fn(db: Any) -> Any:
        rows = (await db.execute(text(field_sql._ELSEWHERE_SQL), {
            "agf_org": sf.org_a, "agf_entities": [f"module:M_{n}" for n in _SOURCES],
            "agf_name": "probe"})).fetchall()
        return sorted(r.entity for r in rows)
    assert await _db(sf, sf.org_a, fn) == ["module:M_metorite", "module:M_none", "module:M_zoho"]


async def test_the_stage_options_leave_out_salesforce_fields(sf, app_engine) -> None:
    """``questions._OPTIONS_SQL``: the options of the stage fields. Mutation:
    drop its clause."""
    from gateway.routes.crm import questions

    _assert_non_priv(app_engine)
    _seed_fields(sf, sf.org_a, entity_of=lambda n: f"module:M_{n}", key_of=lambda _n: "Stage")

    async def fn(db: Any) -> Any:
        rows = (await db.execute(text(questions._OPTIONS_SQL), {
            "org": sf.org_a, "entities": [f"module:M_{n}" for n in _SOURCES],
            "keys": ["Stage"]})).fetchall()
        return sorted(r.entity for r in rows)
    assert await _db(sf, sf.org_a, fn) == ["module:M_metorite", "module:M_none", "module:M_zoho"]


# ── SB2 ─────────────────────────────────────────────────────────────────────


async def test_a_second_run_writes_nothing_new(sf, app_engine) -> None:
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    stamps = _q(sf, "SELECT ext_id, updated_at FROM crm_module_records WHERE organization_id "
                    "= CAST(:o AS uuid) ORDER BY ext_id", o=sf.org_a)
    fields = _q(sf, "SELECT entity, key, updated_at FROM crm_field_defs WHERE organization_id "
                    "= CAST(:o AS uuid) ORDER BY entity, key", o=sf.org_a)
    sf.sf.requests.clear()
    assert await _run(sf, sf.org_a) == "ok"
    assert _q(sf, "SELECT ext_id, updated_at FROM crm_module_records WHERE organization_id "
                  "= CAST(:o AS uuid) ORDER BY ext_id", o=sf.org_a) == stamps
    assert _q(sf, "SELECT entity, key, updated_at FROM crm_field_defs WHERE organization_id "
                  "= CAST(:o AS uuid) ORDER BY entity, key", o=sf.org_a) == fields
    assert _cursor(sf, sf.org_a, "salesforce:run")["written"] == 0
    # The second read of Account starts after its last row.
    (query,) = _queries_of(sf.sf, "Account")
    assert "Id > '001A00000000000002'" in query


async def test_a_stopped_run_resumes_with_no_gap_and_no_repeat(sf, app_engine, monkeypatch) -> None:
    from gateway.crm_sources.salesforce import client as sf_client

    _assert_non_priv(app_engine)
    sf.sf.objects["Account"].rows = _account_rows(5)
    monkeypatch.setattr(sf_client, "PAGE_ROWS", 2)
    await _connect(sf, sf.org_a)
    account_pages = {"n": 0}

    def _limit_on_page_two(request: httpx.Request) -> httpx.Response | None:
        q = request.url.params.get("q", "")
        if " FROM Account" in q and "COUNT()" not in q:
            account_pages["n"] += 1
            if account_pages["n"] == 2:
                return httpx.Response(403, json=[{"errorCode": "REQUEST_LIMIT_EXCEEDED",
                                                  "message": "x"}])
        return None

    sf.sf.hook = _limit_on_page_two
    assert await _run(sf, sf.org_a) == "stopped"
    assert _cursor(sf, sf.org_a, "salesforce:run")["code"] == "REQUEST_LIMIT_EXCEEDED"
    first = [r.ext_id for r in _q(sf, "SELECT ext_id FROM crm_module_records WHERE "
                                      "organization_id = CAST(:o AS uuid) AND module = 'SF_Account' "
                                      "ORDER BY ext_id", o=sf.org_a)]
    assert first == ["001A00000000000000", "001A00000000000001"]
    assert _cursor(sf, sf.org_a, "salesforce:obj:Account")["after"] == "001A00000000000001"

    sf.sf.hook = None
    sf.sf.requests.clear()
    assert await _run(sf, sf.org_a) == "ok"
    ids = [r.ext_id for r in _q(sf, "SELECT ext_id FROM crm_module_records WHERE "
                                    "organization_id = CAST(:o AS uuid) AND module = 'SF_Account' "
                                    "ORDER BY ext_id", o=sf.org_a)]
    assert ids == [f"001A{i:014d}" for i in range(5)], "a gap or a repeat"
    queries = _queries_of(sf.sf, "Account")
    assert "Id > '001A00000000000001'" in queries[0], "the resume must start after page 1"
    assert _cursor(sf, sf.org_a, "salesforce:run")["written"] == 3 + 2 + 2  # Account, Contact, User


async def test_a_cursor_of_another_keyset_reads_the_object_again(sf, app_engine) -> None:
    """SB2: a stored cursor of the keyset ``Id`` on an object whose describe
    names ``SystemModstamp`` now is not sent. The object is read again."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    # The cursor names the host of the connection, so MS2 lets the run go on.
    _set_cursor(sf, sf.org_a, "salesforce:obj:Account",
                {"keyset": "Id", "since": None, "after": "001A00000000000001", "done": True,
                 "source_host": ORIGIN, "source_org_id": SF_ORG})
    assert await _run(sf, sf.org_a) == "ok"
    assert _sf_counts(sf, sf.org_a)["SF_Account"] == 3
    state = _cursor(sf, sf.org_a, "salesforce:obj:Account")
    assert state["keyset"] == "SystemModstamp" and "skipped" not in state


# ── SB3 ─────────────────────────────────────────────────────────────────────


async def test_org_b_reads_starts_and_deletes_nothing_of_org_a(sf, app_engine) -> None:
    from acb_common.db import tenant_session

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    before = _sf_counts(sf, sf.org_a)
    b = _admin(sf.org_b)
    state = await _call(sf, b, "GET", "/integrations/api/salesforce/mirror")
    assert state.status_code == 200
    assert state.json()["objects"] == [] and state.json()["run"] is None
    started = await _call(sf, b, "POST", "/integrations/api/salesforce/mirror/sync")
    assert started.status_code == 409 and started.json()["detail"] == "no_connection"
    deleted = await _call(sf, b, "DELETE", "/integrations/api/salesforce/mirror")
    assert deleted.status_code == 200
    assert deleted.json()["removed"] == {
        "crm_module_records": 0, "crm_field_defs": 0, "crm_sync_cursors": 0}
    assert _sf_counts(sf, sf.org_a) == before
    async with tenant_engine_scope(_dsn(sf)), tenant_session(sf.org_b) as db:
        seen = (await db.execute(text(
            "SELECT count(*) FROM crm_module_records WHERE ext_source = 'salesforce'"))).scalar()
        cursors = (await db.execute(text(
            "SELECT count(*) FROM crm_sync_cursors WHERE module LIKE 'salesforce:%'"))).scalar()
    assert seen == 0 and cursors == 0
    # Each row the run wrote is org A's.
    assert _q(sf, "SELECT DISTINCT organization_id::text AS o FROM crm_module_records "
                  "WHERE ext_source = 'salesforce'") == [(sf.org_a,)]


# ── SB4 ─────────────────────────────────────────────────────────────────────


async def test_a_second_start_answers_409(sf, app_engine) -> None:
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    _hold_lock(sf, sf.org_a)
    res = await _call(sf, _admin(sf.org_a), "POST", "/integrations/api/salesforce/mirror/sync")
    assert res.status_code == 409 and res.json()["detail"] == "run_active"
    assert sf.sf.requests == []
    state = await _call(sf, _admin(sf.org_a), "GET", "/integrations/api/salesforce/mirror")
    assert state.json()["active"] is True


async def test_a_stale_heartbeat_is_taken_over_and_the_old_run_writes_nothing(sf, app_engine) -> None:
    from gateway.crm_sync import salesforce_mirror
    from gateway.crm_sync.runs import RunLost

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    old = _hold_lock(sf, sf.org_a, minutes_ago=16)
    res = await _call(sf, _admin(sf.org_a), "POST", "/integrations/api/salesforce/mirror/sync")
    assert res.status_code == 202, res.text
    assert _sf_counts(sf, sf.org_a)["SF_Account"] == 3
    # The old run's next page write finds the lock taken, and writes nothing.
    run = salesforce_mirror._Run(org=sf.org_a, run_id=old, started_at="x")
    async with tenant_engine_scope(_dsn(sf)):
        with pytest.raises(RunLost):
            async with run.tx() as (db, _):
                await db.execute(text(
                    "DELETE FROM crm_module_records WHERE ext_source = 'salesforce'"))
    assert _sf_counts(sf, sf.org_a)["SF_Account"] == 3


async def test_a_third_run_in_one_process_answers_429(sf, app_engine) -> None:
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    salesforce_mirror._runs.update({"one": None, "two": None})
    res = await _call(sf, _admin(sf.org_a), "POST", "/integrations/api/salesforce/mirror/sync")
    assert res.status_code == 429 and res.json()["detail"] == "too_many_runs"
    assert _cursor(sf, sf.org_a, "salesforce:lock") is None
    salesforce_mirror._runs.pop("one")
    res = await _call(sf, _admin(sf.org_a), "POST", "/integrations/api/salesforce/mirror/sync")
    assert res.status_code == 202


# ── SB5 ─────────────────────────────────────────────────────────────────────


async def test_the_budget_stops_the_run_before_the_call_that_passes_it(sf, app_engine) -> None:
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    hour = datetime.now(UTC).strftime("%Y-%m-%dT%H")
    # A daily limit of 15000 gives 3000 calls in 24 hours. 2995 are spent.
    _set_cursor(sf, sf.org_a, "salesforce:budget", {"limit": 15000, "hours": {hour: 2995}})
    assert salesforce_mirror.allowance(15000) == 3000
    assert await _run(sf, sf.org_a) == "stopped"
    assert _cursor(sf, sf.org_a, "salesforce:run")["code"] == "budget"
    assert len(sf.sf.requests) == 5, "the sixth call passes the budget and must not leave"
    budget = _cursor(sf, sf.org_a, "salesforce:budget")
    assert sum(budget["hours"].values()) == 3000


async def test_a_spent_budget_sends_no_request(sf, app_engine, monkeypatch) -> None:
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    hour = datetime.now(UTC).strftime("%Y-%m-%dT%H")
    _set_cursor(sf, sf.org_a, "salesforce:budget", {"hours": {hour: 500}})
    read: list[str] = []
    real = salesforce_mirror._source_for

    async def _watch(org: str, budget: int) -> Any:
        read.append(org)
        return await real(org, budget)

    monkeypatch.setattr(salesforce_mirror, "_source_for", _watch)
    assert await _run(sf, sf.org_a) == "stopped"
    # The early check: a spent budget reads no credential and builds no adapter.
    assert read == []
    assert sf.sf.requests == []
    assert _cursor(sf, sf.org_a, "salesforce:run")["code"] == "budget"


# ── SB6 ─────────────────────────────────────────────────────────────────────

_ROUTES = (
    ("POST", "/integrations/api/salesforce/mirror/sync"),
    ("GET", "/integrations/api/salesforce/mirror"),
    ("DELETE", "/integrations/api/salesforce/mirror"),
    ("PUT", "/integrations/api/salesforce/mirror/include"),
)


@pytest.mark.parametrize("flag", ["salesforce_mirror_orgs", "api_connections_orgs"])
async def test_either_flag_off_is_404_on_each_route(sf, app_engine, monkeypatch, flag) -> None:
    from acb_common import get_settings

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    monkeypatch.setattr(get_settings(), flag, sf.org_b, raising=False)
    for method, path in _ROUTES:
        res = await _call(sf, _admin(sf.org_a), method, path)
        assert res.status_code == 404, (method, path, res.status_code)
    assert sf.sf.requests == [] and _cursor(sf, sf.org_a, "salesforce:lock") is None


async def test_a_member_with_no_manage_is_refused(sf, app_engine) -> None:
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    member = _user(sf.org_a, "feature:crm", "feature:integrations", "admin:access:manage",
                   email="m@sf-mirror-r8.test")
    for method, path in _ROUTES:
        res = await _call(sf, member, method, path)
        assert res.status_code == 403, (method, path, res.status_code)
    assert sf.sf.requests == []


# ── The Zoho side of an org, for SB7 to SB9 ─────────────────────────────────


def _profile_module(api_name: str, *, custom: bool = False) -> dict[str, Any]:
    return {"api_name": api_name, "tab": api_name, "label": api_name,
            "singular_label": api_name.rstrip("s"), "custom": custom,
            "generated_type": "custom" if custom else "default", "api_supported": True,
            "visible": True, "mirrored": True, "generic": True,
            "scope": "ZohoCRM.modules.custom.READ" if custom
            else f"ZohoCRM.modules.{api_name.lower()}.READ",
            "display_field": "Name"}


#: Products and Quotes, and a Zoho custom module whose API name a Salesforce
#: object also takes (``SF_Contact``), the worst case of a shared name. The
#: run skips Contact with ``name_taken``.
PROFILE = [_profile_module("Products"), _profile_module("Quotes"),
           _profile_module("SF_Contact", custom=True)]


def _seed_zoho(p: Any, org: str, *, mode: str, records: bool = True,
               module: str = "Products", profile: list[dict[str, Any]] | None = None,
               ) -> dict[str, str]:
    """A Zoho setup of *org*: the profile, two records of *module* and their
    fields, and a Zoho cursor. The Zoho connection is disconnected."""
    o = {"o": org}
    ids: dict[str, str] = {}
    with p.admin_engine.begin() as c:
        conn = c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "status) VALUES (CAST(:o AS uuid), 'zoho', 'crm', 'disconnected') RETURNING id"),
            o).scalar()
        c.execute(text(
            "INSERT INTO crm_settings (organization_id, mode, access) VALUES "
            "(CAST(:o AS uuid), :m, 'everyone') ON CONFLICT (organization_id) DO UPDATE "
            "SET mode = EXCLUDED.mode, access = EXCLUDED.access"), {**o, "m": mode})
        c.execute(text(
            "INSERT INTO crm_source_profiles (organization_id, connection_id, version, "
            "profile, profile_hash) VALUES (CAST(:o AS uuid), :c, 1, CAST(:p AS jsonb), :h)"),
            {**o, "c": conn, "p": json.dumps({"modules": profile or PROFILE}),
             "h": uuid.uuid4().hex})
        # A Salesforce object has a field Name, so a Zoho module named after one
        # takes other keys here (the key of a field is unique for each entity).
        keys = (("Name", "Product Name"), ("Unit_Price", "Unit Price")) if module == "Products" \
            else (("Product_Code", "Product Code"), ("Unit_Price", "Unit Price"))
        for key, label in keys:
            c.execute(text(
                "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source, "
                "provider_api_name) VALUES (CAST(:o AS uuid), :ent, :k, :l, "
                "'text', 'zoho', :k)"), {**o, "k": key, "l": label, "ent": f"module:{module}"})
        c.execute(text(
            "INSERT INTO crm_sync_cursors (organization_id, module, last_status, cursor_state) "
            "VALUES (CAST(:o AS uuid), :k, 'ok', '{}'::jsonb)"), {**o, "k": f"zoho:{module}"})
        if records:
            # Two times, so each list sorts the two rows the same way in each org.
            for ext, name, price, at in (("P1", "Widget", 10, "2026-01-01T10:00:00Z"),
                                         ("P2", "Gadget", 20, "2026-01-02T10:00:00Z")):
                ids[ext] = str(c.execute(text(
                    "INSERT INTO crm_module_records (organization_id, module, ext_source, ext_id, "
                    "name, fields, ext_modified_at, ext_created_at) VALUES (CAST(:o AS uuid), "
                    ":m, 'zoho', :e, :n, CAST(:f AS jsonb), CAST(:t AS timestamptz), "
                    "CAST(:t AS timestamptz)) RETURNING id"),
                    {**o, "e": ext, "n": name, "t": at, "m": module,
                     "f": json.dumps({"Name": name, "Unit_Price": price})}).scalar())
    return ids


async def _sf_rows(p: Any, org: str) -> None:
    """The Salesforce copy of *org*, written by a real run."""
    await _connect(p, org)
    assert await _run(p, org) == "ok"
    assert _sf_counts(p, org)["SF_Account"] == 3


def _zip_tables(body: bytes) -> dict[str, list[list[str]]]:
    archive = zipfile.ZipFile(io.BytesIO(body))
    out = {}
    for name in sorted(archive.namelist()):
        table = list(csv.reader(io.StringIO(archive.read(name).decode("utf-8-sig"))))
        header = table[0]
        drop = {i for i, h in enumerate(header) if h in ("id", "created_at", "updated_at")}
        out[name] = sorted([[v for i, v in enumerate(r) if i not in drop] for r in table[1:]])
    return out


async def _db(p: Any, org: str, fn: Any) -> Any:
    from acb_common.db import bind_tenant, clear_tenant, release_tenant, tenant_session

    scope = clear_tenant()
    try:
        bind_tenant(org)
        async with tenant_engine_scope(_dsn(p)), tenant_session(org) as db:
            return await fn(db)
    finally:
        release_tenant(scope)


# ── SB7: each item of the closed list ───────────────────────────────────────


async def _item_has_records(p: Any, org: str, ids: dict[str, str]) -> Any:
    res = await _call(p, _admin(org), "PATCH", "/crm/settings", {"mode": None})
    return res.status_code, res.json().get("mode") if res.status_code == 200 else res.json()


async def _item_setup_change(p: Any, org: str, ids: dict[str, str]) -> Any:
    res = await _call(p, _admin(org), "PATCH", "/crm/settings", {"mode": None})
    left = _q(p, "SELECT module FROM crm_sync_cursors WHERE organization_id = CAST(:o AS uuid) "
                 "AND module NOT LIKE 'salesforce:%' ORDER BY module", o=org)
    zoho = _q(p, "SELECT count(*) AS n FROM crm_module_records WHERE organization_id = "
                 "CAST(:o AS uuid) AND ext_source = 'zoho'", o=org)
    return res.status_code, [r.module for r in left], zoho[0].n


async def _item_start_over(p: Any, org: str, ids: dict[str, str]) -> Any:
    res = await _call(p, _admin(org), "POST", "/crm/reset", {"confirm": "DELETE", "then": "none"})
    removed = dict(res.json()["removed"]) if res.status_code == 200 else res.json()
    if isinstance(removed, dict):
        # The start over names the Salesforce rows it destroyed under their
        # own key (gateway AGENTS.md, rule 5). SB9 checks that key. Each CRM
        # count stays as it was without them.
        removed.pop("salesforce_records", None)
    left = {t: int(_q(p, f"SELECT count(*) AS n FROM {t} WHERE organization_id = "
                         "CAST(:o AS uuid) AND " + ("module <> 'salesforce:budget'"
                                                    if t == "crm_sync_cursors" else "true"),
                      o=org)[0].n)
            for t in ("crm_module_records", "crm_field_defs", "crm_sync_cursors")}
    return res.status_code, removed, left


async def _item_settings_counts(p: Any, org: str, ids: dict[str, str]) -> Any:
    res = await _call(p, _admin(org), "GET", "/crm/settings/counts")
    body = dict(res.json())
    # The copy has its own key, apart from `total` (SB7b checks it).
    body.pop("salesforce_records", None)
    return res.status_code, body


async def _item_switch_counts(p: Any, org: str, ids: dict[str, str]) -> Any:
    from gateway.routes.crm.core import count_records

    async def fn(db: Any) -> Any:
        return await count_records(db, org)
    return await _db(p, org, fn)


async def _item_cutover_field_step(p: Any, org: str, ids: dict[str, str]) -> Any:
    """The field step of the switch (``own_cutover_fields``): how many fields
    it made the CRM's, and the source of each field that is not Salesforce's."""
    from gateway.routes.crm import cutover

    async def fn(db: Any) -> Any:
        return await cutover.own_cutover_fields(db, org)
    moved = await _db(p, org, fn)
    rows = _q(p, "SELECT entity, key, source FROM crm_field_defs WHERE organization_id = "
                 "CAST(:o AS uuid) AND entity NOT LIKE 'module:SF\\_%' ORDER BY entity, key",
              o=org)
    return moved, [tuple(r) for r in rows]


async def _item_cutover_list(p: Any, org: str, ids: dict[str, str]) -> Any:
    from gateway.routes.crm import cutover

    async def fn(db: Any) -> Any:
        return sorted(await cutover._known_keys(db, org, {}))
    return await _db(p, org, fn)


async def _item_export_zip(p: Any, org: str, ids: dict[str, str]) -> Any:
    res = await _call(p, _admin(org), "GET", "/crm/export/all.zip")
    assert res.status_code == 200, res.text
    return _zip_tables(res.content)


async def _item_cutover_module_count(p: Any, org: str, ids: dict[str, str]) -> Any:
    from gateway.routes.crm import cutover

    async def fn(db: Any) -> Any:
        view = (await cutover.preview(db, org)).model_dump()
        return [r for r in view["records"] if str(r["key"]).startswith("module:")]
    return await _db(p, org, fn)


async def _item_cutover_field_count(p: Any, org: str, ids: dict[str, str]) -> Any:
    from gateway.routes.crm import cutover

    async def fn(db: Any) -> Any:
        view = (await cutover.preview(db, org)).model_dump()
        return [r for r in view["other"] if r["key"] == "fields"]
    return await _db(p, org, fn)


async def _item_mirrored_modules(p: Any, org: str, ids: dict[str, str]) -> Any:
    from gateway.routes.crm import modules

    async def fn(db: Any) -> Any:
        return sorted(await modules.mirrored_modules(db))
    return await _db(p, org, fn)


def _get_item(path: str) -> Any:
    async def item(p: Any, org: str, ids: dict[str, str]) -> Any:
        res = await _call(p, _admin(org), "GET", path.format(**ids))
        assert res.status_code in (200, 404), (path, res.status_code, res.text)
        return res.status_code, res.json()
    return item


#: ``(item, mode, records, answer)``: the seven paths of §4.8,
#: ``modules.mirrored_modules``, and the CRM chat tools that read the generic
#: store or its fields. Each runs once with no Salesforce row and once with
#: the copy of a real run, and the two answers must be equal.
async def test_the_counts_answer_names_the_copy_apart_from_the_total(sf, app_engine) -> None:
    """SB7b: the dialog reads `salesforce_records`, and `total` leaves it out."""
    _assert_non_priv(app_engine)
    _seed_zoho(sf, sf.org_b, mode="mirror", records=True)
    none = await _call(sf, _admin(sf.org_b), "GET", "/crm/settings/counts")
    assert none.status_code == 200, none.text
    assert none.json()["salesforce_records"] == 0
    _seed_zoho(sf, sf.org_a, mode="mirror", records=True)
    await _sf_rows(sf, sf.org_a)
    res = await _call(sf, _admin(sf.org_a), "GET", "/crm/settings/counts")
    assert res.status_code == 200, res.text
    body = res.json()
    expected = _sf_counts(sf, sf.org_a)
    assert body["salesforce_records"] == sum(expected.values()) > 0
    assert body["total"] == none.json()["total"] == sum(body["counts"].values())


SB7_ITEMS: list[tuple[str, str, bool, Any]] = [
    ("start_over", "mirror", True, _item_start_over),
    ("settings_counts_hub", "mirror", True, _item_settings_counts),
    ("switch_counts", "mirror", True, _item_switch_counts),
    ("cutover_field_step", "mirror", True, _item_cutover_field_step),
    ("has_records_check", "native", False, _item_has_records),
    ("setup_change_to_none", "native", False, _item_setup_change),
    ("cutover_module_list", "mirror", True, _item_cutover_list),
    ("export_zip", "mirror", True, _item_export_zip),
    ("cutover_module_count", "mirror", True, _item_cutover_module_count),
    ("cutover_field_count", "mirror", True, _item_cutover_field_count),
    ("mirrored_modules_native", "native", True, _item_mirrored_modules),
    ("mirrored_modules_mirror", "mirror", True, _item_mirrored_modules),
    ("tool_crm_list_modules", "mirror", True, _get_item("/crm/modules")),
    ("tool_crm_list_modules_native", "native", True, _get_item("/crm/modules")),
    ("tool_crm_list_module_records", "mirror", True, _get_item("/crm/modules/Products/records")),
    ("tool_crm_list_module_records_shared_name", "native", True,
     _get_item("/crm/modules/SF_Contact/records")),
    ("tool_crm_list_module_records_salesforce_name", "mirror", True,
     _get_item("/crm/modules/SF_Account/records")),
    ("tool_crm_get_module_record", "mirror", True,
     _get_item("/crm/modules/Products/records/{P1}")),
    ("tool_crm_aggregate", "mirror", True, _get_item("/crm/aggregate?entity=module:Products")),
    ("tool_crm_list_fields", "mirror", True, _get_item("/crm/fields-search?q=name")),
    ("tool_crm_catalogue", "mirror", True, _get_item("/crm/catalogue")),
]


@pytest.mark.parametrize(("item", "mode", "records", "answer"), SB7_ITEMS,
                         ids=[i[0] for i in SB7_ITEMS])
async def test_each_crm_path_answers_as_it_did_without_salesforce_rows(
        sf, app_engine, item, mode, records, answer) -> None:
    _assert_non_priv(app_engine)
    # Without Salesforce rows: org B, the same seed.
    ids_b = _seed_zoho(sf, sf.org_b, mode=mode, records=records)
    without = await answer(sf, sf.org_b, ids_b)
    # With the copy of a real run: org A.
    ids_a = _seed_zoho(sf, sf.org_a, mode=mode, records=records)
    await _sf_rows(sf, sf.org_a)
    with_rows = await answer(sf, sf.org_a, ids_a)
    assert _normal(with_rows, ids_a, sf.org_a) == _normal(without, ids_b, sf.org_b), item


def _normal(value: Any, ids: dict[str, str], org: str) -> Any:
    """*value* with each id of the seed and the org replaced, so two orgs
    compare."""
    raw = json.dumps(value, sort_keys=True, default=str)
    for name, rid in ids.items():
        raw = raw.replace(rid, f"<{name}>")
    raw = raw.replace(org, "<org>")
    return json.loads(raw)


# ── SB8 ─────────────────────────────────────────────────────────────────────


async def test_the_delete_removes_only_the_salesforce_rows_of_the_org(sf, app_engine) -> None:
    _assert_non_priv(app_engine)
    _seed_zoho(sf, sf.org_a, mode="mirror")
    _seed_zoho(sf, sf.org_b, mode="mirror")
    await _sf_rows(sf, sf.org_a)
    await _sf_rows(sf, sf.org_b)
    zoho_a = _q(sf, "SELECT count(*) AS n FROM crm_module_records WHERE organization_id = "
                    "CAST(:o AS uuid) AND ext_source = 'zoho'", o=sf.org_a)[0].n
    b_before = _sf_counts(sf, sf.org_b)
    res = await _call(sf, _admin(sf.org_a), "DELETE", "/integrations/api/salesforce/mirror")
    assert res.status_code == 200, res.text
    removed = res.json()["removed"]
    # Account and User. Contact is skipped: Zoho holds the name SF_Contact.
    assert removed["crm_module_records"] == 3 + 2 and removed["crm_field_defs"] > 0
    assert _sf_counts(sf, sf.org_a) == {}
    assert _q(sf, "SELECT count(*) AS n FROM crm_field_defs WHERE organization_id = "
                  "CAST(:o AS uuid) AND source = 'salesforce'", o=sf.org_a)[0].n == 0
    left = [r.module for r in _q(sf, "SELECT module FROM crm_sync_cursors WHERE organization_id "
                                     "= CAST(:o AS uuid) ORDER BY module", o=sf.org_a)]
    # The Zoho cursor stays. The 24-hour spend stays, so a delete gives no
    # API call back.
    assert left == ["salesforce:budget", "zoho:Products"]
    assert _q(sf, "SELECT count(*) AS n FROM crm_module_records WHERE organization_id = "
                  "CAST(:o AS uuid) AND ext_source = 'zoho'", o=sf.org_a)[0].n == zoho_a == 2
    assert _q(sf, "SELECT count(*) AS n FROM crm_field_defs WHERE organization_id = "
                  "CAST(:o AS uuid) AND source = 'zoho'", o=sf.org_a)[0].n == 2
    assert _sf_counts(sf, sf.org_b) == b_before
    assert sf.audits[-1].action == "integration.salesforce_mirror.deleted"
    assert sf.audits[-1].payload["removed"] == removed


async def test_the_delete_answers_409_while_a_run_is_active(sf, app_engine) -> None:
    _assert_non_priv(app_engine)
    await _sf_rows(sf, sf.org_a)
    _hold_lock(sf, sf.org_a)
    res = await _call(sf, _admin(sf.org_a), "DELETE", "/integrations/api/salesforce/mirror")
    assert res.status_code == 409 and res.json()["detail"] == "run_active"
    assert _sf_counts(sf, sf.org_a)["SF_Account"] == 3


# ── SB9 ─────────────────────────────────────────────────────────────────────


def _watch_disconnect(monkeypatch: Any, then: Any = None) -> list[str]:
    """Record each Zoho disconnect of the start over, and run *then* in it."""
    from gateway.routes.crm import settings as crm_settings

    calls: list[str] = []
    real = crm_settings.disconnect_zoho

    async def _disconnect(org: str) -> Any:
        calls.append(org)
        if then is not None:
            then(org)
        return await real(org)

    monkeypatch.setattr(crm_settings, "disconnect_zoho", _disconnect)
    return calls


async def test_the_start_over_deletes_the_copy_and_answers_409_during_a_run(
        sf, app_engine, monkeypatch) -> None:
    _assert_non_priv(app_engine)
    _seed_zoho(sf, sf.org_a, mode="mirror")
    await _sf_rows(sf, sf.org_a)
    disconnects = _watch_disconnect(monkeypatch)
    run_id = _hold_lock(sf, sf.org_a)
    body = {"confirm": "DELETE", "then": "none"}
    refused = await _call(sf, _admin(sf.org_a), "POST", "/crm/reset", body)
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"]["code"] == "salesforce_run_active"
    # The early check refuses before the Zoho disconnect, which no 409 undoes.
    assert disconnects == []
    assert _sf_counts(sf, sf.org_a)["SF_Account"] == 3
    assert _cursor(sf, sf.org_a, "salesforce:lock")["run_id"] == run_id
    assert _q(sf, "SELECT mode FROM crm_settings WHERE organization_id = CAST(:o AS uuid)",
              o=sf.org_a)[0].mode == "mirror"

    _hold_lock(sf, sf.org_a, minutes_ago=16)  # the run died
    spend = _cursor(sf, sf.org_a, "salesforce:budget")
    assert spend and sum(spend["hours"].values()) > 0
    done = await _call(sf, _admin(sf.org_a), "POST", "/crm/reset", body)
    assert done.status_code == 200, done.text
    # The CRM count names the Zoho rows. The Salesforce rows that went have
    # their own key, so the answer names each row it destroyed.
    assert done.json()["removed"]["module_records"] == 2
    assert done.json()["removed"]["salesforce_records"] == 3 + 2
    assert sf.audits[-1].payload["removed"]["salesforce_records"] == 3 + 2
    assert _sf_counts(sf, sf.org_a) == {}
    assert _q(sf, "SELECT count(*) AS n FROM crm_field_defs WHERE organization_id = "
                  "CAST(:o AS uuid)", o=sf.org_a)[0].n == 0
    # The 24-hour spend stays: a start over gives no API call back.
    assert [r.module for r in _q(sf, "SELECT module FROM crm_sync_cursors WHERE "
                                     "organization_id = CAST(:o AS uuid)", o=sf.org_a)] == [
        "salesforce:budget"]
    assert _cursor(sf, sf.org_a, "salesforce:budget") == spend


async def test_the_setup_check_counts_no_salesforce_row(sf, app_engine) -> None:
    _assert_non_priv(app_engine)
    _seed_zoho(sf, sf.org_a, mode="native", records=False)
    await _sf_rows(sf, sf.org_a)
    res = await _call(sf, _admin(sf.org_a), "PATCH", "/crm/settings", {"mode": None})
    assert res.status_code == 200, res.text
    # A Zoho record still counts.
    _seed_zoho(sf, sf.org_b, mode="native", records=True)
    refused = await _call(sf, _admin(sf.org_b), "PATCH", "/crm/settings", {"mode": None})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "crm_has_records"


async def test_a_setup_change_keeps_each_salesforce_row_and_cursor_also_during_a_run(
        sf, app_engine) -> None:
    _assert_non_priv(app_engine)
    _seed_zoho(sf, sf.org_a, mode="native", records=False)
    await _sf_rows(sf, sf.org_a)
    run_id = _hold_lock(sf, sf.org_a)
    records = _sf_counts(sf, sf.org_a)
    keys = [r.module for r in _q(sf, "SELECT module FROM crm_sync_cursors WHERE organization_id "
                                     "= CAST(:o AS uuid) AND module LIKE 'salesforce:%' "
                                     "ORDER BY module", o=sf.org_a)]
    fields = _q(sf, "SELECT count(*) AS n FROM crm_field_defs WHERE organization_id = "
                    "CAST(:o AS uuid) AND source = 'salesforce'", o=sf.org_a)[0].n
    res = await _call(sf, _admin(sf.org_a), "PATCH", "/crm/settings", {"mode": None})
    assert res.status_code == 200, res.text
    assert _sf_counts(sf, sf.org_a) == records
    assert [r.module for r in _q(sf, "SELECT module FROM crm_sync_cursors WHERE organization_id "
                                     "= CAST(:o AS uuid) ORDER BY module", o=sf.org_a)] == keys
    assert _cursor(sf, sf.org_a, "salesforce:lock")["run_id"] == run_id
    assert _q(sf, "SELECT count(*) AS n FROM crm_field_defs WHERE organization_id = "
                  "CAST(:o AS uuid) AND source = 'salesforce'", o=sf.org_a)[0].n == fields > 0


async def test_the_cutover_list_reads_zoho_modules_only(sf, app_engine) -> None:
    from gateway.routes.crm import cutover

    _assert_non_priv(app_engine)
    _seed_zoho(sf, sf.org_a, mode="mirror")
    await _sf_rows(sf, sf.org_a)

    async def fn(db: Any) -> Any:
        return await cutover._known_keys(db, sf.org_a, {})
    keys = await _db(sf, sf.org_a, fn)
    assert "module:Products" in keys
    assert not any(k.startswith("module:SF_") for k in keys), sorted(keys)


async def test_a_shared_module_name_is_skipped_and_its_rows_stay_apart(sf, app_engine) -> None:
    """SB7, the case of a shared name. A run skips an object whose module a
    Zoho setup names. A Salesforce row under a Zoho module name, written
    before Zoho took the name, is neither counted nor held."""
    _assert_non_priv(app_engine)
    _seed_zoho(sf, sf.org_a, mode="mirror")
    await _sf_rows(sf, sf.org_a)
    assert "SF_Contact" not in _sf_counts(sf, sf.org_a)
    assert _cursor(sf, sf.org_a, "salesforce:obj:Contact")["skipped"] == "name_taken"
    assert _cursor(sf, sf.org_a, "salesforce:run")["skipped"]["Contact"] == "name_taken"

    listed = (await _call(sf, _admin(sf.org_a), "GET", "/crm/modules")).json()
    with sf.admin_engine.begin() as c:
        for ext in ("003A00000000000000", "003A00000000000001"):
            c.execute(text(
                "INSERT INTO crm_module_records (organization_id, module, ext_source, ext_id, "
                "name) VALUES (CAST(:o AS uuid), 'SF_Contact', 'salesforce', :e, 'x')"),
                {"o": sf.org_a, "e": ext})
    assert (await _call(sf, _admin(sf.org_a), "GET", "/crm/modules")).json() == listed
    with sf.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = 'native' "
                       "WHERE organization_id = CAST(:o AS uuid)"), {"o": sf.org_a})
        c.execute(text("DELETE FROM crm_module_records WHERE organization_id = "
                       "CAST(:o AS uuid) AND ext_source = 'zoho'"), {"o": sf.org_a})

    from gateway.routes.crm import modules

    async def fn(db: Any) -> Any:
        return sorted(await modules.mirrored_modules(db))
    assert await _db(sf, sf.org_a, fn) == []


async def test_a_run_that_starts_during_the_start_over_gets_409(sf, app_engine, monkeypatch) -> None:
    """SB9: a run that takes the lock after the early check, while the Zoho
    disconnect runs, meets the check in the transaction of the start over."""
    _assert_non_priv(app_engine)
    _seed_zoho(sf, sf.org_a, mode="mirror")
    await _sf_rows(sf, sf.org_a)
    disconnects = _watch_disconnect(monkeypatch, then=lambda org: _hold_lock(sf, org))
    res = await _call(sf, _admin(sf.org_a), "POST", "/crm/reset",
                      {"confirm": "DELETE", "then": "none"})
    assert disconnects == [sf.org_a]
    assert res.status_code == 409 and res.json()["detail"]["code"] == "salesforce_run_active"
    assert _sf_counts(sf, sf.org_a)["SF_Account"] == 3
    assert _q(sf, "SELECT count(*) AS n FROM crm_module_records WHERE organization_id = "
                  "CAST(:o AS uuid) AND ext_source = 'zoho'", o=sf.org_a)[0].n == 2


# ── A Zoho module that takes a Salesforce name after the copy (review F2) ───

#: The Zoho profile of a setup that names a custom module ``SF_Account``,
#: the module of the Salesforce object Account.
PROFILE_LATE = [_profile_module("Products"), _profile_module("SF_Account", custom=True)]

LATE_PATHS = [
    "/crm/modules",
    "/crm/modules/SF_Account/records",
    "/crm/modules/SF_Account/records?q=Widget",
    "/crm/modules/SF_Account/records?q=Account",
    "/crm/modules/SF_Account/records?q=Acount",
    "/crm/modules/SF_Account/records?custom.Industry=Tech",
    "/crm/modules/SF_Account/records/{P1}",
    "/crm/aggregate?entity=module:SF_Account",
    "/crm/fields/module:SF_Account",
    "/crm/fields-search?q=price",
    "/crm/fields-search?q=industry",
    "/crm/catalogue",
]


@pytest.mark.parametrize("path", LATE_PATHS)
async def test_a_zoho_module_named_after_the_copy_shows_no_salesforce_row(
        sf, app_engine, path) -> None:
    """Review F2: the mirror wrote ``SF_Account`` first, and a Zoho setup
    names that module later. Each read of the module answers as it does in
    an org with no Salesforce copy."""
    _assert_non_priv(app_engine)
    ids_b = _seed_zoho(sf, sf.org_b, mode="mirror", module="SF_Account", profile=PROFILE_LATE)
    without = await _get_item(path)(sf, sf.org_b, ids_b)
    await _sf_rows(sf, sf.org_a)  # no Zoho setup yet, so Account is read
    ids_a = _seed_zoho(sf, sf.org_a, mode="mirror", module="SF_Account", profile=PROFILE_LATE)
    with_rows = await _get_item(path)(sf, sf.org_a, ids_a)
    assert with_rows[0] == 200, with_rows
    assert _normal(with_rows, ids_a, sf.org_a) == _normal(without, ids_b, sf.org_b), path


async def test_a_salesforce_record_is_404_under_a_zoho_module_of_its_name(sf, app_engine) -> None:
    _assert_non_priv(app_engine)
    await _sf_rows(sf, sf.org_a)
    _seed_zoho(sf, sf.org_a, mode="mirror", module="SF_Account", profile=PROFILE_LATE)
    (sf_id,) = _q(sf, "SELECT id::text AS id FROM crm_module_records WHERE organization_id = "
                      "CAST(:o AS uuid) AND ext_source = 'salesforce' AND module = 'SF_Account' "
                      "ORDER BY ext_id LIMIT 1", o=sf.org_a)[0]
    for path in (f"/crm/modules/SF_Account/records/{sf_id}",
                 f"/crm/modules/SF_Account/records/{sf_id}/timeline"):
        res = await _call(sf, _admin(sf.org_a), "GET", path)
        assert res.status_code == 404, (path, res.status_code, res.text)
    patched = await _call(sf, _admin(sf.org_a), "PATCH",
                          f"/crm/modules/SF_Account/records/{sf_id}", {"name": "x"})
    assert patched.status_code in (404, 409), patched.text
    assert _q(sf, "SELECT name FROM crm_module_records WHERE id = CAST(:i AS uuid)",
              i=sf_id)[0].name == "Account 0"


async def test_the_cutover_field_step_keeps_each_salesforce_field(sf, app_engine) -> None:
    """Review P1-a: the switch makes the Zoho fields the CRM's, and leaves
    each Salesforce field as it is."""
    from gateway.routes.crm import cutover

    _assert_non_priv(app_engine)
    _seed_zoho(sf, sf.org_a, mode="mirror")
    await _sf_rows(sf, sf.org_a)
    before = _q(sf, "SELECT count(*) AS n FROM crm_field_defs WHERE organization_id = "
                    "CAST(:o AS uuid) AND source = 'salesforce'", o=sf.org_a)[0].n

    async def fn(db: Any) -> Any:
        return await cutover.own_cutover_fields(db, sf.org_a)
    assert await _db(sf, sf.org_a, fn) == 2
    assert _q(sf, "SELECT count(*) AS n FROM crm_field_defs WHERE organization_id = "
                  "CAST(:o AS uuid) AND source = 'salesforce'", o=sf.org_a)[0].n == before > 0


async def test_a_patch_of_a_zoho_record_takes_no_salesforce_field(sf, app_engine) -> None:
    """Review F2: in Native mode, a field of the Salesforce mirror is not a
    live field of a Zoho module of its name (``field_studio._CUSTOM_FIELDS_SQL``)."""
    _assert_non_priv(app_engine)
    ids_b = _seed_zoho(sf, sf.org_b, mode="native", module="SF_Account", profile=PROFILE_LATE)
    body = {"fields": {"Industry": "Tech"}}
    without = await _call(sf, _admin(sf.org_b), "PATCH",
                          f"/crm/modules/SF_Account/records/{ids_b['P1']}", body)
    await _sf_rows(sf, sf.org_a)
    ids_a = _seed_zoho(sf, sf.org_a, mode="native", module="SF_Account", profile=PROFILE_LATE)
    with_rows = await _call(sf, _admin(sf.org_a), "PATCH",
                            f"/crm/modules/SF_Account/records/{ids_a['P1']}", body)
    assert without.status_code == 422, without.text
    assert (with_rows.status_code, with_rows.json()) == (without.status_code, without.json())


async def test_the_fill_step_of_a_zoho_module_named_after_the_copy_counts_no_salesforce_row(
        sf, app_engine) -> None:
    """Review F2: the fill rank of a Zoho module of a Salesforce name counts
    no Salesforce row and no Salesforce field (``crm_sync/fill.py``)."""
    from gateway.crm_sources.registry import mapping_for
    from gateway.crm_sync import fill

    _assert_non_priv(app_engine)

    async def numbers(org: str) -> Any:
        async def fn(db: Any) -> Any:
            got = await fill.read(db, org, "module:SF_Account", mapping_for("zoho"))
            got.pop("at", None)
            return got
        return await _db(sf, org, fn)

    _seed_zoho(sf, sf.org_b, mode="mirror", module="SF_Account", profile=PROFILE_LATE)
    without = await numbers(sf.org_b)
    await _sf_rows(sf, sf.org_a)
    _seed_zoho(sf, sf.org_a, mode="mirror", module="SF_Account", profile=PROFILE_LATE)
    assert await numbers(sf.org_a) == without


async def test_the_near_names_of_a_zoho_module_named_after_the_copy_hold_no_salesforce_name(
        sf, app_engine) -> None:
    """Review F2: the near names of the find (``field_sql.near_record_names``)
    read no Salesforce record name."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from gateway.routes.crm import modules

    _assert_non_priv(app_engine)

    async def near(org: str) -> Any:
        scope = clear_tenant()
        try:
            bind_tenant(org)
            async with tenant_engine_scope(_dsn(sf)):
                return await modules.near_module_names(_admin(org), ["Acount"], 3)
        finally:
            release_tenant(scope)

    _seed_zoho(sf, sf.org_b, mode="mirror", module="SF_Account", profile=PROFILE_LATE)
    without = await near(sf.org_b)
    await _sf_rows(sf, sf.org_a)
    _seed_zoho(sf, sf.org_a, mode="mirror", module="SF_Account", profile=PROFILE_LATE)
    assert json.dumps(await near(sf.org_a), default=str) == json.dumps(without, default=str)


# ── MIR-1c: the schedule, the delete feed and the id walk (SC1 to SC8) ──────

_GATEWAY = Path(__file__).resolve().parents[2] / "apps" / "services" / "gateway" / "gateway"


def _flag(monkeypatch: Any, orgs: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "salesforce_mirror_orgs", orgs, raising=False)


async def _tick(p: Any, *, at_once: int = 1) -> list[str]:
    """*at_once* ticks at the same moment, then each run that they started."""
    from gateway.crm_sync import salesforce_mirror, salesforce_scheduler

    async with tenant_engine_scope(_dsn(p)):
        batches = await asyncio.gather(*(salesforce_scheduler.run_tick() for _ in range(at_once)))
        tasks = [t for t in salesforce_mirror._runs.values() if t is not None]
        if tasks:
            await asyncio.gather(*tasks)
    return [run_id for batch in batches for run_id in batch]


async def _due(p: Any, org: str) -> bool:
    from gateway.crm_sync import salesforce_scheduler

    async with tenant_engine_scope(_dsn(p)):
        return await salesforce_scheduler.is_due(org)


def _age_run(p: Any, org: str, *, minutes: float = 16, calls: int | None = None) -> None:
    """Move the end of the last run *minutes* back, so the next tick finds it due."""
    state = _cursor(p, org, "salesforce:run")
    assert state is not None
    state["finished_at"] = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat()
    if calls is not None:
        state["calls"] = calls
    _set_cursor(p, org, "salesforce:run", state)


def _rows(p: Any, org: str, module: str = "SF_Account") -> dict[str, Any]:
    return {r.ext_id: r for r in _q(
        p, "SELECT ext_id, name, updated_at, ext_seen_at FROM crm_module_records WHERE "
           "organization_id = CAST(:o AS uuid) AND module = :m ORDER BY ext_id", o=org, m=module)}


def _account_id(i: int) -> str:
    return f"001A{i:014d}"


# ── SC1 ─────────────────────────────────────────────────────────────────────


async def test_main_starts_and_stops_the_loop_beside_the_zoho_loop(monkeypatch) -> None:
    """SC1: main.py starts and stops the loop beside the Zoho loop, with no
    flag gate. It ticks every 60 s, and the Zoho loop does not name it.

    Red when main.py drops the start or the stop pair, when the start gates
    on the flag (the loop does not run with the flag empty), or when the Zoho
    scheduler joins the Salesforce runs."""
    from gateway.crm_sync import salesforce_scheduler

    main = (_GATEWAY / "main.py").read_text(encoding="utf-8")
    assert (main.index("await start_crm_mirror_sync()")
            < main.index("await start_salesforce_mirror_sync()")
            < main.index("await start_kb_sync()"))
    assert (main.index("await stop_crm_mirror_sync()")
            < main.index("await stop_salesforce_mirror_sync()")
            < main.index("await stop_kb_sync()"))
    zoho = (_GATEWAY / "crm_sync" / "scheduler.py").read_text(encoding="utf-8")
    assert "salesforce" not in zoho.lower()
    assert salesforce_scheduler.TICK_SECONDS == 60

    _flag(monkeypatch, "")
    assert await salesforce_scheduler.start_salesforce_mirror_sync() is True
    try:
        assert salesforce_scheduler.loop_running()
        await asyncio.sleep(0.05)
        assert salesforce_scheduler.loop_running(), "an empty tick must not end the loop"
    finally:
        await salesforce_scheduler.stop_salesforce_mirror_sync()
    assert not salesforce_scheduler.loop_running()
    # The next test calls run_tick by hand, as a started loop does.
    salesforce_scheduler._stopping.clear()


async def test_an_empty_flag_makes_no_db_call_and_no_http_call(sf, app_engine, monkeypatch) -> None:
    """SC1: with ``SALESFORCE_MIRROR_ORGS`` empty, a tick opens no session,
    lists no org and sends no request.

    Red when :func:`salesforce_scheduler.org_ids` reads the organization
    table, or checks an org, before it reads the flag."""
    from gateway.crm_sync import salesforce_mirror, salesforce_scheduler
    from gateway.crm_sync import scheduler as crm_scheduler

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    _flag(monkeypatch, "")

    def _no_db(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a tick with the flag empty opened a session")

    async def _no_orgs() -> list[str]:
        raise AssertionError("a tick with the flag empty listed the orgs")

    monkeypatch.setattr(salesforce_scheduler, "tenant_session", _no_db)
    monkeypatch.setattr(salesforce_mirror, "tenant_session", _no_db)
    monkeypatch.setattr(crm_scheduler, "_organization_ids", _no_orgs)
    assert await salesforce_scheduler.run_tick() == []
    assert sf.sf.requests == [] and sf.sf.lookups == []


# ── SC2 ─────────────────────────────────────────────────────────────────────


async def test_only_star_lists_the_orgs_through_the_organization_table(sf, monkeypatch) -> None:
    """SC2: a tick takes the orgs from the flag. Only ``*`` calls
    ``scheduler._organization_ids()``. An entry that is no org id is dropped.

    Red when :func:`salesforce_scheduler.org_ids` lists every org for a named
    flag, or passes an entry that is no UUID to a session."""
    from gateway.crm_sync import salesforce_scheduler
    from gateway.crm_sync import scheduler as crm_scheduler

    listed: list[int] = []

    async def _orgs() -> list[str]:
        listed.append(1)
        return [sf.org_a, sf.org_b]

    monkeypatch.setattr(crm_scheduler, "_organization_ids", _orgs)
    _flag(monkeypatch, f"{sf.org_a.upper()}, not-an-org")
    assert await salesforce_scheduler.org_ids() == [sf.org_a.lower()]
    assert listed == []
    _flag(monkeypatch, "*")
    assert await salesforce_scheduler.org_ids() == [sf.org_a, sf.org_b]
    assert listed == [1]


def test_the_interval_is_spaced_by_the_spend_between_15_min_and_6_h() -> None:
    """SC2: ``max(15 min, ceil(last_calls*86400/allowance))``, capped at 6 h.

    Red when :func:`salesforce_scheduler.interval` drops the floor, the cap
    or the ceiling."""
    from gateway.crm_sync.salesforce_scheduler import interval

    assert interval(0, 500) == timedelta(minutes=15)
    assert interval(None, 500) == timedelta(minutes=15)
    assert interval(30, 500) == timedelta(seconds=5184)
    assert interval(7, 3000) == timedelta(minutes=15)
    assert interval(1, 7) == timedelta(seconds=12343)  # 86400/7 = 12342.86, rounded up
    assert interval(1000, 3000) == timedelta(hours=6)


async def test_an_org_is_due_only_when_each_condition_holds(sf, app_engine, monkeypatch) -> None:
    """SC2: an org is due only with both flags, a connected row, no live
    lock, budget left, and a last run at least the interval old.

    Red when :func:`salesforce_scheduler.is_due` drops any one check."""
    from acb_common import get_settings

    _assert_non_priv(app_engine)
    _flag(monkeypatch, sf.org_a)
    assert not await _due(sf, sf.org_a), "no connection"
    await _connect(sf, sf.org_a)
    assert await _due(sf, sf.org_a), "a connected org that never ran"

    _flag(monkeypatch, sf.org_b)
    assert not await _due(sf, sf.org_a), "off SALESFORCE_MIRROR_ORGS"
    _flag(monkeypatch, sf.org_a)
    monkeypatch.setattr(get_settings(), "api_connections_orgs", sf.org_b, raising=False)
    assert not await _due(sf, sf.org_a), "off API_CONNECTIONS_ORGS"
    monkeypatch.setattr(get_settings(), "api_connections_orgs", "*", raising=False)

    assert await _run(sf, sf.org_a) == "ok"
    assert not await _due(sf, sf.org_a), "the last run ended now"
    _age_run(sf, sf.org_a, minutes=16)
    assert await _due(sf, sf.org_a), "16 minutes after a small run"
    # The daily limit 15000 of the double gives 3000 calls. 1000 calls space
    # the next run by 8 hours, capped at 6.
    _age_run(sf, sf.org_a, minutes=5 * 60, calls=1000)
    assert not await _due(sf, sf.org_a), "5 hours after a run of 1000 calls"
    _age_run(sf, sf.org_a, minutes=6 * 60 + 1, calls=1000)
    assert await _due(sf, sf.org_a)

    budget = _cursor(sf, sf.org_a, "salesforce:budget")
    hour = datetime.now(UTC).strftime("%Y-%m-%dT%H")
    _set_cursor(sf, sf.org_a, "salesforce:budget", {"limit": 15000, "hours": {hour: 3000}})
    assert not await _due(sf, sf.org_a), "the budget is spent"
    _set_cursor(sf, sf.org_a, "salesforce:budget", budget or {})
    _hold_lock(sf, sf.org_a)
    assert not await _due(sf, sf.org_a), "a live run holds the lock"
    _hold_lock(sf, sf.org_a, minutes_ago=16)
    assert await _due(sf, sf.org_a), "a stale lock"
    with sf.admin_engine.begin() as c:
        c.execute(text("UPDATE integration_connections SET status = 'needs_reconnect' "
                       "WHERE organization_id = CAST(:o AS uuid)"), {"o": sf.org_a})
    assert not await _due(sf, sf.org_a), "no connected row"


# ── SC3 ─────────────────────────────────────────────────────────────────────


async def test_two_ticks_at_the_same_moment_make_one_run(sf, app_engine, monkeypatch) -> None:
    """SC3: a tick starts through ``start()``, so the claim on
    ``salesforce:lock`` and ``MAX_RUNS`` apply.

    Red when :func:`salesforce_scheduler.run_tick` calls ``execute`` itself,
    or skips the claim: two ticks then make two runs."""
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    _flag(monkeypatch, sf.org_a)
    await _connect(sf, sf.org_a)
    starts: list[str] = []
    real = salesforce_mirror.start

    async def _start(org: str) -> str:
        starts.append(org)
        return await real(org)

    monkeypatch.setattr(salesforce_mirror, "start", _start)
    started = await _tick(sf, at_once=2)
    assert len(started) == 1
    assert sf.sf.paths().count(f"{BASE}/sobjects") == 1, "one run, one discovery"
    assert starts and set(starts) == {sf.org_a}
    assert _cursor(sf, sf.org_a, "salesforce:run")["status"] == "ok"
    assert _sf_counts(sf, sf.org_a)["SF_Account"] == 3


# ── SC4 ─────────────────────────────────────────────────────────────────────


async def test_a_changed_row_reaches_the_mirror_at_the_next_tick_and_no_other_row_is_written(
        sf, app_engine, monkeypatch) -> None:
    """SC4: a new ``SystemModstamp`` reaches the mirror at the next tick, and
    no other row is written again. The walk does not run again in 24 h.

    Red when the tick reads an object from its start (each row then gets a
    new ``updated_at``), or when the walk runs on each tick."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, sf.org_a)
    await _connect(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    before = _rows(sf, sf.org_a)
    contacts = _rows(sf, sf.org_a, "SF_Contact")
    row = sf.sf.objects["Account"].rows[1]
    row.update({"Name": "Account 1 renamed", "SystemModstamp": T5, "LastModifiedDate": T5})
    sf.sf.requests.clear()
    assert await _tick(sf) == [], "the last run ended now"
    _age_run(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    after = _rows(sf, sf.org_a)
    changed = _account_id(1)
    assert after[changed].name == "Account 1 renamed"
    assert after[changed].updated_at > before[changed].updated_at
    assert {k: v.updated_at for k, v in after.items() if k != changed} == {
        k: v.updated_at for k, v in before.items() if k != changed}
    assert {k: v.updated_at for k, v in _rows(sf, sf.org_a, "SF_Contact").items()} == {
        k: v.updated_at for k, v in contacts.items()}
    assert _cursor(sf, sf.org_a, "salesforce:run")["written"] == 1
    assert not [q for q in sf.sf.queries() if q.startswith("SELECT Id FROM") or "COUNT()" in q]


# ── SC5 ─────────────────────────────────────────────────────────────────────


async def test_a_soft_delete_leaves_the_mirror_at_the_next_tick(sf, app_engine, monkeypatch) -> None:
    """SC5: after the read of changes, each object reads its delete feed from
    ``del_since`` and ``del_after``, and deletes those rows. An object with
    no delete feed is not skipped.

    Red when the run reads no delete feed, reads it from the start each time
    (no stored cursor), or skips an object with ``no_delete_feed``."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, sf.org_a)
    await _connect(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    first, second = _account_id(0), _account_id(1)
    sf.sf.delete(first)
    _age_run(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    assert first not in _rows(sf, sf.org_a) and len(_rows(sf, sf.org_a)) == 2
    assert _cursor(sf, sf.org_a, "salesforce:run")["deleted"] == 1
    state = _cursor(sf, sf.org_a, "salesforce:obj:Account")
    assert state["del_after"] == first and state["del_keyset"] == "SystemModstamp"
    assert datetime.fromisoformat(state["del_since"]) == datetime(2026, 1, 1, 12, 0, 1, tzinfo=UTC)
    user = _cursor(sf, sf.org_a, "salesforce:obj:User")
    assert user["del_feed"] == "none" and "skipped" not in user
    assert _sf_counts(sf, sf.org_a)["SF_User"] == 2

    sf.sf.delete(second)
    sf.sf.requests.clear()
    _age_run(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    (feed,) = [q for q in sf.sf.queries() if "FROM Account" in q and "IsDeleted = true" in q]
    assert f"Id > '{first}'" in feed and "SystemModstamp > 2026-01-01T12:00:01Z" in feed
    assert set(_rows(sf, sf.org_a)) == {_account_id(2)}
    assert _sf_counts(sf, sf.org_a)["SF_Contact"] == 2


# ── SC6 ─────────────────────────────────────────────────────────────────────


async def test_a_walk_resumes_from_its_state_and_a_spent_budget_pauses_it(
        sf, app_engine, monkeypatch) -> None:
    """SC6: walk calls count in ``salesforce:budget``. A spent budget pauses
    the walk after its first page, and the next run goes on from
    ``walk_after`` with the count and the stamp of its start.

    Red when a walk call does not count in the budget (the run then reads
    the second page), when the walk keeps no state (it starts again and
    counts again), or when a resumed walk takes a new stamp."""
    from gateway.crm_sources.salesforce import client as sf_client
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    sf.sf.objects["Account"].rows = _account_rows(5)
    monkeypatch.setattr(sf_client, "PAGE_ROWS", 2)
    await _connect(sf, sf.org_a)
    # A first run finds how many calls go before the first walk page of Account.
    before: dict[str, int] = {}

    def _spy(request: httpx.Request) -> httpx.Response | None:
        if request.url.params.get("q", "").startswith("SELECT Id FROM Account"):
            before.setdefault("n", len(sf.sf.requests) - 1)
        return None

    sf.sf.hook = _spy
    assert await _run(sf, sf.org_a) == "ok"
    sf.sf.hook = None
    async with tenant_engine_scope(_dsn(sf)):
        await salesforce_mirror.delete_copy(sf.org_a)
    # The same first run again, with calls left for the first walk page only.
    hour = datetime.now(UTC).strftime("%Y-%m-%dT%H")
    left = before["n"] + 1
    _set_cursor(sf, sf.org_a, "salesforce:budget", {"hours": {hour: 500 - left}})
    sf.sf.requests.clear()
    assert await _run(sf, sf.org_a) == "stopped"
    assert _cursor(sf, sf.org_a, "salesforce:run")["code"] == "budget"
    assert len(sf.sf.requests) == left
    assert sum(_cursor(sf, sf.org_a, "salesforce:budget")["hours"].values()) == 500
    state = _cursor(sf, sf.org_a, "salesforce:obj:Account")
    assert state["walk_after"] == _account_id(1) and state["walk_count"] == 2
    assert state["walk_known"] == 5 and "walk_done_at" not in state
    start = state["walk_start"]
    seen = {k for k, v in _rows(sf, sf.org_a).items() if v.ext_seen_at is not None}
    assert seen == {_account_id(0), _account_id(1)}

    _set_cursor(sf, sf.org_a, "salesforce:budget", {"hours": {}})
    sf.sf.requests.clear()
    assert await _run(sf, sf.org_a) == "ok"
    queries = sf.sf.queries()
    assert not [q for q in queries if "COUNT() FROM Account" in q], "a resumed walk counts again"
    walk = [q for q in queries if q.startswith("SELECT Id FROM Account")]
    assert f"Id > '{_account_id(1)}'" in walk[0]
    state = _cursor(sf, sf.org_a, "salesforce:obj:Account")
    assert state["walk_prev"] == start and state["walk_done_at"]
    assert not {"walk_start", "walk_after", "walk_count", "walk_known"} & set(state)
    stamps = {v.ext_seen_at for v in _rows(sf, sf.org_a).values()}
    assert stamps == {datetime.fromisoformat(start)}


# ── SC7 ─────────────────────────────────────────────────────────────────────


async def test_a_purge_leaves_after_two_complete_walks(sf, app_engine, monkeypatch) -> None:
    """SC7: a purged row is in no feed. It leaves when two complete walks
    missed it, and not after one.

    Red when the walk deletes a row that one walk missed (the rule of
    ``engine._drop_stale`` drops the two strikes), or never deletes."""
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    monkeypatch.setattr(salesforce_mirror, "WALK_EVERY", timedelta(0))
    _flag(monkeypatch, sf.org_a)
    await _connect(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    assert all(r.ext_seen_at is not None for r in _rows(sf, sf.org_a).values())
    gone = _account_id(2)
    sf.sf.purge(gone)
    _age_run(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    assert gone in _rows(sf, sf.org_a), "one walk missed it"
    _age_run(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    assert set(_rows(sf, sf.org_a)) == {_account_id(0), _account_id(1)}
    assert _cursor(sf, sf.org_a, "salesforce:run")["deleted"] == 1
    assert _sf_counts(sf, sf.org_a) == {"SF_Account": 2, "SF_Contact": 2, "SF_User": 2}


def _refuse(case: str) -> Any:
    def hook(request: httpx.Request) -> httpx.Response | None:
        q = request.url.params.get("q", "")
        if case == "count_unknown" and q.startswith("SELECT COUNT() FROM Account"):
            return httpx.Response(400, json=[{"errorCode": "INVALID_FIELD", "message": "x"}])
        if case == "short_walk" and q.startswith("SELECT COUNT() FROM Account"):
            return httpx.Response(200, json={"totalSize": 99, "done": True, "records": []})
        if case == "empty_walk" and q.startswith("SELECT Id FROM Account"):
            return httpx.Response(200, json={"totalSize": 0, "done": True, "records": []})
        return None
    return hook


@pytest.mark.parametrize("case", ["count_unknown", "empty_walk", "short_walk", "large_delete"])
async def test_each_guard_of_the_walk_refuses_its_case(sf, app_engine, monkeypatch, case) -> None:
    """SC6 and SC7: ``count_unknown``, ``empty_walk``, ``short_walk`` and
    ``large_delete`` each keep a row that two walks missed, and keep
    ``walk_prev``. With the cause gone, the next walk deletes it.

    Red when :func:`salesforce_mirror.walk_refusal` drops the rung of the
    case, or when a refusal moves ``walk_prev``."""
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    monkeypatch.setattr(salesforce_mirror, "WALK_EVERY", timedelta(0))
    n = 12 if case == "large_delete" else 3
    sf.sf.objects["Account"].rows = _account_rows(n, times=[T1] * n)
    _flag(monkeypatch, sf.org_a)
    await _connect(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    purged = [_account_id(i) for i in range(3)] if case == "large_delete" else [_account_id(2)]
    for ext_id in purged:
        sf.sf.purge(ext_id)
    _age_run(sf, sf.org_a)
    assert len(await _tick(sf)) == 1  # walk 2 misses them: one strike
    prev = _cursor(sf, sf.org_a, "salesforce:obj:Account")["walk_prev"]
    sf.sf.hook = _refuse(case)
    _age_run(sf, sf.org_a)
    assert len(await _tick(sf)) == 1  # walk 3 misses them too, and refuses
    state = _cursor(sf, sf.org_a, "salesforce:obj:Account")
    assert state["walk_refused"] == case
    assert state["walk_prev"] == prev
    assert set(purged) <= set(_rows(sf, sf.org_a))
    if case == "large_delete":
        assert salesforce_mirror.walk_refusal(12, 9, 9, 3) == "large_delete"
        assert salesforce_mirror.walk_refusal(10, 7, 7, 3) is None, "10 rows or less: no cap"
        return
    sf.sf.hook = None
    _age_run(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    assert not set(purged) & set(_rows(sf, sf.org_a))
    assert "walk_refused" not in _cursor(sf, sf.org_a, "salesforce:obj:Account")


# ── SC8 ─────────────────────────────────────────────────────────────────────


async def test_with_only_org_a_in_the_flag_org_b_gets_no_call_and_no_write(
        sf, app_engine, monkeypatch) -> None:
    """SC8: with only org A in the flag, a tick checks, starts and writes
    nothing for org B, though org B is connected.

    Red when :func:`salesforce_scheduler.org_ids` lists every org for a named
    flag, or when ``is_due`` drops the ``mirror_allowed`` check."""
    from gateway.crm_sync import salesforce_scheduler

    _assert_non_priv(app_engine)
    _flag(monkeypatch, sf.org_a)
    await _connect(sf, sf.org_a)
    await _connect(sf, sf.org_b)
    checked: list[str] = []
    real = salesforce_scheduler.is_due

    async def _is_due(org: str) -> bool:
        checked.append(org)
        return await real(org)

    monkeypatch.setattr(salesforce_scheduler, "is_due", _is_due)
    assert len(await _tick(sf)) == 1
    assert checked == [sf.org_a]
    assert sf.sf.paths().count(f"{BASE}/sobjects") == 1
    assert _sf_counts(sf, sf.org_a)["SF_Account"] == 3
    assert _sf_counts(sf, sf.org_b) == {}
    assert _q(sf, "SELECT module FROM crm_sync_cursors WHERE organization_id = CAST(:o AS uuid)",
              o=sf.org_b) == []
    async with tenant_engine_scope(_dsn(sf)):
        assert not await real(sf.org_b), "org B is off the flag"


# ── SC9: the delete feed and the id walk check the source (MIR-12a) ─────────


@pytest.mark.parametrize("where", ["feed", "walk"])
async def test_a_source_host_change_stops_the_run_before_a_delete(
        sf, app_engine, monkeypatch, where) -> None:
    """SC9 and MS2: a refresh to the host of another org during the delete
    feed or the id walk stops the run with ``source_changed``. No row of the
    copy goes, and the cursor of the feed or the walk does not move.

    ``_same_host`` is out of the way, so ``_check_source`` alone must stop
    the run. Red when ``_read_deleted`` drops its ``_check_source`` before
    the page transaction (case ``feed``), or when ``_walk_object`` and
    ``_end_walk`` drop theirs (case ``walk``)."""
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    monkeypatch.setattr(salesforce_mirror, "WALK_EVERY", timedelta(0))
    monkeypatch.setattr(salesforce_mirror, "_same_host", lambda refresh, host, **_k: refresh)
    await _connect(sf, sf.org_a)
    o = sf.sf
    assert await _run(sf, sf.org_a) == "ok"
    gone = _account_id(0)
    if where == "feed":
        o.delete(gone)
        marker = "IsDeleted = true"
    else:
        o.purge(gone)
        assert await _run(sf, sf.org_a) == "ok"
        assert gone in _rows(sf, sf.org_a), "one walk missed it"
        marker = "SELECT Id FROM Account"
    before = _cursor(sf, sf.org_a, "salesforce:obj:Account")
    _answer_on_the_other_host(o)
    _refresh_to_the_other_host(monkeypatch)
    hits = {"n": 0}

    def _expire(request: httpx.Request) -> httpx.Response | None:
        q = request.url.params.get("q", "")
        if " FROM Account" in q and marker in q:
            hits["n"] += 1
            if hits["n"] == 1:
                return httpx.Response(401, json=[{"errorCode": "INVALID_SESSION_ID",
                                                  "message": "x"}])
        return None

    o.hook = _expire
    assert await _run(sf, sf.org_a) == "stopped"
    last = _cursor(sf, sf.org_a, "salesforce:run")
    assert last["code"] == "source_changed" and last["source_host"] == ORIGIN
    assert last["deleted"] == 0
    assert hits["n"] == 2, "host B answered the page"
    assert OTHER_HOST in o.lookups, "the second layer, not the guarded refresh, stopped it"
    assert gone in _rows(sf, sf.org_a)
    after = _cursor(sf, sf.org_a, "salesforce:obj:Account")
    keys = ("del_since", "del_after") if where == "feed" else ("walk_prev", "walk_done_at")
    assert {k: after.get(k) for k in keys} == {k: before.get(k) for k in keys}
    assert after["source_host"] == ORIGIN


def test_labels_of_keeps_only_discovered_text_labels_cut_to_the_limit() -> None:
    """MIR-2d (S2d1): a name outside ``discovered``, a label that is no text
    and an empty label drop out. A long label is cut. No map gives ``{}``.

    Red when ``_labels_of`` keeps a foreign name, a non-string or a long label."""
    from gateway.crm_sync import salesforce_mirror as m

    got = m._labels_of(
        {"Product2": "Product", "Gone": "Gone", "Account": 5, "Contact": "", "Quote": "x" * 500},
        ["Account", "Contact", "Product2", "Quote"])
    assert got == {"Product2": "Product", "Quote": "x" * m.LABEL_MAX}
    assert m._labels_of(None, ["A"]) == {} and m._labels_of({"A": "a"}, None) == {}


# ── MIR-2b: the include list (SD1 to SD8) ───────────────────────────────────

INCLUDE = "/integrations/api/salesforce/mirror/include"
STATE = "/integrations/api/salesforce/mirror"
#: The object names that the double gives to the discovery. ``LoginHistory``
#: is denied, so it is a skip and not a discovered name.
DISCOVERED = ["Account", "Contact", "Hidden__c", "User"]


def _contact_id(i: int) -> str:
    return f"003A{i:014d}"


def _field_counts(p: Any, org: str) -> dict[str, int]:
    return {r.entity: int(r.n) for r in _q(
        p, "SELECT entity, count(*) AS n FROM crm_field_defs WHERE organization_id = "
           "CAST(:o AS uuid) AND source = 'salesforce' GROUP BY entity", o=org)}


async def test_the_include_route_writes_the_list_and_the_state_shows_it(sf, app_engine) -> None:
    """SD1, SD2 and SD3: the route writes the sorted names with no duplicate,
    writes one audit line, and makes no Salesforce call. The state shows
    ``include``, ``discovered`` and ``included`` on each object. An empty
    list removes the key.

    Red when ``_read_objects`` keeps no ``discovered`` list (the PUT then
    answers 409), when ``clean_include`` keeps a duplicate or the order of
    the body, when the route drops its ``_audit``, or when ``state`` drops
    ``include``, ``discovered`` or ``included``."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    assert _cursor(sf, sf.org_a, "salesforce:run")["discovered"] == DISCOVERED
    body = (await _call(sf, _admin(sf.org_a), "GET", STATE)).json()
    assert body["include"] == [] and body["discovered"] == DISCOVERED
    # MIR-2d (S2d1): the labels of the discovery, one for each discovered name.
    assert body["labels"] == {n: n for n in DISCOVERED}
    assert all(o["included"] for o in body["objects"])

    sf.sf.requests.clear()
    sf.sf.lookups.clear()
    sf.audits.clear()
    res = await _call(sf, _admin(sf.org_a), "PUT", INCLUDE,
                      {"objects": ["User", "Account", "Account"]})
    assert res.status_code == 200, res.text
    assert res.json() == {"include": ["Account", "User"], "restored": []}
    assert sf.sf.requests == [] and sf.sf.lookups == []
    assert _cursor(sf, sf.org_a, "salesforce:include") == {"objects": ["Account", "User"]}
    assert [a.action for a in sf.audits] == ["integration.salesforce_mirror.include"]
    assert sf.audits[0].payload["objects"] == 2
    body = (await _call(sf, _admin(sf.org_a), "GET", STATE)).json()
    assert body["include"] == ["Account", "User"]
    assert {o["name"]: o["included"] for o in body["objects"]} == {
        "Account": True, "Contact": False, "Hidden__c": False, "User": True}

    cleared = await _call(sf, _admin(sf.org_a), "PUT", INCLUDE, {"objects": []})
    assert cleared.status_code == 200 and cleared.json()["include"] == []
    assert _cursor(sf, sf.org_a, "salesforce:include") is None
    body = (await _call(sf, _admin(sf.org_a), "GET", STATE)).json()
    assert body["include"] == [] and all(o["included"] for o in body["objects"])
    assert sf.sf.requests == []


_BAD_INCLUDES: list[tuple[Any, int, str]] = [
    ({"objects": ["Account;DROP"]}, 422, "bad_name"),
    ({"objects": ["1Account"]}, 422, "bad_name"),
    ({"objects": ["A" * 81]}, 422, "bad_name"),
    ({"objects": [5]}, 422, "bad_name"),
    ({"objects": "Account"}, 422, "bad_name"),
    ({"objects": [f"Obj{i}" for i in range(501)]}, 422, "too_many"),
    ({"objects": ["Account"], "org": "x"}, 422, "bad_body"),
    (["Account"], 422, "bad_body"),
    ({"objects": ["Opportunity"]}, 422, "unknown_object"),
]


@pytest.mark.parametrize(("body", "status", "code"), _BAD_INCLUDES)
async def test_each_bad_include_is_refused_and_writes_nothing(
        sf, app_engine, body, status, code) -> None:
    """SD2: a name off ``objects.NAME``, more than 500 names, a bad body or a
    name that the last discovery did not return is refused. Nothing is
    written and no audit line goes.

    Red when ``clean_include`` drops its ``fullmatch`` or its cap, when
    ``set_include`` drops the ``unknown_object`` check, or when the route
    reads a key other than ``objects``."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    sf.audits.clear()
    sf.sf.requests.clear()
    res = await _call(sf, _admin(sf.org_a), "PUT", INCLUDE, body)
    assert res.status_code == status, res.text
    assert res.json()["detail"] == code
    assert _cursor(sf, sf.org_a, "salesforce:include") is None
    assert sf.audits == [] and sf.sf.requests == []


async def test_with_no_discovered_list_the_include_route_answers_409(sf, app_engine) -> None:
    """SD2: before the first discovery no name can be checked, so a list
    answers 409 ``run_first``. An empty list still clears.

    Red when ``set_include`` drops the ``RunFirst`` check (the list is then
    written unchecked)."""
    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    res = await _call(sf, _admin(sf.org_a), "PUT", INCLUDE, {"objects": ["Account"]})
    assert res.status_code == 409 and res.json()["detail"] == "run_first"
    assert _cursor(sf, sf.org_a, "salesforce:include") is None
    cleared = await _call(sf, _admin(sf.org_a), "PUT", INCLUDE, {"objects": []})
    assert cleared.status_code == 200, cleared.text
    assert sf.sf.requests == []


async def test_a_tick_reads_only_the_included_objects_and_keeps_the_others(
        sf, app_engine, monkeypatch) -> None:
    """SD4, SD5 and SD8: a scheduled run reads only the included objects
    that discovery returned. An object left out keeps its rows, its fields
    and its cursor, and its delete feed and its id walk do not run. An
    included name that discovery did not return is skipped with
    ``not_discovered``.

    Red when ``execute`` does not read ``salesforce:include`` (User is then
    described, its delete feed removes the soft-deleted row, and its cursor
    moves), or when ``_read_objects`` drops the ``not_discovered`` skip."""
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    monkeypatch.setattr(salesforce_mirror, "WALK_EVERY", timedelta(0))
    _flag(monkeypatch, sf.org_a)
    await _connect(sf, sf.org_a)
    assert len(await _tick(sf)) == 1
    res = await _call(sf, _admin(sf.org_a), "PUT", INCLUDE, {"objects": ["Account", "Contact"]})
    assert res.status_code == 200, res.text
    # Contact leaves the Salesforce org, and a User row goes to the bin.
    del sf.sf.objects["Contact"]
    sf.sf.delete(USER_OUT)
    sf.sf.objects["Account"].rows[0]["Name"] = "Account 0 renamed"
    sf.sf.objects["Account"].rows[0]["SystemModstamp"] = T5
    user_before = _cursor(sf, sf.org_a, "salesforce:obj:User")
    contact_before = _cursor(sf, sf.org_a, "salesforce:obj:Contact")
    fields_before = _field_counts(sf, sf.org_a)
    sf.sf.requests.clear()
    _age_run(sf, sf.org_a)
    assert len(await _tick(sf)) == 1

    paths = sf.sf.paths()
    assert not [p for p in paths if "/sobjects/User/" in p or "/sobjects/Hidden__c/" in p]
    queries = sf.sf.queries()
    assert not [q for q in queries if "FROM User" in q and (
        "IsDeleted = true" in q or "COUNT()" in q or q.startswith("SELECT Id FROM"))]
    assert not [q for q in queries if "FROM Contact" in q]
    assert _rows(sf, sf.org_a)[_account_id(0)].name == "Account 0 renamed"
    assert _sf_counts(sf, sf.org_a) == {"SF_Account": 3, "SF_Contact": 2, "SF_User": 2}
    assert _field_counts(sf, sf.org_a) == fields_before
    assert _cursor(sf, sf.org_a, "salesforce:obj:User") == user_before
    assert _cursor(sf, sf.org_a, "salesforce:obj:Contact") == contact_before
    last = _cursor(sf, sf.org_a, "salesforce:run")
    assert last["status"] == "ok" and last["skipped"]["Contact"] == "not_discovered"
    assert last["discovered"] == ["Account", "Hidden__c", "User"]


async def test_an_object_put_back_needs_two_new_walks_before_a_row_goes(
        sf, app_engine, monkeypatch) -> None:
    """SD5: when an admin puts an object back, its walk keys go, so a row
    that a walk before the time out missed stays after the first new walk,
    and goes after the second.

    Red when ``set_include`` does not clear ``walk_prev`` of a restored
    object (the first walk after the put back then deletes the row), or
    when an object out of the list still runs its id walk."""
    from gateway.crm_sync import salesforce_mirror

    _assert_non_priv(app_engine)
    monkeypatch.setattr(salesforce_mirror, "WALK_EVERY", timedelta(0))
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    gone = _contact_id(1)
    sf.sf.purge(gone)
    assert await _run(sf, sf.org_a) == "ok"
    assert gone in _rows(sf, sf.org_a, "SF_Contact"), "one walk missed it"

    res = await _call(sf, _admin(sf.org_a), "PUT", INCLUDE, {"objects": ["Account"]})
    assert res.status_code == 200 and res.json()["restored"] == []
    out = _cursor(sf, sf.org_a, "salesforce:obj:Contact")
    assert out["walk_prev"]
    assert await _run(sf, sf.org_a) == "ok"
    assert gone in _rows(sf, sf.org_a, "SF_Contact"), "a left-out object ran its walk"
    assert _cursor(sf, sf.org_a, "salesforce:obj:Contact") == out

    res = await _call(sf, _admin(sf.org_a), "PUT", INCLUDE, {"objects": ["Account", "Contact"]})
    assert res.status_code == 200 and res.json()["restored"] == ["Contact"]
    back = _cursor(sf, sf.org_a, "salesforce:obj:Contact")
    assert not set(salesforce_mirror.WALK_KEYS) & set(back)
    assert {k: back.get(k) for k in ("since", "after", "done", "source_host")} == {
        k: out.get(k) for k in ("since", "after", "done", "source_host")}
    assert await _run(sf, sf.org_a) == "ok"
    assert gone in _rows(sf, sf.org_a, "SF_Contact"), "one new walk missed it"
    assert await _run(sf, sf.org_a) == "ok"
    assert set(_rows(sf, sf.org_a, "SF_Contact")) == {_contact_id(0)}


async def test_the_delete_and_the_start_over_remove_the_list_and_a_setup_change_keeps_it(
        sf, app_engine) -> None:
    """SD6: the delete of the copy and the CRM start over each remove
    ``salesforce:include``. A setup change keeps it.

    Red when ``_DELETE_CURSORS_SQL`` or ``RESET_KEEP_ROWS`` keeps the key,
    or when ``_reset_setup`` deletes a ``salesforce:`` key."""
    _assert_non_priv(app_engine)
    admin = _admin(sf.org_a)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    assert (await _call(sf, admin, "PUT", INCLUDE, {"objects": ["Account"]})).status_code == 200
    deleted = await _call(sf, admin, "DELETE", STATE)
    assert deleted.status_code == 200, deleted.text
    assert _cursor(sf, sf.org_a, "salesforce:include") is None

    _seed_zoho(sf, sf.org_a, mode="native", records=False)
    assert await _run(sf, sf.org_a) == "ok"
    assert (await _call(sf, admin, "PUT", INCLUDE, {"objects": ["Account"]})).status_code == 200
    changed = await _call(sf, admin, "PATCH", "/crm/settings", {"mode": None})
    assert changed.status_code == 200, changed.text
    assert _cursor(sf, sf.org_a, "salesforce:include") == {"objects": ["Account"]}

    reset = await _call(sf, admin, "POST", "/crm/reset", {"confirm": "DELETE", "then": "none"})
    assert reset.status_code == 200, reset.text
    assert _cursor(sf, sf.org_a, "salesforce:include") is None


async def test_org_b_cannot_change_or_see_the_list_of_org_a(sf, app_engine) -> None:
    """SD7: the list is a row of the org of the session, under FORCE ROW
    LEVEL SECURITY. A PUT of org B leaves the list of org A, and the state
    of org B never shows it.

    Red when ``set_include`` takes the org from the request, or when a
    statement of the include list drops ``organization_id`` and runs with
    the RLS off."""
    from acb_common.db import tenant_session

    _assert_non_priv(app_engine)
    await _connect(sf, sf.org_a)
    assert await _run(sf, sf.org_a) == "ok"
    a, b = _admin(sf.org_a), _admin(sf.org_b)
    assert (await _call(sf, a, "PUT", INCLUDE, {"objects": ["Account"]})).status_code == 200
    # Org B has no discovery of its own, so a list answers 409.
    refused = await _call(sf, b, "PUT", INCLUDE, {"objects": ["Account"]})
    assert refused.status_code == 409 and refused.json()["detail"] == "run_first"
    assert (await _call(sf, b, "PUT", INCLUDE, {"objects": []})).status_code == 200
    assert _cursor(sf, sf.org_a, "salesforce:include") == {"objects": ["Account"]}
    seen = (await _call(sf, b, "GET", STATE)).json()
    assert seen["include"] == [] and seen["discovered"] is None and seen["objects"] == []

    await _connect(sf, sf.org_b)
    assert await _run(sf, sf.org_b) == "ok"
    assert (await _call(sf, b, "PUT", INCLUDE, {"objects": ["Contact"]})).status_code == 200
    assert _cursor(sf, sf.org_a, "salesforce:include") == {"objects": ["Account"]}
    assert (await _call(sf, a, "GET", STATE)).json()["include"] == ["Account"]
    assert (await _call(sf, b, "GET", STATE)).json()["include"] == ["Contact"]
    async with tenant_engine_scope(_dsn(sf)), tenant_session(sf.org_b) as db:
        rows = (await db.execute(text(
            "SELECT cursor_state FROM crm_sync_cursors WHERE module = 'salesforce:include'"
        ))).fetchall()
    assert [r.cursor_state for r in rows] == [{"objects": ["Contact"]}]


async def test_a_spoofed_org_in_the_request_reaches_no_list_of_another_org(
        sf, app_engine) -> None:
    """SD7 and R5: the include route and the state take the org from the
    session only. Org B sends the org of org A in the query, in a header and
    in the body. The list of org A does not change, and org B never sees it.

    Red when the route takes the org from the request, for example
    ``org = request.query_params.get("org") or _organization(user)``, or
    from a header, or reads a body key other than ``objects``."""
    _assert_non_priv(app_engine)
    for org in (sf.org_a, sf.org_b):
        await _connect(sf, org)
        assert await _run(sf, org) == "ok"
    a, b = _admin(sf.org_a), _admin(sf.org_b)
    assert (await _call(sf, a, "PUT", INCLUDE, {"objects": ["Account"]})).status_code == 200

    res = await _call(sf, b, "PUT", f"{INCLUDE}?org={sf.org_a}", {"objects": ["Contact"]})
    assert res.status_code == 200, res.text
    assert _cursor(sf, sf.org_a, "salesforce:include") == {"objects": ["Account"]}
    assert _cursor(sf, sf.org_b, "salesforce:include") == {"objects": ["Contact"]}

    res = await _call(sf, b, "PUT", INCLUDE, {"objects": ["User"]},
                      headers={"X-Organization-Id": sf.org_a})
    assert res.status_code == 200, res.text
    assert _cursor(sf, sf.org_a, "salesforce:include") == {"objects": ["Account"]}
    assert _cursor(sf, sf.org_b, "salesforce:include") == {"objects": ["User"]}

    # The body parser refuses any key but ``objects``.
    res = await _call(sf, b, "PUT", INCLUDE,
                      {"objects": ["Contact"], "organization_id": sf.org_a})
    assert res.status_code == 422 and res.json()["detail"] == "bad_body"
    assert _cursor(sf, sf.org_a, "salesforce:include") == {"objects": ["Account"]}
    assert _cursor(sf, sf.org_b, "salesforce:include") == {"objects": ["User"]}

    seen = await _call(sf, b, "GET", f"{STATE}?org={sf.org_a}",
                       headers={"X-Organization-Id": sf.org_a})
    assert seen.status_code == 200 and seen.json()["include"] == ["User"]
